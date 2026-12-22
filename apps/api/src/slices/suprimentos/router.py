from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.suprimentos.schemas import (
    SuprimentosBootstrapResponse,
    SuprimentosDepartmentCreate,
    SuprimentosDepartmentRead,
    SuprimentosDepartmentUpdate,
    SuprimentosDepotCreate,
    SuprimentosDepotRead,
    SuprimentosDepotUpdate,
    SuprimentosInventoryCreate,
    SuprimentosInventoryRead,
    SuprimentosInventoryUpdateCount,
    SuprimentosInventoryUpdateJustifications,
    SuprimentosInventoryUpdateRequesterBalance,
    SuprimentosJustificationTypeCreate,
    SuprimentosJustificationTypeRead,
    SuprimentosJustificationTypeUpdate,
    SuprimentosMaterialCreate,
    SuprimentosMaterialRead,
    SuprimentosMaterialUpdate,
    SuprimentosOperationCreate,
    SuprimentosOperationRead,
    SuprimentosOperationTypeCreate,
    SuprimentosOperationTypeRead,
    SuprimentosOperationTypeUpdate,
    SuprimentosRfoCheckCreate,
    SuprimentosRfoCheckFollowupCreate,
    SuprimentosRfoCheckFollowupRead,
    SuprimentosRfoCheckRead,
    SuprimentosRfoCheckUpdate,
    SuprimentosSerialCreate,
    SuprimentosSerialRead,
    SuprimentosSerialUpdate,
    SuprimentosServiceCreate,
    SuprimentosServiceRead,
    SuprimentosServiceUpdate,
    SuprimentosUnitCreate,
    SuprimentosUnitRead,
    SuprimentosUnitUpdate,
)
from src.slices.suprimentos.service import suprimentos_service
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/suprimentos",
    tags=["Suprimentos (Saldos, Movimentações, Inventário, Seriais, Materiais, Serviços, RFO & WMS)"],
)


@router.get("/bootstrap", response_model=SuprimentosBootstrapResponse)
async def get_suprimentos_bootstrap(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> SuprimentosBootstrapResponse:
    _ = membership
    return await suprimentos_service.get_bootstrap(db, workspace_id)


# 1. Unidades de Medida
@router.post("/units", response_model=SuprimentosUnitRead)
async def create_suprimentos_unit(
    workspace_id: uuid.UUID,
    payload: SuprimentosUnitCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosUnitRead:
    _ = membership
    return await suprimentos_service.create_unit(db, workspace_id, payload)


@router.put("/units/{unit_id}", response_model=SuprimentosUnitRead)
async def update_suprimentos_unit(
    workspace_id: uuid.UUID,
    unit_id: uuid.UUID,
    payload: SuprimentosUnitUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosUnitRead:
    _ = membership
    return await suprimentos_service.update_unit(db, workspace_id, unit_id, payload)


@router.delete("/units/{unit_id}")
async def delete_suprimentos_unit(
    workspace_id: uuid.UUID,
    unit_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_unit(db, workspace_id, unit_id)


# 2. Departamentos / Setores
@router.post("/departments", response_model=SuprimentosDepartmentRead)
async def create_suprimentos_department(
    workspace_id: uuid.UUID,
    payload: SuprimentosDepartmentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosDepartmentRead:
    _ = membership
    return await suprimentos_service.create_department(db, workspace_id, payload)


@router.put("/departments/{department_id}", response_model=SuprimentosDepartmentRead)
async def update_suprimentos_department(
    workspace_id: uuid.UUID,
    department_id: uuid.UUID,
    payload: SuprimentosDepartmentUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosDepartmentRead:
    _ = membership
    return await suprimentos_service.update_department(
        db, workspace_id, department_id, payload
    )


@router.delete("/departments/{department_id}")
async def delete_suprimentos_department(
    workspace_id: uuid.UUID,
    department_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_department(db, workspace_id, department_id)


# 3. Tipos de Movimentação
@router.post("/operation-types", response_model=SuprimentosOperationTypeRead)
async def create_suprimentos_operation_type(
    workspace_id: uuid.UUID,
    payload: SuprimentosOperationTypeCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosOperationTypeRead:
    _ = membership
    return await suprimentos_service.create_operation_type(db, workspace_id, payload)


@router.put("/operation-types/{op_type_id}", response_model=SuprimentosOperationTypeRead)
async def update_suprimentos_operation_type(
    workspace_id: uuid.UUID,
    op_type_id: uuid.UUID,
    payload: SuprimentosOperationTypeUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosOperationTypeRead:
    _ = membership
    return await suprimentos_service.update_operation_type(
        db, workspace_id, op_type_id, payload
    )


@router.delete("/operation-types/{op_type_id}")
async def delete_suprimentos_operation_type(
    workspace_id: uuid.UUID,
    op_type_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_operation_type(db, workspace_id, op_type_id)


# 3b. Tipos de Justificativa de Inventário (/sup/justificativas)
@router.get("/justification-types", response_model=list[SuprimentosJustificationTypeRead])
async def list_suprimentos_justification_types(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[SuprimentosJustificationTypeRead]:
    _ = membership
    return await suprimentos_service.list_justification_types(db, workspace_id)


@router.post("/justification-types", response_model=SuprimentosJustificationTypeRead)
async def create_suprimentos_justification_type(
    workspace_id: uuid.UUID,
    payload: SuprimentosJustificationTypeCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosJustificationTypeRead:
    _ = membership
    return await suprimentos_service.create_justification_type(db, workspace_id, payload)


@router.put(
    "/justification-types/{just_type_id}",
    response_model=SuprimentosJustificationTypeRead,
)
async def update_suprimentos_justification_type(
    workspace_id: uuid.UUID,
    just_type_id: uuid.UUID,
    payload: SuprimentosJustificationTypeUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosJustificationTypeRead:
    _ = membership
    return await suprimentos_service.update_justification_type(
        db, workspace_id, just_type_id, payload
    )


@router.delete("/justification-types/{just_type_id}")
async def delete_suprimentos_justification_type(
    workspace_id: uuid.UUID,
    just_type_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_justification_type(
        db, workspace_id, just_type_id
    )


# 4. Depósitos Físicos (P1 -> P2 -> P3)
@router.post("/depots", response_model=SuprimentosDepotRead)
async def create_suprimentos_depot(
    workspace_id: uuid.UUID,
    payload: SuprimentosDepotCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosDepotRead:
    _ = membership
    return await suprimentos_service.create_depot(db, workspace_id, payload)


@router.put("/depots/{depot_id}", response_model=SuprimentosDepotRead)
async def update_suprimentos_depot(
    workspace_id: uuid.UUID,
    depot_id: uuid.UUID,
    payload: SuprimentosDepotUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosDepotRead:
    _ = membership
    return await suprimentos_service.update_depot(db, workspace_id, depot_id, payload)


@router.delete("/depots/{depot_id}")
async def delete_suprimentos_depot(
    workspace_id: uuid.UUID,
    depot_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_depot(db, workspace_id, depot_id)


# 5. Catálogo de Materiais
@router.post("/materials", response_model=SuprimentosMaterialRead)
async def create_suprimentos_material(
    workspace_id: uuid.UUID,
    payload: SuprimentosMaterialCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosMaterialRead:
    _ = membership
    return await suprimentos_service.create_material(db, workspace_id, payload)


@router.put("/materials/{material_id}", response_model=SuprimentosMaterialRead)
async def update_suprimentos_material(
    workspace_id: uuid.UUID,
    material_id: uuid.UUID,
    payload: SuprimentosMaterialUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosMaterialRead:
    _ = membership
    return await suprimentos_service.update_material(
        db, workspace_id, material_id, payload
    )


@router.delete("/materials/{material_id}")
async def delete_suprimentos_material(
    workspace_id: uuid.UUID,
    material_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_material(db, workspace_id, material_id)


# 6. Catálogo de Serviços
@router.post("/services", response_model=SuprimentosServiceRead)
async def create_suprimentos_service(
    workspace_id: uuid.UUID,
    payload: SuprimentosServiceCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosServiceRead:
    _ = membership
    return await suprimentos_service.create_service(db, workspace_id, payload)


@router.put("/services/{service_id}", response_model=SuprimentosServiceRead)
async def update_suprimentos_service(
    workspace_id: uuid.UUID,
    service_id: uuid.UUID,
    payload: SuprimentosServiceUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosServiceRead:
    _ = membership
    return await suprimentos_service.update_service(db, workspace_id, service_id, payload)


@router.delete("/services/{service_id}")
async def delete_suprimentos_service(
    workspace_id: uuid.UUID,
    service_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_service(db, workspace_id, service_id)


# 7. Movimentações de Estoque
@router.post("/operations", response_model=SuprimentosOperationRead)
async def create_suprimentos_operation(
    workspace_id: uuid.UUID,
    payload: SuprimentosOperationCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> SuprimentosOperationRead:
    _ = membership
    return await suprimentos_service.create_operation(
        db,
        workspace_id,
        payload,
        created_by_name=current_user.full_name or current_user.email,
    )


@router.delete("/operations/{operation_id}")
async def delete_suprimentos_operation(
    workspace_id: uuid.UUID,
    operation_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_operation(db, workspace_id, operation_id)


# 8. Estoque Serializado
@router.post("/serials", response_model=SuprimentosSerialRead)
async def create_suprimentos_serial(
    workspace_id: uuid.UUID,
    payload: SuprimentosSerialCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosSerialRead:
    _ = membership
    return await suprimentos_service.create_serial(db, workspace_id, payload)


@router.put("/serials/{serial_id}", response_model=SuprimentosSerialRead)
async def update_suprimentos_serial(
    workspace_id: uuid.UUID,
    serial_id: uuid.UUID,
    payload: SuprimentosSerialUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosSerialRead:
    _ = membership
    return await suprimentos_service.update_serial(db, workspace_id, serial_id, payload)


@router.delete("/serials/{serial_id}")
async def delete_suprimentos_serial(
    workspace_id: uuid.UUID,
    serial_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_serial(db, workspace_id, serial_id)


# 9. Inventário de Depósitos
@router.post("/inventories", response_model=SuprimentosInventoryRead)
async def create_suprimentos_inventory(
    workspace_id: uuid.UUID,
    payload: SuprimentosInventoryCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosInventoryRead:
    _ = membership
    return await suprimentos_service.create_inventory(db, workspace_id, payload)


@router.put("/inventories/{inventory_id}/count", response_model=SuprimentosInventoryRead)
async def update_suprimentos_inventory_count(
    workspace_id: uuid.UUID,
    inventory_id: uuid.UUID,
    payload: SuprimentosInventoryUpdateCount,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosInventoryRead:
    _ = membership
    return await suprimentos_service.update_inventory_count(
        db, workspace_id, inventory_id, payload
    )


@router.put(
    "/inventories/{inventory_id}/requester-balance",
    response_model=SuprimentosInventoryRead,
)
async def update_suprimentos_inventory_requester_balance(
    workspace_id: uuid.UUID,
    inventory_id: uuid.UUID,
    payload: SuprimentosInventoryUpdateRequesterBalance,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosInventoryRead:
    _ = membership
    return await suprimentos_service.update_inventory_requester_balance(
        db, workspace_id, inventory_id, payload
    )


@router.put(
    "/inventories/{inventory_id}/justifications",
    response_model=SuprimentosInventoryRead,
)
async def update_suprimentos_inventory_justifications(
    workspace_id: uuid.UUID,
    inventory_id: uuid.UUID,
    payload: SuprimentosInventoryUpdateJustifications,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosInventoryRead:
    _ = membership
    return await suprimentos_service.update_inventory_justifications(
        db, workspace_id, inventory_id, payload
    )


@router.get("/inventories/{inventory_id}/justifications/export-xlsx")
async def export_suprimentos_inventory_justifications_xlsx(
    workspace_id: uuid.UUID,
    inventory_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> Response:
    _ = membership
    xlsx_bytes, filename = await suprimentos_service.export_inventory_justifications_xlsx(
        db, workspace_id, inventory_id
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.delete("/inventories/{inventory_id}")
async def delete_suprimentos_inventory(
    workspace_id: uuid.UUID,
    inventory_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_inventory(db, workspace_id, inventory_id)


# 10. Auditoria de Baixas RFO & Aplicações no App
@router.post("/rfo-checks", response_model=SuprimentosRfoCheckRead)
async def create_suprimentos_rfo_check(
    workspace_id: uuid.UUID,
    payload: SuprimentosRfoCheckCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosRfoCheckRead:
    _ = membership
    return await suprimentos_service.create_rfo_check(db, workspace_id, payload)


@router.put("/rfo-checks/{rfo_id}", response_model=SuprimentosRfoCheckRead)
async def update_suprimentos_rfo_check(
    workspace_id: uuid.UUID,
    rfo_id: uuid.UUID,
    payload: SuprimentosRfoCheckUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> SuprimentosRfoCheckRead:
    _ = membership
    return await suprimentos_service.update_rfo_check(db, workspace_id, rfo_id, payload)


@router.delete("/rfo-checks/{rfo_id}")
async def delete_suprimentos_rfo_check(
    workspace_id: uuid.UUID,
    rfo_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_rfo_check(db, workspace_id, rfo_id)


@router.get(
    "/rfo-checks/{rfo_id}/followups",
    response_model=list[SuprimentosRfoCheckFollowupRead],
)
async def list_suprimentos_rfo_check_followups(
    workspace_id: uuid.UUID,
    rfo_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[SuprimentosRfoCheckFollowupRead]:
    _ = membership
    return await suprimentos_service.list_rfo_check_followups(db, workspace_id, rfo_id)


@router.post(
    "/rfo-checks/{rfo_id}/followups",
    response_model=SuprimentosRfoCheckFollowupRead,
)
async def create_suprimentos_rfo_check_followup(
    workspace_id: uuid.UUID,
    rfo_id: uuid.UUID,
    payload: SuprimentosRfoCheckFollowupCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> SuprimentosRfoCheckFollowupRead:
    _ = membership
    return await suprimentos_service.create_rfo_check_followup(
        db,
        workspace_id,
        rfo_id,
        payload,
        default_author_name=current_user.full_name or current_user.email,
    )


@router.delete("/rfo-checks/{rfo_id}/followups/{followup_id}")
async def delete_suprimentos_rfo_check_followup(
    workspace_id: uuid.UUID,
    rfo_id: uuid.UUID,
    followup_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await suprimentos_service.delete_rfo_check_followup(
        db, workspace_id, rfo_id, followup_id
    )
