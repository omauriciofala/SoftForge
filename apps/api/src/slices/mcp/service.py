"""Serviço e Despachante Central do Servidor MCP (Model Context Protocol) do SoftForge."""

import asyncio
import json
import time
import uuid
from typing import Any

from loguru import logger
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
from src.slices.workspaces.dependencies import normalize_allowed_modules
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole, WorkspaceSliceConfig

MCP_SERVER_NAME = "softforge-mcp-server"
MCP_SERVER_VERSION = "1.1.0"
MCP_SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
MCP_PROTOCOL_VERSION = "2025-11-25"
MCP_TOOL_TIMEOUT_SECONDS = 35.0


def negotiate_protocol_version(requested: str | None) -> str:
    """Negocia a versão do protocolo MCP preservando retrocompatibilidade com clientes legados."""
    if requested is not None:
        candidate = str(requested).strip()
        if candidate in MCP_SUPPORTED_PROTOCOL_VERSIONS:
            return candidate
    return MCP_PROTOCOL_VERSION


def build_tool_annotations(
    tool_name: str,
    required_scope: str,
    override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Gera hints oficiais MCP (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`)."""
    is_read = required_scope == "read"
    is_destructive = (not is_read) and tool_name.startswith(("delete_", "remove_", "fail_", "revoke_"))
    is_idempotent = is_read or tool_name.startswith(("upsert_", "update_", "approve_", "return_"))
    annotations: dict[str, Any] = {
        "title": tool_name.replace("_", " ").title(),
        "readOnlyHint": is_read,
        "destructiveHint": is_destructive,
        "idempotentHint": is_idempotent,
        "openWorldHint": False,
    }
    if isinstance(override, dict):
        annotations.update(override)
    return annotations


def normalize_input_schema(raw_schema: dict[str, Any] | None) -> dict[str, Any]:
    """Garante um JSON Schema de entrada válido (`type: object`, `properties`, `required` coerente)."""
    schema = dict(raw_schema or {})
    schema["type"] = "object"
    props = schema.get("properties")
    if not isinstance(props, dict):
        props = {}
    schema["properties"] = props

    if "required" in schema:
        raw_req = schema.get("required")
        if isinstance(raw_req, list):
            cleaned_req = [str(k) for k in raw_req if isinstance(k, str) and k in props]
            if cleaned_req:
                schema["required"] = cleaned_req
            else:
                schema.pop("required", None)
        else:
            schema.pop("required", None)
    return schema


def has_mcp_tool_scope(
    granted_scopes: list[str] | None,
    slice_id: str,
    required_scope: str,
) -> bool:
    """Valida escopos globais (`*`, `admin`, `read`, `write`) e granulares por fatia (`financas:read`, `financas:*`)."""
    scopes = [str(s).strip().lower() for s in (granted_scopes or []) if str(s).strip()]
    if "*" in scopes or "admin" in scopes:
        return True

    req = required_scope.strip().lower()
    sl = slice_id.strip().lower()

    if req in scopes or f"*:{req}" in scopes:
        return True

    if f"{sl}:{req}" in scopes or f"{sl}:*" in scopes:
        return True

    return False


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
                inputSchema=normalize_input_schema(raw.get("inputSchema")),
                annotations=build_tool_annotations(t_name, req_scope, raw.get("annotations")),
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
    *,
    filter_by_current_api_key: bool = False,
) -> McpCatalogResponse:
    """Retorna o catálogo de fatias e ferramentas MCP habilitadas para o workspace."""
    cfg_stmt = select(WorkspaceSliceConfig).where(WorkspaceSliceConfig.workspace_id == workspace_id)
    cfg_res = await session.execute(cfg_stmt)
    disabled_slices = {
        c.slice_id for c in cfg_res.scalars().all() if not c.is_enabled
    }

    api_key = get_current_api_key() if filter_by_current_api_key else None

    slice_entries, _ = collect_mcp_registry()
    active_slices: list[McpSliceCatalogEntry] = []
    all_tools: list[McpToolDescriptor] = []

    for entry in slice_entries:
        if entry.slice_id in disabled_slices:
            continue

        filtered_tools = entry.tools
        if api_key is not None:
            filtered_tools = [
                t
                for t in entry.tools
                if has_mcp_tool_scope(api_key.scopes, entry.slice_id, t.required_scope)
            ]
        if not filtered_tools:
            continue

        scoped_entry = McpSliceCatalogEntry(
            slice_id=entry.slice_id,
            slice_label=entry.slice_label,
            category=entry.category,
            description=entry.description,
            tools_count=len(filtered_tools),
            tools=filtered_tools,
        )
        active_slices.append(scoped_entry)
        all_tools.extend(filtered_tools)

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
        if not has_mcp_tool_scope(scopes, slice_id, required_scope):
            raise ForbiddenException(
                message=(
                    f"A Chave de API utilizada não possui o escopo '{slice_id}:{required_scope}' "
                    f"(ou '{required_scope}') exigido por esta tool."
                )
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

    if member.role != WorkspaceRole.OWNER:
        allowed_modules = normalize_allowed_modules(member.allowed_modules)
        if allowed_modules is not None:
            norm_allowed = {m.replace("_", "-") for m in allowed_modules} | set(allowed_modules)
            clean_slice = slice_id.strip().lower()
            norm_slice = {clean_slice, clean_slice.replace("_", "-")}
            if not (norm_slice & norm_allowed):
                raise ForbiddenException(
                    message=f"Acesso restrito aos módulos autorizados neste workspace ('{slice_id}' não permitido)."
                )

        try:
            from src.slices.pessoas.models import PessoasPerson
        except ImportError:
            PessoasPerson = None  # type: ignore[assignment,misc]

        if PessoasPerson is not None:
            person_row = (
                await session.execute(
                    select(PessoasPerson.status, PessoasPerson.is_trashed).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.user_id == user.id,
                    )
                )
            ).first()
            if person_row is not None:
                p_status, p_trashed = person_row
                if p_trashed or p_status in ("blocked", "inactive"):
                    raise ForbiddenException(
                        message="Seu acesso a este workspace está suspenso pois o cadastro em Pessoas encontra-se inativo ou bloqueado."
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
        raw_result = await asyncio.wait_for(
            module.execute_slice_tool(
                tool_name=tool_name,
                arguments=args,
                session=session,
                workspace_id=workspace_id,
                user=user,
            ),
            timeout=MCP_TOOL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        await session.rollback()
        raw_result = {
            "content": [
                {
                    "type": "text",
                    "text": (
                        f"Tempo limite excedido ({int(MCP_TOOL_TIMEOUT_SECONDS)}s) "
                        f"ao executar '{tool_name}'."
                    ),
                }
            ],
            "isError": True,
        }
    except AppException as exc:
        await session.rollback()
        raw_result = {
            "content": [{"type": "text", "text": exc.message}],
            "isError": True,
        }
    except Exception:
        await session.rollback()
        logger.exception(f"[MCP] Erro interno ao executar tool '{tool_name}' no workspace {workspace_id}")
        raw_result = {
            "content": [{"type": "text", "text": f"Erro interno ao executar '{tool_name}'."}],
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

    structured_content: dict[str, Any] | None = None
    if not is_error:
        raw_structured = raw_result.get("structuredContent")
        if isinstance(raw_structured, dict):
            structured_content = raw_structured
        elif isinstance(parsed_json, dict):
            structured_content = parsed_json
        elif isinstance(parsed_json, list):
            structured_content = {"items": parsed_json, "count": len(parsed_json)}
        elif parsed_json is not None:
            structured_content = {"value": parsed_json}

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
        structured_content=structured_content,
    )
