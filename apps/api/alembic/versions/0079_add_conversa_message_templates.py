"""Migração Alembic 0079 — Tabela conversa_message_templates para templates de sistema e equipe do CRM Conversa.

Revision ID: 0079_add_conversa_message_templates
Revises: 0078_add_tickets_categories
Create Date: 2026-12-07 21:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0079_add_conversa_message_templates"
down_revision: str | Sequence[str] | None = "0078_add_tickets_categories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "conversa_message_templates" not in existing_tables:
        op.create_table(
            "conversa_message_templates",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("key", sa.String(length=80), nullable=False),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("description", sa.String(length=255), nullable=True),
            sa.Column("category", sa.String(length=20), server_default="custom", nullable=False),
            sa.Column("shortcut", sa.String(length=40), nullable=True),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("default_body", sa.Text(), nullable=True),
            sa.Column("required_variables_json", sa.JSON(), server_default="[]", nullable=False),
            sa.Column("available_variables_json", sa.JSON(), server_default="[]", nullable=False),
            sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("workspace_id", "key", name="uq_conversa_msg_tpl_ws_key"),
        )
        op.create_index(
            "ix_conversa_message_templates_workspace_id",
            "conversa_message_templates",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_message_templates_key",
            "conversa_message_templates",
            ["key"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_message_templates_category",
            "conversa_message_templates",
            ["category"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_message_templates_shortcut",
            "conversa_message_templates",
            ["shortcut"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_message_templates_is_system",
            "conversa_message_templates",
            ["is_system"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_message_templates_is_active",
            "conversa_message_templates",
            ["is_active"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"conversa_message_templates"}
    )

    if "conversa_message_templates" in existing_tables:
        for idx_name in (
            "ix_conversa_message_templates_is_active",
            "ix_conversa_message_templates_is_system",
            "ix_conversa_message_templates_shortcut",
            "ix_conversa_message_templates_category",
            "ix_conversa_message_templates_key",
            "ix_conversa_message_templates_workspace_id",
        ):
            op.drop_index(idx_name, table_name="conversa_message_templates")
        op.drop_table("conversa_message_templates")
