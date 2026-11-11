import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.audit.schemas import (
    AuditLogListResponse,
    AuditLogResponse,
    ObserverReportListResponse,
    ObserverReportResponse,
    ObserverRunRequest,
    SystemIncidentListResponse,
    SystemIncidentResponse,
)
from src.slices.audit.service import (
    get_system_incident,
    list_audit_logs,
    list_observer_reports,
    list_system_incidents,
    resolve_observer_report,
    run_observer_scan,
)
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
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


@router.get(
    "/{workspace_id}/observer/reports",
    response_model=ObserverReportListResponse,
    summary="Listar histórico de relatórios do Observador (Produção + Dev + Guardrails)",
    description="Retorna os relatórios executados pelo Observador do SoftForge e o relatório consolidado mais recente.",
)
async def get_workspace_observer_reports(
    workspace_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    _member: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.ADMIN)),
    ],
    limit: int = Query(25, ge=1, le=100, description="Quantidade máxima de relatórios no histórico"),
) -> ObserverReportListResponse:
    items, total = await list_observer_reports(
        session=session,
        workspace_id=workspace_id,
        limit=limit,
    )
    validated = [ObserverReportResponse.model_validate(item) for item in items]
    return ObserverReportListResponse(
        items=validated,
        total=total,
        latest=validated[0] if validated else None,
    )


@router.post(
    "/{workspace_id}/observer/run",
    response_model=ObserverReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Executar Observação ao vivo (Produção + Dev + Guardrails)",
    description="Dispara sob demanda a varredura unificada do Observador (/observa-softforge.redepronta.com), persistindo o relatório no histórico.",
)
async def post_workspace_observer_run(
    workspace_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.ADMIN)),
    ],
    payload: ObserverRunRequest | None = None,
) -> ObserverReportResponse:
    trigger_src = payload.trigger_source if payload else "manual_ui"
    report = await run_observer_scan(
        session=session,
        workspace_id=workspace_id,
        triggered_by_user_id=current_user.id,
        triggered_by_email=current_user.email,
        trigger_source=trigger_src,
    )
    return ObserverReportResponse.model_validate(report)


@router.post(
    "/{workspace_id}/observer/reports/{report_id}/resolve",
    response_model=ObserverReportResponse,
    summary="Marcar execução do Observador como resolvida",
    description="Atualiza o status de uma execução do Observador para Resolvido, movendo-a da aba Atuais para Resolvidos.",
)
async def post_workspace_observer_report_resolve(
    workspace_id: uuid.UUID,
    report_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.ADMIN)),
    ],
) -> ObserverReportResponse:
    report = await resolve_observer_report(
        session=session,
        workspace_id=workspace_id,
        report_id=report_id,
        resolved_by_email=current_user.email,
    )
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Relatório do Observador não encontrado neste workspace.",
        )
    return ObserverReportResponse.model_validate(report)
