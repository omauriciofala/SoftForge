# Deploy em Produção (VPS + Docker Compose + Caddy)

> **Alvo:** uma VPS (Hetzner, DigitalOcean, Contabo…) com Docker Compose ≥ 2.24.
> O Caddy fica na frente, emite o TLS automaticamente e é o **único** serviço exposto à internet.

---

## 1. Arquitetura

```mermaid
flowchart LR
    U["Usuário"] -->|"HTTPS 443"| C["web (Caddy + SPA)"]
    C -->|"/api/* e /health"| A["api (FastAPI, stage prod)"]
    A --> P[("postgres")]
    A --> R[("redis")]
    W["worker (Arq)"] --> P
    W --> R
    A <-->|"rede interna"| G["whatsapp-gateway (Go)"]
```

| Arquivo | Função |
| :--- | :--- |
| `docker-compose.yml` | Base: desenvolvimento local (`docker compose up -d`) |
| `docker/compose.prod.yml` | Override de produção: stage `prod`, Caddy, nenhuma porta interna exposta |
| `deploy/caddy/Caddyfile` | Roteamento: `/api/*` → API, o resto → SPA |
| `.env.prod.example` | Template dos segredos. O `.env.prod` real **nunca** é versionado |
| `apps/api/Dockerfile` | Multi-stage: `dev` (reload) e `prod` (sem deps de dev, usuário não-root, healthcheck) |
| `apps/web/Dockerfile` | Typecheck `tsc` → build Vite → imagem Caddy estática |

---

## 2. Primeiro deploy

```bash
git clone <repo> softforge && cd softforge
cp .env.prod.example .env.prod && chmod 600 .env.prod
# Edite o .env.prod: DOMAIN, SECRET_KEY, WHATSAPP_WEBHOOK_SECRET, POSTGRES_PASSWORD...
# Gere cada segredo com: openssl rand -hex 32

alias dc='docker compose --env-file .env.prod -f docker/compose.prod.yml'
dc up -d --build
dc run --rm api alembic upgrade heads
```

Pré-requisitos: o DNS de `DOMAIN` aponta para a VPS e as portas 80/443 estão abertas no firewall.

## 3. Atualizações

```bash
git pull
dc up -d --build
dc run --rm api alembic upgrade heads
```

---

## 4. Fail-fast de configuração

Com `ENVIRONMENT=production`, a API **e** o worker se recusam a iniciar se:

- `SECRET_KEY` ou `WHATSAPP_WEBHOOK_SECRET` estiverem vazios, tiverem menos de 32 caracteres ou forem valores públicos (defaults do código, `.env.example`);
- `DEBUG=true`;
- `LOG_LEVEL=DEBUG`;
- a `DATABASE_URL` usar a senha padrão `softforge_secret`.

O erro lista todos os problemas de uma vez, sem ecoar os valores. A regra está em `apps/api/src/config.py` e é coberta por `apps/api/tests/test_config.py`.

> [!WARNING]
> Antes de atualizar um ambiente que já está em produção, confira se o `.env` dele atende a essas regras. Se não atender, o container da API não sobe.

---

## 5. Pontos de atenção

- **Senha do Postgres:** o `POSTGRES_PASSWORD` só é aplicado na criação do volume `pgdata`. Para trocar a senha de um banco existente, rode `ALTER USER` antes de alterar o `.env.prod`.
- **`DATABASE_URL`:** é montada pelo compose a partir de `POSTGRES_*`. Não a defina no `.env.prod`.
- **WhatsApp:** o gateway guarda a sessão pareada no volume `whatsapp_data`. Ele roda numa única instância (o whatsmeow não escala horizontalmente) e não fica exposto: a API fala com ele pela rede interna.
- **Uploads:** ficam no volume `uploads`. Inclua esse volume, junto com `pgdata` e `whatsapp_data`, na rotina de backup.
- **Versão da release (`APP_VERSION`):** `docker-compose.yml` propaga `APP_VERSION` em `x-app-env` para `api` e `worker`. Em deploys standalone, você pode definir `APP_VERSION=1.2.3` no `.env.prod` ou antes de `dc up -d --build` (vazio usa o fallback determinístico de `apps/api/pyproject.toml` → `1.0.0`).

---

## 6. API servindo a SPA atrás de um proxy próprio

Quando o servidor já tem um proxy (por exemplo, Traefik), a `api` pode entregar também a interface e dispensar o Caddy:

- **SPA servida pela API (`src/core/spa.py`):** quando `SERVE_SPA=true` e `WEB_DIST_DIR` existe, a API monta `/assets` com cache longo (`public, max-age=31536000, immutable`), serve `index.html` com `Cache-Control: no-cache` em `/` e nas rotas profundas da SPA (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com `404` JSON quando inexistentes.
- **Imagem:** `apps/api/Dockerfile` no estágio `prod-spa` embute a interface em `/app/web_dist` e roda com o usuário `app`, sem montar o código do servidor.
- **Exemplo completo:** `deploy/agy1/` é a publicação do servidor oficial do projeto e serve de referência; os passos estão em `deploy/agy1/README.md`.

---

## 7. Deploy standalone: Caddy opcional

Para implantações em VPS externas sem Traefik (topologia da Seção 1), o caminho standalone com Caddy permanece 100% funcional:

- `apps/api/Dockerfile` preserva o estágio `prod` sem bundle da SPA (`SERVE_SPA=false` por padrão).
- `docker/compose.prod.yml` usa `context: .`, `dockerfile: apps/api/Dockerfile`, `target: prod` para `api`/`worker` e mantém o serviço `web` com `apps/web/Dockerfile` e `deploy/caddy/Caddyfile`.

---

## 8. Desenvolvimento local

Para programar com recarga automática use `docker/dev.sh` (API em `127.0.0.1:3012` e interface em `127.0.0.1:5173`), sem proxy e sem `/var/repo`:

```bash
bash docker/dev.sh up
```

> [!IMPORTANT]
> Nunca execute `docker volume prune` no servidor: os volumes guardam o banco de dados. Para liberar disco, use `docker builder prune -af && docker image prune -f`.
