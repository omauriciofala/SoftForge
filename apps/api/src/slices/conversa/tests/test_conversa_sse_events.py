import asyncio
import json
import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from src.slices.conversa.events_bus import (
    clear_local_subscribers,
    publish_conversa_event,
    subscribe_conversa_events,
)


async def _register_and_login(client: AsyncClient, prefix: str) -> dict[str, str]:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@softforge.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": f"User {prefix}"},
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    # Limpa o cookie jar para que chamadas subsequentes sem header testem autenticação de fato
    client.cookies.clear()
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _create_workspace(client: AsyncClient, headers: dict[str, str], name: str) -> str:
    res = await client.post(
        "/api/v1/workspaces",
        json={"name": name, "slug": f"ws-{uuid.uuid4().hex[:8]}"},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


@pytest.mark.asyncio
async def test_events_bus_workspace_isolation() -> None:
    """Eventos publicados em um workspace nunca devem vazar para assinantes de outro."""
    clear_local_subscribers()
    ws_a = str(uuid.uuid4())
    ws_b = str(uuid.uuid4())

    sub_a = subscribe_conversa_events(ws_a)
    sub_b = subscribe_conversa_events(ws_b)
    task_a = asyncio.create_task(anext(sub_a))
    task_b = asyncio.create_task(anext(sub_b))
    await asyncio.sleep(0.02)

    try:
        await publish_conversa_event(ws_a, "message.new", {"thread_id": "t-123"})
        ev_a = await asyncio.wait_for(task_a, timeout=2.0)
        assert ev_a is not None
        assert ev_a["type"] == "message.new"
        assert ev_a["workspace_id"] == ws_a
        assert ev_a["data"] == {"thread_id": "t-123"}

        with pytest.raises(TimeoutError):
            await asyncio.wait_for(task_b, timeout=0.15)
    finally:
        for t in (task_a, task_b):
            if not t.done():
                t.cancel()
                try:
                    await t
                except BaseException:
                    pass
        await sub_a.aclose()
        await sub_b.aclose()
        clear_local_subscribers()


@pytest.mark.asyncio
async def test_sse_endpoint_auth_rbac_and_handshake(client: AsyncClient) -> None:
    """Valida 401 sem auth, 403 fora do workspace e 200 text/event-stream com ready."""
    headers_owner = await _register_and_login(client, "sse_owner")
    headers_outsider = await _register_and_login(client, "sse_out")
    ws_id = await _create_workspace(client, headers_owner, "SSE Auth Org")

    unauth = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/events?once=true")
    assert unauth.status_code == 401

    forbidden = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/events?once=true",
        headers=headers_outsider,
    )
    assert forbidden.status_code == 403

    ok = await client.get(
        f"/api/v1/workspaces/{ws_id}/conversa/events?once=true",
        headers=headers_owner,
    )
    assert ok.status_code == 200
    assert ok.headers["content-type"].startswith("text/event-stream")
    assert ok.headers.get("x-accel-buffering") == "no"
    assert "event: ready" in ok.text
    assert ws_id in ok.text


@pytest.mark.asyncio
async def test_sse_endpoint_delivers_live_post_commit_event(client: AsyncClient) -> None:
    """Assinante SSE recebe evento lead.updated imediatamente após criação de lead via HTTP."""
    clear_local_subscribers()
    headers = await _register_and_login(client, "sse_live")
    ws_id = await _create_workspace(client, headers, "SSE Live Org")

    ct_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={
            "name": "Cliente SSE",
            "phone": "5511988887777",
            "wa_identity": "5511988887777@s.whatsapp.net",
        },
        headers=headers,
    )
    assert ct_res.status_code == 201, ct_res.text
    contact_id = str(ct_res.json()["id"])

    collected_lines: list[str] = []

    async def _consume_one_event() -> None:
        async with client.stream(
            "GET",
            f"/api/v1/workspaces/{ws_id}/conversa/events?max_events=1&timeout_seconds=5",
            headers=headers,
        ) as resp:
            assert resp.status_code == 200
            async for line in resp.aiter_lines():
                collected_lines.append(line)

    consumer = asyncio.create_task(_consume_one_event())
    await asyncio.sleep(0.08)

    lead_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/leads",
        json={"contact_id": contact_id, "title": "Lead SSE Tempo Real", "stage": "novo"},
        headers=headers,
    )
    assert lead_res.status_code == 201, lead_res.text
    lead_id = str(lead_res.json()["id"])

    await asyncio.wait_for(consumer, timeout=5.0)
    raw_stream = "\n".join(collected_lines)
    assert "event: ready" in raw_stream
    assert "event: lead.updated" in raw_stream
    assert lead_id in raw_stream

    data_lines = [ln[6:] for ln in collected_lines if ln.startswith("data: ")]
    parsed_payloads = [json.loads(item) for item in data_lines]
    assert any(p.get("lead_id") == lead_id and p.get("action") == "created" for p in parsed_payloads)
    clear_local_subscribers()


@pytest.mark.asyncio
async def test_whatsapp_history_sync_jwt_endpoint(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida endpoint JWT /whatsapp/instances/{id}/history-sync e delegação ao gateway."""
    headers = await _register_and_login(client, "hsync")
    ws_id = await _create_workspace(client, headers, "HistorySync Org")

    inst_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances",
        json={"name": "Instancia History"},
        headers=headers,
    )
    assert inst_res.status_code == 201, inst_res.text
    instance_id = str(inst_res.json()["id"])

    unauth = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/history-sync",
        json={"chat_jid": "5511999999999@s.whatsapp.net"},
    )
    assert unauth.status_code == 401

    invalid = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/history-sync",
        json={"chat_jid": "x", "count": 0},
        headers=headers,
    )
    assert invalid.status_code == 422

    captured: dict[str, Any] = {}

    class _FakeResp:
        status_code = 200
        text = '{"ok": true}'

        def json(self) -> dict[str, Any]:
            return {"ok": True, "requested_count": 25}

    orig_post = httpx.AsyncClient.post

    async def _fake_post(self: httpx.AsyncClient, url: Any, **kwargs: Any) -> Any:
        if "/api/sessions/" in str(url):
            captured["url"] = str(url)
            captured["json"] = kwargs.get("json")
            return _FakeResp()
        return await orig_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)

    ok = await client.post(
        f"/api/v1/workspaces/{ws_id}/whatsapp/instances/{instance_id}/history-sync",
        json={"chat_jid": "5511999999999@s.whatsapp.net", "count": 25},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["ok"] is True
    assert body["data"]["requested_count"] == 25
    assert captured["url"].endswith(f"/api/sessions/{instance_id}/history-sync")
    assert captured["json"] == {
        "chat_jid": "5511999999999@s.whatsapp.net",
        "count": 25,
    }
