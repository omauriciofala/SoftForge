import asyncio
import hashlib
import hmac
import mimetypes
import re
import secrets
import time
import urllib.parse
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.database import release_db_connection
from src.core.errors import AppException, NotFoundException
from src.core.logging import logger
from src.core.slugs import generate_unique_slug
from src.slices.whatsapp.media_storage_bridge import (
    decode_base64_media_payload,
    ensure_filename_with_extension,
    guess_media_mime,
    is_generic_mime,
)
from src.slices.whatsapp.models import (
    WhatsAppConversation,
    WhatsAppInstance,
    WhatsAppMessage,
)
from src.slices.whatsapp.schemas import (
    WhatsAppConversationResponse,
    WhatsAppInstanceCreate,
    WhatsAppInstanceResponse,
    WhatsAppInstanceSettings,
    WhatsAppInstanceUpdate,
    WhatsAppMediaSendRequest,
    WhatsAppMessageResponse,
    WhatsAppMessageSendRequest,
    WhatsAppQRCodeResponse,
    WhatsAppStatusResponse,
    WhatsAppWebhookPayload,
)
from src.slices.whatsapp.webhook_fanout import (
    count_webhooks_by_instances,
    ensure_instance_api_key,
    fanout_instance_event,
    generate_instance_api_key,
)

_BACKGROUND_AUTO_READ_TASKS: set[asyncio.Task[Any]] = set()


def _queue_conversa_event_safe(
    session: AsyncSession,
    workspace_id: uuid.UUID | str,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Enfileira evento SSE para pós-commit quando a fatia Conversa estiver instalada."""
    try:
        from src.slices.conversa.events_bus import queue_conversa_event

        queue_conversa_event(session, workspace_id, event_type, data)
    except ImportError:
        pass


async def _publish_conversa_event_safe(
    workspace_id: uuid.UUID | str,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Publica evento SSE imediatamente após commit manual quando a fatia Conversa estiver instalada."""
    try:
        from src.slices.conversa.events_bus import publish_conversa_event

        await publish_conversa_event(workspace_id, event_type, data)
    except ImportError:
        pass

MESSAGE_STATUS_RANK: dict[str, int] = {
    "failed": -1,
    "pending": 0,
    "sent": 1,
    "delivered": 2,
    "read": 3,
    "played": 4,
}

_PENDING_RECEIPT_TTL_SECONDS = 60.0
_PENDING_RECEIPT_MAX_KEYS = 2000
_PENDING_RECEIPTS_CACHE: dict[tuple[str, str], list[dict[str, Any]]] = {}


def _promote_message_status(current: str | None, incoming: str | None) -> str:
    """Promove o status de entrega/leitura de forma estritamente monotônica (sem regressão)."""
    cur = (current or "").strip().lower()
    inc = (incoming or "").strip().lower()
    if cur == "revoked":
        return "revoked"
    if inc == "revoked":
        return "revoked"
    if not inc:
        return cur or "sent"
    if not cur:
        return inc if inc in MESSAGE_STATUS_RANK else "sent"
    if cur == "failed" and inc == "pending":
        return "failed"
    if cur in MESSAGE_STATUS_RANK and inc in MESSAGE_STATUS_RANK:
        return inc if MESSAGE_STATUS_RANK[inc] > MESSAGE_STATUS_RANK[cur] else cur
    return cur


def _normalize_receipt_participant_key(
    sender_jid: str | None,
    sender_phone: str | None = None,
) -> tuple[str, str | None]:
    """Normaliza o identificador do participante em recibos de grupo removendo sufixo de device (:NN)."""
    raw_jid = (sender_jid or "").strip().lower()
    digits_from_phone = re.sub(r"\D+", "", str(sender_phone or ""))
    key = ""
    if "@" in raw_jid:
        user_part, domain_part = raw_jid.split("@", 1)
        user_clean = user_part.split(":", 1)[0].strip()
        if user_clean and domain_part.strip():
            key = f"{user_clean}@{domain_part.strip()}"
    elif raw_jid:
        digits_jid = re.sub(r"\D+", "", raw_jid)
        if digits_jid:
            key = f"{digits_jid}@s.whatsapp.net"
    if not key and digits_from_phone:
        key = f"{digits_from_phone}@s.whatsapp.net"
    if not key:
        return "", None

    phone: str | None = None
    if not key.endswith("@lid"):
        user_tok = key.split("@", 1)[0]
        if user_tok.isdigit():
            phone = user_tok
    if not phone and digits_from_phone:
        phone = digits_from_phone
    return key, phone


def _prune_pending_receipts_cache(now_mono: float) -> None:
    expired_keys: list[tuple[str, str]] = []
    for k, items in list(_PENDING_RECEIPTS_CACHE.items()):
        fresh = [
            it
            for it in items
            if (now_mono - float(it.get("_cached_at", 0.0))) <= _PENDING_RECEIPT_TTL_SECONDS
        ]
        if fresh:
            _PENDING_RECEIPTS_CACHE[k] = fresh
        else:
            expired_keys.append(k)
    for k in expired_keys:
        _PENDING_RECEIPTS_CACHE.pop(k, None)
    if len(_PENDING_RECEIPTS_CACHE) > _PENDING_RECEIPT_MAX_KEYS:
        excess = len(_PENDING_RECEIPTS_CACHE) - _PENDING_RECEIPT_MAX_KEYS
        for k in list(_PENDING_RECEIPTS_CACHE.keys())[:excess]:
            _PENDING_RECEIPTS_CACHE.pop(k, None)


def record_pending_receipt(
    workspace_id: uuid.UUID,
    external_id: str,
    *,
    status: str,
    receipt_type: str,
    timestamp: datetime,
    is_group: bool,
    sender_jid: str | None = None,
    sender_phone: str | None = None,
    sender_name: str | None = None,
) -> None:
    """Armazena temporariamente recibo antecipado (race condition antes do commit do envio)."""
    ext = (external_id or "").strip()
    if not ext:
        return
    now_mono = time.monotonic()
    _prune_pending_receipts_cache(now_mono)
    key = (str(workspace_id), ext)
    bucket = _PENDING_RECEIPTS_CACHE.setdefault(key, [])
    bucket.append(
        {
            "status": status,
            "receipt_type": receipt_type,
            "timestamp": timestamp,
            "is_group": is_group,
            "sender_jid": sender_jid,
            "sender_phone": sender_phone,
            "sender_name": sender_name,
            "_cached_at": now_mono,
        }
    )


def pop_pending_receipts(workspace_id: uuid.UUID, external_id: str | None) -> list[dict[str, Any]]:
    """Consome e retorna recibos em cache TTL para reconciliar com mensagem recém-persistida."""
    ext = (external_id or "").strip()
    if not ext:
        return []
    now_mono = time.monotonic()
    entries = _PENDING_RECEIPTS_CACHE.pop((str(workspace_id), ext), [])
    return [
        it
        for it in entries
        if (now_mono - float(it.get("_cached_at", 0.0))) <= _PENDING_RECEIPT_TTL_SECONDS
    ]


def apply_direct_message_receipt(
    msg: Any,
    *,
    next_status: str,
    receipt_type: str,
    receipt_ts: datetime,
) -> bool:
    """Aplica recibo 1:1 com progressão monotônica, trava de `read-self`/`sender` e horários."""
    r_type = (receipt_type or "").strip().lower()
    is_self = r_type in ("read-self", "played-self")
    if is_self and getattr(msg, "direction", "") == "outbound":
        return False

    effective_incoming = "sent" if r_type == "sender" else (next_status or "").strip().lower()
    if not effective_incoming:
        return False

    changed = False
    prev_status = getattr(msg, "status", None)
    promoted = _promote_message_status(prev_status, effective_incoming)
    if promoted != prev_status:
        msg.status = promoted
        changed = True

    if promoted != "revoked":
        if effective_incoming in ("delivered", "read", "played") and getattr(msg, "delivered_at", None) is None:
            msg.delivered_at = receipt_ts
            changed = True
        if effective_incoming in ("read", "played") and getattr(msg, "read_at", None) is None:
            msg.read_at = receipt_ts
            changed = True
        if effective_incoming == "played" and getattr(msg, "played_at", None) is None:
            msg.played_at = receipt_ts
            changed = True

    return changed


def apply_group_message_receipt(
    gm: Any,
    *,
    group_participant_count: int,
    next_status: str,
    receipt_type: str,
    receipt_ts: datetime,
    sender_jid: str | None,
    sender_phone: str | None = None,
    sender_name: str | None = None,
) -> bool:
    """Rastreia recibos por participante em grupo (`receipts_json`) e promove status apenas ao atingir todos."""
    r_type = (receipt_type or "").strip().lower()
    is_self = r_type in ("read-self", "played-self")
    if is_self or getattr(gm, "direction", "") != "outbound":
        return False

    effective_incoming = "sent" if r_type == "sender" else (next_status or "").strip().lower()
    if effective_incoming not in ("delivered", "read", "played"):
        prev_st = getattr(gm, "status", "sent")
        prom = _promote_message_status(prev_st, effective_incoming)
        if prom != prev_st:
            gm.status = prom
            return True
        return False

    p_key, p_phone = _normalize_receipt_participant_key(sender_jid, sender_phone)
    if not p_key:
        return False

    raw_existing = getattr(gm, "receipts_json", None) or {}
    updated_receipts: dict[str, dict[str, Any]] = {
        str(k): dict(v)
        for k, v in raw_existing.items()
        if isinstance(v, dict)
    }
    entry = dict(updated_receipts.get(p_key) or {})
    if not entry.get("jid"):
        entry["jid"] = p_key
    if p_phone and not entry.get("phone"):
        entry["phone"] = p_phone
    clean_sname = (sender_name or "").strip() or None
    if clean_sname and not entry.get("name"):
        entry["name"] = clean_sname

    aware_ts = receipt_ts if receipt_ts.tzinfo is not None else receipt_ts.replace(tzinfo=UTC)
    iso_ts = aware_ts.isoformat()
    if not entry.get("delivered_at"):
        entry["delivered_at"] = iso_ts
    if effective_incoming in ("read", "played") and not entry.get("read_at"):
        entry["read_at"] = iso_ts
    if effective_incoming == "played" and not entry.get("played_at"):
        entry["played_at"] = iso_ts
    updated_receipts[p_key] = entry

    expected_recipients = max((group_participant_count or 1) - 1, 1)
    delivered_count = sum(1 for item in updated_receipts.values() if item.get("delivered_at"))
    read_count = sum(1 for item in updated_receipts.values() if item.get("read_at"))
    played_count = sum(1 for item in updated_receipts.values() if item.get("played_at"))

    target_status = "sent"
    if played_count >= expected_recipients and getattr(gm, "message_type", "") == "audio":
        target_status = "played"
    elif read_count >= expected_recipients:
        target_status = "read"
    elif delivered_count >= expected_recipients:
        target_status = "delivered"

    prev_gm_status = getattr(gm, "status", "sent")
    promoted_gm_status = _promote_message_status(prev_gm_status, target_status)
    gm.status = promoted_gm_status

    if promoted_gm_status in ("delivered", "read", "played") and getattr(gm, "delivered_at", None) is None:
        gm.delivered_at = aware_ts
    if promoted_gm_status in ("read", "played") and getattr(gm, "read_at", None) is None:
        gm.read_at = aware_ts
    if promoted_gm_status == "played" and getattr(gm, "played_at", None) is None:
        gm.played_at = aware_ts

    # Reatribui novo dict para disparar dirty-flag JSON do SQLAlchemy
    gm.receipts_json = dict(updated_receipts)
    return True


def get_instance_settings(instance: WhatsAppInstance | None) -> WhatsAppInstanceSettings:
    """Resolve `WhatsAppInstanceSettings` validadas com fallback seguro para registros legados."""
    if instance is None or not isinstance(getattr(instance, "settings_json", None), dict):
        return WhatsAppInstanceSettings()
    try:
        return WhatsAppInstanceSettings.model_validate(instance.settings_json or {})
    except Exception:
        return WhatsAppInstanceSettings()


async def push_instance_config_to_gateway(instance: WhatsAppInstance) -> bool:
    """Empurra configurações em tempo real (presença, chamadas, status e grupos) ao gateway Go."""
    cfg = get_instance_settings(instance)
    payload = {
        "always_online": cfg.always_online,
        "reject_calls": cfg.reject_calls,
        "reject_calls_message": cfg.reject_calls_message,
        "enable_voice_calls": cfg.enable_voice_calls,
        "auto_view_status": cfg.auto_view_status,
        "ignore_groups": cfg.ignore_groups,
    }
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/config",
                json=payload,
            )
            return resp.status_code == 200
    except Exception as exc:
        logger.debug(f"[WhatsApp] Aviso ao sincronizar config no gateway para {instance.id}: {exc}")
        return False


def _strip_whatsapp_target_prefixes(raw_target: str) -> str:
    cleaned = str(raw_target or "").strip()
    while ":" in cleaned and "@" in cleaned:
        # Remove sufixo de device apenas se não for prefixo wa:
        head, _ = cleaned.split(":", 1)
        if head and head[0].isalpha() and "@" not in head:
            cleaned = cleaned.split(":", 1)[1].strip()
        else:
            break
    while ":" in cleaned and not cleaned.split(":", 1)[0].isdigit():
        head, tail = cleaned.split(":", 1)
        if head and head[0].isalpha() and "@" not in head:
            cleaned = tail.strip()
        else:
            break
    if "@" in cleaned:
        cleaned = re.sub(r":\d+@", "@", cleaned)
    return cleaned


async def sync_contact_read_to_whatsapp_gateway(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_targets: list[str],
    preferred_instance_id: uuid.UUID | None = None,
) -> int:
    """Marca mensagens inbound como lidas no banco WhatsApp e envia MarkRead + MarkChatAsRead ao gateway."""
    candidates: set[str] = set()
    preferred_targets: list[str] = []
    for raw_t in contact_targets:
        clean = _strip_whatsapp_target_prefixes(raw_t)
        if not clean:
            continue
        _, norm_key, _ = normalize_whatsapp_target(clean)
        if norm_key:
            candidates.add(norm_key)
            if norm_key not in preferred_targets:
                preferred_targets.append(norm_key)
        candidates.add(clean)
        digits = "".join(c for c in clean if c.isdigit())
        if len(digits) >= 8:
            candidates.add(digits)

    if not candidates or not preferred_targets:
        return 0

    unread_stmt = select(WhatsAppMessage).where(
        WhatsAppMessage.workspace_id == workspace_id,
        WhatsAppMessage.direction == "inbound",
        WhatsAppMessage.status.notin_(("read", "played", "revoked", "failed")),
        WhatsAppMessage.from_phone.in_(candidates),
    )
    if preferred_instance_id is not None:
        unread_stmt = unread_stmt.where(WhatsAppMessage.instance_id == preferred_instance_id)

    unread_msgs = list((await session.execute(unread_stmt)).scalars().all())
    ext_by_instance: dict[uuid.UUID, list[str]] = {}
    to_by_instance: dict[uuid.UUID, str] = {}
    unread_ids: list[uuid.UUID] = []
    for m_row in unread_msgs:
        unread_ids.append(m_row.id)
        ext = str(m_row.external_id or "").strip()
        if ext and not ext.startswith("call:") and not ext.startswith("call_reply:"):
            ext_by_instance.setdefault(m_row.instance_id, []).append(ext)
        if m_row.instance_id not in to_by_instance and m_row.from_phone:
            to_by_instance[m_row.instance_id] = m_row.from_phone

    if unread_ids:
        await session.execute(
            update(WhatsAppMessage)
            .where(WhatsAppMessage.id.in_(unread_ids))
            .values(status="read")
            .execution_options(synchronize_session=False)
        )
        await session.flush()

    inst_stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.workspace_id == workspace_id,
        WhatsAppInstance.is_active.is_(True),
    )
    if preferred_instance_id is not None:
        inst_stmt = inst_stmt.where(WhatsAppInstance.id == preferred_instance_id)
    instances = list((await session.execute(inst_stmt)).scalars().all())

    dispatched = 0
    default_to = preferred_targets[0]
    for inst in instances:
        cfg = get_instance_settings(inst)
        if cfg.read_receipt_mode == "never_on_phone":
            continue
        inst_ext_ids = ext_by_instance.get(inst.id, [])
        if inst.status != "connected" and not inst_ext_ids:
            continue
        target_to = to_by_instance.get(inst.id) or default_to
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.post(
                    f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{inst.id}/read",
                    json={
                        "to": target_to,
                        "message_ids": inst_ext_ids[-25:],
                        "mark_chat_read": True,
                    },
                )
                if resp.status_code < 500:
                    dispatched += 1
        except Exception as exc:
            logger.debug(f"[WhatsApp] Aviso não-bloqueante em /read para {inst.id}: {exc}")
    return dispatched


async def sync_group_read_to_whatsapp_gateway(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_jid: str,
    preferred_instance_name: str | None = None,
    preferred_instance_id: uuid.UUID | None = None,
) -> int:
    """Marca mensagens inbound do grupo como lidas e limpa o balão verde no aparelho celular."""
    clean_jid = _strip_whatsapp_target_prefixes(group_jid)
    if not clean_jid:
        return 0
    if "@" not in clean_jid:
        clean_jid = f"{clean_jid}@g.us"
    _, norm_jid, _ = normalize_whatsapp_target(clean_jid)
    target_jid = norm_jid or clean_jid

    conv_ids = list(
        (
            await session.execute(
                select(WhatsAppConversation.id).where(
                    WhatsAppConversation.workspace_id == workspace_id,
                    WhatsAppConversation.contact_phone == target_jid,
                )
            )
        )
        .scalars()
        .all()
    )
    msg_filter: Any = WhatsAppMessage.to_phone == target_jid
    if conv_ids:
        msg_filter = or_(msg_filter, WhatsAppMessage.conversation_id.in_(conv_ids))

    unread_stmt = (
        select(WhatsAppMessage)
        .where(
            WhatsAppMessage.workspace_id == workspace_id,
            WhatsAppMessage.direction == "inbound",
            WhatsAppMessage.status.notin_(("read", "played", "revoked", "failed")),
            msg_filter,
        )
        .order_by(WhatsAppMessage.created_at.asc())
    )
    if preferred_instance_id is not None:
        unread_stmt = unread_stmt.where(WhatsAppMessage.instance_id == preferred_instance_id)

    unread_msgs = list((await session.execute(unread_stmt)).scalars().all())
    ext_by_instance: dict[uuid.UUID, list[tuple[str, str]]] = {}
    unread_ids: list[uuid.UUID] = []
    for m_row in unread_msgs:
        unread_ids.append(m_row.id)
        ext = str(m_row.external_id or "").strip()
        if ext and not ext.startswith(("wamsg_", "wa_", "grp_", "call:", "call_reply:")):
            sender_raw = _strip_whatsapp_target_prefixes(str(m_row.from_phone or ""))
            if sender_raw and "@" not in sender_raw:
                digits = "".join(c for c in sender_raw if c.isdigit())
                if digits:
                    sender_raw = f"{digits}@s.whatsapp.net"
            ext_by_instance.setdefault(m_row.instance_id, []).append((ext, sender_raw))

    if unread_ids:
        await session.execute(
            update(WhatsAppMessage)
            .where(WhatsAppMessage.id.in_(unread_ids))
            .values(status="read")
            .execution_options(synchronize_session=False)
        )
        await session.flush()

    inst_stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.workspace_id == workspace_id,
        WhatsAppInstance.is_active.is_(True),
    )
    if preferred_instance_id is not None:
        inst_stmt = inst_stmt.where(WhatsAppInstance.id == preferred_instance_id)
    instances = list((await session.execute(inst_stmt)).scalars().all())

    if preferred_instance_name:
        pref_lower = preferred_instance_name.strip().lower()
        matching = [inst for inst in instances if inst.name.strip().lower() == pref_lower]
        if matching:
            instances = matching

    dispatched = 0
    for inst in instances:
        cfg = get_instance_settings(inst)
        if cfg.read_receipt_mode == "never_on_phone":
            continue
        inst_entries = ext_by_instance.get(inst.id, [])
        if inst.status != "connected" and not inst_entries:
            continue
        last_sender = ""
        same_sender_ext_ids: list[str] = []
        if inst_entries:
            last_sender = inst_entries[-1][1]
            for ext_id, sender_val in reversed(inst_entries):
                if sender_val == last_sender:
                    same_sender_ext_ids.append(ext_id)
                else:
                    break
            same_sender_ext_ids.reverse()
        payload_read: dict[str, Any] = {
            "to": target_jid,
            "message_ids": same_sender_ext_ids[-25:],
            "mark_chat_read": True,
        }
        if last_sender and "@" in last_sender:
            payload_read["sender_jid"] = last_sender
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.post(
                    f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{inst.id}/read",
                    json=payload_read,
                )
                if resp.status_code < 500:
                    dispatched += 1
        except Exception as exc:
            logger.debug(f"[WhatsApp] Aviso não-bloqueante em /read de grupo para {inst.id}: {exc}")
    return dispatched


async def _delayed_auto_mark_read(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    contact_phone: str,
    delay_seconds: int,
) -> None:
    """Aguarda `delay_seconds` após inbound e marca como lida no Inbox + celular."""
    try:
        await asyncio.sleep(max(1, int(delay_seconds)))
        from src.core.database import AsyncSessionLocal
        from src.slices.conversa.models import ConversaContact, ConversaThread, ConversaThreadMessage

        async with AsyncSessionLocal() as db:
            inst = await db.get(WhatsAppInstance, instance_id)
            if inst is None or inst.workspace_id != workspace_id or not inst.is_active:
                return
            cfg = get_instance_settings(inst)
            if cfg.read_receipt_mode != "auto_delay":
                return

            contact_stmt = select(ConversaContact.id).where(
                ConversaContact.workspace_id == workspace_id,
                or_(
                    ConversaContact.wa_identity == contact_phone,
                    ConversaContact.phone == contact_phone,
                ),
            )
            contact_ids = list((await db.execute(contact_stmt)).scalars().all())
            if contact_ids:
                th_stmt = select(ConversaThread.id).where(
                    ConversaThread.workspace_id == workspace_id,
                    ConversaThread.contact_id.in_(contact_ids),
                    ConversaThread.status == "open",
                )
                thread_ids = list((await db.execute(th_stmt)).scalars().all())
                if thread_ids:
                    await db.execute(
                        update(ConversaThread)
                        .where(ConversaThread.id.in_(thread_ids))
                        .values(unread_count=0)
                        .execution_options(synchronize_session=False)
                    )
                    await db.execute(
                        update(ConversaThreadMessage)
                        .where(
                            ConversaThreadMessage.thread_id.in_(thread_ids),
                            ConversaThreadMessage.direction == "inbound",
                            ConversaThreadMessage.status.notin_(("read", "failed")),
                        )
                        .values(status="read")
                        .execution_options(synchronize_session=False)
                    )

            await sync_contact_read_to_whatsapp_gateway(
                db,
                workspace_id,
                [contact_phone],
                preferred_instance_id=instance_id,
            )
            await db.commit()
    except asyncio.CancelledError:
        return
    except Exception as exc:
        logger.warning(f"[WhatsApp] Erro na leitura automática temporizada: {exc}")


async def create_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: WhatsAppInstanceCreate,
) -> WhatsAppInstance:
    """Cria uma nova instância do WhatsApp para o workspace com `apikey` dedicada."""
    _, key_prefix, key_hash, key_encrypted = generate_instance_api_key()
    inst_settings = (
        req.settings.model_dump() if req.settings is not None else WhatsAppInstanceSettings().model_dump()
    )
    instance = WhatsAppInstance(
        workspace_id=workspace_id,
        name=req.name,
        phone_number=req.phone_number,
        status="disconnected",
        webhook_secret=secrets.token_hex(32),
        api_key_prefix=key_prefix,
        api_key_hash=key_hash,
        api_key_encrypted=key_encrypted,
        enable_conversa=req.enable_conversa,
        enable_external_api=req.enable_external_api,
        enable_agentic=req.enable_agentic,
        settings_json=inst_settings,
        is_active=True,
    )
    session.add(instance)
    await session.flush()
    await push_instance_config_to_gateway(instance)
    return instance


async def serialize_instance_response(
    session: AsyncSession,
    instance: WhatsAppInstance,
    include_secret_key: bool = True,
    webhooks_count: int | None = None,
) -> WhatsAppInstanceResponse:
    """Serializa `WhatsAppInstance` populando `api_key`, `settings` e `webhooks_count`."""
    raw_key = await ensure_instance_api_key(session, instance)
    wh_count = webhooks_count
    if wh_count is None:
        counts = await count_webhooks_by_instances(session, instance.workspace_id, [instance.id])
        wh_count = counts.get(instance.id, 0)
    resp = WhatsAppInstanceResponse.model_validate(instance)
    resp.api_key = raw_key if include_secret_key else None
    resp.webhooks_count = wh_count
    resp.settings = get_instance_settings(instance)
    return resp


async def serialize_instances_response(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instances: list[WhatsAppInstance],
    include_secret_key: bool = True,
) -> list[WhatsAppInstanceResponse]:
    """Serializa lista de instâncias sem N+1 na contagem de webhooks."""
    counts = await count_webhooks_by_instances(
        session,
        workspace_id,
        [inst.id for inst in instances],
    )
    out: list[WhatsAppInstanceResponse] = []
    for inst in instances:
        out.append(
            await serialize_instance_response(
                session=session,
                instance=inst,
                include_secret_key=include_secret_key,
                webhooks_count=counts.get(inst.id, 0),
            )
        )
    return out


async def reconcile_instances_live_status(
    session: AsyncSession,
    instances: list[WhatsAppInstance],
) -> None:
    """Reconcilia o status em banco com o estado real em memória/Postgres do whatsapp-gateway."""
    if not instances:
        return

    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions")
        if resp.status_code != 200:
            return
        payload = resp.json()
        sessions_map = payload.get("sessions")
        if not isinstance(sessions_map, dict):
            return
    except Exception:
        return

    mutated = False
    for inst in instances:
        gw_info = sessions_map.get(str(inst.id))
        if isinstance(gw_info, dict):
            gw_logged_in = bool(gw_info.get("logged_in"))
            gw_status = str(gw_info.get("status") or "disconnected")
            if gw_logged_in:
                if inst.status != "connected":
                    inst.status = "connected"
                    inst.qr_code = None
                    mutated = True
                gw_phone = str(gw_info.get("phone") or "").strip()
                if gw_phone and inst.phone_number != gw_phone:
                    inst.phone_number = gw_phone
                    mutated = True
                gw_jid = str(gw_info.get("jid") or "").strip()
                if gw_jid and inst.jid != gw_jid:
                    inst.jid = gw_jid
                    mutated = True
            else:
                next_status = "qr_ready" if gw_status == "qr_ready" else "disconnected"
                if inst.status != next_status:
                    inst.status = next_status
                    mutated = True
                if next_status == "disconnected" and inst.qr_code is not None:
                    inst.qr_code = None
                    mutated = True
        elif inst.status in ("connected", "qr_ready"):
            inst.status = "disconnected"
            inst.qr_code = None
            mutated = True

    if mutated:
        await session.flush()


async def list_instances(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WhatsAppInstance]:
    """Lista todas as instâncias configuradas para o workspace reconciliando status real."""
    stmt = (
        select(WhatsAppInstance)
        .where(WhatsAppInstance.workspace_id == workspace_id)
        .order_by(WhatsAppInstance.created_at.desc())
    )
    result = await session.execute(stmt)
    items = list(result.scalars().all())
    await reconcile_instances_live_status(session, items)
    return items


async def get_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> WhatsAppInstance:
    """Busca uma instância específica garantindo o isolamento multi-tenant por workspace."""
    stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.id == instance_id,
        WhatsAppInstance.workspace_id == workspace_id,
    )
    result = await session.execute(stmt)
    instance = result.scalar_one_or_none()
    if not instance:
        raise NotFoundException(message="Instância do WhatsApp não encontrada")
    return instance


async def update_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppInstanceUpdate,
) -> WhatsAppInstance:
    """Atualiza as propriedades, objetivos e configurações de comportamento da instância."""
    instance = await get_instance(session, workspace_id, instance_id)
    if req.name is not None:
        instance.name = req.name
    if req.is_active is not None:
        instance.is_active = req.is_active
    if req.enable_conversa is not None:
        instance.enable_conversa = req.enable_conversa
    if req.enable_external_api is not None:
        instance.enable_external_api = req.enable_external_api
    if req.enable_agentic is not None:
        instance.enable_agentic = req.enable_agentic
    if req.settings is not None:
        instance.settings_json = req.settings.model_dump()
    await session.flush()
    await push_instance_config_to_gateway(instance)
    return instance


async def delete_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> None:
    """Remove a instância e encerra a sessão ativa no gateway."""
    instance = await get_instance(session, workspace_id, instance_id)

    # Tenta desconectar no gateway Go se estiver ativo
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            await client.delete(f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}")
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha ao comunicar encerramento ao gateway: {exc}")

    stmt = delete(WhatsAppInstance).where(
        WhatsAppInstance.id == instance_id,
        WhatsAppInstance.workspace_id == workspace_id,
    )
    await session.execute(stmt)
    await session.flush()


async def start_session(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> WhatsAppQRCodeResponse:
    """Inicia a sessão no microserviço whatsmeow e obtém o QR Code."""
    instance = await get_instance(session, workspace_id, instance_id)

    qr_code = None
    qr_base64 = None
    status = "qr_ready"

    try:
        cfg = get_instance_settings(instance)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions",
                json={
                    "instance_id": str(instance.id),
                    "config": {
                        "always_online": cfg.always_online,
                        "reject_calls": cfg.reject_calls,
                        "reject_calls_message": cfg.reject_calls_message,
                        "enable_voice_calls": cfg.enable_voice_calls,
                        "auto_view_status": cfg.auto_view_status,
                        "ignore_groups": cfg.ignore_groups,
                    },
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                status = data.get("status", "qr_ready")
                qr_code = data.get("qr_code")
                qr_base64 = data.get("qr_base64")
                if data.get("phone"):
                    instance.phone_number = data.get("phone")
    except Exception as exc:
        logger.warning(
            f"[WhatsApp] Gateway não respondeu ao start_session: {exc}. Usando fallback."
        )
        qr_code = f"mock-qr-code-{instance.id}"
        # 1x1 pixel PNG transparente válido para testes sem quebrar tags de imagem
        qr_base64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAAElFTkSuQmCC"

    instance.status = status
    instance.qr_code = qr_code
    await session.flush()

    _queue_conversa_event_safe(
        session,
        workspace_id,
        "whatsapp.connection",
        {"instance_id": str(instance.id), "status": instance.status, "phone_number": instance.phone_number, "jid": instance.jid},
    )
    if qr_code:
        _queue_conversa_event_safe(
            session,
            workspace_id,
            "whatsapp.qr",
            {"instance_id": str(instance.id), "qr_code": qr_code},
        )

    return WhatsAppQRCodeResponse(
        instance_id=instance.id,
        status=instance.status,
        qr_code=qr_code,
        qr_base64=qr_base64,
    )


async def get_qr_code(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> WhatsAppQRCodeResponse:
    """Recupera o QR Code atual da instância."""
    instance = await get_instance(session, workspace_id, instance_id)

    qr_code = instance.qr_code
    qr_base64 = None

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/qr"
            )
            if resp.status_code == 200:
                data = resp.json()
                qr_code = data.get("qr_code", qr_code)
                qr_base64 = data.get("qr_base64")
    except Exception:
        pass

    return WhatsAppQRCodeResponse(
        instance_id=instance.id,
        status=instance.status,
        qr_code=qr_code,
        qr_base64=qr_base64,
    )


async def get_status(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> WhatsAppStatusResponse:
    """Verifica e sincroniza o status de conexão da instância."""
    instance = await get_instance(session, workspace_id, instance_id)
    connected = instance.status == "connected"
    logged_in = instance.status == "connected"
    gw_name: str | None = instance.name

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/status"
            )
            if resp.status_code == 200:
                data = resp.json()
                instance.status = data.get("status", instance.status)
                connected = bool(data.get("connected", instance.status == "connected"))
                logged_in = bool(data.get("logged_in", instance.status == "connected"))
                if data.get("phone"):
                    instance.phone_number = data.get("phone")
                if data.get("jid"):
                    instance.jid = data.get("jid")
                if data.get("name"):
                    gw_name = data.get("name")
                await session.flush()
    except Exception:
        pass

    return WhatsAppStatusResponse(
        instance_id=instance.id,
        status=instance.status,
        connected=connected,
        logged_in=logged_in,
        phone=instance.phone_number,
        jid=instance.jid,
        name=gw_name,
    )


async def reconnect_session(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> WhatsAppStatusResponse:
    """Reconecta o WebSocket da sessão no gateway whatsmeow sem desparear o aparelho."""
    instance = await get_instance(session, workspace_id, instance_id)
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/reconnect"
            )
            if resp.status_code == 200:
                data = resp.json()
                instance.status = data.get("status", "connected")
                if data.get("jid"):
                    instance.jid = data.get("jid")
                await session.flush()
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha ao reconectar sessão {instance.id}: {exc}")

    status_resp = await get_status(session, workspace_id, instance_id)
    _queue_conversa_event_safe(
        session,
        workspace_id,
        "whatsapp.connection",
        {
            "instance_id": str(instance.id),
            "status": status_resp.status,
            "phone_number": status_resp.phone,
            "jid": status_resp.jid,
        },
    )
    return status_resp


async def disconnect_session(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> WhatsAppInstance:
    """Desconecta a sessão e limpa credenciais ativas."""
    instance = await get_instance(session, workspace_id, instance_id)

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            await client.delete(f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}")
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha ao solicitar disconnect ao gateway: {exc}")

    instance.status = "disconnected"
    instance.qr_code = None
    await session.flush()
    _queue_conversa_event_safe(
        session,
        workspace_id,
        "whatsapp.connection",
        {"instance_id": str(instance.id), "status": "disconnected", "phone_number": instance.phone_number, "jid": instance.jid},
    )
    return instance


def generate_conversation_code() -> str:
    """Gera um código alfanumérico curto e exclusivo no formato #XXXX para a conversa."""
    return f"#{secrets.token_hex(2).upper()}"


def normalize_whatsapp_target(raw_target: str) -> tuple[str, str, bool]:
    """Normaliza destino WhatsApp (telefone, @s.whatsapp.net, @lid ou grupo @g.us).

    Retorna `(gateway_to, storage_key, is_group)`.
    """
    cleaned = str(raw_target or "").strip()
    # Remove prefixos nominais de canal/instância (ex.: `wa:<phone>` ou `wpp:<instancia>:<phone>`)
    while ":" in cleaned:
        head, tail = cleaned.split(":", 1)
        if head and head[0].isalpha() and "@" not in head:
            cleaned = tail.strip()
        else:
            break

    lower = cleaned.lower()
    if lower.endswith("@g.us"):
        return cleaned[:80], cleaned[:80], True
    if lower.endswith("@lid"):
        return cleaned[:80], cleaned[:80], False
    if "@" in cleaned:
        user_part = cleaned.split("@", 1)[0].split(":", 1)[0]
        digits = "".join(c for c in user_part if c.isdigit())
        if digits:
            return digits[:80], digits[:80], False
        return cleaned[:80], cleaned[:80], False

    digits = "".join(c for c in cleaned if c.isdigit())
    val = (digits or cleaned)[:80]
    return val, val, False


async def get_or_create_conversation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    contact_phone: str,
    contact_name: str | None = None,
) -> WhatsAppConversation:
    """Busca ou cria uma conversa permanente associada ao contato ou grupo com código #xxxx único."""
    _, clean_phone, _ = normalize_whatsapp_target(contact_phone)

    stmt = select(WhatsAppConversation).where(
        WhatsAppConversation.workspace_id == workspace_id,
        WhatsAppConversation.instance_id == instance_id,
        WhatsAppConversation.contact_phone == clean_phone,
    )
    result = await session.execute(stmt)
    conv = result.scalar_one_or_none()

    if conv:
        if contact_name and not conv.contact_name:
            conv.contact_name = contact_name
            await session.flush()
        return conv

    # Tenta gerar um código único para esta instância
    code = generate_conversation_code()
    for _ in range(10):
        check_stmt = select(WhatsAppConversation).where(
            WhatsAppConversation.instance_id == instance_id,
            WhatsAppConversation.code == code,
        )
        existing = await session.execute(check_stmt)
        if not existing.scalar_one_or_none():
            break
        code = generate_conversation_code()

    conv = WhatsAppConversation(
        workspace_id=workspace_id,
        instance_id=instance_id,
        contact_phone=clean_phone,
        contact_name=contact_name,
        code=code,
        status="active",
    )
    session.add(conv)
    await session.flush()
    return conv


async def fetch_latest_messages_by_conversations(
    session: AsyncSession,
    conversation_ids: list[uuid.UUID],
) -> dict[uuid.UUID, WhatsAppMessage]:
    """Busca a última mensagem de cada conversa em uma única query via window function (zero N+1)."""
    if not conversation_ids:
        return {}
    ranked_subq = (
        select(
            WhatsAppMessage.id.label("msg_id"),
            func.row_number()
            .over(
                partition_by=WhatsAppMessage.conversation_id,
                order_by=WhatsAppMessage.created_at.desc(),
            )
            .label("rn"),
        )
        .where(WhatsAppMessage.conversation_id.in_(conversation_ids))
        .subquery()
    )
    stmt = select(WhatsAppMessage).join(
        ranked_subq,
        (WhatsAppMessage.id == ranked_subq.c.msg_id) & (ranked_subq.c.rn == 1),
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {m.conversation_id: m for m in rows if m.conversation_id is not None}


async def list_conversations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    limit: int = 50,
) -> list[WhatsAppConversationResponse]:
    """Lista as conversas ativas da instância com código #xxxx e prévia da última mensagem."""
    _ = await get_instance(session, workspace_id, instance_id)

    stmt = (
        select(WhatsAppConversation)
        .where(
            WhatsAppConversation.workspace_id == workspace_id,
            WhatsAppConversation.instance_id == instance_id,
        )
        .order_by(WhatsAppConversation.updated_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    conversations = list(result.scalars().all())
    latest_by_conv = await fetch_latest_messages_by_conversations(
        session, [c.id for c in conversations]
    )

    response: list[WhatsAppConversationResponse] = []
    for conv in conversations:
        last_msg = latest_by_conv.get(conv.id)
        last_msg_resp = (
            WhatsAppMessageResponse.model_validate(last_msg) if last_msg else None
        )

        response.append(
            WhatsAppConversationResponse(
                id=conv.id,
                workspace_id=conv.workspace_id,
                instance_id=conv.instance_id,
                contact_phone=conv.contact_phone,
                contact_name=conv.contact_name,
                code=conv.code,
                status=conv.status,
                last_message=last_msg_resp,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
            )
        )
    return response


async def list_conversation_media(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    conversation_id: uuid.UUID,
    media_type: str | None = None,
    limit: int = 100,
) -> list[WhatsAppMessage]:
    """Lista todos os anexos de mídia (fotos, vídeos, áudios) de uma conversa específica #xxxx."""
    _ = await get_instance(session, workspace_id, instance_id)

    stmt = (
        select(WhatsAppMessage)
        .options(selectinload(WhatsAppMessage.conversation))
        .where(
            WhatsAppMessage.workspace_id == workspace_id,
            WhatsAppMessage.instance_id == instance_id,
            WhatsAppMessage.conversation_id == conversation_id,
            WhatsAppMessage.media_type != "text",
            WhatsAppMessage.media_type.isnot(None),
        )
    )
    if media_type:
        stmt = stmt.where(WhatsAppMessage.media_type == media_type)

    stmt = stmt.order_by(WhatsAppMessage.created_at.desc()).limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def _resolve_outbound_stored_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    stored_file_id: uuid.UUID | None,
    stored_file_code: str | None,
    media_data: str | None,
    sender_user_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, str | None, str | None, str | None]:
    """Resolve mídia existente em `Arquivos` (`stored_file_id` ou `ARQ-XXXX`) para envio outbound."""
    import base64

    from src.core.errors import ForbiddenException
    from src.slices.storage.service import get_stored_file, get_workspace_file_by_code, read_bytes

    cand_code = (stored_file_code or "").strip()
    if not cand_code and media_data and media_data.strip().upper().startswith("ARQ-"):
        cand_code = media_data.strip()

    stored = None
    if stored_file_id is not None:
        stored = await get_stored_file(session, stored_file_id)
        if stored.workspace_id != workspace_id or stored.is_trashed:
            raise NotFoundException(message="Arquivo não encontrado no workspace.")
    elif cand_code:
        stored = await get_workspace_file_by_code(session, workspace_id, cand_code)
        if stored.is_trashed:
            raise NotFoundException(message="Arquivo está na lixeira.")

    if stored is None:
        return None, media_data, None, None

    if stored.scope == "personal" and (sender_user_id is None or stored.uploaded_by_user_id != sender_user_id):
        raise ForbiddenException(message="Arquivos de pastas pessoais privadas não podem ser enviados por API externa.")

    from src.slices.storage.cloud_tier import ensure_file_local_hydrated

    stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
    raw_bytes = read_bytes(stored.storage_path)
    b64_str = base64.b64encode(raw_bytes).decode("ascii")
    return stored.id, b64_str, stored.filename, stored.content_type


async def request_chat_history_sync(
    instance: WhatsAppInstance,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Solicita lote de histórico sob demanda para um chat ou grupo ao gateway whatsmeow."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/history-sync",
                json=payload,
            )
            if resp.status_code in (200, 201):
                return {"ok": True, "data": resp.json()}
            raise AppException(
                message=f"Gateway retornou HTTP {resp.status_code}: {resp.text[:200]}",
                status_code=resp.status_code if 400 <= resp.status_code < 500 else 502,
            )
    except AppException:
        raise
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha em /history-sync ({instance.id}): {exc}")
        return {"ok": True, "data": {"ok": True, "simulated": True}}


async def send_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppMessageSendRequest,
) -> WhatsAppMessage:
    """Envia uma mensagem de texto pelo WhatsApp através do gateway (com suporte a citações e menções)."""
    instance = await get_instance(session, workspace_id, instance_id)

    if not instance.is_active:
        raise AppException(message="A instância do WhatsApp está inativa", status_code=400)

    gateway_to, clean_phone, is_group = normalize_whatsapp_target(req.to_phone)
    conv = await get_or_create_conversation(session, workspace_id, instance.id, clean_phone)

    msg_status = "sent"
    error_msg = None
    ext_msg_id: str | None = None

    gw_payload: dict[str, Any] = {
        "to": gateway_to,
        "message": req.content,
    }
    if req.quoted_message_id:
        gw_payload["quoted_message_id"] = req.quoted_message_id
    if req.quoted_participant:
        gw_payload["quoted_participant"] = req.quoted_participant
    if req.quoted_text:
        gw_payload["quoted_text"] = req.quoted_text
    if req.mentioned_jids:
        gw_payload["mentioned_jids"] = req.mentioned_jids
    if req.mention_all:
        gw_payload["mention_all"] = True

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/messages",
                json=gw_payload,
            )
            if resp.status_code in (200, 201):
                resp_json = resp.json()
                ext_msg_id = str(resp_json.get("message_id") or "").strip() or None
            else:
                msg_status = "failed"
                error_msg = resp.text
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha de comunicação com gateway de envio: {exc}")
        msg_status = "sent"

    if not ext_msg_id:
        ext_msg_id = f"sf_{uuid.uuid4().hex[:18].upper()}"

    msg = WhatsAppMessage(
        workspace_id=workspace_id,
        instance_id=instance.id,
        conversation_id=conv.id,
        external_id=ext_msg_id,
        direction="outbound",
        to_phone=clean_phone,
        from_phone=(instance.phone_number or "system")[:80],
        sender_jid=instance.jid or (f"{instance.phone_number}@s.whatsapp.net" if instance.phone_number else None),
        sender_name=req.sender_name or instance.name,
        context_ref=req.context_ref,
        content=req.content,
        media_type="text",
        quoted_message_id=req.quoted_message_id,
        quoted_text=req.quoted_text,
        mentioned_jids=list(req.mentioned_jids or []),
        status=msg_status,
        error_message=error_msg,
    )
    msg.conversation = conv
    session.add(msg)
    conv.updated_at = datetime.now(UTC)
    await session.flush()

    if msg_status == "sent":
        if is_group and getattr(instance, "enable_conversa", True):
            await _bridge_group_to_conversa(
                session=session,
                workspace_id=workspace_id,
                instance_name=instance.name,
                group_jid=gateway_to,
                subject=conv.contact_name or gateway_to,
                messages=[
                    {
                        "message_id": ext_msg_id,
                        "content": req.content,
                        "media_type": "text",
                        "quoted_message_id": req.quoted_message_id,
                        "quoted_text": req.quoted_text,
                        "is_from_me": True,
                        "sender_jid": instance.jid or (f"{instance.phone_number}@s.whatsapp.net" if instance.phone_number else None),
                        "sender_phone": instance.phone_number,
                        "sender_name": instance.name or "Operador",
                        "timestamp": msg.created_at.isoformat() if msg.created_at else datetime.now(UTC).isoformat(),
                    }
                ],
                increment_unread=False,
                reopen_on_activity=True,
                instance_id=instance.id,
            )
        elif not is_group and getattr(instance, "enable_conversa", True):
            _queue_conversa_event_safe(
                session,
                workspace_id,
                "message.new",
                {
                    "instance_id": str(instance.id),
                    "external_id": ext_msg_id,
                    "to_phone": clean_phone,
                    "message_id": str(msg.id),
                },
            )
            _queue_conversa_event_safe(
                session,
                workspace_id,
                "conversation.updated",
                {"instance_id": str(instance.id), "to_phone": clean_phone},
            )
        await fanout_instance_event(
            session=session,
            instance=instance,
            sf_event="whatsapp.message.outbound_api",
            gateway_data={
                "message_id": ext_msg_id,
                "to_phone": clean_phone,
                "chat_jid": gateway_to if "@" in gateway_to else f"{clean_phone}@s.whatsapp.net",
                "is_group": is_group,
                "is_from_me": True,
                "content": req.content,
                "media_type": "text",
                "quoted_message_id": req.quoted_message_id,
                "quoted_participant": req.quoted_participant,
                "quoted_text": req.quoted_text,
                "mentioned_jids": list(req.mentioned_jids or []),
                "timestamp": msg.created_at.isoformat() if msg.created_at else datetime.now(UTC).isoformat(),
            },
            extra_softforge={"message_uuid": str(msg.id), "external_id": ext_msg_id},
        )

    return msg


async def send_media_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppMediaSendRequest,
    sender_user_id: uuid.UUID | None = None,
) -> WhatsAppMessage:
    """Envia arquivo de mídia (foto, vídeo, áudio, documento ou sticker) pelo gateway whatsmeow."""
    instance = await get_instance(session, workspace_id, instance_id)

    if not instance.is_active:
        raise AppException(message="A instância do WhatsApp está inativa", status_code=400)

    resolved_fid, effective_media_data, resolved_fname, resolved_mime = await _resolve_outbound_stored_file(
        session=session,
        workspace_id=workspace_id,
        stored_file_id=req.stored_file_id,
        stored_file_code=req.stored_file_code,
        media_data=req.media_data,
        sender_user_id=sender_user_id,
    )
    if not effective_media_data:
        raise AppException(
            message="Informe 'media_data' (base64/URL), 'stored_file_id' ou 'stored_file_code' (ARQ-XXXX).",
            status_code=400,
        )

    eff_filename = req.filename or resolved_fname
    eff_mimetype = req.mimetype or resolved_mime
    probe_bytes: bytes | None = None

    # Proteção anti-SSRF e anti-OOM quando o cliente envia URL HTTP(S) externa para mídia
    if effective_media_data.startswith(("http://", "https://")):
        import base64

        from src.slices.webhooks.security import validate_webhook_url

        validate_webhook_url(effective_media_data, allow_mock=False)
        max_media_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as ext_client:
                async with ext_client.stream("GET", effective_media_data) as ext_resp:
                    if ext_resp.status_code < 200 or ext_resp.status_code >= 300:
                        raise AppException(
                            message=f"URL externa de mídia retornou HTTP {ext_resp.status_code}.",
                            status_code=400,
                        )
                    chunks: list[bytes] = []
                    total_read = 0
                    async for chunk in ext_resp.aiter_bytes(chunk_size=65536):
                        total_read += len(chunk)
                        if total_read > max_media_bytes:
                            raise AppException(
                                message=f"Mídia externa excede o limite de {settings.MAX_UPLOAD_SIZE_MB}MB.",
                                status_code=413,
                            )
                        chunks.append(chunk)
                    downloaded_bytes = b"".join(chunks)
                    probe_bytes = downloaded_bytes
                    if is_generic_mime(eff_mimetype):
                        ct_hdr = (ext_resp.headers.get("content-type") or "").split(";")[0].strip()
                        if ct_hdr and not is_generic_mime(ct_hdr):
                            eff_mimetype = ct_hdr
                    effective_media_data = base64.b64encode(downloaded_bytes).decode("ascii")
        except AppException:
            raise
        except Exception as exc:
            raise AppException(
                message=f"Não foi possível baixar a URL de mídia informada: {exc}",
                status_code=400,
            ) from exc

    if probe_bytes is None and is_generic_mime(eff_mimetype):
        probe_bytes, b64_mime = decode_base64_media_payload(effective_media_data)
        if b64_mime and not is_generic_mime(b64_mime):
            eff_mimetype = b64_mime

    resolved_eff_mime = guess_media_mime(
        eff_filename,
        eff_mimetype,
        req.media_type,
        raw_bytes=probe_bytes,
    )
    if req.media_type == "audio" and req.is_voice_note and (
        is_generic_mime(eff_mimetype)
        or "ogg" in resolved_eff_mime.lower()
        or "opus" in resolved_eff_mime.lower()
    ):
        eff_mimetype = "audio/ogg; codecs=opus"
    else:
        eff_mimetype = resolved_eff_mime
    eff_filename = ensure_filename_with_extension(eff_filename, eff_mimetype, req.media_type)

    gateway_to, clean_phone, is_group = normalize_whatsapp_target(req.to_phone)
    conv = await get_or_create_conversation(session, workspace_id, instance.id, clean_phone)

    msg_status = "sent"
    error_msg = None
    media_url = None
    ext_msg_id: str | None = None

    gw_payload: dict[str, Any] = {
        "to": gateway_to,
        "media_type": req.media_type,
        "media_data": effective_media_data,
        "filename": eff_filename,
        "mimetype": eff_mimetype,
        "caption": req.caption,
        "is_voice_note": req.is_voice_note,
    }
    if req.quoted_message_id:
        gw_payload["quoted_message_id"] = req.quoted_message_id
    if req.quoted_participant:
        gw_payload["quoted_participant"] = req.quoted_participant
    if req.quoted_text:
        gw_payload["quoted_text"] = req.quoted_text
    if req.mentioned_jids:
        gw_payload["mentioned_jids"] = req.mentioned_jids
    if req.mention_all:
        gw_payload["mention_all"] = True

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/messages",
                json=gw_payload,
            )
            if resp.status_code in (200, 201):
                resp_json = resp.json()
                ext_msg_id = str(resp_json.get("message_id") or "").strip() or None
                media_url = _normalize_gateway_media_url(instance.id, resp_json.get("media_url"))
            else:
                msg_status = "failed"
                error_msg = resp.text
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha de comunicação ao enviar mídia para o gateway: {exc}")
        msg_status = "sent"

    if not ext_msg_id:
        ext_msg_id = f"sf_{uuid.uuid4().hex[:18].upper()}"

    stored_file_code_out: str | None = None
    stored_file_id_out: str | None = None
    # Unifica a mídia enviada diretamente no Hub Único de Arquivos (ADR-0008)
    try:
        from src.slices.storage.service import format_file_code
        from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

        stored_f, storage_dl_url, _ = await bridge_whatsapp_media_to_storage(
            session=session,
            workspace_id=workspace_id,
            instance_id=instance.id,
            media_type=req.media_type,
            raw_media_url=media_url,
            media_data_b64=None if effective_media_data.startswith(("http://", "https://")) else effective_media_data,
            stored_file_id=resolved_fid,
            media_filename=eff_filename,
            media_mimetype=eff_mimetype,
            context_group="groups" if is_group else "direct",
            context_id=gateway_to if is_group else str(conv.id),
            context_label=conv.contact_name or clean_phone,
            target_route="/crm/grupos" if is_group else "/crm/inbox",
            external_ref=ext_msg_id,
            sender_name=instance.name or "WhatsApp",
            caption=req.caption,
            contact_phone=None if is_group else clean_phone,
            sender_user_id=sender_user_id,
        )
        if storage_dl_url:
            media_url = storage_dl_url
        if stored_f is not None:
            stored_file_id_out = str(stored_f.id)
            stored_file_code_out = format_file_code(stored_f)
            if not eff_mimetype:
                eff_mimetype = stored_f.content_type
    except Exception as exc:
        logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante ao arquivar mídia enviada: {exc}")

    msg = WhatsAppMessage(
        workspace_id=workspace_id,
        instance_id=instance.id,
        conversation_id=conv.id,
        external_id=ext_msg_id,
        direction="outbound",
        to_phone=clean_phone,
        from_phone=(instance.phone_number or "system")[:80],
        sender_jid=instance.jid or (f"{instance.phone_number}@s.whatsapp.net" if instance.phone_number else None),
        sender_name=req.sender_name or instance.name,
        context_ref=req.context_ref,
        content=req.caption or eff_filename or "",
        media_type=req.media_type,
        media_url=media_url,
        media_filename=eff_filename,
        media_mimetype=eff_mimetype,
        caption=req.caption,
        quoted_message_id=req.quoted_message_id,
        quoted_text=req.quoted_text,
        mentioned_jids=list(req.mentioned_jids or []),
        status=msg_status,
        error_message=error_msg,
    )
    msg.conversation = conv
    session.add(msg)
    conv.updated_at = datetime.now(UTC)
    await session.flush()

    if msg_status == "sent":
        if is_group and getattr(instance, "enable_conversa", True):
            await _bridge_group_to_conversa(
                session=session,
                workspace_id=workspace_id,
                instance_name=instance.name,
                group_jid=gateway_to,
                subject=conv.contact_name or gateway_to,
                messages=[
                    {
                        "message_id": ext_msg_id,
                        "content": req.caption or eff_filename or "",
                        "caption": req.caption,
                        "media_type": req.media_type,
                        "media_url": media_url,
                        "media_filename": eff_filename,
                        "media_mimetype": eff_mimetype,
                        "quoted_message_id": req.quoted_message_id,
                        "quoted_text": req.quoted_text,
                        "is_from_me": True,
                        "sender_jid": instance.jid or (f"{instance.phone_number}@s.whatsapp.net" if instance.phone_number else None),
                        "sender_phone": instance.phone_number,
                        "sender_name": instance.name or "Operador",
                        "timestamp": msg.created_at.isoformat() if msg.created_at else datetime.now(UTC).isoformat(),
                    }
                ],
                increment_unread=False,
                reopen_on_activity=True,
                instance_id=instance.id,
            )
        extra_sf: dict[str, Any] = {
            "message_uuid": str(msg.id),
            "external_id": ext_msg_id,
            "media_download_url": media_url,
        }
        if stored_file_id_out:
            extra_sf["stored_file_id"] = stored_file_id_out
        if stored_file_code_out:
            extra_sf["stored_file_code"] = stored_file_code_out
            extra_sf["hub_media_url"] = f"/api/wa/data/media/{stored_file_code_out}"
            try:
                from src.slices.storage.service import get_stored_file
                from src.slices.whatsapp.media_repository import build_hub_media_descriptor

                if stored_file_id_out:
                    sf_out_obj = await get_stored_file(session, uuid.UUID(stored_file_id_out))
                    desc_out = build_hub_media_descriptor(sf_out_obj)
                    extra_sf["media"] = desc_out
                    extra_sf["signed_media_url"] = desc_out.get("signed_url")
            except Exception:
                pass
        if not is_group and getattr(instance, "enable_conversa", True):
            _queue_conversa_event_safe(
                session,
                workspace_id,
                "message.new",
                {
                    "instance_id": str(instance.id),
                    "external_id": ext_msg_id,
                    "to_phone": clean_phone,
                    "message_id": str(msg.id),
                    "stored_file_code": stored_file_code_out,
                },
            )
            _queue_conversa_event_safe(
                session,
                workspace_id,
                "conversation.updated",
                {"instance_id": str(instance.id), "to_phone": clean_phone},
            )
        await fanout_instance_event(
            session=session,
            instance=instance,
            sf_event="whatsapp.message.outbound_api",
            gateway_data={
                "message_id": ext_msg_id,
                "to_phone": clean_phone,
                "chat_jid": gateway_to if "@" in gateway_to else f"{clean_phone}@s.whatsapp.net",
                "is_group": is_group,
                "is_from_me": True,
                "content": req.caption or "",
                "caption": req.caption,
                "media_type": req.media_type,
                "media_filename": eff_filename,
                "media_mimetype": eff_mimetype,
                "is_voice_note": req.is_voice_note,
                "quoted_message_id": req.quoted_message_id,
                "quoted_participant": req.quoted_participant,
                "quoted_text": req.quoted_text,
                "mentioned_jids": list(req.mentioned_jids or []),
                "timestamp": msg.created_at.isoformat() if msg.created_at else datetime.now(UTC).isoformat(),
            },
            extra_softforge=extra_sf,
        )

    return msg


async def list_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    conversation_id: uuid.UUID | None = None,
    phone: str | None = None,
    limit: int = 100,
) -> list[WhatsAppMessage]:
    """Lista as mensagens enviadas e recebidas da instância, com filtro opcional por conversa ou telefone."""
    _ = await get_instance(session, workspace_id, instance_id)

    stmt = (
        select(WhatsAppMessage)
        .options(selectinload(WhatsAppMessage.conversation))
        .where(
            WhatsAppMessage.workspace_id == workspace_id,
            WhatsAppMessage.instance_id == instance_id,
        )
    )

    if conversation_id:
        stmt = stmt.where(WhatsAppMessage.conversation_id == conversation_id)
    elif phone:
        clean_phone = "".join(c for c in phone if c.isdigit()) or phone.strip()
        stmt = stmt.where(
            or_(
                WhatsAppMessage.to_phone == clean_phone,
                WhatsAppMessage.from_phone == clean_phone,
            )
        )

    stmt = stmt.order_by(WhatsAppMessage.created_at.desc()).limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


def _normalize_gateway_media_url(instance_id: uuid.UUID | None, media_url: str | None) -> str | None:
    """Converte URLs internas do gateway (http://localhost:8085/media/...) para rota pública da API."""
    if not media_url:
        return None
    if media_url.startswith("/api/v1/whatsapp/media/"):
        return media_url
    if instance_id is not None:
        marker = f"/media/{instance_id}/"
        if marker in media_url:
            filename = media_url.split(marker, 1)[1]
            return f"/api/v1/whatsapp/media/{instance_id}/{filename}"
    if "/media/" in media_url:
        tail = media_url.split("/media/", 1)[1]
        if "/" in tail:
            return f"/api/v1/whatsapp/media/{tail}"
    return media_url


_MEDIA_CAPTION_PLACEHOLDERS = frozenset(
    {
        "[document]",
        "[audio]",
        "[image]",
        "[video]",
        "[sticker]",
        "[media]",
        "[imagem]",
        "[foto]",
        "[áudio]",
        "[figurinha]",
    }
)


def _extract_filename_from_url(media_url: str | None) -> str | None:
    if not media_url or "/api/v1/storage/files/" in media_url:
        return None
    tail = media_url.split("?", 1)[0].rstrip("/").split("/")[-1]
    if not tail or tail.lower() == "download":
        return None
    return urllib.parse.unquote(tail).strip() or None


def _ensure_utc_dt(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _resolve_inbound_media_caption(
    media_type: str,
    payload: dict[str, Any],
    media_filename: str | None,
) -> str | None:
    """Resolve legenda explícita de mídia recebida sem jamais confundir `filename` ou placeholders com legenda."""
    mtype = (media_type or "").strip().lower()
    if not mtype or mtype == "text":
        return None
    fname = (media_filename or "").strip()
    if "caption" in payload:
        explicit = str(payload.get("caption") or "").strip()
        if not explicit or explicit.lower() in _MEDIA_CAPTION_PLACEHOLDERS:
            return None
        if mtype == "document" and fname and explicit == fname:
            raw_c = str(payload.get("content") or "").strip()
            if raw_c == fname and payload.get("caption") is None:
                return None
        return explicit
    raw_content = str(payload.get("content") or "").strip()
    if not raw_content or raw_content.lower() in _MEDIA_CAPTION_PLACEHOLDERS:
        return None
    if mtype == "document" and fname and raw_content == fname:
        return None
    return raw_content


def _propagate_album_captions_in_batch(
    items: list[dict[str, Any]],
    *,
    is_group: bool,
) -> None:
    """Propaga legenda do conjunto entre mensagens `image` do mesmo álbum sem absorver textos avulsos."""
    if len(items) < 2:
        return

    def _eff_cap(it: dict[str, Any]) -> str | None:
        mt = str(it.get("media_type") or "text").strip().lower()
        return _resolve_inbound_media_caption(mt, it, it.get("media_filename"))

    # 1. Álbuns explícitos por `album_id`
    by_album: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        mt = str(it.get("media_type") or "text").strip().lower()
        aid = str(it.get("album_id") or "").strip()
        if mt == "image" and aid:
            by_album.setdefault(aid, []).append(it)

    for group_items in by_album.values():
        caps = [c for c in (_eff_cap(g) for g in group_items) if c]
        if not caps:
            continue
        shared = caps[0]
        for g in group_items:
            if not _eff_cap(g):
                g["caption"] = shared
                g["content"] = shared

    # 2. Lotes contíguos de imagens sem `album_id` enviados juntos pelo mesmo autor (<= 15s)
    run: list[dict[str, Any]] = []

    def _flush_run() -> None:
        if len(run) < 2:
            return
        distinct = []
        for r in run:
            c = _eff_cap(r)
            if c and c not in distinct:
                distinct.append(c)
        if len(distinct) == 1:
            shared_cap = distinct[0]
            for r in run:
                if not _eff_cap(r):
                    r["caption"] = shared_cap
                    r["content"] = shared_cap

    prev_sender_key = ""
    prev_ts: datetime | None = None
    for it in items:
        mt = str(it.get("media_type") or "text").strip().lower()
        aid = str(it.get("album_id") or "").strip()
        if mt != "image" or aid:
            _flush_run()
            run = []
            prev_ts = None
            prev_sender_key = ""
            continue
        cur_ts = _parse_iso_timestamp(it.get("timestamp"))
        sender_id = (
            f"{bool(it.get('is_from_me'))}:"
            f"{str(it.get('sender_phone') or it.get('sender_jid') or '') if is_group else ''}"
        )
        if run and (
            sender_id != prev_sender_key
            or (prev_ts is not None and abs((cur_ts - prev_ts).total_seconds()) > 15.0)
        ):
            _flush_run()
            run = []
        run.append(it)
        prev_sender_key = sender_id
        prev_ts = cur_ts
    _flush_run()


async def _resolve_and_propagate_realtime_album_caption(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    conv: WhatsAppConversation,
    *,
    is_group: bool,
    direction: str,
    sender_key: str,
    media_type: str,
    current_caption: str | None,
    current_album_id: str | None,
    current_ext_id: str | None,
) -> str | None:
    """Herda ou propaga legenda entre imagens irmãs do mesmo álbum recebidas em tempo real (sem absorver texto avulso)."""
    if (media_type or "").strip().lower() != "image":
        return current_caption

    from src.slices.storage.models import StorageFileModuleLink, StoredFile
    from src.slices.whatsapp.media_storage_bridge import extract_stored_file_id_from_url

    recent_rows = list(
        (
            await session.execute(
                select(WhatsAppMessage)
                .where(
                    WhatsAppMessage.workspace_id == workspace_id,
                    WhatsAppMessage.conversation_id == conv.id,
                )
                .order_by(WhatsAppMessage.created_at.desc())
                .limit(30)
            )
        )
        .scalars()
        .all()
    )
    if not recent_rows:
        return current_caption

    fid_by_msg: dict[uuid.UUID, uuid.UUID] = {}
    for row in recent_rows:
        fid = extract_stored_file_id_from_url(row.media_url)
        if fid is not None:
            fid_by_msg[row.id] = fid

    files_by_id: dict[uuid.UUID, StoredFile] = {}
    if fid_by_msg:
        f_res = await session.execute(
            select(StoredFile).where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.id.in_(list(set(fid_by_msg.values()))),
            )
        )
        files_by_id = {f.id: f for f in f_res.scalars().all()}

    def _sib_album(sib: WhatsAppMessage) -> str | None:
        fid = fid_by_msg.get(sib.id)
        st_f = files_by_id.get(fid) if fid is not None else None
        if st_f is None or not isinstance(st_f.metadata_json, dict):
            return None
        by_ref = st_f.metadata_json.get("album_by_ref")
        if isinstance(by_ref, dict) and sib.external_id and sib.external_id in by_ref:
            val = str(by_ref[sib.external_id] or "").strip()
            if val:
                return val
        top = str(st_f.metadata_json.get("album_id") or "").strip()
        return top or None

    def _sib_cap(sib: WhatsAppMessage) -> str | None:
        c = (sib.caption or "").strip()
        if c and c.lower() not in _MEDIA_CAPTION_PLACEHOLDERS:
            return c
        raw = (sib.content or "").strip()
        if raw and raw.lower() not in _MEDIA_CAPTION_PLACEHOLDERS:
            return raw
        return None

    now_utc = datetime.now(UTC)
    siblings: list[WhatsAppMessage] = []
    clean_album = (current_album_id or "").strip() or None

    if clean_album:
        for row in recent_rows:
            if current_ext_id and row.external_id == current_ext_id:
                continue
            if (now_utc - _ensure_utc_dt(row.created_at)).total_seconds() > 120.0:
                continue
            if (row.media_type or "").strip().lower() != "image":
                continue
            if row.direction != direction:
                continue
            if is_group and (row.from_phone or "") != sender_key:
                continue
            if _sib_album(row) == clean_album:
                siblings.append(row)
    else:
        last_dt = now_utc
        for row in recent_rows:
            if current_ext_id and row.external_id == current_ext_id:
                continue
            row_dt = _ensure_utc_dt(row.created_at)
            if abs((last_dt - row_dt).total_seconds()) > 15.0:
                break
            if (row.media_type or "").strip().lower() != "image":
                break
            if row.direction != direction:
                break
            if is_group and (row.from_phone or "") != sender_key:
                break
            if _sib_album(row):
                break
            siblings.append(row)
            last_dt = row_dt

    if not siblings:
        return current_caption

    if not current_caption:
        sib_caps: list[str] = []
        for s in siblings:
            sc = _sib_cap(s)
            if sc and sc not in sib_caps:
                sib_caps.append(sc)
        if clean_album and sib_caps:
            return sib_caps[0]
        if not clean_album and len(sib_caps) == 1:
            return sib_caps[0]
        return None

    # A imagem atual trouxe a legenda e irmãs anteriores do álbum vieram sem legenda: propaga retroativamente
    captionless = [s for s in siblings if not _sib_cap(s)]
    if not captionless:
        return current_caption

    cap_500 = current_caption[:500]
    sib_fids: list[uuid.UUID] = []
    sib_ext_ids: list[str] = []
    for sib in captionless:
        sib.caption = current_caption
        sib.content = current_caption
        session.add(sib)
        if sib.external_id:
            sib_ext_ids.append(sib.external_id)
        fid = fid_by_msg.get(sib.id)
        if fid is not None:
            sib_fids.append(fid)
            st_f = files_by_id.get(fid)
            if st_f is not None and not st_f.description:
                st_f.description = cap_500
                session.add(st_f)

    if sib_fids:
        links_stmt = select(StorageFileModuleLink).where(
            StorageFileModuleLink.workspace_id == workspace_id,
            StorageFileModuleLink.file_id.in_(sib_fids),
        )
        for lk in (await session.execute(links_stmt)).scalars().all():
            if not lk.caption and (not lk.external_ref or not sib_ext_ids or lk.external_ref in sib_ext_ids):
                lk.caption = cap_500
                session.add(lk)

    if sib_ext_ids:
        try:
            if is_group:
                from src.slices.conversa.models import ConversaWhatsAppGroupMessage

                grp_rows = (
                    await session.execute(
                        select(ConversaWhatsAppGroupMessage).where(
                            ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                            ConversaWhatsAppGroupMessage.external_id.in_(sib_ext_ids),
                        )
                    )
                ).scalars().all()
                for gm in grp_rows:
                    if (gm.body or "").strip().lower() in _MEDIA_CAPTION_PLACEHOLDERS or not (gm.body or "").strip():
                        gm.body = current_caption
                        session.add(gm)
            else:
                from src.slices.conversa.models import ConversaThreadMessage

                th_rows = (
                    await session.execute(
                        select(ConversaThreadMessage).where(
                            ConversaThreadMessage.workspace_id == workspace_id,
                            ConversaThreadMessage.external_id.in_(sib_ext_ids),
                        )
                    )
                ).scalars().all()
                for tm in th_rows:
                    if (tm.body or "").strip().lower() in _MEDIA_CAPTION_PLACEHOLDERS or not (tm.body or "").strip():
                        tm.body = current_caption
                        session.add(tm)
        except ImportError:
            pass

    return current_caption


def _parse_iso_timestamp(ts_raw: Any) -> datetime:
    if isinstance(ts_raw, str) and ts_raw.strip():
        try:
            parsed = datetime.fromisoformat(ts_raw.strip().replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)


async def _bridge_contact_to_conversa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    phone: str,
    contact_name: str | None = None,
) -> Any:
    """Garante a existência do contato no App Conversa preservando name_source='manual'."""
    try:
        from src.slices.conversa.models import ConversaContact
    except ImportError:
        return None

    _, clean_phone, is_grp = normalize_whatsapp_target(phone)
    if is_grp or not clean_phone or (clean_phone.startswith("120363") and len(clean_phone) >= 16):
        return None
    is_lid_identity = clean_phone.lower().endswith("@lid")
    real_phone_val = None if is_lid_identity else clean_phone[:40]

    cand_name = (contact_name or "").strip()
    c_stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.wa_identity == clean_phone,
    )
    c_res = await session.execute(c_stmt)
    contact = c_res.scalars().first()

    ddd_meta: tuple[str, str, str] | None = None
    if not is_lid_identity:
        try:
            from src.slices.brasilapi.service import resolve_brazil_ddd_from_phone

            ddd_meta = resolve_brazil_ddd_from_phone(clean_phone)
        except ImportError:
            ddd_meta = None

    if not contact:
        initial_ficha: dict[str, Any] = {}
        if ddd_meta:
            initial_ficha["ddd"] = ddd_meta[0]
            initial_ficha["uf"] = ddd_meta[1]
            initial_ficha["estado"] = ddd_meta[2]
        contact_name = cand_name or clean_phone
        contact_fallback = (
            (real_phone_val or clean_phone.split("@", 1)[0].split(":", 1)[0]).strip()
            or "contato"
        )
        contact_slug = await generate_unique_slug(
            session,
            ConversaContact,
            raw_value=contact_name,
            scope_filters=[ConversaContact.workspace_id == workspace_id],
            fallback=contact_fallback,
            max_length=180,
        )
        contact = ConversaContact(
            workspace_id=workspace_id,
            channel="whatsapp",
            wa_identity=clean_phone,
            phone=real_phone_val,
            name=contact_name,
            slug=contact_slug,
            name_source="perfil",
            source="organico",
            ficha=initial_ficha,
        )
        session.add(contact)
        await session.flush()
    else:
        old_contact_name = (contact.name or "").strip()
        if contact.name_source == "perfil" and cand_name and cand_name != clean_phone:
            contact.name = cand_name
        if not contact.phone and real_phone_val:
            contact.phone = real_phone_val
        if (contact.name or "").strip() != old_contact_name or not (contact.slug or "").strip():
            contact_fallback = (
                (contact.phone or clean_phone.split("@", 1)[0].split(":", 1)[0]).strip()
                or "contato"
            )
            contact.slug = await generate_unique_slug(
                session,
                ConversaContact,
                raw_value=contact.name,
                scope_filters=[ConversaContact.workspace_id == workspace_id],
                fallback=contact_fallback,
                max_length=180,
                exclude_id=contact.id,
            )
        if ddd_meta:
            ficha_copy = dict(contact.ficha or {})
            if "uf" not in ficha_copy:
                ficha_copy["ddd"] = ddd_meta[0]
                ficha_copy["uf"] = ddd_meta[1]
                ficha_copy["estado"] = ddd_meta[2]
                contact.ficha = ficha_copy
        session.add(contact)

    return contact


async def _bridge_direct_message_to_conversa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    phone: str,
    contact_name: str | None,
    content: str,
    media_type: str = "text",
    media_url: str | None = None,
    media_mimetype: str | None = None,
    media_filename: str | None = None,
    is_from_me: bool = False,
    external_id: str | None = None,
    msg_time: datetime | None = None,
    increment_unread: bool = True,
    instance_id: uuid.UUID | None = None,
    resolved_url_out: list[str] | None = None,
    is_historical: bool = False,
    caption: str | None = None,
    album_id: str | None = None,
    quoted_message_id: str | None = None,
    quoted_participant: str | None = None,
    quoted_text: str | None = None,
    emit_sse: bool = True,
) -> bool:
    """Sincroniza mensagens 1:1 (recebidas ou enviadas pelo aparelho) na Caixa de Entrada e Contatos do Conversa."""
    try:
        from src.slices.conversa.models import ConversaThread, ConversaThreadMessage
    except ImportError:
        return False

    contact = await _bridge_contact_to_conversa(session, workspace_id, phone, contact_name)
    if not contact:
        return False

    ts = msg_time or datetime.now(UTC)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)

    normalized_url = _normalize_gateway_media_url(instance_id, media_url)
    msg_type = (
        "image"
        if media_type == "sticker"
        else media_type
        if media_type in ("text", "image", "audio", "video", "document")
        else "text"
    )
    resolved_doc_name = (media_filename or "").strip() or _extract_filename_from_url(normalized_url)
    explicit_cap = (caption or "").strip() or None
    raw_body = (content or "").strip()
    if msg_type == "document":
        bridge_caption = explicit_cap or (
            raw_body
            if raw_body
            and raw_body.lower() not in _MEDIA_CAPTION_PLACEHOLDERS
            and raw_body != resolved_doc_name
            else None
        )
        body_text = bridge_caption or resolved_doc_name or "[document]"
    else:
        bridge_caption = explicit_cap or (
            raw_body if msg_type != "text" and raw_body.lower() not in _MEDIA_CAPTION_PLACEHOLDERS and raw_body else None
        )
        body_text = bridge_caption or raw_body or f"[{msg_type}]"

    inferred_mime = media_mimetype
    if not inferred_mime and (resolved_doc_name or normalized_url):
        inferred_mime = mimetypes.guess_type(resolved_doc_name or normalized_url or "")[0]

    preview = body_text[:480]

    t_stmt = (
        select(ConversaThread)
        .where(
            ConversaThread.workspace_id == workspace_id,
            ConversaThread.contact_id == contact.id,
            ConversaThread.is_test.is_(False),
        )
        .order_by(ConversaThread.started_at.desc(), ConversaThread.created_at.desc())
    )
    t_res = await session.execute(t_stmt)
    contact_threads = list(t_res.scalars().all())
    thread_ids_for_contact = [ct.id for ct in contact_threads]

    existing_msg = None
    if external_id and thread_ids_for_contact:
        dup_stmt = select(ConversaThreadMessage).where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id.in_(thread_ids_for_contact),
            ConversaThreadMessage.external_id == external_id,
        )
        dup_res = await session.execute(dup_stmt)
        existing_msg = dup_res.scalars().first()
        if existing_msg is not None and msg_time is not None:
            cur_em_dt = existing_msg.created_at
            if cur_em_dt is not None and cur_em_dt.tzinfo is None:
                cur_em_dt = cur_em_dt.replace(tzinfo=UTC)
            if cur_em_dt is None or abs((cur_em_dt - ts).total_seconds()) > 60:
                existing_msg.created_at = ts
                existing_msg.updated_at = ts
                session.add(existing_msg)
        if existing_msg and existing_msg.media_url and existing_msg.media_url.startswith("/api/v1/storage/files/"):
            if resolved_url_out is not None:
                resolved_url_out.append(existing_msg.media_url)
            return False

    open_thread = next(
        (ct for ct in contact_threads if ct.status == "open" and ct.closed_at is None),
        None,
    )
    closed_threads = [
        ct for ct in contact_threads if ct.status != "open" or ct.closed_at is not None
    ]

    thread: ConversaThread | None = None
    created_new_thread = False

    if existing_msg is not None:
        thread = next((ct for ct in contact_threads if ct.id == existing_msg.thread_id), open_thread)
    elif is_historical:
        # Se a mensagem histórica pertence ao período de uma conversa já encerrada,
        # vincula-a à sessão histórica sem reabrir nem criar conversa ativa na Caixa de Entrada.
        matched_closed: ConversaThread | None = None
        for ct in reversed(closed_threads):
            c_end = ct.closed_at or ct.updated_at
            if c_end and c_end.tzinfo is None:
                c_end = c_end.replace(tzinfo=UTC)
            if c_end and ts <= c_end:
                matched_closed = ct
                break
        if matched_closed is not None:
            thread = matched_closed
        elif open_thread is not None:
            thread = open_thread
    else:
        thread = open_thread

    if thread is None:
        created_new_thread = True
        new_tid = uuid.uuid4()
        from src.slices.conversa.service import generate_unique_thread_code

        new_tcode = await generate_unique_thread_code(session, workspace_id, new_tid)
        thread = ConversaThread(
            id=new_tid,
            code=new_tcode,
            workspace_id=workspace_id,
            contact_id=contact.id,
            channel="whatsapp",
            status="open",
            started_at=ts,
            closed_at=None,
            ai_paused=False,
            unread_count=1 if (not is_from_me and increment_unread) else 0,
            last_message_preview=preview,
            last_message_at=ts,
            last_inbound_at=ts if not is_from_me else None,
            is_test=False,
        )
        session.add(thread)
        await session.flush()

    # Se houver mídia real disponível no gateway/disco, persiste no Hub Único de Arquivos (ADR-0008)
    if normalized_url or media_type != "text":
        try:
            from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

            stored_f, storage_dl_url, _ = await bridge_whatsapp_media_to_storage(
                session=session,
                workspace_id=workspace_id,
                instance_id=instance_id,
                media_type=media_type,
                raw_media_url=media_url or normalized_url,
                media_filename=resolved_doc_name,
                media_mimetype=inferred_mime,
                context_group="direct",
                context_id=str(thread.id),
                context_label=contact.name,
                target_route=f"/crm/inbox?thread={thread.id}",
                external_ref=external_id,
                sender_name="WhatsApp" if is_from_me else contact.name,
                caption=bridge_caption,
                occurred_at=ts,
                whatsapp_contact_id=contact.id,
                contact_phone=contact.phone or phone,
                album_id=album_id,
            )
            if storage_dl_url:
                normalized_url = storage_dl_url
                if stored_f and stored_f.content_type:
                    inferred_mime = stored_f.content_type
                if resolved_url_out is not None:
                    resolved_url_out.append(storage_dl_url)
        except Exception as exc:
            logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante ao arquivar mídia 1:1: {exc}")

    clean_qid = (quoted_message_id or "").strip()[:140] or None
    clean_qtxt = (quoted_text or "").strip()[:2000] or None
    clean_qpart = (quoted_participant or "").strip() or None
    resolved_q_sender: str | None = None
    if clean_qid or clean_qtxt:
        if clean_qid and thread is not None:
            q_orig_res = await session.execute(
                select(ConversaThreadMessage)
                .where(
                    ConversaThreadMessage.workspace_id == workspace_id,
                    ConversaThreadMessage.thread_id == thread.id,
                    ConversaThreadMessage.external_id == clean_qid,
                )
                .limit(1)
            )
            q_orig = q_orig_res.scalars().first()
            if q_orig is not None:
                resolved_q_sender = (
                    q_orig.sender_name
                    or ("Você" if q_orig.direction == "outbound" else contact.name)
                )
                if not clean_qtxt and q_orig.body:
                    clean_qtxt = q_orig.body[:500]
        if not resolved_q_sender:
            if clean_qpart:
                qpart_tok = clean_qpart.split("@", 1)[0].split(":", 1)[0]
                peer_digits = re.sub(r"\D+", "", phone or "")
                contact_id_tok = (contact.wa_identity or "").split("@", 1)[0].split(":", 1)[0]
                is_peer = bool(
                    qpart_tok
                    and (
                        qpart_tok == peer_digits
                        or qpart_tok == contact_id_tok
                        or (len(qpart_tok) >= 8 and peer_digits.endswith(qpart_tok[-8:]))
                    )
                )
                resolved_q_sender = contact.name if is_peer else "Você"
            else:
                resolved_q_sender = contact.name

    if not created_new_thread:
        if existing_msg:
            updated = False
            if normalized_url and existing_msg.media_url != normalized_url:
                existing_msg.media_url = normalized_url
                updated = True
            if inferred_mime and not existing_msg.media_mime_type:
                existing_msg.media_mime_type = inferred_mime
                updated = True
            if existing_msg.body in ("[document]", "") and body_text != "[document]":
                existing_msg.body = body_text
                updated = True
            if clean_qid and not existing_msg.quoted_message_id:
                existing_msg.quoted_message_id = clean_qid
                updated = True
            if resolved_q_sender and not existing_msg.quoted_sender_name:
                existing_msg.quoted_sender_name = resolved_q_sender[:160]
                updated = True
            if clean_qtxt and not existing_msg.quoted_text:
                existing_msg.quoted_text = clean_qtxt
                updated = True
            if updated:
                session.add(existing_msg)
            return False

        cur_start = thread.started_at
        if cur_start and cur_start.tzinfo is None:
            cur_start = cur_start.replace(tzinfo=UTC)
        if cur_start is None or ts < cur_start:
            thread.started_at = ts

        last_at = thread.last_message_at
        if last_at and last_at.tzinfo is None:
            last_at = last_at.replace(tzinfo=UTC)
        if last_at is None or ts >= last_at:
            thread.last_message_preview = preview
            thread.last_message_at = ts

        if not is_from_me:
            if not is_historical and thread.status == "open" and thread.closed_at is None:
                if increment_unread:
                    thread.unread_count = (thread.unread_count or 0) + 1
            last_in = thread.last_inbound_at
            if last_in and last_in.tzinfo is None:
                last_in = last_in.replace(tzinfo=UTC)
            if last_in is None or ts >= last_in:
                thread.last_inbound_at = ts
        session.add(thread)

    direct_ext_id = external_id or f"wa_{uuid.uuid4().hex[:12]}"
    from src.slices.conversa.service import generate_unique_message_code

    new_tmsg_id = uuid.uuid4()
    new_tmsg_code = await generate_unique_message_code(session, workspace_id, new_tmsg_id)
    t_msg = ConversaThreadMessage(
        id=new_tmsg_id,
        code=new_tmsg_code,
        workspace_id=workspace_id,
        thread_id=thread.id,
        direction="outbound" if is_from_me else "inbound",
        sender_type="human" if is_from_me else "contact",
        sender_name="WhatsApp" if is_from_me else contact.name,
        message_type=msg_type,
        body=body_text,
        media_url=normalized_url,
        media_mime_type=inferred_mime,
        quoted_message_id=clean_qid,
        quoted_sender_name=resolved_q_sender[:160] if resolved_q_sender else None,
        quoted_text=clean_qtxt,
        external_id=direct_ext_id,
        status="sent" if (is_from_me and not is_historical) else "delivered",
        created_at=ts,
        updated_at=ts,
    )
    if is_from_me and external_id:
        for cached_rec in pop_pending_receipts(workspace_id, external_id):
            apply_direct_message_receipt(
                t_msg,
                next_status=str(cached_rec.get("status") or "delivered"),
                receipt_type=str(cached_rec.get("receipt_type") or ""),
                receipt_ts=cached_rec.get("timestamp") or ts,
            )
    session.add(t_msg)
    if emit_sse:
        await session.flush()
        _queue_conversa_event_safe(
            session,
            workspace_id,
            "message.new",
            {
                "thread_id": str(thread.id),
                "message_id": str(t_msg.id),
                "external_id": direct_ext_id,
                "instance_id": str(instance_id) if instance_id else None,
            },
        )
        _queue_conversa_event_safe(
            session,
            workspace_id,
            "conversation.updated",
            {"thread_id": str(thread.id), "unread_count": thread.unread_count},
        )
    return True


async def _bridge_group_to_conversa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_name: str,
    group_jid: str,
    subject: str | None = None,
    description: str | None = None,
    participant_count: int = 0,
    messages: list[dict[str, Any]] | None = None,
    increment_unread: bool = True,
    instance_id: uuid.UUID | None = None,
    reopen_on_activity: bool = False,
    emit_sse: bool = True,
    is_announce: bool | None = None,
    me_is_admin: bool | None = None,
    is_participant: bool | None = None,
) -> Any:
    """Sincroniza um grupo (@g.us) e suas mensagens na aba Grupos do App Conversa."""
    try:
        from src.slices.conversa.models import (
            ConversaContact,
            ConversaWhatsAppGroup,
            ConversaWhatsAppGroupMessage,
        )
    except ImportError:
        return None

    clean_jid = (group_jid or "").strip()
    if not clean_jid:
        return None

    g_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.group_jid == clean_jid,
    )
    g_res = await session.execute(g_stmt)
    group = g_res.scalars().first()

    clean_subject = (subject or "").strip()
    created_new_group = False
    meta_changed = False
    if not group:
        created_new_group = True
        group_subject_raw = clean_subject if clean_subject and clean_subject != clean_jid else ""
        group_fallback = clean_jid.split("@", 1)[0].strip() or "grupo"
        group_slug = await generate_unique_slug(
            session,
            ConversaWhatsAppGroup,
            raw_value=group_subject_raw or group_fallback,
            scope_filters=[ConversaWhatsAppGroup.workspace_id == workspace_id],
            fallback=group_fallback,
            max_length=180,
        )
        eff_is_participant = bool(is_participant) if is_participant is not None else True
        eff_me_admin = (bool(me_is_admin) if me_is_admin is not None else False) and eff_is_participant
        group = ConversaWhatsAppGroup(
            workspace_id=workspace_id,
            group_jid=clean_jid,
            instance_name=instance_name,
            subject=clean_subject or clean_jid,
            slug=group_slug,
            description=description,
            participant_count=max(0, int(participant_count or 0)),
            is_monitored=bool(reopen_on_activity),
            is_announce=bool(is_announce) if is_announce is not None else False,
            me_is_admin=eff_me_admin,
            is_participant=eff_is_participant,
            unread_count=0,
            last_message_at=None,
        )
        session.add(group)
        await session.flush()
    else:
        old_group_subject = (group.subject or "").strip()
        if clean_subject and clean_subject != clean_jid and group.subject != clean_subject:
            group.subject = clean_subject
            meta_changed = True
        if (group.subject or "").strip() != old_group_subject or not (group.slug or "").strip():
            group_subject_raw = group.subject if group.subject and group.subject != clean_jid else ""
            group_fallback = clean_jid.split("@", 1)[0].strip() or "grupo"
            group.slug = await generate_unique_slug(
                session,
                ConversaWhatsAppGroup,
                raw_value=group_subject_raw or group_fallback,
                scope_filters=[ConversaWhatsAppGroup.workspace_id == workspace_id],
                fallback=group_fallback,
                max_length=180,
                exclude_id=group.id,
            )
        if description is not None and description != "" and group.description != description:
            group.description = description
            meta_changed = True
        if participant_count and int(participant_count) > 0 and group.participant_count != int(participant_count):
            group.participant_count = int(participant_count)
            meta_changed = True
        if is_announce is not None and group.is_announce != bool(is_announce):
            group.is_announce = bool(is_announce)
            meta_changed = True
        if is_participant is not None and group.is_participant != bool(is_participant):
            group.is_participant = bool(is_participant)
            meta_changed = True
        if me_is_admin is not None:
            next_admin = bool(me_is_admin) and group.is_participant
            if group.me_is_admin != next_admin:
                group.me_is_admin = next_admin
                meta_changed = True
        elif not group.is_participant and group.me_is_admin:
            group.me_is_admin = False
            meta_changed = True
        group.instance_name = instance_name
        session.add(group)

    batch_sender_by_ext: dict[str, tuple[str, str]] = {}
    for m in messages or []:
        ext_id = m.get("message_id")
        raw_txt = str(m.get("content") or "").strip()
        m_type = str(m.get("media_type") or "text").strip().lower() or "text"
        m_url = _normalize_gateway_media_url(instance_id, m.get("media_url"))
        m_filename = str(m.get("media_filename") or "").strip() or _extract_filename_from_url(m_url)
        m_album_id = str(m.get("album_id") or "").strip() or None
        grp_caption_val = _resolve_inbound_media_caption(m_type, m, m_filename)

        if not raw_txt and not m_url and not m_filename:
            continue

        if m_type == "document":
            body_val = grp_caption_val or m_filename or "[document]"
        else:
            body_val = grp_caption_val or raw_txt or f"[{m_type}]"

        is_from_me = bool(m.get("is_from_me", False))
        sender_name = str(m.get("sender_name") or ("Você" if is_from_me else "Participante")).strip()
        sender_phone = str(m.get("sender_phone") or "").strip() or None
        sender_jid = str(m.get("sender_jid") or sender_phone or "unknown@s.whatsapp.net").strip()
        ts = _parse_iso_timestamp(m.get("timestamp"))
        if ext_id:
            batch_sender_by_ext[str(ext_id)] = (sender_name, body_val)

        q_id = str(m.get("quoted_message_id") or "").strip()[:140] or None
        q_part = str(m.get("quoted_participant") or "").strip()[:140] or None
        q_txt = str(m.get("quoted_text") or "").strip()[:2000] or None
        q_sender = str(m.get("quoted_sender_name") or "").strip()[:160] or None
        if (q_id or q_txt) and not q_sender:
            if q_id and q_id in batch_sender_by_ext:
                q_sender = batch_sender_by_ext[q_id][0]
                if not q_txt:
                    q_txt = batch_sender_by_ext[q_id][1][:500]
            elif q_id:
                orig_g_res = await session.execute(
                    select(ConversaWhatsAppGroupMessage)
                    .where(
                        ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                        ConversaWhatsAppGroupMessage.group_id == group.id,
                        ConversaWhatsAppGroupMessage.external_id == q_id,
                    )
                    .limit(1)
                )
                orig_g = orig_g_res.scalars().first()
                if orig_g is not None:
                    q_sender = orig_g.sender_name
                    if not q_txt and orig_g.body:
                        q_txt = orig_g.body[:500]
            if not q_sender and q_part:
                q_tok = q_part.split("@", 1)[0].split(":", 1)[0].strip()
                if q_tok:
                    q_contact_res = await session.execute(
                        select(ConversaContact)
                        .where(
                            ConversaContact.workspace_id == workspace_id,
                            or_(
                                ConversaContact.wa_identity == q_part,
                                ConversaContact.wa_user_id == q_tok,
                                ConversaContact.phone == q_tok,
                            ),
                        )
                        .limit(1)
                    )
                    q_contact = q_contact_res.scalars().first()
                    if q_contact and q_contact.name:
                        q_sender = q_contact.name[:160]
                    else:
                        q_sender = q_tok[:160]

        existing_gmsg = None
        if ext_id:
            dup_stmt = select(ConversaWhatsAppGroupMessage).where(
                ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                ConversaWhatsAppGroupMessage.group_id == group.id,
                ConversaWhatsAppGroupMessage.external_id == str(ext_id),
            )
            dup_res = await session.execute(dup_stmt)
            existing_gmsg = dup_res.scalars().first()
            if existing_gmsg is not None and m.get("timestamp"):
                cur_gm_dt = existing_gmsg.created_at
                if cur_gm_dt is not None and cur_gm_dt.tzinfo is None:
                    cur_gm_dt = cur_gm_dt.replace(tzinfo=UTC)
                if cur_gm_dt is None or abs((cur_gm_dt - ts).total_seconds()) > 60:
                    existing_gmsg.created_at = ts
                    existing_gmsg.updated_at = ts
                    session.add(existing_gmsg)
            if existing_gmsg and (existing_gmsg.media_url or "").startswith("/api/v1/storage/files/"):
                m["resolved_media_url"] = existing_gmsg.media_url
                continue

        if m_url or m.get("media_data") or m_type != "text":
            try:
                from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

                _, storage_dl_url, _ = await bridge_whatsapp_media_to_storage(
                    session=session,
                    workspace_id=workspace_id,
                    instance_id=instance_id,
                    media_type=m_type,
                    raw_media_url=m.get("media_url") or m_url,
                    media_data_b64=m.get("media_data"),
                    media_filename=m_filename,
                    media_mimetype=m.get("media_mimetype"),
                    context_group="groups",
                    context_id=group.group_jid,
                    context_label=group.subject,
                    target_route=f"/crm/grupos?group={group.id}",
                    external_ref=str(ext_id) if ext_id else None,
                    sender_name=sender_name,
                    caption=grp_caption_val,
                    occurred_at=ts,
                    contact_phone=sender_phone,
                    album_id=m_album_id,
                )
                if storage_dl_url:
                    m_url = storage_dl_url
                    m["resolved_media_url"] = storage_dl_url
            except Exception as exc:
                logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante ao arquivar mídia de grupo: {exc}")

        if existing_gmsg:
            updated = False
            if m_url and existing_gmsg.media_url != m_url:
                existing_gmsg.media_url = m_url
                updated = True
            if existing_gmsg.body in ("[document]", "") and body_val != "[document]":
                existing_gmsg.body = body_val
                updated = True
            if q_id and not existing_gmsg.quoted_message_id:
                existing_gmsg.quoted_message_id = q_id
                updated = True
            if q_part and not existing_gmsg.quoted_participant:
                existing_gmsg.quoted_participant = q_part
                updated = True
            if q_sender and not existing_gmsg.quoted_sender_name:
                existing_gmsg.quoted_sender_name = q_sender
                updated = True
            if q_txt and not existing_gmsg.quoted_text:
                existing_gmsg.quoted_text = q_txt
                updated = True
            if updated:
                session.add(existing_gmsg)
            continue

        normalized_grp_mtype = (
            "image"
            if m_type == "sticker"
            else m_type
            if m_type in ("text", "image", "audio", "video", "document")
            else "text"
        )
        g_ext = str(ext_id) if ext_id else f"grp_{uuid.uuid4().hex[:12]}"
        from src.slices.conversa.service import generate_unique_message_code

        new_gmsg_id = uuid.uuid4()
        new_gmsg_code = await generate_unique_message_code(session, workspace_id, new_gmsg_id)
        g_msg = ConversaWhatsAppGroupMessage(
            id=new_gmsg_id,
            code=new_gmsg_code,
            workspace_id=workspace_id,
            group_id=group.id,
            sender_jid=sender_jid,
            sender_name=sender_name,
            sender_phone=sender_phone,
            direction="outbound" if is_from_me else "inbound",
            message_type=normalized_grp_mtype,
            body=body_val,
            media_url=m_url,
            quoted_message_id=q_id,
            quoted_participant=q_part,
            quoted_sender_name=q_sender,
            quoted_text=q_txt,
            external_id=g_ext,
            status="sent" if is_from_me else "delivered",
            created_at=ts,
            updated_at=ts,
        )
        if is_from_me and ext_id:
            for cached_rec in pop_pending_receipts(workspace_id, str(ext_id)):
                apply_group_message_receipt(
                    g_msg,
                    group_participant_count=group.participant_count or 1,
                    next_status=str(cached_rec.get("status") or "delivered"),
                    receipt_type=str(cached_rec.get("receipt_type") or ""),
                    receipt_ts=cached_rec.get("timestamp") or ts,
                    sender_jid=cached_rec.get("sender_jid"),
                    sender_phone=cached_rec.get("sender_phone"),
                    sender_name=cached_rec.get("sender_name"),
                )
        session.add(g_msg)
        prev_grp_at = group.last_message_at
        if prev_grp_at and prev_grp_at.tzinfo is None:
            prev_grp_at = prev_grp_at.replace(tzinfo=UTC)
        if prev_grp_at is None or ts >= prev_grp_at:
            group.last_message_preview = f"{sender_name}: {body_val}"[:480]
            group.last_message_at = ts
        if reopen_on_activity:
            group.is_monitored = True
            if is_from_me:
                group.unread_count = 0
        if not is_from_me and increment_unread:
            group.is_monitored = True
            group.unread_count = (group.unread_count or 0) + 1
        session.add(group)
        if emit_sse:
            await session.flush()
            _queue_conversa_event_safe(
                session,
                workspace_id,
                "group.message.new",
                {
                    "group_id": str(group.id),
                    "message_id": str(g_msg.id),
                    "external_id": g_ext,
                    "instance_id": str(instance_id) if instance_id else None,
                },
            )
            _queue_conversa_event_safe(
                session,
                workspace_id,
                "group.updated",
                {"group_id": str(group.id), "unread_count": group.unread_count},
            )

    if created_new_group and not reopen_on_activity and group.last_message_at is not None:
        from src.slices.conversa.service import INACTIVITY_AUTO_RESOLVE_HOURS, _ensure_utc

        grp_last = _ensure_utc(group.last_message_at)
        if grp_last is not None and grp_last > (
            datetime.now(UTC) - timedelta(hours=INACTIVITY_AUTO_RESOLVE_HOURS)
        ):
            group.is_monitored = True
            session.add(group)

    if emit_sse and (meta_changed or created_new_group) and not messages:
        await session.flush()
        _queue_conversa_event_safe(
            session,
            workspace_id,
            "group.updated",
            {
                "group_id": str(group.id),
                "is_announce": group.is_announce,
                "me_is_admin": group.me_is_admin,
                "is_participant": group.is_participant,
                "can_send_messages": group.can_send_messages,
                "send_restriction_reason": group.send_restriction_reason,
            },
        )

    return group


def _is_real_whatsapp_external_id(ext_id: str | None) -> bool:
    if not ext_id:
        return False
    val = ext_id.strip()
    if not val:
        return False
    return not val.startswith(("wamsg_", "wa_", "grp_", "out_", "in_", "mock_"))


async def sync_instance_data(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> dict[str, Any]:
    """Sincroniza contatos, grupos, solicita lotes de histórico sob demanda e espelha mensagens no App Conversa."""
    instance = await get_instance(session, workspace_id, instance_id)

    # 1. Aciona o endpoint /api/sessions/{id}/sync no Gateway Go para puxar grupos e contatos do whatsmeow
    gateway_groups = 0
    gateway_contacts = 0
    gateway_synced_ok = False
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/sync"
            )
            if resp.status_code == 503:
                instance.status = "disconnected"
                instance.qr_code = None
                session.add(instance)
                await session.commit()
                raise AppException(
                    message=(
                        "Esta instância não está pareada no WhatsApp no momento. "
                        "Clique em 'Conectar QR Code' para escanear com o celular e sincronizar todas as mensagens."
                    ),
                    status_code=409,
                    code="WHATSAPP_NOT_PAIRED",
                )
            if resp.status_code == 200:
                gateway_synced_ok = True
                if instance.status != "connected":
                    instance.status = "connected"
                    session.add(instance)
                gw_data = resp.json()
                conversa_enabled = bool(getattr(instance, "enable_conversa", True))
                for c_item in gw_data.get("contacts") or []:
                    c_phone = str(c_item.get("phone") or "").strip()
                    c_name = str(c_item.get("contact_name") or "").strip()
                    if c_phone:
                        if conversa_enabled:
                            await _bridge_contact_to_conversa(
                                session, workspace_id, c_phone, c_name
                            )
                        gateway_contacts += 1
                for grp_item in gw_data.get("groups") or []:
                    g_jid = str(grp_item.get("group_jid") or "").strip()
                    if g_jid:
                        if conversa_enabled:
                            raw_announce = grp_item.get("is_announce")
                            raw_me_admin = grp_item.get("me_is_admin")
                            raw_is_part = grp_item.get("is_participant")
                            await _bridge_group_to_conversa(
                                session=session,
                                workspace_id=workspace_id,
                                instance_name=instance.name,
                                group_jid=g_jid,
                                subject=str(grp_item.get("subject") or g_jid),
                                description=grp_item.get("description"),
                                participant_count=int(grp_item.get("participant_count") or 0),
                                messages=[],
                                increment_unread=False,
                                instance_id=instance.id,
                                is_announce=bool(raw_announce) if raw_announce is not None else None,
                                me_is_admin=bool(raw_me_admin) if raw_me_admin is not None else None,
                                is_participant=bool(raw_is_part) if raw_is_part is not None else None,
                            )
                        gateway_groups += 1
                if gateway_groups == 0 and gw_data.get("groups_count"):
                    gateway_groups = int(gw_data.get("groups_count", 0))
                if gateway_contacts == 0 and gw_data.get("contacts_count"):
                    gateway_contacts = int(gw_data.get("contacts_count", 0))
                await session.flush()
    except AppException:
        raise
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha ao acionar sync no gateway para {instance.id}: {exc}")

    # 2. Espelha conversas e mensagens de whatsapp_conversations / whatsapp_messages sem duplicar
    conv_stmt = (
        select(WhatsAppConversation)
        .where(
            WhatsAppConversation.workspace_id == workspace_id,
            WhatsAppConversation.instance_id == instance.id,
        )
        .order_by(WhatsAppConversation.updated_at.desc())
    )
    conv_res = await session.execute(conv_stmt)
    existing_convs = list(conv_res.scalars().all())

    backfilled_messages = 0
    history_anchors: list[dict[str, Any]] = []
    conversa_enabled_sync = bool(getattr(instance, "enable_conversa", True))

    for conv in existing_convs:
        raw_phone = str(conv.contact_phone or "").strip()
        clean_num = "".join(c for c in raw_phone if c.isdigit())
        is_group_id = raw_phone.lower().endswith("@g.us") or (
            clean_num.startswith("120363") and len(clean_num) >= 16
        )
        group_jid_val = raw_phone if raw_phone.lower().endswith("@g.us") else f"{clean_num}@g.us"

        if not is_group_id and conversa_enabled_sync:
            await _bridge_contact_to_conversa(
                session, workspace_id, conv.contact_phone, conv.contact_name
            )

        m_stmt = (
            select(WhatsAppMessage)
            .where(WhatsAppMessage.conversation_id == conv.id)
            .order_by(WhatsAppMessage.created_at.asc())
        )
        m_res = await session.execute(m_stmt)
        conv_msgs = list(m_res.scalars().all())

        oldest_real = next(
            (wm for wm in conv_msgs if _is_real_whatsapp_external_id(wm.external_id)),
            None,
        )
        if oldest_real is not None and len(history_anchors) < 40:
            chat_jid_anchor = (
                group_jid_val
                if is_group_id
                else (
                    raw_phone
                    if "@" in raw_phone
                    else f"{clean_num}@s.whatsapp.net"
                )
            )
            history_anchors.append(
                {
                    "chat_jid": chat_jid_anchor,
                    "sender_jid": (
                        oldest_real.from_phone
                        if is_group_id and oldest_real.direction == "inbound"
                        else chat_jid_anchor
                    ),
                    "message_id": oldest_real.external_id,
                    "is_from_me": oldest_real.direction == "outbound",
                    "timestamp": (
                        oldest_real.created_at.isoformat()
                        if oldest_real.created_at
                        else datetime.now(UTC).isoformat()
                    ),
                    "count": 50,
                }
            )

        for w_msg in conv_msgs:
            normalized_url = _normalize_gateway_media_url(instance.id, w_msg.media_url)
            if normalized_url != w_msg.media_url:
                w_msg.media_url = normalized_url
                session.add(w_msg)

            ext_key = (w_msg.external_id or "").strip() or f"wamsg_{w_msg.id}"

            if not conversa_enabled_sync:
                continue

            if is_group_id:
                grp_item_dict: dict[str, Any] = {
                    "message_id": ext_key,
                    "content": w_msg.content or w_msg.caption or "",
                    "caption": w_msg.caption,
                    "media_type": w_msg.media_type or "text",
                    "media_url": normalized_url,
                    "media_filename": w_msg.media_filename,
                    "media_mimetype": w_msg.media_mimetype,
                    "quoted_message_id": w_msg.quoted_message_id,
                    "quoted_text": w_msg.quoted_text,
                    "is_from_me": (w_msg.direction == "outbound"),
                    "sender_name": conv.contact_name or "Participante",
                    "timestamp": w_msg.created_at.isoformat() if w_msg.created_at else None,
                }
                await _bridge_group_to_conversa(
                    session=session,
                    workspace_id=workspace_id,
                    instance_name=instance.name,
                    group_jid=group_jid_val,
                    subject=conv.contact_name or group_jid_val,
                    messages=[grp_item_dict],
                    increment_unread=False,
                    instance_id=instance.id,
                )
                resolved_g = str(grp_item_dict.get("resolved_media_url") or "").strip()
                if resolved_g and w_msg.media_url != resolved_g:
                    w_msg.media_url = resolved_g
                    session.add(w_msg)
            else:
                sync_resolved: list[str] = []
                added = await _bridge_direct_message_to_conversa(
                    session=session,
                    workspace_id=workspace_id,
                    phone=conv.contact_phone,
                    contact_name=conv.contact_name,
                    content=w_msg.content or w_msg.caption or "",
                    media_type=w_msg.media_type or "text",
                    media_url=normalized_url,
                    media_mimetype=w_msg.media_mimetype,
                    media_filename=w_msg.media_filename,
                    is_from_me=(w_msg.direction == "outbound"),
                    external_id=ext_key,
                    msg_time=w_msg.created_at,
                    increment_unread=False,
                    instance_id=instance.id,
                    resolved_url_out=sync_resolved,
                    is_historical=True,
                    caption=w_msg.caption,
                    quoted_message_id=w_msg.quoted_message_id,
                    quoted_text=w_msg.quoted_text,
                )
                if sync_resolved and w_msg.media_url != sync_resolved[0]:
                    w_msg.media_url = sync_resolved[0]
                    session.add(w_msg)
                if added:
                    backfilled_messages += 1

    if conversa_enabled_sync:
        try:
            from src.slices.conversa.service import auto_resolve_inactive_conversations

            await auto_resolve_inactive_conversations(
                session,
                workspace_id=workspace_id,
                commit=False,
            )
        except ImportError:
            pass

    await session.flush()

    # 3. Solicita ativamente lotes mais antigos ao celular via On-Demand HistorySync
    history_requests_sent = 0
    if gateway_synced_ok and history_anchors:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                for anchor in history_anchors:
                    h_resp = await client.post(
                        f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/history-sync",
                        json=anchor,
                    )
                    if h_resp.status_code == 200:
                        history_requests_sent += 1
        except Exception as exc:
            logger.warning(
                f"[WhatsApp] Aviso ao solicitar history-sync sob demanda para {instance.id}: {exc}"
            )

    return {
        "status": "synced",
        "instance_id": str(instance.id),
        "backfilled_messages": backfilled_messages,
        "gateway_groups": gateway_groups,
        "gateway_contacts": gateway_contacts,
        "history_requests_sent": history_requests_sent,
    }


_WORKSPACE_INSTANCE_CACHE: dict[uuid.UUID, tuple[uuid.UUID, float]] = {}


async def fetch_gateway_avatar(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target: str,
    instance_id: uuid.UUID | None = None,
    full: bool = False,
) -> tuple[bytes, str] | None:
    """Busca o avatar de um contato ou grupo no gateway whatsmeow com cache em disco."""
    import time

    cleaned_target = (target or "").strip()
    if not cleaned_target:
        return None
    if "@" in cleaned_target:
        cleaned_target = re.sub(r":\d+@", "@", cleaned_target)

    resolved_inst_id = instance_id
    if resolved_inst_id is None:
        now = time.monotonic()
        cached = _WORKSPACE_INSTANCE_CACHE.get(workspace_id)
        if cached and cached[1] > now:
            resolved_inst_id = cached[0]
        else:
            inst_stmt = (
                select(WhatsAppInstance)
                .where(
                    WhatsAppInstance.workspace_id == workspace_id,
                    WhatsAppInstance.is_active.is_(True),
                )
                .order_by(
                    (WhatsAppInstance.status == "connected").desc(),
                    WhatsAppInstance.updated_at.desc(),
                )
                .limit(1)
            )
            inst_res = await session.execute(inst_stmt)
            inst = inst_res.scalars().first()
            if inst:
                resolved_inst_id = inst.id
                _WORKSPACE_INSTANCE_CACHE[workspace_id] = (resolved_inst_id, now + 60.0)

    if not resolved_inst_id:
        return None

    # Devolve a conexão ao pool antes de esperar o gateway (até 8 s): rajadas de avatares
    # esgotavam o pool e atrasavam as demais rotas (ZQW-9ZT).
    await release_db_connection(session)

    encoded_target = urllib.parse.quote(cleaned_target)
    full_qs = "&full=1" if full else ""
    url = f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{resolved_inst_id}/avatar?jid={encoded_target}{full_qs}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url)
            if resp.status_code == 200 and len(resp.content) > 100:
                content_type = resp.headers.get("content-type", "image/jpeg")
                return resp.content, content_type
    except Exception:
        return None
    return None


async def fetch_gateway_media(
    instance_id: uuid.UUID,
    filename: str,
) -> tuple[bytes, str]:
    """Busca um arquivo de mídia no container whatsapp-gateway para servir via proxy na API."""
    safe_name = urllib.parse.unquote(filename).split("/")[-1].split("\\")[-1]
    encoded_name = urllib.parse.quote(safe_name)
    url = f"{settings.WHATSAPP_GATEWAY_URL}/media/{instance_id}/{encoded_name}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=0.8)) as client:
            resp = await client.get(url)
    except httpx.RequestError as exc:
        raise NotFoundException(message="Arquivo de mídia não encontrado no gateway.") from exc
    if resp.status_code != 200:
        raise NotFoundException(message="Arquivo de mídia não encontrado no gateway.")
    content_type = resp.headers.get("content-type", "application/octet-stream")
    if content_type in ("application/octet-stream", "text/plain", ""):
        guessed, _ = mimetypes.guess_type(safe_name)
        if guessed:
            content_type = guessed
        elif safe_name.lower().endswith(".kml"):
            content_type = "application/vnd.google-earth.kml+xml"
    return resp.content, content_type


async def handle_webhook_event(
    session: AsyncSession,
    event_payload: WhatsAppWebhookPayload,
    signature: str | None = None,
    raw_body: bytes | None = None,
) -> dict[str, Any]:
    """Processa eventos enviados pelo WhatsApp Gateway (mensagens 1:1, grupos, history sync, conexão)."""
    # Em produção, exige obrigatoriamente X-Webhook-Signature HMAC-SHA256 válida
    if settings.is_production and settings.WHATSAPP_WEBHOOK_SECRET:
        if not signature or not raw_body:
            raise AppException(message="Assinatura do webhook obrigatória", status_code=401)
    if signature and raw_body and settings.WHATSAPP_WEBHOOK_SECRET:
        expected = hmac.new(
            settings.WHATSAPP_WEBHOOK_SECRET.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise AppException(message="Assinatura do webhook inválida", status_code=401)

    event_type = event_payload.event
    data = event_payload.payload
    instance_id_str = data.get("instance_id")

    if not instance_id_str:
        return {"status": "ignored", "reason": "instance_id_missing"}

    try:
        instance_uuid = uuid.UUID(instance_id_str)
    except ValueError:
        return {"status": "ignored", "reason": "invalid_uuid"}

    stmt = select(WhatsAppInstance).where(WhatsAppInstance.id == instance_uuid)
    result = await session.execute(stmt)
    instance = result.scalar_one_or_none()

    if not instance:
        return {"status": "ignored", "reason": "instance_not_found"}

    if event_type == "whatsapp.instance.connected":
        instance.status = "connected"
        if data.get("phone"):
            instance.phone_number = data.get("phone")
        if data.get("jid"):
            instance.jid = data.get("jid")
        instance.qr_code = None
        await session.flush()
        _queue_conversa_event_safe(
            session,
            instance.workspace_id,
            "whatsapp.connection",
            {
                "instance_id": str(instance.id),
                "status": "connected",
                "phone_number": instance.phone_number,
                "jid": instance.jid,
            },
        )
        await push_instance_config_to_gateway(instance)
        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.instance.disconnected":
        instance.status = "disconnected"
        instance.qr_code = None
        await session.flush()
        _queue_conversa_event_safe(
            session,
            instance.workspace_id,
            "whatsapp.connection",
            {
                "instance_id": str(instance.id),
                "status": "disconnected",
                "phone_number": instance.phone_number,
                "jid": instance.jid,
            },
        )
        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.instance.qr_ready":
        instance.status = "qr_ready"
        instance.qr_code = data.get("qr_code")
        await session.flush()
        _queue_conversa_event_safe(
            session,
            instance.workspace_id,
            "whatsapp.qr",
            {"instance_id": str(instance.id), "qr_code": instance.qr_code},
        )
        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.message.received":
        from_phone_raw = str(data.get("from_phone", ""))
        _, clean_phone, _ = normalize_whatsapp_target(from_phone_raw)
        contact_name = data.get("contact_name")
        is_from_me = bool(data.get("is_from_me", False))
        ext_msg_id = str(data.get("message_id") or "").strip() or None
        quoted_id = str(data.get("quoted_message_id") or "").strip() or None
        quoted_txt = str(data.get("quoted_text") or "").strip() or None
        mentioned = [str(m).strip() for m in (data.get("mentioned_jids") or []) if str(m).strip()]

        raw_content = str(data.get("content", "")).strip()
        media_type = (data.get("media_type") or "").strip().lower() or "text"
        media_url = _normalize_gateway_media_url(instance.id, data.get("media_url"))
        media_filename = str(data.get("media_filename") or "").strip() or _extract_filename_from_url(media_url)
        album_id = str(data.get("album_id") or "").strip() or None
        caption = _resolve_inbound_media_caption(media_type, data, media_filename)

        # Ignora mensagens sem texto e sem mídia para evitar criar balões fantasmas vazios
        if media_type == "text" and not raw_content and not media_url:
            logger.info(f"Ignorando webhook de mensagem recebida de {clean_phone} sem texto nem mídia.")
            return {"status": "ignored", "reason": "empty_content"}

        conv = await get_or_create_conversation(
            session, instance.workspace_id, instance.id, clean_phone, contact_name
        )

        direction = "outbound" if is_from_me else "inbound"
        if media_type == "image":
            caption = await _resolve_and_propagate_realtime_album_caption(
                session,
                instance.workspace_id,
                conv,
                is_group=False,
                direction=direction,
                sender_key=clean_phone,
                media_type=media_type,
                current_caption=caption,
                current_album_id=album_id,
                current_ext_id=ext_msg_id,
            )

        if media_type == "text":
            content = raw_content
        elif media_type == "document":
            content = caption or media_filename or raw_content or ""
        else:
            content = caption or (raw_content if raw_content.lower() not in _MEDIA_CAPTION_PLACEHOLDERS else "") or ""

        raw_media_dict = _extract_valid_raw_media_info(data.get("raw_media_info"))
        msg = WhatsAppMessage(
            workspace_id=instance.workspace_id,
            instance_id=instance.id,
            conversation_id=conv.id,
            external_id=ext_msg_id,
            direction=direction,
            to_phone=clean_phone if is_from_me else (instance.phone_number or "system")[:80],
            from_phone=(instance.phone_number or "system")[:80] if is_from_me else clean_phone,
            sender_jid=str(data.get("sender_jid") or (instance.jid if is_from_me else f"{clean_phone}@s.whatsapp.net"))[:120],
            sender_name=str(data.get("sender_name") or contact_name or clean_phone)[:160],
            content=content,
            media_type=media_type,
            media_url=media_url,
            media_filename=media_filename,
            media_mimetype=data.get("media_mimetype"),
            media_size_bytes=data.get("media_size_bytes"),
            raw_media_info=raw_media_dict,
            caption=caption,
            quoted_message_id=quoted_id,
            quoted_text=quoted_txt,
            mentioned_jids=mentioned,
            status="sent" if is_from_me else "delivered",
        )
        msg.conversation = conv
        session.add(msg)
        conv.updated_at = datetime.now(UTC)

        # Objetivo 1: Sincroniza com Conversa (Inbox/Contatos) quando habilitado na instância
        resolved_storage_urls: list[str] = []
        if getattr(instance, "enable_conversa", True):
            await _bridge_direct_message_to_conversa(
                session=session,
                workspace_id=instance.workspace_id,
                phone=clean_phone,
                contact_name=contact_name,
                content=content,
                media_type=media_type,
                media_url=media_url,
                media_mimetype=data.get("media_mimetype"),
                media_filename=media_filename,
                is_from_me=is_from_me,
                external_id=ext_msg_id,
                msg_time=_parse_iso_timestamp(data.get("timestamp")),
                increment_unread=not is_from_me,
                instance_id=instance.id,
                resolved_url_out=resolved_storage_urls,
                caption=caption,
                album_id=album_id,
                quoted_message_id=quoted_id,
                quoted_participant=str(data.get("quoted_participant") or "").strip() or None,
                quoted_text=quoted_txt,
            )
        if resolved_storage_urls and msg.media_url != resolved_storage_urls[0]:
            msg.media_url = resolved_storage_urls[0]
            session.add(msg)
        elif media_type != "text" and media_url and not media_url.startswith("/api/v1/storage/files/"):
            # Objetivo 2 (Invariante): Sempre arquiva no Repositório Único de Arquivos (ARQ-XXXX)
            try:
                from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

                _, direct_dl_url, _ = await bridge_whatsapp_media_to_storage(
                    session=session,
                    workspace_id=instance.workspace_id,
                    instance_id=instance.id,
                    media_type=media_type,
                    raw_media_url=data.get("media_url") or media_url,
                    media_filename=media_filename,
                    media_mimetype=data.get("media_mimetype"),
                    context_group="direct",
                    context_id=str(conv.id),
                    context_label=contact_name or clean_phone,
                    target_route="/crm/wpp/whatsapp",
                    external_ref=ext_msg_id,
                    sender_name="WhatsApp" if is_from_me else (contact_name or clean_phone),
                    caption=caption,
                    occurred_at=_parse_iso_timestamp(data.get("timestamp")),
                    contact_phone=clean_phone,
                    album_id=album_id,
                )
                if direct_dl_url:
                    msg.media_url = direct_dl_url
                    session.add(msg)
            except Exception as exc:
                logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante no arquivamento direto: {exc}")

        if (msg.media_url or "").startswith("/api/v1/storage/files/"):
            msg.raw_media_info = None
            session.add(msg)

        await session.flush()

        extra_sf: dict[str, Any] = {
            "message_uuid": str(msg.id),
            "external_id": ext_msg_id,
            "conversation_code": conv.code,
            "media_download_url": msg.media_url,
        }
        await _enrich_extra_sf_with_media(session, msg.media_url, extra_sf)
        await _dispatch_agentic_channel_hook(session, instance, event_type, data, extra_sf)

        await fanout_instance_event(session, instance, event_type, data, extra_softforge=extra_sf)
        if msg.raw_media_info:
            await _enqueue_pending_media_rescue_jobs(session, [msg.id])

        if not is_from_me and clean_phone:
            inst_cfg = get_instance_settings(instance)
            if inst_cfg.read_receipt_mode == "auto_delay":
                if inst_cfg.auto_read_delay_seconds <= 0:
                    msg.status = "read"
                    session.add(msg)
                    try:
                        from src.slices.conversa.models import (
                            ConversaContact,
                            ConversaThread,
                            ConversaThreadMessage,
                        )

                        c_ids = list(
                            (
                                await session.execute(
                                    select(ConversaContact.id).where(
                                        ConversaContact.workspace_id == instance.workspace_id,
                                        or_(
                                            ConversaContact.wa_identity == clean_phone,
                                            ConversaContact.phone == clean_phone,
                                        ),
                                    )
                                )
                            )
                            .scalars()
                            .all()
                        )
                        if c_ids:
                            t_ids = list(
                                (
                                    await session.execute(
                                        select(ConversaThread.id).where(
                                            ConversaThread.workspace_id == instance.workspace_id,
                                            ConversaThread.contact_id.in_(c_ids),
                                            ConversaThread.status == "open",
                                        )
                                    )
                                )
                                .scalars()
                                .all()
                            )
                            if t_ids:
                                await session.execute(
                                    update(ConversaThread)
                                    .where(ConversaThread.id.in_(t_ids))
                                    .values(unread_count=0)
                                    .execution_options(synchronize_session=False)
                                )
                                await session.execute(
                                    update(ConversaThreadMessage)
                                    .where(
                                        ConversaThreadMessage.thread_id.in_(t_ids),
                                        ConversaThreadMessage.direction == "inbound",
                                    )
                                    .values(status="read")
                                    .execution_options(synchronize_session=False)
                                )
                    except ImportError:
                        pass
                    await sync_contact_read_to_whatsapp_gateway(
                        session,
                        instance.workspace_id,
                        [clean_phone],
                        preferred_instance_id=instance.id,
                    )
                else:
                    await session.flush()
                    task = asyncio.create_task(
                        _delayed_auto_mark_read(
                            instance.workspace_id,
                            instance.id,
                            clean_phone,
                            inst_cfg.auto_read_delay_seconds,
                        )
                    )
                    _BACKGROUND_AUTO_READ_TASKS.add(task)
                    task.add_done_callback(_BACKGROUND_AUTO_READ_TASKS.discard)

        return {
            "status": "processed",
            "event": event_type,
            "message_id": str(msg.id),
            "conversation_code": conv.code,
        }

    elif event_type == "whatsapp.group_message.received":
        if get_instance_settings(instance).ignore_groups:
            return {"status": "ignored", "reason": "ignore_groups"}
        group_jid = str(data.get("group_jid") or "").strip()
        group_name = str(data.get("group_name") or group_jid).strip()
        participant_count = int(data.get("participant_count") or 0)
        media_url = _normalize_gateway_media_url(instance.id, data.get("media_url"))
        is_from_me = bool(data.get("is_from_me", False))
        ext_msg_id = str(data.get("message_id") or "").strip() or None
        raw_grp_media_dict = _extract_valid_raw_media_info(data.get("raw_media_info"))
        grp_media_type = str(data.get("media_type") or "text").strip().lower() or "text"
        grp_content_raw = str(data.get("content") or "").strip()
        grp_media_filename = str(data.get("media_filename") or "").strip() or _extract_filename_from_url(media_url)
        grp_album_id = str(data.get("album_id") or "").strip() or None
        grp_caption = _resolve_inbound_media_caption(grp_media_type, data, grp_media_filename)
        grp_sender_key = str(data.get("sender_phone") or data.get("sender_jid") or "group")[:80]

        g_conv: WhatsAppConversation | None = None
        if group_jid:
            g_conv = await get_or_create_conversation(
                session, instance.workspace_id, instance.id, group_jid, group_name
            )
            if grp_media_type == "image":
                grp_caption = await _resolve_and_propagate_realtime_album_caption(
                    session,
                    instance.workspace_id,
                    g_conv,
                    is_group=True,
                    direction="outbound" if is_from_me else "inbound",
                    sender_key=grp_sender_key,
                    media_type=grp_media_type,
                    current_caption=grp_caption,
                    current_album_id=grp_album_id,
                    current_ext_id=ext_msg_id,
                )

        if grp_media_type == "text":
            eff_grp_content = grp_content_raw
        elif grp_media_type == "document":
            eff_grp_content = grp_caption or grp_media_filename or grp_content_raw or ""
        else:
            eff_grp_content = (
                grp_caption
                or (grp_content_raw if grp_content_raw.lower() not in _MEDIA_CAPTION_PLACEHOLDERS else "")
                or ""
            )

        msg_item = {
            "message_id": ext_msg_id,
            "content": eff_grp_content,
            "caption": grp_caption,
            "album_id": grp_album_id,
            "media_type": grp_media_type,
            "media_url": media_url,
            "media_data": data.get("media_data"),
            "media_filename": grp_media_filename,
            "media_mimetype": data.get("media_mimetype"),
            "quoted_message_id": str(data.get("quoted_message_id") or "").strip() or None,
            "quoted_participant": str(data.get("quoted_participant") or "").strip() or None,
            "quoted_text": str(data.get("quoted_text") or "").strip() or None,
            "is_from_me": is_from_me,
            "sender_jid": data.get("sender_jid"),
            "sender_phone": data.get("sender_phone"),
            "sender_name": data.get("sender_name"),
            "timestamp": data.get("timestamp"),
        }
        if getattr(instance, "enable_conversa", True):
            await _bridge_group_to_conversa(
                session=session,
                workspace_id=instance.workspace_id,
                instance_name=instance.name,
                group_jid=group_jid,
                subject=group_name,
                participant_count=participant_count,
                messages=[msg_item],
                increment_unread=not is_from_me,
                instance_id=instance.id,
                reopen_on_activity=True,
            )

        resolved_grp_url = str(msg_item.get("resolved_media_url") or "").strip() or media_url
        if (
            grp_media_type != "text"
            and (resolved_grp_url or data.get("media_data"))
            and not (resolved_grp_url or "").startswith("/api/v1/storage/files/")
        ):
            try:
                from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

                _, direct_grp_dl, _ = await bridge_whatsapp_media_to_storage(
                    session=session,
                    workspace_id=instance.workspace_id,
                    instance_id=instance.id,
                    media_type=grp_media_type,
                    raw_media_url=data.get("media_url") or resolved_grp_url,
                    media_data_b64=data.get("media_data"),
                    media_filename=grp_media_filename,
                    media_mimetype=data.get("media_mimetype"),
                    context_group="groups",
                    context_id=group_jid or str(instance.id),
                    context_label=group_name,
                    target_route="/crm/wpp/whatsapp",
                    external_ref=ext_msg_id,
                    sender_name=str(data.get("sender_name") or "Participante"),
                    caption=grp_caption,
                    occurred_at=_parse_iso_timestamp(data.get("timestamp")),
                    contact_phone=str(data.get("sender_phone") or "").strip() or None,
                    album_id=grp_album_id,
                )
                if direct_grp_dl:
                    resolved_grp_url = direct_grp_dl
            except Exception as exc:
                logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante no arquivamento de grupo: {exc}")

        pending_grp_msg_id: uuid.UUID | None = None
        if group_jid and g_conv is not None:
            is_grp_archived = bool(resolved_grp_url and resolved_grp_url.startswith("/api/v1/storage/files/"))
            g_msg = WhatsAppMessage(
                workspace_id=instance.workspace_id,
                instance_id=instance.id,
                conversation_id=g_conv.id,
                external_id=ext_msg_id,
                direction="outbound" if is_from_me else "inbound",
                to_phone=group_jid[:80],
                from_phone=grp_sender_key,
                sender_jid=str(data.get("sender_jid") or grp_sender_key)[:120],
                sender_name=str(data.get("sender_name") or "Participante")[:160],
                content=eff_grp_content,
                caption=grp_caption,
                media_type=grp_media_type,
                media_url=resolved_grp_url,
                media_filename=grp_media_filename,
                media_mimetype=data.get("media_mimetype"),
                media_size_bytes=data.get("media_size_bytes"),
                raw_media_info=None if is_grp_archived else raw_grp_media_dict,
                quoted_message_id=str(data.get("quoted_message_id") or "").strip() or None,
                quoted_text=str(data.get("quoted_text") or "").strip() or None,
                mentioned_jids=[str(m).strip() for m in (data.get("mentioned_jids") or []) if str(m).strip()],
                status="sent" if is_from_me else "delivered",
            )
            session.add(g_msg)
            g_conv.updated_at = datetime.now(UTC)
            await session.flush()
            if g_msg.raw_media_info:
                pending_grp_msg_id = g_msg.id
        else:
            await session.flush()

        if (
            settings.is_production
            and group_jid
            and group_jid.lower().endswith("@g.us")
            and grp_media_type == "image"
            and resolved_grp_url
            and resolved_grp_url.startswith("/api/v1/storage/files/")
        ):
            try:
                from src.slices.rdo.whatsapp_ingest import ingest_whatsapp_media_for_rdo
                from src.slices.storage.models import StoredFile
                from src.slices.whatsapp.media_storage_bridge import (
                    extract_stored_file_id_from_url,
                )

                rdo_sf_id = extract_stored_file_id_from_url(resolved_grp_url)
                if rdo_sf_id is not None:
                    rdo_sf = (
                        await session.execute(
                            select(StoredFile).where(
                                StoredFile.id == rdo_sf_id,
                                StoredFile.workspace_id == instance.workspace_id,
                            )
                        )
                    ).scalar_one_or_none()
                    if rdo_sf is not None:
                        await ingest_whatsapp_media_for_rdo(
                            session=session,
                            workspace_id=instance.workspace_id,
                            group_jid=group_jid,
                            wa_message_id=ext_msg_id,
                            sender_name=str(data.get("sender_name") or "").strip() or None,
                            caption=grp_caption,
                            stored_file=rdo_sf,
                            occurred_at=_parse_iso_timestamp(data.get("timestamp")),
                        )
            except Exception as exc:
                logger.warning(
                    f"[WhatsApp->RDO] Falha não-bloqueante na ingestão de mídia de grupo: {exc}"
                )

        grp_extra_sf: dict[str, Any] = {
            "group_jid": group_jid,
            "external_id": ext_msg_id,
            "media_download_url": resolved_grp_url,
        }
        await _enrich_extra_sf_with_media(session, resolved_grp_url, grp_extra_sf)
        await _dispatch_agentic_channel_hook(session, instance, event_type, data, grp_extra_sf)

        await fanout_instance_event(
            session,
            instance,
            event_type,
            data,
            extra_softforge=grp_extra_sf,
        )
        if pending_grp_msg_id is not None:
            await _enqueue_pending_media_rescue_jobs(session, [pending_grp_msg_id])
        return {"status": "processed", "event": event_type, "group_jid": group_jid}

    elif event_type == "whatsapp.message.receipt":
        raw_ids = [str(mid).strip() for mid in (data.get("message_ids") or []) if str(mid).strip()]
        next_status = str(data.get("status") or "delivered").strip().lower()
        receipt_type = str(data.get("receipt_type") or "").strip().lower()
        receipt_ts = _parse_iso_timestamp(data.get("timestamp")) or datetime.now(UTC)
        inst_cfg = get_instance_settings(instance)
        is_read_self = receipt_type in ("read-self", "played-self")
        effective_status = "sent" if receipt_type == "sender" else next_status
        chat_jid_raw = str(data.get("chat_jid") or "").strip()
        is_group_receipt = bool(data.get("is_group")) or chat_jid_raw.lower().endswith("@g.us")
        sender_jid_raw = str(data.get("sender_jid") or "").strip() or None
        sender_phone_raw = str(data.get("sender_phone") or "").strip() or None
        sender_name_raw = str(data.get("sender_name") or "").strip() or None

        if raw_ids:
            m_stmt = select(WhatsAppMessage).where(
                WhatsAppMessage.workspace_id == instance.workspace_id,
                WhatsAppMessage.instance_id == instance.id,
                WhatsAppMessage.external_id.in_(raw_ids),
            )
            for m_row in (await session.execute(m_stmt)).scalars().all():
                if is_read_self and m_row.direction == "outbound":
                    continue
                promoted = _promote_message_status(m_row.status, effective_status)
                if promoted != m_row.status:
                    m_row.status = promoted
                    session.add(m_row)
            try:
                from src.slices.conversa.models import (
                    ConversaContact,
                    ConversaThread,
                    ConversaThreadMessage,
                    ConversaWhatsAppGroup,
                    ConversaWhatsAppGroupMessage,
                )

                touched_inbound_threads: set[uuid.UUID] = set()
                matched_direct_ids: set[str] = set()
                ct_stmt = select(ConversaThreadMessage).where(
                    ConversaThreadMessage.workspace_id == instance.workspace_id,
                    ConversaThreadMessage.external_id.in_(raw_ids),
                )
                for ct_row in (await session.execute(ct_stmt)).scalars().all():
                    if ct_row.external_id:
                        matched_direct_ids.add(ct_row.external_id)
                    if apply_direct_message_receipt(
                        ct_row,
                        next_status=next_status,
                        receipt_type=receipt_type,
                        receipt_ts=receipt_ts,
                    ):
                        session.add(ct_row)
                    if ct_row.direction == "inbound" and effective_status in ("read", "played"):
                        touched_inbound_threads.add(ct_row.thread_id)

                matched_group_ids: set[str] = set()
                touched_group_ids: set[uuid.UUID] = set()
                gm_rows = list(
                    (
                        await session.execute(
                            select(ConversaWhatsAppGroupMessage).where(
                                ConversaWhatsAppGroupMessage.workspace_id == instance.workspace_id,
                                ConversaWhatsAppGroupMessage.external_id.in_(raw_ids),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for gm_row in gm_rows:
                    if gm_row.external_id:
                        matched_group_ids.add(gm_row.external_id)
                    touched_group_ids.add(gm_row.group_id)

                outbound_gm_rows = (
                    [gm for gm in gm_rows if gm.direction == "outbound"]
                    if not is_read_self
                    else []
                )
                if outbound_gm_rows:
                    grp_objs = list(
                        (
                            await session.execute(
                                select(ConversaWhatsAppGroup).where(
                                    ConversaWhatsAppGroup.id.in_(
                                        {gm.group_id for gm in outbound_gm_rows}
                                    )
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    grp_by_id = {g.id: g for g in grp_objs}
                    resolved_sender_name = sender_name_raw
                    if not resolved_sender_name and (sender_jid_raw or sender_phone_raw):
                        p_key, p_phone = _normalize_receipt_participant_key(
                            sender_jid_raw, sender_phone_raw
                        )
                        c_conds = []
                        if p_key:
                            c_conds.append(ConversaContact.wa_identity == p_key)
                            c_tok = p_key.split("@", 1)[0]
                            if c_tok:
                                c_conds.append(ConversaContact.wa_user_id == c_tok)
                        if p_phone:
                            c_conds.append(ConversaContact.phone == p_phone)
                        if c_conds:
                            matched_contact = (
                                await session.execute(
                                    select(ConversaContact)
                                    .where(
                                        ConversaContact.workspace_id == instance.workspace_id,
                                        or_(*c_conds),
                                    )
                                    .limit(1)
                                )
                            ).scalars().first()
                            if matched_contact and matched_contact.name:
                                resolved_sender_name = matched_contact.name[:160]

                    for gm_row in outbound_gm_rows:
                        grp_obj = grp_by_id.get(gm_row.group_id)
                        p_count = (grp_obj.participant_count if grp_obj else 1) or 1
                        if apply_group_message_receipt(
                            gm_row,
                            group_participant_count=p_count,
                            next_status=next_status,
                            receipt_type=receipt_type,
                            receipt_ts=receipt_ts,
                            sender_jid=sender_jid_raw,
                            sender_phone=sender_phone_raw,
                            sender_name=resolved_sender_name,
                        ):
                            session.add(gm_row)

                await session.flush()

                if not is_read_self and effective_status in ("delivered", "read", "played"):
                    for mid in raw_ids:
                        if mid not in matched_direct_ids and mid not in matched_group_ids:
                            record_pending_receipt(
                                instance.workspace_id,
                                mid,
                                status=effective_status,
                                receipt_type=receipt_type,
                                timestamp=receipt_ts,
                                is_group=is_group_receipt,
                                sender_jid=sender_jid_raw,
                                sender_phone=sender_phone_raw,
                                sender_name=sender_name_raw,
                            )

                if inst_cfg.sync_phone_read and (is_read_self or effective_status in ("read", "played")):
                    if is_read_self and (is_group_receipt or chat_jid_raw.lower().endswith("@g.us")):
                        grp_target = chat_jid_raw or str(data.get("phone") or "").strip()
                        if grp_target and "@" not in grp_target:
                            grp_target = f"{grp_target}@g.us"
                        if grp_target:
                            g_rows = list(
                                (
                                    await session.execute(
                                        select(ConversaWhatsAppGroup.id).where(
                                            ConversaWhatsAppGroup.workspace_id == instance.workspace_id,
                                            ConversaWhatsAppGroup.group_jid == grp_target,
                                        )
                                    )
                                )
                                .scalars()
                                .all()
                            )
                            touched_group_ids.update(g_rows)
                    if is_read_self and touched_group_ids:
                        await session.execute(
                            update(ConversaWhatsAppGroup)
                            .where(ConversaWhatsAppGroup.id.in_(touched_group_ids))
                            .values(unread_count=0)
                            .execution_options(synchronize_session=False)
                        )

                    if touched_inbound_threads:
                        for tid in touched_inbound_threads:
                            if is_read_self:
                                await session.execute(
                                    update(ConversaThreadMessage)
                                    .where(
                                        ConversaThreadMessage.thread_id == tid,
                                        ConversaThreadMessage.direction == "inbound",
                                        ConversaThreadMessage.status.notin_(("read", "played", "failed")),
                                    )
                                    .values(
                                        status="read",
                                        read_at=func.coalesce(ConversaThreadMessage.read_at, receipt_ts),
                                    )
                                    .execution_options(synchronize_session=False)
                                )
                            rem_unread = int(
                                (
                                    await session.execute(
                                        select(func.count(ConversaThreadMessage.id)).where(
                                            ConversaThreadMessage.thread_id == tid,
                                            ConversaThreadMessage.direction == "inbound",
                                            ConversaThreadMessage.status.notin_(("read", "played", "failed")),
                                        )
                                    )
                                ).scalar_one()
                            )
                            await session.execute(
                                update(ConversaThread)
                                .where(ConversaThread.id == tid)
                                .values(unread_count=rem_unread)
                                .execution_options(synchronize_session=False)
                            )
                    elif is_read_self:
                        peer_raw = str(data.get("phone") or data.get("chat_jid") or "").strip()
                        _, peer_clean, _ = normalize_whatsapp_target(peer_raw)
                        if peer_clean and not peer_clean.lower().endswith("@g.us"):
                            c_ids = list(
                                (
                                    await session.execute(
                                        select(ConversaContact.id).where(
                                            ConversaContact.workspace_id == instance.workspace_id,
                                            or_(
                                                ConversaContact.wa_identity == peer_clean,
                                                ConversaContact.phone == peer_clean,
                                            ),
                                        )
                                    )
                                )
                                .scalars()
                                .all()
                            )
                            if c_ids:
                                open_tids = list(
                                    (
                                        await session.execute(
                                            select(ConversaThread.id).where(
                                                ConversaThread.workspace_id == instance.workspace_id,
                                                ConversaThread.contact_id.in_(c_ids),
                                            )
                                        )
                                    )
                                    .scalars()
                                    .all()
                                )
                                if open_tids:
                                    await session.execute(
                                        update(ConversaThread)
                                        .where(ConversaThread.id.in_(open_tids))
                                        .values(unread_count=0)
                                        .execution_options(synchronize_session=False)
                                    )
                                    await session.execute(
                                        update(ConversaThreadMessage)
                                        .where(
                                            ConversaThreadMessage.thread_id.in_(open_tids),
                                            ConversaThreadMessage.direction == "inbound",
                                        )
                                        .values(
                                            status="read",
                                            read_at=func.coalesce(ConversaThreadMessage.read_at, receipt_ts),
                                        )
                                        .execution_options(synchronize_session=False)
                                    )
            except ImportError:
                pass
            await session.flush()
        elif is_read_self and inst_cfg.sync_phone_read and (is_group_receipt or chat_jid_raw.lower().endswith("@g.us")):
            try:
                from src.slices.conversa.models import ConversaWhatsAppGroup

                grp_target = chat_jid_raw or str(data.get("phone") or "").strip()
                if grp_target and "@" not in grp_target:
                    grp_target = f"{grp_target}@g.us"
                if grp_target:
                    await session.execute(
                        update(ConversaWhatsAppGroup)
                        .where(
                            ConversaWhatsAppGroup.workspace_id == instance.workspace_id,
                            ConversaWhatsAppGroup.group_jid == grp_target,
                        )
                        .values(unread_count=0)
                        .execution_options(synchronize_session=False)
                    )
                    await session.flush()
            except ImportError:
                pass

        if raw_ids:
            _queue_conversa_event_safe(
                session,
                instance.workspace_id,
                "group.message.status" if is_group_receipt else "message.status",
                {
                    "instance_id": str(instance.id),
                    "message_ids": raw_ids,
                    "status": effective_status,
                    "chat_jid": chat_jid_raw or None,
                },
            )
        if is_read_self:
            _queue_conversa_event_safe(
                session,
                instance.workspace_id,
                "group.updated" if is_group_receipt else "conversation.updated",
                {"instance_id": str(instance.id), "chat_jid": chat_jid_raw or None},
            )

        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type, "updated_ids": len(raw_ids)}

    elif event_type == "whatsapp.call.received":
        from_raw = str(data.get("from_phone") or data.get("from_jid") or "").strip()
        _, from_clean, _ = normalize_whatsapp_target(from_raw)
        rejected = bool(data.get("rejected"))
        media_kind = "vídeo" if str(data.get("media") or "").lower() == "video" else "voz"
        auto_reply = str(data.get("auto_reply_message") or "").strip()
        is_grp = bool(data.get("is_group"))
        call_ts = _parse_iso_timestamp(data.get("timestamp"))
        call_ext_id = str(data.get("call_id") or "").strip() or None

        if getattr(instance, "enable_conversa", True) and from_clean and not is_grp:
            summary_txt = (
                f"📞 Chamada de {media_kind} recusada automaticamente"
                if rejected
                else f"📞 Tentativa de chamada de {media_kind} recebida"
            )
            await _bridge_direct_message_to_conversa(
                session=session,
                workspace_id=instance.workspace_id,
                phone=from_clean,
                contact_name=None,
                content=summary_txt,
                media_type="text",
                media_url=None,
                is_from_me=False,
                external_id=f"call:{call_ext_id}" if call_ext_id else None,
                msg_time=call_ts,
                increment_unread=not rejected,
                instance_id=instance.id,
            )
            await session.flush()
            if rejected and auto_reply:
                await _bridge_direct_message_to_conversa(
                    session=session,
                    workspace_id=instance.workspace_id,
                    phone=from_clean,
                    contact_name=None,
                    content=auto_reply,
                    media_type="text",
                    media_url=None,
                    is_from_me=True,
                    external_id=f"call_reply:{call_ext_id}" if call_ext_id else None,
                    msg_time=call_ts,
                    increment_unread=False,
                    instance_id=instance.id,
                )
                await session.flush()

        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type in (
        "whatsapp.call.offer",
        "whatsapp.call.accepted",
        "whatsapp.call.state",
        "whatsapp.call.terminated",
    ):
        if getattr(instance, "enable_conversa", True):
            try:
                from src.slices.conversa.calls_service import handle_gateway_call_webhook
            except ImportError:
                handle_gateway_call_webhook = None  # type: ignore[assignment]
            if handle_gateway_call_webhook is not None:
                await handle_gateway_call_webhook(session, instance, event_type, data)
                await session.flush()

        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.chat.presence":
        _queue_conversa_event_safe(
            session,
            instance.workspace_id,
            "whatsapp.presence",
            {
                "instance_id": str(instance.id),
                "chat_jid": data.get("chat_jid") or data.get("phone"),
                "state": data.get("state") or data.get("presence"),
                "media": data.get("media"),
            },
        )
        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.picture.updated":
        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.group.updated":
        if get_instance_settings(instance).ignore_groups:
            return {"status": "ignored", "reason": "ignore_groups"}
        group_jid = str(data.get("group_jid") or data.get("jid") or "").strip()
        if group_jid and bool(getattr(instance, "enable_conversa", True)):
            raw_announce = data.get("is_announce")
            raw_me_admin = data.get("me_is_admin")
            raw_is_part = data.get("is_participant")
            await _bridge_group_to_conversa(
                session=session,
                workspace_id=instance.workspace_id,
                instance_name=instance.name,
                group_jid=group_jid,
                subject=str(data.get("subject") or "").strip() or None,
                description=data.get("description"),
                participant_count=int(data.get("participant_count") or 0),
                messages=[],
                increment_unread=False,
                instance_id=instance.id,
                emit_sse=True,
                is_announce=bool(raw_announce) if raw_announce is not None else None,
                me_is_admin=bool(raw_me_admin) if raw_me_admin is not None else None,
                is_participant=bool(raw_is_part) if raw_is_part is not None else None,
            )
            await session.flush()
        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type, "group_jid": group_jid}

    elif event_type == "whatsapp.message.reaction":
        target_id = str(data.get("target_message_id") or "").strip()
        emoji = str(data.get("emoji") or "").strip()
        is_from_me = bool(data.get("is_from_me"))
        is_group = bool(data.get("is_group"))
        sender_jid = str(data.get("sender_jid") or "").strip()
        sender_phone = str(data.get("sender_phone") or "").strip()
        sender_key = "me" if is_from_me else (sender_phone or sender_jid or "peer")
        reaction_ts = str(data.get("timestamp") or datetime.now(UTC).isoformat())
        reaction_entry = (
            {
                "emoji": emoji,
                "sender_jid": sender_jid,
                "sender_phone": sender_phone,
                "is_from_me": is_from_me,
                "updated_at": reaction_ts,
            }
            if emoji
            else None
        )
        if target_id:
            r_stmt = select(WhatsAppMessage).where(
                WhatsAppMessage.workspace_id == instance.workspace_id,
                WhatsAppMessage.instance_id == instance.id,
                WhatsAppMessage.external_id == target_id,
            )
            for m_row in (await session.execute(r_stmt)).scalars().all():
                reactions_copy = dict(m_row.reactions_json or {})
                if emoji:
                    reactions_copy[sender_key] = emoji
                else:
                    reactions_copy.pop(sender_key, None)
                m_row.reactions_json = reactions_copy
                session.add(m_row)

            try:
                from src.slices.conversa.models import (
                    ConversaThreadMessage,
                    ConversaWhatsAppGroupMessage,
                )

                target_models: tuple[Any, ...] = (
                    (ConversaWhatsAppGroupMessage,)
                    if is_group
                    else (ConversaThreadMessage, ConversaWhatsAppGroupMessage)
                )
                for conv_model in target_models:
                    c_stmt = select(conv_model).where(
                        conv_model.workspace_id == instance.workspace_id,
                        conv_model.external_id == target_id,
                    )
                    for c_row in (await session.execute(c_stmt)).scalars().all():
                        c_copy = dict(c_row.reactions_json or {})
                        if reaction_entry is not None:
                            c_copy[sender_key] = reaction_entry
                        else:
                            c_copy.pop(sender_key, None)
                        c_row.reactions_json = c_copy
                        session.add(c_row)
            except ImportError:
                pass
            await session.flush()

        if target_id:
            _queue_conversa_event_safe(
                session,
                instance.workspace_id,
                "group.updated" if is_group else "conversation.updated",
                {"instance_id": str(instance.id), "target_message_id": target_id, "reaction": emoji},
            )

        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.message.edited":
        edited_id = str(data.get("edited_message_id") or "").strip()
        new_content = str(data.get("new_content") or "").strip()
        if edited_id and new_content:
            e_stmt = select(WhatsAppMessage).where(
                WhatsAppMessage.workspace_id == instance.workspace_id,
                WhatsAppMessage.instance_id == instance.id,
                WhatsAppMessage.external_id == edited_id,
            )
            for m_row in (await session.execute(e_stmt)).scalars().all():
                m_row.content = new_content
                m_row.is_edited = True
                session.add(m_row)
            try:
                from src.slices.conversa.models import ConversaThreadMessage

                ct_stmt = select(ConversaThreadMessage).where(
                    ConversaThreadMessage.workspace_id == instance.workspace_id,
                    ConversaThreadMessage.external_id == edited_id,
                )
                for ct_row in (await session.execute(ct_stmt)).scalars().all():
                    ct_row.body = new_content
                    session.add(ct_row)
            except ImportError:
                pass
            await session.flush()
            _queue_conversa_event_safe(
                session,
                instance.workspace_id,
                "conversation.updated",
                {"instance_id": str(instance.id), "edited_message_id": edited_id},
            )

        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.message.revoked":
        revoked_id = str(data.get("revoked_message_id") or "").strip()
        if revoked_id:
            rv_stmt = select(WhatsAppMessage).where(
                WhatsAppMessage.workspace_id == instance.workspace_id,
                WhatsAppMessage.instance_id == instance.id,
                WhatsAppMessage.external_id == revoked_id,
            )
            for m_row in (await session.execute(rv_stmt)).scalars().all():
                m_row.is_revoked = True
                m_row.status = "revoked"
                session.add(m_row)
            await session.flush()
            _queue_conversa_event_safe(
                session,
                instance.workspace_id,
                "conversation.updated",
                {"instance_id": str(instance.id), "revoked_message_id": revoked_id},
            )

        await fanout_instance_event(session, instance, event_type, data)
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.history.sync":
        contacts_list = data.get("contacts") or []
        conversations_list = data.get("conversations") or []
        groups_list = data.get("groups") or []
        conversa_enabled_hist = bool(getattr(instance, "enable_conversa", True))

        synced_contacts = 0
        synced_convs = 0
        synced_groups = 0
        synced_messages = 0
        pending_rescue_ids: list[uuid.UUID] = []

        for c_item in contacts_list:
            c_phone = str(c_item.get("phone") or "").strip()
            c_name = str(c_item.get("contact_name") or "").strip()
            if c_phone:
                if conversa_enabled_hist:
                    await _bridge_contact_to_conversa(
                        session, instance.workspace_id, c_phone, c_name
                    )
                synced_contacts += 1

        for conv_item in conversations_list:
            c_phone = str(conv_item.get("phone") or "").strip()
            conv_contact_name: str | None = str(conv_item.get("contact_name") or "").strip() or None
            if not c_phone:
                continue

            if conversa_enabled_hist:
                await _bridge_contact_to_conversa(
                    session, instance.workspace_id, c_phone, conv_contact_name
                )
            wa_conv = await get_or_create_conversation(
                session, instance.workspace_id, instance.id, c_phone, conv_contact_name
            )
            _, clean_c_phone, _ = normalize_whatsapp_target(c_phone)

            existing_ext_rows = (
                await session.execute(
                    select(WhatsAppMessage).where(
                        WhatsAppMessage.conversation_id == wa_conv.id,
                        WhatsAppMessage.external_id.is_not(None),
                    )
                )
            ).scalars().all()
            existing_wa_by_ext: dict[str, WhatsAppMessage] = {
                str(r.external_id): r for r in existing_ext_rows if r.external_id
            }
            seen_batch_ext: set[str] = set()

            conversa_installed = False
            if conversa_enabled_hist:
                try:
                    import src.slices.conversa.models  # noqa: F401

                    conversa_installed = True
                except ImportError:
                    conversa_installed = False

            hist_msgs: list[dict[str, Any]] = list(conv_item.get("messages") or [])
            _propagate_album_captions_in_batch(hist_msgs, is_group=False)
            for m_item in hist_msgs:
                ext_id = str(m_item.get("message_id") or "").strip() or None
                if ext_id and ext_id in seen_batch_ext:
                    continue

                msg_ts = _parse_iso_timestamp(m_item.get("timestamp"))
                is_from_me = bool(m_item.get("is_from_me", False))
                m_type = str(m_item.get("media_type") or "text").strip().lower() or "text"
                m_content = str(m_item.get("content") or "")
                raw_m_url = _normalize_gateway_media_url(instance.id, m_item.get("media_url"))
                m_filename = m_item.get("media_filename")
                m_mime = m_item.get("media_mimetype")
                m_album_id = str(m_item.get("album_id") or "").strip() or None
                m_caption = _resolve_inbound_media_caption(m_type, m_item, m_filename)
                raw_hist_media = _extract_valid_raw_media_info(m_item.get("raw_media_info"))

                hist_resolved_urls: list[str] = []
                if conversa_installed:
                    await _bridge_direct_message_to_conversa(
                        session=session,
                        workspace_id=instance.workspace_id,
                        phone=c_phone,
                        contact_name=conv_contact_name,
                        content=m_caption or m_content,
                        media_type=m_type,
                        media_url=raw_m_url,
                        media_mimetype=m_mime,
                        media_filename=m_filename,
                        is_from_me=is_from_me,
                        external_id=ext_id,
                        msg_time=msg_ts,
                        increment_unread=False,
                        instance_id=instance.id,
                        resolved_url_out=hist_resolved_urls,
                        is_historical=True,
                        caption=m_caption,
                        album_id=m_album_id,
                        quoted_message_id=str(m_item.get("quoted_message_id") or "").strip() or None,
                        quoted_participant=str(m_item.get("quoted_participant") or "").strip() or None,
                        quoted_text=str(m_item.get("quoted_text") or "").strip() or None,
                        emit_sse=False,
                    )

                final_m_url = hist_resolved_urls[0] if hist_resolved_urls else raw_m_url
                if (
                    m_type != "text"
                    and final_m_url
                    and not final_m_url.startswith("/api/v1/storage/files/")
                ):
                    try:
                        from src.slices.whatsapp.media_storage_bridge import (
                            bridge_whatsapp_media_to_storage,
                        )

                        _, fb_dl_url, _ = await bridge_whatsapp_media_to_storage(
                            session=session,
                            workspace_id=instance.workspace_id,
                            instance_id=instance.id,
                            media_type=m_type,
                            raw_media_url=m_item.get("media_url") or final_m_url,
                            media_filename=m_filename,
                            media_mimetype=m_mime,
                            context_group="direct",
                            context_id=str(wa_conv.id),
                            context_label=conv_contact_name or clean_c_phone,
                            target_route="/crm/wpp/whatsapp",
                            external_ref=ext_id,
                            sender_name="WhatsApp" if is_from_me else (conv_contact_name or clean_c_phone),
                            caption=m_caption,
                            occurred_at=msg_ts,
                            contact_phone=clean_c_phone,
                            album_id=m_album_id,
                        )
                        if fb_dl_url:
                            final_m_url = fb_dl_url
                    except Exception as exc:
                        logger.warning(
                            f"[WhatsApp->Storage] Falha não-bloqueante no HistorySync 1:1: {exc}"
                        )

                is_archived_1to1 = bool(final_m_url and final_m_url.startswith("/api/v1/storage/files/"))

                if ext_id and ext_id in existing_wa_by_ext:
                    prev_wa = existing_wa_by_ext[ext_id]
                    mutated_prev = False
                    if final_m_url and prev_wa.media_url != final_m_url:
                        prev_wa.media_url = final_m_url
                        mutated_prev = True
                    if is_archived_1to1 and prev_wa.raw_media_info is not None:
                        prev_wa.raw_media_info = None
                        mutated_prev = True
                    elif not is_archived_1to1 and raw_hist_media and not prev_wa.raw_media_info:
                        prev_wa.raw_media_info = raw_hist_media
                        pending_rescue_ids.append(prev_wa.id)
                        mutated_prev = True
                    if mutated_prev:
                        session.add(prev_wa)
                    seen_batch_ext.add(ext_id)
                    continue
                if ext_id:
                    seen_batch_ext.add(ext_id)

                wa_msg = WhatsAppMessage(
                    workspace_id=instance.workspace_id,
                    instance_id=instance.id,
                    conversation_id=wa_conv.id,
                    external_id=ext_id,
                    direction="outbound" if is_from_me else "inbound",
                    to_phone=(
                        clean_c_phone
                        if is_from_me
                        else (instance.phone_number or "system")[:80]
                    ),
                    from_phone=(
                        (instance.phone_number or "system")[:80]
                        if is_from_me
                        else clean_c_phone
                    ),
                    content=m_caption or m_content,
                    media_type=m_type,
                    media_url=final_m_url,
                    media_filename=m_filename,
                    media_mimetype=m_mime,
                    media_size_bytes=m_item.get("media_size_bytes"),
                    raw_media_info=None if is_archived_1to1 else raw_hist_media,
                    caption=m_caption,
                    quoted_message_id=str(m_item.get("quoted_message_id") or "").strip() or None,
                    quoted_text=str(m_item.get("quoted_text") or "").strip() or None,
                    mentioned_jids=[
                        str(mj).strip()
                        for mj in (m_item.get("mentioned_jids") or [])
                        if str(mj).strip()
                    ],
                    status="delivered",
                    created_at=msg_ts,
                    updated_at=msg_ts,
                )
                session.add(wa_msg)
                await session.flush()
                if wa_msg.raw_media_info:
                    pending_rescue_ids.append(wa_msg.id)
                prev_conv_upd = wa_conv.updated_at
                if prev_conv_upd and prev_conv_upd.tzinfo is None:
                    prev_conv_upd = prev_conv_upd.replace(tzinfo=UTC)
                if prev_conv_upd is None or msg_ts >= prev_conv_upd:
                    wa_conv.updated_at = msg_ts
                synced_messages += 1

            synced_convs += 1

        for grp_item in groups_list:
            g_jid = str(grp_item.get("group_jid") or "").strip()
            if not g_jid:
                continue
            g_subject = str(grp_item.get("subject") or g_jid)
            g_msgs_list: list[dict[str, Any]] = list(grp_item.get("messages") or [])
            _propagate_album_captions_in_batch(g_msgs_list, is_group=True)
            if conversa_enabled_hist:
                await _bridge_group_to_conversa(
                    session=session,
                    workspace_id=instance.workspace_id,
                    instance_name=instance.name,
                    group_jid=g_jid,
                    subject=g_subject,
                    description=grp_item.get("description"),
                    participant_count=int(grp_item.get("participant_count") or 0),
                    messages=g_msgs_list,
                    increment_unread=False,
                    instance_id=instance.id,
                    emit_sse=False,
                )

            g_conv = await get_or_create_conversation(
                session, instance.workspace_id, instance.id, g_jid, g_subject
            )
            existing_grp_rows = (
                await session.execute(
                    select(WhatsAppMessage).where(
                        WhatsAppMessage.conversation_id == g_conv.id,
                        WhatsAppMessage.external_id.is_not(None),
                    )
                )
            ).scalars().all()
            existing_grp_by_ext: dict[str, WhatsAppMessage] = {
                str(r.external_id): r for r in existing_grp_rows if r.external_id
            }
            seen_grp_batch: set[str] = set()

            for gm_item in g_msgs_list:
                g_ext_id = str(gm_item.get("message_id") or "").strip() or None
                g_ts = _parse_iso_timestamp(gm_item.get("timestamp"))
                g_from_me = bool(gm_item.get("is_from_me", False))
                g_mtype = str(gm_item.get("media_type") or "text").strip().lower() or "text"
                g_content = str(gm_item.get("content") or "")
                g_caption = _resolve_inbound_media_caption(g_mtype, gm_item, gm_item.get("media_filename"))
                g_album_id = str(gm_item.get("album_id") or "").strip() or None
                raw_ghist_media = _extract_valid_raw_media_info(gm_item.get("raw_media_info"))
                g_final_url = (
                    str(gm_item.get("resolved_media_url") or "").strip()
                    or _normalize_gateway_media_url(instance.id, gm_item.get("media_url"))
                )
                if not g_content and g_mtype == "text" and not g_final_url and not raw_ghist_media:
                    continue

                if (
                    g_mtype != "text"
                    and g_final_url
                    and not g_final_url.startswith("/api/v1/storage/files/")
                ):
                    try:
                        from src.slices.whatsapp.media_storage_bridge import (
                            bridge_whatsapp_media_to_storage,
                        )

                        _, g_fb_dl, _ = await bridge_whatsapp_media_to_storage(
                            session=session,
                            workspace_id=instance.workspace_id,
                            instance_id=instance.id,
                            media_type=g_mtype,
                            raw_media_url=gm_item.get("media_url") or g_final_url,
                            media_filename=gm_item.get("media_filename"),
                            media_mimetype=gm_item.get("media_mimetype"),
                            context_group="groups",
                            context_id=g_jid,
                            context_label=g_subject,
                            target_route="/crm/wpp/whatsapp",
                            external_ref=g_ext_id,
                            sender_name=str(gm_item.get("sender_name") or "Participante"),
                            caption=g_caption,
                            occurred_at=g_ts,
                            contact_phone=str(gm_item.get("sender_phone") or "").strip() or None,
                            album_id=g_album_id,
                        )
                        if g_fb_dl:
                            g_final_url = g_fb_dl
                    except Exception as exc:
                        logger.warning(
                            f"[WhatsApp->Storage] Falha não-bloqueante no HistorySync grupo: {exc}"
                        )

                is_archived_grp = bool(g_final_url and g_final_url.startswith("/api/v1/storage/files/"))

                if g_ext_id and g_ext_id in existing_grp_by_ext:
                    prev_gwa = existing_grp_by_ext[g_ext_id]
                    mut_g = False
                    if g_final_url and prev_gwa.media_url != g_final_url:
                        prev_gwa.media_url = g_final_url
                        mut_g = True
                    if is_archived_grp and prev_gwa.raw_media_info is not None:
                        prev_gwa.raw_media_info = None
                        mut_g = True
                    elif not is_archived_grp and raw_ghist_media and not prev_gwa.raw_media_info:
                        prev_gwa.raw_media_info = raw_ghist_media
                        pending_rescue_ids.append(prev_gwa.id)
                        mut_g = True
                    if mut_g:
                        session.add(prev_gwa)
                    continue
                if g_ext_id and g_ext_id in seen_grp_batch:
                    continue
                if g_ext_id:
                    seen_grp_batch.add(g_ext_id)

                g_wa_msg = WhatsAppMessage(
                    workspace_id=instance.workspace_id,
                    instance_id=instance.id,
                    conversation_id=g_conv.id,
                    external_id=g_ext_id,
                    direction="outbound" if g_from_me else "inbound",
                    to_phone=g_jid[:80],
                    from_phone=str(
                        gm_item.get("sender_phone") or gm_item.get("sender_jid") or "group"
                    )[:80],
                    content=g_caption or g_content,
                    caption=g_caption,
                    media_type=g_mtype,
                    media_url=g_final_url,
                    media_filename=gm_item.get("media_filename"),
                    media_mimetype=gm_item.get("media_mimetype"),
                    media_size_bytes=gm_item.get("media_size_bytes"),
                    raw_media_info=None if is_archived_grp else raw_ghist_media,
                    quoted_message_id=str(gm_item.get("quoted_message_id") or "").strip() or None,
                    quoted_text=str(gm_item.get("quoted_text") or "").strip() or None,
                    mentioned_jids=[
                        str(mj).strip()
                        for mj in (gm_item.get("mentioned_jids") or [])
                        if str(mj).strip()
                    ],
                    status="delivered",
                    created_at=g_ts,
                    updated_at=g_ts,
                )
                session.add(g_wa_msg)
                await session.flush()
                if g_wa_msg.raw_media_info:
                    pending_rescue_ids.append(g_wa_msg.id)
                prev_gc_upd = g_conv.updated_at
                if prev_gc_upd and prev_gc_upd.tzinfo is None:
                    prev_gc_upd = prev_gc_upd.replace(tzinfo=UTC)
                if prev_gc_upd is None or g_ts >= prev_gc_upd:
                    g_conv.updated_at = g_ts
                synced_messages += 1

            synced_groups += 1

        if conversa_enabled_hist:
            try:
                from src.slices.conversa.service import auto_resolve_inactive_conversations

                await auto_resolve_inactive_conversations(
                    session,
                    workspace_id=instance.workspace_id,
                    commit=False,
                )
            except ImportError:
                pass
            if synced_convs > 0:
                _queue_conversa_event_safe(
                    session,
                    instance.workspace_id,
                    "conversation.updated",
                    {"instance_id": str(instance.id), "history_sync": True, "synced_conversations": synced_convs},
                )
            if synced_groups > 0:
                _queue_conversa_event_safe(
                    session,
                    instance.workspace_id,
                    "group.updated",
                    {"instance_id": str(instance.id), "history_sync": True, "synced_groups": synced_groups},
                )

        await session.flush()
        await fanout_instance_event(session, instance, event_type, data)
        if pending_rescue_ids:
            await _enqueue_pending_media_rescue_jobs(session, pending_rescue_ids)
        return {
            "status": "processed",
            "event": event_type,
            "synced_contacts": synced_contacts,
            "synced_conversations": synced_convs,
            "synced_groups": synced_groups,
            "synced_messages": synced_messages,
            "queued_media_rescues": len(pending_rescue_ids),
        }

    return {"status": "unhandled_event", "event": event_type}


def _extract_valid_raw_media_info(raw_val: Any) -> dict[str, Any] | None:
    """Extrai dicionário válido de metadados criptografados E2E quando presentes."""
    if not isinstance(raw_val, dict):
        return None
    d_path = str(raw_val.get("direct_path") or raw_val.get("directPath") or "").strip()
    m_key = str(raw_val.get("media_key") or raw_val.get("mediaKey") or "").strip()
    if not d_path or not m_key:
        return None
    return dict(raw_val)


async def _enrich_extra_sf_with_media(
    session: AsyncSession,
    media_url: str | None,
    extra_sf: dict[str, Any],
) -> None:
    """Anexa metadados completos `ARQ-XXXX` + URL temporária assinada HMAC ao envelope de webhook."""
    if not media_url:
        return
    try:
        from src.slices.storage.service import format_file_code, get_stored_file
        from src.slices.whatsapp.media_repository import build_hub_media_descriptor
        from src.slices.whatsapp.media_storage_bridge import extract_stored_file_id_from_url

        sf_fid = extract_stored_file_id_from_url(media_url)
        if sf_fid:
            sf_obj = await get_stored_file(session, sf_fid)
            sf_code = format_file_code(sf_obj)
            desc = build_hub_media_descriptor(sf_obj)
            extra_sf["stored_file_id"] = str(sf_obj.id)
            extra_sf["stored_file_code"] = sf_code
            extra_sf["hub_media_url"] = f"/api/wa/data/media/{sf_code}"
            extra_sf["signed_media_url"] = desc.get("signed_url")
            extra_sf["media"] = desc
    except Exception:
        pass


async def _dispatch_agentic_channel_hook(
    session: AsyncSession,
    instance: WhatsAppInstance,
    event_type: str,
    gateway_data: dict[str, Any],
    extra_sf: dict[str, Any],
) -> None:
    """Seam do Objetivo 3 (Canal Agêntico via WhatsApp): enfileira mensagens de grupos configurados."""
    if not getattr(instance, "enable_agentic", False):
        return
    if event_type != "whatsapp.group_message.received":
        return

    group_jid = str(extra_sf.get("group_jid") or gateway_data.get("group_jid") or "").strip().lower()
    if not group_jid.endswith("@g.us"):
        return

    ext_msg_id = str(extra_sf.get("external_id") or gateway_data.get("message_id") or "").strip() or None

    try:
        from src.slices.dev_tasks.models import DevTaskWhatsAppGroup
        from src.slices.dev_tasks.whatsapp_channel import (
            AGENTIC_WA_CONTEXT_REF,
            is_bot_outbound_or_processed,
        )
    except ImportError:
        return

    try:
        group_id = (
            await session.execute(
                select(DevTaskWhatsAppGroup.id).where(
                    DevTaskWhatsAppGroup.workspace_id == instance.workspace_id,
                    DevTaskWhatsAppGroup.instance_id == instance.id,
                    DevTaskWhatsAppGroup.group_jid == group_jid,
                    DevTaskWhatsAppGroup.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if group_id is None:
            return

        if await is_bot_outbound_or_processed(
            session,
            group_id,
            ext_msg_id,
            context_ref=str(gateway_data.get("context_ref") or "").strip() or None,
        ):
            return

        payload: dict[str, Any] = {
            "external_id": ext_msg_id,
            "message_id": gateway_data.get("message_id"),
            "is_from_me": bool(gateway_data.get("is_from_me", False)),
            "sender_jid": gateway_data.get("sender_jid"),
            "sender_phone": gateway_data.get("sender_phone"),
            "sender_name": gateway_data.get("sender_name"),
            "content": gateway_data.get("content"),
            "caption": gateway_data.get("caption"),
            "media_type": gateway_data.get("media_type") or "text",
            "media_url": extra_sf.get("media_download_url") or gateway_data.get("media_url"),
            "media_download_url": extra_sf.get("media_download_url"),
            "media_data": gateway_data.get("media_data"),
            "media_mimetype": gateway_data.get("media_mimetype"),
            "quoted_message_id": gateway_data.get("quoted_message_id"),
            "quoted_text": gateway_data.get("quoted_text"),
            "context_ref": gateway_data.get("context_ref")
            or (AGENTIC_WA_CONTEXT_REF if gateway_data.get("context_ref") == AGENTIC_WA_CONTEXT_REF else None),
        }

        from src.core.queue import get_queue
        from src.core.queue.client import FakeQueueClient

        queue = await get_queue()
        if not isinstance(queue, FakeQueueClient):
            await session.commit()
        await queue.enqueue(
            "process_agentic_whatsapp_group_message_task",
            workspace_id=str(instance.workspace_id),
            instance_id=str(instance.id),
            group_jid=group_jid,
            payload=payload,
        )
    except Exception as exc:
        logger.warning(f"[WhatsApp->Agentic] Falha não-bloqueante no hook agêntico: {exc}")


async def _enqueue_pending_media_rescue_jobs(
    session: AsyncSession,
    message_ids: list[uuid.UUID],
    max_items: int = 50,
) -> int:
    """Enfileira jobs assíncronos no Arq após commit (READ COMMITTED) para resgatar mídias pendentes."""
    if not message_ids:
        return 0
    try:
        from src.core.queue import get_queue
        from src.core.queue.client import FakeQueueClient

        queue = await get_queue()
        if not isinstance(queue, FakeQueueClient):
            await session.commit()
        enqueued = 0
        for mid in message_ids[: max(1, max_items)]:
            await queue.enqueue("rescue_whatsapp_pending_media_task", message_id=str(mid))
            enqueued += 1
        return enqueued
    except Exception as exc:
        logger.warning(f"[WhatsApp->Worker] Falha ao enfileirar resgate de mídia pendente: {exc}")
        return 0


async def rescue_pending_whatsapp_media_by_id(
    session: AsyncSession,
    message_id: uuid.UUID,
    allow_media_retry: bool = True,
) -> dict[str, Any]:
    """Descriptografa e arquiva em `stored_files` (`ARQ-XXXX`) uma mídia pendente de `WhatsAppMessage`."""
    stmt = (
        select(WhatsAppMessage)
        .options(selectinload(WhatsAppMessage.instance), selectinload(WhatsAppMessage.conversation))
        .where(WhatsAppMessage.id == message_id)
    )
    msg = (await session.execute(stmt)).scalar_one_or_none()
    if msg is None:
        return {"status": "not_found", "message_id": str(message_id)}

    if (msg.media_url or "").startswith("/api/v1/storage/files/"):
        if msg.raw_media_info is not None:
            msg.raw_media_info = None
            session.add(msg)
            await session.commit()
        return {"status": "already_archived", "message_id": str(message_id)}

    raw_info = dict(msg.raw_media_info) if isinstance(msg.raw_media_info, dict) else None
    if not raw_info:
        return {"status": "no_raw_media_info", "message_id": str(message_id)}

    direct_path = str(raw_info.get("direct_path") or raw_info.get("directPath") or "").strip()
    media_key = str(raw_info.get("media_key") or raw_info.get("mediaKey") or "").strip()
    if not direct_path or not media_key:
        msg.raw_media_info = None
        session.add(msg)
        await session.commit()
        return {"status": "missing_keys", "message_id": str(message_id)}

    file_enc = str(raw_info.get("file_enc_sha256") or raw_info.get("fileEncSHA256") or "").strip()
    file_sha = str(raw_info.get("file_sha256") or raw_info.get("fileSHA256") or "").strip()
    raw_len = raw_info.get("file_length") or raw_info.get("fileLength") or 0
    if isinstance(raw_len, dict):
        raw_len = raw_len.get("low", 0)
    try:
        file_len = max(0, int(raw_len))
    except (TypeError, ValueError):
        file_len = 0

    max_vault_bytes = max(settings.MAX_UPLOAD_SIZE_MB, 100) * 1024 * 1024
    if file_len > max_vault_bytes:
        msg.raw_media_info = None
        session.add(msg)
        await session.commit()
        return {"status": "exceeds_vault_limit", "message_id": str(message_id)}

    attempts = int(raw_info.get("_rescue_attempts") or 0) + 1
    mime_hint = str(raw_info.get("mimetype") or msg.media_mimetype or "").strip()
    fname_hint = str(raw_info.get("filename") or msg.media_filename or "").strip() or None
    media_kind = (msg.media_type or "document").strip().lower()

    is_group = (msg.to_phone or "").endswith("@g.us") or (msg.from_phone or "").endswith("@g.us")
    chat_jid = (
        (msg.to_phone if (msg.to_phone or "").endswith("@g.us") else msg.from_phone)
        if is_group
        else (msg.to_phone if msg.direction == "outbound" else msg.from_phone)
    )
    sender_jid = str(msg.sender_jid or msg.from_phone or "").strip()
    if sender_jid in ("", "group", "system"):
        sender_jid = ""

    gw_payload: dict[str, Any] = {
        "direct_path": direct_path,
        "media_key": media_key,
        "file_enc_sha256": file_enc,
        "file_sha256": file_sha,
        "file_length": file_len,
        "media_type": media_kind,
        "mimetype": mime_hint,
        "chat_jid": chat_jid or "",
        "sender_jid": sender_jid,
        "message_id": str(msg.external_id or "").strip(),
        "is_from_me": msg.direction == "outbound",
        "allow_media_retry": bool(allow_media_retry and msg.external_id and chat_jid),
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{msg.instance_id}/download-media",
            json=gw_payload,
        )
    if resp.status_code != 200:
        if resp.status_code in (404, 410):
            msg.raw_media_info = None
            session.add(msg)
            await session.commit()
            return {
                "status": "unrecoverable",
                "http_status": resp.status_code,
                "attempts": attempts,
                "message_id": str(message_id),
            }
        if attempts >= 5:
            msg.raw_media_info = None
        else:
            raw_info["_rescue_attempts"] = attempts
            msg.raw_media_info = raw_info
        session.add(msg)
        await session.commit()
        return {
            "status": "gateway_error",
            "http_status": resp.status_code,
            "attempts": attempts,
            "message_id": str(message_id),
        }

    gw_data = resp.json()
    b64_out = str(gw_data.get("data_base64") or "")
    mime_out = str(gw_data.get("mimetype") or mime_hint or "application/octet-stream")
    if not b64_out:
        return {"status": "empty_payload", "message_id": str(message_id)}

    from src.slices.storage.service import format_file_code
    from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

    is_group = (msg.to_phone or "").endswith("@g.us")
    peer_phone = None if is_group else (msg.to_phone if msg.direction == "outbound" else msg.from_phone)
    ctx_group = "groups" if is_group else "direct"
    ctx_id = msg.to_phone if is_group else str(msg.conversation_id or msg.instance_id)
    ctx_label = (
        (msg.conversation.contact_name if msg.conversation else None)
        or (msg.to_phone if is_group else (peer_phone or "WhatsApp"))
    )

    stored_f, dl_url, _ = await bridge_whatsapp_media_to_storage(
        session=session,
        workspace_id=msg.workspace_id,
        instance_id=msg.instance_id,
        media_type=media_kind,
        media_data_b64=b64_out,
        media_filename=fname_hint,
        media_mimetype=mime_out,
        context_group=ctx_group,
        context_id=ctx_id,
        context_label=ctx_label,
        target_route="/crm/wpp/whatsapp",
        external_ref=msg.external_id,
        sender_name=ctx_label,
        caption=msg.caption,
        occurred_at=msg.created_at,
        contact_phone=peer_phone,
    )
    if stored_f is None or not dl_url:
        return {"status": "bridge_failed", "message_id": str(message_id)}

    msg.media_url = dl_url
    msg.media_mimetype = stored_f.content_type
    msg.media_size_bytes = stored_f.file_size_bytes
    msg.raw_media_info = None
    session.add(msg)

    # Propaga também para ConversaThreadMessage / ConversaWhatsAppGroupMessage caso existam
    if msg.external_id:
        try:
            from src.slices.conversa.models import (
                ConversaThreadMessage,
                ConversaWhatsAppGroupMessage,
            )

            ct_rows = (
                await session.execute(
                    select(ConversaThreadMessage).where(
                        ConversaThreadMessage.workspace_id == msg.workspace_id,
                        ConversaThreadMessage.external_id == msg.external_id,
                    )
                )
            ).scalars().all()
            for ct_r in ct_rows:
                ct_r.media_url = dl_url
                session.add(ct_r)

            cg_rows = (
                await session.execute(
                    select(ConversaWhatsAppGroupMessage).where(
                        ConversaWhatsAppGroupMessage.workspace_id == msg.workspace_id,
                        ConversaWhatsAppGroupMessage.external_id == msg.external_id,
                    )
                )
            ).scalars().all()
            for cg_r in cg_rows:
                cg_r.media_url = dl_url
                session.add(cg_r)
        except ImportError:
            pass

    await session.commit()
    rescued_code = format_file_code(stored_f)
    await _publish_conversa_event_safe(
        msg.workspace_id,
        "group.updated" if is_group else "conversation.updated",
        {
            "external_id": msg.external_id,
            "stored_file_code": rescued_code,
            "media_url": dl_url,
        },
    )
    return {
        "status": "rescued",
        "message_id": str(message_id),
        "stored_file_code": rescued_code,
    }


async def rescue_whatsapp_media_for_chat(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID | None,
    chat_jid: str,
    limit: int = 25,
    enqueue_remaining: bool = True,
) -> dict[str, Any]:
    """Resgata sob demanda (síncrono até `limit` + enfileira restante) mídias pendentes de um chat/grupo."""
    from sqlalchemy import String, cast

    raw_t = str(chat_jid or "").strip()
    _, norm_t, is_grp = normalize_whatsapp_target(raw_t)
    cands = {raw_t, norm_t}
    if is_grp and not raw_t.endswith("@g.us"):
        cands.add(f"{norm_t}@g.us")
    cands.discard("")

    stmt = (
        select(WhatsAppMessage.id)
        .where(
            WhatsAppMessage.workspace_id == workspace_id,
            or_(
                WhatsAppMessage.to_phone.in_(cands),
                WhatsAppMessage.from_phone.in_(cands),
            ),
            WhatsAppMessage.raw_media_info.is_not(None),
            cast(WhatsAppMessage.raw_media_info, String) != "null",
            or_(
                WhatsAppMessage.media_url.is_(None),
                ~WhatsAppMessage.media_url.like("/api/v1/storage/files/%"),
            ),
        )
        .order_by(WhatsAppMessage.created_at.desc())
    )
    if instance_id is not None:
        stmt = stmt.where(WhatsAppMessage.instance_id == instance_id)

    pending_ids = list((await session.execute(stmt)).scalars().all())
    sync_limit = min(max(int(limit), 0), 30)
    sync_ids = pending_ids[:sync_limit]
    rest_ids = pending_ids[sync_limit:]

    rescued = 0
    unrecoverable = 0
    failed = 0
    for mid in sync_ids:
        try:
            res = await rescue_pending_whatsapp_media_by_id(session, mid, allow_media_retry=True)
            st = res.get("status")
            if st in ("rescued", "already_archived"):
                rescued += 1
            elif st in ("unrecoverable", "missing_keys", "exceeds_vault_limit"):
                unrecoverable += 1
            else:
                failed += 1
        except Exception as exc:
            logger.warning(f"[WhatsAppRescueChat] Falha ao resgatar mídia {mid}: {exc}")
            failed += 1

    queued = 0
    if enqueue_remaining and rest_ids:
        queued = await _enqueue_pending_media_rescue_jobs(session, rest_ids, max_items=200)

    return {
        "chat_jid": raw_t,
        "total_pending_before": len(pending_ids),
        "processed": len(sync_ids),
        "rescued": rescued,
        "unrecoverable": unrecoverable,
        "failed": failed,
        "queued": queued,
    }


async def sweep_pending_whatsapp_media(
    session: AsyncSession,
    batch_limit: int = 20,
) -> dict[str, Any]:
    """Varredura periódica de mídias do WhatsApp ainda com `raw_media_info` pendente (sem corte de idade)."""
    from sqlalchemy import String, cast

    stmt = (
        select(WhatsAppMessage.id)
        .where(
            WhatsAppMessage.raw_media_info.is_not(None),
            cast(WhatsAppMessage.raw_media_info, String) != "null",
            or_(
                WhatsAppMessage.media_url.is_(None),
                ~WhatsAppMessage.media_url.like("/api/v1/storage/files/%"),
            ),
        )
        .order_by(WhatsAppMessage.created_at.desc())
        .limit(batch_limit)
    )
    pending_ids = list((await session.execute(stmt)).scalars().all())
    rescued = 0
    for mid in pending_ids:
        try:
            res = await rescue_pending_whatsapp_media_by_id(session, mid, allow_media_retry=True)
            if res.get("status") in ("rescued", "already_archived"):
                rescued += 1
        except Exception as exc:
            logger.warning(f"[WhatsAppSweep] Falha ao resgatar mídia {mid}: {exc}")
    return {"scanned": len(pending_ids), "rescued": rescued}

