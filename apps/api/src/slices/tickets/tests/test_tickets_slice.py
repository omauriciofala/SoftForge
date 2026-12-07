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

    # 1. Bootstrap seeds only auxiliary cadastros (no fictitious operational records)
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    assert len(boot["categories"]) >= 6
    assert len(boot["segments"]) >= 5
    assert len(boot["channels"]) >= 5
    assert len(boot["status_configs"]) >= 10
    assert len(boot["task_templates"]) >= 4
    assert len(boot["tickets"]) == 0
    assert len(boot["tasks"]) == 0
    assert len(boot["field_occurs"]) == 0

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


@pytest.mark.asyncio
async def test_tickets_categories_crud_sync_and_delete_protection(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_workspace_id, other_headers = await _setup_workspace(client)

    # 1. Create custom category (code normalized to uppercase)
    create_cat = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/categories",
        headers=headers,
        json={
            "code": "iot",
            "name": "Rede IoT / LoRaWAN",
            "description": "Sensores de campo e telemetria",
            "is_active": True,
        },
    )
    assert create_cat.status_code == 200
    cat = create_cat.json()
    assert cat["code"] == "IOT"
    cat_id = cat["id"]

    # 2. Multi-tenant isolation: another workspace/user cannot update or delete this category
    cross_upd = await client.put(
        f"/api/v1/workspaces/{other_workspace_id}/tickets/categories/{cat_id}",
        headers=other_headers,
        json={"name": "Invasão"},
    )
    assert cross_upd.status_code in (403, 404)

    cross_user_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/categories/{cat_id}",
        headers=other_headers,
        json={"name": "Invasão"},
    )
    assert cross_user_upd.status_code in (403, 404)

    # 3. Create segment referencing custom category "IOT"
    create_seg = await client.post(
        f"/api/v1/workspaces/{workspace_id}/tickets/segments",
        headers=headers,
        json={
            "code": "SEG-IOT",
            "name": "Segmento IoT Campo",
            "category_type": "IOT",
            "sla_hours": 12,
            "is_active": True,
        },
    )
    assert create_seg.status_code == 200
    seg_id = create_seg.json()["id"]

    # 4. Update category code -> automatically propagates to linked segments
    upd_cat = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/categories/{cat_id}",
        headers=headers,
        json={"code": "IOT-LPWAN", "name": "IoT / LPWAN"},
    )
    assert upd_cat.status_code == 200
    assert upd_cat.json()["code"] == "IOT-LPWAN"

    boot_after_upd = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
            headers=headers,
        )
    ).json()
    updated_seg = next(s for s in boot_after_upd["segments"] if s["id"] == seg_id)
    assert updated_seg["category_type"] == "IOT-LPWAN"

    # 5. Blocking delete with HTTP 409 while segment is linked
    blocked_del = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/categories/{cat_id}",
        headers=headers,
    )
    assert blocked_del.status_code == 409
    assert "segmento" in blocked_del.json()["detail"].lower()

    # 6. Reassign segment to B2B, then delete succeeds cleanly
    re_seg = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tickets/segments/{seg_id}",
        headers=headers,
        json={"category_type": "B2B"},
    )
    assert re_seg.status_code == 200

    ok_del = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/tickets/categories/{cat_id}",
        headers=headers,
    )
    assert ok_del.status_code == 204


@pytest.mark.asyncio
async def test_tickets_bootstrap_exposes_customer_profile_name_and_depot_requester_link(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Cria Solicitante (is_customer=True, profile_name preenchido) e Colaborador (is_customer=False)
    req_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "DB3 SERVICOS DE TELECOMUNICACOES S.A",
            "profile_name": "ALLOHA FIBRA",
            "person_type": "PJ",
            "is_customer": True,
        },
    )
    assert req_resp.status_code in (200, 201)
    requester_id = req_resp.json()["id"]

    emp_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Tecnico Campo Interno",
            "person_type": "PF",
            "is_customer": False,
            "is_employee": True,
        },
    )
    assert emp_resp.status_code in (200, 201)
    employee_id = emp_resp.json()["id"]

    # 2. Cria depósito vinculado ao Solicitante
    depot_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "code": "DEP-ALLOHA-01",
            "name": "POP Belem Central",
            "position_level": 3,
            "requester_person_id": requester_id,
        },
    )
    assert depot_resp.status_code in (200, 201)
    depot_id = depot_resp.json()["id"]

    # 3. Bootstrap deve retornar is_customer correto, profile_name prioritário e requester_person_id no depósito
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/tickets/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()

    req_opt = next(p for p in boot["persons"] if p["id"] == requester_id)
    assert req_opt["is_customer"] is True
    assert req_opt["name"] == "ALLOHA FIBRA"
    assert req_opt["subtitle"] == "DB3 SERVICOS DE TELECOMUNICACOES S.A"

    emp_opt = next(p for p in boot["persons"] if p["id"] == employee_id)
    assert emp_opt["is_customer"] is False

    dep_opt = next(d for d in boot["depots"] if d["id"] == depot_id)
    assert dep_opt["requester_person_id"] == requester_id

