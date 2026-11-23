# Infraestrutura SoftForge no Servidor `agy1`

Este diretório documenta e automatiza a topologia final de borda e dados do SoftForge no servidor **`agy1`**, conforme o **`ADR-0016`** (`UTV-QPC`, borda `Traefik → API`) e o **`ADR-0017`** (`F9J-3V2`, Minimalismo Nível 2: camada de dados unificada com isolamento lógico e de rede).

---

## 1. Topologia Final (`Traefik → API → softforge-data`)

```text
Internet
  → Traefik (TLS Let's Encrypt, Swarm, portas 80/443, rede overlay `traefik`)
  → `softforge-prod-api:8000` / `softforge-dev-api:8000` (FastAPI + SPA estática)
  → rede interna `softforge-data` (`bridge`, `Internal=true`)
      ├── `softforge-prod-postgres` (prod: banco `softforge_db` | dev: banco `softforge_dev` via role não-superuser `softforge_dev`)
      └── `softforge-prod-redis`    (prod: DB `0` | dev: DB `1`)
```

- **Fronteira estrita `Traefik → API` vs. Nginx:** o **Traefik** (`traefik_traefik` em Docker Swarm, portas `80`/`443` com Let's Encrypt) é a borda única para o SoftForge e o Skills Hub (`softforge.redepronta.com`, `skills.redepronta.com`, `*.agy1.redepronta.com` e subdomínios `dev-*`). Os blocos antigos do SoftForge foram removidos do Nginx do host, que permanece ativo **exclusivamente para projetos não-SoftForge** (como `agy1.redepronta.com`). O SoftForge tem **zero dependência de Nginx** e o container Caddy (`web`) fica desativado via `profiles: ["web"]`.
- **Camada de dados unificada com isolamento rígido (`ADR-0017`):**
  - **PostgreSQL compartilhado (`softforge-prod-postgres` / `pgvector/pgvector:pg16`):** produção utiliza o banco `softforge_db` (preservando integração com `softforge-pty-bridge.py`), com `REVOKE ALL ON DATABASE softforge_db FROM PUBLIC`. O ambiente `dev` utiliza o banco dedicado `softforge_dev` sob role dedicada **não-superuser** `softforge_dev` (dona dos schemas `public` e `whatsmeow`), bloqueada pelo PostgreSQL contra qualquer tentativa de conexão em `softforge_db`.
  - **Redis compartilhado (`softforge-prod-redis` / `redis:7-alpine`):** produção opera no **DB `0`** e desenvolvimento no **DB `1`** (`REDIS_DB=1`).
  - **Rede interna `softforge-data`:** bridge interna (`--internal`), sem acesso à internet e segregada da rede `traefik`, conectando exclusivamente os serviços que precisam da camada de dados.
  - **Cobertura de backup (`db-backup.sh`):** como `db-backup.sh` executa `pg_dumpall` em `softforge-prod-postgres` e `SAVE` em `softforge-prod-redis`, produção (`softforge_db`), desenvolvimento (`softforge_dev`), roles e Redis DBs `0`/`1` são incluídos automaticamente no backup diário.
- **API servindo a SPA (`SERVE_SPA=true`):** `src.core.spa.mount_spa()` serve `/assets` com cache longo (`max-age=31536000, immutable`), entrega `index.html` (`Cache-Control: no-cache`) em `/` e nas rotas profundas da SPA (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com 404 JSON quando inexistentes.
- **Rede overlay `traefik` (`Attachable=true`):** `softforge-prod-api` e `softforge-dev-api` comunicam-se diretamente com o Traefik dentro da rede `traefik`. As portas `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) ficam restritas a loopback apenas para diagnóstico local.
- **Caddy opcional (deploy standalone):** `apps/api/Dockerfile` mantém o target `prod` (sem SPA), `docker-compose.prod.yml` preserva o serviço `web` com `deploy/caddy/Caddyfile` e `apps/web/Dockerfile` para VPS externas sem Traefik.

---

## 2. Templates Sanitizados Versionados vs. Arquivos Locais Ignorados

Os arquivos reais com segredos e overrides específicos da máquina permanecem fora do Git via `.gitignore` (`.env`, `.env.prod`, `docker-compose.agy1.yml`). Para tornar a topologia auditável e reprodutível em qualquer servidor, este diretório mantém templates sanitizados sem credenciais:

| Artefato | Papel | Versionado no Git? |
| :--- | :--- | :--- |
| [`docker-compose.agy1.prod.example.yml`](./docker-compose.agy1.prod.example.yml) | Override sanitizado de produção (`softforge-prod-*`, `target: prod-spa`, loopback `3010`, rede `traefik` + `softforge-data`) | Sim |
| [`docker-compose.agy1.dev.example.yml`](./docker-compose.agy1.dev.example.yml) | Override sanitizado de dev sob demanda (`3` containers: `api`, `worker`, `whatsapp-gateway`; `postgres`/`redis` em `profiles: ["local-data"]`; rede `softforge-data`) | Sim |
| [`softforge-site.example.yml`](./softforge-site.example.yml) | Configuração dinâmica sanitizada do Traefik (`softforge-site.yml` + `skills-site.yml`) apontando para `softforge-{prod,dev}-api:8000` | Sim |
| [`verify-data-isolation.sh`](./verify-data-isolation.sh) | Verificador determinístico de rede `softforge-data`, isolamento Postgres (`softforge_dev` × `softforge_db`), Redis DB `1` × `0` e `pg_dumpall` | Sim |
| `.env.prod.example` / `.env.example` | Templates de variáveis de ambiente | Sim |
| `docker-compose.agy1.yml` / `.env.prod` / `.env` | Overrides locais e segredos reais em execução | **Não (`.gitignore`)** |

### Matriz de Especificidades do `agy1` vs. Outro Host

| Aspecto | Configuração no `agy1` | Como adaptar em outro host |
| :--- | :--- | :--- |
| Nomes dos containers | `softforge-prod-*` (5) e `softforge-dev-*` (3: `api`, `worker`, `whatsapp-gateway`) | Manter prefixo distinto ou ajustar se hospedar apenas 1 stack |
| Banco / Redis | Prod: `softforge_db` / DB `0` · Dev: `softforge_dev` (`softforge_dev`) / DB `1` | Omitir `POSTGRES_HOST`/`REDIS_HOST` para usar `postgres`/`redis` locais standalone |
| Portas loopback na API | `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) | Ajustar se portas `3010`/`3011` já estiverem ocupadas |
| Acervo persistente em disco | `/var/repo/<dominio>/{uploads,whatsapp,whatsapp-media,backups}` + `/var/repo:/var/repo` | Criar diretório equivalente com permissão de gravação para o UID do container (`appuser`) |
| Redes externas do compose | `traefik` (overlay Swarm attachable) + `softforge-data` (bridge `--internal`) | Criar com `docker network create --driver overlay --attachable traefik` e `--driver bridge --internal softforge-data` |
| Roteamento dinâmico Traefik | `/srv/docker/core/traefik/dynamic/{softforge-site,skills-site}.yml` | Substituir `Host(...)` e `certResolver` pelos domínios do novo servidor |

Em produção no `agy1`, o script `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` preserva essas configurações em `/var/www/softforge.redepronta.com/docker-compose.agy1.yml` e separa estritamente a **camada de dados** (`postgres`, `redis`) da **camada de aplicação** (`api`, `worker`, `whatsapp-gateway`).

### Promoção Protegida, Janela de Manutenção e Política de Disponibilidade

1. **Proteção da camada de dados por padrão (promoções rotineiras):**
   - `atualizar-producao.sh` detecta drift de composição via `docker compose ... up -d --dry-run postgres redis` (tanto no `--dry-run` do script quanto na promoção real) e emite `[AVISO]` sem bloquear o deploy da API caso exista mudança pendente em `postgres`/`redis`.
   - Em deploys normais, os serviços de dados são garantidos com `up -d --no-recreate postgres redis`, redes declaradas faltantes são conectadas **a quente** via `docker network connect` (lendo `docker compose ... config --format json`) e o script aguarda `softforge-prod-postgres` e `softforge-prod-redis` ficarem `healthy` antes de subir exclusivamente a aplicação (`up -d --no-deps api worker whatsapp-gateway`).
2. **Janela de manutenção intencional (`--allow-data-recreate`):**
   - Quando houver mudança estrutural que realmente exija recriar `softforge-prod-postgres` ou `softforge-prod-redis` (ex.: upgrade de imagem ou flags de inicialização), execute `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh --allow-data-recreate softforge.redepronta.com` (flag também aceita e repassada por `promover-versao.sh`).
   - Com `--allow-data-recreate`, o script exige que o backup canônico completo (`/home/mol/Dev/CoreDebian/.agents/skills/data-backup-ops/scripts/db-backup.sh`) conclua via `sudo` em modo **fail-fast** antes de recriar `postgres`/`redis`.
3. **Política de comunicação de disponibilidade (réplica única):**
   - Como `softforge-prod-api` roda em réplica única no `agy1`, **evite afirmar "zero downtime" absoluto** em notas de release ou ADRs.
   - Em promoções normais há **ausência de recriação dos serviços de dados (`postgres`/`redis`)** e breve janela de troca/migração apenas da API; em deploys com `--allow-data-recreate` trata-se explicitamente de **janela de manutenção de dados**.

---

## 3. Ambiente `dev` Sob Demanda (`dev-env.sh`)

A stack `softforge-dev-*` (3 containers: `api`, `worker`, `whatsapp-gateway`) permanece **parada por padrão** fora das janelas de desenvolvimento e testes e consome os serviços de dados compartilhados via `softforge-data`:

```bash
# Subir dev (garante softforge-data, valida prod-postgres/redis, compila SPA se ausente e sobe 3 containers)
bash deploy/agy1/dev-env.sh up

# Recompilar a SPA explicitamente ao subir dev
bash deploy/agy1/dev-env.sh up --build-web

# Parar apenas containers dev usando `docker compose stop` (preserva volumes e nunca para dados de prod)
bash deploy/agy1/dev-env.sh down

# Consultar estado dos containers softforge-dev-*
bash deploy/agy1/dev-env.sh status
```

> **Importante:** execute sempre `bash deploy/agy1/dev-env.sh up` antes de testar rotas locais ou rodar `python3 tools/scripts/verify.py`.

---

## 4. Verificação Determinística (`verify-topology.sh`, `verify-data-isolation.sh`, `verify-spa.sh` e `verify-edge.sh`)

```bash
# Validar templates sanitizados do compose, .gitignore e ausência de segredos
bash deploy/agy1/verify-topology.sh

# Validar isolamento Postgres (softforge_dev vs softforge_db), Redis (DB 1 vs DB 0) e rede softforge-data
bash deploy/agy1/verify-data-isolation.sh

# Validar SPA servida pela API + rotas reservadas + ausência do container web
bash deploy/agy1/verify-spa.sh dev
bash deploy/agy1/verify-spa.sh prod

# Validar borda Traefik e higiene de disco com dev parado
bash deploy/agy1/verify-edge.sh
```

Ciclo oficial de verificação em desenvolvimento:

```bash
bash deploy/agy1/verify-topology.sh && \
bash deploy/agy1/dev-env.sh up && \
bash deploy/agy1/verify-data-isolation.sh && \
bash deploy/agy1/verify-spa.sh dev && \
python3 tools/scripts/verify.py && \
bash deploy/agy1/dev-env.sh down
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
6. **Ambiente `dev` adicional no mesmo host (opcional):** repita o clone em diretório separado, copie [`docker-compose.agy1.dev.example.yml`](./docker-compose.agy1.dev.example.yml) para `docker-compose.agy1.yml` (ajustando os caminhos `/var/repo/dev-...`) e gerencie sob demanda com `bash deploy/agy1/dev-env.sh up|down|status`.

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

### Rollback do Minimalismo Nível 2 (`dev` com Postgres/Redis locais dedicados)

Caso seja necessário retornar o ambiente `dev` aos containers locais isolados:

1. Restaurar `.env.prod` e `docker-compose.agy1.yml` em `/var/www/dev-softforge.redepronta.com` a partir de `/var/repo/dev-softforge.redepronta.com/backups/f9j-3v2-pre-cutover/`.
2. Subir os serviços locais utilizando os volumes `softforge-dev_pgdata` e `softforge-dev_redisdata` preservados:
   ```bash
   COMPOSE_PROFILES=local-data docker compose -p softforge-dev --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d
   ```
