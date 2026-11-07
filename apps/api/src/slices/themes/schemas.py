import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ThemeTokens(BaseModel):
    """Estrutura dos design tokens universais contidos no manifesto."""

    model_config = ConfigDict(extra="allow")

    colors: dict[str, str] = Field(default_factory=dict, description="Mapa de cores dos tokens universais")
    typography: dict[str, str] = Field(default_factory=dict, description="Tokens de tipografia e fontes")
    geometry: dict[str, str] = Field(default_factory=dict, description="Tokens de geometria, bordas e espaçamentos")


class ThemeAssets(BaseModel):
    """Folhas de estilo e scripts adicionais necessários para o tema."""

    model_config = ConfigDict(extra="allow")

    stylesheets: list[str] = Field(default_factory=list, description="Lista de folhas de estilo CSS")
    scripts: list[str] = Field(default_factory=list, description="Lista de scripts JS")


class ThemeManifest(BaseModel):
    """Manifesto declarativo universal de um tema (softforge-theme.json)."""

    model_config = ConfigDict(extra="allow")

    name: str = Field(..., description="Nome amigável do tema")
    slug: str = Field(..., description="Identificador único em formato kebab-case")
    version: str = Field(default="1.0.0", description="Versão do tema")
    engine: str = Field(..., description="Motor visual ou framework (ex: react, vue, svelte, other)")
    author: str | None = Field(default=None, description="Autor ou mantenedor do tema")
    description: str | None = Field(default=None, description="Breve descrição da proposta visual")
    homepage: str | None = Field(default=None, description="URL de documentação do tema")
    preview_image: str | None = Field(default=None, description="Caminho relativo para imagem de prévia")
    tokens: ThemeTokens = Field(default_factory=ThemeTokens, description="Design tokens universais")
    assets: ThemeAssets = Field(default_factory=ThemeAssets, description="Recursos estáticos do tema")


class WorkspaceThemeRead(BaseModel):
    """Configurações visuais consolidadas e tokens avaliados para o workspace."""

    model_config = ConfigDict(from_attributes=True)

    workspace_id: uuid.UUID = Field(..., description="ID do Workspace associado")
    theme_slug: str = Field(..., description="Slug do tema ativo")
    theme_name: str = Field(..., description="Nome de exibição do tema ativo")
    theme_engine: str = Field(..., description="Motor visual do tema ativo (react, vue, svelte, other)")
    custom_logo_url: str | None = Field(default=None, description="URL de logo customizada do tenant")
    custom_primary_color: str | None = Field(default=None, description="Cor primária customizada do tenant")
    custom_css: str | None = Field(default=None, description="CSS adicional injetado pelo tenant")
    tokens: dict[str, Any] = Field(default_factory=dict, description="Tokens universais consolidados")
    tokens_override: dict[str, Any] = Field(default_factory=dict, description="Substituições específicas de tokens")
    css_variables: dict[str, str] = Field(
        default_factory=dict,
        description="Variáveis CSS prontas para injeção no :root (--sf-*)",
    )


class WorkspaceThemeUpdate(BaseModel):
    """Payload para atualização de tema e marca (White-labeling) do workspace."""

    model_config = ConfigDict(extra="forbid")

    theme_slug: str | None = Field(
        default=None,
        description="Slug do tema a ser ativado (deve existir na lista de temas do sistema)",
    )
    custom_logo_url: str | None = Field(
        default=None,
        max_length=500,
        description="URL de logo customizada do workspace",
    )
    custom_primary_color: str | None = Field(
        default=None,
        max_length=50,
        description="Cor primária customizada em formato hexadecimal (#RRGGBB) ou RGB",
    )
    custom_css: str | None = Field(
        default=None,
        description="CSS adicional ou regras personalizadas injetadas para o workspace",
    )
    tokens_override: dict[str, Any] | None = Field(
        default=None,
        description="Dicionário de overrides granulares para tokens de cores, geometria ou tipografia",
    )


class TenantProfileConfig(BaseModel):
    """Configuração institucional e de personalização de login do Tenant (Empresa)."""

    model_config = ConfigDict(extra="ignore")

    trade_name: str = Field(default="", max_length=120, description="Nome Fantasia / Exibição da Empresa")
    legal_name: str = Field(default="", max_length=200, description="Razão Social / Nome Institucional")
    cnpj: str | None = Field(default=None, max_length=30, description="CNPJ da Empresa")
    logo_url: str | None = Field(default=None, description="URL ou Data-URI da logo institucional")
    login_headline: str = Field(
        default="Gestão Integrada de Operações, Suprimentos e Finanças",
        max_length=200,
        description="Slogan ou chamada principal do painel esquerdo no Login",
    )
    login_subtitle: str = Field(
        default="Acesse sua conta corporativa para gerenciar processos, equipes e indicadores.",
        max_length=400,
        description="Subtítulo ou mensagem de apoio no Login",
    )
    login_bg_url: str | None = Field(
        default=None,
        description="URL ou Data-URI de imagem de capa opcional para o painel esquerdo do Login",
    )
    support_email: str | None = Field(default=None, max_length=150, description="E-mail de suporte no rodapé")
    support_phone: str | None = Field(default=None, max_length=50, description="Telefone/WhatsApp de suporte")
    website_url: str | None = Field(default=None, max_length=255, description="Site institucional")
    allow_public_register: bool = Field(
        default=False,
        description="Se verdadeiro, exibe o link de auto-registro na tela de login",
    )
    show_docs_link: bool = Field(
        default=False,
        description="Se verdadeiro, exibe o atalho para o manual técnico na tela de login",
    )


class PublicBrandingRead(BaseModel):
    """Dados públicos de branding do Tenant para renderização da tela de Login antes da autenticação."""

    workspace_id: uuid.UUID | None = None
    trade_name: str = "Rede Pronta"
    legal_name: str = "Rede Pronta"
    cnpj: str | None = None
    logo_url: str | None = None
    primary_color: str = "#2563eb"
    border_radius: str = "8px"
    login_headline: str = "Gestão Integrada de Operações, Suprimentos e Finanças"
    login_subtitle: str = "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores."
    login_bg_url: str | None = None
    support_email: str | None = None
    support_phone: str | None = None
    website_url: str | None = None
    allow_public_register: bool = False
    show_docs_link: bool = False
