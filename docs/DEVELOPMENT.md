# Local development foundation

This is a local scaffold, not a production deployment. It contains four independent Django services, a minimal React shell, PostgreSQL 17 and local Caddy routing. Login and business features are not implemented. Do not use real tenant or financial data.

## Prerequisites

Install Docker with Compose. Python 3.13 managed by uv and Node 24 with npm remain useful for service-local work. Each backend has its own `pyproject.toml` and `uv.lock`; the frontend has `package-lock.json`.

Generate the ignored local secret files before the first Compose run:

```shell
python3 scripts/setup_dev_secrets.py
```

The command creates missing files under `.secrets/` with restrictive local permissions and never prints their values. It does not replace existing secrets. Existing entries must be current-user-owned, non-symlink regular files with mode `0600`; the directory must be current-user-owned with mode `0700`. Setup fails closed when those checks do not pass. `.env.example` contains non-secret local configuration; copy it to `.env` only to override the default Caddy port. Neither `.env` nor `.secrets/` belongs in Git.

## Docker Compose

From the repository root, run `docker compose up --build`. Caddy is the only published project entry point and binds to <http://127.0.0.1:8080/> by default. PostgreSQL, the frontend development server and all Django ports remain unpublished.

The temporary T03 development health routes are:

- Identity: <http://127.0.0.1:8080/dev/identity/health/live/>
- Tenancy: <http://127.0.0.1:8080/dev/tenancy/health/live/>
- Finance: <http://127.0.0.1:8080/dev/finance/health/live/>
- Notifications: <http://127.0.0.1:8080/dev/notifications/health/live/>

These direct service routes are local smoke-test adapters only. T06 will implement the approved Identity/Gateway routing and authenticated service boundary; do not treat `/dev/` paths as application API contracts.

PostgreSQL contains four databases owned by distinct, restricted login roles. Each Django container receives only its own database password and Django secret; the PostgreSQL container receives the initialization secrets. The database volume persists across ordinary `docker compose down` and container restarts. Stop with `docker compose down`; use `docker compose down --volumes` only when intentionally discarding all fictional local database contents and reinitialising roles. Source files are copied into images, so rebuild after changing them. These development servers are not production servers.

## T03 verification

With the stack running, the focused checks are:

```shell
python3 scripts/verify_database_isolation.py
python3 scripts/verify_database_persistence.py
python3 scripts/verify_local_routes.py
python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v
```

The isolation check confirms each service's database and restricted role, then attempts every prohibited service/database pairing. The persistence check writes fictional probe rows, restarts PostgreSQL, verifies them and drops the probe tables even after a failed verification, reporting cleanup failures separately. The routing check resolves Caddy's published port from Compose, then verifies the frontend, the four exact development routes, rejection of unintended routes beneath known and unknown services, and unpublished Compose ports. The focused unit checks exercise unsafe existing secret paths and failure-safe persistence cleanup without touching the real development secrets.

## Run without Docker

For each backend, change into `services/identity`, `services/tenancy`, `services/finance` or `services/notifications`, then run `uv sync --locked`, followed by `uv run --locked python manage.py runserver 127.0.0.1:8000` (choose distinct ports to run multiple services). Run `uv run --locked python manage.py test` from the service directory to check it. Without the Compose database environment variables, service-local commands retain the dummy backend so liveness tests do not require shared credentials. Use Compose for PostgreSQL integration checks. Identity defines a custom user model and its initial migration; no application migrations are automatically applied and authentication remains future work.

In `frontend`, run `npm ci`, then `npm run dev`; use `npm run build` to check the frontend build. Outside Compose, local development settings generate a temporary secret when `DJANGO_SECRET_KEY` is absent. Sessions and production configuration are not implemented; do not use these settings in production.

## T04 quality checks

Each backend lockfile includes its service-local development tools. From a service directory, run:

```shell
uv sync --locked --all-groups
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

From `frontend`, run:

```shell
npm ci
npm run lint
npm run format:check
npm run test:run
npm run build
npm run test:e2e
npm audit --audit-level=high
```

The Playwright command starts the built preview server and runs the browser smoke test. Install its Chromium runtime first with `npx playwright install --with-deps chromium` on a fresh machine.

The repository-level focused script checks and contract gate are:

```shell
python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v
python3 scripts/validate_contracts.py
```

The contract command currently fails by design because T01 records that `docs/API.md`, the OpenAPI documents and the versioned event schemas are not yet approved or present. Do not add placeholder contracts to make it pass. The presence gate requires the five approved OpenAPI 3.0.3 specifications (`identity.yaml`, `tenancy.yaml`, `finance.yaml`, `notifications.yaml` and `gateway.yaml`) and the architecture's eleven unique initial event identities plus `EventEnvelope`. The JSON Schema `title` is the canonical event identity used by this inventory check; every event schema must also identify itself with `$schema` and a versioned `$id` and declare an object type. Once those sources exist, CI also runs an OpenAPI validator and JSON Schema metaschema validation against the real files.

`.github/workflows/ci.yml` defines the four backend matrices, repository helper tests, frontend checks, browser smoke test, dependency audits, secret scanning and contract checks. Its disposable Compose job generates fictional secrets, builds and starts the stack, verifies database isolation and restart persistence plus exact routing and unpublished ports, and always removes its containers and database volume. External actions are pinned to reviewed immutable revisions and standalone audit/contract tools use explicit versions. A local workflow definition is not evidence of a green GitHub Actions run. Publishing a run requires separately authorised Git operations; until then the universal CI-green acceptance gate remains pending.
