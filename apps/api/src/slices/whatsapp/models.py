import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class WhatsAppInstance(Base):
    """Instância do WhatsApp vinculada a um workspace para envio e recebimento de mensagens."""

    __tablename__ = "whatsapp_instances"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="disconnected",
        index=True,
        nullable=False,
    )
    qr_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_secret: Mapped[str] = mapped_column(String(64), nullable=False)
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
    contact_phone: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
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
    direction: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
    )  # "inbound" ou "outbound"
    to_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    from_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str | None] = mapped_column(
        String(20),
        default="text",
        nullable=True,
        index=True,
    )  # "text", "image", "video", "audio", "document"
    media_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    media_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    media_mimetype: Mapped[str | None] = mapped_column(String(100), nullable=True)
    media_size_bytes: Mapped[int | None] = mapped_column(nullable=True)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        index=True,
        nullable=False,
    )  # "pending", "sent", "delivered", "read", "failed"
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


