import hashlib
import io
import mimetypes
import re
import secrets
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.accel import extract_image_dimensions, sha256_bytes
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StorageFilePersonLink, StorageFolder, StorageShareLink, StoredFile
from src.slices.storage.schemas import (
    FolderEffectivePermissions,
    StorageBatchActionRequest,
    StorageBatchActionResponse,
    StorageBreadcrumbItem,
    StorageExplorerResponse,
    StorageExplorerStats,
    StorageFilePersonLinkInput,
    StorageFilePersonLinkResponse,
    StorageFolderCreateRequest,
    StorageFolderResponse,
    StorageFolderTreeNode,
    StorageFolderUpdateRequest,
    StorageModuleBucketSummary,
    StoragePublicShareInfoResponse,
    StorageShareLinkCreateRequest,
    StorageShareLinkResponse,
    StorageTextFileContentResponse,
    StorageTextFileCreateRequest,
    StorageTextFileUpdateRequest,
    StoredFileResponse,
    StoredFileUpdateRequest,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

TEXT_EDITABLE_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".csv",
    ".tsv",
    ".yaml",
    ".yml",
    ".xml",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".py",
    ".sh",
    ".bash",
    ".sql",
    ".toml",
    ".ini",
    ".conf",
    ".log",
    ".env",
}

MODULE_LABELS_MAP: dict[str, str] = {
    "projects": "Projetos",
    "project": "Projetos",
    "dev_tasks": "Tarefas IA",
    "dev_task": "Tarefas IA",
    "knowledge": "Conhecimento (RAG)",
    "knowledge_document": "Conhecimento (RAG)",
    "tickets": "Tickets & Chamados",
    "ticket": "Tickets & Chamados",
    "suprimentos": "Suprimentos & Estoque",
    "financas": "Finanças",
    "pessoas": "Pessoas",
    "whatsapp": "Conversa / WhatsApp",
    "tenant_branding": "Identidade da Empresa",
    "general": "Geral / Sem Vínculo",
}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def sanitize_filename(filename: str) -> str:
    """Sanitiza o nome original do arquivo removendo caracteres perigosos."""
    clean = re.sub(r"[^\w\.-]", "_", filename.strip())
    return clean or "arquivo_anexo"


def is_text_editable_file(filename: str, content_type: str | None) -> bool:
    """Identifica se um arquivo pode ser aberto e editado no Editor de Texto/Código integrado."""
    ct = (content_type or "").lower()
    if ct.startswith("text/") or ct in (
        "application/json",
        "application/xml",
        "application/javascript",
        "application/x-yaml",
        "application/sql",
    ):
        return True
    ext = Path(filename or "").suffix.lower()
    return ext in TEXT_EDITABLE_EXTENSIONS


def guess_text_content_type(filename: str, explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    ext = Path(filename).suffix.lower()
    if ext in (".md", ".markdown"):
        return "text/markdown; charset=utf-8"
    if ext == ".json":
        return "application/json; charset=utf-8"
    if ext == ".csv":
        return "text/csv; charset=utf-8"
    if ext in (".yaml", ".yml"):
        return "text/yaml; charset=utf-8"
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "text/plain; charset=utf-8"


def compute_sha256(data: bytes) -> str:
    """Calcula o hash SHA-256 dos bytes do arquivo via motor nativo Rust (sf_accel)."""
    return sha256_bytes(data)


def get_local_storage_root() -> Path:
    """Retorna o diretório base para armazenamento local de uploads."""
    root = Path(settings.STORAGE_LOCAL_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_bytes(storage_path: str, data: bytes) -> None:
    """Persiste os bytes no backend configurado (padrão local em dev/testes)."""
    root = get_local_storage_root()
    target = (root / storage_path).resolve()
    if not target.is_relative_to(root):
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def read_bytes(storage_path: str) -> bytes:
    """Lê os bytes do arquivo a partir do storage."""
    root = get_local_storage_root()
    target = (root / storage_path).resolve()
    if not target.is_relative_to(root):
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    if not target.exists():
        raise NotFoundException(message="Arquivo físico não encontrado no storage.")
    return target.read_bytes()


def delete_bytes(storage_path: str | None) -> None:
    """Remove os bytes físicos do arquivo do storage."""
    if not storage_path:
        return
    root = get_local_storage_root()
    target = (root / storage_path).resolve()
    if not target.is_relative_to(root):
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    if target.exists():
        target.unlink()


def _extract_dimensions_fallback(data: bytes) -> tuple[int | None, int | None]:
    """Extrai dimensões (width, height) de PNG, GIF, JPEG ou WebP via motor Rust (sf_accel)."""
    return extract_image_dimensions(data)


def process_image_and_thumbnail(
    data: bytes,
    content_type: str,
    storage_path: str,
) -> tuple[int | None, int | None, str | None]:
    """Extrai (width, height) e gera miniatura WebP quando o arquivo é uma imagem."""
    is_image = (content_type or "").lower().startswith("image/") or data.startswith(
        (b"\x89PNG\r\n\x1a\n", b"\xff\xd8", b"GIF87a", b"GIF89a", b"RIFF")
    )
    if not is_image:
        return None, None, None

    thumb_path = f"{storage_path}_thumb.webp"
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as img:
            transposed = ImageOps.exif_transpose(img)
            width, height = transposed.size
            thumb_img = transposed.copy()
            thumb_img.thumbnail((400, 400))
            if thumb_img.mode not in ("RGB", "RGBA"):
                thumb_img = thumb_img.convert("RGBA")
            buf = io.BytesIO()
            thumb_img.save(buf, format="WEBP", quality=85)
            save_bytes(thumb_path, buf.getvalue())
            return width, height, thumb_path
    except Exception:
        w, h = _extract_dimensions_fallback(data)
        if w and h:
            save_bytes(thumb_path, data)
            return w, h, thumb_path
        return None, None, None


def resolve_host_repository_path() -> str:
    """Retorna o caminho físico base no servidor host (/var/repo/...) para os arquivos de storage."""
    default_host_repo = (
        "/var/repo/dev-softforge.redepronta.com/uploads"
        if "dev-" in (settings.FRONTEND_URL or "")
        else "/var/repo/softforge.redepronta.com/uploads"
    )
    return (settings.STORAGE_HOST_PATH or default_host_repo).rstrip("/")


def build_host_file_path(storage_path: str | None) -> str | None:
    """Retorna o caminho físico absoluto do arquivo no servidor (/var/repo/...) para uso direto por agentes."""
    if not storage_path:
        return None
    return f"{resolve_host_repository_path()}/{storage_path.lstrip('/')}"


def format_file_code(f: StoredFile) -> str:
    """Retorna o código curto do arquivo no formato ARQ-XXXX."""
    if getattr(f, "code", None) and str(f.code).strip():
        return str(f.code).strip().upper()
    return f"ARQ-{str(f.id).replace('-', '')[:4].upper()}"


async def generate_unique_file_code(
    session: AsyncSession,
    workspace_id: uuid.UUID | None = None,
    file_id: uuid.UUID | None = None,
) -> str:
    """Gera um código curto único no formato ARQ-XXXX (4 caracteres hexadecimais/alfanuméricos)."""
    alphabet = "0123456789ABCDEF"
    candidates: list[str] = []
    if file_id:
        candidates.append(f"ARQ-{file_id.hex[:4].upper()}")
    for _ in range(12):
        suffix = "".join(secrets.choice(alphabet) for _ in range(4))
        candidates.append(f"ARQ-{suffix}")

    for candidate in candidates:
        stmt = select(StoredFile.id).where(StoredFile.code == candidate)
        if workspace_id:
            stmt = stmt.where(StoredFile.workspace_id == workspace_id)
        res = await session.execute(stmt.limit(1))
        if res.scalar_one_or_none() is None:
            return candidate

    return f"ARQ-{secrets.token_hex(3).upper()}"


def build_download_url(file_id: uuid.UUID, checksum_sha256: str | None = None) -> str:
    """Gera a URL pública/autenticada para download ou streaming do arquivo."""
    base = f"{settings.API_V1_STR}/storage/files/{file_id}/download"
    if checksum_sha256:
        return f"{base}?v={checksum_sha256[:8]}"
    return base


def build_thumbnail_url(file: StoredFile) -> str | None:
    """Gera a URL da miniatura para imagens."""
    if not file.thumbnail_path and not (file.content_type or "").lower().startswith("image/"):
        return None
    base = f"{settings.API_V1_STR}/storage/files/{file.id}/thumbnail"
    if file.checksum_sha256:
        return f"{base}?v={file.checksum_sha256[:8]}"
    return base


def map_file_to_response(f: StoredFile) -> StoredFileResponse:
    """Converte a entidade StoredFile para o schema público incluindo code, host_file_path, linked_persons, download_url, thumbnail_url e is_text_editable."""
    uploader_name = None
    try:
        if f.user:
            uploader_name = f.user.full_name or f.user.email
    except Exception:
        uploader_name = None

    linked_persons: list[StorageFilePersonLinkResponse] = []
    try:
        raw_links = getattr(f, "person_links", None) or []
        for lk in raw_links:
            person_obj = getattr(lk, "person", None)
            if person_obj and getattr(person_obj, "is_trashed", False):
                continue
            linked_persons.append(
                StorageFilePersonLinkResponse(
                    id=lk.id,
                    file_id=lk.file_id,
                    person_id=lk.person_id,
                    person_code=getattr(person_obj, "code", None),
                    person_name=getattr(person_obj, "name", None) or "Pessoa",
                    person_profile_name=getattr(person_obj, "profile_name", None),
                    person_type=getattr(person_obj, "person_type", None) or "PF",
                    person_doc_num=getattr(person_obj, "doc_num", None),
                    role_label=lk.role_label,
                    expires_at=lk.expires_at,
                    notes=lk.notes,
                    created_at=lk.created_at,
                )
            )
    except Exception:
        linked_persons = []

    return StoredFileResponse(
        id=f.id,
        code=format_file_code(f),
        workspace_id=f.workspace_id,
        uploaded_by_user_id=f.uploaded_by_user_id,
        uploaded_by_name=uploader_name,
        folder_id=f.folder_id,
        scope=f.scope or "shared",
        filename=f.filename,
        content_type=f.content_type,
        file_size_bytes=f.file_size_bytes,
        storage_backend=f.storage_backend,
        is_public=f.is_public,
        entity_type=f.entity_type,
        entity_id=f.entity_id,
        category=f.category,
        description=f.description,
        tags=f.tags if isinstance(f.tags, list) else [],
        metadata_json=f.metadata_json if isinstance(f.metadata_json, dict) else {},
        checksum_sha256=f.checksum_sha256,
        width=f.width,
        height=f.height,
        is_trashed=bool(f.is_trashed),
        trashed_at=f.trashed_at,
        is_text_editable=is_text_editable_file(f.filename, f.content_type),
        host_file_path=build_host_file_path(f.storage_path),
        linked_persons=linked_persons,
        download_url=build_download_url(f.id, f.checksum_sha256),
        thumbnail_url=build_thumbnail_url(f),
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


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
        users_acl = acl.get("users") if isinstance(acl.get("users"), dict) else {}
        roles_acl = acl.get("roles") if isinstance(acl.get("roles"), dict) else {}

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


async def _sync_file_person_links_internal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file: StoredFile,
    links_input: list[StorageFilePersonLinkInput],
    user_id: uuid.UUID | None = None,
) -> None:
    """Sincroniza de forma declarativa a lista de vínculos N:N (StorageFilePersonLink) de um arquivo."""
    dedup_map: dict[uuid.UUID, StorageFilePersonLinkInput] = {}
    for item in links_input:
        dedup_map[item.person_id] = item

    target_person_ids = list(dedup_map.keys())
    valid_person_ids: set[uuid.UUID] = set()
    if target_person_ids:
        p_res = await session.execute(
            select(PessoasPerson.id).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.id.in_(target_person_ids),
            )
        )
        valid_person_ids = set(p_res.scalars().all())

    existing_res = await session.execute(
        select(StorageFilePersonLink).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file.id,
        )
    )
    existing_links = list(existing_res.scalars().all())
    existing_by_pid = {lk.person_id: lk for lk in existing_links}

    for pid, existing_lk in existing_by_pid.items():
        if pid not in valid_person_ids:
            await session.delete(existing_lk)

    await session.flush()
    session.expire(file, ["person_links"])

    ordered_valid_pids = [pid for pid in target_person_ids if pid in valid_person_ids]
    for pid in ordered_valid_pids:
        inp = dedup_map[pid]
        clean_role = inp.role_label.strip() if inp.role_label and inp.role_label.strip() else None
        clean_notes = inp.notes.strip() if inp.notes and inp.notes.strip() else None
        if pid in existing_by_pid:
            lk = existing_by_pid[pid]
            lk.role_label = clean_role
            lk.expires_at = inp.expires_at
            lk.notes = clean_notes
            session.add(lk)
        else:
            session.add(
                StorageFilePersonLink(
                    workspace_id=workspace_id,
                    file_id=file.id,
                    person_id=pid,
                    role_label=clean_role,
                    expires_at=inp.expires_at,
                    notes=clean_notes,
                    created_by_user_id=user_id,
                )
            )

    if ordered_valid_pids:
        if not file.entity_type or file.entity_type in ("general", "pessoas", "person"):
            file.entity_type = "pessoas"
            file.entity_id = str(ordered_valid_pids[0])
            session.add(file)
    elif file.entity_type in ("pessoas", "person"):
        file.entity_type = None
        file.entity_id = None
        session.add(file)


def _file_has_person(fi: StoredFile, target_person_id: uuid.UUID) -> bool:
    """Verifica se um arquivo está vinculado à Pessoa informada (via N:N ou entity_id)."""
    try:
        for lk in getattr(fi, "person_links", None) or []:
            if lk.person_id == target_person_id:
                return True
    except Exception:
        pass
    if (fi.entity_type or "").lower() in ("pessoas", "person") and fi.entity_id == str(target_person_id):
        return True
    return False


async def upload_workspace_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    filename: str,
    content_type: str,
    data: bytes,
    is_public: bool = False,
    entity_type: str | None = None,
    entity_id: str | None = None,
    category: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
    metadata_json: dict[str, Any] | None = None,
    folder_id: uuid.UUID | None = None,
    scope: str | None = None,
    person_links: list[StorageFilePersonLinkInput] | None = None,
) -> StoredFile:
    """Armazena um novo arquivo ou mídia associado ao workspace, pasta, escopo e pessoas vinculadas."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {settings.MAX_UPLOAD_SIZE_MB}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    effective_scope = (scope or ("module" if entity_type else "shared")).strip().lower()
    if folder_id:
        folder = await session.get(StorageFolder, folder_id)
        if not folder or folder.workspace_id != workspace_id:
            raise NotFoundException(message="Pasta de destino não encontrada neste workspace.")
        effective_scope = folder.scope

    file_id = uuid.uuid4()
    file_code = await generate_unique_file_code(session, workspace_id=workspace_id, file_id=file_id)
    clean_name = sanitize_filename(filename)
    folder_segment = sanitize_filename(entity_type) if entity_type else effective_scope
    storage_path = f"workspaces/{workspace_id}/{folder_segment}/{file_id}_{clean_name}"

    save_bytes(storage_path, data)
    checksum = compute_sha256(data)
    width, height, thumb_path = process_image_and_thumbnail(
        data=data,
        content_type=content_type or "application/octet-stream",
        storage_path=storage_path,
    )

    stored_file = StoredFile(
        id=file_id,
        code=file_code,
        workspace_id=workspace_id,
        uploaded_by_user_id=user_id,
        folder_id=folder_id,
        scope=effective_scope,
        filename=clean_name,
        content_type=content_type or "application/octet-stream",
        file_size_bytes=len(data),
        storage_backend=settings.STORAGE_BACKEND,
        storage_path=storage_path,
        is_public=is_public,
        entity_type=entity_type.strip() if entity_type else None,
        entity_id=entity_id.strip() if entity_id else None,
        category=category.strip() if category else None,
        description=description.strip() if description else None,
        tags=tags or [],
        metadata_json=metadata_json or {},
        checksum_sha256=checksum,
        thumbnail_path=thumb_path,
        width=width,
        height=height,
        is_trashed=False,
    )
    session.add(stored_file)
    await session.flush()

    initial_links: list[StorageFilePersonLinkInput] = list(person_links or [])
    if not initial_links and (entity_type or "").strip().lower() in ("pessoas", "person") and entity_id:
        try:
            pid = uuid.UUID(entity_id.strip())
            initial_links.append(StorageFilePersonLinkInput(person_id=pid))
        except ValueError:
            pass

    if initial_links:
        await _sync_file_person_links_internal(
            session=session,
            workspace_id=workspace_id,
            file=stored_file,
            links_input=initial_links,
            user_id=user_id,
        )

    await session.commit()
    reloaded = await get_stored_file(session, stored_file.id)
    return reloaded


async def upload_user_avatar(
    session: AsyncSession,
    user: User,
    filename: str,
    content_type: str,
    data: bytes,
) -> tuple[StoredFile, str]:
    """Armazena a imagem de avatar do usuário e atualiza seu perfil com a URL pública."""
    max_bytes = 5 * 1024 * 1024  # 5MB para avatares
    if len(data) > max_bytes:
        raise AppException(
            message="Imagem de perfil excede o limite de 5MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    file_id = uuid.uuid4()
    file_code = await generate_unique_file_code(session, workspace_id=None, file_id=file_id)
    clean_name = sanitize_filename(filename)
    storage_path = f"avatars/{user.id}/{file_id}_{clean_name}"

    save_bytes(storage_path, data)
    checksum = compute_sha256(data)
    width, height, thumb_path = process_image_and_thumbnail(
        data=data,
        content_type=content_type or "image/png",
        storage_path=storage_path,
    )

    stored_file = StoredFile(
        id=file_id,
        code=file_code,
        workspace_id=None,
        uploaded_by_user_id=user.id,
        scope="personal",
        filename=clean_name,
        content_type=content_type or "image/png",
        file_size_bytes=len(data),
        storage_backend=settings.STORAGE_BACKEND,
        storage_path=storage_path,
        is_public=True,
        entity_type="user_avatar",
        entity_id=str(user.id),
        category="avatar",
        tags=["avatar"],
        metadata_json={},
        checksum_sha256=checksum,
        thumbnail_path=thumb_path,
        width=width,
        height=height,
        is_trashed=False,
    )
    session.add(stored_file)

    download_url = build_download_url(file_id, checksum)
    user.avatar_url = download_url
    session.add(user)

    await session.commit()
    await session.refresh(stored_file)
    return stored_file, download_url


async def get_stored_file(
    session: AsyncSession,
    file_id: uuid.UUID,
) -> StoredFile:
    """Busca o registro do arquivo no banco de dados."""
    stmt = (
        select(StoredFile)
        .where(StoredFile.id == file_id)
        .options(
            selectinload(StoredFile.person_links).selectinload(
                StorageFilePersonLink.person
            )
        )
        .execution_options(populate_existing=True)
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado.")
    return file


async def get_workspace_file_by_code(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    code_or_id: str,
) -> StoredFile:
    """Resolve um arquivo do workspace pelo seu código curto (ex: ARQ-7F3A ou 7F3A) ou UUID."""
    raw = (code_or_id or "").strip()
    if not raw:
        raise NotFoundException(message="Código do arquivo não informado.")

    try:
        as_uuid = uuid.UUID(raw)
        stmt_uuid = select(StoredFile).where(
            StoredFile.id == as_uuid,
            StoredFile.workspace_id == workspace_id,
        )
        res_uuid = await session.execute(stmt_uuid)
        found = res_uuid.scalar_one_or_none()
        if found:
            return found
    except ValueError:
        pass

    norm = raw.upper()
    with_prefix = norm if norm.startswith("ARQ-") else f"ARQ-{norm}"
    short_hex = norm[4:] if norm.startswith("ARQ-") else norm

    stmt = select(StoredFile).where(
        StoredFile.workspace_id == workspace_id,
        or_(
            func.upper(StoredFile.code) == with_prefix,
            func.upper(StoredFile.code) == norm,
        ),
    )
    res = await session.execute(stmt.order_by(StoredFile.created_at.desc()).limit(1))
    found_by_code = res.scalar_one_or_none()
    if found_by_code:
        return found_by_code

    # Fallback determinístico pelos primeiros caracteres do UUID caso code seja nulo
    all_res = await session.execute(
        select(StoredFile)
        .where(StoredFile.workspace_id == workspace_id)
        .order_by(StoredFile.created_at.desc())
    )
    for fi in all_res.scalars().all():
        if format_file_code(fi).upper() in (with_prefix, norm) or fi.id.hex.upper().startswith(short_hex):
            return fi

    raise NotFoundException(message=f"Arquivo com código '{raw}' não encontrado neste workspace.")


def _apply_workspace_file_filters(
    stmt: Any,
    workspace_id: uuid.UUID,
    entity_type: str | None = None,
    entity_id: str | None = None,
    category: str | None = None,
    media_group: str | None = None,
    search: str | None = None,
    include_trashed: bool = False,
    person_id: uuid.UUID | None = None,
) -> Any:
    stmt = stmt.where(StoredFile.workspace_id == workspace_id)
    if not include_trashed:
        stmt = stmt.where(StoredFile.is_trashed.is_(False))
    if person_id:
        link_subq = select(StorageFilePersonLink.file_id).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.person_id == person_id,
        )
        stmt = stmt.where(
            or_(
                StoredFile.id.in_(link_subq),
                (StoredFile.entity_type == "pessoas") & (StoredFile.entity_id == str(person_id)),
            )
        )
    if entity_type:
        stmt = stmt.where(StoredFile.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(StoredFile.entity_id == entity_id)
    if category:
        stmt = stmt.where(StoredFile.category == category)
    if media_group:
        group = media_group.lower()
        if group == "image":
            stmt = stmt.where(StoredFile.content_type.like("image/%"))
        elif group == "video":
            stmt = stmt.where(StoredFile.content_type.like("video/%"))
        elif group == "audio":
            stmt = stmt.where(StoredFile.content_type.like("audio/%"))
        elif group == "document":
            stmt = stmt.where(
                or_(
                    StoredFile.content_type.like("application/pdf%"),
                    StoredFile.content_type.like("text/%"),
                    StoredFile.content_type.like("application/msword%"),
                    StoredFile.content_type.like("application/vnd.%"),
                    StoredFile.content_type.like("application/json%"),
                )
            )
    if search:
        term = f"%{search.strip()}%"
        person_search_subq = (
            select(StorageFilePersonLink.file_id)
            .join(PessoasPerson, PessoasPerson.id == StorageFilePersonLink.person_id)
            .where(
                StorageFilePersonLink.workspace_id == workspace_id,
                or_(
                    PessoasPerson.name.ilike(term),
                    PessoasPerson.profile_name.ilike(term),
                    PessoasPerson.doc_num.ilike(term),
                    StorageFilePersonLink.role_label.ilike(term),
                ),
            )
        )
        stmt = stmt.where(
            or_(
                StoredFile.code.ilike(term),
                StoredFile.filename.ilike(term),
                StoredFile.description.ilike(term),
                StoredFile.category.ilike(term),
                StoredFile.entity_type.ilike(term),
                StoredFile.id.in_(person_search_subq),
            )
        )
    return stmt


async def list_workspace_files(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    entity_type: str | None = None,
    entity_id: str | None = None,
    category: str | None = None,
    media_group: str | None = None,
    search: str | None = None,
    person_id: uuid.UUID | None = None,
) -> list[StoredFile]:
    """Lista arquivos anexados ao workspace com suporte a filtros polimórficos, pessoa e mídia."""
    stmt = _apply_workspace_file_filters(
        select(StoredFile),
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        media_group=media_group,
        search=search,
        person_id=person_id,
    ).order_by(StoredFile.created_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def count_workspace_files(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    entity_type: str | None = None,
    entity_id: str | None = None,
    category: str | None = None,
    media_group: str | None = None,
    search: str | None = None,
    person_id: uuid.UUID | None = None,
) -> tuple[int, int]:
    """Retorna (total_arquivos, total_bytes) armazenados no workspace para o filtro ativo."""
    stmt = _apply_workspace_file_filters(
        select(func.count(StoredFile.id), func.coalesce(func.sum(StoredFile.file_size_bytes), 0)),
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        media_group=media_group,
        search=search,
        person_id=person_id,
    )
    res = await session.execute(stmt)
    row = res.one()
    return int(row[0] or 0), int(row[1] or 0)


async def update_workspace_file_metadata(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StoredFileUpdateRequest,
    user: User | None = None,
) -> StoredFile:
    """Atualiza metadados, pasta, classificação, tags, vínculos N:N de pessoas ou lixeira de um arquivo do workspace."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    update_data = req.model_dump(exclude_unset=True)
    if "code" in update_data and update_data["code"]:
        raw_c = str(update_data["code"]).strip().upper()
        file.code = raw_c if raw_c.startswith("ARQ-") else f"ARQ-{raw_c}"
    if "filename" in update_data and update_data["filename"]:
        file.filename = sanitize_filename(update_data["filename"])
    if "folder_id" in update_data:
        target_fid = update_data["folder_id"]
        if target_fid:
            folder = await session.get(StorageFolder, target_fid)
            if not folder or folder.workspace_id != workspace_id:
                raise NotFoundException(message="Pasta de destino não encontrada.")
            file.folder_id = folder.id
            file.scope = folder.scope
        else:
            file.folder_id = None
    if "scope" in update_data and update_data["scope"]:
        file.scope = str(update_data["scope"]).strip().lower()
    if "is_public" in update_data and update_data["is_public"] is not None:
        file.is_public = bool(update_data["is_public"])
    if "entity_type" in update_data:
        file.entity_type = update_data["entity_type"]
    if "entity_id" in update_data:
        file.entity_id = update_data["entity_id"]
    if "category" in update_data:
        file.category = update_data["category"]
    if "description" in update_data:
        file.description = update_data["description"]
    if "tags" in update_data and update_data["tags"] is not None:
        file.tags = update_data["tags"]
    if "metadata_json" in update_data and update_data["metadata_json"] is not None:
        file.metadata_json = update_data["metadata_json"]
    if "is_trashed" in update_data and update_data["is_trashed"] is not None:
        trashed = bool(update_data["is_trashed"])
        file.is_trashed = trashed
        file.trashed_at = _utcnow() if trashed else None
        file.trashed_by_user_id = user.id if (trashed and user) else None

    session.add(file)
    await session.flush()

    if req.person_links is not None:
        await _sync_file_person_links_internal(
            session=session,
            workspace_id=workspace_id,
            file=file,
            links_input=req.person_links,
            user_id=user.id if user else None,
        )

    await session.commit()
    reloaded = await get_stored_file(session, file.id)
    return reloaded


async def replace_workspace_file_content(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    data: bytes,
    content_type: str | None = None,
    filename: str | None = None,
) -> StoredFile:
    """Substitui de forma atômica o conteúdo binário de um arquivo (ex: após Crop ou Rotação de imagem)."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {settings.MAX_UPLOAD_SIZE_MB}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    if file.thumbnail_path:
        delete_bytes(file.thumbnail_path)

    effective_content_type = content_type or file.content_type
    if filename:
        file.filename = sanitize_filename(filename)

    save_bytes(file.storage_path, data)
    checksum = compute_sha256(data)
    width, height, thumb_path = process_image_and_thumbnail(
        data=data,
        content_type=effective_content_type,
        storage_path=file.storage_path,
    )

    file.content_type = effective_content_type
    file.file_size_bytes = len(data)
    file.checksum_sha256 = checksum
    file.thumbnail_path = thumb_path
    file.width = width
    file.height = height

    session.add(file)
    await session.commit()
    await session.refresh(file)
    return file


async def delete_workspace_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
) -> StoredFile:
    """Remove o arquivo físico, eventual miniatura e o registro no banco de dados."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    delete_bytes(file.storage_path)
    if file.thumbnail_path:
        delete_bytes(file.thumbnail_path)
    await session.delete(file)
    await session.commit()
    return file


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

    folder = StorageFolder(
        workspace_id=workspace_id,
        parent_id=req.parent_id,
        scope=scope,
        owner_user_id=user.id,
        name=clean_name,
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
    folder_id: uuid.UUID | None = None,
    module_key: str | None = None,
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
        has_module_link = bool(f.entity_type or getattr(f, "person_links", None) or f_scope == "module")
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

    # Resolve pasta atual se informada
    current_folder_obj: StorageFolder | None = None
    if folder_id:
        current_folder_obj = folders_by_id.get(folder_id)
        if not current_folder_obj:
            raise NotFoundException(message="Pasta não encontrada.")
        clean_scope = current_folder_obj.scope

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
                StorageBreadcrumbItem(id=node.id, name=node.name, scope=node.scope)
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
        # Agrupa arquivos vinculados a módulos (entity_type != None, person_links ou scope == 'module')
        bucket_counts: dict[str, list[int]] = {}
        for fi in all_files:
            if fi.is_trashed:
                continue
            fi_scope = fi.scope or ("module" if fi.entity_type else "shared")
            if fi_scope == "personal" and fi.uploaded_by_user_id != user.id:
                continue
            has_p_links = bool(getattr(fi, "person_links", None))
            mod_k = (
                "pessoas"
                if has_p_links and not fi.entity_type
                else (fi.entity_type or ("general" if fi.scope == "module" else "")).strip().lower()
            )
            if not mod_k:
                continue
            if mod_k not in bucket_counts:
                bucket_counts[mod_k] = [0, 0]
            bucket_counts[mod_k][0] += 1
            bucket_counts[mod_k][1] += fi.file_size_bytes

            target_mk = module_key.strip().lower() if module_key else None
            matches_mod = (
                (target_mk == mod_k)
                or (target_mk == "pessoas" and has_p_links)
            )
            if target_mk and matches_mod:
                if _matches_file_filter(fi):
                    out_files.append(map_file_to_response(fi))
            elif not target_mk and (q_term or m_group or person_id):
                if _matches_file_filter(fi):
                    out_files.append(map_file_to_response(fi))

        for mk, (cnt, bts) in sorted(bucket_counts.items()):
            module_buckets.append(
                StorageModuleBucketSummary(
                    module_key=mk,
                    module_label=MODULE_LABELS_MAP.get(mk, mk.replace("_", " ").title()),
                    files_count=cnt,
                    total_bytes=bts,
                )
            )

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

        bucket_counts_home: dict[str, list[int]] = {}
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
            has_p_links = bool(getattr(fi, "person_links", None))
            mod_k = (
                "pessoas"
                if has_p_links and not fi.entity_type
                else (fi.entity_type or ("general" if fi.scope == "module" else "")).strip().lower()
            )
            if mod_k:
                if mod_k not in bucket_counts_home:
                    bucket_counts_home[mod_k] = [0, 0]
                bucket_counts_home[mod_k][0] += 1
                bucket_counts_home[mod_k][1] += fi.file_size_bytes

            if _matches_file_filter(fi):
                out_files.append(map_file_to_response(fi))

        for mk, (cnt, bts) in sorted(bucket_counts_home.items()):
            module_buckets.append(
                StorageModuleBucketSummary(
                    module_key=mk,
                    module_label=MODULE_LABELS_MAP.get(mk, mk.replace("_", " ").title()),
                    files_count=cnt,
                    total_bytes=bts,
                )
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
                if fl.parent_id == folder_id:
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
                if fi_scope == "module" and folder_id is None and fi.folder_id is None:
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
                if folder_id and fi.folder_id != folder_id:
                    continue
                if _matches_file_filter(fi):
                    out_files.append(map_file_to_response(fi))
            else:
                if fi.folder_id == folder_id:
                    out_files.append(map_file_to_response(fi))

    default_host_repo = (
        "/var/repo/dev-softforge.redepronta.com/uploads"
        if "dev-" in (settings.FRONTEND_URL or "")
        else "/var/repo/softforge.redepronta.com/uploads"
    )
    host_repo_path = (settings.STORAGE_HOST_PATH or default_host_repo).rstrip("/")
    workspace_repo_path = f"{host_repo_path}/workspaces/{workspace_id}"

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
    )
    return map_file_to_response(updated)


async def copy_workspace_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    user: User,
    target_folder_id: uuid.UUID | None = None,
    target_scope: str | None = None,
) -> StoredFileResponse:
    """Cria uma cópia física e lógica de um arquivo existente."""
    orig = await get_stored_file(session, file_id)
    if orig.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    data = read_bytes(orig.storage_path)
    stem = Path(orig.filename).stem
    ext = Path(orig.filename).suffix
    copy_name = f"{stem}_copia{ext}"

    copied = await upload_workspace_file(
        session=session,
        workspace_id=workspace_id,
        user_id=user.id,
        filename=copy_name,
        content_type=orig.content_type,
        data=data,
        is_public=orig.is_public,
        description=orig.description,
        tags=list(orig.tags or []),
        folder_id=target_folder_id if target_folder_id is not None else orig.folder_id,
        scope=target_scope or orig.scope,
    )
    return map_file_to_response(copied)


async def execute_storage_batch_action(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
    req: StorageBatchActionRequest,
) -> StorageBatchActionResponse:
    """Executa operações em lote (mover para lixeira, restaurar, excluir permanentemente ou mover para pasta)."""
    action = req.action.strip().lower()
    if action not in ("trash", "restore", "delete_permanent", "move"):
        raise AppException(message=f"Ação em lote inválida: {action}", status_code=400)

    role = membership.role if membership else WorkspaceRole.VIEWER
    if role == WorkspaceRole.VIEWER and not user.is_superuser:
        raise ForbiddenException(message="Perfil Viewer não possui permissão para ações em lote.")

    affected_files = 0
    affected_folders = 0
    now = _utcnow()

    if req.folder_ids:
        fl_stmt = select(StorageFolder).where(
            StorageFolder.workspace_id == workspace_id,
            StorageFolder.id.in_(req.folder_ids),
        )
        fl_res = await session.execute(fl_stmt)
        folders = list(fl_res.scalars().all())
        for fl in folders:
            if action == "trash":
                fl.is_trashed = True
                fl.trashed_at = now
                fl.trashed_by_user_id = user.id
                session.add(fl)
                affected_folders += 1
            elif action == "restore":
                fl.is_trashed = False
                fl.trashed_at = None
                fl.trashed_by_user_id = None
                session.add(fl)
                affected_folders += 1
            elif action == "delete_permanent":
                await session.delete(fl)
                affected_folders += 1
            elif action == "move":
                if req.target_folder_id != fl.id:
                    fl.parent_id = req.target_folder_id
                    if req.target_scope:
                        fl.scope = req.target_scope
                    session.add(fl)
                    affected_folders += 1

    if req.file_ids:
        fi_stmt = select(StoredFile).where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.id.in_(req.file_ids),
        )
        fi_res = await session.execute(fi_stmt)
        files = list(fi_res.scalars().all())
        for fi in files:
            if action == "trash":
                fi.is_trashed = True
                fi.trashed_at = now
                fi.trashed_by_user_id = user.id
                session.add(fi)
                affected_files += 1
            elif action == "restore":
                fi.is_trashed = False
                fi.trashed_at = None
                fi.trashed_by_user_id = None
                session.add(fi)
                affected_files += 1
            elif action == "delete_permanent":
                delete_bytes(fi.storage_path)
                if fi.thumbnail_path:
                    delete_bytes(fi.thumbnail_path)
                await session.delete(fi)
                affected_files += 1
            elif action == "move":
                fi.folder_id = req.target_folder_id
                if req.target_scope:
                    fi.scope = req.target_scope
                session.add(fi)
                affected_files += 1

    await session.commit()
    return StorageBatchActionResponse(
        action=action,
        affected_files=affected_files,
        affected_folders=affected_folders,
    )


async def empty_storage_trash(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None,
) -> StorageBatchActionResponse:
    """Esvazia definitivamente os itens na lixeira do workspace (ou da lixeira pessoal do usuário)."""
    role = membership.role if membership else WorkspaceRole.VIEWER
    if role == WorkspaceRole.VIEWER and not user.is_superuser:
        raise ForbiddenException(message="Sem permissão para esvaziar a lixeira.")

    fi_stmt = select(StoredFile).where(
        StoredFile.workspace_id == workspace_id,
        StoredFile.is_trashed.is_(True),
    )
    if role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN) and not user.is_superuser:
        fi_stmt = fi_stmt.where(StoredFile.uploaded_by_user_id == user.id)

    fi_res = await session.execute(fi_stmt)
    trashed_files = list(fi_res.scalars().all())
    for fi in trashed_files:
        delete_bytes(fi.storage_path)
        if fi.thumbnail_path:
            delete_bytes(fi.thumbnail_path)
        await session.delete(fi)

    fl_stmt = select(StorageFolder).where(
        StorageFolder.workspace_id == workspace_id,
        StorageFolder.is_trashed.is_(True),
    )
    if role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN) and not user.is_superuser:
        fl_stmt = fl_stmt.where(StorageFolder.owner_user_id == user.id)

    fl_res = await session.execute(fl_stmt)
    trashed_folders = list(fl_res.scalars().all())
    for fl in trashed_folders:
        await session.delete(fl)

    await session.commit()
    return StorageBatchActionResponse(
        action="empty_trash",
        affected_files=len(trashed_files),
        affected_folders=len(trashed_folders),
    )


async def build_zip_archive_bytes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_ids: list[uuid.UUID],
    folder_ids: list[uuid.UUID],
) -> bytes:
    """Empacota múltiplos arquivos e pastas recursivamente em um arquivo .ZIP em memória."""
    folders_res = await session.execute(
        select(StorageFolder).where(
            StorageFolder.workspace_id == workspace_id,
            StorageFolder.is_trashed.is_(False),
        )
    )
    all_folders = list(folders_res.scalars().all())
    folders_by_id = {f.id: f for f in all_folders}
    children_by_parent: dict[uuid.UUID | None, list[StorageFolder]] = {}
    for fl in all_folders:
        children_by_parent.setdefault(fl.parent_id, []).append(fl)

    files_res = await session.execute(
        select(StoredFile).where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(False),
        )
    )
    all_files = list(files_res.scalars().all())
    files_by_id = {f.id: f for f in all_files}
    files_by_folder: dict[uuid.UUID | None, list[StoredFile]] = {}
    for fi in all_files:
        files_by_folder.setdefault(fi.folder_id, []).append(fi)

    buf = io.BytesIO()
    added_entries: set[str] = set()

    def _add_file_to_zip(zf: zipfile.ZipFile, fi: StoredFile, prefix: str = "") -> None:
        try:
            raw = read_bytes(fi.storage_path)
        except Exception:
            return
        arc_path = f"{prefix}/{fi.filename}".lstrip("/") if prefix else fi.filename
        if arc_path in added_entries:
            arc_path = f"{prefix}/{fi.id.hex[:6]}_{fi.filename}".lstrip("/")
        added_entries.add(arc_path)
        zf.writestr(arc_path, raw)

    def _add_folder_recursive(zf: zipfile.ZipFile, fl: StorageFolder, prefix: str = "") -> None:
        curr_prefix = f"{prefix}/{fl.name}".lstrip("/") if prefix else fl.name
        for fi in files_by_folder.get(fl.id, []):
            _add_file_to_zip(zf, fi, curr_prefix)
        for sub in children_by_parent.get(fl.id, []):
            _add_folder_recursive(zf, sub, curr_prefix)

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fid in file_ids:
            fi = files_by_id.get(fid)
            if fi:
                _add_file_to_zip(zf, fi, "")
        for fl_id in folder_ids:
            fl = folders_by_id.get(fl_id)
            if fl:
                _add_folder_recursive(zf, fl, "")

    return buf.getvalue()


# =============================================================================
# SHARE LINKS PÚBLICOS (COM VALIDADE, SENHA OPCIONAL E LIMITE DE DOWNLOADS)
# =============================================================================


def _hash_share_password(password: str) -> str:
    return hashlib.sha256(f"sf_share:{password.strip()}".encode()).hexdigest()


def _is_share_expired(link: StorageShareLink) -> bool:
    if not link.is_active:
        return True
    if link.expires_at:
        exp = link.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        if exp < _utcnow():
            return True
    if link.max_downloads is not None and link.download_count >= link.max_downloads:
        return True
    return False


def _serialize_share_link(link: StorageShareLink, base_url: str = "") -> StorageShareLinkResponse:
    target_name = "Item removido"
    target_type = "file"
    if link.file:
        target_name = link.file.filename
        target_type = "file"
    elif link.folder:
        target_name = link.folder.name
        target_type = "folder"

    clean_base = base_url.rstrip("/")
    share_url = f"{clean_base}{settings.API_V1_STR}/storage/share/{link.token}/download"

    return StorageShareLinkResponse(
        id=link.id,
        workspace_id=link.workspace_id,
        token=link.token,
        share_url=share_url,
        file_id=link.file_id,
        folder_id=link.folder_id,
        target_name=target_name,
        target_type=target_type,
        title=link.title,
        has_password=bool(link.password_hash),
        expires_at=link.expires_at,
        max_downloads=link.max_downloads,
        download_count=link.download_count,
        is_active=link.is_active,
        is_expired=_is_share_expired(link),
        created_by_name=link.creator.full_name if link.creator else None,
        created_at=link.created_at,
    )


async def create_share_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    req: StorageShareLinkCreateRequest,
    base_url: str = "",
) -> StorageShareLinkResponse:
    if not req.file_id and not req.folder_id:
        raise AppException(
            message="Informe file_id ou folder_id para gerar um link de compartilhamento.",
            status_code=400,
        )

    if req.file_id:
        fi = await get_stored_file(session, req.file_id)
        if fi.workspace_id != workspace_id:
            raise NotFoundException(message="Arquivo não encontrado neste workspace.")
    if req.folder_id:
        fl = await session.get(StorageFolder, req.folder_id)
        if not fl or fl.workspace_id != workspace_id:
            raise NotFoundException(message="Pasta não encontrada neste workspace.")

    token = secrets.token_urlsafe(18)
    expires_at = (
        _utcnow() + timedelta(hours=req.expires_in_hours)
        if req.expires_in_hours
        else None
    )
    pwd_hash = (
        _hash_share_password(req.password)
        if req.password and req.password.strip()
        else None
    )

    link = StorageShareLink(
        workspace_id=workspace_id,
        token=token,
        file_id=req.file_id,
        folder_id=req.folder_id,
        created_by_user_id=user.id,
        title=req.title.strip() if req.title else None,
        password_hash=pwd_hash,
        expires_at=expires_at,
        max_downloads=req.max_downloads,
        download_count=0,
        is_active=True,
    )
    session.add(link)
    await session.commit()
    await session.refresh(link)
    return _serialize_share_link(link, base_url=base_url)


async def list_share_links(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    base_url: str = "",
) -> list[StorageShareLinkResponse]:
    stmt = (
        select(StorageShareLink)
        .where(StorageShareLink.workspace_id == workspace_id)
        .order_by(StorageShareLink.created_at.desc())
    )
    res = await session.execute(stmt)
    links = list(res.scalars().all())
    return [_serialize_share_link(lk, base_url=base_url) for lk in links]


async def revoke_share_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    share_id: uuid.UUID,
) -> None:
    stmt = select(StorageShareLink).where(
        StorageShareLink.id == share_id,
        StorageShareLink.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento não encontrado.")
    await session.delete(link)
    await session.commit()


async def get_public_share_info(
    session: AsyncSession,
    token: str,
) -> StoragePublicShareInfoResponse:
    stmt = select(StorageShareLink).where(StorageShareLink.token == token.strip())
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento inválido ou inexistente.")

    target_name = "Item"
    target_type = "file"
    content_type = None
    size_bytes = None
    if link.file:
        target_name = link.file.filename
        target_type = "file"
        content_type = link.file.content_type
        size_bytes = link.file.file_size_bytes
    elif link.folder:
        target_name = link.folder.name
        target_type = "folder"
        content_type = "application/zip"

    return StoragePublicShareInfoResponse(
        token=link.token,
        title=link.title,
        target_name=target_name,
        target_type=target_type,
        content_type=content_type,
        file_size_bytes=size_bytes,
        has_password=bool(link.password_hash),
        expires_at=link.expires_at,
        max_downloads=link.max_downloads,
        download_count=link.download_count,
        is_expired=_is_share_expired(link),
    )


async def resolve_public_share_download(
    session: AsyncSession,
    token: str,
    password: str | None = None,
) -> tuple[bytes, str, str]:
    """Valida validade/senha do Share Link e retorna (bytes, media_type, filename)."""
    stmt = select(StorageShareLink).where(StorageShareLink.token == token.strip())
    res = await session.execute(stmt)
    link = res.scalar_one_or_none()
    if not link:
        raise NotFoundException(message="Link de compartilhamento inválido ou inexistente.")

    if _is_share_expired(link):
        raise ForbiddenException(message="Este link de compartilhamento expirou ou atingiu o limite de downloads.")

    if link.password_hash:
        if not password or _hash_share_password(password) != link.password_hash:
            raise ForbiddenException(message="Senha de proteção inválida para este link de compartilhamento.")

    link.download_count += 1
    session.add(link)
    await session.commit()

    if link.file:
        raw = read_bytes(link.file.storage_path)
        return raw, link.file.content_type, link.file.filename

    if link.folder:
        zip_bytes = await build_zip_archive_bytes(
            session=session,
            workspace_id=link.workspace_id,
            file_ids=[],
            folder_ids=[link.folder.id],
        )
        return zip_bytes, "application/zip", f"{sanitize_filename(link.folder.name)}.zip"

    raise NotFoundException(message="Conteúdo compartilhado não encontrado.")


# =============================================================================
# VÍNCULO BIDIRECIONAL N:N DE DOCUMENTOS / ARQUIVOS A PESSOAS (StorageFilePersonLink)
# =============================================================================


async def set_workspace_file_persons(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    links: list[StorageFilePersonLinkInput],
    user: User | None = None,
) -> StoredFile:
    """Define a lista completa de Pessoas vinculadas a um arquivo (preservando escopo e pasta)."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")

    await _sync_file_person_links_internal(
        session=session,
        workspace_id=workspace_id,
        file=file,
        links_input=links,
        user_id=user.id if user else None,
    )
    await session.commit()
    return await get_stored_file(session, file.id)


async def upsert_workspace_file_person_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    link_in: StorageFilePersonLinkInput,
    user: User | None = None,
) -> StoredFile:
    """Adiciona ou atualiza o vínculo de uma Pessoa específica com um documento."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")

    person = await session.scalar(
        select(PessoasPerson).where(
            PessoasPerson.id == link_in.person_id,
            PessoasPerson.workspace_id == workspace_id,
        )
    )
    if not person:
        raise NotFoundException(message="Pessoa não encontrada neste workspace.")

    existing = await session.scalar(
        select(StorageFilePersonLink).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file.id,
            StorageFilePersonLink.person_id == person.id,
        )
    )
    clean_role = link_in.role_label.strip() if link_in.role_label and link_in.role_label.strip() else None
    clean_notes = link_in.notes.strip() if link_in.notes and link_in.notes.strip() else None
    if existing:
        existing.role_label = clean_role
        existing.expires_at = link_in.expires_at
        existing.notes = clean_notes
        session.add(existing)
    else:
        session.add(
            StorageFilePersonLink(
                workspace_id=workspace_id,
                file_id=file.id,
                person_id=person.id,
                role_label=clean_role,
                expires_at=link_in.expires_at,
                notes=clean_notes,
                created_by_user_id=user.id if user else None,
            )
        )

    if not file.entity_type or file.entity_type == "general":
        file.entity_type = "pessoas"
        file.entity_id = str(person.id)
        session.add(file)

    await session.commit()
    return await get_stored_file(session, file.id)


async def remove_workspace_file_person_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    person_id: uuid.UUID,
) -> StoredFile:
    """Remove o vínculo entre uma Pessoa e um documento."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")

    existing = await session.scalar(
        select(StorageFilePersonLink).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file_id,
            StorageFilePersonLink.person_id == person_id,
        )
    )
    if existing:
        await session.delete(existing)
        await session.flush()
        session.expire(file, ["person_links"])

    remaining_res = await session.execute(
        select(StorageFilePersonLink.person_id).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file_id,
        )
    )
    remaining_pids = list(remaining_res.scalars().all())
    if not remaining_pids and file.entity_type in ("pessoas", "person"):
        file.entity_type = None
        file.entity_id = None
        session.add(file)
    elif remaining_pids and file.entity_type in ("pessoas", "person"):
        file.entity_id = str(remaining_pids[0])
        session.add(file)

    await session.commit()
    return await get_stored_file(session, file.id)


async def list_person_linked_files(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember | None = None,
) -> list[StoredFileResponse]:
    """Lista os documentos vinculados a uma Pessoa respeitando a privacidade de escopo (personal vs shared)."""
    folders_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    folders_by_id = {f.id: f for f in folders_res.scalars().all()}

    link_subq = select(StorageFilePersonLink.file_id).where(
        StorageFilePersonLink.workspace_id == workspace_id,
        StorageFilePersonLink.person_id == person_id,
    )
    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(False),
            or_(
                StoredFile.id.in_(link_subq),
                (StoredFile.entity_type == "pessoas") & (StoredFile.entity_id == str(person_id)),
            ),
        )
        .order_by(func.coalesce(StoredFile.updated_at, StoredFile.created_at).desc(), StoredFile.created_at.desc())
    )
    res = await session.execute(stmt)
    files = list(res.scalars().all())

    out: list[StoredFileResponse] = []
    for fi in files:
        fi_scope = fi.scope or ("module" if fi.entity_type else "shared")
        # Regra de Privacidade (Meus Arquivos vs Compartilhados):
        # Arquivos em Meus Arquivos (personal) só são visíveis ao dono do arquivo
        if fi_scope == "personal" and fi.uploaded_by_user_id != user.id and not user.is_superuser:
            continue
        if fi.folder_id:
            parent_fl = folders_by_id.get(fi.folder_id)
            if parent_fl:
                fl_p = resolve_folder_permissions(
                    parent_fl, folders_by_id, user, membership, scope=parent_fl.scope
                )
                if not fl_p.can_view:
                    continue
        out.append(map_file_to_response(fi))
    return out

