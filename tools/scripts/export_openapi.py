#!/usr/bin/env python3
"""Extrai estaticamente a especificação OpenAPI 3.1 da aplicação FastAPI (`apps/api/openapi.json`).

Quando executado no host Debian `agy1` sem `.venv` local (PEP 668), delega automaticamente
a geração do JSON ao container de desenvolvimento em execução (`softforge-dev-api` ou `<slug>-dev-api`).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

current_dir = Path(__file__).resolve().parent
project_root = current_dir.parent.parent
api_dir = project_root / "apps" / "api"
output_path = api_dir / "openapi.json"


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
                    ["docker", "exec", name, "python", "-c", "import fastapi, aiosqlite, pytest"],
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


def export_openapi() -> int:
    """Extrai estaticamente a especificação OpenAPI 3.1 para `apps/api/openapi.json`."""
    try:
        sys.path.insert(0, str(api_dir))
        os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
        os.environ["TESTING"] = "1"
        from src.main import app  # noqa: E402

        schema = app.openapi()
        output_path.write_text(
            json.dumps(schema, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"[OK] Especificacao OpenAPI 3.1 exportada com sucesso em: {output_path}")
        return 0
    except ModuleNotFoundError:
        container = _detect_dev_api_container(project_root)
        image = None if container else _detect_dev_api_image()
        if not container and not image:
            print(
                "[ERRO] Dependencias FastAPI ausentes no Python local e nenhum container/imagem sandbox-dev disponível.",
                file=sys.stderr,
            )
            return 1

        py_snippet = (
            "import json, os; "
            "os.environ['DATABASE_URL']='sqlite+aiosqlite:///:memory:'; "
            "os.environ['TESTING']='1'; "
            "from src.main import app; "
            "print(json.dumps(app.openapi(), indent=2, ensure_ascii=False))"
        )
        if container:
            docker_cmd = ["docker", "exec", "-w", "/app", container, "python", "-c", py_snippet]
            via_label = container
        else:
            assert image is not None
            user_args = ["-u", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
            docker_cmd = [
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
                "-c",
                py_snippet,
            ]
            via_label = f"imagem {image}"
        res = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if res.returncode != 0:
            print(res.stderr or res.stdout, file=sys.stderr)
            return res.returncode

        schema = json.loads(res.stdout)
        output_path.write_text(
            json.dumps(schema, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(
            f"[OK] Especificacao OpenAPI 3.1 exportada via {via_label} em: {output_path}"
        )
        return 0


if __name__ == "__main__":
    sys.exit(export_openapi())
