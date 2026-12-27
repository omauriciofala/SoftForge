"""Atalho inteligente para executar o CLI e Servidor MCP de DevTasks a partir da raiz do projeto.

Suporta execução híbrida e Controlador Único em Produção (`softforge-prod-api`):
1. Por padrão aponta para o controlador oficial em produção (`softforge-prod-api`), mantendo
   `--env dev` (ou `SOFTFORGE_DEV_TASKS_ENV=dev`) para testes automatizados e validação isolada.
2. Executa `--verify-cmd` no host (raiz do monorepo) antes de `submit`/`complete` no container.
3. Gerencia o marcador local de tarefa ativa (`$XDG_RUNTIME_DIR/softforge-active-tasks/<CODE>.json`)
   e espelha opcionalmente `Planos/` e `Relatórios/` no Obsidian quando configurado via env.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent.parent
api_dir = root_dir / "apps" / "api"

TASK_CODE_RE = re.compile(r"^[2-9A-HJ-NP-Z]{3}-[2-9A-HJ-NP-Z]{3}$")


def _active_tasks_dir() -> Path:
    override = os.environ.get("SOFTFORGE_ACTIVE_TASKS_DIR", "").strip()
    if override:
        return Path(override)
    return Path(f"/run/user/{os.getuid()}/softforge-active-tasks")


def _resolve_obsidian_base_dir(
    task_data: dict,
    vault_dir: Path | None = None,
) -> Path | None:
    """Resolve a pasta base do projeto no Obsidian em modo opt-in estrito."""
    env_vault = os.environ.get("SOFTFORGE_OBSIDIAN_VAULT_DIR", "").strip()
    env_projects = os.environ.get("OBSIDIAN_PROJECTS_DIR", "").strip()

    if vault_dir is None and not env_vault and not env_projects:
        return None

    resolved_vault = vault_dir or (Path(env_vault) if env_vault else None)
    project_obs_path = str(task_data.get("project_obsidian_path") or "").strip()
    domain = (task_data.get("domain_target") or "").strip() or DEFAULT_DOMAIN

    if project_obs_path:
        obs_path_obj = Path(project_obs_path)
        if obs_path_obj.is_absolute():
            return obs_path_obj
        if resolved_vault is not None:
            return resolved_vault / project_obs_path
        projects_path = Path(env_projects)
        if projects_path.name == "Projetos" and projects_path.parent.name == "5. Agêntico":
            return projects_path.parent.parent / project_obs_path
        return projects_path / project_obs_path

    if env_projects and vault_dir is None:
        return Path(env_projects) / domain
    assert resolved_vault is not None
    return resolved_vault / "5. Agêntico" / "Projetos" / domain


def _should_touch_host_side_effects(env_mode: str) -> bool:
    if env_mode == "prod":
        return True
    return bool(
        os.environ.get("SOFTFORGE_ACTIVE_TASKS_DIR", "").strip()
        or os.environ.get("SOFTFORGE_OBSIDIAN_VAULT_DIR", "").strip()
        or os.environ.get("OBSIDIAN_PROJECTS_DIR", "").strip()
    )


def _extract_env_and_args(raw_argv: list[str]) -> tuple[str, list[str]]:
    env_mode = (os.environ.get("SOFTFORGE_DEV_TASKS_ENV") or "prod").strip().lower()
    if env_mode not in ("prod", "dev"):
        env_mode = "prod"

    cleaned: list[str] = []
    i = 0
    while i < len(raw_argv):
        arg = raw_argv[i]
        if arg == "--env" and i + 1 < len(raw_argv):
            cand = raw_argv[i + 1].strip().lower()
            if cand in ("prod", "dev"):
                env_mode = cand
            i += 2
            continue
        if arg.startswith("--env="):
            cand = arg.split("=", 1)[1].strip().lower()
            if cand in ("prod", "dev"):
                env_mode = cand
            i += 1
            continue
        cleaned.append(arg)
        i += 1
    return env_mode, cleaned


def _collect_caller_pids() -> str:
    """Coleta os PIDs ancestrais via /proc para vincular a sessão PTY ativa do agente."""
    pids: list[int] = []
    seen: set[int] = set()

    existing = os.environ.get("SOFTFORGE_CALLER_PIDS", "").strip()
    if existing:
        for part in existing.split(","):
            part = part.strip()
            if part.isdigit():
                val = int(part)
                if val > 1 and val not in seen:
                    seen.add(val)
                    pids.append(val)

    try:
        pid = os.getpid()
        steps = 0
        while pid > 1 and steps < 32:
            steps += 1
            if pid not in seen:
                seen.add(pid)
                pids.append(pid)
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="ignore") as f:
                stat_text = f.read()
            _, rest = stat_text.rsplit(")", 1)
            fields = rest.strip().split()
            ppid = int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0
            if ppid <= 1 or ppid == pid:
                break
            pid = ppid
    except OSError:
        pass

    return ",".join(str(p) for p in pids)


def _docker_env_flags(caller_pids: str) -> list[str]:
    flags: list[str] = []
    if caller_pids:
        flags.extend(["-e", f"SOFTFORGE_CALLER_PIDS={caller_pids}"])
    for key in (
        "SOFTFORGE_TERMINAL_SESSION_ID",
        "SOFTFORGE_PROVISIONAL_TASK_CODE",
        "SOFTFORGE_WORKSPACE_ID",
    ):
        val = os.environ.get(key, "").strip()
        if val:
            flags.extend(["-e", f"{key}={val}"])
    return flags


def _detect_docker_api_container(env_mode: str = "prod") -> str | None:
    """Detecta o container FastAPI alvo (padrão Controlador Único `softforge-prod-api`)."""
    env_container = os.environ.get("SOFTFORGE_API_CONTAINER", "").strip()
    if env_container:
        return env_container

    candidates: list[str] = []
    if env_mode == "dev":
        dir_name = root_dir.name
        is_dev = dir_name.startswith("dev-")
        clean_domain = dir_name[4:] if is_dev else dir_name
        project_slug = clean_domain.split(".")[0].strip().lower()
        candidates.append(f"{project_slug}-dev-api")
        if "softforge-sandbox-api" not in candidates:
            candidates.append("softforge-sandbox-api")
    else:
        candidates.append("softforge-prod-api")

    for candidate in candidates:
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
            continue
    return None


# Domínio usado quando a tarefa não informa o seu.
DEFAULT_DOMAIN = os.environ.get("SOFTFORGE_DOMAIN", "").strip() or "localhost"


def load_satellites(manifest_path: Path | None = None) -> list[dict]:
    """Carrega os frontends satélites declarados em deploy/satellites.json."""
    override = os.environ.get("SOFTFORGE_SATELLITES_FILE", "").strip()
    target = manifest_path or (Path(override) if override else (root_dir / "deploy" / "satellites.json"))
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        items = data.get("satellites") if isinstance(data, dict) else []
        return [item for item in items if isinstance(item, dict)]
    except Exception:
        return []


def _resolve_task_repo_dir(task_data: dict | None, manifest_path: Path | None = None) -> Path:
    """Resolve o diretório git de trabalho da tarefa (monorepo SoftForge ou satélite 2ª geração)."""
    if not task_data:
        return root_dir
    sats = load_satellites(manifest_path)
    if not sats:
        return root_dir

    target_files = [str(f).strip() for f in (task_data.get("target_files") or []) if str(f).strip()]
    if target_files:
        for sat in sats:
            dev_path = str(sat.get("dev_path") or "").strip().rstrip("/")
            if not dev_path:
                continue
            if all(tf == dev_path or tf.startswith(dev_path + "/") for tf in target_files):
                cand = Path(dev_path)
                if (cand / ".git").exists():
                    return cand
        return root_dir

    proj_dev = str(task_data.get("project_dev_path") or "").strip().rstrip("/")
    domain = str(task_data.get("domain_target") or "").strip().lower()
    for sat in sats:
        dev_path = str(sat.get("dev_path") or "").strip().rstrip("/")
        sat_domain = str(sat.get("domain") or "").strip().lower()
        if (proj_dev and proj_dev == dev_path) or (domain and domain == sat_domain):
            cand = Path(dev_path)
            if (cand / ".git").exists():
                return cand
    return root_dir


def _resolve_git_commit_sha(raw_commit: str | None, repo_dir: Path | None = None) -> str | None:
    if not raw_commit:
        return None
    cleaned = raw_commit.strip()
    if cleaned.upper() == "HEAD":
        target_dir = repo_dir or root_dir
        res = subprocess.run(
            ["git", "-C", str(target_dir), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    return cleaned


def _extract_task_ref_and_option(argv: list[str], opt_names: tuple[str, ...]) -> tuple[str | None, str | None]:
    task_ref: str | None = None
    opt_val: str | None = None
    i = 1
    while i < len(argv):
        arg = argv[i]
        matched_eq = False
        for name in opt_names:
            if arg.startswith(f"{name}="):
                opt_val = arg.split("=", 1)[1]
                matched_eq = True
                break
        if matched_eq:
            i += 1
            continue
        if arg in opt_names and i + 1 < len(argv):
            opt_val = argv[i + 1]
            i += 2
            continue
        if arg.startswith("-"):
            if arg in (
                "--slice",
                "--task-type",
                "--type",
                "--priority",
                "--title",
                "--instruction",
                "--description",
                "--target-files",
                "--files",
                "--criteria",
                "--verify-cmd",
                "--branch",
                "--agent",
                "--workspace-id",
                "--status",
                "--limit",
                "--content",
                "--author",
                "--summary",
                "--note",
                "--reason",
                "--details",
                "--parent",
                "--interview-summary",
                "--execution-prompt",
                "--plan-markdown",
                "--plan-file",
                "--sources",
                "--domain",
                "--initial-status",
                "--code",
                "--commit",
                "--version",
                "--commits",
            ) and i + 1 < len(argv):
                i += 2
                continue
            i += 1
            continue
        if task_ref is None:
            task_ref = arg
        i += 1
    return task_ref, opt_val


def _sanitize_filename_title(title: str, max_len: int = 72) -> str:
    normalized = unicodedata.normalize("NFKD", title or "Tarefa")
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9 _.-]+", " ", ascii_only)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    if not cleaned:
        cleaned = "Tarefa"
    return cleaned[:max_len].strip()


def _trigger_obsidian_sync() -> None:
    if os.environ.get("SOFTFORGE_SKIP_OBSIDIAN_SYNC") == "1":
        return
    sync_cmd = os.environ.get("SOFTFORGE_OBSIDIAN_SYNC_CMD", "").strip()
    if not sync_cmd:
        return
    try:
        parts = shlex.split(sync_cmd)
    except ValueError:
        return
    if not parts:
        return
    executable = parts[0]
    if not (Path(executable).is_file() or shutil.which(executable)):
        return
    try:
        subprocess.Popen(
            parts,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception:
        pass


def write_active_task_marker(task_data: dict, agent_override: str | None = None) -> Path | None:
    code = str(task_data.get("code") or task_data.get("formatted_number") or "").strip().upper()
    if not TASK_CODE_RE.match(code):
        return None
    markers_dir = _active_tasks_dir()
    markers_dir.mkdir(parents=True, exist_ok=True)
    marker_path = markers_dir / f"{code}.json"
    payload = {
        "code": code,
        "task_code": code,
        "task_id": str(task_data.get("id") or ""),
        "agent": agent_override or task_data.get("assigned_agent") or "antigravity",
        "domain_target": task_data.get("domain_target") or DEFAULT_DOMAIN,
        "target_files": task_data.get("target_files") or [],
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    marker_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return marker_path


def remove_active_task_marker(task_ref: str | None, task_data: dict | None = None) -> None:
    markers_dir = _active_tasks_dir()
    if not markers_dir.exists():
        return
    candidates: set[str] = set()
    if task_data:
        c = str(task_data.get("code") or task_data.get("formatted_number") or "").strip().upper()
        if c:
            candidates.add(c)
    if task_ref:
        c2 = task_ref.strip().lstrip("#").upper()
        if TASK_CODE_RE.match(c2):
            candidates.add(c2)
    for code in candidates:
        marker = markers_dir / f"{code}.json"
        if marker.exists():
            try:
                marker.unlink()
            except OSError:
                pass


def _find_existing_obsidian_note(folder: Path, code: str) -> Path | None:
    if not folder.exists():
        return None
    needle = f"[{code}]"
    matches = sorted(
        p for p in folder.iterdir() if p.is_file() and p.suffix == ".md" and needle in p.name
    )
    return matches[0] if matches else None


def sync_obsidian_plan_doc(task_data: dict, vault_dir: Path | None = None) -> Path | None:
    code = str(task_data.get("code") or task_data.get("formatted_number") or "").strip().upper()
    if not TASK_CODE_RE.match(code):
        return None
    base_dir = _resolve_obsidian_base_dir(task_data, vault_dir=vault_dir)
    if base_dir is None:
        return None
    domain = (task_data.get("domain_target") or "").strip() or DEFAULT_DOMAIN
    planos_dir = base_dir / "Planos"
    planos_dir.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    existing = _find_existing_obsidian_note(planos_dir, code)
    safe_title = _sanitize_filename_title(str(task_data.get("title") or code))
    target_path = existing or (planos_dir / f"{today} - [{code}] {safe_title}.md")

    target_files = task_data.get("target_files") or []
    criteria = task_data.get("acceptance_criteria") or []
    subtasks = task_data.get("subtasks") or []
    verify_cmd = task_data.get("verification_command") or ""
    interview_summary = (task_data.get("interview_summary") or "").strip()
    plan_markdown = (task_data.get("plan_markdown") or task_data.get("instruction") or "").strip()

    lines = [
        "---",
        f'title: "Plano — [{code}] {str(task_data.get("title") or "").replace(chr(34), chr(39))}"',
        f"created: {today}",
        f"updated: {today}",
        "category: plano",
        f"project: {domain}",
        f"task_code: {code}",
        f"status: {task_data.get('status') or 'planned'}",
        f"author: {task_data.get('assigned_agent') or 'agent'}",
        "---",
        "",
        f"# 🗂️ Plano — `[{code}]` {task_data.get('title') or ''}",
        "",
        f"> **Slice:** `{task_data.get('slice_name') or 'core'}` • **Prioridade:** `{task_data.get('priority') or 'medium'}` • **Status:** `{task_data.get('status') or 'planned'}`",
        "",
    ]
    if interview_summary:
        lines.extend(["## 1. Alinhamento da Entrevista", "", interview_summary, ""])
    lines.extend(["## 2. Plano de Execução", "", plan_markdown or "_Sem descrição adicional._", ""])
    if target_files:
        lines.append("## 3. Arquivos-Alvo")
        lines.extend(f"- `{f}`" for f in target_files)
        lines.append("")
    if criteria:
        lines.append("## 4. Critérios de Aceite")
        lines.extend(f"- [ ] {c}" for c in criteria)
        lines.append("")
    if subtasks:
        lines.append("## 5. Subtarefas")
        for sub in subtasks:
            lines.append(
                f"- `{sub.get('code')}` [{sub.get('status')}] {sub.get('title')} ({sub.get('assigned_agent') or 'subagente'})"
            )
        lines.append("")
    if verify_cmd:
        lines.extend(["## 6. Verificação Determinística", "", f"```bash\n{verify_cmd}\n```", ""])

    target_path.write_text("\n".join(lines), encoding="utf-8")
    _trigger_obsidian_sync()
    return target_path


def sync_obsidian_report_doc(task_data: dict, vault_dir: Path | None = None) -> Path | None:
    code = str(task_data.get("code") or task_data.get("formatted_number") or "").strip().upper()
    if not TASK_CODE_RE.match(code):
        return None
    base_dir = _resolve_obsidian_base_dir(task_data, vault_dir=vault_dir)
    if base_dir is None:
        return None
    domain = (task_data.get("domain_target") or "").strip() or DEFAULT_DOMAIN
    rel_dir = base_dir / "Relatórios"
    rel_dir.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    existing = _find_existing_obsidian_note(rel_dir, code)
    safe_title = _sanitize_filename_title(str(task_data.get("title") or code))
    target_path = existing or (rel_dir / f"{today} - [{code}] {safe_title}.md")

    subtasks = task_data.get("subtasks") or []
    notes = task_data.get("notes") or []
    delivery_summary = (task_data.get("delivery_summary") or "").strip()
    commit_sha = task_data.get("dev_commit_sha") or "N/A"
    prod_version = task_data.get("prod_version") or "Em Homologação (DEV)"
    ver_out = (task_data.get("verification_output") or "").strip()

    lines = [
        "---",
        f'title: "Relatório — [{code}] {str(task_data.get("title") or "").replace(chr(34), chr(39))}"',
        f"created: {today}",
        f"updated: {today}",
        "category: relatorio",
        f"project: {domain}",
        f"task_code: {code}",
        f"status: {task_data.get('status') or 'review'}",
        f"dev_commit_sha: {commit_sha}",
        f"prod_version: {prod_version}",
        "---",
        "",
        f"# ✅ Relatório — `[{code}]` {task_data.get('title') or ''}",
        "",
        f"- **Status:** `{task_data.get('status')}`",
        f"- **Slice:** `{task_data.get('slice_name') or 'core'}`",
        f"- **Agente:** `{task_data.get('assigned_agent') or 'antigravity'}`",
        f"- **Commit Dev:** `{commit_sha}`",
        f"- **Versão Produção:** `{prod_version}`",
        "",
        "## Resumo da Entrega",
        "",
        delivery_summary or "_Entrega registrada no controlador._",
        "",
    ]
    if subtasks:
        lines.append("## Subtarefas Executadas")
        for sub in subtasks:
            lines.append(
                f"- `{sub.get('code')}` [{sub.get('status')}] {sub.get('title')} — {sub.get('delivery_summary') or ''}"
            )
        lines.append("")
    if ver_out:
        lines.extend(["## Evidência do Guardrail", "", "```text", ver_out[:1800], "```", ""])
    if notes:
        lines.append("## Log de Notas")
        for n in notes[-12:]:
            lines.append(f"- `{str(n.get('created_at', ''))[:19]}` **{n.get('author')}** ({n.get('note_type')}): {n.get('content')}")
        lines.append("")

    target_path.write_text("\n".join(lines), encoding="utf-8")
    _trigger_obsidian_sync()
    return target_path


def _fetch_task_json_docker(container: str, env_flags: list[str], task_ref: str) -> dict | None:
    cmd = (
        ["docker", "exec"]
        + env_flags
        + ["-w", "/app", container, "python", "-m", "src.slices.dev_tasks.cli", "get", task_ref, "--json"]
    )
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    try:
        return json.loads(res.stdout)
    except Exception:
        return None


def _legacy_plan_via_docker(
    container: str,
    env_flags: list[str],
    argv: list[str],
) -> tuple[int, dict | None]:
    """Fallback transitório para container prod pré-0055 durante transição de CXC-5AX/CAA-PUH."""
    task_ref, plan_markdown_arg = _extract_task_ref_and_option(argv, ("--plan-markdown",))
    _, plan_file_arg = _extract_task_ref_and_option(argv, ("--plan-file",))
    _, target_files_arg = _extract_task_ref_and_option(argv, ("--target-files", "--files"))
    _, criteria_arg = _extract_task_ref_and_option(argv, ("--criteria",))
    _, verify_cmd_arg = _extract_task_ref_and_option(argv, ("--verify-cmd",))
    _, interview_summary_arg = _extract_task_ref_and_option(argv, ("--interview-summary",))
    _, domain_arg = _extract_task_ref_and_option(argv, ("--domain",))

    if not task_ref:
        return 1, None

    plan_md = (plan_markdown_arg or "").strip()
    if not plan_md and plan_file_arg:
        plan_path = Path(plan_file_arg)
        if plan_path.is_file():
            plan_md = plan_path.read_text(encoding="utf-8").strip()

    target_files = [f.strip() for f in (target_files_arg or "").split(",") if f.strip()]
    criteria = [c.strip() for c in (criteria_arg or "").split(",") if c.strip()]
    verify_cmd = (verify_cmd_arg or "").strip()

    if not plan_md or not target_files or not criteria or not verify_cmd:
        print(
            "Erro: contrato de plano incompleto (plan_markdown, target_files, acceptance_criteria e verification_command são obrigatórios).",
            file=sys.stderr,
        )
        return 1, None

    script = """
import asyncio, json, sys
from datetime import UTC, datetime
from src.core.database import AsyncSessionLocal, discover_and_import_models
from src.slices.dev_tasks.mcp import resolve_target_workspace_id
from src.slices.dev_tasks.models import DevTaskNote, DevTaskNoteType
from src.slices.dev_tasks.schemas import DevTaskResponse
from src.slices.dev_tasks.service import resolve_dev_task_by_ref

payload = json.loads(sys.stdin.read())
async def run():
    discover_and_import_models()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, None)
        task = await resolve_dev_task_by_ref(session, ws_id, payload["task_ref"])
        task.target_files = payload["target_files"]
        task.acceptance_criteria = payload["criteria"]
        task.verification_command = payload["verify_cmd"]
        if not (task.description or "").strip():
            task.description = payload["plan_markdown"]
        task.updated_at = datetime.now(UTC)
        session.add(DevTaskNote(
            task_id=task.id,
            author=task.assigned_agent or "antigravity",
            note_type=DevTaskNoteType.DECISION.value,
            content="Contrato de plano fechado (pré-0055):\\n" + payload["plan_markdown"][:1200],
        ))
        await session.commit()
        await session.refresh(task)
        data = DevTaskResponse.model_validate(task).model_dump(mode="json")
        data["plan_markdown"] = payload["plan_markdown"]
        if payload.get("interview_summary"):
            data["interview_summary"] = payload["interview_summary"]
        data["domain_target"] = payload.get("domain_target") or DEFAULT_DOMAIN
        print(json.dumps(data, ensure_ascii=False))
asyncio.run(run())
"""
    res = subprocess.run(
        ["docker", "exec", "-i"] + env_flags + ["-w", "/app", container, "python", "-c", script],
        input=json.dumps(
            {
                "task_ref": task_ref,
                "plan_markdown": plan_md,
                "target_files": target_files,
                "criteria": criteria,
                "verify_cmd": verify_cmd,
                "interview_summary": (interview_summary_arg or "").strip() or None,
                "domain_target": (domain_arg or "").strip() or DEFAULT_DOMAIN,
            },
            ensure_ascii=False,
        ),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(res.stderr or res.stdout, file=sys.stderr)
        return res.returncode, None
    try:
        data = json.loads(res.stdout.strip())
    except Exception:
        data = None
    print(f"🗂️ Contrato de plano salvo para {task_ref} no controlador {container}.")
    return 0, data


def _strip_cli_option(argv: list[str], opt_name: str) -> list[str]:
    cleaned: list[str] = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == opt_name and i + 1 < len(argv):
            i += 2
            continue
        if arg.startswith(f"{opt_name}="):
            i += 1
            continue
        cleaned.append(arg)
        i += 1
    return cleaned


def _legacy_submit_via_docker(
    container: str,
    env_flags: list[str],
    task_ref: str,
    summary: str,
    commit_sha: str | None,
    verify_output: str | None,
) -> tuple[int, dict | None]:
    """Fallback para container prod pré-0055 durante transição do próprio CXC-5AX."""
    script = """
import asyncio, json, sys
from datetime import UTC, datetime
from src.core.database import AsyncSessionLocal, discover_and_import_models
from src.slices.dev_tasks.mcp import resolve_target_workspace_id
from src.slices.dev_tasks.models import DevTaskNote, DevTaskNoteType
from src.slices.dev_tasks.schemas import DevTaskResponse
from src.slices.dev_tasks.service import resolve_dev_task_by_ref

payload = json.loads(sys.stdin.read())
async def run():
    discover_and_import_models()
    async with AsyncSessionLocal() as session:
        ws_id = await resolve_target_workspace_id(session, None)
        task = await resolve_dev_task_by_ref(session, ws_id, payload["task_ref"])
        if payload.get("verify_output"):
            task.verification_output = payload["verify_output"]
        task.status = "review"
        task.updated_at = datetime.now(UTC)
        sha = payload.get("commit_sha")
        sha_txt = f" (commit `{sha}`)" if sha else ""
        session.add(DevTaskNote(
            task_id=task.id,
            author=task.assigned_agent or "antigravity",
            note_type=DevTaskNoteType.DECISION.value,
            content=f"Entrega enviada para '4. Homologação'{sha_txt}: {payload['summary']}",
        ))
        await session.commit()
        await session.refresh(task)
        data = DevTaskResponse.model_validate(task).model_dump(mode="json")
        data["delivery_summary"] = payload["summary"]
        data["dev_commit_sha"] = sha
        print(json.dumps(data, ensure_ascii=False))
asyncio.run(run())
"""
    res = subprocess.run(
        ["docker", "exec", "-i"] + env_flags + ["-w", "/app", container, "python", "-c", script],
        input=json.dumps(
            {
                "task_ref": task_ref,
                "summary": summary,
                "commit_sha": commit_sha,
                "verify_output": verify_output,
            },
            ensure_ascii=False,
        ),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(res.stderr or res.stdout, file=sys.stderr)
        return res.returncode, None
    try:
        data = json.loads(res.stdout.strip())
    except Exception:
        data = None
    print(f"🚀 Tarefa {task_ref} enviada para '4. Homologação' (review) no controlador {container}.")
    return 0, data


def _split_and_segments(verify_cmd: str) -> list[str] | None:
    """Divide `cmd1 && cmd2` em segmentos se não houver operadores shell complexos."""
    if not verify_cmd or "\n" in verify_cmd:
        return None
    segments: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(verify_cmd)
    while i < n:
        ch = verify_cmd[i]
        if ch == "\\" and not in_single and i + 1 < n:
            buf.append(ch)
            buf.append(verify_cmd[i + 1])
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue
        if not in_single and not in_double:
            if ch in (";", "|", "<", ">", "`"):
                return None
            if ch == "$" and i + 1 < n and verify_cmd[i + 1] == "(":
                return None
            if ch == "&":
                if i + 1 < n and verify_cmd[i + 1] == "&":
                    seg = "".join(buf).strip()
                    if seg:
                        segments.append(seg)
                    buf = []
                    i += 2
                    continue
                return None
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments or None


def _parse_verify_segment(segment_cmd: str) -> tuple[bool, str, str]:
    """Detecta chamada direta a `verify.py` e extrai `(is_verify_py, mode, test_db)`."""
    try:
        tokens = shlex.split(segment_cmd)
    except ValueError:
        return False, "full", "auto"
    if not tokens:
        return False, "full", "auto"

    verify_idx = -1
    for idx, tok in enumerate(tokens):
        if tok == "verify.py" or tok.endswith("/verify.py") or tok.endswith("\\verify.py"):
            verify_idx = idx
            break
    if verify_idx == -1:
        return False, "full", "auto"

    mode = "full"
    test_db = "auto"
    i = verify_idx + 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--mode" and i + 1 < len(tokens):
            mode = tokens[i + 1].strip().lower()
            i += 2
            continue
        if tok.startswith("--mode="):
            mode = tok.split("=", 1)[1].strip().lower()
            i += 1
            continue
        if tok == "--test-db" and i + 1 < len(tokens):
            test_db = tokens[i + 1].strip().lower()
            i += 2
            continue
        if tok.startswith("--test-db="):
            test_db = tok.split("=", 1)[1].strip().lower()
            i += 1
            continue
        if tok == "--base" or tok.startswith("--base="):
            # `--base` customizado altera o universo do diff; executar diretamente
            return False, "full", "auto"
        i += 1

    if mode not in ("full", "smart"):
        mode = "full"
    if test_db not in ("auto", "postgres", "sqlite"):
        test_db = "auto"
    return True, mode, test_db


def check_verify_receipt_for_segment(
    repo_dir: Path,
    segment_cmd: str,
    max_age_seconds: int = 3600,
) -> dict | None:
    """Valida se existe recibo fresco de `verify.py` para o commit `HEAD` limpo atual."""
    is_verify, req_mode, req_db = _parse_verify_segment(segment_cmd)
    if not is_verify:
        return None
    try:
        st = subprocess.run(
            ["git", "-C", str(repo_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if st.returncode != 0 or st.stdout.strip():
            return None
        head_res = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        tree_res = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD^{tree}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if head_res.returncode != 0 or tree_res.returncode != 0:
            return None
        commit_sha = head_res.stdout.strip()
        tree_hash = tree_res.stdout.strip()
        if not commit_sha or not tree_hash:
            return None
    except Exception:
        return None

    receipts_dir = Path(os.environ.get("SOFTFORGE_VERIFY_RECEIPTS_DIR", "/tmp/softforge-verify-receipts"))
    key = hashlib.sha256(str(repo_dir.resolve()).encode("utf-8")).hexdigest()[:16]
    receipt_file = receipts_dir / f"{key}.json"
    if not receipt_file.is_file():
        return None

    try:
        loaded = json.loads(receipt_file.read_text(encoding="utf-8"))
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
        entry_mode = str(entry.get("mode") or "")
        entry_db = str(entry.get("test_db") or "")
        if req_mode == "smart":
            if entry_mode not in ("full", "smart"):
                continue
        elif entry_mode != "full":
            continue
        if req_db == "postgres":
            if entry_db != "postgres":
                continue
        elif entry_db not in ("postgres", "sqlite"):
            continue
        matched = dict(entry)
        matched["age_seconds"] = int(round(age_s))
        matched["short_sha"] = commit_sha[:7]
        return matched
    return None


def _run_host_verification(
    container: str,
    env_flags: list[str],
    task_ref: str,
    verify_cmd: str,
    *,
    force_verify: bool = False,
    repo_dir: Path | None = None,
) -> tuple[bool, str]:
    exec_root = repo_dir or root_dir
    segments = None if force_verify else _split_and_segments(verify_cmd)
    outputs: list[str] = []

    if segments:
        for seg in segments:
            receipt = check_verify_receipt_for_segment(root_dir, seg)
            if receipt is not None:
                reuse_msg = (
                    f"♻️ Reaproveitando verificação aprovada para commit {receipt['short_sha']} "
                    f"(mode={receipt['mode']}, db={receipt['test_db']}, há {receipt['age_seconds']}s): {seg}"
                )
                print(reuse_msg)
                outputs.append(reuse_msg)
                continue

            print(f"🔍 Executando verificação no host ({exec_root}): {seg}")
            s_res = subprocess.run(
                seg,
                shell=True,
                cwd=str(exec_root),
                capture_output=True,
                text=True,
            )
            seg_out = ((s_res.stdout or "") + "\n" + (s_res.stderr or "")).strip()
            if seg_out:
                outputs.append(seg_out)
            if s_res.returncode != 0:
                combined_fail = "\n".join(outputs).strip()
                preview = (seg_out or combined_fail)[:900] or "(sem saída)"
                note_content = f"Verificação estrita no host FALHOU (código {s_res.returncode}):\n{preview}"
                subprocess.run(
                    ["docker", "exec"]
                    + env_flags
                    + [
                        "-w",
                        "/app",
                        container,
                        "python",
                        "-m",
                        "src.slices.dev_tasks.cli",
                        "note",
                        task_ref,
                        "--author",
                        "System/Guardrail",
                        "--type",
                        "verification",
                        "--content",
                        note_content,
                    ]
                )
                print(f"❌ Verificação falhou (código {s_res.returncode}):\n{preview}", file=sys.stderr)
                return False, combined_fail

        combined_out = "\n".join(outputs).strip()
        preview = combined_out[:900] if combined_out else "(sem saída)"
    else:
        print(f"🔍 Executando verificação no host ({exec_root}): {verify_cmd}")
        v_res = subprocess.run(
            verify_cmd,
            shell=True,
            cwd=str(exec_root),
            capture_output=True,
            text=True,
        )
        combined_out = ((v_res.stdout or "") + "\n" + (v_res.stderr or "")).strip()
        preview = combined_out[:900] if combined_out else "(sem saída)"

        if v_res.returncode != 0:
            note_content = f"Verificação estrita no host FALHOU (código {v_res.returncode}):\n{preview}"
            subprocess.run(
                ["docker", "exec"]
                + env_flags
                + [
                    "-w",
                    "/app",
                    container,
                    "python",
                    "-m",
                    "src.slices.dev_tasks.cli",
                    "note",
                    task_ref,
                    "--author",
                    "System/Guardrail",
                    "--type",
                    "verification",
                    "--content",
                    note_content,
                ]
            )
            print(f"❌ Verificação falhou (código {v_res.returncode}):\n{preview}", file=sys.stderr)
            return False, combined_out

    note_content = f"Verificação estrita no host APROVADA (código 0):\n{preview[:500]}"
    subprocess.run(
        ["docker", "exec"]
        + env_flags
        + [
            "-w",
            "/app",
            container,
            "python",
            "-m",
            "src.slices.dev_tasks.cli",
            "note",
            task_ref,
            "--author",
            "System/Guardrail",
            "--type",
            "verification",
            "--content",
            note_content,
        ],
        capture_output=True,
        text=True,
    )
    return True, combined_out


def _run_via_docker(container: str, argv: list[str], env_mode: str) -> int:
    """Encaminha comandos do CLI para o container FastAPI, executando guardrail no host, marcadores e Obsidian."""
    caller_pids = _collect_caller_pids()
    env_flags = _docker_env_flags(caller_pids)
    subcmd = argv[0] if argv else ""
    touch_host = _should_touch_host_side_effects(env_mode)
    host_verify_output: str | None = None
    prefetched_task_data: dict | None = None

    if subcmd in ("submit", "complete"):
        task_ref, _ = _extract_task_ref_and_option(argv, ())
        if task_ref:
            prefetched_task_data = _fetch_task_json_docker(container, env_flags, task_ref)

    task_repo_dir = _resolve_task_repo_dir(prefetched_task_data)

    if subcmd in ("submit", "complete"):
        resolved_argv = list(argv)
        raw_commit_val = None
        for idx, tok in enumerate(resolved_argv):
            if tok == "--commit" and idx + 1 < len(resolved_argv):
                raw_commit_val = resolved_argv[idx + 1]
                resolved_sha = _resolve_git_commit_sha(raw_commit_val, repo_dir=task_repo_dir)
                if resolved_sha:
                    resolved_argv[idx + 1] = resolved_sha
            elif tok.startswith("--commit="):
                raw_commit_val = tok.split("=", 1)[1]
                resolved_sha = _resolve_git_commit_sha(raw_commit_val, repo_dir=task_repo_dir)
                if resolved_sha:
                    resolved_argv[idx] = f"--commit={resolved_sha}"
        argv = resolved_argv

    force_verify = "--force-verify" in argv
    if force_verify:
        argv = [tok for tok in argv if tok != "--force-verify"]

    if subcmd in ("submit", "complete") and "--no-verify" not in argv and "--skip-verify" not in argv:
        task_ref, _ = _extract_task_ref_and_option(argv, ())
        if task_ref:
            task_data = prefetched_task_data or _fetch_task_json_docker(container, env_flags, task_ref)
            if task_data:
                verify_cmd = (task_data.get("verification_command") or "").strip()
                if verify_cmd:
                    ok, host_verify_output = _run_host_verification(
                        container,
                        env_flags,
                        task_ref,
                        verify_cmd,
                        force_verify=force_verify,
                        repo_dir=task_repo_dir,
                    )
                    if not ok:
                        return 1
                    argv = list(argv) + ["--no-verify"]

    interactive_flags = ["-i"] if subcmd == "mcp" else []
    cmd = (
        ["docker", "exec"]
        + interactive_flags
        + env_flags
        + ["-w", "/app", container, "python", "-m", "src.slices.dev_tasks.cli"]
        + argv
    )

    capture_needed = subcmd in (
        "create",
        "confirm",
        "interview",
        "reopen-interview",
        "claim",
        "plan",
        "consolidate",
        "submit",
        "complete",
        "approve",
        "return",
        "fail",
        "promote-release",
        "recalc-readiness",
    ) and subcmd != "mcp"
    res = subprocess.run(cmd, capture_output=capture_needed, text=capture_needed)

    # Fallback transitório quando softforge-prod-api ainda roda versão pré-0055
    if (
        subcmd == "create"
        and res.returncode != 0
        and res.stderr
        and "unrecognized arguments: --initial-status" in res.stderr
    ):
        argv = _strip_cli_option(argv, "--initial-status")
        cmd = (
            ["docker", "exec"]
            + interactive_flags
            + env_flags
            + ["-w", "/app", container, "python", "-m", "src.slices.dev_tasks.cli"]
            + argv
        )
        res = subprocess.run(cmd, capture_output=capture_needed, text=capture_needed)

    if capture_needed:
        if res.stdout:
            sys.stdout.write(res.stdout)
        suppress_err = (
            (subcmd == "submit" and res.returncode != 0 and "invalid choice: 'submit'" in (res.stderr or ""))
            or (subcmd == "plan" and res.returncode != 0 and "invalid choice: 'plan'" in (res.stderr or ""))
        )
        if res.stderr and not suppress_err:
            sys.stderr.write(res.stderr)

    if subcmd == "plan" and res.returncode != 0 and res.stderr and "invalid choice: 'plan'" in res.stderr:
        fb_code, fb_data = _legacy_plan_via_docker(container, env_flags, argv)
        if fb_code == 0 and fb_data and touch_host:
            sync_obsidian_plan_doc(fb_data)
        return fb_code

    if subcmd == "submit" and res.returncode != 0 and res.stderr and "invalid choice: 'submit'" in res.stderr:
        task_ref, summary_val = _extract_task_ref_and_option(argv, ("--summary", "--note"))
        _, commit_val = _extract_task_ref_and_option(argv, ("--commit",))
        commit_val = _resolve_git_commit_sha(commit_val, repo_dir=task_repo_dir)
        if task_ref and summary_val:
            fb_code, fb_data = _legacy_submit_via_docker(
                container, env_flags, task_ref, summary_val, commit_val, host_verify_output
            )
            if fb_code == 0 and fb_data and touch_host:
                remove_active_task_marker(task_ref, fb_data)
                sync_obsidian_report_doc(fb_data)
            return fb_code

    if subcmd == "recalc-readiness" and res.returncode != 0 and res.stderr and "invalid choice: 'recalc-readiness'" in res.stderr:
        print(
            "ℹ️ O container de produção ainda não recebeu a promoção de G8W-JLW (/sf-atualiza-prod). "
            "Para testar na sandbox, execute com `--env dev`.",
            file=sys.stderr,
        )
        return res.returncode

    if subcmd == "consolidate" and res.returncode != 0 and res.stderr and "invalid choice: 'consolidate'" in res.stderr:
        print(
            "ℹ️ O container de produção ainda não recebeu a promoção de 8YU-4KA (/sf-atualiza-prod). "
            "Para testar na sandbox, execute com `--env dev`.",
            file=sys.stderr,
        )
        return res.returncode

    if res.returncode != 0:
        return res.returncode

    if touch_host and subcmd == "consolidate":
        task_data: dict | None = None
        if "--json" in argv and res.stdout:
            try:
                parsed = json.loads(res.stdout)
                if isinstance(parsed, dict) and parsed.get("code"):
                    task_data = parsed
            except Exception:
                task_data = None
        if not task_data:
            match = re.search(r"\b([2-9A-HJ-NP-Z]{3}-[2-9A-HJ-NP-Z]{3})\b", res.stdout or "")
            if match:
                task_data = _fetch_task_json_docker(container, env_flags, match.group(1))
        if task_data:
            sync_obsidian_plan_doc(task_data)
    elif touch_host and subcmd in ("claim", "plan", "submit", "complete", "approve", "return", "fail"):
        task_ref, agent_opt = _extract_task_ref_and_option(argv, ("--agent",))
        if task_ref:
            task_data = _fetch_task_json_docker(container, env_flags, task_ref)
            if task_data:
                if subcmd == "claim":
                    write_active_task_marker(task_data, agent_override=agent_opt)
                elif subcmd == "plan":
                    sync_obsidian_plan_doc(task_data)
                elif subcmd in ("submit", "complete"):
                    remove_active_task_marker(task_ref, task_data)
                    sync_obsidian_report_doc(task_data)
                elif subcmd == "approve":
                    remove_active_task_marker(task_ref, task_data)
                    sync_obsidian_report_doc(task_data)
                elif subcmd in ("return", "fail"):
                    remove_active_task_marker(task_ref, task_data)
    elif touch_host and subcmd == "promote-release":
        try:
            parsed = json.loads(res.stdout or "{}") if "--json" in argv else {}
            for item in parsed.get("items", []):
                sync_obsidian_report_doc(item)
                remove_active_task_marker(item.get("code"), item)
        except Exception:
            pass

    return 0


def main_entry() -> None:
    caller_pids = _collect_caller_pids()
    if caller_pids:
        os.environ["SOFTFORGE_CALLER_PIDS"] = caller_pids

    env_mode, filtered_argv = _extract_env_and_args(sys.argv[1:])

    if os.getenv("TESTING") != "1" and not Path("/.dockerenv").exists() and shutil.which("docker"):
        container = _detect_docker_api_container(env_mode)
        if container:
            sys.exit(_run_via_docker(container, filtered_argv, env_mode))
        if env_mode == "prod":
            print(
                "Erro: Controlador Único 'softforge-prod-api' indisponível. Operação abortada sem fallback para o ambiente dev.",
                file=sys.stderr,
            )
            sys.exit(1)

    venv_py_win = api_dir / ".venv" / "Scripts" / "python.exe"
    venv_py_nix = api_dir / ".venv" / "bin" / "python"
    venv_py = (
        venv_py_win if venv_py_win.exists() else (venv_py_nix if venv_py_nix.exists() else None)
    )

    if venv_py and Path(sys.executable).resolve() != venv_py.resolve():
        env = os.environ.copy()
        res = subprocess.run([str(venv_py), __file__] + sys.argv[1:], env=env)
        sys.exit(res.returncode)

    if str(api_dir) not in sys.path:
        sys.path.insert(0, str(api_dir))

    try:
        from src.slices.dev_tasks.cli import main as cli_main  # noqa: F401

        has_local_deps = True
    except ModuleNotFoundError:
        has_local_deps = False

    if not has_local_deps:
        container = _detect_docker_api_container(env_mode)
        if container:
            sys.exit(_run_via_docker(container, filtered_argv, env_mode))
        if env_mode == "prod":
            print(
                "Erro: Controlador Único 'softforge-prod-api' indisponível. Operação abortada sem fallback para o ambiente dev.",
                file=sys.stderr,
            )
            sys.exit(1)
        print(
            "Erro: dependências locais (.venv) ausentes e container Docker da API não encontrado.",
            file=sys.stderr,
        )
        sys.exit(1)

    sys.argv = [sys.argv[0]] + filtered_argv
    from src.slices.dev_tasks.cli import main as cli_main

    cli_main()


if __name__ == "__main__":
    main_entry()
