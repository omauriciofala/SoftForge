import asyncio
import re
import uuid
from typing import Any

from sqlalchemy import String, and_, case, cast, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import generate_unique_slug, try_parse_uuid
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.core_io import (
    TEXT_EDITABLE_EXTENSIONS,
    _resolve_workspace_storage_segment,
    _utcnow,
    build_host_file_path,
    format_file_code,
    get_stored_file,
    guess_text_content_type,
    map_file_to_response,
    read_bytes,
    replace_workspace_file_content,
    upload_workspace_file,
)
from src.slices.storage.models import (
    StorageCloudPolicy,
    StorageFileModuleLink,
    StorageFilePersonLink,
    StorageFolder,
    StorageShareLink,
    StoredFile,
)
from src.slices.storage.module_hub import (
    build_legacy_module_key_condition,
    build_module_buckets_sql,
    expand_context_group_aliases,
    expand_module_key_aliases,
    normalize_module_key,
)
from src.slices.storage.schemas import (
    FolderEffectivePermissions,
    StorageBreadcrumbItem,
    StorageExplorerResponse,
    StorageExplorerStats,
    StorageFolderCreateRequest,
    StorageFolderResponse,
    StorageFolderTreeNode,
    StorageFolderUpdateRequest,
    StorageModuleBucketSummary,
    StorageSpreadsheetPreviewResponse,
    StorageTextFileContentResponse,
    StorageTextFileCreateRequest,
    StorageTextFileUpdateRequest,
    StoredFileResponse,
)
from src.slices.storage.spreadsheet_parser import _read_and_parse_spreadsheet_sync
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole


def default_permissions_for_role(role: WorkspaceRole, is_superuser: bool = False) -> FolderEffectivePermissions:
    if is_superuser or role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN):
        return FolderEffectivePermissions(
            can_view=True,
            can_upload=True,
            can_edit=True,
            can_delete=True,
            can_share=True,
            can_manage_acl=True,
        )
    if role == WorkspaceRole.MEMBER:
        return FolderEffectivePermissions(
            can_view=True,
            can_upload=True,
            can_edit=True,
            can_delete=False,
            can_share=True,
            can_manage_acl=False,
        )
    return FolderEffectivePermissions(
        can_view=True,
        can_upload=False,
        can_edit=False,
        can_delete=False,
        can_share=False,
        can_manage_acl=False,
    )


def resolve_folder_permissions(
    folder: StorageFolder | None,
    folders_by_id: dict[uuid.UUID, StorageFolder],
    user: User,
    membership: WorkspaceMember | None,
    scope: str = "shared",
) -> FolderEffectivePermissions:
    """Resolve as permissões efetivas do usuário na pasta considerando escopo, RBAC e ACL hierárquica."""
    role = membership.role if membership else WorkspaceRole.VIEWER
    custom_role_key = (membership.custom_role_key or role.value).lower() if membership else "viewer"

    if user.is_superuser or role == WorkspaceRole.OWNER:
        return FolderEffectivePermissions(
            can_view=True,
            can_upload=True,
            can_edit=True,
            can_delete=True,
            can_share=True,
            can_manage_acl=True,
        )

    if scope == "personal" or (folder and folder.scope == "personal"):
        if folder and folder.owner_user_id != user.id and role != WorkspaceRole.ADMIN:
            return FolderEffectivePermissions(
                can_view=False,
                can_upload=False,
                can_edit=False,
                can_delete=False,
                can_share=False,
                can_manage_acl=False,
            )
        return FolderEffectivePermissions(
            can_view=True,
            can_upload=True,
            can_edit=True,
            can_delete=True,
            can_share=True,
            can_manage_acl=True,
        )

    base_perms = default_permissions_for_role(role, user.is_superuser)
    if not folder:
        return base_perms

    # Percorre a cadeia da pasta atual até a raiz para avaliar regras de ACL
    chain: list[StorageFolder] = []
    curr: StorageFolder | None = folder
    visited: set[uuid.UUID] = set()
    while curr and curr.id not in visited:
        visited.add(curr.id)
        chain.append(curr)
        curr = folders_by_id.get(curr.parent_id) if curr.parent_id else None

    for node in chain:
        acl = node.acl_rules if isinstance(node.acl_rules, dict) else {}
        raw_users_acl = acl.get("users")
        users_acl: dict[str, Any] = raw_users_acl if isinstance(raw_users_acl, dict) else {}
        raw_roles_acl = acl.get("roles")
        roles_acl: dict[str, Any] = raw_roles_acl if isinstance(raw_roles_acl, dict) else {}

        matched_rule: dict[str, Any] | None = None
        if str(user.id) in users_acl and isinstance(users_acl[str(user.id)], dict):
            matched_rule = users_acl[str(user.id)]
        elif custom_role_key in roles_acl and isinstance(roles_acl[custom_role_key], dict):
            matched_rule = roles_acl[custom_role_key]
        elif role.value in roles_acl and isinstance(roles_acl[role.value], dict):
            matched_rule = roles_acl[role.value]

        if matched_rule is not None:
            return FolderEffectivePermissions(
                can_view=bool(matched_rule.get("view", base_perms.can_view)),
                can_upload=bool(matched_rule.get("upload", base_perms.can_upload)),
                can_edit=bool(matched_rule.get("edit", base_perms.can_edit)),
                can_delete=bool(matched_rule.get("delete", base_perms.can_delete)),
                can_share=bool(matched_rule.get("share", base_perms.can_share)),
                can_manage_acl=role == WorkspaceRole.ADMIN or node.owner_user_id == user.id,
            )

        if acl.get("inherit") is False:
            break

    if node := folder:
        if node.owner_user_id == user.id:
            base_perms.can_delete = True
            base_perms.can_manage_acl = True
    return base_perms


# =============================================================================
# FILEBROWSER QUANTUM: PASTAS, ACLS, EXPLORER, EDITOR DE TEXTO, LIXEIRA, ZIP E LINKS
# =============================================================================


async def create_storage_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    req: StorageFolderCreateRequest,
) -> StorageFolderResponse:
    clean_name = req.name.strip()
    if not clean_name:
        raise AppException(message="Nome da pasta é obrigatório.", status_code=400)

    scope = req.scope.strip().lower()
    if scope not in ("personal", "shared"):
        scope = "shared"

    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    all_folders = list(folders_res.scalars().all())
    folders_by_id = {f.id: f for f in all_folders}

    parent_folder: StorageFolder | None = None
    if req.parent_id:
        parent_folder = folders_by_id.get(req.parent_id)
        if not parent_folder or parent_folder.is_trashed:
            raise NotFoundException(message="Pasta pai não encontrada.")
        scope = parent_folder.scope

    perms = resolve_folder_permissions(parent_folder, folders_by_id, user, membership, scope=scope)
    if not perms.can_upload:
        raise ForbiddenException(message="Você não possui permissão para criar pastas neste local.")

    folder_slug = await generate_unique_slug(
        session,
        StorageFolder,
        raw_value=clean_name,
        scope_filters=[
            StorageFolder.workspace_id == workspace_id,
            StorageFolder.scope == scope,
        ],
        fallback="pasta",
        max_length=160,
    )
    folder = StorageFolder(
        workspace_id=workspace_id,
        parent_id=req.parent_id,
        scope=scope,
        owner_user_id=user.id,
        name=clean_name,
        slug=folder_slug,
        color=req.color or "sky",
        description=req.description.strip() if req.description else None,
        acl_rules=req.acl_rules or {},
        is_trashed=False,
    )
    session.add(folder)
    await session.commit()
    await session.refresh(folder)

    folders_by_id[folder.id] = folder
    eff = resolve_folder_permissions(folder, folders_by_id, user, membership, scope=scope)
    return StorageFolderResponse(
        id=folder.id,
        workspace_id=folder.workspace_id,
        parent_id=folder.parent_id,
        scope=folder.scope,
        owner_user_id=folder.owner_user_id,
        owner_name=user.full_name or user.email,
        name=folder.name,
        slug=folder.slug,
        color=folder.color,
        description=folder.description,
        acl_rules=folder.acl_rules or {},
        is_trashed=folder.is_trashed,
        trashed_at=folder.trashed_at,
        subfolders_count=0,
        files_count=0,
        total_bytes=0,
        effective_permissions=eff,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


async def update_storage_folder(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    req: StorageFolderUpdateRequest,
) -> StorageFolderResponse:
    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    all_folders = list(folders_res.scalars().all())
    folders_by_id = {f.id: f for f in all_folders}

    folder = folders_by_id.get(folder_id)
    if not folder:
        raise NotFoundException(message="Pasta não encontrada.")

    perms = resolve_folder_permissions(folder, folders_by_id, user, membership, scope=folder.scope)
    if not perms.can_edit:
        raise ForbiddenException(message="Você não possui permissão para editar esta pasta.")

    if req.acl_rules is not None and not perms.can_manage_acl:
        raise ForbiddenException(
            message="Apenas Administradores ou o criador da pasta podem alterar permissões de acesso (ACL)."
        )

    old_name = (folder.name or "").strip()
    old_scope = folder.scope

    if req.name is not None and req.name.strip():
        folder.name = req.name.strip()
    if req.color is not None:
        folder.color = req.color.strip() or None
    if req.description is not None:
        folder.description = req.description.strip() if req.description else None
    if req.acl_rules is not None:
        folder.acl_rules = req.acl_rules

    if req.move_to_root:
        folder.parent_id = None
    elif req.parent_id is not None and req.parent_id != folder.id:
        target_parent = folders_by_id.get(req.parent_id)
        if not target_parent:
            raise NotFoundException(message="Pasta de destino não encontrada.")
        # Previne ciclo na árvore
        curr: StorageFolder | None = target_parent
        while curr:
            if curr.id == folder.id:
                raise AppException(
                    message="Não é permitido mover uma pasta para dentro de si mesma ou de uma subpasta sua.",
                    status_code=400,
                )
            curr = folders_by_id.get(curr.parent_id) if curr.parent_id else None
        folder.parent_id = target_parent.id
        folder.scope = target_parent.scope

    new_name = (folder.name or "").strip()
    if new_name != old_name or folder.scope != old_scope or not (folder.slug or "").strip():
        folder.slug = await generate_unique_slug(
            session,
            StorageFolder,
            raw_value=new_name,
            scope_filters=[
                StorageFolder.workspace_id == workspace_id,
                StorageFolder.scope == folder.scope,
            ],
            fallback="pasta",
            max_length=160,
            exclude_id=folder.id,
        )

    if req.is_trashed is not None:
        if req.is_trashed and not perms.can_delete:
            raise ForbiddenException(message="Você não possui permissão para excluir esta pasta.")
        folder.is_trashed = bool(req.is_trashed)
        folder.trashed_at = _utcnow() if folder.is_trashed else None
        folder.trashed_by_user_id = user.id if folder.is_trashed else None

    session.add(folder)
    await session.commit()
    await session.refresh(folder)

    eff = resolve_folder_permissions(folder, folders_by_id, user, membership, scope=folder.scope)
    return StorageFolderResponse(
        id=folder.id,
        workspace_id=folder.workspace_id,
        parent_id=folder.parent_id,
        scope=folder.scope,
        owner_user_id=folder.owner_user_id,
        owner_name=folder.owner.full_name if folder.owner else None,
        name=folder.name,
        slug=folder.slug,
        color=folder.color,
        description=folder.description,
        acl_rules=folder.acl_rules or {},
        is_trashed=folder.is_trashed,
        trashed_at=folder.trashed_at,
        effective_permissions=eff,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


async def get_storage_explorer(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    scope: str = "shared",
    folder_id: uuid.UUID | str | None = None,
    module_key: str | None = None,
    context_group: str | None = None,
    context_id: str | None = None,
    search: str | None = None,
    media_group: str | None = None,
    person_id: uuid.UUID | None = None,
    storage_tier: str | None = None,
    pin_local: bool | None = None,
) -> StorageExplorerResponse:
    """Retorna a árvore de diretórios, subpastas, arquivos, permissões efetivas e estatísticas do Gerenciador de Arquivos."""
    clean_scope = (scope or "shared").strip().lower()
    if clean_scope not in ("home", "personal", "shared", "module", "trash", "all"):
        clean_scope = "shared"

    folders_res = await session.execute(
        select(StorageFolder)
        .where(StorageFolder.workspace_id == workspace_id)
        .order_by(StorageFolder.name.asc())
    )
    all_folders = list(folders_res.scalars().all())
    folders_by_id = {f.id: f for f in all_folders}

    shares_count_res = await session.execute(
        select(func.count(StorageShareLink.id)).where(
            StorageShareLink.workspace_id == workspace_id,
            StorageShareLink.is_active.is_(True),
        )
    )
    active_shares_count = int(shares_count_res.scalar() or 0)

    folder_perms_map: dict[uuid.UUID, FolderEffectivePermissions] = {
        fl.id: resolve_folder_permissions(fl, folders_by_id, user, membership, scope=fl.scope)
        for fl in all_folders
    }
    denied_folder_ids: set[uuid.UUID] = {
        fl_id for fl_id, perms in folder_perms_map.items() if not perms.can_view
    }

    # Predicados SQL booleanos livres de NULL (three-valued logic safe para SQLite e PostgreSQL)
    scope_coalesced = func.coalesce(StoredFile.scope, "")
    entity_type_coalesced = func.coalesce(StoredFile.entity_type, "")
    has_legacy_entity_cond = entity_type_coalesced != ""

    effective_scope_personal = scope_coalesced == "personal"
    effective_scope_module = or_(
        scope_coalesced == "module",
        and_(scope_coalesced == "", has_legacy_entity_cond),
    )
    personal_privacy_cond = or_(
        ~effective_scope_personal,
        StoredFile.uploaded_by_user_id == user.id,
    )
    folder_acl_conds: list[Any] = (
        [or_(StoredFile.folder_id.is_(None), StoredFile.folder_id.notin_(denied_folder_ids))]
        if denied_folder_ids
        else []
    )
    has_module_link_exists = exists(
        select(StorageFileModuleLink.id).where(
            StorageFileModuleLink.workspace_id == workspace_id,
            StorageFileModuleLink.file_id == StoredFile.id,
        )
    )
    has_module_marker = or_(
        effective_scope_module,
        and_(has_legacy_entity_cond, func.lower(entity_type_coalesced) != "user_avatar"),
        has_module_link_exists,
    )

    # Estatísticas globais do Workspace via agregação SQL (respeitando privacidade de pastas pessoais)
    is_visible_trash = and_(StoredFile.is_trashed.is_(True), personal_privacy_cond)
    is_visible_active_personal = and_(
        StoredFile.is_trashed.is_(False),
        effective_scope_personal,
        StoredFile.uploaded_by_user_id == user.id,
    )
    is_visible_active_shared = and_(
        StoredFile.is_trashed.is_(False),
        ~effective_scope_personal,
        ~effective_scope_module,
    )
    is_visible_active_with_module = and_(
        StoredFile.is_trashed.is_(False),
        personal_privacy_cond,
        has_module_marker,
    )
    is_visible_active_any = and_(
        StoredFile.is_trashed.is_(False),
        personal_privacy_cond,
    )

    tier_coalesced = func.coalesce(StoredFile.storage_tier, "local")
    is_tier_local = and_(is_visible_active_any, tier_coalesced == "local")
    is_tier_synced = and_(is_visible_active_any, tier_coalesced == "synced")
    is_tier_cloud_only = and_(is_visible_active_any, tier_coalesced == "cloud_only")
    is_pinned_local = and_(is_visible_active_any, StoredFile.pin_local.is_(True))

    stats_row = (
        await session.execute(
            select(
                func.coalesce(func.sum(case((is_visible_active_personal, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_active_shared, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_active_with_module, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_trash, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_active_personal, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_active_shared, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_active_with_module, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_trash, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_visible_active_any, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_tier_local, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_tier_local, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_tier_synced, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_tier_synced, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_tier_cloud_only, 1), else_=0)), 0),
                func.coalesce(func.sum(case((is_tier_cloud_only, StoredFile.file_size_bytes), else_=0)), 0),
                func.coalesce(func.sum(case((is_pinned_local, 1), else_=0)), 0),
            ).where(StoredFile.workspace_id == workspace_id)
        )
    ).one()

    personal_bytes = int(stats_row[0] or 0)
    shared_bytes = int(stats_row[1] or 0)
    module_bytes = int(stats_row[2] or 0)
    trash_bytes = int(stats_row[3] or 0)
    personal_files_count = int(stats_row[4] or 0)
    shared_files_count = int(stats_row[5] or 0)
    module_files_count = int(stats_row[6] or 0)
    trash_files_count = int(stats_row[7] or 0)
    visible_active_files = int(stats_row[8] or 0)
    local_only_count = int(stats_row[9] or 0)
    local_only_bytes = int(stats_row[10] or 0)
    synced_count = int(stats_row[11] or 0)
    synced_bytes = int(stats_row[12] or 0)
    cloud_only_count = int(stats_row[13] or 0)
    cloud_only_bytes = int(stats_row[14] or 0)
    pinned_count = int(stats_row[15] or 0)

    cloud_policy = (
        await session.execute(
            select(StorageCloudPolicy).where(StorageCloudPolicy.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    # Contadores por pasta via GROUP BY SQL (subpastas e arquivos não excluídos)
    subfolders_count_map: dict[uuid.UUID, int] = {}
    files_count_map: dict[uuid.UUID, int] = {}
    folder_bytes_map: dict[uuid.UUID, int] = {}

    for fl in all_folders:
        if not fl.is_trashed and fl.parent_id:
            subfolders_count_map[fl.parent_id] = subfolders_count_map.get(fl.parent_id, 0) + 1

    folder_stats_rows = (
        await session.execute(
            select(
                StoredFile.folder_id,
                func.count(StoredFile.id),
                func.coalesce(func.sum(StoredFile.file_size_bytes), 0),
            )
            .where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.is_trashed.is_(False),
                StoredFile.folder_id.is_not(None),
                personal_privacy_cond,
            )
            .group_by(StoredFile.folder_id)
        )
    ).all()
    for fld_id, f_cnt, f_bytes in folder_stats_rows:
        if fld_id is not None:
            files_count_map[fld_id] = int(f_cnt or 0)
            folder_bytes_map[fld_id] = int(f_bytes or 0)

    # Resolve pasta atual se informada (aceita UUID ou slug)
    current_folder_obj: StorageFolder | None = None
    if folder_id is not None and str(folder_id).strip():
        raw_folder_ref = str(folder_id).strip()
        parsed_folder_uuid = try_parse_uuid(folder_id)
        if parsed_folder_uuid is not None:
            current_folder_obj = folders_by_id.get(parsed_folder_uuid)
        else:
            clean_ref = raw_folder_ref.lower()
            eligible = [
                fl
                for fl in all_folders
                if (fl.slug or "").strip().lower() == clean_ref
                and (fl.scope != "personal" or fl.owner_user_id == user.id)
                and (clean_scope not in ("personal", "shared") or fl.scope == clean_scope)
            ]
            current_folder_obj = next(
                (fl for fl in eligible if not fl.is_trashed),
                eligible[0] if eligible else None,
            )
        if not current_folder_obj:
            raise NotFoundException(message="Pasta não encontrada.")
        clean_scope = current_folder_obj.scope

    resolved_folder_id: uuid.UUID | None = current_folder_obj.id if current_folder_obj else None

    eff_perms = resolve_folder_permissions(
        current_folder_obj, folders_by_id, user, membership, scope=clean_scope
    )
    if not eff_perms.can_view:
        raise ForbiddenException(message="Você não possui permissão de visualização nesta pasta.")

    # Monta Breadcrumbs
    breadcrumbs: list[StorageBreadcrumbItem] = []
    if current_folder_obj:
        chain: list[StorageFolder] = []
        curr: StorageFolder | None = current_folder_obj
        visited: set[uuid.UUID] = set()
        while curr and curr.id not in visited:
            visited.add(curr.id)
            chain.append(curr)
            curr = folders_by_id.get(curr.parent_id) if curr.parent_id else None
        for node in reversed(chain):
            breadcrumbs.append(
                StorageBreadcrumbItem(
                    id=node.id,
                    name=node.name,
                    slug=node.slug,
                    scope=node.scope,
                )
            )

    # Monta Árvore Lateral de Pastas (somente pastas visíveis ao usuário)
    tree_nodes: list[StorageFolderTreeNode] = []
    visible_folders_count = 0
    personal_folders_count = 0
    shared_folders_count = 0
    for fl in all_folders:
        if fl.is_trashed:
            continue
        if fl.scope == "personal" and fl.owner_user_id != user.id:
            continue
        fl_perms = resolve_folder_permissions(fl, folders_by_id, user, membership, scope=fl.scope)
        if not fl_perms.can_view:
            continue
        visible_folders_count += 1
        if fl.scope == "personal":
            personal_folders_count += 1
        else:
            shared_folders_count += 1
        tree_nodes.append(
            StorageFolderTreeNode(
                id=fl.id,
                parent_id=fl.parent_id,
                scope=fl.scope,
                name=fl.name,
                slug=fl.slug,
                color=fl.color,
                description=fl.description,
                acl_rules=fl.acl_rules or {},
                effective_permissions=fl_perms,
                files_count=files_count_map.get(fl.id, 0),
                subfolders_count=subfolders_count_map.get(fl.id, 0),
            )
        )

    def _serialize_folder(fl: StorageFolder) -> StorageFolderResponse:
        fl_perms = resolve_folder_permissions(fl, folders_by_id, user, membership, scope=fl.scope)
        return StorageFolderResponse(
            id=fl.id,
            workspace_id=fl.workspace_id,
            parent_id=fl.parent_id,
            scope=fl.scope,
            owner_user_id=fl.owner_user_id,
            owner_name=fl.owner.full_name if fl.owner else None,
            name=fl.name,
            slug=fl.slug,
            color=fl.color,
            description=fl.description,
            acl_rules=fl.acl_rules or {},
            is_trashed=fl.is_trashed,
            trashed_at=fl.trashed_at,
            subfolders_count=subfolders_count_map.get(fl.id, 0),
            files_count=files_count_map.get(fl.id, 0),
            total_bytes=folder_bytes_map.get(fl.id, 0),
            effective_permissions=fl_perms,
            created_at=fl.created_at,
            updated_at=fl.updated_at,
        )

    q_term = search.strip().lower() if search and search.strip() else None
    m_group = media_group.strip().lower() if media_group and media_group.strip() else None
    clean_tier = storage_tier.strip().lower() if storage_tier and storage_tier.strip() else None
    has_active_filter = bool(q_term or m_group or person_id or clean_tier or pin_local is not None or (clean_scope == "all" and module_key))

    def _build_common_filter_conditions() -> list[Any]:
        conds: list[Any] = []
        if clean_tier and clean_tier in ("local", "synced", "cloud_only"):
            conds.append(func.coalesce(StoredFile.storage_tier, "local") == clean_tier)
        if pin_local is not None:
            conds.append(StoredFile.pin_local.is_(bool(pin_local)))
        if person_id:
            person_exists = exists(
                select(StorageFilePersonLink.id).where(
                    StorageFilePersonLink.workspace_id == workspace_id,
                    StorageFilePersonLink.file_id == StoredFile.id,
                    StorageFilePersonLink.person_id == person_id,
                )
            )
            conds.append(
                or_(
                    person_exists,
                    and_(
                        func.lower(entity_type_coalesced).in_(("pessoas", "person")),
                        StoredFile.entity_id == str(person_id),
                    ),
                )
            )
        if m_group:
            ct_lower = func.lower(func.coalesce(StoredFile.content_type, ""))
            fn_lower = func.lower(func.coalesce(StoredFile.filename, ""))
            if m_group == "image":
                conds.append(ct_lower.like("image/%"))
            elif m_group == "video":
                conds.append(ct_lower.like("video/%"))
            elif m_group == "audio":
                conds.append(ct_lower.like("audio/%"))
            elif m_group == "document":
                conds.append(
                    or_(
                        ct_lower.like("text/%"),
                        ct_lower.like("%pdf%"),
                        ct_lower.like("%word%"),
                        ct_lower.like("%vnd.%"),
                        ct_lower.like("%json%"),
                        *[fn_lower.like(f"%{ext}") for ext in TEXT_EDITABLE_EXTENSIONS],
                    )
                )
        if q_term:
            pat = f"%{q_term}%"
            person_search_exists = exists(
                select(StorageFilePersonLink.id)
                .join(PessoasPerson, PessoasPerson.id == StorageFilePersonLink.person_id)
                .where(
                    StorageFilePersonLink.workspace_id == workspace_id,
                    StorageFilePersonLink.file_id == StoredFile.id,
                    or_(
                        func.lower(func.coalesce(PessoasPerson.name, "")).like(pat),
                        func.lower(func.coalesce(PessoasPerson.profile_name, "")).like(pat),
                        func.lower(func.coalesce(PessoasPerson.doc_num, "")).like(pat),
                        func.lower(func.coalesce(StorageFilePersonLink.role_label, "")).like(pat),
                    ),
                )
            )
            module_search_exists = exists(
                select(StorageFileModuleLink.id).where(
                    StorageFileModuleLink.workspace_id == workspace_id,
                    StorageFileModuleLink.file_id == StoredFile.id,
                    or_(
                        func.lower(func.coalesce(StorageFileModuleLink.context_label, "")).like(pat),
                        func.lower(func.coalesce(StorageFileModuleLink.sender_name, "")).like(pat),
                        func.lower(func.coalesce(StorageFileModuleLink.caption, "")).like(pat),
                        func.lower(func.coalesce(StorageFileModuleLink.module_key, "")).like(pat),
                    ),
                )
            )
            search_clauses: list[Any] = [
                func.lower(func.coalesce(StoredFile.code, "")).like(pat),
                func.lower(func.coalesce(StoredFile.filename, "")).like(pat),
                func.lower(func.coalesce(StoredFile.description, "")).like(pat),
                func.lower(func.coalesce(StoredFile.category, "")).like(pat),
                func.lower(entity_type_coalesced).like(pat),
                func.lower(func.coalesce(cast(StoredFile.tags, String), "")).like(pat),
                person_search_exists,
                module_search_exists,
            ]
            clean_hex = q_term.removeprefix("arq-")
            if (
                q_term.startswith("arq-") or re.fullmatch(r"[0-9a-f]{2,4}", clean_hex)
            ) and clean_hex:
                search_clauses.append(
                    and_(
                        func.coalesce(StoredFile.code, "") == "",
                        func.replace(func.lower(cast(StoredFile.id, String)), "-", "").like(f"{clean_hex}%"),
                    )
                )
            elif q_term in ("arq", "arq-"):
                search_clauses.append(func.coalesce(StoredFile.code, "") == "")
            conds.append(or_(*search_clauses))
        return conds

    common_filter_conds = _build_common_filter_conditions()
    file_conds: list[Any] = [StoredFile.workspace_id == workspace_id, *common_filter_conds]
    file_limit = 500
    out_folders: list[StorageFolderResponse] = []
    out_files: list[StoredFileResponse] = []
    module_buckets: list[StorageModuleBucketSummary] = []

    if clean_scope == "trash":
        for fl in all_folders:
            if not fl.is_trashed:
                continue
            if fl.scope == "personal" and fl.owner_user_id != user.id:
                continue
            if q_term and q_term not in fl.name.lower():
                continue
            out_folders.append(_serialize_folder(fl))

        file_conds.extend([StoredFile.is_trashed.is_(True), personal_privacy_cond])
        file_limit = 500

    elif clean_scope == "module":
        file_conds.extend([StoredFile.is_trashed.is_(False), personal_privacy_cond, *folder_acl_conds])

        clean_mod = normalize_module_key(module_key) if module_key else ""
        if module_key and module_key.strip().lower() in ("all", "*"):
            clean_mod = ""
        cg = context_group.strip().lower() if context_group and context_group.strip() else None
        cid = context_id.strip() if context_id and context_id.strip() else None

        link_filter_conds: list[Any] = [
            StorageFileModuleLink.workspace_id == workspace_id,
            StorageFileModuleLink.file_id == StoredFile.id,
        ]
        if clean_mod:
            link_filter_conds.append(
                StorageFileModuleLink.module_key.in_(expand_module_key_aliases(clean_mod))
            )
        if cg:
            link_filter_conds.append(
                func.lower(StorageFileModuleLink.context_group).in_(
                    expand_context_group_aliases(clean_mod, cg)
                )
            )
        if cid:
            link_filter_conds.append(StorageFileModuleLink.context_id == cid)

        link_match_exists = exists(select(StorageFileModuleLink.id).where(*link_filter_conds))

        legacy_conds: list[Any] = [
            ~has_module_link_exists,
            or_(
                effective_scope_module,
                and_(
                    has_legacy_entity_cond,
                    func.lower(entity_type_coalesced) != "user_avatar",
                ),
            ),
        ]
        if clean_mod:
            legacy_conds.append(build_legacy_module_key_condition(StoredFile.entity_type, clean_mod))
        if cid:
            legacy_conds.append(StoredFile.entity_id == cid)

        if cg:
            file_conds.append(link_match_exists)
        else:
            file_conds.append(or_(link_match_exists, and_(*legacy_conds)))

        file_limit = 500 if (cid or has_active_filter) else 200
        module_buckets = await build_module_buckets_sql(
            session=session,
            workspace_id=workspace_id,
            current_user_id=user.id,
            denied_folder_ids=denied_folder_ids,
            extra_file_conditions=common_filter_conds,
        )

    elif clean_scope == "home":
        sorted_home_folders = sorted(
            all_folders,
            key=lambda item: (0 if item.scope == "personal" else 1, item.name.lower()),
        )
        for fl in sorted_home_folders:
            if fl.is_trashed:
                continue
            if fl.scope == "personal" and fl.owner_user_id != user.id:
                continue
            if not folder_perms_map[fl.id].can_view:
                continue
            if q_term and q_term not in fl.name.lower() and not (fl.description and q_term in fl.description.lower()):
                continue
            out_folders.append(_serialize_folder(fl))

        file_conds.extend([StoredFile.is_trashed.is_(False), personal_privacy_cond, *folder_acl_conds])
        file_limit = 500 if has_active_filter else 200
        module_buckets = await build_module_buckets_sql(
            session=session,
            workspace_id=workspace_id,
            current_user_id=user.id,
            denied_folder_ids=denied_folder_ids,
        )

    else:
        # Escopos 'personal', 'shared' ou 'all'
        for fl in all_folders:
            if fl.is_trashed:
                continue
            if clean_scope == "personal" and (fl.scope != "personal" or fl.owner_user_id != user.id):
                continue
            if clean_scope == "shared" and fl.scope != "shared":
                continue
            if clean_scope == "all" and fl.scope == "personal" and fl.owner_user_id != user.id:
                continue
            if not folder_perms_map[fl.id].can_view:
                continue
            if q_term:
                if q_term in fl.name.lower() or (fl.description and q_term in fl.description.lower()):
                    out_folders.append(_serialize_folder(fl))
            else:
                if fl.parent_id == resolved_folder_id:
                    out_folders.append(_serialize_folder(fl))

        file_conds.extend([StoredFile.is_trashed.is_(False), *folder_acl_conds])
        if clean_scope == "personal":
            file_conds.extend([effective_scope_personal, StoredFile.uploaded_by_user_id == user.id])
        elif clean_scope == "shared":
            file_conds.append(~effective_scope_personal)
            if resolved_folder_id is None and not has_active_filter:
                # Mantém raiz de Compartilhados limpa mostrando anexos exclusivos de módulos apenas em pasta ou busca
                file_conds.append(~effective_scope_module)
        elif clean_scope == "all":
            file_conds.append(personal_privacy_cond)
            clean_mod = normalize_module_key(module_key) if module_key else ""
            if module_key and module_key.strip().lower() in ("all", "*"):
                clean_mod = ""
            if clean_mod:
                mod_link_exists = exists(
                    select(StorageFileModuleLink.id).where(
                        StorageFileModuleLink.workspace_id == workspace_id,
                        StorageFileModuleLink.file_id == StoredFile.id,
                        StorageFileModuleLink.module_key.in_(expand_module_key_aliases(clean_mod)),
                    )
                )
                file_conds.append(
                    or_(
                        mod_link_exists,
                        build_legacy_module_key_condition(StoredFile.entity_type, clean_mod),
                    )
                )
            module_buckets = await build_module_buckets_sql(
                session=session,
                workspace_id=workspace_id,
                current_user_id=user.id,
                denied_folder_ids=denied_folder_ids,
            )

        if resolved_folder_id is not None:
            file_conds.append(StoredFile.folder_id == resolved_folder_id)
        elif not has_active_filter and clean_scope in ("personal", "shared"):
            file_conds.append(StoredFile.folder_id.is_(None))

        if clean_scope == "all":
            file_limit = 500 if (has_active_filter or resolved_folder_id is not None) else 200
        else:
            file_limit = 500

    selected_files_res = await session.execute(
        select(StoredFile)
        .where(*file_conds)
        .options(
            selectinload(StoredFile.person_links).selectinload(StorageFilePersonLink.person),
            selectinload(StoredFile.module_links),
        )
        .order_by(
            func.coalesce(StoredFile.updated_at, StoredFile.created_at).desc(),
            StoredFile.created_at.desc(),
        )
        .limit(file_limit)
    )
    out_files = [map_file_to_response(fi) for fi in selected_files_res.scalars().all()]

    frontend_url = settings.FRONTEND_URL or ""
    default_host_repo = (
        "/var/repo/dev2-sf.redepronta.com/uploads"
        if ("dev2-" in frontend_url or "dev-" in frontend_url)
        else "/var/repo/sf.redepronta.com/uploads"
    )
    host_repo_path = (settings.STORAGE_HOST_PATH or default_host_repo).rstrip("/")
    ws_segment = await _resolve_workspace_storage_segment(session, workspace_id)
    workspace_repo_path = f"{host_repo_path}/{ws_segment}"

    stats = StorageExplorerStats(
        personal_bytes=personal_bytes,
        shared_bytes=shared_bytes,
        module_bytes=module_bytes,
        trash_bytes=trash_bytes,
        personal_files_count=personal_files_count,
        shared_files_count=shared_files_count,
        module_files_count=module_files_count,
        trash_files_count=trash_files_count,
        personal_folders_count=personal_folders_count,
        shared_folders_count=shared_folders_count,
        total_files=visible_active_files,
        total_folders=visible_folders_count,
        active_shares=active_shares_count,
        host_repository_path=host_repo_path,
        workspace_repository_path=workspace_repo_path,
        local_only_count=local_only_count,
        local_only_bytes=local_only_bytes,
        synced_count=synced_count,
        synced_bytes=synced_bytes,
        cloud_only_count=cloud_only_count,
        cloud_only_bytes=cloud_only_bytes,
        pinned_count=pinned_count,
        saved_local_bytes=cloud_only_bytes,
        retention_days=cloud_policy.retention_days if cloud_policy else settings.STORAGE_CLOUD_RETENTION_DAYS,
        cloud_enabled=bool(settings.STORAGE_CLOUD_ENABLED and (cloud_policy.enabled if cloud_policy else True)),
        last_sync_run_at=cloud_policy.last_sync_run_at if cloud_policy else None,
        last_offload_run_at=cloud_policy.last_offload_run_at if cloud_policy else None,
    )

    return StorageExplorerResponse(
        scope=clean_scope,
        current_folder=_serialize_folder(current_folder_obj) if current_folder_obj else None,
        breadcrumbs=breadcrumbs,
        effective_permissions=eff_perms,
        folder_tree=tree_nodes,
        folders=out_folders,
        files=out_files,
        module_buckets=module_buckets,
        stats=stats,
    )


async def create_text_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    req: StorageTextFileCreateRequest,
) -> StoredFileResponse:
    """Cria um novo arquivo de texto/Markdown/JSON/Código diretamente pelo navegador."""
    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}

    target_folder = folders_by_id.get(req.folder_id) if req.folder_id else None
    scope = target_folder.scope if target_folder else (req.scope or "shared").strip().lower()
    perms = resolve_folder_permissions(target_folder, folders_by_id, user, membership, scope=scope)
    if not perms.can_upload:
        raise ForbiddenException(message="Você não possui permissão para criar arquivos nesta pasta.")

    raw_bytes = (req.content or "").encode("utf-8")
    ctype = guess_text_content_type(req.filename, req.content_type)
    stored = await upload_workspace_file(
        session=session,
        workspace_id=workspace_id,
        user_id=user.id,
        filename=req.filename,
        content_type=ctype,
        data=raw_bytes,
        description=req.description,
        folder_id=req.folder_id,
        scope=scope,
        person_links=req.person_links,
    )
    return map_file_to_response(stored)


async def read_text_file_content(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
) -> StorageTextFileContentResponse:
    """Lê o conteúdo UTF-8 de um arquivo de texto/código para exibição/edição no navegador."""
    file = await get_stored_file(session, file_id)
    if file.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não pertence a este workspace.")

    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}
    parent_folder = folders_by_id.get(file.folder_id) if file.folder_id else None
    perms = resolve_folder_permissions(
        parent_folder, folders_by_id, user, membership, scope=file.scope or "shared"
    )
    if not perms.can_view:
        raise ForbiddenException(message="Sem permissão para visualizar este arquivo.")

    from src.slices.storage.cloud_tier import ensure_file_local_hydrated

    await ensure_file_local_hydrated(session, file, touch_access=True)
    raw_bytes = read_bytes(file.storage_path)
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1", errors="replace")

    return StorageTextFileContentResponse(
        file_id=file.id,
        code=format_file_code(file),
        filename=file.filename,
        content_type=file.content_type,
        file_size_bytes=file.file_size_bytes,
        content=text,
        host_file_path=build_host_file_path(file.storage_path),
        updated_at=file.updated_at,
    )


async def update_text_file_content(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    req: StorageTextFileUpdateRequest,
) -> StoredFileResponse:
    """Salva edições feitas no Editor de Texto/Código integrado no navegador."""
    file = await get_stored_file(session, file_id)
    if file.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não pertence a este workspace.")

    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}
    parent_folder = folders_by_id.get(file.folder_id) if file.folder_id else None
    perms = resolve_folder_permissions(
        parent_folder, folders_by_id, user, membership, scope=file.scope or "shared"
    )
    if not perms.can_edit:
        raise ForbiddenException(message="Você não possui permissão para editar este arquivo.")

    data = req.content.encode("utf-8")
    updated = await replace_workspace_file_content(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        data=data,
        content_type=guess_text_content_type(req.filename or file.filename, file.content_type),
        filename=req.filename,
        user=user,
        membership=membership,
    )
    return map_file_to_response(updated)


async def read_spreadsheet_preview(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    user: User | None,
    membership: WorkspaceMember | None,
    max_rows: int = 500,
) -> StorageSpreadsheetPreviewResponse:
    """Lê e estrutura as abas e linhas de uma planilha (.xlsx, .xlsm, .ods, .xls) respeitando ACL e escopo."""
    file = await get_stored_file(session, file_id)
    if file.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não pertence a este workspace.")

    if user:
        folders_res = await session.execute(
            select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
        )
        folders_by_id = {f.id: f for f in folders_res.scalars().all()}
        parent_folder = folders_by_id.get(file.folder_id) if file.folder_id else None
        perms = resolve_folder_permissions(
            parent_folder, folders_by_id, user, membership, scope=file.scope or "shared"
        )
        if not perms.can_view:
            raise ForbiddenException(message="Sem permissão para visualizar esta planilha.")

    from src.slices.storage.cloud_tier import ensure_file_local_hydrated

    await ensure_file_local_hydrated(session, file, touch_access=True)
    safe_max_rows = max(1, min(2000, int(max_rows or 500)))
    sheets = await asyncio.to_thread(
        _read_and_parse_spreadsheet_sync,
        file.storage_path,
        file.filename,
        safe_max_rows,
    )

    return StorageSpreadsheetPreviewResponse(
        file_id=file.id,
        code=format_file_code(file),
        filename=file.filename,
        content_type=file.content_type,
        file_size_bytes=file.file_size_bytes,
        max_rows_per_sheet=safe_max_rows,
        sheets=sheets,
        host_file_path=build_host_file_path(file.storage_path),
        updated_at=file.updated_at,
    )
