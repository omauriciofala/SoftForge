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
- **CI:** the `docker-images` job builds all three images, validates the production compose file and the Caddyfile, and checks that the API image rejects insecure configuration and runs as non-root.

---

## 6. `agy1` Host Topology — Traefik → Caddy (`traefik` overlay network)

On the `agy1` host, **Traefik** (`traefik_traefik` in Docker Swarm) is the single TLS/HTTPS edge (ports `80`/`443`). SoftForge and Skills server blocks were removed from the host Nginx (`ADR-0015`), avoiding an extra proxy hop (`Traefik → Nginx → Caddy/Vite`):

```text
Internet
  → Traefik (TLS Let's Encrypt, `traefik` overlay network)
  → `softforge-prod-web:80` (Caddy) / `softforge-dev-web:5173` (Vite, on demand)
  → `api:8000` (FastAPI) or static SPA
```

- Local `docker-compose.agy1.yml` overrides (gitignored) keep `127.0.0.1:3010:80` (prod) and `127.0.0.1:3011:5173` (dev) bound to loopback only and attach the `web` service to `[default, traefik]` (`traefik` declared as `external: true`).
- The promotion script `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` idempotently ensures those network settings in production's `docker-compose.agy1.yml` on every release.
- Host operational helpers and sanitized Traefik examples live under `deploy/agy1/`.

---

## 7. On-Demand Dev Environment (`agy1`)

To save host memory, the `softforge-dev-*` stack stays **stopped by default** outside development and verification windows:

```bash
# Start dev stack, attach to traefik network, and wait for /health 200
bash deploy/agy1/dev-env.sh up

# Run guardrails (dev stack must be running before verify.py)
python3 tools/scripts/verify.py

# Stop dev containers preserving all volumes and data (`docker compose stop`)
bash deploy/agy1/dev-env.sh down

# Verify edge routing (pass --with-dev while dev is up; default checks stopped state)
bash deploy/agy1/verify-edge.sh
```

> [!IMPORTANT]
> Never run `docker volume prune` on `agy1`. For safe disk cleanup, use `docker builder prune -af && docker image prune -f`.
