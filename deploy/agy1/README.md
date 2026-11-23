# Infraestrutura SoftForge no Servidor `agy1`

Este diretório documenta e automatiza a topologia final de borda e dados do SoftForge no servidor **`agy1`**, conforme o **`ADR-0016`** (`UTV-QPC`, borda `Traefik → API`) e o **`ADR-0017`** (`F9J-3V2`, Minimalismo Nível 2: camada de dados unificada com isolamento lógico e de rede).

---

## 1. Topologia Final (`Traefik → API → Redes Segregadas de Dados`)

```text
Internet
  → Traefik (TLS Let's Encrypt, Swarm, rede overlay `traefik`)
  ├── `softforge-prod-api:8000` (FastAPI + SPA embutida)
  │     └── rede `softforge-prod_default` (sem `softforge-data`)
  │           ├── `softforge-prod-postgres` (`softforge_db`, role `softforge`)
  │           └── `softforge-prod-redis`    (DB `0`, exclusivo produção)
  └── `softforge-dev-api:8000` (sob demanda, target `dev` + `/app/web_dist`)
        ├── rede `softforge-dev_default`
        │     └── `softforge-dev-redis` (`DB 0`, dedicado sob demanda, ~14 MiB ativo / 0 MiB parado)
        └── rede interna `softforge-data` (`bridge`, `Internal=true`)
              └── `softforge-prod-postgres` (banco `softforge_dev` sob role `softforge_dev` com CONNECTION LIMIT 10 e timeouts)
```

- **Fronteira estrita `Traefik → API` vs. Nginx:** o **Traefik** (`traefik_traefik` em Docker Swarm, portas `80`/`443` com Let's Encrypt) é a borda única para o SoftForge e o Skills Hub (`softforge.redepronta.com`, `skills.redepronta.com`, `*.agy1.redepronta.com` e subdomínios `dev-*`). Os blocos antigos do SoftForge foram removidos do Nginx do host, que permanece ativo **exclusivamente para projetos não-SoftForge** (como `agy1.redepronta.com`). O SoftForge tem **zero dependência de Nginx** e o container Caddy (`web`) fica desativado via `profiles: ["web"]`.
- **Camada de dados endurecida e isolada (`ADR-0017` / `N2B-B5Q`):**
  - **Produção via `softforge-prod_default`:** os containers de produção (`softforge-prod-api`, `worker`, `whatsapp-gateway`) não definem `POSTGRES_HOST`/`REDIS_HOST` no `.env.prod` e comunicam-se com `softforge-prod-postgres` (`softforge_db`) e `softforge-prod-redis` (DB `0`) diretamente pela rede interna `softforge-prod_default`.
  - **PostgreSQL compartilhado com guardrails rígidos (`softforge-prod-postgres` / `pgvector/pgvector:pg16`):** produção utiliza `softforge_db` (preservando integração com `softforge-pty-bridge.py`), com `REVOKE ALL ON DATABASE softforge_db FROM PUBLIC`. O ambiente `dev` acessa exclusivamente o banco `softforge_dev` através da ponte interna `softforge-data` (`--internal`), utilizando a role **não-superuser** `softforge_dev` (dona dos schemas `public` e `whatsmeow`), bloqueada em `softforge_db` e limitada por recurso (`CONNECTION LIMIT 10`, `statement_timeout = '30s'`, `idle_in_transaction_session_timeout = '60s'`, `lock_timeout = '10s'`, `work_mem = '4MB'`, `temp_file_limit = '256MB'`).
  - **Isolamento físico de Redis (`softforge-prod-redis` vs. `softforge-dev-redis`):** cada ambiente opera sua própria instância Redis na respectiva rede padrão (`softforge-prod_default` e `softforge-dev_default`), sem compartilhar instância nem anexar Redis à `softforge-data`. Quando `dev` está parado (`dev-env.sh down`), `softforge-dev-redis` consome `0 MiB` de RAM e preserva o volume `softforge-dev_redisdata`.
  - **Rede interna `softforge-data` (`Internal=true`):** bridge interna sem acesso à internet e segregada do `traefik`, conectando exclusivamente `softforge-prod-postgres` ↔ `{softforge-dev-api, softforge-dev-worker, softforge-dev-whatsapp-gateway}`.
  - **Cobertura de backup (`db-backup.sh`):** como `db-backup.sh` executa `pg_dumpall` em `softforge-prod-postgres` e `SAVE` no Redis, produção (`softforge_db`), desenvolvimento (`softforge_dev`) e roles são incluídos automaticamente no backup diário.
- **API servindo a SPA (`SERVE_SPA=true`):** `src.core.spa.mount_spa()` serve `/assets` com cache longo (`max-age=31536000, immutable`), entrega `index.html` (`Cache-Control: no-cache`) em `/` e nas rotas profundas da SPA (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com 404 JSON quando inexistentes.
- **Rede overlay `traefik` (`Attachable=true`):** `softforge-prod-api` e `softforge-dev-api` comunicam-se diretamente com o Traefik dentro da rede `traefik`. As portas `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) ficam restritas a loopback apenas para diagnóstico local.
- **Caddy opcional (deploy standalone):** `apps/api/Dockerfile` mantém o target `prod` (sem SPA), `docker-compose.prod.yml` preserva o serviço `web` com `deploy/caddy/Caddyfile` e `apps/web/Dockerfile` para VPS externas sem Traefik.

---

## 2. Templates Sanitizados Versionados vs. Arquivos Locais Ignorados

Os arquivos reais com segredos e overrides específicos da máquina permanecem fora do Git via `.gitignore` (`.env`, `.env.prod`, `docker-compose.agy1.yml`). Para tornar a topologia auditável e reprodutível em qualquer servidor, este diretório mantém templates sanitizados sem credenciais:

| Artefato | Papel | Versionado no Git? |
| :--- | :--- | :--- |
| [`docker-compose.agy1.prod.example.yml`](./docker-compose.agy1.prod.example.yml) | Override sanitizado de produção (`softforge-prod-*`, `target: prod-spa`, loopback `3010`, `traefik` + `softforge-data` apenas em `postgres`) | Sim |
| [`docker-compose.agy1.dev.example.yml`](./docker-compose.agy1.dev.example.yml) | Override sanitizado de dev sob demanda (`4` containers: `api`, `worker`, `whatsapp-gateway`, `redis` dedicado; apenas `postgres` em `profiles: ["local-data"]`; rede `softforge-data` p/ Postgres) | Sim |
| [`softforge-site.example.yml`](./softforge-site.example.yml) | Configuração dinâmica sanitizada do Traefik (`softforge-site.yml` + `skills-site.yml`) apontando para `softforge-{prod,dev}-api:8000` | Sim |
| [`verify-data-isolation.sh`](./verify-data-isolation.sh) | Verificador determinístico de `softforge-data`, guardrails `pg_roles` (`softforge_dev`), isolamento físico de Redis (`dev` × `prod`), `pg_dumpall` e modo tolerante / `--require-dev` | Sim |
| `.env.prod.example` / `.env.example` | Templates de variáveis de ambiente | Sim |
| `docker-compose.agy1.yml` / `.env.prod` / `.env` | Overrides locais e segredos reais em execução | **Não (`.gitignore`)** |

### Matriz de Especificidades do `agy1` vs. Outro Host

| Aspecto | Configuração no `agy1` | Como adaptar em outro host |
| :--- | :--- | :--- |
| Nomes dos containers | `softforge-prod-*` (5) e `softforge-dev-*` (4 sob demanda: `api`, `worker`, `whatsapp-gateway`, `redis`) | Manter prefixo distinto ou ajustar se hospedar apenas 1 stack |
| Banco / Redis | Prod: `softforge_db` (`softforge-prod_default`) + `softforge-prod-redis` (DB `0`) · Dev: `softforge_dev` via `softforge-data` + `softforge-dev-redis` (`softforge-dev_default`, DB `0`) | Omitir `POSTGRES_HOST`/`REDIS_HOST` para usar `postgres`/`redis` locais standalone |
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

A stack `softforge-dev-*` (4 containers: `api`, `worker`, `whatsapp-gateway`, `redis`) permanece **parada por padrão** fora das janelas de desenvolvimento e testes, consome `softforge-prod-postgres` via `softforge-data` e utiliza `softforge-dev-redis` dedicado em `softforge-dev_default` (`0 MiB` quando parado):

```bash
# Subir dev (garante softforge-data com prod-postgres, compila SPA se ausente e sobe 4 containers)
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
# Validar templates sanitizados do compose, .gitignore e ausência de segredos (integrado ao CI e verify.py)
bash deploy/agy1/verify-topology.sh

# Modo padrão (tolerante com dev parado): valida rede softforge-data, prod fora de softforge-data no Redis,
# guardrails pg_roles de softforge_dev, pg_dumpall e volumes; se dev=0, pula checagens 3-4a com [AVISO]
bash deploy/agy1/verify-data-isolation.sh

# Modo estrito (exige os 4 containers softforge-dev-* ativos e valida runtime + isolamento físico Redis)
bash deploy/agy1/verify-data-isolation.sh --require-dev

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
bash deploy/agy1/verify-data-isolation.sh --require-dev && \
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

### Rollback do Minimalismo Nível 2 (`dev` com Postgres local dedicado)

Caso seja necessário retornar o ambiente `dev` ao container Postgres local isolado (`softforge-dev-redis` já é dedicado no perfil padrão):

1. Restaurar `.env.prod` e `docker-compose.agy1.yml` em `/var/www/dev-softforge.redepronta.com` a partir de `/var/repo/dev-softforge.redepronta.com/backups/f9j-3v2-pre-cutover/`.
2. Subir o serviço `postgres` local utilizando os volumes `softforge-dev_pgdata` e `softforge-dev_redisdata` preservados:
   ```bash
   COMPOSE_PROFILES=local-data docker compose -p softforge-dev --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d
   ```
