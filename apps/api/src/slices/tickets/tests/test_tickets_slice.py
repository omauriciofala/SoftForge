import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"tickets_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Tickets Tester"},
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
        json={"name": f"Workspace Tickets {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_tickets_bootstrap_seed_and_360_dispatch_flow(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Bootstrap seeds auxiliary cadastros AND demo Chamados, Tarefas & Acionamentos
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    assert len(boot["segments"]) >= 5
    assert len(boot["channels"]) >= 5
    assert len(boot["status_configs"]) >= 10
    assert len(boot["task_templates"]) >= 4
    assert len(boot["tickets"]) >= 4
    assert len(boot["tasks"]) >= 4
    assert len(boot["field_occurs"]) >= 4

    # 2. Create a Chamado with automatic Field Occur dispatch + BackOffice Task creation
    seg_id = boot["segments"][0]["id"]
    ch_id = boot["channels"][0]["id"]
    tck_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/items",
        headers=headers,
        json={
            "title": "Falha de Enlace Óptico POP Norte — POP Leste",
            "description": "Los of Signal detectado na porta 1/1/4.",
            "priority": "CRITICAL",
            "segment_id": seg_id,
            "channel_id": ch_id,
            "city": "Belo Horizonte",
            "state": "MG",
            "dispatch_field_occur": True,
            "create_backoffice_task": True,
        },
    )
    assert tck_resp.status_code == 200
    tck = tck_resp.json()
    assert tck["status"] == "WAITING_FIELD"

    # 3. Verify Field Occur and BackOffice Task were linked to the Chamado
    boot2 = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
            headers=headers,
        )
    ).json()
    created_tck = next(x for x in boot2["tickets"] if x["id"] == tck["id"])
    assert created_tck["occurs_count"] == 1
    assert created_tck["tasks_count"] == 1
    assert len(created_tck["timeline"]) >= 3

    # 4. Create a Suprimentos Material and apply it to the Field Occur (syncing RFO Check)
    mat_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={"name": "Cordão Óptico Duplex LC/UPC 3m", "code": "CRD-LC-3M", "unit_cost": 35.0},
    )
    assert mat_resp.status_code == 200
    mat_id = mat_resp.json()["id"]

    occur = next(x for x in boot2["field_occurs"] if x["ticket_id"] == tck["id"])
    apply_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/occurs/{occur['id']}/apply-material",
        headers=headers,
        json={"material_id": mat_id, "quantity": 2.0, "notes": "Substituição de cordão rompido no DIO"},
    )
    assert apply_resp.status_code == 200
    assert len(apply_resp.json()["applied_materials"]) == 1

    # Verify RFO Check was automatically created in Suprimentos
    sup_boot = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    assert any(r["work_order_ref"] == occur["protocol"] for r in sup_boot["rfo_checks"])
