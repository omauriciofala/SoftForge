"""Conciliação do acervo do RDO antigo (`/var/repo/rdo.redepronta.com`) com o Hub Único (`stored_files`).

- Relatório (padrão): SHA-256 e MD5 de cada arquivo de `uploads/` e `whatsapp_hub/`, sem gravar nada.
- `ingest`: arquivos ausentes do Hub entram em `tickets/obras` (rota canônica do RDO), ligados à obra deduzida do caminho
  (`uploads/obras/<obra>/...` pelo nome, `whatsapp_hub/.../<grupo@g.us>/...` pelo grupo da obra), com a tag
  `historico` e sem criar evidência.
- `relink_md5`: evidências sem arquivo (`stored_file_id IS NULL`) cujo `hash_md5` bata com um arquivo antigo
  são religadas; as demais seguem sem vínculo, o que já marca "arquivo indisponível".

Nada é apagado aqui: a aposentadoria da pasta antiga é uma etapa separada, com aval explícito.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
import os
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_LEGACY_ROOT = Path("/var/repo/rdo.redepronta.com")
LEGACY_SUBDIRS = ("uploads", "whatsapp_hub")
LEGACY_MAX_INGEST_MB = 2048
_QUERY_CHUNK = 500
NO_OBRA_CONTEXT_ID = "sem_obra"
NO_OBRA_LABEL = "RDO — Histórico sem obra"
RDO_TARGET_ROUTE = "/tkt/obras"

STATUS_IN_HUB = "no_hub"
STATUS_ORPHAN = "orfao"
STATUS_TRASHED = "na_lixeira"


@dataclass
class LegacyEntry:
    path: Path
    rel: str
    size: int
    sha256: str
    md5: str
    obra_hint: str | None
    obra_id: uuid.UUID | None = None
    status: str = STATUS_ORPHAN


@dataclass
class LegacyReport:
    files_by_status: Counter[str] = field(default_factory=Counter)
    bytes_by_status: Counter[str] = field(default_factory=Counter)
    unreadable: int = 0
    ingested: int = 0
    ingested_without_obra: int = 0
    ingest_failed: int = 0
    evidences_without_file: int = 0
    evidences_matchable: int = 0
    evidences_relinked: int = 0
    unresolved_evidence_ids: list[str] = field(default_factory=list)
    orphan_paths: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "files_by_status": dict(self.files_by_status),
            "bytes_by_status": dict(self.bytes_by_status),
            "unreadable": self.unreadable,
            "ingested": self.ingested,
            "ingested_without_obra": self.ingested_without_obra,
            "ingest_failed": self.ingest_failed,
            "evidences_without_file": self.evidences_without_file,
            "evidences_matchable": self.evidences_matchable,
            "evidences_relinked": self.evidences_relinked,
            "evidences_unresolved": len(self.unresolved_evidence_ids),
        }


def get_legacy_root() -> Path:
    explicit = os.environ.get("RDO_LEGACY_MEDIA_ROOT", "").strip()
    return Path(explicit) if explicit else DEFAULT_LEGACY_ROOT


def _obra_hint_for(rel_parts: tuple[str, ...]) -> str | None:
    """Pasta da obra (`uploads/obras/<obra>/...`) ou JID do grupo (`whatsapp_hub/<inst>/<mes>/<jid>/...`)."""
    if len(rel_parts) >= 4 and rel_parts[0] == "uploads" and rel_parts[1] == "obras":
        return rel_parts[2]
    if rel_parts and rel_parts[0] == "whatsapp_hub":
        return next((p for p in rel_parts[1:-1] if p.endswith("@g.us")), None)
    return None


def _hash_file(path: Path) -> tuple[str, str]:
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            sha.update(chunk)
            md5.update(chunk)
    return sha.hexdigest(), md5.hexdigest()


def _scan_files(root: Path) -> tuple[list[LegacyEntry], int]:
    entries: list[LegacyEntry] = []
    unreadable = 0
    resolved_root = root.resolve()
    for sub in LEGACY_SUBDIRS:
        base = resolved_root / sub
        if not base.is_dir():
            continue
        for dirpath, _dirnames, filenames in os.walk(base):
            for name in sorted(filenames):
                if name.startswith("."):
                    continue
                fpath = Path(dirpath) / name
                try:
                    if fpath.is_symlink() or not fpath.is_file():
                        continue
                    size = fpath.stat().st_size
                    if size == 0:
                        continue
                    sha, md5 = _hash_file(fpath)
                except OSError as exc:
                    unreadable += 1
                    logger.warning(f"[RdoLegacy] Falha ao ler {fpath}: {exc}")
                    continue
                rel_parts = fpath.relative_to(resolved_root).parts
                entries.append(
                    LegacyEntry(
                        path=fpath,
                        rel="/".join(rel_parts),
                        size=size,
                        sha256=sha,
                        md5=md5,
                        obra_hint=_obra_hint_for(rel_parts),
                    )
                )
    return entries, unreadable


def _chunks(items: list[Any], size: int = _QUERY_CHUNK) -> list[list[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


async def _resolve_obras(
    session: AsyncSession, workspace_id: uuid.UUID, entries: list[LegacyEntry]
) -> dict[uuid.UUID, str]:
    """Liga cada arquivo à obra: pelo nome da pasta ou pelo grupo WhatsApp (só quando o grupo é de uma única obra)."""
    from src.slices.rdo.models import RdoObra, RdoPessoaObraGrupo

    obras = (await session.execute(select(RdoObra.id, RdoObra.nome).where(RdoObra.workspace_id == workspace_id))).all()
    by_name = {str(nome).strip().casefold(): oid for oid, nome in obras}
    names = {oid: str(nome) for oid, nome in obras}

    group_rows = (
        await session.execute(
            select(RdoPessoaObraGrupo.group_jid, RdoPessoaObraGrupo.obra_id).where(
                RdoPessoaObraGrupo.workspace_id == workspace_id
            )
        )
    ).all()
    obras_by_jid: dict[str, set[uuid.UUID]] = {}
    for jid, oid in group_rows:
        obras_by_jid.setdefault(str(jid).strip(), set()).add(oid)

    for entry in entries:
        hint = (entry.obra_hint or "").strip()
        if not hint:
            continue
        if hint.endswith("@g.us"):
            candidates = obras_by_jid.get(hint) or set()
            entry.obra_id = next(iter(candidates)) if len(candidates) == 1 else None
        else:
            entry.obra_id = by_name.get(hint.casefold())
    return names


async def _classify(session: AsyncSession, workspace_id: uuid.UUID, entries: list[LegacyEntry]) -> None:
    from src.slices.storage.models import StoredFile

    present: set[str] = set()
    trashed: set[str] = set()
    for chunk in _chunks(sorted({e.sha256 for e in entries})):
        rows = (
            await session.execute(
                select(StoredFile.checksum_sha256, StoredFile.is_trashed).where(
                    StoredFile.workspace_id == workspace_id,
                    StoredFile.scope != "personal",
                    StoredFile.checksum_sha256.in_(chunk),
                )
            )
        ).all()
        for sha, is_trashed in rows:
            if sha is None:
                continue
            (trashed if is_trashed else present).add(sha)
    for entry in entries:
        if entry.sha256 in present:
            entry.status = STATUS_IN_HUB
        elif entry.sha256 in trashed:
            entry.status = STATUS_TRASHED
        else:
            entry.status = STATUS_ORPHAN


async def _ingest(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    entry: LegacyEntry,
    *,
    context_id: str,
    context_label: str,
    target_route: str | None,
    external_ref: str,
) -> Any:
    from src.slices.storage.module_hub import ingest_or_link_module_file

    return await ingest_or_link_module_file(
        session=session,
        workspace_id=workspace_id,
        filename=entry.path.name,
        content_type=_guess_content_type(entry.path),
        data=b"",
        source_path=entry.path,
        max_size_mb=LEGACY_MAX_INGEST_MB,
        module_key="tickets",
        context_group="obras",
        context_id=context_id,
        context_label=context_label,
        target_route=target_route,
        external_ref=external_ref[:160],
        occurred_at=dt.datetime.fromtimestamp(entry.path.stat().st_mtime, tz=dt.UTC),
        tags=["rdo", "historico"],
        metadata_json={"rdo_legacy_path": entry.rel},
        commit=False,
    )


def _guess_content_type(path: Path) -> str:
    import mimetypes

    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


async def reconcile_rdo_legacy(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    root: Path | None = None,
    *,
    ingest: bool = False,
    relink_md5: bool = False,
    commit_every: int = 25,
) -> LegacyReport:
    """Concilia o acervo do RDO antigo com o Hub: relatório (padrão), ingestão de órfãos e religação por MD5."""
    from src.slices.rdo.models import RdoEvidencia

    report = LegacyReport()
    entries, report.unreadable = await asyncio.to_thread(_scan_files, root or get_legacy_root())
    obra_names = await _resolve_obras(session, workspace_id, entries)
    await _classify(session, workspace_id, entries)

    done_since_commit = 0

    async def _checkpoint() -> None:
        nonlocal done_since_commit
        done_since_commit += 1
        if done_since_commit >= commit_every:
            await session.commit()
            done_since_commit = 0

    if ingest:
        for entry in [e for e in entries if e.status == STATUS_ORPHAN]:
            try:
                async with session.begin_nested():
                    await _ingest(
                        session,
                        workspace_id,
                        entry,
                        context_id=str(entry.obra_id) if entry.obra_id else NO_OBRA_CONTEXT_ID,
                        context_label=obra_names.get(entry.obra_id, NO_OBRA_LABEL) if entry.obra_id else NO_OBRA_LABEL,
                        target_route=RDO_TARGET_ROUTE,
                        external_ref=f"legacy:{entry.rel}",
                    )
                report.ingested += 1
                report.ingested_without_obra += 0 if entry.obra_id else 1
                await _checkpoint()
            except Exception as exc:
                report.ingest_failed += 1
                logger.warning(f"[RdoLegacy] Falha ao ingerir {entry.rel}: {exc}")
        await session.commit()

    evidences = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.workspace_id == workspace_id,
                    RdoEvidencia.stored_file_id.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    report.evidences_without_file = len(evidences)
    by_md5: dict[str, LegacyEntry] = {}
    for entry in entries:
        by_md5.setdefault(entry.md5, entry)

    for ev in evidences:
        match = by_md5.get((ev.hash_md5 or "").strip().lower())
        report.evidences_matchable += 1 if match is not None else 0
        if match is None or not relink_md5:
            report.unresolved_evidence_ids.append(str(ev.id))
            continue
        try:
            async with session.begin_nested():
                stored = await _ingest(
                    session,
                    workspace_id,
                    match,
                    context_id=str(ev.obra_id),
                    context_label=obra_names.get(ev.obra_id, NO_OBRA_LABEL),
                    target_route=RDO_TARGET_ROUTE,
                    external_ref=str(ev.id),
                )
                ev.stored_file_id = stored.id
                ev.checksum_sha256 = stored.checksum_sha256
                session.add(ev)
            report.evidences_relinked += 1
            await _checkpoint()
        except Exception as exc:
            report.unresolved_evidence_ids.append(str(ev.id))
            logger.warning(f"[RdoLegacy] Falha ao religar evidência {ev.id}: {exc}")
    await session.commit()

    if ingest:
        await _classify(session, workspace_id, entries)
    for entry in entries:
        report.files_by_status[entry.status] += 1
        report.bytes_by_status[entry.status] += entry.size
        if entry.status != STATUS_IN_HUB:
            report.orphan_paths.append(entry.rel)
    return report
