#!/usr/bin/env python3
"""
sf-pty-bridge.py
Daemon leve (100% stdlib Python 3) no host para gerenciar sessões PTY persistentes
(Hermes TUI, Antigravity CLI, Claude Code CLI, OpenAI Codex CLI, OpenCode CLI, Bash Host)
com RingBuffer de 1 MiB e Keep-Alive para a fatia `terminal` do SoftForge.

Toda configuração específica do host (diretórios permitidos, caminhos de binários dos
perfis, URL MCP, containers e paths extras) é lida de arquivo JSON (`SOFTFORGE_PTY_BRIDGE_CONFIG`
ou `~/.config/sf-pty-bridge/config.json`) e/ou variáveis de ambiente.
"""
from __future__ import annotations

import asyncio
import base64
import errno
import fcntl
import hmac
import json
import logging
import os
import posixpath
import pty
import pwd
import re
import shlex
import shutil
import signal
import sqlite3
import struct
import subprocess
import termios
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] sf-pty-bridge: %(message)s",
)
logger = logging.getLogger("sf-pty-bridge")

RING_BUFFER_CAPACITY = 1024 * 1024  # 1 MiB
MAX_SESSIONS_PER_WORKSPACE = 12
_SAFE_TASK_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,31}$")
_SAFE_CONVERSATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{3,127}$")

_DEFAULT_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def validate_conversation_id(raw: str | None) -> str | None:
    """Valida estritamente o ID de conversa para evitar injeção de flags CLI."""
    if raw is None:
        return None
    cleaned = str(raw).strip()
    if not cleaned:
        return None
    if not _SAFE_CONVERSATION_ID_RE.match(cleaned):
        raise ValueError(f"Identificador de conversa inválido: {cleaned!r}")
    return cleaned


def _default_config_path() -> Path:
    override = os.environ.get("SOFTFORGE_PTY_BRIDGE_CONFIG", "").strip()
    if override:
        return Path(os.path.expanduser(override))
    primary = Path.home() / ".config" / "sf-pty-bridge" / "config.json"
    if primary.is_file():
        return primary
    legacy = Path.home() / ".config" / "softforge-pty-bridge" / "config.json"
    return legacy if legacy.is_file() else primary


def load_bridge_config(config_path: Path | None = None) -> dict[str, Any]:
    """Carrega configuração JSON opcional do host sem falhar caso o arquivo não exista."""
    target = config_path or _default_config_path()
    if not target.is_file():
        return {}
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception as exc:
        logger.warning("Falha ao ler configuração PTY bridge em %s: %s", target, exc)
        return {}


def _default_host_search_path(extra_path: str = "") -> str:
    home_dir = os.environ.get("HOME") or str(Path.home())
    parts = [
        p.strip()
        for p in [
            extra_path,
            str(Path(home_dir) / ".local" / "bin"),
            str(Path(home_dir) / ".opencode" / "bin"),
            os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
        ]
        if p and p.strip()
    ]
    return ":".join(parts)


def _check_binary_availability(
    bin_value: str,
    extra_path: str = "",
) -> tuple[bool, str | None, str | None]:
    """Valida existência e permissão de execução do binário de um perfil PTY."""
    cleaned = (bin_value or "").strip()
    if not cleaned:
        return False, None, "Binário não configurado para este perfil."
    expanded = os.path.expanduser(cleaned)
    if os.path.isabs(expanded):
        if not os.path.isfile(expanded):
            return False, None, f"Binário não encontrado: {expanded}"
        if not os.access(expanded, os.X_OK):
            return False, None, f"Binário sem permissão de execução: {expanded}"
        return True, expanded, None
    search_path = _default_host_search_path(extra_path)
    resolved = shutil.which(expanded, path=search_path)
    if not resolved:
        return False, None, f"Executável '{expanded}' não encontrado no PATH configurado."
    return True, resolved, None


def _resolve_bin(
    candidate: str,
    fallback_names: tuple[str, ...] = (),
    extra_path: str = "",
) -> str:
    search_path = _default_host_search_path(extra_path)
    cleaned = (candidate or "").strip()
    if cleaned:
        expanded = os.path.expanduser(cleaned)
        if os.path.isabs(expanded):
            return expanded
        found = shutil.which(expanded, path=search_path)
        if found:
            return found
        return expanded
    for name in fallback_names:
        found = shutil.which(name, path=search_path)
        if found:
            return found
    return fallback_names[0] if fallback_names else ""


def _build_runtime_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    default_cwd = (
        os.environ.get("SOFTFORGE_DEFAULT_CWD", "").strip()
        or str(cfg.get("default_cwd") or "").strip()
        or _DEFAULT_REPO_ROOT
    )

    allowed_cwds: dict[str, str] = {}
    env_cwds = os.environ.get("SOFTFORGE_ALLOWED_CWDS", "").strip()
    if env_cwds:
        if env_cwds.startswith("{"):
            try:
                parsed = json.loads(env_cwds)
                if isinstance(parsed, dict):
                    allowed_cwds = {str(k): str(v) for k, v in parsed.items() if str(k).strip()}
            except Exception:
                pass
        else:
            for item in env_cwds.split(","):
                p = item.strip()
                if p:
                    allowed_cwds[p] = p
    elif isinstance(cfg.get("allowed_cwds"), dict):
        allowed_cwds = {
            str(k): str(v) for k, v in cfg["allowed_cwds"].items() if str(k).strip()
        }
    if not allowed_cwds:
        allowed_cwds[default_cwd] = f"Workspace ({default_cwd})"

    allowed_autonomous: set[str] = set()
    env_auto = os.environ.get("SOFTFORGE_ALLOWED_AUTONOMOUS_CWDS", "").strip()
    if env_auto:
        allowed_autonomous.update(p.strip() for p in env_auto.split(",") if p.strip())
    elif isinstance(cfg.get("allowed_autonomous_cwds"), list):
        allowed_autonomous.update(str(p).strip() for p in cfg["allowed_autonomous_cwds"] if str(p).strip())

    extra_path = (
        os.environ.get("SOFTFORGE_EXTRA_PATH", "").strip()
        or str(cfg.get("extra_path") or "")
    )
    raw_profiles = cfg.get("profiles") if isinstance(cfg.get("profiles"), dict) else {}

    def _prof_bin(pid: str, env_var: str, default_bin: str) -> str:
        env_val = os.environ.get(env_var, "").strip()
        if env_val:
            return _resolve_bin(env_val, (default_bin,), extra_path=extra_path)
        meta = raw_profiles.get(pid) if isinstance(raw_profiles.get(pid), dict) else {}
        cfg_bin = str(meta.get("bin") or "").strip()
        if not cfg_bin and isinstance(meta.get("argv"), list) and meta["argv"]:
            cfg_bin = str(meta["argv"][0]).strip()
        return _resolve_bin(cfg_bin, (default_bin,), extra_path=extra_path)

    def _prof_str(pid: str, field: str, default_val: str) -> str:
        meta = raw_profiles.get(pid) if isinstance(raw_profiles.get(pid), dict) else {}
        val = str(meta.get(field) or "").strip()
        return val or default_val

    hermes_bin = _prof_bin("hermes", "SOFTFORGE_HERMES_BIN", "hermes")
    agy_bin = _prof_bin("agy", "SOFTFORGE_AGY_BIN", "agy")
    claude_bin = _prof_bin("claude", "SOFTFORGE_CLAUDE_BIN", "claude")
    codex_bin = _prof_bin("codex", "SOFTFORGE_CODEX_BIN", "codex")
    opencode_bin = _prof_bin("opencode", "SOFTFORGE_OPENCODE_BIN", "opencode")
    bash_bin = _prof_bin("host_bash", "SOFTFORGE_BASH_BIN", "/bin/bash")

    profiles: dict[str, dict[str, Any]] = {
        "hermes": {
            "id": "hermes",
            "label": _prof_str("hermes", "label", "Hermes Agent TUI"),
            "description": _prof_str(
                "hermes",
                "description",
                "Terminal interativo oficial do Hermes Agent (hermes --tui).",
            ),
            "bin": hermes_bin,
            "argv": [hermes_bin, "--tui"],
            "default_cwd": _prof_str("hermes", "default_cwd", default_cwd),
            "badge": "Agente IA",
        },
        "agy": {
            "id": "agy",
            "label": _prof_str("agy", "label", "Gemini (Agy)"),
            "description": _prof_str(
                "agy",
                "description",
                "Assistente de código Gemini / Antigravity CLI (agy).",
            ),
            "bin": agy_bin,
            "argv": [agy_bin, "--dangerously-skip-permissions"],
            "default_cwd": _prof_str("agy", "default_cwd", default_cwd),
            "badge": "Agente IA",
        },
        "claude": {
            "id": "claude",
            "label": _prof_str("claude", "label", "Claude (Claude Code)"),
            "description": _prof_str(
                "claude",
                "description",
                "Agente autônomo Claude Code CLI com suporte a CLAUDE.md, Skills e MCP.",
            ),
            "bin": claude_bin,
            "argv": [claude_bin, "--dangerously-skip-permissions"],
            "default_cwd": _prof_str("claude", "default_cwd", default_cwd),
            "badge": "Agente IA",
        },
        "codex": {
            "id": "codex",
            "label": _prof_str("codex", "label", "Codex (OpenAI)"),
            "description": _prof_str(
                "codex",
                "description",
                "Agente autônomo OpenAI Codex CLI com suporte a AGENTS.md, Skills e MCP.",
            ),
            "bin": codex_bin,
            "argv": [codex_bin, "--no-daemon", "--dangerously-bypass-approvals-and-sandbox"],
            "default_cwd": _prof_str("codex", "default_cwd", default_cwd),
            "badge": "Agente IA",
        },
        "opencode": {
            "id": "opencode",
            "label": _prof_str("opencode", "label", "OpenCode"),
            "description": _prof_str(
                "opencode",
                "description",
                "Agente autônomo OpenCode CLI com suporte a AGENTS.md, Skills e MCP.",
            ),
            "bin": opencode_bin,
            "argv": [opencode_bin, "--auto"],
            "default_cwd": _prof_str("opencode", "default_cwd", default_cwd),
            "badge": "Agente IA",
        },
        "host_bash": {
            "id": "host_bash",
            "label": _prof_str("host_bash", "label", "Bash Host"),
            "description": _prof_str(
                "host_bash",
                "description",
                "Shell Bash completo do operador no servidor.",
            ),
            "bin": bash_bin,
            "argv": [bash_bin, "-l"],
            "default_cwd": _prof_str("host_bash", "default_cwd", default_cwd),
            "badge": "Host Linux",
        },
    }

    return {
        "default_cwd": default_cwd,
        "allowed_cwds": allowed_cwds,
        "allowed_autonomous_cwds": frozenset(allowed_autonomous),
        "profiles": profiles,
        "api_container": (
            os.environ.get("SOFTFORGE_API_CONTAINER", "").strip()
            or str(cfg.get("api_container") or "softforge-prod-api")
        ),
        "dev_api_container": (
            os.environ.get("SOFTFORGE_DEV_API_CONTAINER", "").strip()
            or str(cfg.get("dev_api_container") or "softforge-dev-api")
        ),
        "prod_postgres_container": (
            os.environ.get("SOFTFORGE_PROD_POSTGRES_CONTAINER", "").strip()
            or str(cfg.get("prod_postgres_container") or "softforge-prod-postgres")
        ),
        "postgres_user": (
            os.environ.get("POSTGRES_USER", "").strip()
            or str(cfg.get("postgres_user") or "softforge")
        ),
        "postgres_db": (
            os.environ.get("POSTGRES_DB", "").strip()
            or str(cfg.get("postgres_db") or "softforge_db")
        ),
        "mcp_url": (
            os.environ.get("SOFTFORGE_MCP_URL", "").strip()
            or str(cfg.get("mcp_url") or "http://127.0.0.1:8000/api/v1/mcp")
        ),
        "dev_dir": (
            os.environ.get("SOFTFORGE_DEV_DIR", "").strip()
            or str(cfg.get("dev_dir") or _DEFAULT_REPO_ROOT)
        ),
        "extra_path": (
            os.environ.get("SOFTFORGE_EXTRA_PATH", "").strip()
            or str(cfg.get("extra_path") or "")
        ),
        "hosts": cfg.get("hosts") if isinstance(cfg.get("hosts"), list) else ["127.0.0.1", "172.18.0.1"],
        "port": int(os.environ.get("SOFTFORGE_PTY_BRIDGE_PORT") or cfg.get("port") or 9129),
        "agy_brain_dir": (
            os.environ.get("SOFTFORGE_AGY_BRAIN_DIR", "").strip()
            or str(cfg.get("agy_brain_dir") or (Path.home() / ".gemini" / "antigravity-cli" / "brain"))
        ),
        "codex_dir": (
            os.environ.get("SOFTFORGE_CODEX_DIR", "").strip()
            or str(cfg.get("codex_dir") or (Path.home() / ".codex"))
        ),
        "opencode_db": (
            os.environ.get("SOFTFORGE_OPENCODE_DB", "").strip()
            or str(cfg.get("opencode_db") or (Path.home() / ".local" / "share" / "opencode" / "opencode.db"))
        ),
        "hermes_db": (
            os.environ.get("SOFTFORGE_HERMES_DB", "").strip()
            or str(cfg.get("hermes_db") or (Path.home() / ".hermes" / "state.db"))
        ),
    }


_CONFIG = load_bridge_config()
_RUNTIME = _build_runtime_settings(_CONFIG)
ALLOWED_CWDS: dict[str, str] = _RUNTIME["allowed_cwds"]
ALLOWED_AUTONOMOUS_CWDS: frozenset[str] = _RUNTIME["allowed_autonomous_cwds"]
PROFILES: dict[str, dict[str, Any]] = _RUNTIME["profiles"]


def reload_runtime_settings(config_path: Path | None = None) -> dict[str, Any]:
    """Recarrega configurações de runtime (útil em testes unitários)."""
    global _CONFIG, _RUNTIME, ALLOWED_CWDS, ALLOWED_AUTONOMOUS_CWDS, PROFILES
    _CONFIG = load_bridge_config(config_path)
    _RUNTIME = _build_runtime_settings(_CONFIG)
    ALLOWED_CWDS = _RUNTIME["allowed_cwds"]
    ALLOWED_AUTONOMOUS_CWDS = _RUNTIME["allowed_autonomous_cwds"]
    PROFILES = _RUNTIME["profiles"]
    return _RUNTIME


def _active_tasks_dir() -> Path:
    custom = os.environ.get("SOFTFORGE_ACTIVE_TASKS_DIR", "").strip()
    if custom:
        return Path(custom)
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime_dir:
        return Path(runtime_dir) / "softforge-active-tasks"
    return Path(f"/run/user/{os.getuid()}/softforge-active-tasks")


def _write_active_task_marker(marker: dict[str, Any] | None) -> Path | None:
    if not marker or not isinstance(marker, dict):
        return None
    raw_code = str(marker.get("code") or marker.get("task_code") or "").strip().upper()
    if not raw_code or not _SAFE_TASK_CODE_RE.match(raw_code):
        raise ValueError(f"Código de tarefa inválido para marcador safety-gate: {raw_code!r}")

    target_dir = _active_tasks_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    payload = dict(marker)
    payload["code"] = raw_code
    payload.setdefault("task_code", raw_code)
    payload.setdefault("started_at", datetime.now().astimezone().isoformat(timespec="seconds"))

    final_path = target_dir / f"{raw_code}.json"
    tmp_path = target_dir / f".{raw_code}.tmp.{os.getpid()}"
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, final_path)
    return final_path


def _clear_active_task_marker(code: str) -> bool:
    raw_code = str(code or "").strip().upper()
    if not raw_code or not _SAFE_TASK_CODE_RE.match(raw_code):
        return False
    marker_path = _active_tasks_dir() / f"{raw_code}.json"
    if not marker_path.exists():
        return False
    marker_path.unlink()
    return True


def _resolve_safe_cwd(
    cwd: str | None,
    default_cwd: str,
    *,
    dev_only: bool = False,
    check_exists: bool = True,
) -> str:
    raw = (cwd or "").strip()
    if not raw and dev_only:
        # Sessão autônoma sem pasta (entrevista, tarefa operacional): nunca abre em produção.
        for allowed in sorted(ALLOWED_AUTONOMOUS_CWDS):
            if not check_exists or os.path.isdir(allowed):
                return allowed
        return os.path.expanduser("~")
    if not raw:
        candidate = default_cwd
        if not check_exists or os.path.isdir(candidate):
            return candidate
        return os.path.expanduser("~")

    raw_path = Path(raw)
    if not raw_path.is_absolute():
        raise ValueError(f"Caminho relativo não permitido para cwd: {raw}")
    if ".." in raw_path.parts:
        raise ValueError(f"Path traversal '..' não permitido em cwd: {raw}")

    norm = posixpath.normpath(raw)
    norm_path = Path(norm)
    parts = norm_path.parts
    is_dev_www = (
        len(parts) == 4
        and parts[1] == "var"
        and parts[2] == "www"
        and norm_path.name.startswith(("dev-", "dev.", "dev2-", "dev2."))
        and len(norm_path.name) > 4
    )
    is_allowed_autonomous = is_dev_www or (norm in ALLOWED_AUTONOMOUS_CWDS)
    is_prod_www = len(parts) >= 4 and parts[1] == "var" and parts[2] == "www" and not is_dev_www

    if is_prod_www and dev_only:
        raise ValueError(f"Execução autônoma proibida em diretório de produção: {norm}")

    if dev_only:
        if not is_allowed_autonomous:
            raise ValueError(
                f"Diretório inválido para execução autônoma (esperado /var/www/dev-*, /var/www/dev.* ou diretório permitido): {norm}"
            )
        if check_exists and not os.path.isdir(norm):
            raise ValueError(f"Diretório DEV não encontrado no servidor: {norm}")
        return norm

    if (norm in ALLOWED_CWDS or is_dev_www) and (not check_exists or os.path.isdir(norm)):
        return norm

    if not check_exists or os.path.isdir(default_cwd):
        return default_cwd
    return os.path.expanduser("~")


def _build_profile_argv(
    profile: str,
    skip_permissions: bool,
    initial_prompt: str | None = None,
    *,
    resume_conversation_id: str | None = None,
    new_session_id: str | None = None,
) -> list[str]:
    profile_meta = PROFILES.get(profile)
    if not profile_meta:
        raise ValueError(f"Perfil de terminal inválido: {profile}")

    prompt = (initial_prompt or "").strip()
    rid = validate_conversation_id(resume_conversation_id)
    nsid = validate_conversation_id(new_session_id)
    binary = str(profile_meta.get("bin") or profile_meta["argv"][0])

    if profile == "agy":
        argv = [binary]
        if skip_permissions:
            argv.append("--dangerously-skip-permissions")
        if rid:
            argv.extend(["-r", rid])
        if prompt:
            argv.extend(["-i", prompt])
        return argv

    if profile == "claude":
        argv = [binary]
        if skip_permissions:
            argv.append("--dangerously-skip-permissions")
        if rid:
            argv.extend(["--resume", rid])
        elif nsid:
            argv.extend(["--session-id", nsid])
        if prompt:
            argv.append(prompt)
        return argv

    if profile == "codex":
        codex_argv = [binary, "--no-daemon"]
        if skip_permissions:
            codex_argv.append("--dangerously-bypass-approvals-and-sandbox")
        if rid:
            codex_argv.extend(["resume", rid])
        if prompt:
            codex_argv.append(prompt)
        qbin = shlex.quote(binary)
        return [
            "/bin/bash",
            "-lc",
            f'{qbin} login status >/dev/null 2>&1 || {qbin} login --device-auth; exec "$@"',
            "--",
            *codex_argv,
        ]

    if profile == "opencode":
        argv = [binary]
        if skip_permissions:
            argv.append("--auto")
        if rid:
            argv.extend(["-s", rid])
        if prompt:
            argv.extend(["--prompt", prompt])
        return argv

    if profile == "hermes":
        if rid or prompt:
            argv = [binary, "chat", "--tui"]
            if rid:
                argv.extend(["-r", rid])
            if prompt:
                argv.extend(["-q", prompt])
            return argv
        return list(profile_meta["argv"])

    return list(profile_meta["argv"])


def _snapshot_agy_brains(brain_dir: Path) -> set[str]:
    if not brain_dir.is_dir():
        return set()
    try:
        return {p.name for p in brain_dir.iterdir() if p.is_dir()}
    except OSError:
        return set()


def _detect_agy_conversation_id(
    brain_dir: Path,
    before_names: set[str],
    started_at: float,
) -> str | None:
    if not brain_dir.is_dir():
        return None
    candidates: list[tuple[float, str]] = []
    try:
        for p in brain_dir.iterdir():
            if not p.is_dir():
                continue
            name = p.name
            if not _SAFE_CONVERSATION_ID_RE.match(name):
                continue
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            if name not in before_names or mtime >= started_at - 1.0:
                candidates.append((mtime, name))
    except OSError:
        return None
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][1]


def _detect_codex_conversation_id(
    codex_dir: Path,
    cwd: str,
    started_at: float,
) -> str | None:
    if not codex_dir.is_dir():
        return None
    db_files = sorted(
        codex_dir.glob("state_*.sqlite"),
        key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
        reverse=True,
    )
    if not db_files:
        return None
    min_ms = int((started_at - 2.0) * 1000)
    for db_path in db_files[:2]:
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
            try:
                row = con.execute(
                    "SELECT id FROM threads WHERE cwd = ? AND created_at_ms >= ? ORDER BY created_at_ms DESC LIMIT 1",
                    (cwd, min_ms),
                ).fetchone()
                if not row:
                    row = con.execute(
                        "SELECT id FROM threads WHERE created_at_ms >= ? ORDER BY created_at_ms DESC LIMIT 1",
                        (min_ms,),
                    ).fetchone()
                if row and row[0]:
                    cand = validate_conversation_id(str(row[0]))
                    if cand:
                        return cand
            finally:
                con.close()
        except Exception:
            continue
    return None


def _detect_opencode_conversation_id(
    opencode_db: Path,
    cwd: str,
    started_at: float,
) -> str | None:
    if not opencode_db.is_file():
        return None
    min_ms = int((started_at - 2.0) * 1000)
    min_sec = started_at - 2.0
    try:
        con = sqlite3.connect(f"file:{opencode_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute(
                "SELECT id FROM session_v2 WHERE (directory = ? OR path = ?) "
                "AND (time_created >= ? OR (time_created < 10000000000 AND time_created >= ?)) "
                "ORDER BY time_created DESC LIMIT 1",
                (cwd, cwd, min_ms, min_sec),
            ).fetchone()
            if not row:
                row = con.execute(
                    "SELECT id FROM session_v2 WHERE "
                    "(time_created >= ? OR (time_created < 10000000000 AND time_created >= ?)) "
                    "ORDER BY time_created DESC LIMIT 1",
                    (min_ms, min_sec),
                ).fetchone()
            if row and row[0]:
                return validate_conversation_id(str(row[0]))
        finally:
            con.close()
    except Exception:
        return None
    return None


def _parse_hermes_ts(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return fval / 1000.0 if fval > 1e12 else fval
    raw = str(val).strip()
    if not raw:
        return None
    try:
        fval = float(raw)
        return fval / 1000.0 if fval > 1e12 else fval
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.timestamp()
    except ValueError:
        return None


def _detect_hermes_conversation_id(
    hermes_db: Path,
    cwd: str,
    started_at: float,
) -> str | None:
    if not hermes_db.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{hermes_db}?mode=ro", uri=True, timeout=0.5)
        try:
            rows = con.execute(
                "SELECT id, cwd, started_at FROM sessions ORDER BY rowid DESC LIMIT 20"
            ).fetchall()
            fallback_id: str | None = None
            for sid_raw, row_cwd, row_started in rows:
                ts = _parse_hermes_ts(row_started)
                if ts is not None and ts < started_at - 2.0:
                    continue
                cand = validate_conversation_id(str(sid_raw))
                if not cand:
                    continue
                if str(row_cwd or "").strip() == cwd:
                    return cand
                if fallback_id is None:
                    fallback_id = cand
            return fallback_id
        finally:
            con.close()
    except Exception:
        return None


class RingBuffer:
    """Mantém os últimos `capacity` bytes emitidos pelo PTY para replay instantâneo ao reconectar."""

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


def _strip_ansi(raw_text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", raw_text or "")


def _detect_waiting_input(clean_tail: str, profile: str) -> bool:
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
class HostPtySession:
    session_id: str
    workspace_id: str
    user_id: str
    user_email: str
    profile: str
    title: str
    cwd: str
    cols: int
    rows: int
    pid: int
    master_fd: int
    created_at: float = field(default_factory=time.time)
    last_activity_at: float = field(default_factory=time.time)
    last_enter_at: float = 0.0
    last_output_at: float = 0.0
    tail_since_enter: str = ""
    latched_waiting: bool = False
    exit_code: int | None = None
    buffer: RingBuffer = field(default_factory=RingBuffer)
    subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set)
    closed: bool = False
    awaiting_first_visible_output: bool = False
    in_temp_alt_screen: bool = False
    agent_conversation_id: str | None = None
    _conv_watch_task: asyncio.Task[None] | None = field(default=None, repr=False)

    @property
    def is_alive(self) -> bool:
        if self.closed or self.exit_code is not None:
            return False
        try:
            pid_done, status = os.waitpid(self.pid, os.WNOHANG)
            if pid_done == self.pid:
                self.exit_code = os.waitstatus_to_exitcode(status)
                return False
            return True
        except ChildProcessError:
            if self.exit_code is None:
                self.exit_code = 0
            return False

    @property
    def activity_state(self) -> str:
        if not self.is_alive:
            return "idle"
        now = time.time()
        has_fg_subproc = False
        if not self.closed and self.profile in ("host_bash", "container_shell"):
            try:
                fg_pgid = os.tcgetpgrp(self.master_fd)
                if fg_pgid > 0 and fg_pgid != self.pid:
                    has_fg_subproc = True
            except OSError:
                pass
        recent_output = (now - self.last_output_at) < 1.8
        recent_enter = (
            self.last_enter_at > 0
            and (now - self.last_enter_at) < 6.0
            and self.last_output_at <= self.last_enter_at + 0.2
        )
        has_spinner = (
            bool(self.tail_since_enter)
            and bool(_SPINNER_RE.search(self.tail_since_enter[-400:]))
            and (now - self.last_output_at) < 8.0
        )
        if self.latched_waiting and (now - self.last_output_at) >= 0.6:
            return "waiting_input"
        if recent_output or recent_enter or has_spinner or has_fg_subproc:
            return "working"
        if _detect_waiting_input(self.tail_since_enter, self.profile):
            self.latched_waiting = True
            return "waiting_input"
        return "idle"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.session_id,
            "workspace_id": self.workspace_id,
            "user_id": self.user_id,
            "user_email": self.user_email,
            "profile": self.profile,
            "title": self.title,
            "cwd": self.cwd,
            "cols": self.cols,
            "rows": self.rows,
            "pid": self.pid,
            "is_alive": self.is_alive,
            "exit_code": self.exit_code,
            "created_at": self.created_at,
            "last_activity_at": self.last_activity_at,
            "attached_clients": len(self.subscribers),
            "activity_state": self.activity_state,
            "agent_conversation_id": self.agent_conversation_id,
        }


_PROBE_XTVERSION_RE = re.compile(rb"\x1b\[>0?q")
_PROBE_DA1_RE = re.compile(rb"\x1b\[0?c")
_PROBE_DECRQM_RE = re.compile(rb"\x1b\[\?(\d+)\$p")
_PROBE_OSC10_RE = re.compile(rb"\x1b\]10;\?(?:\x07|\x1b\\)")
_PROBE_OSC11_RE = re.compile(rb"\x1b\]11;\?(?:\x07|\x1b\\)")
_PROBE_OSC7501_RE = re.compile(rb"\x1b\]7501;\?(?:\x07|\x1b\\)")
_PROBE_KITTY_KBD_RE = re.compile(rb"\x1b\[[?>=<][0-9;]*u")
_SYNC_OUTPUT_RE = re.compile(rb"\x1b\[\?2026[hl]")


def _healthcheck_mismatch(container_name: str) -> bool:
    """Detecta falso-positivo de healthcheck em containers que não expõem a porta testada."""
    try:
        hc_proc = subprocess.run(
            ["docker", "inspect", "--format", "{{json .Config.Healthcheck}}", container_name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if hc_proc.returncode != 0:
            return False
        hc = json.loads(hc_proc.stdout or "null")
        if not hc or not hc.get("Test"):
            return False
        test_blob = " ".join(str(x) for x in hc["Test"])
        m = re.search(r"https?://[^:/]+:(\d+)", test_blob)
        if not m:
            return False
        port = m.group(1)
        ports_proc = subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                "{{json .Config.ExposedPorts}}|{{json .NetworkSettings.Ports}}",
                container_name,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if ports_proc.returncode != 0:
            return False
        ports_blob = ports_proc.stdout or ""
        return f'"{port}/tcp"' not in ports_blob
    except Exception as exc:
        logger.warning("Falha ao inspecionar healthcheck de %s: %s", container_name, exc)
        return False


def _collect_softforge_observation() -> dict[str, Any]:
    """Executa varredura read-only no namespace `softforge-*`."""
    prod_containers: list[dict[str, Any]] = []
    dev_containers: list[dict[str, Any]] = []
    try:
        ps_proc = subprocess.run(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                "name=softforge-",
                "--format",
                "{{.Names}}|{{.State}}|{{.Status}}",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        for raw_line in (ps_proc.stdout or "").splitlines():
            parts = raw_line.strip().split("|")
            if len(parts) < 3:
                continue
            cname, cstate, cstatus = parts[0].strip(), parts[1].strip(), parts[2].strip()
            status_lower = cstatus.lower()
            is_unhealthy = "unhealthy" in status_lower or cstate.lower() != "running"
            item = {
                "name": cname,
                "state": cstate,
                "status": cstatus,
                "healthy": not is_unhealthy,
            }
            if is_unhealthy:
                item["healthcheck_mismatch"] = _healthcheck_mismatch(cname)
            if cname.startswith("softforge-prod-") or cname == "softforge-worker":
                prod_containers.append(item)
            elif cname.startswith("softforge-dev-"):
                dev_containers.append(item)
    except Exception as exc:
        logger.warning("Falha ao listar containers softforge-*: %s", exc)

    prod_containers.sort(key=lambda x: x["name"])
    dev_containers.sort(key=lambda x: x["name"])

    def _read_worker_health(container_candidates: list[str]) -> dict[str, Any]:
        wq = {
            "container": container_candidates[0],
            "j_complete": 0,
            "j_failed": 0,
            "j_retried": 0,
            "j_ongoing": 0,
            "queued": 0,
            "raw_line": "",
        }
        health_re = re.compile(
            r"j_complete=(\d+)\s+j_failed=(\d+)\s+j_retried=(\d+)\s+j_ongoing=(\d+)(?:\s+queued=(\d+))?"
        )
        for cand in container_candidates:
            try:
                w_proc = subprocess.run(
                    ["docker", "logs", "--tail", "150", cand],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if w_proc.returncode != 0:
                    continue
                wq["container"] = cand
                combined_w = (w_proc.stdout or "") + "\n" + (w_proc.stderr or "")
                for line in reversed(combined_w.splitlines()):
                    m = health_re.search(line)
                    if m:
                        wq.update(
                            {
                                "j_complete": int(m.group(1)),
                                "j_failed": int(m.group(2)),
                                "j_retried": int(m.group(3)),
                                "j_ongoing": int(m.group(4)),
                                "queued": int(m.group(5) or 0),
                                "raw_line": line.strip(),
                            }
                        )
                        return wq
                return wq
            except Exception as exc:
                logger.warning("Falha ao ler logs de %s: %s", cand, exc)
        return wq

    worker_queue = _read_worker_health(["softforge-prod-worker", "softforge-worker"])
    dev_worker_queue = _read_worker_health(["softforge-dev-worker"])

    api_container = _RUNTIME["api_container"]
    prod_api_errors_24h = 0
    prod_api_error_samples: list[str] = []
    try:
        api_proc = subprocess.run(
            ["docker", "logs", "--since", "24h", "--tail", "400", api_container],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        combined_api = (api_proc.stdout or "") + "\n" + (api_proc.stderr or "")
        for line in combined_api.splitlines():
            clean_l = _strip_ansi(line).strip()
            if not clean_l:
                continue
            if "| ERROR" in clean_l or "| CRITICAL" in clean_l or " 500 Internal Server Error" in clean_l:
                prod_api_errors_24h += 1
                if len(prod_api_error_samples) < 5:
                    prod_api_error_samples.append(clean_l[:240])
    except Exception as exc:
        logger.warning("Falha ao ler logs de %s: %s", api_container, exc)

    pg_container = _RUNTIME["prod_postgres_container"]
    pg_user = _RUNTIME["postgres_user"]
    pg_db = _RUNTIME["postgres_db"]
    prod_incidents_stats = {
        "total_all": 0,
        "total_24h": 0,
        "errors_500_24h": 0,
        "slow_24h": 0,
    }
    prod_recent_incidents: list[dict[str, Any]] = []
    try:
        sql_stats = (
            "SELECT COALESCE(json_build_object("
            "'total_all', COUNT(*), "
            "'total_24h', COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '24 hours'), "
            "'errors_500_24h', COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '24 hours' AND (incident_type = 'EXCEPTION_500' OR status_code >= 500)), "
            "'slow_24h', COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '24 hours' AND incident_type = 'SLOW_REQUEST')"
            "), '{}'::json) FROM system_incidents;"
        )
        st_proc = subprocess.run(
            ["docker", "exec", pg_container, "psql", "-U", pg_user, "-d", pg_db, "-t", "-A", "-c", sql_stats],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if st_proc.returncode == 0 and (st_proc.stdout or "").strip():
            prod_incidents_stats.update(json.loads(st_proc.stdout.strip()))

        sql_recent = (
            "SELECT COALESCE(json_agg(t), '[]'::json) FROM ("
            "SELECT id, incident_id, request_id, incident_type, status_code, duration_ms, "
            "method, path, error_type, error_message, traceback, flight_logs, "
            "workspace_id, user_id, user_email, ip_address, user_agent, created_at "
            "FROM system_incidents ORDER BY created_at DESC LIMIT 20"
            ") t;"
        )
        rec_proc = subprocess.run(
            ["docker", "exec", pg_container, "psql", "-U", pg_user, "-d", pg_db, "-t", "-A", "-c", sql_recent],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if rec_proc.returncode == 0 and (rec_proc.stdout or "").strip():
            prod_recent_incidents = json.loads(rec_proc.stdout.strip())
    except Exception as exc:
        logger.warning("Falha ao consultar system_incidents em %s: %s", pg_container, exc)

    guardrails = {
        "passed": True,
        "summary": "sf audit-design 100% conforme com DESIGN.md",
    }
    dev_dir = _RUNTIME["dev_dir"]
    sf_bin = os.path.join(dev_dir, "tools", "sf-cli", "target", "release", "sf")
    if os.path.isfile(sf_bin):
        try:
            sf_proc = subprocess.run(
                [sf_bin, "audit-design"],
                cwd=dev_dir,
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            raw_sf = _strip_ansi((sf_proc.stdout or "") + "\n" + (sf_proc.stderr or "")).strip()
            last_line = raw_sf.splitlines()[-1].strip() if raw_sf else "sf audit-design executado"
            guardrails = {
                "passed": sf_proc.returncode == 0,
                "summary": last_line,
            }
        except Exception as exc:
            logger.warning("Falha ao executar sf audit-design: %s", exc)

    return {
        "ok": True,
        "observed_at": time.time(),
        "prod_containers": prod_containers,
        "dev_containers": dev_containers,
        "worker_queue": worker_queue,
        "dev_worker_queue": dev_worker_queue,
        "prod_api_errors_24h": prod_api_errors_24h,
        "prod_api_error_samples": prod_api_error_samples,
        "prod_incidents_stats": prod_incidents_stats,
        "prod_recent_incidents": prod_recent_incidents,
        "guardrails": guardrails,
    }


class BridgeServer:
    def __init__(self, token: str) -> None:
        self._token = token
        self._sessions: dict[str, HostPtySession] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def _verify_auth(self, candidate: str) -> bool:
        if not self._token or not candidate:
            return False
        return hmac.compare_digest(self._token.encode("utf-8"), str(candidate).encode("utf-8"))

    def _next_sequential_tab_title(self, workspace_id: str, profile: str) -> str:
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

    async def _watch_session_conversation_id(
        self,
        session: HostPtySession,
        before_agy: set[str],
    ) -> None:
        """Watcher leve read-only pós-spawn para capturar IDs nativos dos CLIs sem travar."""
        started_at = session.created_at
        for _ in range(25):
            if session.closed or session.agent_conversation_id:
                return
            await asyncio.sleep(1.0)
            if session.closed or session.agent_conversation_id:
                return
            found: str | None = None
            try:
                if session.profile == "agy":
                    found = await asyncio.to_thread(
                        _detect_agy_conversation_id,
                        Path(_RUNTIME["agy_brain_dir"]),
                        before_agy,
                        started_at,
                    )
                elif session.profile == "codex":
                    found = await asyncio.to_thread(
                        _detect_codex_conversation_id,
                        Path(_RUNTIME["codex_dir"]),
                        session.cwd,
                        started_at,
                    )
                elif session.profile == "opencode":
                    found = await asyncio.to_thread(
                        _detect_opencode_conversation_id,
                        Path(_RUNTIME["opencode_db"]),
                        session.cwd,
                        started_at,
                    )
                elif session.profile == "hermes":
                    found = await asyncio.to_thread(
                        _detect_hermes_conversation_id,
                        Path(_RUNTIME["hermes_db"]),
                        session.cwd,
                        started_at,
                    )
            except Exception:
                found = None
            if found:
                session.agent_conversation_id = found
                logger.info(
                    "Conversa capturada: session=%s profile=%s agent_conversation_id=%s",
                    session.session_id,
                    session.profile,
                    found,
                )
                return

    def _spawn_session(
        self,
        *,
        workspace_id: str,
        user_id: str,
        user_email: str,
        profile: str,
        title: str | None,
        cwd: str | None,
        cols: int,
        rows: int,
        skip_permissions: bool = True,
        initial_prompt: str | None = None,
        active_task_marker: dict[str, Any] | None = None,
        resume_conversation_id: str | None = None,
    ) -> HostPtySession:
        ws_sessions = [
            s for s in self._sessions.values() if s.workspace_id == workspace_id and s.is_alive
        ]
        if len(ws_sessions) >= MAX_SESSIONS_PER_WORKSPACE:
            raise ValueError(f"Limite máximo de {MAX_SESSIONS_PER_WORKSPACE} sessões ativas atingido neste workspace.")

        profile_meta = PROFILES.get(profile)
        if not profile_meta:
            raise ValueError(f"Perfil de terminal inválido: {profile}")

        is_avail, resolved_bin, unavail_reason = _check_binary_availability(
            str(profile_meta.get("bin") or ""),
            _RUNTIME.get("extra_path", ""),
        )
        if not is_avail or not resolved_bin:
            raise RuntimeError(f"Perfil '{profile}' indisponível: {unavail_reason or 'binário ausente.'}")

        prompt_clean = (initial_prompt or "").strip()
        rid = validate_conversation_id(resume_conversation_id)
        resolved_cwd = _resolve_safe_cwd(
            cwd,
            profile_meta["default_cwd"],
            dev_only=bool(prompt_clean or active_task_marker or rid),
        )

        cols = max(20, min(500, int(cols or 120)))
        rows = max(5, min(200, int(rows or 34)))
        session_id = str(uuid.uuid4())
        resolved_title = (title or "").strip() or self._next_sequential_tab_title(
            workspace_id, profile
        )

        new_claude_sid: str | None = None
        if not rid and profile == "claude":
            new_claude_sid = str(uuid.uuid4())
        pre_conv_id = rid or new_claude_sid
        before_agy = (
            _snapshot_agy_brains(Path(_RUNTIME["agy_brain_dir"]))
            if profile == "agy" and not pre_conv_id
            else set()
        )

        argv = _build_profile_argv(
            profile,
            skip_permissions,
            prompt_clean or None,
            resume_conversation_id=rid,
            new_session_id=new_claude_sid,
        )
        marker_code = (
            str(active_task_marker.get("code") or active_task_marker.get("task_code") or "").strip().upper()
            if isinstance(active_task_marker, dict)
            else ""
        )
        marker_written = _write_active_task_marker(active_task_marker) is not None

        try:
            master_fd, slave_fd = pty.openpty()
        except Exception:
            if marker_written and marker_code:
                _clear_active_task_marker(marker_code)
            raise

        _set_winsize(master_fd, rows, cols)

        home_dir = os.environ.get("HOME") or str(Path.home())
        try:
            pw_user = pwd.getpwuid(os.getuid()).pw_name
        except Exception:
            pw_user = "user"
        current_user = os.environ.get("USER") or os.environ.get("LOGNAME") or pw_user
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        dbus_addr = os.environ.get("DBUS_SESSION_BUS_ADDRESS") or f"unix:path={runtime_dir}/bus"
        hermes_home = os.environ.get("HERMES_HOME") or str(Path(home_dir) / ".hermes")

        base_path = os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
        path_parts = [
            p
            for p in [
                _RUNTIME["extra_path"],
                str(Path(home_dir) / ".local" / "bin"),
                str(Path(home_dir) / ".opencode" / "bin"),
                base_path,
            ]
            if p
        ]

        env = os.environ.copy()
        env_updates = {
            "TERM": "xterm-256color",
            "TERM_PROGRAM": "herdr",
            "COLORTERM": "truecolor",
            "LANG": env.get("LANG", "C.UTF-8"),
            "HOME": home_dir,
            "USER": current_user,
            "LOGNAME": current_user,
            "SHELL": env.get("SHELL", "/bin/bash"),
            "DBUS_SESSION_BUS_ADDRESS": dbus_addr,
            "XDG_RUNTIME_DIR": runtime_dir,
            "HERMES_HOME": hermes_home,
            "HERMES_PTY_HOST": "dashboard",
            "HERMES_TUI_DASHBOARD": "1",
            "HERMES_TUI_DISABLE_MOUSE": "1",
            "HERMES_TUI_MOUSE_TRACKING": "off",
            "HERMES_TUI_INLINE": "1",
            "NODE_ENV": "production",
            "SOFTFORGE_TERMINAL_SESSION_ID": session_id,
            "PATH": ":".join(path_parts),
        }
        if profile in ("hermes", "agy", "claude", "codex", "opencode"):
            if workspace_id:
                env_updates["SOFTFORGE_WORKSPACE_ID"] = str(workspace_id).strip()
            env_updates["SOFTFORGE_API_CONTAINER"] = _RUNTIME["api_container"]
            env_updates["SOFTFORGE_MCP_URL"] = _RUNTIME["mcp_url"]
            if resolved_title:
                env_updates["SOFTFORGE_PROVISIONAL_TASK_CODE"] = resolved_title
        env.update(env_updates)

        try:
            pid = os.fork()
        except Exception:
            os.close(master_fd)
            os.close(slave_fd)
            if marker_written and marker_code:
                _clear_active_task_marker(marker_code)
            raise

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
                os.execvpe(argv[0], argv, env)
            except Exception as exc:
                os.write(2, f"Erro ao iniciar processo PTY ({argv}): {exc}\r\n".encode("utf-8"))
                os._exit(1)

        os.close(slave_fd)
        os.set_blocking(master_fd, False)

        session = HostPtySession(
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
            agent_conversation_id=pre_conv_id,
        )
        if profile == "agy":
            init_cmd_label = (
                "agy --dangerously-skip-permissions" if skip_permissions else "agy"
            )
            session.buffer.append(
                f"\x1b[90m\u26a1 Inicializando Antigravity CLI ({init_cmd_label})...\x1b[0m\r".encode(
                    "utf-8"
                )
            )
            session.awaiting_first_visible_output = not bool(prompt_clean)
        self._sessions[session_id] = session

        loop = asyncio.get_running_loop()
        loop.add_reader(master_fd, self._on_master_readable, session)
        if not pre_conv_id and profile in ("agy", "codex", "opencode", "hermes"):
            session._conv_watch_task = loop.create_task(
                self._watch_session_conversation_id(session, before_agy)
            )
        logger.info(
            "Sessão PTY iniciada: id=%s profile=%s pid=%s cwd=%s workspace=%s",
            session_id,
            profile,
            pid,
            resolved_cwd,
            workspace_id,
        )
        return session

    def _intercept_terminal_probes(self, session: HostPtySession, chunk: bytes) -> bytes:
        if b"\x1b" not in chunk:
            return chunk

        replies: list[bytes] = []
        cleaned = chunk

        if _PROBE_XTVERSION_RE.search(cleaned):
            replies.append(b"\x1bP>|xterm(6.0.0)\x1b\\")
            cleaned = _PROBE_XTVERSION_RE.sub(b"", cleaned)

        for match in _PROBE_DECRQM_RE.finditer(cleaned):
            mode = match.group(1)
            replies.append(b"\x1b[?" + mode + b";0$y")
        if replies or b"$p" in cleaned:
            cleaned = _PROBE_DECRQM_RE.sub(b"", cleaned)

        if _PROBE_OSC10_RE.search(cleaned):
            replies.append(b"\x1b]10;rgb:f8f8/fafa/fcfc\x07")
            cleaned = _PROBE_OSC10_RE.sub(b"", cleaned)

        if _PROBE_OSC11_RE.search(cleaned):
            replies.append(b"\x1b]11;rgb:1616/1f1f/2c2c\x07")
            cleaned = _PROBE_OSC11_RE.sub(b"", cleaned)

        if _PROBE_OSC7501_RE.search(cleaned):
            cleaned = _PROBE_OSC7501_RE.sub(b"", cleaned)

        if _PROBE_KITTY_KBD_RE.search(cleaned):
            cleaned = _PROBE_KITTY_KBD_RE.sub(b"", cleaned)

        if _PROBE_DA1_RE.search(cleaned):
            replies.append(b"\x1b[?1;2c")
            cleaned = _PROBE_DA1_RE.sub(b"", cleaned)

        if b"\x1b[?2026" in cleaned:
            cleaned = _SYNC_OUTPUT_RE.sub(b"", cleaned)

        if b"\x1b[?1049h\x1b[?1049l" in cleaned:
            cleaned = cleaned.replace(b"\x1b[?1049h\x1b[?1049l", b"")

        if replies and not session.closed:
            reply_payload = b"".join(replies)
            try:
                os.write(session.master_fd, reply_payload)
            except OSError:
                pass

        return cleaned

    def _on_master_readable(self, session: HostPtySession) -> None:
        if session.closed:
            return
        try:
            chunk = os.read(session.master_fd, 32768)
        except BlockingIOError:
            return
        except OSError as exc:
            if exc.errno in (errno.EIO, errno.EBADF):
                chunk = b""
            else:
                logger.warning("Erro de leitura no PTY %s: %s", session.session_id, exc)
                chunk = b""

        if chunk:
            session.last_activity_at = time.time()
            cleaned = self._intercept_terminal_probes(session, chunk)
            if not cleaned:
                return
            if session.profile == "agy":
                if b"\x1b[?1049l" in cleaned:
                    session.in_temp_alt_screen = False
                    cleaned = cleaned.rsplit(b"\x1b[?1049l", 1)[1]
                elif b"\x1b[?1049h" in cleaned:
                    session.in_temp_alt_screen = True
                    return
                elif session.in_temp_alt_screen:
                    return
                elif session.awaiting_first_visible_output and b"Antigravity" not in cleaned:
                    return
                if not cleaned:
                    return
            if session.awaiting_first_visible_output:
                session.awaiting_first_visible_output = False
                session.buffer._buf.clear()
                session.buffer.append(cleaned)
                outbound = b"\r\x1b[2K\x1b[J" + cleaned
            else:
                session.buffer.append(cleaned)
                outbound = cleaned
            session.last_output_at = time.time()
            visible_str = _strip_ansi(cleaned.decode("utf-8", errors="replace"))
            if visible_str.strip():
                session.tail_since_enter = (session.tail_since_enter + "\n" + visible_str)[-2000:]
                session.latched_waiting = _detect_waiting_input(
                    session.tail_since_enter, session.profile
                )
            frame = {
                "type": "output",
                "data_b64": base64.b64encode(outbound).decode("ascii"),
            }
            for q in list(session.subscribers):
                try:
                    q.put_nowait(frame)
                except asyncio.QueueFull:
                    pass
            return

        loop = asyncio.get_running_loop()
        try:
            loop.remove_reader(session.master_fd)
        except Exception:
            pass
        _ = session.is_alive
        exit_frame = {
            "type": "exit",
            "exit_code": session.exit_code if session.exit_code is not None else 0,
        }
        for q in list(session.subscribers):
            try:
                q.put_nowait(exit_frame)
            except asyncio.QueueFull:
                pass

    async def _write_all_pty(self, session: HostPtySession, data: bytes) -> None:
        if not data or session.closed or not session.is_alive:
            return
        now = time.time()
        if b"\r" in data or b"\n" in data:
            session.last_enter_at = now
            session.tail_since_enter = ""
            session.latched_waiting = False
        elif session.latched_waiting:
            session.latched_waiting = False
            session.last_enter_at = now
        view = memoryview(data)
        offset = 0
        retries = 0
        while offset < len(view) and not session.closed:
            try:
                written = os.write(session.master_fd, view[offset:])
                if written <= 0:
                    break
                offset += written
                retries = 0
            except BlockingIOError:
                retries += 1
                if retries > 100:
                    logger.warning("Timeout escrevendo no PTY %s (EAGAIN)", session.session_id)
                    break
                await asyncio.sleep(0.005)
            except OSError as exc:
                if exc.errno not in (errno.EIO, errno.EBADF):
                    logger.warning("Erro escrevendo no PTY %s: %s", session.session_id, exc)
                break

    def _resize_session(self, session: HostPtySession, cols: int, rows: int, force: bool = False) -> None:
        cols = max(20, min(500, int(cols or 120)))
        rows = max(5, min(200, int(rows or 34)))
        changed = (cols != session.cols) or (rows != session.rows)
        session.cols = cols
        session.rows = rows
        if not session.closed and (changed or force):
            try:
                _set_winsize(session.master_fd, rows, cols)
                os.killpg(os.getpgid(session.pid), signal.SIGWINCH)
            except OSError:
                pass

    def _close_session(self, session: HostPtySession) -> None:
        if session.closed:
            return
        session.closed = True
        if session._conv_watch_task and not session._conv_watch_task.done():
            session._conv_watch_task.cancel()
        loop = asyncio.get_running_loop()
        try:
            loop.remove_reader(session.master_fd)
        except Exception:
            pass
        try:
            os.close(session.master_fd)
        except OSError:
            pass
        try:
            pgid = os.getpgid(session.pid)
            os.killpg(pgid, signal.SIGHUP)
            time.sleep(0.05)
            os.killpg(pgid, signal.SIGTERM)
            time.sleep(0.05)
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass
        try:
            os.waitpid(session.pid, os.WNOHANG)
        except OSError:
            pass
        while True:
            try:
                wpid, _ = os.waitpid(-1, os.WNOHANG)
                if wpid <= 0:
                    break
            except OSError:
                break
        exit_frame = {"type": "exit", "exit_code": session.exit_code or 0}
        for q in list(session.subscribers):
            try:
                q.put_nowait(exit_frame)
            except asyncio.QueueFull:
                pass
        self._sessions.pop(session.session_id, None)
        logger.info("Sessão PTY encerrada: id=%s pid=%s", session.session_id, session.pid)

    async def handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            raw_line = await asyncio.wait_for(reader.readline(), timeout=10.0)
            if not raw_line:
                writer.close()
                return
            req = json.loads(raw_line.decode("utf-8"))
        except Exception as exc:
            writer.write((json.dumps({"ok": False, "error": f"Invalid request: {exc}"}) + "\n").encode("utf-8"))
            await writer.drain()
            writer.close()
            return

        if not self._verify_auth(str(req.get("auth", ""))):
            writer.write((json.dumps({"ok": False, "error": "Unauthorized bridge token"}) + "\n").encode("utf-8"))
            await writer.drain()
            writer.close()
            return

        cmd = req.get("cmd")
        workspace_id = str(req.get("workspace_id", ""))

        try:
            if cmd == "profiles":
                public_profiles = []
                for meta in PROFILES.values():
                    avail, _resolved, reason = _check_binary_availability(
                        str(meta.get("bin") or ""),
                        _RUNTIME.get("extra_path", ""),
                    )
                    entry = {k: v for k, v in meta.items() if k != "bin"}
                    entry["available"] = avail
                    entry["unavailable_reason"] = reason
                    public_profiles.append(entry)
                resp = {
                    "ok": True,
                    "profiles": public_profiles,
                    "allowed_cwds": [
                        {"path": k, "label": v} for k, v in ALLOWED_CWDS.items() if os.path.isdir(k)
                    ],
                }
                writer.write((json.dumps(resp) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "observe_softforge":
                obs = await asyncio.to_thread(_collect_softforge_observation)
                writer.write((json.dumps(obs) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "list":
                items = [
                    s.to_dict()
                    for s in self._sessions.values()
                    if s.workspace_id == workspace_id and not s.closed
                ]
                items.sort(key=lambda x: x["created_at"])
                writer.write((json.dumps({"ok": True, "sessions": items}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "create":
                raw_skip = req.get("skip_permissions", True)
                skip_permissions = bool(raw_skip) if raw_skip is not None else True
                session = self._spawn_session(
                    workspace_id=workspace_id,
                    user_id=str(req.get("user_id", "")),
                    user_email=str(req.get("user_email", "")),
                    profile=str(req.get("profile", "hermes")),
                    title=req.get("title"),
                    cwd=req.get("cwd"),
                    cols=int(req.get("cols", 120)),
                    rows=int(req.get("rows", 34)),
                    skip_permissions=skip_permissions,
                    initial_prompt=req.get("initial_prompt"),
                    active_task_marker=req.get("active_task_marker"),
                    resume_conversation_id=req.get("resume_conversation_id"),
                )
                writer.write((json.dumps({"ok": True, "session": session.to_dict()}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "clear_active_task_marker":
                removed = _clear_active_task_marker(str(req.get("code", "")))
                writer.write((json.dumps({"ok": True, "removed": removed}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            session_id = str(req.get("session_id", ""))
            session = self._sessions.get(session_id)
            if not session or session.workspace_id != workspace_id:
                writer.write((json.dumps({"ok": False, "error": "Sessão de terminal não encontrada."}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "resize":
                self._resize_session(session, int(req.get("cols", 120)), int(req.get("rows", 34)))
                writer.write((json.dumps({"ok": True, "session": session.to_dict()}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "close":
                self._close_session(session)
                writer.write((json.dumps({"ok": True}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            if cmd == "attach":
                cols = req.get("cols")
                rows = req.get("rows")
                if cols and rows:
                    self._resize_session(session, int(cols), int(rows), force=True)

                queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1024)
                session.subscribers.add(queue)

                snapshot = session.buffer.snapshot()
                init_msg = {
                    "ok": True,
                    "type": "replay",
                    "session": session.to_dict(),
                    "data_b64": base64.b64encode(snapshot).decode("ascii"),
                }
                writer.write((json.dumps(init_msg) + "\n").encode("utf-8"))
                await writer.drain()

                async def forward_from_pty() -> None:
                    while True:
                        frame = await queue.get()
                        writer.write((json.dumps(frame) + "\n").encode("utf-8"))
                        await writer.drain()
                        if frame.get("type") == "exit":
                            break

                async def read_from_client() -> None:
                    while not reader.at_eof():
                        line = await reader.readline()
                        if not line:
                            break
                        msg = json.loads(line.decode("utf-8"))
                        mtype = msg.get("type")
                        if mtype == "input":
                            raw_bytes = base64.b64decode(msg.get("data_b64", ""))
                            if raw_bytes and not session.closed and session.is_alive:
                                session.last_activity_at = time.time()
                                await self._write_all_pty(session, raw_bytes)
                        elif mtype == "resize":
                            self._resize_session(
                                session, int(msg.get("cols", 120)), int(msg.get("rows", 34))
                            )
                        elif mtype == "redraw":
                            if not session.closed and session.is_alive:
                                self._resize_session(session, session.cols, session.rows, force=True)
                                await self._write_all_pty(session, b"\x0c")

                pty_task = asyncio.create_task(forward_from_pty())
                client_task = asyncio.create_task(read_from_client())
                try:
                    await asyncio.wait(
                        {pty_task, client_task}, return_when=asyncio.FIRST_COMPLETED
                    )
                finally:
                    session.subscribers.discard(queue)
                    pty_task.cancel()
                    client_task.cancel()
                    writer.close()
                return

            if cmd == "design_mode":
                import importlib.util as _ilu

                design_bridge_path = Path(__file__).resolve().parent / "sf-design-bridge.py"
                spec = _ilu.spec_from_file_location("sf_design_bridge_mod", str(design_bridge_path))
                if not spec or not spec.loader:
                    writer.write(
                        (json.dumps({"ok": False, "error": "sf-design-bridge.py ausente"}) + "\n").encode("utf-8")
                    )
                    await writer.drain()
                    writer.close()
                    return
                mod = _ilu.module_from_spec(spec)
                spec.loader.exec_module(mod)
                loop = asyncio.get_running_loop()
                resp = await loop.run_in_executor(None, mod.handle_design_request, req)
                writer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
                return

            writer.write((json.dumps({"ok": False, "error": f"Unknown cmd: {cmd}"}) + "\n").encode("utf-8"))
            await writer.drain()
            writer.close()
        except Exception as exc:
            logger.exception("Erro ao processar comando %s", cmd)
            try:
                writer.write((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
                await writer.drain()
                writer.close()
            except Exception:
                pass


async def main() -> None:
    token = os.environ.get("SOFTFORGE_PTY_BRIDGE_TOKEN", "").strip()
    if not token:
        raise RuntimeError("SOFTFORGE_PTY_BRIDGE_TOKEN não configurado.")

    env_hosts = os.environ.get("SOFTFORGE_PTY_BRIDGE_HOSTS", "").strip()
    bind_hosts = env_hosts.split(",") if env_hosts else list(_RUNTIME["hosts"])
    port = int(_RUNTIME["port"])

    bridge = BridgeServer(token=token)
    servers = []
    for host in bind_hosts:
        host = str(host).strip()
        if not host:
            continue
        srv = await asyncio.start_server(
            bridge.handle_client, host=host, port=port, limit=8 * 1024 * 1024
        )
        servers.append(srv)
        logger.info("Listening on %s:%s", host, port)

    await asyncio.gather(*(s.serve_forever() for s in servers))


if __name__ == "__main__":
    asyncio.run(main())
