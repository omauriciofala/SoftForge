import uuid
from datetime import date, timedelta

import pytest
from httpx import AsyncClient


async def _setup_workspace_with_person(client: AsyncClient) -> tuple[str, dict[str, str], str]:
    email = f"fin_person_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Fin Person Tester"},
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
        json={"name": "WS Fin Person Overview"},
        headers=headers,
    )
    assert ws.status_code == 201
    workspace_id = ws.json()["id"]

    # Pessoa criada sem is_customer/is_supplier para validar provisionamento automático de FinancasParty
    person = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={"name": "Contato Sem Party Ltda", "person_type": "PJ", "is_contact": True},
        headers=headers,
    )
    assert person.status_code == 200
    person_data = person.json()
    assert person_data["financas_party_id"] is None
    return workspace_id, headers, person_data["id"]


@pytest.mark.asyncio
async def test_financas_person_overview_and_auto_party_provision(client: AsyncClient) -> None:
    workspace_id, headers, person_id = await _setup_workspace_with_person(client)

    # 1. Overview inicial vazio (sem FinancasParty ainda)
    empty_ov = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/person/{person_id}/overview?summary_only=true",
        headers=headers,
    )
    assert empty_ov.status_code == 200
    empty_json = empty_ov.json()
    assert empty_json["party_id"] is None
    assert empty_json["kpis"]["total_count"] == 0
    assert empty_json["entries"] == []

    # 2. Cria título vencido a receber direto para a Pessoa -> provisiona FinancasParty automaticamente
    past_due = (date.today() - timedelta(days=5)).isoformat()
    create_rec = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/person/{person_id}/entries",
        json={
            "entry_type": "receivable",
            "description": "Mensalidade Fibra Empresarial",
            "due_date": past_due,
            "original_amount": 350.0,
        },
        headers=headers,
    )
    assert create_rec.status_code == 200
    entry_id = create_rec.json()["id"]

    # Confirma que a Pessoa agora possui financas_party_id vinculado
    person_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
        headers=headers,
    )
    assert person_after.status_code == 200
    assert person_after.json()["financas_party_id"] is not None

    # 3. Cria também um título a pagar em aberto futuro
    future_due = (date.today() + timedelta(days=10)).isoformat()
    create_pay = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/person/{person_id}/entries",
        json={
            "entry_type": "payable",
            "description": "Reembolso Instalação",
            "due_date": future_due,
            "original_amount": 120.0,
        },
        headers=headers,
    )
    assert create_pay.status_code == 200

    # 4. Summary-only deve retornar KPIs sem entries nem deps
    summary_ov = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/person/{person_id}/overview?summary_only=true",
        headers=headers,
    )
    assert summary_ov.status_code == 200
    s_data = summary_ov.json()
    assert s_data["kpis"]["overdue_count"] == 1
    assert s_data["kpis"]["overdue_amount"] == 350.0
    assert s_data["kpis"]["open_receivable"] == 350.0
    assert s_data["kpis"]["open_payable"] == 120.0
    assert s_data["entries"] == []
    assert s_data["deps"] == {}

    # 5. Overview completo retorna entries e deps; baixa reduz overdue_count para 0
    full_ov = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/person/{person_id}/overview",
        headers=headers,
    )
    assert full_ov.status_code == 200
    f_data = full_ov.json()
    assert len(f_data["entries"]) == 2
    assert len(f_data["deps"]["accounts"]) >= 1
    account_id = f_data["deps"]["accounts"][0]["id"]

    settle = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{entry_id}/settlements",
        json={
            "account_id": account_id,
            "principal_amount": 350.0,
        },
        headers=headers,
    )
    assert settle.status_code == 200

    summary_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/person/{person_id}/overview?summary_only=true",
        headers=headers,
    )
    assert summary_after.status_code == 200
    assert summary_after.json()["kpis"]["overdue_count"] == 0
    assert summary_after.json()["kpis"]["paid_total"] == 350.0
