from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.brasilapi.schemas import BrasilApiCepResponse, BrasilApiCnpjResponse
from src.slices.brasilapi.service import lookup_cep, lookup_cnpj
from src.slices.pessoas import workers_service
from src.slices.pessoas.schemas import (
    PessoasBootstrapResponse,
    PessoasDependenciesResponse,
    PessoasFinancialAccountCreate,
    PessoasFinancialAccountRead,
    PessoasFinancialAccountUpdate,
    PessoasGroupCreate,
    PessoasGroupRead,
    PessoasGroupUpdate,
    PessoasInviteCreate,
    PessoasInviteRead,
    PessoasMoveRequest,
    PessoasMoveResponse,
    PessoasMyAddressRead,
    PessoasMyAddressUpdate,
    PessoasPersonCreate,
    PessoasPersonRead,
    PessoasPersonUpdate,
    PessoasPublicInviteInfo,
    PessoasPublicRegistrationPayload,
    PessoasPublicRegistrationResponse,
    PessoasTeamCreate,
    PessoasTeamRead,
    PessoasTeamUpdate,
    PessoasWorkerAttendanceCreate,
    PessoasWorkerAttendanceRead,
    PessoasWorkerCreate,
    PessoasWorkerInvoiceApprovalAction,
    PessoasWorkerInvoiceCreate,
    PessoasWorkerInvoicePayAction,
    PessoasWorkerInvoiceRead,
    PessoasWorkerInvoiceTypeCreate,
    PessoasWorkerInvoiceTypeRead,
    PessoasWorkerInvoiceTypeUpdate,
    PessoasWorkerInvoiceUpdate,
    PessoasWorkerRead,
    PessoasWorkersBootstrapResponse,
    PessoasWorkerUpdate,
)
from src.slices.pessoas.service import pessoas_service
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    tags=["Pessoas (Cadastro Único PF/PJ, Clientes, Fornecedores, Colaboradores, Grupos)"],
)

ws_router = APIRouter(
    prefix="/workspaces/{workspace_id}/pessoas",
)

public_router = APIRouter(
    prefix="/pessoas/auto-cadastro",
)


@ws_router.get("/bootstrap", response_model=PessoasBootstrapResponse)
async def get_pessoas_bootstrap(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    trashed: bool = Query(default=False),
) -> PessoasBootstrapResponse:
    return await pessoas_service.get_bootstrap(db, workspace_id, trashed=trashed)


@ws_router.get("/me/address", response_model=PessoasMyAddressRead)
async def get_my_pessoas_address(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PessoasMyAddressRead:
    return await pessoas_service.get_my_person_address(
        db=db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        membership=membership,
    )


@ws_router.patch("/me/address", response_model=PessoasMyAddressRead)
async def update_my_pessoas_address(
    workspace_id: uuid.UUID,
    payload: PessoasMyAddressUpdate,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PessoasMyAddressRead:
    result = await pessoas_service.update_my_person_address(
        db=db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        membership=membership,
        payload=payload,
    )
    await log_audit_event(
        action="pessoas.my_address_update",
        resource_type="pessoas_person",
        resource_id=str(result.person_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return result


@ws_router.get("/list", response_model=list[PessoasPersonRead])
async def list_pessoas(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    q: str | None = Query(default=None),
    person_type: str | None = Query(default=None),
    role: str | None = Query(default=None),
    group_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    trashed: bool = Query(default=False),
) -> list[PessoasPersonRead]:
    return await pessoas_service.list_persons(
        db,
        workspace_id,
        q=q,
        person_type=person_type,
        role=role,
        group_id=group_id,
        status_filter=status,
        trashed=trashed,
    )


@ws_router.post("/items", response_model=PessoasPersonRead)
async def create_pessoa(
    workspace_id: uuid.UUID,
    payload: PessoasPersonCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasPersonRead:
    return await pessoas_service.create_person(db, workspace_id, payload)


@ws_router.get("/items/{person_id}", response_model=PessoasPersonRead)
async def get_pessoa(
    workspace_id: uuid.UUID,
    person_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> PessoasPersonRead:
    return await pessoas_service.get_person(db, workspace_id, person_id)


@ws_router.put("/items/{person_id}", response_model=PessoasPersonRead)
@ws_router.patch("/items/{person_id}", response_model=PessoasPersonRead, include_in_schema=False)
async def update_pessoa(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    payload: PessoasPersonUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasPersonRead:
    return await pessoas_service.update_person(db, workspace_id, person_id, payload)


@ws_router.get("/items/{person_id}/dependencies", response_model=PessoasDependenciesResponse)
async def get_pessoa_dependencies(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> PessoasDependenciesResponse:
    return await pessoas_service.get_person_dependencies(db, workspace_id, person_id)


@ws_router.delete("/items/{person_id}")
async def delete_pessoa(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
    permanent: bool = Query(default=False),
) -> dict[str, str]:
    return await pessoas_service.delete_person(
        db,
        workspace_id,
        person_id,
        deleted_by_name=current_user.full_name or current_user.email,
        permanent=permanent,
    )


@ws_router.post("/items/{person_id}/restore", response_model=PessoasPersonRead)
async def restore_pessoa(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasPersonRead:
    return await pessoas_service.restore_person(db, workspace_id, person_id)


@ws_router.post("/items/{person_id}/move", response_model=PessoasMoveResponse)
async def move_pessoa_resources(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    payload: PessoasMoveRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PessoasMoveResponse:
    return await pessoas_service.move_person_resources(
        db,
        workspace_id,
        person_id,
        payload,
        actor_name=current_user.full_name or current_user.email,
    )


@ws_router.get(
    "/items/{person_id}/financial-accounts",
    response_model=list[PessoasFinancialAccountRead],
)
async def list_pessoa_financial_accounts(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[PessoasFinancialAccountRead]:
    return await pessoas_service.list_financial_accounts(db, workspace_id, person_id)


@ws_router.post(
    "/items/{person_id}/financial-accounts",
    response_model=PessoasFinancialAccountRead,
)
async def create_pessoa_financial_account(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    payload: PessoasFinancialAccountCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasFinancialAccountRead:
    return await pessoas_service.create_financial_account(db, workspace_id, person_id, payload)


@ws_router.patch(
    "/items/{person_id}/financial-accounts/{account_id}",
    response_model=PessoasFinancialAccountRead,
)
async def update_pessoa_financial_account(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: PessoasFinancialAccountUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasFinancialAccountRead:
    return await pessoas_service.update_financial_account(
        db, workspace_id, person_id, account_id, payload
    )


@ws_router.delete("/items/{person_id}/financial-accounts/{account_id}")
async def delete_pessoa_financial_account(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    account_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    return await pessoas_service.delete_financial_account(
        db, workspace_id, person_id, account_id
    )


# ====== GRUPOS DE PESSOAS (CADASTRO AUXILIAR NO MENU DRAWER) ======


@ws_router.get("/groups", response_model=list[PessoasGroupRead])
async def list_grupos_pessoas(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    q: str | None = Query(default=None),
    trashed: bool = Query(default=False),
) -> list[PessoasGroupRead]:
    return await pessoas_service.list_groups(db, workspace_id, q=q, trashed=trashed)


@ws_router.post("/groups", response_model=PessoasGroupRead)
async def create_grupo_pessoas(
    workspace_id: uuid.UUID,
    payload: PessoasGroupCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasGroupRead:
    return await pessoas_service.create_group(db, workspace_id, payload)


@ws_router.put("/groups/{group_id}", response_model=PessoasGroupRead)
async def update_grupo_pessoas(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    payload: PessoasGroupUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasGroupRead:
    return await pessoas_service.update_group(db, workspace_id, group_id, payload)


@ws_router.delete("/groups/{group_id}")
async def delete_grupo_pessoas(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
    permanent: bool = Query(default=False),
) -> dict[str, str]:
    return await pessoas_service.delete_group(
        db,
        workspace_id,
        group_id,
        deleted_by_name=current_user.full_name or current_user.email,
        permanent=permanent,
    )


@ws_router.post("/groups/{group_id}/restore", response_model=PessoasGroupRead)
async def restore_grupo_pessoas(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasGroupRead:
    return await pessoas_service.restore_group(db, workspace_id, group_id)


@ws_router.get("/invites", response_model=list[PessoasInviteRead])
async def list_auto_cadastro_invites(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[PessoasInviteRead]:
    return await pessoas_service.list_registration_invites(db, workspace_id)


@ws_router.post("/invites", response_model=PessoasInviteRead)
async def create_auto_cadastro_invite(
    workspace_id: uuid.UUID,
    payload: PessoasInviteCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PessoasInviteRead:
    return await pessoas_service.create_registration_invite(
        db,
        workspace_id,
        payload,
        created_by_name=current_user.full_name or current_user.email,
    )


@ws_router.post("/invites/{invite_id}/revoke", response_model=PessoasInviteRead)
async def revoke_auto_cadastro_invite(
    workspace_id: uuid.UUID,
    invite_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PessoasInviteRead:
    return await pessoas_service.revoke_registration_invite(
        db,
        workspace_id,
        invite_id,
        revoked_by_name=current_user.full_name or current_user.email,
    )


# ====== EQUIPES, TÉCNICOS, PONTO E FATURAS (ONDA 1) ======


@ws_router.get("/workers/bootstrap", response_model=PessoasWorkersBootstrapResponse)
async def get_workers_bootstrap_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> PessoasWorkersBootstrapResponse:
    _ = membership
    return await workers_service.get_workers_bootstrap(db, workspace_id)


@ws_router.get("/teams", response_model=list[PessoasTeamRead])
async def list_teams_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[PessoasTeamRead]:
    _ = membership
    return await workers_service.list_teams(db, workspace_id)


@ws_router.post("/teams", response_model=PessoasTeamRead)
async def create_team_endpoint(
    workspace_id: uuid.UUID,
    payload: PessoasTeamCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasTeamRead:
    _ = membership
    return await workers_service.create_team(db, workspace_id, payload)


@ws_router.put("/teams/{team_id}", response_model=PessoasTeamRead)
async def update_team_endpoint(
    workspace_id: uuid.UUID,
    team_id: uuid.UUID,
    payload: PessoasTeamUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasTeamRead:
    _ = membership
    return await workers_service.update_team(db, workspace_id, team_id, payload)


@ws_router.delete("/teams/{team_id}")
async def delete_team_endpoint(
    workspace_id: uuid.UUID,
    team_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await workers_service.delete_team(db, workspace_id, team_id)


@ws_router.get("/workers", response_model=list[PessoasWorkerRead])
async def list_workers_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    team_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
) -> list[PessoasWorkerRead]:
    _ = membership
    return await workers_service.list_workers(db, workspace_id, team_id=team_id, is_active=is_active)


@ws_router.post("/workers", response_model=PessoasWorkerRead)
async def create_worker_endpoint(
    workspace_id: uuid.UUID,
    payload: PessoasWorkerCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerRead:
    _ = membership
    return await workers_service.create_worker(db, workspace_id, payload)


@ws_router.put("/workers/{worker_id}", response_model=PessoasWorkerRead)
async def update_worker_endpoint(
    workspace_id: uuid.UUID,
    worker_id: uuid.UUID,
    payload: PessoasWorkerUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerRead:
    _ = membership
    return await workers_service.update_worker(db, workspace_id, worker_id, payload)


@ws_router.delete("/workers/{worker_id}")
async def delete_worker_endpoint(
    workspace_id: uuid.UUID,
    worker_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await workers_service.delete_worker(db, workspace_id, worker_id)


@ws_router.get("/worker-attendances", response_model=list[PessoasWorkerAttendanceRead])
async def list_worker_attendances_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    worker_id: uuid.UUID | None = Query(default=None),
) -> list[PessoasWorkerAttendanceRead]:
    _ = membership
    return await workers_service.list_worker_attendances(db, workspace_id, worker_id=worker_id)


@ws_router.post("/worker-attendances", response_model=PessoasWorkerAttendanceRead)
async def create_worker_attendance_endpoint(
    workspace_id: uuid.UUID,
    payload: PessoasWorkerAttendanceCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerAttendanceRead:
    _ = membership
    return await workers_service.create_worker_attendance(db, workspace_id, payload)


@ws_router.delete("/worker-attendances/{attendance_id}")
async def delete_worker_attendance_endpoint(
    workspace_id: uuid.UUID,
    attendance_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await workers_service.delete_worker_attendance(db, workspace_id, attendance_id)


@ws_router.get("/worker-invoice-types", response_model=list[PessoasWorkerInvoiceTypeRead])
async def list_worker_invoice_types_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> list[PessoasWorkerInvoiceTypeRead]:
    _ = membership
    return await workers_service.list_worker_invoice_types(db, workspace_id)


@ws_router.post("/worker-invoice-types", response_model=PessoasWorkerInvoiceTypeRead)
async def create_worker_invoice_type_endpoint(
    workspace_id: uuid.UUID,
    payload: PessoasWorkerInvoiceTypeCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerInvoiceTypeRead:
    _ = membership
    return await workers_service.create_worker_invoice_type(db, workspace_id, payload)


@ws_router.put("/worker-invoice-types/{type_id}", response_model=PessoasWorkerInvoiceTypeRead)
async def update_worker_invoice_type_endpoint(
    workspace_id: uuid.UUID,
    type_id: uuid.UUID,
    payload: PessoasWorkerInvoiceTypeUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerInvoiceTypeRead:
    _ = membership
    return await workers_service.update_worker_invoice_type(db, workspace_id, type_id, payload)


@ws_router.delete("/worker-invoice-types/{type_id}")
async def delete_worker_invoice_type_endpoint(
    workspace_id: uuid.UUID,
    type_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await workers_service.delete_worker_invoice_type(db, workspace_id, type_id)


@ws_router.get("/worker-invoices", response_model=list[PessoasWorkerInvoiceRead])
async def list_worker_invoices_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    worker_id: uuid.UUID | None = Query(default=None),
    approval_status: int | None = Query(default=None),
    paid_status: int | None = Query(default=None),
) -> list[PessoasWorkerInvoiceRead]:
    _ = membership
    return await workers_service.list_worker_invoices(
        db,
        workspace_id,
        worker_id=worker_id,
        approval_status=approval_status,
        paid_status=paid_status,
    )


@ws_router.post("/worker-invoices", response_model=PessoasWorkerInvoiceRead)
async def create_worker_invoice_endpoint(
    workspace_id: uuid.UUID,
    payload: PessoasWorkerInvoiceCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerInvoiceRead:
    _ = membership
    return await workers_service.create_worker_invoice(db, workspace_id, payload)


@ws_router.put("/worker-invoices/{invoice_id}", response_model=PessoasWorkerInvoiceRead)
async def update_worker_invoice_endpoint(
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: PessoasWorkerInvoiceUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> PessoasWorkerInvoiceRead:
    _ = membership
    return await workers_service.update_worker_invoice(db, workspace_id, invoice_id, payload)


@ws_router.post("/worker-invoices/{invoice_id}/approve", response_model=PessoasWorkerInvoiceRead)
async def approve_worker_invoice_endpoint(
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    payload: PessoasWorkerInvoiceApprovalAction = Body(
        default_factory=PessoasWorkerInvoiceApprovalAction
    ),
) -> PessoasWorkerInvoiceRead:
    _ = membership
    return await workers_service.approve_worker_invoice(db, workspace_id, invoice_id, payload)


@ws_router.post("/worker-invoices/{invoice_id}/pay", response_model=PessoasWorkerInvoiceRead)
async def pay_worker_invoice_endpoint(
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    payload: PessoasWorkerInvoicePayAction = Body(default_factory=PessoasWorkerInvoicePayAction),
) -> PessoasWorkerInvoiceRead:
    _ = membership
    return await workers_service.pay_worker_invoice(db, workspace_id, invoice_id, payload)


@ws_router.delete("/worker-invoices/{invoice_id}")
async def delete_worker_invoice_endpoint(
    workspace_id: uuid.UUID,
    invoice_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, str]:
    _ = membership
    return await workers_service.delete_worker_invoice(db, workspace_id, invoice_id)


# ====== ROTAS PÚBLICAS DE AUTO-CADASTRO EXTERNO (USO ÚNICO / 24H) ======


@public_router.get("/{token}", response_model=PessoasPublicInviteInfo)
async def get_public_auto_cadastro_info(
    token: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PessoasPublicInviteInfo:
    return await pessoas_service.get_public_invite_info(db, token)


@public_router.post("/{token}", response_model=PessoasPublicRegistrationResponse)
async def submit_public_auto_cadastro(
    token: str,
    payload: PessoasPublicRegistrationPayload,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PessoasPublicRegistrationResponse:
    return await pessoas_service.submit_public_registration(db, token, payload)


@public_router.get("/{token}/cnpj/{cnpj}", response_model=BrasilApiCnpjResponse)
async def public_auto_cadastro_lookup_cnpj(
    token: str,
    cnpj: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BrasilApiCnpjResponse:
    await pessoas_service.get_valid_registration_invite(db, token)
    return await lookup_cnpj(cnpj)


@public_router.get("/{token}/cep/{cep}", response_model=BrasilApiCepResponse)
async def public_auto_cadastro_lookup_cep(
    token: str,
    cep: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BrasilApiCepResponse:
    await pessoas_service.get_valid_registration_invite(db, token)
    return await lookup_cep(cep)


router.include_router(ws_router)
router.include_router(public_router)
