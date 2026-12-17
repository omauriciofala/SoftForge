from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.ratelimit import check_rate_limit
from src.slices.auth.cookies import set_auth_cookies
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.carroz.schemas import (
    CarrozAdminStoreModerationRequest,
    CarrozAdminStoreRow,
    CarrozAssistedImportRequest,
    CarrozExternalPhotoBackfillRequest,
    CarrozExternalPhotoBackfillResponse,
    CarrozExternalSourceBatchCreate,
    CarrozExternalSourceBatchResponse,
    CarrozExternalSourceCreate,
    CarrozExternalSourceResponse,
    CarrozExternalSourceUpdate,
    CarrozExternalSyncDispatchRequest,
    CarrozExternalSyncDispatchResponse,
    CarrozLeadCreate,
    CarrozLeadResponse,
    CarrozLeadUpdate,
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
    CarrozVehicleCostCreate,
    CarrozVehicleCostResponse,
    CarrozVehicleCostsSummaryResponse,
    CarrozVehicleCreate,
    CarrozVehiclePhotoResponse,
    CarrozVehiclePhotoUpdate,
    CarrozVehicleResponse,
    CarrozVehicleUpdate,
    VehicleOriginFilter,
)
from src.slices.carroz.service import (
    _build_photo_response,
    add_vehicle_cost,
    admin_list_stores,
    admin_moderate_store,
    attach_or_upload_vehicle_photo,
    backfill_external_source_photos,
    close_vehicle_sale,
    create_external_source,
    create_external_sources_batch,
    create_lead,
    create_proposal,
    create_public_lead,
    create_vehicle,
    delete_external_source,
    delete_lead,
    delete_vehicle,
    delete_vehicle_cost,
    delete_vehicle_photo,
    dispatch_external_source_sync,
    ensure_superuser,
    get_or_create_workspace_store,
    get_public_marketplace,
    get_public_store_detail,
    get_public_vehicle_detail,
    get_vehicle,
    list_external_sources,
    list_leads,
    list_proposals,
    list_sales,
    list_vehicle_costs,
    list_vehicles,
    map_store_to_response,
    map_vehicle_to_response,
    public_signup_store,
    resolve_public_photo_file,
    resolve_public_store_logo_file,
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
    _ = membership
    vehicles = await list_vehicles(
        session,
        workspace_id,
        status_filter=status_filter,
        q=q,
        brand=brand,
        origin=origin,
        external_source_id=external_source_id,
    )
    return [map_vehicle_to_response(v) for v in vehicles]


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
    _ = membership
    vehicle = await get_vehicle(session, workspace_id, vehicle_id)
    return map_vehicle_to_response(vehicle)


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
    return _build_photo_response(photo)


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
    return _build_photo_response(photo)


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
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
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
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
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
    summary="Enfileirar sincronização sob demanda da vitrine externa no App Agêntico",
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
    )


@router.post(
    "/workspaces/{workspace_id}/carroz/external-sources/{source_id}/assisted-import",
    response_model=CarrozExternalSyncDispatchResponse,
    summary="Enviar HTML/JSON colado do navegador para importação assistida no Agêntico",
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
    return await dispatch_external_source_sync(
        session,
        workspace_id,
        source_id,
        agent_profile=req.agent_profile,
        actor_user_id=current_user.id,
        assisted_content=req.raw_content,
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


# ---------------------------------------------------------------------------
# Vitrine Pública & Cadastro Self-Service (`/api/v1/public/carroz/*`)
# ---------------------------------------------------------------------------


@router.get(
    "/public/carroz/marketplace",
    response_model=CarrozPublicMarketplaceResponse,
    summary="Marketplace público Carroz (todas as revendas ativas)",
)
async def public_carroz_marketplace_endpoint(
    session: Annotated[AsyncSession, Depends(get_db)],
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
    return await get_public_marketplace(
        session,
        q=q,
        brand=brand,
        city=city,
        state=state,
        min_price_cents=min_price_cents,
        max_price_cents=max_price_cents,
        min_year=min_year,
        max_year=max_year,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/public/carroz/stores/{slug}",
    response_model=CarrozPublicStoreDetailResponse,
    summary="Vitrine pública exclusiva da revenda",
)
async def public_carroz_store_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozPublicStoreDetailResponse:
    return await get_public_store_detail(session, slug)


@router.get(
    "/public/carroz/stores/{slug}/vehicles/{vehicle_slug}",
    response_model=CarrozPublicVehicleDetailResponse,
    summary="Detalhe público do veículo",
)
async def public_carroz_vehicle_detail_endpoint(
    slug: str,
    vehicle_slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozPublicVehicleDetailResponse:
    return await get_public_vehicle_detail(session, slug, vehicle_slug)


@router.get(
    "/public/carroz/photos/{photo_id}",
    summary="Servir foto pública de veículo de revenda ativa",
)
async def public_carroz_photo_endpoint(
    photo_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool = Query(default=False),
) -> Response:
    stored_file = await resolve_public_photo_file(session, photo_id)
    if not thumb:
        from src.slices.storage.cloud_tier import ensure_file_local_hydrated

        stored_file = await ensure_file_local_hydrated(session, stored_file, touch_access=True)
    return build_efficient_file_response(
        request,
        stored_file,
        thumb=thumb,
        cache_control="public, max-age=604800",
    )


@router.get(
    "/public/carroz/stores/{slug}/logo",
    summary="Servir logo público de revenda ativa",
)
async def public_carroz_store_logo_endpoint(
    slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    stored_file = await resolve_public_store_logo_file(session, slug)
    from src.slices.storage.cloud_tier import ensure_file_local_hydrated

    stored_file = await ensure_file_local_hydrated(session, stored_file, touch_access=True)
    return build_efficient_file_response(
        request,
        stored_file,
        thumb=False,
        cache_control="public, max-age=604800",
    )


@router.post(
    "/public/carroz/leads",
    response_model=CarrozPublicLeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar interesse ou proposta pela vitrine pública",
    dependencies=[
        Depends(check_rate_limit(requests=30, window_seconds=60, by="ip", action="carroz_public_lead"))
    ],
)
async def public_carroz_lead_endpoint(
    req: CarrozPublicLeadCreate,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozPublicLeadResponse:
    return await create_public_lead(session, req)


@router.post(
    "/public/carroz/signup",
    response_model=CarrozPublicSignupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastro self-service de nova revenda com publicação imediata",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="carroz_public_signup"))
    ],
)
async def public_carroz_signup_endpoint(
    req: CarrozPublicSignupRequest,
    response: Response,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CarrozPublicSignupResponse:
    tokens, workspace_id, workspace_slug, store = await public_signup_store(
        session,
        full_name=req.full_name,
        email=req.email,
        password=req.password,
        store_name=req.store_name,
        store_slug=req.store_slug,
        whatsapp=req.whatsapp,
        city=req.city,
        state=req.state,
        cnpj=req.cnpj,
    )
    set_auth_cookies(response, request, tokens)
    return CarrozPublicSignupResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        workspace_id=workspace_id,
        workspace_slug=workspace_slug,
        store=map_store_to_response(store),
    )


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
