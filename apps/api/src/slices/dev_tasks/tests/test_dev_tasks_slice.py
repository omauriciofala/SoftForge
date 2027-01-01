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
from src.slices.projects.models import Project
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


async def _create_planned_root_task(
    client: AsyncClient,
    workspace_id: str,
    headers: dict[str, str],
    *,
    title: str,
    plan_payload: dict[str, object] | None = None,
    **extra_fields: object,
) -> dict:
    """Helper de teste para percorrer o ciclo canônico draft/new -> interview -> planned."""
    create_payload: dict[str, object] = {"title": title, "initial_status": "new", **extra_fields}
    if "project_id" not in extra_fields:
        create_payload.setdefault("domain_target", "sf.exemplo.com")
    res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json=create_payload,
        headers=headers,
    )
    assert res.status_code == 201, res.text
    task = res.json()

    iv = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task['id']}/interview",
        headers=headers,
    )
    assert iv.status_code == 200, iv.text

    effective_plan = plan_payload or {
        "plan_markdown": "## Plano completo",
        "target_files": ["a.py"],
        "acceptance_criteria": ["Critério OK"],
        "verification_command": "echo OK",
    }
    pl = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task['id']}/plan",
        json=effective_plan,
        headers=headers,
    )
    assert pl.status_code == 200, pl.text
    return pl.json()


async def _create_dev_project(client: AsyncClient, workspace_id: str, headers: dict[str, str]) -> None:
    """Projeto com pasta DEV própria: sem ela a API recusa executar tarefa de código."""
    res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={
            "name": "SoftForge DEV",
            "slug": "softforge-dev",
            "kind": "product",
            "domain": "sf.exemplo.com",
            "dev_path": "/var/www/dev-sf.exemplo.com",
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text


@pytest.mark.asyncio
async def test_code_task_without_dev_path_is_refused(client: AsyncClient) -> None:
    """Sem pasta DEV no projeto, executar tarefa de código dá uma recusa clara."""
    headers, workspace_id = await _setup_workspace(
        client, "no_dev_path@softforge.com", "Sem Pasta DEV"
    )
    task = await _create_planned_root_task(client, workspace_id, headers, title="Sem pasta DEV")
    res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task['id']}/execute",
        json={"agent_profile": "agy"},
        headers=headers,
    )
    assert res.status_code == 400
    assert "não tem pasta de desenvolvimento neste servidor" in res.text


@pytest.mark.asyncio
async def test_dev_tasks_api_6stage_lifecycle(client: AsyncClient) -> None:
    headers, workspace_id = await _setup_workspace(
        client, "agent_tester@softforge.com", "DevTasks AI Workspace"
    )

    # 1. Tarefa-raiz com initial_status inválido ('interview', 'planned', 'todo') deve falhar com HTTP 400
    for forbidden_initial in ("interview", "planned", "todo"):
        bad_create = await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks",
            json={
                "title": f"Tentativa direto em {forbidden_initial}",
                "initial_status": forbidden_initial,
                "plan_markdown": "## Plano",
                "target_files": ["a.py"],
                "acceptance_criteria": ["OK"],
                "verification_command": "echo OK",
            },
            headers=headers,
        )
        assert bad_create.status_code == 400

    # 2. Criar tarefa sem initial_status (mesmo enviando contrato completo) -> nasce em 'draft' (1. Aberta · Rascunho)
    task_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Criar slice de testes e MCP",
            "instruction": "Implementar endpoints REST e protocolo stdio MCP na fatia dev_tasks",
            "slice_name": "dev_tasks",
            "task_type": "feature",
            "priority": "high",
            "git_branch": "feature/dev-tasks",
            "plan_markdown": "## Rascunho prévio ignorado para auto-promoção",
            "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
        },
        headers=headers,
    )
    assert task_res.status_code == 201, task_res.text
    task_data = task_res.json()
    assert task_data["status"] == "draft"
    assert task_data["task_number"] == 1
    assert TASK_CODE_RE.match(task_data["code"])
    task_id = task_data["id"]
    task_code = task_data["code"]

    # Em draft: start_interview rejeita orientando confirmar primeiro; plan e claim também falham
    iv_before_confirm = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/interview",
        headers=headers,
    )
    assert iv_before_confirm.status_code == 400
    assert "confirme o rascunho em '1. aberta' primeiro" in iv_before_confirm.json()["message"].lower()

    plan_from_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/plan",
        json={
            "plan_markdown": "## Plano direto proibido",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
        },
        headers=headers,
    )
    assert plan_from_draft.status_code == 400

    claim_from_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_from_draft.status_code == 400

    # 3. Confirmar proposta: draft -> new ('1. Aberta')
    confirm_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/confirm-new",
        json={"author": "Operador"},
        headers=headers,
    )
    assert confirm_res.status_code == 200, confirm_res.text
    assert confirm_res.json()["status"] == "new"
    assert any("confirmado em '1. aberta'" in n["content"].lower() for n in confirm_res.json()["notes"])

    # Aliases retroativos e canônicos de filtro (?status=abertas / aberta / nova)
    list_abertas = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks?status=abertas",
        headers=headers,
    )
    assert list_abertas.status_code == 200
    assert any(item["code"] == task_code for item in list_abertas.json()["items"])

    list_nova_alias = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks?status=nova",
        headers=headers,
    )
    assert list_nova_alias.status_code == 200
    assert any(item["code"] == task_code for item in list_nova_alias.json()["items"])

    # Reconfirmar em 'new' falha; plan direto em 'new' falha; PATCH status livre falha (422)
    reconfirm_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/confirm-new",
        headers=headers,
    )
    assert reconfirm_res.status_code == 400

    plan_from_new = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/plan",
        json={
            "plan_markdown": "## Plano pulando entrevista",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
        },
        headers=headers,
    )
    assert plan_from_new.status_code == 400

    patch_status_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}",
        json={"status": "planned"},
        headers=headers,
    )
    assert patch_status_res.status_code == 422
    assert (
        await client.get(f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}", headers=headers)
    ).json()["status"] == "new"

    patch_title_res = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}",
        json={"title": "Criar slice de testes e MCP"},
        headers=headers,
    )
    assert patch_title_res.status_code == 200

    # 4. Iniciar entrevista: new -> interview ('2. Entrevista')
    iv_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/interview",
        headers=headers,
    )
    assert iv_res.status_code == 200, iv_res.text
    assert iv_res.json()["status"] == "interview"

    # Tentar claim diretamente em 'interview' -> deve falhar com HTTP 400
    bad_claim = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert bad_claim.status_code == 400
    assert "entrevista" in bad_claim.json()["message"].lower()

    # Tentar fechar '3. Plano' com contrato incompleto -> HTTP 422/400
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

    # 5. Fechar contrato completo em '3. Plano' (planned)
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

    # 5b. Reabrir entrevista (planned -> interview) preservando plano e contrato, depois refechar plano
    reopen_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/reopen-interview",
        json={"reason": "Ajustar critério adicional da entrevista", "author": "Operador"},
        headers=headers,
    )
    assert reopen_res.status_code == 200, reopen_res.text
    reopened = reopen_res.json()
    assert reopened["status"] == "interview"
    assert reopened["plan_markdown"] == "## Plano\n1. Implementar\n2. Testar"
    assert reopened["target_files"] == ["apps/api/src/slices/dev_tasks/router.py"]
    assert reopened["verification_command"] == "echo Success"
    assert any("plano preservado" in n["content"].lower() for n in reopened["notes"])

    plan_again = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/plan",
        json={
            "interview_summary": "Alinhado em entrevista + revisão.",
            "plan_markdown": "## Plano\n1. Implementar\n2. Testar",
            "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
            "acceptance_criteria": ["Rotas respondem 200/201", "Verificação estrita aprovada"],
            "verification_command": "echo Success",
            "author": "antigravity",
        },
        headers=headers,
    )
    assert plan_again.status_code == 200
    assert plan_again.json()["status"] == "planned"

    # 6. Listar por status 'planned' e alias legado 'todo'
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

    # 7. Consultar por UUID, código, código compacto e número legado
    for ref in (task_id, task_code, task_code.replace("-", "").lower(), "1"):
        get_res = await client.get(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{ref}",
            headers=headers,
        )
        assert get_res.status_code == 200
        assert get_res.json()["id"] == task_id

    # 8. Assumir tarefa em '3. Plano' -> '4. Em Execução' (in_progress)
    claim_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_res.status_code == 200
    assert claim_res.json()["status"] == "in_progress"
    assert claim_res.json()["assigned_agent"] == "antigravity"

    # 9. Registrar nota de progresso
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

    # 10. Tentar entregar Tarefa-Mãe sem dev_commit_sha -> HTTP 400
    no_sha_submit = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/submit",
        json={"summary": "Entrega sem commit", "execute_verification": True},
        headers=headers,
    )
    assert no_sha_submit.status_code == 400

    # 11. Entregar Tarefa-Mãe com guardrail e SHA -> vai para '5. Homologação' (review)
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

    # 12. Devolver de '5. Homologação' -> retorna para '3. Plano' (planned)
    ret_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_code}/return",
        json={"reason": "Ajustar detalhe de UI"},
        headers=headers,
    )
    assert ret_res.status_code == 200
    assert ret_res.json()["status"] == "planned"

    # 13. Reassumir, reentregar para 'review' e aprovar manualmente ('Concluir')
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

    # 14. Excluir e validar 404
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

    # Criar Tarefa-Mãe seguindo fluxo new -> interview -> plan
    parent = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Orquestrar entrega multi-agente",
        slice_name="dev_tasks",
        domain_target="sf.exemplo.com",
        plan_payload={
            "plan_markdown": "Plano completo",
            "target_files": ["a.py", "b.tsx"],
            "acceptance_criteria": ["Backend ok", "Frontend ok"],
            "verification_command": "echo OK",
        },
    )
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

    # Agora Tarefa-Mãe mostra 2/2 concluídas e pode avançar para 'review' (5. Homologação)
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
        json={"domain_target": "sf.exemplo.com", "prod_version": "v1.1.18"},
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
    planned_task = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Tarefa com guardrail com falha",
        plan_payload={
            "plan_markdown": "Plano com comando falho",
            "target_files": ["x.py"],
            "acceptance_criteria": ["Passar"],
            "verification_command": cmd_fail,
        },
    )
    task_id = planned_task["id"]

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
    assert task_created["status"] == "draft"
    mcp_code = task_created["code"]

    # start_interview em draft via MCP -> isError True orientando confirmar primeiro
    bad_iv_call = await handle_tool_call(
        "start_interview_dev_task",
        {"workspace_id": workspace_id, "task_id": mcp_code, "author": "antigravity"},
    )
    assert bad_iv_call.get("isError") is True
    assert "confirme o rascunho em '1. aberta' primeiro" in bad_iv_call["content"][0]["text"].lower()

    # confirm_dev_task (draft -> new) e start_interview_dev_task (new -> interview)
    confirm_call = await handle_tool_call(
        "confirm_dev_task",
        {"workspace_id": workspace_id, "task_id": mcp_code, "author": "Operador"},
    )
    assert not confirm_call.get("isError")
    assert json.loads(confirm_call["content"][0]["text"])["status"] == "new"

    iv_call = await handle_tool_call(
        "start_interview_dev_task",
        {"workspace_id": workspace_id, "task_id": mcp_code, "author": "antigravity"},
    )
    assert not iv_call.get("isError")
    assert json.loads(iv_call["content"][0]["text"])["status"] == "interview"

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

    # reabrir entrevista via MCP (planned -> interview preservando plano) e refechar plano
    reopen_call = await handle_tool_call(
        "reopen_interview_dev_task",
        {
            "workspace_id": workspace_id,
            "task_id": mcp_code,
            "reason": "Revisar critério via MCP",
            "author": "Operador",
        },
    )
    assert not reopen_call.get("isError")
    reopened_mcp = json.loads(reopen_call["content"][0]["text"])
    assert reopened_mcp["status"] == "interview"
    assert reopened_mcp["plan_markdown"] == "## Plano MCP\n1. Refatorar"

    replan_call = await handle_tool_call(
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
    assert not replan_call.get("isError")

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
    assert t1["status"] == "draft"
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
    t3 = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Tarefa planejada sem sessão",
        plan_payload={
            "plan_markdown": "Plano pronto",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
        },
    )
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
    await _create_dev_project(client, workspace_id, headers)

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
    planned_task = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Executar diretamente da UI",
        slice_name="dev_tasks",
        domain_target="sf.exemplo.com",
        plan_payload={
            "plan_markdown": "## Plano completo\n- Criar endpoint",
            "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
            "acceptance_criteria": ["Disparar PTY"],
            "verification_command": "pytest apps/api/src/slices/dev_tasks/tests/test_dev_tasks_slice.py",
        },
    )
    task_id = planned_task["id"]
    task_code = planned_task["code"]

    # RBAC: MEMBER não pode executar (HTTP 403) nem reabrir entrevista (HTTP 403)
    forbidden_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy"},
        headers=member_headers,
    )
    assert forbidden_res.status_code == 403
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/reopen-interview",
            json={"reason": "Tentativa sem admin"},
            headers=member_headers,
        )
    ).status_code == 403

    # Reject production cwd -> HTTP 400
    prod_cwd_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy", "cwd": "/var/www/sf.exemplo.com"},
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
    assert exec_body["cwd"] == "/var/www/dev-sf.exemplo.com"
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
            json={"title": "Ainda em entrevista", "initial_status": "new"},
            headers=headers,
        )
    ).json()
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{interview_task['id']}/interview",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{interview_task['id']}/execute",
            json={"agent_profile": "agy"},
            headers=headers,
        )
    ).status_code == 400

    # Falha no banco após spawn dispara rollback da sessão PTY e limpeza do marcador
    planned_2 = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Teste rollback de banco",
        plan_payload={
            "plan_markdown": "Plano ok",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
        },
    )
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

    # 0) 1 tarefa em draft e 1 tarefa em new (fora de attention_total)
    res_draft = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Rascunho", "slice_name": "dev_tasks"},
        headers=headers_a,
    )
    assert res_draft.status_code == 201
    assert res_draft.json()["status"] == "draft"

    res_new = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Nova Confirmada", "slice_name": "dev_tasks", "initial_status": "new"},
        headers=headers_a,
    )
    assert res_new.status_code == 201
    assert res_new.json()["status"] == "new"

    # 1) 1 tarefa em interview
    res_interview = await client.post(
        f"/api/v1/workspaces/{ws_a}/dev-tasks",
        json={"title": "Tarefa Entrevista", "slice_name": "dev_tasks", "initial_status": "new"},
        headers=headers_a,
    )
    assert res_interview.status_code == 201
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{res_interview.json()['id']}/interview",
            headers=headers_a,
        )
    ).status_code == 200

    # 2) 2 tarefas em planned
    planned_1 = await _create_planned_root_task(
        client,
        ws_a,
        headers_a,
        title="Tarefa Plano 1",
        slice_name="dev_tasks",
        plan_payload=plan_payload,
    )
    planned_id = planned_1["id"]

    planned_2 = await _create_planned_root_task(
        client,
        ws_a,
        headers_a,
        title="Tarefa Plano 2",
        slice_name="dev_tasks",
        plan_payload=plan_payload,
    )
    assert planned_2["status"] == "planned"

    # 3) 1 tarefa em in_progress
    res_exec = await _create_planned_root_task(
        client,
        ws_a,
        headers_a,
        title="Tarefa Execução",
        slice_name="dev_tasks",
        plan_payload=plan_payload,
    )
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_a}/dev-tasks/{res_exec['id']}/claim",
            json={"agent_name": "antigravity"},
            headers=headers_a,
        )
    ).status_code == 200

    # 4) 1 tarefa em review
    res_review = await _create_planned_root_task(
        client,
        ws_a,
        headers_a,
        title="Tarefa Homologação",
        slice_name="dev_tasks",
        plan_payload=plan_payload,
    )
    rev_id = res_review["id"]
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
    res_done = await _create_planned_root_task(
        client,
        ws_a,
        headers_a,
        title="Tarefa Concluída",
        slice_name="dev_tasks",
        plan_payload=plan_payload,
    )
    done_id = res_done["id"]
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
    await _create_planned_root_task(
        client,
        ws_b,
        headers_b,
        title="Tarefa Workspace B",
        slice_name="dev_tasks",
        plan_payload=plan_payload,
    )

    counts_root_res = await client.get(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/counts",
        headers=headers_a,
    )
    assert counts_root_res.status_code == 200, counts_root_res.text
    assert counts_root_res.json() == {
        "new": 1,
        "draft": 1,
        "interview": 1,
        "planned": 2,
        "in_progress": 1,
        "review": 1,
        "completed": 1,
        "blocked": 2,
        "attention_total": 4,
        "total": 10,
    }

    counts_all_res = await client.get(
        f"/api/v1/workspaces/{ws_a}/dev-tasks/counts?root_only=false",
        headers=headers_a,
    )
    assert counts_all_res.status_code == 200
    assert counts_all_res.json() == {
        "new": 1,
        "draft": 1,
        "interview": 1,
        "planned": 3,
        "in_progress": 1,
        "review": 1,
        "completed": 1,
        "blocked": 2,
        "attention_total": 5,
        "total": 11,
    }

    counts_b_res = await client.get(
        f"/api/v1/workspaces/{ws_b}/dev-tasks/counts",
        headers=headers_b,
    )
    assert counts_b_res.status_code == 200
    assert counts_b_res.json() == {
        "new": 0,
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
            "domain": "integrado.exemplo.com",
            "dev_path": "/var/www/dev-integrado.exemplo.com",
            "prod_path": "/var/www/integrado.exemplo.com",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201, proj_res.text
    proj = proj_res.json()

    # 1. Criar DevTask com project_id -> preenche domain_target + project_name/slug/dev_path
    t1 = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Executar com dev_path do projeto",
        project_id=proj["id"],
        plan_payload={
            "plan_markdown": "## Plano",
            "target_files": ["main.py"],
            "acceptance_criteria": ["Passa verify"],
            "verification_command": "echo OK",
        },
    )
    assert t1["project_id"] == proj["id"]
    assert t1["domain_target"] == "integrado.exemplo.com"
    assert t1["project_name"] == "Produto Integrado"
    assert t1["project_slug"] == "produto-integrado"
    assert t1["project_dev_path"] == "/var/www/dev-integrado.exemplo.com"

    # 2. Criar DevTask apenas com domain_target -> vincula project_id automaticamente
    by_domain = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Vinculada via domain_target",
            "domain_target": "integrado.exemplo.com",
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
        json={"agent_profile": "agy", "cwd": "/var/www/integrado.exemplo.com"},
        headers=headers,
    )
    assert blocked_prod.status_code == 400

    exec_ok = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t1['id']}/execute",
        json={"agent_profile": "claude"},
        headers=headers,
    )
    assert exec_ok.status_code == 200, exec_ok.text
    assert exec_ok.json()["cwd"] == "/var/www/dev-integrado.exemplo.com"
    assert captured_cwds == ["/var/www/dev-integrado.exemplo.com"]


@pytest.mark.asyncio
async def test_dev_tasks_draft_stage_lifecycle_counts_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner_headers, workspace_id = await _setup_workspace(
        client, "draft_owner@softforge.com", "DevTasks Draft Workspace"
    )

    # 1. Criar tarefa em 1. Aberta · Rascunho ('draft') e 1. Aberta ('new') via API
    draft_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Ideia inicial no Editor de Prompt",
            "instruction": "Objetivo: Validar novo fluxo de criação em 1. Aberta · Rascunho.",
            "slice_name": "core",
            "task_type": "feature",
            "priority": "medium",
            "initial_status": "draft",
            "domain_target": "sf.exemplo.com",
        },
        headers=owner_headers,
    )
    assert draft_res.status_code == 201, draft_res.text
    draft_task = draft_res.json()
    assert draft_task["status"] == "draft"
    assert draft_task["terminal_session_id"] is None

    new_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Tarefa humana confirmada em 1. Aberta",
            "instruction": "Objetivo: Validar criação direta em 'new'.",
            "initial_status": "new",
        },
        headers=owner_headers,
    )
    assert new_res.status_code == 201, new_res.text
    assert new_res.json()["status"] == "new"

    # 2. Contagens: draft e new contabilizados fora de 'attention_total'
    counts_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/counts",
        headers=owner_headers,
    )
    assert counts_res.status_code == 200
    assert counts_res.json() == {
        "new": 1,
        "draft": 1,
        "interview": 0,
        "planned": 0,
        "in_progress": 0,
        "review": 0,
        "completed": 0,
        "blocked": 0,
        "attention_total": 0,
        "total": 2,
    }

    # 3. Bloqueios em draft: interview direto, plan direto, claim, submit e execute devem falhar com HTTP 400
    iv_draft = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/interview",
        headers=owner_headers,
    )
    assert iv_draft.status_code == 400
    assert "confirme o rascunho em '1. aberta' primeiro" in iv_draft.json()["message"].lower()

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

    # 4. Transição draft -> new (/confirm-new) -> interview (/interview) -> planned (/plan)
    confirm_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}/confirm-new",
        headers=owner_headers,
    )
    assert confirm_res.status_code == 200, confirm_res.text
    assert confirm_res.json()["status"] == "new"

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

    # 5. Tarefa confirmada via MCP (confirm_dev_task -> start_interview_dev_task)
    draft3_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Rascunho via MCP interview", "initial_status": "draft"},
        headers=owner_headers,
    )
    assert draft3_res.status_code == 201
    draft3_code = draft3_res.json()["code"]
    assert (
        await handle_tool_call(
            "confirm_dev_task",
            {"task_id": draft3_code, "workspace_id": workspace_id, "author": "Operador"},
        )
    ).get("isError") is not True
    mcp_res = await handle_tool_call(
        "start_interview_dev_task",
        {"task_id": draft3_code, "workspace_id": workspace_id, "author": "codex"},
    )
    assert not mcp_res.get("isError")
    assert json.loads(mcp_res["content"][0]["text"])["status"] == "interview"

    # 6. RBAC DELETE: MEMBER pode excluir 'draft' e 'new', mas recebe 403 em 'interview' e 'planned'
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

    member_new_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Nova do Membro", "initial_status": "new"},
        headers=member_headers,
    )
    assert member_new_res.status_code == 201
    member_new_id = member_new_res.json()["id"]

    # Member tenta excluir tarefa em 'interview' -> 403
    forbidden_del = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}",
        headers=member_headers,
    )
    assert forbidden_del.status_code == 403

    # Member exclui tarefa em 'draft' -> 204 e em 'new' -> 204
    ok_del_draft = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{member_draft_id}",
        headers=member_headers,
    )
    assert ok_del_draft.status_code == 204

    ok_del_new = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{member_new_id}",
        headers=member_headers,
    )
    assert ok_del_new.status_code == 204

    # Owner exclui tarefa em 'interview' -> 204
    owner_del_iv = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{draft_task['id']}",
        headers=owner_headers,
    )
    assert owner_del_iv.status_code == 204


@pytest.mark.asyncio
async def test_dev_tasks_interview_assistant_compile_draft_self_eval_and_guardrails(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from src.slices.dev_tasks.models import DevTask
    from src.slices.dev_tasks.service import build_execution_bootstrap_prompt

    headers, workspace_id = await _setup_workspace(
        client, "interview_assistant@softforge.com", "Interview Assistant Workspace"
    )

    # 1. Criar em 'new' e validar bloqueio antes de 'interview'
    new_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Exportar auditoria CSV com filtro de período",
            "instruction": "Permitir exportar logs filtrados em /auditoria sem alterar core/database.py.",
            "slice_name": "audit",
            "initial_status": "new",
        },
        headers=headers,
    )
    assert new_res.status_code == 201
    task_id = new_res.json()["id"]
    task_code = new_res.json()["code"]

    compile_before_iv = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/compile",
        json={},
        headers=headers,
    )
    assert compile_before_iv.status_code == 400

    # 2. Avançar para 2. Entrevista ('interview')
    iv_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview",
        headers=headers,
    )
    assert iv_res.status_code == 200
    assert iv_res.json()["status"] == "interview"

    # Sem interview_summary, draft-plan é bloqueado com HTTP 400
    draft_empty = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/draft-plan",
        json={},
        headers=headers,
    )
    assert draft_empty.status_code == 400

    # 3. Criar conversa vinculada no ai_chat com ruído + decisões reais para compilar
    conv_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/ai-chat/conversations",
        json={"title": "Nova Conversa", "dev_task_id": task_id},
        headers=headers,
    )
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["id"]

    # Inserir mensagens direto na sessão de chat simulando turno longo de entrevista
    from src.slices.ai_chat.models import AiMessage

    db_session.add_all(
        [
            AiMessage(
                conversation_id=uuid.UUID(conv_id),
                workspace_id=uuid.UUID(workspace_id),
                role="user",
                content=(
                    "oi ok perfeito\n"
                    "Decisão: usar streaming CSV diretamente do endpoint de auditoria.\n"
                    "Fora de escopo: não incluir exportação XLSX agora.\n"
                    "Arquivo impactado: `apps/api/src/slices/audit/router.py`\n"
                    "Critério de aceite: garantir cabeçalho Content-Disposition CSV.\n"
                    "Verificação: `pytest src/slices/audit/tests/ -q`"
                ),
            ),
            AiMessage(
                conversation_id=uuid.UUID(conv_id),
                workspace_id=uuid.UUID(workspace_id),
                role="assistant",
                content=(
                    "Risco: consultas grandes devem respeitar limite de 5000 linhas.\n"
                    "Parking lot: exportação agendada fica para v2."
                ),
            ),
        ]
    )
    await db_session.commit()

    # 4. Compilar entrevista (deterministic fallback, sem LLM externo)
    compile_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/compile",
        json={"conversation_id": conv_id, "use_ai": False, "save": True},
        headers=headers,
    )
    assert compile_res.status_code == 200, compile_res.text
    comp_data = compile_res.json()
    assert comp_data["conversation_id"] == conv_id
    assert comp_data["messages_used"] == 2
    assert comp_data["used_llm"] is False
    assert "## Objetivo" in comp_data["compiled_markdown"]
    assert "## Fora de Escopo (Não inclui)" in comp_data["compiled_markdown"]
    assert "apps/api/src/slices/audit/router.py" in comp_data["compiled_markdown"]
    assert comp_data["task"]["interview_summary"] == comp_data["compiled_markdown"]
    assert comp_data["task"]["status"] == "interview"
    assert comp_data["self_evaluation"]["score"] > 0

    # 5. Gerar rascunho de plano ESTRITAMENTE da Compilação editada pelo usuário (ignora chat bruto!)
    edited_compilation = (
        "## Objetivo\n- Exportar auditoria CSV com filtros de período.\n\n"
        "## Contexto\n- Endpoints de auditoria em `/auditoria`.\n\n"
        "## Escopo (Inclui)\n- Endpoint CSV em `apps/api/src/slices/audit/router.py`.\n\n"
        "## Fora de Escopo (Não inclui)\n- Planilha XLSX.\n\n"
        "## Decisões\n- Limitar consulta exportada a 5000 registros.\n\n"
        "## Premissas\n- Tabela `audit_logs` já indexada.\n\n"
        "## Perguntas em Aberto\n- Qual separador usar para clientes Excel PT-BR?\n\n"
        "## Riscos\n- Timeout se período for ilimitado.\n\n"
        "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/audit/router.py`\n- `apps/web/src/features/audit/AuditView.tsx`\n\n"
        "## Critérios de Aceite\n- Endpoint retorna Content-Type text/csv com ponto-e-vírgula.\n\n"
        "## Verificação\n- `pytest src/slices/audit/tests/ -q`\n\n"
        "## Parking Lot\n- Agendamento por email na v2."
    )
    draft_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/interview/draft-plan",
        json={"interview_summary": edited_compilation, "use_ai": False},
        headers=headers,
    )
    assert draft_res.status_code == 200, draft_res.text
    draft_data = draft_res.json()
    assert draft_data["target_files"] == [
        "apps/api/src/slices/audit/router.py",
        "apps/web/src/features/audit/AuditView.tsx",
    ]
    assert draft_data["acceptance_criteria"] == [
        "Endpoint retorna Content-Type text/csv com ponto-e-vírgula."
    ]
    assert draft_data["verification_command"] == "pytest src/slices/audit/tests/ -q"
    assert task_code in draft_data["execution_prompt"]
    assert "AuditView.tsx" in draft_data["plan_markdown"]
    # Autoavaliação deve detectar pergunta em aberto -> needs_attention
    assert draft_data["self_evaluation"]["can_promote_to_plan"] is True
    assert draft_data["self_evaluation"]["readiness"] == "needs_attention"
    assert len(draft_data["self_evaluation"]["open_questions"]) == 1

    # Status continua obrigatoriamente em 'interview' e claim/execute seguem bloqueados
    curr_task = (
        await client.get(f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}", headers=headers)
    ).json()
    assert curr_task["status"] == "interview"
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/claim",
            json={"agent_name": "antigravity"},
            headers=headers,
        )
    ).status_code == 400

    # 6. Remover pergunta em aberto e testar /self-evaluate -> ready (>= 80)
    resolved_compilation = edited_compilation.replace(
        "- Qual separador usar para clientes Excel PT-BR?",
        "- Nenhuma pendência bloqueante registrada.",
    )
    eval_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/self-evaluate",
        json={
            "interview_summary": resolved_compilation,
            "plan_markdown": draft_data["plan_markdown"],
            "target_files": draft_data["target_files"],
            "acceptance_criteria": draft_data["acceptance_criteria"],
            "verification_command": draft_data["verification_command"],
            "execution_prompt": draft_data["execution_prompt"],
            "persist": True,
        },
        headers=headers,
    )
    assert eval_res.status_code == 200
    eval_data = eval_res.json()
    assert eval_data["readiness"] == "ready"
    assert eval_data["score"] == 100
    assert eval_data["open_questions"] == []

    # 7. Promoção explícita para 3. Plano via /plan com execution_prompt
    plan_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/plan",
        json={
            "plan_markdown": draft_data["plan_markdown"],
            "target_files": draft_data["target_files"],
            "acceptance_criteria": draft_data["acceptance_criteria"],
            "verification_command": draft_data["verification_command"],
            "interview_summary": resolved_compilation,
            "execution_prompt": draft_data["execution_prompt"],
            "author": "Operador",
        },
        headers=headers,
    )
    assert plan_res.status_code == 200, plan_res.text
    planned = plan_res.json()
    assert planned["status"] == "planned"
    assert planned["execution_prompt"] == draft_data["execution_prompt"]
    assert planned["self_evaluation"]["score"] == 100

    # Validar que build_execution_bootstrap_prompt injeta o Prompt de Execução Curado
    db_task = await db_session.get(DevTask, uuid.UUID(task_id))
    assert db_task is not None
    bootstrap_prompt = build_execution_bootstrap_prompt(
        db_task, agent_profile="claude", cwd="/var/www/dev-sf.exemplo.com"
    )
    assert "Prompt de Execução Curado:" in bootstrap_prompt
    assert task_code in bootstrap_prompt


@pytest.mark.asyncio
async def test_dev_tasks_interview_terminal_rbac_lifecycle_and_compile(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy import select

    from src.slices.auth.models import User
    from src.slices.dev_tasks import service as dt_service
    from src.slices.terminal import service as term_service
    from src.slices.terminal.schemas import TerminalSessionResponse
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    ws_id = test_workspace["id"]

    # Criar tarefa em '1. Aberta' (new) -> rejeita /interview/terminal antes de entrar em '2. Entrevista'
    res_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
        json={
            "title": "Entrevista TUI embutida H6Y",
            "description": "Embutir terminal TUI com seletor de agente no modal de entrevista.",
            "slice_name": "dev_tasks",
            "status": "new",
        },
    )
    assert res_create.status_code == 201, res_create.text
    task = res_create.json()
    task_id = task["id"]
    task_code = task["code"]

    res_wrong_stage = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/terminal",
        headers=auth_headers,
        json={"agent_profile": "agy"},
    )
    assert res_wrong_stage.status_code == 400

    # Confirmar proposta: draft -> new ('1. Aberta') -> mover para '2. Entrevista'
    res_confirm = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/confirm-new",
        headers=auth_headers,
    )
    assert res_confirm.status_code == 200, res_confirm.text

    res_iv = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview",
        headers=auth_headers,
    )
    assert res_iv.status_code == 200, res_iv.text

    # RBAC negativa: usuário MEMBER recebe 403 em /interview/terminal
    member_email = f"member_iv_{uuid.uuid4().hex[:8]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": member_email, "password": "Password123!", "full_name": "Member IV"},
    )
    member_login = await client.post(
        "/api/v1/auth/login",
        json={"email": member_email, "password": "Password123!"},
    )
    member_headers = {"Authorization": f"Bearer {member_login.json()['access_token']}"}
    u_row = (await db_session.execute(select(User).where(User.email == member_email))).scalar_one()
    db_session.add(
        WorkspaceMember(
            workspace_id=uuid.UUID(ws_id),
            user_id=u_row.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    await db_session.commit()

    res_forbidden = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/terminal",
        headers=member_headers,
        json={"agent_profile": "agy"},
    )
    assert res_forbidden.status_code == 403

    # ADMIN dispara PTY efêmero sem safety-gate e com prompt /grill-me sem sobrescrever task.terminal_session_id
    captured_spawn_kwargs: dict = {}

    async def fake_spawn(**kwargs) -> TerminalSessionResponse:
        captured_spawn_kwargs.update(kwargs)
        return TerminalSessionResponse(
            id="iv-tui-sess-01",
            workspace_id=ws_id,
            user_id=str(kwargs["user_id"]),
            user_email=kwargs["user_email"],
            profile=kwargs["profile"],
            title=task_code,
            cwd=kwargs["cwd"] or "/srv/agentes",
            cols=kwargs.get("cols", 120),
            rows=kwargs.get("rows", 34),
            pid=51515,
            is_alive=True,
            exit_code=None,
            created_at=1700000000.0,
            last_activity_at=1700000000.0,
            attached_clients=0,
            execution_target="host",
            activity_state="idle",
            task_code=task_code,
            task_persisted=False,
        )

    monkeypatch.setattr(dt_service, "spawn_agent_session_for_task", fake_spawn)

    res_start = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/terminal",
        headers=auth_headers,
        json={"agent_profile": "agy", "cols": 130, "rows": 36},
    )
    assert res_start.status_code == 200, res_start.text
    started = res_start.json()
    assert started["session_id"] == "iv-tui-sess-01"
    assert started["agent_profile"] == "agy"
    # Sem pasta DEV no projeto, a ponte escolhe onde abrir e a resposta mostra essa pasta
    assert captured_spawn_kwargs["cwd"] == ""
    assert started["cwd"] == "/srv/agentes"
    assert started["prompt_preview"].startswith("/grill-me ")
    assert captured_spawn_kwargs["active_task_marker"] is None
    assert captured_spawn_kwargs["ephemeral"] is True
    assert captured_spawn_kwargs["skip_permissions"] is True
    assert started["task"]["terminal_session_id"] is None

    # Compilar com terminal_session_id incorpora transcrição limpa do RingBuffer PTY
    async def fake_transcript(*, workspace_id: uuid.UUID, session_id: str, max_chars: int = 24000) -> str:
        _ = (workspace_id, max_chars)
        assert session_id == "iv-tui-sess-01"
        return (
            "Decisão: Manter 3 abas no InterviewWorkspaceModal.\n"
            "Arquivo: `apps/web/src/features/dev_tasks/InterviewWorkspaceModal.tsx`\n"
            "Critério de aceite: Preservar TUI viva ao trocar abas.\n"
            "./tools/sf-cli/target/release/sf audit-design"
        )

    monkeypatch.setattr(term_service, "get_terminal_session_transcript", fake_transcript)

    res_compile = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/compile",
        headers=auth_headers,
        json={
            "terminal_session_id": "iv-tui-sess-01",
            "use_ai": False,
            "save": True,
        },
    )
    assert res_compile.status_code == 200, res_compile.text
    compiled = res_compile.json()["compiled_markdown"]
    assert "InterviewWorkspaceModal.tsx" in compiled
    assert "Manter 3 abas" in compiled


@pytest.mark.asyncio
async def test_dev_task_interview_terminal_persistent_and_clean_tui(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.slices.dev_tasks.service as dt_service
    from src.slices.terminal.schemas import TerminalSessionResponse

    headers, ws_id = await _setup_workspace(
        client,
        f"dt_iv_pers_{uuid.uuid4().hex[:6]}@softforge.com",
        "DevTasks Interview Persistent Workspace",
    )

    res_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=headers,
        json={
            "title": "Entrevista persistente KCZ",
            "slice_name": "dev_tasks",
            "initial_status": "new",
        },
    )
    assert res_create.status_code == 201, res_create.text
    task = res_create.json()
    task_id = task["id"]
    task_code = task["code"]

    res_iv = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview",
        headers=headers,
    )
    assert res_iv.status_code == 200, res_iv.text

    # Rejeita cwd de produção
    res_bad_cwd = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/terminal",
        headers=headers,
        json={
            "agent_profile": "claude",
            "persistent": True,
            "send_initial_prompt": False,
            "cwd": "/var/www/sf.exemplo.com",
        },
    )
    assert res_bad_cwd.status_code == 400

    captured_calls: list[dict] = []
    call_counter = 0

    async def fake_spawn(**kwargs) -> TerminalSessionResponse:
        nonlocal call_counter
        call_counter += 1
        captured_calls.append(dict(kwargs))
        sid = f"iv-pers-sess-{call_counter:02d}"
        return TerminalSessionResponse(
            id=sid,
            workspace_id=ws_id,
            user_id=str(kwargs["user_id"]),
            user_email=kwargs["user_email"],
            profile=kwargs["profile"],
            title=task_code,
            cwd=kwargs["cwd"],
            cols=kwargs.get("cols", 120),
            rows=kwargs.get("rows", 34),
            pid=52520 + call_counter,
            is_alive=True,
            exit_code=None,
            created_at=1700000100.0 + call_counter,
            last_activity_at=1700000100.0 + call_counter,
            attached_clients=0,
            execution_target="host",
            activity_state="idle",
            task_code=task_code,
            task_persisted=not kwargs.get("ephemeral", False),
        )

    monkeypatch.setattr(dt_service, "spawn_agent_session_for_task", fake_spawn)

    # 1) persistent=True + send_initial_prompt=False -> TUI limpo, ephemeral=False, active_task_marker=None
    res_clean = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/terminal",
        headers=headers,
        json={
            "agent_profile": "claude",
            "persistent": True,
            "send_initial_prompt": False,
            "cwd": "/var/www/dev2-carroz.exemplo.com",
        },
    )
    assert res_clean.status_code == 200, res_clean.text
    body_clean = res_clean.json()
    assert body_clean["session_id"] == "iv-pers-sess-01"
    assert body_clean["cwd"] == "/var/www/dev2-carroz.exemplo.com"
    assert body_clean["prompt_preview"] == ""
    assert body_clean["task"]["terminal_session_id"] == "iv-pers-sess-01"
    assert body_clean["task"]["agent_profile"] == "claude"
    assert body_clean["task"]["assigned_agent"] == "claude"
    assert any("persistente" in n["content"].lower() for n in body_clean["task"]["notes"])

    assert captured_calls[0]["ephemeral"] is False
    assert captured_calls[0]["active_task_marker"] is None
    assert captured_calls[0]["initial_prompt"] is None
    assert captured_calls[0]["cwd"] == "/var/www/dev2-carroz.exemplo.com"

    # 2) persistent=True + send_initial_prompt=True -> envia bootstrap /grill-me
    res_bootstrap = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/terminal",
        headers=headers,
        json={
            "agent_profile": "codex",
            "persistent": True,
            "send_initial_prompt": True,
            "resume_conversation": False,
            "cwd": "/var/www/dev-sf.exemplo.com",
        },
    )
    assert res_bootstrap.status_code == 200, res_bootstrap.text
    body_boot = res_bootstrap.json()
    assert body_boot["session_id"] == "iv-pers-sess-02"
    assert "/grill-me" in body_boot["prompt_preview"]
    assert body_boot["task"]["terminal_session_id"] == "iv-pers-sess-02"
    assert body_boot["task"]["agent_profile"] == "codex"
    assert captured_calls[1]["ephemeral"] is False
    assert captured_calls[1]["active_task_marker"] is None
    assert "/grill-me" in str(captured_calls[1]["initial_prompt"] or "")
    assert captured_calls[1]["cwd"] == "/var/www/dev-sf.exemplo.com"


@pytest.mark.asyncio
async def test_dev_task_assistant_link_hydration_and_interview_resolution(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.slices.ai_providers.gateway as ai_gateway
    from src.slices.ai_providers.gateway import (
        GatewayChatResult,
        ResolvedRoute,
        ResolvedTarget,
    )

    headers, ws_id = await _setup_workspace(
        client,
        f"dt_asst_{uuid.uuid4().hex[:6]}@softforge.com",
        "DevTasks Assistant Workspace",
    )

    conn_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-providers/connections",
        headers=headers,
        json={
            "name": "OpenRouter DevTasks",
            "provider_slug": "openrouter",
            "api_key": "sk-demo-devtasks-1234",
            "is_active": True,
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    alpha_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=headers,
        json={
            "name": "AsstAlpha",
            "system_prompt": "Persona Alpha de Entrevista",
            "provider_connection_id": conn_id,
            "model_override": "anthropic/claude-3.5-sonnet",
            "interaction_scopes": ["dev_tasks"],
            "temperature": 0.15,
            "is_default": False,
            "is_active": True,
        },
    )
    assert alpha_res.status_code == 201, alpha_res.text
    alpha_id = alpha_res.json()["id"]

    beta_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-assistants",
        headers=headers,
        json={
            "name": "AsstBeta",
            "system_prompt": "Persona Beta Padrão",
            "provider_connection_id": conn_id,
            "model_override": "openai/gpt-4o-mini",
            "interaction_scopes": ["ai_chat", "dev_tasks"],
            "temperature": 0.45,
            "is_default": True,
            "is_active": True,
        },
    )
    assert beta_res.status_code == 201, beta_res.text
    beta_id = beta_res.json()["id"]

    # Assistente inexistente deve ser rejeitado com 400
    bad_task = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=headers,
        json={
            "title": "Tarefa com assistente inválido",
            "assistant_id": str(uuid.uuid4()),
            "initial_status": "new",
        },
    )
    assert bad_task.status_code == 400

    # Criar tarefa com assistant_id válido hidrata assistant_name no POST, GET e listagem
    create_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=headers,
        json={
            "title": "Tarefa vinculada a AsstAlpha",
            "instruction": "Validar persistência e entrevista com assistente vinculado.",
            "assistant_id": alpha_id,
            "initial_status": "new",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    task_id = created["id"]
    assert created["assistant_id"] == alpha_id
    assert created["assistant_name"] == "AsstAlpha"

    detail_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}",
        headers=headers,
    )
    assert detail_res.status_code == 200
    assert detail_res.json()["assistant_name"] == "AsstAlpha"

    list_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=headers,
    )
    assert list_res.status_code == 200
    listed = next(item for item in list_res.json()["items"] if item["id"] == task_id)
    assert listed["assistant_id"] == alpha_id
    assert listed["assistant_name"] == "AsstAlpha"

    # Conversa de entrevista sem assistant_id explícito herda assistant_id da tarefa
    conv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/ai-chat/conversations",
        headers=headers,
        json={"title": "Nova Conversa", "dev_task_id": task_id},
    )
    assert conv_res.status_code == 201, conv_res.text
    assert conv_res.json()["assistant_id"] == alpha_id

    # PATCH alterna e depois limpa assistant_id
    upd_beta = await client.patch(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}",
        headers=headers,
        json={"assistant_id": beta_id},
    )
    assert upd_beta.status_code == 200
    assert upd_beta.json()["assistant_id"] == beta_id
    assert upd_beta.json()["assistant_name"] == "AsstBeta"

    # Entrar em entrevista e validar _try_llm_complete usando assistente vinculado vs escopo dev_tasks
    iv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview",
        headers=headers,
    )
    assert iv_res.status_code == 200

    await client.patch(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}",
        headers=headers,
        json={"assistant_id": alpha_id},
    )

    llm_calls: list[dict] = []

    class _DummyConn:
        id = uuid.UUID(conn_id)
        provider_slug = "openrouter"

    async def fake_resolve_route(
        session: AsyncSession,
        workspace_id: uuid.UUID,
        capability: str,
        *,
        connection_id_override: uuid.UUID | None = None,
        model_override: str | None = None,
    ) -> ResolvedRoute:
        _ = (session, workspace_id, capability)
        return ResolvedRoute(
            capability="chat",
            primary=ResolvedTarget(
                connection=_DummyConn(),  # type: ignore[arg-type]
                model_id=model_override or "fallback",
            ),
            fallback=None,
            config_json={},
        )

    async def fake_chat_complete(
        session: AsyncSession,
        *,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID | None,
        source_module: str,
        messages: list[dict[str, str]],
        capability: str = "chat",
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        connection_id_override: uuid.UUID | None = None,
        model_override: str | None = None,
    ) -> GatewayChatResult:
        _ = (session, workspace_id, user_id, capability, messages, max_tokens)
        llm_calls.append(
            {
                "source_module": source_module,
                "system_prompt": system_prompt,
                "temperature": temperature,
                "connection_id_override": str(connection_id_override) if connection_id_override else None,
                "model_override": model_override,
            }
        )
        if source_module == "dev_tasks_plan_generator":
            content = json.dumps(
                {
                    "plan_markdown": "## Plano Beta\n- Execução validada.",
                    "target_files": ["apps/api/src/slices/dev_tasks/service.py"],
                    "acceptance_criteria": ["Assistente padrão de dev_tasks aplicado"],
                    "verification_command": "echo OK",
                    "execution_prompt": "[TASK] Executar plano validado",
                }
            )
        else:
            content = (
                "## Objetivo\n- Validar vínculo do assistente.\n"
                "## Contexto\n- Tarefa vinculada.\n"
                "## Escopo (Inclui)\n- Persistir assistant_id.\n"
                "## Decisões\n- Usar AsstAlpha."
            )
        return GatewayChatResult(
            content=content,
            connection_id=uuid.UUID(conn_id),
            provider_slug="openrouter",
            model_id=model_override or "mock-model",
            prompt_tokens=10,
            completion_tokens=20,
            total_tokens=30,
            estimated_cost_usd=0.0,
            latency_ms=5,
            used_fallback=False,
        )

    monkeypatch.setattr(ai_gateway, "resolve_route", fake_resolve_route)
    monkeypatch.setattr(ai_gateway, "chat_complete", fake_chat_complete)

    comp_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/compile",
        headers=headers,
        json={"use_ai": True, "save": True},
    )
    assert comp_res.status_code == 200, comp_res.text
    assert comp_res.json()["used_llm"] is True
    assert len(llm_calls) == 1
    assert llm_calls[0]["connection_id_override"] == conn_id
    assert llm_calls[0]["model_override"] == "anthropic/claude-3.5-sonnet"
    assert llm_calls[0]["temperature"] == pytest.approx(0.15)
    assert (llm_calls[0]["system_prompt"] or "").startswith("Persona Alpha de Entrevista")

    # Limpar assistant_id deve fazer draft-plan recorrer ao assistente padrão com escopo dev_tasks (AsstBeta)
    cleared_res = await client.patch(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}",
        headers=headers,
        json={"assistant_id": None},
    )
    assert cleared_res.status_code == 200
    assert cleared_res.json()["assistant_id"] is None
    assert cleared_res.json()["assistant_name"] is None

    draft_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/draft-plan",
        headers=headers,
        json={"use_ai": True},
    )
    assert draft_res.status_code == 200, draft_res.text
    assert draft_res.json()["used_llm"] is True
    assert len(llm_calls) == 2
    assert llm_calls[1]["connection_id_override"] == conn_id
    assert llm_calls[1]["model_override"] == "openai/gpt-4o-mini"
    assert llm_calls[1]["temperature"] == pytest.approx(0.45)
    assert (llm_calls[1]["system_prompt"] or "").startswith("Persona Beta Padrão")


@pytest.mark.asyncio
async def test_open_questions_closure_variants_not_counted() -> None:
    from src.slices.dev_tasks.interview import evaluate_dev_task_readiness

    closure_variants = [
        "Nenhuma pendente (entrevista encerrada).",
        "Nenhuma pendência bloqueante registrada.",
        "Sem perguntas em aberto após alinhamento.",
        "Tudo respondido pelo operador.",
        "Atende ao escopo e critérios combinados.",
        "Nenhum ponto em aberto restante.",
        "Qual o timeout máximo? — **Resposta:** 30 segundos",
        "Qual a porta SMTP? — Resposta: 587",
    ]
    for closure_text in closure_variants:
        compiled = (
            "## Objetivo\n- Corrigir autoavaliação.\n"
            "## Contexto\n- Pipeline de 6 estágios no SoftForge.\n"
            "## Escopo (Inclui)\n- Parser tolerante de encerramento.\n"
            "## Fora de Escopo (Não inclui)\n- Migração Alembic.\n"
            "## Decisões\n- Compilação Markdown é fonte da verdade.\n"
            "## Riscos\n- Falsos positivos.\n"
            f"## Perguntas em Aberto\n- {closure_text}\n"
            "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/dev_tasks/interview.py`\n"
            "## Critérios de Aceite\n- Atende ao objetivo de eliminar falso positivo.\n"
            "## Verificação\n- `python3 tools/scripts/verify.py`\n"
        )
        res = evaluate_dev_task_readiness(
            title="Corrigir falso positivo",
            instruction="Corrigir parser tolerante em Perguntas em Aberto",
            interview_summary=compiled,
            plan_markdown="## Plano\n- Atualizar _is_placeholder_question",
            target_files=["apps/api/src/slices/dev_tasks/interview.py"],
            acceptance_criteria=["Atende aos critérios"],
            verification_command="python3 tools/scripts/verify.py",
            execution_prompt="[G8W] Aplicar parser tolerante em interview.py",
        )
        assert res.open_questions == [], f"Falhou para variante: {closure_text}"
        q_chk = next(c for c in res.checks if c.id == "open_questions")
        assert q_chk.status == "pass"
        assert res.readiness == "ready"
        assert res.score == 100

    # Pergunta real pendente deve continuar sendo detectada
    pending_compiled = (
        "## Objetivo\n- Validar pergunta real.\n"
        "## Contexto\n- Entrevista em andamento.\n"
        "## Escopo (Inclui)\n- Modal de resposta.\n"
        "## Fora de Escopo (Não inclui)\n- Edição em lote.\n"
        "## Decisões\n- RBAC ADMIN.\n"
        "## Riscos\n- Timeout.\n"
        "## Perguntas em Aberto\n- Qual o limite de caracteres por resposta?\n"
        "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/dev_tasks/interview.py`\n"
        "## Critérios de Aceite\n- Validar resposta.\n"
        "## Verificação\n- `pytest`\n"
    )
    pending_res = evaluate_dev_task_readiness(
        title="Validar pergunta real",
        instruction="Validar detecção de pergunta pendente real",
        interview_summary=pending_compiled,
        plan_markdown="## Plano\n- Etapa 1",
        target_files=["apps/api/src/slices/dev_tasks/interview.py"],
        acceptance_criteria=["Validar resposta"],
        verification_command="pytest",
        execution_prompt="[TEST] Executar validação",
    )
    assert pending_res.open_questions == ["Qual o limite de caracteres por resposta?"]
    assert pending_res.readiness == "needs_attention"
    assert pending_res.score == 94


@pytest.mark.asyncio
async def test_answer_open_question_reopens_planned_preserves_plan_and_enforces_admin_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    headers, ws_id = await _setup_workspace(
        client,
        f"ans_owner_{uuid.uuid4().hex[:6]}@softforge.com",
        "Answer Question Workspace",
    )

    # Registrar usuário MEMBER para validar RBAC 403
    mem_email = f"ans_mem_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": mem_email, "password": "Password123!", "full_name": "Member"},
    )
    mem_login = await client.post(
        "/api/v1/auth/login",
        json={"email": mem_email, "password": "Password123!"},
    )
    mem_headers = {"Authorization": f"Bearer {mem_login.json()['access_token']}"}
    await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=headers,
        json={"email": mem_email, "role": "member"},
    )

    compiled_with_q = (
        "## Objetivo\n- Responder pergunta em aberto pelo drawer.\n"
        "## Contexto\n- Tarefa em plano com pendência real.\n"
        "## Escopo (Inclui)\n- Endpoint ADMIN e modal de resposta.\n"
        "## Fora de Escopo (Não inclui)\n- Lote.\n"
        "## Decisões\n- Usar Markdown como fonte da verdade.\n"
        "## Riscos\n- Conflito de status.\n"
        "## Perguntas em Aberto\n- Qual o limite máximo da resposta?\n"
        "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/dev_tasks/interview.py`\n"
        "## Critérios de Aceite\n- Persistir resposta em Decisões.\n"
        "## Verificação\n- `pytest`\n"
    )

    planned = await _create_planned_root_task(
        client,
        ws_id,
        headers,
        title="Tarefa com Pergunta em Aberto",
        instruction="Implementar fluxo de resposta pelo drawer.",
        plan_payload={
            "plan_markdown": "## Plano Original Preservado\n- Manter ao reabrir",
            "target_files": ["apps/api/src/slices/dev_tasks/interview.py"],
            "acceptance_criteria": ["Persistir resposta em Decisões"],
            "verification_command": "pytest",
            "interview_summary": compiled_with_q,
            "execution_prompt": "[TASK] Executar resposta",
        },
    )
    task_id = planned["id"]
    assert planned["status"] == "planned"

    # MEMBER recebe 403
    mem_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/answer-question",
        headers=mem_headers,
        json={
            "question": "Qual o limite máximo da resposta?",
            "answer": "Limite máximo de 260 caracteres.",
        },
    )
    assert mem_res.status_code == 403

    # Pergunta inexistente retorna 404
    not_found_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/answer-question",
        headers=headers,
        json={
            "question": "Pergunta que não existe?",
            "answer": "N/A",
        },
    )
    assert not_found_res.status_code == 404

    # ADMIN responde em planned -> reabre para interview, preserva plano, move para Decisões e zera pendências
    ok_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{task_id}/interview/answer-question",
        headers=headers,
        json={
            "question": "Qual o limite máximo da resposta?",
            "answer": "Limite fixo de 260 caracteres por resposta.",
        },
    )
    assert ok_res.status_code == 200, ok_res.text
    payload = ok_res.json()
    assert payload["task"]["status"] == "interview"
    assert payload["task"]["plan_markdown"] == "## Plano Original Preservado\n- Manter ao reabrir"
    assert payload["self_evaluation"]["open_questions"] == []
    assert payload["self_evaluation"]["readiness"] == "ready"
    assert payload["self_evaluation"]["score"] == 100
    assert "Qual o limite máximo da resposta?" not in payload["compilation_markdown"].split("## Perguntas em Aberto")[1].split("## Riscos")[0]
    assert "Limite fixo de 260 caracteres por resposta." in payload["compilation_markdown"]
    note_contents = " | ".join(n["content"] for n in payload["task"]["notes"])
    assert "Pergunta em aberto respondida" in note_contents

    # Segunda tarefa já em interview mantém estágio interview ao responder
    iv_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=headers,
        json={
            "title": "Tarefa em Entrevista",
            "instruction": "Testar resposta mantendo interview",
            "initial_status": "new",
        },
    )
    iv_id = iv_create.json()["id"]
    await client.post(f"/api/v1/workspaces/{ws_id}/dev-tasks/{iv_id}/interview", headers=headers)
    await client.patch(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{iv_id}",
        headers=headers,
        json={"interview_summary": compiled_with_q},
    )
    iv_ans = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{iv_id}/interview/answer-question",
        headers=headers,
        json={
            "question": "Qual o limite máximo da resposta?",
            "answer": "Confirmado em 260 chars.",
        },
    )
    assert iv_ans.status_code == 200, iv_ans.text
    assert iv_ans.json()["task"]["status"] == "interview"
    assert iv_ans.json()["self_evaluation"]["open_questions"] == []

    # Tarefa em new (estágio não permitido) rejeita com 400
    new_task = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=headers,
        json={"title": "Tarefa Aberta", "initial_status": "new"},
    )
    bad_stage = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{new_task.json()['id']}/interview/answer-question",
        headers=headers,
        json={"question": "Alguma pergunta?", "answer": "Resposta"},
    )
    assert bad_stage.status_code == 400
    _ = db_session


@pytest.mark.asyncio
async def test_recalc_readiness_dry_run_and_apply(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from src.slices.dev_tasks.cli import recalc_readiness_for_workspace
    from src.slices.dev_tasks.models import DevTask

    headers, ws_id = await _setup_workspace(
        client,
        f"recalc_{uuid.uuid4().hex[:6]}@softforge.com",
        "Recalc Workspace",
    )
    ws_uuid = uuid.UUID(ws_id)

    compiled_closure = (
        "## Objetivo\n- Simular caso 49X-62X.\n"
        "## Contexto\n- Falso positivo antigo persistido no JSON.\n"
        "## Escopo (Inclui)\n- Recalcular prontidão.\n"
        "## Fora de Escopo (Não inclui)\n- Migração.\n"
        "## Decisões\n- Parser tolerante.\n"
        "## Riscos\n- Risco de regressão controlado.\n"
        "## Perguntas em Aberto\n- Nenhuma pendente (entrevista encerrada)\n"
        "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/dev_tasks/interview.py`\n"
        "## Critérios de Aceite\n- Zerar falso positivo.\n"
        "## Verificação\n- `pytest`\n"
    )

    planned = await _create_planned_root_task(
        client,
        ws_id,
        headers,
        title="Caso 49X-62X",
        instruction="Falso positivo de Perguntas em Aberto",
        plan_payload={
            "plan_markdown": "## Plano\n- Etapa 1",
            "target_files": ["apps/api/src/slices/dev_tasks/interview.py"],
            "acceptance_criteria": ["Zerar falso positivo"],
            "verification_command": "pytest",
            "interview_summary": compiled_closure,
            "execution_prompt": "[49X] Corrigir pronto",
        },
    )
    task_uuid = uuid.UUID(planned["id"])

    # Injetar self_evaluation legado congelado em 94 / needs_attention com falso positivo
    stale_eval = {
        "score": 94,
        "readiness": "needs_attention",
        "can_promote_to_plan": True,
        "estimated_tokens": 50,
        "checks": [],
        "open_questions": ["Nenhuma pendente (entrevista encerrada)"],
        "warnings": ["Pergunta em aberto: Nenhuma pendente (entrevista encerrada)"],
        "evaluated_at": "2026-11-24T00:00:00Z",
    }
    task_row = (await db_session.execute(select(DevTask).where(DevTask.id == task_uuid))).scalar_one()
    task_row.self_evaluation = stale_eval
    await db_session.commit()

    # 1. --dry-run detecta mudança mas NÃO altera o banco
    dry_report = await recalc_readiness_for_workspace(
        db_session,
        ws_uuid,
        stages=["planned"],
        dry_run=True,
    )
    await db_session.rollback()
    assert len(dry_report) == 1
    assert dry_report[0]["changed"] is True
    assert dry_report[0]["before"]["score"] == 94
    assert dry_report[0]["after"]["score"] == 100
    assert dry_report[0]["after"]["open_questions"] == []

    refetched_after_dry = (await db_session.execute(select(DevTask).where(DevTask.id == task_uuid))).scalar_one()
    assert refetched_after_dry.self_evaluation["score"] == 94
    assert refetched_after_dry.self_evaluation["open_questions"] == ["Nenhuma pendente (entrevista encerrada)"]

    # 2. Execução real persiste novo self_evaluation sem falsos positivos
    apply_report = await recalc_readiness_for_workspace(
        db_session,
        ws_uuid,
        stages=["planned"],
        dry_run=False,
    )
    await db_session.commit()
    assert apply_report[0]["changed"] is True
    assert apply_report[0]["after"]["readiness"] == "ready"

    refetched_applied = (await db_session.execute(select(DevTask).where(DevTask.id == task_uuid))).scalar_one()
    assert refetched_applied.self_evaluation["score"] == 100
    assert refetched_applied.self_evaluation["readiness"] == "ready"
    assert refetched_applied.self_evaluation["open_questions"] == []


@pytest.mark.asyncio
async def test_consolidate_dev_tasks_rest_and_submit_lifecycle(
    client: AsyncClient,
) -> None:
    headers, ws_id = await _setup_workspace(
        client,
        f"cons_rest_{uuid.uuid4().hex[:6]}@softforge.com",
        "Consolidate REST Workspace",
    )

    proj_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={
            "name": "SoftForge Test",
            "slug": f"softforge-{uuid.uuid4().hex[:6]}",
            "kind": "product",
            "domain": "sf.exemplo.com",
            "dev_path": "/var/www/dev-sf.exemplo.com",
            "prod_path": "/var/www/sf.exemplo.com",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201, proj_res.text
    proj_id = proj_res.json()["id"]

    # Criar 3 tarefas-raiz no mesmo projeto em estágios distintos: draft, new e interview
    t_draft_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={
            "title": "Origem Rascunho",
            "instruction": "Item 1 ainda em rascunho.",
            "slice_name": "dev_tasks",
            "project_id": proj_id,
        },
        headers=headers,
    )
    assert t_draft_res.status_code == 201, t_draft_res.text
    t_draft = t_draft_res.json()
    assert t_draft["status"] == "draft"

    t_new_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={
            "title": "Origem Aberta Confirmada",
            "instruction": "Item 2 confirmado.",
            "slice_name": "dev_tasks",
            "project_id": proj_id,
            "initial_status": "new",
        },
        headers=headers,
    )
    assert t_new_res.status_code == 201, t_new_res.text
    t_new = t_new_res.json()
    assert t_new["status"] == "new"

    t_iv_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={
            "title": "Origem Em Entrevista",
            "instruction": "Item 3 em entrevista.",
            "slice_name": "dev_tasks",
            "project_id": proj_id,
            "initial_status": "new",
        },
        headers=headers,
    )
    assert t_iv_create.status_code == 201, t_iv_create.text
    t_iv_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{t_iv_create.json()['id']}/interview",
        headers=headers,
    )
    assert t_iv_res.status_code == 200, t_iv_res.text
    t_iv = t_iv_res.json()
    assert t_iv["status"] == "interview"

    compiled_summary = (
        "## Objetivo\n- Consolidar 3 tarefas abertas em 1 plano único.\n"
        "## Contexto\n- Todas pertencem à fatia dev_tasks em sf.exemplo.com.\n"
        "## Escopo (Inclui)\n- Implementar ação transacional consolidate.\n"
        "## Fora de Escopo (Não inclui)\n- Migração Alembic.\n"
        "## Decisões\n- Criar 1 Tarefa-Mãe guarda-chuva e mover originais para subtarefas.\n"
        "## Riscos\n- Controlado por validação atômica.\n"
        "## Perguntas em Aberto\n- Nenhuma pendência bloqueante registrada.\n"
        "## Arquivos e Áreas Afetadas\n- `apps/api/src/slices/dev_tasks/service.py`\n"
        "## Critérios de Aceite\n- Todas as 3 subtarefas vinculadas à Mãe.\n"
        "## Verificação\n- `echo OK`\n"
    )

    cons_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={
            "source_task_ids": [t_draft["code"], t_new["code"], t_iv["code"]],
            "title": "Entrega Consolidada Guarda-Chuva",
            "slice_name": "dev_tasks",
            "task_type": "feature",
            "priority": "high",
            "plan_markdown": "## Objetivo e Escopo\n- Unificar as 3 entregas.\n## Fora de Escopo\n- Frontend.",
            "target_files": ["apps/api/src/slices/dev_tasks/service.py"],
            "acceptance_criteria": ["Mãe em planned com 3 subtarefas"],
            "verification_command": "echo OK",
            "interview_summary": compiled_summary,
            "author": "Operador",
        },
        headers=headers,
    )
    assert cons_res.status_code == 201, cons_res.text
    master = cons_res.json()
    master_code = master["code"]
    assert master["status"] == "planned"
    assert master["parent_task_id"] is None
    assert master["project_id"] == proj_id
    assert master["domain_target"] == "sf.exemplo.com"
    assert master["self_evaluation"]["readiness"] == "ready"
    assert master["subtasks_total"] == 3
    assert master["subtasks_completed"] == 0
    assert {s["code"] for s in master["subtasks"]} == {t_draft["code"], t_new["code"], t_iv["code"]}
    assert any(master_code in n["content"] and t_draft["code"] in n["content"] for n in master["notes"])

    # Originais sumiram da listagem raiz de abertas (new/draft/interview)
    for open_st in ("new", "draft", "interview"):
        root_open = await client.get(
            f"/api/v1/workspaces/{ws_id}/dev-tasks?status={open_st}&root_only=true",
            headers=headers,
        )
        assert root_open.status_code == 200
        assert root_open.json()["total"] == 0

    # Cada original agora é subtarefa em 'planned' e registra nota rastreável
    draft_detail = (
        await client.get(f"/api/v1/workspaces/{ws_id}/dev-tasks/{t_draft['code']}", headers=headers)
    ).json()
    assert draft_detail["parent_task_id"] == master["id"]
    assert draft_detail["status"] == "planned"
    assert draft_detail["verification_command"] == "echo OK"
    draft_notes = " | ".join(n["content"] for n in draft_detail["notes"])
    assert "confirmado pelo operador" in draft_notes.lower()
    assert master_code in draft_notes

    # Ciclo de execução: claim na Mãe -> submit bloqueado enquanto subtarefas pendentes -> concluir 3 subtarefas -> submit da Mãe -> review
    claim_master = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{master_code}/claim",
        json={"agent_name": "antigravity"},
        headers=headers,
    )
    assert claim_master.status_code == 200, claim_master.text

    blocked_submit = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{master_code}/submit",
        json={"summary": "Tentativa prematura", "dev_commit_sha": "deadbeef", "execute_verification": False},
        headers=headers,
    )
    assert blocked_submit.status_code == 400

    for sub in master["subtasks"]:
        c_sub = await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks/{sub['code']}/claim",
            json={"agent_name": "subagente"},
            headers=headers,
        )
        assert c_sub.status_code == 200, c_sub.text
        s_sub = await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks/{sub['code']}/submit",
            json={"summary": f"Subtarefa {sub['code']} concluída", "execute_verification": False},
            headers=headers,
        )
        assert s_sub.status_code == 200, s_sub.text
        assert s_sub.json()["status"] == "completed"

    ok_submit = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{master_code}/submit",
        json={"summary": "Todas as subtarefas concluídas", "dev_commit_sha": "abc1234", "execute_verification": False},
        headers=headers,
    )
    assert ok_submit.status_code == 200, ok_submit.text
    submitted = ok_submit.json()
    assert submitted["status"] == "review"
    assert submitted["subtasks_completed"] == 3
    assert submitted["subtasks_total"] == 3


@pytest.mark.asyncio
async def test_consolidate_dev_tasks_mcp_and_validation_rejections(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from src.slices.dev_tasks.mcp import execute_slice_tool

    headers, ws_id = await _setup_workspace(
        client,
        f"cons_mcp_{uuid.uuid4().hex[:6]}@softforge.com",
        "Consolidate Validation & MCP Workspace",
    )

    proj_a = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={
                "name": "Projeto A",
                "slug": f"proj-a-{uuid.uuid4().hex[:6]}",
                "kind": "product",
                "domain": "sf.exemplo.com",
            },
            headers=headers,
        )
    ).json()
    proj_b = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={
                "name": "Projeto B",
                "slug": f"proj-b-{uuid.uuid4().hex[:6]}",
                "kind": "infra",
                "domain": "interno.exemplo.com",
            },
            headers=headers,
        )
    ).json()

    a1 = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks",
            json={"title": "A1 aberta", "project_id": proj_a["id"], "initial_status": "new"},
            headers=headers,
        )
    ).json()
    a2 = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks",
            json={"title": "A2 rascunho", "project_id": proj_a["id"], "initial_status": "draft"},
            headers=headers,
        )
    ).json()
    b1 = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks",
            json={"title": "B1 outro dominio", "project_id": proj_b["id"], "initial_status": "new"},
            headers=headers,
        )
    ).json()
    planned_task = await _create_planned_root_task(
        client,
        ws_id,
        headers,
        title="Já planejada",
        project_id=proj_a["id"],
    )
    parent_with_child = await _create_planned_root_task(
        client,
        ws_id,
        headers,
        title="Mãe com filha",
        project_id=proj_a["id"],
    )
    child_task = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks",
            json={"title": "Filha existente", "parent_task_id": parent_with_child["code"]},
            headers=headers,
        )
    ).json()

    # Forçar mãe com filha para status new apenas se necessário via DB? Na verdade validar que tanto
    # status inválido quanto mãe com subtarefa são rejeitados; além disso testar explicitamente mãe em new com subtarefa:
    from src.slices.dev_tasks.models import DevTask

    parent_new = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks",
            json={"title": "Raiz em new com subtarefa", "project_id": proj_a["id"], "initial_status": "new"},
            headers=headers,
        )
    ).json()
    await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={"title": "Subtarefa da raiz em new", "parent_task_id": parent_new["code"]},
        headers=headers,
    )

    base_payload = {
        "title": "Tentativa Inválida",
        "plan_markdown": "## Plano\n- Etapa 1",
        "target_files": ["apps/api/src/slices/dev_tasks/service.py"],
        "acceptance_criteria": ["Validar regra"],
        "verification_command": "echo OK",
    }

    # 1. < 2 origens (schema 422)
    res_lt2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={**base_payload, "source_task_ids": [a1["code"]]},
        headers=headers,
    )
    assert res_lt2.status_code == 422

    # 2. Códigos duplicados (400)
    res_dup = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={**base_payload, "source_task_ids": [a1["code"], a1["code"]]},
        headers=headers,
    )
    assert res_dup.status_code == 400

    # 3. Tarefa já em planned (400)
    res_planned = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={**base_payload, "source_task_ids": [a1["code"], planned_task["code"]]},
        headers=headers,
    )
    assert res_planned.status_code == 400

    # 4. Subtarefa passada como origem (400)
    res_child = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={**base_payload, "source_task_ids": [a1["code"], child_task["code"]]},
        headers=headers,
    )
    assert res_child.status_code == 400

    # 5. Tarefa-raiz em new que já possui subtarefas próprias (evita sub-subtarefa -> 400)
    res_grandparent = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={**base_payload, "source_task_ids": [a1["code"], parent_new["code"]]},
        headers=headers,
    )
    assert res_grandparent.status_code == 400

    # 6. Domínios/projetos diferentes (400)
    res_cross_proj = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/consolidate",
        json={**base_payload, "source_task_ids": [a1["code"], b1["code"]]},
        headers=headers,
    )
    assert res_cross_proj.status_code == 400

    # 7. Sucesso via MCP execute_slice_tool consolidando a1 + a2
    mcp_res = await execute_slice_tool(
        "consolidate_dev_tasks",
        {
            "source_task_ids": [a1["code"], a2["code"]],
            "title": "Consolidação via MCP",
            "slice_name": "dev_tasks",
            "plan_markdown": "## Plano MCP\n- Consolidado",
            "target_files": ["apps/api/src/slices/dev_tasks/mcp.py"],
            "acceptance_criteria": ["2 subtarefas criadas"],
            "verification_command": "echo MCP_OK",
        },
        db_session,
        uuid.UUID(ws_id),
    )
    assert not mcp_res.get("isError"), mcp_res
    mcp_master = json.loads(mcp_res["content"][0]["text"])
    assert mcp_master["status"] == "planned"
    assert mcp_master["subtasks_total"] == 2
    assert {s["code"] for s in mcp_master["subtasks"]} == {a1["code"], a2["code"]}
    db_row = (await db_session.execute(select(DevTask).where(DevTask.id == uuid.UUID(mcp_master["id"])))).scalar_one()
    assert db_row.status == "planned"


def test_execution_bootstrap_prompt_visual_step_trackers_and_step_derivation() -> None:
    """Valida injeção de tool nativa por perfil, 3-7 etapas PT-BR e fallback silencioso."""
    from types import SimpleNamespace

    from src.slices.dev_tasks.models import DevTask
    from src.slices.dev_tasks.service import (
        _build_suggested_execution_steps,
        build_execution_bootstrap_prompt,
    )

    task_base = DevTask(
        workspace_id=uuid.uuid4(),
        code="T2K-9M4",
        title="Validar rastreador visual nos 5 agentes",
        slice_name="dev_tasks",
        acceptance_criteria=[
            "- Implementar helper puro de derivação",
            "2. Cobrir perfis em testes unitários",
            "Validar guardrails completos sem regressão",
        ],
    )

    expected_by_profile = [
        ("agy", "update_steps"),
        ("claude", "TodoWrite (ou TaskCreate/TaskUpdate)"),
        ("codex", "update_plan"),
        ("opencode", "todowrite"),
        ("hermes", "todo"),
    ]
    for profile, expected_tool in expected_by_profile:
        prompt = build_execution_bootstrap_prompt(
            task_base,
            agent_profile=profile,
            cwd="/var/www/dev-sf.exemplo.com",
        )
        assert f"tool nativa: {expected_tool}" in prompt
        assert f"`{expected_tool}`" in prompt
        assert "1 etapa `in_progress` por vez" in prompt
        assert "Fallback silencioso:" in prompt
        assert "1. Implementar helper puro de derivação" in prompt
        assert "2. Cobrir perfis em testes unitários" in prompt
        assert "dev_tasks.py submit T2K-9M4" in prompt

    # 0 critérios -> fallback de 4 etapas (3..7)
    task_zero = DevTask(
        workspace_id=uuid.uuid4(),
        code="Z3R-2K7",
        title="Sem critérios",
        slice_name="core",
        acceptance_criteria=[],
    )
    steps_zero = _build_suggested_execution_steps(task_zero)
    assert 3 <= len(steps_zero) <= 7
    assert steps_zero[-2].startswith("Validar testes e guardrails")
    assert "Z3R-2K7" in steps_zero[-1]

    # 1 critério -> 4 etapas (3..7)
    task_one = DevTask(
        workspace_id=uuid.uuid4(),
        code="U4M-8P2",
        title="Um critério",
        slice_name="core",
        acceptance_criteria=["Entregar endpoint /healthz enriquecido"],
    )
    steps_one = _build_suggested_execution_steps(task_one)
    assert 3 <= len(steps_one) <= 7
    assert "Entregar endpoint /healthz enriquecido" in steps_one

    # 10 critérios -> cap estrito em 7 etapas
    task_ten = DevTask(
        workspace_id=uuid.uuid4(),
        code="D3Z-5V9",
        title="Dez critérios",
        slice_name="core",
        acceptance_criteria=[f"Critério número {i}" for i in range(1, 11)],
    )
    steps_ten = _build_suggested_execution_steps(task_ten)
    assert len(steps_ten) == 7
    assert steps_ten[0] == "Critério número 1"
    assert steps_ten[4] == "Critério número 5"
    assert steps_ten[-2].startswith("Validar testes e guardrails")
    assert "D3Z-5V9" in steps_ten[-1]

    # Com 2 subtarefas -> prioriza subtarefas + guardrails + submit (4 etapas)
    task_two_subs = SimpleNamespace(
        id=uuid.uuid4(),
        code="M2S-4B8",
        formatted_number="M2S-4B8",
        title="Mãe com 2 subtarefas",
        slice_name="core",
        acceptance_criteria=["Ignorado quando há subtarefas"],
        subtasks=[
            SimpleNamespace(code="S1A-2B3", formatted_number="S1A-2B3", title="Migracao Core"),
            SimpleNamespace(code="S2C-4D5", formatted_number="S2C-4D5", title="Frontend slugs"),
        ],
    )
    steps_two_subs = _build_suggested_execution_steps(task_two_subs)  # type: ignore[arg-type]
    assert len(steps_two_subs) == 4
    assert steps_two_subs[0] == "S1A-2B3: Migracao Core"
    assert steps_two_subs[1] == "S2C-4D5: Frontend slugs"
    assert steps_two_subs[-2].startswith("Validar testes e guardrails")
    assert "M2S-4B8" in steps_two_subs[-1]

    # Com 8 subtarefas -> cap em 7 etapas (5 subtarefas + guardrails + submit)
    task_eight_subs = SimpleNamespace(
        id=uuid.uuid4(),
        code="M8S-7K3",
        formatted_number="M8S-7K3",
        title="Mãe com 8 subtarefas",
        slice_name="core",
        acceptance_criteria=[],
        subtasks=[
            SimpleNamespace(code=f"SB{i}-2K9", formatted_number=f"SB{i}-2K9", title=f"Subtarefa {i}")
            for i in range(1, 9)
        ],
    )
    steps_eight_subs = _build_suggested_execution_steps(task_eight_subs)  # type: ignore[arg-type]
    assert len(steps_eight_subs) == 7
    assert steps_eight_subs[4] == "SB5-2K9: Subtarefa 5"
    assert steps_eight_subs[-2].startswith("Validar testes e guardrails")
    assert "M8S-7K3" in steps_eight_subs[-1]


def test_execution_bootstrap_prompt_multi_project_softforge_vs_infra() -> None:
    """Valida roteiro Dev-First para SoftForge vs roteiro MCP agnóstico para infra/externos."""
    from src.slices.dev_tasks.models import DevTask
    from src.slices.dev_tasks.service import build_execution_bootstrap_prompt

    task_sf = DevTask(
        workspace_id=uuid.uuid4(),
        code="SF1-2K3",
        title="Evoluir fatia core",
        slice_name="core",
        verification_command="./tools/sf-cli/target/release/sf audit-design && python3 tools/scripts/verify.py",
        acceptance_criteria=["Entregar endpoint validado"],
    )
    prompt_sf = build_execution_bootstrap_prompt(
        task_sf,
        agent_profile="agy",
        cwd="/var/www/dev-sf.exemplo.com",
        project_kind="product",
        project_slug="softforge",
        project_dev_path="/var/www/dev-sf.exemplo.com",
        project_prod_path="/var/www/sf.exemplo.com",
    )
    assert "Execute a tarefa SoftForge SF1-2K3" in prompt_sf
    assert "tools/scripts/dev_tasks.py get SF1-2K3" in prompt_sf
    assert "branch dev" in prompt_sf
    assert "sf audit-design" in prompt_sf
    assert "verify.py" in prompt_sf

    task_infra = DevTask(
        workspace_id=uuid.uuid4(),
        code="INF-9M2",
        title="Organizar scripts Infra Base",
        slice_name="infra",
        domain_target="interno.exemplo.com",
        verification_command="pytest scripts/tests/test_safety_gate.py",
        acceptance_criteria=["Manter scripts organizados por domínio"],
    )
    prompt_infra = build_execution_bootstrap_prompt(
        task_infra,
        agent_profile="codex",
        cwd="/home/dev/projetos/infra",
        project_kind="infra",
        project_slug="infra-base",
        project_dev_path="/home/dev/projetos/infra",
        project_obsidian_path="5. Agêntico/Infra",
    )
    assert "Execute a tarefa INF-9M2" in prompt_infra
    assert "Projeto: infra-base (infra)" in prompt_infra
    assert 'get_dev_task(task_id="INF-9M2")' in prompt_infra
    assert 'submit_dev_task(task_id="INF-9M2"' in prompt_infra
    assert "pytest scripts/tests/test_safety_gate.py" in prompt_infra
    assert "AGENTS.md" in prompt_infra
    assert "5. Agêntico/Infra" in prompt_infra
    assert "tools/scripts/dev_tasks.py" not in prompt_infra
    assert "sf audit-design" not in prompt_infra
    assert "verify.py" not in prompt_infra
    assert "branch dev" not in prompt_infra


@pytest.mark.asyncio
async def test_dev_task_hydrates_project_kind_prod_path_and_obsidian_path(
    client: AsyncClient,
) -> None:
    headers, ws_id = await _setup_workspace(
        client,
        f"proj_meta_{uuid.uuid4().hex[:6]}@softforge.com",
        "Project Metadata Workspace",
    )
    proj_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={
            "name": "Infra Base",
            "slug": "infra-base-meta",
            "kind": "infra",
            "domain": "interno.exemplo.com",
            "dev_path": "/home/dev/projetos/infra",
            "prod_path": "/etc/infra",
            "obsidian_path": "5. Agêntico/Infra",
        },
        headers=headers,
    )
    assert proj_res.status_code in (200, 201), proj_res.text
    proj_data = proj_res.json()

    created = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        json={
            "title": "Validar metadados de projeto na DevTask",
            "project_id": proj_data["id"],
            "initial_status": "new",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["project_kind"] == "infra"
    assert body["project_dev_path"] == "/home/dev/projetos/infra"
    assert body["project_prod_path"] == "/etc/infra"
    assert body["project_obsidian_path"] == "5. Agêntico/Infra"

    fetched = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{body['code']}",
        headers=headers,
    )
    assert fetched.status_code == 200, fetched.text
    fetched_body = fetched.json()
    assert fetched_body["project_kind"] == "infra"
    assert fetched_body["project_prod_path"] == "/etc/infra"
    assert fetched_body["project_obsidian_path"] == "5. Agêntico/Infra"


@pytest.mark.asyncio
async def test_dev_task_conversation_persistence_execute_resume_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: object,
) -> None:
    """Valida persistência de agent_conversation_id, retomada padrão no mesmo agente e POST /resume-conversation."""
    from pathlib import Path

    from src.slices.auth.models import User
    from src.slices.terminal import service as terminal_service
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(Path(str(tmp_path))))
    headers, workspace_id = await _setup_workspace(
        client, "resume_owner@softforge.com", "Resume Conv Workspace"
    )
    await _create_dev_project(client, workspace_id, headers)

    member_email = "resume_member@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": member_email, "password": "Password123!", "full_name": "Member Resume"},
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
    sess_counter = 0

    async def fake_bridge_rpc(payload: dict[str, object], timeout: float = 3.0) -> dict[str, object] | None:
        nonlocal sess_counter
        _ = timeout
        bridge_calls.append(dict(payload))
        if payload.get("cmd") == "create":
            sess_counter += 1
            resp_sess: dict[str, object] = {
                "id": f"pty-resume-{sess_counter}",
                "workspace_id": workspace_id,
                "user_id": str(member_user.id),
                "user_email": "resume_owner@softforge.com",
                "profile": payload["profile"],
                "title": payload["title"],
                "cwd": payload["cwd"],
                "cols": payload.get("cols", 120),
                "rows": payload.get("rows", 34),
                "pid": 60000 + sess_counter,
                "is_alive": True,
                "exit_code": None,
                "created_at": 1700000100.0,
                "last_activity_at": 1700000100.0,
                "attached_clients": 0,
                "activity_state": "idle",
            }
            if payload.get("resume_conversation_id"):
                resp_sess["agent_conversation_id"] = payload["resume_conversation_id"]
            elif payload.get("profile") == "claude":
                resp_sess["agent_conversation_id"] = "claude-pre-uuid-1234"
            return {"ok": True, "session": resp_sess}
        return {"ok": True}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", fake_bridge_rpc)

    planned = await _create_planned_root_task(
        client,
        workspace_id,
        headers,
        title="Tarefa com conversa persistida",
        slice_name="dev_tasks",
        domain_target="sf.exemplo.com",
    )
    task_id = planned["id"]

    # 1. Sem agent_conversation_id salvo -> /resume-conversation retorna 400; MEMBER retorna 403
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/resume-conversation",
            json={},
            headers=member_headers,
        )
    ).status_code == 403

    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/resume-conversation",
            json={},
            headers=headers,
        )
    ).status_code == 400

    # 2. Claim registra agent_conversation_id + agent_profile e preserva em submit -> return / reopen-interview
    claim_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/claim",
        json={
            "agent_name": "Agy",
            "agent_profile": "agy",
            "agent_conversation_id": "conv-agy-persisted-001",
        },
        headers=headers,
    )
    assert claim_res.status_code == 200, claim_res.text
    assert claim_res.json()["agent_conversation_id"] == "conv-agy-persisted-001"
    assert claim_res.json()["agent_profile"] == "agy"

    sub1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/submit",
        json={"summary": "Entrega parcial 1", "dev_commit_sha": "abc1234", "execute_verification": True},
        headers=headers,
    )
    assert sub1.status_code == 200, sub1.text

    ret_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/return",
        json={"reason": "Ajustar critério"},
        headers=headers,
    )
    assert ret_res.status_code == 200, ret_res.text
    assert ret_res.json()["agent_conversation_id"] == "conv-agy-persisted-001"
    assert ret_res.json()["agent_profile"] == "agy"

    reopen_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/reopen-interview",
        json={"reason": "Nova rodada"},
        headers=headers,
    )
    assert reopen_res.status_code == 200
    assert reopen_res.json()["agent_conversation_id"] == "conv-agy-persisted-001"

    # 3. Retomada em '2. Entrevista': sessão efêmera, sem marcador safety-gate e sem sobrescrever terminal_session_id
    res_iv_resume = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/resume-conversation",
        json={"extra_instruction": "Continuar entrevista"},
        headers=headers,
    )
    assert res_iv_resume.status_code == 200, res_iv_resume.text
    iv_create_call = next(c for c in reversed(bridge_calls) if c.get("cmd") == "create")
    assert iv_create_call["resume_conversation_id"] == "conv-agy-persisted-001"
    assert res_iv_resume.json()["session_id"] in terminal_service._get_ephemeral_session_ids(workspace_id)
    assert "active_task_marker" not in iv_create_call or iv_create_call["active_task_marker"] is None
    assert res_iv_resume.json()["task"]["terminal_session_id"] is None

    # Volta para planned para testar execute
    pl2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/plan",
        json={
            "plan_markdown": "## Plano atualizado",
            "target_files": ["a.py"],
            "acceptance_criteria": ["Critério OK"],
            "verification_command": "echo OK",
        },
        headers=headers,
    )
    assert pl2.status_code == 200

    # 4. Execute no mesmo agente (resume_conversation default=True) -> envia resume_conversation_id + prompt incremental
    ex_resume = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy", "extra_instruction": "Seguir etapa 2"},
        headers=headers,
    )
    assert ex_resume.status_code == 200, ex_resume.text
    create_resume = next(c for c in reversed(bridge_calls) if c.get("cmd") == "create")
    assert create_resume["resume_conversation_id"] == "conv-agy-persisted-001"
    assert "Retomando conversa da tarefa" in str(create_resume["initial_prompt"])
    assert "Seguir etapa 2" in str(create_resume["initial_prompt"])

    # 5. Retomada em '4. Em execução': ephemeral=False, active_task_marker preenchido e atualiza terminal_session_id
    res_exec_resume = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/resume-conversation",
        json={"extra_instruction": "Voltar após queda"},
        headers=headers,
    )
    assert res_exec_resume.status_code == 200, res_exec_resume.text
    exec_res_call = next(c for c in reversed(bridge_calls) if c.get("cmd") == "create")
    assert exec_res_call["resume_conversation_id"] == "conv-agy-persisted-001"
    assert res_exec_resume.json()["session_id"] not in terminal_service._get_ephemeral_session_ids(workspace_id)
    assert exec_res_call.get("active_task_marker") is not None
    assert res_exec_resume.json()["task"]["terminal_session_id"] == res_exec_resume.json()["session_id"]

    # 6. Troca de agente no execute (ex.: codex) ou resume_conversation=False inicia conversa limpa
    sub2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/submit",
        json={"summary": "Entrega parcial 2", "dev_commit_sha": "def5678", "execute_verification": True},
        headers=headers,
    )
    assert sub2.status_code == 200, sub2.text
    ret2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/return",
        json={"reason": "Testar troca de agente"},
        headers=headers,
    )
    assert ret2.status_code == 200, ret2.text

    ex_clean = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "agy", "resume_conversation": False},
        headers=headers,
    )
    assert ex_clean.status_code == 200, ex_clean.text
    clean_call = next(c for c in reversed(bridge_calls) if c.get("cmd") == "create")
    assert clean_call.get("resume_conversation_id") is None

    # Troca para claude deve limpar o id antigo de agy e adotar o session_id novo retornado
    sub3 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/submit",
        json={"summary": "Entrega parcial 3", "dev_commit_sha": "111aaaa", "execute_verification": True},
        headers=headers,
    )
    assert sub3.status_code == 200, sub3.text
    ret3 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/return",
        json={"reason": "Trocar para claude"},
        headers=headers,
    )
    assert ret3.status_code == 200, ret3.text
    ex_switch = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{task_id}/execute",
        json={"agent_profile": "claude"},
        headers=headers,
    )
    assert ex_switch.status_code == 200, ex_switch.text
    switch_call = next(c for c in reversed(bridge_calls) if c.get("cmd") == "create")
    assert switch_call.get("resume_conversation_id") is None
    assert ex_switch.json()["task"]["agent_profile"] == "claude"
    assert ex_switch.json()["task"]["agent_conversation_id"] == "claude-pre-uuid-1234"


@pytest.mark.asyncio
async def test_claim_binds_caller_pty_session_for_agent_and_console(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AHV-SLR: find_caller_pty_session_info e claim_dev_task vinculam sessão de agente e fallback host_bash."""
    from src.slices.dev_tasks import service as dev_tasks_service

    headers, ws_id_str = await _setup_workspace(
        client, f"ahv_slr_{uuid.uuid4().hex[:6]}@softforge.com", "WS AHV-SLR"
    )
    ws_id = uuid.UUID(ws_id_str)

    # 1. Simula sessões no PTY bridge (1 de agente morta, 1 console host_bash viva e 1 agente agy viva)
    fake_sessions: list[dict[str, object]] = [
        {"id": "sess-dead-agent", "profile": "agy", "pid": 9001, "is_alive": False, "title": "AGY"},
        {"id": "sess-console-live", "profile": "host_bash", "pid": 9002, "is_alive": True, "title": "Console"},
        {"id": "sess-agy-live", "profile": "agy", "pid": 9003, "is_alive": True, "title": "AGY"},
    ]

    async def _fake_bridge_rpc(payload: dict[str, object], timeout: float = 5.0) -> dict[str, object]:
        _ = (payload, timeout)
        return {"ok": True, "sessions": fake_sessions}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", _fake_bridge_rpc)

    # Prioriza agente vivo pelo PID do chamador
    agent_info = await terminal_service.find_caller_pty_session_info(
        ws_id, caller_pids=[9003, 9002]
    )
    assert agent_info is not None
    assert agent_info[0] == "sess-agy-live"
    assert agent_info[2] == "agy"

    # Fallback para sessão viva de console (host_bash) quando acionado de dentro do Console PTY
    console_info = await terminal_service.find_caller_pty_session_info(
        ws_id, caller_pids=[9002]
    )
    assert console_info is not None
    assert console_info[0] == "sess-console-live"
    assert console_info[2] == "host_bash"

    t_agent = await _create_planned_root_task(
        client, ws_id_str, headers, title="Tarefa claim agente PTY", slice_name="dev_tasks"
    )
    t_console = await _create_planned_root_task(
        client, ws_id_str, headers, title="Tarefa claim console PTY", slice_name="dev_tasks"
    )

    # Claim a partir da sessão PTY de agente -> preenche terminal_session_id e agent_profile="agy"
    monkeypatch.setenv("SOFTFORGE_TERMINAL_SESSION_ID", "sess-agy-live")
    claimed_agent = await dev_tasks_service.claim_dev_task(
        db_session,
        ws_id,
        uuid.UUID(str(t_agent["id"])),
        agent_name="antigravity",
    )
    assert claimed_agent.terminal_session_id == "sess-agy-live"
    assert claimed_agent.agent_profile == "agy"

    # Claim a partir do Console PTY (host_bash) -> preenche terminal_session_id sem sujar agent_profile
    monkeypatch.setenv("SOFTFORGE_TERMINAL_SESSION_ID", "sess-console-live")
    claimed_console = await dev_tasks_service.claim_dev_task(
        db_session,
        ws_id,
        uuid.UUID(str(t_console["id"])),
        agent_name="antigravity",
    )
    assert claimed_console.terminal_session_id == "sess-console-live"
    assert claimed_console.agent_profile is None


@pytest.mark.asyncio
async def test_auto_execute_hybrid_entry_claim_queue_dequeue_and_e2e_mcp(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Frentes 1 & 3 (J43-JH3): Caminho A/B auto_execute, fila 1-por-agente, claim idempotente e fluxo E2E MCP Bearer."""
    headers, ws_id_str = await _setup_workspace(
        client, f"auto_exec_{uuid.uuid4().hex[:6]}@softforge.com", "WS AutoExec"
    )
    await _create_dev_project(client, ws_id_str, headers)

    spawned_calls: list[dict[str, object]] = []
    live_sessions: dict[str, dict[str, object]] = {}

    async def _fake_bridge_rpc(payload: dict[str, object], timeout: float = 5.0) -> dict[str, object]:
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "profiles":
            return {
                "ok": True,
                "profiles": [
                    {"id": "agy", "available": True, "unavailable_reason": None},
                    {"id": "claude", "available": True, "unavailable_reason": None},
                    {"id": "codex", "available": True, "unavailable_reason": None},
                    {"id": "opencode", "available": True, "unavailable_reason": None},
                    {"id": "hermes", "available": True, "unavailable_reason": None},
                ],
                "allowed_cwds": [{"path": "/var/www/dev-sf.exemplo.com", "label": "DEV"}],
            }
        if cmd == "create":
            spawned_calls.append(dict(payload))
            sid = f"pty-auto-{len(spawned_calls)}"
            sess = {
                "id": sid,
                "workspace_id": ws_id_str,
                "user_id": str(payload.get("user_id") or uuid.uuid4()),
                "user_email": str(payload.get("user_email") or "agent@softforge.com"),
                "profile": str(payload.get("profile") or "agy"),
                "title": str(payload.get("title") or sid),
                "cwd": str(payload.get("cwd") or "/var/www/dev-sf.exemplo.com"),
                "cols": int(payload.get("cols") or 120),
                "rows": int(payload.get("rows") or 34),
                "pid": 8100 + len(spawned_calls),
                "is_alive": True,
                "exit_code": None,
                "created_at": 1700000000.0,
                "last_activity_at": 1700000000.0,
                "attached_clients": 0,
            }
            live_sessions[sid] = sess
            return {"ok": True, "session": dict(sess)}
        if cmd == "list":
            return {"ok": True, "sessions": [dict(v) for v in live_sessions.values()]}
        if cmd == "close":
            sid = str(payload.get("session_id") or "")
            live_sessions.pop(sid, None)
            return {"ok": True}
        return {"ok": True}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", _fake_bridge_rpc)

    # Cria chave Xará com escopo granular e usa Authorization: Bearer no POST /api/v1/mcp
    key_res = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/api-keys",
        json={
            "name": "Xará AutoExec",
            "scopes": [
                "financas:read",
                "conversa:read",
                "pessoas:read",
                "dev_tasks:read",
                "dev_tasks:write",
            ],
        },
        headers=headers,
    )
    assert key_res.status_code == 201, key_res.text
    xara_headers = {"Authorization": f"Bearer {key_res.json()['raw_key']}"}

    # 1. Caminho A (1 chamada via MCP): create_dev_task com auto_execute=True + contrato completo
    mcp_create_a = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 101,
            "method": "tools/call",
            "params": {
                "name": "create_dev_task",
                "arguments": {
                    "title": "Tarefa 1 E2E auto_execute",
                    "domain_target": "sf.exemplo.com",
                    "slice_name": "dev_tasks",
                    "assigned_agent": "agy",
                    "agent_profile": "agy",
                    "auto_execute": True,
                    "auto_execute_timeout_minutes": 45,
                    "plan_markdown": "## Plano E2E",
                    "target_files": ["apps/api/src/slices/dev_tasks/service.py"],
                    "acceptance_criteria": ["Executar sem clique humano"],
                    "verification_command": "echo OK",
                },
            },
        },
        headers=xara_headers,
    )
    assert mcp_create_a.status_code == 200, mcp_create_a.text
    create_a_sc = mcp_create_a.json()["result"]["structuredContent"]
    task1_code = create_a_sc["code"]
    assert create_a_sc["status"] == "in_progress"
    assert create_a_sc["auto_execute"] is True
    assert create_a_sc["dispatch_status"] == "dispatched"
    assert create_a_sc["dispatched_at"] is not None
    assert create_a_sc["created_by_actor"].startswith("api_key:Xará AutoExec")
    assert len(spawned_calls) == 1

    # 2. Claim idempotente pelo agente quando a tarefa já entrou em in_progress via auto_dispatch
    mcp_claim = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 102,
            "method": "tools/call",
            "params": {
                "name": "claim_dev_task",
                "arguments": {"task_id": task1_code, "agent_name": "antigravity"},
            },
        },
        headers=xara_headers,
    )
    assert mcp_claim.status_code == 200
    assert mcp_claim.json()["result"]["isError"] is False

    # 3. Enfileiramento 1-por-agente (mesmo agente 'agy' ocupado com task1 -> task2 fica 'queued' em 'planned')
    mcp_create_queued = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 103,
            "method": "tools/call",
            "params": {
                "name": "create_dev_task",
                "arguments": {
                    "title": "Tarefa 2 na fila do mesmo agente",
                    "domain_target": "sf.exemplo.com",
                    "slice_name": "dev_tasks",
                    "agent_profile": "agy",
                    "auto_execute": True,
                    "plan_markdown": "## Plano Fila",
                    "target_files": ["apps/api/src/slices/dev_tasks/router.py"],
                    "acceptance_criteria": ["Despachar após task 1"],
                    "verification_command": "echo OK",
                },
            },
        },
        headers=xara_headers,
    )
    assert mcp_create_queued.status_code == 200
    task2_sc = mcp_create_queued.json()["result"]["structuredContent"]
    task2_code = task2_sc["code"]
    assert task2_sc["status"] == "planned"
    assert task2_sc["dispatch_status"] == "queued"
    assert len(spawned_calls) == 1

    # 4. Caminho B (2 etapas): criar draft com auto_execute=True -> interview -> plan em agente diferente ('claude') dispara na hora
    res_b = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks",
        json={
            "title": "Tarefa 3 Caminho B auto_execute",
            "domain_target": "sf.exemplo.com",
            "slice_name": "dev_tasks",
            "auto_execute": True,
        },
        headers=headers,
    )
    assert res_b.status_code == 201
    task3_id = res_b.json()["id"]
    assert res_b.json()["status"] == "draft"
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id_str}/dev-tasks/{task3_id}/confirm-new",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id_str}/dev-tasks/{task3_id}/interview",
            headers=headers,
        )
    ).status_code == 200
    res_b_plan = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks/{task3_id}/plan",
        json={
            "plan_markdown": "## Plano Caminho B",
            "target_files": ["b.py"],
            "acceptance_criteria": ["Critério B"],
            "verification_command": "echo OK",
            "agent_profile": "claude",
            "auto_execute": True,
        },
        headers=headers,
    )
    assert res_b_plan.status_code == 200, res_b_plan.text
    assert res_b_plan.json()["status"] == "in_progress"
    assert res_b_plan.json()["dispatch_status"] == "dispatched"
    assert res_b_plan.json()["agent_profile"] == "claude"
    assert len(spawned_calls) == 2

    # 5. log_dev_task_progress + submit_dev_task em task1 move task1 -> review e desfila task2 automaticamente
    mcp_prog = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 104,
            "method": "tools/call",
            "params": {
                "name": "log_dev_task_progress",
                "arguments": {
                    "task_id": task1_code,
                    "author": "antigravity",
                    "content": "Implementação concluída com verificação OK.",
                },
            },
        },
        headers=xara_headers,
    )
    assert mcp_prog.status_code == 200
    assert mcp_prog.json()["result"]["isError"] is False

    mcp_sub = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 105,
            "method": "tools/call",
            "params": {
                "name": "submit_dev_task",
                "arguments": {
                    "task_id": task1_code,
                    "summary": "Entrega E2E validada.",
                    "dev_commit_sha": "abc1234",
                },
            },
        },
        headers=xara_headers,
    )
    assert mcp_sub.status_code == 200, mcp_sub.text
    assert mcp_sub.json()["result"]["isError"] is False
    assert len(spawned_calls) == 3  # task2 foi desfilada e despachada!

    # 6. Frente 3: get_dev_task & list_dev_tasks retornam structuredContent e campos enriquecidos
    mcp_get1 = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 106,
            "method": "tools/call",
            "params": {"name": "get_dev_task", "arguments": {"task_id": task1_code}},
        },
        headers=xara_headers,
    )
    t1_detail = mcp_get1.json()["result"]["structuredContent"]
    assert t1_detail["status"] == "review"
    assert t1_detail["dev_commit_sha"] == "abc1234"
    assert t1_detail["verification_status"] == "passed"
    assert isinstance(t1_detail["notes"], list) and len(t1_detail["notes"]) >= 2

    mcp_get2 = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 107,
            "method": "tools/call",
            "params": {"name": "get_dev_task", "arguments": {"task_id": task2_code}},
        },
        headers=xara_headers,
    )
    t2_detail = mcp_get2.json()["result"]["structuredContent"]
    assert t2_detail["status"] == "in_progress"
    assert t2_detail["dispatch_status"] == "dispatched"

    mcp_list = await client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 108,
            "method": "tools/call",
            "params": {"name": "list_dev_tasks", "arguments": {"limit": 10}},
        },
        headers=xara_headers,
    )
    list_sc = mcp_list.json()["result"]["structuredContent"]
    assert list_sc["total"] >= 3
    by_code = {item["code"]: item for item in list_sc["tasks"]}
    assert by_code[task1_code]["created_by_actor"].startswith("api_key:Xará AutoExec")
    assert by_code[task1_code]["dev_commit_sha"] == "abc1234"


@pytest.mark.asyncio
async def test_auto_execute_watchdog_kill_switch_and_safety_blocks(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Watchdog timeout -> blocked, kill switch pause/resume, bloqueio PROD e binário PTY ausente."""
    from datetime import UTC, datetime, timedelta

    from src.slices.dev_tasks import service as dev_tasks_service
    from src.slices.dev_tasks.models import DevTask

    headers, ws_id_str = await _setup_workspace(
        client, f"auto_guard_{uuid.uuid4().hex[:6]}@softforge.com", "WS AutoGuard"
    )
    await _create_dev_project(client, ws_id_str, headers)

    profiles_state = {"agy_avail": True, "opencode_avail": False}
    closed_sessions: list[str] = []
    spawn_count = 0

    async def _fake_bridge_rpc(payload: dict[str, object], timeout: float = 5.0) -> dict[str, object]:
        nonlocal spawn_count
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "profiles":
            return {
                "ok": True,
                "profiles": [
                    {
                        "id": "agy",
                        "available": profiles_state["agy_avail"],
                        "unavailable_reason": None if profiles_state["agy_avail"] else "agy ausente",
                    },
                    {
                        "id": "opencode",
                        "available": profiles_state["opencode_avail"],
                        "unavailable_reason": None
                        if profiles_state["opencode_avail"]
                        else "Executável 'opencode' não encontrado no PATH configurado.",
                    },
                ],
                "allowed_cwds": [{"path": "/var/www/dev-sf.exemplo.com", "label": "DEV"}],
            }
        if cmd == "create":
            spawn_count += 1
            sid = f"pty-watch-{spawn_count}"
            return {
                "ok": True,
                "session": {
                    "id": sid,
                    "workspace_id": ws_id_str,
                    "user_id": str(payload.get("user_id") or uuid.uuid4()),
                    "user_email": str(payload.get("user_email") or "agent@softforge.com"),
                    "profile": str(payload.get("profile") or "agy"),
                    "title": str(payload.get("title") or sid),
                    "cwd": str(payload.get("cwd") or "/var/www/dev-sf.exemplo.com"),
                    "cols": int(payload.get("cols") or 120),
                    "rows": int(payload.get("rows") or 34),
                    "pid": 9200 + spawn_count,
                    "is_alive": True,
                    "exit_code": None,
                    "created_at": 1700000000.0,
                    "last_activity_at": 1700000000.0,
                },
            }
        if cmd == "close":
            closed_sessions.append(str(payload.get("session_id") or ""))
            return {"ok": True}
        return {"ok": True, "sessions": []}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", _fake_bridge_rpc)

    # 1. Kill switch GET/PUT: pausar evita auto-dispatch -> dispatch_status='paused'
    cfg_get = await client.get(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks/auto-dispatch-settings",
        headers=headers,
    )
    assert cfg_get.status_code == 200, cfg_get.text
    assert cfg_get.json()["enabled"] is True

    cfg_pause = await client.put(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks/auto-dispatch-settings",
        json={"enabled": False, "default_timeout_minutes": 15},
        headers=headers,
    )
    assert cfg_pause.status_code == 200
    assert cfg_pause.json()["effective_enabled"] is False
    assert cfg_pause.json()["default_timeout_minutes"] == 15

    paused_task = await _create_planned_root_task(
        client,
        ws_id_str,
        headers,
        title="Tarefa pausada no kill switch",
        auto_execute=True,
        plan_payload={
            "plan_markdown": "## Pausa",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
            "auto_execute": True,
        },
    )
    assert paused_task["status"] == "planned"
    assert paused_task["dispatch_status"] == "paused"
    assert spawn_count == 0

    # Retomar kill switch -> despacha automaticamente a tarefa pausada
    cfg_resume = await client.put(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks/auto-dispatch-settings",
        json={"enabled": True},
        headers=headers,
    )
    assert cfg_resume.status_code == 200
    assert cfg_resume.json()["effective_enabled"] is True
    assert spawn_count == 1

    # 2. Watchdog timeout: força dispatched_at expirado -> move para blocked + timed_out + fecha PTY
    row = (
        await db_session.execute(select(DevTask).where(DevTask.id == uuid.UUID(paused_task["id"])))
    ).scalar_one()
    assert row.status == "in_progress"
    row.dispatched_at = datetime.now(UTC) - timedelta(minutes=40)
    await db_session.flush()

    sweep_res = await dev_tasks_service.sweep_auto_dispatch_and_timeouts(db_session)
    assert sweep_res["timed_out"] >= 1
    await db_session.refresh(row)
    assert row.status == "blocked"
    assert row.dispatch_status == "timed_out"
    assert "Timeout automático" in (row.dispatch_error or "")
    assert "pty-watch-1" in closed_sessions

    # 3. Perfil indisponível (opencode=False) -> blocked sem spawnar PTY
    res_unavail = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks",
        json={
            "title": "Tarefa OpenCode ausente",
            "initial_status": "new",
            "agent_profile": "opencode",
            "auto_execute": True,
        },
        headers=headers,
    )
    assert res_unavail.status_code == 201
    t_unavail_id = res_unavail.json()["id"]
    await client.post(f"/api/v1/workspaces/{ws_id_str}/dev-tasks/{t_unavail_id}/interview", headers=headers)
    pl_unavail = await client.post(
        f"/api/v1/workspaces/{ws_id_str}/dev-tasks/{t_unavail_id}/plan",
        json={
            "plan_markdown": "## OpenCode",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
            "agent_profile": "opencode",
            "auto_execute": True,
        },
        headers=headers,
    )
    assert pl_unavail.status_code == 200
    assert pl_unavail.json()["status"] == "blocked"
    assert pl_unavail.json()["dispatch_status"] == "blocked"
    assert "opencode" in (pl_unavail.json()["dispatch_error"] or "").lower()
    assert spawn_count == 1

    # 4. Diretório PROD (domain_target não-dev com cwd PROD forçado via monkeypatch) -> blocked
    monkeypatch.setattr(
        dev_tasks_service,
        "resolve_dev_cwd_for_task",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AppException(message="Uso de diretório PROD bloqueado no despacho autônomo.", status_code=400)
        ),
    )
    prod_blk = await _create_planned_root_task(
        client,
        ws_id_str,
        headers,
        title="Tarefa PROD bloqueada",
        auto_execute=True,
        plan_payload={
            "plan_markdown": "## PROD",
            "target_files": ["a.py"],
            "acceptance_criteria": ["OK"],
            "verification_command": "echo OK",
            "auto_execute": True,
        },
    )
    assert prod_blk["status"] == "blocked"
    assert prod_blk["dispatch_status"] == "blocked"
    assert "prod" in (prod_blk["dispatch_error"] or "").lower()
    assert spawn_count == 1


@pytest.mark.asyncio
async def test_carroz_operational_task_auto_dispatch_allows_empty_target_files_and_protects_safety_gate(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """K4R-JKJ: Tarefas carroz:external_sources dispensam target_files, usam prompt operacional e active_task_marker=None."""
    from src.slices.dev_tasks import service as dev_tasks_service
    from src.slices.dev_tasks.models import DevTask, DevTaskStatus, generate_random_task_code
    from src.slices.dev_tasks.schemas import DevTaskExecuteRequest

    headers, ws_id_str = await _setup_workspace(
        client, f"carroz_op_{uuid.uuid4().hex[:6]}@softforge.com", "WS Carroz Op"
    )
    ws_id = uuid.UUID(ws_id_str)

    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    user_id = uuid.UUID(me_res.json()["id"])

    spawned_calls: list[dict[str, object]] = []

    async def _fake_bridge_rpc(payload: dict[str, object], timeout: float = 5.0) -> dict[str, object]:
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "profiles":
            return {
                "ok": True,
                "profiles": [
                    {"id": "agy", "available": True, "unavailable_reason": None},
                ],
                "allowed_cwds": [{"path": "/var/www/dev-sf.exemplo.com", "label": "DEV"}],
            }
        if cmd == "create":
            spawned_calls.append(dict(payload))
            sid = f"pty-carroz-{len(spawned_calls)}"
            return {
                "ok": True,
                "session": {
                    "id": sid,
                    "workspace_id": ws_id_str,
                    "user_id": str(user_id),
                    "user_email": "carroz@softforge.com",
                    "profile": "agy",
                    "title": str(payload.get("title") or sid),
                    "cwd": str(payload.get("cwd") or "/var/www/dev-sf.exemplo.com"),
                    "cols": 120,
                    "rows": 34,
                    "pid": 9100 + len(spawned_calls),
                    "is_alive": True,
                    "exit_code": None,
                    "created_at": 1700000000.0,
                    "last_activity_at": 1700000000.0,
                    "attached_clients": 0,
                },
            }
        if cmd == "list":
            return {"ok": True, "sessions": []}
        return {"ok": True}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", _fake_bridge_rpc)

    op_task = DevTask(
        workspace_id=ws_id,
        task_number=101,
        code=generate_random_task_code(),
        slice_name="carroz",
        title="Captação Vitrine Externa: exemplo.com.br",
        description="Sincronização automática",
        plan_markdown="1. Inspecionar vitrine.\n2. Reconciliar via MCP.",
        execution_prompt="EXECUTAR CAPTAÇÃO CARROZ source_id=abc-123",
        target_files=[],
        acceptance_criteria=["Reconciliação concluída via reconcile_carroz_external_source."],
        verification_command="Operacional via MCP Carroz (reconcile_carroz_external_source)",
        status=DevTaskStatus.PLANNED.value,
        auto_execute=True,
        dispatch_status="queued",
        agent_profile="agy",
        domain_target="sf.exemplo.com",
        created_by_id=user_id,
        created_by_actor="carroz:external_sources",
    )
    db_session.add(op_task)
    await db_session.flush()

    dispatched = await dev_tasks_service.try_auto_dispatch_dev_task(
        db_session, ws_id, op_task, actor="carroz:external_sources"
    )
    assert dispatched.status == DevTaskStatus.IN_PROGRESS.value
    assert dispatched.dispatch_status == "dispatched"
    assert len(spawned_calls) == 1

    first_call = spawned_calls[0]
    assert first_call.get("active_task_marker") is None
    assert first_call.get("cwd") == ""
    initial_prompt = str(first_call.get("initial_prompt") or "")
    assert "Modo: Operacional MCP" in initial_prompt
    assert "reconcile_carroz_external_source" in initial_prompt
    assert "EXECUTAR CAPTAÇÃO CARROZ source_id=abc-123" in initial_prompt
    assert "Roteiro determinístico obrigatório" not in initial_prompt
    assert "valide os guardrails, faça commit na branch dev" not in initial_prompt

    # Retomada de conversa também mantém active_task_marker=None e modo operacional
    op_task.agent_conversation_id = "conv-carroz-123"
    await db_session.flush()
    resumed = await dev_tasks_service.resume_dev_task_conversation(
        db_session,
        ws_id,
        op_task.id,
        dev_tasks_service.DevTaskResumeConversationRequest(agent_profile="agy"),
        user_id=user_id,
        user_email="carroz@softforge.com",
    )
    assert resumed.resumed_conversation_id == "conv-carroz-123"
    assert len(spawned_calls) == 2
    assert spawned_calls[1].get("active_task_marker") is None
    resume_prompt = str(spawned_calls[1].get("initial_prompt") or "")
    assert "Modo Operacional MCP" in resume_prompt

    # Regressão: tarefa comum de código com target_files=[] continua sendo rejeitada com HTTP 400
    normal_task = DevTask(
        workspace_id=ws_id,
        task_number=102,
        code=generate_random_task_code(),
        slice_name="dev_tasks",
        title="Tarefa comum sem target_files",
        plan_markdown="## Plano",
        target_files=[],
        acceptance_criteria=["Critério 1"],
        verification_command="echo OK",
        status=DevTaskStatus.PLANNED.value,
        domain_target="sf.exemplo.com",
        created_by_id=user_id,
        created_by_actor="antigravity",
    )
    db_session.add(normal_task)
    await db_session.flush()

    with pytest.raises(AppException) as exc_info:
        await dev_tasks_service.execute_dev_task(
            db_session,
            ws_id,
            normal_task.id,
            DevTaskExecuteRequest(agent_profile="agy"),
            user_id=user_id,
            user_email="agent@softforge.com",
        )
    assert exc_info.value.status_code == 400
    assert "target_files" in exc_info.value.message










@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role", "modules", "allowed"),
    [
        (WorkspaceRole.ADMIN, ["dev-tasks", "projects"], False),
        (WorkspaceRole.ADMIN, ["dev-tasks", "projects", "terminal"], True),
        (WorkspaceRole.ADMIN, None, True),
        (WorkspaceRole.OWNER, ["dev-tasks", "projects"], True),
    ],
)
async def test_module_list_applies_to_terminal_actions(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    role: WorkspaceRole,
    modules: list[str] | None,
    allowed: bool,
) -> None:
    async def fake_bridge_rpc(payload: dict[str, object], **_: object) -> dict[str, object]:
        # Ponte indisponível: quem passa pela lista de módulos para aqui, sem abrir terminal.
        raise AppException(message="ponte de teste", status_code=503)

    monkeypatch.setattr(terminal_service, "_bridge_rpc", fake_bridge_rpc)
    headers, workspace_id = await _setup_workspace(client, "modules@softforge.com", "Módulos")
    await _create_dev_project(client, workspace_id, headers)
    task = await _create_planned_root_task(client, workspace_id, headers, title="Local")
    interview = await _create_planned_root_task(client, workspace_id, headers, title="Entrevista")
    base = f"/api/v1/workspaces/{workspace_id}"
    reopened = await client.post(
        f"{base}/dev-tasks/{interview['id']}/reopen-interview", json={"reason": "Entrevista"}, headers=headers
    )
    assert reopened.status_code == 200, reopened.text

    remote_project = await client.post(
        f"{base}/projects",
        json={"name": "Remoto", "slug": "remoto", "kind": "product", "domain": "r.exemplo.com"},
        headers=headers,
    )
    assert remote_project.status_code == 201, remote_project.text
    project = await db_session.get(Project, uuid.UUID(remote_project.json()["id"]))
    assert project
    project.execution_host = "agy0"
    member = (
        await db_session.execute(
            select(WorkspaceMember).where(WorkspaceMember.workspace_id == uuid.UUID(workspace_id))
        )
    ).scalar_one()
    member.role = role
    member.allowed_modules = modules
    await db_session.commit()
    remote = await _create_planned_root_task(
        client, workspace_id, headers, title="Remota", project_id=str(project.id)
    )

    url = f"{base}/dev-tasks/{task['id']}"
    before = (await client.get(url, headers=headers)).json()
    calls = [
        (f"{url}/execute", {"agent_profile": "agy"}),
        (f"{base}/dev-tasks/{interview['id']}/interview/terminal", {"agent_profile": "agy"}),
        # Sem conversa salva: quem tem acesso recebe 400, quem não tem para antes.
        (f"{url}/resume-conversation", {}),
    ]
    for path, body in calls:
        res = await client.post(path, json=body, headers=headers)
        if allowed:
            assert res.status_code != 403, res.text
        else:
            assert res.status_code == 403, res.text
            assert "MODULE_ACCESS_RESTRICTED" in res.text
    if not allowed:
        assert (await client.get(url, headers=headers)).json() == before

    queued = await client.post(
        f"{base}/dev-tasks/{remote['id']}/execute", json={"agent_profile": "claude"}, headers=headers
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()["execution_host"] == "agy0"
