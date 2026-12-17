import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"pops_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "POPs Tester"},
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
        json={"name": f"Workspace POPs {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_tickets_pops_full_crud_bootstrap_and_profile_name(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # 1. Create requester/owner person with profile_name prioritized
    p_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Operadora Alpha Telecom S.A.",
            "profile_name": "ALPHA TELECOM",
            "is_requester": True,
            "is_customer": True,
        },
    )
    assert p_resp.status_code == 200
    person_id = p_resp.json()["id"]

    # 2. Create a Suprimentos Depot
    depot_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={"name": "Depósito Regional BH", "code": "DEP-BH", "position_level": 3, "city": "Belo Horizonte", "state": "MG"},
    )
    assert depot_resp.status_code == 200
    depot_id = depot_resp.json()["id"]

    # 3. Create POP
    pop_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/pops",
        headers=headers,
        json={
            "depot_id": depot_id,
            "city": "Belo Horizonte",
            "state": "mg",
            "region_id": 31,
            "legacy_id": 1001,
            "legacy_uuid": "legacy-pop-1001",
        },
    )
    assert pop_resp.status_code == 200
    pop = pop_resp.json()
    assert pop["state"] == "MG"
    assert pop["depot_name"] == "DEP-BH — Depósito Regional BH"
    assert pop["legacy_id"] == 1001
    pop_id = pop["id"]

    # Update POP
    pop_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/pops/{pop_id}",
        headers=headers,
        json={"region_id": 32},
    )
    assert pop_upd.status_code == 200
    assert pop_upd.json()["region_id"] == 32

    # 4. Create Equipment Type
    eq_type_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-equipment-types",
        headers=headers,
        json={"name": "OLT GPON", "legacy_id": 77},
    )
    assert eq_type_resp.status_code == 200
    eq_type_id = eq_type_resp.json()["id"]

    eq_type_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-equipment-types/{eq_type_id}",
        headers=headers,
        json={"name": "OLT / DWDM Mux"},
    )
    assert eq_type_upd.status_code == 200
    assert eq_type_upd.json()["name"] == "OLT / DWDM Mux"

    # 5. Create POP Point
    point_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-points",
        headers=headers,
        json={
            "pop_id": pop_id,
            "requester_person_id": person_id,
            "owner_person_id": person_id,
            "contact_person_id": person_id,
            "code": 10,
            "name": "POP BH Centro",
            "description": "Estação core metropolitana",
            "city": "Belo Horizonte",
            "state": "MG",
            "has_dwdm": True,
            "dwdm_tech": "Huawei OSN 1800",
            "is_monitored": True,
            "rectifier_brand": "Delta",
            "rectifier_quantity": 2,
            "rectifier_capacity": "48V/100A",
            "battery_quantity": 8,
            "battery_capacity": "150Ah",
            "air_quantity": 2,
            "air_btus": 24000,
            "has_raman": True,
            "legacy_id": 5001,
        },
    )
    assert point_resp.status_code == 200
    point = point_resp.json()
    assert point["requester_name"] == "ALPHA TELECOM"
    assert point["owner_person_name"] == "ALPHA TELECOM"
    assert point["has_dwdm"] is True
    assert point["has_raman"] is True
    point_id = point["id"]

    point_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-points/{point_id}",
        headers=headers,
        json={"air_btus": 30000},
    )
    assert point_upd.status_code == 200
    assert point_upd.json()["air_btus"] == 30000

    # 6. Create POP Equipment
    eq_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-equipments",
        headers=headers,
        json={
            "pop_point_id": point_id,
            "equipment_type_id": eq_type_id,
            "host_name": "dwdm-bh-ctr-01.redepronta.net",
            "tech_id": 2,
        },
    )
    assert eq_resp.status_code == 200
    eq = eq_resp.json()
    assert eq["pop_point_name"] == "POP BH Centro"
    assert eq["equipment_type_name"] == "OLT / DWDM Mux"
    eq_id = eq["id"]

    eq_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-equipments/{eq_id}",
        headers=headers,
        json={"host_name": "dwdm-bh-ctr-02.redepronta.net"},
    )
    assert eq_upd.status_code == 200
    assert eq_upd.json()["host_name"] == "dwdm-bh-ctr-02.redepronta.net"

    # 7. Bootstrap reflects all counts and profile_name priority
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/pops/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    assert boot["kpis"]["pops_total"] == 1
    assert boot["kpis"]["pop_points_total"] == 1
    assert boot["kpis"]["equipment_types_total"] == 1
    assert boot["kpis"]["equipments_total"] == 1
    assert boot["kpis"]["dwdm_points_total"] == 1
    assert boot["kpis"]["monitored_points_total"] == 1
    assert boot["pops"][0]["points_count"] == 1
    assert boot["pops"][0]["equipments_count"] == 1
    assert any(p["id"] == person_id and p["name"] == "ALPHA TELECOM" for p in boot["persons"])
    assert any(d["id"] == depot_id for d in boot["depots"])

    # 8. Cross-workspace isolation
    cross_boot = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/pops/bootstrap",
        headers=other_headers,
    )
    assert cross_boot.status_code == 403

    cross_fk = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/tickets/pop-equipments",
        headers=other_headers,
        json={"pop_point_id": point_id, "host_name": "rogue-host"},
    )
    assert cross_fk.status_code == 404

    # 9. Delete cascade / set-null checks
    del_type = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-equipment-types/{eq_type_id}",
        headers=headers,
    )
    assert del_type.status_code == 204

    del_eq = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-equipments/{eq_id}",
        headers=headers,
    )
    assert del_eq.status_code == 204

    del_point = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/pop-points/{point_id}",
        headers=headers,
    )
    assert del_point.status_code == 204

    del_pop = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/pops/{pop_id}",
        headers=headers,
    )
    assert del_pop.status_code == 204
