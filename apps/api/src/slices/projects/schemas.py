import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProjectKindLiteral = Literal["product", "project", "infra", "library"]
ProjectStatusLiteral = Literal["active", "paused", "maintenance", "archived"]


def _clean_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_fs_path(value: str | None) -> str | None:
    cleaned = _clean_optional_str(value)
    if cleaned is None:
        return None
    if any(ch in cleaned for ch in ("\x00", "\n", "\r")):
        raise ValueError("Caminho de diretório inválido.")
    if not cleaned.startswith("/"):
        raise ValueError("Informe um caminho absoluto começando com '/'.")
    parts = Path(cleaned).parts
    if ".." in parts:
        raise ValueError("Path traversal ('..') não é permitido.")
    return cleaned


def _validate_host(value: str | None) -> str | None:
    cleaned = (_clean_optional_str(value) or "").lower()
    if not cleaned:
        return None
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,63}", cleaned):
        raise ValueError("Use só letras, números, ponto e hífen no nome do servidor.")
    return cleaned


class ProjectCreate(BaseModel):
    """Schema para criação de um projeto como Hub de Contexto de Código & Produto."""

    name: str = Field(min_length=2, max_length=100, description="Nome do projeto")
    slug: str | None = Field(
        default=None,
        max_length=100,
        description="Identificador amigável único no workspace (auto-gerado se omitido)",
    )
    kind: ProjectKindLiteral = Field(default="project", description="Classificação do projeto")
    status: ProjectStatusLiteral = Field(default="active", description="Ciclo de vida do projeto")
    description: str | None = Field(
        default=None, max_length=2000, description="Descrição e escopo técnico do projeto"
    )
    domain: str | None = Field(
        default=None, max_length=160, description="Domínio canônico (casa com domain_target em DevTasks)"
    )
    dev_path: str | None = Field(
        default=None, max_length=255, description="Diretório de trabalho DEV onde agentes PTY atuam"
    )
    prod_path: str | None = Field(
        default=None, max_length=255, description="Diretório de produção (referência somente leitura)"
    )
    execution_host: str | None = Field(
        default=None,
        max_length=64,
        description="Servidor que executa as tarefas do projeto; vazio usa o terminal deste servidor",
    )
    git_repo_url: str | None = Field(default=None, max_length=255, description="URL do repositório Git")
    stack: str | None = Field(default=None, max_length=160, description="Stack tecnológica principal")
    obsidian_path: str | None = Field(
        default=None, max_length=255, description="Caminho da pasta de conhecimento no Obsidian"
    )

    @field_validator("slug", "description", "domain", "git_repo_url", "stack", "obsidian_path")
    @classmethod
    def clean_optional_fields(cls, value: str | None) -> str | None:
        return _clean_optional_str(value)

    @field_validator("execution_host")
    @classmethod
    def validate_execution_host(cls, value: str | None) -> str | None:
        return _validate_host(value)

    @field_validator("dev_path", "prod_path")
    @classmethod
    def validate_paths(cls, value: str | None) -> str | None:
        return _validate_fs_path(value)


class ProjectUpdate(BaseModel):
    """Schema para atualização parcial do projeto."""

    name: str | None = Field(default=None, min_length=2, max_length=100)
    slug: str | None = Field(default=None, max_length=100)
    kind: ProjectKindLiteral | None = None
    status: ProjectStatusLiteral | None = None
    description: str | None = Field(default=None, max_length=2000)
    domain: str | None = Field(default=None, max_length=160)
    dev_path: str | None = Field(default=None, max_length=255)
    prod_path: str | None = Field(default=None, max_length=255)
    execution_host: str | None = Field(
        default=None,
        max_length=64,
        description="Servidor que executa as tarefas do projeto; vazio usa o terminal deste servidor",
    )
    git_repo_url: str | None = Field(default=None, max_length=255)
    stack: str | None = Field(default=None, max_length=160)
    obsidian_path: str | None = Field(default=None, max_length=255)
    is_archived: bool | None = None

    @field_validator("slug", "description", "domain", "git_repo_url", "stack", "obsidian_path")
    @classmethod
    def clean_optional_fields(cls, value: str | None) -> str | None:
        return _clean_optional_str(value)

    @field_validator("execution_host")
    @classmethod
    def validate_execution_host(cls, value: str | None) -> str | None:
        return _validate_host(value)

    @field_validator("dev_path", "prod_path")
    @classmethod
    def validate_paths(cls, value: str | None) -> str | None:
        return _validate_fs_path(value)


class ProjectResponse(BaseModel):
    """Schema com contexto de engenharia e métricas de DevTasks do projeto."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    kind: str = "project"
    status: str = "active"
    description: str | None
    domain: str | None = None
    dev_path: str | None = None
    prod_path: str | None = None
    execution_host: str | None = None
    git_repo_url: str | None = None
    stack: str | None = None
    obsidian_path: str | None = None
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    tasks_count: int = 0
    dev_tasks_count: int = 0
    dev_tasks_open_count: int = 0
    dev_tasks_by_stage: dict[str, int] = Field(default_factory=dict)


class PaginatedProjectsResponse(BaseModel):
    """Schema de lista paginada de projetos."""

    items: list[ProjectResponse]
    total: int
    limit: int
    offset: int
