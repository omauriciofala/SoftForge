#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
COMPOSE_CMD=(
  docker compose
  -p softforge-dev
  --env-file "${REPO_ROOT}/.env.prod"
  -f "${REPO_ROOT}/docker-compose.yml"
  -f "${REPO_ROOT}/docker-compose.agy1.yml"
)
LIMITS_SCRIPT="/home/mol/Dev/CoreDebian/scripts/apply-container-limits.sh"

usage() {
  cat << 'EOF'
Uso: deploy/agy1/dev-env.sh <up|down|status> [--build-web]

Comandos:
  up      Garante apps/web/dist compilado, remove eventual softforge-dev-web antigo,
          sobe softforge-dev-* (API servindo a SPA na rede 'traefik' + 127.0.0.1:3011)
          e aguarda SPA e API responderem (200). Use --build-web para recompilar a SPA.
  down    Para os containers softforge-dev-* com 'docker compose stop' (preserva
          integralmente volumes e dados).
  status  Exibe o estado atual dos containers softforge-dev-*.
EOF
}

cmd_up() {
  local build_web=0
  for arg in "$@"; do
    case "${arg}" in
      --build-web) build_web=1 ;;
      *)
        echo "Argumento desconhecido para 'up': ${arg}" >&2
        exit 1
        ;;
    esac
  done

  if (( build_web == 1 )) || [[ ! -f "${REPO_ROOT}/apps/web/dist/index.html" ]]; then
    echo "[dev-env] Compilando SPA em apps/web/dist..."
    (cd "${REPO_ROOT}/apps/web" && npm run build)
  fi

  # Garante ausência do container legado softforge-dev-web (liberando porta 3011)
  docker rm -f softforge-dev-web >/dev/null 2>&1 || true

  echo "[dev-env] Subindo stack softforge-dev (sem Caddy, sem rebuild de imagem)..."
  (cd "${REPO_ROOT}" && "${COMPOSE_CMD[@]}" up -d)

  if ! docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' softforge-dev-api 2>/dev/null | grep -qw "traefik"; then
    echo "[dev-env] Anexando softforge-dev-api à rede overlay 'traefik'..."
    docker network connect traefik softforge-dev-api
  fi

  if [[ -x "${LIMITS_SCRIPT}" ]]; then
    "${LIMITS_SCRIPT}" >/dev/null 2>&1 || true
  fi

  echo "[dev-env] Aguardando softforge-dev-api (127.0.0.1:3011), /health e borda Traefik..."
  local deadline=$((SECONDS + 60))
  local ok_local_spa=0
  local ok_local_health=0
  local ok_https_health=0

  while (( SECONDS < deadline )); do
    local code_spa code_local_health code_https_health
    code_spa="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:3011/ || true)"
    code_local_health="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:3011/health || true)"
    code_https_health="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 https://dev-softforge.redepronta.com/health || true)"

    [[ "${code_spa}" == "200" ]] && ok_local_spa=1 || ok_local_spa=0
    [[ "${code_local_health}" == "200" ]] && ok_local_health=1 || ok_local_health=0
    [[ "${code_https_health}" == "200" ]] && ok_https_health=1 || ok_https_health=0

    if (( ok_local_spa == 1 && ok_local_health == 1 && ok_https_health == 1 )); then
      echo "[dev-env] Ambiente dev pronto: 127.0.0.1:3011=/ (200), /health (200), https://dev-softforge.redepronta.com/health (200)."
      return 0
    fi
    sleep 2
  done

  echo "[dev-env] ERRO: Timeout aguardando softforge-dev responder (spa=${ok_local_spa}, local_health=${ok_local_health}, https_health=${ok_https_health})." >&2
  return 1
}

cmd_down() {
  echo "[dev-env] Parando containers softforge-dev (preservando volumes via 'stop')..."
  (cd "${REPO_ROOT}" && "${COMPOSE_CMD[@]}" stop)

  local running
  running="$(docker ps --filter 'name=^/softforge-dev-' -q)"
  if [[ -n "${running}" ]]; then
    echo "[dev-env] ERRO: Ainda existem containers softforge-dev-* em execução:" >&2
    docker ps --filter 'name=^/softforge-dev-' --format 'table {{.Names}}\t{{.Status}}' >&2
    return 1
  fi
  echo "[dev-env] Todos os containers softforge-dev-* estão parados (volumes preservados)."
}

cmd_status() {
  local total running
  total="$(docker ps -a --filter 'name=^/softforge-dev-' -q | wc -l | tr -d ' ')"
  running="$(docker ps --filter 'name=^/softforge-dev-' -q | wc -l | tr -d ' ')"
  echo "[dev-env] softforge-dev: ${running}/${total} containers ativos"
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
