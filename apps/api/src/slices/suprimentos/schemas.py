from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# =========================================================================
# 1. Unidades de Medida (/app/suprimentos/unidades)
# =========================================================================
class SuprimentosUnitCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    name: str = Field(..., min_length=2, max_length=120)
    allows_fraction: bool = False
    is_active: bool = True


class SuprimentosUnitUpdate(BaseModel):
    symbol: str | None = Field(default=None, min_length=1, max_length=20)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    allows_fraction: bool | None = None
    is_active: bool | None = None


class SuprimentosUnitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: int
    symbol: str
    name: str
    allows_fraction: bool
    is_active: bool
    materials_count: int = 0
    services_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 2. Departamentos / Setores (/app/suprimentos/departamentos)
# =========================================================================
class SuprimentosDepartmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    description: str | None = Field(default=None, max_length=280)
    is_active: bool = True


class SuprimentosDepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    description: str | None = Field(default=None, max_length=280)
    is_active: bool | None = None


class SuprimentosDepartmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: int
    name: str
    description: str | None = None
    is_active: bool
    materials_count: int = 0
    depots_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 3. Tipos de Movimentação (/app/suprimentos/tipos-movimentacao)
# =========================================================================
class SuprimentosOperationTypeCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    nature: str = Field(default="ENTRY", max_length=24)  # ENTRY | EXIT | TRANSFER | ADJUSTMENT
    requires_serial_validation: bool = True
    requires_document: bool = False
    is_active: bool = True
    description: str | None = Field(default=None, max_length=280)


class SuprimentosOperationTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    nature: str | None = Field(default=None, max_length=24)
    requires_serial_validation: bool | None = None
    requires_document: bool | None = None
    is_active: bool | None = None
    description: str | None = Field(default=None, max_length=280)


class SuprimentosOperationTypeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: int
    name: str
    nature: str
    requires_serial_validation: bool
    requires_document: bool
    is_system: bool
    is_active: bool
    description: str | None = None
    operations_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 3b. Tipos de Justificativa de Inventário (/sup/justificativas)
# =========================================================================
class SuprimentosJustificationTypeCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=280)
    is_default: bool = False
    is_active: bool = True


class SuprimentosJustificationTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=280)
    is_default: bool | None = None
    is_active: bool | None = None


class SuprimentosJustificationTypeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: int
    name: str
    description: str | None = None
    is_default: bool = False
    is_active: bool = True
    usages_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 4. Depósitos Físicos P1 -> P2 -> P3 (/app/suprimentos/depositos)
# =========================================================================
class SuprimentosDepotCreate(BaseModel):
    code: str | None = Field(default=None, max_length=40)
    name: str = Field(..., min_length=2, max_length=160)
    position_level: int = Field(default=3, ge=1, le=3)  # 1 Central | 2 Regional | 3 Físico
    parent_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    responsible_person_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    owner_type: str = Field(default="warehouse", max_length=24)
    zip_code: str | None = Field(default=None, max_length=20)
    street: str | None = Field(default=None, max_length=200)
    number: str | None = Field(default=None, max_length=40)
    complement: str | None = Field(default=None, max_length=120)
    neighborhood: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    reference: str | None = Field(default=None, max_length=160)
    gps_lat: str | None = Field(default=None, max_length=32)
    gps_lng: str | None = Field(default=None, max_length=32)
    ibge_code: str | None = Field(default=None, max_length=20)
    segments: list[str] = Field(default_factory=list)
    is_active: bool = True
    notes: str | None = None


class SuprimentosDepotUpdate(BaseModel):
    code: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, min_length=2, max_length=160)
    position_level: int | None = Field(default=None, ge=1, le=3)
    parent_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    responsible_person_id: uuid.UUID | None = None
    requester_person_id: uuid.UUID | None = None
    owner_type: str | None = Field(default=None, max_length=24)
    zip_code: str | None = Field(default=None, max_length=20)
    street: str | None = Field(default=None, max_length=200)
    number: str | None = Field(default=None, max_length=40)
    complement: str | None = Field(default=None, max_length=120)
    neighborhood: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    reference: str | None = Field(default=None, max_length=160)
    gps_lat: str | None = Field(default=None, max_length=32)
    gps_lng: str | None = Field(default=None, max_length=32)
    ibge_code: str | None = Field(default=None, max_length=20)
    segments: list[str] | None = None
    is_active: bool | None = None
    notes: str | None = None


class SuprimentosDepotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    position_level: int
    parent_id: uuid.UUID | None = None
    parent_name: str | None = None
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    responsible_person_id: uuid.UUID | None = None
    responsible_person_name: str | None = None
    requester_person_id: uuid.UUID | None = None
    requester_person_name: str | None = None
    owner_type: str
    zip_code: str | None = None
    street: str | None = None
    number: str | None = None
    complement: str | None = None
    neighborhood: str | None = None
    city: str | None = None
    state: str | None = None
    reference: str | None = None
    gps_lat: str | None = None
    gps_lng: str | None = None
    ibge_code: str | None = None
    segments: list[str] = Field(default_factory=list)
    is_active: bool
    notes: str | None = None
    children_count: int = 0
    total_balance_qty: float = 0.0
    serials_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 5. Catálogo de Materiais (/app/suprimentos/materiais)
# =========================================================================
class SuprimentosRequesterCodeItem(BaseModel):
    requester_person_id: uuid.UUID | None = None
    requester_name: str = ""
    code: str = ""


class SuprimentosMaterialCreate(BaseModel):
    code: str | None = Field(default=None, max_length=60)
    code_own: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=2, max_length=220)
    short_name: str | None = Field(default=None, max_length=120)
    legacy_name: str | None = Field(default=None, max_length=220)
    unit_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    has_serial_number: bool = False
    has_batch_number: bool = False
    app_control_enabled: bool = True
    is_blocked: bool = False
    min_stock: float = 0.0
    unit_cost: float = 0.0
    requester_codes: list[SuprimentosRequesterCodeItem] = Field(default_factory=list)
    notes: str | None = None


class SuprimentosMaterialUpdate(BaseModel):
    code: str | None = Field(default=None, max_length=60)
    code_own: str | None = Field(default=None, max_length=60)
    name: str | None = Field(default=None, min_length=2, max_length=220)
    short_name: str | None = Field(default=None, max_length=120)
    legacy_name: str | None = Field(default=None, max_length=220)
    unit_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    has_serial_number: bool | None = None
    has_batch_number: bool | None = None
    app_control_enabled: bool | None = None
    is_blocked: bool | None = None
    min_stock: float | None = None
    unit_cost: float | None = None
    requester_codes: list[SuprimentosRequesterCodeItem] | None = None
    notes: str | None = None


class SuprimentosMaterialRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    code_own: str | None = None
    name: str
    short_name: str | None = None
    legacy_name: str | None = None
    unit_id: uuid.UUID | None = None
    unit_symbol: str = "UN"
    unit_name: str = "Unidade"
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    has_serial_number: bool
    has_batch_number: bool
    app_control_enabled: bool
    is_blocked: bool
    min_stock: float
    unit_cost: float
    requester_codes: list[dict[str, Any]] = Field(default_factory=list)
    notes: str | None = None
    total_entries: float = 0.0
    total_exits: float = 0.0
    total_balance: float = 0.0
    applied_ram_qty: float = 0.0
    serials_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 6. Catálogo de Serviços (/app/suprimentos/servicos & LPU)
# =========================================================================
class SuprimentosServiceCreate(BaseModel):
    code: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=2, max_length=220)
    short_name: str | None = Field(default=None, max_length=120)
    detail: str | None = None
    unit_id: uuid.UUID | None = None
    unit_label: str | None = Field(default=None, max_length=20)
    department_id: uuid.UUID | None = None
    lpu_type_id: int = 1
    unit_price: float = 0.0
    target_percent: float = 50.0
    worker_price: float | None = None
    requester_person_id: uuid.UUID | None = None
    tax_code: str | None = Field(default=None, max_length=40)
    is_active: bool = True
    notes: str | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class SuprimentosServiceUpdate(BaseModel):
    code: str | None = Field(default=None, max_length=60)
    name: str | None = Field(default=None, min_length=2, max_length=220)
    short_name: str | None = Field(default=None, max_length=120)
    detail: str | None = None
    unit_id: uuid.UUID | None = None
    unit_label: str | None = Field(default=None, max_length=20)
    department_id: uuid.UUID | None = None
    lpu_type_id: int | None = None
    unit_price: float | None = None
    target_percent: float | None = None
    worker_price: float | None = None
    requester_person_id: uuid.UUID | None = None
    tax_code: str | None = Field(default=None, max_length=40)
    is_active: bool | None = None
    notes: str | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class SuprimentosServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    short_name: str | None = None
    detail: str | None = None
    unit_id: uuid.UUID | None = None
    unit_label: str | None = None
    unit_symbol: str = "SV"
    unit_name: str = "Serviço"
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    lpu_type_id: int = 1
    unit_price: float
    target_percent: float = 50.0
    worker_price: float | None = None
    requester_person_id: uuid.UUID | None = None
    requester_person_name: str | None = None
    tax_code: str | None = None
    is_active: bool
    notes: str | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 7. Saldos de Estoque (/app/suprimentos/saldos)
# =========================================================================
class SuprimentosDepotBalanceItem(BaseModel):
    depot_id: uuid.UUID
    depot_code: str
    depot_name: str
    entries_qty: float
    exits_qty: float
    balance_qty: float
    applied_ram_qty: float


class SuprimentosBalanceRowRead(BaseModel):
    material_id: uuid.UUID
    code: str
    code_own: str | None = None
    name: str
    short_name: str | None = None
    unit_symbol: str = "UN"
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    has_serial_number: bool = False
    is_blocked: bool = False
    min_stock: float = 0.0
    unit_cost: float = 0.0
    total_entries: float = 0.0
    total_exits: float = 0.0
    total_balance: float = 0.0
    applied_ram_qty: float = 0.0
    depot_breakdown: list[SuprimentosDepotBalanceItem] = Field(default_factory=list)


# =========================================================================
# 8. Movimentações de Estoque (/app/suprimentos/movimentacoes)
# =========================================================================
class SuprimentosOperationItemInput(BaseModel):
    material_id: uuid.UUID
    quantity: float = Field(default=1.0, gt=0)
    unit_cost: float = 0.0
    batch_number: str | None = Field(default=None, max_length=80)
    serial_numbers: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=280)


class SuprimentosOperationCreate(BaseModel):
    nature: str = Field(default="ENTRY", max_length=24)  # ENTRY | EXIT | TRANSFER | ADJUSTMENT
    operation_type_id: uuid.UUID | None = None
    source_depot_id: uuid.UUID | None = None
    target_depot_id: uuid.UUID | None = None
    person_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    document_number: str | None = Field(default=None, max_length=80)
    nf_number: str | None = Field(default=None, max_length=40)
    nf_date: date | None = None
    ptr_number: str | None = Field(default=None, max_length=40)
    int_number: str | None = Field(default=None, max_length=50)
    protocol_atrix: str | None = Field(default=None, max_length=40)
    receipt_date: date | None = None
    driver_person_id: uuid.UUID | None = None
    driver_description: str | None = Field(default=None, max_length=120)
    receiver_person_id: uuid.UUID | None = None
    receiver_description: str | None = Field(default=None, max_length=120)
    operation_date: date | None = None
    notes: str | None = None
    items: list[SuprimentosOperationItemInput] = Field(default_factory=list)


class SuprimentosOperationItemRead(BaseModel):
    id: uuid.UUID
    material_id: uuid.UUID
    material_code: str
    material_name: str
    unit_symbol: str = "UN"
    has_serial_number: bool = False
    quantity: float
    unit_cost: float
    batch_number: str | None = None
    serial_numbers: list[str] = Field(default_factory=list)
    notes: str | None = None


class SuprimentosOperationRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    nature: str
    operation_type_id: uuid.UUID | None = None
    operation_type_name: str | None = None
    source_depot_id: uuid.UUID | None = None
    source_depot_name: str | None = None
    target_depot_id: uuid.UUID | None = None
    target_depot_name: str | None = None
    person_id: uuid.UUID | None = None
    person_name: str | None = None
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    document_number: str | None = None
    nf_number: str | None = None
    nf_date: date | None = None
    ptr_number: str | None = None
    int_number: str | None = None
    protocol_atrix: str | None = None
    receipt_date: date | None = None
    driver_person_id: uuid.UUID | None = None
    driver_person_name: str | None = None
    driver_description: str | None = None
    receiver_person_id: uuid.UUID | None = None
    receiver_person_name: str | None = None
    receiver_description: str | None = None
    operation_date: date
    status: str
    total_items: int
    total_quantity: float
    total_cost: float
    notes: str | None = None
    created_by_name: str | None = None
    items: list[SuprimentosOperationItemRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 9. Estoque Serializado (/app/suprimentos/seriais)
# =========================================================================
class SuprimentosSerialCreate(BaseModel):
    material_id: uuid.UUID
    depot_id: uuid.UUID | None = None
    serial_number: str = Field(..., min_length=1, max_length=120)
    mac_address: str | None = Field(default=None, max_length=60)
    batch_number: str | None = Field(default=None, max_length=80)
    status: str = Field(default="AVAILABLE", max_length=32)
    holder_person_id: uuid.UUID | None = None
    work_order_ref: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=280)


class SuprimentosSerialUpdate(BaseModel):
    depot_id: uuid.UUID | None = None
    serial_number: str | None = Field(default=None, min_length=1, max_length=120)
    mac_address: str | None = Field(default=None, max_length=60)
    batch_number: str | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, max_length=32)
    holder_person_id: uuid.UUID | None = None
    work_order_ref: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=280)


class SuprimentosSerialRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    material_id: uuid.UUID
    material_code: str
    material_name: str
    depot_id: uuid.UUID | None = None
    depot_name: str | None = None
    serial_number: str
    mac_address: str | None = None
    batch_number: str | None = None
    status: str
    last_operation_id: uuid.UUID | None = None
    last_operation_protocol: str | None = None
    holder_person_id: uuid.UUID | None = None
    holder_person_name: str | None = None
    work_order_ref: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 10. Inventário de Depósitos (/app/suprimentos/inventario)
# =========================================================================
class SuprimentosInventoryItemInput(BaseModel):
    material_id: uuid.UUID
    counted_qty: float = 0.0
    counted_serials: list[str] = Field(default_factory=list)
    notes: str | None = None


class SuprimentosInventoryRequesterBalanceItemInput(BaseModel):
    material_id: uuid.UUID
    requester_qty: float = 0.0
    notes: str | None = None


class SuprimentosInventoryJustificationLine(BaseModel):
    id: str | None = None
    serial_number: str = ""
    quantity: float = Field(default=1.0, ge=0.0)
    protocol: str = ""
    work_order_ref: str = ""
    occurrence_type: str = ""
    notes: str = ""


class SuprimentosInventoryJustificationItemInput(BaseModel):
    material_id: uuid.UUID
    justifications: list[SuprimentosInventoryJustificationLine] = Field(default_factory=list)


class SuprimentosInventoryCreate(BaseModel):
    depot_id: uuid.UUID
    responsible_person_id: uuid.UUID | None = None
    inventory_date: date | None = None
    is_unified: bool = False
    notes: str | None = None


class SuprimentosInventoryUpdateCount(BaseModel):
    items: list[SuprimentosInventoryItemInput] = Field(default_factory=list)
    close_and_adjust: bool = False
    notes: str | None = None


class SuprimentosInventoryUpdateRequesterBalance(BaseModel):
    items: list[SuprimentosInventoryRequesterBalanceItemInput] = Field(default_factory=list)
    notes: str | None = None


class SuprimentosInventoryUpdateJustifications(BaseModel):
    items: list[SuprimentosInventoryJustificationItemInput] = Field(default_factory=list)
    notes: str | None = None


class SuprimentosInventoryRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    depot_id: uuid.UUID
    depot_code: str
    depot_name: str
    requester_person_id: uuid.UUID | None = None
    requester_person_name: str | None = None
    responsible_person_id: uuid.UUID | None = None
    responsible_person_name: str | None = None
    inventory_date: date
    closed_at: datetime | None = None
    status: str
    is_unified: bool
    material_total: int
    material_counted: int
    divergent_items: int
    serial_total: int
    serial_counted: int
    divergent_serials: int
    items_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 11. Auditoria de Baixas RFO & Aplicações no App (/auditoria-rfo & /aplicacoes)
# =========================================================================
class SuprimentosRfoCheckFollowupCreate(BaseModel):
    description: str = Field(..., min_length=1)
    author_name: str | None = Field(default=None, max_length=120)
    followup_date: datetime | None = None


class SuprimentosRfoCheckFollowupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    rfo_check_id: uuid.UUID
    description: str
    author_name: str | None = None
    followup_date: datetime
    legacy_id: int | None = None
    created_at: datetime
    updated_at: datetime


class SuprimentosRfoCheckCreate(BaseModel):
    work_order_ref: str = Field(..., min_length=1, max_length=80)
    material_id: uuid.UUID
    depot_id: uuid.UUID | None = None
    technician_person_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    serial_number: str | None = Field(default=None, max_length=120)
    quantity_received: float = 0.0
    quantity_applied: float = 1.0
    quantity_reconciled: float = 0.0
    situation: str = Field(default="APPLIED", max_length=24)
    source_type: str = Field(default="MANUAL", max_length=24)
    check_date: date | None = None
    docnum: str | None = Field(default=None, max_length=60)
    discharged_at: datetime | None = None
    notes: str | None = None


class SuprimentosRfoCheckUpdate(BaseModel):
    work_order_ref: str | None = Field(default=None, max_length=80)
    depot_id: uuid.UUID | None = None
    technician_person_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    serial_number: str | None = Field(default=None, max_length=120)
    quantity_received: float | None = None
    quantity_applied: float | None = None
    quantity_reconciled: float | None = None
    situation: str | None = Field(default=None, max_length=24)
    docnum: str | None = Field(default=None, max_length=60)
    discharged_at: datetime | None = None
    notes: str | None = None


class SuprimentosRfoCheckRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    protocol: str
    work_order_ref: str
    material_id: uuid.UUID
    material_code: str
    material_name: str
    unit_symbol: str = "UN"
    depot_id: uuid.UUID | None = None
    depot_name: str | None = None
    technician_person_id: uuid.UUID | None = None
    technician_person_name: str | None = None
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    serial_number: str | None = None
    quantity_received: float
    quantity_applied: float
    quantity_reconciled: float
    situation: str
    source_type: str
    check_date: date
    docnum: str | None = None
    discharged_at: datetime | None = None
    notes: str | None = None
    followups_count: int = 0
    followups: list[SuprimentosRfoCheckFollowupRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 12. Bootstrap / Visão Consolidada do App Suprimentos
# =========================================================================
class SuprimentosPersonOption(BaseModel):
    id: uuid.UUID
    code: int
    name: str
    person_type: str
    is_supplier: bool = False
    is_employee: bool = False
    is_requester: bool = False


class SuprimentosRefOption(BaseModel):
    id: uuid.UUID
    name: str
    subtitle: str | None = None
    is_customer: bool = False
    is_requester: bool = False


class SuprimentosOverviewKPIs(BaseModel):
    total_materials: int = 0
    total_services: int = 0
    total_entries: float = 0.0
    total_exits: float = 0.0
    total_balance: float = 0.0
    negative_balance_count: int = 0
    depots_p1_count: int = 0
    depots_p2_count: int = 0
    depots_p3_count: int = 0
    operations_count: int = 0
    serials_available_count: int = 0
    serials_applied_count: int = 0
    serials_defective_count: int = 0
    inventories_open_count: int = 0
    inventories_divergent_count: int = 0
    rfo_total_received: float = 0.0
    rfo_total_applied: float = 0.0
    rfo_total_reconciled: float = 0.0
    rfo_pending_count: int = 0


class SuprimentosBootstrapResponse(BaseModel):
    kpis: SuprimentosOverviewKPIs
    units: list[SuprimentosUnitRead]
    departments: list[SuprimentosDepartmentRead]
    operation_types: list[SuprimentosOperationTypeRead]
    justification_types: list[SuprimentosJustificationTypeRead] = Field(default_factory=list)
    depots: list[SuprimentosDepotRead]
    materials: list[SuprimentosMaterialRead]
    services: list[SuprimentosServiceRead]
    balances: list[SuprimentosBalanceRowRead]
    operations: list[SuprimentosOperationRead]
    serials: list[SuprimentosSerialRead]
    inventories: list[SuprimentosInventoryRead]
    rfo_checks: list[SuprimentosRfoCheckRead]
    persons: list[SuprimentosPersonOption]
    requesters: list[SuprimentosRefOption] = Field(default_factory=list)
