import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.config import settings
from src.slices.dev_tasks.models import (
    DevTaskExecutionMode,
    DevTaskNoteType,
    DevTaskPriority,
    DevTaskType,
    normalize_dev_task_status,
)


class DevTaskNoteCreate(BaseModel):
    author: str = Field(min_length=1, max_length=100, description="Autor da nota (ex: agente ou humano)")
    note_type: DevTaskNoteType = Field(default=DevTaskNoteType.PROGRESS, description="Tipo da anotação")
    content: str = Field(min_length=1, description="Conteúdo textual da anotação")


class DevTaskNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    author: str
    note_type: str
    content: str
    created_at: datetime


class DevTaskSubtaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_number: int = 1
    code: str = ""
    formatted_number: str = ""
    parent_task_id: uuid.UUID | None = None
    slice_name: str = "core"
    title: str
    instruction: str | None = None
    status: str
    execution_mode: str = "full"
    priority: str
    task_type: str
    assigned_agent: str | None = None
    verification_command: str | None = None
    delivery_summary: str | None = None
    dev_commit_sha: str | None = None
    created_at: datetime
    updated_at: datetime


class DevTaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200, description="Título conciso da tarefa de desenvolvimento")
    instruction: str | None = Field(default=None, description="Instrução detalhada para o agente executar a tarefa")
    description: str | None = Field(default=None, description="Alias para instrução detalhada do agente")
    slice_name: str = Field(default="core", min_length=1, max_length=100, description="Fatia vertical (slice) alvo da tarefa")
    project_id: uuid.UUID | None = Field(default=None, description="ID do projeto vinculado (opcional)")
    assistant_id: uuid.UUID | None = Field(default=None, description="ID do assistente de IA vinculado para entrevista/execução (opcional)")
    parent_task_id: str | uuid.UUID | None = Field(
        default=None,
        description="UUID ou código XXX-XXX da Tarefa-Mãe (quando for subtarefa para subagente)",
    )
    task_type: DevTaskType = Field(default=DevTaskType.FEATURE, description="Tipo da tarefa")
    priority: DevTaskPriority = Field(default=DevTaskPriority.MEDIUM, description="Nível de prioridade")
    execution_mode: DevTaskExecutionMode = Field(
        default=DevTaskExecutionMode.FULL,
        description="Modo de execução: 'full' (Via Completa) ou 'express' (Via Expressa)",
    )
    solicitation_refs: list[str] = Field(
        default_factory=list,
        description="Lista opcional de códigos SOL-XXXX ou UUIDs de Solicitações vinculadas",
    )
    target_files: list[str] = Field(default_factory=list, description="Lista de caminhos de arquivos impactados")
    acceptance_criteria: list[str] = Field(default_factory=list, description="Checklist de critérios de aceite")
    verification_command: str | None = Field(default=None, max_length=500, description="Comando técnico a executar para verificar conclusão")
    interview_summary: str | None = Field(default=None, description="Resumo consolidado da entrevista (/grill-me)")
    plan_markdown: str | None = Field(default=None, description="Plano técnico estruturado em Markdown")
    execution_prompt: str | None = Field(default=None, description="Prompt de execução curado e enxuto para o Momento 2")
    domain_target: str = Field(default_factory=lambda: settings.default_domain, max_length=120, description="Domínio alvo no servidor")
    initial_status: str | None = Field(
        default=None,
        description=(
            "Estágio inicial para tarefa-raiz: 'draft' (padrão, proposta pendente de revisão em 1. Aberta · Rascunho) "
            "ou 'new' (confirmada pelo humano em 1. Aberta). Subtarefas nascem em 'planned'."
        ),
    )
    git_branch: str | None = Field(default=None, max_length=100, description="Branch git de trabalho")
    assigned_agent: str | None = Field(default=None, max_length=100, description="Identificador do agente de IA alocado")
    code: str | None = Field(default=None, max_length=16, description="Código XXX-XXX opcional (ex.: prévia provisória da aba do agente)")
    terminal_session_id: str | None = Field(default=None, max_length=64, description="UUID da sessão PTY do agente vinculada à tarefa")
    agent_conversation_id: str | None = Field(default=None, max_length=128, description="ID nativo da conversa do agente CLI para retomada")
    agent_profile: str | None = Field(default=None, max_length=32, description="Perfil do agente CLI dono da conversa (agy, claude, codex, opencode, hermes)")
    auto_execute: bool = Field(
        default=False,
        description="Opt-in explícito: quando verdadeiro, dispara execução automática PTY em DEV ao entrar em 3. Plano",
    )
    auto_execute_timeout_minutes: int | None = Field(
        default=None,
        ge=5,
        le=240,
        description="Timeout máximo de execução automática em minutos (padrão do workspace: 30)",
    )

    @field_validator("initial_status")
    @classmethod
    def validate_initial_status(cls, value: str | None) -> str | None:
        return normalize_dev_task_status(value)

    @model_validator(mode="after")
    def reconcile_instruction_and_description(self) -> "DevTaskCreate":
        if self.instruction and not self.description:
            self.description = self.instruction
        elif self.description and not self.instruction:
            self.instruction = self.description
        return self


class DevTaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    instruction: str | None = None
    description: str | None = None
    slice_name: str | None = Field(default=None, min_length=1, max_length=100)
    project_id: uuid.UUID | None = None
    assistant_id: uuid.UUID | None = None
    task_type: DevTaskType | None = None
    priority: DevTaskPriority | None = None
    target_files: list[str] | None = None
    acceptance_criteria: list[str] | None = None
    verification_command: str | None = Field(default=None, max_length=500)
    interview_summary: str | None = None
    plan_markdown: str | None = None
    execution_prompt: str | None = None
    self_evaluation: dict[str, Any] | None = None
    delivery_summary: str | None = None
    dev_commit_sha: str | None = Field(default=None, max_length=64)
    prod_version: str | None = Field(default=None, max_length=32)
    domain_target: str | None = Field(default=None, max_length=120)
    git_branch: str | None = Field(default=None, max_length=100)
    assigned_agent: str | None = Field(default=None, max_length=100)
    terminal_session_id: str | None = Field(default=None, max_length=64)
    agent_conversation_id: str | None = Field(default=None, max_length=128)
    agent_profile: str | None = Field(default=None, max_length=32)
    auto_execute: bool | None = Field(default=None)
    auto_execute_timeout_minutes: int | None = Field(default=None, ge=5, le=240)

    @model_validator(mode="before")
    @classmethod
    def reject_direct_status_mutation(cls, data: object) -> object:
        if isinstance(data, dict) and data.get("status") is not None:
            raise ValueError(
                "Não é permitido alterar 'status' via PATCH. Utilize os endpoints dedicados "
                "(/confirm-new, /interview, /plan, /reopen-interview, /claim, /submit, /approve, /return, /fail)."
            )
        return data

    @model_validator(mode="after")
    def reconcile_instruction_and_description(self) -> "DevTaskUpdate":
        if self.instruction is not None and self.description is None:
            self.description = self.instruction
        elif self.description is not None and self.instruction is None:
            self.instruction = self.description
        return self


class DevTaskConfirmNew(BaseModel):
    author: str = Field(default="Operador", min_length=1, max_length=100)


class DevTaskReopenInterview(BaseModel):
    reason: str = Field(
        min_length=2,
        description="Motivo obrigatório para reabrir 2. Entrevista a partir de 3. Plano",
    )
    author: str = Field(default="Operador", min_length=1, max_length=100)


class DevTaskPlan(BaseModel):
    plan_markdown: str = Field(min_length=2, description="Plano técnico completo de execução em Markdown")
    target_files: list[str] = Field(min_length=1, description="Arquivos-alvo obrigatórios")
    acceptance_criteria: list[str] = Field(min_length=1, description="Critérios de aceite obrigatórios")
    verification_command: str = Field(min_length=2, max_length=500, description="Comando de verificação determinística")
    interview_summary: str | None = Field(default=None, description="Resumo da entrevista alinhada com o operador")
    instruction: str | None = Field(default=None, description="Instrução técnica consolidada")
    execution_prompt: str | None = Field(default=None, description="Prompt curado de execução para disparo do agente")
    project_id: uuid.UUID | None = Field(default=None, description="ID do projeto vinculado (opcional)")
    assistant_id: uuid.UUID | None = Field(default=None, description="ID do assistente de IA vinculado (opcional)")
    domain_target: str | None = Field(default=None, max_length=120, description="Domínio alvo no servidor")
    agent_profile: str | None = Field(default=None, max_length=32, description="Perfil do agente CLI preferencial (agy, claude, codex, opencode, hermes)")
    auto_execute: bool | None = Field(default=None, description="Atualiza flag opt-in auto_execute ao fechar 3. Plano")
    auto_execute_timeout_minutes: int | None = Field(default=None, ge=5, le=240, description="Timeout opcional em minutos")
    author: str = Field(default="agent", min_length=1, max_length=100, description="Autor que fechou o plano")


class DevTaskConsolidate(BaseModel):
    source_task_ids: list[str] = Field(
        min_length=2,
        description="Lista de códigos (XXX-XXX), números ou UUIDs de tarefas abertas/em entrevista a consolidar como subtarefas (>= 2)",
    )
    title: str = Field(min_length=2, max_length=200, description="Título consolidado da nova Tarefa-Mãe guarda-chuva")
    instruction: str | None = Field(default=None, description="Instrução consolidada da Tarefa-Mãe")
    description: str | None = Field(default=None, description="Alias para instruction")
    slice_name: str = Field(default="core", min_length=1, max_length=100, description="Fatia vertical principal")
    task_type: DevTaskType = Field(default=DevTaskType.FEATURE, description="Tipo da tarefa consolidada")
    priority: DevTaskPriority = Field(default=DevTaskPriority.MEDIUM, description="Prioridade da tarefa consolidada")
    plan_markdown: str = Field(min_length=2, description="Plano técnico consolidado em Markdown")
    target_files: list[str] = Field(min_length=1, description="Arquivos-alvo consolidados obrigatórios")
    acceptance_criteria: list[str] = Field(min_length=1, description="Critérios de aceite consolidados obrigatórios")
    verification_command: str = Field(min_length=2, max_length=500, description="Comando de verificação determinística")
    interview_summary: str | None = Field(default=None, description="Resumo da entrevista consolidada")
    execution_prompt: str | None = Field(default=None, description="Prompt curado de execução opcional")
    project_id: uuid.UUID | None = Field(default=None, description="ID do projeto vinculado (opcional; herdado das origens)")
    assistant_id: uuid.UUID | None = Field(default=None, description="ID do assistente de IA vinculado (opcional)")
    domain_target: str | None = Field(default=None, max_length=120, description="Domínio alvo (opcional; herdado das origens)")
    git_branch: str | None = Field(default=None, max_length=100, description="Branch git opcional")
    assigned_agent: str | None = Field(default=None, max_length=100, description="Agente alocado opcional")
    author: str = Field(default="agent", min_length=1, max_length=100, description="Autor da consolidação")

    @model_validator(mode="after")
    def reconcile_instruction_and_description(self) -> "DevTaskConsolidate":
        if self.instruction and not self.description:
            self.description = self.instruction
        elif self.description and not self.instruction:
            self.instruction = self.description
        return self


class DevTaskClaim(BaseModel):
    agent_name: str = Field(min_length=2, max_length=100, description="Nome ou identificador do agente que assume a tarefa")
    terminal_session_id: str | None = Field(default=None, max_length=64, description="UUID da sessão PTY do agente que assumiu a tarefa")
    agent_conversation_id: str | None = Field(default=None, max_length=128, description="ID nativo da conversa do agente CLI")
    agent_profile: str | None = Field(default=None, max_length=32, description="Perfil do agente CLI")


class DevTaskSubmit(BaseModel):
    summary: str | None = Field(default=None, description="Resumo técnico da entrega executada")
    delivery_summary: str | None = Field(default=None, description="Alias para summary")
    dev_commit_sha: str | None = Field(default=None, max_length=64, description="SHA do commit na branch dev")
    execute_verification: bool = Field(default=True, description="Se True, executa verification_command e exige retorno 0")
    verification_output: str | None = Field(default=None, description="Saída capturada quando verificado previamente no host")

    @model_validator(mode="after")
    def validate_summary(self) -> "DevTaskSubmit":
        resolved = (self.delivery_summary or self.summary or "").strip()
        if len(resolved) < 2:
            raise ValueError("Informe um resumo técnico da entrega (mínimo 2 caracteres).")
        self.summary = resolved
        self.delivery_summary = resolved
        if self.dev_commit_sha is not None:
            self.dev_commit_sha = self.dev_commit_sha.strip() or None
        return self


class DevTaskComplete(BaseModel):
    summary: str = Field(min_length=2, description="Resumo técnico das mudanças realizadas e verificação")
    dev_commit_sha: str | None = Field(default=None, max_length=64, description="SHA do commit na branch dev")
    execute_verification: bool = Field(default=True, description="Se True, executa o comando de verificação e exige código 0")
    verification_output: str | None = Field(default=None, description="Saída capturada quando verificado previamente no host")


class DevTaskApprove(BaseModel):
    prod_version: str | None = Field(default=None, max_length=32, description="Tag SemVer de produção opcional (ex: v1.1.18)")
    note: str | None = Field(default=None, description="Nota opcional de homologação")
    author: str = Field(default="Operador", min_length=1, max_length=100)


class DevTaskReturn(BaseModel):
    reason: str = Field(min_length=2, description="Motivo obrigatório para devolução ao estágio 3. Plano")
    author: str = Field(default="Operador", min_length=1, max_length=100)


class DevTaskPromoteRelease(BaseModel):
    domain_target: str = Field(default_factory=lambda: settings.default_domain, max_length=120)
    prod_version: str = Field(min_length=2, max_length=32, description="Versão SemVer publicada em produção")
    commit_shas: list[str] | None = Field(default=None, description="Lista opcional de SHAs incluídos na release")
    author: str = Field(default="atualizar-producao", min_length=1, max_length=100)


class DevTaskFail(BaseModel):
    reason: str = Field(min_length=2, description="Motivo do impedimento ou da falha técnica")
    is_blocked: bool = Field(default=False, description="Se True, marca como 'blocked'; se False, marca como 'failed'")
    blocker_details: str | None = Field(default=None, description="Detalhes adicionais do bloqueio ou trace de erro")


class DevTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_number: int = 1
    code: str = ""
    formatted_number: str = ""
    terminal_session_id: str | None = None
    agent_conversation_id: str | None = None
    agent_profile: str | None = None
    parent_task_id: uuid.UUID | None = None
    slice_name: str = "core"
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    project_name: str | None = None
    project_slug: str | None = None
    project_kind: str | None = None
    project_dev_path: str | None = None
    project_prod_path: str | None = None
    project_obsidian_path: str | None = None
    project_execution_host: str | None = None
    assistant_id: uuid.UUID | None = None
    assistant_name: str | None = None
    title: str
    instruction: str | None = None
    description: str | None = None
    interview_summary: str | None = None
    plan_markdown: str | None = None
    execution_prompt: str | None = None
    self_evaluation: dict[str, Any] | None = None
    delivery_summary: str | None = None
    dev_commit_sha: str | None = None
    prod_version: str | None = None
    domain_target: str = Field(default_factory=lambda: settings.default_domain)
    task_type: str
    priority: str
    execution_mode: str = "full"
    solicitation_codes: list[str] = Field(default_factory=list)
    status: str
    target_files: list[str]
    acceptance_criteria: list[str]
    verification_command: str | None
    verification_output: str | None
    git_branch: str | None
    assigned_agent: str | None
    created_by_id: uuid.UUID | None
    auto_execute: bool = False
    auto_execute_timeout_minutes: int = 30
    dispatch_status: str | None = None
    dispatched_at: datetime | None = None
    dispatch_error: str | None = None
    created_by_actor: str | None = None
    dispatched_by_actor: str | None = None
    execution_host: str | None = None
    remote_state: Literal["queued", "running", "cancelling"] | None = None
    executor_online: bool | None = None
    verification_status: str | None = None
    created_at: datetime
    updated_at: datetime
    subtasks_total: int = 0
    subtasks_completed: int = 0
    subtasks: list[DevTaskSubtaskResponse] = []
    notes: list[DevTaskNoteResponse] = []


class DevTaskAutoDispatchSettingsResponse(BaseModel):
    enabled: bool = Field(description="Toggle do workspace para despacho automático opt-in")
    default_timeout_minutes: int = Field(default=30, ge=5, le=240, description="Timeout padrão em minutos")
    global_env_enabled: bool = Field(default=True, description="Flag global SOFTFORGE_AUTO_DISPATCH_ENABLED")
    effective_enabled: bool = Field(description="Estado efetivo combinado (global AND workspace)")


class DevTaskAutoDispatchSettingsUpdate(BaseModel):
    enabled: bool | None = Field(default=None, description="Ativa ou pausa despacho automático no workspace")
    default_timeout_minutes: int | None = Field(default=None, ge=5, le=240, description="Timeout padrão em minutos (5-240)")


class DevTaskListResponse(BaseModel):
    items: list[DevTaskResponse]
    total: int


class DevTaskStageCountsResponse(BaseModel):
    new: int = 0
    draft: int = 0
    interview: int = 0
    planned: int = 0
    in_progress: int = 0
    review: int = 0
    completed: int = 0
    blocked: int = 0
    attention_total: int = 0
    total: int = 0


class DevTaskPromoteReleaseResponse(BaseModel):
    promoted_count: int
    promoted_codes: list[str]
    items: list[DevTaskResponse]


AgentExecutorProfile = Literal["agy", "claude", "codex", "opencode", "hermes"]


class DevTaskExecuteRequest(BaseModel):
    agent_profile: AgentExecutorProfile = Field(
        default="agy",
        description="Perfil do agente PTY que executará a tarefa ('agy', 'claude', 'codex', 'opencode' ou 'hermes')",
    )
    cwd: str | None = Field(
        default=None,
        max_length=255,
        description="Diretório DEV alvo no servidor (padrão: dev_path do projeto)",
    )
    skip_permissions: bool = Field(
        default=True,
        description="Executa em modo autônomo (--dangerously-skip-permissions / equivalente)",
    )
    extra_instruction: str | None = Field(
        default=None,
        max_length=2000,
        description="Instrução adicional opcional fornecida pelo operador no disparo",
    )
    resume_conversation: bool = Field(
        default=True,
        description="Quando verdadeiro e houver agent_conversation_id do mesmo agente salvo na tarefa, retoma a conversa anterior em vez de iniciar limpa",
    )
    timeout_minutes: int | None = Field(
        default=None,
        ge=5,
        le=480,
        description="Tempo máximo em minutos quando o projeto roda em um servidor de execução (padrão: 120)",
    )


class DevTaskExecuteResponse(BaseModel):
    task: DevTaskResponse
    session_id: str | None = Field(default=None, description="Sessão do terminal local; vazio na execução remota")
    agent_profile: AgentExecutorProfile
    agent_route: str | None = None
    cwd: str | None = None
    prompt_preview: str
    execution_host: str | None = Field(
        default=None, description="Servidor de execução em cuja fila a tarefa entrou; vazio no terminal local"
    )


class DevTaskInterviewTerminalRequest(BaseModel):
    agent_profile: AgentExecutorProfile = Field(
        default="agy",
        description="Perfil do agente PTY que conduzirá a entrevista ('agy', 'claude', 'codex', 'opencode' ou 'hermes')",
    )
    cols: int = Field(default=120, ge=20, le=500, description="Largura inicial em colunas")
    rows: int = Field(default=34, ge=5, le=200, description="Altura inicial em linhas")
    resume_conversation: bool = Field(
        default=True,
        description="Quando verdadeiro e houver agent_conversation_id do mesmo agente salvo na tarefa, retoma a conversa anterior",
    )
    persistent: bool = Field(
        default=False,
        description="Quando verdadeiro, mantém a sessão PTY persistente e vinculada a task.terminal_session_id para aparecer em /ia/<agente>",
    )
    cwd: str | None = Field(
        default=None,
        max_length=255,
        description="Diretório DEV/projeto opcional para a sessão de entrevista",
    )
    send_initial_prompt: bool = Field(
        default=True,
        description="Quando falso, abre o TUI limpo sem injetar prompt automático de entrevista",
    )


class DevTaskInterviewTerminalResponse(BaseModel):
    task: DevTaskResponse
    session_id: str
    agent_profile: AgentExecutorProfile
    cwd: str
    prompt_preview: str


class DevTaskResumeConversationRequest(BaseModel):
    agent_profile: AgentExecutorProfile | None = Field(
        default=None,
        description="Perfil do agente PTY (padrão: agent_profile salvo na tarefa ou assigned_agent)",
    )
    cwd: str | None = Field(
        default=None,
        max_length=255,
        description="Diretório de trabalho DEV/projeto opcional",
    )
    extra_instruction: str | None = Field(
        default=None,
        max_length=2000,
        description="Instrução incremental opcional enviada ao retomar a conversa",
    )
    skip_permissions: bool = Field(
        default=True,
        description="Executa em modo autônomo (--dangerously-skip-permissions / equivalente)",
    )
    cols: int = Field(default=120, ge=20, le=500)
    rows: int = Field(default=34, ge=5, le=200)


class DevTaskResumeConversationResponse(BaseModel):
    task: DevTaskResponse
    session_id: str
    agent_profile: AgentExecutorProfile
    agent_route: str
    cwd: str
    resumed_conversation_id: str


class DevTaskSelfEvaluationCheck(BaseModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    detail: str


class DevTaskSelfEvaluationResponse(BaseModel):
    score: int = Field(ge=0, le=100)
    readiness: Literal["ready", "needs_attention", "incomplete"]
    can_promote_to_plan: bool
    estimated_tokens: int = Field(ge=0)
    checks: list[DevTaskSelfEvaluationCheck] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    evaluated_at: datetime


class DevTaskCurationMetrics(BaseModel):
    raw_tokens: int = Field(ge=0)
    compiled_tokens: int = Field(ge=0)
    tokens_saved: int = Field(ge=0)
    reduction_pct: float = Field(ge=0.0, le=100.0)


class DevTaskCompileInterviewRequest(BaseModel):
    conversation_id: uuid.UUID | None = Field(
        default=None,
        description="ID opcional da conversa vinculada em ai_conversations (usa a mais recente da tarefa se omitido)",
    )
    terminal_session_id: str | None = Field(
        default=None,
        max_length=64,
        description="ID opcional da sessão PTY de entrevista para extrair transcrição limpa do RingBuffer",
    )
    additional_notes: str | None = Field(
        default=None,
        max_length=12000,
        description="Notas adicionais do operador para incorporar à compilação estruturada",
    )
    use_ai: bool = Field(
        default=True,
        description="Tenta consolidar via LLM configurado no workspace com fallback determinístico",
    )
    save: bool = Field(
        default=True,
        description="Persiste o resultado em dev_tasks.interview_summary e atualiza self_evaluation",
    )


class DevTaskCompileInterviewResponse(BaseModel):
    task: DevTaskResponse
    compiled_markdown: str
    conversation_id: uuid.UUID | None = None
    messages_used: int = 0
    used_llm: bool = False
    provider: str | None = None
    model: str | None = None
    curation: DevTaskCurationMetrics
    self_evaluation: DevTaskSelfEvaluationResponse


class DevTaskDraftPlanRequest(BaseModel):
    interview_summary: str | None = Field(
        default=None,
        description="Texto opcional da Compilação (se omitido, utiliza o interview_summary salvo na tarefa)",
    )
    use_ai: bool = Field(
        default=True,
        description="Tenta gerar o rascunho de plano e execution_prompt via LLM com fallback determinístico",
    )


class DevTaskDraftPlanResponse(BaseModel):
    plan_markdown: str
    target_files: list[str]
    acceptance_criteria: list[str]
    verification_command: str
    execution_prompt: str
    used_llm: bool = False
    provider: str | None = None
    model: str | None = None
    curation: DevTaskCurationMetrics
    self_evaluation: DevTaskSelfEvaluationResponse


class DevTaskSelfEvaluateRequest(BaseModel):
    interview_summary: str | None = None
    plan_markdown: str | None = None
    target_files: list[str] | None = None
    acceptance_criteria: list[str] | None = None
    verification_command: str | None = None
    execution_prompt: str | None = None
    persist: bool = Field(
        default=True,
        description="Se True, grava o resultado calculado em dev_tasks.self_evaluation",
    )


class DevTaskAnswerQuestionRequest(BaseModel):
    question: str = Field(
        min_length=3,
        max_length=500,
        description="Texto (ou trecho) da pergunta em aberto localizada na Compilação",
    )
    answer: str = Field(
        min_length=1,
        max_length=260,
        description="Resposta objetiva do operador (máx. 260 caracteres)",
    )
    author: str | None = Field(
        default=None,
        max_length=100,
        description="Nome/e-mail opcional do autor da resposta",
    )

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) < 3:
            raise ValueError("Informe a pergunta em aberto (mínimo 3 caracteres).")
        return clean

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Informe uma resposta não vazia.")
        return clean


class DevTaskAnswerQuestionResponse(BaseModel):
    task: DevTaskResponse
    compilation_markdown: str
    self_evaluation: DevTaskSelfEvaluationResponse
    answered_question: str


class DevTaskWhatsAppGroupCreate(BaseModel):
    instance_id: uuid.UUID
    group_jid: str = Field(min_length=6, max_length=120)
    group_name: str | None = Field(default=None, max_length=160)
    assistant_id: uuid.UUID | None = None
    is_active: bool = True
    notify_events: list[str] | None = None
    allowed_sender_phones: list[str] = Field(default_factory=list)
    memory_window_size: int = Field(default=12, ge=4, le=30)


class DevTaskWhatsAppGroupUpdate(BaseModel):
    instance_id: uuid.UUID | None = None
    group_jid: str | None = Field(default=None, min_length=6, max_length=120)
    group_name: str | None = Field(default=None, max_length=160)
    assistant_id: uuid.UUID | None = None
    clear_assistant: bool = False
    is_active: bool | None = None
    notify_events: list[str] | None = None
    allowed_sender_phones: list[str] | None = None
    memory_window_size: int | None = Field(default=None, ge=4, le=30)


class DevTaskWhatsAppGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    instance_id: uuid.UUID
    group_jid: str
    group_name: str
    assistant_id: uuid.UUID | None = None
    is_active: bool
    notify_events: list[str] = Field(default_factory=list)
    allowed_sender_phones: list[str] = Field(default_factory=list)
    memory_window_size: int = 12
    created_by_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    instance_name: str | None = None
    instance_status: str | None = None
    instance_enable_agentic: bool | None = None
    assistant_name: str | None = None


class DevTaskWhatsAppAvailableGroupItem(BaseModel):
    jid: str
    name: str
    description: str = ""
    participant_count: int = 0
    already_registered: bool = False


class DevTaskWhatsAppTestSendRequest(BaseModel):
    message: str | None = Field(default=None, max_length=1000)


class DevTaskWhatsAppTestSendResponse(BaseModel):
    ok: bool
    external_message_id: str | None = None
    status: str
    detail: str
