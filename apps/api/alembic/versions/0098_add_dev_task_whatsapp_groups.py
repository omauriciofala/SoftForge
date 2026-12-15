"""Migração Alembic 0098 — Grupos WhatsApp e links de mensagens agênticas em DevTasks.

Revision ID: 0098_add_dev_task_whatsapp_groups
Revises: 0097_add_toolbox_oauth_capabilities
Create Date: 2026-12-15 12:50:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0098_add_dev_task_whatsapp_groups"
down_revision: str | Sequence[str] | None = "0097_add_toolbox_oauth_capabilities"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "dev_task_whatsapp_groups" not in existing_tables:
        op.create_table(
            "dev_task_whatsapp_groups",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("instance_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("group_jid", sa.String(length=120), nullable=False),
            sa.Column("group_name", sa.String(length=160), nullable=False),
            sa.Column("assistant_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("notify_events", sa.JSON(), nullable=False),
            sa.Column("allowed_sender_phones", sa.JSON(), nullable=False),
            sa.Column("memory_window_size", sa.Integer(), nullable=False, server_default="12"),
            sa.Column(
                "created_by_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.UniqueConstraint(
                "workspace_id",
                "instance_id",
                "group_jid",
                name="uq_dev_task_wa_groups_ws_inst_jid",
            ),
        )
        op.create_index(
            "ix_dev_task_whatsapp_groups_workspace_id",
            "dev_task_whatsapp_groups",
            ["workspace_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_groups_instance_id",
            "dev_task_whatsapp_groups",
            ["instance_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_groups_group_jid",
            "dev_task_whatsapp_groups",
            ["group_jid"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_groups_assistant_id",
            "dev_task_whatsapp_groups",
            ["assistant_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_groups_is_active",
            "dev_task_whatsapp_groups",
            ["is_active"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_groups_created_by_id",
            "dev_task_whatsapp_groups",
            ["created_by_id"],
        )

    if "dev_task_whatsapp_message_links" not in existing_tables:
        op.create_table(
            "dev_task_whatsapp_message_links",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "group_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("dev_task_whatsapp_groups.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("external_message_id", sa.String(length=120), nullable=False),
            sa.Column("direction", sa.String(length=32), nullable=False),
            sa.Column(
                "task_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("dev_tasks.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("task_code", sa.String(length=16), nullable=True),
            sa.Column("sender_key", sa.String(length=120), nullable=True),
            sa.Column("pending_confirmation_json", sa.JSON(), nullable=True),
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_workspace_id",
            "dev_task_whatsapp_message_links",
            ["workspace_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_group_id",
            "dev_task_whatsapp_message_links",
            ["group_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_external_message_id",
            "dev_task_whatsapp_message_links",
            ["external_message_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_direction",
            "dev_task_whatsapp_message_links",
            ["direction"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_task_id",
            "dev_task_whatsapp_message_links",
            ["task_id"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_task_code",
            "dev_task_whatsapp_message_links",
            ["task_code"],
        )
        op.create_index(
            "ix_dev_task_whatsapp_message_links_sender_key",
            "dev_task_whatsapp_message_links",
            ["sender_key"],
        )
        op.create_index(
            "ix_dev_task_wa_links_group_ext",
            "dev_task_whatsapp_message_links",
            ["group_id", "external_message_id"],
        )
        op.create_index(
            "ix_dev_task_wa_links_group_sender",
            "dev_task_whatsapp_message_links",
            ["group_id", "sender_key"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "dev_task_whatsapp_message_links" in existing_tables or inspector is None:
        op.drop_table("dev_task_whatsapp_message_links")
    if "dev_task_whatsapp_groups" in existing_tables or inspector is None:
        op.drop_table("dev_task_whatsapp_groups")
