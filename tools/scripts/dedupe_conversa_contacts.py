"""Saneamento idempotente de contatos duplicados do Conversa por telefone BR equivalente.

Uso:
    python3 tools/scripts/dedupe_conversa_contacts.py --dry-run
    python3 tools/scripts/dedupe_conversa_contacts.py --apply [--workspace-id <UUID>]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

from sqlalchemy import select

REPO_ROOT = Path(__file__).resolve().parents[2]
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from src.core.database import AsyncSessionLocal  # noqa: E402
from src.slices.conversa.dedupe import dedupe_workspace_contacts  # noqa: E402
from src.slices.conversa.models import ConversaContact  # noqa: E402


async def _run_cli(apply: bool, workspace_id: str | None) -> int:
    async with AsyncSessionLocal() as session:
        if workspace_id:
            ws_ids = [uuid.UUID(workspace_id)]
        else:
            ws_ids = list(
                (
                    await session.scalars(select(ConversaContact.workspace_id).distinct())
                ).all()
            )
        for ws_id in ws_ids:
            summary = await dedupe_workspace_contacts(session, ws_id, apply=apply)
            print(
                f"[{ws_id}] grupos={summary['duplicate_groups']} "
                f"unificados={summary['merged_contacts']} apply={apply}"
            )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Unifica contatos duplicados do Conversa com telefone BR equivalente."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplica as unificações no banco (padrão é --dry-run).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Apenas simula e exibe os grupos duplicados encontrados (padrão).",
    )
    parser.add_argument("--workspace-id", default=None, help="Filtrar por UUID de workspace.")
    args = parser.parse_args()
    do_apply = bool(args.apply and not args.dry_run)
    raise SystemExit(asyncio.run(_run_cli(do_apply, args.workspace_id)))


if __name__ == "__main__":
    main()
