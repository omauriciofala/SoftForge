"""Ferramentas MCP (Model Context Protocol) da fatia Projetos (Projects)."""

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.projects.schemas import ProjectCreate, ProjectUpdate
from src.slices.projects.service import (
    create_project,
    get_project,
    list_project_tasks,
    list_projects,
    update_project,
)

SLICE_MCP_META = {
    "slice_id": "projects",
    "slice_label": "Projetos",
    "category": "addon",
    "description": "Gestão de projetos, escopos e entregas do workspace.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_projects",
        "description": "Lista os projetos do workspace com busca opcional e filtro de arquivados.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Filtro opcional por nome do projeto"},
                "include_archived": {
                    "type": "boolean",
                    "default": False,
                    "description": "Incluir projetos arquivados",
                },
                "limit": {"type": "integer", "default": 20, "description": "Limite de registros"},
            },
        },
    },
    {
        "name": "get_project",
        "description": "Obtém os detalhes de um projeto e suas tarefas vinculadas pelo UUID.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "UUID do projeto"},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "create_project",
        "description": "Cria um novo projeto no workspace.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nome do projeto"},
                "description": {"type": "string", "description": "Descrição ou escopo do projeto"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "update_project",
        "description": "Atualiza o nome, descrição ou status de arquivamento de um projeto existente.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "UUID do projeto"},
                "name": {"type": "string", "description": "Novo nome do projeto"},
                "description": {"type": "string", "description": "Nova descrição do projeto"},
                "is_archived": {"type": "boolean", "description": "Arquivar ou desarquivar projeto"},
            },
            "required": ["project_id"],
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
    """Executa uma tool MCP da fatia projects."""
    if tool_name == "list_projects":
        res = await list_projects(
            session=session,
            workspace_id=workspace_id,
            search=arguments.get("search"),
            include_archived=bool(arguments.get("include_archived", False)),
            limit=int(arguments.get("limit", 20)),
        )
        return {"content": [{"type": "text", "text": json.dumps(res.model_dump(mode="json"), indent=2)}]}

    if tool_name == "get_project":
        proj_id = uuid.UUID(str(arguments["project_id"]))
        proj = await get_project(session, workspace_id, proj_id)
        tasks = await list_project_tasks(session, proj_id)
        payload = proj.model_dump(mode="json")
        payload["tasks"] = [t.model_dump(mode="json") for t in tasks]
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]}

    if tool_name == "create_project":
        user_id = getattr(user, "id", None)
        if not user_id:
            return {
                "content": [{"type": "text", "text": "Usuário autenticado obrigatório para criar projeto."}],
                "isError": True,
            }
        req = ProjectCreate(
            name=str(arguments["name"]).strip(),
            description=arguments.get("description"),
        )
        proj = await create_project(session, workspace_id, user_id, req)
        await session.commit()
        return {"content": [{"type": "text", "text": json.dumps(proj.model_dump(mode="json"), indent=2)}]}

    if tool_name == "update_project":
        proj_id = uuid.UUID(str(arguments["project_id"]))
        upd_req = ProjectUpdate(
            name=arguments.get("name"),
            description=arguments.get("description"),
            is_archived=arguments.get("is_archived"),
        )
        proj = await update_project(session, workspace_id, proj_id, upd_req)
        await session.commit()
        return {"content": [{"type": "text", "text": json.dumps(proj.model_dump(mode="json"), indent=2)}]}

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
