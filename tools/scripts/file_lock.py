"""SoftForge - Utilitário Canônico de Lock de Arquivos para Multi-Agentes.

Implementa o protocolo de lock definido em .agents/rules/file-locking.md:
- Normalização determinística de caminhos entre SOs (POSIX, lowercase, sanitização)
- Controle de timeout para recuperação segura de locks travados (stale locks)
- Invariante de lock único por agente
- Auditoria de metadados via JSON UTF-8
"""

import argparse
import json
import os
import re
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT_SECONDS = 600  # 10 minutos


def get_repo_root() -> Path:
    """Localiza a raiz do repositório Git."""
    current = Path(__file__).resolve().parent
    while current != current.parent:
        if (current / ".git").exists() or (current / "AGENTS.md").exists():
            return current
        current = current.parent
    return Path(__file__).resolve().parent.parent.parent


def normalize_file_path(file_path: str | Path, repo_root: Path | None = None) -> tuple[str, str]:
    """Normaliza o caminho do arquivo para o padrão determinístico de lock.

    Retorna:
        tuple[str, str]: (caminho_relativo_canonico, nome_do_arquivo_lock)
    """
    root = (repo_root or get_repo_root()).resolve()
    target = Path(str(file_path).replace("\\", "/"))

    if target.is_absolute():
        target_abs = target.resolve()
    else:
        try:
            cwd = Path.cwd().resolve()
            cwd.relative_to(root)
            # CWD está dentro do root
            candidate = (cwd / target).resolve()
            if candidate.exists():
                target_abs = candidate
            else:
                target_abs = (root / target).resolve()
        except ValueError:
            # CWD fora do root (ex: diretório temporário de testes)
            target_abs = (root / target).resolve()

    # No Windows, garante maiúscula no drive letter para compatibilidade com relative_to
    if sys.platform == "win32":
        root_str = str(root)
        target_str = str(target_abs)
        if len(root_str) > 1 and root_str[1] == ":":
            root = Path(root_str[0].upper() + root_str[1:])
        if len(target_str) > 1 and target_str[1] == ":":
            target_abs = Path(target_str[0].upper() + target_str[1:])

    # Obtém caminho relativo à raiz do repositório
    try:
        rel_path = target_abs.relative_to(root).as_posix()
    except ValueError:
        # Se estiver fora da raiz do repositório, usa o nome do arquivo absoluto sanitizado
        rel_path = target_abs.as_posix().lstrip("/").replace(":", "")

    # Normalização determinística:
    # 1. Minúsculas (case-insensitive para consistência cross-plataforma Windows/Linux/macOS)
    norm_path = rel_path.lower()

    # 2. Substitui separadores / e \ por duplo hífen '--'
    sanitized = norm_path.replace("/", "--").replace("\\", "--")

    # 3. Substitui quaisquer outros caracteres não alfanuméricos inseguros por '_'
    sanitized = re.sub(r"[^a-z0-9._-]", "_", sanitized)

    lock_filename = f"{sanitized}.lock"
    return norm_path, lock_filename


def get_locks_dir(repo_root: Path | None = None) -> Path:
    """Retorna o diretório de locks na raiz do repositório, criando se não existir."""
    root = repo_root or get_repo_root()
    locks_dir = root / ".locks"
    locks_dir.mkdir(parents=True, exist_ok=True)
    return locks_dir


def read_lock_file(lock_path: Path) -> dict[str, Any] | None:
    """Lê e desserializa o arquivo de lock JSON."""
    if not lock_path.exists():
        return None
    try:
        with open(lock_path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def is_lock_stale(lock_data: dict[str, Any] | None, lock_path: Path, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> bool:
    """Verifica se um lock está travado/abandonado por expiração de tempo."""
    now_utc = datetime.now(UTC)

    if lock_data and "last_heartbeat" in lock_data:
        try:
            heartbeat_str = lock_data["last_heartbeat"]
            # Compatível com formatos ISO 8601 (com Z ou +00:00)
            if heartbeat_str.endswith("Z"):
                heartbeat_str = heartbeat_str[:-1] + "+00:00"
            last_hb = datetime.fromisoformat(heartbeat_str)
            elapsed = (now_utc - last_hb).total_seconds()
            return elapsed >= timeout_seconds
        except (ValueError, TypeError, KeyError):
            pass

    # Fallback para mtime do arquivo caso JSON esteja ausente/corrompido
    try:
        mtime = datetime.fromtimestamp(lock_path.stat().st_mtime, tz=UTC)
        elapsed = (now_utc - mtime).total_seconds()
        return elapsed >= timeout_seconds
    except OSError:
        return True


def check_lock(file_path: str | Path, repo_root: Path | None = None, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> tuple[str, dict[str, Any] | None, Path]:
    """Verifica o estado do lock de um arquivo.

    Retorna:
        tuple[str, dict | None, Path]: ("FREE" | "ACTIVE" | "STALE", lock_metadata, lock_path)
    """
    root = repo_root or get_repo_root()
    _, lock_filename = normalize_file_path(file_path, root)
    lock_path = get_locks_dir(root) / lock_filename

    if not lock_path.exists():
        return "FREE", None, lock_path

    data = read_lock_file(lock_path)
    if is_lock_stale(data, lock_path, timeout_seconds):
        return "STALE", data, lock_path
    return "ACTIVE", data, lock_path


def find_agent_active_locks(agent_id: str, repo_root: Path | None = None, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> list[tuple[Path, dict[str, Any]]]:
    """Retorna a lista de locks ativos detidos por um agente específico."""
    root = repo_root or get_repo_root()
    locks_dir = get_locks_dir(root)
    active_locks = []

    for lock_path in locks_dir.glob("*.lock"):
        data = read_lock_file(lock_path)
        if data and data.get("agent_id") == agent_id and not is_lock_stale(data, lock_path, timeout_seconds):
            active_locks.append((lock_path, data))
    return active_locks


def acquire_lock(
    file_path: str | Path,
    agent_id: str = "default-agent",
    task_id: str | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    repo_root: Path | None = None,
    enforce_single_lock: bool = True,
) -> tuple[bool, str]:
    """Adquire o lock para o arquivo especificado.

    Retorna:
        tuple[bool, str]: (sucesso, mensagem_ou_erro)
    """
    root = repo_root or get_repo_root()
    rel_path, lock_filename = normalize_file_path(file_path, root)
    locks_dir = get_locks_dir(root)
    lock_path = locks_dir / lock_filename

    # Invariante de Lock Único: Um agente nunca mantém mais de um lock ativo simultaneamente
    if enforce_single_lock and agent_id not in ("default-agent", "system"):
        agent_locks = find_agent_active_locks(agent_id, root, timeout_seconds)
        for held_path, held_data in agent_locks:
            if held_path.name != lock_filename:
                return False, (
                    f"Violação da Regra de Lock Único: Agente '{agent_id}' já mantém lock ativo em "
                    f"'{held_data.get('file_path', held_path.name)}'. "
                    f"Libere o lock anterior antes de adquirir um novo."
                )

    now_iso = datetime.now(UTC).isoformat()
    metadata = {
        "file_path": rel_path,
        "lock_file": lock_filename,
        "agent_id": agent_id,
        "task_id": task_id,
        "acquired_at": now_iso,
        "last_heartbeat": now_iso,
        "timeout_seconds": timeout_seconds,
    }

    # Caminho feliz: criação atômica. Só um agente consegue criar o arquivo.
    if _try_create_lock(lock_path, metadata):
        return True, f"Lock adquirido com sucesso para '{rel_path}' por '{agent_id}'."

    existing_data = read_lock_file(lock_path)
    holder = existing_data.get("agent_id", "desconhecido") if existing_data else "desconhecido"
    acq_at = existing_data.get("acquired_at", "desconhecido") if existing_data else "desconhecido"
    blocked_msg = f"Arquivo bloqueado: lock ativo detido por '{holder}' desde {acq_at}."

    if lock_path.exists() and not is_lock_stale(existing_data, lock_path, timeout_seconds):
        # Mesmo agente: apenas renova o heartbeat.
        if existing_data and existing_data.get("agent_id") == agent_id:
            metadata["acquired_at"] = existing_data.get("acquired_at", now_iso)
            _write_json_atomic(lock_path, metadata)
            return True, f"Lock renovado com sucesso para '{rel_path}' pelo agente '{agent_id}'."
        return False, blocked_msg

    # Lock travado (stale): só quem obtiver o guard exclusivo pode substituí-lo.
    guard = lock_path.with_name(f"{lock_path.name}.takeover")
    try:
        os.close(os.open(guard, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except (FileExistsError, PermissionError):
        _discard_orphan_guard(guard)
        return False, "Arquivo bloqueado: outro agente está assumindo o lock expirado."

    try:
        # Revalida sob o guard: o estado pode ter mudado desde a leitura acima.
        current = read_lock_file(lock_path)
        if not lock_path.exists():
            if _try_create_lock(lock_path, metadata):
                return True, f"Lock adquirido com sucesso para '{rel_path}' por '{agent_id}'."
            return False, "Arquivo bloqueado: outro agente adquiriu o lock primeiro."
        if not is_lock_stale(current, lock_path, timeout_seconds):
            return False, blocked_msg
        print(f"[LOCK-OVERRIDE] Lock '{lock_filename}' detido por '{holder}' expirou (> {timeout_seconds}s). Assumindo lock.")
        _write_json_atomic(lock_path, metadata)
        return True, f"Lock adquirido com sucesso para '{rel_path}' por '{agent_id}'."
    finally:
        _retry_fs(guard.unlink, missing_ok=True)


def _discard_orphan_guard(guard: Path, max_age_seconds: int = 30) -> None:
    """Remove guard de takeover deixado por um agente que caiu no meio da operação."""
    try:
        age = datetime.now(UTC).timestamp() - guard.stat().st_mtime
        if age > max_age_seconds:
            guard.unlink(missing_ok=True)
    except OSError:
        pass


def _retry_fs(fn: Any, *args: Any, attempts: int = 50, **kwargs: Any) -> Any:
    """Repete operações de arquivo que falham por violação de compartilhamento no Windows."""
    for attempt in range(attempts):
        try:
            return fn(*args, **kwargs)
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.01)
    return None


def _try_create_lock(lock_path: Path, metadata: dict[str, Any]) -> bool:
    """Cria o arquivo de lock de forma atômica. Retorna False se ele já existir."""
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    return True


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    """Grava JSON via arquivo temporário + os.replace, sem expor conteúdo parcial."""
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    _retry_fs(os.replace, tmp, path)


def release_lock(
    file_path: str | Path,
    agent_id: str | None = None,
    repo_root: Path | None = None,
    force: bool = False,
) -> tuple[bool, str]:
    """Libera o lock do arquivo especificado.

    Retorna:
        tuple[bool, str]: (sucesso, mensagem_ou_erro)
    """
    root = repo_root or get_repo_root()
    rel_path, lock_filename = normalize_file_path(file_path, root)
    lock_path = get_locks_dir(root) / lock_filename

    if not lock_path.exists():
        return True, f"Nenhum lock encontrado para '{rel_path}'."

    data = read_lock_file(lock_path)
    if data and agent_id and not force:
        owner = data.get("agent_id")
        if owner and owner != agent_id:
            return False, f"Permissão negada: lock detido por '{owner}', e não por '{agent_id}'. Use --force para sobrescrever."

    try:
        lock_path.unlink()
        return True, f"Lock liberado com sucesso para '{rel_path}'."
    except OSError as e:
        return False, f"Falha ao remover arquivo de lock: {e}"


def release_all_agent_locks(agent_id: str, repo_root: Path | None = None) -> list[str]:
    """Remove todos os locks detidos por um agente."""
    root = repo_root or get_repo_root()
    locks_dir = get_locks_dir(root)
    released = []

    for lock_path in locks_dir.glob("*.lock"):
        data = read_lock_file(lock_path)
        if data and data.get("agent_id") == agent_id:
            try:
                lock_path.unlink()
                released.append(data.get("file_path", lock_path.name))
            except OSError:
                pass
    return released


def heartbeat_lock(file_path: str | Path, agent_id: str, repo_root: Path | None = None) -> tuple[bool, str]:
    """Atualiza o heartbeat do lock para prevenir expiração durante tarefas longas."""
    root = repo_root or get_repo_root()
    rel_path, lock_filename = normalize_file_path(file_path, root)
    lock_path = get_locks_dir(root) / lock_filename

    if not lock_path.exists():
        return False, f"Lock não encontrado para '{rel_path}'."

    data = read_lock_file(lock_path)
    if not data:
        return False, "Arquivo de lock corrompido ou ilegível."

    if data.get("agent_id") != agent_id:
        return False, f"Heartbeat recusado: lock pertence ao agente '{data.get('agent_id')}'."

    now_iso = datetime.now(UTC).isoformat()
    data["last_heartbeat"] = now_iso
    _write_json_atomic(lock_path, data)

    return True, f"Heartbeat renovado com sucesso para '{rel_path}'."


def list_locks(repo_root: Path | None = None, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> list[dict[str, Any]]:
    """Lista todos os locks existentes com seus respectivos estados."""
    root = repo_root or get_repo_root()
    locks_dir = get_locks_dir(root)
    results = []
    now_utc = datetime.now(UTC)

    for lock_path in sorted(locks_dir.glob("*.lock")):
        data = read_lock_file(lock_path) or {}
        stale = is_lock_stale(data, lock_path, timeout_seconds)

        last_hb = data.get("last_heartbeat")
        elapsed_sec = None
        if last_hb:
            try:
                hb_clean = last_hb[:-1] + "+00:00" if last_hb.endswith("Z") else last_hb
                elapsed_sec = round((now_utc - datetime.fromisoformat(hb_clean)).total_seconds(), 1)
            except (ValueError, TypeError):
                pass

        results.append({
            "lock_file": lock_path.name,
            "file_path": data.get("file_path", "desconhecido"),
            "agent_id": data.get("agent_id", "desconhecido"),
            "task_id": data.get("task_id"),
            "status": "STALE" if stale else "ACTIVE",
            "acquired_at": data.get("acquired_at"),
            "last_heartbeat": last_hb,
            "elapsed_seconds": elapsed_sec,
            "timeout_seconds": data.get("timeout_seconds", timeout_seconds),
        })
    return results


def clean_stale_locks(repo_root: Path | None = None, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> list[str]:
    """Remove todos os locks travados/abandonados (stale)."""
    root = repo_root or get_repo_root()
    locks_dir = get_locks_dir(root)
    cleaned = []

    for lock_path in locks_dir.glob("*.lock"):
        data = read_lock_file(lock_path)
        if is_lock_stale(data, lock_path, timeout_seconds):
            try:
                file_target = data.get("file_path", lock_path.name) if data else lock_path.name
                lock_path.unlink()
                cleaned.append(file_target)
            except OSError:
                pass
    return cleaned


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="SoftForge - Gerenciador Canônico de Locks de Arquivos para Multi-Agentes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcomando check
    p_check = subparsers.add_parser("check", help="Verifica se há lock ativo para o arquivo")
    p_check.add_argument("file_path", help="Caminho do arquivo a ser verificado")
    p_check.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Timeout em segundos (padrão: 600)")

    # Subcomando acquire
    p_acq = subparsers.add_parser("acquire", help="Adquire lock antes de editar o arquivo")
    p_acq.add_argument("file_path", help="Caminho do arquivo a editar")
    p_acq.add_argument("--agent", default="agent-cli", help="ID do agente (ex: antigravity-1, claude-code)")
    p_acq.add_argument("--task", default=None, help="ID da tarefa relacionada")
    p_acq.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Timeout em segundos (padrão: 600)")
    p_acq.add_argument("--allow-multiple", action="store_true", help="Desativa temporariamente a checagem de lock único")

    # Subcomando release
    p_rel = subparsers.add_parser("release", help="Libera lock após a edição")
    p_rel.add_argument("file_path", help="Caminho do arquivo a ser liberado")
    p_rel.add_argument("--agent", default=None, help="ID do agente para validação de posse")
    p_rel.add_argument("--force", action="store_true", help="Força a liberação mesmo de outro agente")

    # Subcomando heartbeat
    p_hb = subparsers.add_parser("heartbeat", help="Renova o heartbeat de um lock ativo")
    p_hb.add_argument("file_path", help="Caminho do arquivo")
    p_hb.add_argument("--agent", required=True, help="ID do agente proprietário")

    # Subcomando list
    p_list = subparsers.add_parser("list", help="Lista todos os locks correntes")
    p_list.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Timeout em segundos")
    p_list.add_argument("--json", action="store_true", help="Exporta a lista em JSON")

    # Subcomando clean
    p_clean = subparsers.add_parser("clean", help="Limpa locks travados/abandonados (stale)")
    p_clean.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Timeout em segundos")

    # Subcomando release-all
    p_rel_all = subparsers.add_parser("release-all", help="Libera todos os locks de um agente")
    p_rel_all.add_argument("--agent", required=True, help="ID do agente")

    args = parser.parse_args()

    if args.command == "check":
        status, data, path = check_lock(args.file_path, timeout_seconds=args.timeout)
        if status == "FREE":
            print(f"[LIVRE] O arquivo '{args.file_path}' não possui lock ativo. Pronto para edição.")
            sys.exit(0)
        elif status == "ACTIVE":
            holder = data.get("agent_id") if data else "desconhecido"
            print(f"[BLOQUEADO] Lock ATIVO detido por '{holder}' em {path.name}.")
            sys.exit(1)
        else:
            print(f"[EXPIRADO] Lock TRAVADO/STALE encontrado em {path.name}. Pronto para assunção (override).")
            sys.exit(2)

    elif args.command == "acquire":
        success, msg = acquire_lock(
            args.file_path,
            agent_id=args.agent,
            task_id=args.task,
            timeout_seconds=args.timeout,
            enforce_single_lock=not args.allow_multiple,
        )
        if success:
            print(f"[OK] {msg}")
            sys.exit(0)
        else:
            print(f"[ERRO] {msg}")
            sys.exit(1)

    elif args.command == "release":
        success, msg = release_lock(args.file_path, agent_id=args.agent, force=args.force)
        if success:
            print(f"[OK] {msg}")
            sys.exit(0)
        else:
            print(f"[ERRO] {msg}")
            sys.exit(1)

    elif args.command == "heartbeat":
        success, msg = heartbeat_lock(args.file_path, agent_id=args.agent)
        if success:
            print(f"[OK] {msg}")
            sys.exit(0)
        else:
            print(f"[ERRO] {msg}")
            sys.exit(1)

    elif args.command == "list":
        locks = list_locks(timeout_seconds=args.timeout)
        if args.json:
            print(json.dumps(locks, indent=2))
        else:
            if not locks:
                print("Nenhum lock ativo ou expirado no momento.")
            else:
                print(f"{'STATUS':<8} {'AGENTE':<20} {'TEMPO (s)':<12} {'ARQUIVO':<40} {'LOCK'}")
                print("-" * 100)
                for lk in locks:
                    elapsed = f"{lk['elapsed_seconds']}s" if lk["elapsed_seconds"] is not None else "-"
                    print(f"{lk['status']:<8} {lk['agent_id']:<20} {elapsed:<12} {lk['file_path']:<40} {lk['lock_file']}")

    elif args.command == "clean":
        cleaned = clean_stale_locks(timeout_seconds=args.timeout)
        if cleaned:
            print(f"[OK] {len(cleaned)} locks expirados foram limpos:")
            for item in cleaned:
                print(f"  - {item}")
        else:
            print("[OK] Nenhum lock expirado encontrado para limpeza.")

    elif args.command == "release-all":
        released = release_all_agent_locks(args.agent)
        print(f"[OK] {len(released)} locks liberados para o agente '{args.agent}'.")


if __name__ == "__main__":
    main()
