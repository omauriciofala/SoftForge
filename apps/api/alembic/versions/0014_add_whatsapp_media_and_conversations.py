"""Add whatsapp_conversations table and media columns to whatsapp_messages.

Revision ID: 0014_add_whatsapp_media_and_conversations
Revises: 0013_add_whatsapp_slice
Create Date: 2026-10-12 01:45:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0014_add_whatsapp_media_and_conversations"
down_revision: str | None = "0013_add_whatsapp_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Criação da tabela whatsapp_conversations
    op.create_table(
        "whatsapp_conversations",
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
        sa.Column("contact_phone", sa.String(length=30), nullable=False),
        sa.Column("contact_name", sa.String(length=100), nullable=True),
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_whatsapp_conversations_id", "whatsapp_conversations", ["id"])
    op.create_index("ix_whatsapp_conversations_workspace_id", "whatsapp_conversations", ["workspace_id"])
    op.create_index("ix_whatsapp_conversations_instance_id", "whatsapp_conversations", ["instance_id"])
    op.create_index("ix_whatsapp_conversations_contact_phone", "whatsapp_conversations", ["contact_phone"])
    op.create_index("ix_whatsapp_conversations_code", "whatsapp_conversations", ["code"])

    # 2. Adição de colunas de mídia e relacionamento em whatsapp_messages
    op.add_column(
        "whatsapp_messages",
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    if op.get_bind().dialect.name != "sqlite":
        op.create_foreign_key(
            op.f("fk_whatsapp_messages_conversation_id_whatsapp_conversations"),
            "whatsapp_messages",
            "whatsapp_conversations",
            ["conversation_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.add_column(
        "whatsapp_messages",
        sa.Column("media_type", sa.String(length=20), server_default="text", nullable=True),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("media_url", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("media_filename", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("media_mimetype", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("media_size_bytes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("caption", sa.Text(), nullable=True),
    )
    op.create_index("ix_whatsapp_messages_conversation_id", "whatsapp_messages", ["conversation_id"])
    op.create_index("ix_whatsapp_messages_media_type", "whatsapp_messages", ["media_type"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_messages_media_type", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_conversation_id", table_name="whatsapp_messages")
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint(
            op.f("fk_whatsapp_messages_conversation_id_whatsapp_conversations"),
            "whatsapp_messages",
            type_="foreignkey",
        )
    op.drop_column("whatsapp_messages", "caption")
    op.drop_column("whatsapp_messages", "media_size_bytes")
    op.drop_column("whatsapp_messages", "media_mimetype")
    op.drop_column("whatsapp_messages", "media_filename")
    op.drop_column("whatsapp_messages", "media_url")
    op.drop_column("whatsapp_messages", "media_type")
    op.drop_column("whatsapp_messages", "conversation_id")

    op.drop_index("ix_whatsapp_conversations_code", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_contact_phone", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_instance_id", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_workspace_id", table_name="whatsapp_conversations")
    op.drop_index("ix_whatsapp_conversations_id", table_name="whatsapp_conversations")
    op.drop_table("whatsapp_conversations")
