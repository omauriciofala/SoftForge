"""Testes automatizados da fatia `ai_providers` (cifragem, RBAC, discovery, roteamento, fallback e telemetria)."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.ai_providers.crypto import decrypt_api_key, encrypt_api_key, mask_api_key
from src.slices.ai_providers.gateway import chat_complete, resolve_route, transcribe_audio


async def _register_user_headers(client: AsyncClient, prefix: str) -> tuple[dict[str, str], str]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": f"User {prefix}"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, email


@pytest.mark.asyncio
async def test_crypto_roundtrip_and_tamper_detection() -> None:
    secret = "sk-or-v1-super-secret-token-987654"
    token = encrypt_api_key(secret)
    assert token.startswith("encv1:")
    assert secret not in token
    assert decrypt_api_key(token) == secret
    assert mask_api_key(raw_key=secret) == "sk-o••••••••7654"

    # Adulteração no token deve falhar com AppException de integridade
    tampered = token[:-4] + ("AAAA" if token[-4:] != "AAAA" else "BBBB")
    with pytest.raises(AppException):
        decrypt_api_key(tampered)


@pytest.mark.asyncio
async def test_ai_providers_connections_discovery_routing_and_rbac(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Drivers disponíveis (VIEWER+)
    drv_res = await client.get(f"/api/v1/workspaces/{ws_id}/ai-providers/drivers", headers=auth_headers)
    assert drv_res.status_code == 200
    slugs = {d["slug"] for d in drv_res.json()}
    assert {"openrouter", "groq", "openai_compatible", "openai", "gemini", "anthropic"}.issubset(slugs)

    # 2. Cria conexões OpenRouter + Groq com chaves demo
    or_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
        json={
            "name": "OpenRouter Principal",
            "provider_slug": "openrouter",
            "api_key": "sk-demo-openrouter-1122",
            "is_active": True,
        },
    )
    assert or_res.status_code == 201
    or_conn = or_res.json()
    assert or_conn["api_key_last4"] == "1122"
    assert "sk-demo-openrouter" not in str(or_conn)

    groq_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
        json={
            "name": "Groq Áudio",
            "provider_slug": "groq",
            "api_key": "sk-demo-groq-3344",
            "is_active": True,
        },
    )
    assert groq_res.status_code == 201
    groq_conn = groq_res.json()

    # 3. Testa e sincroniza modelos de OpenRouter e Groq
    test_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{or_conn['id']}/test",
        headers=auth_headers,
    )
    assert test_res.status_code == 200
    assert test_res.json()["ok"] is True

    sync_or = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{or_conn['id']}/sync-models",
        headers=auth_headers,
    )
    assert sync_or.status_code == 200
    assert sync_or.json()["total_discovered"] >= 3

    sync_groq = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{groq_conn['id']}/sync-models",
        headers=auth_headers,
    )
    assert sync_groq.status_code == 200
    groq_models = {m["model_id"]: m for m in sync_groq.json()["models"]}
    assert "whisper-large-v3-turbo" in groq_models
    assert "audio_transcription" in groq_models["whisper-large-v3-turbo"]["capabilities_json"]

    # 4. Configura rotas por capacidade
    r_chat = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/chat",
        headers=auth_headers,
        json={
            "primary_connection_id": or_conn["id"],
            "primary_model": "openai/gpt-4o-mini",
            "fallback_connection_id": groq_conn["id"],
            "fallback_model": "llama-3.3-70b-versatile",
        },
    )
    assert r_chat.status_code == 200
    assert r_chat.json()["is_configured"] is True

    r_audio = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/audio_transcription",
        headers=auth_headers,
        json={
            "primary_connection_id": groq_conn["id"],
            "primary_model": "whisper-large-v3-turbo",
            "config_json": {"language": "pt"},
        },
    )
    assert r_audio.status_code == 200
    assert r_audio.json()["primary_model"] == "whisper-large-v3-turbo"

    # 5. Catálogo seguro acessível para VIEWER, mas gestão bloqueada para outro tenant e MEMBER
    cat_res = await client.get(f"/api/v1/workspaces/{ws_id}/ai-providers/catalog", headers=auth_headers)
    assert cat_res.status_code == 200
    assert len(cat_res.json()["models"]) >= 5

    other_headers, _ = await _register_user_headers(client, "outsider_aip")
    forbidden_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=other_headers,
    )
    assert forbidden_res.status_code == 403

    member_headers, member_email = await _register_user_headers(client, "member_aip")
    add_mem = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=auth_headers,
        json={"email": member_email, "role": "member"},
    )
    assert add_mem.status_code in (200, 201)

    member_catalog = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/catalog",
        headers=member_headers,
    )
    assert member_catalog.status_code == 200
    member_conn_list = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=member_headers,
    )
    assert member_conn_list.status_code == 403


@pytest.mark.asyncio
async def test_gateway_fallback_and_telemetry_and_transcription(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]
    ws_uuid = uuid.UUID(ws_id)

    fail_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "Primária com Falha",
                "provider_slug": "openrouter",
                "api_key": "test-fail-primary-0001",
                "is_active": True,
            },
        )
    ).json()

    ok_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "Fallback Groq",
                "provider_slug": "groq",
                "api_key": "sk-demo-fallback-0002",
                "is_active": True,
            },
        )
    ).json()

    await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/chat",
        headers=auth_headers,
        json={
            "primary_connection_id": fail_conn["id"],
            "primary_model": "openai/gpt-4o-mini",
            "fallback_connection_id": ok_conn["id"],
            "fallback_model": "llama-3.3-70b-versatile",
        },
    )
    await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/audio_transcription",
        headers=auth_headers,
        json={
            "primary_connection_id": ok_conn["id"],
            "primary_model": "whisper-large-v3-turbo",
            "config_json": {"language": "pt"},
        },
    )

    chat_res = await chat_complete(
        db_session,
        workspace_id=ws_uuid,
        user_id=None,
        source_module="pytest_gateway",
        messages=[{"role": "user", "content": "Teste de fallback"}],
    )
    assert chat_res.used_fallback is True
    assert chat_res.provider_slug == "groq"

    audio_res = await transcribe_audio(
        db_session,
        workspace_id=ws_uuid,
        user_id=None,
        source_module="pytest_conversa",
        audio_bytes=b"OggS\x00\x02fake-audio-payload-1234567890",
        filename="voz.ogg",
        mime_type="audio/ogg",
    )
    assert "GROQ" in audio_res.text.upper() or "groq" in audio_res.text.lower()
    await db_session.commit()

    usage_res = await client.get(f"/api/v1/workspaces/{ws_id}/ai-providers/usage", headers=auth_headers)
    assert usage_res.status_code == 200
    usage_data = usage_res.json()
    assert usage_data["total_calls"] == 3
    assert usage_data["error_calls"] == 1
    assert usage_data["success_calls"] == 2


@pytest.mark.asyncio
async def test_legacy_ai_provider_config_auto_migrates_with_encv1(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    from sqlalchemy import select

    from src.slices.ai_chat.models import AiProviderConfig
    from src.slices.ai_providers.models import AiProviderConnection

    ws_id = test_workspace["id"]
    ws_uuid = uuid.UUID(ws_id)

    legacy = AiProviderConfig(
        workspace_id=ws_uuid,
        user_id=None,
        provider="openai_compatible",
        model="openai/gpt-4o-mini",
        api_key="sk-demo-legacy-migrated-7788",
        base_url="https://openrouter.ai/api/v1",
        is_active=True,
    )
    db_session.add(legacy)
    await db_session.commit()

    conns_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=auth_headers,
    )
    assert conns_res.status_code == 200
    conns = conns_res.json()
    assert len(conns) == 1
    assert conns[0]["provider_slug"] == "openrouter"
    assert conns[0]["api_key_last4"] == "7788"

    row = (
        await db_session.execute(
            select(AiProviderConnection).where(AiProviderConnection.workspace_id == ws_uuid)
        )
    ).scalar_one()
    assert row.api_key_encrypted.startswith("encv1:")

    routes_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes",
        headers=auth_headers,
    )
    assert routes_res.status_code == 200
    route_caps = {r["capability"] for r in routes_res.json()}
    assert route_caps == {"audio_transcription", "fast_task", "embeddings"}
    assert "chat" not in route_caps

    resolved_chat = await resolve_route(db_session, ws_uuid, "chat")
    assert resolved_chat.primary.connection.id == row.id
    assert resolved_chat.primary.model_id == "openai/gpt-4o-mini"


@pytest.mark.asyncio
async def test_openrouter_classify_modalities_and_output_modalities_all_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from src.slices.ai_providers.drivers import (
        DriverContext,
        OpenRouterDriver,
        _classify_model_capabilities,
    )

    assert _classify_model_capabilities(
        "openai/whisper-large-v3-turbo",
        {"architecture": {"output_modalities": ["transcription"]}},
    ) == ["audio_transcription"]
    assert _classify_model_capabilities(
        "intfloat/multilingual-e5-large",
        {"architecture": {"output_modalities": ["embeddings"]}},
    ) == ["embeddings"]
    assert _classify_model_capabilities(
        "openai/gpt-image-1",
        {"architecture": {"output_modalities": ["image"]}},
    ) == []
    assert _classify_model_capabilities(
        "elevenlabs/eleven-tts",
        {"architecture": {"output_modalities": ["speech"]}},
    ) == []
    assert _classify_model_capabilities(
        "runway/gen-4",
        {"architecture": {"output_modalities": ["video"]}},
    ) == []
    assert _classify_model_capabilities(
        "google/gemini-2.5-flash",
        {"architecture": {"output_modalities": ["text", "image"]}},
    ) == ["chat", "fast_task"]

    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        assert request.headers.get("HTTP-Referer")
        assert request.headers.get("X-Title") == "SoftForge"
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "openai/whisper-large-v3-turbo",
                        "name": "OpenAI: Whisper Large v3 Turbo",
                        "architecture": {"output_modalities": ["transcription"]},
                        "pricing": {"prompt": "0.000001"},
                    },
                    {
                        "id": "openai/text-embedding-3-small",
                        "name": "OpenAI: Text Embedding 3 Small",
                        "context_length": 8191,
                        "architecture": {"output_modalities": ["embeddings"]},
                    },
                    {
                        "id": "openai/gpt-image-1",
                        "name": "OpenAI: GPT Image 1",
                        "architecture": {"output_modalities": ["image"]},
                    },
                    {
                        "id": "openai/gpt-4o-mini",
                        "name": "OpenAI: GPT-4o Mini",
                        "context_length": 128000,
                        "architecture": {"output_modalities": ["text"]},
                    },
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def mock_async_client(*_args: object, **kwargs: object) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_async_client(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("src.slices.ai_providers.drivers.httpx.AsyncClient", mock_async_client)

    driver = OpenRouterDriver()
    assert "audio_transcription" in driver.supported_capabilities
    demo_ids = {m.model_id: m.capabilities for m in driver._demo_models()}
    assert demo_ids["openai/whisper-large-v3-turbo"] == ["audio_transcription"]

    models = await driver.list_models(DriverContext(api_key="sk-or-v1-live-test-key"))
    assert captured_urls == ["https://openrouter.ai/api/v1/models?output_modalities=all"]
    by_id = {m.model_id: m for m in models}
    assert by_id["openai/whisper-large-v3-turbo"].capabilities == ["audio_transcription"]
    assert by_id["openai/text-embedding-3-small"].capabilities == ["embeddings"]
    assert by_id["openai/gpt-image-1"].capabilities == []
    assert by_id["openai/gpt-4o-mini"].capabilities == ["chat", "fast_task"]


@pytest.mark.asyncio
async def test_openrouter_native_json_audio_transcription_and_telemetry(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import base64
    import json

    import httpx
    from sqlalchemy import select

    from src.slices.ai_providers.models import AiUsageLog

    captured_requests: list[tuple[str, str, bytes]] = []
    sample_audio = b"OggS\x00\x02openrouter-whatsapp-voice-payload"

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append((request.method, request.headers.get("Content-Type", ""), request.content))
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "openai/whisper-large-v3-turbo"
        assert body["language"] == "pt"
        assert body["input_audio"]["format"] == "ogg"
        assert base64.b64decode(body["input_audio"]["data"]) == sample_audio
        assert "response_format" not in body
        return httpx.Response(
            200,
            json={
                "text": "Transcrição OpenRouter validada.",
                "language": "pt",
                "usage": {"seconds": 4.25, "cost": 0.00018},
            },
        )

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def mock_async_client(*_args: object, **kwargs: object) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_async_client(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("src.slices.ai_providers.drivers.httpx.AsyncClient", mock_async_client)

    ws_id = test_workspace["id"]
    ws_uuid = uuid.UUID(ws_id)
    or_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "OpenRouter Áudio",
                "provider_slug": "openrouter",
                "api_key": "sk-or-v1-live-test-key",
                "is_active": True,
            },
        )
    ).json()

    r_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/audio_transcription",
        headers=auth_headers,
        json={
            "primary_connection_id": or_conn["id"],
            "primary_model": "openai/whisper-large-v3-turbo",
            "config_json": {"language": "pt"},
        },
    )
    assert r_res.status_code == 200

    tr_res = await transcribe_audio(
        db_session,
        workspace_id=ws_uuid,
        user_id=None,
        source_module="conversa_inbox",
        audio_bytes=sample_audio,
        filename="mensagem.oga",
        mime_type="audio/ogg; codecs=opus",
    )
    await db_session.commit()

    assert len(captured_requests) == 1
    assert "application/json" in captured_requests[0][1]
    assert tr_res.text == "Transcrição OpenRouter validada."
    assert tr_res.audio_seconds == pytest.approx(4.25)
    assert tr_res.estimated_cost_usd == pytest.approx(0.00018)

    log_row = (
        await db_session.execute(
            select(AiUsageLog).where(
                AiUsageLog.workspace_id == ws_uuid,
                AiUsageLog.capability == "audio_transcription",
            )
        )
    ).scalar_one()
    assert log_row.provider_slug == "openrouter"
    assert log_row.model_id == "openai/whisper-large-v3-turbo"
    assert log_row.audio_seconds == pytest.approx(4.25)
    assert log_row.estimated_cost_usd == pytest.approx(0.00018)


@pytest.mark.asyncio
async def test_openrouter_transcription_multipart_fallback_on_415(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from src.slices.ai_providers.drivers import DriverContext, OpenRouterDriver

    calls: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ct = request.headers.get("Content-Type", "")
        calls.append({"content_type": ct, "body": request.content.decode("latin-1", errors="ignore")})
        if len(calls) == 1:
            assert "application/json" in ct
            return httpx.Response(415, text="Unsupported Media Type for JSON input_audio")
        assert "multipart/form-data" in ct
        body_str = calls[-1]["body"]
        assert "Content-Type: audio/ogg\r\n" in body_str
        assert "codecs=opus" not in body_str
        assert "verbose_json" not in body_str
        return httpx.Response(
            200,
            json={
                "text": "Transcrição via fallback multipart.",
                "duration": 2.5,
                "cost": 0.0001,
            },
        )

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def mock_async_client(*_args: object, **kwargs: object) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_async_client(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("src.slices.ai_providers.drivers.httpx.AsyncClient", mock_async_client)

    res = await OpenRouterDriver().transcribe_audio(
        DriverContext(api_key="sk-or-v1-live-test-key"),
        "openai/whisper-large-v3-turbo",
        b"OggS\x00\x02fallback-bytes",
        filename="voz.opus",
        mime_type="audio/ogg; codecs=opus",
        language="pt",
    )
    assert len(calls) == 2
    assert res.text == "Transcrição via fallback multipart."
    assert res.audio_seconds == pytest.approx(2.5)
    assert res.estimated_cost_usd == pytest.approx(0.0001)


@pytest.mark.asyncio
async def test_ai_providers_catalog_filters_by_capability_and_lists_active_connections(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    or_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "OpenRouter Chat",
                "provider_slug": "openrouter",
                "api_key": "sk-demo-or-cat-1111",
                "is_active": True,
            },
        )
    ).json()
    groq_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "Groq Áudio e Chat",
                "provider_slug": "groq",
                "api_key": "sk-demo-groq-cat-2222",
                "is_active": True,
            },
        )
    ).json()
    inactive_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "OpenAI Inativa",
                "provider_slug": "openai",
                "api_key": "sk-demo-inactive-3333",
                "is_active": False,
            },
        )
    ).json()

    await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{or_conn['id']}/sync-models",
        headers=auth_headers,
    )
    await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections/{groq_conn['id']}/sync-models",
        headers=auth_headers,
    )
    emb_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/models",
        headers=auth_headers,
        json={
            "connection_id": or_conn["id"],
            "model_id": "openai/text-embedding-3-small",
            "display_name": "Text Embedding 3 Small",
            "capabilities_json": ["embeddings"],
            "is_enabled": True,
        },
    )
    assert emb_res.status_code == 201

    viewer_headers, viewer_email = await _register_user_headers(client, "viewer_cat")
    add_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=auth_headers,
        json={"email": viewer_email, "role": "viewer"},
    )
    assert add_res.status_code in (200, 201)

    chat_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/catalog?capability=chat",
        headers=viewer_headers,
    )
    assert chat_res.status_code == 200
    assert "sk-demo" not in chat_res.text
    assert "encv1:" not in chat_res.text

    chat_data = chat_res.json()
    conn_ids = {c["id"] for c in chat_data["connections"]}
    assert or_conn["id"] in conn_ids
    assert groq_conn["id"] in conn_ids
    assert inactive_conn["id"] not in conn_ids

    chat_model_ids = {m["model_id"] for m in chat_data["models"]}
    assert len(chat_model_ids) >= 1
    assert all("chat" in m["capabilities"] for m in chat_data["models"])
    assert "whisper-large-v3-turbo" not in chat_model_ids
    assert "openai/text-embedding-3-small" not in chat_model_ids

    audio_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/ai-providers/catalog?capability=audio_transcription",
        headers=auth_headers,
    )
    assert audio_res.status_code == 200
    audio_model_ids = {m["model_id"] for m in audio_res.json()["models"]}
    assert "whisper-large-v3-turbo" in audio_model_ids
    assert "openai/text-embedding-3-small" not in audio_model_ids
