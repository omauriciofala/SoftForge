from __future__ import annotations

import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.carroz import service as carroz_service
from src.slices.carroz.mcp import execute_slice_tool
from src.slices.carroz.tests.test_carroz_slice import _setup_workspace
from src.slices.dev_tasks.models import DevTask


@pytest.mark.asyncio
async def test_carroz_external_sources_batch_mcp_photos_reconcile_and_privacy(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws_id_str, headers = await _setup_workspace(client, "intermed")
    ws_id = uuid.UUID(ws_id_str)

    # Configurar loja intermediadora do operador
    store_upd = await client.put(
        f"/api/v1/workspaces/{ws_id_str}/carroz/store",
        json={
            "name": "Garagem Intermediadora Central",
            "slug": f"intermediadora-{uuid.uuid4().hex[:6]}",
            "whatsapp": "5599988887777",
            "city": "Imperatriz",
            "state": "MA",
        },
        headers=headers,
    )
    assert store_upd.status_code == 200
    store_slug = store_upd.json()["slug"]

    # 1. Cadastro em lote com detecção de plataforma + deduplicação + fila no Agêntico
    batch_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/batch",
        json={
            "urls": [
                "https://imperatrizveiculoss.com.br/estoque/",
                "https://pcarveiculos.com.br/Veiculos",
                "https://mitsuruveiculos.com.br/multipla",
                "https://pcarveiculos.com.br/Veiculos/",
            ],
            "agent_profile": "agy",
            "auto_sync_daily": False,
            "dispatch_now": True,
        },
        headers=headers,
    )
    assert batch_resp.status_code == 201
    batch_data = batch_resp.json()
    assert len(batch_data["created"]) == 3
    assert len(batch_data["skipped_urls"]) == 1
    assert len(batch_data["dispatched_task_codes"]) == 3

    by_host = {item["platform_hint"]: item for item in batch_data["created"]}
    assert "autoconf" in by_host
    assert "autocerto" in by_host
    assert "multipla" in by_host

    pcar_source = by_host["autocerto"]
    pcar_id = pcar_source["id"]
    assert pcar_source["sync_status"] == "queued"
    assert pcar_source["last_dev_task_id"] is not None

    dev_task = await db_session.get(DevTask, uuid.UUID(pcar_source["last_dev_task_id"]))
    assert dev_task is not None
    assert dev_task.slice_name == "carroz"
    assert dev_task.auto_execute is True
    assert dev_task.status == "planned"

    # 2. Proteção SSRF explícita
    with pytest.raises(AppException):
        carroz_service._validate_external_image_url("http://127.0.0.1/secret.jpg")
    with pytest.raises(AppException):
        carroz_service._validate_external_image_url("http://169.254.169.254/latest/meta-data")
    with pytest.raises(AppException):
        carroz_service._validate_external_image_url("ftp://example.com/foto.jpg")

    # 3. Fluxo MCP: upsert_carroz_external_source + upsert_carroz_external_vehicle (12 fotos max + dedup + SSRF)
    src_mcp = await execute_slice_tool(
        "upsert_carroz_external_source",
        {
            "source_id": pcar_id,
            "name": "PCar Veículos Secreta LTDA",
            "whatsapp": "5599911112222",
            "phone": "9935240000",
            "city": "Imperatriz",
            "state": "MA",
            "address": "Av. Bernardo Sayão, 100",
            "sync_status": "running",
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert not src_mcp.get("isError")

    downloaded_calls: list[str] = []

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        carroz_service._validate_external_image_url(url)
        downloaded_calls.append(url)
        return (b"\x89PNG\r\n\x1a\nfake-image-bytes", f"foto_{len(downloaded_calls)}.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    photo_urls = [
        "http://127.0.0.1/ssrf-attempt.jpg",
        *[f"https://cdn.example-dealer.com/cars/c1/foto_{idx}.jpg" for idx in range(1, 15)],
        "https://cdn.example-dealer.com/cars/c1/foto_1.jpg",
    ]
    veh1_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": pcar_id,
            "external_id": "pcar-9001",
            "brand": "Toyota",
            "model": "Hilux",
            "version": "SRX 4x4",
            "manufacture_year": 2023,
            "model_year": 2024,
            "asking_price_cents": 28900000,
            "mileage_km": 19500,
            "color": "Prata",
            "external_url": "https://pcarveiculos.com.br/Veiculos/toyota-hilux-9001",
            "photo_urls": photo_urls,
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert not veh1_mcp.get("isError")
    veh1_payload = json.loads(veh1_mcp["content"][0]["text"])
    assert veh1_payload["created"] is True
    assert veh1_payload["photos_added"] == 12
    assert len(veh1_payload["vehicle"]["photos"]) == 12
    assert veh1_payload["vehicle"]["status"] == "available"
    assert veh1_payload["vehicle"]["acquisition_cost_cents"] == 0
    veh1_id = veh1_payload["vehicle"]["id"]
    veh1_slug = veh1_payload["vehicle"]["slug"]

    # Re-sincronização idempotente atualizando preço sem duplicar fotos
    veh1_re_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": pcar_id,
            "external_id": "pcar-9001",
            "brand": "Toyota",
            "model": "Hilux",
            "version": "SRX 4x4",
            "manufacture_year": 2023,
            "model_year": 2024,
            "asking_price_cents": 28500000,
            "mileage_km": 19800,
            "photo_urls": ["https://cdn.example-dealer.com/cars/c1/foto_1.jpg"],
        },
        session=db_session,
        workspace_id=ws_id,
    )
    veh1_re_payload = json.loads(veh1_re_mcp["content"][0]["text"])
    assert veh1_re_payload["created"] is False
    assert veh1_re_payload["photos_added"] == 0
    assert veh1_re_payload["vehicle"]["asking_price_cents"] == 28500000

    # Segundo veículo captado que depois sumirá na reconciliação
    veh2_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": pcar_id,
            "external_id": "pcar-9002",
            "brand": "Fiat",
            "model": "Strada",
            "manufacture_year": 2022,
            "model_year": 2022,
            "asking_price_cents": 9200000,
            "photo_urls": ["https://cdn.example-dealer.com/cars/c2/foto_1.jpg"],
        },
        session=db_session,
        workspace_id=ws_id,
    )
    veh2_id = json.loads(veh2_mcp["content"][0]["text"])["vehicle"]["id"]

    # Reconciliação completa: apenas pcar-9001 permanece ativo -> pcar-9002 vira sold + DevTask completed
    rec_mcp = await execute_slice_tool(
        "reconcile_carroz_external_source",
        {
            "source_id": pcar_id,
            "seen_external_ids": ["pcar-9001"],
            "complete_scan": True,
            "sync_status": "synced",
        },
        session=db_session,
        workspace_id=ws_id,
    )
    rec_payload = json.loads(rec_mcp["content"][0]["text"])
    assert rec_payload["sync_status"] == "synced"
    assert rec_payload["vehicles_count"] == 1
    assert rec_payload["marked_sold"] == 1
    assert rec_payload["dev_task_status"] == "completed"

    veh2_check = await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{veh2_id}", headers=headers)
    assert veh2_check.status_code == 200
    assert veh2_check.json()["status"] == "sold"

    # 4. PRIVACIDADE ESTRITA DO MODO INTERMEDIADOR NAS ROTAS PÚBLICAS
    mkt_resp = await client.get("/api/v1/public/carroz/marketplace")
    assert mkt_resp.status_code == 200
    mkt_text = mkt_resp.text
    assert "Garagem Intermediadora Central" in mkt_text
    assert "5599988887777" in mkt_text
    assert "PCar Veículos Secreta LTDA" not in mkt_text
    assert "5599911112222" not in mkt_text
    assert "pcarveiculos.com.br" not in mkt_text
    assert pcar_id not in mkt_text

    store_pub = await client.get(f"/api/v1/public/carroz/stores/{store_slug}")
    assert store_pub.status_code == 200
    assert "PCar Veículos Secreta LTDA" not in store_pub.text
    assert "5599911112222" not in store_pub.text

    detail_pub = await client.get(f"/api/v1/public/carroz/stores/{store_slug}/vehicles/{veh1_slug}")
    assert detail_pub.status_code == 200
    detail_json = detail_pub.json()
    assert detail_json["store"]["whatsapp"] == "5599988887777"
    assert len(detail_json["photos"]) == 12
    for pub_photo_url in detail_json["photos"]:
        assert pub_photo_url.startswith("/api/v1/public/carroz/photos/")
    assert "PCar Veículos Secreta LTDA" not in detail_pub.text
    assert "5599911112222" not in detail_pub.text
    assert "pcarveiculos.com.br" not in detail_pub.text

    # 5. Filtro de origem no painel + veículo próprio vs externo
    own_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles",
        json={
            "status": "available",
            "brand": "Volkswagen",
            "model": "Polo",
            "manufacture_year": 2023,
            "model_year": 2023,
            "asking_price_cents": 8500000,
            "acquisition_cost_cents": 7600000,
        },
        headers=headers,
    )
    assert own_resp.status_code == 201

    only_own = await client.get(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles?origin=own",
        headers=headers,
    )
    assert only_own.status_code == 200
    assert [v["brand"] for v in only_own.json()] == ["Volkswagen"]

    only_ext = await client.get(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles?origin=external",
        headers=headers,
    )
    assert only_ext.status_code == 200
    assert len(only_ext.json()) == 2
    assert all(
        v["external_source_summary"]["name"] == "PCar Veículos Secreta LTDA"
        for v in only_ext.json()
    )

    # 6. Lead público em veículo externo enriquece painel privado com Garagem de Origem
    lead_pub = await client.post(
        "/api/v1/public/carroz/leads",
        json={
            "store_slug": store_slug,
            "vehicle_id": veh1_id,
            "name": "Comprador Interessado",
            "phone": "99988776655",
            "message": "Quero fechar na Hilux!",
        },
    )
    assert lead_pub.status_code == 201

    leads_priv = await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/leads", headers=headers)
    assert leads_priv.status_code == 200
    lead_row = leads_priv.json()[0]
    assert lead_row["external_source_summary"]["name"] == "PCar Veículos Secreta LTDA"
    assert lead_row["external_source_summary"]["whatsapp"] == "5599911112222"
    assert lead_row["vehicle_external_url"] == "https://pcarveiculos.com.br/Veiculos/toyota-hilux-9001"

    # 7. Fechamento de venda de intermediação com comissão fixa e custo 0
    sell_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{veh1_id}/sell",
        json={
            "buyer_name": "Comprador Interessado",
            "buyer_phone": "99988776655",
            "sale_price_cents": 28500000,
            "commission_cents": 450000,
            "payment_method": "pix",
            "notes": "Venda intermediada com PCar",
        },
        headers=headers,
    )
    assert sell_resp.status_code == 201
    sell_data = sell_resp.json()
    assert sell_data["total_cost_cents"] == 0
    assert sell_data["commission_cents"] == 450000


@pytest.mark.asyncio
async def test_carroz_external_source_waf_blocked_and_assisted_import(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws_id_str, headers = await _setup_workspace(client, "wafcase")
    ws_id = uuid.UUID(ws_id_str)

    create_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.metaveiculositz.com.br/multipla",
            "agent_profile": "agy",
            "auto_sync_daily": True,
            "dispatch_now": True,
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    src = create_resp.json()
    assert src["platform_hint"] == "multipla"
    assert src["auto_sync_daily"] is True
    first_task_id = src["last_dev_task_id"]

    # Agente detecta AWS WAF e registra blocked_waf sem tentar bypass
    waf_res = await execute_slice_tool(
        "reconcile_carroz_external_source",
        {
            "source_id": src["id"],
            "seen_external_ids": [],
            "complete_scan": False,
            "sync_status": "blocked_waf",
            "sync_error": "Desafio AWS WAF (HTTP 202 x-amzn-waf-action: challenge).",
        },
        session=db_session,
        workspace_id=ws_id,
    )
    waf_payload = json.loads(waf_res["content"][0]["text"])
    assert waf_payload["sync_status"] == "blocked_waf"
    assert waf_payload["dev_task_status"] == "blocked"

    # Operador cola HTML/JSON no endpoint de Importação Assistida
    assisted_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src['id']}/assisted-import",
        json={
            "raw_content": '{"veiculos": [{"id": "meta-1", "marca": "Jeep", "modelo": "Compass", "valor": 139900}]}',
            "agent_profile": "claude",
        },
        headers=headers,
    )
    assert assisted_resp.status_code == 200
    assisted_data = assisted_resp.json()
    assert assisted_data["source"]["sync_status"] == "queued"
    assert assisted_data["dev_task_id"] is not None
    assert assisted_data["dev_task_id"] != first_task_id

    task = await db_session.get(DevTask, uuid.UUID(assisted_data["dev_task_id"]))
    assert task is not None
    assert task.agent_profile == "claude"
    assert "MODO IMPORTAÇÃO ASSISTIDA" in (task.execution_prompt or "")
    assert "Jeep" in (task.execution_prompt or "")

    # Sweep diário ignora fontes blocked_waf ou já na fila
    sweep_res = await carroz_service.sweep_daily_external_syncs(db_session)
    assert sweep_res["enqueued"] == 0


@pytest.mark.asyncio
async def test_carroz_external_source_dispatch_error_sync_and_reconcile_drains_queue(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """K4R-JKJ: Bloqueio no auto_dispatch sincroniza sync_status='error' e reconcile drena fila."""
    from sqlalchemy import select

    from src.slices.dev_tasks import service as dev_tasks_service
    from src.slices.dev_tasks.models import DevTaskStatus

    ws_id_str, headers = await _setup_workspace(client, "errsync")
    ws_id = uuid.UUID(ws_id_str)

    create_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.scuderiaveiculositz.com.br/Veiculos",
            "agent_profile": "agy",
            "auto_sync_daily": False,
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    source_id = uuid.UUID(create_resp.json()["id"])

    async def _fake_blocked_dispatch(session: AsyncSession, target_ws_id: uuid.UUID) -> list[DevTask]:
        rows = (
            await session.execute(
                select(DevTask).where(
                    DevTask.workspace_id == target_ws_id,
                    DevTask.created_by_actor == "carroz:external_sources",
                )
            )
        ).scalars().all()
        for t in rows:
            t.status = DevTaskStatus.BLOCKED.value
            t.dispatch_status = "blocked"
            t.dispatch_error = "Perfil 'agy' indisponível na ponte PTY."
            session.add(t)
        await session.flush()
        return []

    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setattr(
        dev_tasks_service,
        "dispatch_queued_dev_tasks_for_workspace",
        _fake_blocked_dispatch,
    )

    err_res = await carroz_service.dispatch_external_source_sync(
        db_session,
        ws_id,
        source_id,
        agent_profile="agy",
    )
    assert err_res.dispatch_status == "blocked"
    assert err_res.source.sync_status == "error"
    assert err_res.source.sync_error == "Perfil 'agy' indisponível na ponte PTY."

    # 2. Ao reconciliar a vitrine, aciona dispatch_next_queued_dev_task para o perfil liberado
    drained_calls: list[tuple[uuid.UUID, str]] = []

    async def _fake_next_queued(
        session: AsyncSession,
        target_ws_id: uuid.UUID,
        agent_profile: str,
    ) -> DevTask | None:
        _ = session
        drained_calls.append((target_ws_id, agent_profile))
        return None

    monkeypatch.setattr(dev_tasks_service, "dispatch_next_queued_dev_task", _fake_next_queued)

    rec_res = await carroz_service.reconcile_external_source(
        db_session,
        ws_id,
        source_id,
        seen_external_ids=["scud-1"],
        complete_scan=True,
        sync_status="synced",
    )
    assert rec_res["dev_task_status"] == "completed"
    assert drained_calls == [(ws_id, "agy")]

