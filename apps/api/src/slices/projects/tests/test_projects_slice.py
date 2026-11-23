import pytest
from httpx import AsyncClient


async def _register_workspace(client: AsyncClient, email: str, ws_name: str) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Agentic Architect"},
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
async def test_projects_agentic_hub_crud_and_dev_tasks_metrics(client: AsyncClient) -> None:
    headers, workspace_id = await _register_workspace(
        client, "pm_hub@softforge.com", "Agentic Engineering Workspace"
    )

    # 1. Criação com campos enxutos de engenharia e slug auto-gerado
    proj_payload = {
        "name": "Portal Cliente Alpha",
        "kind": "product",
        "status": "active",
        "description": "Plataforma principal de atendimento",
        "domain": "alpha.redepronta.com",
        "dev_path": "/var/www/dev-alpha.redepronta.com",
        "prod_path": "/var/www/alpha.redepronta.com",
        "git_repo_url": "https://github.com/org/alpha",
        "stack": "FastAPI + React + PostgreSQL",
        "obsidian_path": "5. Agêntico/Produtos/alpha.redepronta.com",
    }
    proj_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json=proj_payload,
        headers=headers,
    )
    assert proj_res.status_code == 201, proj_res.text
    proj_data = proj_res.json()
    assert proj_data["slug"] == "portal-cliente-alpha"
    assert proj_data["kind"] == "product"
    assert proj_data["status"] == "active"
    assert proj_data["domain"] == "alpha.redepronta.com"
    assert proj_data["dev_path"] == "/var/www/dev-alpha.redepronta.com"
    assert proj_data["prod_path"] == "/var/www/alpha.redepronta.com"
    assert proj_data["stack"] == "FastAPI + React + PostgreSQL"
    assert proj_data["obsidian_path"] == "5. Agêntico/Produtos/alpha.redepronta.com"
    assert proj_data["is_archived"] is False
    project_id = proj_data["id"]

    # 2. Auto-desambiguação de slug ao omitir slug com mesmo nome e bloqueio de slug explícito duplicado (409)
    dup_name_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Portal Cliente Alpha"},
        headers=headers,
    )
    assert dup_name_res.status_code == 201
    assert dup_name_res.json()["slug"] == "portal-cliente-alpha-2"

    dup_slug_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Outro Nome", "slug": "portal-cliente-alpha"},
        headers=headers,
    )
    assert dup_slug_res.status_code == 409

    # 3. Path traversal rejeitado (422)
    bad_path_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Path Inválido", "dev_path": "/var/www/../etc"},
        headers=headers,
    )
    assert bad_path_res.status_code == 422

    # 4. Rotas legadas /projects/{id}/tasks removidas (404 sem SPA catch-all ou 405 via POST)
    legacy_post = await client.post(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/tasks",
        json={"title": "Mini-tarefa legada"},
        headers=headers,
    )
    assert legacy_post.status_code in (404, 405)
    legacy_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/tasks",
        headers=headers,
    )
    assert legacy_get.status_code == 404

    # 5. Criar DevTasks vinculadas ao projeto e validar contagens em GET /projects e GET /projects/{id}
    t1 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={"title": "Tarefa vinculada por project_id", "project_id": project_id, "initial_status": "new"},
        headers=headers,
    )
    assert t1.status_code == 201, t1.text
    assert t1.json()["domain_target"] == "alpha.redepronta.com"
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t1.json()['id']}/interview",
            headers=headers,
        )
    ).status_code == 200

    t2 = await client.post(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks",
        json={
            "title": "Tarefa vinculada por domain_target",
            "domain_target": "alpha.redepronta.com",
            "initial_status": "new",
        },
        headers=headers,
    )
    assert t2.status_code == 201, t2.text
    assert t2.json()["project_id"] == project_id
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t2.json()['id']}/interview",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t2.json()['id']}/plan",
            json={
                "plan_markdown": "## Plano",
                "target_files": ["README.md"],
                "acceptance_criteria": ["OK"],
                "verification_command": "echo ok",
            },
            headers=headers,
        )
    ).status_code == 200

    list_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/projects?kind=product&search=alpha",
        headers=headers,
    )
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["total"] == 1
    item = list_data["items"][0]
    assert item["tasks_count"] == 2
    assert item["dev_tasks_count"] == 2
    assert item["dev_tasks_open_count"] == 2
    assert item["dev_tasks_by_stage"]["interview"] == 1
    assert item["dev_tasks_by_stage"]["planned"] == 1

    # 6. Sincronização automática de status <-> is_archived e filtros
    patch_arch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}",
        json={"status": "archived"},
        headers=headers,
    )
    assert patch_arch.status_code == 200
    assert patch_arch.json()["is_archived"] is True
    assert patch_arch.json()["status"] == "archived"

    active_only = await client.get(
        f"/api/v1/workspaces/{workspace_id}/projects",
        headers=headers,
    )
    assert all(p["id"] != project_id for p in active_only.json()["items"])

    with_archived = await client.get(
        f"/api/v1/workspaces/{workspace_id}/projects?status=archived",
        headers=headers,
    )
    assert any(p["id"] == project_id for p in with_archived.json()["items"])

    reactivate = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}",
        json={"is_archived": False},
        headers=headers,
    )
    assert reactivate.status_code == 200
    assert reactivate.json()["status"] == "active"

    # 7. MCP tools atualizadas (create_project, list_projects, get_project por slug, update_project)
    mcp_create = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={
            "tool_name": "create_project",
            "arguments": {
                "name": "Core CLI",
                "slug": "core-cli",
                "kind": "library",
                "stack": "Rust",
                "dev_path": "/home/mol/Dev/core-cli",
            },
        },
        headers=headers,
    )
    assert mcp_create.status_code == 200
    assert mcp_create.json()["is_error"] is False
    assert mcp_create.json()["parsed_json"]["kind"] == "library"

    mcp_get_by_slug = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={
            "tool_name": "get_project",
            "arguments": {"slug": "portal-cliente-alpha"},
        },
        headers=headers,
    )
    assert mcp_get_by_slug.status_code == 200
    parsed_get = mcp_get_by_slug.json()["parsed_json"]
    assert parsed_get["id"] == project_id
    assert len(parsed_get["dev_tasks"]) == 2

    mcp_upd = await client.post(
        f"/api/v1/workspaces/{workspace_id}/mcp/execute",
        json={
            "tool_name": "update_project",
            "arguments": {"project_id": "core-cli", "status": "maintenance"},
        },
        headers=headers,
    )
    assert mcp_upd.status_code == 200
    assert mcp_upd.json()["parsed_json"]["status"] == "maintenance"

    # 8. Exclusão do projeto preserva DevTasks (SET NULL em project_id)
    del_res = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}",
        headers=headers,
    )
    assert del_res.status_code == 204
    t1_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/dev-tasks/{t1.json()['id']}",
        headers=headers,
    )
    assert t1_after.status_code == 200
    assert t1_after.json()["project_id"] is None
