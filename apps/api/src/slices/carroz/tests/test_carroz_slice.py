from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient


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
    assert veh_data["estimated_net_margin_cents"] == 1700000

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
async def test_carroz_public_signup_marketplace_leads_sales_tradein_moderation_and_mcp(
    client: AsyncClient,
    db_session,
) -> None:
    from sqlalchemy import select

    from src.slices.auth.models import User

    unique_suffix = uuid.uuid4().hex[:6]
    signup_email = f"lojista_{unique_suffix}@carroz.dev"

    # 1. Self-service signup cria usuário + workspace + loja publicada imediatamente
    signup_resp = await client.post(
        "/api/v1/public/carroz/signup",
        json={
            "full_name": "Carlos Automóveis",
            "email": signup_email,
            "password": "Password123!",
            "store_name": f"Carroz Prime {unique_suffix}",
            "store_slug": f"prime-{unique_suffix}",
            "whatsapp": "5599991112233",
            "city": "Imperatriz",
            "state": "ma",
        },
    )
    assert signup_resp.status_code == 201
    signup_data = signup_resp.json()
    ws_id = signup_data["workspace_id"]
    store_id = signup_data["store"]["id"]
    store_slug = signup_data["store"]["slug"]
    assert signup_data["store"]["status"] == "active"
    headers = {"Authorization": f"Bearer {signup_data['access_token']}"}

    # 2. Cadastrar veículo disponível + foto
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

    # 3. Vitrine pública sem login: Marketplace, Loja /<slug>, Detalhe e Foto Pública
    mkt = await client.get(f"/api/v1/public/carroz/marketplace?brand=Honda&q={unique_suffix}")
    assert mkt.status_code == 200
    assert any(item["id"] == vehicle_id for item in mkt.json()["items"])

    store_pub = await client.get(f"/api/v1/public/carroz/stores/{store_slug}")
    assert store_pub.status_code == 200
    assert store_pub.json()["store"]["available_count"] == 1

    veh_pub = await client.get(
        f"/api/v1/public/carroz/stores/{store_slug}/vehicles/{vehicle_slug}"
    )
    assert veh_pub.status_code == 200
    assert veh_pub.json()["fipe_code"] == "014099-6"

    img_pub = await client.get(f"/api/v1/public/carroz/photos/{photo_id}")
    assert img_pub.status_code == 200
    assert img_pub.content == b"\xff\xd8\xff\xe0civic-bytes"

    # 4. Lead + Proposta públicos geram registros no painel da revenda
    lead_pub = await client.post(
        "/api/v1/public/carroz/leads",
        json={
            "store_slug": store_slug,
            "vehicle_id": vehicle_id,
            "name": "Marcos Comprador",
            "phone": "5599988776655",
            "email": "marcos@cliente.dev",
            "message": "Aceita Onix na troca?",
            "source": "marketplace",
            "offered_price_cents": 14200000,
            "has_trade_in": True,
            "trade_in_description": "Chevrolet Onix LTZ 1.0 Turbo",
            "trade_in_year": 2020,
            "trade_in_mileage_km": 55000,
            "trade_in_estimated_cents": 6200000,
        },
    )
    assert lead_pub.status_code == 201
    proposal_id = lead_pub.json()["proposal_id"]
    assert proposal_id is not None

    leads_list = await client.get(f"/api/v1/workspaces/{ws_id}/carroz/leads", headers=headers)
    assert leads_list.status_code == 200
    assert len(leads_list.json()) == 1

    proposals_list = await client.get(
        f"/api/v1/workspaces/{ws_id}/carroz/proposals", headers=headers
    )
    assert proposals_list.status_code == 200
    assert len(proposals_list.json()) == 1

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

    # 7. Moderação Superadmin: usuário comum recebe 403; superuser suspende e oculta vitrine
    non_admin = await client.get("/api/v1/admin/carroz/stores", headers=headers)
    assert non_admin.status_code == 403

    user_row = (await db_session.execute(select(User).where(User.email == signup_email))).scalar_one()
    user_row.is_superuser = True
    await db_session.commit()

    susp_resp = await client.post(
        f"/api/v1/admin/carroz/stores/{store_id}/suspend",
        json={"reason": "Documentação pendente"},
        headers=headers,
    )
    assert susp_resp.status_code == 200
    assert susp_resp.json()["status"] == "suspended"

    store_hidden = await client.get(f"/api/v1/public/carroz/stores/{store_slug}")
    assert store_hidden.status_code == 404

    react_resp = await client.post(
        f"/api/v1/admin/carroz/stores/{store_id}/activate",
        headers=headers,
    )
    assert react_resp.status_code == 200
    assert react_resp.json()["status"] == "active"

