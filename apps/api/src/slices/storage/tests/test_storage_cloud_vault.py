"""Testes do Cofre Central /arq, layout AAAA/MM, API M2M (/api/arq/*) e Tiering Google Drive 60d (ADR-0022)."""

from __future__ import annotations

import io
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.slices.storage.cloud_tier import (
    offload_inactive_workspace_files,
    set_cloud_tier_driver_for_tests,
)
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StoredFile


class FakeCloudTierDriver:
    """Driver em memória que simula o Google Drive (somente aditivo, sem exclusão remota)."""

    provider_name = "fake_gdrive"

    def __init__(self, local_root: Path) -> None:
        self.local_root = local_root
        self.remote_files: dict[str, bytes] = {}
        self.upload_calls: list[str] = []
        self.download_calls: list[str] = []
        self.stat_calls: list[str] = []

    async def healthcheck(self) -> tuple[bool, str]:
        return True, "Fake Drive Online"

    async def upload_local_file(
        self,
        local_rel_path: str,
        remote_base: str,
        remote_rel_path: str | None = None,
    ) -> dict[str, Any]:
        _ = remote_base
        src = (self.local_root / local_rel_path).resolve()
        data = src.read_bytes()
        key = (remote_rel_path or local_rel_path).strip().lstrip("/")
        self.remote_files[key] = data
        self.upload_calls.append(key)
        return {"exists": True, "size": len(data), "hashes": {}}

    async def stat_remote_file(
        self,
        remote_rel_path: str,
        remote_base: str,
    ) -> dict[str, Any] | None:
        _ = remote_base
        key = remote_rel_path.strip().lstrip("/")
        self.stat_calls.append(key)
        raw = self.remote_files.get(key)
        if raw is None:
            return None
        return {"exists": True, "size": len(raw), "hashes": {}}

    async def download_to_local(
        self,
        remote_rel_path: str,
        remote_base: str,
        local_rel_path: str | None = None,
    ) -> bool:
        _ = remote_base
        key = remote_rel_path.strip().lstrip("/")
        self.download_calls.append(key)
        raw = self.remote_files.get(key)
        if raw is None:
            return False
        dst = (self.local_root / (local_rel_path or key)).resolve()
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        return True


def _make_jpeg_bytes(color: tuple[int, int, int] = (20, 120, 220)) -> bytes:
    img = Image.new("RGB", (64, 48), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


async def _setup_workspace_and_api_key(client: AsyncClient) -> tuple[dict[str, str], str, str]:
    email = f"vault_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Vault Owner"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_slug = f"vault-{uuid.uuid4().hex[:6]}"
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Vault Workspace", "slug": ws_slug},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    key_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys",
        json={"name": "RDO M2M Key", "scopes": ["*"]},
        headers=headers,
    )
    assert key_resp.status_code == 201
    api_key = key_resp.json()["raw_key"]
    return headers, ws_id, api_key


@pytest.mark.asyncio
async def test_vault_m2m_api_dedup_links_and_unlink_protection(
    client: AsyncClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida API M2M /api/arq/*, layout AAAA/MM + thumbs/, vínculos independentes e proteção de exclusão."""
    isolated = tmp_path / "vault_uploads"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))

    owner_headers, ws_id, raw_key = await _setup_workspace_and_api_key(client)
    m2m_headers = {"X-API-Key": raw_key}

    img_bytes = _make_jpeg_bytes((15, 90, 210))

    # 1. Upload via M2M /api/arq/files (WhatsApp capturou a foto)
    up1 = await client.post(
        "/api/arq/files",
        files={"file": ("foto_campo.jpg", img_bytes, "image/jpeg")},
        data={
            "module_key": "conversa",
            "context_group": "direct",
            "context_id": "5516999990001",
            "context_label": "João Engenheiro",
        },
        headers=m2m_headers,
    )
    assert up1.status_code == 201
    body1 = up1.json()
    assert body1["deduplicated"] is False
    file_obj = body1["file"]
    arq_code = file_obj["code"]
    file_id = file_obj["id"]
    assert arq_code.startswith("ARQ-")
    assert re.search(rf"/ws/vault-[a-f0-9]+/\d{{4}}/\d{{2}}/{arq_code}_foto_campo\.jpg$", file_obj["host_file_path"])

    # Verifica miniatura separada em thumbs/...
    thumb_files = list((isolated / "thumbs").rglob("*.webp"))
    assert len(thumb_files) == 1
    assert f"{arq_code}.webp" in thumb_files[0].name

    # 2. Re-upload dos mesmos bytes pelo RDO deve deduplicar e apenas adicionar novo vínculo
    up2 = await client.post(
        "/api/arq/files",
        files={"file": ("evidencia_obra.jpg", img_bytes, "image/jpeg")},
        data={
            "module_key": "rdo",
            "context_group": "obras",
            "context_id": "OBRA-42",
            "context_label": "Obra Subestação Norte",
        },
        headers=m2m_headers,
    )
    assert up2.status_code == 201
    body2 = up2.json()
    assert body2["deduplicated"] is True
    assert body2["file"]["id"] == file_id
    assert len(body2["file"]["module_links"]) == 2
    assert {lk["module_key"] for lk in body2["file"]["module_links"]} == {"conversa", "tickets"}
    rdo_normalized_link = next(lk for lk in body2["file"]["module_links"] if lk["module_key"] == "tickets")
    assert rdo_normalized_link["context_group"] == "obras"
    assert rdo_normalized_link["context_group_label"] == "Obras & RDO"
    assert rdo_normalized_link["target_route"] == "/tkt/obras"

    # 3. Pre-flight SHA-256 e URL assinada /api/arq/s/{token}
    sha_resp = await client.get(
        f"/api/arq/files/by-sha256/{file_obj['checksum_sha256']}",
        headers=m2m_headers,
    )
    assert sha_resp.status_code == 200
    assert sha_resp.json()["found"] is True

    sign_resp = await client.post(f"/api/arq/files/{arq_code}/sign", headers=m2m_headers)
    assert sign_resp.status_code == 200
    signed_path = sign_resp.json()["signed_url"].split("/api/arq", 1)[1]
    stream_resp = await client.get(f"/api/arq{signed_path}")
    assert stream_resp.status_code == 200
    assert stream_resp.content == img_bytes

    # 4. Proteção contra exclusão enquanto há vínculos ativos (retorna 409)
    del_blocked = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}",
        headers=owner_headers,
    )
    assert del_blocked.status_code == 409

    # 5. Desvincular RDO (normalizado em Tickets) via M2M preserva o arquivo e o vínculo do Conversa
    rdo_link = next(lk for lk in body2["file"]["module_links"] if lk["module_key"] == "tickets")
    unlink_rdo = await client.delete(
        f"/api/arq/files/{arq_code}/links/{rdo_link['id']}",
        headers=m2m_headers,
    )
    assert unlink_rdo.status_code == 200
    assert unlink_rdo.json()["remaining_links_count"] == 1

    # Desvincular Conversa pela UI workspace endpoint
    conv_link = next(lk for lk in body2["file"]["module_links"] if lk["module_key"] == "conversa")
    unlink_conv = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}/module-links/{conv_link['id']}",
        headers=owner_headers,
    )
    assert unlink_conv.status_code == 200
    assert unlink_conv.json()["active_links_count"] == 0

    # 6. Sem vínculos ativos, exclusão funciona normalmente
    del_ok = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{file_id}",
        headers=owner_headers,
    )
    assert del_ok.status_code == 204


@pytest.mark.asyncio
async def test_cloud_tier_sync_offload_60d_pin_and_rehydration(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida ciclo local -> synced -> cloud_only (>60d), preservação da miniatura, pin_local e re-hidratação."""
    isolated = tmp_path / "tier_uploads"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))

    fake_driver = FakeCloudTierDriver(isolated)
    set_cloud_tier_driver_for_tests(fake_driver)
    try:
        owner_headers, ws_id, raw_key = await _setup_workspace_and_api_key(client)
        m2m_headers = {"X-API-Key": raw_key}

        old_bytes = _make_jpeg_bytes((220, 50, 40))
        pinned_bytes = _make_jpeg_bytes((40, 200, 90))
        recent_bytes = _make_jpeg_bytes((180, 180, 30))

        up_old = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/upload",
            files={"file": ("antigo.jpg", old_bytes, "image/jpeg")},
            headers=owner_headers,
        )
        up_pin = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/upload",
            files={"file": ("logo_fixa.jpg", pinned_bytes, "image/jpeg")},
            headers=owner_headers,
        )
        up_recent = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/upload",
            files={"file": ("recente.jpg", recent_bytes, "image/jpeg")},
            headers=owner_headers,
        )
        assert up_old.status_code == 201
        assert up_pin.status_code == 201
        assert up_recent.status_code == 201

        old_id = uuid.UUID(up_old.json()["id"])
        pin_id = uuid.UUID(up_pin.json()["id"])
        recent_id = uuid.UUID(up_recent.json()["id"])

        # Fixa o segundo arquivo localmente
        pin_resp = await client.patch(
            f"/api/v1/workspaces/{ws_id}/storage/files/{pin_id}/pin",
            json={"pin_local": True},
            headers=owner_headers,
        )
        assert pin_resp.status_code == 200
        assert pin_resp.json()["pin_local"] is True

        # 1. Sincroniza todos os pendentes para o Google Drive fake
        sync_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/cloud/sync",
            headers=owner_headers,
        )
        assert sync_resp.status_code == 200
        assert sync_resp.json()["succeeded"] == 3
        assert len(fake_driver.upload_calls) == 3

        # Simula 75 dias de inatividade no arquivo antigo e no fixado
        old_dt = datetime.now(UTC) - timedelta(days=75)
        for fid in (old_id, pin_id):
            rec = await db_session.get(StoredFile, fid)
            assert rec is not None
            rec.last_accessed_at = old_dt
            db_session.add(rec)
        await db_session.commit()

        # 2. Dry-run de offload deve apontar apenas 1 elegível (o antigo não-fixado)
        dry_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/cloud/offload",
            params={"dry_run": "true"},
            headers=owner_headers,
        )
        assert dry_resp.status_code == 200
        assert dry_resp.json()["succeeded"] == 1

        # 3. Executa offload real
        off_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/cloud/offload",
            headers=owner_headers,
        )
        assert off_resp.status_code == 200
        assert off_resp.json()["succeeded"] == 1
        assert off_resp.json()["bytes_freed"] == len(old_bytes)

        old_rec = await db_session.get(StoredFile, old_id)
        pin_rec = await db_session.get(StoredFile, pin_id)
        recent_rec = await db_session.get(StoredFile, recent_id)
        assert old_rec is not None and pin_rec is not None and recent_rec is not None

        assert old_rec.storage_tier == "cloud_only"
        assert not (isolated / old_rec.storage_path).exists()
        # Miniatura WebP DEVE permanecer local após offload!
        assert old_rec.thumbnail_path and (isolated / old_rec.thumbnail_path).exists()
        # Fixado e recente permanecem sincronizados localmente
        assert pin_rec.storage_tier == "synced"
        assert (isolated / pin_rec.storage_path).exists()
        assert recent_rec.storage_tier == "synced"
        assert (isolated / recent_rec.storage_path).exists()

        # 4. Leitura da miniatura NÃO dispara download remoto da nuvem
        dl_calls_before = len(fake_driver.download_calls)
        thumb_resp = await client.get(
            f"/api/v1/storage/files/{old_id}/thumbnail",
            headers=owner_headers,
        )
        assert thumb_resp.status_code == 200
        assert len(fake_driver.download_calls) == dl_calls_before

        # 5. Leitura do original em `cloud_only` dispara re-hidratação transparente e reinicia ciclo
        content_resp = await client.get(
            f"/api/arq/files/{up_old.json()['code']}/content",
            headers=m2m_headers,
        )
        assert content_resp.status_code == 200
        assert content_resp.content == old_bytes
        assert len(fake_driver.download_calls) == dl_calls_before + 1

        await db_session.refresh(old_rec)
        assert old_rec.storage_tier == "synced"
        assert (isolated / old_rec.storage_path).exists()
        assert old_rec.last_accessed_at is not None
        last_acc_utc = old_rec.last_accessed_at.replace(tzinfo=UTC) if old_rec.last_accessed_at.tzinfo is None else old_rec.last_accessed_at
        assert (datetime.now(UTC) - last_acc_utc) < timedelta(minutes=5)

        # Novo offload imediato não deve removê-lo porque o acesso foi reiniciado
        off_again = await offload_inactive_workspace_files(db_session, uuid.UUID(ws_id), driver=fake_driver)
        assert off_again.succeeded == 0
    finally:
        set_cloud_tier_driver_for_tests(None)


@pytest.mark.asyncio
async def test_migrate_legacy_layout_to_canonical_yyyy_mm(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida migração idempotente de arquivos legados (`ws/<slug>/crm/...`) para `ws/<slug>/AAAA/MM/<ARQ-XXXX>_...`."""
    isolated = tmp_path / "migrate_uploads"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))

    owner_headers, ws_id, _ = await _setup_workspace_and_api_key(client)
    up = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/upload",
        files={"file": ("legado.txt", b"conteudo legado", "text/plain")},
        headers=owner_headers,
    )
    assert up.status_code == 201
    fid = uuid.UUID(up.json()["id"])

    # Simula caminho legado no disco e no banco
    rec = (await db_session.execute(select(StoredFile).where(StoredFile.id == fid))).scalar_one()
    old_abs = get_local_storage_root() / rec.storage_path
    legacy_rel = "ws/legado/crm/abcd1234_legado.txt"
    legacy_abs = get_local_storage_root() / legacy_rel
    legacy_abs.parent.mkdir(parents=True, exist_ok=True)
    legacy_abs.write_bytes(old_abs.read_bytes())
    old_abs.unlink()
    rec.storage_path = legacy_rel
    db_session.add(rec)
    await db_session.commit()

    mig_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/cloud/migrate-layout",
        headers=owner_headers,
    )
    assert mig_resp.status_code == 200
    assert mig_resp.json()["succeeded"] == 1

    await db_session.refresh(rec)
    assert re.match(r"^ws/vault-[a-f0-9]+/\d{4}/\d{2}/ARQ-[A-Z0-9]+_legado\.txt$", rec.storage_path)
    assert (get_local_storage_root() / rec.storage_path).is_file()

    # Segunda execução é idempotente (0 alterados)
    mig_resp2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/cloud/migrate-layout",
        headers=owner_headers,
    )
    assert mig_resp2.status_code == 200
    assert mig_resp2.json()["processed"] == 0


@pytest.mark.asyncio
async def test_cloud_sync_respects_time_budget_and_defers_failed_files(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O lote para ao esgotar o orçamento de tempo e arquivos com erro anterior vão para o fim da fila."""
    from src.slices.storage.cloud_tier import sync_pending_workspace_files

    isolated = tmp_path / "budget_uploads"
    isolated.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated))
    fake_driver = FakeCloudTierDriver(isolated)

    owner_headers, ws_id, _ = await _setup_workspace_and_api_key(client)
    ids: list[uuid.UUID] = []
    for idx, color in enumerate(((10, 10, 10), (90, 90, 90), (170, 170, 170))):
        up = await client.post(
            f"/api/v1/workspaces/{ws_id}/storage/upload",
            files={"file": (f"lote_{idx}.jpg", _make_jpeg_bytes(color), "image/jpeg")},
            headers=owner_headers,
        )
        assert up.status_code == 201
        ids.append(uuid.UUID(up.json()["id"]))

    ws_uuid = uuid.UUID(ws_id)
    # O mais antigo já falhou antes: deve ir para o fim da fila
    oldest = (await db_session.execute(select(StoredFile).where(StoredFile.id == ids[0]))).scalar_one()
    oldest.cloud_sync_error = "Falha anterior simulada."
    await db_session.commit()

    zero = await sync_pending_workspace_files(db_session, ws_uuid, driver=fake_driver, time_budget_s=0)
    assert zero.processed == 0 and fake_driver.upload_calls == []

    first = await sync_pending_workspace_files(db_session, ws_uuid, limit=1, driver=fake_driver)
    assert first.succeeded == 1
    db_session.expire_all()
    tier_rows = await db_session.execute(select(StoredFile.id, StoredFile.storage_tier).where(StoredFile.id.in_(ids)))
    tiers = dict(tier_rows.tuples().all())
    assert tiers[ids[1]] == "synced"
    assert tiers[ids[0]] == "local"

    rest = await sync_pending_workspace_files(db_session, ws_uuid, driver=fake_driver)
    assert rest.succeeded == 2
