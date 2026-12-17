from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.suprimentos.models import SuprimentosDepot
from src.slices.tickets.models import (
    TicketsPop,
    TicketsPopEquipment,
    TicketsPopEquipmentType,
    TicketsPopPoint,
)
from src.slices.tickets.schemas import (
    TicketsPopCreate,
    TicketsPopEquipmentCreate,
    TicketsPopEquipmentRead,
    TicketsPopEquipmentTypeCreate,
    TicketsPopEquipmentTypeRead,
    TicketsPopEquipmentTypeUpdate,
    TicketsPopEquipmentUpdate,
    TicketsPopPointCreate,
    TicketsPopPointRead,
    TicketsPopPointUpdate,
    TicketsPopRead,
    TicketsPopsBootstrapResponse,
    TicketsPopsKpisSummary,
    TicketsPopUpdate,
    TicketsRefOption,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _person_display_name(person: PessoasPerson | None) -> str | None:
    if person is None:
        return None
    return (person.profile_name or "").strip() or person.name


def _depot_display_name(depot: SuprimentosDepot | None) -> str | None:
    if depot is None:
        return None
    return f"{depot.code} — {depot.name}" if depot.code else depot.name


def _pop_label(pop: TicketsPop | None, depot_map: dict[uuid.UUID, str]) -> str | None:
    if pop is None:
        return None
    parts = [p for p in (pop.city, pop.state) if p]
    loc = " / ".join(parts) if parts else "POP"
    if pop.depot_id and pop.depot_id in depot_map:
        return f"{loc} ({depot_map[pop.depot_id]})"
    return loc


async def _require_depot_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, depot_id: uuid.UUID | None
) -> SuprimentosDepot | None:
    if depot_id is None:
        return None
    depot = (
        await db.execute(
            select(SuprimentosDepot).where(
                SuprimentosDepot.id == depot_id,
                SuprimentosDepot.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if depot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Depósito informado não encontrado neste workspace.",
        )
    return depot


async def _require_person_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, person_id: uuid.UUID | None, label: str = "Pessoa"
) -> PessoasPerson | None:
    if person_id is None:
        return None
    person = (
        await db.execute(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
    ).scalar_one_or_none()
    if person is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{label} informada não encontrada neste workspace.",
        )
    return person


async def _require_pop_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, pop_id: uuid.UUID
) -> TicketsPop:
    pop = (
        await db.execute(
            select(TicketsPop).where(
                TicketsPop.id == pop_id,
                TicketsPop.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if pop is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="POP não encontrado neste workspace.",
        )
    return pop


async def _require_pop_point_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, pop_point_id: uuid.UUID
) -> TicketsPopPoint:
    point = (
        await db.execute(
            select(TicketsPopPoint).where(
                TicketsPopPoint.id == pop_point_id,
                TicketsPopPoint.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if point is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ponto de POP não encontrado neste workspace.",
        )
    return point


async def _require_equipment_type_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, type_id: uuid.UUID
) -> TicketsPopEquipmentType:
    eq_type = (
        await db.execute(
            select(TicketsPopEquipmentType).where(
                TicketsPopEquipmentType.id == type_id,
                TicketsPopEquipmentType.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if eq_type is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tipo de equipamento de POP não encontrado neste workspace.",
        )
    return eq_type


async def _serialize_pop(
    db: AsyncSession, workspace_id: uuid.UUID, pop: TicketsPop
) -> TicketsPopRead:
    depot = await _require_depot_in_workspace(db, workspace_id, pop.depot_id) if pop.depot_id else None
    points = (
        await db.execute(
            select(TicketsPopPoint.id).where(
                TicketsPopPoint.workspace_id == workspace_id,
                TicketsPopPoint.pop_id == pop.id,
            )
        )
    ).scalars().all()
    eq_count = 0
    if points:
        eq_rows = (
            await db.execute(
                select(TicketsPopEquipment.id).where(
                    TicketsPopEquipment.workspace_id == workspace_id,
                    TicketsPopEquipment.pop_point_id.in_(points),
                )
            )
        ).scalars().all()
        eq_count = len(eq_rows)
    res = TicketsPopRead.model_validate(pop)
    res.depot_name = _depot_display_name(depot)
    res.points_count = len(points)
    res.equipments_count = eq_count
    return res


async def _serialize_pop_point(
    db: AsyncSession, workspace_id: uuid.UUID, point: TicketsPopPoint
) -> TicketsPopPointRead:
    pop = (
        await _require_pop_in_workspace(db, workspace_id, point.pop_id)
        if point.pop_id is not None
        else None
    )
    depot_map: dict[uuid.UUID, str] = {}
    if pop and pop.depot_id:
        depot = await _require_depot_in_workspace(db, workspace_id, pop.depot_id)
        if depot:
            depot_map[depot.id] = _depot_display_name(depot) or depot.name

    person_ids = [
        pid
        for pid in (point.requester_person_id, point.owner_person_id, point.contact_person_id)
        if pid is not None
    ]
    person_map: dict[uuid.UUID, str] = {}
    if person_ids:
        persons = (
            await db.execute(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.id.in_(person_ids),
                )
            )
        ).scalars().all()
        for p in persons:
            person_map[p.id] = _person_display_name(p) or p.name

    eq_count = len(
        (
            await db.execute(
                select(TicketsPopEquipment.id).where(
                    TicketsPopEquipment.workspace_id == workspace_id,
                    TicketsPopEquipment.pop_point_id == point.id,
                )
            )
        )
        .scalars()
        .all()
    )

    res = TicketsPopPointRead.model_validate(point)
    res.pop_label = _pop_label(pop, depot_map)
    res.requester_name = (
        person_map.get(point.requester_person_id) if point.requester_person_id else None
    )
    res.owner_person_name = (
        person_map.get(point.owner_person_id) if point.owner_person_id else None
    )
    res.contact_person_name = (
        person_map.get(point.contact_person_id) if point.contact_person_id else None
    )
    res.equipments_count = eq_count
    return res


async def _serialize_equipment(
    db: AsyncSession, workspace_id: uuid.UUID, eq: TicketsPopEquipment
) -> TicketsPopEquipmentRead:
    point = (
        await db.execute(
            select(TicketsPopPoint).where(
                TicketsPopPoint.id == eq.pop_point_id,
                TicketsPopPoint.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    eq_type = (
        (
            await db.execute(
                select(TicketsPopEquipmentType).where(
                    TicketsPopEquipmentType.id == eq.equipment_type_id,
                    TicketsPopEquipmentType.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if eq.equipment_type_id is not None
        else None
    )
    res = TicketsPopEquipmentRead.model_validate(eq)
    res.pop_point_name = point.name if point else None
    res.equipment_type_name = eq_type.name if eq_type else None
    return res


# =============================================================================
# BOOTSTRAP
# =============================================================================
async def get_pops_bootstrap(
    db: AsyncSession, workspace_id: uuid.UUID
) -> TicketsPopsBootstrapResponse:
    pops = list(
        (
            await db.execute(
                select(TicketsPop)
                .where(TicketsPop.workspace_id == workspace_id)
                .order_by(TicketsPop.city.asc(), TicketsPop.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    pop_points = list(
        (
            await db.execute(
                select(TicketsPopPoint)
                .where(TicketsPopPoint.workspace_id == workspace_id)
                .order_by(TicketsPopPoint.name.asc(), TicketsPopPoint.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    equipment_types = list(
        (
            await db.execute(
                select(TicketsPopEquipmentType)
                .where(TicketsPopEquipmentType.workspace_id == workspace_id)
                .order_by(TicketsPopEquipmentType.name.asc())
            )
        )
        .scalars()
        .all()
    )
    equipments = list(
        (
            await db.execute(
                select(TicketsPopEquipment)
                .where(TicketsPopEquipment.workspace_id == workspace_id)
                .order_by(TicketsPopEquipment.host_name.asc())
            )
        )
        .scalars()
        .all()
    )
    persons = list(
        (
            await db.execute(
                select(PessoasPerson)
                .where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                )
                .order_by(PessoasPerson.name.asc())
            )
        )
        .scalars()
        .all()
    )
    depots = list(
        (
            await db.execute(
                select(SuprimentosDepot)
                .where(SuprimentosDepot.workspace_id == workspace_id)
                .order_by(SuprimentosDepot.code.asc(), SuprimentosDepot.name.asc())
            )
        )
        .scalars()
        .all()
    )

    person_map: dict[uuid.UUID, str] = {
        p.id: (_person_display_name(p) or p.name) for p in persons
    }
    depot_map: dict[uuid.UUID, str] = {
        d.id: (_depot_display_name(d) or d.name) for d in depots
    }
    depot_by_id = {d.id: d for d in depots}
    pop_map = {p.id: p for p in pops}
    point_map = {pt.id: pt for pt in pop_points}
    eq_type_map = {et.id: et for et in equipment_types}

    def _resolve_depot_requester_id(depot: SuprimentosDepot) -> uuid.UUID | None:
        visited: set[uuid.UUID] = set()
        curr: SuprimentosDepot | None = depot
        while curr is not None and curr.id not in visited:
            visited.add(curr.id)
            if curr.requester_person_id is not None:
                return curr.requester_person_id
            curr = depot_by_id.get(curr.parent_id) if curr.parent_id else None
        return None

    points_count_by_pop: dict[uuid.UUID, int] = {}
    for pt in pop_points:
        if pt.pop_id is not None:
            points_count_by_pop[pt.pop_id] = points_count_by_pop.get(pt.pop_id, 0) + 1

    eq_count_by_point: dict[uuid.UUID, int] = {}
    eq_count_by_type: dict[uuid.UUID, int] = {}
    eq_count_by_pop: dict[uuid.UUID, int] = {}
    for eq in equipments:
        eq_count_by_point[eq.pop_point_id] = eq_count_by_point.get(eq.pop_point_id, 0) + 1
        if eq.equipment_type_id is not None:
            eq_count_by_type[eq.equipment_type_id] = eq_count_by_type.get(eq.equipment_type_id, 0) + 1
        pt_obj = point_map.get(eq.pop_point_id)
        if pt_obj and pt_obj.pop_id is not None:
            eq_count_by_pop[pt_obj.pop_id] = eq_count_by_pop.get(pt_obj.pop_id, 0) + 1

    pops_read: list[TicketsPopRead] = []
    for pop in pops:
        p_out = TicketsPopRead.model_validate(pop)
        p_out.depot_name = depot_map.get(pop.depot_id) if pop.depot_id else None
        p_out.points_count = points_count_by_pop.get(pop.id, 0)
        p_out.equipments_count = eq_count_by_pop.get(pop.id, 0)
        pops_read.append(p_out)

    points_read: list[TicketsPopPointRead] = []
    for pt in pop_points:
        pt_out = TicketsPopPointRead.model_validate(pt)
        pt_out.pop_label = _pop_label(pop_map.get(pt.pop_id), depot_map) if pt.pop_id else None
        pt_out.requester_name = (
            person_map.get(pt.requester_person_id) if pt.requester_person_id else None
        )
        pt_out.owner_person_name = (
            person_map.get(pt.owner_person_id) if pt.owner_person_id else None
        )
        pt_out.contact_person_name = (
            person_map.get(pt.contact_person_id) if pt.contact_person_id else None
        )
        pt_out.equipments_count = eq_count_by_point.get(pt.id, 0)
        points_read.append(pt_out)

    eq_types_read: list[TicketsPopEquipmentTypeRead] = []
    for et in equipment_types:
        et_out = TicketsPopEquipmentTypeRead.model_validate(et)
        et_out.equipments_count = eq_count_by_type.get(et.id, 0)
        eq_types_read.append(et_out)

    equipments_read: list[TicketsPopEquipmentRead] = []
    for eq in equipments:
        eq_out = TicketsPopEquipmentRead.model_validate(eq)
        pt_obj = point_map.get(eq.pop_point_id)
        et_obj = eq_type_map.get(eq.equipment_type_id) if eq.equipment_type_id else None
        eq_out.pop_point_name = pt_obj.name if pt_obj else None
        eq_out.equipment_type_name = et_obj.name if et_obj else None
        equipments_read.append(eq_out)

    persons_options = [
        TicketsRefOption(
            id=p.id,
            name=(p.profile_name or "").strip() or p.name,
            subtitle=(
                p.name
                if ((p.profile_name or "").strip() and (p.profile_name or "").strip() != p.name)
                else p.doc_num
            ),
            is_customer=bool(p.is_customer),
            is_requester=bool(p.is_requester),
        )
        for p in persons
    ]
    depots_options = [
        TicketsRefOption(
            id=d.id,
            name=_depot_display_name(d) or d.name,
            subtitle=d.city,
            requester_person_id=_resolve_depot_requester_id(d),
        )
        for d in depots
    ]

    kpis = TicketsPopsKpisSummary(
        pops_total=len(pops_read),
        pop_points_total=len(points_read),
        equipment_types_total=len(eq_types_read),
        equipments_total=len(equipments_read),
        dwdm_points_total=sum(1 for pt in pop_points if pt.has_dwdm),
        monitored_points_total=sum(1 for pt in pop_points if pt.is_monitored),
    )

    return TicketsPopsBootstrapResponse(
        kpis=kpis,
        pops=pops_read,
        pop_points=points_read,
        equipment_types=eq_types_read,
        equipments=equipments_read,
        persons=persons_options,
        depots=depots_options,
    )


# =============================================================================
# POPs CRUD
# =============================================================================
async def create_pop(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsPopCreate
) -> TicketsPopRead:
    await _require_depot_in_workspace(db, workspace_id, payload.depot_id)
    pop = TicketsPop(
        workspace_id=workspace_id,
        depot_id=payload.depot_id,
        city=payload.city.strip() if payload.city else None,
        state=payload.state.strip().upper() if payload.state else None,
        region_id=payload.region_id,
        is_active=payload.is_active,
        legacy_id=payload.legacy_id,
        legacy_uuid=payload.legacy_uuid,
    )
    db.add(pop)
    await db.commit()
    await db.refresh(pop)
    return await _serialize_pop(db, workspace_id, pop)


async def update_pop(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    pop_id: uuid.UUID,
    payload: TicketsPopUpdate,
) -> TicketsPopRead:
    pop = await _require_pop_in_workspace(db, workspace_id, pop_id)
    data = payload.model_dump(exclude_unset=True)
    if "depot_id" in data and data["depot_id"] is not None:
        await _require_depot_in_workspace(db, workspace_id, data["depot_id"])
    if "city" in data and data["city"] is not None:
        data["city"] = data["city"].strip() or None
    if "state" in data and data["state"] is not None:
        data["state"] = data["state"].strip().upper() or None
    for key, val in data.items():
        setattr(pop, key, val)
    pop.updated_at = _utcnow()
    await db.commit()
    await db.refresh(pop)
    return await _serialize_pop(db, workspace_id, pop)


async def delete_pop(
    db: AsyncSession, workspace_id: uuid.UUID, pop_id: uuid.UUID
) -> None:
    pop = await _require_pop_in_workspace(db, workspace_id, pop_id)
    await db.execute(
        update(TicketsPopPoint)
        .where(
            TicketsPopPoint.workspace_id == workspace_id,
            TicketsPopPoint.pop_id == pop_id,
        )
        .values(pop_id=None)
    )
    await db.delete(pop)
    await db.commit()


# =============================================================================
# POP POINTS CRUD
# =============================================================================
async def create_pop_point(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsPopPointCreate
) -> TicketsPopPointRead:
    if payload.pop_id is not None:
        await _require_pop_in_workspace(db, workspace_id, payload.pop_id)
    await _require_person_in_workspace(db, workspace_id, payload.requester_person_id, "Solicitante")
    await _require_person_in_workspace(db, workspace_id, payload.owner_person_id, "Proprietário")
    await _require_person_in_workspace(db, workspace_id, payload.contact_person_id, "Contato")

    data = payload.model_dump()
    data["name"] = payload.name.strip()
    if data.get("state"):
        data["state"] = data["state"].strip().upper()

    point = TicketsPopPoint(workspace_id=workspace_id, **data)
    db.add(point)
    await db.commit()
    await db.refresh(point)
    return await _serialize_pop_point(db, workspace_id, point)


async def update_pop_point(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    pop_point_id: uuid.UUID,
    payload: TicketsPopPointUpdate,
) -> TicketsPopPointRead:
    point = await _require_pop_point_in_workspace(db, workspace_id, pop_point_id)
    data = payload.model_dump(exclude_unset=True)
    if "pop_id" in data and data["pop_id"] is not None:
        await _require_pop_in_workspace(db, workspace_id, data["pop_id"])
    if "requester_person_id" in data and data["requester_person_id"] is not None:
        await _require_person_in_workspace(
            db, workspace_id, data["requester_person_id"], "Solicitante"
        )
    if "owner_person_id" in data and data["owner_person_id"] is not None:
        await _require_person_in_workspace(
            db, workspace_id, data["owner_person_id"], "Proprietário"
        )
    if "contact_person_id" in data and data["contact_person_id"] is not None:
        await _require_person_in_workspace(db, workspace_id, data["contact_person_id"], "Contato")
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
    if "state" in data and data["state"] is not None:
        data["state"] = data["state"].strip().upper() or None

    for key, val in data.items():
        setattr(point, key, val)
    point.updated_at = _utcnow()
    await db.commit()
    await db.refresh(point)
    return await _serialize_pop_point(db, workspace_id, point)


async def delete_pop_point(
    db: AsyncSession, workspace_id: uuid.UUID, pop_point_id: uuid.UUID
) -> None:
    point = await _require_pop_point_in_workspace(db, workspace_id, pop_point_id)
    await db.execute(
        delete(TicketsPopEquipment).where(
            TicketsPopEquipment.workspace_id == workspace_id,
            TicketsPopEquipment.pop_point_id == pop_point_id,
        )
    )
    await db.delete(point)
    await db.commit()


# =============================================================================
# POP EQUIPMENT TYPES CRUD
# =============================================================================
async def create_pop_equipment_type(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsPopEquipmentTypeCreate
) -> TicketsPopEquipmentTypeRead:
    eq_type = TicketsPopEquipmentType(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        is_active=payload.is_active,
        legacy_id=payload.legacy_id,
    )
    db.add(eq_type)
    await db.commit()
    await db.refresh(eq_type)
    res = TicketsPopEquipmentTypeRead.model_validate(eq_type)
    res.equipments_count = 0
    return res


async def update_pop_equipment_type(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    type_id: uuid.UUID,
    payload: TicketsPopEquipmentTypeUpdate,
) -> TicketsPopEquipmentTypeRead:
    eq_type = await _require_equipment_type_in_workspace(db, workspace_id, type_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
    for key, val in data.items():
        setattr(eq_type, key, val)
    eq_type.updated_at = _utcnow()
    await db.commit()
    await db.refresh(eq_type)
    eq_count = len(
        (
            await db.execute(
                select(TicketsPopEquipment.id).where(
                    TicketsPopEquipment.workspace_id == workspace_id,
                    TicketsPopEquipment.equipment_type_id == eq_type.id,
                )
            )
        )
        .scalars()
        .all()
    )
    res = TicketsPopEquipmentTypeRead.model_validate(eq_type)
    res.equipments_count = eq_count
    return res


async def delete_pop_equipment_type(
    db: AsyncSession, workspace_id: uuid.UUID, type_id: uuid.UUID
) -> None:
    eq_type = await _require_equipment_type_in_workspace(db, workspace_id, type_id)
    await db.execute(
        update(TicketsPopEquipment)
        .where(
            TicketsPopEquipment.workspace_id == workspace_id,
            TicketsPopEquipment.equipment_type_id == type_id,
        )
        .values(equipment_type_id=None)
    )
    await db.delete(eq_type)
    await db.commit()


# =============================================================================
# POP EQUIPMENTS CRUD
# =============================================================================
async def create_pop_equipment(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsPopEquipmentCreate
) -> TicketsPopEquipmentRead:
    await _require_pop_point_in_workspace(db, workspace_id, payload.pop_point_id)
    if payload.equipment_type_id is not None:
        await _require_equipment_type_in_workspace(db, workspace_id, payload.equipment_type_id)
    eq = TicketsPopEquipment(
        workspace_id=workspace_id,
        pop_point_id=payload.pop_point_id,
        equipment_type_id=payload.equipment_type_id,
        host_name=payload.host_name.strip(),
        tech_id=payload.tech_id,
        is_active=payload.is_active,
        legacy_id=payload.legacy_id,
        legacy_uuid=payload.legacy_uuid,
    )
    db.add(eq)
    await db.commit()
    await db.refresh(eq)
    return await _serialize_equipment(db, workspace_id, eq)


async def update_pop_equipment(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    equipment_id: uuid.UUID,
    payload: TicketsPopEquipmentUpdate,
) -> TicketsPopEquipmentRead:
    eq = (
        await db.execute(
            select(TicketsPopEquipment).where(
                TicketsPopEquipment.id == equipment_id,
                TicketsPopEquipment.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if eq is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Equipamento de POP não encontrado neste workspace.",
        )
    data = payload.model_dump(exclude_unset=True)
    if "pop_point_id" in data and data["pop_point_id"] is not None:
        await _require_pop_point_in_workspace(db, workspace_id, data["pop_point_id"])
    if "equipment_type_id" in data and data["equipment_type_id"] is not None:
        await _require_equipment_type_in_workspace(db, workspace_id, data["equipment_type_id"])
    if "host_name" in data and data["host_name"] is not None:
        data["host_name"] = data["host_name"].strip()
    for key, val in data.items():
        setattr(eq, key, val)
    eq.updated_at = _utcnow()
    await db.commit()
    await db.refresh(eq)
    return await _serialize_equipment(db, workspace_id, eq)


async def delete_pop_equipment(
    db: AsyncSession, workspace_id: uuid.UUID, equipment_id: uuid.UUID
) -> None:
    eq = (
        await db.execute(
            select(TicketsPopEquipment).where(
                TicketsPopEquipment.id == equipment_id,
                TicketsPopEquipment.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if eq is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Equipamento de POP não encontrado neste workspace.",
        )
    await db.delete(eq)
    await db.commit()
