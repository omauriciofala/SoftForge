from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from src.slices.workspaces.models import WorkspaceRole

CarrozStoreStatus = Literal["active", "suspended"]
CarrozVehicleStatus = Literal["preparation", "available", "reserved", "sold"]
CarrozVehicleType = Literal["carros", "motos", "caminhoes"]
CarrozCostCategory = Literal["acquisition", "preparation", "documentation", "other"]
CarrozLeadSource = Literal["marketplace", "storefront", "manual"]
CarrozLeadStage = Literal["new", "contacted", "negotiation", "won", "lost"]
CarrozProposalStatus = Literal["pending", "accepted", "rejected", "expired"]
ExternalSyncStatus = Literal["pending", "queued", "running", "synced", "blocked_waf", "error"]
ExternalAgentProfile = Literal["agy", "claude", "codex", "opencode", "hermes"]
OlxSellerFilter = Literal["private", "all", "professional"]
VehicleOriginFilter = Literal["all", "own", "external"]
CatalogSyncDiffWindow = Literal["last_sync", "24h", "7d", "30d"]
CatalogSyncDiffEventType = Literal["added", "price_changed", "removed_sold"]
CatalogSyncDiffEventFilter = Literal["all", "added", "price_changed", "removed_sold"]


def _clean_opt(val: str | None) -> str | None:
    if val is None:
        return None
    s = val.strip()
    return s or None


# ---------------------------------------------------------------------------
# Loja (Store)
# ---------------------------------------------------------------------------


class CarrozStoreUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    cnpj: str | None = Field(default=None, max_length=20)
    whatsapp: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    logo_file_id: uuid.UUID | None = None
    is_marketplace_visible: bool | None = None

    @field_validator("cnpj", "whatsapp", "phone", "email", "city", "state", "address", "description")
    @classmethod
    def clean_strings(cls, val: str | None) -> str | None:
        return _clean_opt(val)


class CarrozStoreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    cnpj: str | None = None
    whatsapp: str | None = None
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    description: str | None = None
    logo_file_id: uuid.UUID | None = None
    logo_url: str | None = None
    status: str
    suspended_reason: str | None = None
    is_marketplace_visible: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Fotos do Veículo
# ---------------------------------------------------------------------------


class CarrozVehiclePhotoAttachRequest(BaseModel):
    stored_file_id: uuid.UUID
    is_cover: bool = False
    sort_order: int = 0


class CarrozVehiclePhotoUpdate(BaseModel):
    is_cover: bool | None = None
    sort_order: int | None = Field(default=None, ge=0)


class CarrozVehiclePhotoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vehicle_id: uuid.UUID
    stored_file_id: uuid.UUID
    sort_order: int
    is_cover: bool
    url: str
    public_url: str | None = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Custos do Veículo
# ---------------------------------------------------------------------------


class CarrozVehicleCostCreate(BaseModel):
    category: CarrozCostCategory = "preparation"
    description: str = Field(min_length=2, max_length=200)
    amount_cents: int = Field(ge=0)
    incurred_at: date | None = None
    supplier_pessoa_id: uuid.UUID | None = None


class CarrozVehicleCostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    vehicle_id: uuid.UUID
    category: str
    description: str
    amount_cents: int
    incurred_at: date
    supplier_pessoa_id: uuid.UUID | None = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Vitrines Externas (Privado — Modo Intermediador / Agêntico)
# ---------------------------------------------------------------------------


class CarrozExternalSourceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str | None = None
    whatsapp: str | None = None
    phone: str | None = None
    city: str | None = None
    state: str | None = None
    source_url: str
    feed_url: str | None = None
    platform_hint: str
    is_own_stock: bool = False
    olx_seller_filter: str | None = None


class CarrozExternalSourceCreate(BaseModel):
    source_url: str = Field(min_length=4, max_length=500)
    feed_url: str | None = Field(default=None, max_length=1000)
    platform_hint: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, max_length=160)
    whatsapp: str | None = Field(default=None, max_length=40)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=255)
    instagram_url: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=5000)
    is_own_stock: bool = False
    olx_seller_filter: OlxSellerFilter | None = None
    auto_sync_daily: bool = False
    agent_profile: ExternalAgentProfile = "agy"
    dispatch_now: bool = True

    @field_validator(
        "feed_url",
        "platform_hint",
        "name",
        "whatsapp",
        "phone",
        "email",
        "city",
        "state",
        "address",
        "instagram_url",
        "notes",
    )
    @classmethod
    def clean_ext_strings(cls, val: str | None) -> str | None:
        return _clean_opt(val)


class CarrozExternalSourceBatchCreate(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)
    agent_profile: ExternalAgentProfile = "agy"
    is_own_stock: bool = False
    auto_sync_daily: bool = False
    dispatch_now: bool = True


class CarrozExternalSourceUpdate(BaseModel):
    feed_url: str | None = Field(default=None, max_length=1000)
    name: str | None = Field(default=None, max_length=160)
    whatsapp: str | None = Field(default=None, max_length=40)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=255)
    instagram_url: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=5000)
    platform_hint: str | None = Field(default=None, max_length=40)
    sync_status: ExternalSyncStatus | None = None
    sync_error: str | None = Field(default=None, max_length=5000)
    is_own_stock: bool | None = None
    olx_seller_filter: OlxSellerFilter | None = None
    auto_sync_daily: bool | None = None
    agent_profile: ExternalAgentProfile | None = None

    @field_validator(
        "feed_url",
        "name",
        "whatsapp",
        "phone",
        "email",
        "city",
        "state",
        "address",
        "instagram_url",
        "notes",
        "platform_hint",
        "sync_error",
    )
    @classmethod
    def clean_ext_opt_strings(cls, val: str | None) -> str | None:
        return _clean_opt(val)


class CarrozExternalSourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    store_id: uuid.UUID
    source_url: str
    feed_url: str | None = None
    platform_hint: str
    name: str | None = None
    whatsapp: str | None = None
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    instagram_url: str | None = None
    notes: str | None = None
    sync_status: str
    sync_error: str | None = None
    last_synced_at: datetime | None = None
    previous_synced_at: datetime | None = None
    last_sync_run_id: uuid.UUID | None = None
    vehicles_count: int = 0
    is_own_stock: bool = False
    olx_seller_filter: str | None = None
    auto_sync_daily: bool = False
    agent_profile: str = "agy"
    last_dev_task_id: uuid.UUID | None = None
    last_dev_task_code: str | None = None
    last_dev_task_status: str | None = None
    sync_engine: str | None = None
    sync_started_at: datetime | None = None
    sync_heartbeat_at: datetime | None = None
    sync_stage: str | None = None
    sync_progress_current: int | None = None
    sync_progress_total: int | None = None
    queue_position: int | None = None
    active_blocking_task_code: str | None = None
    created_at: datetime
    updated_at: datetime


class CarrozExternalSourceBatchResponse(BaseModel):
    created: list[CarrozExternalSourceResponse]
    skipped_urls: list[str]
    dispatched_task_codes: list[str]


class CarrozExternalSyncDispatchRequest(BaseModel):
    agent_profile: ExternalAgentProfile | None = None
    prefer_agent: bool = False


class CarrozExternalSyncDispatchResponse(BaseModel):
    source: CarrozExternalSourceResponse
    dev_task_id: uuid.UUID | None = None
    dev_task_code: str | None = None
    dispatch_status: str
    sync_engine: str | None = None
    already_active: bool = False
    vehicles_processed: int | None = None
    marked_sold: int | None = None
    photos_added: int | None = None
    filtered_professional: int | None = None
    filtered_out_of_region: int | None = None
    filtered_duplicates: int | None = None
    olx_suppressed: int | None = None
    message: str | None = None


class CarrozExternalSyncCancelResponse(BaseModel):
    source: CarrozExternalSourceResponse
    cancelled_dev_task_code: str | None = None
    message: str


class CarrozAssistedImportRequest(BaseModel):
    raw_content: str | None = Field(default=None, max_length=5_000_000)
    raw_contents: list[str] | None = Field(default=None, max_length=25)
    agent_profile: ExternalAgentProfile | None = None
    prefer_agent: bool = False

    @model_validator(mode="after")
    def validate_assisted_payload(self) -> CarrozAssistedImportRequest:
        blocks: list[str] = []
        if self.raw_contents:
            for item in self.raw_contents:
                if item and item.strip():
                    blocks.append(item)
        if not blocks and self.raw_content and self.raw_content.strip():
            blocks.append(self.raw_content)

        valid_blocks = [b for b in blocks if len(b.strip()) >= 20]
        if not valid_blocks:
            raise ValueError(
                "Cole ao menos uma página válida (mínimo de 20 caracteres)."
            )
        total_chars = sum(len(b) for b in valid_blocks)
        if total_chars > 15_000_000:
            raise ValueError("O lote excede o limite máximo de 15 MB.")
        return self


class CarrozExternalPhotoBackfillRequest(BaseModel):
    limit: int = Field(default=100, ge=1, le=500)


class CarrozExternalPhotoBackfillResponse(BaseModel):
    source_id: uuid.UUID
    vehicles_scanned: int
    vehicles_updated: int
    vehicles_without_remote_photos: int
    photos_added: int
    photos_failed: int
    errors: list[str] = Field(default_factory=list)


class CarrozExternalFeedTestRequest(BaseModel):
    feed_url: str | None = Field(default=None, max_length=1000)

    @field_validator("feed_url")
    @classmethod
    def clean_feed_url(cls, val: str | None) -> str | None:
        return _clean_opt(val)


class CarrozExternalFeedPreviewItem(BaseModel):
    external_id: str
    brand: str
    model: str
    version: str | None = None
    model_year: int | None = None
    asking_price_cents: int = 0
    mileage_km: int = 0
    photos_count: int = 0
    external_url: str | None = None


class CarrozExternalFeedTestResponse(BaseModel):
    feed_url: str
    detected_format: str
    vehicles_found: int
    vehicles_with_photos: int
    total_photos: int
    store_name: str | None = None
    sample: list[CarrozExternalFeedPreviewItem] = Field(default_factory=list)
    warning: str | None = None


class CarrozCatalogSyncDiffSourceSummary(BaseModel):
    id: uuid.UUID
    name: str
    is_own_stock: bool = False
    last_synced_at: datetime | None = None
    previous_synced_at: datetime | None = None
    added_count: int = 0
    price_changed_count: int = 0
    removed_sold_count: int = 0
    total_changes: int = 0


class CarrozCatalogSyncDiffSummary(BaseModel):
    window: CatalogSyncDiffWindow
    added_count: int = 0
    price_changed_count: int = 0
    removed_sold_count: int = 0
    total_changes: int = 0
    sources_count: int = 0
    latest_synced_at: datetime | None = None


class CarrozCatalogSyncDiffItem(BaseModel):
    id: str
    event_type: CatalogSyncDiffEventType
    detected_at: datetime
    source_id: uuid.UUID
    source_name: str
    is_own_stock: bool = False
    previous_price_cents: int | None = None
    new_price_cents: int | None = None
    price_delta_cents: int | None = None
    price_delta_percent: float | None = None
    vehicle: CarrozVehicleResponse


class CarrozCatalogSyncDiffResponse(BaseModel):
    summary: CarrozCatalogSyncDiffSummary
    sources: list[CarrozCatalogSyncDiffSourceSummary] = Field(default_factory=list)
    items: list[CarrozCatalogSyncDiffItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Veículos (Estoque)
# ---------------------------------------------------------------------------


class CarrozVehicleCreate(BaseModel):
    status: CarrozVehicleStatus = "preparation"
    vehicle_type: CarrozVehicleType = "carros"
    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    version: str | None = Field(default=None, max_length=160)
    manufacture_year: int = Field(ge=1900, le=2100)
    model_year: int = Field(ge=1900, le=2100)
    color: str | None = Field(default=None, max_length=60)
    fuel: str | None = Field(default=None, max_length=60)
    transmission: str | None = Field(default=None, max_length=60)
    mileage_km: int = Field(default=0, ge=0)
    plate: str | None = Field(default=None, max_length=16)
    renavam: str | None = Field(default=None, max_length=30)
    chassis: str | None = Field(default=None, max_length=40)
    fipe_code: str | None = Field(default=None, max_length=30)
    fipe_price_cents: int | None = Field(default=None, ge=0)
    fipe_reference_month: str | None = Field(default=None, max_length=60)
    asking_price_cents: int = Field(default=0, ge=0)
    acquisition_cost_cents: int = Field(default=0, ge=0)
    description: str | None = Field(default=None, max_length=5000)


class CarrozVehicleUpdate(BaseModel):
    status: CarrozVehicleStatus | None = None
    vehicle_type: CarrozVehicleType | None = None
    brand: str | None = Field(default=None, min_length=1, max_length=80)
    model: str | None = Field(default=None, min_length=1, max_length=120)
    version: str | None = Field(default=None, max_length=160)
    manufacture_year: int | None = Field(default=None, ge=1900, le=2100)
    model_year: int | None = Field(default=None, ge=1900, le=2100)
    color: str | None = Field(default=None, max_length=60)
    fuel: str | None = Field(default=None, max_length=60)
    transmission: str | None = Field(default=None, max_length=60)
    mileage_km: int | None = Field(default=None, ge=0)
    plate: str | None = Field(default=None, max_length=16)
    renavam: str | None = Field(default=None, max_length=30)
    chassis: str | None = Field(default=None, max_length=40)
    fipe_code: str | None = Field(default=None, max_length=30)
    fipe_price_cents: int | None = Field(default=None, ge=0)
    fipe_reference_month: str | None = Field(default=None, max_length=60)
    asking_price_cents: int | None = Field(default=None, ge=0)
    acquisition_cost_cents: int | None = Field(default=None, ge=0)
    description: str | None = Field(default=None, max_length=5000)


class CarrozVehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    store_id: uuid.UUID
    slug: str
    status: str
    vehicle_type: str
    brand: str
    model: str
    version: str | None = None
    manufacture_year: int
    model_year: int
    color: str | None = None
    fuel: str | None = None
    transmission: str | None = None
    mileage_km: int
    plate: str | None = None
    renavam: str | None = None
    chassis: str | None = None
    fipe_code: str | None = None
    fipe_price_cents: int | None = None
    fipe_reference_month: str | None = None
    asking_price_cents: int
    acquisition_cost_cents: int
    preparation_costs_cents: int = 0
    total_cost_cents: int = 0
    estimated_net_margin_cents: int = 0
    description: str | None = None
    origin_sale_id: uuid.UUID | None = None
    is_own_stock: bool = True
    external_source_id: uuid.UUID | None = None
    external_id: str | None = None
    external_url: str | None = None
    external_seller_name: str | None = None
    external_seller_contact: str | None = None
    external_seller_type: str | None = None
    external_location: str | None = None
    last_seen_at: datetime | None = None
    external_source_summary: CarrozExternalSourceSummary | None = None
    published_at: datetime | None = None
    photos: list[CarrozVehiclePhotoResponse] = Field(default_factory=list)
    cover_photo_url: str | None = None
    created_at: datetime
    updated_at: datetime


class CarrozVehicleCostsSummaryResponse(BaseModel):
    vehicle_id: uuid.UUID
    acquisition_cost_cents: int
    preparation_costs_cents: int
    total_cost_cents: int
    asking_price_cents: int
    estimated_net_margin_cents: int
    items: list[CarrozVehicleCostResponse]


# ---------------------------------------------------------------------------
# Leads e Propostas
# ---------------------------------------------------------------------------


class CarrozLeadCreate(BaseModel):
    vehicle_id: uuid.UUID | None = None
    pessoa_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    phone: str = Field(min_length=6, max_length=40)
    email: str | None = Field(default=None, max_length=255)
    message: str | None = Field(default=None, max_length=3000)
    source: CarrozLeadSource = "manual"
    stage: CarrozLeadStage = "new"
    link_person: bool = False


class CarrozLeadUpdate(BaseModel):
    vehicle_id: uuid.UUID | None = None
    pessoa_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, min_length=6, max_length=40)
    email: str | None = Field(default=None, max_length=255)
    message: str | None = Field(default=None, max_length=3000)
    stage: CarrozLeadStage | None = None


class CarrozLeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    store_id: uuid.UUID
    vehicle_id: uuid.UUID | None = None
    vehicle_label: str | None = None
    vehicle_external_url: str | None = None
    vehicle_external_seller_name: str | None = None
    vehicle_external_seller_contact: str | None = None
    vehicle_external_seller_type: str | None = None
    vehicle_external_location: str | None = None
    external_source_summary: CarrozExternalSourceSummary | None = None
    pessoa_id: uuid.UUID | None = None
    name: str
    phone: str
    email: str | None = None
    message: str | None = None
    source: str
    stage: str
    created_at: datetime
    updated_at: datetime


class CarrozProposalCreate(BaseModel):
    vehicle_id: uuid.UUID
    lead_id: uuid.UUID | None = None
    offered_price_cents: int = Field(gt=0)
    financing_requested: bool = False
    has_trade_in: bool = False
    trade_in_description: str | None = Field(default=None, max_length=255)
    trade_in_year: int | None = Field(default=None, ge=1900, le=2100)
    trade_in_mileage_km: int | None = Field(default=None, ge=0)
    trade_in_estimated_cents: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=3000)


class CarrozProposalUpdate(BaseModel):
    offered_price_cents: int | None = Field(default=None, gt=0)
    financing_requested: bool | None = None
    has_trade_in: bool | None = None
    trade_in_description: str | None = Field(default=None, max_length=255)
    trade_in_year: int | None = Field(default=None, ge=1900, le=2100)
    trade_in_mileage_km: int | None = Field(default=None, ge=0)
    trade_in_estimated_cents: int | None = Field(default=None, ge=0)
    status: CarrozProposalStatus | None = None
    notes: str | None = Field(default=None, max_length=3000)


class CarrozProposalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    store_id: uuid.UUID
    vehicle_id: uuid.UUID
    vehicle_label: str | None = None
    vehicle_external_url: str | None = None
    vehicle_external_seller_name: str | None = None
    vehicle_external_seller_contact: str | None = None
    vehicle_external_seller_type: str | None = None
    vehicle_external_location: str | None = None
    external_source_summary: CarrozExternalSourceSummary | None = None
    lead_id: uuid.UUID | None = None
    lead_name: str | None = None
    offered_price_cents: int
    financing_requested: bool
    has_trade_in: bool
    trade_in_description: str | None = None
    trade_in_year: int | None = None
    trade_in_mileage_km: int | None = None
    trade_in_estimated_cents: int | None = None
    status: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Fechamento de Vendas e Troca Automática
# ---------------------------------------------------------------------------


class CarrozSaleTradeInInput(BaseModel):
    vehicle_type: CarrozVehicleType = "carros"
    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    version: str | None = Field(default=None, max_length=160)
    manufacture_year: int = Field(ge=1900, le=2100)
    model_year: int = Field(ge=1900, le=2100)
    color: str | None = Field(default=None, max_length=60)
    fuel: str | None = Field(default=None, max_length=60)
    transmission: str | None = Field(default=None, max_length=60)
    mileage_km: int = Field(default=0, ge=0)
    plate: str | None = Field(default=None, max_length=16)
    fipe_code: str | None = Field(default=None, max_length=30)
    fipe_price_cents: int | None = Field(default=None, ge=0)
    evaluated_value_cents: int = Field(gt=0)
    asking_price_cents: int | None = Field(default=None, ge=0)


class CarrozSaleCreate(BaseModel):
    buyer_pessoa_id: uuid.UUID | None = None
    buyer_name: str | None = Field(default=None, min_length=2, max_length=160)
    buyer_phone: str | None = Field(default=None, max_length=40)
    buyer_email: str | None = Field(default=None, max_length=255)
    buyer_doc_num: str | None = Field(default=None, max_length=20)
    seller_pessoa_id: uuid.UUID | None = None
    proposal_id: uuid.UUID | None = None
    sale_price_cents: int = Field(gt=0)
    commission_cents: int = Field(default=0, ge=0)
    payment_method: str = Field(default="pix", min_length=2, max_length=60)
    sold_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=3000)
    trade_in: CarrozSaleTradeInInput | None = None


class CarrozSaleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    store_id: uuid.UUID
    vehicle_id: uuid.UUID
    vehicle_label: str | None = None
    buyer_pessoa_id: uuid.UUID
    buyer_name: str | None = None
    seller_pessoa_id: uuid.UUID | None = None
    seller_name: str | None = None
    proposal_id: uuid.UUID | None = None
    sale_price_cents: int
    commission_cents: int
    total_cost_cents: int = 0
    net_margin_cents: int = 0
    payment_method: str
    has_trade_in: bool
    trade_in_value_cents: int | None = None
    trade_in_vehicle_id: uuid.UUID | None = None
    trade_in_vehicle: CarrozVehicleResponse | None = None
    sold_at: datetime
    notes: str | None = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Vitrine Pública, Self-Service e Moderação Superadmin
# ---------------------------------------------------------------------------


class CarrozPublicStoreCard(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    whatsapp: str | None = None
    phone: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    description: str | None = None
    logo_url: str | None = None
    available_count: int = 0


class CarrozPublicVehicleCard(BaseModel):
    id: uuid.UUID
    slug: str
    vehicle_type: str
    brand: str
    model: str
    version: str | None = None
    manufacture_year: int
    model_year: int
    color: str | None = None
    fuel: str | None = None
    transmission: str | None = None
    mileage_km: int
    fipe_price_cents: int | None = None
    asking_price_cents: int
    cover_photo_url: str | None = None
    store_name: str
    store_slug: str
    store_city: str | None = None
    store_state: str | None = None
    store_whatsapp: str | None = None
    published_at: datetime | None = None


class CarrozPublicMarketplaceResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CarrozPublicVehicleCard]
    brands: list[str]
    states: list[str]


class CarrozPublicStoreDetailResponse(BaseModel):
    store: CarrozPublicStoreCard
    vehicles: list[CarrozPublicVehicleCard]


class CarrozPublicVehicleDetailResponse(BaseModel):
    vehicle: CarrozPublicVehicleCard
    fipe_code: str | None = None
    fipe_reference_month: str | None = None
    description: str | None = None
    photos: list[str]
    store: CarrozPublicStoreCard


class CarrozPublicLeadCreate(BaseModel):
    store_slug: str = Field(min_length=2, max_length=120)
    vehicle_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    phone: str = Field(min_length=6, max_length=40)
    email: str | None = Field(default=None, max_length=255)
    message: str | None = Field(default=None, max_length=3000)
    source: Literal["marketplace", "storefront"] = "marketplace"
    offered_price_cents: int | None = Field(default=None, gt=0)
    financing_requested: bool = False
    has_trade_in: bool = False
    trade_in_description: str | None = Field(default=None, max_length=255)
    trade_in_year: int | None = Field(default=None, ge=1900, le=2100)
    trade_in_mileage_km: int | None = Field(default=None, ge=0)
    trade_in_estimated_cents: int | None = Field(default=None, ge=0)


class CarrozPublicLeadResponse(BaseModel):
    lead_id: uuid.UUID
    proposal_id: uuid.UUID | None = None
    status: str = "received"


class CarrozPublicSignupRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    store_name: str = Field(min_length=2, max_length=140)
    store_slug: str | None = Field(default=None, max_length=120)
    whatsapp: str | None = Field(default=None, max_length=30)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=10)
    cnpj: str | None = Field(default=None, max_length=20)


class CarrozPublicSignupResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    workspace_id: uuid.UUID
    workspace_slug: str
    store: CarrozStoreResponse


class CarrozAdminStoreModerationRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class CarrozAdminStoreRow(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    city: str | None = None
    state: str | None = None
    whatsapp: str | None = None
    status: str
    suspended_reason: str | None = None
    is_marketplace_visible: bool
    vehicles_total: int = 0
    available_total: int = 0
    created_at: datetime


# ---------------------------------------------------------------------------
# Pessoas & Usuários Exclusivos Carroz
# ---------------------------------------------------------------------------


class CarrozPessoaOptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    doc_num: str | None = None
    ct_whatsapp_phone: str | None = None
    ct_main_email: str | None = None
    is_customer: bool = False
    is_seller: bool = False


class CarrozUserResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    whatsapp_phone: str | None = None
    role: WorkspaceRole
    access_suspended: bool = False
    person_id: uuid.UUID | None = None
    created_at: datetime


class CarrozUserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    whatsapp_phone: str | None = Field(default=None, max_length=40)
    initial_password: str = Field(min_length=8, max_length=128)
    role: WorkspaceRole = WorkspaceRole.MEMBER


class CarrozUserUpdate(BaseModel):
    role: WorkspaceRole | None = None
    suspended: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    whatsapp_phone: str | None = Field(default=None, max_length=40)


class CarrozUserResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)
