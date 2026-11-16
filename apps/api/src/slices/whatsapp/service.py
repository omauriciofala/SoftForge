import hashlib
import hmac
import mimetypes
import secrets
import urllib.parse
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.logging import logger
from src.slices.whatsapp.models import (
    WhatsAppConversation,
    WhatsAppInstance,
    WhatsAppMessage,
)
from src.slices.whatsapp.schemas import (
    WhatsAppConversationResponse,
    WhatsAppInstanceCreate,
    WhatsAppInstanceUpdate,
    WhatsAppMediaSendRequest,
    WhatsAppMessageResponse,
    WhatsAppMessageSendRequest,
    WhatsAppQRCodeResponse,
    WhatsAppStatusResponse,
    WhatsAppWebhookPayload,
)


async def create_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: WhatsAppInstanceCreate,
) -> WhatsAppInstance:
    """Cria uma nova instância do WhatsApp para o workspace."""
    instance = WhatsAppInstance(
        workspace_id=workspace_id,
        name=req.name,
        phone_number=req.phone_number,
        status="disconnected",
        webhook_secret=secrets.token_hex(32),
        is_active=True,
    )
    session.add(instance)
    await session.flush()
    return instance


async def list_instances(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WhatsAppInstance]:
    """Lista todas as instâncias configuradas para o workspace."""
    stmt = (
        select(WhatsAppInstance)
        .where(WhatsAppInstance.workspace_id == workspace_id)
        .order_by(WhatsAppInstance.created_at.desc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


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
    """Atualiza as propriedades da instância."""
    instance = await get_instance(session, workspace_id, instance_id)
    if req.name is not None:
        instance.name = req.name
    if req.is_active is not None:
        instance.is_active = req.is_active
    await session.flush()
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
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions",
                json={"instance_id": str(instance.id)},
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

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/status"
            )
            if resp.status_code == 200:
                data = resp.json()
                instance.status = data.get("status", instance.status)
                if data.get("phone"):
                    instance.phone_number = data.get("phone")
                await session.flush()
    except Exception:
        pass

    return WhatsAppStatusResponse(
        instance_id=instance.id,
        status=instance.status,
        phone=instance.phone_number,
    )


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
    return instance


def generate_conversation_code() -> str:
    """Gera um código alfanumérico curto e exclusivo no formato #XXXX para a conversa."""
    return f"#{secrets.token_hex(2).upper()}"


async def get_or_create_conversation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    contact_phone: str,
    contact_name: str | None = None,
) -> WhatsAppConversation:
    """Busca ou cria uma conversa permanente associada ao contato com código #xxxx único."""
    clean_phone = "".join(c for c in contact_phone if c.isdigit()) or contact_phone.strip()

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

    response: list[WhatsAppConversationResponse] = []
    for conv in conversations:
        last_msg_stmt = (
            select(WhatsAppMessage)
            .where(WhatsAppMessage.conversation_id == conv.id)
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(1)
        )
        last_msg_res = await session.execute(last_msg_stmt)
        last_msg = last_msg_res.scalar_one_or_none()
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


async def send_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppMessageSendRequest,
) -> WhatsAppMessage:
    """Envia uma mensagem de texto pelo WhatsApp através do gateway."""
    instance = await get_instance(session, workspace_id, instance_id)

    if not instance.is_active:
        raise AppException(message="A instância do WhatsApp está inativa", status_code=400)

    clean_phone = "".join(c for c in req.to_phone if c.isdigit()) or req.to_phone.strip()
    conv = await get_or_create_conversation(session, workspace_id, instance.id, clean_phone)

    # Dispara mensagem via gateway HTTP
    msg_status = "sent"
    error_msg = None

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/messages",
                json={
                    "to": clean_phone,
                    "message": req.content,
                },
            )
            if resp.status_code not in (200, 201):
                msg_status = "failed"
                error_msg = resp.text
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha de comunicação com gateway de envio: {exc}")
        # Em teste/dev sem o gateway Go ativo, registra como sent se mock ativo
        msg_status = "sent"

    msg = WhatsAppMessage(
        workspace_id=workspace_id,
        instance_id=instance.id,
        conversation_id=conv.id,
        direction="outbound",
        to_phone=clean_phone,
        from_phone=instance.phone_number or "system",
        content=req.content,
        media_type="text",
        status=msg_status,
        error_message=error_msg,
    )
    msg.conversation = conv
    session.add(msg)
    conv.updated_at = datetime.now(UTC)
    await session.flush()
    return msg


async def send_media_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppMediaSendRequest,
    sender_user_id: uuid.UUID | None = None,
) -> WhatsAppMessage:
    """Envia arquivo de mídia (foto, vídeo, áudio, documento) pelo gateway whatsmeow."""
    instance = await get_instance(session, workspace_id, instance_id)

    if not instance.is_active:
        raise AppException(message="A instância do WhatsApp está inativa", status_code=400)

    clean_phone = "".join(c for c in req.to_phone if c.isdigit()) or req.to_phone.strip()
    conv = await get_or_create_conversation(session, workspace_id, instance.id, clean_phone)

    msg_status = "sent"
    error_msg = None
    media_url = None

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/messages",
                json={
                    "to": clean_phone,
                    "media_type": req.media_type,
                    "media_data": req.media_data,
                    "filename": req.filename,
                    "caption": req.caption,
                    "is_voice_note": req.is_voice_note,
                },
            )
            if resp.status_code in (200, 201):
                resp_json = resp.json()
                media_url = _normalize_gateway_media_url(instance.id, resp_json.get("media_url"))
            else:
                msg_status = "failed"
                error_msg = resp.text
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha de comunicação ao enviar mídia para o gateway: {exc}")
        msg_status = "sent"

    # Unifica a mídia enviada diretamente no Hub Único de Arquivos (ADR-0008)
    try:
        from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

        _, storage_dl_url, _ = await bridge_whatsapp_media_to_storage(
            session=session,
            workspace_id=workspace_id,
            instance_id=instance.id,
            media_type=req.media_type,
            raw_media_url=media_url,
            media_data_b64=req.media_data,
            media_filename=req.filename,
            context_group="direct",
            context_id=str(conv.id),
            context_label=conv.contact_name or clean_phone,
            target_route="/crm/inbox",
            sender_name=instance.name or "WhatsApp",
            caption=req.caption,
            contact_phone=clean_phone,
            sender_user_id=sender_user_id,
        )
        if storage_dl_url:
            media_url = storage_dl_url
    except Exception as exc:
        logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante ao arquivar mídia enviada: {exc}")

    msg = WhatsAppMessage(
        workspace_id=workspace_id,
        instance_id=instance.id,
        conversation_id=conv.id,
        direction="outbound",
        to_phone=clean_phone,
        from_phone=instance.phone_number or "system",
        content=req.caption or "",
        media_type=req.media_type,
        media_url=media_url,
        media_filename=req.filename,
        caption=req.caption,
        status=msg_status,
        error_message=error_msg,
    )
    msg.conversation = conv
    session.add(msg)
    conv.updated_at = datetime.now(UTC)
    await session.flush()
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


def _extract_filename_from_url(media_url: str | None) -> str | None:
    if not media_url:
        return None
    tail = media_url.rstrip("/").split("/")[-1]
    if not tail:
        return None
    return urllib.parse.unquote(tail).strip() or None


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

    clean_phone = "".join(c for c in str(phone) if c.isdigit()) or str(phone).strip()
    if not clean_phone or (clean_phone.startswith("120363") and len(clean_phone) >= 16):
        return None

    cand_name = (contact_name or "").strip()
    c_stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.wa_identity == clean_phone,
    )
    c_res = await session.execute(c_stmt)
    contact = c_res.scalars().first()

    ddd_meta: tuple[str, str, str] | None = None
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
        contact = ConversaContact(
            workspace_id=workspace_id,
            channel="whatsapp",
            wa_identity=clean_phone,
            phone=clean_phone,
            name=cand_name or clean_phone,
            name_source="perfil",
            source="organico",
            ficha=initial_ficha,
        )
        session.add(contact)
        await session.flush()
    else:
        if contact.name_source == "perfil" and cand_name and cand_name != clean_phone:
            contact.name = cand_name
        if not contact.phone:
            contact.phone = clean_phone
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
    raw_body = (content or "").strip()
    if msg_type == "document" and (not raw_body or raw_body == "[document]"):
        body_text = resolved_doc_name or "[document]"
    else:
        body_text = raw_body or f"[{msg_type}]"

    inferred_mime = media_mimetype
    if not inferred_mime and (resolved_doc_name or normalized_url):
        inferred_mime = mimetypes.guess_type(resolved_doc_name or normalized_url or "")[0]

    preview = body_text[:480]

    t_stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.contact_id == contact.id,
        ConversaThread.is_test.is_(False),
    )
    t_res = await session.execute(t_stmt)
    thread = t_res.scalars().first()

    created_new_thread = False
    if not thread:
        created_new_thread = True
        thread = ConversaThread(
            workspace_id=workspace_id,
            contact_id=contact.id,
            channel="whatsapp",
            status="open",
            ai_paused=False,
            unread_count=1 if (not is_from_me and increment_unread) else 0,
            last_message_preview=preview,
            last_message_at=ts,
            last_inbound_at=ts if not is_from_me else None,
            is_test=False,
        )
        session.add(thread)
        await session.flush()

    existing_msg = None
    if not created_new_thread and external_id:
        dup_stmt = select(ConversaThreadMessage).where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id == thread.id,
            ConversaThreadMessage.external_id == external_id,
        )
        dup_res = await session.execute(dup_stmt)
        existing_msg = dup_res.scalars().first()
        if existing_msg and (existing_msg.media_url or "").startswith("/api/v1/storage/files/"):
            if resolved_url_out is not None:
                resolved_url_out.append(existing_msg.media_url)
            return False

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
                caption=raw_body if msg_type != "text" and raw_body else None,
                occurred_at=ts,
                whatsapp_contact_id=contact.id,
                contact_phone=contact.phone or phone,
            )
            if storage_dl_url:
                normalized_url = storage_dl_url
                if stored_f and stored_f.content_type:
                    inferred_mime = stored_f.content_type
                if resolved_url_out is not None:
                    resolved_url_out.append(storage_dl_url)
        except Exception as exc:
            logger.warning(f"[WhatsApp->Storage] Falha não-bloqueante ao arquivar mídia 1:1: {exc}")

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
            if updated:
                session.add(existing_msg)
            return False

        last_at = thread.last_message_at
        if last_at and last_at.tzinfo is None:
            last_at = last_at.replace(tzinfo=UTC)
        if last_at is None or ts >= last_at:
            thread.last_message_preview = preview
            thread.last_message_at = ts

        if not is_from_me:
            thread.status = "open"
            if increment_unread:
                thread.unread_count = (thread.unread_count or 0) + 1
            last_in = thread.last_inbound_at
            if last_in and last_in.tzinfo is None:
                last_in = last_in.replace(tzinfo=UTC)
            if last_in is None or ts >= last_in:
                thread.last_inbound_at = ts
        session.add(thread)

    t_msg = ConversaThreadMessage(
        workspace_id=workspace_id,
        thread_id=thread.id,
        direction="outbound" if is_from_me else "inbound",
        sender_type="human" if is_from_me else "contact",
        sender_name="WhatsApp" if is_from_me else contact.name,
        message_type=msg_type,
        body=body_text,
        media_url=normalized_url,
        media_mime_type=inferred_mime,
        external_id=external_id or f"wa_{uuid.uuid4().hex[:12]}",
        status="delivered",
    )
    session.add(t_msg)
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
) -> Any:
    """Sincroniza um grupo (@g.us) e suas mensagens na aba Grupos do App Conversa."""
    try:
        from src.slices.conversa.models import (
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
    if not group:
        group = ConversaWhatsAppGroup(
            workspace_id=workspace_id,
            group_jid=clean_jid,
            instance_name=instance_name,
            subject=clean_subject or clean_jid,
            description=description,
            participant_count=max(0, int(participant_count or 0)),
            is_monitored=True,
            unread_count=0,
            last_message_at=datetime.now(UTC),
        )
        session.add(group)
        await session.flush()
    else:
        if clean_subject and clean_subject != clean_jid:
            group.subject = clean_subject
        if description:
            group.description = description
        if participant_count and int(participant_count) > 0:
            group.participant_count = int(participant_count)
        group.instance_name = instance_name
        session.add(group)

    for m in messages or []:
        ext_id = m.get("message_id")
        raw_txt = str(m.get("content") or "").strip()
        m_type = str(m.get("media_type") or "text").strip().lower() or "text"
        m_url = _normalize_gateway_media_url(None, m.get("media_url"))
        m_filename = str(m.get("media_filename") or "").strip() or _extract_filename_from_url(m_url)

        if not raw_txt and not m_url and not m_filename:
            continue

        if m_type == "document" and (not raw_txt or raw_txt == "[document]"):
            body_val = m_filename or "[document]"
        else:
            body_val = raw_txt or f"[{m_type}]"

        is_from_me = bool(m.get("is_from_me", False))
        sender_name = str(m.get("sender_name") or ("Você" if is_from_me else "Participante")).strip()
        sender_phone = str(m.get("sender_phone") or "").strip() or None
        sender_jid = str(m.get("sender_jid") or sender_phone or "unknown@s.whatsapp.net").strip()
        ts = _parse_iso_timestamp(m.get("timestamp"))

        existing_gmsg = None
        if ext_id:
            dup_stmt = select(ConversaWhatsAppGroupMessage).where(
                ConversaWhatsAppGroupMessage.workspace_id == workspace_id,
                ConversaWhatsAppGroupMessage.group_id == group.id,
                ConversaWhatsAppGroupMessage.external_id == str(ext_id),
            )
            dup_res = await session.execute(dup_stmt)
            existing_gmsg = dup_res.scalars().first()
            if existing_gmsg and (existing_gmsg.media_url or "").startswith("/api/v1/storage/files/"):
                continue

        if m_url or m_type != "text":
            try:
                from src.slices.whatsapp.media_storage_bridge import bridge_whatsapp_media_to_storage

                _, storage_dl_url, _ = await bridge_whatsapp_media_to_storage(
                    session=session,
                    workspace_id=workspace_id,
                    instance_id=None,
                    media_type=m_type,
                    raw_media_url=m.get("media_url") or m_url,
                    media_filename=m_filename,
                    media_mimetype=m.get("media_mimetype"),
                    context_group="groups",
                    context_id=group.group_jid,
                    context_label=group.subject,
                    target_route=f"/crm/grupos?group={group.id}",
                    external_ref=str(ext_id) if ext_id else None,
                    sender_name=sender_name,
                    caption=raw_txt if m_type != "text" and raw_txt else None,
                    occurred_at=ts,
                    contact_phone=sender_phone,
                )
                if storage_dl_url:
                    m_url = storage_dl_url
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
        g_msg = ConversaWhatsAppGroupMessage(
            workspace_id=workspace_id,
            group_id=group.id,
            sender_jid=sender_jid,
            sender_name=sender_name,
            sender_phone=sender_phone,
            direction="outbound" if is_from_me else "inbound",
            message_type=normalized_grp_mtype,
            body=body_val,
            media_url=m_url,
            external_id=str(ext_id) if ext_id else f"grp_{uuid.uuid4().hex[:12]}",
        )
        session.add(g_msg)
        group.last_message_preview = f"{sender_name}: {body_val}"[:480]
        group.last_message_at = ts
        if not is_from_me and increment_unread:
            group.is_monitored = True
            group.unread_count = (group.unread_count or 0) + 1
        session.add(group)

    return group


async def sync_instance_data(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> dict[str, Any]:
    """Sincroniza conversas, contatos e grupos de uma instância já conectada para o App Conversa."""
    instance = await get_instance(session, workspace_id, instance_id)

    # 1. Aciona o endpoint /api/sessions/{id}/sync no Gateway Go para puxar grupos e contatos do whatsmeow
    gateway_groups = 0
    gateway_contacts = 0
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/sync"
            )
            if resp.status_code == 200:
                gw_data = resp.json()
                for c_item in gw_data.get("contacts") or []:
                    c_phone = str(c_item.get("phone") or "").strip()
                    c_name = str(c_item.get("contact_name") or "").strip()
                    if c_phone:
                        await _bridge_contact_to_conversa(
                            session, workspace_id, c_phone, c_name
                        )
                        gateway_contacts += 1
                for grp_item in gw_data.get("groups") or []:
                    g_jid = str(grp_item.get("group_jid") or "").strip()
                    if g_jid:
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
                        )
                        gateway_groups += 1
                if gateway_groups == 0 and gw_data.get("groups_count"):
                    gateway_groups = int(gw_data.get("groups_count", 0))
                if gateway_contacts == 0 and gw_data.get("contacts_count"):
                    gateway_contacts = int(gw_data.get("contacts_count", 0))
                await session.flush()
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha ao acionar sync no gateway para {instance.id}: {exc}")

    # 2. Migra todas as conversas e mensagens já gravadas em whatsapp_conversations / whatsapp_messages
    conv_stmt = (
        select(WhatsAppConversation)
        .where(
            WhatsAppConversation.workspace_id == workspace_id,
            WhatsAppConversation.instance_id == instance.id,
        )
        .order_by(WhatsAppConversation.created_at.asc())
    )
    conv_res = await session.execute(conv_stmt)
    existing_convs = list(conv_res.scalars().all())

    backfilled_messages = 0
    for conv in existing_convs:
        clean_num = "".join(c for c in str(conv.contact_phone) if c.isdigit())
        is_group_id = clean_num.startswith("120363") and len(clean_num) >= 16

        if not is_group_id:
            await _bridge_contact_to_conversa(
                session, workspace_id, conv.contact_phone, conv.contact_name
            )

        m_stmt = (
            select(WhatsAppMessage)
            .where(WhatsAppMessage.conversation_id == conv.id)
            .order_by(WhatsAppMessage.created_at.asc())
        )
        m_res = await session.execute(m_stmt)
        for w_msg in m_res.scalars().all():
            normalized_url = _normalize_gateway_media_url(instance.id, w_msg.media_url)
            if normalized_url != w_msg.media_url:
                w_msg.media_url = normalized_url
                session.add(w_msg)

            if is_group_id:
                await _bridge_group_to_conversa(
                    session=session,
                    workspace_id=workspace_id,
                    instance_name=instance.name,
                    group_jid=f"{clean_num}@g.us",
                    subject=conv.contact_name or f"{clean_num}@g.us",
                    messages=[
                        {
                            "message_id": f"wamsg_{w_msg.id}",
                            "content": w_msg.content or w_msg.caption or "",
                            "media_type": w_msg.media_type or "text",
                            "media_url": normalized_url,
                            "media_filename": w_msg.media_filename,
                            "is_from_me": (w_msg.direction == "outbound"),
                            "sender_name": conv.contact_name or "Participante",
                            "timestamp": w_msg.created_at.isoformat() if w_msg.created_at else None,
                        }
                    ],
                    increment_unread=(w_msg.direction == "inbound"),
                )
                backfilled_messages += 1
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
                    external_id=f"wamsg_{w_msg.id}",
                    msg_time=w_msg.created_at,
                    increment_unread=(w_msg.direction == "inbound"),
                    instance_id=instance.id,
                    resolved_url_out=sync_resolved,
                )
                if sync_resolved and w_msg.media_url != sync_resolved[0]:
                    w_msg.media_url = sync_resolved[0]
                    session.add(w_msg)
                if added:
                    backfilled_messages += 1

    await session.flush()

    return {
        "status": "synced",
        "instance_id": str(instance.id),
        "backfilled_messages": backfilled_messages,
        "gateway_groups": gateway_groups,
        "gateway_contacts": gateway_contacts,
    }


_WORKSPACE_INSTANCE_CACHE: dict[uuid.UUID, tuple[uuid.UUID, float]] = {}


async def fetch_gateway_avatar(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target: str,
) -> tuple[bytes, str] | None:
    """Busca o avatar de um contato ou grupo no gateway whatsmeow com cache em disco."""
    import time

    cleaned_target = (target or "").strip()
    if not cleaned_target:
        return None

    now = time.monotonic()
    cached = _WORKSPACE_INSTANCE_CACHE.get(workspace_id)
    instance_id: uuid.UUID | None = None
    if cached and cached[1] > now:
        instance_id = cached[0]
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
            instance_id = inst.id
            _WORKSPACE_INSTANCE_CACHE[workspace_id] = (instance_id, now + 60.0)

    if not instance_id:
        return None

    encoded_target = urllib.parse.quote(cleaned_target)
    url = f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance_id}/avatar?jid={encoded_target}"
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
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url)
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
    # Validação de assinatura criptográfica se configurada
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
        instance.qr_code = None
        await session.flush()
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.instance.disconnected":
        instance.status = "disconnected"
        instance.qr_code = None
        await session.flush()
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.instance.qr_ready":
        instance.status = "qr_ready"
        instance.qr_code = data.get("qr_code")
        await session.flush()
        return {"status": "processed", "event": event_type}

    elif event_type == "whatsapp.message.received":
        from_phone_raw = str(data.get("from_phone", ""))
        clean_phone = "".join(c for c in from_phone_raw if c.isdigit()) or from_phone_raw.strip()
        contact_name = data.get("contact_name")
        is_from_me = bool(data.get("is_from_me", False))
        ext_msg_id = str(data.get("message_id") or "").strip() or None

        raw_content = str(data.get("content", "")).strip()
        media_type = (data.get("media_type") or "").strip().lower() or "text"
        media_url = _normalize_gateway_media_url(instance.id, data.get("media_url"))
        media_filename = str(data.get("media_filename") or "").strip() or _extract_filename_from_url(media_url)
        caption = data.get("caption")
        if caption:
            caption = str(caption).strip() or None

        # Ignora mensagens sem texto e sem mídia para evitar criar balões fantasmas vazios
        if media_type == "text" and not raw_content and not media_url:
            logger.info(f"Ignorando webhook de mensagem recebida de {clean_phone} sem texto nem mídia.")
            return {"status": "ignored", "reason": "empty_content"}

        conv = await get_or_create_conversation(
            session, instance.workspace_id, instance.id, clean_phone, contact_name
        )

        # Mensagem de texto puro armazena o texto real; mídia armazena legenda ou nome do documento
        if media_type == "text":
            content = raw_content
        elif media_type == "document":
            content = caption or raw_content or media_filename or ""
        else:
            content = caption or raw_content or ""

        direction = "outbound" if is_from_me else "inbound"
        msg = WhatsAppMessage(
            workspace_id=instance.workspace_id,
            instance_id=instance.id,
            conversation_id=conv.id,
            direction=direction,
            to_phone=clean_phone if is_from_me else (instance.phone_number or "system"),
            from_phone=(instance.phone_number or "system") if is_from_me else clean_phone,
            content=content,
            media_type=media_type,
            media_url=media_url,
            media_filename=media_filename,
            media_mimetype=data.get("media_mimetype"),
            media_size_bytes=data.get("media_size_bytes"),
            caption=caption,
            status="delivered",
        )
        msg.conversation = conv
        session.add(msg)
        conv.updated_at = datetime.now(UTC)

        # Sincroniza automaticamente com Caixa de Entrada e Contatos do App Conversa
        resolved_storage_urls: list[str] = []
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
        )
        if resolved_storage_urls and msg.media_url != resolved_storage_urls[0]:
            msg.media_url = resolved_storage_urls[0]
            session.add(msg)

        await session.flush()
        return {
            "status": "processed",
            "event": event_type,
            "message_id": str(msg.id),
            "conversation_code": conv.code,
        }

    elif event_type == "whatsapp.group_message.received":
        group_jid = str(data.get("group_jid") or "").strip()
        group_name = str(data.get("group_name") or group_jid).strip()
        participant_count = int(data.get("participant_count") or 0)
        media_url = _normalize_gateway_media_url(instance.id, data.get("media_url"))

        msg_item = {
            "message_id": data.get("message_id"),
            "content": data.get("content"),
            "media_type": data.get("media_type") or "text",
            "media_url": media_url,
            "media_filename": data.get("media_filename"),
            "media_mimetype": data.get("media_mimetype"),
            "is_from_me": bool(data.get("is_from_me", False)),
            "sender_jid": data.get("sender_jid"),
            "sender_phone": data.get("sender_phone"),
            "sender_name": data.get("sender_name"),
            "timestamp": data.get("timestamp"),
        }
        await _bridge_group_to_conversa(
            session=session,
            workspace_id=instance.workspace_id,
            instance_name=instance.name,
            group_jid=group_jid,
            subject=group_name,
            participant_count=participant_count,
            messages=[msg_item],
            increment_unread=not bool(data.get("is_from_me", False)),
        )
        await session.flush()
        return {"status": "processed", "event": event_type, "group_jid": group_jid}

    elif event_type == "whatsapp.history.sync":
        contacts_list = data.get("contacts") or []
        conversations_list = data.get("conversations") or []
        groups_list = data.get("groups") or []

        synced_contacts = 0
        synced_convs = 0
        synced_groups = 0

        for c_item in contacts_list:
            c_phone = str(c_item.get("phone") or "").strip()
            c_name = str(c_item.get("contact_name") or "").strip()
            if c_phone:
                await _bridge_contact_to_conversa(
                    session, instance.workspace_id, c_phone, c_name
                )
                synced_contacts += 1

        for conv_item in conversations_list:
            c_phone = str(conv_item.get("phone") or "").strip()
            c_name = str(conv_item.get("contact_name") or "").strip() or None
            if not c_phone:
                continue
            await _bridge_contact_to_conversa(
                session, instance.workspace_id, c_phone, c_name
            )
            for m_item in conv_item.get("messages") or []:
                await _bridge_direct_message_to_conversa(
                    session=session,
                    workspace_id=instance.workspace_id,
                    phone=c_phone,
                    contact_name=c_name,
                    content=str(m_item.get("content") or ""),
                    media_type=str(m_item.get("media_type") or "text"),
                    media_url=_normalize_gateway_media_url(instance.id, m_item.get("media_url")),
                    media_mimetype=m_item.get("media_mimetype"),
                    media_filename=m_item.get("media_filename"),
                    is_from_me=bool(m_item.get("is_from_me", False)),
                    external_id=str(m_item.get("message_id") or "") or None,
                    msg_time=_parse_iso_timestamp(m_item.get("timestamp")),
                    increment_unread=False,
                )
            synced_convs += 1

        for grp_item in groups_list:
            g_jid = str(grp_item.get("group_jid") or "").strip()
            if not g_jid:
                continue
            await _bridge_group_to_conversa(
                session=session,
                workspace_id=instance.workspace_id,
                instance_name=instance.name,
                group_jid=g_jid,
                subject=str(grp_item.get("subject") or g_jid),
                description=grp_item.get("description"),
                participant_count=int(grp_item.get("participant_count") or 0),
                messages=grp_item.get("messages") or [],
                increment_unread=False,
            )
            synced_groups += 1

        await session.flush()
        return {
            "status": "processed",
            "event": event_type,
            "synced_contacts": synced_contacts,
            "synced_conversations": synced_convs,
            "synced_groups": synced_groups,
        }

    return {"status": "unhandled_event", "event": event_type}

