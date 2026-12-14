"""Migração Alembic 0093 — Campos auto_execute, fila, watchdog e auditoria em dev_tasks.

Revision ID: 0093_add_dev_tasks_auto_execute
Revises: 0092_add_toolbox_conta_azul
Create Date: 2026-12-14 09:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0093_add_dev_tasks_auto_execute"
down_revision: str | Sequence[str] | None = "0092_add_toolbox_conta_azul"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if is_online and "dev_tasks" not in existing_tables:
        return

    existing_cols = (
        {col["name"] for col in inspector.get_columns("dev_tasks")}
        if inspector is not None
        else set()
    )
    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes("dev_tasks")}
        if inspector is not None
        else set()
    )

    columns_to_add: list[sa.Column[object]] = [
        sa.Column(
            "auto_execute",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "auto_execute_timeout_minutes",
            sa.Integer(),
            nullable=False,
            server_default="30",
        ),
        sa.Column("dispatch_status", sa.String(length=32), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatch_error", sa.Text(), nullable=True),
        sa.Column("created_by_actor", sa.String(length=160), nullable=True),
        sa.Column("dispatched_by_actor", sa.String(length=160), nullable=True),
    ]

    for col in columns_to_add:
        if col.name not in existing_cols:
            op.add_column("dev_tasks", col)

    if "ix_dev_tasks_dispatch_status" not in existing_indexes:
        op.create_index("ix_dev_tasks_dispatch_status", "dev_tasks", ["dispatch_status"])


def downgrade() -> None:
    op.drop_index("ix_dev_tasks_dispatch_status", table_name="dev_tasks")
    op.drop_column("dev_tasks", "dispatched_by_actor")
    op.drop_column("dev_tasks", "created_by_actor")
    op.drop_column("dev_tasks", "dispatch_error")
    op.drop_column("dev_tasks", "dispatched_at")
    op.drop_column("dev_tasks", "dispatch_status")
    op.drop_column("dev_tasks", "auto_execute_timeout_minutes")
    op.drop_column("dev_tasks", "auto_execute")
