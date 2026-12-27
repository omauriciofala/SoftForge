"""Testes das travas determinísticas (safety-gate.py, commit-msg) e espelho Obsidian."""

from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
import json
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools" / "scripts"))

import dev_tasks  # noqa: E402


def _load_module(name: str, file_path: Path):
    loader = SourceFileLoader(name, str(file_path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_obsidian_mirror_and_markers(tmp_path: Path, monkeypatch) -> None:
    markers_dir = tmp_path / "markers"
    vault_dir = tmp_path / "vault"
    legacy_plan_dir = vault_dir / "5. Agêntico" / "Projetos" / "sf.redepronta.com" / "Planos"
    legacy_rel_dir = vault_dir / "5. Agêntico" / "Projetos" / "sf.redepronta.com" / "Relatórios"
    legacy_plan_dir.mkdir(parents=True, exist_ok=True)
    legacy_rel_dir.mkdir(parents=True, exist_ok=True)
    legacy_plan = legacy_plan_dir / "2026-10-21 - Plano Legado Sem Codigo.md"
    legacy_rel = legacy_rel_dir / "2026-10-21 - Relatorio Legado Sem Codigo.md"
    legacy_plan.write_text("PLANO_INTACTO", encoding="utf-8")
    legacy_rel.write_text("RELATORIO_INTACTO", encoding="utf-8")

    monkeypatch.setenv("SOFTFORGE_ACTIVE_TASKS_DIR", str(markers_dir))
    monkeypatch.setenv("SOFTFORGE_OBSIDIAN_VAULT_DIR", str(vault_dir))
    monkeypatch.setenv("SOFTFORGE_SKIP_OBSIDIAN_SYNC", "1")

    task_data = {
        "id": "uuid-1",
        "code": "K7M-9P2",
        "title": "Validar espelho Obsidian",
        "slice_name": "dev_tasks",
        "priority": "high",
        "status": "planned",
        "assigned_agent": "antigravity",
        "domain_target": "sf.redepronta.com",
        "interview_summary": "Alinhado",
        "plan_markdown": "## Plano\n- Passo 1",
        "target_files": ["a.py"],
        "acceptance_criteria": ["Teste ok"],
        "verification_command": "echo OK",
        "delivery_summary": "Entrega concluída",
        "dev_commit_sha": "abc1234",
        "prod_version": "v1.1.18",
        "subtasks": [],
        "notes": [],
    }

    marker = dev_tasks.write_active_task_marker(task_data, agent_override="antigravity")
    assert marker and marker.exists()
    assert json.loads(marker.read_text(encoding="utf-8"))["code"] == "K7M-9P2"

    plan_doc = dev_tasks.sync_obsidian_plan_doc(task_data, vault_dir=vault_dir)
    assert plan_doc and plan_doc.exists()
    assert "[K7M-9P2]" in plan_doc.name
    assert "Passo 1" in plan_doc.read_text(encoding="utf-8")

    # Segunda execução atualiza o arquivo existente sem duplicar nem excluir
    task_data["plan_markdown"] = "## Plano\n- Passo 2"
    plan_doc_2 = dev_tasks.sync_obsidian_plan_doc(task_data, vault_dir=vault_dir)
    assert plan_doc_2 == plan_doc
    assert "Passo 2" in plan_doc_2.read_text(encoding="utf-8")

    report_doc = dev_tasks.sync_obsidian_report_doc(task_data, vault_dir=vault_dir)
    assert report_doc and report_doc.exists()
    assert "[K7M-9P2]" in report_doc.name
    assert "abc1234" in report_doc.read_text(encoding="utf-8")
    assert legacy_plan.read_text(encoding="utf-8") == "PLANO_INTACTO"
    assert legacy_rel.read_text(encoding="utf-8") == "RELATORIO_INTACTO"

    dev_tasks.remove_active_task_marker("K7M-9P2", task_data)
    assert not marker.exists()


def test_commit_msg_hook_enforcement(tmp_path: Path, monkeypatch) -> None:
    commit_msg_path = ROOT_DIR / "tools" / "git-hooks" / "commit-msg"
    assert commit_msg_path.is_file()
    hook_mod = _load_module("commit_msg_hook", commit_msg_path)

    markers_dir = tmp_path / "markers"
    markers_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SOFTFORGE_ACTIVE_TASKS_DIR", str(markers_dir))

    msg_file = tmp_path / "COMMIT_EDITMSG"

    # Sem código (XXX-XXX) -> bloqueia (1)
    msg_file.write_text("feat(dev_tasks): alteracao sem codigo\n", encoding="utf-8")
    assert hook_mod.main([str(msg_file)]) == 1

    # Com código sem marcador e sem controller ativo -> bloqueia (1)
    msg_file.write_text("feat(dev_tasks): alteracao sem claim (K7M-9P2)\n", encoding="utf-8")
    monkeypatch.setattr(hook_mod, "_is_in_progress_via_controller", lambda *_args: False)
    assert hook_mod.main([str(msg_file)]) == 1

    # Com marcador ativo -> libera (0)
    (markers_dir / "K7M-9P2.json").write_text(json.dumps({"code": "K7M-9P2"}), encoding="utf-8")
    assert hook_mod.main([str(msg_file)]) == 0


def test_safety_gate_layer2_enforcement(tmp_path: Path) -> None:
    gate_script = Path("/home/mol/Dev/CoreDebian/scripts/agents/safety-gate.py")
    if not gate_script.is_file():
        return

    empty_markers = tmp_path / "empty_markers"
    empty_markers.mkdir(parents=True, exist_ok=True)
    active_markers = tmp_path / "active_markers"
    active_markers.mkdir(parents=True, exist_ok=True)
    (active_markers / "K7M-9P2.json").write_text(json.dumps({"code": "K7M-9P2"}), encoding="utf-8")

    def run_gate(payload: dict, markers_dir: Path) -> dict:
        import os

        env = os.environ.copy()
        env["SOFTFORGE_ACTIVE_TASKS_DIR"] = str(markers_dir)
        res = subprocess.run(
            ["python3", str(gate_script)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
        )
        assert res.returncode == 0
        return json.loads(res.stdout)

    # 1. Bloqueia edição em dev-softforge sem marcador ativo
    deny_dev = run_gate(
        {
            "toolCall": {
                "name": "edit_file",
                "args": {"Path": "/var/www/dev-sf.redepronta.com/AGENTS.md"},
            }
        },
        empty_markers,
    )
    assert deny_dev["decision"] == "deny"

    # 2. Permite edição em Obsidian mesmo sem marcador ativo (Momento 1)
    allow_obs = run_gate(
        {
            "toolCall": {
                "name": "write_file",
                "args": {"Path": "/home/mol/Obsidian/Cerebro/5. Agêntico/Projetos/sf.redepronta.com/Planos/p.md"},
            }
        },
        empty_markers,
    )
    assert allow_obs["decision"] == "allow"

    # 3. Bloqueia edição em produção mesmo COM marcador ativo
    deny_prod = run_gate(
        {
            "toolCall": {
                "name": "edit_file",
                "args": {"Path": "/var/www/sf.redepronta.com/AGENTS.md"},
            }
        },
        active_markers,
    )
    assert deny_prod["decision"] == "deny"

    # 4. Libera edição em dev-softforge quando marcador ativo existe
    allow_dev = run_gate(
        {
            "toolCall": {
                "name": "edit_file",
                "args": {"Path": "/var/www/dev-sf.redepronta.com/AGENTS.md"},
            }
        },
        active_markers,
    )
    assert allow_dev["decision"] == "allow"

    # 5. Permite comando somente-leitura com 2>&1 sem falso positivo de redirecionamento
    allow_readonly_shell = run_gate(
        {
            "cwd": "/var/www/dev-sf.redepronta.com",
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "git log -n 2; echo '---'; ls 2>&1"},
            },
        },
        empty_markers,
    )
    assert allow_readonly_shell["decision"] == "allow"


def test_prod_mode_never_falls_back_to_dev_container(monkeypatch) -> None:
    monkeypatch.delenv("SOFTFORGE_API_CONTAINER", raising=False)

    class _FakeCompleted:
        def __init__(self, returncode: int, stdout: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout

    def fake_run(cmd, **_kwargs):
        container_name = cmd[-1]
        if container_name == "softforge-prod-api":
            return _FakeCompleted(1, "")
        if container_name == "softforge-dev-api":
            return _FakeCompleted(0, "true\n")
        return _FakeCompleted(1, "")

    monkeypatch.setattr(dev_tasks.subprocess, "run", fake_run)

    assert dev_tasks._detect_docker_api_container("prod") is None
    assert dev_tasks._detect_docker_api_container("dev") == "softforge-dev-api"


def test_softforge_mcp_defaults_and_markers(tmp_path: Path, monkeypatch) -> None:
    mcp_script = ROOT_DIR / "tools" / "bridges" / "sf-mcp.py"
    if not mcp_script.is_file():
        return

    mcp_mod = _load_module("softforge_mcp_bridge", mcp_script)
    assert mcp_mod.DEFAULT_MCP_URL == "http://127.0.0.1:8000/api/v1/mcp"

    markers_dir = tmp_path / "mcp_markers"
    monkeypatch.setenv("SOFTFORGE_ACTIVE_TASKS_DIR", str(markers_dir))

    claim_resp = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "id": "uuid-mcp-1",
                            "code": "K7M-9P2",
                            "assigned_agent": "claude-code",
                            "domain_target": "sf.redepronta.com",
                            "target_files": ["a.py"],
                        }
                    ),
                }
            ]
        },
    }
    mcp_mod.sync_local_task_marker(
        "claim_dev_task",
        {"task_id": "K7M-9P2", "agent_name": "claude-code"},
        claim_resp,
    )
    marker = markers_dir / "K7M-9P2.json"
    assert marker.is_file()
    assert json.loads(marker.read_text(encoding="utf-8"))["agent"] == "claude-code"

    submit_resp = {
        "jsonrpc": "2.0",
        "id": 2,
        "result": {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"id": "uuid-mcp-1", "code": "K7M-9P2", "status": "review"}),
                }
            ]
        },
    }
    mcp_mod.sync_local_task_marker(
        "submit_dev_task",
        {"task_id": "K7M-9P2", "summary": "Entregue"},
        submit_resp,
    )
    assert not marker.exists()


def test_portable_tools_no_hardcoded_home_and_obsidian_opt_in(tmp_path: Path, monkeypatch) -> None:
    """Garante portabilidade Onda 2: zero /home/mol hardcoded, Obsidian opt-in e config JSON nas pontes."""
    portable_files = [
        ROOT_DIR / "tools" / "scripts" / "dev_tasks.py",
        ROOT_DIR / "tools" / "bridges" / "sf-pty-bridge.py",
        ROOT_DIR / "tools" / "bridges" / "sf-mcp.py",
        ROOT_DIR / "tools" / "scripts" / "create-softforge-project.sh",
    ]
    for fpath in portable_files:
        assert fpath.is_file(), f"Arquivo portável ausente: {fpath}"
        content = fpath.read_text(encoding="utf-8")
        assert "/home/mol" not in content, f"Path hardcoded /home/mol encontrado em {fpath}"

    # 1. Testar tools/scripts/dev_tasks.py Obsidian opt-in + project_obsidian_path
    monkeypatch.delenv("SOFTFORGE_OBSIDIAN_VAULT_DIR", raising=False)
    monkeypatch.delenv("OBSIDIAN_PROJECTS_DIR", raising=False)
    monkeypatch.delenv("SOFTFORGE_OBSIDIAN_SYNC_CMD", raising=False)
    task_payload = {
        "code": "APT-2N3",
        "title": "Teste Opt-in",
        "domain_target": "agy1.redepronta.com",
        "project_obsidian_path": "5. Agêntico/Agy1",
    }
    assert dev_tasks.sync_obsidian_plan_doc(task_payload) is None
    assert dev_tasks.sync_obsidian_report_doc(task_payload) is None

    vault_dir = tmp_path / "vault"
    monkeypatch.setenv("SOFTFORGE_OBSIDIAN_VAULT_DIR", str(vault_dir))
    plan_file = dev_tasks.sync_obsidian_plan_doc(task_payload)
    assert plan_file is not None and plan_file.is_file()
    assert str(vault_dir / "5. Agêntico" / "Agy1" / "Planos") in str(plan_file)

    fallback_file = dev_tasks.sync_obsidian_report_doc(
        {"code": "FBK-3M4", "title": "Fallback Domain", "domain_target": "custom.local"}
    )
    assert fallback_file is not None and fallback_file.is_file()
    assert str(vault_dir / "5. Agêntico" / "Projetos" / "custom.local" / "Relatórios") in str(fallback_file)

    # 2. Testar tools/bridges/sf-pty-bridge.py config JSON
    cfg_file = tmp_path / "pty-config.json"
    custom_dir = tmp_path / "custom-ws"
    custom_dir.mkdir()
    cfg_file.write_text(
        json.dumps(
            {
                "default_cwd": str(custom_dir),
                "allowed_cwds": {str(custom_dir): "Custom Workspace"},
                "allowed_autonomous_cwds": [str(custom_dir)],
                "profiles": {"agy": {"bin": "/opt/bin/agy-custom"}},
            }
        ),
        encoding="utf-8",
    )
    pty_mod = _load_module("portable_pty_bridge", ROOT_DIR / "tools" / "bridges" / "sf-pty-bridge.py")
    pty_mod.reload_runtime_settings(cfg_file)
    assert str(custom_dir) in pty_mod.ALLOWED_CWDS
    assert str(custom_dir) in pty_mod.ALLOWED_AUTONOMOUS_CWDS
    assert pty_mod._build_profile_argv("agy", True, "ola")[0] == "/opt/bin/agy-custom"
    # Sessão autônoma sem pasta usa a autorizada, nunca a pasta padrão de produção
    prod_dir = "/var/www/app.example.com"
    assert pty_mod._resolve_safe_cwd("", prod_dir, dev_only=True) == str(custom_dir)
    pty_mod.ALLOWED_AUTONOMOUS_CWDS = frozenset()
    assert pty_mod._resolve_safe_cwd("", prod_dir, dev_only=True) == str(Path.home())

    # 3. Testar tools/bridges/sf-mcp.py config JSON
    cred_file = tmp_path / "mcp-creds.json"
    cred_file.write_text(
        json.dumps({"mcp_url": "https://example.test/api/v1/mcp", "api_key": "sf_test_key", "workspace_id": "ws-1"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("SOFTFORGE_MCP_CREDENTIALS", str(cred_file))
    monkeypatch.delenv("SOFTFORGE_MCP_URL", raising=False)
    monkeypatch.delenv("SOFTFORGE_API_KEY", raising=False)
    monkeypatch.delenv("SOFTFORGE_WORKSPACE_ID", raising=False)
    mcp_mod = _load_module("portable_mcp_bridge", ROOT_DIR / "tools" / "bridges" / "sf-mcp.py")
    url, key, ws = mcp_mod.load_config()
    assert url == "https://example.test/api/v1/mcp"
    assert key == "sf_test_key"
    assert ws == "ws-1"


def test_pty_bridge_conversation_id_resume_argv_and_readonly_watchers(tmp_path: Path) -> None:
    """Valida retomada de conversa nos 5 CLIs, sanitização de IDs e watchers somente-leitura."""
    import os
    import sqlite3
    import time

    pty_mod = _load_module("resume_pty_bridge", ROOT_DIR / "tools" / "bridges" / "sf-pty-bridge.py")

    # 1. Sanitização estrita de conversation_id (rejeita flags e metacaracteres com ValueError)
    import pytest

    assert pty_mod.validate_conversation_id("conv_abc-123:xyz.1") == "conv_abc-123:xyz.1"
    for empty in (None, "", "   "):
        assert pty_mod.validate_conversation_id(empty) is None
    for invalid in ("--flag", "-r", "abc; rm -rf /", "abc def", "a/b"):
        with pytest.raises(ValueError):
            pty_mod.validate_conversation_id(invalid)

    # 2. _build_profile_argv para os 5 CLIs com retomada e Claude --session-id
    cid = "11111111-2222-3333-4444-555555555555"
    agy_argv = pty_mod._build_profile_argv("agy", True, "Continuar", resume_conversation_id=cid)
    assert "-r" in agy_argv and cid in agy_argv
    assert "-i" in agy_argv and "Continuar" in agy_argv

    claude_new = pty_mod._build_profile_argv("claude", True, "Iniciar", new_session_id=cid)
    assert "--session-id" in claude_new and cid in claude_new
    assert "--resume" not in claude_new

    claude_res = pty_mod._build_profile_argv("claude", True, "Retomar", resume_conversation_id=cid)
    assert "--resume" in claude_res and cid in claude_res
    assert "--session-id" not in claude_res

    codex_res = pty_mod._build_profile_argv("codex", True, "Retomar", resume_conversation_id=cid)
    assert "resume" in codex_res and cid in codex_res

    opencode_res = pty_mod._build_profile_argv("opencode", True, "Retomar", resume_conversation_id=cid)
    assert "-s" in opencode_res and cid in opencode_res
    assert "--prompt" in opencode_res

    hermes_res = pty_mod._build_profile_argv("hermes", True, "Retomar", resume_conversation_id=cid)
    assert hermes_res[:3] == [pty_mod.PROFILES["hermes"]["bin"], "chat", "--tui"]
    assert "-r" in hermes_res and cid in hermes_res
    assert "-q" in hermes_res and "Retomar" in hermes_res

    # ID malicioso deve falhar fail-closed no _build_profile_argv
    with pytest.raises(ValueError):
        pty_mod._build_profile_argv("agy", True, None, resume_conversation_id="--inject")

    # 3. Watchers somente-leitura para Agy, Codex, OpenCode e Hermes
    started = time.time() - 5.0
    cwd = str(tmp_path / "repo")

    brain_dir = tmp_path / "agy_brain"
    old_brain = brain_dir / "old-brain"
    old_brain.mkdir(parents=True)
    os.utime(old_brain, (started - 30, started - 30))
    before = pty_mod._snapshot_agy_brains(brain_dir)
    new_brain = brain_dir / "brain-new-9999"
    new_brain.mkdir()
    os.utime(new_brain, (started + 2, started + 2))
    assert pty_mod._detect_agy_conversation_id(brain_dir, before, started) == "brain-new-9999"

    codex_dir = tmp_path / "codex"
    codex_dir.mkdir()
    codex_db = codex_dir / "state_1.sqlite"
    with sqlite3.connect(codex_db) as con:
        con.execute("CREATE TABLE threads (id TEXT, cwd TEXT, created_at_ms INTEGER)")
        con.execute("INSERT INTO threads VALUES (?, ?, ?)", ("codex-thr-1", cwd, int((started + 3) * 1000)))
    assert pty_mod._detect_codex_conversation_id(codex_dir, cwd, started) == "codex-thr-1"

    opencode_db = tmp_path / "opencode.db"
    with sqlite3.connect(opencode_db) as con:
        con.execute("CREATE TABLE session_v2 (id TEXT, directory TEXT, path TEXT, time_created INTEGER)")
        con.execute("INSERT INTO session_v2 VALUES (?, ?, ?, ?)", ("ses_oc_777", cwd, cwd, int((started + 4) * 1000)))
    assert pty_mod._detect_opencode_conversation_id(opencode_db, cwd, started) == "ses_oc_777"

    hermes_db = tmp_path / "hermes_state.db"
    with sqlite3.connect(hermes_db) as con:
        con.execute("CREATE TABLE sessions (id TEXT, cwd TEXT, started_at TEXT)")
        con.execute("INSERT INTO sessions VALUES (?, ?, ?)", ("hermes_sess_888", cwd, str(started + 4)))
    assert pty_mod._detect_hermes_conversation_id(hermes_db, cwd, started) == "hermes_sess_888"


def test_satellite_manifest_repo_resolution_gate_and_commit_hook(tmp_path: Path, monkeypatch) -> None:
    """Valida manifesto satellites.json, resolução de repo em dev_tasks, Camada 2 e Camada 3 para satélites."""
    sat_dev = tmp_path / "dev-sat.example.com"
    sat_prod = tmp_path / "sat.example.com"
    (sat_dev / ".git").mkdir(parents=True)
    (sat_prod / ".git").mkdir(parents=True)

    manifest = tmp_path / "satellites.json"
    manifest.write_text(
        json.dumps(
            {
                "satellites": [
                    {
                        "slug": "sat",
                        "domain": "sat.example.com",
                        "dev_path": str(sat_dev),
                        "prod_path": str(sat_prod),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    sats = dev_tasks.load_satellites(manifest)
    assert len(sats) == 1
    assert sats[0]["domain"] == "sat.example.com"

    # 1. Tarefa exclusiva do satélite resolve para sat_dev
    sat_task = {
        "domain_target": "sat.example.com",
        "target_files": [str(sat_dev / "src" / "App.tsx")],
    }
    assert dev_tasks._resolve_task_repo_dir(sat_task, manifest) == sat_dev

    # 2. Tarefa híbrida (dev-sf + satélite) resolve para root_dir (dev-sf)
    hybrid_task = {
        "domain_target": "sat.example.com",
        "target_files": ["apps/api/src/slices/carroz/router.py", str(sat_dev / "src" / "App.tsx")],
    }
    assert dev_tasks._resolve_task_repo_dir(hybrid_task, manifest) == dev_tasks.root_dir

    # 3. Tarefa sem target_files com domain_target do satélite resolve para sat_dev
    domain_only_task = {"domain_target": "sat.example.com", "target_files": []}
    assert dev_tasks._resolve_task_repo_dir(domain_only_task, manifest) == sat_dev

    # 4. Camada 2 (safety-gate.py) protege sat_prod e exige claim para sat_dev
    gate_script = Path("/home/mol/Dev/CoreDebian/scripts/agents/safety-gate.py")
    if gate_script.is_file():
        import os

        empty_markers = tmp_path / "empty_markers"
        empty_markers.mkdir()
        active_markers = tmp_path / "active_markers"
        active_markers.mkdir()
        (active_markers / "K7M-9P2.json").write_text(json.dumps({"code": "K7M-9P2"}), encoding="utf-8")

        def run_sat_gate(target_path: Path, markers_dir: Path) -> dict:
            env = os.environ.copy()
            env["SOFTFORGE_ACTIVE_TASKS_DIR"] = str(markers_dir)
            env["SAFETY_GATE_SATELLITES_FILE"] = str(manifest)
            res = subprocess.run(
                ["python3", str(gate_script)],
                input=json.dumps({"toolCall": {"name": "edit_file", "args": {"Path": str(target_path)}}}),
                capture_output=True,
                text=True,
                env=env,
            )
            assert res.returncode == 0
            return json.loads(res.stdout)

        assert run_sat_gate(sat_dev / "src" / "App.tsx", empty_markers)["decision"] == "deny"
        assert run_sat_gate(sat_dev / "src" / "App.tsx", active_markers)["decision"] == "allow"
        assert run_sat_gate(sat_prod / "src" / "App.tsx", active_markers)["decision"] == "deny"

    # 5. Camada 3 (commit-msg) faz fallback para SOFTFORGE_DEV_ROOT/tools/scripts/dev_tasks.py em satélites
    commit_msg_path = ROOT_DIR / "tools" / "git-hooks" / "commit-msg"
    hook_mod = _load_module("commit_msg_hook_sat", commit_msg_path)
    seen_cmds: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        seen_cmds.append(cmd)

        class _Res:
            returncode = 0
            stdout = json.dumps({"status": "in_progress"})

        return _Res()

    monkeypatch.setenv("SOFTFORGE_DEV_ROOT", str(ROOT_DIR))
    monkeypatch.setattr(hook_mod.subprocess, "run", fake_run)
    assert hook_mod._is_in_progress_via_controller(sat_dev, "K7M-9P2") is True
    assert seen_cmds and str(ROOT_DIR / "tools" / "scripts" / "dev_tasks.py") in seen_cmds[0]


def test_verify_smart_scope_and_head_receipt_governance(tmp_path: Path, monkeypatch) -> None:
    """Valida escopo `--mode smart` no verify.py e recibo por commit HEAD limpo no submit."""
    import shutil
    import time

    verify_mod = _load_module("verify_governance_mod", ROOT_DIR / "tools" / "scripts" / "verify.py")

    # 1. Regras conservadoras de compute_smart_scope
    assert verify_mod.compute_smart_scope([])["mode"] == "full"

    tools_only = verify_mod.compute_smart_scope(["tools/scripts/verify.py", "scripts/sf-atualiza-prod.sh"])
    assert tools_only["mode"] == "smart"
    assert tools_only["run_tooling"] is True
    assert tools_only["run_backend_full"] is False
    assert tools_only["run_frontend_full"] is False

    one_slice = verify_mod.compute_smart_scope(["apps/api/src/slices/carroz/service.py"])
    assert one_slice["mode"] == "smart"
    assert one_slice["backend_slices"] == ["src/slices/carroz"]
    assert one_slice["run_openapi"] is True
    assert one_slice["run_migrations"] is True
    assert one_slice["run_frontend_full"] is False

    core_api = verify_mod.compute_smart_scope(["apps/api/src/core/security.py"])
    assert core_api["run_backend_full"] is True

    one_feat = verify_mod.compute_smart_scope(["apps/web/src/features/dev_tasks/DevTasksView.tsx"])
    assert one_feat["mode"] == "smart"
    assert one_feat["frontend_targets"] == ["src/features/dev_tasks"]
    assert one_feat["run_backend_full"] is False

    shared_ui = verify_mod.compute_smart_scope(["apps/web/src/components/ui/button.tsx"])
    assert shared_ui["run_frontend_full"] is True

    # 2. Divisão segura de segmentos && em dev_tasks
    assert dev_tasks._split_and_segments("bash -n a.sh && python3 tools/scripts/verify.py") == [
        "bash -n a.sh",
        "python3 tools/scripts/verify.py",
    ]
    assert dev_tasks._split_and_segments("a.sh || b.sh") is None
    assert dev_tasks._split_and_segments("echo ok; python3 tools/scripts/verify.py") is None

    # 3. Recibo por HEAD (via monkeypatch portável para funcionar também no container slim sem git)
    repo = tmp_path / "repo"
    repo.mkdir()
    receipts_dir = tmp_path / "receipts"
    monkeypatch.setenv("SOFTFORGE_VERIFY_RECEIPTS_DIR", str(receipts_dir))

    git_state = {"clean": True, "commit": "1111111111111111111111111111111111111111", "tree": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
    monkeypatch.setattr(
        verify_mod,
        "get_git_clean_state",
        lambda _repo: (git_state["clean"], git_state["commit"], git_state["tree"]),
    )

    def fake_git_run(cmd, **_kwargs):
        class _Res:
            def __init__(self, rc: int, stdout: str):
                self.returncode = rc
                self.stdout = stdout

        if cmd[:3] == ["git", "-C", str(repo)]:
            sub = cmd[3:]
            if sub == ["status", "--porcelain"]:
                return _Res(0, "" if git_state["clean"] else " M README.md\n")
            if sub == ["rev-parse", "HEAD"]:
                return _Res(0, git_state["commit"] + "\n")
            if sub == ["rev-parse", "HEAD^{tree}"]:
                return _Res(0, git_state["tree"] + "\n")
        return _Res(1, "")

    monkeypatch.setattr(dev_tasks.subprocess, "run", fake_git_run)

    # Recibo smart NÃO satisfaz --mode full
    assert verify_mod.write_verify_receipt(repo, mode="smart", test_db="sqlite", duration_s=5.0) is not None
    assert dev_tasks.check_verify_receipt_for_segment(repo, "python3 tools/scripts/verify.py") is None
    assert dev_tasks.check_verify_receipt_for_segment(repo, "python3 tools/scripts/verify.py --mode smart") is not None

    # Recibo full em sqlite satisfaz default/auto, mas NÃO satisfaz --test-db postgres
    receipt_path = verify_mod.write_verify_receipt(repo, mode="full", test_db="sqlite", duration_s=12.3)
    assert receipt_path is not None and receipt_path.is_file()
    matched = dev_tasks.check_verify_receipt_for_segment(repo, "python3 tools/scripts/verify.py")
    assert matched is not None and matched["mode"] == "full"
    assert dev_tasks.check_verify_receipt_for_segment(repo, "python3 tools/scripts/verify.py --test-db postgres") is None

    # Working tree sujo invalida recibo e impede nova gravação
    git_state["clean"] = False
    assert dev_tasks.check_verify_receipt_for_segment(repo, "python3 tools/scripts/verify.py") is None
    assert verify_mod.write_verify_receipt(repo, mode="full", test_db="sqlite", duration_s=1.0) is None

    # Novo commit sem recibo próprio invalida recibo do commit anterior
    git_state["clean"] = True
    git_state["commit"] = "2222222222222222222222222222222222222222"
    git_state["tree"] = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    assert dev_tasks.check_verify_receipt_for_segment(repo, "python3 tools/scripts/verify.py") is None

    # TTL expirado invalida recibo
    verify_mod.write_verify_receipt(repo, mode="full", test_db="postgres", duration_s=20.0)
    assert dev_tasks.check_verify_receipt_for_segment(
        repo, "python3 tools/scripts/verify.py --test-db postgres", max_age_seconds=60
    ) is not None
    now_base = time.time()
    monkeypatch.setattr(dev_tasks.time, "time", lambda: now_base + 7200)
    assert dev_tasks.check_verify_receipt_for_segment(
        repo, "python3 tools/scripts/verify.py --test-db postgres", max_age_seconds=3600
    ) is None

    # Validação end-to-end real com git binário quando disponível (host agy1)
    if shutil.which("git"):
        monkeypatch.undo()
        monkeypatch.setenv("SOFTFORGE_VERIFY_RECEIPTS_DIR", str(tmp_path / "receipts_real"))
        real_repo = tmp_path / "real_repo"
        real_repo.mkdir()
        subprocess.run(["git", "-C", str(real_repo), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(real_repo), "config", "user.email", "test@sf.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(real_repo), "config", "user.name", "Test"], check=True, capture_output=True)
        (real_repo / "README.md").write_text("v1\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(real_repo), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(real_repo), "commit", "-m", "init"], check=True, capture_output=True)
        assert verify_mod.write_verify_receipt(real_repo, mode="full", test_db="sqlite", duration_s=9.1) is not None
        assert dev_tasks.check_verify_receipt_for_segment(real_repo, "python3 tools/scripts/verify.py") is not None


def test_sf_atualiza_prod_runtime_diff_and_excludes(tmp_path: Path, monkeypatch) -> None:
    """Valida --exclude=node_modules/, --force-rebuild e detecção runtime vs governança em sf-atualiza-prod.sh."""
    import os
    import shutil

    script_path = ROOT_DIR / "scripts" / "sf-atualiza-prod.sh"
    script_text = script_path.read_text(encoding="utf-8")
    assert '"--exclude=node_modules/"' in script_text
    assert "--force-rebuild" in script_text
    assert "sf_diff_touches_runtime" in script_text

    fn_lines: list[str] = []
    capturing = False
    for line in script_text.splitlines():
        if line.startswith("sf_diff_touches_runtime() {"):
            capturing = True
        if capturing:
            fn_lines.append(line)
            if line == "}":
                break
    assert fn_lines, "Função sf_diff_touches_runtime não encontrada"

    harness = tmp_path / "check_runtime_diff.sh"
    harness.write_text(
        "\n".join(["#!/usr/bin/env bash", "set -euo pipefail", *fn_lines, 'sf_diff_touches_runtime "$@"']),
        encoding="utf-8",
    )

    # 1. Teste determinístico via rsync stub (funciona no container slim e no host)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_rsync = bin_dir / "rsync"
    fake_rsync.write_text(
        "#!/usr/bin/env bash\nprintf '%s\\n' \"${FAKE_RSYNC_OUT:-}\"\n",
        encoding="utf-8",
    )
    fake_rsync.chmod(0o755)

    env_stub = os.environ.copy()
    env_stub["PATH"] = f"{bin_dir}:{env_stub.get('PATH', '')}"

    env_stub["FAKE_RSYNC_OUT"] = ".d..t...... apps/\n>f+++++++++ scripts/helper.sh\n>f..t...... tools/scripts/verify.py\n"
    res_stub_non_runtime = subprocess.run(
        ["bash", str(harness), str(tmp_path), str(tmp_path)],
        capture_output=True,
        text=True,
        env=env_stub,
    )
    assert res_stub_non_runtime.returncode == 1

    env_stub["FAKE_RSYNC_OUT"] = ".d..t...... apps/\n>f+++++++++ apps/api/src/main.py\n"
    res_stub_runtime = subprocess.run(
        ["bash", str(harness), str(tmp_path), str(tmp_path)],
        capture_output=True,
        text=True,
        env=env_stub,
    )
    assert res_stub_runtime.returncode == 0

    # 2. Teste real com rsync quando disponível no host
    if shutil.which("rsync"):
        src = tmp_path / "dev"
        dst = tmp_path / "prod"
        (src / "scripts").mkdir(parents=True)
        (dst / "scripts").mkdir(parents=True)
        (src / "scripts" / "helper.sh").write_text("echo v2\n", encoding="utf-8")
        (dst / "scripts" / "helper.sh").write_text("echo v1\n", encoding="utf-8")
        (src / "apps" / "web" / "node_modules" / "pkg").mkdir(parents=True)
        (src / "apps" / "web" / "node_modules" / "pkg" / "index.js").write_text("1", encoding="utf-8")

        res_scripts = subprocess.run(
            ["bash", str(harness), str(src), str(dst), "--exclude=node_modules/"],
            capture_output=True,
            text=True,
        )
        assert res_scripts.returncode == 1

        (src / "apps" / "api" / "src").mkdir(parents=True)
        (src / "apps" / "api" / "src" / "main.py").write_text("# runtime\n", encoding="utf-8")
        res_runtime = subprocess.run(
            ["bash", str(harness), str(src), str(dst), "--exclude=node_modules/"],
            capture_output=True,
            text=True,
        )
        assert res_runtime.returncode == 0


def test_sf_atualiza_prod_core_root_tag_versioning(tmp_path: Path) -> None:
    """Valida resolve_core_root_tag e compute_core_internal_version em scripts/sf-atualiza-prod.sh."""
    import os
    import shutil

    script_text = (ROOT_DIR / "scripts" / "sf-atualiza-prod.sh").read_text(encoding="utf-8")

    def _extract_fn(name: str) -> str:
        lines: list[str] = []
        capturing = False
        for line in script_text.splitlines():
            if line.startswith(f"{name}() {{"):
                capturing = True
            if capturing:
                lines.append(line)
                if line == "}":
                    break
        assert lines, f"Função {name} não encontrada"
        return "\n".join(lines)

    harness = tmp_path / "check_root_tag_versioning.sh"
    harness.write_text(
        "\n".join(
            [
                "#!/usr/bin/env bash",
                "set -euo pipefail",
                _extract_fn("resolve_core_root_tag"),
                _extract_fn("resolve_root_tag_for_repo"),
                _extract_fn("read_prod_app_version_with_fallback"),
                _extract_fn("compute_core_internal_version"),
                'cmd="$1"; shift; "$cmd" "$@"',
            ]
        ),
        encoding="utf-8",
    )

    def _run_fn(*args: str, env: dict[str, str] | None = None) -> str:
        res = subprocess.run(["bash", str(harness), *args], capture_output=True, text=True, check=True, env=env)
        return res.stdout.strip()

    assert _run_fn("compute_core_internal_version", "v2.0", "2.0.21") == "v2.0.22"
    assert _run_fn("compute_core_internal_version", "v2.0", "2.0.1") == "v2.0.2"
    assert _run_fn("compute_core_internal_version", "v2.1", "2.0.22") == "v2.1.1"
    assert _run_fn("compute_core_internal_version", "v2.1", "v2.1.1") == "v2.1.2"

    # Prioridade de read_prod_app_version_with_fallback: .env.prod > tag local pré-prune > root.0
    env_file = tmp_path / ".env.prod"
    fake_prod = tmp_path / "prod_no_git"
    fake_prod.mkdir()
    assert _run_fn("read_prod_app_version_with_fallback", str(env_file), str(fake_prod), "v1.0") == "1.0.0"
    env_file.write_text("APP_VERSION=1.0.53\n", encoding="utf-8")
    assert _run_fn("read_prod_app_version_with_fallback", str(env_file), str(fake_prod), "v1.0") == "1.0.53"

    # 1. Teste determinístico via stub git (funciona no container slim e no host)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_git = bin_dir / "git"
    fake_git.write_text(
        "#!/usr/bin/env bash\nprintf 'v1.1\\nv2.0\\nv2.0.99\\n'\n",
        encoding="utf-8",
    )
    fake_git.chmod(0o755)
    env_stub = os.environ.copy()
    env_stub["PATH"] = f"{bin_dir}:{env_stub.get('PATH', '')}"
    assert _run_fn("resolve_core_root_tag", str(tmp_path), env=env_stub) == "v2.0"
    assert _run_fn("resolve_root_tag_for_repo", str(tmp_path), "v", env=env_stub) == "v2.0"
    fake_prod_git = tmp_path / "prod_com_git"
    (fake_prod_git / ".git").mkdir(parents=True)
    sem_env = str(tmp_path / "ausente.env")
    assert _run_fn("read_prod_app_version_with_fallback", sem_env, str(fake_prod_git), "v2.0", env=env_stub) == "2.0.99"

    # 2. Teste real com git quando disponível no host
    if shutil.which("git"):
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@sf.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)
        (repo / "README.md").write_text("sf\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "tag", "-a", "v1.1", "-m", "v1.1"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "tag", "-a", "v2.0", "-m", "v2.0"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "tag", "-a", "v2.0.99", "-m", "patch"], check=True, capture_output=True)
        assert _run_fn("resolve_core_root_tag", str(repo)) == "v2.0"






def test_sf_atualiza_prod_publica_da_master_sem_pasta_de_desenvolvimento(tmp_path: Path) -> None:
    """A origem é a master do GitHub: funciona sem pasta dev, descarta sobras e para se a busca falhar."""
    import os
    import shutil

    import pytest

    if not shutil.which("git"):
        pytest.skip("git indisponível")

    www, release, remotos = tmp_path / "www", tmp_path / "release", tmp_path / "remotos"
    env = os.environ | {
        "HOME": str(tmp_path),
        "SOFTFORGE_WWW_ROOT": str(www),
        "SOFTFORGE_RELEASE_ROOT": str(release),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        **{f"GIT_{quem}_{dado}": "teste@sf.local" for quem in ("AUTHOR", "COMMITTER") for dado in ("NAME", "EMAIL")},
    }
    env.pop("SATELLITES_MANIFEST", None)
    env.pop("SF_RELEASE_REEXEC", None)

    def git(repo: Path, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    def commit(repo: Path, arquivo: str, texto: str, mensagem: str) -> str:
        (repo / arquivo).parent.mkdir(parents=True, exist_ok=True)
        (repo / arquivo).write_text(texto, encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", mensagem)
        git(repo, "push", "-q", "origin", "HEAD:refs/heads/master")
        return git(repo, "rev-parse", "HEAD")

    script = (ROOT_DIR / "scripts" / "sf-atualiza-prod.sh").read_text(encoding="utf-8")
    satelite = "loja.exemplo.test"
    manifesto = json.dumps(
        {
            "satellites": [
                {
                    "slug": "loja",
                    "domain": satelite,
                    "prod_path": str(www / satelite),
                    "verify_cmd": "true",
                    "health_url": f"https://{satelite}/",
                }
            ]
        }
    )
    trabalho: dict[str, Path] = {}
    for dominio in ("sf.redepronta.com", satelite):
        remoto, clone = remotos / f"{dominio}.git", tmp_path / "trabalho" / dominio
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "master", str(remoto)], check=True, capture_output=True, env=env
        )
        subprocess.run(["git", "clone", "-q", str(remoto), str(clone)], check=True, capture_output=True, env=env)
        if dominio != satelite:
            (clone / "scripts").mkdir()
            (clone / "scripts" / "sf-atualiza-prod.sh").write_text(script, encoding="utf-8")
            (clone / "deploy").mkdir()
            (clone / "deploy" / "satellites.json").write_text(manifesto, encoding="utf-8")
        commit(clone, "AGENTS.md", "regras\n", "inicio")
        git(clone, "tag", "v2.0")
        git(clone, "push", "-q", "origin", "v2.0")
        subprocess.run(["git", "clone", "-q", str(remoto), str(www / dominio)], check=True, capture_output=True, env=env)
        (www / dominio / ".git" / "info" / "exclude").write_text(".env.prod\n", encoding="utf-8")
        (www / dominio / ".env.prod").write_text("APP_VERSION=2.0.5\n", encoding="utf-8")
        trabalho[dominio] = clone

    def simular() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(www / "sf.redepronta.com" / "scripts" / "sf-atualiza-prod.sh"), "--dry-run"],
            capture_output=True,
            text=True,
            env=env,
        )

    prod_antes = git(www / "sf.redepronta.com", "rev-parse", "HEAD")
    novo_core = commit(trabalho["sf.redepronta.com"], "apps/api/main.py", "v2\n", "muda a api")
    novo_sat = commit(trabalho[satelite], "src/app.ts", "v2\n", "muda a loja")

    res = simular()
    assert res.returncode == 0, res.stdout + res.stderr
    assert "muda a api" in res.stdout and "muda a loja" in res.stdout
    assert git(release / "sf.redepronta.com", "rev-parse", "HEAD") == novo_core
    assert git(release / satelite, "rev-parse", "HEAD") == novo_sat
    assert git(www / "sf.redepronta.com", "rev-parse", "HEAD") == prod_antes

    # Commit e arquivo que ficaram só na cópia não são publicados.
    (release / satelite / "sobra.txt").write_text("x", encoding="utf-8")
    (release / satelite / "src" / "app.ts").write_text("local\n", encoding="utf-8")
    git(release / satelite, "commit", "-qam", "commit so local")
    res = simular()
    assert res.returncode == 0, res.stdout + res.stderr
    assert git(release / satelite, "rev-parse", "HEAD") == novo_sat
    assert not (release / satelite / "sobra.txt").exists()

    # A versão do script que está na master assume a publicação.
    novo_script = script.replace("set -euo pipefail\n", "set -euo pipefail\necho SCRIPT-DA-MASTER\n", 1)
    commit(trabalho["sf.redepronta.com"], "scripts/sf-atualiza-prod.sh", novo_script, "novo script")
    res = simular()
    assert res.returncode == 0, res.stdout + res.stderr
    assert res.stdout.count("SCRIPT-DA-MASTER") == 1

    # Sem acesso ao GitHub, para em vez de publicar código velho.
    (remotos / f"{satelite}.git").rename(remotos / "fora-do-ar.git")
    res = simular()
    assert res.returncode != 0
    assert "Nada foi publicado" in res.stderr
