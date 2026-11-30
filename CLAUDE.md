# CLAUDE.md — Claude Code Guidelines for SoftForge

> **Universal Coding Instructions for Claude Code & Anthropic Models**  
> Canonical Skill (Skills Hub): `/skill sf-ponytail`  
> Master Architecture Guidelines: `AGENTS.md`  
> Local Skills Directory: `.agents/skills/` (`sf-seguranca-api`, `sf-dev-tasks`, `sf-observa`, `sf-postgres`, `sf-pytest`, `sf-design-system`, `sf-react-vite`, `sf-tanstack-query`, `sf-atualiza-prod`, `sf-docs-release`)

---

## 0. Fluxo Obrigatório no Servidor `agy1` (`Dev-First` + `dev_tasks.py` + Obsidian)

1. **Dev-First Estrito:** Desenvolva e teste exclusivamente em `/var/www/dev-softforge.redepronta.com` (branch `dev`). **NUNCA** edite `/var/www/softforge.redepronta.com` diretamente nem incremente versões SemVer em commits de `dev`; a promoção para produção ocorre exclusivamente via `/sf-atualiza-prod` (`scripts/sf-atualiza-prod.sh`).
2. **Pipeline de 6 Estágios, Controlador Único em Produção e Trava em 3 Camadas (`dev_tasks.py`):**
   - `tools/scripts/dev_tasks.py` opera por padrão contra `softforge-prod-api` (`--env dev` apenas em testes automatizados) e espelha automaticamente `Planos/` e `Relatórios/` no Obsidian.
   - **Momento 1 (até `3. Plano`):** `create` (`draft`/`new` em `1. Aberta`) → `confirm` → `interview` (`2. Entrevista`) → `plan` (`planned`, com `plan_markdown`, `target_files`, `acceptance_criteria` e `verification_command`). **Não edite código no Momento 1.**
   - **Momento 2 (após `executar <CODIGO>`):**
     ```bash
     python3 tools/scripts/dev_tasks.py claim <CODIGO> --agent "claude-code"
     # ... implementar (subagentes usam create --parent <CODIGO>), validar sf audit-design + verify.py, commitar com "(<CODIGO>)" ...
     python3 tools/scripts/dev_tasks.py submit <CODIGO> --commit HEAD --summary "<resumo da entrega>"
     ```
     *(Tarefas-raiz transitam para `5. Homologação` (`review`); `/sf-atualiza-prod` promove para `6. Concluída`).*
     - **Etapas visuais no terminal (2+ passos):** registre 3 a 7 etapas curtas em PT-BR com `TodoWrite` (ou `TaskCreate`/`TaskUpdate`), mantendo apenas 1 etapa `in_progress` por vez; sem a tool disponível na sessão, siga em fallback silencioso.
3. **Segundo Cérebro no Obsidian (`/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/softforge.redepronta.com/`):**
   - Salve planos em `Planos/YYYY-MM-DD - <Título>.md`, relatórios pós-tarefa em `Relatórios/YYYY-MM-DD - <Título>.md`, atualize a seção `## 🚧 [Em Homologação — DEV]` do `Change-log.md` e execute `/home/mol/Dev/CoreDebian/scripts/sync-obsidian.sh`.
   - Para demandas transversais de infraestrutura/servidor `agy1`, utilize `5. Agêntico/Claude/`.
4. **Git Clean:** Sempre finalize com `git commit` e `git push origin dev` deixando `git status` limpo.

---

## 1. Andrej Karpathy LLM Coding Principles

Every change in SoftForge must adhere to these 4 principles:
1. **Think Before Coding:** Inspect files, models, and schemas before writing code. Surface tradeoffs early. Push back against architectural violations or unneeded dependencies. Ask when confused.
2. **Simplicity First:** Write the minimum viable code. No speculative abstractions, repository wrappers, or premature generalizations.
3. **Surgical Changes:** Modify only what is strictly necessary. Match existing conventions. Preserve existing comments and docs. Clean your own mess.
4. **Goal-Driven Execution:** Define testable criteria upfront. Write integration tests. Run the unified verification pipeline and verify 100% pass before reporting:
   ```bash
   python tools/scripts/verify.py
   ```

---

## 2. Common Commands

- **Run Unified Quality Gate (All-in-one):**
  ```bash
  python tools/scripts/verify.py
  ```
- **Backend Tests (Pytest with in-memory SQLite):**
  ```bash
  cd apps/api && python -m pytest -v
  ```
- **Run a single test file:**
  ```bash
  cd apps/api && python -m pytest src/slices/<feature>/tests/test_<feature>_slice.py -v
  ```
- **Backend Linter (Ruff):**
  ```bash
  cd apps/api && python -m ruff check src
  ```
- **Export OpenAPI 3.1 Spec:**
  ```bash
  python tools/scripts/export_openapi.py
  ```
- **Scaffold New Vertical Slice:**
  ```bash
  python tools/scripts/slice_scaffold.py --name <feature_name>
  ```
- **Database Migrations Check (Offline SQL DDL):**
  ```bash
  python tools/scripts/migrate.py sql
  ```
- **Frontend Typecheck, Lint, Tests & Build:**
  ```bash
  cd apps/web && npm run typecheck
  cd apps/web && npm run lint
  cd apps/web && npm test
  cd apps/web && npm run build
  ```
- **Run Unified Quality Gate (All-in-one — delegates backend to `softforge-dev-api` automatically on `agy1`):**
  ```bash
  ./tools/sf-cli/target/release/sf audit-design
  python3 tools/scripts/verify.py
  ```
- **Sync `/docs/*` Portal (`docs/{pt-br,en}/*.md` → `docsData.ts`):**
  ```bash
  python3 tools/scripts/sync_docs_portal.py
  ```
- **Fast Native File Locking (Multi-Agent Safe Collaboration via Rust `sf`):**
  ```bash
  ./tools/sf-cli/target/release/sf lock check <filepath>
  ./tools/sf-cli/target/release/sf lock acquire <filepath> --agent <agent_id>
  ./tools/sf-cli/target/release/sf lock release <filepath> --agent <agent_id>
  ```

---

## 3. Architecture Invariants

- **Vertical Slice Architecture:** Backend lives in `apps/api/src/slices/<feature>/` (`schemas.py`, `models.py`, `service.py`, `router.py`, optional `mcp.py`, `tests/`). Frontend lives in `apps/web/src/features/<feature>/`: `meta.ts` (`FEATURE_META` loaded synchronously by `registry.tsx`), `<Feature>View.tsx` (`export { FEATURE_META } from "./meta"` + lazy-loaded View via `React.lazy`), optional `settings.tsx` (`SLICE_SETTINGS` auto-discovered by `settings-registry.ts`), and typed `*Api.ts` over `@/lib/api-client`.
- **OpenAPI 3.1 Contracts:** Pydantic schemas in `schemas.py` dictate the contract. The web frontend strictly consumes these contracts.
- **ORM / DTO Separation:** SQLAlchemy models (`models.py`) inherit from `src.core.database.Base`. Pydantic models (`schemas.py`) handle serialization. Never expose raw ORM models directly without validation.
- **Multi-Tenancy & RBAC:** Every workspace-scoped query and endpoint must be secured by `workspace_id` and `require_workspace_role(...)`.
- **Documentation-First (estado permanente):** The permanent Developer Manual (`/developers`, book `manual-do-desenvolvedor`, 100% PT-BR) lives natively in the Docs App (PostgreSQL + versioned revisions; VitePress and `docs/en/` were retired). Update pages via `/doc/manual-dev` or MCP `upsert_docs_page` **only when the permanent state changes** — new vertical slice, altered contract/OpenAPI, architecture/deploy/topology, or user-visible UX. Internal refactors, CSS, bugfixes, and performance work require no chapter; change history belongs in the Obsidian `Change-log.md`, not the manual. Manual chapters are reviewed per release **after** promotion by the `/sf-docs-release` subagent (manifest from `scripts/sf-docs-release.py prepare`).
- **File Locking Protocol (Multi-Agents):** Always check and acquire lock in `.locks/<normalized>.lock` before editing any file. Never hold more than 1 lock simultaneously. Release immediately upon finishing or aborting. Stale timeout is 10 minutes (600s). See `.agents/rules/file-locking.md`.
- **Upstream Template × Downstream Product:** Routers/models are auto-discovered (`src/core/discovery.py`); never register routers in `main.py`. In SoftForge itself use `src/slices/` + `alembic/versions/`; in a product repo use `src/app_slices/` (`slice_scaffold.py --app`) + `alembic/versions_app/` (`migrate.py makemigrations ... --app`) and never edit framework paths. Always `alembic upgrade heads`. See the corresponding chapter in the Developer Manual (`/developers`).
