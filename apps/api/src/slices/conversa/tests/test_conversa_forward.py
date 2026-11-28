"""Testes automatizados do encaminhamento multi-destino (`/conversa/messages/forward`)."""

import base64
import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    email = f"fwd_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Operador Forward"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Forward", "slug": f"fwd-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    return ws_res.json()["id"], headers


@pytest.mark.asyncio
async def test_forward_media_album_and_caption_override_across_targets(client: AsyncClient) -> None:
    """Valida encaminhamento de imagem/álbum sem re-upload para thread, contato, pessoa e grupo com deduplicação."""
    ws_id, headers = await _setup_workspace(client)

    # 1. Criar contatos, pessoa e grupo de destino
    c1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={"channel": "whatsapp", "wa_identity": "5511991112222", "phone": "5511991112222", "name": "Cliente Um"},
        headers=headers,
    )
    assert c1.status_code == 201
    contact_1_id = c1.json()["id"]

    c2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={"channel": "whatsapp", "wa_identity": "5511993334444", "phone": "5511993334444", "name": "Cliente Dois"},
        headers=headers,
    )
    assert c2.status_code == 201
    contact_2_id = c2.json()["id"]

    # Thread já aberta para Cliente Um
    t1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": contact_1_id, "channel": "whatsapp"},
        headers=headers,
    )
    assert t1.status_code == 201
    thread_1_id = t1.json()["id"]

    # Pessoa ainda sem contato no Conversa
    p_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Fornecedor Alfa",
            "person_type": "PJ",
            "ct_whatsapp_phone": "(31) 98877-6655",
            "is_supplier": True,
        },
        headers=headers,
    )
    assert p_res.status_code in (200, 201)
    person_id = p_res.json()["id"]

    # Grupo monitorado
    g_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363099999@g.us",
            "instance_name": "principal",
            "subject": "Obra Central",
            "participant_count": 5,
            "is_monitored": True,
        },
        headers=headers,
    )
    assert g_res.status_code == 201
    group_id = g_res.json()["id"]

    # 2. Subir 2 imagens em thread origem para obter stored_file_id válido
    png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake_png_bytes").decode("ascii")
    img1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_1_id}/messages",
        json={
            "message_type": "image",
            "body": "Legenda original foto 1",
            "media_data": png_b64,
            "media_filename": "foto1.png",
            "media_mime_type": "image/png",
        },
        headers=headers,
    )
    assert img1.status_code == 201
    sf_id_1 = img1.json()["stored_file_id"]
    assert sf_id_1 is not None

    img2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_1_id}/messages",
        json={
            "message_type": "image",
            "body": "[image]",
            "media_data": png_b64,
            "media_filename": "foto2.png",
            "media_mime_type": "image/png",
        },
        headers=headers,
    )
    assert img2.status_code == 201
    sf_id_2 = img2.json()["stored_file_id"]
    assert sf_id_2 is not None

    # 3. Encaminhar álbum de 2 imagens para:
    #    - thread_1 (aberta) + contact_1 (duplicado da thread_1, deve ser deduplicado!)
    #    - contact_2 (sem thread -> cria thread automaticamente)
    #    - person_id (cria contato + thread automaticamente)
    #    - group_id (grupo)
    fwd = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/messages/forward",
        json={
            "items": [
                {
                    "message_type": "image",
                    "body": "Legenda original foto 1",
                    "stored_file_id": sf_id_1,
                    "media_filename": "foto1.png",
                    "media_mime_type": "image/png",
                },
                {
                    "message_type": "image",
                    "body": "[image]",
                    "stored_file_id": sf_id_2,
                    "media_filename": "foto2.png",
                    "media_mime_type": "image/png",
                },
            ],
            "targets": [
                {"kind": "thread", "target_id": thread_1_id},
                {"kind": "contact", "target_id": contact_1_id},
                {"kind": "contact", "target_id": contact_2_id},
                {"kind": "person", "target_id": person_id},
                {"kind": "group", "target_id": group_id},
            ],
            "caption_override": "Legenda revisada no encaminhamento",
        },
        headers=headers,
    )
    assert fwd.status_code == 201
    fwd_body = fwd.json()
    assert fwd_body["failed_count"] == 0
    # 4 destinos únicos após deduplicar thread_1 + contact_1
    assert fwd_body["succeeded_count"] == 4
    assert fwd_body["total_targets"] == 4

    # Verificar que Cliente Dois recebeu a nova thread com as 2 imagens em mesmo album_id e legenda apenas na 1ª
    c2_threads = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{contact_2_id}/threads",
        headers=headers,
    )
    assert c2_threads.status_code == 200
    assert len(c2_threads.json()) == 1
    c2_thread_id = c2_threads.json()[0]["id"]

    c2_msgs = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{c2_thread_id}/messages",
        headers=headers,
    )
    assert c2_msgs.status_code == 200
    msgs_data = c2_msgs.json()
    assert len(msgs_data) == 2
    assert msgs_data[0]["body"] == "Legenda revisada no encaminhamento"
    assert msgs_data[1]["body"] == "[image]"
    assert msgs_data[0]["album_id"] is not None
    assert msgs_data[0]["album_id"] == msgs_data[1]["album_id"]
    assert msgs_data[0]["stored_file_id"] == sf_id_1
    assert msgs_data[1]["stored_file_id"] == sf_id_2
    assert msgs_data[0]["quoted_message_id"] is None

    # Verificar envio no grupo + remoção total de legenda (caption_override="")
    fwd_clean = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/messages/forward",
        json={
            "items": [
                {
                    "message_type": "image",
                    "body": "Legenda que deve sumir",
                    "stored_file_id": sf_id_1,
                    "media_filename": "foto1.png",
                    "media_mime_type": "image/png",
                }
            ],
            "targets": [{"kind": "group", "target_id": group_id}],
            "caption_override": "",
        },
        headers=headers,
    )
    assert fwd_clean.status_code == 201
    assert fwd_clean.json()["succeeded_count"] == 1

    grp_msgs = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        headers=headers,
    )
    assert grp_msgs.status_code == 200
    g_items = grp_msgs.json()
    assert len(g_items) == 3
    assert g_items[0]["body"] == "*Operador Forward:*\nLegenda revisada no encaminhamento"
    assert g_items[2]["body"] == "[image]"
