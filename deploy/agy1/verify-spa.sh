#!/usr/bin/env bash
set -euo pipefail

ENV_NAME="${1:-}"
if [[ "${ENV_NAME}" == "dev" ]]; then
  echo "[DEPRECADO] Alvo 'dev' em verify-spa.sh agora é 'staging' (alias temporário)." >&2
  ENV_NAME="staging"
fi
if [[ "${ENV_NAME}" != "staging" && "${ENV_NAME}" != "prod" ]]; then
  echo "Uso: deploy/agy1/verify-spa.sh <staging|prod>" >&2
  exit 1
fi

if [[ "${ENV_NAME}" == "staging" ]]; then
  BASE_URL="https://dev-softforge.redepronta.com"
  HOSTS=(
    "dev-softforge.redepronta.com"
    "dev-softforge.agy1.redepronta.com"
    "dev-skills.redepronta.com"
    "dev-skills.agy1.redepronta.com"
    "dev-docs.agy1.redepronta.com"
  )
  OPTIONAL_DNS_HOSTS=(
    "dev-docs.redepronta.com"
  )
  WEB_CONTAINER="softforge-dev-web"
  API_CONTAINER="softforge-dev-api"
  EXPECTED_PORT="3011"
else
  BASE_URL="https://softforge.redepronta.com"
  HOSTS=(
    "softforge.redepronta.com"
    "softforge.agy1.redepronta.com"
    "skills.redepronta.com"
    "skills.agy1.redepronta.com"
    "docs.agy1.redepronta.com"
  )
  OPTIONAL_DNS_HOSTS=(
    "docs.redepronta.com"
  )
  WEB_CONTAINER="softforge-prod-web"
  API_CONTAINER="softforge-prod-api"
  EXPECTED_PORT="3010"
fi

FAILURES=0

check_no_proxy_server_header() {
  local headers="$1"
  local label="$2"
  local server_hdr
  server_hdr="$(printf '%s\n' "${headers}" | tr -d '\r' | grep -i '^server:' || true)"
  if printf '%s\n' "${server_hdr}" | grep -qiE 'nginx|caddy'; then
    echo "[FAIL] ${label} expõe header indesejado '${server_hdr}'" >&2
    FAILURES=$((FAILURES + 1))
    return 1
  fi
  return 0
}

check_html_page() {
  local url="$1"
  local expect_no_cache="$2"
  local hdr_file body_file status cc
  hdr_file="$(mktemp)"
  body_file="$(mktemp)"
  status="$(curl -s -D "${hdr_file}" -o "${body_file}" -w '%{http_code}' --max-time 8 "${url}" || true)"

  if [[ "${status}" != "200" ]]; then
    echo "[FAIL] ${url} retornou HTTP '${status:-erro}' (esperado 200)" >&2
    FAILURES=$((FAILURES + 1))
    rm -f "${hdr_file}" "${body_file}"
    return
  fi

  if ! grep -q '<div id="root"></div>' "${body_file}"; then
    echo "[FAIL] ${url} não retornou o HTML da SPA (<div id=\"root\"></div>)" >&2
    FAILURES=$((FAILURES + 1))
    rm -f "${hdr_file}" "${body_file}"
    return
  fi

  if [[ "${expect_no_cache}" == "1" ]]; then
    cc="$(tr -d '\r' < "${hdr_file}" | grep -i '^cache-control:' || true)"
    if ! printf '%s\n' "${cc}" | grep -qi 'no-cache'; then
      echo "[FAIL] ${url} sem Cache-Control: no-cache (recebido: '${cc:-vazio}')" >&2
      FAILURES=$((FAILURES + 1))
      rm -f "${hdr_file}" "${body_file}"
      return
    fi
  fi

  if check_no_proxy_server_header "$(cat "${hdr_file}")" "${url}"; then
    echo "[OK] ${url} -> HTTP 200 SPA (no-cache, sem nginx/caddy)"
  fi
  rm -f "${hdr_file}" "${body_file}"
}

echo "=== Verificação SPA na API (${ENV_NAME}: ${BASE_URL}) ==="

for h in "${HOSTS[@]}"; do
  check_html_page "https://${h}/" "1"
done

for h in "${OPTIONAL_DNS_HOSTS[@]}"; do
  if getent ahosts "${h}" >/dev/null 2>&1; then
    check_html_page "https://${h}/" "1"
  else
    echo "[AVISO] DNS ainda não propagado para ${h} (criar registro A -> 212.56.43.46 na Cloudflare)"
  fi
done

check_html_page "${BASE_URL}/ia/tarefas" "1"
check_html_page "${BASE_URL}/docs/inicio-rapido" "1"

# 3. 404 JSON para API inexistente
api_hdr="$(mktemp)"
api_body="$(mktemp)"
api_status="$(curl -s -D "${api_hdr}" -o "${api_body}" -w '%{http_code}' --max-time 8 "${BASE_URL}/api/v1/__nao_existe__" || true)"
api_ct="$(tr -d '\r' < "${api_hdr}" | grep -i '^content-type:' || true)"
if [[ "${api_status}" == "404" ]] && printf '%s\n' "${api_ct}" | grep -qi 'application/json' && ! grep -q '<div id="root">' "${api_body}"; then
  echo "[OK] ${BASE_URL}/api/v1/__nao_existe__ -> HTTP 404 JSON"
else
  echo "[FAIL] ${BASE_URL}/api/v1/__nao_existe__ -> HTTP ${api_status} (${api_ct})" >&2
  FAILURES=$((FAILURES + 1))
fi
rm -f "${api_hdr}" "${api_body}"

# 4. /health
health_hdr="$(mktemp)"
health_body="$(mktemp)"
health_status="$(curl -s -D "${health_hdr}" -o "${health_body}" -w '%{http_code}' --max-time 8 "${BASE_URL}/health" || true)"
if [[ "${health_status}" == "200" ]]; then
  if health_version="$(python3 - "${health_body}" "${EXPECTED_VERSION:-}" << 'PY'
import json
import sys
from pathlib import Path


def normalize(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] in ("v", "V") and s[1].isdigit():
        return s[1:]
    return s


try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError) as exc:
    print(f"JSON inválido em /health: {exc}", file=sys.stderr)
    sys.exit(1)

if data.get("status") != "healthy":
    print(f"status inesperado em /health: {data.get('status')!r}", file=sys.stderr)
    sys.exit(1)

ver = data.get("version")
if not isinstance(ver, str) or not ver.strip():
    print(f"version ausente ou vazia em /health: {ver!r}", file=sys.stderr)
    sys.exit(1)

expected_raw = sys.argv[2]
if expected_raw.strip():
    expected = normalize(expected_raw)
    if ver != expected:
        print(f"version divergente em /health: recebido {ver!r}, esperado {expected!r}", file=sys.stderr)
        sys.exit(1)

print(ver)
PY
  )"; then
    if check_no_proxy_server_header "$(cat "${health_hdr}")" "${BASE_URL}/health"; then
      echo "[OK] ${BASE_URL}/health -> HTTP 200 (healthy, version=${health_version})"
    fi
  else
    echo "[FAIL] ${BASE_URL}/health retornou JSON ou versão inválida" >&2
    FAILURES=$((FAILURES + 1))
  fi
else
  echo "[FAIL] ${BASE_URL}/health -> HTTP ${health_status}" >&2
  FAILURES=$((FAILURES + 1))
fi
rm -f "${health_hdr}" "${health_body}"

# 5. Asset em /assets/* com cache longo
asset_path="$(curl -s --max-time 8 "${BASE_URL}/" | grep -oE '/assets/[^"'\'' ]+\.(js|css)' | head -n1 || true)"
if [[ -z "${asset_path}" ]]; then
  echo "[FAIL] Não foi possível localizar /assets/*.js|css no HTML de ${BASE_URL}/" >&2
  FAILURES=$((FAILURES + 1))
else
  asset_hdr="$(mktemp)"
  asset_status="$(curl -s -D "${asset_hdr}" -o /dev/null -w '%{http_code}' --max-time 8 "${BASE_URL}${asset_path}" || true)"
  asset_cc="$(tr -d '\r' < "${asset_hdr}" | grep -i '^cache-control:' || true)"
  if [[ "${asset_status}" == "200" ]] && printf '%s\n' "${asset_cc}" | grep -qi 'max-age=31536000'; then
    echo "[OK] ${BASE_URL}${asset_path} -> HTTP 200 (${asset_cc})"
  else
    echo "[FAIL] ${BASE_URL}${asset_path} -> HTTP ${asset_status} (${asset_cc:-sem cache-control})" >&2
    FAILURES=$((FAILURES + 1))
  fi
  rm -f "${asset_hdr}"
fi

# 6. /mcp e /s/* reservados (não engolidos pela SPA)
mcp_status="$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "${BASE_URL}/mcp" || true)"
if [[ "${mcp_status}" == "405" ]]; then
  echo "[OK] ${BASE_URL}/mcp (GET) -> HTTP 405 (rota MCP preservada)"
else
  echo "[FAIL] ${BASE_URL}/mcp (GET) retornou HTTP ${mcp_status} (esperado 405)" >&2
  FAILURES=$((FAILURES + 1))
fi

share_body="$(mktemp)"
share_status="$(curl -s -o "${share_body}" -w '%{http_code}' --max-time 8 "${BASE_URL}/s/__nao_existe__" || true)"
if [[ "${share_status}" == "404" ]] && ! grep -q '<div id="root">' "${share_body}"; then
  echo "[OK] ${BASE_URL}/s/__nao_existe__ -> HTTP 404 (não engolido pela SPA)"
else
  echo "[FAIL] ${BASE_URL}/s/__nao_existe__ -> HTTP ${share_status}" >&2
  FAILURES=$((FAILURES + 1))
fi
rm -f "${share_body}"

# 7. Container web parado/ausente e API publicada na porta loopback esperada + rede traefik
if docker ps --filter "name=^/${WEB_CONTAINER}$" --format '{{.Names}}' | grep -qx "${WEB_CONTAINER}"; then
  echo "[FAIL] Container legado ${WEB_CONTAINER} ainda está rodando" >&2
  FAILURES=$((FAILURES + 1))
else
  echo "[OK] Container ${WEB_CONTAINER} não está rodando"
fi

api_port_map="$(docker port "${API_CONTAINER}" 8000/tcp 2>/dev/null || true)"
if printf '%s\n' "${api_port_map}" | grep -qx "127.0.0.1:${EXPECTED_PORT}"; then
  echo "[OK] ${API_CONTAINER} publica 127.0.0.1:${EXPECTED_PORT}->8000/tcp"
else
  echo "[FAIL] ${API_CONTAINER} não publica 127.0.0.1:${EXPECTED_PORT}->8000/tcp (atual: '${api_port_map:-vazio}')" >&2
  FAILURES=$((FAILURES + 1))
fi

if docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "${API_CONTAINER}" 2>/dev/null | grep -qw "traefik"; then
  echo "[OK] ${API_CONTAINER} conectado à rede overlay 'traefik'"
else
  echo "[FAIL] ${API_CONTAINER} não está conectado à rede overlay 'traefik'" >&2
  FAILURES=$((FAILURES + 1))
fi

if (( FAILURES > 0 )); then
  echo "=== FALHA: ${FAILURES} verificação(ões) reprovada(s) ===" >&2
  exit 1
fi

echo "=== SUCESSO: SPA na API e borda Traefik verificadas (${ENV_NAME}) ==="
