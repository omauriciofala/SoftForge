from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


# =========================================================================
# 1. Equipes (PessoasTeam)
# =========================================================================
class PessoasTeamBase(BaseModel):
    code: int | None = None
    name: str = Field(..., min_length=1, max_length=140)
    phone_whatsapp: str | None = Field(default=None, max_length=40)
    phone_telegram: str | None = Field(default=None, max_length=40)
    cnl: str | None = Field(default=None, max_length=10)
    is_active: bool = True
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class PessoasTeamCreate(PessoasTeamBase):
    pass


class PessoasTeamUpdate(BaseModel):
    code: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=140)
    phone_whatsapp: str | None = Field(default=None, max_length=40)
    phone_telegram: str | None = Field(default=None, max_length=40)
    cnl: str | None = Field(default=None, max_length=10)
    is_active: bool | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class PessoasTeamRead(PessoasTeamBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    workers_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 2. Técnicos / Colaboradores de Campo (PessoasWorker)
# =========================================================================
class PessoasWorkerBase(BaseModel):
    person_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    requester_exclusive_person_id: uuid.UUID | None = None
    code: int | None = None
    name: str = Field(..., min_length=1, max_length=120)
    cpf: str | None = Field(default=None, max_length=20)
    rg: str | None = Field(default=None, max_length=50)
    mother_name: str | None = Field(default=None, max_length=100)
    cnpj: str | None = Field(default=None, max_length=24)
    company_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    phone_group: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=120)
    pix: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=80)
    contract_type: int = 0
    has_ot: bool = False
    odometer_start: int | None = None
    balance_start_amount: float = 0.0
    balance_km_start_amount: float | None = None
    attendance_status: bool = False
    attendance_date: datetime | None = None
    day_off_status: bool = False
    day_off_return_date: date | None = None
    inter_journey_status: bool = False
    is_active: bool = True
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class PessoasWorkerCreate(PessoasWorkerBase):
    pass


class PessoasWorkerUpdate(BaseModel):
    person_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    requester_exclusive_person_id: uuid.UUID | None = None
    code: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    cpf: str | None = Field(default=None, max_length=20)
    rg: str | None = Field(default=None, max_length=50)
    mother_name: str | None = Field(default=None, max_length=100)
    cnpj: str | None = Field(default=None, max_length=24)
    company_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    phone_group: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=120)
    pix: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=80)
    contract_type: int | None = None
    has_ot: bool | None = None
    odometer_start: int | None = None
    balance_start_amount: float | None = None
    balance_km_start_amount: float | None = None
    attendance_status: bool | None = None
    attendance_date: datetime | None = None
    day_off_status: bool | None = None
    day_off_return_date: date | None = None
    inter_journey_status: bool | None = None
    is_active: bool | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)


class PessoasWorkerRead(PessoasWorkerBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    person_name: str | None = None
    team_name: str | None = None
    requester_exclusive_person_name: str | None = None
    attendances_count: int = 0
    invoices_pending_count: int = 0
    balance_current_amount: float = 0.0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 3. Ponto / Presença (PessoasWorkerAttendance)
# =========================================================================
class PessoasWorkerAttendanceCreate(BaseModel):
    worker_id: uuid.UUID
    checked_at: datetime | None = None
    external_date: datetime | None = None
    notes: str | None = None
    legacy_id: int | None = None


class PessoasWorkerAttendanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    worker_id: uuid.UUID
    worker_name: str | None = None
    checked_at: datetime
    external_date: datetime | None = None
    notes: str | None = None
    legacy_id: int | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 4. Tipos de Fatura / Lançamento (PessoasWorkerInvoiceType)
# =========================================================================
class PessoasWorkerInvoiceTypeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    operation_type: int = 1  # 1=crédito, 0 ou -1=débito
    is_active: bool = True
    legacy_id: int | None = None


class PessoasWorkerInvoiceTypeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    operation_type: int | None = None
    is_active: bool | None = None
    legacy_id: int | None = None


class PessoasWorkerInvoiceTypeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    operation_type: int
    is_active: bool
    legacy_id: int | None = None
    invoices_count: int = 0
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 5. Faturas / Lançamentos de Técnicos (PessoasWorkerInvoice)
# =========================================================================
class PessoasWorkerInvoiceCreate(BaseModel):
    worker_id: uuid.UUID
    invoice_type_id: uuid.UUID | None = None
    operation_id: int | None = None  # 1=crédito, 0=débito
    description: str | None = Field(default=None, max_length=300)
    amount: float = 0.0
    amount_km: float | None = None
    transaction_date: date | None = None
    reference_code: str | None = Field(default=None, max_length=80)
    paid_status: int = -1
    approval_status: int = 1
    approval_note: str | None = Field(default=None, max_length=300)
    legacy_id: int | None = None


class PessoasWorkerInvoiceUpdate(BaseModel):
    worker_id: uuid.UUID | None = None
    invoice_type_id: uuid.UUID | None = None
    operation_id: int | None = None
    description: str | None = Field(default=None, max_length=300)
    amount: float | None = None
    amount_km: float | None = None
    transaction_date: date | None = None
    reference_code: str | None = Field(default=None, max_length=80)
    paid_status: int | None = None
    approval_status: int | None = None
    approval_note: str | None = Field(default=None, max_length=300)
    legacy_id: int | None = None


class PessoasWorkerInvoiceApprovalAction(BaseModel):
    approval_status: int | None = None  # 1=Pendente, 2=Aprovado, 3=Reprovado, 4=Excluído
    approved: bool | None = None
    approval_note: str | None = Field(default=None, max_length=300)


class PessoasWorkerInvoicePayAction(BaseModel):
    paid_status: int = 1  # -1=Em aberto, 1=Pago
    reference_code: str | None = Field(default=None, max_length=80)


class PessoasWorkerInvoiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    worker_id: uuid.UUID
    worker_name: str | None = None
    invoice_type_id: uuid.UUID | None = None
    invoice_type_name: str | None = None
    operation_id: int
    description: str | None = None
    amount: float
    amount_km: float | None = None
    transaction_date: date
    reference_code: str | None = None
    paid_status: int
    paid_status_label: str = "Em aberto"
    approval_status: int
    approval_status_label: str = "Pendente"
    approval_date: datetime | None = None
    approval_note: str | None = None
    legacy_id: int | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 6. Bootstrap Consolidado de Equipes, Técnicos, Ponto e Faturas
# =========================================================================
class PessoasWorkerPersonOption(BaseModel):
    id: uuid.UUID
    name: str
    subtitle: str | None = None
    is_employee: bool = False
    is_outsourced: bool = False
    is_driver: bool = False
    is_requester: bool = False
    is_customer: bool = False


class PessoasWorkersKPIs(BaseModel):
    teams_total: int = 0
    workers_total: int = 0
    workers_active: int = 0
    workers_present_today: int = 0
    attendances_total: int = 0
    invoices_total: int = 0
    invoices_pending_count: int = 0
    invoices_approved_unpaid_amount: float = 0.0
    invoices_paid_amount: float = 0.0


class PessoasWorkersBootstrapResponse(BaseModel):
    kpis: PessoasWorkersKPIs = Field(default_factory=PessoasWorkersKPIs)
    teams: list[PessoasTeamRead]
    workers: list[PessoasWorkerRead]
    attendances: list[PessoasWorkerAttendanceRead]
    invoice_types: list[PessoasWorkerInvoiceTypeRead]
    invoices: list[PessoasWorkerInvoiceRead]
    persons: list[PessoasWorkerPersonOption]
    requesters: list[PessoasWorkerPersonOption] = Field(default_factory=list)
