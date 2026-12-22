from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class CpfCheckRequest(BaseModel):
    """Requisição para checar existência de cadastro pelo CPF."""

    cpf: str = Field(min_length=11, max_length=18, description="CPF com ou sem pontuação")
    workspace_slug: str | None = Field(default=None, max_length=100)
    base_slug: str | None = Field(default=None, max_length=120)
    base_id: uuid.UUID | None = None


class CpfCheckResponse(BaseModel):
    """Resumo seguro retornado na checagem inicial de CPF."""

    exists: bool
    has_password: bool
    needs_birthdate: bool
    masked_name: str | None = None
    person_id: uuid.UUID | None = None


class CpfLoginRequest(BaseModel):
    """Autenticação rápida por CPF com senha ou data de nascimento."""

    cpf: str = Field(min_length=11, max_length=18)
    password: str | None = Field(default=None, min_length=4, max_length=128)
    birth_date: date | None = Field(default=None)
    workspace_slug: str | None = Field(default=None, max_length=100)
    base_slug: str | None = Field(default=None, max_length=120)
    base_id: uuid.UUID | None = None


class CpfRegisterRequest(BaseModel):
    """Auto-cadastro rápido de Legendário / Senderista por CPF."""

    cpf: str = Field(min_length=11, max_length=18)
    name: str = Field(min_length=2, max_length=180)
    birth_date: date
    phone: str = Field(min_length=8, max_length=30)
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)
    numero_id: str | None = Field(default=None, max_length=30)
    workspace_slug: str | None = Field(default=None, max_length=100)
    base_slug: str | None = Field(default=None, max_length=120)
    base_id: uuid.UUID | None = None


class LegendarioGoogleLinkRequest(BaseModel):
    """Vinculação ou login via Google OAuth associado a um CPF."""

    provider_user_id: str = Field(min_length=2, max_length=255)
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=180)
    avatar_url: str | None = Field(default=None, max_length=500)
    cpf: str | None = Field(default=None, max_length=18)
    workspace_slug: str | None = Field(default=None, max_length=100)
    base_slug: str | None = Field(default=None, max_length=120)
    base_id: uuid.UUID | None = None


class LegendarioUserSummary(BaseModel):
    """Dados do usuário/legendário retornados no payload de autenticação."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    person_id: uuid.UUID | None = None
    email: str
    full_name: str
    avatar_url: str | None = None
    role: str
    workspace_role: str
    allowed_modules: list[str] | None = None
    numero_id: str | None = None
    cpf: str | None = None
    birth_date: date | None = None


class LegendarioAuthResponse(BaseModel):
    """Resposta padrão de autenticação da fatia Legendários."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    workspace_id: uuid.UUID
    base_id: uuid.UUID | None = None
    base_slug: str | None = None
    base_name: str | None = None
    user: LegendarioUserSummary
    needs_birthdate_completion: bool = False


class LegendarioMeResponse(BaseModel):
    """Snapshot do usuário Legendário autenticado."""

    workspace_id: uuid.UUID
    base_id: uuid.UUID | None = None
    base_slug: str | None = None
    base_name: str | None = None
    user: LegendarioUserSummary
    needs_birthdate_completion: bool = False
