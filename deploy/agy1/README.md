# Infraestrutura SoftForge no Servidor `agy1`

Este diretório documenta e automatiza a topologia de borda, operação sob demanda do ambiente `dev` e verificação determinística do SoftForge no servidor **`agy1`**, conforme o **`ADR-0015`** (`HDB-572`).

---

## 1. Topologia de Borda

### Etapa 1 (atual — `HDB-572`)
```text
Internet
  → Traefik (TLS Let's Encrypt, Swarm, portas 80/443, rede overlay `traefik`)
  → `softforge-prod-web:80` (Caddy) / `softforge-dev-web:5173` (Vite, sob demanda)
  → `api:8000` (FastAPI) ou SPA estática
```

- **Sem Nginx no caminho do SoftForge/Skills:** os blocos `softforge*` e `skills*` foram removidos de `/etc/nginx/sites-available/softforge.redepronta.com`. O Nginx permanece ativo apenas para projetos distintos no servidor (como `agy1.redepronta.com`).
- **Rede overlay `traefik` (`Attachable=true`):** `softforge-prod-web` e `softforge-dev-web` comunicam-se diretamente com o Traefik dentro da rede `traefik`. As portas `127.0.0.1:3010->80` (prod) e `127.0.0.1:3011->5173` (dev) permanecem restritas a loopback apenas para diagnóstico local.
- **Etapa 2 planejada (`UTV-QPC`):** a API servirá a SPA diretamente na rede `traefik` (`http://softforge-prod-api:8000` / `http://softforge-dev-api:8000`), eliminando o container `web` no `agy1`.

---

## 2. Persistência do `docker-compose.agy1.yml`

O arquivo `docker-compose.agy1.yml` continua fora do Git (`.gitignore`), pois contém nomes de containers e bind mounts específicos de cada ambiente (`/var/repo/softforge.redepronta.com/` vs `/var/repo/dev-softforge.redepronta.com/`).

Estrutura exigida no serviço `web` e no nível raiz de ambos os ambientes:

```yaml
services:
  web:
    # ...
    networks:
      - default
      - traefik

networks:
  traefik:
    external: true
```

Em produção (`/var/www/softforge.redepronta.com/docker-compose.agy1.yml`), o script oficial de promoção `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh` garante de forma idempotente a presença de `networks: [default, traefik]` em `web` e `networks.traefik.external: true` antes de rodar `docker compose up -d --build`.

---

## 3. Ambiente `dev` Sob Demanda (`dev-env.sh`)

Para economizar memória no `agy1` (~440 MB), a stack `softforge-dev-*` fica **parada por padrão** fora das janelas de desenvolvimento/verificação:

```bash
# Subir dev, conectar softforge-dev-web na rede traefik e aguardar 200 em / e /health
bash deploy/agy1/dev-env.sh up

# Parar containers dev usando `docker compose stop` (preserva volumes e bancos)
bash deploy/agy1/dev-env.sh down

# Consultar estado dos containers softforge-dev-*
bash deploy/agy1/dev-env.sh status
```

> **Importante:** execute sempre `bash deploy/agy1/dev-env.sh up` antes de testar rotas locais ou rodar `python3 tools/scripts/verify.py` quando os containers `dev` estiverem parados.

---

## 4. Verificação Determinística (`verify-edge.sh`)

```bash
# Durante janela com dev ligado: valida 4 hosts prod + 4 hosts dev + /health (sem server: nginx) + Nginx ativo
bash deploy/agy1/verify-edge.sh --with-dev

# Estado operacional padrão (dev parado): valida prod + /health + zero softforge-dev-* + build cache <= 100 MB + 0 dangling + >= 23 GiB livres
bash deploy/agy1/verify-edge.sh
```

Ciclo completo recomendado de validação:

```bash
bash deploy/agy1/dev-env.sh up && \
bash deploy/agy1/verify-edge.sh --with-dev && \
python3 tools/scripts/verify.py && \
bash deploy/agy1/dev-env.sh down && \
bash deploy/agy1/verify-edge.sh
```

---

## 5. Higiene de Disco

- Para recuperar cache de build e imagens órfãs sem afetar dados:
  ```bash
  docker builder prune -af && docker image prune -f
  ```
- **NUNCA execute `docker volume prune`:** os volumes Docker armazenam bancos PostgreSQL (`pgdata`), Redis (`redisdata`) e configurações de sessão.

---

## 6. Rollback

Em caso de anomalia na borda após alterações de roteamento:

1. Restaurar os backups com timestamp em `/var/repo/dev-softforge.redepronta.com/backups/hdb-572-*` para:
   - `/srv/docker/core/traefik/dynamic/softforge-site.yml`
   - `/srv/docker/core/traefik/dynamic/skills-site.yml`
   - `/etc/nginx/sites-available/softforge.redepronta.com`
   - `/var/www/dev-softforge.redepronta.com/docker-compose.agy1.yml`
2. Executar `sudo nginx -t && sudo systemctl reload nginx` (o Traefik recarrega os arquivos dinâmicos automaticamente).
3. Se necessário para diagnóstico em desenvolvimento, rodar `bash deploy/agy1/dev-env.sh up`.
