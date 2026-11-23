# Production Deployment (VPS + Docker Compose + Caddy)

> **Target:** a VPS (Hetzner, DigitalOcean, Contabo…) running Docker Compose ≥ 2.24.
> Caddy sits in front, issues TLS automatically and is the **only** service exposed to the internet.

---

## 1. Architecture

```mermaid
flowchart LR
    U["User"] -->|"HTTPS 443"| C["web (Caddy + SPA)"]
    C -->|"/api/* and /health"| A["api (FastAPI, prod stage)"]
    A --> P[("postgres")]
    A --> R[("redis")]
    W["worker (Arq)"] --> P
    W --> R
    A <-->|"internal network"| G["whatsapp-gateway (Go)"]
```

| File | Role |
| :--- | :--- |
| `docker-compose.yml` | Base: local development (`docker compose up -d`) |
| `docker-compose.prod.yml` | Production override: `prod` stage, Caddy, no internal ports exposed |
| `deploy/caddy/Caddyfile` | Routing: `/api/*` → API, everything else → SPA |
| `.env.prod.example` | Secrets template. The real `.env.prod` is **never** committed |
| `apps/api/Dockerfile` | Multi-stage: `dev` (reload) and `prod` (no dev deps, non-root user, healthcheck) |
| `apps/web/Dockerfile` | Runs `tsc` typecheck → Vite build → static Caddy image |

---

## 2. First deployment

```bash
git clone <repo> softforge && cd softforge
cp .env.prod.example .env.prod && chmod 600 .env.prod
# Edit .env.prod: DOMAIN, SECRET_KEY, WHATSAPP_WEBHOOK_SECRET, POSTGRES_PASSWORD...
# Generate each secret with: openssl rand -hex 32

alias dc='docker compose --env-file .env.prod -f docker-compose.yml -f docker-compose.prod.yml'
dc up -d --build
dc run --rm api alembic upgrade heads
```

Prerequisites: the `DOMAIN` DNS record points to the VPS and ports 80/443 are open in the firewall.

## 3. Updates

```bash
git pull
dc up -d --build
dc run --rm api alembic upgrade heads
```

---

## 4. Configuration fail-fast

With `ENVIRONMENT=production`, both the API **and** the worker refuse to start if:

- `SECRET_KEY` or `WHATSAPP_WEBHOOK_SECRET` is empty, shorter than 32 characters, or a public value (code defaults, `.env.example`);
- `DEBUG=true`;
- `LOG_LEVEL=DEBUG`;
- `DATABASE_URL` uses the default password `softforge_secret`.

The error lists every problem at once without echoing the values. The rule lives in `apps/api/src/config.py` and is covered by `apps/api/tests/test_config.py`.

> [!WARNING]
> Before updating an environment that is already in production, check that its `.env` satisfies these rules. If it doesn't, the API container will not start.

---

## 5. Things to watch

- **Postgres password:** `POSTGRES_PASSWORD` is only applied when the `pgdata` volume is created. To change the password of an existing database, run `ALTER USER` before changing `.env.prod`.
- **`DATABASE_URL`:** compose builds it from `POSTGRES_*`. Do not set it in `.env.prod`.
- **WhatsApp:** the gateway stores the paired session in the `whatsapp_data` volume. It runs as a single instance (whatsmeow does not scale horizontally) and is not exposed: the API reaches it over the internal network.
- **Uploads:** stored in the `uploads` volume. Back it up together with `pgdata` and `whatsapp_data`.
- **Release version (`APP_VERSION`):** `docker-compose.yml` forwards `APP_VERSION` in `x-app-env` to both `api` and `worker`. In standalone deployments, set `APP_VERSION=1.2.3` in `.env.prod` or export it before running `dc up -d --build` (when blank, the API falls back deterministically to `apps/api/pyproject.toml` → `1.0.0`).
- **CI:** the `docker-images` job builds all three images, validates the production compose file and the Caddyfile, and checks that the API image rejects insecure configuration and runs as non-root.

---

## 6. `agy1`: Isolated Sandbox × `prod-spa` Staging × Production

On the `agy1` host, **Code Sandbox** and **Homologation Staging** are strictly split (`HT8-Q3E` / Mode B1), keeping **Traefik** (`traefik_traefik` on Docker Swarm) as the single TLS/HTTPS edge (ports `80`/`443`), with neither Nginx nor Caddy in front of SoftForge (`ADR-0016` / `UTV-QPC`):

```text
Code Sandbox (deploy/local/sandbox.sh)
  → 127.0.0.1:5173 (Vite HMR) + 127.0.0.1:3012 (API dev target --reload) + local Postgres/Redis (`softforge_sandbox`)
  → No Traefik, no `softforge-data`, no `/var/repo` (`REPO_ROOT=/app/.sandbox/repo`)

Staging & Production (Traefik → API prod-spa)
Internet
  → Traefik (TLS Let's Encrypt, Swarm, `traefik` overlay network)
  ├── `softforge-prod-api:8000` (via `softforge-prod_default` → `softforge-prod-postgres` [`softforge_db`] + `softforge-prod-redis` [DB 0])
  └── `softforge-dev-api:8000`  (on-demand Staging, `target: prod-spa`, `/var/repo/dev-softforge.redepronta.com` scoped)
        ├── `softforge-dev_default` → dedicated `softforge-dev-redis` (`0 MiB` when stopped)
        └── `softforge-data` (`Internal=true`) → `softforge-prod-postgres` (`softforge_dev`, `CONNECTION LIMIT 10` + timeouts)
```

- **Traefik vs. Nginx boundary (`agy1`):** Traefik is the sole edge for SoftForge and Skills Hub (`softforge.redepronta.com`, `skills.redepronta.com`, `*.agy1.redepronta.com`, and `dev-*` subdomains). The host Nginx instance serves exclusively **non-SoftForge** websites and SoftForge has zero dependency on Nginx.
- **SPA serving (`src/core/spa.py`):** when `SERVE_SPA=true` and `WEB_DIST_DIR` exists, FastAPI serves `/assets` with immutable long cache (`public, max-age=31536000, immutable`), serves `index.html` with `Cache-Control: no-cache` on `/` and SPA deep links (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.), and preserves `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp`, and `/s/*` with JSON `404` when missing.
- **Sandbox vs. `prod-spa` Staging:** `apps/api/Dockerfile` builds from the repository root (`.`) with BuildKit `apps/api/Dockerfile.dockerignore`. In **Sandbox** (`docker-compose.sandbox.yml`), `api` runs `target: dev` (`softforge-api:sandbox-dev`) and `web` runs Vite HMR (`127.0.0.1:5173`). In **Staging** and **Production**, `api` builds `target: prod-spa` (embedded `/app/web_dist`, non-root `app` user, no `/app` code bind mount). `verify.py`, `export_openapi.py`, and `migrate.py sql` target `softforge-sandbox-api` or fall back to `docker run --rm` on `softforge-api:sandbox-dev`, keeping Staging strictly `prod-spa`.
- **Network, `REPO_ROOT` & Sanitized Templates:** in `prod`, `api` attaches to `[default, traefik]` with `REPO_ROOT=/var/repo`; in `staging`, `[api, worker, whatsapp-gateway]` also attach to `softforge-data` (`external: true`, `Internal=true`) only for `softforge-prod-postgres` and mount solely `/var/repo/dev-softforge.redepronta.com` (`REPO_ROOT=/var/repo/dev-softforge.redepronta.com`). Loopback bindings: `3010` (prod), `3011` (staging), `3012` + `5173` (sandbox). Versioned templates:
  - `docker-compose.sandbox.yml` + `.env.sandbox.example` + `deploy/local/sandbox.sh` + `tools/scripts/seed_sandbox.py` — isolated disposable local code Sandbox;
  - `deploy/agy1/docker-compose.agy1.prod.example.yml` — sanitized production override (`softforge-prod-*`, `prod-spa`, loopback `3010`, `softforge-data` on `postgres` only);
  - `deploy/agy1/docker-compose.agy1.staging.example.yml` — sanitized on-demand Staging override (`4` default containers: `api prod-spa`, `worker prod`, `whatsapp-gateway`, dedicated `softforge-dev-redis`; `postgres` only under `profiles: ["local-data"]`; `/var/repo/dev-softforge.redepronta.com` scoped);
  - `deploy/agy1/softforge-site.example.yml` — sanitized Traefik dynamic routers/services targeting `softforge-{prod,dev}-api:8000`;
  - `deploy/agy1/verify-topology.sh` — validates standalone, sandbox, staging, and prod compose configs, `.gitignore` rules, and absence of secrets (runs automatically in CI and `tools/scripts/verify.py`);
  - `deploy/agy1/verify-data-isolation.sh` — validates `softforge-data` (`Internal=true`), PostgreSQL role/database isolation + resource guardrails on `softforge_dev`, physical Redis separation, scoped `REPO_ROOT` in staging, and `pg_dumpall` coverage (supports tolerant stopped-staging mode and `--require-staging`/`--require-dev`).
- **Hardened Data Tier (`ADR-0017` / `N2B-B5Q`):**
  - Production remains on `softforge_db` and `softforge-prod-redis` (DB `0`) over `softforge-prod_default`. Development runs on `softforge_dev` over internal `softforge-data` (`--internal`), using non-superuser role `softforge_dev` owning schemas `public` and `whatsmeow`, denied `CONNECT` on `softforge_db`, and constrained by resource guardrails (`CONNECTION LIMIT 10`, `statement_timeout='30s'`, `idle_in_transaction_session_timeout='60s'`, `lock_timeout='10s'`, `work_mem='4MB'`, `temp_file_limit='256MB'`). On the Redis tier, `dev` runs an isolated on-demand `softforge-dev-redis` container (`softforge-dev_redisdata` volume preserved, `0 MiB` when stopped).
  - Daily backups (`pg_dumpall` + Redis `SAVE`) automatically include `softforge_db`, `softforge_dev`, and roles.
- **Recreating on another host:** follow the step-by-step bootstrap runbook in `deploy/agy1/README.md` (creating the `traefik` overlay network, `softforge-data` internal network, `/var/repo/<domain>/...` bind mounts, copying `.env.prod.example` and `docker-compose.agy1.prod.example.yml`, and verifying with `verify-topology.sh`).
- **Production promotion:** `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` computes the target release SemVer tag and persists `APP_VERSION` in production `.env.prod` before starting `softforge-prod-api`, ensures `softforge-data` is wired only to `postgres` in `docker-compose.agy1.yml`, protects `postgres` and `redis` via `up -d --no-recreate` + dynamic `docker network connect`/`disconnect` + explicit `healthy` check, recreates only the application tier with `up -d --no-deps api worker whatsapp-gateway`, and then validates both SPA routing and the reported `/health` version via `EXPECTED_VERSION=<version> deploy/agy1/verify-spa.sh prod`.
- **Availability policy and maintenance windows:**
  - During `--dry-run` and standard promotions, structural drift detected by `docker compose up -d --dry-run postgres redis` prints an `[AVISO]` warning without recreating data services and without blocking API deploys.
  - Intentional `postgres`/`redis` recreation requires explicitly passing `--allow-data-recreate` (supported by both `atualizar-producao.sh` and `promover-versao.sh`), which runs the canonical `/home/mol/Dev/CoreDebian/.agents/skills/data-backup-ops/scripts/db-backup.sh` via `sudo` in fail-fast mode before entering the maintenance window.
  - Because `softforge-prod-api` runs as a single replica on `agy1`, clearly distinguish **"without recreating data services"** (standard deploy, still incurring brief API container swap/migrations) from **"data maintenance window"** (`--allow-data-recreate`), avoiding inaccurate absolute "zero downtime" claims.

---

## 7. Standalone Deployment: Optional Caddy

For standalone VPS deployments without Traefik (Section 1 topology), the Caddy path remains fully supported:

- `apps/api/Dockerfile` keeps the `prod` target without the embedded SPA (`SERVE_SPA=false` by default).
- `docker-compose.prod.yml` builds `api`/`worker` with `context: .`, `dockerfile: apps/api/Dockerfile`, `target: prod` and preserves the `web` Caddy service (`apps/web/Dockerfile` + `deploy/caddy/Caddyfile`).
- On `agy1`, the `web` service stays under `profiles: ["web"]` strictly as a quick rollback option.

---

## 8. Local Sandbox & On-Demand Staging (`agy1`)

For fast code iteration with hot-reload use `deploy/local/sandbox.sh` (`127.0.0.1:3012` API + `127.0.0.1:5173` Vite HMR, without Traefik or `/var/repo`). For homologation at `https://dev-softforge.redepronta.com` (`prod-spa`), the `softforge-dev-*` Staging stack (`4` containers: `api prod-spa`, `worker prod`, `whatsapp-gateway`, `softforge-dev-redis`) stays **stopped by default** and accesses only `softforge_dev` + scoped `/var/repo/dev-softforge.redepronta.com`:

```bash
# Validate sanitized compose templates (standalone, sandbox, staging, prod), .gitignore rules, and secret-free check
bash deploy/agy1/verify-topology.sh

# Start local code Sandbox (dev API :3012 + Vite HMR :5173 + local Postgres/Redis + idempotent seed)
bash deploy/local/sandbox.sh up
bash deploy/local/sandbox.sh down

# Build prod-spa + prod, start Staging (softforge-dev-*), run migrations, and wait for /health 200
bash deploy/agy1/staging-env.sh up

# Verify PostgreSQL/Redis isolation and scoped REPO_ROOT (--require-staging / --require-dev)
bash deploy/agy1/verify-data-isolation.sh --require-staging

# Verify SPA embedded in prod-spa, reserved API routes, and absence of web container
bash deploy/agy1/verify-spa.sh staging

# Run guardrails (delegates to softforge-sandbox-api or softforge-api:sandbox-dev image)
python3 tools/scripts/verify.py

# Stop Staging containers (never touches shared prod Postgres/Redis)
bash deploy/agy1/staging-env.sh down

# Verify edge routing and disk hygiene with Staging stopped
bash deploy/agy1/verify-edge.sh
```

> [!IMPORTANT]
> Never run `docker volume prune` on `agy1`. For safe disk cleanup, use `docker builder prune -af && docker image prune -f`.
