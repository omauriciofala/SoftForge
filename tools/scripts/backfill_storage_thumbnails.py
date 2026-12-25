#!/usr/bin/env python3
"""Gera as miniaturas que faltam no disco para imagens e PDFs ainda com original local (`ADR-0022`).

Sem flags apenas relata (nada é gravado):
  cat tools/scripts/backfill_storage_thumbnails.py | docker exec -i softforge-prod-api python -
  cat tools/scripts/backfill_storage_thumbnails.py | docker exec -i softforge-prod-api python - --apply

Só lê o original local (`local` e `synced`); arquivos `cloud_only` ficam de fora e nada é baixado do Drive.
Nenhum arquivo é apagado.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

for cand in (Path("/app"), Path(__file__).resolve().parent.parent.parent / "apps" / "api"):
    if (cand / "src").is_dir() and str(cand) not in sys.path:
        sys.path.insert(0, str(cand))


async def _run(args: argparse.Namespace) -> None:
    from sqlalchemy import select

    from src.core.database import AsyncSessionLocal
    from src.core.discovery import iter_slice_modules

    list(iter_slice_modules("models"))
    from src.slices.storage.cloud_tier import backfill_missing_thumbnails
    from src.slices.workspaces.models import Workspace

    async with AsyncSessionLocal() as session:
        ws_id = None
        if args.workspace_slug:
            ws_id = (
                await session.execute(select(Workspace.id).where(Workspace.slug == args.workspace_slug))
            ).scalar_one()
        report = await backfill_missing_thumbnails(session, workspace_id=ws_id, apply=args.apply, limit=args.limit)
    print(json.dumps(report, ensure_ascii=False), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Gera miniaturas faltantes de imagens e PDFs com original local.")
    parser.add_argument("--apply", action="store_true", help="Gera e grava as miniaturas (sem a flag só relata).")
    parser.add_argument("--workspace-slug", help="Restringe a um workspace (padrão: todos).")
    parser.add_argument("--limit", type=int, default=0, help="Máximo de arquivos a processar (0 = todos).")
    asyncio.run(_run(parser.parse_args()))


if __name__ == "__main__":
    main()
