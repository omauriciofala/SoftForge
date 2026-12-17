import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.ratelimit import check_rate_limit
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.webhooks.service import trigger_webhook_event
from src.slices.workspaces.dependencies import normalize_allowed_modules, require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole
from src.slices.workspaces.schemas import (
    AddMemberRequest,
    ResetMemberPasswordRequest,
    UpdateMemberRoleRequest,
    WorkspaceCreate,
    WorkspaceInviteAcceptRequest,
    WorkspaceInviteCreate,
    WorkspaceInviteListResponse,
    WorkspaceInviteResponse,
    WorkspaceMemberResponse,
    WorkspaceResponse,
    WorkspaceRoleDefinitionCreate,
    WorkspaceRoleDefinitionResponse,
    WorkspaceRoleDefinitionUpdate,
    WorkspaceSessionTabItem,
    WorkspaceSessionTabsResponse,
    WorkspaceSessionTabsUpdate,
    WorkspaceSliceConfigResponse,
    WorkspaceSliceSettingsResponse,
    WorkspaceSliceSettingsUpdate,
    WorkspaceUpdate,
)
from src.slices.workspaces.service import (
    accept_workspace_invite,
    add_workspace_member,
    create_workspace,
    create_workspace_invite,
    create_workspace_role,
    delete_workspace_role,
    ensure_user_can_create_workspace,
    get_workspace,
    get_workspace_slice_settings,
    list_user_workspaces,
    list_workspace_invites,
    list_workspace_members,
    list_workspace_roles,
    list_workspace_slice_configs,
    remove_workspace_member,
    reset_workspace_member_password,
    revoke_workspace_invite,
    update_workspace,
    update_workspace_member_role,
    update_workspace_role,
    update_workspace_slice_settings,
)

router = APIRouter(prefix="/workspaces", tags=["Workspaces, Equipes & RBAC"])


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo workspace",
    description="Cria uma nova organização/tenant onde o usuário criador torna-se Owner.",
)
async def create(
    req: WorkspaceCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceResponse:
    await ensure_user_can_create_workspace(session, current_user)
    ws = await create_workspace(session, current_user.id, req)
    await log_audit_event(
        action="workspace.created",
        resource_type="workspace",
        resource_id=str(ws.id),
        workspace_id=ws.id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return ws


@router.get(
    "",
    response_model=list[WorkspaceResponse],
    summary="Listar workspaces do usuário",
    description="Retorna todos os workspaces aos quais o usuário autenticado pertence.",
)
async def list_workspaces(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[WorkspaceResponse]:
    return await list_user_workspaces(session, current_user.id)


@router.post(
    "/invites/accept",
    response_model=WorkspaceResponse,
    summary="Aceitar convite de equipe",
    description="Permite que o usuário autenticado utilize um token de convite válido para ingressar em um workspace.",
)
async def accept_invite(
    req: WorkspaceInviteAcceptRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceResponse:
    ws, member = await accept_workspace_invite(session, req.token, current_user)

    await log_audit_event(
        action="invite.accepted",
        resource_type="workspace_invite",
        resource_id=str(ws.id),
        workspace_id=ws.id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=ws.id,
        event_type="member.joined",
        payload={
            "workspace_id": str(ws.id),
            "user_id": str(current_user.id),
            "email": current_user.email,
            "role": member.role.value,
        },
    )

    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        role=member.role,
        custom_role_key=member.custom_role_key,
        allowed_modules=None
        if member.role == WorkspaceRole.OWNER
        else normalize_allowed_modules(member.allowed_modules),
        created_at=ws.created_at,
    )


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Obter detalhes de um workspace",
    description="Retorna os dados do workspace. Requer permissão mínima de Viewer.",
)
async def get_workspace_details(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WorkspaceResponse:
    ws = await get_workspace(session, workspace_id)
    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        role=membership.role,
        custom_role_key=membership.custom_role_key,
        allowed_modules=None
        if membership.role == WorkspaceRole.OWNER
        else normalize_allowed_modules(membership.allowed_modules),
        created_at=ws.created_at,
    )


@router.patch(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Atualizar nome ou slug curto do workspace",
    description="Atualiza nome e/ou slug do workspace. Requer permissão mínima de Admin.",
)
async def patch_workspace_details(
    workspace_id: uuid.UUID,
    req: WorkspaceUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceResponse:
    ws = await update_workspace(session, workspace_id, req)
    await log_audit_event(
        action="workspace.updated",
        resource_type="workspace",
        resource_id=str(ws.id),
        workspace_id=ws.id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        role=membership.role,
        custom_role_key=membership.custom_role_key,
        allowed_modules=None
        if membership.role == WorkspaceRole.OWNER
        else normalize_allowed_modules(membership.allowed_modules),
        created_at=ws.created_at,
    )


@router.get(
    "/{workspace_id}/members",
    response_model=list[WorkspaceMemberResponse],
    summary="Listar membros do workspace",
    description="Lista todos os usuários que fazem parte deste workspace. Requer permissão de Viewer.",
)
async def get_members(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[WorkspaceMemberResponse]:
    _ = membership
    return await list_workspace_members(session, workspace_id)


@router.post(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Adicionar membro direto ao workspace",
    description="Adiciona diretamente um usuário existente com uma role específica. Requer permissão de Admin.",
)
async def add_member(
    workspace_id: uuid.UUID,
    req: AddMemberRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceMemberResponse:
    _ = membership
    member = await add_workspace_member(session, workspace_id, req)

    await log_audit_event(
        action="member.added",
        resource_type="workspace_member",
        resource_id=str(member.user_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="member.joined",
        payload={
            "workspace_id": str(workspace_id),
            "user_id": str(member.user_id),
            "email": member.email,
            "role": member.role.value,
        },
    )

    return member


@router.patch(
    "/{workspace_id}/members/{user_id}",
    response_model=WorkspaceMemberResponse,
    summary="Alterar cargo de membro do workspace",
    description="Atualiza a role RBAC de um membro no workspace. Requer permissão mínima de Admin.",
)
async def update_member_role(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: UpdateMemberRoleRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceMemberResponse:
    _ = membership
    member = await update_workspace_member_role(session, workspace_id, user_id, req, current_user)

    await log_audit_event(
        action="member.role_updated",
        resource_type="workspace_member",
        resource_id=str(user_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="member.role_updated",
        payload={
            "workspace_id": str(workspace_id),
            "user_id": str(user_id),
            "new_role": member.role.value,
            "updated_by": str(current_user.id),
        },
    )

    return member


@router.post(
    "/{workspace_id}/members/{user_id}/reset-password",
    response_model=WorkspaceMemberResponse,
    summary="Redefinir senha de usuário do workspace",
    description="Permite que um Admin ou Owner redefina a senha de acesso de um usuário do workspace e revogue sessões ativas.",
    dependencies=[
        Depends(
            check_rate_limit(
                requests=20,
                window_seconds=60,
                by="ip",
                action="member_reset_password",
            )
        )
    ],
)
async def reset_member_password(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: ResetMemberPasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceMemberResponse:
    _ = membership
    member = await reset_workspace_member_password(
        session,
        workspace_id,
        user_id,
        req.new_password,
        current_user,
    )

    await log_audit_event(
        action="member.password_reset",
        resource_type="workspace_member",
        resource_id=str(user_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    return member


@router.delete(
    "/{workspace_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover membro do workspace",
    description="Remove o acesso de um usuário ao workspace. Requer permissão mínima de Admin.",
)
async def remove_member(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> None:
    _ = membership
    await remove_workspace_member(session, workspace_id, user_id)

    await log_audit_event(
        action="member.removed",
        resource_type="workspace_member",
        resource_id=str(user_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="member.removed",
        payload={
            "workspace_id": str(workspace_id),
            "user_id": str(user_id),
            "removed_by": str(current_user.id),
        },
    )


# --- Endpoints de Convites de Equipe (Invites) ---


@router.post(
    "/{workspace_id}/invites",
    response_model=WorkspaceInviteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar convite de equipe por e-mail",
    description="Gera um token seguro de 7 dias e despacha notificação por e-mail via Arq Worker. Requer permissão de Admin.",
)
async def create_invite(
    workspace_id: uuid.UUID,
    req: WorkspaceInviteCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceInviteResponse:
    _ = membership
    invite = await create_workspace_invite(session, workspace_id, current_user, req)

    await log_audit_event(
        action="invite.created",
        resource_type="workspace_invite",
        resource_id=str(invite.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="member.invited",
        payload={
            "workspace_id": str(workspace_id),
            "invite_id": str(invite.id),
            "email": invite.email,
            "role": invite.role.value,
            "invited_by": str(current_user.id),
        },
    )

    return invite


@router.get(
    "/{workspace_id}/invites",
    response_model=WorkspaceInviteListResponse,
    summary="Listar convites pendentes do workspace",
    description="Retorna todos os convites ativos que ainda não foram aceitos nem revogados. Requer permissão de Admin.",
)
async def list_invites(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WorkspaceInviteListResponse:
    _ = membership
    invites = await list_workspace_invites(session, workspace_id)
    return WorkspaceInviteListResponse(
        items=invites,
        total=len(invites),
    )


@router.delete(
    "/{workspace_id}/invites/{invite_id}",
    response_model=WorkspaceInviteResponse,
    summary="Revogar convite de equipe",
    description="Invalida imediatamente o token do convite. Requer permissão mínima de Admin.",
)
async def revoke_invite(
    workspace_id: uuid.UUID,
    invite_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceInviteResponse:
    _ = membership
    invite = await revoke_workspace_invite(session, workspace_id, invite_id)

    await log_audit_event(
        action="invite.revoked",
        resource_type="workspace_invite",
        resource_id=str(invite.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    return invite


# --- Endpoints de Papéis (Roles), Matriz de Permissões e Configurações Centralizadas por Slice ---


@router.get(
    "/{workspace_id}/roles",
    response_model=list[WorkspaceRoleDefinitionResponse],
    summary="Listar papéis (nativos e customizados) e matriz de permissões",
    description="Retorna os papéis configurados no workspace e a matriz de permissões por slice. Requer Viewer.",
)
async def get_roles(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[WorkspaceRoleDefinitionResponse]:
    _ = membership
    return await list_workspace_roles(session, workspace_id)


@router.post(
    "/{workspace_id}/roles",
    response_model=WorkspaceRoleDefinitionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo papel customizado no workspace",
    description="Permite criar papéis personalizados (ex: Financeiro, Operador IA) com permissões por módulo. Requer Admin.",
)
async def create_role(
    workspace_id: uuid.UUID,
    req: WorkspaceRoleDefinitionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceRoleDefinitionResponse:
    _ = membership
    role_def = await create_workspace_role(session, workspace_id, req)

    await log_audit_event(
        action="role.created",
        resource_type="workspace_role",
        resource_id=role_def.role_key,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    return role_def


@router.patch(
    "/{workspace_id}/roles/{role_key}",
    response_model=WorkspaceRoleDefinitionResponse,
    summary="Atualizar papel e matriz de permissões",
    description="Atualiza nome, descrição, base_role ou permissões por slice de um papel. Requer Admin.",
)
async def patch_role(
    workspace_id: uuid.UUID,
    role_key: str,
    req: WorkspaceRoleDefinitionUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceRoleDefinitionResponse:
    _ = membership
    role_def = await update_workspace_role(session, workspace_id, role_key, req)

    await log_audit_event(
        action="role.updated",
        resource_type="workspace_role",
        resource_id=role_def.role_key,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    return role_def


@router.delete(
    "/{workspace_id}/roles/{role_key}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir papel customizado do workspace",
    description="Remove um papel customizado e reverte os membros vinculados para o papel base equivalente. Requer Admin.",
)
async def remove_role(
    workspace_id: uuid.UUID,
    role_key: str,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> None:
    _ = membership
    await delete_workspace_role(session, workspace_id, role_key)

    await log_audit_event(
        action="role.deleted",
        resource_type="workspace_role",
        resource_id=role_key,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )


@router.get(
    "/{workspace_id}/slices",
    response_model=list[WorkspaceSliceConfigResponse],
    summary="Listar configurações de todos os slices do workspace",
    description="Retorna visibilidade e flags de governança de cada slice do workspace. Requer Viewer.",
)
async def get_slice_configs(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[WorkspaceSliceConfigResponse]:
    _ = membership
    return await list_workspace_slice_configs(session, workspace_id)


@router.get(
    "/{workspace_id}/slices/{slice_id}/settings",
    response_model=WorkspaceSliceSettingsResponse,
    summary="Obter configurações e permissões de um slice específico",
    description="Retorna os parâmetros do slice e a matriz de permissões de todos os papéis para este módulo. Requer Viewer.",
)
async def get_slice_settings(
    workspace_id: uuid.UUID,
    slice_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WorkspaceSliceSettingsResponse:
    _ = membership
    return await get_workspace_slice_settings(session, workspace_id, slice_id)


@router.put(
    "/{workspace_id}/slices/{slice_id}/settings",
    response_model=WorkspaceSliceSettingsResponse,
    summary="Atualizar configurações e permissões do slice (Exclusivo Owner)",
    description="Salva visibilidade, auditoria, webhooks, parâmetros do módulo e permissões por papel no Drawer Central do Slice. Requer Owner.",
)
async def put_slice_settings(
    workspace_id: uuid.UUID,
    slice_id: str,
    req: WorkspaceSliceSettingsUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.OWNER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> WorkspaceSliceSettingsResponse:
    _ = membership
    updated = await update_workspace_slice_settings(session, workspace_id, slice_id, req)

    await log_audit_event(
        action="slice.settings_updated",
        resource_type="workspace_slice",
        resource_id=slice_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    return updated


@router.get(
    "/{workspace_id}/session-tabs",
    response_model=WorkspaceSessionTabsResponse,
    summary="Obter abas abertas na sessão do usuário neste workspace",
    description="Retorna a lista de abas de aplicativos abertas e a última rota visitada em cada App para sincronização entre navegadores.",
)
async def get_session_tabs(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
) -> WorkspaceSessionTabsResponse:
    raw_tabs = membership.open_tabs if isinstance(membership.open_tabs, list) else []
    valid_tabs: list[WorkspaceSessionTabItem] = []
    seen_apps: set[str] = set()
    for entry in raw_tabs:
        if not isinstance(entry, dict):
            continue
        app_id = str(entry.get("app_id", "")).strip()
        last_path = str(entry.get("last_path", "")).strip()
        if app_id and last_path and app_id != "home" and app_id not in seen_apps:
            seen_apps.add(app_id)
            valid_tabs.append(WorkspaceSessionTabItem(app_id=app_id, last_path=last_path))

    return WorkspaceSessionTabsResponse(
        workspace_id=workspace_id,
        user_id=membership.user_id,
        tabs=valid_tabs,
    )


@router.put(
    "/{workspace_id}/session-tabs",
    response_model=WorkspaceSessionTabsResponse,
    summary="Atualizar abas abertas na sessão do usuário neste workspace",
    description="Persiste no banco de dados a lista de abas de aplicativos abertas e a última rota visitada em cada App.",
)
async def put_session_tabs(
    workspace_id: uuid.UUID,
    req: WorkspaceSessionTabsUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WorkspaceSessionTabsResponse:
    deduped: list[dict[str, str]] = []
    seen_apps: set[str] = set()
    for item in req.tabs:
        app_id = item.app_id.strip()
        last_path = item.last_path.strip()
        if not app_id or not last_path or app_id == "home" or app_id in seen_apps:
            continue
        seen_apps.add(app_id)
        deduped.append({"app_id": app_id, "last_path": last_path})

    membership.open_tabs = deduped
    session.add(membership)
    await session.commit()
    await session.refresh(membership)

    return WorkspaceSessionTabsResponse(
        workspace_id=workspace_id,
        user_id=membership.user_id,
        tabs=[WorkspaceSessionTabItem(**t) for t in deduped],
    )

