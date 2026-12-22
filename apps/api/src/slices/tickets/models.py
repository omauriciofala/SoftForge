from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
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
        Index("ix_tickets_items_ws_access_code", "workspace_id", "access_code"),
        Index("ix_tickets_items_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    access_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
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
    pop_a_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_pop_points.id", ondelete="SET NULL"), nullable=True
    )
    pop_b_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_pop_points.id", ondelete="SET NULL"), nullable=True
    )

    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    address: Mapped[str | None] = mapped_column(String(240), nullable=True)
    gps_lat: Mapped[str | None] = mapped_column(String(35), nullable=True)
    gps_lng: Mapped[str | None] = mapped_column(String(35), nullable=True)
    facility_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    equipment_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    interface_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    rfo_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rfo_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    rfo_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    rfo_date_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rfo_date_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rfo_date_validated: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closing_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    external_protocols: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsEvidenceClassification(Base):
    """Classificação de Evidência / Foto / Evento de Timeline (RDO)."""

    __tablename__ = "tickets_evidence_classifications"
    __table_args__ = (
        Index("ix_tickets_evidence_classifications_workspace_id", "workspace_id"),
        Index("ix_tickets_evidence_classifications_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(24), nullable=False, default="#06064D")
    icon: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsTimelineEvent(Base):
    """Evento da Linha do Tempo de um Chamado, Acionamento ou Tarefa."""

    __tablename__ = "tickets_timeline_events"
    __table_args__ = (
        Index("ix_tickets_timeline_events_workspace_id", "workspace_id"),
        Index("ix_tickets_timeline_events_ticket_id", "ticket_id"),
        Index("ix_tickets_timeline_events_field_occur_id", "field_occur_id"),
        Index("ix_tickets_timeline_events_task_id", "task_id"),
        Index(
            "ix_tickets_timeline_events_ws_legacy",
            "workspace_id",
            "legacy_source",
            "legacy_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_items.id", ondelete="CASCADE"), nullable=True
    )
    field_occur_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_field_occurs.id", ondelete="CASCADE"), nullable=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_backoffice_tasks.id", ondelete="CASCADE"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="COMMENT"
    )  # CREATED | COMMENT | STATUS_CHANGE | DISPATCH_OCCUR | CREATE_TASK | MATERIAL_APPLIED
    author_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_classification_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_evidence_classifications.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_source: Mapped[str | None] = mapped_column(String(24), nullable=True)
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
        Index("ix_tickets_backoffice_tasks_ws_legacy_id", "workspace_id", "legacy_id"),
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
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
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
        Index("ix_tickets_field_occurs_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    access_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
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
    worker_allocations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    rfo_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsAppliedService(Base):
    """Serviço LPU / Mão de Obra aplicado em um Chamado (faturamento empresa & técnico)."""

    __tablename__ = "tickets_applied_services"
    __table_args__ = (
        Index("ix_tickets_applied_services_workspace_id", "workspace_id"),
        Index("ix_tickets_applied_services_ticket_id", "ticket_id"),
        Index("ix_tickets_applied_services_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tickets_items.id", ondelete="CASCADE"), nullable=False
    )
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_services.id", ondelete="SET NULL"), nullable=True
    )
    worker_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_workers.id", ondelete="SET NULL"), nullable=True
    )
    service_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    service_description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    company_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    worker_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    is_cable_launch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    add_worker: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsPop(Base):
    """POP Regional / Localidade vinculada a Depósito de Suprimentos (/app/tickets/pops)."""

    __tablename__ = "tickets_pops"
    __table_args__ = (
        Index("ix_tickets_pops_workspace_id", "workspace_id"),
        Index("ix_tickets_pops_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    region_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsPopEquipmentType(Base):
    """Tipo de Equipamento instalado em Ponto de POP (OLT, DWDM, Router, Switch, Retificadora)."""

    __tablename__ = "tickets_pop_equipment_types"
    __table_args__ = (
        Index("ix_tickets_pop_equipment_types_workspace_id", "workspace_id"),
        Index("ix_tickets_pop_equipment_types_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsPopPoint(Base):
    """Ponto de Presença (Estação / Site / Abrigo) com Infraestrutura Elétrica, DWDM e Endereço."""

    __tablename__ = "tickets_pop_points"
    __table_args__ = (
        Index("ix_tickets_pop_points_workspace_id", "workspace_id"),
        Index("ix_tickets_pop_points_pop_id", "pop_id"),
        Index("ix_tickets_pop_points_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    pop_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_pops.id", ondelete="SET NULL"), nullable=True
    )
    requester_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    owner_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    contact_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )

    code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(250), nullable=True)
    gps_lat: Mapped[str | None] = mapped_column(String(32), nullable=True)
    gps_lng: Mapped[str | None] = mapped_column(String(32), nullable=True)
    room: Mapped[str | None] = mapped_column(String(40), nullable=True)
    floor: Mapped[str | None] = mapped_column(String(80), nullable=True)
    address_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address_street: Mapped[str | None] = mapped_column(String(150), nullable=True)
    district: Mapped[str | None] = mapped_column(String(100), nullable=True)
    zip_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ibge_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    owner_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    backbone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    local_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    rack_responsible: Mapped[str | None] = mapped_column(String(60), nullable=True)
    keys_info: Mapped[str | None] = mapped_column(String(60), nullable=True)

    has_dwdm: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dwdm_tech: Mapped[str | None] = mapped_column(String(60), nullable=True)
    is_monitored: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rectifier_brand: Mapped[str | None] = mapped_column(String(60), nullable=True)
    rectifier_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rectifier_capacity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    battery_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    battery_capacity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    air_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    air_btus: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    contact_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    has_raman: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_combined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class TicketsPopEquipment(Base):
    """Equipamento de Rede / Host vinculado a um Ponto de POP."""

    __tablename__ = "tickets_pop_equipments"
    __table_args__ = (
        Index("ix_tickets_pop_equipments_workspace_id", "workspace_id"),
        Index("ix_tickets_pop_equipments_pop_point_id", "pop_point_id"),
        Index("ix_tickets_pop_equipments_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    pop_point_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tickets_pop_points.id", ondelete="CASCADE"), nullable=False
    )
    equipment_type_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tickets_pop_equipment_types.id", ondelete="SET NULL"), nullable=True
    )
    host_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tech_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
