# SoftForge — Master Agent Guidelines (`AGENTS.md`)
> **Instruções Mestras para Agentes Autônomos de IA**  
> *Leia este documento antes de planejar ou alterar qualquer arquivo neste repositório.*  
> **Fonte única da verdade para todos os agentes** (Claude Code, Codex, OpenCode, Antigravity, Hermes, Cursor e Copilot). `CLAUDE.md` e `.github/copilot-instructions.md` apenas apontam para cá: regra nova entra aqui ou em `.agents/`, nunca neles.

---

## 1. Princípios Inegociáveis e Governança

> **Ambiente local:** se existir `AGENTS.local.md` na raiz (fora do Git), leia-o **antes** deste documento. Ele descreve caminhos, servidor e integrações do host, e prevalece em caso de conflito.

1. **Fluxo `Dev-First + Git Clean + /sf-atualiza-prod` (`master` Única + Tag-Raiz `vX.Y` — Core e Satélites 2ª Geração):**
   - No **SoftForge Core e em todos os satélites 2ª geração (`deploy/satellites.json`)**, existe uma única branch Git chamada **`master`**. Todo desenvolvimento ocorre exclusivamente nos clones de desenvolvimento (`<DEV_DIR>`, branch `master`, sem gerar tags de dev). Não crie nem envie para `dev` ou `main`.
   - **Envio por Pull Request (SoftForge Core):** a `master` é protegida e recusa push direto, inclusive do mantenedor. Crie uma branch temporária a partir da `master` atualizada, faça o commit, envie e abra o PR contra `master`. **Só o mantenedor faz o merge**, com os testes `api` e `web` verdes: o merge dele é a aprovação. Use *merge commit*, nunca *squash* ou *rebase*: a tarefa guarda o SHA do commit. Depois do merge, volte para `master` e rode `git pull --ff-only`.
   - **Identidade do agente (SoftForge Core):** cada agente tem o próprio robô no GitHub (Claude: `claudio-dev-sf[bot]`). Envie e abra o PR somente com o seu e informe na descrição qual agente fez o trabalho. **NUNCA** use o robô de outro agente. **NUNCA** use a chave SSH, o token ou a conta do mantenedor. Sem a credencial do robô no host, pare e avise.
   - **Satélites:** enquanto não tiverem proteção e robô próprios, seguem com `git push origin master` e a credencial já configurada no host.
   - **`Git Clean`:** ao concluir, nada fica sem commit nem sem envio, com `git status` limpo.
   - **NUNCA** edite o diretório de produção (`<PROD_DIR>`) diretamente. Produção opera em checkout *detached* estrito da **tag-raiz vigente (`vX.Y`, ex.: `v2.0` ou `v1.0`)**, onde **`1 tag no GitHub = 1 GitHub Release`**.
   - A promoção ocorre exclusivamente via **`/sf-atualiza-prod`** (`scripts/sf-atualiza-prod.sh`): busca a `master` no GitHub, sem ler pasta de desenvolvimento, avança a tag-raiz vigente e sua GitHub Release para o commit homologado de `master`, faz checkout estrito da tag em produção (compilando `dist/` a partir do commit exato da tag nos satélites SPA) e incrementa apenas a versão interna (`APP_VERSION` em `.env.prod` / `DevTasks`: `v2.0.1`, `v2.0.2`... sem criar tags `vX.Y.z` no GitHub). Quando uma nova tag-raiz manual (`v2.1`) for criada, a contagem reinicia em `v2.1.1`.
2. **Metodologia `Solicitação (Issue) → Tarefa (PR)`, Via Expressa vs. Via Completa e Controlador Único (`ADR-0025` + `ADR-0011`):**
   - `tools/scripts/dev_tasks.py` opera por padrão contra o Controlador Único em produção (usando `--env dev` apenas em testes automatizados) e resolve `--commit HEAD` contra o repositório da tarefa (monorepo ou satélite listado em `deploy/satellites.json`).
   - **Porta de entrada (`/ia/solicitacoes` — `SOL-XXXX`):** demandas nascem como **Solicitações** estilo GitHub Issues vinculadas obrigatoriamente a um **Projeto** (`projects`), com etiquetas leves e thread própria (`human`/`agent`/`system`) para construir contexto e objetivo antes de gerar código. Uma Solicitação pode originar `1:N` Tarefas e fecha automaticamente quando 100% delas forem concluídas em produção.
   - **Proporcionalidade nas Tarefas (`/ia/tarefas` — `XXX-XXX`) com trava determinística (API/CLI + gate de ferramentas do agente + `.git/hooks/commit-msg`):**
     - **Via Expressa (`--mode express`):** para escopos pequenos, óbvios e sem migração de banco ou quebra de contrato. Pula `2. Entrevista` e a pausa em `3. Plano`: `create --mode express` → `claim` → implementar → `verify` → commit `(XXX-XXX)` → `submit` em `5. Homologação`. Se surgir complexidade inesperada, promova com `dev_tasks.py escalate <codigo> --reason "..."` para a **Via Completa**.
     - **Via Completa (`--mode full`, padrão):** segue estritamente os dois momentos:
       1. **Momento 1 (Definição):** `create` (`1. Aberta · Rascunho` / `draft` para agentes, CLI e MCP; `1. Aberta` / `new` quando criada pelo humano na UI) → `confirm` → `interview` (`2. Entrevista`) → `plan` (`3. Plano`, exigindo `plan_markdown`, `target_files`, `acceptance_criteria` e `verification_command`). **Encerre o turno em `3. Plano` sem editar código.**
       2. **Momento 2 (Execução — após `executar XXX-XXX`):**
          ```bash
          python3 tools/scripts/dev_tasks.py claim <codigo> --agent "<agente>"
          # ... implementar (ou delegar com --parent <codigo>) + verificar guardrails + git commit "(<codigo>)" ...
          python3 tools/scripts/dev_tasks.py submit <codigo> --commit HEAD --summary "<resumo da entrega>"
          ```
          *(Tarefas-raiz vão sempre para `5. Homologação` (`review`); apenas subtarefas encerram direto em `6. Concluída` via guardrail.)*
        - **Etapas visuais no terminal (tarefas com 2+ passos):** organize 3 a 7 etapas curtas em PT-BR no rastreador nativo do agente, com apenas 1 etapa `in_progress` por vez e fallback silencioso se a ferramenta não existir.
        - **Escolhas por menu interativo:** prefira o seletor nativo do agente em vez de pedir que o operador digite letras. Ao fechar um plano em **`3. Plano`** e ao concluir uma entrega em **`5. Homologação`**, pergunte o próximo passo por menu.
        - **Resumo funcional no chat (`### O que foi implementado`):** ao concluir entregas (`submit`, template em `.agents/skills/sf-dev-tasks/SKILL.md`) e ao promover (`/sf-atualiza-prod`, template em `.agents/skills/sf-atualiza-prod/SKILL.md`), responda com metadados enxutos e **2 a 5 bullets curtos em linguagem funcional**, sem lista de arquivos ou detalhes internos de código.
3. **Documentação de Projeto:**
   - Mantenha `Ficha-Tecnica.md`, `Glossario.md` (Linguagem Ubíqua), `ADRs/`, `Planos/`, `Relatórios/` e `Change-log.md` na pasta de documentação do projeto indicada no `AGENTS.local.md`.
4. **Princípios Karpathy + Verificação Determinística (`verify.py` / `sf audit-design`):**
   - Pense antes de codificar, prefira módulos profundos com interfaces simples (*Deep Modules*), faça mudanças cirúrgicas e **NUNCA declare vitória sem 100% de aprovação nos guardrails**:
     ```bash
     ./tools/sf-cli/target/release/sf audit-design
     python3 tools/scripts/verify.py
     ```

### 1.1 Regras e Skills Locais (`.agents/`)
- **Regras detalhadas (`.agents/rules/`):** complementam este documento por tema. Leia a do tema antes de alterar; em conflito, prevalece o `AGENTS.md`.
- **Locais deste repositório (`10 sf-*`):** `sf-seguranca-api`, `sf-dev-tasks`, `sf-observa`, `sf-postgres`, `sf-pytest`, `sf-design-system`, `sf-react-vite`, `sf-tanstack-query`, `sf-atualiza-prod`, `sf-docs-release`.
- **Skills Hub (`/ia/skills`):** skills adicionais podem ser carregadas sob demanda pelo MCP do próprio SoftForge (`get_skill` / `search_skills`).

---

## 2. Invariantes Arquiteturais do SoftForge (Modo Boilerplate Modular)

1. **Vertical Slice Architecture & Autodiscovery Total (*Deletion Test*):**
   - NUNCA crie camadas horizontais genéricas. Todo domínio reside em `apps/api/src/slices/<feature>/` contendo `schemas.py`, `models.py`, `service.py`, `router.py`, opcionalmente `mcp.py` e `tests/test_<feature>_slice.py`.
   - No backend, rotas, models e tools MCP são descobertos automaticamente por `src/core/discovery.py` e `src/slices/mcp/service.py`.
   - No frontend (`apps/web/src/features/<feature>/`), cada fatia é descoberta automaticamente sem editar `DashboardLayout.tsx` nem `components/ui/`:
     - **`meta.ts`:** Declara `export const FEATURE_META` (e `subNav` opcional para `<SecondarySidebar />`), lido sincronamente por `registry.tsx`.
     - **`*View.tsx`:** Reexporta `export { FEATURE_META } from "./meta";` e expõe a View carregada sob demanda (`React.lazy`) por `registry.tsx`.
     - **`settings.tsx` *(opcional)*:** Exporta `SLICE_SETTINGS` (`SliceSettingsContribution`), descoberto automaticamente por `features/settings-registry.ts` para o `<SliceSettingsDrawer />`.
     - **`*Api.ts` *(opcional)*:** Cliente HTTP tipado da fatia sobre `@/lib/api-client` consumido com TanStack Query (sem código gerado Orval).
2. **Fábrica de Projetos (Fork Independente + *Deletion Test* — `ADR-0007`):**
   - Novos projetos são gerados a partir do SoftForge via `tools/scripts/create-softforge-project.sh <dominio> [--keep <slices> | --keep-apps <apps> | --minimal]`.
   - O utilitário `python3 tools/scripts/prune_slices.py` preserva as 13 fatias de Núcleo (`CORE_SLICES`, ver §2.1), poda os add-ons não utilizados (backend + `features/<slice>/`) e consolida uma `0001_initial_baseline.py` limpa.
   - **Framework × Produto:** no SoftForge, use `src/slices/` + `alembic/versions/`. Em um repositório de produto, use `src/app_slices/` (`slice_scaffold.py --app`) + `alembic/versions_app/` (`migrate.py makemigrations ... --app`) e nunca edite os caminhos do framework. Aplique sempre com `alembic upgrade heads`.
3. **OpenAPI 3.1 + Separação Rígida DTO × ORM:**
   - Schemas Pydantic v2 (`schemas.py`) definem o contrato público; modelos SQLAlchemy 2.0 (`models.py`) herdam de `src.core.database.Base`.
   - Sempre atualize o contrato com `python tools/scripts/export_openapi.py`.
4. **Multi-Tenancy (`workspace_id`) e RBAC:**
   - Todo recurso de negócio pertence a um `workspace_id` e exige `require_workspace_role(...)` nas rotas.
5. **Acervo Persistente em `/var/repo/`:**
   - Arquivos binários, uploads, sessões de WhatsApp e backups residem fora do código, em `REPO_ROOT/<dominio>/`, por padrão `/var/repo/<dominio>/` (montado nos containers; caminhos do host no `AGENTS.local.md`).
6. **Contrato de Banco (`Postgres + Alembic` em Runtime & Sandbox nos Testes):**
   - O runtime exige PostgreSQL + migrações Alembic (`create_all` é proibido fora de `TESTING=1`). O guardrail local (`verify.py`) executa a suíte de backend em PostgreSQL 16 + `pgvector` (`softforge_sandbox_test` provisionado por `docker/dev.sh up`), mantendo `--test-db sqlite` apenas como fallback explícito rápido.
7. **App `Design` Multi-Sistema (`/d/sf-design` e `/d/suico-design`):**
   - Enquanto `/temas` é o painel onde o operador do tenant configura White-Labeling (cores e `border-radius`), o App dedicado `Design` (`slug: "d"`) reúne os catálogos visuais oficiais:
     - **`/d/sf-design` ([`DESIGN.md`](DESIGN.md)):** Padrão Tabler da plataforma SoftForge (`<PageHeader />` e `<ListingHeader />` com `border-b pb-4` sem Card encaixotado, `<ListingFilters />`, `<DataTableCard />`, `<ClearableInput />`, `<MaskedInput />` `DD/MM/AAAA`, `<SearchableSelect />`, `<Switch />`, `<ActionMenu />` Kebab 28x28 com ícone+label, ícones `@tabler/icons-react` e proibição de Badges decorativos, validados estaticamente por `sf audit-design`).
     - **`/d/suico-design` ([`SWISS_DESIGN.md`](SWISS_DESIGN.md)):** Design Suíço monocromático `stone` (modos claro e escuro opcionais, `IBM Plex Sans` e `IBM Plex Mono`, grid 12 colunas e fotografia como único ponto de cor) para frontends independentes de 2ª geração.
8. **SoftForge 2ª Geração (Backend Headless + Frontends Satélites Independentes):**
   - Produtos dedicados possuem repositório SPA próprio servido pelo Nginx, consomem a API headless do SoftForge (`apps/api/src/slices/<produto>`) via roteamento `/api` no proxy reverso e são declarados em `deploy/satellites.json` para governança unificada (`DevTasks`, gate de ferramentas do agente, `.git/hooks/commit-msg`) e promoção coordenada via `/sf-atualiza-prod`, mantendo em `apps/web` apenas os módulos internos e de moderação SaaS da equipe SoftForge em `sf-design`.

### 2.1 Mapa das Fatias do Backend (`apps/api/src/slices/`)

**Núcleo** = preservadas por `prune_slices.py` (`CORE_SLICES`, fonte oficial). **Opcional** = add-ons podáveis em projetos derivados.

| Fatia | Tipo | Responsabilidade |
| :--- | :--- | :--- |
| `auth` | Núcleo | Autenticação e sessão |
| `workspaces` | Núcleo | Tenants, membros e RBAC |
| `pessoas` | Núcleo | Cadastro único PF/PJ (clientes, fornecedores, colaboradores, grupos) |
| `profile` | Núcleo | Minha Conta e perfil social |
| `brasilapi` | Núcleo | Consultas públicas brasileiras (CNPJ, CEP) |
| `audit` | Núcleo | Trilha de auditoria |
| `storage` | Núcleo | Hub único de arquivos (`ARQ-XXXX`) |
| `notifications` | Núcleo | Notificações |
| `apikeys` | Núcleo | API Keys e tokens M2M |
| `webhooks` | Núcleo | Webhooks de saída |
| `themes` | Núcleo | Temas e White-Labeling |
| `feature_flags` | Núcleo | Feature flags por tenant |
| `mcp` | Núcleo | Servidor MCP unificado |
| `ai_assistants` | Opcional | Assistentes de IA e biblioteca de prompts |
| `ai_chat` | Opcional | Chat de IA |
| `ai_providers` | Opcional | Provedores de IA, roteamento e telemetria |
| `billing` | Opcional | Cobrança |
| `design_studio` | Opcional | Modo Design e Estúdio Visual `/d/*` |
| `dev_tasks` | Opcional | Pipeline de tarefas dos agentes (`/ia/tarefas`) |
| `docs` | Opcional | App Docs e Manual do Desenvolvedor |
| `financas` | Opcional | Fluxo de caixa, contas a pagar e receber, DRE |
| `knowledge` | Opcional | Base de conhecimento e RAG (`pgvector`) |
| `projects` | Opcional | Projetos e tarefas (fatia de exemplo) |
| `skills` | Opcional | Skills Hub (`/ia/skills`) |
| `suprimentos` | Opcional | Estoque, almoxarifado e inventário |
| `terminal` | Opcional | Terminal PTY multi-sessão |
| `tickets` | Opcional | Chamados, backoffice e campo (inclui Obras em `/tkt/obras`) |
| `toolbox` | Opcional | Utilitários operacionais |
| `webmail` | Opcional | App E-mail (Stalwart JMAP) |
| `whatsapp` | Opcional | API WhatsApp `/api/wa/*` |
| `carroz` | Satélite | Catálogo automotivo, estoque, FIPE e propostas |
| `conversa` | Satélite | Atendimento omnichannel, inbox, grupos e funil CRM |
| `legendarios` | Satélite | Eventos, inscrições, presença e equipes |
| `rdo` | Satélite | Gestão de obras e Relatório Diário de Obra |

---

## 3. Workflow Determinístico para Novas Fatias Verticais

1. **Scaffold da Fatia:**
   ```bash
   python tools/scripts/slice_scaffold.py --name <nome_da_fatia>
   ```
2. **Modelos, Schemas, Service e Router:** Implemente na pasta `apps/api/src/slices/<nome_da_fatia>/` e gere a migração Alembic:
   ```bash
   python tools/scripts/migrate.py makemigrations "add <nome_da_fatia>"
   ```
3. **Frontend Feature (`meta.ts` + `*View.tsx` + `settings.tsx` opcional):**
   - Crie `apps/web/src/features/<nome_da_fatia>/meta.ts` com `export const FEATURE_META` (`slug`, `label`, `icon`, `subNav` opcional) e `<Nome>View.tsx` reexportando `export { FEATURE_META } from "./meta";` (carregada via `React.lazy`). Se a fatia possuir cadastros auxiliares ou parâmetros na engrenagem do Owner, declare-os em `settings.tsx` (`SLICE_SETTINGS`). Siga estritamente `/DESIGN.md`: topo `<PageHeader />` ou `<ListingHeader />` (`border-b pb-4`), componentes de `@/components/ui/`, Tailwind CSS e ícones `@tabler/icons-react`.
4. **Testes, Manual do Desenvolvedor (App `Docs`), OpenAPI e Guardrails:**
   - **Manual de estado permanente em `/developers` (`manual-do-desenvolvedor`):** O portal público (`/developers` + `/llms.txt` + Scalar em `/developers/referencia`, em `apps/api/src/slices/docs/`) reside nativamente no App `Docs` (PostgreSQL + revisão versionada, 100% PT-BR; VitePress e `docs/en/` foram aposentados). Atualize páginas via painel `/doc/manual-dev` ou MCP `upsert_docs_page` **apenas** para: nova fatia vertical, contrato/OpenAPI alterado, arquitetura/deploy/topologia ou UX visível ao usuário final. Refactor interno, CSS, bugfix e performance pertencem apenas ao `Change-log.md` do projeto.
   - **Revisão do manual por release (pós-promoção):** a atualização das páginas afetadas é feita em lote **após** `/sf-atualiza-prod`, pelo subagente `/sf-docs-release` via MCP nativo (`get_docs_page` / `upsert_docs_page` a partir do manifest gerado por `scripts/sf-docs-release.py prepare`). Não é tarefa do desenvolvimento da fatia.
   ```bash
   python3 tools/scripts/export_openapi.py
   python3 tools/scripts/verify.py
   ```

---

## 4. Engenharia Reversa e Migração de Sistemas Existentes com ETL

Ao migrar funcionalidades e dados de sistemas legados para um projeto SoftForge:

1. **Inicializar Quarentena + Especificação + Template ETL + Documentação:**
   ```bash
   python tools/scripts/reverse_engineering.py init --name <sistema> --domain <dominio>
   ```
   Isso gera `staging/<sistema>/EXTRACTION_SPEC.md`, o script `staging/<sistema>/etl_migrate.py` e sincroniza o Plano e o `Glossario.md` na documentação do projeto.
2. **Extração Pura de Funcionalidade e Design System Nativo:**
   - Extraia regras de negócio, modelos conceituais e contratos; NUNCA copie frameworks ou CSS/HTML legados.
3. **Migração Idempotente de Dados Reais (`etl_migrate.py`):**
   - Utilize `legacy_to_uuid(entidade, legacy_id)` (`UUIDv5` determinístico) para converter IDs antigos preservando chaves estrangeiras e vinculando ao `workspace_id` e aos arquivos de `/var/repo/`.
   - Homologue sempre com `--dry-run` antes da carga real em `dev`.
4. **Auditoria de Conformidade:**
   ```bash
   python tools/scripts/reverse_engineering.py audit --slice <nome_da_fatia>
   python tools/scripts/verify.py
   ```
