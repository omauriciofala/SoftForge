#!/usr/bin/env bash
set -euo pipefail

WITH_DEV=0
for arg in "$@"; do
  case "${arg}" in
    --with-dev)
      WITH_DEV=1
      ;;
    -h|--help)
      echo "Uso: deploy/agy1/verify-edge.sh [--with-dev]"
      exit 0
      ;;
    *)
      echo "Argumento desconhecido: ${arg}" >&2
      echo "Uso: deploy/agy1/verify-edge.sh [--with-dev]" >&2
      exit 1
      ;;
  esac
done

FAILURES=0

check_https_no_proxy() {
  local url="$1"
  local headers status server_hdr
  headers="$(curl -sI --max-time 8 "${url}" 2>/dev/null | tr -d '\r' || true)"
  status="$(printf '%s\n' "${headers}" | awk 'NR==1 {print $2}')"
  server_hdr="$(printf '%s\n' "${headers}" | grep -i '^server:' || true)"

  if [[ "${status}" != "200" ]]; then
    echo "[FAIL] ${url} retornou HTTP '${status:-erro}' (esperado 200)" >&2
    FAILURES=$((FAILURES + 1))
    return
  fi

  if printf '%s\n' "${server_hdr}" | grep -qiE 'nginx|caddy'; then
    echo "[FAIL] ${url} ainda expõe header '${server_hdr}'" >&2
    FAILURES=$((FAILURES + 1))
    return
  fi

  echo "[OK] ${url} -> HTTP 200 (sem server: nginx/caddy)"
}

check_health_no_proxy() {
  local url="$1"
  local tmp_hdr status server_hdr
  tmp_hdr="$(mktemp)"
  status="$(curl -s -D "${tmp_hdr}" -o /dev/null -w '%{http_code}' --max-time 8 "${url}" || true)"
  server_hdr="$(tr -d '\r' < "${tmp_hdr}" | grep -i '^server:' || true)"
  rm -f "${tmp_hdr}"

  if [[ "${status}" != "200" ]]; then
    echo "[FAIL] ${url} retornou HTTP '${status:-erro}' (esperado 200)" >&2
    FAILURES=$((FAILURES + 1))
    return
  fi

  if printf '%s\n' "${server_hdr}" | grep -qiE 'nginx|caddy'; then
    echo "[FAIL] ${url} ainda expõe header '${server_hdr}'" >&2
    FAILURES=$((FAILURES + 1))
    return
  fi

  echo "[OK] ${url} -> HTTP 200 (sem server: nginx/caddy)"
}

echo "=== Verificação da Borda Traefik (modo: $([[ "${WITH_DEV}" -eq 1 ]] && echo 'with-dev' || echo 'padrao-dev-parado')) ==="

PROD_HOSTS=(
  "softforge.redepronta.com"
  "softforge.agy1.redepronta.com"
  "skills.redepronta.com"
  "skills.agy1.redepronta.com"
  "docs.agy1.redepronta.com"
)
OPTIONAL_PROD_DNS_HOSTS=(
  "docs.redepronta.com"
)

for host in "${PROD_HOSTS[@]}"; do
  check_https_no_proxy "https://${host}/"
done
for host in "${OPTIONAL_PROD_DNS_HOSTS[@]}"; do
  if getent ahosts "${host}" >/dev/null 2>&1; then
    check_https_no_proxy "https://${host}/"
  else
    echo "[AVISO] DNS ainda não propagado para ${host} (criar registro A -> 212.56.43.46 na Cloudflare)"
  fi
done
check_health_no_proxy "https://softforge.redepronta.com/health"

if systemctl is-active --quiet nginx; then
  echo "[OK] Serviço nginx ativo para demais projetos"
else
  echo "[FAIL] Serviço nginx não está ativo" >&2
  FAILURES=$((FAILURES + 1))
fi

agy1_status="$(curl -sI --max-time 8 https://agy1.redepronta.com/ 2>/dev/null | tr -d '\r' | awk 'NR==1 {print $2}' || true)"
if [[ "${agy1_status}" == "200" ]]; then
  echo "[OK] https://agy1.redepronta.com/ -> HTTP 200 (Nginx preservado)"
else
  echo "[FAIL] https://agy1.redepronta.com/ retornou HTTP '${agy1_status:-erro}' (esperado 200)" >&2
  FAILURES=$((FAILURES + 1))
fi

if [[ "${WITH_DEV}" -eq 1 ]]; then
  DEV_HOSTS=(
    "dev-softforge.redepronta.com"
    "dev-softforge.agy1.redepronta.com"
    "dev-skills.redepronta.com"
    "dev-skills.agy1.redepronta.com"
    "dev-docs.agy1.redepronta.com"
  )
  OPTIONAL_DEV_DNS_HOSTS=(
    "dev-docs.redepronta.com"
  )
  for host in "${DEV_HOSTS[@]}"; do
    check_https_no_proxy "https://${host}/"
  done
  for host in "${OPTIONAL_DEV_DNS_HOSTS[@]}"; do
    if getent ahosts "${host}" >/dev/null 2>&1; then
      check_https_no_proxy "https://${host}/"
    else
      echo "[AVISO] DNS ainda não propagado para ${host} (criar registro A -> 212.56.43.46 na Cloudflare)"
    fi
  done
  check_health_no_proxy "https://dev-softforge.redepronta.com/health"
else
  running_dev="$(docker ps --filter 'name=^/softforge-dev-' --format '{{.Names}}' || true)"
  if [[ -z "${running_dev}" ]]; then
    echo "[OK] Zero containers softforge-dev-* rodando"
  else
    echo "[FAIL] Containers softforge-dev-* ainda em execução:" >&2
    printf '%s\n' "${running_dev}" >&2
    FAILURES=$((FAILURES + 1))
  fi

  unused_dangling="$(python3 - << 'PY'
import subprocess

cids = [
    c.strip()
    for c in subprocess.check_output(["docker", "ps", "-aq"], text=True).splitlines()
    if c.strip()
]
used = set()
if cids:
    out = subprocess.check_output(
        ["docker", "inspect", "--format", "{{.Image}}", *cids],
        text=True,
    )
    used = {line.strip() for line in out.splitlines() if line.strip()}

dangling = [
    img.strip()
    for img in subprocess.check_output(
        ["docker", "images", "-f", "dangling=true", "--no-trunc", "-q"],
        text=True,
    ).splitlines()
    if img.strip()
]
unused = [img for img in dangling if img not in used]
print("\n".join(unused))
PY
)"
  if [[ -z "${unused_dangling}" ]]; then
    echo "[OK] Zero imagens dangling não utilizadas (0 órfãs)"
  else
    echo "[FAIL] Imagens dangling não utilizadas detectadas:" >&2
    printf '%s\n' "${unused_dangling}" >&2
    FAILURES=$((FAILURES + 1))
  fi

  build_cache_mb="$(python3 - << 'PY'
import re, subprocess

res = subprocess.run(
    ["docker", "system", "df", "--format", "{{.Type}}\t{{.Size}}"],
    capture_output=True,
    text=True,
    check=True,
)
size_str = "0B"
for line in res.stdout.splitlines():
    parts = line.split("\t", 1)
    if len(parts) == 2 and parts[0].strip().lower() == "build cache":
        size_str = parts[1].strip()
        break

m = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*([KMGTP]?i?B)$", size_str, re.IGNORECASE)
if not m:
    raise SystemExit(f"Formato inesperado de Build Cache: {size_str!r}")

val = float(m.group(1))
unit = m.group(2).upper()
factors = {
    "B": 1 / (1024 * 1024),
    "KB": 1000 / (1024 * 1024),
    "KIB": 1 / 1024,
    "MB": 1.0,
    "MIB": 1.0,
    "GB": 1000.0,
    "GIB": 1024.0,
    "TB": 1000 * 1000.0,
    "TIB": 1024 * 1024.0,
}
print(f"{val * factors[unit]:.2f}")
PY
)"
  if python3 -c "import sys; sys.exit(0 if float('${build_cache_mb}') <= 100.0 else 1)"; then
    echo "[OK] Build cache Docker: ${build_cache_mb} MB (<= 100 MB)"
  else
    echo "[FAIL] Build cache Docker acima de 100 MB: ${build_cache_mb} MB" >&2
    FAILURES=$((FAILURES + 1))
  fi

  avail_mb="$(df -BM --output=avail / | tail -n1 | tr -dc '0-9')"
  if (( avail_mb >= 23552 )); then
    echo "[OK] Espaço livre em /: ${avail_mb} MB (>= 23552 MB / 23 GiB)"
  else
    echo "[FAIL] Espaço livre em / insuficiente: ${avail_mb} MB (esperado >= 23552 MB)" >&2
    FAILURES=$((FAILURES + 1))
  fi
fi

if (( FAILURES > 0 )); then
  echo "=== FALHA: ${FAILURES} verificação(ões) reprovada(s) ===" >&2
  exit 1
fi

echo "=== SUCESSO: todas as verificações passaram ==="
