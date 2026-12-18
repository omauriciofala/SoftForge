"""Migração Alembic 0104 — Flag is_own_stock em carroz_external_sources (vitrine como estoque próprio).

Revision ID: 0104_add_carroz_external_source_is_own_stock
Revises: 0103_add_carroz_external_sync_telemetry
Create Date: 2026-12-18 19:25:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0104_add_carroz_external_source_is_own_stock"
down_revision: str | Sequence[str] | None = "0103_add_carroz_external_sync_telemetry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX_NAME = "ix_carroz_external_sources_is_own_stock"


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
    if "is_own_stock" not in existing_cols:
        op.add_column(
            "carroz_external_sources",
            sa.Column(
                "is_own_stock",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )

    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes("carroz_external_sources")}
        if inspector is not None
        else set()
    )
    if _INDEX_NAME not in existing_indexes:
        op.create_index(_INDEX_NAME, "carroz_external_sources", ["is_own_stock"], unique=False)


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if inspector is not None and "carroz_external_sources" not in existing_tables:
        return

    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes("carroz_external_sources")}
        if inspector is not None
        else {_INDEX_NAME}
    )
    if _INDEX_NAME in existing_indexes:
        op.drop_index(_INDEX_NAME, table_name="carroz_external_sources")

    existing_cols = (
        {c["name"] for c in inspector.get_columns("carroz_external_sources")}
        if inspector is not None
        else {"is_own_stock"}
    )
    if "is_own_stock" in existing_cols:
        op.drop_column("carroz_external_sources", "is_own_stock")
