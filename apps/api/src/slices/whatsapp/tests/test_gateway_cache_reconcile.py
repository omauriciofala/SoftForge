"""Conciliação do cache de mídias do gateway com o acervo: nenhuma mídia sai do cache sem cópia confirmada."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from src.config import settings
from src.core.database import AsyncSessionLocal
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StoredFile
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.whatsapp import gateway_cache_reconcile as gcr


async def _setup_instance(client: AsyncClient) -> tuple[uuid.UUID, uuid.UUID]:
    email = f"gcr_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Cache Admin"},
    )
    tok = (await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})).json()[
        "access_token"
    ]
    headers = {"Authorization": f"Bearer {tok}"}
    ws_id = uuid.UUID(
        (
            await client.post(
                "/api/v1/workspaces",
                json={"name": "Cache Org", "slug": f"gcr-{uuid.uuid4().hex[:6]}"},
                headers=headers,
            )
        ).json()["id"]
    )
    inst_id = uuid.UUID(
        (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
                json={"name": "Central", "phone_number": "5511900001111"},
                headers=headers,
            )
        ).json()["id"]
    )
    return ws_id, inst_id


async def _archive(ws_id: uuid.UUID, filename: str, data: bytes, external_ref: str) -> StoredFile:
    async with AsyncSessionLocal() as session:
        stored = await ingest_or_link_module_file(
            session=session,
            workspace_id=ws_id,
            filename=filename,
            content_type="application/octet-stream",
            data=data,
            module_key="conversa",
            context_group="direct",
            context_id="seed",
            external_ref=external_ref,
            commit=True,
        )
        return stored


@pytest.mark.asyncio
async def test_gateway_cache_reconcile_keeps_every_unconfirmed_media(
    client: AsyncClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uploads = tmp_path / "gcr_uploads"
    cache = tmp_path / "gcr_cache"
    uploads.mkdir()
    cache.mkdir()
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(uploads))

    ws_id, inst_id = await _setup_instance(client)
    inst_dir = cache / str(inst_id)
    inst_dir.mkdir()
    (cache / "avatars").mkdir()
    unknown_dir = cache / str(uuid.uuid4())
    unknown_dir.mkdir()

    archived = inst_dir / "MSG_ARQUIVADA.ogg"
    unlinked = inst_dir / "MSG_SEM_VINCULO.ogg"
    missing = inst_dir / "MSG_AUSENTE.ogg"
    broken = inst_dir / "MSG_BINARIO_PERDIDO.ogg"
    trashed = inst_dir / "MSG_LIXEIRA.ogg"
    failing = inst_dir / "MSG_FALHA.ogg"
    avatar = cache / "avatars" / "perfil.jpg"
    orphan = unknown_dir / "MSG_SEM_INSTANCIA.ogg"
    for fp in (archived, unlinked, missing, broken, trashed, failing, avatar, orphan):
        fp.write_bytes(b"OggS" + fp.name.encode())

    await _archive(ws_id, "arquivada.ogg", archived.read_bytes(), "MSG_ARQUIVADA")
    await _archive(ws_id, "outra_origem.ogg", unlinked.read_bytes(), "OUTRA_REF")
    broken_sf = await _archive(ws_id, "perdido.ogg", broken.read_bytes(), "MSG_BINARIO_PERDIDO")
    trashed_sf = await _archive(ws_id, "lixeira.ogg", trashed.read_bytes(), "MSG_LIXEIRA")
    (get_local_storage_root() / broken_sf.storage_path).unlink()
    async with AsyncSessionLocal() as session:
        row = (await session.execute(select(StoredFile).where(StoredFile.id == trashed_sf.id))).scalar_one()
        row.is_trashed = True
        await session.commit()

    # 1. Relatório: nada é gravado nem apagado
    async with AsyncSessionLocal() as session:
        report = await gcr.reconcile_gateway_cache(session, [cache])
    assert report.files_by_status == {
        gcr.STATUS_IN_ARCHIVE: 1,
        gcr.STATUS_NEEDS_LINK: 1,
        gcr.STATUS_MISSING: 3,
        gcr.STATUS_TRASHED: 1,
        gcr.STATUS_UNMAPPED: 1,
    }
    assert report.deleted == 0 and avatar.exists()

    # 2. Limpeza sem ingestão apaga só o arquivo confirmado (binário perdido no acervo fica no cache)
    async with AsyncSessionLocal() as session:
        report = await gcr.reconcile_gateway_cache(session, [cache], cleanup=True)
    assert report.deleted == 1
    assert not archived.exists()
    assert all(fp.exists() for fp in (unlinked, missing, broken, trashed, failing, orphan, avatar))

    # 3. Ingestão com falha em um arquivo: o que falha, a lixeira e a instância desconhecida ficam no cache
    real_ingest = gcr._ingest_entry

    async def flaky_ingest(session, entry):  # type: ignore[no-untyped-def]
        if entry.path.name == failing.name:
            raise RuntimeError("falha simulada")
        await real_ingest(session, entry)

    monkeypatch.setattr(gcr, "_ingest_entry", flaky_ingest)
    async with AsyncSessionLocal() as session:
        report = await gcr.reconcile_gateway_cache(session, [cache], ingest=True, cleanup=True)
    assert report.ingested == 2  # ausente e binário perdido (reparado)
    assert report.ingest_failed == 1
    assert report.linked == 1
    assert report.deleted == 3
    assert not unlinked.exists() and not missing.exists() and not broken.exists()
    assert failing.exists() and trashed.exists() and orphan.exists() and avatar.exists()
    assert sorted(Path(p).name for p in report.kept_paths) == sorted([failing.name, trashed.name, orphan.name])
    assert (get_local_storage_root() / broken_sf.storage_path).is_file()

    # 4. Cada mídia apagada do cache está no acervo com o mesmo conteúdo
    async with AsyncSessionLocal() as session:
        for name in ("MSG_AUSENTE.ogg", "MSG_SEM_VINCULO.ogg"):
            raw = b"OggS" + name.encode()
            sha = hashlib.sha256(raw).hexdigest()
            sf = (
                await session.execute(
                    select(StoredFile).where(StoredFile.workspace_id == ws_id, StoredFile.checksum_sha256 == sha)
                )
            ).scalar_one()
            assert (get_local_storage_root() / sf.storage_path).read_bytes() == raw


@pytest.mark.asyncio
async def test_gateway_cache_large_files_names_age_and_failures(
    client: AsyncClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Arquivo grande em fluxo, nome com espaço, idade mínima, remoção recusada e cron diário."""
    import importlib.util
    import os
    import time

    from src.core.queue.tasks import reconcile_whatsapp_gateway_cache_task
    from src.slices.storage import module_hub

    uploads = tmp_path / "gcr2_uploads"
    cache = tmp_path / "gcr2_cache"
    uploads.mkdir()
    cache.mkdir()
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(uploads))
    # Força o caminho em fluxo (sem carregar o binário) para qualquer arquivo acima de 16 bytes
    monkeypatch.setattr(module_hub, "INLINE_INGEST_MAX_BYTES", 16)

    def _never_read(self: Path) -> bytes:
        raise AssertionError(f"read_bytes não deveria ser usado para {self.name}")

    ws_id, inst_id = await _setup_instance(client)
    inst_dir = cache / str(inst_id)
    inst_dir.mkdir()
    old = time.time() - 10 * 86400

    big = inst_dir / "MSG_GRANDE_export.kmz"
    big.write_bytes(b"PK" + os.urandom(4096))
    spaced = inst_dir / "MSG_ESPACO_HOWBE BRAGANÇA .kmz"
    spaced.write_bytes(b"PK-espaco")
    recent = inst_dir / "MSG_RECENTE.ogg"
    recent.write_bytes(b"OggS-recente")
    for fp in (big, spaced):
        os.utime(fp, (old, old))

    # O arquivo com espaço já está no acervo com a referência normalizada (sem o espaço final)
    await _archive(ws_id, spaced.name, spaced.read_bytes(), "MSG_ESPACO_HOWBE BRAGANÇA")

    # 1. Idade mínima: o arquivo recente fica de fora da varredura; o com espaço é reconhecido
    async with AsyncSessionLocal() as session:
        report = await gcr.reconcile_gateway_cache(session, [cache], min_age_days=7)
    assert report.files_by_status == {gcr.STATUS_IN_ARCHIVE: 1, gcr.STATUS_MISSING: 1}

    # 2. Remoção recusada (pasta sem escrita) é contabilizada e o arquivo fica
    os.chmod(inst_dir, 0o555)
    try:
        async with AsyncSessionLocal() as session:
            report = await gcr.reconcile_gateway_cache(session, [cache], cleanup=True, min_age_days=7)
    finally:
        os.chmod(inst_dir, 0o755)
    if os.geteuid() != 0:
        assert report.deleted == 0 and report.delete_failed == 1
        assert report.first_delete_error and spaced.name in report.first_delete_error
        assert spaced.exists()

    # 3. Cron diário: ingere o grande em fluxo (sem read_bytes) e limpa só o que tem mais de 7 dias
    monkeypatch.setenv("WHATSAPP_GATEWAY_CACHE_DIR", str(cache))
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", _never_read)
        result = await reconcile_whatsapp_gateway_cache_task({"session_maker": AsyncSessionLocal})
    assert result["status"] == "ok"
    assert result["ingested"] == 1 and result["ingest_failed"] == 0
    assert not big.exists() and not spaced.exists() and recent.exists()

    raw = None
    async with AsyncSessionLocal() as session:
        sf = (
            await session.execute(
                select(StoredFile).where(StoredFile.workspace_id == ws_id, StoredFile.filename.like("MSG_GRANDE%"))
            )
        ).scalar_one()
        raw = (get_local_storage_root() / sf.storage_path).read_bytes()
        assert sf.file_size_bytes == len(raw)
        assert sf.checksum_sha256 == hashlib.sha256(raw).hexdigest()

    # 4. CLI: falha ao gravar o relatório vira aviso, sem abortar
    script = Path(__file__).resolve().parents[5] / "tools" / "scripts" / "reconcile_whatsapp_gateway_cache.py"
    if script.exists():
        spec = importlib.util.spec_from_file_location("reconcile_cli", script)
        assert spec and spec.loader
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        cli._write_report_file(str(tmp_path / "inexistente" / "rel.txt"), ["a"])
        assert "[AVISO]" in capsys.readouterr().err
