import asyncio
import os
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.dev_tasks.models import (
    TASK_CODE_ALPHABET,
    DevTask,
    DevTaskNote,
    DevTaskNoteType,
    DevTaskStatus,
    generate_random_task_code,
    normalize_dev_task_status,
    normalize_task_code,
)
from src.slices.dev_tasks.schemas import (
    DevTaskApprove,
    DevTaskCreate,
    DevTaskNoteCreate,
    DevTaskPlan,
    DevTaskPromoteRelease,
    DevTaskReturn,
    DevTaskSubmit,
    DevTaskUpdate,
)
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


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


async def resolve_caller_pty_context(
    workspace_id: uuid.UUID,
) -> tuple[str | None, str | None]:
    """Identifica a sessão PTY de agente (e seu código provisório) que disparou o comando."""
    env_sid = os.environ.get("SOFTFORGE_TERMINAL_SESSION_ID", "").strip() or None
    env_code = normalize_task_code(os.environ.get("SOFTFORGE_PROVISIONAL_TASK_CODE"))
    caller_pids = _collect_local_caller_pids()

    try:
        from src.slices.terminal.service import find_agent_session_for_caller

        matched = await find_agent_session_for_caller(
            workspace_id=workspace_id,
            session_id=env_sid,
            caller_pids=caller_pids,
        )
        if matched:
            matched_sid, matched_code = matched
            return matched_sid, matched_code or env_code
    except ImportError:
        pass
    except Exception:
        pass

    return env_sid, env_code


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


def _has_complete_plan_contract(
    plan_markdown: str | None,
    target_files: Sequence[str] | None,
    acceptance_criteria: Sequence[str] | None,
    verification_command: str | None,
) -> bool:
    return bool(
        (plan_markdown or "").strip()
        and _clean_str_list(target_files)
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
                "(https://softforge.redepronta.com). O ambiente de desenvolvimento é restrito a testes automatizados."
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
    if parent_task is not None:
        slice_clean = (
            req.slice_name.strip().lower()
            if req.slice_name and req.slice_name != "core"
            else parent_task.slice_name
        )
        domain_target = (req.domain_target or "").strip() or parent_task.domain_target
        verification_cmd = (
            req.verification_command.strip()
            if req.verification_command and req.verification_command.strip()
            else parent_task.verification_command
        )
    else:
        slice_clean = (req.slice_name or "core").strip().lower()
        domain_target = (req.domain_target or "softforge.redepronta.com").strip() or "softforge.redepronta.com"
        verification_cmd = req.verification_command.strip() if req.verification_command else None

    target_files_clean = _clean_str_list(req.target_files)
    criteria_clean = _clean_str_list(req.acceptance_criteria)
    plan_md = req.plan_markdown.strip() if req.plan_markdown and req.plan_markdown.strip() else None

    has_contract = _has_complete_plan_contract(
        plan_md,
        target_files_clean,
        criteria_clean,
        verification_cmd,
    )

    if parent_task is not None:
        resolved_status = DevTaskStatus.PLANNED.value
    elif req.initial_status:
        if req.initial_status == DevTaskStatus.PLANNED.value and not has_contract:
            raise AppException(
                message=(
                    "Não é possível iniciar em '2. Plano' (planned) sem contrato completo: "
                    "preencha plan_markdown, target_files, acceptance_criteria e verification_command."
                ),
                status_code=400,
            )
        if req.initial_status not in (
            DevTaskStatus.INTERVIEW.value,
            DevTaskStatus.PLANNED.value,
        ):
            raise AppException(
                message="Estágio inicial inválido. Tarefas-raiz iniciam em 'interview' ou 'planned'.",
                status_code=400,
            )
        resolved_status = req.initial_status
    else:
        resolved_status = (
            DevTaskStatus.PLANNED.value if has_contract else DevTaskStatus.INTERVIEW.value
        )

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

    task = DevTask(
        workspace_id=workspace_id,
        project_id=req.project_id or (parent_task.project_id if parent_task else None),
        parent_task_id=parent_task.id if parent_task else None,
        task_number=next_number,
        code=resolved_code,
        terminal_session_id=resolved_session_id,
        slice_name=slice_clean,
        title=req.title,
        description=instruction_text,
        interview_summary=req.interview_summary,
        plan_markdown=plan_md,
        domain_target=domain_target,
        task_type=req.task_type.value,
        priority=req.priority.value,
        status=resolved_status,
        target_files=target_files_clean,
        acceptance_criteria=criteria_clean,
        verification_command=verification_cmd,
        git_branch=req.git_branch,
        assigned_agent=req.assigned_agent,
        created_by_id=created_by_id,
    )
    session.add(task)
    await session.flush()

    if parent_task is not None:
        parent_note = DevTaskNote(
            task_id=parent_task.id,
            author=req.assigned_agent or "Orquestrador",
            note_type=DevTaskNoteType.PROGRESS.value,
            content=f"Subtarefa {task.code} criada para '{task.title}'.",
        )
        session.add(parent_note)
        await session.flush()

    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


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
    if req.project_id is not None:
        task.project_id = req.project_id
    if req.task_type is not None:
        task.task_type = req.task_type.value
    if req.priority is not None:
        task.priority = req.priority.value
    if req.status is not None:
        task.status = req.status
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
    if req.delivery_summary is not None:
        task.delivery_summary = req.delivery_summary
    if req.dev_commit_sha is not None:
        task.dev_commit_sha = req.dev_commit_sha
    if req.prod_version is not None:
        task.prod_version = req.prod_version
    if req.domain_target is not None:
        task.domain_target = req.domain_target.strip() or task.domain_target
    if req.git_branch is not None:
        task.git_branch = req.git_branch
    if req.assigned_agent is not None:
        task.assigned_agent = req.assigned_agent
    if req.terminal_session_id is not None:
        task.terminal_session_id = req.terminal_session_id or None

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
                f"Não é possível fechar '2. Plano' a partir do status '{task.status}'. "
                "A tarefa deve estar em Entrevista, Plano, Homologação ou Bloqueada."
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
                "Contrato incompleto para entrar em '2. Plano': exija plan_markdown, "
                "target_files (ao menos 1), acceptance_criteria (ao menos 1) e verification_command."
            ),
            status_code=400,
        )

    task.plan_markdown = plan_md
    task.target_files = target_files_clean
    task.acceptance_criteria = criteria_clean
    task.verification_command = verify_cmd
    if req.interview_summary is not None:
        task.interview_summary = req.interview_summary.strip() or None
    if req.instruction is not None:
        task.description = req.instruction.strip() or task.description
    if req.domain_target:
        task.domain_target = req.domain_target.strip()
    task.status = DevTaskStatus.PLANNED.value
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=req.author or "agent",
        note_type=DevTaskNoteType.DECISION.value,
        content=(
            f"Contrato '2. Plano' fechado para {task.formatted_number} "
            f"({len(target_files_clean)} arquivos-alvo, {len(criteria_clean)} critérios). "
            f"Aguardando comando 'executar {task.formatted_number}'."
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
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)

    if task.status == DevTaskStatus.INTERVIEW.value:
        raise AppException(
            message=(
                f"A tarefa {task.formatted_number} ainda está em '1. Entrevista' (interview). "
                "Feche o contrato em '2. Plano' antes de assumir a execução."
            ),
            status_code=400,
        )

    is_same_agent_reclaim = (
        task.status == DevTaskStatus.IN_PROGRESS.value
        and (task.assigned_agent or "").strip().lower() == agent_name.strip().lower()
    )
    if task.status not in (
        DevTaskStatus.PLANNED.value,
        DevTaskStatus.BLOCKED.value,
        "todo",
    ) and not is_same_agent_reclaim:
        raise AppException(
            message=(
                f"Não é possível assumir a tarefa {task.formatted_number} no status '{task.status}'. "
                "Ela precisa estar em '2. Plano' (planned) ou 'blocked'."
            ),
            status_code=400,
        )

    resolved_sid = (terminal_session_id or "").strip() or None
    if resolved_sid is None and task.parent_task_id is None:
        caller_sid, _ = await resolve_caller_pty_context(workspace_id)
        resolved_sid = caller_sid

    task.assigned_agent = agent_name
    task.status = DevTaskStatus.IN_PROGRESS.value
    if resolved_sid:
        task.terminal_session_id = resolved_sid
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=agent_name,
        note_type=DevTaskNoteType.PROGRESS.value,
        content=f"Tarefa {task.formatted_number} assumida pelo agente '{agent_name}' (3. Em Execução).",
    )
    session.add(note)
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
    return note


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

    if task.status == DevTaskStatus.INTERVIEW.value:
        raise AppException(
            message="Não é possível entregar uma tarefa ainda em '1. Entrevista'.",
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
                    f"Não é possível enviar {task.formatted_number} para '4. Homologação' "
                    f"enquanto houver subtarefas não concluídas: {codes}."
                ),
                status_code=400,
                details={"pending_subtasks": [s.formatted_number for s in pending_subtasks]},
            )

        if require_commit_sha and not commit_sha:
            raise AppException(
                message=(
                    f"Informe o dev_commit_sha (--commit <sha>) ao enviar a Tarefa-Mãe "
                    f"{task.formatted_number} para '4. Homologação'."
                ),
                status_code=400,
            )

        task.delivery_summary = summary_text
        task.dev_commit_sha = commit_sha or task.dev_commit_sha
        task.status = DevTaskStatus.REVIEW.value
        task.updated_at = datetime.now(UTC)

        commit_label = f" (commit `{task.dev_commit_sha}`)" if task.dev_commit_sha else ""
        note_review = DevTaskNote(
            task_id=task.id,
            author=author,
            note_type=DevTaskNoteType.DECISION.value,
            content=f"Entrega enviada para '4. Homologação'{commit_label}: {summary_text}",
        )
        session.add(note_review)

    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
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
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if task.status != DevTaskStatus.REVIEW.value:
        raise AppException(
            message=(
                f"Apenas tarefas em '4. Homologação' (review) podem ser concluídas pelo operador "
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
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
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
                f"Apenas tarefas em '4. Homologação' (review) podem ser devolvidas para '2. Plano' "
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
    task.updated_at = datetime.now(UTC)

    note = DevTaskNote(
        task_id=task.id,
        author=req.author or "Operador",
        note_type=DevTaskNoteType.HOMOLOGATION.value,
        content=f"Devolvida da homologação para '2. Plano': {reason_clean}",
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def promote_release_tasks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskPromoteRelease,
) -> list[DevTask]:
    domain = (req.domain_target or "softforge.redepronta.com").strip()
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
    for t in promoted:
        await session.refresh(t)
    await hydrate_dev_tasks_subtasks(session, workspace_id, promoted)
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
    new_status = DevTaskStatus.BLOCKED.value if is_blocked else DevTaskStatus.FAILED.value
    task.status = new_status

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
    await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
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
