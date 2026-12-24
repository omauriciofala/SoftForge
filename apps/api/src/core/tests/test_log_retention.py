"""Retenção dos logs técnicos (ZQW-9ZT): expurgo diário e limite de lentidão por tipo de rota."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from src.core.middleware import SLOW_BINARY_REQUEST_MS, SLOW_REQUEST_MS, slow_request_threshold_ms
from src.core.queue import tasks
from src.core.queue.tasks import purge_expired_logs_task
from src.slices.audit.models import SystemIncident
from src.slices.whatsapp.models import WhatsAppInstance, WhatsAppInstanceWebhook, WhatsAppWebhookDelivery


def _incident(days_ago: int) -> SystemIncident:
    return SystemIncident(
        incident_id=uuid.uuid4().hex[:16],
        incident_type="SLOW_REQUEST",
        status_code=200,
        duration_ms=1500.0,
        method="GET",
        path="/api/v1/x",
        flight_logs=[],
        created_at=datetime.now(UTC) - timedelta(days=days_ago),
    )


@pytest.mark.asyncio
async def test_purge_expired_logs_respects_retention(test_workspace: dict[str, Any], monkeypatch) -> None:
    from conftest import TestingSessionLocal

    monkeypatch.setattr(tasks, "PURGE_BATCH_SIZE", 2)  # força múltiplos lotes
    ws_id = uuid.UUID(test_workspace["id"])
    async with TestingSessionLocal() as session:
        inst = WhatsAppInstance(workspace_id=ws_id, name="Inst", webhook_secret="sec")
        session.add(inst)
        await session.flush()
        sub = WhatsAppInstanceWebhook(workspace_id=ws_id, instance_id=inst.id, url="https://x.test", secret="s")
        session.add(sub)
        await session.flush()

        def delivery(days_ago: int, status: str) -> WhatsAppWebhookDelivery:
            return WhatsAppWebhookDelivery(
                workspace_id=ws_id,
                instance_id=inst.id,
                subscription_id=sub.id,
                event_type="message",
                payload={},
                status=status,
                created_at=datetime.now(UTC) - timedelta(days=days_ago),
            )

        session.add_all([_incident(d) for d in (1, 13, 15, 20, 40)])
        session.add_all(
            [
                delivery(1, "success"),
                delivery(15, "success"),
                delivery(16, "pending"),
                delivery(20, "failed"),  # falha com 20 dias fica (retenção de 30)
                delivery(31, "failed"),
            ]
        )
        await session.commit()

    result = await purge_expired_logs_task({"session_maker": TestingSessionLocal})

    assert result["incidents_deleted"] == 3
    assert result["deliveries_deleted"] == 2
    assert result["failed_deliveries_deleted"] == 1
    async with TestingSessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(SystemIncident)) == 2
        statuses = sorted((await session.execute(select(WhatsAppWebhookDelivery.status))).scalars().all())
        assert statuses == ["failed", "success"]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api/v1/workspaces/1/pessoas/list", SLOW_REQUEST_MS),
        ("/api/v1/whatsapp/webhook", SLOW_REQUEST_MS),
        ("/api/v1/storage/files/abc/download", SLOW_BINARY_REQUEST_MS),
        ("/api/v1/storage/files/abc/thumbnail", SLOW_BINARY_REQUEST_MS),
        ("/api/v1/whatsapp/avatars/abc", SLOW_BINARY_REQUEST_MS),
        ("/api/v1/workspaces/1/carroz/photos/abc", SLOW_BINARY_REQUEST_MS),
    ],
)
def test_slow_request_threshold_by_route(path: str, expected: int) -> None:
    assert slow_request_threshold_ms(path) == expected
