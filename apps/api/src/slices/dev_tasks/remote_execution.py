"""Execução remota de DevTasks: fila retirada por um executor que roda em outro servidor.

O executor nunca recebe conexões: ele consulta esta fila pelo MCP, retira uma tarefa por vez,
envia sinal de vida e descobre por ele se alguém pediu o cancelamento. Só uma pessoa logada
coloca tarefas aqui; chave de API, WhatsApp e despacho automático nunca colocam.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.dev_tasks.models import (
    REMOTE_CANCELLING,
    REMOTE_QUEUED,
    REMOTE_RUNNING,
    DevTask,
    DevTaskExecutor,
    DevTaskNote,
    DevTaskNoteType,
    DevTaskStatus,
)

logger = logging.getLogger(__name__)

# Sem contato por este tempo, a tela avisa que o servidor não responde.
EXECUTOR_OFFLINE_AFTER = timedelta(seconds=90)
# Sem sinal de vida por este tempo, a tarefa em execução vira bloqueada.
HEARTBEAT_LOST_AFTER = timedelta(minutes=5)
DEFAULT_TIMEOUT_MINUTES = 120
REMOTE_AGENT_PROFILE = "claude"

_HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,63}$")
_PRIORITY_ORDER = {"urgent": 0, "high": 1, "medium": 2, "low": 3}


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def normalize_host(raw: str | None) -> str:
    host = (raw or "").strip().lower()
    if not _HOST_RE.match(host):
        raise AppException(message="Nome do servidor de execução inválido.", status_code=400)
    return host


def is_executor_online(last_seen_at: datetime | None, now: datetime | None = None) -> bool:
    if last_seen_at is None:
        return False
    return (now or datetime.now(UTC)) - _aware(last_seen_at) < EXECUTOR_OFFLINE_AFTER


async def executors_last_seen(
    session: AsyncSession, workspace_id: uuid.UUID, hosts: set[str]
) -> dict[str, datetime]:
    if not hosts:
        return {}
    rows = await session.execute(
        select(DevTaskExecutor.host, DevTaskExecutor.last_seen_at).where(
            DevTaskExecutor.workspace_id == workspace_id, DevTaskExecutor.host.in_(hosts)
        )
    )
    return {host: _aware(seen) for host, seen in rows.all()}


def discard_queued_dispatch(task: DevTask) -> None:
    """Tira da fila remota uma tarefa que mudou de rumo antes de o executor retirá-la."""
    if task.dispatch_status == REMOTE_QUEUED:
        task.dispatch_status = None
        task.dispatched_at = None
        task.execution_prompt_snapshot = None


def build_remote_execution_prompt(task: DevTask, *, extra_instruction: str | None = None) -> str:
    """Monta o roteiro com o contrato inteiro, congelado no momento em que a pessoa disparou."""
    code = task.formatted_number
    lines = [
        f"Execute a tarefa {code} — {task.title}",
        f"Fatia: {task.slice_name} | Projeto: {task.project_slug or task.domain_target}",
        "",
        "Uma pessoa aprovou este plano e disparou a execução. A tarefa já está em '4. Em Execução'.",
        "",
        "Regras:",
        "1. Trabalhe só na pasta atual, que é uma cópia do repositório separada para esta tarefa. "
        "Leia o AGENTS.md antes de começar.",
        "2. Não use sudo, não mude o servidor, não faça merge, não publique e não edite produção.",
        "3. Use somente a identidade do robô já configurada no repositório.",
        f"4. Faça o commit com ({code}) na mensagem, envie a branch e abra o pull request.",
        "5. Registre os avanços com a ferramenta MCP log_dev_task_progress.",
        f'6. No fim, chame submit_dev_task(task_id="{code}", ...) com o commit, o link do pull request '
        "no resumo e a saída da verificação.",
        f'7. Se houver impedimento real, chame fail_dev_task(task_id="{code}", is_blocked=true, reason=...).',
        "",
        "Plano:",
        (task.plan_markdown or "").strip(),
        "",
        "Arquivos previstos:",
        *[f"- {item}" for item in task.target_files or []],
        "",
        "Critérios de aceite:",
        *[f"- {item}" for item in task.acceptance_criteria or []],
        "",
        f"Comando de verificação: {(task.verification_command or '').strip()}",
    ]
    for note in reversed(list(task.notes or [])):
        if note.note_type == DevTaskNoteType.HOMOLOGATION.value and note.content.strip():
            lines += ["", f"Ajuste pedido na última homologação (priorize): {note.content.strip()}"]
            break
    if (task.execution_prompt or "").strip():
        lines += ["", "Orientação de execução:", (task.execution_prompt or "").strip()]
    if (extra_instruction or "").strip():
        lines += ["", "Observação de quem disparou:", (extra_instruction or "").strip()]
    return "\n".join(lines)


async def enqueue_remote_execution(
    session: AsyncSession,
    task: DevTask,
    *,
    host: str,
    agent_profile: str,
    actor: str,
    logged_in_operator: bool,
    extra_instruction: str | None = None,
    timeout_minutes: int | None = None,
) -> DevTask:
    """Coloca na fila do servidor de execução uma tarefa com o plano já aprovado."""
    if not logged_in_operator or get_current_api_key() is not None:
        raise ForbiddenException(
            message=(
                f"As tarefas deste projeto rodam no servidor {host} e só uma pessoa logada pode "
                "dispará-las, pelo botão Executar."
            )
        )
    if agent_profile != REMOTE_AGENT_PROFILE:
        raise AppException(message=f"O servidor {host} só executa tarefas com o Claude.", status_code=400)
    if task.parent_task_id is not None:
        raise AppException(
            message="Dispare a tarefa principal: subtarefas não rodam sozinhas no servidor de execução.",
            status_code=400,
        )
    if task.remote_state is not None:
        raise AppException(message=f"A tarefa {task.formatted_number} já está na fila.", status_code=409)

    now = datetime.now(UTC)
    prompt = build_remote_execution_prompt(task, extra_instruction=extra_instruction)
    task.status = DevTaskStatus.PLANNED.value
    task.agent_profile = agent_profile
    task.terminal_session_id = None
    task.execution_host = host
    task.execution_run_id = None
    task.execution_prompt_snapshot = prompt
    task.execution_timeout_minutes = timeout_minutes or DEFAULT_TIMEOUT_MINUTES
    task.executor_heartbeat_at = None
    task.dispatch_status = REMOTE_QUEUED
    task.dispatched_at = now
    task.dispatched_by_actor = actor[:160]
    task.dispatch_error = None
    task.updated_at = now
    session.add(
        DevTaskNote(
            task_id=task.id,
            author=actor,
            note_type=DevTaskNoteType.PROGRESS.value,
            content=f"Tarefa colocada na fila do servidor {host}.",
        )
    )
    await session.flush()
    return task


async def cancel_remote_execution(
    session: AsyncSession, workspace_id: uuid.UUID, task_ref: uuid.UUID | str | int, *, actor: str
) -> DevTask:
    """Tira a tarefa da fila ou pede ao executor que encerre a sessão em andamento."""
    from src.slices.dev_tasks.service import hydrate_dev_tasks_subtasks, resolve_dev_task_by_ref

    if get_current_api_key() is not None:
        raise ForbiddenException(message="Só uma pessoa logada pode cancelar a execução.")

    task = await resolve_dev_task_by_ref(session, workspace_id, task_ref)
    # Trava a linha: o executor pode estar retirando a tarefa neste instante.
    await session.refresh(task, with_for_update=True)
    state = task.remote_state
    if state is None:
        raise AppException(
            message=f"A tarefa {task.formatted_number} não está na fila nem em execução remota.",
            status_code=409,
        )
    if state != "cancelling":
        if state == "queued":
            discard_queued_dispatch(task)
            content = "Execução cancelada antes de começar. A tarefa continua em '3. Plano'."
        else:
            task.dispatch_status = REMOTE_CANCELLING
            task.dispatch_error = f"Execução cancelada por {actor}."
            content = f"Cancelamento pedido. O servidor {task.execution_host} vai encerrar a sessão."
        task.updated_at = datetime.now(UTC)
        session.add(
            DevTaskNote(
                task_id=task.id, author=actor, note_type=DevTaskNoteType.DECISION.value, content=content
            )
        )
        await session.flush()
        await session.refresh(task)
    await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
    return task


async def _touch_executor(session: AsyncSession, workspace_id: uuid.UUID, host: str) -> None:
    """Registra o contato e trava a linha do executor, o que põe em série os pedidos do mesmo servidor."""
    stmt = (
        select(DevTaskExecutor)
        .where(DevTaskExecutor.workspace_id == workspace_id, DevTaskExecutor.host == host)
        .with_for_update()
    )
    now = datetime.now(UTC)
    executor = (await session.execute(stmt)).scalar_one_or_none()
    if executor is None:
        try:
            async with session.begin_nested():
                session.add(DevTaskExecutor(workspace_id=workspace_id, host=host, last_seen_at=now))
            return
        except IntegrityError:
            executor = (await session.execute(stmt)).scalar_one()
    executor.last_seen_at = now
    await session.flush()


async def claim_next_remote_task(
    session: AsyncSession, workspace_id: uuid.UUID, host: str
) -> dict[str, Any]:
    """Entrega ao executor a próxima tarefa da fila. Dois pedidos nunca recebem a mesma."""
    from src.slices.dev_tasks.service import _notify_whatsapp, hydrate_dev_tasks_subtasks

    host = normalize_host(host)
    await _touch_executor(session, workspace_id, host)

    busy_code = (
        await session.execute(
            select(DevTask.code)
            .where(
                DevTask.workspace_id == workspace_id,
                DevTask.execution_host == host,
                DevTask.status == DevTaskStatus.IN_PROGRESS.value,
                DevTask.dispatch_status.in_([REMOTE_RUNNING, REMOTE_CANCELLING]),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if busy_code is not None:
        return {"task": None, "busy_with": busy_code}

    queue_filter = (
        DevTask.workspace_id == workspace_id,
        DevTask.execution_host == host,
        DevTask.status == DevTaskStatus.PLANNED.value,
        DevTask.dispatch_status == REMOTE_QUEUED,
    )
    queued = (
        await session.execute(select(DevTask.id, DevTask.priority, DevTask.dispatched_at).where(*queue_filter))
    ).all()
    now = datetime.now(UTC)
    for candidate in sorted(
        queued, key=lambda row: (_PRIORITY_ORDER.get(row.priority, 2), _aware(row.dispatched_at or now))
    ):
        run_id = uuid.uuid4()
        claimed = cast(
            CursorResult[Any],
            await session.execute(
                update(DevTask)
                .where(DevTask.id == candidate.id, *queue_filter)
                .values(
                    status=DevTaskStatus.IN_PROGRESS.value,
                    dispatch_status=REMOTE_RUNNING,
                    execution_run_id=run_id,
                    assigned_agent=REMOTE_AGENT_PROFILE,
                    dispatched_at=now,
                    executor_heartbeat_at=now,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            ),
        )
        if claimed.rowcount != 1:
            continue
        task = (
            await session.execute(
                select(DevTask).where(DevTask.id == candidate.id).execution_options(populate_existing=True)
            )
        ).scalar_one()
        session.add(
            DevTaskNote(
                task_id=task.id,
                author=host,
                note_type=DevTaskNoteType.PROGRESS.value,
                content=f"Execução iniciada no servidor {host} (4. Em Execução).",
            )
        )
        await session.flush()
        await session.refresh(task)
        await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
        await _notify_whatsapp(session, workspace_id, "in_progress", task)
        return {
            "task": {
                "run_id": str(run_id),
                "code": task.formatted_number,
                "title": task.title,
                "project_slug": task.project_slug,
                "agent_profile": task.agent_profile,
                "timeout_minutes": task.execution_timeout_minutes or DEFAULT_TIMEOUT_MINUTES,
                "prompt": task.execution_prompt_snapshot or "",
            }
        }
    return {"task": None}


def _parse_run_id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw).strip())
    except ValueError as exc:
        raise AppException(message="run_id inválido.", status_code=400) from exc


async def _get_run(
    session: AsyncSession, workspace_id: uuid.UUID, host: str, run_id: str
) -> DevTask | None:
    return (
        await session.execute(
            select(DevTask)
            .where(
                DevTask.workspace_id == workspace_id,
                DevTask.execution_host == host,
                DevTask.execution_run_id == _parse_run_id(run_id),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def heartbeat_remote_task(
    session: AsyncSession, workspace_id: uuid.UUID, host: str, run_id: str
) -> dict[str, str]:
    """Recebe o sinal de vida e responde o que o executor deve fazer com a sessão.

    `continue`: seguir. `cancel`: alguém pediu o cancelamento. `finished`: a tarefa já foi
    entregue ou encerrada. `lost`: esta execução não vale mais.
    """
    host = normalize_host(host)
    await _touch_executor(session, workspace_id, host)
    task = await _get_run(session, workspace_id, host, run_id)
    if task is None:
        return {"action": "lost"}
    if task.remote_state in ("running", "cancelling"):
        task.executor_heartbeat_at = datetime.now(UTC)
        await session.flush()
        return {"action": "cancel" if task.remote_state == "cancelling" else "continue"}
    if task.status in (DevTaskStatus.REVIEW.value, DevTaskStatus.COMPLETED.value):
        return {"action": "finished"}
    return {"action": "lost"}


async def _block(session: AsyncSession, task: DevTask, reason: str) -> None:
    from src.slices.dev_tasks.service import fail_dev_task

    await fail_dev_task(session, task.workspace_id, task.id, reason=reason, is_blocked=True)


async def finish_remote_task(
    session: AsyncSession, workspace_id: uuid.UUID, host: str, run_id: str, reason: str
) -> dict[str, str]:
    """O executor avisa que a sessão terminou. Sem entrega registrada, a tarefa fica bloqueada."""
    host = normalize_host(host)
    await _touch_executor(session, workspace_id, host)
    task = await _get_run(session, workspace_id, host, run_id)
    if task is None:
        raise NotFoundException(message="Execução não encontrada.")
    if task.remote_state == "cancelling":
        await _block(session, task, task.dispatch_error or "Execução cancelada.")
    elif task.remote_state == "running":
        await _block(session, task, reason.strip()[:1000] or "A sessão terminou sem entregar a tarefa.")
    return {"status": task.status}


async def sweep_remote_executions(session: AsyncSession) -> int:
    """Bloqueia execuções remotas que passaram do tempo máximo ou perderam o sinal do servidor."""
    now = datetime.now(UTC)
    running = (
        (
            await session.execute(
                select(DevTask)
                .where(
                    DevTask.status == DevTaskStatus.IN_PROGRESS.value,
                    DevTask.dispatch_status.in_([REMOTE_RUNNING, REMOTE_CANCELLING]),
                )
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    blocked = 0
    for task in running:
        started_at = _aware(task.dispatched_at or task.updated_at)
        last_signal = _aware(task.executor_heartbeat_at or started_at)
        limit = task.execution_timeout_minutes or DEFAULT_TIMEOUT_MINUTES
        if now - last_signal >= HEARTBEAT_LOST_AFTER:
            minutes = int(HEARTBEAT_LOST_AFTER.total_seconds() // 60)
            reason = f"O servidor {task.execution_host} parou de responder há mais de {minutes} minutos."
            if task.dispatch_status == REMOTE_CANCELLING:
                reason = f"{task.dispatch_error or 'Execução cancelada.'} {reason}"
        elif now - started_at >= timedelta(minutes=limit):
            reason = f"A execução passou do tempo máximo de {limit} minutos sem entrega."
        else:
            continue
        await _block(session, task, reason)
        blocked += 1
    return blocked
