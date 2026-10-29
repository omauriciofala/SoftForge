"""Add workspace_role_definitions, workspace_slice_configs and custom_role_key columns.

Revision ID: 0021_add_workspace_roles_and_slice_configs
Revises: 0020_add_ai_chat_slice
Create Date: 2026-10-29 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_add_workspace_roles_and_slice_configs"
down_revision: str | None = "0020_add_ai_chat_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspace_members",
        sa.Column("custom_role_key", sa.String(length=60), nullable=True),
    )
    op.create_index(
        op.f("ix_workspace_members_custom_role_key"),
        "workspace_members",
        ["custom_role_key"],
        unique=False,
    )

    op.add_column(
        "workspace_invites",
        sa.Column("custom_role_key", sa.String(length=60), nullable=True),
    )

    op.create_table(
        "workspace_role_definitions",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("role_key", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("base_role", sa.String(length=20), nullable=False, server_default="member"),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("permissions", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workspace_role_definitions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace_role_definitions")),
        sa.UniqueConstraint("workspace_id", "role_key", name="uq_workspace_role_def_key"),
    )
    op.create_index(
        op.f("ix_workspace_role_definitions_id"),
        "workspace_role_definitions",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_role_definitions_workspace_id"),
        "workspace_role_definitions",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_role_definitions_role_key"),
        "workspace_role_definitions",
        ["role_key"],
        unique=False,
    )

    op.create_table(
        "workspace_slice_configs",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("slice_id", sa.String(length=60), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("audit_mutations", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("emit_webhooks", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("custom_params", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workspace_slice_configs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace_slice_configs")),
        sa.UniqueConstraint("workspace_id", "slice_id", name="uq_workspace_slice_config"),
    )
    op.create_index(
        op.f("ix_workspace_slice_configs_id"),
        "workspace_slice_configs",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_slice_configs_workspace_id"),
        "workspace_slice_configs",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_slice_configs_slice_id"),
        "workspace_slice_configs",
        ["slice_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_workspace_slice_configs_slice_id"), table_name="workspace_slice_configs")
    op.drop_index(
        op.f("ix_workspace_slice_configs_workspace_id"),
        table_name="workspace_slice_configs",
    )
    op.drop_index(op.f("ix_workspace_slice_configs_id"), table_name="workspace_slice_configs")
    op.drop_table("workspace_slice_configs")

    op.drop_index(
        op.f("ix_workspace_role_definitions_role_key"),
        table_name="workspace_role_definitions",
    )
    op.drop_index(
        op.f("ix_workspace_role_definitions_workspace_id"),
        table_name="workspace_role_definitions",
    )
    op.drop_index(op.f("ix_workspace_role_definitions_id"), table_name="workspace_role_definitions")
    op.drop_table("workspace_role_definitions")

    op.drop_column("workspace_invites", "custom_role_key")
    op.drop_index(
        op.f("ix_workspace_members_custom_role_key"),
        table_name="workspace_members",
    )
    op.drop_column("workspace_members", "custom_role_key")
