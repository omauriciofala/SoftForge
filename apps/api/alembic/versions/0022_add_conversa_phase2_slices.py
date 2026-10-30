"""Add Conversa CRM Phase 2 tables (channels, templates, contacts, inbox threads, groups and social/GBP).

Revision ID: 0022_add_conversa_phase2_slices
Revises: 0021_add_workspace_roles_and_slice_configs
Create Date: 2026-10-30 10:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_add_conversa_phase2_slices"
down_revision: str | None = "0021_add_workspace_roles_and_slice_configs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversa_channel_connections",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("channel_type", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("external_account_id", sa.String(length=120), nullable=False),
        sa.Column("encrypted_token", sa.Text(), nullable=True),
        sa.Column("token_last4", sa.String(length=12), nullable=True),
        sa.Column("webhook_verify_token", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="connected"),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_channel_connections_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_channel_connections")),
    )
    op.create_index(
        op.f("ix_conversa_channel_connections_id"),
        "conversa_channel_connections",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_channel_connections_workspace_id"),
        "conversa_channel_connections",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_channel_connections_channel_type"),
        "conversa_channel_connections",
        ["channel_type"],
        unique=False,
    )

    op.create_table(
        "conversa_templates",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("language", sa.String(length=20), nullable=False, server_default="pt_BR"),
        sa.Column("category", sa.String(length=30), nullable=False, server_default="UTILITY"),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("header_text", sa.String(length=255), nullable=True),
        sa.Column("footer_text", sa.String(length=255), nullable=True),
        sa.Column("variables_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="APPROVED"),
        sa.Column("meta_template_id", sa.String(length=100), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_templates_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_templates")),
    )
    op.create_index(op.f("ix_conversa_templates_id"), "conversa_templates", ["id"], unique=False)
    op.create_index(
        op.f("ix_conversa_templates_workspace_id"),
        "conversa_templates",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_templates_name"),
        "conversa_templates",
        ["name"],
        unique=False,
    )

    op.create_table(
        "conversa_contacts",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=30), nullable=False, server_default="whatsapp"),
        sa.Column("wa_identity", sa.String(length=140), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("wa_user_id", sa.String(length=120), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("name_source", sa.String(length=20), nullable=False, server_default="perfil"),
        sa.Column("source", sa.String(length=30), nullable=False, server_default="organico"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("ficha", sa.JSON(), nullable=False),
        sa.Column("google_contact_resource_name", sa.String(length=160), nullable=True),
        sa.Column("avatar_url", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_contacts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_contacts")),
        sa.UniqueConstraint("workspace_id", "wa_identity", name="uq_conversa_contact_ws_identity"),
    )
    op.create_index(op.f("ix_conversa_contacts_id"), "conversa_contacts", ["id"], unique=False)
    op.create_index(
        op.f("ix_conversa_contacts_workspace_id"),
        "conversa_contacts",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_contacts_wa_identity"),
        "conversa_contacts",
        ["wa_identity"],
        unique=False,
    )

    op.create_table(
        "conversa_threads",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=30), nullable=False, server_default="whatsapp"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="open"),
        sa.Column("ai_paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("unread_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_message_preview", sa.String(length=500), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_threads_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["conversa_contacts.id"],
            name=op.f("fk_conversa_threads_contact_id_conversa_contacts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_threads")),
    )
    op.create_index(op.f("ix_conversa_threads_id"), "conversa_threads", ["id"], unique=False)
    op.create_index(
        op.f("ix_conversa_threads_workspace_id"),
        "conversa_threads",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_threads_contact_id"),
        "conversa_threads",
        ["contact_id"],
        unique=False,
    )

    op.create_table(
        "conversa_thread_messages",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("direction", sa.String(length=20), nullable=False),
        sa.Column("sender_type", sa.String(length=20), nullable=False, server_default="operator"),
        sa.Column("sender_name", sa.String(length=140), nullable=True),
        sa.Column("message_type", sa.String(length=30), nullable=False, server_default="text"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("template_name", sa.String(length=120), nullable=True),
        sa.Column("media_url", sa.String(length=500), nullable=True),
        sa.Column("media_mime_type", sa.String(length=100), nullable=True),
        sa.Column("external_id", sa.String(length=140), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="sent"),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_thread_messages_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["conversa_threads.id"],
            name=op.f("fk_conversa_thread_messages_thread_id_conversa_threads"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_thread_messages")),
    )
    op.create_index(
        op.f("ix_conversa_thread_messages_id"),
        "conversa_thread_messages",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_thread_messages_workspace_id"),
        "conversa_thread_messages",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_thread_messages_thread_id"),
        "conversa_thread_messages",
        ["thread_id"],
        unique=False,
    )

    op.create_table(
        "conversa_whatsapp_groups",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("group_jid", sa.String(length=140), nullable=False),
        sa.Column("instance_name", sa.String(length=100), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("participant_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_monitored", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("unread_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_message_preview", sa.String(length=500), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_whatsapp_groups_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_whatsapp_groups")),
        sa.UniqueConstraint("workspace_id", "group_jid", name="uq_conversa_group_ws_jid"),
    )
    op.create_index(
        op.f("ix_conversa_whatsapp_groups_id"),
        "conversa_whatsapp_groups",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_whatsapp_groups_workspace_id"),
        "conversa_whatsapp_groups",
        ["workspace_id"],
        unique=False,
    )

    op.create_table(
        "conversa_whatsapp_group_messages",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("sender_jid", sa.String(length=140), nullable=False),
        sa.Column("sender_name", sa.String(length=160), nullable=False),
        sa.Column("sender_phone", sa.String(length=40), nullable=True),
        sa.Column("direction", sa.String(length=20), nullable=False, server_default="inbound"),
        sa.Column("message_type", sa.String(length=30), nullable=False, server_default="text"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("media_url", sa.String(length=500), nullable=True),
        sa.Column("external_id", sa.String(length=140), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_whatsapp_group_messages_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["conversa_whatsapp_groups.id"],
            name=op.f("fk_conversa_whatsapp_group_messages_group_id_conversa_whatsapp_groups"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_whatsapp_group_messages")),
    )
    op.create_index(
        op.f("ix_conversa_whatsapp_group_messages_id"),
        "conversa_whatsapp_group_messages",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_whatsapp_group_messages_group_id"),
        "conversa_whatsapp_group_messages",
        ["group_id"],
        unique=False,
    )

    op.create_table(
        "conversa_social_posts",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=30), nullable=False, server_default="instagram"),
        sa.Column("external_post_id", sa.String(length=140), nullable=False),
        sa.Column("permalink", sa.String(length=500), nullable=True),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("media_url", sa.String(length=500), nullable=True),
        sa.Column("likes_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("comments_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_social_posts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_social_posts")),
    )
    op.create_index(
        op.f("ix_conversa_social_posts_id"),
        "conversa_social_posts",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_social_posts_workspace_id"),
        "conversa_social_posts",
        ["workspace_id"],
        unique=False,
    )

    op.create_table(
        "conversa_social_interactions",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=True),
        sa.Column("platform", sa.String(length=30), nullable=False),
        sa.Column("interaction_type", sa.String(length=30), nullable=False),
        sa.Column("external_id", sa.String(length=140), nullable=False),
        sa.Column("author_name", sa.String(length=160), nullable=False),
        sa.Column("author_handle", sa.String(length=120), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("sentiment", sa.String(length=20), nullable=False, server_default="neutral"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("reply_text", sa.Text(), nullable=True),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replied_by", sa.String(length=140), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversa_social_interactions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["conversa_social_posts.id"],
            name=op.f("fk_conversa_social_interactions_post_id_conversa_social_posts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversa_social_interactions")),
    )
    op.create_index(
        op.f("ix_conversa_social_interactions_id"),
        "conversa_social_interactions",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversa_social_interactions_workspace_id"),
        "conversa_social_interactions",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_conversa_social_interactions_workspace_id"),
        table_name="conversa_social_interactions",
    )
    op.drop_index(op.f("ix_conversa_social_interactions_id"), table_name="conversa_social_interactions")
    op.drop_table("conversa_social_interactions")

    op.drop_index(op.f("ix_conversa_social_posts_workspace_id"), table_name="conversa_social_posts")
    op.drop_index(op.f("ix_conversa_social_posts_id"), table_name="conversa_social_posts")
    op.drop_table("conversa_social_posts")

    op.drop_index(
        op.f("ix_conversa_whatsapp_group_messages_group_id"),
        table_name="conversa_whatsapp_group_messages",
    )
    op.drop_index(
        op.f("ix_conversa_whatsapp_group_messages_id"),
        table_name="conversa_whatsapp_group_messages",
    )
    op.drop_table("conversa_whatsapp_group_messages")

    op.drop_index(
        op.f("ix_conversa_whatsapp_groups_workspace_id"),
        table_name="conversa_whatsapp_groups",
    )
    op.drop_index(op.f("ix_conversa_whatsapp_groups_id"), table_name="conversa_whatsapp_groups")
    op.drop_table("conversa_whatsapp_groups")

    op.drop_index(
        op.f("ix_conversa_thread_messages_thread_id"),
        table_name="conversa_thread_messages",
    )
    op.drop_index(
        op.f("ix_conversa_thread_messages_workspace_id"),
        table_name="conversa_thread_messages",
    )
    op.drop_index(op.f("ix_conversa_thread_messages_id"), table_name="conversa_thread_messages")
    op.drop_table("conversa_thread_messages")

    op.drop_index(op.f("ix_conversa_threads_contact_id"), table_name="conversa_threads")
    op.drop_index(op.f("ix_conversa_threads_workspace_id"), table_name="conversa_threads")
    op.drop_index(op.f("ix_conversa_threads_id"), table_name="conversa_threads")
    op.drop_table("conversa_threads")

    op.drop_index(op.f("ix_conversa_contacts_wa_identity"), table_name="conversa_contacts")
    op.drop_index(op.f("ix_conversa_contacts_workspace_id"), table_name="conversa_contacts")
    op.drop_index(op.f("ix_conversa_contacts_id"), table_name="conversa_contacts")
    op.drop_table("conversa_contacts")

    op.drop_index(op.f("ix_conversa_templates_name"), table_name="conversa_templates")
    op.drop_index(op.f("ix_conversa_templates_workspace_id"), table_name="conversa_templates")
    op.drop_index(op.f("ix_conversa_templates_id"), table_name="conversa_templates")
    op.drop_table("conversa_templates")

    op.drop_index(
        op.f("ix_conversa_channel_connections_channel_type"),
        table_name="conversa_channel_connections",
    )
    op.drop_index(
        op.f("ix_conversa_channel_connections_workspace_id"),
        table_name="conversa_channel_connections",
    )
    op.drop_index(
        op.f("ix_conversa_channel_connections_id"),
        table_name="conversa_channel_connections",
    )
    op.drop_table("conversa_channel_connections")
