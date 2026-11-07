from __future__ import annotations

import asyncio
import base64
import errno
import fcntl
import json
import logging
import os
import pty
import shutil
import signal
import struct
import termios
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, WebSocket, WebSocketDisconnect, status

from src.slices.terminal.schemas import (
    TerminalAllowedCwd,
    TerminalCatalogResponse,
    TerminalProfileInfo,
    TerminalProfileType,
    TerminalSessionCreateRequest,
    TerminalSessionResponse,
)

logger = logging.getLogger(__name__)

RING_BUFFER_CAPACITY = 1024 * 1024  # 1 MiB
MAX_LOCAL_SESSIONS_PER_WORKSPACE = 12

DEFAULT_HOST_CWDS: list[tuple[str, str]] = [
    ("/home/mol", "Home do Operador (/home/mol)"),
    ("/home/mol/Dev/CoreDebian", "Governança CoreDebian (/home/mol/Dev/CoreDebian)"),
    (
        "/var/www/dev-softforge.redepronta.com",
        "SoftForge — DEV (/var/www/dev-softforge.redepronta.com)",
    ),
    (
        "/var/www/dev-conversa.redepronta.com",
        "Conversa — DEV (/var/www/dev-conversa.redepronta.com)",
    ),
    ("/var/www/dev-rdo.redepronta.com", "RDO — DEV (/var/www/dev-rdo.redepronta.com)"),
    ("/var/www/dev-chat.redepronta.com", "Chat — DEV (/var/www/dev-chat.redepronta.com)"),
    ("/app", "Container API (/app)"),
]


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
        return json.loads(raw_line.decode("utf-8"))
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
            is_alive=self.is_alive,
            exit_code=self.exit_code,
            created_at=self.created_at,
            last_activity_at=self.last_activity_at,
            attached_clients=len(self.subscribers),
            execution_target="container",
        )


class LocalPtyManager:
    def __init__(self) -> None:
        self._sessions: dict[str, LocalPtySession] = {}

    def list_for_workspace(self, workspace_id: str) -> list[TerminalSessionResponse]:
        items = [
            s.to_response()
            for s in self._sessions.values()
            if s.workspace_id == workspace_id and not s.closed
        ]
        items.sort(key=lambda x: x.created_at)
        return items

    def get_session(self, workspace_id: str, session_id: str) -> LocalPtySession | None:
        sess = self._sessions.get(session_id)
        if not sess or sess.workspace_id != workspace_id or sess.closed:
            return None
        return sess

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
        resolved_cwd = cwd if (cwd and os.path.isdir(cwd)) else os.getcwd()
        session_id = str(uuid.uuid4())
        resolved_title = (title or "").strip() or (
            "Container Shell (API)" if profile == "container_shell" else f"Terminal ({profile})"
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
                os.killpg(os.getpgid(sess.pid), signal.SIGWINCH)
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
            os.killpg(pgid, signal.SIGHUP)
            os.killpg(pgid, signal.SIGTERM)
        except OSError:
            pass
        try:
            os.waitpid(sess.pid, os.WNOHANG)
        except OSError:
            pass
        self._sessions.pop(sess.session_id, None)


local_pty_manager = LocalPtyManager()


async def get_terminal_catalog() -> TerminalCatalogResponse:
    bridge_res = await _bridge_rpc({"cmd": "profiles"}, timeout=1.5)
    host_connected = bool(bridge_res and bridge_res.get("ok"))

    profiles: list[TerminalProfileInfo] = [
        TerminalProfileInfo(
            id="hermes",
            label="Hermes Agent TUI",
            description="Terminal interativo oficial do Hermes Agent (hermes --tui) conectado ao gateway local do agy1.",
            default_cwd="/home/mol",
            badge="Agente IA",
            available=True,
        ),
        TerminalProfileInfo(
            id="agy",
            label="Antigravity CLI (agy)",
            description="Assistente de código Antigravity CLI no servidor agy1 com suporte a ditado de voz (/voice).",
            default_cwd="/home/mol/Dev/CoreDebian",
            badge="Agente IA",
            available=True,
        ),
        TerminalProfileInfo(
            id="host_bash",
            label="Bash Host (agy1)",
            description="Shell Bash interativo do operador mol no servidor agy1 (acesso a herdr, docker, git e scripts).",
            default_cwd="/home/mol/Dev/CoreDebian",
            badge="Host Linux",
            available=True,
        ),
        TerminalProfileInfo(
            id="container_shell",
            label="Container Shell (API)",
            description="Shell isolado dentro do container da API do SoftForge (/app).",
            default_cwd="/app",
            badge="Container",
            available=True,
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

    return TerminalCatalogResponse(
        host_bridge_connected=host_connected,
        profiles=profiles,
        allowed_cwds=cwds,
    )


async def list_terminal_sessions(workspace_id: uuid.UUID) -> list[TerminalSessionResponse]:
    ws_str = str(workspace_id)
    results: list[TerminalSessionResponse] = []

    bridge_res = await _bridge_rpc({"cmd": "list", "workspace_id": ws_str}, timeout=2.0)
    if bridge_res and bridge_res.get("ok"):
        for raw in bridge_res.get("sessions", []):
            results.append(
                TerminalSessionResponse(
                    **raw,
                    execution_target="host",
                )
            )

    results.extend(local_pty_manager.list_for_workspace(ws_str))
    results.sort(key=lambda x: x.created_at)
    return results


async def create_terminal_session(
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user_email: str,
    req: TerminalSessionCreateRequest,
) -> TerminalSessionResponse:
    ws_str = str(workspace_id)

    if req.profile != "container_shell":
        bridge_res = await _bridge_rpc(
            {
                "cmd": "create",
                "workspace_id": ws_str,
                "user_id": str(user_id),
                "user_email": user_email,
                "profile": req.profile,
                "title": req.title,
                "cwd": req.cwd,
                "cols": req.cols,
                "rows": req.rows,
            },
            timeout=4.0,
        )
        if bridge_res:
            if not bridge_res.get("ok"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=bridge_res.get("error", "Falha ao criar sessão PTY no host."),
                )
            return TerminalSessionResponse(**bridge_res["session"], execution_target="host")

    # Fallback local ou container_shell explícito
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
    return local_sess.to_response()


async def resize_terminal_session(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
    cols: int,
    rows: int,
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
        return TerminalSessionResponse(**bridge_res["session"], execution_target="host")

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Sessão de terminal não encontrada.",
    )


async def close_terminal_session(
    *,
    workspace_id: uuid.UUID,
    session_id: str,
) -> None:
    ws_str = str(workspace_id)
    local_sess = local_pty_manager.get_session(ws_str, session_id)
    if local_sess:
        local_pty_manager.close(local_sess)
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

    raw_replay = base64.b64decode(first_msg.get("data_b64", ""))
    await websocket.send_json(
        {
            "type": "replay",
            "session": {**first_msg["session"], "execution_target": "host"},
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
                else:
                    b64 = base64.b64encode(
                        str(msg.get("data", "")).encode("utf-8")
                    ).decode("ascii")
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
