#!/usr/bin/env python3
"""Executor remoto de DevTasks: retira tarefas da fila do SoftForge e as roda neste host, em uma caixa fechada.

Só faz conexões de saída. A cada ciclo pergunta ao SoftForge, pelo MCP, se há tarefa para este
servidor; roda uma por vez; envia sinal de vida; e encerra a sessão quando alguém cancela ou
quando o tempo acaba.

O agente roda em uma unidade temporária do systemd do usuário. Ele enxerga os programas do sistema,
uma cópia do repositório e nada mais: nem a pasta pessoal, nem o Docker, nem sudo, nem a chave do
SoftForge, nem a credencial do GitHub. No fim ele deixa um commit e um arquivo de entrega. Quem
confere, envia a branch, abre o pull request e entrega a tarefa é este programa, do lado de fora.

O agente tem internet e lê o próprio login do Claude: use um login só dele.

Configuração em JSON, fora do repositório (`SOFTFORGE_EXECUTOR_CONFIG` ou
`~/.config/sf-executor/config.json`):

    {
      "url": "https://softforge.exemplo.com/api/v1/mcp",
      "api_key_file": "~/.config/sf-executor/chave",
      "host": "nome-cadastrado-no-projeto",
      "work_dir": "~/sf-executor",
      "agent": ["/opt/claude", "-p", "--permission-mode", "auto"],
      "read_only": {"~/.local/bin/claude": "/opt/claude",
                    "~/.config/sf-executor/login.json": "/trabalho/casa/.claude/.credentials.json"},
      "projects": {"slug-do-projeto": {
        "origin": "https://github.com/exemplo/projeto.git", "base": "master",
        "credential_helper": "/caminho/credencial", "author": ["robo[bot]", "robo@exemplo.com"],
        "open_pr": ["/caminho/abrir-pr", "{branch}", "{title}", "{body_file}"]}}
    }

O agente recebe o roteiro pela entrada padrão. O `open_pr` imprime o endereço do pull request.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger("sf-executor")

# Igual ao prazo do servidor: depois disso a tarefa já foi bloqueada lá.
LOST_CONTACT_SECONDS = 300
KILL_GRACE_SECONDS = 15
KEEP_FOLDERS = 5
MAX_DELIVERY_BYTES = 100_000
MAX_BUNDLE_BYTES = 200_000_000
_SAFE_CODE = re.compile(r"^[A-Z0-9-]{1,32}$")
_SAFE_RUN = re.compile(r"^[0-9a-f-]{8,40}$")

SYSTEM_PATHS = (
    "/usr /bin /sbin /lib -/lib64 /etc/ssl -/etc/ca-certificates /etc/resolv.conf /etc/hosts "
    "/etc/nsswitch.conf /etc/passwd /etc/group /etc/ld.so.cache /etc/alternatives -/etc/localtime"
)
SANDBOX_PROPERTIES = (
    "NoNewPrivileges=yes",
    "PrivateUsers=yes",
    "PrivatePIDs=yes",
    "PrivateDevices=yes",
    "PrivateIPC=yes",
    "ProtectControlGroups=yes",
    "ProtectKernelTunables=yes",
    "RestrictSUIDSGID=yes",
    "TemporaryFileSystem=/ /tmp:mode=1777",
    f"BindReadOnlyPaths={SYSTEM_PATHS}",
    "WorkingDirectory=/trabalho/codigo",
    "UnsetEnvironment=SSH_AUTH_SOCK DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR GPG_AGENT_INFO",
    "MemoryMax=6G",
    "TasksMax=1024",
    "CPUQuota=400%",
    "KillMode=control-group",
    "TimeoutStopSec=10",
)

DELIVERY_RULES = """

Entrega neste servidor (vale no lugar de qualquer regra acima sobre envio, pull request e ferramentas MCP):
- Você está em uma caixa fechada, sem sudo, sem Docker, sem credencial do GitHub e sem o MCP do SoftForge. Não tente contornar.
- A pasta atual já está na branch `{branch}`. Faça nela um ou mais commits, com ({code}) na mensagem. Não faça push.
- Não altere nada em `.github/`.
- Rode o comando de verificação do plano e os testes das partes que você mudou. Não rode a suíte completa nem o `verify.py`: o GitHub roda tudo no pull request, e parte deles exige Docker.
- Conte a verdade sobre o que falhou ou não deu para rodar.
- Por último, grave `/trabalho/entrega.json` com: {{"status": "entregue", "summary": "o que mudou, em linguagem simples, sem citar branch, commit nem envio", "verification": "o que foi rodado e o resultado"}}.
- Com impedimento real, grave {{"status": "bloqueada", "summary": "o motivo"}} e pare.
"""


class ExecutorError(RuntimeError):
    """Falha esperada, com mensagem que pode aparecer na tarefa."""


@dataclass(frozen=True)
class Project:
    origin: str
    base: str
    open_pr: list[str]
    credential_helper: str = ""
    author: tuple[str, str] = ("sf-executor", "sf-executor@localhost")


@dataclass(frozen=True)
class Config:
    url: str
    api_key: str
    host: str
    work_dir: Path
    projects: dict[str, Project]
    agent: list[str]
    read_only: dict[str, str] = field(default_factory=dict)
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
        return cls(
            url=url,
            api_key=key_file.read_text(encoding="utf-8").strip(),
            host=str(raw["host"]).strip().lower(),
            work_dir=Path(str(raw["work_dir"])).expanduser(),
            projects={
                slug: Project(
                    origin=str(item["origin"]),
                    base=str(item.get("base") or "master"),
                    open_pr=[str(part) for part in item["open_pr"]],
                    credential_helper=str(item.get("credential_helper") or ""),
                    author=(str(item["author"][0]), str(item["author"][1])),
                )
                for slug, item in raw["projects"].items()
            },
            agent=[str(part) for part in raw["agent"]],
            read_only={
                str(Path(source).expanduser().resolve()): str(target)
                for source, target in (raw.get("read_only") or {}).items()
            },
            poll_seconds=float(raw.get("poll_seconds", 15)),
        )


class Client(Protocol):
    def call(self, tool: str, **arguments: Any) -> dict[str, Any]: ...


class McpClient:
    """Cliente mínimo das ferramentas da fila remota e da entrega."""

    def __init__(self, config: Config) -> None:
        self._config = config

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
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


def sandbox_command(unit: str, folder: Path, read_only: dict[str, str], seconds: int, command: list[str]) -> list[str]:
    """Monta a unidade temporária que prende o comando à pasta da tarefa."""
    binds = [f"BindPaths={folder}:/trabalho"]
    binds += [f"BindReadOnlyPaths={source}:{target}" for source, target in read_only.items()]
    limits = [f"RuntimeMaxSec={seconds}"]
    properties = [part for item in (*SANDBOX_PROPERTIES, *binds, *limits) for part in ("-p", item)]
    return [
        *("systemd-run", "--user", "--quiet", "--wait", "--collect", "--pipe", f"--unit={unit}"),
        *properties,
        *("-E", "HOME=/trabalho/casa", "-E", "DISABLE_AUTOUPDATER=1", "--"),
        *command,
    ]


class Executor:
    def __init__(
        self,
        config: Config,
        client: Client,
        *,
        clock: Callable[[], float] = time.monotonic,
        sandbox: Callable[[str, Path, dict[str, str], int, list[str]], list[str]] = sandbox_command,
    ) -> None:
        self.config = config
        self.client = client
        self.clock = clock
        self.sandbox = sandbox
        self.stopping = threading.Event()
        self.state_file = config.work_dir / "em-execucao.json"

    # --- ciclo principal -------------------------------------------------
    def run_forever(self) -> None:
        while not self.stopping.is_set():
            try:
                self.report_interrupted()
                self.run_once()
            except (ExecutorError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                logger.warning("Ciclo sem sucesso, nova tentativa em instantes: %s", exc)
            self.stopping.wait(self.config.poll_seconds)

    def report_interrupted(self) -> None:
        """Depois de um reinício, avisa que a tarefa anterior parou. Ela nunca recomeça sozinha."""
        if not self.state_file.exists():
            return
        run_id = str(json.loads(self.state_file.read_text(encoding="utf-8"))["run_id"])
        self._stop_unit(self._unit(run_id))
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
        except (ExecutorError, OSError, subprocess.SubprocessError) as exc:
            reason = f"O servidor de execução não concluiu a tarefa: {exc}"
        logger.info("Tarefa %s: %s", task.get("code"), reason)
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
    @staticmethod
    def _unit(run_id: str) -> str:
        return f"sf-exec-{run_id[:8]}"

    def _execute(self, task: dict[str, Any], run_id: str) -> str:
        code = str(task.get("code") or "")
        slug = str(task.get("project_slug") or "")
        project = self.config.projects.get(slug)
        if project is None:
            raise ExecutorError("o projeto não está configurado neste servidor.")
        if not _SAFE_CODE.match(code) or not _SAFE_RUN.match(run_id):
            raise ExecutorError("código de tarefa inválido.")

        name = f"{code.lower()}-{run_id[:8]}"
        branch = f"exec/{name}"
        self._prune()
        folder = self.config.work_dir / "tarefas" / name
        mirror = self._prepare(slug, project, folder, branch)
        limit = float(task.get("timeout_minutes") or 120) * 60
        prompt = str(task.get("prompt") or "") + DELIVERY_RULES.format(branch=branch, code=code)
        (folder / "roteiro.txt").write_text(prompt, encoding="utf-8")

        ended = self._run_agent(run_id, folder, limit)
        if ended is not None:
            return ended
        delivery = self._read_delivery(folder)
        if delivery["status"] != "entregue":
            return f"O agente parou: {delivery['summary']}"
        commit = self._collect(run_id, project, mirror, folder, branch, code)
        # Alguém pode ter cancelado enquanto o agente terminava: confere antes de publicar qualquer coisa.
        if self.client.call("heartbeat_remote_task", run_id=run_id).get("action") != "continue":
            return "Execução cancelada."
        link = self._publish(project, mirror, folder, branch, code, str(task.get("title") or ""), delivery)
        self.client.call(
            "submit_dev_task",
            task_id=code,
            dev_commit_sha=commit,
            summary=f"{delivery['summary']}\n\nPull request: {link}",
            verification_output=delivery["verification"],
            execute_verification=False,
        )
        shutil.rmtree(folder, ignore_errors=True)
        return "Tarefa entregue."

    def _prune(self) -> None:
        """Guarda só as últimas pastas que não viraram entrega, para consulta."""
        root = self.config.work_dir / "tarefas"
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        for old in sorted(root.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True)[KEEP_FOLDERS - 1 :]:
            shutil.rmtree(old, ignore_errors=True)

    def _prepare(self, slug: str, project: Project, folder: Path, branch: str) -> Path:
        mirror = self.config.work_dir / "espelhos" / f"{slug}.git"
        if not mirror.exists():
            mirror.parent.mkdir(parents=True, exist_ok=True)
            self._git(None, "init", "--quiet", "--bare", str(mirror))
        auth = self._auth(project)
        self._git(mirror, *auth, "fetch", "--quiet", project.origin, f"+refs/heads/{project.base}:refs/heads/{project.base}")
        (folder / "casa" / ".claude").mkdir(parents=True, mode=0o700)
        code_dir = folder / "codigo"
        self._git(None, "clone", "--quiet", "--no-hardlinks", "--single-branch", "-b", project.base, str(mirror), str(code_dir))
        self._git(code_dir, "remote", "set-url", "origin", project.origin)
        self._git(code_dir, "switch", "--quiet", "-c", branch)
        self._git(code_dir, "config", "user.name", project.author[0])
        self._git(code_dir, "config", "user.email", project.author[1])
        return mirror

    @staticmethod
    def _auth(project: Project) -> list[str]:
        # O primeiro valor vazio descarta qualquer credencial da pessoa que esteja no host.
        helper = ["-c", f"credential.helper={project.credential_helper}"] if project.credential_helper else []
        return ["-c", "credential.helper=", *helper]

    @staticmethod
    def _git(repo: Path | None, *args: str) -> str:
        where = ["-C", str(repo)] if repo else []
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        done = subprocess.run(["git", *where, *args], capture_output=True, text=True, timeout=300, env=env)
        if done.returncode != 0:
            action = next((arg for arg in args if arg in {"fetch", "push", "clone", "init", "switch"}), "git")
            logger.warning("git %s falhou: %s", action, done.stderr.strip()[-500:])
            raise ExecutorError(f"o comando git {action} falhou.")
        return done.stdout.strip()

    def _run_agent(self, run_id: str, folder: Path, limit: float) -> str | None:
        """Roda o agente e devolve o motivo da interrupção, ou None se ele terminou sozinho."""
        unit = self._unit(run_id)
        command = self.sandbox(unit, folder, self.config.read_only, int(limit) + 60, self.config.agent)
        with open(folder / "roteiro.txt", "rb") as prompt, open(folder / "sessao.log", "wb") as log:
            process = subprocess.Popen(command, stdin=prompt, stdout=log, stderr=log, start_new_session=True)
            try:
                reason = self._supervise(process, run_id, limit)
            finally:
                self._terminate(process, unit)
        if reason is None and process.returncode != 0:
            return f"A sessão do agente terminou com erro (código {process.returncode})."
        return reason

    def _supervise(self, process: subprocess.Popen[bytes], run_id: str, limit: float) -> str | None:
        started = last_contact = self.clock()
        while True:
            if self._wait(process, self.config.poll_seconds):
                return None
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

    @staticmethod
    def _stop_unit(unit: str) -> None:
        """Encerra a caixa e tudo o que foi aberto dentro dela."""
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(["systemctl", "--user", "stop", f"{unit}.service"], capture_output=True, timeout=30)

    def _terminate(self, process: subprocess.Popen[bytes], unit: str) -> None:
        if process.poll() is None:
            self._stop_unit(unit)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, sig)
            if sig == signal.SIGTERM:
                self._wait(process, KILL_GRACE_SECONDS)
        process.wait()

    # --- entrega: tudo o que vem da caixa é tratado como não confiável -----
    @staticmethod
    def _read_untrusted(path: Path, limit: int) -> bytes:
        """Lê um arquivo deixado pelo agente sem seguir atalho para fora da pasta."""
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError as exc:
            raise ExecutorError(f"o agente não deixou {path.name}.") from exc
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                raise ExecutorError(f"{path.name} é inválido.")
            return file.read(limit)

    def _read_delivery(self, folder: Path) -> dict[str, str]:
        try:
            raw = json.loads(self._read_untrusted(folder / "entrega.json", MAX_DELIVERY_BYTES))
        except ValueError as exc:
            raise ExecutorError("entrega.json não é um JSON válido.") from exc
        if not isinstance(raw, dict) or not str(raw.get("summary") or "").strip():
            raise ExecutorError("entrega.json está incompleto.")
        return {key: str(raw.get(key) or "").strip()[:20_000] for key in ("status", "summary", "verification")}

    def _collect(self, run_id: str, project: Project, mirror: Path, folder: Path, branch: str, code: str) -> str:
        """Traz os commits por um pacote feito dentro da caixa: o Git daqui nunca abre a pasta do agente."""
        command = ["git", "bundle", "create", "/trabalho/entrega.bundle", branch, f"^{self._git(mirror, 'rev-parse', project.base)}"]
        done = subprocess.run(
            self.sandbox(f"{self._unit(run_id)}-pacote", folder, {}, 120, command),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=180,
        )
        if done.returncode != 0:
            raise ExecutorError("o agente não deixou commit novo.")
        bundle = mirror.parent / f"{self._unit(run_id)}.bundle"
        bundle.write_bytes(self._read_untrusted(folder / "entrega.bundle", MAX_BUNDLE_BYTES))
        try:
            self._git(mirror, "-c", "fetch.fsckObjects=true", "fetch", "--quiet", str(bundle), f"+refs/heads/{branch}:refs/heads/{branch}")
        finally:
            bundle.unlink()
        span = f"{project.base}..{branch}"
        if f"({code})" not in self._git(mirror, "log", "--format=%B", span):
            raise ExecutorError(f"nenhum commit traz ({code}) na mensagem.")
        # Olha cada commit, e não só o resultado, para nada passar escondido no histórico.
        if self._git(mirror, "log", "-m", "--format=", "--name-only", span, "--", ".github"):
            raise ExecutorError("a entrega mexe em .github, o que só uma pessoa pode fazer.")
        return self._git(mirror, "rev-parse", branch)

    def _publish(
        self, project: Project, mirror: Path, folder: Path, branch: str, code: str, title: str, delivery: dict[str, str]
    ) -> str:
        self._git(mirror, *self._auth(project), "push", "--quiet", project.origin, f"refs/heads/{branch}:refs/heads/{branch}")
        body = self.config.work_dir / f"{folder.name}.md"
        body.write_text(
            f"Tarefa: **{code}**. Feito pelo Claude Code no servidor {self.config.host}, sem acompanhamento.\n\n"
            f"## O que muda\n{delivery['summary']}\n\n## Verificação\n{delivery['verification'] or 'Não informada.'}\n",
            encoding="utf-8",
        )
        values = {"branch": branch, "title": f"{title[:180]} ({code})", "body_file": str(body)}
        try:
            command = [re.sub(r"\{(branch|title|body_file)\}", lambda m: values[m[1]], part) for part in project.open_pr]
            done = subprocess.run(command, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        finally:
            body.unlink()
        if done.returncode != 0 or not done.stdout.strip():
            logger.warning("open_pr falhou: %s", done.stderr.strip()[-500:])
            raise ExecutorError(f"a branch {branch} foi enviada, mas o pull request não abriu.")
        return done.stdout.split()[0]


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
