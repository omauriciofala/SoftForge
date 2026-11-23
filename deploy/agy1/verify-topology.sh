#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

FAILURES=0

pass() {
  echo "[OK] $1"
}

fail() {
  echo "[FAIL] $1" >&2
  FAILURES=$((FAILURES + 1))
}

echo "=== Validação da Topologia Sanitizada do agy1 (${REPO_ROOT}) ==="

REQUIRED_FILES=(
  "docker-compose.yml"
  ".env.prod.example"
  ".env.example"
  "deploy/agy1/docker-compose.agy1.prod.example.yml"
  "deploy/agy1/docker-compose.agy1.dev.example.yml"
  "deploy/agy1/softforge-site.example.yml"
  "deploy/agy1/README.md"
)

for rel in "${REQUIRED_FILES[@]}"; do
  if [[ -f "${rel}" ]]; then
    pass "Arquivo presente: ${rel}"
  else
    fail "Arquivo obrigatório ausente: ${rel}"
  fi
done

if (( FAILURES > 0 )); then
  echo "=== FALHA: arquivos obrigatórios ausentes (${FAILURES}) ===" >&2
  exit 1
fi

# 1. Validar resolução do Docker Compose (prod e dev, padrão e --profile web)
validate_compose_template() {
  local env_label="$1"
  local override_file="$2"
  local env_file="$3"
  local expected_port="$4"
  local expected_target="$5"
  local expected_uploads="$6"
  local web_container="softforge-${env_label}-web"

  if ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" config --quiet; then
    pass "docker compose config --quiet (${env_label}: ${override_file})"
  else
    fail "docker compose config --quiet falhou (${env_label}: ${override_file})"
    return
  fi

  if ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" --profile web config --quiet; then
    pass "docker compose --profile web config --quiet (${env_label})"
  else
    fail "docker compose --profile web config --quiet falhou (${env_label})"
    return
  fi

  local rendered_default rendered_web
  rendered_default="$(ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" config)"
  rendered_web="$(ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" --profile web config)"

  if printf '%s\n' "${rendered_default}" | python3 -c '
import sys

env_label, port, target, uploads, web_container = sys.argv[1:6]
cfg = sys.stdin.read()

required_tokens = [
    f"container_name: softforge-{env_label}-postgres",
    f"container_name: softforge-{env_label}-redis",
    f"container_name: softforge-{env_label}-whatsapp-gateway",
    f"container_name: softforge-{env_label}-api",
    f"container_name: softforge-{env_label}-worker",
    "host_ip: 127.0.0.1",
    f"published: \"{port}\"",
    "SERVE_SPA: \"true\"",
    f"target: {target}",
    uploads,
    "external: true",
]

if env_label == "dev":
    required_tokens.append("/app/web_dist")

missing = [tok for tok in required_tokens if tok not in cfg]
if missing:
    print(f"Tokens ausentes no compose renderizado ({env_label}): {missing}", file=sys.stderr)
    sys.exit(1)

if web_container in cfg:
    print(f"Container legado {web_container} vazou no perfil padrão sem --profile web!", file=sys.stderr)
    sys.exit(1)
' "${env_label}" "${expected_port}" "${expected_target}" "${expected_uploads}" "${web_container}"; then
    pass "Estrutura renderizada de ${env_label} conforme ADR-0016 (sem ${web_container} no perfil padrão)"
  else
    fail "Estrutura renderizada de ${env_label} divergente da topologia esperada"
  fi

  if printf '%s\n' "${rendered_web}" | grep -q "container_name: ${web_container}"; then
    pass "Perfil opcional --profile web preserva rollback (${web_container})"
  else
    fail "Perfil opcional --profile web não expôs ${web_container}"
  fi
}

validate_compose_template \
  "prod" \
  "deploy/agy1/docker-compose.agy1.prod.example.yml" \
  ".env.prod.example" \
  "3010" \
  "prod-spa" \
  "/var/repo/softforge.redepronta.com/uploads"

validate_compose_template \
  "dev" \
  "deploy/agy1/docker-compose.agy1.dev.example.yml" \
  ".env.prod.example" \
  "3011" \
  "dev" \
  "/var/repo/dev-softforge.redepronta.com/uploads"

# 2. Garantir que arquivos reais com segredos ficam ignorados e fora do índice Git
for secret_file in ".env" ".env.prod" "docker-compose.agy1.yml"; do
  if git check-ignore -q "${secret_file}"; then
    pass "${secret_file} protegido pelo .gitignore"
  else
    fail "${secret_file} NÃO está ignorado pelo .gitignore"
  fi

  if git ls-files --error-unmatch "${secret_file}" >/dev/null 2>&1; then
    fail "${secret_file} está rastreado no índice Git (remova do Git!)"
  else
    pass "${secret_file} ausente do índice Git"
  fi
done

# 3. Scan estático anti-segredos nos templates versionados e checagem de softforge-site.example.yml
if python3 - << 'PY'
import re
import sys
from pathlib import Path

templates = [
    Path("deploy/agy1/docker-compose.agy1.prod.example.yml"),
    Path("deploy/agy1/docker-compose.agy1.dev.example.yml"),
    Path("deploy/agy1/softforge-site.example.yml"),
]

secret_patterns = [
    ("Chave privada PEM", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("Token GitHub", re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("Chave AWS", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Chave OpenAI/Sk", re.compile(r"\bsk-[A-Za-z0-9]{16,}")),
]

literal_env_re = re.compile(
    r"^\s*(SECRET_KEY|POSTGRES_PASSWORD|WHATSAPP_WEBHOOK_SECRET|STALWART_ADMIN_PASSWORD)\s*:\s*['\"]?([^\s$'\"#][^'\"#]*)"
)

errors: list[str] = []
for tpl in templates:
    content = tpl.read_text(encoding="utf-8")
    for label, regex in secret_patterns:
        if regex.search(content):
            errors.append(f"{tpl}: padrão sensível detectado ({label})")
    for idx, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        m = literal_env_re.match(line)
        if m:
            errors.append(f"{tpl}:{idx}: variável sensível {m.group(1)} com literal hardcoded")

traefik_lines = [
    ln.strip()
    for ln in Path("deploy/agy1/softforge-site.example.yml").read_text(encoding="utf-8").splitlines()
    if ln.strip() and not ln.strip().startswith("#")
]
traefik_text = "\n".join(traefik_lines)

for expected_url in ("http://softforge-prod-api:8000", "http://softforge-dev-api:8000"):
    if expected_url not in traefik_text:
        errors.append(f"deploy/agy1/softforge-site.example.yml: URL esperada ausente ({expected_url})")

for forbidden in ("nginx", "caddy", "softforge-prod-web", "softforge-dev-web", ":3010", ":3011"):
    if forbidden.lower() in traefik_text.lower():
        errors.append(f"deploy/agy1/softforge-site.example.yml: referência proibida '{forbidden}' em regra/serviço")

if errors:
    for err in errors:
        print(f"[ERRO] {err}", file=sys.stderr)
    sys.exit(1)
PY
then
  pass "Scan anti-segredos e consistência do template Traefik aprovados"
else
  fail "Scan anti-segredos ou template Traefik falhou"
fi

if (( FAILURES > 0 )); then
  echo "=== FALHA: ${FAILURES} verificação(ões) reprovada(s) ===" >&2
  exit 1
fi

echo "=== SUCESSO: topologia sanitizada agy1 validada ==="
