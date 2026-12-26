"""Schemas Pydantic v2 da fatia `toolbox`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ToolboxGoogleOAuthConfigRead(BaseModel):
    server_configured: bool
    workspace_override_configured: bool
    effective_configured: bool
    client_id_preview: str | None = None
    has_workspace_secret: bool = False
    is_enabled: bool = True
    redirect_uri: str


class ToolboxOAuthSecretRevealResponse(BaseModel):
    client_secret: str


class ToolboxGoogleOAuthConfigUpsert(BaseModel):
    client_id: str = Field(min_length=4, max_length=255)
    client_secret: str | None = Field(default=None, max_length=512)
    is_enabled: bool = True


class ToolboxGoogleOAuthAuthorizeRequest(BaseModel):
    connection_name: str | None = Field(default=None, max_length=160)
    return_path: str = Field(default="/tools/importar-emails", max_length=255)


class ToolboxGoogleOAuthAuthorizeResponse(BaseModel):
    authorization_url: str
    redirect_uri: str


class ToolboxFolderInfo(BaseModel):
    id: str
    name: str
    role: str | None = None
    messages_total: int | None = None


class ToolboxImapConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    provider: Literal["gmail_imap", "imap"] = "gmail_imap"
    source_email: EmailStr
    password: str = Field(min_length=1, max_length=512)
    imap_host: str = Field(default="imap.gmail.com", min_length=1, max_length=255)
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_security: Literal["ssl", "starttls"] = "ssl"
    test_on_create: bool = True


class ToolboxMailConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    provider: str
    source_email: str
    imap_host: str | None = None
    imap_port: int
    imap_security: str
    has_credentials: bool
    status: str
    last_tested_at: datetime | None = None
    last_error: str | None = None
    folders: list[ToolboxFolderInfo] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ToolboxConnectionTestResponse(BaseModel):
    ok: bool
    message: str
    folders: list[ToolboxFolderInfo] = Field(default_factory=list)
    estimated_messages: int = 0


class ToolboxTargetAccountItem(BaseModel):
    id: str
    email_address: str
    display_name: str
    account_type: str
    stalwart_account_id: str
    is_active: bool


class ToolboxMailImportOptions(BaseModel):
    include_trash_spam: bool = False
    selected_labels: list[str] | None = None
    since_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    max_message_mb: int = Field(default=50, ge=1, le=150)
    create_missing_folders: bool = True


class ToolboxMailImportJobCreate(BaseModel):
    connection_id: uuid.UUID
    target_webmail_account_id: uuid.UUID
    options: ToolboxMailImportOptions = Field(default_factory=ToolboxMailImportOptions)


class ToolboxMailImportJobRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    connection_id: uuid.UUID | None = None
    target_webmail_account_id: uuid.UUID | None = None
    target_email: str
    source_email: str
    provider: str
    status: str
    options: ToolboxMailImportOptions
    total_discovered: int
    processed_count: int
    imported_count: int
    skipped_count: int
    failed_count: int
    bytes_imported: int
    progress_percent: float
    current_folder: str | None = None
    last_error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    heartbeat_at: datetime | None = None
    runs_count: int
    created_at: datetime
    updated_at: datetime


class ToolboxMailImportItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    external_key: str
    subject: str | None = None
    status: str
    size_bytes: int
    error_message: str | None = None
    stalwart_email_id: str | None = None
    created_at: datetime
    updated_at: datetime | None = None


# ----------------------------------------------------------------------
# Schemas Conta Azul (API v2)
# ----------------------------------------------------------------------


class ToolboxContaAzulCapabilities(BaseModel):
    import_pessoas: bool = True
    import_accounts: bool = True
    import_categories: bool = True
    import_cost_centers: bool = True
    import_payables: bool = True
    import_receivables: bool = True
    import_transfers: bool = True
    allow_import: bool = True
    allow_delta_sync: bool = True
    allow_reconcile_balances: bool = True
    allow_revert: bool = True


class ToolboxContaAzulOAuthConfigRead(BaseModel):
    server_configured: bool
    workspace_override_configured: bool
    effective_configured: bool
    client_id: str | None = None
    client_id_preview: str | None = None
    has_workspace_secret: bool = False
    is_enabled: bool = True
    redirect_uri: str
    capabilities: ToolboxContaAzulCapabilities = Field(
        default_factory=ToolboxContaAzulCapabilities
    )
    financas_entries_count: int = 0
    financas_is_empty: bool = True


class ToolboxContaAzulOAuthConfigUpsert(BaseModel):
    client_id: str = Field(default="", max_length=255)
    client_secret: str | None = Field(default=None, max_length=512)
    is_enabled: bool = True
    capabilities: ToolboxContaAzulCapabilities | None = None


class ToolboxContaAzulOAuthAuthorizeRequest(BaseModel):
    connection_name: str | None = Field(default=None, max_length=160)
    return_path: str = Field(default="/tools/conexoes/conta-azul", max_length=255)
    reconnect_connection_id: uuid.UUID | None = None


class ToolboxContaAzulManualTokenCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    access_token: str = Field(min_length=10, max_length=8000)
    refresh_token: str | None = Field(default=None, max_length=8000)
    expires_in: int = Field(default=3600, ge=60, le=31536000)


class ToolboxContaAzulOAuthAuthorizeResponse(BaseModel):
    authorization_url: str
    redirect_uri: str


class ToolboxErpConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    provider: str
    name: str
    external_company_id: str | None = None
    company_name: str | None = None
    company_document: str | None = None
    has_credentials: bool
    status: str
    last_tested_at: datetime | None = None
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime


class ToolboxErpConnectionTestResponse(BaseModel):
    ok: bool
    message: str
    accounts_count: int = 0


class ToolboxContaAzulImportOptions(BaseModel):
    import_pessoas: bool = True
    import_accounts: bool = True
    import_categories: bool = True
    import_cost_centers: bool = True
    import_payables: bool = True
    import_receivables: bool = True
    import_transfers: bool = True
    period_mode: Literal["last_year", "all", "custom"] = "all"
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    status_filter: Literal["all", "open", "paid"] = "all"
    conflict_mode: Literal["create_only", "upsert_imported"] = "create_only"
    reconcile_balances: bool = True
    import_cancelled: bool = True
    replace_seed_catalogs: bool = False


class ToolboxContaAzulPreviewRequest(BaseModel):
    options: ToolboxContaAzulImportOptions = Field(default_factory=ToolboxContaAzulImportOptions)


class ToolboxContaAzulPreviewResponse(BaseModel):
    counts: dict[str, int]
    total_estimated: int
    date_from: str
    date_to: str
    samples: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    effective_reconcile_balances: bool = True


class ToolboxContaAzulRevertResponse(BaseModel):
    job_id: uuid.UUID
    status: str
    reverted_counts: dict[str, int] = Field(default_factory=dict)
    total_reverted: int = 0
    skipped_modified_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class ToolboxErpImportJobCreate(BaseModel):
    connection_id: uuid.UUID
    options: ToolboxContaAzulImportOptions = Field(default_factory=ToolboxContaAzulImportOptions)


class ToolboxErpImportJobRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    connection_id: uuid.UUID | None = None
    connection_name: str | None = None
    provider: str
    status: str
    options: ToolboxContaAzulImportOptions
    stats_by_entity: dict[str, dict[str, int]] = Field(default_factory=dict)
    total_discovered: int
    processed_count: int
    created_count: int
    updated_count: int
    skipped_count: int
    failed_count: int
    progress_percent: float
    current_stage: str | None = None
    current_page: int = 1
    current_window_index: int = 0
    total_windows: int = 0
    current_window_label: str | None = None
    last_error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    heartbeat_at: datetime | None = None
    runs_count: int
    created_at: datetime
    updated_at: datetime


class ToolboxErpImportItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    entity_type: str
    external_id: str
    display_label: str | None = None
    local_id: uuid.UUID | None = None
    status: str
    error_message: str | None = None
    created_at: datetime


class ToolboxErpAttachmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    connection_id: uuid.UUID | None = None
    provider: str
    external_attachment_id: str
    external_reference: str | None = None
    external_parcela_id: str
    external_baixa_id: str | None = None
    source_scope: str
    entry_id: uuid.UUID
    entry_type: str
    entry_description: str | None = None
    entry_due_date: str | None = None
    person_id: uuid.UUID | None = None
    filename: str
    attachment_type: str | None = None
    content_kind: str
    description: str | None = None
    external_url: str | None = None
    status: str
    stored_file_id: uuid.UUID | None = None
    last_error: str | None = None
    linked_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ToolboxErpAttachmentsSummaryResponse(BaseModel):
    total: int = 0
    linked: int = 0
    pending_file: int = 0
    external_link: int = 0
    download_failed: int = 0
    entries_with_pending: int = 0
    active_sync_job_id: uuid.UUID | None = None


class ToolboxErpAttachmentsListResponse(BaseModel):
    items: list[ToolboxErpAttachmentRead] = Field(default_factory=list)
    total: int = 0
    summary: ToolboxErpAttachmentsSummaryResponse = Field(
        default_factory=ToolboxErpAttachmentsSummaryResponse
    )


class ToolboxContaAzulAttachmentsSyncRequest(BaseModel):
    connection_id: uuid.UUID
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class ToolboxContaAzulAttachmentsUploadItem(BaseModel):
    filename: str
    matched_count: int = 0
    stored_file_id: uuid.UUID | None = None
    entry_ids: list[uuid.UUID] = Field(default_factory=list)


class ToolboxContaAzulAttachmentsUploadResponse(BaseModel):
    processed_files: int = 0
    matched_files: int = 0
    linked_attachments_count: int = 0
    already_linked_count: int = 0
    unmatched_files: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    matches: list[ToolboxContaAzulAttachmentsUploadItem] = Field(default_factory=list)
