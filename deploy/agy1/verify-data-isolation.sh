#!/usr/bin/env bash
set -euo pipefail

# Verificação determinística do isolamento físico, lógico e de rede da camada de dados
# no agy1 (Minimalismo Nível 2 / ADR-0017 / N2B-B5Q).
# Modo padrão (tolerante): quando staging está parado (0 containers), pula apenas checagens de
# runtime dev/staging (etapas 3 e 4a) com [AVISO] mantendo rede, dados de prod, pg_roles e backups.
# Use --require-staging (ou --require-dev legado) para exigir os 4 containers softforge-dev-* ativos.
# Nunca imprime senhas, tokens ou DSNs com credenciais.

REQUIRE_DEV=0
for arg in "$@"; do
  case "${arg}" in
    --require-staging|--require-dev) REQUIRE_DEV=1 ;;
    -h|--help)
      echo "Uso: bash deploy/agy1/verify-data-isolation.sh [--require-staging|--require-dev]"
      exit 0
      ;;
    *)
      echo "Argumento desconhecido: ${arg}" >&2
      exit 2
      ;;
  esac
done

FAILURES=0

pass() {
  echo "[OK] $1"
}

warn() {
  echo "[AVISO] $1"
}

fail() {
  echo "[FAIL] $1" >&2
  FAILURES=$((FAILURES + 1))
}

has_network() {
  local cname="$1"
  local net_name="$2"
  docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "${cname}" 2>/dev/null | grep -qw "${net_name}"
}

echo "=== Verificação de Isolamento da Camada de Dados (agy1) ==="

# 1. Rede interna softforge-data
if docker network inspect softforge-data >/dev/null 2>&1; then
  is_internal="$(docker network inspect -f '{{.Internal}}' softforge-data 2>/dev/null || echo false)"
  if [[ "${is_internal}" == "true" ]]; then
    pass "Rede Docker 'softforge-data' ativa e isolada (Internal=true)"
  else
    fail "Rede Docker 'softforge-data' NÃO está com Internal=true (atual: ${is_internal})"
  fi
else
  fail "Rede Docker 'softforge-data' não existe"
fi

# 2. Dados em produção: softforge-prod-postgres conectado em softforge-data; softforge-prod-redis FORA de softforge-data
if [[ "$(docker inspect -f '{{.State.Running}}' softforge-prod-postgres 2>/dev/null || echo false)" != "true" ]]; then
  fail "Container compartilhado softforge-prod-postgres não está rodando"
else
  if has_network softforge-prod-postgres softforge-data && has_network softforge-prod-postgres softforge-prod_default; then
    pass "softforge-prod-postgres ativo nas redes 'softforge-prod_default' e 'softforge-data'"
  else
    fail "softforge-prod-postgres não possui as redes esperadas (softforge-prod_default + softforge-data)"
  fi
fi

if [[ "$(docker inspect -f '{{.State.Running}}' softforge-prod-redis 2>/dev/null || echo false)" != "true" ]]; then
  fail "Container de produção softforge-prod-redis não está rodando"
else
  if has_network softforge-prod-redis softforge-prod_default && ! has_network softforge-prod-redis softforge-data; then
    pass "softforge-prod-redis ativo exclusivamente em 'softforge-prod_default' (fora de 'softforge-data')"
  else
    fail "softforge-prod-redis ainda conectado à 'softforge-data' ou ausente de 'softforge-prod_default'"
  fi
fi

# 2b. Guardrails de recurso e privilégios na role softforge_dev (executa mesmo com dev parado)
if docker exec softforge-prod-postgres psql -U softforge -d softforge_db -AtF '|' -c "
SELECT
  COALESCE(rolconnlimit::text, ''),
  COALESCE(array_to_string(rolconfig, ','), ''),
  has_database_privilege('softforge_dev', 'softforge_db', 'CONNECT')
FROM pg_roles
WHERE rolname = 'softforge_dev';
" 2>/dev/null | python3 -c '
import sys

line = sys.stdin.read().strip()
if not line:
    print("Role softforge_dev não encontrada em pg_roles", file=sys.stderr)
    sys.exit(1)

parts = line.split("|")
if len(parts) != 3:
    print(f"Saída inesperada pg_roles: {line!r}", file=sys.stderr)
    sys.exit(1)

conn_limit, raw_cfg, can_connect_prod = parts
if conn_limit != "10":
    print(f"rolconnlimit inesperado para softforge_dev: {conn_limit!r} (esperado 10)", file=sys.stderr)
    sys.exit(1)

if can_connect_prod != "f":
    print(f"softforge_dev NÃO deveria ter CONNECT em softforge_db (atual: {can_connect_prod!r})", file=sys.stderr)
    sys.exit(1)

cfg_tokens = {tok.strip() for tok in raw_cfg.split(",") if tok.strip()}
required_cfg = {
    "statement_timeout=30s",
    "idle_in_transaction_session_timeout=60s",
    "lock_timeout=10s",
    "work_mem=4MB",
    "temp_file_limit=256MB",
}
missing_cfg = sorted(required_cfg - cfg_tokens)
if missing_cfg:
    print(f"Guardrails ausentes em rolconfig de softforge_dev: {missing_cfg} (atual: {sorted(cfg_tokens)})", file=sys.stderr)
    sys.exit(1)
'; then
  pass "Role 'softforge_dev' endurecida (CONNECTION LIMIT 10, timeouts/limites OK, CONNECT negado em softforge_db)"
else
  fail "Falha nos guardrails da role 'softforge_dev' em softforge-prod-postgres"
fi

# 3. Containers legados ausentes + validação do runtime dev (4 containers quando ativo, ou modo tolerante quando 0)
for obsolete in softforge-dev-postgres softforge-dev-web; do
  if docker ps -a --filter "name=^/${obsolete}$" --format '{{.Names}}' | grep -qx "${obsolete}"; then
    fail "Container legado '${obsolete}' ainda existe no daemon Docker (remova sem apagar volumes)"
  else
    pass "Container legado '${obsolete}' ausente"
  fi
done

running_dev_list="$(docker ps --filter 'name=^/softforge-dev-' --format '{{.Names}}' | sort)"
running_dev_count="$(printf '%s\n' "${running_dev_list}" | sed '/^$/d' | wc -l | tr -d ' ')"
DEV_RUNTIME_OK=0

if [[ "${running_dev_count}" == "0" ]]; then
  if (( REQUIRE_DEV == 1 )); then
    fail "Nenhum container softforge-dev-* em execução com --require-dev (execute 'bash deploy/agy1/dev-env.sh up' antes)"
  else
    warn "Stack softforge-dev parada (0 containers ativos); pulando checagens de runtime dev (3 e 4a). Use --require-dev para exigir runtime dev."
  fi
elif [[ "${running_dev_count}" == "4" ]]; then
  pass "Stack softforge-dev operando exatamente com 4 containers (api, worker, whatsapp-gateway, redis)"
  for dev_c in softforge-dev-api softforge-dev-worker softforge-dev-whatsapp-gateway; do
    if [[ "$(docker inspect -f '{{.State.Running}}' "${dev_c}" 2>/dev/null || echo false)" != "true" ]]; then
      fail "Container ${dev_c} não está rodando"
      continue
    fi
    if has_network "${dev_c}" softforge-data && has_network "${dev_c}" softforge-dev_default; then
      pass "${dev_c} conectado às redes 'softforge-dev_default' e 'softforge-data'"
    else
      fail "${dev_c} não possui as redes esperadas (softforge-dev_default + softforge-data)"
    fi
  done

  if [[ "$(docker inspect -f '{{.State.Running}}' softforge-dev-redis 2>/dev/null || echo false)" != "true" ]]; then
    fail "Container dedicado softforge-dev-redis não está rodando"
  elif has_network softforge-dev-redis softforge-dev_default && ! has_network softforge-dev-redis softforge-data; then
    pass "softforge-dev-redis dedicado isolado em 'softforge-dev_default' (fora de 'softforge-data')"
    DEV_RUNTIME_OK=1
  else
    fail "softforge-dev-redis com redes inesperadas (deve estar apenas em 'softforge-dev_default')"
  fi
else
  fail "Quantidade inesperada de containers softforge-dev-* ativos: ${running_dev_count} (esperado 4 quando ativo, ou 0 quando parado sem --require-dev)"
fi

# 4a. Provas em runtime dentro de softforge-dev-api (somente quando os 4 containers dev estiverem ativos)
if (( DEV_RUNTIME_OK == 1 )); then
  if docker exec -i softforge-dev-api python - << 'PY'
import asyncio
from urllib.parse import urlparse
import asyncpg
import redis
from src.config import settings


async def verify() -> None:
    db_dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
    conn = await asyncpg.connect(db_dsn)
    try:
        row = await conn.fetchrow("SELECT current_database() AS db, current_user AS usr;")
        assert row["db"] == "softforge_dev", f"Esperado database softforge_dev, obtido {row['db']!r}"
        assert row["usr"] == "softforge_dev", f"Esperado user softforge_dev, obtido {row['usr']!r}"

        has_vec = await conn.fetchval("SELECT 1 FROM pg_extension WHERE extname = 'vector';")
        assert has_vec == 1, "Extensão vector ausente em softforge_dev"

        wm_owner = await conn.fetchval(
            "SELECT r.rolname FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner WHERE n.nspname = 'whatsmeow';"
        )
        assert wm_owner == "softforge_dev", f"Dono inesperado do schema whatsmeow: {wm_owner!r}"
    finally:
        await conn.close()

    parsed = urlparse(db_dsn)
    prod_dsn = db_dsn.rsplit("/", 1)[0] + "/softforge_db"
    if parsed.query:
        prod_dsn += f"?{parsed.query}"

    denied = False
    try:
        conn_forbidden = await asyncpg.connect(prod_dsn)
        await conn_forbidden.close()
    except asyncpg.InsufficientPrivilegeError:
        denied = True
    assert denied, "FALHA DE ISOLAMENTO: role softforge_dev conseguiu conectar em softforge_db!"

    redis_parsed = urlparse(settings.REDIS_URL)
    assert redis_parsed.hostname == "redis", f"Esperado Redis dedicado 'redis' em staging, obtido {redis_parsed.hostname!r}"
    assert redis_parsed.path in ("", "/0"), f"Esperado Redis DB /0 dedicado em staging, obtido {redis_parsed.path!r}"
    r_dev = redis.from_url(settings.REDIS_URL)
    probe_key = "n2b_b5q:isolation_probe"
    r_dev.set(probe_key, "dev_only", ex=30)
    assert r_dev.get(probe_key) == b"dev_only", "Falha ao ler chave sentinela no Redis dedicado de staging"

    from pathlib import Path
    assert settings.REPO_ROOT == "/var/repo/dev-softforge.redepronta.com", (
        f"REPO_ROOT inesperado em staging: {settings.REPO_ROOT!r}"
    )
    assert not Path("/var/repo/softforge.redepronta.com").exists(), (
        "FALHA DE ESCOPO: staging não deve enxergar /var/repo/softforge.redepronta.com!"
    )


asyncio.run(verify())
PY
  then
    pass "softforge-dev-api conectado a softforge_dev (vector + whatsmeow), Redis dedicado e REPO_ROOT escopado (/var/repo/dev-softforge.redepronta.com)"
  else
    fail "Falha na validação PostgreSQL/Redis dentro de softforge-dev-api"
  fi

  dev_redis_exists="$(docker exec softforge-dev-redis redis-cli -n 0 EXISTS n2b_b5q:isolation_probe 2>/dev/null || echo 0)"
  prod_redis0_exists="$(docker exec softforge-prod-redis redis-cli -n 0 EXISTS n2b_b5q:isolation_probe 2>/dev/null || echo 1)"
  prod_redis1_exists="$(docker exec softforge-prod-redis redis-cli -n 1 EXISTS n2b_b5q:isolation_probe 2>/dev/null || echo 1)"
  docker exec softforge-dev-redis redis-cli -n 0 DEL n2b_b5q:isolation_probe >/dev/null 2>&1 || true

  if [[ "${dev_redis_exists}" == "1" && "${prod_redis0_exists}" == "0" && "${prod_redis1_exists}" == "0" ]]; then
    pass "Isolamento físico Redis comprovado (chave sentinela apenas em softforge-dev-redis, ausente de softforge-prod-redis)"
  else
    fail "Falha no isolamento físico Redis (dev=${dev_redis_exists}, prod_db0=${prod_redis0_exists}, prod_db1=${prod_redis1_exists})"
  fi
fi

# 4b. Validação permanente em softforge-prod-api
if docker exec -i softforge-prod-api python - << 'PY'
import asyncio
from urllib.parse import urlparse
import asyncpg
from src.config import settings


async def verify_prod() -> None:
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
    conn = await asyncpg.connect(dsn)
    try:
        db_name = await conn.fetchval("SELECT current_database();")
        assert db_name == "softforge_db", f"Esperado softforge_db em prod, obtido {db_name!r}"
    finally:
        await conn.close()
    r_parsed = urlparse(settings.REDIS_URL)
    assert r_parsed.hostname == "redis", f"Esperado Redis 'redis' em prod, obtido {r_parsed.hostname!r}"
    assert r_parsed.path in ("", "/0"), f"Esperado Redis DB /0 em prod, obtido {r_parsed.path!r}"


asyncio.run(verify_prod())
PY
then
  pass "softforge-prod-api conectado exclusivamente ao banco 'softforge_db' e 'softforge-prod-redis' (DB 0)"
else
  fail "Falha ao validar banco/Redis em softforge-prod-api"
fi

# 5. Cobertura de backup (pg_dumpall contempla prod, dev e role softforge_dev)
if docker exec softforge-prod-postgres pg_dumpall --schema-only -U softforge 2>/dev/null | python3 -c '
import sys
s = sys.stdin.read()
required = (
    "CREATE DATABASE softforge_db",
    "CREATE DATABASE softforge_dev",
    "CREATE ROLE softforge_dev",
)
sys.exit(0 if all(tok in s for tok in required) else 1)
'; then
  pass "pg_dumpall contempla 'softforge_db', 'softforge_dev' e role 'softforge_dev'"
else
  fail "pg_dumpall não listou ambos os bancos e a role softforge_dev"
fi

# 6. Preservação dos volumes de dados dev
for vol in softforge-dev_pgdata softforge-dev_redisdata; do
  if docker volume inspect "${vol}" >/dev/null 2>&1; then
    pass "Volume preservado: ${vol}"
  else
    fail "Volume ausente: ${vol}"
  fi
done

if (( FAILURES > 0 )); then
  echo "=== FALHA: ${FAILURES} verificação(ões) reprovada(s) ===" >&2
  exit 1
fi

echo "=== SUCESSO: camada de dados isolada e validada ==="
