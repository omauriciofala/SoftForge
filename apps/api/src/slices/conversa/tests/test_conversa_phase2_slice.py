import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient, prefix: str = "conversa") -> tuple[str, dict[str, str]]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Conversa Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Conversa Org {prefix}", "slug": f"conv-{prefix}-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    return ws_resp.json()["id"], headers


@pytest.mark.asyncio
async def test_conversa_channels_and_templates_crud(client: AsyncClient) -> None:
    """Valida criação de canais com mascaramento de token e modelos HSM com contagem de variáveis."""
    workspace_id, headers = await _setup_workspace(client, "chan")

    # 1. Criar conexão WhatsApp Cloud API com token secreto
    create_ch = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/channels",
        json={
            "name": "Meta Cloud Oficial",
            "channel_type": "whatsapp_cloud",
            "external_account_id": "1092837465",
            "access_token": "EAAB_SUPER_SECRET_META_TOKEN_9876",
            "config_json": {"waba_id": "9988776655"},
        },
        headers=headers,
    )
    assert create_ch.status_code == 201
    ch_data = create_ch.json()
    assert ch_data["name"] == "Meta Cloud Oficial"
    assert ch_data["channel_type"] == "whatsapp_cloud"
    assert ch_data["token_last4"] == "••••9876"
    assert "access_token" not in ch_data
    channel_id = ch_data["id"]

    # 2. Listar canais filtrando por tipo
    list_ch = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/channels?channel_type=whatsapp_cloud",
        headers=headers,
    )
    assert list_ch.status_code == 200
    assert len(list_ch.json()) == 1

    # 3. Criar modelo HSM com variáveis {{1}} e {{2}}
    create_tpl = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/templates",
        json={
            "name": "boas_vindas_lead",
            "category": "MARKETING",
            "language": "pt_BR",
            "header_text": "Olá {{1}}!",
            "body_text": "Bem-vindo(a) {{1}}, seu consultor {{2}} já está disponível.",
            "footer_text": "Equipe RedePronta",
            "status": "APPROVED",
        },
        headers=headers,
    )
    assert create_tpl.status_code == 201
    tpl_data = create_tpl.json()
    assert tpl_data["name"] == "boas_vindas_lead"
    assert tpl_data["variables_count"] == 2
    assert tpl_data["status"] == "APPROVED"
    tpl_id = tpl_data["id"]

    # 4. Atualizar status do canal e excluir template
    patch_ch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/channels/{channel_id}",
        json={"name": "Meta Cloud Principal", "is_active": True},
        headers=headers,
    )
    assert patch_ch.status_code == 200
    assert patch_ch.json()["name"] == "Meta Cloud Principal"

    del_tpl = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/conversa/templates/{tpl_id}",
        headers=headers,
    )
    assert del_tpl.status_code == 204


@pytest.mark.asyncio
async def test_conversa_contacts_manual_name_protection_and_ficha_merge(client: AsyncClient) -> None:
    """
    Valida as invariantes críticas de Contatos:
    1. Proteção de name_source='manual' contra sobrescrita por profile_name automático em mensagens inbound.
    2. Merge campo a campo da Ficha de Qualificação (JSONB), onde null remove a chave.
    """
    workspace_id, headers = await _setup_workspace(client, "contacts")

    # 1. Ingerir primeira mensagem inbound (cria contato automaticamente com name_source='perfil')
    inbound_1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "evolution",
            "wa_identity": "123456789@lid",
            "phone": "5511988887777",
            "profile_name": "Joao PushName",
            "body": "Olá, gostaria de orçamento!",
        },
        headers=headers,
    )
    assert inbound_1.status_code == 201

    contacts_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        headers=headers,
    )
    assert contacts_resp.status_code == 200
    contacts = contacts_resp.json()
    assert len(contacts) == 1
    contact = contacts[0]
    contact_id = contact["id"]
    assert contact["name"] == "Joao PushName"
    assert contact["name_source"] == "perfil"
    assert contact["wa_identity"] == "123456789@lid"

    # 2. Operador edita manualmente o nome do contato -> congela name_source='manual'
    patch_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        json={"name": "Dr. João Carlos Silva"},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Dr. João Carlos Silva"
    assert patch_resp.json()["name_source"] == "manual"

    # 3. Nova mensagem inbound chega com outro profile_name -> NÃO pode sobrescrever o nome manual
    inbound_2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "evolution",
            "wa_identity": "123456789@lid",
            "phone": "5511988887777",
            "profile_name": "J. Silva Apelido",
            "body": "Alguma novidade?",
        },
        headers=headers,
    )
    assert inbound_2.status_code == 201

    contacts_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        headers=headers,
    )
    assert contacts_after.json()[0]["name"] == "Dr. João Carlos Silva"
    assert contacts_after.json()[0]["name_source"] == "manual"

    # 4. Merge campo a campo da Ficha de Qualificação (JSONB)
    ficha_1 = await client.put(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}/ficha",
        json={
            "ficha": {
                "interesse": "Implante Dentário",
                "urgencia": "Alta",
                "orcamento_estimado": "R$ 8.500",
            }
        },
        headers=headers,
    )
    assert ficha_1.status_code == 200
    assert ficha_1.json()["ficha"] == {
        "interesse": "Implante Dentário",
        "urgencia": "Alta",
        "orcamento_estimado": "R$ 8.500",
    }

    # Merge parcial + remoção de chave com null
    ficha_2 = await client.put(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}/ficha",
        json={
            "ficha": {
                "urgencia": None,
                "convenio": "Particular",
            }
        },
        headers=headers,
    )
    assert ficha_2.status_code == 200
    assert ficha_2.json()["ficha"] == {
        "interesse": "Implante Dentário",
        "orcamento_estimado": "R$ 8.500",
        "convenio": "Particular",
    }


@pytest.mark.asyncio
async def test_conversa_inbox_24h_window_guard_and_hsm(client: AsyncClient) -> None:
    """
    Valida a regra da Janela de 24h na Caixa de Entrada 1:1:
    - Conversa WhatsApp Cloud sem interação inbound nas últimas 24h tem window_open=False.
    - Tentativa de enviar texto livre com janela fechada retorna 400 WINDOW_24H_CLOSED.
    - Envio de template HSM com janela fechada é permitido (201).
    - Após mensagem inbound do cliente, window_open passa para True e texto livre é permitido.
    """
    workspace_id, headers = await _setup_workspace(client, "inbox")

    # 1. Criar contato e abrir thread outbound (sem inbound prévio)
    contact_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Maria Lead",
            "wa_identity": "5511977776666@s.whatsapp.net",
            "phone": "5511977776666",
            "channel": "whatsapp",
        },
        headers=headers,
    )
    assert contact_resp.status_code == 201
    contact_id = contact_resp.json()["id"]

    thread_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        json={"contact_id": contact_id, "channel": "whatsapp"},
        headers=headers,
    )
    assert thread_resp.status_code == 201
    thread_data = thread_resp.json()
    thread_id = thread_data["id"]
    assert thread_data["window_open"] is False

    # 2. Tentar enviar mensagem de texto livre com janela de 24h fechada -> 400
    blocked_msg = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={
            "body": "Oi Maria, tudo bem?",
            "message_type": "text",
        },
        headers=headers,
    )
    assert blocked_msg.status_code == 400
    assert blocked_msg.json()["error"] == "WINDOW_24H_CLOSED"

    # 3. Enviar template HSM com janela fechada -> 201 permitido
    hsm_msg = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={
            "body": "Olá Maria, retomando nosso contato sobre sua solicitação.",
            "message_type": "template",
            "template_name": "retomada_atendimento",
        },
        headers=headers,
    )
    assert hsm_msg.status_code == 201
    assert hsm_msg.json()["message_type"] == "template"

    # 4. Cliente responde (inbound) -> abre a janela de 24h
    inbound_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5511977776666@s.whatsapp.net",
            "phone": "5511977776666",
            "body": "Oi! Pode falar sim.",
        },
        headers=headers,
    )
    assert inbound_resp.status_code == 201

    # Verificar que a thread agora está com window_open=True
    threads_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        headers=headers,
    )
    assert threads_list.status_code == 200
    updated_thread = next(t for t in threads_list.json() if t["id"] == thread_id)
    assert updated_thread["window_open"] is True
    assert updated_thread["unread_count"] >= 1

    # 5. Agora o envio de texto livre funciona normalmente
    free_text = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={
            "body": "Perfeito! Vou te enviar a proposta em PDF.",
            "message_type": "text",
        },
        headers=headers,
    )
    assert free_text.status_code == 201
    assert free_text.json()["direction"] == "outbound"


@pytest.mark.asyncio
async def test_conversa_groups_and_social_gbp(client: AsyncClient) -> None:
    """Valida gestão de Grupos de WhatsApp e Social & Google Meu Negócio (comentários e avaliações)."""
    workspace_id, headers = await _setup_workspace(client, "social")

    # 1. Criar grupo de WhatsApp e enviar mensagens
    grp_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        json={
            "group_jid": "12036304958673@g.us",
            "instance_name": "instancia-comercial",
            "subject": "Comunidade VIP Clientes",
            "participant_count": 48,
            "is_monitored": True,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    grp_msg = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={
            "sender_name": "Carlos Participante",
            "sender_phone": "5511966665555",
            "body": "Bom dia pessoal! Quando sai o próximo lote?",
            "direction": "inbound",
        },
        headers=headers,
    )
    assert grp_msg.status_code == 201

    grp_msgs_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        headers=headers,
    )
    assert grp_msgs_list.status_code == 200
    assert len(grp_msgs_list.json()) == 1

    # 2. Criar publicação do Instagram e comentário vinculado
    post_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/social/posts",
        json={
            "platform": "instagram",
            "external_post_id": "IG_POST_998877",
            "caption": "Confira nosso lançamento de outono! 🚀",
            "likes_count": 142,
        },
        headers=headers,
    )
    assert post_resp.status_code == 201
    post_id = post_resp.json()["id"]

    comment_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/social/interactions",
        json={
            "post_id": post_id,
            "platform": "instagram",
            "interaction_type": "comment",
            "author_name": "Ana Clara",
            "author_handle": "@anaclara.ofc",
            "content": "Qual o valor? Enviam para SP?",
        },
        headers=headers,
    )
    assert comment_resp.status_code == 201
    comment_id = comment_resp.json()["id"]
    assert comment_resp.json()["status"] == "pending"

    # 3. Criar avaliação 5 estrelas do Google Meu Negócio (GBP)
    review_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/social/interactions",
        json={
            "platform": "gbp",
            "interaction_type": "review",
            "author_name": "Roberto Mendes",
            "content": "Excelente atendimento e rapidez na entrega!",
            "rating": 5,
        },
        headers=headers,
    )
    assert review_resp.status_code == 201
    review_id = review_resp.json()["id"]
    assert review_resp.json()["rating"] == 5

    # 4. Responder à avaliação do Google Meu Negócio
    reply_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/social/interactions/{review_id}/reply",
        json={"reply_text": "Muito obrigado pelo feedback, Roberto! Conte sempre conosco."},
        headers=headers,
    )
    assert reply_resp.status_code == 200
    assert reply_resp.json()["status"] == "replied"
    assert "Muito obrigado" in reply_resp.json()["reply_text"]

    # 5. Filtrar interações por tipo (comment vs review)
    comments_only = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/social/interactions?interaction_type=comment",
        headers=headers,
    )
    assert comments_only.status_code == 200
    assert len(comments_only.json()) == 1
    assert comments_only.json()[0]["id"] == comment_id

    reviews_only = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/social/interactions?interaction_type=review",
        headers=headers,
    )
    assert reviews_only.status_code == 200
    assert len(reviews_only.json()) == 1
    assert reviews_only.json()[0]["id"] == review_id
