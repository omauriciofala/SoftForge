import asyncio
import os
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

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
    normalize_task_code,
)
from src.slices.dev_tasks.schemas import (
    DevTaskCreate,
    DevTaskNoteCreate,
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


async def create_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskCreate,
    created_by_id: uuid.UUID | None = None,
) -> DevTask:
    max_num_stmt = select(func.coalesce(func.max(DevTask.task_number), 0)).where(
        DevTask.workspace_id == workspace_id
    )
    max_num_res = await session.execute(max_num_stmt)
    next_number = int(max_num_res.scalar_one() or 0) + 1

    instruction_text = req.instruction if req.instruction is not None else req.description
    slice_clean = (req.slice_name or "core").strip().lower()

    resolved_session_id = (req.terminal_session_id or "").strip() or None
    provisional_code = normalize_task_code(req.code)

    if resolved_session_id is None or provisional_code is None:
        caller_sid, caller_code = await resolve_caller_pty_context(workspace_id)
        if resolved_session_id is None:
            resolved_session_id = caller_sid
        if provisional_code is None and caller_sid and resolved_session_id == caller_sid:
            provisional_code = caller_code

    session_has_existing_task = False
    if resolved_session_id:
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
        provisional_code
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
        project_id=req.project_id,
        task_number=next_number,
        code=resolved_code,
        terminal_session_id=resolved_session_id,
        slice_name=slice_clean,
        title=req.title,
        description=instruction_text,
        task_type=req.task_type.value,
        priority=req.priority.value,
        status=DevTaskStatus.TODO.value,
        target_files=req.target_files,
        acceptance_criteria=req.acceptance_criteria,
        verification_command=req.verification_command,
        git_branch=req.git_branch,
        assigned_agent=req.assigned_agent,
        created_by_id=created_by_id,
    )
    session.add(task)
    await session.flush()
    await session.refresh(task)
    return task


async def list_dev_tasks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    status: str | None = None,
    priority: str | None = None,
    slice_name: str | None = None,
    task_type: str | None = None,
    project_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[DevTask], int]:
    base_stmt = select(DevTask).where(DevTask.workspace_id == workspace_id)
    count_stmt = select(func.count(DevTask.id)).where(DevTask.workspace_id == workspace_id)

    if status:
        base_stmt = base_stmt.where(DevTask.status == status)
        count_stmt = count_stmt.where(DevTask.status == status)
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
        task.status = req.status.value
    if req.target_files is not None:
        task.target_files = req.target_files
    if req.acceptance_criteria is not None:
        task.acceptance_criteria = req.acceptance_criteria
    if req.verification_command is not None:
        task.verification_command = req.verification_command
    if req.git_branch is not None:
        task.git_branch = req.git_branch
    if req.assigned_agent is not None:
        task.assigned_agent = req.assigned_agent
    if req.terminal_session_id is not None:
        task.terminal_session_id = req.terminal_session_id or None

    await session.flush()
    await session.refresh(task)
    return task


async def delete_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
) -> None:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    await session.delete(task)
    await session.flush()


async def claim_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    agent_name: str,
    terminal_session_id: str | None = None,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    resolved_sid = (terminal_session_id or "").strip() or None
    if resolved_sid is None:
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
        content=f"Tarefa {task.formatted_number} assumida pelo agente '{agent_name}'.",
    )
    session.add(note)
    await session.flush()
    await session.refresh(task)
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


async def complete_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    summary: str,
    execute_verification: bool = True,
) -> DevTask:
    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)

    # Execução estrita do comando de verificação se configurado
    if task.verification_command and execute_verification:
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
                message=f"A verificação estrita falhou com código de retorno {proc.returncode}. A tarefa não pode ser concluída sem aprovação dos testes/guardrails.",
                status_code=400,
                details={"exit_code": proc.returncode, "output_preview": output_text[:500]},
            )

        # Verificação aprovada
        note_success = DevTaskNote(
            task_id=task.id,
            author="System/Guardrail",
            note_type=DevTaskNoteType.VERIFICATION.value,
            content=f"Verificação estrita APROVADA (código 0):\n{output_text[:500]}",
        )
        session.add(note_success)

    task.status = DevTaskStatus.COMPLETED.value
    author = task.assigned_agent or "Agent"
    note_done = DevTaskNote(
        task_id=task.id,
        author=author,
        note_type=DevTaskNoteType.DECISION.value,
        content=f"Tarefa concluída com sucesso: {summary}",
    )
    session.add(note_done)

    await session.flush()
    await session.refresh(task)
    return task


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
    return task


async def ensure_default_workspace(session: AsyncSession) -> uuid.UUID:
    """Descobre o primeiro workspace ativo ou inicializa um workspace de desenvolvimento padrão."""
    stmt = select(Workspace).order_by(Workspace.created_at.asc())
    result = await session.execute(stmt)
    ws = result.scalars().first()
    if ws:
        return ws.id

    # Busca ou cria usuário padrão do sistema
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
