"""Testes automatizados da fatia Servidor MCP (Model Context Protocol)."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_mcp_server_catalog_execute_and_jsonrpc_lifecycle(client: AsyncClient) -> None:
    # 1. Registrar usuário e autenticar
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "mcp_tester@softforge.dev",
            "password": "Password123!",
            "full_name": "MCP Agent Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "mcp_tester@softforge.dev", "password": "Password123!"},
    )
    assert login.status_code == 200
    jwt_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 2. Criar workspace
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "MCP Hub Workspace"},
        headers=jwt_headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 3. Consultar catálogo de fatias e tools descobertas automaticamente
    cat_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/mcp/catalog",
        headers=jwt_headers,
    )
    assert cat_res.status_code == 200
    cat = cat_res.json()
    assert cat["server_name"] == "softforge-mcp-server"
    assert cat["total_slices"] >= 6
    assert cat["total_tools"] >= 15
    slice_ids = {s["slice_id"] for s in cat["slices"]}
    for expected_slice in ("dev_tasks", "knowledge", "projects", "tickets", "workspaces", "audit"):
        assert expected_slice in slice_ids

    # 4. Executar tool no Playground (/mcp/execute)
    exec_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={
            "tool_name": "create_project",
            "arguments": {
                "name": "Projeto Orquestrado via MCP",
                "description": "Criado diretamente pelo servidor MCP nativo",
            },
        },
        headers=jwt_headers,
    )
    assert exec_res.status_code == 200
    exec_body = exec_res.json()
    assert exec_body["is_error"] is False
    assert exec_body["parsed_json"]["name"] == "Projeto Orquestrado via MCP"

    # 5. Criar API Key somente leitura (scopes=["read"]) e validar bloqueio de tool "write"
    ro_key_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/api-keys",
        json={"name": "Agente Leitura", "scopes": ["read"]},
        headers=jwt_headers,
    )
    assert ro_key_res.status_code == 201
    ro_raw_key = ro_key_res.json()["raw_key"]
    ro_headers = {"X-API-Key": ro_raw_key}

    # JSON-RPC initialize
    init_rpc = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        headers=ro_headers,
    )
    assert init_rpc.status_code == 200
    assert init_rpc.json()["result"]["serverInfo"]["name"] == "softforge-mcp-server"

    # JSON-RPC tools/list
    list_rpc = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        headers=ro_headers,
    )
    assert list_rpc.status_code == 200
    rpc_tools = list_rpc.json()["result"]["tools"]
    assert any(t["name"] == "search_knowledge" for t in rpc_tools)

    # JSON-RPC tools/call (read permitida)
    call_read = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_projects", "arguments": {}},
        },
        headers=ro_headers,
    )
    assert call_read.status_code == 200
    assert call_read.json()["result"]["isError"] is False

    # JSON-RPC tools/call (write bloqueada para chave somente leitura)
    call_write_blocked = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "create_project",
                "arguments": {"name": "Tentativa Escrita Sem Escopo"},
            },
        },
        headers=ro_headers,
    )
    assert call_write_blocked.status_code == 200
    assert call_write_blocked.json()["result"]["isError"] is True
    assert "escopo" in call_write_blocked.json()["result"]["content"][0]["text"].lower()
