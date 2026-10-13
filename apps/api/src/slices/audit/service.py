import uuid
from typing import Any

from fastapi import Request
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.flight_recorder import sanitize_data
from src.core.queue import get_queue
from src.slices.audit.models import AuditLog, SystemIncident


async def log_audit_event(
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    workspace_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | str | None = None,
    user_email: str | None = None,
    request: Request | None = None,
) -> str | None:
    """Enfileira de forma assíncrona um evento de auditoria com latência zero para a requisição."""
    ip_address = None
    user_agent = None

    if request:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            ip_address = forwarded_for.split(",")[0].strip()
        elif request.client:
            ip_address = request.client.host

        user_agent = request.headers.get("user-agent")

    queue = await get_queue()
    try:
        job_id = await queue.enqueue(
            "record_audit_log_task",
            workspace_id=str(workspace_id) if workspace_id else None,
            user_id=str(user_id) if user_id else None,
            user_email=user_email,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id else None,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return job_id
    except Exception as exc:
        logger.warning(f"[Audit] Falha ao enfileirar log de auditoria ({exc}). Continuando sem bloqueio.")
        return None


async def list_audit_logs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    action: str | None = None,
    resource_type: str | None = None,
    user_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AuditLog], int]:
    """Consulta paginada da trilha imutável de auditoria de um workspace."""
    base_query = select(AuditLog).where(AuditLog.workspace_id == workspace_id)

    if action:
        base_query = base_query.where(AuditLog.action == action)
    if resource_type:
        base_query = base_query.where(AuditLog.resource_type == resource_type)
    if user_id:
        base_query = base_query.where(AuditLog.user_id == user_id)

    # Contagem total
    count_query = select(func.count()).select_from(base_query.subquery())
    total_result = await session.execute(count_query)
    total = total_result.scalar_one()

    # Paginação ordenada do mais recente para o mais antigo
    query = (
        base_query.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await session.execute(query)
    items = list(result.scalars().all())

    return items, total


async def create_system_incident(
    session: AsyncSession,
    incident_id: str,
    incident_type: str,
    status_code: int,
    duration_ms: float,
    method: str,
    path: str,
    flight_logs: list[dict[str, Any]],
    request_id: str | None = None,
    error_type: str | None = None,
    error_message: str | None = None,
    traceback: str | None = None,
    workspace_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> SystemIncident:
    """Cria e persiste um incidente do Flight Recorder com sanitização estrita."""
    sanitized_logs = sanitize_data(flight_logs)
    sanitized_error = sanitize_data(error_message) if error_message else None
    sanitized_tb = sanitize_data(traceback) if traceback else None

    incident = SystemIncident(
        incident_id=incident_id,
        request_id=request_id,
        incident_type=incident_type,
        status_code=status_code,
        duration_ms=round(duration_ms, 2),
        method=method,
        path=path,
        error_type=error_type,
        error_message=sanitized_error,
        traceback=sanitized_tb,
        flight_logs=sanitized_logs,
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.add(incident)
    await session.commit()
    await session.refresh(incident)
    return incident


async def record_incident_async(incident_data: dict[str, Any]) -> str | None:
    """Tenta enfileirar o incidente na fila assíncrona; em caso de falha ou teste, persiste diretamente."""
    try:
        queue = await get_queue()
        job_id = await queue.enqueue("record_system_incident_task", incident_data=incident_data)
        return job_id
    except Exception:
        # Fallback direto via sessão assíncrona para não perder incidentes críticos
        try:
            async with AsyncSessionLocal() as session:
                ws_id = incident_data.get("workspace_id")
                u_id = incident_data.get("user_id")
                await create_system_incident(
                    session=session,
                    incident_id=incident_data["incident_id"],
                    incident_type=incident_data["incident_type"],
                    status_code=incident_data["status_code"],
                    duration_ms=incident_data["duration_ms"],
                    method=incident_data["method"],
                    path=incident_data["path"],
                    flight_logs=incident_data.get("flight_logs", []),
                    request_id=incident_data.get("request_id"),
                    error_type=incident_data.get("error_type"),
                    error_message=incident_data.get("error_message"),
                    traceback=incident_data.get("traceback"),
                    workspace_id=uuid.UUID(str(ws_id)) if ws_id else None,
                    user_id=uuid.UUID(str(u_id)) if u_id else None,
                    user_email=incident_data.get("user_email"),
                    ip_address=incident_data.get("ip_address"),
                    user_agent=incident_data.get("user_agent"),
                )
            return incident_data["incident_id"]
        except Exception as exc:
            logger.error(f"[FlightRecorder] Falha ao persistir incidente no banco: {exc}")
            return None


async def list_system_incidents(
    session: AsyncSession,
    workspace_id: uuid.UUID | None = None,
    incident_type: str | None = None,
    status_code: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[SystemIncident], int]:
    """Lista incidentes registrados com paginação e filtros opcionais."""
    base_query = select(SystemIncident)
    if workspace_id:
        base_query = base_query.where(SystemIncident.workspace_id == workspace_id)
    if incident_type:
        base_query = base_query.where(SystemIncident.incident_type == incident_type)
    if status_code:
        base_query = base_query.where(SystemIncident.status_code == status_code)

    count_query = select(func.count()).select_from(base_query.subquery())
    total_result = await session.execute(count_query)
    total = total_result.scalar_one()

    query = (
        base_query.order_by(SystemIncident.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await session.execute(query)
    items = list(result.scalars().all())
    return items, total


async def get_system_incident(
    session: AsyncSession,
    incident_id: str,
    workspace_id: uuid.UUID | None = None,
) -> SystemIncident | None:
    """Busca os detalhes de um incidente específico por seu código amigável."""
    query = select(SystemIncident).where(SystemIncident.incident_id == incident_id)
    if workspace_id:
        query = query.where(SystemIncident.workspace_id == workspace_id)
    result = await session.execute(query)
    return result.scalar_one_or_none()
