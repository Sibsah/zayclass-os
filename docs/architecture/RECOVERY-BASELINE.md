# Recovered baseline — repository reconstruction record

Status: recovery record, 2026-09-11. Subordinate to `14-ACCEPTANCE-CRITERIA.md` section 7, which holds
the authoritative anchor. This document records how the present working tree came to exist; it decides
nothing about the architecture, which remains the state approved on 2026-09-03.

## What happened

This working tree was reconstructed from an exported snapshot of the ZayClass OS source, not from a
clone of the original repository. The export carried the file content of the Prompt 3 to Prompt 5
implementation and a partial start on Prompt 6, but no `.git` directory: no object database, no refs
and no pack files were part of it. The original commit history, the branch pointers and the annotated
baseline tag `refs/tags/zayclass-pre-code-baseline-v1` — recorded in the original sign-off as tag
object `6fc7d5cd`, peeling to commit `7ae58c58` — are therefore absent from this tree.

## What is and is not claimed

- The file content of the snapshot is preserved. Prompt 3 to Prompt 5 were re-verified in the recovered
  tree: the six platform-core migrations apply against PostgreSQL, the application-layer suite was run
  in full, and the gate's hostile-change demonstrations were run in full. The gate is still not an
  operational CI service (`../testing/CI_GATES.md` section 2), and nothing in `../testing/` is verified
  by the fact that these commands were run by hand.
- No cryptographic continuity with the historical baseline is claimed, and none can be from a tree that
  no longer holds its objects. No commit id or tag object id is invented. The historical ids above are
  quoted as history, not as resolvable anchors.
- The architecture approval of 2026-09-03, its date and its three conditions are unchanged. Only the
  repository state that can be resolved is different, because the original ref store did not survive.

## The recovered anchor

A new annotated tag, `refs/tags/zayclass-recovered-baseline-v1`, anchors the verified recovered
snapshot. It was established under the bootstrap sequence defined in `14-ACCEPTANCE-CRITERIA.md`
section 7: while the tag did not yet exist, the sign-off record carried the pending field, `B-06` was
Open on the anchor requirement, and the `Baseline-Bootstrap-Authority` field recorded who authorised
it. The tag was then created — tag object `aa6bbf20`, peeling to commit `d28499ed` — `PRV-001` was
observed refusing the pending field the moment it resolved, and a post-baseline administrative commit
promoted the field to `Baseline-Ref` and re-closed `B-06`.

## Stage-1 corrections applied to the snapshot

Four corrections were made to the snapshot before it was committed, all Stage-1 only and none a
behaviour change:

- the unused `platform_core.tenancy.models.School` import was removed (`ruff` F401);
- `platform_core/authorization/policies.py` was reformatted (`ruff format --check`);
- `api/v1/endpoints/auth.py` casts the `getattr` result in `bound_school_id` so the pinned strict
  type check passes, the result otherwise being `Any` returned from a `-> UUID` function;
- the partial `web/` package was brought inside the `ruff` and `mypy` scope in `tools/ci/run.sh` and
  `pyproject.toml`, rather than sitting outside it as it did in the export.

## Prompt 6 partial state

Prompt 6 was started and is not complete. Present: `web/` (`__init__.py`, `urls.py`, `views.py`, the
base, home, tenant-login, tenant-shell, platform-login and platform-shell templates, the service-worker
script, and two SVG icons), `platform_core/branding/`, and their wiring in `config/urls.py` and
`config/settings/base.py`. Absent: the `web/static/web/` CSS and JavaScript, and the whole `frontend/`
Vite/TypeScript project. The `web/` package is now inside the ruff and mypy scope declared in
`tools/ci/run.sh` and `pyproject.toml`, rather than outside it as it was in the export. A green gate is
not a claim that Prompt 6 is complete.
