"""Camada HTTP Dual da SoftForge WhatsApp API (`/api/wa/*` e `/api/v1/wa/*` — ADR-0009).

Exposição unificada com autenticação M2M (`apikey: wpp_live_...` por instância ou `Bearer sf_live_...` por workspace):
1. Camada Operacional & Protocolo (`/instance/*`, `/send/*`, `/message/*`, `/chat/*`, `/group/list`, `/user/avatar`)
2. Camada REST Rica de Dados e Mídias (`/data/instances`, `/data/chats`, `/data/groups`, `/data/contacts`, `/data/messages`, `/data/media/{code_or_id}`)
"""

from __future__ import annotations

import base64
import urllib.parse
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.database import get_db
from src.core.errors import AppException, ForbiddenException, NotFoundException, UnauthorizedException
from src.core.logging import logger
from src.core.ratelimit import check_rate_limit, get_rate_limiter
from src.slices.apikeys.service import authenticate_api_key
from src.slices.storage.models import StoredFile
from src.slices.storage.service import (
    build_efficient_file_response,
    format_file_code,
    get_stored_file,
    get_workspace_file_by_code,
    read_bytes,
)
from src.slices.whatsapp.media_repository import (
    DEFAULT_SIGNED_MEDIA_TTL_SECONDS,
    assert_hub_media_readable,
    build_hub_media_descriptor,
    create_signed_media_token,
    ingest_hub_media_item,
    link_hub_media_to_entity,
    lookup_hub_media_by_sha256,
    query_hub_media_catalog,
    resolve_raw_media_bytes_from_input,
    verify_signed_media_token,
)
from src.slices.whatsapp.media_storage_bridge import (
    bridge_whatsapp_media_to_storage,
    enrich_messages_with_storage_state,
    extract_stored_file_id_from_url,
    resolve_legacy_whatsapp_media_from_storage,
)
from src.slices.whatsapp.models import (
    WhatsAppConversation,
    WhatsAppInstance,
    WhatsAppMessage,
)
from src.slices.whatsapp.schemas import (
    WhatsAppMediaSendRequest,
    WhatsAppMessageSendRequest,
)
from src.slices.whatsapp.service import (
    disconnect_session,
    fetch_gateway_avatar,
    fetch_latest_messages_by_conversations,
    get_qr_code,
    get_status,
    normalize_whatsapp_target,
    reconnect_session,
    request_chat_history_sync,
    rescue_whatsapp_media_for_chat,
    send_media_message,
    send_message,
    start_session,
)
from src.slices.whatsapp.webhook_fanout import (
    INSTANCE_KEY_PREFIX,
    authenticate_instance_api_key,
    count_webhooks_by_instances,
    hash_instance_api_key,
    upsert_instance_webhook,
)

hub_router = APIRouter(
    tags=["WhatsApp API Hub"],
    dependencies=[
        Depends(check_rate_limit(requests=300, window_seconds=60, by="auto", action="whatsapp_hub"))
    ],
)


@dataclass
class HubAuthContext:
    workspace_id: uuid.UUID
    instance: WhatsAppInstance | None
    auth_kind: str  # "instance_key" | "workspace_key"
    scopes: list[str]


def _extract_raw_token(
    apikey_header: str | None,
    authorization_header: str | None,
) -> str:
    if apikey_header and apikey_header.strip():
        return apikey_header.strip()
    if authorization_header and authorization_header.strip():
        raw_auth = authorization_header.strip()
        if raw_auth.lower().startswith("bearer "):
            return raw_auth[7:].strip()
        return raw_auth
    raise UnauthorizedException(
        message="Credencial ausente. Informe o cabeçalho 'apikey: wpp_live_...' ou 'Authorization: Bearer sf_live_...'."
    )


def _check_workspace_key_scope(scopes: list[str], write: bool = False) -> None:
    norm = {str(s).strip().lower() for s in (scopes or [])}
    if "*" in norm or "whatsapp:*" in norm or "whatsapp:admin" in norm:
        return
    if not write and norm & {"whatsapp:read", "read", "whatsapp:write", "write"}:
        return
    if write and norm & {"whatsapp:write", "write"}:
        return
    raise ForbiddenException(message="A chave de API do workspace não possui escopo para o WhatsApp Hub.")


async def get_hub_auth(
    session: Annotated[AsyncSession, Depends(get_db)],
    apikey: Annotated[str | None, Header(alias="apikey")] = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_instance_id: Annotated[str | None, Header(alias="X-Instance-Id")] = None,
    instance_id: Annotated[str | None, Query(description="ID ou nome opcional da instância (para chaves sf_live_...)")] = None,
    instance: Annotated[str | None, Query(description="Alias de nome/ID da instância")] = None,
) -> HubAuthContext:
    """Resolve autenticação M2M por `apikey` de instância (`wpp_live_...`) ou chave de workspace (`sf_live_...`)."""
    raw_token = _extract_raw_token(apikey, authorization)
    token_bucket = f"wa_hub_tok:{hash_instance_api_key(raw_token)[:16]}"
    rl_res = await get_rate_limiter().is_allowed(token_bucket, limit=300, window_seconds=60)
    if not rl_res.allowed:
        raise AppException(
            message="Cota de requisições excedida para esta credencial do WhatsApp Hub.",
            status_code=429,
        )
    requested_selector = (instance_id or instance or x_instance_id or "").strip()

    if raw_token.startswith(INSTANCE_KEY_PREFIX) or not raw_token.startswith("sf_"):
        inst = await authenticate_instance_api_key(session, raw_token)
        if inst is not None:
            if not getattr(inst, "enable_external_api", True):
                raise ForbiddenException(
                    message="O objetivo 'API & Webhooks Externos' está desativado nesta instância do WhatsApp."
                )
            if requested_selector:
                if requested_selector != str(inst.id) and requested_selector.lower() != inst.name.lower():
                    raise ForbiddenException(
                        message="A apikey informada pertence exclusivamente a outra instância do WhatsApp."
                    )
            return HubAuthContext(
                workspace_id=inst.workspace_id,
                instance=inst,
                auth_kind="instance_key",
                scopes=["whatsapp:*"],
            )

    ws_key = await authenticate_api_key(session, raw_token)
    if ws_key is not None:
        _check_workspace_key_scope(ws_key.scopes or ["*"], write=False)
        resolved_inst: WhatsAppInstance | None = None
        if requested_selector:
            resolved_inst = await _resolve_workspace_instance_selector(
                session, ws_key.workspace_id, requested_selector
            )
            if not getattr(resolved_inst, "enable_external_api", True):
                raise ForbiddenException(
                    message="O objetivo 'API & Webhooks Externos' está desativado nesta instância do WhatsApp."
                )
        else:
            stmt = (
                select(WhatsAppInstance)
                .where(
                    WhatsAppInstance.workspace_id == ws_key.workspace_id,
                    WhatsAppInstance.is_active.is_(True),
                    WhatsAppInstance.enable_external_api.is_(True),
                )
                .order_by(
                    (WhatsAppInstance.status == "connected").desc(),
                    WhatsAppInstance.created_at.asc(),
                )
            )
            active_list = list((await session.execute(stmt)).scalars().all())
            if len(active_list) == 1:
                resolved_inst = active_list[0]

        return HubAuthContext(
            workspace_id=ws_key.workspace_id,
            instance=resolved_inst,
            auth_kind="workspace_key",
            scopes=list(ws_key.scopes or ["*"]),
        )

    raise UnauthorizedException(message="Chave de API inválida, revogada ou instância inativa.")


async def _resolve_workspace_instance_selector(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    selector: str,
) -> WhatsAppInstance:
    clean = selector.strip()
    try:
        as_uuid = uuid.UUID(clean)
        stmt = select(WhatsAppInstance).where(
            WhatsAppInstance.id == as_uuid,
            WhatsAppInstance.workspace_id == workspace_id,
            WhatsAppInstance.is_active.is_(True),
        )
        found = (await session.execute(stmt)).scalar_one_or_none()
        if found:
            return found
    except ValueError:
        pass

    stmt_name = select(WhatsAppInstance).where(
        WhatsAppInstance.workspace_id == workspace_id,
        WhatsAppInstance.is_active.is_(True),
        func.lower(WhatsAppInstance.name) == clean.lower(),
    )
    found_by_name = (await session.execute(stmt_name)).scalars().first()
    if not found_by_name:
        raise NotFoundException(message=f"Instância ativa '{clean}' não encontrada neste workspace.")
    return found_by_name


async def require_hub_instance(
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
) -> WhatsAppInstance:
    if auth.instance is None:
        raise AppException(
            message="Informe 'instance_id' (query ou X-Instance-Id) ao autenticar com chave de workspace em múltiplas instâncias, ou utilize a 'apikey' dedicada da instância.",
            status_code=400,
        )
    if not getattr(auth.instance, "enable_external_api", True):
        raise ForbiddenException(
            message="O objetivo 'API & Webhooks Externos' está desativado nesta instância do WhatsApp."
        )
    return auth.instance


async def require_hub_write_instance(
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
) -> WhatsAppInstance:
    if auth.auth_kind == "workspace_key":
        _check_workspace_key_scope(auth.scopes, write=True)
    if auth.instance is None:
        raise AppException(
            message="Informe 'instance_id' (query ou X-Instance-Id) ou utilize a 'apikey' dedicada da instância.",
            status_code=400,
        )
    if not getattr(auth.instance, "enable_external_api", True):
        raise ForbiddenException(
            message="O objetivo 'API & Webhooks Externos' está desativado nesta instância do WhatsApp."
        )
    return auth.instance


# ---------------------------------------------------------------------------
# Schemas Operacionais & Ações de Protocolo da SoftForge WhatsApp API
# ---------------------------------------------------------------------------


class HubConnectRequest(BaseModel):
    webhookUrl: str | None = Field(default=None, description="URL HTTP/HTTPS do sistema consumidor")
    webhook_url: str | None = None
    subscribe: list[str] | None = Field(default=None, description="Lista de eventos inscritos")
    name: str | None = Field(default=None, description="Nome amigável do sistema assinante")


class HubQuotedInput(BaseModel):
    messageId: str | None = None
    message_id: str | None = None
    participant: str | None = None
    text: str | None = None


class HubSendTextRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    text: str | None = None
    content: str | None = None
    quoted: HubQuotedInput | None = None
    mentionedJid: list[str] = Field(default_factory=list)
    mentioned_jids: list[str] = Field(default_factory=list)
    mentionAll: bool = False
    mention_all: bool = False
    sender_name: str | None = None
    context_ref: str | None = None


class HubSendMediaRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    type: str = Field(default="document", description="image, video, audio, document ou sticker")
    url: str | None = Field(default=None, description="URL HTTP, base64, data URI ou código ARQ-XXXX")
    media_data: str | None = None
    storedFileId: uuid.UUID | None = None
    storedFileCode: str | None = None
    caption: str | None = None
    filename: str | None = None
    mimetype: str | None = None
    ptt: bool = False
    isVoiceNote: bool = False
    quoted: HubQuotedInput | None = None
    mentionedJid: list[str] = Field(default_factory=list)
    mentioned_jids: list[str] = Field(default_factory=list)
    mentionAll: bool = False
    mention_all: bool = False
    sender_name: str | None = None
    context_ref: str | None = None


class HubLinkContextRequest(BaseModel):
    message_ids: list[uuid.UUID] = Field(default_factory=list)
    external_ids: list[str] = Field(default_factory=list)
    chat_jid: str | None = None
    context_ref: str | None = None


class HubReactionRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    messageId: str | None = None
    message_id: str | None = None
    senderJid: str | None = None
    sender_jid: str | None = None
    emoji: str = ""


class HubEditMessageRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    messageId: str | None = None
    message_id: str | None = None
    text: str = Field(min_length=1, max_length=4096)


class HubRevokeMessageRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    messageId: str | None = None
    message_id: str | None = None
    senderJid: str | None = None
    sender_jid: str | None = None


class HubPresenceRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    state: str | None = None
    presence: str | None = None


class HubMarkReadRequest(BaseModel):
    number: str | None = None
    to: str | None = None
    messageIds: list[str] = Field(default_factory=list)
    message_ids: list[str] = Field(default_factory=list)
    senderJid: str | None = None
    sender_jid: str | None = None
    played: bool = False


class HubAvatarRequest(BaseModel):
    number: str = Field(min_length=3, max_length=120)
    preview: bool = True


class HubMediaIngestRequest(BaseModel):
    media_data: str | None = Field(
        default=None,
        description="Binário codificado em base64/data-URI ou URL HTTP(S) de origem",
    )
    url: str | None = None
    filename: str | None = Field(default=None, max_length=255)
    mimetype: str | None = Field(default=None, max_length=120)
    media_type: str | None = Field(default=None, description="image, video, audio, document ou sticker")
    module_key: str = Field(default="whatsapp", max_length=60)
    context_group: str = Field(default="instances", max_length=60)
    context_id: str = Field(default="", max_length=140)
    context_label: str | None = Field(default=None, max_length=255)
    target_route: str | None = Field(default="/crm/wpp/whatsapp", max_length=500)
    external_ref: str | None = Field(default=None, max_length=160)
    caption: str | None = Field(default=None, max_length=500)
    contact_phone: str | None = Field(default=None, max_length=80)
    person_id: uuid.UUID | None = None


class HubMediaSignRequest(BaseModel):
    ttl_seconds: int = Field(
        default=DEFAULT_SIGNED_MEDIA_TTL_SECONDS,
        ge=60,
        le=604800,
        description="Validade em segundos da URL temporária assinada (padrão 24h, máx. 7 dias)",
    )


class HubMediaLinkRequest(BaseModel):
    module_key: str = Field(
        min_length=2,
        max_length=60,
        description="Módulo OmniChannel de destino (conversa, tickets, suprimentos, financas, projects, pessoas ou sistema externo)",
    )
    context_group: str = Field(
        default="entity",
        max_length=60,
        description="Subpasta lógica (deals, bookings, chamados, tarefas, acionamentos, direct, groups, entity)",
    )
    context_id: str = Field(min_length=1, max_length=140, description="ID ou código da entidade vinculada")
    context_label: str | None = Field(default=None, max_length=255)
    target_route: str | None = Field(default=None, max_length=500)
    external_ref: str | None = Field(default=None, max_length=160)
    caption: str | None = Field(default=None, max_length=500)
    contact_phone: str | None = Field(default=None, max_length=80)
    person_id: uuid.UUID | None = None


# ---------------------------------------------------------------------------
# Camada A — Endpoints Operacionais & Ações de Protocolo (`/api/wa/*`)
# ---------------------------------------------------------------------------


@hub_router.get("/instance/status", summary="Status de conexão da instância WhatsApp")
async def hub_instance_status(
    instance: Annotated[WhatsAppInstance, Depends(require_hub_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    st = await get_status(session, instance.workspace_id, instance.id)
    jid_val = st.jid or (f"{st.phone}@s.whatsapp.net" if st.phone else None)
    data = {
        "Connected": st.connected,
        "LoggedIn": st.logged_in,
        "jid": jid_val,
        "JID": jid_val,
        "name": st.name or instance.name,
        "Name": st.name or instance.name,
        "phone": st.phone,
        "status": st.status,
        "instance_id": str(instance.id),
    }
    return {
        "data": data,
        "Connected": st.connected,
        "LoggedIn": st.logged_in,
        "jid": jid_val,
    }


@hub_router.post("/instance/connect", summary="Registra/atualiza webhook assinante e inicia conexão")
async def hub_instance_connect(
    req: HubConnectRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    target_url = (req.webhookUrl or req.webhook_url or "").strip()
    webhook_id_str: str | None = None
    if target_url:
        sub = await upsert_instance_webhook(
            session=session,
            workspace_id=instance.workspace_id,
            instance_id=instance.id,
            url=target_url,
            subscribed_events=req.subscribe,
            name=req.name,
            is_active=True,
        )
        webhook_id_str = str(sub.id)

    st = await get_status(session, instance.workspace_id, instance.id)
    if not st.logged_in and st.status in ("disconnected", "error"):
        await start_session(session, instance.workspace_id, instance.id)
        st = await get_status(session, instance.workspace_id, instance.id)

    jid_val = st.jid or instance.jid or (f"{st.phone}@s.whatsapp.net" if st.phone else None)
    return {
        "ok": True,
        "jid": jid_val,
        "data": {
            "jid": jid_val,
            "JID": jid_val,
            "status": st.status,
            "Connected": st.connected,
            "LoggedIn": st.logged_in,
            "webhook_id": webhook_id_str,
            "webhook_registered": bool(webhook_id_str),
        },
    }


@hub_router.post("/instance/reconnect", summary="Reconecta socket WhatsApp sem deslogar aparelho")
async def hub_instance_reconnect(
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    st = await reconnect_session(session, instance.workspace_id, instance.id)
    return {
        "ok": True,
        "data": {
            "Connected": st.connected,
            "LoggedIn": st.logged_in,
            "jid": st.jid,
            "status": st.status,
        },
    }


@hub_router.get("/instance/qr", summary="Obtém QR Code de pareamento da instância")
async def hub_instance_qr(
    instance: Annotated[WhatsAppInstance, Depends(require_hub_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    qr = await get_qr_code(session, instance.workspace_id, instance.id)
    if not qr.qr_code and not qr.qr_base64 and instance.status == "disconnected":
        qr = await start_session(session, instance.workspace_id, instance.id)

    code_out = qr.qr_base64 or qr.qr_code
    return {
        "qrcode": code_out,
        "data": {
            "qrcode": code_out,
            "Code": qr.qr_code or code_out,
            "base64": qr.qr_base64,
            "status": qr.status,
        },
    }


@hub_router.post("/instance/logout", summary="Desconecta e faz logout da sessão WhatsApp")
@hub_router.delete("/instance/logout", summary="Desconecta e faz logout da sessão WhatsApp")
async def hub_instance_logout(
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    await disconnect_session(session, instance.workspace_id, instance.id)
    return {"ok": True, "data": {"status": "disconnected"}}


@hub_router.post("/send/text", summary="Envia mensagem de texto (suporta citação e menções)")
async def hub_send_text(
    req: HubSendTextRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    recipient = (req.number or req.to or "").strip()
    body_text = (req.text if req.text is not None else req.content) or ""
    if not recipient or not body_text.strip():
        raise AppException(message="Parâmetros 'number' e 'text' são obrigatórios.", status_code=400)

    q_id = (req.quoted.messageId or req.quoted.message_id) if req.quoted else None
    q_part = req.quoted.participant if req.quoted else None
    q_txt = req.quoted.text if req.quoted else None
    mentions = list(req.mentionedJid or req.mentioned_jids or [])

    msg = await send_message(
        session=session,
        workspace_id=instance.workspace_id,
        instance_id=instance.id,
        req=WhatsAppMessageSendRequest(
            to_phone=recipient,
            content=body_text,
            quoted_message_id=q_id,
            quoted_participant=q_part,
            quoted_text=q_txt,
            mentioned_jids=mentions,
            mention_all=bool(req.mentionAll or req.mention_all),
            sender_name=req.sender_name,
            context_ref=req.context_ref,
        ),
    )
    ext_id = msg.external_id or str(msg.id)
    return {
        "id": ext_id,
        "Info": {"ID": ext_id},
        "data": {
            "Info": {"ID": ext_id},
            "id": ext_id,
            "message_uuid": str(msg.id),
            "conversation_code": msg.conversation_code,
            "status": msg.status,
        },
    }


@hub_router.post("/send/media", summary="Envia mídia (URL, base64 ou ARQ-XXXX) e unifica em Arquivos")
async def hub_send_media(
    req: HubSendMediaRequest,
    request: Request,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    recipient = (req.number or req.to or "").strip()
    media_payload = req.url or req.media_data
    if not recipient or (not media_payload and not req.storedFileId and not req.storedFileCode):
        raise AppException(
            message="Parâmetros 'number' e 'url' (ou 'storedFileCode') são obrigatórios.",
            status_code=400,
        )

    m_type = (req.type or "document").strip().lower()
    if m_type == "image" and (
        (req.mimetype and "webp" in req.mimetype.lower())
        or (req.filename and req.filename.lower().endswith(".webp") and not (req.caption or "").strip())
    ):
        # Converte automaticamente envios .webp sem legenda (type="image") em figurinha nativa (sticker)
        m_type = "sticker"

    q_id = (req.quoted.messageId or req.quoted.message_id) if req.quoted else None
    q_part = req.quoted.participant if req.quoted else None
    q_txt = req.quoted.text if req.quoted else None
    mentions = list(req.mentionedJid or req.mentioned_jids or [])

    msg = await send_media_message(
        session=session,
        workspace_id=instance.workspace_id,
        instance_id=instance.id,
        req=WhatsAppMediaSendRequest(
            to_phone=recipient,
            media_type=m_type,
            media_data=media_payload,
            stored_file_id=req.storedFileId,
            stored_file_code=req.storedFileCode,
            filename=req.filename,
            mimetype=req.mimetype,
            caption=req.caption or None,
            is_voice_note=bool(req.ptt or req.isVoiceNote or m_type == "audio"),
            quoted_message_id=q_id,
            quoted_participant=q_part,
            quoted_text=q_txt,
            mentioned_jids=mentions,
            mention_all=bool(req.mentionAll or req.mention_all),
            sender_name=req.sender_name,
            context_ref=req.context_ref,
        ),
        sender_user_id=None,
    )
    ext_id = msg.external_id or str(msg.id)
    st_map = await enrich_messages_with_storage_state(session, instance.workspace_id, [msg])
    st_fid, st_code, _ = st_map.get(msg.id, (None, None, False))
    origin = _resolve_public_origin(request)
    signed_media_url: str | None = None
    if st_fid is not None:
        tok, _ = create_signed_media_token(instance.workspace_id, st_fid, thumb=False)
        signed_media_url = f"{origin}/api/wa/media/s/{tok}"

    return {
        "id": ext_id,
        "Info": {"ID": ext_id},
        "data": {
            "Info": {"ID": ext_id},
            "id": ext_id,
            "message_uuid": str(msg.id),
            "media_url": msg.media_url,
            "stored_file_id": str(st_fid) if st_fid else None,
            "stored_file_code": st_code,
            "hub_media_url": f"/api/wa/data/media/{st_code}" if st_code else None,
            "signed_url": signed_media_url,
            "status": msg.status,
        },
    }


async def _call_gateway_protocol_action(
    method: str,
    url: str,
    json_body: dict[str, Any],
    fallback_data: dict[str, Any],
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Executa mutação de protocolo no Go gateway propagando erros HTTP 4xx/5xx reais."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(method, url, json=json_body)
        if resp.status_code in (200, 201):
            parsed = resp.json()
            return parsed if isinstance(parsed, dict) else fallback_data
        raise AppException(
            message=f"Gateway WhatsApp retornou HTTP {resp.status_code}: {resp.text[:200]}",
            status_code=resp.status_code if 400 <= resp.status_code < 500 else 502,
        )
    except AppException:
        raise
    except httpx.RequestError as exc:
        if settings.is_production:
            raise AppException(
                message="Gateway WhatsApp indisponível no momento.",
                status_code=503,
            ) from exc
        logger.warning(f"[WhatsAppHub] Gateway offline em dev/test ({url}): {exc}")
        return fallback_data


@hub_router.post("/send/reaction", summary="Envia ou remove reação emoji em uma mensagem")
async def hub_send_reaction(
    req: HubReactionRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    target = (req.number or req.to or "").strip()
    msg_id = (req.messageId or req.message_id or "").strip()
    if not target or not msg_id:
        raise AppException(message="Parâmetros 'number' e 'messageId' são obrigatórios.", status_code=400)

    gateway_to, _, _ = normalize_whatsapp_target(target)
    gw_resp_data = await _call_gateway_protocol_action(
        "POST",
        f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/reactions",
        {
            "to": gateway_to,
            "message_id": msg_id,
            "sender_jid": req.senderJid or req.sender_jid or "",
            "emoji": req.emoji,
        },
        fallback_data={"ok": True, "target_id": msg_id, "emoji": req.emoji},
    )

    stmt = select(WhatsAppMessage).where(
        WhatsAppMessage.workspace_id == instance.workspace_id,
        WhatsAppMessage.instance_id == instance.id,
        WhatsAppMessage.external_id == msg_id,
    )
    for m_row in (await session.execute(stmt)).scalars().all():
        reactions_copy = dict(m_row.reactions_json or {})
        if req.emoji:
            reactions_copy["me"] = req.emoji
        else:
            reactions_copy.pop("me", None)
        m_row.reactions_json = reactions_copy
        session.add(m_row)
    await session.flush()

    return {"ok": True, "data": gw_resp_data}


@hub_router.post("/message/edit", summary="Edita o texto de uma mensagem enviada")
async def hub_edit_message(
    req: HubEditMessageRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    target = (req.number or req.to or "").strip()
    msg_id = (req.messageId or req.message_id or "").strip()
    if not target or not msg_id:
        raise AppException(message="Parâmetros 'number' e 'messageId' são obrigatórios.", status_code=400)

    gateway_to, _, _ = normalize_whatsapp_target(target)
    gw_resp_data = await _call_gateway_protocol_action(
        "POST",
        f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/messages/{urllib.parse.quote(msg_id)}/edit",
        {"to": gateway_to, "text": req.text},
        fallback_data={"ok": True, "edited_message_id": msg_id},
    )

    stmt = select(WhatsAppMessage).where(
        WhatsAppMessage.workspace_id == instance.workspace_id,
        WhatsAppMessage.instance_id == instance.id,
        WhatsAppMessage.external_id == msg_id,
    )
    for m_row in (await session.execute(stmt)).scalars().all():
        m_row.content = req.text
        m_row.is_edited = True
        session.add(m_row)
    await session.flush()

    return {"ok": True, "data": gw_resp_data}


@hub_router.post("/message/revoke", summary="Apaga mensagem enviada para todos (Revoke)")
@hub_router.delete("/message/revoke", summary="Apaga mensagem enviada para todos (Revoke)")
async def hub_revoke_message(
    req: HubRevokeMessageRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    target = (req.number or req.to or "").strip()
    msg_id = (req.messageId or req.message_id or "").strip()
    if not target or not msg_id:
        raise AppException(message="Parâmetros 'number' e 'messageId' são obrigatórios.", status_code=400)

    gateway_to, _, _ = normalize_whatsapp_target(target)
    gw_resp_data = await _call_gateway_protocol_action(
        "POST",
        f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/messages/{urllib.parse.quote(msg_id)}/revoke",
        {
            "to": gateway_to,
            "sender_jid": req.senderJid or req.sender_jid or "",
        },
        fallback_data={"ok": True, "revoked_message_id": msg_id},
    )

    stmt = select(WhatsAppMessage).where(
        WhatsAppMessage.workspace_id == instance.workspace_id,
        WhatsAppMessage.instance_id == instance.id,
        WhatsAppMessage.external_id == msg_id,
    )
    for m_row in (await session.execute(stmt)).scalars().all():
        m_row.is_revoked = True
        m_row.status = "revoked"
        session.add(m_row)
    await session.flush()

    return {"ok": True, "data": gw_resp_data}


@hub_router.post("/chat/presence", summary="Envia presença de digitação ou gravação de áudio")
async def hub_chat_presence(
    req: HubPresenceRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
) -> dict[str, Any]:
    target = (req.number or req.to or "").strip()
    state = (req.state or req.presence or "composing").strip().lower()
    if not target:
        raise AppException(message="Parâmetro 'number' é obrigatório.", status_code=400)

    gateway_to, _, _ = normalize_whatsapp_target(target)
    await _call_gateway_protocol_action(
        "POST",
        f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/presence",
        {"to": gateway_to, "state": state},
        fallback_data={"ok": True, "state": state},
        timeout=6.0,
    )

    return {"ok": True, "data": {"state": state}}


@hub_router.post("/chat/mark-read", summary="Marca mensagens como lidas/reproduzidas no WhatsApp")
async def hub_chat_mark_read(
    req: HubMarkReadRequest,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    target = (req.number or req.to or "").strip()
    ids = [str(i).strip() for i in (req.messageIds or req.message_ids or []) if str(i).strip()]
    if not target or not ids:
        raise AppException(message="Parâmetros 'number' e 'messageIds' são obrigatórios.", status_code=400)

    gateway_to, _, _ = normalize_whatsapp_target(target)
    await _call_gateway_protocol_action(
        "POST",
        f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/read",
        {
            "to": gateway_to,
            "sender_jid": req.senderJid or req.sender_jid or "",
            "message_ids": ids,
            "played": req.played,
        },
        fallback_data={"ok": True, "count": len(ids)},
        timeout=8.0,
    )

    stmt = select(WhatsAppMessage).where(
        WhatsAppMessage.workspace_id == instance.workspace_id,
        WhatsAppMessage.instance_id == instance.id,
        WhatsAppMessage.external_id.in_(ids),
    )
    for m_row in (await session.execute(stmt)).scalars().all():
        if m_row.status != "revoked":
            m_row.status = "played" if req.played else "read"
            session.add(m_row)
    await session.flush()

    return {"ok": True, "data": {"count": len(ids)}}


@hub_router.get("/group/list", summary="Lista grupos ativos (@g.us) da instância WhatsApp")
async def hub_group_list(
    instance: Annotated[WhatsAppInstance, Depends(require_hub_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    groups_by_jid: dict[str, dict[str, Any]] = {}

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/groups"
            )
            if resp.status_code == 200:
                gw_json = resp.json()
                for g in gw_json.get("data") or gw_json.get("groups") or []:
                    jid = str(g.get("JID") or g.get("jid") or "").strip().lower()
                    if jid.endswith("@g.us"):
                        name = str(g.get("Name") or g.get("name") or g.get("subject") or jid).strip()
                        groups_by_jid[jid] = {
                            "JID": jid,
                            "jid": jid,
                            "Name": name,
                            "name": name,
                            "subject": name,
                            "description": g.get("description") or "",
                            "participant_count": int(g.get("participant_count") or 0),
                            "participants": g.get("participants") or [],
                        }
    except Exception:
        pass

    # Complementa com grupos já persistidos no banco caso o gateway esteja offline ou em cache
    try:
        from src.slices.conversa.models import ConversaWhatsAppGroup

        g_stmt = select(ConversaWhatsAppGroup).where(
            ConversaWhatsAppGroup.workspace_id == instance.workspace_id
        )
        for db_g in (await session.execute(g_stmt)).scalars().all():
            jid = (db_g.group_jid or "").strip().lower()
            if jid.endswith("@g.us") and jid not in groups_by_jid:
                groups_by_jid[jid] = {
                    "JID": jid,
                    "jid": jid,
                    "Name": db_g.subject or jid,
                    "name": db_g.subject or jid,
                    "subject": db_g.subject or jid,
                    "description": db_g.description or "",
                    "participant_count": int(db_g.participant_count or 0),
                    "participants": [],
                }
    except ImportError:
        pass

    conv_grp_stmt = select(WhatsAppConversation).where(
        WhatsAppConversation.workspace_id == instance.workspace_id,
        WhatsAppConversation.instance_id == instance.id,
        WhatsAppConversation.contact_phone.like("%@g.us"),
    )
    for c_grp in (await session.execute(conv_grp_stmt)).scalars().all():
        jid = c_grp.contact_phone.strip().lower()
        if jid not in groups_by_jid:
            name = c_grp.contact_name or jid
            groups_by_jid[jid] = {
                "JID": jid,
                "jid": jid,
                "Name": name,
                "name": name,
                "subject": name,
                "description": "",
                "participant_count": 0,
                "participants": [],
            }

    groups_list = list(groups_by_jid.values())
    return {"data": groups_list, "groups": groups_list}


def _resolve_public_origin(request: Request) -> str:
    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip() or "https"
    if fwd_host and fwd_host.split(":")[0].lower() not in ("api", "localhost", "127.0.0.1", "0.0.0.0"):
        return f"{fwd_proto}://{fwd_host}".rstrip("/")

    base_str = str(request.base_url).rstrip("/")
    parsed_host = (urllib.parse.urlparse(base_str).hostname or "").lower()
    if parsed_host in ("api", "localhost", "127.0.0.1", "0.0.0.0") and settings.FRONTEND_URL:
        fe_clean = settings.FRONTEND_URL.strip().rstrip("/")
        fe_host = (urllib.parse.urlparse(fe_clean).hostname or "").lower()
        if fe_host and fe_host not in ("localhost", "127.0.0.1", "0.0.0.0"):
            return fe_clean
    return base_str


async def _assert_hub_media_access(
    session: AsyncSession,
    stored: StoredFile,
) -> None:
    await assert_hub_media_readable(session, stored)


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None:
        return default
    if isinstance(val, dict):
        val = val.get("low", default)
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return default


@hub_router.post("/user/avatar", summary="Obtém URL/bytes do avatar de contato ou grupo")
async def hub_user_avatar(
    req: HubAvatarRequest,
    request: Request,
    instance: Annotated[WhatsAppInstance, Depends(require_hub_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    avatar = await fetch_gateway_avatar(
        session,
        instance.workspace_id,
        req.number,
        instance_id=instance.id,
    )
    if not avatar:
        return {"url": "", "data": {"url": "", "URL": ""}}

    media_bytes, content_type = avatar
    origin = _resolve_public_origin(request)
    encoded_target = urllib.parse.quote(req.number.strip())
    avatar_url = f"{origin}/api/v1/whatsapp/avatars/{instance.workspace_id}?target={encoded_target}"
    b64_uri = f"data:{content_type};base64,{base64.b64encode(media_bytes).decode('ascii')}"
    return {
        "url": avatar_url,
        "data": {
            "url": avatar_url,
            "URL": avatar_url,
            "base64": b64_uri,
            "mimetype": content_type,
        },
    }


@hub_router.post("/chat/history-sync", summary="Solicita lote de histórico sob demanda ao WhatsApp")
async def hub_chat_history_sync(
    payload: dict[str, Any],
    instance: Annotated[WhatsAppInstance, Depends(require_hub_write_instance)],
) -> dict[str, Any]:
    return await request_chat_history_sync(instance, payload)


def _extract_media_sub_object(body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    raw_msg = body.get("message")
    msg_container: dict[str, Any] = raw_msg if isinstance(raw_msg, dict) else body
    key_map = {
        "imageMessage": "image",
        "videoMessage": "video",
        "audioMessage": "audio",
        "documentMessage": "document",
        "stickerMessage": "sticker",
    }
    for sub_key, media_kind in key_map.items():
        cand_sub = msg_container.get(sub_key)
        if isinstance(cand_sub, dict):
            return media_kind, cand_sub
    return str(body.get("type") or body.get("media_type") or "document"), msg_container


@hub_router.post("/message/downloadmedia", summary="Baixa/descriptografa mídia do WhatsApp em base64")
async def hub_download_media(
    body: dict[str, Any],
    instance: Annotated[WhatsAppInstance, Depends(require_hub_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    media_kind, media_obj = _extract_media_sub_object(body)

    # 1. Resolução rápida pelo Hub Único de Arquivos (código ARQ-XXXX, messageId ou URL local)
    explicit_code = str(
        body.get("storedFileCode")
        or body.get("stored_file_code")
        or media_obj.get("stored_file_code")
        or ""
    ).strip()
    raw_url = str(media_obj.get("url") or media_obj.get("URL") or body.get("url") or "").strip()
    if not explicit_code and "/api/wa/data/media/" in raw_url:
        explicit_code = raw_url.split("/api/wa/data/media/", 1)[1].split("?", 1)[0].strip("/")

    if explicit_code:
        stored = await get_workspace_file_by_code(session, instance.workspace_id, explicit_code)
        await _assert_hub_media_access(session, stored)
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
        raw_bytes = read_bytes(stored.storage_path)
        b64_data = base64.b64encode(raw_bytes).decode("ascii")
        code_fmt = format_file_code(stored)
        return {
            "Data": b64_data,
            "Mimetype": stored.content_type,
            "data": {
                "Data": b64_data,
                "Mimetype": stored.content_type,
                "stored_file_code": code_fmt,
            },
        }

    fid_from_url = extract_stored_file_id_from_url(raw_url)
    if fid_from_url is None and body.get("messageId"):
        msg_row = (
            await session.execute(
                select(WhatsAppMessage).where(
                    WhatsAppMessage.workspace_id == instance.workspace_id,
                    WhatsAppMessage.instance_id == instance.id,
                    WhatsAppMessage.external_id == str(body["messageId"]).strip(),
                )
            )
        ).scalars().first()
        if msg_row and msg_row.media_url:
            fid_from_url = extract_stored_file_id_from_url(msg_row.media_url)
            if not raw_url:
                raw_url = msg_row.media_url

    if fid_from_url is not None:
        stored = await get_workspace_file_by_code(session, instance.workspace_id, str(fid_from_url))
        await _assert_hub_media_access(session, stored)
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
        raw_bytes = read_bytes(stored.storage_path)
        b64_data = base64.b64encode(raw_bytes).decode("ascii")
        code_fmt = format_file_code(stored)
        return {
            "Data": b64_data,
            "Mimetype": stored.content_type,
            "data": {
                "Data": b64_data,
                "Mimetype": stored.content_type,
                "stored_file_code": code_fmt,
            },
        }

    if "/whatsapp/media/" in raw_url:
        tail = raw_url.split("/whatsapp/media/", 1)[1].split("?", 1)[0]
        if "/" in tail:
            _, fname = tail.split("/", 1)
            legacy_resolved = await resolve_legacy_whatsapp_media_from_storage(session, instance.id, fname)
            if legacy_resolved is not None:
                raw_bytes, ct = legacy_resolved
                b64_data = base64.b64encode(raw_bytes).decode("ascii")
                return {
                    "Data": b64_data,
                    "Mimetype": ct,
                    "data": {"Data": b64_data, "Mimetype": ct},
                }

    # 2. Descriptografia E2E sob demanda via Go Gateway (DownloadMediaWithPath)
    direct_path = str(media_obj.get("directPath") or media_obj.get("direct_path") or "").strip()
    media_key = str(media_obj.get("mediaKey") or media_obj.get("media_key") or "").strip()
    file_enc = str(media_obj.get("fileEncSHA256") or media_obj.get("file_enc_sha256") or "").strip()
    file_sha = str(media_obj.get("fileSHA256") or media_obj.get("file_sha256") or "").strip()
    file_len = _safe_int(media_obj.get("fileLength") or media_obj.get("file_length"))
    mime_hint = str(
        media_obj.get("mimetype") or media_obj.get("Mimetype") or media_obj.get("mimeType") or ""
    ).strip()
    fname_hint = str(media_obj.get("fileName") or media_obj.get("filename") or "").strip() or None

    if not direct_path or not media_key:
        raise NotFoundException(
            message="Mídia não encontrada localmente e metadados E2E ('directPath'/'mediaKey') ausentes."
        )

    async with httpx.AsyncClient(timeout=28.0) as client:
        resp = await client.post(
            f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/download-media",
            json={
                "direct_path": direct_path,
                "media_key": media_key,
                "file_enc_sha256": file_enc,
                "file_sha256": file_sha,
                "file_length": file_len,
                "media_type": media_kind,
                "mimetype": mime_hint,
            },
        )
    if resp.status_code != 200:
        raise AppException(
            message=f"Falha ao descriptografar mídia no gateway: {resp.text[:200]}",
            status_code=502,
        )

    gw_data = resp.json()
    b64_out = str(gw_data.get("data_base64") or "")
    mime_out = str(gw_data.get("mimetype") or mime_hint or "application/octet-stream")

    stored_code_out: str | None = None
    if b64_out:
        try:
            stored_f, _, _ = await bridge_whatsapp_media_to_storage(
                session=session,
                workspace_id=instance.workspace_id,
                instance_id=instance.id,
                media_type=media_kind,
                media_data_b64=b64_out,
                media_filename=fname_hint,
                media_mimetype=mime_out,
                context_group="direct",
                context_id=str(instance.id),
                context_label=instance.name,
                target_route="/crm/wpp/whatsapp",
                sender_name="WhatsApp Hub",
            )
            if stored_f is not None:
                stored_code_out = format_file_code(stored_f)
                await session.flush()
        except Exception as exc:
            logger.warning(f"[WhatsAppHub] Falha não-bloqueante ao arquivar downloadmedia: {exc}")

    return {
        "Data": b64_out,
        "Mimetype": mime_out,
        "data": {
            "Data": b64_out,
            "Mimetype": mime_out,
            "stored_file_code": stored_code_out,
        },
    }


# ---------------------------------------------------------------------------
# Camada B — API REST Rica de Dados e Mídias (`/data/*`)
# ---------------------------------------------------------------------------


@hub_router.get("/data/instances", summary="Lista instâncias acessíveis pela credencial atual")
async def hub_data_instances(
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    if auth.instance is not None and auth.auth_kind == "instance_key":
        instances = [auth.instance]
    else:
        stmt = (
            select(WhatsAppInstance)
            .where(WhatsAppInstance.workspace_id == auth.workspace_id)
            .order_by(WhatsAppInstance.created_at.desc())
        )
        instances = list((await session.execute(stmt)).scalars().all())

    from src.slices.whatsapp.service import reconcile_instances_live_status

    await reconcile_instances_live_status(session, instances)

    wh_counts = await count_webhooks_by_instances(
        session, auth.workspace_id, [i.id for i in instances]
    )
    items = [
        {
            "id": str(i.id),
            "workspace_id": str(i.workspace_id),
            "name": i.name,
            "phone_number": i.phone_number,
            "jid": i.jid,
            "status": i.status,
            "is_active": i.is_active,
            "enable_storage_vault": True,
            "enable_conversa": bool(getattr(i, "enable_conversa", True)),
            "enable_external_api": bool(getattr(i, "enable_external_api", True)),
            "enable_agentic": bool(getattr(i, "enable_agentic", False)),
            "api_key_prefix": i.api_key_prefix,
            "webhooks_count": wh_counts.get(i.id, 0),
            "created_at": i.created_at.isoformat() if i.created_at else None,
            "updated_at": i.updated_at.isoformat() if i.updated_at else None,
        }
        for i in instances
    ]
    return {"items": items, "total": len(items)}


@hub_router.get("/data/chats", summary="Lista conversas paginadas (1:1 e grupos) com última mensagem")
async def hub_data_chats(
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    search: str | None = None,
    is_group: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    stmt = select(WhatsAppConversation).where(
        WhatsAppConversation.workspace_id == auth.workspace_id
    )
    if auth.instance is not None:
        stmt = stmt.where(WhatsAppConversation.instance_id == auth.instance.id)
    if is_group is True:
        stmt = stmt.where(WhatsAppConversation.contact_phone.like("%@g.us"))
    elif is_group is False:
        stmt = stmt.where(~WhatsAppConversation.contact_phone.like("%@g.us"))
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                WhatsAppConversation.contact_phone.ilike(term),
                WhatsAppConversation.contact_name.ilike(term),
                WhatsAppConversation.code.ilike(term),
            )
        )

    total = int(
        (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    )
    rows = list(
        (
            await session.execute(
                stmt.order_by(WhatsAppConversation.updated_at.desc()).offset(offset).limit(limit)
            )
        )
        .scalars()
        .all()
    )

    latest_by_conv = await fetch_latest_messages_by_conversations(
        session, [c.id for c in rows]
    )
    items: list[dict[str, Any]] = []
    for conv in rows:
        last_msg = latest_by_conv.get(conv.id)
        items.append(
            {
                "id": str(conv.id),
                "instance_id": str(conv.instance_id),
                "code": conv.code,
                "contact_phone": conv.contact_phone,
                "contact_name": conv.contact_name,
                "is_group": conv.contact_phone.endswith("@g.us"),
                "status": conv.status,
                "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
                "last_message": (
                    {
                        "id": str(last_msg.id),
                        "external_id": last_msg.external_id,
                        "direction": last_msg.direction,
                        "content": last_msg.content,
                        "media_type": last_msg.media_type,
                        "status": last_msg.status,
                        "created_at": last_msg.created_at.isoformat() if last_msg.created_at else None,
                    }
                    if last_msg
                    else None
                ),
            }
        )

    return {"items": items, "total": total, "limit": limit, "offset": offset}


@hub_router.get("/data/groups", summary="Lista grupos sincronizados do WhatsApp com metadados ricos")
async def hub_data_groups(
    instance: Annotated[WhatsAppInstance, Depends(require_hub_instance)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await hub_group_list(instance=instance, session=session)
    groups = res.get("data") or []
    return {"items": groups, "total": len(groups)}


async def _resolve_pessoas_by_contacts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_ids: list[uuid.UUID],
    phones: list[str],
) -> tuple[dict[uuid.UUID, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_cid: dict[uuid.UUID, dict[str, Any]] = {}
    by_phone: dict[str, dict[str, Any]] = {}
    try:
        from src.slices.pessoas.models import PessoasPerson
    except ImportError:
        return by_cid, by_phone

    p_stmt = select(PessoasPerson).where(
        PessoasPerson.workspace_id == workspace_id,
        PessoasPerson.is_trashed.is_(False),
    )
    clean_phones = {"".join(c for c in p if c.isdigit()) for p in phones if p}
    clean_phones.discard("")
    if not contact_ids and not clean_phones:
        return by_cid, by_phone

    for p in (await session.execute(p_stmt)).scalars().all():
        info = {"person_id": str(p.id), "person_code": p.code, "person_name": p.name}
        if p.whatsapp_contact_id and p.whatsapp_contact_id in contact_ids:
            by_cid[p.whatsapp_contact_id] = info
        for raw_p in (p.ct_whatsapp_phone, p.ct_mobile_phone):
            digits = "".join(c for c in (raw_p or "") if c.isdigit())
            if digits and digits in clean_phones and digits not in by_phone:
                by_phone[digits] = info
    return by_cid, by_phone


@hub_router.get("/data/contacts", summary="Lista contatos conhecidos do WhatsApp no workspace")
async def hub_data_contacts(
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    try:
        from src.slices.conversa.models import ConversaContact

        c_stmt = select(ConversaContact).where(
            ConversaContact.workspace_id == auth.workspace_id,
            ConversaContact.channel == "whatsapp",
        )
        if search and search.strip():
            term = f"%{search.strip()}%"
            c_stmt = c_stmt.where(
                or_(
                    ConversaContact.name.ilike(term),
                    ConversaContact.phone.ilike(term),
                    ConversaContact.wa_identity.ilike(term),
                )
            )
        total = int(
            (await session.execute(select(func.count()).select_from(c_stmt.subquery()))).scalar_one()
        )
        contacts = list(
            (
                await session.execute(
                    c_stmt.order_by(ConversaContact.updated_at.desc()).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        if total > 0:
            by_cid, by_phone = await _resolve_pessoas_by_contacts(
                session,
                auth.workspace_id,
                [c.id for c in contacts],
                [str(c.phone or c.wa_identity or "") for c in contacts],
            )
            out_items: list[dict[str, Any]] = []
            for c in contacts:
                ph = c.phone or c.wa_identity
                digits = "".join(ch for ch in (ph or "") if ch.isdigit())
                p_meta = by_cid.get(c.id) or by_phone.get(digits) or {}
                out_items.append(
                    {
                        "id": str(c.id),
                        "name": c.name,
                        "phone": ph,
                        "wa_identity": c.wa_identity,
                        "name_source": c.name_source,
                        "ficha": c.ficha or {},
                        "person_id": p_meta.get("person_id"),
                        "person_code": p_meta.get("person_code"),
                        "person_name": p_meta.get("person_name"),
                        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
                    }
                )
            return {
                "items": out_items,
                "total": total,
                "limit": limit,
                "offset": offset,
            }
    except ImportError:
        pass

    # Fallback sobre conversas 1:1 de `WhatsAppConversation` (compatível com `--minimal` / sem `conversa`)
    conv_stmt = select(WhatsAppConversation).where(
        WhatsAppConversation.workspace_id == auth.workspace_id,
        ~WhatsAppConversation.contact_phone.like("%@g.us"),
    )
    if auth.instance is not None:
        conv_stmt = conv_stmt.where(WhatsAppConversation.instance_id == auth.instance.id)
    if search and search.strip():
        term = f"%{search.strip()}%"
        conv_stmt = conv_stmt.where(
            or_(
                WhatsAppConversation.contact_name.ilike(term),
                WhatsAppConversation.contact_phone.ilike(term),
            )
        )
    total_c = int(
        (await session.execute(select(func.count()).select_from(conv_stmt.subquery()))).scalar_one()
    )
    convs = list(
        (
            await session.execute(
                conv_stmt.order_by(WhatsAppConversation.updated_at.desc()).offset(offset).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    _, by_phone_fb = await _resolve_pessoas_by_contacts(
        session,
        auth.workspace_id,
        [],
        [cv.contact_phone for cv in convs],
    )
    return {
        "items": [
            {
                "id": str(cv.id),
                "name": cv.contact_name or cv.contact_phone,
                "phone": cv.contact_phone,
                "wa_identity": cv.contact_phone,
                "conversation_code": cv.code,
                "person_id": (by_phone_fb.get("".join(c for c in cv.contact_phone if c.isdigit())) or {}).get("person_id"),
                "person_name": (by_phone_fb.get("".join(c for c in cv.contact_phone if c.isdigit())) or {}).get("person_name"),
                "updated_at": cv.updated_at.isoformat() if cv.updated_at else None,
            }
            for cv in convs
        ],
        "total": total_c,
        "limit": limit,
        "offset": offset,
    }


@hub_router.get("/data/messages", summary="Consulta histórico paginado de mensagens com vínculos ARQ-XXXX")
async def hub_data_messages(
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    phone: str | None = None,
    chat_jid: str | None = None,
    conversation_id: uuid.UUID | None = None,
    conversation_code: str | None = None,
    context_ref: str | None = None,
    media_type: str | None = None,
    direction: str | None = None,
    since: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    stmt = (
        select(WhatsAppMessage)
        .options(selectinload(WhatsAppMessage.conversation))
        .where(WhatsAppMessage.workspace_id == auth.workspace_id)
    )
    if auth.instance is not None:
        stmt = stmt.where(WhatsAppMessage.instance_id == auth.instance.id)

    if conversation_id is not None:
        stmt = stmt.where(WhatsAppMessage.conversation_id == conversation_id)

    if context_ref and context_ref.strip():
        stmt = stmt.where(WhatsAppMessage.context_ref == context_ref.strip())

    target_filter = (chat_jid or phone or "").strip()
    if target_filter:
        _, norm_key, is_group_target = normalize_whatsapp_target(target_filter)
        candidates = {target_filter, norm_key}
        if is_group_target and not target_filter.endswith("@g.us"):
            candidates.add(f"{norm_key}@g.us")
        candidates.discard("")
        stmt = stmt.where(
            or_(
                WhatsAppMessage.to_phone.in_(candidates),
                WhatsAppMessage.from_phone.in_(candidates),
            )
        )
    if conversation_code and conversation_code.strip():
        code_norm = conversation_code.strip().upper()
        if not code_norm.startswith("#"):
            code_norm = f"#{code_norm}"
        conv_subq = select(WhatsAppConversation.id).where(
            WhatsAppConversation.workspace_id == auth.workspace_id,
            WhatsAppConversation.code == code_norm,
        )
        stmt = stmt.where(WhatsAppMessage.conversation_id.in_(conv_subq))
    if media_type:
        stmt = stmt.where(WhatsAppMessage.media_type == media_type.strip().lower())
    if direction:
        stmt = stmt.where(WhatsAppMessage.direction == direction.strip().lower())
    if since is not None:
        stmt = stmt.where(
            or_(
                WhatsAppMessage.created_at >= since,
                WhatsAppMessage.updated_at >= since,
            )
        )

    total = int(
        (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    )
    rows = list(
        (
            await session.execute(
                stmt.order_by(WhatsAppMessage.created_at.desc()).offset(offset).limit(limit)
            )
        )
        .scalars()
        .all()
    )

    storage_map = await enrich_messages_with_storage_state(session, auth.workspace_id, rows)
    origin = _resolve_public_origin(request)
    placeholder_texts = {
        "[image]",
        "[imagem]",
        "[foto]",
        "[video]",
        "[audio]",
        "[document]",
        "[sticker]",
        "[media]",
    }

    items: list[dict[str, Any]] = []
    for m in rows:
        st_fid, st_code, media_deleted = storage_map.get(m.id, (None, None, False))
        signed_url: str | None = None
        if st_fid is not None and not media_deleted:
            tok, _ = create_signed_media_token(auth.workspace_id, st_fid, thumb=False)
            signed_url = f"{origin}/api/wa/media/s/{tok}"

        eff_caption = (m.caption or "").strip()
        if not eff_caption and (m.media_type or "") in (
            "image",
            "video",
            "audio",
            "document",
            "sticker",
        ):
            cand_content = (m.content or "").strip()
            is_doc_filename = (
                (m.media_type or "") == "document"
                and (m.media_filename or "").strip()
                and cand_content == (m.media_filename or "").strip()
            )
            if cand_content and cand_content.lower() not in placeholder_texts and not is_doc_filename:
                eff_caption = cand_content
        if not eff_caption and not media_deleted:
            stored_desc = str(getattr(m, "_stored_description", None) or "").strip()
            is_doc_desc_filename = (
                (m.media_type or "") == "document"
                and (m.media_filename or "").strip()
                and stored_desc == (m.media_filename or "").strip()
            )
            if stored_desc and not is_doc_desc_filename:
                eff_caption = stored_desc

        items.append(
            {
                "id": str(m.id),
                "instance_id": str(m.instance_id),
                "conversation_id": str(m.conversation_id) if m.conversation_id else None,
                "conversation_code": m.conversation_code,
                "external_id": m.external_id,
                "direction": m.direction,
                "from_phone": m.from_phone,
                "to_phone": m.to_phone,
                "sender_jid": m.sender_jid,
                "sender_name": m.sender_name,
                "context_ref": m.context_ref,
                "content": m.content,
                "caption": eff_caption or None,
                "media_type": m.media_type,
                "media_filename": m.media_filename,
                "media_mimetype": m.media_mimetype,
                "media_size_bytes": m.media_size_bytes,
                "stored_file_id": str(st_fid) if st_fid else None,
                "stored_file_code": st_code,
                "hub_media_url": f"/api/wa/data/media/{st_code}" if st_code and not media_deleted else None,
                "signed_url": signed_url,
                "media_pending_rescue": bool(m.raw_media_info) and st_fid is None,
                "media_deleted": media_deleted,
                "quoted_message_id": m.quoted_message_id,
                "quoted_text": m.quoted_text,
                "mentioned_jids": m.mentioned_jids or [],
                "reactions": m.reactions_json or {},
                "is_edited": m.is_edited,
                "is_revoked": m.is_revoked,
                "status": m.status,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "updated_at": m.updated_at.isoformat() if m.updated_at else None,
            }
        )

    return {"items": items, "total": total, "limit": limit, "offset": offset}


@hub_router.post(
    "/data/messages/link-context",
    summary="Vincula ou desvincula mensagens do WhatsApp a um contexto externo (ex.: protocolo CH...)",
)
async def hub_data_messages_link_context(
    req: HubLinkContextRequest,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    if auth.auth_kind == "workspace_key":
        _check_workspace_key_scope(auth.scopes, write=True)

    stmt = select(WhatsAppMessage).where(WhatsAppMessage.workspace_id == auth.workspace_id)
    if auth.instance is not None:
        stmt = stmt.where(WhatsAppMessage.instance_id == auth.instance.id)

    has_selector = False
    if req.message_ids:
        stmt = stmt.where(WhatsAppMessage.id.in_(req.message_ids))
        has_selector = True
    if req.external_ids:
        stmt = stmt.where(WhatsAppMessage.external_id.in_(req.external_ids))
        has_selector = True
    if req.chat_jid and req.chat_jid.strip():
        raw_t = req.chat_jid.strip()
        _, norm_t, is_grp = normalize_whatsapp_target(raw_t)
        cands = {raw_t, norm_t}
        if is_grp and not raw_t.endswith("@g.us"):
            cands.add(f"{norm_t}@g.us")
        cands.discard("")
        stmt = stmt.where(
            or_(
                WhatsAppMessage.to_phone.in_(cands),
                WhatsAppMessage.from_phone.in_(cands),
            )
        )
        has_selector = True

    if not has_selector:
        raise AppException(
            message="Informe 'message_ids', 'external_ids' ou 'chat_jid' para vincular ao contexto.",
            status_code=400,
        )

    rows = list((await session.execute(stmt)).scalars().all())
    new_ctx = req.context_ref.strip() if req.context_ref and req.context_ref.strip() else None
    for row in rows:
        row.context_ref = new_ctx
        session.add(row)
    await session.flush()

    return {
        "updated": len(rows),
        "context_ref": new_ctx,
    }


class HubRescueMediaRequest(BaseModel):
    chat_jid: str = Field(..., min_length=3, max_length=160)
    limit: int = Field(default=25, ge=0, le=30)
    enqueue_remaining: bool = Field(default=True)


@hub_router.post(
    "/data/rescue-media",
    summary="Dispara resgate sob demanda (MediaRetry + fallback) de mídias pendentes de um chat/grupo",
)
async def hub_data_rescue_media(
    req: HubRescueMediaRequest,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    if auth.auth_kind == "workspace_key":
        _check_workspace_key_scope(auth.scopes, write=True)

    return await rescue_whatsapp_media_for_chat(
        session=session,
        workspace_id=auth.workspace_id,
        instance_id=auth.instance.id if auth.instance is not None else None,
        chat_jid=req.chat_jid,
        limit=req.limit,
        enqueue_remaining=req.enqueue_remaining,
    )


@hub_router.get(
    "/data/media",
    summary="Catálogo paginado do Repositório Único de Mídias (ARQ-XXXX, SHA-256 e URLs assinadas)",
)
async def hub_data_media_catalog(
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    search: str | None = None,
    media_type: str | None = None,
    sha256: str | None = None,
    module: str | None = None,
    context_group: str | None = None,
    context_id: str | None = None,
    phone: str | None = None,
    group_jid: str | None = None,
    person_id: uuid.UUID | None = None,
    since: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    origin = _resolve_public_origin(request)
    return await query_hub_media_catalog(
        session=session,
        workspace_id=auth.workspace_id,
        search=search,
        media_type=media_type,
        sha256=sha256,
        module_key=module,
        context_group=context_group,
        context_id=context_id,
        phone=phone,
        group_jid=group_jid,
        person_id=person_id,
        since=since,
        limit=limit,
        offset=offset,
        origin=origin,
    )


@hub_router.get(
    "/data/media/by-sha256/{sha256}",
    summary="Pre-flight de deduplicação por SHA-256 (evita reupload de binário já existente)",
)
async def hub_data_media_lookup_sha256(
    sha256: str,
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    origin = _resolve_public_origin(request)
    item = await lookup_hub_media_by_sha256(
        session=session,
        workspace_id=auth.workspace_id,
        sha256_hex=sha256,
        origin=origin,
    )
    return {
        "exists": item is not None,
        "deduplicated": item is not None,
        "item": item,
    }


@hub_router.post(
    "/data/media",
    summary="Ingere ou reutiliza mídia por SHA-256 no Repositório Único (multipart ou JSON)",
)
async def hub_data_media_ingest(
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    if auth.auth_kind == "workspace_key":
        _check_workspace_key_scope(auth.scopes, write=True)

    origin = _resolve_public_origin(request)
    ct_header = (request.headers.get("content-type") or "").lower()

    raw_bytes: bytes | None = None
    media_data_str: str | None = None
    filename: str | None = None
    mimetype: str | None = None
    media_type: str | None = None
    module_key = "whatsapp"
    context_group = "instances"
    context_id = str(auth.instance.id) if auth.instance else ""
    context_label = auth.instance.name if auth.instance else "Repositório API"
    target_route = "/crm/wpp/whatsapp"
    external_ref: str | None = None
    caption: str | None = None
    contact_phone: str | None = None
    person_id: uuid.UUID | None = None

    if "multipart/form-data" in ct_header:
        form = await request.form()
        upload = form.get("file")
        if upload is not None and not isinstance(upload, str):
            raw_bytes = await upload.read()
            filename = upload.filename or None
            mimetype = upload.content_type or None
        media_data_str = str(form.get("media_data") or form.get("url") or "").strip() or None
        if form.get("filename"):
            filename = str(form.get("filename")).strip() or filename
        if form.get("mimetype"):
            mimetype = str(form.get("mimetype")).strip() or mimetype
        if form.get("media_type"):
            media_type = str(form.get("media_type")).strip() or None
        if form.get("module_key"):
            module_key = str(form.get("module_key")).strip()
        if form.get("context_group"):
            context_group = str(form.get("context_group")).strip()
        if form.get("context_id"):
            context_id = str(form.get("context_id")).strip()
        if form.get("context_label"):
            context_label = str(form.get("context_label")).strip()
        if form.get("target_route"):
            target_route = str(form.get("target_route")).strip()
        if form.get("external_ref"):
            external_ref = str(form.get("external_ref")).strip()
        if form.get("caption"):
            caption = str(form.get("caption")).strip()
        if form.get("contact_phone"):
            contact_phone = str(form.get("contact_phone")).strip()
        if form.get("person_id"):
            try:
                person_id = uuid.UUID(str(form.get("person_id")).strip())
            except ValueError as exc:
                raise AppException(
                    message="Campo 'person_id' inválido (informe um UUID válido).",
                    status_code=400,
                ) from exc
    else:
        body_json = await request.json()
        req = HubMediaIngestRequest.model_validate(body_json)
        media_data_str = req.media_data or req.url
        filename = req.filename
        mimetype = req.mimetype
        media_type = req.media_type
        module_key = req.module_key or module_key
        context_group = req.context_group or context_group
        context_id = req.context_id or context_id
        context_label = req.context_label or context_label
        target_route = req.target_route or target_route
        external_ref = req.external_ref
        caption = req.caption
        contact_phone = req.contact_phone
        person_id = req.person_id

    resolved_bytes, detected_mime = await resolve_raw_media_bytes_from_input(
        raw_bytes=raw_bytes,
        media_data=media_data_str,
    )
    res = await ingest_hub_media_item(
        session=session,
        workspace_id=auth.workspace_id,
        data=resolved_bytes,
        filename=filename,
        mimetype=mimetype or detected_mime,
        media_type=media_type,
        module_key=module_key,
        context_group=context_group,
        context_id=context_id,
        context_label=context_label,
        target_route=target_route,
        external_ref=external_ref,
        sender_name=auth.instance.name if auth.instance else "SoftForge WhatsApp API",
        caption=caption,
        contact_phone=contact_phone,
        person_id=person_id,
        origin=origin,
    )
    await session.commit()
    return {"ok": True, **res}


@hub_router.post(
    "/data/media/{code_or_id}/sign",
    summary="Emite URL temporária assinada (HMAC) para streaming direto sem expor apikey",
)
async def hub_data_media_sign(
    code_or_id: str,
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: HubMediaSignRequest | None = None,
) -> dict[str, Any]:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    await assert_hub_media_readable(session, stored)
    ttl = req.ttl_seconds if req is not None else DEFAULT_SIGNED_MEDIA_TTL_SECONDS
    origin = _resolve_public_origin(request)
    desc = build_hub_media_descriptor(stored, origin=origin, ttl_seconds=ttl)
    return {
        "ok": True,
        "signed_url": desc["signed_url"],
        "signed_thumb_url": desc["signed_thumb_url"],
        "signed_expires_at": desc["signed_expires_at"],
        "item": desc,
    }


@hub_router.post(
    "/data/media/{code_or_id}/links",
    summary="Vincula mídia (ARQ-XXXX) de forma Zero-Cópia a Negócio, Ticket, Agendamento ou entidade externa",
)
async def hub_data_media_add_link(
    code_or_id: str,
    req: HubMediaLinkRequest,
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    if auth.auth_kind == "workspace_key":
        _check_workspace_key_scope(auth.scopes, write=True)

    origin = _resolve_public_origin(request)
    item = await link_hub_media_to_entity(
        session=session,
        workspace_id=auth.workspace_id,
        code_or_id=code_or_id,
        module_key=req.module_key,
        context_group=req.context_group,
        context_id=req.context_id,
        context_label=req.context_label,
        target_route=req.target_route,
        external_ref=req.external_ref,
        sender_name=auth.instance.name if auth.instance else "SoftForge WhatsApp API",
        caption=req.caption,
        person_id=req.person_id,
        contact_phone=req.contact_phone,
        origin=origin,
    )
    await session.commit()
    return {"ok": True, "item": item}


@hub_router.get(
    "/data/media/{code_or_id}",
    summary="Streaming de alta performance (HTTP Range 206, ETag SHA-256 e ?thumb=1 WebP) via apikey",
)
async def hub_data_media_download(
    code_or_id: str,
    request: Request,
    auth: Annotated[HubAuthContext, Depends(get_hub_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool = Query(default=False, description="Se True (ou 1), serve a miniatura WebP quando disponível"),
) -> Response:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    await assert_hub_media_readable(session, stored)
    if not thumb:
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
    return build_efficient_file_response(request, stored, thumb=thumb)


@hub_router.get(
    "/media/s/{signed_token}",
    summary="Streaming direto autenticado por token temporário HMAC (HTTP Range 206, ETag e miniatura)",
)
async def hub_signed_media_stream(
    signed_token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool | None = Query(default=None, description="Permite solicitar miniatura WebP (?thumb=1)"),
) -> Response:
    ws_id, file_id, token_is_thumb = verify_signed_media_token(signed_token)
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != ws_id:
        raise ForbiddenException(message="Token de mídia não pertence a este workspace.")
    await assert_hub_media_readable(session, stored)
    want_thumb = True if token_is_thumb else bool(thumb)
    if not want_thumb:
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
    return build_efficient_file_response(
        request,
        stored,
        thumb=want_thumb,
        cache_control="private, max-age=86400",
    )
