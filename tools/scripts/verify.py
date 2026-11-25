#!/usr/bin/env python3
"""SoftForge — Pipeline Unificado de Guardrails para IA (`verify.py`).

Suporta de forma transparente dois modos de execução:
1. Ambiente local / CI com `.venv` em `apps/api/.venv` (execução 100% direta).
2. Host Debian `agy1` (PEP 668, sem pacotes Python de backend no host): delega automaticamente
   os passos Python da API (`export_openapi`, `pytest` das fatias, `tools/tests`, `migrate.py sql`,
   `ruff` e `mypy`) ao container do Sandbox ativo (`softforge-sandbox-api`) rodando a suíte em
   PostgreSQL 16 + pgvector (`softforge_sandbox_test`), ou ao container efêmero dev em SQLite quando
   o sandbox estiver parado e `--test-db=auto|sqlite`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SQLITE_FALLBACK_URL = "sqlite+aiosqlite:///:memory:"
_DEFAULT_TEST_DB_NAME = "softforge_sandbox_test"
_SAFE_DB_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_URL_CRED_RE = re.compile(r"(://)([^:/\s]+):([^@/\s]+)(@)")


def _redact_cmd_display(cmd: list[str]) -> str:
    masked = [_URL_CRED_RE.sub(r"\1\2:***\4", part) for part in cmd]
    return " ".join(masked)


def run_step(
    name: str,
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> bool:
    print(f"\n[*] [{name}] Executando: {_redact_cmd_display(cmd)}")
    try:
        exec_cmd = list(cmd)
        if sys.platform == "win32" and exec_cmd[0] in ("npm", "npx", "pnpm"):
            exec_cmd[0] = f"{exec_cmd[0]}.cmd"

        res = subprocess.run(
            exec_cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
        if res.returncode == 0:
            print(f"[OK] [{name}] Sucesso!")
            if res.stdout.strip():
                print(res.stdout.strip())
            return True

        print(f"[FAIL] [{name}] Falhou com código {res.returncode}:")
        if res.stdout:
            print(res.stdout)
        if res.stderr:
            print(res.stderr)
        return False
    except Exception as e:
        print(f"[FAIL] [{name}] Erro ao disparar processo: {e}")
        return False


def _read_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip().strip('"').strip("'")
        if clean_key:
            values[clean_key] = clean_val
    return values


def _swap_database_name(url: str, new_db: str) -> str:
    clean_db = (new_db or "").strip().lstrip("/")
    if not clean_db or not _SAFE_DB_NAME_RE.match(clean_db):
        raise ValueError(f"Nome de banco de teste inválido: {new_db!r}")
    parts = urlsplit(url.strip())
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"
    return urlunsplit((scheme, parts.netloc, f"/{clean_db}", parts.query, parts.fragment))


def _is_tcp_reachable(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _build_test_url_from_env_sandbox(env_path: Path) -> str | None:
    if not env_path.is_file():
        return None
    env_map = _read_env_file(env_path)
    user = env_map.get("POSTGRES_USER", "").strip() or "softforge_sandbox"
    password = env_map.get("POSTGRES_PASSWORD", "").strip()
    port_raw = (
        env_map.get("SANDBOX_POSTGRES_PORT", "").strip()
        or env_map.get("POSTGRES_PORT", "").strip()
        or "5432"
    )
    pg_db = env_map.get("POSTGRES_DB", "").strip() or "softforge_sandbox"
    test_db = env_map.get("SANDBOX_TEST_DB", "").strip() or _DEFAULT_TEST_DB_NAME

    if not _SAFE_DB_NAME_RE.match(test_db):
        raise RuntimeError(f"SANDBOX_TEST_DB inválido em {env_path.name}: {test_db!r}")
    if test_db == pg_db:
        raise RuntimeError(
            f"SANDBOX_TEST_DB ('{test_db}') não pode ser igual a POSTGRES_DB ('{pg_db}') em {env_path.name}."
        )

    user_q = quote(user, safe="")
    auth = f"{user_q}:{quote(password, safe='')}" if password else user_q
    return f"postgresql+asyncpg://{auth}@127.0.0.1:{port_raw}/{test_db}"


def _read_container_test_database_url(container: str, root_dir: Path) -> str | None:
    explicit_override = os.environ.get("SOFTFORGE_DEV_API_CONTAINER", "").strip()
    if "sandbox" not in container and explicit_override != container:
        return None
    try:
        probe = subprocess.run(
            ["docker", "exec", container, "printenv", "DATABASE_URL"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except Exception:
        return None
    if probe.returncode != 0 or not probe.stdout.strip():
        return None

    raw_url = probe.stdout.strip()
    if raw_url.lower().startswith("sqlite"):
        return None

    env_map = _read_env_file(root_dir / ".env.sandbox")
    test_db = env_map.get("SANDBOX_TEST_DB", "").strip() or _DEFAULT_TEST_DB_NAME
    current_db = urlsplit(raw_url).path.lstrip("/").split("?")[0]
    if current_db and test_db == current_db:
        raise RuntimeError(
            f"SANDBOX_TEST_DB ('{test_db}') coincide com o banco principal do container '{container}'."
        )
    return _swap_database_name(raw_url, test_db)


def _resolve_test_database_url(
    mode: str = "auto",
    *,
    root_dir: Path | None = None,
    api_container: str | None = None,
    local_backend: bool = True,
    env: Mapping[str, str] | None = None,
    check_tcp: bool = True,
) -> str:
    clean_mode = (mode or "auto").strip().lower()
    if clean_mode not in ("auto", "postgres", "sqlite"):
        raise ValueError(f"Modo --test-db inválido: {mode!r}. Use auto, postgres ou sqlite.")

    if clean_mode == "sqlite":
        return SQLITE_FALLBACK_URL

    resolved_root = root_dir or Path(__file__).resolve().parent.parent.parent
    active_env = os.environ if env is None else env

    explicit_url = (active_env.get("TEST_DATABASE_URL") or "").strip()
    if explicit_url:
        if clean_mode == "postgres" and explicit_url.lower().startswith("sqlite"):
            raise RuntimeError(
                "TEST_DATABASE_URL aponta para SQLite, incompatível com '--test-db postgres'. "
                "Remova TEST_DATABASE_URL ou aponte para um banco Postgres de teste."
            )
        return explicit_url

    if api_container:
        container_url = _read_container_test_database_url(api_container, resolved_root)
        if container_url:
            return container_url

    if local_backend:
        sandbox_url = _build_test_url_from_env_sandbox(resolved_root / ".env.sandbox")
        if sandbox_url:
            port = urlsplit(sandbox_url).port or 5432
            if not check_tcp or _is_tcp_reachable("127.0.0.1", port):
                return sandbox_url

    if clean_mode == "postgres":
        raise RuntimeError(
            "Postgres de teste indisponível para '--test-db postgres'. "
            "Suba o sandbox com 'bash deploy/local/sandbox.sh up', defina TEST_DATABASE_URL "
            "para um banco Postgres de teste ou use '--test-db sqlite'."
        )

    return SQLITE_FALLBACK_URL


def _describe_test_database(url: str) -> str:
    if url.lower().startswith("sqlite"):
        return "sqlite (fallback rápido — não cobre Postgres)"
    db_name = urlsplit(url).path.lstrip("/").split("?")[0] or "postgres"
    return f"postgres ({db_name})"


def _has_local_backend_deps(py_exec: str) -> bool:
    try:
        res = subprocess.run(
            [py_exec, "-c", "import fastapi, pytest, alembic, ruff"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        return res.returncode == 0
    except Exception:
        return False


def _detect_dev_api_container(root_dir: Path) -> str | None:
    env_override = os.environ.get("SOFTFORGE_DEV_API_CONTAINER", "").strip()
    candidates: list[str] = []
    if env_override:
        candidates.append(env_override)

    repo_name = root_dir.name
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
                deps_ok = subprocess.run(
                    ["docker", "exec", name, "python", "-c", "import fastapi, pytest, alembic, ruff, mypy"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=5,
                )
                if deps_ok.returncode == 0:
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


def _docker_user_args() -> list[str]:
    if hasattr(os, "getuid") and hasattr(os, "getgid"):
        return ["-u", f"{os.getuid()}:{os.getgid()}"]
    return []


def _run_ephemeral_tooling_tests(root_dir: Path, image: str) -> bool:
    return run_step(
        "Tooling Tests (tools/tests)",
        [
            "docker",
            "run",
            "--rm",
            *_docker_user_args(),
            "-w",
            "/workspace",
            "-v",
            f"{root_dir}:/workspace:ro",
            "-e",
            "PYTHONPATH=/workspace/apps/api",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "HOME=/tmp",
            image,
            "pytest",
            "tools/tests",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=root_dir,
    )


def _run_container_tooling_tests(root_dir: Path, container: str) -> bool:
    """Sincroniza `tools/{scripts,tests}` para `/tmp/sf_verify` no container e executa `pytest`."""
    print(f"\n[*] [Tooling Tests] Executando tools/tests via container {container}")
    prep = subprocess.run(
        [
            "docker",
            "exec",
            container,
            "sh",
            "-c",
            "rm -rf /tmp/sf_verify && mkdir -p /tmp/sf_verify/apps /tmp/sf_verify/tools && ln -sfn /app /tmp/sf_verify/apps/api",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if prep.returncode != 0:
        print(f"[FAIL] [Tooling Tests] Falha ao preparar sandbox em {container}: {prep.stderr}")
        return False

    for sub in ("scripts", "tests", "git-hooks"):
        src_path = root_dir / "tools" / sub
        if src_path.exists():
            cp_res = subprocess.run(
                ["docker", "cp", str(src_path), f"{container}:/tmp/sf_verify/tools/"],
                capture_output=True,
                text=True,
                check=False,
            )
            if cp_res.returncode != 0:
                print(f"[FAIL] [Tooling Tests] Falha ao copiar tools/{sub}: {cp_res.stderr}")
                return False

    root_scripts_path = root_dir / "scripts"
    if root_scripts_path.exists():
        cp_scripts = subprocess.run(
            ["docker", "cp", str(root_scripts_path), f"{container}:/tmp/sf_verify/"],
            capture_output=True,
            text=True,
            check=False,
        )
        if cp_scripts.returncode != 0:
            print(f"[FAIL] [Tooling Tests] Falha ao copiar scripts/: {cp_scripts.stderr}")
            return False

    return run_step(
        "Tooling Tests (tools/tests)",
        [
            "docker",
            "exec",
            "-w",
            "/tmp/sf_verify",
            container,
            "pytest",
            "tools/tests",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=root_dir,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="SoftForge — Pipeline Unificado de Guardrails para IA",
    )
    parser.add_argument(
        "--test-db",
        choices=["auto", "postgres", "sqlite"],
        default="auto",
        help=(
            "Banco utilizado nos testes de backend: 'auto' (usa Postgres do sandbox se ativo, "
            "caindo em SQLite com aviso), 'postgres' (exige Postgres), ou 'sqlite' (fallback rápido)."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    root_dir = Path(__file__).resolve().parent.parent.parent
    api_dir = root_dir / "apps" / "api"
    web_dir = root_dir / "apps" / "web"

    venv_py_win = api_dir / ".venv" / "Scripts" / "python.exe"
    venv_py_nix = api_dir / ".venv" / "bin" / "python"
    if venv_py_win.exists():
        py_exec = str(venv_py_win)
    elif venv_py_nix.exists():
        py_exec = str(venv_py_nix)
    else:
        py_exec = sys.executable

    local_backend = _has_local_backend_deps(py_exec)
    api_container = None if local_backend else _detect_dev_api_container(root_dir)
    api_image = None if (local_backend or api_container) else _detect_dev_api_image()

    try:
        test_db_url = _resolve_test_database_url(
            args.test_db,
            root_dir=root_dir,
            api_container=api_container,
            local_backend=local_backend,
        )
    except RuntimeError as exc:
        print(f"\n[ERRO] {exc}", file=sys.stderr)
        sys.exit(1)

    print("=" * 65)
    print("SoftForge - Pipeline Unificado de Guardrails para IA")
    if local_backend:
        print(f"Modo Backend : Python local ({py_exec})")
    elif api_container:
        print(f"Modo Backend : Delegado ao container Docker ({api_container})")
    elif api_image:
        print(f"Modo Backend : Container efêmero via imagem dev ({api_image})")
    else:
        print("Modo Backend : [AVISO] Sem .venv local nem container/imagem dev do Sandbox ativo")
    print(f"[db] Testes de backend em: {_describe_test_database(test_db_url)}")
    if test_db_url.lower().startswith("sqlite"):
        print(
            "[AVISO] Executando suíte em SQLite in-memory — não prova comportamento de PostgreSQL/pgvector. "
            "Para veredito completo em Postgres: bash deploy/local/sandbox.sh up && python3 tools/scripts/verify.py --test-db postgres"
        )
    print("=" * 65)

    success = True

    # 0. Auditoria Estática Nativa em Rust (sf audit-design — < 200ms)
    sf_bin = shutil.which("sf") or str(root_dir / "tools" / "sf-cli" / "target" / "release" / "sf")
    if Path(sf_bin).exists():
        if not run_step(
            "Rust Static Design & Slice Audit (sf audit-design)",
            [sf_bin, "audit-design"],
            cwd=root_dir,
        ):
            success = False

    # 0.25 Validação de Nomenclatura de Skills (check_skill_naming.py)
    skill_naming_script = root_dir / "tools" / "scripts" / "check_skill_naming.py"
    if skill_naming_script.exists():
        if not run_step(
            "Skills Naming & Governance Guard (check_skill_naming.py)",
            [py_exec, str(skill_naming_script)],
            cwd=root_dir,
        ):
            success = False

    # 0.5 Sincronização Automática do Portal de Documentação (/docs/* <- docs/pt-br/*.md)
    sync_docs_script = root_dir / "tools" / "scripts" / "sync_docs_portal.py"
    if sync_docs_script.exists():
        if not run_step(
            "Docs Portal Sync (sync_docs_portal.py)",
            [py_exec, str(sync_docs_script)],
            cwd=root_dir,
        ):
            success = False

    # 0.75 Validação da Topologia Sanitizada & Templates Compose (verify-topology.sh)
    topology_script = root_dir / "deploy" / "agy1" / "verify-topology.sh"
    if topology_script.exists():
        has_compose = False
        if shutil.which("docker"):
            try:
                compose_probe = subprocess.run(
                    ["docker", "compose", "version"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=5,
                )
                has_compose = compose_probe.returncode == 0
            except Exception:
                has_compose = False
        if has_compose:
            if not run_step(
                "Topology & Compose Guard (verify-topology.sh)",
                ["bash", str(topology_script)],
                cwd=root_dir,
            ):
                success = False
        else:
            print(
                "\n[*] [Topology & Compose Guard] [AVISO] docker compose indisponível neste ambiente; verificação pulada."
            )

    # 1. Exportação e Validação Estática do OpenAPI 3.1
    export_script = root_dir / "tools" / "scripts" / "export_openapi.py"
    if not run_step("OpenAPI Spec Export", [py_exec, str(export_script)], cwd=root_dir):
        success = False

    # 2. Testes de Integração do Backend + Ferramental + Ruff
    if local_backend:
        backend_env = {**os.environ, "TEST_DATABASE_URL": test_db_url}
        if not run_step(
            "Backend Integration Tests",
            [py_exec, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
            cwd=api_dir,
            env=backend_env,
        ):
            success = False
        if not run_step(
            "Tooling Tests",
            [py_exec, "-m", "pytest", "tools/tests", "-q", "-p", "no:cacheprovider"],
            cwd=root_dir,
        ):
            success = False
    elif api_container:
        if not run_step(
            "Backend Integration Tests",
            [
                "docker",
                "exec",
                "-w",
                "/app",
                "-e",
                f"TEST_DATABASE_URL={test_db_url}",
                api_container,
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
            ],
            cwd=root_dir,
        ):
            success = False
        if not _run_container_tooling_tests(root_dir, api_container):
            success = False
    elif api_image:
        if not run_step(
            "Backend Integration Tests",
            [
                "docker",
                "run",
                "--rm",
                *_docker_user_args(),
                "-w",
                "/workspace/apps/api",
                "-v",
                f"{root_dir}:/workspace:ro",
                "-e",
                "PYTHONPATH=/workspace/apps/api",
                "-e",
                "PYTHONDONTWRITEBYTECODE=1",
                "-e",
                "HOME=/tmp",
                "-e",
                f"TEST_DATABASE_URL={test_db_url}",
                api_image,
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
            ],
            cwd=root_dir,
        ):
            success = False
        if not _run_ephemeral_tooling_tests(root_dir, api_image):
            success = False
    else:
        print("[FAIL] [Backend Integration Tests] Ambiente Python de backend indisponível (inicie o sandbox com deploy/local/sandbox.sh up).")
        success = False

    # 3. Validação de Migrações do Banco de Dados (Alembic SQL DDL Check)
    migrate_script = root_dir / "tools" / "scripts" / "migrate.py"
    if not run_step(
        "Database Migrations Validation",
        [py_exec, str(migrate_script), "sql", "--summary"],
        cwd=root_dir,
    ):
        success = False

    # 4. Linter e Checagem Estrita de Tipos do Backend (Ruff + Mypy)
    if local_backend:
        if not run_step("Backend Linter (Ruff)", [py_exec, "-m", "ruff", "check", "src"], cwd=api_dir):
            success = False
        if not run_step(
            "Backend Typecheck (Mypy)",
            [py_exec, "-m", "mypy", "src", "--exclude", "/tests/"],
            cwd=api_dir,
        ):
            success = False
    elif api_container:
        if not run_step(
            "Backend Linter (Ruff)",
            ["docker", "exec", "-w", "/app", api_container, "ruff", "check", "src"],
            cwd=root_dir,
        ):
            success = False
        if not run_step(
            "Backend Typecheck (Mypy)",
            ["docker", "exec", "-w", "/app", api_container, "mypy", "src", "--exclude", "/tests/"],
            cwd=root_dir,
        ):
            success = False
    elif api_image:
        if not run_step(
            "Backend Linter (Ruff)",
            [
                "docker",
                "run",
                "--rm",
                *_docker_user_args(),
                "-w",
                "/app",
                "-v",
                f"{api_dir}:/app:ro",
                "-e",
                "RUFF_CACHE_DIR=/tmp/.ruff_cache",
                "-e",
                "HOME=/tmp",
                api_image,
                "ruff",
                "check",
                "src",
            ],
            cwd=root_dir,
        ):
            success = False
        if not run_step(
            "Backend Typecheck (Mypy)",
            [
                "docker",
                "run",
                "--rm",
                *_docker_user_args(),
                "-w",
                "/app",
                "-v",
                f"{api_dir}:/app:ro",
                "-e",
                "HOME=/tmp",
                api_image,
                "mypy",
                "src",
                "--exclude",
                "/tests/",
                "--cache-dir",
                "/tmp/.mypy_cache",
            ],
            cwd=root_dir,
        ):
            success = False

    # 5. Validação do Frontend (Typecheck, Linter e Testes Vitest)
    if (web_dir / "node_modules" / ".bin").exists():
        if not run_step("Frontend Typecheck", ["npm", "run", "typecheck"], cwd=web_dir):
            success = False
        if not run_step("Frontend Linter (ESLint)", ["npm", "run", "lint"], cwd=web_dir):
            success = False
        if not run_step("Frontend Tests (Vitest)", ["npm", "test"], cwd=web_dir):
            success = False

    print("\n" + "=" * 65)
    if success:
        print("[SUCESSO] TODOS OS GUARDRAILS FORAM ATENDIDOS COM SUCESSO!")
        print("=" * 65)
        sys.exit(0)
    else:
        print("[ALERTA] Foram detectadas falhas nas verificações de qualidade.")
        print("=" * 65)
        sys.exit(1)


if __name__ == "__main__":
    main()
