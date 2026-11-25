# 22. Slice: Development Task Manager & AI MCP Server

> **Native Slice:** `apps/api/src/slices/dev_tasks/` (`https://<domain>/ia/tarefas/todas`)  
> **Single Controller:** `python3 tools/scripts/dev_tasks.py` (targets `softforge-prod-api` by default, with `--env dev` for automated tests)  
> **MCP Protocol:** Native JSON-RPC 2.0 over `stdio` and HTTP `/api/v1/mcp`  
> **Philosophy:** Definition × Execution Separation (`ADR-0011`) + *Goal-Driven Execution*

---

## 1. Canonical 6-Stage Pipeline & `Rascunho` Substate

The **DevTasks** slice (`dev_tasks`) orchestrates agentic workflows across **Gemini**, **Claude**, **Codex**, **OpenCode**, and **Hermes** using unique **`XXX-XXX`** workspace codes (excluding ambiguous `0/O/1/I`):

1. **`1. Aberta` (`new` / `draft` substate — `Abertas` tab):** Pipeline entry stage (`/ia/tarefas/abertas`, preserving `/ia/tarefas/nova` as backwards-compatible alias):
   - **`draft` (`1. Aberta · Rascunho`):** Unconfirmed proposal created by agents, MCP, CLI, or future automated workflows pending human triage. Excluded from `attention_total`.
   - **`new` (`1. Aberta`):** Human-confirmed task ready for interview (created via UI **Nova Tarefa**, `POST /confirm-new`, MCP `confirm_dev_task`, or CLI `confirm`).
2. **`2. Entrevista` (`interview`):** Discovery and scoping stage (`/grill-me`), reachable strictly from `new` (or reopened from `planned` via `POST /reopen-interview`). Features a 3-tab `InterviewWorkspaceModal` workspace in the UI (`/ia/tarefas/*`):
   - **Terminal TUI *(default tab)*:** Embeds a live interactive terminal (`@xterm/xterm`) inside the modal with a pre-start executor selector (`opencode`, `agy`, `claude`, `codex`, or `hermes`). Calls `POST /api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/terminal` (`admin` RBAC, audit event `dev_task.interview_terminal_started`) to start an isolated ephemeral PTY session (distinct from `/ia/<agente>`, with no active `safety-gate` marker and without modifying `task.terminal_session_id`) seeded with a read-only `/grill-me` bootstrap prompt; preserves persistent mounting across tab switches, polls every 4s for hybrid CLI/MCP consolidation, prompts before closing in `working` state, and passes `terminal_session_id` on **Compilar** (`POST /interview/compile`) to synthesize the ANSI/TUI-sanitized transcript (`get_terminal_session_transcript`).
   - **Chat:** Task-linked `ai_conversations` (`dev_task_id`) with curated context injection for token economy and explicit **Compilar** synthesis (`POST /interview/compile`).
   - **Compilação:** Structured, editable Markdown document persisted in `interview_summary` (Objective, Context, Scope In/Out, Decisions, Premises, Open Questions, Risks, Affected Files, Acceptance Criteria, Verification, and Parking Lot), plan drafting generated strictly from the compilation (`POST /interview/draft-plan`), curated `execution_prompt`, readiness self-evaluation (`POST /self-evaluate`), and explicit human promotion to `3. Plano`.
3. **`3. Plano` (`planned`):** Validated execution contract (`plan_markdown`, `target_files`, `acceptance_criteria`, and `verification_command`), automatically mirrored to Obsidian `Planos/`. Root tasks cannot enter `planned` without passing through `interview`; subtasks start in `planned`. The agent ends its turn here waiting for `executar XXX-XXX`.
4. **`4. Em Execução` (`in_progress`):** Started only via `claim` from `planned` (or `blocked`/`failed`), writing a local active-task marker so edits in `dev` are permitted.
5. **`5. Homologação` (`review`):** Mandatory target for root task `submit` after exit code `0` guardrail, 100% completed subtasks, and a `dev` commit (`dev_commit_sha`), automatically writing the Obsidian `Relatórios/` document. Operators can **Concluir** or **Devolver** back to `3. Plano`.
6. **`6. Concluída` (`completed`):** Reached via `/atualizar-produção` (`promote-release` recording `prod_version`), the UI **Concluir** action, or directly by subagents completing **Subtasks** (`parent_task_id`).

---

## 2. Three-Layer Deterministic Enforcement

1. **Layer 1 (API / CLI):** Root `create` only allows `draft` (default) or `new`; `start_interview` rejects `draft`; `plan` requires `interview` (no skipping directly from `draft` or `new`); `claim` rejects `draft`, `new`, and `interview`; `PATCH` forbids direct `status` mutation; `submit` requires exit `0` verification, 100% completed subtasks, and `dev_commit_sha`.
2. **Layer 2 (`PreToolUse` `safety-gate.py`):** Blocks direct production edits and blocks edits inside `/var/www/dev-softforge.redepronta.com/` without an active `in_progress` marker under `/run/user/1001/softforge-active-tasks/`.
3. **Layer 3 (Git Hook `commit-msg`):** Requires an active `in_progress` `(XXX-XXX)` code in every commit message.

---

## 3. Command Line Usage (CLI)

```bash
python3 tools/scripts/dev_tasks.py create --slice "storage" --title "Validate SHA-256 upload"
python3 tools/scripts/dev_tasks.py confirm XXX-XXX --author "Operador"
python3 tools/scripts/dev_tasks.py interview XXX-XXX
python3 tools/scripts/dev_tasks.py plan XXX-XXX --plan-file /tmp/plan.md --target-files "apps/api/src/slices/storage/service.py" --criteria "Tests pass" --verify-cmd "pytest src/slices/storage/tests/ -q"
python3 tools/scripts/dev_tasks.py create --parent XXX-XXX --title "Test subtask" --target-files "test.py" --criteria "Pytest ok" --verify-cmd "pytest" --agent "subagent"
python3 tools/scripts/dev_tasks.py claim XXX-XXX --agent "antigravity"
python3 tools/scripts/dev_tasks.py submit XXX-XXX --commit HEAD --summary "Verified and committed to dev."
python3 tools/scripts/dev_tasks.py approve XXX-XXX --version v1.1.18
python3 tools/scripts/dev_tasks.py return XXX-XXX --reason "Adjust visual spacing"
python3 tools/scripts/dev_tasks.py promote-release --domain softforge.redepronta.com --version v1.1.18
```

---

## 4. Model Context Protocol (MCP) Tools

Exposed natively on `/api/v1/mcp` and `python3 tools/scripts/dev_tasks.py mcp`:
- `list_dev_tasks`
- `get_dev_task`
- `create_dev_task`
- `confirm_dev_task`
- `start_interview_dev_task`
- `plan_dev_task`
- `reopen_interview_dev_task`
- `claim_dev_task`
- `log_dev_task_progress`
- `submit_dev_task`
- `approve_dev_task`
- `return_dev_task`
- `complete_dev_task`
- `fail_dev_task`
