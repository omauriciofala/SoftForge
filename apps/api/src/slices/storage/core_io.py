import asyncio
import io
import mimetypes
import os
import re
import secrets
import urllib.parse
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.accel import extract_image_dimensions, sha256_bytes
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import (
    StorageFileModuleLink,
    StorageFilePersonLink,
    StorageFolder,
    StoredFile,
)
from src.slices.storage.module_hub import (
    ensure_file_module_link,
    infer_default_context_group_and_route,
    normalize_module_key,
    serialize_module_links,
)
from src.slices.storage.schemas import (
    StorageBatchActionRequest,
    StorageBatchActionResponse,
    StorageFilePersonLinkInput,
    StorageFilePersonLinkResponse,
    StoredFileResponse,
    StoredFileUpdateRequest,
)
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole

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


def _utcnow() -> datetime:
    return datetime.now(UTC)


def sanitize_filename(filename: str) -> str:
    """Sanitiza o nome original do arquivo removendo caracteres perigosos."""
    clean = re.sub(r"[^\w\.-]", "_", filename.strip())
    return clean or "arquivo_anexo"


SPREADSHEET_PREVIEW_EXTENSIONS = {
    ".xlsx",
    ".xlsm",
    ".ods",
    ".xls",
}


def is_spreadsheet_previewable_file(filename: str, content_type: str | None) -> bool:
    """Identifica se um arquivo é uma planilha binária (.xlsx, .xlsm, .ods, .xls) elegível para Grade Tabular no AttachmentModal."""
    ext = Path(filename or "").suffix.lower()
    if ext in SPREADSHEET_PREVIEW_EXTENSIONS:
        return True
    ct = (content_type or "").lower()
    return any(
        token in ct
        for token in (
            "spreadsheetml",
            "ms-excel",
            "opendocument.spreadsheet",
        )
    )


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
    if not storage_path or "\x00" in storage_path:
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    root = get_local_storage_root()
    root_str = os.path.normpath(str(root))
    root_prefix = root_str if root_str.endswith(os.sep) else root_str + os.sep
    norm_target = os.path.normpath(os.path.join(root_str, storage_path))
    if not norm_target.startswith(root_prefix):
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    real_root = os.path.realpath(root_str)
    real_prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep
    real_parent = os.path.realpath(os.path.dirname(norm_target))
    if real_parent != real_root and not real_parent.startswith(real_prefix):
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    target = Path(norm_target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


_STORAGE_PREFIX_RE = re.compile(
    r"^(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{8})_"
)


def _strip_storage_prefix(basename: str) -> str:
    """Remove prefixo UUID legado (36 chars) ou prefixo curto (8 chars) do nome físico no disco."""
    return _STORAGE_PREFIX_RE.sub("", basename)


async def _resolve_workspace_storage_segment(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> str:
    """Retorna o segmento curto e legível `ws/<slug>` para o workspace (fallback `ws/<8chars>`)."""
    raw_slug = await session.scalar(
        select(Workspace.slug).where(Workspace.id == workspace_id)
    )
    if raw_slug and str(raw_slug).strip():
        safe_slug = re.sub(r"[^a-zA-Z0-9_-]", "-", str(raw_slug).strip().lower()).strip("-")
        if safe_slug:
            return f"ws/{safe_slug}"
    return f"ws/{workspace_id.hex[:8]}"


_STORAGE_ENTITY_SHORT_SLUGS: dict[str, str] = {
    "projects": "proj",
    "project": "proj",
    "dev_tasks": "ia",
    "dev_task": "ia",
    "knowledge": "rag",
    "knowledge_document": "rag",
    "tickets": "tkt",
    "ticket": "tkt",
    "suprimentos": "sup",
    "financas": "fin",
    "pessoas": "pes",
    "person": "pes",
    "whatsapp": "crm",
    "conversa": "crm",
    "tenant_branding": "empresa",
    "general": "geral",
}

_STORAGE_SCOPE_SHORT_SLUGS: dict[str, str] = {
    "personal": "meus",
    "shared": "rede",
    "module": "mod",
}


def build_canonical_storage_path(
    ws_segment: str,
    file_code: str,
    clean_name: str,
    ref_dt: datetime | None = None,
) -> str:
    """Retorna o caminho físico imutável `ws/<slug>/AAAA/MM/<ARQ-XXXX>_<nome>.ext` (ADR-0022)."""
    dt = ref_dt or _utcnow()
    safe_code = re.sub(r"[^A-Z0-9-]", "", (file_code or "ARQ-0000").strip().upper()) or "ARQ-0000"
    p = Path(clean_name or "arquivo")
    ext = p.suffix[:24]
    stem = (p.stem or "arquivo")[:120]
    safe_filename = f"{safe_code}_{stem}{ext}"
    return f"{ws_segment}/{dt.year:04d}/{dt.month:02d}/{safe_filename}"


def build_canonical_thumbnail_path(
    storage_path: str,
    file_code: str | None = None,
) -> str:
    """Retorna o caminho separado da miniatura WebP em `thumbs/...` (sempre local, ADR-0022)."""
    norm = (storage_path or "").strip().lstrip("/")
    parts = [p for p in norm.split("/") if p]
    if (
        len(parts) >= 5
        and parts[0] == "ws"
        and parts[2].isdigit()
        and len(parts[2]) == 4
        and parts[3].isdigit()
        and len(parts[3]) == 2
    ):
        slug, year, month = parts[1], parts[2], parts[3]
        raw_stem = Path(parts[-1]).stem
        safe_code = re.sub(r"[^A-Z0-9-]", "", (file_code or "").strip().upper())
        thumb_name = safe_code or raw_stem
        return f"thumbs/ws/{slug}/{year}/{month}/{thumb_name}.webp"
    if norm.startswith("thumbs/"):
        return norm if norm.endswith(".webp") else f"{norm}.webp"
    return f"thumbs/{norm}.webp"


def _shorten_storage_folder_segment(effective_scope: str, entity_type: str | None) -> str:
    """Converte escopo ou entity_type em subpasta curta canônica no disco (`meus`, `rede`, `sup`, `fin`, etc.)."""
    if entity_type and entity_type.strip():
        et = entity_type.strip().lower()
        if et in _STORAGE_ENTITY_SHORT_SLUGS:
            return _STORAGE_ENTITY_SHORT_SLUGS[et]
        if et.startswith("tickets"):
            return "tkt"
        if et.startswith("suprimentos"):
            return "sup"
        if et.startswith("financas"):
            return "fin"
        if et.startswith("conversa"):
            return "crm"
        cleaned = re.sub(r"[^a-z0-9_-]", "", sanitize_filename(et).lower())[:12]
        return cleaned or "mod"

    sc = (effective_scope or "shared").strip().lower()
    if sc in _STORAGE_SCOPE_SHORT_SLUGS:
        return _STORAGE_SCOPE_SHORT_SLUGS[sc]
    cleaned_sc = re.sub(r"[^a-z0-9_-]", "", sanitize_filename(sc).lower())[:12]
    return cleaned_sc or "rede"


def _try_self_heal_missing_storage_file(storage_path: str, target: Path) -> bool:
    """Restaura sem usar RAM a partir de STORAGE_FALLBACK_DIRS (nunca mistura dev e prod sem configuração explícita)."""
    import shutil

    basename = target.name
    if not basename:
        return False
    suffix_name = _strip_storage_prefix(basename) or basename

    env_fallbacks = os.environ.get("STORAGE_FALLBACK_DIRS", "").strip()
    if not env_fallbacks:
        return False

    candidate_roots: list[Path] = [
        Path(raw_dir.strip())
        for raw_dir in env_fallbacks.split(os.pathsep)
        if raw_dir.strip()
    ]

    seen_roots: set[str] = set()
    for cand_root in candidate_roots:
        try:
            resolved_cand = cand_root.resolve()
        except Exception:
            continue
        root_key = str(resolved_cand)
        if root_key in seen_roots or not resolved_cand.is_dir():
            continue
        seen_roots.add(root_key)

        try:
            direct = (resolved_cand / storage_path).resolve()
        except Exception:
            direct = None
        if (
            direct is not None
            and direct.is_relative_to(resolved_cand)
            and direct.is_file()
            and direct != target
            and direct.stat().st_size > 0
        ):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(direct, target)
            return True

        for pattern in (basename, f"*_{suffix_name}"):
            try:
                for match in resolved_cand.rglob(pattern):
                    resolved_match = match.resolve()
                    if (
                        resolved_match.is_relative_to(resolved_cand)
                        and resolved_match.is_file()
                        and resolved_match != target
                        and resolved_match.stat().st_size > 0
                    ):
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(resolved_match, target)
                        return True
            except Exception:
                continue
    return False


def resolve_local_storage_file_path(storage_path: str) -> Path:
    """Resolve o caminho físico seguro no disco (com auto-recuperação se necessário), sem ler o binário inteiro em RAM."""
    root = get_local_storage_root()
    target = (root / storage_path).resolve()
    if not target.is_relative_to(root):
        raise AppException(
            message="Tentativa de acesso a caminho inválido no storage (Path Traversal protection).",
            status_code=400,
        )
    if not target.exists():
        healed = _try_self_heal_missing_storage_file(storage_path, target)
        if not healed or not target.exists():
            raise NotFoundException(message="Arquivo físico não encontrado no storage.")
    return target


def read_bytes(storage_path: str) -> bytes:
    """Lê os bytes do arquivo a partir do storage (com auto-recuperação a partir de /var/repo/ quando aplicável)."""
    target = resolve_local_storage_file_path(storage_path)
    return target.read_bytes()


_BYTE_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$", re.IGNORECASE)


def _iter_file_byte_range(path: Path, start: int, end: int, chunk_size: int = 65536) -> Iterator[bytes]:
    remaining = end - start + 1
    with path.open("rb") as fh:
        fh.seek(start)
        while remaining > 0:
            block = fh.read(min(chunk_size, remaining))
            if not block:
                break
            remaining -= len(block)
            yield block


def build_efficient_file_response(
    request: Request | None,
    file: StoredFile,
    *,
    thumb: bool = False,
    disposition: str = "inline",
    cache_control: str = "private, max-age=3600",
    extra_headers: dict[str, str] | None = None,
) -> Response:
    """Serve `StoredFile` ou miniatura WebP via `FileResponse` / `HTTP Range (206)` + `ETag SHA-256 (304)`."""
    use_thumb = bool(thumb and file.thumbnail_path)
    target_path: Path
    effective_media_type = file.content_type or "application/octet-stream"
    effective_filename = file.filename or "arquivo"

    if use_thumb and file.thumbnail_path:
        try:
            target_path = resolve_local_storage_file_path(file.thumbnail_path)
            effective_media_type = "image/webp"
            effective_filename = f"thumb_{Path(effective_filename).stem}.webp"
        except Exception:
            use_thumb = False
            target_path = resolve_local_storage_file_path(file.storage_path)
    else:
        target_path = resolve_local_storage_file_path(file.storage_path)

    total_size = target_path.stat().st_size
    safe_disp_name = urllib.parse.quote(effective_filename)
    etag_val: str | None = None
    if file.checksum_sha256:
        suffix = "-thumb" if use_thumb else ""
        etag_val = f'"{file.checksum_sha256}{suffix}"'

    headers: dict[str, str] = {
        "Accept-Ranges": "bytes",
        "Cache-Control": cache_control,
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{safe_disp_name}",
        "X-Stored-File-Code": format_file_code(file),
    }
    if file.checksum_sha256:
        headers["X-Checksum-SHA256"] = file.checksum_sha256
    if etag_val:
        headers["ETag"] = etag_val
    if extra_headers:
        headers.update(extra_headers)

    if request is not None and etag_val:
        inm = (request.headers.get("if-none-match") or "").strip()
        if inm:
            inm_tokens = [tok.strip().removeprefix("W/") for tok in inm.split(",")]
            if "*" in inm_tokens or etag_val in inm_tokens:
                return Response(status_code=304, headers=headers)

    range_header = (request.headers.get("range") or "").strip() if request is not None else ""
    if range_header and total_size > 0:
        m = _BYTE_RANGE_RE.match(range_header)
        if m:
            raw_start, raw_end = m.group(1), m.group(2)
            start: int
            end: int
            valid_range = True
            if raw_start == "" and raw_end == "":
                valid_range = False
                start, end = 0, 0
            elif raw_start == "":
                suffix_len = int(raw_end)
                if suffix_len <= 0:
                    valid_range = False
                    start, end = 0, 0
                else:
                    start = max(0, total_size - suffix_len)
                    end = total_size - 1
            else:
                start = int(raw_start)
                end = int(raw_end) if raw_end != "" else (total_size - 1)
                if start >= total_size or end < start:
                    valid_range = False
                else:
                    end = min(end, total_size - 1)

            if not valid_range:
                err_headers = dict(headers)
                err_headers["Content-Range"] = f"bytes */{total_size}"
                return Response(status_code=416, headers=err_headers)

            part_headers = dict(headers)
            part_headers["Content-Range"] = f"bytes {start}-{end}/{total_size}"
            part_headers["Content-Length"] = str(end - start + 1)
            return StreamingResponse(
                _iter_file_byte_range(target_path, start, end),
                status_code=206,
                media_type=effective_media_type,
                headers=part_headers,
            )

    return FileResponse(
        path=str(target_path),
        media_type=effective_media_type,
        headers=headers,
    )


def is_protected_vault_file(file: StoredFile) -> bool:
    """Retorna True se o arquivo pertence ao Acervo Protegido OmniChannel/WhatsApp/Módulos ou tem vínculos ativos (ADR-0010 / ADR-0022)."""
    try:
        if getattr(file, "module_links", None):
            return True
    except Exception:
        pass
    et = (file.entity_type or "").strip().lower()
    return et in ("whatsapp", "conversa", "conversa_inbox", "conversa_groups")


def _summarize_active_links(file: StoredFile) -> str:
    links = list(getattr(file, "module_links", None) or [])
    if not links:
        return ""
    labels: list[str] = []
    for lk in links[:4]:
        mod = (getattr(lk, "module_key", None) or "modulo").upper()
        ctx = (getattr(lk, "context_label", None) or getattr(lk, "context_id", None) or "").strip()
        labels.append(f"{mod}: {ctx}" if ctx else mod)
    extra = f" e +{len(links) - 4}" if len(links) > 4 else ""
    return ", ".join(labels) + extra


def assert_can_purge_protected_vault_file(
    file: StoredFile,
    user: User | None,
    membership: WorkspaceMember | None,
) -> None:
    """Impede em modo fail-closed que operadores comuns destruam ou sobrescrevam mídias do Acervo Protegido (restrito ao Owner)."""
    if not is_protected_vault_file(file):
        return
    if user is not None and user.is_superuser:
        return
    if membership is not None and membership.role == WorkspaceRole.OWNER:
        return
    raise ForbiddenException(
        message=(
            "Este arquivo pertence ao Acervo Protegido OmniChannel/Módulos e não pode ser apagado "
            "ou sobrescrito fisicamente por operadores comuns. Apenas o Proprietário (Owner) do Workspace pode autorizar esta ação."
        )
    )


def assert_can_delete_file_with_links(
    file: StoredFile,
    user: User | None,
    membership: WorkspaceMember | None,
    *,
    force_purge: bool = False,
) -> None:
    """Protege contra exclusão acidental qualquer arquivo que ainda possua vínculos ativos em módulos/sistemas (ADR-0022)."""
    assert_can_purge_protected_vault_file(file, user, membership)
    links = list(getattr(file, "module_links", None) or [])
    if not links:
        return
    is_owner = bool((user is not None and user.is_superuser) or (membership is not None and membership.role == WorkspaceRole.OWNER))
    if force_purge:
        if is_owner:
            return
        raise ForbiddenException(
            message="Apenas o Proprietário (Owner) do Workspace pode forçar a exclusão de um arquivo com vínculos ativos."
        )
    usage = _summarize_active_links(file)
    raise AppException(
        message=(
            f"Este arquivo está em uso em {len(links)} local(is) ({usage}). "
            "Desvincule-o primeiro ou utilize exclusão forçada pelo Proprietário."
        ),
        status_code=409,
        code="FILE_HAS_ACTIVE_LINKS",
    )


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


def is_pdf_file(
    filename: str | None,
    content_type: str | None,
    data: bytes | None = None,
) -> bool:
    """Identifica se o arquivo representa um documento PDF por MIME, extensão ou assinatura binária."""
    clean_ct = (content_type or "").split(";")[0].strip().lower()
    if clean_ct in ("application/pdf", "application/x-pdf"):
        return True
    if Path(filename or "").suffix.lower() == ".pdf":
        return True
    return bool(data is not None and data.startswith(b"%PDF-"))


def process_pdf_thumbnail_and_metadata(
    data: bytes,
    storage_path: str,
    file_code: str | None = None,
) -> tuple[int | None, int | None, str | None, int | None]:
    """Renderiza a 1ª página de um PDF em miniatura WebP opaca (~600px) e extrai `(width, height, thumb_path, page_count)`."""
    if not data or not data.startswith(b"%PDF-"):
        return None, None, None, None

    pdf: Any = None
    try:
        import pypdfium2 as pdfium
        from PIL import Image

        pdf = pdfium.PdfDocument(data)
        page_count = int(len(pdf))
        if page_count <= 0:
            return None, None, None, None

        page: Any = pdf[0]
        bitmap: Any = None
        try:
            raw_w, raw_h = page.get_size()
            page_w = max(float(raw_w or 600.0), 1.0)
            page_h = max(float(raw_h or 800.0), 1.0)
            scale = max(0.2, min(min(600.0 / page_w, 900.0 / page_h), 3.0))
            bitmap = page.render(scale=scale)
            pil_img = bitmap.to_pil()
        finally:
            if bitmap is not None:
                try:
                    bitmap.close()
                except Exception:
                    pass
            try:
                page.close()
            except Exception:
                pass

        if pil_img.mode in ("RGBA", "LA", "P"):
            rgba = pil_img.convert("RGBA")
            rgb_img = Image.new("RGB", rgba.size, (255, 255, 255))
            rgb_img.paste(rgba, mask=rgba.split()[3])
        elif pil_img.mode != "RGB":
            rgb_img = pil_img.convert("RGB")
        else:
            rgb_img = pil_img.copy()

        if rgb_img.width > 600 or rgb_img.height > 900:
            rgb_img.thumbnail((600, 900))

        thumb_path = build_canonical_thumbnail_path(storage_path, file_code=file_code)
        buf = io.BytesIO()
        rgb_img.save(buf, format="WEBP", quality=85)
        save_bytes(thumb_path, buf.getvalue())
        return int(rgb_img.width), int(rgb_img.height), thumb_path, page_count
    except Exception:
        return None, None, None, None
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass


def process_image_and_thumbnail(
    data: bytes,
    content_type: str,
    storage_path: str,
    file_code: str | None = None,
) -> tuple[int | None, int | None, str | None]:
    """Extrai (width, height) e gera miniatura WebP quando o arquivo é uma imagem."""
    is_image = (content_type or "").lower().startswith("image/") or data.startswith(
        (b"\x89PNG\r\n\x1a\n", b"\xff\xd8", b"GIF87a", b"GIF89a", b"RIFF")
    )
    if not is_image:
        return None, None, None

    thumb_path = build_canonical_thumbnail_path(storage_path, file_code=file_code)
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


def process_file_thumbnail_and_metadata(
    data: bytes,
    content_type: str,
    storage_path: str,
    filename: str | None = None,
    file_code: str | None = None,
) -> tuple[int | None, int | None, str | None, dict[str, Any]]:
    """Extrai miniatura e metadados para imagens ou PDFs de forma unificada."""
    if is_pdf_file(filename, content_type, data):
        w, h, thumb_path, page_count = process_pdf_thumbnail_and_metadata(
            data,
            storage_path,
            file_code=file_code,
        )
        extra_meta: dict[str, Any] = {"page_count": page_count} if page_count else {}
        return w, h, thumb_path, extra_meta
    w, h, thumb_path = process_image_and_thumbnail(
        data,
        content_type,
        storage_path,
        file_code=file_code,
    )
    return w, h, thumb_path, {}


async def ensure_pdf_thumbnail_on_demand(
    session: AsyncSession,
    file: StoredFile,
) -> bool:
    """Gera sob demanda a miniatura WebP e `page_count` para um PDF legado ainda sem thumbnail."""
    if not is_pdf_file(file.filename, file.content_type):
        return False

    if file.thumbnail_path:
        try:
            resolve_local_storage_file_path(file.thumbnail_path)
            return True
        except Exception:
            pass

    try:
        target = resolve_local_storage_file_path(file.storage_path)
        data = target.read_bytes()
    except Exception:
        return False

    w, h, thumb_path, page_count = await asyncio.to_thread(
        process_pdf_thumbnail_and_metadata,
        data,
        file.storage_path,
        file_code=format_file_code(file),
    )
    if not thumb_path:
        return False

    file.thumbnail_path = thumb_path
    if w and h:
        file.width = w
        file.height = h
    if page_count:
        meta = dict(file.metadata_json or {})
        meta["page_count"] = page_count
        file.metadata_json = meta
    session.add(file)
    await session.commit()
    return True


def resolve_host_repository_path() -> str:
    """Retorna o caminho físico base no servidor host (/var/repo/...) para os arquivos de storage."""
    frontend_url = settings.FRONTEND_URL or ""
    default_host_repo = (
        "/var/repo/dev2-sf.redepronta.com/uploads"
        if ("dev2-" in frontend_url or "dev-" in frontend_url)
        else "/var/repo/sf.redepronta.com/uploads"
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
    """Gera a URL da miniatura para imagens e PDFs (incluindo geração lazy)."""
    if (
        not file.thumbnail_path
        and not (file.content_type or "").lower().startswith("image/")
        and not is_pdf_file(file.filename, file.content_type)
    ):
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
        is_protected_vault=is_protected_vault_file(f),
        storage_tier=(getattr(f, "storage_tier", None) or "local"),
        cloud_provider=getattr(f, "cloud_provider", None),
        cloud_remote_path=getattr(f, "cloud_remote_path", None),
        cloud_synced_at=getattr(f, "cloud_synced_at", None),
        offloaded_at=getattr(f, "offloaded_at", None),
        last_accessed_at=getattr(f, "last_accessed_at", None) or f.updated_at or f.created_at,
        pin_local=bool(getattr(f, "pin_local", False)),
        cloud_sync_error=getattr(f, "cloud_sync_error", None),
        active_links_count=len(getattr(f, "module_links", None) or []),
        is_text_editable=is_text_editable_file(f.filename, f.content_type),
        is_spreadsheet_previewable=is_spreadsheet_previewable_file(f.filename, f.content_type),
        host_file_path=build_host_file_path(f.storage_path),
        linked_persons=linked_persons,
        module_links=serialize_module_links(f),
        download_url=build_download_url(f.id, f.checksum_sha256),
        thumbnail_url=build_thumbnail_url(f),
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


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
        if file.scope == "module" and (not file.entity_type or file.entity_type in ("general", "pessoas", "person")):
            file.entity_type = "pessoas"
            file.entity_id = str(ordered_valid_pids[0])
            session.add(file)
        elif file.entity_type in ("pessoas", "person"):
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
    deduplicate_module_checksum: bool = True,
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

    checksum = compute_sha256(data)
    clean_name = sanitize_filename(filename)

    stored_file: StoredFile | None = None
    if (
        entity_type
        and entity_type.strip()
        and entity_type.strip() != "user_avatar"
        and effective_scope != "personal"
        and folder_id is None
        and deduplicate_module_checksum
    ):
        existing_stmt = (
            select(StoredFile)
            .where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.checksum_sha256 == checksum,
                StoredFile.scope != "personal",
            )
            .order_by(StoredFile.is_trashed.asc(), StoredFile.created_at.asc())
            .limit(1)
        )
        stored_file = (await session.execute(existing_stmt)).scalar_one_or_none()
        if stored_file is not None:
            root = get_local_storage_root()
            phys = (root / stored_file.storage_path).resolve()
            if phys.is_relative_to(root) and not phys.exists():
                save_bytes(stored_file.storage_path, data)
            if stored_file.storage_tier == "cloud_only":
                stored_file.storage_tier = "synced" if stored_file.cloud_synced_at else "local"
                stored_file.offloaded_at = None
            stored_file.last_accessed_at = _utcnow()
            if stored_file.is_trashed:
                stored_file.is_trashed = False
                stored_file.trashed_at = None
                stored_file.trashed_by_user_id = None
            if description and not stored_file.description:
                stored_file.description = description.strip()
            if not stored_file.entity_type:
                stored_file.entity_type = entity_type.strip()
            if not stored_file.entity_id and entity_id:
                stored_file.entity_id = entity_id.strip()
            if not stored_file.thumbnail_path and is_pdf_file(
                stored_file.filename, stored_file.content_type, data
            ):
                w, h, thumb_p, extra_pdf_meta = await asyncio.to_thread(
                    process_file_thumbnail_and_metadata,
                    data=data,
                    content_type=stored_file.content_type or content_type or "application/pdf",
                    storage_path=stored_file.storage_path,
                    filename=stored_file.filename,
                    file_code=format_file_code(stored_file),
                )
                if thumb_p:
                    stored_file.thumbnail_path = thumb_p
                if w and h and not stored_file.width:
                    stored_file.width = w
                    stored_file.height = h
                if extra_pdf_meta:
                    merged_meta = dict(stored_file.metadata_json or {})
                    merged_meta.update(extra_pdf_meta)
                    stored_file.metadata_json = merged_meta
            stored_file.updated_at = _utcnow()
            session.add(stored_file)
            await session.flush()

    if stored_file is None:
        now_utc = _utcnow()
        file_id = uuid.uuid4()
        file_code = await generate_unique_file_code(session, workspace_id=workspace_id, file_id=file_id)
        ws_segment = await _resolve_workspace_storage_segment(session, workspace_id)
        storage_path = build_canonical_storage_path(ws_segment, file_code, clean_name, ref_dt=now_utc)

        save_bytes(storage_path, data)
        width, height, thumb_path, extra_meta = await asyncio.to_thread(
            process_file_thumbnail_and_metadata,
            data=data,
            content_type=content_type or "application/octet-stream",
            storage_path=storage_path,
            filename=clean_name,
            file_code=file_code,
        )
        merged_file_meta = dict(metadata_json or {})
        merged_file_meta.update(extra_meta)
        should_pin = (entity_type or "").strip().lower() in ("tenant_branding", "user_avatar")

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
            metadata_json=merged_file_meta,
            checksum_sha256=checksum,
            thumbnail_path=thumb_path,
            width=width,
            height=height,
            storage_tier="local",
            last_accessed_at=now_utc,
            pin_local=should_pin,
            is_trashed=False,
        )
        session.add(stored_file)
        await session.flush()

    if entity_type and entity_type.strip() and entity_type.strip() != "user_avatar":
        mod_k, cg, ctx_lbl, route = infer_default_context_group_and_route(
            entity_type,
            entity_id,
            category,
            metadata_json,
        )
        await ensure_file_module_link(
            session=session,
            workspace_id=workspace_id,
            file_id=stored_file.id,
            module_key=mod_k,
            context_group=cg,
            context_id=(entity_id or "").strip(),
            context_label=ctx_lbl,
            target_route=route,
            caption=description,
        )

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
    storage_path = f"avatars/{user.id.hex[:8]}/{file_id.hex[:8]}_{clean_name}"

    save_bytes(storage_path, data)
    checksum = compute_sha256(data)
    width, height, thumb_path = await asyncio.to_thread(
        process_image_and_thumbnail,
        data=data,
        content_type=content_type or "image/png",
        storage_path=storage_path,
        file_code=file_code,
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
        storage_tier="local",
        last_accessed_at=_utcnow(),
        pin_local=True,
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
            ),
            selectinload(StoredFile.module_links),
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

    # Fallback determinístico pelos primeiros caracteres do UUID apenas para registros sem code gravado
    if len(short_hex) >= 4:
        all_res = await session.execute(
            select(StoredFile)
            .where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.code.is_(None),
            )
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
    viewer_user_id: uuid.UUID | None = None,
) -> Any:
    stmt = stmt.where(StoredFile.workspace_id == workspace_id)
    if not include_trashed:
        stmt = stmt.where(StoredFile.is_trashed.is_(False))
    if viewer_user_id is not None:
        stmt = stmt.where(
            or_(
                StoredFile.scope.is_(None),
                StoredFile.scope != "personal",
                StoredFile.uploaded_by_user_id == viewer_user_id,
            )
        )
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
    if entity_type or entity_id:
        norm_mod = normalize_module_key(entity_type) if entity_type else None
        mod_subq = select(StorageFileModuleLink.file_id).where(
            StorageFileModuleLink.workspace_id == workspace_id
        )
        if norm_mod:
            mod_subq = mod_subq.where(StorageFileModuleLink.module_key == norm_mod)
        if entity_id:
            mod_subq = mod_subq.where(StorageFileModuleLink.context_id == entity_id)

        legacy_conds = []
        if entity_type:
            legacy_conds.append(StoredFile.entity_type == entity_type)
        if entity_id:
            legacy_conds.append(StoredFile.entity_id == entity_id)

        from sqlalchemy import and_

        stmt = stmt.where(
            or_(
                and_(*legacy_conds),
                StoredFile.id.in_(mod_subq),
            )
        )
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
    viewer_user_id: uuid.UUID | None = None,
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
        viewer_user_id=viewer_user_id,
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
    viewer_user_id: uuid.UUID | None = None,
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
        viewer_user_id=viewer_user_id,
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
    user: User | None = None,
    membership: WorkspaceMember | None = None,
) -> StoredFile:
    """Substitui de forma atômica o conteúdo binário de um arquivo (ex: após Crop ou Rotação de imagem)."""
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {settings.MAX_UPLOAD_SIZE_MB}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    stmt = (
        select(StoredFile)
        .options(selectinload(StoredFile.module_links))
        .where(
            StoredFile.id == file_id,
            StoredFile.workspace_id == workspace_id,
        )
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    assert_can_purge_protected_vault_file(file, user, membership)

    old_checksum = file.checksum_sha256
    if file.thumbnail_path:
        delete_bytes(file.thumbnail_path)

    effective_content_type = content_type or file.content_type
    if filename:
        file.filename = sanitize_filename(filename)

    save_bytes(file.storage_path, data)
    checksum = compute_sha256(data)
    width, height, thumb_path, extra_meta = await asyncio.to_thread(
        process_file_thumbnail_and_metadata,
        data=data,
        content_type=effective_content_type,
        storage_path=file.storage_path,
        filename=file.filename,
        file_code=format_file_code(file),
    )

    file.content_type = effective_content_type
    file.file_size_bytes = len(data)
    file.checksum_sha256 = checksum
    file.thumbnail_path = thumb_path
    file.width = width
    file.height = height
    file.storage_tier = "synced" if file.cloud_synced_at else "local"
    file.offloaded_at = None
    file.last_accessed_at = _utcnow()
    next_meta = dict(file.metadata_json or {})
    if "page_count" in extra_meta:
        next_meta["page_count"] = extra_meta["page_count"]
    else:
        next_meta.pop("page_count", None)
    file.metadata_json = next_meta

    session.add(file)

    # Se houver outros registros no mesmo workspace com o mesmo hash/nome cujo arquivo físico esteja ausente no disco, restaura-os também
    siblings_stmt = select(StoredFile).where(
        StoredFile.workspace_id == workspace_id,
        StoredFile.id != file.id,
        or_(
            StoredFile.checksum_sha256.in_([c for c in (old_checksum, checksum) if c]),
            StoredFile.filename == file.filename,
        ),
    )
    siblings_res = await session.execute(siblings_stmt)
    storage_root = get_local_storage_root()
    for sibling in siblings_res.scalars().all():
        sibling_target = (storage_root / sibling.storage_path).resolve()
        if sibling_target.is_relative_to(storage_root) and not sibling_target.exists():
            save_bytes(sibling.storage_path, data)
            sibling.file_size_bytes = len(data)
            sibling.checksum_sha256 = checksum
            session.add(sibling)

    await session.commit()
    return await get_stored_file(session, file.id)


async def delete_workspace_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    user: User | None = None,
    membership: WorkspaceMember | None = None,
    force_purge: bool = False,
) -> StoredFile:
    """Remove a cópia local e o registro no banco de dados (respeitando proteção por vínculos ativos e nunca apagando no Google Drive)."""
    stmt = (
        select(StoredFile)
        .options(selectinload(StoredFile.module_links))
        .where(
            StoredFile.id == file_id,
            StoredFile.workspace_id == workspace_id,
        )
    )
    res = await session.execute(stmt)
    file = res.scalar_one_or_none()
    if not file:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")

    assert_can_delete_file_with_links(file, user, membership, force_purge=force_purge)

    delete_bytes(file.storage_path)
    if file.thumbnail_path:
        delete_bytes(file.thumbnail_path)
    await session.delete(file)
    await session.commit()
    return file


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

    from src.slices.storage.cloud_tier import ensure_file_local_hydrated

    await ensure_file_local_hydrated(session, orig, touch_access=True)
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
        deduplicate_module_checksum=False,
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
        fi_stmt = (
            select(StoredFile)
            .options(selectinload(StoredFile.module_links))
            .where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.id.in_(req.file_ids),
            )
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
                assert_can_delete_file_with_links(
                    fi,
                    user,
                    membership,
                    force_purge=bool(getattr(req, "force_purge", False)),
                )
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
    force_purge_vault: bool = False,
) -> StorageBatchActionResponse:
    """Esvazia os itens na lixeira do workspace preservando itens do Acervo Protegido salvo expurgo explícito do Owner."""
    role = membership.role if membership else WorkspaceRole.VIEWER
    if role == WorkspaceRole.VIEWER and not user.is_superuser:
        raise ForbiddenException(message="Sem permissão para esvaziar a lixeira.")

    is_owner = role == WorkspaceRole.OWNER or bool(user.is_superuser)
    fi_stmt = (
        select(StoredFile)
        .options(selectinload(StoredFile.module_links))
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(True),
        )
    )
    if role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN) and not user.is_superuser:
        fi_stmt = fi_stmt.where(StoredFile.uploaded_by_user_id == user.id)

    fi_res = await session.execute(fi_stmt)
    trashed_files = list(fi_res.scalars().all())
    purged_files = 0
    for fi in trashed_files:
        if is_protected_vault_file(fi) and not (is_owner and force_purge_vault):
            # Restaura automaticamente do lixo para evitar destruição acidental de acervo do WhatsApp/Módulos
            fi.is_trashed = False
            fi.trashed_at = None
            fi.trashed_by_user_id = None
            session.add(fi)
            continue
        delete_bytes(fi.storage_path)
        if fi.thumbnail_path:
            delete_bytes(fi.thumbnail_path)
        await session.delete(fi)
        purged_files += 1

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
        affected_files=purged_files,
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
            target_fi = files_by_id.get(fid)
            if target_fi:
                from src.slices.storage.cloud_tier import ensure_file_local_hydrated

                try:
                    await ensure_file_local_hydrated(session, target_fi, touch_access=True)
                except Exception:
                    pass
                _add_file_to_zip(zf, target_fi, "")
        for fl_id in folder_ids:
            target_fl = folders_by_id.get(fl_id)
            if target_fl:
                _add_folder_recursive(zf, target_fl, "")

    return buf.getvalue()
