"""Router raiz da fatia opcional `design_studio` (auto-descoberto por `src/core/discovery.py`)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.design_studio.dev_bridge_router import dev_bridge_router
from src.slices.design_studio.schemas import (
    DesignBlockCreate,
    DesignBlockResponse,
    DesignBlueprintCreate,
    DesignBlueprintResponse,
    DesignBlueprintUpdate,
)
from src.slices.design_studio.service import (
    create_blueprint,
    delete_block,
    delete_blueprint,
    list_blocks,
    list_blueprints,
    resolve_blueprint,
    update_blueprint,
    upsert_block,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

studio_router = APIRouter(
    prefix="/workspaces/{workspace_id}/design-studio",
    tags=["Design Studio"],
)


@studio_router.get("/blueprints", response_model=list[DesignBlueprintResponse])
async def list_workspace_blueprints(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    design_system: str | None = None,
) -> list[DesignBlueprintResponse]:
    items = await list_blueprints(session, workspace_id=workspace_id, design_system=design_system)
    return [DesignBlueprintResponse.model_validate(item) for item in items]


@studio_router.post(
    "/blueprints",
    response_model=DesignBlueprintResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workspace_blueprint(
    workspace_id: uuid.UUID,
    body: DesignBlueprintCreate,
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DesignBlueprintResponse:
    bp = await create_blueprint(
        session,
        workspace_id=workspace_id,
        payload=body,
        created_by_id=member.user_id,
    )
    return DesignBlueprintResponse.model_validate(bp)


@studio_router.get("/blueprints/{blueprint_ref}", response_model=DesignBlueprintResponse)
async def get_workspace_blueprint(
    workspace_id: uuid.UUID,
    blueprint_ref: str,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DesignBlueprintResponse:
    bp = await resolve_blueprint(session, workspace_id=workspace_id, blueprint_ref=blueprint_ref)
    return DesignBlueprintResponse.model_validate(bp)


@studio_router.put("/blueprints/{blueprint_ref}", response_model=DesignBlueprintResponse)
async def update_workspace_blueprint(
    workspace_id: uuid.UUID,
    blueprint_ref: str,
    body: DesignBlueprintUpdate,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DesignBlueprintResponse:
    bp = await update_blueprint(
        session,
        workspace_id=workspace_id,
        blueprint_ref=blueprint_ref,
        payload=body,
    )
    return DesignBlueprintResponse.model_validate(bp)


@studio_router.delete(
    "/blueprints/{blueprint_ref}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_workspace_blueprint(
    workspace_id: uuid.UUID,
    blueprint_ref: str,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await delete_blueprint(session, workspace_id=workspace_id, blueprint_ref=blueprint_ref)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@studio_router.get("/blocks", response_model=list[DesignBlockResponse])
async def list_workspace_blocks(
    workspace_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    category: str | None = None,
) -> list[DesignBlockResponse]:
    blocks = await list_blocks(session, workspace_id=workspace_id, category=category)
    return [DesignBlockResponse.model_validate(block) for block in blocks]


@studio_router.post(
    "/blocks",
    response_model=DesignBlockResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upsert_workspace_block(
    workspace_id: uuid.UUID,
    body: DesignBlockCreate,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DesignBlockResponse:
    block = await upsert_block(session, workspace_id=workspace_id, payload=body)
    return DesignBlockResponse.model_validate(block)


@studio_router.delete(
    "/blocks/{block_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_workspace_block(
    workspace_id: uuid.UUID,
    block_id: uuid.UUID,
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await delete_block(session, workspace_id=workspace_id, block_id=block_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


router = APIRouter()
router.include_router(studio_router)
router.include_router(dev_bridge_router)
