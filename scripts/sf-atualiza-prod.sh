#!/usr/bin/env bash
# ==============================================================================
# sf-atualiza-prod.sh — Promoção Oficial master -> Produção do SoftForge (agy1)
# Comando canônico do projeto: /sf-atualiza-prod
#
# Uso:
#   scripts/sf-atualiza-prod.sh [--dry-run] [--allow-data-recreate] [--skip-tag] [--force-rebuild] [dominio]
# Exemplo:
#   scripts/sf-atualiza-prod.sh sf.redepronta.com
#
# Origem do código: a branch `master` do GitHub. O script mantém uma cópia própria
# de cada repositório em SOFTFORGE_RELEASE_ROOT e a iguala à `master` a cada uso.
# Nenhuma pasta de desenvolvimento é lida: o que não entrou na `master` não sai.
#
# Escopo: EXCLUSIVO do SoftForge (self-contained). Sem dependência da lógica
# multi-domínio do CoreDebian. Utilitários compartilhados (backup canônico e
# limites de containers) são chamados por caminho absoluto e podem ser
# sobrescritos por variáveis de ambiente (ver DB_BACKUP_SCRIPT e APPLY_CONTAINER_LIMITS).
# ==============================================================================
set -euo pipefail

DRY_RUN=0
SKIP_TAG=0
ALLOW_DATA_RECREATE=0
FORCE_REBUILD=0
DOMAIN="sf.redepronta.com"
SOFTFORGE_DOMAIN="sf.redepronta.com"
WWW_ROOT="${SOFTFORGE_WWW_ROOT:-/var/www}"
RELEASE_ROOT="${SOFTFORGE_RELEASE_ROOT:-${HOME}/.local/share/softforge-release}"
ORIGINAL_ARGS=("$@")
RUNNING_SCRIPT_SHA="$(sha256sum < "${BASH_SOURCE[0]}")"

# Utilitários compartilhados (CoreDebian). Chamados por caminho absoluto; não modificados.
DB_BACKUP_SCRIPT="${DB_BACKUP_SCRIPT:-/home/mol/Dev/CoreDebian/.agents/skills/data-backup-ops/scripts/db-backup.sh}"
APPLY_CONTAINER_LIMITS="${APPLY_CONTAINER_LIMITS:-/home/mol/Dev/CoreDebian/scripts/host/apply-container-limits.sh}"
SOFTFORGE_HEALTH_WAIT_SLEEP="${SOFTFORGE_HEALTH_WAIT_SLEEP:-2}"

load_satellites_tsv() {
  local manifest="${1}"
  [[ -f "${manifest}" ]] || return 0
  python3 - "${manifest}" << 'PY'
import json
import sys
from pathlib import Path

p = Path(sys.argv[1])
data = json.loads(p.read_text(encoding="utf-8"))
for sat in data.get("satellites") or []:
    if not isinstance(sat, dict):
        continue
    fields = [
        str(sat.get("slug") or ""),
        str(sat.get("domain") or ""),
        str(sat.get("prod_path") or ""),
        str(sat.get("verify_cmd") or ""),
        str(sat.get("health_url") or ""),
        str(sat.get("tag_prefix") or "v"),
        ",".join(str(x) for x in (sat.get("diff_excludes") or [])),
        ",".join(str(x) for x in (sat.get("rsync_excludes") or [])),
        str(sat.get("min_version") or ""),
    ]
    if fields[1] and fields[2]:
        print("\t".join(fields))
PY
}

# Iguala a cópia de publicação à `master` do GitHub. Falha de rede interrompe a publicação.
sync_release_source() {
  local prod_dir="$1"
  local src_dir="$2"
  local origin_url
  origin_url="$(git -C "${prod_dir}" remote get-url origin)" || return 1
  if [[ ! -e "${src_dir}/.git" ]]; then
    mkdir -p "$(dirname "${src_dir}")" || return 1
    git clone --quiet --no-checkout "${origin_url}" "${src_dir}" || return 1
  fi
  git -C "${src_dir}" remote set-url origin "${origin_url}" || return 1
  if ! git -C "${src_dir}" fetch --quiet origin --tags --prune --prune-tags --force; then
    echo "[ERRO] Não foi possível buscar a master de ${origin_url}. Nada foi publicado." >&2
    return 1
  fi
  git -C "${src_dir}" checkout --quiet --force -B master refs/remotes/origin/master || return 1
  # Sem -x: preserva node_modules/ e staging/, que são ignorados pelo Git.
  git -C "${src_dir}" clean -fdq
}

# Instala as dependências do satélite só quando o package-lock.json muda.
install_release_dependencies() {
  local src_dir="$1"
  [[ -f "${src_dir}/package-lock.json" ]] || return 0
  local stamp="${src_dir}/node_modules/.sf-lock-sha256"
  local lock_sha
  lock_sha="$(sha256sum < "${src_dir}/package-lock.json")"
  if [[ -f "${stamp}" && "$(cat "${stamp}")" == "${lock_sha}" ]]; then
    return 0
  fi
  echo "      Instalando dependências (npm ci) em ${src_dir}..."
  (cd "${src_dir}" && bash -lc "npm ci --no-audit --no-fund" < /dev/null) || return 1
  printf '%s\n' "${lock_sha}" > "${stamp}"
}

build_rsync_exclude_args() {
  local csv="$1"
  local -n _out_ref="$2"
  _out_ref=()
  local item
  IFS=',' read -ra _items <<< "${csv}"
  for item in "${_items[@]}"; do
    [[ -z "${item}" ]] && continue
    [[ "${item}" == ".git/" ]] && item=".git"
    _out_ref+=("--exclude=${item}")
  done
}

rsync_has_meaningful_diff() {
  local src_dir="$1"
  local dst_dir="$2"
  shift 2
  local dry_out
  dry_out="$(rsync -avcn --itemize-changes --delete "$@" "${src_dir}/" "${dst_dir}/" 2>&1 || true)"
  python3 -c '
import re, sys
for raw in sys.stdin:
    ln = raw.rstrip("\r\n")
    if not ln or ln.startswith(("sending incremental", "cannot delete", "sent ", "total size")):
        continue
    if re.match(r"^[<>ch.*]", ln):
        if re.match(r"^\.d[.+Stpoguax]*\s", ln):
            continue
        sys.exit(0)
sys.exit(1)
' <<< "${dry_out}"
}

sf_diff_touches_runtime() {
  local src_dir="$1"
  local dst_dir="$2"
  shift 2
  local dry_out
  dry_out="$(rsync -ain --delete "$@" "${src_dir}/" "${dst_dir}/" 2>&1 || true)"
  python3 -c '
import re, sys
runtime_re = re.compile(
    r"^(?:apps/|services/|themes/|packages/|docker-compose|Dockerfile|alembic|pyproject\.toml)"
)
for raw in sys.stdin:
    ln = raw.rstrip("\r\n")
    if not ln or ln.startswith(("sending incremental", "cannot delete", "sent ", "total size")):
        continue
    if re.match(r"^\.d[.+Stpoguax]*\s", ln):
        continue
    m = re.match(r"^[<>ch.*][^\s]*\s+(.+)$", ln)
    if m:
        path = m.group(1).strip().lstrip("./")
        if runtime_re.match(path):
            sys.exit(0)
sys.exit(1)
' <<< "${dry_out}"
}

compute_target_version_for_repo() {
  local prod_dir="$1"
  local tag_prefix="${2:-v}"
  local explicit_ver="${3:-}"
  local min_ver="${4:-}"
  git -C "${prod_dir}" fetch origin --tags --quiet 2>/dev/null || true
  EXISTING_HEAD_TAG="$(git -C "${prod_dir}" tag --points-at HEAD "${tag_prefix}*" | sort -V | tail -n1)"
  local last_tag
  last_tag="$(git -C "${prod_dir}" tag -l "${tag_prefix}*" --sort=-v:refname | head -n1)"
  [[ -z "${last_tag}" ]] && last_tag="${tag_prefix}1.0.0"

  if [[ -n "${explicit_ver}" ]]; then
    NEW_VERSION="${explicit_ver}"
    [[ "${NEW_VERSION}" != "${tag_prefix}"* ]] && NEW_VERSION="${tag_prefix}${NEW_VERSION}"
  elif [[ -n "${EXISTING_HEAD_TAG}" ]]; then
    NEW_VERSION="${EXISTING_HEAD_TAG}"
  else
    local ver_clean maj min pat
    ver_clean="${last_tag#"${tag_prefix}"}"
    IFS='.' read -r maj min pat <<< "${ver_clean}"
    maj="${maj:-1}"; min="${min:-0}"; pat="${pat:-0}"
    pat=$((pat + 1))
    NEW_VERSION="${tag_prefix}${maj}.${min}.${pat}"
    if [[ -n "${min_ver}" ]]; then
      [[ "${min_ver}" != "${tag_prefix}"* ]] && min_ver="${tag_prefix}${min_ver}"
      local highest
      highest="$(printf '%s\n%s\n' "${NEW_VERSION#"${tag_prefix}"}" "${min_ver#"${tag_prefix}"}" | sort -V | tail -n1)"
      NEW_VERSION="${tag_prefix}${highest}"
    fi
  fi
}

resolve_root_tag_for_repo() {
  local repo_dir="$1"
  local tag_prefix="${2:-v}"
  local root_tag
  root_tag="$(git -C "${repo_dir}" tag -l "${tag_prefix}*" | grep -E "^${tag_prefix}[0-9]+\.[0-9]+$" | sort -V | tail -n1 || true)"
  if [[ -z "${root_tag}" ]]; then
    echo "[ERRO] Nenhuma tag-raiz no formato ${tag_prefix}X.Y (ex.: ${tag_prefix}2.0) encontrada em ${repo_dir}." >&2
    return 1
  fi
  printf '%s\n' "${root_tag}"
}

resolve_core_root_tag() {
  local repo_dir="$1"
  local root_tag
  root_tag="$(git -C "${repo_dir}" tag -l 'v*' | grep -E '^v[0-9]+\.[0-9]+$' | sort -V | tail -n1 || true)"
  if [[ -z "${root_tag}" ]]; then
    echo "[ERRO] Nenhuma tag-raiz no formato vX.Y (ex.: v2.0) encontrada em ${repo_dir}." >&2
    return 1
  fi
  printf '%s\n' "${root_tag}"
}

# Aborta antes de tocar em produção se o .env.prod não trouxer o que o código não assume por padrão.
check_prod_env_requirements() {
  local env_file="$1"
  local missing=()
  [[ -f "${env_file}" ]] || return 0
  has_env() { grep -qE "^$1=[\"']?[^[:space:]\"']" "${env_file}"; }
  has_env FRONTEND_URL || missing+=("FRONTEND_URL")
  has_env OAUTH_ALLOWED_RETURN_HOSTS || missing+=("OAUTH_ALLOWED_RETURN_HOSTS")
  if grep -qiE '^STORAGE_CLOUD_ENABLED=["'\'']?(true|1|yes|on)' "${env_file}"; then
    has_env STORAGE_CLOUD_RCLONE_RC_URL || missing+=("STORAGE_CLOUD_RCLONE_RC_URL")
    has_env STORAGE_CLOUD_REMOTE_BASE || missing+=("STORAGE_CLOUD_REMOTE_BASE")
  fi
  if has_env STALWART_ADMIN_PASSWORD; then
    has_env STALWART_BASE_URL || missing+=("STALWART_BASE_URL")
  fi
  if has_env SOFTFORGE_PTY_BRIDGE_TOKEN; then
    has_env SOFTFORGE_PTY_BRIDGE_HOST || missing+=("SOFTFORGE_PTY_BRIDGE_HOST")
  fi
  if (( ${#missing[@]} > 0 )); then
    echo "[ERRO] Defina no .env.prod antes de publicar: ${missing[*]}" >&2
    return 1
  fi
}

read_prod_app_version() {
  local env_file="$1"
  local raw=""
  if [[ -f "${env_file}" ]]; then
    raw="$(grep -E '^APP_VERSION=' "${env_file}" | tail -n1 | cut -d= -f2- | tr -d '[:space:]"'\''' || true)"
  fi
  raw="${raw#v}"
  raw="${raw#V}"
  [[ -z "${raw}" ]] && raw="2.0.0"
  printf '%s\n' "${raw}"
}

read_prod_app_version_with_fallback() {
  local env_file="$1"
  local prod_repo_dir="$2"
  local root_tag="$3"
  local tag_prefix="${4:-v}"
  local raw=""
  if [[ -f "${env_file}" ]]; then
    raw="$(grep -E '^APP_VERSION=' "${env_file}" | tail -n1 | cut -d= -f2- | tr -d '[:space:]"'\''' || true)"
  fi
  if [[ -z "${raw}" && -e "${prod_repo_dir}/.git" ]]; then
    raw="$(git -C "${prod_repo_dir}" tag -l "${tag_prefix}*" | grep -E "^${tag_prefix}[0-9]+\.[0-9]+\.[0-9]+$" | sort -V | tail -n1 || true)"
  fi
  raw="${raw#"${tag_prefix}"}"
  raw="${raw#v}"
  raw="${raw#V}"
  if [[ -z "${raw}" ]]; then
    local root_clean="${root_tag#"${tag_prefix}"}"
    root_clean="${root_clean#v}"
    raw="${root_clean}.0"
  fi
  printf '%s\n' "${raw}"
}

ensure_git_info_exclude() {
  local repo_dir="$1"
  local pattern="$2"
  local git_dir
  git_dir="$(git -C "${repo_dir}" rev-parse --git-dir 2>/dev/null || true)"
  [[ -n "${git_dir}" ]] || return 0
  [[ "${git_dir}" != /* ]] && git_dir="${repo_dir}/${git_dir}"
  mkdir -p "${git_dir}/info"
  local excl="${git_dir}/info/exclude"
  touch "${excl}"
  if ! grep -qxF "${pattern}" "${excl}" 2>/dev/null; then
    printf '%s\n' "${pattern}" >> "${excl}"
  fi
}

compute_core_internal_version() {
  local root_tag="$1"
  local current_app_ver="$2"
  local explicit_ver="${3:-}"
  if [[ -n "${explicit_ver}" ]]; then
    [[ "${explicit_ver}" != v* ]] && explicit_ver="v${explicit_ver}"
    printf '%s\n' "${explicit_ver}"
    return 0
  fi
  local root_clean cur_clean cur_series cur_patch
  root_clean="${root_tag#v}"
  cur_clean="${current_app_ver#v}"
  cur_clean="${cur_clean#V}"
  cur_series="$(printf '%s' "${cur_clean}" | cut -d. -f1,2)"
  if [[ "${cur_series}" == "${root_clean}" ]]; then
    cur_patch="$(printf '%s' "${cur_clean}" | cut -s -d. -f3)"
    [[ -z "${cur_patch}" || ! "${cur_patch}" =~ ^[0-9]+$ ]] && cur_patch=0
    printf 'v%s.%d\n' "${root_clean}" "$((cur_patch + 1))"
  else
    printf 'v%s.1\n' "${root_clean}"
  fi
}

sf_git_diff_touches_runtime() {
  local repo_dir="$1"
  local from_sha="$2"
  local to_sha="$3"
  if ! git -C "${repo_dir}" cat-file -e "${from_sha}^{commit}" 2>/dev/null; then
    return 0
  fi
  local changed
  changed="$(git -C "${repo_dir}" diff --name-only "${from_sha}..${to_sha}" 2>/dev/null || true)"
  python3 -c '
import re, sys
runtime_re = re.compile(
    r"^(?:apps/|services/|themes/|packages/|docker-compose|Dockerfile|alembic|pyproject\.toml)"
)
for raw in sys.stdin:
    p = raw.strip().lstrip("./")
    if p and runtime_re.match(p):
        sys.exit(0)
sys.exit(1)
' <<< "${changed}"
}

write_prod_env_app_version() {
  local env_file="$1"
  local app_ver="$2"
  python3 - "${env_file}" "${app_ver}" << 'PY'
import re
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
app_ver = sys.argv[2]
txt = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
if re.search(r"^APP_VERSION=", txt, flags=re.M):
    txt = re.sub(r"^APP_VERSION=.*$", f"APP_VERSION={app_ver}", txt, flags=re.M)
else:
    if txt and not txt.endswith("\n"):
        txt += "\n"
    txt += f"APP_VERSION={app_ver}\n"
env_path.write_text(txt, encoding="utf-8")
PY
  chmod 600 "${env_file}"
}

# Conclui só as tarefas em homologação cujo commit está na versão publicada.
# Sem --commits (ou com ele vazio) a API conclui todas: na dúvida, não chamar promote-release.
# Nunca derruba a publicação: falhas só avisam.
promote_release_for_version() {
  local dev_tasks="$1" repo_dir="$2" domain="$3" version="$4"
  local helper="${SRC_DIR}/scripts/sf-tarefas-da-versao.py"
  local none="[AVISO] Nenhuma tarefa de ${domain} foi concluída:"
  local published listed commits result
  [[ -f "${dev_tasks}" ]] || return 0

  echo "      Promovendo tarefas homologadas de ${domain} (5. Homologação -> 6. Concluída) para ${version}..."
  if ! published="$(git -C "${repo_dir}" rev-parse HEAD)"; then
    echo "      ${none} commit publicado não identificado em ${repo_dir}." >&2
    return 0
  fi
  if ! listed="$(python3 "${dev_tasks}" list --status review --limit 10000 --json)"; then
    echo "      ${none} falha ao listar as tarefas em homologação." >&2
    return 0
  fi
  if ! commits="$(python3 "${helper}" "${repo_dir}" "${published}" "${domain}" <<< "${listed}")"; then
    echo "      ${none} falha ao conferir os commits das tarefas." >&2
    return 0
  fi
  if [[ -z "${commits}" ]]; then
    echo "      Nenhuma tarefa concluída: nenhuma em homologação tem commit na versão publicada."
    return 0
  fi
  if ! result="$(python3 "${dev_tasks}" promote-release \
    --domain "${domain}" \
    --version "${version}" \
    --commits "${commits}" \
    --json)"; then
    echo "      [AVISO] Falha no promote-release de ${domain}; confira as tarefas em homologação." >&2
    return 0
  fi
  python3 -c '
import json, sys
codes = json.load(sys.stdin)["promoted_codes"]
print("      Tarefas concluídas:", ", ".join(codes) or "(nenhuma)")
' <<< "${result}" 2>/dev/null || echo "      Commits de tarefas achados na versão: ${commits}"
}

sync_github_release_for_repo() {
  local repo_dir="$1"
  local label="$2"
  local root_tag="$3"
  local internal_ver="$4"
  local commit_short="$5"
  local commit_msg="$6"
  command -v gh >/dev/null 2>&1 || return 0
  git -C "${repo_dir}" remote get-url origin >/dev/null 2>&1 || return 0
  local title="${label} ${root_tag}"
  local notes="Série oficial **${title}** — última atualização em produção: \`${internal_ver}\` (\`${commit_short}\` — ${commit_msg})."
  if (cd "${repo_dir}" && gh release view "${root_tag}" >/dev/null 2>&1); then
    (cd "${repo_dir}" && gh release edit "${root_tag}" --title "${title}" --notes "${notes}" >/dev/null 2>&1) || true
  else
    (cd "${repo_dir}" && gh release create "${root_tag}" --verify-tag --title "${title}" --notes "${notes}" >/dev/null 2>&1) || true
  fi
  echo "      GitHub Release sincronizada (1 tag = 1 release): ${title} -> build ${internal_ver}"
}

sync_github_release_for_root_tag() {
  sync_github_release_for_repo "$1" "SoftForge" "$2" "$3" "$4" "$5"
}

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
    --force-rebuild)
      FORCE_REBUILD=1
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

SRC_DIR="${RELEASE_ROOT}/${DOMAIN}"
PROD_DIR="${WWW_ROOT}/${DOMAIN}"
SATELLITES_MANIFEST="${SATELLITES_MANIFEST:-${SRC_DIR}/deploy/satellites.json}"

echo "=================================================================="
echo " Promoção Oficial master -> Produção Unificada (/sf-atualiza-prod)"
echo " Domínio Core : ${DOMAIN} (${SRC_DIR} -> ${PROD_DIR})"
echo " Satélites    : ${SATELLITES_MANIFEST}"
[[ "$DRY_RUN" -eq 1 ]] && echo " Modo         : DRY-RUN (simulação sem alterar produção)"
[[ "$ALLOW_DATA_RECREATE" -eq 1 ]] && echo " Manutenção   : --allow-data-recreate ATIVA (backup + recriação de dados)"
echo "=================================================================="

if [[ ! -e "${PROD_DIR}/.git" ]]; then
  echo "[ERRO] Repositório Produção não encontrado em ${PROD_DIR}" >&2
  exit 1
fi

sync_release_source "${PROD_DIR}" "${SRC_DIR}"
# A publicação roda sempre com a versão do script que está na master.
if [[ -z "${SF_RELEASE_REEXEC:-}" && "$(sha256sum < "${SRC_DIR}/scripts/sf-atualiza-prod.sh")" != "${RUNNING_SCRIPT_SHA}" ]]; then
  echo "[INFO] Continuando com o sf-atualiza-prod.sh da master."
  export SF_RELEASE_REEXEC=1
  exec bash "${SRC_DIR}/scripts/sf-atualiza-prod.sh" "${ORIGINAL_ARGS[@]}"
fi

NEW_VERSION=""
EXISTING_HEAD_TAG=""

compute_target_version() {
  compute_target_version_for_repo "${PROD_DIR}" "v" "${RELEASE_VERSION:-}"
}

SF_RSYNC_EXCLUDES=(
  "--exclude=.git"
  "--include=.env*.example"
  "--exclude=.env*"
  "--exclude=*.bak*"
  "--exclude=*.local.md"
  "--exclude=__pycache__/"
  "--exclude=.venv/"
  "--exclude=data/"
  "--exclude=uploads/"
  "--exclude=docker-compose.agy1.yml"
  "--exclude=.mypy_cache/"
  "--exclude=.ruff_cache/"
  "--exclude=.pytest_cache/"
  "--exclude=.vite/"
  "--exclude=.locks/"
  "--exclude=node_modules/"
  "--exclude=node_modules/.vite/"
  "--exclude=.eslintcache"
  "--exclude=staging/docs-release/"
  "--exclude=packages/sf-accel/target/"
  "--exclude=tools/sf-cli/target/debug/"
)

PROD_BEFORE="$(git -C "${PROD_DIR}" rev-parse --short HEAD)"
SRC_HEAD="$(git -C "${SRC_DIR}" rev-parse --short HEAD)"


# 1. Verificar Git Clean na Produção (Core + Satélites); a origem já foi igualada à master
git -C "${PROD_DIR}" checkout -- AGENTS.md 2>/dev/null || true
PROD_STATUS="$(git -C "${PROD_DIR}" status --porcelain)"
if [[ -n "${PROD_STATUS}" ]]; then
  echo "[ERRO] O ambiente Produção (${PROD_DIR}) possui alterações sujas não commitadas:" >&2
  echo "${PROD_STATUS}" >&2
  exit 1
fi

check_prod_env_requirements "${PROD_DIR}/.env.prod" || exit 1

ROOT_TAG="$(resolve_core_root_tag "${SRC_DIR}")"
ROOT_TAG_SHA="$(git -C "${SRC_DIR}" rev-parse "${ROOT_TAG}^{commit}")"
SRC_SHA="$(git -C "${SRC_DIR}" rev-parse HEAD)"
PROD_SHA="$(git -C "${PROD_DIR}" rev-parse HEAD)"
CURRENT_APP_VER="$(read_prod_app_version "${PROD_DIR}/.env.prod")"
CURRENT_SERIES="v$(printf '%s' "${CURRENT_APP_VER}" | cut -d. -f1,2)"
if [[ "${ROOT_TAG}" != "${CURRENT_SERIES}" ]]; then
  TARGET_PROMOTE_SHA="${ROOT_TAG_SHA}"
else
  TARGET_PROMOTE_SHA="${SRC_SHA}"
fi
TARGET_PROMOTE_SHORT="$(git -C "${SRC_DIR}" rev-parse --short "${TARGET_PROMOTE_SHA}")"
TARGET_PROMOTE_MSG="$(git -C "${SRC_DIR}" log -1 --pretty=%s "${TARGET_PROMOTE_SHA}")"
TARGET_INTERNAL_VERSION="$(compute_core_internal_version "${ROOT_TAG}" "${CURRENT_APP_VER}" "${RELEASE_VERSION:-}")"

SATELLITE_ROWS="$(load_satellites_tsv "${SATELLITES_MANIFEST}")"
declare -a SAT_PROMO_LINES=()
declare -A SAT_ROOT_TAG_MAP=()
declare -A SAT_ROOT_SHA_MAP=()
declare -A SAT_SRC_SHA_MAP=()
declare -A SAT_PROD_SHA_MAP=()
declare -A SAT_CUR_VER_MAP=()
declare -A SAT_CUR_SERIES_MAP=()
declare -A SAT_TARGET_SHA_MAP=()
declare -A SAT_TARGET_SHORT_MAP=()
declare -A SAT_TARGET_MSG_MAP=()
declare -A SAT_TARGET_VER_MAP=()

while IFS=$'\t' read -r sat_slug sat_domain sat_prod sat_verify sat_health sat_prefix sat_diff_excl sat_rsync_excl sat_min_ver; do
  [[ -z "${sat_domain}" ]] && continue
  sat_src="${RELEASE_ROOT}/${sat_domain}"
  if [[ ! -e "${sat_prod}/.git" ]]; then
    echo "[ERRO] Repositório Produção do satélite ${sat_domain} não encontrado em ${sat_prod}" >&2
    exit 1
  fi
  sync_release_source "${sat_prod}" "${sat_src}"
  ensure_git_info_exclude "${sat_prod}" ".env.prod"
  git -C "${sat_prod}" checkout -- AGENTS.md 2>/dev/null || true
  sat_prod_status="$(git -C "${sat_prod}" status --porcelain)"
  if [[ -n "${sat_prod_status}" ]]; then
    echo "[ERRO] O satélite Produção ${sat_domain} (${sat_prod}) possui alterações sujas não commitadas:" >&2
    echo "${sat_prod_status}" >&2
    exit 1
  fi
  sat_root_tag="$(resolve_root_tag_for_repo "${sat_src}" "${sat_prefix}")"
  sat_root_sha="$(git -C "${sat_src}" rev-parse "${sat_root_tag}^{commit}")"
  sat_src_sha="$(git -C "${sat_src}" rev-parse HEAD)"
  sat_prod_sha="$(git -C "${sat_prod}" rev-parse HEAD)"
  sat_cur_ver="$(read_prod_app_version_with_fallback "${sat_prod}/.env.prod" "${sat_prod}" "${sat_root_tag}" "${sat_prefix}")"
  sat_cur_series="${sat_prefix}$(printf '%s' "${sat_cur_ver}" | cut -d. -f1,2)"
  if [[ "${sat_root_tag}" != "${sat_cur_series}" ]]; then
    sat_target_sha="${sat_root_sha}"
  else
    sat_target_sha="${sat_src_sha}"
  fi
  sat_target_short="$(git -C "${sat_src}" rev-parse --short "${sat_target_sha}")"
  sat_target_msg="$(git -C "${sat_src}" log -1 --pretty=%s "${sat_target_sha}")"
  sat_norm_root="v${sat_root_tag#"${sat_prefix}"}"
  sat_target_ver_v="$(compute_core_internal_version "${sat_norm_root}" "${sat_cur_ver}")"
  sat_target_ver="${sat_prefix}${sat_target_ver_v#v}"

  SAT_ROOT_TAG_MAP["${sat_domain}"]="${sat_root_tag}"
  SAT_ROOT_SHA_MAP["${sat_domain}"]="${sat_root_sha}"
  SAT_SRC_SHA_MAP["${sat_domain}"]="${sat_src_sha}"
  SAT_PROD_SHA_MAP["${sat_domain}"]="${sat_prod_sha}"
  SAT_CUR_VER_MAP["${sat_domain}"]="${sat_cur_ver}"
  SAT_CUR_SERIES_MAP["${sat_domain}"]="${sat_cur_series}"
  SAT_TARGET_SHA_MAP["${sat_domain}"]="${sat_target_sha}"
  SAT_TARGET_SHORT_MAP["${sat_domain}"]="${sat_target_short}"
  SAT_TARGET_MSG_MAP["${sat_domain}"]="${sat_target_msg}"
  SAT_TARGET_VER_MAP["${sat_domain}"]="${sat_target_ver}"
done <<< "${SATELLITE_ROWS}"

echo "[1/4] Git Clean OK — Core master em ${SRC_HEAD} | Tag-Raiz ${ROOT_TAG} | Prod em ${PROD_BEFORE} (v${CURRENT_APP_VER})"

# 2. Detecção inteligente de diff entre Produção e master (Core por tag-raiz + Satélites)
SF_HAS_DIFF=0
SF_RUNTIME_CHANGED=0
if [[ "${TARGET_PROMOTE_SHA}" != "${PROD_SHA}" || "${ROOT_TAG}" != "${CURRENT_SERIES}" ]]; then
  SF_HAS_DIFF=1
  if [[ "${ALLOW_DATA_RECREATE}" -eq 1 || "${FORCE_REBUILD}" -eq 1 ]]; then
    SF_RUNTIME_CHANGED=1
  else
    DIFF_BASE_SHA="${PROD_SHA}"
    if ! git -C "${SRC_DIR}" cat-file -e "${DIFF_BASE_SHA}^{commit}" 2>/dev/null; then
      DIFF_BASE_SHA="${ROOT_TAG_SHA}"
    fi
    if [[ "${DIFF_BASE_SHA}" == "${TARGET_PROMOTE_SHA}" ]]; then
      if rsync_has_meaningful_diff "${SRC_DIR}" "${PROD_DIR}" "${SF_RSYNC_EXCLUDES[@]}" && sf_diff_touches_runtime "${SRC_DIR}" "${PROD_DIR}" "${SF_RSYNC_EXCLUDES[@]}"; then
        SF_RUNTIME_CHANGED=1
      fi
    elif sf_git_diff_touches_runtime "${SRC_DIR}" "${DIFF_BASE_SHA}" "${TARGET_PROMOTE_SHA}"; then
      SF_RUNTIME_CHANGED=1
    fi
  fi
fi
if [[ "${ALLOW_DATA_RECREATE}" -eq 1 || "${FORCE_REBUILD}" -eq 1 ]]; then
  SF_HAS_DIFF=1
  SF_RUNTIME_CHANGED=1
fi
# Publicar só satélites: o que estiver pendente na master do Core não sai junto.
SF_ONLY_SATELLITES="${SF_ONLY_SATELLITES:-0}"
if [[ "${SF_ONLY_SATELLITES}" == "1" ]]; then
  SF_HAS_DIFF=0
  SF_RUNTIME_CHANGED=0
fi

echo "[2/4] Análise de diff por produto:"
if [[ "${SF_ONLY_SATELLITES}" == "1" ]]; then
  echo "      - ${DOMAIN}: fora desta publicação (só satélites; v${CURRENT_APP_VER} preservada)"
elif [[ "${SF_HAS_DIFF}" -eq 1 ]]; then
  if [[ "${SF_RUNTIME_CHANGED}" -eq 1 ]]; then
    echo "      - ${DOMAIN}: ALTERAÇÕES DETECTADAS (tag-raiz ${ROOT_TAG} -> ${TARGET_PROMOTE_SHORT}, versão interna alvo ${TARGET_INTERNAL_VERSION}; runtime: build/restart + Alembic)"
  else
    echo "      - ${DOMAIN}: ALTERAÇÕES DETECTADAS (tag-raiz ${ROOT_TAG} -> ${TARGET_PROMOTE_SHORT}, versão interna alvo ${TARGET_INTERNAL_VERSION}; governança/scripts apenas — sem rebuild/restart)"
  fi
  if [[ "${ROOT_TAG_SHA}" != "${TARGET_PROMOTE_SHA}" ]]; then
    git -C "${SRC_DIR}" log --oneline "${ROOT_TAG_SHA}..${TARGET_PROMOTE_SHA}" | sed 's/^/        /'
  fi
else
  echo "      - ${DOMAIN}: sem alterações pendentes (tag-raiz ${ROOT_TAG} / v${CURRENT_APP_VER}; API/Worker preservados sem restart)"
fi

ANY_SAT_DIFF=0
declare -a SAT_DIFF_FLAGS=()
while IFS=$'\t' read -r sat_slug sat_domain sat_prod sat_verify sat_health sat_prefix sat_diff_excl sat_rsync_excl sat_min_ver; do
  [[ -z "${sat_domain}" ]] && continue
  sat_src="${RELEASE_ROOT}/${sat_domain}"
  sat_root_tag="${SAT_ROOT_TAG_MAP["${sat_domain}"]}"
  sat_root_sha="${SAT_ROOT_SHA_MAP["${sat_domain}"]}"
  sat_prod_sha="${SAT_PROD_SHA_MAP["${sat_domain}"]}"
  sat_cur_ver="${SAT_CUR_VER_MAP["${sat_domain}"]}"
  sat_cur_series="${SAT_CUR_SERIES_MAP["${sat_domain}"]}"
  sat_target_sha="${SAT_TARGET_SHA_MAP["${sat_domain}"]}"
  sat_target_short="${SAT_TARGET_SHORT_MAP["${sat_domain}"]}"
  sat_target_ver="${SAT_TARGET_VER_MAP["${sat_domain}"]}"
  sat_has_diff=0
  if [[ "${sat_target_sha}" != "${sat_prod_sha}" || "${sat_root_tag}" != "${sat_cur_series}" || ! -d "${sat_prod}/dist" ]]; then
    sat_has_diff=1
  fi
  if [[ "${sat_has_diff}" -eq 1 ]]; then
    ANY_SAT_DIFF=1
    SAT_DIFF_FLAGS+=("${sat_domain}=1")
    echo "      - ${sat_domain} (satélite): ALTERAÇÕES DETECTADAS (tag-raiz ${sat_root_tag} -> ${sat_target_short}, versão interna alvo ${sat_target_ver}; gate: ${sat_verify})"
    if [[ "${sat_root_sha}" != "${sat_target_sha}" ]]; then
      git -C "${sat_src}" log --oneline "${sat_root_sha}..${sat_target_sha}" | sed 's/^/        /'
    fi
  else
    SAT_DIFF_FLAGS+=("${sat_domain}=0")
    echo "      - ${sat_domain} (satélite): sem alterações pendentes (tag-raiz ${sat_root_tag} / ${sat_prefix}${sat_cur_ver})"
  fi
done <<< "${SATELLITE_ROWS}"

if [[ "$DRY_RUN" -eq 1 ]]; then
  if [[ -f "${PROD_DIR}/docker-compose.agy1.yml" ]] && [[ -f "${PROD_DIR}/.env.prod" ]]; then
    softforge_check_data_drift "${PROD_DIR}" "${ALLOW_DATA_RECREATE}" "${SRC_DIR}/docker-compose.yml"
  fi
  echo "[DRY-RUN] Simulação concluída com sucesso. Nenhuma alteração aplicada em produção."
  exit 0
fi

if [[ "${SF_HAS_DIFF}" -eq 0 && "${ANY_SAT_DIFF}" -eq 0 ]]; then
  PROMO_DATETIME="$(TZ='America/Sao_Paulo' date +'%d/%m/%Y às %H:%M')"
  echo "[OK] Produção de ${DOMAIN} e todos os satélites já estão idênticos à master. Nenhuma ação necessária."
  echo "     Data/Hora : ${PROMO_DATETIME}"
  exit 0
fi

SF_SUMMARY_LINE=""

# 3/4. Promoção do Core SoftForge (somente se SF_HAS_DIFF == 1)
if [[ "${SF_HAS_DIFF}" -eq 1 ]]; then
  NEW_VERSION="${TARGET_INTERNAL_VERSION}"
  APP_VERSION_CLEAN="${NEW_VERSION#v}"

  if [[ "${SKIP_TAG}" -eq 0 && "${ROOT_TAG_SHA}" != "${TARGET_PROMOTE_SHA}" ]]; then
    echo "[3/4] Atualizando tag-raiz ${ROOT_TAG} para ${TARGET_PROMOTE_SHORT} (build interna ${NEW_VERSION})..."
    git -C "${SRC_DIR}" tag -f -a "${ROOT_TAG}" "${TARGET_PROMOTE_SHA}" -m "SoftForge ${ROOT_TAG} (${NEW_VERSION}) — ${TARGET_PROMOTE_MSG}"
    if git -C "${SRC_DIR}" remote get-url origin >/dev/null 2>&1; then
      git -C "${SRC_DIR}" push origin "refs/tags/${ROOT_TAG}" --force
    fi
  fi

  echo "[3/4] Atualizando ${PROD_DIR} exclusivamente pelo código marcado na tag ${ROOT_TAG}..."
  git -C "${PROD_DIR}" fetch origin --tags --prune --prune-tags --force
  git -C "${PROD_DIR}" checkout --force --detach "refs/tags/${ROOT_TAG}"
  git -C "${PROD_DIR}" clean -fd \
    -e '.env*' \
    -e '*.local.md' \
    -e 'docker-compose.agy1.yml' \
    -e 'data/' \
    -e 'uploads/'
  for old_br in main dev release/v1.0.x release/v1.1.x; do
    git -C "${PROD_DIR}" branch -D "${old_br}" >/dev/null 2>&1 || true
  done
  PROD_AFTER="$(git -C "${PROD_DIR}" rev-parse --short HEAD)"
  TAG_CHECK_SHA="$(git -C "${PROD_DIR}" rev-parse "refs/tags/${ROOT_TAG}^{commit}")"
  if [[ "$(git -C "${PROD_DIR}" rev-parse HEAD)" != "${TAG_CHECK_SHA}" ]]; then
    echo "[ERRO] Invariante violada: HEAD de Produção não coincide com refs/tags/${ROOT_TAG}!" >&2
    exit 1
  fi
  echo "      Produção estacionada em refs/tags/${ROOT_TAG} (${PROD_AFTER})."

  PROD_ENV_FILE="${PROD_DIR}/.env.prod"
  write_prod_env_app_version "${PROD_ENV_FILE}" "${APP_VERSION_CLEAN}"
  echo "      Versão interna da release registrada em .env.prod: APP_VERSION=${APP_VERSION_CLEAN} (${NEW_VERSION} / tag ${ROOT_TAG})"

  # 4. Atualizar stack SoftForge e validar healthcheck (pula rebuild/restart se diff não tocar runtime)
  if [[ "${SF_RUNTIME_CHANGED}" -eq 1 || "${ALLOW_DATA_RECREATE}" -eq 1 || "${FORCE_REBUILD}" -eq 1 ]]; then
    echo "[4/4] Atualizando serviço e verificando saúde..."
    sudo mkdir -p /var/repo/sf.redepronta.com/{uploads,whatsapp,whatsapp-media,backups}
    sudo chown -R 10001:mol /var/repo/sf.redepronta.com/uploads
    sudo chmod -R g+rwX /var/repo/sf.redepronta.com/uploads
    if docker ps --format '{{.Names}}' | grep -q '^softforge-prod-api$'; then
      if ! docker inspect softforge-prod-api --format '{{json .Mounts}}' | grep -q '"/app/uploads"'; then
        echo "      Resgatando arquivos efêmeros de softforge-prod-api:/app/uploads para /var/repo/sf.redepronta.com/uploads..."
        docker cp softforge-prod-api:/app/uploads/. /var/repo/sf.redepronta.com/uploads/ 2>/dev/null || true
        sudo chown -R 10001:mol /var/repo/sf.redepronta.com/uploads
      fi
    fi
    PROD_AGY_COMPOSE="${PROD_DIR}/docker-compose.agy1.yml"
    if [[ -f "${PROD_AGY_COMPOSE}" ]]; then
      DETECTED_PUBLIC_IPV4="$(curl -4 -s --max-time 3 https://ifconfig.me 2>/dev/null | tr -cd '0-9.' || true)"
      python3 - "${PROD_AGY_COMPOSE}" "${DETECTED_PUBLIC_IPV4}" << 'PY'
import re
import sys
from pathlib import Path

p = Path(sys.argv[1])
detected_ip = (sys.argv[2] if len(sys.argv) > 2 else "").strip()
s = p.read_text(encoding="utf-8")
s = s.replace("volumes: !reset", "volumes: !override")
if "/var/repo:/var/repo" not in s:
    s = s.replace(
        "      - /var/repo/sf.redepronta.com/uploads:/app/uploads\n",
        "      - /var/repo/sf.redepronta.com/uploads:/app/uploads\n      - /var/repo:/var/repo\n",
    )

if "  whatsapp-gateway:\n" in s:
    marker_gw = "  whatsapp-gateway:\n"
    pos_gw = s.find(marker_gw)
    m_next_gw = re.search(
        r"\n(?:  [A-Za-z0-9_-]+:|[A-Za-z0-9_-]+:)\n",
        s[pos_gw + len(marker_gw):],
    )
    end_gw = pos_gw + len(marker_gw) + m_next_gw.start() if m_next_gw else len(s)
    blk_gw = s[pos_gw:end_gw]
    if "WEBRTC_UDP_PORT:" not in blk_gw:
        webrtc_env = (
            "    environment:\n"
            "      WEBRTC_UDP_PORT: ${WEBRTC_UDP_PORT:-34791}\n"
            f"      WEBRTC_PUBLIC_IP: ${{WEBRTC_PUBLIC_IP:-{detected_ip}}}\n"
            "      WEBRTC_STUN_URLS: ${WEBRTC_STUN_URLS:-stun:stun.l.google.com:19302}\n"
        )
        if "\n    environment:\n" in blk_gw:
            blk_gw = blk_gw.replace(
                "\n    environment:\n",
                "\n    environment:\n"
                "      WEBRTC_UDP_PORT: ${WEBRTC_UDP_PORT:-34791}\n"
                f"      WEBRTC_PUBLIC_IP: ${{WEBRTC_PUBLIC_IP:-{detected_ip}}}\n"
                "      WEBRTC_STUN_URLS: ${WEBRTC_STUN_URLS:-stun:stun.l.google.com:19302}\n",
                1,
            )
        elif "\n    ports:" in blk_gw:
            blk_gw = blk_gw.replace("\n    ports:", "\n" + webrtc_env + "    ports:", 1)
        else:
            blk_gw = blk_gw.rstrip("\n") + "\n" + webrtc_env
    udp_ports_block = (
        "    ports: !override\n"
        '      - "${WEBRTC_UDP_PORT:-34791}:${WEBRTC_UDP_PORT:-34791}/udp"\n'
    )
    if "    ports: !reset []\n" in blk_gw:
        blk_gw = blk_gw.replace("    ports: !reset []\n", udp_ports_block, 1)
    elif "WEBRTC_UDP_PORT" not in blk_gw or "/udp" not in blk_gw:
        blk_gw = blk_gw.rstrip("\n") + "\n" + udp_ports_block
    s = s[:pos_gw] + blk_gw + s[end_gw:]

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
    if "/var/repo/sf.redepronta.com/uploads:/app/uploads" not in worker_sec:
        worker_sec = worker_sec.replace(
            "    env_file: .env.prod\n",
            "    env_file: .env.prod\n    volumes: !override\n      - ./themes:/app/themes:ro\n      - /var/repo/sf.redepronta.com/uploads:/app/uploads\n      - /var/repo:/var/repo\n",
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
    (cd "${PROD_DIR}" && docker compose -p softforge-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.agy1.yml build api worker whatsapp-gateway)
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
    for traefik_file in /srv/docker/core/traefik/dynamic/sf-site.yml /srv/docker/core/traefik/dynamic/skills-site.yml; do
      if [[ -f "${traefik_file}" ]]; then
        python3 - "${traefik_file}" << 'PY'
import sys
from pathlib import Path

p = Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
if "softforge-prod-web" in txt:
    txt = txt.replace("service: softforge-prod-web", "service: softforge-prod-api")
    if p.name == "sf-site.yml" and "softforge-prod-api:" not in txt:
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
      HTTP_CODE="$(curl -sk -o /dev/null -w '%{http_code}' https://sf.redepronta.com/health || true)"
      if [[ "${HTTP_CODE}" == "200" ]]; then
        break
      fi
      sleep 2
    done
    if [[ "${HTTP_CODE}" != "200" ]]; then
      echo "[ERRO] Healthcheck falhou em https://sf.redepronta.com/health (HTTP ${HTTP_CODE})" >&2
      exit 1
    fi
    echo "      Healthcheck OK: https://sf.redepronta.com/health -> HTTP ${HTTP_CODE}"
    if [[ -x "${APPLY_CONTAINER_LIMITS}" ]]; then
      "${APPLY_CONTAINER_LIMITS}" >/dev/null 2>&1 || true
    fi
    if [[ -x "${PROD_DIR}/deploy/agy1/verify-spa.sh" ]]; then
      EXPECTED_VERSION="${APP_VERSION_CLEAN}" bash "${PROD_DIR}/deploy/agy1/verify-spa.sh" prod
    fi
  else
    echo "[4/4] Alterações apenas fora de runtime (scripts/governança) — build/restart de API/Worker e Alembic pulados (use --force-rebuild para forçar)."
    HTTP_CODE="$(curl -sk -o /dev/null -w '%{http_code}' https://sf.redepronta.com/health || true)"
    if [[ "${HTTP_CODE}" != "200" ]]; then
      echo "[ERRO] Healthcheck falhou em https://sf.redepronta.com/health (HTTP ${HTTP_CODE})" >&2
      exit 1
    fi
    echo "      Healthcheck OK: https://sf.redepronta.com/health -> HTTP ${HTTP_CODE}"
  fi

  # 5. Sincronização de GitHub Release (1 tag-raiz = 1 release)
  if [[ "${SKIP_TAG}" -eq 1 ]]; then
    echo "[5/5] Etapa de sincronização de tag/release do SoftForge pulada (--skip-tag ativo)."
    SF_SUMMARY_LINE=" ${DOMAIN}: master (${TARGET_PROMOTE_SHORT}) -> Produção (${PROD_AFTER}) [sem release]"
  else
    echo "[5/5] Sincronizando GitHub Release (${ROOT_TAG}, build ${NEW_VERSION})..."
    sync_github_release_for_root_tag "${SRC_DIR}" "${ROOT_TAG}" "${NEW_VERSION}" "${PROD_AFTER}" "${TARGET_PROMOTE_MSG}"

    promote_release_for_version "${PROD_DIR}/tools/scripts/dev_tasks.py" "${PROD_DIR}" "${DOMAIN}" "${NEW_VERSION}"

    SF_SUMMARY_LINE=" ${DOMAIN}: master (${TARGET_PROMOTE_SHORT}) -> tag ${ROOT_TAG} em Produção (${PROD_AFTER}) [${NEW_VERSION}]"
  fi

  # 6. Docs pós-release (NÃO bloqueante): gera o manifest para o subagente /sf-docs-release.
  DOCS_RELEASE_SCRIPT="${SRC_DIR}/scripts/sf-docs-release.py"
  if [[ -x "${DOCS_RELEASE_SCRIPT}" && -n "${NEW_VERSION}" ]]; then
    echo "      Preparando docs pós-release (manifest para /sf-docs-release)..."
    python3 "${DOCS_RELEASE_SCRIPT}" prepare --version "${NEW_VERSION}" >/dev/null 2>&1 || true
    echo "      Docs pós-release pendentes: invoque a skill /sf-docs-release ${NEW_VERSION} em ${SRC_DIR} para revisar os capítulos afetados."
  fi
else
  echo "[3/4] ${DOMAIN} sem alterações na master — API/Worker/Postgres/Redis mantidos intactos sem restart."
fi

# Promoção dos Satélites 2ª Geração com diff detectado (branch única master + tag-raiz vX.Y + GitHub Release 1:1)
while IFS=$'\t' read -r sat_slug sat_domain sat_prod sat_verify sat_health sat_prefix sat_diff_excl sat_rsync_excl sat_min_ver; do
  [[ -z "${sat_domain}" ]] && continue
  sat_src="${RELEASE_ROOT}/${sat_domain}"
  sat_flag="0"
  for entry in "${SAT_DIFF_FLAGS[@]}"; do
    if [[ "${entry}" == "${sat_domain}=1" ]]; then
      sat_flag="1"
      break
    fi
  done
  [[ "${sat_flag}" -eq 1 ]] || continue

  echo "=================================================================="
  echo " Promovendo Satélite 2ª Geração: ${sat_domain}"
  echo "=================================================================="
  sat_root_tag="${SAT_ROOT_TAG_MAP["${sat_domain}"]}"
  sat_root_sha="${SAT_ROOT_SHA_MAP["${sat_domain}"]}"
  sat_src_sha="${SAT_SRC_SHA_MAP["${sat_domain}"]}"
  sat_target_sha="${SAT_TARGET_SHA_MAP["${sat_domain}"]}"
  sat_target_short="${SAT_TARGET_SHORT_MAP["${sat_domain}"]}"
  sat_target_msg="${SAT_TARGET_MSG_MAP["${sat_domain}"]}"
  sat_new_ver="${SAT_TARGET_VER_MAP["${sat_domain}"]}"
  sat_app_ver_clean="${sat_new_ver#"${sat_prefix}"}"

  install_release_dependencies "${sat_src}"
  sat_tmp_wt=""
  if [[ "${sat_target_sha}" == "${sat_src_sha}" ]]; then
    if [[ -n "${sat_verify}" ]]; then
      echo "[Satélite ${sat_domain}] Executando gate de verificação e build em master (${sat_target_short})..."
      (cd "${sat_src}" && bash -lc "${sat_verify}")
    fi
    sat_built_dist="${sat_src}/dist"
  else
    echo "[Satélite ${sat_domain}] Virada de tag-raiz: compilando bundle exclusivamente no commit da tag ${sat_root_tag} (${sat_target_short})..."
    sat_tmp_wt="$(mktemp -d)"
    git -C "${sat_src}" worktree add --detach "${sat_tmp_wt}" "${sat_target_sha}"
    if [[ -d "${sat_src}/node_modules" && ! -e "${sat_tmp_wt}/node_modules" ]]; then
      ln -s "${sat_src}/node_modules" "${sat_tmp_wt}/node_modules"
    fi
    if [[ -n "${sat_verify}" ]]; then
      (cd "${sat_tmp_wt}" && bash -lc "${sat_verify}")
    fi
    sat_built_dist="${sat_tmp_wt}/dist"
  fi

  if [[ "${SKIP_TAG}" -eq 0 && "${sat_root_sha}" != "${sat_target_sha}" ]]; then
    echo "[Satélite ${sat_domain}] Atualizando tag-raiz ${sat_root_tag} para ${sat_target_short} (build interna ${sat_new_ver})..."
    git -C "${sat_src}" tag -f -a "${sat_root_tag}" "${sat_target_sha}" -m "${sat_domain} ${sat_root_tag} (${sat_new_ver}) — ${sat_target_msg}"
    if git -C "${sat_src}" remote get-url origin >/dev/null 2>&1; then
      git -C "${sat_src}" push origin "refs/tags/${sat_root_tag}" --force
    fi
  fi

  echo "[Satélite ${sat_domain}] Atualizando ${sat_prod} exclusivamente pelo código marcado na tag ${sat_root_tag}..."
  ensure_git_info_exclude "${sat_prod}" ".env.prod"
  git -C "${sat_prod}" fetch origin --tags --prune --prune-tags --force
  git -C "${sat_prod}" checkout --force --detach "refs/tags/${sat_root_tag}"
  git -C "${sat_prod}" clean -fd \
    -e '.env*' \
    -e '*.local.md' \
    -e 'dist/' \
    -e 'node_modules/' \
    -e '.venv/' \
    -e 'data/' \
    -e 'uploads/'
  for old_br in main dev legacy-v1 val release/v1.0.x release/v1.1.x release/v1.5.x; do
    git -C "${sat_prod}" branch -D "${old_br}" >/dev/null 2>&1 || true
  done

  sat_prod_after="$(git -C "${sat_prod}" rev-parse --short HEAD)"
  sat_tag_check_sha="$(git -C "${sat_prod}" rev-parse "refs/tags/${sat_root_tag}^{commit}")"
  if [[ "$(git -C "${sat_prod}" rev-parse HEAD)" != "${sat_tag_check_sha}" ]]; then
    echo "[ERRO] Invariante violada em ${sat_domain}: HEAD de Produção não coincide com refs/tags/${sat_root_tag}!" >&2
    if [[ -n "${sat_tmp_wt}" ]]; then
      git -C "${sat_src}" worktree remove --force "${sat_tmp_wt}" >/dev/null 2>&1 || rm -rf "${sat_tmp_wt}"
    fi
    exit 1
  fi
  echo "      Produção (${sat_domain}) estacionada em refs/tags/${sat_root_tag} (${sat_prod_after})."

  if [[ -d "${sat_built_dist}" ]]; then
    mkdir -p "${sat_prod}/dist"
    rsync -avc --delete "${sat_built_dist}/" "${sat_prod}/dist/"
    chmod -R a+rX "${sat_prod}/dist" 2>/dev/null || true
  fi
  if [[ -n "${sat_tmp_wt}" ]]; then
    git -C "${sat_src}" worktree remove --force "${sat_tmp_wt}" >/dev/null 2>&1 || rm -rf "${sat_tmp_wt}"
  fi

  write_prod_env_app_version "${sat_prod}/.env.prod" "${sat_app_ver_clean}"
  echo "      Versão interna registrada em ${sat_prod}/.env.prod: APP_VERSION=${sat_app_ver_clean} (${sat_new_ver} / tag ${sat_root_tag})"

  if [[ -n "${sat_health}" ]]; then
    sat_http="000"
    for _ in {1..15}; do
      sat_http="$(curl -sk -o /dev/null -w '%{http_code}' "${sat_health}" || true)"
      if [[ "${sat_http}" == "200" ]]; then
        break
      fi
      sleep 2
    done
    if [[ "${sat_http}" != "200" ]]; then
      echo "[ERRO] Healthcheck falhou em ${sat_health} (HTTP ${sat_http})" >&2
      exit 1
    fi
    echo "      Healthcheck OK: ${sat_health} -> HTTP ${sat_http}"
  fi

  if [[ "${SKIP_TAG}" -eq 1 ]]; then
    SAT_PROMO_LINES+=(" ${sat_domain}: master (${sat_target_short}) -> Produção (${sat_prod_after}) [sem release]")
  else
    sync_github_release_for_repo "${sat_src}" "${sat_domain}" "${sat_root_tag}" "${sat_new_ver}" "${sat_prod_after}" "${sat_target_msg}"

    promote_release_for_version "${SRC_DIR}/tools/scripts/dev_tasks.py" "${sat_prod}" "${sat_domain}" "${sat_new_ver}"

    SAT_PROMO_LINES+=(" ${sat_domain}: master (${sat_target_short}) -> tag ${sat_root_tag} em Produção (${sat_prod_after}) [${sat_new_ver}]")
  fi
done <<< "${SATELLITE_ROWS}"

PROMO_DATETIME="$(TZ='America/Sao_Paulo' date +'%d/%m/%Y às %H:%M')"
echo "=================================================================="
echo " Promoção concluída!"
[[ -n "${SF_SUMMARY_LINE}" ]] && echo "${SF_SUMMARY_LINE}"
for line in "${SAT_PROMO_LINES[@]}"; do
  echo "${line}"
done
echo " Data/Hora : ${PROMO_DATETIME}"
echo "=================================================================="
