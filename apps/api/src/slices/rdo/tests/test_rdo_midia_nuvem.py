"""ADR-0022 no RDO: miniatura sempre local e sem renovar prazo; original, PDF e Excel trazem do Drive e renovam."""

from __future__ import annotations

import datetime
import hashlib
import io
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.rdo.calc_service import evidencia_media_urls
from src.slices.rdo.deps import RdoActorContext
from src.slices.rdo.diario_service import get_diario
from src.slices.rdo.fotos_service import obter_midia_evidencia
from src.slices.rdo.midia_nuvem import carregar_tiers_evidencias
from src.slices.rdo.models import RdoEvidencia, RdoObra
from src.slices.rdo.pdf_exporter import gerar_pdf_relatorio_fotografico
from src.slices.storage.cloud_tier import set_cloud_tier_driver_for_tests
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.storage.tests.test_storage_cloud_vault import FakeCloudTierDriver
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole

ANTIGO = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), (30, 90, 160)).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_rdo_cloud_only_miniatura_local_e_original_reidratado(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    root = get_local_storage_root()
    driver = FakeCloudTierDriver(root)
    set_cloud_tier_driver_for_tests(driver)
    try:
        user = User(
            id=uuid.uuid4(),
            email=f"rdo-nuvem-{uuid.uuid4().hex[:6]}@redepronta.com",
            hashed_password=get_password_hash("Nuvem!123"),
            full_name="ADMIN NUVEM",
            is_active=True,
        )
        db_session.add(user)
        await db_session.flush()
        ws = Workspace(id=uuid.uuid4(), name="Rede Pronta", slug=f"rdp-{uuid.uuid4().hex[:4]}", owner_id=user.id)
        db_session.add(ws)
        await db_session.flush()
        member = WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=WorkspaceRole.OWNER)
        obra = RdoObra(workspace_id=ws.id, nome="(BNDES) Obra Nuvem", ativa=True)
        db_session.add_all([member, obra])
        await db_session.flush()

        raw = _jpeg()
        stored = await ingest_or_link_module_file(
            session=db_session,
            workspace_id=ws.id,
            filename="foto.jpg",
            content_type="image/jpeg",
            data=raw,
            module_key="tickets",
            context_group="obras",
            context_id=str(obra.id),
            commit=False,
        )
        assert stored.thumbnail_path, "ingestão de imagem gera miniatura"
        ev = RdoEvidencia(
            workspace_id=ws.id,
            obra_id=obra.id,
            stored_file_id=stored.id,
            arquivo_nome="foto.jpg",
            arquivo_path_legado=stored.storage_path,
            hash_md5=hashlib.md5(raw).hexdigest(),
            data_msg="2026-10-06",
            hora_msg="10:00",
        )
        db_session.add(ev)

        async def _mandar_para_nuvem() -> None:
            # Estado pós-offload: original só no Drive, miniatura local, último acesso antigo
            driver.remote_files[stored.storage_path] = raw
            (root / stored.storage_path).unlink(missing_ok=True)
            stored.storage_tier = "cloud_only"
            stored.cloud_remote_path = stored.storage_path
            stored.last_accessed_at = ANTIGO
            db_session.add(stored)
            await db_session.commit()

        await _mandar_para_nuvem()
        ctx = RdoActorContext(workspace=ws, user=user, member=member, person=None, profile=None, perfil="admin")

        # 1. Miniatura: servida do disco, sem baixar do Drive e sem renovar o prazo
        res_t = await obter_midia_evidencia(db_session, ctx, ev.id, thumb=True)
        assert res_t["content"] and res_t["media_type"] in ("image/webp", "image/jpeg")
        assert driver.download_calls == []
        await db_session.refresh(stored)
        assert stored.storage_tier == "cloud_only"
        assert stored.last_accessed_at.replace(tzinfo=datetime.UTC) == ANTIGO

        # Selo de nuvem: o payload da evidência informa que o original está só no Drive
        tiers = await carregar_tiers_evidencias(db_session, [ev])
        assert evidencia_media_urls(ev, tiers)["storage_tier"] == "cloud_only"
        # Diário (seções Lançamento e Fusão): miniatura pela rota da evidência e selo de nuvem
        diario = await get_diario(db_session, ws.id, obra.id, "2026-10-06")
        ev_dia = next(e for e in diario.evidencias_lancamento + diario.evidencias_fusao if e.id == ev.id)
        assert ev_dia.thumb_url == f"/api/v1/rdo/evidencias/{ev.id}/media?thumb=1"
        assert ev_dia.media_url == f"/api/v1/rdo/evidencias/{ev.id}/media"
        assert ev_dia.storage_tier == "cloud_only"

        # 2. Original: traz do Drive e renova a contagem
        res_o = await obter_midia_evidencia(db_session, ctx, ev.id, thumb=False)
        assert res_o["content"] == raw
        assert driver.download_calls == [stored.storage_path]
        await db_session.refresh(stored)
        assert stored.storage_tier == "synced"
        assert stored.last_accessed_at.replace(tzinfo=datetime.UTC) > ANTIGO

        # 3. PDF fotográfico: traz o original do Drive antes de montar
        await _mandar_para_nuvem()
        pdf, _nome = await gerar_pdf_relatorio_fotografico(
            db_session, ws.id, obra.id, modo_periodo="intervalo", data_inicio="2026-10-01", data_fim="2026-10-31"
        )
        assert pdf.startswith(b"%PDF-")
        assert len(driver.download_calls) == 2
        assert (root / stored.storage_path).read_bytes() == raw
    finally:
        set_cloud_tier_driver_for_tests(None)
