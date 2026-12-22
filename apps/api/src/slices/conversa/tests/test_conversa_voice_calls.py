"""Testes de integração das chamadas de voz WhatsApp 1:1 (toggle, RBAC, trava otimista, SSE, IA 2 passos e reconciliação)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.conversa.events_bus import clear_local_subscribers
from src.slices.conversa.models import ConversaCall, ConversaThreadMessage
from src.slices.whatsapp.models import WhatsAppInstance


async def _register_and_login(client: AsyncClient, prefix: str) -> tuple[dict[str, str], str, str]:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@softforge.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": f"Op {prefix}"},
    )
    assert reg.status_code == 201, reg.text
    user_id = str(reg.json()["id"])
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, user_id, email


async def _create_workspace(client: AsyncClient, headers: dict[str, str], name: str) -> str:
    res = await client.post(
        "/api/v1/workspaces",
        json={"name": name, "slug": f"ws-{uuid.uuid4().hex[:8]}"},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


async def _add_member(
    client: AsyncClient,
    owner_headers: dict[str, str],
    ws_id: str,
    email: str,
    role: str = "member",
) -> None:
    res = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": email, "role": role},
        headers=owner_headers,
    )
    assert res.status_code in (200, 201), res.text


async def _setup_connected_voice_instance(
    client: AsyncClient,
    db_session: AsyncSession,
    headers: dict[str, str],
    ws_id: str,
    *,
    enable_voice_calls: bool = True,
) -> str:
    res = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={
            "name": "Instancia Voz",
            "settings": {
                "enable_voice_calls": enable_voice_calls,
                "reject_calls": False,
            },
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    inst_id = uuid.UUID(res.json()["id"])
    inst = (await db_session.execute(select(WhatsAppInstance).where(WhatsAppInstance.id == inst_id))).scalar_one()
    inst.status = "connected"
    inst.phone_number = "5511999990001"
    await db_session.commit()
    return str(inst_id)


async def _create_contact_and_thread(
    client: AsyncClient,
    headers: dict[str, str],
    ws_id: str,
    phone: str = "5511988881111",
) -> tuple[str, str]:
    ct = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Cliente Voz",
            "phone": phone,
            "wa_identity": f"{phone}@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct.status_code == 201, ct.text
    contact_id = str(ct.json()["id"])

    th = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": contact_id, "channel": "whatsapp"},
        headers=headers,
    )
    assert th.status_code in (200, 201), th.text
    return contact_id, str(th.json()["id"])


def _patch_gateway_http(monkeypatch: pytest.MonkeyPatch, calls_log: list[tuple[str, str, Any]], live_calls: list[dict[str, Any]] | None = None) -> None:
    orig_post = httpx.AsyncClient.post
    orig_get = httpx.AsyncClient.get

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict[str, Any]:
            return self._payload

    async def _fake_post(self: httpx.AsyncClient, url: Any, **kwargs: Any) -> Any:
        u = str(url)
        if "/api/sessions/" in u:
            body = kwargs.get("json") or {}
            calls_log.append(("POST", u, body))
            if u.endswith("/calls/outbound"):
                return _FakeResp(
                    200,
                    {
                        "call_id": f"WA_OUT_{uuid.uuid4().hex[:8]}",
                        "peer_jid": f"{body.get('to')}@s.whatsapp.net" if "@" not in str(body.get("to")) else body.get("to"),
                        "peer_phone": "5511988881111",
                        "state": "ringing",
                        "sdp_answer": "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\n" if body.get("sdp_offer") else "",
                    },
                )
            if u.endswith("/accept"):
                return _FakeResp(
                    200,
                    {
                        "call_id": u.split("/")[-2],
                        "state": "connecting",
                        "sdp_answer": "v=0\r\no=- 2 2 IN IP4 127.0.0.1\r\n" if body.get("sdp_offer") else "",
                    },
                )
            if u.endswith("/sdp"):
                return _FakeResp(
                    200,
                    {
                        "call_id": u.split("/")[-2],
                        "sdp_answer": "v=0\r\no=- 3 3 IN IP4 127.0.0.1\r\n",
                    },
                )
            return _FakeResp(200, {"ok": True, "state": "ended", "muted": body.get("muted", False)})
        return await orig_post(self, url, **kwargs)

    async def _fake_get(self: httpx.AsyncClient, url: Any, **kwargs: Any) -> Any:
        u = str(url)
        if u.endswith("/api/calls"):
            calls_log.append(("GET", u, None))
            return _FakeResp(200, {"calls": live_calls or []})
        if u.endswith("/api/sessions"):
            return _FakeResp(200, {"sessions": {}})
        return await orig_get(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)


@pytest.mark.asyncio
async def test_voice_calls_settings_mutual_exclusion_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gw_log: list[tuple[str, str, Any]] = []
    _patch_gateway_http(monkeypatch, gw_log)

    owner_h, _, _ = await _register_and_login(client, "vc_owner")
    viewer_h, _, viewer_email = await _register_and_login(client, "vc_viewer")
    outsider_h, _, _ = await _register_and_login(client, "vc_out")
    ws_id = await _create_workspace(client, owner_h, "Voice RBAC Org")
    await _add_member(client, owner_h, ws_id, viewer_email, role="viewer")

    # Conflito 422 quando enable_voice_calls=true e reject_calls=true juntos
    conflict = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={
            "name": "Instancia Invalida",
            "settings": {"enable_voice_calls": True, "reject_calls": True},
        },
        headers=owner_h,
    )
    assert conflict.status_code == 422, conflict.text

    # Padrão de enable_voice_calls é false
    default_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Instancia Default"},
        headers=owner_h,
    )
    assert default_res.status_code == 201, default_res.text
    assert default_res.json()["settings"]["enable_voice_calls"] is False

    # RBAC nas rotas de chamadas
    unauth = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/calls")
    assert unauth.status_code == 401
    assert (await client.get(f"/api/v1/workspaces/{ws_id}/conversa/calls", headers=outsider_h)).status_code == 403
    assert (await client.get(f"/api/v1/workspaces/{ws_id}/conversa/calls", headers=viewer_h)).status_code == 403

    # Outbound bloqueado quando enable_voice_calls=false (mesmo conectado)
    inst_id = uuid.UUID(default_res.json()["id"])
    inst = (await db_session.execute(select(WhatsAppInstance).where(WhatsAppInstance.id == inst_id))).scalar_one()
    inst.status = "connected"
    await db_session.commit()
    _, thread_id = await _create_contact_and_thread(client, owner_h, ws_id)

    disabled = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/outbound",
        json={"thread_id": thread_id},
        headers=owner_h,
    )
    assert disabled.status_code == 409, disabled.text


@pytest.mark.asyncio
async def test_inbound_call_optimistic_lock_sse_snapshot_and_lid_tolerance(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_local_subscribers()
    gw_log: list[tuple[str, str, Any]] = []
    _patch_gateway_http(monkeypatch, gw_log)

    op1_h, _, _ = await _register_and_login(client, "vc_op1")
    op2_h, _, op2_email = await _register_and_login(client, "vc_op2")
    ws_id = await _create_workspace(client, op1_h, "Voice Inbound Org")
    await _add_member(client, op1_h, ws_id, op2_email, role="member")
    inst_id = await _setup_connected_voice_instance(client, db_session, op1_h, ws_id, enable_voice_calls=True)
    _, thread_id = await _create_contact_and_thread(client, op1_h, ws_id, phone="5511977772222")

    # Webhook de chamada entrante com @lid sem telefone (Lição #6 DeskVoice)
    wh_lid = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.call.offer",
            "payload": {
                "instance_id": inst_id,
                "call_id": "WA_IN_LID_1",
                "peer_jid": "123456789012345@lid",
                "peer_phone": "",
                "media": "audio",
            },
        },
    )
    assert wh_lid.status_code == 200, wh_lid.text

    # SSE emite call.snapshot com a chamada tocando mesmo com once=true
    sse = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/events?once=true", headers=op1_h)
    assert sse.status_code == 200
    assert "event: ready" in sse.text
    assert "event: call.snapshot" in sse.text
    assert "WA_IN_LID_1" in sse.text

    # Webhook de chamada entrante vinculada ao contato conhecido
    wh = await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.call.offer",
            "payload": {
                "instance_id": inst_id,
                "call_id": "WA_IN_1",
                "peer_jid": "5511977772222@s.whatsapp.net",
                "peer_phone": "5511977772222",
                "media": "audio",
            },
        },
    )
    assert wh.status_code == 200, wh.text

    calls_list = (await client.get(f"/api/v1/workspaces/{ws_id}/conversa/calls?active_only=true", headers=op1_h)).json()
    call_row = next(c for c in calls_list if c["whatsapp_call_id"] == "WA_IN_1")
    call_id = call_row["id"]
    assert call_row["thread_id"] == thread_id

    # Op1 atende com SDP offer (ordem SDP -> Accept no gateway)
    acc1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/{call_id}/accept",
        json={"sdp_offer": "v=0\r\no=- 10 10 IN IP4 127.0.0.1\r\n"},
        headers=op1_h,
    )
    assert acc1.status_code == 200, acc1.text
    assert acc1.json()["sdp_answer"].startswith("v=0")

    # Op2 tenta atender a mesma chamada -> 409 trava otimista
    acc2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/{call_id}/accept",
        json={"sdp_offer": "v=0\r\no=- 20 20 IN IP4 127.0.0.1\r\n"},
        headers=op2_h,
    )
    assert acc2.status_code == 409, acc2.text

    # Gateway informa active e depois terminated com telemetria RX/TX
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.call.accepted",
            "payload": {"instance_id": inst_id, "call_id": "WA_IN_1", "state": "active"},
        },
    )
    await client.post(
        "/api/v1/whatsapp/webhook",
        json={
            "event": "whatsapp.call.terminated",
            "payload": {
                "instance_id": inst_id,
                "call_id": "WA_IN_1",
                "end_reason": "user_ended",
                "duration_ms": 134000,
                "telemetry": {"rx_packets": 42, "tx_packets": 40, "rx_nonzero_samples": 12000},
            },
        },
    )

    ended = (await client.get(f"/api/v1/workspaces/{ws_id}/conversa/calls", headers=op1_h)).json()
    target_ended = next(c for c in ended if c["id"] == call_id)
    assert target_ended["status"] == "ended"
    assert target_ended["duration_seconds"] == 134
    assert target_ended["telemetry"]["rx_packets"] == 42

    tl_msgs = (
        await db_session.execute(
            select(ConversaThreadMessage).where(ConversaThreadMessage.thread_id == uuid.UUID(thread_id))
        )
    ).scalars().all()
    assert any("Chamada de voz atendida · 02:14" in m.body for m in tl_msgs)
    clear_local_subscribers()


@pytest.mark.asyncio
async def test_outbound_busy_lock_ai_two_step_handoff_and_reconcile(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gw_log: list[tuple[str, str, Any]] = []
    _patch_gateway_http(monkeypatch, gw_log, live_calls=[])

    op_h, _, _ = await _register_and_login(client, "vc_ai_op")
    ws_id = await _create_workspace(client, op_h, "Voice AI Handoff Org")
    await _setup_connected_voice_instance(client, db_session, op_h, ws_id, enable_voice_calls=True)
    _, thread_id = await _create_contact_and_thread(client, op_h, ws_id, phone="5511966663333")

    # 1) Outbound + SDP + Mute + trava de 1 chamada ativa por operador
    out1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/outbound",
        json={"thread_id": thread_id, "sdp_offer": "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\n"},
        headers=op_h,
    )
    assert out1.status_code == 201, out1.text
    call1_id = out1.json()["call"]["id"]
    assert out1.json()["sdp_answer"].startswith("v=0")

    sdp_re = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/{call1_id}/sdp",
        json={"sdp_offer": "v=0\r\no=- 9 9 IN IP4 127.0.0.1\r\n"},
        headers=op_h,
    )
    assert sdp_re.status_code == 200, sdp_re.text

    mute_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/{call1_id}/mute",
        json={"muted": True},
        headers=op_h,
    )
    assert mute_res.status_code == 200 and mute_res.json()["muted"] is True

    # Coloca call1 em active e garante bloqueio 409 ao tentar abrir segunda chamada
    c1 = (await db_session.execute(select(ConversaCall).where(ConversaCall.id == uuid.UUID(call1_id)))).scalar_one()
    c1.status = "active"
    await db_session.commit()

    busy_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/outbound",
        json={"thread_id": thread_id},
        headers=op_h,
    )
    assert busy_res.status_code == 409, busy_res.text

    # 2) Fluxo IA 2 passos: cria oferta -> bloqueia sem confirmação -> bloqueia sem reply -> libera após reply
    offer = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/offers",
        json={
            "thread_id": thread_id,
            "reason": "Dúvida técnica complexa sobre orçamento",
            "summary": "Cliente pediu ligação para fechar proposta.",
            "send_message": True,
            "ttl_minutes": 15,
        },
        headers=op_h,
    )
    assert offer.status_code == 201, offer.text
    offer_id = offer.json()["id"]

    # Sem confirmação explícita -> 400
    no_conf = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/offers/{offer_id}/confirm",
        json={"customer_confirmed": False},
        headers=op_h,
    )
    assert no_conf.status_code == 400

    # Exigindo resposta do cliente sem inbound posterior -> 409
    no_reply = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/offers/{offer_id}/confirm",
        json={"customer_confirmed": True, "require_customer_reply": True},
        headers=op_h,
    )
    assert no_reply.status_code == 409

    # Simula resposta inbound do cliente após a oferta
    inbound = ConversaThreadMessage(
        workspace_id=uuid.UUID(ws_id),
        thread_id=uuid.UUID(thread_id),
        direction="inbound",
        sender_type="contact",
        message_type="text",
        body="Pode ligar sim!",
        status="delivered",
    )
    db_session.add(inbound)
    await db_session.commit()

    handoff = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/offers/{offer_id}/confirm",
        json={
            "customer_confirmed": True,
            "confirmation_evidence": "Pode ligar sim!",
            "require_customer_reply": True,
        },
        headers=op_h,
    )
    assert handoff.status_code == 201, handoff.text
    handoff_id = handoff.json()["id"]
    assert handoff.json()["status"] == "handoff_pending"
    assert handoff.json()["direction"] == "ai_handoff"

    # 3) Reconciliação fecha call1 (active sem estar no gateway) como gateway_restarted, preservando handoff_pending
    rec = await client.post(f"/api/v1/workspaces/{ws_id}/conversa/calls/reconcile", headers=op_h)
    assert rec.status_code == 200, rec.text
    assert call1_id in rec.json()["reconciled_ids"]
    assert handoff_id not in rec.json()["reconciled_ids"]

    # Operador agora livre assume handoff IA e dispara discagem no gateway
    take = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/{handoff_id}/accept",
        json={"sdp_offer": "v=0\r\no=- 7 7 IN IP4 127.0.0.1\r\n"},
        headers=op_h,
    )
    assert take.status_code == 200, take.text
    assert take.json()["call"]["whatsapp_call_id"].startswith("WA_OUT_")
    assert take.json()["sdp_answer"].startswith("v=0")


@pytest.mark.asyncio
async def test_agent_voice_call_policy_mcp_two_step_and_lab_simulation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from src.core.errors import AppException
    from src.slices.conversa.mcp import execute_slice_tool

    owner_h, _, _ = await _register_and_login(client, "vc_mcp_owner")
    ws_id = await _create_workspace(client, owner_h, "Voice MCP Org")
    ws_uuid = uuid.UUID(ws_id)
    _, thread_id = await _create_contact_and_thread(client, owner_h, ws_id, phone="5511955554444")

    # 1) Tool bloqueada enquanto voice_call_tool_enabled=false (padrão)
    cfg_default = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/agent/config", headers=owner_h)
    assert cfg_default.status_code == 200
    assert cfg_default.json()["voice_call_tool_enabled"] is False
    assert cfg_default.json()["voice_call_require_customer_reply"] is True

    with pytest.raises(AppException) as exc_disabled:
        await execute_slice_tool(
            "offer_conversa_voice_call",
            {"thread_ref": thread_id, "reason": "Negociação final"},
            db_session,
            ws_uuid,
        )
    assert exc_disabled.value.status_code == 409
    assert exc_disabled.value.code == "VOICE_CALL_TOOL_DISABLED"

    # 2) Atualiza política de voz via PUT /conversa/agent/config
    upd = await client.put(
        f"/api/v1/workspaces/{ws_id}/conversa/agent/config",
        json={
            "voice_call_tool_enabled": True,
            "voice_call_require_customer_reply": True,
            "voice_call_offer_ttl_minutes": 10,
            "voice_call_offer_prompt": "Quer que um consultor te ligue agora pelo WhatsApp?",
            "voice_call_trigger_keywords": ["ligar", "ligação", "voz"],
        },
        headers=owner_h,
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["voice_call_tool_enabled"] is True
    assert upd.json()["voice_call_offer_ttl_minutes"] == 10
    db_session.expire_all()

    # 3) Fluxo MCP em 2 passos: offer -> bloqueio sem inbound -> libera após inbound
    offer_res = await execute_slice_tool(
        "offer_conversa_voice_call",
        {
            "thread_ref": thread_id,
            "reason": "Tirar dúvida de implantação",
            "summary": "Cliente quer alinhar prazo de entrega.",
            "send_message": True,
        },
        db_session,
        ws_uuid,
    )
    assert "structuredContent" in offer_res
    offer_id = offer_res["structuredContent"]["offer"]["id"]

    with pytest.raises(AppException) as exc_reply:
        await execute_slice_tool(
            "request_conversa_voice_call",
            {
                "offer_id": offer_id,
                "customer_confirmed": True,
                "confirmation_evidence": "ok",
            },
            db_session,
            ws_uuid,
        )
    assert exc_reply.value.status_code == 409
    assert exc_reply.value.code == "CUSTOMER_REPLY_REQUIRED"

    # Insere mensagem inbound posterior à oferta
    inbound = ConversaThreadMessage(
        workspace_id=ws_uuid,
        thread_id=uuid.UUID(thread_id),
        direction="inbound",
        sender_type="contact",
        message_type="text",
        body="Sim, pode ligar agora!",
        status="delivered",
    )
    db_session.add(inbound)
    await db_session.commit()

    handoff_res = await execute_slice_tool(
        "request_conversa_voice_call",
        {
            "offer_id": offer_id,
            "customer_confirmed": True,
            "confirmation_evidence": "Sim, pode ligar agora!",
        },
        db_session,
        ws_uuid,
    )
    handoff_call = handoff_res["structuredContent"]["call"]
    assert handoff_call["status"] == "handoff_pending"
    assert handoff_call["direction"] == "ai_handoff"

    # 4) Simulação no Laboratório valida oferta e confirmação
    lab_offer = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/agent/lab/runs",
        json={
            "persona_name": "Lead Técnico",
            "scenario_prompt": "Pedido de ligação",
            "customer_message": "Vocês podem me ligar para explicar?",
        },
        headers=owner_h,
    )
    assert lab_offer.status_code == 201, lab_offer.text
    assert lab_offer.json()["extracted_ficha"]["voice_call_action"] == (
        "offer_conversa_voice_call (pending_confirmation)"
    )
    assert "Quer que um consultor te ligue agora pelo WhatsApp?" in lab_offer.json()["agent_reply"]

    lab_confirm = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/agent/lab/runs",
        json={
            "persona_name": "Lead Técnico",
            "scenario_prompt": "Confirmação de ligação",
            "customer_message": "Sim, pode ligar agora!",
        },
        headers=owner_h,
    )
    assert lab_confirm.status_code == 201, lab_confirm.text
    assert lab_confirm.json()["extracted_ficha"]["voice_call_action"] == (
        "request_conversa_voice_call (handoff_pending)"
    )


@pytest.mark.asyncio
async def test_voice_calls_diagnostics_healthy_and_warnings(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_h, _, _ = await _register_and_login(client, "diag_owner")
    ws_id = await _create_workspace(client, owner_h, "WS Diag")
    inst_id = await _setup_connected_voice_instance(
        client, db_session, owner_h, ws_id, enable_voice_calls=True
    )

    state: dict[str, Any] = {
        "mode": "healthy",
        "config_pushed": False,
    }

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            assert url.endswith("/api/calls/diagnostics")
            if state["mode"] == "offline":
                raise httpx.ConnectError("offline")
            if state["mode"] == "no_udp":
                return httpx.Response(
                    200,
                    json={
                        "webrtc_udp_port": 0,
                        "webrtc_public_ips": [],
                        "stun_urls": [],
                        "udp_configured": False,
                        "public_ip_configured": False,
                        "sessions": [
                            {
                                "instance_id": inst_id,
                                "connected": True,
                                "logged_in": True,
                                "enable_voice_calls": False,
                                "reject_calls": False,
                                "active_calls": 0,
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "webrtc_udp_port": 34790,
                    "webrtc_public_ips": ["203.0.113.10"],
                    "stun_urls": ["stun:stun.l.google.com:19302"],
                    "udp_configured": True,
                    "public_ip_configured": True,
                    "sessions": [
                        {
                            "instance_id": inst_id,
                            "connected": True,
                            "logged_in": True,
                            "enable_voice_calls": False,
                            "reject_calls": False,
                            "active_calls": 0,
                        }
                    ],
                },
            )

        async def post(self, url: str, json: Any = None) -> httpx.Response:
            _ = json
            if url.endswith(f"/api/sessions/{inst_id}/config"):
                state["config_pushed"] = True
                return httpx.Response(200, json={"ok": True})
            return httpx.Response(404, json={"error": "not found"})

    monkeypatch.setattr("src.slices.conversa.calls_service.httpx.AsyncClient", FakeAsyncClient)
    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", FakeAsyncClient)

    # 1) Saudável (e auto-sincroniza config se gateway estava com enable_voice_calls=False)
    res_ok = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/diagnostics",
        headers=owner_h,
    )
    assert res_ok.status_code == 200, res_ok.text
    body = res_ok.json()
    assert body["gateway_reachable"] is True
    assert body["udp_configured"] is True
    assert body["public_ip_configured"] is True
    assert body["voice_ready"] is True
    assert body["webrtc_udp_port"] == 34790
    assert body["webrtc_public_ips"] == ["203.0.113.10"]
    assert body["warnings"] == []
    assert state["config_pushed"] is True
    assert body["instances"][0]["gateway_voice_enabled"] is True
    assert body["instances"][0]["ready"] is True

    # 2) Sem UDP / IP público
    state["mode"] = "no_udp"
    res_no_udp = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/diagnostics",
        headers=owner_h,
    )
    assert res_no_udp.status_code == 200
    body_no_udp = res_no_udp.json()
    assert body_no_udp["voice_ready"] is False
    assert body_no_udp["udp_configured"] is False
    assert any("WEBRTC_UDP_PORT" in w for w in body_no_udp["warnings"])
    assert any("WEBRTC_PUBLIC_IP" in w for w in body_no_udp["warnings"])

    # 3) Gateway offline
    state["mode"] = "offline"
    res_off = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/diagnostics",
        headers=owner_h,
    )
    assert res_off.status_code == 200
    body_off = res_off.json()
    assert body_off["gateway_reachable"] is False
    assert body_off["voice_ready"] is False
    assert any("inacessível" in w for w in body_off["warnings"])


@pytest.mark.asyncio
async def test_outbound_call_pushes_config_before_dial(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_h, _, _ = await _register_and_login(client, "sync_dial")
    ws_id = await _create_workspace(client, owner_h, "WS Sync Dial")
    inst_id = await _setup_connected_voice_instance(
        client, db_session, owner_h, ws_id, enable_voice_calls=True
    )
    _, thread_id = await _create_contact_and_thread(
        client, owner_h, ws_id, phone="5511988887777"
    )

    call_order: list[str] = []

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, json: Any = None) -> httpx.Response:
            _ = json
            if url.endswith(f"/api/sessions/{inst_id}/config"):
                call_order.append("config")
                assert json["enable_voice_calls"] is True
                return httpx.Response(200, json={"ok": True})
            if url.endswith(f"/api/sessions/{inst_id}/calls/outbound"):
                call_order.append("outbound")
                return httpx.Response(
                    200,
                    json={
                        "call_id": "WA-SYNC-1",
                        "peer_jid": "5511988887777@s.whatsapp.net",
                        "peer_phone": "5511988887777",
                        "sdp_answer": "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\n",
                    },
                )
            return httpx.Response(404, json={"error": "not found"})

    monkeypatch.setattr("src.slices.conversa.calls_service.httpx.AsyncClient", FakeAsyncClient)
    monkeypatch.setattr("src.slices.whatsapp.service.httpx.AsyncClient", FakeAsyncClient)

    res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/calls/outbound",
        json={"thread_id": thread_id, "instance_id": inst_id, "sdp_offer": "v=0\r\ntest-offer\r\n"},
        headers=owner_h,
    )
    assert res.status_code == 201, res.text
    assert call_order == ["config", "outbound"]

