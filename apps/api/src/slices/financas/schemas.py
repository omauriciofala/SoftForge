import uuid
from typing import Any

from pydantic import BaseModel, Field


class FinancasAccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    account_type: str = Field(
        default="checking"
    )  # cash | checking | credit_card | savings | investment | digital_wallet
    bank_code: str | None = None
    bank_name: str | None = None
    agency: str | None = None
    account_number: str | None = None
    pix_key: str | None = None
    credit_limit: float = 0.0
    closing_day: int | None = None
    due_day: int | None = None
    initial_balance: float = 0.0
    initial_balance_date: str | None = None
    color: str = "#06064D"
    is_default: bool = False
    status: bool = True
    observations: str | None = None


class FinancasAccountUpdate(BaseModel):
    name: str | None = None
    account_type: str | None = None
    bank_code: str | None = None
    bank_name: str | None = None
    agency: str | None = None
    account_number: str | None = None
    pix_key: str | None = None
    credit_limit: float | None = None
    closing_day: int | None = None
    due_day: int | None = None
    initial_balance: float | None = None
    initial_balance_date: str | None = None
    color: str | None = None
    is_default: bool | None = None
    status: bool | None = None
    observations: str | None = None


class FinancasAccountResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    account_type: str
    account_type_label: str
    bank_code: str | None = None
    bank_name: str | None = None
    agency: str | None = None
    account_number: str | None = None
    pix_key: str | None = None
    credit_limit: float = 0.0
    closing_day: int | None = None
    due_day: int | None = None
    initial_balance: float = 0.0
    initial_balance_date: str | None = None
    total_inflows: float = 0.0
    total_outflows: float = 0.0
    pending_inflows: float = 0.0
    pending_outflows: float = 0.0
    current_balance: float = 0.0
    projected_balance: float = 0.0
    available_limit: float = 0.0
    settlements_count: int = 0
    color: str = "#06064D"
    is_default: bool = False
    status: bool = True
    observations: str | None = None


class FinancasAccountsOverviewResponse(BaseModel):
    rows: list[FinancasAccountResponse]
    metrics: dict[str, Any]


class FinancasTransferRequest(BaseModel):
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount: float = Field(..., gt=0)
    transfer_date: str | None = None
    description: str | None = None


class FinancasDirectMovementRequest(BaseModel):
    direction: str = Field(default="out")  # in | out
    account_id: uuid.UUID
    amount: float = Field(..., gt=0)
    movement_date: str | None = None
    description: str = Field(..., min_length=1, max_length=220)
    category_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    party_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    document_number: str | None = None
    observations: str | None = None


class FinancasCategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=140)
    category_type: str = Field(default="expense")  # income | expense
    parent_id: uuid.UUID | None = None
    status: bool = True
    description: str | None = None


class FinancasCategoryUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    category_type: str | None = None
    parent_id: uuid.UUID | None = None
    status: bool | None = None
    description: str | None = None


class FinancasCategoryResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    category_type: str
    parent_id: uuid.UUID | None = None
    parent_name: str | None = None
    status: bool
    description: str | None = None
    entries_count: int = 0
    subcategories_count: int = 0
    total_amount: float = 0.0
    level: int = 1
    is_leaf: bool = True
    can_receive_entries: bool = True
    full_path: str = ""
    consolidated_entries_count: int = 0
    consolidated_total_amount: float = 0.0


class FinancasCostCenterCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=140)
    status: bool = True
    description: str | None = None


class FinancasCostCenterUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    status: bool | None = None
    description: str | None = None


class FinancasCostCenterResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    status: bool
    description: str | None = None
    entries_count: int = 0
    total_expenses: float = 0.0
    total_incomes: float = 0.0


class FinancasPartyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    trade_name: str | None = None
    person_type: str = "PJ"
    document: str | None = None
    is_supplier: bool = True
    is_customer: bool = False
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    uf: str | None = None
    enrich_cnpj: bool = True


class FinancasPartyResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    trade_name: str | None = None
    display_name: str
    person_type: str
    document: str | None = None
    is_supplier: bool
    is_customer: bool
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    uf: str | None = None
    status: bool
    source: str = "party"  # person | party
    person_id: uuid.UUID | None = None
    party_id: uuid.UUID | None = None


class FinancasTagCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    color: str = "#FC6714"
    status: bool = True


class FinancasTagResponse(BaseModel):
    id: uuid.UUID
    name: str
    color: str
    status: bool


class FinancasEntryAllocationInput(BaseModel):
    category_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    amount: float = Field(..., gt=0)
    percentage: float | None = Field(default=None, ge=0, le=100)
    observations: str | None = None


class FinancasEntryAllocationResponse(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID | None = None
    category_code: str | None = None
    category_name: str | None = None
    cost_center_id: uuid.UUID | None = None
    cost_center_code: str | None = None
    cost_center_name: str | None = None
    amount: float
    percentage: float | None = None
    observations: str | None = None


class FinancasEntryCreate(BaseModel):
    entry_type: str = "payable"  # payable | receivable
    description: str = Field(..., min_length=1, max_length=220)
    document_number: str | None = None
    party_id: uuid.UUID | None = None
    party_name: str | None = None
    party_document: str | None = None
    category_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    allocations: list[FinancasEntryAllocationInput] | None = None
    account_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    competence_date: str | None = None
    due_date: str
    original_amount: float = Field(..., gt=0)
    recurrence_type: str = "single"  # single | installment | recurring
    recurrence_frequency: str = "monthly"  # weekly | biweekly | monthly | yearly
    installment_total: int = 1
    installment_value_mode: str = "repeat"  # repeat | divide
    tag_ids: list[str] = Field(default_factory=list)
    observations: str | None = None
    settle_now: bool = False
    settlement_date: str | None = None


class FinancasEntryUpdate(BaseModel):
    description: str | None = None
    document_number: str | None = None
    party_id: uuid.UUID | None = None
    party_name: str | None = None
    party_document: str | None = None
    category_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    allocations: list[FinancasEntryAllocationInput] | None = None
    account_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    competence_date: str | None = None
    due_date: str | None = None
    original_amount: float | None = None
    tag_ids: list[str] | None = None
    observations: str | None = None


class FinancasSettlementCreate(BaseModel):
    account_id: uuid.UUID
    payment_method_id: uuid.UUID | None = None
    settlement_date: str | None = None
    principal_amount: float = Field(..., gt=0)
    interest_amount: float = 0.0
    discount_amount: float = 0.0
    fee_amount: float = Field(default=0.0, ge=0.0)
    document_ref: str | None = None
    observations: str | None = None


class FinancasSettlementUpdate(BaseModel):
    account_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    settlement_date: str | None = None
    principal_amount: float | None = Field(default=None, gt=0)
    interest_amount: float | None = Field(default=None, ge=0.0)
    discount_amount: float | None = Field(default=None, ge=0.0)
    fee_amount: float | None = Field(default=None, ge=0.0)
    document_ref: str | None = None
    observations: str | None = None


class FinancasEntryDetailResponse(BaseModel):
    entry: dict[str, Any]
    deps: dict[str, Any]


class FinancasEntriesListResponse(BaseModel):
    rows: list[dict[str, Any]]
    metrics: dict[str, Any]
    filters: dict[str, Any]
    deps: dict[str, Any]


class FinancasCashFlowResponse(BaseModel):
    rows: list[dict[str, Any]]
    daily_summary: list[dict[str, Any]]
    metrics: dict[str, Any]
    filters: dict[str, Any]
    deps: dict[str, Any]


class FinancasStatementResponse(BaseModel):
    rows: list[dict[str, Any]]
    metrics: dict[str, Any]
    filters: dict[str, Any]
    deps: dict[str, Any]


class FinancasSettlementsListResponse(BaseModel):
    rows: list[dict[str, Any]]
    metrics: dict[str, Any]
    filters: dict[str, Any]
    deps: dict[str, Any]


class FinancasPersonKpis(BaseModel):
    open_receivable: float = 0.0
    open_payable: float = 0.0
    overdue_count: int = 0
    overdue_amount: float = 0.0
    paid_total: float = 0.0
    total_count: int = 0


class FinancasPersonOverviewResponse(BaseModel):
    person_id: uuid.UUID
    party_id: uuid.UUID | None = None
    party_name: str | None = None
    kpis: FinancasPersonKpis
    entries: list[dict[str, Any]] = Field(default_factory=list)
    deps: dict[str, Any] = Field(default_factory=dict)


class FinancasPersonEntryCreate(BaseModel):
    entry_type: str = "receivable"  # payable | receivable
    description: str = Field(..., min_length=1, max_length=220)
    document_number: str | None = None
    category_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    allocations: list[FinancasEntryAllocationInput] | None = None
    account_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    competence_date: str | None = None
    due_date: str
    original_amount: float = Field(..., gt=0)
    recurrence_type: str = "single"  # single | installment | recurring
    recurrence_frequency: str = "monthly"  # weekly | biweekly | monthly | yearly
    installment_total: int = 1
    installment_value_mode: str = "repeat"  # repeat | divide
    tag_ids: list[str] = Field(default_factory=list)
    observations: str | None = None
    settle_now: bool = False
    settlement_date: str | None = None


class FinancasOverviewSideSummary(BaseModel):
    overdue: float = 0.0
    due_today: float = 0.0
    rest_of_month: float = 0.0
    overdue_count: int = 0
    due_today_count: int = 0
    rest_of_month_count: int = 0
    today_iso: str
    tomorrow_iso: str
    month_end_iso: str


class FinancasOverviewCashFlowPoint(BaseModel):
    date: str
    label: str
    inflows: float = 0.0
    outflows: float = 0.0
    balance: float = 0.0


class FinancasOverviewRevenuePoint(BaseModel):
    key: str
    label: str
    amount: float = 0.0


class FinancasOverviewResponse(BaseModel):
    generated_at: str
    receivable: FinancasOverviewSideSummary
    payable: FinancasOverviewSideSummary
    accounts_total_balance: float = 0.0
    accounts: list[FinancasAccountResponse] = Field(default_factory=list)
    cash_flow_window: str = "7d"
    cash_flow_regime: str = "all"
    cash_flow_points: list[FinancasOverviewCashFlowPoint] = Field(default_factory=list)
    revenue_window: str = "6m"
    revenue_points: list[FinancasOverviewRevenuePoint] = Field(default_factory=list)
