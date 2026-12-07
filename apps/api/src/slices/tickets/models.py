from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class TicketsCategory(Base):
    """Categoria / Tipo de Rede de Chamados e Segmentos (BACKBONE, B2B, FTTH, POP, P2P)."""

    __tablename__ = "tickets_categories"
    __table_args__ = (Index("ix_tickets_categories_workspace_id", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsSegment(Base):
    """Segmento / Categoria Operacional de Chamado (B2B, B2C, Backbone, FTTH, POP, P2P)."""

    __tablename__ = "tickets_segments"
    __table_args__ = (Index("ix_tickets_segments_workspace_id", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, default="SEG-01")
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    category_type: Mapped[str] = mapped_column(String(32), nullable=False, default="B2B")
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsChannel(Base):
    """Canal de Entrada e Regra de SLA (WhatsApp, Portal, Telefone, NOC, Importação OFS)."""

    __tablename__ = "tickets_channels"
    __table_args__ = (Index("ix_tickets_channels_workspace_id", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, default="CH-01")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    default_sla_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsStatusConfig(Base):
    """Configuração de Status de Chamados, Tarefas e Etapas de Campo (FSM)."""

    __tablename__ = "tickets_status_configs"
    __table_args__ = (
        Index("ix_tickets_status_configs_workspace_id", "workspace_id"),
        Index("ix_tickets_status_configs_ws_scope", "workspace_id", "scope"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(
        String(24), nullable=False, default="TICKET"
    )  # TICKET | FIELD_OCCUR | TASK
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    stage_key: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    color_tone: Mapped[str] = mapped_column(String(24), nullable=False, default="blue")
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsTaskTemplate(Base):
    """Template de Tarefas de BackOffice e Instruções Operacionais / Prompts."""

    __tablename__ = "tickets_task_templates"
    __table_args__ = (Index("ix_tickets_task_templates_workspace_id", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, default="TPL-01")
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False, default="BACKOFFICE")
    default_priority: Mapped[str] = mapped_column(String(20), nullable=False, default="NORMAL")
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    prompt_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    checklist_items: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsItem(Base):
    """Chamado / Ticket Operacional (/app/tickets/chamados)."""

    __tablename__ = "tickets_items"
    __table_args__ = (
        Index("ix_tickets_items_workspace_id", "workspace_id"),
        Index("ix_tickets_items_ws_status", "workspace_id", "status"),
        Index("ix_tickets_items_ws_protocol", "workspace_id", "protocol"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="OPEN"
    )  # OPEN | IN_PROGRESS | WAITING_FIELD | RESOLVED | CLOSED | CANCELLED
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="NORMAL"
    )  # LOW | NORMAL | HIGH | CRITICAL

    segment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_segments.id", ondelete="SET NULL"), nullable=True
    )
    channel_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_channels.id", ondelete="SET NULL"), nullable=True
    )
    customer_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    requester_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    assigned_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    pop_a_depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    pop_b_depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )

    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    address: Mapped[str | None] = mapped_column(String(240), nullable=True)
    facility_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    equipment_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    interface_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    external_protocols: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsTimelineEvent(Base):
    """Evento da Linha do Tempo de um Chamado."""

    __tablename__ = "tickets_timeline_events"
    __table_args__ = (
        Index("ix_tickets_timeline_events_workspace_id", "workspace_id"),
        Index("ix_tickets_timeline_events_ticket_id", "ticket_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tickets_items.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="COMMENT"
    )  # CREATED | COMMENT | STATUS_CHANGE | DISPATCH_OCCUR | CREATE_TASK | MATERIAL_APPLIED
    author_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsBackofficeTask(Base):
    """Tarefa de BackOffice (/app/tickets/tarefas)."""

    __tablename__ = "tickets_backoffice_tasks"
    __table_args__ = (
        Index("ix_tickets_backoffice_tasks_workspace_id", "workspace_id"),
        Index("ix_tickets_backoffice_tasks_ticket_id", "ticket_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_items.id", ondelete="SET NULL"), nullable=True
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_task_templates.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="OPEN"
    )  # OPEN | IN_PROGRESS | COMPLETED | CANCELLED
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="NORMAL"
    )  # LOW | NORMAL | HIGH | CRITICAL
    assigned_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    requester_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsFieldOccur(Base):
    """Acionamento de Campo FSM (/app/tickets/acionamentos)."""

    __tablename__ = "tickets_field_occurs"
    __table_args__ = (
        Index("ix_tickets_field_occurs_workspace_id", "workspace_id"),
        Index("ix_tickets_field_occurs_ticket_id", "ticket_id"),
        Index("ix_tickets_field_occurs_ws_stage", "workspace_id", "stage"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_items.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    stage: Mapped[str] = mapped_column(
        String(24), nullable=False, default="MOBILIZED"
    )  # MOBILIZED | DISPLACED | RESOLVING | CLOSED | CANCELLED
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="NORMAL"
    )  # LOW | NORMAL | HIGH | CRITICAL

    technician_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    segment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_segments.id", ondelete="SET NULL"), nullable=True
    )

    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    address: Mapped[str | None] = mapped_column(String(240), nullable=True)
    is_fast_dispatch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    mobilized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=True
    )
    displaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(280), nullable=True)

    applied_materials: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    rfo_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
