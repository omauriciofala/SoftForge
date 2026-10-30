import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class ConversaChannelConnection(Base):
    """Credenciais e conexões multicanal do App Conversa (WhatsApp Cloud, Evolution GO, IG, Messenger, GBP)."""

    __tablename__ = "conversa_channel_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel_type: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
    )  # whatsapp_cloud | evolution | instagram | messenger | gbp
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    external_account_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    encrypted_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_last4: Mapped[str | None] = mapped_column(String(12), nullable=True)
    webhook_verify_token: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="connected",
        index=True,
        nullable=False,
    )  # connected | disconnected | error
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)


class ConversaTemplate(Base):
    """Modelos de mensagem HSM aprovados para disparo fora da janela de 24h."""

    __tablename__ = "conversa_templates"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    language: Mapped[str] = mapped_column(String(20), default="pt_BR", nullable=False)
    category: Mapped[str] = mapped_column(
        String(30),
        default="UTILITY",
        nullable=False,
    )  # UTILITY | MARKETING | AUTHENTICATION
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    header_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    footer_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    variables_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="APPROVED",
        index=True,
        nullable=False,
    )  # APPROVED | PENDING | REJECTED
    meta_template_id: Mapped[str | None] = mapped_column(String(100), nullable=True)


class ConversaContact(Base):
    """Contato omnichannel unificado do App Conversa com identidade estável `wa_identity` e ficha JSONB."""

    __tablename__ = "conversa_contacts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "wa_identity", name="uq_conversa_contact_ws_identity"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(
        String(30),
        default="whatsapp",
        index=True,
        nullable=False,
    )  # whatsapp | evolution | instagram | messenger | gbp
    wa_identity: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    wa_user_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    name_source: Mapped[str] = mapped_column(
        String(20),
        default="perfil",
        nullable=False,
    )  # perfil | manual
    source: Mapped[str] = mapped_column(
        String(30),
        default="organico",
        index=True,
        nullable=False,
    )  # anuncio | organico | referido | conhecido | otro
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ficha: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    google_contact_resource_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    threads: Mapped[list["ConversaThread"]] = relationship(
        "ConversaThread",
        back_populates="contact",
        cascade="all, delete-orphan",
    )


class ConversaThread(Base):
    """Conversa 1:1 na Caixa de Entrada do App Conversa com controle de janela de 24h e pausa de IA."""

    __tablename__ = "conversa_threads"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_contacts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(
        String(30),
        default="whatsapp",
        index=True,
        nullable=False,
    )  # whatsapp | evolution | instagram | messenger
    status: Mapped[str] = mapped_column(
        String(30),
        default="open",
        index=True,
        nullable=False,
    )  # open | resolved | snoozed
    ai_paused: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message_preview: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )
    last_inbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    contact: Mapped[ConversaContact] = relationship(
        "ConversaContact",
        back_populates="threads",
        lazy="selectin",
    )
    messages: Mapped[list["ConversaThreadMessage"]] = relationship(
        "ConversaThreadMessage",
        back_populates="thread",
        cascade="all, delete-orphan",
    )


class ConversaThreadMessage(Base):
    """Mensagem individual dentro de uma conversa 1:1 da Caixa de Entrada do App Conversa."""

    __tablename__ = "conversa_thread_messages"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_threads.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    direction: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
    )  # inbound | outbound
    sender_type: Mapped[str] = mapped_column(
        String(20),
        default="operator",
        nullable=False,
    )  # contact | operator | ai | system
    sender_name: Mapped[str | None] = mapped_column(String(140), nullable=True)
    message_type: Mapped[str] = mapped_column(
        String(30),
        default="text",
        nullable=False,
    )  # text | template | image | audio | video | document
    body: Mapped[str] = mapped_column(Text, nullable=False)
    template_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    media_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(140), index=True, nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="sent",
        nullable=False,
    )  # sent | delivered | read | failed

    thread: Mapped[ConversaThread] = relationship(
        "ConversaThread",
        back_populates="messages",
    )


class ConversaWhatsAppGroup(Base):
    """Grupo de WhatsApp monitorado via Evolution GO no App Conversa."""

    __tablename__ = "conversa_whatsapp_groups"
    __table_args__ = (
        UniqueConstraint("workspace_id", "group_jid", name="uq_conversa_group_ws_jid"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    group_jid: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    instance_name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    participant_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_monitored: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message_preview: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    messages: Mapped[list["ConversaWhatsAppGroupMessage"]] = relationship(
        "ConversaWhatsAppGroupMessage",
        back_populates="group",
        cascade="all, delete-orphan",
    )


class ConversaWhatsAppGroupMessage(Base):
    """Mensagem capturada ou enviada em um grupo de WhatsApp no App Conversa."""

    __tablename__ = "conversa_whatsapp_group_messages"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_whatsapp_groups.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sender_jid: Mapped[str] = mapped_column(String(140), nullable=False)
    sender_name: Mapped[str] = mapped_column(String(160), nullable=False)
    sender_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    direction: Mapped[str] = mapped_column(String(20), default="inbound", nullable=False)
    message_type: Mapped[str] = mapped_column(String(30), default="text", nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(140), nullable=True)

    group: Mapped[ConversaWhatsAppGroup] = relationship(
        "ConversaWhatsAppGroup",
        back_populates="messages",
    )


class ConversaSocialPost(Base):
    """Publicação orgânica/paga do Instagram ou Facebook monitorada no App Conversa."""

    __tablename__ = "conversa_social_posts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    platform: Mapped[str] = mapped_column(
        String(30),
        default="instagram",
        index=True,
        nullable=False,
    )  # instagram | facebook
    external_post_id: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    permalink: Mapped[str | None] = mapped_column(String(500), nullable=True)
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    likes_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    interactions: Mapped[list["ConversaSocialInteraction"]] = relationship(
        "ConversaSocialInteraction",
        back_populates="post",
        cascade="all, delete-orphan",
    )


class ConversaSocialInteraction(Base):
    """Comentário de post (Instagram/Facebook) ou Avaliação 1-5 estrelas (Google Meu Negócio)."""

    __tablename__ = "conversa_social_interactions"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversa_social_posts.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    platform: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
    )  # instagram | facebook | gbp
    interaction_type: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
    )  # comment | review
    external_id: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    author_name: Mapped[str] = mapped_column(String(160), nullable=False)
    author_handle: Mapped[str | None] = mapped_column(String(120), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1 a 5 (para GBP reviews)
    sentiment: Mapped[str] = mapped_column(
        String(20),
        default="neutral",
        nullable=False,
    )  # positive | neutral | negative
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | replied | archived
    reply_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replied_by: Mapped[str | None] = mapped_column(String(140), nullable=True)

    post: Mapped[ConversaSocialPost | None] = relationship(
        "ConversaSocialPost",
        back_populates="interactions",
        lazy="selectin",
    )
