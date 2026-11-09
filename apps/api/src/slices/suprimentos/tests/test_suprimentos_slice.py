import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"suprimentos_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Suprimentos Tester"},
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
        json={"name": f"Workspace Suprimentos {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_suprimentos_bootstrap_and_atomic_operations_flow(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Bootstrap seeds only Units, Departments, and Operation Types; Depots/Materials/Services start empty
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    assert len(boot["units"]) >= 8
    assert len(boot["departments"]) >= 5
    assert len(boot["operation_types"]) >= 6
    assert len(boot["depots"]) == 0
    assert len(boot["materials"]) == 0
    assert len(boot["services"]) == 0

    # 2. Create P3 Depot and Serialized Material
    depot_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={"name": "Almoxarifado Central BH", "position_level": 3, "city": "Belo Horizonte", "state": "MG"},
    )
    assert depot_resp.status_code == 200
    depot_id = depot_resp.json()["id"]

    mat_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "ONU GPON Dual Band Wi-Fi 6",
            "code": "ONU-AX3000",
            "has_serial_number": True,
            "unit_cost": 185.0,
            "requester_codes": [{"requester_name": "Solicitante Principal", "code": "SAP-9988"}],
        },
    )
    assert mat_resp.status_code == 200
    mat_id = mat_resp.json()["id"]

    # 3. Register ENTRY operation with 2 serial numbers
    op_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/operations",
        headers=headers,
        json={
            "nature": "ENTRY",
            "target_depot_id": depot_id,
            "document_number": "NF-9001",
            "items": [
                {
                    "material_id": mat_id,
                    "quantity": 2,
                    "unit_cost": 185.0,
                    "serial_numbers": ["SN-ONU-001", "SN-ONU-002"],
                }
            ],
        },
    )
    assert op_resp.status_code == 200
    assert op_resp.json()["total_quantity"] == 2.0

    # 4. Verify balance and serials updated atomically
    boot2 = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    assert boot2["kpis"]["total_balance"] == 2.0
    assert boot2["kpis"]["serials_available_count"] == 2

    # 5. Inventory is strictly a physical count: starts counted_qty at 0 and NEVER alters depot balance
    inv_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories",
        headers=headers,
        json={"depot_id": depot_id, "notes": "Contagem física mensal"},
    )
    assert inv_resp.status_code == 200
    inv_data = inv_resp.json()
    inv_id = inv_data["id"]
    assert inv_data["status"] == "IN_PROGRESS"
    assert inv_data["items_snapshot"][0]["expected_qty"] == 2.0
    assert inv_data["items_snapshot"][0]["requester_qty"] == 0.0
    assert inv_data["items_snapshot"][0]["requester_code"] == "SAP-9988"
    assert inv_data["items_snapshot"][0]["counted_qty"] == 0.0
    assert inv_data["items_snapshot"][0]["difference_qty"] == -2.0
    assert inv_data["items_snapshot"][0]["requester_difference_qty"] == 0.0

    # 5.1 Feed isolated Requester Balance (Saldo do Inventário)
    req_bal_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv_id}/requester-balance",
        headers=headers,
        json={
            "items": [{"material_id": mat_id, "requester_qty": 4.0}],
        },
    )
    assert req_bal_resp.status_code == 200
    req_bal_inv = req_bal_resp.json()
    assert req_bal_inv["items_snapshot"][0]["requester_qty"] == 4.0
    assert req_bal_inv["items_snapshot"][0]["requester_difference_qty"] == -4.0

    count_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv_id}/count",
        headers=headers,
        json={
            "items": [{"material_id": mat_id, "counted_qty": 5.0}],
            "close_and_adjust": True,
        },
    )
    assert count_resp.status_code == 200
    closed_inv = count_resp.json()
    assert closed_inv["status"] == "CLOSED"
    assert closed_inv["items_snapshot"][0]["counted_qty"] == 5.0
    assert closed_inv["items_snapshot"][0]["requester_qty"] == 4.0
    assert closed_inv["items_snapshot"][0]["difference_qty"] == 3.0
    assert closed_inv["items_snapshot"][0]["requester_difference_qty"] == 1.0

    # Verify depot balance remains 2.0 (untouched by inventory counting)
    boot3 = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    assert boot3["kpis"]["total_balance"] == 2.0


@pytest.mark.asyncio
async def test_suprimentos_depot_requester_inheritance_and_inventory_material_filtering(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Create a Requester Person with corporate name + trade/profile name (e.g., ALLOHA FIBRA)
    person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "DB3 SERVICOS DE TELECOMUNICACOES S.A",
            "profile_name": "ALLOHA FIBRA",
            "person_type": "PJ",
            "is_requester": True,
        },
    )
    assert person_resp.status_code in (200, 201)
    requester_id = person_resp.json()["id"]

    # 2. Create P1 (with requester_person_id) -> P2 (inherits) -> P3 (inherits)
    p1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "CGM ALLOHA",
            "position_level": 1,
            "requester_person_id": requester_id,
        },
    )
    assert p1_resp.status_code == 200
    p1_id = p1_resp.json()["id"]

    p2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "PR-PA-BELEM",
            "position_level": 2,
            "parent_id": p1_id,
        },
    )
    assert p2_resp.status_code == 200
    p2_data = p2_resp.json()
    assert p2_data["requester_person_id"] == requester_id

    p3_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "PARAUAPEBAS - B2B",
            "code": "20408",
            "position_level": 3,
            "parent_id": p2_data["id"],
        },
    )
    assert p3_resp.status_code == 200
    p3_data = p3_resp.json()
    assert p3_data["requester_person_id"] == requester_id
    assert p3_data["requester_person_name"] == "ALLOHA FIBRA"

    # 3. Create 1 material linked to ALLOHA FIBRA and 1 material NOT linked to ALLOHA FIBRA
    mat_linked_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "CABO OPTICO ASU 80 12FO",
            "code": "MAT-ALLOHA-01",
            "requester_codes": [
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX200237",
                },
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX999999",
                },
            ],
        },
    )
    assert mat_linked_resp.status_code == 200
    mat_linked_id = mat_linked_resp.json()["id"]

    mat_unlinked_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "MATERIAL AVULSO SEM VINCULO",
            "code": "MAT-OTHER-99",
            "requester_codes": [],
        },
    )
    assert mat_unlinked_resp.status_code == 200

    # 4. Open inventory on P3 depot -> must link ALLOHA FIBRA and include only linked material
    inv_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories",
        headers=headers,
        json={"depot_id": p3_data["id"], "notes": "Inventário Alloha"},
    )
    assert inv_resp.status_code == 200
    inv = inv_resp.json()
    assert inv["requester_person_id"] == requester_id
    assert inv["requester_person_name"] == "ALLOHA FIBRA"
    assert inv["material_total"] == 1
    assert len(inv["items_snapshot"]) == 1
    assert inv["items_snapshot"][0]["code"] == "MAT-ALLOHA-01"
    assert inv["items_snapshot"][0]["requester_code"] == "ATFX200237"

    # 5. Reorder requester_codes to promote ATFX999999 as the new Principal code for ALLOHA FIBRA
    upd_mat_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials/{mat_linked_id}",
        headers=headers,
        json={
            "requester_codes": [
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX999999",
                },
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX200237",
                },
            ]
        },
    )
    assert upd_mat_resp.status_code == 200
    assert upd_mat_resp.json()["requester_codes"][0]["code"] == "ATFX999999"

    # Existing open inventory must immediately reflect the new Principal code
    boot_after_reorder = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
        headers=headers,
    )
    assert boot_after_reorder.status_code == 200
    inv_after = next(
        i for i in boot_after_reorder.json()["inventories"] if i["id"] == inv["id"]
    )
    assert inv_after["items_snapshot"][0]["requester_code"] == "ATFX999999"



