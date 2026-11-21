"""Sincroniza idempotentemente as tarefas autônomas (dev_tasks e dev_task_notes) do ambiente dev para prod."""

from __future__ import annotations

import json
import subprocess
import sys


def main() -> int:
    max_num_arg = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else None

    export_code = """
import asyncio, json
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from src.core.database import AsyncSessionLocal, discover_and_import_models
from src.slices.dev_tasks.mcp import resolve_target_workspace_id
from src.slices.dev_tasks.models import DevTask

async def main():
    discover_and_import_models()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, None)
        stmt = (
            select(DevTask)
            .where(DevTask.workspace_id == ws_id)
            .options(selectinload(DevTask.notes))
            .order_by(DevTask.task_number.asc())
        )
        res = await session.execute(stmt)
        tasks = res.scalars().all()
        out = []
        for t in tasks:
            out.append({
                "task_number": t.task_number,
                "code": t.code,
                "slice_name": t.slice_name,
                "title": t.title,
                "description": t.description,
                "task_type": t.task_type,
                "priority": t.priority,
                "status": t.status,
                "target_files": t.target_files or [],
                "acceptance_criteria": t.acceptance_criteria or [],
                "verification_command": t.verification_command,
                "verification_output": t.verification_output,
                "git_branch": t.git_branch,
                "assigned_agent": t.assigned_agent,
                "notes": [
                    {
                        "author": n.author,
                        "note_type": n.note_type,
                        "content": n.content,
                    }
                    for n in (t.notes or [])
                ],
            })
        print(json.dumps(out, ensure_ascii=False))

asyncio.run(main())
"""
    exp_res = subprocess.run(
        ["docker", "exec", "-i", "-w", "/app", "softforge-dev-api", "python", "-c", export_code],
        capture_output=True,
        text=True,
    )
    if exp_res.returncode != 0:
        print(f"Erro ao exportar dev_tasks do dev: {exp_res.stderr}", file=sys.stderr)
        return 1

    tasks = json.loads(exp_res.stdout.strip() or "[]")
    if max_num_arg is not None:
        tasks = [t for t in tasks if int(t["task_number"]) <= max_num_arg]

    import_code = """
import asyncio, json, sys
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from src.core.database import AsyncSessionLocal, discover_and_import_models
from src.slices.dev_tasks.mcp import resolve_target_workspace_id
from src.slices.dev_tasks.models import DevTask, DevTaskNote, generate_random_task_code

payload = json.loads(sys.stdin.read())

async def main():
    discover_and_import_models()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, None)
        stmt = (
            select(DevTask)
            .where(DevTask.workspace_id == ws_id)
            .options(selectinload(DevTask.notes))
        )
        res = await session.execute(stmt)
        existing_tasks = res.scalars().all()
        by_num = {t.task_number: t for t in existing_tasks}
        by_code = {t.code: t for t in existing_tasks if getattr(t, "code", None)}
        synced = 0
        for item in payload:
            num = int(item["task_number"])
            item_code = (item.get("code") or "").strip().upper() or None
            existing = by_code.get(item_code) if item_code else None
            if existing is None:
                existing = by_num.get(num)
            if existing is None:
                resolved_code = item_code or generate_random_task_code()
                while resolved_code in by_code:
                    resolved_code = generate_random_task_code()
                task = DevTask(
                    workspace_id=ws_id,
                    task_number=num,
                    code=resolved_code,
                    slice_name=item["slice_name"],
                    title=item["title"],
                    description=item["description"],
                    task_type=item["task_type"],
                    priority=item["priority"],
                    status=item["status"],
                    target_files=item["target_files"],
                    acceptance_criteria=item["acceptance_criteria"],
                    verification_command=item["verification_command"],
                    verification_output=item["verification_output"],
                    git_branch=item["git_branch"],
                    assigned_agent=item["assigned_agent"],
                )
                session.add(task)
                await session.flush()
                by_code[resolved_code] = task
                for n in item.get("notes", []):
                    session.add(
                        DevTaskNote(
                            task_id=task.id,
                            author=n["author"],
                            note_type=n["note_type"],
                            content=n["content"],
                        )
                    )
                synced += 1
            else:
                if item_code and item_code not in by_code:
                    existing.code = item_code
                    by_code[item_code] = existing
                existing.slice_name = item["slice_name"]
                existing.title = item["title"]
                existing.description = item["description"]
                existing.task_type = item["task_type"]
                existing.priority = item["priority"]
                existing.status = item["status"]
                existing.target_files = item["target_files"]
                existing.acceptance_criteria = item["acceptance_criteria"]
                existing.verification_command = item["verification_command"]
                existing.verification_output = item["verification_output"]
                existing.git_branch = item["git_branch"]
                existing.assigned_agent = item["assigned_agent"]
        await session.commit()
        print(f"Sincronizadas {synced} novas tarefas (total verificado: {len(payload)}) em softforge-prod-api.")

asyncio.run(main())
"""
    imp_res = subprocess.run(
        ["docker", "exec", "-i", "-w", "/app", "softforge-prod-api", "python", "-c", import_code],
        input=json.dumps(tasks, ensure_ascii=False),
        capture_output=True,
        text=True,
    )
    if imp_res.returncode != 0:
        print(f"Erro ao importar dev_tasks na prod: {imp_res.stderr}", file=sys.stderr)
        return 1

    print(imp_res.stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
