"""Migração Alembic 0095 — Taxas em baixas/títulos e metadados externos Conta Azul no Finanças.

Revision ID: 0095_enhance_financas_conta_azul_receivables
Revises: 0094_add_carroz_slice
Create Date: 2026-12-14 20:18:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0095_enhance_financas_conta_azul_receivables"
down_revision: str | Sequence[str] | None = "0094_add_carroz_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if not is_online or "financas_settlements" in existing_tables:
        settlement_cols = (
            {c["name"] for c in inspector.get_columns("financas_settlements")}
            if inspector is not None
            else set()
        )
        if "fee_amount" not in settlement_cols:
            op.add_column(
                "financas_settlements",
                sa.Column("fee_amount", sa.Float(), nullable=False, server_default="0.0"),
            )

    if not is_online or "financas_entries" in existing_tables:
        entry_cols = (
            {c["name"] for c in inspector.get_columns("financas_entries")}
            if inspector is not None
            else set()
        )
        entry_indexes = (
            {idx["name"] for idx in inspector.get_indexes("financas_entries")}
            if inspector is not None
            else set()
        )
        if "fee_amount" not in entry_cols:
            op.add_column(
                "financas_entries",
                sa.Column("fee_amount", sa.Float(), nullable=False, server_default="0.0"),
            )
        if "external_source" not in entry_cols:
            op.add_column(
                "financas_entries",
                sa.Column("external_source", sa.String(length=40), nullable=True),
            )
        if "ix_financas_entries_external_source" not in entry_indexes:
            op.create_index(
                "ix_financas_entries_external_source",
                "financas_entries",
                ["external_source"],
                unique=False,
            )
        if "external_metadata_json" not in entry_cols:
            op.add_column(
                "financas_entries",
                sa.Column("external_metadata_json", sa.JSON(), nullable=False, server_default="{}"),
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else {
        "financas_entries",
        "financas_settlements",
    }

    if "financas_entries" in existing_tables:
        entry_cols = (
            {c["name"] for c in inspector.get_columns("financas_entries")}
            if inspector is not None
            else {"fee_amount", "external_source", "external_metadata_json"}
        )
        entry_indexes = (
            {idx["name"] for idx in inspector.get_indexes("financas_entries")}
            if inspector is not None
            else {"ix_financas_entries_external_source"}
        )
        if "ix_financas_entries_external_source" in entry_indexes:
            op.drop_index("ix_financas_entries_external_source", table_name="financas_entries")
        with op.batch_alter_table("financas_entries") as batch_op:
            if "external_metadata_json" in entry_cols:
                batch_op.drop_column("external_metadata_json")
            if "external_source" in entry_cols:
                batch_op.drop_column("external_source")
            if "fee_amount" in entry_cols:
                batch_op.drop_column("fee_amount")

    if "financas_settlements" in existing_tables:
        settlement_cols = (
            {c["name"] for c in inspector.get_columns("financas_settlements")}
            if inspector is not None
            else {"fee_amount"}
        )
        if "fee_amount" in settlement_cols:
            with op.batch_alter_table("financas_settlements") as batch_op:
                batch_op.drop_column("fee_amount")
