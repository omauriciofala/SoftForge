# Fatia: Servidor MCP Nativo Auto-Descoberto (`/mcp`)

> **Módulo Nativo:** `apps/api/src/slices/mcp/` + `apps/web/src/features/mcp/McpServerView.tsx`  
> **Transporte Canônico:** JSON-RPC 2.0 Streamable HTTP (`POST /api/v1/mcp`, stateless) e ponte `stdio` (`tools/bridges/sf-mcp.py`)  
> **Autenticação Canônica:** `Authorization: Bearer <CHAVE_API>` (`sf_live_*`) ou JWT Bearer (`X-API-Key` mantido apenas por retrocompatibilidade)

---

## 1. Arquitetura de Auto-Descoberta (`<slice>/mcp.py`) e Protocolo Streamable HTTP

O SoftForge possui um **Servidor Model Context Protocol (MCP) 100% nativo e auto-descoberto**. Qualquer fatia vertical em `apps/api/src/slices/<fatia>/` expõe ferramentas para agentes de IA (**Antigravity `agy`**, **Hermes Agent**, **Claude Code**, **OpenAI Codex CLI**, **OpenCode**, **Muse/Xará**) criando um arquivo `mcp.py` dentro da própria fatia:

```text
apps/api/src/slices/<fatia>/
├── models.py
├── schemas.py
├── service.py
├── router.py
└── mcp.py          # Auto-descoberto em tempo de execução por src/slices/mcp/service.py
```

Não é necessário registrar a tool em nenhuma lista central: `collect_mcp_registry()` em `src/slices/mcp/service.py` varre dinamicamente os módulos descobertos e agrega descritores JSON Schema (`inputSchema`), `annotations` (`readOnlyHint`) e handlers assíncronos.

### Contrato HTTP & Segurança (`POST /api/v1/mcp`)
- **Versões de protocolo aceitas:** `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`.
- **Credencial única:** Quando autenticado com `Authorization: Bearer sf_live_<CHAVE_API>`, o `workspace_id` é derivado automaticamente da chave (`X-Workspace-Id` torna-se opcional e é validado caso informado para impedir cruzamento de workspace).
- **Métodos & Códigos HTTP:** `notifications/initialized` retorna `202`, `ping` responde vazio JSON-RPC, `GET /api/v1/mcp` retorna `405` em formato JSON-RPC, e `DELETE /api/v1/mcp` retorna `204`.
- **Proteções operacionais:** Timeout por execução de tool (`35s`), respostas estruturadas com `structuredContent` + paginação, e redação automática de tokens `sf_live_*` e cabeçalhos `Bearer` nos logs e no Flight Recorder.

---

## 2. Escopos Granulares por Fatia & Preset `Xará (Muse)`

As Chaves de API (`api_keys`) aceitam escopos globais (`read`, `write`) ou granulares por fatia no formato **`<fatia>:read`** e **`<fatia>:write`** validados por `has_mcp_tool_scope` em `src/slices/mcp/service.py`:

- **`Xará (Muse) — Leitura Negócio + DevTasks`:**
  ```json
  [
    "financas:read",
    "conversa:read",
    "pessoas:read",
    "dev_tasks:read",
    "dev_tasks:write"
  ]
  ```
  Permite que agentes externos leiam Finanças, Conversa e Pessoas e gerenciem/acompanhem DevTasks (`create_dev_task`, `list_dev_tasks`, `get_dev_task`, `approve_dev_task`, `return_dev_task`) **sem** conceder acesso de escrita às demais fatias do workspace.

---

## 3. Catálogo de Ferramentas MCP Nativas

| Fatia (`slice`) | Tools MCP | Descrição |
| :--- | :--- | :--- |
| `workspaces` | `get_workspace_info` | Consulta detalhes, slug, membros e contadores do workspace ativo |
| `projects` | `list_projects`, `get_project`, `create_project`, `update_project` | Gestão completa de projetos do workspace |
| `dev_tasks` | `list_dev_tasks`, `get_dev_task`, `create_dev_task`, `confirm_dev_task`, `start_interview_dev_task`, `plan_dev_task`, `consolidate_dev_tasks`, `reopen_interview_dev_task`, `claim_dev_task`, `log_dev_task_progress`, `submit_dev_task`, `approve_dev_task`, `return_dev_task`, `complete_dev_task`, `fail_dev_task`, `escalate_dev_task`, `list_solicitations`, `get_solicitation`, `create_solicitation`, `comment_solicitation`, `convert_solicitation_to_task` | Solicitações (`SOL-XXXX`), Via Expressa e Via Completa, ciclo completo de 6 estágios, `auto_execute` opt-in DEV, fila 1-por-agente, homologação e acompanhamento enriquecido (`structuredContent`) |
| `financas` | `list_financas_entries`, `list_financas_upcoming_due`, `get_financas_cash_flow`, `get_financas_dre_summary`, `list_financas_accounts`, `list_financas_categories`, `list_financas_cost_centers` | Leitura read-only de lançamentos, vencimentos, fluxo de caixa, DRE e cadastros financeiros |
| `conversa` | `list_conversa_threads`, `get_conversa_thread_messages`, `list_conversa_contacts`, `list_conversa_leads`, `get_conversa_summary`, `offer_conversa_voice_call`, `request_conversa_voice_call` | Leitura (`read`) de threads, mensagens, contatos, leads e métricas de atendimento/CRM, além do fluxo determinístico de 2 passos (`write`) para oferta e solicitação assistida de chamada de voz 1:1 após confirmação explícita do cliente |
| `pessoas` | `list_pessoas`, `get_pessoa`, `list_pessoas_groups` | Leitura read-only de cadastro de pessoas, resumo financeiro associado e grupos |
| `knowledge` | `search_knowledge`, `list_knowledge_documents`, `get_knowledge_document`, `ingest_knowledge_document`, `delete_knowledge_document` | Busca semântica RAG (`pgvector` HNSW) e ingestão de documentos na Base de Conhecimento |
| `storage` | `get_storage_file_by_code`, `list_storage_explorer`, `create_storage_folder`, `read_storage_text_file`, `write_storage_text_file`, `create_storage_share_link` | Operação completa do App `Arquivos`, resolução direta por código curto **`ARQ-XXXX`** e acesso a `host_file_path` (`/var/repo/...`) |
| `docs` | `list_docs_shelves`, `list_docs_books`, `get_docs_book`, `get_docs_page`, `search_docs`, `upsert_docs_shelf`, `upsert_docs_book`, `upsert_docs_chapter`, `upsert_docs_page`, `delete_docs_page` | Gestão completa do App `Docs` (Estantes, Livros M:N, Capítulos, Páginas Markdown versionadas com histórico de revisões e atualização do `/developers`) |
| `tickets` | `list_tickets`, `get_ticket`, `create_ticket`, `reply_ticket`, `update_ticket_status` | Atendimento, triagem e resposta a chamados e protocolos |
| `design_studio` | `list_design_blueprints`, `get_design_blueprint`, `list_design_blocks` | Leitura dos Blueprints (`BP-XXXX`, com layout e código TSX) e Blocos do Palco Visual |
| `audit` | `list_audit_logs` | Consulta à trilha de auditoria e eventos de segurança do workspace |

---

## 4. Painel Interativo `/mcp` e Chaves Granulares (`/chaves`)

Nas rotas **`/mcp`** (`McpServerView.tsx`) e **`/chaves`** (`ApiKeysView.tsx`), administradores e desenvolvedores dispõem de:
- **Catálogo Ao Vivo por Fatia:** Lista todas as tools descobertas com seus parâmetros JSON Schema, escopo (`read`/`write`) e permissões RBAC.
- **Playground JSON-RPC:** Executa qualquer tool MCP diretamente pelo navegador contra o workspace ativo e exibe o payload de resposta formatado.
- **Gerador de Chaves com Permissão Individual por Fatia:** Seleção individual de `Leitura` vs `Leitura + Escrita` para cada fatia habilitada, além do botão de atalho **`Xará (Muse) — Leitura Negócio + DevTasks`**.
- **Snippets Unificados (`POST /api/v1/mcp` + `Authorization: Bearer`):** Blocos prontos para Antigravity/Hermes (bridge `stdio`), Claude Code CLI, OpenAI Codex CLI, OpenCode CLI, Muse/Xará e cURL HTTP direto.
