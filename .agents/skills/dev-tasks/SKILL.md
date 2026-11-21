---
name: dev-tasks
description: "Gerencia tarefas autônomas de desenvolvimento criadas e executadas por agentes de IA (com código único XXX-XXX, slice_name, task_type, priority e verificação determinística) via CLI dev_tasks.py e servidor MCP nativo do SoftForge."
---

# SoftForge DevTasks — Autonomous Agent Workflow & Skill

> *"Never declare victory without automated verification. Plan surgically, log progress, and let guardrails validate the truth."*

**Regra de Domínio Inegociável:** As tarefas de `/app/agentico/tarefas/todas` (`DevTasks`, alias legado `/tarefas/todas`) **não são criadas manualmente como to-do humano**. O próprio agente autônomo (`Antigravity`, `Hermes`, etc.) **DEVE criar (`create`), assumir (`claim`) e concluir (`complete`) uma tarefa para toda demanda técnica executada no repositório**, decompondo com:
1. **Código da Tarefa (`code` / `K7M-9P2`, `R3D-7F8`...):** Código alfanumérico único `XXX-XXX` por workspace sem caracteres ambíguos (`0/O/1/I`), sincronizado dinamicamente com a aba do agente (`/ia/agy`, `/ia/hermes`) quando o trabalho formal é iniciado.
2. **Título (`title`):** Resumo objetivo da tarefa.
3. **Instrução (`instruction`):** Instrução técnica detalhada para o agente executar a tarefa.
4. **Tipo de Tarefa (`task_type`):** `feature`, `bugfix`, `refactor`, `test`, `doc`, `chore`.
5. **Prioridade (`priority`):** `low`, `medium`, `high`, `urgent`.
6. **Slice (`slice_name`):** Fatia vertical alvo da tarefa (ex.: `storage`, `suprimentos`, `terminal`, `mcp`, `conversa`, `financas`, `pessoas`, `tickets`, `auth`, `whatsapp`, `design_system`, `themes`, `core`).

A interface web (`/app/agentico/tarefas/todas`) funciona como **Painel de Observabilidade em Tabela Canônica (`<DataTableCard />`)** para o operador acompanhar as tarefas criadas e executadas pelos agentes.

---

## 1. Modos de Consumo (Exclusivos para Agentes)

1. **CLI no Terminal (`dev_tasks.py`):**
   - Comando: `python3 tools/scripts/dev_tasks.py <subcomando>`
   - Subcomandos: `list`, `get`, `create`, `claim`, `note`, `complete`, `fail`
   - Todos os comandos de ação (`get`, `claim`, `note`, `complete`, `fail`) aceitam o **Código Único (`K7M-9P2`)**, o **Número Legado (`1` ou `#001`)** ou o **UUID** da tarefa.

2. **Servidor MCP (Model Context Protocol):**
   - Protocolo nativo JSON-RPC 2.0 sobre `stdio` (ou HTTP `/api/v1/mcp`).
   - Executável local: `python3 tools/scripts/dev_tasks.py mcp`

---

## 2. Ciclo de Vida da Tarefa Autônoma

```mermaid
stateDiagram-v2
    [*] --> todo: Agente Cria Tarefa (create_dev_task -> K7M-9P2)
    todo --> in_progress: Agente Assume Tarefa (claim_dev_task K7M-9P2)
    in_progress --> in_progress: Agente Registra Nota (log_dev_task_progress K7M-9P2)
    in_progress --> blocked: Impedimento Técnico (fail_dev_task K7M-9P2 --blocked)
    in_progress --> failed: Falha Irrecuperável (fail_dev_task K7M-9P2)
    in_progress --> completed: Agente Conclui + Guardrail (complete_dev_task K7M-9P2)
    blocked --> in_progress: Retomada após resolução
    completed --> [*]
```

---

## 3. Catálogo de Ferramentas MCP

| Ferramenta | Parâmetros Principais | Descrição |
|---|---|---|
| `list_dev_tasks` | `status`, `priority`, `slice_name`, `task_type`, `limit` | Lista tarefas autônomas registradas no workspace (ordenadas da mais recente para a mais antiga) |
| `get_dev_task` | `task_id` (`K7M-9P2`, legado `#001` ou UUID) | Retorna o contrato completo (`code`, `slice_name`, `title`, `instruction`, arquivos-alvo, critérios e notas) |
| `create_dev_task` | `title`, `instruction`, `slice_name`, `task_type`, `priority`, `target_files`, `acceptance_criteria`, `verification_command` | Cria uma nova tarefa autônoma para o agente executar, adotando o código provisório da aba ou gerando novo `XXX-XXX` |
| `claim_dev_task` | `task_id` (`K7M-9P2` ou UUID), `agent_name` | Assume a tarefa, vincula à sessão PTY do agente e muda o status para `in_progress` |
| `log_dev_task_progress` | `task_id` (`K7M-9P2` ou UUID), `content`, `author`, `note_type` | Registra notas de progresso (`progress`, `decision`, `blocker`, `verification`) |
| `complete_dev_task` | `task_id` (`K7M-9P2` ou UUID), `summary`, `execute_verification` | Conclui a tarefa executando estritamente o `verification_command` (exige código 0) |
| `fail_dev_task` | `task_id` (`K7M-9P2` ou UUID), `reason`, `is_blocked`, `blocker_details` | Registra impedimento ou falha técnica |

---

## 4. Exemplos de Comandos CLI para o Agente

```bash
# 1. Agente cria tarefa autônoma informando Slice, Tipo, Prioridade, Título e Instrução
python3 tools/scripts/dev_tasks.py create \
  --slice "storage" \
  --task-type "feature" \
  --priority "high" \
  --title "Adicionar validação SHA-256 em Rust no upload" \
  --instruction "Integrar sf_accel.sha256_bytes no serviço de upload da fatia storage e validar com testes." \
  --target-files "apps/api/src/slices/storage/service.py" \
  --verify-cmd "./tools/sf-cli/target/release/sf audit-design"

# 2. Listar tarefas pendentes (ou filtrar por slice)
python3 tools/scripts/dev_tasks.py list --slice storage

# 3. Agente assume a tarefa diretamente pelo código único (K7M-9P2)
python3 tools/scripts/dev_tasks.py claim K7M-9P2 --agent "antigravity"

# 4. Agente registra nota de progresso pelo código
python3 tools/scripts/dev_tasks.py note K7M-9P2 --content "Integração FFI concluída." --author "antigravity"

# 5. Agente conclui a tarefa pelo código (dispara o guardrail configurado)
python3 tools/scripts/dev_tasks.py complete K7M-9P2 --summary "Upload validado com SHA-256 sem GIL."
```
