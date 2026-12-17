import uuid

import httpx
import pytest
from httpx import AsyncClient


@pytest.fixture(autouse=True)
def mock_whatsapp_gateway_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isola testes da fatia do WhatsApp para não interferir na conexão real do gateway."""
    real_async_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "/api/sessions" in url_str:
            if request.method == "POST" and url_str.rstrip("/").endswith("/api/sessions"):
                return httpx.Response(200, json={
                    "instance_id": "mock_id",
                    "status": "qr_ready",
                    "qr_code": "mock_qr",
                    "qr_base64": "data:image/png;base64,mock"
                })
            elif request.method == "GET" and "/qr" in url_str:
                return httpx.Response(200, json={
                    "instance_id": "mock_id",
                    "status": "qr_ready",
                    "qr_code": "mock_qr",
                    "qr_base64": "data:image/png;base64,mock"
                })
            elif request.method == "GET" and "/status" in url_str:
                return httpx.Response(200, json={
                    "instance_id": "mock_id",
                    "status": "qr_ready",
                    "connected": False,
                    "logged_in": False,
                    "phone": ""
                })
            elif request.method == "POST" and "/reconnect" in url_str:
                return httpx.Response(200, json={
                    "ok": True,
                    "status": "connected",
                    "jid": "5511999998888@s.whatsapp.net",
                })
            elif request.method == "GET" and "/groups" in url_str:
                return httpx.Response(200, json={
                    "data": [
                        {
                            "JID": "120363048888@g.us",
                            "Name": "Grupo Obra Norte",
                            "subject": "Grupo Obra Norte",
                            "participant_count": 12,
                        }
                    ],
                })
            elif request.method == "GET" and "/avatar" in url_str:
                return httpx.Response(
                    200,
                    content=b"\xff\xd8\xff\xe0" + (b"x" * 160),
                    headers={"content-type": "image/jpeg"},
                )
            elif request.method == "POST" and "/download-media" in url_str:
                return httpx.Response(200, json={
                    "data_base64": "aGVsbG8td2hhdHNhcHAtZTJl",
                    "mimetype": "image/jpeg",
                    "size_bytes": 18,
                })
            elif request.method == "POST" and (
                "/reactions" in url_str
                or "/edit" in url_str
                or "/revoke" in url_str
                or "/presence" in url_str
                or "/read" in url_str
                or "/config" in url_str
                or "/history-sync" in url_str
            ):
                return httpx.Response(200, json={"ok": True, "message_id": "proto_ack_1"})
            elif request.method == "DELETE":
                return httpx.Response(200, json={
                    "status": "disconnected"
                })
            elif request.method == "POST" and "/messages" in url_str:
                return httpx.Response(200, json={
                    "message_id": f"mock_msg_{uuid.uuid4().hex[:8]}",
                    "status": "sent",
                    "media_url": "http://localhost:8085/media/mock_id/file.bin",
                })
            elif request.method == "POST" and "/sync" in url_str:
                return httpx.Response(200, json={
                    "status": "synced",
                    "instance_id": "mock_id",
                    "groups_count": 2,
                    "contacts_count": 5,
                })
        return httpx.Response(404, json={"error": "not found"})

    mock_transport = httpx.MockTransport(handler)

    class PatchedAsyncClient(real_async_client):
        def __init__(self, *args, **kwargs):
            if "transport" not in kwargs:
                kwargs["transport"] = mock_transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("httpx.AsyncClient", PatchedAsyncClient)
    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", PatchedAsyncClient)
    monkeypatch.setattr("src.slices.whatsapp.hub_api.httpx.AsyncClient", PatchedAsyncClient)


@pytest.mark.asyncio
async def test_whatsapp_instance_crud_and_rbac(client: AsyncClient) -> None:
    """Valida o ciclo completo de CRUD de instâncias de WhatsApp com proteção de workspace."""
    # 1. Registrar usuário e obter token
    email = f"wa_user_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "WA Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Criar workspace
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WhatsApp Org", "slug": f"wa-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    workspace_id = ws_resp.json()["id"]

    # 3. Criar instância de WhatsApp
    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Atendimento Comercial", "phone_number": "+5511999998888"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst_data = inst_resp.json()
    assert inst_data["name"] == "Atendimento Comercial"
    assert inst_data["status"] == "disconnected"
    instance_id = inst_data["id"]

    # 4. Listar instâncias
    list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        headers=headers,
    )
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) >= 1
    assert any(i["id"] == instance_id for i in items)

    # 5. Obter por ID
    get_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
        headers=headers,
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == instance_id

    # 6. Atualizar instância
    patch_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
        json={"name": "Suporte Nível 2", "is_active": True},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Suporte Nível 2"

    # 7. Excluir instância
    del_resp = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
        headers=headers,
    )
    assert del_resp.status_code == 204

    # 8. Confirmar que não existe mais (404)
    get_after_del = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
        headers=headers,
    )
    assert get_after_del.status_code == 404


@pytest.mark.asyncio
async def test_whatsapp_session_start_qr_and_disconnect(client: AsyncClient) -> None:
    """Valida inicialização de sessão, consulta de status/QR Code e desconexão."""
    email = f"wa_sess_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Sess Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Sess Workspace", "slug": f"wa-sess-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Canal Notificações"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    # 1. Iniciar sessão (start)
    start_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/start",
        headers=headers,
    )
    assert start_resp.status_code == 200
    start_data = start_resp.json()
    assert start_data["instance_id"] == instance_id
    assert start_data["status"] in ("qr_ready", "connected")

    # 2. Obter QR Code
    qr_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/qr",
        headers=headers,
    )
    assert qr_resp.status_code == 200
    assert qr_resp.json()["instance_id"] == instance_id

    # 3. Consultar status da instância
    status_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/status",
        headers=headers,
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["instance_id"] == instance_id

    # 4. Desconectar sessão
    disc_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/disconnect",
        headers=headers,
    )
    assert disc_resp.status_code == 200
    assert disc_resp.json()["status"] == "disconnected"


@pytest.mark.asyncio
async def test_whatsapp_message_send_and_history(client: AsyncClient) -> None:
    """Valida o envio e listagem de histórico de mensagens de uma instância."""
    email = f"wa_msg_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Msg Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Msg Org", "slug": f"msg-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Canal Alertas", "phone_number": "+5511988887777"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    # Envio de mensagem
    send_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages",
        json={
            "to_phone": "5511999990000",
            "content": "Olá! Sua fatura do SoftForge foi aprovada.",
        },
        headers=headers,
    )
    assert send_resp.status_code == 201
    msg_data = send_resp.json()
    assert msg_data["to_phone"] == "5511999990000"
    assert msg_data["direction"] == "outbound"
    assert msg_data["content"] == "Olá! Sua fatura do SoftForge foi aprovada."

    # Listar histórico de mensagens da instância
    hist_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages",
        headers=headers,
    )
    assert hist_resp.status_code == 200
    messages = hist_resp.json()
    assert len(messages) >= 1
    assert messages[0]["content"] == "Olá! Sua fatura do SoftForge foi aprovada."


@pytest.mark.asyncio
async def test_whatsapp_webhook_processing(client: AsyncClient) -> None:
    """Valida o recebimento de webhooks do microserviço whatsmeow."""
    email = f"wa_wh_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "WH Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WH Org", "slug": f"wh-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Instancia Webhook"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    # 1. Simular evento de conexão do gateway
    conn_payload = {
        "event": "whatsapp.instance.connected",
        "payload": {
            "instance_id": instance_id,
            "phone": "5511977776666",
            "status": "connected",
        },
    }
    wh_conn_resp = await client.post("/api/v1/whatsapp/webhook", json=conn_payload)
    assert wh_conn_resp.status_code == 200
    assert wh_conn_resp.json()["status"] == "processed"

    # Verificar se instância foi atualizada
    inst_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
        headers=headers,
    )
    assert inst_check.json()["status"] == "connected"
    assert inst_check.json()["phone_number"] == "5511977776666"

    # 2. Simular mensagem recebida (inbound)
    msg_payload = {
        "event": "whatsapp.message.received",
        "payload": {
            "instance_id": instance_id,
            "message_id": "WA_MSG_12345",
            "from_phone": "5511911112222",
            "content": "Gostaria de saber mais sobre o plano Pro",
        },
    }
    wh_msg_resp = await client.post("/api/v1/whatsapp/webhook", json=msg_payload)
    assert wh_msg_resp.status_code == 200
    assert wh_msg_resp.json()["status"] == "processed"

    # 3. Simular evento vazio (ex: metadados, protocolo ou reação sem texto/mídia)
    empty_payload = {
        "event": "whatsapp.message.received",
        "payload": {
            "instance_id": instance_id,
            "message_id": "WA_EMPTY_999",
            "from_phone": "5511911112222",
            "content": "",
            "media_type": "text",
        },
    }
    wh_empty_resp = await client.post("/api/v1/whatsapp/webhook", json=empty_payload)
    assert wh_empty_resp.status_code == 200
    assert wh_empty_resp.json()["status"] == "ignored"

    # Verificar que o histórico NÃO contém [Text]
    hist_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages",
        headers=headers,
    )
    for m in hist_check.json():
        assert m["content"] != "[Text]"
        assert m["content"] != "[text]"


@pytest.mark.asyncio
async def test_whatsapp_multi_tenant_isolation(client: AsyncClient) -> None:
    """Garante que usuários de workspaces distintos não conseguem ver ou alterar instâncias alheias."""
    # Usuário A / Workspace A
    email_a = f"wa_a_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email_a, "password": "Password123!", "full_name": "User A"},
    )
    login_a = await client.post(
        "/api/v1/auth/login",
        json={"email": email_a, "password": "Password123!"},
    )
    headers_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
    ws_a = await client.post(
        "/api/v1/workspaces",
        json={"name": "Org A", "slug": f"org-a-{uuid.uuid4().hex[:6]}"},
        headers=headers_a,
    )
    workspace_a_id = ws_a.json()["id"]

    # Cria instância no Workspace A
    inst_a = await client.post(
        f"/api/v1/workspaces/{workspace_a_id}/whatsapp/instances",
        json={"name": "Instância Privada A"},
        headers=headers_a,
    )
    instance_a_id = inst_a.json()["id"]

    # Usuário B / Workspace B
    email_b = f"wa_b_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email_b, "password": "Password123!", "full_name": "User B"},
    )
    login_b = await client.post(
        "/api/v1/auth/login",
        json={"email": email_b, "password": "Password123!"},
    )
    headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}
    ws_b = await client.post(
        "/api/v1/workspaces",
        json={"name": "Org B", "slug": f"org-b-{uuid.uuid4().hex[:6]}"},
        headers=headers_b,
    )
    workspace_b_id = ws_b.json()["id"]

    # Usuário B tenta acessar a instância do Workspace A no escopo de A -> 403 (não é membro)
    unauth_resp = await client.get(
        f"/api/v1/workspaces/{workspace_a_id}/whatsapp/instances/{instance_a_id}",
        headers=headers_b,
    )
    assert unauth_resp.status_code == 403

    # Usuário B tenta acessar a instância do Workspace A forjando no escopo do seu próprio Workspace B -> 404
    cross_resp = await client.get(
        f"/api/v1/workspaces/{workspace_b_id}/whatsapp/instances/{instance_a_id}",
        headers=headers_b,
    )
    assert cross_resp.status_code == 404


@pytest.mark.asyncio
async def test_whatsapp_conversations_code_and_media(client: AsyncClient) -> None:
    """Valida identificador #xxxx por conversa, envio de mídia e segregação de anexos."""
    email = f"wa_media_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Media Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Media Org", "slug": f"media-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Instância Mídia e Conversas"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    # 1. Enviar mensagem de texto e validar criação da conversa com código #xxxx
    send_text = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages",
        json={"to_phone": "559990107004", "content": "Olá, iniciando atendimento!"},
        headers=headers,
    )
    assert send_text.status_code == 201
    text_data = send_text.json()
    assert text_data["conversation_id"] is not None
    assert text_data["conversation_code"] is not None
    assert text_data["conversation_code"].startswith("#")
    assert len(text_data["conversation_code"]) == 5
    conv_id = text_data["conversation_id"]
    conv_code = text_data["conversation_code"]

    # 2. Listar conversas da instância
    conv_list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/conversations",
        headers=headers,
    )
    assert conv_list_resp.status_code == 200
    convs = conv_list_resp.json()
    assert len(convs) == 1
    assert convs[0]["id"] == conv_id
    assert convs[0]["code"] == conv_code
    assert convs[0]["contact_phone"] == "559990107004"
    assert convs[0]["last_message"] is not None
    assert convs[0]["last_message"]["content"] == "Olá, iniciando atendimento!"

    # 3. Enviar imagem com legenda
    send_img = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages/media",
        json={
            "to_phone": "559990107004",
            "media_type": "image",
            "media_data": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
            "filename": "comprovante.jpg",
            "caption": "Segue o comprovante de pagamento",
        },
        headers=headers,
    )
    assert send_img.status_code == 201
    img_data = send_img.json()
    assert img_data["conversation_id"] == conv_id
    assert img_data["conversation_code"] == conv_code
    assert img_data["media_type"] == "image"
    assert img_data["media_url"] is not None
    assert img_data["media_filename"] == "comprovante.jpg"
    assert img_data["caption"] == "Segue o comprovante de pagamento"

    # 4. Enviar áudio nativo (PTT voice note)
    send_audio = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages/media",
        json={
            "to_phone": "559990107004",
            "media_type": "audio",
            "media_data": "data:audio/ogg;base64,T2dnUwACAAAAAAAA",
            "filename": "audio.ogg",
            "is_voice_note": True,
        },
        headers=headers,
    )
    assert send_audio.status_code == 201
    audio_data = send_audio.json()
    assert audio_data["conversation_id"] == conv_id
    assert audio_data["media_type"] == "audio"

    # 5. Listar anexos de mídia da conversa #xxxx
    media_list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/conversations/{conv_id}/media",
        headers=headers,
    )
    assert media_list_resp.status_code == 200
    media_items = media_list_resp.json()
    assert len(media_items) == 2
    types = [m["media_type"] for m in media_items]
    assert "image" in types
    assert "audio" in types

    # 6. Filtrar mídia por tipo
    images_only_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/conversations/{conv_id}/media?media_type=image",
        headers=headers,
    )
    assert images_only_resp.status_code == 200
    assert len(images_only_resp.json()) == 1
    assert images_only_resp.json()[0]["media_type"] == "image"


@pytest.mark.asyncio
async def test_whatsapp_bridge_to_conversa_and_history_sync(client: AsyncClient) -> None:
    """Valida a unificação automática: mensagens 1:1, grupos (@g.us) e HistorySync alimentam o App Conversa."""
    email = f"wa_bridge_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Bridge Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Bridge Org", "slug": f"bridge-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Atendimento Principal", "phone_number": "559990107004"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    # 1. Webhook de mensagem 1:1 recebida com áudio
    in_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": instance_id,
                "message_id": "MSG_AUDIO_001",
                "from_phone": "559990107005",
                "contact_name": "Cliente Audio",
                "is_from_me": False,
                "content": "",
                "media_type": "audio",
                "media_url": f"http://localhost:8085/media/{instance_id}/AC001.ogg",
                "media_mimetype": "audio/ogg",
            },
        },
    )
    assert in_resp.status_code == 200
    assert in_resp.json()["status"] == "processed"

    # Verificar se a conversa e o contato apareceram na Caixa de Entrada do Conversa
    threads_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        headers=headers,
    )
    assert threads_resp.status_code == 200
    threads = threads_resp.json()
    assert len(threads) == 1
    assert threads[0]["contact_name"] == "Cliente Audio"
    assert threads[0]["unread_count"] == 1

    msgs_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{threads[0]['id']}/messages",
        headers=headers,
    )
    assert msgs_resp.status_code == 200
    t_msgs = msgs_resp.json()
    assert len(t_msgs) == 1
    assert t_msgs[0]["message_type"] == "audio"
    assert t_msgs[0]["media_url"] == f"/api/v1/whatsapp/media/{instance_id}/AC001.ogg"

    # 2. Webhook de mensagem de grupo (@g.us)
    grp_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": instance_id,
                "message_id": "GRP_MSG_001",
                "group_jid": "120363049999@g.us",
                "group_name": "Equipe Comercial VIP",
                "participant_count": 18,
                "sender_jid": "5511988887777@s.whatsapp.net",
                "sender_phone": "5511988887777",
                "sender_name": "Carlos Vendas",
                "is_from_me": False,
                "content": "Bom dia time, novo lead fechado!",
            },
        },
    )
    assert grp_resp.status_code == 200

    groups_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        headers=headers,
    )
    assert groups_list.status_code == 200
    groups = groups_list.json()
    assert len(groups) == 1
    assert groups[0]["subject"] == "Equipe Comercial VIP"
    assert groups[0]["participant_count"] == 18

    # 3. Webhook de HistorySync (importação inicial ao parear)
    hist_sync_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": instance_id,
                "contacts": [
                    {"phone": "5511944443333", "contact_name": "Maria Histórico"},
                ],
                "conversations": [
                    {
                        "phone": "5511944443333",
                        "contact_name": "Maria Histórico",
                        "messages": [
                            {
                                "message_id": "HIST_1",
                                "content": "Olá, vocês atendem aos sábados?",
                                "media_type": "text",
                                "is_from_me": False,
                                "timestamp": "2026-10-30T12:00:00Z",
                            },
                            {
                                "message_id": "HIST_2",
                                "content": "Sim, atendemos das 8h às 14h!",
                                "media_type": "text",
                                "is_from_me": True,
                                "timestamp": "2026-10-30T12:02:00Z",
                            },
                        ],
                    }
                ],
                "groups": [
                    {
                        "group_jid": "120363041111@g.us",
                        "subject": "Plantão de Vendas",
                        "participant_count": 9,
                        "messages": [],
                    }
                ],
            },
        },
    )
    assert hist_sync_resp.status_code == 200
    assert hist_sync_resp.json()["synced_conversations"] == 1
    assert hist_sync_resp.json()["synced_groups"] == 1

    # 4. Endpoint de sincronização manual (/sync)
    sync_btn_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/sync",
        headers=headers,
    )
    assert sync_btn_resp.status_code == 200
    assert sync_btn_resp.json()["status"] == "synced"

    # 5. Documento recebido sem legenda preserva nome real do arquivo na Caixa de Entrada e em Grupos
    doc_1to1_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": instance_id,
                "message_id": "DOC_MSG_101",
                "from_phone": "559490107003",
                "contact_name": "Lucas Contabilidade",
                "is_from_me": False,
                "content": "",
                "media_type": "document",
                "media_filename": "GUIA INSS MES 10-2026.pdf",
                "media_mimetype": "application/pdf",
                "media_url": f"http://localhost:8085/media/{instance_id}/DOC_MSG_101_GUIA%20INSS%20MES%2010-2026.pdf",
            },
        },
    )
    assert doc_1to1_resp.status_code == 200

    threads_after_doc = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        headers=headers,
    )
    doc_thread = next(
        t for t in threads_after_doc.json() if t["contact_wa_identity"] == "559490107003"
    )
    t_msgs_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{doc_thread['id']}/messages",
        headers=headers,
    )
    assert t_msgs_resp.status_code == 200
    doc_msg = t_msgs_resp.json()[-1]
    assert doc_msg["message_type"] == "document"
    assert doc_msg["body"] == "GUIA INSS MES 10-2026.pdf"
    assert doc_msg["media_url"] == (
        f"/api/v1/whatsapp/media/{instance_id}/DOC_MSG_101_GUIA%20INSS%20MES%2010-2026.pdf"
    )

    doc_grp_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": instance_id,
                "message_id": "GRP_DOC_202",
                "group_jid": "120363049999@g.us",
                "group_name": "Equipe Comercial VIP",
                "participant_count": 18,
                "sender_jid": "5511988887777@s.whatsapp.net",
                "sender_phone": "5511988887777",
                "sender_name": "Engenharia",
                "is_from_me": False,
                "content": "",
                "media_type": "document",
                "media_filename": "PROJETO-pinheiros-tim.kml",
                "media_url": f"http://localhost:8085/media/{instance_id}/GRP_DOC_202_PROJETO-pinheiros-tim.kml",
            },
        },
    )
    assert doc_grp_resp.status_code == 200

    g_msgs_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{groups[0]['id']}/messages",
        headers=headers,
    )
    assert g_msgs_resp.status_code == 200
    grp_doc_msg = g_msgs_resp.json()[-1]
    assert grp_doc_msg["message_type"] == "document"
    assert grp_doc_msg["body"] == "PROJETO-pinheiros-tim.kml"
    assert grp_doc_msg["media_url"] == (
        f"/api/v1/whatsapp/media/{instance_id}/GRP_DOC_202_PROJETO-pinheiros-tim.kml"
    )


@pytest.mark.asyncio
async def test_whatsapp_and_conversa_unified_media_hub_in_arquivos(
    client: AsyncClient,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida ADR-0008 Fase 2: mídias reais do WhatsApp (imagem, áudio, documento, sticker) entram em stored_files (/arq/modulos e Recentes), vinculam Pessoas, suportam envio via stored_file_id e marcam media_deleted ao excluir."""
    from src.config import settings

    isolated_uploads = tmp_path / "isolated_uploads"
    isolated_wa_media = tmp_path / "isolated_wa_media"
    isolated_uploads.mkdir(parents=True, exist_ok=True)
    isolated_wa_media.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated_uploads))
    monkeypatch.setenv("WHATSAPP_MEDIA_LOCAL_DIR", str(isolated_wa_media))

    email = f"wahub_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "WA Hub Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WA Hub Org", "slug": f"wahub-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    # Cadastra Pessoa com mesmo telefone WhatsApp
    person_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        json={
            "name": "Roberto Cliente WhatsApp",
            "person_type": "PF",
            "ct_whatsapp_phone": "11991234567",
            "is_customer": True,
        },
        headers=headers,
    )
    person_id = person_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Recepção", "phone_number": "5511900001111"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    inst_media_dir = isolated_wa_media / instance_id
    inst_media_dir.mkdir(parents=True, exist_ok=True)

    # Grava mídias simulando o download feito pelo gateway Go (imagem + encaminhada idêntica + sticker + áudio + vídeo)
    img_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    sticker_bytes = b"RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x000\x01\x00\x9d\x01*\x01\x00\x01\x00\x02\x004%\xa4\x00\x03p\x00\xfe\xfb\x94\x00\x00"
    ogg_bytes = b"OggS\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00fake_voice_note_ogg_payload"
    mp4_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isomfake_video_bytes"

    (inst_media_dir / "FOTO_CAMPO_01.png").write_bytes(img_bytes)
    (inst_media_dir / "FOTO_CAMPO_FORWARD_02.png").write_bytes(img_bytes)
    (inst_media_dir / "3EB0STICKER01.webp").write_bytes(sticker_bytes)
    (inst_media_dir / "PTT_VOZ_01.ogg").write_bytes(ogg_bytes)
    (inst_media_dir / "VIDEO_CAMPO_01.mp4").write_bytes(mp4_bytes)

    # 1. Webhook inbound de imagem, imagem encaminhada (dedup SHA-256), sticker, áudio e vídeo
    for msg_id, mtype, fname, caption in (
        ("WA_IMG_1", "image", "FOTO_CAMPO_01.png", "Medição óptica"),
        ("WA_IMG_2", "image", "FOTO_CAMPO_FORWARD_02.png", "Encaminhada"),
        ("WA_STK_1", "sticker", "3EB0STICKER01.webp", ""),
        ("WA_AUD_1", "audio", "PTT_VOZ_01.ogg", ""),
        ("WA_VID_1", "video", "VIDEO_CAMPO_01.mp4", "Vídeo fusão"),
    ):
        wh = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.message.received",
                "payload": {
                    "instance_id": instance_id,
                    "message_id": msg_id,
                    "from_phone": "5511991234567",
                    "contact_name": "Roberto Cliente",
                    "is_from_me": False,
                    "content": caption,
                    "media_type": mtype,
                    "media_filename": fname,
                    "media_url": f"http://localhost:8085/media/{instance_id}/{fname}",
                },
            },
        )
        assert wh.status_code == 200

    # Cópias temporárias em whatsapp-media/ foram limpas após ingestão em stored_files
    assert not (inst_media_dir / "FOTO_CAMPO_01.png").exists()
    assert not (inst_media_dir / "FOTO_CAMPO_FORWARD_02.png").exists()

    # Rota legada /api/v1/whatsapp/media/... serve tanto o 1º nome quanto o 2º nome deduplicado, e bloqueia wildcard/instância inexistente!
    legacy_resp1 = await client.get(f"/api/v1/whatsapp/media/{instance_id}/FOTO_CAMPO_01.png")
    assert legacy_resp1.status_code == 200
    assert legacy_resp1.content == img_bytes

    legacy_resp2 = await client.get(f"/api/v1/whatsapp/media/{instance_id}/FOTO_CAMPO_FORWARD_02.png")
    assert legacy_resp2.status_code == 200
    assert legacy_resp2.content == img_bytes

    unknown_inst_resp = await client.get(
        f"/api/v1/whatsapp/media/{uuid.uuid4()}/%25.png"
    )
    assert unknown_inst_resp.status_code == 404

    # Todos os 4 arquivos únicos (imagem deduplicada + sticker + áudio + vídeo) aparecem em /arq/modulos e Recentes
    mod_exp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module", "module_key": "conversa"},
        headers=headers,
    )
    assert mod_exp.status_code == 200
    assert len(mod_exp.json()["files"]) == 4
    assert all(
        any(lp["person_id"] == person_id for lp in f["linked_persons"])
        for f in mod_exp.json()["files"]
    )

    home_exp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "home"},
        headers=headers,
    )
    assert len(home_exp.json()["files"]) == 4

    # 2. Envio outbound escolhendo um arquivo compartilhado já salvo em Arquivos (stored_file_id) sem re-upload
    doc_up = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/files/text",
        json={"filename": "proposta-comercial.md", "content": "# Proposta R$ 10k", "scope": "shared"},
        headers=headers,
    )
    existing_fid = doc_up.json()["id"]

    threads_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        headers=headers,
    )
    thread_id = threads_resp.json()[0]["id"]

    send_existing = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "document",
            "body": "Segue proposta comercial",
            "stored_file_id": existing_fid,
        },
        headers=headers,
    )
    assert send_existing.status_code == 201
    sent_msg = send_existing.json()
    assert sent_msg["stored_file_id"] == existing_fid
    assert sent_msg["stored_file_code"].startswith("ARQ-")
    assert sent_msg["media_deleted"] is False

    # 3. Arquivo com vínculo ativo é protegido contra exclusão acidental (409); force_purge=true pelo Owner exclui e marca media_deleted = True
    blocked_del = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{existing_fid}",
        headers=headers,
    )
    assert blocked_del.status_code == 409

    del_resp = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{existing_fid}",
        params={"force_purge": "true"},
        headers=headers,
    )
    assert del_resp.status_code == 204

    after_msgs = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        headers=headers,
    )
    deleted_bubble = next(m for m in after_msgs.json() if m["id"] == sent_msg["id"])
    assert deleted_bubble["media_deleted"] is True


@pytest.mark.asyncio
async def test_backfill_whatsapp_media_to_storage_dry_run_and_idempotency(
    client: AsyncClient,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida script backfill_whatsapp_media_to_storage.py: --dry-run, migração sem triplicar origens, órfãos reais e idempotência."""
    import importlib.util
    from pathlib import Path as SysPath

    from src.config import settings
    from src.core.database import AsyncSessionLocal
    from src.slices.conversa.models import ConversaContact, ConversaThread, ConversaThreadMessage
    from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppMessage

    script_candidates = [
        SysPath(__file__).resolve().parents[5] / "tools" / "scripts" / "backfill_whatsapp_media_to_storage.py",
        SysPath("/tmp/sf_verify/tools/scripts/backfill_whatsapp_media_to_storage.py"),
    ]
    script_path = next((p for p in script_candidates if p.exists()), None)
    if script_path is None:
        pytest.skip("backfill_whatsapp_media_to_storage.py ausente no sandbox atual")

    spec = importlib.util.spec_from_file_location("backfill_wa_media", script_path)
    assert spec and spec.loader
    backfill_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backfill_mod)

    isolated_uploads = tmp_path / "bf_uploads"
    isolated_wa = tmp_path / "bf_wa_media"
    isolated_uploads.mkdir(parents=True, exist_ok=True)
    isolated_wa.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated_uploads))
    monkeypatch.setenv("WHATSAPP_MEDIA_LOCAL_DIR", str(isolated_wa))

    email = f"bf_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Backfill Admin"},
    )
    tok = (
        await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    ws_id = uuid.UUID(
        (
            await client.post(
                "/api/v1/workspaces",
                json={"name": "Backfill Org", "slug": f"bf-{uuid.uuid4().hex[:6]}"},
                headers=headers,
            )
        ).json()["id"]
    )
    inst_id = uuid.UUID(
        (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
                json={"name": "Plantão", "phone_number": "5511988887777"},
                headers=headers,
            )
        ).json()["id"]
    )

    inst_dir = isolated_wa / str(inst_id)
    inst_dir.mkdir(parents=True, exist_ok=True)
    ref_file = inst_dir / "MSG_REF_01.jpg"
    orphan_file = inst_dir / "ORPHAN_DISK_02.ogg"
    ref_file.write_bytes(b"\xff\xd8\xff\xe0fake_jpeg_referenced")
    orphan_file.write_bytes(b"OggS\x00\x02fake_orphan_ogg")

    legacy_url = f"/api/v1/whatsapp/media/{inst_id}/MSG_REF_01.jpg"
    async with AsyncSessionLocal() as session:
        contact = ConversaContact(
            workspace_id=ws_id,
            name="Cliente Histórico",
            phone="5511977776666",
            wa_identity="5511977776666@s.whatsapp.net",
        )
        session.add(contact)
        await session.flush()

        thread = ConversaThread(
            workspace_id=ws_id,
            contact_id=contact.id,
            channel="whatsapp",
            status="open",
        )
        session.add(thread)
        wconv = WhatsAppConversation(
            workspace_id=ws_id,
            instance_id=inst_id,
            code="#BF01",
            contact_phone="5511977776666",
            contact_name="Cliente Histórico",
        )
        session.add(wconv)
        await session.flush()

        session.add(
            ConversaThreadMessage(
                workspace_id=ws_id,
                thread_id=thread.id,
                direction="inbound",
                sender_type="contact",
                sender_name="Cliente Histórico",
                message_type="image",
                body="Foto antiga",
                media_url=legacy_url,
                external_id="HIST_1",
            )
        )
        session.add(
            WhatsAppMessage(
                workspace_id=ws_id,
                instance_id=inst_id,
                conversation_id=wconv.id,
                direction="inbound",
                to_phone="5511988887777",
                from_phone="5511977776666",
                content="Foto antiga",
                media_type="image",
                media_url=legacy_url,
                media_filename="MSG_REF_01.jpg",
            )
        )
        await session.commit()

    # 1. Dry-run não altera nada e contabiliza exatamente 1 thread_msg, 1 whatsapp_msg e 1 órfão real
    dry_stats = await backfill_mod.run_backfill(dry_run=True, cleanup_gateway_files=True)
    assert dry_stats["thread_messages_migrated"] == 1
    assert dry_stats["whatsapp_messages_migrated"] == 1
    assert dry_stats["disk_orphans_ingested"] == 1
    assert ref_file.exists() and orphan_file.exists()

    # 2. Execução real migra ambos, limpa gateway e NÃO polui MSG_REF_01.jpg com link "Histórico Plantão"
    real_stats = await backfill_mod.run_backfill(dry_run=False, cleanup_gateway_files=True)
    assert real_stats["thread_messages_migrated"] == 1
    assert real_stats["whatsapp_messages_migrated"] == 1
    assert real_stats["disk_orphans_ingested"] == 1
    assert real_stats["gateway_files_cleaned"] == 2
    assert not ref_file.exists() and not orphan_file.exists()

    mod_exp = await client.get(
        f"/api/v1/workspaces/{ws_id}/storage/explorer",
        params={"scope": "module", "module_key": "conversa"},
        headers=headers,
    )
    files_by_name = {f["filename"]: f for f in mod_exp.json()["files"]}
    assert len(files_by_name["MSG_REF_01.jpg"]["module_links"]) == 1
    assert files_by_name["MSG_REF_01.jpg"]["module_links"][0]["context_label"] == "Cliente Histórico"
    assert len(files_by_name["ORPHAN_DISK_02.ogg"]["module_links"]) == 1
    assert "Histórico" in files_by_name["ORPHAN_DISK_02.ogg"]["module_links"][0]["context_label"]

    # 3. Segunda execução é 100% idempotente (zero itens migrados)
    second_stats = await backfill_mod.run_backfill(dry_run=False, cleanup_gateway_files=True)
    assert second_stats["thread_messages_migrated"] == 0
    assert second_stats["whatsapp_messages_migrated"] == 0
    assert second_stats["disk_orphans_ingested"] == 0


@pytest.mark.asyncio
async def test_whatsapp_api_hub_dropin_and_multi_webhook_fanout(
    client: AsyncClient,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida ADR-0009: SoftForge WhatsApp API (/api/wa/*), Multi-Webhook Fan-Out sem sobrescrita, ações de protocolo e rotação de apikey."""
    from pathlib import Path

    from src.config import settings

    isolated_uploads = Path(str(tmp_path)) / "hub_uploads"
    isolated_uploads.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated_uploads))

    email = f"hub_owner_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Hub Owner"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "API Hub Org", "slug": f"hub-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    # 1. Criar instância -> gera apikey dedicada wpp_live_...
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Central RedePronta", "phone_number": "5511999998888"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst = inst_resp.json()
    instance_id = inst["id"]
    api_key = inst["api_key"]
    assert api_key and api_key.startswith("wpp_live_")

    hub_headers = {"apikey": api_key}

    # 2. Status via /api/wa/instance/status
    st_resp = await client.get("/api/wa/instance/status", headers=hub_headers)
    assert st_resp.status_code == 200
    assert "Connected" in st_resp.json()["data"]
    assert st_resp.json()["data"]["Name"] == "Central RedePronta"

    # 3. Conectar 2 sistemas distintos via POST /api/wa/instance/connect sem sobrescrever o 1º!
    conn_1 = await client.post(
        "/api/wa/instance/connect",
        headers=hub_headers,
        json={
            "name": "Conversa Prod",
            "webhookUrl": "mock://conversa.redepronta.com/api/webhooks/whatsapp",
            "subscribe": ["MESSAGE", "SEND_MESSAGE", "READ_RECEIPT"],
        },
    )
    assert conn_1.status_code == 200
    assert conn_1.json()["ok"] is True

    conn_2 = await client.post(
        "/api/wa/instance/connect",
        headers=hub_headers,
        json={
            "name": "RDO Alertas",
            "webhookUrl": "mock://rdo.redepronta.com/api/webhooks/whatsapp",
            "subscribe": ["MESSAGE"],
        },
    )
    assert conn_2.status_code == 200

    wh_list = await client.get(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/webhooks",
        headers=headers,
    )
    assert wh_list.status_code == 200
    subs = wh_list.json()
    assert len(subs) == 2
    sub_conversa = next(s for s in subs if "conversa" in s["url"])
    sub_rdo = next(s for s in subs if "rdo" in s["url"])

    # 4. Enviar texto com citação e menção via /api/wa/send/text
    send_txt = await client.post(
        "/api/wa/send/text",
        headers=hub_headers,
        json={
            "number": "5511977776666",
            "text": "Orçamento aprovado!",
            "quoted": {"messageId": "ORIG_100", "participant": "5511977776666@s.whatsapp.net"},
            "mentionedJid": ["5511977776666@s.whatsapp.net"],
        },
    )
    assert send_txt.status_code == 200
    sent_ext_id = send_txt.json()["data"]["Info"]["ID"]
    assert sent_ext_id

    # Conversa (inscrito em SEND_MESSAGE) recebeu 1 entrega; RDO (apenas MESSAGE) recebeu 0
    deliv_conv_1 = await client.get(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/webhooks/{sub_conversa['id']}/deliveries",
        headers=headers,
    )
    deliv_rdo_1 = await client.get(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/webhooks/{sub_rdo['id']}/deliveries",
        headers=headers,
    )
    assert len(deliv_conv_1.json()) == 1
    assert deliv_conv_1.json()[0]["event_type"] == "SendMessage"
    assert len(deliv_rdo_1.json()) == 0

    # 5. Mensagem inbound recebida do gateway -> Fan-out entrega para AMBOS os sistemas!
    in_wh = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": instance_id,
                "message_id": "INBOUND_WA_777",
                "from_phone": "5511977776666",
                "contact_name": "Engenheiro Marcos",
                "is_from_me": False,
                "content": "Perfeito, obrigado pelo envio!",
                "quoted_message_id": sent_ext_id,
                "quoted_text": "Orçamento aprovado!",
            },
        },
    )
    assert in_wh.status_code == 200

    deliv_conv_2 = await client.get(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/webhooks/{sub_conversa['id']}/deliveries",
        headers=headers,
    )
    deliv_rdo_2 = await client.get(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/webhooks/{sub_rdo['id']}/deliveries",
        headers=headers,
    )
    assert len(deliv_conv_2.json()) == 2
    assert len(deliv_rdo_2.json()) == 1
    assert deliv_rdo_2.json()[0]["status"] == "success"

    # 6. Eventos de recibo de leitura, reação, edição e exclusão atualizam estado real da mensagem
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": instance_id,
                "message_ids": ["INBOUND_WA_777"],
                "status": "read",
            },
        },
    )
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.reaction",
            "payload": {
                "instance_id": instance_id,
                "target_message_id": "INBOUND_WA_777",
                "sender_phone": "5511977776666",
                "emoji": "🔥",
            },
        },
    )
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.edited",
            "payload": {
                "instance_id": instance_id,
                "edited_message_id": "INBOUND_WA_777",
                "new_content": "Perfeito, obrigado pelo envio rápido!",
            },
        },
    )

    msgs_data = await client.get("/api/wa/data/messages?phone=5511977776666", headers=hub_headers)
    assert msgs_data.status_code == 200
    inbound_item = next(m for m in msgs_data.json()["items"] if m["external_id"] == "INBOUND_WA_777")
    assert inbound_item["status"] == "read"
    assert inbound_item["reactions"]["5511977776666"] == "🔥"
    assert inbound_item["is_edited"] is True
    assert inbound_item["content"] == "Perfeito, obrigado pelo envio rápido!"

    # 7. Endpoints Drop-in complementares: group/list, user/avatar, downloadmedia, reaction, edit, revoke, mark-read, presence
    grp_resp = await client.get("/api/wa/group/list", headers=hub_headers)
    assert grp_resp.status_code == 200
    assert any(g["jid"] == "120363048888@g.us" for g in grp_resp.json()["data"])

    # Marcar instância como connected para resolver avatar
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": instance_id,
                "phone": "5511999998888",
                "jid": "5511999998888@s.whatsapp.net",
                "status": "connected",
            },
        },
    )
    av_resp = await client.post(
        "/api/wa/user/avatar",
        headers=hub_headers,
        json={"number": "5511977776666@s.whatsapp.net", "preview": True},
    )
    assert av_resp.status_code == 200
    assert "/api/v1/whatsapp/avatars/" in av_resp.json()["data"]["url"]

    dl_resp = await client.post(
        "/api/wa/message/downloadmedia",
        headers=hub_headers,
        json={
            "message": {
                "imageMessage": {
                    "directPath": "/v/t62.7118-24/mock.enc",
                    "mediaKey": "bW9ja2tleQ==",
                    "mimetype": "image/jpeg",
                }
            }
        },
    )
    assert dl_resp.status_code == 200
    assert dl_resp.json()["data"]["Data"] == "aGVsbG8td2hhdHNhcHAtZTJl"
    assert dl_resp.json()["data"]["stored_file_code"].startswith("ARQ-")

    assert (
        await client.post(
            "/api/wa/send/reaction",
            headers=hub_headers,
            json={"number": "5511977776666", "messageId": sent_ext_id, "emoji": "✅"},
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/wa/message/edit",
            headers=hub_headers,
            json={"number": "5511977776666", "messageId": sent_ext_id, "text": "Orçamento aprovado (v2)!"},
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/wa/chat/presence",
            headers=hub_headers,
            json={"number": "5511977776666", "state": "composing"},
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/wa/chat/mark-read",
            headers=hub_headers,
            json={"number": "5511977776666", "messageIds": ["INBOUND_WA_777"]},
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/wa/message/revoke",
            headers=hub_headers,
            json={"number": "5511977776666", "messageId": sent_ext_id},
        )
    ).status_code == 200

    # 8. Rotação de chave invalida imediatamente a apikey anterior
    rot_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/rotate-key",
        headers=headers,
    )
    assert rot_resp.status_code == 200
    new_key = rot_resp.json()["api_key"]
    assert new_key != api_key

    old_try = await client.get("/api/wa/instance/status", headers={"apikey": api_key})
    assert old_try.status_code == 401

    new_try = await client.get("/api/wa/instance/status", headers={"apikey": new_key})
    assert new_try.status_code == 200


@pytest.mark.asyncio
async def test_whatsapp_api_hub_data_endpoints_and_tenant_isolation(
    client: AsyncClient,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida endpoints /api/wa/data/*, envio e streaming de mídia ARQ-XXXX, isolamento multi-tenant e bloqueio de pastas pessoais."""
    from pathlib import Path

    from src.config import settings

    isolated_uploads = Path(str(tmp_path)) / "hub_iso_uploads"
    isolated_uploads.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated_uploads))

    # Workspace A
    email_a = f"iso_a_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email_a, "password": "Password123!", "full_name": "Org A"},
    )
    tok_a = (
        await client.post("/api/v1/auth/login", json={"email": email_a, "password": "Password123!"})
    ).json()["access_token"]
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    ws_a = (
        await client.post(
            "/api/v1/workspaces",
            json={"name": "Tenant A", "slug": f"ten-a-{uuid.uuid4().hex[:6]}"},
            headers=hdr_a,
        )
    ).json()["id"]
    inst_a = (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/whatsapp/instances",
            json={"name": "Inst A"},
            headers=hdr_a,
        )
    ).json()
    key_a = inst_a["api_key"]

    # Workspace B
    email_b = f"iso_b_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email_b, "password": "Password123!", "full_name": "Org B"},
    )
    tok_b = (
        await client.post("/api/v1/auth/login", json={"email": email_b, "password": "Password123!"})
    ).json()["access_token"]
    hdr_b = {"Authorization": f"Bearer {tok_b}"}
    ws_b = (
        await client.post(
            "/api/v1/workspaces",
            json={"name": "Tenant B", "slug": f"ten-b-{uuid.uuid4().hex[:6]}"},
            headers=hdr_b,
        )
    ).json()["id"]
    inst_b = (
        await client.post(
            f"/api/v1/workspaces/{ws_b}/whatsapp/instances",
            json={"name": "Inst B"},
            headers=hdr_b,
        )
    ).json()
    key_b = inst_b["api_key"]

    # 1. Envia mídia base64 via /api/wa/send/media no Tenant A -> gera ARQ-XXXX automaticamente
    send_m = await client.post(
        "/api/wa/send/media",
        headers={"apikey": key_a},
        json={
            "number": "5511955554444",
            "type": "document",
            "url": "JVBERi0xLjQKJeLjz9MK",
            "filename": "laudo_obra.pdf",
            "mimetype": "application/pdf",
            "caption": "Laudo técnico",
        },
    )
    assert send_m.status_code == 200
    arq_code = send_m.json()["data"]["stored_file_code"]
    assert arq_code and arq_code.startswith("ARQ-")

    # 2. Reenvia a mesma mídia referenciando apenas o código ARQ-XXXX
    resend_m = await client.post(
        "/api/wa/send/media",
        headers={"apikey": key_a},
        json={
            "number": "120363048888@g.us",
            "type": "document",
            "storedFileCode": arq_code,
            "caption": "Cópia para o grupo da engenharia",
        },
    )
    assert resend_m.status_code == 200
    assert resend_m.json()["data"]["stored_file_code"] == arq_code

    # 3. Consulta /data/instances, /data/chats, /data/groups, /data/contacts e /data/messages
    assert (await client.get("/api/wa/data/instances", headers={"apikey": key_a})).json()["total"] == 1
    chats_res = await client.get("/api/wa/data/chats", headers={"apikey": key_a})
    assert chats_res.status_code == 200
    assert chats_res.json()["total"] == 2
    assert (await client.get("/api/wa/data/groups", headers={"apikey": key_a})).status_code == 200
    assert (await client.get("/api/wa/data/contacts", headers={"apikey": key_a})).status_code == 200
    msgs_res = await client.get("/api/wa/data/messages", headers={"apikey": key_a})
    assert msgs_res.status_code == 200
    assert any(m["stored_file_code"] == arq_code for m in msgs_res.json()["items"])

    # 4. Streaming binário autenticado de ARQ-XXXX no Tenant A funciona (200 OK)
    dl_ok = await client.get(f"/api/wa/data/media/{arq_code}", headers={"apikey": key_a})
    assert dl_ok.status_code == 200
    assert dl_ok.headers["x-stored-file-code"] == arq_code

    # 5. Isolamento Cross-Tenant: Tenant B NÃO consegue baixar ARQ-XXXX do Tenant A (404)
    dl_cross = await client.get(f"/api/wa/data/media/{arq_code}", headers={"apikey": key_b})
    assert dl_cross.status_code == 404

    # 6. Proteção de privacidade: arquivo em escopo pessoal ("personal") é bloqueado no Hub (403)
    up_personal = await client.post(
        f"/api/v1/workspaces/{ws_a}/storage/upload",
        headers=hdr_a,
        files={"file": ("segredo_pessoal.txt", b"dados privados", "text/plain")},
        data={"scope": "personal"},
    )
    assert up_personal.status_code == 201
    personal_code = up_personal.json()["code"]

    dl_personal = await client.get(
        f"/api/wa/data/media/{personal_code}",
        headers={"apikey": key_a},
    )
    assert dl_personal.status_code == 403

    # 7. Proteção anti-SSRF em /api/wa/send/media bloqueia hosts internos e loopback
    ssrf_try = await client.post(
        "/api/wa/send/media",
        headers={"apikey": key_a},
        json={
            "number": "5511955554444",
            "type": "document",
            "url": "http://api:8000/health",
            "filename": "ssrf.json",
        },
    )
    assert ssrf_try.status_code == 400

    # 8. Filtro conversation_id em /data/messages e enriquecimento Pessoas em /data/contacts
    first_chat_id = chats_res.json()["items"][0]["id"]
    filtered_msgs = await client.get(
        f"/api/wa/data/messages?conversation_id={first_chat_id}",
        headers={"apikey": key_a},
    )
    assert filtered_msgs.status_code == 200
    assert all(m["conversation_id"] == first_chat_id for m in filtered_msgs.json()["items"])

    person_a = await client.post(
        f"/api/v1/workspaces/{ws_a}/pessoas/items",
        headers=hdr_a,
        json={
            "name": "Engenheiro Vinculado",
            "person_type": "PF",
            "ct_whatsapp_phone": "5511955554444",
            "is_customer": True,
        },
    )
    assert person_a.status_code in (200, 201)
    contacts_enriched = await client.get("/api/wa/data/contacts", headers={"apikey": key_a})
    assert contacts_enriched.status_code == 200
    matched_c = next(
        c for c in contacts_enriched.json()["items"] if "5511955554444" in (c.get("phone") or "")
    )
    assert matched_c["person_id"] == person_a.json()["id"]

    # 9. Envelope HistorySync padronizado da SoftForge WhatsApp API e apikey mascarada em repouso
    from src.slices.whatsapp.models import WhatsAppInstance
    from src.slices.whatsapp.webhook_fanout import build_whatsapp_hub_envelope

    dummy_inst = WhatsAppInstance(
        id=uuid.UUID(inst_a["id"]),
        workspace_id=uuid.UUID(ws_a),
        name="Inst A",
        webhook_secret="sec",
    )
    _, hub_ev, env_dict = build_whatsapp_hub_envelope(
        instance=dummy_inst,
        raw_api_key=key_a,
        sf_event="whatsapp.history.sync",
        gateway_data={
            "sync_type": "ON_DEMAND",
            "conversations": [
                {
                    "phone": "5511955554444",
                    "contact_name": "Cliente Hist",
                    "messages": [{"message_id": "H1", "content": "Oi", "media_type": "text", "is_from_me": False}],
                }
            ],
            "groups": [
                {
                    "group_jid": "120363048888@g.us",
                    "subject": "Grupo Hist",
                    "messages": [{"message_id": "G1", "content": "Alô grupo", "media_type": "text", "is_from_me": True}],
                }
            ],
        },
    )
    assert hub_ev == "HistorySync"
    assert env_dict["apikey"] == "[REDACTED]"
    assert env_dict["data"]["syncType"] == "ON_DEMAND"
    assert len(env_dict["data"]["conversations"]) == 2
    assert env_dict["data"]["conversations"][0]["id"] == "5511955554444@s.whatsapp.net"
    assert env_dict["data"]["conversations"][1]["id"] == "120363048888@g.us"
    assert env_dict["data"]["conversations"][1]["isGroup"] is True


@pytest.mark.asyncio
async def test_whatsapp_live_reconciliation_dual_history_sync_and_archive_merger(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pytest.TempPathFactory,
) -> None:
    """
    Valida os requisitos críticos de Sincronização Integral do WhatsApp:
    1. Reconciliação em tempo real (`GET /api/sessions`) corrigindo 'falso conectado' -> `disconnected`.
    2. `POST /sync` retornando `409 WHATSAPP_NOT_PAIRED` quando gateway responde `503` (não pareado).
    3. `whatsapp.history.sync` persistindo sem duplicatas tanto em `whatsapp_messages` quanto em `conversa_*`,
       respeitando timestamps originais e sem reabrir conversa encerrada para mensagens históricas antigas.
    4. `import_whatsapp_archive_history.py` mesclando mensagens e mídias em `ARQ-XXXX` com 0 duplicatas.
    """
    email = f"wa_fullsync_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "FullSync Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WS FullSync", "slug": f"ws-fs-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "M&M Representações", "phone_number": "559990107004"},
        headers=headers,
    )
    instance_id = inst_resp.json()["id"]

    # Força falso status 'connected' via webhook e depois simula gateway sem dispositivo pareado
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {"instance_id": instance_id, "phone": "559990107004", "status": "connected"},
        },
    )

    real_async_client = httpx.AsyncClient
    gateway_paired = {"ok": False}
    history_sync_calls: list[dict] = []

    def custom_gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if request.method == "GET" and url_str.rstrip("/").endswith("/api/sessions"):
            if not gateway_paired["ok"]:
                return httpx.Response(200, json={"sessions": {}, "paired_devices": 0})
            return httpx.Response(
                200,
                json={
                    "sessions": {
                        instance_id: {
                            "instance_id": instance_id,
                            "status": "connected",
                            "connected": True,
                            "logged_in": True,
                            "phone": "559990107004",
                            "jid": "559990107004:1@s.whatsapp.net",
                        }
                    },
                    "paired_devices": 1,
                },
            )
        if request.method == "POST" and url_str.endswith("/sync"):
            if not gateway_paired["ok"]:
                return httpx.Response(503, json={"error": "Sessão do WhatsApp não está conectada"})
            return httpx.Response(
                200,
                json={"status": "synced", "groups": [], "contacts": [], "groups_count": 0, "contacts_count": 0},
            )
        if request.method == "POST" and url_str.endswith("/history-sync"):
            import json as _json

            history_sync_calls.append(_json.loads(request.content.decode()))
            return httpx.Response(200, json={"ok": True, "request_id": "req_h1", "count": 50})
        return httpx.Response(200, json={"ok": True})

    custom_transport = httpx.MockTransport(custom_gw_handler)

    class CustomPatchedClient(real_async_client):
        def __init__(self, *args, **kwargs):
            if "transport" not in kwargs:
                kwargs["transport"] = custom_transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", CustomPatchedClient)

    # 1. GET /instances reconcilia automaticamente 'connected' falso -> 'disconnected'
    listed = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()[0]["status"] == "disconnected"

    # 2. Clicar em Sincronizar sem pareamento retorna 409 claro orientando leitura do QR Code
    sync_unpaired = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/sync",
        headers=headers,
    )
    assert sync_unpaired.status_code == 409
    assert "Conectar QR Code" in sync_unpaired.json()["message"]

    # 3. Pareado -> HistorySync grava tanto em whatsapp_messages quanto em conversa_* sem duplicar no replay
    gateway_paired["ok"] = True
    hist_payload = {
        "event": "whatsapp.history.sync",
        "payload": {
            "instance_id": instance_id,
            "sync_type": "FULL",
            "conversations": [
                {
                    "phone": "559490107003",
                    "contact_name": "Cliente Histórico",
                    "messages": [
                        {
                            "message_id": "3EB0HIST0001",
                            "content": "Primeira mensagem de setembro",
                            "media_type": "text",
                            "is_from_me": False,
                            "timestamp": "2026-09-15T14:20:00Z",
                        },
                        {
                            "message_id": "3EB0HIST0002",
                            "content": "Resposta comercial de setembro",
                            "media_type": "text",
                            "is_from_me": True,
                            "timestamp": "2026-09-15T14:25:00Z",
                        },
                    ],
                }
            ],
            "groups": [
                {
                    "group_jid": "120363000000000204@g.us",
                    "subject": "Equipe Comercial",
                    "participant_count": 8,
                    "messages": [
                        {
                            "message_id": "3EB0GRPHIST1",
                            "content": "Tabela atualizada no grupo",
                            "media_type": "text",
                            "is_from_me": False,
                            "sender_phone": "559990107006",
                            "sender_name": "Vendedor Norte",
                            "timestamp": "2026-09-16T09:00:00Z",
                        }
                    ],
                }
            ],
        },
    }
    r1 = await client.post("/api/v1/whatsapp/webhook", json=hist_payload)
    assert r1.status_code == 200
    assert r1.json()["synced_messages"] == 3

    # Replay idêntico -> 0 mensagens novas inseridas (idempotência total!)
    r2 = await client.post("/api/v1/whatsapp/webhook", json=hist_payload)
    assert r2.status_code == 200
    assert r2.json()["synced_messages"] == 0

    wa_convs = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/conversations",
        headers=headers,
    )
    assert wa_convs.status_code == 200
    direct_wa_conv = next(c for c in wa_convs.json() if c["contact_phone"] == "559490107003")
    wa_msgs = await client.get(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages?conversation_id={direct_wa_conv['id']}",
        headers=headers,
    )
    assert wa_msgs.status_code == 200
    assert len(wa_msgs.json()) == 2
    assert all(m["created_at"].startswith("2026-09-15") for m in wa_msgs.json())

    # 4. Conversa histórica antiga (> 72h) já nasce resolvida automaticamente (`closed_at` preenchido)
    # e HistorySync AINDA MAIS ANTIGO (agosto) NÃO deve reabrir conversa ativa na Caixa de Entrada!
    open_threads = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads?status=open",
        headers=headers,
    )
    assert open_threads.json() == []
    resolved_threads = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads?status=resolved",
        headers=headers,
    )
    assert len(resolved_threads.json()) == 1
    assert resolved_threads.json()[0]["closed_at"] is not None

    older_hist = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": instance_id,
                "sync_type": "ON_DEMAND",
                "conversations": [
                    {
                        "phone": "559490107003",
                        "contact_name": "Cliente Histórico",
                        "messages": [
                            {
                                "message_id": "3EB0HIST0000_AUG",
                                "content": "Mensagem antiga de agosto",
                                "media_type": "text",
                                "is_from_me": False,
                                "timestamp": "2026-08-25T10:00:00Z",
                            }
                        ],
                    }
                ],
            },
        },
    )
    assert older_hist.status_code == 200
    still_closed_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads?status=open",
        headers=headers,
    )
    assert still_closed_check.json() == []

    # 5. Botão Sincronizar dispara solicitações history-sync sob demanda ancoradas na msg mais antiga
    sync_paired = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/sync",
        headers=headers,
    )
    assert sync_paired.status_code == 200
    assert sync_paired.json()["history_requests_sent"] >= 2
    assert any(c["message_id"] == "3EB0HIST0000_AUG" for c in history_sync_calls)

    # 6. Identidade @lid pura preservada em ConversaContact sem amputar o sufixo @lid
    lid_hist = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": instance_id,
                "sync_type": "RECENT",
                "conversations": [
                    {
                        "phone": "999888777666@lid",
                        "chat_jid": "999888777666@lid",
                        "contact_name": "Contato LID Puro",
                        "messages": [
                            {
                                "message_id": "3EB0LIDPURE01",
                                "content": "Olá via LID",
                                "media_type": "text",
                                "is_from_me": False,
                                "timestamp": "2026-11-01T10:00:00Z",
                            }
                        ],
                    }
                ],
            },
        },
    )
    assert lid_hist.status_code == 200
    contacts_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        headers=headers,
    )
    assert any(c["wa_identity"] == "999888777666@lid" and c["phone"] is None for c in contacts_resp.json())

    # 7. Importador de acervo externo (import_whatsapp_archive_history.py) com mídia real e 0 duplicatas
    import importlib.util
    import sqlite3
    from pathlib import Path

    from src.core.database import get_db
    from src.main import app

    script_path = None
    for parent in Path(__file__).resolve().parents:
        cand = parent / "tools" / "scripts" / "import_whatsapp_archive_history.py"
        if cand.exists():
            script_path = cand
            break
    if script_path is not None:
        spec = importlib.util.spec_from_file_location("import_wa_archive", script_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        work_dir = Path(str(tmp_path))
        media_dir = work_dir / "archive_media"
        media_dir.mkdir(parents=True, exist_ok=True)
        sample_img = media_dir / "ARCH_IMG_01.jpg"
        sample_img.write_bytes(b"\xff\xd8\xff\xe0" + b"softforge-archive-jpeg-bytes" * 8)

        src_sqlite = work_dir / "external_archive.db"
        conn = sqlite3.connect(str(src_sqlite))
        conn.execute(
            """
            CREATE TABLE whatsapp_messages_archive (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instance_name TEXT,
                message_id TEXT,
                chat_jid TEXT,
                sender_jid TEXT,
                push_name TEXT,
                from_me INTEGER,
                is_group INTEGER,
                message_type TEXT,
                text_content TEXT,
                media_mime_type TEXT,
                media_os_path TEXT,
                message_timestamp TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO whatsapp_messages_archive
            (instance_name, message_id, chat_jid, sender_jid, push_name, from_me, is_group, message_type, text_content, media_mime_type, media_os_path, message_timestamp)
            VALUES
            ('ext_inst', 'ARCH_TXT_01', '559988776655@s.whatsapp.net', '559988776655@s.whatsapp.net', 'Cliente Acervo', 0, 0, 'text', 'Pedido antigo de agosto', NULL, NULL, '2026-08-24T15:00:00Z'),
            ('ext_inst', 'ARCH_IMG_01', '559988776655@s.whatsapp.net', '559988776655@s.whatsapp.net', 'Cliente Acervo', 0, 0, 'image', 'Foto da nota', 'image/jpeg', ?, '2026-08-24T15:02:00Z'),
            ('ext_inst', '3EB0HIST0001', '559490107003@s.whatsapp.net', '559490107003@s.whatsapp.net', 'Cliente Histórico', 0, 0, 'text', 'Duplicata já existente', NULL, NULL, '2026-09-15T14:20:00Z')
            """,
            (str(sample_img),),
        )
        conn.commit()
        conn.close()

        override_db = app.dependency_overrides.get(get_db)

        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _test_session_factory():
            assert override_db is not None
            agen = override_db()
            sess = await agen.__anext__()
            try:
                yield sess
            finally:
                try:
                    await agen.__anext__()
                except StopAsyncIteration:
                    pass

        stats_1 = await mod.run_archive_import(
            source_dsn=f"sqlite+aiosqlite:///{src_sqlite}",
            source_instance="ext_inst",
            workspace_id=uuid.UUID(workspace_id),
            target_instance_id=uuid.UUID(instance_id),
            media_root=media_dir,
            target_session_factory=_test_session_factory,
        )
        assert stats_1["messages_imported"] == 2
        assert stats_1["media_files_ingested"] == 1
        assert stats_1["duplicates_skipped"] == 1
        assert stats_1["errors"] == 0

        stats_2 = await mod.run_archive_import(
            source_dsn=f"sqlite+aiosqlite:///{src_sqlite}",
            source_instance="ext_inst",
            workspace_id=uuid.UUID(workspace_id),
            target_instance_id=uuid.UUID(instance_id),
            media_root=media_dir,
            target_session_factory=_test_session_factory,
        )
        assert stats_2["messages_imported"] == 0
        assert stats_2["duplicates_skipped"] == 3


@pytest.mark.asyncio
async def test_get_whatsapp_avatar_full_query_forwarding(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garante que GET /api/v1/whatsapp/avatars/{workspace_id}?full=1 repassa full=True ao gateway."""
    email = f"wa_avatar_hd_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Avatar HD"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Avatar Org", "slug": f"avatar-org-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    workspace_id = ws_resp.json()["id"]

    captured_calls: list[tuple[str, bool]] = []

    async def _fake_fetch_avatar(
        session: object,
        ws_id: uuid.UUID,
        target: str,
        instance_id: uuid.UUID | None = None,
        full: bool = False,
    ) -> tuple[bytes, str] | None:
        captured_calls.append((target, full))
        if target == "semfoto":
            return None
        payload = (b"HD_JPG_" + b"X" * 120) if full else (b"THUMB_JPG_" + b"Y" * 120)
        return payload, "image/jpeg"

    import importlib

    wa_router_mod = importlib.import_module("src.slices.whatsapp.router")
    monkeypatch.setattr(wa_router_mod, "fetch_gateway_avatar", _fake_fetch_avatar)

    resp_thumb = await client.get(
        f"/api/v1/whatsapp/avatars/{workspace_id}?target=559990107004"
    )
    assert resp_thumb.status_code == 200
    assert resp_thumb.content.startswith(b"THUMB_JPG_")

    resp_hd = await client.get(
        f"/api/v1/whatsapp/avatars/{workspace_id}?target=559990107004&full=1"
    )
    assert resp_hd.status_code == 200
    assert resp_hd.content.startswith(b"HD_JPG_")

    resp_empty = await client.get(
        f"/api/v1/whatsapp/avatars/{workspace_id}?target=semfoto&full=1"
    )
    assert resp_empty.status_code == 204

    assert captured_calls == [
        ("559990107004", False),
        ("559990107004", True),
        ("semfoto", True),
    ]


@pytest.mark.asyncio
async def test_adr0010_three_objectives_media_repository_rescue_and_protected_vault(
    client: AsyncClient,
    tmp_path: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida ADR-0010:
    1. 3 Objetivos por instância (Acervo sempre ativo mesmo com enable_conversa=False; controle enable_external_api e enable_agentic).
    2. Repositório Único de Mídias na API (/api/wa/data/media): pre-flight SHA-256, upload deduplicado, Range 206, ETag 304, ?thumb=1 e URL assinada HMAC.
    3. Vínculo OmniChannel Zero-Cópia (Negócios, Tickets e entidades externas sem copiar bytes).
    4. Resgate assíncrono de vídeo > 15 MB (raw_media_info -> ARQ-XXXX) e Trava de Acervo Protegido contra operadores comuns.
    """
    import base64
    import hashlib
    import struct
    import zlib

    from src.config import settings
    from src.core.database import get_db
    from src.main import app
    from src.slices.whatsapp.service import rescue_pending_whatsapp_media_by_id

    isolated_uploads = tmp_path / "isolated_uploads_adr10"
    isolated_wa_media = tmp_path / "isolated_wa_media_adr10"
    isolated_uploads.mkdir(parents=True, exist_ok=True)
    isolated_wa_media.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(isolated_uploads))
    monkeypatch.setenv("WHATSAPP_MEDIA_LOCAL_DIR", str(isolated_wa_media))

    def _make_png(rgb: tuple[int, int, int] = (20, 140, 90)) -> bytes:
        w, h = 16, 16
        raw_rows = b"".join(bytes([0] + list(rgb) * w) for _ in range(h))

        def _chunk(ctype: bytes, cdata: bytes) -> bytes:
            crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
            return struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw_rows)) + _chunk(b"IEND", b"")

    owner_email = f"adr10_owner_{uuid.uuid4().hex[:6]}@softforge.com"
    member_email = f"adr10_member_{uuid.uuid4().hex[:6]}@softforge.com"
    for em, fn in ((owner_email, "Owner ADR10"), (member_email, "Member ADR10")):
        await client.post(
            "/api/v1/auth/register",
            json={"email": em, "password": "Password123!", "full_name": fn},
        )

    owner_tok = (
        await client.post("/api/v1/auth/login", json={"email": owner_email, "password": "Password123!"})
    ).json()["access_token"]
    member_tok = (
        await client.post("/api/v1/auth/login", json={"email": member_email, "password": "Password123!"})
    ).json()["access_token"]
    owner_headers = {"Authorization": f"Bearer {owner_tok}"}
    member_headers = {"Authorization": f"Bearer {member_tok}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "OmniChannel Org", "slug": f"omnichannel-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    # Convida e aceita membro comum (MEMBER) para validar Trava de Acervo Protegido
    inv_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/invites",
        json={"email": member_email, "role": "member"},
        headers=owner_headers,
    )
    assert inv_resp.status_code == 201
    acc_resp = await client.post(
        "/api/v1/workspaces/invites/accept",
        json={"token": inv_resp.json()["token"]},
        headers=member_headers,
    )
    assert acc_resp.status_code == 200

    # 1. Cria instância dedicada a Acervo & API (enable_conversa=False, enable_external_api=False inicialmente)
    inst_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={
            "name": "Coletor Campo RDO",
            "phone_number": "559990107004",
            "enable_conversa": False,
            "enable_external_api": False,
            "enable_agentic": True,
        },
        headers=owner_headers,
    )
    assert inst_create.status_code == 201
    inst_data = inst_create.json()
    inst_id = inst_data["id"]
    inst_apikey = inst_data["api_key"]
    assert inst_data["enable_storage_vault"] is True
    assert inst_data["enable_conversa"] is False
    assert inst_data["enable_external_api"] is False
    assert inst_data["enable_agentic"] is True

    # Enquanto enable_external_api=False, consumo externo com apikey da instância é bloqueado (403)
    blocked_hub = await client.get("/api/wa/instance/status", headers={"apikey": inst_apikey})
    assert blocked_hub.status_code == 403

    # Mensagem de foto chega na instância com enable_conversa=False -> salva no Motor + Arquivos (ARQ-XXXX),
    # mas NÃO abre thread na Caixa de Entrada do Conversa!
    png_bytes = _make_png((30, 160, 210))
    inst_media_dir = isolated_wa_media / inst_id
    inst_media_dir.mkdir(parents=True, exist_ok=True)
    (inst_media_dir / "CAMPO_01.png").write_bytes(png_bytes)

    wh_in = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "MSG_VAULT_ONLY_1",
                "from_phone": "559991112233",
                "contact_name": "Fiscal de Campo",
                "is_from_me": False,
                "content": "Foto do poste instalado",
                "caption": "Foto do poste instalado",
                "media_type": "image",
                "media_url": f"http://localhost:8085/media/{inst_id}/CAMPO_01.png",
                "media_filename": "poste_instalado.png",
                "media_mimetype": "image/png",
            },
        },
    )
    assert wh_in.status_code == 200

    threads_check = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        headers=owner_headers,
    )
    assert threads_check.status_code == 200
    assert threads_check.json() == []

    # Habilita API Externa via PATCH
    patch_inst = await client.patch(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{inst_id}",
        json={"enable_external_api": True},
        headers=owner_headers,
    )
    assert patch_inst.status_code == 200
    assert patch_inst.json()["enable_external_api"] is True

    # 2. Repositório Único de Mídias na API (/api/wa/data/media)
    hub_headers = {"apikey": inst_apikey}
    png_sha = hashlib.sha256(png_bytes).hexdigest()

    sha_lookup = await client.get(f"/api/wa/data/media/by-sha256/{png_sha}", headers=hub_headers)
    assert sha_lookup.status_code == 200
    assert sha_lookup.json()["exists"] is True
    arq_code = sha_lookup.json()["item"]["stored_file_code"]
    arq_id = sha_lookup.json()["item"]["stored_file_id"]
    signed_url = sha_lookup.json()["item"]["signed_url"]
    assert arq_code.startswith("ARQ-")
    assert "/api/wa/media/s/" in signed_url

    # Re-upload do mesmo binário via POST /api/wa/data/media reutiliza o mesmo ARQ-XXXX (deduplicated=True)
    reingest = await client.post(
        "/api/wa/data/media",
        json={
            "media_data": base64.b64encode(png_bytes).decode("ascii"),
            "filename": "copia_poste.png",
            "mimetype": "image/png",
        },
        headers=hub_headers,
    )
    assert reingest.status_code == 200
    assert reingest.json()["deduplicated"] is True
    assert reingest.json()["item"]["stored_file_code"] == arq_code

    # Streaming HTTP Range (206 Partial Content), ETag (304 Not Modified) e Miniatura WebP (?thumb=1)
    range_resp = await client.get(
        f"/api/wa/data/media/{arq_code}",
        headers={**hub_headers, "Range": "bytes=0-7"},
    )
    assert range_resp.status_code == 206
    assert range_resp.content == png_bytes[:8]
    assert range_resp.headers["content-range"] == f"bytes 0-7/{len(png_bytes)}"

    etag_val = range_resp.headers["etag"]
    not_mod_resp = await client.get(
        f"/api/wa/data/media/{arq_code}",
        headers={**hub_headers, "If-None-Match": etag_val},
    )
    assert not_mod_resp.status_code == 304

    thumb_resp = await client.get(
        f"/api/wa/data/media/{arq_code}?thumb=1",
        headers=hub_headers,
    )
    assert thumb_resp.status_code == 200
    assert "image/webp" in thumb_resp.headers["content-type"]

    # Streaming público via URL temporária assinada HMAC (sem enviar header apikey!)
    signed_path = "/" + signed_url.split("://", 1)[-1].split("/", 1)[-1]
    signed_stream = await client.get(signed_path, headers={"Range": "bytes=0-15"})
    assert signed_stream.status_code == 206
    assert signed_stream.content == png_bytes[:16]

    bad_signed = await client.get(f"{signed_path}adulterado")
    assert bad_signed.status_code == 401

    # 3. Vínculo OmniChannel Zero-Cópia (Tickets + Negócios) via API e via UI
    link_api = await client.post(
        f"/api/wa/data/media/{arq_code}/links",
        json={
            "module_key": "tickets",
            "context_group": "chamados",
            "context_id": "TKT-901",
            "context_label": "Chamado Rompimento Fibra #901",
            "target_route": "/tkt/chamados",
        },
        headers=hub_headers,
    )
    assert link_api.status_code == 200

    link_ui = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/files/{arq_id}/module-links",
        json={
            "module_key": "conversa",
            "context_group": "deals",
            "context_id": "NEG-55",
            "context_label": "Expansão Rede Sul",
            "target_route": "/crm/negocios",
        },
        headers=owner_headers,
    )
    assert link_ui.status_code == 201
    assert link_ui.json()["is_protected_vault"] is True
    linked_groups = {lk["context_group"] for lk in link_ui.json()["module_links"]}
    assert {"direct", "chamados", "deals"} <= linked_groups

    cat_tickets = await client.get(
        "/api/wa/data/media?module=tickets&context_id=TKT-901",
        headers=hub_headers,
    )
    assert cat_tickets.status_code == 200
    assert cat_tickets.json()["total"] == 1
    assert cat_tickets.json()["items"][0]["stored_file_code"] == arq_code

    # 4. Trava de Acervo Protegido: operador MEMBER recebe 403 ao tentar apagar fisicamente
    member_del = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{arq_id}",
        headers=member_headers,
    )
    assert member_del.status_code == 403

    # Esvaziar Lixeira sem force_purge_vault preserva e restaura arquivos do Acervo Protegido
    await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/batch",
        json={"action": "trash", "file_ids": [arq_id], "folder_ids": []},
        headers=owner_headers,
    )
    empty_safe = await client.post(
        f"/api/v1/workspaces/{ws_id}/storage/trash/empty",
        headers=owner_headers,
    )
    assert empty_safe.status_code == 200
    assert empty_safe.json()["affected_files"] == 0
    still_alive = await client.get(f"/api/wa/data/media/{arq_code}", headers=hub_headers)
    assert still_alive.status_code == 200

    # 5. Resgate assíncrono em segundo plano de vídeo grande (> 15 MB) com raw_media_info no HistorySync
    hist_big_vid = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": inst_id,
                "sync_type": "FULL",
                "conversations": [
                    {
                        "phone": "559998887766",
                        "contact_name": "Cliente Vídeo Pesado",
                        "messages": [
                            {
                                "message_id": "BIG_VID_HIST_01",
                                "is_from_me": False,
                                "content": "Vídeo vistoria completa",
                                "media_type": "video",
                                "media_filename": "vistoria_obra.mp4",
                                "media_mimetype": "video/mp4",
                                "media_size_bytes": 20971520,
                                "timestamp": "2026-11-10T14:00:00Z",
                                "raw_media_info": {
                                    "direct_path": "/v/t62.7161-24/vistoria.enc",
                                    "media_key": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
                                    "file_length": 20971520,
                                    "mimetype": "video/mp4",
                                    "filename": "vistoria_obra.mp4",
                                },
                            }
                        ],
                    }
                ],
                "groups": [],
            },
        },
    )
    assert hist_big_vid.status_code == 200
    assert hist_big_vid.json()["queued_media_rescues"] == 1

    msgs_before = await client.get(
        "/api/wa/data/messages?phone=559998887766",
        headers=hub_headers,
    )
    assert msgs_before.status_code == 200
    pending_msg = msgs_before.json()["items"][0]
    assert pending_msg["media_pending_rescue"] is True
    assert pending_msg["stored_file_code"] is None

    fake_mp4_bytes = b"\x00\x00\x00\x18ftypmp42" + b"V" * 256

    class _FakeGatewayResp:
        status_code = 200

        def json(self) -> dict[str, str]:
            return {
                "data_base64": base64.b64encode(fake_mp4_bytes).decode("ascii"),
                "mimetype": "video/mp4",
            }

    async def _fake_gw_post(self: object, url: str, **kwargs: object) -> _FakeGatewayResp:
        assert "/download-media" in url
        return _FakeGatewayResp()

    import httpx

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_gw_post)

    override_db = app.dependency_overrides[get_db]
    agen = override_db()
    db_sess = await agen.__anext__()
    try:
        rescue_res = await rescue_pending_whatsapp_media_by_id(
            db_sess, uuid.UUID(pending_msg["id"])
        )
    finally:
        try:
            await agen.__anext__()
        except StopAsyncIteration:
            pass

    assert rescue_res["status"] == "rescued"
    assert rescue_res["stored_file_code"].startswith("ARQ-")

    msgs_after = await client.get(
        "/api/wa/data/messages?phone=559998887766",
        headers=hub_headers,
    )
    rescued_item = msgs_after.json()["items"][0]
    assert rescued_item["media_pending_rescue"] is False
    assert rescued_item["stored_file_code"] == rescue_res["stored_file_code"]
    assert rescued_item["signed_url"] is not None

    # 8. Hardening pós-revisão: SQL NULL real no sweep, bloqueio non-ASCII / thumb-escalation e PUT /content
    from src.slices.whatsapp.service import sweep_pending_whatsapp_media

    agen2 = override_db()
    db_sess2 = await agen2.__anext__()
    try:
        sweep_res = await sweep_pending_whatsapp_media(db_sess2)
        assert sweep_res["scanned"] == 0
    finally:
        try:
            await agen2.__anext__()
        except StopAsyncIteration:
            pass

    non_ascii_tok = await client.get("/api/wa/media/s/abcç.defä")
    assert non_ascii_tok.status_code == 401

    sign_thumb_resp = await client.post(
        f"/api/wa/data/media/{arq_code}/sign",
        json={"ttl_seconds": 600, "thumb": True},
        headers=hub_headers,
    )
    assert sign_thumb_resp.status_code == 200
    thumb_only_path = (
        sign_thumb_resp.json().get("signed_thumb_url")
        or sign_thumb_resp.json()["signed_url"]
    )
    if thumb_only_path.startswith("http"):
        from urllib.parse import urlparse

        thumb_only_path = urlparse(thumb_only_path).path
    escalate_attempt = await client.get(f"{thumb_only_path}?thumb=0")
    assert escalate_attempt.status_code == 200
    assert escalate_attempt.headers["content-type"].startswith("image/webp")

    # Operador comum (MEMBER) também é bloqueado de sobrescrever bytes via PUT /content em arquivo protegido
    overwrite_attempt = await client.put(
        f"/api/v1/workspaces/{ws_id}/storage/files/{arq_id}/content",
        files={"file": ("hacked.png", _make_png((255, 0, 0)), "image/png")},
        headers=member_headers,
    )
    assert overwrite_attempt.status_code == 403


@pytest.mark.asyncio
async def test_whatsapp_connection_settings_read_phone_clear_and_call_log(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Valida Tarefa #149:
    1) PATCH /whatsapp/instances/{id} persiste `settings` e envia POST /config ao gateway;
    2) Marcar conversa como lida (`mark_as_read=True` ou `status='resolved'`) limpa `unread_count`
       e dispara `/read` (`mark_chat_read=True`) para remover o balão verde no celular
       (respeitando `read_receipt_mode='never_on_phone'`);
    3) Webhook `whatsapp.message.receipt` com `receipt_type='read-self'` zera `unread_count` no Inbox;
    4) Webhook `whatsapp.call.received` registra tentativa/recusa de chamada e auto-resposta no Inbox.
    """
    import json as _json

    gw_calls: list[tuple[str, str, dict]] = []
    real_async_client = httpx.AsyncClient

    def _custom_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        body: dict = {}
        if request.content:
            try:
                body = _json.loads(request.content.decode("utf-8"))
            except Exception:
                body = {}
        gw_calls.append((request.method, url_str, body))
        return httpx.Response(200, json={"ok": True, "app_state_synced": True})

    transport = httpx.MockTransport(_custom_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", _PatchedClient)

    email = f"wa_cfg_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "WA Config Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WA Settings Org", "slug": f"wa-cfg-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Conexão Config"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst_id = inst_resp.json()["id"]
    assert inst_resp.json()["settings"]["read_receipt_mode"] == "on_view"
    assert inst_resp.json()["settings"]["view_read_delay_seconds"] == 3
    assert inst_resp.json()["settings"]["sync_phone_read"] is True

    # Marcar instância como conectada via webhook -> sincroniza /config no gateway
    gw_calls.clear()
    conn_wh = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {"instance_id": inst_id, "phone": "5594911112222", "jid": "5594911112222:5@s.whatsapp.net"},
        },
    )
    assert conn_wh.status_code == 200
    assert any(f"/api/sessions/{inst_id}/config" in u for _, u, _ in gw_calls)

    # 1) Atualizar configurações de comportamento
    gw_calls.clear()
    patch_cfg = await client.patch(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{inst_id}",
        json={
            "settings": {
                "read_receipt_mode": "on_view",
                "view_read_delay_seconds": 5,
                "auto_read_delay_seconds": 15,
                "reject_calls": True,
                "reject_calls_message": "Envie mensagem de texto por favor.",
                "auto_view_status": True,
                "always_online": True,
                "sync_phone_read": True,
                "ignore_groups": False,
            }
        },
        headers=headers,
    )
    assert patch_cfg.status_code == 200
    assert patch_cfg.json()["settings"]["reject_calls"] is True
    assert patch_cfg.json()["settings"]["auto_view_status"] is True
    assert patch_cfg.json()["settings"]["always_online"] is True
    assert any(
        f"/api/sessions/{inst_id}/config" in u
        and b.get("reject_calls") is True
        and b.get("always_online") is True
        for _, u, b in gw_calls
    )

    # 2) Mensagem inbound + mark_as_read dispara /read com mark_chat_read=True
    in1 = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "MSG_CFG_READ_1",
                "from_phone": "5594988887777",
                "contact_name": "Cliente Balao",
                "is_from_me": False,
                "media_type": "text",
                "content": "Olá, aguardando leitura",
            },
        },
    )
    assert in1.status_code == 200

    th_resp = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)
    thread_id = th_resp.json()[0]["id"]
    assert th_resp.json()[0]["unread_count"] == 1

    gw_calls.clear()
    mark_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}",
        json={"mark_as_read": True},
        headers=headers,
    )
    assert mark_resp.status_code == 200
    assert mark_resp.json()["unread_count"] == 0
    read_hits = [b for _, u, b in gw_calls if f"/api/sessions/{inst_id}/read" in u]
    assert len(read_hits) == 1
    assert read_hits[0]["mark_chat_read"] is True
    assert "MSG_CFG_READ_1" in read_hits[0]["message_ids"]

    # 3) Modo never_on_phone NÃO deve chamar /read no gateway
    await client.patch(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{inst_id}",
        json={
            "settings": {
                "read_receipt_mode": "never_on_phone",
                "view_read_delay_seconds": 0,
                "auto_read_delay_seconds": 5,
                "reject_calls": False,
                "reject_calls_message": "",
                "auto_view_status": False,
                "always_online": False,
                "sync_phone_read": True,
                "ignore_groups": False,
            }
        },
        headers=headers,
    )
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "MSG_CFG_READ_2",
                "from_phone": "5594988887777",
                "contact_name": "Cliente Balao",
                "is_from_me": False,
                "media_type": "text",
                "content": "Segunda msg",
            },
        },
    )
    gw_calls.clear()
    mark_never = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}",
        json={"mark_as_read": True},
        headers=headers,
    )
    assert mark_never.status_code == 200
    assert mark_never.json()["unread_count"] == 0
    assert not any(f"/api/sessions/{inst_id}/read" in u for _, u, _ in gw_calls)

    # 4) Receipt `read-self` feito no celular zera unread_count no /crm/inbox
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "MSG_CFG_READ_3",
                "from_phone": "5594988887777",
                "contact_name": "Cliente Balao",
                "is_from_me": False,
                "media_type": "text",
                "content": "Lida direto no celular",
            },
        },
    )
    th_before_self = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)
    assert th_before_self.json()[0]["unread_count"] == 1

    self_rcpt = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "5594988887777@s.whatsapp.net",
                "phone": "5594988887777",
                "is_group": False,
                "message_ids": ["MSG_CFG_READ_3"],
                "status": "read",
                "receipt_type": "read-self",
            },
        },
    )
    assert self_rcpt.status_code == 200
    th_after_self = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)
    assert th_after_self.json()[0]["unread_count"] == 0

    # 5) Evento whatsapp.call.received registra chamada recusada + auto-resposta na timeline
    call_wh = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.call.received",
            "payload": {
                "instance_id": inst_id,
                "call_id": "CALL_TEST_999",
                "from_jid": "5594988887777@s.whatsapp.net",
                "from_phone": "5594988887777",
                "is_group": False,
                "media": "audio",
                "rejected": True,
                "auto_reply_message": "Envie mensagem de texto por favor.",
            },
        },
    )
    assert call_wh.status_code == 200
    msgs_after_call = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        headers=headers,
    )
    bodies = [m["body"] for m in msgs_after_call.json()]
    assert any("Chamada de voz recusada automaticamente" in b for b in bodies), (
        f"wh={call_wh.json()} bodies={bodies}"
    )
    assert any("Envie mensagem de texto por favor." in b for b in bodies)


@pytest.mark.asyncio
async def test_whatsapp_monotonic_receipts_and_is_from_me_initial_sent(
    client: AsyncClient,
) -> None:
    """
    Valida DKU-U2E (1:1 e motor monotônico):
    1. `is_from_me=True` em tempo real inicia como `sent` (não `delivered`).
    2. `receipt_type="sender"` não promove falsamente para `delivered`.
    3. `receipt_type="read-self"` / `"played-self"` NÃO altera mensagem `outbound`.
    4. Progressão monotônica (`sent -> delivered -> read -> played`) persiste timestamps e nunca regride.
    """
    email = f"wa_mono_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "WA Mono"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WA Mono Org", "slug": f"wa-mono-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    ws_id = ws_resp.json()["id"]

    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Instancia Mono"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst_id = inst_resp.json()["id"]

    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {"instance_id": inst_id, "phone": "5511911112222", "jid": "5511911112222@s.whatsapp.net"},
        },
    )

    # 1. Mensagem outbound espelhada do celular (`is_from_me=True`) nasce `sent`
    wh_out = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "MONO_OUT_1",
                "from_phone": "5511988887777",
                "contact_name": "Contato Mono",
                "is_from_me": True,
                "media_type": "audio",
                "media_url": "https://cdn.example.com/audio.ogg",
                "content": "Áudio enviado",
                "timestamp": "2026-11-24T12:00:00Z",
            },
        },
    )
    assert wh_out.status_code == 200

    threads = (await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)).json()
    assert len(threads) == 1
    thread_id = threads[0]["id"]
    assert threads[0]["last_message_direction"] == "outbound"
    assert threads[0]["last_message_status"] == "sent"

    msgs = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages", headers=headers)
    ).json()
    assert len(msgs) == 1
    assert msgs[0]["status"] == "sent"
    assert msgs[0]["delivered_at"] is None

    # 2. ReceiptTypeSender (`sender`) mantém `sent` (nunca promove para `delivered`)
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "5511988887777@s.whatsapp.net",
                "message_ids": ["MONO_OUT_1"],
                "status": "sent",
                "receipt_type": "sender",
                "timestamp": "2026-11-24T12:00:05Z",
            },
        },
    )
    msgs_after_sender = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages", headers=headers)
    ).json()
    assert msgs_after_sender[0]["status"] == "sent"
    assert msgs_after_sender[0]["delivered_at"] is None

    # 3. `read-self` NÃO altera mensagem `outbound`
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "5511988887777@s.whatsapp.net",
                "message_ids": ["MONO_OUT_1"],
                "status": "read",
                "receipt_type": "read-self",
                "timestamp": "2026-11-24T12:00:10Z",
            },
        },
    )
    msgs_after_self = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages", headers=headers)
    ).json()
    assert msgs_after_self[0]["status"] == "sent"
    assert msgs_after_self[0]["read_at"] is None

    # 4. `delivered` -> `read` -> `played` persiste timestamps sem regressão posterior
    for r_status, r_ts in (
        ("delivered", "2026-11-24T12:01:00Z"),
        ("read", "2026-11-24T12:02:00Z"),
        ("played", "2026-11-24T12:03:00Z"),
    ):
        resp_r = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.message.receipt",
                "payload": {
                    "instance_id": inst_id,
                    "chat_jid": "5511988887777@s.whatsapp.net",
                    "message_ids": ["MONO_OUT_1"],
                    "status": r_status,
                    "receipt_type": r_status if r_status != "delivered" else "",
                    "timestamp": r_ts,
                },
            },
        )
        assert resp_r.status_code == 200

    # Recibo tardio `delivered` de outro dispositivo NÃO deve regredir `played`
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "5511988887777@s.whatsapp.net",
                "message_ids": ["MONO_OUT_1"],
                "status": "delivered",
                "receipt_type": "",
                "timestamp": "2026-11-24T12:04:00Z",
            },
        },
    )

    msgs_final = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages", headers=headers)
    ).json()
    m_fin = msgs_final[0]
    assert m_fin["status"] == "played"
    assert m_fin["delivered_at"] is not None
    assert m_fin["read_at"] is not None
    assert m_fin["played_at"] is not None

    wa_msgs = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{inst_id}/messages",
            headers=headers,
        )
    ).json()
    wa_item = next(m for m in wa_msgs if m["external_id"] == "MONO_OUT_1")
    assert wa_item["status"] == "played"


@pytest.mark.asyncio
async def test_whatsapp_group_receipts_per_participant_and_race_condition_reconciliation(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Valida DKU-U2E (Grupos + Race Condition):
    1. Grupo com participant_count=3 (2 destinatários esperados): rastreia por participante normalizando `:device`,
       virando `delivered` quando 2/2 receberem, `read` somente quando 2/2 lerem e `played` em áudio quando 2/2 ouvirem.
    2. Race condition: recibo `read` recebido ANTES do commit do envio é reconciliado imediatamente em
       `send_thread_message` e `create_group_message`.
    """
    real_async_client = httpx.AsyncClient
    next_ext_id = "GRP_RACE_DEFAULT"

    def _custom_gw(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if request.method == "POST" and "/messages" in url_str:
            return httpx.Response(200, json={"ok": True, "message_id": next_ext_id})
        return httpx.Response(200, json={"ok": True, "app_state_synced": True})

    transport = httpx.MockTransport(_custom_gw)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: object, **kwargs: object) -> None:
            kwargs["transport"] = transport  # type: ignore[assignment]
            super().__init__(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", _PatchedClient)

    email = f"wa_grp_rcpt_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "WA Group Receipt"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_id = (
        await client.post(
            "/api/v1/workspaces",
            json={"name": "WA Grp Rcpt Org", "slug": f"wa-grp-rcpt-{uuid.uuid4().hex[:6]}"},
            headers=headers,
        )
    ).json()["id"]

    inst_id = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
            json={"name": "inst-rcpt"},
            headers=headers,
        )
    ).json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {"instance_id": inst_id, "phone": "5511900001111", "jid": "5511900001111@s.whatsapp.net"},
        },
    )

    grp = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups",
            json={
                "group_jid": "120363999000111@g.us",
                "instance_name": "inst-rcpt",
                "subject": "Equipe Recibos",
                "participant_count": 3,
                "is_monitored": True,
            },
            headers=headers,
        )
    ).json()
    group_id = grp["id"]

    next_ext_id = "GRP_AUDIO_1"
    send_grp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={
            "direction": "outbound",
            "message_type": "audio",
            "body": "[audio]",
            "media_url": "https://cdn.example.com/grp_voice.ogg",
            "is_voice_note": True,
        },
        headers=headers,
    )
    assert send_grp.status_code == 201
    assert send_grp.json()["status"] == "sent"

    # 1º participante recebe em dois aparelhos diferentes -> conta como 1 único participante (status ainda `sent`)
    for dev_jid in ("5511977771111:12@s.whatsapp.net", "5511977771111:0@s.whatsapp.net"):
        await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.message.receipt",
                "payload": {
                    "instance_id": inst_id,
                    "chat_jid": "120363999000111@g.us",
                    "sender_jid": dev_jid,
                    "sender_name": "Ana Campo",
                    "is_group": True,
                    "message_ids": ["GRP_AUDIO_1"],
                    "status": "delivered",
                    "timestamp": "2026-11-24T14:00:00Z",
                },
            },
        )
    gm_step1 = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages", headers=headers)
    ).json()[0]
    assert gm_step1["status"] == "sent"
    assert len(gm_step1["receipts_json"]) == 1

    # 2º participante recebe -> 2 de 2 entregues => vira `delivered`
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "120363999000111@g.us",
                "sender_jid": "5511977772222@s.whatsapp.net",
                "sender_name": "Bruno Obra",
                "is_group": True,
                "message_ids": ["GRP_AUDIO_1"],
                "status": "delivered",
                "timestamp": "2026-11-24T14:01:00Z",
            },
        },
    )
    gm_step2 = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages", headers=headers)
    ).json()[0]
    assert gm_step2["status"] == "delivered"
    assert gm_step2["delivered_at"] is not None

    # Apenas 1º participante lê -> continua `delivered`
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "120363999000111@g.us",
                "sender_jid": "5511977771111@s.whatsapp.net",
                "is_group": True,
                "message_ids": ["GRP_AUDIO_1"],
                "status": "read",
                "receipt_type": "read",
                "timestamp": "2026-11-24T14:02:00Z",
            },
        },
    )
    gm_step3 = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages", headers=headers)
    ).json()[0]
    assert gm_step3["status"] == "delivered"

    # 2º participante lê -> 2 de 2 leram => vira `read`; recibo tardio `delivered` não regride
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "120363999000111@g.us",
                "sender_jid": "5511977772222@s.whatsapp.net",
                "is_group": True,
                "message_ids": ["GRP_AUDIO_1"],
                "status": "read",
                "receipt_type": "read",
                "timestamp": "2026-11-24T14:03:00Z",
            },
        },
    )
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "120363999000111@g.us",
                "sender_jid": "5511977771111@s.whatsapp.net",
                "is_group": True,
                "message_ids": ["GRP_AUDIO_1"],
                "status": "delivered",
                "timestamp": "2026-11-24T14:04:00Z",
            },
        },
    )
    gm_step4 = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages", headers=headers)
    ).json()[0]
    assert gm_step4["status"] == "read"
    assert gm_step4["read_at"] is not None

    # Ambos participantes reproduzem o áudio -> `played`
    for s_jid in ("5511977771111@s.whatsapp.net", "5511977772222@s.whatsapp.net"):
        await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.message.receipt",
                "payload": {
                    "instance_id": inst_id,
                    "chat_jid": "120363999000111@g.us",
                    "sender_jid": s_jid,
                    "is_group": True,
                    "message_ids": ["GRP_AUDIO_1"],
                    "status": "played",
                    "receipt_type": "played",
                    "timestamp": "2026-11-24T14:05:00Z",
                },
            },
        )
    gm_step5 = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages", headers=headers)
    ).json()[0]
    assert gm_step5["status"] == "played"
    assert gm_step5["played_at"] is not None

    # Race Condition (1:1): webhook chega ANTES da persistência de send_thread_message
    await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5511966665555@s.whatsapp.net",
            "phone": "5511966665555",
            "profile_name": "Cliente Race",
            "message_type": "text",
            "body": "Olá!",
        },
        headers=headers,
    )
    race_thread_id = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)
    ).json()[0]["id"]

    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "5511966665555@s.whatsapp.net",
                "message_ids": ["WA_RACE_BEFORE_COMMIT_1"],
                "status": "read",
                "receipt_type": "read",
                "timestamp": "2026-11-24T14:10:00Z",
            },
        },
    )
    next_ext_id = "WA_RACE_BEFORE_COMMIT_1"
    race_send = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{race_thread_id}/messages",
        json={"message_type": "text", "body": "Oi! Já reconciliado."},
        headers=headers,
    )
    assert race_send.status_code == 201
    assert race_send.json()["status"] == "read"
    assert race_send.json()["delivered_at"] is not None
    assert race_send.json()["read_at"] is not None


@pytest.mark.asyncio
async def test_whatsapp_media_retry_rescue_on_demand_and_wide_sweep(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida MediaRetry payload, HTTP 410 unrecoverable, POST /api/wa/data/rescue-media e sweep > 14 dias."""
    import base64
    from datetime import UTC, datetime, timedelta

    from src.core.database import get_db
    from src.main import app
    from src.slices.whatsapp.models import WhatsAppMessage
    from src.slices.whatsapp.service import (
        rescue_pending_whatsapp_media_by_id,
        sweep_pending_whatsapp_media,
    )

    owner_email = f"rescue_owner_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "Owner Rescue"},
    )
    tok = (
        await client.post("/api/v1/auth/login", json={"email": owner_email, "password": "Password123!"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Rescue Org", "slug": f"rescue-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]
    create_inst = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Inst Rescue MediaRetry", "phone_number": "559990107004"},
        headers=headers,
    )
    assert create_inst.status_code == 201
    inst_data = create_inst.json()
    inst_id = uuid.UUID(inst_data["id"])
    hub_headers = {"apikey": inst_data["api_key"]}

    group_jid = "120363000000000203@g.us"
    hist_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": str(inst_id),
                "sync_type": "FULL",
                "contacts": [],
                "conversations": [],
                "groups": [
                    {
                        "group_jid": group_jid,
                        "subject": "SANTA LUZIA TESTE",
                        "messages": [
                            {
                                "message_id": "MSG_RESCUE_OK_1",
                                "sender_jid": "100000000000001@lid",
                                "is_from_me": False,
                                "timestamp": "2026-09-20T12:00:00Z",
                                "media_type": "image",
                                "raw_media_info": {
                                    "direct_path": "/v/t62.7118-24/ok1",
                                    "media_key": "a2V5X29rXzE=",
                                    "mimetype": "image/jpeg",
                                    "file_length": 4096,
                                },
                            },
                            {
                                "message_id": "MSG_RESCUE_410_2",
                                "sender_jid": "100000000000001@lid",
                                "is_from_me": False,
                                "timestamp": "2026-09-10T12:00:00Z",
                                "media_type": "image",
                                "raw_media_info": {
                                    "direct_path": "/v/t62.7118-24/gone2",
                                    "media_key": "a2V5X2dvbmVfMg==",
                                    "mimetype": "image/jpeg",
                                    "file_length": 4096,
                                },
                            },
                        ],
                    }
                ],
            },
        },
    )
    assert hist_resp.status_code == 200

    # Força created_at > 60 dias na mensagem MSG_RESCUE_OK_1 para validar sweep sem corte de 14 dias
    override_db = app.dependency_overrides[get_db]
    agen = override_db()
    db_sess = await agen.__anext__()
    try:
        from sqlalchemy import select

        rows = (
            await db_sess.execute(
                select(WhatsAppMessage).where(WhatsAppMessage.instance_id == inst_id)
            )
        ).scalars().all()
        by_ext = {r.external_id: r for r in rows}
        assert len(by_ext) == 2
        by_ext["MSG_RESCUE_OK_1"].created_at = datetime.now(UTC) - timedelta(days=60)
        db_sess.add(by_ext["MSG_RESCUE_OK_1"])
        await db_sess.commit()

        captured_payloads: list[dict[str, object]] = []
        fake_jpg = b"\xff\xd8\xff\xe0" + b"JFIFDATA" * 32

        class _FakeGwResp:
            def __init__(self, status_code: int, body: dict[str, object]) -> None:
                self.status_code = status_code
                self._body = body

            def json(self) -> dict[str, object]:
                return self._body

        async def _fake_gw_post(self: object, url: str, **kwargs: object) -> _FakeGwResp:
            payload = dict(kwargs.get("json") or {})  # type: ignore[arg-type]
            captured_payloads.append(payload)
            if payload.get("message_id") == "MSG_RESCUE_410_2":
                return _FakeGwResp(410, {"error": "not_found", "media_retry_status": "not_found"})
            return _FakeGwResp(
                200,
                {
                    "data_base64": base64.b64encode(fake_jpg).decode("ascii"),
                    "mimetype": "image/jpeg",
                },
            )

        import httpx

        monkeypatch.setattr(httpx.AsyncClient, "post", _fake_gw_post)

        # 1. HTTP 410 marca raw_media_info=None e retorna unrecoverable
        res_410 = await rescue_pending_whatsapp_media_by_id(
            db_sess, by_ext["MSG_RESCUE_410_2"].id
        )
        assert res_410["status"] == "unrecoverable"
        await db_sess.refresh(by_ext["MSG_RESCUE_410_2"])
        assert by_ext["MSG_RESCUE_410_2"].raw_media_info is None

        # 2. Sweep sem limite de 14 dias encontra e resgata a mensagem de 60 dias atrás
        sweep_res = await sweep_pending_whatsapp_media(db_sess, batch_limit=10)
        assert sweep_res["scanned"] >= 1
        assert sweep_res["rescued"] >= 1
        await db_sess.refresh(by_ext["MSG_RESCUE_OK_1"])
        assert (by_ext["MSG_RESCUE_OK_1"].media_url or "").startswith("/api/v1/storage/files/")
        assert by_ext["MSG_RESCUE_OK_1"].raw_media_info is None

        assert any(
            p.get("allow_media_retry") is True and p.get("chat_jid") == group_jid
            for p in captured_payloads
        )
    finally:
        try:
            await agen.__anext__()
        except StopAsyncIteration:
            pass

    # 3. Endpoint POST /api/wa/data/rescue-media resgata nova pendência no grupo e zera pendências
    hist_ep = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": str(inst_id),
                "sync_type": "FULL",
                "contacts": [],
                "conversations": [],
                "groups": [
                    {
                        "group_jid": group_jid,
                        "subject": "SANTA LUZIA TESTE",
                        "messages": [
                            {
                                "message_id": "MSG_RESCUE_EP_3",
                                "sender_jid": "100000000000001@lid",
                                "is_from_me": False,
                                "timestamp": "2026-10-06T13:08:27Z",
                                "media_type": "image",
                                "raw_media_info": {
                                    "direct_path": "/v/t62.7118-24/ep3",
                                    "media_key": "a2V5X2VwXzM=",
                                    "mimetype": "image/jpeg",
                                    "file_length": 4096,
                                },
                            }
                        ],
                    }
                ],
            },
        },
    )
    assert hist_ep.status_code == 200

    fake_jpg_ep = b"\xff\xd8\xff\xe0" + b"EPDATA" * 32

    class _FakeGwRespEp:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "data_base64": base64.b64encode(fake_jpg_ep).decode("ascii"),
                "mimetype": "image/jpeg",
            }

    async def _fake_gw_post_ep(self: object, url: str, **kwargs: object) -> _FakeGwRespEp:
        return _FakeGwRespEp()

    import httpx as _httpx

    monkeypatch.setattr(_httpx.AsyncClient, "post", _fake_gw_post_ep)
    rescue_ep = await client.post(
        "/api/wa/data/rescue-media",
        json={"chat_jid": group_jid, "limit": 25, "enqueue_remaining": True},
        headers=hub_headers,
    )
    assert rescue_ep.status_code == 200
    body_ep = rescue_ep.json()
    assert body_ep["chat_jid"] == group_jid
    assert body_ep["total_pending_before"] == 1
    assert body_ep["processed"] == 1
    assert body_ep["rescued"] == 1













