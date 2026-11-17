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
            "channel": "whatsapp",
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
            "channel": "whatsapp",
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
    - Conversa WhatsApp Gateway (QR Code / "whatsapp") tem window_open=True sempre (sem trava de 24h).
    - Conversa WhatsApp Cloud API Oficial ("whatsapp_cloud") sem interação inbound nas últimas 24h tem window_open=False.
    - Tentativa de enviar texto livre com janela fechada em whatsapp_cloud retorna 400 WINDOW_24H_CLOSED.
    - Envio de template HSM com janela fechada é permitido (201).
    - Após mensagem inbound do cliente, window_open passa para True e texto livre é permitido.
    """
    workspace_id, headers = await _setup_workspace(client, "inbox")

    # 1. Criar contato e abrir thread na API Oficial (whatsapp_cloud) sem inbound prévio
    contact_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Maria Lead",
            "wa_identity": "5511977776666@s.whatsapp.net",
            "phone": "5511977776666",
            "channel": "whatsapp_cloud",
        },
        headers=headers,
    )
    assert contact_resp.status_code == 201
    contact_id = contact_resp.json()["id"]

    thread_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        json={"contact_id": contact_id, "channel": "whatsapp_cloud"},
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
            "channel": "whatsapp_cloud",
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


@pytest.mark.asyncio
async def test_conversa_pipeline_kanban_and_audited_stage_events(client: AsyncClient) -> None:
    """Valida criação de Lead no Kanban e trilha auditada de mudanças de estágio (StageEvent)."""
    workspace_id, headers = await _setup_workspace(client, "pipeline")

    contact_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Fernanda Costa",
            "wa_identity": "5511955554444@s.whatsapp.net",
            "phone": "5511955554444",
            "channel": "whatsapp",
            "ctwa_clid": "CTWA_AD_CLICK_123",
        },
        headers=headers,
    )
    assert contact_resp.status_code == 201
    contact_id = contact_resp.json()["id"]

    # 1. Criar Lead no estágio 'novo'
    lead_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/leads",
        json={
            "contact_id": contact_id,
            "title": "Implante Protocolo Superior",
            "stage": "novo",
            "estimated_value_cents": 1250000,
            "source": "anuncio",
            "ctwa_clid": "CTWA_AD_CLICK_123",
        },
        headers=headers,
    )
    assert lead_resp.status_code == 201
    lead_data = lead_resp.json()
    lead_id = lead_data["id"]
    assert lead_data["stage"] == "novo"
    assert lead_data["contact_name"] == "Fernanda Costa"
    assert len(lead_data["stage_events"]) == 1
    assert lead_data["stage_events"][0]["to_stage"] == "novo"

    # 2. Mover para 'qualificado' pela IA
    move_1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/leads/{lead_id}/move",
        json={
            "to_stage": "qualificado",
            "actor_type": "ai",
            "reason": "Cliente confirmou disponibilidade financeira e urgência.",
        },
        headers=headers,
    )
    assert move_1.status_code == 200
    assert move_1.json()["stage"] == "qualificado"
    assert move_1.json()["closed_at"] is None
    assert len(move_1.json()["stage_events"]) == 2

    # 3. Mover para 'ganho' pelo operador humano -> preenche closed_at
    move_2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/leads/{lead_id}/move",
        json={
            "to_stage": "ganho",
            "actor_type": "operator",
            "reason": "Contrato assinado presencialmente.",
        },
        headers=headers,
    )
    assert move_2.status_code == 200
    moved_lead = move_2.json()
    assert moved_lead["stage"] == "ganho"
    assert moved_lead["closed_at"] is not None
    assert len(moved_lead["stage_events"]) == 3
    last_ev = moved_lead["stage_events"][-1]
    assert last_ev["from_stage"] == "qualificado"
    assert last_ev["to_stage"] == "ganho"
    assert last_ev["reason"] == "Contrato assinado presencialmente."


@pytest.mark.asyncio
async def test_conversa_bookings_and_double_booking_conflict(client: AsyncClient) -> None:
    """Valida criação de compromissos na Agenda e bloqueio 409 contra double-booking do mesmo especialista."""
    workspace_id, headers = await _setup_workspace(client, "bookings")

    # 1. Criar primeiro agendamento para Dr. Roberto das 14:00 às 15:00
    b1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/bookings",
        json={
            "title": "Avaliação Inicial — Marcos",
            "specialist_name": "Dr. Roberto",
            "starts_at": "2026-11-10T14:00:00Z",
            "ends_at": "2026-11-10T15:00:00Z",
        },
        headers=headers,
    )
    assert b1.status_code == 201
    b1_id = b1.json()["id"]

    # 2. Tentar criar agendamento conflitante (14:30 às 15:30) para o mesmo Dr. Roberto -> 409
    b_conflict = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/bookings",
        json={
            "title": "Avaliação Conflitante",
            "specialist_name": "Dr. Roberto",
            "starts_at": "2026-11-10T14:30:00Z",
            "ends_at": "2026-11-10T15:30:00Z",
        },
        headers=headers,
    )
    assert b_conflict.status_code == 409
    assert b_conflict.json()["error"] == "BOOKING_SLOT_CONFLICT"

    # 3. Agendar no mesmo horário para outra especialista (Dra. Helena) -> 201 permitido
    b_other = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/bookings",
        json={
            "title": "Retorno — Dra. Helena",
            "specialist_name": "Dra. Helena",
            "starts_at": "2026-11-10T14:30:00Z",
            "ends_at": "2026-11-10T15:30:00Z",
        },
        headers=headers,
    )
    assert b_other.status_code == 201

    # 4. Cancelar o agendamento original do Dr. Roberto libera o horário
    cancel_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/bookings/{b1_id}",
        json={"status": "cancelled"},
        headers=headers,
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    b_after_cancel = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/bookings",
        json={
            "title": "Novo Encaixe — Dr. Roberto",
            "specialist_name": "Dr. Roberto",
            "starts_at": "2026-11-10T14:15:00Z",
            "ends_at": "2026-11-10T15:00:00Z",
        },
        headers=headers,
    )
    assert b_after_cancel.status_code == 201


@pytest.mark.asyncio
async def test_conversa_agent_lab_and_results_capi_isolation(client: AsyncClient) -> None:
    """
    Valida:
    - Configuração do Agente de IA + simulador de Laboratório com nota do Juiz de IA.
    - Isolamento estrito de dados de teste (is_test=True) nas métricas reais de Resultados.
    - Disparo de evento Meta CAPI herdando ctwa_clid do lead.
    """
    workspace_id, headers = await _setup_workspace(client, "results")

    # 1. Obter e atualizar configuração do Agente de IA
    cfg_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/agent/config",
        headers=headers,
    )
    assert cfg_get.status_code == 200
    assert cfg_get.json()["agent_name"] == "Assistente Conversa IA"

    cfg_put = await client.put(
        f"/api/v1/workspaces/{workspace_id}/conversa/agent/config",
        json={
            "agent_name": "Sofia Concierge",
            "qualification_fields": ["interesse", "orcamento", "prazo"],
            "handoff_keywords": ["humano", "atendente", "reclamacao"],
            "external_bot_enabled": True,
            "external_bot_url": "https://bot.redepronta.com/webhook",
            "external_bot_token": "SECRET_BOT_TOKEN_4321",
        },
        headers=headers,
    )
    assert cfg_put.status_code == 200
    assert cfg_put.json()["agent_name"] == "Sofia Concierge"
    assert cfg_put.json()["external_bot_token_last4"] == "••••4321"
    assert len(cfg_put.json()["qualification_fields"]) == 3

    # 2. Executar bateria de simulação no Laboratório (is_test=True)
    lab_run = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/agent/lab/runs",
        json={
            "persona_name": "Lead perguntando preço e agendamento",
            "scenario_prompt": "Cliente interessado em avaliação rápida",
            "customer_message": "Olá, qual o valor da consulta? Meu orçamento é R$ 3.500 e tenho urgência.",
        },
        headers=headers,
    )
    assert lab_run.status_code == 201
    lab_data = lab_run.json()
    assert lab_data["is_test"] is True
    assert lab_data["judge_score"] >= 70
    assert lab_data["judge_verdict"] in ("approved", "needs_tuning")

    # 3. Criar um contato real com ctwa_clid + Lead real ganho (R$ 3.500,00)
    real_contact = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Cliente Real Meta Ads",
            "wa_identity": "5511933332222@s.whatsapp.net",
            "phone": "5511933332222",
            "source": "anuncio",
            "ctwa_clid": "CTWA_REAL_999",
        },
        headers=headers,
    )
    real_contact_id = real_contact.json()["id"]

    real_lead = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/leads",
        json={
            "contact_id": real_contact_id,
            "title": "Tratamento Completo",
            "stage": "ganho",
            "estimated_value_cents": 350000,
            "source": "anuncio",
            "ctwa_clid": "CTWA_REAL_999",
            "is_test": False,
        },
        headers=headers,
    )
    assert real_lead.status_code == 201
    real_lead_id = real_lead.json()["id"]

    # 4. Criar Lead de teste do Lab (is_test=True, R$ 99.999,00) -> NÃO pode contaminar o funil real
    test_lead = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/leads",
        json={
            "contact_id": real_contact_id,
            "title": "Lead Sintético Lab",
            "stage": "ganho",
            "estimated_value_cents": 9999900,
            "is_test": True,
        },
        headers=headers,
    )
    assert test_lead.status_code == 201

    # 5. Disparar evento Meta CAPI para o lead real (herda ctwa_clid automaticamente)
    capi_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/results/capi-events",
        json={
            "lead_id": real_lead_id,
            "event_name": "Purchase",
            "value_cents": 350000,
            "currency": "BRL",
        },
        headers=headers,
    )
    assert capi_resp.status_code == 201
    assert capi_resp.json()["ctwa_clid"] == "CTWA_REAL_999"
    assert capi_resp.json()["status"] == "sent"

    # 6. Conferir sumário executivo de Resultados (garantindo isolamento de is_test=True)
    summary_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/results/summary",
        headers=headers,
    )
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["total_leads"] == 1
    assert summary["stage_counts"].get("ganho") == 1
    assert summary["won_value_cents"] == 350000
    assert summary["capi_events_count"] == 1
    assert summary["ctwa_attributed_leads"] == 1
    assert summary["avg_lab_judge_score"] >= 70


@pytest.mark.asyncio
async def test_conversa_etl_uuidv5_determinism(client: AsyncClient) -> None:
    """Valida determinismo UUIDv5 de legacy_to_uuid no script staging/conversa/etl_migrate.py."""
    import importlib.util
    from pathlib import Path

    etl_path = None
    for parent in Path(__file__).resolve().parents:
        cand = parent / "staging" / "conversa" / "etl_migrate.py"
        if cand.exists():
            etl_path = cand
            break
    assert etl_path is not None and etl_path.exists()
    spec = importlib.util.spec_from_file_location("conversa_etl", etl_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    u1 = mod.legacy_to_uuid("contact", "cuid_legacy_001")
    u2 = mod.legacy_to_uuid("contact", "cuid_legacy_001")
    u3 = mod.legacy_to_uuid("lead", "cuid_legacy_001")
    assert u1 == u2
    assert u1 != u3


@pytest.mark.asyncio
async def test_conversa_close_thread_timestamps_and_independent_sessions_history(
    client: AsyncClient,
) -> None:
    """
    Valida o ciclo completo de Encerramento em /crm/inbox e Histórico em /crm/contatos:
    1. Mensagem inbound inicia Sessão #1 com `started_at` preenchido e `closed_at=None`.
    2. Encerrar (`status='resolved'`) grava `closed_at` e retira a conversa de `GET /conversa/threads?status=open`.
    3. Nova mensagem futura do mesmo contato cria uma Sessão #2 independente (novo `id` e novo `started_at`),
       mantendo a Sessão #1 congelada e íntegra no Histórico do contato (`GET /conversa/contacts/{id}/threads`).
    """
    workspace_id, headers = await _setup_workspace(client, "closehist")

    in_1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "559991112233",
            "phone": "559991112233",
            "profile_name": "Marcos Representações",
            "message_type": "text",
            "body": "Olá, preciso cotar 20 sacos de cimento",
            "external_id": "IN_SESS1_M1",
        },
        headers=headers,
    )
    assert in_1.status_code == 201
    sess1_thread_id = in_1.json()["thread_id"]

    open_before = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads?status=open",
        headers=headers,
    )
    assert open_before.status_code == 200
    assert len(open_before.json()) == 1
    sess1_obj = open_before.json()[0]
    assert sess1_obj["id"] == sess1_thread_id
    assert sess1_obj["started_at"] is not None
    assert sess1_obj["closed_at"] is None
    assert sess1_obj["messages_count"] == 1
    contact_id = sess1_obj["contact_id"]

    # Operador clica em "Encerrar"
    close_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{sess1_thread_id}",
        json={"status": "resolved", "mark_as_read": True},
        headers=headers,
    )
    assert close_resp.status_code == 200
    closed_data = close_resp.json()
    assert closed_data["status"] == "resolved"
    assert closed_data["closed_at"] is not None
    assert closed_data["unread_count"] == 0

    # Some imediatamente da sub-sidebar ativa (/crm/inbox)
    open_after_close = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads?status=open",
        headers=headers,
    )
    assert open_after_close.status_code == 200
    assert open_after_close.json() == []

    # Tentar enviar mensagem na sessão encerrada deve ser bloqueado com 409 THREAD_CLOSED
    send_on_closed = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{sess1_thread_id}/messages",
        json={"message_type": "text", "body": "Tentativa em sessão encerrada"},
        headers=headers,
    )
    assert send_on_closed.status_code == 409
    assert "encerrada" in send_on_closed.json().get("message", "").lower()

    # Nova mensagem em novo atendimento -> cria Sessão #2 independente!
    in_2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "559991112233",
            "phone": "559991112233",
            "profile_name": "Marcos Representações",
            "message_type": "text",
            "body": "Bom dia, quero fazer um segundo pedido!",
            "external_id": "IN_SESS2_M1",
        },
        headers=headers,
    )
    assert in_2.status_code == 201
    sess2_thread_id = in_2.json()["thread_id"]
    assert sess2_thread_id != sess1_thread_id

    # Endpoint da página /crm/contatos/<id>/historico retorna as 2 sessões (1 aberta + 1 encerrada)
    contact_detail = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        headers=headers,
    )
    assert contact_detail.status_code == 200
    assert contact_detail.json()["name"] == "Marcos Representações"

    contact_hist = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}/threads",
        headers=headers,
    )
    assert contact_hist.status_code == 200
    hist_items = contact_hist.json()
    assert len(hist_items) == 2

    by_id = {item["id"]: item for item in hist_items}
    assert by_id[sess1_thread_id]["status"] == "resolved"
    assert by_id[sess1_thread_id]["closed_at"] is not None
    assert by_id[sess1_thread_id]["messages_count"] == 1
    assert by_id[sess2_thread_id]["status"] == "open"
    assert by_id[sess2_thread_id]["closed_at"] is None
    assert by_id[sess2_thread_id]["messages_count"] == 1



