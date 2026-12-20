"""Catálogo híbrido e ingestão de anexos do Conta Azul (API v2 + Upload ZIP) integrados ao Storage Hub."""

from __future__ import annotations

import hashlib
import importlib
import io
import ipaddress
import mimetypes
import re
import unicodedata
import uuid
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from loguru import logger
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.toolbox.models import ToolboxErpAttachment, ToolboxErpImportJob
from src.slices.toolbox.schemas import (
    ToolboxContaAzulAttachmentsUploadItem,
    ToolboxContaAzulAttachmentsUploadResponse,
    ToolboxErpAttachmentRead,
    ToolboxErpAttachmentsListResponse,
    ToolboxErpAttachmentsSummaryResponse,
)

MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024  # 50 MB por arquivo
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024  # 25 MB para links externos
MAX_ZIP_TOTAL_BYTES = 250 * 1024 * 1024  # 250 MB descomprimido por upload


def _load_optional_slice(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except ImportError:
        return None


def normalize_attachment_filename(name: str) -> str:
    """Normaliza nome de arquivo para matching resiliente (sem caminho/acentos, lowercase)."""
    base = Path(str(name or "").replace("\\", "/")).name
    nfkd = unicodedata.normalize("NFKD", base)
    no_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_accents.lower()).strip()


def strip_export_prefix(norm_name: str) -> str:
    """Remove prefixos típicos de exportação (`<uuid>_`, `YYYY-MM-DD_`, `<seq>_`) mantendo extensão."""
    stripped = re.sub(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}[\s_-]+",
        "",
        norm_name,
    )
    stripped = re.sub(r"^\d{4}-\d{2}-\d{2}[\s_-]+", "", stripped)
    stripped = re.sub(r"^\d{6,}[\s_-]+", "", stripped)
    return stripped.strip()


def _guess_content_type(filename: str, fallback: str = "application/octet-stream") -> str:
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or fallback


def _is_safe_download_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or host == "localhost" or host.endswith((".local", ".internal")):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except ValueError:
        pass
    return True


async def _download_external_attachment(
    url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> tuple[bytes, str]:
    """Baixa binário de URL externa válida rejeitando SSRF, HTML e payloads excedentes."""
    if transport is None and not _is_safe_download_url(url):
        raise AppException(
            message="URL externa do anexo bloqueada pela proteção de rede.",
            status_code=400,
            code="TOOLBOX_ATTACHMENT_UNSAFE_URL",
        )
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, transport=transport) as http:
        resp = await http.get(url)
    if resp.status_code != 200:
        raise AppException(
            message=f"Falha ao baixar anexo (HTTP {resp.status_code}).",
            status_code=502,
            code="TOOLBOX_ATTACHMENT_DOWNLOAD_FAILED",
        )
    content_type = (resp.headers.get("content-type") or "application/octet-stream").split(";")[0].strip().lower()
    if content_type.startswith("text/html"):
        raise AppException(
            message="URL externa retornou HTML em vez de arquivo.",
            status_code=422,
            code="TOOLBOX_ATTACHMENT_HTML_RESPONSE",
        )
    data = resp.content
    if not data:
        raise AppException(
            message="Arquivo retornado pela URL externa está vazio.",
            status_code=422,
            code="TOOLBOX_ATTACHMENT_EMPTY",
        )
    if len(data) > max_bytes:
        raise AppException(
            message="Arquivo excede o limite de 25 MB para download automático.",
            status_code=413,
            code="TOOLBOX_ATTACHMENT_TOO_LARGE",
        )
    return data, content_type


def extract_conta_azul_attachments_from_detail(
    detail: dict[str, Any],
    parcela_id: str,
) -> list[dict[str, Any]]:
    """Extrai e normaliza lista de anexos de `parcela.anexos` e `parcela.baixas[*].anexos`."""
    raw_candidates: list[tuple[str, str | None, int, dict[str, Any]]] = []

    p_anexos = detail.get("anexos")
    if isinstance(p_anexos, list):
        for idx, item in enumerate(p_anexos):
            if isinstance(item, dict):
                raw_candidates.append(("parcela", None, idx, item))

    baixas = detail.get("baixas")
    if isinstance(baixas, list):
        for b_idx, baixa in enumerate(baixas):
            if not isinstance(baixa, dict):
                continue
            baixa_id = str(baixa.get("id") or "").strip() or f"b{b_idx}"
            b_anexos = baixa.get("anexos")
            if isinstance(b_anexos, list):
                for idx, item in enumerate(b_anexos):
                    if isinstance(item, dict):
                        raw_candidates.append(("baixa", baixa_id, idx, item))

    extracted: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for scope, att_baixa_id, idx, raw in raw_candidates:
        ext_ref = str(raw.get("referencia") or "").strip() or None
        raw_name = str(raw.get("nome") or raw.get("arquivo") or raw.get("titulo") or "").strip()
        raw_desc = str(raw.get("descricao") or "").strip() or None
        ext_id = str(raw.get("id") or ext_ref or "").strip()
        if not ext_id:
            seed = f"{parcela_id}:{scope}:{att_baixa_id or ''}:{idx}:{raw_name or raw_desc or ''}"
            ext_id = hashlib.sha256(seed.encode()).hexdigest()[:32]
        if ext_id in seen_ids:
            continue
        seen_ids.add(ext_id)

        raw_url = str(raw.get("url") or "").strip()
        ext_url = raw_url if raw_url.startswith(("http://", "https://")) else None

        raw_kind = str(raw.get("tipo_conteudo") or "").strip().upper()
        if raw_kind not in ("FILE", "LINK"):
            content_kind = "LINK" if (ext_url and not raw_name) else "FILE"
        else:
            content_kind = raw_kind

        filename = (raw_name or raw_desc or f"anexo-{ext_id[:12]}")[:255]
        att_type = str(raw.get("tipo") or "").strip().upper() or None

        extracted.append(
            {
                "external_attachment_id": ext_id[:160],
                "external_reference": ext_ref[:160] if ext_ref else None,
                "external_baixa_id": att_baixa_id[:160] if att_baixa_id else None,
                "source_scope": scope,
                "filename": filename,
                "normalized_filename": normalize_attachment_filename(filename)[:255] or ext_id.lower()[:255],
                "attachment_type": att_type[:64] if att_type else None,
                "content_kind": content_kind,
                "description": raw_desc[:500] if raw_desc else None,
                "external_url": ext_url,
            }
        )
    return extracted


async def _find_existing_attachment(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    provider: str,
    external_parcela_id: str,
    external_attachment_id: str,
) -> ToolboxErpAttachment | None:
    for pending in session.new:
        if (
            isinstance(pending, ToolboxErpAttachment)
            and pending.workspace_id == workspace_id
            and pending.provider == provider
            and pending.external_parcela_id == external_parcela_id
            and pending.external_attachment_id == external_attachment_id
        ):
            return pending
    return (
        await session.scalars(
            select(ToolboxErpAttachment).where(
                ToolboxErpAttachment.workspace_id == workspace_id,
                ToolboxErpAttachment.provider == provider,
                ToolboxErpAttachment.external_parcela_id == external_parcela_id,
                ToolboxErpAttachment.external_attachment_id == external_attachment_id,
            )
        )
    ).first()


async def _resolve_entry_person_id(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    entry: Any,
    fin_models: Any | None,
) -> uuid.UUID | None:
    _ = fin_models
    party_id = getattr(entry, "party_id", None)
    if not party_id:
        return None
    pessoas_models = _load_optional_slice("src.slices.pessoas.models")
    if pessoas_models is None:
        return None
    PessoasPerson = pessoas_models.PessoasPerson
    person_id = await session.scalar(
        select(PessoasPerson.id).where(
            PessoasPerson.financas_party_id == party_id,
            PessoasPerson.workspace_id == workspace_id,
        )
    )
    return uuid.UUID(str(person_id)) if person_id else None


async def refresh_entry_attachments_metadata(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    entry: Any,
) -> None:
    """Atualiza `external_metadata_json['conta_azul_attachments']` do lançamento a partir do catálogo."""
    rows = list(
        (
            await session.scalars(
                select(ToolboxErpAttachment)
                .where(
                    ToolboxErpAttachment.workspace_id == workspace_id,
                    ToolboxErpAttachment.entry_id == entry.id,
                    ToolboxErpAttachment.provider == "conta_azul",
                )
                .order_by(ToolboxErpAttachment.created_at.asc())
            )
        ).all()
    )
    meta = dict(getattr(entry, "external_metadata_json", None) or {})
    meta["conta_azul_attachments"] = [
        {
            "id": str(row.id),
            "external_id": row.external_attachment_id,
            "filename": row.filename,
            "tipo": row.attachment_type,
            "description": row.description,
            "content_kind": row.content_kind,
            "status": row.status,
            "stored_file_id": str(row.stored_file_id) if row.stored_file_id else None,
            "external_url": row.external_url,
        }
        for row in rows
    ]
    entry.external_metadata_json = meta


async def _link_binary_to_attachments(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    attachments: list[ToolboxErpAttachment],
    filename: str,
    content_type: str,
    data: bytes,
    user_id: uuid.UUID | None,
    fin_models: Any | None = None,
) -> tuple[uuid.UUID, list[uuid.UUID], int]:
    """Ingere arquivo no Storage Hub (dedup SHA-256) e vincula aos lançamentos e Pessoas."""
    module_hub = _load_optional_slice("src.slices.storage.module_hub")
    if module_hub is None:
        raise AppException(
            message="Fatia de Storage indisponível para gravar anexos.",
            status_code=503,
            code="STORAGE_SLICE_UNAVAILABLE",
        )
    ingest_or_link_module_file = module_hub.ingest_or_link_module_file

    if fin_models is None:
        fin_models = _load_optional_slice("src.slices.financas.models")

    clean_ct = (content_type or "").split(";")[0].strip()
    if not clean_ct or clean_ct == "application/octet-stream":
        clean_ct = _guess_content_type(filename)

    stored_id: uuid.UUID | None = None
    entry_ids: list[uuid.UUID] = []
    linked_now = 0
    now = datetime.now(UTC)

    for att in attachments:
        extra_persons = [att.person_id] if att.person_id else None
        target_route = "/fin/pagar" if att.entry_type == "payable" else "/fin/receber"
        stored = await ingest_or_link_module_file(
            session,
            workspace_id=workspace_id,
            filename=filename or att.filename,
            content_type=clean_ct,
            data=data,
            module_key="financas",
            context_group="lancamentos",
            context_id=str(att.entry_id),
            context_label=(att.entry_description or "Lançamento Conta Azul")[:180],
            target_route=target_route,
            external_ref=f"conta_azul:attachment:{att.external_attachment_id}"[:160],
            caption=att.description or att.attachment_type,
            user_id=user_id,
            extra_person_ids=extra_persons,
            tags=["conta_azul", (att.attachment_type or "anexo").lower()],
            metadata_json={
                "source": "conta_azul",
                "conta_azul_attachment_id": att.external_attachment_id,
                "conta_azul_parcela_id": att.external_parcela_id,
                "conta_azul_baixa_id": att.external_baixa_id,
            },
            commit=False,
        )
        stored_id = stored.id
        att.stored_file_id = stored.id
        att.status = "linked"
        att.last_error = None
        att.linked_at = now
        linked_now += 1
        if att.entry_id not in entry_ids:
            entry_ids.append(att.entry_id)

    await session.flush()

    if fin_models is not None and entry_ids:
        FinancasEntry = fin_models.FinancasEntry
        entries = list(
            (
                await session.scalars(
                    select(FinancasEntry).where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.id.in_(entry_ids),
                    )
                )
            ).all()
        )
        for entry in entries:
            await refresh_entry_attachments_metadata(
                session, workspace_id=workspace_id, entry=entry
            )

    assert stored_id is not None
    return stored_id, entry_ids, linked_now


async def sync_entry_conta_azul_attachments(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID | None,
    entry: Any,
    detail: dict[str, Any],
    fin_models: Any | None = None,
    user_id: uuid.UUID | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, int]:
    """Cataloga anexos de parcela/baixa no banco e baixa automaticamente quando `url` existir."""
    parcela_id = str(detail.get("id") or detail.get("id_parcela") or "").strip()
    if not parcela_id:
        parcela_id = str((getattr(entry, "external_metadata_json", None) or {}).get("conta_azul_parcela_id") or "").strip()
    if not parcela_id:
        return {"discovered": 0, "linked": 0, "pending": 0}

    extracted = extract_conta_azul_attachments_from_detail(detail, parcela_id)
    if not extracted:
        return {"discovered": 0, "linked": 0, "pending": 0}

    person_id = await _resolve_entry_person_id(
        session, workspace_id=workspace_id, entry=entry, fin_models=fin_models
    )

    to_download: list[ToolboxErpAttachment] = []
    pending_count = 0
    linked_count = 0

    for item in extracted:
        att = await _find_existing_attachment(
            session,
            workspace_id=workspace_id,
            provider="conta_azul",
            external_parcela_id=parcela_id,
            external_attachment_id=item["external_attachment_id"],
        )
        if att is None:
            initial_status = (
                "external_link"
                if item["content_kind"] == "LINK" and item["external_url"]
                else "pending_file"
            )
            att = ToolboxErpAttachment(
                workspace_id=workspace_id,
                connection_id=connection_id,
                provider="conta_azul",
                external_attachment_id=item["external_attachment_id"],
                external_reference=item["external_reference"],
                external_parcela_id=parcela_id,
                external_baixa_id=item["external_baixa_id"],
                source_scope=item["source_scope"],
                entry_id=entry.id,
                entry_type=str(getattr(entry, "entry_type", "payable") or "payable")[:24],
                entry_description=(getattr(entry, "description", None) or "")[:255] or None,
                entry_due_date=(getattr(entry, "due_date", None) or "")[:16] or None,
                person_id=person_id,
                filename=item["filename"],
                normalized_filename=item["normalized_filename"],
                attachment_type=item["attachment_type"],
                content_kind=item["content_kind"],
                description=item["description"],
                external_url=item["external_url"],
                status=initial_status,
            )
            session.add(att)
        else:
            if connection_id is not None:
                att.connection_id = connection_id
            att.entry_id = entry.id
            att.entry_type = str(getattr(entry, "entry_type", att.entry_type) or att.entry_type)[:24]
            att.entry_description = (getattr(entry, "description", None) or att.entry_description or "")[:255] or None
            att.entry_due_date = (getattr(entry, "due_date", None) or att.entry_due_date or "")[:16] or None
            if person_id is not None:
                att.person_id = person_id
            att.filename = item["filename"]
            att.normalized_filename = item["normalized_filename"]
            att.attachment_type = item["attachment_type"]
            att.description = item["description"]
            if item["external_url"]:
                att.external_url = item["external_url"]

        if att.status == "linked" and att.stored_file_id is not None:
            linked_count += 1
            continue

        if item["external_url"]:
            to_download.append(att)
        else:
            att.status = "pending_file"
            pending_count += 1

    await session.flush()

    for att in to_download:
        assert att.external_url is not None
        try:
            data, content_type = await _download_external_attachment(
                att.external_url, transport=transport
            )
            await _link_binary_to_attachments(
                session,
                workspace_id=workspace_id,
                attachments=[att],
                filename=att.filename,
                content_type=content_type,
                data=data,
                user_id=user_id,
                fin_models=fin_models,
            )
            linked_count += 1
        except Exception as exc:
            err_msg = getattr(exc, "message", None) or str(exc)
            if att.content_kind == "LINK":
                att.status = "external_link"
                att.last_error = None
            else:
                att.status = "download_failed"
                att.last_error = err_msg[:400]
                pending_count += 1

    await session.flush()
    await refresh_entry_attachments_metadata(session, workspace_id=workspace_id, entry=entry)
    return {"discovered": len(extracted), "linked": linked_count, "pending": pending_count}


async def get_conta_azul_attachments_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> ToolboxErpAttachmentsSummaryResponse:
    rows = (
        await session.execute(
            select(ToolboxErpAttachment.status, func.count(ToolboxErpAttachment.id))
            .where(
                ToolboxErpAttachment.workspace_id == workspace_id,
                ToolboxErpAttachment.provider == "conta_azul",
            )
            .group_by(ToolboxErpAttachment.status)
        )
    ).all()
    counts = {str(st): int(cnt or 0) for st, cnt in rows}
    entries_pending = await session.scalar(
        select(func.count(func.distinct(ToolboxErpAttachment.entry_id))).where(
            ToolboxErpAttachment.workspace_id == workspace_id,
            ToolboxErpAttachment.provider == "conta_azul",
            ToolboxErpAttachment.status.in_(["pending_file", "download_failed"]),
        )
    )
    active_job_id = await session.scalar(
        select(ToolboxErpImportJob.id)
        .where(
            ToolboxErpImportJob.workspace_id == workspace_id,
            ToolboxErpImportJob.provider == "conta_azul",
            ToolboxErpImportJob.current_stage == "sync_attachments",
            ToolboxErpImportJob.status.in_(["pending", "running"]),
        )
        .order_by(ToolboxErpImportJob.created_at.desc())
        .limit(1)
    )
    return ToolboxErpAttachmentsSummaryResponse(
        total=sum(counts.values()),
        linked=counts.get("linked", 0),
        pending_file=counts.get("pending_file", 0),
        external_link=counts.get("external_link", 0),
        download_failed=counts.get("download_failed", 0),
        entries_with_pending=int(entries_pending or 0),
        active_sync_job_id=active_job_id,
    )


async def list_conta_azul_attachments(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    status: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ToolboxErpAttachmentsListResponse:
    summary = await get_conta_azul_attachments_summary(session, workspace_id)
    base = select(ToolboxErpAttachment).where(
        ToolboxErpAttachment.workspace_id == workspace_id,
        ToolboxErpAttachment.provider == "conta_azul",
    )
    if status and status != "all":
        if status == "pending":
            base = base.where(ToolboxErpAttachment.status.in_(["pending_file", "download_failed"]))
        else:
            base = base.where(ToolboxErpAttachment.status == status)
    if q and q.strip():
        like_term = f"%{q.strip().lower()}%"
        base = base.where(
            or_(
                func.lower(ToolboxErpAttachment.filename).like(like_term),
                func.lower(func.coalesce(ToolboxErpAttachment.entry_description, "")).like(like_term),
                func.lower(func.coalesce(ToolboxErpAttachment.description, "")).like(like_term),
            )
        )

    total = int(
        (await session.scalar(select(func.count()).select_from(base.subquery()))) or 0
    )
    rows = (
        await session.scalars(
            base.order_by(ToolboxErpAttachment.entry_due_date.desc(), ToolboxErpAttachment.created_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(limit, 200)))
        )
    ).all()
    return ToolboxErpAttachmentsListResponse(
        items=[ToolboxErpAttachmentRead.model_validate(r) for r in rows],
        total=total,
        summary=summary,
    )


def _iter_safe_zip_members(
    raw_bytes: bytes,
    *,
    remaining_budget: int,
    errors: list[str],
) -> tuple[list[tuple[str, str, bytes]], int]:
    """Descompacta ZIP validando Zip Slip, arquivos ocultos/__MACOSX e limites de tamanho."""
    extracted: list[tuple[str, str, bytes]] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile:
        errors.append("Arquivo ZIP inválido ou corrompido.")
        return extracted, remaining_budget

    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            raw_member = info.filename.replace("\\", "/")
            if raw_member.startswith("/") or ".." in Path(raw_member).parts:
                errors.append(f"Entrada ZIP ignorada por caminho inválido: {info.filename}")
                continue
            parts = [p for p in Path(raw_member).parts if p and p != "."]
            if not parts or parts[0] == "__MACOSX" or parts[-1].startswith("."):
                continue
            if info.file_size > MAX_ATTACHMENT_BYTES:
                errors.append(f"'{parts[-1]}' excede o limite de 50 MB por arquivo.")
                continue
            if info.file_size > remaining_budget:
                errors.append("Limite máximo de 250 MB descomprimidos por envio excedido.")
                break
            data = zf.read(info)
            if not data:
                continue
            if len(data) > MAX_ATTACHMENT_BYTES:
                errors.append(f"'{parts[-1]}' excede o limite de 50 MB por arquivo.")
                continue
            if len(data) > remaining_budget:
                errors.append("Limite máximo de 250 MB descomprimidos por envio excedido.")
                break
            remaining_budget -= len(data)
            filename = parts[-1][:255]
            extracted.append((raw_member, _guess_content_type(filename), data))

    return extracted, remaining_budget


def _match_catalog_attachments(
    arc_path: str,
    *,
    by_ext_id: dict[str, list[ToolboxErpAttachment]],
    by_norm_name: dict[str, list[ToolboxErpAttachment]],
    by_stripped_name: dict[str, list[ToolboxErpAttachment]],
) -> list[ToolboxErpAttachment]:
    """Resolve anexos catalogados compatíveis por ID/referência, nome normalizado ou sem prefixo."""
    low_path = arc_path.lower()
    base_name = Path(arc_path.replace("\\", "/")).name
    low_stem = Path(base_name).stem.lower()

    matched_ids: set[uuid.UUID] = set()
    matched: list[ToolboxErpAttachment] = []

    def _add_all(candidates: list[ToolboxErpAttachment]) -> None:
        for cand in candidates:
            if cand.id not in matched_ids:
                matched_ids.add(cand.id)
                matched.append(cand)

    # 1. Match por external_attachment_id / external_reference (exato no stem ou presente no caminho)
    if low_stem in by_ext_id:
        _add_all(by_ext_id[low_stem])
    else:
        for token, candidates in by_ext_id.items():
            if len(token) >= 8 and token in low_path:
                _add_all(candidates)

    if matched:
        return matched

    # 2. Match por nome normalizado completo
    norm = normalize_attachment_filename(base_name)
    if norm and norm in by_norm_name:
        _add_all(by_norm_name[norm])
        return matched

    # 3. Match secundário removendo prefixo de exportação (<uuid>_, YYYY-MM-DD_, <seq>_)
    stripped = strip_export_prefix(norm)
    if stripped and stripped in by_stripped_name:
        _add_all(by_stripped_name[stripped])

    return matched


async def upload_conta_azul_attachments_archive(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    files: list[tuple[str, str, bytes]],
) -> ToolboxContaAzulAttachmentsUploadResponse:
    """Processa ZIP/arquivos exportados, casa com anexos pendentes e grava no Storage Hub."""
    catalog = list(
        (
            await session.scalars(
                select(ToolboxErpAttachment).where(
                    ToolboxErpAttachment.workspace_id == workspace_id,
                    ToolboxErpAttachment.provider == "conta_azul",
                )
            )
        ).all()
    )

    by_ext_id: dict[str, list[ToolboxErpAttachment]] = defaultdict(list)
    by_norm_name: dict[str, list[ToolboxErpAttachment]] = defaultdict(list)
    by_stripped_name: dict[str, list[ToolboxErpAttachment]] = defaultdict(list)
    for row in catalog:
        by_ext_id[row.external_attachment_id.lower()].append(row)
        if row.external_reference:
            by_ext_id[row.external_reference.lower()].append(row)
        norm = row.normalized_filename or normalize_attachment_filename(row.filename)
        if norm:
            by_norm_name[norm].append(row)
            stripped = strip_export_prefix(norm)
            if stripped:
                by_stripped_name[stripped].append(row)

    remaining_budget = MAX_ZIP_TOTAL_BYTES
    errors: list[str] = []
    expanded: list[tuple[str, str, bytes]] = []

    for orig_name, content_type, raw_bytes in files:
        clean_name = Path(str(orig_name or "arquivo").replace("\\", "/")).name
        if not raw_bytes:
            continue
        if clean_name.lower().endswith(".zip") or content_type in (
            "application/zip",
            "application/x-zip-compressed",
        ):
            zip_entries, remaining_budget = _iter_safe_zip_members(
                raw_bytes,
                remaining_budget=remaining_budget,
                errors=errors,
            )
            expanded.extend(zip_entries)
        else:
            if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
                errors.append(f"'{clean_name}' excede o limite de 50 MB por arquivo.")
                continue
            if len(raw_bytes) > remaining_budget:
                errors.append("Limite máximo de 250 MB por envio excedido.")
                break
            remaining_budget -= len(raw_bytes)
            expanded.append((clean_name, content_type or _guess_content_type(clean_name), raw_bytes))

    fin_models = _load_optional_slice("src.slices.financas.models")
    matched_files = 0
    linked_attachments_count = 0
    already_linked_count = 0
    unmatched_files: list[str] = []
    matches: list[ToolboxContaAzulAttachmentsUploadItem] = []

    for arc_path, ct, data in expanded:
        display_name = Path(arc_path.replace("\\", "/")).name
        candidates = _match_catalog_attachments(
            arc_path,
            by_ext_id=by_ext_id,
            by_norm_name=by_norm_name,
            by_stripped_name=by_stripped_name,
        )
        if not candidates:
            unmatched_files.append(display_name)
            continue

        pending_targets = [c for c in candidates if c.status != "linked"]
        already_count = len(candidates) - len(pending_targets)
        already_linked_count += already_count

        if not pending_targets:
            matched_files += 1
            matches.append(
                ToolboxContaAzulAttachmentsUploadItem(
                    filename=display_name,
                    matched_count=0,
                    stored_file_id=candidates[0].stored_file_id,
                    entry_ids=list({c.entry_id for c in candidates}),
                )
            )
            continue

        try:
            stored_id, entry_ids, linked_now = await _link_binary_to_attachments(
                session,
                workspace_id=workspace_id,
                attachments=pending_targets,
                filename=display_name,
                content_type=ct,
                data=data,
                user_id=user_id,
                fin_models=fin_models,
            )
            matched_files += 1
            linked_attachments_count += linked_now
            matches.append(
                ToolboxContaAzulAttachmentsUploadItem(
                    filename=display_name,
                    matched_count=linked_now,
                    stored_file_id=stored_id,
                    entry_ids=entry_ids,
                )
            )
        except Exception as exc:
            logger.warning(f"[ToolBox ContaAzul] Falha ao ingerir anexo '{display_name}': {exc}")
            errors.append(f"Falha ao vincular '{display_name}': {getattr(exc, 'message', None) or exc}")

    await session.commit()
    return ToolboxContaAzulAttachmentsUploadResponse(
        processed_files=len(expanded),
        matched_files=matched_files,
        linked_attachments_count=linked_attachments_count,
        already_linked_count=already_linked_count,
        unmatched_files=unmatched_files,
        errors=errors,
        matches=matches,
    )


async def upload_single_conta_azul_attachment(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    attachment_id: uuid.UUID,
    *,
    filename: str,
    content_type: str,
    data: bytes,
) -> ToolboxErpAttachmentRead:
    att = (
        await session.scalars(
            select(ToolboxErpAttachment).where(
                ToolboxErpAttachment.id == attachment_id,
                ToolboxErpAttachment.workspace_id == workspace_id,
            )
        )
    ).first()
    if att is None:
        raise NotFoundException(message="Anexo Conta Azul não encontrado neste workspace.")
    if not data:
        raise AppException(message="Arquivo enviado está vazio.", status_code=400)
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise AppException(
            message="Arquivo excede o limite de 50 MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    await _link_binary_to_attachments(
        session,
        workspace_id=workspace_id,
        attachments=[att],
        filename=filename or att.filename,
        content_type=content_type or _guess_content_type(filename or att.filename),
        data=data,
        user_id=user_id,
    )
    await session.commit()
    await session.refresh(att)
    return ToolboxErpAttachmentRead.model_validate(att)
