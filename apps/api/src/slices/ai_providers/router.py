import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.ai_providers.drivers import list_driver_descriptors
from src.slices.ai_providers.schemas import (
    AiCapabilityLiteral,
    AiCapabilityRouteResponse,
    AiCapabilityRouteUpsert,
    AiCatalogResponse,
    AiConnectionTestResponse,
    AiDriverInfoResponse,
    AiProviderConnectionCreate,
    AiProviderConnectionResponse,
    AiProviderConnectionUpdate,
    AiProviderModelCreate,
    AiProviderModelResponse,
    AiProviderModelUpdate,
    AiSyncModelsResponse,
    AiUsageSummaryResponse,
)
from src.slices.ai_providers.service import (
    create_connection,
    create_manual_model,
    delete_connection,
    delete_model,
    get_public_catalog,
    get_usage_summary,
    list_capability_routes,
    list_connections,
    list_models,
    sync_connection_models,
    test_connection,
    update_connection,
    update_model,
    upsert_capability_route,
)
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/ai-providers",
    tags=["Provedores de IA"],
)


@router.get(
    "/drivers",
    response_model=list[AiDriverInfoResponse],
    summary="Listar drivers nativos de provedores de IA suportados",
)
async def get_drivers_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> list[AiDriverInfoResponse]:
    _ = workspace_id
    return list_driver_descriptors()


@router.get(
    "/catalog",
    response_model=AiCatalogResponse,
    summary="Consultar catálogo ativo de modelos e capacidades configuradas (sem expor chaves)",
)
async def get_catalog_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    capability: AiCapabilityLiteral | None = Query(
        default=None,
        description="Filtra os modelos ativos retornados pela capacidade informada (ex.: chat, audio_transcription).",
    ),
) -> AiCatalogResponse:
    return await get_public_catalog(session, workspace_id, capability=capability)


@router.get(
    "/connections",
    response_model=list[AiProviderConnectionResponse],
    summary="Listar conexões de provedores de IA do Workspace",
)
async def list_connections_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[AiProviderConnectionResponse]:
    return await list_connections(session, workspace_id)


@router.post(
    "/connections",
    response_model=AiProviderConnectionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar nova conexão de provedor de IA (chave cifrada em repouso)",
)
async def create_connection_endpoint(
    workspace_id: uuid.UUID,
    req: AiProviderConnectionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiProviderConnectionResponse:
    return await create_connection(
        session,
        workspace_id,
        req,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )


@router.patch(
    "/connections/{connection_id}",
    response_model=AiProviderConnectionResponse,
    summary="Atualizar conexão de provedor de IA",
)
async def update_connection_endpoint(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    req: AiProviderConnectionUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiProviderConnectionResponse:
    return await update_connection(
        session,
        workspace_id,
        connection_id,
        req,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )


@router.delete(
    "/connections/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir conexão de provedor de IA",
)
async def delete_connection_endpoint(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await delete_connection(
        session,
        workspace_id,
        connection_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/connections/{connection_id}/test",
    response_model=AiConnectionTestResponse,
    summary="Testar conectividade de uma conexão de provedor de IA",
)
async def test_connection_endpoint(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiConnectionTestResponse:
    return await test_connection(session, workspace_id, connection_id)


@router.post(
    "/connections/{connection_id}/sync-models",
    response_model=AiSyncModelsResponse,
    summary="Sincronizar catálogo de modelos via `/models` do provedor",
)
async def sync_connection_models_endpoint(
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiSyncModelsResponse:
    return await sync_connection_models(session, workspace_id, connection_id)


@router.get(
    "/models",
    response_model=list[AiProviderModelResponse],
    summary="Listar modelos descobertos e cadastrados no Workspace",
)
async def list_models_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    connection_id: uuid.UUID | None = Query(default=None),
    capability: str | None = Query(default=None),
    enabled_only: bool = Query(default=False),
) -> list[AiProviderModelResponse]:
    return await list_models(
        session,
        workspace_id,
        connection_id=connection_id,
        capability=capability,
        enabled_only=enabled_only,
    )


@router.post(
    "/models",
    response_model=AiProviderModelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar modelo manualmente em uma conexão",
)
async def create_model_endpoint(
    workspace_id: uuid.UUID,
    req: AiProviderModelCreate,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiProviderModelResponse:
    return await create_manual_model(session, workspace_id, req)


@router.patch(
    "/models/{model_record_id}",
    response_model=AiProviderModelResponse,
    summary="Atualizar status ou capacidades de um modelo",
)
async def update_model_endpoint(
    workspace_id: uuid.UUID,
    model_record_id: uuid.UUID,
    req: AiProviderModelUpdate,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiProviderModelResponse:
    return await update_model(session, workspace_id, model_record_id, req)


@router.delete(
    "/models/{model_record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover modelo cadastrado",
)
async def delete_model_endpoint(
    workspace_id: uuid.UUID,
    model_record_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await delete_model(session, workspace_id, model_record_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/routes",
    response_model=list[AiCapabilityRouteResponse],
    summary="Listar rotas por capacidade (chat, audio_transcription, fast_task, embeddings)",
)
async def list_routes_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[AiCapabilityRouteResponse]:
    return await list_capability_routes(session, workspace_id)


@router.put(
    "/routes/{capability}",
    response_model=AiCapabilityRouteResponse,
    summary="Configurar provedor primário e fallback para uma capacidade de IA",
)
async def upsert_route_endpoint(
    workspace_id: uuid.UUID,
    capability: AiCapabilityLiteral,
    req: AiCapabilityRouteUpsert,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiCapabilityRouteResponse:
    return await upsert_capability_route(
        session,
        workspace_id,
        capability,
        req,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )


@router.get(
    "/usage",
    response_model=AiUsageSummaryResponse,
    summary="Consultar telemetria de uso, tokens, tempo de áudio, custos e erros de IA",
)
async def get_usage_endpoint(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    capability: str | None = Query(default=None),
    source_module: str | None = Query(default=None),
) -> AiUsageSummaryResponse:
    return await get_usage_summary(
        session,
        workspace_id,
        limit=limit,
        capability=capability,
        source_module=source_module,
    )
