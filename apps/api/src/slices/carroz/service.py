from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.errors import AppException, NotFoundException
from src.core.slugs import generate_unique_slug, slugify_kebab
from src.slices.carroz.models import (
    CarrozStore,
    CarrozVehicle,
    CarrozVehicleCost,
    CarrozVehiclePhoto,
)
from src.slices.carroz.schemas import (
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
from src.slices.storage.core_io import get_stored_file, upload_workspace_file
from src.slices.storage.models import StoredFile
from src.slices.workspaces.models import Workspace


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


def map_vehicle_to_response(vehicle: CarrozVehicle) -> CarrozVehicleResponse:
    photos_sorted = sorted(
        vehicle.photos or [],
        key=lambda p: (0 if p.is_cover else 1, p.sort_order, p.created_at),
    )
    photo_items = [_build_photo_response(p) for p in photos_sorted]
    prep_costs, total_cost, margin = _compute_vehicle_financials(vehicle)
    cover_url = photo_items[0].public_url if photo_items else None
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
        .options(selectinload(CarrozVehicle.photos), selectinload(CarrozVehicle.costs))
        .where(
            CarrozVehicle.workspace_id == workspace_id,
            CarrozVehicle.id == vehicle_id,
        )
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
) -> list[CarrozVehicle]:
    stmt = (
        select(CarrozVehicle)
        .options(selectinload(CarrozVehicle.photos), selectinload(CarrozVehicle.costs))
        .where(CarrozVehicle.workspace_id == workspace_id)
    )
    if status_filter and status_filter.strip():
        stmt = stmt.where(CarrozVehicle.status == status_filter.strip())
    if brand and brand.strip():
        stmt = stmt.where(func.lower(CarrozVehicle.brand) == brand.strip().lower())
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
