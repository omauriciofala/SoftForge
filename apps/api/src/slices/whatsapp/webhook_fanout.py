"""Autenticação por instância (`apikey`), criptografia reversível e Fan-Out Multi-Webhook do WhatsApp API Hub (`ADR-0009`)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import urllib.parse
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.logging import logger
from src.core.queue import FakeQueueClient, get_queue
from src.slices.webhooks.security import generate_webhook_signature, validate_webhook_url
from src.slices.whatsapp.models import (
    WhatsAppInstance,
    WhatsAppInstanceWebhook,
    WhatsAppWebhookDelivery,
)
from src.slices.whatsapp.schemas import (
    WhatsAppInstanceWebhookCreate,
    WhatsAppInstanceWebhookUpdate,
)

INSTANCE_KEY_PREFIX = "wpp_live_"
MAX_WEBHOOK_ATTEMPTS = 4
RETRY_BACKOFF_SECONDS = (5, 30, 120)

# Mapeamento canônico de assinaturas de eventos da SoftForge WhatsApp API
EVENT_ALIAS_MAP: dict[str, str] = {
    "*": "ALL",
    "ALL": "ALL",
    "MESSAGE": "MESSAGE",
    "MESSAGES_UPSERT": "MESSAGE",
    "MESSAGES.UPSERT": "MESSAGE",
    "WHATSAPP.MESSAGE.RECEIVED": "MESSAGE",
    "WHATSAPP.GROUP_MESSAGE.RECEIVED": "MESSAGE",
    "SEND_MESSAGE": "SEND_MESSAGE",
    "SENDMESSAGE": "SEND_MESSAGE",
    "SEND.MESSAGE": "SEND_MESSAGE",
    "READ_RECEIPT": "READ_RECEIPT",
    "READRECEIPT": "READ_RECEIPT",
    "RECEIPT": "READ_RECEIPT",
    "MESSAGES_UPDATE": "READ_RECEIPT",
    "MESSAGES.UPDATE": "READ_RECEIPT",
    "WHATSAPP.MESSAGE.RECEIPT": "READ_RECEIPT",
    "PRESENCE": "PRESENCE",
    "CHAT_PRESENCE": "PRESENCE",
    "CHATPRESENCE": "PRESENCE",
    "PRESENCE.UPDATE": "PRESENCE",
    "WHATSAPP.CHAT.PRESENCE": "PRESENCE",
    "HISTORY_SYNC": "HISTORY_SYNC",
    "HISTORYSYNC": "HISTORY_SYNC",
    "HISTORY.SYNC": "HISTORY_SYNC",
    "WHATSAPP.HISTORY.SYNC": "HISTORY_SYNC",
    "CONNECTION": "CONNECTION",
    "CONNECTION_UPDATE": "CONNECTION",
    "CONNECTION.UPDATE": "CONNECTION",
    "WHATSAPP.INSTANCE.CONNECTED": "CONNECTION",
    "WHATSAPP.INSTANCE.DISCONNECTED": "CONNECTION",
    "QRCODE": "QRCODE",
    "QRCODE_UPDATED": "QRCODE",
    "QRCODE.UPDATED": "QRCODE",
    "WHATSAPP.INSTANCE.QR_READY": "QRCODE",
    "GROUP": "GROUP",
    "GROUPS_UPSERT": "GROUP",
    "PICTURE": "PICTURE",
    "WHATSAPP.PICTURE.UPDATED": "PICTURE",
}


def hash_instance_api_key(raw_key: str) -> str:
    """Calcula hash SHA-256 determinístico para busca O(1) de `apikey`."""
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


def _derive_cipher_keys(nonce: bytes) -> tuple[bytes, bytes]:
    if not settings.SECRET_KEY or not settings.SECRET_KEY.strip():
        raise RuntimeError("SECRET_KEY não configurada para cifragem de credenciais do WhatsApp Hub.")
    master = settings.SECRET_KEY.encode("utf-8")
    enc_key = hmac.new(master, b"sf-wa-enc-v1:" + nonce, hashlib.sha256).digest()
    mac_key = hmac.new(master, b"sf-wa-mac-v1:" + nonce, hashlib.sha256).digest()
    return enc_key, mac_key


def _xor_keystream(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    offset = 0
    while offset < len(data):
        block = hmac.new(
            enc_key,
            nonce + counter.to_bytes(4, "big"),
            hashlib.sha256,
        ).digest()
        chunk_len = min(len(block), len(data) - offset)
        for i in range(chunk_len):
            out[offset + i] = data[offset + i] ^ block[i]
        offset += chunk_len
        counter += 1
    return bytes(out)


def encrypt_instance_secret(plaintext: str) -> str:
    """Criptografa `apikey` de forma autenticada (SHA256-CTR + HMAC-SHA256) usando `SECRET_KEY`."""
    raw = plaintext.encode("utf-8")
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_cipher_keys(nonce)
    ciphertext = _xor_keystream(raw, enc_key, nonce)
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    packed = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"v1:{packed}"


def decrypt_instance_secret(token: str | None) -> str | None:
    """Descriptografa `apikey` autenticada; retorna `None` se ausente ou adulterada."""
    if not token or not token.startswith("v1:"):
        return None
    try:
        blob = base64.urlsafe_b64decode(token[3:].encode("ascii"))
        if len(blob) <= 48:
            return None
        nonce = blob[:16]
        tag = blob[16:48]
        ciphertext = blob[48:]
        enc_key, mac_key = _derive_cipher_keys(nonce)
        expected_tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected_tag):
            return None
        plaintext = _xor_keystream(ciphertext, enc_key, nonce)
        return plaintext.decode("utf-8")
    except Exception:
        return None


def generate_instance_api_key() -> tuple[str, str, str, str]:
    """Gera `(raw_key, key_prefix, key_hash, encrypted_key)` exclusivo para uma instância."""
    raw_key = f"{INSTANCE_KEY_PREFIX}{secrets.token_urlsafe(28)}"
    key_prefix = f"{raw_key[:14]}..."
    key_hash = hash_instance_api_key(raw_key)
    encrypted = encrypt_instance_secret(raw_key)
    return raw_key, key_prefix, key_hash, encrypted


async def ensure_instance_api_key(
    session: AsyncSession,
    instance: WhatsAppInstance,
) -> str:
    """Garante que a instância possua `apikey` persistida e retorna o valor em texto claro."""
    existing = decrypt_instance_secret(instance.api_key_encrypted)
    if existing and instance.api_key_hash:
        return existing

    raw_key, key_prefix, key_hash, encrypted = generate_instance_api_key()
    instance.api_key_prefix = key_prefix
    instance.api_key_hash = key_hash
    instance.api_key_encrypted = encrypted
    session.add(instance)
    await session.flush()
    return raw_key


async def rotate_instance_api_key(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> tuple[WhatsAppInstance, str]:
    """Rotaciona imediatamente a `apikey` da instância invalidando a anterior."""
    stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.id == instance_id,
        WhatsAppInstance.workspace_id == workspace_id,
    )
    instance = (await session.execute(stmt)).scalar_one_or_none()
    if not instance:
        raise NotFoundException(message="Instância do WhatsApp não encontrada")

    raw_key, key_prefix, key_hash, encrypted = generate_instance_api_key()
    instance.api_key_prefix = key_prefix
    instance.api_key_hash = key_hash
    instance.api_key_encrypted = encrypted
    session.add(instance)
    await session.flush()
    return instance, raw_key


async def authenticate_instance_api_key(
    session: AsyncSession,
    raw_key: str,
) -> WhatsAppInstance | None:
    """Autentica uma `apikey` de instância (`wpp_live_...`) via lookup indexado SHA-256."""
    cleaned = (raw_key or "").strip()
    if not cleaned:
        return None
    hashed = hash_instance_api_key(cleaned)
    stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.api_key_hash == hashed,
        WhatsAppInstance.is_active.is_(True),
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def normalize_subscribed_events(events: list[str] | None) -> list[str]:
    """Normaliza lista de eventos inscritos para categorias canônicas em caixa alta."""
    if not events:
        return ["ALL"]
    normalized: list[str] = []
    for raw in events:
        token = str(raw or "").strip().upper()
        if not token:
            continue
        mapped = EVENT_ALIAS_MAP.get(token, token)
        if mapped == "ALL":
            return ["ALL"]
        if mapped not in normalized:
            normalized.append(mapped)
    return normalized or ["ALL"]


def matches_subscription_events(
    subscribed_events: list[str] | None,
    canonical_category: str,
    hub_event: str,
    sf_event: str,
) -> bool:
    """Verifica se uma assinatura Multi-Webhook deve receber determinado evento."""
    subs = [str(e).strip().upper() for e in (subscribed_events or ["ALL"]) if str(e).strip()]
    if not subs or "ALL" in subs or "*" in subs:
        return True
    candidates = {
        canonical_category.upper(),
        hub_event.upper(),
        sf_event.upper(),
        EVENT_ALIAS_MAP.get(canonical_category.upper(), canonical_category.upper()),
    }
    normalized_subs = {EVENT_ALIAS_MAP.get(s, s) for s in subs} | set(subs)
    return bool(candidates & normalized_subs)


async def count_webhooks_by_instances(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    """Conta assinaturas de webhook por instância em uma única query (zero N+1)."""
    if not instance_ids:
        return {}
    stmt = (
        select(WhatsAppInstanceWebhook.instance_id, func.count(WhatsAppInstanceWebhook.id))
        .where(
            WhatsAppInstanceWebhook.workspace_id == workspace_id,
            WhatsAppInstanceWebhook.instance_id.in_(instance_ids),
        )
        .group_by(WhatsAppInstanceWebhook.instance_id)
    )
    rows = (await session.execute(stmt)).all()
    return {row[0]: int(row[1]) for row in rows}


async def list_instance_webhooks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> list[WhatsAppInstanceWebhook]:
    stmt = (
        select(WhatsAppInstanceWebhook)
        .where(
            WhatsAppInstanceWebhook.workspace_id == workspace_id,
            WhatsAppInstanceWebhook.instance_id == instance_id,
        )
        .order_by(WhatsAppInstanceWebhook.created_at.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_instance_webhook(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
) -> WhatsAppInstanceWebhook:
    stmt = select(WhatsAppInstanceWebhook).where(
        WhatsAppInstanceWebhook.id == webhook_id,
        WhatsAppInstanceWebhook.workspace_id == workspace_id,
        WhatsAppInstanceWebhook.instance_id == instance_id,
    )
    sub = (await session.execute(stmt)).scalar_one_or_none()
    if not sub:
        raise NotFoundException(message="Assinatura de webhook não encontrada nesta instância.")
    return sub


async def upsert_instance_webhook(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    url: str,
    subscribed_events: list[str] | None = None,
    name: str | None = None,
    is_active: bool = True,
) -> WhatsAppInstanceWebhook:
    """Cria ou atualiza assinatura de webhook por `(instance_id, url)` sem sobrescrever outros assinantes."""
    clean_url = (url or "").strip()
    if not clean_url:
        raise AppException(message="URL de webhook obrigatória.", status_code=400)
    validate_webhook_url(clean_url)

    norm_events = normalize_subscribed_events(subscribed_events)

    stmt = select(WhatsAppInstanceWebhook).where(
        WhatsAppInstanceWebhook.instance_id == instance_id,
        WhatsAppInstanceWebhook.workspace_id == workspace_id,
        WhatsAppInstanceWebhook.url == clean_url,
    )
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing:
        existing.subscribed_events = norm_events
        existing.is_active = is_active
        if name and name.strip():
            existing.name = name.strip()[:120]
        session.add(existing)
        await session.flush()
        return existing

    resolved_name = (name or "").strip()
    if not resolved_name or resolved_name == "Sistema Conectado":
        parsed_h = (urllib.parse.urlparse(clean_url).hostname or "").strip()
        resolved_name = f"Sistema ({parsed_h})" if parsed_h else "Sistema Conectado"

    sub = WhatsAppInstanceWebhook(
        workspace_id=workspace_id,
        instance_id=instance_id,
        name=resolved_name[:120],
        url=clean_url,
        secret=f"whsec_{secrets.token_hex(24)}",
        subscribed_events=norm_events,
        is_active=is_active,
    )
    session.add(sub)
    await session.flush()
    return sub


async def create_instance_webhook(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppInstanceWebhookCreate,
) -> WhatsAppInstanceWebhook:
    return await upsert_instance_webhook(
        session=session,
        workspace_id=workspace_id,
        instance_id=instance_id,
        url=req.url,
        subscribed_events=req.subscribed_events,
        name=req.name,
        is_active=req.is_active,
    )


async def update_instance_webhook(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
    req: WhatsAppInstanceWebhookUpdate,
) -> WhatsAppInstanceWebhook:
    sub = await get_instance_webhook(session, workspace_id, instance_id, webhook_id)
    if req.url is not None and req.url.strip() != sub.url:
        clean_url = req.url.strip()
        validate_webhook_url(clean_url)
        conflict_stmt = select(WhatsAppInstanceWebhook.id).where(
            WhatsAppInstanceWebhook.instance_id == instance_id,
            WhatsAppInstanceWebhook.url == clean_url,
            WhatsAppInstanceWebhook.id != webhook_id,
        )
        if (await session.execute(conflict_stmt)).scalar_one_or_none():
            raise AppException(
                message="Já existe outra assinatura de webhook com esta URL nesta instância.",
                status_code=409,
            )
        sub.url = clean_url
    if req.name is not None:
        sub.name = req.name.strip()[:120]
    if req.subscribed_events is not None:
        sub.subscribed_events = normalize_subscribed_events(req.subscribed_events)
    if req.is_active is not None:
        sub.is_active = req.is_active
        if req.is_active:
            sub.failure_count = 0
    session.add(sub)
    await session.flush()
    return sub


async def delete_instance_webhook(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
) -> None:
    _ = await get_instance_webhook(session, workspace_id, instance_id, webhook_id)
    await session.execute(
        delete(WhatsAppInstanceWebhook).where(
            WhatsAppInstanceWebhook.id == webhook_id,
            WhatsAppInstanceWebhook.workspace_id == workspace_id,
            WhatsAppInstanceWebhook.instance_id == instance_id,
        )
    )
    await session.flush()


async def list_instance_webhook_deliveries(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
    limit: int = 30,
) -> list[WhatsAppWebhookDelivery]:
    _ = await get_instance_webhook(session, workspace_id, instance_id, webhook_id)
    stmt = (
        select(WhatsAppWebhookDelivery)
        .where(
            WhatsAppWebhookDelivery.workspace_id == workspace_id,
            WhatsAppWebhookDelivery.instance_id == instance_id,
            WhatsAppWebhookDelivery.subscription_id == webhook_id,
        )
        .order_by(WhatsAppWebhookDelivery.created_at.desc())
        .limit(min(max(1, limit), 100))
    )
    return list((await session.execute(stmt)).scalars().all())


def _build_context_info_dict(data: dict[str, Any]) -> dict[str, Any] | None:
    q_id = str(data.get("quoted_message_id") or "").strip()
    q_part = str(data.get("quoted_participant") or "").strip()
    q_txt = str(data.get("quoted_text") or "").strip()
    mentions = [
        str(m).strip()
        for m in (data.get("mentioned_jids") or [])
        if str(m).strip()
    ]
    if not q_id and not mentions:
        return None
    ctx: dict[str, Any] = {}
    if mentions:
        ctx["mentionedJID"] = mentions
    if q_id:
        ctx["stanzaID"] = q_id
        if q_part:
            ctx["participant"] = q_part
        ctx["quotedMessage"] = {"conversation": q_txt}
    return ctx


def _build_wa_e2e_message_dict(data: dict[str, Any], public_media_url: str | None) -> dict[str, Any]:
    media_type = str(data.get("media_type") or "text").strip().lower() or "text"
    content = str(data.get("content") or "").strip()
    caption = str(data.get("caption") or content or "").strip()
    filename = str(data.get("media_filename") or "").strip()
    mimetype = str(data.get("media_mimetype") or "").strip()
    raw_media_cand = data.get("raw_media_info")
    raw_media: dict[str, Any] = raw_media_cand if isinstance(raw_media_cand, dict) else {}
    ctx_info = _build_context_info_dict(data)

    def _media_fields(default_mime: str) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "mimetype": mimetype or raw_media.get("mimetype") or default_mime,
        }
        if public_media_url:
            fields["url"] = public_media_url
        if raw_media.get("direct_path"):
            fields["directPath"] = raw_media["direct_path"]
        if raw_media.get("media_key"):
            fields["mediaKey"] = raw_media["media_key"]
        if raw_media.get("file_enc_sha256"):
            fields["fileEncSHA256"] = raw_media["file_enc_sha256"]
        if raw_media.get("file_sha256"):
            fields["fileSHA256"] = raw_media["file_sha256"]
        if raw_media.get("file_length"):
            fields["fileLength"] = raw_media["file_length"]
        if ctx_info:
            fields["contextInfo"] = ctx_info
        return fields

    if media_type == "image":
        img_obj = _media_fields("image/jpeg")
        if caption:
            img_obj["caption"] = caption
        return {"imageMessage": img_obj}
    if media_type == "video":
        vid_obj = _media_fields("video/mp4")
        if caption:
            vid_obj["caption"] = caption
        return {"videoMessage": vid_obj}
    if media_type == "audio":
        aud_obj = _media_fields("audio/ogg")
        aud_obj["PTT"] = bool(raw_media.get("ptt", False) or data.get("is_voice_note", False))
        return {"audioMessage": aud_obj}
    if media_type == "document":
        doc_obj = _media_fields("application/octet-stream")
        if filename:
            doc_obj["fileName"] = filename
            doc_obj["title"] = filename
        if caption and caption != filename:
            doc_obj["caption"] = caption
        return {"documentMessage": doc_obj}
    if media_type == "sticker":
        return {"stickerMessage": _media_fields("image/webp")}
    if ctx_info:
        return {
            "extendedTextMessage": {
                "text": content,
                "contextInfo": ctx_info,
            }
        }
    return {"conversation": content}


def build_whatsapp_hub_envelope(
    instance: WhatsAppInstance,
    raw_api_key: str,
    sf_event: str,
    gateway_data: dict[str, Any],
    extra_softforge: dict[str, Any] | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Constrói envelope padronizado da SoftForge WhatsApp API com metadados ricos (`softforge`)."""
    now_iso = str(gateway_data.get("timestamp") or datetime.now(UTC).isoformat())
    extra_sf = dict(extra_softforge or {})
    canonical_category = "ALL"
    hub_event = sf_event
    data_block: dict[str, Any] = dict(gateway_data)

    if sf_event in ("whatsapp.message.received", "whatsapp.group_message.received", "whatsapp.message.outbound_api"):
        is_group = sf_event == "whatsapp.group_message.received" or bool(gateway_data.get("is_group", False))
        is_from_me = sf_event == "whatsapp.message.outbound_api" or bool(gateway_data.get("is_from_me", False))
        canonical_category = "SEND_MESSAGE" if is_from_me else "MESSAGE"
        hub_event = "SendMessage" if is_from_me else "Message"

        phone = "".join(
            c
            for c in str(
                gateway_data.get("from_phone")
                or gateway_data.get("to_phone")
                or gateway_data.get("sender_phone")
                or ""
            )
            if c.isdigit()
        )
        chat_jid = str(gateway_data.get("group_jid") or gateway_data.get("chat_jid") or "").strip()
        if not chat_jid:
            chat_jid = f"{phone}@g.us" if is_group else (f"{phone}@s.whatsapp.net" if phone else "")

        own_jid = instance.jid or (
            f"{instance.phone_number}@s.whatsapp.net" if instance.phone_number else ""
        )
        sender_jid = str(gateway_data.get("sender_jid") or "").strip()
        if not sender_jid:
            sender_jid = own_jid if is_from_me else chat_jid

        alt_phone_jid = f"{phone}@s.whatsapp.net" if phone and not is_group else ""
        push_name = str(
            gateway_data.get("sender_name")
            or gateway_data.get("contact_name")
            or (instance.name if is_from_me else "")
        ).strip()

        raw_media_meta = extra_sf.get("media")
        media_meta: dict[str, Any] = raw_media_meta if isinstance(raw_media_meta, dict) else {}
        public_media_url = (
            media_meta.get("signed_url")
            or extra_sf.get("signed_media_url")
            or extra_sf.get("hub_media_url")
            or extra_sf.get("media_download_url")
        )
        wa_msg_obj = _build_wa_e2e_message_dict(gateway_data, public_media_url)

        info_obj: dict[str, Any] = {
            "ID": str(gateway_data.get("message_id") or extra_sf.get("external_id") or uuid.uuid4().hex[:20]),
            "Chat": chat_jid,
            "Sender": sender_jid,
            "IsFromMe": is_from_me,
            "IsGroup": is_group,
            "PushName": push_name,
            "Timestamp": now_iso,
        }
        if alt_phone_jid:
            if is_from_me:
                info_obj["RecipientAlt"] = alt_phone_jid
            else:
                info_obj["SenderAlt"] = alt_phone_jid
        if is_group and gateway_data.get("group_name"):
            info_obj["GroupName"] = gateway_data.get("group_name")

        data_block = {
            "Info": info_obj,
            "Message": wa_msg_obj,
        }
        if is_group and gateway_data.get("group_name"):
            data_block["GroupName"] = gateway_data.get("group_name")
        if gateway_data.get("quoted_message_id") or gateway_data.get("quoted_text"):
            data_block["quoted"] = {
                "stanza_id": gateway_data.get("quoted_message_id"),
                "participant": gateway_data.get("quoted_participant"),
                "text": gateway_data.get("quoted_text"),
                "type": "text",
            }

    elif sf_event == "whatsapp.message.receipt":
        canonical_category = "READ_RECEIPT"
        hub_event = "Receipt"
        data_block = {
            "MessageIDs": gateway_data.get("message_ids") or [],
            "Type": gateway_data.get("status") or "delivered",
            "Chat": gateway_data.get("chat_jid"),
            "Sender": gateway_data.get("sender_jid"),
            "IsGroup": bool(gateway_data.get("is_group", False)),
            "Timestamp": now_iso,
        }

    elif sf_event == "whatsapp.chat.presence":
        canonical_category = "PRESENCE"
        hub_event = "ChatPresence"
        data_block = {
            "Chat": gateway_data.get("chat_jid"),
            "Sender": gateway_data.get("sender_jid"),
            "Phone": gateway_data.get("phone"),
            "IsGroup": bool(gateway_data.get("is_group", False)),
            "State": gateway_data.get("state") or "composing",
            "Media": gateway_data.get("media") or "",
        }

    elif sf_event == "whatsapp.history.sync":
        canonical_category = "HISTORY_SYNC"
        hub_event = "HistorySync"
        sync_type_val = str(
            gateway_data.get("sync_type") or gateway_data.get("syncType") or "RECENT"
        )
        hub_convs: list[dict[str, Any]] = []

        for conv_item in gateway_data.get("conversations") or []:
            if not isinstance(conv_item, dict):
                continue
            raw_ident = str(conv_item.get("phone") or conv_item.get("chat_jid") or "").strip()
            if not raw_ident:
                continue
            if "@" in raw_ident:
                chat_jid = raw_ident
            else:
                c_phone = "".join(c for c in raw_ident if c.isdigit())
                if not c_phone:
                    continue
                chat_jid = f"{c_phone}@s.whatsapp.net"
            c_name = str(conv_item.get("contact_name") or "").strip()
            hub_msgs: list[dict[str, Any]] = []
            for m_item in conv_item.get("messages") or []:
                if not isinstance(m_item, dict):
                    continue
                m_id = str(m_item.get("message_id") or "").strip()
                if not m_id:
                    continue
                m_from_me = bool(m_item.get("is_from_me", False))
                hub_msgs.append(
                    {
                        "message": {
                            "key": {
                                "id": m_id,
                                "remoteJid": chat_jid,
                                "fromMe": m_from_me,
                                "participant": str(m_item.get("sender_jid") or ""),
                            },
                            "messageTimestamp": m_item.get("timestamp") or now_iso,
                            "pushName": str(m_item.get("sender_name") or c_name or ""),
                            "message": _build_wa_e2e_message_dict(m_item, None),
                        }
                    }
                )
            hub_convs.append(
                {
                    "id": chat_jid,
                    "name": c_name,
                    "isGroup": False,
                    "messages": hub_msgs,
                }
            )

        for grp_item in gateway_data.get("groups") or []:
            if not isinstance(grp_item, dict):
                continue
            g_jid = str(grp_item.get("group_jid") or "").strip()
            if not g_jid:
                continue
            g_subject = str(grp_item.get("subject") or g_jid).strip()
            hub_g_msgs: list[dict[str, Any]] = []
            for m_item in grp_item.get("messages") or []:
                if not isinstance(m_item, dict):
                    continue
                m_id = str(m_item.get("message_id") or "").strip()
                if not m_id:
                    continue
                m_from_me = bool(m_item.get("is_from_me", False))
                hub_g_msgs.append(
                    {
                        "message": {
                            "key": {
                                "id": m_id,
                                "remoteJid": g_jid,
                                "fromMe": m_from_me,
                                "participant": str(m_item.get("sender_jid") or ""),
                            },
                            "messageTimestamp": m_item.get("timestamp") or now_iso,
                            "pushName": str(m_item.get("sender_name") or ""),
                            "message": _build_wa_e2e_message_dict(m_item, None),
                        }
                    }
                )
            hub_convs.append(
                {
                    "id": g_jid,
                    "name": g_subject,
                    "isGroup": True,
                    "messages": hub_g_msgs,
                }
            )

        extra_sf["history"] = dict(gateway_data)
        data_block = {
            "syncType": sync_type_val,
            "conversations": hub_convs,
        }

    elif sf_event in ("whatsapp.instance.connected", "whatsapp.instance.disconnected"):
        canonical_category = "CONNECTION"
        hub_event = "Connection"
        data_block = {
            "Connected": sf_event == "whatsapp.instance.connected",
            "LoggedIn": sf_event == "whatsapp.instance.connected",
            "Status": gateway_data.get("status") or (
                "connected" if sf_event == "whatsapp.instance.connected" else "disconnected"
            ),
            "JID": gateway_data.get("jid") or instance.jid,
            "Phone": gateway_data.get("phone") or instance.phone_number,
            "Reason": gateway_data.get("reason"),
        }

    elif sf_event == "whatsapp.instance.qr_ready":
        canonical_category = "QRCODE"
        hub_event = "QRCode"
        data_block = {
            "qrcode": gateway_data.get("qr_base64") or gateway_data.get("qr_code"),
            "Code": gateway_data.get("qr_code"),
            "base64": gateway_data.get("qr_base64"),
        }

    elif sf_event == "whatsapp.picture.updated":
        canonical_category = "PICTURE"
        hub_event = "Picture"
        data_block = dict(gateway_data)

    elif sf_event in ("whatsapp.message.reaction", "whatsapp.message.edited", "whatsapp.message.revoked"):
        canonical_category = "MESSAGE"
        hub_event = "Message"
        action_map = {
            "whatsapp.message.reaction": "reaction",
            "whatsapp.message.edited": "edit",
            "whatsapp.message.revoked": "revoke",
        }
        extra_sf["action"] = action_map[sf_event]
        data_block = dict(gateway_data)

    _ = raw_api_key  # Nunca persiste a apikey em texto claro na coluna payload do banco
    envelope: dict[str, Any] = {
        "event": hub_event,
        "type": hub_event,
        "instance": instance.name,
        "instance_id": str(instance.id),
        "apikey": "[REDACTED]",
        "timestamp": now_iso,
        "data": data_block,
        "softforge": {
            "event": sf_event,
            "category": canonical_category,
            "workspace_id": str(instance.workspace_id),
            "instance_id": str(instance.id),
            "instance_name": instance.name,
            **extra_sf,
        },
    }
    return canonical_category, hub_event, envelope


async def execute_instance_webhook_delivery_in_session(
    session: AsyncSession,
    delivery: WhatsAppWebhookDelivery,
    subscription: WhatsAppInstanceWebhook,
    raw_api_key: str,
    attempt: int = 1,
) -> bool:
    """Executa o POST HTTP assinado de uma entrega `WhatsAppWebhookDelivery` e atualiza telemetria."""
    now = datetime.now(UTC)
    delivery.attempt = attempt
    subscription.last_triggered_at = now

    if not subscription.is_active:
        delivery.status = "failed"
        delivery.error_message = "Assinatura de webhook desativada."
        session.add(delivery)
        return False

    outbound_payload: dict[str, Any] = {
        **(delivery.payload or {}),
        "apikey": raw_api_key,
    }
    sig_header = generate_webhook_signature(subscription.secret, outbound_payload)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "SoftForge-WhatsApp-Hub/1.0",
        "apikey": raw_api_key,
        "X-SoftForge-Signature": sig_header,
        "X-SoftForge-Event": delivery.event_type,
        "X-SoftForge-Delivery": str(delivery.id),
    }

    if (
        subscription.url.startswith("mock://")
        or subscription.url.startswith("https://mock.")
        or subscription.url.startswith("http://mock.")
    ):
        delivery.status = "success"
        delivery.response_status_code = 200
        delivery.response_excerpt = '{"received":true,"mock":true}'
        delivery.error_message = None
        delivery.delivered_at = now
        subscription.last_status_code = 200
        subscription.failure_count = 0
        session.add(delivery)
        session.add(subscription)
        return True

    try:
        validate_webhook_url(subscription.url)
        async with httpx.AsyncClient(timeout=10.0) as http_client:
            resp = await http_client.post(subscription.url, json=outbound_payload, headers=headers)
        delivery.response_status_code = resp.status_code
        delivery.response_excerpt = (resp.text or "")[:500]
        subscription.last_status_code = resp.status_code

        if 200 <= resp.status_code < 300:
            delivery.status = "success"
            delivery.error_message = None
            delivery.delivered_at = now
            subscription.failure_count = 0
            session.add(delivery)
            session.add(subscription)
            return True

        delivery.status = "failed"
        delivery.error_message = f"HTTP {resp.status_code}: {(resp.text or '')[:200]}"
        subscription.failure_count = (subscription.failure_count or 0) + 1
    except Exception as exc:
        delivery.status = "failed"
        delivery.error_message = str(exc)[:500]
        subscription.last_status_code = 0
        subscription.failure_count = (subscription.failure_count or 0) + 1

    session.add(delivery)
    session.add(subscription)
    return False


async def fanout_instance_event(
    session: AsyncSession,
    instance: WhatsAppInstance,
    sf_event: str,
    gateway_data: dict[str, Any],
    extra_softforge: dict[str, Any] | None = None,
) -> list[WhatsAppWebhookDelivery]:
    """Persiste e enfileira (após commit em fila real) um evento para todos os webhooks assinantes."""
    if not getattr(instance, "enable_external_api", True):
        return []

    stmt = select(WhatsAppInstanceWebhook).where(
        WhatsAppInstanceWebhook.workspace_id == instance.workspace_id,
        WhatsAppInstanceWebhook.instance_id == instance.id,
        WhatsAppInstanceWebhook.is_active.is_(True),
    )
    subs = list((await session.execute(stmt)).scalars().all())
    if not subs:
        return []

    raw_api_key = await ensure_instance_api_key(session, instance)
    canonical_category, hub_event, envelope = build_whatsapp_hub_envelope(
        instance=instance,
        raw_api_key=raw_api_key,
        sf_event=sf_event,
        gateway_data=gateway_data,
        extra_softforge=extra_softforge,
    )

    matching_subs = [
        s
        for s in subs
        if matches_subscription_events(s.subscribed_events, canonical_category, hub_event, sf_event)
    ]
    if not matching_subs:
        return []

    queue = await get_queue()
    is_fake_queue = isinstance(queue, FakeQueueClient)
    deliveries: list[tuple[WhatsAppWebhookDelivery, WhatsAppInstanceWebhook]] = []

    for sub in matching_subs:
        delivery = WhatsAppWebhookDelivery(
            workspace_id=instance.workspace_id,
            instance_id=instance.id,
            subscription_id=sub.id,
            event_type=hub_event,
            payload=envelope,
            status="pending",
            attempt=1,
        )
        session.add(delivery)
        deliveries.append((delivery, sub))

    await session.flush()

    # Para URLs mock:// ou FakeQueueClient em testes, executa inline imediatamente
    to_enqueue_redis: list[str] = []
    for delivery, sub in deliveries:
        if is_fake_queue or sub.url.startswith(("mock://", "https://mock.", "http://mock.")):
            await execute_instance_webhook_delivery_in_session(
                session=session,
                delivery=delivery,
                subscription=sub,
                raw_api_key=raw_api_key,
                attempt=1,
            )
            if is_fake_queue:
                await queue.enqueue(
                    "dispatch_whatsapp_instance_webhook_task",
                    delivery_id=str(delivery.id),
                    attempt=1,
                )
        else:
            to_enqueue_redis.append(str(delivery.id))

    if to_enqueue_redis:
        # Garante visibilidade READ COMMITTED no PostgreSQL ANTES de enfileirar jobs para o worker Arq
        await session.commit()
        try:
            from src.slices.conversa.events_bus import flush_queued_conversa_events

            await flush_queued_conversa_events(session)
        except ImportError:
            pass
        for deliv_id in to_enqueue_redis:
            await queue.enqueue(
                "dispatch_whatsapp_instance_webhook_task",
                delivery_id=deliv_id,
                attempt=1,
            )
    else:
        await session.flush()

    return [d for d, _ in deliveries]


async def trigger_test_instance_webhook(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
) -> WhatsAppWebhookDelivery:
    """Dispara sincronamente um ping de teste para validar conectividade e assinatura do webhook."""
    inst_stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.id == instance_id,
        WhatsAppInstance.workspace_id == workspace_id,
    )
    instance = (await session.execute(inst_stmt)).scalar_one_or_none()
    if not instance:
        raise NotFoundException(message="Instância do WhatsApp não encontrada")

    sub = await get_instance_webhook(session, workspace_id, instance_id, webhook_id)
    raw_api_key = await ensure_instance_api_key(session, instance)
    _, hub_event, envelope = build_whatsapp_hub_envelope(
        instance=instance,
        raw_api_key=raw_api_key,
        sf_event="whatsapp.instance.connected" if instance.status == "connected" else "whatsapp.webhook.ping",
        gateway_data={
            "status": instance.status,
            "phone": instance.phone_number,
            "jid": instance.jid,
            "ping": True,
        },
        extra_softforge={"ping": True},
    )
    delivery = WhatsAppWebhookDelivery(
        workspace_id=workspace_id,
        instance_id=instance_id,
        subscription_id=sub.id,
        event_type=hub_event,
        payload=envelope,
        status="pending",
        attempt=1,
    )
    session.add(delivery)
    await session.flush()

    await execute_instance_webhook_delivery_in_session(
        session=session,
        delivery=delivery,
        subscription=sub,
        raw_api_key=raw_api_key,
        attempt=1,
    )
    await session.flush()
    return delivery


async def process_queued_whatsapp_webhook_delivery(
    session: AsyncSession,
    delivery_id: uuid.UUID,
    attempt: int = 1,
) -> dict[str, Any]:
    """Processa job assíncrono do Arq com retry exponencial em falhas transitórias."""
    stmt = (
        select(WhatsAppWebhookDelivery, WhatsAppInstanceWebhook, WhatsAppInstance)
        .join(
            WhatsAppInstanceWebhook,
            WhatsAppWebhookDelivery.subscription_id == WhatsAppInstanceWebhook.id,
        )
        .join(
            WhatsAppInstance,
            WhatsAppWebhookDelivery.instance_id == WhatsAppInstance.id,
        )
        .where(WhatsAppWebhookDelivery.id == delivery_id)
    )
    row = (await session.execute(stmt)).first()
    if not row:
        if attempt <= 2:
            try:
                queue = await get_queue()
                await queue.enqueue(
                    "dispatch_whatsapp_instance_webhook_task",
                    delivery_id=str(delivery_id),
                    attempt=attempt + 1,
                    _defer_by=timedelta(seconds=2),
                )
                return {"status": "requeued_pending_commit", "delivery_id": str(delivery_id)}
            except Exception:
                pass
        logger.warning(f"[WhatsAppWebhook] Delivery {delivery_id} não encontrada.")
        return {"status": "not_found", "delivery_id": str(delivery_id)}

    delivery, sub, instance = row
    if delivery.status == "success":
        return {"status": "already_delivered", "delivery_id": str(delivery_id)}

    raw_api_key = await ensure_instance_api_key(session, instance)
    ok = await execute_instance_webhook_delivery_in_session(
        session=session,
        delivery=delivery,
        subscription=sub,
        raw_api_key=raw_api_key,
        attempt=attempt,
    )
    await session.commit()

    if ok:
        return {"status": "success", "delivery_id": str(delivery_id), "attempt": attempt}

    # Agenda retry exponencial para erros transitórios (5xx ou timeout/rede)
    status_code = delivery.response_status_code or 0
    is_transient = status_code == 0 or status_code == 429 or status_code >= 500
    if is_transient and attempt < MAX_WEBHOOK_ATTEMPTS and sub.is_active:
        delay_sec = RETRY_BACKOFF_SECONDS[min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)]
        try:
            queue = await get_queue()
            await queue.enqueue(
                "dispatch_whatsapp_instance_webhook_task",
                delivery_id=str(delivery.id),
                attempt=attempt + 1,
                _defer_by=timedelta(seconds=delay_sec),
            )
        except Exception as exc:
            logger.warning(f"[WhatsAppWebhook] Falha ao reagendar retry para {delivery_id}: {exc}")

    return {"status": "failed", "delivery_id": str(delivery_id), "attempt": attempt}
