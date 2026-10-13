import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.audit.schemas import (
    AuditLogListResponse,
    AuditLogResponse,
    SystemIncidentListResponse,
    SystemIncidentResponse,
)
from src.slices.audit.service import (
    get_system_incident,
    list_audit_logs,
    list_system_incidents,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(prefix="/workspaces", tags=["Auditoria & Compliance"])


@router.get(
    "/{workspace_id}/audit-logs",
    response_model=AuditLogListResponse,
    summary="Listar trilha de auditoria do Workspace",
    description="Retorna o histórico imutável de eventos operacionais e de segurança. Requer papel mínimo de Administrador.",
)
async def get_workspace_audit_logs(
    workspace_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    _member: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.ADMIN)),
    ],
    action: str | None = Query(None, description="Filtrar por nome da ação (ex: project.created)"),
    resource_type: str | None = Query(None, description="Filtrar por tipo de recurso (ex: project)"),
    user_id: uuid.UUID | None = Query(None, description="Filtrar por autor da ação"),
    page: int = Query(1, ge=1, description="Número da página"),
    page_size: int = Query(20, ge=1, le=100, description="Itens por página"),
) -> AuditLogListResponse:
    items, total = await list_audit_logs(
        session=session,
        workspace_id=workspace_id,
        action=action,
        resource_type=resource_type,
        user_id=user_id,
        page=page,
        page_size=page_size,
    )
    return AuditLogListResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{workspace_id}/incidents",
    response_model=SystemIncidentListResponse,
    summary="Listar incidentes técnicos e falhas capturadas pelo Flight Recorder",
    description="Retorna incidentes de erros 500 e requisições lentas (>1s) com histórico de logs. Requer Administrador.",
)
async def get_workspace_incidents(
    workspace_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    _member: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.ADMIN)),
    ],
    incident_type: str | None = Query(None, description="Filtrar por tipo (ex: EXCEPTION_500, SLOW_REQUEST)"),
    status_code: int | None = Query(None, description="Filtrar por código HTTP de erro (ex: 500)"),
    page: int = Query(1, ge=1, description="Número da página"),
    page_size: int = Query(20, ge=1, le=100, description="Itens por página"),
) -> SystemIncidentListResponse:
    items, total = await list_system_incidents(
        session=session,
        workspace_id=workspace_id,
        incident_type=incident_type,
        status_code=status_code,
        page=page,
        page_size=page_size,
    )
    return SystemIncidentListResponse(
        items=[SystemIncidentResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{workspace_id}/incidents/{incident_id}",
    response_model=SystemIncidentResponse,
    summary="Obter detalhes e dump de logs de um incidente técnico",
    description="Retorna o relatório completo do incidente com o ring buffer de logs coletado antes da falha.",
)
async def get_workspace_incident_detail(
    workspace_id: uuid.UUID,
    incident_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    _member: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.ADMIN)),
    ],
) -> SystemIncidentResponse:
    incident = await get_system_incident(
        session=session,
        incident_id=incident_id,
        workspace_id=workspace_id,
    )
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incidente '{incident_id}' não encontrado neste workspace.",
        )
    return SystemIncidentResponse.model_validate(incident)
