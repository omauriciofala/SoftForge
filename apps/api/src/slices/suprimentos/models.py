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


class SuprimentosUnit(Base):
    """Unidade de Medida (ex.: UN, M, CX, RL, KG, KIT, PCT, SV)."""

    __tablename__ = "suprimentos_units"
    __table_args__ = (
        Index("ix_suprimentos_units_workspace_id", "workspace_id"),
        Index("ix_suprimentos_units_ws_symbol", "workspace_id", "symbol"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    allows_fraction: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosDepartment(Base):
    """Departamento / Setor de Estoque e Aplicações."""

    __tablename__ = "suprimentos_departments"
    __table_args__ = (Index("ix_suprimentos_departments_workspace_id", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosOperationType(Base):
    """Tipo de Movimentação (Natureza: ENTRY, EXIT, TRANSFER, ADJUSTMENT)."""

    __tablename__ = "suprimentos_operation_types"
    __table_args__ = (
        Index("ix_suprimentos_operation_types_workspace_id", "workspace_id"),
        Index("ix_suprimentos_operation_types_ws_nature", "workspace_id", "nature"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    nature: Mapped[str] = mapped_column(String(24), nullable=False, default="ENTRY")
    requires_serial_validation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    requires_document: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosJustificationType(Base):
    """Tipo de Justificativa de Faltas do Inventário (/sup/justificativas)."""

    __tablename__ = "suprimentos_justification_types"
    __table_args__ = (
        Index("ix_suprimentos_justification_types_workspace_id", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(280), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosDepot(Base):
    """Árvore de Depósitos: P1 - Solicitante -> P2 - Regional -> P3 - Local Físico."""

    __tablename__ = "suprimentos_depots"
    __table_args__ = (
        Index("ix_suprimentos_depots_workspace_id", "workspace_id"),
        Index("ix_suprimentos_depots_ws_position", "workspace_id", "position_level"),
        Index("ix_suprimentos_depots_parent_id", "parent_id"),
        Index("ix_suprimentos_depots_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, default="DEP-01")
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    position_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)  # 1, 2 ou 3
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_departments.id", ondelete="SET NULL"), nullable=True
    )
    responsible_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    requester_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    owner_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="warehouse"
    )  # warehouse | worker | pop

    # Endereço Físico (integrado com BrasilAPI CEP)
    zip_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    street: Mapped[str | None] = mapped_column(String(200), nullable=True)
    number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    complement: Mapped[str | None] = mapped_column(String(120), nullable=True)
    neighborhood: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    gps_lat: Mapped[str | None] = mapped_column(String(32), nullable=True)
    gps_lng: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ibge_code: Mapped[str | None] = mapped_column(String(20), nullable=True)

    segments: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosMaterial(Base):
    """Catálogo de Materiais (SKUs, controle de serial/lote, códigos de solicitante e controle no App)."""

    __tablename__ = "suprimentos_materials"
    __table_args__ = (
        Index("ix_suprimentos_materials_workspace_id", "workspace_id"),
        Index("ix_suprimentos_materials_ws_code", "workspace_id", "code"),
        Index("ix_suprimentos_materials_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    code_own: Mapped[str | None] = mapped_column(String(60), nullable=True)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    legacy_name: Mapped[str | None] = mapped_column(String(220), nullable=True)

    unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_units.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_departments.id", ondelete="SET NULL"), nullable=True
    )

    has_serial_number: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_batch_number: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    app_control_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    min_stock: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unit_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    requester_codes: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosServiceItem(Base):
    """Catálogo de Serviços Técnicos e Operacionais (LPU)."""

    __tablename__ = "suprimentos_services"
    __table_args__ = (
        Index("ix_suprimentos_services_workspace_id", "workspace_id"),
        Index("ix_suprimentos_services_ws_code", "workspace_id", "code"),
        Index("ix_suprimentos_services_requester_person_id", "requester_person_id"),
        Index("ix_suprimentos_services_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_units.id", ondelete="SET NULL"), nullable=True
    )
    unit_label: Mapped[str | None] = mapped_column(String(20), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_departments.id", ondelete="SET NULL"), nullable=True
    )
    lpu_type_id: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    target_percent: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    worker_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    requester_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    tax_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosBalance(Base):
    """Saldo consolidado de Material por Depósito Físico."""

    __tablename__ = "suprimentos_balances"
    __table_args__ = (
        Index("ix_suprimentos_balances_workspace_id", "workspace_id"),
        Index(
            "ix_suprimentos_balances_ws_mat_dep",
            "workspace_id",
            "material_id",
            "depot_id",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    material_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_materials.id", ondelete="CASCADE"), nullable=False
    )
    depot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="CASCADE"), nullable=False
    )
    entries_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    exits_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    balance_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    applied_ram_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosOperation(Base):
    """Movimentação de Estoque (Cabeçalho: Entrada, Saída, Transferência ou Ajuste)."""

    __tablename__ = "suprimentos_operations"
    __table_args__ = (
        Index("ix_suprimentos_operations_workspace_id", "workspace_id"),
        Index("ix_suprimentos_operations_ws_nature", "workspace_id", "nature"),
        Index("ix_suprimentos_operations_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    nature: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ENTRY"
    )  # ENTRY | EXIT | TRANSFER | ADJUSTMENT
    operation_type_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_operation_types.id", ondelete="SET NULL"), nullable=True
    )
    source_depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    target_depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_departments.id", ondelete="SET NULL"), nullable=True
    )
    document_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    nf_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    nf_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ptr_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    int_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    protocol_atrix: Mapped[str | None] = mapped_column(String(40), nullable=True)
    receipt_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    driver_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    driver_description: Mapped[str | None] = mapped_column(String(120), nullable=True)
    receiver_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    receiver_description: Mapped[str | None] = mapped_column(String(120), nullable=True)
    operation_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="COMPLETED"
    )  # COMPLETED | PENDING_SERIALS | CANCELLED
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosOperationItem(Base):
    """Item pertencente a uma Movimentação de Estoque."""

    __tablename__ = "suprimentos_operation_items"
    __table_args__ = (
        Index("ix_suprimentos_operation_items_workspace_id", "workspace_id"),
        Index("ix_suprimentos_operation_items_operation_id", "operation_id"),
        Index("ix_suprimentos_operation_items_material_id", "material_id"),
        Index("ix_suprimentos_operation_items_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    operation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_operations.id", ondelete="CASCADE"), nullable=False
    )
    material_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_materials.id", ondelete="CASCADE"), nullable=False
    )
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    unit_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    serial_numbers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(String(280), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosSerial(Base):
    """Unidade de Estoque Serializado (Número de Série / MAC / Patrimônio)."""

    __tablename__ = "suprimentos_serials"
    __table_args__ = (
        Index("ix_suprimentos_serials_workspace_id", "workspace_id"),
        Index("ix_suprimentos_serials_ws_serial", "workspace_id", "serial_number"),
        Index("ix_suprimentos_serials_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    material_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_materials.id", ondelete="CASCADE"), nullable=False
    )
    depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    serial_number: Mapped[str] = mapped_column(String(120), nullable=False)
    mac_address: Mapped[str | None] = mapped_column(String(60), nullable=True)
    batch_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="AVAILABLE"
    )  # AVAILABLE | IN_TRANSIT | APPLIED_FIELD | APPLIED_RAM | DEFECTIVE | DISCARDED
    last_operation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_operations.id", ondelete="SET NULL"), nullable=True
    )
    holder_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    work_order_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(280), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosInventory(Base):
    """Inventário / Balanço de Depósito Físico."""

    __tablename__ = "suprimentos_inventories"
    __table_args__ = (Index("ix_suprimentos_inventories_workspace_id", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    depot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="CASCADE"), nullable=False
    )
    responsible_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    inventory_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="IN_PROGRESS"
    )  # IN_PROGRESS | CLOSED
    is_unified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    material_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    material_counted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    divergent_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    serial_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    serial_counted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    divergent_serials: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    items_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosRfoCheck(Base):
    """Auditoria de Baixas em Campo / RFO e Controle de Aplicações no App."""

    __tablename__ = "suprimentos_rfo_checks"
    __table_args__ = (
        Index("ix_suprimentos_rfo_checks_workspace_id", "workspace_id"),
        Index("ix_suprimentos_rfo_checks_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(40), nullable=False)
    work_order_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    material_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_materials.id", ondelete="CASCADE"), nullable=False
    )
    depot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_depots.id", ondelete="SET NULL"), nullable=True
    )
    technician_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("pessoas_persons.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suprimentos_departments.id", ondelete="SET NULL"), nullable=True
    )
    serial_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    quantity_received: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quantity_applied: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    quantity_reconciled: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    situation: Mapped[str] = mapped_column(
        String(24), nullable=False, default="APPLIED"
    )  # RECEIVED | APPLIED | RECONCILED | VERIFIED | PENDING
    source_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="MANUAL"
    )  # MANUAL | UPLOAD | APP
    check_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    docnum: Mapped[str | None] = mapped_column(String(60), nullable=True)
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_ticket_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuprimentosRfoCheckFollowup(Base):
    """Acompanhamento / Follow-up de Auditoria RFO em Campo."""

    __tablename__ = "suprimentos_rfo_check_followups"
    __table_args__ = (
        Index("ix_suprimentos_rfo_check_followups_workspace_id", "workspace_id"),
        Index("ix_suprimentos_rfo_check_followups_rfo_check_id", "rfo_check_id"),
        Index("ix_suprimentos_rfo_check_followups_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    rfo_check_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suprimentos_rfo_checks.id", ondelete="CASCADE"), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    followup_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
