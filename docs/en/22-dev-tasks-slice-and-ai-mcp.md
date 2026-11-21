# 22. Slice: Development Task Manager & AI MCP Server

> **Native Slice:** `apps/api/src/slices/dev_tasks/` (`https://<domain>/ia/tarefas/todas`)  
> **Single Controller:** `python3 tools/scripts/dev_tasks.py` (targets `softforge-prod-api` by default, with `--env dev` for automated tests)  
> **MCP Protocol:** Native JSON-RPC 2.0 over `stdio` and HTTP `/api/v1/mcp`  
> **Philosophy:** Definition × Execution Separation (`ADR-0011`) + *Goal-Driven Execution*

---

## 1. Canonical 5-Stage Pipeline & Subtasks

The **DevTasks** slice (`dev_tasks`) orchestrates agentic workflows across **Gemini**, **Claude**, **Codex**, and **Hermes** using unique **`XXX-XXX`** workspace codes (excluding ambiguous `0/O/1/I`):

1. **`1. Entrevista` (`interview`):** Initial discovery stage (`/grill-me`).
2. **`2. Plano` (`planned`):** Validated execution contract (`plan_markdown`, `target_files`, `acceptance_criteria`, and `verification_command`), automatically mirrored to Obsidian `Planos/`. The agent ends its turn here waiting for `executar XXX-XXX`.
3. **`3. Em Execução` (`in_progress`):** Started only via `claim` from `planned` (or `blocked`), writing a local active-task marker so edits in `dev` are permitted.
4. **`4. Homologação` (`review`):** Mandatory target for root task `submit` after exit code `0` guardrail, 100% completed subtasks, and a `dev` commit (`dev_commit_sha`), automatically writing the Obsidian `Relatórios/` document. Operators can **Concluir** or **Devolver** back to `2. Plano`.
5. **`5. Concluída` (`completed`):** Reached via `/atualizar-produção` (`promote-release` recording `prod_version`), the UI **Concluir** action, or directly by subagents completing **Subtasks** (`parent_task_id`).

---

## 2. Three-Layer Deterministic Enforcement

1. **Layer 1 (API / CLI):** `claim` rejects `interview`; `plan` requires the complete contract; `submit` requires exit `0` verification, 100% completed subtasks, and `dev_commit_sha`.
2. **Layer 2 (`PreToolUse` `safety-gate.py`):** Blocks direct production edits and blocks edits inside `/var/www/dev-softforge.redepronta.com/` without an active `in_progress` marker under `/run/user/1001/softforge-active-tasks/`.
3. **Layer 3 (Git Hook `commit-msg`):** Requires an active `in_progress` `(XXX-XXX)` code in every commit message.

---

## 3. Command Line Usage (CLI)

```bash
python3 tools/scripts/dev_tasks.py create --slice "storage" --title "Validate SHA-256 upload" --initial-status interview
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
- `plan_dev_task`
- `claim_dev_task`
- `log_dev_task_progress`
- `submit_dev_task`
- `approve_dev_task`
- `return_dev_task`
- `complete_dev_task`
- `fail_dev_task`
