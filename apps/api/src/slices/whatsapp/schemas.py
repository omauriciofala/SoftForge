import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_REJECT_CALLS_MESSAGE = (
    "Olá! Este canal não recebe chamadas de voz ou vídeo. Por favor, envie uma mensagem de texto ou áudio."
)


class WhatsAppInstanceSettings(BaseModel):
    """Preferências de comportamento da conexão WhatsApp (leitura, celular, chamadas, status e presença)."""

    read_receipt_mode: Literal["on_view", "auto_delay", "on_reply_or_close", "never_on_phone"] = "on_view"
    view_read_delay_seconds: int = Field(default=3, ge=0, le=120)
    auto_read_delay_seconds: int = Field(default=5, ge=0, le=3600)
    reject_calls: bool = False
    reject_calls_message: str = Field(default=DEFAULT_REJECT_CALLS_MESSAGE, max_length=500)
    enable_voice_calls: bool = False
    auto_view_status: bool = False
    always_online: bool = False
    sync_phone_read: bool = True
    ignore_groups: bool = False

    @model_validator(mode="after")
    def _validate_call_flags(self) -> "WhatsAppInstanceSettings":
        if self.reject_calls and self.enable_voice_calls:
            raise ValueError(
                "Não é possível ativar 'enable_voice_calls' e 'reject_calls' simultaneamente na mesma instância."
            )
        return self


class WhatsAppInstanceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100, description="Nome identificador da instância")
    phone_number: str | None = Field(default=None, max_length=30, description="Número de telefone opcional")
    enable_conversa: bool = Field(
        default=True,
        description="Objetivo 1: alimentar Conversa & Relacionamento OmniChannel (Inbox, Grupos, Negócios, Tickets, Agenda)",
    )
    enable_external_api: bool = Field(
        default=True,
        description="Habilitar consumo externo M2M via apikey da instância e Multi-Webhook Fan-Out",
    )
    enable_agentic: bool = Field(
        default=False,
        description="Objetivo 3 (reservado para o futuro): habilitar Canal Agêntico via WhatsApp",
    )
    settings: WhatsAppInstanceSettings | None = None


class WhatsAppInstanceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    is_active: bool | None = None
    enable_conversa: bool | None = None
    enable_external_api: bool | None = None
    enable_agentic: bool | None = None
    settings: WhatsAppInstanceSettings | None = None


class WhatsAppInstanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    phone_number: str | None = None
    jid: str | None = None
    status: str
    qr_code: str | None = None
    api_key_prefix: str | None = None
    api_key: str | None = None
    webhooks_count: int = 0
    enable_storage_vault: bool = Field(
        default=True,
        description="Objetivo 2 (Invariante do Motor): armazenamento deduplicado em Arquivos (ARQ-XXXX) sempre ativo",
    )
    enable_conversa: bool = True
    enable_external_api: bool = True
    enable_agentic: bool = False
    settings: WhatsAppInstanceSettings = Field(default_factory=WhatsAppInstanceSettings)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WhatsAppInstanceRotateKeyResponse(BaseModel):
    instance_id: uuid.UUID
    api_key_prefix: str
    api_key: str


class WhatsAppInstanceWebhookCreate(BaseModel):
    name: str = Field(default="Sistema Conectado", min_length=2, max_length=120)
    url: str = Field(min_length=8, max_length=500, description="URL HTTP/HTTPS receptora dos eventos")
    subscribed_events: list[str] = Field(
        default_factory=lambda: ["ALL"],
        description="Eventos inscritos (ex: ALL, MESSAGE, SEND_MESSAGE, READ_RECEIPT, PRESENCE, HISTORY_SYNC, CONNECTION, GROUP, QRCODE, PICTURE)",
    )
    is_active: bool = True


class WhatsAppInstanceWebhookUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    url: str | None = Field(default=None, min_length=8, max_length=500)
    subscribed_events: list[str] | None = None
    is_active: bool | None = None


class WhatsAppInstanceWebhookResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    instance_id: uuid.UUID
    name: str
    url: str
    secret: str
    subscribed_events: list[str]
    is_active: bool
    last_status_code: int | None = None
    last_triggered_at: datetime | None = None
    failure_count: int = 0
    created_at: datetime
    updated_at: datetime


class WhatsAppWebhookDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subscription_id: uuid.UUID
    instance_id: uuid.UUID
    event_type: str
    status: str
    attempt: int
    response_status_code: int | None = None
    response_excerpt: str | None = None
    error_message: str | None = None
    delivered_at: datetime | None = None
    created_at: datetime


class WhatsAppQRCodeResponse(BaseModel):
    instance_id: uuid.UUID
    status: str
    qr_code: str | None = None
    qr_base64: str | None = None


class WhatsAppStatusResponse(BaseModel):
    instance_id: uuid.UUID
    status: str
    connected: bool = False
    logged_in: bool = False
    phone: str | None = None
    jid: str | None = None
    name: str | None = None


class WhatsAppMessageSendRequest(BaseModel):
    to_phone: str = Field(
        min_length=8,
        max_length=80,
        description="Número de destino ou JID de grupo (@g.us)",
    )
    content: str = Field(
        min_length=1,
        max_length=4096,
        description="Conteúdo em texto da mensagem",
    )
    quoted_message_id: str | None = None
    quoted_participant: str | None = None
    quoted_text: str | None = None
    mentioned_jids: list[str] = Field(default_factory=list)
    mention_all: bool = False
    sender_name: str | None = None
    context_ref: str | None = None


class WhatsAppMediaSendRequest(BaseModel):
    to_phone: str = Field(
        min_length=8,
        max_length=80,
        description="Número de destino ou JID de grupo (@g.us)",
    )
    media_type: str = Field(
        description="Tipo de mídia: 'image', 'video', 'audio', 'document' ou 'sticker'"
    )
    media_data: str | None = Field(
        default=None,
        description="Arquivo codificado em base64 (com ou sem data prefix) ou URL HTTP",
    )
    stored_file_id: uuid.UUID | None = Field(
        default=None,
        description="ID opcional de StoredFile existente no Hub de Arquivos (ARQ-XXXX)",
    )
    stored_file_code: str | None = Field(
        default=None,
        description="Código curto ARQ-XXXX opcional de arquivo existente em Arquivos",
    )
    filename: str | None = Field(
        default=None,
        description="Nome do arquivo incluindo extensão (ex: foto.jpg, video.mp4, audio.ogg)",
    )
    mimetype: str | None = None
    caption: str | None = Field(
        default=None,
        max_length=1024,
        description="Legenda opcional para a imagem, vídeo ou documento",
    )
    is_voice_note: bool = Field(
        default=False,
        description="Se for áudio, define se deve ser enviado como nota de voz nativa (PTT)",
    )
    quoted_message_id: str | None = None
    quoted_participant: str | None = None
    quoted_text: str | None = None
    mentioned_jids: list[str] = Field(default_factory=list)
    mention_all: bool = False
    sender_name: str | None = None
    context_ref: str | None = None


class WhatsAppMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    instance_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    conversation_code: str | None = None
    external_id: str | None = None
    direction: str
    to_phone: str
    from_phone: str
    sender_jid: str | None = None
    sender_name: str | None = None
    context_ref: str | None = None
    content: str
    media_type: str | None = "text"
    media_url: str | None = None
    media_filename: str | None = None
    media_mimetype: str | None = None
    media_size_bytes: int | None = None
    caption: str | None = None
    quoted_message_id: str | None = None
    quoted_text: str | None = None
    mentioned_jids: list[str] = Field(default_factory=list)
    reactions_json: dict[str, str] = Field(default_factory=dict)
    is_edited: bool = False
    is_revoked: bool = False
    status: str
    error_message: str | None = None
    created_at: datetime


class WhatsAppConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    instance_id: uuid.UUID
    contact_phone: str
    contact_name: str | None = None
    code: str
    status: str
    last_message: WhatsAppMessageResponse | None = None
    created_at: datetime
    updated_at: datetime


class WhatsAppWebhookPayload(BaseModel):
    event: str = Field(description="Nome do evento (ex: whatsapp.message.received)")
    payload: dict[str, Any] = Field(description="Dados do evento")
    timestamp: str | None = None


class WhatsAppHistorySyncRequest(BaseModel):
    chat_jid: str = Field(min_length=3, max_length=120, description="JID do chat ou grupo (@s.whatsapp.net ou @g.us)")
    count: int = Field(default=50, ge=1, le=200)
    oldest_msg_id: str | None = None
    oldest_from_me: bool | None = None
    oldest_timestamp: int | None = None
