from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class RdoLoginRequest(BaseModel):
    """Payload de login unificado do módulo RDO (e-mail, login_alias ou telefone BR)."""

    identifier: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=1, max_length=255)
    workspace_slug: str | None = Field(default=None, max_length=100)


class RdoUserSummary(BaseModel):
    """Dados seguros do usuário autenticado no contexto RDO."""

    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str | None = None
    is_active: bool = True
    is_superuser: bool = False


class RdoProfileSummary(BaseModel):
    """Snapshot seguro do RdoUserProfile (nunca expõe tarifas de terceiros)."""

    id: uuid.UUID | None = None
    user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    perfil: str
    login_alias: str | None = None
    apelido_rdo: str | None = None
    ativo: bool = True
    is_staff: bool = False
    is_admin: bool = False


class RdoAuthResponse(BaseModel):
    """Resposta de autenticação do módulo RDO."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: RdoUserSummary
    workspace_id: uuid.UUID
    workspace_slug: str
    rdo_profile: RdoProfileSummary


class RdoMeResponse(BaseModel):
    """Snapshot do usuário autenticado em GET /api/v1/rdo/auth/me."""

    user: RdoUserSummary
    workspace_id: uuid.UUID
    workspace_slug: str
    rdo_profile: RdoProfileSummary


class RdoPrestadorObraSummary(BaseModel):
    """Resumo de obra vinculada a um prestador."""

    id: uuid.UUID
    nome: str
    codigo_projeto: str | None = None
    eps: str | None = None
    ativa: bool = True
    data_inicio: str | None = None
    data_termino: str | None = None


class RdoPrestadorMeResponse(BaseModel):
    """Dados do prestador autenticado e suas obras vinculadas (sem tarifas de terceiros)."""

    profile_id: uuid.UUID
    user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    nome: str
    apelido_rdo: str | None = None
    login_alias: str | None = None
    perfil: str
    email: str | None = None
    whatsapp: str | None = None
    ativo: bool = True
    workspace_id: uuid.UUID
    workspace_slug: str
    obras: list[RdoPrestadorObraSummary] = Field(default_factory=list)
