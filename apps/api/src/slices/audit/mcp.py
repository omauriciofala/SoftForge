"""Ferramentas MCP (Model Context Protocol) da fatia Auditoria (Audit Log & Flight Recorder)."""

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.audit.schemas import AuditLogResponse
from src.slices.audit.service import list_audit_logs

SLICE_MCP_META = {
    "slice_id": "audit",
    "slice_label": "Auditoria",
    "category": "core",
    "description": "Consulta à trilha imutável de auditoria operacional do workspace.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_audit_logs",
        "description": "Lista eventos recentes da trilha de auditoria do workspace com filtros por ação ou tipo de recurso.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "Filtro opcional por ação (ex: 'knowledge.document.created')",
                },
                "resource_type": {
                    "type": "string",
                    "description": "Filtro opcional por tipo de recurso (ex: 'knowledge_document', 'project')",
                },
                "page": {"type": "integer", "default": 1},
                "page_size": {"type": "integer", "default": 20},
            },
        },
    },
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP da fatia audit."""
    _ = user
    if tool_name == "list_audit_logs":
        items, total = await list_audit_logs(
            session=session,
            workspace_id=workspace_id,
            action=arguments.get("action"),
            resource_type=arguments.get("resource_type"),
            page=int(arguments.get("page", 1)),
            page_size=int(arguments.get("page_size", 20)),
        )
        payload = [AuditLogResponse.model_validate(i).model_dump(mode="json") for i in items]
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"logs": payload, "total": total}, indent=2),
                }
            ]
        }

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
