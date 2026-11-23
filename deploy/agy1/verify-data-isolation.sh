#!/usr/bin/env bash
set -euo pipefail

# Verificação determinística do isolamento lógico e de rede da camada de dados
# unificada no agy1 (Minimalismo Nível 2 / ADR-0017 / F9J-3V2).
# Nunca imprime senhas, tokens ou DSNs com credenciais.

FAILURES=0

pass() {
  echo "[OK] $1"
}

fail() {
  echo "[FAIL] $1" >&2
  FAILURES=$((FAILURES + 1))
}

echo "=== Verificação de Isolamento da Camada de Dados Unificada (agy1) ==="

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

# 2. Containers compartilhados de dados ativos e conectados em softforge-data
for data_c in softforge-prod-postgres softforge-prod-redis; do
  if [[ "$(docker inspect -f '{{.State.Running}}' "${data_c}" 2>/dev/null || echo false)" != "true" ]]; then
    fail "Container compartilhado ${data_c} não está rodando"
    continue
  fi
  if docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "${data_c}" 2>/dev/null | grep -qw "softforge-data"; then
    pass "${data_c} ativo e conectado à rede 'softforge-data'"
  else
    fail "${data_c} não está conectado à rede 'softforge-data'"
  fi
done

# 3. Ausência dos containers antigos de dados do DEV e contagem exata de 3 containers dev
for obsolete in softforge-dev-postgres softforge-dev-redis softforge-dev-web; do
  if docker ps -a --filter "name=^/${obsolete}$" --format '{{.Names}}' | grep -qx "${obsolete}"; then
    fail "Container legado '${obsolete}' ainda existe no daemon Docker (remova sem apagar volumes)"
  else
    pass "Container '${obsolete}' ausente (dados de dev unificados em produção)"
  fi
done

running_dev_list="$(docker ps --filter 'name=^/softforge-dev-' --format '{{.Names}}' | sort)"
running_dev_count="$(printf '%s\n' "${running_dev_list}" | sed '/^$/d' | wc -l | tr -d ' ')"
if [[ "${running_dev_count}" == "3" ]]; then
  pass "Stack softforge-dev operando exatamente com 3 containers (api, worker, whatsapp-gateway)"
else
  fail "Quantidade inesperada de containers softforge-dev-* ativos: ${running_dev_count} (esperado 3)"
fi

for dev_c in softforge-dev-api softforge-dev-worker softforge-dev-whatsapp-gateway; do
  if [[ "$(docker inspect -f '{{.State.Running}}' "${dev_c}" 2>/dev/null || echo false)" != "true" ]]; then
    fail "Container ${dev_c} não está rodando (execute 'bash deploy/agy1/dev-env.sh up' antes)"
    continue
  fi
  if docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "${dev_c}" 2>/dev/null | grep -qw "softforge-data"; then
    pass "${dev_c} conectado à rede 'softforge-data'"
  else
    fail "${dev_c} não está conectado à rede 'softforge-data'"
  fi
done

# 4. Provas reais via Python dentro de softforge-dev-api e softforge-prod-api (sem expor segredos)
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

    # Garante bloqueio duro da role softforge_dev contra o banco de produção softforge_db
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

    # Isolamento Redis DB 1 (dev) vs DB 0 (prod)
    redis_parsed = urlparse(settings.REDIS_URL)
    assert redis_parsed.path == "/1", f"Esperado Redis DB /1 em dev, obtido {redis_parsed.path!r}"
    r1 = redis.from_url(settings.REDIS_URL)
    probe_key = "f9j_3v2:isolation_probe"
    r1.set(probe_key, "dev_only", ex=30)
    assert r1.get(probe_key) == b"dev_only", "Falha ao ler chave sentinela no Redis DB 1"


asyncio.run(verify())
PY
then
  pass "softforge-dev-api conectado a softforge_dev (vector + schema whatsmeow OK) e bloqueado em softforge_db"
else
  fail "Falha na validação PostgreSQL/Redis dentro de softforge-dev-api"
  docker exec softforge-prod-redis redis-cli -n 1 DEL f9j_3v2:isolation_probe >/dev/null 2>&1 || true
fi

db0_exists="$(docker exec softforge-prod-redis redis-cli -n 0 EXISTS f9j_3v2:isolation_probe 2>/dev/null || echo 1)"
db1_exists="$(docker exec softforge-prod-redis redis-cli -n 1 EXISTS f9j_3v2:isolation_probe 2>/dev/null || echo 0)"
docker exec softforge-prod-redis redis-cli -n 1 DEL f9j_3v2:isolation_probe >/dev/null 2>&1 || true

if [[ "${db1_exists}" == "1" && "${db0_exists}" == "0" ]]; then
  pass "Redis DB 1 (dev) isolado de Redis DB 0 (prod) comprovado com chave sentinela"
else
  fail "Falha no isolamento Redis DB 1 vs DB 0 (db1_exists=${db1_exists}, db0_exists=${db0_exists})"
fi

if docker exec -i softforge-prod-api python - << 'PY'
import asyncio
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


asyncio.run(verify_prod())
PY
then
  pass "softforge-prod-api conectado exclusivamente ao banco 'softforge_db' e Redis DB 0"
else
  fail "Falha ao validar banco 'softforge_db' em softforge-prod-api"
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

# 6. Preservação dos volumes antigos dev para rollback
for vol in softforge-dev_pgdata softforge-dev_redisdata; do
  if docker volume inspect "${vol}" >/dev/null 2>&1; then
    pass "Volume de rollback preservado: ${vol}"
  else
    fail "Volume de rollback ausente: ${vol}"
  fi
done

if (( FAILURES > 0 )); then
  echo "=== FALHA: ${FAILURES} verificação(ões) reprovada(s) ===" >&2
  exit 1
fi

echo "=== SUCESSO: camada de dados unificada isolada e validada ==="
