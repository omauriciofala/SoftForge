# 27. Slice: Auto-Discovered Native MCP Server (`/mcp`)

> **Native Module:** `apps/api/src/slices/mcp/` + `apps/web/src/features/mcp/McpView.tsx`  
> **Transport:** Streamable HTTP JSON-RPC 2.0 (`POST /api/v1/workspaces/{id}/mcp/rpc`) and `stdio` bridge  
> **Authentication:** Personal Access Token (`sf_live_*`) or JWT Bearer

---

## 1. Auto-Discovery Architecture (`<slice>/mcp.py`)

SoftForge includes a 100% native, auto-discovered **Model Context Protocol (MCP) Server**. Any vertical slice in `apps/api/src/slices/<slice>/` can expose tools to AI agents (**Antigravity `agy`**, **Hermes Agent**, **Claude Code**, **Cursor**) simply by defining an `mcp.py` module inside the slice directory.

## 2. Built-in MCP Tool Catalog (24+ Tools)

- **Workspaces & Projects:** `get_workspace_info`, `list_projects`, `get_project`, `create_project`, `update_project`
- **DevTasks (AI Engineering):** `list_dev_tasks`, `get_dev_task`, `create_dev_task`, `claim_dev_task`, `log_dev_task_progress`, `complete_dev_task`, `fail_dev_task`
- **Knowledge Base (pgvector RAG):** `search_knowledge`, `list_knowledge_documents`, `get_knowledge_document`, `ingest_knowledge_document`, `delete_knowledge_document`
- **Storage & `Arquivos` App (`ARQ-XXXX`):** `get_storage_file_by_code`, `list_storage_explorer`, `create_storage_folder`, `read_storage_text_file`, `write_storage_text_file`, `create_storage_share_link`
- **Tickets & Audit:** `list_tickets`, `get_ticket`, `create_ticket`, `reply_ticket`, `update_ticket_status`, `list_audit_logs`
