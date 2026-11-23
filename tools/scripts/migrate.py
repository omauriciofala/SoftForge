#!/usr/bin/env python3
"""SoftForge — Script Unificado de Migrações do Banco de Dados (Alembic).

Facilita o gerenciamento de migrações assíncronas no PostgreSQL para
desenvolvedores humanos e Agentes Autônomos de IA. Quando executado no host `agy1`
sem `.venv` local, delega automaticamente ao container `*-dev-api`.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def get_paths() -> tuple[Path, Path, Path, Path]:
    """Retorna caminhos canônicos do monorepo."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    api_dir = repo_root / "apps" / "api"
    alembic_ini = api_dir / "alembic.ini"

    if sys.platform == "win32":
        python_bin = api_dir / ".venv" / "Scripts" / "python.exe"
    else:
        python_bin = api_dir / ".venv" / "bin" / "python"

    if not python_bin.exists():
        python_bin = Path(sys.executable)

    return repo_root, api_dir, alembic_ini, python_bin


def _has_local_alembic(python_bin: Path) -> bool:
    try:
        res = subprocess.run(
            [str(python_bin), "-c", "import alembic, sqlalchemy"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        return res.returncode == 0
    except Exception:
        return False


def _detect_dev_api_container(repo_root: Path) -> str | None:
    env_override = os.environ.get("SOFTFORGE_DEV_API_CONTAINER", "").strip()
    candidates: list[str] = []
    if env_override:
        candidates.append(env_override)

    repo_name = repo_root.name
    for prefix in ("dev-", "dev."):
        if repo_name.startswith(prefix):
            repo_name = repo_name[len(prefix) :]
            break
    slug = repo_name.split(".")[0].strip()
    if slug:
        candidates.extend([f"{slug}-sandbox-api", f"{slug}-dev-api"])
    for default_cname in ("softforge-sandbox-api", "softforge-dev-api"):
        if default_cname not in candidates:
            candidates.append(default_cname)

    for name in candidates:
        try:
            res = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", name],
                capture_output=True,
                text=True,
                check=False,
                timeout=3,
            )
            if res.returncode == 0 and res.stdout.strip() == "true":
                return name
        except Exception:
            continue
    return None


def _detect_dev_api_image() -> str | None:
    env_override = os.environ.get("SOFTFORGE_DEV_API_IMAGE", "").strip()
    candidates = [c for c in (env_override, "softforge-api:sandbox-dev", "softforge-sandbox-api") if c]
    for img in candidates:
        try:
            res = subprocess.run(
                ["docker", "image", "inspect", img],
                capture_output=True,
                text=True,
                check=False,
                timeout=3,
            )
            if res.returncode == 0:
                return img
        except Exception:
            continue
    return None


def run_alembic_command(args: list[str], quiet_sql: bool = False) -> int:
    """Executa o comando alembic localmente (se houver `.venv`), via container ativo ou imagem sandbox-dev (sql)."""
    repo_root, api_dir, alembic_ini, python_bin = get_paths()

    if not alembic_ini.exists():
        print(f"[ERRO] Arquivo de configuração não encontrado: {alembic_ini}", file=sys.stderr)
        return 1

    if _has_local_alembic(python_bin):
        cmd = [str(python_bin), "-m", "alembic", "-c", str(alembic_ini), *args]
        cwd = str(repo_root)
    else:
        container_args = [
            a.replace(str(api_dir) + "/", "") if a.startswith(str(api_dir)) else a for a in args
        ]
        container = _detect_dev_api_container(repo_root)
        is_offline_sql = "--sql" in args
        image = None if (container and not is_offline_sql) else (
            None
            if (
                container
                and subprocess.run(
                    ["docker", "exec", container, "python", "-c", "import pytest"],
                    capture_output=True,
                    check=False,
                    timeout=3,
                ).returncode
                == 0
            )
            else _detect_dev_api_image()
        )
        if image and is_offline_sql:
            user_args = ["-u", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
            cmd = [
                "docker",
                "run",
                "--rm",
                *user_args,
                "-w",
                "/app",
                "-v",
                f"{api_dir}:/app:ro",
                "-e",
                "PYTHONDONTWRITEBYTECODE=1",
                image,
                "python",
                "-m",
                "alembic",
                "-c",
                "alembic.ini",
                *container_args,
            ]
        elif container:
            cmd = [
                "docker",
                "exec",
                "-w",
                "/app",
                container,
                "python",
                "-m",
                "alembic",
                "-c",
                "alembic.ini",
                *container_args,
            ]
        else:
            print(
                "[ERRO] Alembic nao instalado no Python local e nenhum container/imagem sandbox-dev ativo.",
                file=sys.stderr,
            )
            return 1
        cwd = str(repo_root)

    print(f"[*] Executando Alembic: {' '.join(args)}")
    if quiet_sql:
        res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        sql_lines = len(res.stdout.splitlines())
        print(f"[OK] DDL SQL offline validado com sucesso ({sql_lines} linhas geradas).")
        return 0

    result = subprocess.run(cmd, cwd=cwd, check=False)
    return result.returncode


def revision_args(
    message: str,
    app: bool,
    app_track_exists: bool,
    framework_head: str | None,
    app_version_path: str = "alembic/versions_app",
) -> list[str]:
    """Monta os argumentos de `alembic revision` para a trilha correta."""
    base = ["revision", "--autogenerate", "-m", message]
    if not app:
        return [*base, "--head", "softforge@head"]
    if app_track_exists:
        return [*base, "--head", "app@head"]
    if not framework_head:
        raise ValueError("Head da trilha softforge não encontrado para ancorar a trilha app.")
    return [
        *base,
        "--head",
        "base",
        "--branch-label",
        "app",
        "--version-path",
        app_version_path,
        "--depends-on",
        framework_head,
    ]


def get_framework_head() -> str | None:
    """Revisão atual do head da trilha softforge."""
    repo_root, api_dir, alembic_ini, python_bin = get_paths()
    if _has_local_alembic(python_bin):
        code = (
            "from alembic.config import Config; from alembic.script import ScriptDirectory; "
            f"print(ScriptDirectory.from_config(Config(r'{alembic_ini}')).get_revision('softforge@head').revision)"
        )
        result = subprocess.run(
            [str(python_bin), "-c", code], cwd=str(api_dir), capture_output=True, text=True
        )
        return result.stdout.strip() or None

    container = _detect_dev_api_container(repo_root)
    if not container:
        return None
    code = (
        "from alembic.config import Config; from alembic.script import ScriptDirectory; "
        "print(ScriptDirectory.from_config(Config('alembic.ini')).get_revision('softforge@head').revision)"
    )
    result = subprocess.run(
        ["docker", "exec", "-w", "/app", container, "python", "-c", code],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or None


def app_track_exists() -> bool:
    _, api_dir, _, _ = get_paths()
    return any((api_dir / "alembic" / "versions_app").glob("*.py"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SoftForge Database Migration Helper (Alembic + PostgreSQL)",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    make_parser = subparsers.add_parser(
        "makemigrations",
        help="Gera uma nova revisão de migração baseada nas alterações dos models.py das fatias",
    )
    make_parser.add_argument("message", help="Descrição sucinta das alterações de schema")
    make_parser.add_argument(
        "--app",
        action="store_true",
        help="Cria a revisão na trilha do PRODUTO (alembic/versions_app) em vez da trilha do framework",
    )

    upgrade_parser = subparsers.add_parser(
        "upgrade",
        help="Aplica as migrações pendentes das duas trilhas (padrão: heads)",
    )
    upgrade_parser.add_argument("revision", nargs="?", default="heads", help="Revisão alvo (padrão: heads)")

    downgrade_parser = subparsers.add_parser(
        "downgrade",
        help="Reverte migrações aplicadas no banco de dados (ex: -1)",
    )
    downgrade_parser.add_argument("revision", nargs="?", default="-1", help="Alvo de reversão (padrão: -1)")

    subparsers.add_parser(
        "current",
        help="Exibe a revisão de migração atualmente aplicada no banco de dados",
    )

    subparsers.add_parser(
        "history",
        help="Exibe o histórico cronológico de todas as migrações registradas",
    )

    sql_parser = subparsers.add_parser(
        "sql",
        help="Gera e valida o SQL puro das migrações offline sem conectar no banco",
    )
    sql_parser.add_argument(
        "--summary",
        action="store_true",
        help="Valida a geração completa do SQL exibindo apenas o resumo de linhas",
    )

    args = parser.parse_args()

    if args.command == "makemigrations":
        has_app_track = app_track_exists()
        framework_head = get_framework_head() if args.app and not has_app_track else None
        _, api_dir, _, _ = get_paths()
        return run_alembic_command(
            revision_args(
                args.message,
                app=args.app,
                app_track_exists=has_app_track,
                framework_head=framework_head,
                app_version_path=str(api_dir / "alembic" / "versions_app"),
            )
        )
    elif args.command == "upgrade":
        return run_alembic_command(["upgrade", args.revision])
    elif args.command == "downgrade":
        return run_alembic_command(["downgrade", args.revision])
    elif args.command == "current":
        return run_alembic_command(["current"])
    elif args.command == "history":
        return run_alembic_command(["history"])
    elif args.command == "sql":
        return run_alembic_command(["upgrade", "heads", "--sql"], quiet_sql=bool(args.summary))

    return 0


if __name__ == "__main__":
    sys.exit(main())
