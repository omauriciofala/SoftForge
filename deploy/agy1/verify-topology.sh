#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${PROJECT_ROOT}"

FAILURES=0

pass() {
  echo "[OK] $1"
}

fail() {
  echo "[FAIL] $1" >&2
  FAILURES=$((FAILURES + 1))
}

echo "=== Validação da Topologia Sanitizada (Standalone + Sandbox + Staging + Prod) ==="

REQUIRED_FILES=(
  "docker-compose.yml"
  "docker/compose.prod.yml"
  "docker/compose.dev.yml"
  ".env.prod.example"
  ".env.example"
  ".env.sandbox.example"
  "docker/dev.sh"
  "tools/scripts/seed_sandbox.py"
  "deploy/agy1/docker-compose.agy1.prod.example.yml"
  "deploy/agy1/docker-compose.agy1.staging.example.yml"
  "deploy/agy1/staging-env.sh"
  "deploy/agy1/dev-env.sh"
  "deploy/agy1/sf-site.example.yml"
  "deploy/agy1/verify-data-isolation.sh"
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

# 1a. Validar resolução standalone VPS (docker/compose.prod.yml, sem softforge-data)
if standalone_json="$(PROD_ENV_FILE=../.env.prod.example docker compose --env-file .env.prod.example -f docker/compose.prod.yml config --format json 2>/dev/null)"; then
  if printf '%s' "${standalone_json}" | python3 -c '
import json, sys
cfg = json.load(sys.stdin)
top_nets = cfg.get("networks") or {}
if "SOFTFORGE_STACK" in json.dumps(cfg):
    print("Produção NÃO pode declarar a flag de desenvolvimento SOFTFORGE_STACK", file=sys.stderr)
    sys.exit(1)
if "softforge-data" in top_nets:
    print("Standalone VPS NÃO deve depender de softforge-data", file=sys.stderr)
    sys.exit(1)
'; then
    pass "docker compose standalone (docker/compose.prod.yml) válido e independente de softforge-data"
  else
    fail "docker compose standalone vazou dependência softforge-data"
  fi
else
  fail "docker compose standalone falhou"
fi

# 1b. Validar Sandbox isolado (docker/compose.dev.yml)
if sandbox_json="$(SANDBOX_ENV_FILE=../.env.sandbox.example docker compose --env-file .env.sandbox.example -f docker/compose.dev.yml config --format json)" && \
   sandbox_wa_json="$(SANDBOX_ENV_FILE=../.env.sandbox.example docker compose --env-file .env.sandbox.example -f docker/compose.dev.yml --profile whatsapp config --format json)"; then
  if python3 -c '
import json, sys

cfg = json.loads(sys.argv[1])
wa_cfg = json.loads(sys.argv[2])
services = cfg.get("services") or {}
top_nets = cfg.get("networks") or {}

for forbidden_net in ("traefik", "softforge-data"):
    if forbidden_net in top_nets:
        print(f"Sandbox não pode declarar rede {forbidden_net}", file=sys.stderr)
        sys.exit(1)

for svc_name in ("api", "worker"):
    if ((services.get(svc_name) or {}).get("environment") or {}).get("SOFTFORGE_STACK") != "development":
        print(f"{svc_name} do desenvolvimento deve declarar SOFTFORGE_STACK=development", file=sys.stderr)
        sys.exit(1)

expected_cnames = {
    "postgres": "softforge-sandbox-postgres",
    "redis": "softforge-sandbox-redis",
    "api": "softforge-sandbox-api",
    "worker": "softforge-sandbox-worker",
    "web": "softforge-sandbox-web",
}
for k, expected in expected_cnames.items():
    svc = services.get(k) or {}
    actual_cname = svc.get("container_name")
    if actual_cname != expected:
        print(f"container_name inesperado no sandbox para {k}: {actual_cname!r}", file=sys.stderr)
        sys.exit(1)

if "whatsapp-gateway" in services:
    print("whatsapp-gateway deve ficar em profiles: [\"whatsapp\"] no sandbox", file=sys.stderr)
    sys.exit(1)
if ((wa_cfg.get("services") or {}).get("whatsapp-gateway") or {}).get("container_name") != "softforge-sandbox-whatsapp-gateway":
    print("--profile whatsapp deve expor softforge-sandbox-whatsapp-gateway", file=sys.stderr)
    sys.exit(1)

api_svc = services["api"]
if (api_svc.get("build") or {}).get("target") != "dev":
    print("Sandbox api deve usar target dev", file=sys.stderr)
    sys.exit(1)
api_ports = api_svc.get("ports") or []
if not any(str(p.get("host_ip")) == "127.0.0.1" and str(p.get("published")) == "3012" for p in api_ports if isinstance(p, dict)):
    print("Sandbox api deve publicar 127.0.0.1:3012", file=sys.stderr)
    sys.exit(1)
web_ports = services["web"].get("ports") or []
if not any(str(p.get("host_ip")) == "127.0.0.1" and str(p.get("published")) == "5173" for p in web_ports if isinstance(p, dict)):
    print("Sandbox web (Vite HMR) deve publicar 127.0.0.1:5173", file=sys.stderr)
    sys.exit(1)

for svc_name, svc in services.items():
    for v in (svc.get("volumes") or []):
        src = str(v.get("source") or "") if isinstance(v, dict) else str(v)
        if src.startswith("/var/repo"):
            print(f"Sandbox serviço {svc_name} não pode montar /var/repo ({src})", file=sys.stderr)
            sys.exit(1)
' "${sandbox_json}" "${sandbox_wa_json}"; then
    pass "Estrutura renderizada do Sandbox validada (API dev :3012 + Vite HMR :5173, sem Traefik/softforge-data//var/repo)"
  else
    fail "Estrutura renderizada do Sandbox divergente da topologia esperada"
  fi
else
  fail "docker compose config falhou para o Sandbox"
fi

# 1c. Validar templates agy1 (prod e staging)
validate_compose_template() {
  local env_label="$1"
  local override_file="$2"
  local env_file="$3"
  local expected_port="$4"
  local expected_target="$5"
  local expected_uploads="$6"
  local web_container="softforge-${env_label}-web"
  local app_prefix="softforge-${env_label}"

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

  local rendered_default_json rendered_web rendered_local_data
  rendered_default_json="$(ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" config --format json)"
  rendered_web="$(ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" --profile web config)"

  if printf '%s' "${rendered_default_json}" | python3 -c '
import json
import sys

env_label, port, target, uploads, web_container = sys.argv[1:6]
cfg = json.load(sys.stdin)
services = cfg.get("services") or {}
top_nets = cfg.get("networks") or {}

if "softforge-data" not in top_nets or not top_nets["softforge-data"].get("external"):
    print(f"Rede externa softforge-data ausente em {env_label}", file=sys.stderr)
    sys.exit(1)

if web_container in {s.get("container_name") for s in services.values()}:
    print(f"{web_container} vazou para o perfil padrão em {env_label}", file=sys.stderr)
    sys.exit(1)

expected_apps = {
    "whatsapp-gateway": f"softforge-{env_label}-whatsapp-gateway",
    "api": f"softforge-{env_label}-api",
    "worker": f"softforge-{env_label}-worker",
}
for svc_key, cname in expected_apps.items():
    svc = services.get(svc_key) or {}
    actual_cname = svc.get("container_name")
    if actual_cname != cname:
        print(f"container_name inesperado para {svc_key}: {actual_cname}", file=sys.stderr)
        sys.exit(1)

api_svc = services.get("api") or {}
api_env = api_svc.get("environment") or {}
if str(api_env.get("SERVE_SPA", "")).lower() != "true":
    print(f"SERVE_SPA != true em api ({env_label})", file=sys.stderr)
    sys.exit(1)
build_target = (api_svc.get("build") or {}).get("target")
if build_target != target:
    print(f"Target inesperado de build em api ({env_label}): {build_target}", file=sys.stderr)
    sys.exit(1)

ports = api_svc.get("ports") or []
if not any(str(p.get("host_ip")) == "127.0.0.1" and str(p.get("published")) == str(port) for p in ports if isinstance(p, dict)):
    print(f"Porta loopback 127.0.0.1:{port} ausente em api ({env_label})", file=sys.stderr)
    sys.exit(1)

vol_sources = [str(v.get("source") or "") for v in (api_svc.get("volumes") or []) if isinstance(v, dict)]
vol_targets = [str(v.get("target") or "") for v in (api_svc.get("volumes") or []) if isinstance(v, dict)]
if uploads not in vol_sources:
    print(f"Volume de uploads {uploads} ausente em api ({env_label})", file=sys.stderr)
    sys.exit(1)

pg_nets = set(((services.get("postgres") or {}).get("networks") or {}).keys())
redis_svc = services.get("redis") or {}
redis_nets = set((redis_svc.get("networks") or {}).keys())

if env_label == "prod":
    if (services.get("postgres") or {}).get("container_name") != "softforge-prod-postgres":
        print("postgres ausente ou mal nomeado no perfil padrão de prod", file=sys.stderr)
        sys.exit(1)
    if redis_svc.get("container_name") != "softforge-prod-redis":
        print("redis ausente ou mal nomeado no perfil padrão de prod", file=sys.stderr)
        sys.exit(1)
    if "softforge-data" not in pg_nets:
        print("softforge-prod-postgres deve participar de softforge-data", file=sys.stderr)
        sys.exit(1)
    if "softforge-data" in redis_nets:
        print("softforge-prod-redis NÃO deve participar de softforge-data (isolamento físico N2B-B5Q)", file=sys.stderr)
        sys.exit(1)
else:
    if (services.get("worker") or {}).get("build", {}).get("target") != "prod":
        print("worker em staging deve usar target prod", file=sys.stderr)
        sys.exit(1)
    if "/app/web_dist" not in vol_targets:
        print("Staging prod-spa deve montar ./apps/web/dist:/app/web_dist:ro (ADR-0024)", file=sys.stderr)
        sys.exit(1)
    if "/app" in vol_targets:
        print("Staging prod-spa NÃO deve fazer bind mount de código em /app", file=sys.stderr)
        sys.exit(1)
    actual_repo_root = api_env.get("REPO_ROOT")
    if str(actual_repo_root or "") != "/var/repo/dev2-sf.redepronta.com":
        print(f"REPO_ROOT inesperado em staging: {actual_repo_root!r}", file=sys.stderr)
        sys.exit(1)
    if "/var/repo" in vol_sources:
        print("Staging NÃO deve montar /var/repo raiz inteiro", file=sys.stderr)
        sys.exit(1)
    if "/var/repo/dev2-sf.redepronta.com" not in vol_sources:
        print("Staging deve montar apenas /var/repo/dev2-sf.redepronta.com escopado", file=sys.stderr)
        sys.exit(1)
    if "postgres" in services:
        print("softforge-dev-postgres vazou para o perfil padrão de staging", file=sys.stderr)
        sys.exit(1)
    if redis_svc.get("container_name") != "softforge-dev-redis":
        print("softforge-dev-redis dedicado deve estar ativo no perfil padrão de staging", file=sys.stderr)
        sys.exit(1)
    if "softforge-data" in redis_nets:
        print("softforge-dev-redis NÃO deve conectar em softforge-data", file=sys.stderr)
        sys.exit(1)
    for app_svc in ("api", "worker", "whatsapp-gateway"):
        if "softforge-data" not in set(((services.get(app_svc) or {}).get("networks") or {}).keys()):
            print(f"{app_svc} em staging deve conectar em softforge-data", file=sys.stderr)
            sys.exit(1)
' "${env_label}" "${expected_port}" "${expected_target}" "${expected_uploads}" "${web_container}"; then
    pass "Estrutura renderizada de ${env_label} conforme ADR-0016/ADR-0017/N2B-B5Q/HT8-Q3E"
  else
    fail "Estrutura renderizada de ${env_label} divergente da topologia esperada"
  fi

  if printf '%s\n' "${rendered_web}" | grep -q "container_name: ${web_container}"; then
    pass "Perfil opcional --profile web preserva rollback (${web_container})"
  else
    fail "Perfil opcional --profile web não expôs ${web_container}"
  fi

  if [[ "${env_label}" == "dev" ]]; then
    rendered_local_data="$(ENV_FILE="${env_file}" docker compose --env-file "${env_file}" -f docker-compose.yml -f "${override_file}" --profile local-data config)"
    if printf '%s\n' "${rendered_local_data}" | grep -q "container_name: softforge-dev-postgres" && \
       printf '%s\n' "${rendered_local_data}" | grep -q "container_name: softforge-dev-redis"; then
      pass "Perfil opcional --profile local-data preserva rollback de Postgres local em staging (e mantém softforge-dev-redis)"
    else
      fail "Perfil opcional --profile local-data não expôs softforge-dev-postgres/redis"
    fi
  fi
}

validate_compose_template \
  "prod" \
  "deploy/agy1/docker-compose.agy1.prod.example.yml" \
  ".env.prod.example" \
  "3010" \
  "prod-spa" \
  "/var/repo/sf.redepronta.com/uploads"

validate_compose_template \
  "dev" \
  "deploy/agy1/docker-compose.agy1.staging.example.yml" \
  ".env.prod.example" \
  "3011" \
  "prod-spa" \
  "/var/repo/dev2-sf.redepronta.com/uploads"

# 2. Garantir que arquivos reais com segredos ficam ignorados e fora do índice Git
for secret_file in ".env" ".env.prod" ".env.sandbox" "docker-compose.agy1.yml"; do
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

# 3. Scan estático anti-segredos nos templates versionados e checagem de sf-site.example.yml
if python3 - << 'PY'
import re
import sys
from pathlib import Path

templates = [
    Path("deploy/agy1/docker-compose.agy1.prod.example.yml"),
    Path("deploy/agy1/docker-compose.agy1.staging.example.yml"),
    Path("deploy/agy1/sf-site.example.yml"),
    Path("docker/compose.dev.yml"),
    Path(".env.sandbox.example"),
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
    for ln in Path("deploy/agy1/sf-site.example.yml").read_text(encoding="utf-8").splitlines()
    if ln.strip() and not ln.strip().startswith("#")
]
traefik_text = "\n".join(traefik_lines)

for expected_url in ("http://softforge-prod-api:8000", "http://softforge-dev-api:8000"):
    if expected_url not in traefik_text:
        errors.append(f"deploy/agy1/sf-site.example.yml: URL esperada ausente ({expected_url})")

for forbidden in ("nginx", "caddy", "softforge-prod-web", "softforge-dev-web", ":3010", ":3011", ":3012"):
    if forbidden.lower() in traefik_text.lower():
        errors.append(f"deploy/agy1/sf-site.example.yml: referência proibida '{forbidden}' em regra/serviço")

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

echo "=== SUCESSO: topologia sanitizada (sandbox + staging + prod) validada ==="
