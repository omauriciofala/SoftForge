# Infraestrutura SoftForge no Servidor `agy1`

Este diretório documenta e automatiza a topologia final de borda do SoftForge no servidor **`agy1`**, conforme o **`ADR-0016`** (`UTV-QPC`, sucedendo o `ADR-0015` / `HDB-572`).

---

## 1. Topologia Final (`Traefik → API`)

```text
Internet
  → Traefik (TLS Let's Encrypt, Swarm, portas 80/443, rede overlay `traefik`)
  → `softforge-prod-api:8000` / `softforge-dev-api:8000` (FastAPI + SPA estática)
```

- **Fronteira estrita `Traefik → API` vs. Nginx:** o **Traefik** (`traefik_traefik` em Docker Swarm, portas `80`/`443` com Let's Encrypt) é a borda única para o SoftForge e o Skills Hub (`softforge.redepronta.com`, `skills.redepronta.com`, `*.agy1.redepronta.com` e subdomínios `dev-*`). Os blocos antigos do SoftForge foram removidos do Nginx do host, que permanece ativo **exclusivamente para projetos não-SoftForge** (como `agy1.redepronta.com`). O SoftForge tem **zero dependência de Nginx** e o container Caddy (`web`) fica desativado via `profiles: ["web"]`.
- **API servindo a SPA (`SERVE_SPA=true`):** `src.core.spa.mount_spa()` serve `/assets` com cache longo (`max-age=31536000, immutable`), entrega `index.html` (`Cache-Control: no-cache`) em `/` e nas rotas profundas da SPA (`/ia/projetos`, `/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com 404 JSON quando inexistentes.
- **Rede overlay `traefik` (`Attachable=true`):** `softforge-prod-api` e `softforge-dev-api` comunicam-se diretamente com o Traefik dentro da rede `traefik`. As portas `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) ficam restritas a loopback apenas para diagnóstico local.
- **Caddy opcional (deploy standalone):** `apps/api/Dockerfile` mantém o target `prod` (sem SPA), `docker-compose.prod.yml` preserva o serviço `web` com `deploy/caddy/Caddyfile` e `apps/web/Dockerfile` para VPS externas sem Traefik.

---

## 2. Templates Sanitizados Versionados vs. Arquivos Locais Ignorados

Os arquivos reais com segredos e overrides específicos da máquina permanecem fora do Git via `.gitignore` (`.env`, `.env.prod`, `docker-compose.agy1.yml`). Para tornar a topologia auditável e reprodutível em qualquer servidor, este diretório mantém templates sanitizados sem credenciais:

| Artefato | Papel | Versionado no Git? |
| :--- | :--- | :--- |
| [`docker-compose.agy1.prod.example.yml`](./docker-compose.agy1.prod.example.yml) | Override sanitizado de produção (`softforge-prod-*`, `target: prod-spa`, loopback `3010`, `/var/repo/softforge.redepronta.com/...`, rede `traefik`) | Sim |
| [`docker-compose.agy1.dev.example.yml`](./docker-compose.agy1.dev.example.yml) | Override sanitizado de dev sob demanda (`softforge-dev-*`, `target: dev`, loopback `3011`, `/var/repo/dev-softforge.redepronta.com/...`, mount `./apps/web/dist`) | Sim |
| [`softforge-site.example.yml`](./softforge-site.example.yml) | Configuração dinâmica sanitizada do Traefik (`softforge-site.yml` + `skills-site.yml`) apontando para `softforge-{prod,dev}-api:8000` | Sim |
| `.env.prod.example` / `.env.example` | Templates de variáveis de ambiente | Sim |
| `docker-compose.agy1.yml` / `.env.prod` / `.env` | Overrides locais e segredos reais em execução | **Não (`.gitignore`)** |

### Matriz de Especificidades do `agy1` vs. Outro Host

| Aspecto | Configuração no `agy1` | Como adaptar em outro host |
| :--- | :--- | :--- |
| Nomes dos containers | `softforge-prod-*` e `softforge-dev-*` | Manter prefixo distinto ou ajustar se hospedar apenas 1 stack |
| Portas loopback na API | `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) | Ajustar se portas `3010`/`3011` já estiverem ocupadas |
| Acervo persistente em disco | `/var/repo/<dominio>/{uploads,whatsapp,whatsapp-media,backups}` + `/var/repo:/var/repo` | Criar diretório equivalente com permissão de gravação para o UID do container (`appuser`) |
| Rede externa do proxy | `traefik` (overlay Docker Swarm attachable) | Criar com `docker network create --driver overlay --attachable traefik` (ou `docker network create` em Docker standalone) |
| Roteamento dinâmico Traefik | `/srv/docker/core/traefik/dynamic/{softforge-site,skills-site}.yml` | Substituir `Host(...)` e `certResolver` pelos domínios do novo servidor |

Em produção no `agy1`, o script `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` preserva essas configurações em `/var/www/softforge.redepronta.com/docker-compose.agy1.yml` e executa o cutover do Traefik para `softforge-prod-api:8000`.

---

## 3. Ambiente `dev` Sob Demanda (`dev-env.sh`)

A stack `softforge-dev-*` (5 containers: `api`, `worker`, `postgres`, `redis`, `whatsapp-gateway`) permanece **parada por padrão** fora das janelas de desenvolvimento e testes:

```bash
# Subir dev (compila apps/web/dist se ausente, remove eventual softforge-dev-web e conecta api na rede traefik)
bash deploy/agy1/dev-env.sh up

# Recompilar a SPA explicitamente ao subir dev
bash deploy/agy1/dev-env.sh up --build-web

# Parar containers dev usando `docker compose stop` (preserva volumes e dados)
bash deploy/agy1/dev-env.sh down

# Consultar estado dos containers softforge-dev-*
bash deploy/agy1/dev-env.sh status
```

> **Importante:** execute sempre `bash deploy/agy1/dev-env.sh up` antes de testar rotas locais ou rodar `python3 tools/scripts/verify.py`.

---

## 4. Verificação Determinística (`verify-topology.sh`, `verify-spa.sh` e `verify-edge.sh`)

```bash
# Validar templates sanitizados do compose, .gitignore e ausência de segredos
bash deploy/agy1/verify-topology.sh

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
