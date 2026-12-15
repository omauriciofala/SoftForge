from __future__ import annotations

import ipaddress
import logging
import os
import posixpath
import socket
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
from sqlalchemy import func, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import generate_unique_slug, slugify_kebab
from src.slices.auth.schemas import TokenResponse, UserRegisterRequest
from src.slices.auth.service import create_tokens_for_user, create_user
from src.slices.carroz.models import (
    CarrozExternalSource,
    CarrozLead,
    CarrozProposal,
    CarrozSale,
    CarrozStore,
    CarrozVehicle,
    CarrozVehicleCost,
    CarrozVehiclePhoto,
)
from src.slices.carroz.schemas import (
    CarrozAdminStoreRow,
    CarrozExternalSourceBatchCreate,
    CarrozExternalSourceBatchResponse,
    CarrozExternalSourceCreate,
    CarrozExternalSourceResponse,
    CarrozExternalSourceSummary,
    CarrozExternalSourceUpdate,
    CarrozExternalSyncDispatchResponse,
    CarrozLeadCreate,
    CarrozLeadResponse,
    CarrozLeadUpdate,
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
from src.slices.workspaces.models import Workspace
from src.slices.workspaces.schemas import WorkspaceCreate
from src.slices.workspaces.service import create_workspace

logger = logging.getLogger(__name__)


def _build_photo_response(photo: CarrozVehiclePhoto) -> CarrozVehiclePhotoResponse:
    return CarrozVehiclePhotoResponse(
        id=photo.id,
        vehicle_id=photo.vehicle_id,
        stored_file_id=photo.stored_file_id,
        sort_order=photo.sort_order,
        is_cover=photo.is_cover,
        url=f"/api/v1/storage/files/{photo.stored_file_id}/download",
        public_url=f"/api/v1/public/carroz/photos/{photo.id}",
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
        platform_hint=source.platform_hint,
    )


def map_vehicle_to_response(vehicle: CarrozVehicle) -> CarrozVehicleResponse:
    photos_sorted = sorted(
        vehicle.photos or [],
        key=lambda p: (0 if p.is_cover else 1, p.sort_order, p.created_at),
    )
    photo_items = [_build_photo_response(p) for p in photos_sorted]
    prep_costs, total_cost, margin = _compute_vehicle_financials(vehicle)
    cover_url = photo_items[0].public_url if photo_items else None
    ext_source: CarrozExternalSource | None = None
    if "external_source" not in sa_inspect(vehicle).unloaded:
        ext_source = vehicle.external_source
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
        acquisition_cost_cents=vehicle.acquisition_cost_cents,
        preparation_costs_cents=prep_costs,
        total_cost_cents=total_cost,
        estimated_net_margin_cents=margin,
        description=vehicle.description,
        origin_sale_id=vehicle.origin_sale_id,
        external_source_id=vehicle.external_source_id,
        external_id=vehicle.external_id,
        external_url=vehicle.external_url,
        last_seen_at=vehicle.last_seen_at,
        external_source_summary=_format_external_source_summary(ext_source),
        published_at=vehicle.published_at,
        photos=photo_items,
        cover_photo_url=cover_url,
        created_at=vehicle.created_at,
        updated_at=vehicle.updated_at,
    )


def map_store_to_response(store: CarrozStore) -> CarrozStoreResponse:
    logo_url = f"/api/v1/public/carroz/stores/{store.slug}/logo" if store.logo_file_id else None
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
        stmt = stmt.where(func.lower(CarrozVehicle.brand) == brand.strip().lower())
    if origin == "own":
        stmt = stmt.where(CarrozVehicle.external_source_id.is_(None))
    elif origin == "external":
        stmt = stmt.where(CarrozVehicle.external_source_id.is_not(None))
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
    raw_slug_base = f"{req.brand}-{req.model}-{req.model_year}"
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
        brand=req.brand.strip(),
        model=req.model.strip(),
        version=req.version.strip() if req.version else None,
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
        if field == "plate" and isinstance(value, str):
            value = value.strip().upper() or None
        elif field == "chassis" and isinstance(value, str):
            value = value.strip().upper() or None
        elif isinstance(value, str):
            value = value.strip() or None
        setattr(vehicle, field, value)

    session.add(vehicle)
    await session.flush()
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
    parts = [vehicle.brand, vehicle.model, str(vehicle.model_year)]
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
        ti_slug = await generate_unique_slug(
            session,
            CarrozVehicle,
            raw_value=f"{ti.brand}-{ti.model}-{ti.model_year}",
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
            brand=ti.brand.strip(),
            model=ti.model.strip(),
            version=ti.version.strip() if ti.version else None,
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
        )
    )

    # Facetas gerais disponíveis no marketplace
    all_rows = (await session.execute(base_stmt)).all()
    all_brands = sorted({v.brand for v, _ in all_rows if v.brand})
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
        stmt = stmt.where(func.lower(CarrozVehicle.brand) == brand.strip().lower())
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

    if sort == "price_asc":
        stmt = stmt.order_by(CarrozVehicle.asking_price_cents.asc(), CarrozVehicle.created_at.desc())
    elif sort == "price_desc":
        stmt = stmt.order_by(CarrozVehicle.asking_price_cents.desc(), CarrozVehicle.created_at.desc())
    elif sort == "mileage_asc":
        stmt = stmt.order_by(CarrozVehicle.mileage_km.asc(), CarrozVehicle.created_at.desc())
    else:
        stmt = stmt.order_by(CarrozVehicle.published_at.desc().nullslast(), CarrozVehicle.created_at.desc())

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

    vehicles = list(
        (
            await session.execute(
                select(CarrozVehicle)
                .options(selectinload(CarrozVehicle.photos))
                .where(
                    CarrozVehicle.store_id == store.id,
                    CarrozVehicle.status == "available",
                )
                .order_by(CarrozVehicle.published_at.desc().nullslast(), CarrozVehicle.created_at.desc())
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


def _detect_platform_hint(url: str) -> str:
    lower = url.lower()
    if "/multipla" in lower:
        return "multipla"
    if "/veiculos" in lower:
        return "autocerto"
    if "/estoque" in lower:
        return "autoconf"
    return "generic"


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


async def _download_external_photo_bytes(url: str) -> tuple[bytes, str, str] | None:
    current_url = _validate_external_image_url(url)
    async with httpx.AsyncClient(
        timeout=15.0,
        follow_redirects=False,
        headers={"User-Agent": "SoftForgeCarrozBot/1.0 (+https://carroz.redepronta.com)"},
    ) as client:
        for _ in range(4):
            current_url = _validate_external_image_url(current_url)
            resp = await client.get(current_url)
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    return None
                from urllib.parse import urljoin

                current_url = urljoin(current_url, location)
                continue
            if resp.status_code != 200:
                return None
            raw_ct = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if not raw_ct.startswith("image/"):
                return None
            data = resp.content
            if not data or len(data) > _MAX_EXTERNAL_PHOTO_BYTES:
                return None
            basename = posixpath.basename(urlparse(current_url).path) or "veiculo.jpg"
            if "." not in basename:
                ext = raw_ct.split("/", 1)[1].split("+")[0] or "jpg"
                basename = f"veiculo.{ext}"
            return data, basename[:120], raw_ct
    return None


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


def map_external_source_to_response(
    source: CarrozExternalSource,
    *,
    last_dev_task_code: str | None = None,
) -> CarrozExternalSourceResponse:
    return CarrozExternalSourceResponse(
        id=source.id,
        workspace_id=source.workspace_id,
        store_id=source.store_id,
        source_url=source.source_url,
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
        vehicles_count=int(source.vehicles_count or 0),
        auto_sync_daily=bool(source.auto_sync_daily),
        agent_profile=source.agent_profile,
        last_dev_task_id=source.last_dev_task_id,
        last_dev_task_code=last_dev_task_code,
        created_at=source.created_at,
        updated_at=source.updated_at,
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
    codes_map = await _load_dev_task_codes_map(session, task_ids)
    return [
        map_external_source_to_response(
            row,
            last_dev_task_code=codes_map.get(row.last_dev_task_id) if row.last_dev_task_id else None,
        )
        for row in rows
    ]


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
        f'   d) Chame `upsert_carroz_external_vehicle` para cada veículo com `source_id="{source.id}"`.',
        f'   e) Ao finalizar a varredura completa, chame `reconcile_carroz_external_source(source_id="{source.id}", seen_external_ids=[...], complete_scan=True, sync_status="synced")`.',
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


async def dispatch_external_source_sync(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    agent_profile: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    assisted_content: str | None = None,
) -> CarrozExternalSyncDispatchResponse:
    source = await get_external_source(session, workspace_id, source_id)
    resolved_profile = (agent_profile or source.agent_profile or "agy").strip().lower()
    if resolved_profile not in ("agy", "claude", "codex", "opencode", "hermes"):
        resolved_profile = "agy"

    source.agent_profile = resolved_profile
    source.sync_status = "queued"
    source.sync_error = None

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
            auto_execute_timeout_minutes=20,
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
                if (
                    task.status in (DevTaskStatus.BLOCKED.value, DevTaskStatus.FAILED.value)
                    or task.dispatch_status == "blocked"
                ):
                    source.sync_status = "error"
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
        source=map_external_source_to_response(source, last_dev_task_code=dev_task_code),
        dev_task_id=dev_task_id,
        dev_task_code=dev_task_code,
        dispatch_status=dispatch_status,
    )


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

    source = CarrozExternalSource(
        workspace_id=workspace_id,
        store_id=store.id,
        source_url=normalized_url,
        platform_hint=_detect_platform_hint(normalized_url),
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
        auto_sync_daily=req.auto_sync_daily,
        agent_profile=req.agent_profile,
    )
    session.add(source)
    await session.flush()
    await session.refresh(source)

    if req.dispatch_now:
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
    for field, val in data.items():
        if field == "state" and isinstance(val, str):
            val = val.strip().upper()[:10] or None
        setattr(source, field, val)
    session.add(source)
    await session.flush()
    await session.refresh(source)
    codes_map = await _load_dev_task_codes_map(
        session, {source.last_dev_task_id} if source.last_dev_task_id else set()
    )
    return map_external_source_to_response(
        source,
        last_dev_task_code=codes_map.get(source.last_dev_task_id)
        if source.last_dev_task_id
        else None,
    )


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
    codes_map = await _load_dev_task_codes_map(
        session, {source.last_dev_task_id} if source.last_dev_task_id else set()
    )
    return map_external_source_to_response(
        source,
        last_dev_task_code=codes_map.get(source.last_dev_task_id)
        if source.last_dev_task_id
        else None,
    )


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


async def upsert_external_vehicle(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    payload: dict[str, Any],
    *,
    actor_user_id: uuid.UUID | None = None,
) -> tuple[CarrozVehicle, bool, int]:
    source = await get_external_source(session, workspace_id, source_id)
    ext_id = str(payload.get("external_id") or "").strip()[:160]
    if not ext_id:
        raise AppException(
            message="Informe 'external_id' estável para o veículo captado.",
            status_code=400,
            code="EXTERNAL_ID_REQUIRED",
        )

    brand = str(payload.get("brand") or "").strip()[:80]
    model = str(payload.get("model") or "").strip()[:120]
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

    version = str(payload.get("version") or "").strip()[:160] or None
    color = str(payload.get("color") or "").strip()[:60] or None
    fuel = str(payload.get("fuel") or "").strip()[:60] or None
    transmission = str(payload.get("transmission") or "").strip()[:60] or None
    plate = str(payload.get("plate") or "").strip().upper()[:16] or None
    description = str(payload.get("description") or "").strip()[:5000] or None
    external_url = str(payload.get("external_url") or "").strip()[:500] or None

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
    created = False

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
            last_seen_at=now,
            published_at=now,
        )
        session.add(vehicle)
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
        vehicle.last_seen_at = now
        if vehicle.status == "sold":
            vehicle.status = "available"
        if vehicle.published_at is None:
            vehicle.published_at = now
        session.add(vehicle)
        await session.flush()

    loaded_vehicle = await _load_vehicle_or_404(session, workspace_id, vehicle.id)
    existing_photos = list(loaded_vehicle.photos or [])
    existing_source_urls = {p.source_url for p in existing_photos if p.source_url}
    remaining = max(0, _MAX_EXTERNAL_VEHICLE_PHOTOS - len(existing_photos))
    next_order = max((p.sort_order for p in existing_photos), default=-1) + 1

    raw_photo_urls = payload.get("photo_urls") or []
    photos_added = 0
    if isinstance(raw_photo_urls, list) and remaining > 0:
        uploader_id = await _resolve_workspace_uploader_user_id(
            session, workspace_id, actor_user_id
        )
        has_cover = any(p.is_cover for p in existing_photos)
        for raw_purl in raw_photo_urls:
            if remaining <= 0:
                break
            clean_purl = str(raw_purl or "").strip()[:500]
            if not clean_purl or clean_purl in existing_source_urls:
                continue
            existing_source_urls.add(clean_purl)
            try:
                downloaded = await _download_external_photo_bytes(clean_purl)
            except AppException as exc:
                logger.warning("Foto externa ignorada (%s): %s", clean_purl, exc.message)
                continue
            except Exception as exc:
                logger.warning("Falha ao baixar foto externa (%s): %s", clean_purl, exc)
                continue

            if downloaded is None:
                continue
            img_bytes, img_filename, img_ct = downloaded
            stored_file = await upload_workspace_file(
                session=session,
                workspace_id=workspace_id,
                user_id=uploader_id,
                filename=img_filename,
                content_type=img_ct,
                data=img_bytes,
                is_public=False,
                entity_type="carroz_vehicle",
                entity_id=str(loaded_vehicle.id),
                category="vehicle_photo",
                scope="module",
                deduplicate_module_checksum=False,
            )
            is_cover_photo = not has_cover and photos_added == 0
            photo = CarrozVehiclePhoto(
                workspace_id=workspace_id,
                vehicle_id=loaded_vehicle.id,
                stored_file_id=stored_file.id,
                sort_order=next_order,
                is_cover=is_cover_photo,
                source_url=clean_purl,
            )
            session.add(photo)
            next_order += 1
            photos_added += 1
            remaining -= 1
        await session.flush()

    if source.sync_status in ("pending", "queued"):
        source.sync_status = "running"
    await _recompute_external_source_count(session, source)

    final_vehicle = await _load_vehicle_or_404(session, workspace_id, loaded_vehicle.id)
    return final_vehicle, created, photos_added


async def reconcile_external_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    seen_external_ids: list[str] | None = None,
    complete_scan: bool = True,
    sync_status: str = "synced",
    sync_error: str | None = None,
) -> dict[str, Any]:
    source = await get_external_source(session, workspace_id, source_id)
    seen_clean = {str(x).strip() for x in (seen_external_ids or []) if str(x).strip()}
    marked_sold = 0

    if complete_scan and sync_status == "synced" and len(seen_clean) > 0:
        active_vehicles = (
            await session.execute(
                select(CarrozVehicle).where(
                    CarrozVehicle.external_source_id == source.id,
                    CarrozVehicle.status.in_(["available", "preparation", "reserved"]),
                )
            )
        ).scalars().all()
        for veh in active_vehicles:
            if veh.external_id and veh.external_id not in seen_clean:
                veh.status = "sold"
                session.add(veh)
                marked_sold += 1
        await session.flush()

    vehicles_count = await _recompute_external_source_count(session, source)
    source.sync_status = sync_status
    source.sync_error = sync_error.strip() if sync_error else None
    if sync_status == "synced":
        source.last_synced_at = datetime.now(UTC)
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
        "dev_task_id": str(source.last_dev_task_id) if source.last_dev_task_id else None,
        "dev_task_status": dev_task_status,
    }


async def sweep_daily_external_syncs(session: AsyncSession) -> dict[str, int]:
    """Enfileira sincronizações diárias para Vitrines Externas com auto_sync_daily=True."""
    cutoff = datetime.now(UTC) - timedelta(hours=20)
    stmt = select(CarrozExternalSource).where(
        CarrozExternalSource.auto_sync_daily.is_(True),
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
