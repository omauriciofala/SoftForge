"""Migração Alembic 0106 — Campo opcional feed_url em carroz_external_sources para feeds XML/JSON oficiais.

Revision ID: 0106_add_carroz_external_source_feed_url
Revises: 0105_add_toolbox_erp_attachments
Create Date: 2026-12-20 11:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0106_add_carroz_external_source_feed_url"
down_revision: str | Sequence[str] | None = "0105_add_toolbox_erp_attachments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_NAME = "carroz_external_sources"
_COLUMN_NAME = "feed_url"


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
    if inspector is not None and _TABLE_NAME not in existing_tables:
        return

    existing_cols = (
        {c["name"] for c in inspector.get_columns(_TABLE_NAME)}
        if inspector is not None
        else set()
    )
    if _COLUMN_NAME not in existing_cols:
        op.add_column(
            _TABLE_NAME,
            sa.Column(_COLUMN_NAME, sa.String(length=1000), nullable=True),
        )


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if inspector is not None and _TABLE_NAME not in existing_tables:
        return

    existing_cols = (
        {c["name"] for c in inspector.get_columns(_TABLE_NAME)}
        if inspector is not None
        else {_COLUMN_NAME}
    )
    if _COLUMN_NAME in existing_cols:
        op.drop_column(_TABLE_NAME, _COLUMN_NAME)
