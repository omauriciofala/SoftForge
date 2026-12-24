"""Testes automatizados da fatia `design_studio` (`/api/v1/design-mode/*`)."""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import create_access_token
from src.core.security import get_password_hash as hash_password
from src.slices.auth.models import User
from src.slices.design_studio import dev_bridge_router as router_mod


@pytest.mark.asyncio
async def test_design_mode_returns_404_in_production(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert test_workspace["id"]
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    res_status = await client.get("/api/v1/design-mode/status", headers=auth_headers)
    assert res_status.status_code == 404

    res_apply = await client.post(
        "/api/v1/design-mode/apply-batch",
        headers=auth_headers,
        json={
            "mutations": [
                {
                    "loc": "src/features/home/HomeView.tsx:10:4",
                    "kind": "text",
                    "newValue": "Novo",
                }
            ]
        },
    )
    assert res_apply.status_code == 404


@pytest.mark.asyncio
async def test_design_mode_forbids_non_admin_user(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    plain_user = User(
        id=uuid.uuid4(),
        email=f"design-member-{uuid.uuid4().hex[:8]}@example.com",
        full_name="Usuário Comum",
        hashed_password=hash_password("TestPass123!"),
        is_active=True,
        is_superuser=False,
    )
    db_session.add(plain_user)
    await db_session.commit()

    token = create_access_token({"sub": str(plain_user.id)})
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.get("/api/v1/design-mode/status", headers=headers)
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_design_mode_endpoints_forward_to_bridge_for_owner(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert test_workspace["id"]
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")

    calls: list[dict] = []

    async def fake_bridge(payload: dict, timeout: float = 15.0) -> dict:
        calls.append({"payload": payload, "timeout": timeout})
        action = payload["action"]
        if action == "status":
            return {
                "ok": True,
                "head_sha": "abc1234",
                "head_subject": "ui(design): ajuste teste",
                "can_revert": True,
            }
        if action == "preview_diff":
            return {
                "ok": True,
                "diff": "--- a/src/A.tsx\n+++ b/src/A.tsx\n-Velho\n+Novo",
                "touched_files": ["src/A.tsx"],
                "applied_count": 1,
            }
        if action == "apply_batch":
            return {
                "ok": True,
                "commit_sha": "def5678",
                "commit_subject": "ui(design): ajuste visual",
                "touched_files": ["src/A.tsx"],
                "diff": "+Novo",
                "pushed": True,
                "can_revert": True,
            }
        if action == "revert_last":
            return {
                "ok": True,
                "reverted_sha": "def5678",
                "commit_sha": "999aaaa",
                "commit_subject": 'Revert "ui(design): ajuste visual"',
                "pushed": True,
                "can_revert": False,
            }
        return {"ok": False, "error": "ação desconhecida"}

    monkeypatch.setattr(router_mod, "call_design_bridge", fake_bridge)

    res_status = await client.get("/api/v1/design-mode/status", headers=auth_headers)
    assert res_status.status_code == 200
    assert res_status.json()["bridge_online"] is True
    assert res_status.json()["can_revert"] is True

    mutation_body = {
        "mutations": [
            {
                "loc": "src/A.tsx:12:4",
                "kind": "text",
                "expectedOriginal": "Velho",
                "newValue": "Novo",
            }
        ],
        "summary": "ajuste teste",
    }

    res_diff = await client.post(
        "/api/v1/design-mode/preview-diff", headers=auth_headers, json=mutation_body
    )
    assert res_diff.status_code == 200
    assert "+Novo" in res_diff.json()["diff"]

    res_apply = await client.post(
        "/api/v1/design-mode/apply-batch", headers=auth_headers, json=mutation_body
    )
    assert res_apply.status_code == 200
    assert res_apply.json()["commit_sha"] == "def5678"

    res_revert = await client.post("/api/v1/design-mode/revert-last", headers=auth_headers)
    assert res_revert.status_code == 200
    assert res_revert.json()["reverted_sha"] == "def5678"
    assert [c["payload"]["action"] for c in calls] == [
        "status",
        "preview_diff",
        "apply_batch",
        "revert_last",
    ]


@pytest.mark.asyncio
async def test_call_design_bridge_unix_socket_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sock_path = tmp_path / "design.sock"
    received: list[dict] = []

    async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        raw = await reader.readline()
        req = json.loads(raw.decode("utf-8"))
        received.append(req)
        resp = {"ok": True, "head_sha": "1112223", "can_revert": False}
        writer.write((json.dumps(resp) + "\n").encode("utf-8"))
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_unix_server(handle_client, path=str(sock_path))
    monkeypatch.setenv("SOFTFORGE_DESIGN_BRIDGE_SOCKET", str(sock_path))
    monkeypatch.setenv("SOFTFORGE_PTY_BRIDGE_TOKEN", "secret-test-token")

    try:
        res = await router_mod.call_design_bridge({"action": "status"}, timeout=5.0)
        assert res["ok"] is True
        assert res["head_sha"] == "1112223"
        assert received[0]["auth"] == "secret-test-token"
        assert received[0]["action"] == "status"
    finally:
        server.close()
        await server.wait_closed()
