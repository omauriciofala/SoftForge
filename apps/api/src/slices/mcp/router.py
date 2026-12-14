"""Rotas HTTP e Endpoint JSON-RPC 2.0 Streamable HTTP do Servidor MCP (Model Context Protocol)."""

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.mcp.schemas import (
    McpCatalogResponse,
    McpToolExecuteRequest,
    McpToolExecuteResponse,
)
from src.slices.mcp.service import (
    MCP_SERVER_NAME,
    MCP_SERVER_VERSION,
    MCP_SUPPORTED_PROTOCOL_VERSIONS,
    build_mcp_catalog,
    execute_mcp_tool,
    negotiate_protocol_version,
    resolve_mcp_workspace_id,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["MCP Server"])


def _jsonrpc_response(
    body: Any,
    status_code: int = status.HTTP_200_OK,
    protocol_version: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    headers = dict(extra_headers or {})
    if protocol_version:
        headers["MCP-Protocol-Version"] = protocol_version
    return JSONResponse(
        content=body,
        status_code=status_code,
        headers=headers,
        media_type="application/json",
    )


async def _authenticate_mcp_request(
    request: Request,
    session: AsyncSession,
) -> tuple[User | None, AppException | None]:
    try:
        user = await get_current_user(
            request=request,
            session=session,
            authorization=request.headers.get("authorization"),
            x_api_key=request.headers.get("x-api-key"),
        )
        return user, None
    except AppException as exc:
        return None, exc


async def _handle_single_mcp_rpc(
    item: dict[str, Any],
    *,
    current_user: User,
    session: AsyncSession,
    x_workspace_id: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    req_id = item.get("id")
    raw_method = item.get("method")
    if not isinstance(raw_method, str) or not raw_method.strip():
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid Request: campo 'method' obrigatório."},
        }, None

    method = raw_method.strip()
    raw_params = item.get("params")
    if raw_params is None:
        params: dict[str, Any] = {}
    elif isinstance(raw_params, dict):
        params = raw_params
    else:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32602, "message": "Invalid params: 'params' deve ser objeto JSON ou null."},
        }, None

    if method == "notifications/initialized" or method.startswith("notifications/"):
        return None, None

    if "id" not in item and method not in ("initialize", "ping", "tools/list", "tools/call"):
        return None, None

    if method == "initialize":
        negotiated_version = negotiate_protocol_version(params.get("protocolVersion"))
        return (
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": negotiated_version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": MCP_SERVER_NAME,
                        "version": MCP_SERVER_VERSION,
                    },
                },
            },
            negotiated_version,
        )

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}, None

    if method == "tools/list":
        try:
            ws_id = await resolve_mcp_workspace_id(session, current_user, x_workspace_id)
            catalog = await build_mcp_catalog(
                session,
                ws_id,
                filter_by_current_api_key=True,
            )
            tools_payload = [
                {
                    "name": t.name,
                    "description": f"[{t.slice_label}] {t.description}",
                    "inputSchema": t.inputSchema,
                    "annotations": t.annotations,
                }
                for t in catalog.tools
            ]
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": tools_payload},
            }, None
        except AppException as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": exc.message},
            }, None

    if method == "tools/call":
        tool_name = str(params.get("name") or "").strip()
        raw_args = params.get("arguments")
        if raw_args is None:
            arguments: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            arguments = dict(raw_args)
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Parâmetro 'arguments' deve ser um objeto JSON."},
            }, None

        if not tool_name:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Parâmetro 'name' da tool é obrigatório."},
            }, None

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
            result_payload: dict[str, Any] = {
                "content": exec_res.content,
                "isError": exec_res.is_error,
            }
            if not exec_res.is_error and exec_res.structured_content is not None:
                result_payload["structuredContent"] = exec_res.structured_content
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": result_payload,
            }, None
        except AppException as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": exc.message}],
                    "isError": True,
                },
            }, None
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Erro interno ao executar {tool_name}: {exc}"}],
                    "isError": True,
                },
            }, None

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Método JSON-RPC não suportado: '{method}'"},
    }, None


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
    summary="Endpoint JSON-RPC 2.0 Streamable HTTP oficial do Servidor MCP (Model Context Protocol)",
)
async def handle_mcp_jsonrpc(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
    mcp_protocol_version: Annotated[str | None, Header(alias="MCP-Protocol-Version")] = None,
) -> Response:
    """Processa chamadas JSON-RPC 2.0 Streamable HTTP (`initialize`, `ping`, `tools/list`, `tools/call`) de agentes IA."""
    raw_body = await request.body()
    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else None
    except Exception:
        return _jsonrpc_response(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error: JSON inválido."},
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    req_id_for_auth = payload.get("id") if isinstance(payload, dict) else None
    current_user, auth_exc = await _authenticate_mcp_request(request, session)
    if auth_exc or current_user is None:
        return _jsonrpc_response(
            {
                "jsonrpc": "2.0",
                "id": req_id_for_auth,
                "error": {
                    "code": -32001,
                    "message": auth_exc.message if auth_exc else "Autenticação necessária.",
                },
            },
            status_code=auth_exc.status_code if auth_exc else status.HTTP_401_UNAUTHORIZED,
        )

    echo_proto = (
        mcp_protocol_version.strip()
        if mcp_protocol_version and mcp_protocol_version.strip() in MCP_SUPPORTED_PROTOCOL_VERSIONS
        else None
    )

    if isinstance(payload, list):
        if not payload:
            return _jsonrpc_response(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid Request: lote vazio."},
                },
                status_code=status.HTTP_400_BAD_REQUEST,
                protocol_version=echo_proto,
            )
        batch_responses: list[dict[str, Any]] = []
        negotiated_proto: str | None = echo_proto
        for item in payload:
            if not isinstance(item, dict):
                batch_responses.append(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32600, "message": "Invalid Request"},
                    }
                )
                continue
            resp_item, item_proto = await _handle_single_mcp_rpc(
                item,
                current_user=current_user,
                session=session,
                x_workspace_id=x_workspace_id,
            )
            if item_proto:
                negotiated_proto = item_proto
            if resp_item is not None:
                batch_responses.append(resp_item)

        if not batch_responses:
            return Response(status_code=status.HTTP_202_ACCEPTED)
        return _jsonrpc_response(
            batch_responses,
            status_code=status.HTTP_200_OK,
            protocol_version=negotiated_proto,
        )

    if not isinstance(payload, dict):
        return _jsonrpc_response(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: esperado objeto JSON-RPC."},
            },
            status_code=status.HTTP_400_BAD_REQUEST,
            protocol_version=echo_proto,
        )

    single_resp, negotiated_proto = await _handle_single_mcp_rpc(
        payload,
        current_user=current_user,
        session=session,
        x_workspace_id=x_workspace_id,
    )
    if single_resp is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)

    return _jsonrpc_response(
        single_resp,
        status_code=status.HTTP_200_OK,
        protocol_version=negotiated_proto or echo_proto,
    )


@router.get("/mcp", include_in_schema=False)
async def handle_mcp_get_not_allowed() -> JSONResponse:
    """Modo stateless: Streamable HTTP sem stream SSE em GET retorna 405 em JSON-RPC."""
    return _jsonrpc_response(
        {
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": -32600,
                "message": "Modo stateless: utilize POST /api/v1/mcp com JSON-RPC 2.0.",
            },
        },
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
        extra_headers={"Allow": "POST, DELETE"},
    )


@router.delete("/mcp", include_in_schema=False)
async def handle_mcp_delete_stateless() -> Response:
    """Encerramento de sessão stateless Streamable HTTP (no-op 204)."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)
