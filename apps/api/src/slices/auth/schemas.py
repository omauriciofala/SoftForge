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

    refresh_token: str = Field(description="Token de refresh válido")


class UserResponse(BaseModel):
    """Schema com dados públicos do usuário."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    avatar_url: str | None = None
    preferred_font_scale: str | None = None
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
    preferred_font_scale: str | None = Field(
        default=None,
        max_length=20,
        description="Escala de fonte individual do usuário (ex: '110%'), ou vazio/null para seguir o tema global (/temas)",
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


class OAuthCallbackResponse(BaseModel):
    """Schema retornado após autenticação social bem-sucedida."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse
    is_new_user: bool = Field(..., description="Indica se uma nova conta foi criada ou se foi vinculada")
