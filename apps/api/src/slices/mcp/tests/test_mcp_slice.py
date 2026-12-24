"""Testes automatizados da fatia Servidor MCP (Model Context Protocol)."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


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


@pytest.mark.asyncio
async def test_mcp_suprimentos_tools_catalog_and_execution(client: AsyncClient) -> None:
    """Valida descoberta automática e execução das tools MCP da fatia suprimentos."""
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "mcp_suprimentos@softforge.dev",
            "password": "Password123!",
            "full_name": "MCP Suprimentos Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "mcp_suprimentos@softforge.dev", "password": "Password123!"},
    )
    assert login.status_code == 200
    jwt_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "MCP Suprimentos Workspace"},
        headers=jwt_headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 1. Catálogo descobre a fatia suprimentos com suas tools
    cat_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/mcp/catalog",
        headers=jwt_headers,
    )
    assert cat_res.status_code == 200
    cat = cat_res.json()
    slice_ids = {s["slice_id"] for s in cat["slices"]}
    assert "suprimentos" in slice_ids
    supr_slice = next(s for s in cat["slices"] if s["slice_id"] == "suprimentos")
    supr_tools = {t["name"] for t in supr_slice["tools"]}
    assert {
        "list_suprimentos_depots",
        "list_suprimentos_materials",
        "list_suprimentos_balances",
        "list_suprimentos_inventories",
        "create_suprimentos_depot",
        "create_suprimentos_material",
        "create_suprimentos_inventory",
        "update_suprimentos_inventory_count",
    }.issubset(supr_tools)

    # 2. Execução read: listar depósitos (vazio no workspace novo)
    list_depots = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={"tool_name": "list_suprimentos_depots", "arguments": {}},
        headers=jwt_headers,
    )
    assert list_depots.status_code == 200
    assert list_depots.json()["is_error"] is False
    assert list_depots.json()["parsed_json"] == []

    # 3. Execução write: criar material via MCP (bootstrap seeda a unidade UN)
    create_mat = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={
            "tool_name": "create_suprimentos_material",
            "arguments": {
                "name": "ONU GPON MCP Teste",
                "code": "ONU-MCP-01",
                "unit_symbol": "UN",
                "has_serial_number": True,
                "requester_codes": [
                    {"code": "ATFX999999", "requester_name": "ALLOHA FIBRA"}
                ],
            },
        },
        headers=jwt_headers,
    )
    assert create_mat.status_code == 200
    assert create_mat.json()["is_error"] is False
    assert create_mat.json()["parsed_json"]["name"] == "ONU GPON MCP Teste"
    assert create_mat.json()["parsed_json"]["code"] == "ONU-MCP-01"

    # 4. Execução read: buscar o material pelo código SAP do solicitante
    get_mat = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={
            "tool_name": "get_suprimentos_material",
            "arguments": {"material_ref": "ATFX999999"},
        },
        headers=jwt_headers,
    )
    assert get_mat.status_code == 200
    assert get_mat.json()["is_error"] is False
    assert get_mat.json()["parsed_json"]["name"] == "ONU GPON MCP Teste"

    # 5. JSON-RPC tools/list expõe as tools de suprimentos
    list_rpc = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}},
        headers=jwt_headers,
    )
    assert list_rpc.status_code == 200
    rpc_tools = list_rpc.json()["result"]["tools"]
    assert any(t["name"] == "list_suprimentos_inventories" for t in rpc_tools)
    assert any(t["name"] == "create_suprimentos_inventory" for t in rpc_tools)


@pytest.mark.asyncio
async def test_mcp_muse_streamable_http_protocol_and_jsonrpc_errors(client: AsyncClient) -> None:
    """Simula o handshake Streamable HTTP do cliente Muse e valida erros sempre em JSON-RPC."""
    # 1. Sem credencial -> HTTP 401 em JSON-RPC (nunca HTML)
    unauth = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 99, "method": "initialize", "params": {}},
    )
    assert unauth.status_code == 401
    assert unauth.headers["content-type"].startswith("application/json")
    assert unauth.json()["jsonrpc"] == "2.0"
    assert unauth.json()["id"] == 99
    assert unauth.json()["error"]["code"] == -32001

    # 2. JSON malformado -> HTTP 400 Parse error -32700 em JSON-RPC
    parse_err = await client.post(
        "/api/v1/mcp",
        content=b"{json_invalido",
        headers={"Content-Type": "application/json"},
    )
    assert parse_err.status_code == 400
    assert parse_err.headers["content-type"].startswith("application/json")
    assert parse_err.json()["error"]["code"] == -32700

    # 3. GET /api/v1/mcp (stateless) -> HTTP 405 em JSON-RPC; DELETE -> 204
    get_res = await client.get("/api/v1/mcp")
    assert get_res.status_code == 405
    assert get_res.headers["content-type"].startswith("application/json")
    assert get_res.json()["error"]["code"] == -32600

    del_res = await client.delete("/api/v1/mcp")
    assert del_res.status_code == 204

    # 4. Registrar usuário + workspace + chave
    import uuid as _uuid

    email = f"muse_proto_{_uuid.uuid4().hex[:8]}@softforge.dev"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Muse Proto Tester"},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    jwt_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws_res = await client.post("/api/v1/workspaces", json={"name": "Muse Proto WS"}, headers=jwt_headers)
    ws_id = ws_res.json()["id"]

    key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={"name": "Xará Proto", "scopes": ["read"]},
        headers=jwt_headers,
    )
    assert key_res.status_code == 201
    bearer_headers = {"Authorization": f"Bearer {key_res.json()['raw_key']}"}

    # 5. Negociação initialize nas 4 versões (Muse + legados)
    for version in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"):
        init_res = await client.post(
            "/api/v1/mcp",
            json={
                "jsonrpc": "2.0",
                "id": f"init-{version}",
                "method": "initialize",
                "params": {"protocolVersion": version, "capabilities": {}},
            },
            headers=bearer_headers,
        )
        assert init_res.status_code == 200
        assert init_res.headers["content-type"].startswith("application/json")
        assert init_res.headers.get("mcp-protocol-version") == version
        body = init_res.json()
        assert body["result"]["protocolVersion"] == version
        assert body["result"]["serverInfo"]["name"] == "softforge-mcp-server"

    # 6. notifications/initialized -> 202 Accepted
    notif_res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={**bearer_headers, "MCP-Protocol-Version": "2025-11-25"},
    )
    assert notif_res.status_code == 202

    # 7. ping -> 200 {} e params: null aceito sem 422
    ping_res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "ping", "params": None},
        headers={**bearer_headers, "MCP-Protocol-Version": "2025-11-25"},
    )
    assert ping_res.status_code == 200
    assert ping_res.json() == {"jsonrpc": "2.0", "id": 2, "result": {}}

    # 8. Método desconhecido -> JSON-RPC -32601
    unknown_res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 3, "method": "resources/subscribe", "params": {}},
        headers=bearer_headers,
    )
    assert unknown_res.status_code == 200
    assert unknown_res.json()["error"]["code"] == -32601


@pytest.mark.asyncio
async def test_mcp_muse_xara_key_scopes_no_workspace_header_and_new_slices(client: AsyncClient) -> None:
    """Simula fluxo E2E do Xará (Muse) com credencial única, sem X-Workspace-Id e leitura em Finanças/Conversa/Pessoas."""
    import uuid as _uuid
    from datetime import date, timedelta

    email = f"xara_muse_{_uuid.uuid4().hex[:8]}@softforge.dev"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Xará Operator"},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    jwt_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_res = await client.post("/api/v1/workspaces", json={"name": "Workspace Muse Xará"}, headers=jwt_headers)
    ws_id = ws_res.json()["id"]
    other_ws_res = await client.post("/api/v1/workspaces", json={"name": "Outro Workspace"}, headers=jwt_headers)
    other_ws_id = other_ws_res.json()["id"]

    # Seed Finanças: garante contas/categorias padrão e cria título a pagar próximo + receita paga
    acc_res = await client.get(f"/api/v1/workspaces/{ws_id}/financas/accounts", headers=jwt_headers)
    assert acc_res.status_code == 200
    default_acc_id = acc_res.json()["rows"][0]["id"]

    cats_res = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=jwt_headers)
    assert cats_res.status_code == 200
    cats = cats_res.json()
    expense_cat = next(c for c in cats if c["category_type"] == "expense" and c["is_leaf"])
    income_cat = next(c for c in cats if c["category_type"] == "income" and c["is_leaf"])

    today = date.today()
    due_soon = (today + timedelta(days=3)).isoformat()
    today_iso = today.isoformat()

    pay_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Link Fibra Dedicado Muse",
            "category_id": expense_cat["id"],
            "account_id": default_acc_id,
            "competence_date": today_iso,
            "due_date": due_soon,
            "original_amount": 450.0,
        },
        headers=jwt_headers,
    )
    assert pay_res.status_code == 200

    rec_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "receivable",
            "description": "Mensalidade Cliente Alpha",
            "category_id": income_cat["id"],
            "account_id": default_acc_id,
            "competence_date": today_iso,
            "due_date": today_iso,
            "original_amount": 1200.0,
            "settle_now": True,
            "settlement_date": today_iso,
        },
        headers=jwt_headers,
    )
    assert rec_res.status_code == 200

    # Seed Pessoas
    pes_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Empresa Alpha Telecom",
            "person_type": "PJ",
            "doc_num": "12345678000199",
            "is_customer": True,
        },
        headers=jwt_headers,
    )
    assert pes_res.status_code == 200
    person_id = pes_res.json()["id"]

    # Seed Conversa / CRM
    contact_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "wa_identity": "5511999990001@s.whatsapp.net",
            "phone": "5511999990001",
            "name": "Contato Muse Teste",
        },
        headers=jwt_headers,
    )
    assert contact_res.status_code == 201
    contact_id = contact_res.json()["id"]

    thread_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": contact_id, "channel": "whatsapp"},
        headers=jwt_headers,
    )
    assert thread_res.status_code == 201
    thread_code = thread_res.json()["code"]

    lead_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/leads",
        json={
            "contact_id": contact_id,
            "title": "Oportunidade Link Dedicado",
            "stage": "qualificado",
            "estimated_value_cents": 150000,
        },
        headers=jwt_headers,
    )
    assert lead_res.status_code == 201

    # Cria chave dedicada "Xará (Muse)" somente leitura para Finanças, Conversa e Pessoas
    xara_key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={
            "name": "Xará (Muse)",
            "scopes": ["financas:read", "conversa:read", "pessoas:read"],
        },
        headers=jwt_headers,
    )
    assert xara_key_res.status_code == 201
    xara_key_id = xara_key_res.json()["id"]
    xara_raw_key = xara_key_res.json()["raw_key"]

    # Credencial única do Muse: apenas Authorization: Bearer, SEM X-Workspace-Id
    muse_headers = {
        "Authorization": f"Bearer {xara_raw_key}",
        "MCP-Protocol-Version": "2025-11-25",
    }

    # 1. tools/list retorna apenas leitura das 3 fatias e todas com annotations + inputSchema válido
    list_res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}},
        headers=muse_headers,
    )
    assert list_res.status_code == 200
    tools = list_res.json()["result"]["tools"]
    tool_names = {t["name"] for t in tools}
    assert {
        "list_financas_entries",
        "list_financas_upcoming_due",
        "get_financas_cash_flow",
        "get_financas_dre_summary",
        "list_financas_accounts",
        "list_financas_categories",
        "list_financas_cost_centers",
        "list_conversa_threads",
        "get_conversa_thread_messages",
        "list_conversa_contacts",
        "list_conversa_leads",
        "get_conversa_summary",
        "list_pessoas",
        "get_pessoa",
        "list_pessoas_groups",
    }.issubset(tool_names)
    assert "create_project" not in tool_names
    assert "list_projects" not in tool_names
    for t in tools:
        assert t["annotations"]["readOnlyHint"] is True
        assert t["inputSchema"]["type"] == "object"

    # 2. Uma leitura por fatia (e todas de Finanças) sem X-Workspace-Id, validando structuredContent
    calls = [
        ("list_financas_entries", {"entry_type": "all", "page": 1, "page_size": 10}),
        ("list_financas_upcoming_due", {"days_ahead": 7, "include_overdue": True}),
        ("get_financas_cash_flow", {"period": "this_month"}),
        ("get_financas_dre_summary", {"period": "this_month", "regime": "competence"}),
        ("list_financas_accounts", {}),
        ("list_financas_categories", {"category_type": "expense"}),
        ("list_financas_cost_centers", {}),
        ("list_conversa_threads", {"q": thread_code}),
        ("get_conversa_thread_messages", {"thread_ref": thread_code}),
        ("list_conversa_contacts", {"q": "Muse"}),
        ("list_conversa_leads", {"stage": "qualificado"}),
        ("get_conversa_summary", {}),
        ("list_pessoas", {"q": "Alpha"}),
        ("get_pessoa", {"person_id": person_id, "include_financial_summary": True}),
        ("list_pessoas_groups", {}),
    ]
    for idx, (t_name, t_args) in enumerate(calls, start=20):
        c_res = await client.post(
            "/api/v1/mcp",
            json={
                "jsonrpc": "2.0",
                "id": idx,
                "method": "tools/call",
                "params": {"name": t_name, "arguments": t_args},
            },
            headers=muse_headers,
        )
        assert c_res.status_code == 200, f"{t_name} falhou HTTP {c_res.status_code}"
        result = c_res.json()["result"]
        assert result["isError"] is False, f"{t_name} retornou erro: {result}"
        assert isinstance(result.get("structuredContent"), dict), f"{t_name} sem structuredContent"

    # Valida valores específicos de Finanças (DRE + vencimentos)
    dre_res = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 50,
            "method": "tools/call",
            "params": {"name": "get_financas_dre_summary", "arguments": {"period": "this_month"}},
        },
        headers=muse_headers,
    )
    dre_sc = dre_res.json()["result"]["structuredContent"]
    assert dre_sc["total_revenues"] == 1200.0
    assert dre_sc["total_expenses"] == 450.0
    assert dre_sc["net_result"] == 750.0

    due_res = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 51,
            "method": "tools/call",
            "params": {"name": "list_financas_upcoming_due", "arguments": {"days_ahead": 7}},
        },
        headers=muse_headers,
    )
    due_sc = due_res.json()["result"]["structuredContent"]
    assert due_sc["summary"]["payable_total"] == 450.0
    assert len(due_sc["items"]) == 1

    # 3. Escrita recusada + leitura fora da fatia recusada
    for blocked_tool, blocked_args in (
        ("create_project", {"name": "Bloqueado"}),
        ("list_projects", {}),
    ):
        blk = await client.post(
            "/api/v1/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 60,
                "method": "tools/call",
                "params": {"name": blocked_tool, "arguments": blocked_args},
            },
            headers=muse_headers,
        )
        assert blk.status_code == 200
        assert blk.json()["result"]["isError"] is True
        assert "escopo" in blk.json()["result"]["content"][0]["text"].lower()

    # 4. X-Workspace-Id divergente da chave deve ser recusado
    wrong_ws_res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 61, "method": "tools/list", "params": {}},
        headers={**muse_headers, "X-Workspace-Id": other_ws_id},
    )
    assert wrong_ws_res.status_code == 200
    assert wrong_ws_res.json()["error"]["code"] == -32001

    # 5. Revogação imediata da chave -> 401 JSON-RPC
    rev_res = await client.delete(
        f"/api/v1/workspaces/{ws_id}/api-keys/{xara_key_id}",
        headers=jwt_headers,
    )
    assert rev_res.status_code == 200
    after_rev = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 62, "method": "ping", "params": {}},
        headers=muse_headers,
    )
    assert after_rev.status_code == 401
    assert after_rev.json()["error"]["code"] == -32001


@pytest.mark.asyncio
async def test_mcp_all_tools_schemas_annotations_timeout_and_log_redaction(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida schemas/annotations de todo o catálogo, timeout < 40s e redação de chaves nos logs."""
    import asyncio
    import uuid as _uuid

    from src.core.flight_recorder import FlightRecorder
    from src.core.logging import redact_secrets
    from src.slices.mcp import service as mcp_service

    # 1. Valida todas as tools descobertas no catálogo
    slices, tool_map = mcp_service.collect_mcp_registry()
    slice_ids = {s.slice_id for s in slices}
    assert {"financas", "conversa", "pessoas", "projects", "tickets", "suprimentos"}.issubset(slice_ids)

    for t_name, (desc, _mod) in tool_map.items():
        schema = desc.inputSchema
        assert schema.get("type") == "object", f"{t_name}: inputSchema.type inválido"
        assert isinstance(schema.get("properties"), dict), f"{t_name}: inputSchema.properties inválido"
        if "required" in schema:
            assert all(req in schema["properties"] for req in schema["required"]), (
                f"{t_name}: required com campo ausente em properties"
            )
        assert "readOnlyHint" in desc.annotations, f"{t_name}: annotations sem readOnlyHint"
        assert desc.annotations["readOnlyHint"] is (desc.required_scope == "read")

    # 2. Valida redação de segredos em logs e FlightRecorder
    fake_secret = "sf_live_supersecret_token_value_12345"
    redacted_msg = redact_secrets(
        f"Authorization: Bearer {fake_secret} X-API-Key: {fake_secret} key={fake_secret}"
    )
    assert fake_secret not in redacted_msg
    assert "[REDACTED]" in redacted_msg

    rec = FlightRecorder(request_id="req-redact-test")
    rec.record("INFO", f"Chamada com {fake_secret} e Bearer {fake_secret}")
    recorded_text = rec.get_records()[0]["message"]
    assert fake_secret not in recorded_text

    # 3. Valida timeout guard (< 40s)
    email = f"mcp_timeout_{_uuid.uuid4().hex[:8]}@softforge.dev"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Timeout Tester"},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    jwt_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws_res = await client.post("/api/v1/workspaces", json={"name": "Timeout WS"}, headers=jwt_headers)
    ws_id = ws_res.json()["id"]

    class _SlowModule:
        async def execute_slice_tool(self, **_kwargs):
            await asyncio.sleep(0.3)
            return {"content": [{"type": "text", "text": "{}"}]}

    orig_collect = mcp_service.collect_mcp_registry
    monkeypatch.setattr(mcp_service, "MCP_TOOL_TIMEOUT_SECONDS", 0.05)

    def _patched_collect():
        s_entries, t_map = orig_collect()
        desc, _ = t_map["list_projects"]
        t_map["list_projects"] = (desc, _SlowModule())
        return s_entries, t_map

    monkeypatch.setattr(mcp_service, "collect_mcp_registry", _patched_collect)

    timeout_res = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 77,
            "method": "tools/call",
            "params": {"name": "list_projects", "arguments": {}},
        },
        headers={**jwt_headers, "X-Workspace-Id": ws_id},
    )
    assert timeout_res.status_code == 200
    assert timeout_res.json()["result"]["isError"] is True
    assert "tempo limite" in timeout_res.json()["result"]["content"][0]["text"].lower()


@pytest.mark.asyncio
async def test_mcp_xara_granular_dev_tasks_write_without_global_write(
    client: AsyncClient,
) -> None:
    """Frente 2 (J43-JH3): Chave Xará com dev_tasks:write cria/lista/lê DevTasks sem conceder write em outras fatias."""
    import uuid as _uuid

    email = f"xara_scope_{_uuid.uuid4().hex[:8]}@softforge.dev"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Xará Tester"},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    jwt_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws_res = await client.post("/api/v1/workspaces", json={"name": "WS Xará Granular"}, headers=jwt_headers)
    ws_id = ws_res.json()["id"]

    key_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={
            "name": "Xará (Muse)",
            "scopes": [
                "financas:read",
                "conversa:read",
                "pessoas:read",
                "dev_tasks:read",
                "dev_tasks:write",
            ],
        },
        headers=jwt_headers,
    )
    assert key_res.status_code == 201, key_res.text
    xara_headers = {"Authorization": f"Bearer {key_res.json()['raw_key']}"}

    # 1. Pode ler negócios e operar DevTasks (create_dev_task + list_dev_tasks + get_dev_task)
    fin_res = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "list_financas_accounts", "arguments": {}},
        },
        headers=xara_headers,
    )
    assert fin_res.status_code == 200
    assert fin_res.json()["result"]["isError"] is False

    dt_create = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "create_dev_task",
                "arguments": {
                    "title": "Tarefa criada pela Xará",
                    "slice_name": "dev_tasks",
                },
            },
        },
        headers=xara_headers,
    )
    assert dt_create.status_code == 200
    assert dt_create.json()["result"]["isError"] is False
    created_code = dt_create.json()["result"]["structuredContent"]["code"]

    dt_get = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_dev_task", "arguments": {"task_id": created_code}},
        },
        headers=xara_headers,
    )
    assert dt_get.status_code == 200
    assert dt_get.json()["result"]["structuredContent"]["code"] == created_code

    # 2. Continua bloqueada para escrita em outras fatias (ex.: Docs / Projetos)
    for blocked_write_tool, blocked_args in (
        ("upsert_docs_page", {"title": "Invasão"}),
        ("create_project", {"name": "Bloqueado"}),
    ):
        blk = await client.post(
            "/api/v1/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": blocked_write_tool, "arguments": blocked_args},
            },
            headers=xara_headers,
        )
        assert blk.status_code == 200
        assert blk.json()["result"]["isError"] is True
        assert "escopo" in blk.json()["result"]["content"][0]["text"].lower()


@pytest.mark.asyncio
async def test_mcp_enforces_allowed_modules_and_suspended_person(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Valida que o servidor MCP respeita member.allowed_modules e bloqueia PessoasPerson suspensa."""
    import uuid
    from datetime import date

    from sqlalchemy import select

    from src.slices.auth.models import User
    from src.slices.pessoas.models import PessoasPerson
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    owner_email = f"mcp_owner_{uuid.uuid4().hex[:6]}@softforge.dev"
    member_email = f"mcp_mod_{uuid.uuid4().hex[:6]}@softforge.dev"
    for em in (owner_email, member_email):
        await client.post(
            "/api/v1/auth/register",
            json={"email": em, "password": "Password123!", "full_name": em},
        )
    owner_tok = (
        await client.post(
            "/api/v1/auth/login", json={"email": owner_email, "password": "Password123!"}
        )
    ).json()["access_token"]
    member_tok = (
        await client.post(
            "/api/v1/auth/login", json={"email": member_email, "password": "Password123!"}
        )
    ).json()["access_token"]
    owner_headers = {"Authorization": f"Bearer {owner_tok}"}
    member_headers = {"Authorization": f"Bearer {member_tok}"}

    ws_id = (
        await client.post(
            "/api/v1/workspaces",
            json={"name": "MCP Security WS", "slug": f"mcp-sec-{uuid.uuid4().hex[:6]}"},
            headers=owner_headers,
        )
    ).json()["id"]

    member_user = (
        await db_session.execute(select(User).where(User.email == member_email))
    ).scalar_one()
    ws_uuid = uuid.UUID(ws_id)
    db_session.add(
        WorkspaceMember(
            workspace_id=ws_uuid,
            user_id=member_user.id,
            role=WorkspaceRole.MEMBER,
            allowed_modules=["legendarios"],
        )
    )
    await db_session.commit()

    # Membro restrito a ["legendarios"] não pode executar tools de "projects" via MCP
    restricted_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/mcp/execute",
        json={"tool_name": "list_projects", "arguments": {}},
        headers=member_headers,
    )
    assert restricted_resp.status_code == 403

    # Libera "projects", mas suspende o cadastro em Pessoas -> continua bloqueado (403)
    mem_row = (
        await db_session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws_uuid,
                WorkspaceMember.user_id == member_user.id,
            )
        )
    ).scalar_one()
    mem_row.allowed_modules = None
    db_session.add(
        PessoasPerson(
            workspace_id=ws_uuid,
            user_id=member_user.id,
            code=901,
            name="MEMBRO BLOQUEADO",
            slug=f"membro-blq-{uuid.uuid4().hex[:6]}",
            person_type="PF",
            status="blocked",
            register_date=date.today(),
            is_user=True,
        )
    )
    await db_session.commit()

    suspended_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/mcp/execute",
        json={"tool_name": "list_projects", "arguments": {}},
        headers=member_headers,
    )
    assert suspended_resp.status_code == 403

