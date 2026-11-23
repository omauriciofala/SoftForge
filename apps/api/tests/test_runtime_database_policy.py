"""Testes da política de banco em runtime e proibição de create_all fora de TESTING."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.database import assert_runtime_database


def test_assert_runtime_database_accepts_postgres() -> None:
    assert_runtime_database(
        "postgresql+asyncpg://softforge:secret@postgres:5432/softforge_sandbox",
        testing=False,
    )


def test_assert_runtime_database_rejects_sqlite_outside_testing() -> None:
    with pytest.raises(RuntimeError) as exc_info:
        assert_runtime_database("sqlite+aiosqlite:///./softforge.db", testing=False)
    msg = str(exc_info.value)
    assert "sandbox.sh" in msg
    assert "TESTING=1" in msg


def test_assert_runtime_database_allows_sqlite_and_any_url_when_testing() -> None:
    assert_runtime_database("sqlite+aiosqlite:///:memory:", testing=True)
    assert_runtime_database("custom://anything", testing=True)


def test_main_py_does_not_call_create_all() -> None:
    main_path = Path(__file__).resolve().parent.parent / "src" / "main.py"
    source = main_path.read_text(encoding="utf-8")
    assert "create_all" not in source
