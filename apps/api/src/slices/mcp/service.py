"""Serviço e Despachante Central do Servidor MCP (Model Context Protocol) do SoftForge."""

import json
import time
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.discovery import discover_mcp_modules
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.audit.service import log_audit_event
from src.slices.auth.models import User
from src.slices.mcp.schemas import (
    McpCatalogResponse,
    McpSliceCatalogEntry,
    McpToolDescriptor,
    McpToolExecuteResponse,
)
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole, WorkspaceSliceConfig

MCP_SERVER_NAME = "softforge-mcp-server"
MCP_SERVER_VERSION = "1.0.0"
MCP_PROTOCOL_VERSION = "2024-11-05"


def collect_mcp_registry() -> tuple[list[McpSliceCatalogEntry], dict[str, tuple[McpToolDescriptor, Any]]]:
    """Varre automaticamente todos os módulos `mcp.py` das fatias e monta o catálogo unificado."""
    modules = discover_mcp_modules()
    slice_entries: list[McpSliceCatalogEntry] = []
    tool_map: dict[str, tuple[McpToolDescriptor, Any]] = {}

    for mod in modules:
        parts = mod.__name__.split(".")
        fallback_slice_id = parts[-2] if len(parts) >= 2 else mod.__name__
        meta = getattr(mod, "SLICE_MCP_META", {}) or {}
        slice_id = str(meta.get("slice_id") or fallback_slice_id)
        slice_label = str(meta.get("slice_label") or slice_id.replace("_", " ").title())
        category = str(meta.get("category") or "addon")
        description = str(meta.get("description") or f"Ferramentas MCP da fatia {slice_label}.")

        raw_tools = getattr(mod, "TOOLS_DEFINITIONS", []) or []
        descriptors: list[McpToolDescriptor] = []

        for raw in raw_tools:
            if not isinstance(raw, dict) or "name" not in raw:
                continue
            t_name = str(raw["name"])
            req_scope = str(raw.get("required_scope") or ("read" if t_name.startswith(("list_", "get_", "search_")) else "write"))
            desc = McpToolDescriptor(
                name=t_name,
                slice_id=slice_id,
                slice_label=slice_label,
                category=category,
                description=str(raw.get("description") or ""),
                required_scope=req_scope,
                inputSchema=dict(raw.get("inputSchema") or {"type": "object", "properties": {}}),
            )
            descriptors.append(desc)
            tool_map[t_name] = (desc, mod)

        if descriptors:
            slice_entries.append(
                McpSliceCatalogEntry(
                    slice_id=slice_id,
                    slice_label=slice_label,
                    category=category,
                    description=description,
                    tools_count=len(descriptors),
                    tools=descriptors,
                )
            )

    return slice_entries, tool_map


async def build_mcp_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    endpoint_url: str = "/api/v1/mcp",
) -> McpCatalogResponse:
    """Retorna o catálogo de fatias e ferramentas MCP habilitadas para o workspace."""
    cfg_stmt = select(WorkspaceSliceConfig).where(WorkspaceSliceConfig.workspace_id == workspace_id)
    cfg_res = await session.execute(cfg_stmt)
    disabled_slices = {
        c.slice_id for c in cfg_res.scalars().all() if not c.is_enabled
    }

    slice_entries, _ = collect_mcp_registry()
    active_slices: list[McpSliceCatalogEntry] = []
    all_tools: list[McpToolDescriptor] = []

    for entry in slice_entries:
        if entry.slice_id in disabled_slices:
            continue
        active_slices.append(entry)
        all_tools.extend(entry.tools)

    read_count = sum(1 for t in all_tools if t.required_scope == "read")
    write_count = sum(1 for t in all_tools if t.required_scope != "read")

    return McpCatalogResponse(
        server_name=MCP_SERVER_NAME,
        server_version=MCP_SERVER_VERSION,
        protocol_version=MCP_PROTOCOL_VERSION,
        endpoint_url=endpoint_url,
        workspace_id=workspace_id,
        total_slices=len(active_slices),
        total_tools=len(all_tools),
        read_tools_count=read_count,
        write_tools_count=write_count,
        slices=active_slices,
        tools=all_tools,
    )


async def resolve_mcp_workspace_id(
    session: AsyncSession,
    user: User,
    explicit_workspace_id: str | uuid.UUID | None = None,
) -> uuid.UUID:
    """Resolve o Workspace alvo a partir da API Key, header/argumento explícito ou workspace padrão do usuário."""
    api_key = get_current_api_key()
    parsed_explicit: uuid.UUID | None = None
    if explicit_workspace_id:
        try:
            parsed_explicit = (
                explicit_workspace_id
                if isinstance(explicit_workspace_id, uuid.UUID)
                else uuid.UUID(str(explicit_workspace_id).strip())
            )
        except ValueError as err:
            raise AppException(
                message=f"UUID de workspace inválido: {explicit_workspace_id}",
                status_code=400,
                code="INVALID_WORKSPACE_ID",
            ) from err

    if api_key and api_key.workspace_id:
        if parsed_explicit and parsed_explicit != api_key.workspace_id:
            raise ForbiddenException(
                message="Esta Chave de API está restrita a outro Workspace."
            )
        return api_key.workspace_id

    if parsed_explicit:
        return parsed_explicit

    stmt = (
        select(Workspace.id)
        .join(WorkspaceMember, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.asc())
        .limit(1)
    )
    res = await session.execute(stmt)
    ws_id = res.scalar_one_or_none()
    if ws_id:
        return ws_id

    if user.is_superuser:
        any_ws = await session.execute(select(Workspace.id).order_by(Workspace.created_at.asc()).limit(1))
        first_ws = any_ws.scalar_one_or_none()
        if first_ws:
            return first_ws

    raise NotFoundException(message="Nenhum Workspace encontrado para o usuário autenticado.")


async def verify_mcp_access_and_scope(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    slice_id: str,
    required_scope: str,
) -> None:
    """Valida escopo da API Key, associação ao Workspace, RBAC e ativação da fatia."""
    api_key = get_current_api_key()
    if api_key:
        if api_key.workspace_id and api_key.workspace_id != workspace_id:
            raise ForbiddenException(message="Chave de API não autorizada para este Workspace.")
        scopes = api_key.scopes or []
        if required_scope not in scopes and "admin" not in scopes:
            raise ForbiddenException(
                message=f"A Chave de API utilizada não possui o escopo '{required_scope}' exigido por esta tool."
            )

    cfg_stmt = select(WorkspaceSliceConfig).where(
        WorkspaceSliceConfig.workspace_id == workspace_id,
        WorkspaceSliceConfig.slice_id == slice_id,
    )
    cfg_res = await session.execute(cfg_stmt)
    cfg = cfg_res.scalar_one_or_none()
    if cfg and not cfg.is_enabled:
        raise ForbiddenException(message=f"O módulo '{slice_id}' está desativado neste Workspace.")

    if user.is_superuser:
        return

    member_stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == user.id,
    )
    member_res = await session.execute(member_stmt)
    member = member_res.scalar_one_or_none()
    if not member:
        raise ForbiddenException(message="Você não possui acesso a este Workspace.")

    if required_scope == "write" and member.role == WorkspaceRole.VIEWER:
        raise ForbiddenException(
            message="Usuários com perfil Viewer possuem acesso somente leitura no Servidor MCP."
        )


async def execute_mcp_tool(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> McpToolExecuteResponse:
    """Despacha a execução de uma tool MCP para a fatia correspondente com medição de latência e auditoria."""
    args = dict(arguments or {})
    _, tool_map = collect_mcp_registry()
    if tool_name not in tool_map:
        raise NotFoundException(message=f"Ferramenta MCP '{tool_name}' não encontrada no catálogo.")

    descriptor, module = tool_map[tool_name]
    await verify_mcp_access_and_scope(
        session=session,
        workspace_id=workspace_id,
        user=user,
        slice_id=descriptor.slice_id,
        required_scope=descriptor.required_scope,
    )

    t0 = time.perf_counter()
    try:
        raw_result = await module.execute_slice_tool(
            tool_name=tool_name,
            arguments=args,
            session=session,
            workspace_id=workspace_id,
            user=user,
        )
    except AppException as exc:
        raw_result = {
            "content": [{"type": "text", "text": exc.message}],
            "isError": True,
        }
    except Exception as exc:
        raw_result = {
            "content": [{"type": "text", "text": f"Erro ao executar '{tool_name}': {exc}"}],
            "isError": True,
        }
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    is_error = bool(raw_result.get("isError", False))
    content = list(raw_result.get("content") or [])

    parsed_json: Any | None = None
    if content and isinstance(content[0], dict) and content[0].get("type") == "text":
        text_val = content[0].get("text", "")
        if isinstance(text_val, str) and text_val.strip().startswith(("{", "[")):
            try:
                parsed_json = json.loads(text_val)
            except Exception:
                parsed_json = None

    if descriptor.required_scope == "write" and not is_error:
        await log_audit_event(
            action=f"mcp.tool.{tool_name}",
            resource_type=descriptor.slice_id,
            resource_id=tool_name,
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
        )

    return McpToolExecuteResponse(
        tool_name=tool_name,
        slice_id=descriptor.slice_id,
        required_scope=descriptor.required_scope,
        is_error=is_error,
        duration_ms=duration_ms,
        content=content,
        parsed_json=parsed_json,
    )
