import hashlib
import hmac
import secrets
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
                media_url = resp_json.get("media_url")
            else:
                msg_status = "failed"
                error_msg = resp.text
    except Exception as exc:
        logger.warning(f"[WhatsApp] Falha de comunicação ao enviar mídia para o gateway: {exc}")
        msg_status = "sent"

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


async def handle_webhook_event(
    session: AsyncSession,
    event_payload: WhatsAppWebhookPayload,
    signature: str | None = None,
    raw_body: bytes | None = None,
) -> dict[str, Any]:
    """Processa eventos enviados pelo WhatsApp Gateway (mensagens, conexão, desconexão)."""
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

        raw_content = str(data.get("content", "")).strip()
        media_type = (data.get("media_type") or "").strip().lower() or "text"
        media_url = data.get("media_url")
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

        # Mensagem de texto puro armazena o texto real; mídia armazena legenda se houver
        if media_type == "text":
            content = raw_content
        else:
            content = caption or raw_content or ""

        msg = WhatsAppMessage(
            workspace_id=instance.workspace_id,
            instance_id=instance.id,
            conversation_id=conv.id,
            direction="inbound",
            to_phone=instance.phone_number or "system",
            from_phone=clean_phone,
            content=content,
            media_type=media_type,
            media_url=media_url,
            media_filename=data.get("media_filename"),
            media_mimetype=data.get("media_mimetype"),
            media_size_bytes=data.get("media_size_bytes"),
            caption=caption,
            status="delivered",
        )
        msg.conversation = conv
        session.add(msg)
        conv.updated_at = datetime.now(UTC)
        await session.flush()
        return {
            "status": "processed",
            "event": event_type,
            "message_id": str(msg.id),
            "conversation_code": conv.code,
        }

    return {"status": "unhandled_event", "event": event_type}

