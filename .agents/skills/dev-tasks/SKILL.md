---
name: dev-tasks
description: Manages autonomous development tasks created and executed exclusively by AI agents (with sequential task_number #001, title, instruction, task_type, priority, and slice_name) via SoftForge's native DevTasks CLI, sf CLI, and MCP Server.
---

# SoftForge DevTasks — Autonomous Agent Workflow & Skill

> *"Never declare victory without automated verification. Plan surgically, log progress, and let guardrails validate the truth."*

**Regra de Domínio Inegociável:** As tarefas de `/tarefas/todas` (`DevTasks`) **não são criadas por humanos**. É o próprio agente autônomo (`Antigravity`, `Hermes`, etc.) que **DEVE criar (`create`), assumir (`claim`) e concluir (`complete`) uma tarefa para toda demanda executada no repositório**, decompondo demandas com:
1. **Número da Tarefa (`task_number` / `#001`, `#002`...):** Gerado sequencialmente de forma automática por workspace.
2. **Título (`title`):** Resumo objetivo da tarefa.
3. **Instrução (`instruction`):** Instrução técnica detalhada para o agente executar a tarefa.
4. **Tipo de Tarefa (`task_type`):** `feature`, `bugfix`, `refactor`, `test`, `doc`, `chore`.
5. **Prioridade (`priority`):** `low`, `medium`, `high`, `urgent`.
6. **Slice (`slice_name`):** Fatia vertical alvo da tarefa (ex.: `storage`, `suprimentos`, `terminal`, `mcp`, `conversa`, `financas`, `pessoas`, `tickets`, `auth`, `whatsapp`, `design_system`, `themes`, `core`).

A interface web (`/tarefas/todas`) funciona como **Painel de Observabilidade em Tabela Canônica (`<DataTableCard />`)** para o operador acompanhar as tarefas criadas e executadas pelos agentes.

---

## 1. Modos de Consumo (Exclusivos para Agentes)

1. **CLI no Terminal (`dev_tasks.py`):**
   - Comando: `python tools/scripts/dev_tasks.py <subcomando>`
   - Subcomandos: `list`, `get`, `create`, `claim`, `note`, `complete`, `fail`
   - Todos os comandos de ação (`get`, `claim`, `note`, `complete`, `fail`) aceitam tanto o **Número Sequencial (`1` ou `#001`)** quanto o **UUID** da tarefa.

2. **Servidor MCP (Model Context Protocol):**
   - Protocolo nativo JSON-RPC 2.0 sobre `stdio`.
   - Executável: `python tools/scripts/dev_tasks.py mcp` ou `python -m src.slices.dev_tasks.mcp`

---

## 2. Ciclo de Vida da Tarefa Autônoma

```mermaid
stateDiagram-v2
    [*] --> todo: Agente Cria Tarefa (create_dev_task -> #001)
    todo --> in_progress: Agente Assume Tarefa (claim_dev_task #001)
    in_progress --> in_progress: Agente Registra Nota (log_dev_task_progress #001)
    in_progress --> blocked: Impedimento Técnico (fail_dev_task #001 --blocked)
    in_progress --> failed: Falha Irrecuperável (fail_dev_task #001)
    in_progress --> completed: Agente Conclui + Guardrail (complete_dev_task #001)
    blocked --> in_progress: Retomada após resolução
    completed --> [*]
```

---

## 3. Catálogo de Ferramentas MCP

| Ferramenta | Parâmetros Principais | Descrição |
|---|---|---|
| `list_dev_tasks` | `status`, `priority`, `slice_name`, `task_type`, `limit` | Lista tarefas autônomas registradas no workspace (ordenadas por `#task_number` decrescente) |
| `get_dev_task` | `task_id` (`1`, `#001` ou UUID) | Retorna o contrato completo (`#001`, `slice_name`, `title`, `instruction`, arquivos-alvo, critérios e notas) |
| `create_dev_task` | `title`, `instruction`, `slice_name`, `task_type`, `priority`, `target_files`, `acceptance_criteria`, `verification_command` | Cria uma nova tarefa autônoma para o agente executar, gerando `#001`, `#002`... automaticamente |
| `claim_dev_task` | `task_id` (`1` ou UUID), `agent_name` | Assume a tarefa e muda o status para `in_progress` |
| `log_dev_task_progress` | `task_id` (`1` ou UUID), `content`, `author`, `note_type` | Registra notas de progresso (`progress`, `decision`, `blocker`, `verification`) |
| `complete_dev_task` | `task_id` (`1` ou UUID), `summary`, `execute_verification` | Conclui a tarefa executando estritamente o `verification_command` (exige código 0) |
| `fail_dev_task` | `task_id` (`1` ou UUID), `reason`, `is_blocked`, `blocker_details` | Registra impedimento ou falha técnica |

---

## 4. Exemplos de Comandos CLI para o Agente

```bash
# 1. Agente cria tarefa autônoma informando Slice, Tipo, Prioridade, Título e Instrução
python tools/scripts/dev_tasks.py create \
  --slice "storage" \
  --task-type "feature" \
  --priority "high" \
  --title "Adicionar validação SHA-256 em Rust no upload" \
  --instruction "Integrar sf_accel.sha256_bytes no serviço de upload da fatia storage e validar com testes." \
  --target-files "apps/api/src/slices/storage/service.py" \
  --verify-cmd "sf audit-design"

# 2. Listar tarefas pendentes (ou filtrar por slice)
python tools/scripts/dev_tasks.py list --slice storage

# 3. Agente assume a tarefa diretamente pelo número sequencial (#001 ou 1)
python tools/scripts/dev_tasks.py claim 1 --agent "antigravity"

# 4. Agente registra nota de progresso pelo número
python tools/scripts/dev_tasks.py note 1 --content "Integração FFI concluída." --author "antigravity"

# 5. Agente conclui a tarefa pelo número (dispara o guardrail configurado)
python tools/scripts/dev_tasks.py complete 1 --summary "Upload validado com SHA-256 sem GIL."
```
