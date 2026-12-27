"""CLI para gestão de tarefas de desenvolvimento (DevTasks) no SoftForge.

Permite manipulação direta pelo desenvolvedor ou por agentes de IA via terminal,
conectando diretamente ao banco local (SQLite/PostgreSQL) sem depender do servidor FastAPI estar rodando.
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import AsyncSessionLocal, Base, discover_and_import_models, engine
from src.slices.dev_tasks.interview import evaluate_dev_task_readiness
from src.slices.dev_tasks.mcp import main as mcp_main
from src.slices.dev_tasks.mcp import resolve_target_workspace_id
from src.slices.dev_tasks.models import (
    DevTask,
    DevTaskNoteType,
    DevTaskPriority,
    DevTaskType,
    normalize_dev_task_status,
)
from src.slices.dev_tasks.schemas import (
    DevTaskApprove,
    DevTaskConsolidate,
    DevTaskCreate,
    DevTaskNoteCreate,
    DevTaskPlan,
    DevTaskPromoteRelease,
    DevTaskReopenInterview,
    DevTaskResponse,
    DevTaskReturn,
    DevTaskSubmit,
)
from src.slices.dev_tasks.service import (
    add_dev_task_note,
    approve_dev_task,
    claim_dev_task,
    complete_dev_task,
    confirm_new_dev_task,
    consolidate_dev_tasks,
    create_dev_task,
    fail_dev_task,
    list_dev_tasks,
    plan_dev_task,
    promote_release_tasks,
    reopen_interview_dev_task,
    resolve_dev_task_by_ref,
    resolve_project_ref_for_dev_task,
    return_dev_task,
    start_interview_dev_task,
    submit_dev_task,
)

logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy").setLevel(logging.WARNING)


async def init_db() -> None:
    engine.echo = False
    discover_and_import_models()
    if "sqlite" in settings.DATABASE_URL:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)


def _split_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _read_plan_markdown(plan_markdown: str | None, plan_file: str | None) -> str | None:
    if plan_markdown and plan_markdown.strip():
        return plan_markdown.strip()
    if plan_file:
        return Path(plan_file).read_text(encoding="utf-8").strip()
    return None


async def cmd_list(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        resolved_pid = None
        if getattr(args, "project", None):
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, args.project)
            if resolved_pid is None:
                if args.json:
                    print(json.dumps({"tasks": [], "total": 0}, indent=2, ensure_ascii=False))
                else:
                    print(f"\n📋 Nenhuma tarefa encontrada (projeto '{args.project}' não localizado).")
                await session.commit()
                return
        tasks, total = await list_dev_tasks(
            session=session,
            workspace_id=ws_id,
            status=args.status,
            priority=args.priority,
            slice_name=args.slice,
            task_type=args.task_type,
            project_id=resolved_pid,
            root_only=not args.include_subtasks,
            limit=args.limit,
        )
        if args.json:
            out = [
                {
                    "id": str(t.id),
                    "code": t.code,
                    "task_number": t.task_number,
                    "formatted_number": t.formatted_number,
                    "parent_task_id": str(t.parent_task_id) if t.parent_task_id else None,
                    "terminal_session_id": t.terminal_session_id,
                    "slice_name": t.slice_name,
                    "title": t.title,
                    "instruction": t.instruction,
                    "status": t.status,
                    "priority": t.priority,
                    "task_type": t.task_type,
                    "assigned_agent": t.assigned_agent,
                    "domain_target": t.domain_target,
                    "dev_commit_sha": t.dev_commit_sha,
                    "prod_version": t.prod_version,
                    "subtasks_total": t.subtasks_total,
                    "subtasks_completed": t.subtasks_completed,
                }
                for t in tasks
            ]
            print(json.dumps({"tasks": out, "total": total}, indent=2, ensure_ascii=False))
        else:
            print(f"\n📋 Tarefas Autônomas do Agente (Total: {total} | Workspace: {ws_id}):")
            print("=" * 80)
            if not tasks:
                print("  Nenhuma tarefa encontrada para os critérios selecionados.")
            for t in tasks:
                agent = f"[{t.assigned_agent}]" if t.assigned_agent else "[Não atribuído]"
                sub_tag = f" | Subtarefas: {t.subtasks_completed}/{t.subtasks_total}" if t.subtasks_total else ""
                print(
                    f"• {t.formatted_number} | [{t.status.upper()}] | Slice: {t.slice_name} | Tipo: {t.task_type} | Prioridade: {t.priority} | {agent}{sub_tag}"
                )
                print(f"  Título:    {t.title}")
                if t.instruction:
                    print(f"  Instrução: {t.instruction}")
                if t.verification_command:
                    print(f"  Verifica:  {t.verification_command}")
                print("-" * 80)
        await session.commit()


async def cmd_get(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        task = await resolve_dev_task_by_ref(session, ws_id, args.task_id)
        data = DevTaskResponse.model_validate(task).model_dump(mode="json")
        if args.json:
            print(json.dumps(data, indent=2, ensure_ascii=False))
        else:
            print(f"\n🔍 Detalhes da Tarefa {data['code']}: {data['title']}")
            print("=" * 80)
            print(
                f"Código:       {data['code']} (Nº legado: #{data['task_number']:03d} | ID: {data['id']})"
            )
            print(f"Slice:        {data['slice_name']}")
            print(f"Domínio:      {data.get('domain_target') or settings.default_domain}")
            if data.get("project_name"):
                slug_part = f" ({data['project_slug']})" if data.get("project_slug") else ""
                print(f"Projeto:      {data['project_name']}{slug_part}")
            print(f"Tipo:         {data['task_type']}")
            print(f"Prioridade:   {data['priority']}")
            print(f"Status:       {data['status'].upper()}")
            print(f"Agente:       {data['assigned_agent'] or 'Nenhum'}")
            if data.get("parent_task_id"):
                print(f"Tarefa-Mãe:   {data['parent_task_id']}")
            if data.get("dev_commit_sha"):
                print(f"Commit Dev:   {data['dev_commit_sha']}")
            if data.get("prod_version"):
                print(f"Versão Prod:  {data['prod_version']}")
            print(f"Branch:       {data['git_branch'] or 'N/A'}")
            print(f"Instrução:    {data['instruction'] or data['description'] or 'Sem instrução'}")
            if data.get("interview_summary"):
                print("\nCompilação da Entrevista:\n" + data["interview_summary"])
            if data.get("plan_markdown"):
                print("\nPlano de Execução:\n" + data["plan_markdown"])
            if data.get("execution_prompt"):
                print("\nPrompt de Execução Curado:\n" + data["execution_prompt"])
            if data["target_files"]:
                print(f"Arquivos:     {', '.join(data['target_files'])}")
            if data["acceptance_criteria"]:
                print("Critérios de Aceite:")
                for c in data["acceptance_criteria"]:
                    print(f"  - [ ] {c}")
            if data["verification_command"]:
                print(f"Verificação:  {data['verification_command']}")
            if data.get("subtasks"):
                print(f"\nSubtarefas ({data['subtasks_completed']}/{data['subtasks_total']}):")
                for sub in data["subtasks"]:
                    print(f"  - {sub['code']} [{sub['status'].upper()}] {sub['title']} ({sub.get('assigned_agent') or 'sem agente'})")
            if data["notes"]:
                print("\nNotas e Progresso:")
                for n in data["notes"]:
                    print(f"  [{n['created_at'][:19]}] {n['author']} ({n['note_type']}): {n['content']}")
            print("=" * 80)
        await session.commit()


async def cmd_create(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        target_files = _split_csv(args.target_files)
        criteria = _split_csv(args.criteria)
        instruction_text = args.instruction if args.instruction is not None else args.description
        plan_md = _read_plan_markdown(args.plan_markdown, args.plan_file)
        resolved_pid = None
        if getattr(args, "project", None):
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, args.project)
            if resolved_pid is None:
                print(f"❌ Projeto '{args.project}' não encontrado no workspace.", file=sys.stderr)
                sys.exit(1)

        create_payload: dict[str, object] = {
            "title": args.title,
            "instruction": instruction_text,
            "description": instruction_text,
            "slice_name": args.slice,
            "project_id": resolved_pid,
            "parent_task_id": args.parent,
            "task_type": DevTaskType(args.task_type),
            "priority": DevTaskPriority(args.priority),
            "execution_mode": getattr(args, "mode", "full") or "full",
            "solicitation_refs": _split_csv(getattr(args, "solicitations", None)),
            "target_files": target_files,
            "acceptance_criteria": criteria,
            "verification_command": args.verify_cmd,
            "interview_summary": args.interview_summary,
            "plan_markdown": plan_md,
            "initial_status": args.initial_status,
            "git_branch": args.branch,
            "assigned_agent": args.agent,
            "code": args.code,
        }
        if args.domain:
            create_payload["domain_target"] = args.domain
        req = DevTaskCreate(**create_payload)  # type: ignore[arg-type]
        task = await create_dev_task(session, ws_id, req)
        await session.commit()
        if args.json:
            print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
        else:
            print(f"✨ Tarefa {task.code} criada com sucesso! Status: {task.status}")
            print(f"Código: {task.code} (ID: {task.id})")
            print(f"Slice:  {task.slice_name} | Tipo: {task.task_type} | Prioridade: {task.priority}")
            print(f"Título: {task.title}")


async def cmd_confirm(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        try:
            task = await confirm_new_dev_task(
                session,
                ws_id,
                args.task_id,
                author=args.author or "Operador",
            )
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"✅ Tarefa {task.code} confirmada em '1. Aberta' ({task.status}).")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao confirmar tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_interview(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        try:
            task = await start_interview_dev_task(
                session,
                ws_id,
                args.task_id,
                author=args.author or "antigravity",
            )
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"🎙️ Tarefa {task.code} movida para '2. Entrevista' ({task.status}).")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao iniciar entrevista: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_reopen_interview(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        req = DevTaskReopenInterview(reason=args.reason, author=args.author)
        try:
            task = await reopen_interview_dev_task(session, ws_id, args.task_id, req)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"↩️ Tarefa {task.formatted_number} retornada para '2. Entrevista' ({task.status}).")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao reabrir entrevista: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_plan(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        plan_md = _read_plan_markdown(args.plan_markdown, args.plan_file)
        if not plan_md:
            print("❌ Informe --plan-markdown ou --plan-file.", file=sys.stderr)
            sys.exit(1)
        resolved_pid = None
        if getattr(args, "project", None):
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, args.project)
            if resolved_pid is None:
                print(f"❌ Projeto '{args.project}' não encontrado no workspace.", file=sys.stderr)
                sys.exit(1)
        req = DevTaskPlan(
            plan_markdown=plan_md,
            target_files=_split_csv(args.target_files),
            acceptance_criteria=_split_csv(args.criteria),
            verification_command=args.verify_cmd,
            interview_summary=args.interview_summary,
            instruction=args.instruction,
            project_id=resolved_pid,
            domain_target=args.domain,
            author=args.author,
        )
        try:
            task = await plan_dev_task(session, ws_id, args.task_id, req)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"🗂️ Tarefa {task.code} movida para '3. Plano' ({task.status}). Aguardando: executar {task.code}")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao registrar plano: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_consolidate(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        sources = _split_csv(args.sources)
        plan_md = _read_plan_markdown(args.plan_markdown, args.plan_file)
        if not plan_md:
            print("❌ Informe --plan-markdown ou --plan-file.", file=sys.stderr)
            sys.exit(1)
        resolved_pid = None
        if getattr(args, "project", None):
            resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, args.project)
            if resolved_pid is None:
                print(f"❌ Projeto '{args.project}' não encontrado no workspace.", file=sys.stderr)
                sys.exit(1)
        instruction_text = args.instruction if args.instruction is not None else args.description
        try:
            req = DevTaskConsolidate(
                source_task_ids=sources,
                title=args.title,
                instruction=instruction_text,
                description=instruction_text,
                slice_name=args.slice,
                task_type=DevTaskType(args.task_type),
                priority=DevTaskPriority(args.priority),
                plan_markdown=plan_md,
                target_files=_split_csv(args.target_files),
                acceptance_criteria=_split_csv(args.criteria),
                verification_command=args.verify_cmd,
                interview_summary=args.interview_summary,
                execution_prompt=args.execution_prompt,
                project_id=resolved_pid,
                domain_target=args.domain,
                git_branch=args.branch,
                assigned_agent=args.agent,
                author=args.author,
            )
            task = await consolidate_dev_tasks(session, ws_id, req)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                sub_codes = ", ".join(s.formatted_number for s in (task.subtasks or []))
                print(f"🗂️ Tarefa-Mãe consolidada {task.code} criada em '3. Plano' ({task.status}).")
                print(f"Subtarefas ({task.subtasks_total}): {sub_codes}")
                print(f"Aguardando: executar {task.code}")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao consolidar tarefas: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_claim(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        try:
            task = await claim_dev_task(session, ws_id, args.task_id, args.agent)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"🤖 Tarefa {task.code} ({task.id}) assumida com sucesso pelo agente '{args.agent}'. Status: in_progress")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao assumir tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_note(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        req = DevTaskNoteCreate(
            author=args.author,
            note_type=DevTaskNoteType(args.type),
            content=args.content,
        )
        note = await add_dev_task_note(session, ws_id, args.task_id, req)
        await session.commit()
        print(f"📝 Anotação (ID: {note.id}) adicionada com sucesso à tarefa {args.task_id}.")


async def cmd_submit(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        execute_verification = not args.no_verify
        req = DevTaskSubmit(
            summary=args.summary,
            delivery_summary=args.summary,
            dev_commit_sha=args.commit,
            execute_verification=execute_verification,
        )
        try:
            task = await submit_dev_task(session=session, workspace_id=ws_id, task_id=args.task_id, req=req)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"🚀 Tarefa {task.formatted_number} ({task.id}) entregue! Status atual: {task.status}")
        except Exception as exc:
            await session.commit()
            print(f"❌ Falha ao enviar tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_approve(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        req = DevTaskApprove(
            prod_version=args.version,
            note=args.note,
            author=args.author,
        )
        try:
            task = await approve_dev_task(session, ws_id, args.task_id, req)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"✅ Tarefa {task.formatted_number} aprovada em homologação! Status: {task.status}")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao aprovar tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_return(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        req = DevTaskReturn(reason=args.reason, author=args.author)
        try:
            task = await return_dev_task(session, ws_id, args.task_id, req)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"↩️ Tarefa {task.formatted_number} devolvida para '3. Plano' ({task.status}).")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao devolver tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_promote_release(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        req = DevTaskPromoteRelease(
            domain_target=args.domain,
            prod_version=args.version,
            commit_shas=_split_csv(args.commits) or None,
            author=args.author,
        )
        promoted = await promote_release_tasks(session, ws_id, req)
        await session.commit()
        if args.json:
            payload = {
                "promoted_count": len(promoted),
                "promoted_codes": [t.code for t in promoted],
                "items": [DevTaskResponse.model_validate(t).model_dump(mode="json") for t in promoted],
            }
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            codes = ", ".join(t.code for t in promoted) if promoted else "(nenhuma)"
            print(f"🏁 Release {args.version} ({args.domain}): {len(promoted)} tarefa(s) concluída(s): {codes}")


async def cmd_complete(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        execute_verification = not args.no_verify

        print(f"⏳ Finalizando tarefa {args.task_id} (Verificação estrita: {execute_verification})...")
        try:
            task = await complete_dev_task(
                session=session,
                workspace_id=ws_id,
                task_id=args.task_id,
                summary=args.summary,
                execute_verification=execute_verification,
                dev_commit_sha=args.commit,
            )
            await session.commit()
            print(f"✅ Tarefa {task.formatted_number} ({task.id}) atualizada com sucesso! Status: {task.status}")
        except Exception as exc:
            await session.commit()
            print(f"❌ Falha ao concluir tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_fail(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        task = await fail_dev_task(
            session=session,
            workspace_id=ws_id,
            task_id=args.task_id,
            reason=args.reason,
            is_blocked=args.blocked,
            blocker_details=args.details,
        )
        await session.commit()
        status_label = "BLOCKED" if args.blocked else "FAILED"
        print(f"⚠️ Tarefa {task.formatted_number} ({task.id}) marcada como {status_label}. Motivo: {args.reason}")


async def recalc_readiness_for_workspace(
    session: AsyncSession,
    workspace_id: Any,
    *,
    stages: list[str],
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Recalcula `self_evaluation` das tarefas-raiz nos estágios selecionados sem nova migração."""
    normalized_stages: list[str] = []
    for raw in stages:
        norm = normalize_dev_task_status(raw)
        if norm and norm not in normalized_stages:
            normalized_stages.append(norm)
    if not normalized_stages:
        normalized_stages = ["interview", "planned", "blocked", "review"]

    stmt = (
        select(DevTask)
        .where(
            DevTask.workspace_id == workspace_id,
            DevTask.parent_task_id.is_(None),
            DevTask.status.in_(normalized_stages),
        )
        .order_by(DevTask.task_number.asc())
    )
    tasks = list((await session.scalars(stmt)).all())
    results: list[dict[str, Any]] = []

    for t in tasks:
        prev_eval = t.self_evaluation if isinstance(t.self_evaluation, dict) else None
        prev_score = prev_eval.get("score") if prev_eval else None
        prev_readiness = prev_eval.get("readiness") if prev_eval else None
        prev_open_q = (
            list(prev_eval.get("open_questions") or [])
            if prev_eval and isinstance(prev_eval.get("open_questions"), list)
            else []
        )

        new_eval = evaluate_dev_task_readiness(
            title=t.title,
            instruction=t.description,
            interview_summary=t.interview_summary,
            plan_markdown=t.plan_markdown,
            target_files=t.target_files,
            acceptance_criteria=t.acceptance_criteria,
            verification_command=t.verification_command,
            execution_prompt=t.execution_prompt,
        )
        changed = (
            prev_eval is None
            or prev_score != new_eval.score
            or prev_readiness != new_eval.readiness
            or prev_open_q != new_eval.open_questions
        )
        if changed and not dry_run:
            t.self_evaluation = new_eval.model_dump(mode="json")

        results.append(
            {
                "id": str(t.id),
                "code": t.code,
                "status": t.status,
                "changed": changed,
                "before": {
                    "score": prev_score,
                    "readiness": prev_readiness,
                    "open_questions": prev_open_q,
                },
                "after": {
                    "score": new_eval.score,
                    "readiness": new_eval.readiness,
                    "open_questions": list(new_eval.open_questions),
                },
            }
        )

    if not dry_run:
        await session.flush()

    return results


async def cmd_recalc_readiness(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        stages = _split_csv(args.stages) or ["interview", "planned", "blocked", "review"]
        report = await recalc_readiness_for_workspace(
            session,
            ws_id,
            stages=stages,
            dry_run=bool(args.dry_run),
        )
        if not args.dry_run:
            await session.commit()

        changed_count = sum(1 for item in report if item["changed"])
        if args.json:
            print(
                json.dumps(
                    {
                        "workspace_id": str(ws_id),
                        "dry_run": bool(args.dry_run),
                        "total_checked": len(report),
                        "changed_count": changed_count,
                        "items": report,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return

        prefix = "[DRY-RUN] " if args.dry_run else ""
        print(
            f"\n🔄 {prefix}recalc-readiness (Workspace: {ws_id} | Verificadas: {len(report)} | Alteradas: {changed_count})"
        )
        for item in report:
            marker = "*" if item["changed"] else "="
            b = item["before"]
            a = item["after"]
            print(
                f"  {marker} {item['code']} [{item['status']}] "
                f"score {b['score']}->{a['score']} | "
                f"readiness {b['readiness']}->{a['readiness']} | "
                f"perguntas {len(b['open_questions'])}->{len(a['open_questions'])}"
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dev_tasks",
        description="SoftForge DevTasks — Gestor de tarefas autônomas para agentes de IA",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    p_list = subparsers.add_parser("list", help="Listar tarefas autônomas do agente")
    p_list.add_argument(
        "--status",
        choices=[
            "new",
            "aberta",
            "abertas",
            "nova",
            "draft",
            "rascunho",
            "interview",
            "planned",
            "todo",
            "in_progress",
            "review",
            "homologation",
            "completed",
            "failed",
            "blocked",
            "cancelled",
        ],
    )
    p_list.add_argument("--priority", choices=["low", "medium", "high", "urgent"])
    p_list.add_argument("--slice", help="Filtrar por fatia vertical (ex: storage, auth, design_system)")
    p_list.add_argument("--project", help="Filtrar por UUID, slug ou domínio do projeto")
    p_list.add_argument("--task-type", choices=["feature", "bugfix", "refactor", "test", "doc", "chore"])
    p_list.add_argument("--include-subtasks", "--all-levels", dest="include_subtasks", action="store_true")
    p_list.add_argument("--limit", type=int, default=20)
    p_list.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_list.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # get
    p_get = subparsers.add_parser("get", help="Obter detalhes de uma tarefa pelo código (K7M-9P2), número legado (#001 / 1) ou UUID")
    p_get.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_get.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_get.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # create
    p_create = subparsers.add_parser("create", help="Criar tarefa-raiz ('draft' ou 'new' em 1. Aberta) ou subtarefa ('planned')")
    p_create.add_argument("--title", required=True, help="Título conciso da tarefa")
    p_create.add_argument("--instruction", help="Instrução detalhada para o agente executar a tarefa")
    p_create.add_argument("--description", help="Alias para --instruction")
    p_create.add_argument("--slice", default="core", help="Fatia vertical alvo")
    p_create.add_argument("--parent", help="Código XXX-XXX ou UUID da Tarefa-Mãe (subtarefa)")
    p_create.add_argument("--task-type", "--type", dest="task_type", default="feature", choices=["feature", "bugfix", "refactor", "test", "doc", "chore"])
    p_create.add_argument("--priority", default="medium", choices=["low", "medium", "high", "urgent"])
    p_create.add_argument("--mode", default="full", choices=["full", "express"], help="Via de execução: full (Completa) ou express (Expressa)")
    p_create.add_argument("--solicitations", help="Códigos SOL-XXXX vinculados (separados por vírgula)")
    p_create.add_argument("--target-files", "--files", dest="target_files", help="Arquivos separados por vírgula")
    p_create.add_argument("--criteria", help="Critérios de aceite separados por vírgula")
    p_create.add_argument("--verify-cmd", help="Comando técnico de verificação")
    p_create.add_argument("--interview-summary", help="Resumo da entrevista (/grill-me)")
    p_create.add_argument("--plan-markdown", help="Plano técnico completo em Markdown")
    p_create.add_argument("--plan-file", help="Caminho de arquivo Markdown para preencher plan_markdown")
    p_create.add_argument("--project", help="UUID, slug ou domínio do projeto vinculado")
    p_create.add_argument("--domain", default=None, help="Domínio alvo no servidor")
    p_create.add_argument("--initial-status", choices=["draft", "new"])
    p_create.add_argument("--branch", help="Nome da branch git")
    p_create.add_argument("--agent", default="antigravity", help="Nome do agente alocado")
    p_create.add_argument("--code", help="Código XXX-XXX opcional")
    p_create.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_create.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # confirm
    p_confirm = subparsers.add_parser("confirm", help="Confirmar proposta em '1. Aberta · Rascunho' (draft) para '1. Aberta' (new)")
    p_confirm.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_confirm.add_argument("--author", default="Operador", help="Autor da confirmação")
    p_confirm.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_confirm.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # interview
    p_interview = subparsers.add_parser("interview", help="Mover tarefa confirmada de '1. Aberta' (new) para '2. Entrevista'")
    p_interview.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_interview.add_argument("--author", default="antigravity", help="Autor da transição")
    p_interview.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_interview.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # reopen-interview
    p_reopen = subparsers.add_parser("reopen-interview", help="Reabrir '2. Entrevista' a partir de '3. Plano' preservando o plano")
    p_reopen.add_argument("task_id", help="Código da tarefa")
    p_reopen.add_argument("--reason", required=True, help="Motivo obrigatório para reabrir a entrevista")
    p_reopen.add_argument("--author", default="Operador")
    p_reopen.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_reopen.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # plan
    p_plan = subparsers.add_parser("plan", help="Fechar contrato completo em '2. Entrevista' e mover tarefa para '3. Plano'")
    p_plan.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_plan.add_argument("--plan-markdown", help="Plano técnico em Markdown")
    p_plan.add_argument("--plan-file", help="Arquivo Markdown contendo o plano")
    p_plan.add_argument("--target-files", "--files", dest="target_files", required=True, help="Arquivos-alvo separados por vírgula")
    p_plan.add_argument("--criteria", required=True, help="Critérios de aceite separados por vírgula")
    p_plan.add_argument("--verify-cmd", required=True, help="Comando de verificação determinística")
    p_plan.add_argument("--interview-summary", help="Resumo da entrevista")
    p_plan.add_argument("--instruction", help="Instrução consolidada de execução")
    p_plan.add_argument("--project", help="UUID, slug ou domínio do projeto vinculado")
    p_plan.add_argument("--domain", help="Domínio alvo")
    p_plan.add_argument("--author", default="antigravity", help="Autor do plano")
    p_plan.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_plan.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # consolidate
    p_cons = subparsers.add_parser(
        "consolidate",
        help="Consolidar >=2 tarefas abertas/em entrevista em 1 nova Tarefa-Mãe guarda-chuva em '3. Plano'",
    )
    p_cons.add_argument("--sources", required=True, help="Códigos XXX-XXX, números ou UUIDs separados por vírgula")
    p_cons.add_argument("--title", required=True, help="Título consolidado da Tarefa-Mãe")
    p_cons.add_argument("--plan-markdown", help="Plano técnico consolidado em Markdown")
    p_cons.add_argument("--plan-file", help="Arquivo Markdown contendo o plano")
    p_cons.add_argument("--target-files", "--files", dest="target_files", required=True, help="Arquivos-alvo separados por vírgula")
    p_cons.add_argument("--criteria", required=True, help="Critérios de aceite separados por vírgula")
    p_cons.add_argument("--verify-cmd", required=True, help="Comando de verificação determinística")
    p_cons.add_argument("--slice", default="core", help="Fatia vertical principal")
    p_cons.add_argument("--task-type", "--type", dest="task_type", default="feature", choices=["feature", "bugfix", "refactor", "test", "doc", "chore"])
    p_cons.add_argument("--priority", default="medium", choices=["low", "medium", "high", "urgent"])
    p_cons.add_argument("--instruction", help="Instrução consolidada da Tarefa-Mãe")
    p_cons.add_argument("--description", help="Alias para --instruction")
    p_cons.add_argument("--interview-summary", help="Resumo da entrevista consolidada")
    p_cons.add_argument("--execution-prompt", help="Prompt de execução curado opcional")
    p_cons.add_argument("--project", help="UUID, slug ou domínio do projeto vinculado")
    p_cons.add_argument("--domain", default=None, help="Domínio alvo")
    p_cons.add_argument("--branch", help="Branch git opcional")
    p_cons.add_argument("--agent", default="antigravity", help="Agente alocado")
    p_cons.add_argument("--author", default="antigravity", help="Autor da consolidação")
    p_cons.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_cons.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # claim
    p_claim = subparsers.add_parser("claim", help="Agente assume a tarefa em '3. Plano' (inicia '4. Em Execução')")
    p_claim.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_claim.add_argument("--agent", default="antigravity", help="Nome do agente")
    p_claim.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_claim.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # note
    p_note = subparsers.add_parser("note", help="Adicionar nota de progresso à tarefa")
    p_note.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_note.add_argument("--content", required=True, help="Texto da nota")
    p_note.add_argument("--author", default="agent", help="Autor da nota")
    p_note.add_argument("--type", default="progress", choices=["progress", "decision", "blocker", "verification", "homologation"])
    p_note.add_argument("--workspace-id", help="UUID do workspace (opcional)")

    # submit
    p_submit = subparsers.add_parser("submit", help="Entregar tarefa após guardrail (subtarefa -> completed; mãe -> 5. Homologação)")
    p_submit.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_submit.add_argument("--summary", "--note", dest="summary", required=True, help="Resumo técnico da entrega")
    p_submit.add_argument("--commit", dest="commit", help="SHA do commit na branch dev")
    p_submit.add_argument("--no-verify", "--skip-verify", dest="no_verify", action="store_true", help="Pular execução do comando de verificação")
    p_submit.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_submit.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # approve
    p_approve = subparsers.add_parser("approve", help="Aprovar tarefa em '5. Homologação' para '6. Concluída'")
    p_approve.add_argument("task_id", help="Código da tarefa")
    p_approve.add_argument("--version", help="Versão SemVer de produção opcional")
    p_approve.add_argument("--note", help="Nota de homologação")
    p_approve.add_argument("--author", default="Operador")
    p_approve.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_approve.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # return
    p_return = subparsers.add_parser("return", help="Devolver tarefa de '5. Homologação' para '3. Plano'")
    p_return.add_argument("task_id", help="Código da tarefa")
    p_return.add_argument("--reason", required=True, help="Motivo da devolução")
    p_return.add_argument("--author", default="Operador")
    p_return.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_return.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # promote-release
    p_promote = subparsers.add_parser("promote-release", help="Promover tarefas homologadas para '6. Concluída' em produção")
    p_promote.add_argument("--domain", default=settings.default_domain)
    p_promote.add_argument("--version", required=True, help="Versão SemVer publicada (ex: v1.1.18)")
    p_promote.add_argument("--commits", help="Lista de SHAs separados por vírgula (opcional)")
    p_promote.add_argument("--author", default="atualizar-producao")
    p_promote.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_promote.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # complete (retrocompatibilidade)
    p_complete = subparsers.add_parser("complete", help="Concluir subtarefa ou enviar Tarefa-Mãe para homologação")
    p_complete.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_complete.add_argument("--summary", "--note", dest="summary", required=True, help="Resumo da entrega")
    p_complete.add_argument("--commit", dest="commit", help="SHA do commit na branch dev (opcional)")
    p_complete.add_argument("--no-verify", "--skip-verify", dest="no_verify", action="store_true", help="Pular execução do comando de verificação")
    p_complete.add_argument("--workspace-id", help="UUID do workspace (opcional)")

    # fail
    p_fail = subparsers.add_parser("fail", help="Reportar falha ou bloqueio na tarefa")
    p_fail.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2), número legado (#001) ou UUID")
    p_fail.add_argument("--reason", required=True, help="Motivo da falha ou bloqueio")
    p_fail.add_argument("--blocked", action="store_true", help="Marcar como 'blocked' em vez de 'failed'")
    p_fail.add_argument("--details", help="Detalhes técnicos ou stack trace")
    p_fail.add_argument("--workspace-id", help="UUID do workspace (opcional)")

    # recalc-readiness
    p_recalc = subparsers.add_parser(
        "recalc-readiness",
        help="Recalcula self_evaluation nas tarefas nos estágios selecionados (backfill)",
    )
    p_recalc.add_argument(
        "--stages",
        default="interview,planned,blocked,review",
        help="Estágios separados por vírgula (padrão: interview,planned,blocked,review)",
    )
    p_recalc.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula recálculo sem persistir no banco",
    )
    p_recalc.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_recalc.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # escalate
    p_esc = subparsers.add_parser("escalate", help="Promover Tarefa Expressa para Via Completa (2. Entrevista)")
    p_esc.add_argument("task_id", help="Código da tarefa (ex: K7M-9P2) ou UUID")
    p_esc.add_argument("--reason", required=True, help="Motivo da promoção para Via Completa")
    p_esc.add_argument("--author", default="antigravity", help="Autor da promoção")
    p_esc.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_esc.add_argument("--json", action="store_true", help="Saída em formato JSON")

    # solicitation
    p_sol = subparsers.add_parser("solicitation", help="Gerenciar Solicitações (Issues SOL-XXXX)")
    sol_sub = p_sol.add_subparsers(dest="sol_action", required=True)

    p_sol_list = sol_sub.add_parser("list", help="Listar Solicitações")
    p_sol_list.add_argument("--status", choices=["aberta", "em_discussao", "convertida", "fechada", "todas"])
    p_sol_list.add_argument("--project", help="UUID, slug ou domínio do projeto")
    p_sol_list.add_argument("--label", help="Slug da etiqueta")
    p_sol_list.add_argument("--search", help="Termo de busca")
    p_sol_list.add_argument("--limit", type=int, default=30)
    p_sol_list.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_sol_list.add_argument("--json", action="store_true")

    p_sol_get = sol_sub.add_parser("get", help="Ver detalhes e thread de uma Solicitação")
    p_sol_get.add_argument("ref", help="Código SOL-0001 ou UUID")
    p_sol_get.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_sol_get.add_argument("--json", action="store_true")

    p_sol_create = sol_sub.add_parser("create", help="Criar nova Solicitação")
    p_sol_create.add_argument("--title", required=True)
    p_sol_create.add_argument("--body", default="")
    p_sol_create.add_argument("--project", required=True, help="UUID, slug ou domínio do projeto")
    p_sol_create.add_argument("--labels", help="Slugs de etiquetas separados por vírgula")
    p_sol_create.add_argument("--author", default="antigravity")
    p_sol_create.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_sol_create.add_argument("--json", action="store_true")

    p_sol_comment = sol_sub.add_parser("comment", help="Comentar na thread de uma Solicitação")
    p_sol_comment.add_argument("ref", help="Código SOL-0001 ou UUID")
    p_sol_comment.add_argument("--content", required=True)
    p_sol_comment.add_argument("--author-type", default="agent", choices=["agent", "human"])
    p_sol_comment.add_argument("--author", default="antigravity")
    p_sol_comment.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_sol_comment.add_argument("--json", action="store_true")

    p_sol_convert = sol_sub.add_parser("convert", help="Converter Solicitação em Tarefa Expressa ou Completa")
    p_sol_convert.add_argument("ref", help="Código SOL-0001 ou UUID")
    p_sol_convert.add_argument("--mode", default="express", choices=["express", "full"])
    p_sol_convert.add_argument("--title")
    p_sol_convert.add_argument("--instruction")
    p_sol_convert.add_argument("--slice", default="core")
    p_sol_convert.add_argument("--task-type", default="feature", choices=["feature", "bugfix", "refactor", "test", "doc", "chore"])
    p_sol_convert.add_argument("--priority", default="medium", choices=["low", "medium", "high", "urgent"])
    p_sol_convert.add_argument("--verify-cmd")
    p_sol_convert.add_argument("--author", default="antigravity")
    p_sol_convert.add_argument("--workspace-id", help="UUID do workspace (opcional)")
    p_sol_convert.add_argument("--json", action="store_true")

    # mcp
    subparsers.add_parser("mcp", help="Executar servidor MCP JSON-RPC 2.0 sobre stdio")

    return parser


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = build_parser()
    args = parser.parse_args()

    if args.command == "mcp":
        mcp_main()
    elif args.command == "list":
        asyncio.run(cmd_list(args))
    elif args.command == "get":
        asyncio.run(cmd_get(args))
    elif args.command == "create":
        asyncio.run(cmd_create(args))
    elif args.command == "confirm":
        asyncio.run(cmd_confirm(args))
    elif args.command == "interview":
        asyncio.run(cmd_interview(args))
    elif args.command == "reopen-interview":
        asyncio.run(cmd_reopen_interview(args))
    elif args.command == "plan":
        asyncio.run(cmd_plan(args))
    elif args.command == "consolidate":
        asyncio.run(cmd_consolidate(args))
    elif args.command == "claim":
        asyncio.run(cmd_claim(args))
    elif args.command == "note":
        asyncio.run(cmd_note(args))
    elif args.command == "submit":
        asyncio.run(cmd_submit(args))
    elif args.command == "approve":
        asyncio.run(cmd_approve(args))
    elif args.command == "return":
        asyncio.run(cmd_return(args))
    elif args.command == "promote-release":
        asyncio.run(cmd_promote_release(args))
    elif args.command == "complete":
        asyncio.run(cmd_complete(args))
    elif args.command == "fail":
        asyncio.run(cmd_fail(args))
    elif args.command == "recalc-readiness":
        asyncio.run(cmd_recalc_readiness(args))
    elif args.command == "escalate":
        asyncio.run(cmd_escalate(args))
    elif args.command == "solicitation":
        asyncio.run(cmd_solicitation(args))


async def cmd_escalate(args: argparse.Namespace) -> None:
    from src.slices.dev_tasks.service import escalate_dev_task

    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        try:
            task = await escalate_dev_task(session, ws_id, args.task_id, reason=args.reason, author=args.author)
            await session.commit()
            if args.json:
                print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
            else:
                print(f"⬆️ Tarefa {task.code} promovida para Via Completa (status: {task.status}).")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Falha ao promover tarefa: {exc}", file=sys.stderr)
            sys.exit(1)


async def cmd_solicitation(args: argparse.Namespace) -> None:
    from src.slices.dev_tasks.models import DevSolicitationAuthorType, DevTaskExecutionMode
    from src.slices.dev_tasks.solicitations_schemas import (
        SolicitationConvertToTaskRequest,
        SolicitationCreate,
        SolicitationMessageCreate,
    )
    from src.slices.dev_tasks.solicitations_service import (
        add_solicitation_message,
        convert_solicitation_to_task,
        create_solicitation,
        get_solicitation_detail,
        list_solicitations,
    )

    await init_db()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, args.workspace_id)
        try:
            if args.sol_action == "list":
                resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, args.project) if args.project else None
                res = await list_solicitations(
                    session, ws_id, status_filter=args.status, project_id=resolved_pid, label_slug=args.label, search=args.search, limit=args.limit
                )
                await session.commit()
                if args.json:
                    print(json.dumps(res.model_dump(mode="json"), indent=2, ensure_ascii=False))
                else:
                    print(f"📌 Solicitações (Total: {res.total}):")
                    for item in res.items:
                        lbls = ",".join(lbl.slug for lbl in item.labels)
                        print(f"• {item.code} [{item.status}] ({item.project_slug or item.project_id}) {item.title} | labels=[{lbls}] msgs={item.messages_count} tasks={item.linked_tasks_count}")
            elif args.sol_action == "get":
                detail = await get_solicitation_detail(session, ws_id, args.ref)
                await session.commit()
                if args.json:
                    print(json.dumps(detail.model_dump(mode="json"), indent=2, ensure_ascii=False))
                else:
                    print(f"{detail.code} [{detail.status}] — {detail.title}")
                    print(f"Projeto: {detail.project_name} ({detail.project_domain})")
                    if detail.body:
                        print(f"\n{detail.body}\n")
                    for m in detail.messages:
                        print(f"  [{m.created_at.isoformat()[:19]}] {m.author_name} ({m.author_type}): {m.content}")
            elif args.sol_action == "create":
                resolved_pid = await resolve_project_ref_for_dev_task(session, ws_id, args.project)
                if resolved_pid is None:
                    raise ValueError(f"Projeto '{args.project}' não encontrado.")
                req = SolicitationCreate(
                    title=args.title,
                    body=args.body or None,
                    project_id=resolved_pid,
                    label_slugs=_split_csv(args.labels),
                    created_by_name=args.author,
                )
                sol = await create_solicitation(session, ws_id, req)
                await session.commit()
                if args.json:
                    print(json.dumps(sol.model_dump(mode="json"), indent=2, ensure_ascii=False))
                else:
                    print(f"✨ Solicitação {sol.code} criada com sucesso! ({sol.project_name})")
            elif args.sol_action == "comment":
                msg_req = SolicitationMessageCreate(
                    content=args.content,
                    author_type=DevSolicitationAuthorType(args.author_type),
                    author_name=args.author,
                )
                msg = await add_solicitation_message(session, ws_id, args.ref, msg_req)
                await session.commit()
                if args.json:
                    print(json.dumps(msg.model_dump(mode="json"), indent=2, ensure_ascii=False))
                else:
                    print(f"💬 Comentário registrado em {args.ref} por {msg.author_name}.")
            elif args.sol_action == "convert":
                conv_req = SolicitationConvertToTaskRequest(
                    execution_mode=DevTaskExecutionMode(args.mode),
                    title=args.title,
                    instruction=args.instruction,
                    slice_name=args.slice,
                    task_type=DevTaskType(args.task_type),
                    priority=DevTaskPriority(args.priority),
                    verification_command=args.verify_cmd,
                )
                task = await convert_solicitation_to_task(session, ws_id, args.ref, conv_req, actor_name=args.author)
                await session.commit()
                if args.json:
                    print(json.dumps(DevTaskResponse.model_validate(task).model_dump(mode="json"), indent=2, ensure_ascii=False))
                else:
                    print(f"🚀 Solicitação {args.ref} convertida em Tarefa {task.code} ({task.execution_mode}).")
        except Exception as exc:
            await session.rollback()
            print(f"❌ Erro na operação de solicitação: {exc}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
