from __future__ import annotations

import asyncio
import base64
import errno
import fcntl
import json
import logging
import os
import posixpath
import pty
import re
import secrets
import shutil
import signal
import struct
import termios
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fastapi import HTTPException, WebSocket, WebSocketDisconnect, status

from src.config import settings
from src.slices.terminal.schemas import (
    AgentExecutorProfile,
    TerminalActivityState,
    TerminalAgentSettingItem,
    TerminalAgentSettingsResponse,
    TerminalAgentSettingsUpdateRequest,
    TerminalAllowedCwd,
    TerminalCatalogResponse,
    TerminalProfileInfo,
    TerminalProfileType,
    TerminalSessionCreateRequest,
    TerminalSessionResponse,
    TerminalSnippetCreateRequest,
    TerminalSnippetItem,
    TerminalSnippetUpdateRequest,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_AGENT_PROFILES: frozenset[str] = frozenset({"hermes", "agy", "claude", "codex", "opencode"})
_AGENT_TASK_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_AGENT_TASK_CODE_RE = re.compile(r"^[2-9A-HJ-NP-Z]{3}-[2-9A-HJ-NP-Z]{3}$")
_provisional_agent_codes: dict[str, dict[str, str]] = {}


def _is_agent_profile(profile: str) -> bool:
    return profile in _AGENT_PROFILES


DRAWER_AGENT_PROFILES: tuple[AgentExecutorProfile, ...] = (
    "opencode",
    "agy",
    "claude",
    "codex",
    "hermes",
)

_ephemeral_sessions_cache: dict[str, dict[str, Any]] = {}


def _runtime_state_dir() -> Path:
    base_dir = Path(settings.STORAGE_LOCAL_DIR) / "_terminal_runtime"
    try:
        base_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        base_dir = Path("/tmp/softforge_terminal_runtime")
        base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def _ephemeral_sessions_file() -> Path:
    return _runtime_state_dir() / "ephemeral_sessions.json"


def _load_ephemeral_store() -> dict[str, dict[str, Any]]:
    path = _ephemeral_sessions_file()
    data: dict[str, dict[str, Any]] = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for sid, entry in raw.items():
                    if isinstance(entry, dict) and entry.get("workspace_id"):
                        data[str(sid)] = {
                            "workspace_id": str(entry.get("workspace_id", "")),
                            "profile": str(entry.get("profile", "")),
                            "purpose": str(entry.get("purpose", "drawer")),
                            "created_at": float(entry.get("created_at", 0.0)),
                        }
        except Exception:
            pass
    for sid, entry in _ephemeral_sessions_cache.items():
        data.setdefault(sid, entry)
    return data


def _save_ephemeral_store(data: dict[str, dict[str, Any]]) -> None:
    _ephemeral_sessions_cache.clear()
    _ephemeral_sessions_cache.update(data)
    path = _ephemeral_sessions_file()
    tmp_path = path.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(path)
    except OSError:
        pass


def _mark_ephemeral_session(
    session_id: str,
    workspace_id: str,
    *,
    profile: str = "",
    purpose: str = "drawer",
) -> None:
    data = _load_ephemeral_store()
    data[session_id] = {
        "workspace_id": workspace_id,
        "profile": profile,
        "purpose": purpose,
        "created_at": time.time(),
    }
    _save_ephemeral_store(data)


def _clear_ephemeral_session(session_id: str) -> None:
    data = _load_ephemeral_store()
    if session_id in data:
        del data[session_id]
        _save_ephemeral_store(data)


def _prune_ephemeral_sessions(workspace_id: str, live_session_ids: set[str]) -> set[str]:
    data = _load_ephemeral_store()
    to_remove = [
        sid
        for sid, entry in data.items()
        if entry.get("workspace_id") == workspace_id and sid not in live_session_ids
    ]
    if to_remove:
        for sid in to_remove:
            data.pop(sid, None)
        _save_ephemeral_store(data)
    return {
        sid
        for sid, entry in data.items()
        if entry.get("workspace_id") == workspace_id
    }


def _get_ephemeral_session_ids(workspace_id: str) -> set[str]:
    data = _load_ephemeral_store()
    return {
        sid
        for sid, entry in data.items()
        if entry.get("workspace_id") == workspace_id
    }


def _provisional_codes_file() -> Path:
    base_dir = Path(settings.STORAGE_LOCAL_DIR) / "_terminal_runtime"
    try:
        base_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        base_dir = Path("/tmp/softforge_terminal_runtime")
        base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / "provisional_agent_codes.json"


def _load_provisional_store() -> dict[str, dict[str, str]]:
    path = _provisional_codes_file()
    data: dict[str, dict[str, str]] = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for sid, entry in raw.items():
                    if isinstance(entry, dict) and entry.get("code"):
                        data[str(sid)] = {
                            "workspace_id": str(entry.get("workspace_id", "")),
                            "code": str(entry["code"]).upper(),
                        }
        except Exception:
            pass
    for sid, entry in _provisional_agent_codes.items():
        data.setdefault(sid, entry)
    return data


def _save_provisional_store(data: dict[str, dict[str, str]]) -> None:
    _provisional_agent_codes.clear()
    _provisional_agent_codes.update(data)
    path = _provisional_codes_file()
    tmp_path = path.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(path)
    except OSError:
        pass


def _set_provisional_code(session_id: str, workspace_id: str, code: str) -> None:
    data = _load_provisional_store()
    data[session_id] = {"workspace_id": workspace_id, "code": code}
    _save_provisional_store(data)


def _clear_provisional_code(session_id: str) -> None:
    data = _load_provisional_store()
    if session_id in data:
        del data[session_id]
        _save_provisional_store(data)


def _prune_provisional_codes(workspace_id: str, live_session_ids: set[str]) -> None:
    data = _load_provisional_store()
    to_remove = [
        sid
        for sid, entry in data.items()
        if entry.get("workspace_id") == workspace_id and sid not in live_session_ids
    ]
    if to_remove:
        for sid in to_remove:
            data.pop(sid, None)
        _save_provisional_store(data)


def _get_stored_provisional_code(session_id: str, raw_title: str | None = None) -> str | None:
    data = _load_provisional_store()
    entry = data.get(session_id)
    if entry and _AGENT_TASK_CODE_RE.match(entry.get("code", "")):
        return entry["code"]
    clean_title = (raw_title or "").strip().upper()
    if _AGENT_TASK_CODE_RE.match(clean_title):
        return clean_title
    return None


def _random_agent_task_code() -> str:
    left = "".join(secrets.choice(_AGENT_TASK_CODE_ALPHABET) for _ in range(3))
    right = "".join(secrets.choice(_AGENT_TASK_CODE_ALPHABET) for _ in range(3))
    return f"{left}-{right}"


async def get_active_provisional_codes(workspace_id: uuid.UUID) -> set[str]:
    """Retorna os códigos provisórios XXX-XXX ativos em memória para o workspace."""
    ws_str = str(workspace_id)
    store = _load_provisional_store()
    codes: set[str] = {
        entry["code"]
        for entry in store.values()
        if entry.get("workspace_id") == ws_str and _AGENT_TASK_CODE_RE.match(entry.get("code", ""))
    }
    bridge_res = await _bridge_rpc({"cmd": "list", "workspace_id": ws_str}, timeout=1.2)
    if bridge_res and bridge_res.get("ok"):
        for raw in bridge_res.get("sessions", []):
            prof = str(raw.get("profile", ""))
            if _is_agent_profile(prof) and raw.get("is_alive", True):
                title = str(raw.get("title") or "").strip().upper()
                if _AGENT_TASK_CODE_RE.match(title):
                    codes.add(title)
    return codes


_CONSOLE_PROFILES = frozenset({"host_bash", "container_shell"})


def _match_pty_session_in_list(
    sessions: list[dict[str, Any]],
    *,
    session_id: str | None = None,
    caller_pids: list[int] | None = None,
) -> dict[str, Any] | None:
    if not sessions:
        return None
    if session_id:
        matched = next(
            (s for s in sessions if str(s.get("id", "")) == session_id),
            None,
        )
        if matched is not None:
            return matched

    if caller_pids:
        by_pid: dict[int, dict[str, Any]] = {}
        for s in sessions:
            try:
                spid = int(s.get("pid", 0) or 0)
            except (TypeError, ValueError):
                spid = 0
            if spid > 1:
                by_pid[spid] = s
        for cpid in caller_pids:
            if cpid in by_pid:
                return by_pid[cpid]
    return None


async def find_caller_pty_session_info(
    workspace_id: uuid.UUID,
    *,
    session_id: str | None = None,
    caller_pids: list[int] | None = None,
) -> tuple[str, str | None, str | None] | None:
    """Identifica sessão PTY viva (session_id, provisional_code, profile) associada ao chamador."""
    ws_str = str(workspace_id)
    bridge_res = await _bridge_rpc({"cmd": "list", "workspace_id": ws_str}, timeout=1.5)
    if not bridge_res or not bridge_res.get("ok"):
        return None

    alive_sessions = [
        raw for raw in bridge_res.get("sessions", []) if bool(raw.get("is_alive", True))
    ]
    if not alive_sessions:
        return None

    agent_sessions = [
        raw for raw in alive_sessions if _is_agent_profile(str(raw.get("profile", "")))
    ]
    matched = _match_pty_session_in_list(
        agent_sessions, session_id=session_id, caller_pids=caller_pids
    )
    if matched is None:
        console_sessions = [
            raw
            for raw in alive_sessions
            if str(raw.get("profile", "")).strip().lower() in _CONSOLE_PROFILES
        ]
        matched = _match_pty_session_in_list(
            console_sessions, session_id=session_id, caller_pids=caller_pids
        )

    if not matched:
        return None

    sid = str(matched["id"])
    prov = _get_stored_provisional_code(sid, str(matched.get("title") or ""))
    profile = str(matched.get("profile") or "").strip() or None
    return sid, prov, profile


async def find_agent_session_for_caller(
    workspace_id: uuid.UUID,
    *,
    session_id: str | None = None,
    caller_pids: list[int] | None = None,
) -> tuple[str, str | None] | None:
    """Identifica a sessão PTY (session_id, provisional_code) associada ao chamador."""
    info = await find_caller_pty_session_info(
        workspace_id=workspace_id,
        session_id=session_id,
        caller_pids=caller_pids,
    )
    if not info:
        return None
    sid, prov, _ = info
    return sid, prov


async def _fetch_existing_db_task_codes(
    db: AsyncSession | None,
    workspace_id: uuid.UUID,
) -> set[str]:
    if db is None:
        return set()
    try:
        from sqlalchemy import select

        from src.slices.dev_tasks.models import DevTask

        res = await db.execute(
            select(DevTask.code).where(DevTask.workspace_id == workspace_id)
        )
        return {str(c).upper() for c in res.scalars().all() if c}
    except ImportError:
        return set()
    except Exception:
        return set()


async def _generate_unique_provisional_code(
    db: AsyncSession | None,
    workspace_id: uuid.UUID,
    extra_used: set[str] | None = None,
) -> str:
    ws_str = str(workspace_id)
    db_codes = await _fetch_existing_db_task_codes(db, workspace_id)
    store = _load_provisional_store()
    prov_codes = {
        entry["code"]
        for entry in store.values()
        if entry.get("workspace_id") == ws_str and entry.get("code")
    }
    used = db_codes | prov_codes | set(extra_used or ())
    for _ in range(128):
        cand = _random_agent_task_code()
        if cand not in used:
            return cand
    return _random_agent_task_code()


async def _fetch_bound_tasks_for_sessions(
    db: AsyncSession | None,
    workspace_id: uuid.UUID,
    session_ids: list[str],
    provisional_by_sid: dict[str, str],
) -> dict[str, dict[str, Any]]:
    if db is None or not session_ids:
        return {}
    try:
        from sqlalchemy import or_, select

        from src.slices.dev_tasks.models import DevTask

        prov_codes = [c for c in provisional_by_sid.values() if c]
        filters = [DevTask.terminal_session_id.in_(session_ids)]
        if prov_codes:
            filters.append(DevTask.code.in_(prov_codes))

        stmt = (
            select(DevTask)
            .where(
                DevTask.workspace_id == workspace_id,
                or_(*filters),
            )
            .order_by(
                DevTask.updated_at.desc(),
                DevTask.task_number.desc(),
                DevTask.created_at.desc(),
            )
        )
        res = await db.execute(stmt)
        rows = res.scalars().all()
    except ImportError:
        return {}
    except Exception:
        return {}

    sid_set = set(session_ids)
    sid_by_prov = {code: sid for sid, code in provisional_by_sid.items() if code}
    high_open_statuses = {"interview", "in_progress"}
    secondary_open_statuses = {"new", "draft", "planned", "review", "blocked", "todo"}

    best_by_sid: dict[str, tuple[tuple[int, int, float, int], Any]] = {}
    for task in rows:
        target_sid: str | None = None
        direct_match = 0
        if task.terminal_session_id and task.terminal_session_id in sid_set:
            target_sid = task.terminal_session_id
            direct_match = 1
        elif task.terminal_session_id is None and task.code in sid_by_prov:
            target_sid = sid_by_prov[task.code]
        if not target_sid:
            continue

        if task.status in high_open_statuses:
            open_priority = 2
        elif task.status in secondary_open_statuses:
            open_priority = 1
        else:
            open_priority = 0
        updated_ts = task.updated_at.timestamp() if task.updated_at else 0.0
        rank = (open_priority, direct_match, updated_ts, int(task.task_number or 0))
        prev = best_by_sid.get(target_sid)
        if prev is None or rank > prev[0]:
            best_by_sid[target_sid] = (rank, task)

    return {
        sid: {
            "id": str(task.id),
            "code": task.code,
            "title": task.title,
            "status": task.status,
            "agent_conversation_id": getattr(task, "agent_conversation_id", None),
            "agent_profile": getattr(task, "agent_profile", None),
        }
        for sid, (_, task) in best_by_sid.items()
    }


_SAFE_CONVERSATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{3,127}$")


def _validate_resume_conversation_id(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if not _SAFE_CONVERSATION_ID_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Identificador de conversa inválido para retomada: '{cleaned}'.",
        )
    return cleaned


async def _sync_captured_conversation_to_dev_task(
    db: AsyncSession | None,
    workspace_id: uuid.UUID,
    raw_sessions: list[dict[str, Any]],
    bound_map: dict[str, dict[str, Any]],
) -> None:
    if db is None or not bound_map:
        return
    try:
        from src.slices.dev_tasks.models import DevTask

        dirty = False
        for raw in raw_sessions:
            sid = str(raw.get("id", ""))
            prof = str(raw.get("profile", ""))
            captured = str(raw.get("agent_conversation_id") or "").strip() or None
            if not captured or not _is_agent_profile(prof):
                continue
            bound = bound_map.get(sid)
            if not bound:
                continue
            if bound.get("agent_conversation_id") == captured and bound.get("agent_profile") == prof:
                continue
            task_uuid = uuid.UUID(str(bound["id"]))
            task_row = await db.get(DevTask, task_uuid)
            if task_row and task_row.workspace_id == workspace_id:
                task_row.agent_conversation_id = captured
                task_row.agent_profile = prof
                bound["agent_conversation_id"] = captured
                bound["agent_profile"] = prof
                dirty = True
        if dirty:
            await db.flush()
            await db.commit()
    except Exception as exc:
        logger.debug("Sync de agent_conversation_id ignorado: %s", exc)


async def _handle_unfinished_task_on_close(
    db: AsyncSession | None,
    workspace_id: uuid.UUID,
    session_id: str,
    action: Literal["keep_pending", "cancel"],
) -> None:
    if db is None:
        return
    try:
        from sqlalchemy import select

        from src.slices.dev_tasks.models import (
            DevTask,
            DevTaskNote,
            DevTaskNoteType,
            DevTaskStatus,
        )

        stmt = select(DevTask).where(
            DevTask.workspace_id == workspace_id,
            DevTask.terminal_session_id == session_id,
            DevTask.status.in_(["draft", "new", "interview", "in_progress", "todo", "blocked"]),
        )
        res = await db.execute(stmt)
        open_tasks = res.scalars().all()
        if not open_tasks:
            return

        for task in open_tasks:
            if action == "keep_pending":
                if task.status == DevTaskStatus.IN_PROGRESS.value:
                    task.status = DevTaskStatus.PLANNED.value
                    status_label = "em 3. Plano"
                elif task.status == DevTaskStatus.INTERVIEW.value:
                    task.status = DevTaskStatus.INTERVIEW.value
                    status_label = "em 2. Entrevista"
                elif task.status == DevTaskStatus.NEW.value:
                    task.status = DevTaskStatus.NEW.value
                    status_label = "em 1. Aberta"
                elif task.status == DevTaskStatus.DRAFT.value:
                    task.status = DevTaskStatus.DRAFT.value
                    status_label = "em 1. Aberta · Rascunho"
                else:
                    task.status = DevTaskStatus.PLANNED.value
                    status_label = "em 3. Plano"
                task.terminal_session_id = None
                session_note = DevTaskNote(
                    task_id=task.id,
                    author="Operador",
                    note_type=DevTaskNoteType.PROGRESS.value,
                    content=(
                        f"Aba do agente encerrada antes da conclusão; tarefa {task.code} "
                        f"mantida {status_label} para retomada posterior."
                    ),
                )
            else:
                task.status = DevTaskStatus.CANCELLED.value
                task.terminal_session_id = None
                session_note = DevTaskNote(
                    task_id=task.id,
                    author="Operador",
                    note_type=DevTaskNoteType.DECISION.value,
                    content=(
                        f"Aba do agente encerrada e tarefa {task.code} cancelada pelo operador."
                    ),
                )
            db.add(session_note)

        await db.flush()
        await db.commit()
    except ImportError:
        return


async def _enrich_host_session_dict(
    db: AsyncSession | None,
    workspace_id: uuid.UUID,
    raw_session: dict[str, Any],
) -> dict[str, Any]:
    raw_copy = dict(raw_session)
    sid = str(raw_copy.get("id", ""))
    prof = str(raw_copy.get("profile", "host_bash"))
    raw_copy.setdefault("agent_conversation_id", None)
    if not _is_agent_profile(prof) or sid in _get_ephemeral_session_ids(str(workspace_id)):
        raw_copy.setdefault("task_code", None)
        raw_copy.setdefault("task_persisted", False)
        raw_copy.setdefault("task_id", None)
        raw_copy.setdefault("task_title", None)
        raw_copy.setdefault("task_status", None)
        raw_copy.setdefault("task_agent_conversation_id", None)
        raw_copy.setdefault("task_agent_profile", None)
        return raw_copy

    prov_code = _get_stored_provisional_code(sid, str(raw_copy.get("title") or ""))
    bound_map = await _fetch_bound_tasks_for_sessions(
        db,
        workspace_id,
        [sid],
        {sid: prov_code} if prov_code else {},
    )
    await _sync_captured_conversation_to_dev_task(db, workspace_id, [raw_copy], bound_map)
    bound = bound_map.get(sid)
    if bound:
        _clear_provisional_code(sid)
        raw_copy["title"] = bound["code"]
        raw_copy["task_code"] = bound["code"]
        raw_copy["task_persisted"] = True
        raw_copy["task_id"] = bound["id"]
        raw_copy["task_title"] = bound["title"]
        raw_copy["task_status"] = bound["status"]
        raw_copy["task_agent_conversation_id"] = bound.get("agent_conversation_id")
        raw_copy["task_agent_profile"] = bound.get("agent_profile")
    else:
        if not prov_code:
            prov_code = await _generate_unique_provisional_code(db, workspace_id)
            _set_provisional_code(sid, str(workspace_id), prov_code)
        raw_copy["title"] = prov_code
        raw_copy["task_code"] = prov_code
        raw_copy["task_persisted"] = False
        raw_copy["task_id"] = None
        raw_copy["task_title"] = None
        raw_copy["task_status"] = None
        raw_copy["task_agent_conversation_id"] = None
        raw_copy["task_agent_profile"] = None
    return raw_copy

RING_BUFFER_CAPACITY = 1024 * 1024  # 1 MiB
MAX_LOCAL_SESSIONS_PER_WORKSPACE = 12

DEFAULT_HOST_CWDS: list[tuple[str, str]] = [
    (
        "/var/www/dev2-sf.redepronta.com",
        "SoftForge — DEV2 (/var/www/dev2-sf.redepronta.com)",
    ),
    (
        "/var/www/sf.redepronta.com",
        "SoftForge — PROD (/var/www/sf.redepronta.com)",
    ),
    ("/home/mol/Dev/CoreDebian", "Governança CoreDebian (/home/mol/Dev/CoreDebian)"),
    ("/home/mol", "Home do Operador (/home/mol)"),
    (
        "/var/www/dev2-conversa.redepronta.com",
        "Conversa — DEV2 (/var/www/dev2-conversa.redepronta.com)",
    ),
    (
        "/var/www/dev2-carroz.redepronta.com",
        "Carroz — DEV2 (/var/www/dev2-carroz.redepronta.com)",
    ),
    (
        "/var/www/dev2-rdo.redepronta.com",
        "RDO — DEV2 (/var/www/dev2-rdo.redepronta.com)",
    ),
    ("/var/www/dev-chat.redepronta.com", "Chat — DEV (/var/www/dev-chat.redepronta.com)"),
    ("/app", "Container API (/app)"),
]


def _default_softforge_root_cwd() -> str:
    env_override = os.environ.get("SOFTFORGE_HOST_PROJECT_ROOT", "").strip()
    if env_override:
        return env_override
    if str(getattr(settings, "environment", "")).lower() in ("production", "prod"):
        return "/var/www/sf.redepronta.com"
    return "/var/www/dev2-sf.redepronta.com"


def _bridge_settings() -> tuple[str, int, str]:
    host = os.environ.get("SOFTFORGE_PTY_BRIDGE_HOST", "172.18.0.1").strip()
    port = int(os.environ.get("SOFTFORGE_PTY_BRIDGE_PORT", "9129"))
    token = os.environ.get("SOFTFORGE_PTY_BRIDGE_TOKEN", "").strip()
    return host, port, token


async def _bridge_rpc(payload: dict[str, Any], timeout: float = 3.0) -> dict[str, Any] | None:
    host, port, token = _bridge_settings()
    if not token:
        return None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, limit=8 * 1024 * 1024), timeout=timeout
        )
        req = dict(payload)
        req["auth"] = token
        writer.write((json.dumps(req) + "\n").encode("utf-8"))
        await writer.drain()
        raw_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        writer.close()
        if not raw_line:
            return None
        parsed = json.loads(raw_line.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        logger.debug("Host PTY Bridge indisponível (%s:%s): %s", host, port, exc)
        return None


class LocalRingBuffer:
    def __init__(self, capacity: int = RING_BUFFER_CAPACITY) -> None:
        self.capacity = capacity
        self._buf = bytearray()

    def append(self, data: bytes) -> None:
        if not data:
            return
        self._buf.extend(data)
        overflow = len(self._buf) - self.capacity
        if overflow > 0:
            del self._buf[:overflow]

    def snapshot(self) -> bytes:
        return bytes(self._buf)


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    rows = max(2, min(500, int(rows)))
    cols = max(10, min(1000, int(cols)))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


_ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|P[^\x1b]*\x1b\\)"
)
_WAITING_INPUT_RE = re.compile(
    r"(?:"
    r"\(Recommended\)|"
    r"Select an option|Enter to select|Enter to confirm|Use arrow keys|Type your answer|Escolha uma op[çc][ãa]o|"
    r"\[(?:y/n|Y/n|y/N|s/n|S/n|s/N)\]|\((?:y/n|Y/n|y/N|s/n|S/n|s/N)\)|"
    r"(?:Allow|Approve|Confirm|Proceed)\b[^.\n]{0,60}\?|"
    r"(?:Deseja continuar|Confirma)\b[^.\n]{0,60}\??|"
    r"\[sudo\] password|Password:|Enter passphrase|passphrase for|"
    r"Press Enter to continue|Pressione Enter"
    r")",
    re.IGNORECASE,
)
_SPINNER_RE = re.compile(
    r"(?:[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]|(?:Thinking|Working|Executing|Generating|Running)\.{0,3}|Esc to interrupt|ctrl\+c to interrupt)",
    re.IGNORECASE,
)


def strip_ansi_sequences(raw_text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", raw_text or "")


def detect_waiting_for_interaction(clean_tail: str, profile: str = "host_bash") -> bool:
    if not clean_tail:
        return False
    tail = clean_tail[-1400:]
    if _WAITING_INPUT_RE.search(tail):
        return True
    if profile in ("agy", "hermes", "claude", "codex", "opencode"):
        meaningful_lines: list[str] = []
        for raw_line in tail.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            # Ignora bordas de caixa TUI, linhas de status ou prompt vazio
            if all(ch in "─━│┃╭╮╰╯┌┐└┘═║╔╗╚╝>•❯*> " for ch in line):
                continue
            lower = line.lower()
            if any(
                tok in lower
                for tok in (
                    "shift+tab",
                    "ctrl+c",
                    "alt+",
                    "/help",
                    "type a message",
                    "digite",
                    "tokens",
                    "context",
                )
            ):
                continue
            meaningful_lines.append(line)
        for candidate in meaningful_lines[-3:]:
            if candidate.endswith("?") and len(candidate) > 8:
                return True
    return False


@dataclass
class SessionActivityTracker:
    last_enter_at: float = 0.0
    last_output_at: float = 0.0
    last_seen_bridge_activity: float = 0.0
    tail_since_enter: str = ""
    latched_waiting: bool = False


_session_activity_trackers: dict[str, SessionActivityTracker] = {}


def _get_activity_tracker(session_id: str) -> SessionActivityTracker:
    tracker = _session_activity_trackers.get(session_id)
    if tracker is None:
        tracker = SessionActivityTracker()
        _session_activity_trackers[session_id] = tracker
    return tracker


def _record_session_input(session_id: str, raw_bytes: bytes) -> None:
    if not raw_bytes:
        return
    tracker = _get_activity_tracker(session_id)
    now = time.time()
    if b"\r" in raw_bytes or b"\n" in raw_bytes:
        tracker.last_enter_at = now
        tracker.tail_since_enter = ""
        tracker.latched_waiting = False
    elif tracker.latched_waiting:
        tracker.latched_waiting = False
        tracker.last_enter_at = now


def _record_session_output(session_id: str, raw_bytes: bytes, profile: str) -> None:
    if not raw_bytes:
        return
    tracker = _get_activity_tracker(session_id)
    tracker.last_output_at = time.time()
    cleaned = strip_ansi_sequences(raw_bytes.decode("utf-8", errors="replace"))
    if cleaned.strip():
        combined = (tracker.tail_since_enter + "\n" + cleaned)[-2000:]
        tracker.tail_since_enter = combined
        tracker.latched_waiting = detect_waiting_for_interaction(combined, profile)


def compute_session_activity_state(
    *,
    session_id: str,
    profile: str,
    is_alive: bool,
    last_activity_at: float,
    created_at: float,
    master_fd: int | None = None,
    pid: int | None = None,
    bridge_state: str | None = None,
) -> TerminalActivityState:
    if not is_alive:
        return "idle"

    tracker = _get_activity_tracker(session_id)
    now = time.time()

    if (
        tracker.last_seen_bridge_activity > 0
        and last_activity_at > tracker.last_seen_bridge_activity + 0.05
    ):
        tracker.last_output_at = max(tracker.last_output_at, last_activity_at)
    tracker.last_seen_bridge_activity = max(
        tracker.last_seen_bridge_activity, last_activity_at
    )

    # Verifica se há subprocesso em foreground no PTY local (ex.: comando rodando no bash)
    has_fg_subproc = False
    if master_fd is not None and pid is not None:
        try:
            fg_pgid = os.tcgetpgrp(master_fd)
            if fg_pgid > 0 and fg_pgid != pid:
                has_fg_subproc = True
        except OSError:
            pass

    recent_output = (now - tracker.last_output_at) < 1.8 or (
        now - last_activity_at < 1.8 and (now - created_at) > 2.5
    )
    recent_enter = (
        tracker.last_enter_at > 0
        and (now - tracker.last_enter_at) < 6.0
        and tracker.last_output_at <= tracker.last_enter_at + 0.2
    )
    has_active_spinner = (
        bool(tracker.tail_since_enter)
        and bool(_SPINNER_RE.search(tracker.tail_since_enter[-400:]))
        and (now - tracker.last_output_at) < 8.0
    )

    if bridge_state in ("working", "waiting_input"):
        if bridge_state == "waiting_input" and not recent_enter:
            return "waiting_input"
        if bridge_state == "working":
            return "working"

    if tracker.latched_waiting and (now - tracker.last_output_at) >= 0.6:
        return "waiting_input"

    if recent_output or recent_enter or has_active_spinner or has_fg_subproc:
        return "working"

    if detect_waiting_for_interaction(tracker.tail_since_enter, profile):
        tracker.latched_waiting = True
        return "waiting_input"

    return "idle"


@dataclass
class LocalPtySession:
    session_id: str
    workspace_id: str
    user_id: str
    user_email: str
    profile: TerminalProfileType
    title: str
    cwd: str
    cols: int
    rows: int
    pid: int
    master_fd: int
    created_at: float = field(default_factory=time.time)
    last_activity_at: float = field(default_factory=time.time)
    exit_code: int | None = None
    buffer: LocalRingBuffer = field(default_factory=LocalRingBuffer)
    subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set)
    closed: bool = False

    @property
    def is_alive(self) -> bool:
        if self.closed or self.exit_code is not None:
            return False
        try:
            pid_done, status_code = os.waitpid(self.pid, os.WNOHANG)
            if pid_done == self.pid:
                self.exit_code = os.waitstatus_to_exitcode(status_code)
                return False
            return True
        except ChildProcessError:
            if self.exit_code is None:
                self.exit_code = 0
            return False

    def to_response(self) -> TerminalSessionResponse:
        alive = self.is_alive
        state = compute_session_activity_state(
            session_id=self.session_id,
            profile=self.profile,
            is_alive=alive,
            last_activity_at=self.last_activity_at,
            created_at=self.created_at,
            master_fd=self.master_fd if not self.closed else None,
            pid=self.pid,
        )
        return TerminalSessionResponse(
            id=self.session_id,
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            user_email=self.user_email,
            profile=self.profile,
            title=self.title,
            cwd=self.cwd,
            cols=self.cols,
            rows=self.rows,
            pid=self.pid,
            is_alive=alive,
            exit_code=self.exit_code,
            created_at=self.created_at,
            last_activity_at=self.last_activity_at,
            attached_clients=len(self.subscribers),
            execution_target="container",
            activity_state=state,
        )


class LocalPtyManager:
    def __init__(self) -> None:
        self._sessions: dict[str, LocalPtySession] = {}

    def list_for_workspace(self, workspace_id: str) -> list[TerminalSessionResponse]:
        items: list[TerminalSessionResponse] = []
        for s in list(self._sessions.values()):
            if s.workspace_id != workspace_id or s.closed:
                continue
            if s.profile in ("hermes", "agy", "claude", "codex", "opencode"):
                self.close(s)
                continue
            items.append(s.to_response())
        items.sort(key=lambda x: x.created_at)
        return items

    def get_session(self, workspace_id: str, session_id: str) -> LocalPtySession | None:
        sess = self._sessions.get(session_id)
        if not sess or sess.workspace_id != workspace_id or sess.closed:
            return None
        return sess

    def _next_sequential_tab_title(
        self, workspace_id: str, profile: TerminalProfileType
    ) -> str:
        same_group = (
            {"host_bash", "container_shell"}
            if profile in ("host_bash", "container_shell")
            else {profile}
        )
        existing = [
            s
            for s in self._sessions.values()
            if s.workspace_id == workspace_id and not s.closed and s.profile in same_group
        ]
        existing.sort(key=lambda x: x.created_at)
        max_num = 0
        for idx, s in enumerate(existing, start=1):
            m = re.search(r"#(\d+)", s.title or "")
            num = int(m.group(1)) if m else idx
            if num > max_num:
                max_num = num
        return f"#{max_num + 1:02d}"

    def spawn(
        self,
        *,
        workspace_id: str,
        user_id: str,
        user_email: str,
        profile: TerminalProfileType,
        title: str | None,
        cwd: str | None,
        cols: int,
        rows: int,
    ) -> LocalPtySession:
        active = [
            s
            for s in self._sessions.values()
            if s.workspace_id == workspace_id and not s.closed and s.is_alive
        ]
        if len(active) >= MAX_LOCAL_SESSIONS_PER_WORKSPACE:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Limite máximo de sessões de terminal atingido neste workspace.",
            )

        shell_bin = shutil.which("bash") or shutil.which("sh") or "/bin/sh"
        resolved_cwd = _resolve_safe_local_pty_cwd(cwd)
        session_id = str(uuid.uuid4())
        resolved_title = (title or "").strip() or self._next_sequential_tab_title(
            workspace_id, profile
        )

        master_fd, slave_fd = pty.openpty()
        _set_winsize(master_fd, rows, cols)

        env = os.environ.copy()
        env.update(
            {
                "TERM": "xterm-256color",
                "COLORTERM": "truecolor",
                "SHELL": shell_bin,
            }
        )

        pid = os.fork()
        if pid == 0:
            try:
                os.setsid()
                os.close(master_fd)
                fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
                os.dup2(slave_fd, 0)
                os.dup2(slave_fd, 1)
                os.dup2(slave_fd, 2)
                if slave_fd > 2:
                    os.close(slave_fd)
                os.chdir(resolved_cwd)
                os.execvpe(shell_bin, [shell_bin], env)
            except Exception as exc:
                os.write(2, f"Erro ao iniciar shell local: {exc}\r\n".encode())
                os._exit(1)

        os.close(slave_fd)
        os.set_blocking(master_fd, False)

        sess = LocalPtySession(
            session_id=session_id,
            workspace_id=workspace_id,
            user_id=user_id,
            user_email=user_email,
            profile=profile,
            title=resolved_title,
            cwd=resolved_cwd,
            cols=cols,
            rows=rows,
            pid=pid,
            master_fd=master_fd,
        )
        self._sessions[session_id] = sess

        loop = asyncio.get_running_loop()
        loop.add_reader(master_fd, self._on_readable, sess)
        return sess

    def _on_readable(self, sess: LocalPtySession) -> None:
        if sess.closed:
            return
        try:
            chunk = os.read(sess.master_fd, 32768)
        except BlockingIOError:
            return
        except OSError as exc:
            if exc.errno in (errno.EIO, errno.EBADF):
                chunk = b""
            else:
                chunk = b""

        if chunk:
            sess.last_activity_at = time.time()
            sess.buffer.append(chunk)
            _record_session_output(sess.session_id, chunk, sess.profile)
            frame = {
                "type": "output",
                "data": chunk.decode("utf-8", errors="replace"),
                "data_b64": base64.b64encode(chunk).decode("ascii"),
            }
            for q in list(sess.subscribers):
                try:
                    q.put_nowait(frame)
                except asyncio.QueueFull:
                    pass
            return

        loop = asyncio.get_running_loop()
        try:
            loop.remove_reader(sess.master_fd)
        except Exception:
            pass
        _ = sess.is_alive
        exit_frame = {
            "type": "exit",
            "exit_code": sess.exit_code if sess.exit_code is not None else 0,
        }
        for q in list(sess.subscribers):
            try:
                q.put_nowait(exit_frame)
            except asyncio.QueueFull:
                pass

    async def write_all(self, sess: LocalPtySession, data: bytes) -> None:
        if not data or sess.closed or not sess.is_alive:
            return
        _record_session_input(sess.session_id, data)
        view = memoryview(data)
        offset = 0
        retries = 0
        while offset < len(view) and not sess.closed:
            try:
                written = os.write(sess.master_fd, view[offset:])
                if written <= 0:
                    break
                offset += written
                retries = 0
            except BlockingIOError:
                retries += 1
                if retries > 100:
                    break
                await asyncio.sleep(0.005)
            except OSError:
                break

    def resize(self, sess: LocalPtySession, cols: int, rows: int) -> None:
        changed = (cols != sess.cols) or (rows != sess.rows)
        sess.cols = cols
        sess.rows = rows
        if not sess.closed and changed:
            try:
                _set_winsize(sess.master_fd, rows, cols)
                pgid = os.getpgid(sess.pid)
                if pgid > 1 and pgid != os.getpgrp():
                    os.killpg(pgid, signal.SIGWINCH)
            except OSError:
                pass

    def close(self, sess: LocalPtySession) -> None:
        if sess.closed:
            return
        sess.closed = True
        loop = asyncio.get_running_loop()
        try:
            loop.remove_reader(sess.master_fd)
        except Exception:
            pass
        try:
            os.close(sess.master_fd)
        except OSError:
            pass
        try:
            pgid = os.getpgid(sess.pid)
            if pgid > 1 and pgid != os.getpgrp():
                os.killpg(pgid, signal.SIGHUP)
                os.killpg(pgid, signal.SIGTERM)
            elif sess.pid > 0:
                os.kill(sess.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            os.waitpid(sess.pid, os.WNOHANG)
        except OSError:
            pass
        self._sessions.pop(sess.session_id, None)


local_pty_manager = LocalPtyManager()


def _is_safe_project_dev_cwd(raw: str | None, blocked_prod_paths: set[str]) -> str | None:
    cleaned = (raw or "").strip()
    if not cleaned or any(ch in cleaned for ch in ("\x00", "\n", "\r")):
        return None
    raw_path = Path(cleaned)
    if not raw_path.is_absolute() or ".." in raw_path.parts:
        return None
    norm = posixpath.normpath(cleaned)
    if norm in blocked_prod_paths:
        return None
    parts = Path(norm).parts
    if len(parts) >= 3 and parts[1] == "var" and parts[2] == "www":
        if len(parts) != 4 or not parts[3].startswith(("dev-", "dev.")) or len(parts[3]) <= 4:
            return None
    return norm


async def get_terminal_catalog(
    db: AsyncSession | None = None,
    workspace_id: uuid.UUID | None = None,
) -> TerminalCatalogResponse:
    bridge_res = await _bridge_rpc({"cmd": "profiles"}, timeout=1.5)
    host_connected = bool(bridge_res and bridge_res.get("ok"))
    raw_bridge_profiles = bridge_res.get("profiles") if host_connected and bridge_res else None
    has_bridge_profile_list = isinstance(raw_bridge_profiles, list)
    bridge_profiles_by_id: dict[str, dict[str, Any]] = (
        {
            str(item["id"]): item
            for item in raw_bridge_profiles
            if isinstance(item, dict) and item.get("id")
        }
        if isinstance(raw_bridge_profiles, list)
        else {}
    )

    def _host_availability(profile_id: str) -> tuple[bool, str | None]:
        if not host_connected:
            return False, "Ponte PTY do host (sf-pty-bridge) desconectada."
        if not has_bridge_profile_list:
            return True, None
        bp = bridge_profiles_by_id.get(profile_id)
        if bp is None:
            return False, f"Perfil '{profile_id}' não anunciado pela ponte PTY."
        avail = bool(bp.get("available", True))
        reason = str(bp.get("unavailable_reason") or "").strip() or None
        if not avail and not reason:
            reason = f"Binário do perfil '{profile_id}' indisponível no host."
        return avail, reason if not avail else None

    default_root_cwd = _default_softforge_root_cwd()
    hermes_avail, hermes_reason = _host_availability("hermes")
    agy_avail, agy_reason = _host_availability("agy")
    claude_avail, claude_reason = _host_availability("claude")
    codex_avail, codex_reason = _host_availability("codex")
    opencode_avail, opencode_reason = _host_availability("opencode")
    host_bash_avail, host_bash_reason = _host_availability("host_bash")

    profiles: list[TerminalProfileInfo] = [
        TerminalProfileInfo(
            id="hermes",
            label="Hermes Agent TUI",
            description="Terminal interativo oficial do Hermes Agent (hermes --tui) conectado ao gateway local do agy1.",
            default_cwd=default_root_cwd,
            badge="Agente IA",
            available=hermes_avail,
            unavailable_reason=hermes_reason,
        ),
        TerminalProfileInfo(
            id="agy",
            label="Gemini (Agy)",
            description="Assistente de código Gemini / Antigravity CLI (agy) no servidor agy1 com suporte a ditado de voz (/voice).",
            default_cwd=default_root_cwd,
            badge="Agente IA",
            available=agy_avail,
            unavailable_reason=agy_reason,
        ),
        TerminalProfileInfo(
            id="claude",
            label="Claude",
            description="Agente autônomo Claude Code CLI (Anthropic) no servidor agy1 com suporte a CLAUDE.md, Skills e MCP.",
            default_cwd=default_root_cwd,
            badge="Agente IA",
            available=claude_avail,
            unavailable_reason=claude_reason,
        ),
        TerminalProfileInfo(
            id="codex",
            label="Codex",
            description="Agente autônomo OpenAI Codex CLI (codex) no servidor agy1 com suporte a AGENTS.md, Skills e MCP.",
            default_cwd=default_root_cwd,
            badge="Agente IA",
            available=codex_avail,
            unavailable_reason=codex_reason,
        ),
        TerminalProfileInfo(
            id="opencode",
            label="OpenCode",
            description="Agente autônomo OpenCode CLI (opencode) no servidor agy1 conectado ao serviço compartilhado com suporte a AGENTS.md, Skills e MCP.",
            default_cwd=default_root_cwd,
            badge="Agente IA",
            available=opencode_avail,
            unavailable_reason=opencode_reason,
        ),
        TerminalProfileInfo(
            id="host_bash",
            label="Bash Host (agy1)",
            description="Shell Bash interativo do operador mol no servidor agy1 (acesso a herdr, docker, git e scripts).",
            default_cwd=default_root_cwd,
            badge="Host Linux",
            available=host_bash_avail,
            unavailable_reason=host_bash_reason,
        ),
        TerminalProfileInfo(
            id="container_shell",
            label="Container Shell (API)",
            description="Shell isolado dentro do container da API do SoftForge (/app).",
            default_cwd="/app",
            badge="Container",
            available=True,
            unavailable_reason=None,
        ),
    ]

    if host_connected and bridge_res and isinstance(bridge_res.get("allowed_cwds"), list):
        cwds = [
            TerminalAllowedCwd(path=item["path"], label=item["label"])
            for item in bridge_res["allowed_cwds"]
        ]
        cwds.append(TerminalAllowedCwd(path="/app", label="Container API (/app)"))
    else:
        cwds = [TerminalAllowedCwd(path=p, label=lbl) for p, lbl in DEFAULT_HOST_CWDS]

    if db is not None and workspace_id is not None:
        try:
            from sqlalchemy import select

            from src.slices.projects.models import Project

            proj_rows = (
                await db.execute(
                    select(
                        Project.name,
                        Project.status,
                        Project.is_archived,
                        Project.dev_path,
                        Project.prod_path,
                    )
                    .where(Project.workspace_id == workspace_id)
                    .order_by(Project.created_at.asc())
                )
            ).all()

            blocked_prod_paths: set[str] = set()
            for _, _, _, _, prod_path in proj_rows:
                if prod_path and str(prod_path).strip():
                    blocked_prod_paths.add(posixpath.normpath(str(prod_path).strip()))

            seen_paths = {posixpath.normpath(c.path) for c in cwds}
            for name, status_val, is_archived, dev_path, _ in proj_rows:
                if is_archived or status_val == "archived":
                    continue
                safe_dev = _is_safe_project_dev_cwd(dev_path, blocked_prod_paths)
                if safe_dev and safe_dev not in seen_paths:
                    seen_paths.add(safe_dev)
                    cwds.append(
                        TerminalAllowedCwd(
                            path=safe_dev,
                            label=f"{name} — DEV ({safe_dev})",
                        )
                    )
        except ImportError:
            pass

    return TerminalCatalogResponse(
        host_bridge_connected=host_connected,
        profiles=profiles,
        allowed_cwds=cwds,
    )


async def list_terminal_sessions(
    workspace_id: uuid.UUID,
    db: AsyncSession | None = None,
    *,
    include_ephemeral: bool = False,
) -> list[TerminalSessionResponse]:
    ws_str = str(workspace_id)
    results: list[TerminalSessionResponse] = []

    local_sessions = local_pty_manager.list_for_workspace(ws_str)
    local_live_ids = {s.id for s in local_sessions}

    bridge_res = await _bridge_rpc({"cmd": "list", "workspace_id": ws_str}, timeout=2.0)
    if bridge_res and bridge_res.get("ok"):
        raw_sessions = [dict(r) for r in bridge_res.get("sessions", [])]
        host_live_ids = {str(r.get("id", "")) for r in raw_sessions}
        _prune_provisional_codes(ws_str, host_live_ids)
        ephemeral_ids = _prune_ephemeral_sessions(ws_str, host_live_ids | local_live_ids)

        visible_raw_sessions = (
            raw_sessions
            if include_ephemeral
            else [r for r in raw_sessions if str(r.get("id", "")) not in ephemeral_ids]
        )

        agent_sids: list[str] = []
        provisional_by_sid: dict[str, str] = {}
        for raw_copy in visible_raw_sessions:
            sid = str(raw_copy.get("id", ""))
            prof = str(raw_copy.get("profile", "host_bash"))
            if _is_agent_profile(prof) and sid not in ephemeral_ids:
                agent_sids.append(sid)
                stored_prov = _get_stored_provisional_code(
                    sid, str(raw_copy.get("title") or "")
                )
                if stored_prov:
                    provisional_by_sid[sid] = stored_prov

        bound_map = await _fetch_bound_tasks_for_sessions(
            db, workspace_id, agent_sids, provisional_by_sid
        )
        await _sync_captured_conversation_to_dev_task(
            db, workspace_id, visible_raw_sessions, bound_map
        )
        used_prov_in_batch: set[str] = {
            b["code"] for b in bound_map.values() if b.get("code")
        }

        for raw_copy in visible_raw_sessions:
            sid = str(raw_copy.get("id", ""))
            prof = str(raw_copy.get("profile", "host_bash"))
            alive = bool(raw_copy.get("is_alive", True))
            last_act = float(raw_copy.get("last_activity_at", 0.0))
            created = float(raw_copy.get("created_at", 0.0))
            bridge_state = raw_copy.pop("activity_state", None)
            raw_copy.setdefault("agent_conversation_id", None)
            state = compute_session_activity_state(
                session_id=sid,
                profile=prof,
                is_alive=alive,
                last_activity_at=last_act,
                created_at=created,
                bridge_state=bridge_state,
            )

            task_fields: dict[str, Any] = {
                "task_code": None,
                "task_persisted": False,
                "task_id": None,
                "task_title": None,
                "task_status": None,
                "task_agent_conversation_id": None,
                "task_agent_profile": None,
            }
            if _is_agent_profile(prof) and sid not in ephemeral_ids:
                bound = bound_map.get(sid)
                if bound:
                    _clear_provisional_code(sid)
                    raw_copy["title"] = bound["code"]
                    task_fields = {
                        "task_code": bound["code"],
                        "task_persisted": True,
                        "task_id": bound["id"],
                        "task_title": bound["title"],
                        "task_status": bound["status"],
                        "task_agent_conversation_id": bound.get("agent_conversation_id"),
                        "task_agent_profile": bound.get("agent_profile"),
                    }
                else:
                    prov_code = provisional_by_sid.get(sid)
                    if not prov_code or prov_code in used_prov_in_batch:
                        prov_code = await _generate_unique_provisional_code(
                            db, workspace_id, extra_used=used_prov_in_batch
                        )
                        _set_provisional_code(sid, ws_str, prov_code)
                    used_prov_in_batch.add(prov_code)
                    raw_copy["title"] = prov_code
                    task_fields = {
                        "task_code": prov_code,
                        "task_persisted": False,
                        "task_id": None,
                        "task_title": None,
                        "task_status": None,
                    }

            results.append(
                TerminalSessionResponse(
                    **raw_copy,
                    **task_fields,
                    execution_target="host",
                    activity_state=state,
                )
            )
    else:
        ephemeral_ids = _get_ephemeral_session_ids(ws_str)

    if include_ephemeral:
        results.extend(local_sessions)
    else:
        results.extend(s for s in local_sessions if s.id not in ephemeral_ids)
    results.sort(key=lambda x: x.created_at)
    return results


async def assert_agent_profile_available(profile: str) -> TerminalProfileInfo:
    """Garante que o perfil PTY solicitado possui binário disponível na ponte antes do spawn."""
    if profile == "container_shell":
        return TerminalProfileInfo(
            id="container_shell",
            label="Container Shell (API)",
            description="Shell isolado dentro do container da API do SoftForge (/app).",
            default_cwd="/app",
            badge="Container",
            available=True,
            unavailable_reason=None,
        )
    catalog = await get_terminal_catalog()
    match = next((p for p in catalog.profiles if p.id == profile), None)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Perfil de terminal inválido ou não catalogado: '{profile}'.",
        )
    if not match.available:
        reason = match.unavailable_reason or "binário ausente no host."
        if not catalog.host_bridge_connected:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Perfil '{profile}' indisponível: {reason}",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Perfil '{profile}' indisponível: {reason}",
        )
    return match


async def create_terminal_session(
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user_email: str,
    req: TerminalSessionCreateRequest,
    db: AsyncSession | None = None,
) -> TerminalSessionResponse:
    ws_str = str(workspace_id)

    if req.profile != "container_shell":
        await assert_agent_profile_available(req.profile)
        clean_resume_id = _validate_resume_conversation_id(req.resume_conversation_id)
        provisional_code: str | None = None
        resolved_title = req.title
        explicit_task_code = (
            req.task_code.strip().upper()
            if req.task_code and _AGENT_TASK_CODE_RE.match(req.task_code.strip().upper())
            else None
        )
        if _is_agent_profile(req.profile) and not req.ephemeral:
            if explicit_task_code:
                resolved_title = explicit_task_code
                provisional_code = explicit_task_code
            else:
                provisional_code = await _generate_unique_provisional_code(db, workspace_id)
                resolved_title = provisional_code
        elif req.ephemeral and not resolved_title:
            resolved_title = req.profile

        bridge_payload: dict[str, Any] = {
            "cmd": "create",
            "workspace_id": ws_str,
            "user_id": str(user_id),
            "user_email": user_email,
            "profile": req.profile,
            "title": resolved_title,
            "cwd": req.cwd,
            "cols": req.cols,
            "rows": req.rows,
            "skip_permissions": req.skip_permissions,
        }
        if clean_resume_id:
            bridge_payload["resume_conversation_id"] = clean_resume_id
        if req.ephemeral:
            bridge_payload["active_task_marker"] = None

        bridge_res = await _bridge_rpc(
            bridge_payload,
            timeout=4.0,
        )
        if bridge_res:
            if not bridge_res.get("ok"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=bridge_res.get("error", "Falha ao criar sessão PTY no host."),
                )
            sess_payload = dict(bridge_res["session"])
            sid = str(sess_payload["id"])
            if req.ephemeral:
                _mark_ephemeral_session(
                    sid,
                    ws_str,
                    profile=req.profile,
                    purpose="drawer",
                )
                return TerminalSessionResponse(**sess_payload, execution_target="host")
            if provisional_code:
                _set_provisional_code(sid, ws_str, provisional_code)
                sess_payload["title"] = provisional_code
                return TerminalSessionResponse(
                    **sess_payload,
                    execution_target="host",
                    task_code=provisional_code,
                    task_persisted=False,
                )
            return TerminalSessionResponse(**sess_payload, execution_target="host")

        if req.profile in ("hermes", "agy", "claude", "codex", "opencode"):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Ponte PTY do host (agy1:9129) indisponível para iniciar o agente '{req.profile}'. "
                    "Verifique o serviço sf-pty-bridge no servidor."
                ),
            )

    # Fallback local (apenas para host_bash) ou container_shell explícito
    local_sess = local_pty_manager.spawn(
        workspace_id=ws_str,
        user_id=str(user_id),
        user_email=user_email,
        profile=req.profile,
        title=req.title,
        cwd=req.cwd,
        cols=req.cols,
        rows=req.rows,
    )
    if req.ephemeral:
        _mark_ephemeral_session(
            local_sess.session_id,
            ws_str,
            profile=req.profile,
            purpose="drawer",
        )
    return local_sess.to_response()


async def spawn_agent_session_for_task(
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user_email: str,
    profile: AgentExecutorProfile,
    task_code: str,
    cwd: str,
    initial_prompt: str | None = None,
    skip_permissions: bool = True,
    active_task_marker: dict[str, Any] | None = None,
    ephemeral: bool = False,
    cols: int = 120,
    rows: int = 34,
    resume_conversation_id: str | None = None,
) -> TerminalSessionResponse:
    """Dispara sessão PTY limpa ou retomada do agente com prompt inicial opcional e marcador opcional."""
    await assert_agent_profile_available(profile)
    ws_str = str(workspace_id)
    clean_code = task_code.strip().upper()
    clean_resume_id = _validate_resume_conversation_id(resume_conversation_id)
    bridge_payload: dict[str, Any] = {
        "cmd": "create",
        "workspace_id": ws_str,
        "user_id": str(user_id),
        "user_email": user_email,
        "profile": profile,
        "title": clean_code,
        "cwd": cwd,
        "cols": cols,
        "rows": rows,
        "skip_permissions": skip_permissions,
        "initial_prompt": (initial_prompt or "").strip() or None,
        "active_task_marker": None if ephemeral else active_task_marker,
    }
    if clean_resume_id:
        bridge_payload["resume_conversation_id"] = clean_resume_id

    bridge_res = await _bridge_rpc(
        bridge_payload,
        timeout=6.0,
    )
    if not bridge_res:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Ponte PTY do host (agy1:9129) indisponível para iniciar o agente '{profile}'. "
                "Verifique o serviço sf-pty-bridge no servidor."
            ),
        )
    if not bridge_res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=bridge_res.get("error", "Falha ao criar sessão PTY para a tarefa."),
        )
    sess_payload = dict(bridge_res["session"])
    sess_payload["title"] = clean_code
    sess_payload.setdefault("agent_conversation_id", clean_resume_id)
    if ephemeral:
        _mark_ephemeral_session(
            str(sess_payload["id"]),
            ws_str,
            profile=profile,
            purpose="interview",
        )
    return TerminalSessionResponse(
        **sess_payload,
        execution_target="host",
        task_code=clean_code,
        task_persisted=not ephemeral,
    )


async def rollback_spawned_agent_session(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    task_code: str,
) -> None:
    """Desfaz best-effort uma sessão PTY recém-criada e remove seu marcador de tarefa."""
    ws_str = str(workspace_id)
    clean_code = task_code.strip().upper()
    try:
        await _bridge_rpc(
            {"cmd": "close", "workspace_id": ws_str, "session_id": session_id},
            timeout=2.5,
        )
    except Exception as exc:
        logger.warning("Rollback de sessão PTY %s falhou: %s", session_id, exc)
    if clean_code:
        try:
            await _bridge_rpc(
                {
                    "cmd": "clear_active_task_marker",
                    "workspace_id": ws_str,
                    "code": clean_code,
                },
                timeout=2.5,
            )
        except Exception as exc:
            logger.warning("Rollback de marcador safety-gate %s falhou: %s", clean_code, exc)


async def resize_terminal_session(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    cols: int,
    rows: int,
    db: AsyncSession | None = None,
) -> TerminalSessionResponse:
    ws_str = str(workspace_id)
    local_sess = local_pty_manager.get_session(ws_str, session_id)
    if local_sess:
        local_pty_manager.resize(local_sess, cols, rows)
        return local_sess.to_response()

    bridge_res = await _bridge_rpc(
        {
            "cmd": "resize",
            "workspace_id": ws_str,
            "session_id": session_id,
            "cols": cols,
            "rows": rows,
        },
        timeout=2.5,
    )
    if bridge_res and bridge_res.get("ok"):
        enriched = await _enrich_host_session_dict(db, workspace_id, bridge_res["session"])
        return TerminalSessionResponse(**enriched, execution_target="host")

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Sessão de terminal não encontrada.",
    )


async def close_terminal_session(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    unfinished_task_action: Literal["keep_pending", "cancel"] | None = None,
    db: AsyncSession | None = None,
) -> None:
    ws_str = str(workspace_id)
    local_sess = local_pty_manager.get_session(ws_str, session_id)
    if local_sess:
        local_pty_manager.close(local_sess)
        _clear_provisional_code(session_id)
        _clear_ephemeral_session(session_id)
        return

    bridge_res = await _bridge_rpc(
        {
            "cmd": "close",
            "workspace_id": ws_str,
            "session_id": session_id,
        },
        timeout=2.5,
    )
    if bridge_res and bridge_res.get("ok"):
        if unfinished_task_action in ("keep_pending", "cancel"):
            await _handle_unfinished_task_on_close(
                db, workspace_id, session_id, unfinished_task_action
            )
        _clear_provisional_code(session_id)
        _clear_ephemeral_session(session_id)
        return

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Sessão de terminal não encontrada.",
    )


async def stream_terminal_websocket(
    *,
    websocket: WebSocket,
    workspace_id: uuid.UUID,
    session_id: str,
    cols: int | None = None,
    rows: int | None = None,
    db: AsyncSession | None = None,
) -> None:
    ws_str = str(workspace_id)
    local_sess = local_pty_manager.get_session(ws_str, session_id)
    if local_sess:
        await _stream_local_pty(websocket, local_sess, cols=cols, rows=rows)
        return

    await _stream_host_bridge_pty(
        websocket=websocket,
        workspace_id=ws_str,
        session_id=session_id,
        cols=cols,
        rows=rows,
        db=db,
    )


async def _stream_local_pty(
    websocket: WebSocket,
    sess: LocalPtySession,
    cols: int | None,
    rows: int | None,
) -> None:
    if cols and rows:
        local_pty_manager.resize(sess, cols, rows)

    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1024)
    sess.subscribers.add(queue)

    snapshot = sess.buffer.snapshot()
    await websocket.send_json(
        {
            "type": "replay",
            "session": sess.to_response().model_dump(mode="json"),
            "data": snapshot.decode("utf-8", errors="replace"),
            "data_b64": base64.b64encode(snapshot).decode("ascii"),
        }
    )

    async def forward_from_pty() -> None:
        while True:
            frame = await queue.get()
            await websocket.send_json(frame)
            if frame.get("type") == "exit":
                break

    async def read_from_ws() -> None:
        while True:
            msg = await websocket.receive_json()
            mtype = msg.get("type")
            if mtype == "input":
                if "data_b64" in msg:
                    raw = base64.b64decode(msg["data_b64"])
                else:
                    raw = str(msg.get("data", "")).encode("utf-8")
                if raw and not sess.closed and sess.is_alive:
                    sess.last_activity_at = time.time()
                    await local_pty_manager.write_all(sess, raw)
            elif mtype == "resize":
                local_pty_manager.resize(
                    sess, int(msg.get("cols", 120)), int(msg.get("rows", 34))
                )
            elif mtype == "redraw":
                if not sess.closed and sess.is_alive:
                    await local_pty_manager.write_all(sess, b"\x0c")
            elif mtype == "ping":
                await websocket.send_json({"type": "pong"})

    pty_task = asyncio.create_task(forward_from_pty())
    ws_task = asyncio.create_task(read_from_ws())
    try:
        await asyncio.wait({pty_task, ws_task}, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        sess.subscribers.discard(queue)
        pty_task.cancel()
        ws_task.cancel()


async def _stream_host_bridge_pty(
    *,
    websocket: WebSocket,
    workspace_id: str,
    session_id: str,
    cols: int | None,
    rows: int | None,
    db: AsyncSession | None = None,
) -> None:
    host, port, token = _bridge_settings()
    if not token:
        await websocket.send_json(
            {"type": "error", "message": "Ponte PTY do host não configurada."}
        )
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, limit=8 * 1024 * 1024), timeout=4.0
        )
    except Exception as exc:
        await websocket.send_json(
            {"type": "error", "message": f"Falha ao conectar à ponte PTY do host: {exc}"}
        )
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    attach_req: dict[str, Any] = {
        "auth": token,
        "cmd": "attach",
        "workspace_id": workspace_id,
        "session_id": session_id,
    }
    if cols and rows:
        attach_req["cols"] = cols
        attach_req["rows"] = rows

    writer.write((json.dumps(attach_req) + "\n").encode("utf-8"))
    await writer.drain()

    first_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
    if not first_line:
        writer.close()
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    first_msg = json.loads(first_line.decode("utf-8"))
    if not first_msg.get("ok"):
        writer.close()
        await websocket.send_json(
            {"type": "error", "message": first_msg.get("error", "Sessão não encontrada.")}
        )
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    session_profile = str(first_msg.get("session", {}).get("profile", "host_bash"))
    raw_replay = base64.b64decode(first_msg.get("data_b64", ""))
    if raw_replay:
        _record_session_output(session_id, raw_replay[-2048:], session_profile)
    enriched_session = await _enrich_host_session_dict(
        db, uuid.UUID(workspace_id), first_msg["session"]
    )
    await websocket.send_json(
        {
            "type": "replay",
            "session": {**enriched_session, "execution_target": "host"},
            "data": raw_replay.decode("utf-8", errors="replace"),
            "data_b64": first_msg.get("data_b64", ""),
        }
    )

    async def bridge_to_ws() -> None:
        while not reader.at_eof():
            line = await reader.readline()
            if not line:
                break
            frame = json.loads(line.decode("utf-8"))
            ftype = frame.get("type")
            if ftype == "output":
                b64 = frame.get("data_b64", "")
                raw = base64.b64decode(b64)
                _record_session_output(session_id, raw, session_profile)
                await websocket.send_json(
                    {
                        "type": "output",
                        "data": raw.decode("utf-8", errors="replace"),
                        "data_b64": b64,
                    }
                )
            elif ftype == "exit":
                await websocket.send_json(
                    {"type": "exit", "exit_code": frame.get("exit_code", 0)}
                )
                break

    async def ws_to_bridge() -> None:
        while True:
            msg = await websocket.receive_json()
            mtype = msg.get("type")
            if mtype == "input":
                if "data_b64" in msg:
                    b64 = msg["data_b64"]
                    raw_in = base64.b64decode(b64)
                else:
                    raw_in = str(msg.get("data", "")).encode("utf-8")
                    b64 = base64.b64encode(raw_in).decode("ascii")
                _record_session_input(session_id, raw_in)
                writer.write(
                    (json.dumps({"type": "input", "data_b64": b64}) + "\n").encode("utf-8")
                )
                await writer.drain()
            elif mtype == "resize":
                writer.write(
                    (
                        json.dumps(
                            {
                                "type": "resize",
                                "cols": int(msg.get("cols", 120)),
                                "rows": int(msg.get("rows", 34)),
                            }
                        )
                        + "\n"
                    ).encode("utf-8")
                )
                await writer.drain()
            elif mtype == "redraw":
                writer.write((json.dumps({"type": "redraw"}) + "\n").encode("utf-8"))
                await writer.drain()
            elif mtype == "ping":
                await websocket.send_json({"type": "pong"})

    b_task = asyncio.create_task(bridge_to_ws())
    w_task = asyncio.create_task(ws_to_bridge())
    try:
        await asyncio.wait({b_task, w_task}, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        b_task.cancel()
        w_task.cancel()
        writer.close()


DEFAULT_TERMINAL_SNIPPETS: list[dict[str, Any]] = [
    {
        "id": "builtin-agy-grill-me",
        "title": "Entrevista de Requisitos (/grill-me)",
        "command": "/grill-me ",
        "description": "Inicia entrevista interativa com o Agy para alinhar decisões de design antes da implementação.",
        "category": "guardrails",
        "target_profile": "agy",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": False,
    },
    {
        "id": "builtin-agy-plan",
        "title": "Planejamento Estruturado (/plan)",
        "command": "/plan ",
        "description": "Solicita ao Agy um plano passo a passo detalhado antes de alterar o código.",
        "category": "guardrails",
        "target_profile": "agy",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": False,
    },
    {
        "id": "builtin-agy-audit-fix",
        "title": "Auditar Design System e Guardrails",
        "command": "Execute ./tools/sf-cli/target/release/sf audit-design e python3 tools/scripts/verify.py e corrija qualquer apontamento.",
        "description": "Comanda o Agy a validar e corrigir conformidade visual (DESIGN.md) e testes automatizados.",
        "category": "guardrails",
        "target_profile": "agy",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-agy-atualizar-producao",
        "title": "Promover para Produção (/atualizar-produção)",
        "command": "/atualizar-produção",
        "description": "Dispara o fluxo oficial de promoção Dev -> Produção incrementando a versão SemVer.",
        "category": "git",
        "target_profile": "agy",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": False,
    },
    {
        "id": "builtin-hermes-diagnostico",
        "title": "Diagnóstico de Saúde do Servidor e Containers",
        "command": "Faça um diagnóstico rápido de CPU, RAM, disco e saúde dos containers Docker no servidor agy1.",
        "description": "Solicita ao Hermes Agent uma checagem operacional completa do host agy1.",
        "category": "servidor",
        "target_profile": "hermes",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-hermes-tarefas",
        "title": "Verificar Fila de Tarefas (/tarefas/todas)",
        "command": "Liste as tarefas pendentes em python3 tools/scripts/dev_tasks.py list e resuma o status atual.",
        "description": "Pede ao Hermes para inspecionar a fila de tarefas técnicas do SoftForge.",
        "category": "guardrails",
        "target_profile": "hermes",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-hermes-obsidian",
        "title": "Sincronizar e Resumir Segundo Cérebro (Obsidian)",
        "command": "Sincronize o cofre Obsidian com /home/mol/Dev/CoreDebian/scripts/host/sync-obsidian.sh e verifique o Change-log.md do projeto.",
        "description": "Aciona o Hermes para sincronizar e auditar a documentação viva no Obsidian.",
        "category": "obsidian",
        "target_profile": "hermes",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-claude-login",
        "title": "Autenticar / Trocar Conta (/login)",
        "command": "/login",
        "description": "Inicia ou renova a autenticação OAuth/Console da sua sessão do Claude Code.",
        "category": "servidor",
        "target_profile": "claude",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-claude-audit-fix",
        "title": "Auditar Design System e Guardrails",
        "command": "Execute ./tools/sf-cli/target/release/sf audit-design e python3 tools/scripts/verify.py e corrija qualquer apontamento.",
        "description": "Comanda o Claude a validar e corrigir conformidade visual (DESIGN.md) e testes automatizados.",
        "category": "guardrails",
        "target_profile": "claude",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-claude-code-review",
        "title": "Revisão Estruturada de Código",
        "command": "Faça uma revisão estruturada das alterações recentes verificando conformidade arquitetural, blast radius e cobertura de testes.",
        "description": "Solicita ao Claude uma revisão completa das mudanças recentes antes do commit ou homologação.",
        "category": "guardrails",
        "target_profile": "claude",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-claude-tarefas",
        "title": "Verificar Fila de Tarefas (/ia/tarefas)",
        "command": "Liste as tarefas pendentes em python3 tools/scripts/dev_tasks.py list e resuma o status atual.",
        "description": "Pede ao Claude para inspecionar a fila de tarefas técnicas do SoftForge.",
        "category": "guardrails",
        "target_profile": "claude",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-codex-status",
        "title": "Status da Sessão & Autenticação (/status)",
        "command": "/status",
        "description": "Exibe conta autenticada, modelo ativo e uso de tokens da sua sessão do OpenAI Codex CLI.",
        "category": "servidor",
        "target_profile": "codex",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-codex-audit-fix",
        "title": "Auditar Design System e Guardrails",
        "command": "Execute ./tools/sf-cli/target/release/sf audit-design e python3 tools/scripts/verify.py e corrija qualquer apontamento.",
        "description": "Comanda o Codex a validar e corrigir conformidade visual (DESIGN.md) e testes automatizados.",
        "category": "guardrails",
        "target_profile": "codex",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-codex-code-review",
        "title": "Revisão Estruturada de Código (/review)",
        "command": "/review",
        "description": "Executa revisão nativa do Codex nas alterações recentes antes do commit ou homologação.",
        "category": "guardrails",
        "target_profile": "codex",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-codex-tarefas",
        "title": "Verificar Fila de Tarefas (/ia/tarefas)",
        "command": "Liste as tarefas pendentes em python3 tools/scripts/dev_tasks.py list e resuma o status atual.",
        "description": "Pede ao Codex para inspecionar a fila de tarefas técnicas do SoftForge.",
        "category": "guardrails",
        "target_profile": "codex",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-opencode-mcp-list",
        "title": "Verificar Servidores MCP Conectados",
        "command": "Execute opencode mcp list via bash e resuma os servidores MCP e tools disponíveis nesta sessão do OpenCode.",
        "description": "Inspeciona a conectividade dos 5 MCPs configurados em ~/.config/opencode/opencode.json.",
        "category": "servidor",
        "target_profile": "opencode",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-opencode-audit-fix",
        "title": "Auditar Design System e Guardrails",
        "command": "Execute ./tools/sf-cli/target/release/sf audit-design e python3 tools/scripts/verify.py e corrija qualquer apontamento.",
        "description": "Comanda o OpenCode a validar e corrigir conformidade visual (DESIGN.md) e testes automatizados.",
        "category": "guardrails",
        "target_profile": "opencode",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-opencode-code-review",
        "title": "Revisão Estruturada de Código",
        "command": "Faça uma revisão estruturada das alterações recentes verificando conformidade arquitetural, blast radius e cobertura de testes.",
        "description": "Solicita ao OpenCode uma revisão completa das mudanças recentes antes do commit ou homologação.",
        "category": "guardrails",
        "target_profile": "opencode",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-opencode-tarefas",
        "title": "Verificar Fila de Tarefas (/ia/tarefas)",
        "command": "Liste as tarefas pendentes em python3 tools/scripts/dev_tasks.py list e resuma o status atual.",
        "description": "Pede ao OpenCode para inspecionar a fila de tarefas técnicas do SoftForge.",
        "category": "guardrails",
        "target_profile": "opencode",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-sf-audit-design",
        "title": "Auditoria Estática de Design (sf audit-design)",
        "command": "./tools/sf-cli/target/release/sf audit-design",
        "description": "Valida todas as views do frontend contra os guardrails de UI e padrões do DESIGN.md.",
        "category": "guardrails",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-sf-verify",
        "title": "Verificação Determinística Completa (verify.py)",
        "command": "python3 tools/scripts/verify.py",
        "description": "Executa a suíte completa de guardrails arquiteturais, OpenAPI, Ruff, Mypy e Pytest.",
        "category": "guardrails",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-sf-export-openapi",
        "title": "Exportar Contrato OpenAPI 3.1",
        "command": "python3 tools/scripts/export_openapi.py",
        "description": "Regenera o arquivo openapi.json sincronizando os schemas Pydantic v2 do backend.",
        "category": "guardrails",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-sf-dev-tasks",
        "title": "Listar Tarefas de Agentes (/tarefas/todas)",
        "command": "python3 tools/scripts/dev_tasks.py list",
        "description": "Exibe a fila de tarefas técnicas atribuídas aos agentes autônomos Antigravity e Hermes.",
        "category": "guardrails",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-docker-ps",
        "title": "Status dos Containers Docker (agy1)",
        "command": 'docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"',
        "description": "Lista todos os containers em execução no servidor agy1 com status de saúde.",
        "category": "docker",
        "target_profile": "host_bash",
        "cwd": "/home/mol/Dev/CoreDebian",
        "auto_execute": True,
    },
    {
        "id": "builtin-docker-logs-api",
        "title": "Logs em Tempo Real — SoftForge Dev API",
        "command": "docker logs --tail 80 -f softforge-dev-api",
        "description": "Acompanha os últimos 80 eventos do container da API de desenvolvimento do SoftForge.",
        "category": "docker",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-docker-rebuild-dev",
        "title": "Rebuild & Up — Stack SoftForge Dev",
        "command": "docker compose -p softforge-dev -f docker-compose.yml -f docker-compose.agy1.yml up -d --build",
        "description": "Reconstrói e atualiza os containers da stack de desenvolvimento (softforge-dev).",
        "category": "docker",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": False,
    },
    {
        "id": "builtin-git-status",
        "title": "Git Status & Últimos Commits",
        "command": "git status -sb && git log -n 5 --oneline",
        "description": "Verifica o estado da árvore de trabalho e os 5 commits mais recentes da branch atual.",
        "category": "git",
        "target_profile": "host_bash",
        "cwd": "/var/www/dev2-sf.redepronta.com",
        "auto_execute": True,
    },
    {
        "id": "builtin-srv-health",
        "title": "Diagnóstico de Recursos (CPU, RAM e Disco)",
        "command": "uptime && free -h && df -h / /var/www /var/repo",
        "description": "Inspeciona carga do processador, memória disponível e ocupação de disco no servidor agy1.",
        "category": "servidor",
        "target_profile": "host_bash",
        "cwd": "/home/mol/Dev/CoreDebian",
        "auto_execute": True,
    },
    {
        "id": "builtin-srv-restart-pty-bridge",
        "title": "Reiniciar Ponte PTY Host (sf-pty-bridge)",
        "command": "systemctl --user restart sf-pty-bridge && systemctl --user status sf-pty-bridge --no-pager",
        "description": "Reinicia o daemon PTY no host agy1 para carregar novos perfis de agentes (renova abas abertas).",
        "category": "servidor",
        "target_profile": "host_bash",
        "cwd": "/home/mol/Dev/CoreDebian",
        "auto_execute": False,
    },
    {
        "id": "builtin-srv-codex-device-login",
        "title": "Autenticar OpenAI Codex (codex login --device-auth)",
        "command": "codex login --device-auth",
        "description": "Autentica o OpenAI Codex CLI no servidor agy1 via código de dispositivo no navegador da sua conta ChatGPT.",
        "category": "servidor",
        "target_profile": "host_bash",
        "cwd": "/home/mol",
        "auto_execute": True,
    },
    {
        "id": "builtin-obsidian-sync",
        "title": "Sincronizar Segundo Cérebro (Obsidian <-> Drive)",
        "command": "/home/mol/Dev/CoreDebian/scripts/host/sync-obsidian.sh",
        "description": "Dispara a sincronização bidirecional imediata do cofre Obsidian (Cerebro) com o Google Drive.",
        "category": "obsidian",
        "target_profile": "host_bash",
        "cwd": "/home/mol/Dev/CoreDebian",
        "auto_execute": True,
    },
]


def _resolve_safe_local_pty_cwd(cwd: str | None) -> str:
    """Normaliza e restringe o diretório inicial do PTY local a prefixos seguros do container/host."""
    default_cwd = os.path.normpath(os.getcwd())
    if not cwd or not cwd.strip() or "\x00" in cwd:
        return default_cwd
    norm_cwd = os.path.normpath(cwd.strip())
    allowed_roots = (
        default_cwd,
        "/app",
        "/var/www",
        "/var/repo",
        "/home",
        "/srv",
        "/tmp",
    )
    for base in allowed_roots:
        clean_base = os.path.normpath(base)
        base_prefix = clean_base if clean_base.endswith(os.sep) else clean_base + os.sep
        if norm_cwd == clean_base:
            return clean_base if os.path.isdir(clean_base) else default_cwd
        if norm_cwd.startswith(base_prefix):
            real_cwd = os.path.realpath(norm_cwd)
            real_base = os.path.realpath(clean_base)
            real_prefix = real_base if real_base.endswith(os.sep) else real_base + os.sep
            if real_cwd.startswith(real_prefix) and os.path.isdir(real_cwd):
                return real_cwd
            return default_cwd
    return default_cwd


def _snippets_file_for_workspace(workspace_id: uuid.UUID) -> Path:
    safe_ws_id = uuid.UUID(str(workspace_id))
    base_dir = Path(settings.STORAGE_LOCAL_DIR) / "_terminal_snippets"
    try:
        base_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        base_dir = Path("/tmp/softforge_terminal_snippets")
        base_dir.mkdir(parents=True, exist_ok=True)
    base_str = os.path.normpath(str(base_dir))
    base_prefix = base_str if base_str.endswith(os.sep) else base_str + os.sep
    norm_file = os.path.normpath(os.path.join(base_str, f"{safe_ws_id}.json"))
    if not norm_file.startswith(base_prefix):
        raise ValueError("Caminho inválido para snippets do workspace.")
    return Path(norm_file)


def _load_workspace_snippets_state(
    workspace_id: uuid.UUID,
) -> tuple[list[TerminalSnippetItem], set[str]]:
    path = _snippets_file_for_workspace(workspace_id)
    ws_str = str(workspace_id)
    items: list[TerminalSnippetItem] = []
    seeded_ids: set[str] = set()
    dirty = False

    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = [
                    TerminalSnippetItem(**item)
                    for item in raw
                    if isinstance(item, dict)
                ]
                seeded_ids = {
                    s.id for s in items if s.id.startswith("builtin-")
                }
                dirty = True
            elif isinstance(raw, dict):
                raw_items = raw.get("items", [])
                if isinstance(raw_items, list):
                    items = [
                        TerminalSnippetItem(**item)
                        for item in raw_items
                        if isinstance(item, dict)
                    ]
                raw_seeded = raw.get("seeded_ids", [])
                if isinstance(raw_seeded, list):
                    seeded_ids = {str(x) for x in raw_seeded}
        except Exception as exc:
            logger.warning("Falha ao ler snippets do terminal (%s): %s", path, exc)

    existing_ids = {s.id for s in items}
    for idx, default_item in enumerate(DEFAULT_TERMINAL_SNIPPETS):
        bid = str(default_item["id"])
        if bid not in seeded_ids and bid not in existing_ids:
            items.append(
                TerminalSnippetItem(
                    id=bid,
                    workspace_id=ws_str,
                    title=default_item["title"],
                    command=default_item["command"],
                    description=default_item.get("description", ""),
                    category=default_item.get("category", "custom"),
                    target_profile=default_item.get("target_profile", "host_bash"),
                    cwd=default_item.get("cwd"),
                    auto_execute=bool(default_item.get("auto_execute", True)),
                    is_builtin=bool(bid.startswith("builtin-")),
                    created_at=1700000000.0 + idx,
                )
            )
            seeded_ids.add(bid)
            dirty = True

    if dirty:
        _save_workspace_snippets_state(workspace_id, items, seeded_ids)

    return items, seeded_ids


def _save_workspace_snippets_state(
    workspace_id: uuid.UUID,
    items: list[TerminalSnippetItem],
    seeded_ids: set[str],
) -> None:
    path = _snippets_file_for_workspace(workspace_id)
    payload = {
        "items": [item.model_dump(mode="json") for item in items],
        "seeded_ids": sorted(seeded_ids),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


async def list_terminal_snippets(workspace_id: uuid.UUID) -> list[TerminalSnippetItem]:
    items, _ = _load_workspace_snippets_state(workspace_id)
    return items


async def create_terminal_snippet(
    *,
    workspace_id: uuid.UUID,
    req: TerminalSnippetCreateRequest,
) -> TerminalSnippetItem:
    items, seeded_ids = _load_workspace_snippets_state(workspace_id)
    item = TerminalSnippetItem(
        id=str(uuid.uuid4()),
        workspace_id=str(workspace_id),
        title=req.title.strip(),
        command=req.command,
        description=req.description.strip(),
        category=req.category,
        target_profile=req.target_profile,
        cwd=(req.cwd or "").strip() or None,
        auto_execute=req.auto_execute,
        is_builtin=False,
        created_at=time.time(),
    )
    items.insert(0, item)
    _save_workspace_snippets_state(workspace_id, items, seeded_ids)
    return item


async def update_terminal_snippet(
    *,
    workspace_id: uuid.UUID,
    snippet_id: str,
    req: TerminalSnippetUpdateRequest,
) -> TerminalSnippetItem:
    items, seeded_ids = _load_workspace_snippets_state(workspace_id)
    target_idx = next((i for i, s in enumerate(items) if s.id == snippet_id), None)
    if target_idx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Snippet de comando não encontrado neste workspace.",
        )

    current = items[target_idx]
    updated = current.model_copy(
        update={
            "title": req.title.strip() if req.title is not None else current.title,
            "command": req.command if req.command is not None else current.command,
            "description": (
                req.description.strip()
                if req.description is not None
                else current.description
            ),
            "category": req.category if req.category is not None else current.category,
            "target_profile": (
                req.target_profile
                if req.target_profile is not None
                else current.target_profile
            ),
            "cwd": (
                (req.cwd.strip() or None) if req.cwd is not None else current.cwd
            ),
            "auto_execute": (
                req.auto_execute
                if req.auto_execute is not None
                else current.auto_execute
            ),
        }
    )
    items[target_idx] = updated
    _save_workspace_snippets_state(workspace_id, items, seeded_ids)
    return updated


async def delete_terminal_snippet(
    *,
    workspace_id: uuid.UUID,
    snippet_id: str,
) -> None:
    items, seeded_ids = _load_workspace_snippets_state(workspace_id)
    filtered = [s for s in items if s.id != snippet_id]
    if len(filtered) == len(items):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Snippet de comando não encontrado neste workspace.",
        )
    seeded_ids.add(snippet_id)
    _save_workspace_snippets_state(workspace_id, filtered, seeded_ids)


async def send_terminal_session_input(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    data: str,
    append_newline: bool = True,
    db: AsyncSession | None = None,
) -> TerminalSessionResponse:
    ws_str = str(workspace_id)
    payload_str = data
    if append_newline and not payload_str.endswith(("\n", "\r")):
        payload_str = f"{payload_str}\n"
    raw_bytes = payload_str.encode("utf-8")

    local_sess = local_pty_manager.get_session(ws_str, session_id)
    if local_sess:
        local_sess.last_activity_at = time.time()
        await local_pty_manager.write_all(local_sess, raw_bytes)
        return local_sess.to_response()

    host, port, token = _bridge_settings()
    if token:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port, limit=8 * 1024 * 1024), timeout=3.0
            )
            attach_req = {
                "auth": token,
                "cmd": "attach",
                "workspace_id": ws_str,
                "session_id": session_id,
            }
            writer.write((json.dumps(attach_req) + "\n").encode("utf-8"))
            await writer.drain()
            first_line = await asyncio.wait_for(reader.readline(), timeout=3.0)
            if first_line:
                first_msg = json.loads(first_line.decode("utf-8"))
                if first_msg.get("ok"):
                    _record_session_input(session_id, raw_bytes)
                    b64 = base64.b64encode(raw_bytes).decode("ascii")
                    writer.write(
                        (json.dumps({"type": "input", "data_b64": b64}) + "\n").encode(
                            "utf-8"
                        )
                    )
                    await writer.drain()
                    await asyncio.sleep(0.04)
                    writer.close()
                    enriched = await _enrich_host_session_dict(
                        db, workspace_id, first_msg["session"]
                    )
                    return TerminalSessionResponse(
                        **enriched, execution_target="host"
                    )
            writer.close()
        except Exception as exc:
            logger.debug("Falha ao enviar input para Host PTY Bridge: %s", exc)

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Sessão de terminal não encontrada.",
    )


async def promote_terminal_session(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    db: AsyncSession | None = None,
) -> TerminalSessionResponse:
    """Remove o marcador efêmero da sessão do drawer, promovendo-a ao Console /ia/<agente>."""
    all_sessions = await list_terminal_sessions(
        workspace_id, db=db, include_ephemeral=True
    )
    target = next((s for s in all_sessions if s.id == session_id), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sessão de terminal não encontrada.",
        )

    _clear_ephemeral_session(session_id)

    if target.execution_target == "host" and _is_agent_profile(target.profile):
        raw_payload = target.model_dump()
        enriched = await _enrich_host_session_dict(db, workspace_id, raw_payload)
        return TerminalSessionResponse(**enriched)
    return target


async def get_terminal_agent_settings(
    db: AsyncSession,
    workspace_id: uuid.UUID,
) -> TerminalAgentSettingsResponse:
    from sqlalchemy import select

    from src.slices.terminal.models import TerminalAgentSetting

    rows = (
        await db.execute(
            select(TerminalAgentSetting).where(
                TerminalAgentSetting.workspace_id == workspace_id
            )
        )
    ).scalars().all()
    row_map = {r.agent_profile: bool(r.is_enabled) for r in rows}
    catalog = await get_terminal_catalog()
    catalog_map = {p.id: p for p in catalog.profiles}
    items = []
    for prof in DRAWER_AGENT_PROFILES:
        info = catalog_map.get(prof)
        avail = info.available if info else True
        reason = info.unavailable_reason if info else None
        items.append(
            TerminalAgentSettingItem(
                agent_profile=prof,
                is_enabled=row_map.get(prof, True),
                available=avail,
                unavailable_reason=reason,
            )
        )
    return TerminalAgentSettingsResponse(items=items)


async def update_terminal_agent_settings(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    req: TerminalAgentSettingsUpdateRequest,
) -> TerminalAgentSettingsResponse:
    from sqlalchemy import select

    from src.slices.terminal.models import TerminalAgentSetting

    rows = (
        await db.execute(
            select(TerminalAgentSetting).where(
                TerminalAgentSetting.workspace_id == workspace_id
            )
        )
    ).scalars().all()
    existing_by_profile = {r.agent_profile: r for r in rows}

    next_state: dict[AgentExecutorProfile, bool] = {
        prof: bool(existing_by_profile[prof].is_enabled)
        if prof in existing_by_profile
        else True
        for prof in DRAWER_AGENT_PROFILES
    }
    for item in req.items:
        next_state[item.agent_profile] = bool(item.is_enabled)

    if sum(1 for enabled in next_state.values() if enabled) < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Mantenha pelo menos 1 agente habilitado no Terminal de Agentes.",
        )

    for prof in DRAWER_AGENT_PROFILES:
        row = existing_by_profile.get(prof)
        if row is None:
            row = TerminalAgentSetting(
                workspace_id=workspace_id,
                agent_profile=prof,
                is_enabled=next_state[prof],
                updated_by_user_id=user_id,
            )
            db.add(row)
        else:
            row.is_enabled = next_state[prof]
            row.updated_by_user_id = user_id

    await db.commit()
    catalog = await get_terminal_catalog()
    catalog_map = {p.id: p for p in catalog.profiles}
    return TerminalAgentSettingsResponse(
        items=[
            TerminalAgentSettingItem(
                agent_profile=prof,
                is_enabled=next_state[prof],
                available=catalog_map[prof].available if prof in catalog_map else True,
                unavailable_reason=catalog_map[prof].unavailable_reason if prof in catalog_map else None,
            )
            for prof in DRAWER_AGENT_PROFILES
        ]
    )


_TUI_BORDER_LINE_RE = re.compile(r"^[─━│┃╭╮╰╯┌┐└┘═║╔╗╚╝>•❯*>\s\-_]{2,}$")


def _clean_terminal_transcript(raw_text: str, max_chars: int = 24000) -> str:
    """Remove sequências ANSI e bordas decorativas TUI preservando diálogo e código."""
    if not raw_text:
        return ""
    stripped = strip_ansi_sequences(raw_text)
    cleaned_lines: list[str] = []
    blank_streak = 0
    for raw_line in stripped.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.rstrip()
        trimmed = line.strip()
        if not trimmed:
            blank_streak += 1
            if blank_streak <= 1 and cleaned_lines:
                cleaned_lines.append("")
            continue
        if _TUI_BORDER_LINE_RE.match(trimmed):
            continue
        if len(trimmed) == 1 and trimmed in "─━│┃╭╮╰╯┌┐└┘•❯":
            continue
        blank_streak = 0
        cleaned_lines.append(line)

    result = "\n".join(cleaned_lines).strip()
    if len(result) > max_chars:
        return result[-max_chars:].lstrip()
    return result


async def get_terminal_session_transcript(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    max_chars: int = 24000,
) -> str:
    """Extrai transcrição limpa do RingBuffer da sessão PTY (local ou ponte host)."""
    ws_str = str(workspace_id)
    local_sess = local_pty_manager.get_session(ws_str, session_id)
    if local_sess:
        raw = local_sess.buffer.snapshot().decode("utf-8", errors="replace")
        return _clean_terminal_transcript(raw, max_chars=max_chars)

    host, port, token = _bridge_settings()
    if token:
        writer: asyncio.StreamWriter | None = None
        try:
            reader, opened_writer = await asyncio.wait_for(
                asyncio.open_connection(host, port, limit=8 * 1024 * 1024), timeout=3.5
            )
            writer = opened_writer
            attach_req = {
                "auth": token,
                "cmd": "attach",
                "workspace_id": ws_str,
                "session_id": session_id,
            }
            opened_writer.write((json.dumps(attach_req) + "\n").encode("utf-8"))
            await opened_writer.drain()
            first_line = await asyncio.wait_for(reader.readline(), timeout=3.5)
            if first_line:
                first_msg = json.loads(first_line.decode("utf-8"))
                if first_msg.get("ok"):
                    raw_bytes = base64.b64decode(first_msg.get("data_b64", ""))
                    raw = raw_bytes.decode("utf-8", errors="replace")
                    return _clean_terminal_transcript(raw, max_chars=max_chars)
        except Exception as exc:
            logger.debug("Falha ao ler transcript via Host PTY Bridge: %s", exc)
        finally:
            if writer is not None:
                try:
                    writer.close()
                except Exception:
                    pass

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Sessão de terminal não encontrada para extração de transcrição.",
    )


