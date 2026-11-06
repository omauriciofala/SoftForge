import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_terminal_catalog_and_session_lifecycle(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Consultar catálogo de perfis e diretórios permitidos
    res_cat = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/catalog",
        headers=auth_headers,
    )
    assert res_cat.status_code == 200
    cat_data = res_cat.json()
    profile_ids = [p["id"] for p in cat_data["profiles"]]
    assert "hermes" in profile_ids
    assert "agy" in profile_ids
    assert "host_bash" in profile_ids
    assert "container_shell" in profile_ids
    assert len(cat_data["allowed_cwds"]) >= 1

    # 2. Listar sessões inicialmente vazias
    res_list_empty = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    assert res_list_empty.status_code == 200
    assert res_list_empty.json()["items"] == []

    # 3. Criar sessão container_shell
    res_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={
            "profile": "container_shell",
            "title": "Aba Teste Container",
            "cols": 100,
            "rows": 30,
        },
    )
    assert res_create.status_code == 201
    sess = res_create.json()
    session_id = sess["id"]
    assert sess["profile"] == "container_shell"
    assert sess["title"] == "Aba Teste Container"
    assert sess["cols"] == 100
    assert sess["rows"] == 30
    assert sess["is_alive"] is True

    # 4. Listar sessões e confirmar presença da aba criada
    res_list = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    assert res_list.status_code == 200
    items = res_list.json()["items"]
    assert any(item["id"] == session_id for item in items)

    # 5. Redimensionar janela do PTY
    res_resize = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{session_id}/resize",
        headers=auth_headers,
        json={"cols": 140, "rows": 42},
    )
    assert res_resize.status_code == 200
    resized = res_resize.json()
    assert resized["cols"] == 140
    assert resized["rows"] == 42

    # 6. Encerrar a sessão PTY
    res_del = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{session_id}",
        headers=auth_headers,
    )
    assert res_del.status_code == 204

    # 7. Confirmar remoção da sessão
    res_list_after = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    assert res_list_after.status_code == 200
    assert all(item["id"] != session_id for item in res_list_after.json()["items"])
