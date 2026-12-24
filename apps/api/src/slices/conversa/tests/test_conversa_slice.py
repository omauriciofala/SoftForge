import base64
import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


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

    # 7. Garantir que desligar a chave mestre IA Geral zera ai_active_pct mesmo com threads ativas
    thread_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        json={"contact_id": real_contact_id, "channel": "whatsapp"},
        headers=headers,
    )
    assert thread_resp.status_code in (200, 201)

    summary_on = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/results/summary",
        headers=headers,
    )
    assert summary_on.status_code == 200
    assert summary_on.json()["ai_active_pct"] == 100.0

    disable_ai = await client.put(
        f"/api/v1/workspaces/{workspace_id}/conversa/agent/config",
        json={"is_enabled": False},
        headers=headers,
    )
    assert disable_ai.status_code == 200
    assert disable_ai.json()["is_enabled"] is False

    summary_off = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/results/summary",
        headers=headers,
    )
    assert summary_off.status_code == 200
    assert summary_off.json()["ai_active_pct"] == 0.0

    reenable_ai = await client.put(
        f"/api/v1/workspaces/{workspace_id}/conversa/agent/config",
        json={"is_enabled": True},
        headers=headers,
    )
    assert reenable_ai.status_code == 200
    summary_restored = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/results/summary",
        headers=headers,
    )
    assert summary_restored.status_code == 200
    assert summary_restored.json()["ai_active_pct"] == 100.0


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


@pytest.mark.asyncio
async def test_conversa_contact_person_link_and_bidirectional_profile_name_sync(
    client: AsyncClient,
) -> None:
    """
    Valida o vínculo explícito 1:1 Contato (Conversa) <-> Pessoa (Pessoas) (#141):
    - Contatos nascem desvinculados (sem auto-link silencioso por telefone).
    - Vincular a uma Pessoa existente ativa o papel `is_contact=True`, sincroniza
      `ConversaContact.name <-> PessoasPerson.profile_name` e propaga `contact_person_name` nas threads.
    - Contato com nome apenas numérico adota `profile_name || name` da Pessoa ao vincular.
    - Criação rápida (`create_person`) cria e vincula nova Pessoa no mesmo PATCH, desfazendo vínculo anterior.
    - Desvincular (`person_id=None`) limpa `is_contact=False` e `whatsapp_contact_id=None`.
    """
    workspace_id, headers = await _setup_workspace(client, "personlink")

    # 1. Criar Pessoa existente (Cliente PJ) com mesmo telefone de um futuro contato
    p_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "DISTRIBUIDORA NORTE LTDA",
            "person_type": "PJ",
            "doc_num": "12.345.678/0001-99",
            "ct_mobile_phone": "5599988887777",
            "is_customer": True,
        },
    )
    assert p_resp.status_code == 200
    person_a_id = p_resp.json()["id"]
    assert p_resp.json()["is_contact"] is False

    # 2. Contato nasce via inbound com nome apenas numérico -> permanece desvinculado!
    in_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        headers=headers,
        json={
            "channel": "whatsapp",
            "wa_identity": "5599988887777@s.whatsapp.net",
            "phone": "5599988887777",
            "profile_name": "5599988887777",
            "body": "Olá, quero cotar cimento!",
            "external_id": "IN_LINK_1",
        },
    )
    assert in_resp.status_code == 201
    thread_id = in_resp.json()["thread_id"]

    # Mesmo após bootstrap de Pessoas, não ocorre auto-link silencioso por telefone
    boot_before = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/bootstrap?trashed=false",
        headers=headers,
    )
    assert boot_before.status_code == 200
    assert boot_before.json()["kpis"]["contacts_count"] == 0

    contacts_before = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        headers=headers,
    )
    assert contacts_before.status_code == 200
    c_item = contacts_before.json()[0]
    contact_id = c_item["id"]
    assert c_item["person_id"] is None
    assert c_item["person_name"] is None

    # 3. Vincular explicitamente Contato -> Pessoa A (como o nome era numérico, assume o nome da Pessoa)
    link_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        headers=headers,
        json={"person_id": person_a_id},
    )
    assert link_resp.status_code == 200
    linked_c = link_resp.json()
    assert linked_c["person_id"] == person_a_id
    assert linked_c["person_name"] == "DISTRIBUIDORA NORTE LTDA"
    assert linked_c["name"] == "DISTRIBUIDORA NORTE LTDA"
    assert linked_c["name_source"] == "manual"

    # Thread da Caixa de Entrada expõe `contact_person_name` para a 2ª linha suave no header
    threads_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        headers=headers,
    )
    assert threads_resp.status_code == 200
    t_item = next(t for t in threads_resp.json() if t["id"] == thread_id)
    assert t_item["contact_person_id"] == person_a_id
    assert t_item["contact_person_name"] == "DISTRIBUIDORA NORTE LTDA"

    # Papel `role=contact` (/pes/contatos) lista a Pessoa A e KPI contacts_count == 1
    role_contacts = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?role=contact",
        headers=headers,
    )
    assert role_contacts.status_code == 200
    assert len(role_contacts.json()) == 1
    assert role_contacts.json()[0]["id"] == person_a_id
    assert role_contacts.json()[0]["is_contact"] is True

    # 4. Sincronização bidirecional A -> B: renomear Contato atualiza `profile_name` da Pessoa
    rename_c = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        headers=headers,
        json={"name": "João Compras (Norte)"},
    )
    assert rename_c.status_code == 200
    assert rename_c.json()["name"] == "JOÃO COMPRAS (NORTE)"

    p_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?role=contact",
        headers=headers,
    )
    assert p_check.json()[0]["profile_name"] == "JOÃO COMPRAS (NORTE)"
    assert p_check.json()[0]["name"] == "DISTRIBUIDORA NORTE LTDA"

    # 5. Sincronização bidirecional B -> A: editar `profile_name` em Pessoas reflete em `ConversaContact.name`
    upd_person = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_a_id}",
        headers=headers,
        json={"profile_name": "João Diretor Norte"},
    )
    assert upd_person.status_code == 200
    assert upd_person.json()["profile_name"] == "JOÃO DIRETOR NORTE"

    c_after_person_edit = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        headers=headers,
    )
    assert c_after_person_edit.status_code == 200
    assert c_after_person_edit.json()["name"] == "JOÃO DIRETOR NORTE"
    assert c_after_person_edit.json()["person_name"] == "DISTRIBUIDORA NORTE LTDA"

    # 6. Criar Nova Pessoa rápida (`create_person`) no modal do Contato transfere vínculo 1:1
    quick_create = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        headers=headers,
        json={
            "name": "Maria Compradora",
            "create_person": {
                "name": "MARIA SILVA REPRESENTACOES",
                "person_type": "PF",
                "doc_num": "987.654.321-00",
                "email": "maria@silvarep.com.br",
            },
        },
    )
    assert quick_create.status_code == 200
    qc_data = quick_create.json()
    person_b_id = qc_data["person_id"]
    assert person_b_id is not None and person_b_id != person_a_id
    assert qc_data["person_name"] == "MARIA SILVA REPRESENTACOES"
    assert qc_data["name"] == "MARIA COMPRADORA"

    # Pessoa A perdeu o papel `is_contact`, e apenas Pessoa B aparece em role=contact
    role_contacts_after_qc = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?role=contact",
        headers=headers,
    )
    assert [p["id"] for p in role_contacts_after_qc.json()] == [person_b_id]
    assert role_contacts_after_qc.json()[0]["profile_name"] == "MARIA COMPRADORA"

    # 7. Desvincular (`person_id: None`) limpa ambos os lados
    unlink_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
        headers=headers,
        json={"person_id": None},
    )
    assert unlink_resp.status_code == 200
    assert unlink_resp.json()["person_id"] is None
    assert unlink_resp.json()["person_name"] is None

    role_contacts_empty = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?role=contact",
        headers=headers,
    )
    assert role_contacts_empty.json() == []

    # 8. Envio de imagem sem legenda não injeta o nome do arquivo como body visível (#143)
    tiny_png_b64 = (
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    img_no_caption = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        headers=headers,
        json={
            "message_type": "image",
            "body": "",
            "media_data": tiny_png_b64,
            "media_filename": "foto_sem_legenda.png",
            "media_mime_type": "image/png",
        },
    )
    assert img_no_caption.status_code == 201
    assert img_no_caption.json()["body"] == "[image]"

    doc_no_caption = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        headers=headers,
        json={
            "message_type": "document",
            "body": "",
            "media_data": "data:application/pdf;base64,JVBERi0xLjQK",
            "media_filename": "proposta_comercial.pdf",
            "media_mime_type": "application/pdf",
        },
    )
    assert doc_no_caption.status_code == 201
    assert doc_no_caption.json()["body"] == "proposta_comercial.pdf"


@pytest.mark.asyncio
async def test_conversa_thread_reference_code_and_by_ref_audit_lookup(
    client: AsyncClient,
) -> None:
    """
    Valida a Tarefa #144 + higiene de legenda em grupos (#143):
    1. Toda conversa (inbound ou manual) recebe `code` único por workspace no padrão `CNV-XXXX`.
    2. `GET /conversa/threads/by-ref/{code_or_id}` resolve `CNV-XXXX`, sufixo curto `XXXX` (case-insensitive)
       e `UUID`, expondo `contact_person_code` quando vinculado a uma Pessoa.
    3. Isolamento multi-tenant impede leitura do código `CNV-XXXX` em outro workspace (`404`).
    4. Envio de imagem sem legenda em grupo (`/conversa/groups/{id}/messages`) persiste `[image]` sem vazar nome do arquivo.
    """
    import re

    ws_a, headers_a = await _setup_workspace(client, "cnvref-a")
    ws_b, headers_b = await _setup_workspace(client, "cnvref-b")

    # 1. Criar Pessoa e Contato + Conversa no Workspace A
    p_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/pessoas/items",
        headers=headers_a,
        json={
            "name": "CONSTRUTORA HORIZONTE S.A.",
            "person_type": "PJ",
            "doc_num": "22.333.444/0001-55",
            "is_customer": True,
        },
    )
    assert p_resp.status_code == 200
    person_id = p_resp.json()["id"]
    person_code = p_resp.json()["code"]

    in_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/inbound",
        headers=headers_a,
        json={
            "channel": "whatsapp",
            "wa_identity": "5599977776666@s.whatsapp.net",
            "phone": "5599977776666",
            "profile_name": "Eng. Roberto Horizonte",
            "body": "Precisamos de acompanhamento auditável desta cotação.",
            "external_id": "IN_CNV_REF_1",
        },
    )
    assert in_resp.status_code == 201
    thread_id = in_resp.json()["thread_id"]

    threads_resp = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/threads",
        headers=headers_a,
    )
    assert threads_resp.status_code == 200
    thread_item = threads_resp.json()[0]
    thread_code = thread_item["code"]
    contact_id = thread_item["contact_id"]
    assert re.match(r"^CNV-[0-9A-F]{4,}$", thread_code)

    # Vincular Contato -> Pessoa para validar `contact_person_code` na página isolada
    link_resp = await client.patch(
        f"/api/v1/workspaces/{ws_a}/conversa/contacts/{contact_id}",
        headers=headers_a,
        json={"person_id": person_id},
    )
    assert link_resp.status_code == 200

    # 2. Resolução por código completo (`CNV-XXXX`), por sufixo curto minúsculo (`xxxx`) e por `UUID`
    by_code = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/threads/by-ref/{thread_code}",
        headers=headers_a,
    )
    assert by_code.status_code == 200
    audit_data = by_code.json()
    assert audit_data["id"] == thread_id
    assert audit_data["code"] == thread_code
    assert audit_data["contact_person_id"] == person_id
    assert audit_data["contact_person_name"] == "CONSTRUTORA HORIZONTE S.A."
    assert audit_data["contact_person_code"] == person_code
    assert audit_data["messages_count"] == 1

    bare_hex = thread_code.replace("CNV-", "").lower()
    by_bare = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/threads/by-ref/{bare_hex}",
        headers=headers_a,
    )
    assert by_bare.status_code == 200
    assert by_bare.json()["id"] == thread_id

    by_uuid = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/threads/by-ref/{thread_id}",
        headers=headers_a,
    )
    assert by_uuid.status_code == 200
    assert by_uuid.json()["code"] == thread_code

    # 3. Código inexistente e isolamento entre Workspaces retornam 404
    not_found = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/threads/by-ref/CNV-ZZZZ",
        headers=headers_a,
    )
    assert not_found.status_code == 404

    cross_tenant = await client.get(
        f"/api/v1/workspaces/{ws_b}/conversa/threads/by-ref/{thread_code}",
        headers=headers_b,
    )
    assert cross_tenant.status_code == 404

    # 4. Grupo: envio de imagem sem legenda grava `[image]` sem imprimir o filename como legenda (#143)
    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/groups",
        headers=headers_a,
        json={
            "group_jid": "120363999888@g.us",
            "instance_name": "principal",
            "subject": "Obra Horizonte",
            "participant_count": 8,
            "is_monitored": True,
        },
    )
    assert grp_resp.status_code == 201
    grp_id = grp_resp.json()["id"]

    tiny_png_b64 = (
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    grp_img = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/groups/{grp_id}/messages",
        headers=headers_a,
        json={
            "sender_name": "Operador",
            "direction": "outbound",
            "message_type": "image",
            "body": "",
            "media_data": tiny_png_b64,
            "media_filename": "print_obra.png",
        },
    )
    assert grp_img.status_code == 201
    assert grp_img.json()["body"] == "[image]"


@pytest.mark.asyncio
async def test_encerrar_conversa_marca_todas_mensagens_e_threads_do_contato_como_lidas_sem_whatsapp_mark_read(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Valida Tarefa #146:
    - Ao encerrar uma conversa (`PATCH .../threads/{id}` com `status="resolved"`),
      todas as threads do contato no workspace recebem `unread_count == 0`.
    - Todas as mensagens `inbound` desse contato em `conversa_thread_messages` e
      `whatsapp_messages` são marcadas internamente com `status="read"`.
    - Nenhuma chamada externa `/api/sessions/.../read` é enviada ao whatsapp-gateway.
    - Outro contato distinto do mesmo workspace permanece intocado (`unread_count > 0` e `status="delivered"`).
    """
    from sqlalchemy import select

    import src.core.database as core_db
    from src.slices.conversa.models import ConversaThread, ConversaThreadMessage

    workspace_id, headers = await _setup_workspace(client, "close-read")

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Instancia Leitura", "phone_number": "559985383744"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    instance_id = inst_resp.json()["id"]

    # Mensagens inbound de dois contatos distintos via webhook do WhatsApp
    for ext_id, phone, name, body in (
        ("EXT_CLOSE_A1", "5599911112222", "Contato Alfa", "Primeira msg do Alfa"),
        ("EXT_CLOSE_A2", "5599911112222", "Contato Alfa", "Segunda msg do Alfa"),
        ("EXT_CLOSE_B1", "5599933334444", "Contato Beta", "Msg do Beta nao pode ser lida"),
    ):
        wh_resp = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.message.received",
                "payload": {
                    "instance_id": instance_id,
                    "message_id": ext_id,
                    "from_phone": phone,
                    "contact_name": name,
                    "is_from_me": False,
                    "content": body,
                },
            },
        )
        assert wh_resp.status_code == 200

    threads_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads?status=open",
        headers=headers,
    )
    assert threads_resp.status_code == 200
    all_threads = threads_resp.json()
    alfa_thread = next(t for t in all_threads if t["contact_name"] == "Contato Alfa")
    beta_thread = next(t for t in all_threads if t["contact_name"] == "Contato Beta")
    assert alfa_thread["unread_count"] == 2
    assert beta_thread["unread_count"] == 1

    # Cria uma segunda thread em aberto do mesmo Contato Alfa com unread_count > 0 e msg delivered
    async with core_db.AsyncSessionLocal() as db:
        extra_thread = ConversaThread(
            workspace_id=uuid.UUID(workspace_id),
            contact_id=uuid.UUID(alfa_thread["contact_id"]),
            channel="whatsapp",
            status="open",
            unread_count=3,
        )
        db.add(extra_thread)
        await db.flush()
        db.add(
            ConversaThreadMessage(
                workspace_id=uuid.UUID(workspace_id),
                thread_id=extra_thread.id,
                direction="inbound",
                sender_type="contact",
                sender_name="Contato Alfa",
                message_type="text",
                body="Mensagem antiga em outra sessao do Alfa",
                status="delivered",
            )
        )
        await db.commit()
        extra_thread_id = str(extra_thread.id)

    # Garante que nenhuma requisicao HTTP saia para o gateway /read ao encerrar
    gateway_calls: list[str] = []

    async def _forbid_gateway_read(self: Any, url: str, *args: Any, **kwargs: Any) -> Any:
        gateway_calls.append(str(url))
        raise AssertionError(f"Nao deveria chamar HTTP externo ao encerrar: {url}")

    import httpx

    monkeypatch.setattr(httpx.AsyncClient, "post", _forbid_gateway_read)

    # Operador clica em "Encerrar" na thread principal do Contato Alfa
    close_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{alfa_thread['id']}",
        json={"status": "resolved", "mark_as_read": True},
        headers=headers,
    )
    assert close_resp.status_code == 200
    assert close_resp.json()["unread_count"] == 0
    assert gateway_calls == []

    # Todas as threads do Contato Alfa ficam com unread_count == 0 e msgs "read"
    hist_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{alfa_thread['contact_id']}/threads",
        headers=headers,
    )
    assert hist_resp.status_code == 200
    assert all(item["unread_count"] == 0 for item in hist_resp.json())

    for tid in (alfa_thread["id"], extra_thread_id):
        t_msgs = await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/threads/{tid}/messages",
            headers=headers,
        )
        assert t_msgs.status_code == 200
        inbound_msgs = [m for m in t_msgs.json() if m["direction"] == "inbound"]
        assert len(inbound_msgs) >= 1
        assert all(m["status"] == "read" for m in inbound_msgs)

    # Tambem verifica whatsapp_messages para Alfa ("read") vs Beta ("delivered")
    from src.slices.whatsapp.models import WhatsAppMessage

    async with core_db.AsyncSessionLocal() as db:
        wa_rows = (
            await db.execute(
                select(WhatsAppMessage).where(
                    WhatsAppMessage.workspace_id == uuid.UUID(workspace_id)
                )
            )
        ).scalars().all()
        by_ext = {m.external_id: m.status for m in wa_rows}
        assert by_ext["EXT_CLOSE_A1"] == "read"
        assert by_ext["EXT_CLOSE_A2"] == "read"
        assert by_ext["EXT_CLOSE_B1"] == "delivered"

        # Beta tambem continua nao lido em conversa_threads e conversa_thread_messages
        beta_row = await db.get(ConversaThread, uuid.UUID(beta_thread["id"]))
        assert beta_row is not None and beta_row.unread_count == 1
        beta_msgs = (
            await db.execute(
                select(ConversaThreadMessage).where(
                    ConversaThreadMessage.thread_id == uuid.UUID(beta_thread["id"])
                )
            )
        ).scalars().all()
        assert all(m.status == "delivered" for m in beta_msgs)


@pytest.mark.asyncio
async def test_lightbox_legenda_metadados_sincronizam_stored_file_e_api_wa_para_rdo(
    client: AsyncClient,
) -> None:
    """
    Valida Tarefa #148:
    - Edição de legenda e `metadata_json` via `PATCH .../conversa/threads/{tid}/messages/{mid}`
      e `PATCH .../conversa/groups/{gid}/messages/{mid}` atualiza:
      1) `ConversaThreadMessage.body` / `ConversaWhatsAppGroupMessage.body`;
      2) `StoredFile.description`, `StoredFile.metadata_json` e `StorageFileModuleLink.caption`;
      3) `WhatsAppMessage.caption`, `WhatsAppMessage.content` e `WhatsAppMessage.updated_at`;
    - `GET /api/wa/data/messages?since=...` retorna registros atualizados recentemente com
      `caption` canônica resolvida (inclusive quando originalmente estava apenas em `content`);
    - `GET /api/wa/data/media` expõe `caption`, `description` e `metadata` no topo de `ARQ-XXXX`.
    """
    import base64
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select, update

    import src.core.database as core_db
    from src.slices.conversa.models import ConversaWhatsAppGroupMessage
    from src.slices.whatsapp.models import WhatsAppMessage

    workspace_id, headers = await _setup_workspace(client, "lightbox-cap")

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Instancia Obra", "phone_number": "559985383744"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst_data = inst_resp.json()
    instance_id = inst_data["id"]

    # Criar API Key de Workspace (`sf_live_...`) com escopo de leitura/escrita WhatsApp para `/api/wa/*`
    ak_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/api-keys",
        json={"name": "RDO Sync Key", "scopes": ["whatsapp:read", "whatsapp:write"]},
        headers=headers,
    )
    assert ak_resp.status_code == 201
    hub_headers = {"Authorization": f"Bearer {ak_resp.json()['raw_key']}"}

    # 1. Mensagem 1:1 com foto enviada pelo Chat (/crm/inbox)
    tiny_png_b64 = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    in_c = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5599944445555",
            "phone": "5599944445555",
            "profile_name": "Tecnico Obra",
            "body": "Foto caixa inicial",
            "external_id": "IN_PIC_SETUP",
        },
        headers=headers,
    )
    assert in_c.status_code == 201
    thread_id = in_c.json()["thread_id"]

    sent_img = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "image",
            "body": "Legenda Original",
            "media_data": tiny_png_b64,
            "media_filename": "cto_inicial.png",
        },
        headers=headers,
    )
    assert sent_img.status_code == 201
    thread_msg_id = sent_img.json()["id"]
    thread_arq_code = sent_img.json()["stored_file_code"]
    assert thread_arq_code

    # Editar legenda + metadata_json na conversa 1:1 via endpoint do Lightbox
    patch_thread_msg = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages/{thread_msg_id}",
        json={
            "caption": "CTO-01 · Lote B2B Ajustado",
            "metadata_json": {"caixa": "CTO-01", "fusoes": "12"},
        },
        headers=headers,
    )
    assert patch_thread_msg.status_code == 200
    assert patch_thread_msg.json()["body"] == "CTO-01 · Lote B2B Ajustado"
    assert patch_thread_msg.json()["metadata_json"] == {"caixa": "CTO-01", "fusoes": "12"}

    # Confirmar exposição em `/api/wa/data/media` (topo do descritor ARQ-XXXX)
    media_cat = await client.get(
        f"/api/wa/data/media?search={thread_arq_code}",
        headers=hub_headers,
    )
    assert media_cat.status_code == 200
    arq_item = next(it for it in media_cat.json()["items"] if it["stored_file_code"] == thread_arq_code)
    assert arq_item["caption"] == "CTO-01 · Lote B2B Ajustado"
    assert arq_item["description"] == "CTO-01 · Lote B2B Ajustado"
    assert arq_item["metadata"] == {"caixa": "CTO-01", "fusoes": "12"}

    # 2. Mensagem de grupo via webhook `/api/v1/whatsapp/webhook` (simulando foto antiga vinda sem caption ou editada depois)
    raw_png_bytes = base64.b64decode(tiny_png_b64.split(",", 1)[1])
    wh_in = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": instance_id,
                "message_id": "WA_GRP_IMG_LEG_1",
                "group_jid": "120363888777@g.us",
                "group_name": "DOM ELISEU RDO",
                "participant_count": 12,
                "sender_jid": "5599966667777@s.whatsapp.net",
                "sender_phone": "5599966667777",
                "sender_name": "Ederson Campo",
                "is_from_me": False,
                "media_type": "image",
                "content": "POP01-FH01-LEGACY-CONTENT",
                "media_data": base64.b64encode(raw_png_bytes).decode("ascii"),
                "media_mimetype": "image/png",
                "media_filename": "poste.png",
            },
        },
    )
    assert wh_in.status_code == 200

    # Antes de editar no Lightbox, `/api/wa/data/messages` já resolve caption mesmo se `WhatsAppMessage.caption` estiver vazio
    async with core_db.AsyncSessionLocal() as db:
        old_ts = datetime.now(UTC) - timedelta(days=2)
        await db.execute(
            update(WhatsAppMessage)
            .where(WhatsAppMessage.external_id == "WA_GRP_IMG_LEG_1")
            .values(
                caption=None,
                content="POP01-FH01-LEGACY-CONTENT",
                created_at=old_ts,
                updated_at=old_ts,
            )
        )
        await db.commit()

    since_recent = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    wa_legacy = await client.get(
        "/api/wa/data/messages?chat_jid=120363888777@g.us",
        headers=hub_headers,
    )
    assert wa_legacy.status_code == 200
    assert wa_legacy.json()["items"][0]["caption"] == "POP01-FH01-LEGACY-CONTENT"

    # Antes da edição no Lightbox, `?since=<5min atrás>` não retorna a foto antiga de 2 dias atrás
    wa_since_before = await client.get(
        "/api/wa/data/messages",
        params={"chat_jid": "120363888777@g.us", "since": since_recent},
        headers=hub_headers,
    )
    assert wa_since_before.status_code == 200
    assert wa_since_before.json()["total"] == 0

    # Agora o operador edita a legenda dessa foto do grupo na sidebar do Lightbox!
    groups_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        headers=headers,
    )
    group_id = next(g["id"] for g in groups_resp.json() if g["group_jid"] == "120363888777@g.us")
    async with core_db.AsyncSessionLocal() as db:
        g_msg = (
            await db.execute(
                select(ConversaWhatsAppGroupMessage).where(
                    ConversaWhatsAppGroupMessage.group_id == uuid.UUID(group_id)
                )
            )
        ).scalar_one()
        group_msg_id = str(g_msg.id)

    patch_grp_msg = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages/{group_msg_id}",
        json={
            "caption": "POP01-FH01-P50-L5.1-R02-C09",
            "metadata_json": {"trecho": "R02-C09"},
        },
        headers=headers,
    )
    assert patch_grp_msg.status_code == 200
    assert patch_grp_msg.json()["body"] == "POP01-FH01-P50-L5.1-R02-C09"
    assert patch_grp_msg.json()["metadata_json"] == {"trecho": "R02-C09"}

    # Com a edição, `/api/wa/data/messages?since=<5min atrás>` PASSA A RETORNAR a foto com a nova legenda!
    wa_since_after = await client.get(
        "/api/wa/data/messages",
        params={"chat_jid": "120363888777@g.us", "since": since_recent},
        headers=hub_headers,
    )
    assert wa_since_after.status_code == 200
    assert wa_since_after.json()["total"] == 1
    assert wa_since_after.json()["items"][0]["caption"] == "POP01-FH01-P50-L5.1-R02-C09"
    assert wa_since_after.json()["items"][0]["content"] == "POP01-FH01-P50-L5.1-R02-C09"
    assert wa_since_after.json()["items"][0]["updated_at"] is not None


@pytest.mark.asyncio
async def test_grupo_encerrar_arquiva_limpa_leitura_e_reabre_em_nova_interacao(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida Tarefa #150:
    1. Encerrar grupo (`is_monitored=False`) arquiva no CRM (`monitored_only=true` omite),
       zera `unread_count`, marca `WhatsAppMessage` inbound do grupo como `"read"` e limpa
       o balão verde no celular (`POST /api/sessions/{id}/read` com `mark_chat_read=True` e `sender_jid`).
    2. Em modo `never_on_phone`, Encerrar limpa internamente sem chamar `/read` no gateway.
    3. `whatsapp.history.sync` antigo NÃO reabre grupo arquivado.
    4. Nova mensagem em tempo real (`whatsapp.group_message.received` de participante ou `is_from_me=True`
       do celular, ou envio outbound via `/conversa/groups/{id}/messages`) reabre automaticamente o grupo.
    5. Receipt `read-self` no aparelho para grupo zera `unread_count` no CRM.
    """
    import httpx
    from sqlalchemy import select

    import src.core.database as core_db
    from src.slices.whatsapp.models import WhatsAppMessage

    gw_calls: list[tuple[str, str, dict[str, Any]]] = []
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        body: dict[str, Any] = {}
        if request.content:
            import json as _json

            try:
                body = _json.loads(request.content.decode("utf-8"))
            except Exception:
                body = {}
        gw_calls.append((request.method, url_str, body))
        if url_str.endswith("/messages"):
            return httpx.Response(200, json={"ok": True, "message_id": "WA_GW_GRP_OUT_1"})
        return httpx.Response(200, json={"ok": True, "app_state_synced": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", _PatchedClient)

    workspace_id, headers = await _setup_workspace(client, "grp-close")

    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Conexao Grupos", "phone_number": "5594911112222"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst_id = inst_resp.json()["id"]

    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5594911112222",
                "jid": "5594911112222:2@s.whatsapp.net",
            },
        },
    )

    group_jid = "120363998877@g.us"

    # 1. Mensagem inbound em tempo real cria grupo aberto com unread_count = 1
    wh1 = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "GRP_MSG_IN_1",
                "group_jid": group_jid,
                "group_name": "Obra Dom Eliseu",
                "participant_count": 15,
                "sender_jid": "5594977776666@s.whatsapp.net",
                "sender_phone": "5594977776666",
                "sender_name": "Engenheiro",
                "is_from_me": False,
                "media_type": "text",
                "content": "Pendente verificação no grupo",
            },
        },
    )
    assert wh1.status_code == 200

    groups_open = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups?monitored_only=true",
            headers=headers,
        )
    ).json()
    assert len(groups_open) == 1
    group_id = groups_open[0]["id"]
    assert groups_open[0]["is_monitored"] is True
    assert groups_open[0]["unread_count"] == 1

    # 2. Encerrar grupo -> arquiva no CRM, zera unread, marca WhatsAppMessage read e chama /read no gateway
    gw_calls.clear()
    close_resp = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}",
        json={"is_monitored": False, "mark_as_read": True},
        headers=headers,
    )
    assert close_resp.status_code == 200
    assert close_resp.json()["is_monitored"] is False
    assert close_resp.json()["unread_count"] == 0

    read_hits = [b for _, u, b in gw_calls if f"/api/sessions/{inst_id}/read" in u]
    assert len(read_hits) == 1
    assert read_hits[0]["to"] == group_jid
    assert read_hits[0]["mark_chat_read"] is True
    assert read_hits[0]["sender_jid"] == "5594977776666@s.whatsapp.net"
    assert "GRP_MSG_IN_1" in read_hits[0]["message_ids"]

    async with core_db.AsyncSessionLocal() as db:
        wa_row = (
            await db.execute(
                select(WhatsAppMessage).where(WhatsAppMessage.external_id == "GRP_MSG_IN_1")
            )
        ).scalar_one()
        assert wa_row.status == "read"

    # Lista ativa (monitored_only=true) não mostra mais o grupo encerrado
    assert (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups?monitored_only=true",
            headers=headers,
        )
    ).json() == []

    # 3. HistorySync antigo NÃO deve reabrir o grupo arquivado nem incrementar unread
    hist_wh = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": inst_id,
                "conversations": [],
                "groups": [
                    {
                        "group_jid": group_jid,
                        "subject": "Obra Dom Eliseu",
                        "participant_count": 15,
                        "messages": [
                            {
                                "message_id": "GRP_HIST_OLD_1",
                                "content": "Mensagem antiga de ontem",
                                "media_type": "text",
                                "is_from_me": False,
                                "sender_jid": "5594977776666@s.whatsapp.net",
                                "sender_phone": "5594977776666",
                                "sender_name": "Engenheiro",
                                "timestamp": "2026-10-01T10:00:00Z",
                            }
                        ],
                    }
                ],
            },
        },
    )
    assert hist_wh.status_code == 200

    groups_all_after_hist = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups",
            headers=headers,
        )
    ).json()
    assert groups_all_after_hist[0]["is_monitored"] is False
    assert groups_all_after_hist[0]["unread_count"] == 0

    # 4. Nova mensagem inbound de participante reabre automaticamente o grupo e incrementa unread
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "GRP_MSG_IN_2",
                "group_jid": group_jid,
                "group_name": "Obra Dom Eliseu",
                "sender_jid": "5594977776666@s.whatsapp.net",
                "sender_phone": "5594977776666",
                "sender_name": "Engenheiro",
                "is_from_me": False,
                "media_type": "text",
                "content": "Nova demanda hoje",
            },
        },
    )
    reopened_by_peer = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups?monitored_only=true",
            headers=headers,
        )
    ).json()
    assert len(reopened_by_peer) == 1
    assert reopened_by_peer[0]["unread_count"] == 1

    # 5. Receipt read-self do aparelho zera unread_count do grupo
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": group_jid,
                "phone": "120363998877",
                "is_group": True,
                "message_ids": ["GRP_MSG_IN_2"],
                "status": "read",
                "receipt_type": "read-self",
            },
        },
    )
    after_self_grp = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups",
            headers=headers,
        )
    ).json()
    assert after_self_grp[0]["unread_count"] == 0

    # 6. Em modo never_on_phone, encerrar NÃO chama /read no gateway, mas arquiva no CRM
    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances/{inst_id}",
        json={"settings": {"read_receipt_mode": "never_on_phone"}},
        headers=headers,
    )
    gw_calls.clear()
    close_never = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}",
        json={"is_monitored": False, "mark_as_read": True},
        headers=headers,
    )
    assert close_never.status_code == 200
    assert close_never.json()["is_monitored"] is False
    assert not any(f"/api/sessions/{inst_id}/read" in u for _, u, _ in gw_calls)

    # 7. Nova mensagem da própria equipe pelo celular (`is_from_me=True`) REABRE o grupo automaticamente!
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "GRP_MSG_ME_PHONE_1",
                "group_jid": group_jid,
                "group_name": "Obra Dom Eliseu",
                "sender_jid": "5594911112222@s.whatsapp.net",
                "sender_phone": "5594911112222",
                "sender_name": "Equipe Celular",
                "is_from_me": True,
                "media_type": "text",
                "content": "Respondido direto pelo aparelho",
            },
        },
    )
    after_phone_me = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups?monitored_only=true",
            headers=headers,
        )
    ).json()
    assert len(after_phone_me) == 1
    assert after_phone_me[0]["unread_count"] == 0

    # 8. Arquivar novamente e enviar mensagem outbound via /conversa/groups/{id}/messages -> também REABRE
    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}",
        json={"is_monitored": False, "mark_as_read": True},
        headers=headers,
    )
    out_grp_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={
            "sender_name": "Operador CRM",
            "body": "Retomando atendimento do grupo pelo CRM",
            "direction": "outbound",
            "message_type": "text",
        },
        headers=headers,
    )
    assert out_grp_resp.status_code == 201
    after_crm_out = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups?monitored_only=true",
            headers=headers,
        )
    ).json()
    assert len(after_crm_out) == 1
    assert after_crm_out[0]["is_monitored"] is True
    assert after_crm_out[0]["unread_count"] == 0

    # 9. Envio no grupo SEM sender_name explícito resolve o nome do usuário logado e aceita PTT/media_mime_type (#151)
    auto_sender_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={
            "body": "[audio]",
            "message_type": "audio",
            "media_mime_type": "audio/ogg; codecs=opus",
            "media_filename": "nota-de-voz.ogg",
            "media_data": "data:audio/ogg;base64,T2dnUwACAAAAAAAAAAA=",
            "is_voice_note": True,
        },
        headers=headers,
    )
    assert auto_sender_resp.status_code == 201
    assert auto_sender_resp.json()["sender_name"] == "Conversa Tester"
    assert auto_sender_resp.json()["direction"] == "outbound"
    assert auto_sender_resp.json()["message_type"] == "audio"


@pytest.mark.asyncio
async def test_conversa_attachment_filename_vs_caption_separation(client: AsyncClient) -> None:
    """Separa estritamente nome real do arquivo (`media_filename`) e legenda (`caption`) em Inbox e Grupos."""
    workspace_id, headers = await _setup_workspace(client, "attachsep")

    # 1. Contato + Conversa 1:1
    c_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={"channel": "whatsapp", "wa_identity": "5594911110000", "name": "Eng. Marcos"},
        headers=headers,
    )
    assert c_resp.status_code == 201
    contact_id = c_resp.json()["id"]

    th_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        json={"contact_id": contact_id, "channel": "whatsapp"},
        headers=headers,
    )
    assert th_resp.status_code == 201
    thread_id = th_resp.json()["id"]

    # Envia documento PDF COM legenda -> legenda NÃO vira nome do arquivo!
    pdf_b64 = base64.b64encode(b"%PDF-1.4\n%fake-orcamento\n").decode("ascii")
    doc_with_cap = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "document",
            "body": "Segue orçamento assinado",
            "media_filename": "orcamento_obra.pdf",
            "media_mime_type": "application/pdf",
            "media_data": f"data:application/pdf;base64,{pdf_b64}",
        },
        headers=headers,
    )
    assert doc_with_cap.status_code == 201
    d1 = doc_with_cap.json()
    assert d1["media_filename"] == "orcamento_obra.pdf"
    assert d1["caption"] == "Segue orçamento assinado"
    assert d1["stored_file_id"] is not None

    # Listagem preserva media_filename e caption separados
    listed = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
            headers=headers,
        )
    ).json()
    assert listed[0]["media_filename"] == "orcamento_obra.pdf"
    assert listed[0]["caption"] == "Segue orçamento assinado"

    # Envia lote de 2 imagens com album_id compartilhado e mesma legenda
    for idx in (1, 2):
        img_b64 = base64.b64encode(f"PNG_OUT_{idx}_".encode() + b"A" * 64).decode("ascii")
        img_res = await client.post(
            f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
            json={
                "message_type": "image",
                "body": "Fachada Norte",
                "media_filename": f"fachada_{idx}.png",
                "media_mime_type": "image/png",
                "media_data": f"data:image/png;base64,{img_b64}",
                "album_id": "alb_out_1",
            },
            headers=headers,
        )
        assert img_res.status_code == 201
        assert img_res.json()["album_id"] == "alb_out_1"
        assert img_res.json()["caption"] == "Fachada Norte"
        assert img_res.json()["media_filename"] == f"fachada_{idx}.png"

    # Limpar legenda do documento preservando nome real orcamento_obra.pdf
    cleared = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages/{d1['id']}",
        json={"caption": ""},
        headers=headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["media_filename"] == "orcamento_obra.pdf"
    assert cleared.json()["caption"] is None

    # 2. Grupo: documento SEM legenda NÃO inventa legenda a partir do filename
    grp_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        json={
            "group_jid": "120363099887766@g.us",
            "instance_name": "Principal",
            "subject": "Obra Industrial",
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    xlsx_b64 = base64.b64encode(b"PK\x03\x04fake-xlsx-content").decode("ascii")
    grp_doc = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={
            "message_type": "document",
            "body": "",
            "media_filename": "cronograma.xlsx",
            "media_mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "media_data": f"data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,{xlsx_b64}",
        },
        headers=headers,
    )
    assert grp_doc.status_code == 201
    gd = grp_doc.json()
    assert gd["media_filename"] == "cronograma.xlsx"
    assert gd["caption"] is None


@pytest.mark.asyncio
async def test_whatsapp_album_caption_inheritance_and_doc_separation(
    client: AsyncClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida herança bidirecional de legenda entre fotos do álbum (Inbox, Grupos e API /wa/data/messages para RDO), sem absorver textos avulsos."""
    from src.core import database as core_db
    from src.slices.whatsapp.service import ensure_instance_api_key

    workspace_id, headers = await _setup_workspace(client, "waalbum")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={"name": "Obra Conexão"},
        headers=headers,
    )
    assert inst_resp.status_code == 201
    inst_id = inst_resp.json()["id"]

    async with core_db.AsyncSessionLocal() as db:
        from sqlalchemy import select

        from src.slices.whatsapp.models import WhatsAppInstance

        inst_obj = (
            await db.execute(select(WhatsAppInstance).where(WhatsAppInstance.id == uuid.UUID(inst_id)))
        ).scalar_one()
        hub_api_key = await ensure_instance_api_key(db, inst_obj)
        await db.commit()

    hub_headers = {"apikey": hub_api_key}
    media_root = tmp_path / "wa-media"
    inst_media_dir = media_root / inst_id
    inst_media_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "src.slices.whatsapp.media_storage_bridge.get_candidate_whatsapp_media_roots",
        lambda: [media_root],
    )

    # Prepara arquivos binários únicos no diretório do gateway
    (inst_media_dir / "medicao_04.pdf").write_bytes(b"%PDF-1.4\nmedicao-04\n")
    (inst_media_dir / "dm_img1.jpg").write_bytes(b"\xff\xd8\xff\xe0DM_IMG_1_" + b"X" * 80)
    (inst_media_dir / "dm_img2.jpg").write_bytes(b"\xff\xd8\xff\xe0DM_IMG_2_" + b"Y" * 80)
    (inst_media_dir / "dm_img3.jpg").write_bytes(b"\xff\xd8\xff\xe0DM_IMG_3_" + b"Z" * 80)
    (inst_media_dir / "dm_loose.jpg").write_bytes(b"\xff\xd8\xff\xe0DM_LOOSE_" + b"L" * 80)
    (inst_media_dir / "grp_img1.jpg").write_bytes(b"\xff\xd8\xff\xe0GRP_IMG_1_" + b"G" * 80)
    (inst_media_dir / "grp_img2.jpg").write_bytes(b"\xff\xd8\xff\xe0GRP_IMG_2_" + b"H" * 80)

    # 1. Documento recebido pelo WhatsApp SEM legenda: caption NÃO confunde com medicao_04.pdf
    wh_doc = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "WA_DOC_NOCAP_1",
                "from_phone": "5594933334444",
                "contact_name": "Cliente Obra",
                "is_from_me": False,
                "media_type": "document",
                "content": "medicao_04.pdf",
                "caption": "",
                "media_filename": "medicao_04.pdf",
                "media_mimetype": "application/pdf",
                "media_url": f"http://localhost:8085/media/{inst_id}/medicao_04.pdf",
            },
        },
    )
    assert wh_doc.status_code == 200

    # 2. Álbum 1:1 com 3 fotos (`album_id=ALB_DM_1`) onde só a 1ª veio com legenda
    album_dm_specs = [
        ("WA_ALB_DM_1", "dm_img1.jpg", "Terraplenagem bloco A"),
        ("WA_ALB_DM_2", "dm_img2.jpg", ""),
        ("WA_ALB_DM_3", "dm_img3.jpg", ""),
    ]
    for mid, fname, cap_txt in album_dm_specs:
        r = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.message.received",
                "payload": {
                    "instance_id": inst_id,
                    "message_id": mid,
                    "from_phone": "5594933334444",
                    "contact_name": "Cliente Obra",
                    "is_from_me": False,
                    "media_type": "image",
                    "content": cap_txt,
                    "caption": cap_txt,
                    "album_id": "ALB_DM_1",
                    "media_filename": fname,
                    "media_mimetype": "image/jpeg",
                    "media_url": f"http://localhost:8085/media/{inst_id}/{fname}",
                },
            },
        )
        assert r.status_code == 200

    # 3. Foto avulsa sem legenda seguida de texto avulso NÃO absorve texto como legenda
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "WA_LOOSE_IMG_1",
                "from_phone": "5594933334444",
                "contact_name": "Cliente Obra",
                "is_from_me": False,
                "media_type": "image",
                "content": "",
                "caption": "",
                "media_filename": "dm_loose.jpg",
                "media_mimetype": "image/jpeg",
                "media_url": f"http://localhost:8085/media/{inst_id}/dm_loose.jpg",
            },
        },
    )
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "WA_LOOSE_TXT_1",
                "from_phone": "5594933334444",
                "contact_name": "Cliente Obra",
                "is_from_me": False,
                "media_type": "text",
                "content": "Boa tarde, mensagem avulsa!",
            },
        },
    )

    threads = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/threads", headers=headers)
    ).json()
    dm_thread_id = threads[0]["id"]
    dm_msgs = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/threads/{dm_thread_id}/messages",
            headers=headers,
        )
    ).json()
    by_ext_dm = {m["external_id"]: m for m in dm_msgs}

    assert by_ext_dm["WA_DOC_NOCAP_1"]["media_filename"] == "medicao_04.pdf"
    assert by_ext_dm["WA_DOC_NOCAP_1"]["caption"] is None

    for mid in ("WA_ALB_DM_1", "WA_ALB_DM_2", "WA_ALB_DM_3"):
        assert by_ext_dm[mid]["album_id"] == "ALB_DM_1"
        assert by_ext_dm[mid]["caption"] == "Terraplenagem bloco A"

    assert by_ext_dm["WA_LOOSE_IMG_1"]["caption"] is None

    # API consumida pelo RDO (/api/wa/data/messages) reflete exatamente o mesmo contrato!
    rdo_msgs = (
        await client.get(
            "/api/wa/data/messages?phone=5594933334444&limit=20",
            headers=hub_headers,
        )
    ).json()["items"]
    by_ext_rdo = {m["external_id"]: m for m in rdo_msgs}
    assert by_ext_rdo["WA_DOC_NOCAP_1"]["media_filename"] == "medicao_04.pdf"
    assert by_ext_rdo["WA_DOC_NOCAP_1"]["caption"] is None
    for mid in ("WA_ALB_DM_1", "WA_ALB_DM_2", "WA_ALB_DM_3"):
        assert by_ext_rdo[mid]["caption"] == "Terraplenagem bloco A"
    assert by_ext_rdo["WA_LOOSE_IMG_1"]["caption"] is None

    # 4. Álbum em grupo chegando fora de ordem (foto sem legenda primeiro, foto com legenda depois)
    grp_jid = "120363044556677@g.us"
    for gmid, gfname, gcap in (
        ("WA_ALB_GRP_1", "grp_img1.jpg", ""),
        ("WA_ALB_GRP_2", "grp_img2.jpg", "Laudo fundação"),
    ):
        rg = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.group_message.received",
                "payload": {
                    "instance_id": inst_id,
                    "message_id": gmid,
                    "group_jid": grp_jid,
                    "group_name": "Obra Alfa",
                    "sender_jid": "5594955556666@s.whatsapp.net",
                    "sender_phone": "5594955556666",
                    "sender_name": "Engenheiro Campo",
                    "is_from_me": False,
                    "media_type": "image",
                    "content": gcap,
                    "caption": gcap,
                    "album_id": "ALB_GRP_1",
                    "media_filename": gfname,
                    "media_mimetype": "image/jpeg",
                    "media_url": f"http://localhost:8085/media/{inst_id}/{gfname}",
                },
            },
        )
        assert rg.status_code == 200

    groups_list = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/groups", headers=headers)
    ).json()
    grp_id = groups_list[0]["id"]
    grp_msgs = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups/{grp_id}/messages",
            headers=headers,
        )
    ).json()
    by_ext_grp = {m["external_id"]: m for m in grp_msgs}
    assert by_ext_grp["WA_ALB_GRP_1"]["caption"] == "Laudo fundação"
    assert by_ext_grp["WA_ALB_GRP_2"]["caption"] == "Laudo fundação"
    assert by_ext_grp["WA_ALB_GRP_1"]["album_id"] == "ALB_GRP_1"
    assert by_ext_grp["WA_ALB_GRP_2"]["album_id"] == "ALB_GRP_1"

    # Editar legenda individualmente da foto #2 via Lightbox não sobrescreve a legenda da foto #1
    patch_p2 = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{grp_id}/messages/{by_ext_grp['WA_ALB_GRP_2']['id']}",
        json={"caption": "Detalhe pilar P4"},
        headers=headers,
    )
    assert patch_p2.status_code == 200
    assert patch_p2.json()["caption"] == "Detalhe pilar P4"

    grp_msgs_after = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups/{grp_id}/messages",
            headers=headers,
        )
    ).json()
    by_ext_grp_after = {m["external_id"]: m for m in grp_msgs_after}
    assert by_ext_grp_after["WA_ALB_GRP_1"]["caption"] == "Laudo fundação"
    assert by_ext_grp_after["WA_ALB_GRP_2"]["caption"] == "Detalhe pilar P4"


@pytest.mark.asyncio
async def test_grupo_participantes_e_mencoes_protocolares_arroba(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida Tarefa #159:
    1. GET /conversa/groups/{id}/participants consulta o Gateway ao vivo, enriquece com Contato/Pessoa,
       marca is_me com can_mention=False e preserva ex-remetentes históricos para resolução na timeline.
    2. POST /conversa/groups/{id}/messages repassa `mentioned_jids` protocolares ao Gateway.
    3. Fallback automático para remetentes históricos quando o Gateway está offline.
    """
    import httpx

    gw_calls: list[tuple[str, str, dict[str, Any] | None]] = []
    gateway_online = True
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        body_json = (
            json.loads(request.content.decode("utf-8"))
            if request.content
            else None
        )
        gw_calls.append((request.method, url_str, body_json))
        if not gateway_online:
            return httpx.Response(503, json={"error": "offline"})
        if request.method == "GET" and "/groups/" in url_str:
            return httpx.Response(
                200,
                json={
                    "jid": "120363999111222@g.us",
                    "subject": "Equipe Campo",
                    "participant_count": 3,
                    "participants": [
                        {
                            "jid": "5531900000001@s.whatsapp.net",
                            "lid": "",
                            "phone": "5531900000001",
                            "name": "Nossa Empresa",
                            "is_admin": True,
                            "is_super_admin": True,
                            "is_me": True,
                        },
                        {
                            "jid": "113624114811014@lid",
                            "lid": "113624114811014@lid",
                            "phone": "5531988887777",
                            "name": "Valber Wpp",
                            "is_admin": True,
                            "is_super_admin": False,
                            "is_me": False,
                        },
                        {
                            "jid": "5531977776666@s.whatsapp.net",
                            "lid": "",
                            "phone": "5531977776666",
                            "name": "Carlos Tecnico",
                            "is_admin": False,
                            "is_super_admin": False,
                            "is_me": False,
                        },
                    ],
                },
            )
        if request.method == "POST" and "/messages" in url_str:
            return httpx.Response(201, json={"message_id": "WA_MENTION_OUT_1"})
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "mentions-grp")

    # Cria instância conectada, contato salvo com nome amigável, grupo e mensagem histórica de ex-membro
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "mol", "phone_number": "5531900000001"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5531900000001",
                "jid": "5531900000001:2@s.whatsapp.net",
            },
        },
    )

    contact_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531988887777@s.whatsapp.net",
            "phone": "5531988887777",
            "name": "Valber Silva CRM",
            "name_source": "manual",
        },
        headers=headers,
    )
    assert contact_resp.status_code == 201

    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363999111222@g.us",
            "instance_name": "mol",
            "subject": "Equipe Campo",
            "participant_count": 1,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    hist_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={
            "sender_jid": "998877665544332@lid",
            "sender_name": "Ex Membro Obra",
            "direction": "inbound",
            "message_type": "text",
            "body": "Antiga interação no grupo",
        },
        headers=headers,
    )
    assert hist_resp.status_code == 201

    parts_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        headers=headers,
    )
    assert parts_resp.status_code == 200
    parts = parts_resp.json()
    by_tok = {p["mention_token"]: p for p in parts}

    assert by_tok["113624114811014"]["display_name"] == "Valber Silva CRM"
    assert by_tok["113624114811014"]["can_mention"] is True
    assert by_tok["113624114811014"]["is_admin"] is True
    assert by_tok["5531977776666"]["display_name"] == "Carlos Tecnico"
    assert by_tok["5531977776666"]["can_mention"] is True
    # Própria instância aparece na Ficha com is_me=True e can_mention=False
    assert by_tok["5531900000001"]["is_me"] is True
    assert by_tok["5531900000001"]["can_mention"] is False
    # Ex-membro histórico continua mapeado para resolução na timeline (can_mention=False)
    assert by_tok["998877665544332"]["display_name"] == "Ex Membro Obra"
    assert by_tok["998877665544332"]["can_mention"] is False

    # Envio de menção protocolar repassa mentioned_jids para o Gateway
    gw_calls.clear()
    send_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={
            "direction": "outbound",
            "message_type": "text",
            "body": "@113624114811014 pode confirmar?",
            "mentioned_jids": ["113624114811014@lid"],
        },
        headers=headers,
    )
    assert send_resp.status_code == 201
    msg_dispatches = [c for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert len(msg_dispatches) == 1
    assert msg_dispatches[0][2] == {
        "to": "120363999111222@g.us",
        "message": "*Conversa Tester:*\n@113624114811014 pode confirmar?",
        "mentioned_jids": ["113624114811014@lid"],
    }

    # Fallback quando Gateway está offline mantém remetentes históricos utilizáveis
    gateway_online = False
    offline_parts = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
            headers=headers,
        )
    ).json()
    assert any(p["mention_token"] == "998877665544332" and p["can_mention"] is True for p in offline_parts)


@pytest.mark.asyncio
async def test_conversa_group_participants_prioritize_person_profile_name_and_direct_phone_match(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida L96-ZA6:
    1. Precedência: profile_name (Pessoas) -> contact.name (Conversa) -> person.name (Pessoas) -> pushName -> phone.
    2. Match direto por telefone em PessoasPerson mesmo sem ConversaContact vinculado.
    """
    import httpx

    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if request.method == "GET" and "/groups/" in url_str:
            return httpx.Response(
                200,
                json={
                    "jid": "120363999888777@g.us",
                    "subject": "Grupo Precedência Pessoas",
                    "participant_count": 4,
                    "participants": [
                        {
                            "jid": "113624114811099@lid",
                            "lid": "113624114811099@lid",
                            "phone": "5531988881111",
                            "name": "Valber PushName",
                            "is_admin": False,
                            "is_super_admin": False,
                            "is_me": False,
                        },
                        {
                            "jid": "5531977772222@s.whatsapp.net",
                            "lid": "",
                            "phone": "5531977772222",
                            "name": "Carlos PushName",
                            "is_admin": False,
                            "is_super_admin": False,
                            "is_me": False,
                        },
                        {
                            "jid": "5531966663333@s.whatsapp.net",
                            "lid": "",
                            "phone": "5531966663333",
                            "name": "Maria PushName",
                            "is_admin": False,
                            "is_super_admin": False,
                            "is_me": False,
                        },
                        {
                            "jid": "5531955554444@s.whatsapp.net",
                            "lid": "",
                            "phone": "5531955554444",
                            "name": "Padaria PushName",
                            "is_admin": False,
                            "is_super_admin": False,
                            "is_me": False,
                        },
                    ],
                },
            )
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "mentions-profile-name")

    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "mol", "phone_number": "5531900000001"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5531900000001",
                "jid": "5531900000001:2@s.whatsapp.net",
            },
        },
    )

    # Caso 1: Pessoa com profile_name ("Valber") e contato com nome diferente -> profile_name vence
    c1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531988881111@s.whatsapp.net",
            "phone": "5531988881111",
            "name": "Valber CRM Interno",
            "name_source": "manual",
        },
        headers=headers,
    )
    assert c1.status_code == 201
    c1_id = c1.json()["id"]

    p1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        headers=headers,
        json={
            "name": "VALBER APARECIDO DA SILVA LTDA",
            "profile_name": "Valber",
            "person_type": "PJ",
            "ct_whatsapp_phone": "5531988881111",
            "whatsapp_contact_id": c1_id,
            "is_contact": True,
        },
    )
    assert p1.status_code == 200
    assert (
        await client.patch(
            f"/api/v1/workspaces/{ws_id}/conversa/contacts/{c1_id}",
            headers=headers,
            json={"person_id": p1.json()["id"]},
        )
    ).status_code == 200
    # Reajusta profile_name distinto do contact.name para testar explicitamente a prioridade
    assert (
        await client.put(
            f"/api/v1/workspaces/{ws_id}/pessoas/items/{p1.json()['id']}",
            headers=headers,
            json={"name": "VALBER APARECIDO DA SILVA LTDA", "profile_name": "Valber"},
        )
    ).status_code == 200
    # Contato fica com nome longo para garantir que profile_name ("Valber") preceda contact.name
    await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts/{c1_id}",
        headers=headers,
        json={"name": "Valber Contato Longo CRM"},
    )
    assert (
        await client.put(
            f"/api/v1/workspaces/{ws_id}/pessoas/items/{p1.json()['id']}",
            headers=headers,
            json={"name": "VALBER APARECIDO DA SILVA LTDA", "profile_name": "Valber"},
        )
    ).status_code == 200

    # Caso 2: Contato manual e Pessoa sem profile_name (mesmo telefone) -> contact.name vence person.name
    c2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531977772222@s.whatsapp.net",
            "phone": "5531977772222",
            "name": "Carlos Operação",
            "name_source": "manual",
        },
        headers=headers,
    )
    assert c2.status_code == 201
    p2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        headers=headers,
        json={
            "name": "CARLOS EDUARDO MENDES",
            "person_type": "PF",
            "ct_whatsapp_phone": "5531977772222",
            "is_contact": False,
        },
    )
    assert p2.status_code == 200

    # Caso 3: Contato com nome numérico e Pessoa sem profile_name -> person.name vence pushName
    c3 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531966663333@s.whatsapp.net",
            "phone": "5531966663333",
            "name": "5531966663333",
            "name_source": "perfil",
        },
        headers=headers,
    )
    assert c3.status_code == 201
    p3 = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        headers=headers,
        json={
            "name": "MARIA CLARA SOUZA",
            "person_type": "PF",
            "ct_whatsapp_phone": "5531966663333",
            "is_contact": False,
        },
    )
    assert p3.status_code == 200

    # Caso 4: Sem ConversaContact, apenas PessoasPerson com telefone mascarado sem DDI -> match direto por telefone!
    p4 = await client.post(
        f"/api/v1/workspaces/{ws_id}/pessoas/items",
        headers=headers,
        json={
            "name": "PADARIA CENTRAL DE BH LTDA",
            "profile_name": "Padaria Central",
            "person_type": "PJ",
            "ct_whatsapp_phone": "(31) 95555-4444",
            "is_customer": True,
        },
    )
    assert p4.status_code == 200

    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363999888777@g.us",
            "instance_name": "mol",
            "subject": "Grupo Precedência Pessoas",
            "participant_count": 4,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    parts_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        headers=headers,
    )
    assert parts_resp.status_code == 200
    by_tok = {p["mention_token"]: p for p in parts_resp.json()}

    assert by_tok["113624114811099"]["display_name"] == "VALBER"
    assert by_tok["113624114811099"]["person_name"] == "VALBER APARECIDO DA SILVA LTDA"
    assert by_tok["113624114811099"]["person_profile_name"] == "VALBER"

    assert by_tok["5531977772222"]["display_name"] == "Carlos Operação"
    assert by_tok["5531977772222"]["person_name"] == "CARLOS EDUARDO MENDES"
    assert by_tok["5531977772222"]["person_profile_name"] is None

    assert by_tok["5531966663333"]["display_name"] == "MARIA CLARA SOUZA"
    assert by_tok["5531966663333"]["person_name"] == "MARIA CLARA SOUZA"

    assert by_tok["5531955554444"]["display_name"] == "PADARIA CENTRAL"
    assert by_tok["5531955554444"]["person_name"] == "PADARIA CENTRAL DE BH LTDA"
    assert by_tok["5531955554444"]["person_profile_name"] == "PADARIA CENTRAL"


@pytest.mark.asyncio
async def test_renomear_grupo_sincroniza_whatsapp_gateway_e_propaga_403(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida Tarefa #160:
    1. PATCH /conversa/groups/{id} com novo `subject` aciona PATCH /api/sessions/{id}/groups/{group_jid}
       no Gateway WhatsApp quando há instância conectada e persiste o novo nome no banco.
    2. Quando o WhatsApp rejeita com 403 (sem permissão de administrador), propaga HTTP 403 claro sem alterar o nome no CRM.
    """
    import httpx

    gw_calls: list[tuple[str, str, dict[str, Any] | None]] = []
    deny_rename = False
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        body_json = json.loads(request.content.decode("utf-8")) if request.content else None
        gw_calls.append((request.method, url_str, body_json))
        if request.method == "PATCH" and "/groups/" in url_str:
            if deny_rename:
                return httpx.Response(403, json={"error": "forbidden"})
            return httpx.Response(200, json={"ok": True, "subject": (body_json or {}).get("subject")})
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "rename-grp")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "mol", "phone_number": "5531900000001"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5531900000001",
                "jid": "5531900000001:2@s.whatsapp.net",
            },
        },
    )

    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363888111000@g.us",
            "instance_name": "mol",
            "subject": "Grupo Original",
            "participant_count": 5,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    rename_ok = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}",
        json={"subject": "Grupo Renomeado Oficial"},
        headers=headers,
    )
    assert rename_ok.status_code == 200
    assert rename_ok.json()["subject"] == "Grupo Renomeado Oficial"

    patch_dispatches = [c for c in gw_calls if c[0] == "PATCH" and f"/api/sessions/{inst_id}/groups/" in c[1]]
    assert len(patch_dispatches) == 1
    assert patch_dispatches[0][2] == {"subject": "Grupo Renomeado Oficial"}

    deny_rename = True
    rename_forbidden = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}",
        json={"subject": "Tentativa Bloqueada"},
        headers=headers,
    )
    assert rename_forbidden.status_code == 403

    groups_after = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups", headers=headers)
    ).json()
    assert groups_after[0]["subject"] == "Grupo Renomeado Oficial"


@pytest.mark.asyncio
async def test_responder_mensagens_inbox_e_grupos_protocolo_whatsapp_e_webhooks(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida Tarefa #161:
    1. Responder mensagem no Inbox 1:1 (mensagem do cliente e própria mensagem) envia
       quoted_message_id/quoted_participant='self'/quoted_text ao Gateway e persiste na thread.
    2. Responder mensagem em Grupo envia quoted_message_id/quoted_participant/quoted_text e persiste no grupo.
    3. Webhooks inbound (1:1 e grupo) com citação persistem campos quoted_* para exibição imediata.
    """
    import httpx

    gw_calls: list[tuple[str, str, dict[str, Any] | None]] = []
    sent_seq = 0
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        nonlocal sent_seq
        url_str = str(request.url)
        body_json = json.loads(request.content.decode("utf-8")) if request.content else None
        gw_calls.append((request.method, url_str, body_json))
        if request.method == "POST" and "/messages" in url_str:
            sent_seq += 1
            return httpx.Response(201, json={"message_id": f"3EB0OUTREPLY{sent_seq}"})
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "reply-quotes")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "mol", "phone_number": "5531900000001"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5531900000001",
                "jid": "5531900000001:2@s.whatsapp.net",
            },
        },
    )

    # 1. Mensagem inbound 1:1 via webhook (para obter external_id real e responder depois)
    wh_dm_in = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "3EB0DMIN1",
                "from_phone": "5531988881111",
                "contact_name": "Cliente Reply",
                "is_from_me": False,
                "content": "Qual o prazo de entrega?",
            },
        },
    )
    assert wh_dm_in.status_code == 200

    threads = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)
    ).json()
    thread_id = threads[0]["id"]
    dm_msgs_1 = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
            headers=headers,
        )
    ).json()
    inbound_dm_id = dm_msgs_1[0]["id"]

    # Responder à mensagem inbound do cliente
    gw_calls.clear()
    dm_reply_1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "text",
            "body": "Entregamos em 2 dias úteis!",
            "quoted_message_id": "3EB0DMIN1",
            "quoted_sender_name": "Cliente Reply",
            "quoted_text": "Qual o prazo de entrega?",
        },
        headers=headers,
    )
    assert dm_reply_1.status_code == 201
    r1_data = dm_reply_1.json()
    assert r1_data["quoted_message_id"] == "3EB0DMIN1"
    assert r1_data["quoted_sender_name"] == "Cliente Reply"
    assert r1_data["quoted_text"] == "Qual o prazo de entrega?"
    dm_dispatches = [c for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert len(dm_dispatches) == 1
    assert dm_dispatches[0][2]["quoted_message_id"] == "3EB0DMIN1"

    # Responder à própria mensagem outbound recém-enviada -> envia quoted_participant='self'
    gw_calls.clear()
    dm_reply_self = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "text",
            "body": "Confirmando o prazo acima.",
            "quoted_message_id": r1_data["id"],
        },
        headers=headers,
    )
    assert dm_reply_self.status_code == 201
    assert dm_reply_self.json()["quoted_message_id"] == "3EB0OUTREPLY1"
    self_dispatches = [c for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert self_dispatches[0][2]["quoted_message_id"] == "3EB0OUTREPLY1"
    assert self_dispatches[0][2]["quoted_participant"] == "self"

    # Webhook inbound com citação à mensagem outbound anterior
    wh_dm_quote = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "3EB0DMIN2",
                "from_phone": "5531988881111",
                "contact_name": "Cliente Reply",
                "is_from_me": False,
                "content": "Combinado!",
                "quoted_message_id": "3EB0OUTREPLY1",
                "quoted_participant": "5531900000001@s.whatsapp.net",
                "quoted_text": "Entregamos em 2 dias úteis!",
            },
        },
    )
    assert wh_dm_quote.status_code == 200
    assert inbound_dm_id  # silencia lint de variável não usada

    # 2. Grupo: inbound com citação + resposta outbound citando participante do grupo
    wh_grp_1 = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "3EB0GRPIN1",
                "group_jid": "120363777111000@g.us",
                "group_name": "Grupo Citações",
                "sender_jid": "5531977775555@s.whatsapp.net",
                "sender_phone": "5531977775555",
                "sender_name": "Ana Campo",
                "is_from_me": False,
                "content": "Relatório enviado!",
            },
        },
    )
    assert wh_grp_1.status_code == 200
    groups = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups", headers=headers)
    ).json()
    grp_id = groups[0]["id"]

    gw_calls.clear()
    grp_reply = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp_id}/messages",
        json={
            "direction": "outbound",
            "message_type": "text",
            "body": "Recebido, obrigado!",
            "quoted_message_id": "3EB0GRPIN1",
        },
        headers=headers,
    )
    assert grp_reply.status_code == 201
    gr_json = grp_reply.json()
    assert gr_json["quoted_message_id"] == "3EB0GRPIN1"
    assert gr_json["quoted_sender_name"] == "Ana Campo"
    assert gr_json["quoted_participant"] == "5531977775555@s.whatsapp.net"
    grp_dispatches = [c for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert grp_dispatches[0][2]["quoted_message_id"] == "3EB0GRPIN1"
    assert grp_dispatches[0][2]["quoted_participant"] == "5531977775555@s.whatsapp.net"

    # Webhook inbound de grupo respondendo a uma mensagem existente
    wh_grp_quote = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group_message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "3EB0GRPIN2",
                "group_jid": "120363777111000@g.us",
                "group_name": "Grupo Citações",
                "sender_jid": "5531966664444@s.whatsapp.net",
                "sender_phone": "5531966664444",
                "sender_name": "Bruno Obra",
                "is_from_me": False,
                "content": "Concordo com a Ana",
                "quoted_message_id": "3EB0GRPIN1",
                "quoted_participant": "5531977775555@s.whatsapp.net",
                "quoted_text": "Relatório enviado!",
            },
        },
    )
    assert wh_grp_quote.status_code == 200
    grp_msgs = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp_id}/messages",
            headers=headers,
        )
    ).json()
    by_ext = {m["external_id"]: m for m in grp_msgs}
    assert by_ext["3EB0GRPIN2"]["quoted_message_id"] == "3EB0GRPIN1"
    assert by_ext["3EB0GRPIN2"]["quoted_sender_name"] == "Ana Campo"
    assert by_ext["3EB0GRPIN2"]["quoted_text"] == "Relatório enviado!"


@pytest.mark.asyncio
async def test_auto_resolve_inactive_threads_and_groups_after_72h(client: AsyncClient) -> None:
    """Valida resolução automática (>72h sem interação) no Inbox, Grupos, HistorySync e worker cron."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from src.core import database as core_db
    from src.core.queue.tasks import sweep_inactive_conversa_sessions
    from src.slices.conversa.models import (
        ConversaThread,
        ConversaThreadMessage,
        ConversaWhatsAppGroup,
        ConversaWhatsAppGroupMessage,
    )
    from src.slices.conversa.service import clear_inactivity_sweep_cache

    ws_id, headers = await _setup_workspace(client, "auto72h")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "inst-72h", "phone_number": "5531900007200"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]

    now = datetime.now(UTC)
    old_ts = now - timedelta(hours=74)
    recent_ts = now - timedelta(hours=12)

    # 1. Cria 2 conversas 1:1 (antiga >72h e recente <72h) via ingestão
    in_old = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531911110001",
            "phone": "5531911110001",
            "profile_name": "Contato Antigo 72h",
            "message_type": "text",
            "body": "Mensagem de 74h atrás",
        },
        headers=headers,
    )
    assert in_old.status_code == 201
    old_thread_id = uuid.UUID(in_old.json()["thread_id"])

    in_recent = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531911110002",
            "phone": "5531911110002",
            "profile_name": "Contato Recente",
            "message_type": "text",
            "body": "Mensagem de 12h atrás",
        },
        headers=headers,
    )
    assert in_recent.status_code == 201
    recent_thread_id = uuid.UUID(in_recent.json()["thread_id"])

    # 2. Cria 2 grupos via webhook em tempo real (1 antigo >72h e 1 recente <72h)
    for g_jid, g_sub, g_ext in (
        ("12036300007201@g.us", "Grupo Antigo 72h", "GRP_OLD_74H"),
        ("12036300007202@g.us", "Grupo Recente 12h", "GRP_REC_12H"),
    ):
        wh = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.group_message.received",
                "payload": {
                    "instance_id": inst_id,
                    "message_id": g_ext,
                    "group_jid": g_jid,
                    "group_name": g_sub,
                    "sender_jid": "5531988880001@s.whatsapp.net",
                    "sender_phone": "5531988880001",
                    "sender_name": "Equipe",
                    "is_from_me": False,
                    "content": f"Msg em {g_sub}",
                },
            },
        )
        assert wh.status_code == 200

    # 3. HistorySync com grupo vazio, grupo de 90h atrás e conversa 1:1 de 90h atrás -> já nascem resolvidos/arquivados
    hist_resp = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.history.sync",
            "payload": {
                "instance_id": inst_id,
                "conversations": [
                    {
                        "phone": "5531911110099",
                        "contact_name": "Contato Sync 90h",
                        "messages": [
                            {
                                "message_id": "DM_HIST_90H",
                                "content": "Oi de 90h atrás",
                                "media_type": "text",
                                "is_from_me": False,
                                "timestamp": (now - timedelta(hours=90)).isoformat(),
                            }
                        ],
                    }
                ],
                "groups": [
                    {
                        "group_jid": "12036300007203@g.us",
                        "subject": "Grupo Vazio Sync",
                        "participant_count": 4,
                        "messages": [],
                    },
                    {
                        "group_jid": "12036300007204@g.us",
                        "subject": "Grupo Histórico 90h",
                        "participant_count": 6,
                        "messages": [
                            {
                                "message_id": "GRP_HIST_90H",
                                "content": "Aviso antigo de 90h",
                                "media_type": "text",
                                "is_from_me": False,
                                "sender_phone": "5531977770001",
                                "sender_name": "Fulano",
                                "timestamp": (now - timedelta(hours=90)).isoformat(),
                            }
                        ],
                    },
                ],
            },
        },
    )
    assert hist_resp.status_code == 200

    # Retroage timestamps da thread antiga e do grupo antigo para >72h atrás após o HistorySync
    async with core_db.AsyncSessionLocal() as db:
        t_old = (
            await db.execute(select(ConversaThread).where(ConversaThread.id == old_thread_id))
        ).scalar_one()
        t_old.last_message_at = old_ts
        t_old.started_at = old_ts
        db.add(t_old)

        for tm in (
            await db.execute(
                select(ConversaThreadMessage).where(ConversaThreadMessage.thread_id == old_thread_id)
            )
        ).scalars().all():
            tm.created_at = old_ts
            db.add(tm)

        g_old = (
            await db.execute(
                select(ConversaWhatsAppGroup).where(
                    ConversaWhatsAppGroup.workspace_id == uuid.UUID(ws_id),
                    ConversaWhatsAppGroup.group_jid == "12036300007201@g.us",
                )
            )
        ).scalar_one()
        g_old.last_message_at = old_ts
        old_group_id = g_old.id
        db.add(g_old)

        for gm in (
            await db.execute(
                select(ConversaWhatsAppGroupMessage).where(
                    ConversaWhatsAppGroupMessage.group_id == old_group_id
                )
            )
        ).scalars().all():
            gm.created_at = old_ts
            db.add(gm)

        g_rec = (
            await db.execute(
                select(ConversaWhatsAppGroup).where(
                    ConversaWhatsAppGroup.workspace_id == uuid.UUID(ws_id),
                    ConversaWhatsAppGroup.group_jid == "12036300007202@g.us",
                )
            )
        ).scalar_one()
        g_rec.last_message_at = recent_ts
        db.add(g_rec)
        await db.commit()

    # 4. Dispara endpoint de manutenção -> resolve exatamente 1 thread antiga e 1 grupo antigo
    maint_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/maintenance/auto-resolve-inactive",
        headers=headers,
    )
    assert maint_resp.status_code == 200
    assert maint_resp.json() == {
        "resolved_threads": 1,
        "resolved_groups": 1,
        "inactivity_hours": 72,
    }

    open_threads = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads?status=open",
            headers=headers,
        )
    ).json()
    assert [uuid.UUID(t["id"]) for t in open_threads] == [recent_thread_id]

    resolved_threads = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads?status=resolved",
            headers=headers,
        )
    ).json()
    assert len(resolved_threads) == 2
    old_resolved = next(t for t in resolved_threads if t["id"] == str(old_thread_id))
    assert old_resolved["unread_count"] == 0
    assert old_resolved["closed_at"] is not None

    monitored_groups = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups?monitored_only=true",
            headers=headers,
        )
    ).json()
    assert [g["group_jid"] for g in monitored_groups] == ["12036300007202@g.us"]

    all_groups = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/groups",
            headers=headers,
        )
    ).json()
    by_jid = {g["group_jid"]: g for g in all_groups}
    assert by_jid["12036300007201@g.us"]["is_monitored"] is False
    assert by_jid["12036300007201@g.us"]["unread_count"] == 0
    assert by_jid["12036300007203@g.us"]["is_monitored"] is False
    assert by_jid["12036300007203@g.us"]["last_message_at"] is None
    assert by_jid["12036300007204@g.us"]["is_monitored"] is False

    # 5. Reabertura manual de grupo arquivado renova last_message_at e evita re-fechamento imediato
    reopen_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{old_group_id}",
        json={"is_monitored": True},
        headers=headers,
    )
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["is_monitored"] is True

    cron_res = await sweep_inactive_conversa_sessions({"session_maker": core_db.AsyncSessionLocal})
    assert cron_res["resolved_threads"] == 0
    assert cron_res["resolved_groups"] == 0

    # 6. Retroage a thread recente para >72h e valida varredura on-read em GET /threads?status=open
    async with core_db.AsyncSessionLocal() as db:
        t_rec = (
            await db.execute(select(ConversaThread).where(ConversaThread.id == recent_thread_id))
        ).scalar_one()
        t_rec.last_message_at = now - timedelta(hours=80)
        db.add(t_rec)
        for tm in (
            await db.execute(
                select(ConversaThreadMessage).where(ConversaThreadMessage.thread_id == recent_thread_id)
            )
        ).scalars().all():
            tm.created_at = now - timedelta(hours=80)
            db.add(tm)
        await db.commit()

    clear_inactivity_sweep_cache(uuid.UUID(ws_id))
    open_after_on_read = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads?status=open",
            headers=headers,
        )
    ).json()
    assert open_after_on_read == []


@pytest.mark.asyncio
async def test_auto_resolve_authoritative_last_message_reopen_and_sync_timestamp_repair(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante last_message_at autoritativo (>72h mesmo com created_at recente em lote), reabertura manual e reparo no sync."""
    from datetime import UTC, datetime, timedelta

    import httpx
    from sqlalchemy import select

    from src.core import database as core_db
    from src.slices.conversa.models import ConversaThread, ConversaThreadMessage
    from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppMessage

    ws_id, headers = await _setup_workspace(client, "bulk72h")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "inst-bulk-72h", "phone_number": "5531900007299"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = uuid.UUID(inst_resp.json()["id"])

    now = datetime.now(UTC)
    old_msg_ts = now - timedelta(hours=78)
    bulk_insert_ts = now - timedelta(hours=5)

    # 1. Thread aberta com last_message_at > 72h, mas mensagem com created_at de carga recente em lote
    in_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5531911118888",
            "phone": "5531911118888",
            "profile_name": "Contato Carga Lote",
            "message_type": "text",
            "body": "Mensagem histórica de 78h atrás",
        },
        headers=headers,
    )
    assert in_resp.status_code == 201
    thread_id = uuid.UUID(in_resp.json()["thread_id"])

    async with core_db.AsyncSessionLocal() as db:
        th = (
            await db.execute(select(ConversaThread).where(ConversaThread.id == thread_id))
        ).scalar_one()
        th.last_message_at = old_msg_ts
        th.started_at = old_msg_ts
        db.add(th)

        tm = (
            await db.execute(
                select(ConversaThreadMessage).where(ConversaThreadMessage.thread_id == thread_id)
            )
        ).scalar_one()
        tm.created_at = bulk_insert_ts

        # Prepara WhatsAppMessage original (created_at = old_msg_ts) vinculada via wamsg_<id>
        wa_conv = WhatsAppConversation(
            workspace_id=uuid.UUID(ws_id),
            instance_id=inst_id,
            contact_phone="5531911118888",
            contact_name="Contato Carga Lote",
            code="#BULK",
            status="active",
        )
        db.add(wa_conv)
        await db.flush()

        wa_msg = WhatsAppMessage(
            workspace_id=uuid.UUID(ws_id),
            instance_id=inst_id,
            conversation_id=wa_conv.id,
            direction="inbound",
            from_phone="5531911118888",
            to_phone="5531900007299",
            content="Mensagem histórica de 78h atrás",
            media_type="text",
            status="delivered",
            created_at=old_msg_ts,
            updated_at=old_msg_ts,
        )
        db.add(wa_msg)
        await db.flush()

        tm.external_id = f"wamsg_{wa_msg.id}"
        db.add(tm)
        await db.commit()
        tm_id = tm.id

    # Deve resolver imediatamente pela data autoritativa last_message_at (78h atrás), ignorando bulk_insert_ts (5h)
    maint_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/maintenance/auto-resolve-inactive",
        headers=headers,
    )
    assert maint_resp.status_code == 200
    assert maint_resp.json()["resolved_threads"] == 1

    resolved_list = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads?status=resolved",
            headers=headers,
        )
    ).json()
    assert [t["id"] for t in resolved_list] == [str(thread_id)]

    # 2. Reabertura manual renova janela de 72h (last_message_at) e impede re-fechamento imediato
    reopen_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}",
        json={"status": "open"},
        headers=headers,
    )
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["status"] == "open"

    maint_after_reopen = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/maintenance/auto-resolve-inactive",
        headers=headers,
    )
    assert maint_after_reopen.status_code == 200
    assert maint_after_reopen.json()["resolved_threads"] == 0

    open_after_reopen = (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/conversa/threads?status=open",
            headers=headers,
        )
    ).json()
    assert [t["id"] for t in open_after_reopen] == [str(thread_id)]

    # 3. Sync da instância WhatsApp corrige created_at divergente da mensagem wamsg_<id>
    real_async_client = httpx.AsyncClient

    def gw_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and str(request.url).endswith("/sync"):
            return httpx.Response(
                200,
                json={"status": "synced", "groups": [], "contacts": [], "groups_count": 0, "contacts_count": 0},
            )
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(gw_handler)

    class PatchedAsyncClient(real_async_client):
        def __init__(self, *args, **kwargs):
            if "transport" not in kwargs:
                kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", PatchedAsyncClient)

    sync_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{inst_id}/sync",
        headers=headers,
    )
    assert sync_resp.status_code == 200

    async with core_db.AsyncSessionLocal() as db:
        repaired_tm = (
            await db.execute(select(ConversaThreadMessage).where(ConversaThreadMessage.id == tm_id))
        ).scalar_one()
        repaired_dt = repaired_tm.created_at
        if repaired_dt.tzinfo is None:
            repaired_dt = repaired_dt.replace(tzinfo=UTC)
        assert abs((repaired_dt - old_msg_ts).total_seconds()) < 2


@pytest.mark.asyncio
async def test_envio_documentos_preserva_extensao_e_mimetype_real_sem_bin(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida Tarefa #182:
    Enviar PDF, XLSX ou encaminhar documento em /crm/inbox e /crm/grupos sem MIME
    ou com MIME genérico (`application/octet-stream`) deve despachar ao Gateway WhatsApp
    `mimetype` específico e `filename` com extensão preservada (nunca `.bin`).
    """
    import httpx

    gw_calls: list[tuple[str, str, dict[str, Any] | None]] = []
    sent_seq = 0
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        nonlocal sent_seq
        url_str = str(request.url)
        body_json = json.loads(request.content.decode("utf-8")) if request.content else None
        gw_calls.append((request.method, url_str, body_json))
        if request.method == "POST" and "/messages" in url_str:
            sent_seq += 1
            return httpx.Response(201, json={"message_id": f"3EB0DOC{sent_seq}"})
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "doc-mime")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "mol", "phone_number": "5531900000011"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5531900000011",
                "jid": "5531900000011:2@s.whatsapp.net",
            },
        },
    )

    # Criar conversa 1:1 com janela aberta via webhook inbound
    wh_in = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.received",
            "payload": {
                "instance_id": inst_id,
                "message_id": "3EB0DOCIN1",
                "from_phone": "5531999990001",
                "contact_name": "Cliente PDF",
                "is_from_me": False,
                "content": "Pode mandar os documentos",
            },
        },
    )
    assert wh_in.status_code == 200
    threads = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads", headers=headers)
    ).json()
    thread_id = threads[0]["id"]

    pdf_b64 = base64.b64encode(b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n").decode("ascii")
    xlsx_b64 = base64.b64encode(b"PK\x03\x04xl/workbook.xml").decode("ascii")

    # 1. Envio no Inbox 1:1: PDF sem mimetype e XLSX com application/octet-stream
    gw_calls.clear()
    pdf_dm = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "document",
            "body": "",
            "media_data": pdf_b64,
            "media_filename": "orcamento.pdf",
            "media_mime_type": None,
        },
        headers=headers,
    )
    assert pdf_dm.status_code == 201
    pdf_dm_json = pdf_dm.json()
    assert pdf_dm_json["media_mime_type"] == "application/pdf"
    assert pdf_dm_json["media_filename"] == "orcamento.pdf"

    xlsx_dm = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "document",
            "body": "",
            "media_data": xlsx_b64,
            "media_filename": "medicao.xlsx",
            "media_mime_type": "application/octet-stream",
        },
        headers=headers,
    )
    assert xlsx_dm.status_code == 201
    assert (
        xlsx_dm.json()["media_mime_type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    dm_dispatches = [c[2] for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert len(dm_dispatches) == 2
    assert dm_dispatches[0] is not None
    assert dm_dispatches[0]["filename"] == "orcamento.pdf"
    assert dm_dispatches[0]["mimetype"] == "application/pdf"
    assert dm_dispatches[1] is not None
    assert dm_dispatches[1]["filename"] == "medicao.xlsx"
    assert (
        dm_dispatches[1]["mimetype"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    # 2. Envio em Grupo sem mimetype
    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363999000111222@g.us",
            "instance_name": "mol",
            "subject": "Grupo Obra PDF",
            "participant_count": 3,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    gw_calls.clear()
    pdf_grp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={
            "message_type": "document",
            "body": "Segue proposta",
            "media_data": pdf_b64,
            "media_filename": "proposta_grupo.pdf",
            "media_mime_type": None,
        },
        headers=headers,
    )
    assert pdf_grp.status_code == 201
    grp_dispatches = [c[2] for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert len(grp_dispatches) == 1
    assert grp_dispatches[0] is not None
    assert grp_dispatches[0]["filename"] == "proposta_grupo.pdf"
    assert grp_dispatches[0]["mimetype"] == "application/pdf"

    # 3. Encaminhar PDF salvo em /arq (stored_file_id) informando octet-stream/None
    stored_pdf_id = pdf_dm_json["stored_file_id"]
    assert stored_pdf_id
    gw_calls.clear()
    fwd_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/messages/forward",
        json={
            "items": [
                {
                    "message_type": "document",
                    "body": "orcamento.pdf",
                    "stored_file_id": stored_pdf_id,
                    "media_filename": "orcamento.pdf",
                    "media_mime_type": "application/octet-stream",
                }
            ],
            "targets": [{"kind": "group", "target_id": group_id}],
        },
        headers=headers,
    )
    assert fwd_resp.status_code in (200, 201)
    assert fwd_resp.json()["succeeded_count"] == 1
    fwd_dispatches = [c[2] for c in gw_calls if c[0] == "POST" and "/messages" in c[1]]
    assert len(fwd_dispatches) == 1
    assert fwd_dispatches[0] is not None
    assert fwd_dispatches[0]["filename"] == "orcamento.pdf"
    assert fwd_dispatches[0]["mimetype"] == "application/pdf"


@pytest.mark.asyncio
async def test_criar_grupo_whatsapp_adicionar_participantes_e_verificacao_silenciosa(
    client: AsyncClient,
    monkeypatch: Any,
) -> None:
    """
    Valida TB7-TG3:
    1. POST /conversa/whatsapp/check-numbers consulta /check-whatsapp no Gateway com cache TTL.
    2. POST /conversa/groups/create-whatsapp bloqueia contato sem WhatsApp (400) antes de criar grupo
       e cria grupo real com JID canônico (@g.us) quando todos os contatos têm WhatsApp ativo.
    3. POST /conversa/groups/{id}/participants bloqueia contato sem WhatsApp (400),
       adiciona participante válido + devolve falha parcial de privacidade (403 no item failed),
       e propaga HTTP 403 quando a instância não é admin do grupo.
    """
    import httpx

    from src.slices.conversa.service import clear_whatsapp_check_cache

    clear_whatsapp_check_cache()

    gw_calls: list[tuple[str, str, dict[str, Any] | None]] = []
    deny_add_admin = False
    registered_map: dict[str, tuple[bool, str]] = {
        "+5531999110001": (True, "5531999110001@s.whatsapp.net"),
        "+5531999110002": (True, "5531999110002@s.whatsapp.net"),
        "+5531988880000": (False, ""),
    }
    privacy_blocked_jid = "5531999110002@s.whatsapp.net"
    live_participants = [
        {"jid": "5531900000099@s.whatsapp.net", "phone": "5531900000099", "name": "Instancia", "is_me": True, "is_admin": True, "is_super_admin": True},
        {"jid": "5531999110001@s.whatsapp.net", "phone": "5531999110001", "name": "Joao Valido", "is_me": False, "is_admin": False},
    ]
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        body_json = json.loads(request.content.decode("utf-8")) if request.content else None
        gw_calls.append((request.method, url_str, body_json))

        if request.method == "POST" and url_str.endswith("/check-whatsapp"):
            phones = (body_json or {}).get("phones") or []
            out = []
            for p in phones:
                is_in, jid = registered_map.get(p, (False, ""))
                out.append({
                    "query": p,
                    "phone": p.lstrip("+"),
                    "is_in": is_in,
                    "jid": jid,
                })
            return httpx.Response(200, json={"results": out})

        if request.method == "POST" and url_str.endswith("/groups"):
            parts = (body_json or {}).get("participants") or []
            return httpx.Response(
                201,
                json={
                    "jid": "120363999888777666@g.us",
                    "subject": (body_json or {}).get("subject"),
                    "description": "",
                    "participant_count": len(parts) + 1,
                    "participants": [],
                    "failed": [],
                },
            )

        if request.method == "POST" and url_str.endswith("/participants"):
            if deny_add_admin:
                return httpx.Response(403, json={"error": "not-authorized"})
            parts = (body_json or {}).get("participants") or []
            added = []
            failed = []
            for p_jid in parts:
                if p_jid == privacy_blocked_jid:
                    failed.append({
                        "jid": p_jid,
                        "phone": "5531999110002",
                        "code": 403,
                        "reason": "Configuração de privacidade do contato exige convite para entrar em grupos.",
                    })
                else:
                    added.append(p_jid)
            return httpx.Response(200, json={"ok": True, "added": added, "failed": failed})

        if request.method == "GET" and "/groups/" in url_str:
            return httpx.Response(
                200,
                json={
                    "jid": "120363999888777666@g.us",
                    "subject": "Grupo Obra Nova",
                    "participant_count": len(live_participants),
                    "participants": live_participants,
                },
            )

        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "create-grp-wa")
    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "mol-grp", "phone_number": "5531900000099"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "5531900000099",
                "jid": "5531900000099:1@s.whatsapp.net",
            },
        },
    )

    # 1. check-numbers silencioso + hit de cache
    chk1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/whatsapp/check-numbers",
        json={"phones": ["31999110001", "31988880000"]},
        headers=headers,
    )
    assert chk1.status_code == 200
    chk_data = chk1.json()
    assert chk_data["instance_name"] == "mol-grp"
    assert chk_data["results"][0]["is_registered"] is True
    assert chk_data["results"][0]["jid"] == "5531999110001@s.whatsapp.net"
    assert chk_data["results"][1]["is_registered"] is False
    assert chk_data["results"][1]["jid"] is None
    assert sum(1 for _, u, _ in gw_calls if u.endswith("/check-whatsapp")) == 1

    # 2ª consulta aos mesmos números deve sair do cache sem nova chamada ao gateway
    chk2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/whatsapp/check-numbers",
        json={"phones": ["5531999110001"]},
        headers=headers,
    )
    assert chk2.status_code == 200
    assert chk2.json()["results"][0]["is_registered"] is True
    assert sum(1 for _, u, _ in gw_calls if u.endswith("/check-whatsapp")) == 1

    # 2. Tentativa de criar grupo com contato sem WhatsApp -> HTTP 400 sem acionar /groups
    create_invalid = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/create-whatsapp",
        json={
            "subject": "Grupo Bloqueado",
            "participants": [{"phone": "31988880000", "name": "Contato Sem Zap"}],
        },
        headers=headers,
    )
    assert create_invalid.status_code == 400
    assert "WhatsApp" in create_invalid.json().get("message", "")
    assert sum(1 for m, u, _ in gw_calls if m == "POST" and u.endswith("/groups")) == 0

    # 3. Criação real com contato válido -> 201 + @g.us oficial
    create_ok = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/create-whatsapp",
        json={
            "subject": "Grupo Obra Nova",
            "participants": [{"phone": "31999110001", "name": "Joao Valido"}],
        },
        headers=headers,
    )
    assert create_ok.status_code == 201
    grp_json = create_ok.json()
    assert grp_json["group_jid"] == "120363999888777666@g.us"
    assert grp_json["subject"] == "Grupo Obra Nova"
    assert grp_json["instance_name"] == "mol-grp"
    group_id = grp_json["id"]

    # 4. Adicionar participante sem WhatsApp -> HTTP 400
    add_invalid = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        json={"participants": [{"phone": "31988880000", "name": "Sem Zap"}]},
        headers=headers,
    )
    assert add_invalid.status_code == 400

    # 5. Adicionar participante com restrição de privacidade -> retorna em failed com motivo
    add_privacy = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        json={"participants": [{"phone": "31999110002", "name": "Privado Silva"}]},
        headers=headers,
    )
    assert add_privacy.status_code == 200
    add_body = add_privacy.json()
    assert add_body["added_jids"] == []
    assert len(add_body["failed"]) == 1
    assert add_body["failed"][0]["name"] == "Privado Silva"
    assert add_body["failed"][0]["code"] == 403
    assert "privacidade" in add_body["failed"][0]["reason"]

    # 6. Propaga HTTP 403 quando instância não é admin do grupo
    deny_add_admin = True
    add_forbidden = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        json={"participants": [{"phone": "31999110001", "name": "Joao Valido"}]},
        headers=headers,
    )
    assert add_forbidden.status_code == 403


@pytest.mark.asyncio
async def test_conversa_results_summary_read_only_and_agent_config_integrity_retry(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /conversa/results/summary não insere em conversa_agent_configs e get_or_create trata IntegrityError."""
    from sqlalchemy.exc import IntegrityError

    from src.slices.conversa.models import ConversaAgentConfig
    from src.slices.conversa.service import get_or_create_agent_config

    ws_id = test_workspace["id"]
    ws_uuid = uuid.UUID(ws_id)

    summary_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/results/summary",
        headers=auth_headers,
    )
    assert summary_res.status_code == 200
    assert summary_res.json()["ai_active_pct"] == 100.0

    existing_cfg = (
        await db_session.execute(
            select(ConversaAgentConfig).where(ConversaAgentConfig.workspace_id == ws_uuid)
        )
    ).scalar_one_or_none()
    assert existing_cfg is None

    # Simula condição de corrida em que outra transação insere primeiro entre SELECT e COMMIT
    seeded_cfg = ConversaAgentConfig(
        workspace_id=ws_uuid,
        agent_name="Concorrente IA",
        is_enabled=False,
        model_provider="openai",
        model_name="gpt-4o-mini",
        system_prompt="Prompt concorrente",
        qualification_fields=["interesse"],
        handoff_keywords=["humano"],
        coalesce_window_ms=2500,
        external_bot_enabled=False,
    )
    db_session.add(seeded_cfg)
    await db_session.commit()

    orig_execute = db_session.execute
    orig_commit = db_session.commit
    state = {"calls": 0, "raised": False}

    class _EmptyResult:
        def scalar_one_or_none(self) -> None:
            return None

    async def _racing_execute(stmt: Any, *args: Any, **kwargs: Any) -> Any:
        state["calls"] += 1
        if state["calls"] == 1:
            return _EmptyResult()
        return await orig_execute(stmt, *args, **kwargs)

    async def _racing_commit() -> None:
        if not state["raised"]:
            state["raised"] = True
            raise IntegrityError("INSERT", {}, Exception("duplicate key"))
        await orig_commit()

    monkeypatch.setattr(db_session, "execute", _racing_execute)
    monkeypatch.setattr(db_session, "commit", _racing_commit)

    resolved_cfg = await get_or_create_agent_config(db_session, ws_uuid)
    assert resolved_cfg.id == seeded_cfg.id
    assert resolved_cfg.agent_name == "Concorrente IA"
    assert resolved_cfg.is_enabled is False


@pytest.mark.asyncio
async def test_conversa_group_open_direct_chat_flow_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Clique no remetente do grupo resolve contato/@lid, cria contato orgânico + vínculo Pessoa e respeita RBAC."""
    from src.slices.conversa.models import ConversaContact, ConversaWhatsAppGroup, ConversaWhatsAppGroupMessage
    from src.slices.pessoas.models import PessoasPerson

    ws_id, headers = await _setup_workspace(client, prefix="grp-direct")
    ws_uuid = uuid.UUID(ws_id)

    grp = ConversaWhatsAppGroup(
        workspace_id=ws_uuid,
        group_jid="120363888777666@g.us",
        instance_name="mol-grp",
        subject="Grupo Projeto Alpha",
        participant_count=3,
        is_monitored=True,
    )
    db_session.add(grp)
    await db_session.flush()

    # 1. Contato já existente vinculado por @lid e conversa aberta prévia
    lid_contact = ConversaContact(
        workspace_id=ws_uuid,
        channel="whatsapp",
        wa_identity="5531999110001",
        phone="5531999110001",
        wa_user_id="1234567890123@lid",
        name="Maria LID",
        name_source="manual",
        source="manual",
    )
    db_session.add(lid_contact)
    await db_session.flush()

    # Mensagem histórica do remetente @lid para aparecer no fallback de participants
    db_session.add(
        ConversaWhatsAppGroupMessage(
            workspace_id=ws_uuid,
            group_id=grp.id,
            sender_jid="1234567890123@lid",
            sender_name="Maria LID",
            sender_phone=None,
            direction="inbound",
            message_type="text",
            body="Bom dia equipe!",
        )
    )

    # Pessoa ativa no workspace cujo WhatsApp coincide com participante ainda sem ConversaContact
    person = PessoasPerson(
        workspace_id=ws_uuid,
        code=501,
        name="Carlos Construtor",
        profile_name="Carlos",
        ct_whatsapp_phone="31988887777",
        is_contact=False,
    )
    db_session.add(person)
    await db_session.commit()

    # list_group_participants deve expor contact_id para o participante @lid já cadastrado
    parts_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/participants",
        headers=headers,
    )
    assert parts_res.status_code == 200
    parts = parts_res.json()
    lid_part = next(p for p in parts if p["jid"] == "1234567890123@lid")
    assert lid_part["contact_id"] == str(lid_contact.id)

    # 2. Cria thread aberta inicial para Maria LID e valida reutilização via open-direct-chat
    t_lid = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": str(lid_contact.id), "channel": "whatsapp"},
        headers=headers,
    )
    assert t_lid.status_code == 201
    existing_thread_id = t_lid.json()["id"]

    open_lid_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/open-direct-chat",
        json={"sender_jid": "1234567890123@lid", "sender_name": "Maria LID"},
        headers=headers,
    )
    assert open_lid_res.status_code == 200
    assert open_lid_res.json()["id"] == existing_thread_id
    assert open_lid_res.json()["contact_id"] == str(lid_contact.id)

    # 3. Participante com telefone não cadastrado cria ConversaContact orgânico + vincula Pessoa + abre thread 1:1
    open_new_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/open-direct-chat",
        json={
            "sender_jid": "5531988887777@s.whatsapp.net",
            "sender_phone": "5531988887777",
            "sender_name": "Carlos",
        },
        headers=headers,
    )
    assert open_new_res.status_code == 200
    new_thread = open_new_res.json()
    assert new_thread["status"] == "open"
    assert new_thread["contact_person_id"] == str(person.id)

    # 2ª chamada ao mesmo participante reutiliza a mesma thread 1:1
    open_new_again = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/open-direct-chat",
        json={
            "sender_jid": "5531988887777@s.whatsapp.net",
            "sender_phone": "5531988887777",
            "sender_name": "Carlos",
        },
        headers=headers,
    )
    assert open_new_again.status_code == 200
    assert open_new_again.json()["id"] == new_thread["id"]

    await db_session.refresh(person)
    assert person.is_contact is True
    assert str(person.whatsapp_contact_id) == new_thread["contact_id"]

    # 4. @lid puro sem telefone nem contato -> HTTP 400
    lid_unknown_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/open-direct-chat",
        json={"sender_jid": "999888777666@lid", "sender_name": "Sem Telefone"},
        headers=headers,
    )
    assert lid_unknown_res.status_code == 400

    # 5. RBAC viewer -> 403 e isolamento multi-tenant -> 404
    viewer_email = f"viewer_grp_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": viewer_email, "password": "Password123!", "full_name": "Viewer Grp"},
    )
    v_login = await client.post(
        "/api/v1/auth/login",
        json={"email": viewer_email, "password": "Password123!"},
    )
    viewer_headers = {"Authorization": f"Bearer {v_login.json()['access_token']}"}
    await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": viewer_email, "role": "viewer"},
        headers=headers,
    )
    res_viewer = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/open-direct-chat",
        json={"sender_jid": "5531988887777@s.whatsapp.net"},
        headers=viewer_headers,
    )
    assert res_viewer.status_code == 403

    other_ws_id, other_headers = await _setup_workspace(client, prefix="grp-other")
    res_other_ws = await client.post(
        f"/api/v1/workspaces/{other_ws_id}/conversa/groups/{grp.id}/open-direct-chat",
        json={"sender_jid": "5531988887777@s.whatsapp.net"},
        headers=other_headers,
    )
    assert res_other_ws.status_code == 404


@pytest.mark.asyncio
async def test_conversa_pdf_document_enrichment_in_thread_and_group(client: AsyncClient) -> None:
    """Valida retorno de media_thumbnail_url, media_page_count e media_file_size_bytes em PDFs 1:1 e grupo."""
    import io

    from PIL import Image

    imgs = [Image.new("RGB", (280, 380), (255, 255, 255)) for _ in range(2)]
    buf = io.BytesIO()
    imgs[0].save(buf, format="PDF", save_all=True, append_images=imgs[1:])
    pdf_bytes = buf.getvalue()
    pdf_b64 = f"data:application/pdf;base64,{base64.b64encode(pdf_bytes).decode('ascii')}"

    workspace_id, headers = await _setup_workspace(client, "pdfdoc")

    # 1. Conversa 1:1
    c_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Cliente PDF",
            "wa_identity": "5511944443333@s.whatsapp.net",
            "phone": "5511944443333",
            "channel": "whatsapp",
        },
        headers=headers,
    )
    assert c_resp.status_code == 201
    contact_id = c_resp.json()["id"]

    t_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        json={"contact_id": contact_id, "channel": "whatsapp"},
        headers=headers,
    )
    assert t_resp.status_code == 201
    thread_id = t_resp.json()["id"]

    post_t_msg = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "document",
            "body": "",
            "media_data": pdf_b64,
            "media_filename": "proposta_servicos.pdf",
            "media_mime_type": "application/pdf",
        },
        headers=headers,
    )
    assert post_t_msg.status_code == 201
    t_msg = post_t_msg.json()
    assert t_msg["media_page_count"] == 2
    assert t_msg["media_file_size_bytes"] == len(pdf_bytes)
    assert t_msg["media_thumbnail_url"]
    assert "/api/v1/storage/files/" in t_msg["media_thumbnail_url"]
    assert "/thumbnail" in t_msg["media_thumbnail_url"]

    list_t_msgs = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        headers=headers,
    )
    assert list_t_msgs.status_code == 200
    listed_t = list_t_msgs.json()[0]
    assert listed_t["media_page_count"] == 2
    assert listed_t["media_file_size_bytes"] == len(pdf_bytes)
    assert listed_t["media_thumbnail_url"] == t_msg["media_thumbnail_url"]

    thumb_get = await client.get(listed_t["media_thumbnail_url"], headers=headers)
    assert thumb_get.status_code == 200
    assert "image/webp" in thumb_get.headers["content-type"]

    # 2. Grupo WhatsApp
    g_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        json={
            "group_jid": "12036309998887@g.us",
            "instance_name": "instancia-pdf",
            "subject": "Grupo Documentos PDF",
            "participant_count": 10,
            "is_monitored": True,
        },
        headers=headers,
    )
    assert g_resp.status_code == 201
    group_id = g_resp.json()["id"]

    post_g_msg = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={
            "direction": "outbound",
            "message_type": "document",
            "body": "",
            "media_data": pdf_b64,
            "media_filename": "manual_grupo.pdf",
            "media_mime_type": "application/pdf",
        },
        headers=headers,
    )
    assert post_g_msg.status_code == 201
    g_msg = post_g_msg.json()
    assert g_msg["media_page_count"] == 2
    assert g_msg["media_file_size_bytes"] == len(pdf_bytes)
    assert g_msg["media_thumbnail_url"]

    list_g_msgs = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        headers=headers,
    )
    assert list_g_msgs.status_code == 200
    listed_g = list_g_msgs.json()[0]
    assert listed_g["media_page_count"] == 2
    assert listed_g["media_file_size_bytes"] == len(pdf_bytes)
    assert listed_g["media_thumbnail_url"] == g_msg["media_thumbnail_url"]


@pytest.mark.asyncio
async def test_conversa_gateway_failure_records_failed_and_batch_last_message_meta(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Valida DKU-U2E (Conversa + Alembic + Gateway failed + lista lateral):
    1. Colunas delivered_at/read_at/played_at e status/receipts_json existem no schema do banco.
    2. Erro HTTP 500 em instância conectada grava `status="failed"` (em 1:1 e Grupo), nunca `"sent"`.
    3. `GET /conversa/threads` e `GET /conversa/groups` retornam `last_message_direction` e `last_message_status`.
    4. `list_group_messages` enriquece nomes amigáveis em `receipts_json`.
    """
    import httpx
    from sqlalchemy import inspect as sa_inspect

    import src.core.database as core_db

    # 1. Aderência ORM x banco (colunas criadas pela migração 0064)
    async with core_db.engine.connect() as conn:
        def _inspect_cols(sync_conn: Any) -> tuple[set[str], set[str]]:
            insp = sa_inspect(sync_conn)
            t_cols = {c["name"] for c in insp.get_columns("conversa_thread_messages")}
            g_cols = {c["name"] for c in insp.get_columns("conversa_whatsapp_group_messages")}
            return t_cols, g_cols

        thread_cols, group_cols = await conn.run_sync(_inspect_cols)
    assert {"delivered_at", "read_at", "played_at"}.issubset(thread_cols)
    assert {"status", "delivered_at", "read_at", "played_at", "receipts_json"}.issubset(group_cols)

    fail_gateway = True
    seq = 0
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        nonlocal seq
        url_str = str(request.url)
        if request.method == "POST" and "/messages" in url_str:
            if fail_gateway:
                return httpx.Response(500, json={"error": "gateway offline"})
            seq += 1
            return httpx.Response(200, json={"ok": True, "message_id": f"WA_CONV_META_{seq}"})
        return httpx.Response(200, json={"ok": True, "app_state_synced": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", _PatchedClient)
    monkeypatch.setattr("src.slices.conversa.service.httpx.AsyncClient", _PatchedClient)

    workspace_id, headers = await _setup_workspace(client, "meta-fail")

    inst = (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
            json={"name": "inst-meta"},
            headers=headers,
        )
    ).json()
    inst_id = inst["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {"instance_id": inst_id, "phone": "5511900008888", "jid": "5511900008888@s.whatsapp.net"},
        },
    )

    # Criar contato conhecido para testar enriquecimento de nome em receipts_json
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        json={
            "channel": "whatsapp",
            "wa_identity": "5511955554444@s.whatsapp.net",
            "phone": "5511955554444",
            "profile_name": "Fernanda Cliente",
            "message_type": "text",
            "body": "Boa tarde!",
        },
        headers=headers,
    )
    threads_before = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/threads", headers=headers)
    ).json()
    thread_id = threads_before[0]["id"]
    assert threads_before[0]["last_message_direction"] == "inbound"
    assert threads_before[0]["last_message_status"] == "delivered"

    # 2. Erro HTTP 500 no gateway grava status="failed" no 1:1 e reflete na lista lateral
    failed_1to1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={"message_type": "text", "body": "Tentativa com erro 500"},
        headers=headers,
    )
    assert failed_1to1.status_code == 201
    assert failed_1to1.json()["status"] == "failed"

    threads_failed = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/threads", headers=headers)
    ).json()
    assert threads_failed[0]["last_message_direction"] == "outbound"
    assert threads_failed[0]["last_message_status"] == "failed"

    # Grupo com HTTP 500 também grava status="failed" e aparece em list_groups
    grp = (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/conversa/groups",
            json={
                "group_jid": "120363888111222@g.us",
                "instance_name": "inst-meta",
                "subject": "Grupo Falha Meta",
                "participant_count": 2,
                "is_monitored": True,
            },
            headers=headers,
        )
    ).json()
    group_id = grp["id"]
    failed_grp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={"direction": "outbound", "message_type": "text", "body": "Erro no grupo"},
        headers=headers,
    )
    assert failed_grp.status_code == 201
    assert failed_grp.json()["status"] == "failed"

    groups_failed = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/groups", headers=headers)
    ).json()
    assert groups_failed[0]["last_message_direction"] == "outbound"
    assert groups_failed[0]["last_message_status"] == "failed"

    # 3. Sucesso no gateway + receipt read atualiza lista lateral e enriquece nome em receipts_json
    fail_gateway = False
    ok_1to1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
        json={"message_type": "text", "body": "Mensagem enviada ok"},
        headers=headers,
    )
    assert ok_1to1.status_code == 201
    assert ok_1to1.json()["status"] == "sent"

    ok_grp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
        json={"direction": "outbound", "message_type": "text", "body": "Mensagem grupo ok"},
        headers=headers,
    )
    assert ok_grp.status_code == 201
    assert ok_grp.json()["status"] == "sent"

    # Webhook de leitura 1:1
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "5511955554444@s.whatsapp.net",
                "message_ids": ["WA_CONV_META_1"],
                "status": "read",
                "receipt_type": "read",
                "timestamp": "2026-11-24T15:00:00Z",
            },
        },
    )
    # Webhook de leitura grupo sem `sender_name` -> list_group_messages enriquece via Contato (`Fernanda Cliente`)
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.message.receipt",
            "payload": {
                "instance_id": inst_id,
                "chat_jid": "120363888111222@g.us",
                "sender_jid": "5511955554444@s.whatsapp.net",
                "is_group": True,
                "message_ids": ["WA_CONV_META_2"],
                "status": "read",
                "receipt_type": "read",
                "timestamp": "2026-11-24T15:01:00Z",
            },
        },
    )

    threads_read = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/threads", headers=headers)
    ).json()
    assert threads_read[0]["last_message_direction"] == "outbound"
    assert threads_read[0]["last_message_status"] == "read"

    groups_read = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/groups", headers=headers)
    ).json()
    assert groups_read[0]["last_message_direction"] == "outbound"
    assert groups_read[0]["last_message_status"] == "read"

    g_msgs = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/conversa/groups/{group_id}/messages", headers=headers)
    ).json()
    last_g = g_msgs[-1]
    assert last_g["receipts_json"]["5511955554444@s.whatsapp.net"]["name"] == "Fernanda Cliente"


@pytest.mark.asyncio
async def test_conversa_friendly_slugs_lookup_dedup_and_rename(
    client: AsyncClient,
) -> None:
    """Valida geração única de slugs, lookup UUID/slug e regeneração no rename em Conversa."""
    workspace_id, headers = await _setup_workspace(client, "slugs")

    # 1. Pasta de favoritos: Obras Giga+ -> obras-giga e rename -> obras-estrategicas
    fav_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/favorites/folders",
        json={"name": "Obras Giga+", "target_type": "contact"},
        headers=headers,
    )
    assert fav_resp.status_code == 201
    fav = fav_resp.json()
    assert fav["slug"] == "obras-giga"

    grp_fav_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/favorites/folders",
        json={"name": "Diretoria Regional", "target_type": "group"},
        headers=headers,
    )
    assert grp_fav_resp.status_code == 201
    grp_fav = grp_fav_resp.json()
    assert grp_fav["slug"] == "diretoria-regional"

    # 2. Contatos: deduplicação -2 e fallback por telefone quando nome não gera slug
    c1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Ana Júlia Obras",
            "wa_identity": "5531999110011@s.whatsapp.net",
            "phone": "5531999110011",
            "channel": "whatsapp",
            "name_source": "manual",
        },
        headers=headers,
    )
    assert c1_resp.status_code == 201
    c1 = c1_resp.json()
    assert c1["slug"] == "ana-julia-obras"

    c2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Ana Júlia Obras",
            "wa_identity": "5531999110012@s.whatsapp.net",
            "phone": "5531999110012",
            "channel": "whatsapp",
            "name_source": "manual",
        },
        headers=headers,
    )
    assert c2_resp.status_code == 201
    assert c2_resp.json()["slug"] == "ana-julia-obras-2"

    c3_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "---",
            "wa_identity": "5531988887777@s.whatsapp.net",
            "phone": "5531988887777",
            "channel": "whatsapp",
            "name_source": "perfil",
        },
        headers=headers,
    )
    assert c3_resp.status_code == 201
    assert c3_resp.json()["slug"] == "5531988887777"

    # Lookup por slug e por UUID em contato + threads + pasta de favoritos
    assign_c = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/favorites/folders/{fav['id']}/items",
        json={"item_id": c1["id"]},
        headers=headers,
    )
    assert assign_c.status_code == 200

    th_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/threads",
        json={"contact_id": c1["id"], "channel": "whatsapp"},
        headers=headers,
    )
    assert th_resp.status_code == 201
    thread_data = th_resp.json()
    assert thread_data["contact_slug"] == "ana-julia-obras"
    assert thread_data["contact_favorite_folder_slug"] == "obras-giga"

    c_by_slug = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{c1['slug']}",
        headers=headers,
    )
    assert c_by_slug.status_code == 200
    assert c_by_slug.json()["id"] == c1["id"]

    c_threads_by_slug = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{c1['slug']}/threads",
        headers=headers,
    )
    assert c_threads_by_slug.status_code == 200
    assert len(c_threads_by_slug.json()) == 1

    fav_contacts_by_slug = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/favorites/folders/{fav['slug']}/contacts",
        headers=headers,
    )
    assert fav_contacts_by_slug.status_code == 200
    assert fav_contacts_by_slug.json()[0]["contact_slug"] == "ana-julia-obras"
    assert fav_contacts_by_slug.json()[0]["contact_favorite_folder_slug"] == "obras-giga"

    # Renomear contato e pasta de favoritos regenera slugs e invalida slug anterior do contato
    c_renamed = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{c1['id']}",
        json={"name": "Beatriz Souza Engenharia"},
        headers=headers,
    )
    assert c_renamed.status_code == 200
    assert c_renamed.json()["slug"] == "beatriz-souza-engenharia"

    old_contact = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/ana-julia-obras",
        headers=headers,
    )
    assert old_contact.status_code == 404

    fav_renamed = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/favorites/folders/{fav['id']}",
        json={"name": "Obras Estratégicas"},
        headers=headers,
    )
    assert fav_renamed.status_code == 200
    assert fav_renamed.json()["slug"] == "obras-estrategicas"

    # 3. Grupos WhatsApp: slug único, lookup via favorite_folder slug e regeneração no rename
    g1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        json={
            "group_jid": "120363999000111@g.us",
            "instance_name": "Comercial",
            "subject": "Plantão Obras Centro",
            "participant_count": 5,
            "is_monitored": True,
        },
        headers=headers,
    )
    assert g1_resp.status_code == 201
    g1 = g1_resp.json()
    assert g1["slug"] == "plantao-obras-centro"

    assign_g = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/favorites/folders/{grp_fav['id']}/items",
        json={"item_id": g1["id"]},
        headers=headers,
    )
    assert assign_g.status_code == 200

    groups_by_folder_slug = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups",
        params={"favorite_folder_id": grp_fav["slug"]},
        headers=headers,
    )
    assert groups_by_folder_slug.status_code == 200
    g_list = groups_by_folder_slug.json()
    assert len(g_list) == 1
    assert g_list[0]["slug"] == "plantao-obras-centro"
    assert g_list[0]["favorite_folder_slug"] == "diretoria-regional"

    g_renamed = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/conversa/groups/{g1['id']}",
        json={"subject": "Grupo Operação Norte"},
        headers=headers,
    )
    assert g_renamed.status_code == 200
    assert g_renamed.json()["slug"] == "grupo-operacao-norte"


@pytest.mark.asyncio
async def test_group_sender_stamp_profile_name_toggle_and_inbox_real_sender_name(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida carimbo *Nome do Perfil:* em grupos, toggle group_sender_stamp_enabled e sender_name real no Inbox."""
    from src.slices.auth.models import User
    from src.slices.conversa import service as conversa_service
    from src.slices.pessoas.models import PessoasPerson

    dispatches: list[dict[str, Any]] = []

    async def fake_dispatch(**kwargs: Any) -> tuple[str, str, str | None]:
        dispatches.append(dict(kwargs))
        return f"gw-{len(dispatches)}", "sent", None

    monkeypatch.setattr(conversa_service, "_dispatch_via_whatsapp_gateway", fake_dispatch)

    email = f"stamp_op_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Mauricio Silva"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Stamp WS", "slug": f"stamp-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    user_row = (await db_session.execute(select(User).where(User.email == email))).scalar_one()
    person = PessoasPerson(
        workspace_id=uuid.UUID(ws_id),
        user_id=user_row.id,
        code=1,
        name="Mauricio Silva Pessoa",
        slug="mauricio-silva-pessoa",
        profile_name="Mauricio UAI21",
        status="active",
        is_employee=True,
    )
    db_session.add(person)
    await db_session.commit()

    # 1. GET /agent/config retorna group_sender_stamp_enabled=True por padrão
    cfg_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/agent/config",
        headers=headers,
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["group_sender_stamp_enabled"] is True

    # 2. Cria grupo + envia texto, já carimbado (idempotência), imagem com legenda, imagem sem legenda e áudio
    g_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363888000111@g.us",
            "instance_name": "Comercial",
            "subject": "Equipe Comercial",
        },
        headers=headers,
    )
    assert g_res.status_code == 201
    gid = g_res.json()["id"]

    m_txt = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"body": "Bom dia equipe!"},
        headers=headers,
    )
    assert m_txt.status_code == 201, m_txt.text
    assert m_txt.json()["sender_name"] == "MAURICIO UAI21"
    assert m_txt.json()["body"] == "*MAURICIO UAI21:*\nBom dia equipe!"
    assert dispatches[-1]["text_body"] == "*MAURICIO UAI21:*\nBom dia equipe!"

    # Idempotente se corpo já vier prefixado
    m_idem = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"body": "*MAURICIO UAI21:*\nJá formatado"},
        headers=headers,
    )
    assert m_idem.status_code == 201
    assert m_idem.json()["body"] == "*MAURICIO UAI21:*\nJá formatado"

    # Imagem com legenda -> carimba legenda
    m_img_cap = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={
            "message_type": "image",
            "media_url": "https://cdn.local/foto.jpg",
            "body": "Foto da entrega",
        },
        headers=headers,
    )
    assert m_img_cap.status_code == 201
    assert m_img_cap.json()["body"] == "*MAURICIO UAI21:*\nFoto da entrega"

    # Imagem sem legenda e áudio -> NÃO força carimbo nem legenda
    m_img_empty = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"message_type": "image", "media_url": "https://cdn.local/foto2.jpg", "body": ""},
        headers=headers,
    )
    assert m_img_empty.status_code == 201
    assert m_img_empty.json()["body"] == "[image]"
    assert dispatches[-1]["text_body"] == ""

    m_audio = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"message_type": "audio", "media_url": "https://cdn.local/voz.ogg", "body": ""},
        headers=headers,
    )
    assert m_audio.status_code == 201
    assert m_audio.json()["body"] == "[audio]"
    assert dispatches[-1]["text_body"] == ""

    # 3. Fallback: remove profile_name -> usa PessoasPerson.name; remove person -> User.full_name
    person.profile_name = None
    await db_session.commit()
    m_pname = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"body": "Sem profile_name"},
        headers=headers,
    )
    assert m_pname.status_code == 201
    assert m_pname.json()["sender_name"] == "MAURICIO SILVA PESSOA"
    assert m_pname.json()["body"] == "*MAURICIO SILVA PESSOA:*\nSem profile_name"

    await db_session.delete(person)
    await db_session.commit()
    m_uname = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"body": "Sem pessoa"},
        headers=headers,
    )
    assert m_uname.status_code == 201
    assert m_uname.json()["sender_name"] == "Mauricio Silva"
    assert m_uname.json()["body"] == "*Mauricio Silva:*\nSem pessoa"

    # 4. Desativar group_sender_stamp_enabled envia texto limpo em grupos
    put_off = await client.put(
        f"/api/v1/workspaces/{ws_id}/conversa/agent/config",
        json={"group_sender_stamp_enabled": False},
        headers=headers,
    )
    assert put_off.status_code == 200
    assert put_off.json()["group_sender_stamp_enabled"] is False

    m_unstamped = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{gid}/messages",
        json={"body": "Sem carimbo"},
        headers=headers,
    )
    assert m_unstamped.status_code == 201
    assert m_unstamped.json()["sender_name"] == "Mauricio Silva"
    assert m_unstamped.json()["body"] == "Sem carimbo"
    assert dispatches[-1]["text_body"] == "Sem carimbo"

    # 5. Inbox 1:1 -> NÃO carimba texto no WhatsApp, mas grava sender_name real (sem 'Operador') e propaga na citação
    db_session.add(
        PessoasPerson(
            workspace_id=uuid.UUID(ws_id),
            user_id=user_row.id,
            code=2,
            name="Mauricio Completo",
            slug="mauricio-completo",
            profile_name="Mauricio Perfil",
            status="active",
            is_employee=True,
        )
    )
    await db_session.commit()

    ct_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={"name": "Cliente 1:1", "phone": "5531999990001", "wa_identity": "5531999990001"},
        headers=headers,
    )
    assert ct_res.status_code == 201
    th_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": ct_res.json()["id"], "channel": "whatsapp"},
        headers=headers,
    )
    assert th_res.status_code == 201
    tid = th_res.json()["id"]

    t_msg1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{tid}/messages",
        json={"body": "Olá cliente no Inbox"},
        headers=headers,
    )
    assert t_msg1.status_code == 201, t_msg1.text
    assert t_msg1.json()["sender_name"] == "MAURICIO PERFIL"
    assert t_msg1.json()["body"] == "Olá cliente no Inbox"
    assert dispatches[-1]["text_body"] == "Olá cliente no Inbox"

    t_reply = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{tid}/messages",
        json={"body": "Respondendo", "quoted_message_id": t_msg1.json()["id"]},
        headers=headers,
    )
    assert t_reply.status_code == 201
    assert t_reply.json()["quoted_sender_name"] == "MAURICIO PERFIL"


@pytest.mark.asyncio
async def test_conversa_group_send_restrictions_and_realtime_webhook(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida sync de is_announce/me_is_admin/is_participant, bloqueio 403 e tempo real via webhook."""
    import asyncio

    import httpx

    from src.slices.conversa.events_bus import clear_local_subscribers, subscribe_conversa_events

    clear_local_subscribers()

    gw_state: dict[str, Any] = {
        "is_announce": True,
        "me_is_admin": False,
        "is_participant": True,
        "send_forbidden": False,
        "send_calls": 0,
    }
    real_async_client = httpx.AsyncClient

    def _gw_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if request.method == "GET" and "/groups/" in url_str:
            return httpx.Response(
                200,
                json={
                    "jid": "120363420947227490@g.us",
                    "subject": "AVISOS - 2 LGND MA",
                    "participant_count": 2,
                    "is_announce": gw_state["is_announce"],
                    "me_is_admin": gw_state["me_is_admin"],
                    "is_participant": gw_state["is_participant"],
                    "participants": [
                        {
                            "jid": "559999990001@s.whatsapp.net",
                            "lid": "",
                            "phone": "559999990001",
                            "name": "Admin",
                            "is_admin": True,
                            "is_super_admin": True,
                            "is_me": False,
                        },
                        {
                            "jid": "559985383744@s.whatsapp.net",
                            "lid": "",
                            "phone": "559985383744",
                            "name": "M&M Representacoes",
                            "is_admin": gw_state["me_is_admin"],
                            "is_super_admin": False,
                            "is_me": True,
                        },
                    ],
                },
            )
        if request.method == "POST" and "/messages" in url_str:
            gw_state["send_calls"] += 1
            if gw_state["send_forbidden"]:
                return httpx.Response(
                    403,
                    json={
                        "error": "Somente administradores podem enviar mensagens neste grupo.",
                        "code": "admins_only",
                    },
                )
            return httpx.Response(201, json={"message_id": f"WA_GRP_{gw_state['send_calls']}"})
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(_gw_handler)

    class _PatchedClient(real_async_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)

    ws_id, headers = await _setup_workspace(client, "grp-restrict")

    inst_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "M&M Representacoes", "phone_number": "559985383744"},
        headers=headers,
    )
    assert inst_resp.status_code in (200, 201)
    inst_id = inst_resp.json()["id"]
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.instance.connected",
            "payload": {
                "instance_id": inst_id,
                "phone": "559985383744",
                "jid": "559985383744@s.whatsapp.net",
            },
        },
    )

    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": "120363420947227490@g.us",
            "instance_name": "M&M Representacoes",
            "subject": "AVISOS - 2 LGND MA",
            "participant_count": 2,
            "is_monitored": True,
        },
        headers=headers,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]
    assert grp_resp.json()["can_send_messages"] is True

    async def _fetch_group() -> dict[str, Any]:
        res = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups", headers=headers)
        assert res.status_code == 200, res.text
        matched = [g for g in res.json() if g["id"] == group_id]
        assert len(matched) == 1
        return matched[0]

    # 1. GET /participants sincroniza is_announce=True, me_is_admin=False -> can_send_messages=False
    parts_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/participants",
        headers=headers,
    )
    assert parts_resp.status_code == 200

    g_json = await _fetch_group()
    assert g_json["is_announce"] is True
    assert g_json["me_is_admin"] is False
    assert g_json["is_participant"] is True
    assert g_json["can_send_messages"] is False
    assert g_json["send_restriction_reason"] == "admins_only"

    # 2. Envio bloqueado com HTTP 403 sem chamar gateway
    send_blocked = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={"body": "Tentativa não-admin"},
        headers=headers,
    )
    assert send_blocked.status_code == 403
    assert gw_state["send_calls"] == 0

    # 3. Webhook whatsapp.group.updated promove instância a admin e emite SSE group.updated
    sub = subscribe_conversa_events(ws_id)
    ev_task = asyncio.create_task(anext(sub))
    await asyncio.sleep(0.02)
    try:
        wh_promote = await client.post(
            "/api/v1/whatsapp/webhook",
            json={
                "event": "whatsapp.group.updated",
                "payload": {
                    "instance_id": inst_id,
                    "group_jid": "120363420947227490@g.us",
                    "subject": "AVISOS - 2 LGND MA",
                    "participant_count": 2,
                    "is_announce": True,
                    "me_is_admin": True,
                    "is_participant": True,
                },
            },
        )
        assert wh_promote.status_code == 200
        sse_ev = await asyncio.wait_for(ev_task, timeout=2.0)
        assert sse_ev is not None
        assert sse_ev["type"] == "group.updated"
        assert sse_ev["data"]["can_send_messages"] is True
    finally:
        if not ev_task.done():
            ev_task.cancel()

    send_admin_ok = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={"body": "Aviso oficial do admin"},
        headers=headers,
    )
    assert send_admin_ok.status_code == 201, send_admin_ok.text
    assert gw_state["send_calls"] == 1

    # 4. Webhook marca saída da instância -> bloqueia com not_participant
    wh_leave = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group.updated",
            "payload": {
                "instance_id": inst_id,
                "group_jid": "120363420947227490@g.us",
                "is_participant": False,
                "me_is_admin": False,
            },
        },
    )
    assert wh_leave.status_code == 200

    grp_left = await _fetch_group()
    assert grp_left["can_send_messages"] is False
    assert grp_left["send_restriction_reason"] == "not_participant"

    send_left_blocked = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={"body": "Não participo mais"},
        headers=headers,
    )
    assert send_left_blocked.status_code == 403
    assert gw_state["send_calls"] == 1

    # 5. Fallback em voo: grupo liberado localmente, mas gateway responde 403 admins_only
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.group.updated",
            "payload": {
                "instance_id": inst_id,
                "group_jid": "120363420947227490@g.us",
                "is_announce": False,
                "me_is_admin": False,
                "is_participant": True,
            },
        },
    )
    gw_state["send_forbidden"] = True
    send_inflight_403 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={"body": "Mudou em voo"},
        headers=headers,
    )
    assert send_inflight_403.status_code == 403
    assert gw_state["send_calls"] == 2

    grp_after_403 = await _fetch_group()
    assert grp_after_403["is_announce"] is True
    assert grp_after_403["me_is_admin"] is False
    assert grp_after_403["can_send_messages"] is False


@pytest.mark.asyncio
async def test_message_short_code_and_by_ref_resolution(client: AsyncClient):
    """
    Valida a Tarefa 27F-REM:
    1. Mensagens 1:1 (inbound e outbound) e mensagens de grupo recebem `code` único no formato `MSG-XXXXXX`.
    2. `GET /conversa/messages/by-ref/{code_or_id}` resolve por código completo (`MSG-XXXXXX`),
       sufixo minúsculo (`xxxxxx`) e `UUID`, tanto para thread quanto para grupo.
    3. Isolamento multi-tenant impede leitura do código em outro workspace (`404`).
    4. Busca `q=MSG-XXXXXX` filtra corretamente em `threads/{id}/messages` e `groups/{id}/messages`.
    """
    import re

    ws_a, headers_a = await _setup_workspace(client, "msgref-a")
    ws_b, headers_b = await _setup_workspace(client, "msgref-b")

    # 1. Mensagens 1:1 (inbound + outbound)
    in_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/inbound",
        headers=headers_a,
        json={
            "channel": "whatsapp",
            "wa_identity": "5511999998888@s.whatsapp.net",
            "phone": "5511999998888",
            "profile_name": "Cliente Teste Ref",
            "body": "Mensagem inicial inbound",
            "external_id": "IN_MSG_REF_1",
        },
    )
    assert in_resp.status_code == 201, in_resp.text
    in_msg = in_resp.json()
    thread_id = in_msg["thread_id"]
    in_code = in_msg["code"]
    assert re.match(r"^MSG-[0-9A-F]{6,}$", in_code)

    out_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/threads/{thread_id}/messages",
        headers=headers_a,
        json={"message_type": "text", "body": "Resposta do operador"},
    )
    assert out_resp.status_code == 201, out_resp.text
    out_msg = out_resp.json()
    out_code = out_msg["code"]
    assert re.match(r"^MSG-[0-9A-F]{6,}$", out_code)
    assert out_code != in_code

    # 2. Mensagem de grupo
    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/groups",
        headers=headers_a,
        json={
            "group_jid": "120363000111222333@g.us",
            "instance_name": "inst-msgref",
            "subject": "Grupo Auditoria MSG",
            "participant_count": 3,
        },
    )
    assert grp_resp.status_code == 201, grp_resp.text
    group_id = grp_resp.json()["id"]

    gmsg_resp = await client.post(
        f"/api/v1/workspaces/{ws_a}/conversa/groups/{group_id}/messages",
        headers=headers_a,
        json={"body": "Mensagem no grupo com código"},
    )
    assert gmsg_resp.status_code == 201, gmsg_resp.text
    gmsg = gmsg_resp.json()
    gmsg_code = gmsg["code"]
    assert re.match(r"^MSG-[0-9A-F]{6,}$", gmsg_code)
    assert gmsg_code not in {in_code, out_code}

    # 3. Resolução por código completo, sufixo minúsculo e UUID (thread)
    by_code_t = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/messages/by-ref/{out_code}",
        headers=headers_a,
    )
    assert by_code_t.status_code == 200, by_code_t.text
    t_payload = by_code_t.json()
    assert t_payload["scope"] == "thread"
    assert t_payload["code"] == out_code
    assert t_payload["thread_id"] == thread_id
    assert re.match(r"^CNV-[0-9A-F]{4,}$", t_payload["thread_code"])
    assert t_payload["thread_message"]["id"] == out_msg["id"]
    assert t_payload["thread_message"]["code"] == out_code

    bare_t = out_code.replace("MSG-", "").lower()
    by_bare_t = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/messages/by-ref/{bare_t}",
        headers=headers_a,
    )
    assert by_bare_t.status_code == 200
    assert by_bare_t.json()["thread_message"]["id"] == out_msg["id"]

    by_uuid_t = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/messages/by-ref/{in_msg['id']}",
        headers=headers_a,
    )
    assert by_uuid_t.status_code == 200
    assert by_uuid_t.json()["code"] == in_code

    # 4. Resolução por código completo e UUID (grupo)
    by_code_g = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/messages/by-ref/{gmsg_code.lower()}",
        headers=headers_a,
    )
    assert by_code_g.status_code == 200, by_code_g.text
    g_payload = by_code_g.json()
    assert g_payload["scope"] == "group"
    assert g_payload["code"] == gmsg_code
    assert g_payload["group_id"] == group_id
    assert g_payload["group_subject"] == "Grupo Auditoria MSG"
    assert g_payload["group_message"]["id"] == gmsg["id"]

    # 5. Isolamento multi-tenant (404 em outro workspace) e código inexistente
    cross_resp = await client.get(
        f"/api/v1/workspaces/{ws_b}/conversa/messages/by-ref/{out_code}",
        headers=headers_b,
    )
    assert cross_resp.status_code == 404

    missing_resp = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/messages/by-ref/MSG-ZZZZZZ",
        headers=headers_a,
    )
    assert missing_resp.status_code == 404

    # 6. Filtro `q=MSG-XXXXXX` na listagem de mensagens 1:1 e de grupo
    t_search = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/threads/{thread_id}/messages",
        params={"q": out_code},
        headers=headers_a,
    )
    assert t_search.status_code == 200
    t_items = t_search.json()
    assert len(t_items) == 1
    assert t_items[0]["id"] == out_msg["id"]

    g_search = await client.get(
        f"/api/v1/workspaces/{ws_a}/conversa/groups/{group_id}/messages",
        params={"q": gmsg_code.lower()},
        headers=headers_a,
    )
    assert g_search.status_code == 200
    g_items = g_search.json()
    assert len(g_items) == 1
    assert g_items[0]["id"] == gmsg["id"]
















@pytest.mark.asyncio
async def test_group_messages_limit_returns_latest_in_chronological_order(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """`?limit=N` devolve só as N mensagens mais recentes, em ordem cronológica (polling e satélite — ZQW-9ZT)."""
    from datetime import UTC, datetime, timedelta

    from src.slices.conversa.models import ConversaWhatsAppGroup, ConversaWhatsAppGroupMessage

    ws_id, headers = await _setup_workspace(client, prefix="grp-limit")
    ws_uuid = uuid.UUID(ws_id)
    grp = ConversaWhatsAppGroup(workspace_id=ws_uuid, group_jid="120363000111222@g.us", instance_name="i", subject="G")
    db_session.add(grp)
    await db_session.flush()
    base = datetime.now(UTC) - timedelta(hours=1)
    for i in range(5):
        db_session.add(
            ConversaWhatsAppGroupMessage(
                workspace_id=ws_uuid,
                group_id=grp.id,
                sender_jid="1@s.whatsapp.net",
                sender_name="A",
                body=f"m{i}",
                created_at=base + timedelta(minutes=i),
            )
        )
    await db_session.commit()

    url = f"/api/v1/workspaces/{ws_id}/conversa/groups/{grp.id}/messages"
    full = await client.get(url, headers=headers)
    assert [m["body"] for m in full.json()] == ["m0", "m1", "m2", "m3", "m4"]
    tail = await client.get(url, params={"limit": 2}, headers=headers)
    assert tail.status_code == 200
    assert [m["body"] for m in tail.json()] == ["m3", "m4"]
    assert (await client.get(url, params={"limit": 0}, headers=headers)).status_code == 422
