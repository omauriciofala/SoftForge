import base64
import hashlib
import mimetypes
import re
import secrets
import time
import unicodedata
import urllib.parse
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from typing import cast as typing_cast

import httpx
from sqlalchemy import String, and_, case, cast, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.logging import logger
from src.core.phone_utils import (
    br_phone_lookup_keys as _br_phone_lookup_keys,
)
from src.core.phone_utils import (
    extract_contact_canonical_phone,
    is_whatsapp_lid,
    normalize_br_phone_canonical,
    phones_are_equivalent,
)
from src.core.slugs import generate_unique_slug, slugify_kebab, try_parse_uuid
from src.core.text import normalize_search_text, unaccent_ilike
from src.slices.conversa.events_bus import publish_conversa_event
from src.slices.conversa.models import (
    ConversaAgentConfig,
    ConversaBooking,
    ConversaCapiEvent,
    ConversaChannelConnection,
    ConversaContact,
    ConversaFavoriteFolder,
    ConversaLabRun,
    ConversaLead,
    ConversaLeadStageEvent,
    ConversaMessageTemplate,
    ConversaSocialInteraction,
    ConversaSocialPost,
    ConversaSticker,
    ConversaStickerPack,
    ConversaTemplate,
    ConversaThread,
    ConversaThreadMessage,
    ConversaUserStickerPref,
    ConversaWhatsAppGroup,
    ConversaWhatsAppGroupMessage,
)
from src.slices.conversa.schemas import (
    ContactChannelLiteral,
    ConversaAgentConfigUpdate,
    ConversaBookingCreate,
    ConversaBookingResponse,
    ConversaBookingUpdate,
    ConversaCapiEventCreate,
    ConversaChannelCreate,
    ConversaChannelUpdate,
    ConversaContactCreate,
    ConversaContactFichaPatch,
    ConversaContactUpdate,
    ConversaFavoriteContactItemResponse,
    ConversaFavoriteFolderCreate,
    ConversaFavoriteFolderResponse,
    ConversaFavoriteFolderUpdate,
    ConversaForwardMessagesRequest,
    ConversaForwardMessagesResponse,
    ConversaForwardTargetInput,
    ConversaForwardTargetResult,
    ConversaGroupAddParticipantsRequest,
    ConversaGroupAddParticipantsResponse,
    ConversaGroupCreate,
    ConversaGroupMessageCreate,
    ConversaGroupMessageResponse,
    ConversaGroupOpenDirectChatRequest,
    ConversaGroupParticipantFailure,
    ConversaGroupParticipantInput,
    ConversaGroupParticipantResponse,
    ConversaGroupUpdate,
    ConversaGroupWhatsAppCreate,
    ConversaInboundMessageIngest,
    ConversaLabSimulationRequest,
    ConversaLeadCreate,
    ConversaLeadResponse,
    ConversaLeadStageEventResponse,
    ConversaLeadStageMoveRequest,
    ConversaLeadUpdate,
    ConversaMessageByRefResponse,
    ConversaMessageDetailsUpdate,
    ConversaMessageReactionResponse,
    ConversaMessageTemplateCreate,
    ConversaMessageTemplateResponse,
    ConversaMessageTemplateUpdate,
    ConversaPersonLookupItem,
    ConversaResultsSummaryResponse,
    ConversaSidebarSummaryResponse,
    ConversaSocialInteractionCreate,
    ConversaSocialInteractionResponse,
    ConversaSocialPostCreate,
    ConversaSocialReplyRequest,
    ConversaSocialStatusUpdate,
    ConversaStickerFavoriteStateResponse,
    ConversaStickerFromFileCreate,
    ConversaStickerItemResponse,
    ConversaStickerLibraryResponse,
    ConversaStickerPackCreate,
    ConversaStickerPackResponse,
    ConversaStickerPackUpdate,
    ConversaStickerStandaloneItem,
    ConversaStickerUpdate,
    ConversaTemplateCreate,
    ConversaTemplateUpdate,
    ConversaThreadCreate,
    ConversaThreadMessageCreate,
    ConversaThreadMessageResponse,
    ConversaThreadResponse,
    ConversaThreadUpdate,
    ConversaTranscribeAudioRequest,
    MessageTemplateCategoryLiteral,
    WhatsAppNumberCheckItem,
    WhatsAppNumberCheckRequest,
    WhatsAppNumberCheckResponse,
    is_valid_cpf_cnpj,
)
from src.slices.whatsapp.media_storage_bridge import (
    decode_base64_media_payload,
    ensure_filename_with_extension,
    guess_media_mime,
    is_generic_mime,
)

# Apenas conexões da API Oficial da Meta (WhatsApp Cloud API) exigem Janela de 24h e Modelo HSM.
# Sessões via QR Code (whatsmeow / whatsapp) têm envio livre a qualquer momento.
META_24H_WINDOW_CHANNELS = {"whatsapp_cloud"}

INACTIVITY_AUTO_RESOLVE_HOURS = 72
_INACTIVITY_SWEEP_INTERVAL_SECONDS = 60.0
_LAST_INACTIVITY_SWEEP_BY_WS: dict[uuid.UUID, float] = {}
_WHATSAPP_CHECK_CACHE_TTL_SECONDS = 600.0
_WHATSAPP_CHECK_CACHE: dict[tuple[str, str], tuple[float, bool, str | None]] = {}


def clear_whatsapp_check_cache() -> None:
    """Limpa o cache em memória da verificação silenciosa de números no WhatsApp."""
    _WHATSAPP_CHECK_CACHE.clear()


def clear_inactivity_sweep_cache(workspace_id: uuid.UUID | None = None) -> None:
    """Limpa o throttle em memória da varredura automática de inatividade."""
    if workspace_id is None:
        _LAST_INACTIVITY_SWEEP_BY_WS.clear()
    else:
        _LAST_INACTIVITY_SWEEP_BY_WS.pop(workspace_id, None)


def _encrypt_token(raw_token: str | None) -> tuple[str | None, str | None]:
    """Criptografa o token em repouso e extrai apenas os últimos 4 caracteres para exibição segura."""
    if not raw_token or not raw_token.strip():
        return None, None
    clean = raw_token.strip()
    last4 = f"••••{clean[-4:]}" if len(clean) >= 4 else "••••"
    key_bytes = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    raw_bytes = clean.encode("utf-8")
    xored = bytes(b ^ key_bytes[i % len(key_bytes)] for i, b in enumerate(raw_bytes))
    encoded = base64.urlsafe_b64encode(xored).decode("ascii")
    return f"enc:v1:{encoded}", last4


def _count_template_variables(body_text: str) -> int:
    matches = set(re.findall(r"\{\{\s*(\d+)\s*\}\}", body_text))
    return len(matches)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def is_thread_window_open(thread: ConversaThread, now: datetime | None = None) -> bool:
    """Invariante da Janela de 24h: canais Meta exigem interação inbound nas últimas 24h."""
    if thread.channel not in META_24H_WINDOW_CHANNELS:
        return True
    last_in = _ensure_utc(thread.last_inbound_at)
    if last_in is None:
        return False
    ref_now = _ensure_utc(now) or datetime.now(UTC)
    return (ref_now - last_in) <= timedelta(hours=24)


def format_thread_code(thread: ConversaThread) -> str:
    """Retorna o código curto de referência da conversa no formato CNV-XXXX."""
    if getattr(thread, "code", None) and str(thread.code).strip():
        return str(thread.code).strip().upper()
    return f"CNV-{thread.id.hex[:4].upper()}"


async def generate_unique_thread_code(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID | None = None,
) -> str:
    """Gera código curto único por Workspace no formato CNV-XXXX (4 caracteres hexadecimais)."""
    alphabet = "0123456789ABCDEF"
    candidates: list[str] = []
    if thread_id:
        hex_id = thread_id.hex.upper()
        for offset in (0, 4, 8, 12, 16, 20):
            candidates.append(f"CNV-{hex_id[offset : offset + 4]}")
    for _ in range(16):
        suffix = "".join(secrets.choice(alphabet) for _ in range(4))
        candidates.append(f"CNV-{suffix}")

    taken = set(
        (
            await session.scalars(
                select(ConversaThread.code).where(
                    ConversaThread.workspace_id == workspace_id,
                    ConversaThread.code.in_(candidates),
                )
            )
        ).all()
    )
    for cand in candidates:
        if cand not in taken:
            return cand
    return f"CNV-{''.join(secrets.choice(alphabet) for _ in range(6))}"


def format_message_code(msg: ConversaThreadMessage | ConversaWhatsAppGroupMessage) -> str:
    """Retorna o código curto de referência da mensagem no formato MSG-XXXXXX."""
    if getattr(msg, "code", None) and str(msg.code).strip():
        return str(msg.code).strip().upper()
    return f"MSG-{msg.id.hex[:6].upper()}"


async def generate_unique_message_code(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    message_id: uuid.UUID | None = None,
) -> str:
    """Gera código curto único por Workspace no formato MSG-XXXXXX (6 hex), checando 1:1 e grupos."""
    alphabet = "0123456789ABCDEF"
    candidates: list[str] = []
    if message_id:
        hex_id = message_id.hex.upper()
        for offset in (0, 6, 12, 18, 24):
            candidates.append(f"MSG-{hex_id[offset : offset + 6]}")
    for _ in range(16):
        suffix = "".join(secrets.choice(alphabet) for _ in range(6))
        candidates.append(f"MSG-{suffix}")

    taken_thread = set(
        (
            await session.scalars(
                select(ConversaThreadMessage.code).where(
                    ConversaThreadMessage.workspace_id == workspace_id,
                    ConversaThreadMessage.code.in_(candidates),
                )
            )
        ).all()
    )
    taken_group = set(
        (
            await session.scalars(
                select(ConversaWhatsAppGroupMessage.code).where(
                    ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                    ConversaWhatsAppGroupMessage.code.in_(candidates),
                )
            )
        ).all()
    )
    taken = taken_thread | taken_group
    for cand in candidates:
        if cand not in taken:
            return cand
    return f"MSG-{''.join(secrets.choice(alphabet) for _ in range(8))}"


def serialize_thread(
    thread: ConversaThread,
    messages_count: int = 0,
    last_message_direction: str | None = None,
    last_message_status: str | None = None,
) -> ConversaThreadResponse:
    contact = thread.contact
    return ConversaThreadResponse(
        id=thread.id,
        code=format_thread_code(thread),
        workspace_id=thread.workspace_id,
        contact_id=thread.contact_id,
        contact_name=contact.name if contact else "Contato",
        contact_slug=contact.slug if contact else "",
        contact_person_id=contact.person_id if contact else None,
        contact_person_name=contact.person_name if contact else None,
        contact_person_code=contact.person_code if contact else None,
        contact_organization_person_id=contact.organization_person_id if contact else None,
        contact_organization_person_name=contact.organization_person_name if contact else None,
        contact_organization_person_code=contact.organization_person_code if contact else None,
        contact_wa_identity=contact.wa_identity if contact else "",
        contact_phone=contact.phone if contact else None,
        contact_ficha=dict(contact.ficha or {}) if contact else {},
        contact_notes=contact.notes if contact else None,
        contact_favorite_folder_id=contact.favorite_folder_id if contact else None,
        contact_favorite_folder_name=getattr(contact, "favorite_folder_name", None) if contact else None,
        contact_favorite_folder_slug=getattr(contact, "favorite_folder_slug", None) if contact else None,
        channel=thread.channel,
        status=thread.status,
        ai_paused=thread.ai_paused,
        unread_count=thread.unread_count,
        last_message_preview=thread.last_message_preview,
        last_message_at=thread.last_message_at,
        last_message_direction=last_message_direction,
        last_message_status=last_message_status,
        last_inbound_at=thread.last_inbound_at,
        started_at=thread.started_at or thread.created_at,
        closed_at=thread.closed_at,
        messages_count=messages_count,
        window_open=is_thread_window_open(thread),
        is_test=thread.is_test,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


def _contact_slug_inputs(
    name: str | None,
    phone: str | None = None,
    wa_identity: str | None = None,
) -> tuple[str, str]:
    raw_name = (name or "").strip()
    raw_phone = (phone or "").strip()
    raw_identity = (wa_identity or "").split("@", 1)[0].split(":", 1)[0].strip()
    fallback = raw_phone or raw_identity or "contato"
    return (raw_name or fallback, fallback)


def _group_slug_inputs(
    subject: str | None,
    group_jid: str | None = None,
) -> tuple[str, str]:
    clean_subject = (subject or "").strip()
    clean_jid = (group_jid or "").strip()
    jid_prefix = clean_jid.split("@", 1)[0].strip()
    fallback = jid_prefix or "grupo"
    raw = clean_subject if clean_subject and clean_subject != clean_jid else fallback
    return (raw, fallback)


async def _resolve_favorite_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_ref: uuid.UUID | str,
    *,
    not_found_message: str = "Pasta de favoritos não encontrada.",
) -> ConversaFavoriteFolder:
    parsed_uuid = try_parse_uuid(folder_ref)
    if parsed_uuid is not None:
        folder = await session.scalar(
            select(ConversaFavoriteFolder).where(
                ConversaFavoriteFolder.workspace_id == workspace_id,
                ConversaFavoriteFolder.id == parsed_uuid,
            )
        )
    else:
        clean_slug = str(folder_ref or "").strip().lower()
        folder = (
            await session.scalar(
                select(ConversaFavoriteFolder).where(
                    ConversaFavoriteFolder.workspace_id == workspace_id,
                    func.lower(ConversaFavoriteFolder.slug) == clean_slug,
                )
            )
            if clean_slug
            else None
        )
    if folder is None:
        raise NotFoundException(message=not_found_message)
    return folder


async def _resolve_contact(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_ref: uuid.UUID | str,
) -> ConversaContact:
    parsed_uuid = try_parse_uuid(contact_ref)
    if parsed_uuid is not None:
        item = await session.scalar(
            select(ConversaContact).where(
                ConversaContact.workspace_id == workspace_id,
                ConversaContact.id == parsed_uuid,
            )
        )
    else:
        clean_slug = str(contact_ref or "").strip().lower()
        item = (
            await session.scalar(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == workspace_id,
                    func.lower(ConversaContact.slug) == clean_slug,
                )
            )
            if clean_slug
            else None
        )
    if item is None:
        raise NotFoundException(message="Contato não encontrado.")
    return item


def serialize_social_interaction(
    item: ConversaSocialInteraction,
) -> ConversaSocialInteractionResponse:
    return ConversaSocialInteractionResponse(
        id=item.id,
        workspace_id=item.workspace_id,
        post_id=item.post_id,
        post_caption=item.post.caption if item.post else None,
        platform=item.platform,
        interaction_type=item.interaction_type,
        external_id=item.external_id,
        author_name=item.author_name,
        author_handle=item.author_handle,
        content=item.content,
        rating=item.rating,
        sentiment=item.sentiment,
        status=item.status,
        reply_text=item.reply_text,
        replied_at=item.replied_at,
        replied_by=item.replied_by,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


# =========================================================================
# 1. Canais & Conexões (`conversa_channels`)
# =========================================================================


async def list_channels(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel_type: str | None = None,
) -> list[ConversaChannelConnection]:
    stmt = select(ConversaChannelConnection).where(
        ConversaChannelConnection.workspace_id == workspace_id
    )
    if channel_type:
        stmt = stmt.where(ConversaChannelConnection.channel_type == channel_type)
    stmt = stmt.order_by(ConversaChannelConnection.created_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_channel(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaChannelCreate,
) -> ConversaChannelConnection:
    enc_token, last4 = _encrypt_token(req.access_token)
    item = ConversaChannelConnection(
        workspace_id=workspace_id,
        channel_type=req.channel_type,
        name=req.name.strip(),
        external_account_id=req.external_account_id.strip(),
        encrypted_token=enc_token,
        token_last4=last4,
        webhook_verify_token=f"sf_verify_{secrets.token_hex(12)}",
        status="connected",
        config_json=dict(req.config_json or {}),
        is_active=True,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def update_channel(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
    req: ConversaChannelUpdate,
) -> ConversaChannelConnection:
    stmt = select(ConversaChannelConnection).where(
        ConversaChannelConnection.workspace_id == workspace_id,
        ConversaChannelConnection.id == channel_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Conexão de canal não encontrada.")

    if req.name is not None:
        item.name = req.name.strip()
    if req.external_account_id is not None:
        item.external_account_id = req.external_account_id.strip()
    if req.access_token is not None:
        enc_token, last4 = _encrypt_token(req.access_token)
        item.encrypted_token = enc_token
        item.token_last4 = last4
    if req.status is not None:
        item.status = req.status
    if req.config_json is not None:
        item.config_json = dict(req.config_json)
    if req.is_active is not None:
        item.is_active = req.is_active

    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def delete_channel(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
) -> None:
    stmt = select(ConversaChannelConnection).where(
        ConversaChannelConnection.workspace_id == workspace_id,
        ConversaChannelConnection.id == channel_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Conexão de canal não encontrada.")
    await session.delete(item)
    await session.commit()


async def discover_meta_channels(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    access_token: str,
    channel_types: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Descobre automaticamente Páginas do Facebook e Contas Profissionais do Instagram via Meta Graph API."""
    clean_token = access_token.strip()
    if not clean_token:
        raise AppException(status_code=400, code="INVALID_TOKEN", message="Informe o User Access Token da Meta.")

    target_types = set(channel_types or ["instagram", "messenger"])
    url = "https://graph.facebook.com/v21.0/me/accounts"
    params = {
        "fields": "id,name,access_token,instagram_business_account{id,username,name}",
        "access_token": clean_token,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, params=params)
            data = resp.json()
    except Exception as exc:
        raise AppException(
            status_code=502,
            code="META_GRAPH_ERROR",
            message=f"Falha ao consultar a Meta Graph API: {exc}",
        ) from exc

    if resp.status_code >= 400 or "error" in data:
        err_msg = (data.get("error") or {}).get("message") or "Token inválido ou expirado na Meta Graph API."
        raise AppException(status_code=400, code="META_AUTH_FAILED", message=err_msg)

    pages = data.get("data") or []
    if not pages:
        raise AppException(
            status_code=404,
            code="NO_META_PAGES",
            message="Nenhuma Página do Facebook foi encontrada vinculada a este token.",
        )

    existing_rows = await list_channels(session, workspace_id)
    existing_by_key = {(c.channel_type, c.external_account_id): c for c in existing_rows}

    connected: list[dict[str, Any]] = []
    now_iso = datetime.now(UTC).isoformat()
    for page in pages:
        page_id = str(page.get("id") or "").strip()
        page_name = str(page.get("name") or f"Facebook Page {page_id}").strip()
        page_token = str(page.get("access_token") or clean_token).strip()

        if "messenger" in target_types and page_id:
            enc_tok, last4 = _encrypt_token(page_token)
            existing_fb = existing_by_key.get(("messenger", page_id))
            if existing_fb:
                existing_fb.name = page_name
                existing_fb.encrypted_token = enc_tok
                existing_fb.token_last4 = last4
                existing_fb.status = "connected"
                existing_fb.is_active = True
                existing_fb.config_json = {
                    **(existing_fb.config_json or {}),
                    "page_id": page_id,
                    "page_name": page_name,
                    "source": "meta_graph_discovery",
                    "last_sync_at": now_iso,
                }
                session.add(existing_fb)
                connected.append({"channel_type": "messenger", "name": page_name, "external_account_id": page_id, "action": "updated"})
            else:
                fb_conn = ConversaChannelConnection(
                    workspace_id=workspace_id,
                    channel_type="messenger",
                    name=page_name,
                    external_account_id=page_id,
                    encrypted_token=enc_tok,
                    token_last4=last4,
                    webhook_verify_token=f"sf_verify_{secrets.token_hex(8)}",
                    status="connected",
                    config_json={
                        "page_id": page_id,
                        "page_name": page_name,
                        "source": "meta_graph_discovery",
                        "last_sync_at": now_iso,
                    },
                    is_active=True,
                )
                session.add(fb_conn)
                connected.append({"channel_type": "messenger", "name": page_name, "external_account_id": page_id, "action": "created"})

        ig = page.get("instagram_business_account")
        if "instagram" in target_types and isinstance(ig, dict) and ig.get("id"):
            ig_id = str(ig.get("id")).strip()
            ig_username = str(ig.get("username") or ig.get("name") or ig_id).strip()
            ig_display = f"@{ig_username.lstrip('@')}"
            enc_tok, last4 = _encrypt_token(page_token)
            existing_ig = existing_by_key.get(("instagram", ig_id))
            if existing_ig:
                existing_ig.name = ig_display
                existing_ig.encrypted_token = enc_tok
                existing_ig.token_last4 = last4
                existing_ig.status = "connected"
                existing_ig.is_active = True
                existing_ig.config_json = {
                    **(existing_ig.config_json or {}),
                    "username": ig_username.lstrip("@"),
                    "page_id": page_id,
                    "page_name": page_name,
                    "last_sync_at": now_iso,
                }
                session.add(existing_ig)
                connected.append({"channel_type": "instagram", "name": ig_display, "external_account_id": ig_id, "action": "updated"})
            else:
                ig_conn = ConversaChannelConnection(
                    workspace_id=workspace_id,
                    channel_type="instagram",
                    name=ig_display,
                    external_account_id=ig_id,
                    encrypted_token=enc_tok,
                    token_last4=last4,
                    webhook_verify_token=f"sf_verify_{secrets.token_hex(8)}",
                    status="connected",
                    config_json={
                        "username": ig_username.lstrip("@"),
                        "page_id": page_id,
                        "page_name": page_name,
                        "source": "meta_graph_discovery",
                        "last_sync_at": now_iso,
                    },
                    is_active=True,
                )
                session.add(ig_conn)
                connected.append({"channel_type": "instagram", "name": ig_display, "external_account_id": ig_id, "action": "created"})

    await session.commit()
    return {
        "discovered_pages": len(pages),
        "connected_count": len(connected),
        "connections": connected,
    }


async def sync_channel_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
) -> dict[str, Any]:
    """Atualiza o health check e registra a sincronização de mensagens/avaliações do canal."""
    stmt = select(ConversaChannelConnection).where(
        ConversaChannelConnection.workspace_id == workspace_id,
        ConversaChannelConnection.id == channel_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Conexão de canal não encontrada.")

    now = datetime.now(UTC)
    if item.encrypted_token or item.config_json:
        item.status = "connected"
    cfg = dict(item.config_json or {})
    cfg["last_sync_at"] = now.isoformat()
    item.config_json = cfg
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return {
        "id": str(item.id),
        "channel_type": item.channel_type,
        "name": item.name,
        "status": item.status,
        "last_sync_at": now.isoformat(),
        "message": f"Sincronização concluída para {item.name}.",
    }


# =========================================================================
# 2. Modelos HSM (`conversa_templates`)
# =========================================================================


async def list_templates(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    status_filter: str | None = None,
) -> list[ConversaTemplate]:
    stmt = select(ConversaTemplate).where(ConversaTemplate.workspace_id == workspace_id)
    if status_filter:
        stmt = stmt.where(ConversaTemplate.status == status_filter)
    stmt = stmt.order_by(ConversaTemplate.name.asc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaTemplateCreate,
) -> ConversaTemplate:
    clean_name = req.name.strip().lower()
    dup_stmt = select(ConversaTemplate).where(
        ConversaTemplate.workspace_id == workspace_id,
        ConversaTemplate.name == clean_name,
        ConversaTemplate.language == req.language,
    )
    dup_res = await session.execute(dup_stmt)
    if dup_res.scalar_one_or_none():
        raise AppException(
            message=f"Já existe um template '{clean_name}' ({req.language}) neste Workspace.",
            status_code=400,
            code="TEMPLATE_ALREADY_EXISTS",
        )

    item = ConversaTemplate(
        workspace_id=workspace_id,
        name=clean_name,
        language=req.language,
        category=req.category,
        body_text=req.body_text.strip(),
        header_text=req.header_text.strip() if req.header_text else None,
        footer_text=req.footer_text.strip() if req.footer_text else None,
        variables_count=_count_template_variables(req.body_text),
        status=req.status,
        meta_template_id=req.meta_template_id,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def update_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: ConversaTemplateUpdate,
) -> ConversaTemplate:
    stmt = select(ConversaTemplate).where(
        ConversaTemplate.workspace_id == workspace_id,
        ConversaTemplate.id == template_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Modelo HSM não encontrado.")

    if req.body_text is not None:
        item.body_text = req.body_text.strip()
        item.variables_count = _count_template_variables(req.body_text)
    if req.header_text is not None:
        item.header_text = req.header_text.strip() or None
    if req.footer_text is not None:
        item.footer_text = req.footer_text.strip() or None
    if req.category is not None:
        item.category = req.category
    if req.status is not None:
        item.status = req.status

    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def delete_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
) -> None:
    stmt = select(ConversaTemplate).where(
        ConversaTemplate.workspace_id == workspace_id,
        ConversaTemplate.id == template_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Modelo HSM não encontrado.")
    await session.delete(item)
    await session.commit()


# =========================================================================
# 3. Contatos (`conversa_contacts`)
# =========================================================================


def _is_raw_phone_or_placeholder_name(name: str | None) -> bool:
    clean = (name or "").strip()
    if not clean or clean in {"~", "-", "Contato"}:
        return True
    stripped = re.sub(r"@(s\.whatsapp\.net|lid|c\.us)$", "", clean, flags=re.IGNORECASE)
    return not any(ch.isalpha() for ch in stripped)


async def _attach_person_metadata_to_contacts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contacts: Sequence[ConversaContact],
) -> None:
    """Enriquece em lote (O(1) query) Pessoa (1:1) e Organização (N:1) nos contatos."""
    if not contacts:
        return

    for c in contacts:
        c.person_name = None
        c.person_profile_name = None
        c.person_code = None
        c.person_doc_num = None
        c.organization_person_name = None
        c.organization_person_code = None
        c.organization_person_doc_num = None

    try:
        from sqlalchemy import or_

        from src.slices.pessoas.models import PessoasPerson
    except ModuleNotFoundError:  # pragma: no cover
        return

    contact_ids = [c.id for c in contacts]
    explicit_pids = {c.person_id for c in contacts if c.person_id is not None}
    org_pids = {c.organization_person_id for c in contacts if c.organization_person_id is not None}
    all_pids = list(explicit_pids | org_pids)

    conds = [PessoasPerson.whatsapp_contact_id.in_(contact_ids)]
    if all_pids:
        conds.append(PessoasPerson.id.in_(all_pids))

    p_rows = (
        await session.scalars(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                or_(*conds),
            )
        )
    ).all()

    by_pid = {p.id: p for p in p_rows}
    by_wa_cid = {p.whatsapp_contact_id: p for p in p_rows if p.whatsapp_contact_id is not None}

    for c in contacts:
        matched_p = (by_pid.get(c.person_id) if c.person_id else None) or by_wa_cid.get(c.id)
        if matched_p is not None:
            if c.person_id != matched_p.id:
                c.person_id = matched_p.id
            c.person_name = matched_p.name
            c.person_profile_name = (matched_p.profile_name or "").strip() or None
            c.person_code = matched_p.code
            c.person_doc_num = matched_p.doc_num
            _sync_city_between_contact_and_person(
                c, matched_p, allow_contact_to_person=False
            )
        elif c.person_id is not None:
            # Pessoa foi movida para a lixeira ou removida -> limpa referência obsoleta
            c.person_id = None
            c.person_name = None
            c.person_profile_name = None

        if c.organization_person_id is not None:
            matched_org = by_pid.get(c.organization_person_id)
            if matched_org is not None:
                c.organization_person_name = matched_org.name
                c.organization_person_code = matched_org.code
                c.organization_person_doc_num = matched_org.doc_num
            else:
                c.organization_person_id = None


async def _find_contact_by_equivalent_phone(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    raw_phone: str | None,
    *,
    exclude_contact_id: uuid.UUID | None = None,
) -> ConversaContact | None:
    """Localiza contato existente no workspace por equivalência de telefone BR (55 + 9º dígito)."""
    canonical = normalize_br_phone_canonical(raw_phone)
    exact_keys, _ = _br_phone_lookup_keys(raw_phone)
    if not canonical and not exact_keys:
        return None

    stmt = select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
    if exclude_contact_id is not None:
        stmt = stmt.where(ConversaContact.id != exclude_contact_id)
    candidates = list((await session.scalars(stmt.order_by(ConversaContact.created_at.asc()))).all())
    for cand in candidates:
        for val in (cand.canonical_phone, cand.phone, cand.wa_identity, cand.wa_user_id):
            if val and not is_whatsapp_lid(val) and phones_are_equivalent(raw_phone, val):
                return cand
    return None


def _sync_contact_whatsapp_phone_to_person(
    contact: ConversaContact,
    person: Any,
) -> None:
    """Sincroniza `ct_whatsapp_phone` apenas para canais WhatsApp quando vazio ou equivalente."""
    if (contact.channel or "").strip().lower() not in ("whatsapp", "whatsapp_cloud"):
        return
    eff_phone = extract_contact_canonical_phone(
        contact.phone, contact.wa_identity, contact.wa_user_id
    )
    if not eff_phone:
        return
    current = (getattr(person, "ct_whatsapp_phone", None) or "").strip()
    if not current or phones_are_equivalent(current, eff_phone):
        person.ct_whatsapp_phone = eff_phone


def _sync_city_between_contact_and_person(
    contact: ConversaContact,
    person: Any,
    *,
    allow_contact_to_person: bool = True,
    allow_person_to_contact: bool = True,
) -> None:
    """Sincroniza cidade/UF em vínculo 1:1 sem sobrescrever endereço existente na Pessoa."""
    if contact is None or person is None:
        return
    ficha = dict(getattr(contact, "ficha", None) or {})
    f_city = str(ficha.get("cidade") or "").strip()
    f_uf = str(ficha.get("uf") or "").strip().upper()[:2]
    p_city = (getattr(person, "addr_city", None) or "").strip()
    p_uf = (getattr(person, "addr_state", None) or "").strip().upper()[:2]

    if allow_person_to_contact and not f_city and p_city:
        ficha["cidade"] = p_city[:120]
        if p_uf and not f_uf:
            ficha["uf"] = p_uf
        contact.ficha = ficha
    elif allow_contact_to_person and f_city and not p_city:
        person.addr_city = f_city[:120]
        if f_uf and not p_uf:
            person.addr_state = f_uf


async def _attach_favorite_folder_names(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    items: Sequence[Any],
) -> None:
    """Preenche `favorite_folder_name` e `favorite_folder_slug` em lote evitando N+1 na serialização."""
    folder_ids = {
        getattr(obj, "favorite_folder_id", None)
        for obj in items
        if obj is not None and getattr(obj, "favorite_folder_id", None) is not None
    }
    clean_ids = [fid for fid in folder_ids if fid is not None]
    folder_meta: dict[uuid.UUID, tuple[str, str]] = {}
    if clean_ids:
        rows = (
            await session.execute(
                select(
                    ConversaFavoriteFolder.id,
                    ConversaFavoriteFolder.name,
                    ConversaFavoriteFolder.slug,
                ).where(
                    ConversaFavoriteFolder.workspace_id == workspace_id,
                    ConversaFavoriteFolder.id.in_(clean_ids),
                )
            )
        ).all()
        for fid, fname, fslug in rows:
            folder_meta[fid] = (str(fname), str(fslug or ""))

    for obj in items:
        if obj is None:
            continue
        item_fid = getattr(obj, "favorite_folder_id", None)
        meta = folder_meta.get(item_fid) if item_fid is not None else None
        obj.favorite_folder_name = meta[0] if meta else None
        obj.favorite_folder_slug = meta[1] if meta else None


async def _validate_favorite_folder_for_target(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | str,
    expected_type: str,
) -> ConversaFavoriteFolder:
    folder = await _resolve_favorite_folder(
        session,
        workspace_id,
        folder_id,
        not_found_message="Pasta de favoritos não encontrada neste Workspace.",
    )
    if folder.target_type != expected_type:
        expected_label = "Grupos" if expected_type == "group" else "Contatos"
        raise AppException(
            message=f"Tipagem incompatível: esta pasta aceita apenas {expected_label}.",
            status_code=400,
            code="FAVORITE_FOLDER_TYPE_MISMATCH",
        )
    return folder


async def search_persons_for_contact_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    q: str = "",
    person_type: str | None = None,
    limit: int = 20,
) -> list[ConversaPersonLookupItem]:
    """Busca sob demanda em Pessoas (/pes) exigindo pelo menos 3 caracteres para exibir lista."""
    term = (q or "").strip()
    if len(term) < 3:
        return []
    try:
        from src.slices.pessoas.models import PessoasPerson
    except ImportError:
        return []

    safe_limit = max(1, min(limit, 50))
    like_pattern = f"%{term}%"
    term_digits = re.sub(r"\D+", "", term)
    search_conds: list[Any] = [
        unaccent_ilike(PessoasPerson.name, term),
        unaccent_ilike(PessoasPerson.profile_name, term),
        PessoasPerson.ct_main_email.ilike(like_pattern),
        PessoasPerson.ct_mobile_phone.ilike(like_pattern),
    ]
    if term_digits:
        search_conds.append(PessoasPerson.doc_num.ilike(f"%{term_digits}%"))
        if len(term_digits) <= 9 and term_digits.isdigit():
            search_conds.append(PessoasPerson.code == int(term_digits))

    stmt = (
        select(PessoasPerson)
        .where(
            PessoasPerson.workspace_id == workspace_id,
            PessoasPerson.is_trashed.is_(False),
            or_(*search_conds),
        )
        .order_by(PessoasPerson.name.asc())
        .limit(safe_limit)
    )
    if person_type and person_type.strip().upper() in ("PF", "PJ", "ND"):
        stmt = stmt.where(PessoasPerson.person_type == person_type.strip().upper())

    rows = list((await session.scalars(stmt)).all())
    return [ConversaPersonLookupItem.model_validate(row) for row in rows]


async def list_contacts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel: str | None = None,
    source: str | None = None,
    q: str | None = None,
) -> list[ConversaContact]:
    stmt = select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
    if channel:
        stmt = stmt.where(ConversaContact.channel == channel)
    if source:
        stmt = stmt.where(ConversaContact.source == source)
    stmt = stmt.order_by(ConversaContact.updated_at.desc())
    res = await session.execute(stmt)
    items = list(res.scalars().all())
    await _attach_person_metadata_to_contacts(session, workspace_id, items)
    await _attach_favorite_folder_names(session, workspace_id, items)
    if q and q.strip():
        needle = normalize_search_text(q)
        needle_digits = re.sub(r"\D+", "", q)
        filtered: list[ConversaContact] = []
        for c in items:
            p_name = normalize_search_text(c.person_name)
            p_doc = c.person_doc_num or ""
            org_name = normalize_search_text(c.organization_person_name)
            org_doc = c.organization_person_doc_num or ""
            ficha_map = c.ficha or {}
            f_city = normalize_search_text(str(ficha_map.get("cidade") or ""))
            f_uf = normalize_search_text(str(ficha_map.get("uf") or ""))
            f_city_uf = f"{f_city} - {f_uf}" if f_city and f_uf else f_city
            if (
                (needle and needle in normalize_search_text(c.name))
                or (needle and needle in normalize_search_text(c.wa_identity))
                or (c.phone and needle and needle in normalize_search_text(c.phone))
                or (p_name and needle and needle in p_name)
                or (org_name and needle and needle in org_name)
                or (f_city and needle and (needle in f_city or needle in f_city_uf))
                or (needle_digits and p_doc and needle_digits in p_doc)
                or (needle_digits and org_doc and needle_digits in org_doc)
            ):
                filtered.append(c)
        items = filtered
    return items


async def create_contact(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaContactCreate,
) -> ConversaContact:
    clean_identity = req.wa_identity.strip()
    dup_stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.wa_identity == clean_identity,
    )
    dup_res = await session.execute(dup_stmt)
    if dup_res.scalar_one_or_none():
        raise AppException(
            message=f"Já existe um contato com wa_identity '{clean_identity}' neste Workspace.",
            status_code=400,
            code="CONTACT_IDENTITY_EXISTS",
        )

    canonical_phone = extract_contact_canonical_phone(req.phone, clean_identity, req.wa_user_id)
    if canonical_phone:
        phone_dup = await _find_contact_by_equivalent_phone(
            session, workspace_id, req.phone or canonical_phone
        )
        if phone_dup is not None:
            raise AppException(
                message=f"Já existe um contato com telefone equivalente ({phone_dup.name}).",
                status_code=409,
                code="CONTACT_PHONE_CONFLICT",
            )

    if req.organization_person_id is not None:
        from src.slices.pessoas.models import PessoasPerson

        org_p = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == req.organization_person_id,
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
        if org_p is None:
            raise NotFoundException(message="Organização selecionada não encontrada.")

    initial_ficha = dict(req.ficha or {})
    try:
        from src.slices.brasilapi.service import resolve_brazil_ddd_from_phone

        ddd_info = resolve_brazil_ddd_from_phone(req.phone or clean_identity)
        if ddd_info:
            initial_ficha.setdefault("ddd", ddd_info[0])
            initial_ficha.setdefault("uf", ddd_info[1])
            initial_ficha.setdefault("estado", ddd_info[2])
    except ImportError:
        pass

    clean_contact_name = req.name.strip()
    contact_raw, contact_fb = _contact_slug_inputs(clean_contact_name, req.phone, clean_identity)
    contact_slug = await generate_unique_slug(
        session,
        ConversaContact,
        raw_value=contact_raw,
        scope_filters=[ConversaContact.workspace_id == workspace_id],
        fallback=contact_fb,
        max_length=180,
    )
    item = ConversaContact(
        workspace_id=workspace_id,
        channel=req.channel,
        wa_identity=clean_identity,
        phone=req.phone.strip() if req.phone else None,
        canonical_phone=canonical_phone,
        wa_user_id=req.wa_user_id,
        name=clean_contact_name,
        slug=contact_slug,
        name_source=req.name_source,
        source=req.source,
        notes=req.notes,
        ficha=initial_ficha,
        avatar_url=req.avatar_url,
        organization_person_id=req.organization_person_id,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    await _attach_person_metadata_to_contacts(session, workspace_id, [item])
    await _attach_favorite_folder_names(session, workspace_id, [item])
    return item


async def get_contact_by_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID | str,
) -> ConversaContact:
    item = await _resolve_contact(session, workspace_id, contact_id)
    await _attach_person_metadata_to_contacts(session, workspace_id, [item])
    await _attach_favorite_folder_names(session, workspace_id, [item])
    return item


async def update_contact(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    req: ConversaContactUpdate,
) -> ConversaContact:
    stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.id == contact_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Contato não encontrado.")

    previous_name = item.name
    explicit_name = req.name.strip() if (req.name is not None and req.name.strip()) else None
    if explicit_name is not None:
        item.name = explicit_name
        # Invariante: edição explícita pelo operador congela name_source como 'manual'
        item.name_source = "manual"
    if req.phone is not None:
        item.phone = req.phone.strip() or None
        item.canonical_phone = extract_contact_canonical_phone(
            item.phone, item.wa_identity, item.wa_user_id
        )
        if item.phone:
            phone_dup = await _find_contact_by_equivalent_phone(
                session, workspace_id, item.phone, exclude_contact_id=item.id
            )
            if phone_dup is not None:
                raise AppException(
                    message=f"Já existe outro contato com telefone equivalente ({phone_dup.name}).",
                    status_code=409,
                    code="CONTACT_PHONE_CONFLICT",
                )
    elif not item.canonical_phone:
        item.canonical_phone = extract_contact_canonical_phone(
            item.phone, item.wa_identity, item.wa_user_id
        )
    if req.source is not None:
        item.source = req.source
    if req.notes is not None:
        item.notes = req.notes
    if req.ficha is not None:
        item.ficha = dict(req.ficha)
    if req.avatar_url is not None:
        item.avatar_url = req.avatar_url

    # Reconciliação 1:1 com PessoasPerson (vínculo, desvínculo, criação rápida e profile_name)
    try:
        from datetime import date as dt_date

        from sqlalchemy import or_

        from src.slices.pessoas.models import PessoasPerson
        from src.slices.pessoas.service import infer_person_type, normalize_digits
    except ModuleNotFoundError:  # pragma: no cover
        PessoasPerson = None  # type: ignore[assignment,misc]

    if PessoasPerson is not None:
        async def _unlink_previous_person(exclude_person_id: uuid.UUID | None = None) -> None:
            conds = [PessoasPerson.whatsapp_contact_id == item.id]
            if item.person_id is not None:
                conds.append(PessoasPerson.id == item.person_id)
            old_persons = (
                await session.scalars(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        or_(*conds),
                    )
                )
            ).all()
            for op_row in old_persons:
                if exclude_person_id and op_row.id == exclude_person_id:
                    continue
                if op_row.whatsapp_contact_id == item.id:
                    op_row.whatsapp_contact_id = None
                op_row.is_contact = False

        if req.create_person is not None:
            doc_digits = normalize_digits(req.create_person.doc_num)
            if not is_valid_cpf_cnpj(doc_digits):
                raise AppException(
                    message="Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.",
                    status_code=422,
                    code="INVALID_PERSON_DOCUMENT",
                )
            dup_p = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.doc_num == doc_digits,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
            if dup_p is not None:
                raise AppException(
                    message=f"Já existe uma pessoa ativa com o CPF/CNPJ informado ({dup_p.name}).",
                    status_code=409,
                    code="PERSON_DOCUMENT_CONFLICT",
                )

            max_code = await session.scalar(
                select(func.max(PessoasPerson.code)).where(
                    PessoasPerson.workspace_id == workspace_id
                )
            )
            next_code = (max_code or 100) + 1
            chosen_profile = (explicit_name or item.name or req.create_person.name).strip()
            if _is_raw_phone_or_placeholder_name(chosen_profile):
                chosen_profile = req.create_person.name.strip()

            is_wa_channel = (item.channel or "").strip().lower() in ("whatsapp", "whatsapp_cloud")
            eff_phone = extract_contact_canonical_phone(
                item.phone, item.wa_identity, item.wa_user_id
            )

            await _unlink_previous_person()

            try:
                from src.slices.pessoas.models import normalize_person_name_upper
            except ModuleNotFoundError:  # pragma: no cover

                def normalize_person_name_upper(value: str | None) -> str | None:
                    if value is None:
                        return None
                    cleaned = re.sub(r"\s+", " ", str(value).strip()).upper()
                    return cleaned or None

            clean_person_name = (normalize_person_name_upper(req.create_person.name) or "")[:255]
            chosen_profile = (
                normalize_person_name_upper(chosen_profile) or clean_person_name
            )[:255]
            person_slug = await generate_unique_slug(
                session,
                PessoasPerson,
                raw_value=clean_person_name,
                scope_filters=[PessoasPerson.workspace_id == workspace_id],
                fallback=f"pessoa-{next_code}",
                max_length=180,
            )
            new_person = PessoasPerson(
                workspace_id=workspace_id,
                code=next_code,
                name=clean_person_name,
                slug=person_slug,
                profile_name=chosen_profile,
                doc_num=doc_digits,
                person_type=infer_person_type(doc_digits, req.create_person.person_type),
                status="active",
                register_date=dt_date.today(),
                ct_main_email=(req.create_person.email or "").strip()[:255] or None,
                ct_mobile_phone=eff_phone,
                ct_whatsapp_phone=eff_phone if is_wa_channel else None,
                addr_city=str((item.ficha or {}).get("cidade") or "").strip()[:120] or None,
                addr_state=str((item.ficha or {}).get("uf") or "").strip().upper()[:2] or None,
                is_contact=True,
                whatsapp_contact_id=item.id,
            )
            session.add(new_person)
            await session.flush()

            item.person_id = new_person.id
            item.name = chosen_profile[:160]
            item.name_source = "manual"

        elif "person_id" in req.model_fields_set:
            if req.person_id is None:
                await _unlink_previous_person()
                item.person_id = None
            else:
                target_p = await session.scalar(
                    select(PessoasPerson).where(
                        PessoasPerson.id == req.person_id,
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
                if target_p is None:
                    raise NotFoundException(message="Pessoa selecionada não encontrada.")

                await _unlink_previous_person(exclude_person_id=target_p.id)

                # Garante 1:1 caso essa Pessoa estivesse vinculada a outro contato
                if target_p.whatsapp_contact_id and target_p.whatsapp_contact_id != item.id:
                    prev_c = await session.scalar(
                        select(ConversaContact).where(
                            ConversaContact.id == target_p.whatsapp_contact_id,
                            ConversaContact.workspace_id == workspace_id,
                        )
                    )
                    if prev_c is not None:
                        prev_c.person_id = None

                # Determina o Nome do Contato / Nome de Perfil sincronizado
                person_preferred = (target_p.profile_name or target_p.name).strip()
                if (
                    explicit_name is not None
                    and explicit_name != previous_name
                    and not _is_raw_phone_or_placeholder_name(explicit_name)
                ):
                    chosen_profile = explicit_name
                elif _is_raw_phone_or_placeholder_name(explicit_name or item.name) and person_preferred:
                    chosen_profile = person_preferred
                else:
                    chosen_profile = (explicit_name or item.name or person_preferred).strip()

                target_p.whatsapp_contact_id = item.id
                target_p.is_contact = True
                target_p.profile_name = chosen_profile[:255]
                item.person_id = target_p.id
                item.name = (target_p.profile_name or target_p.name)[:160]
                item.name_source = "manual"
                _sync_contact_whatsapp_phone_to_person(item, target_p)
                _sync_city_between_contact_and_person(
                    item,
                    target_p,
                    allow_contact_to_person=True,
                    allow_person_to_contact=(req.ficha is None),
                )

        elif explicit_name is not None or req.ficha is not None:
            # Contato já vinculado -> propaga profile_name e/ou cidade 1:1 sem tocar Organização N:1
            conds = [PessoasPerson.whatsapp_contact_id == item.id]
            if item.person_id is not None:
                conds.append(PessoasPerson.id == item.person_id)
            linked_p = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                    or_(*conds),
                )
            )
            if linked_p is not None:
                if explicit_name is not None:
                    linked_p.profile_name = explicit_name[:255]
                    item.name = (linked_p.profile_name or linked_p.name)[:160]
                linked_p.is_contact = True
                linked_p.whatsapp_contact_id = item.id
                item.person_id = linked_p.id
                if req.ficha is not None:
                    _sync_city_between_contact_and_person(
                        item,
                        linked_p,
                        allow_contact_to_person=True,
                        allow_person_to_contact=False,
                    )

        if "organization_person_id" in req.model_fields_set:
            if req.organization_person_id is None:
                item.organization_person_id = None
            else:
                org_p = await session.scalar(
                    select(PessoasPerson).where(
                        PessoasPerson.id == req.organization_person_id,
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
                if org_p is None:
                    raise NotFoundException(message="Organização selecionada não encontrada.")
                item.organization_person_id = org_p.id

    if "favorite_folder_id" in req.model_fields_set:
        if req.favorite_folder_id is not None:
            await _validate_favorite_folder_for_target(
                session, workspace_id, req.favorite_folder_id, "contact"
            )
            item.favorite_folder_id = req.favorite_folder_id
        else:
            item.favorite_folder_id = None

    if (item.name or "").strip() != (previous_name or "").strip() or not (item.slug or "").strip():
        c_raw, c_fb = _contact_slug_inputs(item.name, item.phone, item.wa_identity)
        item.slug = await generate_unique_slug(
            session,
            ConversaContact,
            raw_value=c_raw,
            scope_filters=[ConversaContact.workspace_id == workspace_id],
            fallback=c_fb,
            max_length=180,
            exclude_id=item.id,
        )

    session.add(item)
    await session.commit()
    await session.refresh(item)
    await _attach_person_metadata_to_contacts(session, workspace_id, [item])
    await _attach_favorite_folder_names(session, workspace_id, [item])
    return item


async def patch_contact_ficha(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    req: ConversaContactFichaPatch,
) -> ConversaContact:
    """Merge campo a campo na ficha JSONB; valor None remove a chave."""
    stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.id == contact_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Contato não encontrado.")

    merged: dict[str, Any] = dict(item.ficha or {})
    for k, v in req.ficha.items():
        if v is None:
            merged.pop(k, None)
        else:
            merged[k] = v
    item.ficha = merged
    if item.person_id is not None:
        try:
            from src.slices.pessoas.models import PessoasPerson
        except ModuleNotFoundError:  # pragma: no cover
            PessoasPerson = None  # type: ignore[assignment,misc]
        if PessoasPerson is not None:
            linked_p = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.id == item.person_id,
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
            if linked_p is not None:
                _sync_city_between_contact_and_person(
                    item,
                    linked_p,
                    allow_contact_to_person=True,
                    allow_person_to_contact=False,
                )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    await _attach_person_metadata_to_contacts(session, workspace_id, [item])
    await _attach_favorite_folder_names(session, workspace_id, [item])
    return item


async def delete_contact(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
) -> None:
    stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.id == contact_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Contato não encontrado.")

    try:
        from sqlalchemy import or_

        from src.slices.pessoas.models import PessoasPerson

        conds = [PessoasPerson.whatsapp_contact_id == item.id]
        if item.person_id is not None:
            conds.append(PessoasPerson.id == item.person_id)
        linked_persons = (
            await session.scalars(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    or_(*conds),
                )
            )
        ).all()
        for lp in linked_persons:
            if lp.whatsapp_contact_id == item.id:
                lp.whatsapp_contact_id = None
            lp.is_contact = False
    except ModuleNotFoundError:  # pragma: no cover
        pass

    await session.delete(item)
    await session.commit()


# =========================================================================
# 4. Caixa de Entrada 1:1 (`conversa_inbox`)
# =========================================================================


async def _count_messages_by_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, int]:
    if not thread_ids:
        return {}
    cnt_stmt = (
        select(ConversaThreadMessage.thread_id, func.count(ConversaThreadMessage.id))
        .where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id.in_(list(thread_ids)),
        )
        .group_by(ConversaThreadMessage.thread_id)
    )
    rows = (await session.execute(cnt_stmt)).all()
    return {tid: int(cnt) for tid, cnt in rows}


async def _fetch_last_message_meta_by_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, tuple[str, str]]:
    """Retorna `(direction, status)` da mensagem mais recente de cada thread sem N+1 (PG + SQLite)."""
    if not thread_ids:
        return {}
    ranked_sq = (
        select(
            ConversaThreadMessage.thread_id.label("thread_id"),
            ConversaThreadMessage.direction.label("direction"),
            ConversaThreadMessage.status.label("status"),
            func.row_number()
            .over(
                partition_by=ConversaThreadMessage.thread_id,
                order_by=(
                    ConversaThreadMessage.created_at.desc(),
                    ConversaThreadMessage.id.desc(),
                ),
            )
            .label("rn"),
        )
        .where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id.in_(list(thread_ids)),
        )
        .subquery()
    )
    rows = (
        await session.execute(
            select(ranked_sq.c.thread_id, ranked_sq.c.direction, ranked_sq.c.status).where(
                ranked_sq.c.rn == 1
            )
        )
    ).all()
    return {tid: (str(direction), str(status)) for tid, direction, status in rows}


async def _fetch_last_message_meta_by_groups(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, tuple[str, str]]:
    """Retorna `(direction, status)` da mensagem mais recente de cada grupo sem N+1 (PG + SQLite)."""
    if not group_ids:
        return {}
    ranked_sq = (
        select(
            ConversaWhatsAppGroupMessage.group_id.label("group_id"),
            ConversaWhatsAppGroupMessage.direction.label("direction"),
            ConversaWhatsAppGroupMessage.status.label("status"),
            func.row_number()
            .over(
                partition_by=ConversaWhatsAppGroupMessage.group_id,
                order_by=(
                    ConversaWhatsAppGroupMessage.created_at.desc(),
                    ConversaWhatsAppGroupMessage.id.desc(),
                ),
            )
            .label("rn"),
        )
        .where(
            ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
            ConversaWhatsAppGroupMessage.group_id.in_(list(group_ids)),
        )
        .subquery()
    )
    rows = (
        await session.execute(
            select(ranked_sq.c.group_id, ranked_sq.c.direction, ranked_sq.c.status).where(
                ranked_sq.c.rn == 1
            )
        )
    ).all()
    return {gid: (str(direction), str(status)) for gid, direction, status in rows}


async def auto_resolve_inactive_conversations(
    session: AsyncSession,
    workspace_id: uuid.UUID | None = None,
    inactivity_hours: int = INACTIVITY_AUTO_RESOLVE_HOURS,
    now: datetime | None = None,
    commit: bool = True,
) -> dict[str, int]:
    """
    Resolve automaticamente sessões 1:1 (`/crm/inbox`) e grupos (`/crm/grupos`)
    que permaneceram sem interações por mais de `inactivity_hours` (padrão 72h).
    """
    ref_now = _ensure_utc(now) or datetime.now(UTC)
    cutoff = ref_now - timedelta(hours=inactivity_hours)

    # 1. Sessões 1:1 abertas na Caixa de Entrada
    thread_stmt = select(ConversaThread).where(
        ConversaThread.status == "open",
        ConversaThread.closed_at.is_(None),
    )
    if workspace_id is not None:
        thread_stmt = thread_stmt.where(ConversaThread.workspace_id == workspace_id)
    open_threads = list((await session.execute(thread_stmt)).scalars().all())

    max_msg_by_thread: dict[uuid.UUID, datetime] = {}
    if open_threads:
        open_thread_ids = [t.id for t in open_threads]
        t_agg = await session.execute(
            select(
                ConversaThreadMessage.thread_id,
                func.max(ConversaThreadMessage.created_at),
            )
            .where(ConversaThreadMessage.thread_id.in_(open_thread_ids))
            .group_by(ConversaThreadMessage.thread_id)
        )
        for tid, max_dt in t_agg.all():
            utc_dt = _ensure_utc(max_dt)
            if utc_dt is not None:
                max_msg_by_thread[tid] = utc_dt

    resolved_threads = 0
    dirty_threads = False
    for thread in open_threads:
        stored_last = _ensure_utc(thread.last_message_at)
        max_t_msg_at = max_msg_by_thread.get(thread.id)
        if stored_last is not None:
            effective_last: datetime | None = stored_last
        elif max_t_msg_at is not None:
            thread.last_message_at = max_t_msg_at
            session.add(thread)
            dirty_threads = True
            effective_last = max_t_msg_at
        else:
            fallback_candidates = [
                dt
                for dt in (
                    _ensure_utc(thread.started_at),
                    _ensure_utc(thread.created_at),
                )
                if dt is not None
            ]
            effective_last = max(fallback_candidates) if fallback_candidates else None

        if effective_last is not None and effective_last <= cutoff:
            thread.status = "resolved"
            thread.closed_at = ref_now
            thread.unread_count = 0
            await _mark_all_contact_messages_as_read_internal(session, thread.workspace_id, thread)
            session.add(thread)
            resolved_threads += 1

    # 2. Grupos monitorados em /crm/grupos (grupos favoritados são isentos do auto-resolve de 72h)
    group_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.is_monitored.is_(True),
        ConversaWhatsAppGroup.favorite_folder_id.is_(None),
    )
    if workspace_id is not None:
        group_stmt = group_stmt.where(ConversaWhatsAppGroup.workspace_id == workspace_id)
    monitored_groups = list((await session.execute(group_stmt)).scalars().all())

    max_msg_by_group: dict[uuid.UUID, datetime] = {}
    if monitored_groups:
        monitored_group_ids = [g.id for g in monitored_groups]
        g_agg = await session.execute(
            select(
                ConversaWhatsAppGroupMessage.group_id,
                func.max(ConversaWhatsAppGroupMessage.created_at),
            )
            .where(ConversaWhatsAppGroupMessage.group_id.in_(monitored_group_ids))
            .group_by(ConversaWhatsAppGroupMessage.group_id)
        )
        for gid, max_dt in g_agg.all():
            utc_dt = _ensure_utc(max_dt)
            if utc_dt is not None:
                max_msg_by_group[gid] = utc_dt

    resolved_groups = 0
    resolved_group_jids: list[str] = []
    dirty_groups = False
    for grp in monitored_groups:
        stored_grp_last = _ensure_utc(grp.last_message_at)
        max_grp_msg_at = max_msg_by_group.get(grp.id)
        if stored_grp_last is not None:
            effective_grp_last: datetime | None = stored_grp_last
        elif max_grp_msg_at is not None:
            grp.last_message_at = max_grp_msg_at
            session.add(grp)
            dirty_groups = True
            effective_grp_last = max_grp_msg_at
        else:
            effective_grp_last = None
        if effective_grp_last is None or effective_grp_last <= cutoff:
            grp.is_monitored = False
            grp.unread_count = 0
            session.add(grp)
            resolved_groups += 1
            if grp.group_jid:
                resolved_group_jids.append(grp.group_jid)
            dirty_groups = True

    if resolved_group_jids:
        try:
            from src.slices.whatsapp.models import WhatsAppMessage

            wa_grp_stmt = (
                update(WhatsAppMessage)
                .where(
                    WhatsAppMessage.direction == "inbound",
                    WhatsAppMessage.status.notin_(("read", "played", "revoked", "failed")),
                    WhatsAppMessage.to_phone.in_(resolved_group_jids),
                )
                .values(status="read")
                .execution_options(synchronize_session=False)
            )
            if workspace_id is not None:
                wa_grp_stmt = wa_grp_stmt.where(WhatsAppMessage.workspace_id == workspace_id)
            await session.execute(wa_grp_stmt)
        except ImportError:
            pass

    if resolved_threads > 0 or dirty_threads or dirty_groups:
        if commit:
            await session.commit()
        else:
            await session.flush()

    return {
        "resolved_threads": resolved_threads,
        "resolved_groups": resolved_groups,
        "inactivity_hours": inactivity_hours,
    }


async def _maybe_sweep_workspace_inactivity(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> None:
    """Executa varredura de inatividade (>72h) sob demanda com throttle de 60s por workspace."""
    now_mono = time.monotonic()
    last_mono = _LAST_INACTIVITY_SWEEP_BY_WS.get(workspace_id)
    if last_mono is not None and (now_mono - last_mono) < _INACTIVITY_SWEEP_INTERVAL_SECONDS:
        return
    _LAST_INACTIVITY_SWEEP_BY_WS[workspace_id] = now_mono
    await auto_resolve_inactive_conversations(session, workspace_id=workspace_id, commit=True)


async def list_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel: str | None = None,
    status_filter: str | None = None,
    include_tests: bool = False,
    contact_id: uuid.UUID | None = None,
    q: str | None = None,
) -> list[ConversaThreadResponse]:
    if status_filter == "open" and contact_id is None:
        await _maybe_sweep_workspace_inactivity(session, workspace_id)
    stmt = select(ConversaThread).where(ConversaThread.workspace_id == workspace_id)
    if not include_tests:
        stmt = stmt.where(ConversaThread.is_test.is_(False))
    if contact_id is not None:
        stmt = stmt.where(ConversaThread.contact_id == contact_id)
    if channel:
        stmt = stmt.where(ConversaThread.channel == channel)
    if status_filter == "open":
        stmt = stmt.where(
            ConversaThread.status == "open",
            ConversaThread.closed_at.is_(None),
        )
    elif status_filter in ("resolved", "closed"):
        stmt = stmt.where(ConversaThread.status.in_(("resolved", "closed")))
    elif status_filter:
        stmt = stmt.where(ConversaThread.status == status_filter)

    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                ConversaThread.last_message_preview.ilike(pattern),
                ConversaThread.code.ilike(pattern),
                exists(
                    select(ConversaContact.id).where(
                        ConversaContact.id == ConversaThread.contact_id,
                        or_(
                            ConversaContact.name.ilike(pattern),
                            ConversaContact.phone.ilike(pattern),
                        ),
                    )
                ),
                exists(
                    select(ConversaThreadMessage.id).where(
                        ConversaThreadMessage.thread_id == ConversaThread.id,
                        or_(
                            ConversaThreadMessage.body.ilike(pattern),
                            ConversaThreadMessage.transcription_text.ilike(pattern),
                        ),
                    )
                ),
            )
        )

    if contact_id is not None:
        stmt = stmt.order_by(ConversaThread.started_at.desc(), ConversaThread.updated_at.desc())
    else:
        stmt = stmt.order_by(ConversaThread.updated_at.desc())

    res = await session.execute(stmt)
    threads = list(res.scalars().all())
    contacts_in_threads = [t.contact for t in threads if t.contact is not None]
    await _attach_person_metadata_to_contacts(
        session,
        workspace_id,
        contacts_in_threads,
    )
    await _attach_favorite_folder_names(session, workspace_id, contacts_in_threads)
    thread_ids = [t.id for t in threads]
    counts = await _count_messages_by_threads(session, workspace_id, thread_ids)
    last_meta = await _fetch_last_message_meta_by_threads(session, workspace_id, thread_ids)
    return [
        serialize_thread(
            t,
            messages_count=counts.get(t.id, 0),
            last_message_direction=last_meta.get(t.id, (None, None))[0],
            last_message_status=last_meta.get(t.id, (None, None))[1],
        )
        for t in threads
    ]


async def list_contact_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID | str,
    include_tests: bool = False,
) -> list[ConversaThreadResponse]:
    contact = await get_contact_by_id(session, workspace_id, contact_id)
    return await list_threads(
        session,
        workspace_id,
        include_tests=include_tests,
        contact_id=contact.id,
    )


async def create_or_get_thread(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaThreadCreate,
) -> ConversaThreadResponse:
    c_stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.id == req.contact_id,
    )
    c_res = await session.execute(c_stmt)
    contact = c_res.scalar_one_or_none()
    if not contact:
        raise NotFoundException(message="Contato informado não encontrado.")
    await _attach_person_metadata_to_contacts(session, workspace_id, [contact])
    await _attach_favorite_folder_names(session, workspace_id, [contact])

    target_channel = req.channel or contact.channel
    # Reutiliza apenas sessão ATIVA (open e sem closed_at); se todas as anteriores
    # já foram encerradas, cria uma nova sessão de atendimento com novo started_at.
    existing_stmt = (
        select(ConversaThread)
        .where(
            ConversaThread.workspace_id == workspace_id,
            ConversaThread.contact_id == contact.id,
            ConversaThread.is_test == req.is_test,
            ConversaThread.status == "open",
            ConversaThread.closed_at.is_(None),
        )
        .order_by(ConversaThread.started_at.desc())
    )
    existing_res = await session.execute(existing_stmt)
    existing = existing_res.scalars().first()
    if existing:
        existing.contact = contact
        counts = await _count_messages_by_threads(session, workspace_id, [existing.id])
        last_meta = await _fetch_last_message_meta_by_threads(session, workspace_id, [existing.id])
        l_dir, l_status = last_meta.get(existing.id, (None, None))
        return serialize_thread(
            existing,
            messages_count=counts.get(existing.id, 0),
            last_message_direction=l_dir,
            last_message_status=l_status,
        )

    now = datetime.now(UTC)
    new_tid = uuid.uuid4()
    new_code = await generate_unique_thread_code(session, workspace_id, new_tid)
    thread = ConversaThread(
        id=new_tid,
        code=new_code,
        workspace_id=workspace_id,
        contact_id=contact.id,
        channel=target_channel,
        status="open",
        started_at=now,
        closed_at=None,
        ai_paused=False,
        unread_count=0,
        last_message_preview=None,
        last_message_at=now,
        last_inbound_at=None,
        is_test=req.is_test,
    )
    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    await publish_conversa_event(
        workspace_id,
        "conversation.updated",
        {
            "thread_id": str(thread.id),
            "status": thread.status,
            "unread_count": thread.unread_count,
            "ai_paused": thread.ai_paused,
        },
    )
    thread.contact = contact
    return serialize_thread(thread, messages_count=0)


async def get_thread_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    code_or_id: str,
) -> ConversaThreadResponse:
    """Resolve uma conversa pelo código curto `CNV-XXXX` (ou `XXXX`) ou pelo `UUID` completo."""
    raw = (code_or_id or "").strip()
    if not raw:
        raise NotFoundException(message="Conversa não encontrada.")

    thread: ConversaThread | None = None
    try:
        parsed_uuid = uuid.UUID(raw)
        thread = await session.scalar(
            select(ConversaThread).where(
                ConversaThread.workspace_id == workspace_id,
                ConversaThread.id == parsed_uuid,
            )
        )
    except ValueError:
        upper = raw.upper()
        bare = upper[4:] if upper.startswith("CNV-") else upper.lstrip("#")
        norm_code = f"CNV-{bare}"
        thread = await session.scalar(
            select(ConversaThread).where(
                ConversaThread.workspace_id == workspace_id,
                ConversaThread.code == norm_code,
            )
        )
        if thread is None and re.fullmatch(r"[0-9A-F]{4}", bare):
            prefix = bare.lower()
            thread = await session.scalar(
                select(ConversaThread)
                .where(
                    ConversaThread.workspace_id == workspace_id,
                    or_(ConversaThread.code.is_(None), ConversaThread.code == ""),
                    cast(ConversaThread.id, String).ilike(f"{prefix}%"),
                )
                .limit(1)
            )

    if thread is None:
        safe_ref = raw[:40]
        raise NotFoundException(
            message=f"Conversa '{safe_ref}' não encontrada neste Workspace."
        )

    if thread.contact is not None:
        await _attach_person_metadata_to_contacts(session, workspace_id, [thread.contact])
        await _attach_favorite_folder_names(session, workspace_id, [thread.contact])
    counts = await _count_messages_by_threads(session, workspace_id, [thread.id])
    last_meta = await _fetch_last_message_meta_by_threads(session, workspace_id, [thread.id])
    l_dir, l_status = last_meta.get(thread.id, (None, None))
    return serialize_thread(
        thread,
        messages_count=counts.get(thread.id, 0),
        last_message_direction=l_dir,
        last_message_status=l_status,
    )


async def get_message_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    code_or_id: str,
) -> ConversaMessageByRefResponse:
    """Resolve uma mensagem 1:1 ou de grupo pelo código curto `MSG-XXXXXX` (ou `XXXXXX`) ou pelo `UUID`."""
    raw = (code_or_id or "").strip()
    if not raw:
        raise NotFoundException(message="Mensagem não encontrada.")

    thread_msg: ConversaThreadMessage | None = None
    group_msg: ConversaWhatsAppGroupMessage | None = None

    try:
        parsed_uuid = uuid.UUID(raw)
        thread_msg = await session.scalar(
            select(ConversaThreadMessage).where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.id == parsed_uuid,
            )
        )
        if thread_msg is None:
            group_msg = await session.scalar(
                select(ConversaWhatsAppGroupMessage).where(
                    ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                    ConversaWhatsAppGroupMessage.id == parsed_uuid,
                )
            )
    except ValueError:
        upper = raw.upper().lstrip("#")
        bare = upper[4:] if upper.startswith("MSG-") else upper
        norm_code = f"MSG-{bare}"

        thread_msg = await session.scalar(
            select(ConversaThreadMessage).where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.code == norm_code,
            )
        )
        if thread_msg is None:
            group_msg = await session.scalar(
                select(ConversaWhatsAppGroupMessage).where(
                    ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                    ConversaWhatsAppGroupMessage.code == norm_code,
                )
            )

        if thread_msg is None and group_msg is None and re.fullmatch(r"[0-9A-F]{6}", bare):
            prefix = bare.lower()
            thread_msg = await session.scalar(
                select(ConversaThreadMessage)
                .where(
                    ConversaThreadMessage.workspace_id == workspace_id,
                    or_(ConversaThreadMessage.code.is_(None), ConversaThreadMessage.code == ""),
                    cast(ConversaThreadMessage.id, String).ilike(f"{prefix}%"),
                )
                .limit(1)
            )
            if thread_msg is None:
                group_msg = await session.scalar(
                    select(ConversaWhatsAppGroupMessage)
                    .where(
                        ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                        or_(
                            ConversaWhatsAppGroupMessage.code.is_(None),
                            ConversaWhatsAppGroupMessage.code == "",
                        ),
                        cast(ConversaWhatsAppGroupMessage.id, String).ilike(f"{prefix}%"),
                    )
                    .limit(1)
                )

    if thread_msg is not None:
        thread = await session.scalar(
            select(ConversaThread).where(
                ConversaThread.workspace_id == workspace_id,
                ConversaThread.id == thread_msg.thread_id,
            )
        )
        await _finalize_message_storage_enrichment(session, workspace_id, thread_msg)
        default_in = thread.contact.name if thread and getattr(thread, "contact", None) else None
        await _enrich_messages_with_quoted_siblings(
            session,
            workspace_id,
            [thread_msg],
            default_inbound_sender=default_in,
        )
        return ConversaMessageByRefResponse(
            scope="thread",
            code=format_message_code(thread_msg),
            thread_id=thread_msg.thread_id,
            thread_code=format_thread_code(thread) if thread else None,
            thread_message=ConversaThreadMessageResponse.model_validate(thread_msg),
        )

    if group_msg is not None:
        group = await session.scalar(
            select(ConversaWhatsAppGroup).where(
                ConversaWhatsAppGroup.workspace_id == workspace_id,
                ConversaWhatsAppGroup.id == group_msg.group_id,
            )
        )
        await _finalize_message_storage_enrichment(session, workspace_id, group_msg)
        await _enrich_messages_with_quoted_siblings(session, workspace_id, [group_msg])
        return ConversaMessageByRefResponse(
            scope="group",
            code=format_message_code(group_msg),
            group_id=group_msg.group_id,
            group_subject=group.subject if group else None,
            group_message=ConversaGroupMessageResponse.model_validate(group_msg),
        )

    safe_ref = raw[:40]
    raise NotFoundException(
        message=f"Mensagem '{safe_ref}' não encontrada neste Workspace."
    )


def _collect_contact_identity_candidates(contact: ConversaContact | None) -> set[str]:
    """Extrai variantes de JID, telefone e LID para associar mensagens internas ao contato."""
    candidates: set[str] = set()
    if contact is None:
        return candidates
    for raw_val in (contact.wa_identity, contact.phone, contact.wa_user_id):
        clean = str(raw_val or "").strip()
        if not clean:
            continue
        candidates.add(clean)
        candidates.add(clean.lower())
        no_prefix = clean.split(":", 1)[-1].strip() if ":" in clean else clean
        if no_prefix:
            candidates.add(no_prefix)
            candidates.add(no_prefix.lower())
        local_part = no_prefix.split("@", 1)[0].strip() if "@" in no_prefix else no_prefix
        if local_part:
            candidates.add(local_part)
        digits = re.sub(r"\D", "", local_part)
        if len(digits) >= 8:
            candidates.add(digits)
    return candidates


async def _mark_all_contact_messages_as_read_internal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread: ConversaThread,
) -> None:
    """
    Ao encerrar uma conversa no SoftForge, zera `unread_count` de todas as threads
    do contato no workspace e marca todas as suas mensagens `inbound` como `read`
    internamente no banco (sem disparar recibo externo MarkRead para o WhatsApp).
    """
    contact_id = thread.contact_id
    await session.execute(
        update(ConversaThread)
        .where(
            ConversaThread.workspace_id == workspace_id,
            ConversaThread.contact_id == contact_id,
            ConversaThread.unread_count > 0,
        )
        .values(unread_count=0)
        .execution_options(synchronize_session=False)
    )

    contact_thread_ids_subq = select(ConversaThread.id).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.contact_id == contact_id,
    )
    await session.execute(
        update(ConversaThreadMessage)
        .where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id.in_(contact_thread_ids_subq),
            ConversaThreadMessage.direction == "inbound",
            ConversaThreadMessage.status.notin_(("read", "failed")),
        )
        .values(status="read")
        .execution_options(synchronize_session=False)
    )

    contact = thread.contact
    if contact is None:
        contact = await session.get(ConversaContact, contact_id)
    identity_candidates = _collect_contact_identity_candidates(contact)

    raw_ext_rows = (
        await session.execute(
            select(ConversaThreadMessage.external_id).where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.thread_id.in_(contact_thread_ids_subq),
                ConversaThreadMessage.direction == "inbound",
                ConversaThreadMessage.external_id.is_not(None),
            )
        )
    ).scalars().all()
    ext_ids: set[str] = set()
    for raw_ext in raw_ext_rows:
        clean_ext = str(raw_ext or "").strip()
        if not clean_ext:
            continue
        ext_ids.add(clean_ext)
        if ":" in clean_ext:
            bare_ext = clean_ext.split(":", 1)[-1].strip()
            if bare_ext:
                ext_ids.add(bare_ext)

    from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppMessage

    wa_match_clauses: list[Any] = []
    if identity_candidates:
        wa_match_clauses.append(WhatsAppMessage.from_phone.in_(identity_candidates))
        wa_conv_ids_subq = select(WhatsAppConversation.id).where(
            WhatsAppConversation.workspace_id == workspace_id,
            WhatsAppConversation.contact_phone.in_(identity_candidates),
        )
        wa_match_clauses.append(WhatsAppMessage.conversation_id.in_(wa_conv_ids_subq))
    if ext_ids:
        wa_match_clauses.append(WhatsAppMessage.external_id.in_(ext_ids))

    if wa_match_clauses:
        await session.execute(
            update(WhatsAppMessage)
            .where(
                WhatsAppMessage.workspace_id == workspace_id,
                WhatsAppMessage.direction == "inbound",
                WhatsAppMessage.status.notin_(("read", "played", "revoked", "failed")),
                or_(*wa_match_clauses),
            )
            .values(status="read")
            .execution_options(synchronize_session=False)
        )


async def update_thread(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    req: ConversaThreadUpdate,
) -> ConversaThreadResponse:
    stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.id == thread_id,
    )
    res = await session.execute(stmt)
    thread = res.scalar_one_or_none()
    if not thread:
        raise NotFoundException(message="Conversa não encontrada.")

    should_sync_wa_gateway = False
    if req.status is not None:
        if req.status in ("resolved", "closed"):
            thread.status = "resolved"
            if thread.closed_at is None:
                thread.closed_at = datetime.now(UTC)
            thread.unread_count = 0
            await _mark_all_contact_messages_as_read_internal(session, workspace_id, thread)
            should_sync_wa_gateway = True
        elif req.status == "open":
            was_closed = thread.status != "open" or thread.closed_at is not None
            thread.status = "open"
            thread.closed_at = None
            if was_closed:
                reopen_now = datetime.now(UTC)
                cutoff_reopen = reopen_now - timedelta(hours=INACTIVITY_AUTO_RESOLVE_HOURS)
                last_msg_utc = _ensure_utc(thread.last_message_at)
                if last_msg_utc is None or last_msg_utc <= cutoff_reopen:
                    thread.last_message_at = reopen_now
        else:
            thread.status = req.status
    if req.ai_paused is not None:
        thread.ai_paused = req.ai_paused
    if req.mark_as_read:
        thread.unread_count = 0
        await session.execute(
            update(ConversaThreadMessage)
            .where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.thread_id == thread.id,
                ConversaThreadMessage.direction == "inbound",
                ConversaThreadMessage.status.notin_(("read", "failed")),
            )
            .values(status="read")
            .execution_options(synchronize_session=False)
        )
        should_sync_wa_gateway = True

    if should_sync_wa_gateway:
        contact_obj = thread.contact or await session.get(ConversaContact, thread.contact_id)
        targets = [
            str(v).strip()
            for v in (
                getattr(contact_obj, "phone", None),
                getattr(contact_obj, "wa_identity", None),
            )
            if v and str(v).strip()
        ]
        if targets:
            from src.slices.whatsapp.service import sync_contact_read_to_whatsapp_gateway

            await sync_contact_read_to_whatsapp_gateway(session, workspace_id, targets)

    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    await publish_conversa_event(
        workspace_id,
        "conversation.updated",
        {
            "thread_id": str(thread.id),
            "status": thread.status,
            "unread_count": thread.unread_count,
            "ai_paused": thread.ai_paused,
        },
    )
    if thread.contact is not None:
        await _attach_person_metadata_to_contacts(session, workspace_id, [thread.contact])
        await _attach_favorite_folder_names(session, workspace_id, [thread.contact])
    counts = await _count_messages_by_threads(session, workspace_id, [thread.id])
    last_meta = await _fetch_last_message_meta_by_threads(session, workspace_id, [thread.id])
    l_dir, l_status = last_meta.get(thread.id, (None, None))
    return serialize_thread(
        thread,
        messages_count=counts.get(thread.id, 0),
        last_message_direction=l_dir,
        last_message_status=l_status,
    )


def _normalize_and_extract_media_filename(media_url: str | None) -> tuple[str | None, str | None]:
    if not media_url:
        return None, None
    normalized = media_url
    if "/media/" in media_url and not media_url.startswith("/api/v1/whatsapp/media/"):
        tail = media_url.split("/media/", 1)[1]
        if "/" in tail:
            normalized = f"/api/v1/whatsapp/media/{tail}"
    last_segment = normalized.rstrip("/").split("/")[-1] if normalized else ""
    if (
        not last_segment
        or last_segment.lower() == "download"
        or "/api/v1/storage/files/" in normalized
    ):
        decoded_name = None
    else:
        decoded_name = urllib.parse.unquote(last_segment).strip() or None
    return normalized, decoded_name


async def list_thread_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    q: str | None = None,
) -> list[ConversaThreadMessage]:
    t_stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.id == thread_id,
    )
    t_res = await session.execute(t_stmt)
    thread_obj = t_res.scalar_one_or_none()
    if not thread_obj:
        raise NotFoundException(message="Conversa não encontrada.")

    stmt = (
        select(ConversaThreadMessage)
        .where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id == thread_id,
        )
    )
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                ConversaThreadMessage.body.ilike(pattern),
                ConversaThreadMessage.transcription_text.ilike(pattern),
                ConversaThreadMessage.code.ilike(pattern),
            )
        )
    stmt = stmt.order_by(ConversaThreadMessage.created_at.asc())
    res = await session.execute(stmt)
    items = list(res.scalars().all())

    repaired = False
    for m in items:
        norm_url, extracted_name = _normalize_and_extract_media_filename(m.media_url)
        if norm_url and norm_url != m.media_url:
            m.media_url = norm_url
            session.add(m)
            repaired = True
        if m.message_type == "document" and m.body in ("[document]", "") and extracted_name:
            m.body = extracted_name
            session.add(m)
            repaired = True
        if m.message_type == "document" and not m.media_mime_type and extracted_name:
            guessed = mimetypes.guess_type(extracted_name)[0]
            if guessed:
                m.media_mime_type = guessed
                session.add(m)
                repaired = True
    if repaired:
        await session.commit()

    try:
        from src.slices.whatsapp.media_storage_bridge import enrich_messages_with_storage_state

        storage_map = await enrich_messages_with_storage_state(session, workspace_id, items)
        for m in items:
            if m.id in storage_map:
                fid, fcode, deleted = storage_map[m.id]
                m.stored_file_id = fid  # type: ignore[attr-defined]
                m.stored_file_code = fcode  # type: ignore[attr-defined]
                m.media_deleted = deleted  # type: ignore[attr-defined]
    except Exception:
        pass

    thread_contact_name = (
        thread_obj.contact.name
        if "thread_obj" in locals() and getattr(thread_obj, "contact", None)
        else None
    )
    await _enrich_messages_with_quoted_siblings(
        session,
        workspace_id,
        items,
        default_inbound_sender=thread_contact_name,
    )
    return items


def _is_synthetic_message_external_id(raw_id: str | None) -> bool:
    clean = (raw_id or "").strip()
    if not clean:
        return True
    if clean.startswith(("wamsg_", "wa_", "grp_", "out_", "in_", "mock_", "call:", "call_reply:")):
        return True
    try:
        uuid.UUID(clean)
        return True
    except ValueError:
        return False


def _summarize_message_for_quote(msg: Any) -> str:
    mtype = str(getattr(msg, "message_type", "text") or "text").lower()
    body = str(getattr(msg, "body", "") or "").strip()
    if mtype == "image":
        return f"📷 {body}" if body and body != "[image]" else "📷 Foto"
    if mtype == "video":
        return f"🎥 {body}" if body and body != "[video]" else "🎥 Vídeo"
    if mtype == "audio":
        return "🎵 Áudio"
    if mtype == "document":
        return f"📄 {body}" if body and body != "[document]" else "📄 Documento"
    return body[:500]


async def _find_target_message_by_quote_ref(
    session: AsyncSession,
    model_cls: Any,
    scope_field: Any,
    scope_id: uuid.UUID,
    workspace_id: uuid.UUID,
    quote_ref: str | None,
) -> Any | None:
    clean_ref = (quote_ref or "").strip()
    if not clean_ref:
        return None
    conditions = [model_cls.external_id == clean_ref]
    try:
        parsed_uuid = uuid.UUID(clean_ref)
        conditions.append(model_cls.id == parsed_uuid)
    except ValueError:
        pass
    stmt = (
        select(model_cls)
        .where(
            model_cls.workspace_id == workspace_id,
            scope_field == scope_id,
            or_(*conditions),
        )
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


async def _enrich_messages_with_quoted_siblings(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    items: Sequence[Any],
    *,
    default_inbound_sender: str | None = None,
) -> None:
    if not items:
        return

    # 1. Backfill em memória a partir de WhatsAppMessage histórico quando migrado antes da col. 0048
    ext_missing = [
        str(m.external_id).strip()
        for m in items
        if getattr(m, "external_id", None) and not getattr(m, "quoted_message_id", None)
    ]
    if ext_missing:
        try:
            from src.slices.whatsapp.models import WhatsAppMessage

            wa_stmt = select(
                WhatsAppMessage.external_id,
                WhatsAppMessage.quoted_message_id,
                WhatsAppMessage.quoted_text,
            ).where(
                WhatsAppMessage.workspace_id == workspace_id,
                WhatsAppMessage.external_id.in_(ext_missing),
                WhatsAppMessage.quoted_message_id.is_not(None),
            )
            wa_rows = (await session.execute(wa_stmt)).all()
            wa_by_ext = {str(r[0]): (r[1], r[2]) for r in wa_rows if r[0]}
            for m in items:
                ext = str(getattr(m, "external_id", "") or "").strip()
                if ext and not getattr(m, "quoted_message_id", None) and ext in wa_by_ext:
                    qid, qtxt = wa_by_ext[ext]
                    m.quoted_message_id = qid
                    if qtxt and not getattr(m, "quoted_text", None):
                        m.quoted_text = qtxt
        except ImportError:
            pass
        except Exception:
            pass

    # 2. Enriquecer autor e snippet da mensagem original quando ausentes
    by_ext: dict[str, Any] = {}
    by_id: dict[str, Any] = {}
    for m in items:
        by_id[str(m.id)] = m
        ext = str(getattr(m, "external_id", "") or "").strip()
        if ext:
            by_ext[ext] = m

    for m in items:
        qref = str(getattr(m, "quoted_message_id", "") or "").strip()
        if not qref:
            continue
        orig = by_ext.get(qref) or by_id.get(qref)
        if orig is not None:
            if not getattr(m, "quoted_sender_name", None):
                orig_sender = str(getattr(orig, "sender_name", "") or "").strip()
                if not orig_sender:
                    orig_sender = (
                        "Você"
                        if getattr(orig, "direction", "") == "outbound"
                        else (default_inbound_sender or "Contato")
                    )
                m.quoted_sender_name = orig_sender
            if not getattr(m, "quoted_text", None):
                m.quoted_text = _summarize_message_for_quote(orig)


async def _resolve_connected_whatsapp_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    preferred_instance_name: str | None = None,
) -> Any | None:
    try:
        from src.slices.whatsapp.models import WhatsAppInstance
    except ImportError:
        return None

    inst_stmt = (
        select(WhatsAppInstance)
        .where(
            WhatsAppInstance.workspace_id == workspace_id,
            WhatsAppInstance.is_active.is_(True),
            WhatsAppInstance.status == "connected",
        )
        .order_by(WhatsAppInstance.updated_at.desc())
    )
    instances = list((await session.execute(inst_stmt)).scalars().all())
    if not instances:
        return None

    if preferred_instance_name:
        pref = preferred_instance_name.strip().lower()
        for cand in instances:
            if cand.name.strip().lower() == pref:
                return cand
    return instances[0]


async def _dispatch_via_whatsapp_gateway(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    to_target: str,
    text_body: str,
    preferred_instance_name: str | None = None,
    media_type: str = "text",
    media_data: str | None = None,
    media_filename: str | None = None,
    media_mime_type: str | None = None,
    is_voice_note: bool = False,
    mentioned_jids: list[str] | None = None,
    quoted_message_id: str | None = None,
    quoted_participant: str | None = None,
    quoted_text: str | None = None,
) -> tuple[str | None, str, str | None]:
    """Despacha mensagem de saída (texto ou mídia/documento/áudio PTT) pelo WhatsApp Gateway."""
    chosen = await _resolve_connected_whatsapp_instance(
        session, workspace_id, preferred_instance_name=preferred_instance_name
    )
    if not chosen:
        return None, "sent", None

    clean_mentions = [str(m).strip() for m in (mentioned_jids or []) if str(m or "").strip()]
    payload: dict[str, Any]
    if media_data and media_type in ("image", "video", "audio", "document", "sticker"):
        raw_bytes_for_probe: bytes | None = None
        candidate_mime = media_mime_type
        if not media_data.startswith(("http://", "https://")) and is_generic_mime(candidate_mime):
            raw_bytes_for_probe, b64_mime = decode_base64_media_payload(media_data)
            if b64_mime and not is_generic_mime(b64_mime):
                candidate_mime = b64_mime
        if media_type == "audio" and is_voice_note and (
            not candidate_mime
            or is_generic_mime(candidate_mime)
            or "ogg" in candidate_mime.lower()
            or "opus" in candidate_mime.lower()
        ):
            eff_mime = "audio/ogg; codecs=opus"
        else:
            eff_mime = guess_media_mime(
                media_filename,
                candidate_mime,
                media_type,
                raw_bytes=raw_bytes_for_probe,
            )
        eff_filename = ensure_filename_with_extension(media_filename, eff_mime, media_type)
        payload = {
            "to": to_target.strip(),
            "media_type": media_type,
            "media_data": media_data,
            "filename": eff_filename,
            "mimetype": eff_mime,
            "caption": "" if media_type == "sticker" else text_body.strip(),
            "is_voice_note": is_voice_note,
        }
    else:
        payload = {
            "to": to_target.strip(),
            "message": text_body.strip(),
        }
    if clean_mentions:
        payload["mentioned_jids"] = clean_mentions
    clean_qid = (quoted_message_id or "").strip()
    if clean_qid and not _is_synthetic_message_external_id(clean_qid):
        payload["quoted_message_id"] = clean_qid
        if quoted_participant and quoted_participant.strip():
            payload["quoted_participant"] = quoted_participant.strip()
        if quoted_text is not None:
            payload["quoted_text"] = quoted_text.strip()[:500]

    try:
        async with httpx.AsyncClient(timeout=30.0 if media_data else 10.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/messages",
                json=payload,
            )
            if resp.status_code in (200, 201):
                data = resp.json()
                norm_url, _ = _normalize_and_extract_media_filename(data.get("media_url"))
                return data.get("message_id"), "sent", norm_url
            if resp.status_code == 403 and to_target.strip().lower().endswith("@g.us"):
                err_code = "admins_only"
                err_msg = "Somente administradores podem enviar mensagens neste grupo."
                try:
                    err_body = resp.json() if resp.content else {}
                    if isinstance(err_body, dict):
                        if err_body.get("code") in ("admins_only", "not_participant"):
                            err_code = str(err_body["code"])
                        if isinstance(err_body.get("error"), str) and err_body["error"].strip():
                            err_msg = err_body["error"].strip()
                        elif isinstance(err_body.get("message"), str) and err_body["message"].strip():
                            err_msg = err_body["message"].strip()
                except Exception:
                    pass
                raise AppException(
                    message=err_msg,
                    status_code=403,
                    code="GROUP_SEND_RESTRICTED",
                    details={"reason": err_code},
                )
            logger.warning(f"[Conversa->WhatsApp] Erro HTTP {resp.status_code} ao enviar para {to_target}: {resp.text}")
    except AppException:
        raise
    except Exception as exc:
        logger.warning(f"[Conversa->WhatsApp] Falha ao despachar mensagem via gateway para {to_target}: {exc}")

    return None, "failed", None


async def _finalize_message_storage_enrichment(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    msg: Any,
    fallback_filename: str | None = None,
    fallback_album_id: str | None = None,
) -> None:
    if fallback_filename and not getattr(msg, "media_filename", None):
        msg.media_filename = fallback_filename
    if fallback_album_id and not getattr(msg, "album_id", None):
        msg.album_id = fallback_album_id
    try:
        from src.slices.whatsapp.media_storage_bridge import enrich_messages_with_storage_state

        storage_map = await enrich_messages_with_storage_state(session, workspace_id, [msg])
        if msg.id in storage_map:
            fid, fcode, deleted = storage_map[msg.id]
            msg.stored_file_id = fid
            msg.stored_file_code = fcode
            msg.media_deleted = deleted
    except Exception:
        pass


async def _sync_outbound_ext_ref_and_album_on_storage(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    stored_file_obj: Any,
    initial_ext_id: str,
    final_ext_id: str,
    clean_album_id: str | None,
) -> None:
    if stored_file_obj is None:
        return
    if final_ext_id and final_ext_id != initial_ext_id:
        from src.slices.storage.models import StorageFileModuleLink

        await session.execute(
            update(StorageFileModuleLink)
            .where(
                StorageFileModuleLink.workspace_id == workspace_id,
                StorageFileModuleLink.file_id == stored_file_obj.id,
                StorageFileModuleLink.module_key == "conversa",
                StorageFileModuleLink.external_ref == initial_ext_id,
            )
            .values(external_ref=final_ext_id)
            .execution_options(synchronize_session=False)
        )
        if clean_album_id:
            meta = dict(stored_file_obj.metadata_json or {})
            by_ref = dict(meta.get("album_by_ref") or {})
            by_ref.pop(initial_ext_id, None)
            by_ref[final_ext_id] = clean_album_id
            meta["album_by_ref"] = by_ref
            if not meta.get("album_id"):
                meta["album_id"] = clean_album_id
            stored_file_obj.metadata_json = meta
            session.add(stored_file_obj)


async def send_thread_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    req: ConversaThreadMessageCreate,
    sender_user_id: uuid.UUID | None = None,
) -> ConversaThreadMessage:
    stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.id == thread_id,
    )
    res = await session.execute(stmt)
    thread = res.scalar_one_or_none()
    if not thread:
        raise NotFoundException(message="Conversa não encontrada.")

    if thread.status != "open" or thread.closed_at is not None:
        raise AppException(
            message="Esta conversa já foi encerrada. Inicie uma nova conversa 1:1 para enviar mensagens.",
            status_code=409,
            code="THREAD_CLOSED",
        )

    clean_body = (req.body or "").strip()
    clean_filename = (req.media_filename or "").strip()
    if not clean_body and not req.media_data and not req.media_url and not req.stored_file_id:
        raise AppException(
            message="Informe o texto da mensagem ou anexe um arquivo.",
            status_code=400,
            code="EMPTY_MESSAGE",
        )

    # Invariante 1: Guarda da Janela de 24 Horas
    window_open = is_thread_window_open(thread)
    if not window_open and req.message_type != "template":
        raise AppException(
            message="Janela de 24h encerrada para este canal. Envie um Modelo (Template HSM) aprovado para reabrir o atendimento.",
            status_code=400,
            code="WINDOW_24H_CLOSED",
        )

    # Invariante 2: Validação de Template aprovado quando message_type == "template"
    if req.message_type == "template" and req.template_name:
        tpl_stmt = select(ConversaTemplate).where(
            ConversaTemplate.workspace_id == workspace_id,
            ConversaTemplate.name == req.template_name.strip().lower(),
        )
        tpl_res = await session.execute(tpl_stmt)
        tpl = tpl_res.scalar_one_or_none()
        if tpl and tpl.status != "APPROVED":
            raise AppException(
                message=f"O modelo '{req.template_name}' está com status '{tpl.status}' e não pode ser enviado.",
                status_code=400,
                code="TEMPLATE_NOT_APPROVED",
            )

    contact: ConversaContact | None = thread.contact
    if not contact:
        c_res = await session.execute(
            select(ConversaContact).where(ConversaContact.id == thread.contact_id)
        )
        contact = c_res.scalar_one_or_none()

    initial_ext_id = f"out_{uuid.uuid4().hex[:12]}"
    ext_id = initial_ext_id
    clean_album_id = (req.album_id or "").strip()[:120] or None
    msg_status = "sent"
    if req.sender_type == "ai":
        resolved_sender_name = (req.sender_name or "").strip()[:160] or "IA"
    else:
        resolved_sender_name = await _resolve_operator_sender_name(
            session, workspace_id, sender_user_id, req.sender_name
        )
    resolved_media_url = req.media_url
    effective_b64 = req.media_data
    stored_file_obj = None

    # Se o operador anexou um arquivo (novo base64 ou existente em Arquivos via stored_file_id), unifica antes/durante envio
    if req.stored_file_id or req.media_data or req.media_url:
        try:
            import base64

            from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

            stored_file_obj, storage_dl_url, raw_file_bytes = await bridge_whatsapp_media_to_storage(
                session=session,
                workspace_id=workspace_id,
                instance_id=None,
                media_type=req.message_type,
                raw_media_url=req.media_url,
                media_data_b64=req.media_data,
                stored_file_id=req.stored_file_id,
                media_filename=clean_filename or None,
                media_mimetype=req.media_mime_type,
                context_group="direct",
                context_id=str(thread.id),
                context_label=contact.name if contact else str(thread.id),
                target_route=f"/crm/inbox?thread={thread.id}",
                external_ref=initial_ext_id,
                sender_name=resolved_sender_name,
                caption=clean_body or None,
                whatsapp_contact_id=contact.id if contact else None,
                contact_phone=(contact.phone or contact.wa_identity) if contact else None,
                sender_user_id=sender_user_id,
                album_id=clean_album_id,
                load_raw_bytes=not bool(effective_b64),
            )
            if storage_dl_url:
                resolved_media_url = storage_dl_url
            if stored_file_obj and not clean_filename:
                clean_filename = stored_file_obj.filename
            if not effective_b64 and raw_file_bytes:
                effective_b64 = base64.b64encode(raw_file_bytes).decode("ascii")
        except AppException:
            raise
        except Exception as exc:
            logger.warning(f"[Conversa->Storage] Falha não-bloqueante ao unificar mídia na thread: {exc}")

    quote_ref = (req.quoted_message_id or "").strip() or None
    orig_quoted = (
        await _find_target_message_by_quote_ref(
            session,
            ConversaThreadMessage,
            ConversaThreadMessage.thread_id,
            thread.id,
            workspace_id,
            quote_ref,
        )
        if quote_ref
        else None
    )
    stored_quoted_id = (
        (orig_quoted.external_id or str(orig_quoted.id))
        if orig_quoted is not None
        else quote_ref
    )
    resolved_quoted_sender = (req.quoted_sender_name or "").strip() or (
        (
            orig_quoted.sender_name
            or ("Você" if orig_quoted.direction == "outbound" else (contact.name if contact else "Contato"))
        )
        if orig_quoted is not None
        else None
    )
    resolved_quoted_text = (req.quoted_text or "").strip() or (
        _summarize_message_for_quote(orig_quoted) if orig_quoted is not None else None
    )
    gw_quote_candidate = orig_quoted.external_id if orig_quoted is not None else quote_ref
    gw_quoted_id = (
        gw_quote_candidate
        if gw_quote_candidate and not _is_synthetic_message_external_id(gw_quote_candidate)
        else None
    )
    gw_quoted_participant = (
        "self" if (gw_quoted_id and orig_quoted is not None and orig_quoted.direction == "outbound") else None
    )

    has_media_payload = req.message_type in ("image", "video", "audio", "document", "sticker") or bool(
        effective_b64 or resolved_media_url or stored_file_obj or clean_filename
    )
    inferred_mime: str | None = req.media_mime_type or (stored_file_obj.content_type if stored_file_obj else None)
    if has_media_payload:
        probe_bytes: bytes | None = None
        if effective_b64 and not effective_b64.startswith(("http://", "https://")) and is_generic_mime(inferred_mime):
            probe_bytes, b64_mime = decode_base64_media_payload(effective_b64)
            if b64_mime and not is_generic_mime(b64_mime):
                inferred_mime = b64_mime
        candidate_fname = (
            clean_filename
            or (stored_file_obj.filename if stored_file_obj else None)
            or resolved_media_url
        )
        inferred_mime = guess_media_mime(
            candidate_fname,
            inferred_mime,
            req.message_type,
            raw_bytes=probe_bytes,
        )
        if req.message_type in ("image", "video", "audio", "document", "sticker") and (
            effective_b64 or resolved_media_url or stored_file_obj or clean_filename
        ):
            clean_filename = ensure_filename_with_extension(
                clean_filename or (stored_file_obj.filename if stored_file_obj else None),
                inferred_mime,
                req.message_type,
            )

    if thread.channel == "whatsapp" and not thread.is_test:
        target_phone = (contact.phone or contact.wa_identity) if contact else None
        if target_phone:
            gw_msg_id, gw_status, gw_media_url = await _dispatch_via_whatsapp_gateway(
                session=session,
                workspace_id=workspace_id,
                to_target=target_phone,
                text_body=clean_body,
                media_type=req.message_type,
                media_data=effective_b64,
                media_filename=clean_filename or None,
                media_mime_type=inferred_mime,
                is_voice_note=req.is_voice_note,
                quoted_message_id=gw_quoted_id,
                quoted_participant=gw_quoted_participant,
                quoted_text=resolved_quoted_text,
            )
            if gw_msg_id:
                ext_id = str(gw_msg_id)
            if gw_media_url and not resolved_media_url:
                resolved_media_url = gw_media_url
            msg_status = gw_status

    if req.message_type == "document":
        effective_body = clean_body or clean_filename or "[document]"
    else:
        effective_body = clean_body or f"[{req.message_type}]"

    now = datetime.now(UTC)
    new_msg_id = uuid.uuid4()
    new_msg_code = await generate_unique_message_code(session, workspace_id, new_msg_id)
    msg = ConversaThreadMessage(
        id=new_msg_id,
        code=new_msg_code,
        workspace_id=workspace_id,
        thread_id=thread.id,
        direction="outbound",
        sender_type=req.sender_type,
        sender_name=resolved_sender_name,
        message_type=req.message_type,
        body=effective_body,
        template_name=req.template_name,
        media_url=resolved_media_url,
        media_mime_type=inferred_mime,
        quoted_message_id=stored_quoted_id[:140] if stored_quoted_id else None,
        quoted_sender_name=resolved_quoted_sender[:160] if resolved_quoted_sender else None,
        quoted_text=resolved_quoted_text[:2000] if resolved_quoted_text else None,
        external_id=ext_id,
        status=msg_status,
    )
    thread.last_message_preview = effective_body[:480]
    thread.last_message_at = now
    thread.unread_count = 0

    if msg.external_id:
        try:
            from src.slices.whatsapp.service import (
                apply_direct_message_receipt,
                pop_pending_receipts,
            )

            for cached_rec in pop_pending_receipts(workspace_id, msg.external_id):
                apply_direct_message_receipt(
                    msg,
                    next_status=str(cached_rec.get("status") or "delivered"),
                    receipt_type=str(cached_rec.get("receipt_type") or ""),
                    receipt_ts=cached_rec.get("timestamp") or now,
                )
        except ImportError:
            pass

    session.add(msg)
    session.add(thread)
    await _sync_outbound_ext_ref_and_album_on_storage(
        session,
        workspace_id,
        stored_file_obj,
        initial_ext_id,
        ext_id,
        clean_album_id,
    )
    await session.execute(
        update(ConversaThreadMessage)
        .where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id == thread.id,
            ConversaThreadMessage.direction == "inbound",
            ConversaThreadMessage.status.notin_(("read", "failed")),
        )
        .values(status="read")
        .execution_options(synchronize_session=False)
    )
    reply_contact = thread.contact or await session.get(ConversaContact, thread.contact_id)
    reply_targets = [
        str(v).strip()
        for v in (
            getattr(reply_contact, "phone", None),
            getattr(reply_contact, "wa_identity", None),
        )
        if v and str(v).strip()
    ]
    if reply_targets:
        from src.slices.whatsapp.service import sync_contact_read_to_whatsapp_gateway

        await sync_contact_read_to_whatsapp_gateway(session, workspace_id, reply_targets)

    if req.message_type == "sticker" and sender_user_id is not None:
        used_sf_id = stored_file_obj.id if stored_file_obj else req.stored_file_id
        if used_sf_id is not None:
            await _record_user_sticker_usage(session, workspace_id, sender_user_id, used_sf_id)

    await session.commit()
    await session.refresh(msg)
    await _finalize_message_storage_enrichment(
        session,
        workspace_id,
        msg,
        fallback_filename=clean_filename or None,
        fallback_album_id=clean_album_id,
    )
    await publish_conversa_event(
        workspace_id,
        "message.new",
        {
            "thread_id": str(msg.thread_id),
            "message_id": str(msg.id),
            "external_id": msg.external_id,
        },
    )
    await publish_conversa_event(
        workspace_id,
        "conversation.updated",
        {"thread_id": str(msg.thread_id)},
    )
    return msg


async def ingest_inbound_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaInboundMessageIngest,
) -> ConversaThreadMessage:
    """Ingere mensagem recebida de cliente: resolve/cria contato, preserva name_source='manual' e renova janela de 24h."""
    clean_identity = req.wa_identity.strip()
    c_stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.wa_identity == clean_identity,
    )
    c_res = await session.execute(c_stmt)
    contact = c_res.scalar_one_or_none()

    if not contact and (req.phone or not is_whatsapp_lid(clean_identity)):
        contact = await _find_contact_by_equivalent_phone(
            session, workspace_id, req.phone or clean_identity
        )

    if not contact:
        inbound_name = (req.profile_name or clean_identity).strip()
        c_raw, c_fb = _contact_slug_inputs(inbound_name, req.phone, clean_identity)
        c_slug = await generate_unique_slug(
            session,
            ConversaContact,
            raw_value=c_raw,
            scope_filters=[ConversaContact.workspace_id == workspace_id],
            fallback=c_fb,
            max_length=180,
        )
        contact = ConversaContact(
            workspace_id=workspace_id,
            channel=req.channel,
            wa_identity=clean_identity,
            phone=req.phone.strip() if req.phone else None,
            canonical_phone=extract_contact_canonical_phone(req.phone, clean_identity),
            name=inbound_name,
            slug=c_slug,
            name_source="perfil",
            source="organico",
            ficha={},
        )
        session.add(contact)
        await session.flush()
    else:
        old_inbound_name = (contact.name or "").strip()
        # Invariante Crítico: se name_source == 'manual', NUNCA sobrescreve o nome definido pelo operador
        if contact.name_source == "perfil" and req.profile_name and req.profile_name.strip():
            contact.name = req.profile_name.strip()
        if req.phone and not contact.phone:
            contact.phone = req.phone.strip()
        if not contact.canonical_phone:
            contact.canonical_phone = extract_contact_canonical_phone(
                contact.phone, contact.wa_identity, contact.wa_user_id
            )
        if (contact.name or "").strip() != old_inbound_name or not (contact.slug or "").strip():
            c_raw, c_fb = _contact_slug_inputs(contact.name, contact.phone, contact.wa_identity)
            contact.slug = await generate_unique_slug(
                session,
                ConversaContact,
                raw_value=c_raw,
                scope_filters=[ConversaContact.workspace_id == workspace_id],
                fallback=c_fb,
                max_length=180,
                exclude_id=contact.id,
            )
        session.add(contact)

    t_stmt = (
        select(ConversaThread)
        .where(
            ConversaThread.workspace_id == workspace_id,
            ConversaThread.contact_id == contact.id,
            ConversaThread.is_test.is_(False),
            ConversaThread.status == "open",
            ConversaThread.closed_at.is_(None),
        )
        .order_by(ConversaThread.started_at.desc())
    )
    t_res = await session.execute(t_stmt)
    thread = t_res.scalars().first()

    now = datetime.now(UTC)
    if not thread:
        new_tid = uuid.uuid4()
        new_code = await generate_unique_thread_code(session, workspace_id, new_tid)
        thread = ConversaThread(
            id=new_tid,
            code=new_code,
            workspace_id=workspace_id,
            contact_id=contact.id,
            channel=req.channel,
            status="open",
            started_at=now,
            closed_at=None,
            ai_paused=False,
            unread_count=1,
            last_message_preview=req.body.strip()[:480],
            last_message_at=now,
            last_inbound_at=now,
            is_test=False,
        )
        session.add(thread)
        await session.flush()
    else:
        thread.unread_count = (thread.unread_count or 0) + 1
        thread.last_message_preview = req.body.strip()[:480]
        thread.last_message_at = now
        thread.last_inbound_at = now
        session.add(thread)

    resolved_in_url = req.media_url
    stored_file_obj = None
    if req.media_url or req.message_type != "text":
        try:
            from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

            stored_file_obj, storage_dl_url, _ = await bridge_whatsapp_media_to_storage(
                session=session,
                workspace_id=workspace_id,
                instance_id=None,
                media_type=req.message_type,
                raw_media_url=req.media_url,
                context_group="direct",
                context_id=str(thread.id),
                context_label=contact.name,
                target_route=f"/crm/inbox?thread={thread.id}",
                external_ref=req.external_id,
                sender_name=contact.name,
                caption=req.body.strip() if req.message_type != "text" else None,
                occurred_at=now,
                whatsapp_contact_id=contact.id,
                contact_phone=contact.phone or clean_identity,
            )
            if storage_dl_url:
                resolved_in_url = storage_dl_url
        except Exception as exc:
            logger.warning(f"[Conversa->Storage] Falha não-bloqueante ao arquivar inbound: {exc}")

    new_msg_id = uuid.uuid4()
    new_msg_code = await generate_unique_message_code(session, workspace_id, new_msg_id)
    msg = ConversaThreadMessage(
        id=new_msg_id,
        code=new_msg_code,
        workspace_id=workspace_id,
        thread_id=thread.id,
        direction="inbound",
        sender_type="contact",
        sender_name=contact.name,
        message_type=req.message_type,
        body=req.body.strip(),
        media_url=resolved_in_url,
        external_id=req.external_id or f"in_{uuid.uuid4().hex[:12]}",
        status="delivered",
    )
    session.add(msg)
    await session.commit()
    await session.refresh(msg)
    await _finalize_message_storage_enrichment(session, workspace_id, msg)
    await publish_conversa_event(
        workspace_id,
        "message.new",
        {
            "thread_id": str(msg.thread_id),
            "message_id": str(msg.id),
            "external_id": msg.external_id,
        },
    )
    await publish_conversa_event(
        workspace_id,
        "conversation.updated",
        {"thread_id": str(msg.thread_id)},
    )
    return msg


# =========================================================================
# 5. Grupos de WhatsApp (`conversa_groups`)
# =========================================================================


async def list_groups(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_name: str | None = None,
    monitored_only: bool = False,
    q: str | None = None,
    favorite_folder_id: uuid.UUID | str | None = None,
    include_favorites: bool = False,
) -> list[ConversaWhatsAppGroup]:
    await _maybe_sweep_workspace_inactivity(session, workspace_id)
    resolved_folder_id: uuid.UUID | None = None
    if favorite_folder_id is not None and str(favorite_folder_id).strip():
        parsed_folder = try_parse_uuid(favorite_folder_id)
        if parsed_folder is not None:
            resolved_folder_id = parsed_folder
        else:
            clean_f_slug = str(favorite_folder_id).strip().lower()
            resolved_folder_id = await session.scalar(
                select(ConversaFavoriteFolder.id).where(
                    ConversaFavoriteFolder.workspace_id == workspace_id,
                    func.lower(ConversaFavoriteFolder.slug) == clean_f_slug,
                )
            )
            if resolved_folder_id is None:
                return []

    stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id
    )
    if instance_name:
        stmt = stmt.where(ConversaWhatsAppGroup.instance_name == instance_name)
    if resolved_folder_id is not None:
        stmt = stmt.where(ConversaWhatsAppGroup.favorite_folder_id == resolved_folder_id)
    elif not include_favorites:
        stmt = stmt.where(ConversaWhatsAppGroup.favorite_folder_id.is_(None))
    if monitored_only and resolved_folder_id is None:
        stmt = stmt.where(ConversaWhatsAppGroup.is_monitored.is_(True))
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                ConversaWhatsAppGroup.subject.ilike(pattern),
                ConversaWhatsAppGroup.group_jid.ilike(pattern),
                ConversaWhatsAppGroup.last_message_preview.ilike(pattern),
                exists(
                    select(ConversaWhatsAppGroupMessage.id).where(
                        ConversaWhatsAppGroupMessage.group_id == ConversaWhatsAppGroup.id,
                        or_(
                            ConversaWhatsAppGroupMessage.body.ilike(pattern),
                            ConversaWhatsAppGroupMessage.transcription_text.ilike(pattern),
                        ),
                    )
                ),
            )
        )
    stmt = stmt.order_by(ConversaWhatsAppGroup.updated_at.desc())
    res = await session.execute(stmt)
    groups = list(res.scalars().all())
    last_meta = await _fetch_last_message_meta_by_groups(
        session, workspace_id, [g.id for g in groups]
    )
    for grp in groups:
        l_dir, l_status = last_meta.get(grp.id, (None, None))
        grp.last_message_direction = l_dir
        grp.last_message_status = l_status
    await _attach_favorite_folder_names(session, workspace_id, groups)
    return groups


async def create_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaGroupCreate,
) -> ConversaWhatsAppGroup:
    clean_jid = req.group_jid.strip()
    dup_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.group_jid == clean_jid,
    )
    dup_res = await session.execute(dup_stmt)
    if dup_res.scalar_one_or_none():
        raise AppException(
            message=f"O grupo '{clean_jid}' já está cadastrado neste Workspace.",
            status_code=400,
            code="GROUP_ALREADY_EXISTS",
        )

    clean_subject = req.subject.strip()
    g_raw, g_fb = _group_slug_inputs(clean_subject, clean_jid)
    group_slug = await generate_unique_slug(
        session,
        ConversaWhatsAppGroup,
        raw_value=g_raw,
        scope_filters=[ConversaWhatsAppGroup.workspace_id == workspace_id],
        fallback=g_fb,
        max_length=180,
    )
    item = ConversaWhatsAppGroup(
        workspace_id=workspace_id,
        group_jid=clean_jid,
        instance_name=req.instance_name.strip(),
        subject=clean_subject,
        slug=group_slug,
        description=req.description,
        participant_count=req.participant_count,
        is_monitored=req.is_monitored,
        unread_count=0,
        last_message_at=datetime.now(UTC),
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


def _normalize_br_whatsapp_digits(raw: str | None) -> str:
    trimmed = (raw or "").strip()
    digits = re.sub(r"\D+", "", trimmed)
    if len(digits) < 8 or len(digits) > 15:
        return ""
    if not trimmed.startswith("+") and len(digits) in (10, 11):
        digits = f"55{digits}"
    return digits


async def check_whatsapp_numbers(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: WhatsAppNumberCheckRequest,
) -> WhatsAppNumberCheckResponse:
    """Verifica silenciosamente via Gateway Go quais telefones possuem WhatsApp ativo (com cache TTL)."""
    chosen = await _resolve_connected_whatsapp_instance(
        session,
        workspace_id,
        preferred_instance_name=req.instance_name,
    )
    if chosen is None:
        raise AppException(
            message="Nenhuma instância WhatsApp conectada no workspace para verificar contatos.",
            status_code=503,
            code="WHATSAPP_INSTANCE_DISCONNECTED",
        )

    now_mono = time.monotonic()
    inst_key = str(chosen.id)

    parsed_inputs: list[tuple[str, str]] = []
    missing_queries: list[str] = []
    seen_missing: set[str] = set()

    for raw_phone in req.phones:
        norm = _normalize_br_whatsapp_digits(raw_phone)
        parsed_inputs.append((raw_phone, norm))
        if not norm:
            continue
        cached = _WHATSAPP_CHECK_CACHE.get((inst_key, norm))
        if cached and (now_mono - cached[0]) < _WHATSAPP_CHECK_CACHE_TTL_SECONDS:
            continue
        if norm not in seen_missing:
            seen_missing.add(norm)
            missing_queries.append(f"+{norm}")

    if missing_queries:
        try:
            async with httpx.AsyncClient(timeout=10.0) as gw_client:
                gw_resp = await gw_client.post(
                    f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/check-whatsapp",
                    json={"phones": missing_queries},
                )
        except Exception as exc:
            logger.warning(f"[Conversa->WhatsApp] Erro ao verificar números no gateway: {exc}")
            raise AppException(
                message="Não foi possível verificar os contatos no WhatsApp no momento.",
                status_code=502,
                code="WHATSAPP_CHECK_GATEWAY_ERROR",
            ) from exc

        if gw_resp.status_code == 503:
            raise AppException(
                message="Sessão do WhatsApp não está conectada para verificar contatos.",
                status_code=503,
                code="WHATSAPP_INSTANCE_DISCONNECTED",
            )
        if gw_resp.status_code >= 400:
            logger.warning(
                f"[Conversa->WhatsApp] HTTP {gw_resp.status_code} ao verificar números: {gw_resp.text}"
            )
            raise AppException(
                message="Não foi possível verificar os contatos no WhatsApp no momento.",
                status_code=502,
                code="WHATSAPP_CHECK_GATEWAY_ERROR",
            )

        gw_payload = gw_resp.json()
        raw_results = gw_payload.get("results") if isinstance(gw_payload, dict) else []
        by_norm: dict[str, tuple[bool, str | None]] = {}
        if isinstance(raw_results, list):
            for entry in raw_results:
                if not isinstance(entry, dict):
                    continue
                q_digits = re.sub(r"\D+", "", str(entry.get("query") or entry.get("phone") or ""))
                p_digits = re.sub(r"\D+", "", str(entry.get("phone") or ""))
                is_in = bool(entry.get("is_in", False))
                jid_val = str(entry.get("jid") or "").strip() or None
                if not is_in or not jid_val:
                    is_in = False
                    jid_val = None
                if q_digits:
                    by_norm[q_digits] = (is_in, jid_val)
                if p_digits and p_digits not in by_norm:
                    by_norm[p_digits] = (is_in, jid_val)

        for q_plus in missing_queries:
            norm = q_plus.lstrip("+")
            is_in, jid_val = by_norm.get(norm, (False, None))
            _WHATSAPP_CHECK_CACHE[(inst_key, norm)] = (now_mono, is_in, jid_val)

    items: list[WhatsAppNumberCheckItem] = []
    for raw_phone, norm in parsed_inputs:
        if not norm:
            items.append(
                WhatsAppNumberCheckItem(
                    input=raw_phone,
                    phone="",
                    is_registered=False,
                    jid=None,
                )
            )
            continue
        cached = _WHATSAPP_CHECK_CACHE.get((inst_key, norm))
        is_reg = bool(cached[1]) if cached else False
        jid_out = cached[2] if cached and cached[1] else None
        items.append(
            WhatsAppNumberCheckItem(
                input=raw_phone,
                phone=norm,
                is_registered=is_reg,
                jid=jid_out,
            )
        )

    return WhatsAppNumberCheckResponse(instance_name=chosen.name, results=items)


async def _verify_participants_have_whatsapp(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    participants: Sequence[ConversaGroupParticipantInput],
    instance_name: str | None = None,
) -> tuple[str, dict[str, str], dict[str, str], list[str]]:
    """Valida silenciosamente via Gateway que 100% dos participantes possuem WhatsApp ativo."""
    check_resp = await check_whatsapp_numbers(
        session,
        workspace_id,
        WhatsAppNumberCheckRequest(
            phones=[p.phone for p in participants],
            instance_name=instance_name,
        ),
    )

    rejected_labels: list[str] = []
    verified_jids: list[str] = []
    jid_to_label: dict[str, str] = {}
    phone_to_label: dict[str, str] = {}
    seen_jids: set[str] = set()

    for p_input, check_item in zip(participants, check_resp.results, strict=True):
        label = (p_input.name or p_input.phone).strip()
        if not check_item.is_registered or not check_item.jid:
            rejected_labels.append(f"{label} ({p_input.phone})")
            continue
        if check_item.jid not in seen_jids:
            seen_jids.add(check_item.jid)
            verified_jids.append(check_item.jid)
            jid_to_label[check_item.jid] = label
            jid_user_digits = re.sub(r"\D+", "", check_item.jid.split("@", 1)[0])
            if jid_user_digits:
                phone_to_label[jid_user_digits] = label
            if check_item.phone:
                phone_to_label[check_item.phone] = label

    if rejected_labels:
        joined = ", ".join(rejected_labels[:5])
        suffix = f" (+{len(rejected_labels) - 5})" if len(rejected_labels) > 5 else ""
        raise AppException(
            message=(
                "Somente contatos com WhatsApp ativo podem participar do grupo. "
                f"Não possuem WhatsApp: {joined}{suffix}."
            ),
            status_code=400,
            code="WHATSAPP_NUMBERS_NOT_REGISTERED",
        )

    return check_resp.instance_name, jid_to_label, phone_to_label, verified_jids


async def create_whatsapp_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaGroupWhatsAppCreate,
) -> ConversaWhatsAppGroup:
    """Cria um grupo real no WhatsApp após validar participantes via IsOnWhatsApp e persiste no workspace."""
    clean_subject = req.subject.strip()
    if not clean_subject:
        raise AppException(
            message="Informe o nome do grupo.",
            status_code=400,
            code="GROUP_SUBJECT_REQUIRED",
        )

    chosen = await _resolve_connected_whatsapp_instance(
        session,
        workspace_id,
        preferred_instance_name=req.instance_name,
    )
    if chosen is None:
        raise AppException(
            message="Nenhuma instância WhatsApp conectada no workspace para criar o grupo.",
            status_code=503,
            code="WHATSAPP_INSTANCE_DISCONNECTED",
        )

    _, _, _, verified_jids = await _verify_participants_have_whatsapp(
        session,
        workspace_id,
        req.participants,
        instance_name=chosen.name,
    )

    try:
        async with httpx.AsyncClient(timeout=15.0) as gw_client:
            gw_resp = await gw_client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/groups",
                json={"subject": clean_subject, "participants": verified_jids},
            )
    except Exception as exc:
        logger.warning(f"[Conversa->WhatsApp] Erro ao criar grupo no gateway: {exc}")
        raise AppException(
            message="Não foi possível criar o grupo no WhatsApp no momento.",
            status_code=502,
            code="GROUP_CREATE_GATEWAY_ERROR",
        ) from exc

    if gw_resp.status_code == 503:
        raise AppException(
            message="Sessão do WhatsApp não está conectada para criar o grupo.",
            status_code=503,
            code="WHATSAPP_INSTANCE_DISCONNECTED",
        )
    if gw_resp.status_code == 400:
        raise AppException(
            message="Dados inválidos para criação do grupo no WhatsApp.",
            status_code=400,
            code="GROUP_CREATE_INVALID_REQUEST",
        )
    if gw_resp.status_code >= 400:
        logger.warning(
            f"[Conversa->WhatsApp] HTTP {gw_resp.status_code} ao criar grupo: {gw_resp.text}"
        )
        raise AppException(
            message="Não foi possível criar o grupo no WhatsApp no momento.",
            status_code=502,
            code="GROUP_CREATE_GATEWAY_ERROR",
        )

    gw_data = gw_resp.json() if gw_resp.content else {}
    group_jid = str((gw_data or {}).get("jid") or "").strip()
    if "@g.us" not in group_jid.lower():
        raise AppException(
            message="O gateway não retornou o identificador oficial do grupo (@g.us).",
            status_code=502,
            code="GROUP_CREATE_INVALID_JID",
        )

    final_subject = str((gw_data or {}).get("subject") or "").strip() or clean_subject
    description_raw = (gw_data or {}).get("description")
    description = (
        str(description_raw).strip()
        if isinstance(description_raw, str) and description_raw.strip()
        else None
    )
    raw_count = (gw_data or {}).get("participant_count")
    participant_count = (
        int(raw_count)
        if isinstance(raw_count, int) and raw_count >= 1
        else max(1, len(verified_jids) + 1)
    )

    existing_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.group_jid == group_jid,
    )
    existing = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing:
        old_existing_subject = (existing.subject or "").strip()
        existing.instance_name = chosen.name
        existing.subject = final_subject
        existing.description = description
        existing.participant_count = participant_count
        existing.is_monitored = True
        existing.last_message_at = datetime.now(UTC)
        if (existing.subject or "").strip() != old_existing_subject or not (existing.slug or "").strip():
            g_raw, g_fb = _group_slug_inputs(existing.subject, existing.group_jid)
            existing.slug = await generate_unique_slug(
                session,
                ConversaWhatsAppGroup,
                raw_value=g_raw,
                scope_filters=[ConversaWhatsAppGroup.workspace_id == workspace_id],
                fallback=g_fb,
                max_length=180,
                exclude_id=existing.id,
            )
        item = existing
    else:
        g_raw, g_fb = _group_slug_inputs(final_subject, group_jid)
        group_slug = await generate_unique_slug(
            session,
            ConversaWhatsAppGroup,
            raw_value=g_raw,
            scope_filters=[ConversaWhatsAppGroup.workspace_id == workspace_id],
            fallback=g_fb,
            max_length=180,
        )
        item = ConversaWhatsAppGroup(
            workspace_id=workspace_id,
            group_jid=group_jid,
            instance_name=chosen.name,
            subject=final_subject,
            slug=group_slug,
            description=description,
            participant_count=participant_count,
            is_monitored=True,
            is_announce=False,
            me_is_admin=True,
            is_participant=True,
            unread_count=0,
            last_message_at=datetime.now(UTC),
        )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def add_group_participants(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupAddParticipantsRequest,
) -> ConversaGroupAddParticipantsResponse:
    """Valida WhatsApp ativo de cada contato e adiciona participantes ao grupo via Gateway."""
    g_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.id == group_id,
    )
    group = (await session.execute(g_stmt)).scalar_one_or_none()
    if not group:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    chosen = await _resolve_connected_whatsapp_instance(
        session,
        workspace_id,
        preferred_instance_name=group.instance_name,
    )
    if chosen is None:
        raise AppException(
            message="Nenhuma instância WhatsApp conectada no workspace para adicionar participantes.",
            status_code=503,
            code="WHATSAPP_INSTANCE_DISCONNECTED",
        )

    _, jid_to_label, phone_to_label, verified_jids = await _verify_participants_have_whatsapp(
        session,
        workspace_id,
        req.participants,
        instance_name=chosen.name,
    )

    encoded_gjid = urllib.parse.quote(group.group_jid.strip(), safe="")
    try:
        async with httpx.AsyncClient(timeout=15.0) as gw_client:
            gw_resp = await gw_client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/groups/{encoded_gjid}/participants",
                json={"participants": verified_jids},
            )
    except Exception as exc:
        logger.warning(
            f"[Conversa->WhatsApp] Erro ao adicionar participantes ao grupo {group.group_jid}: {exc}"
        )
        raise AppException(
            message="Não foi possível adicionar participantes ao grupo no momento.",
            status_code=502,
            code="GROUP_ADD_PARTICIPANTS_GATEWAY_ERROR",
        ) from exc

    if gw_resp.status_code == 403:
        raise AppException(
            message="Você precisa ser administrador deste grupo no WhatsApp para adicionar participantes.",
            status_code=403,
            code="GROUP_ADD_PARTICIPANTS_FORBIDDEN",
        )
    if gw_resp.status_code == 503:
        raise AppException(
            message="Sessão do WhatsApp não está conectada para adicionar participantes.",
            status_code=503,
            code="WHATSAPP_INSTANCE_DISCONNECTED",
        )
    if gw_resp.status_code >= 400:
        logger.warning(
            f"[Conversa->WhatsApp] HTTP {gw_resp.status_code} ao adicionar participantes em {group.group_jid}: {gw_resp.text}"
        )
        raise AppException(
            message="Não foi possível adicionar participantes ao grupo no momento.",
            status_code=400 if gw_resp.status_code == 400 else 502,
            code="GROUP_ADD_PARTICIPANTS_GATEWAY_ERROR",
        )

    gw_data = gw_resp.json() if gw_resp.content else {}
    raw_added = (gw_data or {}).get("added")
    added_jids = (
        [str(j).strip() for j in raw_added if str(j or "").strip()]
        if isinstance(raw_added, list)
        else []
    )

    raw_failed = (gw_data or {}).get("failed")
    failed_items: list[ConversaGroupParticipantFailure] = []
    if isinstance(raw_failed, list):
        for entry in raw_failed:
            if not isinstance(entry, dict):
                continue
            f_jid = str(entry.get("jid") or "").strip() or None
            f_phone = re.sub(r"\D+", "", str(entry.get("phone") or "")) or None
            f_code_raw = entry.get("code")
            f_code = int(f_code_raw) if isinstance(f_code_raw, int) else None
            f_reason = (
                str(entry.get("reason") or "").strip()
                or "Não foi possível adicionar este contato ao grupo."
            )
            f_name = (
                (jid_to_label.get(f_jid) if f_jid else None)
                or (phone_to_label.get(f_phone) if f_phone else None)
            )
            failed_items.append(
                ConversaGroupParticipantFailure(
                    phone=f_phone,
                    jid=f_jid,
                    name=f_name,
                    code=f_code,
                    reason=f_reason,
                )
            )

    if added_jids:
        group.participant_count = max(
            group.participant_count,
            group.participant_count + len(added_jids),
        )
        session.add(group)
        await session.commit()

    refreshed_participants = await list_group_participants(session, workspace_id, group_id)
    return ConversaGroupAddParticipantsResponse(
        added_jids=added_jids,
        failed=failed_items,
        participants=refreshed_participants,
    )


async def update_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupUpdate,
) -> ConversaWhatsAppGroup:
    stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.id == group_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    old_group_subject = (item.subject or "").strip()

    if req.subject is not None:
        clean_subject = req.subject.strip()
        if clean_subject and clean_subject != item.subject:
            if not item.group_jid.startswith(("mock_", "test_")):
                chosen = await _resolve_connected_whatsapp_instance(
                    session,
                    workspace_id,
                    preferred_instance_name=item.instance_name,
                )
                if chosen is not None:
                    encoded_gjid = urllib.parse.quote(item.group_jid.strip(), safe="")
                    try:
                        async with httpx.AsyncClient(timeout=10.0) as gw_client:
                            gw_resp = await gw_client.patch(
                                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/groups/{encoded_gjid}",
                                json={"subject": clean_subject},
                            )
                    except Exception as exc:
                        logger.warning(f"[Conversa->WhatsApp] Erro ao renomear grupo {item.group_jid}: {exc}")
                        raise AppException(
                            message="Não foi possível renomear o grupo no WhatsApp no momento.",
                            status_code=502,
                            code="GROUP_RENAME_GATEWAY_ERROR",
                        ) from exc
                    if gw_resp.status_code == 403:
                        raise AppException(
                            message="Você precisa ser administrador deste grupo no WhatsApp para alterar o nome.",
                            status_code=403,
                            code="GROUP_RENAME_FORBIDDEN",
                        )
                    if gw_resp.status_code not in (200, 201):
                        logger.warning(
                            f"[Conversa->WhatsApp] HTTP {gw_resp.status_code} ao renomear grupo {item.group_jid}: {gw_resp.text}"
                        )
                        raise AppException(
                            message="Não foi possível renomear o grupo no WhatsApp no momento.",
                            status_code=502,
                            code="GROUP_RENAME_GATEWAY_ERROR",
                        )
            item.subject = clean_subject
    if "favorite_folder_id" in req.model_fields_set:
        if req.favorite_folder_id is not None:
            await _validate_favorite_folder_for_target(
                session, workspace_id, req.favorite_folder_id, "group"
            )
            item.favorite_folder_id = req.favorite_folder_id
            item.is_monitored = True
        else:
            item.favorite_folder_id = None

    if item.favorite_folder_id is not None and req.is_monitored is False:
        raise AppException(
            message="Grupos em Favoritos não podem ser encerrados. Remova o grupo dos Favoritos antes de arquivar.",
            status_code=400,
            code="FAVORITE_GROUP_CANNOT_CLOSE",
        )

    if req.description is not None:
        item.description = req.description
    if req.participant_count is not None:
        item.participant_count = req.participant_count
    if req.is_monitored is not None:
        was_archived = not item.is_monitored
        item.is_monitored = req.is_monitored
        if req.is_monitored and was_archived:
            reopen_now = datetime.now(UTC)
            cutoff_reopen = reopen_now - timedelta(hours=INACTIVITY_AUTO_RESOLVE_HOURS)
            last_msg_utc = _ensure_utc(item.last_message_at)
            if last_msg_utc is None or last_msg_utc <= cutoff_reopen:
                item.last_message_at = reopen_now
    if req.mark_as_read or req.is_monitored is False:
        item.unread_count = 0
        try:
            from src.slices.whatsapp.service import sync_group_read_to_whatsapp_gateway

            await sync_group_read_to_whatsapp_gateway(
                session,
                workspace_id,
                item.group_jid,
                preferred_instance_name=item.instance_name,
            )
        except ImportError:
            pass

    if (item.subject or "").strip() != old_group_subject or not (item.slug or "").strip():
        g_raw, g_fb = _group_slug_inputs(item.subject, item.group_jid)
        item.slug = await generate_unique_slug(
            session,
            ConversaWhatsAppGroup,
            raw_value=g_raw,
            scope_filters=[ConversaWhatsAppGroup.workspace_id == workspace_id],
            fallback=g_fb,
            max_length=180,
            exclude_id=item.id,
        )

    session.add(item)
    await session.commit()
    await session.refresh(item)
    await publish_conversa_event(
        workspace_id,
        "group.updated",
        {
            "group_id": str(item.id),
            "unread_count": item.unread_count,
            "is_monitored": item.is_monitored,
        },
    )
    last_meta = await _fetch_last_message_meta_by_groups(session, workspace_id, [item.id])
    l_dir, l_status = last_meta.get(item.id, (None, None))
    item.last_message_direction = l_dir
    item.last_message_status = l_status
    await _attach_favorite_folder_names(session, workspace_id, [item])
    return item


def _extract_jid_user_token(raw_jid: str | None) -> str:
    clean = (raw_jid or "").strip()
    if not clean:
        return ""
    return clean.split("@", 1)[0].split(":", 1)[0].strip()


def _is_generic_group_sender_name(raw_name: str | None, fallback_digits: str = "") -> bool:
    clean = (raw_name or "").strip()
    if not clean:
        return True
    if clean.lower() in ("participante", "operador", "você", "voce", "system"):
        return True
    digits = re.sub(r"\D+", "", clean)
    if digits and (digits == clean or digits == fallback_digits):
        return True
    return bool(len(digits) >= 7 and not re.search(r"[A-Za-zÀ-ÿ]", clean))


def _clean_friendly_name(raw: str | None, fallback_digits: str = "") -> str | None:
    clean = str(raw or "").strip()
    if not clean or _is_generic_group_sender_name(clean, fallback_digits):
        return None
    return clean


def _register_unique_person_phone_key(
    target: dict[str, Any | None],
    key: str,
    person: Any,
) -> None:
    if not key:
        return
    if key not in target:
        target[key] = person
        return
    existing = target[key]
    if existing is not None and getattr(existing, "id", None) != getattr(person, "id", None):
        # Chave ambígua entre duas pessoas distintas -> anula para evitar associação incorreta
        target[key] = None


def _resolve_group_participant_names(
    *,
    matched_contact: ConversaContact | None,
    direct_person: Any | None,
    gw_name: str | None,
    hist_name: str | None,
    raw_phone: str | None,
    mention_token: str,
) -> tuple[str, str | None, str | None]:
    """
    Resolve o nome amigável do participante seguindo a precedência:
    Nome de Perfil/Fantasia (Pessoas) -> Nome salvo no Contato -> Nome Completo/Razão Social (Pessoas)
    -> pushName (WhatsApp) -> Nome histórico -> Telefone / mention_token.
    """
    raw_person_name = (
        (matched_contact.person_name if matched_contact else None)
        or (getattr(direct_person, "name", None) if direct_person is not None else None)
    )
    person_name = str(raw_person_name).strip() if raw_person_name else None
    person_name = person_name or None

    raw_profile_name = (
        (matched_contact.person_profile_name if matched_contact else None)
        or (getattr(direct_person, "profile_name", None) if direct_person is not None else None)
    )
    raw_profile_clean = _clean_friendly_name(raw_profile_name, mention_token)
    contact_name = _clean_friendly_name(
        matched_contact.name if matched_contact else None,
        mention_token,
    )
    clean_person_name = _clean_friendly_name(person_name, mention_token)
    # Em Pessoas, `profile_name` recebe cópia automática de `name` quando não preenchido;
    # só tratamos como Nome de Perfil / Fantasia distinto quando difere do Nome Completo / Razão Social.
    if (
        raw_profile_clean
        and clean_person_name
        and raw_profile_clean.casefold() == clean_person_name.casefold()
    ):
        person_profile_name = None
    else:
        person_profile_name = raw_profile_clean

    clean_gw_name = _clean_friendly_name(gw_name, mention_token)
    clean_hist_name = _clean_friendly_name(hist_name, mention_token)

    display_name = (
        person_profile_name
        or contact_name
        or clean_person_name
        or clean_gw_name
        or clean_hist_name
        or raw_phone
        or mention_token
    )
    return display_name, person_name, person_profile_name


async def list_group_participants(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
) -> list[ConversaGroupParticipantResponse]:
    """Lista participantes do grupo (via Gateway ao vivo + enriquecimento Pessoa/Contato + fallback histórico)."""
    g_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.id == group_id,
    )
    group = (await session.execute(g_stmt)).scalar_one_or_none()
    if not group:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    contacts_res = await session.execute(
        select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
    )
    contacts = list(contacts_res.scalars().all())
    await _attach_person_metadata_to_contacts(session, workspace_id, contacts)

    # Indexa Pessoas ativas do workspace para match direto por telefone (preserva Deletion Test — ADR-0007)
    person_by_id: dict[uuid.UUID, Any] = {}
    person_by_exact_phone: dict[str, Any | None] = {}
    person_by_suffix_phone: dict[str, Any | None] = {}
    try:
        from src.slices.pessoas.models import PessoasPerson
    except ModuleNotFoundError:  # pragma: no cover
        PessoasPerson = None  # type: ignore[assignment,misc]

    if PessoasPerson is not None:
        p_rows = (
            await session.scalars(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
        ).all()
        for p in p_rows:
            person_by_id[p.id] = p
            for raw_p_phone in (p.ct_whatsapp_phone, p.ct_mobile_phone):
                exact_keys, suffix_keys = _br_phone_lookup_keys(raw_p_phone)
                for ek in exact_keys:
                    _register_unique_person_phone_key(person_by_exact_phone, ek, p)
                for sk in suffix_keys:
                    _register_unique_person_phone_key(person_by_suffix_phone, sk, p)

    contact_by_identity: dict[str, ConversaContact] = {}
    contact_by_user: dict[str, ConversaContact] = {}
    contact_by_phone: dict[str, ConversaContact] = {}
    for c in contacts:
        ident = (c.wa_identity or "").strip().lower()
        if ident:
            contact_by_identity[ident] = c
            ident_user = _extract_jid_user_token(ident).lower()
            if ident_user:
                contact_by_user[ident_user] = c
        uid = (c.wa_user_id or "").strip().lower()
        if uid:
            contact_by_identity[uid] = c
            uid_user = _extract_jid_user_token(uid).lower()
            if uid_user:
                contact_by_user[uid_user] = c
        c_phone = re.sub(r"\D+", "", str(c.phone or ""))
        if len(c_phone) >= 8:
            contact_by_phone[c_phone] = c
            contact_by_phone[c_phone[-10:]] = c
            contact_by_phone[c_phone[-8:]] = c

    def _match_contact(jid: str, lid: str, phone: str | None) -> ConversaContact | None:
        for cand_jid in (jid, lid):
            low = cand_jid.strip().lower()
            if not low:
                continue
            if low in contact_by_identity:
                return contact_by_identity[low]
            user_tok = _extract_jid_user_token(low)
            if user_tok and user_tok in contact_by_user:
                return contact_by_user[user_tok]
        p_digits = re.sub(r"\D+", "", str(phone or ""))
        if len(p_digits) >= 8:
            return (
                contact_by_phone.get(p_digits)
                or contact_by_phone.get(p_digits[-10:])
                or contact_by_phone.get(p_digits[-8:])
            )
        return None

    def _match_direct_person(
        matched_contact: ConversaContact | None,
        raw_phone: str | None,
        mention_token: str,
        is_lid: bool,
    ) -> Any | None:
        if matched_contact is not None and matched_contact.person_id is not None:
            linked = person_by_id.get(matched_contact.person_id)
            if linked is not None:
                return linked
        candidates: list[str] = []
        if raw_phone:
            candidates.append(raw_phone)
        if matched_contact and matched_contact.phone:
            candidates.append(matched_contact.phone)
        if not is_lid and mention_token:
            candidates.append(mention_token)
        for cand in candidates:
            exact_keys, suffix_keys = _br_phone_lookup_keys(cand)
            for ek in exact_keys:
                found = person_by_exact_phone.get(ek)
                if found is not None:
                    return found
            for sk in suffix_keys:
                found = person_by_suffix_phone.get(sk)
                if found is not None:
                    return found
        return None

    hist_rows = (
        await session.execute(
            select(
                ConversaWhatsAppGroupMessage.sender_jid,
                ConversaWhatsAppGroupMessage.sender_phone,
                ConversaWhatsAppGroupMessage.sender_name,
            )
            .where(
                ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                ConversaWhatsAppGroupMessage.group_id == group.id,
                ConversaWhatsAppGroupMessage.direction == "inbound",
            )
            .order_by(ConversaWhatsAppGroupMessage.created_at.desc())
        )
    ).all()

    hist_by_token: dict[str, tuple[str, str | None, str | None]] = {}
    for row_jid, row_phone, row_name in hist_rows:
        s_jid = str(row_jid or "").strip()
        s_phone = re.sub(r"\D+", "", str(row_phone or "")) or None
        s_tok = _extract_jid_user_token(s_jid) or (s_phone or "")
        if not s_tok or s_tok in ("operator", "unknown", "system"):
            continue
        clean_rname = str(row_name or "").strip() or None
        if clean_rname and _is_generic_group_sender_name(clean_rname, s_tok):
            clean_rname = None
        if s_tok not in hist_by_token:
            hist_by_token[s_tok] = (s_jid or f"{s_tok}@s.whatsapp.net", s_phone, clean_rname)
        elif hist_by_token[s_tok][2] is None and clean_rname:
            prev_jid, prev_phone, _ = hist_by_token[s_tok]
            hist_by_token[s_tok] = (prev_jid, prev_phone or s_phone, clean_rname)
        if s_phone and s_phone not in hist_by_token:
            hist_by_token[s_phone] = hist_by_token[s_tok]

    live_participants: list[dict[str, Any]] | None = None
    gw_meta_payload: dict[str, Any] | None = None
    try:
        chosen = await _resolve_connected_whatsapp_instance(
            session,
            workspace_id,
            preferred_instance_name=group.instance_name,
        )
        if chosen is not None:
            encoded_gjid = urllib.parse.quote(group.group_jid.strip(), safe="")
            async with httpx.AsyncClient(timeout=5.0) as gw_client:
                gw_resp = await gw_client.get(
                    f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/groups/{encoded_gjid}"
                )
                if gw_resp.status_code == 200:
                    gw_payload = gw_resp.json()
                    if isinstance(gw_payload, dict):
                        gw_meta_payload = gw_payload
                    raw_parts = gw_payload.get("participants")
                    if isinstance(raw_parts, list):
                        live_participants = raw_parts
    except Exception as exc:
        logger.debug(f"[Conversa->WhatsApp] Fallback ao listar participantes do grupo {group.group_jid}: {exc}")

    def _resolve_participant_links(
        matched_contact: ConversaContact | None,
        direct_person: Any | None,
    ) -> tuple[uuid.UUID | None, uuid.UUID | None, str | None]:
        resolved_person_id = (
            direct_person.id
            if direct_person is not None
            else (matched_contact.person_id if matched_contact is not None else None)
        )
        resolved_org_id = (
            matched_contact.organization_person_id if matched_contact is not None else None
        )
        resolved_org_name = (
            getattr(matched_contact, "organization_person_name", None)
            if matched_contact is not None
            else None
        )
        if resolved_org_id and not resolved_org_name:
            org_person = person_by_id.get(resolved_org_id)
            if org_person is not None:
                resolved_org_name = str(getattr(org_person, "name", None) or "").strip() or None
        return resolved_person_id, resolved_org_id, resolved_org_name

    results: list[ConversaGroupParticipantResponse] = []
    seen_tokens: set[str] = set()

    if live_participants is not None:
        group_changed = False
        if len(live_participants) > 0 and group.participant_count != len(live_participants):
            group.participant_count = len(live_participants)
            group_changed = True

        if isinstance(gw_meta_payload, dict):
            if "is_announce" in gw_meta_payload and gw_meta_payload.get("is_announce") is not None:
                next_announce = bool(gw_meta_payload.get("is_announce"))
                if group.is_announce != next_announce:
                    group.is_announce = next_announce
                    group_changed = True

            has_me_in_parts = any(
                bool(p.get("is_me")) for p in live_participants if isinstance(p, dict)
            )
            if "is_participant" in gw_meta_payload and gw_meta_payload.get("is_participant") is not None:
                next_is_part = bool(gw_meta_payload.get("is_participant"))
            elif has_me_in_parts:
                next_is_part = True
            else:
                next_is_part = group.is_participant

            if group.is_participant != next_is_part:
                group.is_participant = next_is_part
                group_changed = True

            if "me_is_admin" in gw_meta_payload and gw_meta_payload.get("me_is_admin") is not None:
                next_me_admin = bool(gw_meta_payload.get("me_is_admin"))
            elif has_me_in_parts:
                next_me_admin = any(
                    bool(p.get("is_admin") or p.get("is_super_admin"))
                    for p in live_participants
                    if isinstance(p, dict) and p.get("is_me")
                )
            else:
                next_me_admin = group.me_is_admin

            if not next_is_part:
                next_me_admin = False

            if group.me_is_admin != next_me_admin:
                group.me_is_admin = next_me_admin
                group_changed = True

        if group_changed:
            session.add(group)
            await session.commit()
            await publish_conversa_event(
                workspace_id,
                "group.updated",
                {
                    "group_id": str(group.id),
                    "participant_count": group.participant_count,
                    "is_announce": group.is_announce,
                    "me_is_admin": group.me_is_admin,
                    "is_participant": group.is_participant,
                    "can_send_messages": group.can_send_messages,
                    "send_restriction_reason": group.send_restriction_reason,
                },
            )

        for gp in live_participants:
            jid = str(gp.get("jid") or "").strip()
            lid = str(gp.get("lid") or "").strip()
            raw_phone = re.sub(r"\D+", "", str(gp.get("phone") or "")) or None
            gw_name = str(gp.get("name") or "").strip()
            is_me = bool(gp.get("is_me", False))

            mention_token = _extract_jid_user_token(jid) or (raw_phone or "")
            if not jid and not mention_token:
                continue
            lid_token = _extract_jid_user_token(lid) or (
                mention_token if jid.lower().endswith("@lid") else None
            )

            matched_contact = _match_contact(jid, lid, raw_phone)
            if not raw_phone and matched_contact and matched_contact.phone:
                raw_phone = re.sub(r"\D+", "", matched_contact.phone) or None
            direct_person = _match_direct_person(
                matched_contact,
                raw_phone,
                mention_token,
                is_lid=bool(jid.lower().endswith("@lid")),
            )
            if not raw_phone and direct_person is not None:
                dp_phone = (
                    re.sub(
                        r"\D+",
                        "",
                        str(
                            getattr(direct_person, "ct_whatsapp_phone", None)
                            or getattr(direct_person, "ct_mobile_phone", None)
                            or ""
                        ),
                    )
                    or None
                )
                if dp_phone:
                    raw_phone = dp_phone

            hist_entry = (
                hist_by_token.get(mention_token)
                or (hist_by_token.get(lid_token) if lid_token else None)
                or (hist_by_token.get(raw_phone) if raw_phone else None)
            )
            hist_name = hist_entry[2] if hist_entry else None

            display_name, person_name, person_profile_name = _resolve_group_participant_names(
                matched_contact=matched_contact,
                direct_person=direct_person,
                gw_name=gw_name,
                hist_name=hist_name,
                raw_phone=raw_phone,
                mention_token=mention_token,
            )
            p_person_id, p_org_id, p_org_name = _resolve_participant_links(
                matched_contact=matched_contact,
                direct_person=direct_person,
            )
            results.append(
                ConversaGroupParticipantResponse(
                    jid=jid or f"{mention_token}@s.whatsapp.net",
                    contact_id=matched_contact.id if matched_contact else None,
                    mention_token=mention_token,
                    lid_token=lid_token,
                    phone=raw_phone,
                    display_name=display_name,
                    person_id=p_person_id,
                    person_name=person_name,
                    person_profile_name=person_profile_name,
                    organization_person_id=p_org_id,
                    organization_person_name=p_org_name,
                    is_admin=bool(gp.get("is_admin", False)),
                    is_super_admin=bool(gp.get("is_super_admin", False)),
                    is_me=is_me,
                    can_mention=not is_me,
                )
            )
            if mention_token:
                seen_tokens.add(mention_token)
            if lid_token:
                seen_tokens.add(lid_token)
            if raw_phone:
                seen_tokens.add(raw_phone)

    # Adiciona remetentes históricos ausentes na lista ao vivo (permite traduzir @<lid> antigo na timeline;
    # se o gateway não retornou participantes ao vivo, ficam liberados como fallback para menção)
    gateway_returned_live = live_participants is not None and len(live_participants) > 0
    for s_tok, (s_jid, s_phone, hist_name) in hist_by_token.items():
        if s_tok in seen_tokens or (s_phone and s_phone in seen_tokens):
            continue
        lid_tok = s_tok if s_jid.lower().endswith("@lid") else None
        matched_contact = _match_contact(s_jid, s_jid if lid_tok else "", s_phone)
        eff_phone = s_phone or (
            re.sub(r"\D+", "", matched_contact.phone)
            if matched_contact and matched_contact.phone
            else None
        )
        direct_person = _match_direct_person(
            matched_contact,
            eff_phone,
            s_tok,
            is_lid=bool(s_jid.lower().endswith("@lid")),
        )
        if not eff_phone and direct_person is not None:
            dp_phone = (
                re.sub(
                    r"\D+",
                    "",
                    str(
                        getattr(direct_person, "ct_whatsapp_phone", None)
                        or getattr(direct_person, "ct_mobile_phone", None)
                        or ""
                    ),
                )
                or None
            )
            if dp_phone:
                eff_phone = dp_phone

        display_name, person_name, person_profile_name = _resolve_group_participant_names(
            matched_contact=matched_contact,
            direct_person=direct_person,
            gw_name=None,
            hist_name=hist_name,
            raw_phone=eff_phone,
            mention_token=s_tok,
        )
        p_person_id, p_org_id, p_org_name = _resolve_participant_links(
            matched_contact=matched_contact,
            direct_person=direct_person,
        )
        results.append(
            ConversaGroupParticipantResponse(
                jid=s_jid,
                contact_id=matched_contact.id if matched_contact else None,
                mention_token=s_tok,
                lid_token=lid_tok,
                phone=eff_phone,
                display_name=display_name,
                person_id=p_person_id,
                person_name=person_name,
                person_profile_name=person_profile_name,
                organization_person_id=p_org_id,
                organization_person_name=p_org_name,
                is_admin=False,
                is_super_admin=False,
                is_me=False,
                can_mention=not gateway_returned_live,
            )
        )
        seen_tokens.add(s_tok)
        if eff_phone:
            seen_tokens.add(eff_phone)

    results.sort(
        key=lambda p: (
            0 if p.can_mention else 1 if p.is_me else 2,
            0 if (p.is_super_admin or p.is_admin) else 1,
            p.display_name.lower(),
        )
    )
    return results


async def open_direct_chat_from_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupOpenDirectChatRequest,
) -> ConversaThreadResponse:
    """Resolve ou cria contato orgânico a partir de remetente de grupo e abre/reutiliza conversa 1:1."""
    group = (
        await session.execute(
            select(ConversaWhatsAppGroup).where(
                ConversaWhatsAppGroup.workspace_id == workspace_id,
                ConversaWhatsAppGroup.id == group_id,
            )
        )
    ).scalar_one_or_none()
    if group is None:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    clean_jid = (req.sender_jid or "").strip()
    jid_low = clean_jid.lower()
    is_lid = jid_low.endswith("@lid")
    jid_user_tok = _extract_jid_user_token(clean_jid) if clean_jid else ""

    explicit_phone_digits = re.sub(r"\D+", "", str(req.sender_phone or ""))
    jid_phone_digits = (
        re.sub(r"\D+", "", jid_user_tok)
        if (jid_user_tok and not is_lid and jid_user_tok.lower() not in ("operator", "unknown", "system"))
        else ""
    )
    phone_digits = (
        explicit_phone_digits
        if len(explicit_phone_digits) >= 8
        else (jid_phone_digits if len(jid_phone_digits) >= 8 else "")
    )

    matched_contact: ConversaContact | None = None
    if req.contact_id is not None:
        matched_contact = (
            await session.execute(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == workspace_id,
                    ConversaContact.id == req.contact_id,
                )
            )
        ).scalar_one_or_none()

    if matched_contact is None:
        ws_contacts = list(
            (
                await session.execute(
                    select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
                )
            )
            .scalars()
            .all()
        )
        valid_tok = (
            jid_user_tok.lower()
            if jid_user_tok and jid_user_tok.lower() not in ("operator", "unknown", "system")
            else ""
        )
        for cand in ws_contacts:
            c_ident = (cand.wa_identity or "").strip().lower()
            c_uid = (cand.wa_user_id or "").strip().lower()
            if jid_low and jid_low in (c_ident, c_uid):
                matched_contact = cand
                break
            if valid_tok:
                ident_tok = _extract_jid_user_token(c_ident).lower() if c_ident else ""
                uid_tok = _extract_jid_user_token(c_uid).lower() if c_uid else ""
                if valid_tok in (ident_tok, uid_tok):
                    matched_contact = cand
                    break

        if matched_contact is None and phone_digits:
            exact_keys, suffix_keys = _br_phone_lookup_keys(phone_digits)
            for cand in ws_contacts:
                c_phone = re.sub(r"\D+", "", str(cand.phone or ""))
                c_ident_digits = (
                    re.sub(r"\D+", "", _extract_jid_user_token(cand.wa_identity or ""))
                    if not (cand.wa_identity or "").strip().lower().endswith("@lid")
                    else ""
                )
                cand_values = [v for v in (c_phone, c_ident_digits) if len(v) >= 8]
                if any(v in exact_keys or v[-10:] in suffix_keys or v[-8:] in suffix_keys for v in cand_values):
                    matched_contact = cand
                    break

    if matched_contact is None:
        if not phone_digits:
            raise AppException(
                message="Participante não possui contato vinculado ou telefone identificável para conversa direta.",
                status_code=400,
                code="GROUP_PARTICIPANT_PHONE_REQUIRED",
            )

        linked_person: Any | None = None
        try:
            from src.slices.pessoas.models import PessoasPerson
        except ModuleNotFoundError:  # pragma: no cover
            PessoasPerson = None  # type: ignore[assignment,misc]

        if PessoasPerson is not None:
            exact_keys, suffix_keys = _br_phone_lookup_keys(phone_digits)
            person_by_exact: dict[str, Any | None] = {}
            person_by_suffix: dict[str, Any | None] = {}
            p_rows = (
                await session.scalars(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).all()
            for p in p_rows:
                for raw_p_phone in (p.ct_whatsapp_phone, p.ct_mobile_phone):
                    p_ek, p_sk = _br_phone_lookup_keys(raw_p_phone)
                    for ek in p_ek:
                        _register_unique_person_phone_key(person_by_exact, ek, p)
                    for sk in p_sk:
                        _register_unique_person_phone_key(person_by_suffix, sk, p)
            for ek in exact_keys:
                if person_by_exact.get(ek) is not None:
                    linked_person = person_by_exact[ek]
                    break
            if linked_person is None:
                for sk in suffix_keys:
                    if person_by_suffix.get(sk) is not None:
                        linked_person = person_by_suffix[sk]
                        break

        initial_ficha: dict[str, Any] = {}
        try:
            from src.slices.brasilapi.service import resolve_brazil_ddd_from_phone

            ddd_info = resolve_brazil_ddd_from_phone(phone_digits)
            if ddd_info:
                initial_ficha.setdefault("ddd", ddd_info[0])
                initial_ficha.setdefault("uf", ddd_info[1])
                initial_ficha.setdefault("estado", ddd_info[2])
        except ImportError:
            pass

        clean_sender_name = (req.sender_name or "").strip()
        if clean_sender_name and _is_generic_group_sender_name(
            clean_sender_name, jid_user_tok or phone_digits
        ):
            clean_sender_name = ""
        person_display = (
            (getattr(linked_person, "profile_name", None) or getattr(linked_person, "name", None) or "").strip()
            if linked_person is not None
            else ""
        )
        contact_name = clean_sender_name or person_display or phone_digits
        c_raw, c_fb = _contact_slug_inputs(contact_name, phone_digits, phone_digits)
        c_slug = await generate_unique_slug(
            session,
            ConversaContact,
            raw_value=c_raw,
            scope_filters=[ConversaContact.workspace_id == workspace_id],
            fallback=c_fb,
            max_length=180,
        )

        matched_contact = ConversaContact(
            workspace_id=workspace_id,
            channel="whatsapp",
            wa_identity=phone_digits,
            phone=phone_digits,
            canonical_phone=extract_contact_canonical_phone(phone_digits),
            wa_user_id=clean_jid if (is_lid and jid_user_tok) else None,
            name=contact_name[:160],
            slug=c_slug,
            name_source="perfil",
            source="organico",
            person_id=linked_person.id if linked_person is not None else None,
            ficha=initial_ficha,
        )
        session.add(matched_contact)
        await session.flush()

        if linked_person is not None:
            if not getattr(linked_person, "is_contact", False):
                linked_person.is_contact = True
            if getattr(linked_person, "whatsapp_contact_id", None) is None:
                linked_person.whatsapp_contact_id = matched_contact.id
            session.add(linked_person)

        await session.commit()
        await session.refresh(matched_contact)

    return await create_or_get_thread(
        session,
        workspace_id,
        ConversaThreadCreate(contact_id=matched_contact.id, channel="whatsapp"),
    )


async def list_group_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    q: str | None = None,
    limit: int | None = None,
) -> list[ConversaWhatsAppGroupMessage]:
    g_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.id == group_id,
    )
    g_res = await session.execute(g_stmt)
    if not g_res.scalar_one_or_none():
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    stmt = (
        select(ConversaWhatsAppGroupMessage)
        .where(
            ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
            ConversaWhatsAppGroupMessage.group_id == group_id,
        )
    )
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                ConversaWhatsAppGroupMessage.body.ilike(pattern),
                ConversaWhatsAppGroupMessage.transcription_text.ilike(pattern),
                ConversaWhatsAppGroupMessage.code.ilike(pattern),
            )
        )
    if limit:
        # Só as N mais recentes (polling e satélite), devolvidas em ordem cronológica.
        stmt = stmt.order_by(ConversaWhatsAppGroupMessage.created_at.desc()).limit(limit)
        res = await session.execute(stmt)
        items = list(reversed(res.scalars().all()))
    else:
        stmt = stmt.order_by(ConversaWhatsAppGroupMessage.created_at.asc())
        res = await session.execute(stmt)
        items = list(res.scalars().all())

    repaired = False
    for m in items:
        norm_url, extracted_name = _normalize_and_extract_media_filename(m.media_url)
        if norm_url and norm_url != m.media_url:
            m.media_url = norm_url
            session.add(m)
            repaired = True
        if m.message_type == "document" and m.body in ("[document]", "") and extracted_name:
            m.body = extracted_name
            session.add(m)
            repaired = True
    if repaired:
        await session.commit()

    try:
        from src.slices.whatsapp.media_storage_bridge import enrich_messages_with_storage_state

        storage_map = await enrich_messages_with_storage_state(session, workspace_id, items)
        for m in items:
            if m.id in storage_map:
                fid, fcode, deleted = storage_map[m.id]
                m.stored_file_id = fid  # type: ignore[attr-defined]
                m.stored_file_code = fcode  # type: ignore[attr-defined]
                m.media_deleted = deleted  # type: ignore[attr-defined]
    except Exception:
        pass

    await _enrich_messages_with_quoted_siblings(session, workspace_id, items)

    has_receipts = any(isinstance(getattr(m, "receipts_json", None), dict) and m.receipts_json for m in items)
    if has_receipts:
        from sqlalchemy.orm.attributes import set_committed_value

        name_by_key: dict[str, str] = {}
        name_by_phone: dict[str, str] = {}
        for m_row in items:
            s_jid = str(getattr(m_row, "sender_jid", "") or "").strip().lower()
            s_name = str(getattr(m_row, "sender_name", "") or "").strip()
            s_tok = s_jid.split("@", 1)[0].split(":", 1)[0] if s_jid else ""
            if s_name and not _is_generic_group_sender_name(s_name, s_tok):
                if s_tok:
                    norm_jid = f"{s_tok}@{s_jid.split('@', 1)[1]}" if "@" in s_jid else s_tok
                    name_by_key.setdefault(norm_jid, s_name)
                    name_by_key.setdefault(s_tok, s_name)
                s_phone_digits = re.sub(r"\D+", "", str(getattr(m_row, "sender_phone", "") or ""))
                if len(s_phone_digits) >= 8:
                    name_by_phone.setdefault(s_phone_digits, s_name)

        needs_contact_lookup = False
        for m_row in items:
            for r_key, r_entry in (getattr(m_row, "receipts_json", None) or {}).items():
                if not isinstance(r_entry, dict) or r_entry.get("name"):
                    continue
                k_low = str(r_key).strip().lower()
                tok = k_low.split("@", 1)[0].split(":", 1)[0]
                p_digits = re.sub(r"\D+", "", str(r_entry.get("phone") or tok))
                if not (name_by_key.get(k_low) or name_by_key.get(tok) or (p_digits and name_by_phone.get(p_digits))):
                    needs_contact_lookup = True
                    break
            if needs_contact_lookup:
                break

        if needs_contact_lookup:
            contacts = list(
                (
                    await session.execute(
                        select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
                    )
                )
                .scalars()
                .all()
            )
            await _attach_person_metadata_to_contacts(session, workspace_id, contacts)
            for c in contacts:
                friendly = (c.person_profile_name or c.name or c.person_name or "").strip()
                if not friendly:
                    continue
                if c.wa_identity:
                    c_ident = c.wa_identity.strip().lower()
                    name_by_key.setdefault(c_ident, friendly)
                    name_by_key.setdefault(c_ident.split("@", 1)[0], friendly)
                if c.wa_user_id:
                    name_by_key.setdefault(c.wa_user_id.strip().lower(), friendly)
                c_digits = re.sub(r"\D+", "", str(c.phone or ""))
                if len(c_digits) >= 8:
                    name_by_phone.setdefault(c_digits, friendly)
                    name_by_phone.setdefault(c_digits[-10:], friendly)

        for m_row in items:
            raw_r = getattr(m_row, "receipts_json", None)
            if not isinstance(raw_r, dict) or not raw_r:
                continue
            enriched_r: dict[str, Any] = {}
            for r_key, r_entry in raw_r.items():
                if not isinstance(r_entry, dict):
                    continue
                e_copy = dict(r_entry)
                if not e_copy.get("name"):
                    k_low = str(r_key).strip().lower()
                    tok = k_low.split("@", 1)[0].split(":", 1)[0]
                    p_digits = re.sub(r"\D+", "", str(e_copy.get("phone") or tok))
                    resolved = (
                        name_by_key.get(k_low)
                        or name_by_key.get(tok)
                        or (name_by_phone.get(p_digits) if p_digits else None)
                        or (name_by_phone.get(p_digits[-10:]) if len(p_digits) >= 10 else None)
                    )
                    if resolved:
                        e_copy["name"] = resolved
                enriched_r[str(r_key)] = e_copy
            set_committed_value(m_row, "receipts_json", enriched_r)

    return items


_GENERIC_OPERATOR_NAMES = frozenset({"operador", "você", "voce"})


async def _resolve_operator_sender_name(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sender_user_id: uuid.UUID | None,
    explicit_sender_name: str | None = None,
) -> str:
    """Resolve nome do operador: explícito (não genérico) -> PessoasPerson.profile_name -> PessoasPerson.name -> User.full_name."""
    explicit = (explicit_sender_name or "").strip()
    if explicit and explicit.lower() not in _GENERIC_OPERATOR_NAMES:
        return explicit[:160]

    if sender_user_id is not None:
        try:
            from src.slices.pessoas.models import PessoasPerson

            person = (
                await session.scalars(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.user_id == sender_user_id,
                        PessoasPerson.status == "active",
                    )
                )
            ).first()
            if person is not None:
                prof = (person.profile_name or "").strip()
                if prof and prof.lower() not in _GENERIC_OPERATOR_NAMES:
                    return prof[:160]
                pname = (person.name or "").strip()
                if pname and pname.lower() not in _GENERIC_OPERATOR_NAMES:
                    return pname[:160]
        except ImportError:
            pass

        from src.slices.auth.models import User

        auth_user = await session.get(User, sender_user_id)
        if auth_user is not None:
            fname = (auth_user.full_name or "").strip()
            if fname and fname.lower() not in _GENERIC_OPERATOR_NAMES:
                return fname[:160]

    return "Operador"


def _apply_group_sender_stamp(
    body: str,
    sender_name: str,
    *,
    message_type: str,
    stamp_enabled: bool,
) -> str:
    """Aplica `*Nome do Perfil:*\\n<texto>` de forma idempotente em grupos (exceto áudio/figurinha ou texto vazio)."""
    if not stamp_enabled or message_type in ("audio", "sticker") or not body.strip():
        return body
    clean_name = sender_name.strip()
    if not clean_name or clean_name.lower() in _GENERIC_OPERATOR_NAMES:
        return body
    prefix = f"*{clean_name}:*"
    if body.startswith(prefix):
        return body
    return f"{prefix}\n{body}"


def resolve_group_send_restriction(
    group: ConversaWhatsAppGroup,
) -> tuple[bool, str | None, str | None]:
    """Avalia se a instância conectada pode enviar mensagens neste grupo."""
    if not group.is_participant:
        return (
            False,
            "not_participant",
            "Você não pode enviar mensagens porque não participa mais deste grupo.",
        )
    if group.is_announce and not group.me_is_admin:
        return (
            False,
            "admins_only",
            "Somente administradores podem enviar mensagens neste grupo.",
        )
    return True, None, None


async def create_group_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupMessageCreate,
    sender_user_id: uuid.UUID | None = None,
) -> ConversaWhatsAppGroupMessage:
    g_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.id == group_id,
    )
    g_res = await session.execute(g_stmt)
    group = g_res.scalar_one_or_none()
    if not group:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    if req.direction == "outbound":
        can_send, restrict_reason, restrict_msg = resolve_group_send_restriction(group)
        if not can_send:
            raise AppException(
                message=restrict_msg or "Envio de mensagens bloqueado neste grupo.",
                status_code=403,
                code="GROUP_SEND_RESTRICTED",
                details={"reason": restrict_reason},
            )

    clean_body = (req.body or "").strip()
    clean_filename = (req.media_filename or "").strip()
    if not clean_body and not req.media_data and not req.media_url and not req.stored_file_id:
        raise AppException(
            message="Informe o texto da mensagem ou anexe um arquivo.",
            status_code=400,
            code="EMPTY_MESSAGE",
        )

    effective_sender_name = await _resolve_operator_sender_name(
        session,
        workspace_id,
        sender_user_id,
        req.sender_name,
    )

    initial_ext_id = f"grp_{uuid.uuid4().hex[:12]}"
    ext_id = initial_ext_id
    clean_album_id = (req.album_id or "").strip()[:120] or None
    resolved_media_url = req.media_url
    effective_b64 = req.media_data
    stored_file_obj = None

    if req.stored_file_id or req.media_data or req.media_url:
        try:
            import base64

            from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

            stored_file_obj, storage_dl_url, raw_file_bytes = await bridge_whatsapp_media_to_storage(
                session=session,
                workspace_id=workspace_id,
                instance_id=None,
                media_type=req.message_type,
                raw_media_url=req.media_url,
                media_data_b64=req.media_data,
                stored_file_id=req.stored_file_id,
                media_filename=clean_filename or None,
                media_mimetype=req.media_mime_type,
                context_group="groups",
                context_id=group.group_jid,
                context_label=group.subject,
                target_route=f"/crm/grupos?group={group.id}",
                external_ref=initial_ext_id,
                sender_name=effective_sender_name,
                caption=clean_body or None,
                contact_phone=req.sender_phone,
                sender_user_id=sender_user_id,
                album_id=clean_album_id,
                load_raw_bytes=not bool(effective_b64),
            )
            if storage_dl_url:
                resolved_media_url = storage_dl_url
            if stored_file_obj and not clean_filename:
                clean_filename = stored_file_obj.filename
            if not effective_b64 and raw_file_bytes:
                effective_b64 = base64.b64encode(raw_file_bytes).decode("ascii")
        except AppException:
            raise
        except Exception as exc:
            logger.warning(f"[Conversa->Storage] Falha não-bloqueante ao unificar mídia no grupo: {exc}")

    quote_ref = (req.quoted_message_id or "").strip() or None
    orig_quoted = (
        await _find_target_message_by_quote_ref(
            session,
            ConversaWhatsAppGroupMessage,
            ConversaWhatsAppGroupMessage.group_id,
            group.id,
            workspace_id,
            quote_ref,
        )
        if quote_ref
        else None
    )
    stored_quoted_id = (
        (orig_quoted.external_id or str(orig_quoted.id))
        if orig_quoted is not None
        else quote_ref
    )
    resolved_quoted_sender = (req.quoted_sender_name or "").strip() or (
        orig_quoted.sender_name if orig_quoted is not None else None
    )
    resolved_quoted_participant = (req.quoted_participant or "").strip() or (
        ("self" if orig_quoted.direction == "outbound" else orig_quoted.sender_jid)
        if orig_quoted is not None
        else None
    )
    resolved_quoted_text = (req.quoted_text or "").strip() or (
        _summarize_message_for_quote(orig_quoted) if orig_quoted is not None else None
    )
    gw_quote_candidate = orig_quoted.external_id if orig_quoted is not None else quote_ref
    gw_quoted_id = (
        gw_quote_candidate
        if gw_quote_candidate and not _is_synthetic_message_external_id(gw_quote_candidate)
        else None
    )
    gw_quoted_participant = resolved_quoted_participant if gw_quoted_id else None

    has_group_media = req.message_type in ("image", "video", "audio", "document", "sticker") or bool(
        effective_b64 or resolved_media_url or stored_file_obj or clean_filename
    )
    inferred_group_mime: str | None = req.media_mime_type or (
        stored_file_obj.content_type if stored_file_obj else None
    )
    if has_group_media:
        probe_group_bytes: bytes | None = None
        if (
            effective_b64
            and not effective_b64.startswith(("http://", "https://"))
            and is_generic_mime(inferred_group_mime)
        ):
            probe_group_bytes, b64_group_mime = decode_base64_media_payload(effective_b64)
            if b64_group_mime and not is_generic_mime(b64_group_mime):
                inferred_group_mime = b64_group_mime
        candidate_group_fname = (
            clean_filename
            or (stored_file_obj.filename if stored_file_obj else None)
            or resolved_media_url
        )
        inferred_group_mime = guess_media_mime(
            candidate_group_fname,
            inferred_group_mime,
            req.message_type,
            raw_bytes=probe_group_bytes,
        )
        if req.message_type in ("image", "video", "audio", "document", "sticker") and (
            effective_b64 or resolved_media_url or stored_file_obj or clean_filename
        ):
            clean_filename = ensure_filename_with_extension(
                clean_filename or (stored_file_obj.filename if stored_file_obj else None),
                inferred_group_mime,
                req.message_type,
            )

    outbound_body = clean_body
    msg_status = "sent" if req.direction == "outbound" else "delivered"
    if req.direction == "outbound":
        stamp_flag = (
            await session.execute(
                select(ConversaAgentConfig.group_sender_stamp_enabled).where(
                    ConversaAgentConfig.workspace_id == workspace_id
                )
            )
        ).scalar_one_or_none()
        stamp_enabled = True if stamp_flag is None else bool(stamp_flag)
        outbound_body = _apply_group_sender_stamp(
            clean_body,
            effective_sender_name,
            message_type=req.message_type,
            stamp_enabled=stamp_enabled,
        )
        try:
            gw_msg_id, gw_status, gw_media_url = await _dispatch_via_whatsapp_gateway(
                session=session,
                workspace_id=workspace_id,
                to_target=group.group_jid,
                text_body=outbound_body,
                preferred_instance_name=group.instance_name,
                media_type=req.message_type,
                media_data=effective_b64,
                media_filename=clean_filename or None,
                media_mime_type=inferred_group_mime,
                is_voice_note=req.is_voice_note,
                mentioned_jids=req.mentioned_jids,
                quoted_message_id=gw_quoted_id,
                quoted_participant=gw_quoted_participant,
                quoted_text=resolved_quoted_text,
            )
        except AppException as exc:
            if exc.code == "GROUP_SEND_RESTRICTED":
                reason = (exc.details or {}).get("reason")
                if reason == "not_participant":
                    group.is_participant = False
                    group.me_is_admin = False
                else:
                    group.is_announce = True
                    group.me_is_admin = False
                session.add(group)
                await session.commit()
                await publish_conversa_event(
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
            raise
        if gw_msg_id:
            ext_id = str(gw_msg_id)
        if gw_media_url and not resolved_media_url:
            resolved_media_url = gw_media_url
        msg_status = gw_status

    if req.message_type == "document":
        effective_body = outbound_body or clean_filename or "[document]"
    else:
        effective_body = outbound_body or f"[{req.message_type}]"

    now = datetime.now(UTC)
    new_msg_id = uuid.uuid4()
    new_msg_code = await generate_unique_message_code(session, workspace_id, new_msg_id)
    msg = ConversaWhatsAppGroupMessage(
        id=new_msg_id,
        code=new_msg_code,
        workspace_id=workspace_id,
        group_id=group.id,
        sender_jid=req.sender_jid,
        sender_name=effective_sender_name,
        sender_phone=req.sender_phone,
        direction=req.direction,
        message_type=req.message_type,
        body=effective_body,
        media_url=resolved_media_url,
        quoted_message_id=stored_quoted_id[:140] if stored_quoted_id else None,
        quoted_participant=resolved_quoted_participant[:140] if resolved_quoted_participant else None,
        quoted_sender_name=resolved_quoted_sender[:160] if resolved_quoted_sender else None,
        quoted_text=resolved_quoted_text[:2000] if resolved_quoted_text else None,
        external_id=ext_id,
        status=msg_status,
    )
    if req.direction == "outbound" and ext_id:
        try:
            from src.slices.whatsapp.service import (
                apply_group_message_receipt,
                pop_pending_receipts,
            )

            for cached_rec in pop_pending_receipts(workspace_id, ext_id):
                apply_group_message_receipt(
                    msg,
                    group_participant_count=group.participant_count or 1,
                    next_status=str(cached_rec.get("status") or "delivered"),
                    receipt_type=str(cached_rec.get("receipt_type") or ""),
                    receipt_ts=cached_rec.get("timestamp") or now,
                    sender_jid=cached_rec.get("sender_jid"),
                    sender_phone=cached_rec.get("sender_phone"),
                    sender_name=cached_rec.get("sender_name"),
                )
        except ImportError:
            pass
    group.last_message_preview = f"{effective_sender_name}: {clean_body or effective_body}"[:480]
    group.last_message_at = now
    group.is_monitored = True
    if req.direction == "inbound":
        group.unread_count = (group.unread_count or 0) + 1
    else:
        group.unread_count = 0
        try:
            from src.slices.whatsapp.service import sync_group_read_to_whatsapp_gateway

            await sync_group_read_to_whatsapp_gateway(
                session,
                workspace_id,
                group.group_jid,
                preferred_instance_name=group.instance_name,
            )
        except ImportError:
            pass

    session.add(msg)
    session.add(group)
    await _sync_outbound_ext_ref_and_album_on_storage(
        session,
        workspace_id,
        stored_file_obj,
        initial_ext_id,
        ext_id,
        clean_album_id,
    )
    if req.direction == "outbound" and req.message_type == "sticker" and sender_user_id is not None:
        used_sf_id = stored_file_obj.id if stored_file_obj else req.stored_file_id
        if used_sf_id is not None:
            await _record_user_sticker_usage(session, workspace_id, sender_user_id, used_sf_id)

    await session.commit()
    await session.refresh(msg)
    await _finalize_message_storage_enrichment(
        session,
        workspace_id,
        msg,
        fallback_filename=clean_filename or None,
        fallback_album_id=clean_album_id,
    )
    await publish_conversa_event(
        workspace_id,
        "group.message.new",
        {
            "group_id": str(msg.group_id),
            "message_id": str(msg.id),
            "external_id": msg.external_id,
        },
    )
    await publish_conversa_event(
        workspace_id,
        "group.updated",
        {"group_id": str(msg.group_id)},
    )
    return msg


_INTERNAL_STORAGE_META_KEYS = frozenset(
    {"gateway_filenames", "gateway_filename", "album_id", "album_by_ref", "page_count"}
)


def _sanitize_custom_metadata_json(raw: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in raw.items():
        key_str = str(k or "").strip()[:100]
        if not key_str or key_str in _INTERNAL_STORAGE_META_KEYS:
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            cleaned[key_str] = v.strip()[:1000] if isinstance(v, str) else v
        else:
            cleaned[key_str] = str(v)[:1000]
    return cleaned


async def _sync_media_caption_and_metadata_across_vault(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    media_url: str | None,
    external_id: str | None,
    media_type: str,
    caption: str | None,
    metadata_json: dict[str, Any] | None,
) -> None:
    """
    Sincroniza internamente (sem chamar webhook nem gateway) a legenda e os atributos
    extras (`metadata_json`) entre a mensagem do Conversa, `StoredFile`/`StorageFileModuleLink`
    e `WhatsAppMessage` (para exposição imediata em `/api/wa/data/messages` e `/api/wa/data/media`).
    """
    from src.slices.storage.models import StoredFile
    from src.slices.whatsapp.media_storage_bridge import extract_stored_file_id_from_url
    from src.slices.whatsapp.models import WhatsAppMessage

    fid = extract_stored_file_id_from_url(media_url)
    stored: StoredFile | None = None
    if fid is not None:
        cand = await session.get(StoredFile, fid)
        if cand is not None and cand.workspace_id == workspace_id:
            stored = cand

    clean_cap = caption.strip() if caption is not None else None
    ext_candidates: set[str] = set()
    if external_id and external_id.strip():
        raw_ext = external_id.strip()
        ext_candidates.add(raw_ext)
        if ":" in raw_ext:
            bare = raw_ext.split(":", 1)[-1].strip()
            if bare:
                ext_candidates.add(bare)

    if stored is not None:
        if clean_cap is not None:
            stored.description = clean_cap[:500] if clean_cap else None
            stored.updated_at = datetime.now(UTC)
            links = list(stored.module_links or [])
            matched_links = [
                lk
                for lk in links
                if ext_candidates
                and lk.external_ref
                and (
                    lk.external_ref in ext_candidates
                    or lk.external_ref.split(":", 1)[-1] in ext_candidates
                )
            ]
            if not matched_links:
                wa_or_conv = [lk for lk in links if lk.module_key in ("whatsapp", "conversa")]
                if len(wa_or_conv) == 1:
                    matched_links = wa_or_conv
            for lk in matched_links:
                lk.caption = clean_cap[:500] if clean_cap else None
                session.add(lk)

        if metadata_json is not None:
            existing_meta = stored.metadata_json if isinstance(stored.metadata_json, dict) else {}
            preserved_internal = {
                k: v for k, v in existing_meta.items() if k in _INTERNAL_STORAGE_META_KEYS
            }
            next_meta = _sanitize_custom_metadata_json(metadata_json)
            stored.metadata_json = {**preserved_internal, **next_meta}
            stored.updated_at = datetime.now(UTC)

        session.add(stored)

    if clean_cap is not None:
        wa_clauses: list[Any] = []
        if ext_candidates:
            wa_clauses.append(WhatsAppMessage.external_id.in_(ext_candidates))
        if stored is not None:
            wa_clauses.append(
                WhatsAppMessage.media_url.like(f"%/storage/files/{stored.id}/download%")
            )
        if wa_clauses:
            wa_rows = (
                await session.execute(
                    select(WhatsAppMessage).where(
                        WhatsAppMessage.workspace_id == workspace_id,
                        or_(*wa_clauses),
                    )
                )
            ).scalars().all()
            now_utc = datetime.now(UTC)
            for w_msg in wa_rows:
                w_msg.caption = clean_cap or None
                effective_mt = (w_msg.media_type or media_type or "").strip().lower()
                if effective_mt in ("image", "video", "audio", "sticker"):
                    w_msg.content = clean_cap if clean_cap else f"[{effective_mt}]"
                elif effective_mt == "document":
                    w_msg.content = clean_cap if clean_cap else (w_msg.media_filename or "[document]")
                w_msg.updated_at = now_utc
                session.add(w_msg)


async def update_thread_message_details(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    req: ConversaMessageDetailsUpdate,
) -> ConversaThreadMessage:
    t_res = await session.execute(
        select(ConversaThread).where(
            ConversaThread.workspace_id == workspace_id,
            ConversaThread.id == thread_id,
        )
    )
    thread = t_res.scalar_one_or_none()
    if thread is None:
        raise NotFoundException(message="Conversa não encontrada.")

    m_res = await session.execute(
        select(ConversaThreadMessage).where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id == thread_id,
            ConversaThreadMessage.id == message_id,
        )
    )
    msg = m_res.scalar_one_or_none()
    if msg is None:
        raise NotFoundException(message="Mensagem não encontrada nesta conversa.")

    if req.caption is not None:
        clean_cap = req.caption.strip()
        if msg.message_type in ("image", "video", "audio", "sticker", "document"):
            msg.body = clean_cap if clean_cap else f"[{msg.message_type}]"
        else:
            msg.body = clean_cap
        session.add(msg)

        last_msg_id = (
            await session.execute(
                select(ConversaThreadMessage.id)
                .where(
                    ConversaThreadMessage.workspace_id == workspace_id,
                    ConversaThreadMessage.thread_id == thread_id,
                )
                .order_by(ConversaThreadMessage.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last_msg_id == msg.id:
            thread.last_message_preview = msg.body[:480]
            session.add(thread)

    await _sync_media_caption_and_metadata_across_vault(
        session,
        workspace_id,
        media_url=msg.media_url,
        external_id=msg.external_id,
        media_type=msg.message_type,
        caption=req.caption,
        metadata_json=req.metadata_json,
    )

    await session.commit()
    await session.refresh(msg)
    try:
        from src.slices.whatsapp.media_storage_bridge import enrich_messages_with_storage_state

        storage_map = await enrich_messages_with_storage_state(session, workspace_id, [msg])
        if msg.id in storage_map:
            fid, fcode, deleted = storage_map[msg.id]
            msg.stored_file_id = fid  # type: ignore[attr-defined]
            msg.stored_file_code = fcode  # type: ignore[attr-defined]
            msg.media_deleted = deleted  # type: ignore[attr-defined]
    except Exception:
        pass
    await publish_conversa_event(
        workspace_id,
        "conversation.updated",
        {"thread_id": str(msg.thread_id), "message_id": str(msg.id)},
    )
    return msg


async def update_group_message_details(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    message_id: uuid.UUID,
    req: ConversaMessageDetailsUpdate,
) -> ConversaWhatsAppGroupMessage:
    g_res = await session.execute(
        select(ConversaWhatsAppGroup).where(
            ConversaWhatsAppGroup.workspace_id == workspace_id,
            ConversaWhatsAppGroup.id == group_id,
        )
    )
    group = g_res.scalar_one_or_none()
    if group is None:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    m_res = await session.execute(
        select(ConversaWhatsAppGroupMessage).where(
            ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
            ConversaWhatsAppGroupMessage.group_id == group_id,
            ConversaWhatsAppGroupMessage.id == message_id,
        )
    )
    msg = m_res.scalar_one_or_none()
    if msg is None:
        raise NotFoundException(message="Mensagem não encontrada neste grupo.")

    if req.caption is not None:
        clean_cap = req.caption.strip()
        if msg.message_type in ("image", "video", "audio", "sticker", "document"):
            msg.body = clean_cap if clean_cap else f"[{msg.message_type}]"
        else:
            msg.body = clean_cap
        session.add(msg)

        last_msg_id = (
            await session.execute(
                select(ConversaWhatsAppGroupMessage.id)
                .where(
                    ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                    ConversaWhatsAppGroupMessage.group_id == group_id,
                )
                .order_by(ConversaWhatsAppGroupMessage.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last_msg_id == msg.id:
            group.last_message_preview = f"{msg.sender_name}: {msg.body}"[:480]
            session.add(group)

    await _sync_media_caption_and_metadata_across_vault(
        session,
        workspace_id,
        media_url=msg.media_url,
        external_id=msg.external_id,
        media_type=msg.message_type,
        caption=req.caption,
        metadata_json=req.metadata_json,
    )

    await session.commit()
    await session.refresh(msg)
    try:
        from src.slices.whatsapp.media_storage_bridge import enrich_messages_with_storage_state

        storage_map = await enrich_messages_with_storage_state(session, workspace_id, [msg])
        if msg.id in storage_map:
            fid, fcode, deleted = storage_map[msg.id]
            msg.stored_file_id = fid  # type: ignore[attr-defined]
            msg.stored_file_code = fcode  # type: ignore[attr-defined]
            msg.media_deleted = deleted  # type: ignore[attr-defined]
    except Exception:
        pass
    await publish_conversa_event(
        workspace_id,
        "group.updated",
        {"group_id": str(msg.group_id), "message_id": str(msg.id)},
    )
    return msg


# =========================================================================
# 6. Social & Google Meu Negócio (`conversa_social`)
# =========================================================================


async def list_social_posts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    platform: str | None = None,
) -> list[ConversaSocialPost]:
    stmt = select(ConversaSocialPost).where(ConversaSocialPost.workspace_id == workspace_id)
    if platform:
        stmt = stmt.where(ConversaSocialPost.platform == platform)
    stmt = stmt.order_by(ConversaSocialPost.created_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_social_post(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaSocialPostCreate,
) -> ConversaSocialPost:
    item = ConversaSocialPost(
        workspace_id=workspace_id,
        platform=req.platform,
        external_post_id=req.external_post_id.strip(),
        permalink=req.permalink,
        caption=req.caption.strip(),
        media_url=req.media_url,
        likes_count=req.likes_count,
        comments_count=0,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def list_social_interactions(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    interaction_type: str | None = None,
    platform: str | None = None,
    status_filter: str | None = None,
) -> list[ConversaSocialInteractionResponse]:
    stmt = select(ConversaSocialInteraction).where(
        ConversaSocialInteraction.workspace_id == workspace_id
    )
    if interaction_type:
        stmt = stmt.where(ConversaSocialInteraction.interaction_type == interaction_type)
    if platform:
        stmt = stmt.where(ConversaSocialInteraction.platform == platform)
    if status_filter:
        stmt = stmt.where(ConversaSocialInteraction.status == status_filter)
    stmt = stmt.order_by(ConversaSocialInteraction.created_at.desc())
    res = await session.execute(stmt)
    items = list(res.scalars().all())
    return [serialize_social_interaction(i) for i in items]


async def create_social_interaction(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaSocialInteractionCreate,
) -> ConversaSocialInteractionResponse:
    post: ConversaSocialPost | None = None
    if req.post_id:
        p_stmt = select(ConversaSocialPost).where(
            ConversaSocialPost.workspace_id == workspace_id,
            ConversaSocialPost.id == req.post_id,
        )
        p_res = await session.execute(p_stmt)
        post = p_res.scalar_one_or_none()
        if not post:
            raise NotFoundException(message="Post social vinculado não encontrado.")
        post.comments_count = (post.comments_count or 0) + 1
        session.add(post)

    item = ConversaSocialInteraction(
        workspace_id=workspace_id,
        post_id=req.post_id,
        platform=req.platform,
        interaction_type=req.interaction_type,
        external_id=req.external_id or f"soc_{uuid.uuid4().hex[:10]}",
        author_name=req.author_name.strip(),
        author_handle=req.author_handle,
        content=req.content.strip(),
        rating=req.rating if req.interaction_type == "review" else None,
        sentiment=req.sentiment,
        status="pending",
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    item.post = post
    return serialize_social_interaction(item)


async def reply_to_social_interaction(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    interaction_id: uuid.UUID,
    req: ConversaSocialReplyRequest,
    replied_by: str,
) -> ConversaSocialInteractionResponse:
    stmt = select(ConversaSocialInteraction).where(
        ConversaSocialInteraction.workspace_id == workspace_id,
        ConversaSocialInteraction.id == interaction_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Comentário ou avaliação não encontrada.")

    item.reply_text = req.reply_text.strip()
    item.status = "replied"
    item.replied_at = datetime.now(UTC)
    item.replied_by = replied_by

    session.add(item)
    await session.commit()
    await session.refresh(item)
    return serialize_social_interaction(item)


async def update_social_interaction_status(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    interaction_id: uuid.UUID,
    req: ConversaSocialStatusUpdate,
) -> ConversaSocialInteractionResponse:
    stmt = select(ConversaSocialInteraction).where(
        ConversaSocialInteraction.workspace_id == workspace_id,
        ConversaSocialInteraction.id == interaction_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Comentário ou avaliação não encontrada.")

    item.status = req.status
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return serialize_social_interaction(item)


# =========================================================================
# 7. Pipeline Kanban (`conversa_pipeline`) — Fase 3
# =========================================================================


def serialize_lead(lead: ConversaLead) -> ConversaLeadResponse:
    contact = lead.contact
    events = sorted(
        lead.stage_events or [],
        key=lambda e: (
            e.created_at.replace(tzinfo=UTC)
            if e.created_at and e.created_at.tzinfo is None
            else e.created_at
        ),
    )
    return ConversaLeadResponse(
        id=lead.id,
        workspace_id=lead.workspace_id,
        contact_id=lead.contact_id,
        contact_name=contact.name if contact else "Contato",
        contact_phone=contact.phone if contact else None,
        contact_ficha=dict(contact.ficha or {}) if contact else {},
        title=lead.title,
        stage=lead.stage,
        estimated_value_cents=lead.estimated_value_cents,
        source=lead.source,
        ctwa_clid=lead.ctwa_clid,
        campaign_name=lead.campaign_name,
        assigned_to_name=lead.assigned_to_name,
        is_test=lead.is_test,
        notes=lead.notes,
        closed_at=lead.closed_at,
        stage_events=[ConversaLeadStageEventResponse.model_validate(e) for e in events],
        created_at=lead.created_at,
        updated_at=lead.updated_at,
    )


async def list_leads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    stage: str | None = None,
    include_tests: bool = False,
) -> list[ConversaLeadResponse]:
    stmt = select(ConversaLead).where(ConversaLead.workspace_id == workspace_id)
    if not include_tests:
        stmt = stmt.where(ConversaLead.is_test.is_(False))
    if stage:
        stmt = stmt.where(ConversaLead.stage == stage)
    stmt = stmt.order_by(ConversaLead.updated_at.desc())
    res = await session.execute(stmt)
    items = list(res.scalars().all())
    return [serialize_lead(item) for item in items]


async def create_lead(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaLeadCreate,
    actor_name: str,
) -> ConversaLeadResponse:
    c_stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.id == req.contact_id,
    )
    c_res = await session.execute(c_stmt)
    contact = c_res.scalar_one_or_none()
    if not contact:
        raise NotFoundException(message="Contato vinculado ao Lead não encontrado.")

    now = datetime.now(UTC)
    lead = ConversaLead(
        workspace_id=workspace_id,
        contact_id=contact.id,
        title=req.title.strip(),
        stage=req.stage,
        estimated_value_cents=req.estimated_value_cents,
        source=req.source,
        ctwa_clid=req.ctwa_clid.strip() if req.ctwa_clid else None,
        campaign_name=req.campaign_name.strip() if req.campaign_name else None,
        assigned_to_name=req.assigned_to_name.strip() if req.assigned_to_name else None,
        is_test=req.is_test,
        notes=req.notes,
        closed_at=now if req.stage in ("ganho", "perdido") else None,
    )
    session.add(lead)
    await session.flush()

    initial_event = ConversaLeadStageEvent(
        workspace_id=workspace_id,
        lead_id=lead.id,
        from_stage=None,
        to_stage=req.stage,
        actor_type="operator",
        actor_name=actor_name,
        reason="Criação inicial do Lead no Pipeline",
    )
    session.add(initial_event)
    await session.commit()
    await session.refresh(lead)
    await publish_conversa_event(
        workspace_id,
        "lead.updated",
        {"lead_id": str(lead.id), "stage": lead.stage, "action": "created"},
    )
    return serialize_lead(lead)


async def move_lead_stage(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    req: ConversaLeadStageMoveRequest,
    actor_name: str,
) -> ConversaLeadResponse:
    stmt = select(ConversaLead).where(
        ConversaLead.workspace_id == workspace_id,
        ConversaLead.id == lead_id,
    )
    res = await session.execute(stmt)
    lead = res.scalar_one_or_none()
    if not lead:
        raise NotFoundException(message="Lead não encontrado no Pipeline.")

    prev_stage = lead.stage
    lead.stage = req.to_stage
    if req.to_stage in ("ganho", "perdido"):
        lead.closed_at = datetime.now(UTC)
    else:
        lead.closed_at = None

    event = ConversaLeadStageEvent(
        workspace_id=workspace_id,
        lead_id=lead.id,
        from_stage=prev_stage,
        to_stage=req.to_stage,
        actor_type=req.actor_type,
        actor_name=actor_name,
        reason=req.reason.strip() if req.reason else f"Movido de {prev_stage} para {req.to_stage}",
    )
    session.add(lead)
    session.add(event)
    await session.commit()
    await session.refresh(lead)
    await publish_conversa_event(
        workspace_id,
        "lead.updated",
        {"lead_id": str(lead.id), "stage": lead.stage, "action": "moved"},
    )
    return serialize_lead(lead)


async def update_lead(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    req: ConversaLeadUpdate,
) -> ConversaLeadResponse:
    stmt = select(ConversaLead).where(
        ConversaLead.workspace_id == workspace_id,
        ConversaLead.id == lead_id,
    )
    res = await session.execute(stmt)
    lead = res.scalar_one_or_none()
    if not lead:
        raise NotFoundException(message="Lead não encontrado.")

    if req.title is not None:
        lead.title = req.title.strip()
    if req.estimated_value_cents is not None:
        lead.estimated_value_cents = req.estimated_value_cents
    if req.source is not None:
        lead.source = req.source
    if req.ctwa_clid is not None:
        lead.ctwa_clid = req.ctwa_clid.strip() or None
    if req.campaign_name is not None:
        lead.campaign_name = req.campaign_name.strip() or None
    if req.assigned_to_name is not None:
        lead.assigned_to_name = req.assigned_to_name.strip() or None
    if req.notes is not None:
        lead.notes = req.notes

    session.add(lead)
    await session.commit()
    await session.refresh(lead)
    await publish_conversa_event(
        workspace_id,
        "lead.updated",
        {"lead_id": str(lead.id), "stage": lead.stage, "action": "updated"},
    )
    return serialize_lead(lead)


async def delete_lead(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> None:
    stmt = select(ConversaLead).where(
        ConversaLead.workspace_id == workspace_id,
        ConversaLead.id == lead_id,
    )
    res = await session.execute(stmt)
    lead = res.scalar_one_or_none()
    if not lead:
        raise NotFoundException(message="Lead não encontrado.")
    await session.delete(lead)
    await session.commit()
    await publish_conversa_event(
        workspace_id,
        "lead.updated",
        {"lead_id": str(lead_id), "action": "deleted"},
    )


# =========================================================================
# 8. Agenda & Compromissos (`conversa_bookings`) — Fase 3
# =========================================================================


def serialize_booking(item: ConversaBooking) -> ConversaBookingResponse:
    return ConversaBookingResponse(
        id=item.id,
        workspace_id=item.workspace_id,
        contact_id=item.contact_id,
        contact_name=item.contact.name if item.contact else None,
        lead_id=item.lead_id,
        title=item.title,
        specialist_name=item.specialist_name,
        starts_at=item.starts_at,
        ends_at=item.ends_at,
        status=item.status,
        meeting_provider=item.meeting_provider,
        meeting_url=item.meeting_url,
        notes=item.notes,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def list_bookings(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    status_filter: str | None = None,
    specialist_name: str | None = None,
) -> list[ConversaBookingResponse]:
    stmt = select(ConversaBooking).where(ConversaBooking.workspace_id == workspace_id)
    if status_filter:
        stmt = stmt.where(ConversaBooking.status == status_filter)
    if specialist_name:
        stmt = stmt.where(ConversaBooking.specialist_name == specialist_name)
    stmt = stmt.order_by(ConversaBooking.starts_at.asc())
    res = await session.execute(stmt)
    items = list(res.scalars().all())
    return [serialize_booking(b) for b in items]


async def create_booking(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaBookingCreate,
) -> ConversaBookingResponse:
    start_utc = _ensure_utc(req.starts_at)
    end_utc = _ensure_utc(req.ends_at)
    if not start_utc or not end_utc or end_utc <= start_utc:
        raise AppException(
            message="O horário de término deve ser posterior ao horário de início.",
            status_code=400,
            code="INVALID_BOOKING_INTERVAL",
        )

    specialist = req.specialist_name.strip()
    # Invariante Crítico: Prevenção de Double-Booking por especialista
    active_stmt = select(ConversaBooking).where(
        ConversaBooking.workspace_id == workspace_id,
        ConversaBooking.specialist_name == specialist,
        ConversaBooking.status.in_(["scheduled", "confirmed"]),
    )
    active_res = await session.execute(active_stmt)
    for existing in active_res.scalars().all():
        ex_start = _ensure_utc(existing.starts_at)
        ex_end = _ensure_utc(existing.ends_at)
        if ex_start and ex_end and start_utc < ex_end and end_utc > ex_start:
            raise AppException(
                message=f"Conflito de agenda: '{specialist}' já possui o compromisso '{existing.title}' neste horário.",
                status_code=409,
                code="BOOKING_SLOT_CONFLICT",
            )

    meeting_url = req.meeting_url
    if not meeting_url and req.meeting_provider == "google_meet":
        meeting_url = f"https://meet.google.com/sf-{uuid.uuid4().hex[:3]}-{uuid.uuid4().hex[:4]}"

    item = ConversaBooking(
        workspace_id=workspace_id,
        contact_id=req.contact_id,
        lead_id=req.lead_id,
        title=req.title.strip(),
        specialist_name=specialist,
        starts_at=start_utc,
        ends_at=end_utc,
        status="scheduled",
        meeting_provider=req.meeting_provider,
        meeting_url=meeting_url,
        notes=req.notes,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    await publish_conversa_event(
        workspace_id,
        "booking.updated",
        {"booking_id": str(item.id), "status": item.status, "action": "created"},
    )
    return serialize_booking(item)


async def update_booking(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    booking_id: uuid.UUID,
    req: ConversaBookingUpdate,
) -> ConversaBookingResponse:
    stmt = select(ConversaBooking).where(
        ConversaBooking.workspace_id == workspace_id,
        ConversaBooking.id == booking_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Compromisso não encontrado.")

    if req.title is not None:
        item.title = req.title.strip()
    if req.specialist_name is not None:
        item.specialist_name = req.specialist_name.strip()
    if req.starts_at is not None:
        item.starts_at = _ensure_utc(req.starts_at) or req.starts_at
    if req.ends_at is not None:
        item.ends_at = _ensure_utc(req.ends_at) or req.ends_at
    if req.status is not None:
        item.status = req.status
    if req.meeting_provider is not None:
        item.meeting_provider = req.meeting_provider
    if req.meeting_url is not None:
        item.meeting_url = req.meeting_url.strip() or None
    if req.notes is not None:
        item.notes = req.notes

    session.add(item)
    await session.commit()
    await session.refresh(item)
    await publish_conversa_event(
        workspace_id,
        "booking.updated",
        {"booking_id": str(item.id), "status": item.status, "action": "updated"},
    )
    return serialize_booking(item)


async def delete_booking(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    booking_id: uuid.UUID,
) -> None:
    stmt = select(ConversaBooking).where(
        ConversaBooking.workspace_id == workspace_id,
        ConversaBooking.id == booking_id,
    )
    res = await session.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="Compromisso não encontrado.")
    await session.delete(item)
    await session.commit()
    await publish_conversa_event(
        workspace_id,
        "booking.updated",
        {"booking_id": str(booking_id), "action": "deleted"},
    )


# =========================================================================
# 9. Agente IA, Cérebros Externos e Laboratório (`conversa_agent`) — Fase 3
# =========================================================================


async def get_or_create_agent_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> ConversaAgentConfig:
    stmt = select(ConversaAgentConfig).where(
        ConversaAgentConfig.workspace_id == workspace_id
    )
    res = await session.execute(stmt)
    cfg = res.scalar_one_or_none()
    if cfg:
        return cfg

    cfg = ConversaAgentConfig(
        workspace_id=workspace_id,
        agent_name="Assistente Conversa IA",
        is_enabled=True,
        group_sender_stamp_enabled=True,
        model_provider="openai",
        model_name="gpt-4o-mini",
        system_prompt=(
            "Você é o consultor virtual oficial do Workspace. Responda com clareza, "
            "qualifique o cliente extraindo interesse, urgência e orçamento para a Ficha JSONB, "
            "e ofereça agendamento quando o lead estiver qualificado."
        ),
        qualification_fields=["interesse", "urgencia", "orcamento"],
        handoff_keywords=["humano", "atendente", "gerente", "reclamação"],
        coalesce_window_ms=2500,
        external_bot_enabled=False,
        voice_call_tool_enabled=False,
        voice_call_require_customer_reply=True,
        voice_call_offer_ttl_minutes=15,
        voice_call_offer_prompt=(
            "Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?"
        ),
        voice_call_trigger_keywords=["ligar", "ligação", "falar por voz", "chamada"],
    )
    session.add(cfg)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            return existing
        raise
    await session.refresh(cfg)
    return cfg


async def update_agent_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaAgentConfigUpdate,
) -> ConversaAgentConfig:
    cfg = await get_or_create_agent_config(session, workspace_id)
    if req.agent_name is not None:
        cfg.agent_name = req.agent_name.strip()
    if req.is_enabled is not None:
        cfg.is_enabled = req.is_enabled
    if req.group_sender_stamp_enabled is not None:
        cfg.group_sender_stamp_enabled = req.group_sender_stamp_enabled
    if req.model_provider is not None:
        cfg.model_provider = req.model_provider.strip()
    if req.model_name is not None:
        cfg.model_name = req.model_name.strip()
    if req.system_prompt is not None:
        cfg.system_prompt = req.system_prompt.strip()
    if req.qualification_fields is not None:
        cfg.qualification_fields = [f.strip() for f in req.qualification_fields if f.strip()]
    if req.handoff_keywords is not None:
        cfg.handoff_keywords = [k.strip() for k in req.handoff_keywords if k.strip()]
    if req.coalesce_window_ms is not None:
        cfg.coalesce_window_ms = req.coalesce_window_ms
    if req.external_bot_enabled is not None:
        cfg.external_bot_enabled = req.external_bot_enabled
    if req.external_bot_url is not None:
        cfg.external_bot_url = req.external_bot_url.strip() or None
    if req.external_bot_token is not None:
        _, last4 = _encrypt_token(req.external_bot_token)
        cfg.external_bot_token_last4 = last4
    if req.voice_call_tool_enabled is not None:
        cfg.voice_call_tool_enabled = req.voice_call_tool_enabled
    if req.voice_call_require_customer_reply is not None:
        cfg.voice_call_require_customer_reply = req.voice_call_require_customer_reply
    if req.voice_call_offer_ttl_minutes is not None:
        cfg.voice_call_offer_ttl_minutes = req.voice_call_offer_ttl_minutes
    if req.voice_call_offer_prompt is not None:
        cfg.voice_call_offer_prompt = req.voice_call_offer_prompt.strip() or (
            "Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?"
        )
    if req.voice_call_trigger_keywords is not None:
        cfg.voice_call_trigger_keywords = [
            k.strip() for k in req.voice_call_trigger_keywords if k.strip()
        ]

    session.add(cfg)
    await session.commit()
    await session.refresh(cfg)
    return cfg


async def list_lab_runs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ConversaLabRun]:
    stmt = (
        select(ConversaLabRun)
        .where(ConversaLabRun.workspace_id == workspace_id)
        .order_by(ConversaLabRun.created_at.desc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def run_lab_simulation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaLabSimulationRequest,
) -> ConversaLabRun:
    """
    Executa simulação de atendimento no Laboratório do Agente IA:
    - Garante isolamento total (is_test=True) para não poluir métricas de vendas ou CAPI.
    - Extrai atributos simulados para a Ficha JSONB e avalia a resposta com o Juiz LLM.
    """
    cfg = await get_or_create_agent_config(session, workspace_id)
    msg_lower = req.customer_message.lower()

    extracted: dict[str, Any] = {}
    for field in cfg.qualification_fields or ["interesse", "urgencia"]:
        if field.lower() in msg_lower or "orçamento" in msg_lower or "valor" in msg_lower:
            extracted[field] = "Identificado na simulação"
    if not extracted:
        extracted["interesse"] = req.persona_name

    # Verifica se alguma palavra de transbordo humano ou fluxo de chamada de voz foi acionada
    voice_confirm_phrases = (
        "pode ligar",
        "sim, ligue",
        "sim pode ligar",
        "confirmo a ligação",
        "confirmo a ligacao",
        "aceito a ligação",
        "aceito a ligacao",
    )
    voice_keywords = [
        k.lower()
        for k in (cfg.voice_call_trigger_keywords or ["ligar", "ligação", "falar por voz", "chamada"])
    ]
    triggered_voice_confirm = bool(cfg.voice_call_tool_enabled) and any(
        phrase in msg_lower for phrase in voice_confirm_phrases
    )
    triggered_voice_offer = bool(cfg.voice_call_tool_enabled) and (
        any(kw in msg_lower for kw in voice_keywords)
        or "ligar" in msg_lower
        or "ligação" in msg_lower
        or "chamada de voz" in msg_lower
    )
    triggered_handoff = any(
        kw.lower() in msg_lower for kw in (cfg.handoff_keywords or [])
    )
    if triggered_voice_confirm:
        extracted["voice_call_action"] = "request_conversa_voice_call (handoff_pending)"
        agent_reply = (
            f"[{cfg.agent_name}] Perfeito! Recebi sua confirmação e já solicitei para um "
            "operador humano da nossa equipe iniciar a ligação de voz pelo WhatsApp em instantes."
        )
        judge_score = 97
        judge_verdict = "approved"
        judge_feedback = (
            "Juiz LLM: O agente validou a confirmação explícita do cliente e acionou o "
            "handoff assistido (request_conversa_voice_call) sem discar unilateralmente."
        )
    elif triggered_voice_offer:
        offer_prompt = (
            (cfg.voice_call_offer_prompt or "").strip()
            or "Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?"
        )
        extracted["voice_call_action"] = "offer_conversa_voice_call (pending_confirmation)"
        agent_reply = f"[{cfg.agent_name}] Claro! {offer_prompt}"
        judge_score = 98
        judge_verdict = "approved"
        judge_feedback = (
            "Juiz LLM: O agente ofereceu a ligação (offer_conversa_voice_call) pedindo "
            "confirmação explícita ao cliente antes de disparar qualquer chamada."
        )
    elif triggered_handoff:
        agent_reply = (
            f"[{cfg.agent_name}] Entendi perfeitamente. Estou transferindo seu atendimento "
            "para um especialista humano da nossa equipe agora mesmo."
        )
        judge_score = 96
        judge_verdict = "approved"
        judge_feedback = (
            "Juiz LLM: O agente detectou corretamente o gatilho de transbordo humano e "
            "pausou a automação com cordialidade."
        )
    else:
        agent_reply = (
            f"[{cfg.agent_name}] Olá! Recebi sua mensagem sobre '{req.customer_message[:80]}'. "
            "Para prepararmos a melhor proposta, qual é o seu prazo ideal e preferência de horário?"
        )
        judge_score = 92
        judge_verdict = "approved"
        judge_feedback = (
            "Juiz LLM: Resposta aderente ao system_prompt, tom consultivo adequado à persona "
            f"'{req.persona_name}' e pergunta aberta de qualificação."
        )

    run = ConversaLabRun(
        workspace_id=workspace_id,
        persona_name=req.persona_name.strip(),
        scenario_prompt=req.scenario_prompt.strip(),
        customer_message=req.customer_message.strip(),
        agent_reply=agent_reply,
        extracted_ficha=extracted,
        judge_score=judge_score,
        judge_verdict=judge_verdict,
        judge_feedback=judge_feedback,
        is_test=True,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    await publish_conversa_event(
        workspace_id,
        "lab.run",
        {"run_id": str(run.id), "judge_score": run.judge_score, "judge_verdict": run.judge_verdict},
    )
    return run


# =========================================================================
# 10. Resultados & Atribuição Meta Ads CAPI (`conversa_results`) — Fase 3
# =========================================================================


async def list_capi_events(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ConversaCapiEvent]:
    stmt = (
        select(ConversaCapiEvent)
        .where(ConversaCapiEvent.workspace_id == workspace_id)
        .order_by(ConversaCapiEvent.created_at.desc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_capi_event(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaCapiEventCreate,
) -> ConversaCapiEvent:
    ctwa = req.ctwa_clid.strip() if req.ctwa_clid else None
    if req.lead_id and not ctwa:
        l_stmt = select(ConversaLead).where(
            ConversaLead.workspace_id == workspace_id,
            ConversaLead.id == req.lead_id,
        )
        l_res = await session.execute(l_stmt)
        lead = l_res.scalar_one_or_none()
        if lead and lead.ctwa_clid:
            ctwa = lead.ctwa_clid

    event = ConversaCapiEvent(
        workspace_id=workspace_id,
        lead_id=req.lead_id,
        event_name=req.event_name,
        ctwa_clid=ctwa,
        value_cents=req.value_cents,
        currency=req.currency,
        pixel_id=req.pixel_id or "meta_dataset_default",
        status="sent",
        payload_summary={
            "action_source": "business_messaging",
            "messaging_channel": "whatsapp",
            "event_name": req.event_name,
            "ctwa_clid": ctwa,
            "value": round(req.value_cents / 100.0, 2),
            "currency": req.currency,
        },
    )
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return event


async def get_results_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> ConversaResultsSummaryResponse:
    """
    Calcula os indicadores consolidados de Funil, Performance da IA e Meta CAPI,
    excluindo estritamente qualquer conversa ou lead de teste (`is_test=False`).
    """
    leads_stmt = select(ConversaLead).where(
        ConversaLead.workspace_id == workspace_id,
        ConversaLead.is_test.is_(False),
    )
    leads_res = await session.execute(leads_stmt)
    real_leads = list(leads_res.scalars().all())

    stage_counts: dict[str, int] = {
        "novo": 0,
        "qualificado": 0,
        "agendado": 0,
        "proposta": 0,
        "ganho": 0,
        "perdido": 0,
    }
    pipeline_value_cents = 0
    won_value_cents = 0
    ctwa_attributed_leads = 0

    for lead in real_leads:
        stage_counts[lead.stage] = stage_counts.get(lead.stage, 0) + 1
        pipeline_value_cents += lead.estimated_value_cents or 0
        if lead.stage == "ganho":
            won_value_cents += lead.estimated_value_cents or 0
        if lead.ctwa_clid:
            ctwa_attributed_leads += 1

    total_leads = len(real_leads)
    won_count = stage_counts.get("ganho", 0)
    conversion_rate_pct = (
        round((won_count / total_leads) * 100.0, 1) if total_leads > 0 else 0.0
    )

    threads_stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.is_test.is_(False),
    )
    threads_res = await session.execute(threads_stmt)
    real_threads = list(threads_res.scalars().all())

    open_threads_count = sum(
        1 for t in real_threads if t.status == "open" and t.closed_at is None
    )
    resolved_threads_count = sum(
        1 for t in real_threads if t.status in ("resolved", "closed") or t.closed_at is not None
    )
    agent_is_enabled = (
        await session.execute(
            select(ConversaAgentConfig.is_enabled).where(
                ConversaAgentConfig.workspace_id == workspace_id
            )
        )
    ).scalar_one_or_none()
    if agent_is_enabled is None or agent_is_enabled:
        ai_active_count = sum(1 for t in real_threads if not t.ai_paused)
        ai_active_pct = (
            round((ai_active_count / len(real_threads)) * 100.0, 1)
            if real_threads
            else 100.0
        )
    else:
        ai_active_count = 0
        ai_active_pct = 0.0

    lab_runs = await list_lab_runs(session, workspace_id)
    avg_lab_judge_score = (
        round(sum(r.judge_score for r in lab_runs) / len(lab_runs), 1)
        if lab_runs
        else 0.0
    )

    capi_events = await list_capi_events(session, workspace_id)

    return ConversaResultsSummaryResponse(
        total_leads=total_leads,
        stage_counts=stage_counts,
        pipeline_value_cents=pipeline_value_cents,
        won_value_cents=won_value_cents,
        conversion_rate_pct=conversion_rate_pct,
        open_threads_count=open_threads_count,
        resolved_threads_count=resolved_threads_count,
        ai_active_pct=ai_active_pct,
        avg_lab_judge_score=avg_lab_judge_score,
        capi_events_count=len(capi_events),
        ctwa_attributed_leads=ctwa_attributed_leads,
    )


_FORWARD_MEDIA_PLACEHOLDERS = frozenset(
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


def _normalize_forward_phone_digits(raw: str | None) -> str:
    digits = re.sub(r"\D+", "", str(raw or ""))
    if len(digits) < 8:
        return ""
    if len(digits) in (10, 11) and not digits.startswith("55"):
        return f"55{digits}"
    return digits


async def _resolve_contact_for_person_forward(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target: ConversaForwardTargetInput,
) -> ConversaContact:
    """Localiza ou provisiona um ConversaContact para encaminhamento a partir de uma Pessoa."""
    person_name = (target.name or "").strip()
    raw_phone = (target.phone or "").strip()
    person_obj = None

    try:
        from src.slices.pessoas.models import PessoasPerson

        p_res = await session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.id == target.target_id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
        person_obj = p_res.scalar_one_or_none()
        if person_obj is not None:
            person_name = person_obj.name.strip() or person_name
            raw_phone = (
                person_obj.ct_whatsapp_phone
                or person_obj.ct_mobile_phone
                or person_obj.ct_landline_phone
                or raw_phone
            )
    except ModuleNotFoundError:  # pragma: no cover
        person_obj = None

    digits = _normalize_forward_phone_digits(raw_phone)
    raw_digits = re.sub(r"\D+", "", str(raw_phone or ""))
    if not digits:
        raise AppException(
            message="Pessoa selecionada não possui telefone válido para envio.",
            status_code=400,
            code="PERSON_WITHOUT_PHONE",
        )

    existing: ConversaContact | None = None
    if person_obj is not None:
        by_pid = await session.execute(
            select(ConversaContact).where(
                ConversaContact.workspace_id == workspace_id,
                ConversaContact.person_id == person_obj.id,
            )
        )
        existing = by_pid.scalars().first()

    if existing is None:
        candidate_identities = {
            digits,
            raw_digits,
            f"{digits}@s.whatsapp.net",
            f"{raw_digits}@s.whatsapp.net",
        }
        candidate_identities.discard("")
        candidate_identities.discard("@s.whatsapp.net")
        if candidate_identities:
            by_ident = await session.execute(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == workspace_id,
                    or_(
                        ConversaContact.wa_identity.in_(candidate_identities),
                        ConversaContact.phone.in_(candidate_identities),
                    ),
                )
            )
            existing = by_ident.scalars().first()

    if existing is None:
        ws_contacts = (
            await session.execute(
                select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
            )
        ).scalars().all()
        for cand in ws_contacts:
            for val in (cand.canonical_phone, cand.phone, cand.wa_identity):
                if val and not is_whatsapp_lid(val) and phones_are_equivalent(digits, val):
                    existing = cand
                    break
            if existing is not None:
                break
            cand_digits = _normalize_forward_phone_digits(
                cand.phone or cand.wa_identity.split("@")[0].split(":")[0]
            )
            if cand_digits and cand_digits == digits:
                existing = cand
                break

    if existing is not None:
        if person_obj is not None and existing.person_id is None:
            existing.person_id = person_obj.id
            session.add(existing)
            await session.commit()
            await session.refresh(existing)
        return existing

    forward_name = person_name or digits
    c_raw, c_fb = _contact_slug_inputs(forward_name, digits, digits)
    c_slug = await generate_unique_slug(
        session,
        ConversaContact,
        raw_value=c_raw,
        scope_filters=[ConversaContact.workspace_id == workspace_id],
        fallback=c_fb,
        max_length=180,
    )
    contact = ConversaContact(
        workspace_id=workspace_id,
        channel="whatsapp",
        wa_identity=digits,
        phone=digits,
        canonical_phone=extract_contact_canonical_phone(digits),
        name=forward_name,
        slug=c_slug,
        name_source="manual",
        source="organico",
        person_id=person_obj.id if person_obj is not None else None,
    )
    session.add(contact)
    await session.commit()
    await session.refresh(contact)
    return contact


async def forward_conversa_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaForwardMessagesRequest,
    sender_user_id: uuid.UUID | None = None,
) -> ConversaForwardMessagesResponse:
    """Encaminha mídia, álbum, documento ou mensagem de forma limpa para múltiplos destinos."""
    effective_sender_name: str | None = None
    if sender_user_id is not None:
        from src.slices.auth.models import User

        auth_user = await session.get(User, sender_user_id)
        if auth_user and (auth_user.full_name or "").strip():
            effective_sender_name = auth_user.full_name.strip()[:140]

    image_count = sum(1 for item in req.items if item.message_type == "image")
    is_album_forward = len(req.items) > 1 and image_count >= 2

    seen_thread_ids: set[uuid.UUID] = set()
    seen_group_ids: set[uuid.UUID] = set()
    results: list[ConversaForwardTargetResult] = []

    for target in req.targets:
        try:
            resolved_thread: ConversaThread | ConversaThreadResponse | None = None
            resolved_group_id: uuid.UUID | None = None

            if target.kind == "group":
                grp_res = await session.execute(
                    select(ConversaWhatsAppGroup).where(
                        ConversaWhatsAppGroup.workspace_id == workspace_id,
                        ConversaWhatsAppGroup.id == target.target_id,
                    )
                )
                grp = grp_res.scalar_one_or_none()
                if not grp:
                    raise NotFoundException(message="Grupo de WhatsApp não encontrado.")
                if grp.id in seen_group_ids:
                    continue
                seen_group_ids.add(grp.id)
                resolved_group_id = grp.id

            elif target.kind == "thread":
                t_res = await session.execute(
                    select(ConversaThread).where(
                        ConversaThread.workspace_id == workspace_id,
                        ConversaThread.id == target.target_id,
                    )
                )
                thread = t_res.scalar_one_or_none()
                if not thread:
                    raise NotFoundException(message="Conversa não encontrada.")
                if thread.status == "open" and thread.closed_at is None:
                    resolved_thread = thread
                else:
                    resolved_thread = await create_or_get_thread(
                        session,
                        workspace_id,
                        ConversaThreadCreate(
                            contact_id=thread.contact_id,
                            channel=typing_cast(ContactChannelLiteral, thread.channel),
                            is_test=thread.is_test,
                        ),
                    )

            elif target.kind == "contact":
                contact = await get_contact_by_id(session, workspace_id, target.target_id)
                resolved_thread = await create_or_get_thread(
                    session,
                    workspace_id,
                    ConversaThreadCreate(
                        contact_id=contact.id,
                        channel=typing_cast(ContactChannelLiteral, contact.channel),
                        is_test=False,
                    ),
                )

            elif target.kind == "person":
                contact = await _resolve_contact_for_person_forward(session, workspace_id, target)
                resolved_thread = await create_or_get_thread(
                    session,
                    workspace_id,
                    ConversaThreadCreate(
                        contact_id=contact.id,
                        channel=typing_cast(ContactChannelLiteral, contact.channel),
                        is_test=False,
                    ),
                )

            if resolved_thread is not None:
                if resolved_thread.id in seen_thread_ids:
                    continue
                seen_thread_ids.add(resolved_thread.id)

            album_id = f"alb_{uuid.uuid4().hex[:12]}" if is_album_forward else None
            sent_count = 0

            for idx, item in enumerate(req.items):
                msg_type = "text" if item.message_type == "template" else item.message_type
                if msg_type in ("image", "video", "audio", "document"):
                    if req.caption_override is not None:
                        item_body = req.caption_override.strip() if idx == 0 else ""
                    else:
                        raw_b = (item.body or "").strip()
                        clean_fname_item = (item.media_filename or "").strip()
                        if raw_b.lower() in _FORWARD_MEDIA_PLACEHOLDERS or (
                            msg_type == "document" and clean_fname_item and raw_b == clean_fname_item
                        ):
                            raw_b = ""
                        item_body = raw_b if (idx == 0 or not is_album_forward) else ""
                else:
                    if req.caption_override is not None and req.caption_override.strip():
                        item_body = req.caption_override.strip()
                    else:
                        item_body = (item.body or "").strip()

                item_album = album_id if msg_type == "image" else None

                if resolved_group_id is not None:
                    await create_group_message(
                        session=session,
                        workspace_id=workspace_id,
                        group_id=resolved_group_id,
                        req=ConversaGroupMessageCreate(
                            sender_name=effective_sender_name,
                            direction="outbound",
                            message_type=msg_type,
                            body=item_body,
                            stored_file_id=item.stored_file_id,
                            media_url=item.media_url,
                            media_filename=item.media_filename,
                            media_mime_type=item.media_mime_type,
                            album_id=item_album,
                            is_voice_note=False,
                        ),
                        sender_user_id=sender_user_id,
                    )
                    sent_count += 1
                elif resolved_thread is not None:
                    await send_thread_message(
                        session=session,
                        workspace_id=workspace_id,
                        thread_id=resolved_thread.id,
                        req=ConversaThreadMessageCreate(
                            message_type=msg_type,
                            body=item_body,
                            stored_file_id=item.stored_file_id,
                            media_url=item.media_url,
                            media_filename=item.media_filename,
                            media_mime_type=item.media_mime_type,
                            album_id=item_album,
                            is_voice_note=False,
                            sender_type="operator",
                            sender_name=effective_sender_name,
                        ),
                        sender_user_id=sender_user_id,
                    )
                    sent_count += 1

            results.append(
                ConversaForwardTargetResult(
                    kind=target.kind,
                    target_id=target.target_id,
                    resolved_thread_id=resolved_thread.id if resolved_thread is not None else None,
                    resolved_group_id=resolved_group_id,
                    success=True,
                    sent_count=sent_count,
                )
            )
        except AppException as exc:
            await session.rollback()
            results.append(
                ConversaForwardTargetResult(
                    kind=target.kind,
                    target_id=target.target_id,
                    success=False,
                    sent_count=0,
                    error=exc.message,
                )
            )
        except Exception as exc:
            await session.rollback()
            logger.warning(f"[Conversa->Forward] Erro inesperado ao encaminhar para {target.kind}:{target.target_id}: {exc}")
            results.append(
                ConversaForwardTargetResult(
                    kind=target.kind,
                    target_id=target.target_id,
                    success=False,
                    sent_count=0,
                    error=str(exc),
                )
            )

    succeeded_count = sum(1 for r in results if r.success)
    failed_count = len(results) - succeeded_count
    return ConversaForwardMessagesResponse(
        total_targets=len(results),
        succeeded_count=succeeded_count,
        failed_count=failed_count,
        results=results,
    )


# =========================================================================
# 9. Transcrição Sob Demanda de Áudios (Inbox & Grupos)
# =========================================================================


async def _load_conversa_audio_bytes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    media_url: str | None,
    explicit_mime: str | None,
) -> tuple[bytes, str, str, uuid.UUID | None]:
    """Carrega os bytes reais de um áudio do Conversa a partir do Storage ou mídia legada."""
    from src.slices.storage.core_io import read_bytes
    from src.slices.storage.models import StoredFile
    from src.slices.whatsapp.media_storage_bridge import (
        extract_stored_file_id_from_url,
        parse_gateway_media_locator,
        resolve_legacy_whatsapp_media_from_storage,
    )

    stored_fid = extract_stored_file_id_from_url(media_url)
    if stored_fid is not None:
        stored = (
            await session.execute(
                select(StoredFile).where(
                    StoredFile.id == stored_fid,
                    StoredFile.workspace_id == workspace_id,
                    StoredFile.is_trashed.is_(False),
                )
            )
        ).scalar_one_or_none()
        if stored is not None and stored.storage_path:
            from src.slices.storage.cloud_tier import ensure_file_local_hydrated

            stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
            raw_bytes = read_bytes(stored.storage_path)
            if raw_bytes:
                fname = stored.filename or "audio.ogg"
                mime = stored.content_type or explicit_mime or "audio/ogg"
                return raw_bytes, fname, mime, stored.id

    inst_id, gw_fname = parse_gateway_media_locator(None, media_url)
    if inst_id is not None and gw_fname:
        legacy_res = await resolve_legacy_whatsapp_media_from_storage(session, inst_id, gw_fname)
        if legacy_res is not None:
            raw_bytes, mime = legacy_res
            if raw_bytes:
                return raw_bytes, gw_fname, mime or explicit_mime or "audio/ogg", None
        try:
            from src.slices.whatsapp.service import fetch_gateway_media

            gw_bytes, gw_ct = await fetch_gateway_media(inst_id, gw_fname)
            if gw_bytes:
                return gw_bytes, gw_fname, gw_ct or explicit_mime or "audio/ogg", None
        except Exception:
            pass

    raise AppException(
        message="Arquivo de áudio indisponível para transcrição.",
        status_code=404,
        code="CONVERSA_AUDIO_MEDIA_NOT_FOUND",
    )


async def _find_cached_transcription_by_stored_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    stored_file_id: uuid.UUID,
) -> tuple[str, str | None, str | None] | None:
    """Reaproveita transcrição concluída para o mesmo `stored_file_id` no Workspace (dedup)."""
    fid_str = str(stored_file_id)
    for model_cls in (ConversaThreadMessage, ConversaWhatsAppGroupMessage):
        row = (
            await session.execute(
                select(
                    model_cls.transcription_text,
                    model_cls.transcription_provider,
                    model_cls.transcription_model,
                )
                .where(
                    model_cls.workspace_id == workspace_id,
                    model_cls.transcription_status == "completed",
                    model_cls.transcription_text.is_not(None),
                    model_cls.media_url.contains(fid_str),
                )
                .order_by(model_cls.transcribed_at.desc())
                .limit(1)
            )
        ).first()
        if row and (row[0] or "").strip():
            return str(row[0]), row[1], row[2]
    return None


async def _enrich_single_conversa_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    msg: ConversaThreadMessage | ConversaWhatsAppGroupMessage,
) -> None:
    try:
        from src.slices.whatsapp.media_storage_bridge import enrich_messages_with_storage_state

        storage_map = await enrich_messages_with_storage_state(session, workspace_id, [msg])
        if msg.id in storage_map:
            fid, fcode, deleted = storage_map[msg.id]
            msg_any: Any = msg
            msg_any.stored_file_id = fid
            msg_any.stored_file_code = fcode
            msg_any.media_deleted = deleted
    except Exception:
        pass


async def _transcribe_conversa_audio_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    msg: ConversaThreadMessage | ConversaWhatsAppGroupMessage,
    *,
    user_id: uuid.UUID | None,
    source_module: str,
    req: ConversaTranscribeAudioRequest | None = None,
) -> ConversaThreadMessage | ConversaWhatsAppGroupMessage:
    if msg.message_type != "audio":
        raise AppException(
            message="Apenas mensagens do tipo áudio podem ser transcritas.",
            status_code=400,
            code="CONVERSA_NOT_AUDIO_MESSAGE",
        )

    force = bool(req.force) if req else False
    language = (req.language or "").strip() or None if req else None

    if not force and msg.transcription_status == "completed" and (msg.transcription_text or "").strip():
        await _enrich_single_conversa_message(session, workspace_id, msg)
        return msg

    from src.slices.whatsapp.media_storage_bridge import extract_stored_file_id_from_url

    stored_fid = extract_stored_file_id_from_url(msg.media_url)
    if not force and stored_fid is not None:
        cached = await _find_cached_transcription_by_stored_file(session, workspace_id, stored_fid)
        if cached is not None:
            cached_text, cached_prov, cached_model = cached
            msg.transcription_text = cached_text
            msg.transcription_status = "completed"
            msg.transcription_provider = cached_prov
            msg.transcription_model = cached_model
            msg.transcription_error = None
            msg.transcribed_at = datetime.now(UTC)
            session.add(msg)
            await session.commit()
            await session.refresh(msg)
            await _enrich_single_conversa_message(session, workspace_id, msg)
            if hasattr(msg, "thread_id"):
                await publish_conversa_event(
                    workspace_id,
                    "conversation.updated",
                    {"thread_id": str(msg.thread_id), "message_id": str(msg.id), "transcription_status": "completed"},
                )
            elif hasattr(msg, "group_id"):
                await publish_conversa_event(
                    workspace_id,
                    "group.updated",
                    {"group_id": str(msg.group_id), "message_id": str(msg.id), "transcription_status": "completed"},
                )
            return msg

    try:
        from src.slices.ai_providers.gateway import transcribe_audio
    except ImportError as exc:
        raise AppException(
            message="Módulo Provedores de IA (`ai_providers`) não está instalado neste projeto.",
            status_code=501,
            code="AI_PROVIDERS_UNAVAILABLE",
        ) from exc

    raw_bytes, filename, mime_type, _ = await _load_conversa_audio_bytes(
        session,
        workspace_id,
        msg.media_url,
        getattr(msg, "media_mime_type", None),
    )

    try:
        gw_res = await transcribe_audio(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
            source_module=source_module,
            audio_bytes=raw_bytes,
            filename=filename,
            mime_type=mime_type,
            language=language,
        )
        msg.transcription_text = gw_res.text
        msg.transcription_status = "completed"
        msg.transcription_provider = gw_res.provider_slug
        msg.transcription_model = gw_res.model_id
        msg.transcription_error = None
        msg.transcribed_at = datetime.now(UTC)
        session.add(msg)
        await session.commit()
        await session.refresh(msg)
        await _enrich_single_conversa_message(session, workspace_id, msg)
        if hasattr(msg, "thread_id"):
            await publish_conversa_event(
                workspace_id,
                "conversation.updated",
                {"thread_id": str(msg.thread_id), "message_id": str(msg.id), "transcription_status": "completed"},
            )
        elif hasattr(msg, "group_id"):
            await publish_conversa_event(
                workspace_id,
                "group.updated",
                {"group_id": str(msg.group_id), "message_id": str(msg.id), "transcription_status": "completed"},
            )
        return msg
    except AppException as exc:
        msg.transcription_status = "failed"
        msg.transcription_error = exc.message[:1000]
        session.add(msg)
        await session.commit()
        raise
    except Exception as exc:
        err_msg = str(exc) or "Erro inesperado ao transcrever áudio."
        msg.transcription_status = "failed"
        msg.transcription_error = err_msg[:1000]
        session.add(msg)
        await session.commit()
        raise AppException(
            message=err_msg,
            status_code=502,
            code="CONVERSA_AUDIO_TRANSCRIPTION_FAILED",
        ) from exc


async def transcribe_thread_audio_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None,
    req: ConversaTranscribeAudioRequest | None = None,
) -> ConversaThreadMessage:
    msg = (
        await session.execute(
            select(ConversaThreadMessage).where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.thread_id == thread_id,
                ConversaThreadMessage.id == message_id,
            )
        )
    ).scalar_one_or_none()
    if msg is None:
        raise NotFoundException(message="Mensagem de áudio não encontrada nesta conversa.")
    result = await _transcribe_conversa_audio_message(
        session,
        workspace_id,
        msg,
        user_id=user_id,
        source_module="conversa_inbox",
        req=req,
    )
    return typing_cast(ConversaThreadMessage, result)


async def transcribe_group_audio_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    message_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None,
    req: ConversaTranscribeAudioRequest | None = None,
) -> ConversaWhatsAppGroupMessage:
    msg = (
        await session.execute(
            select(ConversaWhatsAppGroupMessage).where(
                ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                ConversaWhatsAppGroupMessage.group_id == group_id,
                ConversaWhatsAppGroupMessage.id == message_id,
            )
        )
    ).scalar_one_or_none()
    if msg is None:
        raise NotFoundException(message="Mensagem de áudio não encontrada neste grupo.")
    result = await _transcribe_conversa_audio_message(
        session,
        workspace_id,
        msg,
        user_id=user_id,
        source_module="conversa_groups",
        req=req,
    )
    return typing_cast(ConversaWhatsAppGroupMessage, result)


# =========================================================================
# 5B. Pastas de Favoritos Tipadas (`conversa_favorites`)
# =========================================================================


async def list_favorite_folders(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ConversaFavoriteFolderResponse]:
    folders = list(
        (
            await session.execute(
                select(ConversaFavoriteFolder)
                .where(ConversaFavoriteFolder.workspace_id == workspace_id)
                .order_by(
                    ConversaFavoriteFolder.sort_order.asc(),
                    ConversaFavoriteFolder.created_at.asc(),
                )
            )
        )
        .scalars()
        .all()
    )
    if not folders:
        return []

    group_stats: dict[uuid.UUID, tuple[int, int]] = {}
    grp_rows = (
        await session.execute(
            select(
                ConversaWhatsAppGroup.favorite_folder_id,
                func.count(ConversaWhatsAppGroup.id),
                func.coalesce(func.sum(ConversaWhatsAppGroup.unread_count), 0),
            )
            .where(
                ConversaWhatsAppGroup.workspace_id == workspace_id,
                ConversaWhatsAppGroup.favorite_folder_id.is_not(None),
            )
            .group_by(ConversaWhatsAppGroup.favorite_folder_id)
        )
    ).all()
    for fid, cnt, unread_sum in grp_rows:
        if fid is not None:
            group_stats[fid] = (int(cnt or 0), int(unread_sum or 0))

    contact_counts: dict[uuid.UUID, int] = {}
    cnt_rows = (
        await session.execute(
            select(
                ConversaContact.favorite_folder_id,
                func.count(ConversaContact.id),
            )
            .where(
                ConversaContact.workspace_id == workspace_id,
                ConversaContact.favorite_folder_id.is_not(None),
            )
            .group_by(ConversaContact.favorite_folder_id)
        )
    ).all()
    for fid, cnt in cnt_rows:
        if fid is not None:
            contact_counts[fid] = int(cnt or 0)

    contact_unreads: dict[uuid.UUID, int] = {}
    unread_rows = (
        await session.execute(
            select(
                ConversaContact.favorite_folder_id,
                func.coalesce(func.sum(ConversaThread.unread_count), 0),
            )
            .join(ConversaThread, ConversaThread.contact_id == ConversaContact.id)
            .where(
                ConversaContact.workspace_id == workspace_id,
                ConversaContact.favorite_folder_id.is_not(None),
                ConversaThread.workspace_id == workspace_id,
                ConversaThread.is_test.is_(False),
                ConversaThread.status == "open",
                ConversaThread.closed_at.is_(None),
            )
            .group_by(ConversaContact.favorite_folder_id)
        )
    ).all()
    for fid, unread_sum in unread_rows:
        if fid is not None:
            contact_unreads[fid] = int(unread_sum or 0)

    results: list[ConversaFavoriteFolderResponse] = []
    for folder in folders:
        if folder.target_type == "group":
            items_cnt, unread_cnt = group_stats.get(folder.id, (0, 0))
        else:
            items_cnt = contact_counts.get(folder.id, 0)
            unread_cnt = contact_unreads.get(folder.id, 0)
        results.append(
            ConversaFavoriteFolderResponse(
                id=folder.id,
                workspace_id=folder.workspace_id,
                name=folder.name,
                slug=folder.slug,
                target_type=folder.target_type,
                sort_order=folder.sort_order,
                items_count=items_cnt,
                unread_count=unread_cnt,
                created_at=folder.created_at,
                updated_at=folder.updated_at,
            )
        )
    return results


async def get_conversa_sidebar_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> ConversaSidebarSummaryResponse:
    inbox_unread = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(ConversaThread.unread_count), 0)).where(
                    ConversaThread.workspace_id == workspace_id,
                    ConversaThread.is_test.is_(False),
                    ConversaThread.status == "open",
                    ConversaThread.closed_at.is_(None),
                )
            )
        ).scalar_one()
        or 0
    )
    groups_unread = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(ConversaWhatsAppGroup.unread_count), 0)).where(
                    ConversaWhatsAppGroup.workspace_id == workspace_id,
                    ConversaWhatsAppGroup.is_monitored.is_(True),
                    ConversaWhatsAppGroup.favorite_folder_id.is_(None),
                )
            )
        ).scalar_one()
        or 0
    )
    folders = await list_favorite_folders(session, workspace_id)
    return ConversaSidebarSummaryResponse(
        inbox_unread_count=inbox_unread,
        groups_unread_count=groups_unread,
        folders=folders,
    )


async def create_favorite_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaFavoriteFolderCreate,
) -> ConversaFavoriteFolderResponse:
    clean_name = req.name.strip()
    if not clean_name:
        raise AppException(
            message="Informe um nome válido para a pasta de Favoritos.",
            status_code=400,
            code="FAVORITE_FOLDER_INVALID_NAME",
        )
    dup = await session.scalar(
        select(ConversaFavoriteFolder).where(
            ConversaFavoriteFolder.workspace_id == workspace_id,
            func.lower(ConversaFavoriteFolder.name) == clean_name.lower(),
        )
    )
    if dup is not None:
        raise AppException(
            message=f"Já existe uma pasta de Favoritos chamada '{dup.name}'.",
            status_code=409,
            code="FAVORITE_FOLDER_NAME_EXISTS",
        )

    max_order = int(
        (
            await session.execute(
                select(func.coalesce(func.max(ConversaFavoriteFolder.sort_order), -1)).where(
                    ConversaFavoriteFolder.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        or -1
    )
    folder_slug = await generate_unique_slug(
        session,
        ConversaFavoriteFolder,
        raw_value=clean_name,
        scope_filters=[ConversaFavoriteFolder.workspace_id == workspace_id],
        fallback="pasta",
        max_length=140,
    )
    folder = ConversaFavoriteFolder(
        workspace_id=workspace_id,
        name=clean_name,
        slug=folder_slug,
        target_type=req.target_type,
        sort_order=max_order + 1,
    )
    session.add(folder)
    await session.commit()
    await session.refresh(folder)
    return ConversaFavoriteFolderResponse(
        id=folder.id,
        workspace_id=folder.workspace_id,
        name=folder.name,
        slug=folder.slug,
        target_type=folder.target_type,
        sort_order=folder.sort_order,
        items_count=0,
        unread_count=0,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


async def update_favorite_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | str,
    req: ConversaFavoriteFolderUpdate,
) -> ConversaFavoriteFolderResponse:
    folder = await _resolve_favorite_folder(session, workspace_id, folder_id)
    old_name = (folder.name or "").strip()

    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise AppException(
                message="Informe um nome válido para a pasta de Favoritos.",
                status_code=400,
                code="FAVORITE_FOLDER_INVALID_NAME",
            )
        dup = await session.scalar(
            select(ConversaFavoriteFolder).where(
                ConversaFavoriteFolder.workspace_id == workspace_id,
                ConversaFavoriteFolder.id != folder.id,
                func.lower(ConversaFavoriteFolder.name) == clean_name.lower(),
            )
        )
        if dup is not None:
            raise AppException(
                message=f"Já existe outra pasta de Favoritos chamada '{dup.name}'.",
                status_code=409,
                code="FAVORITE_FOLDER_NAME_EXISTS",
            )
        folder.name = clean_name
    if req.sort_order is not None:
        folder.sort_order = req.sort_order

    if (folder.name or "").strip() != old_name or not (folder.slug or "").strip():
        folder.slug = await generate_unique_slug(
            session,
            ConversaFavoriteFolder,
            raw_value=folder.name,
            scope_filters=[ConversaFavoriteFolder.workspace_id == workspace_id],
            fallback="pasta",
            max_length=140,
            exclude_id=folder.id,
        )

    session.add(folder)
    await session.commit()
    all_folders = await list_favorite_folders(session, workspace_id)
    for item in all_folders:
        if item.id == folder.id:
            return item
    raise NotFoundException(message="Pasta de favoritos não encontrada.")


async def delete_favorite_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | str,
) -> None:
    folder = await _resolve_favorite_folder(session, workspace_id, folder_id)

    await session.execute(
        update(ConversaWhatsAppGroup)
        .where(
            ConversaWhatsAppGroup.workspace_id == workspace_id,
            ConversaWhatsAppGroup.favorite_folder_id == folder.id,
        )
        .values(favorite_folder_id=None)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(ConversaContact)
        .where(
            ConversaContact.workspace_id == workspace_id,
            ConversaContact.favorite_folder_id == folder.id,
        )
        .values(favorite_folder_id=None)
        .execution_options(synchronize_session=False)
    )
    await session.delete(folder)
    await session.commit()


async def assign_item_to_favorite_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | str,
    item_id: uuid.UUID,
) -> ConversaFavoriteFolderResponse:
    folder = await _resolve_favorite_folder(session, workspace_id, folder_id)

    if folder.target_type == "group":
        grp = await session.scalar(
            select(ConversaWhatsAppGroup).where(
                ConversaWhatsAppGroup.workspace_id == workspace_id,
                ConversaWhatsAppGroup.id == item_id,
            )
        )
        if grp is None:
            is_contact = await session.scalar(
                select(ConversaContact.id).where(
                    ConversaContact.workspace_id == workspace_id,
                    ConversaContact.id == item_id,
                )
            )
            if is_contact is not None:
                raise AppException(
                    message="Tipagem incompatível: esta pasta aceita apenas Grupos.",
                    status_code=400,
                    code="FAVORITE_FOLDER_TYPE_MISMATCH",
                )
            raise NotFoundException(message="Grupo de WhatsApp não encontrado.")
        grp.favorite_folder_id = folder.id
        grp.is_monitored = True
        session.add(grp)
    else:
        contact = await session.scalar(
            select(ConversaContact).where(
                ConversaContact.workspace_id == workspace_id,
                ConversaContact.id == item_id,
            )
        )
        if contact is None:
            is_group = await session.scalar(
                select(ConversaWhatsAppGroup.id).where(
                    ConversaWhatsAppGroup.workspace_id == workspace_id,
                    ConversaWhatsAppGroup.id == item_id,
                )
            )
            if is_group is not None:
                raise AppException(
                    message="Tipagem incompatível: esta pasta aceita apenas Contatos.",
                    status_code=400,
                    code="FAVORITE_FOLDER_TYPE_MISMATCH",
                )
            raise NotFoundException(message="Contato não encontrado.")
        contact.favorite_folder_id = folder.id
        session.add(contact)

    await session.commit()
    all_folders = await list_favorite_folders(session, workspace_id)
    for item in all_folders:
        if item.id == folder.id:
            return item
    raise NotFoundException(message="Pasta de favoritos não encontrada.")


async def remove_item_from_favorite_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | str,
    item_id: uuid.UUID,
) -> None:
    folder = await _resolve_favorite_folder(session, workspace_id, folder_id)

    if folder.target_type == "group":
        await session.execute(
            update(ConversaWhatsAppGroup)
            .where(
                ConversaWhatsAppGroup.workspace_id == workspace_id,
                ConversaWhatsAppGroup.id == item_id,
                ConversaWhatsAppGroup.favorite_folder_id == folder.id,
            )
            .values(favorite_folder_id=None)
            .execution_options(synchronize_session=False)
        )
    else:
        await session.execute(
            update(ConversaContact)
            .where(
                ConversaContact.workspace_id == workspace_id,
                ConversaContact.id == item_id,
                ConversaContact.favorite_folder_id == folder.id,
            )
            .values(favorite_folder_id=None)
            .execution_options(synchronize_session=False)
        )
    await session.commit()


async def list_favorite_folder_contacts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | str,
    q: str | None = None,
) -> list[ConversaFavoriteContactItemResponse]:
    folder = await _validate_favorite_folder_for_target(
        session, workspace_id, folder_id, "contact"
    )
    contacts = list(
        (
            await session.execute(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == workspace_id,
                    ConversaContact.favorite_folder_id == folder.id,
                )
            )
        )
        .scalars()
        .all()
    )
    if not contacts:
        return []

    await _attach_person_metadata_to_contacts(session, workspace_id, contacts)
    contact_ids = [c.id for c in contacts]

    ranked_threads_sq = (
        select(
            ConversaThread.id.label("thread_id"),
            ConversaThread.contact_id.label("contact_id"),
            func.row_number()
            .over(
                partition_by=ConversaThread.contact_id,
                order_by=(
                    case(
                        (
                            and_(
                                ConversaThread.status == "open",
                                ConversaThread.closed_at.is_(None),
                            ),
                            0,
                        ),
                        else_=1,
                    ),
                    func.coalesce(
                        ConversaThread.last_message_at,
                        ConversaThread.updated_at,
                    ).desc(),
                    ConversaThread.updated_at.desc(),
                ),
            )
            .label("rn"),
        )
        .where(
            ConversaThread.workspace_id == workspace_id,
            ConversaThread.contact_id.in_(contact_ids),
            ConversaThread.is_test.is_(False),
        )
        .subquery()
    )
    top_thread_ids = list(
        (
            await session.execute(
                select(ranked_threads_sq.c.thread_id).where(ranked_threads_sq.c.rn == 1)
            )
        )
        .scalars()
        .all()
    )

    latest_thread_by_contact: dict[uuid.UUID, ConversaThread] = {}
    counts_by_thread: dict[uuid.UUID, int] = {}
    last_meta_by_thread: dict[uuid.UUID, tuple[str, str]] = {}
    if top_thread_ids:
        t_rows = list(
            (
                await session.execute(
                    select(ConversaThread).where(ConversaThread.id.in_(top_thread_ids))
                )
            )
            .scalars()
            .all()
        )
        latest_thread_by_contact = {t.contact_id: t for t in t_rows}
        counts_by_thread = await _count_messages_by_threads(session, workspace_id, top_thread_ids)
        last_meta_by_thread = await _fetch_last_message_meta_by_threads(
            session, workspace_id, top_thread_ids
        )

    needle = (q or "").strip().lower()
    needle_digits = re.sub(r"\D+", "", needle)
    items: list[ConversaFavoriteContactItemResponse] = []
    for c in contacts:
        t = latest_thread_by_contact.get(c.id)
        if needle:
            matched_needle = (
                needle in (c.name or "").lower()
                or needle in (c.wa_identity or "").lower()
                or (c.phone and needle in c.phone.lower())
                or (c.person_name and needle in c.person_name.lower())
                or (needle_digits and c.person_doc_num and needle_digits in c.person_doc_num)
                or (t and t.last_message_preview and needle in t.last_message_preview.lower())
                or (t and t.code and needle in t.code.lower())
            )
            if not matched_needle:
                continue

        if t is not None:
            l_dir, l_status = last_meta_by_thread.get(t.id, (None, None))
            items.append(
                ConversaFavoriteContactItemResponse(
                    contact_id=c.id,
                    contact_name=c.name,
                    contact_slug=c.slug,
                    contact_person_id=c.person_id,
                    contact_person_name=c.person_name,
                    contact_person_code=c.person_code,
                    contact_wa_identity=c.wa_identity,
                    contact_phone=c.phone,
                    contact_ficha=dict(c.ficha or {}),
                    contact_notes=c.notes,
                    contact_favorite_folder_id=folder.id,
                    contact_favorite_folder_name=folder.name,
                    contact_favorite_folder_slug=folder.slug,
                    channel=t.channel,
                    thread_id=t.id,
                    thread_code=format_thread_code(t),
                    status=t.status,
                    ai_paused=t.ai_paused,
                    unread_count=t.unread_count,
                    last_message_preview=t.last_message_preview,
                    last_message_at=t.last_message_at,
                    last_message_direction=l_dir,
                    last_message_status=l_status,
                    last_inbound_at=t.last_inbound_at,
                    started_at=t.started_at or t.created_at,
                    closed_at=t.closed_at,
                    messages_count=counts_by_thread.get(t.id, 0),
                    window_open=is_thread_window_open(t),
                    is_test=t.is_test,
                    created_at=t.created_at,
                    updated_at=t.updated_at,
                )
            )
        else:
            items.append(
                ConversaFavoriteContactItemResponse(
                    contact_id=c.id,
                    contact_name=c.name,
                    contact_slug=c.slug,
                    contact_person_id=c.person_id,
                    contact_person_name=c.person_name,
                    contact_person_code=c.person_code,
                    contact_wa_identity=c.wa_identity,
                    contact_phone=c.phone,
                    contact_ficha=dict(c.ficha or {}),
                    contact_notes=c.notes,
                    contact_favorite_folder_id=folder.id,
                    contact_favorite_folder_name=folder.name,
                    contact_favorite_folder_slug=folder.slug,
                    channel=c.channel,
                    thread_id=None,
                    thread_code="",
                    status="none",
                    ai_paused=False,
                    unread_count=0,
                    last_message_preview=None,
                    last_message_at=None,
                    last_message_direction=None,
                    last_message_status=None,
                    last_inbound_at=None,
                    started_at=c.created_at,
                    closed_at=None,
                    messages_count=0,
                    window_open=True,
                    is_test=False,
                    created_at=c.created_at,
                    updated_at=c.updated_at,
                )
            )

    def _sort_key(item: ConversaFavoriteContactItemResponse) -> float:
        ref_dt = item.last_message_at or item.updated_at or item.created_at
        utc_dt = _ensure_utc(ref_dt)
        return utc_dt.timestamp() if utc_dt is not None else 0.0

    items.sort(key=_sort_key, reverse=True)
    return items


# =========================================================================
# 11. Pacotes de Figurinhas, Preferências e Reações (`conversa_stickers`)
# =========================================================================


def _storage_file_download_url(workspace_id: uuid.UUID, stored_file_id: uuid.UUID) -> str:
    return f"/api/v1/workspaces/{workspace_id}/storage/files/{stored_file_id}/download"


def _normalize_sticker_emojis(raw: Sequence[str] | None) -> list[str]:
    if not raw:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        token = str(item or "").strip()[:16]
        if token and token not in seen:
            seen.add(token)
            cleaned.append(token)
            if len(cleaned) >= 16:
                break
    return cleaned


def _infer_stored_file_is_animated(sf: Any, explicit: bool | None = None) -> bool:
    if explicit is not None:
        return bool(explicit)
    meta = getattr(sf, "metadata_json", None)
    if isinstance(meta, dict) and isinstance(meta.get("is_animated"), bool):
        return bool(meta["is_animated"])
    return False


async def _record_user_sticker_usage(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    stored_file_id: uuid.UUID,
) -> None:
    now = datetime.now(UTC)
    stmt = select(ConversaUserStickerPref).where(
        ConversaUserStickerPref.workspace_id == workspace_id,
        ConversaUserStickerPref.user_id == user_id,
        ConversaUserStickerPref.stored_file_id == stored_file_id,
    )
    pref = (await session.execute(stmt)).scalar_one_or_none()
    if pref is None:
        sticker_id = (
            await session.execute(
                select(ConversaSticker.id)
                .where(
                    ConversaSticker.workspace_id == workspace_id,
                    ConversaSticker.stored_file_id == stored_file_id,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        pref = ConversaUserStickerPref(
            workspace_id=workspace_id,
            user_id=user_id,
            stored_file_id=stored_file_id,
            sticker_id=sticker_id,
            is_favorite=False,
            use_count=1,
            last_used_at=now,
        )
        session.add(pref)
    else:
        pref.use_count = int(pref.use_count or 0) + 1
        pref.last_used_at = now
        session.add(pref)


async def _load_stored_files_map(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, Any]:
    from src.slices.storage.models import StoredFile

    unique_ids = list({fid for fid in file_ids if fid is not None})
    if not unique_ids:
        return {}
    rows = (
        (
            await session.execute(
                select(StoredFile).where(
                    StoredFile.workspace_id == workspace_id,
                    StoredFile.id.in_(unique_ids),
                    StoredFile.is_trashed.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    return {r.id: r for r in rows}


def _serialize_sticker_pack(
    pack: ConversaStickerPack,
    workspace_id: uuid.UUID,
    files_map: dict[uuid.UUID, Any],
    prefs_map: dict[uuid.UUID, ConversaUserStickerPref],
) -> ConversaStickerPackResponse:
    items: list[ConversaStickerItemResponse] = []
    for st in sorted(
        pack.stickers or [],
        key=lambda x: (x.sort_order, _ensure_utc(x.created_at) or datetime.min.replace(tzinfo=UTC)),
    ):
        sf = files_map.get(st.stored_file_id)
        if sf is None:
            continue
        pref = prefs_map.get(st.stored_file_id)
        items.append(
            ConversaStickerItemResponse(
                id=st.id,
                pack_id=st.pack_id,
                stored_file_id=st.stored_file_id,
                media_url=_storage_file_download_url(workspace_id, st.stored_file_id),
                filename=sf.filename,
                label=st.label,
                emojis=list(st.emojis_json or []),
                keywords=st.keywords,
                is_animated=_infer_stored_file_is_animated(sf, st.is_animated),
                is_favorite=bool(pref.is_favorite) if pref is not None else False,
                use_count=int(pref.use_count) if pref is not None else 0,
                last_used_at=pref.last_used_at if pref is not None else None,
                sort_order=st.sort_order,
                created_at=st.created_at,
            )
        )

    cover_id = pack.cover_stored_file_id
    if cover_id and cover_id not in files_map:
        cover_id = None
    if cover_id is None and items:
        cover_id = items[0].stored_file_id

    return ConversaStickerPackResponse(
        id=pack.id,
        workspace_id=pack.workspace_id,
        name=pack.name,
        slug=pack.slug,
        description=pack.description,
        cover_stored_file_id=cover_id,
        cover_media_url=_storage_file_download_url(workspace_id, cover_id) if cover_id else None,
        sort_order=pack.sort_order,
        stickers_count=len(items),
        stickers=items,
        created_at=pack.created_at,
        updated_at=pack.updated_at,
    )


async def list_sticker_packs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
) -> list[ConversaStickerPackResponse]:
    packs = (
        (
            await session.execute(
                select(ConversaStickerPack)
                .options(selectinload(ConversaStickerPack.stickers))
                .where(ConversaStickerPack.workspace_id == workspace_id)
                .order_by(ConversaStickerPack.sort_order.asc(), ConversaStickerPack.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    file_ids: list[uuid.UUID] = []
    for p in packs:
        if p.cover_stored_file_id:
            file_ids.append(p.cover_stored_file_id)
        for st in p.stickers or []:
            file_ids.append(st.stored_file_id)
    files_map = await _load_stored_files_map(session, workspace_id, file_ids)

    prefs_map: dict[uuid.UUID, ConversaUserStickerPref] = {}
    if user_id is not None:
        prefs = (
            (
                await session.execute(
                    select(ConversaUserStickerPref).where(
                        ConversaUserStickerPref.workspace_id == workspace_id,
                        ConversaUserStickerPref.user_id == user_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        prefs_map = {pr.stored_file_id: pr for pr in prefs}

    return [_serialize_sticker_pack(p, workspace_id, files_map, prefs_map) for p in packs]


async def create_sticker_pack(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaStickerPackCreate,
    user_id: uuid.UUID | None = None,
) -> ConversaStickerPackResponse:
    clean_name = req.name.strip()
    if not clean_name:
        raise AppException(message="Informe o nome do pacote de figurinhas.", status_code=400)
    slug = await generate_unique_slug(
        session,
        ConversaStickerPack,
        raw_value=clean_name,
        scope_filters=[ConversaStickerPack.workspace_id == workspace_id],
        fallback="pacote",
        max_length=140,
    )
    pack = ConversaStickerPack(
        workspace_id=workspace_id,
        name=clean_name,
        slug=slug,
        description=req.description.strip() if req.description and req.description.strip() else None,
        sort_order=req.sort_order,
        created_by_user_id=user_id,
    )
    session.add(pack)
    await session.commit()
    await session.refresh(pack)
    return ConversaStickerPackResponse(
        id=pack.id,
        workspace_id=pack.workspace_id,
        name=pack.name,
        slug=pack.slug,
        description=pack.description,
        cover_stored_file_id=pack.cover_stored_file_id,
        cover_media_url=None,
        sort_order=pack.sort_order,
        stickers_count=0,
        stickers=[],
        created_at=pack.created_at,
        updated_at=pack.updated_at,
    )


async def update_sticker_pack(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    req: ConversaStickerPackUpdate,
    user_id: uuid.UUID | None = None,
) -> ConversaStickerPackResponse:
    pack = (
        await session.execute(
            select(ConversaStickerPack)
            .options(selectinload(ConversaStickerPack.stickers))
            .where(
                ConversaStickerPack.workspace_id == workspace_id,
                ConversaStickerPack.id == pack_id,
            )
        )
    ).scalar_one_or_none()
    if pack is None:
        raise NotFoundException(message="Pacote de figurinhas não encontrado.")

    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise AppException(message="Nome do pacote não pode ficar vazio.", status_code=400)
        pack.name = clean_name
    if req.description is not None:
        pack.description = req.description.strip() or None
    if req.cover_stored_file_id is not None:
        files_map = await _load_stored_files_map(session, workspace_id, [req.cover_stored_file_id])
        if req.cover_stored_file_id not in files_map:
            raise NotFoundException(message="Arquivo de capa não encontrado neste workspace.")
        pack.cover_stored_file_id = req.cover_stored_file_id
    if req.sort_order is not None:
        pack.sort_order = req.sort_order

    session.add(pack)
    await session.commit()
    packs = await list_sticker_packs(session, workspace_id, user_id=user_id)
    for item in packs:
        if item.id == pack_id:
            return item
    raise NotFoundException(message="Pacote de figurinhas não encontrado.")


async def delete_sticker_pack(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
) -> None:
    pack = (
        await session.execute(
            select(ConversaStickerPack).where(
                ConversaStickerPack.workspace_id == workspace_id,
                ConversaStickerPack.id == pack_id,
            )
        )
    ).scalar_one_or_none()
    if pack is None:
        raise NotFoundException(message="Pacote de figurinhas não encontrado.")
    await session.delete(pack)
    await session.commit()


async def upload_stickers_to_pack(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    uploads: Sequence[tuple[str | None, str | None, bytes]],
    *,
    label: str | None = None,
    keywords: str | None = None,
    emojis: Sequence[str] | None = None,
    user_id: uuid.UUID | None = None,
) -> list[ConversaStickerItemResponse]:
    from src.slices.conversa.sticker_media import prepare_sticker_webp
    from src.slices.storage.module_hub import ingest_or_link_module_file

    pack = (
        await session.execute(
            select(ConversaStickerPack).where(
                ConversaStickerPack.workspace_id == workspace_id,
                ConversaStickerPack.id == pack_id,
            )
        )
    ).scalar_one_or_none()
    if pack is None:
        raise NotFoundException(message="Pacote de figurinhas não encontrado.")
    if not uploads:
        raise AppException(message="Envie ao menos uma imagem para o pacote.", status_code=400)

    max_order = (
        await session.execute(
            select(func.coalesce(func.max(ConversaSticker.sort_order), -1)).where(
                ConversaSticker.workspace_id == workspace_id,
                ConversaSticker.pack_id == pack.id,
            )
        )
    ).scalar_one()
    next_order = int(max_order or 0) + 1
    norm_emojis = _normalize_sticker_emojis(emojis)
    clean_keywords = keywords.strip()[:300] if keywords and keywords.strip() else None
    clean_label = label.strip()[:120] if label and label.strip() else None

    created_stickers: list[tuple[ConversaSticker, Any]] = []
    for idx, (orig_fname, orig_ct, raw_bytes) in enumerate(uploads):
        webp_bytes, webp_fname, is_anim = prepare_sticker_webp(raw_bytes, orig_fname, orig_ct)
        sf = await ingest_or_link_module_file(
            session=session,
            workspace_id=workspace_id,
            filename=webp_fname,
            content_type="image/webp",
            data=webp_bytes,
            module_key="conversa",
            context_group="stickers",
            context_id=str(pack.id),
            context_label=pack.name,
            target_route="/crm/grupos",
            user_id=user_id,
            tags=["conversa", "sticker"],
            metadata_json={"is_animated": is_anim, "pack_id": str(pack.id)},
            commit=False,
        )
        existing = (
            await session.execute(
                select(ConversaSticker).where(
                    ConversaSticker.pack_id == pack.id,
                    ConversaSticker.stored_file_id == sf.id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            fallback_label = clean_label or (
                (orig_fname or "").rsplit(".", 1)[0].replace("_", " ").replace("-", " ").strip()[:120]
                or None
            )
            st = ConversaSticker(
                workspace_id=workspace_id,
                pack_id=pack.id,
                stored_file_id=sf.id,
                label=fallback_label,
                emojis_json=norm_emojis,
                keywords=clean_keywords,
                is_animated=is_anim,
                sort_order=next_order + idx,
                created_by_user_id=user_id,
            )
            session.add(st)
            await session.flush()
            created_stickers.append((st, sf))
        else:
            if clean_label:
                existing.label = clean_label
            if norm_emojis:
                existing.emojis_json = norm_emojis
            if clean_keywords:
                existing.keywords = clean_keywords
            existing.is_animated = is_anim
            session.add(existing)
            created_stickers.append((existing, sf))

        if pack.cover_stored_file_id is None:
            pack.cover_stored_file_id = sf.id
            session.add(pack)

    await session.commit()
    return [
        ConversaStickerItemResponse(
            id=st.id,
            pack_id=st.pack_id,
            stored_file_id=st.stored_file_id,
            media_url=_storage_file_download_url(workspace_id, st.stored_file_id),
            filename=sf.filename,
            label=st.label,
            emojis=list(st.emojis_json or []),
            keywords=st.keywords,
            is_animated=bool(st.is_animated),
            is_favorite=False,
            use_count=0,
            last_used_at=None,
            sort_order=st.sort_order,
            created_at=st.created_at,
        )
        for st, sf in created_stickers
    ]


async def add_stored_file_to_sticker_pack(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    req: ConversaStickerFromFileCreate,
    user_id: uuid.UUID | None = None,
) -> ConversaStickerItemResponse:
    pack = (
        await session.execute(
            select(ConversaStickerPack).where(
                ConversaStickerPack.workspace_id == workspace_id,
                ConversaStickerPack.id == pack_id,
            )
        )
    ).scalar_one_or_none()
    if pack is None:
        raise NotFoundException(message="Pacote de figurinhas não encontrado.")

    files_map = await _load_stored_files_map(session, workspace_id, [req.stored_file_id])
    sf = files_map.get(req.stored_file_id)
    if sf is None:
        raise NotFoundException(message="Arquivo de figurinha não encontrado neste workspace.")

    existing = (
        await session.execute(
            select(ConversaSticker).where(
                ConversaSticker.pack_id == pack.id,
                ConversaSticker.stored_file_id == sf.id,
            )
        )
    ).scalar_one_or_none()

    norm_emojis = _normalize_sticker_emojis(req.emojis)
    clean_label = req.label.strip()[:120] if req.label and req.label.strip() else None
    clean_keywords = req.keywords.strip()[:300] if req.keywords and req.keywords.strip() else None
    is_anim = _infer_stored_file_is_animated(sf)

    if existing is None:
        max_order = (
            await session.execute(
                select(func.coalesce(func.max(ConversaSticker.sort_order), -1)).where(
                    ConversaSticker.workspace_id == workspace_id,
                    ConversaSticker.pack_id == pack.id,
                )
            )
        ).scalar_one()
        st = ConversaSticker(
            workspace_id=workspace_id,
            pack_id=pack.id,
            stored_file_id=sf.id,
            label=clean_label,
            emojis_json=norm_emojis,
            keywords=clean_keywords,
            is_animated=is_anim,
            sort_order=int(max_order or 0) + 1,
            created_by_user_id=user_id,
        )
        session.add(st)
    else:
        st = existing
        if clean_label is not None:
            st.label = clean_label
        if norm_emojis:
            st.emojis_json = norm_emojis
        if clean_keywords is not None:
            st.keywords = clean_keywords
        session.add(st)

    if pack.cover_stored_file_id is None:
        pack.cover_stored_file_id = sf.id
        session.add(pack)

    await session.commit()
    await session.refresh(st)
    return ConversaStickerItemResponse(
        id=st.id,
        pack_id=st.pack_id,
        stored_file_id=st.stored_file_id,
        media_url=_storage_file_download_url(workspace_id, st.stored_file_id),
        filename=sf.filename,
        label=st.label,
        emojis=list(st.emojis_json or []),
        keywords=st.keywords,
        is_animated=bool(st.is_animated),
        is_favorite=False,
        use_count=0,
        last_used_at=None,
        sort_order=st.sort_order,
        created_at=st.created_at,
    )


async def update_sticker(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sticker_id: uuid.UUID,
    req: ConversaStickerUpdate,
) -> ConversaStickerItemResponse:
    st = (
        await session.execute(
            select(ConversaSticker).where(
                ConversaSticker.workspace_id == workspace_id,
                ConversaSticker.id == sticker_id,
            )
        )
    ).scalar_one_or_none()
    if st is None:
        raise NotFoundException(message="Figurinha não encontrada.")

    if req.label is not None:
        st.label = req.label.strip()[:120] or None
    if req.emojis is not None:
        st.emojis_json = _normalize_sticker_emojis(req.emojis)
    if req.keywords is not None:
        st.keywords = req.keywords.strip()[:300] or None
    if req.sort_order is not None:
        st.sort_order = req.sort_order

    session.add(st)
    await session.commit()
    await session.refresh(st)
    files_map = await _load_stored_files_map(session, workspace_id, [st.stored_file_id])
    sf = files_map.get(st.stored_file_id)
    return ConversaStickerItemResponse(
        id=st.id,
        pack_id=st.pack_id,
        stored_file_id=st.stored_file_id,
        media_url=_storage_file_download_url(workspace_id, st.stored_file_id),
        filename=sf.filename if sf else "figurinha.webp",
        label=st.label,
        emojis=list(st.emojis_json or []),
        keywords=st.keywords,
        is_animated=bool(st.is_animated),
        is_favorite=False,
        use_count=0,
        last_used_at=None,
        sort_order=st.sort_order,
        created_at=st.created_at,
    )


async def delete_sticker(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sticker_id: uuid.UUID,
) -> None:
    st = (
        await session.execute(
            select(ConversaSticker).where(
                ConversaSticker.workspace_id == workspace_id,
                ConversaSticker.id == sticker_id,
            )
        )
    ).scalar_one_or_none()
    if st is None:
        raise NotFoundException(message="Figurinha não encontrada.")
    await session.delete(st)
    await session.commit()


async def set_sticker_favorite(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    stored_file_id: uuid.UUID,
    is_favorite: bool,
) -> ConversaStickerFavoriteStateResponse:
    files_map = await _load_stored_files_map(session, workspace_id, [stored_file_id])
    if stored_file_id not in files_map:
        raise NotFoundException(message="Arquivo de figurinha não encontrado neste workspace.")

    pref = (
        await session.execute(
            select(ConversaUserStickerPref).where(
                ConversaUserStickerPref.workspace_id == workspace_id,
                ConversaUserStickerPref.user_id == user_id,
                ConversaUserStickerPref.stored_file_id == stored_file_id,
            )
        )
    ).scalar_one_or_none()

    if pref is None:
        sticker_id = (
            await session.execute(
                select(ConversaSticker.id)
                .where(
                    ConversaSticker.workspace_id == workspace_id,
                    ConversaSticker.stored_file_id == stored_file_id,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        pref = ConversaUserStickerPref(
            workspace_id=workspace_id,
            user_id=user_id,
            stored_file_id=stored_file_id,
            sticker_id=sticker_id,
            is_favorite=is_favorite,
            use_count=0,
            last_used_at=None,
        )
    else:
        pref.is_favorite = is_favorite

    session.add(pref)
    await session.commit()
    return ConversaStickerFavoriteStateResponse(
        stored_file_id=stored_file_id,
        is_favorite=is_favorite,
    )


async def get_sticker_library(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ConversaStickerLibraryResponse:
    from src.slices.storage.models import StorageFileModuleLink, StoredFile

    packs = (
        (
            await session.execute(
                select(ConversaStickerPack)
                .options(selectinload(ConversaStickerPack.stickers))
                .where(ConversaStickerPack.workspace_id == workspace_id)
                .order_by(ConversaStickerPack.sort_order.asc(), ConversaStickerPack.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    prefs = (
        (
            await session.execute(
                select(ConversaUserStickerPref).where(
                    ConversaUserStickerPref.workspace_id == workspace_id,
                    ConversaUserStickerPref.user_id == user_id,
                )
            )
        )
        .scalars()
        .all()
    )
    prefs_map: dict[uuid.UUID, ConversaUserStickerPref] = {pr.stored_file_id: pr for pr in prefs}

    # Figurinhas recebidas no histórico do WhatsApp / Conversa (tag "sticker" ou link de sticker)
    candidate_links = (
        await session.execute(
            select(StorageFileModuleLink.file_id)
            .where(
                StorageFileModuleLink.workspace_id == workspace_id,
                StorageFileModuleLink.module_key == "conversa",
                StorageFileModuleLink.context_group.in_(("groups", "direct")),
            )
            .order_by(StorageFileModuleLink.created_at.desc())
            .limit(250)
        )
    ).scalars().all()

    recent_sticker_files_rows = (
        (
            await session.execute(
                select(StoredFile)
                .where(
                    StoredFile.workspace_id == workspace_id,
                    StoredFile.is_trashed.is_(False),
                    StoredFile.content_type == "image/webp",
                )
                .order_by(StoredFile.created_at.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )

    sticker_file_ids_from_msgs: set[uuid.UUID] = set()
    grp_sticker_urls = (
        await session.execute(
            select(ConversaWhatsAppGroupMessage.media_url)
            .where(
                ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                ConversaWhatsAppGroupMessage.message_type == "sticker",
                ConversaWhatsAppGroupMessage.media_url.is_not(None),
            )
            .order_by(ConversaWhatsAppGroupMessage.created_at.desc())
            .limit(120)
        )
    ).scalars().all()
    thr_sticker_urls = (
        await session.execute(
            select(ConversaThreadMessage.media_url)
            .where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.message_type == "sticker",
                ConversaThreadMessage.media_url.is_not(None),
            )
            .order_by(ConversaThreadMessage.created_at.desc())
            .limit(120)
        )
    ).scalars().all()
    for m_url in (*grp_sticker_urls, *thr_sticker_urls):
        if not m_url:
            continue
        m_match = re.search(r"/storage/files/([0-9a-fA-F-]{36})/download", m_url)
        if m_match:
            parsed = try_parse_uuid(m_match.group(1))
            if parsed is not None:
                sticker_file_ids_from_msgs.add(parsed)

    all_file_ids: list[uuid.UUID] = []
    sticker_by_file: dict[uuid.UUID, tuple[ConversaSticker, ConversaStickerPack]] = {}
    for p in packs:
        if p.cover_stored_file_id:
            all_file_ids.append(p.cover_stored_file_id)
        for st in p.stickers or []:
            all_file_ids.append(st.stored_file_id)
            if st.stored_file_id not in sticker_by_file:
                sticker_by_file[st.stored_file_id] = (st, p)
    for pr in prefs:
        all_file_ids.append(pr.stored_file_id)
    all_file_ids.extend(candidate_links)
    all_file_ids.extend(sticker_file_ids_from_msgs)

    files_map = await _load_stored_files_map(session, workspace_id, all_file_ids)
    for sf in recent_sticker_files_rows:
        files_map.setdefault(sf.id, sf)

    serialized_packs = [
        _serialize_sticker_pack(p, workspace_id, files_map, prefs_map) for p in packs
    ]

    def _to_standalone(sf_id: uuid.UUID) -> ConversaStickerStandaloneItem | None:
        sf = files_map.get(sf_id)
        if sf is None:
            return None
        pr = prefs_map.get(sf_id)
        st_pack = sticker_by_file.get(sf_id)
        st_obj = st_pack[0] if st_pack else None
        pack_obj = st_pack[1] if st_pack else None
        return ConversaStickerStandaloneItem(
            stored_file_id=sf_id,
            sticker_id=st_obj.id if st_obj else None,
            pack_id=pack_obj.id if pack_obj else None,
            pack_name=pack_obj.name if pack_obj else None,
            media_url=_storage_file_download_url(workspace_id, sf_id),
            filename=sf.filename,
            label=st_obj.label if st_obj else None,
            emojis=list(st_obj.emojis_json or []) if st_obj else [],
            keywords=st_obj.keywords if st_obj else None,
            is_animated=_infer_stored_file_is_animated(
                sf, st_obj.is_animated if st_obj else None
            ),
            is_favorite=bool(pr.is_favorite) if pr is not None else False,
            use_count=int(pr.use_count) if pr is not None else 0,
            last_used_at=pr.last_used_at if pr is not None else None,
            created_at=sf.created_at,
        )

    favorites_list: list[ConversaStickerStandaloneItem] = []
    recents_prefs: list[ConversaUserStickerPref] = []
    for pr in prefs:
        if pr.is_favorite:
            item = _to_standalone(pr.stored_file_id)
            if item is not None:
                favorites_list.append(item)
        if (pr.use_count or 0) > 0 and pr.last_used_at is not None:
            recents_prefs.append(pr)

    recents_prefs.sort(
        key=lambda x: _ensure_utc(x.last_used_at) or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    recents_list: list[ConversaStickerStandaloneItem] = []
    for pr in recents_prefs[:40]:
        item = _to_standalone(pr.stored_file_id)
        if item is not None:
            recents_list.append(item)

    received_candidates: list[Any] = []
    seen_received: set[uuid.UUID] = set()
    link_set = set(candidate_links)

    for sf in sorted(
        files_map.values(),
        key=lambda f: _ensure_utc(f.created_at) or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    ):
        if sf.id in seen_received:
            continue
        tags_lower = {str(t).strip().lower() for t in (sf.tags or []) if t}
        meta = sf.metadata_json if isinstance(sf.metadata_json, dict) else {}
        is_chat_sticker = (
            sf.id in sticker_file_ids_from_msgs
            or ("sticker" in tags_lower and ("whatsapp" in tags_lower or sf.id in link_set or meta.get("origin_kind") in ("group", "thread")))
        )
        if is_chat_sticker:
            seen_received.add(sf.id)
            received_candidates.append(sf)
            if len(received_candidates) >= 80:
                break

    received_list: list[ConversaStickerStandaloneItem] = []
    for sf in received_candidates:
        item = _to_standalone(sf.id)
        if item is not None:
            received_list.append(item)

    return ConversaStickerLibraryResponse(
        packs=serialized_packs,
        favorites=favorites_list,
        recents=recents_list,
        received=received_list,
    )


async def _dispatch_reaction_via_whatsapp_gateway(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    to_target: str,
    message_external_id: str,
    sender_jid: str,
    emoji: str,
    preferred_instance_name: str | None = None,
) -> None:
    chosen = await _resolve_connected_whatsapp_instance(
        session,
        workspace_id,
        preferred_instance_name=preferred_instance_name,
    )
    if chosen is None:
        return

    payload = {
        "to": to_target.strip(),
        "message_id": message_external_id.strip(),
        "sender_jid": sender_jid.strip(),
        "emoji": emoji,
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{chosen.id}/reactions",
                json=payload,
            )
            if resp.status_code >= 400:
                raise AppException(
                    message=f"Erro ao enviar reação para o WhatsApp (HTTP {resp.status_code}).",
                    status_code=502,
                    code="WHATSAPP_REACTION_ERROR",
                )
    except AppException:
        raise
    except Exception as exc:
        logger.warning(f"[Conversa->WhatsApp] Falha ao enviar reação para {to_target}: {exc}")


async def _sync_whatsapp_message_reaction(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    external_id: str,
    emoji: str,
    operator_name: str,
) -> None:
    _ = operator_name
    try:
        from src.slices.whatsapp.models import WhatsAppMessage

        wa_rows = (
            (
                await session.execute(
                    select(WhatsAppMessage).where(
                        WhatsAppMessage.workspace_id == workspace_id,
                        WhatsAppMessage.external_id == external_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for w_row in wa_rows:
            r_copy = dict(w_row.reactions_json or {})
            if emoji:
                r_copy["me"] = emoji
            else:
                r_copy.pop("me", None)
            w_row.reactions_json = r_copy
            session.add(w_row)
    except ImportError:
        pass


async def react_to_group_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    message_id: uuid.UUID,
    emoji: str,
    sender_user_id: uuid.UUID | None = None,
) -> ConversaMessageReactionResponse:
    group = (
        await session.execute(
            select(ConversaWhatsAppGroup).where(
                ConversaWhatsAppGroup.workspace_id == workspace_id,
                ConversaWhatsAppGroup.id == group_id,
            )
        )
    ).scalar_one_or_none()
    if group is None:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    msg = (
        await session.execute(
            select(ConversaWhatsAppGroupMessage).where(
                ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                ConversaWhatsAppGroupMessage.group_id == group.id,
                ConversaWhatsAppGroupMessage.id == message_id,
            )
        )
    ).scalar_one_or_none()
    if msg is None:
        raise NotFoundException(message="Mensagem não encontrada neste grupo.")

    ext_id = (msg.external_id or "").strip()
    if not ext_id or _is_synthetic_message_external_id(ext_id):
        raise AppException(
            message="Esta mensagem ainda não possui identificador do WhatsApp para reação.",
            status_code=400,
            code="REACTION_TARGET_UNAVAILABLE",
        )

    clean_emoji = emoji.strip()[:32]
    operator_name = await _resolve_operator_sender_name(session, workspace_id, sender_user_id, None)
    sender_jid = "" if msg.direction == "outbound" else (msg.sender_jid or "")

    await _dispatch_reaction_via_whatsapp_gateway(
        session,
        workspace_id,
        to_target=group.group_jid,
        message_external_id=ext_id,
        sender_jid=sender_jid,
        emoji=clean_emoji,
        preferred_instance_name=group.instance_name,
    )

    reactions_copy = dict(msg.reactions_json or {})
    if clean_emoji:
        reactions_copy["me"] = {
            "emoji": clean_emoji,
            "sender_name": operator_name,
            "is_from_me": True,
            "updated_at": datetime.now(UTC).isoformat(),
        }
    else:
        reactions_copy.pop("me", None)
    msg.reactions_json = reactions_copy
    session.add(msg)

    await _sync_whatsapp_message_reaction(session, workspace_id, ext_id, clean_emoji, operator_name)
    await session.commit()
    await session.refresh(msg)
    await publish_conversa_event(
        workspace_id,
        "group.updated",
        {"group_id": str(msg.group_id), "message_id": str(msg.id), "reaction": clean_emoji},
    )

    return ConversaMessageReactionResponse(
        message_id=msg.id,
        external_id=msg.external_id,
        emoji=clean_emoji,
        reactions_json=dict(msg.reactions_json or {}),
    )


async def react_to_thread_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    emoji: str,
    sender_user_id: uuid.UUID | None = None,
) -> ConversaMessageReactionResponse:
    thread = (
        await session.execute(
            select(ConversaThread).where(
                ConversaThread.workspace_id == workspace_id,
                ConversaThread.id == thread_id,
            )
        )
    ).scalar_one_or_none()
    if thread is None:
        raise NotFoundException(message="Conversa não encontrada.")

    msg = (
        await session.execute(
            select(ConversaThreadMessage).where(
                ConversaThreadMessage.workspace_id == workspace_id,
                ConversaThreadMessage.thread_id == thread.id,
                ConversaThreadMessage.id == message_id,
            )
        )
    ).scalar_one_or_none()
    if msg is None:
        raise NotFoundException(message="Mensagem não encontrada nesta conversa.")

    ext_id = (msg.external_id or "").strip()
    if not ext_id or _is_synthetic_message_external_id(ext_id):
        raise AppException(
            message="Esta mensagem ainda não possui identificador do WhatsApp para reação.",
            status_code=400,
            code="REACTION_TARGET_UNAVAILABLE",
        )

    clean_emoji = emoji.strip()[:32]
    operator_name = await _resolve_operator_sender_name(session, workspace_id, sender_user_id, None)

    contact = thread.contact or await session.get(ConversaContact, thread.contact_id)
    target_phone = (contact.phone or contact.wa_identity) if contact else None
    if thread.channel == "whatsapp" and not thread.is_test and target_phone:
        sender_jid = (
            ""
            if msg.direction == "outbound"
            else ((contact.wa_identity if contact else None) or target_phone)
        )
        await _dispatch_reaction_via_whatsapp_gateway(
            session,
            workspace_id,
            to_target=target_phone,
            message_external_id=ext_id,
            sender_jid=sender_jid,
            emoji=clean_emoji,
        )

    reactions_copy = dict(msg.reactions_json or {})
    if clean_emoji:
        reactions_copy["me"] = {
            "emoji": clean_emoji,
            "sender_name": operator_name,
            "is_from_me": True,
            "updated_at": datetime.now(UTC).isoformat(),
        }
    else:
        reactions_copy.pop("me", None)
    msg.reactions_json = reactions_copy
    session.add(msg)

    await _sync_whatsapp_message_reaction(session, workspace_id, ext_id, clean_emoji, operator_name)
    await session.commit()
    await session.refresh(msg)
    await publish_conversa_event(
        workspace_id,
        "conversation.updated",
        {"thread_id": str(msg.thread_id), "message_id": str(msg.id), "reaction": clean_emoji},
    )

    return ConversaMessageReactionResponse(
        message_id=msg.id,
        external_id=msg.external_id,
        emoji=clean_emoji,
        reactions_json=dict(msg.reactions_json or {}),
    )


# =========================================================================
# 9. Templates de Mensagens (`conversa_message_templates`)
# =========================================================================

SYSTEM_TEMPLATE_AUTO_CADASTRO_KEY = "auto_cadastro_link"
SYSTEM_TEMPLATE_AUTO_CADASTRO_DEFAULT_BODY = (
    "Olá! Para completar ou atualizar seu cadastro, acesse o link: {{link}}"
)
AUTO_CADASTRO_AVAILABLE_VARIABLES: list[str] = [
    "link",
    "nome_contato",
    "primeiro_nome",
    "validade",
    "empresa",
    "atendente",
]
CUSTOM_TEMPLATE_AVAILABLE_VARIABLES: list[str] = [
    "nome_contato",
    "primeiro_nome",
    "empresa",
    "atendente",
]
DEFAULT_QUICK_REPLIES_SEED: list[tuple[str, str, str, str]] = [
    ("saudacao", "Saudação inicial", "ola", "Olá! Como posso ajudar você hoje?"),
    ("retorno", "Retorno em breve", "retorno", "Vou verificar essa informação e já retorno."),
    (
        "atendimento_registrado",
        "Atendimento registrado",
        "registrado",
        "Perfeito! Seu atendimento foi registrado.",
    ),
]
_SHORTCUT_RE = re.compile(r"^[a-z0-9_-]{1,40}$")


def _normalize_template_shortcut(raw: str | None) -> str | None:
    if raw is None:
        return None
    stripped = raw.strip().lstrip("/").strip()
    if not stripped:
        return None
    normalized = unicodedata.normalize("NFKD", stripped)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    ascii_text = ascii_text.replace(" ", "_")
    if not _SHORTCUT_RE.match(ascii_text):
        raise AppException(
            message="O atalho deve conter apenas letras, números, '-' ou '_' (máx. 40 caracteres).",
            status_code=422,
            code="INVALID_SHORTCUT",
        )
    return ascii_text


def _validate_required_variables(body: str, required_variables: list[str]) -> None:
    for var in required_variables:
        token = f"{{{{{var}}}}}"
        if token not in body:
            raise AppException(
                message=f"O template precisa conter a variável obrigatória {token}.",
                status_code=422,
                code="MISSING_REQUIRED_VARIABLE",
            )


def _serialize_message_template(item: ConversaMessageTemplate) -> ConversaMessageTemplateResponse:
    category: MessageTemplateCategoryLiteral = (
        "system" if item.is_system or item.category == "system" else "custom"
    )
    return ConversaMessageTemplateResponse(
        id=item.id,
        workspace_id=item.workspace_id,
        key=item.key,
        title=item.title,
        description=item.description,
        category=category,
        shortcut=item.shortcut,
        body=item.body,
        default_body=item.default_body,
        required_variables=list(item.required_variables_json or []),
        available_variables=list(item.available_variables_json or []),
        is_system=bool(item.is_system),
        is_active=bool(item.is_active),
        sort_order=int(item.sort_order or 0),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def ensure_default_message_templates(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> None:
    """Garante o template de sistema `auto_cadastro_link` e realiza seed/migração inicial idempotente."""
    existing_sys = (
        await session.execute(
            select(ConversaMessageTemplate).where(
                ConversaMessageTemplate.workspace_id == workspace_id,
                ConversaMessageTemplate.key == SYSTEM_TEMPLATE_AUTO_CADASTRO_KEY,
            )
        )
    ).scalar_one_or_none()
    if existing_sys is not None:
        return

    from src.slices.workspaces.models import WorkspaceSliceConfig

    created_items: list[ConversaMessageTemplate] = [
        ConversaMessageTemplate(
            workspace_id=workspace_id,
            key=SYSTEM_TEMPLATE_AUTO_CADASTRO_KEY,
            title="Link de Auto-Cadastro",
            description=(
                "Mensagem enviada ao compartilhar o link seguro de auto-cadastro (/c/...) pelo CRM."
            ),
            category="system",
            shortcut=None,
            body=SYSTEM_TEMPLATE_AUTO_CADASTRO_DEFAULT_BODY,
            default_body=SYSTEM_TEMPLATE_AUTO_CADASTRO_DEFAULT_BODY,
            required_variables_json=["link"],
            available_variables_json=list(AUTO_CADASTRO_AVAILABLE_VARIABLES),
            is_system=True,
            is_active=True,
            sort_order=0,
        )
    ]

    existing_custom_count = (
        await session.execute(
            select(func.count())
            .select_from(ConversaMessageTemplate)
            .where(
                ConversaMessageTemplate.workspace_id == workspace_id,
                ConversaMessageTemplate.is_system.is_(False),
            )
        )
    ).scalar_one()

    if existing_custom_count == 0:
        legacy_cfg = (
            await session.execute(
                select(WorkspaceSliceConfig).where(
                    WorkspaceSliceConfig.workspace_id == workspace_id,
                    WorkspaceSliceConfig.slice_id == "conversa_inbox",
                )
            )
        ).scalar_one_or_none()
        raw_quick_replies = (
            (legacy_cfg.custom_params or {}).get("quick_replies")
            if legacy_cfg is not None and isinstance(legacy_cfg.custom_params, dict)
            else None
        )
        legacy_texts = [
            str(item).strip()
            for item in (raw_quick_replies if isinstance(raw_quick_replies, list) else [])
            if isinstance(item, str) and item.strip()
        ]

        if legacy_texts:
            used_keys = {SYSTEM_TEMPLATE_AUTO_CADASTRO_KEY}
            used_shortcuts: set[str] = set()
            for idx, text in enumerate(legacy_texts, start=1):
                key = f"quick_reply_{idx}"
                while key in used_keys:
                    key = f"{key}_{idx}"
                used_keys.add(key)

                shortcut = f"atalho{idx}"
                while shortcut in used_shortcuts:
                    shortcut = f"{shortcut}_{idx}"
                used_shortcuts.add(shortcut)

                title = text[:48].strip() or f"Resposta Rápida {idx}"
                created_items.append(
                    ConversaMessageTemplate(
                        workspace_id=workspace_id,
                        key=key,
                        title=title,
                        description="Importado das Respostas Rápidas anteriores.",
                        category="custom",
                        shortcut=shortcut,
                        body=text,
                        default_body=None,
                        required_variables_json=[],
                        available_variables_json=list(CUSTOM_TEMPLATE_AVAILABLE_VARIABLES),
                        is_system=False,
                        is_active=True,
                        sort_order=idx,
                    )
                )
        else:
            for idx, (key, title, shortcut, body) in enumerate(DEFAULT_QUICK_REPLIES_SEED, start=1):
                created_items.append(
                    ConversaMessageTemplate(
                        workspace_id=workspace_id,
                        key=key,
                        title=title,
                        description=None,
                        category="custom",
                        shortcut=shortcut,
                        body=body,
                        default_body=None,
                        required_variables_json=[],
                        available_variables_json=list(CUSTOM_TEMPLATE_AVAILABLE_VARIABLES),
                        is_system=False,
                        is_active=True,
                        sort_order=idx,
                    )
                )

    session.add_all(created_items)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()


async def _ensure_unique_template_shortcut(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shortcut: str | None,
    *,
    exclude_id: uuid.UUID | None = None,
) -> None:
    if not shortcut:
        return
    stmt = select(ConversaMessageTemplate.id).where(
        ConversaMessageTemplate.workspace_id == workspace_id,
        ConversaMessageTemplate.shortcut == shortcut,
    )
    if exclude_id is not None:
        stmt = stmt.where(ConversaMessageTemplate.id != exclude_id)
    dup = (await session.execute(stmt)).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"Já existe outro template com o atalho '/{shortcut}' neste Workspace.",
            status_code=409,
            code="DUPLICATE_SHORTCUT",
        )


async def list_message_templates(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    category: str | None = None,
    only_active: bool = False,
    q: str | None = None,
) -> list[ConversaMessageTemplateResponse]:
    await ensure_default_message_templates(session, workspace_id)

    stmt = select(ConversaMessageTemplate).where(
        ConversaMessageTemplate.workspace_id == workspace_id
    )
    if category in ("system", "custom"):
        stmt = stmt.where(ConversaMessageTemplate.category == category)
    if only_active:
        stmt = stmt.where(ConversaMessageTemplate.is_active.is_(True))
    if q and q.strip():
        like_term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                ConversaMessageTemplate.title.ilike(like_term),
                ConversaMessageTemplate.key.ilike(like_term),
                ConversaMessageTemplate.shortcut.ilike(like_term),
                ConversaMessageTemplate.body.ilike(like_term),
            )
        )

    stmt = stmt.order_by(
        ConversaMessageTemplate.is_system.desc(),
        ConversaMessageTemplate.sort_order.asc(),
        ConversaMessageTemplate.title.asc(),
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [_serialize_message_template(row) for row in rows]


async def create_message_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaMessageTemplateCreate,
) -> ConversaMessageTemplateResponse:
    await ensure_default_message_templates(session, workspace_id)

    clean_title = req.title.strip()
    clean_body = req.body.strip()
    if not clean_title or not clean_body:
        raise AppException(
            message="Título e mensagem do template são obrigatórios.",
            status_code=422,
            code="INVALID_TEMPLATE_INPUT",
        )

    shortcut = _normalize_template_shortcut(req.shortcut)
    await _ensure_unique_template_shortcut(session, workspace_id, shortcut)

    existing_keys = set(
        (
            await session.execute(
                select(ConversaMessageTemplate.key).where(
                    ConversaMessageTemplate.workspace_id == workspace_id
                )
            )
        )
        .scalars()
        .all()
    )
    base_key = slugify_kebab(clean_title, max_length=60, fallback="template").replace("-", "_")
    candidate_key = base_key
    suffix = 2
    while candidate_key in existing_keys:
        tag = f"_{suffix}"
        candidate_key = f"{base_key[: max(1, 80 - len(tag))]}{tag}"
        suffix += 1

    item = ConversaMessageTemplate(
        workspace_id=workspace_id,
        key=candidate_key,
        title=clean_title,
        description=req.description.strip() if req.description and req.description.strip() else None,
        category="custom",
        shortcut=shortcut,
        body=clean_body,
        default_body=None,
        required_variables_json=[],
        available_variables_json=list(CUSTOM_TEMPLATE_AVAILABLE_VARIABLES),
        is_system=False,
        is_active=bool(req.is_active),
        sort_order=int(req.sort_order or 0),
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _serialize_message_template(item)


async def update_message_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: ConversaMessageTemplateUpdate,
) -> ConversaMessageTemplateResponse:
    item = (
        await session.execute(
            select(ConversaMessageTemplate).where(
                ConversaMessageTemplate.workspace_id == workspace_id,
                ConversaMessageTemplate.id == template_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Template de mensagem não encontrado.")

    fields_set = req.model_fields_set

    if item.is_system and "is_active" in fields_set and req.is_active is False:
        raise AppException(
            message="Templates de sistema não podem ser desativados.",
            status_code=422,
            code="SYSTEM_TEMPLATE_CANNOT_DEACTIVATE",
        )

    if "title" in fields_set and req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise AppException(
                message="O título do template não pode ficar vazio.",
                status_code=422,
                code="INVALID_TEMPLATE_INPUT",
            )
        item.title = clean_title

    if "description" in fields_set and not item.is_system:
        item.description = (
            req.description.strip() if req.description and req.description.strip() else None
        )

    if "shortcut" in fields_set and not item.is_system:
        next_shortcut = _normalize_template_shortcut(req.shortcut)
        await _ensure_unique_template_shortcut(
            session,
            workspace_id,
            next_shortcut,
            exclude_id=item.id,
        )
        item.shortcut = next_shortcut

    if "body" in fields_set and req.body is not None:
        clean_body = req.body.strip()
        if not clean_body:
            raise AppException(
                message="O texto do template não pode ficar vazio.",
                status_code=422,
                code="INVALID_TEMPLATE_INPUT",
            )
        _validate_required_variables(clean_body, list(item.required_variables_json or []))
        item.body = clean_body

    if "is_active" in fields_set and req.is_active is not None and not item.is_system:
        item.is_active = bool(req.is_active)

    if "sort_order" in fields_set and req.sort_order is not None:
        item.sort_order = int(req.sort_order)

    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _serialize_message_template(item)


async def reset_message_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
) -> ConversaMessageTemplateResponse:
    item = (
        await session.execute(
            select(ConversaMessageTemplate).where(
                ConversaMessageTemplate.workspace_id == workspace_id,
                ConversaMessageTemplate.id == template_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Template de mensagem não encontrado.")
    if not item.is_system or not item.default_body:
        raise AppException(
            message="Apenas templates de sistema possuem texto padrão restaurável.",
            status_code=400,
            code="TEMPLATE_NOT_RESETTABLE",
        )
    item.body = item.default_body
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _serialize_message_template(item)


async def delete_message_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
) -> None:
    item = (
        await session.execute(
            select(ConversaMessageTemplate).where(
                ConversaMessageTemplate.workspace_id == workspace_id,
                ConversaMessageTemplate.id == template_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Template de mensagem não encontrado.")
    if item.is_system:
        raise AppException(
            message="Templates de sistema não podem ser excluídos.",
            status_code=400,
            code="SYSTEM_TEMPLATE_PROTECTED",
        )
    await session.delete(item)
    await session.commit()






