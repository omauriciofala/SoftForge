import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AiProviderType = Literal[
    "openrouter",
    "groq",
    "openai",
    "gemini",
    "anthropic",
    "openai_compatible",
]


class AiProviderConfigInfo(BaseModel):
    """Representação pública segura (com chave mascarada) de uma configuração de IA."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID | None = None
    provider: AiProviderType
    model: str
    api_key_masked: str
    has_api_key: bool = True
    base_url: str | None = None
    system_prompt: str | None = None
    temperature: float = 0.7
    is_active: bool = True
    updated_at: datetime


class AiSettingsOverviewResponse(BaseModel):
    """Estado consolidado da conexão de IA para o Workspace e para o Usuário autenticado."""

    active_source: Literal["catalog", "user_override", "workspace_global", "unconfigured"]
    catalog_configured: bool = False
    active_connection_id: uuid.UUID | None = None
    active_connection_name: str | None = None
    effective_provider: AiProviderType | None = None
    effective_model: str | None = None
    workspace_config: AiProviderConfigInfo | None = None
    user_config: AiProviderConfigInfo | None = None


class AiProviderConfigUpsertRequest(BaseModel):
    """Payload para criar ou atualizar uma conexão de provedor de IA."""

    provider: AiProviderType = Field(
        default="openai",
        description="Provedor de IA: openai, gemini, anthropic ou openai_compatible",
    )
    model: str = Field(
        default="gpt-4o-mini",
        min_length=1,
        max_length=120,
        description="Identificador do modelo no provedor (ex.: gpt-4o-mini, gemini-2.5-flash, claude-3-5-sonnet-latest)",
    )
    api_key: str | None = Field(
        default=None,
        description="Chave de API do serviço. Se omitida ou vazia em uma atualização, preserva a chave já salva.",
    )
    base_url: str | None = Field(
        default=None,
        max_length=500,
        description="URL base opcional para provedores compatíveis com OpenAI (OpenRouter, Groq, Ollama, etc.)",
    )
    system_prompt: str | None = Field(
        default=None,
        max_length=4000,
        description="Instrução de sistema padrão enviada ao modelo.",
    )
    temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Temperatura de geração (0.0 a 2.0).",
    )
    is_active: bool = Field(
        default=True,
        description="Define se esta configuração está ativa.",
    )


class AiTestConnectionRequest(BaseModel):
    """Payload para testar a conexão com o serviço de IA antes ou depois de salvar."""

    scope: Literal["workspace", "user"] = Field(
        default="workspace",
        description="Escopo de fallback caso api_key não seja enviada no corpo.",
    )
    provider: AiProviderType = Field(default="openai")
    model: str = Field(default="gpt-4o-mini", min_length=1, max_length=120)
    api_key: str | None = Field(
        default=None,
        description="Chave de API a testar. Se vazia, utiliza a chave já salva no escopo selecionado.",
    )
    base_url: str | None = None


class AiTestConnectionResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    latency_ms: int
    reply_preview: str
    message: str


class AiMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    role: str
    content: str
    provider: str | None = None
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int | None = None
    created_at: datetime


class AiConversationSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    title: str
    dev_task_id: uuid.UUID | None = None
    assistant_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    provider: str | None = None
    model: str | None = None
    created_at: datetime
    updated_at: datetime


class AiConversationDetailResponse(AiConversationSummaryResponse):
    messages: list[AiMessageResponse] = Field(default_factory=list)


class AiConversationCreateRequest(BaseModel):
    title: str = Field(
        default="Nova Conversa",
        min_length=1,
        max_length=255,
    )
    dev_task_id: uuid.UUID | None = None
    assistant_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=160)


class AiConversationUpdateRequest(BaseModel):
    title: str = Field(
        ...,
        min_length=1,
        max_length=255,
    )


class AiSendMessageRequest(BaseModel):
    content: str = Field(
        ...,
        min_length=1,
        max_length=16000,
        description="Mensagem/pergunta enviada pelo operador ao assistente de IA.",
    )
    use_knowledge_rag: bool = Field(
        default=True,
        description="Se verdadeiro e a fatia knowledge estiver disponível, injeta trechos relevantes da Base de Conhecimento do Workspace.",
    )
    assistant_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    model_override: str | None = Field(default=None, max_length=160)


class AiSendMessageResponse(BaseModel):
    conversation: AiConversationSummaryResponse
    user_message: AiMessageResponse
    assistant_message: AiMessageResponse
    active_source: Literal["catalog", "user_override", "workspace_global"]
    knowledge_sources: list[str] = Field(default_factory=list)
