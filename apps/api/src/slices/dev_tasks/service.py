import asyncio
import logging
import os
import posixpath
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.security import get_password_hash
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.audit.service import log_audit_event
from src.slices.auth.models import User
from src.slices.dev_tasks.interview import (
    build_interview_bootstrap_prompt,
    evaluate_dev_task_readiness,
)
from src.slices.dev_tasks.models import (
    REMOTE_ACTIVE_STATUSES,
    TASK_CODE_ALPHABET,
    DevSolicitation,
    DevSolicitationTaskLink,
    DevTask,
    DevTaskExecutionMode,
    DevTaskNote,
    DevTaskNoteType,
    DevTaskStatus,
    generate_random_task_code,
    normalize_dev_task_status,
    normalize_task_code,
)
from src.slices.dev_tasks.remote_execution import (
    discard_queued_dispatch,
    enqueue_remote_execution,
    executors_last_seen,
    is_executor_online,
    sweep_remote_executions,
)
from src.slices.dev_tasks.schemas import (
    AgentExecutorProfile,
    DevTaskApprove,
    DevTaskAutoDispatchSettingsResponse,
    DevTaskAutoDispatchSettingsUpdate,
    DevTaskConsolidate,
    DevTaskCreate,
    DevTaskExecuteRequest,
    DevTaskExecuteResponse,
    DevTaskInterviewTerminalRequest,
    DevTaskInterviewTerminalResponse,
    DevTaskNoteCreate,
    DevTaskPlan,
    DevTaskPromoteRelease,
    DevTaskReopenInterview,
    DevTaskResponse,
    DevTaskResumeConversationRequest,
    DevTaskResumeConversationResponse,
    DevTaskReturn,
    DevTaskSubmit,
    DevTaskUpdate,
)
from src.slices.terminal.service import (
    assert_agent_profile_available,
    rollback_spawned_agent_session,
    spawn_agent_session_for_task,
)
from src.slices.workspaces.dependencies import module_access_restricted
from src.slices.workspaces.models import (
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
    WorkspaceSliceConfig,
)

logger = logging.getLogger(__name__)


def _collect_local_caller_pids() -> list[int]:
    """Coleta os PIDs ancestrais locais (/proc) somados aos repassados via SOFTFORGE_CALLER_PIDS."""
    pids: list[int] = []
    seen: set[int] = set()

    raw_env = os.environ.get("SOFTFORGE_CALLER_PIDS", "").strip()
    if raw_env:
        for part in raw_env.split(","):
            part = part.strip()
            if part.isdigit():
                val = int(part)
                if val > 1 and val not in seen:
                    seen.add(val)
                    pids.append(val)

    try:
        pid = os.getpid()
        steps = 0
        while pid > 1 and steps < 32:
            steps += 1
            if pid not in seen:
                seen.add(pid)
                pids.append(pid)
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="ignore") as f:
                stat_text = f.read()
            _, rest = stat_text.rsplit(")", 1)
            fields = rest.strip().split()
            ppid = int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0
            if ppid <= 1 or ppid == pid:
                break
            pid = ppid
    except OSError:
        pass

    return pids


_VALID_AGENT_PROFILES = frozenset({"agy", "claude", "codex", "opencode", "hermes"})


async def resolve_caller_pty_session_details(
    workspace_id: uuid.UUID,
) -> tuple[str | None, str | None, str | None]:
    """Identifica a sessão PTY (session_id, código provisório, profile) que disparou o comando."""
    env_sid = os.environ.get("SOFTFORGE_TERMINAL_SESSION_ID", "").strip() or None
    env_code = normalize_task_code(os.environ.get("SOFTFORGE_PROVISIONAL_TASK_CODE"))
    caller_pids = _collect_local_caller_pids()

    try:
        from src.slices.terminal.service import find_caller_pty_session_info

        matched = await find_caller_pty_session_info(
            workspace_id=workspace_id,
            session_id=env_sid,
            caller_pids=caller_pids,
        )
        if matched:
            matched_sid, matched_code, matched_profile = matched
            return matched_sid, matched_code or env_code, matched_profile
    except ImportError:
        pass
    except Exception:
        pass

    return env_sid, env_code, None


async def resolve_caller_pty_context(
    workspace_id: uuid.UUID,
) -> tuple[str | None, str | None]:
    """Identifica a sessão PTY (e seu código provisório) que disparou o comando."""
    sid, code, _ = await resolve_caller_pty_session_details(workspace_id)
    return sid, code


async def _get_reserved_provisional_codes(workspace_id: uuid.UUID) -> set[str]:
    """Obtém códigos provisórios de abas de agentes ainda não salvos (desacoplado via ImportError)."""
    try:
        from src.slices.terminal.service import get_active_provisional_codes

        return await get_active_provisional_codes(workspace_id)
    except ImportError:
        return set()
    except Exception:
        return set()


async def _is_code_available(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    code: str,
) -> bool:
    stmt = select(DevTask.id).where(
        DevTask.workspace_id == workspace_id,
        DevTask.code == code,
    )
    res = await session.execute(stmt)
    return res.scalar_one_or_none() is None


async def generate_unique_workspace_task_code(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    extra_reserved: set[str] | None = None,
) -> str:
    """Gera um código XXX-XXX único no workspace evitando colisões no banco e em abas provisórias."""
    reserved = set(extra_reserved or ())
    for _ in range(64):
        cand = generate_random_task_code()
        if cand in reserved:
            continue
        if await _is_code_available(session, workspace_id, cand):
            return cand
    while True:
        cand = generate_random_task_code()
        if await _is_code_available(session, workspace_id, cand):
            return cand


def _clean_str_list(items: Sequence[str] | None) -> list[str]:
    if not items:
        return []
    return [str(item).strip() for item in items if str(item).strip()]


_OPERATIONAL_CARROZ_ACTOR = "carroz:external_sources"


def _is_operational_carroz_task(task: DevTask) -> bool:
    """Identifica tarefas operacionais de captação de vitrine externa do Carroz (sem edição de código/git)."""
    return (getattr(task, "created_by_actor", None) or "").strip() == _OPERATIONAL_CARROZ_ACTOR


def _has_complete_plan_contract(
    plan_markdown: str | None,
    target_files: Sequence[str] | None,
    acceptance_criteria: Sequence[str] | None,
    verification_command: str | None,
    *,
    allow_empty_target_files: bool = False,
) -> bool:
    has_files = True if allow_empty_target_files else bool(_clean_str_list(target_files))
    return bool(
        (plan_markdown or "").strip()
        and has_files
        and _clean_str_list(acceptance_criteria)
        and (verification_command or "").strip()
    )


async def hydrate_dev_tasks_subtasks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    tasks: Sequence[DevTask],
) -> None:
    """Hidrata `subtasks` em lote via SQL único (evita MissingGreenlet em AsyncSession)."""
    if not tasks:
        return
    parent_ids = [t.id for t in tasks if t.parent_task_id is None]
    children_by_parent: dict[uuid.UUID, list[DevTask]] = {pid: [] for pid in parent_ids}
    if parent_ids:
        stmt = (
            select(DevTask)
            .where(
                DevTask.workspace_id == workspace_id,
                DevTask.parent_task_id.in_(parent_ids),
            )
            .order_by(DevTask.task_number.asc(), DevTask.created_at.asc())
        )
        res = await session.execute(stmt)
        for child in res.scalars().all():
            if child.parent_task_id in children_by_parent:
                set_committed_value(child, "subtasks", [])
                children_by_parent[child.parent_task_id].append(child)

    for t in tasks:
        if t.parent_task_id is None:
            children = children_by_parent.get(t.id, [])
            set_committed_value(t, "subtasks", children)
        else:
            set_committed_value(t, "subtasks", [])

    project_info_by_id: dict[
        uuid.UUID,
        tuple[str, str, str | None, str | None, str | None, str | None, str | None],
    ] = {}
    project_ids = list({t.project_id for t in tasks if t.project_id is not None})
    if project_ids:
        try:
            from src.slices.projects.models import Project

            proj_rows = (
                await session.execute(
                    select(
                        Project.id,
                        Project.name,
                        Project.slug,
                        Project.kind,
                        Project.dev_path,
                        Project.prod_path,
                        Project.obsidian_path,
                        Project.execution_host,
                    ).where(
                        Project.workspace_id == workspace_id,
                        Project.id.in_(project_ids),
                    )
                )
            ).all()
            for pid, pname, pslug, pkind, pdev, pprod, pobs, phost in proj_rows:
                project_info_by_id[pid] = (
                    str(pname),
                    str(pslug),
                    str(pkind) if pkind else None,
                    str(pdev) if pdev else None,
                    str(pprod) if pprod else None,
                    str(pobs) if pobs else None,
                    str(phost) if phost else None,
                )
        except ImportError:
            pass

    assistant_name_by_id: dict[uuid.UUID, str] = {}
    assistant_ids = list({t.assistant_id for t in tasks if t.assistant_id is not None})
    if assistant_ids:
        try:
            from src.slices.ai_assistants.models import AiAssistant

            asst_rows = (
                await session.execute(
                    select(AiAssistant.id, AiAssistant.name).where(
                        AiAssistant.workspace_id == workspace_id,
                        AiAssistant.id.in_(assistant_ids),
                    )
                )
            ).all()
            for aid, aname in asst_rows:
                assistant_name_by_id[aid] = str(aname)
        except ImportError:
            pass

    sol_codes_by_task: dict[uuid.UUID, list[str]] = {t.id: [] for t in tasks}
    task_ids = [t.id for t in tasks]
    if task_ids:
        sol_rows = (
            await session.execute(
                select(DevSolicitationTaskLink.dev_task_id, DevSolicitation.code)
                .join(DevSolicitation, DevSolicitation.id == DevSolicitationTaskLink.solicitation_id)
                .where(
                    DevSolicitationTaskLink.workspace_id == workspace_id,
                    DevSolicitationTaskLink.dev_task_id.in_(task_ids),
                )
                .order_by(DevSolicitation.sequence_number.asc())
            )
        ).all()
        for tid, scode in sol_rows:
            if tid in sol_codes_by_task:
                sol_codes_by_task[tid].append(str(scode))

    hosts = {info[6] for info in project_info_by_id.values() if info[6]}
    hosts |= {t.execution_host for t in tasks if t.execution_host and t.remote_state}
    last_seen_by_host = await executors_last_seen(session, workspace_id, hosts)

    for t in tasks:
        info = project_info_by_id.get(t.project_id) if t.project_id is not None else None
        t.__dict__["_project_name"] = info[0] if info else None
        t.__dict__["_project_slug"] = info[1] if info else None
        t.__dict__["_project_kind"] = info[2] if info else None
        t.__dict__["_project_dev_path"] = info[3] if info else None
        t.__dict__["_project_prod_path"] = info[4] if info else None
        t.__dict__["_project_obsidian_path"] = info[5] if info else None
        t.__dict__["_project_execution_host"] = info[6] if info else None
        task_host = (t.execution_host if t.remote_state else None) or (info[6] if info else None)
        t.__dict__["_executor_online"] = (
            is_executor_online(last_seen_by_host.get(task_host)) if task_host else None
        )
        t.__dict__["_assistant_name"] = (
            assistant_name_by_id.get(t.assistant_id) if t.assistant_id is not None else None
        )
        t.__dict__["_solicitation_codes"] = sol_codes_by_task.get(t.id, [])


async def resolve_project_ref_for_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_ref: str | uuid.UUID | None,
) -> uuid.UUID | None:
    """Resolve UUID de projeto a partir de UUID, slug ou domínio (seguro ao Deletion Test)."""
    if project_ref is None:
        return None
    if isinstance(project_ref, uuid.UUID):
        try:
            from src.slices.projects.models import Project

            found_id = (
                await session.execute(
                    select(Project.id).where(
                        Project.workspace_id == workspace_id,
                        Project.id == project_ref,
                    )
                )
            ).scalar_one_or_none()
            return found_id
        except ImportError:
            return None

    cleaned = str(project_ref).strip()
    if not cleaned:
        return None
    try:
        from src.slices.projects.service import resolve_project_by_ref

        proj = await resolve_project_by_ref(session, workspace_id, cleaned)
        return proj.id if proj else None
    except ImportError:
        return None


async def _resolve_project_and_domain(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None,
    domain_target: str | None,
    *,
    domain_explicit: bool = False,
) -> tuple[uuid.UUID | None, str]:
    """Sincroniza project_id <-> domain_target bidirecionalmente entre DevTasks e Projects."""
    clean_domain = (domain_target or "").strip()
    try:
        from src.slices.projects.models import Project
    except ImportError:
        return project_id, clean_domain or settings.default_domain

    resolved_pid = project_id
    resolved_domain = clean_domain

    if resolved_pid is not None:
        proj = (
            await session.execute(
                select(Project).where(
                    Project.id == resolved_pid,
                    Project.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if proj is None:
            raise NotFoundException(message="Projeto informado não encontrado neste workspace.")
        if proj.domain and (not domain_explicit or not resolved_domain):
            resolved_domain = proj.domain.strip()
    elif resolved_domain:
        proj = (
            await session.execute(
                select(Project)
                .where(
                    Project.workspace_id == workspace_id,
                    Project.domain.is_not(None),
                    func.lower(Project.domain) == resolved_domain.lower(),
                )
                .order_by(Project.is_archived.asc(), Project.created_at.asc())
            )
        ).scalars().first()
        if proj is not None:
            resolved_pid = proj.id

    return resolved_pid, resolved_domain or settings.default_domain


async def _validate_optional_assistant_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID | None,
) -> uuid.UUID | None:
    """Valida vínculo opcional com AiAssistant do Workspace preservando Deletion Test."""
    if assistant_id is None:
        return None
    try:
        from src.slices.ai_assistants.models import AiAssistant
    except ImportError:
        return assistant_id

    found_id = (
        await session.execute(
            select(AiAssistant.id).where(
                AiAssistant.id == assistant_id,
                AiAssistant.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if found_id is None:
        raise AppException(
            message="Assistente de IA selecionado não pertence a este Workspace.",
            status_code=400,
        )
    return found_id


async def _safe_audit_event(
    *,
    action: str,
    resource_id: str | None,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    try:
        await log_audit_event(
            action=action,
            resource_type="dev_task",
            resource_id=resource_id,
            workspace_id=workspace_id,
            user_id=user_id,
            user_email=user_email,
        )
    except Exception as exc:
        logger.warning("Falha não bloqueante ao registrar auditoria %s: %s", action, exc)


async def resolve_dev_task_actor(
    session: AsyncSession,
    user_id: uuid.UUID | None = None,
    *,
    fallback: str | None = None,
) -> str:
    """Identifica o ator (API Key ou usuário JWT) para auditoria completa de DevTasks."""
    api_key = get_current_api_key()
    if api_key is not None:
        return f"api_key:{api_key.name} [{api_key.key_prefix}]"[:160]
    if user_id is not None:
        user_email = (
            await session.execute(select(User.email).where(User.id == user_id))
        ).scalar_one_or_none()
        if user_email and str(user_email).strip():
            return str(user_email).strip()[:160]
    cleaned = (fallback or "").strip()
    return (cleaned or "system")[:160]


async def get_auto_dispatch_settings(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> DevTaskAutoDispatchSettingsResponse:
    """Retorna a configuração efetiva de despacho automático (kill switch + timeout padrão)."""
    cfg = (
        await session.execute(
            select(WorkspaceSliceConfig).where(
                WorkspaceSliceConfig.workspace_id == workspace_id,
                WorkspaceSliceConfig.slice_id == "dev_tasks",
            )
        )
    ).scalar_one_or_none()
    params = dict(cfg.custom_params or {}) if cfg and isinstance(cfg.custom_params, dict) else {}
    raw_enabled = params.get("auto_dispatch_enabled", True)
    ws_enabled = bool(raw_enabled) if raw_enabled is not None else True
    raw_timeout = params.get("auto_dispatch_default_timeout_minutes", 30)
    try:
        default_timeout = max(5, min(240, int(raw_timeout)))
    except (TypeError, ValueError):
        default_timeout = 30
    global_enabled = bool(getattr(settings, "SOFTFORGE_AUTO_DISPATCH_ENABLED", True))
    return DevTaskAutoDispatchSettingsResponse(
        enabled=ws_enabled,
        default_timeout_minutes=default_timeout,
        global_env_enabled=global_enabled,
        effective_enabled=global_enabled and ws_enabled,
    )


async def update_auto_dispatch_settings(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskAutoDispatchSettingsUpdate,
    *,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str | None = None,
) -> DevTaskAutoDispatchSettingsResponse:
    """Atualiza o kill switch / timeout padrão de despacho automático do workspace."""
    cfg = (
        await session.execute(
            select(WorkspaceSliceConfig).where(
                WorkspaceSliceConfig.workspace_id == workspace_id,
                WorkspaceSliceConfig.slice_id == "dev_tasks",
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        cfg = WorkspaceSliceConfig(
            workspace_id=workspace_id,
            slice_id="dev_tasks",
            is_enabled=True,
            custom_params={},
        )
        session.add(cfg)
        await session.flush()

    params = dict(cfg.custom_params or {}) if isinstance(cfg.custom_params, dict) else {}
    if req.enabled is not None:
        params["auto_dispatch_enabled"] = bool(req.enabled)
    if req.default_timeout_minutes is not None:
        params["auto_dispatch_default_timeout_minutes"] = max(
            5, min(240, int(req.default_timeout_minutes))
        )
    cfg.custom_params = params
    await session.flush()

    updated_settings = await get_auto_dispatch_settings(session, workspace_id)
    await _safe_audit_event(
        action="dev_task.auto_dispatch_toggled",
        resource_id=str(workspace_id),
        workspace_id=workspace_id,
        user_id=actor_user_id,
        user_email=actor_email or ("enabled" if updated_settings.enabled else "paused"),
    )
    if updated_settings.effective_enabled:
        await dispatch_queued_dev_tasks_for_workspace(session, workspace_id)
    return updated_settings


async def create_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskCreate,
    created_by_id: uuid.UUID | None = None,
) -> DevTask:
    if not settings.is_production and os.getenv("TESTING") != "1":
        raise AppException(
            message=(
                "Criação bloqueada: a Fábrica de Software opera exclusivamente em Produção "
                f"({settings.FRONTEND_URL}). O ambiente de desenvolvimento é restrito a testes automatizados."
            ),
            status_code=403,
        )

    parent_task: DevTask | None = None
    if req.parent_task_id is not None:
        parent_task = await resolve_dev_task_by_ref(session, workspace_id, req.parent_task_id)
        if parent_task.parent_task_id is not None:
            raise AppException(
                message="Não é permitido criar subtarefa aninhada dentro de outra subtarefa.",
                status_code=400,
            )

    max_num_stmt = select(func.coalesce(func.max(DevTask.task_number), 0)).where(
        DevTask.workspace_id == workspace_id
    )
    max_num_res = await session.execute(max_num_stmt)
    next_number = int(max_num_res.scalar_one() or 0) + 1

    instruction_text = req.instruction if req.instruction is not None else req.description
    domain_explicit = "domain_target" in req.model_fields_set and bool((req.domain_target or "").strip())
    if parent_task is not None:
        slice_clean = (
            req.slice_name.strip().lower()
            if req.slice_name and req.slice_name != "core"
            else parent_task.slice_name
        )
        raw_domain = (req.domain_target or "").strip() or parent_task.domain_target
        verification_cmd = (
            req.verification_command.strip()
            if req.verification_command and req.verification_command.strip()
            else parent_task.verification_command
        )
        initial_project_id = req.project_id or parent_task.project_id
    else:
        slice_clean = (req.slice_name or "core").strip().lower()
        raw_domain = (req.domain_target or "").strip() if domain_explicit else ""
        verification_cmd = req.verification_command.strip() if req.verification_command else None
        initial_project_id = req.project_id

    resolved_project_id, domain_target = await _resolve_project_and_domain(
        session=session,
        workspace_id=workspace_id,
        project_id=initial_project_id,
        domain_target=raw_domain,
        domain_explicit=domain_explicit,
    )

    target_files_clean = _clean_str_list(req.target_files)
    criteria_clean = _clean_str_list(req.acceptance_criteria)
    plan_md = req.plan_markdown.strip() if req.plan_markdown and req.plan_markdown.strip() else None
    exec_prompt = (
        req.execution_prompt.strip()
        if req.execution_prompt and req.execution_prompt.strip()
        else None
    )

    if parent_task is not None:
        resolved_status = DevTaskStatus.PLANNED.value
    elif req.initial_status:
        if req.initial_status not in (
            DevTaskStatus.DRAFT.value,
            DevTaskStatus.NEW.value,
        ):
            raise AppException(
                message=(
                    f"Estágio inicial inválido para tarefa-raiz ('{req.initial_status}'). "
                    "Tarefas-raiz iniciam apenas em 'draft' (1. Aberta · Rascunho) ou 'new' (1. Aberta). "
                    "Use /confirm-new, /interview e /plan para avançar."
                ),
                status_code=400,
            )
        resolved_status = req.initial_status
    else:
        resolved_status = DevTaskStatus.DRAFT.value

    resolved_session_id = (req.terminal_session_id or "").strip() or None
    provisional_code = normalize_task_code(req.code)

    if parent_task is None:
        if resolved_session_id is None or provisional_code is None:
            caller_sid, caller_code = await resolve_caller_pty_context(workspace_id)
            if resolved_session_id is None:
                resolved_session_id = caller_sid
            if provisional_code is None and caller_sid and resolved_session_id == caller_sid:
                provisional_code = caller_code

    session_has_existing_task = False
    if resolved_session_id and parent_task is None:
        existing_for_sess_stmt = (
            select(DevTask.id)
            .where(
                DevTask.workspace_id == workspace_id,
                DevTask.terminal_session_id == resolved_session_id,
            )
            .limit(1)
        )
        session_has_existing_task = (
            await session.execute(existing_for_sess_stmt)
        ).scalar_one_or_none() is not None

    explicit_code = normalize_task_code(req.code)
    resolved_code: str | None = None
    if explicit_code and await _is_code_available(session, workspace_id, explicit_code):
        resolved_code = explicit_code
    elif (
        parent_task is None
        and provisional_code
        and not session_has_existing_task
        and await _is_code_available(session, workspace_id, provisional_code)
    ):
        resolved_code = provisional_code

    if not resolved_code:
        reserved_provisional = await _get_reserved_provisional_codes(workspace_id)
        if provisional_code and session_has_existing_task:
            reserved_provisional.add(provisional_code)
        resolved_code = await generate_unique_workspace_task_code(
            session,
            workspace_id,
            extra_reserved=reserved_provisional,
        )

    resolved_assistant_id = await _validate_optional_assistant_id(
        session,
        workspace_id,
        req.assistant_id,
    )
    actor_label = await resolve_dev_task_actor(
        session,
        created_by_id,
        fallback=req.assigned_agent,
    )
    ws_dispatch_cfg = await get_auto_dispatch_settings(session, workspace_id)
    resolved_timeout = (
        int(req.auto_execute_timeout_minutes)
        if req.auto_execute_timeout_minutes is not None
        else ws_dispatch_cfg.default_timeout_minutes
    )
    is_direct_auto_plan = bool(
        parent_task is None
        and req.auto_execute
        and _has_complete_plan_contract(plan_md, target_files_clean, criteria_clean, verification_cmd)
    )
    resolved_self_eval = None
    if is_direct_auto_plan:
        resolved_status = DevTaskStatus.PLANNED.value
        resolved_self_eval = evaluate_dev_task_readiness(
            title=req.title,
            instruction=instruction_text,
            interview_summary=req.interview_summary,
            plan_markdown=plan_md,
            target_files=target_files_clean,
            acceptance_criteria=criteria_clean,
            verification_command=verification_cmd,
            execution_prompt=exec_prompt,
        ).model_dump(mode="json")

    task = DevTask(
        workspace_id=workspace_id,
        project_id=resolved_project_id,
        assistant_id=resolved_assistant_id,
        parent_task_id=parent_task.id if parent_task else None,
        task_number=next_number,
        code=resolved_code,
        terminal_session_id=resolved_session_id,
        agent_conversation_id=(req.agent_conversation_id or "").strip() or None,
        agent_profile=(req.agent_profile or "").strip() or None,
        slice_name=slice_clean,
        title=req.title,
        description=instruction_text,
        interview_summary=req.interview_summary,
        plan_markdown=plan_md,
        execution_prompt=exec_prompt,
        self_evaluation=resolved_self_eval,
        domain_target=domain_target,
        task_type=req.task_type.value,
        priority=req.priority.value,
        execution_mode=req.execution_mode.value,
        status=resolved_status,
        target_files=target_files_clean,
        acceptance_criteria=criteria_clean,
        verification_command=verification_cmd,
        git_branch=req.git_branch,
        assigned_agent=req.assigned_agent,
        created_by_id=created_by_id,
        auto_execute=bool(req.auto_execute) if parent_task is None else False,
        auto_execute_timeout_minutes=resolved_timeout,
        created_by_actor=actor_label,
    )
    session.add(task)
    await session.flush()

    if req.solicitation_refs:
        from src.slices.dev_tasks.solicitations_service import link_task_to_solicitations

        await link_task_to_solicitations(
            session=session,
            workspace_id=workspace_id,
            task=task,
            solicitation_refs=req.solicitation_refs,
            actor_name=actor_label,
        )

    if parent_task is not None:
        parent_note = DevTaskNote(
            task_id=parent_task.id,
            author=req.assigned_agent or "Orquestrador",
            note_type=DevTaskNoteType.PROGRESS.value,
            content=f"Subtarefa {task.code} criada para '{task.title}'.",
        )
        session.add(parent_note)
        await session.flush()
    elif is_direct_auto_plan:
        plan_note = DevTaskNote(
            task_id=task.id,
            author=actor_label,
            note_type=DevTaskNoteType.DECISION.value,
            content=(
                f"Tarefa {task.code} criada com auto_execute=true e contrato completo por '{actor_label}' "
                "(3. Plano direto)."
            ),
        )
        session.add(plan_note)
        await session.flush()
        await _safe_audit_event(
            action="dev_task.created",
            resource_id=str(task.id),
            workspace_id=workspace_id,
            user_id=created_by_id,
            user_email=actor_label,
        )
        await try_auto_dispatch_dev_task(session, workspace_id, task, actor=actor_label)

    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        ev = "planned" if is_direct_auto_plan else "created"
        await _notify_whatsapp(session, workspace_id, ev, task)
    return task


async def _notify_whatsapp(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    event_type: str,
    task: DevTask,
    extra: dict[str, Any] | None = None,
) -> None:
    try:
        from src.slices.dev_tasks.whatsapp_channel import enqueue_dev_task_whatsapp_notification

        await enqueue_dev_task_whatsapp_notification(session, workspace_id, event_type, task, extra=extra)
    except Exception as exc:
        logger.warning("Falha não-bloqueante ao disparar notificação WhatsApp (%s): %s", event_type, exc)


async def list_dev_tasks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    status: str | None = None,
    priority: str | None = None,
    slice_name: str | None = None,
    task_type: str | None = None,
    project_id: uuid.UUID | None = None,
    parent_task_id: uuid.UUID | None = None,
    root_only: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[DevTask], int]:
    base_stmt = select(DevTask).where(DevTask.workspace_id == workspace_id)
    count_stmt = select(func.count(DevTask.id)).where(DevTask.workspace_id == workspace_id)

    if parent_task_id is not None:
        base_stmt = base_stmt.where(DevTask.parent_task_id == parent_task_id)
        count_stmt = count_stmt.where(DevTask.parent_task_id == parent_task_id)
    elif root_only:
        base_stmt = base_stmt.where(DevTask.parent_task_id.is_(None))
        count_stmt = count_stmt.where(DevTask.parent_task_id.is_(None))

    if status:
        try:
            normalized_status = normalize_dev_task_status(status)
        except ValueError as exc:
            raise AppException(message=str(exc), status_code=400) from exc
        if normalized_status:
            base_stmt = base_stmt.where(DevTask.status == normalized_status)
            count_stmt = count_stmt.where(DevTask.status == normalized_status)
    if priority:
        base_stmt = base_stmt.where(DevTask.priority == priority)
        count_stmt = count_stmt.where(DevTask.priority == priority)
    if slice_name:
        base_stmt = base_stmt.where(DevTask.slice_name == slice_name.strip().lower())
        count_stmt = count_stmt.where(DevTask.slice_name == slice_name.strip().lower())
    if task_type:
        base_stmt = base_stmt.where(DevTask.task_type == task_type.strip().lower())
        count_stmt = count_stmt.where(DevTask.task_type == task_type.strip().lower())
    if project_id:
        proj_domain: str | None = None
        try:
            from src.slices.projects.models import Project

            proj_domain = (
                await session.execute(
                    select(Project.domain).where(
                        Project.workspace_id == workspace_id,
                        Project.id == project_id,
                    )
                )
            ).scalar_one_or_none()
        except ImportError:
            proj_domain = None

        if proj_domain and proj_domain.strip():
            proj_cond = or_(
                DevTask.project_id == project_id,
                (DevTask.project_id.is_(None))
                & (func.lower(DevTask.domain_target) == proj_domain.strip().lower()),
            )
            base_stmt = base_stmt.where(proj_cond)
            count_stmt = count_stmt.where(proj_cond)
        else:
            base_stmt = base_stmt.where(DevTask.project_id == project_id)
            count_stmt = count_stmt.where(DevTask.project_id == project_id)

    total_result = await session.execute(count_stmt)
    total = total_result.scalar_one()

    stmt = (
        base_stmt.order_by(DevTask.task_number.desc(), DevTask.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await session.execute(stmt)
    tasks = result.scalars().all()
    await hydrate_dev_tasks_subtasks(session, workspace_id, tasks)
    return tasks, total


async def get_dev_task_stage_counts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    root_only: bool = True,
) -> dict[str, int]:
    """Retorna contagens agregadas por estágio e total em atenção (Plano + Execução + Homologação)."""
    stmt = select(DevTask.status, func.count(DevTask.id)).where(
        DevTask.workspace_id == workspace_id
    )
    if root_only:
        stmt = stmt.where(DevTask.parent_task_id.is_(None))
    stmt = stmt.group_by(DevTask.status)

    result = await session.execute(stmt)
    counts: dict[str, int] = {
        "new": 0,
        "draft": 0,
        "interview": 0,
        "planned": 0,
        "in_progress": 0,
        "review": 0,
        "completed": 0,
        "blocked": 0,
    }
    total = 0

    for raw_status, raw_count in result.all():
        qty = int(raw_count or 0)
        total += qty
        try:
            normalized = normalize_dev_task_status(raw_status) or ""
        except ValueError:
            normalized = (raw_status or "").strip().lower()

        if normalized in ("blocked", "failed"):
            counts["blocked"] += qty
        elif normalized in counts:
            counts[normalized] += qty

    attention_total = counts["planned"] + counts["in_progress"] + counts["review"]
    return {
        **counts,
        "attention_total": attention_total,
        "total": total,
    }


async def resolve_dev_task_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_ref: str | uuid.UUID | int,
) -> DevTask:
    if isinstance(task_ref, uuid.UUID):
        return await get_dev_task(session, workspace_id, task_ref)

    raw_str = str(task_ref).strip()
    try:
        parsed_uuid = uuid.UUID(raw_str)
        return await get_dev_task(session, workspace_id, parsed_uuid)
    except ValueError:
        pass

    norm_code = normalize_task_code(raw_str)
    if norm_code:
        stmt = select(DevTask).where(
            DevTask.workspace_id == workspace_id,
            DevTask.code == norm_code,
        )
        res = await session.execute(stmt)
        task = res.scalars().first()
        if task:
            await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
            return task

    raw_no_hash = raw_str.lstrip("#").strip()
    if raw_no_hash.isdigit():
        num = int(raw_no_hash)
        stmt = select(DevTask).where(
            DevTask.workspace_id == workspace_id,
            DevTask.task_number == num,
        )
        res = await session.execute(stmt)
        task = res.scalars().first()
        if task:
            await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
            return task
        if len(raw_no_hash) == 6 and all(ch in TASK_CODE_ALPHABET for ch in raw_no_hash):
            compact_code = f"{raw_no_hash[:3]}-{raw_no_hash[3:]}"
            stmt_code = select(DevTask).where(
                DevTask.workspace_id == workspace_id,
                DevTask.code == compact_code,
            )
            res_code = await session.execute(stmt_code)
            task_by_code = res_code.scalars().first()
            if task_by_code:
                await hydrate_dev_tasks_subtasks(session, workspace_id, [task_by_code])
                return task_by_code

    raise NotFoundException(
        message=(
            f"Tarefa de desenvolvimento '{task_ref}' não encontrada neste workspace. "
            "Informe o código (ex: K7M-9P2), número legado (#001) ou UUID."
        )
    )


async def get_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
) -> DevTask:
    stmt = select(DevTask).where(
        DevTask.id == task_id,
        DevTask.workspace_id == workspace_id,
    )
    result = await session.execute(stmt)
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException(message="Tarefa de desenvolvimento não encontrada.")
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def update_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskUpdate,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)

    if req.title is not None:
        task.title = req.title
    if req.instruction is not None:
        task.description = req.instruction
    elif req.description is not None:
        task.description = req.description
    if req.slice_name is not None:
        task.slice_name = req.slice_name.strip().lower()
    if "project_id" in req.model_fields_set and req.project_id is None:
        task.project_id = None
    elif req.project_id is not None or (req.domain_target is not None and req.domain_target.strip()):
        domain_explicit_upd = "domain_target" in req.model_fields_set and bool((req.domain_target or "").strip())
        target_pid_upd = req.project_id if req.project_id is not None else (
            None if domain_explicit_upd else task.project_id
        )
        target_domain_upd = (req.domain_target or "").strip() if domain_explicit_upd else (
            "" if req.project_id is not None else task.domain_target
        )
        synced_pid, synced_domain = await _resolve_project_and_domain(
            session=session,
            workspace_id=workspace_id,
            project_id=target_pid_upd,
            domain_target=target_domain_upd,
            domain_explicit=domain_explicit_upd,
        )
        task.project_id = synced_pid
        task.domain_target = synced_domain
    if "assistant_id" in req.model_fields_set:
        if req.assistant_id is None:
            task.assistant_id = None
        else:
            task.assistant_id = await _validate_optional_assistant_id(
                session,
                workspace_id,
                req.assistant_id,
            )
    if req.task_type is not None:
        task.task_type = req.task_type.value
    if req.priority is not None:
        task.priority = req.priority.value
    if req.target_files is not None:
        task.target_files = _clean_str_list(req.target_files)
    if req.acceptance_criteria is not None:
        task.acceptance_criteria = _clean_str_list(req.acceptance_criteria)
    if req.verification_command is not None:
        task.verification_command = req.verification_command.strip() or None
    if req.interview_summary is not None:
        task.interview_summary = req.interview_summary
    if req.plan_markdown is not None:
        task.plan_markdown = req.plan_markdown
    if req.execution_prompt is not None:
        task.execution_prompt = req.execution_prompt.strip() or None
    if req.self_evaluation is not None:
        task.self_evaluation = req.self_evaluation
    if req.delivery_summary is not None:
        task.delivery_summary = req.delivery_summary
    if req.dev_commit_sha is not None:
        task.dev_commit_sha = req.dev_commit_sha
    if req.prod_version is not None:
        task.prod_version = req.prod_version
    if req.git_branch is not None:
        task.git_branch = req.git_branch
    if req.assigned_agent is not None:
        task.assigned_agent = req.assigned_agent
    if req.terminal_session_id is not None:
        task.terminal_session_id = req.terminal_session_id or None
    if req.agent_conversation_id is not None:
        task.agent_conversation_id = req.agent_conversation_id.strip() or None
    if req.agent_profile is not None:
        task.agent_profile = req.agent_profile.strip() or None
    if req.auto_execute is not None:
        task.auto_execute = bool(req.auto_execute)
    if req.auto_execute_timeout_minutes is not None:
        task.auto_execute_timeout_minutes = int(req.auto_execute_timeout_minutes)

    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def delete_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
) -> None:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    await session.delete(task)
    await session.flush()


async def plan_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskPlan,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)

    allowed_from = {
        DevTaskStatus.INTERVIEW.value,
        DevTaskStatus.PLANNED.value,
        DevTaskStatus.REVIEW.value,
        DevTaskStatus.BLOCKED.value,
        "todo",
    }
    if task.status not in allowed_from:
        raise AppException(
            message=(
                f"Não é possível fechar '3. Plano' a partir do status '{task.status}'. "
                "A tarefa-raiz precisa passar por '2. Entrevista' (interview) antes de fechar o plano "
                "(ou estar em Plano, Homologação ou Bloqueada para revisão)."
            ),
            status_code=400,
        )

    plan_md = req.plan_markdown.strip()
    target_files_clean = _clean_str_list(req.target_files)
    criteria_clean = _clean_str_list(req.acceptance_criteria)
    verify_cmd = req.verification_command.strip()

    if not _has_complete_plan_contract(plan_md, target_files_clean, criteria_clean, verify_cmd):
        raise AppException(
            message=(
                "Contrato incompleto para entrar em '3. Plano': exija plan_markdown, "
                "target_files (ao menos 1), acceptance_criteria (ao menos 1) e verification_command."
            ),
            status_code=400,
        )

    discard_queued_dispatch(task)
    task.plan_markdown = plan_md
    task.target_files = target_files_clean
    task.acceptance_criteria = criteria_clean
    task.verification_command = verify_cmd
    if req.interview_summary is not None:
        task.interview_summary = req.interview_summary.strip() or None
    if req.instruction is not None:
        task.description = req.instruction.strip() or task.description
    if req.execution_prompt is not None:
        task.execution_prompt = req.execution_prompt.strip() or None
    if req.project_id is not None or (req.domain_target and req.domain_target.strip()):
        domain_explicit_plan = bool(req.domain_target and req.domain_target.strip())
        plan_pid = req.project_id if req.project_id is not None else (
            None if domain_explicit_plan else task.project_id
        )
        plan_domain = (req.domain_target or "").strip() if domain_explicit_plan else (
            "" if req.project_id is not None else task.domain_target
        )
        synced_pid, synced_domain = await _resolve_project_and_domain(
            session=session,
            workspace_id=workspace_id,
            project_id=plan_pid,
            domain_target=plan_domain,
            domain_explicit=domain_explicit_plan,
        )
        task.project_id = synced_pid
        task.domain_target = synced_domain
    if "assistant_id" in req.model_fields_set:
        if req.assistant_id is None:
            task.assistant_id = None
        else:
            task.assistant_id = await _validate_optional_assistant_id(
                session,
                workspace_id,
                req.assistant_id,
            )
    if req.agent_profile is not None:
        task.agent_profile = req.agent_profile.strip() or None
    if req.auto_execute is not None:
        task.auto_execute = bool(req.auto_execute)
    if req.auto_execute_timeout_minutes is not None:
        task.auto_execute_timeout_minutes = int(req.auto_execute_timeout_minutes)
    task.status = DevTaskStatus.PLANNED.value
    task.self_evaluation = evaluate_dev_task_readiness(
        title=task.title,
        instruction=task.description,
        interview_summary=task.interview_summary,
        plan_markdown=task.plan_markdown,
        target_files=task.target_files,
        acceptance_criteria=task.acceptance_criteria,
        verification_command=task.verification_command,
        execution_prompt=task.execution_prompt,
    ).model_dump(mode="json")
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=req.author or "agent",
        note_type=DevTaskNoteType.DECISION.value,
        content=(
            f"Contrato '3. Plano' fechado para {task.formatted_number} "
            f"({len(target_files_clean)} arquivos-alvo, {len(criteria_clean)} critérios). "
            + (
                "Despacho automático opt-in (auto_execute=true) acionado."
                if task.auto_execute and task.parent_task_id is None
                else f"Aguardando comando 'executar {task.formatted_number}'."
            )
        ),
    )
    session.add(note)
    await session.flush()
    if task.auto_execute and task.parent_task_id is None:
        actor_label = await resolve_dev_task_actor(session, fallback=req.author)
        await try_auto_dispatch_dev_task(session, workspace_id, task, actor=actor_label)
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        await _notify_whatsapp(session, workspace_id, "planned", task)
    return task


async def consolidate_dev_tasks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskConsolidate,
    created_by_id: uuid.UUID | None = None,
) -> DevTask:
    """Consolida >=2 tarefas abertas/em entrevista do mesmo projeto em 1 nova Tarefa-Mãe em 3. Plano."""
    if not settings.is_production and os.getenv("TESTING") != "1":
        raise AppException(
            message=(
                "Consolidação bloqueada: a Fábrica de Software opera exclusivamente em Produção "
                f"({settings.FRONTEND_URL}). O ambiente de desenvolvimento é restrito a testes automatizados."
            ),
            status_code=403,
        )

    raw_refs = _clean_str_list(req.source_task_ids)
    if len(raw_refs) < 2:
        raise AppException(
            message="Informe ao menos 2 tarefas abertas distintas para consolidar.",
            status_code=400,
        )

    sources: list[DevTask] = []
    seen_ids: set[uuid.UUID] = set()
    allowed_statuses = (
        DevTaskStatus.DRAFT.value,
        DevTaskStatus.NEW.value,
        DevTaskStatus.INTERVIEW.value,
    )
    for ref in raw_refs:
        src = await resolve_dev_task_by_ref(session, workspace_id, ref)
        if src.id in seen_ids:
            raise AppException(
                message=f"A tarefa {src.formatted_number} foi informada mais de uma vez na consolidação.",
                status_code=400,
            )
        seen_ids.add(src.id)

        if src.parent_task_id is not None:
            raise AppException(
                message=f"A tarefa {src.formatted_number} já é uma subtarefa e não pode ser consolidada.",
                status_code=400,
            )
        if src.subtasks:
            raise AppException(
                message=(
                    f"A tarefa {src.formatted_number} já possui subtarefas próprias e não pode ser convertida em subtarefa."
                ),
                status_code=400,
            )
        src_status = normalize_dev_task_status(src.status) or src.status
        if src_status not in allowed_statuses:
            raise AppException(
                message=(
                    f"A tarefa {src.formatted_number} está em '{src.status}'. "
                    "Apenas tarefas em '1. Aberta' (draft/new) ou '2. Entrevista' (interview) podem ser consolidadas."
                ),
                status_code=400,
            )
        sources.append(src)

    source_project_ids = {s.project_id for s in sources if s.project_id is not None}
    if len(source_project_ids) > 1:
        raise AppException(
            message="Não é permitido consolidar tarefas de projetos diferentes.",
            status_code=400,
        )

    source_domains = {(s.domain_target or settings.default_domain).strip().lower() for s in sources}
    if len(source_domains) > 1:
        raise AppException(
            message=(
                "Não é permitido consolidar tarefas de domínios/projetos diferentes "
                f"({', '.join(sorted(source_domains))})."
            ),
            status_code=400,
        )

    inferred_project_id = next(iter(source_project_ids), None)
    inferred_domain = next(iter(source_domains))

    has_explicit_project = req.project_id is not None or bool(req.domain_target and req.domain_target.strip())
    if has_explicit_project:
        domain_explicit = bool(req.domain_target and req.domain_target.strip())
        target_pid = req.project_id if req.project_id is not None else (
            None if domain_explicit else inferred_project_id
        )
        target_domain = (req.domain_target or "").strip() if domain_explicit else (
            "" if req.project_id is not None else inferred_domain
        )
        explicit_pid, explicit_domain = await _resolve_project_and_domain(
            session=session,
            workspace_id=workspace_id,
            project_id=target_pid,
            domain_target=target_domain,
            domain_explicit=domain_explicit,
        )
        if (
            (inferred_project_id is not None and explicit_pid is not None and explicit_pid != inferred_project_id)
            or (inferred_project_id is not None and explicit_pid is None)
            or explicit_domain.strip().lower() != inferred_domain
        ):
            raise AppException(
                message="O projeto/domínio informado na consolidação diverge das tarefas de origem.",
                status_code=400,
            )
        resolved_project_id = explicit_pid or inferred_project_id
        resolved_domain = explicit_domain
    else:
        resolved_project_id, resolved_domain = await _resolve_project_and_domain(
            session=session,
            workspace_id=workspace_id,
            project_id=inferred_project_id,
            domain_target=inferred_domain,
            domain_explicit=bool(inferred_domain),
        )

    plan_md = req.plan_markdown.strip()
    target_files_clean = _clean_str_list(req.target_files)
    criteria_clean = _clean_str_list(req.acceptance_criteria)
    verify_cmd = req.verification_command.strip()

    if not _has_complete_plan_contract(plan_md, target_files_clean, criteria_clean, verify_cmd):
        raise AppException(
            message=(
                "Contrato incompleto para consolidar em '3. Plano': exija plan_markdown, "
                "target_files (ao menos 1), acceptance_criteria (ao menos 1) e verification_command."
            ),
            status_code=400,
        )

    max_num_stmt = select(func.coalesce(func.max(DevTask.task_number), 0)).where(
        DevTask.workspace_id == workspace_id
    )
    next_number = int((await session.execute(max_num_stmt)).scalar_one() or 0) + 1
    reserved_provisional = await _get_reserved_provisional_codes(workspace_id)
    master_code = await generate_unique_workspace_task_code(
        session,
        workspace_id,
        extra_reserved=reserved_provisional,
    )
    resolved_assistant_id = await _validate_optional_assistant_id(
        session,
        workspace_id,
        req.assistant_id,
    )

    source_codes_label = ", ".join(s.formatted_number for s in sources)
    instruction_text = (req.instruction or "").strip() or (
        f"Plano consolidado absorvendo as tarefas {source_codes_label}."
    )
    interview_sum = req.interview_summary.strip() if req.interview_summary and req.interview_summary.strip() else None
    exec_prompt = req.execution_prompt.strip() if req.execution_prompt and req.execution_prompt.strip() else None

    self_eval = evaluate_dev_task_readiness(
        title=req.title.strip(),
        instruction=instruction_text,
        interview_summary=interview_sum,
        plan_markdown=plan_md,
        target_files=target_files_clean,
        acceptance_criteria=criteria_clean,
        verification_command=verify_cmd,
        execution_prompt=exec_prompt,
    ).model_dump(mode="json")

    master = DevTask(
        workspace_id=workspace_id,
        project_id=resolved_project_id,
        assistant_id=resolved_assistant_id,
        parent_task_id=None,
        task_number=next_number,
        code=master_code,
        slice_name=(req.slice_name or "core").strip().lower(),
        title=req.title.strip(),
        description=instruction_text,
        interview_summary=interview_sum,
        plan_markdown=plan_md,
        execution_prompt=exec_prompt,
        self_evaluation=self_eval,
        domain_target=resolved_domain,
        task_type=req.task_type.value,
        priority=req.priority.value,
        status=DevTaskStatus.PLANNED.value,
        target_files=target_files_clean,
        acceptance_criteria=criteria_clean,
        verification_command=verify_cmd,
        git_branch=req.git_branch,
        assigned_agent=req.assigned_agent or "antigravity",
        created_by_id=created_by_id,
    )
    session.add(master)
    await session.flush()

    author_clean = (req.author or "").strip() or "agent"
    master_note = DevTaskNote(
        task_id=master.id,
        author=author_clean,
        note_type=DevTaskNoteType.DECISION.value,
        content=(
            f"Plano consolidado '3. Plano' criado para {master.formatted_number} "
            f"absorvendo {len(sources)} tarefa(s) como subtarefas: {source_codes_label}. "
            f"Aguardando comando 'executar {master.formatted_number}'."
        ),
    )
    session.add(master_note)

    now_utc = datetime.now(UTC)
    for src in sources:
        prev_status = normalize_dev_task_status(src.status) or src.status
        if prev_status == DevTaskStatus.DRAFT.value:
            session.add(
                DevTaskNote(
                    task_id=src.id,
                    author=author_clean,
                    note_type=DevTaskNoteType.DECISION.value,
                    content=(
                        f"Rascunho {src.formatted_number} confirmado pelo operador durante consolidação "
                        f"na Tarefa-Mãe {master.formatted_number}."
                    ),
                )
            )
        src.parent_task_id = master.id
        src.status = DevTaskStatus.PLANNED.value
        src.project_id = resolved_project_id
        src.domain_target = resolved_domain
        if not (src.verification_command or "").strip():
            src.verification_command = verify_cmd
        src.updated_at = now_utc
        session.add(
            DevTaskNote(
                task_id=src.id,
                author=author_clean,
                note_type=DevTaskNoteType.DECISION.value,
                content=(
                    f"Tarefa {src.formatted_number} consolidada como subtarefa da Tarefa-Mãe "
                    f"{master.formatted_number} ('{master.title}')."
                ),
            )
        )

    await session.flush()
    await session.refresh(master)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [master])
    return master


async def confirm_new_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    author: str = "Operador",
) -> DevTask:
    """Confirma uma proposta em '1. Aberta · Rascunho' (draft) para '1. Aberta' (new)."""
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    current_status = normalize_dev_task_status(task.status)
    if current_status != DevTaskStatus.DRAFT.value:
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} está em '{task.status}'. "
                "Apenas tarefas em '1. Aberta · Rascunho' (draft) podem ser confirmadas em '1. Aberta' (new)."
            ),
            status_code=400,
        )

    task.status = DevTaskStatus.NEW.value
    task.updated_at = datetime.now(UTC)
    note = DevTaskNote(
        task_id=task.id,
        author=(author or "").strip() or "Operador",
        note_type=DevTaskNoteType.DECISION.value,
        content=f"Rascunho {task.formatted_number} confirmado em '1. Aberta' ({DevTaskStatus.NEW.value}).",
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def start_interview_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    author: str = "agent",
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    current_status = normalize_dev_task_status(task.status)
    if current_status == DevTaskStatus.DRAFT.value:
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} ainda está em '1. Aberta · Rascunho' (draft). "
                "Confirme o rascunho em '1. Aberta' primeiro antes de iniciar '2. Entrevista'."
            ),
            status_code=400,
        )
    if current_status != DevTaskStatus.NEW.value:
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} está em '{task.status}'. "
                "Apenas tarefas confirmadas em '1. Aberta' (new) podem iniciar '2. Entrevista' por esta transição."
            ),
            status_code=400,
        )

    task.status = DevTaskStatus.INTERVIEW.value
    task.updated_at = datetime.now(UTC)
    note = DevTaskNote(
        task_id=task.id,
        author=author or "agent",
        note_type=DevTaskNoteType.DECISION.value,
        content=f"Tarefa {task.formatted_number} movida de '1. Aberta' para '2. Entrevista' ({DevTaskStatus.INTERVIEW.value}).",
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        await _notify_whatsapp(session, workspace_id, "interview", task)
    return task


async def reopen_interview_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskReopenInterview,
) -> DevTask:
    """Reabre '2. Entrevista' a partir de '3. Plano' preservando o plano existente."""
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    current_status = normalize_dev_task_status(task.status)
    if current_status != DevTaskStatus.PLANNED.value:
        raise AppException(
            message=(
                f"Apenas tarefas em '3. Plano' (planned) podem reabrir '2. Entrevista' "
                f"(status atual: '{task.status}')."
            ),
            status_code=400,
        )

    reason_clean = req.reason.strip()
    if len(reason_clean) < 2:
        raise AppException(
            message="Informe o motivo obrigatório para reabrir a entrevista.",
            status_code=400,
        )

    discard_queued_dispatch(task)
    task.status = DevTaskStatus.INTERVIEW.value
    task.terminal_session_id = None
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=(req.author or "").strip() or "Operador",
        note_type=DevTaskNoteType.DECISION.value,
        content=(
            f"Entrevista reaberta a partir de '3. Plano' para '2. Entrevista' "
            f"(plano preservado): {reason_clean}"
        ),
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def claim_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    agent_name: str,
    terminal_session_id: str | None = None,
    agent_conversation_id: str | None = None,
    agent_profile: str | None = None,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)

    is_express = task.execution_mode == DevTaskExecutionMode.EXPRESS.value
    if not is_express:
        if task.status == DevTaskStatus.DRAFT.value:
            raise AppException(
                message=(
                    f"A tarefa {task.formatted_number} ainda está em '1. Aberta · Rascunho' (draft). "
                    "Confirme em '1. Aberta', conclua '2. Entrevista' e feche o contrato em '3. Plano' antes de assumir a execução."
                ),
                status_code=400,
            )
        if task.status == DevTaskStatus.NEW.value:
            raise AppException(
                message=(
                    f"A tarefa {task.formatted_number} ainda está em '1. Aberta' (new). "
                    "Inicie '2. Entrevista' e feche o contrato em '3. Plano' antes de assumir a execução."
                ),
                status_code=400,
            )
        if task.status == DevTaskStatus.INTERVIEW.value:
            raise AppException(
                message=(
                    f"A tarefa {task.formatted_number} ainda está em '2. Entrevista' (interview). "
                    "Feche o contrato em '3. Plano' antes de assumir a execução."
                ),
                status_code=400,
            )

    is_same_agent_reclaim = task.status == DevTaskStatus.IN_PROGRESS.value and (
        (task.assigned_agent or "").strip().lower() == agent_name.strip().lower()
        or task.dispatch_status == "dispatched"
        or (terminal_session_id and task.terminal_session_id == terminal_session_id.strip())
        or (
            agent_profile
            and task.agent_profile
            and task.agent_profile.strip().lower() == agent_profile.strip().lower()
        )
    )
    allowed_claim_statuses = [
        DevTaskStatus.PLANNED.value,
        DevTaskStatus.BLOCKED.value,
        DevTaskStatus.FAILED.value,
        "todo",
    ]
    if is_express:
        allowed_claim_statuses.extend([DevTaskStatus.DRAFT.value, DevTaskStatus.NEW.value])
    if task.status not in allowed_claim_statuses and not is_same_agent_reclaim:
        raise AppException(
            message=(
                f"Não é possível assumir a tarefa {task.formatted_number} no status '{task.status}'. "
                "Ela precisa estar em '3. Plano' (planned), 'blocked' ou 'failed' (ou 'draft'/'new' na Via Expressa)."
            ),
            status_code=400,
        )

    resolved_sid = (terminal_session_id or "").strip() or None
    caller_profile: str | None = None
    if resolved_sid is None and task.parent_task_id is None:
        caller_sid, _, caller_profile = await resolve_caller_pty_session_details(workspace_id)
        resolved_sid = caller_sid

    if task.status != DevTaskStatus.IN_PROGRESS.value and task.dispatch_status in REMOTE_ACTIVE_STATUSES:
        # Outro agente assumiu: a tarefa deixa de pertencer à fila remota.
        task.dispatch_status = None
    task.assigned_agent = agent_name
    task.status = DevTaskStatus.IN_PROGRESS.value
    if resolved_sid:
        task.terminal_session_id = resolved_sid
    if agent_conversation_id is not None:
        task.agent_conversation_id = agent_conversation_id.strip() or None
    if agent_profile is not None:
        task.agent_profile = agent_profile.strip() or None
    elif (
        not task.agent_profile
        and caller_profile
        and caller_profile.strip().lower() in _VALID_AGENT_PROFILES
    ):
        task.agent_profile = caller_profile.strip().lower()
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=agent_name,
        note_type=DevTaskNoteType.PROGRESS.value,
        content=f"Tarefa {task.formatted_number} assumida pelo agente '{agent_name}' (4. Em Execução).",
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        await _notify_whatsapp(session, workspace_id, "in_progress", task)
    return task


async def escalate_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    reason: str,
    author: str = "antigravity",
) -> DevTask:
    """Promove uma Tarefa Expressa para Via Completa e a envia para '2. Entrevista'."""
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if task.execution_mode != DevTaskExecutionMode.EXPRESS.value:
        raise AppException(
            message=f"A tarefa {task.formatted_number} já está em Via Completa (full).",
            status_code=400,
        )
    if task.status in (DevTaskStatus.COMPLETED.value, DevTaskStatus.CANCELLED.value):
        raise AppException(
            message=f"Não é possível promover a tarefa {task.formatted_number} no status '{task.status}'.",
            status_code=400,
        )

    reason_clean = reason.strip()
    if len(reason_clean) < 2:
        raise AppException(message="Informe o motivo da promoção para Via Completa.", status_code=400)

    task.execution_mode = DevTaskExecutionMode.FULL.value
    task.status = DevTaskStatus.INTERVIEW.value
    task.updated_at = datetime.now(UTC)

    session.add(
        DevTaskNote(
            task_id=task.id,
            author=author or "antigravity",
            note_type=DevTaskNoteType.DECISION.value,
            content=f"Promovida de Via Expressa para Via Completa (2. Entrevista): {reason_clean}",
        )
    )
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def add_dev_task_note(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskNoteCreate,
) -> DevTaskNote:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    note = DevTaskNote(
        task_id=task.id,
        author=req.author,
        note_type=req.note_type.value,
        content=req.content,
    )
    session.add(note)
    await session.flush()
    await session.refresh(note)
    if task.parent_task_id is None:
        await _notify_whatsapp(
            session,
            workspace_id,
            "note",
            task,
            extra={"note_type": note.note_type, "author": note.author, "content": note.content},
        )
    return note


def _require_human_operator(action: str) -> None:
    """Homologar é decisão de uma pessoa: recusa requisições autenticadas por chave de API."""
    if get_current_api_key() is not None:
        raise ForbiddenException(message=f"Chaves de API não podem {action}. Esta decisão é de uma pessoa.")


async def _run_strict_verification(
    session: AsyncSession,
    task: DevTask,
    execute_verification: bool,
    preverified_output: str | None = None,
) -> None:
    if not task.verification_command or not task.verification_command.strip():
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} não possui verification_command configurado. "
                "Defina o guardrail antes de entregar."
            ),
            status_code=400,
        )

    if get_current_api_key() is not None:
        # O agente trabalha em outro ambiente: nunca executa o comando da tarefa neste servidor.
        reported = (preverified_output or "").strip()
        if reported:
            task.verification_output = reported
        session.add(
            DevTaskNote(
                task_id=task.id,
                author="System/Guardrail",
                note_type=DevTaskNoteType.VERIFICATION.value,
                content=(
                    "Verificação não executada neste servidor (entrega por chave de API). "
                    + (f"Resultado informado pelo agente:\n{reported[:500]}" if reported else "Nenhum resultado informado.")
                ),
            )
        )
        return

    if not execute_verification:
        if preverified_output:
            task.verification_output = preverified_output
        return

    try:
        proc = await asyncio.create_subprocess_shell(
            task.verification_command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await proc.communicate()
        output_text = stdout.decode("utf-8", errors="replace")
    except Exception as exc:
        output_text = f"Erro ao invocar subprocesso de verificação: {exc}"
        task.verification_output = output_text
        note = DevTaskNote(
            task_id=task.id,
            author="System/Guardrail",
            note_type=DevTaskNoteType.VERIFICATION.value,
            content=output_text,
        )
        session.add(note)
        await session.flush()
        raise AppException(
            message=f"Falha na invocação da verificação: {exc}",
            status_code=400,
        ) from exc

    task.verification_output = output_text

    if proc.returncode != 0:
        note = DevTaskNote(
            task_id=task.id,
            author="System/Guardrail",
            note_type=DevTaskNoteType.VERIFICATION.value,
            content=f"Verificação estrita FALHOU (código {proc.returncode}):\n{output_text[:1000]}",
        )
        session.add(note)
        await session.flush()
        raise AppException(
            message=(
                f"A verificação estrita falhou com código de retorno {proc.returncode}. "
                "A tarefa não pode ser entregue sem aprovação dos testes/guardrails."
            ),
            status_code=400,
            details={"exit_code": proc.returncode, "output_preview": output_text[:500]},
        )

    note_success = DevTaskNote(
        task_id=task.id,
        author="System/Guardrail",
        note_type=DevTaskNoteType.VERIFICATION.value,
        content=f"Verificação estrita APROVADA (código 0):\n{output_text[:500]}",
    )
    session.add(note_success)


async def submit_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskSubmit,
    *,
    require_commit_sha: bool = True,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)

    if task.status == DevTaskStatus.DRAFT.value:
        raise AppException(
            message="Não é possível entregar uma tarefa ainda em '1. Aberta · Rascunho'.",
            status_code=400,
        )
    if task.status == DevTaskStatus.NEW.value:
        raise AppException(
            message="Não é possível entregar uma tarefa ainda em '1. Aberta'.",
            status_code=400,
        )
    if task.status == DevTaskStatus.INTERVIEW.value:
        raise AppException(
            message="Não é possível entregar uma tarefa ainda em '2. Entrevista'.",
            status_code=400,
        )
    if task.status in (DevTaskStatus.COMPLETED.value, DevTaskStatus.CANCELLED.value):
        raise AppException(
            message=f"A tarefa {task.formatted_number} já está em '{task.status}'.",
            status_code=400,
        )

    await _run_strict_verification(
        session,
        task,
        execute_verification=req.execute_verification,
        preverified_output=req.verification_output,
    )

    summary_text = (req.delivery_summary or req.summary or "").strip()
    commit_sha = (req.dev_commit_sha or "").strip() or None
    author = task.assigned_agent or "Agent"

    if task.parent_task_id is not None:
        task.delivery_summary = summary_text
        if commit_sha:
            task.dev_commit_sha = commit_sha
        task.status = DevTaskStatus.COMPLETED.value
        task.updated_at = datetime.now(UTC)

        note_done = DevTaskNote(
            task_id=task.id,
            author=author,
            note_type=DevTaskNoteType.DECISION.value,
            content=f"Subtarefa concluída pelo subagente: {summary_text}",
        )
        parent_note = DevTaskNote(
            task_id=task.parent_task_id,
            author=author,
            note_type=DevTaskNoteType.PROGRESS.value,
            content=f"Subtarefa {task.formatted_number} concluída ({summary_text}).",
        )
        session.add(note_done)
        session.add(parent_note)
    else:
        pending_stmt = (
            select(DevTask)
            .where(
                DevTask.workspace_id == workspace_id,
                DevTask.parent_task_id == task.id,
                DevTask.status != DevTaskStatus.COMPLETED.value,
            )
            .order_by(DevTask.task_number.asc())
        )
        pending_res = await session.execute(pending_stmt)
        pending_subtasks = pending_res.scalars().all()
        if pending_subtasks:
            codes = ", ".join(s.formatted_number for s in pending_subtasks)
            raise AppException(
                message=(
                    f"Não é possível enviar {task.formatted_number} para '5. Homologação' "
                    f"enquanto houver subtarefas não concluídas: {codes}."
                ),
                status_code=400,
                details={"pending_subtasks": [s.formatted_number for s in pending_subtasks]},
            )

        if require_commit_sha and not commit_sha:
            raise AppException(
                message=(
                    f"Informe o dev_commit_sha (--commit <sha>) ao enviar a Tarefa-Mãe "
                    f"{task.formatted_number} para '5. Homologação'."
                ),
                status_code=400,
            )

        task.delivery_summary = summary_text
        task.dev_commit_sha = commit_sha or task.dev_commit_sha
        task.status = DevTaskStatus.REVIEW.value
        if task.dispatch_status in REMOTE_ACTIVE_STATUSES:
            task.dispatch_status = None
            task.dispatch_error = None
        task.updated_at = datetime.now(UTC)

        commit_label = f" (commit `{task.dev_commit_sha}`)" if task.dev_commit_sha else ""
        note_review = DevTaskNote(
            task_id=task.id,
            author=author,
            note_type=DevTaskNoteType.DECISION.value,
            content=f"Entrega enviada para '5. Homologação'{commit_label}: {summary_text}",
        )
        session.add(note_review)

    await session.flush()
    await _safe_audit_event(
        action="dev_task.submitted",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_email=author,
    )
    if task.parent_task_id is None:
        freed_profile = _resolve_agent_profile_for_resume(
            None,
            task.agent_profile,
            task.assigned_agent,
        )
        try:
            await dispatch_next_queued_dev_task(session, workspace_id, freed_profile)
        except Exception as exc:
            logger.warning("Falha não bloqueante ao avançar fila após submit %s: %s", task.code, exc)
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        await _notify_whatsapp(session, workspace_id, "review", task)
    return task


async def complete_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    summary: str,
    execute_verification: bool = True,
    dev_commit_sha: str | None = None,
    verification_output: str | None = None,
) -> DevTask:
    """Alias compatível: fecha subtarefas em `completed` e move Tarefa-Mãe para `review`."""
    req = DevTaskSubmit(
        summary=summary,
        delivery_summary=summary,
        dev_commit_sha=dev_commit_sha,
        execute_verification=execute_verification,
        verification_output=verification_output,
    )
    return await submit_dev_task(
        session=session,
        workspace_id=workspace_id,
        task_id=task_id,
        req=req,
        require_commit_sha=False,
    )


async def approve_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskApprove,
) -> DevTask:
    _require_human_operator("aprovar tarefas")
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if task.status != DevTaskStatus.REVIEW.value:
        raise AppException(
            message=(
                f"Apenas tarefas em '5. Homologação' (review) podem ser concluídas pelo operador "
                f"(status atual: '{task.status}')."
            ),
            status_code=400,
        )

    task.status = DevTaskStatus.COMPLETED.value
    if req.prod_version and req.prod_version.strip():
        task.prod_version = req.prod_version.strip()
    task.updated_at = datetime.now(UTC)

    version_suffix = f" na versão {task.prod_version}" if task.prod_version else ""
    note_text = f"Homologação aprovada e tarefa concluída{version_suffix}."
    if req.note and req.note.strip():
        note_text += f" {req.note.strip()}"

    note = DevTaskNote(
        task_id=task.id,
        author=req.author or "Operador",
        note_type=DevTaskNoteType.HOMOLOGATION.value,
        content=note_text,
    )
    session.add(note)
    await session.flush()
    from src.slices.dev_tasks.solicitations_service import sync_solicitations_on_task_completed

    await sync_solicitations_on_task_completed(
        session=session,
        workspace_id=workspace_id,
        task=task,
        actor_name=req.author or "Operador",
    )
    await _safe_audit_event(
        action="dev_task.approved",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_email=req.author or "Operador",
    )
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        await _notify_whatsapp(session, workspace_id, "completed", task)
    return task


async def return_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskReturn,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if task.status != DevTaskStatus.REVIEW.value:
        raise AppException(
            message=(
                f"Apenas tarefas em '5. Homologação' (review) podem ser devolvidas para '3. Plano' "
                f"(status atual: '{task.status}')."
            ),
            status_code=400,
        )

    reason_clean = req.reason.strip()
    if len(reason_clean) < 2:
        raise AppException(
            message="Informe o motivo da devolução para o agente.",
            status_code=400,
        )

    task.status = DevTaskStatus.PLANNED.value
    task.terminal_session_id = None
    task.dispatch_status = None
    task.dispatched_at = None
    task.dispatch_error = None
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=req.author or "Operador",
        note_type=DevTaskNoteType.HOMOLOGATION.value,
        content=f"Devolvida da homologação para '3. Plano': {reason_clean}",
    )
    session.add(note)
    await session.flush()
    await _safe_audit_event(
        action="dev_task.returned",
        resource_id=str(task.id),
        workspace_id=workspace_id,
        user_email=req.author or "Operador",
    )
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def promote_release_tasks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskPromoteRelease,
) -> list[DevTask]:
    _require_human_operator("concluir tarefas de uma versão")
    domain = (req.domain_target or settings.default_domain).strip()
    version = req.prod_version.strip()
    shas = [s.strip().lower() for s in (req.commit_shas or []) if s.strip()]

    stmt = (
        select(DevTask)
        .where(
            DevTask.workspace_id == workspace_id,
            DevTask.parent_task_id.is_(None),
            DevTask.status == DevTaskStatus.REVIEW.value,
            DevTask.domain_target == domain,
        )
        .order_by(DevTask.task_number.asc())
    )
    res = await session.execute(stmt)
    candidates = res.scalars().all()

    promoted: list[DevTask] = []
    for task in candidates:
        if shas:
            task_sha = (task.dev_commit_sha or "").strip().lower()
            if not task_sha or not any(
                s.startswith(task_sha) or task_sha.startswith(s) for s in shas
            ):
                continue

        task.status = DevTaskStatus.COMPLETED.value
        task.prod_version = version
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id,
                author=req.author or "atualizar-producao",
                note_type=DevTaskNoteType.HOMOLOGATION.value,
                content=f"Promovida automaticamente para produção na release {version} ({domain}).",
            )
        )
        promoted.append(task)

    await session.flush()
    from src.slices.dev_tasks.solicitations_service import sync_solicitations_on_task_completed

    for t in promoted:
        await sync_solicitations_on_task_completed(
            session=session,
            workspace_id=workspace_id,
            task=t,
            actor_name=req.author or "atualizar-producao",
        )
        await session.refresh(t)
    await hydrate_dev_tasks_subtasks(session, workspace_id, promoted)
    for t in promoted:
        await _notify_whatsapp(session, workspace_id, "promoted", t, extra={"prod_version": version})
    return promoted


async def fail_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    reason: str,
    is_blocked: bool = False,
    blocker_details: str | None = None,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    was_in_progress = task.status == DevTaskStatus.IN_PROGRESS.value
    new_status = DevTaskStatus.BLOCKED.value if is_blocked else DevTaskStatus.FAILED.value
    task.status = new_status
    if is_blocked:
        task.dispatch_status = "blocked"
        task.dispatch_error = reason
    elif task.dispatch_status in REMOTE_ACTIVE_STATUSES:
        task.dispatch_status = None

    author = task.assigned_agent or "Agent"
    note_type = DevTaskNoteType.BLOCKER.value if is_blocked else DevTaskNoteType.DECISION.value
    content = f"{'Impedimento reportado' if is_blocked else 'Falha técnica'}: {reason}"
    if blocker_details:
        content += f"\nDetalhes adicionais: {blocker_details}"

    note = DevTaskNote(
        task_id=task.id,
        author=author,
        note_type=note_type,
        content=content,
    )
    session.add(note)
    await session.flush()
    try:
        from src.slices.carroz.service import sync_external_source_from_dev_task_terminal_state

        await sync_external_source_from_dev_task_terminal_state(
            session,
            task.id,
            new_task_status=new_status,
            reason=reason,
        )
    except ImportError:
        pass
    if was_in_progress and task.parent_task_id is None:
        freed_profile = _resolve_agent_profile_for_resume(
            None,
            task.agent_profile,
            task.assigned_agent,
        )
        try:
            await dispatch_next_queued_dev_task(session, workspace_id, freed_profile)
        except Exception as exc:
            logger.warning("Falha não bloqueante ao avançar fila após fail %s: %s", task.code, exc)
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    if task.parent_task_id is None:
        ev = "blocked" if is_blocked else "failed"
        await _notify_whatsapp(session, workspace_id, ev, task, extra={"reason": reason})
    return task


async def ensure_default_workspace(session: AsyncSession) -> uuid.UUID:
    """Descobre o primeiro workspace ativo ou inicializa um workspace de desenvolvimento padrão."""
    stmt = select(Workspace).order_by(Workspace.created_at.asc())
    result = await session.execute(stmt)
    ws = result.scalars().first()
    if ws:
        return ws.id

    user_stmt = select(User).order_by(User.created_at.asc())
    user_result = await session.execute(user_stmt)
    user = user_result.scalars().first()
    if not user:
        user = User(
            email="dev@softforge.com",
            full_name="SoftForge Developer",
            hashed_password=get_password_hash("Password123!"),
            is_active=True,
            is_superuser=True,
        )
        session.add(user)
        await session.flush()

    new_ws = Workspace(
        name="Dev Workspace",
        slug=f"dev-workspace-{uuid.uuid4().hex[:6]}",
        owner_id=user.id,
    )
    session.add(new_ws)
    await session.flush()

    member = WorkspaceMember(
        workspace_id=new_ws.id,
        user_id=user.id,
        role=WorkspaceRole.OWNER,
    )
    session.add(member)
    await session.flush()

    return new_ws.id


_AGENT_PROFILE_TO_ASSIGNED_AGENT: dict[str, str] = {
    "agy": "antigravity",
    "claude": "claude",
    "codex": "codex",
    "opencode": "opencode",
    "hermes": "hermes",
}

_AGENT_PROFILE_TO_STEP_TRACKER: dict[str, str] = {
    "agy": "update_steps",
    "claude": "TodoWrite (ou TaskCreate/TaskUpdate)",
    "codex": "update_plan",
    "opencode": "todowrite",
    "hermes": "todo",
}


def _is_safe_dev_directory(
    raw: str,
    *,
    blocked_prod_path: str | None = None,
    allowed_project_dev_path: str | None = None,
) -> str | None:
    cleaned = (raw or "").strip()
    if not cleaned or any(ch in cleaned for ch in ("\x00", "\n", "\r")):
        return None
    raw_path = Path(cleaned)
    if not raw_path.is_absolute() or ".." in raw_path.parts:
        return None

    norm = posixpath.normpath(cleaned)
    if blocked_prod_path and norm == posixpath.normpath(blocked_prod_path):
        return None

    parts = Path(norm).parts
    if len(parts) >= 3 and parts[1] == "var" and parts[2] == "www":
        if len(parts) != 4:
            return None
        dir_name = Path(norm).name
        min_len = 5 if dir_name.startswith(("dev2-", "dev2.")) else 4
        if not dir_name.startswith(("dev-", "dev.", "dev2-", "dev2.")) or len(dir_name) <= min_len:
            return None
        return norm

    if allowed_project_dev_path and norm == posixpath.normpath(allowed_project_dev_path):
        return norm

    return None


def resolve_dev_cwd_for_task(
    domain_target: str,
    requested_cwd: str | None = None,
    *,
    project_dev_path: str | None = None,
    project_prod_path: str | None = None,
    edits_code: bool = True,
) -> str:
    """Resolve e valida o diretório DEV bloqueando caminhos de produção.

    Sem `dev_path` no projeto, este servidor não tem onde programar: tarefa de código é
    recusada. Entrevista e tarefa operacional não editam código e recebem "", que faz a
    ponte PTY escolher uma pasta autorizada, nunca a de produção.
    """

    safe_proj_dev = (
        _is_safe_dev_directory(
            project_dev_path,
            blocked_prod_path=project_prod_path,
            allowed_project_dev_path=project_dev_path,
        )
        if project_dev_path and project_dev_path.strip()
        else None
    )

    raw = (requested_cwd or "").strip()
    if not raw:
        if safe_proj_dev or not edits_code:
            return safe_proj_dev or ""
        clean_domain = (domain_target or "").strip() or settings.default_domain
        raise AppException(
            message=(
                f"O projeto de {clean_domain} não tem pasta de desenvolvimento neste servidor. "
                "Programe fora dele e envie um pull request para a branch master."
            ),
            status_code=400,
        )

    raw_path = Path(raw)
    if not raw_path.is_absolute() or ".." in raw_path.parts:
        raise AppException(
            message=f"Diretório DEV inválido: '{raw}'. Informe um caminho absoluto sem '..'.",
            status_code=400,
        )

    validated = _is_safe_dev_directory(
        raw,
        blocked_prod_path=project_prod_path,
        allowed_project_dev_path=safe_proj_dev,
    )
    if not validated:
        raise AppException(
            message=(
                f"Execução permitida apenas em diretórios DEV (/var/www/dev-* ou dev_path do projeto). "
                f"Caminho rejeitado: '{posixpath.normpath(raw)}'."
            ),
            status_code=400,
        )
    return validated


def _truncate_step_label(text: str, max_len: int = 88) -> str:
    """Normaliza espaços/prefixos de lista e limita o rótulo curto de uma etapa no terminal."""
    cleaned = " ".join(str(text or "").split())
    cleaned = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max_len - 3].rstrip()}..."


def _is_softforge_project_context(
    *,
    project_kind: str | None,
    project_slug: str | None,
    project_dev_path: str | None,
    cwd: str,
) -> bool:
    """Classifica se a tarefa pertence a um projeto SoftForge (Dev-First) ou infra/externo."""
    kind_norm = (project_kind or "").strip().lower()
    if kind_norm in {"infra", "library"}:
        return False

    slug_norm = (project_slug or "").strip().lower()
    if slug_norm == "softforge":
        return True

    candidate_path = (project_dev_path or cwd or "").strip()
    is_dev_www = False
    if candidate_path:
        norm = posixpath.normpath(candidate_path)
        parts = Path(norm).parts
        is_dev_www = (
            len(parts) == 4
            and parts[1] == "var"
            and parts[2] == "www"
            and Path(norm).name.startswith(("dev-", "dev.", "dev2-", "dev2."))
            and len(Path(norm).name) > (5 if Path(norm).name.startswith(("dev2-", "dev2.")) else 4)
        )
    if is_dev_www and kind_norm in {"", "product", "project"}:
        return True
    if not kind_norm and not slug_norm and not project_dev_path:
        return is_dev_www
    return False


def _build_suggested_execution_steps(
    task: DevTask,
    *,
    is_softforge: bool = True,
    is_operational: bool = False,
) -> list[str]:
    """Deriva de 3 a 7 etapas curtas em PT-BR a partir de subtarefas ou critérios da tarefa."""
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()
    if is_operational:
        tail_steps = ["Reconciliar estoque e encerrar via reconcile_carroz_external_source"]
        empty_steps = [
            "Inspecionar vitrine externa ou conteúdo assistido",
            "Persistir dados da loja e veículos via MCP Carroz",
        ]
        single_prefix = "Inspecionar vitrine externa ou conteúdo assistido"
    else:
        if is_softforge:
            verify_step = "Validar testes e guardrails (sf audit-design e verify.py)"
            submit_step = f"Commitar em dev ({code}) e entregar em 5. Homologação via dev_tasks.py submit {code}"
        else:
            verify_step = "Executar verification_command definido no contrato"
            submit_step = f"Commitar ({code}) na branch do repositório e entregar via MCP submit_dev_task"
        tail_steps = [verify_step, submit_step]
        empty_steps = [
            "Inspecionar código e arquivos-alvo do plano",
            "Implementar escopo planejado nos arquivos-alvo",
        ]
        single_prefix = "Inspecionar código e arquivos-alvo do plano"

        subtasks = list(getattr(task, "subtasks", None) or [])
        if subtasks:
            sub_steps: list[str] = []
            for sub in subtasks[:5]:
                sub_code = (getattr(sub, "code", None) or getattr(sub, "formatted_number", None) or "").strip().upper()
                sub_title = _truncate_step_label(getattr(sub, "title", "") or "", max_len=72)
                if sub_code and sub_title:
                    sub_steps.append(f"{sub_code}: {sub_title}")
                elif sub_title:
                    sub_steps.append(sub_title)
                elif sub_code:
                    sub_steps.append(f"Executar subtarefa {sub_code}")
            if sub_steps:
                return [*sub_steps, *tail_steps]

    criteria: list[str] = []
    seen: set[str] = set()
    for raw_item in getattr(task, "acceptance_criteria", None) or []:
        label = _truncate_step_label(str(raw_item), max_len=82)
        if not label:
            continue
        key = label.lower()
        if key in seen:
            continue
        seen.add(key)
        criteria.append(label)

    if len(criteria) == 0:
        core_steps = empty_steps
    elif len(criteria) == 1:
        core_steps = [single_prefix, criteria[0]]
    else:
        core_steps = criteria[:5]

    return [*core_steps, *tail_steps]


def build_execution_bootstrap_prompt(
    task: DevTask,
    *,
    agent_profile: str,
    cwd: str,
    extra_instruction: str | None = None,
    project_kind: str | None = None,
    project_slug: str | None = None,
    project_dev_path: str | None = None,
    project_prod_path: str | None = None,
    project_obsidian_path: str | None = None,
) -> str:
    """Gera prompt enxuto de bootstrap para os CLIs agênticos no Momento 2."""
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()
    domain_clean = re.sub(r"^dev2?[-.]", "", (task.domain_target or settings.default_domain).strip())

    resolved_kind = project_kind if project_kind is not None else getattr(task, "project_kind", None)
    resolved_slug = project_slug if project_slug is not None else getattr(task, "project_slug", None)
    resolved_dev_path = (
        project_dev_path if project_dev_path is not None else getattr(task, "project_dev_path", None)
    )
    resolved_prod_path = (
        project_prod_path if project_prod_path is not None else getattr(task, "project_prod_path", None)
    )
    resolved_obsidian_path = (
        project_obsidian_path
        if project_obsidian_path is not None
        else getattr(task, "project_obsidian_path", None)
    )

    is_softforge = _is_softforge_project_context(
        project_kind=resolved_kind,
        project_slug=resolved_slug,
        project_dev_path=resolved_dev_path,
        cwd=cwd,
    )

    homologation_note: str | None = None
    notes_list = list(getattr(task, "notes", None) or [])
    for note in reversed(notes_list):
        if getattr(note, "note_type", None) == DevTaskNoteType.HOMOLOGATION.value and getattr(
            note, "content", ""
        ).strip():
            homologation_note = note.content.strip()
            break

    is_operational = _is_operational_carroz_task(task)
    tracker_tool = _AGENT_PROFILE_TO_STEP_TRACKER.get(agent_profile, "rastreador nativo de tarefas")
    suggested_steps = _build_suggested_execution_steps(
        task,
        is_softforge=is_softforge,
        is_operational=is_operational,
    )

    if is_operational:
        lines = [
            f"Execute a tarefa operacional {code} — {task.title}",
            f"Slice: {task.slice_name} | Agente: {agent_profile} | Modo: Operacional MCP (somente leitura do repositório)",
            (
                "Estado: tarefa assumida em '4. Em Execução' (in_progress) sem marcador de escrita do "
                "safety-gate (edição de código no repositório permanece bloqueada)."
            ),
            "",
            "Roteiro operacional obrigatório (MCP Carroz):",
            "1. Siga estritamente as instruções do 'Prompt de Execução Curado' abaixo usando as tools MCP do Carroz (`upsert_carroz_external_source`, `upsert_carroz_external_vehicle`, `reconcile_carroz_external_source`).",
            "2. NUNCA edite arquivos do repositório, NÃO execute `sf audit-design` ou `verify.py`, NÃO faça `git commit` e NÃO chame `submit_dev_task`.",
            f"3. Encerre a tarefa chamando `reconcile_carroz_external_source(...)` (ou `fail_dev_task(task_id=\"{code}\", is_blocked=true, reason=\"<motivo>\")` em caso de erro inesperado antes da reconciliação).",
        ]
    elif is_softforge:
        lines = [
            f"Execute a tarefa SoftForge {code} — {task.title}",
            f"Slice: {task.slice_name} | Agente: {agent_profile} | Diretório DEV: {cwd} | Domínio: {domain_clean}",
            (
                f"Estado: tarefa já assumida em '4. Em Execução' (in_progress) com marcador ativo do safety-gate "
                f"(/run/user/1001/softforge-active-tasks/{code}.json)."
            ),
            "",
            "Roteiro determinístico obrigatório (Momento 2 — Dev-First):",
            f"1. Leia o contrato completo atualizado via: python3 tools/scripts/dev_tasks.py get {code} (ou MCP get_dev_task).",
            f"2. Implemente estritamente em DEV ({cwd}) cobrindo target_files e acceptance_criteria.",
            "3. Execute verification_command + guardrails (./tools/sf-cli/target/release/sf audit-design e python3 tools/scripts/verify.py) até exit 0.",
            f"4. Faça commit na branch dev contendo ({code}) na mensagem (nunca edite produção nem incremente versão).",
            (
                f"5. Ao concluir com 100% dos checks verdes, entregue para '5. Homologação' (review) via: "
                f'python3 tools/scripts/dev_tasks.py submit {code} --commit HEAD --summary "<resumo>" '
                f'(ou, em caso de impedimento real, python3 tools/scripts/dev_tasks.py fail {code} --blocked --reason "<motivo>"). '
                "Nunca pule direto para '6. Concluída'."
            ),
        ]
    else:
        proj_label = resolved_slug or domain_clean
        kind_label = (resolved_kind or "externo").strip()
        verify_cmd = (getattr(task, "verification_command", None) or "").strip() or "conforme contrato"
        meta_parts = [
            f"Projeto: {proj_label} ({kind_label})",
            f"Agente: {agent_profile}",
            f"Diretório: {cwd}",
        ]
        if resolved_prod_path:
            meta_parts.append(f"Produção protegida: {resolved_prod_path}")
        if resolved_obsidian_path:
            meta_parts.append(f"Obsidian: {resolved_obsidian_path}")
        lines = [
            f"Execute a tarefa {code} — {task.title}",
            " | ".join(meta_parts),
            (
                f"Estado: tarefa já assumida em '4. Em Execução' (in_progress) no controlador DevTasks "
                f"(marcador ativo {code}.json)."
            ),
            "",
            "Roteiro determinístico obrigatório (Projeto Infra/Externo via MCP softforge):",
            f'1. Leia o contrato completo atualizado via MCP `get_dev_task(task_id="{code}")` (e registre avanços via `log_dev_task_progress`).',
            f"2. Implemente em `{cwd}` seguindo o `AGENTS.md` e a branch/regras próprias deste repositório, cobrindo `target_files` e `acceptance_criteria`.",
            f"3. Execute exclusivamente o comando de verificação do contrato (`{verify_cmd}`) até obter exit 0.",
            f"4. Faça commit na branch ativa do repositório contendo `({code})` na mensagem.",
            (
                f'5. Ao concluir com 100% dos checks verdes, entregue para \'5. Homologação\' (`review`) via MCP '
                f'`submit_dev_task(task_id="{code}", dev_commit_sha="<SHA>", delivery_summary="<resumo>")` '
                f'(ou `fail_dev_task(task_id="{code}", is_blocked=true, reason="<motivo>")` em caso de impedimento real). '
                "Nunca pule direto para '6. Concluída'."
            ),
        ]

    lines.extend(
        [
            "",
            f"Acompanhamento visual de etapas no terminal (tool nativa: {tracker_tool}):",
            (
                f"- Ao iniciar, registre as etapas abaixo usando `{tracker_tool}`, mantendo apenas "
                "1 etapa `in_progress` por vez e atualizando a cada marco concluído."
            ),
            (
                "- Fallback silencioso: se a tool nativa não estiver exposta nesta sessão/modo, "
                "execute normalmente sem reclamar nem poluir o terminal com checklists textuais repetidos."
            ),
            *[f"  {idx}. {step}" for idx, step in enumerate(suggested_steps, start=1)],
        ]
    )

    if homologation_note:
        lines.extend(
            [
                "",
                f"ATENÇÃO — Nota recente de devolução da Homologação (priorize este ajuste): {homologation_note}",
            ]
        )

    curated_exec = (getattr(task, "execution_prompt", None) or "").strip()
    if curated_exec:
        lines.extend(["", f"Prompt de Execução Curado:\n{curated_exec}"])

    extra = (extra_instruction or "").strip()
    if extra:
        lines.extend(["", f"Observação adicional do operador:\n{extra}"])

    return "\n".join(lines)


def _resolve_agent_profile_for_resume(
    requested: AgentExecutorProfile | None,
    saved_profile: str | None,
    assigned_agent: str | None,
) -> AgentExecutorProfile:
    valid: dict[str, AgentExecutorProfile] = {
        "agy": "agy",
        "antigravity": "agy",
        "claude": "claude",
        "claude-code": "claude",
        "codex": "codex",
        "opencode": "opencode",
        "hermes": "hermes",
    }
    for cand in (requested, saved_profile, assigned_agent):
        norm = (cand or "").strip().lower()
        if norm in valid:
            return valid[norm]
    return "agy"


def _build_resume_incremental_prompt(
    task: DevTask,
    *,
    agent_profile: str,
    cwd: str,
    extra_instruction: str | None = None,
) -> str:
    """Gera prompt enxuto e incremental ao retomar uma conversa TUI existente da DevTask."""
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()
    normalized_status = normalize_dev_task_status(task.status) or task.status
    is_operational = _is_operational_carroz_task(task)
    lines = [
        f"Retomando conversa da tarefa {code} — {task.title}",
        f"Agente: {agent_profile} | Diretório: {cwd or 'padrão do servidor'} | Estágio atual: {normalized_status}",
    ]
    if normalized_status == DevTaskStatus.IN_PROGRESS.value:
        if is_operational:
            lines.append(
                "Modo Operacional MCP (somente leitura do repositório, sem marcador de escrita do safety-gate). "
                "Continue a captação via tools MCP do Carroz até encerrar em `reconcile_carroz_external_source`."
            )
        else:
            lines.append(
                f"Marcador ativo do safety-gate preservado ({code}.json). Continue a execução de onde parou até concluir e entregar via submit."
            )

    notes_list = list(getattr(task, "notes", None) or [])
    for note in reversed(notes_list):
        if getattr(note, "note_type", None) == DevTaskNoteType.HOMOLOGATION.value and getattr(
            note, "content", ""
        ).strip():
            lines.extend(
                [
                    "",
                    f"ATENÇÃO — Nota recente de devolução da Homologação (priorize este ajuste): {note.content.strip()}",
                ]
            )
            break

    if normalized_status == DevTaskStatus.INTERVIEW.value:
        for note in reversed(notes_list):
            content_str = (getattr(note, "content", "") or "").strip()
            if getattr(note, "note_type", None) == DevTaskNoteType.DECISION.value and "Entrevista reaberta" in content_str:
                lines.extend(["", f"Contexto de reabertura da entrevista: {content_str}"])
                break

    extra = (extra_instruction or "").strip()
    if extra:
        lines.extend(["", f"Observação adicional do operador:\n{extra}"])

    return "\n".join(lines)


async def execute_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskExecuteRequest,
    *,
    user_id: uuid.UUID,
    user_email: str,
    dispatch_source: str = "UI (/ia/tarefas)",
    logged_in_operator: bool = False,
    can_use_terminal: bool = True,
) -> DevTaskExecuteResponse:
    """Dispara sessão PTY limpa ou retomada para a tarefa, gravando marcador safety-gate e assumindo '4. Em Execução'."""
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    normalized_status = normalize_dev_task_status(task.status) or task.status

    eligible_statuses = {
        DevTaskStatus.PLANNED.value,
        DevTaskStatus.BLOCKED.value,
        DevTaskStatus.FAILED.value,
    }
    if normalized_status not in eligible_statuses:
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} está no estágio '{task.status}' e não pode ser disparada. "
                "Apenas tarefas em '3. Plano' (planned), 'blocked' ou 'failed' podem iniciar execução."
            ),
            status_code=400,
        )

    is_operational = _is_operational_carroz_task(task)
    if not _has_complete_plan_contract(
        task.plan_markdown,
        task.target_files,
        task.acceptance_criteria,
        task.verification_command,
        allow_empty_target_files=is_operational,
    ):
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} está com o contrato de '3. Plano' incompleto "
                "(plan_markdown, target_files, acceptance_criteria e verification_command são obrigatórios)."
            ),
            status_code=400,
        )

    project_kind: str | None = None
    project_slug: str | None = None
    project_dev_path: str | None = None
    project_prod_path: str | None = None
    project_obsidian_path: str | None = None
    project_execution_host: str | None = None
    if task.project_id is not None:
        try:
            from src.slices.projects.models import Project

            proj_row = (
                await session.execute(
                    select(
                        Project.kind,
                        Project.slug,
                        Project.dev_path,
                        Project.prod_path,
                        Project.obsidian_path,
                        Project.execution_host,
                    ).where(
                        Project.workspace_id == workspace_id,
                        Project.id == task.project_id,
                    )
                )
            ).first()
            if proj_row:
                (
                    project_kind,
                    project_slug,
                    project_dev_path,
                    project_prod_path,
                    project_obsidian_path,
                    project_execution_host,
                ) = proj_row
        except ImportError:
            pass

    if project_execution_host and not is_operational:
        await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
        await enqueue_remote_execution(
            session,
            task,
            host=project_execution_host,
            agent_profile=req.agent_profile,
            actor=user_email or "Operador",
            logged_in_operator=logged_in_operator,
            extra_instruction=req.extra_instruction,
            timeout_minutes=req.timeout_minutes,
        )
        await session.refresh(task)
        await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
        return DevTaskExecuteResponse(
            task=DevTaskResponse.model_validate(task),
            agent_profile=req.agent_profile,
            prompt_preview=(task.execution_prompt_snapshot or "")[:500],
            execution_host=project_execution_host,
        )

    # Daqui em diante a execução abre um terminal neste servidor.
    if not can_use_terminal:
        raise module_access_restricted()

    resolved_cwd = resolve_dev_cwd_for_task(
        task.domain_target,
        req.cwd,
        project_dev_path=project_dev_path,
        project_prod_path=project_prod_path,
        edits_code=not is_operational,
    )
    assigned_agent = _AGENT_PROFILE_TO_ASSIGNED_AGENT[req.agent_profile]
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()

    saved_conv_id = (getattr(task, "agent_conversation_id", None) or "").strip() or None
    saved_profile = (getattr(task, "agent_profile", None) or "").strip() or None
    should_resume = bool(
        req.resume_conversation and saved_conv_id and saved_profile == req.agent_profile
    )
    resume_id = saved_conv_id if should_resume else None

    if should_resume:
        prompt = _build_resume_incremental_prompt(
            task,
            agent_profile=req.agent_profile,
            cwd=resolved_cwd,
            extra_instruction=req.extra_instruction,
        )
    else:
        prompt = build_execution_bootstrap_prompt(
            task,
            agent_profile=req.agent_profile,
            cwd=resolved_cwd,
            extra_instruction=req.extra_instruction,
            project_kind=project_kind,
            project_slug=project_slug,
            project_dev_path=project_dev_path,
            project_prod_path=project_prod_path,
            project_obsidian_path=project_obsidian_path,
        )
    marker_payload = (
        None
        if is_operational
        else {
            "code": code,
            "task_code": code,
            "task_id": str(task.id),
            "agent": assigned_agent,
            "domain_target": task.domain_target or settings.default_domain,
            "target_files": list(task.target_files or []),
        }
    )

    spawned = await spawn_agent_session_for_task(
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        profile=req.agent_profile,
        task_code=code,
        cwd=resolved_cwd,
        initial_prompt=prompt,
        skip_permissions=req.skip_permissions,
        active_task_marker=marker_payload,
        resume_conversation_id=resume_id,
    )
    resolved_cwd = resolved_cwd or spawned.cwd

    next_conv_id = (
        resume_id
        if should_resume
        else ((spawned.agent_conversation_id or "").strip() or "")
    )
    try:
        updated_task = await claim_dev_task(
            session=session,
            workspace_id=workspace_id,
            task_id=task.id,
            agent_name=assigned_agent,
            terminal_session_id=spawned.id,
            agent_conversation_id=next_conv_id,
            agent_profile=req.agent_profile,
        )
        mode_desc = f"retomada={resume_id[:8]}" if resume_id else "nova conversa"
        dispatch_note = DevTaskNote(
            task_id=updated_task.id,
            author=user_email or "Operador",
            note_type=DevTaskNoteType.PROGRESS.value,
            content=(
                f"Execução disparada via {dispatch_source}: agente={req.agent_profile} ({assigned_agent}), "
                f"{mode_desc}, cwd={resolved_cwd}, session_id={spawned.id}."
            ),
        )
        session.add(dispatch_note)
        await session.flush()
        await session.refresh(updated_task)
        await hydrate_dev_tasks_subtasks(session, workspace_id, [updated_task])
    except Exception:
        await rollback_spawned_agent_session(
            workspace_id=workspace_id,
            session_id=spawned.id,
            task_code=code,
        )
        raise

    return DevTaskExecuteResponse(
        task=DevTaskResponse.model_validate(updated_task),
        session_id=spawned.id,
        agent_profile=req.agent_profile,
        agent_route=f"/ia/{req.agent_profile}?session={spawned.id}",
        cwd=resolved_cwd,
        prompt_preview=prompt[:240],
    )


async def start_interview_terminal_session(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskInterviewTerminalRequest,
    *,
    user_id: uuid.UUID,
    user_email: str,
) -> DevTaskInterviewTerminalResponse:
    """Dispara sessão PTY efêmera ou persistente (sem marcador safety-gate) para entrevista /grill-me."""
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    normalized_status = normalize_dev_task_status(task.status) or task.status
    if normalized_status != DevTaskStatus.INTERVIEW.value:
        raise AppException(
            message=(
                f"O terminal de entrevista opera exclusivamente no estágio '2. Entrevista' "
                f"(status atual: '{task.status}')."
            ),
            status_code=400,
        )

    project_dev_path: str | None = None
    project_prod_path: str | None = None
    if task.project_id is not None:
        try:
            from src.slices.projects.models import Project

            proj_row = (
                await session.execute(
                    select(Project.dev_path, Project.prod_path).where(
                        Project.workspace_id == workspace_id,
                        Project.id == task.project_id,
                    )
                )
            ).first()
            if proj_row:
                project_dev_path, project_prod_path = proj_row[0], proj_row[1]
        except ImportError:
            pass

    resolved_cwd = resolve_dev_cwd_for_task(
        task.domain_target,
        req.cwd,
        project_dev_path=project_dev_path,
        project_prod_path=project_prod_path,
        edits_code=False,
    )
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()
    saved_conv_id = (getattr(task, "agent_conversation_id", None) or "").strip() or None
    saved_profile = (getattr(task, "agent_profile", None) or "").strip() or None
    should_resume = bool(
        req.resume_conversation and saved_conv_id and saved_profile == req.agent_profile
    )
    resume_id = saved_conv_id if should_resume else None

    prompt: str | None
    if should_resume:
        prompt = _build_resume_incremental_prompt(
            task,
            agent_profile=req.agent_profile,
            cwd=resolved_cwd,
        )
    elif req.send_initial_prompt:
        prompt = build_interview_bootstrap_prompt(
            task,
            agent_profile=req.agent_profile,
            cwd=resolved_cwd,
        )
    else:
        prompt = None

    spawned = await spawn_agent_session_for_task(
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        profile=req.agent_profile,
        task_code=code,
        cwd=resolved_cwd,
        initial_prompt=prompt,
        skip_permissions=True,
        active_task_marker=None,
        ephemeral=not req.persistent,
        cols=req.cols,
        rows=req.rows,
        resume_conversation_id=resume_id,
    )
    resolved_cwd = resolved_cwd or spawned.cwd

    task.agent_profile = req.agent_profile
    if req.persistent:
        task.terminal_session_id = spawned.id
        if not task.assigned_agent:
            task.assigned_agent = _AGENT_PROFILE_TO_ASSIGNED_AGENT[req.agent_profile]
    if should_resume:
        task.agent_conversation_id = resume_id
    else:
        captured = (spawned.agent_conversation_id or "").strip() or None
        task.agent_conversation_id = captured

    mode_desc = f"retomada={resume_id[:8]}" if resume_id else "nova conversa"
    session_kind = (
        "Entrevista TUI persistente iniciada via modal Nova Tarefa"
        if req.persistent
        else "Entrevista TUI efêmera iniciada via /ia/tarefas/entrevista"
    )
    note = DevTaskNote(
        task_id=task.id,
        author=user_email or "Operador",
        note_type=DevTaskNoteType.PROGRESS.value,
        content=(
            f"{session_kind}: "
            f"agente={req.agent_profile}, {mode_desc}, cwd={resolved_cwd}, session_id={spawned.id}."
        ),
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])

    return DevTaskInterviewTerminalResponse(
        task=DevTaskResponse.model_validate(task),
        session_id=spawned.id,
        agent_profile=req.agent_profile,
        cwd=resolved_cwd,
        prompt_preview=(prompt or "")[:240],
    )


async def resume_dev_task_conversation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskResumeConversationRequest,
    *,
    user_id: uuid.UUID,
    user_email: str,
) -> DevTaskResumeConversationResponse:
    """Retoma em 1 clique a conversa TUI persistida na DevTask respeitando estágio e safety-gate."""
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    conv_id = (getattr(task, "agent_conversation_id", None) or "").strip()
    if not conv_id:
        raise AppException(
            message=f"A tarefa {task.formatted_number} não possui agent_conversation_id salvo para retomada.",
            status_code=400,
        )

    profile = _resolve_agent_profile_for_resume(
        req.agent_profile,
        getattr(task, "agent_profile", None),
        task.assigned_agent,
    )

    project_dev_path: str | None = None
    project_prod_path: str | None = None
    if task.project_id is not None:
        try:
            from src.slices.projects.models import Project

            proj_row = (
                await session.execute(
                    select(Project.dev_path, Project.prod_path).where(
                        Project.workspace_id == workspace_id,
                        Project.id == task.project_id,
                    )
                )
            ).first()
            if proj_row:
                project_dev_path, project_prod_path = proj_row[0], proj_row[1]
        except ImportError:
            pass

    normalized_status = normalize_dev_task_status(task.status) or task.status
    is_in_progress = normalized_status == DevTaskStatus.IN_PROGRESS.value
    is_interview = normalized_status == DevTaskStatus.INTERVIEW.value
    is_operational = _is_operational_carroz_task(task)
    resolved_cwd = resolve_dev_cwd_for_task(
        task.domain_target,
        req.cwd,
        project_dev_path=project_dev_path,
        project_prod_path=project_prod_path,
        edits_code=is_in_progress and not is_operational,
    )
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()
    assigned_agent = _AGENT_PROFILE_TO_ASSIGNED_AGENT[profile]
    marker_payload = (
        {
            "code": code,
            "task_code": code,
            "task_id": str(task.id),
            "agent": assigned_agent,
            "domain_target": task.domain_target or settings.default_domain,
            "target_files": list(task.target_files or []),
        }
        if (is_in_progress and not is_operational)
        else None
    )

    prompt = _build_resume_incremental_prompt(
        task,
        agent_profile=profile,
        cwd=resolved_cwd,
        extra_instruction=req.extra_instruction,
    )
    spawned = await spawn_agent_session_for_task(
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        profile=profile,
        task_code=code,
        cwd=resolved_cwd,
        initial_prompt=prompt,
        skip_permissions=req.skip_permissions,
        active_task_marker=marker_payload,
        ephemeral=is_interview,
        cols=req.cols,
        rows=req.rows,
        resume_conversation_id=conv_id,
    )
    resolved_cwd = resolved_cwd or spawned.cwd

    try:
        if not is_interview:
            task.terminal_session_id = spawned.id
        task.agent_profile = profile
        task.updated_at = datetime.now(UTC)
        note = DevTaskNote(
            task_id=task.id,
            author=user_email or "Operador",
            note_type=DevTaskNoteType.PROGRESS.value,
            content=(
                f"Conversa {conv_id[:8]} retomada em 1 clique no agente {profile} "
                f"(cwd={resolved_cwd}, session_id={spawned.id})."
            ),
        )
        session.add(note)
        await session.flush()
        await session.refresh(task)
        await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    except Exception:
        await rollback_spawned_agent_session(
            workspace_id=workspace_id,
            session_id=spawned.id,
            task_code=code,
        )
        raise

    return DevTaskResumeConversationResponse(
        task=DevTaskResponse.model_validate(task),
        session_id=spawned.id,
        agent_profile=profile,
        agent_route=f"/ia/{profile}?session={spawned.id}",
        cwd=resolved_cwd,
        resumed_conversation_id=conv_id,
    )


_PRIORITY_RANK: dict[str, int] = {
    "urgent": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def _extract_error_message(exc: Exception) -> str:
    if isinstance(exc, AppException):
        return exc.message
    if isinstance(exc, HTTPException):
        return str(exc.detail)
    return str(exc)


async def _resolve_auto_dispatch_user(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task: DevTask,
    actor: str | None = None,
) -> tuple[uuid.UUID, str]:
    if task.created_by_id is not None:
        user_row = (
            await session.execute(select(User).where(User.id == task.created_by_id))
        ).scalar_one_or_none()
        if user_row is not None:
            return user_row.id, user_row.email
    owner_row = (
        await session.execute(
            select(User)
            .join(Workspace, Workspace.owner_id == User.id)
            .where(Workspace.id == workspace_id)
        )
    ).scalar_one_or_none()
    if owner_row is not None:
        return owner_row.id, owner_row.email
    return uuid.UUID(int=0), (actor or "auto_dispatch@softforge.local")


async def _find_in_progress_task_for_profile(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    agent_profile: AgentExecutorProfile,
    *,
    exclude_task_id: uuid.UUID | None = None,
) -> DevTask | None:
    stmt = (
        select(DevTask)
        .where(
            DevTask.workspace_id == workspace_id,
            DevTask.parent_task_id.is_(None),
            DevTask.status == DevTaskStatus.IN_PROGRESS.value,
        )
        .order_by(DevTask.updated_at.asc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    for candidate in rows:
        if candidate.dispatch_status in REMOTE_ACTIVE_STATUSES:
            # Roda em outro servidor: não ocupa o agente deste.
            continue
        if exclude_task_id is not None and candidate.id == exclude_task_id:
            continue
        prof = _resolve_agent_profile_for_resume(
            None,
            candidate.agent_profile,
            candidate.assigned_agent,
        )
        if prof == agent_profile:
            return candidate
    return None


async def try_auto_dispatch_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task: DevTask,
    *,
    actor: str | None = None,
) -> DevTask:
    """Executa despacho automático opt-in (auto_execute=True) em DEV com kill switch, fila 1-por-agente e validação PTY."""
    if task.parent_task_id is not None or not task.auto_execute:
        return task
    if normalize_dev_task_status(task.status) != DevTaskStatus.PLANNED.value:
        return task

    if task.dispatch_status in REMOTE_ACTIVE_STATUSES:
        return task
    if task.project_id is not None and not _is_operational_carroz_task(task):
        await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
        if task.project_execution_host:
            task.dispatch_status = "manual_only"
            task.dispatch_error = (
                f"Este projeto roda no servidor {task.project_execution_host}: "
                "uma pessoa precisa clicar em Executar."
            )
            task.updated_at = datetime.now(UTC)
            await session.flush()
            return task

    agent_profile = _resolve_agent_profile_for_resume(
        None,
        task.agent_profile,
        task.assigned_agent,
    )
    task.agent_profile = agent_profile
    dispatch_cfg = await get_auto_dispatch_settings(session, workspace_id)
    if not task.auto_execute_timeout_minutes or task.auto_execute_timeout_minutes < 5:
        task.auto_execute_timeout_minutes = dispatch_cfg.default_timeout_minutes

    if not dispatch_cfg.effective_enabled:
        reason = "Despacho automático pausado (kill switch ativo)."
        task.dispatch_status = "paused"
        task.dispatch_error = reason
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id,
                author=actor or "auto_dispatch",
                note_type=DevTaskNoteType.PROGRESS.value,
                content=f"Despacho automático adiado para {task.code}: {reason}",
            )
        )
        await session.flush()
        return task

    # 1. Validação real do binário/ponte PTY
    try:
        await assert_agent_profile_available(agent_profile)
    except Exception as exc:
        reason = _extract_error_message(exc)
        task.status = DevTaskStatus.BLOCKED.value
        task.dispatch_status = "blocked"
        task.dispatch_error = reason
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id,
                author="auto_dispatch",
                note_type=DevTaskNoteType.BLOCKER.value,
                content=f"Despacho automático bloqueado para {task.code}: {reason}",
            )
        )
        await session.flush()
        await _safe_audit_event(
            action="dev_task.auto_dispatch_blocked",
            resource_id=str(task.id),
            workspace_id=workspace_id,
            user_email=actor or agent_profile,
        )
        return task

    # 2. Validação estrita de diretório DEV (nunca PROD)
    project_dev_path: str | None = None
    project_prod_path: str | None = None
    if task.project_id is not None:
        try:
            from src.slices.projects.models import Project

            proj_paths = (
                await session.execute(
                    select(Project.dev_path, Project.prod_path).where(
                        Project.workspace_id == workspace_id,
                        Project.id == task.project_id,
                    )
                )
            ).first()
            if proj_paths:
                project_dev_path, project_prod_path = proj_paths
        except ImportError:
            pass

    try:
        resolved_cwd = resolve_dev_cwd_for_task(
            task.domain_target,
            None,
            project_dev_path=project_dev_path,
            project_prod_path=project_prod_path,
            edits_code=not _is_operational_carroz_task(task),
        )
    except Exception as exc:
        reason = _extract_error_message(exc)
        task.status = DevTaskStatus.BLOCKED.value
        task.dispatch_status = "blocked"
        task.dispatch_error = reason
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id,
                author="auto_dispatch",
                note_type=DevTaskNoteType.BLOCKER.value,
                content=f"Despacho automático bloqueado (diretório não-DEV) para {task.code}: {reason}",
            )
        )
        await session.flush()
        await _safe_audit_event(
            action="dev_task.auto_dispatch_blocked",
            resource_id=str(task.id),
            workspace_id=workspace_id,
            user_email=actor or agent_profile,
        )
        return task

    # 3. Concorrência máxima: 1 tarefa por agente ativo no workspace (fila automática)
    busy_task = await _find_in_progress_task_for_profile(
        session,
        workspace_id,
        agent_profile,
        exclude_task_id=task.id,
    )
    if busy_task is not None:
        task.dispatch_status = "queued"
        task.dispatch_error = None
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id,
                author="auto_dispatch",
                note_type=DevTaskNoteType.PROGRESS.value,
                content=(
                    f"Tarefa {task.code} enfileirada para '{agent_profile}' "
                    f"(aguardando conclusão de {busy_task.formatted_number})."
                ),
            )
        )
        await session.flush()
        await _safe_audit_event(
            action="dev_task.auto_dispatch_queued",
            resource_id=str(task.id),
            workspace_id=workspace_id,
            user_email=actor or agent_profile,
        )
        return task

    # 4. Disparo efetivo em PTY DEV-only
    user_id, user_email = await _resolve_auto_dispatch_user(session, workspace_id, task, actor=actor)
    if _is_operational_carroz_task(task):
        auto_extra = (
            f"Despacho automático operacional (auto_execute=true, solicitado por {actor or task.created_by_actor or 'carroz'}). "
            "Execute exclusivamente via tools MCP do Carroz (`upsert_carroz_external_source`, "
            "`upsert_carroz_external_vehicle`, `reconcile_carroz_external_source`) conforme o Prompt de Execução Curado. "
            "NÃO edite arquivos do repositório, NÃO rode `verify.py` ou `sf audit-design`, NÃO faça `git commit` e "
            f"NÃO chame `submit_dev_task`. Em caso de erro inesperado antes da reconciliação, chame `fail_dev_task('{task.code}', is_blocked=true, ...)`."
        )
    else:
        auto_extra = (
            f"Despacho automático opt-in (auto_execute=true, solicitado por {actor or task.created_by_actor or 'MCP'}). "
            f"Execute estritamente em DEV ({resolved_cwd}): ao iniciar confirme claim_dev_task('{task.code}', ...), "
            "registre marcos via log_dev_task_progress, valide os guardrails, faça commit na branch dev e entregue "
            f"em '5. Homologação' via submit_dev_task('{task.code}', ...). Nunca execute deploy em produção."
        )
    try:
        exec_res = await execute_dev_task(
            session,
            workspace_id,
            task.id,
            DevTaskExecuteRequest(
                agent_profile=agent_profile,
                cwd=resolved_cwd,
                skip_permissions=True,
                extra_instruction=auto_extra,
                resume_conversation=False,
            ),
            user_id=user_id,
            user_email=user_email,
            dispatch_source="auto_dispatch (MCP opt-in)",
        )
        task.dispatch_status = "dispatched"
        task.dispatched_at = datetime.now(UTC)
        task.dispatched_by_actor = (actor or "auto_dispatch")[:160]
        task.dispatch_error = None
        task.terminal_session_id = exec_res.session_id
        task.updated_at = datetime.now(UTC)
        await session.flush()
        await _safe_audit_event(
            action="dev_task.auto_dispatched",
            resource_id=str(task.id),
            workspace_id=workspace_id,
            user_id=user_id if user_id != uuid.UUID(int=0) else None,
            user_email=task.dispatched_by_actor,
        )
        return task
    except Exception as exc:
        reason = _extract_error_message(exc)
        task.status = DevTaskStatus.BLOCKED.value
        task.dispatch_status = "blocked"
        task.dispatch_error = reason
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id,
                author="auto_dispatch",
                note_type=DevTaskNoteType.BLOCKER.value,
                content=f"Falha ao despachar sessão PTY automática para {task.code}: {reason}",
            )
        )
        await session.flush()
        await _safe_audit_event(
            action="dev_task.auto_dispatch_blocked",
            resource_id=str(task.id),
            workspace_id=workspace_id,
            user_email=actor or agent_profile,
        )
        return task


async def dispatch_next_queued_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    agent_profile: AgentExecutorProfile,
) -> DevTask | None:
    """Promove a próxima tarefa auto_execute em fila ('queued'/'paused'/None) para o agente livre."""
    dispatch_cfg = await get_auto_dispatch_settings(session, workspace_id)
    if not dispatch_cfg.effective_enabled:
        return None
    busy_task = await _find_in_progress_task_for_profile(session, workspace_id, agent_profile)
    if busy_task is not None:
        return None

    stmt = (
        select(DevTask)
        .where(
            DevTask.workspace_id == workspace_id,
            DevTask.parent_task_id.is_(None),
            DevTask.status == DevTaskStatus.PLANNED.value,
            DevTask.auto_execute.is_(True),
            or_(
                DevTask.dispatch_status.is_(None),
                DevTask.dispatch_status.in_(["queued", "paused"]),
            ),
        )
        .order_by(DevTask.created_at.asc())
    )
    candidates = (await session.execute(stmt)).scalars().all()
    matching = [
        c
        for c in candidates
        if _resolve_agent_profile_for_resume(None, c.agent_profile, c.assigned_agent)
        == agent_profile
    ]
    if not matching:
        return None
    matching.sort(key=lambda t: (_PRIORITY_RANK.get(t.priority, 2), t.created_at))
    chosen = matching[0]
    return await try_auto_dispatch_dev_task(
        session,
        workspace_id,
        chosen,
        actor="auto_dispatch:queue",
    )


async def dispatch_queued_dev_tasks_for_workspace(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[DevTask]:
    """Drena até 1 tarefa por agente livre dentro do workspace."""
    dispatched: list[DevTask] = []
    profiles_order: tuple[AgentExecutorProfile, ...] = (
        "agy",
        "claude",
        "codex",
        "opencode",
        "hermes",
    )
    for prof in profiles_order:
        res = await dispatch_next_queued_dev_task(
            session,
            workspace_id,
            prof,
        )
        if res is not None and res.dispatch_status == "dispatched":
            dispatched.append(res)
    return dispatched


async def sweep_auto_dispatch_and_timeouts(session: AsyncSession) -> dict[str, int]:
    """Watchdog periódico: aplica timeout -> blocked com motivo claro e drena filas pendentes."""
    now = datetime.now(UTC)
    timed_out_count = 0
    dispatched_count = 0

    active_stmt = select(DevTask).where(
        DevTask.parent_task_id.is_(None),
        DevTask.status == DevTaskStatus.IN_PROGRESS.value,
        DevTask.auto_execute.is_(True),
        DevTask.dispatched_at.is_not(None),
    )
    active_tasks = (await session.execute(active_stmt)).scalars().all()
    for task in active_tasks:
        dispatched_at = task.dispatched_at
        if dispatched_at is None or task.dispatch_status in REMOTE_ACTIVE_STATUSES:
            continue
        if dispatched_at.tzinfo is None:
            dispatched_at = dispatched_at.replace(tzinfo=UTC)
        timeout_minutes = max(5, int(task.auto_execute_timeout_minutes or 30))
        if now - dispatched_at < timedelta(minutes=timeout_minutes):
            continue

        timeout_reason = f"Timeout automático após {timeout_minutes} min sem entrega."
        if task.terminal_session_id:
            try:
                await rollback_spawned_agent_session(
                    workspace_id=task.workspace_id,
                    session_id=task.terminal_session_id,
                    task_code=task.code,
                )
            except Exception as exc:
                logger.warning(
                    "Falha ao encerrar sessão PTY no timeout de %s: %s",
                    task.code,
                    exc,
                )
        await fail_dev_task(
            session,
            task.workspace_id,
            task.id,
            reason=timeout_reason,
            is_blocked=True,
        )
        task.dispatch_status = "timed_out"
        task.dispatch_error = timeout_reason
        task.terminal_session_id = None
        task.updated_at = now
        await session.flush()
        await _safe_audit_event(
            action="dev_task.auto_dispatch_timeout",
            resource_id=str(task.id),
            workspace_id=task.workspace_id,
            user_email=task.dispatched_by_actor or "auto_dispatch",
        )
        timed_out_count += 1

    queued_ws_stmt = (
        select(DevTask.workspace_id)
        .where(
            DevTask.parent_task_id.is_(None),
            DevTask.status == DevTaskStatus.PLANNED.value,
            DevTask.auto_execute.is_(True),
            DevTask.dispatch_status == "queued",
        )
        .distinct()
    )
    ws_ids = list((await session.execute(queued_ws_stmt)).scalars().all())
    for ws_id in ws_ids:
        drained = await dispatch_queued_dev_tasks_for_workspace(session, ws_id)
        dispatched_count += len(drained)

    remote_blocked = await sweep_remote_executions(session)
    return {
        "timed_out": timed_out_count,
        "dispatched": dispatched_count,
        "remote_blocked": remote_blocked,
    }
