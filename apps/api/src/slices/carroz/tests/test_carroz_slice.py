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
