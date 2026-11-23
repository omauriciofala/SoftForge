import json
import sys
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import src.slices.terminal.service as terminal_service
from src.config import settings
from src.core.errors import AppException
from src.slices.auth.models import User
from src.slices.dev_tasks.mcp import handle_tool_call
from src.slices.dev_tasks.models import TASK_CODE_RE
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole


async def _setup_workspace(client: AsyncClient, email: str, ws_name: str) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "Agent Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": ws_name},
        headers=headers,
    )
    assert ws_res.status_code == 201
    return headers, ws_res.json()["id"]


@pytest.mark.asyncio
async def test_dev_tasks_api_5stage_lifecycle(client: AsyncClient) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "agent_tester@softforge.com", "DevTasks AI Workspace"
    )

    # 1. Criar tarefa sem contrato completo -> nasce em 'interview' (1. Entrevista)
    task_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Criar slice de testes e MCP",
            "instruction": "Implementar endpoints REST e protocolo stdio MCP na fatia dev_tasks",
            "slice_name": "dev_tasks",
            "task_type": "feature",
            "priority": "high",
            "git_branch": "feature/dev-tasks",
        },
        headers=headers,
    )
    assert task_res.status_code == 201, task_res.text
    task_data = task_res.json()
    assert task_data["status"] == "interview"
    assert task_data["task_number"] == 1
    assert TASK_CODE_RE.match(task_data["code"])
    task_id = task_data["id"]
    task_code = task_data["code"]

    # 2. Tentar claim diretamente em 'interview' -> deve falhar com HTTP 400
    bad_claim = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert bad_claim.status_code == 400
    assert "entrevista" in bad_claim.json()["message"].lower()

    # 3. Tentar fechar '2. Plano' com contrato incompleto -> HTTP 422/400
    bad_plan = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/plan",
        json={
            "plan_markdown": "   ",
            "target_files": [],
            "acceptance_criteria": ["Critério 1"],
            "verification_command": "echo Success",
        },
        headers=headers,
    )
    assert bad_plan.status_code in (400, 422)

    # 4. Fechar contrato completo em '2. Plano' (planned)
    plan_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/plan",
        json={
            "interview_summary": "Alinhado em entrevista.",
            "plan_markdown": "## Plano\n1. Implementar\n2. Testar",
            "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
            "acceptance_criteria": ["Rotas respondem 200/201", "Verificação estrita aprovada"],
            "verification_command": "echo Success",
            "author": "antigravity",
        },
        headers=headers,
    )
    assert plan_res.status_code == 200, plan_res.text
    assert plan_res.json()["status"] == "planned"

    # 5. Listar por status 'planned' e alias legado 'todo'
    list_planned = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks?status=planned&priority=high&slice_name=dev_tasks",
        headers=headers,
    )
    assert list_planned.status_code == 200
    assert list_planned.json()["total"] >= 1

    list_legacy_todo = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks?status=todo",
        headers=headers,
    )
    assert list_legacy_todo.status_code == 200
    assert list_legacy_todo.json()["total"] >= 1

    # 6. Consultar por UUID, código, código compacto e número legado
    for ref in (task_id, task_code, task_code.replace("-", "").lower(), "1"):
        get_res = await client.get(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{ref}",
            headers=headers,
        )
        assert get_res.status_code == 200
        assert get_res.json()["id"] == task_id

    # 7. Assumir tarefa em '2. Plano' -> '3. Em Execução' (in_progress)
    claim_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_res.status_code == 200
    assert claim_res.json()["status"] == "in_progress"
    assert claim_res.json()["assigned_agent"] == "antigravity"

    # 8. Registrar nota de progresso
    note_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/notes",
        json={
            "author": "antigravity",
            "note_type": "progress",
            "content": "Código implementado.",
        },
        headers=headers,
    )
    assert note_res.status_code == 201

    # 9. Tentar entregar Tarefa-Mãe sem dev_commit_sha -> HTTP 400
    no_sha_submit = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/submit",
        json={"summary": "Entrega sem commit", "execute_verification": True},
        headers=headers,
    )
    assert no_sha_submit.status_code == 400

    # 10. Entregar Tarefa-Mãe com guardrail e SHA -> vai para '4. Homologação' (review)
    submit_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/submit",
        json={
            "summary": "Funcionalidade entregue em dev",
            "dev_commit_sha": "abc1234",
            "execute_verification": True,
        },
        headers=headers,
    )
    assert submit_res.status_code == 200, submit_res.text
    assert submit_res.json()["status"] == "review"
    assert submit_res.json()["dev_commit_sha"] == "abc1234"
    assert submit_res.json()["delivery_summary"] == "Funcionalidade entregue em dev"

    # 11. Devolver de '4. Homologação' -> retorna para '2. Plano' (planned)
    ret_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/return",
        json={"reason": "Ajustar detalhe de UI"},
        headers=headers,
    )
    assert ret_res.status_code == 200
    assert ret_res.json()["status"] == "planned"

    # 12. Reassumir, reentregar para 'review' e aprovar manualmente ('Concluir')
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/claim",
            json={"agent_name": "antigravity"},
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/submit",
            json={"summary": "Ajuste aplicado", "dev_commit_sha": "def5678", "execute_verification": True},
            headers=headers,
        )
    ).status_code == 200

    approve_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/approve",
        json={"prod_version": "v1.1.18", "note": "Homologado"},
        headers=headers,
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["status"] == "completed"
    assert approve_res.json()["prod_version"] == "v1.1.18"

    # 13. Excluir e validar 404
    del_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert del_res.status_code == 204
    assert (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
            headers=headers,
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_dev_tasks_subtasks_and_promote_release(client: AsyncClient) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "subtasks_tester@softforge.com", "Subtasks Workspace"
    )

    # Criar Tarefa-Mãe diretamente com contrato completo -> nasce em 'planned'
    parent_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Orquestrar entrega multi-agente",
            "slice_name": "dev_tasks",
            "plan_markdown": "Plano completo",
            "target_files": ["a.py", "b.tsx"],
            "acceptance_criteria": ["Backend ok", "Frontend ok"],
            "verification_command": "echo OK",
            "domain_target": "softforge.redepronta.com",
        },
        headers=headers,
    )
    assert parent_res.status_code == 201
    parent = parent_res.json()
    assert parent["status"] == "planned"
    parent_code = parent["code"]

    # Criar 2 subtarefas -> nascem em 'planned'
    sub1_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Subtarefa backend",
            "parent_task_id": parent_code,
            "assigned_agent": "claude",
            "verification_command": "echo SUB1_OK",
        },
        headers=headers,
    )
    assert sub1_res.status_code == 201
    sub1 = sub1_res.json()
    assert sub1["status"] == "planned"
    assert sub1["parent_task_id"] == parent["id"]

    sub2_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Subtarefa frontend",
            "parent_task_id": parent["id"],
            "assigned_agent": "codex",
            "verification_command": "echo SUB2_OK",
        },
        headers=headers,
    )
    assert sub2_res.status_code == 201
    sub2 = sub2_res.json()

    # Listagem padrão (root_only=true) exibe apenas a Tarefa-Mãe com contador 0/2
    list_root = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        headers=headers,
    )
    assert list_root.status_code == 200
    assert list_root.json()["total"] == 1
    assert list_root.json()["items"][0]["subtasks_total"] == 2
    assert list_root.json()["items"][0]["subtasks_completed"] == 0

    # Assumir Tarefa-Mãe e tentar entregar antes das subtarefas -> HTTP 400
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{parent_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    premature_submit = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{parent_code}/submit",
        json={"summary": "Tentando entregar antes", "dev_commit_sha": "111aaaa"},
        headers=headers,
    )
    assert premature_submit.status_code == 400
    assert sub1["code"] in premature_submit.json()["message"]

    # Subagentes assumem e concluem subtarefas -> vão direto para 'completed'
    for sub in (sub1, sub2):
        assert (
            await client.post(
                f"/api/v1/workspaces/{workspace_id}/dev-tasks/{sub['code']}/claim",
                json={"agent_name": sub["assigned_agent"]},
                headers=headers,
            )
        ).status_code == 200
        sub_submit = await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{sub['code']}/submit",
            json={"summary": f"Subtarefa {sub['code']} concluída"},
            headers=headers,
        )
        assert sub_submit.status_code == 200
        assert sub_submit.json()["status"] == "completed"

    # Agora Tarefa-Mãe mostra 2/2 concluídas e pode avançar para 'review' (4. Homologação)
    parent_check = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{parent_code}",
        headers=headers,
    )
    assert parent_check.json()["subtasks_completed"] == 2
    assert len(parent_check.json()["subtasks"]) == 2

    parent_submit = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{parent_code}/submit",
        json={"summary": "100% integrado", "dev_commit_sha": "999ffff"},
        headers=headers,
    )
    assert parent_submit.status_code == 200
    assert parent_submit.json()["status"] == "review"

    # /atualizar-produção executa promote-release -> promove para 'completed' com prod_version
    promote_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/promote-release",
        json={"domain_target": "softforge.redepronta.com", "prod_version": "v1.1.18"},
        headers=headers,
    )
    assert promote_res.status_code == 200
    assert promote_res.json()["promoted_count"] == 1
    assert promote_res.json()["promoted_codes"] == [parent_code]
    assert promote_res.json()["items"][0]["status"] == "completed"
    assert promote_res.json()["items"][0]["prod_version"] == "v1.1.18"


@pytest.mark.asyncio
async def test_dev_tasks_strict_verification_guardrail(client: AsyncClient) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "guardrail_tester@softforge.com", "Guardrail Test Workspace"
    )

    cmd_fail = "cmd.exe /c exit 1" if sys.platform == "win32" else "exit 1"
    task_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Tarefa com guardrail com falha",
            "plan_markdown": "Plano com comando falho",
            "target_files": ["x.py"],
            "acceptance_criteria": ["Passar"],
            "verification_command": cmd_fail,
        },
        headers=headers,
    )
    assert task_res.status_code == 201
    task_id = task_res.json()["id"]

    await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )

    complete_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/submit",
        json={"summary": "Tentando forçar entrega", "dev_commit_sha": "deadbeef", "execute_verification": True},
        headers=headers,
    )
    assert complete_res.status_code == 400
    assert "verificação estrita falhou" in complete_res.json()["message"].lower()

    check_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert check_res.json()["status"] == "in_progress"

    fail_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/fail",
        json={"reason": "Testes falharam no guardrail", "is_blocked": True, "blocker_details": "Exit code 1"},
        headers=headers,
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "blocked"


@pytest.mark.asyncio
async def test_dev_tasks_mcp_tools(client: AsyncClient) -> None:
    _, workspace_id = await _setup_workspace(
        client, "mcp_tester@softforge.com", "MCP Integration Workspace"
    )

    create_call = await handle_tool_call(
        "create_dev_task",
        {
            "workspace_id": workspace_id,
            "title": "Tarefa criada via MCP",
            "instruction": "Criada pelo agente através do protocolo MCP",
            "slice_name": "storage",
            "task_type": "refactor",
            "priority": "high",
        },
    )
    assert not create_call.get("isError")
    task_created = json.loads(create_call["content"][0]["text"])
    assert task_created["status"] == "interview"
    mcp_code = task_created["code"]

    # Tentar claim em interview via MCP -> isError True
    bad_claim_call = await handle_tool_call(
        "claim_dev_task",
        {"workspace_id": workspace_id, "task_id": mcp_code, "agent_name": "antigravity"},
    )
    assert bad_claim_call.get("isError") is True

    # Fechar contrato via plan_dev_task -> status planned
    plan_call = await handle_tool_call(
        "plan_dev_task",
        {
            "workspace_id": workspace_id,
            "task_id": mcp_code,
            "plan_markdown": "## Plano MCP\n1. Refatorar",
            "target_files": ["apps/api/src/slices/storage/service.py"],
            "acceptance_criteria": ["Guardrail ok"],
            "verification_command": "echo MCP_OK",
        },
    )
    assert not plan_call.get("isError")
    assert json.loads(plan_call["content"][0]["text"])["status"] == "planned"

    claim_call = await handle_tool_call(
        "claim_dev_task",
        {"workspace_id": workspace_id, "task_id": mcp_code, "agent_name": "antigravity"},
    )
    assert not claim_call.get("isError")
    assert json.loads(claim_call["content"][0]["text"])["status"] == "in_progress"

    note_call = await handle_tool_call(
        "log_dev_task_progress",
        {
            "workspace_id": workspace_id,
            "task_id": mcp_code,
            "content": "Progresso registrado via MCP",
            "author": "antigravity",
        },
    )
    assert not note_call.get("isError")

    submit_call = await handle_tool_call(
        "submit_dev_task",
        {
            "workspace_id": workspace_id,
            "task_id": mcp_code,
            "summary": "Finalizado via MCP",
            "dev_commit_sha": "mcp1234",
        },
    )
    assert not submit_call.get("isError")
    submitted_task = json.loads(submit_call["content"][0]["text"])
    assert submitted_task["status"] == "review"

    approve_call = await handle_tool_call(
        "approve_dev_task",
        {"workspace_id": workspace_id, "task_id": mcp_code, "prod_version": "v1.1.19"},
    )
    assert not approve_call.get("isError")
    assert json.loads(approve_call["content"][0]["text"])["status"] == "completed"


@pytest.mark.asyncio
async def test_dev_tasks_pty_session_linking_and_second_task(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "pty_link_tester@softforge.com", "PTY Link Workspace"
    )

    monkeypatch.setenv("SOFTFORGE_TERMINAL_SESSION_ID", "sess-pty-001")
    monkeypatch.setenv("SOFTFORGE_PROVISIONAL_TASK_CODE", "K7M-9P2")

    t1_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Primeira tarefa na aba"},
        headers=headers,
    )
    assert t1_res.status_code == 201
    t1 = t1_res.json()
    assert t1["code"] == "K7M-9P2"
    assert t1["terminal_session_id"] == "sess-pty-001"

    t2_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Segunda tarefa na mesma aba"},
        headers=headers,
    )
    assert t2_res.status_code == 201
    t2 = t2_res.json()
    assert TASK_CODE_RE.match(t2["code"])
    assert t2["code"] != "K7M-9P2"
    assert t2["terminal_session_id"] == "sess-pty-001"

    monkeypatch.delenv("SOFTFORGE_TERMINAL_SESSION_ID", raising=False)
    monkeypatch.delenv("SOFTFORGE_PROVISIONAL_TASK_CODE", raising=False)
    t3_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Tarefa planejada sem sessão",
            "plan_markdown": "Plano pronto",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
        },
        headers=headers,
    )
    assert t3_res.status_code == 201
    t3 = t3_res.json()
    assert t3["terminal_session_id"] is None
    assert t3["status"] == "planned"

    claim_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t3['code']}/claim",
        json={"agent_name": "antigravity", "terminal_session_id": "sess-pty-002"},
        headers=headers,
    )
    assert claim_res.status_code == 200
    assert claim_res.json()["terminal_session_id"] == "sess-pty-002"


@pytest.mark.asyncio
async def test_create_dev_task_blocked_outside_production_and_pytest(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "prod_guard_tester@softforge.com", "Prod Guard Workspace"
    )

    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")

    blocked_http = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Tentativa espúria em dev"},
        headers=headers,
    )
    assert blocked_http.status_code == 403
    assert "produção" in blocked_http.json()["message"].lower()

    with pytest.raises(AppException) as exc_info:
        await handle_tool_call(
            "create_dev_task",
            {"workspace_id": workspace_id, "title": "Tentativa espúria via MCP em dev"},
        )
    assert exc_info.value.status_code == 403
    assert "produção" in exc_info.value.message.lower()

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    allowed_prod = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Tarefa permitida em produção"},
        headers=headers,
    )
    assert allowed_prod.status_code == 201


@pytest.mark.asyncio
async def test_execute_dev_task_spawns_pty_with_rbac_validation_and_rollback(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "exec_owner@softforge.com", "Exec Workspace"
    )

    # Registra um usuário comum com papel MEMBER (sem permissão ADMIN)
    member_email = "exec_member@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": member_email, "password": "Password123!", "full_name": "Member User"},
    )
    member_login = await client.post(
        "/api/v1/auth/login",
        json={"email": member_email, "password": "Password123!"},
    )
    assert member_login.status_code == 200
    member_headers = {"Authorization": f"Bearer {member_login.json()['access_token']}"}
    member_user = (
        await db_session.execute(select(User).where(User.email == member_email))
    ).scalar_one()
    db_session.add(
        WorkspaceMember(
            workspace_id=uuid.UUID(workspace_id),
            user_id=member_user.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    await db_session.flush()

    bridge_calls: list[dict[str, object]] = []
    bridge_mode = {"state": "ok"}

    async def fake_bridge_rpc(payload: dict[str, object], timeout: float = 3.0) -> dict[str, object] | None:
        _ = timeout
        bridge_calls.append(dict(payload))
        if bridge_mode["state"] == "down":
            return None
        cmd = payload.get("cmd")
        if cmd == "create":
            return {
                "ok": True,
                "session": {
                    "id": "pty-sess-exec-1",
                    "workspace_id": workspace_id,
                    "user_id": str(member_user.id),
                    "user_email": "exec_owner@softforge.com",
                    "profile": payload["profile"],
                    "title": payload["title"],
                    "cwd": payload["cwd"],
                    "cols": payload.get("cols", 120),
                    "rows": payload.get("rows", 34),
                    "pid": 42424,
                    "is_alive": True,
                    "exit_code": None,
                    "created_at": 1700000000.0,
                    "last_activity_at": 1700000000.0,
                    "attached_clients": 0,
                    "activity_state": "idle",
                },
            }
        return {"ok": True}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", fake_bridge_rpc)

    # 1. Tarefa planned com contrato completo
    planned_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Executar diretamente da UI",
            "slice_name": "dev_tasks",
            "plan_markdown": "## Plano completo\n- Criar endpoint",
            "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
            "acceptance_criteria": ["Disparar PTY"],
            "verification_command": "pytest apps/api/src/slices/dev_tasks/tests/test_dev_tasks_slice.py",
            "domain_target": "softforge.redepronta.com",
        },
        headers=headers,
    )
    assert planned_res.status_code == 201
    planned_task = planned_res.json()
    task_id = planned_task["id"]
    task_code = planned_task["code"]

    # RBAC: MEMBER não pode executar (HTTP 403)
    forbidden_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy"},
        headers=member_headers,
    )
    assert forbidden_res.status_code == 403

    # Reject production cwd -> HTTP 400
    prod_cwd_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy", "cwd": "/var/www/softforge.redepronta.com"},
        headers=headers,
    )
    assert prod_cwd_res.status_code == 400

    # Bridge offline -> HTTP 503 mantendo planned
    bridge_mode["state"] = "down"
    down_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy"},
        headers=headers,
    )
    assert down_res.status_code == 503
    still_planned = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}", headers=headers)
    ).json()
    assert still_planned["status"] == "planned"
    assert still_planned["terminal_session_id"] is None

    # Disparo com sucesso -> planned -> in_progress
    bridge_mode["state"] = "ok"
    bridge_calls.clear()
    exec_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={
            "agent_profile": "codex",
            "extra_instruction": "Validar logs da bridge.",
        },
        headers=headers,
    )
    assert exec_res.status_code == 200, exec_res.text
    exec_body = exec_res.json()
    assert exec_body["session_id"] == "pty-sess-exec-1"
    assert exec_body["agent_profile"] == "codex"
    assert exec_body["agent_route"] == "/ia/codex?session=pty-sess-exec-1"
    assert exec_body["cwd"] == "/var/www/dev-softforge.redepronta.com"
    assert exec_body["task"]["status"] == "in_progress"
    assert exec_body["task"]["assigned_agent"] == "codex"
    assert exec_body["task"]["terminal_session_id"] == "pty-sess-exec-1"

    create_call = next(c for c in bridge_calls if c.get("cmd") == "create")
    assert create_call["title"] == task_code
    assert task_code in str(create_call["initial_prompt"])
    assert "Validar logs da bridge." in str(create_call["initial_prompt"])
    assert "submit" in str(create_call["initial_prompt"])
    marker = create_call["active_task_marker"]
    assert isinstance(marker, dict)
    assert marker["code"] == task_code
    assert marker["task_id"] == task_id
    assert marker["agent"] == "codex"
    assert marker["target_files"] == ["apps/api/src/slices/dev_tasks/router.py"]

    # Não pode disparar tarefa já em in_progress -> HTTP 400
    already_running = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy"},
        headers=headers,
    )
    assert already_running.status_code == 400

    # 2. Reexecução a partir de blocked e failed funciona; review/completed/interview/incompleto -> HTTP 400
    fail_blocked = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/fail",
        json={"reason": "Dependência pendente", "is_blocked": True},
        headers=headers,
    )
    assert fail_blocked.status_code == 200
    reexec_blocked = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "hermes"},
        headers=headers,
    )
    assert reexec_blocked.status_code == 200
    assert reexec_blocked.json()["agent_route"] == "/ia/hermes?session=pty-sess-exec-1"

    fail_failed = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/fail",
        json={"reason": "Erro transitório", "is_blocked": False},
        headers=headers,
    )
    assert fail_failed.status_code == 200
    reexec_failed = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "claude"},
        headers=headers,
    )
    assert reexec_failed.status_code == 200
    assert reexec_failed.json()["task"]["status"] == "in_progress"

    fail_for_opencode = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/fail",
        json={"reason": "Teste de disparo no OpenCode", "is_blocked": False},
        headers=headers,
    )
    assert fail_for_opencode.status_code == 200
    reexec_opencode = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "opencode"},
        headers=headers,
    )
    assert reexec_opencode.status_code == 200
    oc_body = reexec_opencode.json()
    assert oc_body["agent_profile"] == "opencode"
    assert oc_body["agent_route"] == "/ia/opencode?session=pty-sess-exec-1"
    assert oc_body["task"]["status"] == "in_progress"
    assert oc_body["task"]["assigned_agent"] == "opencode"

    # Enviar para review e completed -> ambos bloqueados para /execute
    submit_ok = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/submit",
        json={"summary": "Tudo ok", "dev_commit_sha": "abc1234", "execute_verification": False},
        headers=headers,
    )
    assert submit_ok.status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
            json={"agent_profile": "agy"},
            headers=headers,
        )
    ).status_code == 400

    approve_ok = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/approve",
        json={},
        headers=headers,
    )
    assert approve_ok.status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
            json={"agent_profile": "agy"},
            headers=headers,
        )
    ).status_code == 400

    # Tarefa em interview e tarefa planejada sem contrato -> HTTP 400
    interview_task = (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks",
            json={"title": "Ainda em entrevista"},
            headers=headers,
        )
    ).json()
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{interview_task['id']}/execute",
            json={"agent_profile": "agy"},
            headers=headers,
        )
    ).status_code == 400

    # Falha no banco após spawn dispara rollback da sessão PTY e limpeza do marcador
    planned_2 = (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks",
            json={
                "title": "Teste rollback de banco",
                "plan_markdown": "Plano ok",
                "target_files": ["a.py"],
                "acceptance_criteria": ["OK"],
                "verification_command": "echo OK",
            },
            headers=headers,
        )
    ).json()
    bridge_calls.clear()
    import src.slices.dev_tasks.service as dev_tasks_service

    async def boom_claim(*args: object, **kwargs: object) -> object:
        raise RuntimeError("DB failure simulated")

    monkeypatch.setattr(dev_tasks_service, "claim_dev_task", boom_claim)
    with pytest.raises(RuntimeError, match="DB failure simulated"):
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{planned_2['id']}/execute",
            json={"agent_profile": "agy"},
            headers=headers,
        )
    cmds = [c.get("cmd") for c in bridge_calls]
    assert "create" in cmds
    assert "close" in cmds
    assert "clear_active_task_marker" in cmds


@pytest.mark.asyncio
async def test_dev_tasks_stage_counts_endpoint(client: AsyncClient) -> None:
    headers_a, ws_a = await _setup_workspace(
        client, "counts_a@softforge.com", "Counts Workspace A"
    )
    headers_b, ws_b = await _setup_workspace(
        client, "counts_b@softforge.com", "Counts Workspace B"
    )

    plan_payload = {
        "plan_markdown": "## Plano completo\n- Implementar contadores",
        "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
        "acceptance_criteria": ["Contagem por estágio exata"],
        "verification_command": "echo OK",
    }

    # 1) 1 tarefa em interview
    res_interview = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Entrevista", "slice_name": "dev_tasks"},
        headers=headers_a,
    )
    assert res_interview.status_code == 201

    # 2) 2 tarefas em planned (incluindo alias legado 'todo')
    res_planned = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Plano 1", "slice_name": "dev_tasks", **plan_payload},
        headers=headers_a,
    )
    assert res_planned.status_code == 201
    planned_id = res_planned.json()["id"]

    res_todo = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={
            "title": "Tarefa Plano Todo",
            "slice_name": "dev_tasks",
            "initial_status": "todo",
            **plan_payload,
        },
        headers=headers_a,
    )
    assert res_todo.status_code == 201
    assert res_todo.json()["status"] == "planned"

    # 3) 1 tarefa em in_progress
    res_exec = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Execução", "slice_name": "dev_tasks", **plan_payload},
        headers=headers_a,
    )
    assert res_exec.status_code == 201
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{res_exec.json()['id']}/claim",
            json={"agent_name": "antigravity"},
            headers=headers_a,
        )
    ).status_code == 200

    # 4) 1 tarefa em review
    res_review = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Homologação", "slice_name": "dev_tasks", **plan_payload},
        headers=headers_a,
    )
    assert res_review.status_code == 201
    rev_id = res_review.json()["id"]
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{rev_id}/claim",
            json={"agent_name": "antigravity"},
            headers=headers_a,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{rev_id}/submit",
            json={
                "summary": "Pronta para revisão",
                "dev_commit_sha": "abc1234",
                "execute_verification": False,
            },
            headers=headers_a,
        )
    ).status_code == 200

    # 5) 1 tarefa em completed
    res_done = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Concluída", "slice_name": "dev_tasks", **plan_payload},
        headers=headers_a,
    )
    assert res_done.status_code == 201
    done_id = res_done.json()["id"]
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{done_id}/claim",
            json={"agent_name": "antigravity"},
            headers=headers_a,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{done_id}/submit",
            json={
                "summary": "Concluída",
                "dev_commit_sha": "def5678",
                "execute_verification": False,
            },
            headers=headers_a,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{done_id}/approve",
            json={},
            headers=headers_a,
        )
    ).status_code == 200

    # 6) 1 tarefa blocked e 1 tarefa failed (agregam juntas em blocked = 2)
    res_blocked = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Bloqueada", "slice_name": "dev_tasks"},
        headers=headers_a,
    )
    assert res_blocked.status_code == 201
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{res_blocked.json()['id']}/fail",
            json={"reason": "Dependência externa", "is_blocked": True},
            headers=headers_a,
        )
    ).status_code == 200

    res_failed = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Falhou", "slice_name": "dev_tasks"},
        headers=headers_a,
    )
    assert res_failed.status_code == 201
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{res_failed.json()['id']}/fail",
            json={"reason": "Erro de build", "is_blocked": False},
            headers=headers_a,
        )
    ).status_code == 200

    # 7) 1 subtarefa em planned (não deve contar com root_only=true)
    res_sub = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={
            "title": "Subtarefa filha",
            "parent_task_id": planned_id,
            "assigned_agent": "claude",
            "verification_command": "echo OK",
        },
        headers=headers_a,
    )
    assert res_sub.status_code == 201

    # 8) Workspace B com 1 tarefa em planned (isolamento multi-tenant)
    res_ws_b = await client.post(
        f"/api/v1/workspaces/{ws_b}/dev-tasks",
        json={"title": "Tarefa Workspace B", "slice_name": "dev_tasks", **plan_payload},
        headers=headers_b,
    )
    assert res_ws_b.status_code == 201

    counts_root_res = await client.get(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/counts",
        headers=headers_a,
    )
    assert counts_root_res.status_code == 200, counts_root_res.text
    assert counts_root_res.json() == {
        "draft": 0,
        "interview": 1,
        "planned": 2,
        "in_progress": 1,
        "review": 1,
        "completed": 1,
        "blocked": 2,
        "attention_total": 4,
        "total": 8,
    }

    counts_all_res = await client.get(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/counts?root_only=false",
        headers=headers_a,
    )
    assert counts_all_res.status_code == 200
    assert counts_all_res.json() == {
        "draft": 0,
        "interview": 1,
        "planned": 3,
        "in_progress": 1,
        "review": 1,
        "completed": 1,
        "blocked": 2,
        "attention_total": 5,
        "total": 9,
    }

    counts_b_res = await client.get(
        f"/api/v1/workspaces/{ws_b}/dev-tasks/counts",
        headers=headers_b,
    )
    assert counts_b_res.status_code == 200
    assert counts_b_res.json() == {
        "draft": 0,
        "interview": 0,
        "planned": 1,
        "in_progress": 0,
        "review": 0,
        "completed": 0,
        "blocked": 0,
        "attention_total": 1,
        "total": 1,
    }


@pytest.mark.asyncio
async def test_dev_tasks_bidirectional_project_integration_and_dev_cwd(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "dev_proj_link@softforge.com", "DevTasks Projects Integration"
    )

    proj_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={
            "name": "Produto Integrado",
            "slug": "produto-integrado",
            "kind": "product",
            "domain": "integrado.redepronta.com",
            "dev_path": "/var/www/dev-integrado.redepronta.com",
            "prod_path": "/var/www/integrado.redepronta.com",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201, proj_res.text
    proj = proj_res.json()

    # 1. Criar DevTask com project_id -> preenche domain_target + project_name/slug/dev_path
    by_pid = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Executar com dev_path do projeto",
            "project_id": proj["id"],
            "plan_markdown": "## Plano",
            "target_files": ["main.py"],
            "acceptance_criteria": ["Passa verify"],
            "verification_command": "echo OK",
        },
        headers=headers,
    )
    assert by_pid.status_code == 201, by_pid.text
    t1 = by_pid.json()
    assert t1["project_id"] == proj["id"]
    assert t1["domain_target"] == "integrado.redepronta.com"
    assert t1["project_name"] == "Produto Integrado"
    assert t1["project_slug"] == "produto-integrado"
    assert t1["project_dev_path"] == "/var/www/dev-integrado.redepronta.com"

    # 2. Criar DevTask apenas com domain_target -> vincula project_id automaticamente
    by_domain = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Vinculada via domain_target",
            "domain_target": "integrado.redepronta.com",
        },
        headers=headers,
    )
    assert by_domain.status_code == 201, by_domain.text
    t2 = by_domain.json()
    assert t2["project_id"] == proj["id"]
    assert t2["project_name"] == "Produto Integrado"

    # 3. Filtro por ?project_id= e ?project=<slug>
    by_slug_list = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks?project=produto-integrado",
        headers=headers,
    )
    assert by_slug_list.status_code == 200
    assert by_slug_list.json()["total"] == 2

    # 4. Disparo /execute prioriza project.dev_path e bloqueia prod_path
    captured_cwds: list[str] = []

    async def fake_bridge(payload: dict[str, object], timeout: float = 3.0) -> dict[str, object]:
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "create":
            captured_cwds.append(str(payload.get("cwd") or ""))
            return {
                "ok": True,
                "session": {
                    "id": "pty-proj-cwd-1",
                    "workspace_id": workspace_id,
                    "user_id": "u1",
                    "user_email": "dev_proj_link@softforge.com",
                    "profile": str(payload.get("profile") or "agy"),
                    "title": str(payload.get("title") or ""),
                    "cwd": str(payload.get("cwd") or ""),
                    "cols": 120,
                    "rows": 34,
                    "pid": 2222,
                    "is_alive": True,
                    "created_at": 1700000000.0,
                    "last_activity_at": 1700000000.0,
                    "attached_clients": 0,
                },
            }
        return {"ok": True}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", fake_bridge)

    blocked_prod = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t1['id']}/execute",
        json={"agent_profile": "agy", "cwd": "/var/www/integrado.redepronta.com"},
        headers=headers,
    )
    assert blocked_prod.status_code == 400

    exec_ok = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t1['id']}/execute",
        json={"agent_profile": "claude"},
        headers=headers,
    )
    assert exec_ok.status_code == 200, exec_ok.text
    assert exec_ok.json()["cwd"] == "/var/www/dev-integrado.redepronta.com"
    assert captured_cwds == ["/var/www/dev-integrado.redepronta.com"]


@pytest.mark.asyncio
async def test_dev_tasks_draft_stage_lifecycle_counts_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_headers, workspace_id = await _setup_workspace(
        client, "draft_owner@softforge.com", "DevTasks Draft Workspace"
    )

    # Mock PTY ativo para comprovar que draft NÃO herda nem cria vínculo automático de sessão PTY
    async def fake_list_sessions(ws_id: str, **kwargs: object) -> list[dict[str, object]]:
        _ = (ws_id, kwargs)
        return [
            {
                "id": "pty-active-other-1",
                "profile": "claude",
                "is_alive": True,
                "task_code": "K7M-9P2",
            }
        ]

    monkeypatch.setattr(terminal_service, "list_terminal_sessions", fake_list_sessions)

    # 1. Criar tarefa em 0. Rascunho ('draft') via API
    draft_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Ideia inicial no Editor de Prompt",
            "instruction": "Objetivo: Validar novo fluxo de criação em Rascunho.",
            "slice_name": "core",
            "task_type": "feature",
            "priority": "medium",
            "initial_status": "draft",
            "domain_target": "softforge.redepronta.com",
        },
        headers=owner_headers,
    )
    assert draft_res.status_code == 201, draft_res.text
    draft_task = draft_res.json()
    assert draft_task["status"] == "draft"
    assert draft_task["terminal_session_id"] is None
    assert draft_task["code"] != "K7M-9P2"

    # 2. Contagens: draft contabilizado em 'draft' e 'total', fora de 'attention_total'
    counts_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/counts",
        headers=owner_headers,
    )
    assert counts_res.status_code == 200
    assert counts_res.json() == {
        "draft": 1,
        "interview": 0,
        "planned": 0,
        "in_progress": 0,
        "review": 0,
        "completed": 0,
        "blocked": 0,
        "attention_total": 0,
        "total": 1,
    }

    # 3. Bloqueios em 0. Rascunho: claim, submit e execute devem falhar com HTTP 400
    claim_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/claim",
        json={"agent_name": "antigravity"},
        headers=owner_headers,
    )
    assert claim_draft.status_code == 400
    assert "rascunho" in claim_draft.json()["message"].lower()

    submit_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/submit",
        json={"summary": "Tentativa", "dev_commit_sha": "abc1234", "execute_verification": False},
        headers=owner_headers,
    )
    assert submit_draft.status_code == 400
    assert "rascunho" in submit_draft.json()["message"].lower()

    exec_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/execute",
        json={"agent_profile": "agy"},
        headers=owner_headers,
    )
    assert exec_draft.status_code == 400

    # 4. Transição explícita draft -> interview via POST /interview e MCP start_interview_dev_task
    interview_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/interview",
        headers=owner_headers,
    )
    assert interview_res.status_code == 200, interview_res.text
    assert interview_res.json()["status"] == "interview"

    # Re-aplicar /interview em tarefa já em interview retorna HTTP 400
    interview_again = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/interview",
        headers=owner_headers,
    )
    assert interview_again.status_code == 400

    # 5. Segunda tarefa em draft fechando plano direto (draft -> planned) e via MCP tool
    draft2_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Rascunho para plano direto", "initial_status": "draft"},
        headers=owner_headers,
    )
    assert draft2_res.status_code == 201
    draft2_id = draft2_res.json()["id"]

    plan_from_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft2_id}/plan",
        json={
            "plan_markdown": "## Plano direto",
            "target_files": ["a.py"],
            "acceptance_criteria": ["Critério ok"],
            "verification_command": "echo OK",
        },
        headers=owner_headers,
    )
    assert plan_from_draft.status_code == 200, plan_from_draft.text
    assert plan_from_draft.json()["status"] == "planned"

    draft3_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Rascunho via MCP interview", "initial_status": "draft"},
        headers=owner_headers,
    )
    assert draft3_res.status_code == 201
    draft3_code = draft3_res.json()["code"]
    mcp_res = await handle_tool_call(
        "start_interview_dev_task",
        {"task_id": draft3_code, "workspace_id": workspace_id, "author": "codex"},
    )
    assert not mcp_res.get("isError")
    assert json.loads(mcp_res["content"][0]["text"])["status"] == "interview"

    # 6. RBAC DELETE: MEMBER pode excluir tarefa em 'draft', mas recebe 403 fora de 'draft'
    member_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "draft_member@softforge.com",
            "password": "Password123!",
            "full_name": "Member Tester",
        },
    )
    assert member_reg.status_code == 201
    member_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "draft_member@softforge.com", "password": "Password123!"},
    )
    assert member_login.status_code == 200
    member_headers = {"Authorization": f"Bearer {member_login.json()['access_token']}"}

    member_user = (
        await db_session.execute(select(User).where(User.email == "draft_member@softforge.com"))
    ).scalar_one()
    db_session.add(
        WorkspaceMember(
            workspace_id=uuid.UUID(workspace_id),
            user_id=member_user.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    await db_session.commit()

    member_draft_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Rascunho do Membro", "initial_status": "draft"},
        headers=member_headers,
    )
    assert member_draft_res.status_code == 201
    member_draft_id = member_draft_res.json()["id"]

    # Member tenta excluir tarefa em 'planned' -> 403
    forbidden_del = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft2_id}",
        headers=member_headers,
    )
    assert forbidden_del.status_code == 403

    # Member exclui tarefa em 'draft' -> 204
    ok_del_draft = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{member_draft_id}",
        headers=member_headers,
    )
    assert ok_del_draft.status_code == 204

    # Owner exclui tarefa em 'planned' -> 204
    owner_del_planned = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft2_id}",
        headers=owner_headers,
    )
    assert owner_del_planned.status_code == 204
