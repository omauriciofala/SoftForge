import uuid
from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.financas.models import FinancasEntry
from src.slices.financas.service import _advance_date_iso, _recalculate_entry_totals, _resolve_period_bounds


def test_financas_period_and_recurrence_helpers() -> None:
    period, start, end = _resolve_period_bounds("2026-11")
    assert period == "2026-11"
    assert start == "2026-11-01"
    assert end == "2026-11-30"

    ref = date(2026, 12, 20)  # domingo
    assert _resolve_period_bounds("today", today=ref) == ("2026-12-20", "2026-12-20", "2026-12-20")
    assert _resolve_period_bounds("2026-12-20", today=ref) == ("2026-12-20", "2026-12-20", "2026-12-20")
    assert _resolve_period_bounds("this_week", today=ref) == ("week:2026-12-14", "2026-12-14", "2026-12-20")
    assert _resolve_period_bounds("week:2026-12-14", today=ref) == ("week:2026-12-14", "2026-12-14", "2026-12-20")
    assert _resolve_period_bounds("week:2026-12-16", today=ref) == ("week:2026-12-14", "2026-12-14", "2026-12-20")
    assert _resolve_period_bounds("last_30_days", today=ref) == ("last_30_days", "2026-11-21", "2026-12-20")
    assert _resolve_period_bounds("last_12_months", today=ref) == ("last_12_months", "2025-12-20", "2026-12-20")
    assert _resolve_period_bounds("last_12_months", today=date(2024, 2, 29)) == (
        "last_12_months",
        "2023-02-28",
        "2024-02-29",
    )
    assert _resolve_period_bounds("2026-12-01..2026-12-15", today=ref) == (
        "2026-12-01..2026-12-15",
        "2026-12-01",
        "2026-12-15",
    )
    assert _resolve_period_bounds("2026-12-15..2026-12-01", today=ref) == (
        "2026-12-01..2026-12-15",
        "2026-12-01",
        "2026-12-15",
    )
    assert _resolve_period_bounds(None, date_from="2026-12-05", date_to="2026-12-10", today=ref) == (
        "2026-12-05..2026-12-10",
        "2026-12-05",
        "2026-12-10",
    )

    assert _advance_date_iso("2026-01-31", 1, "monthly") == "2026-02-28"
    assert _advance_date_iso("2026-11-05", 2, "weekly") == "2026-11-19"
    assert _advance_date_iso("2026-11-05", 1, "yearly") == "2027-11-05"


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"financas_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Financas Tester"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Financas"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_financas_endpoints_http(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    cf_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/cash-flow",
        headers=headers,
    )
    assert cf_resp.status_code == 200
    assert "metrics" in cf_resp.json()

    acc_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        headers=headers,
    )
    assert acc_resp.status_code == 200
    assert "metrics" in acc_resp.json()


@pytest.mark.asyncio
async def test_financas_fee_account_types_and_cancelled_filter(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Novos tipos de conta (savings, investment, digital_wallet)
    for acc_type, name in [
        ("savings", "Poupança Reserva"),
        ("investment", "CDB Liquidez Diária"),
        ("digital_wallet", "Conta Asaas Digital"),
    ]:
        created_acc = await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/accounts",
            json={
                "name": name,
                "account_type": acc_type,
                "initial_balance": 100.0,
            },
            headers=headers,
        )
        assert created_acc.status_code == 200
        assert created_acc.json()["account_type"] == acc_type

    overview = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        headers=headers,
    )
    assert overview.status_code == 200
    assert overview.json()["metrics"]["immediate_liquidity"] == 300.0
    wallet = next(r for r in overview.json()["rows"] if r["account_type"] == "digital_wallet")
    assert wallet["account_type_label"] == "Carteira Digital"

    # 2. Baixa de recebível com taxa (fee_amount) desconta do líquido no caixa sem deixar saldo aberto
    entry_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "receivable",
            "description": "Venda Boleto c/ Tarifa",
            "account_id": wallet["id"],
            "due_date": "2026-12-10",
            "original_amount": 100.0,
        },
        headers=headers,
    )
    assert entry_res.status_code == 200
    entry_id = entry_res.json()["id"]

    settle_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{entry_id}/settlements",
        json={
            "account_id": wallet["id"],
            "settlement_date": "2026-12-10",
            "principal_amount": 100.0,
            "fee_amount": 3.5,
        },
        headers=headers,
    )
    assert settle_res.status_code == 200
    assert settle_res.json()["entry_status"] == "paid"
    assert settle_res.json()["balance_amount"] == 0.0
    assert settle_res.json()["paid_amount"] == 96.5

    entries_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=receivable&period=2026-12",
        headers=headers,
    )
    assert entries_list.status_code == 200
    row = entries_list.json()["rows"][0]
    assert row["fee_amount"] == 3.5
    assert row["paid_amount"] == 96.5
    assert row["settlements"][0]["fee_amount"] == 3.5

    # 3. Título cancelado preservado em status_tab="cancelled" sem contaminar KPIs ativos
    cancelled_entry = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "receivable",
            "description": "Fatura Perdida",
            "due_date": "2026-12-15",
            "original_amount": 250.0,
        },
        headers=headers,
    )
    assert cancelled_entry.status_code == 200
    c_id = cancelled_entry.json()["id"]

    await db_session.execute(
        update(FinancasEntry)
        .where(FinancasEntry.id == uuid.UUID(c_id))
        .values(status="cancelled")
    )
    c_obj = await db_session.get(FinancasEntry, uuid.UUID(c_id))
    assert c_obj is not None
    await _recalculate_entry_totals(db_session, uuid.UUID(workspace_id), c_obj)
    assert c_obj.status == "cancelled"
    await db_session.commit()

    active_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=receivable&period=2026-12&status_tab=all",
        headers=headers,
    )
    assert active_list.status_code == 200
    assert active_list.json()["metrics"]["total_count"] == 1
    assert active_list.json()["metrics"]["cancelled_count"] == 1

    cancelled_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=receivable&period=2026-12&status_tab=cancelled",
        headers=headers,
    )
    assert cancelled_list.status_code == 200
    assert len(cancelled_list.json()["rows"]) == 1
    assert cancelled_list.json()["rows"][0]["status"] == "cancelled"

    # 4. Novos formatos de período personalizado em entries, statement e cash-flow
    custom_entries_in = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=receivable&period=2026-12-08..2026-12-12",
        headers=headers,
    )
    assert custom_entries_in.status_code == 200
    assert custom_entries_in.json()["metrics"]["total_count"] == 1

    custom_entries_out = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=receivable&period=2026-12-01..2026-12-05",
        headers=headers,
    )
    assert custom_entries_out.status_code == 200
    assert custom_entries_out.json()["metrics"]["total_count"] == 0

    custom_entries_q = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=receivable&date_from=2026-12-09&date_to=2026-12-11",
        headers=headers,
    )
    assert custom_entries_q.status_code == 200
    assert custom_entries_q.json()["metrics"]["total_count"] == 1

    stmt_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/statement?period=2026-12-09..2026-12-11",
        headers=headers,
    )
    assert stmt_res.status_code == 200
    assert len(stmt_res.json()["rows"]) == 1

    stmt_empty = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/statement?period=2026-12-01..2026-12-05",
        headers=headers,
    )
    assert stmt_empty.status_code == 200
    assert len(stmt_empty.json()["rows"]) == 0

    cf_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/cash-flow?period=2026-12-09..2026-12-11",
        headers=headers,
    )
    assert cf_res.status_code == 200
    assert cf_res.json()["filters"]["period"] == "2026-12-09..2026-12-11"
    assert len(cf_res.json()["rows"]) == 1

    cf_week = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/cash-flow?period=week:2026-12-07",
        headers=headers,
    )
    assert cf_week.status_code == 200
    assert cf_week.json()["filters"]["period"] == "week:2026-12-07"
    assert len(cf_week.json()["rows"]) == 1

    cf_last30 = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/cash-flow?period=last_30_days",
        headers=headers,
    )
    assert cf_last30.status_code == 200
    assert cf_last30.json()["filters"]["period"] == "last_30_days"


@pytest.mark.asyncio
async def test_financas_overview_endpoint(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    import calendar
    from datetime import timedelta

    workspace_id, headers = await _setup_workspace(client)
    _, other_headers = await _setup_workspace(client)

    today = date.today()
    today_iso = today.isoformat()
    prev_month_overdue = (today.replace(day=1) - timedelta(days=5)).isoformat()
    last_day = calendar.monthrange(today.year, today.month)[1]
    month_end = date(today.year, today.month, last_day)
    has_rest_of_month = today < month_end
    rest_of_month_iso = month_end.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()

    # 1. Contas: conta corrente ativa (saldo 1.000) + cartão de crédito (fatura em aberto 300)
    cc_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Banco Alpha", "account_type": "checking", "initial_balance": 1000.0},
        headers=headers,
    )
    assert cc_resp.status_code == 200
    checking_id = cc_resp.json()["id"]

    card_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Cartão Corporativo", "account_type": "credit_card", "credit_limit": 5000.0},
        headers=headers,
    )
    assert card_resp.status_code == 200
    card_id = card_resp.json()["id"]

    # 2. Títulos a receber: vencido de mês anterior (400), hoje (250), restante do mês (150), cancelado (999)
    for payload in [
        {
            "entry_type": "receivable",
            "description": "Rec vencido mês anterior",
            "account_id": checking_id,
            "competence_date": prev_month_overdue,
            "due_date": prev_month_overdue,
            "original_amount": 400.0,
        },
        {
            "entry_type": "receivable",
            "description": "Rec vence hoje",
            "account_id": checking_id,
            "competence_date": today_iso,
            "due_date": today_iso,
            "original_amount": 250.0,
        },
        {
            "entry_type": "receivable",
            "description": "Rec já recebido hoje",
            "account_id": checking_id,
            "competence_date": today_iso,
            "due_date": today_iso,
            "original_amount": 100.0,
            "settle_now": True,
            "settlement_date": today_iso,
        },
    ]:
        r = await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/entries",
            json=payload,
            headers=headers,
        )
        assert r.status_code == 200

    if has_rest_of_month:
        r_rest = await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/entries",
            json={
                "entry_type": "receivable",
                "description": "Rec restante do mês",
                "account_id": checking_id,
                "competence_date": rest_of_month_iso,
                "due_date": rest_of_month_iso,
                "original_amount": 150.0,
            },
            headers=headers,
        )
        assert r_rest.status_code == 200

    cancelled_r = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "receivable",
            "description": "Rec cancelado",
            "account_id": checking_id,
            "competence_date": today_iso,
            "due_date": today_iso,
            "original_amount": 999.0,
        },
        headers=headers,
    )
    assert cancelled_r.status_code == 200
    cancelled_id = uuid.UUID(cancelled_r.json()["id"])
    await db_session.execute(
        update(FinancasEntry).where(FinancasEntry.id == cancelled_id).values(status="cancelled")
    )
    await db_session.commit()

    # 3. Títulos a pagar: vencido (500), hoje na conta corrente (120), hoje no cartão (300 - fora do total de contas)
    for payload in [
        {
            "entry_type": "payable",
            "description": "Pag vencido",
            "account_id": checking_id,
            "competence_date": prev_month_overdue,
            "due_date": prev_month_overdue,
            "original_amount": 500.0,
        },
        {
            "entry_type": "payable",
            "description": "Pag vence hoje",
            "account_id": checking_id,
            "competence_date": today_iso,
            "due_date": today_iso,
            "original_amount": 120.0,
        },
        {
            "entry_type": "payable",
            "description": "Fatura cartão",
            "account_id": card_id,
            "competence_date": today_iso,
            "due_date": tomorrow_iso if has_rest_of_month else today_iso,
            "original_amount": 300.0,
        },
    ]:
        p = await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/entries",
            json=payload,
            headers=headers,
        )
        assert p.status_code == 200

    # 4. Consulta padrão (7d / all / 6m)
    ov_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/overview",
        headers=headers,
    )
    assert ov_resp.status_code == 200
    data = ov_resp.json()

    assert data["receivable"]["overdue"] == 400.0
    assert data["receivable"]["due_today"] == 250.0
    assert data["receivable"]["rest_of_month"] == (150.0 if has_rest_of_month else 0.0)
    assert data["payable"]["overdue"] == 500.0
    if has_rest_of_month:
        assert data["payable"]["due_today"] == 120.0
        assert data["payable"]["rest_of_month"] == 300.0
    else:
        assert data["payable"]["due_today"] == 420.0

    # Valor total soma apenas contas de caixa/banco/carteira (1000 inicial + 100 recebido = 1100), sem fatura de cartão
    assert data["accounts_total_balance"] == 1100.0
    acc_ids = {a["id"] for a in data["accounts"]}
    assert checking_id in acc_ids
    assert card_id in acc_ids

    assert data["cash_flow_window"] == "7d"
    assert len(data["cash_flow_points"]) == 7
    today_cf = next(p for p in data["cash_flow_points"] if p["date"] == today_iso)
    # Realizado (100 in) + previsto não-cartão (250 in, 120 out)
    assert today_cf["inflows"] == 350.0
    assert today_cf["outflows"] == 120.0

    assert data["revenue_window"] == "6m"
    assert len(data["revenue_points"]) == 6
    current_month_key = today_iso[:7]
    cur_rev = next(p for p in data["revenue_points"] if p["key"] == current_month_key)
    expected_cur_rev = 250.0 + 100.0 + (150.0 if has_rest_of_month else 0.0)
    assert cur_rev["amount"] == expected_cur_rev

    # 5. Janela 5d + regime realized (apenas baixa de 100) + receitas 12m e 30d
    ov_5d = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/overview?cash_flow_window=5d&cash_flow_regime=realized&revenue_window=12m",
        headers=headers,
    )
    assert ov_5d.status_code == 200
    data_5d = ov_5d.json()
    assert len(data_5d["cash_flow_points"]) == 5
    today_5d = next(p for p in data_5d["cash_flow_points"] if p["date"] == today_iso)
    assert today_5d["inflows"] == 100.0
    assert today_5d["outflows"] == 0.0
    assert today_5d["balance"] == 1100.0
    assert len(data_5d["revenue_points"]) == 12

    ov_30d = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/overview?revenue_window=30d",
        headers=headers,
    )
    assert ov_30d.status_code == 200
    assert len(ov_30d.json()["revenue_points"]) == 30

    # 6. Isolamento multi-tenant
    forbidden = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/overview",
        headers=other_headers,
    )
    assert forbidden.status_code in (403, 404)


@pytest.mark.asyncio
async def test_financas_entries_unified_tabs(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    today_iso = date.today().isoformat()
    period_str = today_iso[:7]

    acc1 = (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/accounts",
            json={"name": "Conta Origem", "account_type": "checking", "initial_balance": 1000.0},
            headers=headers,
        )
    ).json()["id"]
    acc2 = (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/accounts",
            json={"name": "Conta Destino", "account_type": "checking", "initial_balance": 200.0},
            headers=headers,
        )
    ).json()["id"]

    # 1 despesa única + 1 receita recorrente + 1 despesa parcelada + 1 transferência
    for payload in [
        {
            "entry_type": "payable",
            "description": "Despesa Única",
            "due_date": today_iso,
            "original_amount": 100.0,
            "account_id": acc1,
            "recurrence_type": "single",
        },
        {
            "entry_type": "receivable",
            "description": "Mensalidade Fixa",
            "due_date": today_iso,
            "original_amount": 500.0,
            "account_id": acc1,
            "recurrence_type": "recurring",
            "recurrence_frequency": "monthly",
            "installment_total": 2,
        },
        {
            "entry_type": "payable",
            "description": "Equipamento Parcelado",
            "due_date": today_iso,
            "original_amount": 300.0,
            "account_id": acc1,
            "recurrence_type": "installment",
            "recurrence_frequency": "monthly",
            "installment_total": 2,
        },
    ]:
        r = await client.post(
            f"/api/v1/workspaces/{workspace_id}/financas/entries",
            json=payload,
            headers=headers,
        )
        assert r.status_code == 200

    trf = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts/transfer",
        json={
            "from_account_id": acc1,
            "to_account_id": acc2,
            "amount": 250.0,
            "transfer_date": today_iso,
            "description": "Aporte interno",
        },
        headers=headers,
    )
    assert trf.status_code == 200

    # all: 1 despesa única + 1 receita recorrente (mês atual) + 1 despesa parcelada (mês atual) + 1 transferência consolidada
    all_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=all&period={period_str}",
        headers=headers,
    )
    assert all_resp.status_code == 200
    all_rows = all_resp.json()["rows"]
    transfer_rows_in_all = [r for r in all_rows if r["entry_type"].startswith("transfer_")]
    assert len(transfer_rows_in_all) == 1
    assert transfer_rows_in_all[0]["entry_type"] == "transfer_out"
    assert transfer_rows_in_all[0]["counterpart_account_name"] == "Conta Destino"
    assert any(r["description"] == "Despesa Única" for r in all_rows)
    assert any("Mensalidade Fixa" in r["description"] for r in all_rows)

    # transfers sem filtro de conta -> 1 linha consolidada
    trf_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=transfers&period={period_str}",
        headers=headers,
    )
    assert trf_resp.status_code == 200
    assert len(trf_resp.json()["rows"]) == 1
    assert trf_resp.json()["rows"][0]["counterpart_account_name"] == "Conta Destino"

    # transfers com filtro da conta destino -> exibe perna transfer_in com contraparte = origem
    trf_dest = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=transfers&period={period_str}&account_id={acc2}",
        headers=headers,
    )
    assert trf_dest.status_code == 200
    assert len(trf_dest.json()["rows"]) == 1
    assert trf_dest.json()["rows"][0]["entry_type"] == "transfer_in"
    assert trf_dest.json()["rows"][0]["counterpart_account_name"] == "Conta Origem"

    # recurring -> lista fixos + parcelados, exclui único e transferências
    rec_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=recurring&period={period_str}",
        headers=headers,
    )
    assert rec_resp.status_code == 200
    rec_rows = rec_resp.json()["rows"]
    assert all(r["recurrence_type"] in ("recurring", "installment") for r in rec_rows)
    assert not any(r["description"] == "Despesa Única" for r in rec_rows)
    assert not any(r["entry_type"].startswith("transfer_") for r in rec_rows)
    assert len(rec_rows) == 2


@pytest.mark.asyncio
async def test_list_settlements_and_reverse_behaviors(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    acc_a_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta A", "account_type": "checking", "initial_balance": 2000.0},
        headers=headers,
    )
    assert acc_a_resp.status_code == 200
    acc_a = acc_a_resp.json()["id"]

    acc_b_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta B", "account_type": "checking", "initial_balance": 500.0},
        headers=headers,
    )
    assert acc_b_resp.status_code == 200
    acc_b = acc_b_resp.json()["id"]

    # 1. Título em aberto (NÃO deve aparecer em /financas/settlements)
    open_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Título Em Aberto",
            "original_amount": 300.0,
            "due_date": "2026-12-10",
            "account_id": acc_a,
        },
        headers=headers,
    )
    assert open_resp.status_code == 200

    # 2. Título com baixa total (due_date em novembro, settlement_date em dezembro)
    full_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "receivable",
            "description": "Receita Baixa Total",
            "original_amount": 400.0,
            "due_date": "2026-11-15",
            "account_id": acc_a,
        },
        headers=headers,
    )
    assert full_resp.status_code == 200
    full_entry_id = full_resp.json()["id"]
    full_settle = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{full_entry_id}/settlements",
        json={
            "account_id": acc_a,
            "settlement_date": "2026-12-05",
            "principal_amount": 400.0,
        },
        headers=headers,
    )
    assert full_settle.status_code == 200

    # 3. Título com 2 baixas parciais (1/2 e 2/2 em datas distintas)
    part_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Fornecedor Parcial",
            "original_amount": 500.0,
            "due_date": "2026-12-01",
            "account_id": acc_a,
        },
        headers=headers,
    )
    assert part_resp.status_code == 200
    part_entry_id = part_resp.json()["id"]
    s1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{part_entry_id}/settlements",
        json={
            "account_id": acc_a,
            "settlement_date": "2026-12-06",
            "principal_amount": 200.0,
        },
        headers=headers,
    )
    assert s1.status_code == 200
    s2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{part_entry_id}/settlements",
        json={
            "account_id": acc_a,
            "settlement_date": "2026-12-12",
            "principal_amount": 300.0,
        },
        headers=headers,
    )
    assert s2.status_code == 200

    # 4. Lançamento direto em /fin/lancamentos gera Título normal CP-* já quitado
    direct_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/statement/direct-movement",
        json={
            "direction": "out",
            "account_id": acc_a,
            "amount": 75.0,
            "movement_date": "2026-12-08",
            "description": "Tarifa Avulsa Banco",
        },
        headers=headers,
    )
    assert direct_resp.status_code == 200
    direct_entry_id = direct_resp.json()["entry_id"]
    assert direct_resp.json()["code"].startswith("CP-")

    # 5. Transferência entre contas
    trf_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts/transfer",
        json={
            "from_account_id": acc_a,
            "to_account_id": acc_b,
            "amount": 250.0,
            "transfer_date": "2026-12-09",
            "description": "Reforço Conta B",
        },
        headers=headers,
    )
    assert trf_resp.status_code == 200

    # Consulta range completo de dezembro em /financas/settlements
    list_all = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31",
        headers=headers,
    )
    assert list_all.status_code == 200
    list_all_data = list_all.json()
    rows = list_all_data["rows"]
    metrics_all = list_all_data["metrics"]

    # Título em aberto não aparece
    assert not any(r["description"] == "Título Em Aberto" for r in rows)
    # 1 full + 2 partial + 1 direct + 1 transferência consolidada = 5 linhas
    assert len(rows) == 5

    # Ordenação por settlement_date DESC (2026-12-12 primeiro, 2026-12-05 por último)
    assert rows[0]["movement_date"] == "2026-12-12"
    assert rows[-1]["movement_date"] == "2026-12-05"

    # Saldo progressivo cronológico em "Todas as contas" (transferência não altera saldo)
    assert metrics_all["transfers_included_in_balance"] is False
    assert metrics_all["total_inflows"] == 400.0
    assert metrics_all["total_outflows"] == 575.0
    assert metrics_all["net_result"] == -175.0
    assert metrics_all["total_transfers"] == 250.0
    assert [r["running_balance"] for r in rows] == [-175.0, 125.0, 125.0, 200.0, 400.0]
    assert rows[0]["running_balance"] == metrics_all["net_result"]

    # Classificação e sequência das baixas parciais
    partial_rows = [r for r in rows if r["description"] == "Fornecedor Parcial"]
    assert len(partial_rows) == 2
    assert all(r["settlement_kind"] == "partial" for r in partial_rows)
    assert {r["settlement_sequence"] for r in partial_rows} == {"1/2", "2/2"}

    full_row = next(r for r in rows if r["description"] == "Receita Baixa Total")
    assert full_row["settlement_kind"] == "full"
    assert full_row["due_date"] == "2026-11-15"

    direct_row = next(r for r in rows if r["description"] == "Tarifa Avulsa Banco")
    assert direct_row["settlement_kind"] == "full"
    assert direct_row["code"].startswith("CP-")

    # Transferência consolidada sem filtro de conta
    trf_rows = [r for r in rows if r["settlement_kind"] == "transfer"]
    assert len(trf_rows) == 1
    assert trf_rows[0]["entry_type"] == "transfer_out"
    assert trf_rows[0]["account_name"] == "Conta A"
    assert trf_rows[0]["counterpart_account_name"] == "Conta B"

    # Aba Transferências sem conta filtrada: running_balance=None e saldo zerado
    trf_all = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31&tab=transfers",
        headers=headers,
    )
    assert trf_all.status_code == 200
    trf_all_data = trf_all.json()
    assert len(trf_all_data["rows"]) == 1
    assert trf_all_data["rows"][0]["running_balance"] is None
    assert trf_all_data["metrics"]["total_inflows"] == 0.0
    assert trf_all_data["metrics"]["total_outflows"] == 0.0
    assert trf_all_data["metrics"]["net_result"] == 0.0
    assert trf_all_data["metrics"]["total_transfers"] == 250.0
    assert trf_all_data["metrics"]["transfers_included_in_balance"] is False

    # Filtro por range personalizado (06 a 09/12) exclui 05 e 12 e parte do saldo 0
    sub_range = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-06..2026-12-09",
        headers=headers,
    )
    assert sub_range.status_code == 200
    sub_data = sub_range.json()
    assert {r["movement_date"] for r in sub_data["rows"]} == {
        "2026-12-06",
        "2026-12-08",
        "2026-12-09",
    }
    assert [r["running_balance"] for r in sub_data["rows"]] == [-275.0, -275.0, -200.0]
    assert sub_data["metrics"]["net_result"] == -275.0
    assert sub_data["metrics"]["total_transfers"] == 250.0

    # Filtro por tab e settlement_kind
    only_direct = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31&tab=payable&settlement_kind=direct",
        headers=headers,
    )
    assert only_direct.status_code == 200
    only_direct_data = only_direct.json()
    assert [r["description"] for r in only_direct_data["rows"]] == ["Tarifa Avulsa Banco"]
    assert only_direct_data["rows"][0]["running_balance"] == -75.0
    assert only_direct_data["metrics"]["net_result"] == -75.0

    # Filtro por account_id=Conta B exibe a perna transfer_in com contraparte Conta A e inclui no saldo
    trf_b = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31&tab=transfers&account_id={acc_b}",
        headers=headers,
    )
    assert trf_b.status_code == 200
    trf_b_data = trf_b.json()
    assert len(trf_b_data["rows"]) == 1
    assert trf_b_data["rows"][0]["entry_type"] == "transfer_in"
    assert trf_b_data["rows"][0]["counterpart_account_name"] == "Conta A"
    assert trf_b_data["rows"][0]["running_balance"] == 250.0
    assert trf_b_data["metrics"]["total_inflows"] == 250.0
    assert trf_b_data["metrics"]["total_outflows"] == 0.0
    assert trf_b_data["metrics"]["net_result"] == 250.0
    assert trf_b_data["metrics"]["total_transfers"] == 0.0
    assert trf_b_data["metrics"]["transfers_included_in_balance"] is True

    # Filtro por account_id=Conta A (tab=all): transfer_out subtrai do running_balance e net_result
    list_acc_a = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31&account_id={acc_a}",
        headers=headers,
    )
    assert list_acc_a.status_code == 200
    acc_a_data = list_acc_a.json()
    assert acc_a_data["metrics"]["transfers_included_in_balance"] is True
    assert acc_a_data["metrics"]["total_transfers"] == 0.0
    assert acc_a_data["metrics"]["total_inflows"] == 400.0
    assert acc_a_data["metrics"]["total_outflows"] == 825.0
    assert acc_a_data["metrics"]["net_result"] == -425.0
    assert [r["running_balance"] for r in acc_a_data["rows"]] == [
        -425.0,
        -125.0,
        125.0,
        200.0,
        400.0,
    ]

    # Estornar 1 baixa parcial reabre saldo do Título
    s2_id = next(r["settlement_id"] for r in partial_rows if r["movement_date"] == "2026-12-12")
    rev_part = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{s2_id}",
        headers=headers,
    )
    assert rev_part.status_code == 200
    entries_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=payable&period=all",
        headers=headers,
    )
    reopened = next(r for r in entries_after.json()["rows"] if r["id"] == part_entry_id)
    assert reopened["status"] == "partial"
    assert reopened["balance_amount"] == 300.0

    # Estornar título nascido direto em /fin/lancamentos remove também o FinancasEntry
    rev_direct = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{direct_row['settlement_id']}",
        headers=headers,
    )
    assert rev_direct.status_code == 200
    entries_after_direct = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=all&period=all",
        headers=headers,
    )
    assert not any(r["id"] == direct_entry_id for r in entries_after_direct.json()["rows"])

    # Estornar transferência remove ambas as pernas (origem e destino)
    rev_trf = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{trf_rows[0]['settlement_id']}",
        headers=headers,
    )
    assert rev_trf.status_code == 200
    trf_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31&tab=transfers",
        headers=headers,
    )
    assert trf_after.status_code == 200
    assert trf_after.json()["rows"] == []


@pytest.mark.asyncio
async def test_financas_parties_searches_pessoas_and_provisions_on_settlement(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={
            "name": "Maria Silva Consultoria",
            "person_type": "PF",
            "doc_num": "123.456.789-01",
            "is_contact": True,
        },
        headers=headers,
    )
    assert person_resp.status_code == 200
    person_id = person_resp.json()["id"]

    # Busca por nome encontra a Pessoa mesmo sem financas_party_id prévio
    search_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/parties?q=Maria",
        headers=headers,
    )
    assert search_resp.status_code == 200
    items = search_resp.json()
    matched = [it for it in items if it["person_id"] == person_id]
    assert len(matched) == 1
    assert matched[0]["source"] == "person"
    assert matched[0]["id"] == person_id

    # Filtrar settlements antes de existir baixa retorna 200 com lista vazia
    empty_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?party_id={person_id}&period=all",
        headers=headers,
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["rows"] == []

    # Lançamento direto usando person_id provisiona/vincula FinancasParty automaticamente
    acc_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta Caixa", "account_type": "checking", "initial_balance": 1000.0},
        headers=headers,
    )
    assert acc_resp.status_code == 200
    acc_id = acc_resp.json()["id"]

    direct_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/statement/direct-movement",
        json={
            "direction": "out",
            "account_id": acc_id,
            "amount": 180.0,
            "movement_date": "2026-12-15",
            "description": "Consultoria Maria",
            "party_id": person_id,
        },
        headers=headers,
    )
    assert direct_resp.status_code == 200

    after_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?party_id={person_id}&period=all",
        headers=headers,
    )
    assert after_resp.status_code == 200
    after_rows = after_resp.json()["rows"]
    assert len(after_rows) == 1
    assert after_rows[0]["party_name"].upper() == "MARIA SILVA CONSULTORIA"


@pytest.mark.asyncio
async def test_financas_entries_filter_and_create_with_pessoas_person(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={
            "name": "Sabino Transportes",
            "person_type": "PJ",
            "doc_num": "33.291.380/0001-01",
            "is_contact": True,
        },
        headers=headers,
    )
    assert person_resp.status_code == 200
    person_id = person_resp.json()["id"]

    # Filtrar antes de existir título/party retorna 200 com rows=[] (sem erro SQL)
    empty_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=payable&party_id={person_id}&period=all",
        headers=headers,
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["rows"] == []

    acc_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta Principal", "account_type": "checking", "initial_balance": 1500.0},
        headers=headers,
    )
    assert acc_resp.status_code == 200
    acc_id = acc_resp.json()["id"]

    create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Frete Belém",
            "original_amount": 200.0,
            "due_date": "2026-12-20",
            "account_id": acc_id,
            "party_id": person_id,
        },
        headers=headers,
    )
    assert create_resp.status_code == 200

    after_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries?entry_type=payable&party_id={person_id}&period=all",
        headers=headers,
    )
    assert after_resp.status_code == 200
    rows = after_resp.json()["rows"]
    assert len(rows) == 1
    assert rows[0]["description"] == "Frete Belém"
    assert rows[0]["party_name"].upper() == "SABINO TRANSPORTES"


@pytest.mark.asyncio
async def test_settlements_report_pdf_endpoint_and_rbac(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # PNG 1x1 transparente válido em data-URI para exercitar o fluxo de logo White-Label
    tiny_png_data_uri = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    profile_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/tenant-profile",
        json={
            "trade_name": "Acme & Filhos",
            "legal_name": "Acme & Filhos Serviços Ltda",
            "cnpj": "12.345.678/0001-90",
            "logo_url": tiny_png_data_uri,
        },
        headers=headers,
    )
    assert profile_resp.status_code == 200

    # Duas contas financeiras
    acc1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta Principal", "account_type": "checking", "initial_balance": 2000.0},
        headers=headers,
    )
    assert acc1_resp.status_code == 200
    acc1_id = acc1_resp.json()["id"]

    acc2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Reserva", "account_type": "savings", "initial_balance": 500.0},
        headers=headers,
    )
    assert acc2_resp.status_code == 200
    acc2_id = acc2_resp.json()["id"]

    # Receita direta
    in_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/statement/direct-movement",
        json={
            "direction": "in",
            "account_id": acc1_id,
            "amount": 1250.5,
            "movement_date": "2026-12-10",
            "description": "Recebimento P&D <Projeto Alpha>",
        },
        headers=headers,
    )
    assert in_resp.status_code == 200

    # Despesa direta com caracteres especiais XML/HTML
    out_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/statement/direct-movement",
        json={
            "direction": "out",
            "account_id": acc1_id,
            "amount": 320.75,
            "movement_date": "2026-12-12",
            "description": "Conta de Luz & Água <Matriz>",
        },
        headers=headers,
    )
    assert out_resp.status_code == 200

    # Transferência entre contas
    trf_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts/transfer",
        json={
            "from_account_id": acc1_id,
            "to_account_id": acc2_id,
            "amount": 400.0,
            "transfer_date": "2026-12-14",
            "description": "Aporte reserva mensal",
        },
        headers=headers,
    )
    assert trf_resp.status_code == 200

    # 1. Relatório completo do período
    pdf_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/report.pdf?period=2026-12-01..2026-12-31",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    disp = pdf_resp.headers.get("content-disposition", "")
    assert 'inline; filename="relatorio-lancamentos-' in disp
    assert disp.endswith('.pdf"')
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 1000

    # 2. Filtros específicos (despesas com busca e transferências por conta)
    pdf_payable = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/report.pdf"
        "?period=2026-12-01..2026-12-31&tab=payable&q=Luz",
        headers=headers,
    )
    assert pdf_payable.status_code == 200
    assert pdf_payable.content.startswith(b"%PDF-")

    pdf_transfers = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/report.pdf"
        f"?period=2026-12-01..2026-12-31&tab=transfers&account_id={acc2_id}",
        headers=headers,
    )
    assert pdf_transfers.status_code == 200
    assert pdf_transfers.content.startswith(b"%PDF-")

    # 3. Lista vazia defensiva na API
    pdf_empty = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/report.pdf"
        "?period=2026-12-01..2026-12-31&q=NAO_EXISTE_XYZ_999",
        headers=headers,
    )
    assert pdf_empty.status_code == 200
    assert pdf_empty.content.startswith(b"%PDF-")

    # 4. Isolamento multi-tenant / RBAC: usuário de outro workspace recebe 403
    _, other_headers = await _setup_workspace(client)
    forbidden_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/report.pdf"
        "?period=2026-12-01..2026-12-31",
        headers=other_headers,
    )
    assert forbidden_resp.status_code == 403


@pytest.mark.asyncio
async def test_entry_detail_and_update_settlement_lifecycle(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    acc1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta 1", "account_type": "checking", "initial_balance": 5000.0},
        headers=headers,
    )
    acc2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts",
        json={"name": "Conta 2", "account_type": "checking", "initial_balance": 5000.0},
        headers=headers,
    )
    acc1 = acc1_resp.json()["id"]
    acc2 = acc2_resp.json()["id"]

    # Criar título a pagar de R$ 1.000,00
    create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries",
        json={
            "entry_type": "payable",
            "description": "Consultoria Mensal",
            "due_date": "2026-12-20",
            "original_amount": 1000.0,
            "account_id": acc1,
        },
        headers=headers,
    )
    assert create_resp.status_code == 200
    entry_id = create_resp.json()["id"]

    # Baixa parcial de R$ 400,00
    s1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{entry_id}/settlements",
        json={
            "account_id": acc1,
            "settlement_date": "2026-12-10",
            "principal_amount": 400.0,
            "document_ref": "COMP-1",
        },
        headers=headers,
    )
    assert s1_resp.status_code == 200

    # GET /entries/{entry_id} traz settlements[] enriquecidos
    detail_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{entry_id}",
        headers=headers,
    )
    assert detail_resp.status_code == 200
    entry_detail = detail_resp.json()["entry"]
    assert entry_detail["status"] == "partial"
    assert entry_detail["balance_amount"] == 600.0
    assert len(entry_detail["settlements"]) == 1
    s1_id = entry_detail["settlements"][0]["id"]

    # PATCH /entries/{id} impede reduzir original_amount abaixo do já amortizado (400)
    bad_entry_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/financas/entries/{entry_id}",
        json={"original_amount": 300.0},
        headers=headers,
    )
    assert bad_entry_patch.status_code == 400

    # PATCH /settlements/{id} impede principal > original_amount
    bad_settle_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{s1_id}",
        json={"principal_amount": 1200.0},
        headers=headers,
    )
    assert bad_settle_patch.status_code == 400

    # PATCH /settlements/{id} edita conta, data, principal (+ juros - desconto + taxa) e quita o título
    ok_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{s1_id}",
        json={
            "account_id": acc2,
            "settlement_date": "2026-12-15",
            "principal_amount": 1000.0,
            "interest_amount": 20.0,
            "discount_amount": 10.0,
            "fee_amount": 5.0,
            "document_ref": "COMP-EDITADO",
            "observations": "Ajuste conferido",
        },
        headers=headers,
    )
    assert ok_patch.status_code == 200
    patch_data = ok_patch.json()
    assert patch_data["entry_status"] == "paid"
    assert patch_data["balance_amount"] == 0.0
    assert patch_data["net_amount"] == 1015.0

    # Reabrir parcialmente ao editar principal para R$ 500,00
    reopen_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{s1_id}",
        json={"principal_amount": 500.0},
        headers=headers,
    )
    assert reopen_patch.status_code == 200
    assert reopen_patch.json()["entry_status"] == "partial"
    assert reopen_patch.json()["balance_amount"] == 500.0

    # Confirmar bloqueio de edição de transferência
    trf_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/financas/accounts/transfer",
        json={
            "from_account_id": acc1,
            "to_account_id": acc2,
            "amount": 100.0,
            "transfer_date": "2026-12-18",
        },
        headers=headers,
    )
    assert trf_resp.status_code == 200
    trf_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements?period=2026-12-01..2026-12-31&tab=transfers",
        headers=headers,
    )
    trf_sid = trf_list.json()["rows"][0]["settlement_id"]
    trf_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/financas/settlements/{trf_sid}",
        json={"principal_amount": 90.0},
        headers=headers,
    )
    assert trf_patch.status_code == 400
