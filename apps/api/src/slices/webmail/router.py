"""Rotas HTTP da fatia `webmail` (App E-mail Corporativo — Stalwart JMAP)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.webmail import service
from src.slices.webmail.schemas import (
    WebmailAccountMembersUpdate,
    WebmailAccountSummary,
    WebmailAdminAccountCreate,
    WebmailAdminAccountUpdate,
    WebmailAttachFromStorageRequest,
    WebmailContactDirection,
    WebmailContactItem,
    WebmailContactListResponse,
    WebmailDomainCatchAllUpdate,
    WebmailDomainCreate,
    WebmailDomainRead,
    WebmailDraftRequest,
    WebmailDraftResponse,
    WebmailForwardingRuleRead,
    WebmailForwardingRuleUpdate,
    WebmailMailboxCreate,
    WebmailMailboxItem,
    WebmailMailboxUpdate,
    WebmailMessageActionRequest,
    WebmailMessageActionResponse,
    WebmailRecipientSuggestion,
    WebmailSaveAttachmentResult,
    WebmailSendRequest,
    WebmailSendResponse,
    WebmailSignatureRead,
    WebmailSignatureUpsert,
    WebmailStateResponse,
    WebmailSyncResponse,
    WebmailThreadDetailResponse,
    WebmailThreadListResponse,
    WebmailThreadScope,
    WebmailUploadedBlob,
    WebmailUserSmtpConfigRead,
    WebmailUserSmtpConfigUpsert,
    WebmailUserSmtpTestRequest,
    WebmailUserSmtpTestResponse,
    WebmailVacationResponse,
    WebmailVacationUpdate,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/webmail",
    tags=["E-mail Corporativo (Stalwart JMAP)"],
)


@router.get("/state", response_model=WebmailStateResponse)
async def get_state(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WebmailStateResponse:
    return await service.get_webmail_state(db, workspace_id, current_user, membership)


@router.get("/accounts", response_model=list[WebmailAccountSummary])
async def list_accounts(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> list[WebmailAccountSummary]:
    return await service.list_accessible_accounts_summary(db, workspace_id, current_user, membership)


@router.get("/mailboxes", response_model=list[WebmailMailboxItem])
async def list_mailboxes(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    account_id: str | None = Query(default=None),
) -> list[WebmailMailboxItem]:
    return await service.list_mailboxes_for_view(db, workspace_id, current_user, membership, account_id)


@router.post("/mailboxes", response_model=WebmailMailboxItem, status_code=status.HTTP_201_CREATED)
async def create_mailbox(
    workspace_id: uuid.UUID,
    payload: WebmailMailboxCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailMailboxItem:
    return await service.create_custom_mailbox(db, workspace_id, current_user, membership, payload)


@router.patch("/mailboxes/{account_id}/{mailbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def rename_mailbox(
    workspace_id: uuid.UUID,
    account_id: str,
    mailbox_id: str,
    payload: WebmailMailboxUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> None:
    await service.rename_custom_mailbox(
        db, workspace_id, account_id, mailbox_id, payload.name, current_user, membership
    )


@router.delete("/mailboxes/{account_id}/{mailbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_mailbox(
    workspace_id: uuid.UUID,
    account_id: str,
    mailbox_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> None:
    await service.delete_custom_mailbox(
        db, workspace_id, account_id, mailbox_id, current_user, membership
    )


@router.get("/threads", response_model=WebmailThreadListResponse)
async def list_threads(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    account_id: str = Query(default="all"),
    scope: WebmailThreadScope = Query(default="personal"),
    folder: str = Query(default="inbox"),
    q: str | None = Query(default=None),
    unread_only: bool = Query(default=False),
    has_attachment: bool = Query(default=False),
    limit: int = Query(default=35, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> WebmailThreadListResponse:
    return await service.list_threads(
        db,
        workspace_id,
        current_user,
        membership,
        account_id=account_id,
        scope=scope,
        folder=folder,
        q=q,
        unread_only=unread_only,
        has_attachment=has_attachment,
        limit=limit,
        offset=offset,
    )


@router.get("/threads/{account_id}/{thread_id}", response_model=WebmailThreadDetailResponse)
async def get_thread(
    workspace_id: uuid.UUID,
    account_id: str,
    thread_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WebmailThreadDetailResponse:
    return await service.get_thread_detail(
        db, workspace_id, account_id, thread_id, current_user, membership
    )


@router.post("/messages/actions", response_model=WebmailMessageActionResponse)
async def message_actions(
    workspace_id: uuid.UUID,
    payload: WebmailMessageActionRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailMessageActionResponse:
    return await service.apply_message_actions(db, workspace_id, current_user, membership, payload)


@router.post("/accounts/{account_id}/attachments/upload", response_model=WebmailUploadedBlob)
async def upload_attachment(
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    file: Annotated[UploadFile, File(...)],
) -> WebmailUploadedBlob:
    raw = await file.read()
    return await service.upload_attachment_blob(
        db,
        workspace_id,
        account_id,
        file.filename or "anexo",
        file.content_type or "application/octet-stream",
        raw,
        current_user,
        membership,
    )


@router.post("/accounts/{account_id}/attachments/from-storage", response_model=WebmailUploadedBlob)
async def attach_from_storage(
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: WebmailAttachFromStorageRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailUploadedBlob:
    return await service.attach_from_storage(
        db, workspace_id, account_id, payload.file_id, current_user, membership
    )


@router.get("/accounts/{account_id}/messages/{email_id}/attachments/{blob_id}/download")
async def download_attachment(
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    email_id: str,
    blob_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    name: str = Query(default="anexo"),
    content_type: str = Query(default="application/octet-stream"),
) -> Response:
    data, resolved_ct = await service.download_attachment_bytes(
        db, workspace_id, account_id, email_id, blob_id, name, content_type, current_user, membership
    )
    safe_name = name.replace('"', "")
    return Response(
        content=data,
        media_type=resolved_ct,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.post(
    "/accounts/{account_id}/messages/{email_id}/attachments/{blob_id}/save-to-storage",
    response_model=WebmailSaveAttachmentResult,
)
async def save_attachment_to_storage(
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    email_id: str,
    blob_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    name: str = Query(default="anexo"),
    content_type: str = Query(default="application/octet-stream"),
    sender_email: str | None = Query(default=None),
    subject: str | None = Query(default=None),
) -> WebmailSaveAttachmentResult:
    return await service.save_attachment_to_storage(
        db,
        workspace_id,
        account_id,
        email_id,
        blob_id,
        name,
        content_type,
        current_user,
        membership,
        sender_email=sender_email,
        subject=subject,
    )


@router.post("/drafts", response_model=WebmailDraftResponse)
async def save_draft(
    workspace_id: uuid.UUID,
    payload: WebmailDraftRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailDraftResponse:
    return await service.save_draft_message(db, workspace_id, current_user, membership, payload)


@router.post("/send", response_model=WebmailSendResponse)
async def send_email(
    workspace_id: uuid.UUID,
    payload: WebmailSendRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailSendResponse:
    return await service.send_email_message(db, workspace_id, current_user, membership, payload)


@router.get("/smtp-config", response_model=WebmailUserSmtpConfigRead)
async def get_personal_smtp_config(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WebmailUserSmtpConfigRead:
    _ = workspace_id
    return await service.get_user_smtp_config(db, current_user)


@router.put("/smtp-config", response_model=WebmailUserSmtpConfigRead)
async def upsert_personal_smtp_config(
    workspace_id: uuid.UUID,
    payload: WebmailUserSmtpConfigUpsert,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailUserSmtpConfigRead:
    return await service.upsert_user_smtp_config(db, workspace_id, current_user, payload)


@router.delete("/smtp-config", status_code=status.HTTP_204_NO_CONTENT)
async def delete_personal_smtp_config(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> None:
    _ = workspace_id
    await service.delete_user_smtp_config(db, current_user)


@router.post("/smtp-config/test", response_model=WebmailUserSmtpTestResponse)
async def test_personal_smtp_config(
    workspace_id: uuid.UUID,
    payload: WebmailUserSmtpTestRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailUserSmtpTestResponse:
    _ = workspace_id
    return await service.test_user_smtp_config(db, current_user, payload)


@router.get("/recipients/autocomplete", response_model=list[WebmailRecipientSuggestion])
async def autocomplete_recipients(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    q: str = Query(default=""),
) -> list[WebmailRecipientSuggestion]:
    return await service.autocomplete_recipients(db, workspace_id, q)


@router.get("/contacts", response_model=WebmailContactListResponse)
async def list_contacts(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    q: str | None = Query(default=None),
    person_type: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> WebmailContactListResponse:
    return await service.list_webmail_contacts(
        db,
        workspace_id,
        q=q,
        person_type=person_type,
        limit=limit,
        offset=offset,
    )


@router.get("/contacts/{contact_ref}", response_model=WebmailContactItem)
async def get_contact(
    workspace_id: uuid.UUID,
    contact_ref: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WebmailContactItem:
    return await service.get_webmail_contact(db, workspace_id, contact_ref)


@router.get("/contacts/{contact_ref}/threads", response_model=WebmailThreadListResponse)
async def list_contact_threads(
    workspace_id: uuid.UUID,
    contact_ref: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    direction: WebmailContactDirection = Query(default="all"),
    account_id: str = Query(default="all"),
    q: str | None = Query(default=None),
    has_attachment: bool = Query(default=False),
    limit: int = Query(default=35, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> WebmailThreadListResponse:
    return await service.list_contact_threads(
        db,
        workspace_id,
        contact_ref,
        current_user,
        membership,
        direction=direction,
        account_id=account_id,
        q=q,
        has_attachment=has_attachment,
        limit=limit,
        offset=offset,
    )


@router.get("/signatures", response_model=list[WebmailSignatureRead])
async def list_signatures(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> list[WebmailSignatureRead]:
    return await service.list_signatures(db, workspace_id, current_user, membership)


@router.post("/signatures", response_model=WebmailSignatureRead, status_code=status.HTTP_201_CREATED)
async def create_signature(
    workspace_id: uuid.UUID,
    payload: WebmailSignatureUpsert,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailSignatureRead:
    return await service.create_signature(db, workspace_id, current_user, membership, payload)


@router.put("/signatures/{sig_id}", response_model=WebmailSignatureRead)
async def update_signature(
    workspace_id: uuid.UUID,
    sig_id: uuid.UUID,
    payload: WebmailSignatureUpsert,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailSignatureRead:
    return await service.update_signature(db, workspace_id, sig_id, current_user, membership, payload)


@router.delete("/signatures/{sig_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_signature(
    workspace_id: uuid.UUID,
    sig_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> None:
    await service.delete_signature(db, workspace_id, sig_id, current_user, membership)


@router.get("/accounts/{account_id}/vacation", response_model=WebmailVacationResponse)
async def get_vacation(
    workspace_id: uuid.UUID,
    account_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WebmailVacationResponse:
    return await service.get_account_vacation(db, workspace_id, account_id, current_user, membership)


@router.put("/accounts/{account_id}/vacation", response_model=WebmailVacationResponse)
async def update_vacation(
    workspace_id: uuid.UUID,
    account_id: str,
    payload: WebmailVacationUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailVacationResponse:
    return await service.update_account_vacation(
        db, workspace_id, account_id, current_user, membership, payload
    )


@router.get("/accounts/{account_id}/forwarding", response_model=WebmailForwardingRuleRead)
async def get_forwarding(
    workspace_id: uuid.UUID,
    account_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WebmailForwardingRuleRead:
    return await service.get_account_forwarding(
        db, workspace_id, account_id, current_user, membership
    )


@router.put("/accounts/{account_id}/forwarding", response_model=WebmailForwardingRuleRead)
async def update_forwarding(
    workspace_id: uuid.UUID,
    account_id: str,
    payload: WebmailForwardingRuleUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
) -> WebmailForwardingRuleRead:
    return await service.update_account_forwarding(
        db, workspace_id, account_id, current_user, membership, payload
    )


# ----------------------------------------------------------------------
# Admin Endpoints (ADMIN / OWNER)
# ----------------------------------------------------------------------


@router.post("/admin/sync", response_model=WebmailSyncResponse)
async def admin_sync_stalwart(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailSyncResponse:
    return await service.sync_workspace_with_stalwart(db, workspace_id, current_user)


@router.get("/admin/domains", response_model=list[WebmailDomainRead])
async def admin_list_domains(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> list[WebmailDomainRead]:
    return await service.list_admin_domains(db, workspace_id)


@router.post("/admin/domains", response_model=WebmailDomainRead, status_code=status.HTTP_201_CREATED)
async def admin_create_domain(
    workspace_id: uuid.UUID,
    payload: WebmailDomainCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailDomainRead:
    return await service.create_admin_domain(db, workspace_id, payload, current_user)


@router.post("/admin/domains/{domain_id}/refresh-dns", response_model=WebmailDomainRead)
async def admin_refresh_domain_dns(
    workspace_id: uuid.UUID,
    domain_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailDomainRead:
    return await service.refresh_domain_dns(db, workspace_id, domain_id)


@router.put("/admin/domains/{domain_id}/catch-all", response_model=WebmailDomainRead)
async def admin_update_domain_catch_all(
    workspace_id: uuid.UUID,
    domain_id: uuid.UUID,
    payload: WebmailDomainCatchAllUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailDomainRead:
    return await service.update_domain_catch_all(
        db, workspace_id, domain_id, payload.catch_all_address, current_user
    )


@router.get("/admin/accounts", response_model=list[WebmailAccountSummary])
async def admin_list_accounts(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> list[WebmailAccountSummary]:
    return await service.list_admin_accounts(db, workspace_id, current_user)


@router.post("/admin/accounts", response_model=WebmailAccountSummary, status_code=status.HTTP_201_CREATED)
async def admin_create_account(
    workspace_id: uuid.UUID,
    payload: WebmailAdminAccountCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailAccountSummary:
    return await service.create_admin_account(db, workspace_id, payload, current_user)


@router.put("/admin/accounts/{account_id}", response_model=WebmailAccountSummary)
async def admin_update_account(
    workspace_id: uuid.UUID,
    account_id: str,
    payload: WebmailAdminAccountUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailAccountSummary:
    return await service.update_admin_account(db, workspace_id, account_id, payload, current_user)


@router.put("/admin/accounts/{account_id}/members", response_model=WebmailAccountSummary)
async def admin_replace_account_members(
    workspace_id: uuid.UUID,
    account_id: str,
    payload: WebmailAccountMembersUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> WebmailAccountSummary:
    return await service.replace_account_members(db, workspace_id, account_id, payload, current_user)
