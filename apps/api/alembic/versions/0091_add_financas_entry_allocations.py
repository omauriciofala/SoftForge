"""Migração Alembic 0091 — Tabela de rateios múltiplos por lançamento financeiro.

Revision ID: 0091_add_financas_entry_allocations
Revises: 0090_add_conversa_message_code
Create Date: 2026-12-10 14:35:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0091_add_financas_entry_allocations"
down_revision: str | Sequence[str] | None = "0090_add_conversa_message_code"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "financas_entry_allocations" not in existing_tables:
        op.create_table(
            "financas_entry_allocations",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("entry_id", sa.Uuid(), nullable=False),
            sa.Column("category_id", sa.Uuid(), nullable=True),
            sa.Column("cost_center_id", sa.Uuid(), nullable=True),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("percentage", sa.Float(), nullable=True),
            sa.Column("observations", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_financas_entry_allocations_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["entry_id"],
                ["financas_entries.id"],
                name="fk_financas_entry_allocations_entry_id_financas_entries",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["category_id"],
                ["financas_categories.id"],
                name="fk_financas_entry_allocations_category_id_financas_categories",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["cost_center_id"],
                ["financas_cost_centers.id"],
                name="fk_financas_entry_allocations_cost_center_id_cost_centers",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_financas_entry_allocations"),
        )
        op.create_index(
            "ix_financas_entry_allocations_id",
            "financas_entry_allocations",
            ["id"],
            unique=False,
        )
        op.create_index(
            "ix_financas_entry_allocations_workspace_id",
            "financas_entry_allocations",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_financas_entry_allocations_entry_id",
            "financas_entry_allocations",
            ["entry_id"],
            unique=False,
        )
        op.create_index(
            "ix_financas_entry_allocations_category_id",
            "financas_entry_allocations",
            ["category_id"],
            unique=False,
        )
        op.create_index(
            "ix_financas_entry_allocations_cost_center_id",
            "financas_entry_allocations",
            ["cost_center_id"],
            unique=False,
        )
        op.create_index(
            "ix_financas_allocations_ws_entry",
            "financas_entry_allocations",
            ["workspace_id", "entry_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else {"financas_entry_allocations"}

    if "financas_entry_allocations" in existing_tables:
        for idx in (
            "ix_financas_allocations_ws_entry",
            "ix_financas_entry_allocations_cost_center_id",
            "ix_financas_entry_allocations_category_id",
            "ix_financas_entry_allocations_entry_id",
            "ix_financas_entry_allocations_workspace_id",
            "ix_financas_entry_allocations_id",
        ):
            op.drop_index(idx, table_name="financas_entry_allocations")
        op.drop_table("financas_entry_allocations")
