import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    """Schema para criação de nova conta de usuário."""

    email: EmailStr = Field(description="Endereço de e-mail corporativo ou pessoal")
    password: str = Field(min_length=8, description="Senha de acesso (mínimo 8 caracteres)")
    full_name: str = Field(min_length=2, max_length=100, description="Nome completo do usuário")


class UserLoginRequest(BaseModel):
    """Schema para autenticação e obtenção de token."""

    email: EmailStr = Field(description="E-mail cadastrado")
    password: str = Field(description="Senha de acesso")


class TokenResponse(BaseModel):
    """Schema com tokens JWT retornados na autenticação."""

    access_token: str = Field(description="JWT de curta duração para autorização de requisições")
    refresh_token: str = Field(description="Token de renovação para estender a sessão")
    token_type: str = Field(default="bearer", description="Tipo de autenticação (Bearer)")


class RefreshTokenRequest(BaseModel):
    """Schema para solicitar renovação do access token."""

    refresh_token: str | None = Field(
        default=None,
        description="Token de refresh válido (opcional quando enviado via cookie HttpOnly ou keep-alive autenticado)",
    )


class TableColumnSavedState(BaseModel):
    """Estado persistido de ordenação e colunas ocultas de uma grade canônica."""

    order: list[str] = Field(
        default_factory=list, description="Sequência ordenada dos IDs de coluna"
    )
    hidden: list[str] = Field(
        default_factory=list, description="IDs das colunas ocultas pelo usuário"
    )


class UserTableColumnSingleUpdateRequest(BaseModel):
    """Atualização ou restauração da customização de colunas de uma única grid."""

    table_key: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Chave/rota da grid canônica (ex: '/app/pessoas/todas')",
    )
    state: TableColumnSavedState | None = Field(
        default=None,
        description="Estado customizado (order + hidden), ou null para restaurar o padrão da grid",
    )


class UserResponse(BaseModel):
    """Schema com dados públicos do usuário."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    avatar_url: str | None = None
    bio: str | None = None
    job_title: str | None = None
    department: str | None = None
    preferred_font_scale: str | None = None
    table_columns_config: dict[str, TableColumnSavedState] = Field(
        default_factory=dict,
        description="Configurações personalizadas de colunas das grids por rota/tabela do usuário",
    )
    is_active: bool
    is_superuser: bool
    created_at: datetime


class UserProfileUpdateRequest(BaseModel):
    """Schema para atualização dos dados cadastrais e avatar do usuário autenticado."""

    full_name: str | None = Field(
        default=None, min_length=2, max_length=100, description="Nome completo de exibição"
    )
    email: EmailStr | None = Field(default=None, description="Novo endereço de e-mail")
    avatar_url: str | None = Field(
        default=None, max_length=500, description="URL da foto/avatar do usuário (ou vazio para remover)"
    )
    bio: str | None = Field(
        default=None, max_length=500, description="Mini biografia / apresentação do usuário"
    )
    job_title: str | None = Field(
        default=None, max_length=120, description="Cargo ou função do usuário"
    )
    department: str | None = Field(
        default=None, max_length=120, description="Departamento ou área de atuação"
    )
    preferred_font_scale: str | None = Field(
        default=None,
        max_length=20,
        description="Escala de fonte individual do usuário (ex: '110%'), ou vazio/null para seguir o tema global (/temas)",
    )
    table_columns_config: dict[str, TableColumnSavedState] | None = Field(
        default=None,
        description="Mapa completo de configurações de colunas das grids por rota/tabela",
    )


class UserPasswordChangeRequest(BaseModel):
    """Schema para alteração de senha do usuário autenticado."""

    current_password: str = Field(
        default="", description="Senha atual (obrigatória para contas com senha cadastrada)"
    )
    new_password: str = Field(
        min_length=8, max_length=128, description="Nova senha de acesso (mínimo 8 caracteres)"
    )


class OAuthAuthorizeResponse(BaseModel):
    """Schema de resposta para início do fluxo OAuth2."""

    authorization_url: str = Field(..., description="URL de redirecionamento para login no provedor")
    state: str = Field(..., description="Token de proteção contra CSRF")
    provider: str = Field(..., description="Nome do provedor (google, github)")


class OAuthExchangeRequest(BaseModel):
    """Schema para troca de ticket OAuth one-time por tokens first-party."""

    ticket: str = Field(..., min_length=16, max_length=256)


class OAuthCallbackResponse(BaseModel):
    """Schema retornado após autenticação social bem-sucedida."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse
    is_new_user: bool = Field(..., description="Indica se uma nova conta foi criada ou se foi vinculada")


class OAuthLinkedAccountResponse(BaseModel):
    """Detalhe de conta OAuth vinculada ao usuário."""

    provider: str
    provider_email: str | None = None
    linked_at: datetime | None = None


class OAuthProviderStatusResponse(BaseModel):
    """Disponibilidade de um provedor OAuth no servidor."""

    enabled: bool
    configured: bool


class OAuthProvidersListResponse(BaseModel):
    """Provedores sociais suportados e habilitados no login."""

    google: OAuthProviderStatusResponse


class OAuthLinkResultResponse(BaseModel):
    """Resposta JSON após vincular uma conta OAuth a um usuário existente."""

    linked: bool = True
    provider: str
    provider_email: str | None = None


class OAuthTransferRequest(BaseModel):
    """Pedido de troca de cadastro emitido no retorno do provedor OAuth."""

    ticket: str = Field(..., min_length=16, max_length=200)


class OAuthTransferPreviewResponse(BaseModel):
    """O que muda se o usuário confirmar a troca da conta OAuth para o cadastro atual."""

    provider: str
    provider_email: str
    from_email: str
    to_email: str
    can_transfer: bool = Field(
        ..., description="Falso quando o outro cadastro ficaria sem nenhuma forma de entrar."
    )


class UserSecuritySummaryResponse(BaseModel):
    """Resumo de métodos de acesso e sessões ativas do usuário autenticado."""

    email: EmailStr
    has_password: bool
    oauth_providers: list[str] = Field(default_factory=list)
    oauth_accounts: list[OAuthLinkedAccountResponse] = Field(default_factory=list)
    google_oauth_configured: bool = False
    active_sessions_count: int = 0


class RevokeOtherSessionsResponse(BaseModel):
    """Resultado do encerramento seletivo de outras sessões do usuário."""

    revoked_count: int
    active_sessions_count: int
    message: str
