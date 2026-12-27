# Fatia: Gestor de Tarefas de Desenvolvimento & Servidor MCP para IA

> **Módulo Nativo:** `apps/api/src/slices/dev_tasks/` (`https://<dominio>/ia/solicitacoes` e `https://<dominio>/ia/tarefas/todas`)  
> **Controlador Único:** `python3 tools/scripts/dev_tasks.py` (aponta por padrão para `softforge-prod-api`, com `--env dev` para testes)  
> **Protocolo MCP:** JSON-RPC 2.0 nativo sobre `stdio` e Streamable HTTP `POST /api/v1/mcp` (`Authorization: Bearer`)  
> **Filosofia:** Solicitação antes da Tarefa (`ADR-0025`) + Separação Definição × Execução (`ADR-0011`) + *Goal-Driven Execution*

---

## 0. Solicitações (`/ia/solicitacoes`) e Vias de Execução

Desde a `v2.0.12`, a demanda pode entrar como **Solicitação** (`SOL-XXXX`), no estilo de uma *issue*: título, descrição, etiquetas, anexos e conversa entre pessoas e agentes. Toda Solicitação pertence a um **Projeto** (obrigatório) e pode gerar uma ou mais Tarefas, que herdam o Projeto.

| Situação | Quando ocorre |
| :--- | :--- |
| `aberta` | Solicitação recém-criada |
| `em_discussao` | Automática ao receber a primeira mensagem |
| `convertida` | Automática ao gerar ou vincular uma Tarefa |
| `fechada` | Automática quando **todas** as Tarefas vinculadas chegam a `6. Concluída`, ou manual |

Cada mudança automática por Tarefa e cada troca manual de situação fica registrada como evento na conversa. As etiquetas iniciais de cada workspace são `bug`, `melhoria`, `ideia`, `duvida` e `urgente`, e outras podem ser criadas.

### Projeto padrão e modal Nova Solicitação (`v2.0.19`)

- **Projeto padrão:** o Painel de Operações da fatia `solicitacoes` (`features/solicitacoes/settings.tsx`) tem o card **Projeto padrão**, editável apenas pelo `owner`. O valor fica em `custom_params.default_project_id` de `GET`/`PUT /api/v1/workspaces/{workspace_id}/slices/solicitacoes/settings` e vale para todo o workspace.
- **Pré-seleção:** ao abrir **Nova Solicitação**, o projeto escolhido é o do filtro ativo; sem filtro, o projeto padrão; sem padrão válido, o primeiro da lista.
- **Ordem e tela cheia:** os projetos aparecem em ordem alfabética (pt-BR) no modal e no filtro, e o modal pode ser expandido para tela cheia com o campo de contexto ocupando a altura disponível.

### Via Expressa e Via Completa (`execution_mode`)

- **Via Completa (`full`, padrão em `create`):** segue os 6 estágios da Seção 1.
- **Via Expressa (`express`, padrão ao converter uma Solicitação):** para correções óbvias e ajustes pontuais, sem migração de banco nem mudança de contrato. O `claim` é aceito diretamente em `1. Aberta` (`draft` ou `new`), sem `2. Entrevista` nem `3. Plano`. Commit com código, guardrail e `5. Homologação` continuam obrigatórios.
- **Promoção (`escalate`):** se o escopo crescer, a Tarefa Expressa passa para Via Completa, volta a `2. Entrevista` e guarda o motivo como nota de decisão. Não se aplica a tarefas concluídas ou canceladas.

### Rotas REST

Base: `/api/v1/workspaces/{workspace_id}/solicitations`. Leitura exige `viewer`; escrita exige `member`. `{ref}` aceita `SOL-XXXX` ou UUID.

| Método | Rota | Uso |
| :--- | :--- | :--- |
| `GET` / `POST` | `/solicitations` | Listar e criar |
| `GET` / `PATCH` | `/solicitations/{ref}` | Detalhar e atualizar |
| `POST` | `/solicitations/{ref}/messages` | Comentar na conversa |
| `POST` | `/solicitations/{ref}/convert-to-task` | Gerar Tarefa |
| `GET` | `/solicitations/counts` | Totais por situação |
| `GET` / `POST` | `/solicitations/labels` | Listar e criar etiquetas |

A promoção de via fica em `POST /api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/escalate`. As respostas de Tarefa incluem `execution_mode` e `solicitation_codes`, e a criação aceita `solicitation_refs`.

---

## 1. Pipeline Canônico de 6 Estágios e Subestado `Rascunho`

A fatia **DevTasks** (`dev_tasks`) orquestra o ciclo completo das tarefas agênticas entre **Gemini**, **Claude**, **Codex**, **OpenCode** e **Hermes** com código alfanumérico único **`XXX-XXX`** sem caracteres ambíguos (`0/O/1/I`):

> **Listagem & Grade (`/ia/tarefas/*`):** As colunas `Tipo` e `Slice` ficam unificadas na coluna **Tipo** (exibindo `Tipo` em fonte mono caixa alta acima da `Slice` secundária abaixo na grade, `TIPO · slice · projeto` nos cards mobile e inline `TIPO • slice` no cabeçalho do Drawer), mantendo filtros independentes na barra superior.

1. **`1. Aberta` (`new` / subestado `draft` — aba `Abertas`):** Porta de entrada do pipeline (`/ia/tarefas/abertas`, mantendo `/ia/tarefas/nova` como alias retrocompatível). Possui dois estados distintos:
   - **`draft` (`1. Aberta · Rascunho`):** Proposta criada por agente, MCP, CLI (sem `--initial-status new`) ou processo futuro, aguardando revisão e confirmação humana. Exibe marcador `Rascunho` na grade e não entra em `attention_total`.
   - **`new` (`1. Aberta`):** Tarefa confirmada pelo operador (via botão **Nova Tarefa** na UI, `POST /confirm-new`, `confirm_dev_task` no MCP ou `dev_tasks.py confirm` no CLI), pronta para iniciar a entrevista.
2. **`2. Entrevista` (`interview`):** Estágio de alinhamento de escopo (`/grill-me`), acessível exclusivamente a partir de `new` (ou via `POST /reopen-interview` a partir de `planned`). Possui fluxo assistido em **3 abas** no `InterviewWorkspaceModal` (`/ia/tarefas/*`):
   - **Terminal TUI *(aba padrão)*:** Embute terminal interativo (`@xterm/xterm`) no modal com tela pré-início para seleção do agente executor (`opencode`, `agy`, `claude`, `codex` ou `hermes`). Dispara `POST /api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/terminal` (RBAC `admin`, auditoria `dev_task.interview_terminal_started`) iniciando sessão PTY efêmera isolada de `/ia/<agente>` (sem marcador ativo no `safety-gate` e sem alterar `task.terminal_session_id`) com prompt inicial `/grill-me` somente leitura; mantém montagem persistente entre abas, executa polling leve (4s) para refletir consolidação via CLI/MCP, exige confirmação ao tentar fechar em estado `working` e permite acionar **Compilar** enviando `terminal_session_id` para consolidar a transcrição ANSI/TUI sanitizada (`get_terminal_session_transcript`) via `POST /interview/compile`.
   - **Chat:** Conversa vinculada à tarefa em `ai_conversations` (`dev_task_id`) com injeção curada de metadados/compilação para economia de tokens e ação explícita **Compilar** (`POST /interview/compile`).
   - **Compilação:** Documento estruturado e editável persistido em `interview_summary` (Objetivo, Contexto, Escopo Inclui/Não inclui, Decisões, Premissas, Perguntas em Aberto, Riscos, Arquivos, Critérios de Aceite, Verificação e Parking Lot), com gerador de rascunho de plano **estritamente a partir da Compilação** (`POST /interview/draft-plan`), curadoria de `execution_prompt`, scorecard de autoavaliação (`POST /self-evaluate`) e promoção explícita pelo operador para `3. Plano`.
3. **`3. Plano` (`planned`):** Contrato completo validado (`plan_markdown`, `target_files`, `acceptance_criteria` e `verification_command`), espelhado automaticamente para `Planos/` no Obsidian. Tarefas-raiz só chegam aqui passando por `2. Entrevista` (subtarefas nascem diretamente em `3. Plano` — ou diretamente na criação com `auto_execute=true` + contrato completo). O agente encerra o turno neste estágio aguardando `executar XXX-XXX`, salvo quando `auto_execute=true` estiver habilitado.
4. **`4. Em Execução` (`in_progress`):** Iniciado apenas via `claim` ou despacho PTY a partir de `planned` (ou `blocked`/`failed`; na Via Expressa, também `draft`/`new`), criando marcador ativo local para liberar edições no ambiente `dev`. Tanto `find_caller_pty_session_info` quanto `claim_dev_task` vinculam a sessão PTY chamadora (e `claim_dev_task` opera de forma idempotente caso a tarefa já tenha entrado em `in_progress` via `auto_execute`). Na UI (`/ia/tarefas/execucao`, `/ia/tarefas/todas`, cabeçalho do Drawer e banner pós-execução), a ação padronizada **Ver Execução** resolve a sessão PTY ativa via `/terminal/sessions`, com fallback abrindo o Drawer e botão **Retomar conversa**.
5. **`5. Homologação` (`review`):** Destino obrigatório do `submit` de Tarefas-Mãe após guardrail código `0`, 100% das subtarefas concluídas e commit registrado (`dev_commit_sha`), gerando relatório automático em `Relatórios/` no Obsidian. Na UI, o operador pode **Concluir** ou **Devolver** para `3. Plano`.
6. **`6. Concluída` (`completed`):** Alcançada automaticamente pelo `/sf-atualiza-prod` (`promote-release`, gravando `prod_version`), pelo botão **Concluir** na UI ou diretamente por subagentes ao concluir **Subtarefas** (`parent_task_id`).

---

## 2. Trava Determinística em 3 Camadas

1. **Camada 1 (API / CLI):** `create` de tarefa-raiz aceita `draft` (padrão) ou `new` (e entra diretamente em `planned` apenas no opt-in `auto_execute=true` com contrato de plano completo); `start_interview` aceita apenas `new`; `plan` aceita `interview` para fechamento e `planned`/`review`/`blocked` para revisões; na Via Completa, `claim` rejeita `draft`, `new` e `interview` (na Via Expressa, aceita `draft` e `new`); `PATCH` não permite mutação direta de `status`; `submit` exige guardrail `0` + subtarefas 100% concluídas + `dev_commit_sha`. `DELETE` permite `MEMBER` apenas em `draft` e `new`.
2. **Camada 2 (`PreToolUse` `safety-gate.py`):** Bloqueia edição direta em produção e bloqueia edições sem marcador ativo de tarefa `in_progress` em `/run/user/<uid>/softforge-active-tasks/`.
3. **Camada 3 (Git Hook `commit-msg`):** Exige código `(XXX-XXX)` ativo em `in_progress` na mensagem de commit.

---

## 3. Despacho Automático Opt-In (`auto_execute`), Fila, Watchdog e Kill Switch

Para fluxos autônomos delegados via MCP (como Xará/Muse), o disparo permanece **opt-in explícito** (`auto_execute: true`, padrão `false`):

- **Fluxo Híbrido em `3. Plano`:**
  - *1 chamada:* `create_dev_task` com `auto_execute: true` e o contrato completo (`plan_markdown`, `target_files`, `acceptance_criteria`, `verification_command`) entra diretamente em `planned` e aciona o despacho automático.
  - *2 etapas:* `create_dev_task` (ou REST) seguido de entrevista e `plan_dev_task` dispara automaticamente ao entrar em `planned` quando `auto_execute=true`.
- **Execução Segura DEV-Only & Validação Real de Binários PTY:**
  - O executor resolve obrigatoriamente um diretório `dev-*` via `resolve_dev_cwd_for_task` (nunca produção).
  - Antes de abrir sessão PTY ou gravar marcador no `safety-gate`, a API valida a disponibilidade real do binário na ponte host `tools/bridges/sf-pty-bridge.py` (`_check_binary_availability`, cobrindo `~/.local/bin` e `~/.opencode/bin`). Caminho PROD ou binário ausente movem a tarefa para `blocked` (`dispatch_status="blocked"`) com `dispatch_error` claro.
- **Fila 1-por-Agente & Idempotência:**
  - Máximo de **1 tarefa ativa por `agent_profile` em cada workspace**. Novas demandas para um perfil ocupado recebem `dispatch_status="queued"` em `planned` e avançam automaticamente ao concluir (`submit_dev_task`), falhar (`fail_dev_task`) ou retomar via kill switch.
  - Quando o agente iniciado automaticamente confirma `claim_dev_task`, a transição é idempotente sem conflito de estado.
- **Watchdog Arq (1 min) & Auditoria:**
  - A tarefa periódica `sweep_auto_dispatch_and_timeouts_task` roda a cada minuto no worker Arq; tarefas cujo `dispatched_at` ultrapassar `auto_execute_timeout_minutes` (padrão `30`, faixa `5..240`) são movidas para `blocked` (`dispatch_status="timed_out"`), têm a sessão PTY encerrada e registram `dev_task.auto_dispatch_timeout` na auditoria.
  - Os atores de origem e disparo ficam registrados em `created_by_actor` e `dispatched_by_actor`.
- **Kill Switch por Workspace e Global:**
  - `GET /api/v1/workspaces/{workspace_id}/dev-tasks/auto-dispatch-settings` e `PUT /api/v1/workspaces/{workspace_id}/dev-tasks/auto-dispatch-settings` (também exposto na UI de `/ia/tarefas/*` para `owner`/`admin` e nas configurações da fatia em `dev_tasks/settings.tsx`).
  - Variável global `SOFTFORGE_AUTO_DISPATCH_ENABLED` no servidor permite bloqueio imediato em nível de infraestrutura.

---

## 4. Uso via Terminal (CLI)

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

# Solicitações: criar, comentar e converter em Tarefa
python3 tools/scripts/dev_tasks.py solicitation list --project "rdo"
python3 tools/scripts/dev_tasks.py solicitation create --project "rdo" --title "Título" --body "Contexto" --labels "bug,urgente"
python3 tools/scripts/dev_tasks.py solicitation comment SOL-0001 --content "Análise técnica"
python3 tools/scripts/dev_tasks.py solicitation convert SOL-0001 --mode express --slice "rdo" --task-type "bugfix"

# Via Expressa direta e promoção para Via Completa
python3 tools/scripts/dev_tasks.py create --project "rdo" --mode express --slice "rdo" --task-type "bugfix" --title "Ajuste pontual"
python3 tools/scripts/dev_tasks.py escalate XXX-XXX --reason "Exige migração de banco"

# Assumir após 'executar XXX-XXX' e entregar após commit em dev
python3 tools/scripts/dev_tasks.py claim XXX-XXX --agent "antigravity"
python3 tools/scripts/dev_tasks.py submit XXX-XXX --commit HEAD --summary "Entrega validada com guardrail."

# Homologação e Promoção em Lote
python3 tools/scripts/dev_tasks.py approve XXX-XXX --version v1.1.48
python3 tools/scripts/dev_tasks.py return XXX-XXX --reason "Ajustar detalhe visual"
python3 tools/scripts/dev_tasks.py promote-release --domain sf.exemplo.com --version v1.1.48
```

---

## 5. Integração com Model Context Protocol (MCP)

Tools nativas expostas em **`POST /api/v1/mcp`** (`Authorization: Bearer <CHAVE_API>`) e `python3 tools/scripts/dev_tasks.py mcp`:
- `list_dev_tasks` (`root_only`, filtros por estágio, slice e prioridade; retorna `structuredContent` enriquecido com `auto_execute`, `dispatch_status`, `dispatched_at`, `dispatch_error`, `created_by_actor`, `dispatched_by_actor`, `dev_commit_sha`, `verification_status` e última nota)
- `get_dev_task` (retorna `structuredContent` completo com plano, estado de despacho, atores, commit, `verification_status`, notas e árvore `subtasks`)
- `create_dev_task` (suporta `parent_task_id`, `initial_status`, `agent_profile`, `auto_execute` e `auto_execute_timeout_minutes`)
- `confirm_dev_task` (`1. Aberta · Rascunho` (`draft`) -> `1. Aberta` (`new`))
- `start_interview_dev_task` (`1. Aberta` (`new`) -> `2. Entrevista` (`interview`))
- `plan_dev_task` (`2. Entrevista` -> `3. Plano`; aceita `agent_profile`, `auto_execute` e `auto_execute_timeout_minutes`)
- `consolidate_dev_tasks`
- `reopen_interview_dev_task` (`3. Plano` -> `2. Entrevista` preservando plano)
- `claim_dev_task`
- `log_dev_task_progress`
- `submit_dev_task`
- `approve_dev_task`
- `return_dev_task`
- `complete_dev_task`
- `fail_dev_task`
- `escalate_dev_task` (Via Expressa -> Via Completa, em `2. Entrevista`)
- `list_solicitations` e `get_solicitation` (leitura; o detalhe traz conversa e Tarefas vinculadas)
- `create_solicitation` (`title` e `project` obrigatórios)
- `comment_solicitation`
- `convert_solicitation_to_task` (`execution_mode` padrão `express`)

Exemplo canônico para disparo autônomo (`auto_execute: true`) via JSON-RPC:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "create_dev_task",
    "arguments": {
      "title": "Título conciso da demanda",
      "instruction": "Descrição detalhada do ajuste em DEV",
      "slice_name": "dev_tasks",
      "agent_profile": "agy",
      "auto_execute": true,
      "auto_execute_timeout_minutes": 30,
      "plan_markdown": "## Plano Técnico\n1. Implementar...\n2. Validar guardrails...",
      "target_files": ["apps/api/src/slices/..."],
      "acceptance_criteria": ["Critério objetivo de aceite"],
      "verification_command": "python3 tools/scripts/verify.py"
    }
  }
}
```

---

## 6. Satélites 2ª Geração, Trava em 3 Camadas e Recibo por HEAD (`v1.1.56`–`v1.1.57`)

- **Manifesto `deploy/satellites.json` e Governança Multi-Repositório:**
  - `tools/scripts/dev_tasks.py` lê `deploy/satellites.json` (`load_satellites()` / `_resolve_task_repo_dir()`) e resolve `--commit HEAD` diretamente no repositório do produto/satélite quando a tarefa pertence exclusivamente a um frontend satélite.
  - **Camada 2 (`safety-gate.py`):** lê o manifesto para proteger os diretórios `prod_path` dos satélites e exigir marcador ativo de `claim` em seus respectivos `dev_path`.
  - **Camada 3 (`.git/hooks/commit-msg`):** instalado nos repositórios satélites, consulta o Controlador Único via `SOFTFORGE_DEV_ROOT/tools/scripts/dev_tasks.py`, exigindo código `XXX-XXX` em status `in_progress`.
- **Recibo de Verificação por Commit `HEAD` Limpo (`submit` sem re-run duplicado):**
  - Quando `tools/scripts/verify.py` conclui com 100% de aprovação em árvore Git limpa (`git status --porcelain == ""`), grava um recibo em `/tmp/softforge-verify-receipts/` vinculado a `commit_sha`, `HEAD^{tree}`, `mode` e `test_db` (validade padrão de 60 minutos).
  - Ao rodar `dev_tasks.py submit` ou `complete`, segmentos `verify.py` compatíveis reaproveitam o recibo automaticamente (`smart` não satisfaz `full`; `sqlite` não satisfaz `--test-db postgres`). Para forçar reexecução integral, utilize `--force-verify`.
