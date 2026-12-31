"""Servidor MCP (Model Context Protocol) nativo para gestão de DevTasks no SoftForge.

Implementa JSON-RPC 2.0 sobre stdio com zero dependências externas, compatível
com Google Antigravity, Claude Code, Codex e Hermes.
"""

import asyncio
import json
import logging
import os
import sys
import uuid
from typing import Any

from src.config import settings
from src.core.database import AsyncSessionLocal, Base, discover_and_import_models, engine
from src.core.errors import AppException
from src.slices.dev_tasks.models import (
    DevSolicitationAuthorType,
    DevTaskExecutionMode,
    DevTaskNoteType,
    DevTaskPriority,
    DevTaskType,
)
from src.slices.dev_tasks.remote_execution import (
    claim_next_remote_task,
    finish_remote_task,
    heartbeat_remote_task,
)
from src.slices.dev_tasks.schemas import (
    DevTaskApprove,
    DevTaskConsolidate,
    DevTaskCreate,
    DevTaskNoteCreate,
    DevTaskPlan,
    DevTaskReopenInterview,
    DevTaskResponse,
    DevTaskReturn,
    DevTaskSubmit,
)
from src.slices.dev_tasks.service import (
    add_dev_task_note,
    approve_dev_task,
    claim_dev_task,
    complete_dev_task,
    confirm_new_dev_task,
    consolidate_dev_tasks,
    create_dev_task,
    ensure_default_workspace,
    escalate_dev_task,
    fail_dev_task,
    list_dev_tasks,
    plan_dev_task,
    reopen_interview_dev_task,
    resolve_dev_task_actor,
    resolve_dev_task_by_ref,
    resolve_project_ref_for_dev_task,
    return_dev_task,
    start_interview_dev_task,
    submit_dev_task,
)
from src.slices.dev_tasks.solicitations_schemas import (
    SolicitationConvertToTaskRequest,
    SolicitationCreate,
    SolicitationMessageCreate,
)
from src.slices.dev_tasks.solicitations_service import (
    add_solicitation_message,
    convert_solicitation_to_task,
    create_solicitation,
    get_solicitation_detail,
    list_solicitations,
)

# Silencia logs de SQLAlchemy no stdout para não corromper o protocolo JSON-RPC do MCP
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy").setLevel(logging.WARNING)

SERVER_NAME = "softforge-dev-tasks"
SERVER_VERSION = "2.0.0"
PROTOCOL_VERSION = "2024-11-05"

SLICE_MCP_META = {
    "slice_id": "dev_tasks",
    "slice_label": "Tarefas Autônomas (DevTasks)",
    "category": "addon",
    "description": "Orquestração de tarefas agênticas em pipeline de 6 estágios (Nova/Rascunho, Entrevista, Plano, Execução, Homologação, Concluída) com subtarefas e código XXX-XXX.",
}


async def init_local_database_if_needed() -> None:
    """Garante modelos descobertos e tabelas criadas localmente no SQLite caso necessário."""
    engine.echo = False
    discover_and_import_models()
    if "sqlite" in settings.DATABASE_URL:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)


async def resolve_target_workspace_id(session: Any, explicit_id: str | None = None) -> uuid.UUID:
    """Resolve o workspace pelo argumento, variável de ambiente ou fallback automático."""
    if explicit_id:
        return uuid.UUID(explicit_id)

    env_ws = os.getenv("SOFTFORGE_WORKSPACE_ID")
    if env_ws:
        return uuid.UUID(env_ws)

    return await ensure_default_workspace(session)


TOOLS_DEFINITIONS = [
    {
        "name": "list_dev_tasks",
        "description": "Lista tarefas autônomas registradas no SoftForge (oculta subtarefas da raiz por padrão).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["new", "draft", "interview", "planned", "todo", "in_progress", "review", "homologation", "completed", "failed", "blocked", "cancelled"],
                    "description": "Filtrar por status (estágios 1–6: 'new', substato 'draft', 'interview', 'planned', 'in_progress', 'review', 'completed', 'blocked', etc.)",
                },
                "priority": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "urgent"],
                    "description": "Filtrar por prioridade",
                },
                "slice_name": {
                    "type": "string",
                    "description": "Filtrar por fatia vertical (slice)",
                },
                "task_type": {
                    "type": "string",
                    "enum": ["feature", "bugfix", "refactor", "test", "doc", "chore"],
                    "description": "Filtrar por tipo de tarefa",
                },
                "project_id": {
                    "type": "string",
                    "description": "UUID do projeto vinculado",
                },
                "project": {
                    "type": "string",
                    "description": "UUID, slug ou domínio do projeto",
                },
                "root_only": {
                    "type": "boolean",
                    "default": True,
                    "description": "Se verdadeiro, lista apenas tarefas-raiz (sem subtarefas)",
                },
                "workspace_id": {
                    "type": "string",
                    "description": "UUID do workspace (opcional)",
                },
                "limit": {
                    "type": "integer",
                    "default": 20,
                    "description": "Limite máximo de tarefas",
                },
            },
        },
    },
    {
        "name": "get_dev_task",
        "description": "Obtém contrato completo, plano, subtarefas e notas pelo código (XXX-XXX), número legado ou UUID.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "Código (ex: 'K7M-9P2'), número legado ou UUID",
                },
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "create_dev_task",
        "description": "Cria nova tarefa-raiz (inicia em 'draft' por padrão em 1. Aberta · Rascunho para confirmação humana, ou 'new' já confirmada em 1. Aberta; subtarefas com parent_task_id nascem em 'planned').",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Título conciso da tarefa"},
                "instruction": {"type": "string", "description": "Instrução detalhada"},
                "description": {"type": "string", "description": "Alias para instruction"},
                "parent_task_id": {"type": "string", "description": "Código XXX-XXX ou UUID da Tarefa-Mãe (subtarefa)"},
                "slice_name": {"type": "string", "default": "core"},
                "task_type": {"type": "string", "enum": ["feature", "bugfix", "refactor", "test", "doc", "chore"], "default": "feature"},
                "priority": {"type": "string", "enum": ["low", "medium", "high", "urgent"], "default": "medium"},
                "target_files": {"type": "array", "items": {"type": "string"}},
                "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                "verification_command": {"type": "string"},
                "interview_summary": {"type": "string"},
                "plan_markdown": {"type": "string"},
                "project_id": {"type": "string", "description": "UUID do projeto vinculado"},
                "project": {"type": "string", "description": "UUID, slug ou domínio do projeto"},
                "domain_target": {"type": "string", "default": settings.default_domain},
                "initial_status": {"type": "string", "enum": ["draft", "new"]},
                "git_branch": {"type": "string"},
                "assigned_agent": {"type": "string"},
                "code": {"type": "string"},
                "terminal_session_id": {"type": "string"},
                "agent_conversation_id": {"type": "string"},
                "agent_profile": {
                    "type": "string",
                    "enum": ["agy", "claude", "codex", "opencode", "hermes"],
                    "description": "Perfil do agente CLI executor (agy, claude, codex, opencode, hermes)",
                },
                "auto_execute": {
                    "type": "boolean",
                    "default": False,
                    "description": "Opt-in explícito: dispara execução automática PTY em DEV ao entrar em 3. Plano (ou direto na criação se contrato completo)",
                },
                "auto_execute_timeout_minutes": {
                    "type": "integer",
                    "minimum": 5,
                    "maximum": 240,
                    "description": "Timeout máximo de execução automática em minutos (padrão 30)",
                },
                "workspace_id": {"type": "string"},
            },
            "required": ["title"],
        },
    },
    {
        "name": "confirm_dev_task",
        "description": "Confirma proposta de '1. Aberta · Rascunho' (draft) para '1. Aberta' (new) antes da entrevista.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "author": {"type": "string", "default": "Operador"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "start_interview_dev_task",
        "description": "Move tarefa confirmada de '1. Aberta' (new) para '2. Entrevista' (interview). Rejeita 'draft' — confirme primeiro.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "author": {"type": "string", "default": "agent"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "plan_dev_task",
        "description": "Fecha o contrato completo (plan_markdown, target_files, acceptance_criteria, verification_command) e move para '3. Plano' (planned). Exige ter passado por '2. Entrevista' (ou estar em Plano/Homologação/Bloqueada para revisão).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "plan_markdown": {"type": "string"},
                "target_files": {"type": "array", "items": {"type": "string"}},
                "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                "verification_command": {"type": "string"},
                "interview_summary": {"type": "string"},
                "instruction": {"type": "string"},
                "execution_prompt": {"type": "string"},
                "project_id": {"type": "string", "description": "UUID do projeto vinculado"},
                "project": {"type": "string", "description": "UUID, slug ou domínio do projeto"},
                "domain_target": {"type": "string"},
                "agent_profile": {
                    "type": "string",
                    "enum": ["agy", "claude", "codex", "opencode", "hermes"],
                    "description": "Perfil do agente CLI executor",
                },
                "auto_execute": {
                    "type": "boolean",
                    "description": "Quando verdadeiro, dispara despacho automático PTY em DEV ao fechar 3. Plano",
                },
                "auto_execute_timeout_minutes": {
                    "type": "integer",
                    "minimum": 5,
                    "maximum": 240,
                    "description": "Timeout máximo de execução automática em minutos (5–240)",
                },
                "author": {"type": "string", "default": "agent"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "plan_markdown", "target_files", "acceptance_criteria", "verification_command"],
        },
    },
    {
        "name": "consolidate_dev_tasks",
        "description": "Consolida 2 ou mais tarefas abertas/em entrevista do mesmo projeto em 1 nova Tarefa-Mãe guarda-chuva em '3. Plano' (planned) convertendo as originais em Subtarefas.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_task_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 2,
                    "description": "Lista de códigos (XXX-XXX), números ou UUIDs das tarefas a consolidar (>= 2)",
                },
                "title": {"type": "string", "description": "Título consolidado da Tarefa-Mãe"},
                "instruction": {"type": "string"},
                "description": {"type": "string"},
                "slice_name": {"type": "string", "default": "core"},
                "task_type": {
                    "type": "string",
                    "enum": ["feature", "bugfix", "refactor", "test", "doc", "chore"],
                    "default": "feature",
                },
                "priority": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "urgent"],
                    "default": "medium",
                },
                "plan_markdown": {"type": "string"},
                "target_files": {"type": "array", "items": {"type": "string"}},
                "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                "verification_command": {"type": "string"},
                "interview_summary": {"type": "string"},
                "execution_prompt": {"type": "string"},
                "project_id": {"type": "string", "description": "UUID do projeto vinculado"},
                "project": {"type": "string", "description": "UUID, slug ou domínio do projeto"},
                "domain_target": {"type": "string"},
                "git_branch": {"type": "string"},
                "assigned_agent": {"type": "string"},
                "author": {"type": "string", "default": "agent"},
                "workspace_id": {"type": "string"},
            },
            "required": [
                "source_task_ids",
                "title",
                "plan_markdown",
                "target_files",
                "acceptance_criteria",
                "verification_command",
            ],
        },
    },
    {
        "name": "reopen_interview_dev_task",
        "description": "Reabre '2. Entrevista' (interview) a partir de '3. Plano' (planned) com motivo obrigatório, preservando o plano existente.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "reason": {"type": "string", "description": "Motivo obrigatório para reabrir a entrevista"},
                "author": {"type": "string", "default": "Operador"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "reason"],
        },
    },
    {
        "name": "claim_dev_task",
        "description": "Assume tarefa em '3. Plano' (planned) ou 'blocked', movendo para '4. Em Execução' (in_progress). Rejeita 'draft', 'new' e 'interview'.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "agent_name": {"type": "string"},
                "terminal_session_id": {"type": "string"},
                "agent_conversation_id": {"type": "string"},
                "agent_profile": {
                    "type": "string",
                    "enum": ["agy", "claude", "codex", "opencode", "hermes"],
                    "description": "Perfil do agente CLI executor (agy, claude, codex, opencode, hermes)",
                },
                "auto_execute": {
                    "type": "boolean",
                    "default": False,
                    "description": "Opt-in explícito: dispara execução automática PTY em DEV ao entrar em 3. Plano (ou direto na criação se contrato completo)",
                },
                "auto_execute_timeout_minutes": {
                    "type": "integer",
                    "minimum": 5,
                    "maximum": 240,
                    "description": "Timeout máximo de execução automática em minutos (padrão 30)",
                },
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "agent_name"],
        },
    },
    {
        "name": "log_dev_task_progress",
        "description": "Registra nota de progresso, decisão, bloqueio, verificação ou homologação.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "content": {"type": "string"},
                "author": {"type": "string", "default": "agent"},
                "note_type": {
                    "type": "string",
                    "enum": ["progress", "decision", "blocker", "verification", "homologation"],
                    "default": "progress",
                },
                "agent_conversation_id": {"type": "string", "description": "ID nativo opcional da conversa do agente CLI para vincular à tarefa"},
                "agent_profile": {"type": "string", "description": "Perfil opcional do agente CLI (agy, claude, codex, opencode, hermes)"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "content"],
        },
    },
    {
        "name": "submit_dev_task",
        "description": "Entrega tarefa após guardrail código 0: subtarefa vai direto para 'completed'; Tarefa-Mãe exige 100% das subtarefas concluídas + dev_commit_sha e vai para '5. Homologação' (review).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "summary": {"type": "string"},
                "dev_commit_sha": {"type": "string"},
                "execute_verification": {
                    "type": "boolean",
                    "default": True,
                    "description": "Ignorado com chave de API: o comando nunca é executado no servidor",
                },
                "verification_output": {"type": "string", "description": "Resultado da verificação feita no ambiente do agente"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "summary"],
        },
    },
    {
        "name": "approve_dev_task",
        "description": "Aprova tarefa em '5. Homologação' (review) para '6. Concluída' (completed).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "prod_version": {"type": "string"},
                "note": {"type": "string"},
                "author": {"type": "string", "default": "Operador"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "return_dev_task",
        "description": "Devolve tarefa de '5. Homologação' (review) para '3. Plano' (planned) com motivo obrigatório.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "reason": {"type": "string"},
                "author": {"type": "string", "default": "Operador"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "reason"],
        },
    },
    {
        "name": "complete_dev_task",
        "description": "Compatibilidade: finaliza subtarefa em 'completed' ou move Tarefa-Mãe para 'review' após guardrail.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "summary": {"type": "string"},
                "dev_commit_sha": {"type": "string"},
                "execute_verification": {
                    "type": "boolean",
                    "default": True,
                    "description": "Ignorado com chave de API: o comando nunca é executado no servidor",
                },
                "verification_output": {"type": "string", "description": "Resultado da verificação feita no ambiente do agente"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "summary"],
        },
    },
    {
        "name": "fail_dev_task",
        "description": "Reporta falha técnica ou impedimento ('blocked' ou 'failed').",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "reason": {"type": "string"},
                "is_blocked": {"type": "boolean", "default": False},
                "blocker_details": {"type": "string"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "reason"],
        },
    },
    {
        "name": "claim_next_remote_task",
        "description": "Uso do executor remoto: retira a próxima tarefa da fila do servidor informado, uma por vez.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "Nome do servidor de execução, igual ao cadastrado no projeto"},
                "workspace_id": {"type": "string"},
            },
            "required": ["host"],
        },
    },
    {
        "name": "heartbeat_remote_task",
        "description": "Uso do executor remoto: envia o sinal de vida e recebe a ação (continue, cancel, finished ou lost).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "Nome do servidor de execução, igual ao cadastrado no projeto"},
                "run_id": {"type": "string", "description": "Identificador recebido ao retirar a tarefa"},
                "workspace_id": {"type": "string"},
            },
            "required": ["host", "run_id"],
        },
    },
    {
        "name": "finish_remote_task",
        "description": "Uso do executor remoto: avisa que a sessão terminou. Sem entrega registrada, a tarefa fica bloqueada com o motivo.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "Nome do servidor de execução, igual ao cadastrado no projeto"},
                "run_id": {"type": "string", "description": "Identificador recebido ao retirar a tarefa"},
                "reason": {"type": "string", "description": "Motivo do fim da sessão"},
                "workspace_id": {"type": "string"},
            },
            "required": ["host", "run_id"],
        },
    },
    {
        "name": "escalate_dev_task",
        "description": "Promove uma Tarefa Expressa (express) para Via Completa (full) e a move para '2. Entrevista'.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "reason": {"type": "string"},
                "author": {"type": "string", "default": "antigravity"},
                "workspace_id": {"type": "string"},
            },
            "required": ["task_id", "reason"],
        },
    },
    {
        "name": "list_solicitations",
        "description": "Lista Solicitações (Issues SOL-XXXX) do App Agêntico filtráveis por status, projeto, etiqueta ou busca.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["aberta", "em_discussao", "convertida", "fechada", "todas"]},
                "project": {"type": "string", "description": "UUID, slug ou domínio do projeto"},
                "label": {"type": "string", "description": "Slug da etiqueta"},
                "search": {"type": "string"},
                "limit": {"type": "integer", "default": 30},
                "workspace_id": {"type": "string"},
            },
        },
    },
    {
        "name": "get_solicitation",
        "description": "Obtém detalhes completos, thread de mensagens e tarefas vinculadas de uma Solicitação (SOL-XXXX ou UUID).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "Código SOL-0001 ou UUID"},
                "workspace_id": {"type": "string"},
            },
            "required": ["ref"],
        },
    },
    {
        "name": "create_solicitation",
        "description": "Cria uma nova Solicitação (SOL-XXXX) vinculada a um Projeto.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "body": {"type": "string"},
                "project": {"type": "string", "description": "UUID, slug ou domínio do projeto"},
                "label_slugs": {"type": "array", "items": {"type": "string"}},
                "author_name": {"type": "string"},
                "workspace_id": {"type": "string"},
            },
            "required": ["title", "project"],
        },
    },
    {
        "name": "comment_solicitation",
        "description": "Publica um comentário na thread da Solicitação (SOL-XXXX) como agente ou humano.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "Código SOL-0001 ou UUID"},
                "content": {"type": "string"},
                "author_type": {"type": "string", "enum": ["agent", "human"], "default": "agent"},
                "author_name": {"type": "string", "default": "antigravity"},
                "workspace_id": {"type": "string"},
            },
            "required": ["ref", "content"],
        },
    },
    {
        "name": "convert_solicitation_to_task",
        "description": "Converte uma Solicitação (SOL-XXXX) em Tarefa (Via Expressa ou Via Completa) herdando o Projeto.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "Código SOL-0001 ou UUID"},
                "execution_mode": {"type": "string", "enum": ["express", "full"], "default": "express"},
                "title": {"type": "string"},
                "instruction": {"type": "string"},
                "slice_name": {"type": "string", "default": "core"},
                "task_type": {"type": "string", "enum": ["feature", "bugfix", "refactor", "test", "doc", "chore"], "default": "feature"},
                "priority": {"type": "string", "enum": ["low", "medium", "high", "urgent"], "default": "medium"},
                "verification_command": {"type": "string"},
                "author_name": {"type": "string", "default": "antigravity"},
                "workspace_id": {"type": "string"},
            },
            "required": ["ref"],
        },
    },
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: Any,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool da fatia dev_tasks em uma sessão de banco ativa."""
    ws_id = workspace_id
    user_id = getattr(user, "id", None) if user is not None else None

    if tool_name == "list_dev_tasks":
        proj_ref = arguments.get("project_id") or arguments.get("project")
        resolved_pid: uuid.UUID | None = None
        if proj_ref is not None and str(proj_ref).strip():
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, str(proj_ref))
            if resolved_pid is None:
                await session.commit()
                empty_data = {"tasks": [], "total": 0}
                return {
                    "content": [{"type": "text", "text": json.dumps(empty_data, indent=2)}],
                    "structuredContent": empty_data,
                }

        tasks, total = await list_dev_tasks(
            session=session,
            workspace_id=ws_id,
            status=arguments.get("status"),
            priority=arguments.get("priority"),
            slice_name=arguments.get("slice_name"),
            task_type=arguments.get("task_type"),
            project_id=resolved_pid,
            root_only=arguments.get("root_only", True),
            limit=arguments.get("limit", 20),
        )
        payload = []
        for t in tasks:
            notes_list = list(getattr(t, "notes", None) or [])
            latest_note_obj = notes_list[-1] if notes_list else None
            latest_note = (
                {
                    "author": latest_note_obj.author,
                    "note_type": latest_note_obj.note_type,
                    "content": latest_note_obj.content,
                    "created_at": latest_note_obj.created_at.isoformat(),
                }
                if latest_note_obj is not None
                else None
            )
            ver_out = (t.verification_output or "").strip()
            payload.append(
                {
                    "id": str(t.id),
                    "code": t.code,
                    "task_number": t.task_number,
                    "formatted_number": t.formatted_number,
                    "parent_task_id": str(t.parent_task_id) if t.parent_task_id else None,
                    "project_id": str(t.project_id) if t.project_id else None,
                    "project_name": t.project_name,
                    "project_slug": t.project_slug,
                    "terminal_session_id": t.terminal_session_id,
                    "agent_conversation_id": t.agent_conversation_id,
                    "agent_profile": t.agent_profile,
                    "slice_name": t.slice_name,
                    "title": t.title,
                    "instruction": t.instruction,
                    "status": t.status,
                    "priority": t.priority,
                    "task_type": t.task_type,
                    "assigned_agent": t.assigned_agent,
                    "auto_execute": bool(getattr(t, "auto_execute", False)),
                    "auto_execute_timeout_minutes": int(
                        getattr(t, "auto_execute_timeout_minutes", 30) or 30
                    ),
                    "dispatch_status": getattr(t, "dispatch_status", None),
                    "dispatched_at": (
                        t.dispatched_at.isoformat() if t.dispatched_at is not None else None
                    ),
                    "dispatch_error": getattr(t, "dispatch_error", None),
                    "created_by_actor": getattr(t, "created_by_actor", None),
                    "dispatched_by_actor": getattr(t, "dispatched_by_actor", None),
                    "delivery_summary": t.delivery_summary,
                    "dev_commit_sha": t.dev_commit_sha,
                    "prod_version": t.prod_version,
                    "verification_command": t.verification_command,
                    "verification_status": t.verification_status,
                    "verification_output_preview": ver_out[:400] if ver_out else None,
                    "domain_target": t.domain_target,
                    "notes_count": len(notes_list),
                    "latest_note": latest_note,
                    "subtasks_total": t.subtasks_total,
                    "subtasks_completed": t.subtasks_completed,
                    "created_at": t.created_at.isoformat(),
                    "updated_at": t.updated_at.isoformat(),
                }
            )
        await session.commit()
        result_data = {"tasks": payload, "total": total}
        return {
            "content": [{"type": "text", "text": json.dumps(result_data, indent=2)}],
            "structuredContent": result_data,
        }

    elif tool_name == "get_dev_task":
        task_ref = str(arguments["task_id"])
        task = await resolve_dev_task_by_ref(session, ws_id, task_ref)
        task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
        await session.commit()
        return {
            "content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}],
            "structuredContent": task_dict,
        }

    elif tool_name == "create_dev_task":
        instruction_text = arguments.get("instruction") or arguments.get("description")
        proj_ref = arguments.get("project_id") or arguments.get("project")
        resolved_pid = None
        if proj_ref is not None and str(proj_ref).strip():
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, str(proj_ref))
            if resolved_pid is None:
                await session.rollback()
                return {
                    "content": [{"type": "text", "text": f"Projeto '{proj_ref}' não encontrado no workspace."}],
                    "isError": True,
                }
        create_kwargs: dict[str, Any] = {
            "title": arguments["title"],
            "instruction": instruction_text,
            "description": instruction_text,
            "parent_task_id": arguments.get("parent_task_id"),
            "project_id": resolved_pid,
            "slice_name": arguments.get("slice_name") or "core",
            "task_type": DevTaskType(arguments.get("task_type", "feature")),
            "priority": DevTaskPriority(arguments.get("priority", "medium")),
            "target_files": arguments.get("target_files") or [],
            "acceptance_criteria": arguments.get("acceptance_criteria") or [],
            "verification_command": arguments.get("verification_command"),
            "interview_summary": arguments.get("interview_summary"),
            "plan_markdown": arguments.get("plan_markdown"),
            "initial_status": arguments.get("initial_status"),
            "git_branch": arguments.get("git_branch"),
            "assigned_agent": arguments.get("assigned_agent") or "antigravity",
            "code": arguments.get("code"),
            "terminal_session_id": arguments.get("terminal_session_id"),
            "agent_conversation_id": arguments.get("agent_conversation_id"),
            "agent_profile": arguments.get("agent_profile"),
            "auto_execute": bool(arguments.get("auto_execute", False)),
            "auto_execute_timeout_minutes": arguments.get("auto_execute_timeout_minutes"),
        }
        if arguments.get("domain_target"):
            create_kwargs["domain_target"] = str(arguments["domain_target"]).strip()
        req = DevTaskCreate(**create_kwargs)
        task = await create_dev_task(session, ws_id, req, created_by_id=user_id)
        task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
        await session.commit()
        return {
            "content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}],
            "structuredContent": task_dict,
        }

    elif tool_name == "plan_dev_task":
        task_ref = str(arguments["task_id"])
        proj_ref = arguments.get("project_id") or arguments.get("project")
        resolved_pid = (
            await resolve_project_ref_for_dev_task(session, ws_id, str(proj_ref))
            if proj_ref is not None and str(proj_ref).strip()
            else None
        )
        plan_req = DevTaskPlan(
            plan_markdown=arguments["plan_markdown"],
            target_files=arguments.get("target_files") or [],
            acceptance_criteria=arguments.get("acceptance_criteria") or [],
            verification_command=arguments["verification_command"],
            interview_summary=arguments.get("interview_summary"),
            instruction=arguments.get("instruction"),
            execution_prompt=arguments.get("execution_prompt"),
            project_id=resolved_pid,
            domain_target=arguments.get("domain_target"),
            agent_profile=arguments.get("agent_profile"),
            auto_execute=arguments.get("auto_execute"),
            auto_execute_timeout_minutes=arguments.get("auto_execute_timeout_minutes"),
            author=arguments.get("author", "agent"),
        )
        task = await plan_dev_task(session, ws_id, task_ref, plan_req)
        task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
        await session.commit()
        return {
            "content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}],
            "structuredContent": task_dict,
        }

    elif tool_name == "consolidate_dev_tasks":
        proj_ref = arguments.get("project_id") or arguments.get("project")
        resolved_pid = None
        if proj_ref is not None and str(proj_ref).strip():
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, str(proj_ref))
            if resolved_pid is None:
                await session.rollback()
                return {
                    "content": [{"type": "text", "text": f"Projeto '{proj_ref}' não encontrado no workspace."}],
                    "isError": True,
                }
        try:
            consolidate_kwargs: dict[str, Any] = {
                "source_task_ids": arguments.get("source_task_ids") or [],
                "title": arguments["title"],
                "instruction": arguments.get("instruction") or arguments.get("description"),
                "description": arguments.get("description") or arguments.get("instruction"),
                "slice_name": arguments.get("slice_name") or "core",
                "task_type": DevTaskType(arguments.get("task_type", "feature")),
                "priority": DevTaskPriority(arguments.get("priority", "medium")),
                "plan_markdown": arguments["plan_markdown"],
                "target_files": arguments.get("target_files") or [],
                "acceptance_criteria": arguments.get("acceptance_criteria") or [],
                "verification_command": arguments["verification_command"],
                "interview_summary": arguments.get("interview_summary"),
                "execution_prompt": arguments.get("execution_prompt"),
                "project_id": resolved_pid,
                "domain_target": arguments.get("domain_target"),
                "git_branch": arguments.get("git_branch"),
                "assigned_agent": arguments.get("assigned_agent") or "antigravity",
                "author": arguments.get("author", "agent"),
            }
            cons_req = DevTaskConsolidate(**consolidate_kwargs)
            task = await consolidate_dev_tasks(session, ws_id, cons_req)
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            await session.commit()
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.rollback()
            return {
                "content": [{"type": "text", "text": f"Erro ao consolidar tarefas: {exc}"}],
                "isError": True,
            }

    elif tool_name == "claim_dev_task":
        task_ref = str(arguments["task_id"])
        agent_name = arguments["agent_name"]
        try:
            task = await claim_dev_task(
                session,
                ws_id,
                task_ref,
                agent_name,
                terminal_session_id=arguments.get("terminal_session_id"),
                agent_conversation_id=arguments.get("agent_conversation_id"),
                agent_profile=arguments.get("agent_profile"),
            )
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            await session.commit()
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.rollback()
            return {
                "content": [{"type": "text", "text": f"Erro ao assumir tarefa: {exc}"}],
                "isError": True,
            }

    elif tool_name == "log_dev_task_progress":
        task_ref = str(arguments["task_id"])
        note_req = DevTaskNoteCreate(
            author=arguments.get("author", "agent"),
            note_type=DevTaskNoteType(arguments.get("note_type", "progress")),
            content=arguments["content"],
        )
        note = await add_dev_task_note(session, ws_id, task_ref, note_req)
        conv_id = str(arguments.get("agent_conversation_id") or "").strip()
        prof = str(arguments.get("agent_profile") or "").strip()
        if conv_id or prof:
            task_obj = await resolve_dev_task_by_ref(session, ws_id, task_ref)
            if conv_id:
                task_obj.agent_conversation_id = conv_id
            if prof:
                task_obj.agent_profile = prof
            await session.flush()
        await session.commit()
        return {
            "content": [
                {
                    "type": "text",
                    "text": f"Nota registrada com sucesso (ID: {note.id}) para a tarefa {task_ref}.",
                }
            ]
        }

    elif tool_name == "submit_dev_task":
        task_ref = str(arguments["task_id"])
        submit_req = DevTaskSubmit(
            summary=arguments["summary"],
            delivery_summary=arguments["summary"],
            dev_commit_sha=arguments.get("dev_commit_sha"),
            execute_verification=arguments.get("execute_verification", True),
            verification_output=arguments.get("verification_output"),
        )
        try:
            task = await submit_dev_task(
                session=session,
                workspace_id=ws_id,
                task_id=task_ref,
                req=submit_req,
            )
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.commit()
            return {
                "content": [{"type": "text", "text": f"Erro de verificação ou entrega: {exc}"}],
                "isError": True,
            }

    elif tool_name == "approve_dev_task":
        task_ref = str(arguments["task_id"])
        actor_author = await resolve_dev_task_actor(
            session,
            user_id,
            fallback=str(arguments.get("author") or "Operador"),
        )
        explicit_author = str(arguments.get("author") or "").strip()
        approve_req = DevTaskApprove(
            prod_version=arguments.get("prod_version"),
            note=arguments.get("note"),
            author=explicit_author if explicit_author and explicit_author != "Operador" else actor_author,
        )
        task = await approve_dev_task(session, ws_id, task_ref, approve_req)
        await session.commit()
        task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
        return {
            "content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}],
            "structuredContent": task_dict,
        }

    elif tool_name == "return_dev_task":
        task_ref = str(arguments["task_id"])
        actor_author = await resolve_dev_task_actor(
            session,
            user_id,
            fallback=str(arguments.get("author") or "Operador"),
        )
        explicit_author = str(arguments.get("author") or "").strip()
        return_req = DevTaskReturn(
            reason=arguments["reason"],
            author=explicit_author if explicit_author and explicit_author != "Operador" else actor_author,
        )
        task = await return_dev_task(session, ws_id, task_ref, return_req)
        await session.commit()
        task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
        return {
            "content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}],
            "structuredContent": task_dict,
        }

    elif tool_name == "complete_dev_task":
        task_ref = str(arguments["task_id"])
        summary = arguments["summary"]
        execute_verification = arguments.get("execute_verification", True)

        try:
            task = await complete_dev_task(
                session=session,
                workspace_id=ws_id,
                task_id=task_ref,
                summary=summary,
                execute_verification=execute_verification,
                verification_output=arguments.get("verification_output"),
                dev_commit_sha=arguments.get("dev_commit_sha"),
            )
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.commit()
            return {
                "content": [{"type": "text", "text": f"Erro de verificação ou conclusão: {exc}"}],
                "isError": True,
            }

    elif tool_name == "fail_dev_task":
        task_ref = str(arguments["task_id"])
        reason = arguments["reason"]
        is_blocked = arguments.get("is_blocked", False)
        blocker_details = arguments.get("blocker_details")
        task = await fail_dev_task(
            session=session,
            workspace_id=ws_id,
            task_id=task_ref,
            reason=reason,
            is_blocked=is_blocked,
            blocker_details=blocker_details,
        )
        await session.commit()
        task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
        return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}

    elif tool_name in ("claim_next_remote_task", "heartbeat_remote_task", "finish_remote_task"):
        host = str(arguments.get("host") or "")
        run_id = str(arguments.get("run_id") or "")
        try:
            remote_result: dict[str, Any]
            if tool_name == "claim_next_remote_task":
                remote_result = await claim_next_remote_task(session, ws_id, host)
            elif tool_name == "heartbeat_remote_task":
                remote_result = dict(await heartbeat_remote_task(session, ws_id, host, run_id))
            else:
                reason = str(arguments.get("reason") or "")
                remote_result = dict(await finish_remote_task(session, ws_id, host, run_id, reason))
            await session.commit()
        except AppException as exc:
            await session.rollback()
            return {"content": [{"type": "text", "text": exc.message}], "isError": True}
        return {
            "content": [{"type": "text", "text": json.dumps(remote_result, ensure_ascii=False)}],
            "structuredContent": remote_result,
        }

    elif tool_name == "confirm_dev_task":
        task_ref = str(arguments["task_id"])
        author = str(arguments.get("author") or "Operador")
        try:
            task = await confirm_new_dev_task(session, ws_id, task_ref, author=author)
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.rollback()
            return {
                "content": [{"type": "text", "text": f"Erro ao confirmar tarefa em 1. Aberta: {exc}"}],
                "isError": True,
            }

    elif tool_name == "start_interview_dev_task":
        task_ref = str(arguments["task_id"])
        author = str(arguments.get("author") or "agent")
        try:
            task = await start_interview_dev_task(session, ws_id, task_ref, author=author)
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.rollback()
            return {
                "content": [{"type": "text", "text": f"Erro ao iniciar entrevista: {exc}"}],
                "isError": True,
            }

    elif tool_name == "reopen_interview_dev_task":
        task_ref = str(arguments["task_id"])
        try:
            reopen_req = DevTaskReopenInterview(
                reason=str(arguments["reason"]),
                author=str(arguments.get("author") or "Operador"),
            )
            task = await reopen_interview_dev_task(session, ws_id, task_ref, reopen_req)
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.rollback()
            return {
                "content": [{"type": "text", "text": f"Erro ao reabrir entrevista: {exc}"}],
                "isError": True,
            }

    elif tool_name == "escalate_dev_task":
        try:
            task = await escalate_dev_task(
                session,
                ws_id,
                str(arguments["task_id"]),
                reason=str(arguments["reason"]),
                author=str(arguments.get("author") or "antigravity"),
            )
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}]}
        except Exception as exc:
            await session.rollback()
            return {
                "content": [{"type": "text", "text": f"Erro ao promover tarefa para Via Completa: {exc}"}],
                "isError": True,
            }

    elif tool_name == "list_solicitations":
        proj_ref = arguments.get("project")
        resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, str(proj_ref)) if proj_ref else None
        sol_list_res = await list_solicitations(
            session=session,
            workspace_id=ws_id,
            status_filter=arguments.get("status"),
            project_id=resolved_pid,
            label_slug=arguments.get("label"),
            search=arguments.get("search"),
            limit=int(arguments.get("limit") or 30),
        )
        await session.commit()
        sol_list_data = sol_list_res.model_dump(mode="json")
        return {"content": [{"type": "text", "text": json.dumps(sol_list_data, indent=2)}], "structuredContent": sol_list_data}

    elif tool_name == "get_solicitation":
        try:
            detail = await get_solicitation_detail(session, ws_id, str(arguments["ref"]))
            await session.commit()
            sol_detail_data = detail.model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(sol_detail_data, indent=2)}], "structuredContent": sol_detail_data}
        except Exception as exc:
            await session.rollback()
            return {"content": [{"type": "text", "text": f"Erro ao consultar solicitação: {exc}"}], "isError": True}

    elif tool_name == "create_solicitation":
        try:
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, str(arguments["project"]))
            if resolved_pid is None:
                raise ValueError(f"Projeto '{arguments['project']}' não encontrado.")
            sol_create_req = SolicitationCreate(
                title=str(arguments["title"]),
                body=arguments.get("body"),
                project_id=resolved_pid,
                label_slugs=list(arguments.get("label_slugs") or []),
                created_by_name=arguments.get("author_name"),
            )
            sol = await create_solicitation(session, ws_id, sol_create_req, created_by_id=user_id)
            await session.commit()
            sol_created_data = sol.model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(sol_created_data, indent=2)}], "structuredContent": sol_created_data}
        except Exception as exc:
            await session.rollback()
            return {"content": [{"type": "text", "text": f"Erro ao criar solicitação: {exc}"}], "isError": True}

    elif tool_name == "comment_solicitation":
        try:
            msg_req = SolicitationMessageCreate(
                content=str(arguments["content"]),
                author_type=DevSolicitationAuthorType(str(arguments.get("author_type") or "agent")),
                author_name=str(arguments.get("author_name") or "antigravity"),
            )
            msg = await add_solicitation_message(session, ws_id, str(arguments["ref"]), msg_req, user_id=user_id)
            await session.commit()
            sol_msg_data = msg.model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(sol_msg_data, indent=2)}], "structuredContent": sol_msg_data}
        except Exception as exc:
            await session.rollback()
            return {"content": [{"type": "text", "text": f"Erro ao comentar solicitação: {exc}"}], "isError": True}

    elif tool_name == "convert_solicitation_to_task":
        try:
            conv_req = SolicitationConvertToTaskRequest(
                execution_mode=DevTaskExecutionMode(str(arguments.get("execution_mode") or "express")),
                title=arguments.get("title"),
                instruction=arguments.get("instruction"),
                slice_name=str(arguments.get("slice_name") or "core"),
                task_type=DevTaskType(str(arguments.get("task_type") or "feature")),
                priority=DevTaskPriority(str(arguments.get("priority") or "medium")),
                verification_command=arguments.get("verification_command"),
            )
            task = await convert_solicitation_to_task(
                session,
                ws_id,
                str(arguments["ref"]),
                conv_req,
                created_by_id=user_id,
                actor_name=str(arguments.get("author_name") or "antigravity"),
            )
            await session.commit()
            task_dict = DevTaskResponse.model_validate(task).model_dump(mode="json")
            return {"content": [{"type": "text", "text": json.dumps(task_dict, indent=2)}], "structuredContent": task_dict}
        except Exception as exc:
            await session.rollback()
            return {"content": [{"type": "text", "text": f"Erro ao converter solicitação: {exc}"}], "isError": True}

    else:
        return {
            "content": [{"type": "text", "text": f"Ferramenta desconhecida: '{tool_name}'"}],
            "isError": True,
        }


async def handle_tool_call(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Executa a ferramenta MCP chamada pelo agente interagindo diretamente com o serviço."""
    await init_local_database_if_needed()

    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, arguments.get("workspace_id"))
        return await execute_slice_tool(
            tool_name=tool_name,
            arguments=arguments,
            session=session,
            workspace_id=ws_id,
        )


async def run_mcp_server() -> None:
    """Loop principal de leitura de comandos JSON-RPC 2.0 sobre stdin/stdout."""
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await loop.connect_read_pipe(lambda: protocol, sys.stdin)

    while True:
        line_bytes = await reader.readline()
        if not line_bytes:
            break

        line = line_bytes.decode("utf-8").strip()
        if not line:
            continue

        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            }
        elif method == "notifications/initialized":
            continue
        elif method == "ping":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS_DEFINITIONS},
            }
        elif method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            try:
                call_result = await handle_tool_call(tool_name, arguments)
                resp = {"jsonrpc": "2.0", "id": req_id, "result": call_result}
            except Exception as exc:
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Erro interno ao executar {tool_name}: {exc}"}],
                        "isError": True,
                    },
                }
        else:
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Método não encontrado: '{method}'"},
            }

        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    asyncio.run(run_mcp_server())


if __name__ == "__main__":
    main()
