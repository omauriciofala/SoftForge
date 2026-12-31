import posixpath
import re
import unicodedata
import uuid
from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.projects.models import Project, ProjectStatus
from src.slices.projects.schemas import (
    PaginatedProjectsResponse,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
)

_OPEN_DEV_TASK_STATUSES = frozenset(
    {"draft", "new", "interview", "planned", "todo", "in_progress", "review", "homologation", "blocked", "failed"}
)


def _require_person_for_execution_host() -> None:
    if get_current_api_key() is not None:
        raise ForbiddenException(message="Só uma pessoa logada pode mudar o servidor de execução do projeto.")


def slugify_project_name(raw: str) -> str:
    text = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "projeto")[:90]


def _normalize_optional_path(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    return posixpath.normpath(cleaned)


async def _ensure_unique_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    raw_slug: str | None,
    fallback_name: str,
    *,
    explicit: bool,
    exclude_project_id: uuid.UUID | None = None,
) -> str:
    base = slugify_project_name(raw_slug if raw_slug else fallback_name)
    stmt = select(Project.id, Project.slug).where(Project.workspace_id == workspace_id)
    if exclude_project_id is not None:
        stmt = stmt.where(Project.id != exclude_project_id)
    existing_slugs = {
        str(row[1]).strip().lower()
        for row in (await session.execute(stmt)).all()
        if row[1]
    }
    if explicit and base in existing_slugs:
        raise AppException(
            message=f"Já existe outro projeto com o slug '{base}' neste workspace.",
            status_code=409,
        )
    candidate = base
    suffix = 2
    while candidate in existing_slugs:
        tag = f"-{suffix}"
        candidate = f"{base[: 100 - len(tag)]}{tag}"
        suffix += 1
    return candidate


async def resolve_project_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: str | uuid.UUID,
) -> Project | None:
    """Resolve projeto no workspace por UUID, slug ou domínio (case-insensitive)."""
    if isinstance(ref, uuid.UUID):
        res = await session.execute(
            select(Project).where(Project.workspace_id == workspace_id, Project.id == ref)
        )
        return res.scalar_one_or_none()

    cleaned = str(ref or "").strip()
    if not cleaned:
        return None

    try:
        parsed = uuid.UUID(cleaned)
        res = await session.execute(
            select(Project).where(Project.workspace_id == workspace_id, Project.id == parsed)
        )
        found = res.scalar_one_or_none()
        if found is not None:
            return found
    except ValueError:
        pass

    norm = cleaned.lower()
    slug_res = await session.execute(
        select(Project)
        .where(
            Project.workspace_id == workspace_id,
            or_(func.lower(Project.slug) == norm, func.lower(Project.domain) == norm),
        )
        .order_by(Project.is_archived.asc(), Project.created_at.asc())
    )
    return slug_res.scalars().first()


async def _aggregate_dev_tasks_stats(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    projects: Sequence[Project],
) -> dict[uuid.UUID, tuple[int, int, dict[str, int]]]:
    """Agrega contagem de DevTasks raiz por projeto em uma consulta (evita N+1)."""
    stats: dict[uuid.UUID, tuple[int, int, dict[str, int]]] = {
        p.id: (0, 0, {}) for p in projects
    }
    if not projects:
        return stats

    try:
        from src.slices.dev_tasks.models import DevTask, normalize_dev_task_status
    except ImportError:
        return stats

    project_ids = [p.id for p in projects]
    domain_to_project_ids: dict[str, list[uuid.UUID]] = {}
    for p in projects:
        if p.domain and p.domain.strip():
            domain_to_project_ids.setdefault(p.domain.strip().lower(), []).append(p.id)

    filters: list[Any] = [DevTask.project_id.in_(project_ids)]
    if domain_to_project_ids:
        filters.append(
            (DevTask.project_id.is_(None))
            & (func.lower(DevTask.domain_target).in_(list(domain_to_project_ids.keys())))
        )

    stmt = select(DevTask.project_id, DevTask.domain_target, DevTask.status).where(
        DevTask.workspace_id == workspace_id,
        DevTask.parent_task_id.is_(None),
        or_(*filters),
    )
    rows = (await session.execute(stmt)).all()

    totals: dict[uuid.UUID, int] = {p.id: 0 for p in projects}
    opens: dict[uuid.UUID, int] = {p.id: 0 for p in projects}
    stages: dict[uuid.UUID, dict[str, int]] = {p.id: {} for p in projects}

    for pid, domain_target, raw_status in rows:
        target_pids: list[uuid.UUID] = []
        if pid is not None and pid in totals:
            target_pids = [pid]
        elif pid is None and domain_target:
            target_pids = domain_to_project_ids.get(str(domain_target).strip().lower(), [])

        if not target_pids:
            continue

        try:
            norm_status = normalize_dev_task_status(raw_status) or "planned"
        except ValueError:
            norm_status = str(raw_status or "planned").strip().lower()

        is_open = norm_status in _OPEN_DEV_TASK_STATUSES or str(raw_status).strip().lower() in _OPEN_DEV_TASK_STATUSES
        for target_pid in target_pids:
            totals[target_pid] += 1
            if is_open:
                opens[target_pid] += 1
            stage_map = stages[target_pid]
            stage_map[norm_status] = stage_map.get(norm_status, 0) + 1

    return {pid: (totals[pid], opens[pid], stages[pid]) for pid in totals}


def _to_response(
    proj: Project,
    stats: tuple[int, int, dict[str, int]] | None = None,
) -> ProjectResponse:
    total_tasks, open_tasks, by_stage = stats or (0, 0, {})
    return ProjectResponse(
        id=proj.id,
        workspace_id=proj.workspace_id,
        name=proj.name,
        slug=proj.slug,
        kind=proj.kind,
        status=proj.status,
        description=proj.description,
        domain=proj.domain,
        dev_path=proj.dev_path,
        prod_path=proj.prod_path,
        execution_host=proj.execution_host,
        git_repo_url=proj.git_repo_url,
        stack=proj.stack,
        obsidian_path=proj.obsidian_path,
        is_archived=proj.is_archived,
        created_at=proj.created_at,
        updated_at=proj.updated_at,
        tasks_count=total_tasks,
        dev_tasks_count=total_tasks,
        dev_tasks_open_count=open_tasks,
        dev_tasks_by_stage=by_stage,
    )


async def create_project(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: ProjectCreate,
) -> ProjectResponse:
    slug = await _ensure_unique_slug(
        session,
        workspace_id,
        req.slug,
        req.name,
        explicit=bool(req.slug),
    )
    if req.execution_host:
        _require_person_for_execution_host()
    status_val = req.status
    is_archived = status_val == ProjectStatus.ARCHIVED.value

    project = Project(
        workspace_id=workspace_id,
        name=req.name.strip(),
        slug=slug,
        kind=req.kind,
        status=status_val,
        description=req.description,
        domain=req.domain.lower() if req.domain else None,
        dev_path=_normalize_optional_path(req.dev_path),
        prod_path=_normalize_optional_path(req.prod_path),
        execution_host=req.execution_host,
        git_repo_url=req.git_repo_url,
        stack=req.stack,
        obsidian_path=req.obsidian_path,
        created_by_id=user_id,
        is_archived=is_archived,
    )
    session.add(project)
    await session.flush()

    stats_map = await _aggregate_dev_tasks_stats(session, workspace_id, [project])
    return _to_response(project, stats_map.get(project.id))


async def list_projects(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    search: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    include_archived: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedProjectsResponse:
    conditions: list[Any] = [Project.workspace_id == workspace_id]
    if status:
        conditions.append(Project.status == status)
    elif not include_archived:
        conditions.append(Project.is_archived.is_(False))
        conditions.append(Project.status != ProjectStatus.ARCHIVED.value)

    if kind:
        conditions.append(Project.kind == kind)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Project.name.ilike(pattern),
                Project.slug.ilike(pattern),
                Project.domain.ilike(pattern),
                Project.stack.ilike(pattern),
                Project.description.ilike(pattern),
            )
        )

    count_stmt = select(func.count(Project.id)).where(*conditions)
    total = int((await session.execute(count_stmt)).scalar_one() or 0)

    query_stmt = (
        select(Project)
        .where(*conditions)
        .order_by(Project.is_archived.asc(), Project.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    projects = (await session.execute(query_stmt)).scalars().all()
    stats_map = await _aggregate_dev_tasks_stats(session, workspace_id, projects)
    items = [_to_response(p, stats_map.get(p.id)) for p in projects]
    return PaginatedProjectsResponse(items=items, total=total, limit=limit, offset=offset)


async def get_project(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
) -> ProjectResponse:
    stmt = select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
    proj = (await session.execute(stmt)).scalar_one_or_none()
    if not proj:
        raise NotFoundException(message="Projeto não encontrado neste workspace")

    stats_map = await _aggregate_dev_tasks_stats(session, workspace_id, [proj])
    return _to_response(proj, stats_map.get(proj.id))


async def get_project_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_ref: str | uuid.UUID,
) -> ProjectResponse:
    proj = await resolve_project_by_ref(session, workspace_id, project_ref)
    if not proj:
        raise NotFoundException(message="Projeto não encontrado neste workspace")
    stats_map = await _aggregate_dev_tasks_stats(session, workspace_id, [proj])
    return _to_response(proj, stats_map.get(proj.id))


async def update_project(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | str,
    req: ProjectUpdate,
) -> ProjectResponse:
    proj = await resolve_project_by_ref(session, workspace_id, project_id)
    if not proj:
        raise NotFoundException(message="Projeto não encontrado")

    fields_set = req.model_fields_set
    if req.name is not None:
        proj.name = req.name.strip()

    if "slug" in fields_set and req.slug is not None:
        proj.slug = await _ensure_unique_slug(
            session,
            workspace_id,
            req.slug,
            proj.name,
            explicit=True,
            exclude_project_id=proj.id,
        )

    if req.kind is not None:
        proj.kind = req.kind

    if "status" in fields_set and req.status is not None:
        proj.status = req.status
        proj.is_archived = req.status == ProjectStatus.ARCHIVED.value
    elif "is_archived" in fields_set and req.is_archived is not None:
        proj.is_archived = req.is_archived
        if req.is_archived:
            proj.status = ProjectStatus.ARCHIVED.value
        elif proj.status == ProjectStatus.ARCHIVED.value:
            proj.status = ProjectStatus.ACTIVE.value

    if "description" in fields_set:
        proj.description = req.description
    if "domain" in fields_set:
        proj.domain = req.domain.lower() if req.domain else None
    if "dev_path" in fields_set:
        proj.dev_path = _normalize_optional_path(req.dev_path)
    if "prod_path" in fields_set:
        proj.prod_path = _normalize_optional_path(req.prod_path)
    if "execution_host" in fields_set and req.execution_host != proj.execution_host:
        _require_person_for_execution_host()
        proj.execution_host = req.execution_host
    if "git_repo_url" in fields_set:
        proj.git_repo_url = req.git_repo_url
    if "stack" in fields_set:
        proj.stack = req.stack
    if "obsidian_path" in fields_set:
        proj.obsidian_path = req.obsidian_path

    await session.flush()
    stats_map = await _aggregate_dev_tasks_stats(session, workspace_id, [proj])
    return _to_response(proj, stats_map.get(proj.id))


async def delete_project(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
) -> None:
    # Desanexa DevTasks antes da exclusão para garantir SET NULL em SQLite (testes) e PostgreSQL
    try:
        from src.slices.dev_tasks.models import DevTask

        await session.execute(
            update(DevTask)
            .where(DevTask.workspace_id == workspace_id, DevTask.project_id == project_id)
            .values(project_id=None)
        )
    except ImportError:
        pass

    stmt = delete(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
    result = cast(CursorResult[Any], await session.execute(stmt))
    if result.rowcount == 0:
        raise NotFoundException(message="Projeto não encontrado")
