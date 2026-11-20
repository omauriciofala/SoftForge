"""Atalho inteligente para executar o CLI e Servidor MCP de DevTasks a partir da raiz do projeto.

Suporta execução híbrida:
1. Direta no host (quando `.venv` local está presente e configurado).
2. Ponte transparente via Docker (`<projeto>-dev-api` / `<projeto>-prod-api` no servidor `agy1`),
   executando o `--verify-cmd` no host (raiz do monorepo) antes de concluir (`complete`) a tarefa no container.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

root_dir = Path(__file__).resolve().parent.parent.parent
api_dir = root_dir / "apps" / "api"


def _collect_caller_pids() -> str:
    """Coleta os PIDs ancestrais via /proc para vincular a sessão PTY ativa do agente."""
    pids: list[int] = []
    seen: set[int] = set()

    existing = os.environ.get("SOFTFORGE_CALLER_PIDS", "").strip()
    if existing:
        for part in existing.split(","):
            part = part.strip()
            if part.isdigit():
                val = int(part)
                if val > 1 and val not in seen:
                    seen.add(val)
                    pids.append(val)

    try:
        pid = os.getpid()
        steps = 0
        while pid > 1 and steps < 32:
            steps += 1
            if pid not in seen:
                seen.add(pid)
                pids.append(pid)
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="ignore") as f:
                stat_text = f.read()
            _, rest = stat_text.rsplit(")", 1)
            fields = rest.strip().split()
            ppid = int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0
            if ppid <= 1 or ppid == pid:
                break
            pid = ppid
    except OSError:
        pass

    return ",".join(str(p) for p in pids)


def _docker_env_flags(caller_pids: str) -> list[str]:
    flags: list[str] = []
    if caller_pids:
        flags.extend(["-e", f"SOFTFORGE_CALLER_PIDS={caller_pids}"])
    for key in (
        "SOFTFORGE_TERMINAL_SESSION_ID",
        "SOFTFORGE_PROVISIONAL_TASK_CODE",
        "SOFTFORGE_WORKSPACE_ID",
    ):
        val = os.environ.get(key, "").strip()
        if val:
            flags.extend(["-e", f"{key}={val}"])
    return flags


def _detect_docker_api_container() -> str | None:
    """Detecta o container FastAPI correspondente ao diretório atual (/var/www/dev-<dom> ou /var/www/<dom>)."""
    env_container = os.environ.get("SOFTFORGE_API_CONTAINER")
    if env_container:
        return env_container

    dir_name = root_dir.name
    is_dev = dir_name.startswith("dev-")
    clean_domain = dir_name[4:] if is_dev else dir_name
    project_slug = clean_domain.split(".")[0].strip().lower()
    candidate = f"{project_slug}-{'dev' if is_dev else 'prod'}-api"

    try:
        probe = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", candidate],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if probe.returncode == 0 and probe.stdout.strip() == "true":
            return candidate
    except Exception:
        pass
    return None


def _run_via_docker(container: str, argv: list[str]) -> int:
    """Encaminha comandos do CLI para o container FastAPI, executando verification_command no host no `complete`."""
    caller_pids = _collect_caller_pids()
    env_flags = _docker_env_flags(caller_pids)

    if argv and argv[0] == "complete" and "--no-verify" not in argv and "--skip-verify" not in argv:
        # Descobre o task_id passado após 'complete'
        task_ref = None
        for arg in argv[1:]:
            if not arg.startswith("-"):
                task_ref = arg
                break

        if task_ref:
            get_cmd = (
                ["docker", "exec"]
                + env_flags
                + [
                    "-w",
                    "/app",
                    container,
                    "python",
                    "-m",
                    "src.slices.dev_tasks.cli",
                    "get",
                    task_ref,
                    "--json",
                ]
            )
            get_res = subprocess.run(get_cmd, capture_output=True, text=True)
            if get_res.returncode == 0:
                try:
                    task_data = json.loads(get_res.stdout)
                    verify_cmd = (task_data.get("verification_command") or "").strip()
                except Exception:
                    verify_cmd = ""

                if verify_cmd:
                    print(f"🔍 Executando verificação no host ({root_dir}): {verify_cmd}")
                    v_res = subprocess.run(
                        verify_cmd,
                        shell=True,
                        cwd=str(root_dir),
                        capture_output=True,
                        text=True,
                    )
                    combined_out = ((v_res.stdout or "") + "\n" + (v_res.stderr or "")).strip()
                    preview = combined_out[:900] if combined_out else "(sem saída)"

                    if v_res.returncode != 0:
                        note_content = (
                            f"Verificação estrita no host FALHOU (código {v_res.returncode}):\n{preview}"
                        )
                        subprocess.run(
                            ["docker", "exec"]
                            + env_flags
                            + [
                                "-w",
                                "/app",
                                container,
                                "python",
                                "-m",
                                "src.slices.dev_tasks.cli",
                                "note",
                                task_ref,
                                "--author",
                                "System/Guardrail",
                                "--type",
                                "verification",
                                "--content",
                                note_content,
                            ]
                        )
                        print(
                            f"❌ Verificação falhou (código {v_res.returncode}):\n{preview}",
                            file=sys.stderr,
                        )
                        return 1

                    note_content = f"Verificação estrita no host APROVADA (código 0):\n{preview[:500]}"
                    subprocess.run(
                        ["docker", "exec"]
                        + env_flags
                        + [
                            "-w",
                            "/app",
                            container,
                            "python",
                            "-m",
                            "src.slices.dev_tasks.cli",
                            "note",
                            task_ref,
                            "--author",
                            "System/Guardrail",
                            "--type",
                            "verification",
                            "--content",
                            note_content,
                        ],
                        capture_output=True,
                        text=True,
                    )
                    argv = list(argv) + ["--no-verify"]

    interactive_flags = ["-i"] if (argv and argv[0] == "mcp") else []
    cmd = (
        ["docker", "exec"]
        + interactive_flags
        + env_flags
        + ["-w", "/app", container, "python", "-m", "src.slices.dev_tasks.cli"]
        + argv
    )
    res = subprocess.run(cmd)
    return res.returncode


def main_entry() -> None:
    caller_pids = _collect_caller_pids()
    if caller_pids:
        os.environ["SOFTFORGE_CALLER_PIDS"] = caller_pids
    venv_py_win = api_dir / ".venv" / "Scripts" / "python.exe"
    venv_py_nix = api_dir / ".venv" / "bin" / "python"
    venv_py = (
        venv_py_win if venv_py_win.exists() else (venv_py_nix if venv_py_nix.exists() else None)
    )

    if venv_py and Path(sys.executable).resolve() != venv_py.resolve():
        env = os.environ.copy()
        res = subprocess.run([str(venv_py), __file__] + sys.argv[1:], env=env)
        sys.exit(res.returncode)

    if str(api_dir) not in sys.path:
        sys.path.insert(0, str(api_dir))

    try:
        from src.slices.dev_tasks.cli import main as cli_main  # noqa: F401

        has_local_deps = True
    except ModuleNotFoundError:
        has_local_deps = False

    if not has_local_deps:
        container = _detect_docker_api_container()
        if container:
            sys.exit(_run_via_docker(container, sys.argv[1:]))
        print(
            "Erro: dependências locais (.venv) ausentes e container Docker da API não encontrado.",
            file=sys.stderr,
        )
        sys.exit(1)

    from src.slices.dev_tasks.cli import main as cli_main

    cli_main()


if __name__ == "__main__":
    main_entry()
