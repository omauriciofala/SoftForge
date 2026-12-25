"""Conciliação do acervo do RDO antigo com o Hub: órfãos ligados à obra e religação de evidências por MD5."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.rdo import legacy_reconcile as lr
from src.slices.rdo.models import RdoEvidencia, RdoObra, RdoPessoaObraGrupo, RdoUserProfile
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StorageFileModuleLink, StoredFile
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


@pytest.mark.asyncio
async def test_rdo_legacy_reconcile_orphans_obras_and_md5_relink(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))
    legacy = tmp_path / "rdo_legacy"

    user = User(
        id=uuid.uuid4(),
        email=f"rdo-legacy-{uuid.uuid4().hex[:6]}@redepronta.com",
        hashed_password=get_password_hash("Legacy!123"),
        full_name="ADMIN LEGADO",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    ws = Workspace(id=uuid.uuid4(), name="Rede Pronta", slug=f"rdp-{uuid.uuid4().hex[:4]}", owner_id=user.id)
    db_session.add(ws)
    await db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=WorkspaceRole.OWNER))
    profile = RdoUserProfile(workspace_id=ws.id, user_id=user.id, perfil="admin", login_alias="adm-leg", ativo=True)
    obra_a = RdoObra(workspace_id=ws.id, nome="(BNDES) Dom Eliseu", ativa=True)
    obra_b = RdoObra(workspace_id=ws.id, nome="(BNDES) Tucuruí - PA", ativa=True)
    db_session.add_all([profile, obra_a, obra_b])
    await db_session.flush()
    jid = "120363000111@g.us"
    db_session.add(
        RdoPessoaObraGrupo(
            workspace_id=ws.id,
            obra_id=obra_b.id,
            profile_id=profile.id,
            secao="fusao",
            group_jid=jid,
            group_name="Fusão Tucuruí",
            ativo=True,
        )
    )

    def _put(rel: str, data: bytes) -> Path:
        fp = legacy / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_bytes(data)
        return fp

    in_hub = _put("uploads/obras/(BNDES) Dom Eliseu/fotos/ja_no_hub.jpg", b"JPEG-ja-no-hub")
    orphan_obra = _put("uploads/obras/(bndes) dom eliseu/fotos/orfao.jpg", b"JPEG-orfao-obra")
    orphan_group = _put(f"whatsapp_hub/M_M/2026-10/{jid}/AC01.jpg", b"JPEG-orfao-grupo")
    orphan_none = _put("uploads/obras/(BNDES) Obra Extinta/fotos/sem_obra.jpg", b"JPEG-sem-obra")
    md5_source = _put("uploads/obras/(BNDES) Dom Eliseu/fotos/foto_lanc_lancamento.jpg", b"JPEG-da-evidencia")
    _put("uploads/obras/(BNDES) Dom Eliseu/fotos/.gitkeep", b"x")

    await ingest_or_link_module_file(
        session=db_session,
        workspace_id=ws.id,
        filename="ja_no_hub.jpg",
        content_type="image/jpeg",
        data=in_hub.read_bytes(),
        module_key="tickets",
        context_group="obras",
        context_id=str(obra_a.id),
        commit=False,
    )
    ev_found = RdoEvidencia(
        workspace_id=ws.id,
        obra_id=obra_a.id,
        arquivo_nome="foto_lanc_lancamento.jpg",
        arquivo_path_legado="/uploads/obras/(BNDES) Dom Eliseu/fotos/OUT/foto_lanc_lancamento.jpg",
        hash_md5=hashlib.md5(md5_source.read_bytes()).hexdigest(),
    )
    ev_missing = RdoEvidencia(
        workspace_id=ws.id,
        obra_id=obra_a.id,
        arquivo_nome="perdida.jpg",
        arquivo_path_legado="/uploads/obras/(BNDES) Dom Eliseu/fotos/perdida.jpg",
        hash_md5=hashlib.md5(b"nao-existe").hexdigest(),
    )
    db_session.add_all([ev_found, ev_missing])
    await db_session.commit()

    # 1. Relatório: nada é gravado
    report = await lr.reconcile_rdo_legacy(db_session, ws.id, legacy)
    assert report.files_by_status == {lr.STATUS_IN_HUB: 1, lr.STATUS_ORPHAN: 4}
    assert report.evidences_without_file == 2 and report.evidences_matchable == 1
    assert report.ingested == 0 and report.evidences_relinked == 0

    # 2. Ingestão + religação por MD5
    report = await lr.reconcile_rdo_legacy(db_session, ws.id, legacy, ingest=True, relink_md5=True)
    assert report.ingested == 4 and report.ingested_without_obra == 1 and report.ingest_failed == 0
    assert report.files_by_status == {lr.STATUS_IN_HUB: 5}
    assert report.evidences_relinked == 1
    assert report.unresolved_evidence_ids == [str(ev_missing.id)]

    async def _link_ctx(fp: Path) -> tuple[str, str]:
        sha = hashlib.sha256(fp.read_bytes()).hexdigest()
        sf = (
            await db_session.execute(
                select(StoredFile).where(StoredFile.workspace_id == ws.id, StoredFile.checksum_sha256 == sha)
            )
        ).scalar_one()
        assert (get_local_storage_root() / sf.storage_path).read_bytes() == fp.read_bytes()
        assert "historico" in (sf.tags or [])
        link = (
            (
                await db_session.execute(
                    select(StorageFileModuleLink).where(
                        StorageFileModuleLink.file_id == sf.id, StorageFileModuleLink.module_key == "tickets"
                    )
                )
            )
            .scalars()
            .first()
        )
        assert link is not None
        return link.context_group, link.context_id

    assert await _link_ctx(orphan_obra) == ("obras", str(obra_a.id))
    assert await _link_ctx(orphan_group) == ("obras", str(obra_b.id))
    assert await _link_ctx(orphan_none) == ("obras", lr.NO_OBRA_CONTEXT_ID)

    await db_session.refresh(ev_found)
    await db_session.refresh(ev_missing)
    assert ev_found.stored_file_id is not None
    assert ev_found.checksum_sha256 == hashlib.sha256(md5_source.read_bytes()).hexdigest()
    assert ev_missing.stored_file_id is None

    # 3. Idempotência: nada novo na segunda execução
    report = await lr.reconcile_rdo_legacy(db_session, ws.id, legacy, ingest=True, relink_md5=True)
    assert report.ingested == 0 and report.evidences_relinked == 0
    assert report.evidences_without_file == 1
