"""Numeração de chamados, acionamentos e tarefas (`PREFIXO-ANO-NNNN`)."""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.tickets import service
from src.slices.tickets.models import TicketsItem
from src.slices.tickets.tests.test_tickets_slice import _setup_workspace


def _freeze(monkeypatch: pytest.MonkeyPatch, *when: int) -> None:
    moment = datetime(*when, tzinfo=UTC)  # type: ignore[misc]
    monkeypatch.setattr(service, "_utcnow", lambda: moment)


async def _create(
    client: AsyncClient, ws: str, headers: dict[str, str], **extra: object
) -> dict[str, str]:
    resp = await client.post(
        f"/api/v1/workspaces/{ws}/tickets/items",
        headers=headers,
        json={"title": "Numeração", "priority": "LOW", **extra},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_protocol_year_turns_at_brazilian_midnight(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, headers = await _setup_workspace(client)

    _freeze(monkeypatch, 2027, 1, 1, 2, 59)  # 31/12/2026 23:59 no Brasil
    assert (await _create(client, ws, headers))["protocol"] == "CHM-2026-0001"
    assert (await _create(client, ws, headers))["protocol"] == "CHM-2026-0002"

    _freeze(monkeypatch, 2027, 1, 1, 3, 0)  # 01/01/2027 00:00 no Brasil
    full = await _create(
        client, ws, headers, dispatch_field_occur=True, create_backoffice_task=True
    )
    assert full["protocol"] == "CHM-2027-0001"

    boot = (
        await client.get(f"/api/v1/workspaces/{ws}/tickets/bootstrap", headers=headers)
    ).json()
    assert [o["protocol"] for o in boot["field_occurs"]] == ["ACI-2027-0001"]
    assert [t["protocol"] for t in boot["tasks"]] == ["TRF-2027-0001"]


@pytest.mark.asyncio
async def test_protocol_is_not_repeated_after_deletion_nor_shifted_by_external_numbers(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, headers = await _setup_workspace(client)
    _freeze(monkeypatch, 2027, 3, 10, 12, 0)

    first = await _create(client, ws, headers)
    assert (await _create(client, ws, headers))["protocol"] == "CHM-2027-0002"
    await db_session.execute(delete(TicketsItem).where(TicketsItem.id == uuid.UUID(first["id"])))
    await db_session.commit()

    await _create(client, ws, headers, protocol="CH1090934")
    await _create(client, ws, headers, protocol="CHM-2027-ABC")
    assert (await _create(client, ws, headers))["protocol"] == "CHM-2027-0003"
