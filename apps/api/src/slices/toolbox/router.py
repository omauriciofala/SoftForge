"""Rotas HTTP da fatia `toolbox` (App ToolBox — Utilitários e Importador Web de E-mails)."""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.toolbox import conta_azul_attachments, conta_azul_service, service
from src.slices.toolbox.schemas import (
    ToolboxConnectionTestResponse,
    ToolboxContaAzulAttachmentsSyncRequest,
    ToolboxContaAzulAttachmentsUploadResponse,
    ToolboxContaAzulManualTokenCreate,
    ToolboxContaAzulOAuthAuthorizeRequest,
    ToolboxContaAzulOAuthAuthorizeResponse,
    ToolboxContaAzulOAuthConfigRead,
    ToolboxContaAzulOAuthConfigUpsert,
    ToolboxContaAzulPreviewRequest,
    ToolboxContaAzulPreviewResponse,
    ToolboxContaAzulRevertResponse,
    ToolboxErpAttachmentRead,
    ToolboxErpAttachmentsListResponse,
    ToolboxErpAttachmentsSummaryResponse,
    ToolboxErpConnectionRead,
    ToolboxErpConnectionTestResponse,
    ToolboxErpImportItemRead,
    ToolboxErpImportJobCreate,
    ToolboxErpImportJobRead,
    ToolboxGoogleOAuthAuthorizeRequest,
    ToolboxGoogleOAuthAuthorizeResponse,
    ToolboxGoogleOAuthConfigRead,
    ToolboxGoogleOAuthConfigUpsert,
    ToolboxImapConnectionCreate,
    ToolboxMailConnectionRead,
    ToolboxMailImportItemRead,
    ToolboxMailImportJobCreate,
    ToolboxMailImportJobRead,
    ToolboxOAuthSecretRevealResponse,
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


@router.post("/oauth/google/secret/reveal", response_model=ToolboxOAuthSecretRevealResponse)
async def reveal_google_oauth_secret(
    workspace_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxOAuthSecretRevealResponse:
    _ = membership
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return await service.reveal_google_oauth_secret(
        db, workspace_id, current_user.id, current_user.email, request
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


# ----------------------------------------------------------------------
# Rotas Conta Azul (API v2)
# ----------------------------------------------------------------------


@router.get("/oauth/conta-azul/config", response_model=ToolboxContaAzulOAuthConfigRead)
async def get_conta_azul_oauth_config(
    workspace_id: uuid.UUID,
    request: Request,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxContaAzulOAuthConfigRead:
    _ = membership
    return await conta_azul_service.get_conta_azul_oauth_config(db, workspace_id, request)


@router.put("/oauth/conta-azul/config", response_model=ToolboxContaAzulOAuthConfigRead)
async def upsert_conta_azul_oauth_config(
    workspace_id: uuid.UUID,
    payload: ToolboxContaAzulOAuthConfigUpsert,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxContaAzulOAuthConfigRead:
    _ = membership
    return await conta_azul_service.upsert_conta_azul_oauth_config(
        db, workspace_id, current_user.id, payload, request
    )


@router.post("/oauth/conta-azul/secret/reveal", response_model=ToolboxOAuthSecretRevealResponse)
async def reveal_conta_azul_oauth_secret(
    workspace_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxOAuthSecretRevealResponse:
    _ = membership
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return await conta_azul_service.reveal_conta_azul_oauth_secret(
        db, workspace_id, current_user.id, current_user.email, request
    )


@router.post("/oauth/conta-azul/authorize", response_model=ToolboxContaAzulOAuthAuthorizeResponse)
async def authorize_conta_azul_oauth(
    workspace_id: uuid.UUID,
    payload: ToolboxContaAzulOAuthAuthorizeRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxContaAzulOAuthAuthorizeResponse:
    _ = membership
    return await conta_azul_service.create_conta_azul_oauth_authorize(
        db, workspace_id, current_user.id, payload, request
    )


@public_oauth_router.get("/oauth/conta-azul/callback")
async def conta_azul_oauth_callback(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    return_path = "/tools/conexoes/conta-azul"
    connection_id: uuid.UUID | None = None
    err_reason: str | None = None
    try:
        return_path, connection_id, err_reason = await conta_azul_service.complete_conta_azul_oauth_callback(
            db,
            code=code,
            state=state,
            error=error,
            request=request,
        )
    except Exception as exc:
        err_reason = (getattr(exc, "message", None) or str(exc))[:300]
    base_front = settings.FRONTEND_URL.rstrip("/")
    clean_path = return_path if return_path.startswith("/") else "/tools/conexoes/conta-azul"
    if err_reason:
        qs = urlencode({"oauth": "error", "provider": "conta_azul", "reason": err_reason})
    else:
        qs = urlencode(
            {
                "oauth": "connected",
                "provider": "conta_azul",
                "connection_id": str(connection_id),
            }
        )
    return RedirectResponse(url=f"{base_front}{clean_path}?{qs}", status_code=status.HTTP_302_FOUND)


@router.get("/conta-azul/connections", response_model=list[ToolboxErpConnectionRead])
async def list_conta_azul_connections(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ToolboxErpConnectionRead]:
    _ = membership
    return await conta_azul_service.list_conta_azul_connections(db, workspace_id)


@router.post(
    "/conta-azul/connections/manual-token",
    response_model=ToolboxErpConnectionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_conta_azul_manual_token_connection(
    workspace_id: uuid.UUID,
    payload: ToolboxContaAzulManualTokenCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpConnectionRead:
    _ = membership
    return await conta_azul_service.create_conta_azul_manual_token_connection(
        db,
        workspace_id,
        current_user.id,
        payload,
        user_email=current_user.email,
        request=request,
    )


@router.post(
    "/conta-azul/connections/{connection_id}/test",
    response_model=ToolboxErpConnectionTestResponse,
)
async def test_conta_azul_connection(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpConnectionTestResponse:
    _ = membership
    return await conta_azul_service.test_conta_azul_connection(db, workspace_id, connection_id)


@router.delete(
    "/conta-azul/connections/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_conta_azul_connection(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await conta_azul_service.delete_conta_azul_connection(db, workspace_id, connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/conta-azul/connections/{connection_id}/preview",
    response_model=ToolboxContaAzulPreviewResponse,
)
async def preview_conta_azul_import(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    payload: ToolboxContaAzulPreviewRequest,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxContaAzulPreviewResponse:
    _ = membership
    return await conta_azul_service.preview_conta_azul_import(
        db, workspace_id, connection_id, payload.options
    )


@router.get("/conta-azul/jobs", response_model=list[ToolboxErpImportJobRead])
async def list_conta_azul_jobs(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ToolboxErpImportJobRead]:
    _ = membership
    return await conta_azul_service.list_conta_azul_jobs(db, workspace_id)


@router.post(
    "/conta-azul/jobs",
    response_model=ToolboxErpImportJobRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_conta_azul_job(
    workspace_id: uuid.UUID,
    payload: ToolboxErpImportJobCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.create_conta_azul_job(
        db, workspace_id, current_user.id, payload
    )


@router.get("/conta-azul/jobs/{job_id}", response_model=ToolboxErpImportJobRead)
async def get_conta_azul_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.get_conta_azul_job(db, workspace_id, job_id)


@router.get("/conta-azul/jobs/{job_id}/errors", response_model=list[ToolboxErpImportItemRead])
async def list_conta_azul_job_errors(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ToolboxErpImportItemRead]:
    _ = membership
    return await conta_azul_service.list_conta_azul_job_errors(
        db, workspace_id, job_id, limit=limit
    )


@router.post("/conta-azul/jobs/{job_id}/pause", response_model=ToolboxErpImportJobRead)
async def pause_conta_azul_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.pause_conta_azul_job(db, workspace_id, job_id)


@router.post("/conta-azul/jobs/{job_id}/resume", response_model=ToolboxErpImportJobRead)
async def resume_conta_azul_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.resume_conta_azul_job(db, workspace_id, job_id)


@router.post("/conta-azul/jobs/{job_id}/cancel", response_model=ToolboxErpImportJobRead)
async def cancel_conta_azul_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.cancel_conta_azul_job(db, workspace_id, job_id)


@router.post("/conta-azul/jobs/{job_id}/delta", response_model=ToolboxErpImportJobRead)
async def trigger_conta_azul_delta_sync(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.trigger_conta_azul_delta_sync(db, workspace_id, job_id)


@router.post("/conta-azul/jobs/{job_id}/revert", response_model=ToolboxContaAzulRevertResponse)
async def revert_conta_azul_job(
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxContaAzulRevertResponse:
    _ = membership
    return await conta_azul_service.revert_conta_azul_job(db, workspace_id, job_id)


@router.get(
    "/conta-azul/attachments/summary",
    response_model=ToolboxErpAttachmentsSummaryResponse,
)
async def get_conta_azul_attachments_summary(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpAttachmentsSummaryResponse:
    _ = membership
    return await conta_azul_attachments.get_conta_azul_attachments_summary(db, workspace_id)


@router.get("/conta-azul/attachments", response_model=ToolboxErpAttachmentsListResponse)
async def list_conta_azul_attachments(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ToolboxErpAttachmentsListResponse:
    _ = membership
    return await conta_azul_attachments.list_conta_azul_attachments(
        db, workspace_id, status=status_filter, q=q, limit=limit, offset=offset
    )


@router.post(
    "/conta-azul/attachments/sync",
    response_model=ToolboxErpImportJobRead,
    status_code=status.HTTP_201_CREATED,
)
async def sync_conta_azul_attachments(
    workspace_id: uuid.UUID,
    payload: ToolboxContaAzulAttachmentsSyncRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ToolboxErpImportJobRead:
    _ = membership
    return await conta_azul_service.create_conta_azul_attachments_sync_job(
        db, workspace_id, current_user.id, payload
    )


@router.post(
    "/conta-azul/attachments/upload-archive",
    response_model=ToolboxContaAzulAttachmentsUploadResponse,
)
async def upload_conta_azul_attachments_archive(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
    files: Annotated[list[UploadFile], File(...)],
) -> ToolboxContaAzulAttachmentsUploadResponse:
    _ = membership
    payloads: list[tuple[str, str, bytes]] = []
    for f in files:
        raw = await f.read()
        payloads.append((f.filename or "anexo", f.content_type or "application/octet-stream", raw))
    return await conta_azul_attachments.upload_conta_azul_attachments_archive(
        db, workspace_id, current_user.id, payloads
    )


@router.post(
    "/conta-azul/attachments/{attachment_id}/upload",
    response_model=ToolboxErpAttachmentRead,
)
async def upload_single_conta_azul_attachment(
    workspace_id: uuid.UUID,
    attachment_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(_ADMIN_ROLES)],
    db: Annotated[AsyncSession, Depends(get_db)],
    file: Annotated[UploadFile, File(...)],
) -> ToolboxErpAttachmentRead:
    _ = membership
    raw = await file.read()
    return await conta_azul_attachments.upload_single_conta_azul_attachment(
        db,
        workspace_id,
        current_user.id,
        attachment_id,
        filename=file.filename or "anexo",
        content_type=file.content_type or "application/octet-stream",
        data=raw,
    )
