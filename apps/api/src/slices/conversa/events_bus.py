"""Barramento de eventos em tempo real do App Conversa via Redis Pub/Sub (com fallback in-process)."""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.logging import logger

CONVERSA_EVENT_CHANNEL_PREFIX = "sf:conversa:events:"

CONVERSA_EVENT_TYPES = (
    "message.new",
    "message.status",
    "conversation.updated",
    "group.message.new",
    "group.message.status",
    "group.updated",
    "whatsapp.qr",
    "whatsapp.connection",
    "whatsapp.presence",
    "lead.updated",
    "booking.updated",
    "lab.run",
    "call.snapshot",
    "call.incoming",
    "call.handoff_requested",
    "call.accepted",
    "call.updated",
    "call.ended",
)

_redis_pub_client: Redis | None = None
_local_subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}


def conversa_events_channel(workspace_id: uuid.UUID | str) -> str:
    """Retorna o nome do canal Redis Pub/Sub isolado por workspace."""
    return f"{CONVERSA_EVENT_CHANNEL_PREFIX}{str(workspace_id).strip()}"


def _is_testing_mode() -> bool:
    return os.getenv("TESTING") == "1"


def _get_redis_pub_client() -> Redis | None:
    global _redis_pub_client
    if _is_testing_mode():
        return None
    dsn = (settings.REDIS_URL or "").strip()
    if not dsn:
        return None
    if _redis_pub_client is None:
        _redis_pub_client = Redis.from_url(dsn, decode_responses=True)
    return _redis_pub_client


def _dispatch_local(ws_key: str, envelope: dict[str, Any]) -> None:
    queues = list(_local_subscribers.get(ws_key, ()))
    for q in queues:
        try:
            q.put_nowait(envelope)
        except asyncio.QueueFull:
            logger.warning(
                f"[ConversaEvents] Fila local cheia para workspace {ws_key}; descartando evento."
            )


async def publish_conversa_event(
    workspace_id: uuid.UUID | str,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Publica evento SSE para um workspace após commit no banco (best-effort, nunca falha a operação)."""
    ws_key = str(workspace_id).strip()
    if not ws_key or not event_type:
        return

    envelope: dict[str, Any] = {
        "type": event_type,
        "workspace_id": ws_key,
        "ts": datetime.now(UTC).isoformat(),
        "data": data or {},
    }

    client = _get_redis_pub_client()
    if client is None:
        _dispatch_local(ws_key, envelope)
        return

    try:
        payload = json.dumps(envelope, default=str)
        await client.publish(conversa_events_channel(ws_key), payload)
    except Exception as exc:
        logger.warning(f"[ConversaEvents] Falha ao publicar evento '{event_type}' no Redis: {exc}")
        _dispatch_local(ws_key, envelope)


async def subscribe_conversa_events(
    workspace_id: uuid.UUID | str,
    *,
    heartbeat_seconds: float | None = None,
) -> AsyncIterator[dict[str, Any] | None]:
    """Assina eventos em tempo real de um workspace.

    Quando `heartbeat_seconds` é informado, emite `None` periodicamente em períodos ociosos
    sem cancelar a assinatura subjacente no Redis ou na fila local.
    """
    ws_key = str(workspace_id).strip()
    use_local = _is_testing_mode() or not (settings.REDIS_URL or "").strip()

    if use_local:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        _local_subscribers.setdefault(ws_key, set()).add(queue)
        last_emit = time.monotonic()
        try:
            while True:
                poll_timeout = 1.0 if heartbeat_seconds is not None else 60.0
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=poll_timeout)
                    last_emit = time.monotonic()
                    yield item
                except TimeoutError:
                    if heartbeat_seconds is not None and (time.monotonic() - last_emit) >= heartbeat_seconds:
                        last_emit = time.monotonic()
                        yield None
        finally:
            subs = _local_subscribers.get(ws_key)
            if subs is not None:
                subs.discard(queue)
                if not subs:
                    _local_subscribers.pop(ws_key, None)
        return

    redis_sub = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    pubsub = redis_sub.pubsub()
    channel = conversa_events_channel(ws_key)
    await pubsub.subscribe(channel)
    last_emit = time.monotonic()
    try:
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg and msg.get("type") == "message":
                raw_data = msg.get("data")
                try:
                    parsed = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
                    if isinstance(parsed, dict):
                        last_emit = time.monotonic()
                        yield parsed
                except Exception as exc:
                    logger.warning(f"[ConversaEvents] Payload inválido no canal {channel}: {exc}")
                continue
            if heartbeat_seconds is not None and (time.monotonic() - last_emit) >= heartbeat_seconds:
                last_emit = time.monotonic()
                yield None
    finally:
        try:
            await pubsub.unsubscribe(channel)
        except Exception:
            pass
        try:
            await pubsub.aclose()
        except Exception:
            pass
        try:
            await redis_sub.aclose()
        except Exception:
            pass


def _discard_events_on_rollback(sync_session: Any) -> None:
    sync_session.info.pop("_conversa_events", None)


def queue_conversa_event(
    session: AsyncSession,
    workspace_id: uuid.UUID | str,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Enfileira evento na sessão SQLAlchemy para publicação somente após o commit."""
    if not session.info.get("_conversa_events_hooked"):
        event.listen(session.sync_session, "after_rollback", _discard_events_on_rollback)
        session.info["_conversa_events_hooked"] = True
    pending: list[tuple[str, str, dict[str, Any]]] = session.info.setdefault("_conversa_events", [])
    pending.append((str(workspace_id).strip(), event_type, dict(data or {})))


async def flush_queued_conversa_events(session: AsyncSession) -> None:
    """Publica todos os eventos acumulados na sessão (chamar sempre após session.commit())."""
    pending: list[tuple[str, str, dict[str, Any]]] | None = session.info.pop("_conversa_events", None)
    if not pending:
        return
    for ws_id, ev_type, ev_data in pending:
        await publish_conversa_event(ws_id, ev_type, ev_data)


def clear_local_subscribers() -> None:
    """Utilitário de limpeza para suítes de testes."""
    _local_subscribers.clear()
