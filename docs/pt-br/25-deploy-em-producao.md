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
- **CI:** o job `docker-images` constrói as três imagens, valida o compose de produção e o Caddyfile e confirma que a imagem da API recusa configuração insegura e roda como não-root.

---

## 6. Topologia no `agy1` — Traefik → Caddy (rede overlay `traefik`)

No servidor `agy1`, o **Traefik** (`traefik_traefik` em Docker Swarm) é a borda única TLS/HTTPS (portas `80`/`443`). Os blocos de SoftForge e Skills foram removidos do Nginx do host (`ADR-0015`), evitando um salto intermediário desnecessário (`Traefik → Nginx → Caddy/Vite`):

```text
Internet
  → Traefik (TLS Let's Encrypt, rede overlay `traefik`)
  → `softforge-prod-web:80` (Caddy) / `softforge-dev-web:5173` (Vite, sob demanda)
  → `api:8000` (FastAPI) ou SPA estática
```

- Os overrides locais `docker-compose.agy1.yml` (fora do Git) mantêm as portas `127.0.0.1:3010:80` (prod) e `127.0.0.1:3011:5173` (dev) restritas a loopback e conectam o serviço `web` às redes `[default, traefik]` (`traefik` declarada como `external: true`).
- Em `/var/www/softforge.redepronta.com`, o script oficial `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` garante de forma idempotente essa rede no `docker-compose.agy1.yml` a cada promoção.
- Artefatos e exemplos da operação no servidor ficam versionados em [`deploy/agy1/`](file:///var/www/dev-softforge.redepronta.com/deploy/agy1/README.md).

---

## 7. Ambiente Dev Sob Demanda (`agy1`)

Para preservar memória RAM no servidor, a stack `softforge-dev-*` permanece **parada por padrão** fora das janelas de desenvolvimento e testes:

```bash
# Subir ambiente dev, anexar na rede traefik e aguardar /health 200
bash deploy/agy1/dev-env.sh up

# Executar guardrails (obrigatório dev ligado antes de verify.py)
python3 tools/scripts/verify.py

# Parar containers dev preservando volumes e dados (`docker compose stop`)
bash deploy/agy1/dev-env.sh down

# Validar borda (use --with-dev durante janela ativa; sem flag valida estado padrão parado)
bash deploy/agy1/verify-edge.sh
```

> [!IMPORTANT]
> Nunca execute `docker volume prune` no `agy1`. Para higiene de disco segura, utilize `docker builder prune -af && docker image prune -f`.
