"""Rotas HTTP da fatia `toolbox` (App ToolBox — Utilitários e Importador Web de E-mails)."""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.toolbox import service
from src.slices.toolbox.schemas import (
    ToolboxConnectionTestResponse,
    ToolboxGoogleOAuthAuthorizeRequest,
    ToolboxGoogleOAuthAuthorizeResponse,
    ToolboxGoogleOAuthConfigRead,
    ToolboxGoogleOAuthConfigUpsert,
    ToolboxImapConnectionCreate,
    ToolboxMailConnectionRead,
    ToolboxMailImportItemRead,
    ToolboxMailImportJobCreate,
    ToolboxMailImportJobRead,
    ToolboxTargetAccountItem,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/toolbox",
    tags=["ToolBox — Utilitários e Migrações"],
)

public_oauth_router = APIRouter(
    prefix="/toolbox",
    tags=["ToolBox — OAuth Callback"],
)

extra_routers = [(settings.API_V1_STR, public_oauth_router)]

_ADMIN_ROLES = require_workspace_role(WorkspaceRole.ADMIN)


@router.get("/oauth/google/config", response_model=ToolboxGoogleOAuthConfigRead)
async def get_google_oauth_config(
    workspace_id: uuid.UUID,
    request: Request,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxGoogleOAuthConfigRead:
    _ = membership
    return await service.get_google_oauth_config(db, workspace_id, request)


@router.put("/oauth/google/config", response_model=ToolboxGoogleOAuthConfigRead)
async def upsert_google_oauth_config(
    workspace_id: uuid.UUID,
    payload: ToolboxGoogleOAuthConfigUpsert,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxGoogleOAuthConfigRead:
    _ = membership
    return await service.upsert_google_oauth_config(
        db, workspace_id, current_user.id, payload, request
    )


@router.post("/oauth/google/authorize", response_model=ToolboxGoogleOAuthAuthorizeResponse)
async def authorize_google_oauth(
    workspace_id: uuid.UUID,
    payload: ToolboxGoogleOAuthAuthorizeRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxGoogleOAuthAuthorizeResponse:
    _ = membership
    return await service.create_google_oauth_authorize(
        db, workspace_id, current_user.id, payload, request
    )


@public_oauth_router.get("/oauth/google/callback")
async def google_oauth_callback(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    return_path, connection_id, err_reason = await service.complete_google_oauth_callback(
        db,
        code=code,
        state=state,
        error=error,
        request=request,
    )
    base_front = settings.FRONTEND_URL.rstrip("/")
    clean_path = return_path if return_path.startswith("/") else "/tools/importar-emails"
    if err_reason:
        qs = urlencode({"oauth": "error", "reason": err_reason})
    else:
        qs = urlencode({"oauth": "connected", "connection_id": str(connection_id)})
    return RedirectResponse(url=f"{base_front}{clean_path}?{qs}", status_code=status.HTTP_302_FOUND)


@router.get("/connections", response_model=list[ToolboxMailConnectionRead])
async def list_connections(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ToolboxMailConnectionRead]:
    _ = membership
    return await service.list_connections(db, workspace_id)


@router.post(
    "/connections/imap",
    response_model=ToolboxMailConnectionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_imap_connection(
    workspace_id: uuid.UUID,
    payload: ToolboxImapConnectionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailConnectionRead:
    _ = membership
    return await service.create_imap_connection(db, workspace_id, current_user.id, payload)


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await service.delete_connection(db, workspace_id, connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/connections/{connection_id}/test", response_model=ToolboxConnectionTestResponse)
async def test_connection(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxConnectionTestResponse:
    _ = membership
    return await service.test_connection(db, workspace_id, connection_id)


@router.get("/target-accounts", response_model=list[ToolboxTargetAccountItem])
async def list_target_accounts(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ToolboxTargetAccountItem]:
    _ = membership
    return await service.list_target_webmail_accounts(db, workspace_id)


@router.get("/jobs", response_model=list[ToolboxMailImportJobRead])
async def list_jobs(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ToolboxMailImportJobRead]:
    _ = membership
    return await service.list_jobs(db, workspace_id)


@router.post("/jobs", response_model=ToolboxMailImportJobRead, status_code=status.HTTP_201_CREATED)
async def create_job(
    workspace_id: uuid.UUID,
    payload: ToolboxMailImportJobCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailImportJobRead:
    _ = membership
    return await service.create_job(db, workspace_id, current_user.id, payload)


@router.get("/jobs/{job_id}", response_model=ToolboxMailImportJobRead)
async def get_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailImportJobRead:
    _ = membership
    return await service.get_job(db, workspace_id, job_id)


@router.get("/jobs/{job_id}/errors", response_model=list[ToolboxMailImportItemRead])
async def list_job_errors(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ToolboxMailImportItemRead]:
    _ = membership
    return await service.list_job_errors(db, workspace_id, job_id, limit=limit)


@router.post("/jobs/{job_id}/pause", response_model=ToolboxMailImportJobRead)
async def pause_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailImportJobRead:
    _ = membership
    return await service.pause_job(db, workspace_id, job_id)


@router.post("/jobs/{job_id}/resume", response_model=ToolboxMailImportJobRead)
async def resume_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailImportJobRead:
    _ = membership
    return await service.resume_job(db, workspace_id, job_id)


@router.post("/jobs/{job_id}/cancel", response_model=ToolboxMailImportJobRead)
async def cancel_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailImportJobRead:
    _ = membership
    return await service.cancel_job(db, workspace_id, job_id)


@router.post("/jobs/{job_id}/delta", response_model=ToolboxMailImportJobRead)
async def trigger_delta_sync(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxMailImportJobRead:
    _ = membership
    return await service.trigger_delta_sync(db, workspace_id, job_id)
