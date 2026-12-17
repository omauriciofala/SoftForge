from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def _setup_workspace(client: AsyncClient, suffix: str = "a") -> tuple[str, dict[str, str]]:
    email = f"carroz_{suffix}_{uuid.uuid4().hex[:8]}@carroz.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": f"Revenda {suffix.upper()}"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Loja {suffix.upper()}"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_carroz_store_vehicles_photos_costs_and_isolation(client: AsyncClient) -> None:
    ws_a, headers_a = await _setup_workspace(client, "alpha")
    ws_b, headers_b = await _setup_workspace(client, "beta")

    # 1. Inicializar e atualizar loja
    store_resp = await client.get(f"/api/v1/workspaces/{ws_a}/carroz/store", headers=headers_a)
    assert store_resp.status_code == 200
    assert store_resp.json()["status"] == "active"

    upd_store = await client.put(
        f"/api/v1/workspaces/{ws_a}/carroz/store",
        json={
            "name": "Alpha Motors",
            "slug": "alpha-motors",
            "whatsapp": "5599999998888",
            "city": "Imperatriz",
            "state": "ma",
        },
        headers=headers_a,
    )
    assert upd_store.status_code == 200
    assert upd_store.json()["slug"] == "alpha-motors"
    assert upd_store.json()["state"] == "MA"

    # 2. Criar veículo em Preparação com custo de aquisição
    veh_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles",
        json={
            "status": "preparation",
            "brand": "Toyota",
            "model": "Corolla",
            "version": "XEi 2.0",
            "manufacture_year": 2022,
            "model_year": 2023,
            "color": "Preto",
            "mileage_km": 32000,
            "plate": "abc1d23",
            "fipe_code": "002111-3",
            "fipe_price_cents": 13500000,
            "asking_price_cents": 13200000,
            "acquisition_cost_cents": 11500000,
        },
        headers=headers_a,
    )
    assert veh_resp.status_code == 201
    veh_data = veh_resp.json()
    vehicle_id = veh_data["id"]
    assert veh_data["plate"] == "ABC1D23"
    assert veh_data["brand"] == "TOYOTA"
    assert veh_data["model"] == "COROLLA"
    assert veh_data["version"] == "XEI 2.0"
    assert veh_data["color"] == "Preto"
    assert veh_data["estimated_net_margin_cents"] == 1700000

    # 2b. Normalização em MAIÚSCULAS preservando acentos/aliases (PATCH, troca e filtro case-insensitive)
    alias_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles",
        json={
            "status": "available",
            "brand": "citroen",
            "model": "C3",
            "version": "1.0 feel",
            "manufacture_year": 2024,
            "model_year": 2024,
            "color": "Cinza",
            "fuel": "Flex",
            "transmission": "Manual",
            "asking_price_cents": 6800000,
        },
        headers=headers_a,
    )
    assert alias_resp.status_code == 201
    alias_data = alias_resp.json()
    assert alias_data["brand"] == "CITROËN"
    assert alias_data["model"] == "C3"
    assert alias_data["version"] == "1.0 FEEL"
    assert alias_data["color"] == "Cinza"
    assert alias_data["fuel"] == "Flex"
    assert alias_data["transmission"] == "Manual"
    assert alias_data["slug"].startswith("citroen-c3-2024")

    upd_alias = await client.patch(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles/{alias_data['id']}",
        json={
            "brand": "mercedes",
            "model": "Série 3",
            "version": "  2.0 turbo  ",
        },
        headers=headers_a,
    )
    assert upd_alias.status_code == 200
    assert upd_alias.json()["brand"] == "MERCEDES-BENZ"
    assert upd_alias.json()["model"] == "SÉRIE 3"
    assert upd_alias.json()["version"] == "2.0 TURBO"

    filtered_merc = await client.get(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles?brand=mercedes",
        headers=headers_a,
    )
    assert filtered_merc.status_code == 200
    assert any(v["id"] == alias_data["id"] for v in filtered_merc.json())

    # 2c. Garantir que Fiat Cronos Drive 1.3 é salvo em MAIÚSCULAS e filtrável
    cronos_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles",
        json={
            "status": "available",
            "brand": "Fiat",
            "model": "Cronos Drive",
            "version": "1.3",
            "manufacture_year": 2023,
            "model_year": 2024,
            "asking_price_cents": 8200000,
        },
        headers=headers_a,
    )
    assert cronos_resp.status_code == 201
    assert cronos_resp.json()["brand"] == "FIAT"
    assert cronos_resp.json()["model"] == "CRONOS DRIVE"
    assert cronos_resp.json()["version"] == "1.3"
    filtered_fiat = await client.get(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles?brand=fiat",
        headers=headers_a,
    )
    assert filtered_fiat.status_code == 200
    assert any(v["id"] == cronos_resp.json()["id"] for v in filtered_fiat.json())

    # 3. Upload de foto via Storage e definição de capa
    photo_1 = await client.post(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles/{vehicle_id}/photos",
        files={"file": ("frente.jpg", b"\xff\xd8\xff\xe0carroz-img-1", "image/jpeg")},
        headers=headers_a,
    )
    assert photo_1.status_code == 201
    assert photo_1.json()["is_cover"] is True

    photo_2 = await client.post(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles/{vehicle_id}/photos",
        files={"file": ("painel.jpg", b"\xff\xd8\xff\xe0carroz-img-2", "image/jpeg")},
        data={"is_cover": "true"},
        headers=headers_a,
    )
    assert photo_2.status_code == 201
    assert photo_2.json()["is_cover"] is True

    # 4. Lançar custos de preparação e conferir margem líquida
    cost_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles/{vehicle_id}/costs",
        json={
            "category": "preparation",
            "description": "Higienização e polimento",
            "amount_cents": 150000,
        },
        headers=headers_a,
    )
    assert cost_resp.status_code == 201

    costs_summary = await client.get(
        f"/api/v1/workspaces/{ws_a}/carroz/vehicles/{vehicle_id}/costs",
        headers=headers_a,
    )
    assert costs_summary.status_code == 200
    summary_json = costs_summary.json()
    assert summary_json["preparation_costs_cents"] == 150000
    assert summary_json["total_cost_cents"] == 11650000
    assert summary_json["estimated_net_margin_cents"] == 1550000

    # 5. Isolamento multi-tenant: Workspace B não pode acessar veículo do Workspace A
    forbidden_resp = await client.get(
        f"/api/v1/workspaces/{ws_b}/carroz/vehicles/{vehicle_id}",
        headers=headers_b,
    )
    assert forbidden_resp.status_code == 404


@pytest.mark.asyncio
async def test_carroz_public_disabled_authenticated_media_sales_tradein_moderation_and_mcp(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from sqlalchemy import select

    from src.slices.auth.models import User

    unique_suffix = uuid.uuid4().hex[:6]
    ws_id, headers = await _setup_workspace(client, f"prime_{unique_suffix}")
    store_slug = f"prime-{unique_suffix}"
    store_upd = await client.put(
        f"/api/v1/workspaces/{ws_id}/carroz/store",
        json={
            "name": f"Carroz Prime {unique_suffix}",
            "slug": store_slug,
            "whatsapp": "5599991112233",
            "city": "Imperatriz",
            "state": "ma",
        },
        headers=headers,
    )
    assert store_upd.status_code == 200
    store_id = store_upd.json()["id"]

    # 1. Todos os endpoints públicos /api/v1/public/carroz/* retornam 403 CARROZ_PUBLIC_DISABLED
    signup_resp = await client.post(
        "/api/v1/public/carroz/signup",
        json={
            "full_name": "Carlos Automóveis",
            "email": f"lojista_{unique_suffix}@carroz.dev",
            "password": "Password123!",
            "store_name": f"Carroz Prime {unique_suffix}",
            "store_slug": store_slug,
        },
    )
    assert signup_resp.status_code == 403
    assert signup_resp.json()["error"] == "CARROZ_PUBLIC_DISABLED"

    # 2. Cadastrar veículo disponível + foto autenticada
    veh_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/vehicles",
        json={
            "status": "available",
            "brand": "Honda",
            "model": "Civic",
            "version": "Touring 1.5 Turbo",
            "manufacture_year": 2021,
            "model_year": 2021,
            "color": "Branco",
            "fuel": "Gasolina",
            "transmission": "Automático",
            "mileage_km": 41000,
            "plate": "XYZ9K88",
            "fipe_code": "014099-6",
            "fipe_price_cents": 14800000,
            "asking_price_cents": 14500000,
            "acquisition_cost_cents": 12800000,
        },
        headers=headers,
    )
    assert veh_resp.status_code == 201
    vehicle_id = veh_resp.json()["id"]
    vehicle_slug = veh_resp.json()["slug"]

    photo_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/vehicles/{vehicle_id}/photos",
        files={"file": ("civic.jpg", b"\xff\xd8\xff\xe0civic-bytes", "image/jpeg")},
        headers=headers,
    )
    assert photo_resp.status_code == 201
    photo_id = photo_resp.json()["id"]
    assert photo_resp.json()["url"] == f"/api/v1/workspaces/{ws_id}/carroz/photos/{photo_id}"

    # 3. Rotas públicas de catálogo/foto/logo/lead retornam 403; foto autenticada retorna 200
    for pub_get in (
        f"/api/v1/public/carroz/marketplace?brand=Honda&q={unique_suffix}",
        f"/api/v1/public/carroz/stores/{store_slug}",
        f"/api/v1/public/carroz/stores/{store_slug}/vehicles/{vehicle_slug}",
        f"/api/v1/public/carroz/photos/{photo_id}",
        f"/api/v1/public/carroz/stores/{store_slug}/logo",
    ):
        res_pub = await client.get(pub_get)
        assert res_pub.status_code == 403, pub_get
        assert res_pub.json()["error"] == "CARROZ_PUBLIC_DISABLED"

    lead_pub_disabled = await client.post(
        "/api/v1/public/carroz/leads",
        json={
            "store_slug": store_slug,
            "vehicle_id": vehicle_id,
            "name": "Marcos Comprador",
            "phone": "5599988776655",
        },
    )
    assert lead_pub_disabled.status_code == 403
    assert lead_pub_disabled.json()["error"] == "CARROZ_PUBLIC_DISABLED"

    saved_cookies = dict(client.cookies)
    client.cookies.clear()
    img_unauth = await client.get(f"/api/v1/workspaces/{ws_id}/carroz/photos/{photo_id}")
    assert img_unauth.status_code == 401
    for k, v in saved_cookies.items():
        client.cookies.set(k, v)

    img_auth = await client.get(
        f"/api/v1/workspaces/{ws_id}/carroz/photos/{photo_id}",
        headers=headers,
    )
    assert img_auth.status_code == 200
    assert img_auth.content == b"\xff\xd8\xff\xe0civic-bytes"

    # 4. Lead + Proposta internos no painel da revenda
    lead_priv = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/leads",
        json={
            "vehicle_id": vehicle_id,
            "name": "Marcos Comprador",
            "phone": "5599988776655",
            "email": "marcos@cliente.dev",
            "message": "Aceita Onix na troca?",
            "stage": "negotiation",
        },
        headers=headers,
    )
    assert lead_priv.status_code == 201
    lead_id = lead_priv.json()["id"]

    prop_priv = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/proposals",
        json={
            "vehicle_id": vehicle_id,
            "lead_id": lead_id,
            "customer_name": "Marcos Comprador",
            "customer_phone": "5599988776655",
            "offered_price_cents": 14200000,
            "has_trade_in": True,
            "trade_in_description": "Chevrolet Onix LTZ 1.0 Turbo",
            "trade_in_year": 2020,
            "trade_in_mileage_km": 55000,
            "trade_in_estimated_cents": 6200000,
        },
        headers=headers,
    )
    assert prop_priv.status_code == 201
    proposal_id = prop_priv.json()["id"]

    pessoas_list = await client.get(f"/api/v1/workspaces/{ws_id}/carroz/pessoas", headers=headers)
    assert pessoas_list.status_code == 200

    # 5. Fechamento de venda com comissão fixa manual + veículo na troca entrando em Preparação
    sale_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/vehicles/{vehicle_id}/sell",
        json={
            "buyer_name": "Marcos Comprador",
            "buyer_phone": "5599988776655",
            "proposal_id": proposal_id,
            "sale_price_cents": 14300000,
            "commission_cents": 250000,
            "payment_method": "trade_in_pix",
            "trade_in": {
                "brand": "Chevrolet",
                "model": "Onix",
                "version": "LTZ 1.0 Turbo",
                "manufacture_year": 2020,
                "model_year": 2020,
                "color": "Prata",
                "mileage_km": 55000,
                "plate": "QWE4R56",
                "evaluated_value_cents": 6200000,
            },
        },
        headers=headers,
    )
    assert sale_resp.status_code == 201
    sale_data = sale_resp.json()
    assert sale_data["commission_cents"] == 250000
    assert sale_data["net_margin_cents"] == 14300000 - 12800000 - 250000
    assert sale_data["trade_in_vehicle"]["status"] == "preparation"
    assert sale_data["trade_in_vehicle"]["brand"] == "CHEVROLET"
    assert sale_data["trade_in_vehicle"]["model"] == "ONIX"
    assert sale_data["trade_in_vehicle"]["version"] == "LTZ 1.0 TURBO"
    assert sale_data["trade_in_vehicle"]["acquisition_cost_cents"] == 6200000
    assert sale_data["trade_in_vehicle"]["origin_sale_id"] == sale_data["id"]

    # 6. MCP tool execution
    mcp_exec = await client.post(
        f"/api/v1/workspaces/{ws_id}/mcp/execute",
        json={"tool_name": "list_carroz_sales", "arguments": {}},
        headers=headers,
    )
    assert mcp_exec.status_code == 200
    assert mcp_exec.json()["is_error"] is False
    assert len(mcp_exec.json()["parsed_json"]) == 1

    # 7. Moderação Superadmin: usuário comum recebe 403; superuser suspende e reativa loja
    non_admin = await client.get("/api/v1/admin/carroz/stores", headers=headers)
    assert non_admin.status_code == 403

    owner_row = (
        await db_session.execute(select(User).where(User.full_name == f"Revenda PRIME_{unique_suffix}".upper()))
    ).scalar_one_or_none()
    if owner_row is None:
        ws_resp = await client.get(f"/api/v1/workspaces/{ws_id}", headers=headers)
        owner_id = uuid.UUID(ws_resp.json()["owner_id"])
        owner_row = await db_session.get(User, owner_id)
    assert owner_row is not None
    owner_row.is_superuser = True
    await db_session.commit()

    susp_resp = await client.post(
        f"/api/v1/admin/carroz/stores/{store_id}/suspend",
        json={"reason": "Documentação pendente"},
        headers=headers,
    )
    assert susp_resp.status_code == 200
    assert susp_resp.json()["status"] == "suspended"

    react_resp = await client.post(
        f"/api/v1/admin/carroz/stores/{store_id}/activate",
        headers=headers,
    )
    assert react_resp.status_code == 200
    assert react_resp.json()["status"] == "active"


@pytest.mark.asyncio
async def test_carroz_internal_users_crud_isolation_and_viewer_financial_redaction(
    client: AsyncClient,
) -> None:
    ws_id, owner_headers = await _setup_workspace(client, "rbac")
    ws_info = (await client.get(f"/api/v1/workspaces/{ws_id}", headers=owner_headers)).json()
    owner_id = ws_info["owner_id"]

    # 1. Adiciona membro interno do SoftForge (allowed_modules=None) — deve ficar oculto no Carroz
    sf_email = f"sf_internal_{uuid.uuid4().hex[:6]}@carroz.dev"
    sf_add = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={
            "email": sf_email,
            "role": "member",
            "person_name": "Equipe SoftForge",
            "initial_password": "Password123!",
        },
        headers=owner_headers,
    )
    assert sf_add.status_code == 201
    sf_user_id = sf_add.json()["user_id"]

    # 2. Cria veículo com aquisição e custo de preparação
    veh = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/carroz/vehicles",
            json={
                "status": "available",
                "brand": "Jeep",
                "model": "Compass",
                "manufacture_year": 2022,
                "model_year": 2023,
                "asking_price_cents": 15000000,
                "acquisition_cost_cents": 12000000,
            },
            headers=owner_headers,
        )
    ).json()
    veh_id = veh["id"]
    await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/vehicles/{veh_id}/costs",
        json={"category": "preparation", "description": "Revisão", "amount_cents": 300000},
        headers=owner_headers,
    )
    photo = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/carroz/vehicles/{veh_id}/photos",
            files={"file": ("compass.jpg", b"\xff\xd8\xff\xe0compass-img", "image/jpeg")},
            headers=owner_headers,
        )
    ).json()

    # 3. Cria usuários exclusivos Carroz (Admin e Consulta/Viewer)
    c_admin_email = f"carroz_admin_{uuid.uuid4().hex[:6]}@carroz.dev"
    c_admin = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/users",
        json={
            "full_name": "Gerente Revenda",
            "email": c_admin_email,
            "whatsapp_phone": "99999991111",
            "initial_password": "Password123!",
            "role": "admin",
        },
        headers=owner_headers,
    )
    assert c_admin.status_code == 201
    c_admin_id = c_admin.json()["user_id"]

    c_viewer_email = f"carroz_viewer_{uuid.uuid4().hex[:6]}@carroz.dev"
    c_viewer = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/users",
        json={
            "full_name": "Atendente Consulta",
            "email": c_viewer_email,
            "initial_password": "Password123!",
            "role": "viewer",
        },
        headers=owner_headers,
    )
    assert c_viewer.status_code == 201
    c_viewer_id = c_viewer.json()["user_id"]

    # Não permite criar usuário Carroz como Owner
    owner_attempt = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/users",
        json={
            "full_name": "Fake Owner",
            "email": f"fake_owner_{uuid.uuid4().hex[:6]}@carroz.dev",
            "initial_password": "Password123!",
            "role": "owner",
        },
        headers=owner_headers,
    )
    assert owner_attempt.status_code == 400

    # Login como Admin Carroz e Viewer Carroz
    admin_tok = (
        await client.post("/api/v1/auth/login", json={"email": c_admin_email, "password": "Password123!"})
    ).json()["access_token"]
    c_admin_headers = {"Authorization": f"Bearer {admin_tok}"}

    viewer_tok = (
        await client.post("/api/v1/auth/login", json={"email": c_viewer_email, "password": "Password123!"})
    ).json()["access_token"]
    c_viewer_headers = {"Authorization": f"Bearer {viewer_tok}"}

    # 4. Listagem /carroz/users exibe APENAS usuários restritos ao Carroz (esconde Owner e SoftForge)
    users_list = await client.get(f"/api/v1/workspaces/{ws_id}/carroz/users", headers=c_admin_headers)
    assert users_list.status_code == 200
    listed_ids = {u["user_id"] for u in users_list.json()}
    assert listed_ids == {c_admin_id, c_viewer_id}
    assert owner_id not in listed_ids
    assert sf_user_id not in listed_ids

    # Admin Carroz não pode editar/remover Owner nem usuário interno SoftForge nem acessar /members
    assert (
        await client.patch(
            f"/api/v1/workspaces/{ws_id}/carroz/users/{sf_user_id}",
            json={"role": "viewer"},
            headers=c_admin_headers,
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/workspaces/{ws_id}/carroz/users/{owner_id}", headers=c_admin_headers)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/members", headers=c_admin_headers)
    ).status_code == 403

    # 5. Perfil Consulta (Viewer) não vê custos nem margem na API e não acessa /costs, /sales, /pessoas, /users
    v_list = await client.get(f"/api/v1/workspaces/{ws_id}/carroz/vehicles", headers=c_viewer_headers)
    assert v_list.status_code == 200
    v_row = v_list.json()[0]
    assert v_row["asking_price_cents"] == 15000000
    assert v_row["acquisition_cost_cents"] == 0
    assert v_row["preparation_costs_cents"] == 0
    assert v_row["total_cost_cents"] == 0
    assert v_row["estimated_net_margin_cents"] == 0

    v_detail = await client.get(f"/api/v1/workspaces/{ws_id}/carroz/vehicles/{veh_id}", headers=c_viewer_headers)
    assert v_detail.status_code == 200
    assert v_detail.json()["total_cost_cents"] == 0

    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/carroz/photos/{photo['id']}", headers=c_viewer_headers)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/carroz/vehicles/{veh_id}/costs", headers=c_viewer_headers)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/carroz/sales", headers=c_viewer_headers)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/carroz/pessoas", headers=c_viewer_headers)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/carroz/users", headers=c_viewer_headers)
    ).status_code == 403

    # 6. Admin Carroz suspende, reativa, redefine senha e remove Viewer
    susp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/carroz/users/{c_viewer_id}",
        json={"role": "member", "suspended": True},
        headers=c_admin_headers,
    )
    assert susp.status_code == 200
    assert susp.json()["role"] == "member"
    assert susp.json()["access_suspended"] is True
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/carroz/vehicles", headers=c_viewer_headers)
    ).status_code == 403

    react = await client.patch(
        f"/api/v1/workspaces/{ws_id}/carroz/users/{c_viewer_id}",
        json={"suspended": False},
        headers=c_admin_headers,
    )
    assert react.status_code == 200
    assert react.json()["access_suspended"] is False

    reset = await client.post(
        f"/api/v1/workspaces/{ws_id}/carroz/users/{c_viewer_id}/reset-password",
        json={"new_password": "NewCarrozPass9!"},
        headers=c_admin_headers,
    )
    assert reset.status_code == 200
    relogin = await client.post(
        "/api/v1/auth/login", json={"email": c_viewer_email, "password": "NewCarrozPass9!"}
    )
    assert relogin.status_code == 200

    rem = await client.delete(f"/api/v1/workspaces/{ws_id}/carroz/users/{c_viewer_id}", headers=c_admin_headers)
    assert rem.status_code == 204


