"""Add quoted reply metadata columns to conversa_thread_messages and conversa_whatsapp_group_messages.

Revision ID: 0048_add_conversa_quoted_message_fields
Revises: 0047_add_whatsapp_instance_settings_json
Create Date: 2026-11-19 10:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0048_add_conversa_quoted_message_fields"
down_revision: str | None = "0047_add_whatsapp_instance_settings_json"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversa_thread_messages",
        sa.Column("quoted_message_id", sa.String(length=140), nullable=True),
    )
    op.add_column(
        "conversa_thread_messages",
        sa.Column("quoted_sender_name", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "conversa_thread_messages",
        sa.Column("quoted_text", sa.Text(), nullable=True),
    )

    op.add_column(
        "conversa_whatsapp_group_messages",
        sa.Column("quoted_message_id", sa.String(length=140), nullable=True),
    )
    op.add_column(
        "conversa_whatsapp_group_messages",
        sa.Column("quoted_participant", sa.String(length=140), nullable=True),
    )
    op.add_column(
        "conversa_whatsapp_group_messages",
        sa.Column("quoted_sender_name", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "conversa_whatsapp_group_messages",
        sa.Column("quoted_text", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    with op.batch_alter_table("conversa_whatsapp_group_messages") as batch_op:
        batch_op.drop_column("quoted_text")
        batch_op.drop_column("quoted_sender_name")
        batch_op.drop_column("quoted_participant")
        batch_op.drop_column("quoted_message_id")

    with op.batch_alter_table("conversa_thread_messages") as batch_op:
        batch_op.drop_column("quoted_text")
        batch_op.drop_column("quoted_sender_name")
        batch_op.drop_column("quoted_message_id")
