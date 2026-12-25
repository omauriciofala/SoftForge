#!/usr/bin/env python3
"""Concilia o acervo do RDO antigo (`/var/repo/rdo.redepronta.com`) com o Hub (`stored_files`).

Sem flags apenas relata (nada é gravado). Ordem recomendada:
  cat tools/scripts/reconcile_rdo_legacy_files.py | docker exec -i softforge-prod-api python - --workspace-slug rdp
  cat tools/scripts/reconcile_rdo_legacy_files.py | docker exec -i softforge-prod-api python - --workspace-slug rdp --ingest --relink-md5

`--ingest` ingere no módulo RDO os arquivos ausentes do Hub, ligados à obra; `--relink-md5` religa as evidências
sem arquivo pelo MD5. Nenhum arquivo é apagado.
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


def _write_report_file(path: str, lines: list[str]) -> None:
    try:
        Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[AVISO] Relatório não gravado em {path}: {exc}", file=sys.stderr)


async def _run(args: argparse.Namespace) -> None:
    from sqlalchemy import select

    from src.core.database import AsyncSessionLocal
    from src.core.discovery import iter_slice_modules

    list(iter_slice_modules("models"))
    from src.slices.rdo.legacy_reconcile import reconcile_rdo_legacy
    from src.slices.workspaces.models import Workspace

    async with AsyncSessionLocal() as session:
        ws_id = (await session.execute(select(Workspace.id).where(Workspace.slug == args.workspace_slug))).scalar_one()
        report = await reconcile_rdo_legacy(
            session,
            ws_id,
            Path(args.root) if args.root else None,
            ingest=args.ingest,
            relink_md5=args.relink_md5,
        )
    # O resumo sai antes do arquivo: uma falha ao gravar o relatório não esconde o resultado
    print(json.dumps(report.as_dict(), ensure_ascii=False), flush=True)
    if args.report_file:
        lines = [f"arquivo\t{p}" for p in report.orphan_paths]
        lines += [f"evidencia\t{e}" for e in report.unresolved_evidence_ids]
        _write_report_file(args.report_file, lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Concilia o acervo do RDO antigo com o Hub.")
    parser.add_argument("--workspace-slug", default="rdp", help="Workspace do RDO (padrão: rdp).")
    parser.add_argument("--ingest", action="store_true", help="Ingere no Hub os arquivos ausentes, ligados à obra.")
    parser.add_argument("--relink-md5", action="store_true", help="Religa evidências sem arquivo pelo MD5.")
    parser.add_argument("--root", help="Raiz do acervo antigo (padrão: /var/repo/rdo.redepronta.com).")
    parser.add_argument("--report-file", help="Grava os arquivos fora do Hub e as evidências sem arquivo.")
    asyncio.run(_run(parser.parse_args()))


if __name__ == "__main__":
    main()
