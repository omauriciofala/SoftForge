"""Ferramentas MCP (Model Context Protocol) da fatia Workspaces."""

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.workspaces.service import (
    get_workspace,
    list_workspace_members,
    list_workspace_slice_configs,
)

SLICE_MCP_META = {
    "slice_id": "workspaces",
    "slice_label": "Workspace & Equipe",
    "category": "core",
    "description": "Inspeção de metadados do Workspace ativo, membros e módulos habilitados.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_workspace_info",
        "description": "Retorna informações gerais do Workspace ativo, contagem de membros e fatias (slices) habilitadas.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {},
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
    """Executa uma tool MCP da fatia workspaces."""
    _ = (arguments, user)
    if tool_name == "get_workspace_info":
        ws = await get_workspace(session, workspace_id)
        members = await list_workspace_members(session, workspace_id)
        slices = await list_workspace_slice_configs(session, workspace_id)
        payload = {
            "id": str(ws.id),
            "name": ws.name,
            "slug": ws.slug,
            "owner_id": str(ws.owner_id),
            "created_at": ws.created_at.isoformat() if ws.created_at else None,
            "members_count": len(members),
            "members": [
                {
                    "user_id": str(m.user_id),
                    "full_name": m.full_name,
                    "email": m.email,
                    "role": m.role.value if hasattr(m.role, "value") else str(m.role),
                    "role_label": m.role_label,
                }
                for m in members
            ],
            "enabled_slices": [s.slice_id for s in slices if s.is_enabled],
        }
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]}

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
