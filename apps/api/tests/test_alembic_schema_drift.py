"""Guarda automatizado de aderência entre migrações Alembic (upgrade heads) e ORM Base.metadata."""

from __future__ import annotations

import asyncio
import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from src.config import settings
from src.core.database import Base, discover_and_import_models

_SAFE_DB_NAME_RE = re.compile(r"^[a-z0-9_]+$")


def _replace_db_name(db_url: str, target_db: str) -> str:
    if not _SAFE_DB_NAME_RE.match(target_db):
        raise ValueError(f"Nome de banco temporário inválido: {target_db!r}")
    parts = urlsplit(db_url.strip())
    return urlunsplit((parts.scheme, parts.netloc, f"/{target_db}", parts.query, parts.fragment))


async def _create_temp_database(admin_url: str, temp_db: str, temp_db_url: str) -> None:
    if not _SAFE_DB_NAME_RE.match(temp_db):
        raise ValueError(f"Nome de banco temporário inválido: {temp_db!r}")
    admin_engine = create_async_engine(admin_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}"'))
            await conn.execute(text(f'CREATE DATABASE "{temp_db}"'))
    finally:
        await admin_engine.dispose()

    temp_engine = create_async_engine(temp_db_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with temp_engine.connect() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    finally:
        await temp_engine.dispose()


async def _drop_temp_database(admin_url: str, temp_db: str) -> None:
    if not _SAFE_DB_NAME_RE.match(temp_db):
        return
    admin_engine = create_async_engine(admin_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) "
                    "FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": temp_db},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}"'))
    finally:
        await admin_engine.dispose()


async def _collect_public_schema_snapshot(
    temp_db_url: str,
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    engine = create_async_engine(temp_db_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            def _inspect_sync(
                sync_conn: sa.Connection,
            ) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
                inspector = sa.inspect(sync_conn)
                db_tables = {
                    t for t in inspector.get_table_names(schema="public") if t != "alembic_version"
                }
                actual = {
                    tbl: {col["name"] for col in inspector.get_columns(tbl, schema="public")}
                    for tbl in db_tables
                }
                expected = {
                    tbl_name: {col.name for col in tbl.columns}
                    for tbl_name, tbl in Base.metadata.tables.items()
                }
                return actual, expected

            return await conn.run_sync(_inspect_sync)
    finally:
        await engine.dispose()


def test_alembic_schema_drift_against_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """Garante que `alembic upgrade heads` em PostgreSQL produza exatamente todas as tabelas e colunas do ORM."""
    db_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not db_url.lower().startswith("postgres"):
        pytest.skip("Guarda Alembic vs ORM requer TEST_DATABASE_URL em PostgreSQL.")

    discover_and_import_models()
    temp_db = f"alembic_drift_check_{uuid.uuid4().hex[:8]}"
    temp_db_url = _replace_db_name(db_url, temp_db)

    asyncio.run(_create_temp_database(db_url, temp_db, temp_db_url))

    try:
        monkeypatch.setattr(settings, "DATABASE_URL", temp_db_url)

        api_root = Path(__file__).resolve().parent.parent
        alembic_cfg = Config(str(api_root / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(api_root / "alembic"))
        alembic_cfg.set_main_option("prepend_sys_path", str(api_root))

        command.upgrade(alembic_cfg, "heads")

        actual_cols, expected_cols = asyncio.run(_collect_public_schema_snapshot(temp_db_url))
    finally:
        monkeypatch.undo()
        asyncio.run(_drop_temp_database(db_url, temp_db))

    missing_tables = sorted(expected_cols.keys() - actual_cols.keys())
    extra_tables = sorted(actual_cols.keys() - expected_cols.keys())
    column_diffs: list[str] = []

    for tbl_name in sorted(expected_cols.keys() & actual_cols.keys()):
        missing_cols = sorted(expected_cols[tbl_name] - actual_cols[tbl_name])
        extra_cols = sorted(actual_cols[tbl_name] - expected_cols[tbl_name])
        if missing_cols or extra_cols:
            column_diffs.append(
                f"{tbl_name}: ausentes={missing_cols or '[]'}, extras={extra_cols or '[]'}"
            )

    assert not missing_tables and not extra_tables and not column_diffs, (
        "Drift detectado entre Alembic upgrade heads e SQLAlchemy Base.metadata:\n"
        f"- Tabelas ausentes nas migrações: {missing_tables}\n"
        f"- Tabelas extras nas migrações: {extra_tables}\n"
        f"- Divergências de colunas: {column_diffs}"
    )
