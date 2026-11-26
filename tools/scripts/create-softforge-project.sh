#!/usr/bin/env bash
# ==============================================================================
# SoftForge — Gerador Modular e Portável de Novos Projetos (Fork Independente)
#
# Uso:
#   bash tools/scripts/create-softforge-project.sh <dominio> [opções]
#
# Opções:
#   --keep <lista>        Fatias opcionais a manter (ex: projects,dev_tasks,knowledge,billing)
#                         Padrão: projects,dev_tasks,knowledge,billing
#   --minimal             Mantém apenas as 12 fatias Core fundacionais
#   --create-github       Cria repositório PRIVADO em <SOFTFORGE_GITHUB_OWNER>/<dominio> e faz push
#   --dry-run             Apenas valida e exibe o plano de provisionamento sem criar pastas
#
# Variáveis de ambiente opcionais:
#   SOFTFORGE_SOURCE_REPO          Repositório matriz SoftForge (padrão: raiz deste repo)
#   SOFTFORGE_WWW_ROOT             Diretório pai dos sites (padrão: /var/www)
#   SOFTFORGE_REPO_ROOT            Diretório pai dos acervos (padrão: /var/repo)
#   SOFTFORGE_OBSIDIAN_PROJECTS_DIR Pasta de projetos no Obsidian (opt-in; vazio = não cria)
#   SOFTFORGE_GITHUB_OWNER         Owner/org GitHub para --create-github
#   SOFTFORGE_OWNER_USER           Usuário dono do acervo /var/repo (padrão: id -un)
#   SOFTFORGE_OWNER_GROUP          Grupo dono do acervo /var/repo (padrão: id -gn)
#   SOFTFORGE_HOST_LABEL           Identificador amigável do servidor (padrão: hostname -s)
#   SOFTFORGE_PROMOTE_HINT         Comando exibido na Ficha Técnica (padrão: /sf-atualiza-prod)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DEFAULT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

SOURCE_REPO="${SOFTFORGE_SOURCE_REPO:-${REPO_DEFAULT}}"
WWW_ROOT="${SOFTFORGE_WWW_ROOT:-/var/www}"
REPO_ROOT="${SOFTFORGE_REPO_ROOT:-/var/repo}"
OBSIDIAN_BASE="${SOFTFORGE_OBSIDIAN_PROJECTS_DIR:-}"
GITHUB_OWNER="${SOFTFORGE_GITHUB_OWNER:-}"
OWNER_USER="${SOFTFORGE_OWNER_USER:-$(id -un)}"
OWNER_GROUP="${SOFTFORGE_OWNER_GROUP:-$(id -gn)}"
HOST_LABEL="${SOFTFORGE_HOST_LABEL:-$(hostname -s)}"
PROMOTE_HINT="${SOFTFORGE_PROMOTE_HINT:-/sf-atualiza-prod (scripts/sf-atualiza-prod.sh)}"

if [[ $# -lt 1 ]]; then
  echo "Uso: $0 <dominio> [--keep whatsapp,knowledge,... | --minimal] [--create-github] [--dry-run]"
  exit 1
fi

DOMAIN="$1"
shift

KEEP_MODE="selective"
KEEP_LIST="projects,dev_tasks,knowledge,billing"
CREATE_GITHUB=false
DRY_RUN=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --keep)
      KEEP_MODE="selective"
      KEEP_LIST="${2:-}"
      shift 2
      ;;
    --minimal)
      KEEP_MODE="minimal"
      KEEP_LIST=""
      shift
      ;;
    --create-github)
      CREATE_GITHUB=true
      shift
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    *)
      echo "[ERRO] Opção desconhecida: $1"
      exit 1
      ;;
  esac
done

PROD_DIR="${WWW_ROOT%/}/${DOMAIN}"
DEV_DIR="${WWW_ROOT%/}/dev-${DOMAIN}"
PROD_REPO="${REPO_ROOT%/}/${DOMAIN}"
DEV_REPO="${REPO_ROOT%/}/dev-${DOMAIN}"
VAULT_DIR=""
if [[ -n "${OBSIDIAN_BASE}" ]]; then
  VAULT_DIR="${OBSIDIAN_BASE%/}/${DOMAIN}"
fi
TODAY="$(date +%Y-%m-%d)"

echo "=================================================================="
echo "SoftForge Project Generator — Host ${HOST_LABEL}"
echo "  Matriz SoftForge   : ${SOURCE_REPO}"
echo "  Domínio Alvo       : ${DOMAIN}"
echo "  Diretório DEV      : ${DEV_DIR}"
echo "  Diretório PROD     : ${PROD_DIR}"
echo "  Acervo /var/repo   : ${DEV_REPO} | ${PROD_REPO}"
echo "  Pasta Obsidian     : ${VAULT_DIR:-desativada (defina SOFTFORGE_OBSIDIAN_PROJECTS_DIR para habilitar)}"
echo "  Modo de Fatias     : ${KEEP_MODE} (${KEEP_LIST:-apenas Core})"
echo "  GitHub Privado     : ${CREATE_GITHUB} (${GITHUB_OWNER:-definir SOFTFORGE_GITHUB_OWNER})"
echo "  Dry-Run            : ${DRY_RUN}"
echo "=================================================================="

if [[ ! -d "${SOURCE_REPO}" ]]; then
  echo "[ERRO] Repositório matriz SoftForge não encontrado em ${SOURCE_REPO}"
  exit 1
fi

if [[ "${CREATE_GITHUB}" == "true" && -z "${GITHUB_OWNER}" ]]; then
  echo "[ERRO] --create-github exige SOFTFORGE_GITHUB_OWNER definido."
  exit 1
fi

if [[ -e "${DEV_DIR}" || -e "${PROD_DIR}" ]]; then
  echo "[ERRO] Diretório ${DEV_DIR} ou ${PROD_DIR} já existe. Abortando por segurança."
  exit 1
fi

if [[ "${DRY_RUN}" == "true" ]]; then
  echo "[DRY-RUN] Validação concluída com sucesso. Nenhum arquivo foi criado."
  exit 0
fi

echo "[1/6] Clonando matriz SoftForge para ${DEV_DIR}..."
cp -a "${SOURCE_REPO}" "${DEV_DIR}"
rm -rf "${DEV_DIR}/.git" "${DEV_DIR}/staging"/* 2>/dev/null || true

echo "[2/6] Aplicando seleção modular de fatias (prune_slices.py)..."
cd "${DEV_DIR}"
if [[ "${KEEP_MODE}" == "minimal" ]]; then
  python3 tools/scripts/prune_slices.py --minimal
elif [[ "${KEEP_MODE}" == "selective" ]]; then
  python3 tools/scripts/prune_slices.py --keep "${KEEP_LIST}"
fi

echo "[3/6] Inicializando Git limpo (branches main e dev, tag v1.0.0)..."
git init -b main
git add -A
git commit -m "chore: bootstrap inicial a partir do SoftForge (${KEEP_MODE})"
git tag -a "v1.0.0" -m "Release inicial v1.0.0 (${DOMAIN})"
git branch "release/v1.0.x"
git checkout -b dev

echo "[4/6] Provisionando diretório de produção (${PROD_DIR}) na branch main..."
git clone "${DEV_DIR}" "${PROD_DIR}"
cd "${PROD_DIR}"
git checkout main

echo "[5/6] Criando acervos persistentes em ${REPO_ROOT}..."
if [[ "$(id -u)" -eq 0 ]]; then
  mkdir -p "${PROD_REPO}"/{uploads,whatsapp,backups} "${DEV_REPO}"/{uploads,whatsapp,backups}
  chown -R "${OWNER_USER}:${OWNER_GROUP}" "${PROD_REPO}" "${DEV_REPO}"
else
  sudo mkdir -p "${PROD_REPO}"/{uploads,whatsapp,backups} "${DEV_REPO}"/{uploads,whatsapp,backups}
  sudo chown -R "${OWNER_USER}:${OWNER_GROUP}" "${PROD_REPO}" "${DEV_REPO}"
fi

if [[ -n "${VAULT_DIR}" ]]; then
  echo "[6/6] Criando pasta canônica no Segundo Cérebro (${VAULT_DIR})..."
  mkdir -p "${VAULT_DIR}"/{ADRs,Planos,Relatórios}

  cat > "${VAULT_DIR}/Ficha-Tecnica.md" <<EOF
---
title: "Ficha Técnica — ${DOMAIN}"
description: "Arquitetura, ambientes, banco de dados, repositórios e governança do projeto ${DOMAIN} (base SoftForge) no host ${HOST_LABEL}."
created: ${TODAY}
updated: ${TODAY}
category: projeto
project: ${DOMAIN}
versao_atual: v1.0.0
author: SoftForge Generator
tags:
  - projeto
  - softforge
  - ficha-tecnica
---

# 🏗️ Ficha Técnica — \`${DOMAIN}\`

> **Navegação:** [[5. Agêntico/Projetos/INDEX|Índice de Projetos]] • [[5. Agêntico/Projetos/${DOMAIN}/Change-log|Change-log por Versão]] • [[5. Agêntico/Projetos/${DOMAIN}/Glossario|Glossário]] • \`ADRs/\` • \`Planos/\` • \`Relatórios/\`

---

## 1. Visão Geral

Projeto gerado a partir do framework **SoftForge** (Vertical Slice Architecture — FastAPI + SQLAlchemy 2.0 Async + PostgreSQL 16 + Redis + React 18 SPA) no modo **Fork Independente**.
- **Fatias Opcionais Mantidas no Bootstrap:** \`${KEEP_LIST:-nenhuma (apenas Core)}\`

---

## 2. Ambientes e Caminhos no Host (\`${HOST_LABEL}\`)

| Item | Produção (\`PROD\`) | Desenvolvimento (\`DEV\` — \`Dev-First\`) |
| :--- | :--- | :--- |
| **URL Pública** | \`https://${DOMAIN}\` | \`https://dev-${DOMAIN}\` |
| **Código-Fonte** | \`${PROD_DIR}/\` (branch \`main\`) | \`${DEV_DIR}/\` (branch \`dev\`) |
| **Acervo** | \`${PROD_REPO}/\` | \`${DEV_REPO}/\` |
| **Comando de Promoção** | \`${PROMOTE_HINT}\` | — |
EOF

  cat > "${VAULT_DIR}/Change-log.md" <<EOF
---
title: "Change-log — ${DOMAIN}"
created: ${TODAY}
updated: ${TODAY}
category: projeto
project: ${DOMAIN}
versao_atual: v1.0.0
---

# 📋 Change-log — \`${DOMAIN}\`

## 🚧 [Em Homologação — DEV]

*(Nenhuma alteração pendente de promoção)*

---

## 🚀 [v1.0.0] — ${TODAY}
- Bootstrap inicial do projeto a partir da matriz SoftForge (\`create-softforge-project.sh\`).
EOF

  cat > "${VAULT_DIR}/Glossario.md" <<EOF
# 📖 Glossário de Domínio — \`${DOMAIN}\`

Definições da Linguagem Ubíqua do projeto \`${DOMAIN}\` (livre de jargão de implementação).
EOF
else
  echo "[6/6] Espelhamento Obsidian desativado (SOFTFORGE_OBSIDIAN_PROJECTS_DIR não definido)."
fi

if [[ "${CREATE_GITHUB}" == "true" ]]; then
  echo "[GitHub] Criando repositório PRIVADO ${GITHUB_OWNER}/${DOMAIN}..."
  gh repo create "${GITHUB_OWNER}/${DOMAIN}" --private --description "Projeto ${DOMAIN} (SoftForge Base)"
  REMOTE_URL="git@github.com:${GITHUB_OWNER}/${DOMAIN}.git"
  cd "${DEV_DIR}"
  git remote add origin "${REMOTE_URL}"
  git push -u origin main dev "release/v1.0.x" --tags
  cd "${PROD_DIR}"
  git remote set-url origin "${REMOTE_URL}"
fi

echo "✅ Projeto ${DOMAIN} criado com sucesso no padrão Dev-First!"
