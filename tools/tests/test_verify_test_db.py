"""Testes da resolução de banco de teste (`--test-db`) no `verify.py`."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import verify  # noqa: E402


def test_resolve_sqlite_mode_returns_memory_url() -> None:
    url = verify._resolve_test_database_url("sqlite")
    assert url == "sqlite+aiosqlite:///:memory:"


def test_resolve_auto_respects_explicit_test_database_url(tmp_path: Path) -> None:
    explicit = "postgresql+asyncpg://ci:pass@localhost:5432/ci_test"
    url = verify._resolve_test_database_url(
        "auto",
        root_dir=tmp_path,
        env={"TEST_DATABASE_URL": explicit},
    )
    assert url == explicit


def test_resolve_builds_url_from_synthetic_env_sandbox(tmp_path: Path) -> None:
    (tmp_path / ".env.sandbox").write_text(
        "\n".join(
            [
                "POSTGRES_USER=sf_user",
                "POSTGRES_PASSWORD=sf_pass",
                "POSTGRES_DB=softforge_sandbox",
                "SANDBOX_TEST_DB=softforge_sandbox_test",
                "SANDBOX_POSTGRES_PORT=5543",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    url = verify._resolve_test_database_url(
        "postgres",
        root_dir=tmp_path,
        local_backend=True,
        check_tcp=False,
        env={},
    )
    assert url == "postgresql+asyncpg://sf_user:sf_pass@127.0.0.1:5543/softforge_sandbox_test"


def test_swap_database_name_replaces_only_database_path() -> None:
    swapped = verify._swap_database_name(
        "postgresql+asyncpg://softforge_sandbox:pw@postgres:5432/softforge_sandbox",
        "softforge_sandbox_test",
    )
    assert (
        swapped
        == "postgresql+asyncpg://softforge_sandbox:pw@postgres:5432/softforge_sandbox_test"
    )


def test_build_test_url_rejects_same_database_as_sandbox_dev(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.sandbox"
    env_file.write_text(
        "POSTGRES_DB=softforge_sandbox\nSANDBOX_TEST_DB=softforge_sandbox\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="não pode ser igual a POSTGRES_DB"):
        verify._build_test_url_from_env_sandbox(env_file)


def test_resolve_postgres_without_sandbox_raises_actionable_error(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="sandbox.sh up"):
        verify._resolve_test_database_url(
            "postgres",
            root_dir=tmp_path,
            api_container=None,
            local_backend=False,
            env={},
        )


def test_resolve_auto_without_postgres_falls_back_to_sqlite(tmp_path: Path) -> None:
    url = verify._resolve_test_database_url(
        "auto",
        root_dir=tmp_path,
        api_container=None,
        local_backend=False,
        env={},
    )
    assert url == "sqlite+aiosqlite:///:memory:"
