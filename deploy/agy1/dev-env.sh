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
Uso: deploy/agy1/dev-env.sh <up|down|status>

Comandos:
  up      Sobe o ambiente dev (softforge-dev-*), conecta softforge-dev-web na rede
          overlay 'traefik' e aguarda SPA e API responderem (200).
  down    Para os containers softforge-dev-* com 'docker compose stop' (preserva
          integralmente volumes e dados).
  status  Exibe o estado atual dos containers softforge-dev-*.
EOF
}

cmd_up() {
  echo "[dev-env] Subindo stack softforge-dev (sem rebuild)..."
  (cd "${REPO_ROOT}" && "${COMPOSE_CMD[@]}" up -d)

  if ! docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' softforge-dev-web 2>/dev/null | grep -qw "traefik"; then
    echo "[dev-env] Anexando softforge-dev-web à rede overlay 'traefik'..."
    docker network connect traefik softforge-dev-web
  fi

  if [[ -x "${LIMITS_SCRIPT}" ]]; then
    "${LIMITS_SCRIPT}" >/dev/null 2>&1 || true
  fi

  echo "[dev-env] Aguardando softforge-dev-web (127.0.0.1:3011), API (/health) e borda Traefik..."
  local deadline=$((SECONDS + 60))
  local ok_local_web=0
  local ok_local_health=0
  local ok_https_health=0

  while (( SECONDS < deadline )); do
    local code_web code_local_health code_https_health
    code_web="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:3011/ || true)"
    code_local_health="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:3011/health || true)"
    code_https_health="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 https://dev-softforge.redepronta.com/health || true)"

    [[ "${code_web}" == "200" ]] && ok_local_web=1 || ok_local_web=0
    [[ "${code_local_health}" == "200" ]] && ok_local_health=1 || ok_local_health=0
    [[ "${code_https_health}" == "200" ]] && ok_https_health=1 || ok_https_health=0

    if (( ok_local_web == 1 && ok_local_health == 1 && ok_https_health == 1 )); then
      echo "[dev-env] Ambiente dev pronto: 127.0.0.1:3011=/ (200), /health (200), https://dev-softforge.redepronta.com/health (200)."
      return 0
    fi
    sleep 2
  done

  echo "[dev-env] ERRO: Timeout aguardando softforge-dev responder (web=${ok_local_web}, local_health=${ok_local_health}, https_health=${ok_https_health})." >&2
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
    cmd_up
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
