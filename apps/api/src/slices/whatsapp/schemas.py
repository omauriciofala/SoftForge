import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WhatsAppInstanceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100, description="Nome identificador da instância")
    phone_number: str | None = Field(default=None, max_length=30, description="Número de telefone opcional")


class WhatsAppInstanceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    is_active: bool | None = None


class WhatsAppInstanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    phone_number: str | None
    status: str
    qr_code: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WhatsAppQRCodeResponse(BaseModel):
    instance_id: uuid.UUID
    status: str
    qr_code: str | None = None
    qr_base64: str | None = None


class WhatsAppStatusResponse(BaseModel):
    instance_id: uuid.UUID
    status: str
    phone: str | None = None


class WhatsAppMessageSendRequest(BaseModel):
    to_phone: str = Field(
        min_length=8,
        max_length=30,
        description="Número de destino no formato internacional (ex: 5511999999999)",
    )
    content: str = Field(
        min_length=1,
        max_length=4096,
        description="Conteúdo em texto da mensagem",
    )


class WhatsAppMediaSendRequest(BaseModel):
    to_phone: str = Field(
        min_length=8,
        max_length=30,
        description="Número de destino no formato internacional (ex: 5511999999999)",
    )
    media_type: str = Field(
        description="Tipo de mídia: 'image', 'video', 'audio', ou 'document'"
    )
    media_data: str = Field(
        description="Arquivo codificado em base64 (com ou sem data prefix) ou URL HTTP"
    )
    filename: str | None = Field(
        default=None,
        description="Nome do arquivo incluindo extensão (ex: foto.jpg, video.mp4, audio.ogg)",
    )
    caption: str | None = Field(
        default=None,
        max_length=1024,
        description="Legenda opcional para a imagem ou vídeo",
    )
    is_voice_note: bool = Field(
        default=False,
        description="Se for áudio, define se deve ser enviado como nota de voz nativa (PTT)",
    )


class WhatsAppMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    instance_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    conversation_code: str | None = None
    direction: str
    to_phone: str
    from_phone: str
    content: str
    media_type: str | None = "text"
    media_url: str | None = None
    media_filename: str | None = None
    media_mimetype: str | None = None
    media_size_bytes: int | None = None
    caption: str | None = None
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
