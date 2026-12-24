#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
COMPOSE_CMD=(
  docker compose
  -p softforge-dev
  --env-file "${PROJECT_ROOT}/.env.prod"
  -f "${PROJECT_ROOT}/docker-compose.yml"
  -f "${PROJECT_ROOT}/docker-compose.agy1.yml"
)
LIMITS_SCRIPT="/home/mol/Dev/CoreDebian/scripts/host/apply-container-limits.sh"

usage() {
  cat << 'EOF'
Uso: deploy/agy1/staging-env.sh <up|down|status> [--no-build|--build-web]

Comandos:
  up      Garante rede interna 'softforge-data' com 'softforge-prod-postgres' saudável,
          remove eventuais containers legados (web/postgres sem apagar volumes),
          compila imagens reais de homologação (`prod-spa` na API e `prod` no Worker),
          sobe os 4 containers de staging (`api`, `worker`, `whatsapp-gateway`, `redis` dedicado),
          aplica `alembic upgrade heads` e aguarda `https://dev2-sf.redepronta.com/health`.
  down    Para apenas os containers de staging (`softforge-dev-*`) com 'docker compose stop'
          (preserva volumes e nunca afeta Postgres/Redis de produção).
  status  Exibe o estado atual dos containers de staging (`softforge-dev-*`).
EOF
}

ensure_shared_data_ready() {
  local postgres_host
  postgres_host="$(grep -E '^POSTGRES_HOST=' "${PROJECT_ROOT}/.env.prod" 2>/dev/null | head -n1 | cut -d= -f2- | tr -d '\r' || true)"

  if [[ "${postgres_host}" != "softforge-prod-postgres" ]]; then
    return 0
  fi

  if ! docker network inspect softforge-data >/dev/null 2>&1; then
    echo "[staging-env] Criando rede interna compartilhada 'softforge-data'..."
    docker network create --driver bridge --internal softforge-data >/dev/null
  fi

  if [[ "$(docker inspect -f '{{.State.Running}}' softforge-prod-postgres 2>/dev/null || echo false)" != "true" ]]; then
    echo "[staging-env] ERRO: Container de dados compartilhado 'softforge-prod-postgres' não está em execução." >&2
    return 1
  fi
  if ! docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' softforge-prod-postgres 2>/dev/null | grep -qw "softforge-data"; then
    echo "[staging-env] Conectando softforge-prod-postgres à rede interna 'softforge-data'..."
    docker network connect softforge-data softforge-prod-postgres
  fi
}

cmd_up() {
  local do_build=1
  for arg in "$@"; do
    case "${arg}" in
      --no-build) do_build=0 ;;
      --build-web) do_build=1 ;;
      *)
        echo "Argumento desconhecido para 'up': ${arg}" >&2
        exit 1
        ;;
    esac
  done

  ensure_shared_data_ready

  mkdir -p /home/mol/.cache/sf-design-bridge
  chmod 755 /home/mol/.cache/sf-design-bridge

  # Remove eventuais containers legados/locais obsoletos sem remover volumes (preserva softforge-dev-redis dedicado)
  docker rm -f softforge-dev-web >/dev/null 2>&1 || true
  if [[ -z "${COMPOSE_PROFILES:-}" ]]; then
    docker rm -f softforge-dev-postgres >/dev/null 2>&1 || true
  fi

  local up_args=(up -d)
  if (( do_build == 1 )); then
    echo "[staging-env] Compilando SPA de staging com Modo Design ativo (VITE_DESIGN_MODE=true)..."
    VITE_DESIGN_MODE=true npm --prefix "${PROJECT_ROOT}/apps/web" run build
    echo "[staging-env] Compilando imagens de homologação (api prod-spa + worker prod) e subindo stack staging..."
    up_args+=(--build)
  else
    if [[ ! -f "${PROJECT_ROOT}/apps/web/dist/index.html" ]]; then
      echo "[staging-env] Bundle apps/web/dist ausente; compilando com VITE_DESIGN_MODE=true..."
      (cd "${PROJECT_ROOT}/apps/web" && VITE_DESIGN_MODE=true ./node_modules/.bin/vite build)
    fi
    echo "[staging-env] Subindo stack staging sem rebuild (--no-build)..."
  fi

  (cd "${PROJECT_ROOT}" && "${COMPOSE_CMD[@]}" "${up_args[@]}")

  if ! docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' softforge-dev-api 2>/dev/null | grep -qw "traefik"; then
    echo "[staging-env] Anexando softforge-dev-api à rede overlay 'traefik'..."
    docker network connect traefik softforge-dev-api
  fi

  if [[ -x "${LIMITS_SCRIPT}" ]]; then
    "${LIMITS_SCRIPT}" >/dev/null 2>&1 || true
  fi

  echo "[staging-env] Aplicando migrações Alembic no banco de staging ('softforge_dev')..."
  docker exec -w /app softforge-dev-api python -m alembic -c alembic.ini upgrade heads

  echo "[staging-env] Aguardando softforge-dev-api (127.0.0.1:3011), /health e borda Traefik..."
  local deadline=$((SECONDS + 90))
  local ok_local_spa=0
  local ok_local_health=0
  local ok_https_health=0

  while (( SECONDS < deadline )); do
    local code_spa code_local_health code_https_health
    code_spa="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:3011/ || true)"
    code_local_health="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:3011/health || true)"
    code_https_health="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 https://dev2-sf.redepronta.com/health || true)"

    [[ "${code_spa}" == "200" ]] && ok_local_spa=1 || ok_local_spa=0
    [[ "${code_local_health}" == "200" ]] && ok_local_health=1 || ok_local_health=0
    [[ "${code_https_health}" == "200" ]] && ok_https_health=1 || ok_https_health=0

    if (( ok_local_spa == 1 && ok_local_health == 1 && ok_https_health == 1 )); then
      echo "[staging-env] Staging pronto: 127.0.0.1:3011=/ (200), /health (200), https://dev2-sf.redepronta.com/health (200)."
      return 0
    fi
    sleep 2
  done

  echo "[staging-env] ERRO: Timeout aguardando staging responder (spa=${ok_local_spa}, local_health=${ok_local_health}, https_health=${ok_https_health})." >&2
  return 1
}

cmd_down() {
  echo "[staging-env] Parando containers staging (preservando volumes via 'stop')..."
  (cd "${PROJECT_ROOT}" && "${COMPOSE_CMD[@]}" stop)

  local running
  running="$(docker ps --filter 'name=^/softforge-dev-' -q)"
  if [[ -n "${running}" ]]; then
    echo "[staging-env] ERRO: Ainda existem containers softforge-dev-* em execução:" >&2
    docker ps --filter 'name=^/softforge-dev-' --format 'table {{.Names}}\t{{.Status}}' >&2
    return 1
  fi
  echo "[staging-env] Todos os containers de staging estão parados (volumes preservados)."
}

cmd_status() {
  local total running
  total="$(docker ps -a --filter 'name=^/softforge-dev-' -q | wc -l | tr -d ' ')"
  running="$(docker ps --filter 'name=^/softforge-dev-' -q | wc -l | tr -d ' ')"
  echo "[staging-env] softforge-staging (softforge-dev): ${running}/${total} containers ativos"
  docker ps -a --filter 'name=^/softforge-dev-' --format 'table {{.Names}}\t{{.Status}}\t{{.Networks}}\t{{.Ports}}'
}

case "${1:-}" in
  up)
    shift
    cmd_up "$@"
    ;;
  down)
    cmd_down
    ;;
  status)
    cmd_status
    ;;
  *)
    usage >&2
    exit 1
    ;;
esac
