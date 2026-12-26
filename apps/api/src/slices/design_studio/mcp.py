"""Ferramentas MCP da fatia opcional `design_studio` (auto-descoberto por `src/core/discovery.py`)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth.models import User
from src.slices.design_studio.service import (
    list_blocks,
    list_blueprints,
    resolve_blueprint,
    serialize_block_dict,
    serialize_blueprint_dict,
)

SLICE_MCP_META = {
    "slice_id": "design_studio",
    "slice_label": "Design Studio",
    "category": "addon",
    "description": "Consulta Blueprints visuais (BP-XXXX) e Blocos Compostos salvos no Estúdio Visual (/d/sf-design) para implementação orientada a código TSX limpo.",
}

TOOLS_DEFINITIONS = [
    {
        "name": "list_design_blueprints",
        "description": "Lista os Blueprints visuais (BP-XXXX) salvos no Estúdio Visual do workspace atual.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_system": {
                    "type": "string",
                    "description": "Filtro opcional por sistema de design (ex.: sf-design).",
                }
            },
        },
    },
    {
        "name": "get_design_blueprint",
        "description": "Retorna um Blueprint completo (árvore JSON Grid 12 + código TSX limpo) pelo código BP-XXXX ou UUID.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "blueprint_ref": {
                    "type": "string",
                    "description": "Código do Blueprint (ex.: BP-0001) ou UUID.",
                }
            },
            "required": ["blueprint_ref"],
        },
    },
    {
        "name": "list_design_blocks",
        "description": "Lista os Blocos Compostos reutilizáveis salvos no Estúdio Visual do workspace atual.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Filtro opcional de categoria do bloco composto.",
                }
            },
        },
    },
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
) -> dict[str, Any]:
    """Despacha as tools MCP de leitura do Design Studio com isolamento por workspace."""
    _ = user
    if tool_name == "list_design_blueprints":
        design_system = arguments.get("design_system")
        items = await list_blueprints(
            session,
            workspace_id=workspace_id,
            design_system=str(design_system) if design_system else None,
        )
        payload = {
            "total": len(items),
            "blueprints": [serialize_blueprint_dict(bp, include_tsx=False) for bp in items],
        }
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": False,
        }

    if tool_name == "get_design_blueprint":
        ref = str(arguments.get("blueprint_ref") or "").strip()
        if not ref:
            return {
                "content": [{"type": "text", "text": "Parâmetro obrigatório 'blueprint_ref' ausente."}],
                "isError": True,
            }
        bp = await resolve_blueprint(session, workspace_id=workspace_id, blueprint_ref=ref)
        payload = serialize_blueprint_dict(bp, include_tsx=True)
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": False,
        }

    if tool_name == "list_design_blocks":
        category = arguments.get("category")
        blocks = await list_blocks(
            session,
            workspace_id=workspace_id,
            category=str(category) if category else None,
        )
        payload = {
            "total": len(blocks),
            "blocks": [serialize_block_dict(b) for b in blocks],
        }
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": False,
        }

    return {
        "content": [{"type": "text", "text": f"Ferramenta desconhecida em design_studio: {tool_name}"}],
        "isError": True,
    }
