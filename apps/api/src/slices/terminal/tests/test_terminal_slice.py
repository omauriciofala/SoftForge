import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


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
    assert "claude" in profile_ids
    assert "codex" in profile_ids
    assert "opencode" in profile_ids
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

    # 8. Perfis de Agentes IA do host (hermes / agy / claude) nunca caem em fallback de container_shell quando a ponte está offline
    monkeypatch_token = pytest.MonkeyPatch()
    monkeypatch_token.setenv("SOFTFORGE_PTY_BRIDGE_TOKEN", "")
    try:
        res_hermes_offline = await client.post(
            f"/api/v1/workspaces/{ws_id}/terminal/sessions",
            headers=auth_headers,
            json={"profile": "hermes", "cols": 100, "rows": 30},
        )
        assert res_hermes_offline.status_code == 503
        res_claude_offline = await client.post(
            f"/api/v1/workspaces/{ws_id}/terminal/sessions",
            headers=auth_headers,
            json={"profile": "claude", "cols": 100, "rows": 30},
        )
        assert res_claude_offline.status_code == 503
        res_codex_offline = await client.post(
            f"/api/v1/workspaces/{ws_id}/terminal/sessions",
            headers=auth_headers,
            json={"profile": "codex", "cols": 100, "rows": 30},
        )
        assert res_codex_offline.status_code == 503
        res_opencode_offline = await client.post(
            f"/api/v1/workspaces/{ws_id}/terminal/sessions",
            headers=auth_headers,
            json={"profile": "opencode", "cols": 100, "rows": 30},
        )
        assert res_opencode_offline.status_code == 503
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
    assert any(s["id"] == "builtin-sf-dev-tasks" and s["target_profile"] == "host_bash" for s in snippets)
    assert any(s["id"] == "builtin-agy-grill-me" and s["target_profile"] == "agy" for s in snippets)
    assert any(s["id"] == "builtin-claude-tarefas" and s["target_profile"] == "claude" for s in snippets)
    assert any(s["id"] == "builtin-codex-tarefas" and s["target_profile"] == "codex" for s in snippets)
    assert any(s["id"] == "builtin-opencode-tarefas" and s["target_profile"] == "opencode" for s in snippets)
    assert any(s["id"] == "builtin-opencode-mcp-list" and s["target_profile"] == "opencode" for s in snippets)
    assert any(s["id"] == "builtin-srv-codex-device-login" and s["target_profile"] == "host_bash" for s in snippets)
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
        f"/api/v1/workspaces/{ws_id}/terminal/snippets/builtin-git-status",
        headers=auth_headers,
        json={
            "title": "Git Status via Agy",
            "target_profile": "agy",
        },
    )
    assert res_update_builtin.status_code == 200
    assert res_update_builtin.json()["target_profile"] == "agy"

    # 4. Excluir snippet pré-cadastrado e customizado
    res_del_builtin = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/snippets/builtin-git-status",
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
    assert "builtin-git-status" not in remaining_ids


def test_saved_builtin_snippets_leave_dev_directories() -> None:
    """Comandos nativos salvos saem das pastas de desenvolvimento; os do usuário não mudam."""
    from src.slices.terminal import service as terminal_service

    dev_dir = "/var/www/dev2-sf.exemplo.com"

    def saved(snippet_id: str, command: str, title: str, *, is_builtin: bool = True):
        return terminal_service.TerminalSnippetItem(
            id=snippet_id,
            workspace_id="ws",
            title=title,
            command=command,
            cwd=dev_dir,
            is_builtin=is_builtin,
            created_at=1.0,
        )

    items, changed = terminal_service._refresh_saved_builtin_snippets(
        [
            saved("builtin-sf-verify", "python3 tools/scripts/verify.py", "Verificar"),
            saved("builtin-git-status", "git status -sb", "Meu título"),
            saved("builtin-agy-atualizar-producao", "/atualizar-produção", "Promover"),
            saved("meu-comando", "ls", "Meu comando", is_builtin=False),
        ]
    )
    by_id = {item.id: item for item in items}
    assert changed is True
    assert "builtin-sf-verify" not in by_id
    assert (by_id["builtin-git-status"].title, by_id["builtin-git-status"].cwd) == ("Meu título", None)
    assert by_id["builtin-agy-atualizar-producao"].command == "/sf-atualiza-prod"
    assert by_id["meu-comando"].cwd == dev_dir
    assert terminal_service._refresh_saved_builtin_snippets(items) == (items, False)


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
    assert detect_waiting_for_interaction(
        "Deseja aplicar a migração agora?",
        "codex",
    )
    assert detect_waiting_for_interaction(
        "Qual abordagem arquitetural devemos adotar neste módulo?",
        "opencode",
    )
    assert not detect_waiting_for_interaction(
        "Build concluído com sucesso em 2.3s.\ndev@servidor:~$ ",
        "host_bash",
    )


@pytest.mark.asyncio
async def test_agent_tabs_provisional_code_persistence_and_close_actions(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    import uuid as _uuid

    from src.slices.dev_tasks.models import TASK_CODE_RE
    from src.slices.terminal import service as terminal_service

    ws_id = test_workspace["id"]
    fake_sessions: dict[str, dict] = {}
    pid_counter = 50000

    async def fake_bridge_rpc(payload: dict, timeout: float = 3.0) -> dict | None:
        nonlocal pid_counter
        _ = timeout
        cmd = payload.get("cmd")
        w_id = str(payload.get("workspace_id", ""))
        if cmd == "profiles":
            return {"ok": True, "allowed_cwds": []}
        if cmd == "list":
            items = [
                dict(s)
                for s in fake_sessions.values()
                if s["workspace_id"] == w_id
            ]
            return {"ok": True, "sessions": items}
        if cmd == "create":
            pid_counter += 1
            sid = str(_uuid.uuid4())
            now = time.time()
            sess = {
                "id": sid,
                "workspace_id": w_id,
                "user_id": str(payload.get("user_id", "")),
                "user_email": str(payload.get("user_email", "")),
                "profile": str(payload.get("profile", "agy")),
                "title": payload.get("title") or "#01",
                "cwd": payload.get("cwd") or "/var/www/dev-sf.exemplo.com",
                "cols": int(payload.get("cols", 120)),
                "rows": int(payload.get("rows", 34)),
                "pid": pid_counter,
                "is_alive": True,
                "exit_code": None,
                "created_at": now,
                "last_activity_at": now,
                "attached_clients": 0,
                "activity_state": "idle",
            }
            fake_sessions[sid] = sess
            return {"ok": True, "session": dict(sess)}
        if cmd == "close":
            sid = str(payload.get("session_id", ""))
            if sid in fake_sessions:
                del fake_sessions[sid]
                return {"ok": True}
            return {"ok": False, "error": "Sessão não encontrada"}
        return {"ok": True}

    monkeypatch.setattr(terminal_service, "_bridge_rpc", fake_bridge_rpc)

    # 1. Abrir aba do agente Agy -> recebe código provisório XXX-XXX em memória, sem salvar em dev_tasks
    res_agy = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "agy", "cols": 120, "rows": 34},
    )
    assert res_agy.status_code == 201
    agy_sess = res_agy.json()
    assert TASK_CODE_RE.match(agy_sess["task_code"])
    assert agy_sess["title"] == agy_sess["task_code"]
    assert agy_sess["task_persisted"] is False

    # 1.1 Abrir aba do agente Claude -> também recebe código provisório XXX-XXX em memória
    res_claude = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "claude", "cols": 120, "rows": 34},
    )
    assert res_claude.status_code == 201
    claude_sess = res_claude.json()
    assert TASK_CODE_RE.match(claude_sess["task_code"])
    assert claude_sess["title"] == claude_sess["task_code"]
    assert claude_sess["task_persisted"] is False
    await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{claude_sess['id']}",
        headers=auth_headers,
    )

    # 1.2 Abrir aba do agente Codex -> também recebe código provisório XXX-XXX em memória
    res_codex = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "codex", "cols": 120, "rows": 34},
    )
    assert res_codex.status_code == 201
    codex_sess = res_codex.json()
    assert TASK_CODE_RE.match(codex_sess["task_code"])
    assert codex_sess["title"] == codex_sess["task_code"]
    assert codex_sess["task_persisted"] is False
    await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{codex_sess['id']}",
        headers=auth_headers,
    )

    # 1.3 Abrir aba do agente OpenCode -> também recebe código provisório XXX-XXX em memória
    res_opencode = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "opencode", "cols": 120, "rows": 34},
    )
    assert res_opencode.status_code == 201
    opencode_sess = res_opencode.json()
    assert TASK_CODE_RE.match(opencode_sess["task_code"])
    assert opencode_sess["title"] == opencode_sess["task_code"]
    assert opencode_sess["task_persisted"] is False
    await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{opencode_sess['id']}",
        headers=auth_headers,
    )

    res_tasks_empty = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
    )
    assert res_tasks_empty.status_code == 200
    assert res_tasks_empty.json()["total"] == 0

    # 2. Fechar aba sem trabalho formal -> não grava nada em dev_tasks
    res_close_empty = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{agy_sess['id']}",
        headers=auth_headers,
    )
    assert res_close_empty.status_code == 204
    res_tasks_still_empty = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
    )
    assert res_tasks_still_empty.json()["total"] == 0

    # 3. Abrir aba Hermes, criar tarefa vinculada ao código provisório e validar atualização em /sessions
    res_hermes = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "hermes", "cols": 120, "rows": 34},
    )
    assert res_hermes.status_code == 201
    hermes_sess = res_hermes.json()
    prov_code = hermes_sess["task_code"]
    assert TASK_CODE_RE.match(prov_code)

    res_create_t1 = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
        json={
            "title": "Executar diagnóstico via Hermes",
            "code": prov_code,
            "terminal_session_id": hermes_sess["id"],
            "initial_status": "new",
        },
    )
    assert res_create_t1.status_code == 201
    t1 = res_create_t1.json()
    assert t1["code"] == prov_code
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks/{t1['id']}/interview",
            headers=auth_headers,
        )
    ).status_code == 200

    res_list_after_create = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    assert res_list_after_create.status_code == 200
    listed_hermes = next(
        s for s in res_list_after_create.json()["items"] if s["id"] == hermes_sess["id"]
    )
    assert listed_hermes["task_persisted"] is True
    assert listed_hermes["task_code"] == prov_code
    assert listed_hermes["title"] == prov_code
    assert listed_hermes["task_title"] == "Executar diagnóstico via Hermes"
    assert listed_hermes["task_status"] == "interview"

    # 4. Assumir tarefa já existente planejada na mesma aba -> aba troca dinamicamente para o código da tarefa assumida
    res_existing = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
        json={
            "title": "Tarefa pré-existente para assumir",
            "initial_status": "new",
        },
    )
    assert res_existing.status_code == 201
    existing_task = res_existing.json()
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks/{existing_task['code']}/interview",
            headers=auth_headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/dev-tasks/{existing_task['code']}/plan",
            headers=auth_headers,
            json={
                "plan_markdown": "## Plano",
                "target_files": ["apps/api/src/slices/terminal/service.py"],
                "acceptance_criteria": ["Teste aprovado"],
                "verification_command": "echo OK",
            },
        )
    ).status_code == 200

    res_claim = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{existing_task['code']}/claim",
        headers=auth_headers,
        json={"agent_name": "hermes", "terminal_session_id": hermes_sess["id"]},
    )
    assert res_claim.status_code == 200

    res_list_after_claim = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    listed_after_claim = next(
        s for s in res_list_after_claim.json()["items"] if s["id"] == hermes_sess["id"]
    )
    assert listed_after_claim["task_code"] == existing_task["code"]
    assert listed_after_claim["title"] == existing_task["code"]
    assert listed_after_claim["task_status"] == "in_progress"

    # 5. Fechar aba escolhendo keep_pending -> volta status para 'planned' e desvincula sessão
    res_close_keep = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{hermes_sess['id']}?unfinished_task_action=keep_pending",
        headers=auth_headers,
    )
    assert res_close_keep.status_code == 204
    res_check_keep = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{existing_task['code']}",
        headers=auth_headers,
    )
    assert res_check_keep.status_code == 200
    assert res_check_keep.json()["status"] == "planned"
    assert res_check_keep.json()["terminal_session_id"] is None
    assert len(res_check_keep.json()["notes"]) >= 1

    # 6. Fechar aba escolhendo cancel -> marca tarefa aberta vinculada como 'cancelled'
    res_agy2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "agy", "cols": 120, "rows": 34},
    )
    assert res_agy2.status_code == 201
    agy2 = res_agy2.json()
    res_t_cancel = await client.post(
        f"/api/v1/workspaces/{ws_id}/dev-tasks",
        headers=auth_headers,
        json={
            "title": "Tarefa que será cancelada ao fechar aba",
            "code": agy2["task_code"],
            "terminal_session_id": agy2["id"],
        },
    )
    assert res_t_cancel.status_code == 201
    t_cancel = res_t_cancel.json()

    res_close_cancel = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{agy2['id']}?unfinished_task_action=cancel",
        headers=auth_headers,
    )
    assert res_close_cancel.status_code == 204
    res_check_cancel = await client.get(
        f"/api/v1/workspaces/{ws_id}/dev-tasks/{t_cancel['code']}",
        headers=auth_headers,
    )
    assert res_check_cancel.status_code == 200
    assert res_check_cancel.json()["status"] == "cancelled"
    assert res_check_cancel.json()["terminal_session_id"] is None


@pytest.mark.asyncio
async def test_terminal_catalog_merges_active_project_dev_paths_with_dev_first_guard(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    ws_id = test_workspace["id"]

    active_proj = await client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers=auth_headers,
        json={
            "name": "Portal Custom",
            "domain": "custom.exemplo.com",
            "dev_path": "/var/www/dev-custom.exemplo.com",
            "prod_path": "/var/www/custom.exemplo.com",
            "status": "active",
        },
    )
    assert active_proj.status_code == 201, active_proj.text

    archived_proj = await client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers=auth_headers,
        json={
            "name": "Legacy Arquivado",
            "domain": "legacy.exemplo.com",
            "dev_path": "/var/www/dev-legacy.exemplo.com",
            "prod_path": "/var/www/legacy.exemplo.com",
            "status": "archived",
        },
    )
    assert archived_proj.status_code == 201, archived_proj.text

    bad_prod_proj = await client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers=auth_headers,
        json={
            "name": "Projeto Sem Dev Prefix",
            "domain": "unsafe.exemplo.com",
            "dev_path": "/var/www/unsafe.exemplo.com",
            "prod_path": "/var/www/unsafe.exemplo.com",
            "status": "active",
        },
    )
    assert bad_prod_proj.status_code == 201, bad_prod_proj.text

    cat_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/catalog",
        headers=auth_headers,
    )
    assert cat_res.status_code == 200
    cwd_paths = [c["path"] for c in cat_res.json()["allowed_cwds"]]

    assert "/var/www/dev-custom.exemplo.com" in cwd_paths
    assert "/var/www/custom.exemplo.com" not in cwd_paths
    assert "/var/www/dev-legacy.exemplo.com" not in cwd_paths
    assert "/var/www/unsafe.exemplo.com" not in cwd_paths


@pytest.mark.asyncio
async def test_terminal_agent_settings_crud_validation_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers: dict[str, str],
    test_workspace: dict,
) -> None:
    from sqlalchemy import select

    from src.slices.auth.models import User
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    ws_id = test_workspace["id"]

    # 1. Default sem registros: retorna os 5 agentes habilitados com opencode em primeiro
    res_get = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
        headers=auth_headers,
    )
    assert res_get.status_code == 200, res_get.text
    items = res_get.json()["items"]
    assert [it["agent_profile"] for it in items] == [
        "opencode",
        "agy",
        "claude",
        "codex",
        "hermes",
    ]
    assert all(it["is_enabled"] is True for it in items)

    # 2. Atualização válida persiste no banco (desabilita codex e hermes)
    res_put = await client.put(
        f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
        headers=auth_headers,
        json={
            "items": [
                {"agent_profile": "opencode", "is_enabled": True},
                {"agent_profile": "agy", "is_enabled": True},
                {"agent_profile": "claude", "is_enabled": True},
                {"agent_profile": "codex", "is_enabled": False},
                {"agent_profile": "hermes", "is_enabled": False},
            ]
        },
    )
    assert res_put.status_code == 200, res_put.text
    updated_map = {it["agent_profile"]: it["is_enabled"] for it in res_put.json()["items"]}
    assert updated_map == {
        "opencode": True,
        "agy": True,
        "claude": True,
        "codex": False,
        "hermes": False,
    }

    res_get2 = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
        headers=auth_headers,
    )
    assert res_get2.status_code == 200
    assert {it["agent_profile"]: it["is_enabled"] for it in res_get2.json()["items"]} == updated_map

    # 3. Regra de domínio: rejeita desabilitar todos os agentes (mínimo 1 ativo) -> 422
    res_zero = await client.put(
        f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
        headers=auth_headers,
        json={
            "items": [
                {"agent_profile": "opencode", "is_enabled": False},
                {"agent_profile": "agy", "is_enabled": False},
                {"agent_profile": "claude", "is_enabled": False},
                {"agent_profile": "codex", "is_enabled": False},
                {"agent_profile": "hermes", "is_enabled": False},
            ]
        },
    )
    assert res_zero.status_code == 422

    # 4. RBAC negativa: usuário MEMBER recebe 403 em GET/PUT /agent-settings e POST /promote
    member_email = f"member_{uuid.uuid4().hex[:8]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": member_email, "password": "Password123!", "full_name": "Member Terminal"},
    )
    member_login = await client.post(
        "/api/v1/auth/login",
        json={"email": member_email, "password": "Password123!"},
    )
    member_token = member_login.json()["access_token"]
    member_headers = {"Authorization": f"Bearer {member_token}"}

    u_row = (await db_session.execute(select(User).where(User.email == member_email))).scalar_one()
    db_session.add(
        WorkspaceMember(
            workspace_id=uuid.UUID(ws_id),
            user_id=u_row.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    await db_session.commit()

    assert (
        await client.get(
            f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
            headers=member_headers,
        )
    ).status_code == 403
    assert (
        await client.put(
            f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
            headers=member_headers,
            json={"items": [{"agent_profile": "opencode", "is_enabled": True}]},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/terminal/sessions/fake-sid/promote",
            headers=member_headers,
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_terminal_ephemeral_sessions_isolation_promote_and_close(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.slices.terminal import service as term_service

    ws_id = test_workspace["id"]
    fake_host_sessions: dict[str, dict] = {}

    async def fake_bridge_rpc(payload: dict, timeout: float = 3.0) -> dict | None:
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "create":
            sid = str(uuid.uuid4())
            assert payload.get("active_task_marker") is None
            sess = {
                "id": sid,
                "workspace_id": ws_id,
                "user_id": payload.get("user_id", str(uuid.uuid4())),
                "user_email": payload.get("user_email", "owner@softforge.com"),
                "profile": payload.get("profile", "opencode"),
                "title": payload.get("title") or payload.get("profile", "opencode"),
                "cwd": payload.get("cwd") or "/var/www/dev-sf.exemplo.com",
                "cols": payload.get("cols", 120),
                "rows": payload.get("rows", 34),
                "pid": 42424,
                "is_alive": True,
                "exit_code": None,
                "created_at": 1700000000.0,
                "last_activity_at": 1700000000.0,
                "attached_clients": 0,
            }
            fake_host_sessions[sid] = sess
            return {"ok": True, "session": dict(sess)}
        if cmd == "list":
            return {"ok": True, "sessions": [dict(v) for v in fake_host_sessions.values()]}
        if cmd == "close":
            sid = str(payload.get("session_id", ""))
            if sid in fake_host_sessions:
                del fake_host_sessions[sid]
                return {"ok": True}
            return {"ok": False, "error": "not found"}
        if cmd == "profiles":
            return {"ok": True, "allowed_cwds": []}
        return {"ok": False}

    monkeypatch.setattr(term_service, "_bridge_rpc", fake_bridge_rpc)

    # 1. Cria sessão efêmera do OpenCode (sem polluição no /ia/<agente>)
    res_eph = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={
            "profile": "opencode",
            "cols": 120,
            "rows": 34,
            "ephemeral": True,
        },
    )
    assert res_eph.status_code == 201, res_eph.text
    eph_sid = res_eph.json()["id"]
    assert eph_sid in term_service._get_ephemeral_session_ids(ws_id)

    # 2. list_terminal_sessions público oculta a sessão efêmera
    res_list_hidden = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    assert res_list_hidden.status_code == 200
    assert all(it["id"] != eph_sid for it in res_list_hidden.json()["items"])

    # 3. Promover sessão ('Abrir no Console') remove flag efêmero e a torna visível
    res_promote = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{eph_sid}/promote",
        headers=auth_headers,
    )
    assert res_promote.status_code == 200, res_promote.text
    promoted = res_promote.json()
    assert promoted["id"] == eph_sid
    assert eph_sid not in term_service._get_ephemeral_session_ids(ws_id)

    res_list_after_promote = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
    )
    assert any(it["id"] == eph_sid for it in res_list_after_promote.json()["items"])

    # 4. Cria segunda sessão efêmera e fecha direto via DELETE -> limpa registro efêmero
    res_eph2 = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "agy", "cols": 120, "rows": 34, "ephemeral": True},
    )
    assert res_eph2.status_code == 201
    eph2_sid = res_eph2.json()["id"]
    assert eph2_sid in term_service._get_ephemeral_session_ids(ws_id)

    res_del = await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{eph2_sid}",
        headers=auth_headers,
    )
    assert res_del.status_code == 204
    assert eph2_sid not in term_service._get_ephemeral_session_ids(ws_id)

    await client.delete(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions/{eph_sid}",
        headers=auth_headers,
    )


@pytest.mark.asyncio
async def test_get_terminal_session_transcript_strips_ansi_and_tui_borders(
    test_workspace: dict,
) -> None:
    import uuid as uuid_lib

    from fastapi import HTTPException

    from src.slices.terminal import service as term_service

    ws_id = uuid_lib.UUID(test_workspace["id"])
    raw_sample = (
        "\x1b[36m╭──────────────╮\x1b[0m\r\n"
        "\x1b[1mEntrevista WT6-ABC\x1b[0m\r\n"
        "───────────────\r\n"
        "Decisão: Manter 3 abas no modal.\r\n"
        "Arquivo afetado: `apps/web/src/features/dev_tasks/InterviewWorkspaceModal.tsx`\r\n"
    ).encode()

    fake_sess = term_service.local_pty_manager.spawn(
        workspace_id=str(ws_id),
        user_id=str(uuid_lib.uuid4()),
        user_email="owner@softforge.com",
        profile="container_shell",
        title="transcript-test",
        cwd="/app",
        cols=100,
        rows=30,
    )
    try:
        fake_sess.buffer.append(raw_sample)
        cleaned = await term_service.get_terminal_session_transcript(
            workspace_id=ws_id,
            session_id=fake_sess.session_id,
        )
        assert "\x1b[" not in cleaned
        assert "───────────────" not in cleaned
        assert "Entrevista WT6-ABC" in cleaned
        assert "Decisão: Manter 3 abas no modal." in cleaned
        assert "InterviewWorkspaceModal.tsx" in cleaned

        with pytest.raises(HTTPException) as exc_info:
            await term_service.get_terminal_session_transcript(
                workspace_id=ws_id,
                session_id="inexistente-999",
            )
        assert exc_info.value.status_code == 404
    finally:
        term_service.local_pty_manager.close(fake_sess)


@pytest.mark.asyncio
async def test_list_terminal_sessions_syncs_agent_conversation_id_and_preserves_after_close(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    import uuid as uuid_lib

    from src.slices.terminal import service as term_service

    ws_str = test_workspace["id"]

    res_create = await client.post(
        f"/api/v1/workspaces/{ws_str}/dev-tasks",
        headers=auth_headers,
        json={"title": "Sync conversa watcher", "initial_status": "new"},
    )
    assert res_create.status_code == 201, res_create.text
    task_code = res_create.json()["code"]
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_str}/dev-tasks/{task_code}/interview",
            headers=auth_headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_str}/dev-tasks/{task_code}/plan",
            headers=auth_headers,
            json={
                "plan_markdown": "## Plano",
                "target_files": ["a.py"],
                "acceptance_criteria": ["OK"],
                "verification_command": "echo OK",
            },
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_str}/dev-tasks/{task_code}/claim",
            headers=auth_headers,
            json={"agent_name": "codex", "agent_profile": "codex", "terminal_session_id": "pty-sync-1"},
        )
    ).status_code == 200

    bridge_sessions: list[dict] = [
        {
            "id": "pty-sync-1",
            "workspace_id": ws_str,
            "user_id": str(uuid_lib.uuid4()),
            "user_email": "owner@softforge.com",
            "profile": "codex",
            "title": task_code,
            "cwd": "/var/www/dev-sf.exemplo.com",
            "cols": 120,
            "rows": 34,
            "pid": 77111,
            "is_alive": True,
            "exit_code": None,
            "created_at": time.time(),
            "last_activity_at": time.time(),
            "attached_clients": 0,
            "activity_state": "idle",
            "agent_conversation_id": "codex-thr-synced-999",
        }
    ]

    async def fake_bridge_rpc(payload: dict, timeout: float = 3.0) -> dict | None:
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "list":
            return {"ok": True, "sessions": [dict(s) for s in bridge_sessions]}
        if cmd == "close":
            bridge_sessions.clear()
            return {"ok": True}
        return {"ok": True}

    monkeypatch.setattr(term_service, "_bridge_rpc", fake_bridge_rpc)

    res_list = await client.get(
        f"/api/v1/workspaces/{ws_str}/terminal/sessions",
        headers=auth_headers,
    )
    assert res_list.status_code == 200, res_list.text
    items = res_list.json()["items"]
    assert len(items) == 1
    assert items[0]["agent_conversation_id"] == "codex-thr-synced-999"
    assert items[0]["task_agent_conversation_id"] == "codex-thr-synced-999"
    assert items[0]["task_agent_profile"] == "codex"

    res_task_mid = await client.get(
        f"/api/v1/workspaces/{ws_str}/dev-tasks/{task_code}",
        headers=auth_headers,
    )
    assert res_task_mid.status_code == 200
    assert res_task_mid.json()["agent_conversation_id"] == "codex-thr-synced-999"
    assert res_task_mid.json()["agent_profile"] == "codex"

    # Fechar a aba com unfinished_task_action=keep_pending limpa terminal_session_id,
    # mas preserva agent_conversation_id e agent_profile
    res_del = await client.delete(
        f"/api/v1/workspaces/{ws_str}/terminal/sessions/pty-sync-1?unfinished_task_action=keep_pending",
        headers=auth_headers,
    )
    assert res_del.status_code == 204
    res_task_after = await client.get(
        f"/api/v1/workspaces/{ws_str}/dev-tasks/{task_code}",
        headers=auth_headers,
    )
    assert res_task_after.status_code == 200
    assert res_task_after.json()["terminal_session_id"] is None
    assert res_task_after.json()["agent_conversation_id"] == "codex-thr-synced-999"
    assert res_task_after.json()["agent_profile"] == "codex"


@pytest.mark.asyncio
async def test_pty_bridge_binary_availability_and_enforcement(
    client: AsyncClient,
    auth_headers: dict[str, str],
    test_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """Frente 5 (J43-JH3): _check_binary_availability no bridge, catálogo/agent-settings e bloqueio pré-spawn."""
    import importlib.util
    from pathlib import Path

    import src.slices.terminal.service as term_service

    bridge_path = Path(__file__).resolve().parents[5] / "tools" / "bridges" / "sf-pty-bridge.py"
    if bridge_path.exists():
        spec = importlib.util.spec_from_file_location("sf_pty_bridge_test_mod", str(bridge_path))
        assert spec and spec.loader
        bridge_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge_mod)

        # 1. Validação real do binário no host (~/.opencode/bin incluso)
        ok_missing, _resolved_none, reason_missing = bridge_mod._check_binary_availability(
            "/tmp/nao-existe-opencode-bin-999"
        )
        assert ok_missing is False
        assert reason_missing is not None

        fake_home = tmp_path / "home"
        opencode_dir = fake_home / ".opencode" / "bin"
        opencode_dir.mkdir(parents=True)
        fake_bin = opencode_dir / "opencode"
        fake_bin.write_text("#!/bin/sh\nexit 0\n")
        fake_bin.chmod(0o755)
        monkeypatch.setenv("HOME", str(fake_home))

        ok_found, resolved_found, reason_found = bridge_mod._check_binary_availability("opencode")
        assert ok_found is True
        assert resolved_found == str(fake_bin)
        assert reason_found is None

    # 2. Catálogo, agent-settings e create_terminal_session respeitam available=False da ponte PTY
    spawn_called = False

    async def fake_bridge_rpc(payload: dict, timeout: float = 3.0) -> dict | None:
        nonlocal spawn_called
        _ = timeout
        cmd = payload.get("cmd")
        if cmd == "profiles":
            return {
                "ok": True,
                "profiles": [
                    {"id": "agy", "available": True, "unavailable_reason": None},
                    {
                        "id": "opencode",
                        "available": False,
                        "unavailable_reason": "Executável 'opencode' não encontrado no PATH configurado.",
                    },
                    {"id": "claude", "available": True, "unavailable_reason": None},
                    {"id": "codex", "available": True, "unavailable_reason": None},
                    {"id": "hermes", "available": True, "unavailable_reason": None},
                ],
                "allowed_cwds": [],
            }
        if cmd == "create":
            spawn_called = True
        return {"ok": True}

    monkeypatch.setattr(term_service, "_bridge_rpc", fake_bridge_rpc)
    ws_id = test_workspace["id"]

    res_cat = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/catalog",
        headers=auth_headers,
    )
    assert res_cat.status_code == 200
    profs = {p["id"]: p for p in res_cat.json()["profiles"]}
    assert profs["opencode"]["available"] is False
    assert "opencode" in (profs["opencode"]["unavailable_reason"] or "").lower()
    assert profs["agy"]["available"] is True

    res_settings = await client.get(
        f"/api/v1/workspaces/{ws_id}/terminal/agent-settings",
        headers=auth_headers,
    )
    assert res_settings.status_code == 200
    items = {it["agent_profile"]: it for it in res_settings.json()["items"]}
    assert items["opencode"]["available"] is False
    assert "opencode" in (items["opencode"]["unavailable_reason"] or "").lower()

    res_spawn = await client.post(
        f"/api/v1/workspaces/{ws_id}/terminal/sessions",
        headers=auth_headers,
        json={"profile": "opencode", "cols": 100, "rows": 30},
    )
    assert res_spawn.status_code == 400
    assert spawn_called is False










@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role", "modules", "allowed"),
    [
        ("admin", ["dev-tasks"], False),
        ("admin", ["dev-tasks", "terminal"], True),
        ("admin", None, True),
        ("owner", ["dev-tasks"], True),
    ],
)
async def test_terminal_websocket_respects_module_list(
    db_session: AsyncSession,
    test_workspace: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    role: str,
    modules: list[str] | None,
    allowed: bool,
) -> None:
    from unittest.mock import AsyncMock

    from sqlalchemy import select

    from src.core.security import create_access_token
    from src.slices.terminal import router as terminal_router
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    ws_id = uuid.UUID(test_workspace["id"])
    member = (
        await db_session.execute(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws_id))
    ).scalar_one()
    member.role = WorkspaceRole(role)
    member.allowed_modules = modules
    await db_session.commit()

    stream = AsyncMock()
    monkeypatch.setattr(terminal_router, "stream_terminal_websocket", stream)
    websocket = AsyncMock()
    await terminal_router.terminal_websocket_endpoint(
        websocket=websocket,
        workspace_id=ws_id,
        session_id="sid",
        session=db_session,
        token=create_access_token({"sub": str(member.user_id)}),
        cols=None,
        rows=None,
    )

    assert websocket.accept.await_count == int(allowed)
    assert stream.await_count == int(allowed)
    if not allowed:
        websocket.close.assert_awaited_once_with(code=1008)
