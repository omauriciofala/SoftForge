"""ADR-0022: miniatura garantida antes da retirada, lote de miniaturas e leitores que trazem o original do Drive."""

from __future__ import annotations

import base64
import io
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.storage.cloud_tier import (
    OFFLOAD_THUMBNAIL_ERROR,
    backfill_missing_thumbnails,
    offload_inactive_workspace_files,
    set_cloud_tier_driver_for_tests,
)
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StoredFile
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.storage.tests.test_storage_cloud_vault import FakeCloudTierDriver
from src.slices.whatsapp.service import _resolve_outbound_stored_file
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 40, 40)).save(buf, format="JPEG")
    return buf.getvalue()


async def _workspace(db_session: AsyncSession) -> uuid.UUID:
    user = User(
        id=uuid.uuid4(),
        email=f"tier-{uuid.uuid4().hex[:6]}@redepronta.com",
        hashed_password=get_password_hash("Tier!1234"),
        full_name="ADMIN TIER",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    ws = Workspace(id=uuid.uuid4(), name="Rede Pronta", slug=f"tier-{uuid.uuid4().hex[:4]}", owner_id=user.id)
    db_session.add(ws)
    await db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=WorkspaceRole.OWNER))
    await db_session.flush()
    return ws.id


async def _synced_antigo(
    db_session: AsyncSession, driver: FakeCloudTierDriver, ws_id: uuid.UUID, nome: str, ct: str, data: bytes
) -> StoredFile:
    """Arquivo confirmado no Drive, sem miniatura no disco e sem uso há 75 dias."""
    root = get_local_storage_root()
    sf = await ingest_or_link_module_file(
        session=db_session,
        workspace_id=ws_id,
        filename=nome,
        content_type=ct,
        data=data,
        module_key="tickets",
        context_group="obras",
        context_id="teste",
        commit=False,
    )
    if sf.thumbnail_path:
        (root / sf.thumbnail_path).unlink(missing_ok=True)
    sf.thumbnail_path = None
    driver.remote_files[sf.storage_path] = data
    sf.storage_tier = "synced"
    sf.cloud_remote_path = sf.storage_path
    sf.last_accessed_at = datetime.now(UTC) - timedelta(days=75)
    db_session.add(sf)
    await db_session.commit()
    return sf


@pytest.mark.asyncio
async def test_retirada_gera_miniatura_e_segura_imagem_sem_miniatura(
    db_session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    root = get_local_storage_root()
    driver = FakeCloudTierDriver(root)
    set_cloud_tier_driver_for_tests(driver)
    try:
        ws_id = await _workspace(db_session)
        foto = await _synced_antigo(db_session, driver, ws_id, "foto.jpg", "image/jpeg", _jpeg())
        quebrada = await _synced_antigo(db_session, driver, ws_id, "quebrada.jpg", "image/jpeg", b"nao-e-imagem" * 40)
        texto = await _synced_antigo(db_session, driver, ws_id, "nota.txt", "text/plain", b"texto simples")

        # Lote: só relata sem --apply; com --apply gera a miniatura da foto e registra a quebrada
        rel = await backfill_missing_thumbnails(db_session, workspace_id=ws_id)
        assert rel["missing"] == 2 and rel["generated"] == 0
        assert foto.thumbnail_path is None

        res = await offload_inactive_workspace_files(db_session, ws_id, driver=driver)
        assert res.succeeded == 2 and res.skipped == 1
        for sf in (foto, quebrada, texto):
            await db_session.refresh(sf)
        # Foto: miniatura gerada antes de apagar o original
        assert foto.storage_tier == "cloud_only"
        assert foto.thumbnail_path and (root / foto.thumbnail_path).is_file()
        assert not (root / foto.storage_path).exists()
        # Imagem sem miniatura possível fica local, com aviso, e sai da fila
        assert quebrada.storage_tier == "synced"
        assert quebrada.cloud_sync_error == OFFLOAD_THUMBNAIL_ERROR
        assert (root / quebrada.storage_path).is_file()
        # Formato sem miniatura sai normalmente
        assert texto.storage_tier == "cloud_only"

        de_novo = await offload_inactive_workspace_files(db_session, ws_id, driver=driver)
        assert de_novo.processed == 0

        # Enviar pelo WhatsApp um ARQ só no Drive traz o original de volta e renova o prazo
        _fid, b64, _mime, _nome = await _resolve_outbound_stored_file(db_session, ws_id, foto.id, None, None, None)
        assert b64 and base64.b64decode(b64) == driver.remote_files[foto.storage_path]
        await db_session.refresh(foto)
        assert foto.storage_tier == "synced"
        acesso = (
            foto.last_accessed_at.replace(tzinfo=UTC) if foto.last_accessed_at.tzinfo is None else foto.last_accessed_at
        )
        assert datetime.now(UTC) - acesso < timedelta(minutes=5)
    finally:
        set_cloud_tier_driver_for_tests(None)


@pytest.mark.asyncio
async def test_lote_de_miniaturas_aplica(
    db_session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    root = get_local_storage_root()
    driver = FakeCloudTierDriver(root)
    ws_id = await _workspace(db_session)
    foto = await _synced_antigo(db_session, driver, ws_id, "foto.jpg", "image/jpeg", _jpeg())
    await _synced_antigo(db_session, driver, ws_id, "quebrada.jpg", "image/jpeg", b"nao-e-imagem" * 40)

    rel = await backfill_missing_thumbnails(db_session, workspace_id=ws_id, apply=True)
    assert rel["missing"] == 2 and rel["generated"] == 1 and rel["failed"] == 1
    await db_session.refresh(foto)
    assert foto.thumbnail_path and (root / foto.thumbnail_path).is_file()
    assert (await backfill_missing_thumbnails(db_session, workspace_id=ws_id))["missing"] == 1
