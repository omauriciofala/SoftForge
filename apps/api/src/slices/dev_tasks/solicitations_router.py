"""Rotas REST de Solicitações (Issues — SOL-XXXX) integradas à slice dev_tasks (ADR-0025)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.dev_tasks.schemas import DevTaskResponse
from src.slices.dev_tasks.solicitations_schemas import (
    SolicitationConvertToTaskRequest,
    SolicitationCreate,
    SolicitationDetailResponse,
    SolicitationLabelCreate,
    SolicitationLabelResponse,
    SolicitationListResponse,
    SolicitationMessageCreate,
    SolicitationMessageResponse,
    SolicitationStatusCountsResponse,
    SolicitationUpdate,
)
from src.slices.dev_tasks.solicitations_service import (
    add_solicitation_message,
    convert_solicitation_to_task,
    create_solicitation,
    create_solicitation_label,
    ensure_default_solicitation_labels,
    get_solicitation_detail,
    get_solicitation_status_counts,
    list_solicitations,
    update_solicitation,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

solicitations_router = APIRouter(
    prefix="/workspaces/{workspace_id}/solicitations",
    tags=["Solicitações (Issues)"],
)


@solicitations_router.get("/labels", response_model=list[SolicitationLabelResponse])
async def list_labels(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[SolicitationLabelResponse]:
    _ = membership
    labels = await ensure_default_solicitation_labels(session, workspace_id)
    return [SolicitationLabelResponse.model_validate(item) for item in labels]


@solicitations_router.post("/labels", response_model=SolicitationLabelResponse, status_code=status.HTTP_201_CREATED)
async def create_label(
    workspace_id: uuid.UUID,
    req: SolicitationLabelCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SolicitationLabelResponse:
    _ = membership
    label = await create_solicitation_label(session, workspace_id, req)
    return SolicitationLabelResponse.model_validate(label)


@solicitations_router.get("/counts", response_model=SolicitationStatusCountsResponse)
async def status_counts(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    project_id: uuid.UUID | None = Query(default=None),
) -> SolicitationStatusCountsResponse:
    _ = membership
    return await get_solicitation_status_counts(session, workspace_id, project_id=project_id)


@solicitations_router.get("", response_model=SolicitationListResponse)
async def list_all(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    project_id: uuid.UUID | None = Query(default=None),
    label: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> SolicitationListResponse:
    _ = membership
    return await list_solicitations(
        session=session,
        workspace_id=workspace_id,
        status_filter=status_filter,
        project_id=project_id,
        label_slug=label,
        search=search,
        limit=limit,
        offset=offset,
    )


@solicitations_router.post("", response_model=SolicitationDetailResponse, status_code=status.HTTP_201_CREATED)
async def create(
    workspace_id: uuid.UUID,
    req: SolicitationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> SolicitationDetailResponse:
    _ = membership
    sol = await create_solicitation(
        session=session,
        workspace_id=workspace_id,
        req=req,
        created_by_id=current_user.id,
        created_by_name=current_user.full_name or current_user.email,
    )
    await log_audit_event(
        action="solicitation.created",
        resource_type="dev_solicitation",
        resource_id=str(sol.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return sol


@solicitations_router.get("/{ref}", response_model=SolicitationDetailResponse)
async def get_one(
    workspace_id: uuid.UUID,
    ref: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SolicitationDetailResponse:
    _ = membership
    return await get_solicitation_detail(session, workspace_id, ref)


@solicitations_router.patch("/{ref}", response_model=SolicitationDetailResponse)
async def update(
    workspace_id: uuid.UUID,
    ref: str,
    req: SolicitationUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SolicitationDetailResponse:
    _ = membership
    return await update_solicitation(
        session=session,
        workspace_id=workspace_id,
        ref=ref,
        req=req,
        actor_name=current_user.full_name or current_user.email,
    )


@solicitations_router.post("/{ref}/messages", response_model=SolicitationMessageResponse, status_code=status.HTTP_201_CREATED)
async def post_message(
    workspace_id: uuid.UUID,
    ref: str,
    req: SolicitationMessageCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SolicitationMessageResponse:
    _ = membership
    return await add_solicitation_message(
        session=session,
        workspace_id=workspace_id,
        ref=ref,
        req=req,
        user_id=current_user.id,
        default_author_name=current_user.full_name or current_user.email,
    )


@solicitations_router.post("/{ref}/convert-to-task", response_model=DevTaskResponse, status_code=status.HTTP_201_CREATED)
async def convert_to_task(
    workspace_id: uuid.UUID,
    ref: str,
    req: SolicitationConvertToTaskRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> DevTaskResponse:
    _ = membership
    task = await convert_solicitation_to_task(
        session=session,
        workspace_id=workspace_id,
        ref=ref,
        req=req,
        created_by_id=current_user.id,
        actor_name=current_user.full_name or current_user.email,
    )
    await log_audit_event(
        action="solicitation.converted_to_task",
        resource_type="dev_task",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return DevTaskResponse.model_validate(task)
