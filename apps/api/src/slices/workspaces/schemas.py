import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from src.slices.workspaces.models import WorkspaceRole


class WorkspaceCreate(BaseModel):
    """Schema para criação de um novo workspace / tenant."""

    name: str = Field(min_length=2, max_length=100, description="Nome da organização ou workspace")
    slug: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        pattern=r"^[a-z0-9-]+$",
        description="Identificador único em formato slug (opcional, gerado do nome se omitido)",
    )


class WorkspaceUpdate(BaseModel):
    """Schema para atualização de dados do workspace."""

    name: str | None = Field(default=None, min_length=2, max_length=100)
    slug: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
        pattern=r"^[a-z0-9-]+$",
        description="Slug curto do workspace (ex.: rdp)",
    )


class WorkspaceResponse(BaseModel):
    """Schema de resposta com dados do workspace e papel do usuário requisitante."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    owner_id: uuid.UUID
    role: WorkspaceRole | None = None
    custom_role_key: str | None = None
    created_at: datetime


class AddMemberRequest(BaseModel):
    """Schema para adicionar ou convidar membro para o workspace."""

    email: EmailStr = Field(description="E-mail do usuário a ser adicionado")
    role: WorkspaceRole = Field(
        default=WorkspaceRole.MEMBER, description="Nível de permissão base (RBAC)"
    )
    custom_role_key: str | None = Field(
        default=None,
        max_length=60,
        description="Chave opcional de papel customizado do workspace",
    )


class UpdateMemberRoleRequest(BaseModel):
    """Schema para alterar permissão de membro existente."""

    role: WorkspaceRole = Field(description="Novo nível de permissão base")
    custom_role_key: str | None = Field(
        default=None,
        max_length=60,
        description="Chave opcional de papel customizado do workspace",
    )


class WorkspaceMemberResponse(BaseModel):
    """Schema de detalhes de um membro do workspace."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    avatar_url: str | None = None
    role: WorkspaceRole
    custom_role_key: str | None = None
    role_label: str | None = None
    created_at: datetime


class WorkspaceMemberListResponse(BaseModel):
    """Schema para listagem de membros do workspace."""

    items: list[WorkspaceMemberResponse]
    total: int


class WorkspaceInviteCreate(BaseModel):
    """Schema para emissão de um novo convite de equipe."""

    email: EmailStr = Field(description="E-mail corporativo da pessoa convidada")
    role: WorkspaceRole = Field(
        default=WorkspaceRole.MEMBER,
        description="Cargo RBAC base atribuído ao membro quando o convite for aceito",
    )
    custom_role_key: str | None = Field(
        default=None,
        max_length=60,
        description="Chave opcional de papel customizado atribuído ao convidado",
    )


class WorkspaceInviteResponse(BaseModel):
    """Schema de dados do convite de equipe."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    invited_by_user_id: uuid.UUID
    email: str
    role: WorkspaceRole
    custom_role_key: str | None = None
    status: str
    token: str
    expires_at: datetime
    accepted_at: datetime | None = None
    created_at: datetime


class WorkspaceInviteListResponse(BaseModel):
    """Schema de listagem de convites do workspace."""

    items: list[WorkspaceInviteResponse]
    total: int


class WorkspaceInviteAcceptRequest(BaseModel):
    """Schema para aceitar um convite de equipe via token."""

    token: str = Field(min_length=10, description="Token criptográfico do convite recebido")


# --- Schemas de Papéis (Roles), Matriz de Permissões e Configurações Centralizadas por Slice ---


class SlicePermissionFlags(BaseModel):
    """Conjunto de permissões granulares para uma fatia vertical (slice)."""

    view: bool = True
    create: bool = False
    edit: bool = False
    delete: bool = False
    manage: bool = False


class WorkspaceRoleDefinitionCreate(BaseModel):
    """Schema para criar um novo papel customizado no workspace."""

    name: str = Field(min_length=2, max_length=100, description="Nome de exibição do papel")
    role_key: str | None = Field(
        default=None,
        min_length=2,
        max_length=60,
        pattern=r"^[a-z0-9_-]+$",
        description="Identificador único do papel no workspace (gerado do nome se omitido)",
    )
    description: str | None = Field(
        default=None,
        max_length=500,
        description="Descrição das responsabilidades e escopo do papel",
    )
    base_role: WorkspaceRole = Field(
        default=WorkspaceRole.MEMBER,
        description="Nível hierárquico base equivalente (admin, member ou viewer)",
    )
    permissions: dict[str, SlicePermissionFlags] = Field(
        default_factory=dict,
        description="Mapa de permissões por slice_id",
    )


class WorkspaceRoleDefinitionUpdate(BaseModel):
    """Schema para atualizar um papel e/ou sua matriz de permissões por slice."""

    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    base_role: WorkspaceRole | None = None
    permissions: dict[str, SlicePermissionFlags] | None = None


class WorkspaceRoleDefinitionResponse(BaseModel):
    """Schema de resposta de um papel do workspace (nativo ou customizado)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    role_key: str
    name: str
    description: str | None = None
    base_role: WorkspaceRole
    is_system: bool
    permissions: dict[str, SlicePermissionFlags]
    members_count: int = 0
    created_at: datetime
    updated_at: datetime


class WorkspaceSliceConfigResponse(BaseModel):
    """Configuração de governança, visibilidade e vínculo de App de um slice no workspace."""

    slice_id: str
    app_id: str = "core"
    app_label: str = "SoftForge"
    is_enabled: bool = True
    audit_mutations: bool = True
    emit_webhooks: bool = True
    custom_params: dict[str, Any] = Field(default_factory=dict)


class SliceRolePermissionEntry(BaseModel):
    """Entrada de permissão de um papel específico para um determinado slice."""

    role_key: str
    role_name: str
    base_role: WorkspaceRole
    is_system: bool
    permissions: SlicePermissionFlags


class WorkspaceSliceSettingsResponse(BaseModel):
    """Payload consolidado para o Drawer Central de Configurações do Slice (Owner)."""

    workspace_id: uuid.UUID
    slice_id: str
    app_id: str = "core"
    app_label: str = "SoftForge"
    is_enabled: bool = True
    audit_mutations: bool = True
    emit_webhooks: bool = True
    custom_params: dict[str, Any] = Field(default_factory=dict)
    role_permissions: list[SliceRolePermissionEntry]


class WorkspaceSliceSettingsUpdate(BaseModel):
    """Payload para salvar configurações do Slice e permissões por papel a partir do Drawer (Owner)."""

    is_enabled: bool | None = None
    audit_mutations: bool | None = None
    emit_webhooks: bool | None = None
    custom_params: dict[str, Any] | None = None
    role_permissions: dict[str, SlicePermissionFlags] | None = None


class WorkspaceSessionTabItem(BaseModel):
    """Aba aberta de um Aplicativo na sessão persistida do usuário no workspace."""

    app_id: str = Field(min_length=1, max_length=60, description="Identificador do App (ex.: pessoas, financas)")
    last_path: str = Field(min_length=1, max_length=300, description="Última rota interna visitada neste App")


class WorkspaceSessionTabsResponse(BaseModel):
    """Lista de abas abertas na sessão do usuário para este workspace."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    tabs: list[WorkspaceSessionTabItem] = Field(default_factory=list)


class WorkspaceSessionTabsUpdate(BaseModel):
    """Payload para atualizar a lista de abas abertas do usuário neste workspace."""

    tabs: list[WorkspaceSessionTabItem] = Field(default_factory=list)

