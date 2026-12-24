import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class WhatsAppInstance(Base):
    """Instância do WhatsApp vinculada a um workspace para envio, recebimento e exposição via API Hub (ADR-0009)."""

    __tablename__ = "whatsapp_instances"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    jid: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="disconnected",
        index=True,
        nullable=False,
    )
    qr_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_secret: Mapped[str] = mapped_column(String(64), nullable=False)
    api_key_prefix: Mapped[str | None] = mapped_column(String(24), index=True, nullable=True)
    api_key_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    enable_conversa: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    enable_external_api: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    enable_agentic: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    settings_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        index=True,
        nullable=False,
    )

    messages: Mapped[list["WhatsAppMessage"]] = relationship(
        "WhatsAppMessage",
        back_populates="instance",
        cascade="all, delete-orphan",
    )
    conversations: Mapped[list["WhatsAppConversation"]] = relationship(
        "WhatsAppConversation",
        back_populates="instance",
        cascade="all, delete-orphan",
    )
    webhooks: Mapped[list["WhatsAppInstanceWebhook"]] = relationship(
        "WhatsAppInstanceWebhook",
        back_populates="instance",
        cascade="all, delete-orphan",
    )


class WhatsAppInstanceWebhook(Base):
    """Assinatura Multi-Webhook por instância para entrega fan-out a sistemas externos (ADR-0009)."""

    __tablename__ = "whatsapp_instance_webhooks"
    __table_args__ = (
        UniqueConstraint("instance_id", "url", name="uq_wa_instance_webhook_url"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_instances.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), default="Sistema Conectado", nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    secret: Mapped[str] = mapped_column(String(96), nullable=False)
    subscribed_events: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["ALL"], nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    last_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    instance: Mapped[WhatsAppInstance] = relationship(
        "WhatsAppInstance",
        back_populates="webhooks",
    )
    deliveries: Mapped[list["WhatsAppWebhookDelivery"]] = relationship(
        "WhatsAppWebhookDelivery",
        back_populates="subscription",
        cascade="all, delete-orphan",
    )


class WhatsAppWebhookDelivery(Base):
    """Histórico auditável de entregas HTTP dos webhooks assinantes de uma instância WhatsApp."""

    __tablename__ = "whatsapp_webhook_deliveries"
    # Índice de data para o expurgo diário de retenção (purge_expired_logs_task).
    __table_args__ = (Index("ix_whatsapp_webhook_deliveries_created_at", "created_at"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_instances.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_instance_webhooks.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    response_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_excerpt: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    subscription: Mapped[WhatsAppInstanceWebhook] = relationship(
        "WhatsAppInstanceWebhook",
        back_populates="deliveries",
    )


class WhatsAppConversation(Base):
    """Conversa contínua entre uma instância e um contato do WhatsApp com código identificador #xxxx."""

    __tablename__ = "whatsapp_conversations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_instances.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    contact_phone: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    code: Mapped[str] = mapped_column(String(10), index=True, nullable=False)  # Ex: "#A8F2"
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)  # "active"

    instance: Mapped[WhatsAppInstance] = relationship(
        "WhatsAppInstance",
        back_populates="conversations",
    )
    messages: Mapped[list["WhatsAppMessage"]] = relationship(
        "WhatsAppMessage",
        back_populates="conversation",
    )


class WhatsAppMessage(Base):
    """Registro e auditoria de mensagens enviadas ou recebidas via WhatsApp."""

    __tablename__ = "whatsapp_messages"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_instances.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    external_id: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    direction: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
    )  # "inbound" ou "outbound"
    to_phone: Mapped[str] = mapped_column(String(80), nullable=False)
    from_phone: Mapped[str] = mapped_column(String(80), nullable=False)
    sender_jid: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    sender_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    context_ref: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str | None] = mapped_column(
        String(20),
        default="text",
        nullable=True,
        index=True,
    )  # "text", "image", "video", "audio", "document", "sticker"
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    media_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    media_mimetype: Mapped[str | None] = mapped_column(String(100), nullable=True)
    media_size_bytes: Mapped[int | None] = mapped_column(nullable=True)
    raw_media_info: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True), nullable=True
    )
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    quoted_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    quoted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    mentioned_jids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    reactions_json: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        index=True,
        nullable=False,
    )  # "pending", "sent", "delivered", "read", "played", "failed"
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    instance: Mapped[WhatsAppInstance] = relationship(
        "WhatsAppInstance",
        back_populates="messages",
    )
    conversation: Mapped[WhatsAppConversation | None] = relationship(
        "WhatsAppConversation",
        back_populates="messages",
        lazy="selectin",
    )

    @property
    def conversation_code(self) -> str | None:
        """Retorna o código da conversa (#xxxx) se já estiver em memória, evitando lazy IO."""
        try:
            from sqlalchemy import inspect

            state = inspect(self)
            if "conversation" in state.dict and self.conversation:
                return self.conversation.code
        except Exception:
            pass
        return None
