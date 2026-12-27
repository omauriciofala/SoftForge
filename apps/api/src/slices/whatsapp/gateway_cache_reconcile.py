"""Conciliação do cache de mídias do gateway WhatsApp (`whatsapp/media/<instância>/`) com o Hub Único.

Regra central: nenhuma mídia sai do cache sem cópia confirmada. Um arquivo só é apagado quando existe um
`StoredFile` não pessoal, fora da lixeira, com o mesmo SHA-256, binário verificado (no disco local ou no Drive)
e vínculo `conversa` cujo `external_ref` é o nome do arquivo sem extensão, o que mantém as URLs legadas
`/api/v1/whatsapp/media/{instancia}/{arquivo}` resolvíveis pelo acervo.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
import os
import time
import urllib.parse
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings

logger = logging.getLogger(__name__)

SKIPPED_CACHE_DIRS = frozenset({"avatars"})
_QUERY_CHUNK = 500
# Limite da ingestão do cache (lida do disco em blocos): acima dos 100 MB do upload comum
GATEWAY_CACHE_MAX_INGEST_MB = 2048

STATUS_IN_ARCHIVE = "no_acervo"
STATUS_NEEDS_LINK = "sem_vinculo"
STATUS_MISSING = "ausente"
STATUS_TRASHED = "na_lixeira"
STATUS_UNMAPPED = "sem_instancia"


@dataclass
class CacheEntry:
    path: Path
    instance_dir: str
    workspace_id: uuid.UUID | None
    instance_name: str
    size: int
    sha256: str
    status: str = STATUS_MISSING


@dataclass
class ReconcileReport:
    files_by_status: Counter[str] = field(default_factory=Counter)
    bytes_by_status: Counter[str] = field(default_factory=Counter)
    ingested: int = 0
    linked: int = 0
    ingest_failed: int = 0
    deleted: int = 0
    deleted_bytes: int = 0
    delete_failed: int = 0
    first_delete_error: str | None = None
    kept_paths: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "files_by_status": dict(self.files_by_status),
            "bytes_by_status": dict(self.bytes_by_status),
            "ingested": self.ingested,
            "linked": self.linked,
            "ingest_failed": self.ingest_failed,
            "deleted": self.deleted,
            "deleted_bytes": self.deleted_bytes,
            "delete_failed": self.delete_failed,
            "first_delete_error": self.first_delete_error,
            "kept": len(self.kept_paths),
        }


def get_candidate_gateway_cache_roots() -> list[Path]:
    """Diretórios candidatos do cache do gateway (`/var/repo/<dominio>/whatsapp/media`), isolados por ambiente."""
    explicit = os.environ.get("WHATSAPP_GATEWAY_CACHE_DIR", "").strip()
    if explicit:
        return [Path(explicit)]
    if os.environ.get("TESTING") == "1":
        return []

    roots: list[Path] = []
    host_storage_path = str(getattr(settings, "STORAGE_HOST_PATH", "") or "").strip()
    repo_root = Path(settings.REPO_ROOT)
    if host_storage_path.startswith(f"{repo_root}/"):
        repo_domain_dir = Path(host_storage_path.rstrip("/")).parent
        if repo_domain_dir != repo_root:
            roots.append(repo_domain_dir / "whatsapp" / "media")

    host = (urllib.parse.urlparse(settings.FRONTEND_URL or "").hostname or "").strip().lower()
    if host and host not in ("localhost", "127.0.0.1", "0.0.0.0"):
        cand = repo_root / host / "whatsapp" / "media"
        if cand not in roots:
            roots.append(cand)
    return roots


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def external_ref_for(path: Path) -> str:
    """Referência gravada no vínculo `conversa` (mesma normalização de `ensure_file_module_link`)."""
    return path.stem.strip()[:160]


def _media_type_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".webp":
        return "sticker"
    if ext in (".jpg", ".jpeg", ".png", ".gif"):
        return "image"
    if ext in (".ogg", ".opus", ".mp3", ".m4a", ".wav"):
        return "audio"
    if ext in (".mp4", ".mov", ".webm", ".3gp"):
        return "video"
    return "document"


def _chunks(items: list[Any], size: int = _QUERY_CHUNK) -> list[list[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _scan_files(roots: list[Path], inst_map: dict[str, tuple[uuid.UUID, str]], min_age_s: float) -> list[CacheEntry]:
    cutoff = time.time() - min_age_s
    entries: list[CacheEntry] = []
    for root in roots:
        if not root.is_dir():
            continue
        resolved_root = root.resolve()
        for inst_dir in sorted(root.iterdir()):
            if not inst_dir.is_dir() or inst_dir.name.startswith(".") or inst_dir.name in SKIPPED_CACHE_DIRS:
                continue
            ws_id, inst_name = inst_map.get(inst_dir.name, (None, "WhatsApp"))
            for fpath in sorted(inst_dir.iterdir()):
                try:
                    resolved = fpath.resolve()
                    if (
                        not resolved.is_relative_to(resolved_root)
                        or not resolved.is_file()
                        or resolved.name.startswith(".")
                    ):
                        continue
                    stat = resolved.stat()
                    if stat.st_size == 0 or stat.st_mtime > cutoff:
                        continue
                    sha = _sha256_file(resolved)
                except OSError as exc:
                    logger.warning(f"[GatewayCache] Falha ao ler {fpath}: {exc}")
                    continue
                entries.append(
                    CacheEntry(
                        path=resolved,
                        instance_dir=inst_dir.name,
                        workspace_id=ws_id,
                        instance_name=inst_name,
                        size=stat.st_size,
                        sha256=sha,
                        status=STATUS_MISSING if ws_id else STATUS_UNMAPPED,
                    )
                )
    return entries


async def scan_gateway_cache(session: AsyncSession, roots: list[Path], min_age_days: float = 0) -> list[CacheEntry]:
    """Lista os arquivos do cache por instância, com SHA-256 (em thread), ignorando os mais novos que `min_age_days`."""
    from src.slices.whatsapp.models import WhatsAppInstance

    inst_rows = (
        await session.execute(select(WhatsAppInstance.id, WhatsAppInstance.workspace_id, WhatsAppInstance.name))
    ).all()
    inst_map = {str(iid): (ws_id, name or "WhatsApp") for iid, ws_id, name in inst_rows}
    return await asyncio.to_thread(_scan_files, roots, inst_map, min_age_days * 86400)


def _binary_confirmed(root: Path, storage_path: str, size: int, tier: str | None, cloud_size: int | None) -> bool:
    if tier in ("synced", "cloud_only") and cloud_size is not None and int(cloud_size) == int(size):
        return True
    try:
        target = (root / storage_path).resolve()
        return target.is_relative_to(root) and target.is_file() and target.stat().st_size == int(size)
    except OSError:
        return False


async def classify_entries(session: AsyncSession, entries: list[CacheEntry]) -> None:
    """Define o status de cada arquivo do cache conforme o acervo atual (sem gravar nada)."""
    from src.slices.storage.core_io import get_local_storage_root
    from src.slices.storage.models import StorageFileModuleLink, StoredFile

    storage_root = get_local_storage_root()
    by_ws: dict[uuid.UUID, list[CacheEntry]] = {}
    for entry in entries:
        if entry.workspace_id is not None:
            by_ws.setdefault(entry.workspace_id, []).append(entry)

    for ws_id, ws_entries in by_ws.items():
        confirmed: dict[str, set[uuid.UUID]] = {}
        trashed: set[str] = set()
        for chunk in _chunks(sorted({e.sha256 for e in ws_entries})):
            rows = (
                await session.execute(
                    select(
                        StoredFile.id,
                        StoredFile.checksum_sha256,
                        StoredFile.storage_path,
                        StoredFile.file_size_bytes,
                        StoredFile.storage_tier,
                        StoredFile.cloud_verified_size,
                        StoredFile.is_trashed,
                    ).where(
                        StoredFile.workspace_id == ws_id,
                        StoredFile.scope != "personal",
                        StoredFile.checksum_sha256.in_(chunk),
                    )
                )
            ).all()
            for fid, sha, spath, size, tier, cloud_size, is_trashed in rows:
                if sha is None:
                    continue
                if is_trashed:
                    trashed.add(sha)
                elif _binary_confirmed(storage_root, spath, size, tier, cloud_size):
                    confirmed.setdefault(sha, set()).add(fid)

        links: set[tuple[uuid.UUID, str]] = set()
        for chunk in _chunks(sorted({external_ref_for(e.path) for e in ws_entries})):
            link_rows = (
                await session.execute(
                    select(StorageFileModuleLink.file_id, StorageFileModuleLink.external_ref).where(
                        StorageFileModuleLink.workspace_id == ws_id,
                        StorageFileModuleLink.module_key == "conversa",
                        StorageFileModuleLink.external_ref.in_(chunk),
                    )
                )
            ).all()
            links.update((fid, ref) for fid, ref in link_rows if ref)

        for entry in ws_entries:
            file_ids = confirmed.get(entry.sha256)
            if file_ids:
                linked = any((fid, external_ref_for(entry.path)) in links for fid in file_ids)
                entry.status = STATUS_IN_ARCHIVE if linked else STATUS_NEEDS_LINK
            elif entry.sha256 in trashed:
                entry.status = STATUS_TRASHED
            else:
                entry.status = STATUS_MISSING


async def _ingest_entry(session: AsyncSession, entry: CacheEntry) -> None:
    from src.slices.storage.module_hub import ingest_or_link_module_file
    from src.slices.whatsapp.media_storage_bridge import guess_media_mime

    assert entry.workspace_id is not None
    mtype = _media_type_for(entry.path)
    await ingest_or_link_module_file(
        session=session,
        workspace_id=entry.workspace_id,
        filename=entry.path.name,
        content_type=guess_media_mime(entry.path.name, None, mtype),
        data=b"",
        source_path=entry.path,
        max_size_mb=GATEWAY_CACHE_MAX_INGEST_MB,
        module_key="conversa",
        context_group="direct",
        context_id=f"inst_{entry.instance_dir[:8]}",
        context_label=f"Histórico {entry.instance_name}",
        target_route="/crm/inbox",
        external_ref=external_ref_for(entry.path),
        occurred_at=dt.datetime.fromtimestamp(entry.path.stat().st_mtime, tz=dt.UTC),
        tags=["whatsapp", "conversa", "historico"] + (["sticker"] if mtype == "sticker" else []),
        metadata_json={
            "gateway_filename": entry.path.name,
            "gateway_filenames": [entry.path.name],
            "whatsapp_instance_id": entry.instance_dir,
            "media_type": mtype,
        },
        commit=False,
    )


async def reconcile_gateway_cache(
    session: AsyncSession,
    roots: list[Path] | None = None,
    *,
    ingest: bool = False,
    cleanup: bool = False,
    commit_every: int = 25,
    min_age_days: float = 0,
) -> ReconcileReport:
    """Concilia o cache do gateway com o acervo: relatório (padrão), ingestão (`ingest`) e limpeza segura (`cleanup`)."""
    report = ReconcileReport()
    entries = await scan_gateway_cache(
        session, roots if roots is not None else get_candidate_gateway_cache_roots(), min_age_days
    )
    await classify_entries(session, entries)

    if ingest:
        pending = [e for e in entries if e.status in (STATUS_MISSING, STATUS_NEEDS_LINK)]
        done_since_commit = 0
        for entry in pending:
            try:
                async with session.begin_nested():
                    await _ingest_entry(session, entry)
                if entry.status == STATUS_MISSING:
                    report.ingested += 1
                else:
                    report.linked += 1
                done_since_commit += 1
                if done_since_commit >= commit_every:
                    await session.commit()
                    done_since_commit = 0
            except Exception as exc:
                report.ingest_failed += 1
                logger.warning(f"[GatewayCache] Falha ao ingerir {entry.path.name}: {exc}")
        await session.commit()
        # Reavalia a partir do banco: só o que foi de fato gravado conta como confirmado.
        await classify_entries(session, entries)

    for entry in entries:
        report.files_by_status[entry.status] += 1
        report.bytes_by_status[entry.status] += entry.size
        if entry.status != STATUS_IN_ARCHIVE:
            report.kept_paths.append(str(entry.path))
            continue
        if not cleanup:
            continue
        try:
            if entry.path.is_file() and entry.path.stat().st_size == entry.size:
                entry.path.unlink()
                report.deleted += 1
                report.deleted_bytes += entry.size
        except OSError as exc:
            report.delete_failed += 1
            report.first_delete_error = report.first_delete_error or f"{entry.path.name}: {exc}"
            report.kept_paths.append(str(entry.path))
            logger.warning(f"[GatewayCache] Falha ao remover {entry.path}: {exc}")
    return report
