"""Confirma em lote tarefas em '1. Aberta · Rascunho' (`draft`) para '1. Aberta' (`new`).

Modo padrão é DRY-RUN (nenhuma escrita no banco). Passe `--apply` para confirmar.
Uso típico (após deploy da JQ9-L4U):
    python3 tools/scripts/confirm_existing_drafts.py
    python3 tools/scripts/confirm_existing_drafts.py --apply --author "Operador"
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent.parent
api_dir = root_dir / "apps" / "api"


def _detect_container(env_mode: str) -> str | None:
    env_container = os.environ.get("SOFTFORGE_API_CONTAINER", "").strip()
    if env_container:
        return env_container
    candidate = "softforge-dev-api" if env_mode == "dev" else "softforge-prod-api"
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
        return None
    return None


async def _run_local(workspace_id: str | None, author: str, apply: bool) -> int:
    from sqlalchemy import select

    from src.core.database import AsyncSessionLocal, Base, discover_and_import_models, engine
    from src.slices.dev_tasks.mcp import resolve_target_workspace_id
    from src.slices.dev_tasks.models import DevTask, DevTaskStatus
    from src.slices.dev_tasks.service import confirm_new_dev_task

    engine.echo = False
    discover_and_import_models()
    if "sqlite" in str(engine.url):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, workspace_id)
        stmt = (
            select(DevTask)
            .where(
                DevTask.workspace_id == ws_id,
                DevTask.parent_task_id.is_(None),
                DevTask.status == DevTaskStatus.DRAFT.value,
            )
            .order_by(DevTask.task_number.asc())
        )
        drafts = (await session.execute(stmt)).scalars().all()
        if not drafts:
            print("Nenhum rascunho raiz ('draft') encontrado neste workspace.")
            return 0

        mode_label = "APPLY" if apply else "DRY-RUN"
        print(f"[{mode_label}] {len(drafts)} rascunho(s) encontrado(s) no workspace {ws_id}:")
        for t in drafts:
            print(f"  - {t.formatted_number}: {t.title}")

        if not apply:
            print("Nenhuma alteração aplicada. Execute novamente com --apply para confirmar para 'new'.")
            return 0

        confirmed = 0
        for t in drafts:
            await confirm_new_dev_task(session, ws_id, t.id, author=author)
            confirmed += 1
        await session.commit()
        print(f"✅ {confirmed} rascunho(s) confirmado(s) para '1. Aberta' (new).")
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Confirma rascunhos existentes ('draft' -> 'new') em lote (dry-run por padrão)."
    )
    parser.add_argument("--apply", action="store_true", help="Efetiva a transição no banco.")
    parser.add_argument("--author", default="Operador", help="Autor registrado na nota de decisão.")
    parser.add_argument("--workspace-id", default=None, help="UUID do workspace (opcional).")
    parser.add_argument("--env", choices=["prod", "dev"], default="prod", help="Ambiente alvo.")
    return parser


def main() -> None:
    args = build_parser().parse_args()

    if not Path("/.dockerenv").exists() and os.getenv("TESTING") != "1" and shutil.which("docker"):
        container = _detect_container(args.env)
        if container:
            forwarded: list[str] = []
            if args.apply:
                forwarded.append("--apply")
            if args.author:
                forwarded.extend(["--author", args.author])
            if args.workspace_id:
                forwarded.extend(["--workspace-id", args.workspace_id])
            res = subprocess.run(
                ["docker", "exec", "-i", "-w", "/app", container, "python", "-"] + forwarded,
                input=Path(__file__).read_text(encoding="utf-8"),
                text=True,
            )
            sys.exit(res.returncode)

    if str(api_dir) not in sys.path:
        sys.path.insert(0, str(api_dir))

    sys.exit(asyncio.run(_run_local(args.workspace_id, args.author, args.apply)))


if __name__ == "__main__":
    main()
