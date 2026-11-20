import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.slices.dev_tasks.models import (
    DevTaskNoteType,
    DevTaskPriority,
    DevTaskStatus,
    DevTaskType,
)


class DevTaskNoteCreate(BaseModel):
    author: str = Field(min_length=1, max_length=100, description="Autor da nota (ex: agente ou humano)")
    note_type: DevTaskNoteType = Field(default=DevTaskNoteType.PROGRESS, description="Tipo da anotação")
    content: str = Field(min_length=1, description="Conteúdo textual da anotação")


class DevTaskNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    author: str
    note_type: str
    content: str
    created_at: datetime


class DevTaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200, description="Título conciso da tarefa de desenvolvimento")
    instruction: str | None = Field(default=None, description="Instrução detalhada para o agente executar a tarefa")
    description: str | None = Field(default=None, description="Alias para instrução detalhada do agente")
    slice_name: str = Field(default="core", min_length=1, max_length=100, description="Fatia vertical (slice) alvo da tarefa")
    project_id: uuid.UUID | None = Field(default=None, description="ID do projeto vinculado (opcional)")
    task_type: DevTaskType = Field(default=DevTaskType.FEATURE, description="Tipo da tarefa")
    priority: DevTaskPriority = Field(default=DevTaskPriority.MEDIUM, description="Nível de prioridade")
    target_files: list[str] = Field(default_factory=list, description="Lista de caminhos de arquivos impactados")
    acceptance_criteria: list[str] = Field(default_factory=list, description="Checklist de critérios de aceite")
    verification_command: str | None = Field(default=None, max_length=500, description="Comando técnico a executar para verificar conclusão")
    git_branch: str | None = Field(default=None, max_length=100, description="Branch git de trabalho")
    assigned_agent: str | None = Field(default=None, max_length=100, description="Identificador do agente de IA alocado")
    code: str | None = Field(default=None, max_length=16, description="Código XXX-XXX opcional (ex.: prévia provisória da aba do agente)")
    terminal_session_id: str | None = Field(default=None, max_length=64, description="UUID da sessão PTY do agente vinculada à tarefa")

    @model_validator(mode="after")
    def reconcile_instruction_and_description(self) -> "DevTaskCreate":
        if self.instruction and not self.description:
            self.description = self.instruction
        elif self.description and not self.instruction:
            self.instruction = self.description
        return self


class DevTaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    instruction: str | None = None
    description: str | None = None
    slice_name: str | None = Field(default=None, min_length=1, max_length=100)
    project_id: uuid.UUID | None = None
    task_type: DevTaskType | None = None
    priority: DevTaskPriority | None = None
    status: DevTaskStatus | None = None
    target_files: list[str] | None = None
    acceptance_criteria: list[str] | None = None
    verification_command: str | None = Field(default=None, max_length=500)
    git_branch: str | None = Field(default=None, max_length=100)
    assigned_agent: str | None = Field(default=None, max_length=100)
    terminal_session_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def reconcile_instruction_and_description(self) -> "DevTaskUpdate":
        if self.instruction is not None and self.description is None:
            self.description = self.instruction
        elif self.description is not None and self.instruction is None:
            self.instruction = self.description
        return self


class DevTaskClaim(BaseModel):
    agent_name: str = Field(min_length=2, max_length=100, description="Nome ou identificador do agente que assume a tarefa")
    terminal_session_id: str | None = Field(default=None, max_length=64, description="UUID da sessão PTY do agente que assumiu a tarefa")


class DevTaskComplete(BaseModel):
    summary: str = Field(min_length=2, description="Resumo técnico das mudanças realizadas e verificação")
    execute_verification: bool = Field(default=True, description="Se True, executa o comando de verificação e exige código 0")


class DevTaskFail(BaseModel):
    reason: str = Field(min_length=2, description="Motivo do impedimento ou da falha técnica")
    is_blocked: bool = Field(default=False, description="Se True, marca como 'blocked'; se False, marca como 'failed'")
    blocker_details: str | None = Field(default=None, description="Detalhes adicionais do bloqueio ou trace de erro")


class DevTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_number: int = 1
    code: str = ""
    formatted_number: str = ""
    terminal_session_id: str | None = None
    slice_name: str = "core"
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    title: str
    instruction: str | None = None
    description: str | None = None
    task_type: str
    priority: str
    status: str
    target_files: list[str]
    acceptance_criteria: list[str]
    verification_command: str | None
    verification_output: str | None
    git_branch: str | None
    assigned_agent: str | None
    created_by_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    notes: list[DevTaskNoteResponse] = []


class DevTaskListResponse(BaseModel):
    items: list[DevTaskResponse]
    total: int
