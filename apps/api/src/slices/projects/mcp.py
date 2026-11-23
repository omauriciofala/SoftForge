"""Ferramentas MCP (Model Context Protocol) da fatia Projetos (Hub Agêntico)."""

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.projects.schemas import ProjectCreate, ProjectUpdate
from src.slices.projects.service import (
    create_project,
    get_project_by_ref,
    list_projects,
    update_project,
)

SLICE_MCP_META = {
    "slice_id": "projects",
    "slice_label": "Projetos (Hub Agêntico)",
    "category": "addon",
    "description": "Hub de Contexto de Código e Produto (caminhos DEV/PROD, domínio, stack, Obsidian e vínculo com DevTasks).",
}

_KIND_ENUM = ["product", "project", "infra", "library"]
_STATUS_ENUM = ["active", "paused", "maintenance", "archived"]

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_projects",
        "description": "Lista os projetos do Hub Agêntico no workspace com busca e filtros por tipo/status.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Filtro por nome, slug, domínio ou stack"},
                "kind": {"type": "string", "enum": _KIND_ENUM, "description": "Tipo do projeto"},
                "status": {"type": "string", "enum": _STATUS_ENUM, "description": "Status do ciclo de vida"},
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
        "description": "Obtém o contexto técnico completo de um projeto (UUID ou slug) e suas DevTasks vinculadas.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "UUID, slug ou domínio do projeto"},
                "slug": {"type": "string", "description": "Alias opcional para buscar pelo slug do projeto"},
            },
        },
    },
    {
        "name": "create_project",
        "description": "Cria um novo projeto no Hub Agêntico (/ia/projetos).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nome do projeto"},
                "slug": {"type": "string", "description": "Slug único opcional (auto-gerado se omitido)"},
                "kind": {"type": "string", "enum": _KIND_ENUM, "default": "project"},
                "status": {"type": "string", "enum": _STATUS_ENUM, "default": "active"},
                "description": {"type": "string", "description": "Descrição ou escopo técnico"},
                "domain": {"type": "string", "description": "Domínio canônico (casa com domain_target)"},
                "dev_path": {"type": "string", "description": "Diretório absoluto DEV no servidor"},
                "prod_path": {"type": "string", "description": "Diretório de produção (referência somente leitura)"},
                "git_repo_url": {"type": "string", "description": "URL do repositório Git"},
                "stack": {"type": "string", "description": "Stack tecnológica"},
                "obsidian_path": {"type": "string", "description": "Caminho no Obsidian"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "update_project",
        "description": "Atualiza contexto, caminhos, stack, slug ou status de um projeto existente (UUID ou slug).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "UUID ou slug do projeto"},
                "name": {"type": "string", "description": "Novo nome do projeto"},
                "slug": {"type": "string", "description": "Novo slug único"},
                "kind": {"type": "string", "enum": _KIND_ENUM},
                "status": {"type": "string", "enum": _STATUS_ENUM},
                "description": {"type": "string", "description": "Nova descrição"},
                "domain": {"type": "string"},
                "dev_path": {"type": "string"},
                "prod_path": {"type": "string"},
                "git_repo_url": {"type": "string"},
                "stack": {"type": "string"},
                "obsidian_path": {"type": "string"},
                "is_archived": {"type": "boolean", "description": "Arquivar ou reativar projeto"},
            },
            "required": ["project_id"],
        },
    },
]


async def _fetch_linked_dev_tasks_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    project_domain: str | None,
) -> list[dict[str, Any]]:
    try:
        from sqlalchemy import func, or_, select

        from src.slices.dev_tasks.models import DevTask
    except ImportError:
        return []

    conditions = [DevTask.project_id == project_id]
    if project_domain and project_domain.strip():
        conditions.append(
            (DevTask.project_id.is_(None))
            & (func.lower(DevTask.domain_target) == project_domain.strip().lower())
        )
    stmt = (
        select(DevTask)
        .where(
            DevTask.workspace_id == workspace_id,
            DevTask.parent_task_id.is_(None),
            or_(*conditions),
        )
        .order_by(DevTask.task_number.desc(), DevTask.created_at.desc())
        .limit(20)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [
        {
            "id": str(t.id),
            "code": t.code,
            "title": t.title,
            "status": t.status,
            "priority": t.priority,
            "slice_name": t.slice_name,
            "domain_target": t.domain_target,
        }
        for t in rows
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
            kind=arguments.get("kind"),
            status=arguments.get("status"),
            include_archived=bool(arguments.get("include_archived", False)),
            limit=int(arguments.get("limit", 20)),
        )
        return {"content": [{"type": "text", "text": json.dumps(res.model_dump(mode="json"), indent=2)}]}

    if tool_name == "get_project":
        ref = arguments.get("project_id") or arguments.get("slug") or ""
        if not str(ref).strip():
            return {
                "content": [{"type": "text", "text": "Informe project_id (UUID ou slug) do projeto."}],
                "isError": True,
            }
        proj = await get_project_by_ref(session, workspace_id, str(ref))
        dev_tasks = await _fetch_linked_dev_tasks_summary(
            session, workspace_id, proj.id, proj.domain
        )
        payload = proj.model_dump(mode="json")
        payload["dev_tasks"] = dev_tasks
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]}

    if tool_name == "create_project":
        user_id = getattr(user, "id", None)
        if not user_id:
            return {
                "content": [{"type": "text", "text": "Usuário autenticado obrigatório para criar projeto."}],
                "isError": True,
            }
        req_kwargs: dict[str, Any] = {
            "name": str(arguments["name"]).strip(),
            "description": arguments.get("description"),
        }
        for field in (
            "slug",
            "kind",
            "status",
            "domain",
            "dev_path",
            "prod_path",
            "git_repo_url",
            "stack",
            "obsidian_path",
        ):
            if field in arguments and arguments[field] is not None:
                req_kwargs[field] = arguments[field]
        req = ProjectCreate(**req_kwargs)
        proj = await create_project(session, workspace_id, user_id, req)
        await session.commit()
        return {"content": [{"type": "text", "text": json.dumps(proj.model_dump(mode="json"), indent=2)}]}

    if tool_name == "update_project":
        ref = str(arguments.get("project_id") or arguments.get("slug") or "").strip()
        upd_kwargs: dict[str, Any] = {}
        for field in (
            "name",
            "slug",
            "kind",
            "status",
            "description",
            "domain",
            "dev_path",
            "prod_path",
            "git_repo_url",
            "stack",
            "obsidian_path",
            "is_archived",
        ):
            if field in arguments:
                upd_kwargs[field] = arguments[field]
        upd_req = ProjectUpdate(**upd_kwargs)
        proj = await update_project(session, workspace_id, ref, upd_req)
        await session.commit()
        return {"content": [{"type": "text", "text": json.dumps(proj.model_dump(mode="json"), indent=2)}]}

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
