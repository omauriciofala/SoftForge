#!/usr/bin/env bash
# ==============================================================================
# sf-atualiza-prod.sh — Promoção Oficial Dev -> Produção do SoftForge (agy1)
# Comando canônico do projeto: /sf-atualiza-prod
#
# Uso:
#   scripts/sf-atualiza-prod.sh [--dry-run] [--allow-data-recreate] [--skip-tag] [dominio]
# Exemplo:
#   scripts/sf-atualiza-prod.sh softforge.redepronta.com
#
# Escopo: EXCLUSIVO do SoftForge (self-contained). Sem dependência da lógica
# multi-domínio do CoreDebian. Utilitários compartilhados (backup canônico e
# sincronização do Obsidian) são chamados por caminho absoluto e podem ser
# sobrescritos por variáveis de ambiente (ver DB_BACKUP_SCRIPT e SYNC_OBSIDIAN_SCRIPT).
# ==============================================================================
set -euo pipefail

DRY_RUN=0
SKIP_TAG=0
ALLOW_DATA_RECREATE=0
DOMAIN="softforge.redepronta.com"
SOFTFORGE_DOMAIN="softforge.redepronta.com"

# Utilitários compartilhados (CoreDebian). Chamados por caminho absoluto; não modificados.
DB_BACKUP_SCRIPT="${DB_BACKUP_SCRIPT:-/home/mol/Dev/CoreDebian/.agents/skills/data-backup-ops/scripts/db-backup.sh}"
SYNC_OBSIDIAN_SCRIPT="${SYNC_OBSIDIAN_SCRIPT:-/home/mol/Dev/CoreDebian/scripts/host/sync-obsidian.sh}"
APPLY_CONTAINER_LIMITS="${APPLY_CONTAINER_LIMITS:-/home/mol/Dev/CoreDebian/scripts/host/apply-container-limits.sh}"
OBSIDIAN_PROJECTS_DIR="${OBSIDIAN_PROJECTS_DIR:-/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos}"
SOFTFORGE_HEALTH_WAIT_SLEEP="${SOFTFORGE_HEALTH_WAIT_SLEEP:-2}"

softforge_check_data_drift() {
  local prod_dir="$1"
  local allow_recreate="${2:-0}"
  local compose_base="${3:-${prod_dir}/docker-compose.yml}"
  local dry_out=""
  local drift_lines=""

  dry_out="$(cd "${prod_dir}" && docker compose -p softforge-prod --project-directory "${prod_dir}" --env-file "${prod_dir}/.env.prod" -f "${compose_base}" -f "${prod_dir}/docker-compose.agy1.yml" up -d --dry-run postgres redis 2>&1 || true)"
  drift_lines="$(printf '%s\n' "${dry_out}" | grep -iE 'softforge-prod-(postgres|redis).*(recreate)' || true)"

  if [[ -n "${drift_lines}" ]]; then
    if [[ "${allow_recreate}" -eq 1 ]]; then
      echo "[MANUTENÇÃO] Janela --allow-data-recreate ativa: serviços de dados com drift serão recriados após db-backup.sh."
      printf '%s\n' "${drift_lines}" | sed 's/^/      /'
    else
      echo "[AVISO] Drift de composição detectado nos serviços de dados (postgres/redis):"
      printf '%s\n' "${drift_lines}" | sed 's/^/      /'
      echo "[AVISO] softforge-prod-postgres e softforge-prod-redis NÃO serão recriados (--no-recreate ativo); redes faltantes serão anexadas a quente via docker network connect. Alterações estruturais aguardam janela de manutenção (--allow-data-recreate)."
    fi
  else
    echo "      Data guard OK: postgres e redis sem drift pendente de recriação."
  fi
}

softforge_sync_data_networks() {
  local prod_dir="$1"
  local rows=""
  rows="$(cd "${prod_dir}" && docker compose -p softforge-prod --project-directory "${prod_dir}" --env-file "${prod_dir}/.env.prod" -f "${prod_dir}/docker-compose.yml" -f "${prod_dir}/docker-compose.agy1.yml" config --format json | python3 -c '
import json, sys
cfg = json.load(sys.stdin)
services = cfg.get("services") or {}
top_nets = cfg.get("networks") or {}
for svc_name in ("postgres", "redis"):
    svc = services.get(svc_name) or {}
    cname = svc.get("container_name") or f"softforge-prod-{svc_name}"
    declared = [
        (top_nets.get(net_key) or {}).get("name") or net_key
        for net_key in (svc.get("networks") or {}).keys()
    ]
    print(f"{cname}\t" + ",".join(declared))
')"

  local cname declared_csv current_nets action_lines
  while IFS=$'\t' read -r cname declared_csv; do
    [[ -z "${cname}" ]] && continue
    if docker inspect "${cname}" >/dev/null 2>&1; then
      current_nets="$(docker inspect "${cname}" --format '{{json .NetworkSettings.Networks}}' 2>/dev/null || echo '{}')"
      action_lines="$(python3 -c '
import json, sys
current = set((json.loads(sys.argv[1] or "{}")).keys())
declared = [n for n in sys.argv[2].split(",") if n]
for net in declared:
    if net not in current:
        print(f"connect\t{net}")
for guarded_external in ("softforge-data",):
    if guarded_external in current and guarded_external not in declared:
        print(f"disconnect\t{guarded_external}")
' "${current_nets}" "${declared_csv}")"
      while IFS=$'\t' read -r op net_name; do
        [[ -z "${op}" || -z "${net_name}" ]] && continue
        if [[ "${op}" == "connect" ]]; then
          echo "      Conectando ${cname} à rede '${net_name}' a quente (sem recriação)..."
          docker network connect "${net_name}" "${cname}" >/dev/null
        elif [[ "${op}" == "disconnect" ]]; then
          echo "      Desconectando ${cname} da rede '${net_name}' a quente (não declarada no compose; sem recriação)..."
          docker network disconnect "${net_name}" "${cname}" >/dev/null
        fi
      done <<< "${action_lines}"
    fi
  done <<< "${rows}"
}

softforge_wait_data_healthy() {
  local cname status attempt all_ok
  for attempt in {1..30}; do
    all_ok=1
    for cname in softforge-prod-postgres softforge-prod-redis; do
      status="$(docker inspect "${cname}" --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || echo "missing")"
      if [[ "${status}" != "healthy" && "${status}" != "running" ]]; then
        all_ok=0
        break
      fi
    done
    if [[ "${all_ok}" -eq 1 ]]; then
      echo "      Serviços de dados saudáveis (softforge-prod-postgres e softforge-prod-redis)."
      return 0
    fi
    sleep "${SOFTFORGE_HEALTH_WAIT_SLEEP}"
  done
  echo "[ERRO] Timeout aguardando softforge-prod-postgres e softforge-prod-redis ficarem healthy após deploy!" >&2
  return 1
}

softforge_deploy_stack() {
  local prod_dir="$1"
  local allow_recreate="${2:-0}"

  softforge_check_data_drift "${prod_dir}" "${allow_recreate}" "${prod_dir}/docker-compose.yml"

  if [[ "${allow_recreate}" -eq 1 ]]; then
    if [[ ! -f "${DB_BACKUP_SCRIPT}" ]]; then
      echo "[ERRO] Script canônico de backup não encontrado em ${DB_BACKUP_SCRIPT}" >&2
      return 1
    fi
    echo "[MANUTENÇÃO] Executando backup canônico obrigatório (${DB_BACKUP_SCRIPT}) antes de recriar postgres/redis..."
    if ! sudo bash "${DB_BACKUP_SCRIPT}"; then
      echo "[ERRO] Backup canônico falhou; recriação de postgres/redis abortada para preservar dados." >&2
      return 1
    fi
    (cd "${prod_dir}" && docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d postgres redis)
  else
    (cd "${prod_dir}" && docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d --no-recreate postgres redis)
  fi

  softforge_sync_data_networks "${prod_dir}"
  softforge_wait_data_healthy
  docker rm -f softforge-prod-web 2>/dev/null || true
  (cd "${prod_dir}" && docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml up -d --no-deps api worker whatsapp-gateway)
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run|-n)
      DRY_RUN=1
      shift
      ;;
    --skip-tag)
      SKIP_TAG=1
      shift
      ;;
    --allow-data-recreate)
      ALLOW_DATA_RECREATE=1
      shift
      ;;
    *)
      DOMAIN="${1#dev-}"
      DOMAIN="${DOMAIN#dev.}"
      shift
      ;;
  esac
done

if [[ "${DOMAIN}" != "${SOFTFORGE_DOMAIN}" ]]; then
  echo "[ERRO] Este script promove apenas ${SOFTFORGE_DOMAIN} (recebido: ${DOMAIN})." >&2
  echo "       Para outros domínios, use o /atualizar-produção do CoreDebian." >&2
  exit 1
fi

DEV_DIR="/var/www/dev-${DOMAIN}"
PROD_DIR="/var/www/${DOMAIN}"

echo "=================================================================="
echo " Promoção Oficial Dev -> Produção (/sf-atualiza-prod)"
echo " Domínio Alvo : ${DOMAIN}"
echo " Origem (Dev) : ${DEV_DIR}"
echo " Destino(Prod): ${PROD_DIR}"
[[ "$DRY_RUN" -eq 1 ]] && echo " Modo         : DRY-RUN (simulação sem alterar produção)"
[[ "$ALLOW_DATA_RECREATE" -eq 1 ]] && echo " Manutenção   : --allow-data-recreate ATIVA (backup + recriação de dados)"
echo "=================================================================="

if [[ ! -d "${DEV_DIR}/.git" ]]; then
  echo "[ERRO] Repositório Dev não encontrado em ${DEV_DIR}" >&2
  exit 1
fi

if [[ ! -d "${PROD_DIR}/.git" ]]; then
  echo "[ERRO] Repositório Produção não encontrado em ${PROD_DIR}" >&2
  exit 1
fi

NEW_VERSION=""
EXISTING_HEAD_TAG=""

compute_target_version() {
  git -C "${PROD_DIR}" fetch origin --tags --quiet 2>/dev/null || true
  EXISTING_HEAD_TAG="$(git -C "${PROD_DIR}" tag --points-at HEAD 'v*' | sort -V | tail -n1)"
  LAST_TAG="$(git -C "${PROD_DIR}" tag -l 'v*' --sort=-v:refname | head -n1)"
  [[ -z "${LAST_TAG}" ]] && LAST_TAG="v1.0.0"

  if [[ -n "${RELEASE_VERSION:-}" ]]; then
    NEW_VERSION="${RELEASE_VERSION}"
    [[ "${NEW_VERSION}" != v* ]] && NEW_VERSION="v${NEW_VERSION}"
  elif [[ -n "${EXISTING_HEAD_TAG}" ]]; then
    NEW_VERSION="${EXISTING_HEAD_TAG}"
  else
    VER_CLEAN="${LAST_TAG#v}"
    IFS='.' read -r V_MAJ V_MIN V_PAT <<< "${VER_CLEAN}"
    V_MAJ="${V_MAJ:-1}"; V_MIN="${V_MIN:-0}"; V_PAT="${V_PAT:-0}"
    V_PAT=$((V_PAT + 1))
    NEW_VERSION="v${V_MAJ}.${V_MIN}.${V_PAT}"
  fi
}

PROD_BEFORE="$(git -C "${PROD_DIR}" rev-parse --short HEAD)"
DEV_HEAD="$(git -C "${DEV_DIR}" rev-parse --short HEAD)"
DEV_MSG="$(git -C "${DEV_DIR}" log -1 --pretty=%s)"

# 1. Verificar Git Clean no Dev e na Produção
DEV_STATUS="$(git -C "${DEV_DIR}" status --porcelain)"
if [[ -n "${DEV_STATUS}" ]]; then
  echo "[ERRO] O ambiente Dev (${DEV_DIR}) possui alterações não commitadas:" >&2
  echo "${DEV_STATUS}" >&2
  echo "Regra Git Clean: commite todas as alterações no Dev antes de promover para produção." >&2
  exit 1
fi

git -C "${PROD_DIR}" checkout -- AGENTS.md 2>/dev/null || true
PROD_STATUS="$(git -C "${PROD_DIR}" status --porcelain)"
if [[ -n "${PROD_STATUS}" ]]; then
  echo "[ERRO] O ambiente Produção (${PROD_DIR}) possui alterações sujas não commitadas:" >&2
  echo "${PROD_STATUS}" >&2
  exit 1
fi

DEV_HEAD="$(git -C "${DEV_DIR}" rev-parse --short HEAD)"
DEV_MSG="$(git -C "${DEV_DIR}" log -1 --pretty=%s)"
PROD_BEFORE="$(git -C "${PROD_DIR}" rev-parse --short HEAD)"

echo "[1/4] Dev limpo em ${DEV_HEAD} ('${DEV_MSG}') | Prod atual em ${PROD_BEFORE}"

# 2. Exibir diff resumido entre Produção e Dev
echo "[2/4] Arquivos que serão sincronizados de ${DEV_DIR} para ${PROD_DIR}:"
rsync -avcn --delete \
  --exclude='.git/' \
  --exclude='.env*' \
  --exclude='*.bak*' \
  --exclude='AGENTS.md' \
  --exclude='__pycache__/' \
  --exclude='.venv/' \
  --exclude='data/' \
  --exclude='uploads/' \
  --exclude='docker-compose.agy1.yml' \
  --exclude='.mypy_cache/' \
  --exclude='.ruff_cache/' \
  --exclude='.pytest_cache/' \
  --exclude='.vite/' \
  --exclude='.locks/' \
  --exclude='node_modules/.vite/' \
  --exclude='staging/docs-release/' \
  --exclude='packages/sf-accel/target/' \
  --exclude='tools/sf-cli/target/debug/' \
  "${DEV_DIR}/" "${PROD_DIR}/"

if [[ "$DRY_RUN" -eq 1 ]]; then
  if [[ -f "${PROD_DIR}/docker-compose.agy1.yml" ]] && [[ -f "${PROD_DIR}/.env.prod" ]]; then
    softforge_check_data_drift "${PROD_DIR}" "${ALLOW_DATA_RECREATE}" "${DEV_DIR}/docker-compose.yml"
  fi
  echo "[DRY-RUN] Simulação concluída com sucesso. Nenhuma alteração aplicada em ${PROD_DIR}."
  exit 0
fi

# 3. Sincronizar código e commitar na Produção
echo "[3/4] Sincronizando arquivos para ${PROD_DIR}..."
rsync -avc --delete \
  --exclude='.git/' \
  --exclude='.env*' \
  --exclude='*.bak*' \
  --exclude='AGENTS.md' \
  --exclude='__pycache__/' \
  --exclude='.venv/' \
  --exclude='data/' \
  --exclude='uploads/' \
  --exclude='docker-compose.agy1.yml' \
  --exclude='.mypy_cache/' \
  --exclude='.ruff_cache/' \
  --exclude='.pytest_cache/' \
  --exclude='.vite/' \
  --exclude='.locks/' \
  --exclude='node_modules/.vite/' \
  --exclude='staging/docs-release/' \
  --exclude='packages/sf-accel/target/' \
  --exclude='tools/sf-cli/target/debug/' \
  "${DEV_DIR}/" "${PROD_DIR}/"

if [[ -n "$(git -C "${PROD_DIR}" status --porcelain)" ]]; then
  git -C "${PROD_DIR}" add -A
  git -C "${PROD_DIR}" commit -m "release(prod): promover dev (${DEV_HEAD}) — ${DEV_MSG}"
  PROD_AFTER="$(git -C "${PROD_DIR}" rev-parse --short HEAD)"
  echo "      Commit criado em Produção: ${PROD_AFTER}"
  if git -C "${PROD_DIR}" remote get-url origin >/dev/null 2>&1; then
    PROD_BRANCH="$(git -C "${PROD_DIR}" rev-parse --abbrev-ref HEAD)"
    git -C "${PROD_DIR}" push origin "${PROD_BRANCH}"
    echo "      Push enviado para origin/${PROD_BRANCH}"
  fi
else
  PROD_AFTER="${PROD_BEFORE}"
  echo "      Código em Produção já estava idêntico ao Dev (${PROD_AFTER})."
fi

# 4. Atualizar stack SoftForge e validar healthcheck
echo "[4/4] Atualizando serviço e verificando saúde..."
compute_target_version
APP_VERSION_CLEAN="${NEW_VERSION#v}"
PROD_ENV_FILE="${PROD_DIR}/.env.prod"
if [[ -f "${PROD_ENV_FILE}" ]]; then
  python3 - "${PROD_ENV_FILE}" "${APP_VERSION_CLEAN}" << 'PY'
import re
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
app_ver = sys.argv[2]
txt = env_path.read_text(encoding="utf-8")
if re.search(r"^APP_VERSION=", txt, flags=re.M):
    txt = re.sub(r"^APP_VERSION=.*$", f"APP_VERSION={app_ver}", txt, flags=re.M)
else:
    if txt and not txt.endswith("\n"):
        txt += "\n"
    txt += f"APP_VERSION={app_ver}\n"
env_path.write_text(txt, encoding="utf-8")
PY
  chmod 600 "${PROD_ENV_FILE}"
fi
echo "      Versão alvo da release injetada em .env.prod: APP_VERSION=${APP_VERSION_CLEAN} (${NEW_VERSION})"
sudo mkdir -p /var/repo/softforge.redepronta.com/{uploads,whatsapp,whatsapp-media,backups}
sudo chown -R 10001:mol /var/repo/softforge.redepronta.com/uploads
sudo chmod -R g+rwX /var/repo/softforge.redepronta.com/uploads
if docker ps --format '{{.Names}}' | grep -q '^softforge-prod-api$'; then
  if ! docker inspect softforge-prod-api --format '{{json .Mounts}}' | grep -q '"/app/uploads"'; then
    echo "      Resgatando arquivos efêmeros de softforge-prod-api:/app/uploads para /var/repo/softforge.redepronta.com/uploads..."
    docker cp softforge-prod-api:/app/uploads/. /var/repo/softforge.redepronta.com/uploads/ 2>/dev/null || true
    sudo chown -R 10001:mol /var/repo/softforge.redepronta.com/uploads
  fi
fi
PROD_AGY_COMPOSE="${PROD_DIR}/docker-compose.agy1.yml"
if [[ -f "${PROD_AGY_COMPOSE}" ]]; then
  python3 - "${PROD_AGY_COMPOSE}" << 'PY'
import re
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text(encoding="utf-8")
s = s.replace("volumes: !reset", "volumes: !override")
if "/var/repo:/var/repo" not in s:
    s = s.replace(
        "      - /var/repo/softforge.redepronta.com/uploads:/app/uploads\n",
        "      - /var/repo/softforge.redepronta.com/uploads:/app/uploads\n      - /var/repo:/var/repo\n",
    )

if "  api:\n" in s and "  worker:\n" in s:
    before_api, rest_api = s.split("  api:\n", 1)
    api_sec, from_worker = rest_api.split("  worker:\n", 1)
    api_sec = re.sub(
        r"    build:\n      context: \./apps/api\n      target: prod\n",
        "    build:\n      context: .\n      dockerfile: apps/api/Dockerfile\n      target: prod-spa\n",
        api_sec,
    )
    api_sec = api_sec.replace(
        "    ports: !reset []\n",
        "    ports: !override\n      - \"127.0.0.1:3010:8000\"\n",
    )
    if "SERVE_SPA:" not in api_sec:
        api_sec = api_sec.replace(
            "    env_file: .env.prod\n",
            "    env_file: .env.prod\n    environment:\n      SERVE_SPA: \"true\"\n      WEB_DIST_DIR: \"/app/web_dist\"\n",
        )
    if "networks:" not in api_sec:
        api_sec = api_sec.rstrip("\n") + "\n    networks:\n      - default\n      - traefik\n\n"
    s = before_api + "  api:\n" + api_sec + "  worker:\n" + from_worker

if "container_name: softforge-prod-worker" in s and "  worker:\n" in s and "  web:\n" in s:
    before_worker, rest_worker = s.split("  worker:\n", 1)
    worker_sec, from_web = rest_worker.split("  web:\n", 1)
    worker_sec = re.sub(
        r"    build:\n      context: \./apps/api\n      target: prod\n",
        "    build:\n      context: .\n      dockerfile: apps/api/Dockerfile\n      target: prod\n",
        worker_sec,
    )
    if "/var/repo/softforge.redepronta.com/uploads:/app/uploads" not in worker_sec:
        worker_sec = worker_sec.replace(
            "    env_file: .env.prod\n",
            "    env_file: .env.prod\n    volumes: !override\n      - ./themes:/app/themes:ro\n      - /var/repo/softforge.redepronta.com/uploads:/app/uploads\n      - /var/repo:/var/repo\n",
        )
    s = before_worker + "  worker:\n" + worker_sec + "  web:\n" + from_web

if "  web:\n" in s:
    before_web, from_web = s.split("  web:\n", 1)
    if "\nvolumes:\n" in from_web:
        web_section, after_web = from_web.split("\nvolumes:\n", 1)
        sep = "\nvolumes:\n"
    elif "\nnetworks:\n" in from_web:
        web_section, after_web = from_web.split("\nnetworks:\n", 1)
        sep = "\nnetworks:\n"
    else:
        web_section, after_web, sep = from_web, "", ""
    if "profiles:" not in web_section:
        web_section = "    profiles: [\"web\"]\n" + web_section
    if "networks:" not in web_section:
        web_section = web_section.rstrip("\n") + "\n    networks:\n      - default\n      - traefik\n"
    s = before_web + "  web:\n" + web_section + sep + after_web

if "services:\n" in s and "  postgres:\n" in s and "  redis:\n" in s:
    marker_pg = "  postgres:\n"
    pos_pg = s.find(marker_pg)
    if pos_pg != -1:
        m_next = re.search(
            r"\n(?:  [A-Za-z0-9_-]+:|[A-Za-z0-9_-]+:)\n",
            s[pos_pg + len(marker_pg):],
        )
        end_pg = pos_pg + len(marker_pg) + m_next.start() if m_next else len(s)
        blk_pg = s[pos_pg:end_pg]
        if "softforge-data" not in blk_pg:
            if "\n    networks:" not in blk_pg:
                blk_pg = blk_pg.rstrip("\n") + "\n    networks:\n      - default\n      - softforge-data\n"
            else:
                blk_pg = blk_pg.rstrip("\n") + "\n      - softforge-data\n"
            s = s[:pos_pg] + blk_pg + s[end_pg:]

    marker_rd = "  redis:\n"
    pos_rd = s.find(marker_rd)
    if pos_rd != -1:
        m_next = re.search(
            r"\n(?:  [A-Za-z0-9_-]+:|[A-Za-z0-9_-]+:)\n",
            s[pos_rd + len(marker_rd):],
        )
        end_rd = pos_rd + len(marker_rd) + m_next.start() if m_next else len(s)
        blk_rd = s[pos_rd:end_rd]
        if "softforge-data" in blk_rd:
            blk_rd = re.sub(r"\n\s*-\s*softforge-data\b", "", blk_rd)
            s = s[:pos_rd] + blk_rd + s[end_rd:]

if "\nnetworks:\n" not in s:
    s = s.rstrip("\n") + "\n\nnetworks:\n  traefik:\n    external: true\n  softforge-data:\n    external: true\n"
else:
    if "  softforge-data:\n" not in s:
        s = s.rstrip("\n") + "\n  softforge-data:\n    external: true\n"
p.write_text(s, encoding="utf-8")
PY
fi
docker network inspect softforge-data >/dev/null 2>&1 || docker network create --driver bridge --internal softforge-data >/dev/null
(cd "${PROD_DIR}" && docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml config -q)
(cd "${PROD_DIR}" && docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml build api worker)
softforge_deploy_stack "${PROD_DIR}" "${ALLOW_DATA_RECREATE}"
if ! docker inspect softforge-prod-api --format '{{json .Mounts}}' | grep -q '"/app/uploads"'; then
  echo "[ERRO] Mount persistente /app/uploads ausente em softforge-prod-api após deploy!" >&2
  exit 1
fi
docker exec softforge-prod-api alembic upgrade heads
LOCAL_CODE="000"
for _ in {1..30}; do
  LOCAL_CODE="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:3010/health || true)"
  if [[ "${LOCAL_CODE}" == "200" ]]; then
    break
  fi
  sleep 2
done
if [[ "${LOCAL_CODE}" != "200" ]]; then
  echo "[ERRO] softforge-prod-api não respondeu em http://127.0.0.1:3010/health (HTTP ${LOCAL_CODE})" >&2
  exit 1
fi
for traefik_file in /srv/docker/core/traefik/dynamic/softforge-site.yml /srv/docker/core/traefik/dynamic/skills-site.yml; do
  if [[ -f "${traefik_file}" ]]; then
    python3 - "${traefik_file}" << 'PY'
import sys
from pathlib import Path

p = Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
if "softforge-prod-web" in txt:
    txt = txt.replace("service: softforge-prod-web", "service: softforge-prod-api")
    if p.name == "softforge-site.yml" and "softforge-prod-api:" not in txt:
        txt += (
            "\n    softforge-prod-api:\n"
            "      loadBalancer:\n"
            "        servers:\n"
            "          - url: \"http://softforge-prod-api:8000\"\n"
        )
    p.write_text(txt, encoding="utf-8")
PY
  fi
done
HTTP_CODE="000"
for _ in {1..30}; do
  HTTP_CODE="$(curl -sk -o /dev/null -w '%{http_code}' https://softforge.redepronta.com/health || true)"
  if [[ "${HTTP_CODE}" == "200" ]]; then
    break
  fi
  sleep 2
done
if [[ "${HTTP_CODE}" != "200" ]]; then
  echo "[ERRO] Healthcheck falhou em https://softforge.redepronta.com/health (HTTP ${HTTP_CODE})" >&2
  exit 1
fi
echo "      Healthcheck OK: https://softforge.redepronta.com/health -> HTTP ${HTTP_CODE}"
if [[ -x "${APPLY_CONTAINER_LIMITS}" ]]; then
  "${APPLY_CONTAINER_LIMITS}" >/dev/null 2>&1 || true
fi
if [[ -x "${PROD_DIR}/deploy/agy1/verify-spa.sh" ]]; then
  EXPECTED_VERSION="${APP_VERSION_CLEAN}" bash "${PROD_DIR}/deploy/agy1/verify-spa.sh" prod
fi

# 5. Versionamento SemVer de Patch (vX.Y.z) e Atualização de 5. Agêntico/Projetos/<dominio>/
if [[ "${SKIP_TAG}" -eq 1 ]]; then
  echo "[5/5] Etapa de tag pulada (--skip-tag ativo)."
  exit 0
fi

echo "[5/5] Incrementando último dígito SemVer (.x) e atualizando 5. Agêntico/Projetos/${DOMAIN}/Change-log.md..."
if [[ -z "${NEW_VERSION}" ]]; then
  compute_target_version
fi

if [[ -z "${EXISTING_HEAD_TAG}" ]]; then
  git -C "${PROD_DIR}" tag -f -a "${NEW_VERSION}" -m "${NEW_VERSION} — ${DEV_MSG}"
  if git -C "${PROD_DIR}" remote get-url origin >/dev/null 2>&1; then
    git -C "${PROD_DIR}" push origin "${NEW_VERSION}" --force >/dev/null 2>&1 || true
    git -C "${DEV_DIR}" fetch origin --tags --force >/dev/null 2>&1 || true
  fi
  echo "      Tag Git oficial publicada em Produção: ${NEW_VERSION} (${PROD_AFTER})"
else
  echo "      HEAD de Produção (${PROD_AFTER}) já possui a tag oficial ${NEW_VERSION}."
fi

if [[ -f "${PROD_DIR}/tools/scripts/dev_tasks.py" ]]; then
  echo "      Promovendo tarefas homologadas (4. Homologação -> 5. Concluída) para ${NEW_VERSION}..."
  python3 "${PROD_DIR}/tools/scripts/dev_tasks.py" promote-release \
    --domain "${DOMAIN}" \
    --version "${NEW_VERSION}" \
    --json >/dev/null || true
fi

PROJECT_OBS_DIR="${OBSIDIAN_PROJECTS_DIR}/${DOMAIN}"
if [[ -d "${PROJECT_OBS_DIR}" ]]; then
  python3 - "${PROJECT_OBS_DIR}" "${DOMAIN}" "${NEW_VERSION}" "${PROD_AFTER}" "${DEV_MSG}" << 'PY'
import re
import sys
from datetime import datetime
from pathlib import Path

proj_dir = Path(sys.argv[1])
domain = sys.argv[2]
version = sys.argv[3]
commit_hash = sys.argv[4]
commit_msg = sys.argv[5]
today = datetime.now().strftime("%Y-%m-%d")

changelog = proj_dir / "Change-log.md"
ficha = proj_dir / "Ficha-Tecnica.md"
index_file = proj_dir.parent / "INDEX.md"

for md_file in (changelog, ficha):
    if md_file.exists():
        txt = md_file.read_text(encoding="utf-8")
        txt = re.sub(r"^updated:\s*.*$", f"updated: {today}", txt, flags=re.M)
        txt = re.sub(r"^versao_atual:\s*.*$", f"versao_atual: {version}", txt, flags=re.M)
        md_file.write_text(txt, encoding="utf-8")

if changelog.exists():
    txt = changelog.read_text(encoding="utf-8")
    if f"## [{version}]" not in txt:
        pattern = re.compile(
            r"(## 🚧 \[Em Homologação — DEV\][^\n]*\n)(.*?)(\n---\n)",
            re.S,
        )
        m = pattern.search(txt)
        if m:
            dev_header, dev_body, sep = m.group(1), m.group(2).strip(), m.group(3)
            if not dev_body or dev_body.startswith("*Nenhuma alteração pendente"):
                release_body = f"### 🚀 Melhorias e Correções Promovidas\n- **Release de Produção (`{commit_hash}`):** {commit_msg}"
            else:
                release_body = dev_body
            new_dev_placeholder = f"*Nenhuma alteração pendente de promoção no momento (ambiente `dev` sincronizado com `{version}`).*"
            new_section = (
                f"{dev_header}{new_dev_placeholder}{sep}\n"
                f"## [{version}] — {today} (`{commit_hash}`)\n"
                f"{release_body}\n\n---\n"
            )
            txt = txt[:m.start()] + new_section + txt[m.end():]
            changelog.write_text(txt, encoding="utf-8")

if index_file.exists():
    idx_txt = index_file.read_text(encoding="utf-8")
    idx_txt = re.sub(r"^updated:\s*.*$", f"updated: {today}", idx_txt, flags=re.M)
    idx_txt = re.sub(
        rf"(\|\s*\*\*`{re.escape(domain)}`\*\*[^|]*\|[^|]*\|[^|]*\|\s*)`v[0-9.]+`(\s*\|)",
        rf"\g<1>`{version}`\2",
        idx_txt,
    )
    index_file.write_text(idx_txt, encoding="utf-8")
PY
  echo "      Change-log.md e Ficha-Tecnica.md atualizados em 5. Agêntico/Projetos/${DOMAIN}/ (${NEW_VERSION})"
  if [[ -x "${SYNC_OBSIDIAN_SCRIPT}" ]]; then
    "${SYNC_OBSIDIAN_SCRIPT}" >/dev/null 2>&1 &
  fi
fi

# 6. Docs pós-release (NÃO bloqueante): gera o manifest para o subagente /sf-docs-release.
DOCS_RELEASE_SCRIPT="${DEV_DIR}/scripts/sf-docs-release.py"
if [[ -x "${DOCS_RELEASE_SCRIPT}" ]]; then
  echo "      Preparando docs pós-release (manifest para /sf-docs-release)..."
  python3 "${DOCS_RELEASE_SCRIPT}" prepare --version "${NEW_VERSION}" >/dev/null 2>&1 || true
  echo "      Docs pós-release pendentes: invoque a skill /sf-docs-release ${NEW_VERSION} para revisar os capítulos afetados."
fi

PROMO_DATETIME="$(TZ='America/Sao_Paulo' date +'%d/%m/%Y às %H:%M')"
echo "=================================================================="
echo " Promoção concluída! Dev (${DEV_HEAD}) -> Produção (${PROD_AFTER}) [${NEW_VERSION}]"
echo " Data/Hora : ${PROMO_DATETIME}"
echo "=================================================================="
