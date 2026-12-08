"""Schemas Pydantic v2 da fatia `toolbox`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ToolboxGoogleOAuthConfigRead(BaseModel):
    server_configured: bool
    workspace_override_configured: bool
    effective_configured: bool
    client_id_preview: str | None = None
    is_enabled: bool = True
    redirect_uri: str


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
