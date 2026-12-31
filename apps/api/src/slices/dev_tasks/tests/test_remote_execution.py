"""Regras da execução remota: quem dispara, quem retira, cancelamento, tempo máximo e perda de sinal."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import ForbiddenException
from src.slices.dev_tasks.models import DevTask, DevTaskExecutor
from src.slices.dev_tasks.schemas import DevTaskExecuteRequest
from src.slices.dev_tasks.service import (
    execute_dev_task,
    sweep_auto_dispatch_and_timeouts,
    try_auto_dispatch_dev_task,
)

HOST = "exec-1"
PLAN = {
    "plan_markdown": "## Plano aprovado",
    "target_files": ["a.py"],
    "acceptance_criteria": ["Funciona"],
    "verification_command": "echo OK",
}


class Lab:
    """Workspace com um projeto que roda no servidor de execução, a pessoa dona e a chave do executor."""

    def __init__(self, client: AsyncClient, ws_id: str, person: dict[str, str]) -> None:
        self.client, self.ws_id, self.person = client, ws_id, person
        self.base = f"/api/v1/workspaces/{ws_id}"
        self.key: dict[str, str] = {}
        self.project_id = ""

    async def task(self, title: str = "Tarefa remota", **extra: Any) -> dict[str, Any]:
        body = {"title": title, "slice_name": "core", "project_id": self.project_id}
        created = await self.client.post(f"{self.base}/dev-tasks", json={**body, **extra}, headers=self.person)
        assert created.status_code == 201, created.text
        url = f"{self.base}/dev-tasks/{created.json()['id']}"
        await self.client.post(f"{url}/confirm-new", json={}, headers=self.person)
        await self.client.post(f"{url}/interview", json={}, headers=self.person)
        res = await self.client.post(f"{url}/plan", json=PLAN, headers=self.person)
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "planned"
        return dict(res.json())

    async def get(self, task_id: str) -> dict[str, Any]:
        return dict((await self.client.get(f"{self.base}/dev-tasks/{task_id}", headers=self.person)).json())

    async def execute(self, task_id: str, headers: dict[str, str] | None = None, **body: Any) -> Any:
        return await self.client.post(
            f"{self.base}/dev-tasks/{task_id}/execute",
            json={"agent_profile": "claude", **body},
            headers=headers or self.person,
        )

    async def cancel(self, task_id: str, headers: dict[str, str] | None = None) -> Any:
        return await self.client.post(
            f"{self.base}/dev-tasks/{task_id}/cancel-execution", headers=headers or self.person
        )

    async def mcp(self, name: str, **arguments: Any) -> dict[str, Any]:
        res = await self.client.post(
            "/api/v1/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
            headers=self.key,
        )
        assert res.status_code == 200, res.text
        result: dict[str, Any] = res.json()["result"]
        assert not result.get("isError"), result
        return dict(json.loads(result["content"][0]["text"]))

    async def claim(self) -> dict[str, Any] | None:
        task: dict[str, Any] | None = (await self.mcp("claim_next_remote_task", host=HOST))["task"]
        return task

    async def running(self) -> tuple[str, str]:
        task = await self.task()
        assert (await self.execute(task["id"])).status_code == 200
        claimed = await self.claim()
        assert claimed is not None
        return task["id"], claimed["run_id"]


@pytest.fixture
async def lab(client: AsyncClient) -> Lab:
    email = f"remoto_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Password123!", "full_name": "Dono"}
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    person = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws = await client.post(
        "/api/v1/workspaces", json={"name": "Remoto", "slug": f"remoto-{uuid.uuid4().hex[:6]}"}, headers=person
    )
    env = Lab(client, ws.json()["id"], person)
    key = await client.post(
        f"{env.base}/api-keys", json={"name": "Executor", "scopes": ["dev_tasks:read", "dev_tasks:write"]}, headers=person
    )
    env.key = {"X-API-Key": key.json()["raw_key"]}
    project = await client.post(
        f"{env.base}/projects", json={"name": "Projeto Remoto", "execution_host": "Exec-1"}, headers=person
    )
    assert project.status_code == 201, project.text
    assert project.json()["execution_host"] == HOST
    env.project_id = project.json()["id"]
    return env


async def _age(db: AsyncSession, task_id: str, **columns: datetime) -> None:
    task = await db.get(DevTask, uuid.UUID(task_id), populate_existing=True)
    assert task is not None
    for name, value in columns.items():
        setattr(task, name, value)
    await db.commit()


@pytest.mark.asyncio
async def test_person_queues_and_executor_claims_frozen_contract(lab: Lab) -> None:
    task = await lab.task()
    assert task["project_execution_host"] == HOST
    assert task["executor_online"] is False

    res = await lab.execute(task["id"], extra_instruction="Cuidado com o menu", timeout_minutes=60)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["execution_host"] == HOST
    assert body["session_id"] is None
    assert body["task"]["status"] == "planned"
    assert body["task"]["remote_state"] == "queued"
    assert (await lab.execute(task["id"])).status_code == 409

    # O texto mudado depois do clique não chega ao executor.
    await lab.client.patch(
        f"{lab.base}/dev-tasks/{task['id']}", json={"plan_markdown": "## Plano trocado"}, headers=lab.key
    )
    claimed = await lab.claim()
    assert claimed is not None
    assert claimed["code"] == task["code"]
    assert claimed["timeout_minutes"] == 60
    assert "## Plano aprovado" in claimed["prompt"] and "Cuidado com o menu" in claimed["prompt"]
    assert "## Plano trocado" not in claimed["prompt"]

    now = await lab.get(task["id"])
    assert (now["status"], now["remote_state"], now["executor_online"]) == ("in_progress", "running", True)


@pytest.mark.asyncio
async def test_only_logged_in_person_dispatches(lab: Lab, db_session: AsyncSession) -> None:
    task = await lab.task()
    full = await lab.client.post(
        f"{lab.base}/api-keys", json={"name": "Total", "scopes": ["*"]}, headers=lab.person
    )
    for key in (lab.key, {"X-API-Key": full.json()["raw_key"]}):
        assert (await lab.execute(task["id"], headers=key)).status_code == 403
        assert (await lab.cancel(task["id"], headers=key)).status_code == 403

    # WhatsApp e outros caminhos internos não passam por uma pessoa logada.
    with pytest.raises(ForbiddenException):
        await execute_dev_task(
            db_session,
            uuid.UUID(lab.ws_id),
            task["id"],
            DevTaskExecuteRequest(agent_profile="claude"),
            user_id=uuid.uuid4(),
            user_email="canal@softforge.com",
        )
    await db_session.rollback()
    assert await lab.claim() is None


@pytest.mark.asyncio
async def test_auto_execute_never_enters_remote_queue(lab: Lab, db_session: AsyncSession) -> None:
    task = await lab.task()
    row = await db_session.get(DevTask, uuid.UUID(task["id"]))
    assert row is not None
    row.auto_execute = True
    await db_session.flush()
    await try_auto_dispatch_dev_task(db_session, uuid.UUID(lab.ws_id), row)
    await db_session.commit()

    now = await lab.get(task["id"])
    assert (now["status"], now["dispatch_status"], now["remote_state"]) == ("planned", "manual_only", None)
    assert "clicar em Executar" in now["dispatch_error"]
    assert await lab.claim() is None

    # Depois do clique de uma pessoa, a varredura do despacho local não mexe na tarefa.
    assert (await lab.execute(task["id"])).status_code == 200
    assert await lab.claim() is not None
    await _age(db_session, task["id"], dispatched_at=datetime.now(UTC) - timedelta(minutes=45))
    result = await sweep_auto_dispatch_and_timeouts(db_session)
    await db_session.commit()
    assert (result["timed_out"], result["remote_blocked"]) == (0, 0)


@pytest.mark.asyncio
async def test_simultaneous_claims_get_one_task(lab: Lab, db_session: AsyncSession) -> None:
    low = await lab.task("Baixa", priority="low")
    urgent = await lab.task("Urgente", priority="urgent")
    for item in (low, urgent):
        assert (await lab.execute(item["id"])).status_code == 200

    if db_session.get_bind().dialect.name == "postgresql":
        results = await asyncio.gather(*(lab.claim() for _ in range(4)))
    else:
        # O SQLite em memória tem uma conexão só; o paralelo de verdade roda no PostgreSQL.
        results = [await lab.claim() for _ in range(4)]
    assert [r["code"] for r in results if r] == [urgent["code"]]
    assert (await lab.get(low["id"]))["remote_state"] == "queued"
    busy = await lab.mcp("claim_next_remote_task", host=HOST)
    assert busy["busy_with"] == urgent["code"]
    assert (await lab.mcp("claim_next_remote_task", host="outro"))["task"] is None


@pytest.mark.asyncio
async def test_cancel_in_queue_and_while_running(lab: Lab) -> None:
    queued = await lab.task()
    assert (await lab.cancel(queued["id"])).status_code == 409
    await lab.execute(queued["id"])
    res = await lab.cancel(queued["id"])
    assert (res.json()["status"], res.json()["remote_state"]) == ("planned", None)
    assert await lab.claim() is None

    task_id, run_id = await lab.running()
    assert (await lab.mcp("heartbeat_remote_task", host=HOST, run_id=run_id))["action"] == "continue"
    res = await lab.cancel(task_id)
    assert (res.json()["status"], res.json()["remote_state"]) == ("in_progress", "cancelling")
    assert (await lab.mcp("heartbeat_remote_task", host=HOST, run_id=run_id))["action"] == "cancel"
    done = await lab.mcp("finish_remote_task", host=HOST, run_id=run_id, reason="sessão encerrada")
    assert done["status"] == "blocked"
    now = await lab.get(task_id)
    assert now["remote_state"] is None
    assert now["dispatch_error"].startswith("Execução cancelada por")
    # Uma nova tentativa invalida a execução anterior.
    assert (await lab.execute(task_id)).status_code == 200
    again = await lab.claim()
    assert again is not None and again["run_id"] != run_id
    assert (await lab.mcp("heartbeat_remote_task", host=HOST, run_id=run_id))["action"] == "lost"


@pytest.mark.asyncio
async def test_session_end_without_delivery_blocks(lab: Lab) -> None:
    task_id, run_id = await lab.running()
    await lab.mcp("finish_remote_task", host=HOST, run_id=run_id, reason="O servidor reiniciou.")
    now = await lab.get(task_id)
    assert (now["status"], now["dispatch_error"]) == ("blocked", "O servidor reiniciou.")


@pytest.mark.asyncio
async def test_delivery_moves_to_review_and_frees_the_queue(lab: Lab) -> None:
    task_id, run_id = await lab.running()
    await lab.mcp(
        "submit_dev_task",
        task_id=task_id,
        summary="Pronto",
        dev_commit_sha="abc1234",
        verification_output="OK",
    )
    now = await lab.get(task_id)
    assert (now["status"], now["remote_state"], now["dispatch_status"]) == ("review", None, None)
    assert (await lab.mcp("heartbeat_remote_task", host=HOST, run_id=run_id))["action"] == "finished"
    assert (await lab.mcp("finish_remote_task", host=HOST, run_id=run_id))["status"] == "review"
    assert "busy_with" not in await lab.mcp("claim_next_remote_task", host=HOST)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("started_ago", "signal_ago", "expected"),
    [(121, 0, "tempo máximo de 120 minutos"), (10, 6, "parou de responder"), (10, 1, None)],
)
async def test_sweep_blocks_timeout_and_lost_signal(
    lab: Lab, db_session: AsyncSession, started_ago: int, signal_ago: int, expected: str | None
) -> None:
    task_id, run_id = await lab.running()
    now = datetime.now(UTC)
    await _age(
        db_session,
        task_id,
        dispatched_at=now - timedelta(minutes=started_ago),
        executor_heartbeat_at=now - timedelta(minutes=signal_ago),
    )
    result = await sweep_auto_dispatch_and_timeouts(db_session)
    await db_session.commit()
    task = await lab.get(task_id)
    if expected is None:
        assert (result["remote_blocked"], task["status"]) == (0, "in_progress")
        return
    assert (result["remote_blocked"], task["status"]) == (1, "blocked")
    assert expected in task["dispatch_error"]
    assert (await lab.mcp("heartbeat_remote_task", host=HOST, run_id=run_id))["action"] == "lost"


@pytest.mark.asyncio
async def test_screen_knows_when_executor_stops_answering(lab: Lab, db_session: AsyncSession) -> None:
    await lab.claim()
    task = await lab.task()
    assert task["executor_online"] is True
    executor = (await db_session.execute(select(DevTaskExecutor))).scalar_one()
    executor.last_seen_at = datetime.now(UTC) - timedelta(minutes=3)
    await db_session.commit()
    assert (await lab.get(task["id"]))["executor_online"] is False


@pytest.mark.asyncio
async def test_remote_rules_and_local_projects(lab: Lab) -> None:
    task = await lab.task()
    assert (await lab.execute(task["id"], agent_profile="codex")).status_code == 400

    # Só uma pessoa muda o servidor do projeto.
    full = await lab.client.post(
        f"{lab.base}/api-keys", json={"name": "Total", "scopes": ["*"]}, headers=lab.person
    )
    url = f"{lab.base}/projects/{lab.project_id}"
    denied = await lab.client.patch(
        url, json={"execution_host": None}, headers={"X-API-Key": full.json()["raw_key"]}
    )
    assert denied.status_code == 403
    assert (await lab.client.patch(url, json={"execution_host": "a b"}, headers=lab.person)).status_code == 422

    # Sem servidor de execução, o projeto segue pelo caminho do terminal local.
    assert (await lab.client.patch(url, json={"execution_host": ""}, headers=lab.person)).status_code == 200
    local = await lab.execute(task["id"])
    assert local.status_code >= 400
    assert (await lab.get(task["id"]))["remote_state"] is None
    assert await lab.claim() is None
