"""Evidência sem arquivo no Hub ("arquivo indisponível"): URLs nulas e fora dos PDFs, sem erro."""

from __future__ import annotations

import hashlib
import io
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import NotFoundException
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.rdo.fotos_service import serialize_evidencia_item
from src.slices.rdo.models import RdoEvidencia, RdoObra
from src.slices.rdo.pdf_exporter import gerar_pdf_relatorio_fotografico
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (30, 90, 160)).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_evidencia_sem_arquivo_fica_indisponivel_e_fora_do_pdf(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    user = User(
        id=uuid.uuid4(),
        email=f"rdo-ind-{uuid.uuid4().hex[:6]}@redepronta.com",
        hashed_password=get_password_hash("Indisp!123"),
        full_name="ADMIN INDISPONIVEL",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    ws = Workspace(id=uuid.uuid4(), name="Rede Pronta", slug=f"rdp-{uuid.uuid4().hex[:4]}", owner_id=user.id)
    db_session.add(ws)
    await db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=WorkspaceRole.OWNER))
    obra = RdoObra(workspace_id=ws.id, nome="(BNDES) Teste Indisponível", ativa=True)
    db_session.add(obra)
    await db_session.flush()

    raw = _jpeg()
    stored = await ingest_or_link_module_file(
        session=db_session,
        workspace_id=ws.id,
        filename="ok.jpg",
        content_type="image/jpeg",
        data=raw,
        module_key="tickets",
        context_group="obras",
        context_id=str(obra.id),
        commit=False,
    )
    com_arquivo = RdoEvidencia(
        workspace_id=ws.id,
        obra_id=obra.id,
        stored_file_id=stored.id,
        arquivo_nome="ok.jpg",
        arquivo_path_legado=stored.storage_path,
        hash_md5=hashlib.md5(raw).hexdigest(),
        data_msg="2026-10-06",
        hora_msg="10:00",
    )
    sem_arquivo = RdoEvidencia(
        workspace_id=ws.id,
        obra_id=obra.id,
        arquivo_nome="foto_lanc_lancamento.jpg",
        arquivo_path_legado="/uploads/obras/perdida/foto_lanc_lancamento.jpg",
        hash_md5=hashlib.md5(b"perdida").hexdigest(),
        data_msg="2026-10-07",
        hora_msg="11:00",
    )
    db_session.add_all([com_arquivo, sem_arquivo])
    await db_session.commit()

    item_ok = serialize_evidencia_item(com_arquivo, pessoas_map={})
    item_ind = serialize_evidencia_item(sem_arquivo, pessoas_map={})
    assert item_ok["stored_file_id"] == stored.id and item_ok["thumb_url"]
    assert item_ind["stored_file_id"] is None
    assert item_ind["media_url"] is None and item_ind["thumb_url"] is None

    periodo = {"modo_periodo": "intervalo", "data_inicio": "2026-10-01", "data_fim": "2026-10-31"}
    pdf, _nome = await gerar_pdf_relatorio_fotografico(db_session, ws.id, obra.id, **periodo)
    assert pdf.startswith(b"%PDF-")

    # Só com a evidência indisponível no período, o relatório não tem foto para mostrar
    with pytest.raises(NotFoundException):
        await gerar_pdf_relatorio_fotografico(
            db_session, ws.id, obra.id, modo_periodo="intervalo", data_inicio="2026-10-07", data_fim="2026-10-07"
        )
