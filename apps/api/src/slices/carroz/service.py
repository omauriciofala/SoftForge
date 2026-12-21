from __future__ import annotations

import asyncio
import inspect
import io
import ipaddress
import logging
import os
import posixpath
import re
import socket
import unicodedata
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import case, exists, func, or_, select, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import generate_unique_slug, slugify_kebab
from src.slices.auth.models import User
from src.slices.auth.schemas import TokenResponse, UserRegisterRequest
from src.slices.auth.service import create_tokens_for_user, create_user, get_user_by_email
from src.slices.carroz.extractors import (
    HTTP_SUPPORTED_PLATFORMS,
    ExtractedCatalogResult,
    ExtractedVehicleItem,
    FallbackToAgentRequired,
    FeedExtractionError,
    WafBlockedError,
    extract_assisted_content,
    extract_olx_catalog_from_contents,
    fetch_and_extract_catalog,
    fetch_and_extract_feed,
    validate_public_http_url,
)
from src.slices.carroz.models import (
    CarrozExternalSource,
    CarrozExternalSyncEvent,
    CarrozLead,
    CarrozProposal,
    CarrozSale,
    CarrozStore,
    CarrozVehicle,
    CarrozVehicleCost,
    CarrozVehiclePhoto,
)
from src.slices.carroz.normalization import (
    normalize_vehicle_brand,
    normalize_vehicle_model,
    normalize_vehicle_version,
)
from src.slices.carroz.schemas import (
    CarrozAdminStoreRow,
    CarrozCatalogSyncDiffItem,
    CarrozCatalogSyncDiffResponse,
    CarrozCatalogSyncDiffSourceSummary,
    CarrozCatalogSyncDiffSummary,
    CarrozExternalFeedPreviewItem,
    CarrozExternalFeedTestResponse,
    CarrozExternalPhotoBackfillResponse,
    CarrozExternalSourceBatchCreate,
    CarrozExternalSourceBatchResponse,
    CarrozExternalSourceCreate,
    CarrozExternalSourceResponse,
    CarrozExternalSourceSummary,
    CarrozExternalSourceUpdate,
    CarrozExternalSyncCancelResponse,
    CarrozExternalSyncDispatchResponse,
    CarrozLeadCreate,
    CarrozLeadResponse,
    CarrozLeadUpdate,
    CarrozPessoaOptionResponse,
    CarrozProposalCreate,
    CarrozProposalResponse,
    CarrozProposalUpdate,
    CarrozPublicLeadCreate,
    CarrozPublicLeadResponse,
    CarrozPublicMarketplaceResponse,
    CarrozPublicStoreCard,
    CarrozPublicStoreDetailResponse,
    CarrozPublicVehicleCard,
    CarrozPublicVehicleDetailResponse,
    CarrozSaleCreate,
    CarrozSaleResponse,
    CarrozStoreResponse,
    CarrozStoreUpdate,
    CarrozUserCreate,
    CarrozUserResetPasswordRequest,
    CarrozUserResponse,
    CarrozUserUpdate,
    CarrozVehicleCostCreate,
    CarrozVehicleCostResponse,
    CarrozVehicleCostsSummaryResponse,
    CarrozVehicleCreate,
    CarrozVehiclePhotoResponse,
    CarrozVehiclePhotoUpdate,
    CarrozVehicleResponse,
    CarrozVehicleUpdate,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.pessoas.schemas import PessoasPersonCreate
from src.slices.pessoas.service import pessoas_service
from src.slices.storage.core_io import get_stored_file, upload_workspace_file
from src.slices.storage.models import StoredFile
from src.slices.workspaces.dependencies import normalize_allowed_modules
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole
from src.slices.workspaces.schemas import AddMemberRequest, UpdateMemberRoleRequest, WorkspaceCreate
from src.slices.workspaces.service import (
    add_workspace_member,
    create_workspace,
    get_workspace,
    remove_workspace_member,
    reset_workspace_member_password,
    sync_workspace_members_with_persons,
    update_workspace_member_role,
)

logger = logging.getLogger(__name__)


def _build_photo_response(
    photo: CarrozVehiclePhoto,
    workspace_id: uuid.UUID,
) -> CarrozVehiclePhotoResponse:
    auth_url = f"/api/v1/workspaces/{workspace_id}/carroz/photos/{photo.id}"
    return CarrozVehiclePhotoResponse(
        id=photo.id,
        vehicle_id=photo.vehicle_id,
        stored_file_id=photo.stored_file_id,
        sort_order=photo.sort_order,
        is_cover=photo.is_cover,
        url=auth_url,
        public_url=auth_url,
        created_at=photo.created_at,
    )


def _compute_vehicle_financials(vehicle: CarrozVehicle) -> tuple[int, int, int]:
    prep_costs = sum(int(c.amount_cents or 0) for c in (vehicle.costs or []))
    acq = int(vehicle.acquisition_cost_cents or 0)
    total_cost = acq + prep_costs
    margin = int(vehicle.asking_price_cents or 0) - total_cost
    return prep_costs, total_cost, margin


def _format_external_source_summary(
    source: CarrozExternalSource | None,
) -> CarrozExternalSourceSummary | None:
    if source is None:
        return None
    return CarrozExternalSourceSummary(
        id=source.id,
        name=source.name,
        whatsapp=source.whatsapp,
        phone=source.phone,
        city=source.city,
        state=source.state,
        source_url=source.source_url,
        feed_url=source.feed_url,
        platform_hint=source.platform_hint,
        is_own_stock=bool(source.is_own_stock),
        olx_seller_filter=source.olx_seller_filter,
    )


def _normalize_full_brazilian_plate(plate: str | None) -> str | None:
    """Normaliza placa brasileira completa (7 chars antigo ou Mercosul); ignora parciais/mascaradas."""
    cleaned = re.sub(r"[^A-Z0-9]", "", (plate or "").upper())
    if re.fullmatch(r"[A-Z]{3}[0-9][A-Z0-9][0-9]{2}", cleaned):
        return cleaned
    return None


def map_vehicle_to_response(
    vehicle: CarrozVehicle,
    *,
    include_financials: bool = True,
) -> CarrozVehicleResponse:
    photos_sorted = sorted(
        vehicle.photos or [],
        key=lambda p: (0 if p.is_cover else 1, p.sort_order, p.created_at),
    )
    photo_items = [_build_photo_response(p, vehicle.workspace_id) for p in photos_sorted]
    prep_costs, total_cost, margin = _compute_vehicle_financials(vehicle)
    cover_url = photo_items[0].url if photo_items else None
    ext_source: CarrozExternalSource | None = None
    if "external_source" not in sa_inspect(vehicle).unloaded:
        ext_source = vehicle.external_source
    is_own_stock = vehicle.external_source_id is None or bool(
        ext_source and ext_source.is_own_stock
    )
    return CarrozVehicleResponse(
        id=vehicle.id,
        workspace_id=vehicle.workspace_id,
        store_id=vehicle.store_id,
        slug=vehicle.slug,
        status=vehicle.status,
        vehicle_type=vehicle.vehicle_type,
        brand=vehicle.brand,
        model=vehicle.model,
        version=vehicle.version,
        manufacture_year=vehicle.manufacture_year,
        model_year=vehicle.model_year,
        color=vehicle.color,
        fuel=vehicle.fuel,
        transmission=vehicle.transmission,
        mileage_km=vehicle.mileage_km,
        plate=vehicle.plate,
        renavam=vehicle.renavam,
        chassis=vehicle.chassis,
        fipe_code=vehicle.fipe_code,
        fipe_price_cents=vehicle.fipe_price_cents,
        fipe_reference_month=vehicle.fipe_reference_month,
        asking_price_cents=vehicle.asking_price_cents,
        acquisition_cost_cents=vehicle.acquisition_cost_cents if include_financials else 0,
        preparation_costs_cents=prep_costs if include_financials else 0,
        total_cost_cents=total_cost if include_financials else 0,
        estimated_net_margin_cents=margin if include_financials else 0,
        description=vehicle.description,
        origin_sale_id=vehicle.origin_sale_id,
        is_own_stock=is_own_stock,
        external_source_id=vehicle.external_source_id,
        external_id=vehicle.external_id,
        external_url=vehicle.external_url,
        external_seller_name=vehicle.external_seller_name,
        external_seller_contact=vehicle.external_seller_contact,
        external_seller_type=vehicle.external_seller_type,
        external_location=vehicle.external_location,
        last_seen_at=vehicle.last_seen_at,
        external_source_summary=_format_external_source_summary(ext_source),
        published_at=vehicle.published_at,
        photos=photo_items,
        cover_photo_url=cover_url,
        created_at=vehicle.created_at,
        updated_at=vehicle.updated_at,
    )


def map_store_to_response(store: CarrozStore) -> CarrozStoreResponse:
    logo_url = f"/api/v1/workspaces/{store.workspace_id}/carroz/store/logo" if store.logo_file_id else None
    return CarrozStoreResponse(
        id=store.id,
        workspace_id=store.workspace_id,
        name=store.name,
        slug=store.slug,
        cnpj=store.cnpj,
        whatsapp=store.whatsapp,
        phone=store.phone,
        email=store.email,
        city=store.city,
        state=store.state,
        address=store.address,
        description=store.description,
        logo_file_id=store.logo_file_id,
        logo_url=logo_url,
        status=store.status,
        suspended_reason=store.suspended_reason,
        is_marketplace_visible=store.is_marketplace_visible,
        created_at=store.created_at,
        updated_at=store.updated_at,
    )


async def get_or_create_workspace_store(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> CarrozStore:
    stmt = select(CarrozStore).where(CarrozStore.workspace_id == workspace_id)
    store = (await session.execute(stmt)).scalar_one_or_none()
    if store is not None:
        return store

    ws = await session.get(Workspace, workspace_id)
    if not ws:
        raise NotFoundException(message="Workspace não encontrado.")

    unique_slug = await generate_unique_slug(
        session,
        CarrozStore,
        raw_value=ws.slug or ws.name,
        fallback="revenda",
        max_length=120,
    )
    store = CarrozStore(
        workspace_id=workspace_id,
        name=ws.name,
        slug=unique_slug,
        status="active",
        is_marketplace_visible=True,
    )
    session.add(store)
    await session.flush()
    await session.refresh(store)
    return store


async def update_workspace_store(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozStoreUpdate,
) -> CarrozStore:
    store = await get_or_create_workspace_store(session, workspace_id)
    data = req.model_dump(exclude_unset=True)

    if "slug" in data and data["slug"]:
        clean_slug = slugify_kebab(data["slug"], max_length=120, fallback="revenda")
        dup_stmt = select(CarrozStore).where(
            CarrozStore.slug == clean_slug,
            CarrozStore.id != store.id,
        )
        if (await session.execute(dup_stmt)).scalar_one_or_none() is not None:
            raise AppException(
                message=f"O endereço '/{clean_slug}' já está em uso por outra revenda.",
                status_code=409,
                code="STORE_SLUG_CONFLICT",
            )
        store.slug = clean_slug
        data.pop("slug")

    if "logo_file_id" in data and data["logo_file_id"] is not None:
        stored = await session.get(StoredFile, data["logo_file_id"])
        if not stored or stored.workspace_id != workspace_id:
            raise NotFoundException(message="Arquivo de logo não encontrado neste workspace.")

    for field, value in data.items():
        if value is not None or field in (
            "cnpj",
            "whatsapp",
            "phone",
            "email",
            "city",
            "state",
            "address",
            "description",
            "logo_file_id",
        ):
            if field == "state" and isinstance(value, str):
                value = value.strip().upper()[:10]
            setattr(store, field, value)

    session.add(store)
    await session.flush()
    await session.refresh(store)
    return store


async def _load_vehicle_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
) -> CarrozVehicle:
    stmt = (
        select(CarrozVehicle)
        .options(
            selectinload(CarrozVehicle.photos),
            selectinload(CarrozVehicle.costs),
            selectinload(CarrozVehicle.external_source),
        )
        .where(
            CarrozVehicle.workspace_id == workspace_id,
            CarrozVehicle.id == vehicle_id,
        )
        .execution_options(populate_existing=True)
    )
    vehicle = (await session.execute(stmt)).scalar_one_or_none()
    if not vehicle:
        raise NotFoundException(message="Veículo não encontrado nesta revenda.")
    return vehicle


async def list_vehicles(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    q: str | None = None,
    brand: str | None = None,
    origin: str | None = None,
    external_source_id: uuid.UUID | None = None,
) -> list[CarrozVehicle]:
    stmt = (
        select(CarrozVehicle)
        .options(
            selectinload(CarrozVehicle.photos),
            selectinload(CarrozVehicle.costs),
            selectinload(CarrozVehicle.external_source),
        )
        .where(CarrozVehicle.workspace_id == workspace_id)
    )
    if status_filter and status_filter.strip():
        stmt = stmt.where(CarrozVehicle.status == status_filter.strip())
    if brand and brand.strip():
        norm_brand = _normalize_brand_label(brand)
        brand_variants = {brand.strip().lower(), norm_brand.lower()}
        if norm_brand == "CITROËN":
            brand_variants.add("citroen")
        if norm_brand == "MERCEDES-BENZ":
            brand_variants.add("mercedes")
        stmt = stmt.where(func.lower(CarrozVehicle.brand).in_(brand_variants))
    if origin == "own":
        stmt = stmt.outerjoin(
            CarrozExternalSource,
            CarrozVehicle.external_source_id == CarrozExternalSource.id,
        ).where(
            CarrozVehicle.external_source_id.is_(None)
            | CarrozExternalSource.is_own_stock.is_(True)
        )
    elif origin == "external":
        stmt = stmt.join(
            CarrozExternalSource,
            CarrozVehicle.external_source_id == CarrozExternalSource.id,
        ).where(CarrozExternalSource.is_own_stock.is_(False))
    if external_source_id is not None:
        stmt = stmt.where(CarrozVehicle.external_source_id == external_source_id)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(CarrozVehicle.brand).like(term)
            | func.lower(CarrozVehicle.model).like(term)
            | func.lower(func.coalesce(CarrozVehicle.version, "")).like(term)
            | func.lower(func.coalesce(CarrozVehicle.plate, "")).like(term)
        )
    stmt = stmt.order_by(CarrozVehicle.created_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_vehicle(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozVehicleCreate,
) -> CarrozVehicle:
    store = await get_or_create_workspace_store(session, workspace_id)
    brand = _normalize_brand_label(req.brand)
    raw_slug_base = f"{brand}-{req.model}-{req.model_year}"
    slug = await generate_unique_slug(
        session,
        CarrozVehicle,
        raw_value=raw_slug_base,
        scope_filters=(CarrozVehicle.store_id == store.id,),
        fallback="veiculo",
        max_length=180,
    )
    published_at = datetime.now(UTC) if req.status == "available" else None
    vehicle = CarrozVehicle(
        workspace_id=workspace_id,
        store_id=store.id,
        slug=slug,
        status=req.status,
        vehicle_type=req.vehicle_type,
        brand=brand,
        model=normalize_vehicle_model(req.model),
        version=normalize_vehicle_version(req.version),
        manufacture_year=req.manufacture_year,
        model_year=req.model_year,
        color=req.color.strip() if req.color else None,
        fuel=req.fuel.strip() if req.fuel else None,
        transmission=req.transmission.strip() if req.transmission else None,
        mileage_km=req.mileage_km,
        plate=req.plate.strip().upper() if req.plate else None,
        renavam=req.renavam.strip() if req.renavam else None,
        chassis=req.chassis.strip().upper() if req.chassis else None,
        fipe_code=req.fipe_code.strip() if req.fipe_code else None,
        fipe_price_cents=req.fipe_price_cents,
        fipe_reference_month=req.fipe_reference_month.strip() if req.fipe_reference_month else None,
        asking_price_cents=req.asking_price_cents,
        acquisition_cost_cents=req.acquisition_cost_cents,
        description=req.description.strip() if req.description else None,
        published_at=published_at,
    )
    session.add(vehicle)
    await session.flush()
    if vehicle.status != "sold":
        await _suppress_matching_olx_vehicles(session, workspace_id, store.id, vehicle)
    return await _load_vehicle_or_404(session, workspace_id, vehicle.id)


async def get_vehicle(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
) -> CarrozVehicle:
    return await _load_vehicle_or_404(session, workspace_id, vehicle_id)


async def update_vehicle(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    req: CarrozVehicleUpdate,
) -> CarrozVehicle:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    data = req.model_dump(exclude_unset=True)

    if "status" in data and data["status"] == "available" and vehicle.published_at is None:
        vehicle.published_at = datetime.now(UTC)

    for field, value in data.items():
        if field == "brand" and isinstance(value, str):
            value = normalize_vehicle_brand(value)
        elif field == "model" and isinstance(value, str):
            value = normalize_vehicle_model(value)
        elif field == "version":
            value = normalize_vehicle_version(value) if isinstance(value, str) else None
        elif field == "plate" and isinstance(value, str):
            value = value.strip().upper() or None
        elif field == "chassis" and isinstance(value, str):
            value = value.strip().upper() or None
        elif isinstance(value, str):
            value = value.strip() or None
        setattr(vehicle, field, value)

    session.add(vehicle)
    await session.flush()
    if vehicle.status != "sold":
        await _suppress_matching_olx_vehicles(session, workspace_id, vehicle.store_id, vehicle)
    return await _load_vehicle_or_404(session, workspace_id, vehicle.id)


async def delete_vehicle(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
) -> None:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    if vehicle.status == "sold":
        raise AppException(
            message="Não é possível excluir um veículo já vendido.",
            status_code=409,
            code="VEHICLE_ALREADY_SOLD",
        )
    await session.delete(vehicle)
    await session.flush()


async def attach_or_upload_vehicle_photo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    stored_file_id: uuid.UUID | None = None,
    filename: str | None = None,
    content_type: str | None = None,
    data: bytes | None = None,
    is_cover: bool = False,
) -> CarrozVehiclePhoto:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)

    if stored_file_id is not None:
        stored_file = await get_stored_file(session, stored_file_id)
        if stored_file.workspace_id != workspace_id:
            raise NotFoundException(message="Arquivo não encontrado neste workspace.")
    elif data is not None:
        stored_file = await upload_workspace_file(
            session=session,
            workspace_id=workspace_id,
            user_id=user_id,
            filename=filename or "veiculo.jpg",
            content_type=content_type or "image/jpeg",
            data=data,
            is_public=False,
            entity_type="carroz_vehicle",
            entity_id=str(vehicle.id),
            category="vehicle_photo",
            scope="module",
            deduplicate_module_checksum=False,
        )
    else:
        raise AppException(
            message="Envie um arquivo de imagem ou informe stored_file_id.",
            status_code=400,
            code="PHOTO_REQUIRED",
        )

    existing_photos = list(vehicle.photos or [])
    next_order = (max((p.sort_order for p in existing_photos), default=-1) + 1)
    effective_cover = is_cover or len(existing_photos) == 0

    if effective_cover:
        for p in existing_photos:
            if p.is_cover:
                p.is_cover = False
                session.add(p)

    photo = CarrozVehiclePhoto(
        workspace_id=workspace_id,
        vehicle_id=vehicle.id,
        stored_file_id=stored_file.id,
        sort_order=next_order,
        is_cover=effective_cover,
    )
    session.add(photo)
    await session.flush()
    await session.refresh(photo)
    return photo


async def update_vehicle_photo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    photo_id: uuid.UUID,
    req: CarrozVehiclePhotoUpdate,
) -> CarrozVehiclePhoto:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    target = next((p for p in vehicle.photos if p.id == photo_id), None)
    if target is None:
        raise NotFoundException(message="Foto não encontrada para este veículo.")

    if req.is_cover is True:
        for p in vehicle.photos:
            p.is_cover = p.id == target.id
            session.add(p)
    elif req.is_cover is False:
        target.is_cover = False

    if req.sort_order is not None:
        target.sort_order = req.sort_order

    session.add(target)
    await session.flush()
    await session.refresh(target)
    return target


async def delete_vehicle_photo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    photo_id: uuid.UUID,
) -> None:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    target = next((p for p in vehicle.photos if p.id == photo_id), None)
    if target is None:
        raise NotFoundException(message="Foto não encontrada para este veículo.")

    was_cover = target.is_cover
    await session.delete(target)
    await session.flush()

    if was_cover:
        remaining = [p for p in vehicle.photos if p.id != photo_id]
        if remaining:
            remaining.sort(key=lambda p: (p.sort_order, p.created_at))
            remaining[0].is_cover = True
            session.add(remaining[0])
            await session.flush()


async def list_vehicle_costs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
) -> CarrozVehicleCostsSummaryResponse:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    costs_sorted = sorted(vehicle.costs or [], key=lambda c: (c.incurred_at, c.created_at), reverse=True)
    prep_costs, total_cost, margin = _compute_vehicle_financials(vehicle)
    return CarrozVehicleCostsSummaryResponse(
        vehicle_id=vehicle.id,
        acquisition_cost_cents=vehicle.acquisition_cost_cents,
        preparation_costs_cents=prep_costs,
        total_cost_cents=total_cost,
        asking_price_cents=vehicle.asking_price_cents,
        estimated_net_margin_cents=margin,
        items=[CarrozVehicleCostResponse.model_validate(c) for c in costs_sorted],
    )


async def add_vehicle_cost(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    req: CarrozVehicleCostCreate,
) -> CarrozVehicleCost:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    cost = CarrozVehicleCost(
        workspace_id=workspace_id,
        vehicle_id=vehicle.id,
        category=req.category,
        description=req.description.strip(),
        amount_cents=req.amount_cents,
        incurred_at=req.incurred_at or date.today(),
        supplier_pessoa_id=req.supplier_pessoa_id,
    )
    session.add(cost)
    await session.flush()
    await session.refresh(cost)
    return cost


async def delete_vehicle_cost(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    cost_id: uuid.UUID,
) -> None:
    stmt = select(CarrozVehicleCost).where(
        CarrozVehicleCost.workspace_id == workspace_id,
        CarrozVehicleCost.vehicle_id == vehicle_id,
        CarrozVehicleCost.id == cost_id,
    )
    cost = (await session.execute(stmt)).scalar_one_or_none()
    if not cost:
        raise NotFoundException(message="Lançamento de custo não encontrado.")
    await session.delete(cost)
    await session.flush()


# ---------------------------------------------------------------------------
# Leads e Propostas
# ---------------------------------------------------------------------------


def _format_vehicle_label(vehicle: CarrozVehicle | None) -> str | None:
    if vehicle is None:
        return None
    parts = [
        normalize_vehicle_brand(vehicle.brand),
        normalize_vehicle_model(vehicle.model),
        str(vehicle.model_year),
    ]
    return " ".join(p for p in parts if p)


async def _find_or_create_customer_pessoa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    name: str,
    phone: str | None = None,
    email: str | None = None,
    doc_num: str | None = None,
) -> PessoasPerson:
    clean_doc = "".join(ch for ch in (doc_num or "") if ch.isdigit()) or None
    if clean_doc:
        existing_doc = (
            await session.execute(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.doc_num == clean_doc,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
        ).scalar_one_or_none()
        if existing_doc is not None:
            if not existing_doc.is_customer:
                existing_doc.is_customer = True
                session.add(existing_doc)
                await session.flush()
            return existing_doc

    person_read = await pessoas_service.create_person(
        session,
        workspace_id,
        PessoasPersonCreate(
            name=name.strip(),
            doc_num=clean_doc,
            ct_main_email=email.strip().lower() if email else None,
            ct_whatsapp_phone=phone.strip() if phone else None,
            ct_mobile_phone=phone.strip() if phone else None,
            is_customer=True,
        ),
        auto_link_contact=False,
    )
    person = await session.get(PessoasPerson, person_read.id)
    assert person is not None
    return person


async def list_leads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    stage: str | None = None,
    q: str | None = None,
) -> list[CarrozLeadResponse]:
    stmt = select(CarrozLead).where(CarrozLead.workspace_id == workspace_id)
    if stage and stage.strip():
        stmt = stmt.where(CarrozLead.stage == stage.strip())
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(CarrozLead.name).like(term)
            | func.lower(CarrozLead.phone).like(term)
            | func.lower(func.coalesce(CarrozLead.email, "")).like(term)
        )
    stmt = stmt.order_by(CarrozLead.created_at.desc())
    leads = list((await session.execute(stmt)).scalars().all())
    veh_ids = {ld.vehicle_id for ld in leads if ld.vehicle_id is not None}
    vehicles_map: dict[uuid.UUID, CarrozVehicle] = {}
    if veh_ids:
        v_rows = (
            await session.execute(
                select(CarrozVehicle)
                .options(selectinload(CarrozVehicle.external_source))
                .where(CarrozVehicle.id.in_(veh_ids))
            )
        ).scalars().all()
        vehicles_map = {v.id: v for v in v_rows}

    return [
        CarrozLeadResponse(
            id=ld.id,
            workspace_id=ld.workspace_id,
            store_id=ld.store_id,
            vehicle_id=ld.vehicle_id,
            vehicle_label=_format_vehicle_label(vehicles_map.get(ld.vehicle_id))
            if ld.vehicle_id
            else None,
            vehicle_external_url=vehicles_map[ld.vehicle_id].external_url
            if ld.vehicle_id and ld.vehicle_id in vehicles_map
            else None,
            vehicle_external_seller_name=vehicles_map[ld.vehicle_id].external_seller_name
            if ld.vehicle_id and ld.vehicle_id in vehicles_map
            else None,
            vehicle_external_seller_contact=vehicles_map[ld.vehicle_id].external_seller_contact
            if ld.vehicle_id and ld.vehicle_id in vehicles_map
            else None,
            vehicle_external_seller_type=vehicles_map[ld.vehicle_id].external_seller_type
            if ld.vehicle_id and ld.vehicle_id in vehicles_map
            else None,
            vehicle_external_location=vehicles_map[ld.vehicle_id].external_location
            if ld.vehicle_id and ld.vehicle_id in vehicles_map
            else None,
            external_source_summary=_format_external_source_summary(
                vehicles_map[ld.vehicle_id].external_source
            )
            if ld.vehicle_id and ld.vehicle_id in vehicles_map
            else None,
            pessoa_id=ld.pessoa_id,
            name=ld.name,
            phone=ld.phone,
            email=ld.email,
            message=ld.message,
            source=ld.source,
            stage=ld.stage,
            created_at=ld.created_at,
            updated_at=ld.updated_at,
        )
        for ld in leads
    ]


async def create_lead(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozLeadCreate,
) -> CarrozLeadResponse:
    store = await get_or_create_workspace_store(session, workspace_id)
    vehicle: CarrozVehicle | None = None
    if req.vehicle_id is not None:
        vehicle = await _load_vehicle_or_404(session, workspace_id, req.vehicle_id)

    pessoa_id = req.pessoa_id
    if pessoa_id is not None:
        p = await session.get(PessoasPerson, pessoa_id)
        if not p or p.workspace_id != workspace_id or p.is_trashed:
            raise NotFoundException(message="Pessoa informada não encontrada neste workspace.")
    elif req.link_person:
        person = await _find_or_create_customer_pessoa(
            session,
            workspace_id,
            name=req.name,
            phone=req.phone,
            email=req.email,
        )
        pessoa_id = person.id

    lead = CarrozLead(
        workspace_id=workspace_id,
        store_id=store.id,
        vehicle_id=vehicle.id if vehicle else None,
        pessoa_id=pessoa_id,
        name=req.name.strip(),
        phone=req.phone.strip(),
        email=req.email.strip().lower() if req.email else None,
        message=req.message.strip() if req.message else None,
        source=req.source,
        stage=req.stage,
    )
    session.add(lead)
    await session.flush()
    await session.refresh(lead)
    return CarrozLeadResponse(
        id=lead.id,
        workspace_id=lead.workspace_id,
        store_id=lead.store_id,
        vehicle_id=lead.vehicle_id,
        vehicle_label=_format_vehicle_label(vehicle),
        vehicle_external_url=vehicle.external_url if vehicle else None,
        vehicle_external_seller_name=vehicle.external_seller_name if vehicle else None,
        vehicle_external_seller_contact=vehicle.external_seller_contact if vehicle else None,
        vehicle_external_seller_type=vehicle.external_seller_type if vehicle else None,
        vehicle_external_location=vehicle.external_location if vehicle else None,
        external_source_summary=_format_external_source_summary(vehicle.external_source)
        if vehicle
        else None,
        pessoa_id=lead.pessoa_id,
        name=lead.name,
        phone=lead.phone,
        email=lead.email,
        message=lead.message,
        source=lead.source,
        stage=lead.stage,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
    )


async def update_lead(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    req: CarrozLeadUpdate,
) -> CarrozLeadResponse:
    stmt = select(CarrozLead).where(
        CarrozLead.workspace_id == workspace_id,
        CarrozLead.id == lead_id,
    )
    lead = (await session.execute(stmt)).scalar_one_or_none()
    if not lead:
        raise NotFoundException(message="Lead não encontrado.")

    data = req.model_dump(exclude_unset=True)
    if "vehicle_id" in data and data["vehicle_id"] is not None:
        await _load_vehicle_or_404(session, workspace_id, data["vehicle_id"])
    if "pessoa_id" in data and data["pessoa_id"] is not None:
        p = await session.get(PessoasPerson, data["pessoa_id"])
        if not p or p.workspace_id != workspace_id or p.is_trashed:
            raise NotFoundException(message="Pessoa informada não encontrada neste workspace.")

    for field, val in data.items():
        if isinstance(val, str):
            val = val.strip() or None
        setattr(lead, field, val)
    session.add(lead)
    await session.flush()
    await session.refresh(lead)

    vehicle = (
        await _load_vehicle_or_404(session, workspace_id, lead.vehicle_id)
        if lead.vehicle_id
        else None
    )
    return CarrozLeadResponse(
        id=lead.id,
        workspace_id=lead.workspace_id,
        store_id=lead.store_id,
        vehicle_id=lead.vehicle_id,
        vehicle_label=_format_vehicle_label(vehicle),
        vehicle_external_url=vehicle.external_url if vehicle else None,
        vehicle_external_seller_name=vehicle.external_seller_name if vehicle else None,
        vehicle_external_seller_contact=vehicle.external_seller_contact if vehicle else None,
        vehicle_external_seller_type=vehicle.external_seller_type if vehicle else None,
        vehicle_external_location=vehicle.external_location if vehicle else None,
        external_source_summary=_format_external_source_summary(vehicle.external_source)
        if vehicle
        else None,
        pessoa_id=lead.pessoa_id,
        name=lead.name,
        phone=lead.phone,
        email=lead.email,
        message=lead.message,
        source=lead.source,
        stage=lead.stage,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
    )


async def delete_lead(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> None:
    stmt = select(CarrozLead).where(
        CarrozLead.workspace_id == workspace_id,
        CarrozLead.id == lead_id,
    )
    lead = (await session.execute(stmt)).scalar_one_or_none()
    if not lead:
        raise NotFoundException(message="Lead não encontrado.")
    await session.delete(lead)
    await session.flush()


async def list_proposals(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    vehicle_id: uuid.UUID | None = None,
) -> list[CarrozProposalResponse]:
    stmt = select(CarrozProposal).where(CarrozProposal.workspace_id == workspace_id)
    if status_filter and status_filter.strip():
        stmt = stmt.where(CarrozProposal.status == status_filter.strip())
    if vehicle_id is not None:
        stmt = stmt.where(CarrozProposal.vehicle_id == vehicle_id)
    stmt = stmt.order_by(CarrozProposal.created_at.desc())
    proposals = list((await session.execute(stmt)).scalars().all())

    veh_ids = {pr.vehicle_id for pr in proposals}
    lead_ids = {pr.lead_id for pr in proposals if pr.lead_id is not None}
    vehicles_map: dict[uuid.UUID, CarrozVehicle] = {}
    leads_map: dict[uuid.UUID, CarrozLead] = {}
    if veh_ids:
        v_rows = (
            await session.execute(
                select(CarrozVehicle)
                .options(selectinload(CarrozVehicle.external_source))
                .where(CarrozVehicle.id.in_(veh_ids))
            )
        ).scalars().all()
        vehicles_map = {v.id: v for v in v_rows}
    if lead_ids:
        l_rows = (
            await session.execute(select(CarrozLead).where(CarrozLead.id.in_(lead_ids)))
        ).scalars().all()
        leads_map = {ld.id: ld for ld in l_rows}

    return [
        CarrozProposalResponse(
            id=pr.id,
            workspace_id=pr.workspace_id,
            store_id=pr.store_id,
            vehicle_id=pr.vehicle_id,
            vehicle_label=_format_vehicle_label(vehicles_map.get(pr.vehicle_id)),
            vehicle_external_url=vehicles_map[pr.vehicle_id].external_url
            if pr.vehicle_id in vehicles_map
            else None,
            vehicle_external_seller_name=vehicles_map[pr.vehicle_id].external_seller_name
            if pr.vehicle_id in vehicles_map
            else None,
            vehicle_external_seller_contact=vehicles_map[pr.vehicle_id].external_seller_contact
            if pr.vehicle_id in vehicles_map
            else None,
            vehicle_external_seller_type=vehicles_map[pr.vehicle_id].external_seller_type
            if pr.vehicle_id in vehicles_map
            else None,
            vehicle_external_location=vehicles_map[pr.vehicle_id].external_location
            if pr.vehicle_id in vehicles_map
            else None,
            external_source_summary=_format_external_source_summary(
                vehicles_map[pr.vehicle_id].external_source
            )
            if pr.vehicle_id in vehicles_map
            else None,
            lead_id=pr.lead_id,
            lead_name=leads_map[pr.lead_id].name if pr.lead_id and pr.lead_id in leads_map else None,
            offered_price_cents=pr.offered_price_cents,
            financing_requested=pr.financing_requested,
            has_trade_in=pr.has_trade_in,
            trade_in_description=pr.trade_in_description,
            trade_in_year=pr.trade_in_year,
            trade_in_mileage_km=pr.trade_in_mileage_km,
            trade_in_estimated_cents=pr.trade_in_estimated_cents,
            status=pr.status,
            notes=pr.notes,
            created_at=pr.created_at,
            updated_at=pr.updated_at,
        )
        for pr in proposals
    ]


async def create_proposal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozProposalCreate,
) -> CarrozProposalResponse:
    vehicle = await _load_vehicle_or_404(session, workspace_id, req.vehicle_id)
    lead: CarrozLead | None = None
    if req.lead_id is not None:
        lead = (
            await session.execute(
                select(CarrozLead).where(
                    CarrozLead.workspace_id == workspace_id,
                    CarrozLead.id == req.lead_id,
                )
            )
        ).scalar_one_or_none()
        if not lead:
            raise NotFoundException(message="Lead informado não encontrado.")

    proposal = CarrozProposal(
        workspace_id=workspace_id,
        store_id=vehicle.store_id,
        vehicle_id=vehicle.id,
        lead_id=lead.id if lead else None,
        offered_price_cents=req.offered_price_cents,
        financing_requested=req.financing_requested,
        has_trade_in=req.has_trade_in,
        trade_in_description=req.trade_in_description.strip() if req.trade_in_description else None,
        trade_in_year=req.trade_in_year,
        trade_in_mileage_km=req.trade_in_mileage_km,
        trade_in_estimated_cents=req.trade_in_estimated_cents,
        status="pending",
        notes=req.notes.strip() if req.notes else None,
    )
    session.add(proposal)
    await session.flush()
    await session.refresh(proposal)
    return CarrozProposalResponse(
        id=proposal.id,
        workspace_id=proposal.workspace_id,
        store_id=proposal.store_id,
        vehicle_id=proposal.vehicle_id,
        vehicle_label=_format_vehicle_label(vehicle),
        vehicle_external_url=vehicle.external_url,
        vehicle_external_seller_name=vehicle.external_seller_name,
        vehicle_external_seller_contact=vehicle.external_seller_contact,
        vehicle_external_seller_type=vehicle.external_seller_type,
        vehicle_external_location=vehicle.external_location,
        external_source_summary=_format_external_source_summary(vehicle.external_source),
        lead_id=proposal.lead_id,
        lead_name=lead.name if lead else None,
        offered_price_cents=proposal.offered_price_cents,
        financing_requested=proposal.financing_requested,
        has_trade_in=proposal.has_trade_in,
        trade_in_description=proposal.trade_in_description,
        trade_in_year=proposal.trade_in_year,
        trade_in_mileage_km=proposal.trade_in_mileage_km,
        trade_in_estimated_cents=proposal.trade_in_estimated_cents,
        status=proposal.status,
        notes=proposal.notes,
        created_at=proposal.created_at,
        updated_at=proposal.updated_at,
    )


async def update_proposal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    req: CarrozProposalUpdate,
) -> CarrozProposalResponse:
    stmt = select(CarrozProposal).where(
        CarrozProposal.workspace_id == workspace_id,
        CarrozProposal.id == proposal_id,
    )
    proposal = (await session.execute(stmt)).scalar_one_or_none()
    if not proposal:
        raise NotFoundException(message="Proposta não encontrada.")

    for field, val in req.model_dump(exclude_unset=True).items():
        if isinstance(val, str):
            val = val.strip() or None
        setattr(proposal, field, val)
    session.add(proposal)
    await session.flush()
    await session.refresh(proposal)

    vehicle = await _load_vehicle_or_404(session, workspace_id, proposal.vehicle_id)
    lead = await session.get(CarrozLead, proposal.lead_id) if proposal.lead_id else None
    return CarrozProposalResponse(
        id=proposal.id,
        workspace_id=proposal.workspace_id,
        store_id=proposal.store_id,
        vehicle_id=proposal.vehicle_id,
        vehicle_label=_format_vehicle_label(vehicle),
        vehicle_external_url=vehicle.external_url,
        vehicle_external_seller_name=vehicle.external_seller_name,
        vehicle_external_seller_contact=vehicle.external_seller_contact,
        vehicle_external_seller_type=vehicle.external_seller_type,
        vehicle_external_location=vehicle.external_location,
        external_source_summary=_format_external_source_summary(vehicle.external_source),
        lead_id=proposal.lead_id,
        lead_name=lead.name if lead else None,
        offered_price_cents=proposal.offered_price_cents,
        financing_requested=proposal.financing_requested,
        has_trade_in=proposal.has_trade_in,
        trade_in_description=proposal.trade_in_description,
        trade_in_year=proposal.trade_in_year,
        trade_in_mileage_km=proposal.trade_in_mileage_km,
        trade_in_estimated_cents=proposal.trade_in_estimated_cents,
        status=proposal.status,
        notes=proposal.notes,
        created_at=proposal.created_at,
        updated_at=proposal.updated_at,
    )


# ---------------------------------------------------------------------------
# Fechamento de Venda (Comissão Fixa Manual + Troca Automática em Preparação)
# ---------------------------------------------------------------------------


async def _serialize_sale(
    session: AsyncSession,
    sale: CarrozSale,
) -> CarrozSaleResponse:
    vehicle = await _load_vehicle_or_404(session, sale.workspace_id, sale.vehicle_id)
    _, total_cost, _ = _compute_vehicle_financials(vehicle)
    net_margin = int(sale.sale_price_cents) - total_cost - int(sale.commission_cents or 0)
    buyer = await session.get(PessoasPerson, sale.buyer_pessoa_id)
    seller = (
        await session.get(PessoasPerson, sale.seller_pessoa_id)
        if sale.seller_pessoa_id
        else None
    )
    trade_in_resp: CarrozVehicleResponse | None = None
    if sale.trade_in_vehicle_id is not None:
        trade_veh = await _load_vehicle_or_404(session, sale.workspace_id, sale.trade_in_vehicle_id)
        trade_in_resp = map_vehicle_to_response(trade_veh)

    return CarrozSaleResponse(
        id=sale.id,
        workspace_id=sale.workspace_id,
        store_id=sale.store_id,
        vehicle_id=sale.vehicle_id,
        vehicle_label=_format_vehicle_label(vehicle),
        buyer_pessoa_id=sale.buyer_pessoa_id,
        buyer_name=buyer.name if buyer else None,
        seller_pessoa_id=sale.seller_pessoa_id,
        seller_name=seller.name if seller else None,
        proposal_id=sale.proposal_id,
        sale_price_cents=sale.sale_price_cents,
        commission_cents=sale.commission_cents,
        total_cost_cents=total_cost,
        net_margin_cents=net_margin,
        payment_method=sale.payment_method,
        has_trade_in=sale.has_trade_in,
        trade_in_value_cents=sale.trade_in_value_cents,
        trade_in_vehicle_id=sale.trade_in_vehicle_id,
        trade_in_vehicle=trade_in_resp,
        sold_at=sale.sold_at,
        notes=sale.notes,
        created_at=sale.created_at,
    )


async def list_sales(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[CarrozSaleResponse]:
    stmt = (
        select(CarrozSale)
        .where(CarrozSale.workspace_id == workspace_id)
        .order_by(CarrozSale.sold_at.desc())
    )
    sales = list((await session.execute(stmt)).scalars().all())
    return [await _serialize_sale(session, s) for s in sales]


async def close_vehicle_sale(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    req: CarrozSaleCreate,
) -> CarrozSaleResponse:
    vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle_id)
    is_own_stock = vehicle.external_source_id is None or bool(
        vehicle.external_source and vehicle.external_source.is_own_stock
    )
    if not is_own_stock:
        raise AppException(
            message="Só é possível fechar venda de veículos do estoque próprio.",
            status_code=422,
            code="EXTERNAL_VEHICLE_SALE_NOT_ALLOWED",
        )
    if vehicle.status == "sold":
        raise AppException(
            message="Este veículo já foi vendido.",
            status_code=409,
            code="VEHICLE_ALREADY_SOLD",
        )

    existing_sale = (
        await session.execute(select(CarrozSale).where(CarrozSale.vehicle_id == vehicle.id))
    ).scalar_one_or_none()
    if existing_sale is not None:
        raise AppException(
            message="Já existe uma venda registrada para este veículo.",
            status_code=409,
            code="SALE_ALREADY_EXISTS",
        )

    if req.buyer_pessoa_id is not None:
        buyer = await session.get(PessoasPerson, req.buyer_pessoa_id)
        if not buyer or buyer.workspace_id != workspace_id or buyer.is_trashed:
            raise NotFoundException(message="Comprador não encontrado em Pessoas deste workspace.")
        buyer_id = buyer.id
    elif req.buyer_name and req.buyer_name.strip():
        buyer = await _find_or_create_customer_pessoa(
            session,
            workspace_id,
            name=req.buyer_name,
            phone=req.buyer_phone,
            email=req.buyer_email,
            doc_num=req.buyer_doc_num,
        )
        buyer_id = buyer.id
    else:
        raise AppException(
            message="Informe o comprador (buyer_pessoa_id ou buyer_name).",
            status_code=400,
            code="BUYER_REQUIRED",
        )

    if req.seller_pessoa_id is not None:
        seller = await session.get(PessoasPerson, req.seller_pessoa_id)
        if not seller or seller.workspace_id != workspace_id or seller.is_trashed:
            raise NotFoundException(message="Vendedor não encontrado em Pessoas deste workspace.")

    proposal: CarrozProposal | None = None
    if req.proposal_id is not None:
        proposal = (
            await session.execute(
                select(CarrozProposal).where(
                    CarrozProposal.workspace_id == workspace_id,
                    CarrozProposal.id == req.proposal_id,
                    CarrozProposal.vehicle_id == vehicle.id,
                )
            )
        ).scalar_one_or_none()
        if not proposal:
            raise NotFoundException(message="Proposta informada não encontrada para este veículo.")

    sale = CarrozSale(
        workspace_id=workspace_id,
        store_id=vehicle.store_id,
        vehicle_id=vehicle.id,
        buyer_pessoa_id=buyer_id,
        seller_pessoa_id=req.seller_pessoa_id,
        proposal_id=proposal.id if proposal else None,
        sale_price_cents=req.sale_price_cents,
        commission_cents=req.commission_cents,
        payment_method=req.payment_method.strip(),
        has_trade_in=req.trade_in is not None,
        trade_in_value_cents=req.trade_in.evaluated_value_cents if req.trade_in else None,
        sold_at=req.sold_at or datetime.now(UTC),
        notes=req.notes.strip() if req.notes else None,
    )
    session.add(sale)
    await session.flush()

    vehicle.status = "sold"
    session.add(vehicle)

    if proposal is not None:
        proposal.status = "accepted"
        session.add(proposal)
        if proposal.lead_id is not None:
            lead = await session.get(CarrozLead, proposal.lead_id)
            if lead is not None:
                lead.stage = "won"
                session.add(lead)

    if req.trade_in is not None:
        ti = req.trade_in
        ti_brand = normalize_vehicle_brand(ti.brand)
        ti_model = normalize_vehicle_model(ti.model)
        ti_version = normalize_vehicle_version(ti.version)
        ti_slug = await generate_unique_slug(
            session,
            CarrozVehicle,
            raw_value=f"{ti_brand}-{ti_model}-{ti.model_year}",
            scope_filters=(CarrozVehicle.store_id == vehicle.store_id,),
            fallback="veiculo-troca",
            max_length=180,
        )
        trade_vehicle = CarrozVehicle(
            workspace_id=workspace_id,
            store_id=vehicle.store_id,
            slug=ti_slug,
            status="preparation",
            vehicle_type=ti.vehicle_type,
            brand=ti_brand,
            model=ti_model,
            version=ti_version,
            manufacture_year=ti.manufacture_year,
            model_year=ti.model_year,
            color=ti.color.strip() if ti.color else None,
            fuel=ti.fuel.strip() if ti.fuel else None,
            transmission=ti.transmission.strip() if ti.transmission else None,
            mileage_km=ti.mileage_km,
            plate=ti.plate.strip().upper() if ti.plate else None,
            fipe_code=ti.fipe_code.strip() if ti.fipe_code else None,
            fipe_price_cents=ti.fipe_price_cents,
            asking_price_cents=ti.asking_price_cents if ti.asking_price_cents is not None else ti.evaluated_value_cents,
            acquisition_cost_cents=ti.evaluated_value_cents,
            origin_sale_id=sale.id,
        )
        session.add(trade_vehicle)
        await session.flush()
        sale.trade_in_vehicle_id = trade_vehicle.id
        session.add(sale)

    await session.flush()
    await session.refresh(sale)
    return await _serialize_sale(session, sale)


# ---------------------------------------------------------------------------
# Endpoints Públicos (Marketplace, Revenda /<slug>, Detalhe, Fotos, Lead, Signup)
# ---------------------------------------------------------------------------


def _normalize_brand_label(raw: str) -> str:
    return normalize_vehicle_brand(raw)


def _map_public_store_card(store: CarrozStore, available_count: int = 0) -> CarrozPublicStoreCard:
    return CarrozPublicStoreCard(
        id=store.id,
        name=store.name,
        slug=store.slug,
        whatsapp=store.whatsapp,
        phone=store.phone,
        city=store.city,
        state=store.state,
        address=store.address,
        description=store.description,
        logo_url=f"/api/v1/public/carroz/stores/{store.slug}/logo" if store.logo_file_id else None,
        available_count=available_count,
    )


def _map_public_vehicle_card(
    vehicle: CarrozVehicle,
    store: CarrozStore,
) -> CarrozPublicVehicleCard:
    photos_sorted = sorted(
        vehicle.photos or [],
        key=lambda p: (0 if p.is_cover else 1, p.sort_order, p.created_at),
    )
    cover_url = f"/api/v1/public/carroz/photos/{photos_sorted[0].id}" if photos_sorted else None
    return CarrozPublicVehicleCard(
        id=vehicle.id,
        slug=vehicle.slug,
        vehicle_type=vehicle.vehicle_type,
        brand=vehicle.brand,
        model=vehicle.model,
        version=vehicle.version,
        manufacture_year=vehicle.manufacture_year,
        model_year=vehicle.model_year,
        color=vehicle.color,
        fuel=vehicle.fuel,
        transmission=vehicle.transmission,
        mileage_km=vehicle.mileage_km,
        fipe_price_cents=vehicle.fipe_price_cents,
        asking_price_cents=vehicle.asking_price_cents,
        cover_photo_url=cover_url,
        store_name=store.name,
        store_slug=store.slug,
        store_city=store.city,
        store_state=store.state,
        store_whatsapp=store.whatsapp,
        published_at=vehicle.published_at,
    )


async def get_public_marketplace(
    session: AsyncSession,
    *,
    q: str | None = None,
    brand: str | None = None,
    city: str | None = None,
    state: str | None = None,
    min_price_cents: int | None = None,
    max_price_cents: int | None = None,
    min_year: int | None = None,
    max_year: int | None = None,
    sort: str = "recent",
    page: int = 1,
    page_size: int = 24,
) -> CarrozPublicMarketplaceResponse:
    base_stmt = (
        select(CarrozVehicle, CarrozStore)
        .join(CarrozStore, CarrozVehicle.store_id == CarrozStore.id)
        .options(selectinload(CarrozVehicle.photos))
        .where(
            CarrozStore.status == "active",
            CarrozStore.is_marketplace_visible.is_(True),
            CarrozVehicle.status == "available",
            ~exists(
                select(1).where(
                    CarrozExternalSource.id == CarrozVehicle.external_source_id,
                    CarrozExternalSource.platform_hint == "olx",
                )
            ),
        )
    )

    # Facetas gerais disponíveis no marketplace
    all_rows = (await session.execute(base_stmt)).all()
    brands_by_key: dict[str, str] = {}
    for v, _ in all_rows:
        if v.brand and v.brand.strip():
            norm = _normalize_brand_label(v.brand)
            brands_by_key.setdefault(norm.lower(), norm)
    all_brands = sorted(brands_by_key.values(), key=lambda s: s.lower())
    all_states = sorted({s.state for _, s in all_rows if s.state})

    stmt = base_stmt
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(CarrozVehicle.brand).like(term)
            | func.lower(CarrozVehicle.model).like(term)
            | func.lower(func.coalesce(CarrozVehicle.version, "")).like(term)
            | func.lower(CarrozStore.name).like(term)
        )
    if brand and brand.strip():
        norm_brand = _normalize_brand_label(brand)
        brand_variants = {brand.strip().lower(), norm_brand.lower()}
        if norm_brand == "CITROËN":
            brand_variants.add("citroen")
        if norm_brand == "MERCEDES-BENZ":
            brand_variants.add("mercedes")
        stmt = stmt.where(func.lower(CarrozVehicle.brand).in_(brand_variants))
    if city and city.strip():
        stmt = stmt.where(func.lower(func.coalesce(CarrozStore.city, "")) == city.strip().lower())
    if state and state.strip():
        stmt = stmt.where(func.upper(func.coalesce(CarrozStore.state, "")) == state.strip().upper())
    if min_price_cents is not None:
        stmt = stmt.where(CarrozVehicle.asking_price_cents >= min_price_cents)
    if max_price_cents is not None:
        stmt = stmt.where(CarrozVehicle.asking_price_cents <= max_price_cents)
    if min_year is not None:
        stmt = stmt.where(CarrozVehicle.model_year >= min_year)
    if max_year is not None:
        stmt = stmt.where(CarrozVehicle.model_year <= max_year)

    has_photo_rank = case(
        (exists(select(1).where(CarrozVehiclePhoto.vehicle_id == CarrozVehicle.id)), 0),
        else_=1,
    )

    if sort == "price_asc":
        stmt = stmt.order_by(CarrozVehicle.asking_price_cents.asc(), CarrozVehicle.created_at.desc())
    elif sort == "price_desc":
        stmt = stmt.order_by(CarrozVehicle.asking_price_cents.desc(), CarrozVehicle.created_at.desc())
    elif sort == "mileage_asc":
        stmt = stmt.order_by(CarrozVehicle.mileage_km.asc(), CarrozVehicle.created_at.desc())
    else:
        stmt = stmt.order_by(
            has_photo_rank.asc(),
            CarrozVehicle.published_at.desc().nullslast(),
            CarrozVehicle.created_at.desc(),
        )

    filtered_rows = (await session.execute(stmt)).all()
    total = len(filtered_rows)
    safe_page = max(1, page)
    safe_size = min(60, max(1, page_size))
    start = (safe_page - 1) * safe_size
    sliced = filtered_rows[start : start + safe_size]

    return CarrozPublicMarketplaceResponse(
        total=total,
        page=safe_page,
        page_size=safe_size,
        items=[_map_public_vehicle_card(v, s) for v, s in sliced],
        brands=all_brands,
        states=all_states,
    )


async def get_public_store_detail(
    session: AsyncSession,
    slug: str,
) -> CarrozPublicStoreDetailResponse:
    clean_slug = slug.strip().lower()
    store = (
        await session.execute(
            select(CarrozStore).where(
                CarrozStore.slug == clean_slug,
                CarrozStore.status == "active",
            )
        )
    ).scalar_one_or_none()
    if not store:
        raise NotFoundException(message="Revenda não encontrada.")

    has_photo_rank = case(
        (exists(select(1).where(CarrozVehiclePhoto.vehicle_id == CarrozVehicle.id)), 0),
        else_=1,
    )
    vehicles = list(
        (
            await session.execute(
                select(CarrozVehicle)
                .options(selectinload(CarrozVehicle.photos))
                .where(
                    CarrozVehicle.store_id == store.id,
                    CarrozVehicle.status == "available",
                    ~exists(
                        select(1).where(
                            CarrozExternalSource.id == CarrozVehicle.external_source_id,
                            CarrozExternalSource.platform_hint == "olx",
                        )
                    ),
                )
                .order_by(
                    has_photo_rank.asc(),
                    CarrozVehicle.published_at.desc().nullslast(),
                    CarrozVehicle.created_at.desc(),
                )
            )
        ).scalars().all()
    )
    return CarrozPublicStoreDetailResponse(
        store=_map_public_store_card(store, available_count=len(vehicles)),
        vehicles=[_map_public_vehicle_card(v, store) for v in vehicles],
    )


async def get_public_vehicle_detail(
    session: AsyncSession,
    store_slug: str,
    vehicle_slug: str,
) -> CarrozPublicVehicleDetailResponse:
    store = (
        await session.execute(
            select(CarrozStore).where(
                CarrozStore.slug == store_slug.strip().lower(),
                CarrozStore.status == "active",
            )
        )
    ).scalar_one_or_none()
    if not store:
        raise NotFoundException(message="Revenda não encontrada.")

    vehicle = (
        await session.execute(
            select(CarrozVehicle)
            .options(selectinload(CarrozVehicle.photos))
            .where(
                CarrozVehicle.store_id == store.id,
                CarrozVehicle.slug == vehicle_slug.strip().lower(),
                CarrozVehicle.status == "available",
                ~exists(
                    select(1).where(
                        CarrozExternalSource.id == CarrozVehicle.external_source_id,
                        CarrozExternalSource.platform_hint == "olx",
                    )
                ),
            )
        )
    ).scalar_one_or_none()
    if not vehicle:
        raise NotFoundException(message="Veículo não encontrado ou indisponível.")

    photos_sorted = sorted(
        vehicle.photos or [],
        key=lambda p: (0 if p.is_cover else 1, p.sort_order, p.created_at),
    )
    return CarrozPublicVehicleDetailResponse(
        vehicle=_map_public_vehicle_card(vehicle, store),
        fipe_code=vehicle.fipe_code,
        fipe_reference_month=vehicle.fipe_reference_month,
        description=vehicle.description,
        photos=[f"/api/v1/public/carroz/photos/{p.id}" for p in photos_sorted],
        store=_map_public_store_card(store),
    )


async def resolve_workspace_photo_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    photo_id: uuid.UUID,
) -> StoredFile:
    stmt = (
        select(CarrozVehiclePhoto)
        .join(CarrozVehicle, CarrozVehiclePhoto.vehicle_id == CarrozVehicle.id)
        .where(
            CarrozVehiclePhoto.id == photo_id,
            CarrozVehicle.workspace_id == workspace_id,
        )
    )
    photo = (await session.execute(stmt)).scalar_one_or_none()
    if not photo:
        raise NotFoundException(message="Foto do veículo não encontrada neste workspace.")
    return await get_stored_file(session, photo.stored_file_id)


async def resolve_workspace_store_logo_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> StoredFile:
    store = (
        await session.execute(
            select(CarrozStore).where(CarrozStore.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    if not store or not store.logo_file_id:
        raise NotFoundException(message="Logo da revenda não encontrado neste workspace.")
    return await get_stored_file(session, store.logo_file_id)


async def list_carroz_pessoas(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[CarrozPessoaOptionResponse]:
    rows = (
        await session.scalars(
            select(PessoasPerson)
            .where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
            )
            .order_by(PessoasPerson.name.asc())
        )
    ).all()
    return [CarrozPessoaOptionResponse.model_validate(p) for p in rows]


def _is_carroz_only_member(member: WorkspaceMember, owner_id: uuid.UUID) -> bool:
    if member.user_id == owner_id or member.role == WorkspaceRole.OWNER:
        return False
    return normalize_allowed_modules(member.allowed_modules) == ["carroz"]


def _build_carroz_user_response(
    member: WorkspaceMember,
    user: User,
    person: PessoasPerson | None,
) -> CarrozUserResponse:
    suspended = bool(
        person is not None and (person.is_trashed or person.status in ("blocked", "inactive"))
    )
    return CarrozUserResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        whatsapp_phone=person.ct_whatsapp_phone if person is not None else None,
        role=member.role,
        access_suspended=suspended,
        person_id=person.id if person is not None else None,
        created_at=member.created_at,
    )


async def list_carroz_users(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[CarrozUserResponse]:
    ws = await get_workspace(session, workspace_id)
    persons_by_user = await sync_workspace_members_with_persons(session, workspace_id)
    stmt = (
        select(WorkspaceMember, User)
        .join(User, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    items: list[CarrozUserResponse] = []
    for member, user in rows:
        if not _is_carroz_only_member(member, ws.owner_id):
            continue
        items.append(_build_carroz_user_response(member, user, persons_by_user.get(user.id)))
    return items


async def create_carroz_user(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozUserCreate,
) -> CarrozUserResponse:
    if req.role == WorkspaceRole.OWNER:
        raise AppException(
            message="Usuários exclusivos do Carroz não podem receber papel Owner.",
            status_code=400,
            code="INVALID_CARROZ_USER_ROLE",
        )
    ws = await get_workspace(session, workspace_id)
    clean_email = req.email.lower().strip()
    existing_user = await get_user_by_email(session, clean_email)
    if existing_user is not None:
        existing_member = (
            await session.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == existing_user.id,
                )
            )
        ).scalar_one_or_none()
        if existing_member is not None:
            if not _is_carroz_only_member(existing_member, ws.owner_id):
                raise ForbiddenException(
                    message="Este e-mail pertence a um usuário interno do SoftForge e não pode ser gerenciado pelo painel Carroz."
                )
            raise AppException(
                message="Este usuário já está cadastrado neste módulo Carroz.",
                status_code=409,
                code="MEMBER_ALREADY_EXISTS",
            )

    added = await add_workspace_member(
        session,
        workspace_id,
        AddMemberRequest(
            email=clean_email,
            role=req.role,
            person_name=req.full_name.strip(),
            person_whatsapp_phone=req.whatsapp_phone.strip() if req.whatsapp_phone else None,
            person_is_employee=True,
            initial_password=req.initial_password,
            allowed_modules=["carroz"],
        ),
    )
    await session.flush()
    return CarrozUserResponse(
        user_id=added.user_id,
        email=str(added.email),
        full_name=added.full_name,
        whatsapp_phone=req.whatsapp_phone.strip() if req.whatsapp_phone else None,
        role=added.role,
        access_suspended=added.access_suspended,
        person_id=added.person_id,
        created_at=added.created_at,
    )


async def _get_carroz_only_member_or_error(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
) -> tuple[Workspace, WorkspaceMember, User, PessoasPerson | None]:
    ws = await get_workspace(session, workspace_id)
    row = (
        await session.execute(
            select(WorkspaceMember, User)
            .join(User, WorkspaceMember.user_id == User.id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == target_user_id,
            )
        )
    ).first()
    if row is None:
        raise NotFoundException(message="Usuário do Carroz não encontrado neste workspace.")
    member, user = row
    if not _is_carroz_only_member(member, ws.owner_id):
        raise ForbiddenException(
            message="Usuários do SoftForge ou proprietário (Owner) só podem ser gerenciados em Pessoas > Usuários do SoftForge."
        )
    person = await session.scalar(
        select(PessoasPerson).where(
            PessoasPerson.workspace_id == workspace_id,
            PessoasPerson.user_id == target_user_id,
        )
    )
    return ws, member, user, person


async def update_carroz_user(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    req: CarrozUserUpdate,
    operator_user: User,
) -> CarrozUserResponse:
    if req.role == WorkspaceRole.OWNER:
        raise AppException(
            message="Usuários exclusivos do Carroz não podem ser promovidos a Owner.",
            status_code=400,
            code="INVALID_CARROZ_USER_ROLE",
        )
    _ws, member, user, person = await _get_carroz_only_member_or_error(
        session, workspace_id, target_user_id
    )

    if req.role is not None:
        await update_workspace_member_role(
            session,
            workspace_id,
            target_user_id,
            UpdateMemberRoleRequest(
                role=req.role,
                allowed_modules=["carroz"],
                reactivate_person_access=(req.suspended is False),
            ),
            operator_user,
        )
        await session.refresh(member)

    if req.full_name is not None:
        clean_name = req.full_name.strip()
        if clean_name:
            user.full_name = clean_name
            session.add(user)
            if person is not None:
                person.name = clean_name
                session.add(person)

    if "whatsapp_phone" in req.model_fields_set and person is not None:
        person.ct_whatsapp_phone = req.whatsapp_phone.strip() if req.whatsapp_phone else None
        session.add(person)

    if req.suspended is not None and person is not None:
        if req.suspended:
            person.status = "inactive"
        else:
            person.status = "active"
            person.is_trashed = False
            person.deleted_at = None
            person.deleted_by_name = None
            person.is_user = True
        session.add(person)

    await session.commit()
    await session.refresh(member)
    await session.refresh(user)
    if person is not None:
        await session.refresh(person)
    return _build_carroz_user_response(member, user, person)


async def reset_carroz_user_password(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    req: CarrozUserResetPasswordRequest,
    operator_user: User,
) -> CarrozUserResponse:
    _ws, member, user, person = await _get_carroz_only_member_or_error(
        session, workspace_id, target_user_id
    )
    await reset_workspace_member_password(
        session,
        workspace_id,
        target_user_id,
        req.new_password,
        operator_user,
    )
    await session.refresh(member)
    await session.refresh(user)
    return _build_carroz_user_response(member, user, person)


async def delete_carroz_user(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
) -> None:
    await _get_carroz_only_member_or_error(session, workspace_id, target_user_id)
    await remove_workspace_member(session, workspace_id, target_user_id)


async def resolve_public_photo_file(
    session: AsyncSession,
    photo_id: uuid.UUID,
) -> StoredFile:
    stmt = (
        select(CarrozVehiclePhoto, CarrozVehicle, CarrozStore)
        .join(CarrozVehicle, CarrozVehiclePhoto.vehicle_id == CarrozVehicle.id)
        .join(CarrozStore, CarrozVehicle.store_id == CarrozStore.id)
        .where(
            CarrozVehiclePhoto.id == photo_id,
            CarrozStore.status == "active",
        )
    )
    row = (await session.execute(stmt)).first()
    if not row:
        raise NotFoundException(message="Foto pública não encontrada.")
    photo = row[0]
    return await get_stored_file(session, photo.stored_file_id)


async def resolve_public_store_logo_file(
    session: AsyncSession,
    store_slug: str,
) -> StoredFile:
    store = (
        await session.execute(
            select(CarrozStore).where(
                CarrozStore.slug == store_slug.strip().lower(),
                CarrozStore.status == "active",
            )
        )
    ).scalar_one_or_none()
    if not store or not store.logo_file_id:
        raise NotFoundException(message="Logo da revenda não encontrado.")
    return await get_stored_file(session, store.logo_file_id)


async def create_public_lead(
    session: AsyncSession,
    req: CarrozPublicLeadCreate,
) -> CarrozPublicLeadResponse:
    store = (
        await session.execute(
            select(CarrozStore).where(
                CarrozStore.slug == req.store_slug.strip().lower(),
                CarrozStore.status == "active",
            )
        )
    ).scalar_one_or_none()
    if not store:
        raise NotFoundException(message="Revenda não encontrada ou indisponível.")

    vehicle: CarrozVehicle | None = None
    if req.vehicle_id is not None:
        vehicle = (
            await session.execute(
                select(CarrozVehicle).where(
                    CarrozVehicle.id == req.vehicle_id,
                    CarrozVehicle.store_id == store.id,
                    CarrozVehicle.status == "available",
                )
            )
        ).scalar_one_or_none()
        if not vehicle:
            raise NotFoundException(message="Veículo não encontrado para esta revenda.")

    lead = CarrozLead(
        workspace_id=store.workspace_id,
        store_id=store.id,
        vehicle_id=vehicle.id if vehicle else None,
        name=req.name.strip(),
        phone=req.phone.strip(),
        email=req.email.strip().lower() if req.email else None,
        message=req.message.strip() if req.message else None,
        source=req.source,
        stage="new",
    )
    session.add(lead)
    await session.flush()

    proposal_id: uuid.UUID | None = None
    if vehicle is not None and (req.offered_price_cents is not None or req.has_trade_in):
        proposal = CarrozProposal(
            workspace_id=store.workspace_id,
            store_id=store.id,
            vehicle_id=vehicle.id,
            lead_id=lead.id,
            offered_price_cents=req.offered_price_cents or vehicle.asking_price_cents,
            financing_requested=req.financing_requested,
            has_trade_in=req.has_trade_in,
            trade_in_description=req.trade_in_description.strip() if req.trade_in_description else None,
            trade_in_year=req.trade_in_year,
            trade_in_mileage_km=req.trade_in_mileage_km,
            trade_in_estimated_cents=req.trade_in_estimated_cents,
            status="pending",
            notes=req.message.strip() if req.message else None,
        )
        session.add(proposal)
        await session.flush()
        proposal_id = proposal.id

    return CarrozPublicLeadResponse(lead_id=lead.id, proposal_id=proposal_id, status="received")


async def public_signup_store(
    session: AsyncSession,
    *,
    full_name: str,
    email: str,
    password: str,
    store_name: str,
    store_slug: str | None = None,
    whatsapp: str | None = None,
    city: str | None = None,
    state: str | None = None,
    cnpj: str | None = None,
) -> tuple[TokenResponse, uuid.UUID, str, CarrozStore]:
    user = await create_user(
        session,
        UserRegisterRequest(
            email=email,
            password=password,
            full_name=full_name.strip(),
        ),
    )
    ws_resp = await create_workspace(
        session,
        user.id,
        WorkspaceCreate(name=store_name.strip()),
    )

    desired_slug = store_slug.strip() if store_slug and store_slug.strip() else store_name.strip()
    clean_desired = slugify_kebab(desired_slug, max_length=120, fallback="revenda")
    if store_slug and store_slug.strip():
        dup = (
            await session.execute(select(CarrozStore).where(CarrozStore.slug == clean_desired))
        ).scalar_one_or_none()
        if dup is not None:
            raise AppException(
                message=f"O endereço '/{clean_desired}' já está em uso por outra revenda.",
                status_code=409,
                code="STORE_SLUG_CONFLICT",
            )
        final_slug = clean_desired
    else:
        final_slug = await generate_unique_slug(
            session,
            CarrozStore,
            raw_value=clean_desired,
            fallback="revenda",
            max_length=120,
        )

    store = CarrozStore(
        workspace_id=ws_resp.id,
        name=store_name.strip(),
        slug=final_slug,
        cnpj=cnpj.strip() if cnpj else None,
        whatsapp=whatsapp.strip() if whatsapp else None,
        email=email.strip().lower(),
        city=city.strip() if city else None,
        state=state.strip().upper()[:10] if state else None,
        status="active",
        is_marketplace_visible=True,
    )
    session.add(store)
    await session.flush()
    await session.refresh(store)

    tokens = await create_tokens_for_user(session, user)
    return tokens, ws_resp.id, ws_resp.slug, store


# ---------------------------------------------------------------------------
# Moderação Superadmin
# ---------------------------------------------------------------------------


async def admin_list_stores(session: AsyncSession) -> list[CarrozAdminStoreRow]:
    stores = list(
        (await session.execute(select(CarrozStore).order_by(CarrozStore.created_at.desc())))
        .scalars()
        .all()
    )
    rows: list[CarrozAdminStoreRow] = []
    for st in stores:
        v_total = (
            await session.execute(
                select(func.count(CarrozVehicle.id)).where(CarrozVehicle.store_id == st.id)
            )
        ).scalar() or 0
        v_avail = (
            await session.execute(
                select(func.count(CarrozVehicle.id)).where(
                    CarrozVehicle.store_id == st.id,
                    CarrozVehicle.status == "available",
                )
            )
        ).scalar() or 0
        rows.append(
            CarrozAdminStoreRow(
                id=st.id,
                workspace_id=st.workspace_id,
                name=st.name,
                slug=st.slug,
                city=st.city,
                state=st.state,
                whatsapp=st.whatsapp,
                status=st.status,
                suspended_reason=st.suspended_reason,
                is_marketplace_visible=st.is_marketplace_visible,
                vehicles_total=int(v_total),
                available_total=int(v_avail),
                created_at=st.created_at,
            )
        )
    return rows


async def admin_moderate_store(
    session: AsyncSession,
    store_id: uuid.UUID,
    *,
    suspend: bool,
    reason: str | None = None,
) -> CarrozStore:
    store = await session.get(CarrozStore, store_id)
    if not store:
        raise NotFoundException(message="Revenda não encontrada.")
    if suspend:
        store.status = "suspended"
        store.suspended_reason = (reason or "Suspensa pela administração.").strip()
    else:
        store.status = "active"
        store.suspended_reason = None
    session.add(store)
    await session.flush()
    await session.refresh(store)
    return store


def ensure_superuser(is_superuser: bool) -> None:
    if not is_superuser:
        raise ForbiddenException(message="Ação restrita a administradores globais.")


# ---------------------------------------------------------------------------
# Vitrines Externas (Agêntico + MCP + Modo Intermediador Privado)
# ---------------------------------------------------------------------------

_MAX_EXTERNAL_VEHICLE_PHOTOS = 12
_MAX_EXTERNAL_PHOTO_BYTES = 10 * 1024 * 1024
_FORBIDDEN_HOST_SUFFIXES = (".localhost", ".local", ".internal")
_DEFAULT_EXTERNAL_PHOTO_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_EXTERNAL_PHOTO_MAX_SIDE_PX = 1600
_EXTERNAL_PHOTO_WEBP_QUALITY = 82
_EXTERNAL_PHOTO_MIN_WIDTH = 200
_EXTERNAL_PHOTO_MIN_HEIGHT = 150
_EXTERNAL_PHOTO_CONCURRENCY = 4
_EXTERNAL_BACKFILL_PAGE_CONCURRENCY = 4
_IGNORED_IMAGE_URL_PATTERNS = (
    "/logo",
    "logo.",
    "favicon",
    "/fav.",
    "whatsapp",
    "sprite",
    "social-share",
    "/fabricantes/",
    "static.autocerto.com",
    "static.autoconf.com.br",
    "/partners/",
    "facebook.com/tr",
    "assets.autoconf.net.br/sites/",
    "/images/icons/",
    "/assets/img/",
    "embreve",
    "em-breve",
    "em_breve",
    "sem-foto",
    "sem_foto",
    "semfoto",
    "no-photo",
    "nophoto",
    "placeholder",
    "vehicle-placeholder",
)
_AUTOCERTO_PHOTO_RE = re.compile(
    r"https?://[^\"'<>\s]+autocerto\.com/fotos/\d+/\d+/[^\"'<>\s]+\.(?:jpg|jpeg|png|webp)(?:\?[^\"'<>\s]+)?",
    re.IGNORECASE,
)
_GENERIC_IMAGE_URL_RE = re.compile(
    r"https?://[^\"'<>\s\\]+\.(?:jpg|jpeg|png|webp)(?:\?[^\"'<>\s\\]+)?",
    re.IGNORECASE,
)


def _normalize_source_url(raw: str) -> str:
    candidate = (raw or "").strip()
    if not candidate:
        raise AppException(message="Informe uma URL válida para a vitrine externa.", status_code=400)
    if "://" not in candidate:
        candidate = f"https://{candidate}"
    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise AppException(
            message=f"URL inválida para vitrine externa: {raw}",
            status_code=400,
            code="INVALID_EXTERNAL_SOURCE_URL",
        )
    clean_path = parsed.path or "/"
    normalized = urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            parsed.params,
            parsed.query,
            "",
        )
    )
    return normalized[:500]


def _normalize_optional_feed_url(raw: str | None) -> str | None:
    candidate = (raw or "").strip()
    if not candidate:
        return None
    if "://" not in candidate:
        candidate = f"https://{candidate}"
    try:
        return validate_public_http_url(candidate, max_len=1000)
    except FallbackToAgentRequired as exc:
        raise AppException(
            message=str(exc),
            status_code=422,
            code="INVALID_FEED_URL",
        ) from exc


def _detect_platform_hint(url: str) -> str:
    lower = url.lower()
    if "olx.com.br" in lower:
        return "olx"
    if "/multipla" in lower:
        return "multipla"
    if "/veiculos" in lower:
        return "autocerto"
    if "/estoque" in lower:
        return "autoconf"
    return "generic"


_DEDUP_GENERIC_STORE_WORDS = frozenset(
    {
        "veiculos",
        "veiculo",
        "multimarcas",
        "motors",
        "motor",
        "automoveis",
        "automovel",
        "seminovos",
        "comercio",
        "garagem",
        "loja",
        "revenda",
        "ltda",
        "eireli",
        "me",
        "epp",
        "e",
        "de",
        "da",
        "do",
        "das",
        "dos",
    }
)
_DEDUP_VERSION_STOPWORDS = frozenset(
    {
        "flex",
        "gasolina",
        "etanol",
        "alcool",
        "manual",
        "automatico",
        "automatica",
        "4p",
        "2p",
        "portas",
        "completo",
        "completa",
        "unico",
        "unica",
        "dono",
        "novo",
        "nova",
        "seminovo",
        "seminova",
        "carro",
        "veiculo",
        "ipva",
        "pago",
    }
)


def _normalize_dedup_text(value: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", (value or "").strip())
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", ascii_only).strip().lower()
    return re.sub(r"\s+", " ", cleaned)


def _extract_significant_version_tokens(text: str | None) -> set[str]:
    norm = _normalize_dedup_text(text)
    if not norm:
        return set()
    tokens: set[str] = set()
    for match in re.finditer(r"\b(\d\.\d)\b", (text or "").lower()):
        tokens.add(match.group(1))
    for tok in norm.split():
        if len(tok) < 2 or tok in _DEDUP_VERSION_STOPWORDS or re.fullmatch(r"(?:19|20)\d{2}", tok):
            continue
        tokens.add(tok)
    return tokens


def _extract_dealership_name_tokens(
    names: Iterable[str],
    *,
    city_names: Iterable[str] = (),
) -> list[str]:
    blocked_city_roots = {_normalize_dedup_text(c) for c in city_names if _normalize_dedup_text(c)}
    patterns: list[str] = []
    seen: set[str] = set()
    for raw in names:
        norm_full = _normalize_dedup_text(raw)
        if not norm_full or len(norm_full) < 4:
            continue
        if norm_full not in seen and norm_full not in blocked_city_roots:
            seen.add(norm_full)
            patterns.append(norm_full)

        meaningful = [w for w in norm_full.split() if w not in _DEDUP_GENERIC_STORE_WORDS]
        if meaningful:
            root = " ".join(meaningful).strip()
            if len(root) >= 4 and root not in blocked_city_roots and root not in seen:
                seen.add(root)
                patterns.append(root)
            compact = "".join(meaningful)
            if len(compact) >= 4 and compact not in blocked_city_roots and compact not in seen:
                seen.add(compact)
                patterns.append(compact)
    return patterns


def is_vehicle_fingerprint_match(
    *,
    cand_brand: str,
    cand_model: str,
    cand_version: str | None,
    cand_mfg_year: int | None,
    cand_mod_year: int | None,
    cand_price_cents: int,
    cand_km: int,
    cand_color: str | None,
    cand_plate: str | None,
    existing: CarrozVehicle,
) -> bool:
    """Camada 3 de deduplicação: compara placa completa ou marca+modelo+ano + >=2 sinais fortes."""
    plate_a = _normalize_full_brazilian_plate(cand_plate)
    plate_b = _normalize_full_brazilian_plate(existing.plate)
    if plate_a and plate_b and plate_a == plate_b:
        return True

    if normalize_vehicle_brand(cand_brand) != normalize_vehicle_brand(existing.brand):
        return False
    if normalize_vehicle_model(cand_model) != normalize_vehicle_model(existing.model):
        return False

    cand_years = {y for y in (cand_mfg_year, cand_mod_year) if y and y > 1900}
    exist_years = {y for y in (existing.manufacture_year, existing.model_year) if y and y > 1900}
    if not (cand_years & exist_years):
        return False

    signals = 0
    if cand_price_cents > 0 and int(existing.asking_price_cents or 0) > 0:
        exist_price = int(existing.asking_price_cents)
        tol = max(250_000, int(max(cand_price_cents, exist_price) * 0.05))
        if abs(cand_price_cents - exist_price) <= tol:
            signals += 1

    if cand_km > 0 and int(existing.mileage_km or 0) > 0:
        if abs(cand_km - int(existing.mileage_km)) <= 2000:
            signals += 1

    norm_color_a = _normalize_dedup_text(cand_color)
    norm_color_b = _normalize_dedup_text(existing.color)
    if norm_color_a and norm_color_b:
        if norm_color_a == norm_color_b or norm_color_a.split()[0] == norm_color_b.split()[0]:
            signals += 1

    ver_tokens_a = _extract_significant_version_tokens(cand_version)
    ver_tokens_b = _extract_significant_version_tokens(existing.version)
    if ver_tokens_a and ver_tokens_b and (ver_tokens_a & ver_tokens_b):
        signals += 1

    return signals >= 2


def match_olx_duplicate_against_dealerships(
    item: ExtractedVehicleItem,
    dealership_vehicles: Sequence[CarrozVehicle],
    dealership_name_tokens: Sequence[str],
) -> str | None:
    """Verifica Camada 2 (nome de garagem) e Camada 3 (assinatura de veículo) contra garagens."""
    if dealership_name_tokens:
        haystack = _normalize_dedup_text(
            " ".join(
                part
                for part in (
                    item.external_seller_name or "",
                    item.description or "",
                    item.version or "",
                )
                if part
            )
        )
        if haystack:
            for token in dealership_name_tokens:
                if re.search(rf"(?:^|\s){re.escape(token)}(?:\s|$)", haystack):
                    return "store_name"

    for existing in dealership_vehicles:
        if is_vehicle_fingerprint_match(
            cand_brand=item.brand,
            cand_model=item.model,
            cand_version=item.version,
            cand_mfg_year=item.manufacture_year,
            cand_mod_year=item.model_year,
            cand_price_cents=item.asking_price_cents,
            cand_km=item.mileage_km,
            cand_color=item.color,
            cand_plate=item.plate,
            existing=existing,
        ):
            return "vehicle_fingerprint"
    return None


async def _load_dealership_dedup_context(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    store_id: uuid.UUID,
) -> tuple[list[CarrozVehicle], list[str]]:
    store = await session.get(CarrozStore, store_id)
    non_olx_sources = (
        await session.execute(
            select(CarrozExternalSource).where(
                CarrozExternalSource.workspace_id == workspace_id,
                CarrozExternalSource.store_id == store_id,
                CarrozExternalSource.platform_hint != "olx",
            )
        )
    ).scalars().all()
    olx_source_ids = (
        await session.execute(
            select(CarrozExternalSource.id).where(
                CarrozExternalSource.workspace_id == workspace_id,
                CarrozExternalSource.store_id == store_id,
                CarrozExternalSource.platform_hint == "olx",
            )
        )
    ).scalars().all()

    veh_stmt = select(CarrozVehicle).where(
        CarrozVehicle.workspace_id == workspace_id,
        CarrozVehicle.store_id == store_id,
        CarrozVehicle.status != "sold",
    )
    if olx_source_ids:
        veh_stmt = veh_stmt.where(
            or_(
                CarrozVehicle.external_source_id.is_(None),
                CarrozVehicle.external_source_id.notin_(list(olx_source_ids)),
            )
        )
    dealership_vehicles = list((await session.execute(veh_stmt)).scalars().all())

    raw_names: list[str] = []
    city_names: list[str] = []
    if store and store.name:
        raw_names.append(store.name)
    if store and store.city:
        city_names.append(store.city)
    for src in non_olx_sources:
        if src.name:
            raw_names.append(src.name)
        if src.city:
            city_names.append(src.city)
    name_tokens = _extract_dealership_name_tokens(raw_names, city_names=city_names)
    return dealership_vehicles, name_tokens


async def _suppress_matching_olx_vehicles(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    store_id: uuid.UUID,
    dealership_vehicle: CarrozVehicle,
    *,
    sync_run_id: uuid.UUID | None = None,
) -> int:
    """Prevalência contínua da garagem: baixa anúncios OLX equivalentes ao entrar carro em garagem."""
    olx_sources = (
        await session.execute(
            select(CarrozExternalSource).where(
                CarrozExternalSource.workspace_id == workspace_id,
                CarrozExternalSource.store_id == store_id,
                CarrozExternalSource.platform_hint == "olx",
            )
        )
    ).scalars().all()
    if not olx_sources:
        return 0

    olx_source_map = {src.id: src for src in olx_sources}
    norm_brand = normalize_vehicle_brand(dealership_vehicle.brand)
    norm_model = normalize_vehicle_model(dealership_vehicle.model)
    olx_candidates = (
        await session.execute(
            select(CarrozVehicle).where(
                CarrozVehicle.workspace_id == workspace_id,
                CarrozVehicle.store_id == store_id,
                CarrozVehicle.external_source_id.in_(list(olx_source_map.keys())),
                CarrozVehicle.status.in_(["available", "preparation", "reserved"]),
                CarrozVehicle.brand == norm_brand,
                CarrozVehicle.model == norm_model,
            )
        )
    ).scalars().all()

    if not olx_candidates:
        return 0

    now = datetime.now(UTC)
    effective_run_id = sync_run_id or uuid.uuid4()
    suppressed = 0
    touched_sources: set[uuid.UUID] = set()
    for olx_veh in olx_candidates:
        if olx_veh.id == dealership_vehicle.id:
            continue
        if is_vehicle_fingerprint_match(
            cand_brand=olx_veh.brand,
            cand_model=olx_veh.model,
            cand_version=olx_veh.version,
            cand_mfg_year=olx_veh.manufacture_year,
            cand_mod_year=olx_veh.model_year,
            cand_price_cents=int(olx_veh.asking_price_cents or 0),
            cand_km=int(olx_veh.mileage_km or 0),
            cand_color=olx_veh.color,
            cand_plate=olx_veh.plate,
            existing=dealership_vehicle,
        ):
            olx_veh.status = "sold"
            session.add(olx_veh)
            if olx_veh.external_source_id is not None:
                touched_sources.add(olx_veh.external_source_id)
                session.add(
                    CarrozExternalSyncEvent(
                        workspace_id=workspace_id,
                        store_id=store_id,
                        external_source_id=olx_veh.external_source_id,
                        vehicle_id=olx_veh.id,
                        sync_run_id=effective_run_id,
                        event_type="removed_sold",
                        previous_price_cents=int(olx_veh.asking_price_cents or 0) or None,
                        new_price_cents=None,
                        detected_at=now,
                    )
                )
            suppressed += 1

    if suppressed > 0:
        await session.flush()
        for sid in touched_sources:
            src_obj = olx_source_map.get(sid)
            if src_obj is not None:
                await _recompute_external_source_count(session, src_obj)
    return suppressed


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _validate_external_image_url(url: str) -> str:
    candidate = (url or "").strip()
    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise AppException(
            message=f"URL de imagem externa inválida: {url}",
            status_code=400,
            code="INVALID_EXTERNAL_IMAGE_URL",
        )
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname == "localhost" or hostname.endswith(_FORBIDDEN_HOST_SUFFIXES):
        raise AppException(
            message="URL de imagem bloqueada pela política anti-SSRF.",
            status_code=400,
            code="SSRF_BLOCKED_URL",
        )

    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_forbidden_ip(ip_literal):
            raise AppException(
                message="Endereço IP privado/local bloqueado pela política anti-SSRF.",
                status_code=400,
                code="SSRF_BLOCKED_IP",
            )
    else:
        try:
            addr_infos = socket.getaddrinfo(hostname, None)
            for info in addr_infos:
                raw_ip = info[4][0]
                if not raw_ip:
                    continue
                ip_resolved = ipaddress.ip_address(str(raw_ip).split("%")[0])
                if _is_forbidden_ip(ip_resolved):
                    raise AppException(
                        message="Host resolve para endereço interno bloqueado pela política anti-SSRF.",
                        status_code=400,
                        code="SSRF_BLOCKED_DNS",
                    )
        except socket.gaierror:
            pass

    return candidate[:500]


def _build_external_http_headers(
    referer: str | None = None,
    *,
    accept_image: bool = True,
) -> dict[str, str]:
    headers = {
        "User-Agent": _DEFAULT_EXTERNAL_PHOTO_UA,
        "Accept": (
            "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
            if accept_image
            else "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        ),
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    clean_ref = (referer or "").strip()
    if clean_ref:
        ref_scheme = urlparse(clean_ref).scheme.lower()
        if ref_scheme in ("http", "https"):
            headers["Referer"] = clean_ref[:500]
    return headers


def _optimize_external_photo_bytes(
    raw_bytes: bytes,
    original_filename: str,
) -> tuple[bytes, str, str] | None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            img = ImageOps.exif_transpose(opened)
            width, height = img.size
            if width < _EXTERNAL_PHOTO_MIN_WIDTH or height < _EXTERNAL_PHOTO_MIN_HEIGHT:
                logger.warning(
                    "Imagem externa descartada por dimensões pequenas (%dx%d): %s",
                    width,
                    height,
                    original_filename,
                )
                return None
            if max(width, height) > _EXTERNAL_PHOTO_MAX_SIDE_PX:
                img.thumbnail(
                    (_EXTERNAL_PHOTO_MAX_SIDE_PX, _EXTERNAL_PHOTO_MAX_SIDE_PX),
                    Image.Resampling.LANCZOS,
                )
            has_alpha = img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            )
            target_mode = "RGBA" if has_alpha else "RGB"
            if img.mode != target_mode:
                img = img.convert(target_mode)
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=_EXTERNAL_PHOTO_WEBP_QUALITY, method=4)
            webp_bytes = out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        logger.warning("Falha ao decodificar imagem externa (%s): %s", original_filename, exc)
        return None

    raw_stem = posixpath.splitext(posixpath.basename(original_filename or "veiculo"))[0]
    safe_stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", raw_stem).strip("._") or "veiculo"
    webp_filename = f"{safe_stem[:110]}.webp"
    return webp_bytes, webp_filename, "image/webp"


async def _download_external_photo_bytes(
    url: str,
    *,
    referer: str | None = None,
    client: httpx.AsyncClient | None = None,
    errors_out: list[str] | None = None,
) -> tuple[bytes, str, str] | None:
    start_url = _validate_external_image_url(url)
    referer_profiles: list[str | None] = [referer, None] if referer else [None]

    async def _run(http_client: httpx.AsyncClient) -> tuple[bytes, str, str] | None:
        last_failure_reason: str | None = None
        for profile_idx, ref_val in enumerate(referer_profiles):
            headers = _build_external_http_headers(referer=ref_val, accept_image=True)
            current_url = start_url
            retry_without_referer = False

            for _ in range(4):
                current_url = _validate_external_image_url(current_url)
                resp: httpx.Response | None = None
                for attempt in range(2):
                    try:
                        resp = await http_client.get(current_url, headers=headers)
                    except (httpx.TimeoutException, httpx.ConnectError) as exc:
                        last_failure_reason = f"Timeout/conexão ({exc.__class__.__name__})"
                        if attempt == 0:
                            await asyncio.sleep(0.4)
                            continue
                        resp = None
                        break
                    except httpx.HTTPError as exc:
                        last_failure_reason = f"Erro HTTP ({exc.__class__.__name__})"
                        resp = None
                        break

                    if resp.status_code in (429, 502, 503, 504) and attempt == 0:
                        last_failure_reason = f"HTTP {resp.status_code}"
                        await asyncio.sleep(0.4)
                        continue
                    break

                if resp is None:
                    break

                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        last_failure_reason = f"Redirect {resp.status_code} sem Location"
                        break
                    current_url = urljoin(current_url, location)
                    continue

                if resp.status_code in (401, 403) and ref_val is not None and profile_idx == 0:
                    last_failure_reason = f"HTTP {resp.status_code}"
                    retry_without_referer = True
                    break

                if resp.status_code != 200:
                    last_failure_reason = f"HTTP {resp.status_code}"
                    break

                raw_ct = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                if not raw_ct.startswith("image/") or raw_ct == "image/svg+xml":
                    last_failure_reason = f"Content-Type inválido ({raw_ct or 'desconhecido'})"
                    break

                data = resp.content
                if not data or len(data) > _MAX_EXTERNAL_PHOTO_BYTES:
                    last_failure_reason = f"Tamanho inválido ({len(data)} bytes)"
                    break

                basename = posixpath.basename(urlparse(current_url).path) or "veiculo.jpg"
                if "." not in basename:
                    ext = raw_ct.split("/", 1)[1].split("+")[0] or "jpg"
                    basename = f"veiculo.{ext}"

                optimized = _optimize_external_photo_bytes(data, basename)
                if optimized is None:
                    last_failure_reason = "Imagem inválida ou abaixo de 200x150px"
                    break
                return optimized

            if not retry_without_referer:
                break

        if last_failure_reason:
            if errors_out is not None:
                errors_out.append(f"{url}: {last_failure_reason}")
            logger.warning("Falha ao baixar foto externa (%s): %s", url, last_failure_reason)
        return None

    if client is not None:
        return await _run(client)

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as local_client:
        return await _run(local_client)


async def _download_photo_candidates(
    urls: list[str],
    *,
    referer: str | None = None,
    limit: int = _MAX_EXTERNAL_VEHICLE_PHOTOS,
    skip_urls: set[str] | None = None,
) -> tuple[list[tuple[str, bytes, str, str]], int, list[str]]:
    seen: set[str] = set(skip_urls or ())
    candidates: list[str] = []
    for raw_purl in urls:
        clean_purl = str(raw_purl or "").strip()[:500]
        if not clean_purl or clean_purl in seen:
            continue
        seen.add(clean_purl)
        candidates.append(clean_purl)

    if not candidates or limit <= 0:
        return [], 0, []

    fn_params = inspect.signature(_download_external_photo_bytes).parameters
    supports_kwargs = all(k in fn_params for k in ("referer", "client", "errors_out"))
    sem = asyncio.Semaphore(_EXTERNAL_PHOTO_CONCURRENCY)
    downloaded_items: list[tuple[str, bytes, str, str]] = []
    failed_count = 0
    errors_out: list[str] = []
    max_probe = min(len(candidates), limit + 4)
    offset = 0

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as shared_client:
        async def _worker(
            idx: int,
            target_url: str,
            results_slot: list[tuple[str, bytes, str, str] | None],
        ) -> None:
            async with sem:
                try:
                    if supports_kwargs:
                        downloaded = await _download_external_photo_bytes(
                            target_url,
                            referer=referer,
                            client=shared_client,
                            errors_out=errors_out,
                        )
                    else:
                        downloaded = await _download_external_photo_bytes(target_url)
                except AppException as exc:
                    errors_out.append(f"{target_url}: {exc.message}")
                    logger.warning("Foto externa ignorada (%s): %s", target_url, exc.message)
                    return
                except Exception as exc:
                    errors_out.append(f"{target_url}: {exc}")
                    logger.warning("Falha ao baixar foto externa (%s): %s", target_url, exc)
                    return
                if downloaded is None:
                    if not supports_kwargs:
                        errors_out.append(f"{target_url}: download retornou vazio")
                    return
                img_bytes, img_filename, img_ct = downloaded
                results_slot[idx] = (target_url, img_bytes, img_filename, img_ct)

        while len(downloaded_items) < limit and offset < max_probe:
            needed = min(limit - len(downloaded_items), max_probe - offset)
            batch = candidates[offset : offset + needed]
            offset += len(batch)
            batch_results: list[tuple[str, bytes, str, str] | None] = [None] * len(batch)

            await asyncio.gather(*(_worker(idx, u, batch_results) for idx, u in enumerate(batch)))
            for item in batch_results:
                if item is not None:
                    downloaded_items.append(item)
                else:
                    failed_count += 1

    return downloaded_items, failed_count, errors_out


WORKER_HTTP_SYNC_TIMEOUT_MINUTES = 5
AGENTIC_SYNC_TIMEOUT_MINUTES = 20


async def _load_dev_task_codes_map(
    session: AsyncSession,
    task_ids: set[uuid.UUID],
) -> dict[uuid.UUID, str]:
    if not task_ids:
        return {}
    try:
        from src.slices.dev_tasks.models import DevTask
    except ImportError:
        return {}
    rows = (
        await session.execute(select(DevTask.id, DevTask.code).where(DevTask.id.in_(task_ids)))
    ).all()
    return {row[0]: str(row[1]) for row in rows}


async def _load_dev_task_telemetry(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_ids: set[uuid.UUID],
) -> tuple[dict[uuid.UUID, tuple[str, str]], dict[str, str], dict[uuid.UUID, int]]:
    """Carrega metadados das DevTasks vinculadas e estado da fila por perfil sem N+1."""
    try:
        from src.slices.dev_tasks.models import DevTask, DevTaskPriority, DevTaskStatus
    except ImportError:
        return {}, {}, {}

    task_meta: dict[uuid.UUID, tuple[str, str]] = {}
    if task_ids:
        meta_rows = (
            await session.execute(
                select(DevTask.id, DevTask.code, DevTask.status).where(DevTask.id.in_(task_ids))
            )
        ).all()
        task_meta = {row[0]: (str(row[1]), str(row[2])) for row in meta_rows}

    active_rows = (
        await session.execute(
            select(
                DevTask.id,
                DevTask.code,
                DevTask.status,
                DevTask.dispatch_status,
                DevTask.agent_profile,
                DevTask.assigned_agent,
                DevTask.priority,
                DevTask.created_at,
            ).where(
                DevTask.workspace_id == workspace_id,
                DevTask.parent_task_id.is_(None),
                DevTask.auto_execute.is_(True),
                DevTask.status.in_([DevTaskStatus.IN_PROGRESS.value, DevTaskStatus.PLANNED.value]),
            )
        )
    ).all()

    active_by_profile: dict[str, str] = {}
    queued_buckets: dict[str, list[tuple[int, datetime, uuid.UUID]]] = {}
    priority_rank = {
        DevTaskPriority.URGENT.value: 0,
        DevTaskPriority.HIGH.value: 1,
        DevTaskPriority.MEDIUM.value: 2,
        DevTaskPriority.LOW.value: 3,
    }
    for tid, tcode, tstatus, tdispatch, tprofile, tassigned, tprio, tcreated in active_rows:
        profile = str(tprofile or tassigned or "agy").strip().lower() or "agy"
        if tstatus == DevTaskStatus.IN_PROGRESS.value:
            active_by_profile.setdefault(profile, str(tcode))
        elif tstatus == DevTaskStatus.PLANNED.value and tdispatch == "queued":
            queued_buckets.setdefault(profile, []).append(
                (priority_rank.get(str(tprio), 2), tcreated, tid)
            )

    queue_pos_by_id: dict[uuid.UUID, int] = {}
    for entries in queued_buckets.values():
        entries.sort(key=lambda item: (item[0], item[1]))
        for idx, (_rank, _created, tid) in enumerate(entries, start=1):
            queue_pos_by_id[tid] = idx

    return task_meta, active_by_profile, queue_pos_by_id


def map_external_source_to_response(
    source: CarrozExternalSource,
    *,
    last_dev_task_code: str | None = None,
    last_dev_task_status: str | None = None,
    queue_position: int | None = None,
    active_blocking_task_code: str | None = None,
) -> CarrozExternalSourceResponse:
    return CarrozExternalSourceResponse(
        id=source.id,
        workspace_id=source.workspace_id,
        store_id=source.store_id,
        source_url=source.source_url,
        feed_url=source.feed_url,
        platform_hint=source.platform_hint,
        name=source.name,
        whatsapp=source.whatsapp,
        phone=source.phone,
        email=source.email,
        city=source.city,
        state=source.state,
        address=source.address,
        instagram_url=source.instagram_url,
        notes=source.notes,
        sync_status=source.sync_status,
        sync_error=source.sync_error,
        last_synced_at=source.last_synced_at,
        previous_synced_at=source.previous_synced_at,
        last_sync_run_id=source.last_sync_run_id,
        vehicles_count=int(source.vehicles_count or 0),
        is_own_stock=bool(source.is_own_stock),
        olx_seller_filter=source.olx_seller_filter,
        auto_sync_daily=bool(source.auto_sync_daily),
        agent_profile=source.agent_profile,
        last_dev_task_id=source.last_dev_task_id,
        last_dev_task_code=last_dev_task_code,
        last_dev_task_status=last_dev_task_status,
        sync_engine=source.sync_engine,
        sync_started_at=source.sync_started_at,
        sync_heartbeat_at=source.sync_heartbeat_at,
        sync_stage=source.sync_stage,
        sync_progress_current=source.sync_progress_current,
        sync_progress_total=source.sync_progress_total,
        queue_position=queue_position,
        active_blocking_task_code=active_blocking_task_code,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


async def _build_external_source_response(
    session: AsyncSession,
    source: CarrozExternalSource,
) -> CarrozExternalSourceResponse:
    task_ids = {source.last_dev_task_id} if source.last_dev_task_id is not None else set()
    task_meta, active_by_profile, queue_pos = await _load_dev_task_telemetry(
        session, source.workspace_id, task_ids
    )
    code, tstatus = (
        task_meta.get(source.last_dev_task_id, (None, None))
        if source.last_dev_task_id
        else (None, None)
    )
    qpos = queue_pos.get(source.last_dev_task_id) if source.last_dev_task_id else None
    blocking = (
        active_by_profile.get((source.agent_profile or "agy").strip().lower())
        if source.sync_engine in ("agentic", "assisted") and source.sync_status == "queued"
        else None
    )
    if blocking and blocking == code:
        blocking = None
    return map_external_source_to_response(
        source,
        last_dev_task_code=code,
        last_dev_task_status=tstatus,
        queue_position=qpos,
        active_blocking_task_code=blocking,
    )


async def list_external_sources(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[CarrozExternalSourceResponse]:
    stmt = (
        select(CarrozExternalSource)
        .where(CarrozExternalSource.workspace_id == workspace_id)
        .order_by(CarrozExternalSource.created_at.desc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    task_ids = {r.last_dev_task_id for r in rows if r.last_dev_task_id is not None}
    task_meta, active_by_profile, queue_pos = await _load_dev_task_telemetry(
        session, workspace_id, task_ids
    )
    responses: list[CarrozExternalSourceResponse] = []
    for row in rows:
        code, tstatus = (
            task_meta.get(row.last_dev_task_id, (None, None))
            if row.last_dev_task_id
            else (None, None)
        )
        qpos = queue_pos.get(row.last_dev_task_id) if row.last_dev_task_id else None
        blocking = (
            active_by_profile.get((row.agent_profile or "agy").strip().lower())
            if row.sync_engine in ("agentic", "assisted") and row.sync_status == "queued"
            else None
        )
        if blocking and blocking == code:
            blocking = None
        responses.append(
            map_external_source_to_response(
                row,
                last_dev_task_code=code,
                last_dev_task_status=tstatus,
                queue_position=qpos,
                active_blocking_task_code=blocking,
            )
        )
    return responses


async def get_external_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
) -> CarrozExternalSource:
    stmt = select(CarrozExternalSource).where(
        CarrozExternalSource.workspace_id == workspace_id,
        CarrozExternalSource.id == source_id,
    )
    source = (await session.execute(stmt)).scalar_one_or_none()
    if source is None:
        raise NotFoundException(message="Vitrine externa não encontrada.")
    return source


def _build_external_capture_prompt(
    source: CarrozExternalSource,
    *,
    assisted_content: str | None = None,
) -> str:
    store_label = source.name or urlparse(source.source_url).netloc or str(source.id)
    lines = [
        f"Capturar e sincronizar a Vitrine Externa '{store_label}' para o módulo Carroz (Modo Intermediador Privado).",
        "",
        "DADOS DA VITRINE:",
        f"- source_id: {source.id}",
        f"- source_url: {source.source_url}",
        f"- platform_hint: {source.platform_hint}",
        "",
        "REGRAS INEGOCIÁVEIS:",
        "1. NUNCA tente burlar, resolver ou contornar desafios anti-bot, CAPTCHA, Cloudflare Turnstile ou AWS WAF (ex.: status 202 com x-amzn-waf-action: challenge).",
        "2. Se detectar proteção WAF/anti-bot sem conteúdo público acessível, chame imediatamente a tool MCP `reconcile_carroz_external_source` com:",
        f'   source_id="{source.id}", seen_external_ids=[], complete_scan=False, sync_status="blocked_waf", sync_error="Site protegido por WAF/anti-bot. Use Importação Assistida colando o HTML/JSON do navegador."',
        "   e encerre a tarefa.",
        "3. Caso o acesso esteja livre (ou via conteúdo assistido abaixo):",
        "   a) Extraia nome da loja, WhatsApp, telefone, e-mail, cidade, UF, endereço e Instagram.",
        f'   b) Chame `upsert_carroz_external_source` com `source_id="{source.id}"` e `sync_status="running"`.',
        "   c) Para cada veículo disponível, extraia `external_id` estável, `external_url` do anúncio, marca, modelo, versão, anos fab/mod, preço exato em centavos (`asking_price_cents`), km, cor, câmbio, combustível, descrição e até 12 URLs diretas de fotos (`photo_urls`).",
        f'   d) Chame `upsert_carroz_external_vehicle` para cada veículo com `source_id="{source.id}"` e confira `photos_added` e `photos_failed` no retorno.',
        f'   e) Ao finalizar a varredura completa, chame `reconcile_carroz_external_source(source_id="{source.id}", seen_external_ids=[...], complete_scan=True, sync_status="synced")` (informando `sync_error` caso alguma foto tenha sido bloqueada pelo site de origem).',
    ]
    if assisted_content:
        clipped = assisted_content.strip()[:120_000]
        lines.extend(
            [
                "",
                "MODO IMPORTAÇÃO ASSISTIDA (CONTEÚDO FORNECIDO PELO OPERADOR):",
                "Analise o snapshot HTML/texto/JSON colado abaixo em vez de tentar contornar o WAF no site remoto:",
                "```text",
                clipped,
                "```",
            ]
        )
    return "\n".join(lines)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def _is_source_sync_active(source: CarrozExternalSource, now: datetime) -> bool:
    if source.sync_status not in ("queued", "running"):
        return False
    ttl_minutes = (
        WORKER_HTTP_SYNC_TIMEOUT_MINUTES
        if source.sync_engine == "worker_http"
        else AGENTIC_SYNC_TIMEOUT_MINUTES
    )
    ref_dt = _ensure_utc(source.sync_heartbeat_at or source.sync_started_at or source.updated_at)
    if ref_dt is None:
        return False
    return (now - ref_dt) < timedelta(minutes=ttl_minutes)


async def _dispatch_external_source_via_agent(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source: CarrozExternalSource,
    *,
    resolved_profile: str,
    actor_user_id: uuid.UUID | None = None,
    assisted_content: str | None = None,
) -> CarrozExternalSyncDispatchResponse:
    now = datetime.now(UTC)
    engine_name = "assisted" if assisted_content else "agentic"
    source.agent_profile = resolved_profile
    source.sync_status = "queued"
    source.sync_error = None
    source.sync_engine = engine_name
    source.sync_started_at = now
    source.sync_heartbeat_at = now
    source.sync_stage = "waiting_agent_queue"
    source.sync_progress_current = 0
    source.sync_progress_total = None

    dev_task_id: uuid.UUID | None = None
    dev_task_code: str | None = None
    dispatch_status = "queued"

    try:
        from src.slices.dev_tasks.models import (
            DevTask,
            DevTaskPriority,
            DevTaskStatus,
            DevTaskType,
            generate_random_task_code,
        )
        from src.slices.dev_tasks.service import dispatch_queued_dev_tasks_for_workspace

        max_num = (
            await session.execute(
                select(func.coalesce(func.max(DevTask.task_number), 0)).where(
                    DevTask.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        next_number = int(max_num or 0) + 1
        code = generate_random_task_code()

        host_label = source.name or urlparse(source.source_url).netloc or source.source_url
        mode_label = "Importação Assistida" if assisted_content else "Captação"
        prompt = _build_external_capture_prompt(source, assisted_content=assisted_content)

        task = DevTask(
            workspace_id=workspace_id,
            task_number=next_number,
            code=code,
            slice_name="carroz",
            title=f"{mode_label} Vitrine Externa: {host_label}"[:200],
            description=f"Sincronização automática da vitrine externa {source.source_url} ({source.platform_hint}).",
            plan_markdown=(
                f"1. Inspecionar `{source.source_url}` (ou conteúdo assistido).\n"
                "2. Persistir dados privados da garagem via `upsert_carroz_external_source`.\n"
                "3. Cadastrar/atualizar veículos e fotos locais via `upsert_carroz_external_vehicle`.\n"
                "4. Conciliar estoque e concluir via `reconcile_carroz_external_source`."
            ),
            execution_prompt=prompt,
            target_files=[],
            acceptance_criteria=[
                "Metadados privados da garagem atualizados em CarrozExternalSource.",
                "Veículos captados publicados como available com até 12 fotos no Storage local.",
                "Reconciliação concluída via reconcile_carroz_external_source.",
            ],
            verification_command="Operacional via MCP Carroz (reconcile_carroz_external_source)",
            task_type=DevTaskType.CHORE.value,
            priority=DevTaskPriority.MEDIUM.value,
            status=DevTaskStatus.PLANNED.value,
            auto_execute=True,
            auto_execute_timeout_minutes=AGENTIC_SYNC_TIMEOUT_MINUTES,
            dispatch_status="queued",
            agent_profile=resolved_profile,
            domain_target="sf.redepronta.com",
            created_by_id=actor_user_id,
            created_by_actor="carroz:external_sources",
        )
        session.add(task)
        await session.flush()

        source.last_dev_task_id = task.id
        dev_task_id = task.id
        dev_task_code = task.code

        if os.getenv("TESTING") != "1":
            try:
                await dispatch_queued_dev_tasks_for_workspace(session, workspace_id)
                await session.refresh(task)
                dispatch_status = task.dispatch_status or "queued"
                if dispatch_status == "dispatched":
                    source.sync_status = "running"
                    source.sync_stage = "agent_running"
                elif (
                    task.status in (DevTaskStatus.BLOCKED.value, DevTaskStatus.FAILED.value)
                    or task.dispatch_status == "blocked"
                ):
                    source.sync_status = "error"
                    source.sync_stage = None
                    source.sync_error = (
                        task.dispatch_error
                        or "Falha ao despachar tarefa automática de captação."
                    )
            except Exception as exc:
                logger.warning(
                    "Falha não fatal ao despachar fila do Agêntico para vitrine %s: %s",
                    source.id,
                    exc,
                )
    except ImportError:
        dispatch_status = "dev_tasks_unavailable"

    session.add(source)
    await session.flush()
    await session.refresh(source)

    return CarrozExternalSyncDispatchResponse(
        source=await _build_external_source_response(session, source),
        dev_task_id=dev_task_id,
        dev_task_code=dev_task_code,
        dispatch_status=dispatch_status,
        sync_engine=source.sync_engine,
        already_active=False,
    )


async def dispatch_external_source_sync(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    agent_profile: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    assisted_content: str | None = None,
    prefer_agent: bool = False,
) -> CarrozExternalSyncDispatchResponse:
    source = await get_external_source(session, workspace_id, source_id)
    now = datetime.now(UTC)

    # Deduplicação estrita: evita criar 2ª tarefa/job para vitrine já na fila ou captando
    if assisted_content is None and _is_source_sync_active(source, now):
        resp_src = await _build_external_source_response(session, source)
        return CarrozExternalSyncDispatchResponse(
            source=resp_src,
            dev_task_id=source.last_dev_task_id,
            dev_task_code=resp_src.last_dev_task_code,
            dispatch_status="already_active",
            sync_engine=source.sync_engine,
            already_active=True,
        )

    resolved_profile = (agent_profile or source.agent_profile or "agy").strip().lower()
    if resolved_profile not in ("agy", "claude", "codex", "opencode", "hermes"):
        resolved_profile = "agy"

    has_feed = bool((source.feed_url or "").strip())
    if source.platform_hint == "olx" and not has_feed and assisted_content is None:
        return CarrozExternalSyncDispatchResponse(
            source=await _build_external_source_response(session, source),
            dev_task_id=source.last_dev_task_id,
            dev_task_code=None,
            dispatch_status="assisted_required",
            sync_engine="assisted",
            already_active=False,
            message=(
                "Vitrines OLX utilizam Importação Assistida pelo navegador "
                "(Snippet 1-clique ou HTML do F12)."
            ),
        )

    use_agent = (
        assisted_content is not None
        or prefer_agent
        or (not has_feed and source.platform_hint not in HTTP_SUPPORTED_PLATFORMS)
    )
    if use_agent:
        return await _dispatch_external_source_via_agent(
            session,
            workspace_id,
            source,
            resolved_profile=resolved_profile,
            actor_user_id=actor_user_id,
            assisted_content=assisted_content,
        )

    source.agent_profile = resolved_profile
    source.sync_status = "queued"
    source.sync_error = None
    source.sync_engine = "worker_http"
    source.sync_started_at = now
    source.sync_heartbeat_at = now
    source.sync_stage = "queued_worker"
    source.sync_progress_current = 0
    source.sync_progress_total = None
    session.add(source)
    await session.flush()
    if os.getenv("TESTING") != "1":
        # Garante visibilidade no PostgreSQL antes do Arq worker ler o job no Redis
        await session.commit()

    from src.core.queue.client import get_queue

    queue = await get_queue()
    await queue.enqueue(
        "run_carroz_external_source_sync_task",
        str(workspace_id),
        str(source.id),
    )

    await session.refresh(source)
    return CarrozExternalSyncDispatchResponse(
        source=await _build_external_source_response(session, source),
        dev_task_id=source.last_dev_task_id,
        dev_task_code=None,
        dispatch_status="queued",
        sync_engine="worker_http",
        already_active=False,
    )


async def run_external_source_worker_sync(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
) -> dict[str, Any]:
    """Executa captação HTTP determinística no Worker Arq com telemetria e fallback automático."""
    source = await get_external_source(session, workspace_id, source_id)
    if source.sync_status not in ("queued", "running"):
        return {"status": "skipped_not_active", "sync_status": source.sync_status}

    now = datetime.now(UTC)
    source.sync_status = "running"
    source.sync_engine = "worker_http"
    source.sync_started_at = source.sync_started_at or now
    source.sync_heartbeat_at = now
    source.sync_stage = "fetching_catalog"
    source.sync_progress_current = 0
    source.sync_progress_total = None
    source.sync_error = None
    session.add(source)
    await session.commit()

    try:
        existing_photo_rows = (
            await session.execute(
                select(CarrozVehicle.external_id, func.count(CarrozVehiclePhoto.id))
                .outerjoin(
                    CarrozVehiclePhoto,
                    CarrozVehiclePhoto.vehicle_id == CarrozVehicle.id,
                )
                .where(
                    CarrozVehicle.external_source_id == source.id,
                    CarrozVehicle.external_id.is_not(None),
                )
                .group_by(CarrozVehicle.external_id)
            )
        ).all()
        existing_photo_counts = {
            str(ext_id): int(cnt or 0)
            for ext_id, cnt in existing_photo_rows
            if ext_id
        }
        feed_url = (source.feed_url or "").strip()
        if feed_url:
            catalog, _detected_fmt = await fetch_and_extract_feed(feed_url)
        else:
            fetch_sig = inspect.signature(fetch_and_extract_catalog)
            if "existing_photo_counts" in fetch_sig.parameters:
                catalog = await fetch_and_extract_catalog(
                    source.source_url,
                    source.platform_hint,
                    existing_photo_counts=existing_photo_counts,
                )
            else:
                catalog = await fetch_and_extract_catalog(source.source_url, source.platform_hint)
    except FeedExtractionError as exc:
        source.sync_status = "error"
        source.sync_stage = None
        source.sync_heartbeat_at = datetime.now(UTC)
        source.sync_error = str(exc)[:500]
        session.add(source)
        await session.commit()
        return {"status": "error", "error": source.sync_error}
    except WafBlockedError as exc:
        await reconcile_external_source(
            session,
            workspace_id,
            source_id,
            seen_external_ids=[],
            complete_scan=False,
            sync_status="blocked_waf",
            sync_error=str(exc),
        )
        await session.commit()
        return {"status": "blocked_waf", "error": str(exc)}
    except FallbackToAgentRequired as exc:
        logger.info(
            "Fallback HTTP -> Agêntico para vitrine %s (%s): %s",
            source.id,
            source.source_url,
            exc,
        )
        res = await _dispatch_external_source_via_agent(
            session,
            workspace_id,
            source,
            resolved_profile=(source.agent_profile or "agy").strip().lower() or "agy",
        )
        await session.commit()
        return {
            "status": "fallback_agentic",
            "dev_task_code": res.dev_task_code,
            "reason": str(exc),
        }
    except Exception as exc:
        source.sync_status = "error"
        source.sync_stage = None
        source.sync_heartbeat_at = datetime.now(UTC)
        source.sync_error = f"Falha no extrator HTTP: {exc}"[:500]
        session.add(source)
        await session.commit()
        return {"status": "error", "error": source.sync_error}

    # Atualiza metadados privados da loja se ainda ausentes
    return await _apply_extracted_catalog_to_source(
        session,
        workspace_id,
        source,
        catalog,
        check_cancellation=True,
    )


async def _apply_extracted_catalog_to_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source: CarrozExternalSource,
    catalog: ExtractedCatalogResult,
    *,
    actor_user_id: uuid.UUID | None = None,
    check_cancellation: bool = True,
) -> dict[str, Any]:
    store_meta = catalog.store
    for attr in ("name", "whatsapp", "phone", "email", "city", "state", "address", "instagram_url"):
        extracted_val = getattr(store_meta, attr, None)
        if extracted_val and not getattr(source, attr):
            setattr(source, attr, extracted_val)

    total_vehicles = len(catalog.vehicles)
    source.sync_stage = "importing_vehicles"
    source.sync_progress_total = total_vehicles
    source.sync_progress_current = 0
    source.sync_heartbeat_at = datetime.now(UTC)
    session.add(source)
    await session.commit()

    seen_ids: list[str] = []
    photos_added_total = 0
    photo_failures = 0
    sync_run_id = uuid.uuid4()
    for idx, item in enumerate(catalog.vehicles, start=1):
        if check_cancellation:
            live_status = (
                await session.execute(
                    select(CarrozExternalSource.sync_status).where(
                        CarrozExternalSource.id == source.id
                    )
                )
            ).scalar_one_or_none()
            if live_status not in ("queued", "running"):
                return {"status": "cancelled_mid_flight", "processed": idx - 1}

        seen_ids.append(item.external_id)
        try:
            _veh, _created, added_cnt, failed_cnt, _errs = await upsert_external_vehicle(
                session,
                workspace_id,
                source.id,
                {
                    "external_id": item.external_id,
                    "brand": item.brand,
                    "model": item.model,
                    "version": item.version,
                    "manufacture_year": item.manufacture_year,
                    "model_year": item.model_year,
                    "asking_price_cents": item.asking_price_cents,
                    "mileage_km": item.mileage_km,
                    "color": item.color,
                    "fuel": item.fuel,
                    "transmission": item.transmission,
                    "vehicle_type": item.vehicle_type,
                    "external_url": item.external_url,
                    "external_seller_name": item.external_seller_name,
                    "external_seller_contact": item.external_seller_contact,
                    "external_seller_type": item.external_seller_type,
                    "external_location": item.external_location,
                    "plate": item.plate,
                    "description": item.description,
                    "photo_urls": item.photo_urls,
                },
                actor_user_id=actor_user_id,
                sync_run_id=sync_run_id,
            )
            photos_added_total += int(added_cnt or 0)
            photo_failures += int(failed_cnt or 0)
        except Exception as exc:
            logger.warning(
                "Falha ao importar veículo %s da vitrine %s: %s",
                item.external_id,
                source.id,
                exc,
            )

        source.sync_progress_current = idx
        source.sync_heartbeat_at = datetime.now(UTC)
        session.add(source)
        if idx % 3 == 0 or idx == total_vehicles:
            await session.commit()

    sync_warn = (
        f"Sincronizada com {photo_failures} falha(s) pontual(is) no download de fotos."
        if photo_failures > 0
        else None
    )
    rec = await reconcile_external_source(
        session,
        workspace_id,
        source.id,
        seen_external_ids=seen_ids,
        complete_scan=True,
        sync_status="synced",
        sync_error=sync_warn,
        sync_run_id=sync_run_id,
    )
    await session.commit()
    return {
        "status": "synced",
        "vehicles_processed": len(seen_ids),
        "photos_added": photos_added_total,
        "photo_failures": photo_failures,
        **rec,
    }


async def run_assisted_external_source_import(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    raw_content: str | None = None,
    raw_contents: list[str] | None = None,
    agent_profile: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    prefer_agent: bool = False,
) -> CarrozExternalSyncDispatchResponse:
    """Importa HTML completo (F12), JSON (Snippet OLX) ou XML colado pelo operador."""
    source = await get_external_source(session, workspace_id, source_id)
    blocks = [
        b.strip()
        for b in (raw_contents if raw_contents else ([raw_content] if raw_content else []))
        if b and b.strip()
    ]
    joined_fallback = "\n".join(blocks)

    if source.platform_hint == "olx" or "olx.com.br" in (source.source_url or "").lower():
        catalog, olx_stats = extract_olx_catalog_from_contents(
            blocks,
            source.source_url,
            target_state=source.state,
            target_city_spec=source.city,
            seller_filter=source.olx_seller_filter or "private",
        )
        if olx_stats.raw_ads_found == 0:
            raise AppException(
                message=(
                    "Nenhum anúncio OLX foi identificado no conteúdo enviado. "
                    "Abra a página da OLX no navegador, use o botão Copiar Snippet no Console "
                    "(F12) ou copie o <html> completo."
                ),
                status_code=422,
                code="OLX_NO_ADS_FOUND",
            )

        dealership_vehicles, dealership_name_tokens = await _load_dealership_dedup_context(
            session, workspace_id, source.store_id
        )
        unique_items: list[ExtractedVehicleItem] = []
        filtered_duplicates = 0
        for item in catalog.vehicles:
            dup_reason = match_olx_duplicate_against_dealerships(
                item, dealership_vehicles, dealership_name_tokens
            )
            if dup_reason is not None:
                filtered_duplicates += 1
                continue
            unique_items.append(item)
        catalog.vehicles = unique_items

        filter_summary = (
            f"{olx_stats.filtered_professional} profissional(is), "
            f"{olx_stats.filtered_out_of_region} fora da região/cidade, "
            f"{filtered_duplicates} duplicado(s) de garagens"
        )
        logger.info(
            "OLX assisted import source=%s pages=%d raw=%d prof=%d out_region=%d dups=%d kept=%d locs=%s",
            source.id,
            olx_stats.pages_parsed,
            olx_stats.raw_ads_found,
            olx_stats.filtered_professional,
            olx_stats.filtered_out_of_region,
            filtered_duplicates,
            len(catalog.vehicles),
            olx_stats.sample_locations,
        )

        if not catalog.vehicles:
            now = datetime.now(UTC)
            source.sync_engine = "assisted"
            source.sync_status = "synced"
            source.sync_error = None
            source.sync_stage = None
            source.sync_heartbeat_at = now
            if source.last_synced_at is not None:
                source.previous_synced_at = source.last_synced_at
            source.last_synced_at = now
            session.add(source)
            await session.commit()
            await session.refresh(source)
            return CarrozExternalSyncDispatchResponse(
                source=await _build_external_source_response(session, source),
                dev_task_id=source.last_dev_task_id,
                dev_task_code=None,
                dispatch_status="completed_empty",
                sync_engine="assisted",
                already_active=False,
                vehicles_processed=0,
                marked_sold=0,
                photos_added=0,
                filtered_professional=olx_stats.filtered_professional,
                filtered_out_of_region=olx_stats.filtered_out_of_region,
                filtered_duplicates=filtered_duplicates,
                message=(
                    f"Nenhum veículo importado (Lidos: {olx_stats.raw_ads_found} · "
                    f"Profissionais: {olx_stats.filtered_professional} · "
                    f"Fora da região: {olx_stats.filtered_out_of_region} · "
                    f"Duplicados de garagens: {filtered_duplicates})."
                ),
            )

        now = datetime.now(UTC)
        source.sync_status = "running"
        source.sync_engine = "assisted"
        source.sync_started_at = now
        source.sync_heartbeat_at = now
        source.sync_stage = "importing_vehicles"
        source.sync_progress_current = 0
        source.sync_progress_total = len(catalog.vehicles)
        source.sync_error = None
        session.add(source)
        await session.commit()

        res = await _apply_extracted_catalog_to_source(
            session,
            workspace_id,
            source,
            catalog,
            actor_user_id=actor_user_id,
            check_cancellation=False,
        )
        await session.refresh(source)
        processed = int(res.get("vehicles_processed") or 0)
        marked_sold = int(res.get("marked_sold") or 0)
        photos_added = int(res.get("photos_added") or 0)
        blocked_mass = bool(res.get("mass_drop_blocked"))
        dispatch_status = "mass_drop_blocked" if blocked_mass else "completed_deterministic"
        message = (
            res.get("sync_error")
            if blocked_mass
            else (
                f"Importação OLX concluída ({olx_stats.pages_parsed} página(s)): "
                f"{processed} particular(es) importado(s), {photos_added} foto(s) e "
                f"{marked_sold} baixa(s) conciliada(s). Filtrados: {filter_summary}."
            )
        )
        return CarrozExternalSyncDispatchResponse(
            source=await _build_external_source_response(session, source),
            dev_task_id=source.last_dev_task_id,
            dev_task_code=None,
            dispatch_status=dispatch_status,
            sync_engine="assisted",
            already_active=False,
            vehicles_processed=processed,
            marked_sold=marked_sold,
            photos_added=photos_added,
            filtered_professional=olx_stats.filtered_professional,
            filtered_out_of_region=olx_stats.filtered_out_of_region,
            filtered_duplicates=filtered_duplicates,
            message=message,
        )

    parsed = (
        None
        if prefer_agent or not joined_fallback
        else extract_assisted_content(joined_fallback, source.source_url, source.platform_hint)
    )
    if parsed is None:
        return await dispatch_external_source_sync(
            session,
            workspace_id,
            source_id,
            agent_profile=agent_profile,
            actor_user_id=actor_user_id,
            assisted_content=joined_fallback,
        )

    catalog, _mode = parsed
    now = datetime.now(UTC)
    source.sync_status = "running"
    source.sync_engine = "assisted"
    source.sync_started_at = now
    source.sync_heartbeat_at = now
    source.sync_stage = "importing_vehicles"
    source.sync_progress_current = 0
    source.sync_progress_total = len(catalog.vehicles)
    source.sync_error = None
    session.add(source)
    await session.commit()

    res = await _apply_extracted_catalog_to_source(
        session,
        workspace_id,
        source,
        catalog,
        actor_user_id=actor_user_id,
        check_cancellation=False,
    )
    await session.refresh(source)
    processed = int(res.get("vehicles_processed") or 0)
    marked_sold = int(res.get("marked_sold") or 0)
    photos_added = int(res.get("photos_added") or 0)
    blocked_mass = bool(res.get("mass_drop_blocked"))
    dispatch_status = "mass_drop_blocked" if blocked_mass else "completed_deterministic"
    message = (
        res.get("sync_error")
        if blocked_mass
        else (
            f"Importação concluída: {processed} veículo(s) processado(s), "
            f"{photos_added} foto(s) baixada(s) e {marked_sold} baixa(s) conciliada(s)."
        )
    )
    return CarrozExternalSyncDispatchResponse(
        source=await _build_external_source_response(session, source),
        dev_task_id=source.last_dev_task_id,
        dev_task_code=None,
        dispatch_status=dispatch_status,
        sync_engine="assisted",
        already_active=False,
        vehicles_processed=processed,
        marked_sold=marked_sold,
        photos_added=photos_added,
        message=message,
    )


async def cancel_external_source_sync(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
) -> CarrozExternalSyncCancelResponse:
    """Cancela e destrava imediatamente uma sincronização na fila ou em execução."""
    source = await get_external_source(session, workspace_id, source_id)
    cancel_reason = "Sincronização cancelada manualmente pelo operador."
    source.sync_status = "error"
    source.sync_error = cancel_reason
    source.sync_stage = None
    source.sync_heartbeat_at = datetime.now(UTC)
    session.add(source)

    cancelled_code: str | None = None
    if source.last_dev_task_id is not None:
        try:
            from src.slices.dev_tasks.models import (
                DevTask,
                DevTaskNote,
                DevTaskNoteType,
                DevTaskStatus,
            )
            from src.slices.dev_tasks.service import (
                _resolve_agent_profile_for_resume,
                dispatch_next_queued_dev_task,
            )
            from src.slices.terminal.service import rollback_spawned_agent_session

            task = await session.get(DevTask, source.last_dev_task_id)
            if (
                task is not None
                and task.workspace_id == workspace_id
                and task.created_by_actor == "carroz:external_sources"
                and task.status in (DevTaskStatus.PLANNED.value, DevTaskStatus.IN_PROGRESS.value)
            ):
                was_active = task.status == DevTaskStatus.IN_PROGRESS.value
                if task.terminal_session_id and os.getenv("TESTING") != "1":
                    try:
                        await rollback_spawned_agent_session(
                            workspace_id=workspace_id,
                            session_id=task.terminal_session_id,
                            task_code=task.code,
                        )
                    except Exception as exc:
                        logger.warning("Falha ao encerrar sessão PTY ao cancelar %s: %s", task.code, exc)
                task.status = DevTaskStatus.CANCELLED.value
                task.dispatch_status = "cancelled"
                task.dispatch_error = cancel_reason
                task.terminal_session_id = None
                task.updated_at = datetime.now(UTC)
                session.add(
                    DevTaskNote(
                        task_id=task.id,
                        author="carroz:operator",
                        note_type=DevTaskNoteType.DECISION.value,
                        content=cancel_reason,
                    )
                )
                session.add(task)
                cancelled_code = task.code
                await session.flush()
                if was_active and os.getenv("TESTING") != "1":
                    freed_profile = _resolve_agent_profile_for_resume(
                        None, task.agent_profile, task.assigned_agent
                    )
                    await dispatch_next_queued_dev_task(session, workspace_id, freed_profile)
        except ImportError:
            pass

    await session.flush()
    await session.refresh(source)
    return CarrozExternalSyncCancelResponse(
        source=await _build_external_source_response(session, source),
        cancelled_dev_task_code=cancelled_code,
        message=cancel_reason,
    )


async def sync_external_source_from_dev_task_terminal_state(
    session: AsyncSession,
    task_id: uuid.UUID,
    *,
    new_task_status: str,
    reason: str | None = None,
) -> int:
    """Sincroniza `CarrozExternalSource.sync_status = 'error'` quando a DevTask falha/bloqueia."""
    stmt = select(CarrozExternalSource).where(
        CarrozExternalSource.last_dev_task_id == task_id,
        CarrozExternalSource.sync_status.in_(["queued", "running"]),
    )
    rows = list((await session.execute(stmt)).scalars().all())
    if not rows:
        return 0
    now = datetime.now(UTC)
    err_msg = (reason or f"Tarefa '{new_task_status}' no App Agêntico.").strip()[:500]
    for src in rows:
        src.sync_status = "error"
        src.sync_stage = None
        src.sync_heartbeat_at = now
        src.sync_error = err_msg
        session.add(src)
    await session.flush()
    return len(rows)


async def sweep_stalled_worker_external_syncs(session: AsyncSession) -> int:
    """Aplica timeout de 5 min em jobs travados no extrator HTTP Worker Arq."""
    now = datetime.now(UTC)
    cutoff = now - timedelta(minutes=WORKER_HTTP_SYNC_TIMEOUT_MINUTES)
    stmt = select(CarrozExternalSource).where(
        CarrozExternalSource.sync_engine == "worker_http",
        CarrozExternalSource.sync_status.in_(["queued", "running"]),
    )
    rows = list((await session.execute(stmt)).scalars().all())
    timed_out = 0
    for src in rows:
        ref_dt = _ensure_utc(src.sync_heartbeat_at or src.sync_started_at or src.updated_at)
        if ref_dt is None or ref_dt >= cutoff:
            continue
        src.sync_status = "error"
        src.sync_stage = None
        src.sync_heartbeat_at = now
        src.sync_error = (
            f"Tempo limite excedido ({WORKER_HTTP_SYNC_TIMEOUT_MINUTES} min) no extrator HTTP. "
            "Tente sincronizar novamente."
        )
        session.add(src)
        timed_out += 1
    if timed_out > 0:
        await session.flush()
    return timed_out


async def create_external_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozExternalSourceCreate,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> CarrozExternalSourceResponse:
    store = await get_or_create_workspace_store(session, workspace_id)
    normalized_url = _normalize_source_url(req.source_url)
    existing = (
        await session.execute(
            select(CarrozExternalSource).where(
                CarrozExternalSource.store_id == store.id,
                func.rtrim(CarrozExternalSource.source_url, "/") == normalized_url.rstrip("/"),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppException(
            message=f"A vitrine '{normalized_url}' já está cadastrada nesta revenda.",
            status_code=409,
            code="EXTERNAL_SOURCE_DUPLICATE",
        )

    detected_hint = (req.platform_hint or "").strip().lower()[:40] or _detect_platform_hint(
        normalized_url
    )
    is_olx = detected_hint == "olx"
    source = CarrozExternalSource(
        workspace_id=workspace_id,
        store_id=store.id,
        source_url=normalized_url,
        feed_url=None if is_olx else _normalize_optional_feed_url(req.feed_url),
        platform_hint=detected_hint,
        name=req.name,
        whatsapp=req.whatsapp,
        phone=req.phone,
        email=req.email,
        city=req.city,
        state=req.state.upper()[:10] if req.state else None,
        address=req.address,
        instagram_url=req.instagram_url,
        notes=req.notes,
        sync_status="pending",
        is_own_stock=False if is_olx else bool(req.is_own_stock),
        olx_seller_filter=(req.olx_seller_filter or "private") if is_olx else req.olx_seller_filter,
        auto_sync_daily=False if is_olx else req.auto_sync_daily,
        agent_profile=req.agent_profile,
    )
    session.add(source)
    await session.flush()
    await session.refresh(source)

    if req.dispatch_now and not is_olx:
        res = await dispatch_external_source_sync(
            session,
            workspace_id,
            source.id,
            agent_profile=req.agent_profile,
            actor_user_id=actor_user_id,
        )
        return res.source

    return map_external_source_to_response(source)


async def create_external_sources_batch(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CarrozExternalSourceBatchCreate,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> CarrozExternalSourceBatchResponse:
    store = await get_or_create_workspace_store(session, workspace_id)
    existing_rows = (
        await session.execute(
            select(CarrozExternalSource.source_url).where(CarrozExternalSource.store_id == store.id)
        )
    ).scalars().all()
    seen_keys = {u.rstrip("/") for u in existing_rows}

    created_sources: list[CarrozExternalSource] = []
    skipped_urls: list[str] = []

    for raw_url in req.urls:
        clean = (raw_url or "").strip()
        if not clean:
            continue
        normalized_url = _normalize_source_url(clean)
        dedup_key = normalized_url.rstrip("/")
        if dedup_key in seen_keys:
            skipped_urls.append(normalized_url)
            continue
        seen_keys.add(dedup_key)

        src = CarrozExternalSource(
            workspace_id=workspace_id,
            store_id=store.id,
            source_url=normalized_url,
            platform_hint=_detect_platform_hint(normalized_url),
            sync_status="pending",
            is_own_stock=bool(req.is_own_stock),
            auto_sync_daily=req.auto_sync_daily,
            agent_profile=req.agent_profile,
        )
        session.add(src)
        created_sources.append(src)

    await session.flush()

    created_responses: list[CarrozExternalSourceResponse] = []
    dispatched_task_codes: list[str] = []

    for src in created_sources:
        await session.refresh(src)
        if req.dispatch_now:
            res = await dispatch_external_source_sync(
                session,
                workspace_id,
                src.id,
                agent_profile=req.agent_profile,
                actor_user_id=actor_user_id,
            )
            created_responses.append(res.source)
            if res.dev_task_code:
                dispatched_task_codes.append(res.dev_task_code)
        else:
            created_responses.append(map_external_source_to_response(src))

    return CarrozExternalSourceBatchResponse(
        created=created_responses,
        skipped_urls=skipped_urls,
        dispatched_task_codes=dispatched_task_codes,
    )


async def update_external_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    req: CarrozExternalSourceUpdate,
) -> CarrozExternalSourceResponse:
    source = await get_external_source(session, workspace_id, source_id)
    data = req.model_dump(exclude_unset=True)
    if source.platform_hint == "olx":
        if data.get("is_own_stock") is True:
            raise AppException(
                message="Vitrines OLX não podem ser marcadas como Estoque Próprio.",
                status_code=422,
                code="OLX_OWN_STOCK_FORBIDDEN",
            )
        if data.get("auto_sync_daily") is True:
            raise AppException(
                message="Vitrines OLX usam Importação Assistida e não suportam Sync Diário automático.",
                status_code=422,
                code="OLX_AUTO_SYNC_FORBIDDEN",
            )
    if "feed_url" in data:
        normalized_feed = _normalize_optional_feed_url(data["feed_url"])
        data["feed_url"] = normalized_feed
        if normalized_feed and source.sync_status == "blocked_waf" and "sync_status" not in data:
            source.sync_status = "pending"
            source.sync_error = None
    for field, val in data.items():
        if field == "state" and isinstance(val, str):
            val = val.strip().upper()[:10] or None
        setattr(source, field, val)
    session.add(source)
    await session.flush()
    await session.refresh(source)
    return await _build_external_source_response(session, source)


async def delete_external_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
) -> None:
    source = await get_external_source(session, workspace_id, source_id)
    await session.delete(source)
    await session.flush()


async def upsert_external_source_metadata(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    name: str | None = None,
    whatsapp: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    city: str | None = None,
    state: str | None = None,
    address: str | None = None,
    instagram_url: str | None = None,
    platform_hint: str | None = None,
    notes: str | None = None,
    sync_status: str | None = None,
    sync_error: str | None = None,
) -> CarrozExternalSourceResponse:
    source = await get_external_source(session, workspace_id, source_id)
    updates: dict[str, Any] = {
        "name": name,
        "whatsapp": whatsapp,
        "phone": phone,
        "email": email,
        "city": city,
        "state": state,
        "address": address,
        "instagram_url": instagram_url,
        "platform_hint": platform_hint,
        "notes": notes,
        "sync_status": sync_status,
        "sync_error": sync_error,
    }
    for field, val in updates.items():
        if val is None:
            continue
        clean = str(val).strip()
        if not clean:
            continue
        if field == "state":
            clean = clean.upper()[:10]
        setattr(source, field, clean)

    session.add(source)
    await session.flush()
    await session.refresh(source)
    return await _build_external_source_response(session, source)


async def _resolve_workspace_uploader_user_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
) -> uuid.UUID:
    if actor_user_id is not None:
        return actor_user_id
    ws = await session.get(Workspace, workspace_id)
    if ws is not None:
        return ws.owner_id
    raise NotFoundException(message="Workspace não encontrado.")


async def _recompute_external_source_count(
    session: AsyncSession,
    source: CarrozExternalSource,
) -> int:
    count_val = (
        await session.execute(
            select(func.count(CarrozVehicle.id)).where(
                CarrozVehicle.external_source_id == source.id,
                CarrozVehicle.status == "available",
            )
        )
    ).scalar() or 0
    source.vehicles_count = int(count_val)
    session.add(source)
    await session.flush()
    return source.vehicles_count


async def _persist_downloaded_vehicle_photos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    uploader_id: uuid.UUID,
    vehicle: CarrozVehicle,
    downloaded_items: list[tuple[str, bytes, str, str]],
    existing_photos: list[CarrozVehiclePhoto],
) -> int:
    if not downloaded_items:
        return 0
    next_order = max((p.sort_order for p in existing_photos), default=-1) + 1
    has_cover = any(p.is_cover for p in existing_photos)
    photos_added = 0
    for clean_purl, img_bytes, img_filename, img_ct in downloaded_items:
        stored_file = await upload_workspace_file(
            session=session,
            workspace_id=workspace_id,
            user_id=uploader_id,
            filename=img_filename,
            content_type=img_ct,
            data=img_bytes,
            is_public=False,
            entity_type="carroz_vehicle",
            entity_id=str(vehicle.id),
            category="vehicle_photo",
            scope="module",
            deduplicate_module_checksum=False,
        )
        is_cover_photo = not has_cover and photos_added == 0
        photo = CarrozVehiclePhoto(
            workspace_id=workspace_id,
            vehicle_id=vehicle.id,
            stored_file_id=stored_file.id,
            sort_order=next_order,
            is_cover=is_cover_photo,
            source_url=clean_purl,
        )
        session.add(photo)
        next_order += 1
        photos_added += 1
    await session.flush()
    return photos_added


async def upsert_external_vehicle(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    payload: dict[str, Any],
    *,
    actor_user_id: uuid.UUID | None = None,
    sync_run_id: uuid.UUID | None = None,
) -> tuple[CarrozVehicle, bool, int, int, list[str]]:
    source = await get_external_source(session, workspace_id, source_id)
    ext_id = str(payload.get("external_id") or "").strip()[:160]
    if not ext_id:
        raise AppException(
            message="Informe 'external_id' estável para o veículo captado.",
            status_code=400,
            code="EXTERNAL_ID_REQUIRED",
        )

    brand = normalize_vehicle_brand(str(payload.get("brand") or ""))
    model = normalize_vehicle_model(str(payload.get("model") or ""))
    if not brand or not model:
        raise AppException(
            message="Informe marca e modelo do veículo captado.",
            status_code=400,
            code="BRAND_MODEL_REQUIRED",
        )

    manufacture_year = int(payload.get("manufacture_year") or datetime.now(UTC).year)
    model_year = int(payload.get("model_year") or manufacture_year)
    asking_price_cents = max(0, int(payload.get("asking_price_cents") or 0))
    mileage_km = max(0, int(payload.get("mileage_km") or 0))

    vehicle_type = str(payload.get("vehicle_type") or "carros").strip().lower()
    if vehicle_type not in ("carros", "motos", "caminhoes"):
        vehicle_type = "carros"

    version = normalize_vehicle_version(
        str(payload.get("version")) if payload.get("version") is not None else None
    )
    color = str(payload.get("color") or "").strip()[:60] or None
    fuel = str(payload.get("fuel") or "").strip()[:60] or None
    transmission = str(payload.get("transmission") or "").strip()[:60] or None
    plate = str(payload.get("plate") or "").strip().upper()[:16] or None
    description = str(payload.get("description") or "").strip()[:5000] or None
    external_url = str(payload.get("external_url") or "").strip()[:500] or None
    external_seller_name = (
        str(payload.get("external_seller_name") or "").strip()[:160] or None
    )
    external_seller_contact = (
        str(payload.get("external_seller_contact") or "").strip()[:80] or None
    )
    external_seller_type = (
        str(payload.get("external_seller_type") or "").strip()[:20] or None
    )
    external_location = str(payload.get("external_location") or "").strip()[:160] or None

    now = datetime.now(UTC)
    existing_stmt = (
        select(CarrozVehicle)
        .options(
            selectinload(CarrozVehicle.photos),
            selectinload(CarrozVehicle.costs),
            selectinload(CarrozVehicle.external_source),
        )
        .where(
            CarrozVehicle.store_id == source.store_id,
            CarrozVehicle.external_source_id == source.id,
            CarrozVehicle.external_id == ext_id,
        )
    )
    vehicle = (await session.execute(existing_stmt)).scalar_one_or_none()
    if vehicle is None and source.is_own_stock:
        target_norm_plate = _normalize_full_brazilian_plate(plate)
        if target_norm_plate is not None:
            manual_candidates = (
                await session.execute(
                    select(CarrozVehicle)
                    .options(
                        selectinload(CarrozVehicle.photos),
                        selectinload(CarrozVehicle.costs),
                        selectinload(CarrozVehicle.external_source),
                    )
                    .where(
                        CarrozVehicle.store_id == source.store_id,
                        CarrozVehicle.external_source_id.is_(None),
                        CarrozVehicle.status != "sold",
                        CarrozVehicle.plate.is_not(None),
                    )
                    .order_by(CarrozVehicle.created_at.desc())
                )
            ).scalars().all()
            for candidate in manual_candidates:
                if _normalize_full_brazilian_plate(candidate.plate) == target_norm_plate:
                    vehicle = candidate
                    vehicle.external_source_id = source.id
                    vehicle.external_id = ext_id
                    break

    created = False
    previous_price_cents = int(vehicle.asking_price_cents or 0) if vehicle is not None else 0
    effective_run_id = sync_run_id or uuid.uuid4()

    if vehicle is None:
        created = True
        slug = await generate_unique_slug(
            session,
            CarrozVehicle,
            raw_value=f"{brand}-{model}-{model_year}",
            scope_filters=(CarrozVehicle.store_id == source.store_id,),
            fallback="veiculo",
            max_length=180,
        )
        vehicle = CarrozVehicle(
            workspace_id=workspace_id,
            store_id=source.store_id,
            slug=slug,
            status="available",
            vehicle_type=vehicle_type,
            brand=brand,
            model=model,
            version=version,
            manufacture_year=manufacture_year,
            model_year=model_year,
            color=color,
            fuel=fuel,
            transmission=transmission,
            mileage_km=mileage_km,
            plate=plate,
            asking_price_cents=asking_price_cents,
            acquisition_cost_cents=0,
            description=description,
            external_source_id=source.id,
            external_id=ext_id,
            external_url=external_url,
            external_seller_name=external_seller_name,
            external_seller_contact=external_seller_contact,
            external_seller_type=external_seller_type,
            external_location=external_location,
            last_seen_at=now,
            published_at=now,
        )
        session.add(vehicle)
        await session.flush()
        session.add(
            CarrozExternalSyncEvent(
                workspace_id=workspace_id,
                store_id=source.store_id,
                external_source_id=source.id,
                vehicle_id=vehicle.id,
                sync_run_id=effective_run_id,
                event_type="added",
                previous_price_cents=None,
                new_price_cents=asking_price_cents or None,
                detected_at=now,
            )
        )
        await session.flush()
    else:
        vehicle.brand = brand
        vehicle.model = model
        vehicle.vehicle_type = vehicle_type
        vehicle.version = version
        vehicle.manufacture_year = manufacture_year
        vehicle.model_year = model_year
        vehicle.asking_price_cents = asking_price_cents
        vehicle.mileage_km = mileage_km
        if color is not None:
            vehicle.color = color
        if fuel is not None:
            vehicle.fuel = fuel
        if transmission is not None:
            vehicle.transmission = transmission
        if plate is not None:
            vehicle.plate = plate
        if description is not None:
            vehicle.description = description
        if external_url is not None:
            vehicle.external_url = external_url
        if external_seller_name is not None:
            vehicle.external_seller_name = external_seller_name
        if external_seller_contact is not None:
            vehicle.external_seller_contact = external_seller_contact
        if external_seller_type is not None:
            vehicle.external_seller_type = external_seller_type
        if external_location is not None:
            vehicle.external_location = external_location
        vehicle.last_seen_at = now
        if vehicle.status == "sold":
            has_closed_sale = (
                await session.execute(
                    select(CarrozSale.id)
                    .where(CarrozSale.vehicle_id == vehicle.id)
                    .limit(1)
                )
            ).scalar_one_or_none() is not None
            if not has_closed_sale:
                vehicle.status = "available"
        if vehicle.published_at is None:
            vehicle.published_at = now
        session.add(vehicle)
        if (
            previous_price_cents > 0
            and asking_price_cents > 0
            and previous_price_cents != asking_price_cents
        ):
            session.add(
                CarrozExternalSyncEvent(
                    workspace_id=workspace_id,
                    store_id=source.store_id,
                    external_source_id=source.id,
                    vehicle_id=vehicle.id,
                    sync_run_id=effective_run_id,
                    event_type="price_changed",
                    previous_price_cents=previous_price_cents,
                    new_price_cents=asking_price_cents,
                    detected_at=now,
                )
            )
        await session.flush()

    loaded_vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle.id)
    existing_photos = list(loaded_vehicle.photos or [])
    existing_source_urls = {p.source_url for p in existing_photos if p.source_url}
    remaining = max(0, _MAX_EXTERNAL_VEHICLE_PHOTOS - len(existing_photos))

    raw_photo_urls = payload.get("photo_urls") or []
    photos_added = 0
    photos_failed = 0
    photo_errors: list[str] = []
    if isinstance(raw_photo_urls, list) and remaining > 0:
        referer = external_url or source.source_url
        downloaded_items, photos_failed, photo_errors = await _download_photo_candidates(
            [str(u) for u in raw_photo_urls],
            referer=referer,
            limit=remaining,
            skip_urls=existing_source_urls,
        )
        if downloaded_items:
            uploader_id = await _resolve_workspace_uploader_user_id(
                session, workspace_id, actor_user_id
            )
            photos_added = await _persist_downloaded_vehicle_photos(
                session,
                workspace_id,
                uploader_id,
                loaded_vehicle,
                downloaded_items,
                existing_photos,
            )

    if source.sync_status in ("pending", "queued"):
        source.sync_status = "running"
    if source.platform_hint != "olx" and loaded_vehicle.status != "sold":
        await _suppress_matching_olx_vehicles(
            session,
            workspace_id,
            source.store_id,
            loaded_vehicle,
            sync_run_id=effective_run_id,
        )
    await _recompute_external_source_count(session, source)

    final_vehicle = await _load_vehicle_or_404(session, workspace_id, loaded_vehicle.id)
    return final_vehicle, created, photos_added, photos_failed, photo_errors[:10]


def _is_ignored_image_url(url: str) -> bool:
    lower = (url or "").strip().lower()
    if not lower or lower.startswith("data:"):
        return True
    if not lower.startswith(("http://", "https://")):
        return True
    if lower.endswith(".svg") or ".svg?" in lower:
        return True
    parsed_path = (urlparse(lower).path or "").rstrip("/")
    if parsed_path.endswith("/fotos") or not parsed_path:
        return True
    return any(pattern in lower for pattern in _IGNORED_IMAGE_URL_PATTERNS)


class _VehicleImageHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.candidates: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        if tag == "meta":
            prop = attr_map.get("property", "").lower()
            name = attr_map.get("name", "").lower()
            if prop in ("og:image", "twitter:image") or name in ("twitter:image", "og:image"):
                content = attr_map.get("content", "")
                if content:
                    self.candidates.append(content)
            return
        if tag == "img":
            for key in ("data-src", "data-lazy", "data-lazy-src", "data-original", "src"):
                val = attr_map.get(key, "")
                if val:
                    self.candidates.append(val)
            return
        if tag == "a":
            href = attr_map.get("href", "")
            if href and re.search(r"\.(?:jpg|jpeg|png|webp)(?:\?|$)", href, re.IGNORECASE):
                self.candidates.append(href)


def extract_vehicle_photo_urls_from_html(
    html: str,
    page_url: str,
    platform_hint: str = "generic",
) -> list[str]:
    if not html:
        return []

    ordered: list[str] = []
    seen: set[str] = set()

    def _add(raw_candidate: str) -> None:
        resolved = urljoin(page_url, (raw_candidate or "").strip())
        if _is_ignored_image_url(resolved):
            return
        clean = resolved[:500]
        if clean not in seen:
            seen.add(clean)
            ordered.append(clean)

    if platform_hint == "autocerto" or "autocerto.com/fotos/" in html.lower():
        for match in _AUTOCERTO_PHOTO_RE.findall(html):
            _add(match)
        if ordered:
            return ordered

    parser = _VehicleImageHTMLParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass

    for cand in parser.candidates:
        _add(cand)

    for match in _GENERIC_IMAGE_URL_RE.findall(html):
        _add(match)

    return ordered


def _is_waf_blocked_response(status_code: int, headers: httpx.Headers, body: str) -> bool:
    if status_code == 202 and headers.get("x-amzn-waf-action"):
        return True
    if status_code in (403, 429, 503):
        lower_body = (body or "")[:8000].lower()
        markers = (
            "cf-challenge",
            "turnstile",
            "aws-waf",
            "g-recaptcha",
            "hcaptcha",
            "just a moment",
        )
        return any(marker in lower_body for marker in markers)
    return False


async def _fetch_external_vehicle_page(
    url: str,
    *,
    referer: str | None,
    client: httpx.AsyncClient,
) -> tuple[str | None, str | None, str | None]:
    current_url = _validate_external_image_url(url)
    headers = _build_external_http_headers(referer=referer, accept_image=False)
    for _ in range(4):
        current_url = _validate_external_image_url(current_url)
        try:
            resp = await client.get(current_url, headers=headers)
        except httpx.HTTPError as exc:
            return None, None, f"Erro ao abrir anúncio ({exc.__class__.__name__})"
        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                return None, None, f"Redirect {resp.status_code} sem Location"
            current_url = urljoin(current_url, location)
            continue
        body = resp.text or ""
        if _is_waf_blocked_response(resp.status_code, resp.headers, body):
            return None, None, f"Bloqueio WAF/anti-bot (HTTP {resp.status_code})"
        if resp.status_code != 200:
            return None, None, f"HTTP {resp.status_code} ao abrir anúncio"
        return body, current_url, None
    return None, None, "Muitos redirecionamentos ao abrir anúncio"


async def backfill_external_source_photos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID | None = None,
    limit: int = 100,
) -> CarrozExternalPhotoBackfillResponse:
    source = await get_external_source(session, workspace_id, source_id)
    safe_limit = max(1, min(int(limit or 100), 500))
    no_photos_cond = ~exists(
        select(1).where(CarrozVehiclePhoto.vehicle_id == CarrozVehicle.id)
    )
    stmt = (
        select(CarrozVehicle)
        .options(selectinload(CarrozVehicle.photos))
        .where(
            CarrozVehicle.workspace_id == workspace_id,
            CarrozVehicle.external_source_id == source.id,
            CarrozVehicle.status != "sold",
            CarrozVehicle.external_url.is_not(None),
            no_photos_cond,
        )
        .order_by(CarrozVehicle.created_at.desc())
        .limit(safe_limit)
    )
    vehicles = list((await session.execute(stmt)).scalars().all())
    if not vehicles:
        return CarrozExternalPhotoBackfillResponse(
            source_id=source.id,
            vehicles_scanned=0,
            vehicles_updated=0,
            vehicles_without_remote_photos=0,
            photos_added=0,
            photos_failed=0,
            errors=[],
        )

    uploader_id = await _resolve_workspace_uploader_user_id(session, workspace_id, actor_user_id)
    page_sem = asyncio.Semaphore(_EXTERNAL_BACKFILL_PAGE_CONCURRENCY)
    vehicles_updated = 0
    vehicles_without_remote_photos = 0
    total_photos_added = 0
    total_photos_failed = 0
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as page_client:
        async def _fetch_for_vehicle(
            veh: CarrozVehicle,
        ) -> tuple[CarrozVehicle, str | None, str | None, str | None]:
            async with page_sem:
                try:
                    html, final_url, err = await _fetch_external_vehicle_page(
                        str(veh.external_url),
                        referer=source.source_url,
                        client=page_client,
                    )
                    return veh, html, final_url, err
                except AppException as exc:
                    return veh, None, None, exc.message
                except Exception as exc:
                    return veh, None, None, str(exc)

        page_results = await asyncio.gather(*(_fetch_for_vehicle(v) for v in vehicles))

    for veh, html, final_url, page_err in page_results:
        if page_err or not html:
            errors.append(f"{veh.external_url}: {page_err or 'HTML vazio'}")
            continue

        photo_urls = extract_vehicle_photo_urls_from_html(
            html,
            final_url or str(veh.external_url),
            source.platform_hint,
        )
        if not photo_urls:
            vehicles_without_remote_photos += 1
            continue

        downloaded_items, failed_cnt, dl_errors = await _download_photo_candidates(
            photo_urls,
            referer=final_url or str(veh.external_url),
            limit=_MAX_EXTERNAL_VEHICLE_PHOTOS,
        )
        total_photos_failed += failed_cnt
        errors.extend(dl_errors)

        if downloaded_items:
            added = await _persist_downloaded_vehicle_photos(
                session,
                workspace_id,
                uploader_id,
                veh,
                downloaded_items,
                list(veh.photos or []),
            )
            if added > 0:
                vehicles_updated += 1
                total_photos_added += added

    return CarrozExternalPhotoBackfillResponse(
        source_id=source.id,
        vehicles_scanned=len(vehicles),
        vehicles_updated=vehicles_updated,
        vehicles_without_remote_photos=vehicles_without_remote_photos,
        photos_added=total_photos_added,
        photos_failed=total_photos_failed,
        errors=errors[:20],
    )


async def test_external_source_feed(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    feed_url: str | None = None,
) -> CarrozExternalFeedTestResponse:
    """Lê o feed oficial XML/JSON e retorna prévia estruturada sem gravar no banco."""
    source = await get_external_source(session, workspace_id, source_id)
    candidate_url = feed_url if feed_url is not None else source.feed_url
    normalized_url = _normalize_optional_feed_url(candidate_url)
    if not normalized_url:
        raise AppException(
            message="Informe a URL do feed XML ou JSON para testar.",
            status_code=422,
            code="MISSING_FEED_URL",
        )

    try:
        catalog, detected_format = await fetch_and_extract_feed(normalized_url)
    except (FeedExtractionError, WafBlockedError) as exc:
        raise AppException(
            message=str(exc),
            status_code=422,
            code="FEED_TEST_FAILED",
        ) from exc

    vehicles = catalog.vehicles
    vehicles_found = len(vehicles)
    vehicles_with_photos = sum(1 for item in vehicles if item.photo_urls)
    total_photos = sum(len(item.photo_urls) for item in vehicles)
    without_photos = vehicles_found - vehicles_with_photos
    warning = (
        f"{without_photos} veículo(s) no feed estão sem URL de foto."
        if without_photos > 0
        else None
    )
    sample = [
        CarrozExternalFeedPreviewItem(
            external_id=item.external_id,
            brand=item.brand,
            model=item.model,
            version=item.version,
            model_year=item.model_year,
            asking_price_cents=item.asking_price_cents,
            mileage_km=item.mileage_km,
            photos_count=len(item.photo_urls),
            external_url=item.external_url,
        )
        for item in vehicles[:5]
    ]
    return CarrozExternalFeedTestResponse(
        feed_url=normalized_url,
        detected_format=detected_format,
        vehicles_found=vehicles_found,
        vehicles_with_photos=vehicles_with_photos,
        total_photos=total_photos,
        store_name=catalog.store.name,
        sample=sample,
        warning=warning,
    )


async def reconcile_external_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    seen_external_ids: list[str] | None = None,
    complete_scan: bool = True,
    sync_status: str = "synced",
    sync_error: str | None = None,
    sync_run_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    source = await get_external_source(session, workspace_id, source_id)
    seen_clean = {str(x).strip() for x in (seen_external_ids or []) if str(x).strip()}
    marked_sold = 0
    mass_drop_blocked = False
    now = datetime.now(UTC)
    effective_run_id = sync_run_id or uuid.uuid4()

    if complete_scan and sync_status == "synced" and len(seen_clean) > 0:
        active_vehicles = (
            await session.execute(
                select(CarrozVehicle).where(
                    CarrozVehicle.external_source_id == source.id,
                    CarrozVehicle.status.in_(["available", "preparation", "reserved"]),
                )
            )
        ).scalars().all()
        tracked_active = [veh for veh in active_vehicles if veh.external_id]
        missing_vehicles = [veh for veh in tracked_active if veh.external_id not in seen_clean]
        if len(tracked_active) >= 10 and (len(missing_vehicles) / len(tracked_active)) >= 0.70:
            mass_drop_blocked = True
            sync_status = "error"
            sync_error = (
                "Baixa automática bloqueada por segurança: queda anormal detectada "
                f"({len(missing_vehicles)}/{len(tracked_active)} veículos ausentes neste scan). "
                "Verifique o layout da vitrine."
            )
        else:
            for veh in missing_vehicles:
                veh.status = "sold"
                session.add(veh)
                session.add(
                    CarrozExternalSyncEvent(
                        workspace_id=workspace_id,
                        store_id=source.store_id,
                        external_source_id=source.id,
                        vehicle_id=veh.id,
                        sync_run_id=effective_run_id,
                        event_type="removed_sold",
                        previous_price_cents=int(veh.asking_price_cents or 0) or None,
                        new_price_cents=None,
                        detected_at=now,
                    )
                )
                marked_sold += 1
            await session.flush()

    vehicles_count = await _recompute_external_source_count(session, source)
    source.sync_status = sync_status
    source.sync_error = sync_error.strip() if sync_error else None
    source.sync_stage = None
    source.sync_heartbeat_at = now
    if sync_status == "synced":
        prev_run_id = source.last_sync_run_id
        if sync_run_id is None:
            since_ref = _ensure_utc(source.sync_started_at or source.last_synced_at) or (
                now - timedelta(minutes=30)
            )
            upd = (
                update(CarrozExternalSyncEvent)
                .where(
                    CarrozExternalSyncEvent.external_source_id == source.id,
                    CarrozExternalSyncEvent.detected_at >= since_ref,
                )
                .values(sync_run_id=effective_run_id)
            )
            if prev_run_id is not None:
                upd = upd.where(CarrozExternalSyncEvent.sync_run_id != prev_run_id)
            await session.execute(upd)
        if source.last_synced_at is not None:
            source.previous_synced_at = source.last_synced_at
        source.last_synced_at = now
        source.last_sync_run_id = effective_run_id
    session.add(source)

    dev_task_status: str | None = None
    reconciled_task = None
    if source.last_dev_task_id is not None:
        try:
            from src.slices.dev_tasks.models import (
                DevTask,
                DevTaskNote,
                DevTaskNoteType,
                DevTaskStatus,
            )

            task = await session.get(DevTask, source.last_dev_task_id)
            if task is not None and task.workspace_id == workspace_id:
                now = datetime.now(UTC)
                if sync_status == "synced":
                    summary = (
                        f"Vitrine sincronizada: {vehicles_count} veículos ativos, "
                        f"{marked_sold} marcados como vendidos."
                    )
                    task.status = DevTaskStatus.COMPLETED.value
                    task.dispatch_status = "completed"
                    task.dispatch_error = None
                    task.delivery_summary = summary
                    task.updated_at = now
                    session.add(
                        DevTaskNote(
                            task_id=task.id,
                            author="carroz:mcp",
                            note_type=DevTaskNoteType.PROGRESS.value,
                            content=summary,
                        )
                    )
                elif sync_status in ("blocked_waf", "error"):
                    err_msg = (
                        source.sync_error
                        or "Vitrine bloqueada por proteção WAF/anti-bot ou falha de acesso."
                    )
                    task.status = DevTaskStatus.BLOCKED.value
                    task.dispatch_status = "blocked"
                    task.dispatch_error = err_msg
                    task.updated_at = now
                    session.add(
                        DevTaskNote(
                            task_id=task.id,
                            author="carroz:mcp",
                            note_type=DevTaskNoteType.BLOCKER.value,
                            content=err_msg,
                        )
                    )
                dev_task_status = task.status
                reconciled_task = task
                session.add(task)
        except ImportError:
            pass

    await session.flush()

    if (
        reconciled_task is not None
        and sync_status in ("synced", "blocked_waf", "error")
        and os.getenv("TESTING") != "1"
    ):
        try:
            from src.slices.dev_tasks.service import (
                _resolve_agent_profile_for_resume,
                dispatch_next_queued_dev_task,
            )

            freed_profile = _resolve_agent_profile_for_resume(
                None,
                reconciled_task.agent_profile,
                reconciled_task.assigned_agent,
            )
            await dispatch_next_queued_dev_task(session, workspace_id, freed_profile)
        except Exception as exc:
            logger.warning(
                "Falha não bloqueante ao avançar fila após reconcile da vitrine %s: %s",
                source.id,
                exc,
            )
    return {
        "source_id": str(source.id),
        "sync_status": source.sync_status,
        "sync_error": source.sync_error,
        "vehicles_count": vehicles_count,
        "marked_sold": marked_sold,
        "mass_drop_blocked": mass_drop_blocked,
        "dev_task_id": str(source.last_dev_task_id) if source.last_dev_task_id else None,
        "dev_task_status": dev_task_status,
    }


async def sweep_daily_external_syncs(session: AsyncSession) -> dict[str, int]:
    """Enfileira sincronizações diárias para Vitrines Externas com auto_sync_daily=True."""
    cutoff = datetime.now(UTC) - timedelta(hours=20)
    stmt = select(CarrozExternalSource).where(
        CarrozExternalSource.auto_sync_daily.is_(True),
        CarrozExternalSource.platform_hint != "olx",
        CarrozExternalSource.sync_status.notin_(["blocked_waf", "queued", "running"]),
    )
    sources = list((await session.execute(stmt)).scalars().all())
    enqueued = 0
    for src in sources:
        last_at = src.last_synced_at
        if last_at is not None:
            if last_at.tzinfo is None:
                last_at = last_at.replace(tzinfo=UTC)
            if last_at > cutoff:
                continue
        await dispatch_external_source_sync(
            session,
            src.workspace_id,
            src.id,
            agent_profile=src.agent_profile,
        )
        enqueued += 1
    await session.flush()
    return {"enqueued": enqueued}


async def get_catalog_sync_diff(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    window: str = "last_sync",
    event_type: str = "all",
    origin: str = "all",
    source_id: uuid.UUID | None = None,
    include_financials: bool = True,
) -> CarrozCatalogSyncDiffResponse:
    """Retorna painel completo de diferenças das sincronizações (novos, preço e vendidos)."""
    valid_window = window if window in ("last_sync", "24h", "7d", "30d") else "last_sync"
    all_sources = list(
        (
            await session.execute(
                select(CarrozExternalSource)
                .where(CarrozExternalSource.workspace_id == workspace_id)
                .order_by(CarrozExternalSource.is_own_stock.desc(), CarrozExternalSource.name.asc())
            )
        )
        .scalars()
        .all()
    )

    target_sources = [
        src
        for src in all_sources
        if (origin != "own" or src.is_own_stock)
        and (origin != "external" or not src.is_own_stock)
        and (source_id is None or src.id == source_id)
    ]

    if not target_sources:
        return CarrozCatalogSyncDiffResponse(
            summary=CarrozCatalogSyncDiffSummary(window=valid_window),  # type: ignore[arg-type]
            sources=[],
            items=[],
        )

    source_map = {src.id: src for src in target_sources}
    now = datetime.now(UTC)
    window_delta_map = {
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "30d": timedelta(days=30),
    }

    events: list[CarrozExternalSyncEvent] = []
    if valid_window == "last_sync":
        run_pairs = [
            (src.id, src.last_sync_run_id)
            for src in target_sources
            if src.last_sync_run_id is not None
        ]
        if run_pairs:
            run_conds = [
                (CarrozExternalSyncEvent.external_source_id == sid)
                & (CarrozExternalSyncEvent.sync_run_id == rid)
                for sid, rid in run_pairs
            ]
            events = list(
                (
                    await session.execute(
                        select(CarrozExternalSyncEvent)
                        .options(
                            selectinload(CarrozExternalSyncEvent.vehicle).selectinload(
                                CarrozVehicle.photos
                            ),
                            selectinload(CarrozExternalSyncEvent.vehicle).selectinload(
                                CarrozVehicle.costs
                            ),
                            selectinload(CarrozExternalSyncEvent.vehicle).selectinload(
                                CarrozVehicle.external_source
                            ),
                        )
                        .where(
                            CarrozExternalSyncEvent.workspace_id == workspace_id,
                            or_(*run_conds),
                        )
                        .order_by(CarrozExternalSyncEvent.detected_at.desc())
                    )
                )
                .scalars()
                .all()
            )
        fallback_sources = [
            src
            for src in target_sources
            if src.last_sync_run_id is None and src.last_synced_at is not None
        ]
    else:
        since_dt = now - window_delta_map[valid_window]
        target_ids = list(source_map.keys())
        events = list(
            (
                await session.execute(
                    select(CarrozExternalSyncEvent)
                    .options(
                        selectinload(CarrozExternalSyncEvent.vehicle).selectinload(
                            CarrozVehicle.photos
                        ),
                        selectinload(CarrozExternalSyncEvent.vehicle).selectinload(
                            CarrozVehicle.costs
                        ),
                        selectinload(CarrozExternalSyncEvent.vehicle).selectinload(
                            CarrozVehicle.external_source
                        ),
                    )
                    .where(
                        CarrozExternalSyncEvent.workspace_id == workspace_id,
                        CarrozExternalSyncEvent.external_source_id.in_(target_ids),
                        CarrozExternalSyncEvent.detected_at >= since_dt,
                    )
                    .order_by(CarrozExternalSyncEvent.detected_at.desc())
                )
            )
            .scalars()
            .all()
        )
        sources_with_events = {ev.external_source_id for ev in events}
        fallback_sources = [
            src
            for src in target_sources
            if src.last_sync_run_id is None and src.id not in sources_with_events
        ]

    raw_items: list[CarrozCatalogSyncDiffItem] = []
    seen_fallback_pairs: set[tuple[uuid.UUID, str]] = {
        (ev.vehicle_id, ev.event_type) for ev in events
    }

    for ev in events:
        if ev.vehicle is None or ev.external_source_id not in source_map:
            continue
        src = source_map[ev.external_source_id]
        ev_type = ev.event_type if ev.event_type in ("added", "price_changed", "removed_sold") else "added"
        prev_c = ev.previous_price_cents
        new_c = ev.new_price_cents
        delta_c: int | None = None
        delta_pct: float | None = None
        if ev_type == "price_changed" and prev_c is not None and new_c is not None and prev_c > 0:
            delta_c = new_c - prev_c
            delta_pct = round((delta_c / prev_c) * 100.0, 2)
        raw_items.append(
            CarrozCatalogSyncDiffItem(
                id=str(ev.id),
                event_type=ev_type,  # type: ignore[arg-type]
                detected_at=_ensure_utc(ev.detected_at) or now,
                source_id=src.id,
                source_name=src.name or src.source_url,
                is_own_stock=bool(src.is_own_stock),
                previous_price_cents=prev_c,
                new_price_cents=new_c,
                price_delta_cents=delta_c,
                price_delta_percent=delta_pct,
                vehicle=map_vehicle_to_response(ev.vehicle, include_financials=include_financials),
            )
        )

    # Fallback Dia 1: vitrines sincronizadas antes desta migração (sem last_sync_run_id ainda)
    if fallback_sources:
        fb_conds = []
        for src in fallback_sources:
            if valid_window == "last_sync" and src.last_synced_at is not None:
                ref_dt = (_ensure_utc(src.last_synced_at) or now) - timedelta(hours=2)
            else:
                ref_dt = now - window_delta_map.get(valid_window, timedelta(days=7))
            fb_conds.append(
                (CarrozVehicle.external_source_id == src.id) & (CarrozVehicle.created_at >= ref_dt)
            )
        if fb_conds:
            fb_vehicles = (
                await session.execute(
                    select(CarrozVehicle)
                    .options(
                        selectinload(CarrozVehicle.photos),
                        selectinload(CarrozVehicle.costs),
                        selectinload(CarrozVehicle.external_source),
                    )
                    .where(
                        CarrozVehicle.workspace_id == workspace_id,
                        CarrozVehicle.status != "sold",
                        or_(*fb_conds),
                    )
                    .order_by(CarrozVehicle.created_at.desc())
                )
            ).scalars().all()
            for veh in fb_vehicles:
                if veh.external_source_id is None or veh.external_source_id not in source_map:
                    continue
                if (veh.id, "added") in seen_fallback_pairs:
                    continue
                seen_fallback_pairs.add((veh.id, "added"))
                src = source_map[veh.external_source_id]
                raw_items.append(
                    CarrozCatalogSyncDiffItem(
                        id=f"fallback-{veh.id}",
                        event_type="added",
                        detected_at=_ensure_utc(veh.created_at) or now,
                        source_id=src.id,
                        source_name=src.name or src.source_url,
                        is_own_stock=bool(src.is_own_stock),
                        previous_price_cents=None,
                        new_price_cents=int(veh.asking_price_cents or 0) or None,
                        price_delta_cents=None,
                        price_delta_percent=None,
                        vehicle=map_vehicle_to_response(
                            veh, include_financials=include_financials
                        ),
                    )
                )

    raw_items.sort(key=lambda item: item.detected_at, reverse=True)

    counts_by_source: dict[uuid.UUID, dict[str, int]] = {
        src.id: {"added": 0, "price_changed": 0, "removed_sold": 0}
        for src in all_sources
    }
    added_count = 0
    price_changed_count = 0
    removed_sold_count = 0
    for item in raw_items:
        bucket = counts_by_source.setdefault(
            item.source_id, {"added": 0, "price_changed": 0, "removed_sold": 0}
        )
        bucket[item.event_type] += 1
        if item.event_type == "added":
            added_count += 1
        elif item.event_type == "price_changed":
            price_changed_count += 1
        elif item.event_type == "removed_sold":
            removed_sold_count += 1

    filtered_items = (
        [item for item in raw_items if item.event_type == event_type]
        if event_type in ("added", "price_changed", "removed_sold")
        else raw_items
    )

    latest_synced = max(
        (
            dt
            for src in target_sources
            if src.last_synced_at is not None
            for dt in [_ensure_utc(src.last_synced_at)]
            if dt is not None
        ),
        default=None,
    )
    source_summaries = [
        CarrozCatalogSyncDiffSourceSummary(
            id=src.id,
            name=src.name or src.source_url,
            is_own_stock=bool(src.is_own_stock),
            last_synced_at=src.last_synced_at,
            previous_synced_at=src.previous_synced_at,
            added_count=counts_by_source[src.id]["added"],
            price_changed_count=counts_by_source[src.id]["price_changed"],
            removed_sold_count=counts_by_source[src.id]["removed_sold"],
            total_changes=sum(counts_by_source[src.id].values()),
        )
        for src in all_sources
        if (origin != "own" or src.is_own_stock) and (origin != "external" or not src.is_own_stock)
    ]

    return CarrozCatalogSyncDiffResponse(
        summary=CarrozCatalogSyncDiffSummary(
            window=valid_window,  # type: ignore[arg-type]
            added_count=added_count,
            price_changed_count=price_changed_count,
            removed_sold_count=removed_sold_count,
            total_changes=added_count + price_changed_count + removed_sold_count,
            sources_count=len(target_sources),
            latest_synced_at=latest_synced,
        ),
        sources=source_summaries,
        items=filtered_items,
    )
