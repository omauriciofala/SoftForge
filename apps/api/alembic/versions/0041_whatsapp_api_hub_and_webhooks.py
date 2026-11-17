"""Add WhatsApp API Hub columns, instance webhooks fan-out, and webhook deliveries (ADR-0009).

Revision ID: 0041_whatsapp_api_hub_and_webhooks
Revises: 0040_add_storage_file_module_links
Create Date: 2026-11-16 21:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041_whatsapp_api_hub_and_webhooks"
down_revision: str | None = "0040_add_storage_file_module_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("whatsapp_instances", sa.Column("jid", sa.String(length=120), nullable=True))
    op.add_column("whatsapp_instances", sa.Column("api_key_prefix", sa.String(length=24), nullable=True))
    op.add_column("whatsapp_instances", sa.Column("api_key_hash", sa.String(length=64), nullable=True))
    op.add_column("whatsapp_instances", sa.Column("api_key_encrypted", sa.Text(), nullable=True))
    op.create_index("ix_whatsapp_instances_api_key_prefix", "whatsapp_instances", ["api_key_prefix"], unique=False)
    op.create_index("ix_whatsapp_instances_api_key_hash", "whatsapp_instances", ["api_key_hash"], unique=True)

    with op.batch_alter_table("whatsapp_conversations") as batch_op:
        batch_op.alter_column(
            "contact_phone",
            existing_type=sa.String(length=30),
            type_=sa.String(length=80),
            existing_nullable=False,
        )

    with op.batch_alter_table("whatsapp_messages") as batch_op:
        batch_op.alter_column(
            "to_phone",
            existing_type=sa.String(length=30),
            type_=sa.String(length=80),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "from_phone",
            existing_type=sa.String(length=30),
            type_=sa.String(length=80),
            existing_nullable=False,
        )

    op.add_column("whatsapp_messages", sa.Column("external_id", sa.String(length=120), nullable=True))
    op.add_column("whatsapp_messages", sa.Column("quoted_message_id", sa.String(length=120), nullable=True))
    op.add_column("whatsapp_messages", sa.Column("quoted_text", sa.Text(), nullable=True))
    op.add_column(
        "whatsapp_messages",
        sa.Column("mentioned_jids", sa.JSON(), server_default="[]", nullable=False),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("reactions_json", sa.JSON(), server_default="{}", nullable=False),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("is_edited", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("is_revoked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_index("ix_whatsapp_messages_external_id", "whatsapp_messages", ["external_id"], unique=False)

    op.create_table(
        "whatsapp_instance_webhooks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("instance_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False, server_default="Sistema Conectado"),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("secret", sa.String(length=96), nullable=False),
        sa.Column("subscribed_events", sa.JSON(), nullable=False, server_default='["ALL"]'),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_status_code", sa.Integer(), nullable=True),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["instance_id"], ["whatsapp_instances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("instance_id", "url", name="uq_wa_instance_webhook_url"),
    )
    op.create_index(
        "ix_whatsapp_instance_webhooks_workspace_id",
        "whatsapp_instance_webhooks",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_instance_webhooks_instance_id",
        "whatsapp_instance_webhooks",
        ["instance_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_instance_webhooks_is_active",
        "whatsapp_instance_webhooks",
        ["is_active"],
        unique=False,
    )

    op.create_table(
        "whatsapp_webhook_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("instance_id", sa.Uuid(), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("response_status_code", sa.Integer(), nullable=True),
        sa.Column("response_excerpt", sa.String(length=500), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["instance_id"], ["whatsapp_instances.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["whatsapp_instance_webhooks.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_whatsapp_webhook_deliveries_workspace_id",
        "whatsapp_webhook_deliveries",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_webhook_deliveries_instance_id",
        "whatsapp_webhook_deliveries",
        ["instance_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_webhook_deliveries_subscription_id",
        "whatsapp_webhook_deliveries",
        ["subscription_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_webhook_deliveries_event_type",
        "whatsapp_webhook_deliveries",
        ["event_type"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_webhook_deliveries_status",
        "whatsapp_webhook_deliveries",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_whatsapp_webhook_deliveries_status", table_name="whatsapp_webhook_deliveries")
    op.drop_index("ix_whatsapp_webhook_deliveries_event_type", table_name="whatsapp_webhook_deliveries")
    op.drop_index("ix_whatsapp_webhook_deliveries_subscription_id", table_name="whatsapp_webhook_deliveries")
    op.drop_index("ix_whatsapp_webhook_deliveries_instance_id", table_name="whatsapp_webhook_deliveries")
    op.drop_index("ix_whatsapp_webhook_deliveries_workspace_id", table_name="whatsapp_webhook_deliveries")
    op.drop_table("whatsapp_webhook_deliveries")

    op.drop_index("ix_whatsapp_instance_webhooks_is_active", table_name="whatsapp_instance_webhooks")
    op.drop_index("ix_whatsapp_instance_webhooks_instance_id", table_name="whatsapp_instance_webhooks")
    op.drop_index("ix_whatsapp_instance_webhooks_workspace_id", table_name="whatsapp_instance_webhooks")
    op.drop_table("whatsapp_instance_webhooks")

    op.drop_index("ix_whatsapp_messages_external_id", table_name="whatsapp_messages")
    op.drop_column("whatsapp_messages", "is_revoked")
    op.drop_column("whatsapp_messages", "is_edited")
    op.drop_column("whatsapp_messages", "reactions_json")
    op.drop_column("whatsapp_messages", "mentioned_jids")
    op.drop_column("whatsapp_messages", "quoted_text")
    op.drop_column("whatsapp_messages", "quoted_message_id")
    op.drop_column("whatsapp_messages", "external_id")

    with op.batch_alter_table("whatsapp_messages") as batch_op:
        batch_op.alter_column(
            "from_phone",
            existing_type=sa.String(length=80),
            type_=sa.String(length=30),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "to_phone",
            existing_type=sa.String(length=80),
            type_=sa.String(length=30),
            existing_nullable=False,
        )

    with op.batch_alter_table("whatsapp_conversations") as batch_op:
        batch_op.alter_column(
            "contact_phone",
            existing_type=sa.String(length=80),
            type_=sa.String(length=30),
            existing_nullable=False,
        )

    op.drop_index("ix_whatsapp_instances_api_key_hash", table_name="whatsapp_instances")
    op.drop_index("ix_whatsapp_instances_api_key_prefix", table_name="whatsapp_instances")
    op.drop_column("whatsapp_instances", "api_key_encrypted")
    op.drop_column("whatsapp_instances", "api_key_hash")
    op.drop_column("whatsapp_instances", "api_key_prefix")
    op.drop_column("whatsapp_instances", "jid")
