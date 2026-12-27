"""Serviços de domínio para Solicitações (Issues — SOL-XXXX) (ADR-0025)."""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException
from src.slices.dev_tasks.models import (
    DEFAULT_SOLICITATION_LABELS,
    DevSolicitation,
    DevSolicitationAuthorType,
    DevSolicitationLabel,
    DevSolicitationLabelLink,
    DevSolicitationMessage,
    DevSolicitationStatus,
    DevSolicitationTaskLink,
    DevTask,
    DevTaskStatus,
    format_solicitation_code,
    normalize_solicitation_code,
)
from src.slices.dev_tasks.schemas import DevTaskCreate
from src.slices.dev_tasks.solicitations_schemas import (
    SolicitationConvertToTaskRequest,
    SolicitationCreate,
    SolicitationDetailResponse,
    SolicitationLabelCreate,
    SolicitationLabelResponse,
    SolicitationLinkedTaskSummary,
    SolicitationListResponse,
    SolicitationMessageCreate,
    SolicitationMessageResponse,
    SolicitationResponse,
    SolicitationStatusCountsResponse,
    SolicitationUpdate,
)


def _slugify_label(name: str) -> str:
    nfkd = unicodedata.normalize("NFKD", name.strip().lower())
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    return slug or "label"


async def ensure_default_solicitation_labels(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[DevSolicitationLabel]:
    stmt = (
        select(DevSolicitationLabel)
        .where(DevSolicitationLabel.workspace_id == workspace_id)
        .order_by(DevSolicitationLabel.name.asc())
    )
    existing = list((await session.execute(stmt)).scalars().all())
    if existing:
        return existing

    created: list[DevSolicitationLabel] = []
    for name, slug, color in DEFAULT_SOLICITATION_LABELS:
        lbl = DevSolicitationLabel(
            workspace_id=workspace_id,
            name=name,
            slug=slug,
            color=color,
        )
        session.add(lbl)
        created.append(lbl)
    await session.flush()
    return sorted(created, key=lambda item: item.name.lower())


async def create_solicitation_label(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: SolicitationLabelCreate,
) -> DevSolicitationLabel:
    await ensure_default_solicitation_labels(session, workspace_id)
    slug = _slugify_label(req.name)
    existing = (
        await session.execute(
            select(DevSolicitationLabel).where(
                DevSolicitationLabel.workspace_id == workspace_id,
                DevSolicitationLabel.slug == slug,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppException(message=f"Já existe uma etiqueta com o identificador '{slug}'.", status_code=409)

    label = DevSolicitationLabel(
        workspace_id=workspace_id,
        name=req.name.strip(),
        slug=slug,
        color=req.color.strip() or "#228be6",
    )
    session.add(label)
    await session.flush()
    await session.refresh(label)
    return label


async def _resolve_project_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
) -> Any:
    from src.slices.projects.models import Project

    proj = (
        await session.execute(
            select(Project).where(
                Project.workspace_id == workspace_id,
                Project.id == project_id,
            )
        )
    ).scalar_one_or_none()
    if proj is None:
        raise AppException(message="Projeto informado não encontrado neste workspace.", status_code=404)
    return proj


async def resolve_solicitation_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: uuid.UUID | str,
) -> DevSolicitation:
    if isinstance(ref, uuid.UUID):
        stmt = select(DevSolicitation).where(
            DevSolicitation.workspace_id == workspace_id,
            DevSolicitation.id == ref,
        )
    else:
        raw = str(ref).strip()
        parsed_uuid: uuid.UUID | None = None
        try:
            parsed_uuid = uuid.UUID(raw)
        except ValueError:
            parsed_uuid = None
        if parsed_uuid is not None:
            stmt = select(DevSolicitation).where(
                DevSolicitation.workspace_id == workspace_id,
                DevSolicitation.id == parsed_uuid,
            )
        else:
            norm = normalize_solicitation_code(raw)
            if not norm:
                raise AppException(message=f"Referência de solicitação inválida: '{ref}'.", status_code=404)
            stmt = select(DevSolicitation).where(
                DevSolicitation.workspace_id == workspace_id,
                DevSolicitation.code == norm,
            )
    sol = (await session.execute(stmt)).scalar_one_or_none()
    if sol is None:
        raise AppException(message=f"Solicitação '{ref}' não encontrada.", status_code=404)
    return sol


async def _resolve_label_ids(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    label_ids: Sequence[uuid.UUID] | None,
    label_slugs: Sequence[str] | None,
) -> list[uuid.UUID]:
    all_labels = await ensure_default_solicitation_labels(session, workspace_id)
    by_id = {lbl.id: lbl.id for lbl in all_labels}
    by_slug = {lbl.slug: lbl.id for lbl in all_labels}
    resolved: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for lid in label_ids or []:
        if lid in by_id and lid not in seen:
            seen.add(lid)
            resolved.append(lid)
    for raw_slug in label_slugs or []:
        slug = _slugify_label(raw_slug)
        found_id = by_slug.get(slug)
        if found_id is not None and found_id not in seen:
            seen.add(found_id)
            resolved.append(found_id)
    return resolved


async def _sync_labels(
    session: AsyncSession,
    solicitation_id: uuid.UUID,
    label_ids: Sequence[uuid.UUID],
) -> None:
    existing_links = list(
        (
            await session.execute(
                select(DevSolicitationLabelLink).where(
                    DevSolicitationLabelLink.solicitation_id == solicitation_id
                )
            )
        )
        .scalars()
        .all()
    )
    desired = set(label_ids)
    current = {link.label_id for link in existing_links}
    for link in existing_links:
        if link.label_id not in desired:
            await session.delete(link)
    for lid in desired - current:
        session.add(DevSolicitationLabelLink(solicitation_id=solicitation_id, label_id=lid))
    await session.flush()


async def _hydrate_solicitations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    solicitations: Sequence[DevSolicitation],
    include_messages: bool = False,
) -> list[SolicitationResponse | SolicitationDetailResponse]:
    if not solicitations:
        return []

    sol_ids = [s.id for s in solicitations]
    project_ids = list({s.project_id for s in solicitations})

    # Projetos
    from src.slices.projects.models import Project

    proj_rows = (
        await session.execute(
            select(Project.id, Project.name, Project.slug, Project.domain).where(
                Project.workspace_id == workspace_id,
                Project.id.in_(project_ids),
            )
        )
    ).all()
    proj_map = {row[0]: (row[1], row[2], row[3]) for row in proj_rows}

    # Etiquetas
    label_rows = (
        await session.execute(
            select(DevSolicitationLabelLink.solicitation_id, DevSolicitationLabel)
            .join(DevSolicitationLabel, DevSolicitationLabel.id == DevSolicitationLabelLink.label_id)
            .where(DevSolicitationLabelLink.solicitation_id.in_(sol_ids))
            .order_by(DevSolicitationLabel.name.asc())
        )
    ).all()
    labels_by_sol: dict[uuid.UUID, list[SolicitationLabelResponse]] = {sid: [] for sid in sol_ids}
    for sid, lbl in label_rows:
        labels_by_sol[sid].append(SolicitationLabelResponse.model_validate(lbl))

    # Contagem de mensagens
    msg_count_rows = (
        await session.execute(
            select(DevSolicitationMessage.solicitation_id, func.count(DevSolicitationMessage.id))
            .where(DevSolicitationMessage.solicitation_id.in_(sol_ids))
            .group_by(DevSolicitationMessage.solicitation_id)
        )
    ).all()
    msg_counts = {row[0]: int(row[1]) for row in msg_count_rows}

    # Mensagens completas quando detalhe
    messages_by_sol: dict[uuid.UUID, list[SolicitationMessageResponse]] = {sid: [] for sid in sol_ids}
    if include_messages:
        msg_rows = (
            await session.execute(
                select(DevSolicitationMessage)
                .where(DevSolicitationMessage.solicitation_id.in_(sol_ids))
                .order_by(DevSolicitationMessage.created_at.asc())
            )
        ).scalars().all()
        for msg in msg_rows:
            messages_by_sol[msg.solicitation_id].append(SolicitationMessageResponse.model_validate(msg))

    # Tarefas vinculadas
    task_rows = (
        await session.execute(
            select(DevSolicitationTaskLink.solicitation_id, DevTask)
            .join(DevTask, DevTask.id == DevSolicitationTaskLink.dev_task_id)
            .where(DevSolicitationTaskLink.solicitation_id.in_(sol_ids))
            .order_by(DevTask.created_at.asc())
        )
    ).all()
    tasks_by_sol: dict[uuid.UUID, list[SolicitationLinkedTaskSummary]] = {sid: [] for sid in sol_ids}
    for sid, task in task_rows:
        tasks_by_sol[sid].append(
            SolicitationLinkedTaskSummary(
                id=task.id,
                code=task.code,
                title=task.title,
                status=task.status,
                execution_mode=task.execution_mode,
                priority=task.priority,
                task_type=task.task_type,
                slice_name=task.slice_name,
                created_at=task.created_at,
            )
        )

    results: list[SolicitationResponse | SolicitationDetailResponse] = []
    for sol in solicitations:
        pname, pslug, pdomain = proj_map.get(sol.project_id, (None, None, None))
        linked = tasks_by_sol.get(sol.id, [])
        sol_labels = labels_by_sol.get(sol.id, [])
        sol_msg_count = msg_counts.get(sol.id, 0)
        if include_messages:
            results.append(
                SolicitationDetailResponse(
                    id=sol.id,
                    workspace_id=sol.workspace_id,
                    project_id=sol.project_id,
                    project_name=pname,
                    project_slug=pslug,
                    project_domain=pdomain,
                    sequence_number=sol.sequence_number,
                    code=sol.code,
                    title=sol.title,
                    body=sol.body,
                    status=sol.status,
                    attachments=list(sol.attachments or []),
                    created_by_id=sol.created_by_id,
                    created_by_name=sol.created_by_name,
                    closed_at=sol.closed_at,
                    created_at=sol.created_at,
                    updated_at=sol.updated_at,
                    labels=sol_labels,
                    messages_count=sol_msg_count,
                    linked_tasks_count=len(linked),
                    linked_tasks=linked,
                    messages=messages_by_sol.get(sol.id, []),
                )
            )
        else:
            results.append(
                SolicitationResponse(
                    id=sol.id,
                    workspace_id=sol.workspace_id,
                    project_id=sol.project_id,
                    project_name=pname,
                    project_slug=pslug,
                    project_domain=pdomain,
                    sequence_number=sol.sequence_number,
                    code=sol.code,
                    title=sol.title,
                    body=sol.body,
                    status=sol.status,
                    attachments=list(sol.attachments or []),
                    created_by_id=sol.created_by_id,
                    created_by_name=sol.created_by_name,
                    closed_at=sol.closed_at,
                    created_at=sol.created_at,
                    updated_at=sol.updated_at,
                    labels=sol_labels,
                    messages_count=sol_msg_count,
                    linked_tasks_count=len(linked),
                    linked_tasks=linked,
                )
            )
    return results


async def create_solicitation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: SolicitationCreate,
    created_by_id: uuid.UUID | None = None,
    created_by_name: str | None = None,
) -> SolicitationDetailResponse:
    await _resolve_project_or_404(session, workspace_id, req.project_id)
    label_ids = await _resolve_label_ids(session, workspace_id, req.label_ids, req.label_slugs)

    max_seq = (
        await session.execute(
            select(func.coalesce(func.max(DevSolicitation.sequence_number), 0)).where(
                DevSolicitation.workspace_id == workspace_id
            )
        )
    ).scalar_one()
    next_seq = int(max_seq or 0) + 1
    code = format_solicitation_code(next_seq)

    sol = DevSolicitation(
        workspace_id=workspace_id,
        project_id=req.project_id,
        sequence_number=next_seq,
        code=code,
        title=req.title.strip(),
        body=req.body.strip() if req.body and req.body.strip() else None,
        status=DevSolicitationStatus.ABERTA.value,
        attachments=[att.model_dump(mode="json") for att in req.attachments],
        created_by_id=created_by_id,
        created_by_name=(req.created_by_name or created_by_name or "Operador").strip(),
    )
    session.add(sol)
    await session.flush()

    if label_ids:
        await _sync_labels(session, sol.id, label_ids)

    await session.refresh(sol)
    hydrated = await _hydrate_solicitations(session, workspace_id, [sol], include_messages=True)
    return hydrated[0]  # type: ignore[return-value]


async def list_solicitations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    status_filter: str | None = None,
    project_id: uuid.UUID | None = None,
    label_slug: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> SolicitationListResponse:
    base_stmt = select(DevSolicitation).where(DevSolicitation.workspace_id == workspace_id)
    if status_filter and status_filter != "todas":
        base_stmt = base_stmt.where(DevSolicitation.status == status_filter)
    if project_id is not None:
        base_stmt = base_stmt.where(DevSolicitation.project_id == project_id)
    if label_slug:
        slug_clean = _slugify_label(label_slug)
        base_stmt = base_stmt.where(
            DevSolicitation.id.in_(
                select(DevSolicitationLabelLink.solicitation_id)
                .join(DevSolicitationLabel, DevSolicitationLabel.id == DevSolicitationLabelLink.label_id)
                .where(
                    DevSolicitationLabel.workspace_id == workspace_id,
                    DevSolicitationLabel.slug == slug_clean,
                )
            )
        )
    if search and search.strip():
        like = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                DevSolicitation.code.ilike(like),
                DevSolicitation.title.ilike(like),
                DevSolicitation.body.ilike(like),
            )
        )

    total = int(
        (await session.execute(select(func.count()).select_from(base_stmt.subquery()))).scalar_one() or 0
    )
    rows = list(
        (
            await session.execute(
                base_stmt.order_by(DevSolicitation.created_at.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )
    items = await _hydrate_solicitations(session, workspace_id, rows, include_messages=False)
    return SolicitationListResponse(items=items, total=total)


async def get_solicitation_detail(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: uuid.UUID | str,
) -> SolicitationDetailResponse:
    sol = await resolve_solicitation_by_ref(session, workspace_id, ref)
    hydrated = await _hydrate_solicitations(session, workspace_id, [sol], include_messages=True)
    return hydrated[0]  # type: ignore[return-value]


async def get_solicitation_status_counts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
) -> SolicitationStatusCountsResponse:
    stmt = (
        select(DevSolicitation.status, func.count(DevSolicitation.id))
        .where(DevSolicitation.workspace_id == workspace_id)
        .group_by(DevSolicitation.status)
    )
    if project_id is not None:
        stmt = stmt.where(DevSolicitation.project_id == project_id)
    rows = (await session.execute(stmt)).all()
    counts = {row[0]: int(row[1]) for row in rows}
    return SolicitationStatusCountsResponse(
        total=sum(counts.values()),
        aberta=counts.get(DevSolicitationStatus.ABERTA.value, 0),
        em_discussao=counts.get(DevSolicitationStatus.EM_DISCUSSAO.value, 0),
        convertida=counts.get(DevSolicitationStatus.CONVERTIDA.value, 0),
        fechada=counts.get(DevSolicitationStatus.FECHADA.value, 0),
    )


async def update_solicitation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: uuid.UUID | str,
    req: SolicitationUpdate,
    actor_name: str = "Operador",
) -> SolicitationDetailResponse:
    sol = await resolve_solicitation_by_ref(session, workspace_id, ref)
    if req.project_id is not None and req.project_id != sol.project_id:
        await _resolve_project_or_404(session, workspace_id, req.project_id)
        sol.project_id = req.project_id
    if req.title is not None:
        sol.title = req.title.strip()
    if req.body is not None:
        sol.body = req.body.strip() or None
    if req.attachments is not None:
        sol.attachments = [att.model_dump(mode="json") for att in req.attachments]
    if req.status is not None and req.status.value != sol.status:
        old_status = sol.status
        sol.status = req.status.value
        sol.closed_at = datetime.now(UTC) if sol.status == DevSolicitationStatus.FECHADA.value else None
        session.add(
            DevSolicitationMessage(
                workspace_id=workspace_id,
                solicitation_id=sol.id,
                author_type=DevSolicitationAuthorType.SYSTEM.value,
                author_name=actor_name,
                event_type="status_changed",
                content=f"Status alterado de **{old_status}** para **{sol.status}**.",
                attachments=[],
            )
        )
    if req.label_ids is not None or req.label_slugs is not None:
        resolved_labels = await _resolve_label_ids(session, workspace_id, req.label_ids, req.label_slugs)
        await _sync_labels(session, sol.id, resolved_labels)

    sol.updated_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(sol)
    hydrated = await _hydrate_solicitations(session, workspace_id, [sol], include_messages=True)
    return hydrated[0]  # type: ignore[return-value]


async def add_solicitation_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: uuid.UUID | str,
    req: SolicitationMessageCreate,
    user_id: uuid.UUID | None = None,
    default_author_name: str = "Operador",
) -> SolicitationMessageResponse:
    sol = await resolve_solicitation_by_ref(session, workspace_id, ref)
    author_name = (req.author_name or default_author_name or "Operador").strip()
    msg = DevSolicitationMessage(
        workspace_id=workspace_id,
        solicitation_id=sol.id,
        author_type=req.author_type.value,
        author_name=author_name,
        user_id=user_id if req.author_type == DevSolicitationAuthorType.HUMAN else None,
        assistant_id=req.assistant_id,
        event_type=None,
        content=req.content.strip(),
        attachments=[att.model_dump(mode="json") for att in req.attachments],
    )
    session.add(msg)

    # Ao iniciar diálogo em uma solicitação ainda 'aberta', promove naturalmente para 'em_discussao'
    if sol.status == DevSolicitationStatus.ABERTA.value:
        sol.status = DevSolicitationStatus.EM_DISCUSSAO.value
    sol.updated_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(msg)
    return SolicitationMessageResponse.model_validate(msg)


async def link_task_to_solicitations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task: DevTask,
    solicitation_refs: Sequence[uuid.UUID | str],
    actor_name: str = "Operador",
) -> list[str]:
    linked_codes: list[str] = []
    for ref in solicitation_refs:
        sol = await resolve_solicitation_by_ref(session, workspace_id, ref)
        existing = (
            await session.execute(
                select(DevSolicitationTaskLink).where(
                    DevSolicitationTaskLink.solicitation_id == sol.id,
                    DevSolicitationTaskLink.dev_task_id == task.id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                DevSolicitationTaskLink(
                    workspace_id=workspace_id,
                    solicitation_id=sol.id,
                    dev_task_id=task.id,
                )
            )
            mode_label = "Via Expressa" if task.execution_mode == "express" else "Via Completa"
            session.add(
                DevSolicitationMessage(
                    workspace_id=workspace_id,
                    solicitation_id=sol.id,
                    author_type=DevSolicitationAuthorType.SYSTEM.value,
                    author_name=actor_name,
                    event_type="task_linked",
                    content=f"Gerou a tarefa **{task.code}** ({mode_label}) — {task.title}",
                    attachments=[],
                )
            )
            if sol.status in (DevSolicitationStatus.ABERTA.value, DevSolicitationStatus.EM_DISCUSSAO.value):
                sol.status = DevSolicitationStatus.CONVERTIDA.value
            sol.updated_at = datetime.now(UTC)
        linked_codes.append(sol.code)
    await session.flush()
    return linked_codes


async def convert_solicitation_to_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: uuid.UUID | str,
    req: SolicitationConvertToTaskRequest,
    created_by_id: uuid.UUID | None = None,
    actor_name: str = "Operador",
) -> DevTask:
    from src.slices.dev_tasks.service import create_dev_task

    sol = await resolve_solicitation_by_ref(session, workspace_id, ref)
    proj = await _resolve_project_or_404(session, workspace_id, sol.project_id)

    task_title = (req.title or sol.title).strip()[:200]
    task_instruction = (
        req.instruction.strip()
        if req.instruction and req.instruction.strip()
        else f"Origem: {sol.code}\n\n{sol.body or sol.title}"
    )

    resolved_verify_cmd = (
        req.verification_command.strip()
        if req.verification_command and req.verification_command.strip()
        else (
            "npm run typecheck && npm run lint && npm test && npm run build"
            if proj.domain and proj.domain != settings.default_domain
            else "./tools/sf-cli/target/release/sf audit-design && python3 tools/scripts/verify.py"
        )
    )

    create_req = DevTaskCreate(
        title=task_title,
        instruction=task_instruction,
        slice_name=req.slice_name,
        project_id=sol.project_id,
        domain_target=proj.domain or settings.default_domain,
        task_type=req.task_type,
        priority=req.priority,
        execution_mode=req.execution_mode,
        target_files=req.target_files,
        verification_command=resolved_verify_cmd,
        initial_status=DevTaskStatus.NEW.value,
        solicitation_refs=[sol.code],
    )
    task = await create_dev_task(
        session=session,
        workspace_id=workspace_id,
        req=create_req,
        created_by_id=created_by_id,
    )
    # Garante evento na thread com o ator correto
    await link_task_to_solicitations(session, workspace_id, task, [sol.id], actor_name=actor_name)
    return task


async def sync_solicitations_on_task_completed(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task: DevTask,
    actor_name: str = "Sistema",
) -> list[str]:
    """Fecha automaticamente Solicitações vinculadas quando 100% de suas Tarefas concluírem."""
    sol_ids = list(
        (
            await session.execute(
                select(DevSolicitationTaskLink.solicitation_id).where(
                    DevSolicitationTaskLink.workspace_id == workspace_id,
                    DevSolicitationTaskLink.dev_task_id == task.id,
                )
            )
        )
        .scalars()
        .all()
    )
    if not sol_ids:
        return []

    closed_codes: list[str] = []
    for sid in sol_ids:
        sol = (
            await session.execute(
                select(DevSolicitation).where(
                    DevSolicitation.workspace_id == workspace_id,
                    DevSolicitation.id == sid,
                )
            )
        ).scalar_one_or_none()
        if sol is None or sol.status == DevSolicitationStatus.FECHADA.value:
            continue

        linked_statuses = list(
            (
                await session.execute(
                    select(DevTask.status)
                    .join(DevSolicitationTaskLink, DevSolicitationTaskLink.dev_task_id == DevTask.id)
                    .where(DevSolicitationTaskLink.solicitation_id == sid)
                )
            )
            .scalars()
            .all()
        )
        if linked_statuses and all(st == DevTaskStatus.COMPLETED.value for st in linked_statuses):
            sol.status = DevSolicitationStatus.FECHADA.value
            sol.closed_at = datetime.now(UTC)
            sol.updated_at = datetime.now(UTC)
            session.add(
                DevSolicitationMessage(
                    workspace_id=workspace_id,
                    solicitation_id=sol.id,
                    author_type=DevSolicitationAuthorType.SYSTEM.value,
                    author_name=actor_name,
                    event_type="auto_closed",
                    content=f"Fechada automaticamente com a conclusão da tarefa **{task.code}**.",
                    attachments=[],
                )
            )
            closed_codes.append(sol.code)
    if closed_codes:
        await session.flush()
    return closed_codes
