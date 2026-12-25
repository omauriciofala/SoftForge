import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def is_valid_cpf(raw: str | None) -> bool:
    """Valida CPF com 11 dígitos, rejeitando sequências repetidas e checando DVs."""
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    d1 = (sum(int(digits[i]) * (10 - i) for i in range(9)) * 10) % 11 % 10
    d2 = (sum(int(digits[i]) * (11 - i) for i in range(10)) * 10) % 11 % 10
    return int(digits[9]) == d1 and int(digits[10]) == d2


def is_valid_cnpj(raw: str | None) -> bool:
    """Valida CNPJ com 14 dígitos, rejeitando sequências repetidas e checando DVs."""
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) != 14 or len(set(digits)) == 1:
        return False
    w1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    r1 = sum(int(digits[i]) * w1[i] for i in range(12)) % 11
    d1 = 0 if r1 < 2 else 11 - r1
    w2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    r2 = sum(int(digits[i]) * w2[i] for i in range(13)) % 11
    d2 = 0 if r2 < 2 else 11 - r2
    return int(digits[12]) == d1 and int(digits[13]) == d2


def is_valid_cpf_cnpj(raw: str | None) -> bool:
    """Valida CPF (11 dígitos) ou CNPJ (14 dígitos) com dígitos verificadores."""
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) == 11:
        return is_valid_cpf(digits)
    if len(digits) == 14:
        return is_valid_cnpj(digits)
    return False

ChannelTypeLiteral = Literal["whatsapp", "whatsapp_cloud", "instagram", "messenger", "gbp"]
ContactChannelLiteral = Literal["whatsapp", "whatsapp_cloud", "instagram", "messenger", "gbp"]
NameSourceLiteral = Literal["perfil", "manual"]
ContactSourceLiteral = Literal["anuncio", "organico", "referido", "conocido", "otro"]
ThreadStatusLiteral = Literal["open", "resolved", "closed", "snoozed"]
MessageDirectionLiteral = Literal["inbound", "outbound"]
MessageSenderLiteral = Literal["contact", "operator", "ai", "system"]
MessageTypeLiteral = Literal["text", "template", "image", "audio", "video", "document", "sticker"]
TemplateCategoryLiteral = Literal["UTILITY", "MARKETING", "AUTHENTICATION"]
TemplateStatusLiteral = Literal["APPROVED", "PENDING", "REJECTED"]
SocialPlatformLiteral = Literal["instagram", "facebook", "gbp"]
SocialInteractionTypeLiteral = Literal["comment", "review"]
SocialSentimentLiteral = Literal["positive", "neutral", "negative"]
SocialStatusLiteral = Literal["pending", "replied", "archived"]
ForwardTargetKindLiteral = Literal["thread", "contact", "person", "group"]
FavoriteFolderTargetTypeLiteral = Literal["group", "contact"]


# =========================================================================
# 1. Canais & Conexões (`conversa_channels`)
# =========================================================================


class ConversaChannelCreate(BaseModel):
    channel_type: ChannelTypeLiteral
    name: str = Field(min_length=2, max_length=120)
    external_account_id: str = Field(min_length=2, max_length=120)
    access_token: str | None = Field(default=None, max_length=2000)
    config_json: dict[str, Any] = Field(default_factory=dict)


class ConversaChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    external_account_id: str | None = Field(default=None, min_length=2, max_length=120)
    access_token: str | None = Field(default=None, max_length=2000)
    status: Literal["connected", "disconnected", "error"] | None = None
    config_json: dict[str, Any] | None = None
    is_active: bool | None = None


class ConversaChannelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    channel_type: str
    name: str
    external_account_id: str
    token_last4: str | None = None
    webhook_verify_token: str
    status: str
    config_json: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ConversaMetaDiscoverRequest(BaseModel):
    user_access_token: str = Field(min_length=10, max_length=2000)
    channel_types: list[Literal["instagram", "messenger"]] | None = None


# =========================================================================
# 2. Modelos HSM (`conversa_templates`)
# =========================================================================


class ConversaTemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9_]+$")
    language: str = Field(default="pt_BR", max_length=20)
    category: TemplateCategoryLiteral = "UTILITY"
    body_text: str = Field(min_length=2, max_length=2000)
    header_text: str | None = Field(default=None, max_length=255)
    footer_text: str | None = Field(default=None, max_length=255)
    status: TemplateStatusLiteral = "APPROVED"
    meta_template_id: str | None = Field(default=None, max_length=100)


class ConversaTemplateUpdate(BaseModel):
    body_text: str | None = Field(default=None, min_length=2, max_length=2000)
    header_text: str | None = Field(default=None, max_length=255)
    footer_text: str | None = Field(default=None, max_length=255)
    category: TemplateCategoryLiteral | None = None
    status: TemplateStatusLiteral | None = None


class ConversaTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    language: str
    category: str
    body_text: str
    header_text: str | None = None
    footer_text: str | None = None
    variables_count: int
    status: str
    meta_template_id: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 3. Contatos (`conversa_contacts`)
# =========================================================================


class ConversaContactCreate(BaseModel):
    channel: ContactChannelLiteral = "whatsapp"
    wa_identity: str = Field(min_length=2, max_length=140)
    phone: str | None = Field(default=None, max_length=40)
    wa_user_id: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    name_source: NameSourceLiteral = "manual"
    source: ContactSourceLiteral = "organico"
    notes: str | None = None
    ficha: dict[str, Any] = Field(default_factory=dict)
    avatar_url: str | None = Field(default=None, max_length=500)
    organization_person_id: uuid.UUID | None = None


class ConversaQuickPersonCreate(BaseModel):
    """Criação rápida de uma Pessoa em /pes a partir de um Contato do Conversa."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=255)
    person_type: Literal["PF", "PJ", "ND"] | None = None
    doc_num: str = Field(..., min_length=11, max_length=30)
    email: str | None = Field(default=None, max_length=255)

    @field_validator("doc_num")
    @classmethod
    def validate_doc_num(cls, value: str) -> str:
        digits = re.sub(r"\D+", "", value or "")
        if not is_valid_cpf_cnpj(digits):
            raise ValueError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")
        return digits


class ConversaContactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    source: ContactSourceLiteral | None = None
    notes: str | None = None
    ficha: dict[str, Any] | None = None
    avatar_url: str | None = Field(default=None, max_length=500)
    person_id: uuid.UUID | None = None
    organization_person_id: uuid.UUID | None = None
    create_person: ConversaQuickPersonCreate | None = None
    favorite_folder_id: uuid.UUID | None = None


class ConversaContactFichaPatch(BaseModel):
    """Merge campo a campo na ficha de qualificação do contato (null remove a chave)."""

    ficha: dict[str, Any]


class ConversaPersonLookupItem(BaseModel):
    """Resultado enxuto de busca sob demanda em /pes para vínculo com contato."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: int
    name: str
    profile_name: str | None = None
    doc_num: str | None = None
    person_type: str
    status: str
    slug: str
    ct_main_email: str | None = None
    ct_mobile_phone: str | None = None
    ct_whatsapp_phone: str | None = None
    whatsapp_contact_id: uuid.UUID | None = None


class ConversaContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    channel: str
    wa_identity: str
    phone: str | None = None
    canonical_phone: str | None = None
    wa_user_id: str | None = None
    name: str
    slug: str = ""
    name_source: str
    source: str
    notes: str | None = None
    ficha: dict[str, Any]
    google_contact_resource_name: str | None = None
    avatar_url: str | None = None
    person_id: uuid.UUID | None = None
    person_name: str | None = None
    person_code: int | None = None
    person_doc_num: str | None = None
    organization_person_id: uuid.UUID | None = None
    organization_person_name: str | None = None
    organization_person_code: int | None = None
    organization_person_doc_num: str | None = None
    favorite_folder_id: uuid.UUID | None = None
    favorite_folder_name: str | None = None
    favorite_folder_slug: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 4. Caixa de Entrada 1:1 (`conversa_inbox`)
# =========================================================================


class ConversaThreadCreate(BaseModel):
    contact_id: uuid.UUID
    channel: ContactChannelLiteral | None = None
    is_test: bool = False


class ConversaThreadUpdate(BaseModel):
    status: ThreadStatusLiteral | None = None
    ai_paused: bool | None = None
    mark_as_read: bool | None = None


class ConversaThreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str = ""
    workspace_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    contact_slug: str = ""
    contact_person_id: uuid.UUID | None = None
    contact_person_name: str | None = None
    contact_person_code: int | None = None
    contact_organization_person_id: uuid.UUID | None = None
    contact_organization_person_name: str | None = None
    contact_organization_person_code: int | None = None
    contact_wa_identity: str
    contact_phone: str | None = None
    contact_ficha: dict[str, Any] = Field(default_factory=dict)
    contact_notes: str | None = None
    contact_favorite_folder_id: uuid.UUID | None = None
    contact_favorite_folder_name: str | None = None
    contact_favorite_folder_slug: str | None = None
    channel: str
    status: str
    ai_paused: bool
    unread_count: int
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    last_message_direction: str | None = None
    last_message_status: str | None = None
    last_inbound_at: datetime | None = None
    started_at: datetime
    closed_at: datetime | None = None
    messages_count: int = 0
    window_open: bool
    is_test: bool
    created_at: datetime
    updated_at: datetime


class ConversaThreadMessageCreate(BaseModel):
    message_type: MessageTypeLiteral = "text"
    body: str = Field(default="", max_length=4000)
    template_name: str | None = Field(default=None, max_length=120)
    media_url: str | None = Field(default=None, max_length=500)
    media_mime_type: str | None = Field(default=None, max_length=100)
    media_data: str | None = None
    media_filename: str | None = Field(default=None, max_length=255)
    stored_file_id: uuid.UUID | None = Field(
        default=None,
        description="ID de arquivo já existente no App Arquivos para envio direto sem re-upload",
    )
    album_id: str | None = Field(default=None, max_length=120)
    is_voice_note: bool = False
    quoted_message_id: str | None = Field(default=None, max_length=140)
    quoted_sender_name: str | None = Field(default=None, max_length=160)
    quoted_text: str | None = Field(default=None, max_length=2000)
    sender_type: MessageSenderLiteral = "operator"
    sender_name: str | None = Field(default=None, max_length=140)


class ConversaInboundMessageIngest(BaseModel):
    """Ingestão de mensagem recebida de cliente (abre/renova janela de 24h e respeita name_source)."""

    channel: ContactChannelLiteral = "whatsapp"
    wa_identity: str = Field(min_length=2, max_length=140)
    phone: str | None = Field(default=None, max_length=40)
    profile_name: str | None = Field(default=None, max_length=160)
    message_type: MessageTypeLiteral = "text"
    body: str = Field(min_length=1, max_length=4000)
    media_url: str | None = Field(default=None, max_length=500)
    external_id: str | None = Field(default=None, max_length=140)


class ConversaThreadMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str = ""
    workspace_id: uuid.UUID
    thread_id: uuid.UUID
    direction: str
    sender_type: str
    sender_name: str | None = None
    message_type: str
    body: str
    template_name: str | None = None
    media_url: str | None = None
    media_mime_type: str | None = None
    media_filename: str | None = None
    media_thumbnail_url: str | None = None
    media_page_count: int | None = None
    media_file_size_bytes: int | None = None
    media_storage_tier: str | None = None
    caption: str | None = None
    album_id: str | None = None
    stored_file_id: uuid.UUID | None = None
    stored_file_code: str | None = None
    media_deleted: bool = False
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    quoted_message_id: str | None = None
    quoted_sender_name: str | None = None
    quoted_text: str | None = None
    external_id: str | None = None
    status: str
    delivered_at: datetime | None = None
    read_at: datetime | None = None
    played_at: datetime | None = None
    transcription_text: str | None = None
    transcription_status: str = "none"
    transcription_provider: str | None = None
    transcription_model: str | None = None
    transcription_error: str | None = None
    transcribed_at: datetime | None = None
    reactions_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    @field_validator("code", mode="before")
    @classmethod
    def _coerce_none_code(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @model_validator(mode="after")
    def _ensure_message_code(self) -> "ConversaThreadMessageResponse":
        clean = (self.code or "").strip().upper()
        self.code = clean if clean else f"MSG-{self.id.hex[:6].upper()}"
        return self


class ConversaTranscribeAudioRequest(BaseModel):
    force: bool = False
    language: str | None = Field(default=None, max_length=16)


class ConversaMessageDetailsUpdate(BaseModel):
    """Atualização de legenda e atributos personalizados (`metadata_json`) de uma mensagem/mídia."""

    caption: str | None = Field(default=None, max_length=2000)
    metadata_json: dict[str, Any] | None = None


# =========================================================================
# 5. Grupos de WhatsApp (`conversa_groups`)
# =========================================================================


class ConversaGroupCreate(BaseModel):
    group_jid: str = Field(min_length=4, max_length=140)
    instance_name: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=200)
    description: str | None = None
    participant_count: int = Field(default=1, ge=1)
    is_monitored: bool = True


class ConversaGroupUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    participant_count: int | None = Field(default=None, ge=1)
    is_monitored: bool | None = None
    mark_as_read: bool | None = None
    favorite_folder_id: uuid.UUID | None = None


class ConversaGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    group_jid: str
    instance_name: str
    subject: str
    slug: str = ""
    description: str | None = None
    participant_count: int
    is_monitored: bool
    is_announce: bool = False
    me_is_admin: bool = False
    is_participant: bool = True
    can_send_messages: bool = True
    send_restriction_reason: Literal["admins_only", "not_participant"] | None = None
    unread_count: int
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    last_message_direction: str | None = None
    last_message_status: str | None = None
    favorite_folder_id: uuid.UUID | None = None
    favorite_folder_name: str | None = None
    favorite_folder_slug: str | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _compute_send_permission(self) -> "ConversaGroupResponse":
        if not self.is_participant:
            self.can_send_messages = False
            self.send_restriction_reason = "not_participant"
        elif self.is_announce and not self.me_is_admin:
            self.can_send_messages = False
            self.send_restriction_reason = "admins_only"
        else:
            self.can_send_messages = True
            self.send_restriction_reason = None
        return self


class ConversaGroupParticipantResponse(BaseModel):
    jid: str
    contact_id: uuid.UUID | None = None
    mention_token: str
    lid_token: str | None = None
    phone: str | None = None
    display_name: str
    person_id: uuid.UUID | None = None
    person_name: str | None = None
    person_profile_name: str | None = None
    organization_person_id: uuid.UUID | None = None
    organization_person_name: str | None = None
    is_admin: bool = False
    is_super_admin: bool = False
    is_me: bool = False
    can_mention: bool = True


class WhatsAppNumberCheckRequest(BaseModel):
    phones: list[str] = Field(min_length=1, max_length=50)
    instance_name: str | None = Field(default=None, max_length=100)


class WhatsAppNumberCheckItem(BaseModel):
    input: str
    phone: str
    is_registered: bool
    jid: str | None = None


class WhatsAppNumberCheckResponse(BaseModel):
    instance_name: str
    results: list[WhatsAppNumberCheckItem]


class ConversaGroupParticipantInput(BaseModel):
    phone: str = Field(min_length=6, max_length=40)
    name: str | None = Field(default=None, max_length=160)


class ConversaGroupWhatsAppCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=100)
    participants: list[ConversaGroupParticipantInput] = Field(min_length=1, max_length=50)
    instance_name: str | None = Field(default=None, max_length=100)


class ConversaGroupAddParticipantsRequest(BaseModel):
    participants: list[ConversaGroupParticipantInput] = Field(min_length=1, max_length=50)


class ConversaGroupParticipantFailure(BaseModel):
    phone: str | None = None
    jid: str | None = None
    name: str | None = None
    code: int | None = None
    reason: str


class ConversaGroupAddParticipantsResponse(BaseModel):
    added_jids: list[str]
    failed: list[ConversaGroupParticipantFailure] = Field(default_factory=list)
    participants: list[ConversaGroupParticipantResponse] = Field(default_factory=list)


class ConversaGroupMessageCreate(BaseModel):
    sender_jid: str = Field(default="operator@softforge", max_length=140)
    sender_name: str | None = Field(default=None, max_length=160)
    sender_phone: str | None = Field(default=None, max_length=40)
    direction: MessageDirectionLiteral = "outbound"
    message_type: MessageTypeLiteral = "text"
    body: str = Field(default="", max_length=4000)
    media_url: str | None = Field(default=None, max_length=500)
    media_mime_type: str | None = Field(default=None, max_length=100)
    media_data: str | None = None
    media_filename: str | None = Field(default=None, max_length=255)
    stored_file_id: uuid.UUID | None = Field(
        default=None,
        description="ID de arquivo já existente no App Arquivos para envio direto no grupo",
    )
    album_id: str | None = Field(default=None, max_length=120)
    is_voice_note: bool = False
    mentioned_jids: list[str] = Field(default_factory=list)
    quoted_message_id: str | None = Field(default=None, max_length=140)
    quoted_participant: str | None = Field(default=None, max_length=140)
    quoted_sender_name: str | None = Field(default=None, max_length=160)
    quoted_text: str | None = Field(default=None, max_length=2000)


class ConversaGroupMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str = ""
    workspace_id: uuid.UUID
    group_id: uuid.UUID
    sender_jid: str
    sender_name: str
    sender_phone: str | None = None
    direction: str
    message_type: str
    body: str
    media_url: str | None = None
    media_mime_type: str | None = None
    media_filename: str | None = None
    media_thumbnail_url: str | None = None
    media_page_count: int | None = None
    media_file_size_bytes: int | None = None
    media_storage_tier: str | None = None
    caption: str | None = None
    album_id: str | None = None
    stored_file_id: uuid.UUID | None = None
    stored_file_code: str | None = None
    media_deleted: bool = False
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    quoted_message_id: str | None = None
    quoted_participant: str | None = None
    quoted_sender_name: str | None = None
    quoted_text: str | None = None
    external_id: str | None = None
    status: str = "sent"
    delivered_at: datetime | None = None
    read_at: datetime | None = None
    played_at: datetime | None = None
    receipts_json: dict[str, Any] = Field(default_factory=dict)
    transcription_text: str | None = None
    transcription_status: str = "none"
    transcription_provider: str | None = None
    transcription_model: str | None = None
    transcription_error: str | None = None
    transcribed_at: datetime | None = None
    reactions_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    @field_validator("code", mode="before")
    @classmethod
    def _coerce_none_code(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @model_validator(mode="after")
    def _ensure_message_code(self) -> "ConversaGroupMessageResponse":
        clean = (self.code or "").strip().upper()
        self.code = clean if clean else f"MSG-{self.id.hex[:6].upper()}"
        return self


class ConversaMessageByRefResponse(BaseModel):
    scope: Literal["thread", "group"]
    code: str
    thread_id: uuid.UUID | None = None
    thread_code: str | None = None
    group_id: uuid.UUID | None = None
    group_subject: str | None = None
    thread_message: ConversaThreadMessageResponse | None = None
    group_message: ConversaGroupMessageResponse | None = None


class ConversaGroupOpenDirectChatRequest(BaseModel):
    contact_id: uuid.UUID | None = None
    sender_jid: str | None = Field(default=None, max_length=140)
    sender_phone: str | None = Field(default=None, max_length=40)
    sender_name: str | None = Field(default=None, max_length=160)


# =========================================================================
# 5B. Pastas de Favoritos (`conversa_favorites`)
# =========================================================================


class ConversaFavoriteFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target_type: FavoriteFolderTargetTypeLiteral


class ConversaFavoriteFolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    sort_order: int | None = None


class ConversaFavoriteFolderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str = ""
    target_type: str
    sort_order: int = 0
    items_count: int = 0
    unread_count: int = 0
    created_at: datetime
    updated_at: datetime


class ConversaSidebarSummaryResponse(BaseModel):
    inbox_unread_count: int = 0
    groups_unread_count: int = 0
    folders: list[ConversaFavoriteFolderResponse] = Field(default_factory=list)


class ConversaFavoriteFolderAssignItemRequest(BaseModel):
    item_id: uuid.UUID


class ConversaFavoriteContactItemResponse(BaseModel):
    contact_id: uuid.UUID
    contact_name: str
    contact_slug: str = ""
    contact_person_id: uuid.UUID | None = None
    contact_person_name: str | None = None
    contact_person_code: int | None = None
    contact_organization_person_id: uuid.UUID | None = None
    contact_organization_person_name: str | None = None
    contact_organization_person_code: int | None = None
    contact_wa_identity: str
    contact_phone: str | None = None
    contact_ficha: dict[str, Any] = Field(default_factory=dict)
    contact_notes: str | None = None
    contact_favorite_folder_id: uuid.UUID | None = None
    contact_favorite_folder_name: str | None = None
    contact_favorite_folder_slug: str | None = None
    channel: str
    thread_id: uuid.UUID | None = None
    thread_code: str = ""
    status: str = "none"
    ai_paused: bool = False
    unread_count: int = 0
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    last_message_direction: str | None = None
    last_message_status: str | None = None
    last_inbound_at: datetime | None = None
    started_at: datetime | None = None
    closed_at: datetime | None = None
    messages_count: int = 0
    window_open: bool = True
    is_test: bool = False
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 6. Social & Google Meu Negócio (`conversa_social`)
# =========================================================================


class ConversaSocialPostCreate(BaseModel):
    platform: Literal["instagram", "facebook"] = "instagram"
    external_post_id: str = Field(min_length=2, max_length=140)
    permalink: str | None = Field(default=None, max_length=500)
    caption: str = Field(min_length=1, max_length=2200)
    media_url: str | None = Field(default=None, max_length=500)
    likes_count: int = Field(default=0, ge=0)


class ConversaSocialPostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    platform: str
    external_post_id: str
    permalink: str | None = None
    caption: str
    media_url: str | None = None
    likes_count: int
    comments_count: int
    created_at: datetime


class ConversaSocialInteractionCreate(BaseModel):
    post_id: uuid.UUID | None = None
    platform: SocialPlatformLiteral = "instagram"
    interaction_type: SocialInteractionTypeLiteral = "comment"
    external_id: str | None = Field(default=None, max_length=140)
    author_name: str = Field(min_length=1, max_length=160)
    author_handle: str | None = Field(default=None, max_length=120)
    content: str = Field(min_length=1, max_length=2000)
    rating: int | None = Field(default=None, ge=1, le=5)
    sentiment: SocialSentimentLiteral = "neutral"


class ConversaSocialReplyRequest(BaseModel):
    reply_text: str = Field(min_length=1, max_length=2000)


class ConversaSocialStatusUpdate(BaseModel):
    status: SocialStatusLiteral


class ConversaSocialInteractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    post_id: uuid.UUID | None = None
    post_caption: str | None = None
    platform: str
    interaction_type: str
    external_id: str
    author_name: str
    author_handle: str | None = None
    content: str
    rating: int | None = None
    sentiment: str
    status: str
    reply_text: str | None = None
    replied_at: datetime | None = None
    replied_by: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 7. Pipeline Kanban (`conversa_pipeline`) — Fase 3
# =========================================================================

LeadStageLiteral = Literal["novo", "qualificado", "agendado", "proposta", "ganho", "perdido"]
BookingStatusLiteral = Literal["scheduled", "confirmed", "completed", "cancelled", "no_show"]
MeetingProviderLiteral = Literal["google_meet", "zoom", "presencial", "whatsapp_call"]
CapiEventNameLiteral = Literal["Lead", "QualifiedLead", "Schedule", "Purchase"]


class ConversaLeadStageEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    lead_id: uuid.UUID
    from_stage: str | None = None
    to_stage: str
    actor_type: str
    actor_name: str
    reason: str | None = None
    created_at: datetime


class ConversaLeadCreate(BaseModel):
    contact_id: uuid.UUID
    title: str = Field(min_length=2, max_length=180)
    stage: LeadStageLiteral = "novo"
    estimated_value_cents: int = Field(default=0, ge=0)
    source: ContactSourceLiteral = "organico"
    ctwa_clid: str | None = Field(default=None, max_length=160)
    campaign_name: str | None = Field(default=None, max_length=160)
    assigned_to_name: str | None = Field(default=None, max_length=140)
    is_test: bool = False
    notes: str | None = None


class ConversaLeadStageMoveRequest(BaseModel):
    to_stage: LeadStageLiteral
    reason: str | None = Field(default=None, max_length=255)
    actor_type: Literal["operator", "ai", "system"] = "operator"


class ConversaLeadUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    estimated_value_cents: int | None = Field(default=None, ge=0)
    source: ContactSourceLiteral | None = None
    ctwa_clid: str | None = Field(default=None, max_length=160)
    campaign_name: str | None = Field(default=None, max_length=160)
    assigned_to_name: str | None = Field(default=None, max_length=140)
    notes: str | None = None


class ConversaLeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    contact_phone: str | None = None
    contact_ficha: dict[str, Any] = Field(default_factory=dict)
    title: str
    stage: str
    estimated_value_cents: int
    source: str
    ctwa_clid: str | None = None
    campaign_name: str | None = None
    assigned_to_name: str | None = None
    is_test: bool
    notes: str | None = None
    closed_at: datetime | None = None
    stage_events: list[ConversaLeadStageEventResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 8. Agenda & Compromissos (`conversa_bookings`) — Fase 3
# =========================================================================


class ConversaBookingCreate(BaseModel):
    contact_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=180)
    specialist_name: str = Field(default="Especialista Principal", min_length=2, max_length=140)
    starts_at: datetime
    ends_at: datetime
    meeting_provider: MeetingProviderLiteral = "google_meet"
    meeting_url: str | None = Field(default=None, max_length=500)
    notes: str | None = None


class ConversaBookingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    specialist_name: str | None = Field(default=None, min_length=2, max_length=140)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    status: BookingStatusLiteral | None = None
    meeting_provider: MeetingProviderLiteral | None = None
    meeting_url: str | None = Field(default=None, max_length=500)
    notes: str | None = None


class ConversaBookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None
    lead_id: uuid.UUID | None = None
    title: str
    specialist_name: str
    starts_at: datetime
    ends_at: datetime
    status: str
    meeting_provider: str
    meeting_url: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 9. Agente IA, Cérebros Externos e Laboratório (`conversa_agent`) — Fase 3
# =========================================================================


class ConversaAgentConfigUpdate(BaseModel):
    agent_name: str | None = Field(default=None, min_length=2, max_length=120)
    is_enabled: bool | None = None
    group_sender_stamp_enabled: bool | None = None
    model_provider: str | None = Field(default=None, max_length=40)
    model_name: str | None = Field(default=None, max_length=80)
    system_prompt: str | None = None
    qualification_fields: list[str] | None = None
    handoff_keywords: list[str] | None = None
    coalesce_window_ms: int | None = Field(default=None, ge=0, le=30000)
    external_bot_enabled: bool | None = None
    external_bot_url: str | None = Field(default=None, max_length=500)
    external_bot_token: str | None = Field(default=None, max_length=500)
    voice_call_tool_enabled: bool | None = None
    voice_call_require_customer_reply: bool | None = None
    voice_call_offer_ttl_minutes: int | None = Field(default=None, ge=1, le=60)
    voice_call_offer_prompt: str | None = Field(default=None, max_length=1000)
    voice_call_trigger_keywords: list[str] | None = None


class ConversaAgentConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    agent_name: str
    is_enabled: bool
    group_sender_stamp_enabled: bool = True
    model_provider: str
    model_name: str
    system_prompt: str
    qualification_fields: list[str]
    handoff_keywords: list[str]
    coalesce_window_ms: int
    external_bot_enabled: bool
    external_bot_url: str | None = None
    external_bot_token_last4: str | None = None
    voice_call_tool_enabled: bool = False
    voice_call_require_customer_reply: bool = True
    voice_call_offer_ttl_minutes: int = 15
    voice_call_offer_prompt: str = (
        "Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?"
    )
    voice_call_trigger_keywords: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ConversaLabSimulationRequest(BaseModel):
    persona_name: str = Field(default="Cliente Interessado", min_length=2, max_length=120)
    scenario_prompt: str = Field(
        default="Cliente buscando orçamento rápido e tirando dúvidas sobre prazo.",
        min_length=2,
        max_length=1000,
    )
    customer_message: str = Field(min_length=2, max_length=2000)


class ConversaLabRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    persona_name: str
    scenario_prompt: str
    customer_message: str
    agent_reply: str
    extracted_ficha: dict[str, Any]
    judge_score: int
    judge_verdict: str
    judge_feedback: str
    is_test: bool
    created_at: datetime


# =========================================================================
# 10. Resultados & Atribuição Meta Ads CAPI (`conversa_results`) — Fase 3
# =========================================================================


class ConversaCapiEventCreate(BaseModel):
    lead_id: uuid.UUID | None = None
    event_name: CapiEventNameLiteral = "Lead"
    ctwa_clid: str | None = Field(default=None, max_length=160)
    value_cents: int = Field(default=0, ge=0)
    currency: str = Field(default="BRL", max_length=10)
    pixel_id: str | None = Field(default=None, max_length=100)


class ConversaCapiEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    lead_id: uuid.UUID | None = None
    event_name: str
    ctwa_clid: str | None = None
    value_cents: int
    currency: str
    pixel_id: str | None = None
    status: str
    payload_summary: dict[str, Any]
    created_at: datetime


class ConversaResultsSummaryResponse(BaseModel):
    total_leads: int
    stage_counts: dict[str, int]
    pipeline_value_cents: int
    won_value_cents: int
    conversion_rate_pct: float
    open_threads_count: int
    resolved_threads_count: int
    ai_active_pct: float
    avg_lab_judge_score: float
    capi_events_count: int
    ctwa_attributed_leads: int


class ConversaAutoResolveResponse(BaseModel):
    resolved_threads: int
    resolved_groups: int
    inactivity_hours: int


# =========================================================================
# 8. Encaminhamento Unificado Multi-Destino (`messages/forward`)
# =========================================================================


class ConversaForwardItemInput(BaseModel):
    message_type: MessageTypeLiteral = "text"
    body: str = Field(default="", max_length=4000)
    stored_file_id: uuid.UUID | None = None
    media_url: str | None = Field(default=None, max_length=500)
    media_filename: str | None = Field(default=None, max_length=255)
    media_mime_type: str | None = Field(default=None, max_length=100)


class ConversaForwardTargetInput(BaseModel):
    kind: ForwardTargetKindLiteral
    target_id: uuid.UUID
    phone: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, max_length=160)


class ConversaForwardMessagesRequest(BaseModel):
    items: list[ConversaForwardItemInput] = Field(min_length=1, max_length=20)
    targets: list[ConversaForwardTargetInput] = Field(min_length=1, max_length=25)
    caption_override: str | None = Field(default=None, max_length=4000)


class ConversaForwardTargetResult(BaseModel):
    kind: ForwardTargetKindLiteral
    target_id: uuid.UUID
    resolved_thread_id: uuid.UUID | None = None
    resolved_group_id: uuid.UUID | None = None
    success: bool
    sent_count: int = 0
    error: str | None = None


class ConversaForwardMessagesResponse(BaseModel):
    total_targets: int
    succeeded_count: int
    failed_count: int
    results: list[ConversaForwardTargetResult]


# =========================================================================
# 9. Pacotes de Figurinhas, Preferências e Reações (`conversa_stickers`)
# =========================================================================


class ConversaStickerPackCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    sort_order: int = 0


class ConversaStickerPackUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    cover_stored_file_id: uuid.UUID | None = None
    sort_order: int | None = None


class ConversaStickerFromFileCreate(BaseModel):
    stored_file_id: uuid.UUID
    label: str | None = Field(default=None, max_length=120)
    emojis: list[str] = Field(default_factory=list, max_length=16)
    keywords: str | None = Field(default=None, max_length=300)


class ConversaStickerUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    emojis: list[str] | None = Field(default=None, max_length=16)
    keywords: str | None = Field(default=None, max_length=300)
    sort_order: int | None = None


class ConversaStickerItemResponse(BaseModel):
    id: uuid.UUID
    pack_id: uuid.UUID
    stored_file_id: uuid.UUID
    media_url: str
    filename: str
    label: str | None = None
    emojis: list[str] = Field(default_factory=list)
    keywords: str | None = None
    is_animated: bool = False
    is_favorite: bool = False
    use_count: int = 0
    last_used_at: datetime | None = None
    sort_order: int = 0
    created_at: datetime


class ConversaStickerPackResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    cover_stored_file_id: uuid.UUID | None = None
    cover_media_url: str | None = None
    sort_order: int = 0
    stickers_count: int = 0
    stickers: list[ConversaStickerItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ConversaStickerStandaloneItem(BaseModel):
    stored_file_id: uuid.UUID
    sticker_id: uuid.UUID | None = None
    pack_id: uuid.UUID | None = None
    pack_name: str | None = None
    media_url: str
    filename: str
    label: str | None = None
    emojis: list[str] = Field(default_factory=list)
    keywords: str | None = None
    is_animated: bool = False
    is_favorite: bool = False
    use_count: int = 0
    last_used_at: datetime | None = None
    created_at: datetime | None = None


class ConversaStickerLibraryResponse(BaseModel):
    packs: list[ConversaStickerPackResponse] = Field(default_factory=list)
    favorites: list[ConversaStickerStandaloneItem] = Field(default_factory=list)
    recents: list[ConversaStickerStandaloneItem] = Field(default_factory=list)
    received: list[ConversaStickerStandaloneItem] = Field(default_factory=list)


class ConversaStickerFavoriteStateResponse(BaseModel):
    stored_file_id: uuid.UUID
    is_favorite: bool


class ConversaMessageReactionRequest(BaseModel):
    emoji: str = Field(default="", max_length=32)


class ConversaMessageReactionResponse(BaseModel):
    message_id: uuid.UUID
    external_id: str | None = None
    emoji: str
    reactions_json: dict[str, Any] = Field(default_factory=dict)


MessageTemplateCategoryLiteral = Literal["system", "custom"]


class ConversaMessageTemplateCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=255)
    shortcut: str | None = Field(default=None, max_length=40)
    body: str = Field(..., min_length=1, max_length=4000)
    is_active: bool = True
    sort_order: int = 0


class ConversaMessageTemplateUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=255)
    shortcut: str | None = Field(default=None, max_length=40)
    body: str | None = Field(default=None, min_length=1, max_length=4000)
    is_active: bool | None = None
    sort_order: int | None = None


class ConversaMessageTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    key: str
    title: str
    description: str | None = None
    category: MessageTemplateCategoryLiteral
    shortcut: str | None = None
    body: str
    default_body: str | None = None
    required_variables: list[str] = Field(default_factory=list)
    available_variables: list[str] = Field(default_factory=list)
    is_system: bool
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


# =========================================================================
# 13. Chamadas de Voz WhatsApp 1:1 & Ofertas do Agente IA (`conversa_calls`)
# =========================================================================

CallDirectionLiteral = Literal["inbound", "outbound", "ai_handoff"]
CallStatusLiteral = Literal[
    "ringing",
    "handoff_pending",
    "connecting",
    "active",
    "reconnecting",
    "ended",
    "rejected",
    "missed",
    "failed",
]
CallOfferStatusLiteral = Literal["pending_confirmation", "consumed", "expired", "cancelled"]


class ConversaCallResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    instance_id: uuid.UUID | None = None
    thread_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    operator_user_id: uuid.UUID | None = None
    ai_offer_id: uuid.UUID | None = None
    whatsapp_call_id: str | None = None
    direction: str
    status: str
    peer_jid: str | None = None
    peer_phone: str | None = None
    peer_name: str | None = None
    contact_name: str | None = None
    contact_avatar_url: str | None = None
    thread_code: str | None = None
    ai_reason: str | None = None
    ai_summary: str | None = None
    muted: bool = False
    end_reason: str | None = None
    duration_seconds: int = 0
    telemetry: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime
    answered_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ConversaCallOutboundRequest(BaseModel):
    thread_id: uuid.UUID
    sdp_offer: str | None = None
    instance_id: uuid.UUID | None = None


class ConversaCallAcceptRequest(BaseModel):
    sdp_offer: str | None = None


class ConversaCallSDPRequest(BaseModel):
    sdp_offer: str = Field(..., min_length=10)


class ConversaCallEndRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=60)


class ConversaCallMuteRequest(BaseModel):
    muted: bool


class ConversaCallActionResponse(BaseModel):
    call: ConversaCallResponse
    sdp_answer: str | None = None


class ConversaCallOfferCreateRequest(BaseModel):
    thread_id: uuid.UUID
    reason: str = Field(..., min_length=3, max_length=500)
    summary: str | None = Field(default=None, max_length=2000)
    message_to_customer: str | None = Field(default=None, max_length=1000)
    send_message: bool = False
    ttl_minutes: int = Field(default=15, ge=1, le=60)


class ConversaCallOfferConfirmRequest(BaseModel):
    customer_confirmed: bool
    confirmation_evidence: str | None = Field(default=None, max_length=1000)
    require_customer_reply: bool = False


class ConversaCallOfferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    thread_id: uuid.UUID
    contact_id: uuid.UUID
    status: str
    reason: str
    summary: str | None = None
    message_to_customer: str | None = None
    offered_by: str
    offered_at: datetime
    expires_at: datetime
    confirmed_at: datetime | None = None
    confirmation_evidence: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversaCallReconcileResponse(BaseModel):
    checked: int
    reconciled_ids: list[uuid.UUID] = Field(default_factory=list)


class ConversaCallInstanceDiagnostic(BaseModel):
    instance_id: uuid.UUID
    name: str
    phone_number: str | None = None
    status: str
    enable_voice_calls: bool
    reject_calls: bool
    gateway_connected: bool = False
    gateway_voice_enabled: bool = False
    ready: bool = False


class ConversaCallDiagnosticsResponse(BaseModel):
    gateway_reachable: bool
    webrtc_udp_port: int = 0
    webrtc_public_ips: list[str] = Field(default_factory=list)
    stun_urls: list[str] = Field(default_factory=list)
    udp_configured: bool = False
    public_ip_configured: bool = False
    voice_ready: bool = False
    instances: list[ConversaCallInstanceDiagnostic] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)



