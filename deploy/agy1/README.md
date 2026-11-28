# Infraestrutura SoftForge no Servidor `agy1`

Este diretório documenta e automatiza a topologia final de borda e dados do SoftForge no servidor **`agy1`**, conforme o **`ADR-0016`** (`UTV-QPC`, borda `Traefik → API`) e o **`ADR-0017`** (`F9J-3V2`, Minimalismo Nível 2: camada de dados unificada com isolamento lógico e de rede).

---

## 1. Topologia Final (`Sandbox Isolado` × `Staging prod-spa` × `Produção`)

```text
Desenvolvimento Rápido (Sandbox Isolado — deploy/local/sandbox.sh)
  ├── Loopback exclusivo: 127.0.0.1:5173 (Vite HMR) + 127.0.0.1:3012 (API dev --reload)
  ├── Postgres (`softforge_sandbox`) + Redis locais em projeto `softforge-sandbox`
  └── Sem Traefik, sem `softforge-data`, sem `.env.prod` e sem `/var/repo` (`REPO_ROOT=/app/.sandbox/repo`)

Homologação & Produção (agy1 — Traefik → API + Redes Segregadas de Dados)
Internet
  → Traefik (TLS Let's Encrypt, Swarm, rede overlay `traefik`)
  ├── Produção: `softforge-prod-api:8000` (`target: prod-spa`, `REPO_ROOT=/var/repo`)
  │     └── rede `softforge-prod_default` (sem `softforge-data`)
  │           ├── `softforge-prod-postgres` (`softforge_db`, role `softforge`)
  │           └── `softforge-prod-redis`    (DB `0`, exclusivo produção)
  └── Staging (`dev-softforge.redepronta.com`): `softforge-dev-api:8000` (`target: prod-spa`, `staging-env.sh`)
        ├── `/var/repo` escopado somente para `/var/repo/dev-softforge.redepronta.com`
        ├── rede `softforge-dev_default` → `softforge-dev-redis` (`DB 0`, sob demanda, 0 MiB parado)
        └── rede interna `softforge-data` (`bridge`, `Internal=true`)
              └── `softforge-prod-postgres` (banco `softforge_dev` sob role `softforge_dev` com CONNECTION LIMIT 10 e timeouts)
```

- **Separação estrita `Sandbox` × `Staging` (`HT8-Q3E` — Modo B1):**
  - **Sandbox de Código (`docker-compose.sandbox.yml` + `deploy/local/sandbox.sh`):** sobe API (`target: dev`, `--reload`), Worker, Vite HMR (`web:5173`), Postgres e Redis locais no projeto `softforge-sandbox`, sem Traefik, sem `softforge-data` e sem `/var/repo`. Inclui seed idempotente (`tools/scripts/seed_sandbox.py`).
  - **Staging de Homologação (`docker-compose.agy1.staging.example.yml` + `deploy/agy1/staging-env.sh`):** serve `https://dev-softforge.redepronta.com` pelo Traefik com artefato real (`api` em `target: prod-spa` e `worker` em `target: prod`), `/var/repo` escopado exclusivamente em `/var/repo/dev-softforge.redepronta.com` (`REPO_ROOT` configurável), Redis dedicado (`softforge-dev-redis`) e banco `softforge_dev` via `softforge-data` (modo B1).
  - **Guardrails em `prod-spa` (`verify.py` / `export_openapi.py` / `migrate.py`):** os scripts priorizam `softforge-sandbox-api` e caem automaticamente no fallback `docker run --rm` sobre a imagem `softforge-api:sandbox-dev`, mantendo o Staging 100% puro em `prod-spa`.
- **Fronteira estrita `Traefik → API` vs. Nginx:** o **Traefik** (`traefik_traefik` em Docker Swarm, portas `80`/`443` com Let's Encrypt) é a borda única para o SoftForge e o Skills Hub (`softforge.redepronta.com`, `skills.redepronta.com`, `*.agy1.redepronta.com` e subdomínios `dev-*`). Os blocos antigos do SoftForge foram removidos do Nginx do host, que permanece ativo **exclusivamente para projetos não-SoftForge** (como `agy1.redepronta.com`). O SoftForge tem **zero dependência de Nginx** e o container Caddy (`web`) fica desativado via `profiles: ["web"]`.
- **Camada de dados endurecida e isolada (`ADR-0017` / `N2B-B5Q`):**
  - **Produção via `softforge-prod_default`:** os containers de produção (`softforge-prod-api`, `worker`, `whatsapp-gateway`) não definem `POSTGRES_HOST`/`REDIS_HOST` no `.env.prod` e comunicam-se com `softforge-prod-postgres` (`softforge_db`) e `softforge-prod-redis` (DB `0`) diretamente pela rede interna `softforge-prod_default`.
  - **PostgreSQL compartilhado com guardrails rígidos (`softforge-prod-postgres` / `pgvector/pgvector:pg16`):** produção utiliza `softforge_db` (preservando integração com `softforge-pty-bridge.py`), com `REVOKE ALL ON DATABASE softforge_db FROM PUBLIC`. O ambiente de **Staging** acessa exclusivamente o banco `softforge_dev` através da ponte interna `softforge-data` (`--internal`), utilizando a role **não-superuser** `softforge_dev` (dona dos schemas `public` e `whatsmeow`), bloqueada em `softforge_db` e limitada por recurso (`CONNECTION LIMIT 10`, `statement_timeout = '30s'`, `idle_in_transaction_session_timeout = '60s'`, `lock_timeout = '10s'`, `work_mem = '4MB'`, `temp_file_limit = '256MB'`).
  - **Isolamento físico de Redis (`softforge-prod-redis` vs. `softforge-dev-redis`):** cada ambiente opera sua própria instância Redis na respectiva rede padrão (`softforge-prod_default` e `softforge-dev_default`), sem compartilhar instância nem anexar Redis à `softforge-data`. Quando Staging está parado (`staging-env.sh down`), `softforge-dev-redis` consome `0 MiB` de RAM e preserva o volume `softforge-dev_redisdata`.
  - **Rede interna `softforge-data` (`Internal=true`):** bridge interna sem acesso à internet e segregada do `traefik`, conectando exclusivamente `softforge-prod-postgres` ↔ `{softforge-dev-api, softforge-dev-worker, softforge-dev-whatsapp-gateway}`.
  - **Cobertura de backup (`db-backup.sh`):** como `db-backup.sh` executa `pg_dumpall` em `softforge-prod-postgres` e `SAVE` no Redis, produção (`softforge_db`), staging (`softforge_dev`) e roles são incluídos automaticamente no backup diário.
- **API servindo a SPA (`SERVE_SPA=true`):** `src.core.spa.mount_spa()` serve `/assets` com cache longo (`max-age=31536000, immutable`), entrega `index.html` (`Cache-Control: no-cache`) em `/` e nas rotas profundas da SPA (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com 404 JSON quando inexistentes.
- **Rede overlay `traefik` (`Attachable=true`):** `softforge-prod-api` e `softforge-dev-api` comunicam-se diretamente com o Traefik dentro da rede `traefik`. As portas `127.0.0.1:3010:8000` (prod), `127.0.0.1:3011:8000` (staging) e `127.0.0.1:3012:8000` + `127.0.0.1:5173` (sandbox) ficam restritas a loopback.
- **Caddy opcional (deploy standalone):** `apps/api/Dockerfile` mantém o target `prod` (sem SPA), `docker-compose.prod.yml` preserva o serviço `web` com `deploy/caddy/Caddyfile` e `apps/web/Dockerfile` para VPS externas sem Traefik.

---

## 2. Templates Sanitizados Versionados vs. Arquivos Locais Ignorados

Os arquivos reais com segredos e overrides específicos da máquina permanecem fora do Git via `.gitignore` (`.env`, `.env.prod`, `docker-compose.agy1.yml`). Para tornar a topologia auditável e reprodutível em qualquer servidor, este diretório mantém templates sanitizados sem credenciais:

| Artefato | Papel | Versionado no Git? |
| :--- | :--- | :--- |
| [`../../docker-compose.sandbox.yml`](../../docker-compose.sandbox.yml) | Overlay sanitizado do **Sandbox de Código** (`target: dev`, API `:3012` + Vite `:5173`, Postgres/Redis locais, sem Traefik/`/var/repo`) | Sim |
| [`../../.env.sandbox.example`](../../.env.sandbox.example) | Variáveis padrão do Sandbox local (`.env.sandbox` criado automaticamente por `sandbox.sh` e ignorado no Git) | Sim |
| [`docker-compose.agy1.prod.example.yml`](./docker-compose.agy1.prod.example.yml) | Override sanitizado de produção (`softforge-prod-*`, `target: prod-spa`, loopback `3010`, `traefik` + `softforge-data` apenas em `postgres`) | Sim |
| [`docker-compose.agy1.staging.example.yml`](./docker-compose.agy1.staging.example.yml) | Override sanitizado de **Staging** sob demanda (`4` containers: `api prod-spa`, `worker prod`, `whatsapp-gateway`, `softforge-dev-redis` dedicado; `/var/repo/dev-softforge.redepronta.com` escopado) | Sim |
| [`softforge-site.example.yml`](./softforge-site.example.yml) | Configuração dinâmica sanitizada do Traefik (`softforge-site.yml` + `skills-site.yml`) apontando para `softforge-{prod,dev}-api:8000` | Sim |
| [`verify-data-isolation.sh`](./verify-data-isolation.sh) | Verificador determinístico de `softforge-data`, guardrails `pg_roles` (`softforge_dev`), isolamento físico Redis, `REPO_ROOT` escopado em staging e modo tolerante / `--require-staging` | Sim |
| `.env.prod.example` / `.env.example` / `.env.sandbox.example` | Templates de variáveis de ambiente | Sim |
| `docker-compose.agy1.yml` / `.env.prod` / `.env` / `.env.sandbox` | Overrides locais e segredos reais em execução | **Não (`.gitignore`)** |

### Matriz de Especificidades do `agy1` vs. Outro Host

| Aspecto | Configuração no `agy1` | Como adaptar em outro host |
| :--- | :--- | :--- |
| Nomes dos containers | `softforge-prod-*` (5), `softforge-dev-*` Staging (4 sob demanda) e `softforge-sandbox-*` Sandbox | Manter prefixos distintos ou usar Sandbox isolado para desenvolvimento rápido |
| Banco / Redis | Prod: `softforge_db` + `softforge-prod-redis` · Staging: `softforge_dev` + `softforge-dev-redis` · Sandbox: `softforge_sandbox` + Redis locais | Omitir `POSTGRES_HOST`/`REDIS_HOST` para usar `postgres`/`redis` locais standalone |
| Portas loopback na API | `127.0.0.1:3010:8000` (prod), `127.0.0.1:3011:8000` (staging), `127.0.0.1:3012:8000` + `:5173` (sandbox) | Ajustar `SANDBOX_*_PORT` em `.env.sandbox` ou `3010`/`3011` se ocupadas |
| Acervo persistente (`REPO_ROOT`) | Prod: `/var/repo/softforge.redepronta.com` · Staging: `/var/repo/dev-softforge.redepronta.com` (escopado) · Sandbox: `/app/.sandbox/repo` | Ajustar `REPO_ROOT` no compose/env e criar diretório equivalente para o UID `10001` (`app`) |
| Redes externas do compose | `traefik` (overlay Swarm attachable) + `softforge-data` (bridge `--internal`) | Criar com `docker network create --driver overlay --attachable traefik` e `--driver bridge --internal softforge-data` |
| Roteamento dinâmico Traefik | `/srv/docker/core/traefik/dynamic/{softforge-site,skills-site}.yml` | Substituir `Host(...)` e `certResolver` pelos domínios do novo servidor |

Em produção no `agy1`, o script `/home/mol/Dev/CoreDebian/scripts/host/atualizar-producao.sh` preserva essas configurações em `/var/www/softforge.redepronta.com/docker-compose.agy1.yml` e separa estritamente a **camada de dados** (`postgres`, `redis`) da **camada de aplicação** (`api`, `worker`, `whatsapp-gateway`).

### Promoção Protegida, Janela de Manutenção e Política de Disponibilidade

1. **Proteção da camada de dados por padrão (promoções rotineiras):**
   - `atualizar-producao.sh` detecta drift de composição via `docker compose ... up -d --dry-run postgres redis` (tanto no `--dry-run` do script quanto na promoção real) e emite `[AVISO]` sem bloquear o deploy da API caso exista mudança pendente em `postgres`/`redis`.
   - Em deploys normais, os serviços de dados são garantidos com `up -d --no-recreate postgres redis`, redes declaradas faltantes são conectadas **a quente** via `docker network connect` (lendo `docker compose ... config --format json`) e o script aguarda `softforge-prod-postgres` e `softforge-prod-redis` ficarem `healthy` antes de subir exclusivamente a aplicação (`up -d --no-deps api worker whatsapp-gateway`).
2. **Janela de manutenção intencional (`--allow-data-recreate`):**
   - Quando houver mudança estrutural que realmente exija recriar `softforge-prod-postgres` ou `softforge-prod-redis` (ex.: upgrade de imagem ou flags de inicialização), execute `/home/mol/Dev/CoreDebian/scripts/host/atualizar-producao.sh --allow-data-recreate softforge.redepronta.com` (flag também aceita e repassada por `promover-versao.sh`).
   - Com `--allow-data-recreate`, o script exige que o backup canônico completo (`/home/mol/Dev/CoreDebian/.agents/skills/data-backup-ops/scripts/db-backup.sh`) conclua via `sudo` em modo **fail-fast** antes de recriar `postgres`/`redis`.
3. **Política de comunicação de disponibilidade (réplica única):**
   - Como `softforge-prod-api` roda em réplica única no `agy1`, **evite afirmar "zero downtime" absoluto** em notas de release ou ADRs.
   - Em promoções normais há **ausência de recriação dos serviços de dados (`postgres`/`redis`)** e breve janela de troca/migração apenas da API; em deploys com `--allow-data-recreate` trata-se explicitamente de **janela de manutenção de dados**.

---

## 3. Sandbox de Código (`sandbox.sh`) e Staging Sob Demanda (`staging-env.sh`)

### 3.1. Sandbox de Código Local (`deploy/local/sandbox.sh`)

Para ciclo rápido de desenvolvimento (`uvicorn --reload` + Vite HMR) totalmente isolado de Traefik, `/var/repo` e `softforge_db`:

```bash
# Subir sandbox (cria .env.sandbox, sobe postgres/redis/api:3012/worker/vite:5173, aplica migrações e seed)
bash deploy/local/sandbox.sh up

# Reaplicar seed idempotente (admin@sandbox.local / Sandbox123!)
bash deploy/local/sandbox.sh seed

# Parar apenas containers do sandbox (preserva volumes softforge-sandbox_*)
bash deploy/local/sandbox.sh down

# Resetar banco/volumes exclusivos do sandbox (sem afetar staging/produção)
bash deploy/local/sandbox.sh reset
```

### 3.2. Staging de Homologação (`deploy/agy1/staging-env.sh`)

A stack de staging `softforge-dev-*` (4 containers: `api` `prod-spa`, `worker` `prod`, `whatsapp-gateway`, `softforge-dev-redis`) permanece **parada por padrão** fora das janelas de homologação e utiliza `softforge-prod-postgres` (`softforge_dev`) via `softforge-data` com `/var/repo/dev-softforge.redepronta.com` escopado:

```bash
# Compilar prod-spa + prod, subir os 4 containers de staging, rodar alembic e validar Traefik
bash deploy/agy1/staging-env.sh up

# Subir rapidamente sem rebuild quando a imagem prod-spa já estiver atualizada
bash deploy/agy1/staging-env.sh up --no-build

# Parar apenas containers de staging usando `docker compose stop` (preserva volumes e nunca para dados de prod)
bash deploy/agy1/staging-env.sh down

# Consultar estado dos containers softforge-dev-*
bash deploy/agy1/staging-env.sh status
```

> **Compatibilidade:** `deploy/agy1/dev-env.sh` permanece como wrapper deprecado encaminhando para `staging-env.sh` com aviso em `stderr`. Para rodar `verify.py` com Staging puro em `prod-spa`, mantenha a imagem `softforge-api:sandbox-dev` gerada via `sandbox.sh up`.

---

## 4. Verificação Determinística (`verify-topology.sh`, `verify-data-isolation.sh`, `verify-spa.sh` e `verify-edge.sh`)

```bash
# Validar standalone, sandbox, staging e prod + .gitignore e ausência de segredos (CI + verify.py)
bash deploy/agy1/verify-topology.sh

# Modo padrão (tolerante com staging parado): valida softforge-data, prod fora de softforge-data no Redis,
# guardrails pg_roles de softforge_dev, pg_dumpall e volumes; se staging=0, pula etapas 3-4a com [AVISO]
bash deploy/agy1/verify-data-isolation.sh

# Modo estrito (exige os 4 containers de staging ativos e valida runtime + Redis isolado + REPO_ROOT escopado)
bash deploy/agy1/verify-data-isolation.sh --require-staging

# Validar SPA servida pela API + rotas reservadas + ausência do container web
bash deploy/agy1/verify-spa.sh staging
bash deploy/agy1/verify-spa.sh prod

# Validar borda Traefik e higiene de disco com staging parado
bash deploy/agy1/verify-edge.sh
```

Ciclo oficial de verificação Sandbox + Staging:

```bash
bash deploy/agy1/verify-topology.sh && \
bash deploy/local/sandbox.sh up && \
curl -fsS http://127.0.0.1:3012/health && \
curl -fsS http://127.0.0.1:5173/ >/dev/null && \
bash deploy/local/sandbox.sh down && \
bash deploy/agy1/staging-env.sh up && \
bash deploy/agy1/verify-spa.sh staging && \
bash deploy/agy1/verify-data-isolation.sh --require-staging && \
python3 tools/scripts/verify.py && \
bash deploy/agy1/staging-env.sh down
```

---

## 5. Runbook: Recriação da Topologia do Zero em Outro Host

Siga os passos abaixo para reproduzir a topologia `Traefik → API` em um novo servidor Linux com Docker Engine e Docker Compose ≥ `2.24`:

1. **Inicializar rede externa `traefik` e serviço Traefik:**
   ```bash
   # Caso utilize Docker Swarm (padrão do agy1):
   docker swarm init
   docker network create --driver overlay --attachable traefik
   # Suba seu container/stack Traefik anexado à rede `traefik` com certResolver `le`
   ```
2. **Provisionar diretórios persistentes de acervo (`/var/repo/`):**
   ```bash
   sudo mkdir -p /var/repo/meu-dominio.com/{uploads,whatsapp,whatsapp-media,backups}
   ```
3. **Clonar o repositório e gerar arquivos locais não versionados:**
   ```bash
   git clone <repo-url> softforge && cd softforge
   cp .env.prod.example .env.prod && chmod 600 .env.prod
   # Gere SECRET_KEY, WHATSAPP_WEBHOOK_SECRET e POSTGRES_PASSWORD com: openssl rand -hex 32
   cp deploy/agy1/docker-compose.agy1.prod.example.yml docker-compose.agy1.yml
   # Se o domínio não for softforge.redepronta.com, atualize os bind mounts em /var/repo/... no docker-compose.agy1.yml
   ```
4. **Configurar provedor dinâmico do Traefik:**
   - Copie [`softforge-site.example.yml`](./softforge-site.example.yml) para a pasta de arquivos dinâmicos do Traefik, ajuste os `Host(...)` e mantenha os upstreams apontando diretamente para `http://softforge-prod-api:8000` (sem Nginx nem Caddy intermediários).
5. **Validar templates, subir stack e rodar migrações:**
   ```bash
   bash deploy/agy1/verify-topology.sh
   docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d --build
   docker exec -w /app softforge-prod-api alembic upgrade heads
   curl -fsS http://127.0.0.1:3010/health
   ```
6. **Ambiente `staging` adicional no mesmo host (opcional):** repita o clone em diretório separado, copie [`docker-compose.agy1.staging.example.yml`](./docker-compose.agy1.staging.example.yml) para `docker-compose.agy1.yml` (ajustando `/var/repo/dev-...` e `REPO_ROOT`) e gerencie sob demanda com `bash deploy/agy1/staging-env.sh up|down|status`. Para desenvolvimento diário isolado, prefira `bash deploy/local/sandbox.sh up`.

---

## 6. Higiene de Disco

- Para recuperar cache de build e imagens órfãs sem afetar dados:
  ```bash
  docker builder prune -af && docker image prune -f
  ```
- **NUNCA execute `docker volume prune`:** os volumes Docker armazenam bancos PostgreSQL (`pgdata`), Redis (`redisdata`) e configurações persistentes.

---

## 7. Rollback

Em caso de necessidade de retornar temporariamente ao Caddy em `prod` ou `dev`:

1. Parar o container `api` correspondente (evita conflito de porta `3010`/`3011`):
   ```bash
   docker compose -p softforge-<env> --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml stop api
   ```
2. Subir o serviço `web` com `--profile web`:
   ```bash
   docker compose -p softforge-<env> --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml --profile web up -d web
   ```
3. Restaurar os arquivos de Traefik (`/srv/docker/core/traefik/dynamic/{softforge-site,skills-site}.yml`) e `docker-compose.agy1.yml` a partir do backup em `/var/repo/dev-softforge.redepronta.com/backups/utv-qpc-*`.
4. Subir novamente `docker compose ... up -d` e validar `/health`. Nenhum dado ou schema é alterado.

### Rollback do Minimalismo Nível 2 (`dev` com Postgres local dedicado)

Caso seja necessário retornar o ambiente `dev` ao container Postgres local isolado (`softforge-dev-redis` já é dedicado no perfil padrão):

1. Restaurar `.env.prod` e `docker-compose.agy1.yml` em `/var/www/dev-softforge.redepronta.com` a partir de `/var/repo/dev-softforge.redepronta.com/backups/f9j-3v2-pre-cutover/`.
2. Subir o serviço `postgres` local utilizando os volumes `softforge-dev_pgdata` e `softforge-dev_redisdata` preservados:
   ```bash
   COMPOSE_PROFILES=local-data docker compose -p softforge-dev --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d
   ```
