import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"brasilapi_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "BrasilAPI Tester"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace BrasilAPI"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_brasilapi_slice_endpoints_and_contact_enrichment(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Status & Catálogo
    status_resp = await client.get("/api/v1/brasilapi/status", headers=headers)
    assert status_resp.status_code == 200
    assert len(status_resp.json()["services"]) >= 6

    # 2. DDD Lookup
    ddd_resp = await client.get("/api/v1/brasilapi/ddd/11", headers=headers)
    assert ddd_resp.status_code == 200
    assert ddd_resp.json()["state"] == "SP"

    # 3. Feriados Lookup
    fer_resp = await client.get("/api/v1/brasilapi/feriados/2026", headers=headers)
    assert fer_resp.status_code == 200
    assert len(fer_resp.json()) >= 8

    # 4. Bancos & IBGE UFs
    banks_resp = await client.get("/api/v1/brasilapi/banks?q=brasil", headers=headers)
    assert banks_resp.status_code == 200

    uf_resp = await client.get("/api/v1/brasilapi/ibge/uf", headers=headers)
    assert uf_resp.status_code == 200
    assert len(uf_resp.json()) == 27

    # 5. Enriquecimento automático de DDD -> UF na criação e via endpoint enrich-brasilapi
    contact_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Contato Minas",
            "wa_identity": "5531999998888@s.whatsapp.net",
            "phone": "5531999998888",
            "channel": "whatsapp",
        },
        headers=headers,
    )
    assert contact_resp.status_code == 201
    contact_id = contact_resp.json()["id"]

    enrich_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}/enrich-brasilapi",
        json={"auto_ddd": True},
        headers=headers,
    )
    assert enrich_resp.status_code == 200
    assert enrich_resp.json()["ficha"]["uf"] == "MG"
    assert enrich_resp.json()["ficha"]["ddd"] == "31"
