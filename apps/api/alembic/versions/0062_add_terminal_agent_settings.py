"""Adicionar tabela terminal_agent_settings para visibilidade de agentes no drawer global.

Revision ID: 0062_add_terminal_agent_settings
Revises: 0061_add_webmail_spam_allowlist
Create Date: 2026-11-24 01:55:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0062_add_terminal_agent_settings"
down_revision: str | Sequence[str] | None = "0061_add_webmail_spam_allowlist"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector else set()

    if "terminal_agent_settings" not in existing_tables:
        op.create_table(
            "terminal_agent_settings",
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("agent_profile", sa.String(length=32), nullable=False),
            sa.Column("is_enabled", sa.Boolean(), nullable=False),
            sa.Column("updated_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "workspace_id",
                "agent_profile",
                name="uq_terminal_agent_settings_ws_profile",
            ),
        )

    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes("terminal_agent_settings")}
        if inspector and "terminal_agent_settings" in set(inspector.get_table_names())
        else set()
    )
    for idx_name, cols in (
        ("ix_terminal_agent_settings_id", ["id"]),
        ("ix_terminal_agent_settings_workspace_id", ["workspace_id"]),
        ("ix_terminal_agent_settings_updated_by_user_id", ["updated_by_user_id"]),
    ):
        if idx_name not in existing_indexes:
            op.create_index(op.f(idx_name), "terminal_agent_settings", cols, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names()) if inspector else {"terminal_agent_settings"}
    )

    if "terminal_agent_settings" in existing_tables:
        existing_indexes = (
            {idx["name"] for idx in inspector.get_indexes("terminal_agent_settings")}
            if inspector
            else {
                "ix_terminal_agent_settings_updated_by_user_id",
                "ix_terminal_agent_settings_workspace_id",
                "ix_terminal_agent_settings_id",
            }
        )
        for idx_name in (
            "ix_terminal_agent_settings_updated_by_user_id",
            "ix_terminal_agent_settings_workspace_id",
            "ix_terminal_agent_settings_id",
        ):
            if idx_name in existing_indexes:
                op.drop_index(op.f(idx_name), table_name="terminal_agent_settings")
        op.drop_table("terminal_agent_settings")
