# Prompt 3 technical foundation

This is the Django/Ninja skeleton authorized after `READY_FOR_PROMPT_3`. It is not a business
module. Prompts 4 and 5 extended it with the tenancy, identity and authorization primitives;
results, fees and exams remain later work.

## Layout

```text
config/                 settings, celery, health, logging, ports
api/v1/                 tenant-plane Ninja API (meta only)
api/platform/           control-plane Ninja API (meta only)
platform_core/          tenancy, identity and authorization primitives (Prompts 4 and 5)
tests/                  foundation and protected tests, including tests/tenancy, tests/authorization, tests/security
tools/ci/               pre-code gate pipeline, still binding
```

`domains/organization/` is the first business domain, added under Prompt 8A-I; `ARC-007` requires its
parts and `ARC-012` reads its resource registry. Prompt 4 added
`platform_core/tenancy/` and `platform_core/identity/` with migrations, including the
row-level-security migration; Prompt 5 added `platform_core/authorization/` with the MFA and session
work. `ARC-012`, `ARC-014`, `ARC-015`, `ARC-017` and `ARC-018` therefore report verdicts rather than
staying `INERT`. Foundation and protected tests live under `tests/`, including `tests/tenancy/`,
`tests/authorization/` and `tests/security/`, plus the domain's `tests/organization/` suite.

## Local setup

Copy `.env.example` to `.env` and replace placeholders. Never commit `.env`.

```bash
python3 -m pip install -e .
python3 -m pip install pytest==9.1.1 ruff==0.6.9 mypy==1.11.2 pip-audit==2.7.3
```

Optional local PostgreSQL and Redis:

```bash
docker compose up -d postgres redis
```

Run the application (development):

```bash
export DJANGO_SETTINGS_MODULE=config.settings.development
export DJANGO_SECRET_KEY=change_me
python3 manage.py check
python3 manage.py runserver
```

Health:

- `GET /health/live` — process up; does not fail because Postgres or Redis is briefly down
- `GET /health/ready` — Postgres and Redis reachable
- `GET /api/v1/meta` — tenant plane
- `GET /platform-api/v1/meta` — control plane

## Tests and CI

```bash
# Foundation tests only
DJANGO_SETTINGS_MODULE=config.settings.test DJANGO_SECRET_KEY=change_me python3 -m pytest tests

# Pre-code gate pipeline (still required)
./tools/ci/run.sh
```

Only the Prompt-4 and Prompt-5 applicable clauses have tests behind them. The remaining register rows
are obligations with nothing behind them, so `B-08` is narrowed and not closed. Nothing in
`docs/testing/` may be described as passing without its own register row's test.

## Settings

| Module | Use |
|---|---|
| `config.settings.base` | Shared; PostgreSQL engine; Argon2id hasher; UTC; Redis/Celery JSON |
| `config.settings.development` | Local; DEBUG permitted; locmem cache |
| `config.settings.test` | Isolated tests; DEBUG false |
| `config.settings.staging` | Production posture, shorter HSTS |
| `config.settings.production` | Fail-closed: DEBUG false, no placeholder `SECRET_KEY`, explicit hosts, TLS cookies, HSTS |

Production will not start with `DJANGO_DEBUG=true`, a placeholder secret, `ALLOWED_HOSTS=*`,
SQLite, local object storage, HTTP CSRF origins, unauthenticated Redis, or Redis without TLS.

Reverse-proxy SSL header trust is opt-in via `DJANGO_TRUST_PROXY_SSL_HEADER`. Production does
not trust `X-Forwarded-Proto` unless that flag is true. Private networking for Redis remains a
host concern and cannot be proven by Django settings.

`compose.yaml` is local development infrastructure only. Host ports bind to loopback.

## Ports (no models)

- Storage classification `SC-1` to `SC-6`; local substitute never public-lists; `SC-5`/`SC-6` are not client-signed; production refuses `STORAGE_BACKEND=local`
- Identity: Argon2id hasher order, TOTP/recovery/WebAuthn kinds, `step_up_at` on `AuthenticationContext`, uniform auth failure code, tenant-prefixed rate-limit keys; SMS OTP is not primary MFA
- Tenancy: `school_id`, `app.current_school_id`, app vs migrate roles; app role must not be `BYPASSRLS`

## Celery

JSON serialization only. Queues: `security`, `critical`, `notifications`, `general`,
`documents`, `reports`, `maintenance`. No business tasks are registered.

## What this does not do

No host selection, and no closing of `B-07`. `domains/organization/` is the only business domain; the
platform-core tenancy, identity and authorization modules and their migrations exist.
