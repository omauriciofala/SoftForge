from typing import Literal

from pydantic import BaseModel, Field

TerminalProfileType = Literal[
    "hermes", "agy", "claude", "codex", "opencode", "host_bash", "container_shell"
]
AgentExecutorProfile = Literal["agy", "claude", "codex", "opencode", "hermes"]
TerminalActivityState = Literal["idle", "working", "waiting_input"]
TerminalSnippetCategory = Literal[
    "guardrails", "docker", "git", "servidor", "obsidian", "custom"
]


class TerminalProfileInfo(BaseModel):
    id: TerminalProfileType = Field(..., description="Identificador único do perfil de terminal")
    label: str = Field(..., description="Nome amigável do perfil")
    description: str = Field(..., description="Descrição do ambiente de execução")
    default_cwd: str = Field(..., description="Diretório de trabalho inicial padrão")
    badge: str = Field(..., description="Rótulo curto de categoria (Agente IA, Host Linux, Container)")
    available: bool = Field(True, description="Indica se o perfil está disponível neste ambiente")
    unavailable_reason: str | None = Field(
        default=None,
        description="Motivo objetivo da indisponibilidade quando available=False",
    )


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
    skip_permissions: bool = Field(
        default=True,
        description="Quando verdadeiro nos perfis 'agy', 'claude', 'codex' e 'opencode', inicia respectivamente com '--dangerously-skip-permissions', '--dangerously-bypass-approvals-and-sandbox' ou '--auto'",
    )
    ephemeral: bool = Field(
        default=False,
        description="Quando verdadeiro, cria sessão efêmera para o drawer global ou entrevista (oculta em /ia/<agente> até promoção e sem marcador safety-gate)",
    )
    resume_conversation_id: str | None = Field(
        default=None,
        max_length=128,
        description="ID nativo opcional da conversa do agente CLI para retomada",
    )
    task_code: str | None = Field(
        default=None,
        max_length=32,
        description="Código XXX-XXX opcional da DevTask vinculada",
    )


class TerminalResizeRequest(BaseModel):
    cols: int = Field(..., ge=20, le=500, description="Nova largura em colunas")
    rows: int = Field(..., ge=5, le=200, description="Nova altura em linhas")


class TerminalSessionInputRequest(BaseModel):
    data: str = Field(
        ...,
        min_length=1,
        max_length=16384,
        description="Comando ou texto a ser enviado ao stdin da sessão PTY",
    )
    append_newline: bool = Field(
        default=True,
        description="Se verdadeiro, acrescenta quebra de linha (Enter) para executar imediatamente",
    )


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
    activity_state: TerminalActivityState = Field(
        default="idle",
        description="Estado operacional da aba: 'idle' (verde/liberado), 'working' (amarelo/trabalhando) ou 'waiting_input' (vermelho/aguardando interação)",
    )
    task_code: str | None = Field(
        default=None,
        description="Código alfanumérico XXX-XXX da tarefa vinculada ou provisória (apenas perfis de agente)",
    )
    task_persisted: bool = Field(
        default=False,
        description="Indica se a tarefa vinculada já está salva no banco de dados (dev_tasks)",
    )
    task_id: str | None = Field(
        default=None,
        description="UUID da tarefa salva no banco quando task_persisted=True",
    )
    task_title: str | None = Field(
        default=None,
        description="Título da tarefa vinculada no banco quando task_persisted=True",
    )
    task_status: str | None = Field(
        default=None,
        description="Status da tarefa vinculada no banco (todo, in_progress, completed, etc.)",
    )
    agent_conversation_id: str | None = Field(
        default=None,
        description="ID nativo da conversa capturado pela ponte PTY para esta sessão",
    )
    task_agent_conversation_id: str | None = Field(
        default=None,
        description="ID nativo da conversa persistido na DevTask vinculada",
    )
    task_agent_profile: str | None = Field(
        default=None,
        description="Perfil do agente persistido na DevTask vinculada",
    )


class TerminalSessionListResponse(BaseModel):
    items: list[TerminalSessionResponse] = Field(..., description="Sessões PTY ativas no workspace")


class TerminalSnippetItem(BaseModel):
    id: str = Field(..., description="Identificador único do snippet de comando")
    workspace_id: str = Field(..., description="UUID do workspace proprietário (ou 'builtin')")
    title: str = Field(..., description="Título curto do comando rápido")
    command: str = Field(..., description="Comando shell ou instrução TUI a ser enviado ao PTY")
    description: str = Field(default="", description="Explicação operacional do comando")
    category: TerminalSnippetCategory = Field(
        default="custom", description="Categoria operacional do snippet"
    )
    target_profile: TerminalProfileType = Field(
        default="host_bash", description="Perfil recomendado ao iniciar nova sessão para o comando"
    )
    cwd: str | None = Field(
        default=None, description="Diretório de trabalho sugerido ao iniciar sessão"
    )
    auto_execute: bool = Field(
        default=True,
        description="Se verdadeiro, executa imediatamente com Enter; se falso, apenas insere no prompt",
    )
    is_builtin: bool = Field(
        default=False, description="Indica se faz parte da biblioteca operacional nativa do SoftForge"
    )
    created_at: float = Field(..., description="Timestamp Unix de criação")


class TerminalSnippetCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=100, description="Título do snippet")
    command: str = Field(..., min_length=1, max_length=4000, description="Linha de comando")
    description: str = Field(
        default="", max_length=300, description="Descrição opcional do comando"
    )
    category: TerminalSnippetCategory = Field(
        default="custom", description="Categoria do comando rápido"
    )
    target_profile: TerminalProfileType = Field(
        default="host_bash", description="Perfil recomendado"
    )
    cwd: str | None = Field(
        default=None, max_length=255, description="Diretório inicial opcional"
    )
    auto_execute: bool = Field(
        default=True, description="Executar imediatamente ao disparar (com Enter)"
    )


class TerminalSnippetUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    command: str | None = Field(default=None, min_length=1, max_length=4000)
    description: str | None = Field(default=None, max_length=300)
    category: TerminalSnippetCategory | None = Field(default=None)
    target_profile: TerminalProfileType | None = Field(default=None)
    cwd: str | None = Field(default=None, max_length=255)
    auto_execute: bool | None = Field(default=None)


class TerminalSnippetListResponse(BaseModel):
    items: list[TerminalSnippetItem] = Field(
        ..., description="Catálogo consolidado de comandos rápidos (nativos + customizados do workspace)"
    )


class TerminalAgentSettingItem(BaseModel):
    agent_profile: AgentExecutorProfile = Field(
        ..., description="Perfil do agente IA no drawer global Terminal de Agentes"
    )
    is_enabled: bool = Field(
        ..., description="Indica se o agente está habilitado e visível no drawer do workspace"
    )
    available: bool = Field(
        default=True,
        description="Indica se o executável do perfil está disponível na ponte PTY do host",
    )
    unavailable_reason: str | None = Field(
        default=None,
        description="Motivo objetivo quando available=False",
    )


class TerminalAgentSettingsResponse(BaseModel):
    items: list[TerminalAgentSettingItem] = Field(
        ...,
        description="Configuração ordenada de habilitação dos 5 agentes no Terminal de Agentes",
    )


class TerminalAgentSettingsUpdateRequest(BaseModel):
    items: list[TerminalAgentSettingItem] = Field(
        ...,
        min_length=1,
        description="Lista de alterações de visibilidade por perfil de agente no workspace",
    )
