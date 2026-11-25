import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AiAssistantInteractionScope = Literal["ai_chat", "dev_tasks"]
ALL_ASSISTANT_INTERACTION_SCOPES: tuple[AiAssistantInteractionScope, ...] = (
    "ai_chat",
    "dev_tasks",
)


def _dedupe_interaction_scopes(
    raw_scopes: list[AiAssistantInteractionScope],
) -> list[AiAssistantInteractionScope]:
    seen: set[str] = set()
    ordered: list[AiAssistantInteractionScope] = []
    for item in raw_scopes:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


class AiPromptTemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    slug: str | None = Field(default=None, max_length=120)
    category: str = Field(default="geral", min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=1000)
    content: str = Field(min_length=1, max_length=16000)
    tags_json: list[str] = Field(default_factory=list)
    is_active: bool = True


class AiPromptTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=1000)
    content: str | None = Field(default=None, min_length=1, max_length=16000)
    tags_json: list[str] | None = None
    is_active: bool | None = None


class AiPromptTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    category: str
    description: str | None = None
    content: str
    variables_json: list[str] = Field(default_factory=list)
    tags_json: list[str] = Field(default_factory=list)
    version: int
    is_active: bool
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class AiPromptRenderRequest(BaseModel):
    variables: dict[str, str] = Field(default_factory=dict)


class AiPromptRenderResponse(BaseModel):
    template_id: uuid.UUID
    rendered_content: str
    missing_variables: list[str] = Field(default_factory=list)


def _default_create_interaction_scopes() -> list[AiAssistantInteractionScope]:
    return ["ai_chat"]


class AiAssistantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    slug: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    icon: str = Field(default="robot", max_length=60)
    system_prompt: str = Field(min_length=1, max_length=16000)
    prompt_template_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID
    model_override: str = Field(min_length=1, max_length=160)
    interaction_scopes: list[AiAssistantInteractionScope] = Field(
        default_factory=_default_create_interaction_scopes
    )
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)
    rag_enabled: bool = True
    is_default: bool = False
    is_active: bool = True

    @field_validator("model_override")
    @classmethod
    def validate_model_override(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Informe o modelo do Assistente.")
        return clean

    @field_validator("interaction_scopes")
    @classmethod
    def validate_interaction_scopes(
        cls, value: list[AiAssistantInteractionScope]
    ) -> list[AiAssistantInteractionScope]:
        return _dedupe_interaction_scopes(value)


class AiAssistantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    description: str | None = Field(default=None, max_length=1000)
    icon: str | None = Field(default=None, max_length=60)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=16000)
    prompt_template_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    model_override: str | None = Field(default=None, max_length=160)
    interaction_scopes: list[AiAssistantInteractionScope] | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)
    rag_enabled: bool | None = None
    is_default: bool | None = None
    is_active: bool | None = None

    @field_validator("model_override")
    @classmethod
    def validate_optional_model_override(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("Informe um modelo válido para o Assistente.")
        return clean

    @field_validator("interaction_scopes")
    @classmethod
    def validate_optional_interaction_scopes(
        cls, value: list[AiAssistantInteractionScope] | None
    ) -> list[AiAssistantInteractionScope] | None:
        if value is None:
            return None
        return _dedupe_interaction_scopes(value)

    @model_validator(mode="after")
    def validate_non_null_provider_and_model(self) -> "AiAssistantUpdate":
        if "provider_connection_id" in self.model_fields_set and self.provider_connection_id is None:
            raise ValueError("Provedor / Conexão é obrigatório para o Assistente.")
        if "model_override" in self.model_fields_set and not (self.model_override or "").strip():
            raise ValueError("Modelo é obrigatório para o Assistente.")
        return self


class AiAssistantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    icon: str
    system_prompt: str
    prompt_template_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    model_override: str | None = None
    interaction_scopes: list[str] = Field(default_factory=list)
    temperature: float
    max_tokens: int | None = None
    rag_enabled: bool
    is_default: bool
    is_active: bool
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
