from __future__ import annotations

import json
import socket
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.core.queue.client import get_fake_queue
from src.slices.carroz import extractors as carroz_extractors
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
    # Plataformas conhecidas (autocerto/autoconf/multipla) seguem pelo motor rápido Worker HTTP
    assert batch_data["dispatched_task_codes"] == []

    by_host = {item["platform_hint"]: item for item in batch_data["created"]}
    assert "autoconf" in by_host
    assert "autocerto" in by_host
    assert "multipla" in by_host

    pcar_source = by_host["autocerto"]
    pcar_id = pcar_source["id"]
    assert pcar_source["sync_status"] == "queued"
    assert pcar_source["sync_engine"] == "worker_http"
    assert pcar_source["last_dev_task_id"] is None

    queued_worker_ids = {
        str(job["args"][1])
        for job in get_fake_queue().jobs
        if job.get("function") == "run_carroz_external_source_sync_task" and len(job.get("args", ())) >= 2
    }
    assert {by_host["autoconf"]["id"], by_host["autocerto"]["id"], by_host["multipla"]["id"]}.issubset(
        queued_worker_ids
    )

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
    assert rec_payload["dev_task_status"] is None

    veh2_check = await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{veh2_id}", headers=headers)
    assert veh2_check.status_code == 200
    assert veh2_check.json()["status"] == "sold"

    # 4. ROTAS PÚBLICAS DESATIVADAS (403 CARROZ_PUBLIC_DISABLED) & MÍDIA AUTENTICADA
    for pub_url in (
        "/api/v1/public/carroz/marketplace",
        f"/api/v1/public/carroz/stores/{store_slug}",
        f"/api/v1/public/carroz/stores/{store_slug}/vehicles/{veh1_slug}",
    ):
        pub_res = await client.get(pub_url)
        assert pub_res.status_code == 403
        assert pub_res.json()["error"] == "CARROZ_PUBLIC_DISABLED"

    veh1_auth = await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{veh1_id}", headers=headers)
    assert veh1_auth.status_code == 200
    veh1_auth_json = veh1_auth.json()
    assert len(veh1_auth_json["photos"]) == 12
    for auth_photo in veh1_auth_json["photos"]:
        assert auth_photo["url"].startswith(f"/api/v1/workspaces/{ws_id_str}/carroz/photos/")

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
    assert [v["brand"] for v in only_own.json()] == ["VOLKSWAGEN"]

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

    # 6. Lead público bloqueado (403); lead interno em veículo externo enriquece painel com Garagem de Origem
    lead_pub_blocked = await client.post(
        "/api/v1/public/carroz/leads",
        json={
            "store_slug": store_slug,
            "vehicle_id": veh1_id,
            "name": "Comprador Interessado",
            "phone": "99988776655",
            "message": "Quero fechar na Hilux!",
        },
    )
    assert lead_pub_blocked.status_code == 403
    assert lead_pub_blocked.json()["error"] == "CARROZ_PUBLIC_DISABLED"

    lead_priv_create = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/leads",
        json={
            "vehicle_id": veh1_id,
            "name": "Comprador Interessado",
            "phone": "99988776655",
            "message": "Quero fechar na Hilux!",
        },
        headers=headers,
    )
    assert lead_priv_create.status_code == 201

    leads_priv = await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/leads", headers=headers)
    assert leads_priv.status_code == 200
    lead_row = leads_priv.json()[0]
    assert lead_row["external_source_summary"]["name"] == "PCar Veículos Secreta LTDA"
    assert lead_row["external_source_summary"]["whatsapp"] == "5599911112222"
    assert lead_row["vehicle_external_url"] == "https://pcarveiculos.com.br/Veiculos/toyota-hilux-9001"

    # 7. Veículos de vitrine externa parceira (is_own_stock=False) NÃO podem fechar venda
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
    assert sell_resp.status_code == 422
    assert sell_resp.json()["error"] == "EXTERNAL_VEHICLE_SALE_NOT_ALLOWED"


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
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    src = create_resp.json()
    assert src["platform_hint"] == "multipla"
    assert src["auto_sync_daily"] is True

    sync_agent_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src['id']}/sync",
        json={"agent_profile": "agy", "prefer_agent": True},
        headers=headers,
    )
    assert sync_agent_resp.status_code == 200
    first_task_id = sync_agent_resp.json()["source"]["last_dev_task_id"]
    assert first_task_id is not None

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

    # Operador cola texto livre não estruturado -> faz fallback para fila do Agêntico
    assisted_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src['id']}/assisted-import",
        json={
            "raw_content": "Lista manual copiada: Jeep Compass Longitude 2023 prata 139.900 reais",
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
        prefer_agent=True,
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


def _make_test_image_bytes(width: int, height: int, fmt: str = "JPEG") -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(180, 40, 40))
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_optimize_external_photo_bytes_resizes_and_filters_small_or_corrupt() -> None:
    import io

    from PIL import Image

    large_jpg = _make_test_image_bytes(2400, 1600, "JPEG")
    optimized = carroz_service._optimize_external_photo_bytes(large_jpg, "1_034729.jpg")
    assert optimized is not None
    out_bytes, out_name, out_ct = optimized
    assert out_name == "1_034729.webp"
    assert out_ct == "image/webp"
    with Image.open(io.BytesIO(out_bytes)) as result_img:
        assert result_img.format == "WEBP"
        assert max(result_img.size) == 1600
        assert result_img.size == (1600, 1067)

    tiny_png = _make_test_image_bytes(64, 64, "PNG")
    assert carroz_service._optimize_external_photo_bytes(tiny_png, "icon.png") is None
    assert carroz_service._optimize_external_photo_bytes(b"not-an-image", "broken.jpg") is None


@pytest.mark.asyncio
async def test_download_external_photo_bytes_headers_fallback_and_error_reporting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    valid_jpg = _make_test_image_bytes(800, 600, "JPEG")
    seen_requests: list[tuple[str, dict[str, str]]] = []

    def _fake_handler(request: httpx.Request) -> httpx.Response:
        headers_lower = {k.lower(): v for k, v in request.headers.items()}
        seen_requests.append((str(request.url), headers_lower))
        if str(request.url).endswith("/fallback.jpg"):
            if "referer" in headers_lower:
                return httpx.Response(403, text="Forbidden with referer", request=request)
            return httpx.Response(
                200,
                content=valid_jpg,
                headers={"content-type": "image/jpeg"},
                request=request,
            )
        return httpx.Response(404, text="Not Found", request=request)

    transport = httpx.MockTransport(_fake_handler)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: [(2, 1, 6, "", ("93.184.216.34", 0))])

    errors: list[str] = []
    async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
        res = await carroz_service._download_external_photo_bytes(
            "https://cdn.example-dealer.com/fotos/fallback.jpg",
            referer="https://dealer.example.com/veiculo/1",
            client=client,
            errors_out=errors,
        )
        assert res is not None
        assert res[2] == "image/webp"
        assert len(seen_requests) == 2
        assert "Mozilla/5.0" in seen_requests[0][1]["user-agent"]
        assert seen_requests[0][1]["referer"] == "https://dealer.example.com/veiculo/1"
        assert "referer" not in seen_requests[1][1]

        missing = await carroz_service._download_external_photo_bytes(
            "https://cdn.example-dealer.com/fotos/missing.jpg",
            client=client,
            errors_out=errors,
        )
        assert missing is None
        assert any("HTTP 404" in e for e in errors)


def test_extract_vehicle_photo_urls_from_html_autocerto_and_generic() -> None:
    autocerto_html = """
    <html>
      <head>
        <link rel="icon" href="https://static.autocerto.com/ImagensSite/6657/fav.png" />
      </head>
      <body>
        <img src="https://static.autocerto.com/ImagensSite/6657/logo.png" />
        <img src="https://www.autocerto.com/fabricantes/fiat.webp" />
        <img src="https://www.autocerto.com/fotos/6657/5687628/1_022652.jpg" />
        <img data-src="https://www.autocerto.com/fotos/6657/5687628/1_022653.jpg" />
        <img src="https://www.autocerto.com/fotos/6657/5687628/1_022652.jpg" />
      </body>
    </html>
    """
    urls = carroz_service.extract_vehicle_photo_urls_from_html(
        autocerto_html,
        "https://zucatelliveiculositz.com/Veiculo/argo/5687628/detalhes",
        "autocerto",
    )
    assert urls == [
        "https://www.autocerto.com/fotos/6657/5687628/1_022652.jpg",
        "https://www.autocerto.com/fotos/6657/5687628/1_022653.jpg",
    ]

    generic_html = """
    <html>
      <head><meta property="og:image" content="https://assets.autoconf.net.br/sites/loja/social-share.jpg" /></head>
      <body>
        <img src="/logo.png" />
        <img src="https://static.autoconf.com.br/partners/bradesco@2x.png" />
        <img src="https://www.facebook.com/tr?id=123&ev=PageView" />
        <img data-src="/uploads/carros/civic-1.jpg" />
        <a href="https://cdn.loja.com.br/uploads/carros/civic-2.webp">foto 2</a>
      </body>
    </html>
    """
    generic_urls = carroz_service.extract_vehicle_photo_urls_from_html(
        generic_html,
        "https://loja.com.br/carros/civic/123",
        "autoconf",
    )
    assert generic_urls == [
        "https://loja.com.br/uploads/carros/civic-1.jpg",
        "https://cdn.loja.com.br/uploads/carros/civic-2.webp",
    ]


@pytest.mark.asyncio
async def test_backfill_external_photos_marketplace_photo_priority_and_brand_normalization(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws_id_str, headers = await _setup_workspace(client, "backfill")
    ws_id = uuid.UUID(ws_id_str)

    store_upd = await client.put(
        f"/api/v1/workspaces/{ws_id_str}/carroz/store",
        json={"name": "Garagem Backfill", "slug": f"backfill-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert store_upd.status_code == 200

    src_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={"source_url": "https://pcarveiculos.com.br/Veiculos", "dispatch_now": False},
        headers=headers,
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    # Veículo 1 criado sem fotos (antigo) e com marca em CAIXA ALTA
    v1_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": source_id,
            "external_id": "bf-1",
            "brand": "FIAT",
            "model": "Argo",
            "manufacture_year": 2023,
            "model_year": 2024,
            "asking_price_cents": 7800000,
            "external_url": "https://pcarveiculos.com.br/Veiculo/argo/1/detalhes",
            "photo_urls": [],
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert not v1_mcp.get("isError")
    v1_data = json.loads(v1_mcp["content"][0]["text"])
    assert v1_data["vehicle"]["brand"] == "FIAT"
    assert v1_data["vehicle"]["model"] == "ARGO"
    assert v1_data["photos_failed"] == 0

    # Veículo 2 criado mais recente, mas sem fotos nem external_url (deve ficar atrás após backfill)
    v2_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": source_id,
            "external_id": "bf-2",
            "brand": "byd",
            "model": "Dolphin",
            "manufacture_year": 2024,
            "model_year": 2024,
            "asking_price_cents": 14900000,
            "photo_urls": [],
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert not v2_mcp.get("isError")
    assert json.loads(v2_mcp["content"][0]["text"])["vehicle"]["brand"] == "BYD"

    # Veículo 3 com marca mista/caixa alta repetida (Fiat + CITROEN) para validar facetas sem duplicata
    await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": source_id,
            "external_id": "bf-3",
            "brand": "CITROEN",
            "model": "C3",
            "manufacture_year": 2023,
            "model_year": 2023,
            "asking_price_cents": 6900000,
            "photo_urls": [],
        },
        session=db_session,
        workspace_id=ws_id,
    )

    valid_webp = _make_test_image_bytes(800, 600, "WEBP")

    async def _fake_fetch_page(
        url: str, *, referer: str | None, client: object
    ) -> tuple[str | None, str | None, str | None]:
        _ = (referer, client)
        return (
            '<img src="https://www.autocerto.com/fotos/5717/1/1_0001.jpg" />'
            '<img src="https://www.autocerto.com/fotos/5717/1/1_0002.jpg" />',
            url,
            None,
        )

    async def _fake_download_photo(
        url: str, *, referer: str | None = None, client: object = None, errors_out: list[str] | None = None
    ) -> tuple[bytes, str, str] | None:
        _ = (referer, client, errors_out)
        return (valid_webp, f"{url.rsplit('/', 1)[-1].split('.')[0]}.webp", "image/webp")

    monkeypatch.setattr(carroz_service, "_fetch_external_vehicle_page", _fake_fetch_page)
    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", _fake_download_photo)

    # Rota HTTP de backfill
    bf_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{source_id}/backfill-photos",
        json={"limit": 50},
        headers=headers,
    )
    assert bf_resp.status_code == 200
    bf_json = bf_resp.json()
    assert bf_json["vehicles_scanned"] == 1
    assert bf_json["vehicles_updated"] == 1
    assert bf_json["photos_added"] == 2
    assert bf_json["photos_failed"] == 0

    # Re-execução via MCP confirma idempotência (nenhum veículo com external_url restante sem foto)
    bf_mcp = await execute_slice_tool(
        "backfill_carroz_external_photos",
        {"source_id": source_id, "limit": 50},
        session=db_session,
        workspace_id=ws_id,
    )
    assert not bf_mcp.get("isError")
    assert json.loads(bf_mcp["content"][0]["text"])["vehicles_scanned"] == 0

    # Marketplace público retorna 403; listagem autenticada confirma fotos e marcas normalizadas
    mkt = await client.get("/api/v1/public/carroz/marketplace")
    assert mkt.status_code == 403
    assert mkt.json()["error"] == "CARROZ_PUBLIC_DISABLED"

    veh_list = await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles", headers=headers)
    assert veh_list.status_code == 200
    by_ext_id = {v["external_id"]: v for v in veh_list.json()}
    assert sorted({v["brand"] for v in veh_list.json()}) == ["BYD", "CITROËN", "FIAT"]
    assert by_ext_id["bf-1"]["model"] == "ARGO"
    assert by_ext_id["bf-2"]["model"] == "DOLPHIN"
    assert by_ext_id["bf-3"]["model"] == "C3"
    assert by_ext_id["bf-1"]["cover_photo_url"].startswith(f"/api/v1/workspaces/{ws_id_str}/carroz/photos/")
    assert by_ext_id["bf-2"]["cover_photo_url"] is None


def test_carroz_http_extractor_html_jsonld_and_waf_detection() -> None:
    """UKQ-GWE: Extração HTML + JSON-LD determinística e detecção de WAF/SSRF."""
    with pytest.raises(carroz_extractors.FallbackToAgentRequired):
        carroz_extractors.validate_public_http_url("http://127.0.0.1/interno")

    assert (
        carroz_extractors.detect_waf_block(403, {"server": "cloudflare"}, "Just a moment... cf-turnstile")
        is not None
    )
    assert (
        carroz_extractors.detect_waf_block(202, {"x-amzn-waf-action": "challenge"}, "")
        is not None
    )
    assert carroz_extractors.detect_waf_block(200, {}, "<html><body>Estoque normal</body></html>") is None

    sample_html = """
    <html>
      <head>
        <title>Garagem Modelo | Imperatriz - MA</title>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "ItemList",
          "itemListElement": [
            {
              "@type": "Car",
              "name": "Toyota Corolla XEi 2.0",
              "url": "/veiculos/toyota-corolla-xei-2023-101",
              "vehicleModelDate": 2023,
              "color": "Prata",
              "mileageFromOdometer": {"@type": "QuantitativeValue", "value": "32.500 km"},
              "image": "https://cdn.example-cars.com/corolla-1.jpg",
              "offers": {"@type": "Offer", "price": "134900"}
            }
          ]
        }
        </script>
      </head>
      <body>
        <header>
          <a href="https://wa.me/5599988771122">WhatsApp</a>
          <span>(99) 3524-9900</span>
        </header>
        <article class="vehicle-card">
          <a href="/veiculos/honda-hr-v-touring-2022-202">
            <h3>Honda HR-V Touring</h3>
            <img src="/uploads/hrv-front.jpg" />
            <span>2021/2022</span>
            <span>R$ 149.900,00</span>
            <span>41.000 km</span>
          </a>
        </article>
      </body>
    </html>
    """
    meta = carroz_extractors.extract_store_metadata_from_html(
        sample_html, "https://garagemmodelo.example.com/estoque"
    )
    assert meta.whatsapp == "5599988771122"
    assert meta.city == "Imperatriz"
    assert meta.state == "MA"

    vehicles_jsonld = carroz_extractors.extract_vehicles_from_html(
        sample_html, "https://garagemmodelo.example.com/estoque"
    )
    assert len(vehicles_jsonld) == 1
    assert vehicles_jsonld[0].brand.upper() == "TOYOTA"
    assert vehicles_jsonld[0].model.upper() == "COROLLA"
    assert vehicles_jsonld[0].asking_price_cents > 0

    cards_only_html = """
    <html><body>
      <article class="vehicle-card">
        <a href="/veiculos/honda-hr-v-touring-2022-202">
          <h3>Honda HR-V Touring</h3>
          <img src="https://cdn.example-cars.com/uploads/hrv-front.jpg" />
          <span>2021/2022</span>
          <span>R$ 149.900,00</span>
          <span>41.000 km</span>
        </a>
      </article>
    </body></html>
    """
    vehicles_cards = carroz_extractors.extract_vehicles_from_html(
        cards_only_html, "https://garagemmodelo.example.com/estoque", platform_hint="autocerto"
    )
    assert len(vehicles_cards) == 1
    assert vehicles_cards[0].brand.upper() == "HONDA"
    assert vehicles_cards[0].model.upper() == "HR-V"
    assert vehicles_cards[0].asking_price_cents == 14990000
    assert all(p.startswith("https://") for p in vehicles_cards[0].photo_urls)


@pytest.mark.asyncio
async def test_carroz_worker_http_sync_progress_dedup_and_reconcile(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UKQ-GWE: Worker HTTP grava progresso vivo, deduplica re-envios e reconcilia vendidos."""
    ws_id_str, headers = await _setup_workspace(client, "workerhttp")
    ws_id = uuid.UUID(ws_id_str)

    async def _fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        return (b"\x89PNG\r\n\x1a\nfake-bytes", "foto.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", _fake_download_photo)

    create_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://pcarveiculos.com.br/Veiculos",
            "agent_profile": "agy",
            "auto_sync_daily": False,
            "dispatch_now": True,
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    source_id = uuid.UUID(created["id"])
    assert created["sync_status"] == "queued"
    assert created["sync_engine"] == "worker_http"
    assert created["last_dev_task_id"] is None

    # Deduplicação: novo clique em Sincronizar enquanto queued retorna already_active=True
    dup_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{created['id']}/sync",
        json={"agent_profile": "agy"},
        headers=headers,
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["already_active"] is True
    assert dup_resp.json()["dispatch_status"] == "already_active"

    # Execução determinística no Worker HTTP (2 veículos)
    async def _fake_fetch_two(
        source_url: str,
        platform_hint: str = "generic",
    ) -> carroz_extractors.ExtractedCatalogResult:
        _ = platform_hint
        return carroz_extractors.ExtractedCatalogResult(
            store=carroz_extractors.ExtractedStoreMetadata(
                name="PCar Worker HTTP",
                whatsapp="5599912345678",
                city="Imperatriz",
                state="MA",
            ),
            vehicles=[
                carroz_extractors.ExtractedVehicleItem(
                    external_id="wk-1",
                    brand="Toyota",
                    model="Hilux",
                    version="SRX",
                    manufacture_year=2023,
                    model_year=2024,
                    asking_price_cents=26500000,
                    mileage_km=12000,
                    external_url="https://pcarveiculos.com.br/Veiculos/wk-1",
                    photo_urls=["https://cdn.example-dealer.com/wk-1.jpg"],
                ),
                carroz_extractors.ExtractedVehicleItem(
                    external_id="wk-2",
                    brand="Fiat",
                    model="Toro",
                    version="Volcano",
                    manufacture_year=2022,
                    model_year=2023,
                    asking_price_cents=14200000,
                    mileage_km=29000,
                    external_url="https://pcarveiculos.com.br/Veiculos/wk-2",
                    photo_urls=["https://cdn.example-dealer.com/wk-2.jpg"],
                ),
            ],
            final_url=source_url,
        )

    monkeypatch.setattr(carroz_service, "fetch_and_extract_catalog", _fake_fetch_two)
    result = await carroz_service.run_external_source_worker_sync(db_session, ws_id, source_id)
    assert result["status"] == "synced"
    assert result["sync_status"] == "synced"
    assert result["vehicles_count"] == 2

    list_resp = await client.get(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        headers=headers,
    )
    assert list_resp.status_code == 200
    row = list_resp.json()[0]
    assert row["name"] == "PCar Worker HTTP"
    assert row["sync_status"] == "synced"
    assert row["sync_engine"] == "worker_http"
    assert row["sync_progress_current"] == 2
    assert row["sync_progress_total"] == 2
    assert row["sync_stage"] is None

    # Segunda rodada só com wk-1 marca wk-2 como vendido automaticamente
    async def _fake_fetch_one(
        source_url: str,
        platform_hint: str = "generic",
    ) -> carroz_extractors.ExtractedCatalogResult:
        _ = platform_hint
        return carroz_extractors.ExtractedCatalogResult(
            store=carroz_extractors.ExtractedStoreMetadata(name="PCar Worker HTTP"),
            vehicles=[
                carroz_extractors.ExtractedVehicleItem(
                    external_id="wk-1",
                    brand="Toyota",
                    model="Hilux",
                    version="SRX",
                    manufacture_year=2023,
                    model_year=2024,
                    asking_price_cents=26500000,
                    mileage_km=12000,
                    external_url="https://pcarveiculos.com.br/Veiculos/wk-1",
                    photo_urls=["https://cdn.example-dealer.com/wk-1.jpg"],
                ),
            ],
            final_url=source_url,
        )

    monkeypatch.setattr(carroz_service, "fetch_and_extract_catalog", _fake_fetch_one)
    await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{created['id']}/sync",
        json={"agent_profile": "agy"},
        headers=headers,
    )
    second_res = await carroz_service.run_external_source_worker_sync(db_session, ws_id, source_id)
    assert second_res["marked_sold"] == 1
    assert second_res["vehicles_count"] == 1


@pytest.mark.asyncio
async def test_carroz_worker_waf_and_fallback_to_agent(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UKQ-GWE: WAF marca blocked_waf sem gastar Agêntico; catálogo vazio faz fallback automático."""
    ws_id_str, headers = await _setup_workspace(client, "fallback")

    waf_src = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://autoforte.com.br/multipla",
            "agent_profile": "agy",
            "dispatch_now": True,
        },
        headers=headers,
    )
    assert waf_src.status_code == 201
    waf_id = uuid.UUID(waf_src.json()["id"])

    async def _raise_waf(
        source_url: str,
        platform_hint: str = "generic",
    ) -> carroz_extractors.ExtractedCatalogResult:
        _ = (source_url, platform_hint)
        raise carroz_extractors.WafBlockedError("Cloudflare Turnstile (HTTP 403)")

    monkeypatch.setattr(carroz_service, "fetch_and_extract_catalog", _raise_waf)
    waf_result = await carroz_service.run_external_source_worker_sync(
        db_session, uuid.UUID(ws_id_str), waf_id
    )
    assert waf_result["status"] == "blocked_waf"

    srcs_after_waf = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources", headers=headers)
    ).json()
    assert srcs_after_waf[0]["sync_status"] == "blocked_waf"
    assert srcs_after_waf[0]["last_dev_task_id"] is None

    # Fallback para Agêntico quando HTTP retorna 0 veículos sem WAF
    fb_src = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://lojajs.com.br/Veiculos",
            "agent_profile": "claude",
            "dispatch_now": True,
        },
        headers=headers,
    )
    assert fb_src.status_code == 201
    fb_id = uuid.UUID(fb_src.json()["id"])

    async def _raise_fallback(
        source_url: str,
        platform_hint: str = "generic",
    ) -> carroz_extractors.ExtractedCatalogResult:
        _ = (source_url, platform_hint)
        raise carroz_extractors.FallbackToAgentRequired("SPA sem JSON-LD nem cards")

    monkeypatch.setattr(carroz_service, "fetch_and_extract_catalog", _raise_fallback)
    fb_result = await carroz_service.run_external_source_worker_sync(
        db_session, uuid.UUID(ws_id_str), fb_id
    )
    assert fb_result["status"] == "fallback_agentic"
    assert fb_result["dev_task_code"] is not None

    fb_list = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources", headers=headers)
    ).json()
    fb_row = next(item for item in fb_list if item["id"] == str(fb_id))
    assert fb_row["sync_engine"] == "agentic"
    assert fb_row["sync_status"] == "queued"
    assert fb_row["last_dev_task_id"] is not None


@pytest.mark.asyncio
async def test_carroz_cancel_sync_timeout_sweep_and_fail_dev_task_sync(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UKQ-GWE: Cancelar/Destravar limpa fila e libera próximo; falha no Agêntico ou timeout Worker marca error."""
    from datetime import UTC, datetime, timedelta

    from src.slices.carroz.models import CarrozExternalSource
    from src.slices.dev_tasks import service as dev_tasks_service
    from src.slices.dev_tasks.models import DevTaskStatus

    ws_id_str, headers = await _setup_workspace(client, "cancelsync")
    ws_id = uuid.UUID(ws_id_str)

    # Fonte genérica enviada para fila do Agêntico (prefer_agent=True)
    s1 = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://vitrine-generica-1.example.com/estoque",
            "agent_profile": "agy",
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert s1.status_code == 201
    s1_sync = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{s1.json()['id']}/sync",
        json={"agent_profile": "agy", "prefer_agent": True},
        headers=headers,
    )
    assert s1_sync.status_code == 200
    s1_data = s1_sync.json()["source"]
    assert s1_data["sync_engine"] == "agentic"
    assert s1_data["last_dev_task_id"] is not None

    # Telemetria de fila no GET
    list_before = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources", headers=headers)
    ).json()
    assert list_before[0]["last_dev_task_status"] == "planned"
    assert list_before[0]["queue_position"] == 1

    # Operador aciona Cancelar / Destravar via endpoint
    cancel_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{s1_data['id']}/cancel-sync",
        headers=headers,
    )
    assert cancel_resp.status_code == 200
    cancel_data = cancel_resp.json()
    assert cancel_data["source"]["sync_status"] == "error"
    assert cancel_data["cancelled_dev_task_code"] == s1_data["last_dev_task_code"]

    t1 = await db_session.get(DevTask, uuid.UUID(s1_data["last_dev_task_id"]))
    assert t1 is not None
    assert t1.status == DevTaskStatus.CANCELLED.value

    # fail_dev_task em tarefa de vitrine atualiza CarrozExternalSource.sync_status = "error"
    s2 = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://vitrine-generica-2.example.com/estoque",
            "agent_profile": "agy",
            "dispatch_now": False,
        },
        headers=headers,
    )
    s2_sync = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{s2.json()['id']}/sync",
        json={"agent_profile": "agy", "prefer_agent": True},
        headers=headers,
    )
    assert s2_sync.status_code == 200
    s2_id = uuid.UUID(s2_sync.json()["source"]["id"])
    t2_id = uuid.UUID(s2_sync.json()["source"]["last_dev_task_id"])
    t2 = await db_session.get(DevTask, t2_id)
    assert t2 is not None
    t2.status = DevTaskStatus.IN_PROGRESS.value
    await db_session.flush()

    await dev_tasks_service.fail_dev_task(
        db_session,
        ws_id,
        t2.id,
        reason="Timeout simulado 20 min",
        is_blocked=True,
    )
    s2_orm = await db_session.get(CarrozExternalSource, s2_id)
    assert s2_orm is not None
    assert s2_orm.sync_status == "error"
    assert "Timeout simulado 20 min" in (s2_orm.sync_error or "")

    # Sweep de timeout de Worker HTTP (> 5 min sem heartbeat) destrava fonte travada
    s3 = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://pcarveiculos2.com.br/Veiculos",
            "agent_profile": "agy",
            "dispatch_now": True,
        },
        headers=headers,
    )
    s3_id = uuid.UUID(s3.json()["id"])
    s3_orm = await db_session.get(CarrozExternalSource, s3_id)
    assert s3_orm is not None
    s3_orm.sync_status = "running"
    s3_orm.sync_engine = "worker_http"
    stale_at = datetime.now(UTC) - timedelta(minutes=7)
    s3_orm.sync_started_at = stale_at
    s3_orm.sync_heartbeat_at = stale_at
    await db_session.flush()

    _ = monkeypatch
    swept = await carroz_service.sweep_stalled_worker_external_syncs(db_session)
    assert swept >= 1
    await db_session.refresh(s3_orm)
    assert s3_orm.sync_status == "error"
    assert "Tempo limite" in (s3_orm.sync_error or "")


@pytest.mark.asyncio
async def test_carroz_own_stock_external_source_dedup_and_status_protection(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """N25-S2B: Vitrine externa marcada como is_own_stock alimenta Estoque Próprio com dedup e proteção de venda."""
    ws_id_str, headers = await _setup_workspace(client, "ownstock")
    ws_id = uuid.UUID(ws_id_str)

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        return (b"\x89PNG\r\n\x1a\nfake-image-bytes", "foto.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    # 1. Criar vitrine própria (is_own_stock=True) e vitrine parceira (is_own_stock=False)
    own_src_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://zucatelli.example.com/estoque",
            "name": "Zucatelli Veículos",
            "is_own_stock": True,
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert own_src_resp.status_code == 201
    own_src = own_src_resp.json()
    assert own_src["is_own_stock"] is True

    partner_src_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://parceiro.example.com/estoque",
            "name": "Parceiro Externo",
            "is_own_stock": False,
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert partner_src_resp.status_code == 201
    partner_src = partner_src_resp.json()
    assert partner_src["is_own_stock"] is False

    # 2. Veículo manual em preparação com placa completa + dados internos (custo, FIPE, RENAVAM, chassi)
    manual_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles",
        json={
            "status": "preparation",
            "brand": "Honda",
            "model": "HR-V",
            "manufacture_year": 2022,
            "model_year": 2022,
            "plate": "ABC-1D23",
            "renavam": "12345678901",
            "chassis": "9BWZZZ377VT004251",
            "fipe_code": "014099-6",
            "fipe_price_cents": 13500000,
            "asking_price_cents": 13200000,
            "acquisition_cost_cents": 11500000,
        },
        headers=headers,
    )
    assert manual_resp.status_code == 201
    manual_id = manual_resp.json()["id"]

    # Veículo manual com placa parcial/mascarada não deve sofrer merge indevido
    masked_manual_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles",
        json={
            "status": "available",
            "brand": "Fiat",
            "model": "Pulse",
            "manufacture_year": 2023,
            "model_year": 2023,
            "plate": "***1234",
            "asking_price_cents": 9900000,
            "acquisition_cost_cents": 8500000,
        },
        headers=headers,
    )
    assert masked_manual_resp.status_code == 201

    # 3. Sync da vitrine própria: faz merge por placa ABC1D23 preservando dados internos e status preparation
    merged_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": own_src["id"],
            "external_id": "zuc-101",
            "brand": "Honda",
            "model": "HR-V",
            "version": "EXL",
            "manufacture_year": 2022,
            "model_year": 2022,
            "plate": "ABC1D23",
            "asking_price_cents": 13490000,
            "mileage_km": 24000,
            "photo_urls": ["https://cdn.example.com/hrv1.jpg"],
        },
        session=db_session,
        workspace_id=ws_id,
    )
    merged_data = json.loads(merged_mcp["content"][0]["text"])
    assert merged_data["created"] is False
    assert merged_data["vehicle"]["id"] == manual_id
    assert merged_data["vehicle"]["status"] == "preparation"
    assert merged_data["vehicle"]["acquisition_cost_cents"] == 11500000
    assert merged_data["vehicle"]["fipe_code"] == "014099-6"
    assert merged_data["vehicle"]["renavam"] == "12345678901"
    assert merged_data["vehicle"]["chassis"] == "9BWZZZ377VT004251"
    assert merged_data["vehicle"]["asking_price_cents"] == 13490000
    assert merged_data["vehicle"]["is_own_stock"] is True
    assert merged_data["vehicle"]["external_source_summary"]["is_own_stock"] is True

    # Sync com placa parcial não casa com masked_manual_resp -> cria veículo próprio novo
    masked_ext_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": own_src["id"],
            "external_id": "zuc-102",
            "brand": "Fiat",
            "model": "Pulse",
            "manufacture_year": 2023,
            "model_year": 2023,
            "plate": "***1234",
            "asking_price_cents": 10100000,
        },
        session=db_session,
        workspace_id=ws_id,
    )
    masked_ext_data = json.loads(masked_ext_mcp["content"][0]["text"])
    assert masked_ext_data["created"] is True
    assert masked_ext_data["vehicle"]["id"] != masked_manual_resp.json()["id"]
    zuc_102_id = masked_ext_data["vehicle"]["id"]

    # Sync de veículo em vitrine parceira
    partner_mcp = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": partner_src["id"],
            "external_id": "par-201",
            "brand": "Toyota",
            "model": "Corolla",
            "manufacture_year": 2023,
            "model_year": 2023,
            "asking_price_cents": 14000000,
        },
        session=db_session,
        workspace_id=ws_id,
    )
    partner_veh = json.loads(partner_mcp["content"][0]["text"])["vehicle"]
    assert partner_veh["is_own_stock"] is False

    # 4. Filtros origin=own vs origin=external e alternância dinâmica de is_own_stock
    own_list = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles?origin=own",
            headers=headers,
        )
    ).json()
    own_ids = {v["id"] for v in own_list}
    assert manual_id in own_ids
    assert zuc_102_id in own_ids
    assert partner_veh["id"] not in own_ids
    assert all(v["is_own_stock"] is True for v in own_list)

    ext_list = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles?origin=external",
            headers=headers,
        )
    ).json()
    assert [v["id"] for v in ext_list] == [partner_veh["id"]]
    assert ext_list[0]["is_own_stock"] is False

    # Alternar parceiro -> Estoque Próprio tem efeito imediato
    toggle_on = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{partner_src['id']}",
        json={"is_own_stock": True},
        headers=headers,
    )
    assert toggle_on.status_code == 200
    assert toggle_on.json()["is_own_stock"] is True

    own_after_toggle = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles?origin=own",
            headers=headers,
        )
    ).json()
    assert partner_veh["id"] in {v["id"] for v in own_after_toggle}

    toggle_off = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{partner_src['id']}",
        json={"is_own_stock": False},
        headers=headers,
    )
    assert toggle_off.status_code == 200
    assert toggle_off.json()["is_own_stock"] is False

    # 5. Proteção de status: reserved permanece reserved; sold com CarrozSale não reabre;
    #    sold sem CarrozSale (baixa por reconcile) reabre se voltar ao site.
    res_upd = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{zuc_102_id}",
        json={"status": "reserved"},
        headers=headers,
    )
    assert res_upd.status_code == 200

    res_sync = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": own_src["id"],
            "external_id": "zuc-102",
            "brand": "Fiat",
            "model": "Pulse",
            "manufacture_year": 2023,
            "model_year": 2023,
            "asking_price_cents": 10050000,
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert json.loads(res_sync["content"][0]["text"])["vehicle"]["status"] == "reserved"

    # Fechar venda do manual_id (zuc-101)
    sell_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{manual_id}/sell",
        json={
            "buyer_name": "Cliente Zucatelli",
            "buyer_phone": "99988887777",
            "sale_price_cents": 13400000,
            "commission_cents": 150000,
            "payment_method": "pix",
        },
        headers=headers,
    )
    assert sell_resp.status_code == 201

    # Nova sincronização com zuc-101 ainda no site NÃO reabre veículo vendido no Carroz
    sold_resync = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": own_src["id"],
            "external_id": "zuc-101",
            "brand": "Honda",
            "model": "HR-V",
            "manufacture_year": 2022,
            "model_year": 2022,
            "asking_price_cents": 13490000,
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert json.loads(sold_resync["content"][0]["text"])["vehicle"]["status"] == "sold"

    # Reconcile removendo zuc-102 (sem CarrozSale) dá baixa automática (sold)
    await execute_slice_tool(
        "reconcile_carroz_external_source",
        {
            "source_id": own_src["id"],
            "seen_external_ids": ["zuc-101"],
            "complete_scan": True,
            "sync_status": "synced",
        },
        session=db_session,
        workspace_id=ws_id,
    )
    after_rec = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{zuc_102_id}",
            headers=headers,
        )
    ).json()
    assert after_rec["status"] == "sold"

    # Se zuc-102 voltar ao site (sem CarrozSale), reabre como available
    reappear = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": own_src["id"],
            "external_id": "zuc-102",
            "brand": "Fiat",
            "model": "Pulse",
            "manufacture_year": 2023,
            "model_year": 2023,
            "asking_price_cents": 10050000,
        },
        session=db_session,
        workspace_id=ws_id,
    )
    assert json.loads(reappear["content"][0]["text"])["vehicle"]["status"] == "available"


def test_carroz_platform_extractors_autocerto_multipla_and_placeholders() -> None:
    """WTY-A9K: Parsers dedicados AutoCerto/Múltipla extraem IDs numéricos exatos e ignoram placeholders."""
    autocerto_html = """
    <html><body>
      <div class="result-item">
        <div class="result-item-image">
          <a href="/Veiculo/song-pro-1.5-dm-i/5678787/detalhes">
            <img src="https://www.autocerto.com/fotos/6657/5678787/1_045401.jpg" alt="BYD SONG PRO" />
          </a>
        </div>
        <div class="result-item-in">
          <div class="vehicle-brand-row">
            <img src="https://www.autocerto.com/fabricantes/byd.webp" class="vehicle-brand-logo" />
            <span class="vehicle-brand-text">
              <strong class="vehicle-brand-model">SONG PRO</strong>
              <small class="vehicle-brand-name">BYD</small>
            </span>
          </div>
          <h4 class="result-item-sub-title">1.5 DM-I HÍBRIDO GS AUTOMÁTICO</h4>
          <div class="vehicle-card-specs">
            <span class="vc-spec"><em class="vc-spec-txt"><small>Combustível</small><strong>Gasolina e Elétrico</strong></em></span>
            <span class="vc-spec"><em class="vc-spec-txt"><small>Câmbio</small><strong>Automático</strong></em></span>
            <span class="vc-spec"><em class="vc-spec-txt"><small>Km</small><strong>29.000 km</strong></em></span>
            <span class="vc-spec"><em class="vc-spec-txt"><small>Ano</small><strong>2024/2025</strong></em></span>
            <span class="vc-spec"><em class="vc-spec-txt"><small>Cor</small><strong>Cinza</strong></em></span>
          </div>
        </div>
        <div class="result-item-cont">
          <div class="price"><small>R$ </small>161.990,00</div>
        </div>
      </div>
      <div class="result-item">
        <div class="result-item-image">
          <a href="/Veiculo/onix-1.0-turbo/5893693/detalhes">
            <img src="https://www.autocerto.com/images/emBreve.jpg" alt="CHEVROLET ONIX" />
          </a>
        </div>
        <div class="result-item-in">
          <div class="vehicle-brand-row">
            <span class="vehicle-brand-text">
              <strong class="vehicle-brand-model">ONIX</strong>
              <small class="vehicle-brand-name">CHEVROLET</small>
            </span>
          </div>
          <h4 class="result-item-sub-title">1.0 TURBO LT</h4>
          <div class="vehicle-card-specs">
            <span class="vc-spec"><em class="vc-spec-txt"><small>Km</small><strong>45.000 km</strong></em></span>
            <span class="vc-spec"><em class="vc-spec-txt"><small>Ano</small><strong>2020/2020</strong></em></span>
          </div>
        </div>
        <div class="result-item-cont">
          <div class="price"><small>R$ </small>60.990,00</div>
        </div>
      </div>
      <div class="result-item">
        <div class="result-item-image">
          <a href="/Veiculo/xtz-250-lander-249cc/5734009/detalhes">
            <img src="https://www.autocerto.com/fotos/" alt="YAMAHA XTZ 250 LANDER" />
          </a>
        </div>
        <div class="result-item-in">
          <div class="vehicle-brand-row">
            <span class="vehicle-brand-text">
              <strong class="vehicle-brand-model">XTZ 250 LANDER 249CC</strong>
              <small class="vehicle-brand-name">YAMAHA</small>
            </span>
          </div>
          <div class="vehicle-card-specs">
            <span class="vc-spec"><em class="vc-spec-txt"><small>Ano</small><strong>2023/2023</strong></em></span>
          </div>
        </div>
        <div class="result-item-cont">
          <div class="price"><small>R$ </small>24.990,00</div>
        </div>
      </div>
    </body></html>
    """
    ac_items = carroz_extractors.extract_vehicles_from_html(
        autocerto_html, "https://zucatelliveiculositz.com/Veiculos", platform_hint="autocerto"
    )
    assert len(ac_items) == 3
    assert [i.external_id for i in ac_items] == ["5678787", "5893693", "5734009"]
    assert ac_items[0].brand == "BYD"
    assert ac_items[0].model == "SONG PRO"
    assert ac_items[0].asking_price_cents == 16199000
    assert ac_items[0].mileage_km == 29000
    assert ac_items[0].model_year == 2025
    assert ac_items[0].color == "Cinza"
    assert ac_items[0].photo_urls == ["https://www.autocerto.com/fotos/6657/5678787/1_045401.jpg"]
    # emBreve.jpg e /fotos/ vazio são descartados
    assert ac_items[1].photo_urls == []
    assert ac_items[2].photo_urls == []
    assert ac_items[2].vehicle_type == "motos"

    assert carroz_service._is_ignored_image_url("https://www.autocerto.com/images/emBreve.jpg")
    assert carroz_service._is_ignored_image_url("https://www.autocerto.com/fotos/")

    multipla_html = """
    <html><body>
      <a class="fav" data-id="7811665" data-description="JEEP RENEGADE SPORT T270"
         data-link="/carros/Jeep/Renegade/Sport-T270/Jeep-Renegade-Sport-T270-2022-Imperatriz-Maranhao-7811665.html"
         data-imglink="https://s3.carro57.com.br/FC/10862/7811665_2_M_da5ff75a8a.jpeg"
         data-price="98.990,00" data-year="2022" data-km="77.800" data-fuel="FLEX"></a>
    </body></html>
    """
    m_items = carroz_extractors.extract_vehicles_from_html(
        multipla_html, "https://mitsuruveiculos.com.br/multipla", platform_hint="multipla"
    )
    assert len(m_items) == 1
    assert m_items[0].external_id == "7811665"
    assert m_items[0].brand == "JEEP"
    assert m_items[0].model == "RENEGADE"
    assert m_items[0].asking_price_cents == 9899000
    assert m_items[0].mileage_km == 77800
    assert m_items[0].fuel == "FLEX"

    deduped = carroz_extractors._dedupe_carro57_urls(
        [
            "https://s3.carro57.com.br/FC/10862/7811665_0_V_abc.jpeg",
            "https://s3.carro57.com.br/FC/10862/7811665_0_W_abc.jpeg",
            "https://s3.carro57.com.br/FC/10862/7811665_1_V_def.jpeg",
        ]
    )
    assert deduped == [
        "https://s3.carro57.com.br/FC/10862/7811665_0_W_abc.jpeg",
        "https://s3.carro57.com.br/FC/10862/7811665_1_V_def.jpeg",
    ]


@pytest.mark.asyncio
async def test_carroz_autoconf_api_stock_manual_photo_preservation_and_mass_drop_guard(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WTY-A9K: AutoConf /api/stock paginado, preservação de fotos/capa manuais e trava anti-baixa-em-massa."""
    import httpx

    # 1. Extrator AutoConf via /api/stock paginado
    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/estoque/":
            return httpx.Response(200, text="<html><head><title>Imperatriz Veículos</title></head></html>")
        if request.url.path == "/api/stock":
            page = request.url.params.get("pagina", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json={
                        "pagina": 1,
                        "total_paginas": 2,
                        "data": [
                            {
                                "id": 1185754,
                                "marca_nome": "GM - Chevrolet",
                                "marca_apelido": "Chevrolet",
                                "marca_slug": "gm-chevrolet",
                                "modelopai_nome": "Onix",
                                "modelo_nome": "Onix Activ 1.4",
                                "modelo_slug": "onix-activ-1-4",
                                "tipo_slug": "carros",
                                "anofabricacao": "2019",
                                "anomodelo": "2019",
                                "km": 42000,
                                "valorvenda": "69900.00",
                                "fotos": [
                                    {"url": "https://assets.autoconf.net.br/sites/site-001/vehicle-placeholder.svg"},
                                    {"url": "https://autoconf-production.s3.amazonaws.com/veiculos/fotos/1185754/f1.jpg"},
                                ],
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "pagina": 2,
                    "total_paginas": 2,
                    "data": [
                        {
                            "id": 987440,
                            "marca_nome": "BYD",
                            "marca_slug": "byd",
                            "modelopai_nome": "Dolphin",
                            "modelo_nome": "Dolphin GS",
                            "modelo_slug": "dolphin-gs",
                            "tipo_slug": "carros",
                            "anofabricacao": "2024",
                            "anomodelo": "2024",
                            "km": 1200,
                            "valorvenda": "149900.00",
                            "foto": "https://autoconf-production.s3.amazonaws.com/veiculos/fotos/987440/d1.jpg",
                        }
                    ],
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(carroz_extractors.socket, "getaddrinfo", lambda *_args, **_kw: [(2, 1, 6, "", ("93.184.216.34", 0))])
    async with httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler)) as mock_client:
        cat = await carroz_extractors.fetch_and_extract_catalog(
            "https://imperatrizveiculoss.com.br/estoque/",
            "autoconf",
            client=mock_client,
        )
    assert len(cat.vehicles) == 2
    assert cat.vehicles[0].external_id == "1185754"
    assert cat.vehicles[0].brand == "Chevrolet"
    assert cat.vehicles[0].photo_urls == [
        "https://autoconf-production.s3.amazonaws.com/veiculos/fotos/1185754/f1.jpg"
    ]
    assert cat.vehicles[1].external_id == "987440"
    assert cat.vehicles[1].photo_urls == [
        "https://autoconf-production.s3.amazonaws.com/veiculos/fotos/987440/d1.jpg"
    ]

    # 2. Preservação de foto e capa manual quando vitrine sincronizar fotos novas depois
    ws_id_str, headers = await _setup_workspace(client, "photoguard")
    ws_id = uuid.UUID(ws_id_str)

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        return (b"\x89PNG\r\n\x1a\nfake-bytes", "ext.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    src_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://zucatelli-guard.example.com/Veiculos",
            "is_own_stock": True,
            "dispatch_now": False,
        },
        headers=headers,
    )
    src_id = src_resp.json()["id"]

    # Cria 10 veículos na vitrine (sem foto no 1º veículo inicialmente)
    veh_ids: list[str] = []
    for idx in range(1, 11):
        res = await execute_slice_tool(
            "upsert_carroz_external_vehicle",
            {
                "source_id": src_id,
                "external_id": f"ext-{idx}",
                "brand": "Fiat",
                "model": f"Argo {idx}",
                "manufacture_year": 2024,
                "model_year": 2024,
                "asking_price_cents": 7000000,
                "photo_urls": [] if idx == 1 else [f"https://cdn.example.com/v{idx}.jpg"],
            },
            session=db_session,
            workspace_id=ws_id,
        )
        veh_ids.append(json.loads(res["content"][0]["text"])["vehicle"]["id"])

    # Equipe sobe foto manual e marca como capa no ext-1
    manual_upload = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{veh_ids[0]}/photos",
        data={"is_cover": "true"},
        files={"file": ("manual_cover.png", b"\x89PNG\r\n\x1a\nmanual", "image/png")},
        headers=headers,
    )
    assert manual_upload.status_code == 201
    manual_photo_id = manual_upload.json()["id"]

    # Depois o sistema antigo publica 2 fotos -> deve complementar sem apagar nem trocar a capa manual
    res_sync_photos = await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": src_id,
            "external_id": "ext-1",
            "brand": "Fiat",
            "model": "Argo 1",
            "manufacture_year": 2024,
            "model_year": 2024,
            "asking_price_cents": 7100000,
            "photo_urls": [
                "https://cdn.example.com/ext1_a.jpg",
                "https://cdn.example.com/ext1_b.jpg",
            ],
        },
        session=db_session,
        workspace_id=ws_id,
    )
    synced_veh = json.loads(res_sync_photos["content"][0]["text"])["vehicle"]
    assert len(synced_veh["photos"]) == 3
    cover_photos = [p for p in synced_veh["photos"] if p["is_cover"]]
    assert len(cover_photos) == 1
    assert cover_photos[0]["id"] == manual_photo_id

    # 3. Trava anti-baixa-em-massa: 10 ativos com apenas 2 vistos (80% de queda >= 70%) bloqueia
    blocked_rec = json.loads(
        (
            await execute_slice_tool(
                "reconcile_carroz_external_source",
                {
                    "source_id": src_id,
                    "seen_external_ids": ["ext-1", "ext-2"],
                    "complete_scan": True,
                    "sync_status": "synced",
                },
                session=db_session,
                workspace_id=ws_id,
            )
        )["content"][0]["text"]
    )
    assert blocked_rec["mass_drop_blocked"] is True
    assert blocked_rec["marked_sold"] == 0
    assert blocked_rec["sync_status"] == "error"
    assert blocked_rec["vehicles_count"] == 10

    # Queda normal (9 vistos, 1 vendido = 10% < 70%) dá baixa normalmente
    normal_rec = json.loads(
        (
            await execute_slice_tool(
                "reconcile_carroz_external_source",
                {
                    "source_id": src_id,
                    "seen_external_ids": [f"ext-{i}" for i in range(1, 10)],
                    "complete_scan": True,
                    "sync_status": "synced",
                },
                session=db_session,
                workspace_id=ws_id,
            )
        )["content"][0]["text"]
    )
    assert normal_rec["mass_drop_blocked"] is False
    assert normal_rec["marked_sold"] == 1
    assert normal_rec["sync_status"] == "synced"
    assert normal_rec["vehicles_count"] == 9


def test_feed_parsers_xml_carro57_webmotors_meta_and_json() -> None:
    """HFS-GLA: Parser genérico XML/JSON aceita formatos automotivos BR, deduplica Carro57 e filtra placeholders."""
    xml_carro57 = """<?xml version="1.0" encoding="utf-8"?>
    <estoque>
      <loja>
        <nome>Meta Veículos</nome>
        <cidade>Imperatriz</cidade>
        <estado>ma</estado>
      </loja>
      <veiculo>
        <id>8405081</id>
        <marca>VOLKSWAGEN</marca>
        <modelo>NIVUS</modelo>
        <versao>Comfortline 200 TSI</versao>
        <ano_fabricacao>2025</ano_fabricacao>
        <ano_modelo>2026</ano_modelo>
        <preco>R$ 134.900,00</preco>
        <km>12.500 km</km>
        <cor>Cinza</cor>
        <combustivel>Flex</combustivel>
        <cambio>Automático</cambio>
        <url>https://www.metaveiculositz.com.br/carros/Volkswagen/Nivus/8405081.html</url>
        <fotos>
          <foto>https://s3.carro57.com.br/FC/11717/8405081_0_V_abc.jpeg</foto>
          <foto>https://s3.carro57.com.br/FC/11717/8405081_0_W_abc.jpeg</foto>
          <foto>https://s3.carro57.com.br/FC/11717/emBreve.jpg</foto>
          <item>https://s3.carro57.com.br/FC/11717/8405081_1_G_def.jpeg</item>
        </fotos>
      </veiculo>
    </estoque>
    """
    res_c57, fmt_c57 = carroz_extractors.parse_feed_content(
        xml_carro57,
        "https://feeds.example.com/carro57.xml",
        content_type="application/xml",
    )
    assert fmt_c57 == "xml_feed"
    assert res_c57.store.name == "Meta Veículos"
    assert res_c57.store.state == "MA"
    assert len(res_c57.vehicles) == 1
    v1 = res_c57.vehicles[0]
    assert v1.external_id == "8405081"
    assert v1.brand == "VOLKSWAGEN"
    assert v1.model == "NIVUS"
    assert v1.asking_price_cents == 13490000
    assert v1.mileage_km == 12500
    assert v1.photo_urls == [
        "https://s3.carro57.com.br/FC/11717/8405081_0_W_abc.jpeg",
        "https://s3.carro57.com.br/FC/11717/8405081_1_G_def.jpeg",
    ]

    xml_meta_catalog = """<?xml version="1.0" encoding="UTF-8"?>
    <listings>
      <listing>
        <vehicle_id>M-901</vehicle_id>
        <make>HYUNDAI</make>
        <model>HB20 1.0 Comfort</model>
        <year>2025</year>
        <price>84900.00 BRL</price>
        <mileage><value>18000</value></mileage>
        <url>https://www.metaveiculositz.com.br/carros/hyundai-hb20-901.html</url>
        <image_link>https://s3.carro57.com.br/FC/11717/901_0_G.jpg</image_link>
        <additional_image_link>https://s3.carro57.com.br/FC/11717/901_1_G.jpg, https://s3.carro57.com.br/FC/11717/sem-foto.png</additional_image_link>
      </listing>
    </listings>
    """
    res_meta, fmt_meta = carroz_extractors.parse_feed_content(
        xml_meta_catalog,
        "https://feeds.example.com/meta.xml",
    )
    assert fmt_meta == "xml_feed"
    assert len(res_meta.vehicles) == 1
    assert res_meta.vehicles[0].external_id == "M-901"
    assert res_meta.vehicles[0].model == "HB20"
    assert res_meta.vehicles[0].version == "1.0 Comfort"
    assert res_meta.vehicles[0].asking_price_cents == 8490000
    assert res_meta.vehicles[0].mileage_km == 18000
    assert len(res_meta.vehicles[0].photo_urls) == 2

    json_payload = json.dumps(
        {
            "loja": {"nome": "Revenda JSON", "cidade": "São Luís", "uf": "MA"},
            "data": {
                "items": [
                    {
                        "codigo": "J-77",
                        "titulo": "Toyota Corolla Cross XRE",
                        "ano_fabricacao": 2023,
                        "ano_modelo": 2024,
                        "preco": 162500.5,
                        "km": "22.100",
                        "fotos": [{"url": "https://cdn.example.com/j77_1.jpg"}],
                    }
                ]
            },
        }
    )
    res_json, fmt_json = carroz_extractors.parse_feed_content(
        json_payload,
        "https://feeds.example.com/estoque.json",
    )
    assert fmt_json == "json_feed"
    assert res_json.store.name == "Revenda JSON"
    assert res_json.vehicles[0].external_id == "J-77"
    assert res_json.vehicles[0].asking_price_cents == 16250050
    assert res_json.vehicles[0].mileage_km == 22100
    assert res_json.vehicles[0].photo_urls == ["https://cdn.example.com/j77_1.jpg"]


def test_feed_parser_rejects_xxe_and_html_challenge() -> None:
    """HFS-GLA: Bloqueia DOCTYPE/ENTITY (XXE) e HTML disfarçado de feed."""
    xxe_xml = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><estoque/>'
    with pytest.raises(carroz_extractors.FeedExtractionError, match="DOCTYPE/ENTITY"):
        carroz_extractors.parse_feed_content(xxe_xml, "https://feeds.example.com/xxe.xml")

    with pytest.raises(carroz_extractors.FeedExtractionError, match="HTML"):
        carroz_extractors.parse_feed_content("<!DOCTYPE html><html><body>WAF</body></html>", "https://feeds.example.com/feed.xml")


@pytest.mark.asyncio
async def test_carroz_feed_url_test_preview_sync_priority_and_unblock_waf(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HFS-GLA: test-feed pré-visualiza sem gravar; salvar feed_url libera blocked_waf e prioriza feed no Sync."""
    ws_id_str, headers = await _setup_workspace(client, "feedflow")
    ws_id = uuid.UUID(ws_id_str)

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        return (b"\x89PNG\r\n\x1a\nfeed-photo", "foto.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    # Cadastra vitrine com platform_hint unknown/multipla e marca blocked_waf
    src_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.metaveiculositz.com.br/multipla",
            "name": "Meta Veículos",
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert src_resp.status_code == 201
    src_id = src_resp.json()["id"]
    src_uuid = uuid.UUID(src_id)

    # Garante um veículo pré-existente com mesmo external_id para testar upsert sem duplicação
    await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": src_id,
            "external_id": "8405081",
            "brand": "VOLKSWAGEN",
            "model": "NIVUS",
            "manufacture_year": 2025,
            "model_year": 2026,
            "asking_price_cents": 13000000,
            "photo_urls": ["https://s3.carro57.com.br/FC/11717/8405081_0_G_old.jpeg"],
        },
        session=db_session,
        workspace_id=ws_id,
    )

    patch_waf = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}",
        json={"sync_status": "blocked_waf", "sync_error": "AWS WAF"},
        headers=headers,
    )
    assert patch_waf.status_code == 200
    assert patch_waf.json()["sync_status"] == "blocked_waf"

    # Rejeita SSRF em feed_url
    bad_patch = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}",
        json={"feed_url": "http://127.0.0.1/interno.xml"},
        headers=headers,
    )
    assert bad_patch.status_code == 422

    sample_catalog = carroz_extractors.ExtractedCatalogResult(
        store=carroz_extractors.ExtractedStoreMetadata(name="Meta Veículos"),
        vehicles=[
            carroz_extractors.ExtractedVehicleItem(
                external_id="8405081",
                brand="VOLKSWAGEN",
                model="NIVUS",
                version="Comfortline",
                manufacture_year=2025,
                model_year=2026,
                asking_price_cents=13290000,
                mileage_km=9500,
                external_url="https://www.metaveiculositz.com.br/carros/nivus-8405081.html",
                photo_urls=["https://s3.carro57.com.br/FC/11717/8405081_0_G_new.jpeg"],
            ),
            carroz_extractors.ExtractedVehicleItem(
                external_id="8675296",
                brand="FIAT",
                model="MOBI",
                version="Like",
                manufacture_year=2025,
                model_year=2025,
                asking_price_cents=6890000,
                mileage_km=4200,
                external_url="https://www.metaveiculositz.com.br/carros/mobi-8675296.html",
                photo_urls=[],
            ),
        ],
        final_url="https://integracao.example-feeds.com.br/meta.xml",
    )

    async def _fake_fetch_feed(feed_url: str) -> tuple[carroz_extractors.ExtractedCatalogResult, str]:
        assert "meta.xml" in feed_url
        return sample_catalog, "xml_feed"

    async def _fail_if_html_called(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Não deve consultar HTML de source_url quando feed_url está configurado.")

    monkeypatch.setattr(carroz_service, "fetch_and_extract_feed", _fake_fetch_feed)
    monkeypatch.setattr(carroz_service, "fetch_and_extract_catalog", _fail_if_html_called)
    monkeypatch.setattr("src.slices.carroz.extractors.socket.getaddrinfo", lambda *_a, **_kw: [])

    # 1. Testar Feed antes de salvar (não grava veículos nem altera status da vitrine)
    test_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}/test-feed",
        json={"feed_url": "https://integracao.example-feeds.com.br/meta.xml"},
        headers=headers,
    )
    assert test_resp.status_code == 200
    preview = test_resp.json()
    assert preview["detected_format"] == "xml_feed"
    assert preview["vehicles_found"] == 2
    assert preview["vehicles_with_photos"] == 1
    assert preview["total_photos"] == 1
    assert "sem URL de foto" in (preview["warning"] or "")
    assert len(preview["sample"]) == 2

    # Vitrine continua intacta (blocked_waf, 1 veículo)
    src_check = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources", headers=headers)
    ).json()[0]
    assert src_check["sync_status"] == "blocked_waf"
    assert src_check["vehicles_count"] == 1

    # 2. Salvar feed_url e auto_sync_daily=True desbloqueia blocked_waf
    save_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}",
        json={
            "feed_url": "https://integracao.example-feeds.com.br/meta.xml",
            "auto_sync_daily": True,
        },
        headers=headers,
    )
    assert save_resp.status_code == 200
    saved = save_resp.json()
    assert saved["feed_url"] == "https://integracao.example-feeds.com.br/meta.xml"
    assert saved["auto_sync_daily"] is True
    assert saved["sync_status"] == "pending"

    # 3. Sincronização usa worker_http + fetch_and_extract_feed sem tocar HTML/WAF e sem duplicar 8405081
    sync_disp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}/sync",
        json={},
        headers=headers,
    )
    assert sync_disp.status_code == 200
    assert sync_disp.json()["sync_engine"] == "worker_http"

    worker_res = await carroz_service.run_external_source_worker_sync(db_session, ws_id, src_uuid)
    assert worker_res["status"] == "synced"
    assert worker_res["vehicles_count"] == 2

    vehicles = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles", headers=headers)
    ).json()
    nivus_list = [v for v in vehicles if v["external_id"] == "8405081"]
    assert len(nivus_list) == 1
    assert nivus_list[0]["asking_price_cents"] == 13290000

    # 4. Erro de leitura no feed marca sync_status="error" sem fallback Agêntico
    async def _raise_feed_err(_url: str) -> tuple[carroz_extractors.ExtractedCatalogResult, str]:
        raise carroz_extractors.FeedExtractionError("XML inválido no feed oficial.")

    monkeypatch.setattr(carroz_service, "fetch_and_extract_feed", _raise_feed_err)
    await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}/sync",
        json={},
        headers=headers,
    )
    err_res = await carroz_service.run_external_source_worker_sync(db_session, ws_id, src_uuid)
    assert err_res["status"] == "error"
    assert "XML inválido" in err_res["error"]


@pytest.mark.asyncio
async def test_carroz_assisted_import_f12_html_deterministic_without_120kb_limit(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FQJ-XLH: Importação Assistida com HTML F12 (>150 KB, sem corte em 120 KB) processa veículos e fotos deterministicamente."""
    ws_id_str, headers = await _setup_workspace(client, "f12assist")
    ws_id = uuid.UUID(ws_id_str)

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        return (b"\x89PNG\r\n\x1a\nf12-photo", "foto.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    src_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.metaveiculositz.com.br/multipla",
            "name": "Meta Veículos",
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert src_resp.status_code == 201
    src_id = src_resp.json()["id"]

    # Pré-cadastra 1 veículo para garantir atualização por external_id sem duplicação
    await execute_slice_tool(
        "upsert_carroz_external_vehicle",
        {
            "source_id": src_id,
            "external_id": "8405081",
            "brand": "VOLKSWAGEN",
            "model": "NIVUS",
            "manufacture_year": 2025,
            "model_year": 2026,
            "asking_price_cents": 13000000,
            "photo_urls": ["https://s3.carro57.com.br/FC/11717/8405081_0_V_old.jpeg"],
        },
        session=db_session,
        workspace_id=ws_id,
    )

    padding = "<!-- " + ("x" * 135_000) + " -->"
    f12_html = f"""<!DOCTYPE html>
    <html lang="pt-BR">
      <body>
        <div class="card-veiculo"
          data-id="8405081"
          data-link="/carros/Volkswagen/Nivus/8405081.html"
          data-description="VOLKSWAGEN NIVUS COMFORTLINE 200 TSI"
          data-price="133.900,00"
          data-year="2025/2026"
          data-km="11.200"
          data-fuel="Flex"
          data-imglink="https://s3.carro57.com.br/FC/11717/8405081_0_W_new.jpeg">
          <img src="https://s3.carro57.com.br/FC/11717/8405081_1_G_extra.jpeg" />
          <img src="https://s3.carro57.com.br/FC/11717/emBreve.jpg" />
        </div>
        {padding}
        <div class="card-veiculo"
          data-id="8675296"
          data-link="/carros/Fiat/Mobi/8675296.html"
          data-description="FIAT MOBI LIKE 1.0"
          data-price="69900.00"
          data-year="2025"
          data-km="3500"
          data-fuel="Flex"
          data-imglink="https://s3.carro57.com.br/FC/11717/8675296_0_G_mobi.jpeg">
        </div>
      </body>
    </html>
    """
    assert len(f12_html) > 135_000

    resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{src_id}/assisted-import",
        json={"raw_content": f12_html, "agent_profile": "agy"},
        headers=headers,
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["dispatch_status"] == "completed_deterministic"
    assert payload["sync_engine"] == "assisted"
    assert payload["dev_task_id"] is None
    assert payload["vehicles_processed"] == 2
    assert payload["source"]["sync_status"] == "synced"
    assert payload["source"]["vehicles_count"] == 2

    vehicles = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles", headers=headers)
    ).json()
    assert len(vehicles) == 2
    nivus = next(v for v in vehicles if v["external_id"] == "8405081")
    mobi = next(v for v in vehicles if v["external_id"] == "8675296")
    assert nivus["asking_price_cents"] == 13390000
    assert len(nivus["photos"]) >= 2
    assert mobi["asking_price_cents"] == 6990000
    assert len(mobi["photos"]) == 1


@pytest.mark.asyncio
async def test_carroz_catalog_sync_diff_events_windows_origin_and_day1_fallback(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ZN2-882: Painel de Diff completo registra added/price_changed/removed_sold, respeita janelas/origens, trava e fallback Dia 1."""
    from datetime import UTC, datetime, timedelta

    from src.slices.carroz.models import CarrozExternalSource, CarrozVehicle

    ws_id_str, headers = await _setup_workspace(client, "syncdiff")
    ws_id = uuid.UUID(ws_id_str)

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        return (b"\x89PNG\r\n\x1a\ndiff-photo", "foto.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    own_src = (
        await client.post(
            f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
            json={
                "source_url": "https://zucatelli-diff.example.com/Veiculos",
                "name": "Zucatelli Próprio",
                "is_own_stock": True,
                "dispatch_now": False,
            },
            headers=headers,
        )
    ).json()
    ext_src = (
        await client.post(
            f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
            json={
                "source_url": "https://parceira-diff.example.com/Veiculos",
                "name": "Parceira Diff",
                "is_own_stock": False,
                "dispatch_now": False,
            },
            headers=headers,
        )
    ).json()
    day1_src = (
        await client.post(
            f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
            json={
                "source_url": "https://legada-dia1.example.com/Veiculos",
                "name": "Vitrine Dia 1",
                "is_own_stock": False,
                "dispatch_now": False,
            },
            headers=headers,
        )
    ).json()

    own_id = uuid.UUID(own_src["id"])
    ext_id = uuid.UUID(ext_src["id"])
    day1_id = uuid.UUID(day1_src["id"])

    # Fallback Dia 1: vitrine já sincronizada antes desta migração (last_sync_run_id=None)
    day1_orm = await db_session.get(CarrozExternalSource, day1_id)
    assert day1_orm is not None
    now = datetime.now(UTC)
    day1_orm.sync_status = "synced"
    day1_orm.last_synced_at = now
    db_session.add(
        CarrozVehicle(
            workspace_id=ws_id,
            store_id=day1_orm.store_id,
            slug="fiat-argo-dia1-2024",
            status="available",
            vehicle_type="carros",
            brand="FIAT",
            model="ARGO",
            manufacture_year=2024,
            model_year=2024,
            asking_price_cents=7990000,
            external_source_id=day1_id,
            external_id="dia1-1",
            created_at=now - timedelta(minutes=10),
        )
    )
    await db_session.commit()

    # Rodada 1: Parceira recebe 1 carro e Zucatelli recebe 2 carros
    async def _run_sync(source_uuid: uuid.UUID, catalog: carroz_extractors.ExtractedCatalogResult) -> dict[str, object]:
        async def _fake_catalog(
            source_url: str,
            platform_hint: str = "generic",
        ) -> carroz_extractors.ExtractedCatalogResult:
            _ = (source_url, platform_hint)
            return catalog

        monkeypatch.setattr(carroz_service, "fetch_and_extract_catalog", _fake_catalog)
        src_obj = await db_session.get(CarrozExternalSource, source_uuid)
        assert src_obj is not None
        src_obj.sync_status = "queued"
        await db_session.commit()
        return await carroz_service.run_external_source_worker_sync(db_session, ws_id, source_uuid)

    r1_ext = await _run_sync(
        ext_id,
        carroz_extractors.ExtractedCatalogResult(
            store=carroz_extractors.ExtractedStoreMetadata(name="Parceira Diff"),
            vehicles=[
                carroz_extractors.ExtractedVehicleItem(
                    external_id="p-1",
                    brand="Toyota",
                    model="Corolla",
                    manufacture_year=2024,
                    model_year=2024,
                    asking_price_cents=14900000,
                    photo_urls=["https://cdn.example.com/p1.jpg"],
                )
            ],
            final_url=ext_src["source_url"],
        ),
    )
    assert r1_ext["status"] == "synced"

    r1_own = await _run_sync(
        own_id,
        carroz_extractors.ExtractedCatalogResult(
            store=carroz_extractors.ExtractedStoreMetadata(name="Zucatelli Próprio"),
            vehicles=[
                carroz_extractors.ExtractedVehicleItem(
                    external_id="z-1",
                    brand="Volkswagen",
                    model="Nivus",
                    manufacture_year=2024,
                    model_year=2025,
                    asking_price_cents=13000000,
                    photo_urls=["https://cdn.example.com/z1.jpg"],
                ),
                carroz_extractors.ExtractedVehicleItem(
                    external_id="z-2",
                    brand="Honda",
                    model="Civic",
                    manufacture_year=2023,
                    model_year=2023,
                    asking_price_cents=15500000,
                    photo_urls=["https://cdn.example.com/z2.jpg"],
                ),
            ],
            final_url=own_src["source_url"],
        ),
    )
    assert r1_own["status"] == "synced"

    # Rodada 2 na Zucatelli: z-1 reduz preço, z-2 sai (vendido), z-3 entra (novo)
    r2_own = await _run_sync(
        own_id,
        carroz_extractors.ExtractedCatalogResult(
            store=carroz_extractors.ExtractedStoreMetadata(name="Zucatelli Próprio"),
            vehicles=[
                carroz_extractors.ExtractedVehicleItem(
                    external_id="z-1",
                    brand="Volkswagen",
                    model="Nivus",
                    manufacture_year=2024,
                    model_year=2025,
                    asking_price_cents=12490000,
                    photo_urls=["https://cdn.example.com/z1.jpg"],
                ),
                carroz_extractors.ExtractedVehicleItem(
                    external_id="z-3",
                    brand="Jeep",
                    model="Compass",
                    manufacture_year=2025,
                    model_year=2025,
                    asking_price_cents=17990000,
                    photo_urls=["https://cdn.example.com/z3.jpg"],
                ),
            ],
            final_url=own_src["source_url"],
        ),
    )
    assert r2_own["status"] == "synced"
    assert r2_own["marked_sold"] == 1

    # Confirma previous_synced_at e last_sync_run_id preenchidos
    own_after = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources", headers=headers)
    ).json()
    own_row = next(row for row in own_after if row["id"] == own_src["id"])
    assert own_row["previous_synced_at"] is not None
    assert own_row["last_sync_run_id"] is not None

    # Consulta default (window=last_sync): Zucatelli traz 1 added (z-3), 1 price_changed (z-1), 1 removed_sold (z-2); Parceira traz 1 added (p-1); Dia 1 traz 1 added
    diff_all = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/catalog/sync-diff?window=last_sync",
            headers=headers,
        )
    ).json()
    assert diff_all["summary"]["added_count"] == 3
    assert diff_all["summary"]["price_changed_count"] == 1
    assert diff_all["summary"]["removed_sold_count"] == 1
    assert diff_all["summary"]["total_changes"] == 5

    price_ev = next(i for i in diff_all["items"] if i["event_type"] == "price_changed")
    assert price_ev["previous_price_cents"] == 13000000
    assert price_ev["new_price_cents"] == 12490000
    assert price_ev["price_delta_cents"] == -510000
    assert price_ev["is_own_stock"] is True

    sold_ev = next(i for i in diff_all["items"] if i["event_type"] == "removed_sold")
    assert sold_ev["vehicle"]["external_id"] == "z-2"
    assert sold_ev["vehicle"]["status"] == "sold"

    # Filtro origin=own restringe à Zucatelli (3 eventos na última sync)
    diff_own = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/catalog/sync-diff?window=last_sync&origin=own",
            headers=headers,
        )
    ).json()
    assert diff_own["summary"]["total_changes"] == 3
    assert all(item["is_own_stock"] for item in diff_own["items"])

    # Janela 24h inclui eventos históricos da Rodada 1 da Zucatelli (z-1 e z-2 added) + Rodada 2 + Parceira + Dia 1
    diff_24h = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/catalog/sync-diff?window=24h&source_id={own_src['id']}",
            headers=headers,
        )
    ).json()
    assert diff_24h["summary"]["added_count"] == 3
    assert diff_24h["summary"]["price_changed_count"] == 1
    assert diff_24h["summary"]["removed_sold_count"] == 1

    # Filtro event_type mantém os totais do summary mas filtra a lista items
    diff_price_only = (
        await client.get(
            f"/api/v1/workspaces/{ws_id_str}/carroz/catalog/sync-diff?window=last_sync&event_type=price_changed",
            headers=headers,
        )
    ).json()
    assert diff_price_only["summary"]["total_changes"] == 5
    assert len(diff_price_only["items"]) == 1
    assert diff_price_only["items"][0]["event_type"] == "price_changed"


def test_carroz_olx_extractor_regions_sellers_and_multipage_spa() -> None:
    """XXA-X2R: Extrator OLX filtra profissionais, respeita UF/Cidade(s) e trata paginação SPA."""
    assert (
        carroz_extractors.build_olx_regional_url("MA", ["Imperatriz"], seller_filter="private")
        == "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p"
    )
    assert (
        carroz_extractors.build_olx_regional_url("MA", [], seller_filter="private")
        == "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma?f=p"
    )

    page1_next_data = {
        "query": {"o": "1"},
        "props": {
            "pageProps": {
                "initialState": {
                    "adList": {
                        "ads": [
                            {
                                "listId": 9001001,
                                "subject": "Chevrolet Onix LTZ 1.0 Turbo",
                                "price": "R$ 74.900",
                                "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/carros-vans-e-utilitarios/chevrolet-onix-ltz-9001001",
                                "professionalAd": False,
                                "location": {
                                    "municipality": "Imperatriz",
                                    "neighbourhood": "Centro",
                                    "uf": "MA",
                                },
                                "user": {"name": "Carlos Particular"},
                                "properties": [
                                    {"name": "regdate", "value": "2023"},
                                    {"name": "mileage", "value": "22000"},
                                    {"name": "carcolor", "value": "Prata"},
                                    {"name": "fuel", "value": "Flex"},
                                    {"name": "gearbox", "value": "Automático"},
                                ],
                                "images": [
                                    {"original": "https://img.olx.com.br/images/90/9001001-a.jpg"}
                                ],
                            },
                            {
                                "listId": 9001002,
                                "subject": "Honda HR-V EXL 2022",
                                "price": "R$ 119.000",
                                "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/carros-vans-e-utilitarios/hrv-9001002",
                                "professionalAd": True,
                                "location": {"municipality": "Imperatriz", "uf": "MA"},
                                "properties": [{"name": "regdate", "value": "2022"}],
                            },
                            {
                                "listId": 9001003,
                                "subject": "Fiat Argo Drive 1.0",
                                "price": "R$ 58.000",
                                "url": "https://ma.olx.com.br/regiao-de-sao-luis/autos-e-pecas/carros-vans-e-utilitarios/argo-9001003",
                                "professionalAd": False,
                                "location": {"municipality": "São Luís", "uf": "MA"},
                                "properties": [{"name": "regdate", "value": "2021"}],
                            },
                            {
                                "listId": 9001004,
                                "subject": "Jeep Compass Longitude",
                                "price": "R$ 129.000",
                                "url": "https://sp.olx.com.br/sao-paulo/autos-e-pecas/carros-vans-e-utilitarios/compass-9001004",
                                "professionalAd": False,
                                "location": {"municipality": "São Paulo", "uf": "SP"},
                                "properties": [{"name": "regdate", "value": "2022"}],
                            },
                        ]
                    }
                }
            }
        },
    }
    page1_html = f"<html><body><script id='__NEXT_DATA__' type='application/json'>{json.dumps(page1_next_data)}</script></body></html>"

    # Página 2 via Snippet simulando __NEXT_DATA__ obsoleto de página 1 e domCards atualizado da página 2
    page2_snippet = json.dumps(
        {
            "source": "olx_next_data",
            "url": "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p&o=2",
            "nextData": page1_next_data,
            "domCards": [
                {
                    "listId": "9002001",
                    "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/carros-vans-e-utilitarios/hyundai-hb20-2022-9002001",
                    "subject": "Hyundai HB20 Vision 1.0 2022",
                    "price": "R$ 64.500",
                    "location": "Imperatriz, Nova Imperatriz - MA",
                    "professionalAd": False,
                    "images": [{"original": "https://img.olx.com.br/images/90/9002001-a.jpg"}],
                }
            ],
        }
    )

    catalog_itz, stats_itz = carroz_extractors.extract_olx_catalog_from_contents(
        [page1_html, page2_snippet],
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
        target_state="MA",
        target_city_spec="Imperatriz",
        seller_filter="private",
    )
    assert stats_itz.pages_parsed == 2
    assert stats_itz.filtered_professional == 1
    assert stats_itz.filtered_out_of_region == 2  # São Luís + São Paulo
    assert [v.external_id for v in catalog_itz.vehicles] == ["olx-9001001", "olx-9002001"]
    assert catalog_itz.vehicles[0].external_seller_name == "Carlos Particular"
    assert catalog_itz.vehicles[0].external_location == "Imperatriz · Centro"
    assert catalog_itz.vehicles[1].external_location == "Imperatriz · Nova Imperatriz"

    # Expansão para todo o estado do MA (city vazio): mantém São Luís e rejeita apenas SP
    catalog_ma, stats_ma = carroz_extractors.extract_olx_catalog_from_contents(
        [page1_html],
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma?f=p",
        target_state="MA",
        target_city_spec=None,
        seller_filter="private",
    )
    assert stats_ma.filtered_out_of_region == 1
    assert {v.external_id for v in catalog_ma.vehicles} == {"olx-9001001", "olx-9001003"}


@pytest.mark.asyncio
async def test_carroz_olx_source_dedup_3_layers_reconcile_and_continuous_prevalence(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """XXA-X2R: Dedup em 3 camadas, reconciliação multi-página, privacidade e prevalência contínua da garagem."""
    ws_id_str, headers = await _setup_workspace(client, "olx3cam")
    ws_id = uuid.UUID(ws_id_str)

    async def fake_download_photo(url: str) -> tuple[bytes, str, str] | None:
        _ = url
        return (b"\x89PNG\r\n\x1a\nfake-olx-bytes", "foto.png", "image/png")

    monkeypatch.setattr(carroz_service, "_download_external_photo_bytes", fake_download_photo)

    # Loja base + garagem parceira + estoque próprio manual
    store_upd = await client.put(
        f"/api/v1/workspaces/{ws_id_str}/carroz/store",
        json={
            "name": "Garagem Zucatelli",
            "slug": f"olx-store-{uuid.uuid4().hex[:6]}",
            "city": "Imperatriz",
            "state": "MA",
        },
        headers=headers,
    )
    assert store_upd.status_code == 200
    store_slug = store_upd.json()["slug"]

    dealer_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://pcarveiculos.com.br/Veiculos",
            "name": "P-Car Veículos",
            "city": "Imperatriz",
            "state": "MA",
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert dealer_resp.status_code == 201
    dealer_id = uuid.UUID(dealer_resp.json()["id"])

    await carroz_service.upsert_external_vehicle(
        db_session,
        ws_id,
        dealer_id,
        {
            "external_id": "pcar-hilux-1",
            "brand": "Toyota",
            "model": "Hilux",
            "version": "SRX 2.8 Diesel",
            "manufacture_year": 2023,
            "model_year": 2024,
            "asking_price_cents": 26500000,
            "mileage_km": 28000,
            "color": "Branco",
            "photo_urls": ["https://cdn.example.com/hilux.jpg"],
        },
    )
    await db_session.commit()

    # Cria Vitrine OLX Regional (Imperatriz / MA) — não dispara Worker nem Agêntico
    olx_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
            "platform_hint": "olx",
            "name": "OLX — Imperatriz (MA)",
            "city": "Imperatriz",
            "state": "MA",
            "olx_seller_filter": "private",
            "dispatch_now": True,
        },
        headers=headers,
    )
    assert olx_resp.status_code == 201
    olx_data = olx_resp.json()
    olx_id = olx_data["id"]
    assert olx_data["platform_hint"] == "olx"
    assert olx_data["sync_status"] == "pending"
    assert olx_data["is_own_stock"] is False
    assert olx_data["olx_seller_filter"] == "private"

    # Vitrines OLX não podem virar Estoque Próprio
    bad_patch = await client.patch(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{olx_id}",
        json={"is_own_stock": True},
        headers=headers,
    )
    assert bad_patch.status_code == 422

    # Lote multi-página com:
    # - 1 profissional (Camada 1 -> bloqueado)
    # - 1 fora de Imperatriz (Região -> bloqueado)
    # - 1 citando P-Car Veiculos (Camada 2 -> bloqueado)
    # - 1 Hilux SRX 2024 Branca 27500km R$262k igual à da garagem (Camada 3 -> bloqueado)
    # - 1 Hilux Azul 75000km R$210k distinta -> mantido!
    # - 1 VW Nivus Highline 2023 R$118k -> mantido!
    olx_p1 = json.dumps(
        {
            "source": "olx_next_data",
            "url": olx_data["source_url"],
            "nextData": {
                "props": {
                    "pageProps": {
                        "ads": [
                            {
                                "listId": 701,
                                "subject": "Fiat Toro Ranch 2023",
                                "price": "R$ 155.000",
                                "professionalAd": True,
                                "location": {"municipality": "Imperatriz", "uf": "MA"},
                                "properties": [{"name": "regdate", "value": "2023"}],
                            },
                            {
                                "listId": 702,
                                "subject": "Renault Kwid Zen 2022",
                                "price": "R$ 49.000",
                                "professionalAd": False,
                                "location": {"municipality": "São Luís", "uf": "MA"},
                                "properties": [{"name": "regdate", "value": "2022"}],
                            },
                            {
                                "listId": 703,
                                "subject": "Jeep Renegade Longitude 2022",
                                "price": "R$ 102.000",
                                "professionalAd": False,
                                "location": {"municipality": "Imperatriz", "uf": "MA"},
                                "user": {"name": "Consultor P-Car Veiculos"},
                                "properties": [{"name": "regdate", "value": "2022"}],
                            },
                            {
                                "listId": 704,
                                "subject": "Toyota Hilux SRX 2.8 Diesel",
                                "price": "R$ 262.000",
                                "professionalAd": False,
                                "location": {"municipality": "Imperatriz", "neighbourhood": "Bacuri", "uf": "MA"},
                                "user": {"name": "Marcos Particular"},
                                "properties": [
                                    {"name": "regdate", "value": "2024"},
                                    {"name": "mileage", "value": "27500"},
                                    {"name": "carcolor", "value": "Branco"},
                                ],
                            },
                        ]
                    }
                }
            },
        }
    )
    olx_p2 = json.dumps(
        {
            "source": "olx_next_data",
            "url": f"{olx_data['source_url']}&o=2",
            "nextData": {
                "props": {
                    "pageProps": {
                        "ads": [
                            {
                                "listId": 705,
                                "subject": "Toyota Hilux SRV 2024",
                                "price": "R$ 210.000",
                                "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/hilux-azul-705",
                                "professionalAd": False,
                                "location": {"municipality": "Imperatriz", "neighbourhood": "Vila Lobão", "uf": "MA"},
                                "user": {"name": "Ana Particular"},
                                "properties": [
                                    {"name": "regdate", "value": "2024"},
                                    {"name": "mileage", "value": "75000"},
                                    {"name": "carcolor", "value": "Azul"},
                                ],
                                "images": [{"original": "https://img.olx.com.br/images/70/705.jpg"}],
                            },
                            {
                                "listId": 706,
                                "subject": "Volkswagen Nivus Highline 1.0 Turbo",
                                "price": "R$ 118.000",
                                "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/nivus-706",
                                "professionalAd": False,
                                "location": {"municipality": "Imperatriz", "neighbourhood": "Centro", "uf": "MA"},
                                "user": {"name": "João Silva"},
                                "properties": [
                                    {"name": "regdate", "value": "2023"},
                                    {"name": "mileage", "value": "19000"},
                                    {"name": "carcolor", "value": "Cinza"},
                                ],
                                "images": [{"original": "https://img.olx.com.br/images/70/706.jpg"}],
                            },
                        ]
                    }
                }
            },
        }
    )

    imp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{olx_id}/assisted-import",
        json={"raw_contents": [olx_p1, olx_p2]},
        headers=headers,
    )
    assert imp_resp.status_code == 200
    imp_data = imp_resp.json()
    assert imp_data["dispatch_status"] == "completed_deterministic"
    assert imp_data["vehicles_processed"] == 2
    assert imp_data["filtered_professional"] == 1
    assert imp_data["filtered_out_of_region"] == 1
    assert imp_data["filtered_duplicates"] == 2
    assert imp_data["source"]["vehicles_count"] == 2

    # Vitrine pública da loja NÃO pode expor veículos OLX (tanto rota 403 quanto service layer)
    pub_store_http = await client.get(f"/api/v1/public/carroz/stores/{store_slug}")
    assert pub_store_http.status_code == 403
    pub_detail = await carroz_service.get_public_store_detail(db_session, store_slug)
    pub_slugs = {v.slug for v in pub_detail.vehicles}
    vehs_curr = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles", headers=headers)
    ).json()
    for v in vehs_curr:
        if v.get("external_id") in ("olx-705", "olx-706"):
            assert v["is_own_stock"] is False
            assert v["slug"] not in pub_slugs

    # Reconciliação imediata: reimportando só o Nivus (706), a Hilux azul (705) é marcada como vendida
    imp2 = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{olx_id}/assisted-import",
        json={
            "raw_contents": [
                json.dumps(
                    {
                        "source": "olx_next_data",
                        "url": olx_data["source_url"],
                        "nextData": {
                            "props": {
                                "pageProps": {
                                    "ads": [json.loads(olx_p2)["nextData"]["props"]["pageProps"]["ads"][1]]
                                }
                            }
                        },
                    }
                )
            ]
        },
        headers=headers,
    )
    assert imp2.status_code == 200
    assert imp2.json()["marked_sold"] == 1
    assert imp2.json()["source"]["vehicles_count"] == 1

    # Prevalência contínua da garagem: P-Car cadastra o mesmo VW Nivus Highline 2023 Cinza
    await carroz_service.upsert_external_vehicle(
        db_session,
        ws_id,
        dealer_id,
        {
            "external_id": "pcar-nivus-99",
            "brand": "Volkswagen",
            "model": "Nivus",
            "version": "Highline 1.0 Turbo",
            "manufacture_year": 2023,
            "model_year": 2023,
            "asking_price_cents": 11950000,
            "mileage_km": 19500,
            "color": "Cinza",
            "photo_urls": ["https://cdn.example.com/nivus.jpg"],
        },
    )
    await db_session.commit()

    olx_after = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources", headers=headers)
    ).json()
    olx_row = next(r for r in olx_after if r["id"] == olx_id)
    assert olx_row["vehicles_count"] == 0

    vehs_all = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles", headers=headers)
    ).json()
    olx_nivus = next(v for v in vehs_all if v.get("external_id") == "olx-706")
    assert olx_nivus["status"] == "sold"
    assert olx_nivus["external_seller_name"] == "João Silva"
    assert olx_nivus["external_location"] == "Imperatriz · Centro"


def test_carroz_olx_extractor_avoids_metadata_false_positives_and_parses_html_sections_and_plaintext() -> None:
    """XTR-B35: Evita falsos positivos em __NEXT_DATA__, lê __next_f, cards <section> HTML e texto puro."""
    # 1. __NEXT_DATA__ com lista de categorias/regiões ANTES dos anúncios reais
    noisy_next_data = {
        "props": {
            "pageProps": {
                "categories": [
                    {"id": 1020, "name": "Carros, vans e utilitários", "url": "/autos-e-pecas/carros-vans-e-utilitarios"},
                    {"id": 2020, "name": "Motos", "url": "/autos-e-pecas/motos"},
                ],
                "nestedResults": {
                    "items": [
                        {
                            "listId": 8801001,
                            "subject": "Fiat Strada Freedom 1.3 2023",
                            "price": "R$ 94.500",
                            "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/strada-8801001",
                            "professionalAd": False,
                            "locationDetails": {
                                "municipality": "Imperatriz",
                                "neighbourhood": "Centro",
                                "uf": "MA",
                            },
                            "properties": [
                                {"name": "regdate", "value": "2023"},
                                {"name": "mileage", "value": "18000"},
                            ],
                            "images": [{"original": "https://img.olx.com.br/thumbs256x256/88/8801001.jpg"}],
                        }
                    ]
                },
            }
        }
    }
    html_noisy = f"<html><body><script id='__NEXT_DATA__' type='application/json'>{json.dumps(noisy_next_data)}</script></body></html>"
    res_noisy, stats_noisy = carroz_extractors.extract_olx_catalog_from_contents(
        [html_noisy],
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
        target_state="MA",
        target_city_spec="Imperatriz",
        seller_filter="private",
    )
    assert stats_noisy.raw_ads_found == 1
    assert len(res_noisy.vehicles) == 1
    assert res_noisy.vehicles[0].external_id == "olx-8801001"
    assert res_noisy.vehicles[0].photo_urls[0] == "https://img.olx.com.br/images/88/8801001.jpg"

    # 2. Next.js App Router (self.__next_f.push) sem __NEXT_DATA__
    next_f_payload = json.dumps(
        {
            "ads": [
                {
                    "listId": 8802002,
                    "subject": "Toyota Corolla XEi 2.0 2021",
                    "price": "R$ 114.900",
                    "url": "https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/corolla-8802002",
                    "professionalAd": False,
                    "location": {"municipality": "Imperatriz", "neighbourhood": "Bacuri", "uf": "MA"},
                    "properties": [{"name": "regdate", "value": "2021"}, {"name": "mileage", "value": "41000"}],
                }
            ]
        }
    )
    html_next_f = f"<script>self.__next_f.push([1, {json.dumps(next_f_payload)}])</script>"
    res_nf, stats_nf = carroz_extractors.extract_olx_catalog_from_contents(
        [html_next_f],
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
        target_state="MA",
        target_city_spec="Imperatriz",
    )
    assert stats_nf.raw_ads_found == 1
    assert res_nf.vehicles[0].external_id == "olx-8802002"
    assert res_nf.vehicles[0].brand == "TOYOTA"

    # 3. HTML real copiado via Ctrl+A/C/V (cards <section> onde <a> envolve só título/foto e preço/local estão fora do <a>)
    html_cards = """
    <html><body>
      <main>
        <section class="olx-adcard">
          <a href="https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/honda-civic-lx-2020-8803003">
            <img src="https://img.olx.com.br/thumbs256x256/30/8803003.jpg" />
            <h2>Honda Civic LX 2.0 2020</h2>
          </a>
          <div><span>45.000 km</span><span>Automático</span></div>
          <div><span>R$ 99.900</span></div>
          <div><span>Centro, Imperatriz - MA</span><span>Hoje, 08:15</span></div>
        </section>
        <section class="olx-adcard">
          <a href="https://ma.olx.com.br/regiao-de-imperatriz/autos-e-pecas/jeep-compass-8803004">
            <h2>Jeep Compass Longitude 2022</h2>
          </a>
          <div><span>R$ 132.000</span><span>Profissional</span></div>
          <div><span>Imperatriz, Centro</span><span>Hoje, 08:00</span></div>
        </section>
      </main>
    </body></html>
    """
    res_cards, stats_cards = carroz_extractors.extract_olx_catalog_from_contents(
        [html_cards],
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
        target_state="MA",
        target_city_spec="Imperatriz",
        seller_filter="private",
    )
    assert stats_cards.raw_ads_found == 2
    assert stats_cards.filtered_professional == 1
    assert len(res_cards.vehicles) == 1
    assert res_cards.vehicles[0].external_id == "olx-8803003"
    assert res_cards.vehicles[0].asking_price_cents == 9990000
    assert res_cards.vehicles[0].mileage_km == 45000
    assert res_cards.vehicles[0].photo_urls[0] == "https://img.olx.com.br/images/30/8803003.jpg"

    # 4. Fallback texto puro colado via Ctrl+A -> Ctrl+C sem HTML
    plain_text = """
    Volkswagen Gol 1.0 MPI 2021
    32.000 km
    R$ 54.000
    Imperatriz, Nova Imperatriz
    Hoje, 09:10
    """
    res_txt, stats_txt = carroz_extractors.extract_olx_catalog_from_contents(
        [plain_text],
        "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
        target_state="MA",
        target_city_spec="Imperatriz",
        seller_filter="private",
    )
    assert stats_txt.raw_ads_found == 1
    assert len(res_txt.vehicles) == 1
    assert res_txt.vehicles[0].asking_price_cents == 5400000
    assert "Imperatriz" in (res_txt.vehicles[0].external_location or "")


@pytest.mark.asyncio
async def test_carroz_olx_completed_empty_returns_transparent_counts(
    client: AsyncClient,
) -> None:
    """XTR-B35: Quando todos anúncios OLX são filtrados, retorna completed_empty com contagens reais."""
    ws_id_str, headers = await _setup_workspace(client, "olxempty")
    olx_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
            "platform_hint": "olx",
            "name": "OLX — Imperatriz (MA)",
            "city": "Imperatriz",
            "state": "MA",
            "olx_seller_filter": "private",
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert olx_resp.status_code == 201
    olx_id = olx_resp.json()["id"]

    payload = json.dumps(
        {
            "ads": [
                {
                    "listId": 991,
                    "subject": "Chevrolet Tracker 2023",
                    "price": "R$ 115.000",
                    "professionalAd": True,
                    "location": {"municipality": "Imperatriz", "uf": "MA"},
                    "properties": [{"name": "regdate", "value": "2023"}],
                },
                {
                    "listId": 992,
                    "subject": "Fiat Mobi Like 2022",
                    "price": "R$ 48.000",
                    "professionalAd": False,
                    "location": {"municipality": "São Luís", "uf": "MA"},
                    "properties": [{"name": "regdate", "value": "2022"}],
                },
            ]
        }
    )
    imp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{olx_id}/assisted-import",
        json={"raw_contents": [payload]},
        headers=headers,
    )
    assert imp.status_code == 200
    body = imp.json()
    assert body["dispatch_status"] == "completed_empty"
    assert body["vehicles_processed"] == 0
    assert body["filtered_professional"] == 1
    assert body["filtered_out_of_region"] == 1
    assert "Lidos: 2" in (body["message"] or "")


@pytest.mark.asyncio
async def test_carroz_olx_extracts_seller_contact_exposes_in_leads_proposals_and_hides_public(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """5YR-GGZ: Captura telefone/WhatsApp do anúncio OLX sem falsos positivos e expõe apenas no painel autenticado."""
    ws_id_str, headers = await _setup_workspace(client, "olxcontact")
    store_slug = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/store", headers=headers)
    ).json()["slug"]
    olx_resp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources",
        json={
            "source_url": "https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-ma/regiao-de-imperatriz/imperatriz?f=p",
            "platform_hint": "olx",
            "name": "OLX — Imperatriz (MA)",
            "city": "Imperatriz",
            "state": "MA",
            "olx_seller_filter": "private",
            "dispatch_now": False,
        },
        headers=headers,
    )
    assert olx_resp.status_code == 201
    olx_id = olx_resp.json()["id"]

    # Anúncio 1: telefone no objeto user; Anúncio 2: telefone na descrição com falso positivo de preço/km/ID;
    # Anúncio 3: sem telefone (apenas números de ano/km/ID que NÃO devem virar contato)
    payload = json.dumps(
        {
            "ads": [
                {
                    "listId": 1560999001,
                    "subject": "Toyota Corolla XEi 2.0 Flex Aut 2021",
                    "url": "https://ma.olx.com.br/regiao-de-imperatriz/corolla-1560999001",
                    "price": "R$ 118.000",
                    "professionalAd": False,
                    "user": {"name": "Carlos Silva", "phone": "5599981234567"},
                    "location": {"municipality": "Imperatriz", "neighbourhood": "Centro", "uf": "MA"},
                    "properties": [
                        {"name": "regdate", "value": "2021"},
                        {"name": "mileage", "value": "45000"},
                    ],
                },
                {
                    "listId": 1560999002,
                    "subject": "Honda Civic EXL 2.0 2020",
                    "url": "https://ma.olx.com.br/regiao-de-imperatriz/civic-1560999002",
                    "price": "R$ 112.000",
                    "professionalAd": False,
                    "user": {"name": "Mariana Costa"},
                    "description": "Unica dona 52.000 km ref 1560999002 tratar zap (99) 99144-2233 Imperatriz",
                    "location": {"municipality": "Imperatriz", "neighbourhood": "Nova Imperatriz", "uf": "MA"},
                    "properties": [
                        {"name": "regdate", "value": "2020"},
                        {"name": "mileage", "value": "52000"},
                    ],
                },
                {
                    "listId": 1560999003,
                    "subject": "Hyundai HB20 Sense 1.0 2022",
                    "url": "https://ma.olx.com.br/regiao-de-imperatriz/hb20-1560999003",
                    "price": "R$ 64.900",
                    "professionalAd": False,
                    "user": {"name": "Pedro Alves"},
                    "description": "Carro impecavel 31.000 km ano 2022/2022 ID 1560999003",
                    "location": {"municipality": "Imperatriz", "neighbourhood": "Centro", "uf": "MA"},
                    "properties": [
                        {"name": "regdate", "value": "2022"},
                        {"name": "mileage", "value": "31000"},
                    ],
                },
            ]
        }
    )
    imp = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/external-sources/{olx_id}/assisted-import",
        json={"raw_contents": [payload]},
        headers=headers,
    )
    assert imp.status_code == 200
    assert imp.json()["vehicles_processed"] == 3

    vehs = (
        await client.get(f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles", headers=headers)
    ).json()
    by_ext = {v["external_id"]: v for v in vehs}
    assert by_ext["olx-1560999001"]["external_seller_contact"] == "(99) 98123-4567"
    assert by_ext["olx-1560999001"]["external_url"].endswith("1560999001")
    assert by_ext["olx-1560999002"]["external_seller_contact"] == "(99) 99144-2233"
    assert by_ext["olx-1560999003"]["external_seller_contact"] is None

    # Novos Carros (/catalog/sync-diff) também inclui contato e link
    diff_res = await client.get(
        f"/api/v1/workspaces/{ws_id_str}/carroz/catalog/sync-diff?window=last_sync",
        headers=headers,
    )
    assert diff_res.status_code == 200
    diff_by_ext = {it["vehicle"]["external_id"]: it["vehicle"] for it in diff_res.json()["items"]}
    assert diff_by_ext["olx-1560999002"]["external_seller_contact"] == "(99) 99144-2233"

    # Lead e Proposta associados ao Corolla OLX devem retornar dados do anunciante e link
    corolla_id = by_ext["olx-1560999001"]["id"]
    lead_res = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/leads",
        json={
            "vehicle_id": corolla_id,
            "name": "Comprador Teste",
            "phone": "99988887777",
        },
        headers=headers,
    )
    assert lead_res.status_code == 201
    lead_data = lead_res.json()
    assert lead_data["vehicle_external_url"].endswith("1560999001")
    assert lead_data["vehicle_external_seller_name"] == "Carlos Silva"
    assert lead_data["vehicle_external_seller_contact"] == "(99) 98123-4567"
    assert lead_data["vehicle_external_seller_type"] == "private"
    assert "Imperatriz" in (lead_data["vehicle_external_location"] or "")

    prop_res = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/proposals",
        json={
            "vehicle_id": corolla_id,
            "lead_id": lead_data["id"],
            "offered_price_cents": 11500000,
        },
        headers=headers,
    )
    assert prop_res.status_code == 201
    prop_data = prop_res.json()
    assert prop_data["vehicle_external_url"].endswith("1560999001")
    assert prop_data["vehicle_external_seller_name"] == "Carlos Silva"
    assert prop_data["vehicle_external_seller_contact"] == "(99) 98123-4567"
    assert prop_data["vehicle_external_seller_type"] == "private"
    assert "Imperatriz" in (prop_data["vehicle_external_location"] or "")

    # Veículo importado da OLX NÃO pode fechar venda no sistema
    olx_sell_res = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/carroz/vehicles/{corolla_id}/sell",
        json={
            "buyer_name": "Comprador Teste",
            "buyer_phone": "99988887777",
            "sale_price_cents": 11500000,
            "payment_method": "pix",
        },
        headers=headers,
    )
    assert olx_sell_res.status_code == 422
    assert olx_sell_res.json()["error"] == "EXTERNAL_VEHICLE_SALE_NOT_ALLOWED"

    # Privacidade na vitrine pública: nunca expõe external_url ou contato do anunciante
    pub_detail = await carroz_service.get_public_store_detail(db_session, store_slug)
    for pub_veh in pub_detail.vehicles:
        dumped = pub_veh.model_dump()
        assert "external_url" not in dumped
        assert "external_seller_contact" not in dumped
        assert "external_seller_name" not in dumped


def test_carroz_linear_html_and_photo_extractors_preserve_parity_without_redos() -> None:
    """YPJ-TYU: Extratores HTMLParser e urlparse extraem WhatsApp, Autocerto, JSON-LD, OLX e fotos CDN em O(n)."""
    from src.slices.carroz.extractors import (
        _extract_olx_next_data_from_html,
        extract_autocerto_photo_urls,
        extract_carro57_photo_urls,
        extract_store_metadata_from_html,
        extract_vehicles_from_html,
    )

    meta_wa = extract_store_metadata_from_html(
        '<a href="https://api.whatsapp.com/send?text=Ola&amp;phone=5599981234567">WhatsApp</a>',
        "https://loja.example.com",
    )
    assert meta_wa.whatsapp == "5599981234567"

    autocerto_html = """
    <div class="col result-item">
      <div class="result-item-image">
        <a href="/Veiculo/toyota-corolla-2023/123456">
          <img alt="Toyota Corolla XEi" data-src="https://cdn.autocerto.com/fotos/10/123456/foto1.jpg" />
        </a>
      </div>
      <small class="vehicle-brand-name">Toyota</small>
      <strong class="vehicle-brand-model">Corolla</strong>
      <h4 class="result-item-sub-title">2.0 XEi Flex</h4>
      <div class="price">R$ 134.900,00</div>
      <span class="vc-spec"><small>Ano</small><strong>2022/2023</strong></span>
      <span class="vc-spec"><small>KM</small><strong>28.500 km</strong></span>
      <span class="vc-spec"><small>Combustível</small><strong>Flex</strong></span>
      <span class="vc-spec"><small>Câmbio</small><strong>Automático</strong></span>
      <span class="vc-spec"><small>Cor</small><strong>Prata</strong></span>
    </div>
    """
    items = extract_vehicles_from_html(autocerto_html, "https://loja.example.com/Estoque", "autocerto")
    assert len(items) == 1
    assert items[0].brand == "Toyota"
    assert items[0].model == "Corolla"
    assert items[0].version == "2.0 XEi Flex"
    assert items[0].asking_price_cents == 13490000
    assert items[0].manufacture_year == 2022
    assert items[0].model_year == 2023
    assert items[0].mileage_km == 28500
    assert items[0].fuel == "Flex"
    assert items[0].transmission == "Automático"
    assert items[0].color == "Prata"
    assert items[0].photo_urls == ["https://cdn.autocerto.com/fotos/10/123456/foto1.jpg"]

    json_ld_html = """
    <html><head><script type="application/ld+json">
    {"@type":"Car","name":"Honda Civic Touring","offers":{"price":"149900"},"url":"https://loja.example.com/civic-999"}
    </script></head></html>
    """
    ld_items = extract_vehicles_from_html(json_ld_html, "https://loja.example.com/")
    assert len(ld_items) == 1
    assert ld_items[0].brand == "HONDA"
    assert ld_items[0].model.upper() == "CIVIC"

    olx_data = _extract_olx_next_data_from_html(
        '<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"ok":true}}}</script></html>'
    )
    assert olx_data == {"props": {"pageProps": {"ok": True}}}

    urls_html = (
        '"https://img.autocerto.com/fotos/99/888/1.webp" '
        '"https://evil.com/autocerto.com/fotos/99/888/fake.jpg" '
        '"https://cdn.carro57.com.br/img/55_1_W_main.jpg" '
        '"https://evil.com/carro57.com.br/fake.jpg"'
    )
    assert extract_autocerto_photo_urls(urls_html) == [
        "https://img.autocerto.com/fotos/99/888/1.webp"
    ]
    assert extract_carro57_photo_urls(urls_html) == [
        "https://cdn.carro57.com.br/img/55_1_W_main.jpg"
    ]








