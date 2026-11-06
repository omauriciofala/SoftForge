from typing import Literal

from pydantic import BaseModel, Field

TerminalProfileType = Literal["hermes", "agy", "host_bash", "container_shell"]


class TerminalProfileInfo(BaseModel):
    id: TerminalProfileType = Field(..., description="Identificador único do perfil de terminal")
    label: str = Field(..., description="Nome amigável do perfil")
    description: str = Field(..., description="Descrição do ambiente de execução")
    default_cwd: str = Field(..., description="Diretório de trabalho inicial padrão")
    badge: str = Field(..., description="Rótulo curto de categoria (Agente IA, Host Linux, Container)")
    available: bool = Field(True, description="Indica se o perfil está disponível neste ambiente")


class TerminalAllowedCwd(BaseModel):
    path: str = Field(..., description="Caminho absoluto permitido")
    label: str = Field(..., description="Descrição amigável do diretório")


class TerminalCatalogResponse(BaseModel):
    host_bridge_connected: bool = Field(
        ..., description="Indica se a ponte PTY com o host (agy1) está conectada"
    )
    profiles: list[TerminalProfileInfo] = Field(..., description="Lista de perfis de terminal disponíveis")
    allowed_cwds: list[TerminalAllowedCwd] = Field(
        ..., description="Lista de diretórios de trabalho selecionáveis"
    )


class TerminalSessionCreateRequest(BaseModel):
    profile: TerminalProfileType = Field(
        default="hermes", description="Perfil de execução a ser iniciado no PTY"
    )
    title: str | None = Field(
        default=None, max_length=80, description="Título personalizado da aba de terminal"
    )
    cwd: str | None = Field(
        default=None, max_length=255, description="Diretório de trabalho inicial"
    )
    cols: int = Field(default=120, ge=20, le=500, description="Largura inicial em colunas")
    rows: int = Field(default=34, ge=5, le=200, description="Altura inicial em linhas")


class TerminalResizeRequest(BaseModel):
    cols: int = Field(..., ge=20, le=500, description="Nova largura em colunas")
    rows: int = Field(..., ge=5, le=200, description="Nova altura em linhas")


class TerminalSessionResponse(BaseModel):
    id: str = Field(..., description="UUID da sessão PTY")
    workspace_id: str = Field(..., description="UUID do workspace proprietário")
    user_id: str = Field(..., description="UUID do usuário que criou a sessão")
    user_email: str = Field(..., description="E-mail do operador que criou a sessão")
    profile: TerminalProfileType = Field(..., description="Perfil da sessão PTY")
    title: str = Field(..., description="Título exibido na aba")
    cwd: str = Field(..., description="Diretório de trabalho inicial")
    cols: int = Field(..., description="Colunas atuais do PTY")
    rows: int = Field(..., description="Linhas atuais do PTY")
    pid: int = Field(..., description="PID do processo no sistema operacional")
    is_alive: bool = Field(..., description="Indica se o processo PTY ainda está em execução")
    exit_code: int | None = Field(default=None, description="Código de saída caso encerrado")
    created_at: float = Field(..., description="Timestamp Unix de criação")
    last_activity_at: float = Field(..., description="Timestamp Unix da última atividade")
    attached_clients: int = Field(default=0, description="Número de clientes WebSocket conectados")
    execution_target: Literal["host", "container"] = Field(
        default="host", description="Onde a sessão PTY está sendo executada"
    )


class TerminalSessionListResponse(BaseModel):
    items: list[TerminalSessionResponse] = Field(..., description="Sessões PTY ativas no workspace")
