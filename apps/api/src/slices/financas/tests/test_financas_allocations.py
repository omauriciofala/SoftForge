import uuid
from datetime import date

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    email = f"fin_alloc_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Fin Alloc Tester"},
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
        json={"name": f"WS Alloc {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


async def _setup_cats_and_ccs(
    client: AsyncClient, ws_id: str, headers: dict[str, str]
) -> dict[str, str]:
    # Garante defaults e cria 2 categorias folha + 1 categoria pai + 2 centros de custo
    g = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={"code": "9.1", "name": "GRUPO TESTE RATEIO", "category_type": "expense"},
        headers=headers,
    )
    assert g.status_code == 200
    group_id = g.json()["id"]

    c1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={"code": "9.1.01", "name": "Energia Rateio", "category_type": "expense", "parent_id": group_id},
        headers=headers,
    )
    assert c1.status_code == 200
    c2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/categories",
        json={"code": "9.1.02", "name": "Agua Rateio", "category_type": "expense", "parent_id": group_id},
        headers=headers,
    )
    assert c2.status_code == 200

    cc1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/cost-centers",
        json={"code": "CC-91", "name": "Matriz Rateio"},
        headers=headers,
    )
    assert cc1.status_code == 200
    cc2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/cost-centers",
        json={"code": "CC-92", "name": "Filial Rateio"},
        headers=headers,
    )
    assert cc2.status_code == 200

    accs = await client.get(f"/api/v1/workspaces/{ws_id}/financas/accounts", headers=headers)
    assert accs.status_code == 200
    acc_id = accs.json()["rows"][0]["id"]

    return {
        "group_id": group_id,
        "cat1": c1.json()["id"],
        "cat2": c2.json()["id"],
        "cc1": cc1.json()["id"],
        "cc2": cc2.json()["id"],
        "account_id": acc_id,
    }


@pytest.mark.asyncio
async def test_financas_allocations_crud_aggregations_and_filters(client: AsyncClient) -> None:
    ws_id, headers = await _setup_workspace(client)
    deps = await _setup_cats_and_ccs(client, ws_id, headers)
    today = date.today().isoformat()
    period = today[:7]

    # 1. Rejeita rateio com soma divergente
    bad_sum = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Rateio Invalido",
            "due_date": today,
            "original_amount": 100.0,
            "allocations": [
                {"category_id": deps["cat1"], "cost_center_id": deps["cc1"], "amount": 50.0},
                {"category_id": deps["cat2"], "cost_center_id": deps["cc2"], "amount": 30.0},
            ],
        },
        headers=headers,
    )
    assert bad_sum.status_code == 400

    # 2. Rejeita categoria não-folha no rateio
    bad_parent = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Rateio Pai",
            "due_date": today,
            "original_amount": 100.0,
            "allocations": [
                {"category_id": deps["group_id"], "cost_center_id": deps["cc1"], "amount": 100.0},
            ],
        },
        headers=headers,
    )
    assert bad_parent.status_code == 400

    # 3. Cria título com múltiplos rateios (70/30) e baixa integral na hora
    created = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Conta de Utilidades Rateada",
            "due_date": today,
            "original_amount": 100.0,
            "account_id": deps["account_id"],
            "settle_now": True,
            "allocations": [
                {"category_id": deps["cat1"], "cost_center_id": deps["cc1"], "amount": 70.0},
                {"category_id": deps["cat2"], "cost_center_id": deps["cc2"], "amount": 30.0},
            ],
        },
        headers=headers,
    )
    assert created.status_code == 200
    entry_id = created.json()["id"]

    # 4. Listagem filtrada pela categoria secundária (cat2) e centro de custo secundário (cc2)
    by_cat2 = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/entries?entry_type=payable&period={period}&category_id={deps['cat2']}",
        headers=headers,
    )
    assert by_cat2.status_code == 200
    rows_cat2 = by_cat2.json()["rows"]
    assert len(rows_cat2) == 1
    row = rows_cat2[0]
    assert row["id"] == entry_id
    assert row["category_id"] == deps["cat1"]  # principal (maior valor)
    assert row["cost_center_id"] == deps["cc1"]
    assert row["has_multiple_allocations"] is True
    assert len(row["allocations"]) == 2

    by_cc2 = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/entries?entry_type=payable&period={period}&cost_center_id={deps['cc2']}",
        headers=headers,
    )
    assert by_cc2.status_code == 200
    assert len(by_cc2.json()["rows"]) == 1

    # 5. Extrato e Fluxo de Caixa proporcional por filtro secundário
    stmt_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/statement?period={period}&category_id={deps['cat2']}",
        headers=headers,
    )
    assert stmt_resp.status_code == 200
    assert len(stmt_resp.json()["rows"]) == 1
    assert stmt_resp.json()["rows"][0]["allocations_count"] == 2

    cf_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/cash-flow?period={period}&category_id={deps['cat2']}",
        headers=headers,
    )
    assert cf_resp.status_code == 200
    cf_rows = cf_resp.json()["rows"]
    assert len(cf_rows) == 1
    assert cf_rows[0]["amount"] == 30.0

    # 6. Agregações em Categorias e Centros de Custo sem dupla contagem
    cats_resp = await client.get(f"/api/v1/workspaces/{ws_id}/financas/categories", headers=headers)
    assert cats_resp.status_code == 200
    cats_by_id = {c["id"]: c for c in cats_resp.json()}
    assert cats_by_id[deps["cat1"]]["entries_count"] == 1
    assert cats_by_id[deps["cat1"]]["total_amount"] == 70.0
    assert cats_by_id[deps["cat2"]]["entries_count"] == 1
    assert cats_by_id[deps["cat2"]]["total_amount"] == 30.0
    assert cats_by_id[deps["group_id"]]["consolidated_total_amount"] == 100.0

    ccs_resp = await client.get(f"/api/v1/workspaces/{ws_id}/financas/cost-centers", headers=headers)
    assert ccs_resp.status_code == 200
    ccs_by_id = {c["id"]: c for c in ccs_resp.json()}
    assert ccs_by_id[deps["cc1"]]["entries_count"] == 1
    assert ccs_by_id[deps["cc1"]]["total_expenses"] == 70.0
    assert ccs_by_id[deps["cc2"]]["entries_count"] == 1
    assert ccs_by_id[deps["cc2"]]["total_expenses"] == 30.0

    # 7. Proteção contra exclusão de categoria/centro de custo usado apenas na linha secundária
    del_cat2 = await client.delete(
        f"/api/v1/workspaces/{ws_id}/financas/categories/{deps['cat2']}",
        headers=headers,
    )
    assert del_cat2.status_code == 400
    del_cc2 = await client.delete(
        f"/api/v1/workspaces/{ws_id}/financas/cost-centers/{deps['cc2']}",
        headers=headers,
    )
    assert del_cc2.status_code == 400

    # 8. Edição para modo simples (allocations=[]) limpa os rateios
    upd = await client.patch(
        f"/api/v1/workspaces/{ws_id}/financas/entries/{entry_id}",
        json={"category_id": deps["cat1"], "cost_center_id": deps["cc1"], "allocations": []},
        headers=headers,
    )
    assert upd.status_code == 200

    by_cat2_after = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/entries?entry_type=payable&period={period}&category_id={deps['cat2']}",
        headers=headers,
    )
    assert by_cat2_after.status_code == 200
    assert len(by_cat2_after.json()["rows"]) == 0


@pytest.mark.asyncio
async def test_financas_allocations_installments_and_tenant_isolation(client: AsyncClient) -> None:
    ws_id, headers = await _setup_workspace(client)
    deps = await _setup_cats_and_ccs(client, ws_id, headers)
    ws2_id, headers2 = await _setup_workspace(client)
    today = date.today().isoformat()

    # Parcelamento divide 300 em 3x100 com rateio 60/40
    res = await client.post(
        f"/api/v1/workspaces/{ws_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Seguro Anual",
            "due_date": today,
            "original_amount": 300.0,
            "recurrence_type": "installment",
            "installment_total": 3,
            "installment_value_mode": "divide",
            "allocations": [
                {"category_id": deps["cat1"], "cost_center_id": deps["cc1"], "amount": 180.0},
                {"category_id": deps["cat2"], "cost_center_id": deps["cc2"], "amount": 120.0},
            ],
        },
        headers=headers,
    )
    assert res.status_code == 200
    assert res.json()["created_count"] == 3

    listed = await client.get(
        f"/api/v1/workspaces/{ws_id}/financas/entries?entry_type=payable&period=all",
        headers=headers,
    )
    assert listed.status_code == 200
    rows = listed.json()["rows"]
    assert len(rows) == 3
    for row in rows:
        assert row["original_amount"] == 100.0
        allocs = sorted(row["allocations"], key=lambda a: a["amount"], reverse=True)
        assert [a["amount"] for a in allocs] == [60.0, 40.0]

    # Isolamento multi-tenant: outro workspace não vê esses lançamentos nem pode usar o centro de custo do ws1
    other_list = await client.get(
        f"/api/v1/workspaces/{ws2_id}/financas/entries?entry_type=payable&period=all",
        headers=headers2,
    )
    assert other_list.status_code == 200
    assert len(other_list.json()["rows"]) == 0

    cross_tenant = await client.post(
        f"/api/v1/workspaces/{ws2_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Cross Tenant",
            "due_date": today,
            "original_amount": 50.0,
            "allocations": [
                {"cost_center_id": deps["cc1"], "amount": 50.0},
            ],
        },
        headers=headers2,
    )
    assert cross_tenant.status_code == 400
