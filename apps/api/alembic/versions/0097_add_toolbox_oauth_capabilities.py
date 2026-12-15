"""Migração Alembic 0097 — Adiciona capabilities_json em toolbox_oauth_configs.

Revision ID: 0097_add_toolbox_oauth_capabilities
Revises: 0096_add_carroz_external_sources
Create Date: 2026-12-15 10:10:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0097_add_toolbox_oauth_capabilities"
down_revision: str | Sequence[str] | None = "0096_add_carroz_external_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "toolbox_oauth_configs" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("toolbox_oauth_configs")}
            if inspector is not None
            else set()
        )
        if "capabilities_json" not in existing_cols:
            op.add_column(
                "toolbox_oauth_configs",
                sa.Column("capabilities_json", sa.JSON(), nullable=True),
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "toolbox_oauth_configs" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("toolbox_oauth_configs")}
            if inspector is not None
            else {"capabilities_json"}
        )
        if "capabilities_json" in existing_cols:
            with op.batch_alter_table("toolbox_oauth_configs") as batch_op:
                batch_op.drop_column("capabilities_json")
