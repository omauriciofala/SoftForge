"""API M2M Dedicada do Cofre Central `/arq` (`/api/arq/*` e `/api/v1/arq/*` — ADR-0022).

Desacoplada da fatia `whatsapp` (100% compatível com Deletion Test):
- Autenticação M2M via `Authorization: Bearer sf_live_...` ou `X-API-Key: sf_live_...`.
- Catálogo paginado, pre-flight `SHA-256` (`O(1)`), upload deduplicado (JSON base64 ou multipart),
  streaming `HTTP Range 206` + `ETag` + `?thumb=1` com re-hidratação transparente de arquivos `cloud_only`,
  URLs assinadas temporárias `/api/arq/s/{token}` e vínculos N:N independentes (`POST/DELETE .../links`).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.accel import sha256_bytes
from src.core.database import get_db
from src.core.errors import AppException, ForbiddenException, NotFoundException, UnauthorizedException
from src.slices.apikeys.service import authenticate_api_key
from src.slices.storage.cloud_tier import ensure_file_local_hydrated
from src.slices.storage.core_io import (
    build_efficient_file_response,
    format_file_code,
    get_stored_file,
    get_workspace_file_by_code,
    map_file_to_response,
    sanitize_filename,
    upload_workspace_file,
)
from src.slices.storage.models import (
    StorageFileModuleLink,
    StorageFilePersonLink,
    StorageFolder,
    StoredFile,
)
from src.slices.storage.module_hub import (
    ensure_additive_person_links,
    ensure_file_module_link,
    ingest_or_link_module_file,
    normalize_module_key,
    remove_file_module_link,
    resolve_matching_person_ids,
)
from src.slices.storage.shares_and_links import resolve_storage_public_origin

DEFAULT_VAULT_SIGN_TTL_SECONDS = 86400
MIN_VAULT_SIGN_TTL_SECONDS = 60
MAX_VAULT_SIGN_TTL_SECONDS = 604800
_ARQ_SIGN_DOMAIN = b"sf-arq-vault-sign-v1:"

vault_router = APIRouter(tags=["Cofre de Arquivos (/arq M2M)"])


@dataclass
class VaultAuthContext:
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    scopes: list[str]


def _signing_key() -> bytes:
    secret = (settings.SECRET_KEY or "").strip()
    if not secret:
        raise RuntimeError("SECRET_KEY ausente para assinatura de URLs do Cofre /arq.")
    return hmac.new(secret.encode("utf-8"), _ARQ_SIGN_DOMAIN, hashlib.sha256).digest()


def create_vault_signed_token(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    *,
    thumb: bool = False,
    ttl_seconds: int = DEFAULT_VAULT_SIGN_TTL_SECONDS,
) -> tuple[str, datetime]:
    clamped_ttl = max(MIN_VAULT_SIGN_TTL_SECONDS, min(MAX_VAULT_SIGN_TTL_SECONDS, int(ttl_seconds)))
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
    return f"{b64_payload}.{b64_sig}", datetime.fromtimestamp(exp_ts, tz=UTC)


def verify_vault_signed_token(token: str) -> tuple[uuid.UUID, uuid.UUID, bool]:
    raw = (token or "").strip()
    if "." not in raw or not raw.isascii():
        raise UnauthorizedException(message="Token assinado do Cofre /arq inválido.")
    b64_payload, b64_sig = raw.split(".", 1)
    if not b64_payload or not b64_sig:
        raise UnauthorizedException(message="Token assinado malformado.")

    expected_sig = hmac.new(_signing_key(), b64_payload.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=")
    if not hmac.compare_digest(b64_sig.encode("ascii"), expected_b64):
        raise UnauthorizedException(message="Assinatura do token do Cofre /arq inválida.")

    pad = "=" * (-len(b64_payload) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode((b64_payload + pad).encode("ascii")))
        exp_ts = int(data["e"])
        ws_id = uuid.UUID(str(data["w"]))
        f_id = uuid.UUID(str(data["f"]))
        is_thumb = bool(data.get("t"))
    except Exception as exc:
        raise UnauthorizedException(message="Carga do token do Cofre /arq inválida.") from exc

    if int(time.time()) > exp_ts:
        raise UnauthorizedException(message="Link temporário do Cofre /arq expirado.")

    return ws_id, f_id, is_thumb


def _extract_raw_m2m_token(request: Request) -> str | None:
    x_key = (request.headers.get("x-api-key") or request.headers.get("apikey") or "").strip()
    if x_key:
        return x_key
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return None


def _check_vault_scopes(scopes: list[str], *, write: bool) -> None:
    norm = {str(s).strip().lower() for s in (scopes or []) if str(s).strip()}
    if not norm or "*" in norm or "storage:*" in norm or "arq:*" in norm or "files:*" in norm:
        return
    if write:
        if "storage:write" in norm or "arq:write" in norm:
            return
        raise ForbiddenException(message="Chave de API sem permissão de escrita no Cofre /arq.")
    if "storage:read" in norm or "storage:write" in norm or "arq:read" in norm or "arq:write" in norm:
        return
    raise ForbiddenException(message="Chave de API sem permissão de leitura no Cofre /arq.")


async def _authenticate_vault(
    request: Request,
    session: AsyncSession,
    *,
    write: bool = False,
) -> VaultAuthContext:
    raw = _extract_raw_m2m_token(request)
    if not raw:
        raise UnauthorizedException(
            message="Credencial ausente. Informe 'Authorization: Bearer sf_live_...' ou 'X-API-Key: sf_live_...'."
        )
    api_key = await authenticate_api_key(session, raw)
    if api_key is None:
        raise UnauthorizedException(message="Chave de API inválida ou revogada.")
    scopes = list(api_key.scopes or ["*"])
    _check_vault_scopes(scopes, write=write)
    return VaultAuthContext(
        workspace_id=api_key.workspace_id,
        user_id=api_key.user_id,
        scopes=scopes,
    )


async def get_vault_read_auth(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> VaultAuthContext:
    return await _authenticate_vault(request, session, write=False)


async def get_vault_write_auth(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> VaultAuthContext:
    return await _authenticate_vault(request, session, write=True)


async def _assert_vault_file_readable(session: AsyncSession, stored: StoredFile) -> None:
    if stored.scope == "personal":
        raise ForbiddenException(
            message="Arquivos de escopo pessoal privado não são acessíveis pela API M2M do Cofre."
        )
    if stored.is_trashed:
        raise NotFoundException(message="Arquivo movido para a lixeira.")

    curr_id = stored.folder_id
    visited: set[uuid.UUID] = set()
    while curr_id is not None and curr_id not in visited:
        visited.add(curr_id)
        folder = await session.get(StorageFolder, curr_id)
        if folder is None:
            break
        if folder.scope == "personal":
            raise ForbiddenException(message="Arquivo protegido em pasta pessoal privada.")
        curr_id = folder.parent_id


def _build_vault_descriptor(
    file: StoredFile,
    *,
    origin: str | None = None,
    ttl_seconds: int = DEFAULT_VAULT_SIGN_TTL_SECONDS,
) -> dict[str, Any]:
    resp = map_file_to_response(file)
    data = resp.model_dump(mode="json")
    code = format_file_code(file)
    base = (origin or "").rstrip("/")
    data["content_url"] = f"{base}/api/arq/files/{code}/content"
    data["thumb_content_url"] = f"{base}/api/arq/files/{code}/content?thumb=1" if resp.thumbnail_url else None
    if file.workspace_id is not None:
        tok, exp = create_vault_signed_token(file.workspace_id, file.id, thumb=False, ttl_seconds=ttl_seconds)
        tok_t, _ = create_vault_signed_token(file.workspace_id, file.id, thumb=True, ttl_seconds=ttl_seconds)
        data["signed_url"] = f"{base}/api/arq/s/{tok}"
        data["signed_thumb_url"] = f"{base}/api/arq/s/{tok_t}" if resp.thumbnail_url else None
        data["signed_expires_at"] = exp.isoformat()
    else:
        data["signed_url"] = None
        data["signed_thumb_url"] = None
        data["signed_expires_at"] = None
    return data


def _decode_base64_payload(raw: str) -> bytes:
    cleaned = (raw or "").strip()
    if not cleaned:
        raise AppException(message="Conteúdo base64 vazio.", status_code=400)
    if cleaned.startswith("data:") and ";base64," in cleaned:
        cleaned = cleaned.split(";base64,", 1)[1].strip()
    try:
        decoded = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppException(message="Payload base64 inválido.", status_code=400) from exc
    if not decoded:
        raise AppException(message="Payload base64 decodificado vazio.", status_code=400)
    return decoded


class VaultSignRequest(BaseModel):
    ttl_seconds: int = Field(default=DEFAULT_VAULT_SIGN_TTL_SECONDS, ge=MIN_VAULT_SIGN_TTL_SECONDS, le=MAX_VAULT_SIGN_TTL_SECONDS)


class VaultModuleLinkRequest(BaseModel):
    module_key: str = Field(min_length=2, max_length=60)
    context_group: str = Field(default="entity", max_length=60)
    context_id: str = Field(min_length=1, max_length=140)
    context_label: str | None = Field(default=None, max_length=255)
    target_route: str | None = Field(default=None, max_length=500)
    external_ref: str | None = Field(default=None, max_length=160)
    sender_name: str | None = Field(default=None, max_length=160)
    caption: str | None = Field(default=None, max_length=500)
    person_id: uuid.UUID | None = None
    contact_phone: str | None = Field(default=None, max_length=40)


class VaultJsonUploadRequest(BaseModel):
    base64_data: str = Field(..., min_length=1)
    filename: str = Field(default="arquivo.bin", max_length=255)
    content_type: str = Field(default="application/octet-stream", max_length=100)
    module_key: str | None = Field(default=None, max_length=60)
    context_group: str = Field(default="entity", max_length=60)
    context_id: str = Field(default="", max_length=140)
    context_label: str | None = Field(default=None, max_length=255)
    target_route: str | None = Field(default=None, max_length=500)
    external_ref: str | None = Field(default=None, max_length=160)
    sender_name: str | None = Field(default=None, max_length=160)
    caption: str | None = Field(default=None, max_length=500)
    person_id: uuid.UUID | None = None
    contact_phone: str | None = Field(default=None, max_length=40)
    tags: list[str] = Field(default_factory=list)


@vault_router.get("/files", summary="Catálogo paginado do Cofre Central /arq (M2M)")
async def vault_list_files(
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_read_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    module: str | None = Query(default=None),
    context_group: str | None = Query(default=None),
    context_id: str | None = Query(default=None),
    person_id: uuid.UUID | None = Query(default=None),
    media_type: str | None = Query(default=None, description="image, video, audio, document"),
    storage_tier: str | None = Query(default=None, description="local, synced, cloud_only"),
    sha256: str | None = Query(default=None),
    search: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    conds: list[Any] = [
        StoredFile.workspace_id == auth.workspace_id,
        StoredFile.is_trashed.is_(False),
        StoredFile.scope != "personal",
    ]
    if sha256 and sha256.strip():
        conds.append(func.lower(StoredFile.checksum_sha256) == sha256.strip().lower())
    if storage_tier and storage_tier.strip().lower() in ("local", "synced", "cloud_only"):
        conds.append(func.coalesce(StoredFile.storage_tier, "local") == storage_tier.strip().lower())
    if since is not None:
        conds.append(StoredFile.created_at >= since)
    if person_id is not None:
        pl_subq = select(StorageFilePersonLink.file_id).where(
            StorageFilePersonLink.workspace_id == auth.workspace_id,
            StorageFilePersonLink.person_id == person_id,
        )
        conds.append(StoredFile.id.in_(pl_subq))
    if module or context_group or context_id:
        lk_subq = select(StorageFileModuleLink.file_id).where(
            StorageFileModuleLink.workspace_id == auth.workspace_id
        )
        if module and module.strip():
            norm_mod = normalize_module_key(module) or module.strip().lower()
            lk_subq = lk_subq.where(StorageFileModuleLink.module_key == norm_mod)
        if context_group and context_group.strip():
            lk_subq = lk_subq.where(StorageFileModuleLink.context_group == context_group.strip().lower())
        if context_id and context_id.strip():
            lk_subq = lk_subq.where(StorageFileModuleLink.context_id == context_id.strip())
        conds.append(StoredFile.id.in_(lk_subq))
    if media_type and media_type.strip():
        mt = media_type.strip().lower()
        if mt in ("image", "video", "audio"):
            conds.append(StoredFile.content_type.like(f"{mt}/%"))
        elif mt == "document":
            conds.append(
                or_(
                    StoredFile.content_type.like("application/pdf%"),
                    StoredFile.content_type.like("text/%"),
                    StoredFile.content_type.like("application/vnd.%"),
                    StoredFile.content_type.like("application/msword%"),
                )
            )
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(
            or_(
                StoredFile.code.ilike(term),
                StoredFile.filename.ilike(term),
                StoredFile.description.ilike(term),
            )
        )

    total = int(
        (await session.execute(select(func.count(StoredFile.id)).where(*conds))).scalar() or 0
    )
    stmt = (
        select(StoredFile)
        .where(*conds)
        .options(
            selectinload(StoredFile.person_links).selectinload(StorageFilePersonLink.person),
            selectinload(StoredFile.module_links),
        )
        .order_by(StoredFile.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    files = list((await session.execute(stmt)).scalars().all())
    origin = resolve_storage_public_origin(request)
    return {
        "items": [_build_vault_descriptor(fi, origin=origin) for fi in files],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@vault_router.get("/files/by-sha256/{sha256}", summary="Pre-flight de deduplicação por SHA-256")
async def vault_lookup_by_sha256(
    sha256: str,
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_read_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    clean_hash = sha256.strip().lower()
    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == auth.workspace_id,
            func.lower(StoredFile.checksum_sha256) == clean_hash,
            StoredFile.scope != "personal",
            StoredFile.is_trashed.is_(False),
        )
        .options(
            selectinload(StoredFile.person_links).selectinload(StorageFilePersonLink.person),
            selectinload(StoredFile.module_links),
        )
        .order_by(StoredFile.created_at.asc())
        .limit(1)
    )
    stored = (await session.execute(stmt)).scalar_one_or_none()
    if stored is None:
        return {"found": False, "file": None}
    origin = resolve_storage_public_origin(request)
    return {"found": True, "file": _build_vault_descriptor(stored, origin=origin)}


@vault_router.post(
    "/files",
    status_code=status.HTTP_201_CREATED,
    summary="Ingerir arquivo no Cofre /arq com deduplicação SHA-256 (multipart ou JSON base64)",
)
async def vault_upload_file(
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_write_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    ct_header = (request.headers.get("content-type") or "").lower()
    data: bytes
    filename: str
    content_type: str
    module_key: str | None = None
    context_group = "entity"
    context_id = ""
    context_label: str | None = None
    target_route: str | None = None
    external_ref: str | None = None
    sender_name: str | None = None
    caption: str | None = None
    person_id: uuid.UUID | None = None
    contact_phone: str | None = None
    tags: list[str] = []

    if "multipart/form-data" in ct_header:
        form = await request.form()
        up_file = form.get("file")
        if up_file is None or not hasattr(up_file, "read"):
            raise AppException(message="Campo multipart 'file' obrigatório.", status_code=400)
        data = await up_file.read()
        filename = str(form.get("filename") or getattr(up_file, "filename", None) or "arquivo.bin")
        content_type = str(
            form.get("content_type")
            or getattr(up_file, "content_type", None)
            or "application/octet-stream"
        )
        raw_mk = form.get("module_key")
        module_key = str(raw_mk).strip() if raw_mk else None
        context_group = str(form.get("context_group") or "entity").strip() or "entity"
        context_id = str(form.get("context_id") or "").strip()
        context_label = str(form.get("context_label")).strip() if form.get("context_label") else None
        target_route = str(form.get("target_route")).strip() if form.get("target_route") else None
        external_ref = str(form.get("external_ref")).strip() if form.get("external_ref") else None
        sender_name = str(form.get("sender_name")).strip() if form.get("sender_name") else None
        caption = str(form.get("caption")).strip() if form.get("caption") else None
        contact_phone = str(form.get("contact_phone")).strip() if form.get("contact_phone") else None
        raw_pid = form.get("person_id")
        if raw_pid:
            try:
                person_id = uuid.UUID(str(raw_pid).strip())
            except ValueError as exc:
                raise AppException(message="person_id inválido.", status_code=400) from exc
        raw_tags = form.get("tags")
        if raw_tags:
            tags = [t.strip() for t in str(raw_tags).split(",") if t.strip()]
    else:
        raw_json = await request.json()
        payload = VaultJsonUploadRequest.model_validate(raw_json)
        data = _decode_base64_payload(payload.base64_data)
        filename = payload.filename
        content_type = payload.content_type
        module_key = payload.module_key
        context_group = payload.context_group
        context_id = payload.context_id
        context_label = payload.context_label
        target_route = payload.target_route
        external_ref = payload.external_ref
        sender_name = payload.sender_name
        caption = payload.caption
        person_id = payload.person_id
        contact_phone = payload.contact_phone
        tags = list(payload.tags or [])

    if not data:
        raise AppException(message="Conteúdo do arquivo está vazio.", status_code=400)

    checksum = sha256_bytes(data)
    existing_before = (
        await session.execute(
            select(StoredFile.id)
            .where(
                StoredFile.workspace_id == auth.workspace_id,
                StoredFile.checksum_sha256 == checksum,
                StoredFile.scope != "personal",
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    clean_name = sanitize_filename(filename)
    if module_key and module_key.strip():
        stored = await ingest_or_link_module_file(
            session=session,
            workspace_id=auth.workspace_id,
            filename=clean_name,
            content_type=content_type,
            data=data,
            module_key=module_key.strip(),
            context_group=context_group,
            context_id=context_id,
            context_label=context_label,
            target_route=target_route,
            external_ref=external_ref,
            sender_name=sender_name,
            caption=caption,
            user_id=auth.user_id,
            contact_phone=contact_phone,
            extra_person_ids=[person_id] if person_id else None,
            tags=tags,
            commit=False,
        )
    else:
        stored = await upload_workspace_file(
            session=session,
            workspace_id=auth.workspace_id,
            user_id=auth.user_id,
            filename=clean_name,
            content_type=content_type,
            data=data,
            entity_type="general",
            entity_id=context_id or None,
            category=context_group,
            description=caption,
            tags=tags,
            scope="shared",
            deduplicate_module_checksum=True,
        )
        if person_id is not None:
            await ensure_additive_person_links(
                session=session,
                workspace_id=auth.workspace_id,
                file_id=stored.id,
                person_ids=[person_id],
                role_label="Cofre /arq",
                user_id=auth.user_id,
            )

    await session.commit()
    refreshed = await get_stored_file(session, stored.id)
    origin = resolve_storage_public_origin(request)
    return {
        "deduplicated": existing_before is not None,
        "file": _build_vault_descriptor(refreshed, origin=origin),
    }


@vault_router.get("/files/{code_or_id}", summary="Consultar metadados de um arquivo no Cofre /arq")
async def vault_get_file(
    code_or_id: str,
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_read_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    await _assert_vault_file_readable(session, stored)
    refreshed = await get_stored_file(session, stored.id)
    origin = resolve_storage_public_origin(request)
    return _build_vault_descriptor(refreshed, origin=origin)


@vault_router.get("/files/{code_or_id}/content", summary="Streaming de conteúdo/miniatura com re-hidratação automática")
async def vault_stream_content(
    code_or_id: str,
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_read_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool = Query(default=False),
) -> Response:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    await _assert_vault_file_readable(session, stored)
    if not thumb:
        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
    return build_efficient_file_response(request, stored, thumb=thumb)


@vault_router.post("/files/{code_or_id}/sign", summary="Gerar URL assinada temporária HMAC (/api/arq/s/{token})")
async def vault_sign_file(
    code_or_id: str,
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_read_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: VaultSignRequest | None = None,
) -> dict[str, Any]:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    await _assert_vault_file_readable(session, stored)
    ttl = req.ttl_seconds if req else DEFAULT_VAULT_SIGN_TTL_SECONDS
    tok, exp = create_vault_signed_token(auth.workspace_id, stored.id, thumb=False, ttl_seconds=ttl)
    tok_t, _ = create_vault_signed_token(auth.workspace_id, stored.id, thumb=True, ttl_seconds=ttl)
    origin = resolve_storage_public_origin(request).rstrip("/")
    return {
        "file_id": str(stored.id),
        "code": format_file_code(stored),
        "signed_url": f"{origin}/api/arq/s/{tok}",
        "signed_thumb_url": f"{origin}/api/arq/s/{tok_t}" if stored.thumbnail_path else None,
        "expires_at": exp.isoformat(),
    }


@vault_router.get("/s/{token}", summary="Streaming público temporário autenticado por HMAC")
async def vault_signed_stream(
    token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: bool | None = Query(default=None),
) -> Response:
    ws_id, file_id, token_is_thumb = verify_vault_signed_token(token)
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != ws_id:
        raise ForbiddenException(message="Token não pertence a este workspace.")
    await _assert_vault_file_readable(session, stored)
    want_thumb = True if token_is_thumb else bool(thumb)
    if not want_thumb:
        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
    return build_efficient_file_response(
        request,
        stored,
        thumb=want_thumb,
        cache_control="private, max-age=86400",
    )


@vault_router.post("/files/{code_or_id}/links", summary="Vincular arquivo existente a um sistema/entidade sem duplicar bytes")
async def vault_add_link(
    code_or_id: str,
    req: VaultModuleLinkRequest,
    request: Request,
    auth: Annotated[VaultAuthContext, Depends(get_vault_write_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    await _assert_vault_file_readable(session, stored)

    await ensure_file_module_link(
        session=session,
        workspace_id=auth.workspace_id,
        file_id=stored.id,
        module_key=req.module_key,
        context_group=req.context_group,
        context_id=req.context_id,
        context_label=req.context_label,
        target_route=req.target_route,
        external_ref=req.external_ref,
        sender_name=req.sender_name,
        caption=req.caption,
    )

    pids: list[uuid.UUID] = []
    if req.person_id is not None:
        pids.append(req.person_id)
    if req.contact_phone:
        pids.extend(await resolve_matching_person_ids(session, auth.workspace_id, phone=req.contact_phone))
    if pids:
        await ensure_additive_person_links(
            session=session,
            workspace_id=auth.workspace_id,
            file_id=stored.id,
            person_ids=list(dict.fromkeys(pids)),
            role_label=req.module_key.upper(),
            user_id=auth.user_id,
        )

    await session.commit()
    refreshed = await get_stored_file(session, stored.id)
    origin = resolve_storage_public_origin(request)
    return {"ok": True, "file": _build_vault_descriptor(refreshed, origin=origin)}


@vault_router.delete(
    "/files/{code_or_id}/links/{link_id}",
    summary="Desvincular um registro/sistema de um arquivo sem apagar o binário",
)
async def vault_remove_link(
    code_or_id: str,
    link_id: uuid.UUID,
    auth: Annotated[VaultAuthContext, Depends(get_vault_write_auth)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    stored = await get_workspace_file_by_code(session, auth.workspace_id, code_or_id)
    removed = await remove_file_module_link(session, auth.workspace_id, stored.id, link_id)
    if not removed:
        raise NotFoundException(message="Vínculo não encontrado para este arquivo.")
    await session.commit()
    refreshed = await get_stored_file(session, stored.id)
    return {
        "ok": True,
        "removed_link_id": str(link_id),
        "remaining_links_count": len(getattr(refreshed, "module_links", None) or []),
    }
