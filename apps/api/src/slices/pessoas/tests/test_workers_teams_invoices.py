import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"workers_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Workers Tester"},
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
        json={"name": f"Workspace Workers {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_pessoas_teams_workers_attendances_and_invoices_flow(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # 1. Create Person (Técnico) and Requester Person with legacy_id & profile_name
    tech_person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Carlos Eduardo Silva",
            "profile_name": "CARLOS SILVA (FIBRA)",
            "is_employee": True,
            "legacy_id": 4401,
            "legacy_uuid": "person-4401",
        },
    )
    assert tech_person_resp.status_code == 200
    tech_person = tech_person_resp.json()
    assert tech_person["legacy_id"] == 4401
    tech_person_id = tech_person["id"]

    req_person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Operadora Beta S.A.",
            "profile_name": "OPERADORA BETA",
            "is_requester": True,
        },
    )
    assert req_person_resp.status_code == 200
    req_person_id = req_person_resp.json()["id"]

    # 2. Teams CRUD
    team_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/teams",
        headers=headers,
        json={
            "code": 10,
            "name": "Equipe Backbone MG",
            "phone_whatsapp": "31999990000",
            "cnl": "31000",
            "legacy_id": 12,
        },
    )
    assert team_resp.status_code == 200
    team_id = team_resp.json()["id"]

    team_upd = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/teams/{team_id}",
        headers=headers,
        json={"name": "Equipe Backbone MG-01"},
    )
    assert team_upd.status_code == 200
    assert team_upd.json()["name"] == "Equipe Backbone MG-01"

    # 3. Workers CRUD (verifying profile_name prioritization)
    worker_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/workers",
        headers=headers,
        json={
            "person_id": tech_person_id,
            "team_id": team_id,
            "requester_exclusive_person_id": req_person_id,
            "code": 101,
            "name": "Carlos Fibra",
            "city": "Belo Horizonte",
            "contract_type": 1,
            "has_ot": True,
            "balance_start_amount": 500.0,
            "legacy_id": 880,
        },
    )
    assert worker_resp.status_code == 200
    worker = worker_resp.json()
    assert worker["person_name"] == "CARLOS SILVA (FIBRA)"
    assert worker["requester_exclusive_person_name"] == "OPERADORA BETA"
    assert worker["team_name"] == "Equipe Backbone MG-01"
    assert worker["balance_current_amount"] == 500.0
    worker_id = worker["id"]

    # 4. Attendance (Ponto)
    att_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-attendances",
        headers=headers,
        json={"worker_id": worker_id, "notes": "Início de turno em campo"},
    )
    assert att_resp.status_code == 200
    att = att_resp.json()
    assert att["worker_name"] == "Carlos Fibra"
    att_id = att["id"]

    # Worker attendance_status updated
    workers_list = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/pessoas/workers?team_id={team_id}",
            headers=headers,
        )
    ).json()
    assert len(workers_list) == 1
    assert workers_list[0]["attendance_status"] is True

    # 5. Invoice Types CRUD
    it_credit_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoice-types",
        headers=headers,
        json={"name": "Produção O.S.", "operation_type": 1},
    )
    assert it_credit_resp.status_code == 200
    it_credit_id = it_credit_resp.json()["id"]

    it_debit_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoice-types",
        headers=headers,
        json={"name": "Adiantamento / Vale", "operation_type": 0},
    )
    assert it_debit_resp.status_code == 200
    it_debit_id = it_debit_resp.json()["id"]

    # 6. Worker Invoices CRUD + Approve + Pay
    inv1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices",
        headers=headers,
        json={
            "worker_id": worker_id,
            "invoice_type_id": it_credit_id,
            "description": "Fechamento O.S. AC-001",
            "amount": 350.0,
            "transaction_date": "2026-12-16",
        },
    )
    assert inv1_resp.status_code == 200
    inv1 = inv1_resp.json()
    assert inv1["operation_id"] == 1
    assert inv1["approval_status"] == 1
    assert inv1["paid_status"] == -1
    inv1_id = inv1["id"]

    inv2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices",
        headers=headers,
        json={
            "worker_id": worker_id,
            "invoice_type_id": it_debit_id,
            "description": "Vale combustível",
            "amount": 100.0,
        },
    )
    assert inv2_resp.status_code == 200
    inv2_id = inv2_resp.json()["id"]
    assert inv2_resp.json()["operation_id"] == 0

    # Approve inv1
    app_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices/{inv1_id}/approve",
        headers=headers,
        json={"approval_status": 2, "approval_note": "Conferido pelo backoffice"},
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["approval_status"] == 2
    assert app_resp.json()["approval_status_label"] == "Aprovado"

    # Pay inv1
    pay_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices/{inv1_id}/pay",
        headers=headers,
        json={"paid_status": 1, "reference_code": "PIX-9988"},
    )
    assert pay_resp.status_code == 200
    assert pay_resp.json()["paid_status"] == 1
    assert pay_resp.json()["paid_status_label"] == "Pago"

    # Reject inv2 and verify pay is blocked
    rej_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices/{inv2_id}/approve",
        headers=headers,
        json={"approved": False, "approval_note": "Sem comprovante"},
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["approval_status"] == 3

    blocked_pay = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices/{inv2_id}/pay",
        headers=headers,
        json={"paid_status": 1},
    )
    assert blocked_pay.status_code == 400

    # 7. Workers Bootstrap KPIs & profile_name priority
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/workers/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    assert boot["kpis"]["teams_total"] == 1
    assert boot["kpis"]["workers_total"] == 1
    assert boot["kpis"]["workers_present_today"] == 1
    assert boot["kpis"]["attendances_total"] == 1
    assert boot["kpis"]["invoices_total"] == 2
    assert boot["kpis"]["invoices_paid_amount"] == 350.0
    assert boot["workers"][0]["balance_current_amount"] == 750.0  # 500 + 350 - 100
    assert any(r["id"] == req_person_id and r["name"] == "OPERADORA BETA" for r in boot["requesters"])

    # 8. Cross-workspace isolation
    cross_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/workers/bootstrap",
        headers=other_headers,
    )
    assert cross_resp.status_code == 403

    cross_inv = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/pessoas/worker-invoices",
        headers=other_headers,
        json={"worker_id": worker_id, "amount": 50.0},
    )
    assert cross_inv.status_code == 404

    # 9. Deletes
    assert (
        await client.delete(
            f"/api/v1/workspaces/{workspace_id}/pessoas/worker-attendances/{att_id}",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoices/{inv2_id}",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/v1/workspaces/{workspace_id}/pessoas/worker-invoice-types/{it_debit_id}",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/v1/workspaces/{workspace_id}/pessoas/workers/{worker_id}",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/v1/workspaces/{workspace_id}/pessoas/teams/{team_id}",
            headers=headers,
        )
    ).status_code == 200
