from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db, release_db_connection
from src.core.errors import AppException
from src.core.ratelimit import check_rate_limit
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.carroz.schemas import (
    CarrozAdminStoreModerationRequest,
    CarrozAdminStoreRow,
    CarrozAssistedImportRequest,
    CarrozCatalogSyncDiffResponse,
    CarrozExternalFeedTestRequest,
    CarrozExternalFeedTestResponse,
    CarrozExternalPhotoBackfillRequest,
    CarrozExternalPhotoBackfillResponse,
    CarrozExternalSourceBatchCreate,
    CarrozExternalSourceBatchResponse,
    CarrozExternalSourceCreate,
    CarrozExternalSourceResponse,
    CarrozExternalSourceUpdate,
    CarrozExternalSyncCancelResponse,
    CarrozExternalSyncDispatchRequest,
    CarrozExternalSyncDispatchResponse,
    CarrozLeadCreate,
    CarrozLeadResponse,
    CarrozLeadUpdate,
    CarrozPessoaOptionResponse,
    CarrozProposalCreate,
    CarrozProposalResponse,
    CarrozProposalUpdate,
    CarrozPublicLeadCreate,
    CarrozPublicLeadResponse,
    CarrozPublicMarketplaceResponse,
    CarrozPublicSignupRequest,
    CarrozPublicSignupResponse,
    CarrozPublicStoreDetailResponse,
    CarrozPublicVehicleDetailResponse,
    CarrozSaleCreate,
    CarrozSaleResponse,
    CarrozStoreResponse,
    CarrozStoreUpdate,
    CarrozUserCreate,
    CarrozUserResetPasswordRequest,
    CarrozUserResponse,
    CarrozUserUpdate,
    CarrozVehicleCostCreate,
    CarrozVehicleCostResponse,
    CarrozVehicleCostsSummaryResponse,
    CarrozVehicleCreate,
    CarrozVehiclePhotoResponse,
    CarrozVehiclePhotoUpdate,
    CarrozVehicleResponse,
    CarrozVehicleUpdate,
    CatalogSyncDiffEventFilter,
    CatalogSyncDiffWindow,
    VehicleOriginFilter,
)
from src.slices.carroz.service import (
    _build_photo_response,
    add_vehicle_cost,
    admin_list_stores,
    admin_moderate_store,
    attach_or_upload_vehicle_photo,
    backfill_external_source_photos,
    cancel_external_source_sync,
    close_vehicle_sale,
    create_carroz_user,
    create_external_source,
    create_external_sources_batch,
    create_lead,
    create_proposal,
    create_vehicle,
    delete_carroz_user,
    delete_external_source,
    delete_lead,
    delete_vehicle,
    delete_vehicle_cost,
    delete_vehicle_photo,
    dispatch_external_source_sync,
    ensure_superuser,
    get_catalog_sync_diff,
    get_or_create_workspace_store,
    get_vehicle,
    list_carroz_pessoas,
    list_carroz_users,
    list_external_sources,
    list_leads,
    list_proposals,
    list_sales,
    list_vehicle_costs,
    list_vehicles,
    map_store_to_response,
    map_vehicle_to_response,
    reset_carroz_user_password,
    resolve_workspace_photo_file,
    resolve_workspace_store_logo_file,
    run_assisted_external_source_import,
    test_external_source_feed,
    update_carroz_user,
    update_external_source,
    update_lead,
    update_proposal,
    update_vehicle,
    update_vehicle_photo,
    update_workspace_store,
)
from src.slices.storage.core_io import build_efficient_file_response
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Carroz (Revendas & Veículos)"])


# ---------------------------------------------------------------------------
# Loja (Workspace)
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/store",
    response_model=CarrozStoreResponse,
    summary="Obter ou inicializar dados da revenda no workspace",
)
async def get_carroz_store_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozStoreResponse:
    _ = membership
    store = await get_or_create_workspace_store(session, workspace_id)
    return map_store_to_response(store)


@router.put(
    "/workspaces/{workspace_id}/carroz/store",
    response_model=CarrozStoreResponse,
    summary="Atualizar dados e slug da revenda",
)
async def update_carroz_store_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozStoreUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozStoreResponse:
    _ = membership
    store = await update_workspace_store(session, workspace_id, req)
    return map_store_to_response(store)


# ---------------------------------------------------------------------------
# Estoque de Veículos
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/vehicles",
    response_model=list[CarrozVehicleResponse],
    summary="Listar veículos do estoque da revenda",
)
async def list_carroz_vehicles_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    brand: str | None = Query(default=None),
    origin: VehicleOriginFilter | None = Query(default=None),
    external_source_id: uuid.UUID | None = Query(default=None),
) -> list[CarrozVehicleResponse]:
    vehicles = await list_vehicles(
        session,
        workspace_id,
        status_filter=status_filter,
        q=q,
        brand=brand,
        origin=origin,
        external_source_id=external_source_id,
    )
    include_financials = membership.role != WorkspaceRole.VIEWER
    return [map_vehicle_to_response(v, include_financials=include_financials) for v in vehicles]


@router.get(
    "/workspaces/{workspace_id}/carroz/catalog/sync-diff",
    response_model=CarrozCatalogSyncDiffResponse,
    summary="Listar novidades, alterações de preço e vendidos das sincronizações (Novos Carros)",
)
async def get_carroz_catalog_sync_diff_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    window: CatalogSyncDiffWindow = Query(default="last_sync"),
    event_type: CatalogSyncDiffEventFilter = Query(default="all"),
    origin: VehicleOriginFilter = Query(default="all"),
    source_id: uuid.UUID | None = Query(default=None),
) -> CarrozCatalogSyncDiffResponse:
    return await get_catalog_sync_diff(
        session,
        workspace_id,
        window=window,
        event_type=event_type,
        origin=origin,
        source_id=source_id,
        include_financials=membership.role != WorkspaceRole.VIEWER,
    )


@router.post(
    "/workspaces/{workspace_id}/carroz/vehicles",
    response_model=CarrozVehicleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar novo veículo no estoque",
)
async def create_carroz_vehicle_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozVehicleCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozVehicleResponse:
    _ = membership
    vehicle = await create_vehicle(session, workspace_id, req)
    return map_vehicle_to_response(vehicle)


@router.get(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}",
    response_model=CarrozVehicleResponse,
    summary="Obter detalhes do veículo",
)
async def get_carroz_vehicle_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozVehicleResponse:
    vehicle = await get_vehicle(session, workspace_id, vehicle_id)
    include_financials = membership.role != WorkspaceRole.VIEWER
    return map_vehicle_to_response(vehicle, include_financials=include_financials)


@router.patch(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}",
    response_model=CarrozVehicleResponse,
    summary="Atualizar veículo",
)
async def update_carroz_vehicle_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    req: CarrozVehicleUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozVehicleResponse:
    _ = membership
    vehicle = await update_vehicle(session, workspace_id, vehicle_id, req)
    return map_vehicle_to_response(vehicle)


@router.delete(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover veículo do estoque",
)
async def delete_carroz_vehicle_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_vehicle(session, workspace_id, vehicle_id)


# ---------------------------------------------------------------------------
# Galeria de Fotos
# ---------------------------------------------------------------------------


@router.post(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/photos",
    response_model=CarrozVehiclePhotoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Adicionar foto ao veículo (upload multipart ou stored_file_id)",
)
async def upload_carroz_vehicle_photo_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile | None = File(default=None),
    stored_file_id: uuid.UUID | None = Form(default=None),
    is_cover: bool = Form(default=False),
) -> CarrozVehiclePhotoResponse:
    _ = membership
    raw_bytes = await file.read() if file is not None else None
    photo = await attach_or_upload_vehicle_photo(
        session,
        workspace_id,
        vehicle_id,
        current_user.id,
        stored_file_id=stored_file_id,
        filename=file.filename if file is not None else None,
        content_type=file.content_type if file is not None else None,
        data=raw_bytes,
        is_cover=is_cover,
    )
    return _build_photo_response(photo, workspace_id)


@router.get(
    "/workspaces/{workspace_id}/carroz/photos/{photo_id}",
    summary="Servir foto autenticada de veículo da revenda",
)
async def get_carroz_workspace_photo_endpoint(
    workspace_id: uuid.UUID,
    photo_id: uuid.UUID,
    request: Request,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool = Query(default=False),
) -> Response:
    _ = membership
    stored_file = await resolve_workspace_photo_file(session, workspace_id, photo_id)
    if not thumb:
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        stored_file = await ensure_file_local_hydrated(session, stored_file, touch_access=True)
    response = build_efficient_file_response(
        request,
        stored_file,
        thumb=thumb,
        cache_control="private, max-age=604800",
    )
    await release_db_connection(session)
    return response


@router.get(
    "/workspaces/{workspace_id}/carroz/store/logo",
    summary="Servir logo autenticado da revenda",
)
async def get_carroz_workspace_store_logo_endpoint(
    workspace_id: uuid.UUID,
    request: Request,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    stored_file = await resolve_workspace_store_logo_file(session, workspace_id)
    from src.slices.storage.cloud_tier import ensure_file_local_hydrated

    stored_file = await ensure_file_local_hydrated(session, stored_file, touch_access=True)
    return build_efficient_file_response(
        request,
        stored_file,
        thumb=False,
        cache_control="private, max-age=604800",
    )


@router.patch(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/photos/{photo_id}",
    response_model=CarrozVehiclePhotoResponse,
    summary="Atualizar ordem ou foto de capa",
)
async def update_carroz_vehicle_photo_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    photo_id: uuid.UUID,
    req: CarrozVehiclePhotoUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozVehiclePhotoResponse:
    _ = membership
    photo = await update_vehicle_photo(session, workspace_id, vehicle_id, photo_id, req)
    return _build_photo_response(photo, workspace_id)


@router.delete(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/photos/{photo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover foto do veículo",
)
async def delete_carroz_vehicle_photo_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    photo_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_vehicle_photo(session, workspace_id, vehicle_id, photo_id)


# ---------------------------------------------------------------------------
# Custos e Margem do Veículo
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/costs",
    response_model=CarrozVehicleCostsSummaryResponse,
    summary="Listar custos e resumo de margem do veículo",
)
async def list_carroz_vehicle_costs_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozVehicleCostsSummaryResponse:
    _ = membership
    return await list_vehicle_costs(session, workspace_id, vehicle_id)


@router.post(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/costs",
    response_model=CarrozVehicleCostResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Lançar custo no veículo",
)
async def add_carroz_vehicle_cost_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    req: CarrozVehicleCostCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozVehicleCostResponse:
    _ = membership
    cost = await add_vehicle_cost(session, workspace_id, vehicle_id, req)
    return CarrozVehicleCostResponse.model_validate(cost)


@router.delete(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/costs/{cost_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover lançamento de custo do veículo",
)
async def delete_carroz_vehicle_cost_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    cost_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_vehicle_cost(session, workspace_id, vehicle_id, cost_id)


# ---------------------------------------------------------------------------
# Leads e Propostas
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/leads",
    response_model=list[CarrozLeadResponse],
    summary="Listar leads da revenda",
)
async def list_carroz_leads_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    stage: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[CarrozLeadResponse]:
    _ = membership
    return await list_leads(session, workspace_id, stage=stage, q=q)


@router.post(
    "/workspaces/{workspace_id}/carroz/leads",
    response_model=CarrozLeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar lead comercial",
)
async def create_carroz_lead_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozLeadCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozLeadResponse:
    _ = membership
    return await create_lead(session, workspace_id, req)


@router.patch(
    "/workspaces/{workspace_id}/carroz/leads/{lead_id}",
    response_model=CarrozLeadResponse,
    summary="Atualizar estágio ou dados do lead",
)
async def update_carroz_lead_endpoint(
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    req: CarrozLeadUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozLeadResponse:
    _ = membership
    return await update_lead(session, workspace_id, lead_id, req)


@router.delete(
    "/workspaces/{workspace_id}/carroz/leads/{lead_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir lead",
)
async def delete_carroz_lead_endpoint(
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_lead(session, workspace_id, lead_id)


@router.get(
    "/workspaces/{workspace_id}/carroz/proposals",
    response_model=list[CarrozProposalResponse],
    summary="Listar propostas comerciais da revenda",
)
async def list_carroz_proposals_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    vehicle_id: uuid.UUID | None = Query(default=None),
) -> list[CarrozProposalResponse]:
    _ = membership
    return await list_proposals(
        session,
        workspace_id,
        status_filter=status_filter,
        vehicle_id=vehicle_id,
    )


@router.post(
    "/workspaces/{workspace_id}/carroz/proposals",
    response_model=CarrozProposalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar proposta comercial",
)
async def create_carroz_proposal_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozProposalCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozProposalResponse:
    _ = membership
    return await create_proposal(session, workspace_id, req)


@router.patch(
    "/workspaces/{workspace_id}/carroz/proposals/{proposal_id}",
    response_model=CarrozProposalResponse,
    summary="Atualizar proposta comercial",
)
async def update_carroz_proposal_endpoint(
    workspace_id: uuid.UUID,
    proposal_id: uuid.UUID,
    req: CarrozProposalUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozProposalResponse:
    _ = membership
    return await update_proposal(session, workspace_id, proposal_id, req)


# ---------------------------------------------------------------------------
# Vendas e Troca Automática
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/sales",
    response_model=list[CarrozSaleResponse],
    summary="Listar vendas fechadas pela revenda",
)
async def list_carroz_sales_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[CarrozSaleResponse]:
    _ = membership
    return await list_sales(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/carroz/vehicles/{vehicle_id}/sell",
    response_model=CarrozSaleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Fechar venda de veículo (comissão fixa manual e entrada automática de troca)",
)
async def sell_carroz_vehicle_endpoint(
    workspace_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    req: CarrozSaleCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozSaleResponse:
    _ = membership
    return await close_vehicle_sale(session, workspace_id, vehicle_id, req)


# ---------------------------------------------------------------------------
# Vitrines Externas (Agêntico + Modo Intermediador Privado)
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/external-sources",
    response_model=list[CarrozExternalSourceResponse],
    summary="Listar vitrines externas configuradas na revenda",
)
async def list_carroz_external_sources_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[CarrozExternalSourceResponse]:
    _ = membership
    return await list_external_sources(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources",
    response_model=CarrozExternalSourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar vitrine externa e enfileirar captação no App Agêntico",
)
async def create_carroz_external_source_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozExternalSourceCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozExternalSourceResponse:
    _ = membership
    return await create_external_source(
        session, workspace_id, req, actor_user_id=current_user.id
    )


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/batch",
    response_model=CarrozExternalSourceBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar várias vitrines externas em lote e disparar fila do Agêntico",
)
async def batch_carroz_external_sources_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozExternalSourceBatchCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozExternalSourceBatchResponse:
    _ = membership
    return await create_external_sources_batch(
        session, workspace_id, req, actor_user_id=current_user.id
    )


@router.patch(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}",
    response_model=CarrozExternalSourceResponse,
    summary="Atualizar dados privados ou configurações de sincronização da vitrine externa",
)
async def update_carroz_external_source_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    req: CarrozExternalSourceUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozExternalSourceResponse:
    _ = membership
    return await update_external_source(session, workspace_id, source_id, req)


@router.delete(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover vitrine externa",
)
async def delete_carroz_external_source_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_external_source(session, workspace_id, source_id)


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}/sync",
    response_model=CarrozExternalSyncDispatchResponse,
    summary="Enfileirar sincronização sob demanda da vitrine externa (Worker HTTP ou Agêntico)",
)
async def sync_carroz_external_source_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: CarrozExternalSyncDispatchRequest | None = None,
) -> CarrozExternalSyncDispatchResponse:
    _ = membership
    return await dispatch_external_source_sync(
        session,
        workspace_id,
        source_id,
        agent_profile=req.agent_profile if req else None,
        actor_user_id=current_user.id,
        prefer_agent=bool(req.prefer_agent) if req else False,
    )


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}/cancel-sync",
    response_model=CarrozExternalSyncCancelResponse,
    summary="Cancelar e destravar sincronização em andamento ou na fila da vitrine externa",
)
async def cancel_carroz_external_source_sync_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozExternalSyncCancelResponse:
    _ = membership
    res = await cancel_external_source_sync(session, workspace_id, source_id)
    await session.commit()
    return res


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}/assisted-import",
    response_model=CarrozExternalSyncDispatchResponse,
    summary="Importar HTML (F12)/JSON/XML colado do navegador com fallback opcional para Agêntico",
)
async def assisted_import_carroz_external_source_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    req: CarrozAssistedImportRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozExternalSyncDispatchResponse:
    _ = membership
    return await run_assisted_external_source_import(
        session,
        workspace_id,
        source_id,
        raw_content=req.raw_content,
        raw_contents=req.raw_contents,
        agent_profile=req.agent_profile,
        actor_user_id=current_user.id,
        prefer_agent=req.prefer_agent,
    )


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}/backfill-photos",
    response_model=CarrozExternalPhotoBackfillResponse,
    summary="Reimportar fotos faltantes dos veículos ativos da vitrine externa",
)
async def backfill_carroz_external_source_photos_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: CarrozExternalPhotoBackfillRequest | None = None,
) -> CarrozExternalPhotoBackfillResponse:
    _ = membership
    res = await backfill_external_source_photos(
        session,
        workspace_id,
        source_id,
        actor_user_id=current_user.id,
        limit=req.limit if req else 100,
    )
    await session.commit()
    return res


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}/test-feed",
    response_model=CarrozExternalFeedTestResponse,
    summary="Testar leitura e prévia de feed oficial XML/JSON da vitrine sem gravar no banco",
)
async def test_carroz_external_source_feed_endpoint(
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: CarrozExternalFeedTestRequest | None = None,
) -> CarrozExternalFeedTestResponse:
    _ = membership
    return await test_external_source_feed(
        session,
        workspace_id,
        source_id,
        feed_url=req.feed_url if req else None,
    )


# ---------------------------------------------------------------------------
# Pessoas & Usuários Exclusivos do Carroz
# ---------------------------------------------------------------------------


@router.get(
    "/workspaces/{workspace_id}/carroz/pessoas",
    response_model=list[CarrozPessoaOptionResponse],
    summary="Listar pessoas do workspace para fechamento de venda no Carroz",
)
async def list_carroz_pessoas_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[CarrozPessoaOptionResponse]:
    _ = membership
    return await list_carroz_pessoas(session, workspace_id)


@router.get(
    "/workspaces/{workspace_id}/carroz/users",
    response_model=list[CarrozUserResponse],
    summary="Listar usuários restritos ao módulo Carroz",
)
async def list_carroz_users_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[CarrozUserResponse]:
    _ = membership
    return await list_carroz_users(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/carroz/users",
    response_model=CarrozUserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar usuário restrito exclusivamente ao módulo Carroz",
)
async def create_carroz_user_endpoint(
    workspace_id: uuid.UUID,
    req: CarrozUserCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozUserResponse:
    _ = membership
    return await create_carroz_user(session, workspace_id, req)


@router.patch(
    "/workspaces/{workspace_id}/carroz/users/{user_id}",
    response_model=CarrozUserResponse,
    summary="Atualizar perfil ou suspensão de usuário exclusivo do Carroz",
)
async def update_carroz_user_endpoint(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: CarrozUserUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozUserResponse:
    _ = membership
    return await update_carroz_user(session, workspace_id, user_id, req, current_user)


@router.post(
    "/workspaces/{workspace_id}/carroz/users/{user_id}/reset-password",
    response_model=CarrozUserResponse,
    summary="Redefinir senha de usuário exclusivo do Carroz",
)
async def reset_carroz_user_password_endpoint(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: CarrozUserResetPasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozUserResponse:
    _ = membership
    return await reset_carroz_user_password(session, workspace_id, user_id, req, current_user)


@router.delete(
    "/workspaces/{workspace_id}/carroz/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover usuário exclusivo do Carroz do workspace",
)
async def delete_carroz_user_endpoint(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_carroz_user(session, workspace_id, user_id)


# ---------------------------------------------------------------------------
# Vitrine Pública & Cadastro Self-Service (`/api/v1/public/carroz/*` — Desativados)
# ---------------------------------------------------------------------------


def _raise_carroz_public_disabled() -> None:
    raise AppException(
        message="O acesso público ao Carroz foi desativado. Utilize o painel autenticado.",
        status_code=status.HTTP_403_FORBIDDEN,
        code="CARROZ_PUBLIC_DISABLED",
    )


@router.get(
    "/public/carroz/marketplace",
    response_model=CarrozPublicMarketplaceResponse,
    summary="Marketplace público Carroz (desativado)",
)
async def public_carroz_marketplace_endpoint(
    q: str | None = Query(default=None),
    brand: str | None = Query(default=None),
    city: str | None = Query(default=None),
    state: str | None = Query(default=None),
    min_price_cents: int | None = Query(default=None, ge=0),
    max_price_cents: int | None = Query(default=None, ge=0),
    min_year: int | None = Query(default=None, ge=1900),
    max_year: int | None = Query(default=None, le=2100),
    sort: str = Query(default="recent"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=60),
) -> CarrozPublicMarketplaceResponse:
    _ = (q, brand, city, state, min_price_cents, max_price_cents, min_year, max_year, sort, page, page_size)
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


@router.get(
    "/public/carroz/stores/{slug}",
    response_model=CarrozPublicStoreDetailResponse,
    summary="Vitrine pública exclusiva da revenda (desativada)",
)
async def public_carroz_store_endpoint(slug: str) -> CarrozPublicStoreDetailResponse:
    _ = slug
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


@router.get(
    "/public/carroz/stores/{slug}/vehicles/{vehicle_slug}",
    response_model=CarrozPublicVehicleDetailResponse,
    summary="Detalhe público do veículo (desativado)",
)
async def public_carroz_vehicle_detail_endpoint(
    slug: str,
    vehicle_slug: str,
) -> CarrozPublicVehicleDetailResponse:
    _ = (slug, vehicle_slug)
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


@router.get(
    "/public/carroz/photos/{photo_id}",
    summary="Servir foto pública de veículo (desativado)",
)
async def public_carroz_photo_endpoint(
    photo_id: uuid.UUID,
    thumb: bool = Query(default=False),
) -> Response:
    _ = (photo_id, thumb)
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


@router.get(
    "/public/carroz/stores/{slug}/logo",
    summary="Servir logo público de revenda (desativado)",
)
async def public_carroz_store_logo_endpoint(slug: str) -> Response:
    _ = slug
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


@router.post(
    "/public/carroz/leads",
    response_model=CarrozPublicLeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar interesse ou proposta pela vitrine pública (desativado)",
    dependencies=[
        Depends(check_rate_limit(requests=30, window_seconds=60, by="ip", action="carroz_public_lead"))
    ],
)
async def public_carroz_lead_endpoint(req: CarrozPublicLeadCreate) -> CarrozPublicLeadResponse:
    _ = req
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


@router.post(
    "/public/carroz/signup",
    response_model=CarrozPublicSignupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastro self-service de nova revenda (desativado)",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="carroz_public_signup"))
    ],
)
async def public_carroz_signup_endpoint(req: CarrozPublicSignupRequest) -> CarrozPublicSignupResponse:
    _ = req
    _raise_carroz_public_disabled()
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# Moderação Superadmin (`/api/v1/admin/carroz/stores`)
# ---------------------------------------------------------------------------


@router.get(
    "/admin/carroz/stores",
    response_model=list[CarrozAdminStoreRow],
    summary="Listar todas as revendas Carroz para moderação (Superadmin)",
)
async def admin_list_carroz_stores_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[CarrozAdminStoreRow]:
    ensure_superuser(bool(current_user.is_superuser))
    return await admin_list_stores(session)


@router.post(
    "/admin/carroz/stores/{store_id}/suspend",
    response_model=CarrozStoreResponse,
    summary="Suspender revenda infratora (Superadmin)",
)
async def admin_suspend_carroz_store_endpoint(
    store_id: uuid.UUID,
    req: CarrozAdminStoreModerationRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozStoreResponse:
    ensure_superuser(bool(current_user.is_superuser))
    store = await admin_moderate_store(session, store_id, suspend=True, reason=req.reason)
    return map_store_to_response(store)


@router.post(
    "/admin/carroz/stores/{store_id}/activate",
    response_model=CarrozStoreResponse,
    summary="Reativar revenda suspensa (Superadmin)",
)
async def admin_activate_carroz_store_endpoint(
    store_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozStoreResponse:
    ensure_superuser(bool(current_user.is_superuser))
    store = await admin_moderate_store(session, store_id, suspend=False)
    return map_store_to_response(store)
