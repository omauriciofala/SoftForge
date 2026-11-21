"""Testes automatizados da fatia `ai_providers` (cifragem, RBAC, discovery, roteamento, fallback e telemetria)."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.ai_providers.crypto import decrypt_api_key, encrypt_api_key, mask_api_key
from src.slices.ai_providers.gateway import chat_complete, transcribe_audio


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
    chat_route = next(r for r in routes_res.json() if r["capability"] == "chat")
    assert chat_route["is_configured"] is True
    assert chat_route["primary_model"] == "openai/gpt-4o-mini"
