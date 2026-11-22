# Infraestrutura SoftForge no Servidor `agy1`

Este diretório documenta e automatiza a topologia final de borda do SoftForge no servidor **`agy1`**, conforme o **`ADR-0016`** (`UTV-QPC`, sucedendo o `ADR-0015` / `HDB-572`).

---

## 1. Topologia Final (`Traefik → API`)

```text
Internet
  → Traefik (TLS Let's Encrypt, Swarm, portas 80/443, rede overlay `traefik`)
  → `softforge-prod-api:8000` / `softforge-dev-api:8000` (FastAPI + SPA estática)
```

- **Sem Nginx e sem Caddy no caminho do SoftForge/Skills:** os blocos do SoftForge foram removidos do Nginx (que continua atendendo outros projetos do servidor, como `agy1.redepronta.com`) e o container `web` (Caddy) foi desativado por padrão via `profiles: ["web"]`.
- **API servindo a SPA (`SERVE_SPA=true`):** `src.core.spa.mount_spa()` serve `/assets` com cache longo (`max-age=31536000, immutable`), entrega `index.html` (`Cache-Control: no-cache`) em `/` e nas rotas profundas da SPA (`/ia/tarefas`, `/crm/inbox`, `/docs/inicio-rapido`, etc.) e preserva `/api/*`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/mcp` e `/s/*` com 404 JSON quando inexistentes.
- **Rede overlay `traefik` (`Attachable=true`):** `softforge-prod-api` e `softforge-dev-api` comunicam-se diretamente com o Traefik dentro da rede `traefik`. As portas `127.0.0.1:3010:8000` (prod) e `127.0.0.1:3011:8000` (dev) ficam restritas a loopback apenas para diagnóstico local.
- **Caddy opcional (deploy standalone):** `apps/api/Dockerfile` mantém o target `prod` (sem SPA), `docker-compose.prod.yml` preserva o serviço `web` com `deploy/caddy/Caddyfile` e `apps/web/Dockerfile` para VPS externas sem Traefik.

---

## 2. Persistência do `docker-compose.agy1.yml`

O arquivo `docker-compose.agy1.yml` permanece ignorado pelo Git (`.gitignore`), pois contém nomes de containers e bind mounts específicos de cada ambiente (`/var/repo/softforge.redepronta.com/` vs `/var/repo/dev-softforge.redepronta.com/`). Um exemplo sanitizado das rotas do Traefik está em [`softforge-site.example.yml`](file:///var/www/dev-softforge.redepronta.com/deploy/agy1/softforge-site.example.yml).

Configuração aplicada no serviço `api` (e `worker` com `target: prod` sem SPA):

- **Produção (`agy1`):** `build: { context: ., dockerfile: apps/api/Dockerfile, target: prod-spa }`, `SERVE_SPA: "true"`, `WEB_DIST_DIR: "/app/web_dist"`, `ports: !override ["127.0.0.1:3010:8000"]`, `networks: [default, traefik]`, `web` com `profiles: ["web"]`.
- **Desenvolvimento (`agy1`):** `build: { context: ., dockerfile: apps/api/Dockerfile, target: dev }`, `SERVE_SPA: "true"`, `WEB_DIST_DIR: "/app/web_dist"`, volume `./apps/web/dist:/app/web_dist:ro`, `ports: !override ["127.0.0.1:3011:8000"]`, `networks: [default, traefik]`, `web` com `profiles: ["web"]`.
- Em produção, o script oficial `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` garante idempotentemente essas configurações em `/var/www/softforge.redepronta.com/docker-compose.agy1.yml` e realiza o cutover do Traefik para `softforge-prod-api:8000`.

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

## 4. Verificação Determinística (`verify-spa.sh` e `verify-edge.sh`)

```bash
# Validar SPA servida pela API + rotas reservadas + ausência do container web
bash deploy/agy1/verify-spa.sh dev
bash deploy/agy1/verify-spa.sh prod

# Validar borda Traefik e higiene de disco com dev parado
bash deploy/agy1/verify-edge.sh
```

Ciclo oficial de verificação em desenvolvimento:

```bash
bash deploy/agy1/dev-env.sh up && \
bash deploy/agy1/verify-spa.sh dev && \
python3 tools/scripts/verify.py && \
bash deploy/agy1/dev-env.sh down
```

---

## 5. Higiene de Disco

- Para recuperar cache de build e imagens órfãs sem afetar dados:
  ```bash
  docker builder prune -af && docker image prune -f
  ```
- **NUNCA execute `docker volume prune`:** os volumes Docker armazenam bancos PostgreSQL (`pgdata`), Redis (`redisdata`) e configurações persistentes.

---

## 6. Rollback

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
