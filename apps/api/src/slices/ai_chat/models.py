import uuid

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class AiProviderConfig(Base):
    """Configuração de conexão com provedor de IA (Global por Workspace ou Override Pessoal por Usuário).

    Quando `user_id` é `None`, representa a configuração padrão global do Workspace.
    Quando `user_id` está preenchido, representa o override pessoal daquele operador na sessão dele.
    """

    __tablename__ = "ai_provider_configs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_ai_provider_config_ws_user"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(
        String(40),
        default="openai",
        nullable=False,
    )
    model: Mapped[str] = mapped_column(
        String(120),
        default="gpt-4o-mini",
        nullable=False,
    )
    api_key: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    base_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    system_prompt: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    temperature: Mapped[float] = mapped_column(
        Float,
        default=0.7,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )


class AiConversation(Base):
    """Conversa persistente do Chat de IA vinculada ao Workspace e ao Usuário."""

    __tablename__ = "ai_conversations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        default="Nova Conversa",
        nullable=False,
    )
    dev_task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    assistant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    provider_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    provider: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )
    model: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )
    prompt_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    completion_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    latency_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    messages: Mapped[list["AiMessage"]] = relationship(
        "AiMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AiMessage.created_at.asc()",
    )


class AiMessage(Base):
    """Mensagem individual (`user`, `assistant` ou `system`) dentro de uma `AiConversation`."""

    __tablename__ = "ai_messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    provider: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )
    model: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )
    prompt_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    completion_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    latency_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    conversation: Mapped["AiConversation"] = relationship(
        "AiConversation",
        back_populates="messages",
    )
