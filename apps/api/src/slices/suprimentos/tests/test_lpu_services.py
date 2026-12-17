import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"lpu_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "LPU Tester"},
    )
    assert reg.status_code in (200, 201)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Workspace LPU {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_suprimentos_lpu_services_worker_price_and_requesters(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # 1. Create requester person with profile_name and non-requester employee
    req_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Telecom Sul Operadora Ltda",
            "profile_name": "TELECOM SUL",
            "is_requester": True,
        },
    )
    assert req_resp.status_code == 200
    requester_id = req_resp.json()["id"]

    emp_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={"name": "Tecnico Interno", "is_employee": True},
    )
    assert emp_resp.status_code == 200
    emp_id = emp_resp.json()["id"]

    # 2. Create LPU service omitting worker_price -> auto-calculates round(unit_price * target_percent/100, 2)
    srv1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/services",
        headers=headers,
        json={
            "code": "LPU-FUS-01",
            "name": "Fusão Óptica em Caixa CEO",
            "detail": "Fusão por fibra com certificação OTDR",
            "unit_label": "UN",
            "lpu_type_id": 2,
            "unit_price": 150.0,
            "target_percent": 40.0,
            "requester_person_id": requester_id,
            "legacy_id": 910,
            "legacy_uuid": "lpu-uuid-910",
        },
    )
    assert srv1_resp.status_code == 200
    srv1 = srv1_resp.json()
    assert srv1["worker_price"] == 60.0
    assert srv1["requester_person_name"] == "TELECOM SUL"
    assert srv1["lpu_type_id"] == 2
    assert srv1["unit_label"] == "UN"
    assert srv1["legacy_id"] == 910

    # 3. Create LPU service with explicit worker_price -> keeps explicit value
    srv2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/services",
        headers=headers,
        json={
            "name": "Lançamento de Cabo Backbone",
            "unit_label": "M",
            "unit_price": 12.0,
            "target_percent": 50.0,
            "worker_price": 7.5,
        },
    )
    assert srv2_resp.status_code == 200
    assert srv2_resp.json()["worker_price"] == 7.5

    # 4. Update unit_price without worker_price -> recalculates worker_price
    upd_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/services/{srv1['id']}",
        headers=headers,
        json={"unit_price": 200.0, "target_percent": 45.0},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["worker_price"] == 90.0

    # 5. Bootstrap includes requesters prioritizing profile_name and LPU fields on services
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    requester_ids = {r["id"] for r in boot["requesters"]}
    assert requester_id in requester_ids
    assert emp_id not in requester_ids
    req_opt = next(r for r in boot["requesters"] if r["id"] == requester_id)
    assert req_opt["name"] == "TELECOM SUL"

    boot_srv1 = next(s for s in boot["services"] if s["id"] == srv1["id"])
    assert boot_srv1["worker_price"] == 90.0
    assert boot_srv1["requester_person_name"] == "TELECOM SUL"
    assert boot_srv1["detail"] == "Fusão por fibra com certificação OTDR"

    # 6. Cross-workspace requester_person_id rejected
    cross_resp = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/services",
        headers=other_headers,
        json={"name": "Serviço Inválido", "requester_person_id": requester_id},
    )
    assert cross_resp.status_code == 404
