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
