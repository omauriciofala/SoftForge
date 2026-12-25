from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StorageFileModuleLink, StorageShareLink, StoredFile
from src.slices.suprimentos.models import (
    SuprimentosDepot,
    SuprimentosMaterial,
    SuprimentosRfoCheck,
    SuprimentosServiceItem,
)
from src.slices.tickets.models import (
    TicketsAppliedService,
    TicketsBackofficeTask,
    TicketsChannel,
    TicketsEvidenceClassification,
    TicketsFieldOccur,
    TicketsItem,
    TicketsPopPoint,
    TicketsSegment,
    TicketsTaskTemplate,
    TicketsTimelineEvent,
)
from src.slices.tickets.schemas import (
    TicketsAppliedServiceCreate,
    TicketsAppliedServiceRead,
    TicketsAppliedServiceUpdate,
    TicketsBackofficeTaskRead,
    TicketsEvidenceClassificationCreate,
    TicketsEvidenceClassificationRead,
    TicketsEvidenceClassificationUpdate,
    TicketsFieldOccurRead,
    TicketsItemRead,
    TicketsRdoAttachmentItem,
    TicketsRdoMaterialItem,
    TicketsRdoReportResponse,
    TicketsTimelineEventCreate,
    TicketsTimelineEventRead,
)

_STORAGE_FILE_URL_RE = re.compile(
    r"/api/v1/storage/files/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})/download",
    re.IGNORECASE,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _parse_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if not isinstance(value, str):
        return None
    clean = value.strip()
    if not clean:
        return None
    try:
        return uuid.UUID(clean)
    except ValueError:
        return None


def _extract_stored_file_uuid(att: dict[str, Any]) -> uuid.UUID | None:
    for key in ("stored_file_id", "file_id"):
        parsed = _parse_uuid(att.get(key))
        if parsed is not None:
            return parsed
    raw_url = att.get("url")
    if isinstance(raw_url, str):
        match = _STORAGE_FILE_URL_RE.search(raw_url.strip())
        if match:
            parsed = _parse_uuid(match.group(1))
            if parsed is not None:
                return parsed
    return _parse_uuid(att.get("id"))


def _is_public_safe_url(url: str | None) -> bool:
    if not url:
        return False
    lower = url.strip().lower()
    if (
        lower.startswith("/api/v1/storage/share/")
        or lower.startswith("/api/v1/tickets/public/rdo/")
        or lower.startswith("/s/")
        or lower.startswith("/api/arq/s/")
    ):
        return True
    if lower.startswith("/api/v1/workspaces/") or lower.startswith("/api/v1/storage/files/"):
        return False
    return lower.startswith("https://") or lower.startswith("http://")


def _sanitize_attachment_for_public(
    att: dict[str, Any],
    public_access_code: str | None = None,
) -> dict[str, Any]:
    clean = dict(att)
    raw_url = clean.get("url")
    if isinstance(raw_url, str) and _is_public_safe_url(raw_url):
        return clean
    if public_access_code:
        sf_uuid = _extract_stored_file_uuid(clean)
        if sf_uuid is not None:
            clean["url"] = f"/api/v1/tickets/public/rdo/{public_access_code}/attachments/{sf_uuid}"
            return clean
    if isinstance(raw_url, str):
        clean["url"] = None
    return clean


def _attachment_file_id(item: dict[str, Any]) -> str | None:
    for key in ("stored_file_id", "file_id", "id"):
        raw = str(item.get(key) or "").strip()
        if raw:
            try:
                return str(uuid.UUID(raw))
            except ValueError:
                continue
    return None


async def load_timeline_attachment_tiers(
    db: AsyncSession, workspace_id: uuid.UUID, events: Any
) -> dict[str, str]:
    """Estado no tiering Google Drive (`storage_tier`) dos anexos da timeline, numa consulta só."""
    fids: set[uuid.UUID] = set()
    for ev in events:
        raw = (ev.metadata_json or {}).get("attachments")
        if isinstance(raw, list):
            for item in raw:
                fid = _attachment_file_id(item) if isinstance(item, dict) else None
                if fid:
                    fids.add(uuid.UUID(fid))
    if not fids:
        return {}
    rows = await db.execute(
        select(StoredFile.id, StoredFile.storage_tier).where(
            StoredFile.workspace_id == workspace_id, StoredFile.id.in_(fids)
        )
    )
    return {str(fid): str(tier or "local") for fid, tier in rows.all()}


def serialize_timeline_event(
    ev: TicketsTimelineEvent,
    ec_map: dict[uuid.UUID, TicketsEvidenceClassification] | None = None,
    *,
    redact_private_urls: bool = False,
    public_access_code: str | None = None,
    tier_map: dict[str, str] | None = None,
) -> TicketsTimelineEventRead:
    meta = dict(ev.metadata_json or {})
    raw_attachments = meta.get("attachments")
    attachments: list[dict[str, Any]] = []
    if isinstance(raw_attachments, list):
        for item in raw_attachments:
            if isinstance(item, dict):
                att = (
                    _sanitize_attachment_for_public(item, public_access_code=public_access_code)
                    if redact_private_urls
                    else dict(item)
                )
                if tier_map:
                    fid = _attachment_file_id(item)
                    if fid and fid in tier_map:
                        att["storage_tier"] = tier_map[fid]
                attachments.append(att)

    ec = (
        ec_map.get(ev.evidence_classification_id)
        if ec_map is not None and ev.evidence_classification_id
        else None
    )
    return TicketsTimelineEventRead(
        id=ev.id,
        workspace_id=ev.workspace_id,
        ticket_id=ev.ticket_id,
        field_occur_id=ev.field_occur_id,
        task_id=ev.task_id,
        event_type=ev.event_type,
        author_name=ev.author_name,
        message=ev.message,
        is_internal=bool(ev.is_internal),
        evidence_classification_id=ev.evidence_classification_id,
        evidence_classification_name=ec.name if ec else None,
        evidence_classification_color=ec.color if ec else None,
        attachments=attachments,
        metadata_json=meta,
        created_at=ev.created_at,
    )


async def _require_ticket_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, ticket_id: uuid.UUID
) -> TicketsItem:
    item = await db.get(TicketsItem, ticket_id)
    if not item or item.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chamado não encontrado neste workspace.",
        )
    return item


async def _require_evidence_classification(
    db: AsyncSession, workspace_id: uuid.UUID, classification_id: uuid.UUID | None
) -> TicketsEvidenceClassification | None:
    if classification_id is None:
        return None
    ec = await db.get(TicketsEvidenceClassification, classification_id)
    if not ec or ec.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classificação de evidência não encontrada neste workspace.",
        )
    return ec


async def _require_lpu_service(
    db: AsyncSession, workspace_id: uuid.UUID, service_id: uuid.UUID | None
) -> SuprimentosServiceItem | None:
    if service_id is None:
        return None
    svc = await db.get(SuprimentosServiceItem, service_id)
    if not svc or svc.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço LPU não encontrado neste workspace.",
        )
    return svc


def _person_display_name(person: PessoasPerson) -> str:
    return (person.profile_name or "").strip() or person.name


async def _require_technician_person(
    db: AsyncSession, workspace_id: uuid.UUID, person_id: uuid.UUID | None
) -> PessoasPerson | None:
    if person_id is None:
        return None
    person = await db.get(PessoasPerson, person_id)
    if not person or person.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Técnico / colaborador não encontrado neste workspace.",
        )
    return person


def _serialize_applied_service(
    row: TicketsAppliedService,
    service_name: str | None = None,
    technician_name: str | None = None,
) -> TicketsAppliedServiceRead:
    total_company = round(float(row.quantity) * float(row.company_price), 2)
    total_worker = round(float(row.quantity) * float(row.worker_price), 2) if row.add_worker else 0.0
    return TicketsAppliedServiceRead(
        id=row.id,
        workspace_id=row.workspace_id,
        ticket_id=row.ticket_id,
        service_id=row.service_id,
        service_name=service_name,
        technician_person_id=row.technician_person_id,
        technician_name=technician_name,
        service_code=row.service_code,
        service_description=row.service_description,
        quantity=float(row.quantity),
        company_price=float(row.company_price),
        worker_price=float(row.worker_price),
        total_company=total_company,
        total_worker=total_worker,
        is_cable_launch=bool(row.is_cable_launch),
        add_worker=bool(row.add_worker),
        legacy_id=row.legacy_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


# =============================================================================
# CLASSIFICAÇÕES DE EVIDÊNCIAS
# =============================================================================
async def list_evidence_classifications(
    db: AsyncSession, workspace_id: uuid.UUID
) -> list[TicketsEvidenceClassificationRead]:
    rows = (
        await db.execute(
            select(TicketsEvidenceClassification)
            .where(TicketsEvidenceClassification.workspace_id == workspace_id)
            .order_by(TicketsEvidenceClassification.sort_order.asc(), TicketsEvidenceClassification.name.asc())
        )
    ).scalars().all()
    return [TicketsEvidenceClassificationRead.model_validate(r) for r in rows]


async def create_evidence_classification(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: TicketsEvidenceClassificationCreate,
) -> TicketsEvidenceClassificationRead:
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Nome da classificação de evidência é obrigatório.",
        )
    obj = TicketsEvidenceClassification(
        workspace_id=workspace_id,
        name=clean_name,
        color=(payload.color or "#06064D").strip() or "#06064D",
        icon=payload.icon.strip() if payload.icon else None,
        sort_order=payload.sort_order,
        is_active=payload.is_active,
        legacy_id=payload.legacy_id,
    )
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return TicketsEvidenceClassificationRead.model_validate(obj)


async def update_evidence_classification(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    classification_id: uuid.UUID,
    payload: TicketsEvidenceClassificationUpdate,
) -> TicketsEvidenceClassificationRead:
    obj = await db.get(TicketsEvidenceClassification, classification_id)
    if not obj or obj.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classificação de evidência não encontrada.",
        )
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        clean_name = data["name"].strip()
        if not clean_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Nome da classificação de evidência não pode ser vazio.",
            )
        data["name"] = clean_name
    if "color" in data and data["color"] is not None:
        data["color"] = data["color"].strip() or "#06064D"
    if "icon" in data and data["icon"] is not None:
        data["icon"] = data["icon"].strip() or None
    for k, v in data.items():
        setattr(obj, k, v)
    await db.commit()
    await db.refresh(obj)
    return TicketsEvidenceClassificationRead.model_validate(obj)


async def delete_evidence_classification(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    classification_id: uuid.UUID,
) -> None:
    obj = await db.get(TicketsEvidenceClassification, classification_id)
    if not obj or obj.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classificação de evidência não encontrada.",
        )
    await db.delete(obj)
    await db.commit()


# =============================================================================
# SERVIÇOS APLICADOS AO CHAMADO (LPU / MÃO DE OBRA)
# =============================================================================
async def list_applied_services(
    db: AsyncSession, workspace_id: uuid.UUID, ticket_id: uuid.UUID
) -> list[TicketsAppliedServiceRead]:
    await _require_ticket_in_workspace(db, workspace_id, ticket_id)

    rows = (
        await db.execute(
            select(TicketsAppliedService)
            .where(
                TicketsAppliedService.workspace_id == workspace_id,
                TicketsAppliedService.ticket_id == ticket_id,
            )
            .order_by(TicketsAppliedService.created_at.asc())
        )
    ).scalars().all()

    service_ids = {r.service_id for r in rows if r.service_id is not None}
    technician_person_ids = {
        r.technician_person_id for r in rows if r.technician_person_id is not None
    }

    service_map: dict[uuid.UUID, str] = {}
    if service_ids:
        svcs = (
            await db.execute(
                select(SuprimentosServiceItem).where(
                    SuprimentosServiceItem.workspace_id == workspace_id,
                    SuprimentosServiceItem.id.in_(service_ids),
                )
            )
        ).scalars().all()
        service_map = {s.id: s.name for s in svcs}

    technician_map: dict[uuid.UUID, str] = {}
    if technician_person_ids:
        persons = (
            await db.execute(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.id.in_(technician_person_ids),
                )
            )
        ).scalars().all()
        technician_map = {p.id: _person_display_name(p) for p in persons}

    return [
        _serialize_applied_service(
            r,
            service_name=service_map.get(r.service_id) if r.service_id else None,
            technician_name=(
                technician_map.get(r.technician_person_id) if r.technician_person_id else None
            ),
        )
        for r in rows
    ]


async def create_applied_service(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketsAppliedServiceCreate,
) -> TicketsAppliedServiceRead:
    await _require_ticket_in_workspace(db, workspace_id, ticket_id)
    lpu = await _require_lpu_service(db, workspace_id, payload.service_id)
    technician = await _require_technician_person(
        db, workspace_id, payload.technician_person_id
    )

    service_code = payload.service_code.strip() if payload.service_code else None
    service_description = payload.service_description.strip() if payload.service_description else None
    company_price = payload.company_price
    worker_price = payload.worker_price

    if lpu is not None:
        if not service_code:
            service_code = lpu.code
        if not service_description:
            service_description = lpu.name
        if company_price is None:
            company_price = float(lpu.unit_price or 0.0)
        if worker_price is None:
            if lpu.worker_price is not None:
                worker_price = float(lpu.worker_price)
            else:
                worker_price = round(
                    float(lpu.unit_price or 0.0) * (float(lpu.target_percent or 0.0) / 100.0),
                    2,
                )

    if not service_description:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Descrição do serviço é obrigatória quando nenhum serviço LPU é selecionado.",
        )

    row = TicketsAppliedService(
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        service_id=lpu.id if lpu else None,
        technician_person_id=technician.id if technician else None,
        service_code=service_code,
        service_description=service_description,
        quantity=float(payload.quantity),
        company_price=float(company_price or 0.0),
        worker_price=float(worker_price or 0.0),
        is_cable_launch=payload.is_cable_launch,
        add_worker=payload.add_worker,
        legacy_id=payload.legacy_id,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _serialize_applied_service(
        row,
        service_name=lpu.name if lpu else None,
        technician_name=_person_display_name(technician) if technician else None,
    )


async def update_applied_service(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    applied_service_id: uuid.UUID,
    payload: TicketsAppliedServiceUpdate,
) -> TicketsAppliedServiceRead:
    await _require_ticket_in_workspace(db, workspace_id, ticket_id)
    row = await db.get(TicketsAppliedService, applied_service_id)
    if not row or row.workspace_id != workspace_id or row.ticket_id != ticket_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço aplicado não encontrado neste chamado.",
        )

    data = payload.model_dump(exclude_unset=True)
    lpu: SuprimentosServiceItem | None = None
    if "service_id" in data:
        lpu = await _require_lpu_service(db, workspace_id, data["service_id"])
    elif row.service_id is not None:
        lpu = await db.get(SuprimentosServiceItem, row.service_id)

    technician: PessoasPerson | None = None
    if "technician_person_id" in data:
        technician = await _require_technician_person(
            db, workspace_id, data["technician_person_id"]
        )
    elif row.technician_person_id is not None:
        technician = await db.get(PessoasPerson, row.technician_person_id)

    if lpu is not None and "service_id" in data and data["service_id"] is not None:
        if "service_code" not in data or data["service_code"] is None:
            data["service_code"] = lpu.code
        if "service_description" not in data or data["service_description"] is None:
            data["service_description"] = lpu.name
        if "company_price" not in data or data["company_price"] is None:
            data["company_price"] = float(lpu.unit_price or 0.0)
        if "worker_price" not in data or data["worker_price"] is None:
            data["worker_price"] = (
                float(lpu.worker_price)
                if lpu.worker_price is not None
                else round(float(lpu.unit_price or 0.0) * (float(lpu.target_percent or 0.0) / 100.0), 2)
            )

    if "service_description" in data:
        desc = (data["service_description"] or "").strip()
        if not desc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Descrição do serviço não pode ser vazia.",
            )
        data["service_description"] = desc

    for k, v in data.items():
        setattr(row, k, v)

    await db.commit()
    await db.refresh(row)
    return _serialize_applied_service(
        row,
        service_name=lpu.name if lpu and lpu.workspace_id == workspace_id else None,
        technician_name=(
            _person_display_name(technician)
            if technician and technician.workspace_id == workspace_id
            else None
        ),
    )


async def delete_applied_service(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    applied_service_id: uuid.UUID,
) -> None:
    await _require_ticket_in_workspace(db, workspace_id, ticket_id)
    row = await db.get(TicketsAppliedService, applied_service_id)
    if not row or row.workspace_id != workspace_id or row.ticket_id != ticket_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço aplicado não encontrado neste chamado.",
        )
    await db.delete(row)
    await db.commit()


# =============================================================================
# TIMELINE EM ACIONAMENTOS E TAREFAS
# =============================================================================
async def add_occur_timeline_event(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    payload: TicketsTimelineEventCreate,
    author_name: str = "Operador",
) -> TicketsTimelineEventRead:
    occur = await db.get(TicketsFieldOccur, occur_id)
    if not occur or occur.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Acionamento não encontrado.",
        )
    ec = await _require_evidence_classification(db, workspace_id, payload.evidence_classification_id)
    meta = dict(payload.metadata_json or {})
    if payload.attachments:
        meta["attachments"] = payload.attachments

    ev = TicketsTimelineEvent(
        workspace_id=workspace_id,
        ticket_id=occur.ticket_id,
        field_occur_id=occur.id,
        event_type=payload.event_type,
        author_name=payload.author_name or author_name,
        message=payload.message,
        is_internal=payload.is_internal,
        evidence_classification_id=ec.id if ec else None,
        metadata_json=meta,
    )
    db.add(ev)
    await db.commit()
    await db.refresh(ev)
    ec_map = {ec.id: ec} if ec else {}
    return serialize_timeline_event(ev, ec_map)


async def add_task_timeline_event(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TicketsTimelineEventCreate,
    author_name: str = "Operador",
) -> TicketsTimelineEventRead:
    task = await db.get(TicketsBackofficeTask, task_id)
    if not task or task.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tarefa não encontrada.",
        )
    ec = await _require_evidence_classification(db, workspace_id, payload.evidence_classification_id)
    meta = dict(payload.metadata_json or {})
    if payload.attachments:
        meta["attachments"] = payload.attachments

    ev = TicketsTimelineEvent(
        workspace_id=workspace_id,
        ticket_id=task.ticket_id,
        task_id=task.id,
        event_type=payload.event_type,
        author_name=payload.author_name or author_name,
        message=payload.message,
        is_internal=payload.is_internal,
        evidence_classification_id=ec.id if ec else None,
        metadata_json=meta,
    )
    db.add(ev)
    await db.commit()
    await db.refresh(ev)
    ec_map = {ec.id: ec} if ec else {}
    return serialize_timeline_event(ev, ec_map)


# =============================================================================
# RDO COMPLETO (AUTENTICADO & PÚBLICO POR ACCESS_CODE)
# =============================================================================
async def _build_rdo_report_for_ticket(
    db: AsyncSession,
    ticket: TicketsItem,
    *,
    include_internal: bool,
) -> TicketsRdoReportResponse:
    workspace_id = ticket.workspace_id
    redact_public = not include_internal

    seg_name: str | None = None
    if ticket.segment_id:
        seg = await db.get(TicketsSegment, ticket.segment_id)
        if seg and seg.workspace_id == workspace_id:
            seg_name = seg.name

    ch_name: str | None = None
    if ticket.channel_id:
        ch = await db.get(TicketsChannel, ticket.channel_id)
        if ch and ch.workspace_id == workspace_id:
            ch_name = ch.name

    occurs = (
        await db.execute(
            select(TicketsFieldOccur)
            .where(
                TicketsFieldOccur.workspace_id == workspace_id,
                TicketsFieldOccur.ticket_id == ticket.id,
            )
            .order_by(TicketsFieldOccur.created_at.desc())
        )
    ).scalars().all()
    occur_ids = [oc.id for oc in occurs]

    tasks = (
        await db.execute(
            select(TicketsBackofficeTask)
            .where(
                TicketsBackofficeTask.workspace_id == workspace_id,
                TicketsBackofficeTask.ticket_id == ticket.id,
            )
            .order_by(TicketsBackofficeTask.created_at.desc())
        )
    ).scalars().all()
    task_ids = [tk.id for tk in tasks]

    # Nomes de pessoas, depósitos, POP points, templates e segmentos
    person_ids: set[uuid.UUID] = set()
    for pid in (ticket.customer_person_id, ticket.requester_person_id, ticket.assigned_person_id):
        if pid:
            person_ids.add(pid)
    for oc in occurs:
        if oc.technician_person_id:
            person_ids.add(oc.technician_person_id)
    for tk in tasks:
        if tk.assigned_person_id:
            person_ids.add(tk.assigned_person_id)
        if tk.requester_person_id:
            person_ids.add(tk.requester_person_id)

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
        person_map = {p.id: ((p.profile_name or "").strip() or p.name) for p in persons}

    depot_ids = {oc.depot_id for oc in occurs if oc.depot_id is not None}
    depot_map: dict[uuid.UUID, str] = {}
    if depot_ids:
        depots = (
            await db.execute(
                select(SuprimentosDepot).where(
                    SuprimentosDepot.workspace_id == workspace_id,
                    SuprimentosDepot.id.in_(depot_ids),
                )
            )
        ).scalars().all()
        depot_map = {d.id: (f"{d.code} — {d.name}" if d.code else d.name) for d in depots}

    point_ids = {pid for pid in (ticket.pop_a_point_id, ticket.pop_b_point_id) if pid is not None}
    point_map: dict[uuid.UUID, str] = {}
    if point_ids:
        points = (
            await db.execute(
                select(TicketsPopPoint).where(
                    TicketsPopPoint.workspace_id == workspace_id,
                    TicketsPopPoint.id.in_(point_ids),
                )
            )
        ).scalars().all()
        point_map = {pt.id: pt.name for pt in points}

    occ_seg_ids = {oc.segment_id for oc in occurs if oc.segment_id is not None}
    occ_seg_map: dict[uuid.UUID, str] = {}
    if occ_seg_ids:
        segs = (
            await db.execute(
                select(TicketsSegment).where(
                    TicketsSegment.workspace_id == workspace_id,
                    TicketsSegment.id.in_(occ_seg_ids),
                )
            )
        ).scalars().all()
        occ_seg_map = {s.id: s.name for s in segs}

    tpl_ids = {tk.template_id for tk in tasks if tk.template_id is not None}
    tpl_map: dict[uuid.UUID, str] = {}
    if tpl_ids:
        tpls = (
            await db.execute(
                select(TicketsTaskTemplate).where(
                    TicketsTaskTemplate.workspace_id == workspace_id,
                    TicketsTaskTemplate.id.in_(tpl_ids),
                )
            )
        ).scalars().all()
        tpl_map = {tp.id: tp.title for tp in tpls}

    # Classificações de evidência
    ecs = (
        await db.execute(
            select(TicketsEvidenceClassification).where(
                TicketsEvidenceClassification.workspace_id == workspace_id
            )
        )
    ).scalars().all()
    ec_map = {ec.id: ec for ec in ecs}

    # Timeline unificada (Ticket + Occurs + Tasks), respeitando include_internal
    timeline_conds = [TicketsTimelineEvent.ticket_id == ticket.id]
    if occur_ids:
        timeline_conds.append(TicketsTimelineEvent.field_occur_id.in_(occur_ids))
    if task_ids:
        timeline_conds.append(TicketsTimelineEvent.task_id.in_(task_ids))

    tl_stmt = select(TicketsTimelineEvent).where(
        TicketsTimelineEvent.workspace_id == workspace_id,
        or_(*timeline_conds),
    )
    if not include_internal:
        tl_stmt = tl_stmt.where(TicketsTimelineEvent.is_internal.is_(False))
    tl_stmt = tl_stmt.order_by(TicketsTimelineEvent.created_at.desc())

    raw_timeline = (await db.execute(tl_stmt)).scalars().all()
    seen_tl_ids: set[uuid.UUID] = set()
    timeline_reads: list[TicketsTimelineEventRead] = []
    timeline_by_occur: dict[uuid.UUID, list[TicketsTimelineEventRead]] = {}
    timeline_by_task: dict[uuid.UUID, list[TicketsTimelineEventRead]] = {}
    ticket_timeline: list[TicketsTimelineEventRead] = []

    public_code = ticket.access_code if redact_public else None
    tier_map = await load_timeline_attachment_tiers(db, ticket.workspace_id, raw_timeline)
    for ev in raw_timeline:
        if ev.id in seen_tl_ids:
            continue
        if not include_internal and ev.is_internal:
            continue
        seen_tl_ids.add(ev.id)
        ev_read = serialize_timeline_event(
            ev,
            ec_map,
            redact_private_urls=redact_public,
            public_access_code=public_code,
            tier_map=tier_map,
        )
        timeline_reads.append(ev_read)
        if ev.ticket_id == ticket.id:
            ticket_timeline.append(ev_read)
        if ev.field_occur_id:
            timeline_by_occur.setdefault(ev.field_occur_id, []).append(ev_read)
        if ev.task_id:
            timeline_by_task.setdefault(ev.task_id, []).append(ev_read)

    # Serviços aplicados
    applied_services_out = await list_applied_services(db, workspace_id, ticket.id)
    total_company = round(sum(s.total_company for s in applied_services_out), 2)
    if redact_public:
        applied_services_out = [
            s.model_copy(
                update={
                    "worker_price": 0.0,
                    "total_worker": 0.0,
                    "add_worker": False,
                    "technician_name": None,
                }
            )
            for s in applied_services_out
        ]
        total_worker = 0.0
    else:
        total_worker = round(sum(s.total_worker for s in applied_services_out), 2)

    # Anexos do hub de Storage (StorageFileModuleLink module_key='tickets', context_id=str(ticket.id))
    link_rows = (
        await db.execute(
            select(StorageFileModuleLink, StoredFile)
            .join(StoredFile, StoredFile.id == StorageFileModuleLink.file_id)
            .where(
                StorageFileModuleLink.workspace_id == workspace_id,
                StorageFileModuleLink.module_key == "tickets",
                StorageFileModuleLink.context_id == str(ticket.id),
                StoredFile.is_trashed.is_(False),
            )
            .order_by(StorageFileModuleLink.created_at.desc())
        )
    ).all()

    share_by_file: dict[uuid.UUID, StorageShareLink] = {}
    if redact_public and link_rows:
        file_ids = [sf.id for _lnk, sf in link_rows]
        now = _utcnow()
        shares = (
            await db.execute(
                select(StorageShareLink)
                .where(
                    StorageShareLink.workspace_id == workspace_id,
                    StorageShareLink.file_id.in_(file_ids),
                    StorageShareLink.is_active.is_(True),
                )
                .order_by(StorageShareLink.created_at.desc())
            )
        ).scalars().all()
        for sh in shares:
            if sh.file_id is None or sh.file_id in share_by_file:
                continue
            if sh.expires_at is not None and sh.expires_at <= now:
                continue
            if sh.max_downloads is not None and sh.download_count >= sh.max_downloads:
                continue
            share_by_file[sh.file_id] = sh

    attachments_out: list[TicketsRdoAttachmentItem] = []
    seen_att_idx_by_key: dict[str, int] = {}
    for lnk, sf in link_rows:
        file_url: str | None
        if include_internal:
            file_url = f"/api/v1/storage/files/{sf.id}/download"
        else:
            share = share_by_file.get(sf.id)
            if share is not None:
                file_url = f"/api/v1/storage/share/{share.token}/download"
            elif ticket.access_code:
                file_url = f"/api/v1/tickets/public/rdo/{ticket.access_code}/attachments/{sf.id}"
            elif sf.is_public:
                file_url = f"/api/v1/storage/files/{sf.id}/download"
            else:
                file_url = None
        seen_att_idx_by_key[str(sf.id)] = len(attachments_out)
        attachments_out.append(
            TicketsRdoAttachmentItem(
                id=str(sf.id),
                filename=sf.filename,
                content_type=sf.content_type,
                file_size_bytes=sf.file_size_bytes,
                url=file_url,
                storage_tier=sf.storage_tier,
                source="storage",
                caption=lnk.caption or sf.description,
                sender_name=lnk.sender_name,
                occurred_at=lnk.occurred_at or lnk.created_at,
            )
        )

    # Anexos embutidos na timeline (apenas de eventos permitidos pelo include_internal, com deduplicação)
    for ev_read in timeline_reads:
        for idx, att in enumerate(ev_read.attachments):
            sf_uuid = _extract_stored_file_uuid(att)
            att_id = str(sf_uuid or att.get("id") or att.get("file_id") or f"{ev_read.id}-{idx}")
            att_name = str(att.get("filename") or att.get("name") or f"evidencia-{idx + 1}")
            att_caption = att.get("caption") if isinstance(att.get("caption"), str) else ev_read.message

            existing_idx = seen_att_idx_by_key.get(att_id)
            if existing_idx is not None:
                existing = attachments_out[existing_idx]
                updates: dict[str, Any] = {}
                if not existing.evidence_classification_name and ev_read.evidence_classification_name:
                    updates["evidence_classification_name"] = ev_read.evidence_classification_name
                    updates["evidence_classification_color"] = ev_read.evidence_classification_color
                if not existing.caption and att_caption:
                    updates["caption"] = att_caption
                if not existing.sender_name and ev_read.author_name:
                    updates["sender_name"] = ev_read.author_name
                if updates:
                    attachments_out[existing_idx] = existing.model_copy(update=updates)
                continue

            att_url = att.get("url") if isinstance(att.get("url"), str) else None
            if redact_public and not _is_public_safe_url(att_url):
                if sf_uuid is not None and ticket.access_code:
                    att_url = f"/api/v1/tickets/public/rdo/{ticket.access_code}/attachments/{sf_uuid}"
                else:
                    att_url = None
            seen_att_idx_by_key[att_id] = len(attachments_out)
            attachments_out.append(
                TicketsRdoAttachmentItem(
                    id=att_id,
                    filename=att_name,
                    content_type=att.get("content_type") if isinstance(att.get("content_type"), str) else None,
                    file_size_bytes=int(att["file_size_bytes"]) if isinstance(att.get("file_size_bytes"), int) else None,
                    url=att_url,
                    source="timeline",
                    caption=att_caption,
                    sender_name=ev_read.author_name,
                    occurred_at=ev_read.created_at,
                    evidence_classification_name=ev_read.evidence_classification_name,
                    evidence_classification_color=ev_read.evidence_classification_color,
                )
            )

    # Materiais aplicados: integra fonte oficial Suprimentos (suprimentos_rfo_checks / RAM)
    # e complementa com registros inline de acionamentos (applied_materials)
    materials_out: list[TicketsRdoMaterialItem] = []
    rfo_conds = [SuprimentosRfoCheck.work_order_ref == ticket.protocol]
    if ticket.legacy_id is not None:
        rfo_conds.append(SuprimentosRfoCheck.legacy_ticket_id == ticket.legacy_id)
    rfo_checks = (
        await db.execute(
            select(SuprimentosRfoCheck)
            .where(
                SuprimentosRfoCheck.workspace_id == workspace_id,
                or_(*rfo_conds),
            )
            .order_by(SuprimentosRfoCheck.check_date.asc(), SuprimentosRfoCheck.created_at.asc())
        )
    ).scalars().all()
    if rfo_checks:
        rfo_mat_ids = {chk.material_id for chk in rfo_checks}
        rfo_mats = (
            await db.execute(
                select(SuprimentosMaterial).where(
                    SuprimentosMaterial.workspace_id == workspace_id,
                    SuprimentosMaterial.id.in_(rfo_mat_ids),
                )
            )
        ).scalars().all()
        rfo_mat_map = {m.id: m for m in rfo_mats}
        for chk in rfo_checks:
            mat_obj = rfo_mat_map.get(chk.material_id)
            materials_out.append(
                TicketsRdoMaterialItem(
                    material_id=str(chk.material_id),
                    code=mat_obj.code if mat_obj else None,
                    name=mat_obj.name if mat_obj else "Material",
                    quantity=float(chk.quantity_applied or 0.0),
                    serial_number=chk.serial_number,
                    notes=chk.notes,
                    occur_protocol=chk.protocol,
                    applied_at=chk.check_date.isoformat() if chk.check_date else None,
                )
            )

    for oc in occurs:
        for mat in oc.applied_materials or []:
            if not isinstance(mat, dict):
                continue
            materials_out.append(
                TicketsRdoMaterialItem(
                    material_id=str(mat.get("material_id")) if mat.get("material_id") else None,
                    code=str(mat.get("code")) if mat.get("code") else None,
                    name=str(mat.get("name") or "Material"),
                    quantity=float(mat.get("quantity") or 0.0),
                    serial_number=str(mat.get("serial_number")) if mat.get("serial_number") else None,
                    notes=str(mat.get("notes")) if mat.get("notes") else None,
                    occur_protocol=oc.protocol,
                    applied_at=str(mat.get("applied_at")) if mat.get("applied_at") else None,
                )
            )

    occurs_out = [
        TicketsFieldOccurRead(
            id=oc.id,
            workspace_id=oc.workspace_id,
            protocol=oc.protocol,
            access_code=oc.access_code,
            ticket_id=oc.ticket_id,
            ticket_protocol=ticket.protocol,
            title=oc.title,
            description=oc.description,
            stage=oc.stage,
            priority=oc.priority,
            technician_person_id=oc.technician_person_id,
            technician_name=person_map.get(oc.technician_person_id) if oc.technician_person_id else None,
            depot_id=oc.depot_id,
            depot_name=depot_map.get(oc.depot_id) if oc.depot_id else None,
            segment_id=oc.segment_id,
            segment_name=occ_seg_map.get(oc.segment_id) if oc.segment_id else None,
            city=oc.city,
            state=oc.state,
            address=oc.address,
            is_fast_dispatch=oc.is_fast_dispatch,
            mobilized_at=oc.mobilized_at,
            displaced_at=oc.displaced_at,
            arrived_at=oc.arrived_at,
            closed_at=oc.closed_at,
            cancel_reason=oc.cancel_reason,
            applied_materials=oc.applied_materials or [],
            worker_allocations=oc.worker_allocations or [],
            rfo_summary=oc.rfo_summary,
            legacy_id=oc.legacy_id,
            legacy_uuid=oc.legacy_uuid,
            timeline=timeline_by_occur.get(oc.id, []),
            created_at=oc.created_at,
            updated_at=oc.updated_at,
        )
        for oc in occurs
    ]

    tasks_out = (
        []
        if redact_public
        else [
            TicketsBackofficeTaskRead(
                id=tk.id,
                workspace_id=tk.workspace_id,
                protocol=tk.protocol,
                ticket_id=tk.ticket_id,
                ticket_protocol=ticket.protocol,
                template_id=tk.template_id,
                template_title=tpl_map.get(tk.template_id) if tk.template_id else None,
                title=tk.title,
                description=tk.description,
                prompt_text=tk.prompt_text,
                status=tk.status,
                priority=tk.priority,
                assigned_person_id=tk.assigned_person_id,
                assigned_name=person_map.get(tk.assigned_person_id) if tk.assigned_person_id else None,
                requester_person_id=tk.requester_person_id,
                requester_name=person_map.get(tk.requester_person_id) if tk.requester_person_id else None,
                due_date=tk.due_date,
                completed_at=tk.completed_at,
                notes=tk.notes,
                legacy_id=tk.legacy_id,
                legacy_uuid=tk.legacy_uuid,
                timeline=timeline_by_task.get(tk.id, []),
                created_at=tk.created_at,
                updated_at=tk.updated_at,
            )
            for tk in tasks
        ]
    )

    ticket_out = TicketsItemRead(
        id=ticket.id,
        workspace_id=ticket.workspace_id,
        protocol=ticket.protocol,
        access_code=ticket.access_code,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        priority=ticket.priority,
        segment_id=ticket.segment_id,
        segment_name=seg_name,
        channel_id=ticket.channel_id,
        channel_name=ch_name,
        customer_person_id=ticket.customer_person_id,
        customer_name=person_map.get(ticket.customer_person_id) if ticket.customer_person_id else None,
        requester_person_id=ticket.requester_person_id,
        requester_name=person_map.get(ticket.requester_person_id) if ticket.requester_person_id else None,
        assigned_person_id=ticket.assigned_person_id,
        assigned_name=person_map.get(ticket.assigned_person_id) if ticket.assigned_person_id else None,
        pop_a_point_id=ticket.pop_a_point_id,
        pop_a_point_name=point_map.get(ticket.pop_a_point_id) if ticket.pop_a_point_id else None,
        pop_b_point_id=ticket.pop_b_point_id,
        pop_b_point_name=point_map.get(ticket.pop_b_point_id) if ticket.pop_b_point_id else None,
        city=ticket.city,
        state=ticket.state,
        address=ticket.address,
        gps_lat=ticket.gps_lat,
        gps_lng=ticket.gps_lng,
        facility_type=ticket.facility_type,
        equipment_label=ticket.equipment_label,
        interface_label=ticket.interface_label,
        rfo_reason=ticket.rfo_reason,
        rfo_cause=ticket.rfo_cause,
        rfo_tasks=ticket.rfo_tasks,
        rfo_date_start=ticket.rfo_date_start,
        rfo_date_end=ticket.rfo_date_end,
        rfo_date_validated=ticket.rfo_date_validated,
        closing_description=ticket.closing_description,
        external_protocols=ticket.external_protocols or {},
        sla_due_at=ticket.sla_due_at,
        closed_at=ticket.closed_at,
        created_by_name=ticket.created_by_name,
        notes=None if redact_public else ticket.notes,
        legacy_id=ticket.legacy_id,
        legacy_uuid=ticket.legacy_uuid,
        occurs_count=len(occurs_out),
        tasks_count=len(tasks_out),
        applied_services_count=len(applied_services_out),
        applied_services_total_company=total_company,
        applied_services_total_worker=total_worker,
        attachments_count=len(link_rows),
        timeline=ticket_timeline,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )

    return TicketsRdoReportResponse(
        ticket=ticket_out,
        occurs=occurs_out,
        tasks=tasks_out,
        timeline=timeline_reads,
        applied_services=applied_services_out,
        materials=materials_out,
        attachments=attachments_out,
        total_company_services=total_company,
        total_worker_services=total_worker,
        is_public_view=not include_internal,
        generated_at=_utcnow(),
    )


async def get_ticket_rdo_report(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    *,
    include_internal: bool = True,
) -> TicketsRdoReportResponse:
    ticket = await _require_ticket_in_workspace(db, workspace_id, ticket_id)
    return await _build_rdo_report_for_ticket(db, ticket, include_internal=include_internal)


async def get_public_ticket_rdo_by_access_code(
    db: AsyncSession,
    access_code: str,
) -> TicketsRdoReportResponse:
    clean_code = access_code.strip()
    if not clean_code:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RDO não encontrado.",
        )
    ticket = (
        await db.execute(
            select(TicketsItem)
            .where(TicketsItem.access_code == clean_code)
            .order_by(TicketsItem.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RDO não encontrado para o código de acesso informado.",
        )
    return await _build_rdo_report_for_ticket(db, ticket, include_internal=False)


async def get_public_rdo_attachment_file(
    db: AsyncSession,
    access_code: str,
    file_id: uuid.UUID,
) -> StoredFile:
    """Resolve um arquivo do Cofre vinculado publicamente a um RDO via `access_code`."""
    clean_code = access_code.strip()
    if not clean_code:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RDO não encontrado.",
        )
    ticket = (
        await db.execute(
            select(TicketsItem)
            .where(TicketsItem.access_code == clean_code)
            .order_by(TicketsItem.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RDO não encontrado para o código de acesso informado.",
        )

    sf = await db.get(StoredFile, file_id)
    if not sf or sf.workspace_id != ticket.workspace_id or sf.is_trashed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anexo não encontrado para este RDO.",
        )

    linked_row = (
        await db.execute(
            select(StorageFileModuleLink.id)
            .where(
                StorageFileModuleLink.workspace_id == ticket.workspace_id,
                StorageFileModuleLink.module_key == "tickets",
                StorageFileModuleLink.context_id == str(ticket.id),
                StorageFileModuleLink.file_id == sf.id,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if linked_row is not None:
        return sf

    occur_ids = list(
        (
            await db.execute(
                select(TicketsFieldOccur.id).where(
                    TicketsFieldOccur.workspace_id == ticket.workspace_id,
                    TicketsFieldOccur.ticket_id == ticket.id,
                )
            )
        ).scalars().all()
    )
    task_ids = list(
        (
            await db.execute(
                select(TicketsBackofficeTask.id).where(
                    TicketsBackofficeTask.workspace_id == ticket.workspace_id,
                    TicketsBackofficeTask.ticket_id == ticket.id,
                )
            )
        ).scalars().all()
    )
    tl_conds = [TicketsTimelineEvent.ticket_id == ticket.id]
    if occur_ids:
        tl_conds.append(TicketsTimelineEvent.field_occur_id.in_(occur_ids))
    if task_ids:
        tl_conds.append(TicketsTimelineEvent.task_id.in_(task_ids))

    public_events = (
        await db.execute(
            select(TicketsTimelineEvent).where(
                TicketsTimelineEvent.workspace_id == ticket.workspace_id,
                TicketsTimelineEvent.is_internal.is_(False),
                or_(*tl_conds),
            )
        )
    ).scalars().all()
    for ev in public_events:
        raw_atts = (ev.metadata_json or {}).get("attachments")
        if not isinstance(raw_atts, list):
            continue
        for item in raw_atts:
            if isinstance(item, dict) and _extract_stored_file_uuid(item) == sf.id:
                return sf

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Anexo não encontrado para este RDO.",
    )
