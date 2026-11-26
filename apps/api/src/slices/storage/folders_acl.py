import asyncio
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import generate_unique_slug, try_parse_uuid
from src.slices.auth.models import User
from src.slices.storage.core_io import (
    _file_has_person,
    _resolve_workspace_storage_segment,
    _utcnow,
    build_host_file_path,
    format_file_code,
    get_stored_file,
    guess_text_content_type,
    is_text_editable_file,
    map_file_to_response,
    read_bytes,
    replace_workspace_file_content,
    upload_workspace_file,
)
from src.slices.storage.models import (
    StorageFilePersonLink,
    StorageFolder,
    StorageShareLink,
    StoredFile,
)
from src.slices.storage.module_hub import build_module_buckets_and_select_files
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

    files_res = await session.execute(
        select(StoredFile)
        .where(StoredFile.workspace_id == workspace_id)
        .options(
            selectinload(StoredFile.person_links).selectinload(StorageFilePersonLink.person),
            selectinload(StoredFile.module_links),
        )
        .order_by(func.coalesce(StoredFile.updated_at, StoredFile.created_at).desc(), StoredFile.created_at.desc())
    )
    all_files = list(files_res.scalars().all())

    shares_count_res = await session.execute(
        select(func.count(StorageShareLink.id)).where(
            StorageShareLink.workspace_id == workspace_id,
            StorageShareLink.is_active.is_(True),
        )
    )
    active_shares_count = int(shares_count_res.scalar() or 0)

    # Estatísticas globais do Workspace (respeitando privacidade de pastas pessoais)
    personal_bytes = 0
    shared_bytes = 0
    module_bytes = 0
    trash_bytes = 0
    personal_files_count = 0
    shared_files_count = 0
    module_files_count = 0
    trash_files_count = 0
    visible_active_files = 0

    for f in all_files:
        f_scope = f.scope or ("module" if f.entity_type else "shared")
        has_module_link = bool(
            (f.entity_type and f.entity_type != "user_avatar")
            or f_scope == "module"
            or getattr(f, "module_links", None)
        )
        if f.is_trashed:
            if f_scope != "personal" or f.uploaded_by_user_id == user.id:
                trash_bytes += f.file_size_bytes
                trash_files_count += 1
            continue
        if f_scope == "personal":
            if f.uploaded_by_user_id == user.id:
                personal_bytes += f.file_size_bytes
                personal_files_count += 1
                visible_active_files += 1
                if has_module_link:
                    module_bytes += f.file_size_bytes
                    module_files_count += 1
        elif f_scope == "module":
            module_bytes += f.file_size_bytes
            module_files_count += 1
            visible_active_files += 1
        else:
            shared_bytes += f.file_size_bytes
            shared_files_count += 1
            visible_active_files += 1
            if has_module_link:
                module_bytes += f.file_size_bytes
                module_files_count += 1

    # Contadores por pasta (subpastas e arquivos não excluídos)
    subfolders_count_map: dict[uuid.UUID, int] = {}
    files_count_map: dict[uuid.UUID, int] = {}
    folder_bytes_map: dict[uuid.UUID, int] = {}

    for fl in all_folders:
        if not fl.is_trashed and fl.parent_id:
            subfolders_count_map[fl.parent_id] = subfolders_count_map.get(fl.parent_id, 0) + 1

    for fi in all_files:
        if not fi.is_trashed and fi.folder_id:
            files_count_map[fi.folder_id] = files_count_map.get(fi.folder_id, 0) + 1
            folder_bytes_map[fi.folder_id] = folder_bytes_map.get(fi.folder_id, 0) + fi.file_size_bytes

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

    def _matches_file_filter(fi: StoredFile) -> bool:
        if person_id and not _file_has_person(fi, person_id):
            return False
        if m_group:
            ct = (fi.content_type or "").lower()
            if m_group == "image" and not ct.startswith("image/"):
                return False
            if m_group == "video" and not ct.startswith("video/"):
                return False
            if m_group == "audio" and not ct.startswith("audio/"):
                return False
            if m_group == "document" and not (
                ct.startswith("text/")
                or "pdf" in ct
                or "word" in ct
                or "vnd." in ct
                or "json" in ct
                or is_text_editable_file(fi.filename, fi.content_type)
            ):
                return False
        if q_term:
            person_tokens: list[str] = []
            try:
                for lk in getattr(fi, "person_links", None) or []:
                    p_obj = getattr(lk, "person", None)
                    if p_obj:
                        if p_obj.name:
                            person_tokens.append(p_obj.name)
                        if p_obj.profile_name:
                            person_tokens.append(p_obj.profile_name)
                        if p_obj.doc_num:
                            person_tokens.append(p_obj.doc_num)
                    if lk.role_label:
                        person_tokens.append(lk.role_label)
            except Exception:
                pass
            module_tokens: list[str] = []
            try:
                for mlk in getattr(fi, "module_links", None) or []:
                    if mlk.context_label:
                        module_tokens.append(mlk.context_label)
                    if mlk.sender_name:
                        module_tokens.append(mlk.sender_name)
                    if mlk.caption:
                        module_tokens.append(mlk.caption)
                    if mlk.module_key:
                        module_tokens.append(mlk.module_key)
            except Exception:
                pass
            hay = " ".join(
                filter(
                    None,
                    [
                        format_file_code(fi),
                        fi.filename,
                        fi.description,
                        fi.category,
                        fi.entity_type,
                        " ".join(fi.tags or []),
                        " ".join(person_tokens),
                        " ".join(module_tokens),
                    ],
                )
            ).lower()
            if q_term not in hay:
                return False
        return True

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

        for fi in all_files:
            if not fi.is_trashed:
                continue
            if fi.scope == "personal" and fi.uploaded_by_user_id != user.id:
                continue
            if _matches_file_filter(fi):
                out_files.append(map_file_to_response(fi))

    elif clean_scope == "module":
        module_buckets, matched_mod_files = build_module_buckets_and_select_files(
            all_files=all_files,
            current_user_id=user.id,
            matches_filter_fn=_matches_file_filter,
            module_key=module_key,
            context_group=context_group,
            context_id=context_id,
        )
        out_files = [map_file_to_response(fi) for fi in matched_mod_files]

    elif clean_scope == "home":
        # Visão Inicial de Gestão de Arquivos: retorna todas as pastas visíveis (pessoais primeiro)
        # e todos os arquivos recentes visíveis (inclusive dentro de pastas)
        sorted_home_folders = sorted(
            all_folders,
            key=lambda item: (0 if item.scope == "personal" else 1, item.name.lower()),
        )
        for fl in sorted_home_folders:
            if fl.is_trashed:
                continue
            if fl.scope == "personal" and fl.owner_user_id != user.id:
                continue
            fl_perms = resolve_folder_permissions(fl, folders_by_id, user, membership, scope=fl.scope)
            if not fl_perms.can_view:
                continue
            if q_term and q_term not in fl.name.lower() and not (fl.description and q_term in fl.description.lower()):
                continue
            out_folders.append(_serialize_folder(fl))

        acl_visible_files: list[StoredFile] = []
        for fi in all_files:
            if fi.is_trashed:
                continue
            fi_scope = fi.scope or ("module" if fi.entity_type else "shared")
            if fi_scope == "personal" and fi.uploaded_by_user_id != user.id:
                continue
            if fi.folder_id:
                parent_fl = folders_by_id.get(fi.folder_id)
                if parent_fl:
                    fl_p = resolve_folder_permissions(
                        parent_fl, folders_by_id, user, membership, scope=parent_fl.scope
                    )
                    if not fl_p.can_view:
                        continue
            acl_visible_files.append(fi)
            if _matches_file_filter(fi) and (q_term or len(out_files) < 200):
                out_files.append(map_file_to_response(fi))

        module_buckets, _ = build_module_buckets_and_select_files(
            all_files=acl_visible_files,
            current_user_id=user.id,
            matches_filter_fn=lambda _f: True,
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

            fl_perms = resolve_folder_permissions(fl, folders_by_id, user, membership, scope=fl.scope)
            if not fl_perms.can_view:
                continue

            if q_term:
                if q_term in fl.name.lower() or (fl.description and q_term in fl.description.lower()):
                    out_folders.append(_serialize_folder(fl))
            else:
                if fl.parent_id == resolved_folder_id:
                    out_folders.append(_serialize_folder(fl))

        for fi in all_files:
            if fi.is_trashed:
                continue
            fi_scope = fi.scope or ("module" if fi.entity_type else "shared")
            if clean_scope == "personal":
                if fi_scope != "personal" or fi.uploaded_by_user_id != user.id:
                    continue
            elif clean_scope == "shared":
                if fi_scope == "personal":
                    continue
                if fi_scope == "module" and resolved_folder_id is None and fi.folder_id is None:
                    # Mantém raiz de Compartilhados limpa mostrando anexos exclusivos de módulos apenas em pasta ou busca
                    if not q_term and not m_group and not person_id:
                        continue
            elif clean_scope == "all":
                if fi_scope == "personal" and fi.uploaded_by_user_id != user.id:
                    continue

            if fi.folder_id:
                parent_fl = folders_by_id.get(fi.folder_id)
                if parent_fl:
                    fl_p = resolve_folder_permissions(
                        parent_fl, folders_by_id, user, membership, scope=parent_fl.scope
                    )
                    if not fl_p.can_view:
                        continue

            if q_term or m_group or person_id:
                if resolved_folder_id and fi.folder_id != resolved_folder_id:
                    continue
                if _matches_file_filter(fi):
                    out_files.append(map_file_to_response(fi))
            else:
                if fi.folder_id == resolved_folder_id:
                    out_files.append(map_file_to_response(fi))

    default_host_repo = (
        "/var/repo/dev-softforge.redepronta.com/uploads"
        if "dev-" in (settings.FRONTEND_URL or "")
        else "/var/repo/softforge.redepronta.com/uploads"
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
