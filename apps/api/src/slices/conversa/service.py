import base64
import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.slices.conversa.models import (
    ConversaChannelConnection,
    ConversaContact,
    ConversaSocialInteraction,
    ConversaSocialPost,
    ConversaTemplate,
    ConversaThread,
    ConversaThreadMessage,
    ConversaWhatsAppGroup,
    ConversaWhatsAppGroupMessage,
)
from src.slices.conversa.schemas import (
    ConversaChannelCreate,
    ConversaChannelUpdate,
    ConversaContactCreate,
    ConversaContactFichaPatch,
    ConversaContactUpdate,
    ConversaGroupCreate,
    ConversaGroupMessageCreate,
    ConversaGroupUpdate,
    ConversaInboundMessageIngest,
    ConversaSocialInteractionCreate,
    ConversaSocialInteractionResponse,
    ConversaSocialPostCreate,
    ConversaSocialReplyRequest,
    ConversaSocialStatusUpdate,
    ConversaTemplateCreate,
    ConversaTemplateUpdate,
    ConversaThreadCreate,
    ConversaThreadMessageCreate,
    ConversaThreadResponse,
    ConversaThreadUpdate,
)

META_24H_WINDOW_CHANNELS = {"whatsapp", "whatsapp_cloud", "instagram", "messenger"}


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


def serialize_thread(thread: ConversaThread) -> ConversaThreadResponse:
    contact = thread.contact
    return ConversaThreadResponse(
        id=thread.id,
        workspace_id=thread.workspace_id,
        contact_id=thread.contact_id,
        contact_name=contact.name if contact else "Contato",
        contact_wa_identity=contact.wa_identity if contact else "",
        contact_phone=contact.phone if contact else None,
        contact_ficha=dict(contact.ficha or {}) if contact else {},
        contact_notes=contact.notes if contact else None,
        channel=thread.channel,
        status=thread.status,
        ai_paused=thread.ai_paused,
        unread_count=thread.unread_count,
        last_message_preview=thread.last_message_preview,
        last_message_at=thread.last_message_at,
        last_inbound_at=thread.last_inbound_at,
        window_open=is_thread_window_open(thread),
        is_test=thread.is_test,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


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
    if q and q.strip():
        needle = q.strip().lower()
        items = [
            c
            for c in items
            if needle in c.name.lower()
            or needle in c.wa_identity.lower()
            or (c.phone and needle in c.phone.lower())
        ]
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

    item = ConversaContact(
        workspace_id=workspace_id,
        channel=req.channel,
        wa_identity=clean_identity,
        phone=req.phone.strip() if req.phone else None,
        wa_user_id=req.wa_user_id,
        name=req.name.strip(),
        name_source=req.name_source,
        source=req.source,
        notes=req.notes,
        ficha=dict(req.ficha or {}),
        avatar_url=req.avatar_url,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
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

    if req.name is not None and req.name.strip():
        item.name = req.name.strip()
        # Invariante: edição explícita pelo operador congela name_source como 'manual'
        item.name_source = "manual"
    if req.phone is not None:
        item.phone = req.phone.strip() or None
    if req.source is not None:
        item.source = req.source
    if req.notes is not None:
        item.notes = req.notes
    if req.ficha is not None:
        item.ficha = dict(req.ficha)
    if req.avatar_url is not None:
        item.avatar_url = req.avatar_url

    session.add(item)
    await session.commit()
    await session.refresh(item)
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
    session.add(item)
    await session.commit()
    await session.refresh(item)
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
    await session.delete(item)
    await session.commit()


# =========================================================================
# 4. Caixa de Entrada 1:1 (`conversa_inbox`)
# =========================================================================


async def list_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    channel: str | None = None,
    status_filter: str | None = None,
    include_tests: bool = False,
) -> list[ConversaThreadResponse]:
    stmt = select(ConversaThread).where(ConversaThread.workspace_id == workspace_id)
    if not include_tests:
        stmt = stmt.where(ConversaThread.is_test.is_(False))
    if channel:
        stmt = stmt.where(ConversaThread.channel == channel)
    if status_filter:
        stmt = stmt.where(ConversaThread.status == status_filter)
    stmt = stmt.order_by(ConversaThread.updated_at.desc())
    res = await session.execute(stmt)
    threads = list(res.scalars().all())
    return [serialize_thread(t) for t in threads]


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

    target_channel = req.channel or contact.channel
    existing_stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.contact_id == contact.id,
        ConversaThread.is_test == req.is_test,
    )
    existing_res = await session.execute(existing_stmt)
    existing = existing_res.scalars().first()
    if existing:
        return serialize_thread(existing)

    now = datetime.now(UTC)
    # Em canais Evolution GO ou conversas de laboratório, já nasce pronta para envio;
    # em canais Cloud API novos sem inbound prévio, last_inbound_at fica None (exigindo Template HSM).
    thread = ConversaThread(
        workspace_id=workspace_id,
        contact_id=contact.id,
        channel=target_channel,
        status="open",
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
    thread.contact = contact
    return serialize_thread(thread)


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

    if req.status is not None:
        thread.status = req.status
    if req.ai_paused is not None:
        thread.ai_paused = req.ai_paused
    if req.mark_as_read:
        thread.unread_count = 0

    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    return serialize_thread(thread)


async def list_thread_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> list[ConversaThreadMessage]:
    t_stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.id == thread_id,
    )
    t_res = await session.execute(t_stmt)
    if not t_res.scalar_one_or_none():
        raise NotFoundException(message="Conversa não encontrada.")

    stmt = (
        select(ConversaThreadMessage)
        .where(
            ConversaThreadMessage.workspace_id == workspace_id,
            ConversaThreadMessage.thread_id == thread_id,
        )
        .order_by(ConversaThreadMessage.created_at.asc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def send_thread_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    req: ConversaThreadMessageCreate,
) -> ConversaThreadMessage:
    stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.id == thread_id,
    )
    res = await session.execute(stmt)
    thread = res.scalar_one_or_none()
    if not thread:
        raise NotFoundException(message="Conversa não encontrada.")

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

    now = datetime.now(UTC)
    msg = ConversaThreadMessage(
        workspace_id=workspace_id,
        thread_id=thread.id,
        direction="outbound",
        sender_type=req.sender_type,
        sender_name=req.sender_name or ("IA" if req.sender_type == "ai" else "Operador"),
        message_type=req.message_type,
        body=req.body.strip(),
        template_name=req.template_name,
        media_url=req.media_url,
        media_mime_type=req.media_mime_type,
        external_id=f"out_{uuid.uuid4().hex[:12]}",
        status="sent",
    )
    thread.last_message_preview = req.body.strip()[:480]
    thread.last_message_at = now
    thread.unread_count = 0

    session.add(msg)
    session.add(thread)
    await session.commit()
    await session.refresh(msg)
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

    if not contact:
        contact = ConversaContact(
            workspace_id=workspace_id,
            channel=req.channel,
            wa_identity=clean_identity,
            phone=req.phone.strip() if req.phone else None,
            name=(req.profile_name or clean_identity).strip(),
            name_source="perfil",
            source="organico",
            ficha={},
        )
        session.add(contact)
        await session.flush()
    else:
        # Invariante Crítico: se name_source == 'manual', NUNCA sobrescreve o nome definido pelo operador
        if contact.name_source == "perfil" and req.profile_name and req.profile_name.strip():
            contact.name = req.profile_name.strip()
        if req.phone and not contact.phone:
            contact.phone = req.phone.strip()
        session.add(contact)

    t_stmt = select(ConversaThread).where(
        ConversaThread.workspace_id == workspace_id,
        ConversaThread.contact_id == contact.id,
        ConversaThread.is_test.is_(False),
    )
    t_res = await session.execute(t_stmt)
    thread = t_res.scalars().first()

    now = datetime.now(UTC)
    if not thread:
        thread = ConversaThread(
            workspace_id=workspace_id,
            contact_id=contact.id,
            channel=req.channel,
            status="open",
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
        thread.status = "open"
        thread.unread_count = (thread.unread_count or 0) + 1
        thread.last_message_preview = req.body.strip()[:480]
        thread.last_message_at = now
        thread.last_inbound_at = now
        session.add(thread)

    msg = ConversaThreadMessage(
        workspace_id=workspace_id,
        thread_id=thread.id,
        direction="inbound",
        sender_type="contact",
        sender_name=contact.name,
        message_type=req.message_type,
        body=req.body.strip(),
        media_url=req.media_url,
        external_id=req.external_id or f"in_{uuid.uuid4().hex[:12]}",
        status="delivered",
    )
    session.add(msg)
    await session.commit()
    await session.refresh(msg)
    return msg


# =========================================================================
# 5. Grupos de WhatsApp (`conversa_groups`)
# =========================================================================


async def list_groups(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_name: str | None = None,
    monitored_only: bool = False,
) -> list[ConversaWhatsAppGroup]:
    stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id
    )
    if instance_name:
        stmt = stmt.where(ConversaWhatsAppGroup.instance_name == instance_name)
    if monitored_only:
        stmt = stmt.where(ConversaWhatsAppGroup.is_monitored.is_(True))
    stmt = stmt.order_by(ConversaWhatsAppGroup.updated_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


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

    item = ConversaWhatsAppGroup(
        workspace_id=workspace_id,
        group_jid=clean_jid,
        instance_name=req.instance_name.strip(),
        subject=req.subject.strip(),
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

    if req.subject is not None:
        item.subject = req.subject.strip()
    if req.description is not None:
        item.description = req.description
    if req.participant_count is not None:
        item.participant_count = req.participant_count
    if req.is_monitored is not None:
        item.is_monitored = req.is_monitored
    if req.mark_as_read:
        item.unread_count = 0

    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def list_group_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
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
        .order_by(ConversaWhatsAppGroupMessage.created_at.asc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_group_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupMessageCreate,
) -> ConversaWhatsAppGroupMessage:
    g_stmt = select(ConversaWhatsAppGroup).where(
        ConversaWhatsAppGroup.workspace_id == workspace_id,
        ConversaWhatsAppGroup.id == group_id,
    )
    g_res = await session.execute(g_stmt)
    group = g_res.scalar_one_or_none()
    if not group:
        raise NotFoundException(message="Grupo de WhatsApp não encontrado.")

    now = datetime.now(UTC)
    msg = ConversaWhatsAppGroupMessage(
        workspace_id=workspace_id,
        group_id=group.id,
        sender_jid=req.sender_jid,
        sender_name=req.sender_name,
        sender_phone=req.sender_phone,
        direction=req.direction,
        message_type=req.message_type,
        body=req.body.strip(),
        media_url=req.media_url,
        external_id=f"grp_{uuid.uuid4().hex[:12]}",
    )
    group.last_message_preview = f"{req.sender_name}: {req.body.strip()}"[:480]
    group.last_message_at = now
    if req.direction == "inbound":
        group.unread_count = (group.unread_count or 0) + 1

    session.add(msg)
    session.add(group)
    await session.commit()
    await session.refresh(msg)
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
