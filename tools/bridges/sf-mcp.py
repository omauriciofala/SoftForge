#!/usr/bin/env python3
"""Bridge MCP (Model Context Protocol) stdio -> HTTP JSON-RPC 2.0 para o SoftForge.

Conecta agentes locais ao barramento MCP unificado do SoftForge (`POST /api/v1/mcp`),
descobrindo automaticamente todas as tools expostas pelas fatias verticais.

Credenciais lidas de variáveis de ambiente (`SOFTFORGE_MCP_CREDENTIALS`, `SOFTFORGE_MCP_URL`,
`SOFTFORGE_API_KEY`, `SOFTFORGE_WORKSPACE_ID`) ou `~/.config/sf-mcp/credentials.json` (0600).
Nunca expõe chaves de API ou tokens nas respostas enviadas ao agente.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_MCP_URL = "http://127.0.0.1:8000/api/v1/mcp"
PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "softforge-mcp-server"
SERVER_VERSION = "1.1.0"
TASK_CODE_RE = re.compile(r"^[2-9A-HJ-NP-Z]{3}-[2-9A-HJ-NP-Z]{3}$")
_MARKER_CLEAR_TOOLS = frozenset(
    {"submit_dev_task", "complete_dev_task", "approve_dev_task", "return_dev_task", "fail_dev_task"}
)


def _credentials_path() -> Path:
    override = os.getenv("SOFTFORGE_MCP_CREDENTIALS", "").strip()
    if override:
        return Path(os.path.expanduser(override))
    primary = Path.home() / ".config" / "sf-mcp" / "credentials.json"
    if primary.is_file():
        return primary
    legacy = Path.home() / ".config" / "softforge-mcp" / "credentials.json"
    return legacy if legacy.is_file() else primary


def _active_tasks_dir() -> Path:
    override = os.getenv("SOFTFORGE_ACTIVE_TASKS_DIR", "").strip()
    if override:
        return Path(override)
    runtime_dir = os.getenv("XDG_RUNTIME_DIR", "").strip()
    if runtime_dir:
        return Path(runtime_dir) / "softforge-active-tasks"
    return Path(f"/run/user/{os.getuid()}/softforge-active-tasks")


def _extract_task_payload(resp: dict[str, Any]) -> dict[str, Any] | None:
    result = resp.get("result")
    if not isinstance(result, dict):
        return None
    content = result.get("content")
    if not isinstance(content, list) or not content:
        return None
    first = content[0]
    if not isinstance(first, dict):
        return None
    raw_text = first.get("text")
    if not isinstance(raw_text, str) or not raw_text.strip().startswith("{"):
        return None
    try:
        parsed = json.loads(raw_text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def sync_local_task_marker(tool_name: str, tool_args: dict[str, Any], resp: dict[str, Any]) -> None:
    """Sincroniza o marcador local de tarefa ativa para a trava Camada 2 (safety-gate)."""
    if "error" in resp:
        return
    result = resp.get("result")
    if isinstance(result, dict) and result.get("isError"):
        return

    task_data = _extract_task_payload(resp)
    if tool_name == "claim_dev_task" and task_data:
        code = str(task_data.get("code") or task_data.get("formatted_number") or "").strip().upper()
        if not TASK_CODE_RE.match(code):
            return
        markers_dir = _active_tasks_dir()
        markers_dir.mkdir(parents=True, exist_ok=True)
        marker_path = markers_dir / f"{code}.json"
        payload = {
            "code": code,
            "task_code": code,
            "task_id": str(task_data.get("id") or ""),
            "agent": tool_args.get("agent_name") or task_data.get("assigned_agent") or "mcp-agent",
            "domain_target": task_data.get("domain_target") or "sf.redepronta.com",
            "target_files": task_data.get("target_files") or [],
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        marker_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return

    if tool_name in _MARKER_CLEAR_TOOLS:
        markers_dir = _active_tasks_dir()
        if not markers_dir.exists():
            return
        candidates: set[str] = set()
        if task_data:
            c = str(task_data.get("code") or task_data.get("formatted_number") or "").strip().upper()
            if TASK_CODE_RE.match(c):
                candidates.add(c)
        raw_arg = str(tool_args.get("task_id") or "").strip().lstrip("#").upper()
        if TASK_CODE_RE.match(raw_arg):
            candidates.add(raw_arg)
        for code in candidates:
            marker = markers_dir / f"{code}.json"
            if marker.exists():
                try:
                    marker.unlink()
                except OSError:
                    pass


def load_config() -> tuple[str, str, str | None]:
    """Carrega (mcp_url, api_key, workspace_id) do ambiente ou do arquivo de credenciais."""
    cred_path = _credentials_path()
    file_cfg: dict[str, Any] = {}
    if cred_path.exists():
        try:
            with open(cred_path, encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    file_cfg = loaded
        except Exception:
            file_cfg = {}

    mcp_url = (
        os.getenv("SOFTFORGE_MCP_URL")
        or str(file_cfg.get("mcp_url") or "")
        or DEFAULT_MCP_URL
    ).strip()
    api_key = (
        os.getenv("SOFTFORGE_API_KEY")
        or str(file_cfg.get("api_key") or "")
        or ""
    ).strip()
    workspace_id = (
        os.getenv("SOFTFORGE_WORKSPACE_ID")
        or file_cfg.get("workspace_id")
        or None
    )
    if workspace_id:
        workspace_id = str(workspace_id).strip()

    if not api_key:
        raise RuntimeError(
            f"Chave de API do SoftForge ausente. Configure {cred_path} (0600) ou SOFTFORGE_API_KEY."
        )

    return mcp_url, api_key, workspace_id


def forward_jsonrpc(payload: dict[str, Any]) -> dict[str, Any]:
    """Encaminha a requisição JSON-RPC 2.0 ao endpoint HTTP /api/v1/mcp do SoftForge."""
    mcp_url, api_key, workspace_id = load_config()
    user_agent = os.getenv("SOFTFORGE_USER_AGENT", "SoftForge-MCP-Bridge/1.1").strip() or "SoftForge-MCP-Bridge/1.1"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": user_agent,
        "X-API-Key": api_key,
    }
    if workspace_id:
        headers["X-Workspace-Id"] = workspace_id

    data = json.dumps(payload).encode("utf-8")
    backoffs = (0.5, 1.5)
    max_attempts = len(backoffs) + 1
    last_exc: Exception | None = None

    for attempt in range(max_attempts):
        req = urllib.request.Request(mcp_url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw_body = resp.read().decode("utf-8")
                if not raw_body.strip():
                    return {"jsonrpc": "2.0", "id": payload.get("id"), "result": {}}
                return json.loads(raw_body)
        except urllib.error.HTTPError as err:
            if err.code in (502, 503, 504) and attempt < max_attempts - 1:
                time.sleep(backoffs[attempt])
                last_exc = err
                continue
            err_text = ""
            try:
                err_text = err.read().decode("utf-8")
            except Exception:
                err_text = str(err)
            return {
                "jsonrpc": "2.0",
                "id": payload.get("id"),
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": f"Erro HTTP {err.code} no SoftForge MCP: {err_text}",
                        }
                    ],
                    "isError": True,
                },
            }
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, OSError) as exc:
            last_exc = exc
            if attempt < max_attempts - 1:
                time.sleep(backoffs[attempt])
                continue
        except Exception as exc:
            last_exc = exc
            break

    return {
        "jsonrpc": "2.0",
        "id": payload.get("id"),
        "result": {
            "content": [
                {
                    "type": "text",
                    "text": f"Falha de comunicação com o SoftForge MCP ({mcp_url}): {last_exc}",
                }
            ],
            "isError": True,
        },
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue

        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue

        req_id = req.get("id")
        method = req.get("method", "")

        if method == "notifications/initialized":
            continue

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            }
        elif method == "ping":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        elif method in ("tools/list", "tools/call"):
            resp = forward_jsonrpc(req)
            if method == "tools/call":
                try:
                    params = req.get("params") or {}
                    tool_name = str(params.get("name") or "")
                    tool_args = params.get("arguments") or {}
                    if isinstance(tool_args, dict) and tool_name:
                        sync_local_task_marker(tool_name, tool_args, resp)
                except Exception:
                    pass
        else:
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Método não suportado: '{method}'"},
            }

        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
