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

    # 5.1 Injetar comando no stdin da sessão PTY via REST
    res_input = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{session_id}/input",
        headers=auth_headers,
        json={"data": "echo 'hello terminal app'", "append_newline": True},
    )
    assert res_input.status_code == 200
    assert res_input.json()["id"] == session_id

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

    # 7.1 Numeração sequencial automática (#01, #02) quando title não é informado
    res_seq_1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "container_shell", "cols": 100, "rows": 30},
    )
    assert res_seq_1.status_code == 201
    seq_1 = res_seq_1.json()
    assert seq_1["title"] == "#01"
    assert seq_1["activity_state"] in ("idle", "working", "waiting_input")

    res_seq_2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "container_shell", "cols": 100, "rows": 30},
    )
    assert res_seq_2.status_code == 201
    seq_2 = res_seq_2.json()
    assert seq_2["title"] == "#02"

    await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{seq_1['id']}",
        headers=auth_headers,
    )
    await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{seq_2['id']}",
        headers=auth_headers,
    )

    # 8. Perfis de Agentes IA do host (hermes / agy) nunca caem em fallback de container_shell quando a ponte está offline
    monkeypatch_token = pytest.MonkeyPatch()
    monkeypatch_token.setenv("SOFTFORGE_PTY_BRIDGE_TOKEN", "")
    try:
        res_hermes_offline = await client.post(
            f"/api/v1/workspaces/{ws_id}/terminal/sessions",
            headers=auth_headers,
            json={"profile": "hermes", "cols": 100, "rows": 30},
        )
        assert res_hermes_offline.status_code == 503
    finally:
        monkeypatch_token.undo()


@pytest.mark.asyncio
async def test_terminal_snippets_crud(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    # 1. Listar snippets e validar biblioteca nativa pré-carregada (Agy, Hermes e Console Bash)
    res_list = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets",
        headers=auth_headers,
    )
    assert res_list.status_code == 200
    snippets = res_list.json()["items"]
    assert any(s["id"] == "builtin-sf-audit-design" and s["target_profile"] == "host_bash" for s in snippets)
    assert any(s["id"] == "builtin-agy-grill-me" and s["target_profile"] == "agy" for s in snippets)
    assert any(s["id"] == "builtin-hermes-diagnostico" and s["target_profile"] == "hermes" for s in snippets)

    # 2. Criar snippet customizado no workspace
    res_create = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets",
        headers=auth_headers,
        json={
            "title": "Testar Slice Terminal",
            "command": "pytest src/slices/terminal/tests/test_terminal_slice.py -q",
            "description": "Roda os testes automatizados da fatia terminal",
            "category": "guardrails",
            "target_profile": "container_shell",
            "cwd": "/app",
            "auto_execute": True,
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    snippet_id = created["id"]
    assert created["title"] == "Testar Slice Terminal"
    assert created["is_builtin"] is False
    assert created["auto_execute"] is True

    # 3. Atualizar snippet customizado e também editar o agente/executor de um comando pré-cadastrado
    res_update = await client.put(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets/{snippet_id}",
        headers=auth_headers,
        json={
            "title": "Testar Slice Terminal (Modo Rápido)",
            "target_profile": "agy",
            "auto_execute": False,
        },
    )
    assert res_update.status_code == 200
    updated = res_update.json()
    assert updated["title"] == "Testar Slice Terminal (Modo Rápido)"
    assert updated["target_profile"] == "agy"
    assert updated["auto_execute"] is False

    res_update_builtin = await client.put(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets/builtin-sf-verify",
        headers=auth_headers,
        json={
            "title": "Verificação Completa via Agy",
            "target_profile": "agy",
        },
    )
    assert res_update_builtin.status_code == 200
    assert res_update_builtin.json()["target_profile"] == "agy"

    # 4. Excluir snippet pré-cadastrado e customizado
    res_del_builtin = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets/builtin-sf-verify",
        headers=auth_headers,
    )
    assert res_del_builtin.status_code == 204

    res_del = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets/{snippet_id}",
        headers=auth_headers,
    )
    assert res_del.status_code == 204

    # 5. Confirmar remoção persistente de ambos
    res_after = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets",
        headers=auth_headers,
    )
    assert res_after.status_code == 200
    remaining_ids = {s["id"] for s in res_after.json()["items"]}
    assert snippet_id not in remaining_ids
    assert "builtin-sf-verify" not in remaining_ids


def test_detect_waiting_for_interaction() -> None:
    from src.slices.terminal.service import detect_waiting_for_interaction

    assert detect_waiting_for_interaction(
        "Como prefere o comportamento?\n1. (Recommended) Opção A\n2. Opção B",
        "agy",
    )
    assert detect_waiting_for_interaction(
        "Deseja continuar com a instalação? [Y/n] ",
        "host_bash",
    )
    assert detect_waiting_for_interaction(
        "[sudo] password for mol: ",
        "host_bash",
    )
    assert not detect_waiting_for_interaction(
        "Build concluído com sucesso em 2.3s.\nmol@agy1:~$ ",
        "host_bash",
    )


