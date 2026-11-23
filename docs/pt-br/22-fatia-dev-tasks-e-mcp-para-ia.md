# 22. Fatia: Gestor de Tarefas de Desenvolvimento & Servidor MCP para IA

> **Módulo Nativo:** `apps/api/src/slices/dev_tasks/` (`https://<dominio>/ia/tarefas/todas`)  
> **Controlador Único:** `python3 tools/scripts/dev_tasks.py` (aponta por padrão para `softforge-prod-api`, com `--env dev` para testes)  
> **Protocolo MCP:** JSON-RPC 2.0 nativo sobre `stdio` e HTTP `/api/v1/mcp`  
> **Filosofia:** Separação Definição × Execução (`ADR-0011`) + *Goal-Driven Execution*

---

## 1. Pipeline Canônico de 5 Estágios (+ Pré-estágio `0. Rascunho`) e Subtarefas

A fatia **DevTasks** (`dev_tasks`) orquestra o ciclo completo das tarefas agênticas entre **Gemini**, **Claude**, **Codex** e **Hermes** com código alfanumérico único **`XXX-XXX`** sem caracteres ambíguos (`0/O/1/I`):

- **`0. Rascunho` (`draft`):** Pré-estágio opcional antes da entrevista para redação e otimização de tokens via botão **Nova Tarefa** (`/ia/tarefas/*` e sub-rota `/ia/tarefas/rascunho`, sem disparar PTY automaticamente). Em `0. Rascunho`, o operador pode **Editar**, **Copiar Prompt** ou **Excluir** antes de iniciar a entrevista. Não compõe `attention_total` na sidebar/abas.
1. **`1. Entrevista` (`interview`):** Estágio inicial de alinhamento de escopo (`/grill-me`).
2. **`2. Plano` (`planned`):** Contrato completo validado (`plan_markdown`, `target_files`, `acceptance_criteria` e `verification_command`), espelhado automaticamente para `Planos/` no Obsidian. O agente encerra o turno neste estágio aguardando `executar XXX-XXX`.
3. **`3. Em Execução` (`in_progress`):** Iniciado apenas via `claim` a partir de `planned` (ou `blocked`), criando marcador ativo local para liberar edições no ambiente `dev`.
4. **`4. Homologação` (`review`):** Destino obrigatório do `submit` de Tarefas-Mãe após guardrail código `0`, 100% das subtarefas concluídas e commit em `dev` (`dev_commit_sha`), gerando relatório automático em `Relatórios/` no Obsidian. Na UI, o operador pode **Concluir** ou **Devolver** para `2. Plano`.
5. **`5. Concluída` (`completed`):** Alcançada automaticamente pelo `/atualizar-produção` (`promote-release`, gravando `prod_version`), pelo botão **Concluir** na UI ou diretamente por subagentes ao concluir **Subtarefas** (`parent_task_id`).

---

## 2. Trava Determinística em 3 Camadas

1. **Camada 1 (API / CLI):** `claim` rejeita `draft` e `interview`; `submit` exige sair de `draft`/`interview` + guardrail `0` + subtarefas 100% concluídas + `dev_commit_sha`; `plan` exige contrato completo (aceita partir de `draft` ou `interview`). `DELETE` permite `MEMBER` apenas em `draft`.
2. **Camada 2 (`PreToolUse` `safety-gate.py`):** Bloqueia edição direta em produção e bloqueia edições em `/var/www/dev-softforge.redepronta.com/` sem marcador ativo de tarefa `in_progress` em `/run/user/1001/softforge-active-tasks/`.
3. **Camada 3 (Git Hook `commit-msg`):** Exige código `(XXX-XXX)` ativo em `in_progress` na mensagem de commit.

---

## 3. Uso via Terminal (CLI)

```bash
# Criar em 0. Rascunho e mover para 1. Entrevista (ou criar direto em interview)
python3 tools/scripts/dev_tasks.py create --slice "core" --title "Ajustar filtro" --initial-status draft
python3 tools/scripts/dev_tasks.py interview XXX-XXX
python3 tools/scripts/dev_tasks.py create --slice "storage" --title "Validar upload SHA-256" --initial-status interview
python3 tools/scripts/dev_tasks.py plan XXX-XXX --plan-file /tmp/plano.md --target-files "apps/api/src/slices/storage/service.py" --criteria "Testes aprovados" --verify-cmd "pytest src/slices/storage/tests/ -q"

# Criar subtarefa vinculada à Tarefa-Mãe (nasce direto em 2. Plano)
python3 tools/scripts/dev_tasks.py create --parent XXX-XXX --title "Subtarefa de testes" --target-files "test.py" --criteria "Pytest ok" --verify-cmd "pytest" --agent "subagente"

# Assumir após 'executar XXX-XXX' e entregar após commit em dev
python3 tools/scripts/dev_tasks.py claim XXX-XXX --agent "antigravity"
python3 tools/scripts/dev_tasks.py submit XXX-XXX --commit HEAD --summary "Entrega validada com guardrail."

# Homologação e Promoção em Lote
python3 tools/scripts/dev_tasks.py approve XXX-XXX --version v1.1.18
python3 tools/scripts/dev_tasks.py return XXX-XXX --reason "Ajustar detalhe visual"
python3 tools/scripts/dev_tasks.py promote-release --domain softforge.redepronta.com --version v1.1.18
```

---

## 4. Integração com Model Context Protocol (MCP)

Tools nativas expostas em `/api/v1/mcp` e `python3 tools/scripts/dev_tasks.py mcp`:
- `list_dev_tasks` (`root_only`, filtros por estágio incluindo `draft`, slice e prioridade)
- `get_dev_task` (inclui plano, commit, versão e árvore `subtasks`)
- `create_dev_task` (suporta `parent_task_id` e `initial_status` `'draft' | 'interview' | 'planned'`)
- `start_interview_dev_task` (`0. Rascunho` -> `1. Entrevista`)
- `plan_dev_task`
- `claim_dev_task`
- `log_dev_task_progress`
- `submit_dev_task`
- `approve_dev_task`
- `return_dev_task`
- `complete_dev_task`
- `fail_dev_task`
