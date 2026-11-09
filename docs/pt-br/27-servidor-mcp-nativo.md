# 27. Fatia: Servidor MCP Nativo Auto-Descoberto (`/mcp`)

> **Módulo Nativo:** `apps/api/src/slices/mcp/` + `apps/web/src/features/mcp/McpView.tsx`  
> **Transporte:** JSON-RPC 2.0 Streamable HTTP (`POST /api/v1/workspaces/{id}/mcp/rpc`) e ponte `stdio` (`scripts/softforge-mcp.py`)  
> **Autenticação:** Personal Access Token (`sf_live_*`) ou JWT Bearer

---

## 1. Arquitetura de Auto-Descoberta (`<slice>/mcp.py`)

O SoftForge possui um **Servidor Model Context Protocol (MCP) 100% nativo e auto-descoberto**. Qualquer fatia vertical em `apps/api/src/slices/<fatia>/` pode expor ferramentas para agentes de IA (**Antigravity `agy`**, **Hermes Agent**, **Claude Code**, **Cursor**) simplesmente criando um arquivo `mcp.py` dentro da própria fatia:

```text
apps/api/src/slices/<fatia>/
├── models.py
├── schemas.py
├── service.py
├── router.py
└── mcp.py          # Auto-descoberto em tempo de execução por src/slices/mcp/registry.py
```

Não é necessário registrar a tool em nenhuma lista central: o `registry.py` da fatia `mcp` varre dinamicamente todos os módulos `src.slices.*.mcp` e agrega seus descritores JSON Schema e handlers assíncronos.

---

## 2. Catálogo de Ferramentas MCP Nativas (24+ Tools)

| Fatia (`slice`) | Tool MCP | Descrição |
| :--- | :--- | :--- |
| `workspaces` | `get_workspace_info` | Consulta detalhes, slug, membros e contadores do workspace ativo |
| `projects` | `list_projects`, `get_project`, `create_project`, `update_project` | Gestão completa de projetos do workspace |
| `dev_tasks` | `list_dev_tasks`, `get_dev_task`, `create_dev_task`, `claim_dev_task`, `log_dev_task_progress`, `complete_dev_task`, `fail_dev_task` | Ciclo completo de tarefas de engenharia assistidas por IA com guardrail de verificação |
| `knowledge` | `search_knowledge`, `list_knowledge_documents`, `get_knowledge_document`, `ingest_knowledge_document`, `delete_knowledge_document` | Busca semântica RAG (`pgvector` HNSW) e ingestão de documentos na Base de Conhecimento |
| `storage` | `get_storage_file_by_code`, `list_storage_explorer`, `create_storage_folder`, `read_storage_text_file`, `write_storage_text_file`, `create_storage_share_link` | Operação completa do App `Arquivos`, resolução direta por código curto **`ARQ-XXXX`** e acesso a `host_file_path` (`/var/repo/...`) |
| `tickets` | `list_tickets`, `get_ticket`, `create_ticket`, `reply_ticket`, `update_ticket_status` | Atendimento, triagem e resposta a chamados e protocolos |
| `audit` | `list_audit_logs` | Consulta à trilha de auditoria e eventos de segurança do workspace |

---

## 3. Painel Interativo `/mcp` no Frontend

Na rota **`/:workspace/mcp`** (`McpView.tsx`), administradores e desenvolvedores dispõem de:
- **Catálogo Ao Vivo por Fatia:** Lista todas as tools descobertas com seus parâmetros JSON Schema e permissões RBAC mínimas.
- **Testador Interativo (Playground JSON-RPC):** Executa qualquer tool MCP diretamente pelo navegador contra o workspace ativo e exibe o payload de resposta formatado.
- **Snippets Prontos de Conexão:** Geração automática do bloco `mcpServers` para Antigravity CLI (`~/.gemini/config/mcp_config.json`), Hermes Agent (`~/.hermes/config.yaml`), Claude Code e Cursor usando chaves PAT (`sf_live_*`).
