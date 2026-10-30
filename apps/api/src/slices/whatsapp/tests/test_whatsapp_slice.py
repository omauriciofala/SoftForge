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



