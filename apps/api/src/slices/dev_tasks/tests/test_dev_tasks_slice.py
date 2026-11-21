import json
import sys

import pytest
from httpx import AsyncClient

from src.slices.dev_tasks.mcp import handle_tool_call
from src.slices.dev_tasks.models import TASK_CODE_RE


@pytest.mark.asyncio
async def test_dev_tasks_api_lifecycle(client: AsyncClient) -> None:
    # 1. Usuário cria conta e obtém token
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "agent_tester@softforge.com",
            "password": "Password123!",
            "full_name": "Agent Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "agent_tester@softforge.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 2. Cria workspace
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "DevTasks AI Workspace"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 3. Cria tarefa de desenvolvimento (Agente Autônomo)
    create_payload = {
        "title": "Criar slice de testes e MCP",
        "instruction": "Implementar endpoints REST e protocolo stdio MCP na fatia dev_tasks",
        "slice_name": "dev_tasks",
        "task_type": "feature",
        "priority": "high",
        "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
        "acceptance_criteria": ["Rotas respondem 200/201", "Verificação estrita aprovada"],
        "verification_command": "echo Success",
        "git_branch": "feature/dev-tasks",
    }
    task_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json=create_payload,
        headers=headers,
    )
    assert task_res.status_code == 201, task_res.text
    task_data = task_res.json()
    assert task_data["title"] == create_payload["title"]
    assert task_data["task_number"] == 1
    assert TASK_CODE_RE.match(task_data["code"])
    assert task_data["formatted_number"] == task_data["code"]
    assert task_data["slice_name"] == "dev_tasks"
    assert task_data["instruction"] == create_payload["instruction"]
    assert task_data["status"] == "todo"
    task_id = task_data["id"]
    task_code = task_data["code"]

    # 4. Listar tarefas com filtros (incluindo slice_name)
    list_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks?status=todo&priority=high&slice_name=dev_tasks",
        headers=headers,
    )
    assert list_res.status_code == 200
    assert list_res.json()["total"] >= 1

    # 5. Obter detalhes da tarefa pelo UUID, pelo código XXX-XXX (e minúsculo sem hífen) e pelo número legado (1)
    get_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert get_res.status_code == 200
    assert get_res.json()["id"] == task_id

    get_by_code = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}",
        headers=headers,
    )
    assert get_by_code.status_code == 200
    assert get_by_code.json()["id"] == task_id

    compact_lower = task_code.replace("-", "").lower()
    get_by_compact = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{compact_lower}",
        headers=headers,
    )
    assert get_by_compact.status_code == 200
    assert get_by_compact.json()["id"] == task_id

    get_by_num = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/1",
        headers=headers,
    )
    assert get_by_num.status_code == 200
    assert get_by_num.json()["id"] == task_id
    assert get_by_num.json()["formatted_number"] == task_code

    # 6. Atualizar tarefa
    patch_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        json={"priority": "urgent"},
        headers=headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["priority"] == "urgent"

    # 7. Agente assume a tarefa (claim)
    claim_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_res.status_code == 200
    assert claim_res.json()["status"] == "in_progress"
    assert claim_res.json()["assigned_agent"] == "antigravity"

    # 8. Adicionar anotação de progresso (notes)
    note_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/notes",
        json={
            "author": "antigravity",
            "note_type": "progress",
            "content": "Código do router e service implementados.",
        },
        headers=headers,
    )
    assert note_res.status_code == 201
    assert note_res.json()["author"] == "antigravity"

    # 9. Concluir tarefa com verificação estrita aprovada (echo Success)
    complete_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/complete",
        json={"summary": "Funcionalidade entregue com sucesso", "execute_verification": True},
        headers=headers,
    )
    assert complete_res.status_code == 200
    assert complete_res.json()["status"] == "completed"

    # 10. Excluir tarefa (requer ADMIN)
    del_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert del_res.status_code == 204

    # 11. Verificar que retorna 404 após exclusão
    get_del = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert get_del.status_code == 404


@pytest.mark.asyncio
async def test_dev_tasks_strict_verification_guardrail(client: AsyncClient) -> None:
    # 1. Registrar usuário e obter token
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "guardrail_tester@softforge.com",
            "password": "Password123!",
            "full_name": "Guardrail Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "guardrail_tester@softforge.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 2. Criar workspace
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Guardrail Test Workspace"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 3. Criar tarefa com comando que propositalmente falha
    cmd_fail = "cmd.exe /c exit 1" if sys.platform == "win32" else "exit 1"
    task_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Tarefa com guardrail com falha",
            "verification_command": cmd_fail,
        },
        headers=headers,
    )
    assert task_res.status_code == 201
    task_id = task_res.json()["id"]

    # 4. Tentar concluir com verificação estrita -> deve falhar com 400
    complete_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/complete",
        json={"summary": "Tentando forçar conclusão", "execute_verification": True},
        headers=headers,
    )
    assert complete_res.status_code == 400
    assert "verificação estrita falhou" in complete_res.json()["message"].lower()

    # 5. Garantir que a tarefa NÃO foi marcada como concluída
    check_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert check_res.json()["status"] != "completed"

    # 6. Reportar falha explícita via /fail
    fail_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/fail",
        json={"reason": "Testes falharam no guardrail", "is_blocked": True, "blocker_details": "Exit code 1"},
        headers=headers,
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "blocked"


@pytest.mark.asyncio
async def test_dev_tasks_mcp_tools(client: AsyncClient) -> None:
    # 1. Registrar usuário e criar workspace
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "mcp_tester@softforge.com",
            "password": "Password123!",
            "full_name": "MCP Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "mcp_tester@softforge.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "MCP Integration Workspace"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 2. Chamar ferramenta MCP create_dev_task
    create_call = await handle_tool_call(
        "create_dev_task",
        {
            "workspace_id": workspace_id,
            "title": "Tarefa criada via MCP",
            "instruction": "Criada pelo agente através do protocolo MCP",
            "slice_name": "storage",
            "task_type": "refactor",
            "priority": "high",
            "verification_command": "echo MCP_OK",
        },
    )
    assert not create_call.get("isError")
    task_created = json.loads(create_call["content"][0]["text"])
    assert task_created["task_number"] == 1
    assert TASK_CODE_RE.match(task_created["code"])
    assert task_created["formatted_number"] == task_created["code"]
    assert task_created["slice_name"] == "storage"
    assert task_created["instruction"] == "Criada pelo agente através do protocolo MCP"
    mcp_code = task_created["code"]

    # 3. Chamar ferramenta MCP claim_dev_task usando o código único XXX-XXX
    claim_call = await handle_tool_call(
        "claim_dev_task",
        {
            "workspace_id": workspace_id,
            "task_id": mcp_code,
            "agent_name": "antigravity",
        },
    )
    assert not claim_call.get("isError")
    claimed_task = json.loads(claim_call["content"][0]["text"])
    assert claimed_task["status"] == "in_progress"

    # 4. Chamar ferramenta MCP log_dev_task_progress pelo código XXX-XXX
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

    # 5. Chamar ferramenta MCP complete_dev_task mantendo também retrocompatibilidade com "1"
    complete_call = await handle_tool_call(
        "complete_dev_task",
        {
            "workspace_id": workspace_id,
            "task_id": "1",
            "summary": "Finalizado via MCP",
        },
    )
    assert not complete_call.get("isError")
    completed_task = json.loads(complete_call["content"][0]["text"])
    assert completed_task["status"] == "completed"


@pytest.mark.asyncio
async def test_dev_tasks_pty_session_linking_and_second_task(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "pty_link_tester@softforge.com",
            "password": "Password123!",
            "full_name": "PTY Link Tester",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "pty_link_tester@softforge.com", "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "PTY Link Workspace"},
        headers=headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # Simula ambiente de sessão PTY ativa com código provisório K7M-9P2
    monkeypatch.setenv("SOFTFORGE_TERMINAL_SESSION_ID", "sess-pty-001")
    monkeypatch.setenv("SOFTFORGE_PROVISIONAL_TASK_CODE", "K7M-9P2")

    # 1ª tarefa criada na aba adota o código provisório K7M-9P2 e vincula terminal_session_id
    t1_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Primeira tarefa na aba"},
        headers=headers,
    )
    assert t1_res.status_code == 201
    t1 = t1_res.json()
    assert t1["code"] == "K7M-9P2"
    assert t1["terminal_session_id"] == "sess-pty-001"

    # 2ª tarefa criada na mesma aba gera um NOVO código XXX-XXX único sem colidir com K7M-9P2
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

    # Tarefa avulsa assumida (claim) em outra sessão passa a vincular essa sessão
    monkeypatch.delenv("SOFTFORGE_TERMINAL_SESSION_ID", raising=False)
    monkeypatch.delenv("SOFTFORGE_PROVISIONAL_TASK_CODE", raising=False)
    t3_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Tarefa pendente sem sessão"},
        headers=headers,
    )
    assert t3_res.status_code == 201
    t3 = t3_res.json()
    assert t3["terminal_session_id"] is None

    claim_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t3['code']}/claim",
        json={"agent_name": "antigravity", "terminal_session_id": "sess-pty-002"},
        headers=headers,
    )
    assert claim_res.status_code == 200
    assert claim_res.json()["terminal_session_id"] == "sess-pty-002"
