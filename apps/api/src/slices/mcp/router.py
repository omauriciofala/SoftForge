"""Rotas HTTP e Endpoint JSON-RPC 2.0 do Servidor MCP (Model Context Protocol)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.mcp.schemas import (
    JsonRpcRequest,
    McpCatalogResponse,
    McpToolExecuteRequest,
    McpToolExecuteResponse,
)
from src.slices.mcp.service import (
    MCP_PROTOCOL_VERSION,
    MCP_SERVER_NAME,
    MCP_SERVER_VERSION,
    build_mcp_catalog,
    execute_mcp_tool,
    resolve_mcp_workspace_id,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["MCP Server"])


@router.get(
    "/workspaces/{workspace_id}/mcp/catalog",
    response_model=McpCatalogResponse,
    summary="Catálogo de fatias e ferramentas MCP descobertas automaticamente",
)
async def get_workspace_mcp_catalog(
    workspace_id: uuid.UUID,
    request: Request,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> McpCatalogResponse:
    _ = membership
    base_url = str(request.base_url).rstrip("/")
    endpoint_url = f"{base_url}/api/v1/mcp"
    return await build_mcp_catalog(session, workspace_id, endpoint_url=endpoint_url)


@router.post(
    "/workspaces/{workspace_id}/mcp/execute",
    response_model=McpToolExecuteResponse,
    summary="Executa interativamente uma ferramenta MCP no Playground do Workspace",
)
async def execute_workspace_mcp_tool(
    workspace_id: uuid.UUID,
    req: McpToolExecuteRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> McpToolExecuteResponse:
    _ = membership
    return await execute_mcp_tool(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        tool_name=req.tool_name,
        arguments=req.arguments,
    )


@router.post(
    "/mcp",
    summary="Endpoint JSON-RPC 2.0 oficial do Servidor MCP (Model Context Protocol)",
)
async def handle_mcp_jsonrpc(
    rpc: JsonRpcRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
) -> Any:
    """Processa chamadas JSON-RPC 2.0 (`initialize`, `ping`, `tools/list`, `tools/call`) de agentes IA."""
    method = rpc.method.strip()

    if method == "notifications/initialized":
        return Response(status_code=202)

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc.id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": MCP_SERVER_NAME,
                    "version": MCP_SERVER_VERSION,
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": rpc.id, "result": {}}

    if method == "tools/list":
        try:
            ws_id = await resolve_mcp_workspace_id(session, current_user, x_workspace_id)
            catalog = await build_mcp_catalog(session, ws_id)
            tools_payload = [
                {
                    "name": t.name,
                    "description": f"[{t.slice_label}] {t.description}",
                    "inputSchema": t.inputSchema,
                }
                for t in catalog.tools
            ]
            return {
                "jsonrpc": "2.0",
                "id": rpc.id,
                "result": {"tools": tools_payload},
            }
        except AppException as exc:
            return {
                "jsonrpc": "2.0",
                "id": rpc.id,
                "error": {"code": -32001, "message": exc.message},
            }

    if method == "tools/call":
        params = rpc.params or {}
        tool_name = str(params.get("name") or "").strip()
        arguments = dict(params.get("arguments") or {})
        if not tool_name:
            return {
                "jsonrpc": "2.0",
                "id": rpc.id,
                "error": {"code": -32602, "message": "Parâmetro 'name' da tool é obrigatório."},
            }

        try:
            explicit_ws = arguments.get("workspace_id") or x_workspace_id
            ws_id = await resolve_mcp_workspace_id(session, current_user, explicit_ws)
            exec_res = await execute_mcp_tool(
                session=session,
                workspace_id=ws_id,
                user=current_user,
                tool_name=tool_name,
                arguments=arguments,
            )
            return {
                "jsonrpc": "2.0",
                "id": rpc.id,
                "result": {
                    "content": exec_res.content,
                    "isError": exec_res.is_error,
                },
            }
        except AppException as exc:
            return {
                "jsonrpc": "2.0",
                "id": rpc.id,
                "result": {
                    "content": [{"type": "text", "text": exc.message}],
                    "isError": True,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": rpc.id,
                "result": {
                    "content": [{"type": "text", "text": f"Erro interno ao executar {tool_name}: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": rpc.id,
        "error": {"code": -32601, "message": f"Método JSON-RPC não suportado: '{method}'"},
    }
