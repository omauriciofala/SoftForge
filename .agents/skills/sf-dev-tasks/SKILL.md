---
name: sf-dev-tasks
description: "Gerencia tarefas autônomas de desenvolvimento criadas e executadas por agentes de IA (com código único XXX-XXX, slice_name, task_type, priority e verificação determinística) via CLI dev_tasks.py e servidor MCP nativo do SoftForge."
---

# SoftForge DevTasks — Fluxo Autônomo de Agentes (`sf-dev-tasks`)

> *"Nunca declare vitória sem verificação automatizada. Nunca misture planejamento com execução."*

**Regra de Domínio Inegociável (`ADR-0025` + `ADR-0011`):** No SoftForge, demandas entram primeiro como **Solicitações** (`/ia/solicitacoes`, `SOL-XXXX`, estilo GitHub Issues, vinculadas a um **Projeto** e com thread de diálogo humano/agente) e convertem-se em **Tarefas** (`/ia/tarefas`, `XXX-XXX`, estilo PR) em duas vias proporcionais ao risco:

- **Via Expressa (`--mode express`):** para bugfixes óbvios, ajustes pontuais e chores pequenos sem migração de banco nem mudança de contrato. Pula `2. Entrevista` e a pausa em `3. Plano` (permite `create --mode express` → `claim` → implementar → `verify` → commit `(XXX-XXX)` → `submit` em `5. Homologação`), mantendo todas as 3 camadas de trava intactas. Se surgir complexidade inesperada, use `dev_tasks.py escalate XXX-XXX --reason "..."` para promover para **Via Completa** (`2. Entrevista`).
- **Via Completa (`--mode full`, padrão):** segue o **Pipeline Canônico de 6 Estágios** (`1. Aberta` com subestado `Rascunho` → `2. Entrevista` → `3. Plano` → `4. Em Execução` → `5. Homologação` → `6. Concluída`) com separação estrita em **2 Momentos** e **Controlador Único em Produção (`softforge-prod-api`)**:

1. **Momento 1 (Definição): `1. Aberta` (`draft` / `new`) → `2. Entrevista` (`interview`) → `3. Plano` (`planned`):**
   - Agentes/MCP/CLI criam tarefa-raiz em `1. Aberta · Rascunho` (`draft`, padrão) aguardando confirmação humana; o modal UI (`Nova Tarefa`) salva direto como confirmada em `1. Aberta` (`new`).
   - Apenas tarefas confirmadas (`new`) iniciam `2. Entrevista` (`interview`); `plan_dev_task` fecha o contrato obrigatório (`plan_markdown`, `target_files`, `acceptance_criteria`, `verification_command`) exclusivamente a partir de `interview` (ou em revisão de `planned`/`review`/`blocked`).
   - O `dev_tasks.py plan` move para `3. Plano` (`planned`) e espelha automaticamente `Planos/YYYY-MM-DD - [XXX-XXX] <Título>.md` na documentação do projeto. Para ajustes no plano após entrevista, `reopen-interview` retorna de `planned` para `interview` preservando o plano.
   - **O turno encerra em `3. Plano`.** É proibido codificar sem o comando explícito `executar XXX-XXX`.
2. **Momento 2 (Execução & Entrega): `4. Em Execução` (`in_progress`) → `5. Homologação` (`review`) → `6. Concluída` (`completed`):**
   - Ao receber `executar XXX-XXX`, o agente executa `dev_tasks.py claim XXX-XXX --agent <agente>` (rejeitado pela API em `draft`, `new` e `interview`), criando `/run/user/1001/softforge-active-tasks/XXX-XXX.json`.
   - Para delegar a subagentes, crie **Subtarefas** com `--parent <XXX-XXX>` (nascem em `3. Plano`; o subagente conclui direto em `6. Concluída` após guardrail).
   - Durante a implementação, valide com `python3 tools/scripts/verify.py --mode smart` (só escopos afetados pelo diff); antes do `submit`, rode o `verify.py` completo.
   - Após guardrail código `0` e `git commit` com `(XXX-XXX)` no ambiente `dev`, envie conforme o `AGENTS.md` §1 (no SoftForge Core, abra o Pull Request como robô) e entregue com `dev_tasks.py submit XXX-XXX --commit <SHA> --summary "..."`. A Tarefa-Mãe vai sempre para `5. Homologação` (`review`) e gera o relatório automático em `Relatórios/`.
   - **Etapas visuais no terminal (2+ passos):** ao iniciar o Momento 2, registre 3 a 7 etapas curtas em PT-BR no rastreador nativo do agente (`agy`→`update_steps`, `claude`→`TodoWrite`/`TaskCreate`+`TaskUpdate`, `codex`→`update_plan`, `opencode`→`todowrite`, `hermes`→`todo`), mantendo 1 `in_progress` por vez; se a tool não estiver disponível, opere em fallback silencioso.
   - A transição `5. Homologação` → `6. Concluída` ocorre via `/sf-atualiza-prod` (`promote-release --commits`, gravando `prod_version`), que **só conclui tarefas com o commit na versão publicada** (as demais continuam em Homologação), ou pelo botão `Concluir` na UI (`/ia/tarefas/homologacao`). Se reprovada, `Devolver` retorna para `3. Plano`.

### Resposta obrigatória no chat após `submit` (Momento 2)

Ao finalizar `dev_tasks.py submit` com sucesso, responda de forma enxuta com metadados de
homologação e o bloco **`### O que foi implementado`** contendo **2 a 5 bullets curtos em
linguagem funcional/de negócio** (sem lista de arquivos, símbolos ou saída de testes — esses
ficam registrados no relatório automático em `Relatórios/` na documentação do projeto):

```markdown
**Entrega em Homologação concluída!**

- **Tarefa:** `<CODIGO>` — `<Título>`
- **Commit:** `<hash>`
- **Pull Request:** `<url>` (SoftForge Core)
- **Homologação:** `https://dev-<dominio>/`

### O que foi implementado
- Resumo funcional curto 1...
- Resumo funcional curto 2...
```

### Menu interativo de próximo passo (mouse/setas)
- Sempre que apresentar opções de escolha ao operador (em entrevistas, classificações ou transições de estágio), prefira o **menu interativo selecionável** do agente (`ask_question` / seletor nativo com mouse/setas) em vez de pedir para digitar letras (`A`, `B`, `C`) no chat (use texto apenas como fallback se o cliente não expuser seletor).
- **Ao fechar `3. Plano`:** abra o menu interativo perguntando se o operador deseja **executar a tarefa agora**, **manter em `3. Plano` e encerrar** ou **revisar o plano** (somente inicie `claim` após escolha explícita de execução).
- **Após `submit` em `5. Homologação`:** logo após o bloco `### O que foi implementado`, abra o menu interativo perguntando se deseja **encerrar a atividade mantendo em Homologação**, **ajustar algo ainda em `dev`** ou **promover para produção (`/sf-atualiza-prod`)**.

---

## 1. Controlador Único & Travas em 3 Camadas

- **Controlador Único (`softforge-prod-api` & `https://sf.redepronta.com/api/v1/mcp`):** `python3 tools/scripts/dev_tasks.py`, o barramento global `tools/bridges/sf-mcp.py` e a ponte PTY (`tools/bridges/sf-pty-bridge.py`) operam exclusivamente contra **Produção** (`softforge-prod-api` / `https://sf.redepronta.com/api/v1/mcp`), sem fallback silencioso para `softforge-dev-api` (`ADR-0012`).
- **Bloqueio Técnico em Desenvolvimento (`HTTP 403`):** `create_dev_task` rejeita com `HTTP 403` qualquer criação fora de `ENVIRONMENT=production` e `TESTING=1` (`pytest`). Use `--env dev` apenas em testes automatizados.
- **Camada 1 (API/CLI):** Raiz cria apenas em `draft`/`new`; `start_interview` exige `new`; `plan` exige `interview` (sem atalho direto de `draft`/`new`); `claim` rejeita `draft`/`new`/`interview`; `PATCH` bloqueia mutação livre de `status`; `submit` exige guardrail `0` + 100% das subtarefas concluídas + `dev_commit_sha`.
- **Camada 2 (gate `PreToolUse` do agente):** Bloqueia edição no clone de desenvolvimento sem marcador ativo `XXX-XXX.json` de tarefa (gerenciado por `dev_tasks.py` e `sf-mcp.py`; caminhos no `AGENTS.local.md`).
- **Camada 3 (Git hook `.git/hooks/commit-msg`):** Exige `(XXX-XXX)` ativo em `in_progress` na mensagem de commit.

---

## 2. Catálogo de Comandos CLI & Tools MCP

```bash
# Solicitações (Issues SOL-XXXX) — diálogo antes de gerar Tarefa
python3 tools/scripts/dev_tasks.py solicitation list --project "rdo"
python3 tools/scripts/dev_tasks.py solicitation get SOL-0001
python3 tools/scripts/dev_tasks.py solicitation create --project "rdo" --title "Título" --body "Contexto" --labels "bug,urgente"
python3 tools/scripts/dev_tasks.py solicitation comment SOL-0001 --content "Análise técnica do agente..."
python3 tools/scripts/dev_tasks.py solicitation convert SOL-0001 --mode express --slice "rdo" --task-type "bugfix"

# Via Expressa (direto para execução) e promoção para Via Completa
python3 tools/scripts/dev_tasks.py create --project "rdo" --mode express --slice "rdo" --task-type "bugfix" --title "Ajuste pontual"
python3 tools/scripts/dev_tasks.py escalate XXX-XXX --reason "Exige migration de banco"

# Momento 1 — Criar rascunho em 1. Aberta, confirmar, iniciar 2. Entrevista e fechar 3. Plano (espelha Planos/ na documentação)
python3 tools/scripts/dev_tasks.py create --slice "dev_tasks" --task-type "feature" --priority "high" --title "Título"
python3 tools/scripts/dev_tasks.py confirm XXX-XXX --author "Operador"
python3 tools/scripts/dev_tasks.py interview XXX-XXX
python3 tools/scripts/dev_tasks.py plan XXX-XXX --plan-file /tmp/plano.md --target-files "a.py,b.tsx" --criteria "Critério 1,Critério 2" --verify-cmd "./tools/sf-cli/target/release/sf audit-design"
python3 tools/scripts/dev_tasks.py consolidate --sources "AAA-111,BBB-222" --title "Título consolidado" --plan-markdown "..." --target-files "a.py,b.py" --criteria "Critério 1" --verify-cmd "./tools/sf-cli/target/release/sf audit-design && python3 tools/scripts/verify.py"
python3 tools/scripts/dev_tasks.py reopen-interview XXX-XXX --reason "Ajustar requisito na entrevista"

# Subtarefas enxutas para subagentes (nascem em 3. Plano)
python3 tools/scripts/dev_tasks.py create --parent XXX-XXX --title "Subtarefa backend" --target-files "a.py" --criteria "Teste ok" --verify-cmd "pytest ..." --agent "subagente-1"

# Momento 2 — Assumir, registrar notas e entregar após guardrail + commit em dev
python3 tools/scripts/dev_tasks.py claim XXX-XXX --agent "antigravity"
python3 tools/scripts/dev_tasks.py note XXX-XXX --content "Progresso" --author "antigravity"
python3 tools/scripts/dev_tasks.py submit XXX-XXX --commit HEAD --summary "Resumo da entrega"

# Homologação e Promoção para Produção
python3 tools/scripts/dev_tasks.py approve XXX-XXX --version v1.1.18
python3 tools/scripts/dev_tasks.py return XXX-XXX --reason "Ajustar detalhe X"
# Sem --commits, conclui TODAS as tarefas em homologação do domínio
python3 tools/scripts/dev_tasks.py promote-release --domain sf.redepronta.com --version v1.1.18 --commits <sha1>,<sha2>
```

Tools MCP equivalentes em `/api/v1/mcp` e `dev_tasks.py mcp`: `list_solicitations`, `get_solicitation`, `create_solicitation`, `comment_solicitation`, `convert_solicitation_to_task`, `escalate_dev_task`, `list_dev_tasks`, `get_dev_task`, `create_dev_task`, `confirm_dev_task`, `start_interview_dev_task`, `plan_dev_task`, `consolidate_dev_tasks`, `reopen_interview_dev_task`, `claim_dev_task`, `log_dev_task_progress`, `submit_dev_task`, `approve_dev_task`, `return_dev_task`, `complete_dev_task`, `fail_dev_task`.
