from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.ai_providers.gateway import GatewayChatResult, GatewayTranscriptionResult
from src.slices.dev_tasks import service as dev_tasks_service
from src.slices.dev_tasks import whatsapp_channel
from src.slices.dev_tasks.models import (
    DEV_TASK_WA_DEFAULT_EVENTS,
    DevTaskStatus,
    DevTaskWhatsAppMessageLink,
)
from src.slices.dev_tasks.schemas import DevTaskCreate


async def _register_and_create_workspace(
    client: AsyncClient,
    email: str,
    ws_name: str,
) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Tester WA"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": ws_name},
        headers=headers,
    )
    assert ws.status_code == 201
    return headers, ws.json()["id"]


async def _create_wa_instance(
    client: AsyncClient,
    workspace_id: str,
    headers: dict[str, str],
    *,
    name: str = "Instancia Agêntico",
    enable_agentic: bool = True,
) -> dict[str, Any]:
    res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/whatsapp/instances",
        json={
            "name": name,
            "phone_number": "5511999990000",
            "enable_conversa": True,
            "enable_external_api": False,
            "enable_agentic": enable_agentic,
        },
        headers=headers,
    )
    assert res.status_code == 201
    return res.json()


@dataclass
class _FakeResp:
    status_code: int = 200
    _payload: dict[str, Any] | None = None
    text: str = '{"message_id": "gw_ext_msg_1"}'

    def json(self) -> dict[str, Any]:
        return self._payload or {"message_id": f"gw_ext_{uuid.uuid4().hex[:8]}"}


def _patch_gateway_send(monkeypatch: pytest.MonkeyPatch, sent_calls: list[dict[str, Any]]) -> None:
    orig_post = httpx.AsyncClient.post

    async def fake_post(self: httpx.AsyncClient, url: Any, *args: Any, **kwargs: Any) -> Any:
        url_str = str(url)
        if "/api/sessions/" in url_str:
            sent_calls.append({"url": url_str, "json": kwargs.get("json")})
            return _FakeResp(status_code=200, _payload={"message_id": f"gw_msg_{len(sent_calls)}"})
        return await orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)


@pytest.mark.asyncio
async def test_whatsapp_groups_crud_validation_rbac_and_tenant_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers_a, ws_a = await _register_and_create_workspace(
        client, f"owner_a_{uuid.uuid4().hex[:6]}@example.com", "WS Alpha"
    )
    headers_b, _ws_b = await _register_and_create_workspace(
        client, f"owner_b_{uuid.uuid4().hex[:6]}@example.com", "WS Beta"
    )

    inst = await _create_wa_instance(client, ws_a, headers_a, enable_agentic=True)

    # Valida JID sem @g.us -> 422
    bad_res = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups",
        json={"instance_id": inst["id"], "group_jid": "5511999999999", "group_name": "Invalido"},
        headers=headers_a,
    )
    assert bad_res.status_code == 422

    # Criação com sucesso
    create_res = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups",
        json={
            "instance_id": inst["id"],
            "group_jid": "120363000000000101@g.us",
            "group_name": "Operação Agêntico",
            "allowed_sender_phones": ["+55 (11) 98888-7777"],
            "memory_window_size": 15,
        },
        headers=headers_a,
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["group_jid"] == "120363000000000101@g.us"
    assert created["notify_events"] == list(DEV_TASK_WA_DEFAULT_EVENTS)
    assert created["allowed_sender_phones"] == ["5511988887777"]
    assert created["instance_enable_agentic"] is True

    # Duplicidade -> 409
    dup_res = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups",
        json={"instance_id": inst["id"], "group_jid": "120363000000000101@g.us"},
        headers=headers_a,
    )
    assert dup_res.status_code == 409

    # Isolamento multi-tenant -> 403
    tenant_res = await client.get(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups",
        headers=headers_b,
    )
    assert tenant_res.status_code == 403

    # Envio de teste grava link outbound_notification
    sent_calls: list[dict[str, Any]] = []
    _patch_gateway_send(monkeypatch, sent_calls)
    test_res = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups/{created['id']}/test",
        json={},
        headers=headers_a,
    )
    assert test_res.status_code == 200
    assert test_res.json()["ok"] is True
    assert len(sent_calls) == 1

    links = (
        await db_session.execute(
            select(DevTaskWhatsAppMessageLink).where(
                DevTaskWhatsAppMessageLink.group_id == uuid.UUID(created["id"])
            )
        )
    ).scalars().all()
    assert len(links) == 1
    assert links[0].direction == "outbound_notification"

    # Update & Delete
    patch_res = await client.patch(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups/{created['id']}",
        json={"group_name": "Agêntico Prod", "notify_events": ["review", "blocked"]},
        headers=headers_a,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["group_name"] == "Agêntico Prod"
    assert patch_res.json()["notify_events"] == ["review", "blocked"]

    del_res = await client.delete(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/whatsapp-groups/{created['id']}",
        headers=headers_a,
    )
    assert del_res.status_code == 204


@pytest.mark.asyncio
async def test_proactive_notifications_respect_events_and_enable_agentic(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, ws_id = await _register_and_create_workspace(
        client, f"notify_{uuid.uuid4().hex[:6]}@example.com", "WS Notify"
    )
    inst_on = await _create_wa_instance(client, ws_id, headers, name="WA On", enable_agentic=True)
    inst_off = await _create_wa_instance(client, ws_id, headers, name="WA Off", enable_agentic=False)

    await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/whatsapp-groups",
        json={
            "instance_id": inst_on["id"],
            "group_jid": "120363000000000001@g.us",
            "group_name": "Grupo On",
            "notify_events": ["planned", "review"],
        },
        headers=headers,
    )
    await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/whatsapp-groups",
        json={
            "instance_id": inst_off["id"],
            "group_jid": "120363000000000002@g.us",
            "group_name": "Grupo Off",
            "notify_events": ["planned", "review"],
        },
        headers=headers,
    )

    sent_calls: list[dict[str, Any]] = []
    _patch_gateway_send(monkeypatch, sent_calls)

    task = await dev_tasks_service.create_dev_task(
        db_session,
        uuid.UUID(ws_id),
        DevTaskCreate(title="Testar Notificações WhatsApp", initial_status="new"),
    )
    # "created" não está em notify_events -> 0 envios
    assert len(sent_calls) == 0

    res = await whatsapp_channel.dispatch_dev_task_whatsapp_notification(
        db_session,
        workspace_id=uuid.UUID(ws_id),
        event_type="planned",
        task_id=task.id,
    )
    assert res["sent"] == 1
    assert res["skipped"] == 1
    assert len(sent_calls) == 1
    assert sent_calls[0]["json"]["to"] == "120363000000000001@g.us"
    assert task.code in sent_calls[0]["json"]["message"]


@pytest.mark.asyncio
async def test_inbound_antilooop_from_me_whitelist_audio_reply_and_two_step_confirmation(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, ws_id = await _register_and_create_workspace(
        client, f"agentic_in_{uuid.uuid4().hex[:6]}@example.com", "WS Agentic In"
    )
    ws_uuid = uuid.UUID(ws_id)
    inst = await _create_wa_instance(client, ws_id, headers, enable_agentic=True)
    inst_uuid = uuid.UUID(inst["id"])

    grp_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/whatsapp-groups",
        json={
            "instance_id": inst["id"],
            "group_jid": "120363000000000101@g.us",
            "group_name": "Grupo Operação",
            "allowed_sender_phones": ["5511977776666"],
        },
        headers=headers,
    )
    assert grp_res.status_code == 201
    grp_uuid = uuid.UUID(grp_res.json()["id"])

    # Cria tarefa em 3. Plano para testar Reply e execução PTY em 2 passos
    task_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={"title": "Implementar feature X", "initial_status": "new"},
        headers=headers,
    )
    task_id = task_res.json()["id"]
    task_code = task_res.json()["code"]
    await client.post(f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/start-interview", headers=headers)
    await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/plan",
        json={
            "plan_markdown": "# Plano",
            "target_files": ["apps/api/a.py"],
            "acceptance_criteria": ["Critério 1"],
            "verification_command": "pytest -q",
        },
        headers=headers,
    )

    sent_calls: list[dict[str, Any]] = []
    _patch_gateway_send(monkeypatch, sent_calls)

    # Registra notificação prévia do bot para testar anti-loop e Reply
    db_session.add(
        DevTaskWhatsAppMessageLink(
            workspace_id=ws_uuid,
            group_id=grp_uuid,
            external_message_id="bot_notif_1",
            direction="outbound_notification",
            task_id=uuid.UUID(task_id),
            task_code=task_code,
            sender_key="bot",
        )
    )
    await db_session.flush()

    # 1) Eco do bot (external_id já existente) -> ignorado
    eco_res = await whatsapp_channel.process_agentic_whatsapp_group_message(
        db_session,
        workspace_id=ws_uuid,
        instance_id=inst_uuid,
        group_jid="120363000000000101@g.us",
        payload={
            "external_id": "bot_notif_1",
            "is_from_me": True,
            "content": "eco do bot",
        },
    )
    assert eco_res["status"] == "ignored"
    assert eco_res["reason"] == "bot_echo_or_already_processed"

    # 2) Remetente fora da whitelist -> ignorado
    unauth_res = await whatsapp_channel.process_agentic_whatsapp_group_message(
        db_session,
        workspace_id=ws_uuid,
        instance_id=inst_uuid,
        group_jid="120363000000000101@g.us",
        payload={
            "external_id": "in_unauth_1",
            "is_from_me": False,
            "sender_phone": "5511900001111",
            "sender_name": "Intruso",
            "content": "listar tarefas",
        },
    )
    assert unauth_res["status"] == "ignored"
    assert unauth_res["reason"] == "sender_not_authorized"

    # 3) Mock chat_complete + transcribe_audio + execute_dev_task
    captured_prompts: list[str] = []
    llm_queue: list[str] = []

    async def fake_chat_complete(session: AsyncSession, **kwargs: Any) -> GatewayChatResult:
        captured_prompts.append(kwargs.get("system_prompt") or "")
        content = llm_queue.pop(0) if llm_queue else json.dumps({"type": "final", "message": "Ok"})
        return GatewayChatResult(
            content=content,
            connection_id=uuid.uuid4(),
            provider_slug="openai",
            model_id="gpt-4o",
            prompt_tokens=10,
            completion_tokens=10,
            total_tokens=20,
            estimated_cost_usd=0.0,
            latency_ms=10,
        )

    async def fake_transcribe(session: AsyncSession, **kwargs: Any) -> GatewayTranscriptionResult:
        return GatewayTranscriptionResult(
            text="Quais tarefas estão abertas?",
            connection_id=uuid.uuid4(),
            provider_slug="groq",
            model_id="whisper-large-v3",
            audio_seconds=2.0,
            language="pt",
            estimated_cost_usd=0.0,
            latency_ms=15,
        )

    executed_refs: list[str] = []

    async def fake_execute_dev_task(session: AsyncSession, workspace_id: uuid.UUID, task_id: Any, req: Any, **kwargs: Any) -> Any:
        executed_refs.append(str(task_id))
        t = await dev_tasks_service.resolve_dev_task_by_ref(session, workspace_id, task_id)
        t.status = DevTaskStatus.IN_PROGRESS.value
        await session.flush()

        class _ExecRes:
            task = t
            session_id = "pty-test-1"
            agent_profile = req.agent_profile

        return _ExecRes()

    monkeypatch.setattr("src.slices.ai_providers.gateway.chat_complete", fake_chat_complete)
    monkeypatch.setattr("src.slices.ai_providers.gateway.transcribe_audio", fake_transcribe)
    monkeypatch.setattr("src.slices.dev_tasks.service.execute_dev_task", fake_execute_dev_task)

    # 3a) Áudio transcrito com tool_call list_dev_tasks + resposta final (is_from_me=True manual do dono!)
    llm_queue.extend(
        [
            json.dumps({"type": "tool_call", "tool": "list_dev_tasks", "arguments": {}}),
            json.dumps({"type": "final", "message": f"Temos a tarefa {task_code} em 3. Plano."}),
        ]
    )
    audio_res = await whatsapp_channel.process_agentic_whatsapp_group_message(
        db_session,
        workspace_id=ws_uuid,
        instance_id=inst_uuid,
        group_jid="120363000000000101@g.us",
        payload={
            "external_id": "in_audio_owner_1",
            "is_from_me": True,
            "sender_name": "Dono",
            "media_type": "audio",
            "media_data": "T2dnUw==",
            "media_mimetype": "audio/ogg",
        },
    )
    assert audio_res["status"] == "replied"
    assert task_code in sent_calls[-1]["json"]["message"]

    # 3b) Reply citando bot_notif_1 pedindo para executar -> guarda de confirmação (não executa na hora!)
    llm_queue.append(
        json.dumps(
            {
                "type": "tool_call",
                "tool": "execute_dev_task",
                "arguments": {"task_ref": task_code, "agent_profile": "agy"},
            }
        )
    )
    step1_res = await whatsapp_channel.process_agentic_whatsapp_group_message(
        db_session,
        workspace_id=ws_uuid,
        instance_id=inst_uuid,
        group_jid="120363000000000101@g.us",
        payload={
            "external_id": "in_reply_exec_1",
            "is_from_me": False,
            "sender_phone": "5511977776666",
            "sender_name": "Operador",
            "content": "Pode executar essa tarefa agora",
            "quoted_message_id": "bot_notif_1",
        },
    )
    assert step1_res["status"] == "replied"
    assert step1_res["pending_confirmation"] is True
    assert task_code in captured_prompts[-1]
    assert "Confirmação necessária" in sent_calls[-1]["json"]["message"]
    assert len(executed_refs) == 0

    # 3c) Confirmação "sim" do mesmo remetente -> executa PTY!
    step2_res = await whatsapp_channel.process_agentic_whatsapp_group_message(
        db_session,
        workspace_id=ws_uuid,
        instance_id=inst_uuid,
        group_jid="120363000000000101@g.us",
        payload={
            "external_id": "in_confirm_exec_2",
            "is_from_me": False,
            "sender_phone": "5511977776666",
            "sender_name": "Operador",
            "content": "sim",
        },
    )
    assert step2_res["status"] == "replied"
    assert step2_res["reason"] == "confirmation_executed"
    assert executed_refs == [task_code]
    assert "Ação confirmada e executada" in sent_calls[-1]["json"]["message"]
