"""Garante que a chave de API só faz o que foi marcado ao criá-la, na API comum e no conector MCP."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from src.slices.apikeys.security import is_request_allowed_by_scopes, resolve_request_slice

WS = "/api/v1/workspaces/11111111-1111-1111-1111-111111111111"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (f"{WS}/dev-tasks/ABC-DEF/submit", "dev_tasks"),
        (f"{WS}/solicitations", "dev_tasks"),
        (f"{WS}/api-keys", "apikeys"),
        (f"{WS}/members", "workspaces"),
        (WS, "workspaces"),
        ("/api/v1/rdo/obras", "rdo"),
        ("/api/v1/mcp", "mcp"),
    ],
)
def test_resolve_request_slice(path: str, expected: str) -> None:
    assert resolve_request_slice(path) == expected


@pytest.mark.parametrize(
    ("scopes", "method", "path", "allowed"),
    [
        (["*"], "DELETE", f"{WS}/financas/x", True),
        (["read"], "GET", f"{WS}/financas", True),
        (["read"], "POST", f"{WS}/financas", False),
        (["read", "write"], "POST", f"{WS}/financas", True),
        (["dev_tasks:read"], "GET", f"{WS}/dev-tasks", True),
        (["dev_tasks:read"], "POST", f"{WS}/dev-tasks", False),
        (["dev_tasks:read", "dev_tasks:write"], "POST", f"{WS}/dev-tasks", True),
        (["dev_tasks:*"], "POST", f"{WS}/solicitations", True),
        (["dev_tasks:*"], "GET", f"{WS}/conversa/threads", False),
        (["dev_tasks:*"], "POST", f"{WS}/api-keys", False),
        (["dev_tasks:*"], "POST", f"{WS}/terminal/sessions", False),
        (["dev_tasks:*"], "GET", f"{WS}/members", False),
        (["dev_tasks:read"], "GET", WS, True),
        (["dev_tasks:read"], "PATCH", WS, False),
        (["dev_tasks:read"], "GET", "/api/v1/auth/me", True),
        ([], "GET", f"{WS}/financas", False),
        ([], "POST", "/api/v1/mcp", True),
    ],
)
def test_is_request_allowed_by_scopes(scopes: list[str], method: str, path: str, allowed: bool) -> None:
    assert is_request_allowed_by_scopes(scopes, method, path) is allowed


async def _setup(client: AsyncClient) -> tuple[str, dict[str, str]]:
    email = f"scope_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Dono"},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Escopos", "slug": f"escopos-{uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    return ws.json()["id"], headers


async def _key(client: AsyncClient, ws_id: str, headers: dict[str, str], scopes: list[str]) -> dict[str, str]:
    res = await client.post(
        f"/api/v1/workspaces/{ws_id}/api-keys", json={"name": "Agente", "scopes": scopes}, headers=headers
    )
    assert res.status_code == 201, res.text
    # O cliente de teste guarda o cookie do login: a chave precisa prevalecer sobre ele.
    return {"X-API-Key": res.json()["raw_key"]}


async def _mcp(client: AsyncClient, headers: dict[str, str], name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    res = await client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    result: dict[str, Any] = res.json()["result"]
    return result


@pytest.mark.asyncio
async def test_key_scope_is_enforced_on_rest_api(client: AsyncClient) -> None:
    ws_id, owner = await _setup(client)
    base = f"/api/v1/workspaces/{ws_id}"
    read_key = await _key(client, ws_id, owner, ["dev_tasks:read"])

    assert (await client.get(f"{base}/dev-tasks", headers=read_key)).status_code == 200
    assert (await client.post(f"{base}/dev-tasks", json={"title": "Não pode"}, headers=read_key)).status_code == 403
    assert (await client.get(f"{base}/financas/accounts", headers=read_key)).status_code == 403
    escalate = await client.post(f"{base}/api-keys", json={"name": "x", "scopes": ["*"]}, headers=read_key)
    assert escalate.status_code == 403

    full_key = await _key(client, ws_id, owner, ["*"])
    assert (await client.post(f"{base}/dev-tasks", json={"title": "Pode"}, headers=full_key)).status_code == 201


@pytest.mark.asyncio
@pytest.mark.parametrize("scopes", [["dev_tasks:read", "dev_tasks:write"], ["*"]])
async def test_agent_delivers_without_running_command_and_cannot_approve(
    client: AsyncClient, tmp_path: Path, scopes: list[str]
) -> None:
    ws_id, owner = await _setup(client)
    base = f"/api/v1/workspaces/{ws_id}/dev-tasks"
    agent = await _key(client, ws_id, owner, scopes)
    marker = tmp_path / "executou"

    created = await _mcp(client, agent, "create_dev_task", {"title": "Tarefa do agente", "initial_status": "draft"})
    code = created["structuredContent"]["code"]
    for tool, args in (
        ("confirm_dev_task", {}),
        ("start_interview_dev_task", {}),
        (
            "plan_dev_task",
            {
                "plan_markdown": "## Plano",
                "target_files": ["a.py"],
                "acceptance_criteria": ["OK"],
                "verification_command": f"touch {marker}",
            },
        ),
        ("claim_dev_task", {"agent_name": "claude"}),
        (
            "submit_dev_task",
            {
                "summary": "Entrega do agente",
                "dev_commit_sha": "abc1234",
                "execute_verification": True,
                "verification_output": "44 passed",
            },
        ),
    ):
        result = await _mcp(client, agent, tool, {"task_id": code, **args})
        assert not result["isError"], (tool, result)

    assert not marker.exists()
    task = (await client.get(f"{base}/{code}", headers=owner)).json()
    assert task["status"] == "review"
    assert task["verification_output"] == "44 passed"
    assert any("não executada neste servidor" in n["content"] for n in task["notes"])

    assert (await _mcp(client, agent, "approve_dev_task", {"task_id": code}))["isError"] is True
    assert (await client.post(f"{base}/{code}/approve", json={}, headers=agent)).status_code == 403
    promote = await client.post(f"{base}/promote-release", json={"prod_version": "v9.9.9"}, headers=agent)
    assert promote.status_code == 403
    assert (await client.get(f"{base}/{code}", headers=owner)).json()["status"] == "review"

    approved = await client.post(f"{base}/{code}/approve", json={}, headers=owner)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
