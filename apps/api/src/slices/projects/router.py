import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.billing.dependencies import check_quota
from src.slices.projects.schemas import (
    PaginatedProjectsResponse,
    ProjectCreate,
    ProjectKindLiteral,
    ProjectResponse,
    ProjectStatusLiteral,
    ProjectUpdate,
)
from src.slices.projects.service import (
    create_project,
    delete_project,
    get_project,
    list_projects,
    update_project,
)
from src.slices.webhooks.service import trigger_webhook_event
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(prefix="/workspaces/{workspace_id}/projects", tags=["Projetos"])


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo projeto",
    description="Cria um novo projeto (Hub de Contexto de Código & Produto) no workspace. Requer Membro.",
    dependencies=[Depends(check_quota("projects"))],
)
async def create(
    workspace_id: uuid.UUID,
    req: ProjectCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> ProjectResponse:
    _ = membership
    project = await create_project(session, workspace_id, current_user.id, req)
    await log_audit_event(
        action="project.created",
        resource_type="project",
        resource_id=str(project.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="project.created",
        payload={
            "project_id": str(project.id),
            "slug": project.slug,
            "name": project.name,
            "kind": project.kind,
            "domain": project.domain,
            "created_by": str(current_user.id),
            "workspace_id": str(workspace_id),
        },
    )
    return project


@router.get(
    "",
    response_model=PaginatedProjectsResponse,
    summary="Listar projetos do workspace",
    description="Lista projetos com suporte a busca, filtros de tipo/status e contagem de DevTasks vinculadas.",
)
async def list_all(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    search: str | None = Query(default=None, description="Busca por nome, slug, domínio ou stack"),
    kind: ProjectKindLiteral | None = Query(default=None, description="Filtrar por tipo de projeto"),
    status_filter: ProjectStatusLiteral | None = Query(
        default=None, alias="status", description="Filtrar por status do projeto"
    ),
    include_archived: bool = Query(default=False, description="Incluir projetos arquivados"),
    limit: int = Query(default=20, ge=1, le=100, description="Quantidade por página"),
    offset: int = Query(default=0, ge=0, description="Deslocamento para paginação"),
) -> PaginatedProjectsResponse:
    _ = membership
    return await list_projects(
        session=session,
        workspace_id=workspace_id,
        search=search,
        kind=kind,
        status=status_filter,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Obter detalhes de um projeto",
    description="Retorna metadados técnicos e resumo de DevTasks do projeto por ID. Requer Viewer.",
)
async def get_by_id(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectResponse:
    _ = membership
    return await get_project(session, workspace_id, project_id)


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Atualizar dados de um projeto",
    description="Atualização parcial de contexto técnico, caminhos DEV/PROD, domínio, stack ou status. Requer Membro.",
)
async def update(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    req: ProjectUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectResponse:
    _ = membership
    return await update_project(session, workspace_id, project_id, req)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir projeto",
    description="Remove o projeto preservando as DevTasks associadas (project_id desvinculado via SET NULL). Requer Admin.",
)
async def delete_item(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_project(session, workspace_id, project_id)
