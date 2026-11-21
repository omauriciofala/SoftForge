import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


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


class AiAssistantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    slug: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    icon: str = Field(default="robot", max_length=60)
    system_prompt: str = Field(min_length=1, max_length=16000)
    prompt_template_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    model_override: str | None = Field(default=None, max_length=160)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)
    rag_enabled: bool = True
    is_default: bool = False
    is_active: bool = True


class AiAssistantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    description: str | None = Field(default=None, max_length=1000)
    icon: str | None = Field(default=None, max_length=60)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=16000)
    prompt_template_id: uuid.UUID | None = None
    provider_connection_id: uuid.UUID | None = None
    model_override: str | None = Field(default=None, max_length=160)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)
    rag_enabled: bool | None = None
    is_default: bool | None = None
    is_active: bool | None = None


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
    temperature: float
    max_tokens: int | None = None
    rag_enabled: bool
    is_default: bool
    is_active: bool
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
