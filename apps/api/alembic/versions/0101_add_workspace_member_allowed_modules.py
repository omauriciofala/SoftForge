"""Migração Alembic 0101 — Adicionar allowed_modules em workspace_members e workspace_invites.

Revision ID: 0101_add_workspace_member_allowed_modules
Revises: 0100_add_wave1_pops_lpu_workers
Create Date: 2026-12-17 10:35:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0101_add_workspace_member_allowed_modules"
down_revision: str | Sequence[str] | None = "0100_add_wave1_pops_lpu_workers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _get_inspector() -> tuple[bool, sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return is_online, inspector, existing_tables


def _add_column_idempotent(
    table_name: str,
    col_name: str,
    col_def: sa.Column,
    inspector: sa.Inspector | None,
    existing_tables: set[str],
) -> None:
    if inspector is not None and table_name not in existing_tables:
        return
    existing_cols = (
        {c["name"] for c in inspector.get_columns(table_name)}
        if inspector is not None
        else set()
    )
    if col_name not in existing_cols:
        op.add_column(table_name, col_def)


def _drop_column_idempotent(
    table_name: str,
    col_name: str,
    inspector: sa.Inspector | None,
    existing_tables: set[str],
) -> None:
    if inspector is not None and table_name not in existing_tables:
        return
    existing_cols = (
        {c["name"] for c in inspector.get_columns(table_name)}
        if inspector is not None
        else {col_name}
    )
    if col_name in existing_cols:
        op.drop_column(table_name, col_name)


def upgrade() -> None:
    _is_online, inspector, existing_tables = _get_inspector()
    _add_column_idempotent(
        "workspace_members",
        "allowed_modules",
        sa.Column("allowed_modules", sa.JSON(), nullable=True),
        inspector,
        existing_tables,
    )
    _add_column_idempotent(
        "workspace_invites",
        "allowed_modules",
        sa.Column("allowed_modules", sa.JSON(), nullable=True),
        inspector,
        existing_tables,
    )


def downgrade() -> None:
    _is_online, inspector, existing_tables = _get_inspector()
    _drop_column_idempotent("workspace_invites", "allowed_modules", inspector, existing_tables)
    _drop_column_idempotent("workspace_members", "allowed_modules", inspector, existing_tables)
