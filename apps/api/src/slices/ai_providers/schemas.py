import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProviderSlugLiteral = Literal[
    "openrouter",
    "groq",
    "openai_compatible",
    "openai",
    "gemini",
    "anthropic",
]
AiCapabilityLiteral = Literal[
    "chat",
    "audio_transcription",
    "fast_task",
    "embeddings",
]

ALL_AI_CAPABILITIES: tuple[AiCapabilityLiteral, ...] = (
    "chat",
    "audio_transcription",
    "fast_task",
    "embeddings",
)

ROUTABLE_AI_CAPABILITIES: tuple[AiCapabilityLiteral, ...] = (
    "audio_transcription",
    "fast_task",
    "embeddings",
)


class AiDriverInfoResponse(BaseModel):
    slug: ProviderSlugLiteral
    label: str
    description: str
    default_base_url: str | None = None
    requires_base_url: bool = False
    supports_model_discovery: bool = True
    supported_capabilities: list[AiCapabilityLiteral] = Field(default_factory=list)


class AiProviderConnectionCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    provider_slug: ProviderSlugLiteral
    api_key: str = Field(min_length=3, max_length=2000)
    base_url: str | None = Field(default=None, max_length=500)
    extra_headers_json: dict[str, str] = Field(default_factory=dict)
    is_active: bool = True


class AiProviderConnectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    provider_slug: ProviderSlugLiteral | None = None
    api_key: str | None = Field(default=None, max_length=2000)
    base_url: str | None = Field(default=None, max_length=500)
    extra_headers_json: dict[str, str] | None = None
    is_active: bool | None = None


class AiProviderConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    provider_slug: str
    api_key_masked: str
    api_key_last4: str | None = None
    has_api_key: bool = True
    base_url: str | None = None
    extra_headers_json: dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    last_tested_at: datetime | None = None
    last_test_status: str | None = None
    last_test_error: str | None = None
    models_count: int = 0
    created_at: datetime
    updated_at: datetime


class AiConnectionTestResponse(BaseModel):
    ok: bool
    connection_id: uuid.UUID
    provider_slug: str
    tested_model: str | None = None
    discovered_models_count: int = 0
    latency_ms: int
    message: str


def _default_chat_capabilities() -> list[AiCapabilityLiteral]:
    return ["chat"]


class AiProviderModelCreate(BaseModel):
    connection_id: uuid.UUID
    model_id: str = Field(min_length=1, max_length=160)
    display_name: str | None = Field(default=None, max_length=200)
    capabilities_json: list[AiCapabilityLiteral] = Field(default_factory=_default_chat_capabilities)
    context_window: int | None = Field(default=None, ge=1)
    pricing_json: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class AiProviderModelUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    capabilities_json: list[AiCapabilityLiteral] | None = None
    context_window: int | None = Field(default=None, ge=1)
    is_enabled: bool | None = None


class AiProviderModelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    connection_id: uuid.UUID
    connection_name: str | None = None
    provider_slug: str | None = None
    model_id: str
    display_name: str
    capabilities_json: list[str] = Field(default_factory=list)
    context_window: int | None = None
    pricing_json: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool
    is_synced: bool
    created_at: datetime
    updated_at: datetime


class AiSyncModelsResponse(BaseModel):
    connection_id: uuid.UUID
    provider_slug: str
    total_discovered: int
    created_count: int
    updated_count: int
    models: list[AiProviderModelResponse] = Field(default_factory=list)


class AiCapabilityRouteUpsert(BaseModel):
    primary_connection_id: uuid.UUID | None = None
    primary_model: str | None = Field(default=None, max_length=160)
    fallback_connection_id: uuid.UUID | None = None
    fallback_model: str | None = Field(default=None, max_length=160)
    config_json: dict[str, Any] = Field(default_factory=dict)


class AiCapabilityRouteResponse(BaseModel):
    id: uuid.UUID | None = None
    workspace_id: uuid.UUID
    capability: AiCapabilityLiteral
    primary_connection_id: uuid.UUID | None = None
    primary_connection_name: str | None = None
    primary_provider_slug: str | None = None
    primary_model: str | None = None
    fallback_connection_id: uuid.UUID | None = None
    fallback_connection_name: str | None = None
    fallback_provider_slug: str | None = None
    fallback_model: str | None = None
    config_json: dict[str, Any] = Field(default_factory=dict)
    is_configured: bool = False
    updated_at: datetime | None = None


class AiUsageLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID | None = None
    connection_id: uuid.UUID | None = None
    provider_slug: str
    model_id: str
    capability: str
    source_module: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    audio_seconds: float | None = None
    estimated_cost_usd: float | None = None
    latency_ms: int
    status: str
    error_message: str | None = None
    created_at: datetime


class AiUsageSummaryResponse(BaseModel):
    total_calls: int
    success_calls: int
    error_calls: int
    total_tokens: int
    total_audio_seconds: float
    total_estimated_cost_usd: float
    avg_latency_ms: int
    recent_logs: list[AiUsageLogResponse] = Field(default_factory=list)


class AiCatalogModelItem(BaseModel):
    connection_id: uuid.UUID
    connection_name: str
    provider_slug: str
    model_id: str
    display_name: str
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    is_primary_for: list[str] = Field(default_factory=list)


class AiCapabilityStatusItem(BaseModel):
    capability: AiCapabilityLiteral
    is_configured: bool
    primary_connection_id: uuid.UUID | None = None
    primary_connection_name: str | None = None
    primary_provider_slug: str | None = None
    primary_model: str | None = None
    has_fallback: bool = False


class AiCatalogConnectionItem(BaseModel):
    id: uuid.UUID
    name: str
    provider_slug: str
    is_active: bool = True


class AiCatalogResponse(BaseModel):
    workspace_id: uuid.UUID
    capabilities: list[AiCapabilityStatusItem] = Field(default_factory=list)
    connections: list[AiCatalogConnectionItem] = Field(default_factory=list)
    models: list[AiCatalogModelItem] = Field(default_factory=list)
