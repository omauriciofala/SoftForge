import hashlib
import io
import re
import struct
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.slices.auth.models import User
from src.slices.storage.models import StoredFile
from src.slices.storage.schemas import StoredFileUpdateRequest


def sanitize_filename(filename: str) -> str:
    """Sanitiza o nome original do arquivo removendo caracteres perigosos."""
    clean = re.sub(r"[^\w\.-]", "_", filename.strip())
    return clean or "arquivo_anexo"


def compute_sha256(data: bytes) -> str:
    """Calcula o hash SHA-256 dos bytes do arquivo para integridade e cache-busting."""
    return hashlib.sha256(data).hexdigest()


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
    """Extrai dimensões (width, height) de cabeçalhos PNG, GIF ou JPEG em Python puro."""
    if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return (w if w > 0 else None, h if h > 0 else None)
    if len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return (w if w > 0 else None, h if h > 0 else None)
    if len(data) > 4 and data.startswith(b"\xff\xd8"):
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return (w if w > 0 else None, h if h > 0 else None)
            if idx + 4 > len(data):
                break
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
    return None, None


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
) -> StoredFile:
    """Armazena um novo arquivo ou mídia associado ao workspace e opcionalmente vinculado a um módulo."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {settings.MAX_UPLOAD_SIZE_MB}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    file_id = uuid.uuid4()
    clean_name = sanitize_filename(filename)
    folder_segment = sanitize_filename(entity_type) if entity_type else "general"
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
        workspace_id=workspace_id,
        uploaded_by_user_id=user_id,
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
    )
    session.add(stored_file)
    await session.commit()
    await session.refresh(stored_file)
    return stored_file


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
        workspace_id=None,
        uploaded_by_user_id=user.id,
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
    stmt = select(StoredFile).where(StoredFile.id == file_id)
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado.")
    return file


def _apply_workspace_file_filters(
    stmt: Any,
    workspace_id: uuid.UUID,
    entity_type: str | None = None,
    entity_id: str | None = None,
    category: str | None = None,
    media_group: str | None = None,
    search: str | None = None,
) -> Any:
    stmt = stmt.where(StoredFile.workspace_id == workspace_id)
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
                )
            )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                StoredFile.filename.ilike(term),
                StoredFile.description.ilike(term),
                StoredFile.category.ilike(term),
                StoredFile.entity_type.ilike(term),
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
) -> list[StoredFile]:
    """Lista arquivos anexados ao workspace com suporte a filtros polimórficos e de mídia."""
    stmt = _apply_workspace_file_filters(
        select(StoredFile),
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        media_group=media_group,
        search=search,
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
    )
    res = await session.execute(stmt)
    row = res.one()
    return int(row[0] or 0), int(row[1] or 0)


async def update_workspace_file_metadata(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StoredFileUpdateRequest,
) -> StoredFile:
    """Atualiza metadados, classificação, tags ou vínculo polimórfico de um arquivo do workspace."""
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    update_data = req.model_dump(exclude_unset=True)
    if "filename" in update_data and update_data["filename"]:
        file.filename = sanitize_filename(update_data["filename"])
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

    session.add(file)
    await session.commit()
    await session.refresh(file)
    return file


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
