"""Migração Alembic 0103 — Telemetria e progresso ao vivo da sincronização de vitrines externas Carroz.

Revision ID: 0103_add_carroz_external_sync_telemetry
Revises: 0102_uppercase_carroz_vehicle_identity
Create Date: 2026-12-18 11:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0103_add_carroz_external_sync_telemetry"
down_revision: str | Sequence[str] | None = "0102_uppercase_carroz_vehicle_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_COLUMNS: tuple[tuple[str, sa.types.TypeEngine], ...] = (
    ("sync_engine", sa.String(length=20)),
    ("sync_started_at", sa.DateTime(timezone=True)),
    ("sync_heartbeat_at", sa.DateTime(timezone=True)),
    ("sync_stage", sa.String(length=80)),
    ("sync_progress_current", sa.Integer()),
    ("sync_progress_total", sa.Integer()),
)


def _get_inspector() -> tuple[sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return inspector, existing_tables


def upgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if inspector is not None and "carroz_external_sources" not in existing_tables:
        return

    existing_cols = (
        {c["name"] for c in inspector.get_columns("carroz_external_sources")}
        if inspector is not None
        else set()
    )
    for col_name, col_type in _NEW_COLUMNS:
        if col_name not in existing_cols:
            op.add_column("carroz_external_sources", sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if inspector is not None and "carroz_external_sources" not in existing_tables:
        return

    existing_cols = (
        {c["name"] for c in inspector.get_columns("carroz_external_sources")}
        if inspector is not None
        else {name for name, _ in _NEW_COLUMNS}
    )
    for col_name, _ in reversed(_NEW_COLUMNS):
        if col_name in existing_cols:
            op.drop_column("carroz_external_sources", col_name)
