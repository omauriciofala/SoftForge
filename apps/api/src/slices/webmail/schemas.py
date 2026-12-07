from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

WebmailAccountType = Literal["personal", "shared"]
WebmailSmtpSecurity = Literal["starttls", "ssl", "none"]
WebmailSendMode = Literal["personal_smtp", "shared_account"]
WebmailThreadScope = Literal["personal", "shared", "all"]
WebmailContactDirection = Literal["all", "received", "sent"]
WebmailActionType = Literal[
    "mark_read",
    "mark_unread",
    "star",
    "unstar",
    "archive",
    "move",
    "spam",
    "not_spam",
    "trash",
    "delete_permanent",
]


class EmailAddressEntry(BaseModel):
    name: str | None = None
    email: str


class WebmailSignatureRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    account_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    name: str
    sender_label: str | None = None
    html_body: str
    text_body: str
    is_default: bool
    created_at: datetime
    updated_at: datetime


class WebmailSignatureUpsert(BaseModel):
    account_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    sender_label: str | None = Field(default=None, max_length=160)
    html_body: str = ""
    text_body: str = ""
    is_default: bool = True


class WebmailAccountMemberInfo(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str
    can_send: bool = True
    can_manage: bool = False


class WebmailAccountSummary(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    domain_id: uuid.UUID | None = None
    email_address: str
    slug: str = ""
    display_name: str
    stalwart_account_id: str
    account_type: WebmailAccountType
    owner_user_id: uuid.UUID | None = None
    person_id: uuid.UUID | None = None
    aliases: list[str] = Field(default_factory=list)
    quota_bytes: int = 0
    used_quota_bytes: int = 0
    is_active: bool = True
    can_send: bool = True
    can_manage: bool = False
    unread_count: int = 0
    session_state: str | None = None
    effective_signature: WebmailSignatureRead | None = None
    members: list[WebmailAccountMemberInfo] = Field(default_factory=list)


class WebmailLocalSmtpPreset(BaseModel):
    from_email: str
    smtp_host: str
    smtp_port: int = 465
    security: WebmailSmtpSecurity = "ssl"
    smtp_username: str


class WebmailPersonalSmtpSummary(BaseModel):
    is_configured: bool = False
    is_enabled: bool = False
    from_email: str
    allowed_from_emails: list[str] = Field(default_factory=list)
    from_name: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    security: WebmailSmtpSecurity = "starttls"
    smtp_username: str | None = None
    last_tested_at: datetime | None = None
    last_test_status: str | None = None
    last_test_error: str | None = None


class WebmailUserSmtpConfigRead(BaseModel):
    is_configured: bool = False
    is_enabled: bool = False
    from_email: str
    allowed_from_emails: list[str] = Field(default_factory=list)
    local_smtp_preset: WebmailLocalSmtpPreset | None = None
    from_name: str | None = None
    smtp_host: str = ""
    smtp_port: int = 587
    security: WebmailSmtpSecurity = "starttls"
    smtp_username: str = ""
    has_password: bool = False
    last_tested_at: datetime | None = None
    last_test_status: str | None = None
    last_test_error: str | None = None


class WebmailUserSmtpConfigUpsert(BaseModel):
    from_email: str | None = Field(default=None, max_length=255)
    from_name: str | None = Field(default=None, max_length=160)
    smtp_host: str = Field(min_length=1, max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    security: WebmailSmtpSecurity = "starttls"
    smtp_username: str = Field(min_length=1, max_length=255)
    smtp_password: str | None = Field(default=None, max_length=512)
    is_enabled: bool = True


class WebmailUserSmtpTestRequest(BaseModel):
    send_test_email: bool = False
    from_email: str | None = Field(default=None, max_length=255)
    from_name: str | None = Field(default=None, max_length=160)
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    security: WebmailSmtpSecurity | None = None
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: str | None = Field(default=None, max_length=512)


class WebmailUserSmtpTestResponse(BaseModel):
    ok: bool
    status: str
    message: str
    tested_at: datetime


class WebmailStateResponse(BaseModel):
    configured: bool
    total_unread: int = 0
    personal_unread: int = 0
    shared_unread: int = 0
    folder_unreads: dict[str, int] = Field(default_factory=dict)
    personal_accounts: list[WebmailAccountSummary] = Field(default_factory=list)
    shared_accounts: list[WebmailAccountSummary] = Field(default_factory=list)
    accounts: list[WebmailAccountSummary] = Field(default_factory=list)
    custom_mailboxes: list[WebmailMailboxItem] = Field(default_factory=list)
    personal_smtp: WebmailPersonalSmtpSummary | None = None


class WebmailMailboxItem(BaseModel):
    id: str
    slug: str = ""
    account_id: uuid.UUID | None = None
    account_slug: str | None = None
    account_email: str | None = None
    name: str
    role: str | None = None
    parent_id: str | None = None
    total_emails: int = 0
    unread_emails: int = 0
    total_threads: int = 0
    unread_threads: int = 0
    is_system: bool = False


class WebmailMailboxCreate(BaseModel):
    account_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None


class WebmailMailboxUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WebmailAttachmentItem(BaseModel):
    blob_id: str
    part_id: str | None = None
    name: str
    content_type: str
    size: int = 0
    cid: str | None = None
    is_inline: bool = False


class WebmailThreadSummary(BaseModel):
    thread_id: str
    latest_email_id: str
    account_id: uuid.UUID
    account_email: str
    account_display_name: str
    subject: str
    preview: str
    from_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    to_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    received_at: datetime | None = None
    sent_at: datetime | None = None
    is_unread: bool = False
    is_starred: bool = False
    has_attachment: bool = False
    message_count: int = 1
    mailbox_ids: list[str] = Field(default_factory=list)
    folder_roles: list[str] = Field(default_factory=list)
    sender_person_id: uuid.UUID | None = None
    sender_person_name: str | None = None
    sender_person_slug: str | None = None


class WebmailThreadListResponse(BaseModel):
    items: list[WebmailThreadSummary] = Field(default_factory=list)
    total: int = 0
    has_more: bool = False


class WebmailMessageDetail(BaseModel):
    id: str
    thread_id: str
    account_id: uuid.UUID
    account_email: str
    subject: str
    from_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    to_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    cc_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    bcc_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    reply_to_addresses: list[EmailAddressEntry] = Field(default_factory=list)
    received_at: datetime | None = None
    sent_at: datetime | None = None
    is_unread: bool = False
    is_starred: bool = False
    is_draft: bool = False
    mailbox_ids: list[str] = Field(default_factory=list)
    html_body: str = ""
    text_body: str = ""
    attachments: list[WebmailAttachmentItem] = Field(default_factory=list)
    message_id_header: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    sender_person_id: uuid.UUID | None = None
    sender_person_name: str | None = None
    sender_person_slug: str | None = None


class WebmailThreadDetailResponse(BaseModel):
    thread_id: str
    account_id: uuid.UUID
    account_email: str
    subject: str
    messages: list[WebmailMessageDetail] = Field(default_factory=list)


class WebmailActionTarget(BaseModel):
    account_id: uuid.UUID
    email_ids: list[str] = Field(min_length=1)
    sender_emails: list[str] = Field(default_factory=list)


class WebmailMessageActionRequest(BaseModel):
    action: WebmailActionType
    targets: list[WebmailActionTarget] = Field(min_length=1)
    target_mailbox_id: str | None = None


class WebmailMessageActionResponse(BaseModel):
    updated_count: int
    action: WebmailActionType
    allowlisted_senders: list[str] = Field(default_factory=list)


class WebmailUploadedBlob(BaseModel):
    blob_id: str
    name: str
    content_type: str
    size: int


class WebmailAttachFromStorageRequest(BaseModel):
    file_id: uuid.UUID


class WebmailSaveAttachmentResult(BaseModel):
    file_id: uuid.UUID
    code: str | None = None
    filename: str
    content_type: str
    file_size_bytes: int


class WebmailDraftRequest(BaseModel):
    account_id: uuid.UUID
    draft_email_id: str | None = None
    to: list[EmailAddressEntry] = Field(default_factory=list)
    cc: list[EmailAddressEntry] = Field(default_factory=list)
    bcc: list[EmailAddressEntry] = Field(default_factory=list)
    subject: str = ""
    html_body: str = ""
    text_body: str = ""
    in_reply_to: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    attachments: list[WebmailUploadedBlob] = Field(default_factory=list)


class WebmailDraftResponse(BaseModel):
    email_id: str
    thread_id: str | None = None


class WebmailSendRequest(BaseModel):
    send_mode: WebmailSendMode = "personal_smtp"
    account_id: uuid.UUID | None = None
    from_email: str | None = None
    draft_email_id: str | None = None
    to: list[EmailAddressEntry] = Field(min_length=1)
    cc: list[EmailAddressEntry] = Field(default_factory=list)
    bcc: list[EmailAddressEntry] = Field(default_factory=list)
    subject: str = ""
    html_body: str = ""
    text_body: str = ""
    in_reply_to: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    attachments: list[WebmailUploadedBlob] = Field(default_factory=list)
    storage_file_ids: list[uuid.UUID] = Field(default_factory=list)
    append_signature: bool = True


class WebmailSendResponse(BaseModel):
    email_id: str
    submission_id: str
    from_email: str


class WebmailRecipientSuggestion(BaseModel):
    email: str
    name: str
    source: Literal["pessoas", "workspace_account"]
    person_id: uuid.UUID | None = None


class WebmailVacationResponse(BaseModel):
    account_id: uuid.UUID
    is_enabled: bool = False
    from_date: str | None = None
    to_date: str | None = None
    subject: str | None = None
    text_body: str | None = None
    html_body: str | None = None


class WebmailVacationUpdate(BaseModel):
    is_enabled: bool
    from_date: str | None = None
    to_date: str | None = None
    subject: str | None = None
    text_body: str | None = None
    html_body: str | None = None


class WebmailForwardingRuleRead(BaseModel):
    account_id: uuid.UUID
    is_enabled: bool = False
    forward_to: list[str] = Field(default_factory=list)
    keep_copy: bool = True
    skip_spam: bool = True


class WebmailForwardingRuleUpdate(BaseModel):
    is_enabled: bool
    forward_to: list[str] = Field(default_factory=list)
    keep_copy: bool = True
    skip_spam: bool = True


class WebmailDnsRecordItem(BaseModel):
    record_type: str
    host: str
    value: str
    priority: int | None = None


class WebmailDomainRead(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    domain_name: str
    stalwart_domain_id: str | None = None
    description: str | None = None
    catch_all_address: str | None = None
    dns_zone_cache: str | None = None
    dns_records: list[WebmailDnsRecordItem] = Field(default_factory=list)
    is_active: bool = True
    created_at: datetime


class WebmailDomainCreate(BaseModel):
    domain_name: str = Field(min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=255)


class WebmailDomainCatchAllUpdate(BaseModel):
    catch_all_address: str | None = Field(default=None, max_length=255)


class WebmailAdminAccountCreate(BaseModel):
    domain_id: uuid.UUID | None = None
    local_part: str | None = Field(default=None, max_length=120)
    email_address: str | None = Field(default=None, max_length=255)
    display_name: str = Field(min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    account_type: WebmailAccountType = "shared"
    owner_user_id: uuid.UUID | None = None
    person_id: uuid.UUID | None = None
    aliases: list[str] = Field(default_factory=list)
    quota_mb: int = Field(default=0, ge=0)
    member_user_ids: list[uuid.UUID] = Field(default_factory=list)


class WebmailAdminAccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    account_type: WebmailAccountType | None = None
    owner_user_id: uuid.UUID | None = None
    person_id: uuid.UUID | None = None
    aliases: list[str] | None = None
    quota_mb: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class WebmailAccountMemberAssignment(BaseModel):
    user_id: uuid.UUID
    can_send: bool = True
    can_manage: bool = False


class WebmailAccountMembersUpdate(BaseModel):
    members: list[WebmailAccountMemberAssignment]


class WebmailSyncResponse(BaseModel):
    domains_synced: int
    accounts_synced: int
    domains: list[WebmailDomainRead] = Field(default_factory=list)
    accounts: list[WebmailAccountSummary] = Field(default_factory=list)


class WebmailContactItem(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    profile_name: str | None = None
    person_type: str = "PF"
    email: str
    mobile_phone: str | None = None
    whatsapp_phone: str | None = None
    city: str | None = None
    state: str | None = None
    status: str = "active"


class WebmailContactListResponse(BaseModel):
    items: list[WebmailContactItem] = Field(default_factory=list)
    total: int = 0
    limit: int = 25
    offset: int = 0
