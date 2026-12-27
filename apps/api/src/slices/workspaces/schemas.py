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
    allowed_modules: list[str] | None = None
    created_at: datetime


class AddMemberRequest(BaseModel):
    """Schema para criar/vincular usuário no workspace a partir de uma Pessoa."""

    email: EmailStr = Field(description="E-mail do usuário a ser criado ou vinculado")
    role: WorkspaceRole = Field(
        default=WorkspaceRole.MEMBER, description="Nível de permissão base (RBAC)"
    )
    custom_role_key: str | None = Field(
        default=None,
        max_length=60,
        description="Chave opcional de papel customizado do workspace",
    )
    allowed_modules: list[str] | None = Field(
        default=None,
        description="Lista de módulos permitidos (ex.: ['carroz']). None/vazio significa acesso completo ao SoftForge.",
    )
    person_id: uuid.UUID | None = Field(
        default=None,
        description="ID da Pessoa cadastrada em Pessoas vinculada a este usuário",
    )
    person_name: str | None = Field(
        default=None,
        max_length=255,
        description="Nome completo (usado para cadastro rápido de Pessoa e/ou criação da conta User)",
    )
    person_doc_num: str | None = Field(
        default=None,
        max_length=30,
        description="CPF/CNPJ opcional para cadastro rápido da Pessoa",
    )
    person_whatsapp_phone: str | None = Field(
        default=None,
        max_length=40,
        description="Telefone/WhatsApp opcional para cadastro rápido da Pessoa",
    )
    person_is_employee: bool = Field(
        default=True,
        description="Quando criar Pessoa rápida, marca como Colaborador por padrão",
    )
    initial_password: str | None = Field(
        default=None,
        min_length=8,
        max_length=128,
        description="Senha inicial para criar conta User imediatamente caso o e-mail ainda não possua conta",
    )


class UpdateMemberRoleRequest(BaseModel):
    """Schema para alterar papel RBAC, vínculo de Pessoa ou reativação de acesso de membro."""

    role: WorkspaceRole | None = Field(
        default=None, description="Novo nível de permissão base (opcional quando apenas reativando/vinculando)"
    )
    custom_role_key: str | None = Field(
        default=None,
        max_length=60,
        description="Chave opcional de papel customizado do workspace",
    )
    allowed_modules: list[str] | None = Field(
        default=None,
        description="Lista de módulos permitidos (None/vazio restaura acesso completo ao SoftForge)",
    )
    person_id: uuid.UUID | None = Field(
        default=None,
        description="ID da Pessoa em Pessoas para vincular/trocar neste usuário",
    )
    reactivate_person_access: bool = Field(
        default=False,
        description="Restaura status='active' e remove da lixeira a Pessoa vinculada",
    )


class ResetMemberPasswordRequest(BaseModel):
    """Schema para redefinição administrativa de senha de um usuário do workspace."""

    new_password: str = Field(
        min_length=8,
        max_length=128,
        description="Nova senha de acesso definida pelo administrador",
    )


class WorkspaceMemberResponse(BaseModel):
    """Schema de detalhes de um usuário/membro do workspace e seu vínculo em Pessoas."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    # Leitura não revalida o e-mail: a validação é na entrada. Com EmailStr, um único
    # cadastro legado fora do padrão derrubava a lista inteira com erro 500.
    email: str
    full_name: str
    avatar_url: str | None = None
    role: WorkspaceRole
    custom_role_key: str | None = None
    role_label: str | None = None
    allowed_modules: list[str] | None = None
    person_id: uuid.UUID | None = None
    person_code: int | None = None
    person_name: str | None = None
    person_status: str | None = None
    person_is_trashed: bool = False
    access_suspended: bool = False
    user_created: bool = False
    created_at: datetime


class WorkspaceMemberListResponse(BaseModel):
    """Schema para listagem de membros do workspace."""

    items: list[WorkspaceMemberResponse]
    total: int


class WorkspaceInviteCreate(BaseModel):
    """Schema para emissão de um novo convite de usuário (opcionalmente vinculado a uma Pessoa)."""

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
    allowed_modules: list[str] | None = Field(
        default=None,
        description="Lista opcional de módulos permitidos ao convidado",
    )
    person_id: uuid.UUID | None = Field(
        default=None,
        description="ID da Pessoa em Pessoas associada a este convite",
    )
    person_name: str | None = Field(
        default=None,
        max_length=255,
        description="Nome para cadastro rápido de Pessoa caso person_id não seja informado",
    )
    person_doc_num: str | None = Field(
        default=None,
        max_length=30,
        description="CPF/CNPJ opcional para cadastro rápido de Pessoa",
    )
    person_whatsapp_phone: str | None = Field(
        default=None,
        max_length=40,
        description="WhatsApp opcional para cadastro rápido de Pessoa",
    )
    person_is_employee: bool = Field(
        default=True,
        description="Marca Pessoa rápida como Colaborador",
    )


class WorkspaceInviteResponse(BaseModel):
    """Schema de dados do convite de equipe."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    invited_by_user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    person_code: int | None = None
    person_name: str | None = None
    email: str
    role: WorkspaceRole
    custom_role_key: str | None = None
    allowed_modules: list[str] | None = None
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

