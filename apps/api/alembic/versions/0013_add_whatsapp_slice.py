"""Add whatsapp_instances and whatsapp_messages tables for WhatsApp whatsmeow integration.

Revision ID: 0013_add_whatsapp_slice
Revises: 0012_add_dev_tasks
Create Date: 2026-10-11 19:30:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0013_add_whatsapp_slice"
down_revision: str | None = "0012_add_dev_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_instances",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("phone_number", sa.String(length=30), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default="disconnected",
            nullable=False,
        ),
        sa.Column("qr_code", sa.Text(), nullable=True),
        sa.Column("webhook_secret", sa.String(length=64), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_whatsapp_instances_id", "whatsapp_instances", ["id"])
    op.create_index("ix_whatsapp_instances_workspace_id", "whatsapp_instances", ["workspace_id"])
    op.create_index("ix_whatsapp_instances_status", "whatsapp_instances", ["status"])
    op.create_index("ix_whatsapp_instances_is_active", "whatsapp_instances", ["is_active"])

    op.create_table(
        "whatsapp_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "instance_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("whatsapp_instances.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("direction", sa.String(length=20), nullable=False),
        sa.Column("to_phone", sa.String(length=30), nullable=False),
        sa.Column("from_phone", sa.String(length=30), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_whatsapp_messages_id", "whatsapp_messages", ["id"])
    op.create_index("ix_whatsapp_messages_workspace_id", "whatsapp_messages", ["workspace_id"])
    op.create_index("ix_whatsapp_messages_instance_id", "whatsapp_messages", ["instance_id"])
    op.create_index("ix_whatsapp_messages_direction", "whatsapp_messages", ["direction"])
    op.create_index("ix_whatsapp_messages_status", "whatsapp_messages", ["status"])


def downgrade() -> None:
    op.drop_table("whatsapp_messages")
    op.drop_table("whatsapp_instances")
