"""Testes do executor remoto (tools/bridges/sf-executor.py), sem rede e sem agente real."""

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
BRANCH = "exec/abc-234-01234567"
COMMIT = "echo x > novo.txt; git add .; git commit -qm 'feat: x (ABC-234)'"
DELIVER = """echo '{"status": "entregue", "summary": "Fiz x", "verification": "testes ok"}' > ../entrega.json"""


class FakeClient:
    def __init__(self, actions: list[str] | None = None, task: dict[str, Any] | None = None) -> None:
        self.actions = actions or []
        self.task = task
        self.finished: list[str] = []
        self.submitted: list[dict[str, Any]] = []
        self.fail_finish = False

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        if tool == "claim_next_remote_task":
            task, self.task = self.task, None
            return {"task": task}
        if tool == "heartbeat_remote_task":
            action = self.actions.pop(0) if self.actions else "continue"
            if action == "sem rede":
                raise OSError("sem rede")
            return {"action": action}
        if tool == "submit_dev_task":
            self.submitted.append(arguments)
            return {}
        if self.fail_finish:
            raise OSError("sem rede")
        self.finished.append(arguments["reason"])
        return {"status": "blocked"}


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git indisponível neste ambiente")
    path = tmp_path / "origin"
    path.mkdir()
    _git(path, "init", "-b", "master")
    _git(path, "commit", "--allow-empty", "-m", "inicio")
    return path


def _no_sandbox(unit: str, folder: Path, read_only: dict[str, str], seconds: int, command: list[str]) -> list[str]:
    """Troca a caixa por uma execução direta, para o fluxo ser testado em qualquer máquina."""
    inside = [part.replace("/trabalho", str(folder)) for part in command]
    return ["env", "-C", str(folder / "codigo"), *inside]


def _executor(tmp_path: Path, origin: Path, client: FakeClient, script: str, **kwargs: Any) -> Any:
    config = sf.Config(
        url="https://exemplo.com",
        api_key="x",
        host="exec-1",
        work_dir=tmp_path / "work",
        projects={
            "app": sf.Project(str(origin), "master", ["sh", "-c", 'echo "https://pr/1"; cat "$2" > "$0"', str(tmp_path / "pr.txt"), "{title}", "{body_file}"])
        },
        agent=["sh", "-c", script],
        poll_seconds=0.05,
    )
    return sf.Executor(config, client, **{"sandbox": _no_sandbox, **kwargs})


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


def _run(tmp_path: Path, origin: Path, script: str, **kwargs: Any) -> FakeClient:
    client = FakeClient(task=_task())
    assert _executor(tmp_path, origin, client, script, **kwargs).run_once() is True
    return client


def test_delivers_commit_pull_request_and_task(tmp_path: Path, origin: Path) -> None:
    client = _run(tmp_path, origin, f"cat > recebido.txt; {COMMIT}; {DELIVER}")
    commit = _git(origin, "rev-parse", BRANCH)
    # O texto da tarefa chega inteiro pela entrada padrão e nunca é executado.
    assert "faça {code}; $(touch invadido)" in _git(origin, "show", f"{BRANCH}:recebido.txt")
    assert client.finished == ["Tarefa entregue."]
    (sent,) = client.submitted
    assert (sent["task_id"], sent["dev_commit_sha"], sent["execute_verification"]) == ("ABC-234", commit, False)
    assert "https://pr/1" in sent["summary"]
    assert "testes ok" in (tmp_path / "pr.txt").read_text()
    assert not (tmp_path / "work" / "tarefas" / "abc-234-01234567").exists()
    assert not (tmp_path / "work" / "em-execucao.json").exists()


@pytest.mark.parametrize(
    ("script", "reason"),
    [
        ("true", "não deixou entrega.json"),
        (DELIVER, "não deixou commit novo"),
        (f"{COMMIT}; exit 7", "código 7"),
        (f"{COMMIT}; ln -s /etc/passwd ../entrega.json", "não deixou entrega.json"),
        (f"{COMMIT}; mkfifo ../entrega.json", "entrega.json é inválido"),
        (f"{COMMIT}; echo '[]' > ../entrega.json", "incompleto"),
        (f"git commit -q --allow-empty -m sem-codigo; {DELIVER}", "nenhum commit traz (ABC-234)"),
        (f"mkdir -p .github/workflows; echo x > .github/workflows/x.yml; {COMMIT}; {DELIVER}", "mexe em .github"),
        (
            f"mkdir .github; echo x > .github/x; {COMMIT}; git rm -qr .github; git commit -qm volta; {DELIVER}",
            "mexe em .github",
        ),
        ("""echo '{"status": "bloqueada", "summary": "falta acesso"}' > ../entrega.json""", "O agente parou: falta acesso"),
    ],
)
def test_bad_delivery_publishes_nothing(tmp_path: Path, origin: Path, script: str, reason: str) -> None:
    client = _run(tmp_path, origin, script)
    assert reason in client.finished[0]
    assert client.submitted == []
    assert _git(origin, "branch", "--list", "exec/*") == ""
    # A pasta fica para consulta.
    assert (tmp_path / "work" / "tarefas" / "abc-234-01234567" / "sessao.log").exists()


def test_cancel_at_the_end_publishes_nothing(tmp_path: Path, origin: Path) -> None:
    client = FakeClient(actions=["cancel"], task=_task())
    executor = _executor(tmp_path, origin, client, f"{COMMIT}; {DELIVER}")
    object.__setattr__(executor.config, "poll_seconds", 20.0)
    executor.run_once()
    assert client.finished == ["Execução cancelada."]
    assert _git(origin, "branch", "--list", "exec/*") == ""


@pytest.mark.parametrize(
    ("action", "reason"),
    [("cancel", "Execução cancelada."), ("lost", "Esta execução deixou de valer no SoftForge.")],
)
def test_server_order_ends_session(tmp_path: Path, origin: Path, action: str, reason: str) -> None:
    client = FakeClient(actions=["continue", action], task=_task())
    started = time.monotonic()
    _executor(tmp_path, origin, client, "sleep 60").run_once()
    assert time.monotonic() - started < 20
    assert client.finished == [reason]


def test_time_limit_and_lost_contact(tmp_path: Path, origin: Path) -> None:
    ticks = iter([0.0, 301.0])
    client = _run(tmp_path, origin, "sleep 60", clock=lambda: next(ticks))
    assert client.finished == ["A execução passou do tempo máximo de 5 minutos sem entrega."]

    ticks = iter([0.0, 10.0, 301.0])
    client = FakeClient(actions=["sem rede", "sem rede"], task=_task(run_id="f" * 16, timeout_minutes=60))
    _executor(tmp_path, origin, client, "sleep 60", clock=lambda: next(ticks)).run_once()
    assert client.finished == ["O servidor de execução perdeu o contato com o SoftForge."]


def test_restart_reports_and_never_resumes(tmp_path: Path, origin: Path) -> None:
    client = FakeClient()
    executor = _executor(tmp_path, origin, client, "true")
    executor._save_state(RUN)
    client.fail_finish = True
    with pytest.raises(OSError):
        executor.report_interrupted()
    assert executor.state_file.exists()
    client.fail_finish = False
    executor.report_interrupted()
    assert client.finished == ["O servidor de execução reiniciou durante a tarefa."]
    assert not executor.state_file.exists()


def test_unknown_project_is_refused(tmp_path: Path, origin: Path) -> None:
    client = FakeClient(task=_task(project_slug="outro"))
    _executor(tmp_path, origin, client, "true").run_once()
    assert "não está configurado" in client.finished[0]


def _has_user_systemd() -> bool:
    if shutil.which("systemd-run") is None:
        return False
    probe = ["systemd-run", "--user", "--quiet", "--wait", "--collect", "-p", "PrivatePIDs=yes", "true"]
    return subprocess.run(probe, capture_output=True).returncode == 0


@pytest.mark.skipif(not _has_user_systemd(), reason="exige o systemd do usuário, versão 257 ou mais nova")
def test_real_sandbox_hides_host_and_kills_children(tmp_path: Path, origin: Path) -> None:
    secret = tmp_path / "segredo.txt"
    secret.write_text("nao-pode-vazar")
    probe = f"""
    for item in {secret} {Path.home()} /run/docker.sock /run/user /var /etc/shadow; do
      [ -e "$item" ] && echo "VISIVEL $item"; done
    touch /usr/x 2>/dev/null && echo "GRAVOU /usr"
    sudo -n true 2>/dev/null && echo "SUDO"
    (echo x > /sys/fs/cgroup/user.slice/cgroup.procs) 2>/dev/null && echo "CGROUP"
    kill -0 {os.getpid()} 2>/dev/null && echo "PROCESSO"
    git config user.name; {COMMIT}; {DELIVER}; echo FIM"""
    client = FakeClient(task=_task())
    executor = _executor(tmp_path, origin, client, probe, sandbox=sf.sandbox_command)
    logs: list[str] = []
    collect = executor._collect
    executor._collect = lambda run, project, mirror, folder, *rest: (
        logs.append((folder / "sessao.log").read_text()),
        collect(run, project, mirror, folder, *rest),
    )[1]
    executor.run_once()
    assert client.finished == ["Tarefa entregue."]
    assert logs == ["sf-executor\nFIM\n"]

    client = FakeClient(actions=["continue", "cancel"], task=_task(run_id="abcdef0123456789"))
    _executor(tmp_path, origin, client, "setsid sleep 987 & sleep 987", sandbox=sf.sandbox_command).run_once()
    assert client.finished == ["Execução cancelada."]
    assert subprocess.run(["pgrep", "-f", "sleep 987"], capture_output=True).returncode == 1


def test_config_requires_https_and_private_key(tmp_path: Path) -> None:
    key = tmp_path / "chave"
    key.write_text("segredo\n")
    key.chmod(0o600)
    raw = {
        "url": "https://exemplo.com/api/v1/mcp",
        "api_key_file": str(key),
        "host": "Exec-1",
        "work_dir": str(tmp_path),
        "projects": {"app": {"origin": "https://exemplo.com/a.git", "open_pr": ["true"], "author": ["r", "r@exemplo.com"]}},
        "agent": ["agente"],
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
