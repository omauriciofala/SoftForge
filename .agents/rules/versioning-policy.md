# Regra de Engenharia: Política de Versionamento & Releases (`Dev-First` no Servidor `agy1`)

> **Referência Canônica:** `/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/<dominio>/Change-log.md`  
> Esta diretriz define como versões, homologação em `dev-*` e promoções para produção são geridas no SoftForge e em todos os projetos gerados a partir dele no servidor `agy1`.

---

## 1. Fluxo Inegociável `Dev-First + /atualizar-produção`

1. **Todo desenvolvimento ocorre em `dev-*`:**
   - As alterações são implementadas, testadas (`python tools/scripts/verify.py`) e commitadas exclusivamente no ambiente de desenvolvimento (`/var/www/dev-<dominio>`, branch `dev`).
   - **NUNCA incremente a versão do projeto a cada commit ou push em `dev`**. Enquanto estiverem em homologação, as entregas ficam listadas em `## 🚧 [Em Homologação — DEV]` no `Change-log.md` da pasta canônica do projeto no Obsidian (`5. Agêntico/Projetos/<dominio>/Change-log.md`).
2. **Incremento de Patch (`v1.0.x`) Exclusivo no `/atualizar-produção`:**
   - Somente quando o usuário validar em `https://dev-<dominio>` e enviar explicitamente **`/atualizar-produção`**, o script `/home/mol/Dev/CoreDebian/scripts/atualizar-producao.sh <dominio>` promove `dev -> main`, incrementa **exclusivamente o último dígito (`vX.Y.z`)**, cria a tag Git correspondente e atualiza o ambiente de produção.
3. **Promoção de Versão (`v1.1.0`, `v2.0.0`) Exclusiva sob Comando Explícito:**
   - Quando o usuário solicitar explicitamente uma mudança de versão menor ou maior, execute `/home/mol/Dev/CoreDebian/scripts/promover-versao.sh <dominio> [v1.1.0]`, que congela antes a série anterior na branch de suporte `release/vX.Y.x` no GitHub.

---

## 2. Escopo Global Unificado (Monorepo)

O Backend (`apps/api`), o Frontend (`apps/web`), o Catálogo de Temas (`themes/`) e os microsserviços compartilham exatamente o mesmo número de versão SemVer do projeto (`vX.Y.Z`).

---

## 3. Requisitos para Alterações de Banco e Contratos

1. Migração Alembic fornecida em `apps/api/alembic/versions/`.
2. Contratos OpenAPI atualizados via `python tools/scripts/export_openapi.py`.
3. Aprovação integral em `python tools/scripts/verify.py`.
