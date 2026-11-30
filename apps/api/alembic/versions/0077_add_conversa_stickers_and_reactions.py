"""Migração Alembic 0077 — Pacotes de figurinhas, preferências por usuário e reações no App Conversa.

Revision ID: 0077_add_conversa_stickers_and_reactions
Revises: 0076_add_contact_org_and_canonical_phone
Create Date: 2026-11-29 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0077_add_conversa_stickers_and_reactions"
down_revision: str | Sequence[str] | None = "0076_add_contact_org_and_canonical_phone"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"conversa_thread_messages", "conversa_whatsapp_group_messages"}
    )

    if "conversa_sticker_packs" not in existing_tables:
        op.create_table(
            "conversa_sticker_packs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("slug", sa.String(length=140), nullable=False),
            sa.Column("description", sa.String(length=300), nullable=True),
            sa.Column("cover_stored_file_id", sa.Uuid(), nullable=True),
            sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
            sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["cover_stored_file_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("workspace_id", "slug", name="uq_conversa_sticker_pack_ws_slug"),
        )
        op.create_index(
            "ix_conversa_sticker_packs_workspace_id",
            "conversa_sticker_packs",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_sticker_packs_slug",
            "conversa_sticker_packs",
            ["slug"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_sticker_packs_cover_stored_file_id",
            "conversa_sticker_packs",
            ["cover_stored_file_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_sticker_packs_created_by_user_id",
            "conversa_sticker_packs",
            ["created_by_user_id"],
            unique=False,
        )

    if "conversa_stickers" not in existing_tables:
        op.create_table(
            "conversa_stickers",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("pack_id", sa.Uuid(), nullable=False),
            sa.Column("stored_file_id", sa.Uuid(), nullable=False),
            sa.Column("label", sa.String(length=120), nullable=True),
            sa.Column("emojis_json", sa.JSON(), server_default="[]", nullable=False),
            sa.Column("keywords", sa.String(length=300), nullable=True),
            sa.Column("is_animated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
            sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["pack_id"], ["conversa_sticker_packs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["stored_file_id"], ["stored_files.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("pack_id", "stored_file_id", name="uq_conversa_sticker_pack_file"),
        )
        op.create_index(
            "ix_conversa_stickers_workspace_id",
            "conversa_stickers",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_stickers_pack_id",
            "conversa_stickers",
            ["pack_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_stickers_stored_file_id",
            "conversa_stickers",
            ["stored_file_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_stickers_created_by_user_id",
            "conversa_stickers",
            ["created_by_user_id"],
            unique=False,
        )

    if "conversa_user_sticker_prefs" not in existing_tables:
        op.create_table(
            "conversa_user_sticker_prefs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("stored_file_id", sa.Uuid(), nullable=False),
            sa.Column("sticker_id", sa.Uuid(), nullable=True),
            sa.Column("is_favorite", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("use_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["stored_file_id"], ["stored_files.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["sticker_id"], ["conversa_stickers.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                "stored_file_id",
                name="uq_conversa_user_sticker_pref",
            ),
        )
        op.create_index(
            "ix_conversa_user_sticker_prefs_workspace_id",
            "conversa_user_sticker_prefs",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_user_sticker_prefs_user_id",
            "conversa_user_sticker_prefs",
            ["user_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_user_sticker_prefs_stored_file_id",
            "conversa_user_sticker_prefs",
            ["stored_file_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_user_sticker_prefs_sticker_id",
            "conversa_user_sticker_prefs",
            ["sticker_id"],
            unique=False,
        )
        op.create_index(
            "ix_conversa_user_sticker_prefs_is_favorite",
            "conversa_user_sticker_prefs",
            ["is_favorite"],
            unique=False,
        )

    for table_name in ("conversa_thread_messages", "conversa_whatsapp_group_messages"):
        if table_name not in existing_tables:
            continue
        existing_cols = (
            {c["name"] for c in inspector.get_columns(table_name)}
            if inspector is not None
            else set()
        )
        if "reactions_json" not in existing_cols:
            with op.batch_alter_table(table_name, schema=None) as batch_op:
                batch_op.add_column(
                    sa.Column("reactions_json", sa.JSON(), server_default="{}", nullable=False)
                )


def downgrade() -> None:
    for table_name in ("conversa_whatsapp_group_messages", "conversa_thread_messages"):
        with op.batch_alter_table(table_name, schema=None) as batch_op:
            batch_op.drop_column("reactions_json")

    op.drop_index("ix_conversa_user_sticker_prefs_is_favorite", table_name="conversa_user_sticker_prefs")
    op.drop_index("ix_conversa_user_sticker_prefs_sticker_id", table_name="conversa_user_sticker_prefs")
    op.drop_index("ix_conversa_user_sticker_prefs_stored_file_id", table_name="conversa_user_sticker_prefs")
    op.drop_index("ix_conversa_user_sticker_prefs_user_id", table_name="conversa_user_sticker_prefs")
    op.drop_index("ix_conversa_user_sticker_prefs_workspace_id", table_name="conversa_user_sticker_prefs")
    op.drop_table("conversa_user_sticker_prefs")

    op.drop_index("ix_conversa_stickers_created_by_user_id", table_name="conversa_stickers")
    op.drop_index("ix_conversa_stickers_stored_file_id", table_name="conversa_stickers")
    op.drop_index("ix_conversa_stickers_pack_id", table_name="conversa_stickers")
    op.drop_index("ix_conversa_stickers_workspace_id", table_name="conversa_stickers")
    op.drop_table("conversa_stickers")

    op.drop_index("ix_conversa_sticker_packs_created_by_user_id", table_name="conversa_sticker_packs")
    op.drop_index("ix_conversa_sticker_packs_cover_stored_file_id", table_name="conversa_sticker_packs")
    op.drop_index("ix_conversa_sticker_packs_slug", table_name="conversa_sticker_packs")
    op.drop_index("ix_conversa_sticker_packs_workspace_id", table_name="conversa_sticker_packs")
    op.drop_table("conversa_sticker_packs")
