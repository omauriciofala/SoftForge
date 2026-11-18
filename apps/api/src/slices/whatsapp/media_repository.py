"""Repositório Único de Mídias na SoftForge WhatsApp API (`/api/wa/data/media` — ADR-0010).

Encapsula (Deep Module):
1. Assinatura e verificação HMAC-SHA256 de URLs temporárias de streaming (`/api/wa/media/s/{token}`),
   eliminando cópias locais de binários em sistemas externos e permitindo uso direto em `<img/video/audio>`.
2. Catálogo paginado de mídias do Workspace com filtros ricos (`phone`, `group_jid`, `module`, `context_group`,
   `context_id`, `person_id`, `media_type`, `sha256`, `search`, `since`).
3. Pre-flight de deduplicação por `SHA-256` (`O(1)` via índice `ix_stored_files_ws_checksum`) e ingestão deduplicada.
4. Vínculo OmniChannel Zero-Cópia (`StorageFileModuleLink`) conectando um único `ARQ-XXXX` a Conversas, Grupos,
   Negócios, Tickets, Agendamentos, Pessoas e entidades de sistemas externos.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.accel import sha256_bytes
from src.core.errors import AppException, ForbiddenException, NotFoundException, UnauthorizedException
from src.slices.storage.models import (
    StorageFileModuleLink,
    StorageFilePersonLink,
    StorageFolder,
    StoredFile,
)
from src.slices.storage.module_hub import serialize_module_links
from src.slices.storage.service import (
    ensure_additive_person_links,
    ensure_file_module_link,
    format_file_code,
    get_stored_file,
    get_workspace_file_by_code,
    ingest_or_link_module_file,
    is_protected_vault_file,
    normalize_module_key,
    resolve_matching_person_ids,
    sanitize_filename,
)
from src.slices.webhooks.security import validate_webhook_url
from src.slices.whatsapp.media_storage_bridge import (
    decode_base64_media_payload,
    default_extension_for_mime,
    guess_media_mime,
)

DEFAULT_SIGNED_MEDIA_TTL_SECONDS = 86400  # 24 horas
MIN_SIGNED_MEDIA_TTL_SECONDS = 60
MAX_SIGNED_MEDIA_TTL_SECONDS = 604800  # 7 dias
_SIGN_DOMAIN = b"sf-wa-media-sign-v1:"


def _signing_key() -> bytes:
    secret = (settings.SECRET_KEY or "").strip()
    if not secret:
        raise RuntimeError("SECRET_KEY ausente para assinatura de URLs do Repositório de Mídias.")
    return hmac.new(secret.encode("utf-8"), _SIGN_DOMAIN, hashlib.sha256).digest()


def create_signed_media_token(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    *,
    thumb: bool = False,
    ttl_seconds: int = DEFAULT_SIGNED_MEDIA_TTL_SECONDS,
) -> tuple[str, datetime]:
    """Gera `(token, expires_at)` assinado com HMAC-SHA256 para streaming temporário sem expor `apikey`."""
    clamped_ttl = max(
        MIN_SIGNED_MEDIA_TTL_SECONDS,
        min(MAX_SIGNED_MEDIA_TTL_SECONDS, int(ttl_seconds)),
    )
    exp_ts = int(time.time()) + clamped_ttl
    payload_bytes = json.dumps(
        {
            "w": str(workspace_id),
            "f": str(file_id),
            "e": exp_ts,
            "t": 1 if thumb else 0,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(payload_bytes).rstrip(b"=").decode("ascii")
    sig = hmac.new(_signing_key(), b64_payload.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    expires_at = datetime.fromtimestamp(exp_ts, tz=UTC)
    return f"{b64_payload}.{b64_sig}", expires_at


def verify_signed_media_token(token: str) -> tuple[uuid.UUID, uuid.UUID, bool]:
    """Valida token assinado e retorna `(workspace_id, file_id, is_thumb)`."""
    raw = (token or "").strip()
    if "." not in raw or not raw.isascii():
        raise UnauthorizedException(message="Token de mídia assinado inválido.")
    b64_payload, b64_sig = raw.split(".", 1)
    if not b64_payload or not b64_sig:
        raise UnauthorizedException(message="Token de mídia assinado malformado.")

    expected_sig = hmac.new(
        _signing_key(), b64_payload.encode("ascii"), hashlib.sha256
    ).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=")
    if not hmac.compare_digest(b64_sig.encode("ascii"), expected_b64):
        raise UnauthorizedException(message="Assinatura do token de mídia inválida.")

    pad = "=" * (-len(b64_payload) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode((b64_payload + pad).encode("ascii")))
        exp_ts = int(data["e"])
        ws_id = uuid.UUID(str(data["w"]))
        f_id = uuid.UUID(str(data["f"]))
        is_thumb = bool(data.get("t"))
    except Exception as exc:
        raise UnauthorizedException(message="Carga do token de mídia inválida.") from exc

    if int(time.time()) > exp_ts:
        raise UnauthorizedException(message="Link temporário de mídia expirado.")

    return ws_id, f_id, is_thumb


async def assert_hub_media_readable(
    session: AsyncSession,
    stored: StoredFile,
    *,
    folders_by_id: dict[uuid.UUID, StorageFolder] | None = None,
) -> None:
    """Garante que o arquivo não é privado (`personal`), não está na lixeira e respeita herança de ACL de pastas."""
    if stored.scope == "personal":
        raise ForbiddenException(
            message="Arquivos de escopo pessoal privado não podem ser acessados via WhatsApp API Hub."
        )
    if stored.is_trashed:
        raise NotFoundException(message="Arquivo movido para a lixeira.")

    curr_id = stored.folder_id
    visited: set[uuid.UUID] = set()
    while curr_id is not None and curr_id not in visited:
        visited.add(curr_id)
        folder = (
            folders_by_id.get(curr_id)
            if folders_by_id is not None
            else await session.get(StorageFolder, curr_id)
        )
        if folder is None:
            break
        if folder.scope == "personal":
            raise ForbiddenException(
                message="Arquivo protegido em pasta de escopo pessoal privado."
            )
        if folder.is_trashed:
            raise NotFoundException(message="Pasta do arquivo está na lixeira.")
        if isinstance(folder.acl_rules, dict):
            roles_cfg = folder.acl_rules.get("roles")
            if isinstance(roles_cfg, dict):
                member_cfg = roles_cfg.get("member")
                if isinstance(member_cfg, dict) and (
                    member_cfg.get("view") is False or member_cfg.get("can_view") is False
                ):
                    raise ForbiddenException(
                        message="Arquivo protegido por pasta com restrição administrativa de leitura."
                    )
            if folder.acl_rules.get("inherit") is False:
                break
        curr_id = folder.parent_id


def _default_public_origin() -> str:
    from urllib.parse import urlparse

    fe = (settings.FRONTEND_URL or "").rstrip("/")
    if fe:
        fe_host = (urlparse(fe).hostname or "").lower()
        if fe_host and fe_host not in ("localhost", "127.0.0.1", "0.0.0.0"):
            return fe
    return ""


def build_hub_media_descriptor(
    stored: StoredFile,
    *,
    origin: str | None = None,
    ttl_seconds: int = DEFAULT_SIGNED_MEDIA_TTL_SECONDS,
) -> dict[str, Any]:
    """Serializa metadados canônicos + URLs autenticadas e temporárias assinadas de um `StoredFile`."""
    prefix = (origin or "").rstrip("/") or _default_public_origin()
    code = format_file_code(stored)
    ws_id = stored.workspace_id
    signed_url: str | None = None
    signed_thumb_url: str | None = None
    expires_iso: str | None = None

    if ws_id is not None:
        full_tok, exp_dt = create_signed_media_token(
            ws_id, stored.id, thumb=False, ttl_seconds=ttl_seconds
        )
        signed_url = f"{prefix}/api/wa/media/s/{full_tok}"
        expires_iso = exp_dt.isoformat()
        if stored.thumbnail_path:
            thumb_tok, _ = create_signed_media_token(
                ws_id, stored.id, thumb=True, ttl_seconds=ttl_seconds
            )
            signed_thumb_url = f"{prefix}/api/wa/media/s/{thumb_tok}"

    links_out = [
        lk.model_dump(mode="json") for lk in serialize_module_links(stored)
    ]
    first_link_caption = next(
        (
            str(lk.get("caption")).strip()
            for lk in links_out
            if lk.get("caption") and str(lk.get("caption")).strip()
        ),
        None,
    )
    resolved_caption = (stored.description or "").strip() or first_link_caption
    raw_meta = stored.metadata_json if isinstance(stored.metadata_json, dict) else {}
    public_meta = {
        k: v
        for k, v in raw_meta.items()
        if k not in ("gateway_filenames", "gateway_filename")
    }
    return {
        "stored_file_id": str(stored.id),
        "stored_file_code": code,
        "filename": stored.filename,
        "mime_type": stored.content_type,
        "size_bytes": stored.file_size_bytes,
        "sha256": stored.checksum_sha256,
        "width": stored.width,
        "height": stored.height,
        "caption": resolved_caption,
        "description": stored.description,
        "metadata": public_meta,
        "is_protected_vault": is_protected_vault_file(stored),
        "hub_media_url": f"{prefix}/api/wa/data/media/{code}",
        "hub_thumb_url": (
            f"{prefix}/api/wa/data/media/{code}?thumb=1"
            if stored.thumbnail_path
            else None
        ),
        "signed_url": signed_url,
        "signed_thumb_url": signed_thumb_url,
        "signed_expires_at": expires_iso,
        "module_links": links_out,
        "created_at": stored.created_at.isoformat() if stored.created_at else None,
        "updated_at": stored.updated_at.isoformat() if stored.updated_at else None,
    }


def _media_type_clause(media_type: str) -> Any:
    mt = media_type.strip().lower()
    if mt == "sticker":
        return StoredFile.content_type.ilike("image/webp%")
    if mt == "image":
        return StoredFile.content_type.ilike("image/%")
    if mt == "video":
        return StoredFile.content_type.ilike("video/%")
    if mt == "audio":
        return StoredFile.content_type.ilike("audio/%")
    if mt == "document":
        return ~(
            StoredFile.content_type.ilike("image/%")
            | StoredFile.content_type.ilike("video/%")
            | StoredFile.content_type.ilike("audio/%")
        )
    return StoredFile.content_type.ilike(f"%{mt}%")


async def lookup_hub_media_by_sha256(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sha256_hex: str,
    *,
    origin: str | None = None,
) -> dict[str, Any] | None:
    """Consulta O(1) por `(workspace_id, checksum_sha256)` para deduplicação antes do upload."""
    clean_hash = (sha256_hex or "").strip().lower()
    if len(clean_hash) != 64 or any(c not in "0123456789abcdef" for c in clean_hash):
        raise AppException(
            message="Informe um hash SHA-256 hexadecimal válido de 64 caracteres.",
            status_code=400,
        )

    stmt = (
        select(StoredFile)
        .options(selectinload(StoredFile.module_links))
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.checksum_sha256 == clean_hash,
            StoredFile.scope != "personal",
            StoredFile.is_trashed.is_(False),
        )
        .order_by(StoredFile.created_at.asc())
        .limit(1)
    )
    found = (await session.execute(stmt)).scalar_one_or_none()
    if found is None:
        return None
    await assert_hub_media_readable(session, found)
    return build_hub_media_descriptor(found, origin=origin)


async def query_hub_media_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    search: str | None = None,
    media_type: str | None = None,
    sha256: str | None = None,
    module_key: str | None = None,
    context_group: str | None = None,
    context_id: str | None = None,
    phone: str | None = None,
    group_jid: str | None = None,
    person_id: uuid.UUID | None = None,
    since: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
    origin: str | None = None,
) -> dict[str, Any]:
    """Lista paginada do Repositório Único de Mídias do Workspace (`/api/wa/data/media`)."""
    stmt = (
        select(StoredFile)
        .options(selectinload(StoredFile.module_links))
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.scope != "personal",
            StoredFile.is_trashed.is_(False),
        )
    )

    if sha256 and sha256.strip():
        stmt = stmt.where(StoredFile.checksum_sha256 == sha256.strip().lower())
    if media_type and media_type.strip():
        stmt = stmt.where(_media_type_clause(media_type))
    if since is not None:
        stmt = stmt.where(StoredFile.created_at >= since)

    if person_id is not None:
        pl_subq = select(StorageFilePersonLink.file_id).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.person_id == person_id,
        )
        stmt = stmt.where(StoredFile.id.in_(pl_subq))

    has_base_link_filter = any(
        bool(v and str(v).strip())
        for v in (module_key, context_group, context_id, group_jid)
    )
    has_phone_filter = bool(phone and phone.strip())
    if has_base_link_filter or has_phone_filter:
        base_lk_subq = select(StorageFileModuleLink.file_id).where(
            StorageFileModuleLink.workspace_id == workspace_id
        )
        if module_key and module_key.strip():
            norm_mod = normalize_module_key(module_key.strip()) or module_key.strip().lower()
            base_lk_subq = base_lk_subq.where(StorageFileModuleLink.module_key == norm_mod)
        if context_group and context_group.strip():
            base_lk_subq = base_lk_subq.where(
                StorageFileModuleLink.context_group == context_group.strip().lower()
            )
        if context_id and context_id.strip():
            base_lk_subq = base_lk_subq.where(StorageFileModuleLink.context_id == context_id.strip())
        if group_jid and group_jid.strip():
            clean_gjid = group_jid.strip().lower()
            if not clean_gjid.endswith("@g.us"):
                clean_gjid = f"{clean_gjid}@g.us"
            base_lk_subq = base_lk_subq.where(
                StorageFileModuleLink.context_group == "groups",
                func.lower(StorageFileModuleLink.context_id) == clean_gjid,
            )

        if has_phone_filter and phone:
            digits = "".join(c for c in phone if c.isdigit())
            raw_p = phone.strip()
            conds = [StorageFileModuleLink.context_id.ilike(f"%{raw_p}%")]
            matched_pids: list[uuid.UUID] = []
            if digits:
                conds.append(StorageFileModuleLink.context_label.ilike(f"%{digits}%"))
                conds.append(StorageFileModuleLink.context_id.ilike(f"%{digits}%"))
                matched_pids = await resolve_matching_person_ids(
                    session, workspace_id, phone=digits
                )
            phone_lk_subq = base_lk_subq.where(or_(*conds))
            if matched_pids:
                p_files = select(StorageFilePersonLink.file_id).where(
                    StorageFilePersonLink.workspace_id == workspace_id,
                    StorageFilePersonLink.person_id.in_(matched_pids),
                )
                if has_base_link_filter:
                    stmt = stmt.where(
                        StoredFile.id.in_(base_lk_subq),
                        or_(StoredFile.id.in_(phone_lk_subq), StoredFile.id.in_(p_files)),
                    )
                else:
                    stmt = stmt.where(
                        or_(StoredFile.id.in_(phone_lk_subq), StoredFile.id.in_(p_files))
                    )
            else:
                stmt = stmt.where(StoredFile.id.in_(phone_lk_subq))
        else:
            stmt = stmt.where(StoredFile.id.in_(base_lk_subq))

    if search and search.strip():
        q = f"%{search.strip()}%"
        code_q = search.strip().upper().removeprefix("ARQ-")
        lk_search = select(StorageFileModuleLink.file_id).where(
            StorageFileModuleLink.workspace_id == workspace_id,
            or_(
                StorageFileModuleLink.context_label.ilike(q),
                StorageFileModuleLink.caption.ilike(q),
            ),
        )
        stmt = stmt.where(
            or_(
                StoredFile.filename.ilike(q),
                StoredFile.code.ilike(f"%{code_q}%"),
                StoredFile.description.ilike(q),
                StoredFile.id.in_(lk_search),
            )
        )

    total = int(
        (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    )
    rows = list(
        (
            await session.execute(
                stmt.order_by(StoredFile.created_at.desc()).offset(offset).limit(limit)
            )
        )
        .scalars()
        .all()
    )

    folders_by_id: dict[uuid.UUID, StorageFolder] = {}
    if any(r.folder_id is not None for r in rows):
        fl_rows = (
            await session.execute(
                select(StorageFolder).where(StorageFolder.workspace_id == workspace_id)
            )
        ).scalars().all()
        folders_by_id = {f.id: f for f in fl_rows}

    items: list[dict[str, Any]] = []
    for row in rows:
        try:
            await assert_hub_media_readable(session, row, folders_by_id=folders_by_id)
            items.append(build_hub_media_descriptor(row, origin=origin))
        except Exception:
            continue

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


async def resolve_raw_media_bytes_from_input(
    *,
    raw_bytes: bytes | None = None,
    media_data: str | None = None,
) -> tuple[bytes, str | None]:
    """Extrai bytes a partir de upload multipart, base64/data-URI ou URL HTTP(S) segura (anti-SSRF e anti-OOM)."""
    max_vault_mb = max(settings.MAX_UPLOAD_SIZE_MB, 100)
    max_bytes = max_vault_mb * 1024 * 1024

    if raw_bytes is not None and len(raw_bytes) > 0:
        if len(raw_bytes) > max_bytes:
            raise AppException(
                message=f"Arquivo excede o limite máximo de {max_vault_mb}MB.",
                status_code=413,
                code="FILE_TOO_LARGE",
            )
        return raw_bytes, None

    cleaned = (media_data or "").strip()
    if not cleaned:
        raise AppException(
            message="Informe o arquivo binário ('file') ou 'media_data' (base64 / URL HTTP).",
            status_code=400,
        )

    if cleaned.startswith(("http://", "https://")):
        validate_webhook_url(cleaned, allow_mock=False)
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
                async with client.stream("GET", cleaned) as resp:
                    if resp.status_code != 200:
                        raise AppException(
                            message=f"Falha ao baixar mídia da URL informada (HTTP {resp.status_code}).",
                            status_code=400,
                        )
                    chunks: list[bytes] = []
                    total_read = 0
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        total_read += len(chunk)
                        if total_read > max_bytes:
                            raise AppException(
                                message=f"Mídia externa excede o limite máximo de {max_vault_mb}MB.",
                                status_code=413,
                                code="FILE_TOO_LARGE",
                            )
                        chunks.append(chunk)
                    content = b"".join(chunks)
                    if not content:
                        raise AppException(
                            message="URL de mídia informada retornou conteúdo vazio.",
                            status_code=400,
                        )
                    ct = (resp.headers.get("content-type") or "").split(";")[0].strip() or None
                    return content, ct
        except AppException:
            raise
        except httpx.RequestError as exc:
            raise AppException(
                message=f"Não foi possível acessar a URL de mídia informada: {exc}",
                status_code=400,
            ) from exc

    decoded, detected_mime = decode_base64_media_payload(cleaned)
    if not decoded:
        raise AppException(message="Payload base64 inválido ou vazio.", status_code=400)
    if len(decoded) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo de {max_vault_mb}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )
    return decoded, detected_mime


async def ingest_hub_media_item(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    data: bytes,
    filename: str | None = None,
    mimetype: str | None = None,
    media_type: str | None = None,
    module_key: str = "whatsapp",
    context_group: str = "instances",
    context_id: str = "",
    context_label: str | None = None,
    target_route: str | None = "/crm/wpp/whatsapp",
    external_ref: str | None = None,
    sender_name: str | None = "SoftForge WhatsApp API",
    caption: str | None = None,
    contact_phone: str | None = None,
    person_id: uuid.UUID | None = None,
    origin: str | None = None,
) -> dict[str, Any]:
    """Ingere mídia no Repositório Único deduplicando por SHA-256 e registrando vínculo de origem."""
    max_vault_mb = max(settings.MAX_UPLOAD_SIZE_MB, 100)
    max_bytes = max_vault_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo de {max_vault_mb}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    checksum = sha256_bytes(data)
    existing_before = (
        await session.execute(
            select(StoredFile.id)
            .where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.checksum_sha256 == checksum,
                StoredFile.scope != "personal",
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    eff_mime = guess_media_mime(filename, mimetype, media_type)
    if filename and filename.strip():
        eff_name = sanitize_filename(filename.strip())
    else:
        ext = default_extension_for_mime(eff_mime, media_type)
        eff_name = f"wa_{checksum[:12]}{ext}"

    stored = await ingest_or_link_module_file(
        session=session,
        workspace_id=workspace_id,
        data=data,
        filename=eff_name,
        content_type=eff_mime,
        module_key=module_key,
        context_group=context_group,
        context_id=context_id,
        context_label=context_label,
        target_route=target_route,
        external_ref=external_ref,
        sender_name=sender_name,
        caption=caption,
        contact_phone=contact_phone,
    )

    if person_id is not None:
        await ensure_additive_person_links(
            session=session,
            workspace_id=workspace_id,
            file_id=stored.id,
            person_ids=[person_id],
            role_label="Relacionamento OmniChannel",
        )

    await session.flush()
    refreshed = await get_stored_file(session, stored.id)
    return {
        "deduplicated": existing_before is not None,
        "item": build_hub_media_descriptor(refreshed, origin=origin),
    }


async def link_hub_media_to_entity(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    code_or_id: str,
    *,
    module_key: str,
    context_group: str = "entity",
    context_id: str,
    context_label: str | None = None,
    target_route: str | None = None,
    external_ref: str | None = None,
    sender_name: str | None = None,
    caption: str | None = None,
    person_id: uuid.UUID | None = None,
    contact_phone: str | None = None,
    origin: str | None = None,
) -> dict[str, Any]:
    """Associa um `ARQ-XXXX` existente a qualquer entidade OmniChannel sem copiar 1 byte no disco."""
    stored = await get_workspace_file_by_code(session, workspace_id, code_or_id)
    await assert_hub_media_readable(session, stored)

    await ensure_file_module_link(
        session=session,
        workspace_id=workspace_id,
        file_id=stored.id,
        module_key=module_key,
        context_group=context_group,
        context_id=context_id,
        context_label=context_label,
        target_route=target_route,
        external_ref=external_ref,
        sender_name=sender_name,
        caption=caption,
    )

    matched_pids: list[uuid.UUID] = []
    if person_id is not None:
        matched_pids.append(person_id)
    if contact_phone:
        matched_pids.extend(
            await resolve_matching_person_ids(
                session, workspace_id, phone=contact_phone
            )
        )
    if matched_pids:
        await ensure_additive_person_links(
            session=session,
            workspace_id=workspace_id,
            file_id=stored.id,
            person_ids=list(dict.fromkeys(matched_pids)),
            role_label="Relacionamento OmniChannel",
        )

    await session.flush()
    refreshed = await get_stored_file(session, stored.id)
    return build_hub_media_descriptor(refreshed, origin=origin)
