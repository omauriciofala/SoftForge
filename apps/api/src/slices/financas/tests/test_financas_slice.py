import uuid

import pytest
from httpx import AsyncClient

from src.slices.financas.service import _advance_date_iso, _resolve_period_bounds


def test_financas_period_and_recurrence_helpers() -> None:
    period, start, end = _resolve_period_bounds("2026-11")
    assert period == "2026-11"
    assert start == "2026-11-01"
    assert end == "2026-11-30"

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

