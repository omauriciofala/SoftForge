# Regra de Engenharia: Política de Versionamento & Releases (`Dev-First`)

> **Referência Canônica:** [`AGENTS.md` §1](../../AGENTS.md)  
> Esta diretriz define como versões, homologação em `dev` e promoções para produção são geridas no SoftForge e em todos os projetos gerados a partir dele.

---

## 1. Fluxo Inegociável `Dev-First + /sf-atualiza-prod`

1. **Todo desenvolvimento ocorre em `dev-*`:**
   - As alterações são implementadas, testadas (`python tools/scripts/verify.py`) e commitadas exclusivamente no clone de desenvolvimento. No SoftForge Core, entram na `master` por Pull Request ([`AGENTS.md` §1](../../AGENTS.md)).
   - **NUNCA incremente a versão do projeto a cada commit ou merge em `master`**. Enquanto estiverem em homologação, as entregas ficam listadas em `## 🚧 [Em Homologação — DEV]` no `Change-log.md` da documentação do projeto.
2. **Incremento de Patch (`vX.Y.z`) Exclusivo no `/sf-atualiza-prod`:**
   - Somente quando o usuário validar em `dev` e enviar explicitamente **`/sf-atualiza-prod`**, o script `scripts/sf-atualiza-prod.sh` (SoftForge e satélites de `deploy/satellites.json`) busca a `master` no GitHub, sem ler pasta de desenvolvimento, avança a tag-raiz vigente (`vX.Y`) para o commit homologado, incrementa **exclusivamente o último dígito da versão interna (`vX.Y.z`)**, sem criar tag `vX.Y.z` no GitHub, e atualiza o ambiente de produção.
3. **Promoção de Versão (`v1.1.0`, `v2.0.0`) Exclusiva sob Comando Explícito:**
   - Quando o usuário solicitar explicitamente uma mudança de versão menor ou maior, crie uma nova tag-raiz (ex.: `v2.1`). A contagem interna reinicia em `v2.1.1`. Não crie branches de suporte.

---

## 2. Escopo Global Unificado (Monorepo)

O Backend (`apps/api`), o Frontend (`apps/web`), o Catálogo de Temas (`themes/`) e os microsserviços compartilham exatamente o mesmo número de versão SemVer do projeto (`vX.Y.Z`).

---

## 3. Requisitos para Alterações de Banco e Contratos

1. Migração Alembic fornecida em `apps/api/alembic/versions/`.
2. Contratos OpenAPI atualizados via `python tools/scripts/export_openapi.py`.
3. Aprovação integral em `python tools/scripts/verify.py`.

---

## 4. Mudança de Branch, Tag ou Forma de Publicar

A mudança só termina depois de conferir tudo o que os agentes leem: `AGENTS.md`, `CLAUDE.md`, `.agents/`, `.github/`, `README.md`, `CONTRIBUTING.md`, os scripts de publicação e criação de projetos, o manual em `/developers` e o `AGENTS.md` de cada satélite.

Branch aberta para um pull request é temporária: apague-a depois que ela entrar na `master`.
