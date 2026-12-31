#!/usr/bin/env python3
"""Executor remoto de DevTasks (rascunho): retira tarefas da fila do SoftForge e as roda neste host.

Só faz conexões de saída. A cada ciclo pergunta ao SoftForge, pelo MCP, se há tarefa para este
servidor; roda uma por vez, em uma cópia separada do repositório (git worktree); envia sinal de
vida; e encerra a sessão quando alguém cancela, quando o tempo acaba ou quando a tarefa é entregue.

Configuração em JSON, fora do repositório (`SOFTFORGE_EXECUTOR_CONFIG` ou
`~/.config/sf-executor/config.json`):

    {
      "url": "https://softforge.exemplo.com/api/v1/mcp",
      "api_key_file": "~/.config/sf-executor/chave",
      "host": "nome-cadastrado-no-projeto",
      "work_dir": "~/sf-executor",
      "projects": {"slug-do-projeto": {"repo": "~/Dev/projeto", "base": "master"}},
      "command": ["claude", "--remote-control", "{code}", "{prompt}"]
    }

O `command` aceita `{code}`, `{title}` e `{prompt}`. As permissões do agente vêm da configuração
dele no host: este programa não as amplia, não usa sudo e se recusa a rodar como root.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import pty
import re
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger("sf-executor")

# Igual ao prazo do servidor: depois disso a tarefa já foi bloqueada lá.
LOST_CONTACT_SECONDS = 300
# Tempo para o agente se despedir depois de entregar a tarefa.
FINISH_GRACE_SECONDS = 30
KILL_GRACE_SECONDS = 10
# O agente não herda o ambiente inteiro do serviço, só o necessário para trabalhar.
CHILD_ENV_KEYS = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "SHELL", "XDG_RUNTIME_DIR")
_SAFE_CODE = re.compile(r"^[A-Z0-9-]{1,32}$")


class ExecutorError(RuntimeError):
    """Falha esperada, com mensagem que pode aparecer na tarefa."""


@dataclass(frozen=True)
class Project:
    repo: Path
    base: str


@dataclass(frozen=True)
class Config:
    url: str
    api_key: str
    host: str
    work_dir: Path
    projects: dict[str, Project]
    command: list[str]
    poll_seconds: float = 15.0

    @classmethod
    def load(cls, path: Path) -> Config:
        raw = json.loads(path.read_text(encoding="utf-8"))
        url = str(raw["url"])
        if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise ExecutorError("A url precisa usar https.")
        key_file = Path(str(raw["api_key_file"])).expanduser()
        if stat.S_IMODE(key_file.stat().st_mode) & 0o077:
            raise ExecutorError("O arquivo da chave precisa ter permissão 0600.")
        command = [str(part) for part in raw["command"]]
        if not any("{prompt}" in part for part in command):
            raise ExecutorError("O command precisa conter {prompt}.")
        return cls(
            url=url,
            api_key=key_file.read_text(encoding="utf-8").strip(),
            host=str(raw["host"]).strip().lower(),
            work_dir=Path(str(raw["work_dir"])).expanduser(),
            projects={
                slug: Project(Path(str(item["repo"])).expanduser(), str(item.get("base") or "master"))
                for slug, item in raw["projects"].items()
            },
            command=command,
            poll_seconds=float(raw.get("poll_seconds", 15)),
        )


class Client(Protocol):
    def call(self, tool: str, **arguments: str) -> dict[str, Any]: ...


class McpClient:
    """Cliente mínimo das três ferramentas da fila remota."""

    def __init__(self, config: Config) -> None:
        self._config = config

    def call(self, tool: str, **arguments: str) -> dict[str, Any]:
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": {"host": self._config.host, **arguments}},
        }
        request = urllib.request.Request(
            self._config.url,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "X-API-Key": self._config.api_key},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.load(response)
        result = payload.get("result")
        if not isinstance(result, dict) or result.get("isError"):
            raise ExecutorError(f"O SoftForge recusou {tool}.")
        data = json.loads(result["content"][0]["text"])
        return data if isinstance(data, dict) else {}


class Executor:
    def __init__(
        self, config: Config, client: Client, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.config = config
        self.client = client
        self.clock = clock
        self.stopping = threading.Event()
        self.state_file = config.work_dir / "em-execucao.json"

    # --- ciclo principal -------------------------------------------------
    def run_forever(self) -> None:
        self.config.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        while not self.stopping.is_set():
            try:
                self.report_interrupted()
                self.run_once()
            except (ExecutorError, OSError, ValueError, KeyError) as exc:
                logger.warning("Ciclo sem sucesso, nova tentativa em instantes: %s", exc)
            self.stopping.wait(self.config.poll_seconds)

    def report_interrupted(self) -> None:
        """Depois de um reinício, avisa que a tarefa anterior parou. Ela nunca recomeça sozinha."""
        if not self.state_file.exists():
            return
        run_id = str(json.loads(self.state_file.read_text(encoding="utf-8"))["run_id"])
        self._finish(run_id, "O servidor de execução reiniciou durante a tarefa.")

    def run_once(self) -> bool:
        task = self.client.call("claim_next_remote_task").get("task")
        if not task:
            return False
        run_id = str(task["run_id"])
        self._save_state(run_id)
        logger.info("Tarefa %s retirada da fila.", task.get("code"))
        try:
            reason = self._execute(task, run_id)
        except (ExecutorError, OSError) as exc:
            reason = f"O servidor de execução não conseguiu rodar a tarefa: {exc}"
        self._finish(run_id, reason)
        return True

    def _save_state(self, run_id: str) -> None:
        self.config.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.state_file.write_text(json.dumps({"run_id": run_id}), encoding="utf-8")

    def _finish(self, run_id: str, reason: str) -> None:
        # Se o aviso falhar, o arquivo de estado fica e o próximo ciclo tenta de novo.
        self.client.call("finish_remote_task", run_id=run_id, reason=reason)
        self.state_file.unlink(missing_ok=True)

    # --- execução de uma tarefa ------------------------------------------
    def _execute(self, task: dict[str, Any], run_id: str) -> str:
        code = str(task.get("code") or "")
        project = self.config.projects.get(str(task.get("project_slug") or ""))
        if project is None:
            raise ExecutorError("o projeto não está configurado neste servidor.")
        if not _SAFE_CODE.match(code):
            raise ExecutorError("código de tarefa inválido.")

        name = f"{code.lower()}-{run_id[:8]}"
        folder = self.config.work_dir / name
        self._git(project.repo, "fetch", "origin", project.base)
        self._git(
            project.repo, "worktree", "add", "-b", f"exec/{name}", str(folder), f"origin/{project.base}"
        )
        try:
            return self._run_session(task, run_id, folder)
        finally:
            # Sem --force: o Git recusa e preserva a pasta se houver trabalho não salvo.
            with contextlib.suppress(ExecutorError):
                self._git(project.repo, "worktree", "remove", str(folder))

    @staticmethod
    def _git(repo: Path, *args: str) -> None:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=300)
        if done.returncode != 0:
            logger.warning("git %s falhou: %s", args[0], done.stderr.strip())
            raise ExecutorError(f"o comando git {args[0]} falhou.")

    def _command(self, task: dict[str, Any]) -> list[str]:
        values = {key: str(task.get(key) or "") for key in ("code", "title", "prompt")}
        # Uma passada só: o texto da tarefa nunca é reinterpretado como marcador.
        return [re.sub(r"\{(code|title|prompt)\}", lambda m: values[m[1]], part) for part in self.config.command]

    def _run_session(self, task: dict[str, Any], run_id: str, folder: Path) -> str:
        env = {key: os.environ[key] for key in CHILD_ENV_KEYS if key in os.environ}
        env["TERM"] = "xterm-256color"
        master, slave = pty.openpty()
        try:
            process = subprocess.Popen(
                self._command(task),
                cwd=folder,
                env=env,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
            )
        except OSError:
            os.close(master)
            raise
        finally:
            os.close(slave)
        log_path = folder.parent / f"{folder.name}.log"
        reader = threading.Thread(target=self._drain, args=(master, log_path), daemon=True)
        reader.start()
        try:
            return self._supervise(process, run_id, float(task.get("timeout_minutes") or 120) * 60)
        finally:
            self._terminate(process)
            reader.join(timeout=5)
            os.close(master)

    @staticmethod
    def _drain(master: int, log_path: Path) -> None:
        """Lê a saída do terminal, senão o agente trava, e a guarda só para o dono do serviço."""
        fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as log, contextlib.suppress(OSError):
            while chunk := os.read(master, 65536):
                log.write(chunk)

    def _supervise(self, process: subprocess.Popen[bytes], run_id: str, limit: float) -> str:
        started = last_contact = self.clock()
        while True:
            if self._wait(process, self.config.poll_seconds):
                return f"A sessão terminou sem entregar a tarefa (código {process.returncode})."
            if self.stopping.is_set():
                return "O servidor de execução foi desligado durante a tarefa."
            now = self.clock()
            if now - started >= limit:
                return f"A execução passou do tempo máximo de {int(limit // 60)} minutos sem entrega."
            try:
                action = self.client.call("heartbeat_remote_task", run_id=run_id).get("action")
            except (ExecutorError, OSError, ValueError, KeyError) as exc:
                logger.warning("Sinal de vida não entregue: %s", exc)
                if now - last_contact >= LOST_CONTACT_SECONDS:
                    return "O servidor de execução perdeu o contato com o SoftForge."
                continue
            last_contact = now
            if action == "finished":
                self._wait(process, FINISH_GRACE_SECONDS)
                return "Tarefa entregue."
            if action == "cancel":
                return "Execução cancelada."
            if action != "continue":
                return "Esta execução deixou de valer no SoftForge."

    @staticmethod
    def _wait(process: subprocess.Popen[bytes], seconds: float) -> bool:
        try:
            process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return False
        return True

    def _terminate(self, process: subprocess.Popen[bytes]) -> None:
        """Encerra o agente e os processos que ele abriu, que ficam todos no mesmo grupo."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, sig)
            if sig == signal.SIGTERM:
                self._wait(process, KILL_GRACE_SECONDS)
        process.wait()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.geteuid() == 0:
        logger.error("Não rode o executor como root.")
        return 2
    default = Path.home() / ".config" / "sf-executor" / "config.json"
    try:
        config = Config.load(Path(os.environ.get("SOFTFORGE_EXECUTOR_CONFIG") or default).expanduser())
    except (ExecutorError, OSError, ValueError, KeyError) as exc:
        logger.error("Configuração inválida: %s", exc)
        return 2
    executor = Executor(config, McpClient(config))
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: executor.stopping.set())
    executor.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
