from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CarrozStoreStatus = Literal["active", "suspended"]
CarrozVehicleStatus = Literal["preparation", "available", "reserved", "sold"]
CarrozVehicleType = Literal["carros", "motos", "caminhoes"]
CarrozCostCategory = Literal["acquisition", "preparation", "documentation", "other"]
CarrozLeadSource = Literal["marketplace", "storefront", "manual"]
CarrozLeadStage = Literal["new", "contacted", "negotiation", "won", "lost"]
CarrozProposalStatus = Literal["pending", "accepted", "rejected", "expired"]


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
