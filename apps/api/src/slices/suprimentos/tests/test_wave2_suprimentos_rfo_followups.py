import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"wave2_sup_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Wave2 Tester"},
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
        json={"name": f"Workspace Wave2 {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_wave2_depot_geo_reference_and_operation_nf_driver_receiver(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # 1. Create and update P3 Depot with reference, gps_lat, gps_lng, ibge_code
    dep_create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "Almoxarifado Regional SP",
            "position_level": 3,
            "city": "São Paulo",
            "state": "SP",
            "reference": "Galpão 4 - Doca B",
            "gps_lat": "-23.550520",
            "gps_lng": "-46.633308",
            "ibge_code": "3550308",
        },
    )
    assert dep_create.status_code == 200
    dep_data = dep_create.json()
    depot_id = dep_data["id"]
    assert dep_data["reference"] == "Galpão 4 - Doca B"
    assert dep_data["gps_lat"] == "-23.550520"
    assert dep_data["gps_lng"] == "-46.633308"
    assert dep_data["ibge_code"] == "3550308"

    dep_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots/{depot_id}",
        headers=headers,
        json={
            "reference": "Galpão 7 - Entrada Lateral",
            "gps_lat": "-23.551100",
            "gps_lng": "-46.634400",
            "ibge_code": "3550308",
        },
    )
    assert dep_upd.status_code == 200
    dep_upd_data = dep_upd.json()
    assert dep_upd_data["reference"] == "Galpão 7 - Entrada Lateral"
    assert dep_upd_data["gps_lat"] == "-23.551100"
    assert dep_upd_data["gps_lng"] == "-46.634400"
    assert dep_upd_data["ibge_code"] == "3550308"

    # 2. Create material, driver (with profile_name) and receiver (fallback to name)
    mat_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={"name": "Cabo Drop Compacto 1FO", "code": "DROP-1FO"},
    )
    assert mat_resp.status_code == 200
    material_id = mat_resp.json()["id"]

    driver_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "CARLOS EDUARDO TRANSPORTES",
            "profile_name": "CARLOS MOTO",
            "is_driver": True,
        },
    )
    assert driver_resp.status_code == 200
    driver_id = driver_resp.json()["id"]

    receiver_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "MARIA ALMOXARIFE",
            "is_employee": True,
        },
    )
    assert receiver_resp.status_code == 200
    receiver_id = receiver_resp.json()["id"]

    # 3. Create operation with NF, PTR, INT, Atrix, receipt_date, driver and receiver
    op_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/operations",
        headers=headers,
        json={
            "nature": "ENTRY",
            "target_depot_id": depot_id,
            "document_number": "DOC-2026-01",
            "nf_number": "000123456",
            "nf_date": "2026-12-20",
            "ptr_number": "PTR-8890",
            "int_number": "INT-4411",
            "protocol_atrix": "ATRIX-9921",
            "receipt_date": "2026-12-21",
            "driver_person_id": driver_id,
            "driver_description": "Fiorino Branca ABC-1234",
            "receiver_person_id": receiver_id,
            "receiver_description": "Conferido na doca",
            "items": [{"material_id": material_id, "quantity": 10, "unit_cost": 5.5}],
        },
    )
    assert op_resp.status_code == 200
    op = op_resp.json()
    assert op["nf_number"] == "000123456"
    assert op["nf_date"] == "2026-12-20"
    assert op["ptr_number"] == "PTR-8890"
    assert op["int_number"] == "INT-4411"
    assert op["protocol_atrix"] == "ATRIX-9921"
    assert op["receipt_date"] == "2026-12-21"
    assert op["driver_person_id"] == driver_id
    assert op["driver_person_name"] == "CARLOS MOTO"
    assert op["driver_description"] == "Fiorino Branca ABC-1234"
    assert op["receiver_person_id"] == receiver_id
    assert op["receiver_person_name"] == "MARIA ALMOXARIFE"
    assert op["receiver_description"] == "Conferido na doca"

    # 4. Bootstrap reflects updated depot and operation fields
    boot = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    boot_depot = next(d for d in boot["depots"] if d["id"] == depot_id)
    assert boot_depot["reference"] == "Galpão 7 - Entrada Lateral"
    assert boot_depot["ibge_code"] == "3550308"

    boot_op = next(o for o in boot["operations"] if o["id"] == op["id"])
    assert boot_op["driver_person_name"] == "CARLOS MOTO"
    assert boot_op["receiver_person_name"] == "MARIA ALMOXARIFE"
    assert boot_op["protocol_atrix"] == "ATRIX-9921"

    # 5. Cross-workspace driver/receiver person validation -> 404
    other_dep = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/depots",
        headers=other_headers,
        json={"name": "Depósito Outro WS", "position_level": 3},
    )
    assert other_dep.status_code == 200
    other_mat = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/materials",
        headers=other_headers,
        json={"name": "Material Outro WS"},
    )
    assert other_mat.status_code == 200

    bad_driver_op = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/operations",
        headers=other_headers,
        json={
            "nature": "ENTRY",
            "target_depot_id": other_dep.json()["id"],
            "driver_person_id": driver_id,
            "items": [{"material_id": other_mat.json()["id"], "quantity": 1}],
        },
    )
    assert bad_driver_op.status_code == 404

    bad_receiver_op = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/operations",
        headers=other_headers,
        json={
            "nature": "ENTRY",
            "target_depot_id": other_dep.json()["id"],
            "receiver_person_id": receiver_id,
            "items": [{"material_id": other_mat.json()["id"], "quantity": 1}],
        },
    )
    assert bad_receiver_op.status_code == 404


@pytest.mark.asyncio
async def test_wave2_rfo_check_followups_crud_bootstrap_and_tenant_isolation(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # Setup depot, material, technician (with profile_name)
    dep_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={"name": "Base Campo Sul", "position_level": 3},
    )
    assert dep_resp.status_code == 200
    depot_id = dep_resp.json()["id"]

    mat_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={"name": "ONT Dual Band", "code": "ONT-DB", "has_serial_number": True},
    )
    assert mat_resp.status_code == 200
    material_id = mat_resp.json()["id"]

    tech_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "JOAO DA SILVA CAMPO",
            "profile_name": "JOAO FIBRA",
            "is_employee": True,
        },
    )
    assert tech_resp.status_code == 200
    tech_id = tech_resp.json()["id"]

    # 1. Create RFO check with docnum and discharged_at
    rfo_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks",
        headers=headers,
        json={
            "work_order_ref": "OS-2026-7788",
            "material_id": material_id,
            "depot_id": depot_id,
            "technician_person_id": tech_id,
            "serial_number": "SN-ONT-7788",
            "quantity_received": 1,
            "quantity_applied": 1,
            "docnum": "DOC-RFO-55",
            "discharged_at": "2026-12-21T10:30:00Z",
        },
    )
    assert rfo_resp.status_code == 200
    rfo = rfo_resp.json()
    rfo_id = rfo["id"]
    assert rfo["docnum"] == "DOC-RFO-55"
    assert rfo["discharged_at"] is not None
    assert rfo["technician_person_name"] == "JOAO FIBRA"
    assert rfo["followups_count"] == 0
    assert rfo["followups"] == []

    # 2. Update RFO check docnum
    rfo_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}",
        headers=headers,
        json={"docnum": "DOC-RFO-56"},
    )
    assert rfo_upd.status_code == 200
    assert rfo_upd.json()["docnum"] == "DOC-RFO-56"

    # 3. Create 2 followups out of chronological order -> GET & bootstrap return sorted ascending
    fu2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups",
        headers=headers,
        json={
            "description": "Segundo contato com técnico",
            "author_name": "Auditor Sup",
            "followup_date": "2026-12-22T14:00:00Z",
        },
    )
    assert fu2_resp.status_code == 200
    fu2 = fu2_resp.json()
    assert fu2["description"] == "Segundo contato com técnico"
    assert fu2["author_name"] == "Auditor Sup"

    fu1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups",
        headers=headers,
        json={
            "description": "Primeiro contato registrado",
            "followup_date": "2026-12-21T09:00:00Z",
        },
    )
    assert fu1_resp.status_code == 200
    fu1 = fu1_resp.json()
    assert fu1["author_name"] == "Wave2 Tester"

    list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups",
        headers=headers,
    )
    assert list_resp.status_code == 200
    listed = list_resp.json()
    assert [item["id"] for item in listed] == [fu1["id"], fu2["id"]]

    # 4. Verify bootstrap includes followups_count and sorted followups
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot_rfo = next(item for item in boot_resp.json()["rfo_checks"] if item["id"] == rfo_id)
    assert boot_rfo["docnum"] == "DOC-RFO-56"
    assert boot_rfo["followups_count"] == 2
    assert [item["id"] for item in boot_rfo["followups"]] == [fu1["id"], fu2["id"]]

    # 5. Multi-tenant isolation: other user/workspace receives 403 on workspace_id,
    # and 404 when querying rfo_id/followup_id under their own workspace
    forbidden_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups",
        headers=other_headers,
    )
    assert forbidden_list.status_code == 403

    forbidden_post = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups",
        headers=other_headers,
        json={"description": "Invasão"},
    )
    assert forbidden_post.status_code == 403

    cross_ws_list = await client.get(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/rfo-checks/{rfo_id}/followups",
        headers=other_headers,
    )
    assert cross_ws_list.status_code == 404

    cross_ws_del = await client.delete(
        f"/api/v1/workspaces/{other_ws_id}/suprimentos/rfo-checks/{rfo_id}/followups/{fu1['id']}",
        headers=other_headers,
    )
    assert cross_ws_del.status_code == 404

    # 6. Delete first followup and verify remaining count in list and bootstrap
    del_resp = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups/{fu1['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 200
    assert del_resp.json() == {"status": "deleted"}

    list_after_del = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/rfo-checks/{rfo_id}/followups",
            headers=headers,
        )
    ).json()
    assert [item["id"] for item in list_after_del] == [fu2["id"]]

    boot_after_del = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    boot_rfo_after = next(
        item for item in boot_after_del["rfo_checks"] if item["id"] == rfo_id
    )
    assert boot_rfo_after["followups_count"] == 1
    assert [item["id"] for item in boot_rfo_after["followups"]] == [fu2["id"]]
