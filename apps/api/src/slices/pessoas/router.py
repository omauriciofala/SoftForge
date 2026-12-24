from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.ratelimit import check_rate_limit
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.brasilapi.schemas import BrasilApiCepResponse, BrasilApiCnpjResponse
from src.slices.brasilapi.service import lookup_cep, lookup_cnpj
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


# ====== ROTAS PÚBLICAS DE AUTO-CADASTRO EXTERNO (USO ÚNICO / 24H) ======


@public_router.get(
    "/{token}",
    response_model=PessoasPublicInviteInfo,
    dependencies=[
        Depends(check_rate_limit(requests=30, window_seconds=60, by="ip", action="pessoas_auto_cadastro_info"))
    ],
)
async def get_public_auto_cadastro_info(
    token: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PessoasPublicInviteInfo:
    return await pessoas_service.get_public_invite_info(db, token)


@public_router.post(
    "/{token}",
    response_model=PessoasPublicRegistrationResponse,
    dependencies=[
        Depends(check_rate_limit(requests=15, window_seconds=60, by="ip", action="pessoas_auto_cadastro_submit"))
    ],
)
async def submit_public_auto_cadastro(
    token: str,
    payload: PessoasPublicRegistrationPayload,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PessoasPublicRegistrationResponse:
    return await pessoas_service.submit_public_registration(db, token, payload)


@public_router.get(
    "/{token}/cnpj/{cnpj}",
    response_model=BrasilApiCnpjResponse,
    dependencies=[
        Depends(check_rate_limit(requests=15, window_seconds=60, by="ip", action="pessoas_auto_cadastro_cnpj"))
    ],
)
async def public_auto_cadastro_lookup_cnpj(
    token: str,
    cnpj: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BrasilApiCnpjResponse:
    await pessoas_service.get_valid_registration_invite(db, token)
    return await lookup_cnpj(cnpj)


@public_router.get(
    "/{token}/cep/{cep}",
    response_model=BrasilApiCepResponse,
    dependencies=[
        Depends(check_rate_limit(requests=30, window_seconds=60, by="ip", action="pessoas_auto_cadastro_cep"))
    ],
)
async def public_auto_cadastro_lookup_cep(
    token: str,
    cep: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BrasilApiCepResponse:
    await pessoas_service.get_valid_registration_invite(db, token)
    return await lookup_cep(cep)


router.include_router(ws_router)
router.include_router(public_router)
