"""Originais de evidências do RDO no tiering Google Drive (`ADR-0022`).

Ler o original (abrir, PDF, Excel) é uso: traz do Drive o que estiver `cloud_only` e renova `last_accessed_at`.
A miniatura nunca passa por aqui.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.storage.cloud_tier import ensure_file_local_hydrated
from src.slices.storage.models import StoredFile

logger = logging.getLogger(__name__)


async def hidratar_originais_evidencias(session: AsyncSession, stored_file_ids: Iterable[uuid.UUID | None]) -> None:
    """Garante os originais no disco antes de um relatório; falha de um arquivo vira "Sem imagem", sem derrubar o lote."""
    ids = {i for i in stored_file_ids if i is not None}
    if not ids:
        return
    files = (await session.execute(select(StoredFile).where(StoredFile.id.in_(ids)))).scalars().all()
    for sf in files:
        try:
            await ensure_file_local_hydrated(session, sf, touch_access=True)
        except Exception as exc:
            logger.warning("Original %s indisponível para o relatório do RDO: %s", sf.id, str(exc)[:180])


async def carregar_tiers_evidencias(session: AsyncSession, evidencias: Iterable[Any]) -> dict[uuid.UUID, str]:
    """Estado no tiering (`storage_tier`) dos arquivos das evidências, numa consulta só, para o selo de nuvem."""
    ids = {fid for ev in evidencias if (fid := getattr(ev, "stored_file_id", None)) is not None}
    if not ids:
        return {}
    rows = await session.execute(select(StoredFile.id, StoredFile.storage_tier).where(StoredFile.id.in_(ids)))
    return {fid: str(tier or "local") for fid, tier in rows.all()}
