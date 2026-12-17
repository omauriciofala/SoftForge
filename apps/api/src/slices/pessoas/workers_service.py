from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import (
    PessoasPerson,
    PessoasTeam,
    PessoasWorker,
    PessoasWorkerAttendance,
    PessoasWorkerInvoice,
    PessoasWorkerInvoiceType,
)
from src.slices.pessoas.workers_schemas import (
    PessoasTeamCreate,
    PessoasTeamRead,
    PessoasTeamUpdate,
    PessoasWorkerAttendanceCreate,
    PessoasWorkerAttendanceRead,
    PessoasWorkerCreate,
    PessoasWorkerInvoiceApprovalAction,
    PessoasWorkerInvoiceCreate,
    PessoasWorkerInvoicePayAction,
    PessoasWorkerInvoiceRead,
    PessoasWorkerInvoiceTypeCreate,
    PessoasWorkerInvoiceTypeRead,
    PessoasWorkerInvoiceTypeUpdate,
    PessoasWorkerInvoiceUpdate,
    PessoasWorkerPersonOption,
    PessoasWorkerRead,
    PessoasWorkersBootstrapResponse,
    PessoasWorkersKPIs,
    PessoasWorkerUpdate,
)

APPROVAL_STATUS_LABELS: dict[int, str] = {
    1: "Pendente",
    2: "Aprovado",
    3: "Reprovado",
    4: "Excluído",
}

PAID_STATUS_LABELS: dict[int, str] = {
    -1: "Em aberto",
    1: "Pago",
}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _person_display_name(person: PessoasPerson | None) -> str | None:
    if person is None:
        return None
    return (person.profile_name or "").strip() or person.name


async def _require_person_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, person_id: uuid.UUID, label: str = "Pessoa"
) -> PessoasPerson:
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
            detail=f"{label} não encontrada neste workspace.",
        )
    return person


async def _require_team_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, team_id: uuid.UUID
) -> PessoasTeam:
    team = (
        await db.execute(
            select(PessoasTeam).where(
                PessoasTeam.id == team_id,
                PessoasTeam.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Equipe não encontrada neste workspace.",
        )
    return team


async def _require_worker_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, worker_id: uuid.UUID
) -> PessoasWorker:
    worker = (
        await db.execute(
            select(PessoasWorker).where(
                PessoasWorker.id == worker_id,
                PessoasWorker.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if worker is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Técnico não encontrado neste workspace.",
        )
    return worker


async def _require_invoice_type_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, type_id: uuid.UUID
) -> PessoasWorkerInvoiceType:
    inv_type = (
        await db.execute(
            select(PessoasWorkerInvoiceType).where(
                PessoasWorkerInvoiceType.id == type_id,
                PessoasWorkerInvoiceType.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if inv_type is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tipo de lançamento não encontrado neste workspace.",
        )
    return inv_type


async def _require_invoice_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, invoice_id: uuid.UUID
) -> PessoasWorkerInvoice:
    inv = (
        await db.execute(
            select(PessoasWorkerInvoice).where(
                PessoasWorkerInvoice.id == invoice_id,
                PessoasWorkerInvoice.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lançamento/Fatura não encontrado neste workspace.",
        )
    return inv


async def _serialize_workers(
    db: AsyncSession, workspace_id: uuid.UUID, workers: list[PessoasWorker]
) -> list[PessoasWorkerRead]:
    if not workers:
        return []
    person_ids = {
        pid
        for w in workers
        for pid in (w.person_id, w.requester_exclusive_person_id)
        if pid is not None
    }
    team_ids = {w.team_id for w in workers if w.team_id is not None}
    worker_ids = [w.id for w in workers]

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

    team_map: dict[uuid.UUID, str] = {}
    if team_ids:
        teams = (
            await db.execute(
                select(PessoasTeam).where(
                    PessoasTeam.workspace_id == workspace_id,
                    PessoasTeam.id.in_(team_ids),
                )
            )
        ).scalars().all()
        for t in teams:
            team_map[t.id] = t.name

    att_counts: dict[uuid.UUID, int] = {}
    att_rows = (
        await db.execute(
            select(PessoasWorkerAttendance.worker_id).where(
                PessoasWorkerAttendance.workspace_id == workspace_id,
                PessoasWorkerAttendance.worker_id.in_(worker_ids),
            )
        )
    ).scalars().all()
    for wid in att_rows:
        att_counts[wid] = att_counts.get(wid, 0) + 1

    inv_pending_counts: dict[uuid.UUID, int] = {}
    inv_net_delta: dict[uuid.UUID, float] = {}
    inv_rows = (
        await db.execute(
            select(PessoasWorkerInvoice).where(
                PessoasWorkerInvoice.workspace_id == workspace_id,
                PessoasWorkerInvoice.worker_id.in_(worker_ids),
                PessoasWorkerInvoice.approval_status != 4,
            )
        )
    ).scalars().all()
    for inv in inv_rows:
        if inv.approval_status == 1:
            inv_pending_counts[inv.worker_id] = inv_pending_counts.get(inv.worker_id, 0) + 1
        signed = float(inv.amount or 0.0) if inv.operation_id == 1 else -float(inv.amount or 0.0)
        inv_net_delta[inv.worker_id] = round(inv_net_delta.get(inv.worker_id, 0.0) + signed, 2)

    out: list[PessoasWorkerRead] = []
    for w in workers:
        dto = PessoasWorkerRead.model_validate(w)
        dto.person_name = person_map.get(w.person_id) if w.person_id else None
        dto.team_name = team_map.get(w.team_id) if w.team_id else None
        dto.requester_exclusive_person_name = (
            person_map.get(w.requester_exclusive_person_id)
            if w.requester_exclusive_person_id
            else None
        )
        dto.attendances_count = att_counts.get(w.id, 0)
        dto.invoices_pending_count = inv_pending_counts.get(w.id, 0)
        dto.balance_current_amount = round(
            float(w.balance_start_amount or 0.0) + inv_net_delta.get(w.id, 0.0), 2
        )
        out.append(dto)
    return out


async def _serialize_invoices(
    db: AsyncSession, workspace_id: uuid.UUID, invoices: list[PessoasWorkerInvoice]
) -> list[PessoasWorkerInvoiceRead]:
    if not invoices:
        return []
    worker_ids = {i.worker_id for i in invoices}
    type_ids = {i.invoice_type_id for i in invoices if i.invoice_type_id is not None}

    worker_map: dict[uuid.UUID, str] = {}
    if worker_ids:
        w_rows = (
            await db.execute(
                select(PessoasWorker).where(
                    PessoasWorker.workspace_id == workspace_id,
                    PessoasWorker.id.in_(worker_ids),
                )
            )
        ).scalars().all()
        worker_map = {w.id: w.name for w in w_rows}

    type_map: dict[uuid.UUID, str] = {}
    if type_ids:
        t_rows = (
            await db.execute(
                select(PessoasWorkerInvoiceType).where(
                    PessoasWorkerInvoiceType.workspace_id == workspace_id,
                    PessoasWorkerInvoiceType.id.in_(type_ids),
                )
            )
        ).scalars().all()
        type_map = {t.id: t.name for t in t_rows}

    out: list[PessoasWorkerInvoiceRead] = []
    for inv in invoices:
        dto = PessoasWorkerInvoiceRead.model_validate(inv)
        dto.worker_name = worker_map.get(inv.worker_id)
        dto.invoice_type_name = type_map.get(inv.invoice_type_id) if inv.invoice_type_id else None
        dto.paid_status_label = PAID_STATUS_LABELS.get(inv.paid_status, "Em aberto")
        dto.approval_status_label = APPROVAL_STATUS_LABELS.get(inv.approval_status, "Pendente")
        out.append(dto)
    return out


# =========================================================================
# BOOTSTRAP
# =========================================================================
async def get_workers_bootstrap(
    db: AsyncSession, workspace_id: uuid.UUID
) -> PessoasWorkersBootstrapResponse:
    teams = list(
        (
            await db.execute(
                select(PessoasTeam)
                .where(PessoasTeam.workspace_id == workspace_id)
                .order_by(PessoasTeam.name.asc())
            )
        )
        .scalars()
        .all()
    )
    workers = list(
        (
            await db.execute(
                select(PessoasWorker)
                .where(PessoasWorker.workspace_id == workspace_id)
                .order_by(PessoasWorker.name.asc())
            )
        )
        .scalars()
        .all()
    )
    attendances = list(
        (
            await db.execute(
                select(PessoasWorkerAttendance)
                .where(PessoasWorkerAttendance.workspace_id == workspace_id)
                .order_by(PessoasWorkerAttendance.checked_at.desc())
            )
        )
        .scalars()
        .all()
    )
    invoice_types = list(
        (
            await db.execute(
                select(PessoasWorkerInvoiceType)
                .where(PessoasWorkerInvoiceType.workspace_id == workspace_id)
                .order_by(PessoasWorkerInvoiceType.name.asc())
            )
        )
        .scalars()
        .all()
    )
    invoices = list(
        (
            await db.execute(
                select(PessoasWorkerInvoice)
                .where(PessoasWorkerInvoice.workspace_id == workspace_id)
                .order_by(
                    PessoasWorkerInvoice.transaction_date.desc(),
                    PessoasWorkerInvoice.created_at.desc(),
                )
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

    workers_by_team: dict[uuid.UUID, int] = {}
    for w in workers:
        if w.team_id is not None:
            workers_by_team[w.team_id] = workers_by_team.get(w.team_id, 0) + 1

    teams_read: list[PessoasTeamRead] = []
    for t in teams:
        dto = PessoasTeamRead.model_validate(t)
        dto.workers_count = workers_by_team.get(t.id, 0)
        teams_read.append(dto)

    workers_read = await _serialize_workers(db, workspace_id, workers)
    worker_name_map = {w.id: w.name for w in workers}

    attendances_read: list[PessoasWorkerAttendanceRead] = []
    for att in attendances:
        dto_att = PessoasWorkerAttendanceRead.model_validate(att)
        dto_att.worker_name = worker_name_map.get(att.worker_id)
        attendances_read.append(dto_att)

    inv_count_by_type: dict[uuid.UUID, int] = {}
    for inv in invoices:
        if inv.invoice_type_id is not None:
            inv_count_by_type[inv.invoice_type_id] = inv_count_by_type.get(inv.invoice_type_id, 0) + 1

    invoice_types_read: list[PessoasWorkerInvoiceTypeRead] = []
    for it in invoice_types:
        dto_it = PessoasWorkerInvoiceTypeRead.model_validate(it)
        dto_it.invoices_count = inv_count_by_type.get(it.id, 0)
        invoice_types_read.append(dto_it)

    invoices_read = await _serialize_invoices(db, workspace_id, invoices)

    person_options = [
        PessoasWorkerPersonOption(
            id=p.id,
            name=_person_display_name(p) or p.name,
            subtitle=(
                p.name
                if ((p.profile_name or "").strip() and (p.profile_name or "").strip() != p.name)
                else p.doc_num
            ),
            is_employee=bool(p.is_employee),
            is_outsourced=bool(p.is_outsourced),
            is_driver=bool(p.is_driver),
            is_requester=bool(p.is_requester),
            is_customer=bool(p.is_customer),
        )
        for p in persons
    ]
    requester_options = [opt for opt in person_options if opt.is_requester or opt.is_customer]

    kpis = PessoasWorkersKPIs(
        teams_total=len(teams_read),
        workers_total=len(workers_read),
        workers_active=sum(1 for w in workers if w.is_active),
        workers_present_today=sum(1 for w in workers if w.attendance_status),
        attendances_total=len(attendances_read),
        invoices_total=len(invoices_read),
        invoices_pending_count=sum(1 for inv in invoices if inv.approval_status == 1),
        invoices_approved_unpaid_amount=round(
            sum(
                float(inv.amount or 0.0)
                for inv in invoices
                if inv.approval_status == 2 and inv.paid_status == -1
            ),
            2,
        ),
        invoices_paid_amount=round(
            sum(float(inv.amount or 0.0) for inv in invoices if inv.paid_status == 1),
            2,
        ),
    )

    return PessoasWorkersBootstrapResponse(
        kpis=kpis,
        teams=teams_read,
        workers=workers_read,
        attendances=attendances_read,
        invoice_types=invoice_types_read,
        invoices=invoices_read,
        persons=person_options,
        requesters=requester_options,
    )


# =========================================================================
# TEAMS CRUD
# =========================================================================
async def list_teams(db: AsyncSession, workspace_id: uuid.UUID) -> list[PessoasTeamRead]:
    teams = list(
        (
            await db.execute(
                select(PessoasTeam)
                .where(PessoasTeam.workspace_id == workspace_id)
                .order_by(PessoasTeam.name.asc())
            )
        )
        .scalars()
        .all()
    )
    workers = list(
        (
            await db.execute(
                select(PessoasWorker.team_id).where(
                    PessoasWorker.workspace_id == workspace_id,
                    PessoasWorker.team_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    counts: dict[uuid.UUID, int] = {}
    for tid in workers:
        if tid is not None:
            counts[tid] = counts.get(tid, 0) + 1
    out: list[PessoasTeamRead] = []
    for t in teams:
        dto = PessoasTeamRead.model_validate(t)
        dto.workers_count = counts.get(t.id, 0)
        out.append(dto)
    return out


async def create_team(
    db: AsyncSession, workspace_id: uuid.UUID, payload: PessoasTeamCreate
) -> PessoasTeamRead:
    team = PessoasTeam(
        workspace_id=workspace_id,
        code=payload.code,
        name=payload.name.strip(),
        phone_whatsapp=payload.phone_whatsapp.strip() if payload.phone_whatsapp else None,
        phone_telegram=payload.phone_telegram.strip() if payload.phone_telegram else None,
        cnl=payload.cnl.strip() if payload.cnl else None,
        is_active=payload.is_active,
        legacy_id=payload.legacy_id,
        legacy_uuid=payload.legacy_uuid,
    )
    db.add(team)
    await db.commit()
    await db.refresh(team)
    dto = PessoasTeamRead.model_validate(team)
    dto.workers_count = 0
    return dto


async def update_team(
    db: AsyncSession, workspace_id: uuid.UUID, team_id: uuid.UUID, payload: PessoasTeamUpdate
) -> PessoasTeamRead:
    team = await _require_team_in_workspace(db, workspace_id, team_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
    for key, val in data.items():
        setattr(team, key, val)
    team.updated_at = _utcnow()
    await db.commit()
    await db.refresh(team)
    w_count = len(
        (
            await db.execute(
                select(PessoasWorker.id).where(
                    PessoasWorker.workspace_id == workspace_id,
                    PessoasWorker.team_id == team.id,
                )
            )
        )
        .scalars()
        .all()
    )
    dto = PessoasTeamRead.model_validate(team)
    dto.workers_count = w_count
    return dto


async def delete_team(
    db: AsyncSession, workspace_id: uuid.UUID, team_id: uuid.UUID
) -> dict[str, str]:
    team = await _require_team_in_workspace(db, workspace_id, team_id)
    await db.execute(
        update(PessoasWorker)
        .where(
            PessoasWorker.workspace_id == workspace_id,
            PessoasWorker.team_id == team_id,
        )
        .values(team_id=None)
    )
    await db.delete(team)
    await db.commit()
    return {"status": "deleted"}


# =========================================================================
# WORKERS CRUD
# =========================================================================
async def list_workers(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    team_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> list[PessoasWorkerRead]:
    stmt = select(PessoasWorker).where(PessoasWorker.workspace_id == workspace_id)
    if team_id is not None:
        stmt = stmt.where(PessoasWorker.team_id == team_id)
    if is_active is not None:
        stmt = stmt.where(PessoasWorker.is_active.is_(is_active))
    workers = list(
        (await db.execute(stmt.order_by(PessoasWorker.name.asc()))).scalars().all()
    )
    return await _serialize_workers(db, workspace_id, workers)


async def create_worker(
    db: AsyncSession, workspace_id: uuid.UUID, payload: PessoasWorkerCreate
) -> PessoasWorkerRead:
    if payload.person_id is not None:
        await _require_person_in_workspace(db, workspace_id, payload.person_id, "Pessoa vinculada")
    if payload.team_id is not None:
        await _require_team_in_workspace(db, workspace_id, payload.team_id)
    if payload.requester_exclusive_person_id is not None:
        await _require_person_in_workspace(
            db, workspace_id, payload.requester_exclusive_person_id, "Solicitante exclusivo"
        )

    data = payload.model_dump()
    data["name"] = payload.name.strip()
    worker = PessoasWorker(workspace_id=workspace_id, **data)
    db.add(worker)
    await db.commit()
    await db.refresh(worker)
    return (await _serialize_workers(db, workspace_id, [worker]))[0]


async def update_worker(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    worker_id: uuid.UUID,
    payload: PessoasWorkerUpdate,
) -> PessoasWorkerRead:
    worker = await _require_worker_in_workspace(db, workspace_id, worker_id)
    data = payload.model_dump(exclude_unset=True)
    if "person_id" in data and data["person_id"] is not None:
        await _require_person_in_workspace(db, workspace_id, data["person_id"], "Pessoa vinculada")
    if "team_id" in data and data["team_id"] is not None:
        await _require_team_in_workspace(db, workspace_id, data["team_id"])
    if (
        "requester_exclusive_person_id" in data
        and data["requester_exclusive_person_id"] is not None
    ):
        await _require_person_in_workspace(
            db, workspace_id, data["requester_exclusive_person_id"], "Solicitante exclusivo"
        )
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()

    for key, val in data.items():
        setattr(worker, key, val)
    worker.updated_at = _utcnow()
    await db.commit()
    await db.refresh(worker)
    return (await _serialize_workers(db, workspace_id, [worker]))[0]


async def delete_worker(
    db: AsyncSession, workspace_id: uuid.UUID, worker_id: uuid.UUID
) -> dict[str, str]:
    worker = await _require_worker_in_workspace(db, workspace_id, worker_id)
    await db.execute(
        delete(PessoasWorkerAttendance).where(
            PessoasWorkerAttendance.workspace_id == workspace_id,
            PessoasWorkerAttendance.worker_id == worker_id,
        )
    )
    await db.execute(
        delete(PessoasWorkerInvoice).where(
            PessoasWorkerInvoice.workspace_id == workspace_id,
            PessoasWorkerInvoice.worker_id == worker_id,
        )
    )
    await db.delete(worker)
    await db.commit()
    return {"status": "deleted"}


# =========================================================================
# WORKER ATTENDANCES (PONTO)
# =========================================================================
async def list_worker_attendances(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    worker_id: uuid.UUID | None = None,
) -> list[PessoasWorkerAttendanceRead]:
    stmt = select(PessoasWorkerAttendance).where(
        PessoasWorkerAttendance.workspace_id == workspace_id
    )
    if worker_id is not None:
        stmt = stmt.where(PessoasWorkerAttendance.worker_id == worker_id)
    rows = list(
        (await db.execute(stmt.order_by(PessoasWorkerAttendance.checked_at.desc())))
        .scalars()
        .all()
    )
    if not rows:
        return []
    w_ids = {r.worker_id for r in rows}
    w_rows = (
        await db.execute(
            select(PessoasWorker).where(
                PessoasWorker.workspace_id == workspace_id,
                PessoasWorker.id.in_(w_ids),
            )
        )
    ).scalars().all()
    w_map = {w.id: w.name for w in w_rows}
    out: list[PessoasWorkerAttendanceRead] = []
    for r in rows:
        dto = PessoasWorkerAttendanceRead.model_validate(r)
        dto.worker_name = w_map.get(r.worker_id)
        out.append(dto)
    return out


async def create_worker_attendance(
    db: AsyncSession, workspace_id: uuid.UUID, payload: PessoasWorkerAttendanceCreate
) -> PessoasWorkerAttendanceRead:
    worker = await _require_worker_in_workspace(db, workspace_id, payload.worker_id)
    checked_at = payload.checked_at or _utcnow()
    att = PessoasWorkerAttendance(
        workspace_id=workspace_id,
        worker_id=worker.id,
        checked_at=checked_at,
        external_date=payload.external_date,
        notes=payload.notes.strip() if payload.notes else None,
        legacy_id=payload.legacy_id,
    )
    db.add(att)
    worker.attendance_status = True
    att_date_current = worker.attendance_date
    if att_date_current is None:
        worker.attendance_date = checked_at
    else:
        cmp_curr = (
            att_date_current.replace(tzinfo=UTC)
            if att_date_current.tzinfo is None
            else att_date_current
        )
        cmp_new = checked_at.replace(tzinfo=UTC) if checked_at.tzinfo is None else checked_at
        if cmp_new >= cmp_curr:
            worker.attendance_date = checked_at
    worker.updated_at = _utcnow()
    await db.commit()
    await db.refresh(att)
    dto = PessoasWorkerAttendanceRead.model_validate(att)
    dto.worker_name = worker.name
    return dto


async def delete_worker_attendance(
    db: AsyncSession, workspace_id: uuid.UUID, attendance_id: uuid.UUID
) -> dict[str, str]:
    att = (
        await db.execute(
            select(PessoasWorkerAttendance).where(
                PessoasWorkerAttendance.id == attendance_id,
                PessoasWorkerAttendance.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if att is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registro de ponto não encontrado neste workspace.",
        )
    await db.delete(att)
    await db.commit()
    return {"status": "deleted"}


# =========================================================================
# WORKER INVOICE TYPES CRUD
# =========================================================================
async def list_worker_invoice_types(
    db: AsyncSession, workspace_id: uuid.UUID
) -> list[PessoasWorkerInvoiceTypeRead]:
    rows = list(
        (
            await db.execute(
                select(PessoasWorkerInvoiceType)
                .where(PessoasWorkerInvoiceType.workspace_id == workspace_id)
                .order_by(PessoasWorkerInvoiceType.name.asc())
            )
        )
        .scalars()
        .all()
    )
    inv_rows = (
        await db.execute(
            select(PessoasWorkerInvoice.invoice_type_id).where(
                PessoasWorkerInvoice.workspace_id == workspace_id,
                PessoasWorkerInvoice.invoice_type_id.is_not(None),
            )
        )
    ).scalars().all()
    counts: dict[uuid.UUID, int] = {}
    for tid in inv_rows:
        if tid is not None:
            counts[tid] = counts.get(tid, 0) + 1
    out: list[PessoasWorkerInvoiceTypeRead] = []
    for r in rows:
        dto = PessoasWorkerInvoiceTypeRead.model_validate(r)
        dto.invoices_count = counts.get(r.id, 0)
        out.append(dto)
    return out


async def create_worker_invoice_type(
    db: AsyncSession, workspace_id: uuid.UUID, payload: PessoasWorkerInvoiceTypeCreate
) -> PessoasWorkerInvoiceTypeRead:
    inv_type = PessoasWorkerInvoiceType(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        operation_type=payload.operation_type,
        is_active=payload.is_active,
        legacy_id=payload.legacy_id,
    )
    db.add(inv_type)
    await db.commit()
    await db.refresh(inv_type)
    dto = PessoasWorkerInvoiceTypeRead.model_validate(inv_type)
    dto.invoices_count = 0
    return dto


async def update_worker_invoice_type(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    type_id: uuid.UUID,
    payload: PessoasWorkerInvoiceTypeUpdate,
) -> PessoasWorkerInvoiceTypeRead:
    inv_type = await _require_invoice_type_in_workspace(db, workspace_id, type_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
    for key, val in data.items():
        setattr(inv_type, key, val)
    inv_type.updated_at = _utcnow()
    await db.commit()
    await db.refresh(inv_type)
    inv_count = len(
        (
            await db.execute(
                select(PessoasWorkerInvoice.id).where(
                    PessoasWorkerInvoice.workspace_id == workspace_id,
                    PessoasWorkerInvoice.invoice_type_id == inv_type.id,
                )
            )
        )
        .scalars()
        .all()
    )
    dto = PessoasWorkerInvoiceTypeRead.model_validate(inv_type)
    dto.invoices_count = inv_count
    return dto


async def delete_worker_invoice_type(
    db: AsyncSession, workspace_id: uuid.UUID, type_id: uuid.UUID
) -> dict[str, str]:
    inv_type = await _require_invoice_type_in_workspace(db, workspace_id, type_id)
    await db.execute(
        update(PessoasWorkerInvoice)
        .where(
            PessoasWorkerInvoice.workspace_id == workspace_id,
            PessoasWorkerInvoice.invoice_type_id == type_id,
        )
        .values(invoice_type_id=None)
    )
    await db.delete(inv_type)
    await db.commit()
    return {"status": "deleted"}


# =========================================================================
# WORKER INVOICES CRUD & APPROVAL / PAY ACTIONS
# =========================================================================
async def list_worker_invoices(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    worker_id: uuid.UUID | None = None,
    approval_status: int | None = None,
    paid_status: int | None = None,
) -> list[PessoasWorkerInvoiceRead]:
    stmt = select(PessoasWorkerInvoice).where(PessoasWorkerInvoice.workspace_id == workspace_id)
    if worker_id is not None:
        stmt = stmt.where(PessoasWorkerInvoice.worker_id == worker_id)
    if approval_status is not None:
        stmt = stmt.where(PessoasWorkerInvoice.approval_status == approval_status)
    if paid_status is not None:
        stmt = stmt.where(PessoasWorkerInvoice.paid_status == paid_status)
    rows = list(
        (
            await db.execute(
                stmt.order_by(
                    PessoasWorkerInvoice.transaction_date.desc(),
                    PessoasWorkerInvoice.created_at.desc(),
                )
            )
        )
        .scalars()
        .all()
    )
    return await _serialize_invoices(db, workspace_id, rows)


async def create_worker_invoice(
    db: AsyncSession, workspace_id: uuid.UUID, payload: PessoasWorkerInvoiceCreate
) -> PessoasWorkerInvoiceRead:
    await _require_worker_in_workspace(db, workspace_id, payload.worker_id)
    inv_type: PessoasWorkerInvoiceType | None = None
    if payload.invoice_type_id is not None:
        inv_type = await _require_invoice_type_in_workspace(
            db, workspace_id, payload.invoice_type_id
        )

    operation_id = payload.operation_id
    if operation_id is None:
        if inv_type is not None:
            operation_id = 1 if inv_type.operation_type == 1 else 0
        else:
            operation_id = 1

    inv = PessoasWorkerInvoice(
        workspace_id=workspace_id,
        worker_id=payload.worker_id,
        invoice_type_id=payload.invoice_type_id,
        operation_id=operation_id,
        description=payload.description.strip() if payload.description else None,
        amount=payload.amount,
        amount_km=payload.amount_km,
        transaction_date=payload.transaction_date or date.today(),
        reference_code=payload.reference_code.strip() if payload.reference_code else None,
        paid_status=payload.paid_status,
        approval_status=payload.approval_status,
        approval_note=payload.approval_note.strip() if payload.approval_note else None,
        legacy_id=payload.legacy_id,
    )
    db.add(inv)
    await db.commit()
    await db.refresh(inv)
    return (await _serialize_invoices(db, workspace_id, [inv]))[0]


async def update_worker_invoice(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: PessoasWorkerInvoiceUpdate,
) -> PessoasWorkerInvoiceRead:
    inv = await _require_invoice_in_workspace(db, workspace_id, invoice_id)
    data = payload.model_dump(exclude_unset=True)
    if "worker_id" in data and data["worker_id"] is not None:
        await _require_worker_in_workspace(db, workspace_id, data["worker_id"])
    if "invoice_type_id" in data and data["invoice_type_id"] is not None:
        await _require_invoice_type_in_workspace(db, workspace_id, data["invoice_type_id"])
    for key, val in data.items():
        setattr(inv, key, val)
    inv.updated_at = _utcnow()
    await db.commit()
    await db.refresh(inv)
    return (await _serialize_invoices(db, workspace_id, [inv]))[0]


async def approve_worker_invoice(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: PessoasWorkerInvoiceApprovalAction,
) -> PessoasWorkerInvoiceRead:
    inv = await _require_invoice_in_workspace(db, workspace_id, invoice_id)
    target_status = payload.approval_status
    if target_status is None:
        if payload.approved is False:
            target_status = 3
        else:
            target_status = 2

    if target_status not in (1, 2, 3, 4):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="approval_status inválido. Use 1 (Pendente), 2 (Aprovado), 3 (Reprovado) ou 4 (Excluído).",
        )

    inv.approval_status = target_status
    inv.approval_date = _utcnow()
    if payload.approval_note is not None:
        inv.approval_note = payload.approval_note.strip() or None
    inv.updated_at = _utcnow()
    await db.commit()
    await db.refresh(inv)
    return (await _serialize_invoices(db, workspace_id, [inv]))[0]


async def pay_worker_invoice(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: PessoasWorkerInvoicePayAction,
) -> PessoasWorkerInvoiceRead:
    inv = await _require_invoice_in_workspace(db, workspace_id, invoice_id)
    if inv.approval_status in (3, 4):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Não é permitido baixar/pagar uma fatura reprovada ou excluída.",
        )
    if payload.paid_status not in (-1, 1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="paid_status inválido. Use -1 (Em aberto) ou 1 (Pago).",
        )
    inv.paid_status = payload.paid_status
    if payload.reference_code is not None:
        inv.reference_code = payload.reference_code.strip() or None
    inv.updated_at = _utcnow()
    await db.commit()
    await db.refresh(inv)
    return (await _serialize_invoices(db, workspace_id, [inv]))[0]


async def delete_worker_invoice(
    db: AsyncSession, workspace_id: uuid.UUID, invoice_id: uuid.UUID
) -> dict[str, str]:
    inv = await _require_invoice_in_workspace(db, workspace_id, invoice_id)
    await db.delete(inv)
    await db.commit()
    return {"status": "deleted"}
