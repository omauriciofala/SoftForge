---
name: dev-tasks
description: "Gerencia tarefas autônomas de desenvolvimento criadas e executadas por agentes de IA (com código único XXX-XXX, slice_name, task_type, priority e verificação determinística) via CLI dev_tasks.py e servidor MCP nativo do SoftForge."
---

# SoftForge DevTasks — Autonomous Agent Workflow & Skill

> *"Never declare victory without automated verification. Never mix planning with execution."*

**Regra de Domínio Inegociável (`ADR-0011`):** As tarefas de `/ia/tarefas/*` (`DevTasks`) seguem um **Pipeline Canônico de 5 Estágios** com separação estrita em **2 Momentos** e **Controlador Único em Produção (`softforge-prod-api`)**:

1. **Momento 1 (Definição): `1. Entrevista` (`interview`) → `2. Plano` (`planned`):**
   - Pedidos de mudança criam tarefa em `interview` (`create`) e, ao alinhar escopo/arquitetura, gravam o contrato obrigatório (`plan_markdown`, `target_files`, `acceptance_criteria`, `verification_command`) via `plan`.
   - O `dev_tasks.py plan` move para `2. Plano` (`planned`) e espelha automaticamente `Planos/YYYY-MM-DD - [XXX-XXX] <Título>.md` no Obsidian.
   - **O turno encerra em `2. Plano`.** É proibido codificar sem o comando explícito `executar XXX-XXX`.
2. **Momento 2 (Execução & Entrega): `3. Em Execução` (`in_progress`) → `4. Homologação` (`review`) → `5. Concluída` (`completed`):**
   - Ao receber `executar XXX-XXX`, o agente executa `dev_tasks.py claim XXX-XXX --agent <agente>` (rejeitado pela API se ainda em `interview`), criando `/run/user/1001/softforge-active-tasks/XXX-XXX.json`.
   - Para delegar a subagentes, crie **Subtarefas** com `--parent <XXX-XXX>` (nascem em `2. Plano`; o subagente conclui direto em `5. Concluída` após guardrail).
   - Após guardrail código `0` e `git commit` com `(XXX-XXX)` no ambiente `dev`, entregue com `dev_tasks.py submit XXX-XXX --commit <SHA> --summary "..."`. A Tarefa-Mãe vai sempre para `4. Homologação` (`review`) e gera o relatório automático em `Relatórios/`.
   - A transição `4. Homologação` → `5. Concluída` ocorre via `/atualizar-produção` (`promote-release`, gravando `prod_version`) ou botão `Concluir` na UI (`/ia/tarefas/homologacao`). Se reprovada, `Devolver` retorna para `2. Plano`.

---

## 1. Controlador Único & Travas em 3 Camadas

- **Controlador Único (`softforge-prod-api` & `https://softforge.redepronta.com/api/v1/mcp`):** `python3 tools/scripts/dev_tasks.py`, o barramento global `/home/mol/Dev/CoreDebian/scripts/softforge-mcp.py` e a ponte PTY (`softforge-pty-bridge.py`) operam exclusivamente contra **Produção** (`softforge-prod-api` / `https://softforge.redepronta.com/api/v1/mcp`), sem fallback silencioso para `softforge-dev-api` (`ADR-0012`).
- **Bloqueio Técnico em Desenvolvimento (`HTTP 403`):** `create_dev_task` rejeita com `HTTP 403` qualquer criação fora de `ENVIRONMENT=production` e `TESTING=1` (`pytest`). Use `--env dev` apenas em testes automatizados.
- **Camada 1 (API/CLI):** Rejeita `claim` em `interview`, exige contrato completo em `plan` e exige guardrail `0` + 100% das subtarefas concluídas no `submit`.
- **Camada 2 (`PreToolUse` `safety-gate.py`):** Bloqueia edição/escrita em `/var/www/dev-softforge.redepronta.com/` sem marcador ativo `XXX-XXX.json` em `/run/user/1001/softforge-active-tasks/` (gerenciado por `dev_tasks.py` e `softforge-mcp.py`).
- **Camada 3 (Git hook `.git/hooks/commit-msg`):** Exige `(XXX-XXX)` ativo em `in_progress` na mensagem de commit.

---

## 2. Catálogo de Comandos CLI & Tools MCP

```bash
# Momento 1 — Criar em entrevista e fechar contrato em 2. Plano (espelha Planos/ no Obsidian)
python3 tools/scripts/dev_tasks.py create --slice "dev_tasks" --task-type "feature" --priority "high" --title "Título" --initial-status interview
python3 tools/scripts/dev_tasks.py plan XXX-XXX --plan-file /tmp/plano.md --target-files "a.py,b.tsx" --criteria "Critério 1,Critério 2" --verify-cmd "./tools/sf-cli/target/release/sf audit-design"

# Subtarefas enxutas para subagentes (nascem em 2. Plano)
python3 tools/scripts/dev_tasks.py create --parent XXX-XXX --title "Subtarefa backend" --target-files "a.py" --criteria "Teste ok" --verify-cmd "pytest ..." --agent "subagente-1"

# Momento 2 — Assumir, registrar notas e entregar após guardrail + commit em dev
python3 tools/scripts/dev_tasks.py claim XXX-XXX --agent "antigravity"
python3 tools/scripts/dev_tasks.py note XXX-XXX --content "Progresso" --author "antigravity"
python3 tools/scripts/dev_tasks.py submit XXX-XXX --commit HEAD --summary "Resumo da entrega"

# Homologação e Promoção para Produção
python3 tools/scripts/dev_tasks.py approve XXX-XXX --version v1.1.18
python3 tools/scripts/dev_tasks.py return XXX-XXX --reason "Ajustar detalhe X"
python3 tools/scripts/dev_tasks.py promote-release --domain softforge.redepronta.com --version v1.1.18
```

Tools MCP equivalentes em `/api/v1/mcp` e `dev_tasks.py mcp`: `list_dev_tasks`, `get_dev_task`, `create_dev_task`, `plan_dev_task`, `claim_dev_task`, `log_dev_task_progress`, `submit_dev_task`, `approve_dev_task`, `return_dev_task`, `complete_dev_task`, `fail_dev_task`.

