from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.carroz.schemas import (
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
)
from src.slices.carroz.service import (
    _build_photo_response,
    add_vehicle_cost,
    attach_or_upload_vehicle_photo,
    create_vehicle,
    delete_vehicle,
    delete_vehicle_cost,
    delete_vehicle_photo,
    get_or_create_workspace_store,
    get_vehicle,
    list_vehicle_costs,
    list_vehicles,
    map_store_to_response,
    map_vehicle_to_response,
    update_vehicle,
    update_vehicle_photo,
    update_workspace_store,
)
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
) -> list[CarrozVehicleResponse]:
    _ = membership
    vehicles = await list_vehicles(
        session,
        workspace_id,
        status_filter=status_filter,
        q=q,
        brand=brand,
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
