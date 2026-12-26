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
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SQLITE_FALLBACK_URL = "sqlite+aiosqlite:///:memory:"
_DEFAULT_TEST_DB_NAME = "softforge_sandbox_test"
_SAFE_DB_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_URL_CRED_RE = re.compile(r"(://)([^:/\s]+):([^@/\s]+)(@)")
_PRINT_LOCK = threading.Lock()
_MYPY_CACHE_HOST_DIR = Path(os.environ.get("SOFTFORGE_MYPY_CACHE_DIR", "/tmp/.softforge_mypy_cache"))
_ESLINT_CACHE_FILE = Path(os.environ.get("SOFTFORGE_ESLINT_CACHE_FILE", "/tmp/.softforge_eslintcache"))
_TSC_BUILDINFO_FILE = Path(os.environ.get("SOFTFORGE_TSC_BUILDINFO_FILE", "/tmp/.softforge_web.tsbuildinfo"))


def _safe_print(*args: Any, **kwargs: Any) -> None:
    with _PRINT_LOCK:
        print(*args, **kwargs)


def _redact_cmd_display(cmd: list[str]) -> str:
    masked = [_URL_CRED_RE.sub(r"\1\2:***\4", part) for part in cmd]
    return " ".join(masked)


def run_step(
    name: str,
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> bool:
    _safe_print(f"\n[*] [{name}] Executando: {_redact_cmd_display(cmd)}", flush=True)
    t0 = time.monotonic()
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
        elapsed = time.monotonic() - t0
        if res.returncode == 0:
            lines = [f"[OK] [{name}] Sucesso! ({elapsed:.1f}s)"]
            if res.stdout.strip():
                lines.append(res.stdout.strip())
            _safe_print("\n".join(lines), flush=True)
            return True

        lines = [f"[FAIL] [{name}] Falhou com código {res.returncode} ({elapsed:.1f}s):"]
        if res.stdout:
            lines.append(res.stdout)
        if res.stderr:
            lines.append(res.stderr)
        _safe_print("\n".join(lines), flush=True)
        return False
    except Exception as e:
        elapsed = time.monotonic() - t0
        _safe_print(f"[FAIL] [{name}] Erro ao disparar processo ({elapsed:.1f}s): {e}", flush=True)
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
    _safe_print(f"\n[*] [Tooling Tests] Executando tools/tests via container {container}", flush=True)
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
        _safe_print(f"[FAIL] [Tooling Tests] Falha ao preparar sandbox em {container}: {prep.stderr}", flush=True)
        return False

    for sub in ("scripts", "tests", "git-hooks", "bridges"):
        src_path = root_dir / "tools" / sub
        if src_path.exists():
            cp_res = subprocess.run(
                ["docker", "cp", str(src_path), f"{container}:/tmp/sf_verify/tools/"],
                capture_output=True,
                text=True,
                check=False,
            )
            if cp_res.returncode != 0:
                _safe_print(f"[FAIL] [Tooling Tests] Falha ao copiar tools/{sub}: {cp_res.stderr}", flush=True)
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
            _safe_print(f"[FAIL] [Tooling Tests] Falha ao copiar scripts/: {cp_scripts.stderr}", flush=True)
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


def _supports_xdist(
    test_db_url: str,
    *,
    local_backend: bool,
    py_exec: str,
    api_container: str | None,
    api_image: str | None,
) -> bool:
    """Habilita pytest-xdist apenas em SQLite in-memory quando o plugin estiver instalado."""
    if not test_db_url.lower().startswith("sqlite"):
        return False
    probe_cmd = ["python", "-c", "import xdist"]
    try:
        if local_backend:
            cmd = [py_exec, "-c", "import xdist"]
        elif api_container:
            cmd = ["docker", "exec", api_container, *probe_cmd]
        elif api_image:
            cmd = ["docker", "run", "--rm", api_image, *probe_cmd]
        else:
            return False
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=8)
        return res.returncode == 0
    except Exception:
        return False


def collect_changed_files(root_dir: Path, base_ref: str | None = None) -> list[str]:
    """Coleta arquivos alterados no working tree ou no último commit para `--mode smart`."""
    changed: set[str] = set()
    try:
        st = subprocess.run(
            ["git", "-C", str(root_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if st.returncode == 0:
            for line in st.stdout.splitlines():
                if len(line) < 4:
                    continue
                raw_path = line[3:].strip()
                if " -> " in raw_path:
                    raw_path = raw_path.split(" -> ", 1)[1].strip()
                if raw_path:
                    changed.add(raw_path.strip('"').replace("\\", "/").lstrip("./"))

        if base_ref:
            diff_cmd = ["git", "-C", str(root_dir), "diff", "--name-only", f"{base_ref}..HEAD"]
            d = subprocess.run(diff_cmd, capture_output=True, text=True, check=False, timeout=5)
            if d.returncode == 0:
                for line in d.stdout.splitlines():
                    p = line.strip().replace("\\", "/").lstrip("./")
                    if p:
                        changed.add(p)
        elif not changed:
            d = subprocess.run(
                ["git", "-C", str(root_dir), "diff", "--name-only", "HEAD~1..HEAD"],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            if d.returncode == 0:
                for line in d.stdout.splitlines():
                    p = line.strip().replace("\\", "/").lstrip("./")
                    if p:
                        changed.add(p)
    except Exception:
        return []
    return sorted(changed)


def compute_smart_scope(changed_files: list[str]) -> dict[str, Any]:
    """Determina o escopo mínimo seguro de verificação a partir da lista de arquivos alterados."""
    normalized = [p.strip().replace("\\", "/").lstrip("./") for p in changed_files if p and p.strip()]
    full_scope: dict[str, Any] = {
        "mode": "full",
        "run_backend_full": True,
        "backend_slices": [],
        "run_backend_checks": True,
        "run_tooling": True,
        "run_frontend_full": True,
        "frontend_targets": [],
        "run_frontend_checks": True,
        "run_openapi": True,
        "run_migrations": True,
    }
    if not normalized:
        return full_scope

    run_backend_full = False
    backend_slices: set[str] = set()
    run_backend_checks = False
    run_tooling = False
    run_frontend_full = False
    frontend_targets: set[str] = set()
    run_frontend_checks = False
    run_openapi = False
    run_migrations = False

    backend_core_prefixes = (
        "apps/api/src/core/",
        "apps/api/alembic/",
        "apps/api/conftest.py",
        "apps/api/pyproject.toml",
        "apps/api/src/main.py",
        "apps/api/src/config.py",
    )
    frontend_core_prefixes = (
        "apps/web/package.json",
        "apps/web/package-lock.json",
        "apps/web/vitest.config.ts",
        "apps/web/vite.config.ts",
        "apps/web/tsconfig.json",
        "apps/web/src/components/",
        "apps/web/src/lib/",
        "apps/web/src/core/",
        "apps/web/src/App.tsx",
        "apps/web/src/main.tsx",
        "apps/web/src/test/",
    )

    for path in normalized:
        if path.startswith(("docker-compose", "Dockerfile", "apps/api/Dockerfile")):
            return full_scope

        if path.startswith("apps/api/"):
            if path.startswith(backend_core_prefixes):
                run_backend_full = True
                run_backend_checks = True
                run_openapi = True
                run_migrations = True
                continue
            m_slice = re.match(r"^apps/api/(src/(?:slices|app_slices)/[^/]+)/", path)
            if m_slice:
                backend_slices.add(m_slice.group(1))
                run_backend_checks = True
                run_openapi = True
                run_migrations = True
                continue
            if not path.endswith(".md"):
                run_backend_full = True
                run_backend_checks = True
                run_openapi = True
                run_migrations = True
            continue

        if path.startswith("apps/web/"):
            if path.startswith(frontend_core_prefixes):
                run_frontend_full = True
                run_frontend_checks = True
                continue
            m_feat = re.match(r"^apps/web/(src/features/[^/]+)/", path)
            if m_feat:
                frontend_targets.add(m_feat.group(1))
                run_frontend_checks = True
                continue
            if not path.endswith(".md"):
                run_frontend_full = True
                run_frontend_checks = True
            continue

        if path.startswith(("tools/", "scripts/", "deploy/", ".agents/")):
            run_tooling = True
            continue

        if path.endswith(".md"):
            run_tooling = True
            continue

        # Caminho desconhecido fora dos blocos padrão: manter cobertura segura
        return full_scope

    if run_backend_full:
        backend_slices.clear()
    if run_frontend_full:
        frontend_targets.clear()

    is_effectively_full = run_backend_full and run_frontend_full
    return {
        "mode": "full" if is_effectively_full else "smart",
        "run_backend_full": run_backend_full,
        "backend_slices": sorted(backend_slices),
        "run_backend_checks": run_backend_checks,
        "run_tooling": run_tooling,
        "run_frontend_full": run_frontend_full,
        "frontend_targets": sorted(frontend_targets),
        "run_frontend_checks": run_frontend_checks,
        "run_openapi": run_openapi,
        "run_migrations": run_migrations,
    }


def _filter_existing_backend_test_targets(api_dir: Path, slice_dirs: list[str]) -> list[str]:
    targets: list[str] = []
    for rel in slice_dirs:
        p = api_dir / rel
        if p.exists() and any(p.rglob("test_*.py")):
            targets.append(rel)
    return targets


def _filter_existing_frontend_test_targets(web_dir: Path, feat_dirs: list[str]) -> list[str]:
    targets: list[str] = []
    for rel in feat_dirs:
        p = web_dir / rel
        if p.exists() and (any(p.rglob("*.test.ts")) or any(p.rglob("*.test.tsx"))):
            targets.append(rel)
    return targets


def get_git_clean_state(repo_dir: Path) -> tuple[bool, str, str]:
    """Retorna `(is_clean, commit_sha, tree_hash)` do repositório informado."""
    try:
        st = subprocess.run(
            ["git", "-C", str(repo_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if st.returncode != 0:
            return False, "", ""
        is_clean = not bool(st.stdout.strip())
        head = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        tree = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD^{tree}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        commit_sha = head.stdout.strip() if head.returncode == 0 else ""
        tree_hash = tree.stdout.strip() if tree.returncode == 0 else ""
        return is_clean, commit_sha, tree_hash
    except Exception:
        return False, "", ""


def receipt_file_for_repo(root_dir: Path) -> Path:
    receipts_dir = Path(os.environ.get("SOFTFORGE_VERIFY_RECEIPTS_DIR", "/tmp/softforge-verify-receipts"))
    key = hashlib.sha256(str(root_dir.resolve()).encode("utf-8")).hexdigest()[:16]
    return receipts_dir / f"{key}.json"


def _db_kind_from_url(test_db_url: str) -> str:
    return "sqlite" if test_db_url.lower().startswith("sqlite") else "postgres"


def _mode_satisfies(receipt_mode: str, required_mode: str) -> bool:
    if required_mode == "smart":
        return receipt_mode in ("full", "smart")
    return receipt_mode == "full"


def _db_satisfies(receipt_db: str, required_db: str) -> bool:
    clean_req = (required_db or "auto").strip().lower()
    if clean_req == "postgres":
        return receipt_db == "postgres"
    return receipt_db in ("postgres", "sqlite")


def write_verify_receipt(
    root_dir: Path,
    *,
    mode: str,
    test_db: str,
    duration_s: float,
    summary: str = "",
) -> Path | None:
    """Grava recibo assinado pelo `HEAD^{tree}` quando a árvore Git está 100% limpa."""
    is_clean, commit_sha, tree_hash = get_git_clean_state(root_dir)
    if not (is_clean and commit_sha and tree_hash):
        return None
    target = receipt_file_for_repo(root_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("entries"), list):
                existing = [e for e in loaded["entries"] if isinstance(e, dict)]
        except Exception:
            existing = []

    now_ts = time.time()
    new_entry: dict[str, Any] = {
        "commit_sha": commit_sha,
        "tree_hash": tree_hash,
        "mode": mode,
        "test_db": test_db,
        "passed_at": now_ts,
        "duration_s": round(duration_s, 2),
        "summary": summary,
    }
    filtered = [
        e
        for e in existing
        if not (
            e.get("commit_sha") == commit_sha
            and e.get("tree_hash") == tree_hash
            and e.get("mode") == mode
            and e.get("test_db") == test_db
        )
    ]
    entries = [new_entry] + filtered[:9]
    target.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_valid_verify_receipt(
    root_dir: Path,
    *,
    required_mode: str = "full",
    required_test_db: str = "auto",
    max_age_seconds: int = 3600,
) -> dict[str, Any] | None:
    """Retorna um recibo válido se o repo está limpo e o commit/tree/modo/db batem."""
    is_clean, commit_sha, tree_hash = get_git_clean_state(root_dir)
    if not (is_clean and commit_sha and tree_hash):
        return None
    target = receipt_file_for_repo(root_dir)
    if not target.is_file():
        return None
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        entries = loaded.get("entries") if isinstance(loaded, dict) else None
        if not isinstance(entries, list):
            return None
    except Exception:
        return None

    now_ts = time.time()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("commit_sha") != commit_sha or entry.get("tree_hash") != tree_hash:
            continue
        passed_at = entry.get("passed_at")
        if not isinstance(passed_at, (int, float)):
            continue
        age_s = now_ts - float(passed_at)
        if age_s < 0 or age_s > max_age_seconds:
            continue
        if not _mode_satisfies(str(entry.get("mode") or ""), required_mode):
            continue
        if not _db_satisfies(str(entry.get("test_db") or ""), required_test_db):
            continue
        out = dict(entry)
        out["age_seconds"] = int(round(age_s))
        return out
    return None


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
    parser.add_argument(
        "--mode",
        choices=["full", "smart"],
        default="full",
        help=(
            "Escopo da verificação: 'full' executa todas as suítes (padrão), "
            "'smart' analisa o diff Git e roda apenas escopos afetados (com fallback automático para full)."
        ),
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Ref Git base opcional para comparação do '--mode smart' (ex.: origin/master).",
    )
    parser.add_argument(
        "--no-parallel",
        action="store_true",
        help="Desativa execução paralela de Backend + Frontend.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    t_total_start = time.monotonic()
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

    if args.mode == "smart":
        changed_files = collect_changed_files(root_dir, base_ref=args.base)
        scope = compute_smart_scope(changed_files)
    else:
        changed_files = []
        scope = compute_smart_scope([])

    effective_mode = scope["mode"]
    run_backend_branch = bool(
        scope["run_openapi"]
        or scope["run_backend_full"]
        or scope["backend_slices"]
        or scope["run_tooling"]
        or scope["run_migrations"]
        or scope["run_backend_checks"]
    )
    run_frontend_branch = bool(
        (web_dir / "node_modules" / ".bin").exists()
        and (scope["run_frontend_full"] or scope["frontend_targets"] or scope["run_frontend_checks"])
    )
    parallel_branches = (not args.no_parallel) and run_backend_branch and run_frontend_branch

    has_xdist = _supports_xdist(
        test_db_url,
        local_backend=local_backend,
        py_exec=py_exec,
        api_container=api_container,
        api_image=api_image,
    )
    xdist_workers = 3 if parallel_branches else 4
    vitest_workers = 3 if parallel_branches else None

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
    print(
        f"[exec] Modo: {effective_mode}"
        + (f" ({len(changed_files)} arquivo(s) no diff)" if args.mode == "smart" else "")
        + f" | Paralelo B/F: {'sim' if parallel_branches else 'não'}"
        + (f" | pytest-xdist: -n {xdist_workers}" if has_xdist else "")
    )
    if test_db_url.lower().startswith("sqlite"):
        print(
            "[AVISO] Executando suíte em SQLite in-memory — não prova comportamento de PostgreSQL/pgvector. "
            "Para veredito completo em Postgres: bash deploy/local/sandbox.sh up && python3 tools/scripts/verify.py --test-db postgres"
        )
    print("=" * 65)

    success = True

    # 0. Auditoria Estática Nativa em Rust (sf audit-design — < 200ms)
    local_sf = root_dir / "tools" / "sf-cli" / "target" / "release" / "sf"
    sf_bin = str(local_sf) if local_sf.exists() else (shutil.which("sf") or str(local_sf))
    if Path(sf_bin).exists():
        if not run_step(
            "Rust Static Design & Slice Audit (sf audit-design)",
            [sf_bin, "audit-design"],
            cwd=root_dir,
        ):
            success = False

    # 0.15 Trava de Integridade do Registro Central de UI e Não-Regressão AST (ADR-0024 Fase 2)
    xray_scanner = root_dir / "tools" / "scripts" / "design_xray_scanner.mjs"
    ui_registry = root_dir / "apps" / "web" / "src" / "components" / "ui" / "registry.json"
    if xray_scanner.exists() and ui_registry.exists() and (web_dir / "node_modules" / "@babel" / "parser").exists():
        if not run_step(
            "UI Registry & Anti-Regression Guard (design_xray_scanner.mjs)",
            ["node", str(xray_scanner), "--repo-root", str(root_dir), "--check-registry"],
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
            _safe_print(
                "\n[*] [Topology & Compose Guard] [AVISO] docker compose indisponível neste ambiente; verificação pulada.",
                flush=True,
            )

    def _run_backend_branch() -> bool:
        branch_ok = True
        _MYPY_CACHE_HOST_DIR.mkdir(parents=True, exist_ok=True)

        # 1. Exportação e Validação Estática do OpenAPI 3.1
        if scope["run_openapi"]:
            export_script = root_dir / "tools" / "scripts" / "export_openapi.py"
            if not run_step("OpenAPI Spec Export", [py_exec, str(export_script)], cwd=root_dir):
                branch_ok = False

        # 2. Testes de Integração do Backend + Ferramental
        run_pytest_backend = scope["run_backend_full"] or bool(scope["backend_slices"])
        pytest_targets: list[str] = []
        if not scope["run_backend_full"] and scope["backend_slices"]:
            pytest_targets = _filter_existing_backend_test_targets(api_dir, scope["backend_slices"])
            if not pytest_targets:
                run_pytest_backend = False

        xdist_args = ["-n", str(xdist_workers)] if has_xdist else []
        pytest_tail = ["-q", "-p", "no:cacheprovider"]

        if local_backend:
            if run_pytest_backend:
                backend_env = {**os.environ, "TEST_DATABASE_URL": test_db_url}
                if not run_step(
                    "Backend Integration Tests",
                    [py_exec, "-m", "pytest", *pytest_targets, *xdist_args, *pytest_tail],
                    cwd=api_dir,
                    env=backend_env,
                ):
                    branch_ok = False
            if scope["run_tooling"]:
                if not run_step(
                    "Tooling Tests",
                    [py_exec, "-m", "pytest", "tools/tests", *pytest_tail],
                    cwd=root_dir,
                ):
                    branch_ok = False
        elif api_container:
            if run_pytest_backend:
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
                        *pytest_targets,
                        *xdist_args,
                        *pytest_tail,
                    ],
                    cwd=root_dir,
                ):
                    branch_ok = False
            if scope["run_tooling"]:
                if not _run_container_tooling_tests(root_dir, api_container):
                    branch_ok = False
        elif api_image:
            if run_pytest_backend:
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
                        *pytest_targets,
                        *xdist_args,
                        *pytest_tail,
                    ],
                    cwd=root_dir,
                ):
                    branch_ok = False
            if scope["run_tooling"]:
                if not _run_ephemeral_tooling_tests(root_dir, api_image):
                    branch_ok = False
        else:
            _safe_print(
                "[FAIL] [Backend Integration Tests] Ambiente Python de backend indisponível (inicie o sandbox com deploy/local/sandbox.sh up).",
                flush=True,
            )
            branch_ok = False

        # 3. Validação de Migrações do Banco de Dados (Alembic SQL DDL Check)
        if scope["run_migrations"]:
            migrate_script = root_dir / "tools" / "scripts" / "migrate.py"
            if not run_step(
                "Database Migrations Validation",
                [py_exec, str(migrate_script), "sql", "--summary"],
                cwd=root_dir,
            ):
                branch_ok = False

        # 4. Linter e Checagem Estrita de Tipos do Backend (Ruff + Mypy com cache persistente)
        if scope["run_backend_checks"]:
            if local_backend:
                if not run_step("Backend Linter (Ruff)", [py_exec, "-m", "ruff", "check", "src"], cwd=api_dir):
                    branch_ok = False
                if not run_step(
                    "Backend Typecheck (Mypy)",
                    [py_exec, "-m", "mypy", "src", "--exclude", "/tests/", "--cache-dir", str(_MYPY_CACHE_HOST_DIR)],
                    cwd=api_dir,
                ):
                    branch_ok = False
            elif api_container:
                if not run_step(
                    "Backend Linter (Ruff)",
                    ["docker", "exec", "-w", "/app", api_container, "ruff", "check", "src"],
                    cwd=root_dir,
                ):
                    branch_ok = False
                if not run_step(
                    "Backend Typecheck (Mypy)",
                    [
                        "docker",
                        "exec",
                        "-w",
                        "/app",
                        api_container,
                        "mypy",
                        "src",
                        "--exclude",
                        "/tests/",
                        "--cache-dir",
                        "/tmp/.softforge_mypy_cache",
                    ],
                    cwd=root_dir,
                ):
                    branch_ok = False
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
                    branch_ok = False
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
                        "-v",
                        f"{_MYPY_CACHE_HOST_DIR}:/tmp/.mypy_cache:rw",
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
                    branch_ok = False

        return branch_ok

    def _run_frontend_checks() -> bool:
        checks_ok = True
        if not run_step(
            "Frontend Typecheck",
            ["npx", "tsc", "--noEmit", "--incremental", "--tsBuildInfoFile", str(_TSC_BUILDINFO_FILE)],
            cwd=web_dir,
        ):
            checks_ok = False
        if not run_step(
            "Frontend Linter (ESLint)",
            ["npm", "run", "lint", "--", "--cache", "--cache-location", str(_ESLINT_CACHE_FILE)],
            cwd=web_dir,
        ):
            checks_ok = False
        return checks_ok

    def _run_frontend_branch() -> bool:
        branch_ok = True
        if not (web_dir / "node_modules" / ".bin").exists():
            return True

        # Typecheck + ESLint rodam em paralelo ao Vitest (caminho crítico do verify — ZQW-9ZT).
        checks_pool = ThreadPoolExecutor(max_workers=1)
        fut_checks = checks_pool.submit(_run_frontend_checks) if scope["run_frontend_checks"] else None

        run_vitest = scope["run_frontend_full"] or bool(scope["frontend_targets"])
        vitest_targets: list[str] = []
        if not scope["run_frontend_full"] and scope["frontend_targets"]:
            vitest_targets = _filter_existing_frontend_test_targets(web_dir, scope["frontend_targets"])
            if not vitest_targets:
                run_vitest = False

        if run_vitest:
            vitest_cmd = ["npx", "vitest", "run", "--reporter=dot"]
            if vitest_targets:
                vitest_cmd.extend(["--passWithNoTests", *vitest_targets])
            if vitest_workers is not None:
                vitest_cmd.append(f"--maxWorkers={vitest_workers}")
            if not run_step("Frontend Tests (Vitest)", vitest_cmd, cwd=web_dir):
                branch_ok = False

        if fut_checks is not None and not fut_checks.result():
            branch_ok = False
        checks_pool.shutdown(wait=True)
        return branch_ok

    if parallel_branches:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_backend = pool.submit(_run_backend_branch)
            fut_frontend = pool.submit(_run_frontend_branch)
            if not fut_backend.result():
                success = False
            if not fut_frontend.result():
                success = False
    else:
        if run_backend_branch and not _run_backend_branch():
            success = False
        if run_frontend_branch and not _run_frontend_branch():
            success = False

    total_elapsed = time.monotonic() - t_total_start
    print("\n" + "=" * 65)
    if success:
        receipt_path = write_verify_receipt(
            root_dir,
            mode=effective_mode,
            test_db=_db_kind_from_url(test_db_url),
            duration_s=total_elapsed,
            summary=f"mode={effective_mode} db={_db_kind_from_url(test_db_url)} duration={total_elapsed:.1f}s",
        )
        print(f"[SUCESSO] TODOS OS GUARDRAILS FORAM ATENDIDOS COM SUCESSO! ({total_elapsed:.1f}s)")
        if receipt_path is not None:
            print(f"[recibo] Verificação registrada para commit HEAD limpo: {receipt_path}")
        print("=" * 65)
        sys.exit(0)
    else:
        print(f"[ALERTA] Foram detectadas falhas nas verificações de qualidade. ({total_elapsed:.1f}s)")
        print("=" * 65)
        sys.exit(1)


if __name__ == "__main__":
    main()
