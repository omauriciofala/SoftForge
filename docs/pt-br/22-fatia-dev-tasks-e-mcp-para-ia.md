# 22. Fatia: Gestor de Tarefas de Desenvolvimento & Servidor MCP para IA

> **Módulo Nativo:** `apps/api/src/slices/dev_tasks/` (`https://<dominio>/ia/tarefas/todas`)  
> **Controlador Único:** `python3 tools/scripts/dev_tasks.py` (aponta por padrão para `softforge-prod-api`, com `--env dev` para testes)  
> **Protocolo MCP:** JSON-RPC 2.0 nativo sobre `stdio` e HTTP `/api/v1/mcp`  
> **Filosofia:** Separação Definição × Execução (`ADR-0011`) + *Goal-Driven Execution*

---

## 1. Pipeline Canônico de 6 Estágios e Subestado `Rascunho`

A fatia **DevTasks** (`dev_tasks`) orquestra o ciclo completo das tarefas agênticas entre **Gemini**, **Claude**, **Codex**, **OpenCode** e **Hermes** com código alfanumérico único **`XXX-XXX`** sem caracteres ambíguos (`0/O/1/I`):

1. **`1. Aberta` (`new` / subestado `draft` — aba `Abertas`):** Porta de entrada do pipeline (`/ia/tarefas/abertas`, mantendo `/ia/tarefas/nova` como alias retrocompatível). Possui dois estados distintos:
   - **`draft` (`1. Aberta · Rascunho`):** Proposta criada por agente, MCP, CLI (sem `--initial-status new`) ou processo futuro, aguardando revisão e confirmação humana. Exibe marcador `Rascunho` na grade e não entra em `attention_total`.
   - **`new` (`1. Aberta`):** Tarefa confirmada pelo operador (via botão **Nova Tarefa** na UI, `POST /confirm-new`, `confirm_dev_task` no MCP ou `dev_tasks.py confirm` no CLI), pronta para iniciar a entrevista.
2. **`2. Entrevista` (`interview`):** Estágio de alinhamento de escopo (`/grill-me`), acessível exclusivamente a partir de `new` (ou via `POST /reopen-interview` a partir de `planned`). Possui fluxo assistido em **3 abas** no `InterviewWorkspaceModal` (`/ia/tarefas/*`):
   - **Terminal TUI *(aba padrão)*:** Embute terminal interativo (`@xterm/xterm`) no modal com tela pré-início para seleção do agente executor (`opencode`, `agy`, `claude`, `codex` ou `hermes`). Dispara `POST /api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/terminal` (RBAC `admin`, auditoria `dev_task.interview_terminal_started`) iniciando sessão PTY efêmera isolada de `/ia/<agente>` (sem marcador ativo no `safety-gate` e sem alterar `task.terminal_session_id`) com prompt inicial `/grill-me` somente leitura; mantém montagem persistente entre abas, executa polling leve (4s) para refletir consolidação via CLI/MCP, exige confirmação ao tentar fechar em estado `working` e permite acionar **Compilar** enviando `terminal_session_id` para consolidar a transcrição ANSI/TUI sanitizada (`get_terminal_session_transcript`) via `POST /interview/compile`.
   - **Chat:** Conversa vinculada à tarefa em `ai_conversations` (`dev_task_id`) com injeção curada de metadados/compilação para economia de tokens e ação explícita **Compilar** (`POST /interview/compile`).
   - **Compilação:** Documento estruturado e editável persistido em `interview_summary` (Objetivo, Contexto, Escopo Inclui/Não inclui, Decisões, Premissas, Perguntas em Aberto, Riscos, Arquivos, Critérios de Aceite, Verificação e Parking Lot), com gerador de rascunho de plano **estritamente a partir da Compilação** (`POST /interview/draft-plan`), curadoria de `execution_prompt`, scorecard de autoavaliação (`POST /self-evaluate`) e promoção explícita pelo operador para `3. Plano`.
3. **`3. Plano` (`planned`):** Contrato completo validado (`plan_markdown`, `target_files`, `acceptance_criteria` e `verification_command`), espelhado automaticamente para `Planos/` no Obsidian. Tarefas-raiz só chegam aqui passando por `2. Entrevista` (subtarefas nascem diretamente em `3. Plano`). O agente encerra o turno neste estágio aguardando `executar XXX-XXX`.
4. **`4. Em Execução` (`in_progress`):** Iniciado apenas via `claim` a partir de `planned` (ou `blocked`/`failed`), criando marcador ativo local para liberar edições no ambiente `dev`.
5. **`5. Homologação` (`review`):** Destino obrigatório do `submit` de Tarefas-Mãe após guardrail código `0`, 100% das subtarefas concluídas e commit em `dev` (`dev_commit_sha`), gerando relatório automático em `Relatórios/` no Obsidian. Na UI, o operador pode **Concluir** ou **Devolver** para `3. Plano`.
6. **`6. Concluída` (`completed`):** Alcançada automaticamente pelo `/atualizar-produção` (`promote-release`, gravando `prod_version`), pelo botão **Concluir** na UI ou diretamente por subagentes ao concluir **Subtarefas** (`parent_task_id`).

---

## 2. Trava Determinística em 3 Camadas

1. **Camada 1 (API / CLI):** `create` de tarefa-raiz aceita apenas `draft` (padrão) ou `new`; `start_interview` aceita apenas `new` (rejeita `draft` orientando confirmar primeiro); `plan` aceita `interview` para fechamento e `planned`/`review`/`blocked` para revisões; `claim` rejeita `draft`, `new` e `interview`; `PATCH` não permite mutação direta de `status`; `submit` exige guardrail `0` + subtarefas 100% concluídas + `dev_commit_sha`. `DELETE` permite `MEMBER` apenas em `draft` e `new`.
2. **Camada 2 (`PreToolUse` `safety-gate.py`):** Bloqueia edição direta em produção e bloqueia edições em `/var/www/dev-softforge.redepronta.com/` sem marcador ativo de tarefa `in_progress` em `/run/user/1001/softforge-active-tasks/`.
3. **Camada 3 (Git Hook `commit-msg`):** Exige código `(XXX-XXX)` ativo em `in_progress` na mensagem de commit.

---

## 3. Uso via Terminal (CLI)

```bash
# Criar em 1. Aberta · Rascunho (draft), confirmar para 1. Aberta (new), iniciar 2. Entrevista e fechar 3. Plano
python3 tools/scripts/dev_tasks.py create --slice "core" --title "Ajustar filtro"
python3 tools/scripts/dev_tasks.py confirm XXX-XXX --author "Operador"
python3 tools/scripts/dev_tasks.py interview XXX-XXX
python3 tools/scripts/dev_tasks.py plan XXX-XXX --plan-file /tmp/plano.md --target-files "apps/api/src/slices/core/service.py" --criteria "Testes aprovados" --verify-cmd "pytest src/slices/storage/tests/ -q"

# Opcional: reabrir 2. Entrevista a partir de 3. Plano preservando o plano
python3 tools/scripts/dev_tasks.py reopen-interview XXX-XXX --reason "Alinhar novo critério"

# Criar subtarefa vinculada à Tarefa-Mãe (nasce direto em 3. Plano)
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
- `list_dev_tasks` (`root_only`, filtros por estágio incluindo `new` e `draft`, slice e prioridade)
- `get_dev_task` (inclui plano, commit, versão e árvore `subtasks`)
- `create_dev_task` (suporta `parent_task_id` e `initial_status` `'draft' | 'new'` para raízes)
- `confirm_dev_task` (`1. Aberta · Rascunho` (`draft`) -> `1. Aberta` (`new`))
- `start_interview_dev_task` (`1. Aberta` (`new`) -> `2. Entrevista` (`interview`))
- `plan_dev_task` (`2. Entrevista` -> `3. Plano`)
- `reopen_interview_dev_task` (`3. Plano` -> `2. Entrevista` preservando plano)
- `claim_dev_task`
- `log_dev_task_progress`
- `submit_dev_task`
- `approve_dev_task`
- `return_dev_task`
- `complete_dev_task`
- `fail_dev_task`
