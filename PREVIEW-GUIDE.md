# ZayClass OS - Prompt 6 founder preview guide

This guide is for a local, manual look at the application shell delivered in Prompt 6. It is a
development preview only. It is not a deployment guide and it is not a claim that the platform is
production-ready (`docs/deployment/PRODUCTION-READINESS.md` records that infrastructure is not
provisioned).

No real credential appears in this guide. Every value below is either a placeholder from the
committed `.env.example` or a value you choose for your own machine.

## 1. Start the local services

The repository ships a local-only compose file for PostgreSQL and Redis. Both bind to loopback, so
neither is advertised on the network.

```bash
# From the repository root
docker compose up -d
```

## 2. Load local settings

Settings read the process environment; they do not auto-load a dotenv file. Copy the committed
example and source it into the current shell.

```bash
cp .env.example .env
set -a
. ./.env
set +a
```

`.env` is not tracked in Git. If you prefer, export the same names by hand.

## 3. Prepare the database and frontend build

```bash
python3 manage.py migrate
npm ci --prefix frontend
npm run build --prefix frontend
```

The compiled modules under `web/static/web/js` are already committed, so the build is only needed
after you change a TypeScript source under `frontend/src`.

## 4. Start the application

```bash
python3 manage.py runserver 127.0.0.1:8000
```

## 5. URLs to open

Open these in a browser against `http://127.0.0.1:8000`:

- `/` - platform landing page, brand from configuration, links to both sign-in shells.
- `/login` - tenant sign-in shell.
- `/app/` - tenant shell (renders before the client resolves a session, then redirects to sign-in when there is none).
- `/platform/login` - platform operator sign-in shell.
- `/platform/` - platform shell.
- `/manifest.webmanifest` - per-origin web app manifest.
- `/service-worker.js` - conservative offline worker.

### Hosted MonkeyCode preview

When the repository is opened through the MonkeyCode online preview, the application is reached on a
per-session hostname shaped like `8000-<workspace-id>.monkeycode-ai.live`. Development settings accept
the preview domain and its subdomains automatically: `ALLOWED_HOSTS` gains `.monkeycode-ai.live` and
`CSRF_TRUSTED_ORIGINS` gains `https://*.monkeycode-ai.live`. The workspace id is not pinned, so a new
session keeps working. This is development-only - staging and production never admit the preview domain
unless a concrete host is listed explicitly. Set `DJANGO_MONKEYCODE_PREVIEW=false` to disable the
convenience.

## 6. Tenant host resolution locally

The host header decides the tenant, in this order: an exact match on a school custom domain, then
the first DNS label of the host as a school slug. With no school row seeded, every host renders the
generic shell with the platform brand. That is deliberate, not a failure: an unknown host is not a
host-enumeration oracle, and the interface never invents a school identity.

To preview school branding, seed one throwaway school and give it a local host:

```bash
python3 manage.py shell -c "from platform_core.tenancy.models import School; School.objects.get_or_create(slug='alpha', defaults={'name': 'Alpha Demo School'})"
```

Add the host to your hosts file (`/etc/hosts` on Linux and macOS):

```text
127.0.0.1 alpha.zayclass.test
```

Add `alpha.zayclass.test` to `DJANGO_ALLOWED_HOSTS` and restart the server, then open
`http://alpha.zayclass.test:8000/login`. The shell and the manifest should now show the seeded
school name alongside the platform brand. Delete the row when you are finished if you do not want it.

## 7. Screens you can inspect today

- Landing page, tenant sign-in and platform sign-in at three viewports.
- Tenant shell after signing in: capabilities list, active sessions with revoke, and the security card.
- Platform shell after signing in: the same shape with the control-plane wording and no tenant data.
- The two-factor lifecycle: request a code, enrol an authenticator, activate it, generate recovery
  codes and remove the factor. These call the endpoints delivered in Prompt 6C.
- Step-up: confirm a recent authentication code from the security card.
- Error and empty states: an empty capabilities list, an empty session list, and the uniform sign-in
  failure message.

Signing in for the MFA screens needs an account and a session in the local database. There is no
seed account and none is provided here.

The control plane now has one supported, operator-only local route from empty to usable:
`python3 manage.py bootstrap_platform_owner`, run on the application host or container shell as
recorded in `docs/decisions/ADR-0026-first-platform-principal-bootstrap.md`. It establishes the first
`PLATFORM_PRINCIPAL`, its confirmed TOTP factor and its Platform Owner authority, once, and refuses
afterwards. Run it locally, not over the network, and enrol the displayed one-time secret in an
authenticator when prompted; the secret is shown once and is never stored in plaintext. After it
succeeds you can exercise the platform sign-in and MFA screens, and provision further accounts
through the tenancy and identity services. Tenant accounts still have no seed and must be created
through those services.

## 8. What is intentionally not implemented

- No business modules: no students, results, finance, messaging or attendance surface exists yet.
- No sample school data. The shell carries no fake pupil, result, fee or message record.
- Authentication audit events are specified and required for the core-audit phase, but audit is not
  activated during Prompt 6 (recorded in `docs/PRODUCT_DECISIONS.md` as PD-038).
- Admin-assisted MFA recovery is deferred.
- Realtime transport is deferred to V2.
- Navigation shows nothing for an undelivered module; the `NAV_REGISTRY` stays empty until a module
  exists.
- Permission-aware navigation is a usability layer only. The API is the authorization boundary.

## 9. Suggested manual checks across viewports

Use 360x800, 768x1024, 1024x768 and 1440x900 and confirm: no horizontal scrolling, controls are
large enough to tap, text stays readable, the account menu opens and closes with mouse and keyboard,
form errors are visible and announced, focus is always visible, and the layout respects the
reduced-motion and focus settings of your operating system.

## 10. Stop the services

```bash
docker compose stop
```

## 11. Verification limitation

No browser engine (Chromium, Firefox or a Playwright bundle) and no automated accessibility engine
(such as axe) is installed in the development environment used to prepare Prompt 6. Automated
visual and contrast verification was therefore not performed, and nothing here claims it was. The
checks that do run are the hermetic document and asset checks, the server-rendered structural
accessibility tests, and the frontend unit tests. Your browser pass is the visual confirmation this
environment cannot provide.
