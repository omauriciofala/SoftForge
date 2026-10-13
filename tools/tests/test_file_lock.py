"""Testes do protocolo de lock de arquivos multi-agente (tools/scripts/file_lock.py)."""

import json
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import file_lock  # noqa: E402


def test_lock_name_normalization_deterministic(tmp_path: Path):
    """Testa se a normalização de nomes é consistente em maiúsculas, minúsculas e separadores."""
    repo_root = tmp_path

    # Casos com diferentes formatações para o mesmo arquivo lógico
    cases = [
        "apps/api/src/slices/billing/router.py",
        "apps\\api\\src\\slices\\billing\\router.py",
        "APPS/API/SRC/SLICES/BILLING/ROUTER.PY",
        f"{repo_root}/apps/api/src/slices/billing/router.py",
    ]

    expected_rel = "apps/api/src/slices/billing/router.py"
    expected_lock = "apps--api--src--slices--billing--router.py.lock"

    for case in cases:
        rel_path, lock_name = file_lock.normalize_file_path(case, repo_root=repo_root)
        assert rel_path == expected_rel
        assert lock_name == expected_lock


def test_lock_acquire_and_check(tmp_path: Path):
    """Valida o fluxo de checagem e aquisição de lock em arquivo livre."""
    repo_root = tmp_path
    target_file = "apps/api/src/slices/workspaces/service.py"

    status, data, _ = file_lock.check_lock(target_file, repo_root=repo_root)
    assert status == "FREE"
    assert data is None

    # Adquire lock
    success, msg = file_lock.acquire_lock(
        target_file,
        agent_id="agent-alpha",
        task_id="TASK-1",
        repo_root=repo_root,
    )
    assert success is True
    assert "sucesso" in msg.lower()

    # Checa que o lock agora é ativo
    status, data, _ = file_lock.check_lock(target_file, repo_root=repo_root)
    assert status == "ACTIVE"
    assert data is not None
    assert data["agent_id"] == "agent-alpha"
    assert data["task_id"] == "TASK-1"


def test_lock_collision_prevents_concurrent_editing(tmp_path: Path):
    """Garante que outro agente não consiga adquirir um lock ativo."""
    repo_root = tmp_path
    target_file = "apps/api/src/slices/auth/router.py"

    # Agent 1 adquire o lock
    success, _ = file_lock.acquire_lock(target_file, agent_id="agent-1", repo_root=repo_root)
    assert success is True

    # Agent 2 tenta adquirir o mesmo arquivo e deve falhar
    success2, msg2 = file_lock.acquire_lock(target_file, agent_id="agent-2", repo_root=repo_root)
    assert success2 is False
    assert "lock ativo detido por 'agent-1'" in msg2


def test_single_lock_invariant_enforcement(tmp_path: Path):
    """Garante que um agente não pode manter múltiplos locks simultâneos."""
    repo_root = tmp_path
    file_1 = "apps/api/src/slices/feature_flags/router.py"
    file_2 = "apps/api/src/slices/feature_flags/service.py"

    # Agente adquire file_1
    success1, _ = file_lock.acquire_lock(file_1, agent_id="agent-dedicated", repo_root=repo_root)
    assert success1 is True

    # Agente tenta adquirir file_2 sem liberar file_1
    success2, msg2 = file_lock.acquire_lock(file_2, agent_id="agent-dedicated", repo_root=repo_root)
    assert success2 is False
    assert "Violação da Regra de Lock Único" in msg2

    # Agente libera file_1
    rel_ok, _ = file_lock.release_lock(file_1, agent_id="agent-dedicated", repo_root=repo_root)
    assert rel_ok is True

    # Agora agente consegue adquirir file_2
    success3, _ = file_lock.acquire_lock(file_2, agent_id="agent-dedicated", repo_root=repo_root)
    assert success3 is True


def test_stale_lock_recovery_after_timeout(tmp_path: Path):
    """Testa recuperação/assunção de lock travado quando o timeout é atingido."""
    repo_root = tmp_path
    target_file = "apps/api/src/slices/storage/service.py"
    _, lock_filename = file_lock.normalize_file_path(target_file, repo_root=repo_root)
    lock_path = file_lock.get_locks_dir(repo_root) / lock_filename

    # Simula um lock abandonado há 15 minutos (timeout padrão: 10 min)
    past_time = (datetime.now(UTC) - timedelta(minutes=15)).isoformat()
    metadata = {
        "file_path": "apps/api/src/slices/storage/service.py",
        "agent_id": "crashed-agent",
        "task_id": "DEAD-TASK",
        "acquired_at": past_time,
        "last_heartbeat": past_time,
        "timeout_seconds": 600,
    }
    with open(lock_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f)

    # Checagem deve acusar STALE
    status, data, _ = file_lock.check_lock(target_file, repo_root=repo_root)
    assert status == "STALE"
    assert data["agent_id"] == "crashed-agent"

    # Outro agente adquire (deve sobrescrever e assumir)
    success, msg = file_lock.acquire_lock(target_file, agent_id="healthy-agent", repo_root=repo_root)
    assert success is True

    # Agora o lock está ativo sob o novo agente
    status, new_data, _ = file_lock.check_lock(target_file, repo_root=repo_root)
    assert status == "ACTIVE"
    assert new_data["agent_id"] == "healthy-agent"


def test_lock_release_and_cleanup(tmp_path: Path):
    """Testa liberação e limpeza de locks."""
    repo_root = tmp_path
    target_file = "apps/api/src/main.py"

    file_lock.acquire_lock(target_file, agent_id="agent-xyz", repo_root=repo_root)
    status, _, _ = file_lock.check_lock(target_file, repo_root=repo_root)
    assert status == "ACTIVE"

    # Libera
    ok, _ = file_lock.release_lock(target_file, agent_id="agent-xyz", repo_root=repo_root)
    assert ok is True

    status, _, _ = file_lock.check_lock(target_file, repo_root=repo_root)
    assert status == "FREE"


def _race(repo_root: Path, target: str, agents: int) -> list[bool]:
    """Dispara `agents` threads tentando adquirir o mesmo lock ao mesmo tempo."""
    barrier = threading.Barrier(agents)
    results: list[bool] = []
    results_lock = threading.Lock()

    def worker(idx: int) -> None:
        barrier.wait()
        ok, _ = file_lock.acquire_lock(target, agent_id=f"racer-{idx}", repo_root=repo_root)
        with results_lock:
            results.append(ok)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(agents)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_concurrent_acquire_has_single_winner(tmp_path: Path):
    """Regressão: com check-then-write, vários agentes 'adquiriam' o mesmo lock."""
    for _ in range(20):
        target = "apps/api/src/main.py"
        file_lock.release_lock(target, repo_root=tmp_path, force=True)
        results = _race(tmp_path, target, agents=8)
        assert results.count(True) == 1


def test_concurrent_stale_takeover_has_single_winner(tmp_path: Path):
    """Vários agentes disputando um lock expirado: só um pode assumir."""
    target = "apps/api/src/config.py"
    _, lock_filename = file_lock.normalize_file_path(target, repo_root=tmp_path)
    lock_path = file_lock.get_locks_dir(tmp_path) / lock_filename
    past = (datetime.now(UTC) - timedelta(minutes=30)).isoformat()

    for _ in range(20):
        lock_path.write_text(
            json.dumps({"agent_id": "crashed", "acquired_at": past, "last_heartbeat": past}),
            encoding="utf-8",
        )
        results = _race(tmp_path, target, agents=8)
        assert results.count(True) == 1
        lock_path.unlink()

    leftovers = [p.name for p in lock_path.parent.iterdir() if p.suffix in (".takeover", ".tmp")]
    assert leftovers == []
