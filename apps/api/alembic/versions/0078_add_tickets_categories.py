"""Migração Alembic 0078 — Tabela tickets_categories (Categorias / Tipos de Rede) no App Tickets.

Revision ID: 0078_add_tickets_categories
Revises: 0077_add_conversa_stickers_and_reactions
Create Date: 2026-12-07 12:55:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0078_add_tickets_categories"
down_revision: str | Sequence[str] | None = "0077_add_conversa_stickers_and_reactions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "tickets_categories" not in existing_tables:
        op.create_table(
            "tickets_categories",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("code", sa.String(length=40), nullable=False),
            sa.Column("name", sa.String(length=140), nullable=False),
            sa.Column("description", sa.String(length=280), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_tickets_categories_workspace_id",
            "tickets_categories",
            ["workspace_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else {"tickets_categories"}

    if "tickets_categories" in existing_tables:
        op.drop_index("ix_tickets_categories_workspace_id", table_name="tickets_categories")
        op.drop_table("tickets_categories")
