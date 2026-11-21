import json
import sys

import pytest
from httpx import AsyncClient

from src.config import settings
from src.core.errors import AppException
from src.slices.dev_tasks.mcp import handle_tool_call
from src.slices.dev_tasks.models import TASK_CODE_RE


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
