#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ENV_FILE="${REPO_ROOT}/.env.sandbox"
ENV_EXAMPLE="${REPO_ROOT}/.env.sandbox.example"
LIMITS_SCRIPT="/home/mol/Dev/CoreDebian/scripts/host/apply-container-limits.sh"

usage() {
  cat << 'EOF'
Uso: deploy/local/sandbox.sh <up|down|reset|seed|status> [--with-whatsapp]

Comandos:
  up      Cria .env.sandbox (se ausente), sobe postgres, redis, api (dev reload),
          worker e web (Vite HMR) no projeto `softforge-sandbox`, garante o banco
          de teste dedicado (`softforge_sandbox_test` + extensão `vector`),
          executa `alembic upgrade heads` e roda `tools/scripts/seed_sandbox.py`.
  down    Para apenas os containers `softforge-sandbox-*` com 'stop' (preserva volumes).
  reset   Remove containers E volumes exclusivos do projeto `softforge-sandbox` ('down -v').
          Nunca toca em volumes de staging ou produção.
  seed    Executa o seed idempotente (admin@sandbox.local / Sandbox Local) na API sandbox.
  status  Exibe o estado atual dos containers e portas loopback do Sandbox.
EOF
}

ensure_env_file() {
  if [[ ! -f "${ENV_FILE}" ]]; then
    if [[ ! -f "${ENV_EXAMPLE}" ]]; then
      echo "[sandbox] ERRO: template ${ENV_EXAMPLE} não encontrado." >&2
      exit 1
    fi
    cp "${ENV_EXAMPLE}" "${ENV_FILE}"
    chmod 600 "${ENV_FILE}"
    echo "[sandbox] Arquivo .env.sandbox criado a partir de .env.sandbox.example."
  fi
}

read_env_var() {
  local key="$1"
  local fallback="$2"
  local val=""
  if [[ -f "${ENV_FILE}" ]]; then
    val="$(grep -E "^${key}=" "${ENV_FILE}" 2>/dev/null | head -n1 | cut -d= -f2- | tr -d '\r' || true)"
  fi
  printf '%s' "${val:-${fallback}}"
}

validate_test_database_config() {
  local db test_db
  db="$(read_env_var POSTGRES_DB softforge_sandbox)"
  test_db="$(read_env_var SANDBOX_TEST_DB softforge_sandbox_test)"
  if [[ -z "${test_db}" ]] || [[ ! "${test_db}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
    echo "[sandbox] ERRO: SANDBOX_TEST_DB inválido ('${test_db}'). Use apenas letras, números e sublinhado." >&2
    exit 1
  fi
  if [[ "${test_db}" == "${db}" ]]; then
    echo "[sandbox] ERRO: SANDBOX_TEST_DB ('${test_db}') não pode ser igual a POSTGRES_DB ('${db}'), pois pytest executa drop_all no banco de teste." >&2
    exit 1
  fi
}

ensure_test_database() {
  validate_test_database_config
  local user db test_db exists
  user="$(read_env_var POSTGRES_USER softforge_sandbox)"
  db="$(read_env_var POSTGRES_DB softforge_sandbox)"
  test_db="$(read_env_var SANDBOX_TEST_DB softforge_sandbox_test)"

  echo "[sandbox] Aguardando softforge-sandbox-postgres para garantir banco de teste '${test_db}'..."
  local pg_deadline=$((SECONDS + 60))
  while (( SECONDS < pg_deadline )); do
    if docker exec softforge-sandbox-postgres pg_isready -U "${user}" -d "${db}" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  if ! docker exec softforge-sandbox-postgres pg_isready -U "${user}" -d "${db}" >/dev/null 2>&1; then
    echo "[sandbox] ERRO: softforge-sandbox-postgres não ficou pronto em 60s." >&2
    exit 1
  fi

  exists="$(
    docker exec -i softforge-sandbox-postgres \
      psql -U "${user}" -d postgres -tAc \
      "SELECT 1 FROM pg_database WHERE datname = '${test_db}'" | tr -d '[:space:]'
  )"
  if [[ "${exists}" != "1" ]]; then
    echo "[sandbox] Criando banco de teste dedicado '${test_db}'..."
    docker exec -i softforge-sandbox-postgres \
      psql -U "${user}" -d postgres -v ON_ERROR_STOP=1 -c \
      "CREATE DATABASE \"${test_db}\" OWNER \"${user}\";"
  fi

  docker exec -i softforge-sandbox-postgres \
    psql -U "${user}" -d "${test_db}" -v ON_ERROR_STOP=1 -c \
    "CREATE EXTENSION IF NOT EXISTS vector;" >/dev/null
  echo "[sandbox] Banco de teste '${test_db}' pronto com extensão vector."
}

compose_cmd() {
  docker compose \
    -p softforge-sandbox \
    --env-file "${ENV_FILE}" \
    -f "${REPO_ROOT}/docker-compose.yml" \
    -f "${REPO_ROOT}/docker-compose.sandbox.yml" \
    "$@"
}

cmd_seed() {
  if [[ "$(docker inspect -f '{{.State.Running}}' softforge-sandbox-api 2>/dev/null || echo false)" != "true" ]]; then
    echo "[sandbox] ERRO: softforge-sandbox-api precisa estar rodando para executar seed." >&2
    exit 1
  fi
  echo "[sandbox] Executando seed idempotente (tools/scripts/seed_sandbox.py)..."
  docker exec -i -w /app softforge-sandbox-api python - < "${REPO_ROOT}/tools/scripts/seed_sandbox.py"
}

cmd_up() {
  local profile_args=()
  for arg in "$@"; do
    case "${arg}" in
      --with-whatsapp) profile_args=(--profile whatsapp) ;;
      *)
        echo "Argumento desconhecido para 'up': ${arg}" >&2
        exit 1
        ;;
    esac
  done

  ensure_env_file
  validate_test_database_config
  local api_port web_port
  api_port="$(read_env_var SANDBOX_API_PORT 3012)"
  web_port="$(read_env_var SANDBOX_WEB_PORT 5173)"

  echo "[sandbox] Subindo stack local isolada (projeto 'softforge-sandbox')..."
  (cd "${REPO_ROOT}" && compose_cmd "${profile_args[@]}" up -d --build)

  if [[ -x "${LIMITS_SCRIPT}" ]]; then
    "${LIMITS_SCRIPT}" >/dev/null 2>&1 || true
  fi

  ensure_test_database

  echo "[sandbox] Aguardando softforge-sandbox-api (http://127.0.0.1:${api_port}/health)..."
  local deadline=$((SECONDS + 90))
  local code_api="000"
  while (( SECONDS < deadline )); do
    code_api="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://127.0.0.1:${api_port}/health" || true)"
    if [[ "${code_api}" == "200" ]]; then
      break
    fi
    sleep 2
  done
  if [[ "${code_api}" != "200" ]]; then
    echo "[sandbox] ERRO: softforge-sandbox-api não respondeu /health 200 (HTTP ${code_api})." >&2
    exit 1
  fi

  echo "[sandbox] Aplicando migrações Alembic no banco do sandbox..."
  docker exec -w /app softforge-sandbox-api python -m alembic -c alembic.ini upgrade heads
  cmd_seed

  echo "[sandbox] Aguardando Vite HMR (http://127.0.0.1:${web_port}/)..."
  local web_deadline=$((SECONDS + 60))
  local code_web="000"
  while (( SECONDS < web_deadline )); do
    code_web="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://127.0.0.1:${web_port}/" || true)"
    if [[ "${code_web}" == "200" ]]; then
      break
    fi
    sleep 2
  done
  if [[ "${code_web}" != "200" ]]; then
    echo "[sandbox] ERRO: Vite HMR não respondeu 200 em http://127.0.0.1:${web_port}/ (HTTP ${code_web})." >&2
    exit 1
  fi

  echo "[sandbox] Sandbox pronto! Vite HMR: http://127.0.0.1:${web_port}/ | API dev: http://127.0.0.1:${api_port}/docs (login seed: admin@sandbox.local / Sandbox123!)"
}

cmd_down() {
  ensure_env_file
  echo "[sandbox] Parando containers softforge-sandbox-* (volumes preservados)..."
  (cd "${REPO_ROOT}" && compose_cmd stop)
  local running
  running="$(docker ps --filter 'name=^/softforge-sandbox-' -q)"
  if [[ -n "${running}" ]]; then
    echo "[sandbox] ERRO: Ainda existem containers softforge-sandbox-* em execução:" >&2
    docker ps --filter 'name=^/softforge-sandbox-' --format 'table {{.Names}}\t{{.Status}}' >&2
    exit 1
  fi
  echo "[sandbox] Todos os containers softforge-sandbox-* estão parados."
}

cmd_reset() {
  ensure_env_file
  echo "[sandbox] Removendo containers e volumes exclusivos do projeto 'softforge-sandbox' (down -v)..."
  (cd "${REPO_ROOT}" && compose_cmd --profile whatsapp down -v --remove-orphans)
  echo "[sandbox] Reset concluído (volumes de staging e produção intactos)."
}

cmd_status() {
  local total running
  total="$(docker ps -a --filter 'name=^/softforge-sandbox-' -q | wc -l | tr -d ' ')"
  running="$(docker ps --filter 'name=^/softforge-sandbox-' -q | wc -l | tr -d ' ')"
  echo "[sandbox] softforge-sandbox: ${running}/${total} containers ativos"
  docker ps -a --filter 'name=^/softforge-sandbox-' --format 'table {{.Names}}\t{{.Status}}\t{{.Networks}}\t{{.Ports}}'
}

case "${1:-}" in
  up)
    shift
    cmd_up "$@"
    ;;
  down)
    cmd_down
    ;;
  reset)
    cmd_reset
    ;;
  seed)
    cmd_seed
    ;;
  status)
    cmd_status
    ;;
  *)
    usage >&2
    exit 1
    ;;
esac
