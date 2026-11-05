from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.pessoas.schemas import (
    PessoasBootstrapResponse,
    PessoasDependenciesResponse,
    PessoasGroupCreate,
    PessoasGroupRead,
    PessoasGroupUpdate,
    PessoasInviteCreate,
    PessoasInviteRead,
    PessoasMoveRequest,
    PessoasMoveResponse,
    PessoasPersonCreate,
    PessoasPersonRead,
    PessoasPersonUpdate,
)
from src.slices.pessoas.service import pessoas_service
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/api/v1/workspaces/{workspace_id}/pessoas",
    tags=["Pessoas (Cadastro Único PF/PJ, Clientes, Fornecedores, Colaboradores, Grupos)"],
)


@router.get("/bootstrap", response_model=PessoasBootstrapResponse)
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


@router.get("/list", response_model=list[PessoasPersonRead])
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


@router.post("/items", response_model=PessoasPersonRead)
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


@router.put("/items/{person_id}", response_model=PessoasPersonRead)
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


@router.get("/items/{person_id}/dependencies", response_model=PessoasDependenciesResponse)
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


@router.delete("/items/{person_id}")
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


@router.post("/items/{person_id}/restore", response_model=PessoasPersonRead)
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


@router.post("/items/{person_id}/move", response_model=PessoasMoveResponse)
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


# ====== GRUPOS DE PESSOAS (CADASTRO AUXILIAR NO MENU DRAWER) ======


@router.get("/groups", response_model=list[PessoasGroupRead])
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


@router.post("/groups", response_model=PessoasGroupRead)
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


@router.put("/groups/{group_id}", response_model=PessoasGroupRead)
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


@router.delete("/groups/{group_id}")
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


@router.post("/groups/{group_id}/restore", response_model=PessoasGroupRead)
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


@router.post("/invites", response_model=PessoasInviteRead)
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
