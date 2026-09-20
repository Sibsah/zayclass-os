#!/usr/bin/env bash
#
# Single entry point for the gate pipeline.
#
# Host-neutral on purpose. No CI host has been chosen for this repository - `AGENTS.md` section 8 names
# no host, `docs/deployment/DEPLOYMENT-ARCHITECTURE.md` section 7 describes the pipeline without naming
# a provider, and `B-10` records that no host is provisioned. Committing a provider-specific workflow
# file now would put a definition in the repository that nothing executes, which is the exact confusion
# `docs/testing/CI_GATES.md` section 2 exists to prevent: a document that reads, on a fast skim, as a
# gate that works.
#
# So this script is the gate. Binding it to a host is one wrapper file that calls it, written when a
# host is chosen. Everything the gate actually does lives here and in `tools/ci/`, under review, per
# `CI_GATES.md` section 7 "configuration is code".
#
# Stage ordering follows `CI_GATES.md` section 3: cheapest signal first. Ordering is economic, not a
# grant of leniency - every stage below is required.

set -euo pipefail

cd "$(dirname "$0")/../.."

FAILED=0

section() {
    printf '\n%s\n%s\n' "$1" "$(printf '=%.0s' $(seq 1 ${#1}))"
}

run_step() {
    local label="$1"
    shift
    printf '\n--- %s\n' "$label"
    if "$@"; then
        printf '    ok: %s\n' "$label"
    else
        printf '    FAILED: %s\n' "$label"
        FAILED=1
    fi
}

section "Stage 0: toolchain"
python3 --version
# Every tool the stage 1 row of CI_GATES.md section 3 requires must be present, and an absent one is a
# failure rather than a skip. CI_GATES.md section 7: a check that is skipped counts as failed. Reported
# together rather than exiting on the first, so a fresh environment learns everything it is missing in
# one run.
MISSING=""
python3 -c "import pytest" 2>/dev/null || MISSING="$MISSING pytest"
command -v ruff >/dev/null 2>&1 || MISSING="$MISSING ruff"
command -v mypy >/dev/null 2>&1 || MISSING="$MISSING mypy"
command -v pip-audit >/dev/null 2>&1 || MISSING="$MISSING pip-audit"
# `node` checks JavaScript and service-worker syntax in stage 3c. It is not a Python package, so it is
# not in the `ci` group below; an environment running the full gate needs it installed.
command -v node >/dev/null 2>&1 || MISSING="$MISSING node"
if [ -n "$MISSING" ]; then
    printf 'Stage 1 tools absent:%s\n' "$MISSING" >&2
    printf 'Install the pinned ci group from pyproject.toml and a Node.js runtime. A stage that cannot\n' >&2
    printf 'run is a stage that failed, not one that was skipped (CI_GATES.md section 7).\n' >&2
    exit 2
fi
# The TypeScript toolchain is installed from the committed frontend lockfile rather than vendored. The
# gate then runs offline against the pinned versions; a missing tree is a failed stage, not a skipped one.
if [ ! -x frontend/node_modules/.bin/tsc ] || [ ! -x frontend/node_modules/.bin/eslint ]; then
    printf 'Frontend toolchain is not installed. Run `npm ci` in frontend/ once (pinned by\n' >&2
    printf 'frontend/package-lock.json); the gate runs offline after that. A stage that cannot run is a\n' >&2
    printf 'stage that failed, not one that was skipped (CI_GATES.md section 7).\n' >&2
    exit 2
fi
python3 -m tools.ci.toolchain

section "Stage 1: format, lint, type check, dependency scan"
# The secret scan and SAST halves of this stage live elsewhere by design: SAST is the S and PGH rule
# families inside `ruff check`, and the secret scan is SEC-SCAN in stage 2, because it is written against
# this repository's own definition of a placeholder rather than a vendor's. CFG-002 asserts that mapping
# still holds.
# `domains/` is in scope here since 2026-09-20: the business layer is where the invariants live and it
# was outside the lint scan, which is not a boundary a reviewer would expect. It is deliberately not yet
# in the mypy scope below - that is a bounded typing triage of its own (see `pyproject.toml`).
run_step "ruff check" ruff check tools/ platform_core/ control_plane/ domains/ config/ api/ web/ tests/ manage.py
run_step "ruff format --check" ruff format --check tools/ platform_core/ control_plane/ domains/ config/ api/ web/ tests/ manage.py
# `--strict` is also set in pyproject.toml, and it is repeated on the command line on purpose: the flag
# is the thing CFG-002 looks for, and a reader of this script should not have to open another file to
# learn whether the type check is the strict one. `domains/` is outside this scope on purpose: adding it
# wholesale to a strict check is a bounded typing follow-up to be triaged separately, not a side effect of
# bringing it into the lint scan above.
run_step "type check" mypy --strict
# The requirements file is generated from pyproject.toml rather than committed, so there is one copy of
# every pin. See tools/ci/toolchain.py for why a second copy is a pin that can be lowered in one place.
run_step "pip-audit" bash -c \
    'python3 -m tools.ci.toolchain --requirements | pip-audit --progress-spinner off --disable-pip --no-deps -r /dev/stdin'
run_step "pip-audit-app" bash -c \
    'python3 -m tools.ci.toolchain --app-requirements | pip-audit --progress-spinner off --disable-pip --no-deps -r /dev/stdin'

section "Stage 2: gate checks"
run_step "pipeline" python3 -m tools.ci.pipeline

section "Stage 3: hostile-change demonstrations"
# CI_GATES.md section 9: an untested check is a failed check. These drive each control with the change
# it is meant to refuse and assert that it refuses. They run on every pull request, not once at
# implementation time, because a control that used to work is not a control.
run_step "self-tests" python3 -m pytest tools/ci/selftest

section "Stage 3b: foundation and application-layer tests"
# Foundation tests are files under tests/, and the protected tree (tests/tenancy, tests/authorization,
# tests/security) carries the application-layer, database-free evidence for ARC-014 and ARC-015. Those
# checks are live, and so are the schema-backed checks (ARC-011, ARC-017, ARC-018) now that the
# platform-core migrations build a schema, the endpoint-by-role matrix (ARC-013) now that tenant auth
# endpoints exist, and the tenant-parameterization check (ARC-012) now that the `organization` domain
# supplies a business resource registry. The real-PostgreSQL isolation suite runs separately; these
# tests prove kernel and middleware behaviour only.
run_step "django check" env \
    DJANGO_SETTINGS_MODULE=config.settings.test \
    DJANGO_ENVIRONMENT=test \
    DJANGO_SECRET_KEY=change_me \
    python3 manage.py check
run_step "foundation tests" env \
    DJANGO_SETTINGS_MODULE=config.settings.test \
    DJANGO_ENVIRONMENT=test \
    DJANGO_SECRET_KEY=change_me \
    python3 -m pytest tests

section "Stage 3c: frontend assets"
# The presentation layer is not Python, so ruff and mypy never read it. `tools/ci/frontend.py` is the
# hermetic, structural check (assets, class-to-selector coverage, accessibility baselines, forbidden
# client patterns, build-freshness of the compiled modules). The remaining steps are the project's
# frontend lint/type/build/test: the TypeScript sources under `frontend/src` are authoritative, the
# compiled modules under `web/static/web/js` are build output, and `node` parses every compiled module.
# After the one-time `npm ci`, these run offline against the pins in `frontend/package-lock.json`.
run_step "frontend asset checks" python3 -m tools.ci.frontend
run_step "frontend type check" bash -c 'cd frontend && npm run typecheck'
run_step "frontend lint" bash -c 'cd frontend && npm run lint'
run_step "frontend build" bash -c 'cd frontend && npm run build'
run_step "frontend tests" bash -c 'cd frontend && npm test'
run_step "compiled module syntax" bash -c \
    'status=0; for file in web/static/web/js/*.js; do node --input-type=module --check < "$file" || status=1; done; exit $status'
run_step "service worker syntax" node --check web/templates/web/service-worker.js

if [ "$FAILED" -ne 0 ]; then
    printf '\nPipeline FAILED.\n'
    exit 1
fi

cat <<'NOTE'

Pipeline passed.

This does not mean the gates are operational. No check is inert, but the host-dependent controls in
CI_GATES.md section 5.2 (no self-approval, protected paths, no direct push to main) cannot be enforced by
any script in a repository. See CI_GATES.md section 9 for which demonstrations are executed and which are
deferred, and 14-ACCEPTANCE-CRITERIA.md section 6 for the state of B-07.
NOTE
