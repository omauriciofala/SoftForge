import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class AiProviderConnection(Base):
    """Conexão nomeada com um provedor de IA por Workspace (chave cifrada em repouso `encv1:`)."""

    __tablename__ = "ai_provider_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_slug: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    api_key_last4: Mapped[str | None] = mapped_column(String(12), nullable=True)
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    extra_headers_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_test_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    models: Mapped[list["AiProviderModel"]] = relationship(
        "AiProviderModel",
        back_populates="connection",
        cascade="all, delete-orphan",
    )


class AiProviderModel(Base):
    """Modelo descoberto via `/models` ou cadastrado manualmente em uma conexão."""

    __tablename__ = "ai_provider_models"
    __table_args__ = (
        UniqueConstraint("connection_id", "model_id", name="uq_ai_provider_models_conn_model"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_provider_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    capabilities_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pricing_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    is_synced: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    connection: Mapped["AiProviderConnection"] = relationship(
        "AiProviderConnection",
        back_populates="models",
    )


class AiCapabilityRoute(Base):
    """Rota padrão e fallback por capacidade (`chat`, `audio_transcription`, `fast_task`, `embeddings`)."""

    __tablename__ = "ai_capability_routes"
    __table_args__ = (
        UniqueConstraint("workspace_id", "capability", name="uq_ai_capability_routes_ws_cap"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    capability: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    primary_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_provider_connections.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    primary_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    fallback_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_provider_connections.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    fallback_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AiUsageLog(Base):
    """Telemetria unificada de execuções, tokens, tempo de áudio, latência e erros de IA."""

    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        Index("ix_ai_usage_logs_ws_created", "workspace_id", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_provider_connections.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    provider_slug: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    model_id: Mapped[str] = mapped_column(String(160), nullable=False)
    capability: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    source_module: Mapped[str] = mapped_column(String(60), index=True, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    audio_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="success", index=True, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
