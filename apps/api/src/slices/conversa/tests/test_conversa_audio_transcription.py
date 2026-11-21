"""Testes automatizados de transcrição sob demanda de áudios no Conversa (Inbox + Grupos)."""

from __future__ import annotations

import base64
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.conversa.models import ConversaThreadMessage


@pytest.mark.asyncio
async def test_conversa_audio_transcription_inbox_groups_cache_dedup_and_search(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Criar contato, thread e grupo
    c_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        headers=auth_headers,
        json={
            "channel": "whatsapp",
            "wa_identity": "5511998887777",
            "phone": "5511998887777",
            "name": "Cliente Áudio",
        },
    )
    assert c_res.status_code == 201
    contact_id = c_res.json()["id"]

    t_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        headers=auth_headers,
        json={"contact_id": contact_id, "channel": "whatsapp"},
    )
    assert t_res.status_code == 201
    thread_id = t_res.json()["id"]

    g_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        headers=auth_headers,
        json={
            "group_jid": "120363888777@g.us",
            "instance_name": "principal",
            "subject": "Grupo Áudios",
            "participant_count": 3,
            "is_monitored": True,
        },
    )
    assert g_res.status_code == 201
    group_id = g_res.json()["id"]

    audio_b64 = base64.b64encode(b"OggS\x00\x02sample-audio-bytes-for-whisper-test-1234").decode(
        "ascii"
    )

    # 2. Enviar áudio outbound na thread + criar áudio inbound apontando para o mesmo arquivo
    out_msg = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
            headers=auth_headers,
            json={
                "message_type": "audio",
                "body": "[audio]",
                "media_data": audio_b64,
                "media_filename": "voz_saida.ogg",
                "media_mime_type": "audio/ogg",
            },
        )
    )
    assert out_msg.status_code == 201
    out_data = out_msg.json()
    assert out_data["transcription_status"] == "none"

    inbound_msg = ConversaThreadMessage(
        workspace_id=uuid.UUID(ws_id),
        thread_id=uuid.UUID(thread_id),
        direction="inbound",
        sender_type="contact",
        sender_name="Cliente Áudio",
        message_type="audio",
        body="[audio]",
        media_url=out_data["media_url"],
        media_mime_type="audio/ogg",
        status="delivered",
    )
    db_session.add(inbound_msg)
    await db_session.commit()
    await db_session.refresh(inbound_msg)

    # Áudio no grupo usando o mesmo stored_file_id (testará dedup por stored_file_id)
    grp_msg = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
            headers=auth_headers,
            json={
                "message_type": "audio",
                "body": "[audio]",
                "stored_file_id": out_data["stored_file_id"],
            },
        )
    )
    assert grp_msg.status_code == 201
    grp_msg_id = grp_msg.json()["id"]

    # 3. Antes de configurar rota audio_transcription, deve falhar limpo e gravar status=failed
    fail_tr = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages/{out_data['id']}/transcribe",
        headers=auth_headers,
    )
    assert fail_tr.status_code == 400

    msgs_after_fail = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
            headers=auth_headers,
        )
    ).json()
    out_after_fail = next(m for m in msgs_after_fail if m["id"] == out_data["id"])
    assert out_after_fail["transcription_status"] == "failed"

    # 4. Configurar Groq no Catálogo para `audio_transcription`
    groq_conn = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
            headers=auth_headers,
            json={
                "name": "Groq Whisper",
                "provider_slug": "groq",
                "api_key": "sk-demo-groq-audio-5555",
            },
        )
    ).json()
    await client.put(
        f"/api/v1/workspaces/{ws_id}/ai-providers/routes/audio_transcription",
        headers=auth_headers,
        json={
            "primary_connection_id": groq_conn["id"],
            "primary_model": "whisper-large-v3-turbo",
            "config_json": {"language": "pt"},
        },
    )

    # 5. Transcrever áudio outbound no Inbox
    ok_out = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages/{out_data['id']}/transcribe",
        headers=auth_headers,
    )
    assert ok_out.status_code == 200
    assert ok_out.json()["transcription_status"] == "completed"
    assert "whisper-large-v3-turbo" in ok_out.json()["transcription_text"]

    # 6. Chamada repetida (force=False) deve usar cache e não gerar nova chamada em ai_usage_logs
    ok_cached = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages/{out_data['id']}/transcribe",
        headers=auth_headers,
    )
    assert ok_cached.status_code == 200

    # 7. Transcrever áudio inbound + áudio no grupo com mesmo stored_file_id deve reaproveitar cache (dedup)
    ok_in = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages/{inbound_msg.id}/transcribe",
        headers=auth_headers,
    )
    assert ok_in.status_code == 200
    assert ok_in.json()["transcription_status"] == "completed"

    ok_grp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages/{grp_msg_id}/transcribe",
        headers=auth_headers,
    )
    assert ok_grp.status_code == 200
    assert ok_grp.json()["transcription_status"] == "completed"

    usage_before_force = (
        await client.get(f"/api/v1/workspaces/{ws_id}/ai-providers/usage", headers=auth_headers)
    ).json()
    assert usage_before_force["total_calls"] == 1

    # 8. force=True deve re-executar no gateway
    ok_force = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages/{grp_msg_id}/transcribe",
        headers=auth_headers,
        json={"force": True, "language": "pt"},
    )
    assert ok_force.status_code == 200
    usage_after_force = (
        await client.get(f"/api/v1/workspaces/{ws_id}/ai-providers/usage", headers=auth_headers)
    ).json()
    assert usage_after_force["total_calls"] == 2

    # 9. Busca por texto transcrito (`?q=whisper-large-v3-turbo`) encontra thread, grupo e mensagens
    found_threads = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads",
            params={"q": "whisper-large-v3-turbo"},
            headers=auth_headers,
        )
    ).json()
    assert any(t["id"] == thread_id for t in found_threads)

    found_groups = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups",
            params={"q": "whisper-large-v3-turbo"},
            headers=auth_headers,
        )
    ).json()
    assert any(g["id"] == group_id for g in found_groups)

    found_msgs = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
            params={"q": "whisper-large-v3-turbo"},
            headers=auth_headers,
        )
    ).json()
    assert len(found_msgs) == 2
