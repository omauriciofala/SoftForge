from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from src.core.database import Base
from src.slices.carroz.normalization import (
    normalize_vehicle_brand,
    normalize_vehicle_model,
    normalize_vehicle_version,
)
from src.slices.pessoas.models import PessoasPerson  # noqa: F401
from src.slices.storage.models import StoredFile  # noqa: F401
from src.slices.workspaces.models import Workspace  # noqa: F401


class CarrozStore(Base):
    """Revenda de veículos (tenant white-label) vinculada a um workspace."""

    __tablename__ = "carroz_stores"
    __table_args__ = (
        UniqueConstraint("workspace_id", name="uq_carroz_stores_workspace_id"),
        UniqueConstraint("slug", name="uq_carroz_stores_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    cnpj: Mapped[str | None] = mapped_column(String(20), nullable=True)
    whatsapp: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), index=True, nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        index=True,
        nullable=False,
    )  # active | suspended
    suspended_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_marketplace_visible: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        index=True,
        nullable=False,
    )

    vehicles: Mapped[list[CarrozVehicle]] = relationship(
        "CarrozVehicle",
        back_populates="store",
        cascade="all, delete-orphan",
    )
    external_sources: Mapped[list[CarrozExternalSource]] = relationship(
        "CarrozExternalSource",
        back_populates="store",
        cascade="all, delete-orphan",
    )


class CarrozExternalSource(Base):
    """Vitrine externa de garagem parceira captada via Agêntico (dados 100% privados)."""

    __tablename__ = "carroz_external_sources"
    __table_args__ = (
        UniqueConstraint("store_id", "source_url", name="uq_carroz_external_sources_store_url"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    feed_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    platform_hint: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False)
    name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    whatsapp: Mapped[str | None] = mapped_column(String(40), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    instagram_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sync_status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | queued | running | synced | blocked_waf | error
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    previous_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_sync_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    vehicles_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_own_stock: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    olx_seller_filter: Mapped[str | None] = mapped_column(String(20), nullable=True)
    auto_sync_daily: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    agent_profile: Mapped[str] = mapped_column(String(30), default="agy", nullable=False)
    last_dev_task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    sync_engine: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sync_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_stage: Mapped[str | None] = mapped_column(String(80), nullable=True)
    sync_progress_current: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sync_progress_total: Mapped[int | None] = mapped_column(Integer, nullable=True)

    store: Mapped[CarrozStore] = relationship("CarrozStore", back_populates="external_sources")
    vehicles: Mapped[list[CarrozVehicle]] = relationship(
        "CarrozVehicle",
        back_populates="external_source",
    )
    sync_events: Mapped[list[CarrozExternalSyncEvent]] = relationship(
        "CarrozExternalSyncEvent",
        back_populates="external_source",
        cascade="all, delete-orphan",
    )


class CarrozVehicle(Base):
    """Unidade automotiva no estoque da revenda."""

    __tablename__ = "carroz_vehicles"
    __table_args__ = (
        UniqueConstraint("store_id", "slug", name="uq_carroz_vehicles_store_slug"),
        Index("ix_carroz_vehicles_ext_source_ext_id", "external_source_id", "external_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(180), index=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default="preparation",
        index=True,
        nullable=False,
    )  # preparation | available | reserved | sold
    vehicle_type: Mapped[str] = mapped_column(
        String(20),
        default="carros",
        nullable=False,
    )  # carros | motos | caminhoes
    brand: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    model: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    version: Mapped[str | None] = mapped_column(String(160), nullable=True)
    manufacture_year: Mapped[int] = mapped_column(Integer, nullable=False)
    model_year: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    color: Mapped[str | None] = mapped_column(String(60), nullable=True)
    fuel: Mapped[str | None] = mapped_column(String(60), nullable=True)
    transmission: Mapped[str | None] = mapped_column(String(60), nullable=True)
    mileage_km: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    plate: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    renavam: Mapped[str | None] = mapped_column(String(30), nullable=True)
    chassis: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fipe_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fipe_price_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fipe_reference_month: Mapped[str | None] = mapped_column(String(60), nullable=True)
    asking_price_cents: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    acquisition_cost_cents: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    origin_sale_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    external_source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_external_sources.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    external_id: Mapped[str | None] = mapped_column(String(160), index=True, nullable=True)
    external_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_seller_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    external_seller_contact: Mapped[str | None] = mapped_column(String(80), nullable=True)
    external_seller_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    external_location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    store: Mapped[CarrozStore] = relationship("CarrozStore", back_populates="vehicles")
    external_source: Mapped[CarrozExternalSource | None] = relationship(
        "CarrozExternalSource",
        back_populates="vehicles",
    )
    photos: Mapped[list[CarrozVehiclePhoto]] = relationship(
        "CarrozVehiclePhoto",
        back_populates="vehicle",
        cascade="all, delete-orphan",
        order_by="CarrozVehiclePhoto.sort_order",
    )
    costs: Mapped[list[CarrozVehicleCost]] = relationship(
        "CarrozVehicleCost",
        back_populates="vehicle",
        cascade="all, delete-orphan",
    )
    sync_events: Mapped[list[CarrozExternalSyncEvent]] = relationship(
        "CarrozExternalSyncEvent",
        back_populates="vehicle",
        cascade="all, delete-orphan",
    )

    @validates("brand", "model", "version")
    def _normalize_identity_fields(self, key: str, value: str | None) -> str | None:
        if key == "brand":
            return normalize_vehicle_brand(value or "")
        if key == "model":
            return normalize_vehicle_model(value or "")
        return normalize_vehicle_version(value)


class CarrozVehiclePhoto(Base):
    """Foto vinculada ao veículo e armazenada via fatia Storage."""

    __tablename__ = "carroz_vehicle_photos"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    stored_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_cover: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500), index=True, nullable=True)

    vehicle: Mapped[CarrozVehicle] = relationship("CarrozVehicle", back_populates="photos")


class CarrozExternalSyncEvent(Base):
    """Evento de diferença (novo, alteração de preço ou baixa) detectado em sincronização."""

    __tablename__ = "carroz_external_sync_events"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    external_source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_external_sources.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sync_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(
        String(24),
        index=True,
        nullable=False,
    )  # added | price_changed | removed_sold
    previous_price_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new_price_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )

    external_source: Mapped[CarrozExternalSource] = relationship(
        "CarrozExternalSource",
        back_populates="sync_events",
    )
    vehicle: Mapped[CarrozVehicle] = relationship(
        "CarrozVehicle",
        back_populates="sync_events",
    )


class CarrozVehicleCost(Base):
    """Custo operacional vinculado a um veículo (preparação, documentação, outros)."""

    __tablename__ = "carroz_vehicle_costs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    category: Mapped[str] = mapped_column(
        String(30),
        default="preparation",
        index=True,
        nullable=False,
    )  # acquisition | preparation | documentation | other
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    incurred_at: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    supplier_pessoa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
        nullable=True,
    )

    vehicle: Mapped[CarrozVehicle] = relationship("CarrozVehicle", back_populates="costs")


class CarrozLead(Base):
    """Lead interessado capturado pela vitrine ou cadastrado manualmente."""

    __tablename__ = "carroz_leads"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    pessoa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(20),
        default="manual",
        index=True,
        nullable=False,
    )  # marketplace | storefront | manual
    stage: Mapped[str] = mapped_column(
        String(20),
        default="new",
        index=True,
        nullable=False,
    )  # new | contacted | negotiation | won | lost


class CarrozProposal(Base):
    """Proposta comercial para um veículo, podendo incluir troca."""

    __tablename__ = "carroz_proposals"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_leads.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    offered_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    financing_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_trade_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trade_in_description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    trade_in_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trade_in_mileage_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trade_in_estimated_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | accepted | rejected | expired
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class CarrozSale(Base):
    """Registro de fechamento de venda de veículo com comissão manual e troca opcional."""

    __tablename__ = "carroz_sales"
    __table_args__ = (
        UniqueConstraint("vehicle_id", name="uq_carroz_sales_vehicle_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    buyer_pessoa_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    seller_pessoa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_proposals.id", ondelete="SET NULL"),
        nullable=True,
    )
    sale_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    commission_cents: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(60), default="pix", nullable=False)
    has_trade_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trade_in_value_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    trade_in_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carroz_vehicles.id", ondelete="SET NULL"),
        nullable=True,
    )
    sold_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
