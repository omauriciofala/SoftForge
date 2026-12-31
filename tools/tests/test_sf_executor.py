"""Testes do rascunho do executor remoto (tools/bridges/sf-executor.py), sem rede e sem agente real."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

_PATH = Path(__file__).resolve().parent.parent / "bridges" / "sf-executor.py"
_spec = importlib.util.spec_from_file_location("sf_executor", _PATH)
assert _spec and _spec.loader
sf = importlib.util.module_from_spec(_spec)
sys.modules["sf_executor"] = sf
_spec.loader.exec_module(sf)

RUN = "0123456789abcdef"


class FakeClient:
    def __init__(self, actions: list[str] | None = None, task: dict[str, Any] | None = None) -> None:
        self.actions = actions or []
        self.task = task
        self.finished: list[str] = []
        self.fail_finish = False

    def call(self, tool: str, **arguments: str) -> dict[str, Any]:
        if tool == "claim_next_remote_task":
            task, self.task = self.task, None
            return {"task": task}
        if tool == "heartbeat_remote_task":
            action = self.actions.pop(0) if self.actions else "continue"
            if action == "sem rede":
                raise OSError("sem rede")
            return {"action": action}
        if self.fail_finish:
            raise OSError("sem rede")
        self.finished.append(arguments["reason"])
        return {"status": "blocked"}


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True, capture_output=True
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git indisponível neste ambiente")
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-b", "master")
    _git(origin, "commit", "--allow-empty", "-m", "inicio")
    _git(tmp_path, "clone", str(origin), "clone")
    return tmp_path / "clone"


def _executor(tmp_path: Path, repo: Path, client: FakeClient, script: str, **kwargs: Any) -> Any:
    config = sf.Config(
        url="https://exemplo.com",
        api_key="x",
        host="exec-1",
        work_dir=tmp_path / "work",
        projects={"app": sf.Project(repo, "master")},
        command=["sh", "-c", script, "{code}", "{prompt}"],
        poll_seconds=0.05,
    )
    return sf.Executor(config, client, **kwargs)


def _task(**extra: Any) -> dict[str, Any]:
    return {
        "run_id": RUN,
        "code": "ABC-234",
        "title": "T",
        "project_slug": "app",
        "prompt": "faça {code}; $(touch invadido)",
        "timeout_minutes": 5,
        **extra,
    }


def test_runs_in_own_worktree_and_reports_end(tmp_path: Path, repo: Path) -> None:
    client = FakeClient(task=_task())
    executor = _executor(tmp_path, repo, client, 'pwd; echo "$1"; echo "chave=$SEGREDO"')
    os.environ["SEGREDO"] = "nao-pode-vazar"
    try:
        assert executor.run_once() is True
    finally:
        del os.environ["SEGREDO"]
    log = (tmp_path / "work" / "abc-234-01234567.log").read_text()
    assert "work/abc-234-01234567" in log
    # O texto da tarefa chega inteiro como argumento e nunca é executado nem reinterpretado.
    assert "faça {code}; $(touch invadido)" in log
    assert "nao-pode-vazar" not in log
    assert client.finished == ["A sessão terminou sem entregar a tarefa (código 0)."]
    assert not (tmp_path / "work" / "abc-234-01234567").exists()
    assert not executor.state_file.exists()
    assert executor.run_once() is False


def test_unsaved_work_is_kept(tmp_path: Path, repo: Path) -> None:
    executor = _executor(tmp_path, repo, FakeClient(task=_task()), "echo x > novo.txt")
    executor.run_once()
    assert (tmp_path / "work" / "abc-234-01234567" / "novo.txt").exists()


@pytest.mark.parametrize(
    ("action", "reason"),
    [("cancel", "Execução cancelada."), ("lost", "Esta execução deixou de valer no SoftForge.")],
)
def test_server_order_ends_session_and_children(tmp_path: Path, repo: Path, action: str, reason: str) -> None:
    client = FakeClient(actions=["continue", action], task=_task())
    pid_file = tmp_path / "filho.pid"
    executor = _executor(tmp_path, repo, client, f"sleep 60 & echo $! > {pid_file}; wait")
    started = time.monotonic()
    executor.run_once()
    assert time.monotonic() - started < 20
    assert client.finished == [reason]
    child = int(pid_file.read_text())
    for _ in range(50):
        stat_file = Path(f"/proc/{child}/stat")
        if not stat_file.exists() or stat_file.read_text().split()[2] == "Z":
            break
        time.sleep(0.05)
    else:
        pytest.fail("o processo filho continuou vivo")


def test_time_limit_and_lost_contact(tmp_path: Path, repo: Path) -> None:
    ticks = iter([0.0, 301.0])
    client = FakeClient(task=_task())
    _executor(tmp_path, repo, client, "sleep 60", clock=lambda: next(ticks)).run_once()
    assert client.finished == ["A execução passou do tempo máximo de 5 minutos sem entrega."]

    ticks = iter([0.0, 10.0, 301.0])
    client = FakeClient(actions=["sem rede", "sem rede"], task=_task(run_id="f" * 16, timeout_minutes=60))
    _executor(tmp_path, repo, client, "sleep 60", clock=lambda: next(ticks)).run_once()
    assert client.finished == ["O servidor de execução perdeu o contato com o SoftForge."]


def test_restart_reports_and_never_resumes(tmp_path: Path, repo: Path) -> None:
    client = FakeClient()
    executor = _executor(tmp_path, repo, client, "true")
    executor._save_state(RUN)
    client.fail_finish = True
    with pytest.raises(OSError):
        executor.report_interrupted()
    assert executor.state_file.exists()
    client.fail_finish = False
    executor.report_interrupted()
    assert client.finished == ["O servidor de execução reiniciou durante a tarefa."]
    assert not executor.state_file.exists()


def test_unknown_project_is_refused(tmp_path: Path, repo: Path) -> None:
    client = FakeClient(task=_task(project_slug="outro"))
    _executor(tmp_path, repo, client, "true").run_once()
    assert "não está configurado" in client.finished[0]


def test_config_requires_https_and_private_key(tmp_path: Path) -> None:
    key = tmp_path / "chave"
    key.write_text("segredo\n")
    key.chmod(0o600)
    raw = {
        "url": "https://exemplo.com/api/v1/mcp",
        "api_key_file": str(key),
        "host": "Exec-1",
        "work_dir": str(tmp_path),
        "projects": {"app": {"repo": str(tmp_path)}},
        "command": ["agente", "{prompt}"],
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw))
    config = sf.Config.load(path)
    assert (config.api_key, config.host, config.projects["app"].base) == ("segredo", "exec-1", "master")

    path.write_text(json.dumps({**raw, "url": "http://exemplo.com"}))
    with pytest.raises(sf.ExecutorError):
        sf.Config.load(path)
    path.write_text(json.dumps(raw))
    key.chmod(0o644)
    with pytest.raises(sf.ExecutorError):
        sf.Config.load(path)
