"""Modelos SQLAlchemy da fatia opcional `design_studio` (ADR-0024 Fase 3)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


class DesignBlueprint(Base):
    """Blueprint visual salvo no Palco Grid 12 (`BP-XXXX`), isolado por workspace."""

    __tablename__ = "design_blueprints"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="uq_design_blueprints_workspace_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    design_system: Mapped[str] = mapped_column(String(40), nullable=False, default="sf-design")
    target_feature: Mapped[str | None] = mapped_column(String(80), nullable=True)
    layout_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    generated_tsx: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=sa.func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        server_default=sa.func.now(),
        nullable=False,
    )


class DesignBlock(Base):
    """Bloco composto reutilizável no Palco Grid 12 e no catálogo do workspace."""

    __tablename__ = "design_blocks"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_design_blocks_workspace_slug"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="composicao")
    design_system: Mapped[str] = mapped_column(String(40), nullable=False, default="sf-design")
    description: Mapped[str | None] = mapped_column(String(240), nullable=True)
    nodes_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=sa.func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        server_default=sa.func.now(),
        nullable=False,
    )
