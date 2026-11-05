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
