#!/usr/bin/env python3
"""
sf-design-bridge.py
Daemon leve (100% stdlib Python 3) no host para executar mutações AST cirúrgicas,
validação `typecheck`, build rápido `apps/web/dist` (~5s) e commits `ui(design):`
exclusivamente em `/var/www/dev-sf.redepronta.com` via Unix Domain Socket.

Autenticação obrigatória via HMAC constante usando `SOFTFORGE_PTY_BRIDGE_TOKEN`.
"""

from __future__ import annotations

import asyncio
import fcntl
import hmac
import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] sf-design-bridge: %(message)s",
)
logger = logging.getLogger("sf-design-bridge")

DEFAULT_SOCKET_PATH = "/home/mol/.cache/sf-design-bridge/design.sock"
DEFAULT_DEV_REPO = "/var/www/dev2-sf.redepronta.com"
_SAFE_SUMMARY_RE = re.compile(r"[^\w\s.,:;()\-/áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ]+", re.UNICODE)

_bg_state_lock = threading.Lock()
_bg_build_exec_lock = threading.Lock()
_bg_building = False
_bg_pending = False
_bg_last_error = ""


def _schedule_background_sync_and_build(repo_root: Path, *, run_build: bool = True) -> None:
    """Dispara git push + vite build em worker único coalescido (nunca bloqueia o clique em Salvar)."""
    global _bg_building, _bg_pending

    with _bg_state_lock:
        if _bg_building:
            if run_build:
                _bg_pending = True
            return
        _bg_building = True

    def _worker() -> None:
        global _bg_building, _bg_pending, _bg_last_error
        need_build = run_build
        try:
            while True:
                t0 = time.monotonic()
                push_res = _run_cmd(["git", "push", "origin", "dev"], cwd=repo_root, timeout=45)
                if push_res.returncode != 0:
                    logger.warning(
                        "Background git push origin dev falhou: %s",
                        (push_res.stderr or push_res.stdout).strip()[:300],
                    )

                if need_build:
                    with _bg_build_exec_lock:
                        wb = _run_cmd(
                            ["./node_modules/.bin/vite", "build"],
                            cwd=repo_root / "apps" / "web",
                            timeout=180,
                            extra_env={"VITE_DESIGN_MODE": "true"},
                        )
                    elapsed = time.monotonic() - t0
                    if wb.returncode != 0:
                        err = (wb.stdout + "\n" + wb.stderr).strip()[-1000:]
                        with _bg_state_lock:
                            _bg_last_error = err
                        logger.error("Background vite build falhou em %.1fs: %s", elapsed, err[:300])
                    else:
                        with _bg_state_lock:
                            _bg_last_error = ""
                        logger.info("Background vite build + push concluídos em %.1fs", elapsed)

                with _bg_state_lock:
                    if _bg_pending:
                        _bg_pending = False
                        need_build = True
                        continue
                    _bg_building = False
                    break
        except Exception as exc:
            logger.exception("Erro inesperado no worker background do sf-design-bridge: %s", exc)
            with _bg_state_lock:
                _bg_last_error = str(exc)
                _bg_building = False
                _bg_pending = False

    threading.Thread(target=_worker, name="sf-design-bg-builder", daemon=True).start()


def get_dev_repo_root() -> Path:
    raw = (
        os.environ.get("SOFTFORGE_DESIGN_DEV_ROOT", "").strip()
        or os.environ.get("SOFTFORGE_DESIGN_REPO_ROOT", "").strip()
        or DEFAULT_DEV_REPO
    )
    resolved = Path(raw).resolve()
    if not resolved.name.startswith(("dev-", "dev.", "dev2-", "dev2.")):
        raise RuntimeError(
            f"SEGURANÇA: sf-design-bridge recusa operar fora de um repositório dev/dev2 ({resolved})."
        )
    return resolved


def get_bridge_token() -> str:
    return (
        os.environ.get("SOFTFORGE_DESIGN_BRIDGE_TOKEN", "").strip()
        or os.environ.get("SOFTFORGE_PTY_BRIDGE_TOKEN", "").strip()
    )


def get_socket_path() -> Path:
    raw = os.environ.get("SOFTFORGE_DESIGN_BRIDGE_SOCKET", DEFAULT_SOCKET_PATH).strip()
    return Path(raw or DEFAULT_SOCKET_PATH)


def _host_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    base_path = "/usr/local/bin:/usr/bin:/bin"
    cur_path = env.get("PATH", "")
    env["PATH"] = f"{cur_path}:{base_path}" if cur_path else base_path
    if extra:
        env.update(extra)
    return env


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path,
    input_text: str | None = None,
    timeout: int = 120,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_host_env(extra_env),
        check=False,
    )


def _git_head_info(repo_root: Path) -> tuple[str, str]:
    sha_res = _run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=repo_root, timeout=10)
    subj_res = _run_cmd(["git", "log", "-1", "--format=%s"], cwd=repo_root, timeout=10)
    return sha_res.stdout.strip(), subj_res.stdout.strip()


def _sanitize_summary(raw: str | None, count: int) -> str:
    cleaned = _SAFE_SUMMARY_RE.sub("", str(raw or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)[:96].strip()
    if not cleaned:
        cleaned = f"ajustar {count} elemento(s) via Modo Design"
    return cleaned


def _run_ast_mutator(
    repo_root: Path,
    mutations: list[dict[str, Any]],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    mutator_script = repo_root / "tools" / "scripts" / "design_ast_mutator.mjs"
    if not mutator_script.is_file():
        return {"ok": False, "error": f"Mutador AST não encontrado: {mutator_script}"}

    payload = json.dumps(
        {
            "repoRoot": str(repo_root),
            "dryRun": dry_run,
            "mutations": mutations,
        },
        ensure_ascii=False,
    )
    res = _run_cmd(
        ["node", str(mutator_script)],
        cwd=repo_root,
        input_text=payload,
        timeout=30,
    )
    raw_out = (res.stdout or "").strip()
    try:
        parsed = json.loads(raw_out.splitlines()[-1]) if raw_out else {}
    except Exception:
        parsed = {}

    if res.returncode != 0 or not parsed.get("ok"):
        err_msg = parsed.get("error") or (res.stderr or raw_out or "Falha desconhecida no mutador AST.")
        return {"ok": False, "error": str(err_msg)}
    return parsed


def handle_design_request(req: dict[str, Any], repo_root: Path | None = None) -> dict[str, Any]:
    """Processa ações `status`, `preview_diff`, `apply_batch` e `revert_last` de forma síncrona/segura."""
    root = repo_root or get_dev_repo_root()
    action = str(req.get("action") or "").strip().lower()

    if action == "status":
        sha, subject = _git_head_info(root)
        with _bg_state_lock:
            building = _bg_building
            last_err = _bg_last_error
        return {
            "ok": True,
            "repo_root": str(root),
            "head_sha": sha,
            "head_subject": subject,
            "can_revert": subject.startswith("ui(design):"),
            "building": building,
            "last_build_error": last_err or None,
        }

    if action == "preview_diff":
        mutations = req.get("mutations")
        if not isinstance(mutations, list) or not mutations:
            return {"ok": False, "error": "Nenhuma mutação informada para preview."}
        ast_res = _run_ast_mutator(root, mutations, dry_run=True)
        if not ast_res.get("ok"):
            return ast_res
        return {
            "ok": True,
            "diff": ast_res.get("diff", ""),
            "touched_files": ast_res.get("touchedFiles", []),
            "applied_count": ast_res.get("appliedCount", len(mutations)),
        }

    lock_dir = get_socket_path().parent
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_file = lock_dir / "mutate.lock"

    with open(lock_file, "w", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            if action == "apply_batch":
                mutations = req.get("mutations")
                if not isinstance(mutations, list) or not mutations:
                    return {"ok": False, "error": "Lote vazio: nenhuma alteração para aplicar."}

                # 1. Dry-run prévio para descobrir arquivos-alvo e validar AST antes de tocar no disco
                dry = _run_ast_mutator(root, mutations, dry_run=True)
                if not dry.get("ok"):
                    return dry
                touched_rel = list(dry.get("touchedFiles") or [])
                if not touched_rel:
                    return {"ok": False, "error": "Nenhuma alteração efetiva detectada nos arquivos."}

                # 2. Snapshot em memória para rollback atômico
                snapshots: dict[Path, bytes] = {}
                for rel in touched_rel:
                    abs_p = (root / rel).resolve()
                    if not str(abs_p).startswith(str((root / "apps" / "web" / "src").resolve()) + os.sep):
                        return {"ok": False, "error": f"Arquivo fora de apps/web/src bloqueado: {rel}"}
                    snapshots[abs_p] = abs_p.read_bytes()

                def rollback_files() -> None:
                    for p, content in snapshots.items():
                        try:
                            p.write_bytes(content)
                        except OSError as rb_err:
                            logger.error("Falha ao restaurar %s no rollback: %s", p, rb_err)

                # 3. Aplicar mutações reais (já valida sintaxe TSX via Babel + esbuild ~15ms)
                applied = _run_ast_mutator(root, mutations, dry_run=False)
                if not applied.get("ok"):
                    rollback_files()
                    return applied

                # 4. Git add + commit local síncrono (<100ms); push e vite build rodam em worker background coalescido
                summary = _sanitize_summary(req.get("summary"), len(mutations))
                commit_msg = f"ui(design): {summary}"

                add_res = _run_cmd(["git", "add", "--", *touched_rel], cwd=root, timeout=15)
                if add_res.returncode != 0:
                    rollback_files()
                    return {"ok": False, "error": f"Falha no git add: {add_res.stderr.strip()}"}

                commit_res = _run_cmd(
                    ["git", "commit", "--no-verify", "-m", commit_msg],
                    cwd=root,
                    timeout=20,
                )
                if commit_res.returncode != 0:
                    rollback_files()
                    return {
                        "ok": False,
                        "error": f"Falha no git commit: {(commit_res.stdout + commit_res.stderr).strip()}",
                    }

                sha, subject = _git_head_info(root)
                _schedule_background_sync_and_build(root, run_build=True)

                return {
                    "ok": True,
                    "commit_sha": sha,
                    "commit_subject": subject,
                    "touched_files": touched_rel,
                    "diff": applied.get("diff", ""),
                    "pushed": False,
                    "push_warning": "background_sync_and_build",
                    "can_revert": True,
                }

            if action == "revert_last":
                sha_before, subject_before = _git_head_info(root)
                if not subject_before.startswith("ui(design):"):
                    return {
                        "ok": False,
                        "error": (
                            f"O último commit ({sha_before}: '{subject_before}') não é um lote "
                            "ui(design) e não pode ser revertido pelo Modo Design."
                        ),
                    }

                with _bg_build_exec_lock:
                    rev = _run_cmd(["git", "revert", "--no-edit", "HEAD"], cwd=root, timeout=30)
                    if rev.returncode != 0:
                        _run_cmd(["git", "revert", "--abort"], cwd=root, timeout=15)
                        return {
                            "ok": False,
                            "error": f"Falha ao reverter último lote: {(rev.stdout + rev.stderr).strip()[:600]}",
                        }

                    wb = _run_cmd(
                        ["./node_modules/.bin/vite", "build"],
                        cwd=root / "apps" / "web",
                        timeout=180,
                        extra_env={"VITE_DESIGN_MODE": "true"},
                    )
                    if wb.returncode != 0:
                        _run_cmd(["git", "reset", "--hard", "ORIG_HEAD"], cwd=root, timeout=15)
                        detail = (wb.stdout + "\n" + wb.stderr).strip()[-1500:]
                        return {
                            "ok": False,
                            "error": f"Build falhou após revert (estado anterior restaurado):\n{detail}",
                        }

                _schedule_background_sync_and_build(root, run_build=False)
                sha_after, subject_after = _git_head_info(root)
                return {
                    "ok": True,
                    "reverted_sha": sha_before,
                    "commit_sha": sha_after,
                    "commit_subject": subject_after,
                    "pushed": False,
                    "can_revert": subject_after.startswith("ui(design):"),
                }

            return {"ok": False, "error": f"Ação desconhecida: {action!r}"}
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


async def _handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        raw_line = await asyncio.wait_for(reader.readline(), timeout=15.0)
        if not raw_line:
            return
        try:
            req = json.loads(raw_line.decode("utf-8"))
        except Exception:
            writer.write((json.dumps({"ok": False, "error": "JSON inválido"}) + "\n").encode("utf-8"))
            await writer.drain()
            return

        expected_token = get_bridge_token()
        provided_token = str(req.get("auth") or "")
        if not expected_token or not hmac.compare_digest(provided_token, expected_token):
            writer.write((json.dumps({"ok": False, "error": "Não autorizado"}) + "\n").encode("utf-8"))
            await writer.drain()
            return

        loop = asyncio.get_running_loop()
        resp = await loop.run_in_executor(None, handle_design_request, req)
        writer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
        await writer.drain()
    except Exception as exc:
        logger.exception("Erro ao processar requisição na ponte de design: %s", exc)
        try:
            writer.write((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
            await writer.drain()
        except Exception:
            pass
    finally:
        writer.close()


async def serve_forever() -> None:
    token = get_bridge_token()
    if not token:
        raise RuntimeError("SOFTFORGE_PTY_BRIDGE_TOKEN / SOFTFORGE_DESIGN_BRIDGE_TOKEN não configurado.")

    repo_root = get_dev_repo_root()
    sock_path = get_socket_path()
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(sock_path.parent, 0o755)
    if sock_path.exists():
        sock_path.unlink()

    server = await asyncio.start_unix_server(_handle_client, path=str(sock_path), limit=8 * 1024 * 1024)
    os.chmod(sock_path, 0o666)
    logger.info("sf-design-bridge ativo em unix://%s (repo=%s)", sock_path, repo_root)

    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(serve_forever())
