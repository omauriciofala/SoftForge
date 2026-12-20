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

