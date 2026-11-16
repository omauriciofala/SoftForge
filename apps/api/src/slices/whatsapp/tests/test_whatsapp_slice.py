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
                    "phone": ""
                })
            elif request.method == "DELETE":
                return httpx.Response(200, json={
                    "status": "disconnected"
                })
            elif request.method == "POST" and "/messages" in url_str:
                return httpx.Response(200, json={
                    "message_id": "mock_msg_id",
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

    # 3. Excluir permanentemente o arquivo em Arquivos marca media_deleted = True na listagem do chat
    del_resp = await client.delete(
        f"/api/v1/workspaces/{ws_id}/storage/files/{existing_fid}",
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





