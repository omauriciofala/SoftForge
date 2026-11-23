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
| `docker-compose.prod.yml` | Override de produção: stage `prod`, Caddy, nenhuma porta interna exposta |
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

alias dc='docker compose --env-file .env.prod -f docker-compose.yml -f docker-compose.prod.yml'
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
- **CI:** o job `docker-images` constrói as três imagens, valida o compose de produção e o Caddyfile e confirma que a imagem da API recusa configuração insegura e roda como não-root.

---

## 6. `agy1`: Traefik → API (SPA na API)

No servidor `agy1`, o **Traefik** (`traefik_traefik` em Docker Swarm) é a borda única TLS/HTTPS (portas `80`/`443`), sem Nginx e sem Caddy no caminho do SoftForge (`ADR-0016` / `UTV-QPC`):

```text
Internet
  → Traefik (TLS Let's Encrypt, Swarm, rede overlay `traefik`)
  → `softforge-prod-api:8000` / `softforge-dev-api:8000` (FastAPI + SPA estática)
```

- **Fronteira Traefik × Nginx (`agy1`):** o Traefik é a borda única para SoftForge e Skills (`softforge.redepronta.com`, `skills.redepronta.com`, `*.agy1.redepronta.com` e equivalentes `dev-*`). O serviço Nginx do host existe exclusivamente para outros sites **não-SoftForge** e nunca é atravessado pelo tráfego do SoftForge.
- **SPA servida pela API (`src/core/spa.py`):** quando `SERVE_SPA=true` e `WEB_DIST_DIR` existe, a API monta `/assets` com cache longo (`public, max-age=31536000, immutable`), serve `index.html` com `Cache-Control: no-cache` em `/` e nas rotas profundas da SPA (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com `404` JSON quando inexistentes.
- **Target `prod-spa`:** `apps/api/Dockerfile` usa contexto na raiz do repositório (`.`) com `apps/api/Dockerfile.dockerignore` em BuildKit e gera o estágio `prod-spa` (imagem da API não-root com `/app/web_dist` embarcado). Em `dev`, a API usa `target: dev` montando `./apps/web/dist:/app/web_dist:ro`.
- **Rede, Loopback e Templates Sanitizados:** o serviço `api` conecta-se às redes `[default, traefik, softforge-data]` (`traefik` e `softforge-data` declaradas como `external: true`) e mantém apenas `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) para diagnóstico local. Os arquivos reais com segredos e mounts locais (`.env`, `.env.prod` e `docker-compose.agy1.yml`) permanecem no `.gitignore`, enquanto os equivalentes sanitizados e o validador ficam versionados em `deploy/agy1/`:
  - `deploy/agy1/docker-compose.agy1.prod.example.yml` — override sanitizado de produção (`softforge-prod-*`, `prod-spa`, loopback `3010`, rede interna `softforge-data`);
  - `deploy/agy1/docker-compose.agy1.dev.example.yml` — override sanitizado de desenvolvimento (`3` containers padrão em `dev`: `api`, `worker`, `whatsapp-gateway`; `postgres`/`redis` sob `profiles: ["local-data"]`; rede `softforge-data`);
  - `deploy/agy1/softforge-site.example.yml` — routers/services dinâmicos sanitizados do Traefik apontando para `softforge-{prod,dev}-api:8000`;
  - `deploy/agy1/verify-topology.sh` — valida `docker compose ... config --quiet` (prod/dev/`--profile local-data`), `.gitignore` e ausência de credenciais;
  - `deploy/agy1/verify-data-isolation.sh` — valida isolamento de rede (`softforge-data`), isolamento de role/banco PostgreSQL (`softforge_dev` × `softforge_db`), Redis DB `1` × DB `0` e cobertura de `pg_dumpall`.
- **Camada de Dados Unificada com Isolamento Lógico (`ADR-0017`):**
  - Produção permanece no banco `softforge_db` e Redis DB `0`, enquanto desenvolvimento opera no banco dedicado `softforge_dev` (com role não-superuser `softforge_dev` proprietária de `public` e `whatsmeow` e bloqueada em `softforge_db`) e Redis DB `1`, conectados exclusivamente pela rede Docker interna `softforge-data` (`--internal`).
  - Backups diários (`pg_dumpall` + Redis `SAVE`) capturam automaticamente `softforge_db`, `softforge_dev` e DBs `0`/`1`.
- **Recriação em outro host:** consulte o passo a passo completo em `deploy/agy1/README.md` (rede overlay `traefik`, rede interna `softforge-data`, criação de `/var/repo/<dominio>/...`, cópia de `.env.prod.example` e `docker-compose.agy1.prod.example.yml` + validação com `verify-topology.sh`).
- **Promoção em produção:** `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` calcula a versão SemVer alvo da release e persiste `APP_VERSION` no `.env.prod` de produção antes de subir `softforge-prod-api`, atualiza `docker-compose.agy1.yml` de forma idempotente, executa pré-build de `api` e `worker`, desativa o container legado `web`, protege `postgres` e `redis` com `up -d --no-recreate` + `docker network connect` dinâmico para redes declaradas faltantes + espera explícita `healthy`, recria exclusivamente a camada de aplicação com `up -d --no-deps api worker whatsapp-gateway`, alterna os roteadores do Traefik e valida SPA + versão em `/health` com `EXPECTED_VERSION=<versão> deploy/agy1/verify-spa.sh prod`.
- **Política de disponibilidade e janelas de manutenção:**
  - Durante `--dry-run` e deploys normais, drift estrutural detectado via `docker compose up -d --dry-run postgres redis` emite `[AVISO]` sem recriar os dados e sem bloquear a atualização da API.
  - Recriações intencionais de `postgres`/`redis` exigem explicitamente a flag `--allow-data-recreate` (aceita por `atualizar-producao.sh` e `promover-versao.sh`), que executa em modo fail-fast o backup canônico `/home/mol/Dev/CoreDebian/.agents/skills/data-backup-ops/scripts/db-backup.sh` via `sudo` antes da janela de manutenção.
  - Como `softforge-prod-api` opera em réplica única no `agy1`, distinga sempre **"sem recriação dos serviços de dados"** (deploy padrão, com breve troca do container da API/Alembic) de **"janela de manutenção de dados"** (`--allow-data-recreate`), evitando alegações imprecisas de "zero downtime" absoluto.

---

## 7. Deploy standalone: Caddy opcional

Para implantações em VPS externas sem Traefik (topologia da Seção 1), o caminho standalone com Caddy permanece 100% funcional:

- `apps/api/Dockerfile` preserva o estágio `prod` sem bundle da SPA (`SERVE_SPA=false` por padrão).
- `docker-compose.prod.yml` usa `context: .`, `dockerfile: apps/api/Dockerfile`, `target: prod` para `api`/`worker` e mantém o serviço `web` com `apps/web/Dockerfile` e `deploy/caddy/Caddyfile`.
- No `agy1`, o serviço `web` fica preservado no `docker-compose.agy1.yml` sob `profiles: ["web"]` apenas como caminho rápido de rollback.

---

## 8. Ambiente Dev Sob Demanda (`agy1`)

Para preservar memória RAM no servidor, a stack `softforge-dev-*` (apenas 3 containers: `api`, `worker`, `whatsapp-gateway`) permanece **parada por padrão** fora das janelas de desenvolvimento e testes e utiliza os bancos isolados em `softforge-prod-postgres`/`softforge-prod-redis`:

```bash
# Validar templates sanitizados do compose, .gitignore e ausência de segredos
bash deploy/agy1/verify-topology.sh

# Compilar apps/web/dist (se ausente), garantir softforge-data, subir dev e aguardar /health 200
bash deploy/agy1/dev-env.sh up

# Validar isolamento lógico e de rede Postgres/Redis entre dev e prod
bash deploy/agy1/verify-data-isolation.sh

# Validar SPA servida pela API + rotas reservadas + ausência do container web
bash deploy/agy1/verify-spa.sh dev

# Executar guardrails completos (obrigatório dev ligado antes de verify.py)
python3 tools/scripts/verify.py

# Parar apenas containers dev (nunca afeta Postgres/Redis de produção)
bash deploy/agy1/dev-env.sh down

# Validar borda Traefik e higiene de disco com dev parado
bash deploy/agy1/verify-edge.sh
```

> [!IMPORTANT]
> Nunca execute `docker volume prune` no `agy1`. Para higiene de disco segura, utilize `docker builder prune -af && docker image prune -f`.
