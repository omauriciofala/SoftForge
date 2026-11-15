import hashlib
import secrets
import uuid
from datetime import UTC, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.core_io import (
    _sync_file_person_links_internal,
    _utcnow,
    build_zip_archive_bytes,
    get_stored_file,
    map_file_to_response,
    read_bytes,
    sanitize_filename,
)
from src.slices.storage.folders_acl import resolve_folder_permissions
from src.slices.storage.models import StorageFilePersonLink, StorageFolder, StorageShareLink, StoredFile
from src.slices.storage.schemas import (
    StorageFilePersonLinkInput,
    StoragePublicShareInfoResponse,
    StorageShareLinkCreateRequest,
    StorageShareLinkResponse,
    StoredFileResponse,
)
from src.slices.workspaces.models import WorkspaceMember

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

    if file.scope == "module" and (not file.entity_type or file.entity_type == "general"):
        file.entity_type = "pessoas"
        file.entity_id = str(person.id)
        session.add(file)
    elif file.entity_type in ("pessoas", "person"):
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
