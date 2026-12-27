"""Ponte canônica de ingestão e resolução de mídias do WhatsApp / Conversa no Hub Único de Arquivos (`stored_files` — ADR-0008)."""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import re
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import ForbiddenException
from src.slices.auth.models import User
from src.slices.storage.folders_acl import resolve_folder_permissions
from src.slices.storage.models import StorageFileModuleLink, StorageFolder, StoredFile
from src.slices.storage.service import (
    build_download_url,
    build_thumbnail_url,
    ensure_additive_person_links,
    ensure_file_module_link,
    format_file_code,
    get_stored_file,
    ingest_or_link_module_file,
    read_bytes,
    resolve_matching_person_ids,
    sanitize_filename,
)
from src.slices.workspaces.models import WorkspaceMember

logger = logging.getLogger(__name__)

_STORAGE_DOWNLOAD_UUID_RE = re.compile(
    r"/api/v1/storage/files/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})/download"
)

INTERNAL_STORAGE_META_KEYS = frozenset(
    {"gateway_filenames", "gateway_filename", "album_id", "album_by_ref", "page_count"}
)

_MEDIA_PLACEHOLDERS = frozenset(
    {
        "[document]",
        "[audio]",
        "[image]",
        "[video]",
        "[sticker]",
        "[media]",
        "[imagem]",
        "[foto]",
        "[áudio]",
        "[figurinha]",
    }
)


def _extract_legacy_url_filename(media_url: str | None) -> str | None:
    if not media_url:
        return None
    if _STORAGE_DOWNLOAD_UUID_RE.search(media_url):
        return None
    raw = media_url.split("?", 1)[0].rstrip("/").split("/")[-1]
    if not raw or raw.lower() == "download":
        return None
    decoded = urllib.parse.unquote(raw).strip()
    return decoded or None


def _resolve_album_metadata_patch(
    existing_meta: dict[str, Any] | None,
    album_id: str | None,
    external_ref: str | None,
) -> dict[str, Any] | None:
    clean_album = (album_id or "").strip()[:120]
    if not clean_album:
        return None
    next_meta = dict(existing_meta or {})
    if not next_meta.get("album_id"):
        next_meta["album_id"] = clean_album
    clean_ref = (external_ref or "").strip()
    if clean_ref:
        by_ref = dict(next_meta.get("album_by_ref") or {})
        by_ref[clean_ref] = clean_album
        next_meta["album_by_ref"] = by_ref
    return next_meta


def extract_stored_file_id_from_url(media_url: str | None) -> uuid.UUID | None:
    """Extrai o `UUID` de `StoredFile` quando `media_url` aponta para `/api/v1/storage/files/{id}/download`."""
    if not media_url:
        return None
    m = _STORAGE_DOWNLOAD_UUID_RE.search(media_url)
    if not m:
        return None
    try:
        return uuid.UUID(m.group(1))
    except ValueError:
        return None


def decode_base64_media_payload(raw_b64: str | None) -> tuple[bytes | None, str | None]:
    """Decodifica payload `base64` puro ou `data:<mime>;base64,...`."""
    if not raw_b64 or not raw_b64.strip():
        return None, None
    txt = raw_b64.strip()
    detected_mime: str | None = None
    if txt.startswith("data:") and "," in txt:
        header, txt = txt.split(",", 1)
        mime_part = header[5:].split(";")[0].strip()
        if mime_part:
            detected_mime = mime_part
    try:
        raw = base64.b64decode(txt, validate=False)
        return (raw if len(raw) > 0 else None), detected_mime
    except Exception:
        return None, detected_mime


def get_candidate_whatsapp_media_roots() -> list[Path]:
    """Retorna os diretórios candidatos de `whatsapp-media` no host (respeitando isolamento dev/prod e fábrica de projetos)."""
    explicit_env = os.environ.get("WHATSAPP_MEDIA_LOCAL_DIR", "").strip()
    if explicit_env:
        return [Path(explicit_env)]

    if os.environ.get("TESTING") == "1":
        return []

    storage_dir_str = str(settings.STORAGE_LOCAL_DIR or "")
    if "/pytest" in storage_dir_str or "isolated_uploads" in storage_dir_str:
        return []

    roots: list[Path] = []
    host_storage_path = str(getattr(settings, "STORAGE_HOST_PATH", "") or "").strip()
    repo_root = Path(settings.REPO_ROOT)
    if host_storage_path.startswith(f"{repo_root}/"):
        repo_domain_dir = Path(host_storage_path.rstrip("/")).parent
        if repo_domain_dir != repo_root:
            roots.append(repo_domain_dir / "whatsapp-media")

    parsed_host = (urllib.parse.urlparse(settings.FRONTEND_URL or "").hostname or "").strip().lower()
    if parsed_host and parsed_host not in ("localhost", "127.0.0.1", "0.0.0.0"):
        cand_from_url = repo_root / parsed_host / "whatsapp-media"
        if cand_from_url not in roots:
            roots.append(cand_from_url)

    return roots


def parse_gateway_media_locator(
    default_instance_id: uuid.UUID | None,
    media_url: str | None,
) -> tuple[uuid.UUID | None, str | None]:
    """Extrai `(instance_id, filename)` de URLs internas ou públicas de mídia do gateway."""
    if not media_url or media_url.startswith("/api/v1/storage/files/"):
        return None, None

    clean_no_qs = media_url.split("?", 1)[0]
    for prefix in ("/api/v1/whatsapp/media/", "/media/"):
        if prefix in clean_no_qs:
            tail = clean_no_qs.split(prefix, 1)[1].strip("/")
            if "/" in tail:
                inst_str, fname_enc = tail.split("/", 1)
                fname = urllib.parse.unquote(fname_enc).split("/")[-1].split("\\")[-1].strip()
                try:
                    return uuid.UUID(inst_str), (fname or None)
                except ValueError:
                    return default_instance_id, (fname or None)
    return default_instance_id, None


_GENERIC_MIMES = frozenset(
    {
        "",
        "application/octet-stream",
        "binary/octet-stream",
        "application/unknown",
        "application/x-download",
    }
)

_EXTENSION_TO_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".rtf": "application/rtf",
    ".json": "application/json",
    ".xml": "application/xml",
    ".html": "text/html",
    ".htm": "text/html",
    ".zip": "application/zip",
    ".rar": "application/vnd.rar",
    ".7z": "application/x-7z-compressed",
    ".tar": "application/x-tar",
    ".gz": "application/gzip",
    ".dwg": "application/acad",
    ".dxf": "application/dxf",
    ".kml": "application/vnd.google-earth.kml+xml",
    ".kmz": "application/vnd.google-earth.kmz",
    ".ofx": "application/x-ofx",
    ".pfx": "application/x-pkcs12",
    ".p12": "application/x-pkcs12",
    ".cer": "application/pkix-cert",
    ".crt": "application/x-x509-ca-cert",
    ".apk": "application/vnd.android.package-archive",
    ".sql": "application/sql",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".heic": "image/heic",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
}

_MIME_TO_EXTENSION: dict[str, str] = {
    "application/pdf": ".pdf",
    "application/x-pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.presentation": ".odp",
    "text/csv": ".csv",
    "application/csv": ".csv",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "application/rtf": ".rtf",
    "text/rtf": ".rtf",
    "application/json": ".json",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "text/html": ".html",
    "application/zip": ".zip",
    "application/x-zip-compressed": ".zip",
    "application/vnd.rar": ".rar",
    "application/x-rar-compressed": ".rar",
    "application/x-7z-compressed": ".7z",
    "application/x-tar": ".tar",
    "application/gzip": ".gz",
    "application/x-gzip": ".gz",
    "application/acad": ".dwg",
    "image/vnd.dwg": ".dwg",
    "application/dxf": ".dxf",
    "image/vnd.dxf": ".dxf",
    "application/vnd.google-earth.kml+xml": ".kml",
    "application/vnd.google-earth.kmz": ".kmz",
    "application/x-ofx": ".ofx",
    "application/x-pkcs12": ".pfx",
    "application/pkix-cert": ".cer",
    "application/x-x509-ca-cert": ".crt",
    "application/vnd.android.package-archive": ".apk",
    "application/sql": ".sql",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
    "image/heic": ".heic",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "audio/ogg": ".ogg",
    "audio/opus": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
}


def is_generic_mime(mime: str | None) -> bool:
    """Retorna True se o MIME estiver ausente ou representar binário genérico."""
    return (mime or "").split(";")[0].strip().lower() in _GENERIC_MIMES


def detect_mime_from_magic_bytes(raw_bytes: bytes | None) -> str | None:
    """Infere o MIME real inspecionando a assinatura binária (magic bytes) inicial."""
    if not raw_bytes:
        return None
    if raw_bytes.startswith(b"%PDF-"):
        return "application/pdf"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF":
        if raw_bytes[8:12] == b"WEBP":
            return "image/webp"
        if raw_bytes[8:12] == b"WAVE":
            return "audio/wav"
    if raw_bytes.startswith(b"OggS"):
        return "audio/ogg"
    if raw_bytes.startswith(b"ID3") or (
        len(raw_bytes) >= 2 and raw_bytes[0] == 0xFF and (raw_bytes[1] & 0xE0) == 0xE0
    ):
        return "audio/mpeg"
    if raw_bytes.startswith(b"Rar!\x1a\x07"):
        return "application/vnd.rar"
    if raw_bytes.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "application/x-7z-compressed"
    if raw_bytes.startswith(b"PK\x03\x04"):
        head = raw_bytes[:8192]
        if b"word/" in head:
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if b"xl/" in head:
            return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if b"ppt/" in head:
            return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        return "application/zip"
    return None


def guess_media_mime(
    filename: str | None,
    explicit_mime: str | None,
    media_type: str | None,
    raw_bytes: bytes | None = None,
) -> str:
    """Resolve o MIME real a partir de header explícito não-genérico, extensão, magic bytes ou tipo de mídia."""
    if explicit_mime and not is_generic_mime(explicit_mime):
        return explicit_mime.split(";")[0].strip()

    if filename:
        clean_name = filename.split("?", 1)[0].strip()
        ext = Path(clean_name).suffix.lower()
        if ext in _EXTENSION_TO_MIME:
            return _EXTENSION_TO_MIME[ext]
        guessed, _ = mimetypes.guess_type(clean_name)
        if guessed and not is_generic_mime(guessed):
            return guessed

    magic_mime = detect_mime_from_magic_bytes(raw_bytes)
    if magic_mime:
        return magic_mime

    mt = (media_type or "").strip().lower()
    if mt in ("image", "sticker"):
        return "image/webp" if mt == "sticker" else "image/jpeg"
    if mt == "audio":
        return "audio/ogg"
    if mt == "video":
        return "video/mp4"
    return "application/octet-stream"


def default_extension_for_mime(mime: str, media_type: str | None) -> str:
    """Retorna a extensão canônica (com ponto) para um MIME type."""
    clean = (mime or "").split(";")[0].strip().lower()
    if clean in _MIME_TO_EXTENSION:
        return _MIME_TO_EXTENSION[clean]
    if "webp" in clean or media_type == "sticker":
        return ".webp"
    if "png" in clean:
        return ".png"
    if "jpeg" in clean or "jpg" in clean:
        return ".jpg"
    if "ogg" in clean or "opus" in clean:
        return ".ogg"
    if "mp4" in clean:
        return ".mp4"
    if "pdf" in clean:
        return ".pdf"
    ext = mimetypes.guess_extension(clean)
    if ext and ext != ".bin":
        return ext
    return ".bin"


def ensure_filename_with_extension(
    filename: str | None,
    mime: str,
    media_type: str | None,
) -> str:
    """Preserva o nome original se já tiver extensão válida, ou anexa/corrige a extensão conforme o MIME."""
    raw = (filename or "").strip()
    ext = default_extension_for_mime(mime, media_type)
    if not raw:
        prefix = "figurinha" if media_type == "sticker" else (media_type or "midia")
        return f"{prefix}_{uuid.uuid4().hex[:8]}{ext}"

    base_name = Path(raw).name
    suffix = Path(base_name).suffix.lower()
    if not suffix:
        return f"{raw}{ext}"
    if suffix == ".bin" and not is_generic_mime(mime):
        stem = raw[:-4] or (media_type or "arquivo")
        return f"{stem}{ext}"
    return raw


async def _verify_folder_read_access(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    sender_user_id: uuid.UUID,
) -> bool:
    fl_res = await session.execute(
        select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
    )
    all_folders = list(fl_res.scalars().all())
    folders_by_id = {f.id: f for f in all_folders}
    target_fl = folders_by_id.get(folder_id)
    if target_fl is None:
        return True

    user = await session.get(User, sender_user_id)
    if user is None:
        return False
    if user.is_superuser:
        return True

    mem_res = await session.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == sender_user_id,
        )
    )
    member = mem_res.scalar_one_or_none()
    perms = resolve_folder_permissions(
        target_fl,
        folders_by_id,
        user,
        member,
        scope=target_fl.scope,
    )
    return bool(perms.can_view)


async def bridge_whatsapp_media_to_storage(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID | None,
    media_type: str,
    raw_media_url: str | None = None,
    media_data_b64: str | None = None,
    stored_file_id: uuid.UUID | None = None,
    media_filename: str | None = None,
    media_mimetype: str | None = None,
    context_group: str = "direct",
    context_id: str = "",
    context_label: str | None = None,
    target_route: str | None = None,
    external_ref: str | None = None,
    sender_name: str | None = None,
    caption: str | None = None,
    occurred_at: datetime | None = None,
    whatsapp_contact_id: uuid.UUID | None = None,
    contact_phone: str | None = None,
    sender_user_id: uuid.UUID | None = None,
    album_id: str | None = None,
    load_raw_bytes: bool = False,
    cleanup_gateway_disk_copy: bool = True,
) -> tuple[StoredFile | None, str | None, bytes | None]:
    """Garante que a mídia do WhatsApp/Conversa resida em `stored_files` (`Arquivos`) e retorna `(StoredFile, download_url, raw_bytes)`."""
    clean_album_id = (album_id or "").strip()[:120] or None
    clean_caption = (caption or "").strip()[:500] or None

    # Caso 1: Arquivo já existente em `Arquivos` informado por ID ou URL `/api/v1/storage/files/{id}/download`
    existing_fid = stored_file_id or extract_stored_file_id_from_url(raw_media_url)
    if existing_fid is not None:
        stored = await get_stored_file(session, existing_fid)
        if stored.workspace_id != workspace_id or stored.is_trashed:
            return None, None, None

        if stored.scope == "personal":
            if sender_user_id is None or stored.uploaded_by_user_id != sender_user_id:
                raise ForbiddenException(message="Este arquivo pertence a uma pasta pessoal privada.")
            # Se o próprio dono enviou um arquivo de Meus Arquivos na conversa, cria cópia de escopo `module`
            # para preservar a privacidade do original e permitir que os demais operadores vejam a mídia no chat.
            from src.slices.storage.cloud_tier import ensure_file_local_hydrated

            stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
            personal_bytes = read_bytes(stored.storage_path)
            personal_mime = guess_media_mime(
                media_filename or stored.filename,
                media_mimetype or stored.content_type,
                media_type,
                raw_bytes=personal_bytes,
            )
            personal_fname = ensure_filename_with_extension(
                media_filename or stored.filename,
                personal_mime,
                media_type,
            )
            copy_meta: dict[str, Any] = {
                "origin_kind": "group" if context_group == "groups" else "thread",
                "media_type": media_type,
            }
            if clean_album_id:
                copy_meta["album_id"] = clean_album_id
                if external_ref and external_ref.strip():
                    copy_meta["album_by_ref"] = {external_ref.strip(): clean_album_id}
            module_copy = await ingest_or_link_module_file(
                session=session,
                workspace_id=workspace_id,
                filename=personal_fname,
                content_type=personal_mime,
                data=personal_bytes,
                module_key="conversa",
                context_group=context_group,
                context_id=context_id,
                context_label=context_label,
                target_route=target_route,
                external_ref=external_ref,
                sender_name=sender_name,
                caption=clean_caption,
                occurred_at=occurred_at,
                user_id=sender_user_id,
                whatsapp_contact_id=whatsapp_contact_id,
                contact_phone=contact_phone,
                tags=["whatsapp", "conversa"],
                metadata_json=copy_meta,
                commit=False,
            )
            return (
                module_copy,
                build_download_url(module_copy.id, module_copy.checksum_sha256),
                personal_bytes if load_raw_bytes else None,
            )

        if stored.folder_id and sender_user_id is not None:
            can_read_folder = await _verify_folder_read_access(
                session=session,
                workspace_id=workspace_id,
                folder_id=stored.folder_id,
                sender_user_id=sender_user_id,
            )
            if not can_read_folder:
                raise ForbiddenException(message="Você não possui permissão de leitura na pasta deste arquivo.")

        raw_bytes: bytes | None = None
        if load_raw_bytes or is_generic_mime(stored.content_type) or not Path(stored.filename or "").suffix:
            try:
                from src.slices.storage.cloud_tier import ensure_file_local_hydrated

                stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
                raw_bytes = read_bytes(stored.storage_path)
            except Exception:
                raw_bytes = None

        stored_mutated = False
        cured_mime = guess_media_mime(
            media_filename or stored.filename,
            media_mimetype or stored.content_type,
            media_type,
            raw_bytes=raw_bytes,
        )
        if is_generic_mime(stored.content_type) and not is_generic_mime(cured_mime):
            stored.content_type = cured_mime
            stored_mutated = True
        cured_fname = ensure_filename_with_extension(
            stored.filename,
            cured_mime,
            media_type,
        )
        if cured_fname != stored.filename and stored.filename:
            stored.filename = cured_fname
            stored_mutated = True

        if clean_caption and not stored.description:
            stored.description = clean_caption
            stored_mutated = True
        patched_meta = _resolve_album_metadata_patch(
            stored.metadata_json if isinstance(stored.metadata_json, dict) else None,
            clean_album_id,
            external_ref,
        )
        if patched_meta is not None:
            stored.metadata_json = patched_meta
            stored_mutated = True
        if stored_mutated:
            session.add(stored)

        await ensure_file_module_link(
            session=session,
            workspace_id=workspace_id,
            file_id=stored.id,
            module_key="conversa",
            context_group=context_group,
            context_id=context_id,
            context_label=context_label,
            target_route=target_route,
            external_ref=external_ref,
            sender_name=sender_name,
            caption=clean_caption,
            occurred_at=occurred_at,
        )
        matched_pids = await resolve_matching_person_ids(
            session=session,
            workspace_id=workspace_id,
            whatsapp_contact_id=whatsapp_contact_id,
            phone=contact_phone,
        )
        if matched_pids:
            await ensure_additive_person_links(
                session=session,
                workspace_id=workspace_id,
                file_id=stored.id,
                person_ids=matched_pids,
                role_label="Conversa / WhatsApp",
                user_id=sender_user_id,
            )
        return (
            stored,
            build_download_url(stored.id, stored.checksum_sha256),
            raw_bytes if load_raw_bytes else None,
        )

    # Caso 2: Bytes fornecidos via base64 (envio outbound)
    data_bytes, b64_mime = decode_base64_media_payload(media_data_b64)
    gateway_disk_file: Path | None = None
    eff_inst_id, gw_fname = parse_gateway_media_locator(instance_id, raw_media_url)

    # Valida que eff_inst_id pertence ao workspace_id atual antes de acessar disco ou gateway (anti-spoofing cross-tenant)
    if eff_inst_id is not None and eff_inst_id != instance_id:
        from src.slices.whatsapp.models import WhatsAppInstance

        owned_inst = (
            await session.execute(
                select(WhatsAppInstance.id).where(
                    WhatsAppInstance.id == eff_inst_id,
                    WhatsAppInstance.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if owned_inst is None:
            eff_inst_id = None
            gw_fname = None

    # Caso 3: Busca bytes no disco local `whatsapp-media/` ou via HTTP no container `whatsapp-gateway`
    fetched_mime: str | None = b64_mime
    if data_bytes is None and gw_fname and eff_inst_id is not None:
        for cand_root in get_candidate_whatsapp_media_roots():
            try:
                resolved_root = cand_root.resolve()
                cand_file = (resolved_root / str(eff_inst_id) / gw_fname).resolve()
                if not cand_file.is_relative_to(resolved_root):
                    continue
            except Exception:
                continue
            if cand_file.is_file() and cand_file.stat().st_size > 0:
                try:
                    data_bytes = cand_file.read_bytes()
                    gateway_disk_file = cand_file
                    break
                except Exception:
                    pass

        if data_bytes is None:
            try:
                from src.slices.whatsapp.service import fetch_gateway_media

                gw_bytes, gw_ct = await fetch_gateway_media(eff_inst_id, gw_fname)
                if gw_bytes and len(gw_bytes) > 0:
                    data_bytes = gw_bytes
                    fetched_mime = gw_ct
            except Exception:
                data_bytes = None

    if not data_bytes:
        return None, None, None

    eff_mime = guess_media_mime(
        media_filename or gw_fname,
        media_mimetype or fetched_mime,
        media_type,
        raw_bytes=data_bytes,
    )
    raw_fname = ensure_filename_with_extension(
        media_filename or gw_fname,
        eff_mime,
        media_type,
    )

    tags = ["whatsapp", "conversa"]
    if media_type == "sticker" or (eff_mime == "image/webp" and raw_fname.lower().startswith("figurinha")):
        tags.append("sticker")
    elif media_type == "audio":
        tags.append("audio")

    meta_extra: dict[str, Any] = {
        "origin_kind": "group" if context_group == "groups" else "thread",
        "media_type": media_type,
    }
    if gw_fname:
        meta_extra["gateway_filename"] = gw_fname
        meta_extra["gateway_filenames"] = [gw_fname]
    if eff_inst_id:
        meta_extra["whatsapp_instance_id"] = str(eff_inst_id)
    if clean_album_id:
        meta_extra["album_id"] = clean_album_id
        if external_ref and external_ref.strip():
            meta_extra["album_by_ref"] = {external_ref.strip(): clean_album_id}

    stored = await ingest_or_link_module_file(
        session=session,
        workspace_id=workspace_id,
        filename=raw_fname,
        content_type=eff_mime,
        data=data_bytes,
        module_key="conversa",
        context_group=context_group,
        context_id=context_id,
        context_label=context_label,
        target_route=target_route,
        external_ref=external_ref,
        sender_name=sender_name,
        caption=clean_caption,
        occurred_at=occurred_at,
        user_id=sender_user_id,
        whatsapp_contact_id=whatsapp_contact_id,
        contact_phone=contact_phone,
        tags=tags,
        metadata_json=meta_extra,
        commit=False,
    )

    if cleanup_gateway_disk_copy and gateway_disk_file and gateway_disk_file.is_file():
        try:
            gateway_disk_file.unlink()
        except Exception:
            pass

    return (
        stored,
        build_download_url(stored.id, stored.checksum_sha256),
        data_bytes if load_raw_bytes else None,
    )


def _escape_sql_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def resolve_legacy_whatsapp_media_from_storage(
    session: AsyncSession,
    instance_id: uuid.UUID,
    filename: str,
) -> tuple[bytes, str] | None:
    """Resolve chamadas legadas `/api/v1/whatsapp/media/{instance_id}/{filename}` estritamente no Workspace da instância."""
    from src.slices.whatsapp.models import WhatsAppInstance

    safe_name = urllib.parse.unquote(filename).split("/")[-1].split("\\")[-1].strip()
    if not safe_name:
        return None
    sanitized = sanitize_filename(safe_name)
    stem_name = Path(safe_name).stem.strip()

    inst_ws = (
        await session.execute(
            select(WhatsAppInstance.workspace_id).where(WhatsAppInstance.id == instance_id)
        )
    ).scalar_one_or_none()
    if inst_ws is None:
        return None

    conversa_file_ids_subq = select(StorageFileModuleLink.file_id).where(
        StorageFileModuleLink.workspace_id == inst_ws,
        StorageFileModuleLink.module_key == "conversa",
    )

    escaped_safe = _escape_sql_like(safe_name)
    escaped_sanitized = _escape_sql_like(sanitized)

    match_conds = [
        StoredFile.filename == safe_name,
        StoredFile.filename == sanitized,
        StoredFile.storage_path.like(f"%\\_{escaped_safe}", escape="\\"),
        StoredFile.storage_path.like(f"%\\_{escaped_sanitized}", escape="\\"),
    ]
    if stem_name:
        ext_match_subq = select(StorageFileModuleLink.file_id).where(
            StorageFileModuleLink.workspace_id == inst_ws,
            StorageFileModuleLink.module_key == "conversa",
            StorageFileModuleLink.external_ref == stem_name,
        )
        match_conds.append(StoredFile.id.in_(ext_match_subq))

    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == inst_ws,
            StoredFile.is_trashed.is_(False),
            StoredFile.scope != "personal",
            StoredFile.id.in_(conversa_file_ids_subq),
            or_(*match_conds),
        )
        .order_by(StoredFile.created_at.desc())
        .limit(5)
    )

    candidates = list((await session.execute(stmt)).scalars().all())
    for cand in candidates:
        try:
            from src.slices.storage.cloud_tier import ensure_file_local_hydrated

            cand = await ensure_file_local_hydrated(session, cand, touch_access=True)
            return read_bytes(cand.storage_path), cand.content_type
        except Exception:
            continue

    # Fallback para segundo nome de arquivo deduplicado registrado em metadata_json["gateway_filenames"]
    recent_conversa_stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == inst_ws,
            StoredFile.is_trashed.is_(False),
            StoredFile.scope != "personal",
            StoredFile.id.in_(conversa_file_ids_subq),
        )
        .order_by(StoredFile.updated_at.desc())
        .limit(250)
    )
    for cand in (await session.execute(recent_conversa_stmt)).scalars().all():
        meta = cand.metadata_json if isinstance(cand.metadata_json, dict) else {}
        gw_names = meta.get("gateway_filenames") or []
        single_gw = meta.get("gateway_filename")
        if safe_name in gw_names or sanitized in gw_names or single_gw in (safe_name, sanitized):
            try:
                from src.slices.storage.cloud_tier import ensure_file_local_hydrated

                cand = await ensure_file_local_hydrated(session, cand, touch_access=True)
                return read_bytes(cand.storage_path), cand.content_type
            except Exception:
                continue

    return None


def _match_module_link_by_ext(
    links: list[StorageFileModuleLink],
    ext_id: str | None,
) -> StorageFileModuleLink | None:
    if not links:
        return None
    clean_ext = (ext_id or "").strip()
    if clean_ext:
        bare = clean_ext.split(":", 1)[-1].strip()
        for lk in links:
            lk_ref = (lk.external_ref or "").strip()
            if not lk_ref:
                continue
            if lk_ref == clean_ext or (bare and lk_ref.split(":", 1)[-1].strip() == bare):
                return lk
    return None


def _resolve_album_id_from_meta(
    raw_meta: dict[str, Any],
    ext_id: str | None,
) -> str | None:
    by_ref = raw_meta.get("album_by_ref")
    if isinstance(by_ref, dict) and ext_id:
        clean_ext = ext_id.strip()
        if clean_ext in by_ref and str(by_ref[clean_ext] or "").strip():
            return str(by_ref[clean_ext]).strip()
        if ":" in clean_ext:
            bare = clean_ext.split(":", 1)[-1].strip()
            if bare in by_ref and str(by_ref[bare] or "").strip():
                return str(by_ref[bare]).strip()
    top = str(raw_meta.get("album_id") or "").strip()
    return top or None


def _resolve_conversa_message_caption(
    msg: Any,
    media_filename: str | None,
    st_file: StoredFile | None,
    matched_link: StorageFileModuleLink | None,
    links_count: int = 0,
) -> str | None:
    mtype = (getattr(msg, "message_type", None) or "").strip().lower()
    if mtype in ("", "text", "template"):
        return None

    clean_body = (getattr(msg, "body", None) or "").strip()
    fname = (media_filename or "").strip()
    norm_fname = sanitize_filename(fname) if fname else ""

    if mtype == "document":
        if clean_body and clean_body.lower() not in _MEDIA_PLACEHOLDERS:
            if not fname or (
                clean_body != fname
                and clean_body != norm_fname
                and sanitize_filename(clean_body) != fname
            ):
                return clean_body
        if matched_link and matched_link.caption:
            cand = matched_link.caption.strip()
            if (
                cand
                and cand.lower() not in _MEDIA_PLACEHOLDERS
                and (not fname or (cand != fname and cand != norm_fname and sanitize_filename(cand) != fname))
            ):
                return cand
        return None

    if clean_body and clean_body.lower() not in _MEDIA_PLACEHOLDERS:
        return clean_body
    if matched_link and matched_link.caption:
        cand = matched_link.caption.strip()
        if cand and cand.lower() not in _MEDIA_PLACEHOLDERS:
            return cand
    if (
        matched_link is None
        and links_count <= 1
        and st_file is not None
        and not st_file.is_trashed
        and st_file.description
    ):
        cand = st_file.description.strip()
        if cand and cand.lower() not in _MEDIA_PLACEHOLDERS:
            return cand
    return None


async def enrich_messages_with_storage_state(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    messages: list[Any],
) -> dict[uuid.UUID, tuple[uuid.UUID | None, str | None, bool]]:
    """Resolve em lote `(stored_file_id, stored_file_code, media_deleted)`, `media_filename`, `caption` e `album_id` para mensagens."""
    msg_to_fid: dict[uuid.UUID, uuid.UUID] = {}
    for m in messages:
        fid = extract_stored_file_id_from_url(getattr(m, "media_url", None))
        if fid is not None:
            msg_to_fid[m.id] = fid

    files_by_id: dict[uuid.UUID, StoredFile] = {}
    links_by_fid: dict[uuid.UUID, list[StorageFileModuleLink]] = {}
    if msg_to_fid:
        target_fids = list(set(msg_to_fid.values()))
        rows_res = await session.execute(
            select(StoredFile).where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.id.in_(target_fids),
            )
        )
        files_by_id = {f.id: f for f in rows_res.scalars().all()}

        links_res = await session.execute(
            select(StorageFileModuleLink).where(
                StorageFileModuleLink.workspace_id == workspace_id,
                StorageFileModuleLink.file_id.in_(target_fids),
                StorageFileModuleLink.module_key.in_(("conversa", "whatsapp")),
            )
        )
        for lk in links_res.scalars().all():
            links_by_fid.setdefault(lk.file_id, []).append(lk)

    out: dict[uuid.UUID, tuple[uuid.UUID | None, str | None, bool]] = {}
    for m in messages:
        fid = msg_to_fid.get(m.id)
        ext_id = getattr(m, "external_id", None)
        st_file = files_by_id.get(fid) if fid is not None else None
        matched_link: StorageFileModuleLink | None = None
        resolved_filename: str | None = (
            getattr(m, "media_filename", None) or _extract_legacy_url_filename(getattr(m, "media_url", None))
        )
        resolved_album_id: str | None = getattr(m, "album_id", None)

        if fid is not None:
            if st_file is None or st_file.is_trashed:
                out[m.id] = (
                    st_file.id if st_file else None,
                    format_file_code(st_file) if st_file else None,
                    True,
                )
                if st_file is not None and not resolved_filename:
                    resolved_filename = st_file.filename
                try:
                    m.media_thumbnail_url = None
                    m.media_page_count = None
                    m.media_file_size_bytes = None
                except Exception:
                    pass
            else:
                out[m.id] = (st_file.id, format_file_code(st_file), False)
                resolved_filename = st_file.filename
                raw_meta = st_file.metadata_json if isinstance(st_file.metadata_json, dict) else {}
                raw_page_count = raw_meta.get("page_count")
                page_count = (
                    int(raw_page_count)
                    if isinstance(raw_page_count, int)
                    and not isinstance(raw_page_count, bool)
                    and raw_page_count > 0
                    else None
                )
                st_links = links_by_fid.get(st_file.id, [])
                matched_link = _match_module_link_by_ext(st_links, ext_id)
                resolved_album_id = _resolve_album_id_from_meta(raw_meta, ext_id) or resolved_album_id
                try:
                    m.metadata_json = {
                        k: v for k, v in raw_meta.items() if k not in INTERNAL_STORAGE_META_KEYS
                    }
                    m._stored_description = st_file.description
                    m.media_file_size_bytes = st_file.file_size_bytes
                    m.media_storage_tier = st_file.storage_tier
                    m.media_thumbnail_url = build_thumbnail_url(st_file)
                    m.media_page_count = page_count
                    if hasattr(m, "media_mime_type") and not getattr(m, "media_mime_type", None) and st_file.content_type:
                        m.media_mime_type = st_file.content_type
                except Exception:
                    pass

        is_conversa_msg = hasattr(m, "body") and not hasattr(m, "content")
        if is_conversa_msg:
            try:
                m.media_filename = resolved_filename
                m.album_id = resolved_album_id
                st_links_count = len(links_by_fid.get(st_file.id, [])) if st_file is not None else 0
                m.caption = _resolve_conversa_message_caption(
                    m,
                    resolved_filename,
                    st_file,
                    matched_link,
                    links_count=st_links_count,
                )
            except Exception:
                pass

    return out
