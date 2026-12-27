#!/usr/bin/env python3
"""
tools/scripts/observador.py
CLI oficial da skill `/sf-observa`.
Executa a observação unificada (produção e guardrails),
persiste o relatório em `observer_reports` (visível em /auditoria/observador) e exibe
o resumo formatado no terminal.
"""
from __future__ import annotations

import os
import subprocess
import sys

API_CONTAINER = os.environ.get("SOFTFORGE_API_CONTAINER", "softforge-prod-api")

INNER_PY = r"""
import asyncio
import json
from sqlalchemy import select
from src.core.database import AsyncSessionLocal
from src.slices.workspaces.models import Workspace
from src.slices.audit.service import run_observer_scan
from src.slices.audit.schemas import ObserverReportResponse

async def main():
    async with AsyncSessionLocal() as session:
        ws = (await session.execute(select(Workspace).order_by(Workspace.created_at.asc()).limit(1))).scalar_one_or_none()
        ws_id = ws.id if ws else None
        report = await run_observer_scan(
            session=session,
            workspace_id=ws_id,
            triggered_by_email="cli",
            trigger_source="cli_skill",
        )
        data = ObserverReportResponse.model_validate(report).model_dump(mode="json")
        print(json.dumps(data, ensure_ascii=False))

asyncio.run(main())
"""


def main() -> int:
    proc = subprocess.run(
        ["docker", "exec", API_CONTAINER, "python3", "-c", INNER_PY],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        sys.stderr.write(f"Erro ao executar observador no container {API_CONTAINER}:\n{proc.stderr}\n")
        return proc.returncode

    lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip().startswith("{")]
    if not lines:
        print(proc.stdout)
        return 0

    import json

    rep = json.loads(lines[-1])
    print("=" * 72)
    print(f" 👁️  Observador do SoftForge — Status Geral: {rep['overall_status'].upper()}")
    print(f" 📅  Data/Hora: {rep['created_at']} | Origem: {rep['trigger_source']}")
    print("=" * 72)
    print(f" 1. PRODUÇÃO : {rep['summary_prod']}")
    print(f" 2. OBSERVAR : {rep['summary_observe']}")
    print(f" 3. GUARDRAILS: {rep['summary_dev']}")
    print("-" * 72)
    priorities = rep.get("priorities") or []
    if not priorities:
        print(" ✅ Nenhuma prioridade crítica ou alerta pendente.")
    else:
        print(f" 🎯 Prioridades Sugeridas ({len(priorities)}):")
        for idx, p in enumerate(priorities, start=1):
            print(f"    {idx}. [{p['severity'].upper()}] {p['title']} (slice: {p['suggested_slice']})")
            print(f"       {p['description']}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
