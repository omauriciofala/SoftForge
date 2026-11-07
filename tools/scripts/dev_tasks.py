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
    if argv and argv[0] == "complete" and "--no-verify" not in argv and "--skip-verify" not in argv:
        # Descobre o task_id passado após 'complete'
        task_ref = None
        for arg in argv[1:]:
            if not arg.startswith("-"):
                task_ref = arg
                break

        if task_ref:
            get_cmd = [
                "docker",
                "exec",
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
                            [
                                "docker",
                                "exec",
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
                        [
                            "docker",
                            "exec",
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
        + ["-w", "/app", container, "python", "-m", "src.slices.dev_tasks.cli"]
        + argv
    )
    res = subprocess.run(cmd)
    return res.returncode


def main_entry() -> None:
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
