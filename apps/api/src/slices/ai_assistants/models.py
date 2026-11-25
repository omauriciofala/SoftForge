import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


class AiPromptTemplate(Base):
    """Template reutilizável de Prompt com extração automática de variáveis `{{var}}`."""

    __tablename__ = "ai_prompt_templates"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_ai_prompt_templates_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(
        String(60),
        default="geral",
        server_default="geral",
        index=True,
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    variables_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        index=True,
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )


def _default_interaction_scopes() -> list[str]:
    return ["ai_chat"]


class AiAssistant(Base):
    """Assistente / Persona de IA configurada no App Agêntico para uso no Chat IA e módulos."""

    __tablename__ = "ai_assistants"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_ai_assistants_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon: Mapped[str] = mapped_column(String(60), default="robot", server_default="robot", nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_template_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_prompt_templates.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    provider_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_provider_connections.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    model_override: Mapped[str | None] = mapped_column(String(160), nullable=True)
    interaction_scopes: Mapped[list[str]] = mapped_column(
        JSON,
        default=_default_interaction_scopes,
        nullable=False,
    )
    temperature: Mapped[float] = mapped_column(Float, default=0.7, server_default="0.7", nullable=False)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rag_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        index=True,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        index=True,
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
