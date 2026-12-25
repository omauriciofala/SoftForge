"""Schemas Pydantic v2 para Solicitações (Issues — SOL-XXXX) (ADR-0025)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.slices.dev_tasks.models import (
    DevSolicitationAuthorType,
    DevSolicitationStatus,
    DevTaskExecutionMode,
    DevTaskPriority,
    DevTaskType,
)


class SolicitationAttachment(BaseModel):
    code: str = Field(min_length=1, max_length=64, description="Código ARQ-XXXX ou identificador do anexo")
    filename: str | None = Field(default=None, max_length=255)
    mime_type: str | None = Field(default=None, max_length=120)
    url: str | None = Field(default=None, max_length=500)


class SolicitationLabelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#228be6", min_length=3, max_length=24)


class SolicitationLabelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    color: str
    created_at: datetime


class SolicitationMessageCreate(BaseModel):
    content: str = Field(min_length=1, description="Conteúdo da mensagem em Markdown")
    author_type: DevSolicitationAuthorType = Field(default=DevSolicitationAuthorType.HUMAN)
    author_name: str | None = Field(default=None, max_length=120)
    assistant_id: uuid.UUID | None = Field(default=None)
    attachments: list[SolicitationAttachment] = Field(default_factory=list)


class SolicitationMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    solicitation_id: uuid.UUID
    author_type: str
    author_name: str
    user_id: uuid.UUID | None = None
    assistant_id: uuid.UUID | None = None
    event_type: str | None = None
    content: str
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime


class SolicitationLinkedTaskSummary(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    status: str
    execution_mode: str = "full"
    priority: str
    task_type: str
    slice_name: str = "core"
    created_at: datetime


class SolicitationCreate(BaseModel):
    title: str = Field(min_length=2, max_length=220, description="Título conciso da solicitação")
    body: str | None = Field(default=None, description="Descrição livre do problema, contexto ou objetivo")
    project_id: uuid.UUID = Field(description="Projeto obrigatório vinculado (tabela projects)")
    label_ids: list[uuid.UUID] = Field(default_factory=list, description="IDs das etiquetas iniciais")
    label_slugs: list[str] = Field(default_factory=list, description="Slugs das etiquetas iniciais (opcional)")
    attachments: list[SolicitationAttachment] = Field(default_factory=list)
    created_by_name: str | None = Field(default=None, max_length=120)


class SolicitationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=220)
    body: str | None = None
    project_id: uuid.UUID | None = None
    status: DevSolicitationStatus | None = None
    label_ids: list[uuid.UUID] | None = None
    label_slugs: list[str] | None = None
    attachments: list[SolicitationAttachment] | None = None


class SolicitationConvertToTaskRequest(BaseModel):
    execution_mode: DevTaskExecutionMode = Field(
        default=DevTaskExecutionMode.EXPRESS,
        description="Via de execução da tarefa gerada: 'express' ou 'full'",
    )
    title: str | None = Field(default=None, min_length=2, max_length=200)
    instruction: str | None = Field(default=None)
    slice_name: str = Field(default="core", min_length=1, max_length=100)
    task_type: DevTaskType = Field(default=DevTaskType.FEATURE)
    priority: DevTaskPriority = Field(default=DevTaskPriority.MEDIUM)
    verification_command: str | None = Field(default=None, max_length=500)
    target_files: list[str] = Field(default_factory=list)


class SolicitationResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    project_name: str | None = None
    project_slug: str | None = None
    project_domain: str | None = None
    sequence_number: int
    code: str
    title: str
    body: str | None = None
    status: str
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    created_by_id: uuid.UUID | None = None
    created_by_name: str | None = None
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    labels: list[SolicitationLabelResponse] = Field(default_factory=list)
    messages_count: int = 0
    linked_tasks_count: int = 0
    linked_tasks: list[SolicitationLinkedTaskSummary] = Field(default_factory=list)


class SolicitationDetailResponse(SolicitationResponse):
    messages: list[SolicitationMessageResponse] = Field(default_factory=list)


class SolicitationListResponse(BaseModel):
    items: list[SolicitationResponse]
    total: int


class SolicitationStatusCountsResponse(BaseModel):
    total: int = 0
    aberta: int = 0
    em_discussao: int = 0
    convertida: int = 0
    fechada: int = 0


class DevTaskEscalateRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500, description="Motivo da promoção de Via Expressa para Via Completa")
    author: str = Field(default="antigravity", min_length=1, max_length=100)
