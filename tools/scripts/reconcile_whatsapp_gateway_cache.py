#!/usr/bin/env python3
"""Concilia o cache de mídias do gateway WhatsApp (`/var/repo/<dominio>/whatsapp/media`) com o acervo (`stored_files`).

Sem flags apenas relata (nada é gravado nem apagado). Ordem recomendada:
  docker exec -i softforge-prod-api python - < tools/scripts/reconcile_whatsapp_gateway_cache.py
  docker exec -i softforge-prod-api python - --ingest < tools/scripts/reconcile_whatsapp_gateway_cache.py
  docker exec -i softforge-prod-api python - --cleanup < tools/scripts/reconcile_whatsapp_gateway_cache.py

`--cleanup` só remove arquivos com SHA-256 confirmado no acervo, binário verificado e vínculo `conversa`.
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


def _write_report_file(path: str, kept_paths: list[str]) -> None:
    try:
        Path(path).write_text("\n".join(kept_paths) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[AVISO] Relatório de mantidos não gravado em {path}: {exc}", file=sys.stderr)


async def _run(args: argparse.Namespace) -> None:
    from src.core.database import AsyncSessionLocal
    from src.core.discovery import iter_slice_modules

    list(iter_slice_modules("models"))
    from src.slices.whatsapp.gateway_cache_reconcile import reconcile_gateway_cache

    roots = [Path(args.root)] if args.root else None
    async with AsyncSessionLocal() as session:
        report = await reconcile_gateway_cache(
            session, roots, ingest=args.ingest, cleanup=args.cleanup, min_age_days=args.min_age_days
        )
    # O resumo sai antes do arquivo: uma falha ao gravar o relatório não esconde o resultado
    print(json.dumps(report.as_dict(), ensure_ascii=False), flush=True)
    if args.report_file:
        _write_report_file(args.report_file, report.kept_paths)


def main() -> None:
    parser = argparse.ArgumentParser(description="Concilia o cache de mídias do gateway WhatsApp com o acervo.")
    parser.add_argument("--ingest", action="store_true", help="Ingere no acervo as mídias ausentes ou sem vínculo.")
    parser.add_argument("--cleanup", action="store_true", help="Remove do cache só as mídias confirmadas no acervo.")
    parser.add_argument("--root", help="Raiz do cache (padrão: descoberta por ambiente).")
    parser.add_argument("--report-file", help="Grava a lista de arquivos mantidos no cache.")
    parser.add_argument("--min-age-days", type=float, default=0, help="Ignora mídias mais novas que N dias.")
    args = parser.parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
