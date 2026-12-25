"""Modelos SQLAlchemy de Solicitações (Issues — SOL-XXXX) integrados à slice dev_tasks (ADR-0025)."""

from __future__ import annotations

import enum
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base

SOLICITATION_CODE_RE = re.compile(r"^SOL-(\d{1,6})$")


def format_solicitation_code(seq: int) -> str:
    return f"SOL-{seq:04d}"


def normalize_solicitation_code(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lstrip("#").strip().upper()
    m = SOLICITATION_CODE_RE.match(cleaned)
    if m:
        return format_solicitation_code(int(m.group(1)))
    if cleaned.isdigit():
        return format_solicitation_code(int(cleaned))
    return None


class DevSolicitationStatus(enum.StrEnum):
    ABERTA = "aberta"
    EM_DISCUSSAO = "em_discussao"
    CONVERTIDA = "convertida"
    FECHADA = "fechada"


class DevSolicitationAuthorType(enum.StrEnum):
    HUMAN = "human"
    AGENT = "agent"
    SYSTEM = "system"


DEFAULT_SOLICITATION_LABELS: tuple[tuple[str, str, str], ...] = (
    ("Bug", "bug", "#e03131"),
    ("Melhoria", "melhoria", "#228be6"),
    ("Ideia", "ideia", "#7950f2"),
    ("Dúvida", "duvida", "#f08c00"),
    ("Urgente", "urgente", "#c92a2a"),
)


class DevSolicitation(Base):
    __tablename__ = "dev_solicitations"
    __table_args__ = (
        UniqueConstraint("workspace_id", "code", name="uq_dev_solicitations_workspace_code"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    code: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        default=DevSolicitationStatus.ABERTA.value,
        server_default=DevSolicitationStatus.ABERTA.value,
        index=True,
        nullable=False,
    )
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list[DevSolicitationMessage]] = relationship(
        "DevSolicitationMessage",
        back_populates="solicitation",
        cascade="all, delete-orphan",
        lazy="noload",
        order_by="DevSolicitationMessage.created_at.asc()",
    )


class DevSolicitationLabel(Base):
    __tablename__ = "dev_solicitation_labels"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_dev_solicitation_labels_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    color: Mapped[str] = mapped_column(String(24), default="#228be6", server_default="#228be6", nullable=False)


class DevSolicitationLabelLink(Base):
    __tablename__ = "dev_solicitation_label_links"
    __table_args__ = (
        UniqueConstraint("solicitation_id", "label_id", name="uq_dev_solicitation_label_link"),
    )

    solicitation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_solicitations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    label_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_solicitation_labels.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )


class DevSolicitationMessage(Base):
    __tablename__ = "dev_solicitation_messages"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    solicitation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_solicitations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    author_type: Mapped[str] = mapped_column(
        String(16),
        default=DevSolicitationAuthorType.HUMAN.value,
        server_default=DevSolicitationAuthorType.HUMAN.value,
        nullable=False,
    )
    author_name: Mapped[str] = mapped_column(String(120), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assistant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    solicitation: Mapped[DevSolicitation] = relationship("DevSolicitation", back_populates="messages")


class DevSolicitationTaskLink(Base):
    __tablename__ = "dev_solicitation_task_links"
    __table_args__ = (
        UniqueConstraint("solicitation_id", "dev_task_id", name="uq_dev_sol_task_link"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    solicitation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_solicitations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    dev_task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dev_tasks.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
