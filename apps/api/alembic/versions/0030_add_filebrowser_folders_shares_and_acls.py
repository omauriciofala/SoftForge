"""Add storage_folders, storage_share_links and FileBrowser columns on stored_files.

Revision ID: 0030_add_filebrowser_folders_shares_and_acls
Revises: 0029_add_user_table_columns_config
Create Date: 2026-11-07 12:36:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_add_filebrowser_folders_shares_and_acls"
down_revision: str | None = "0029_add_user_table_columns_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "storage_folders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("scope", sa.String(length=30), nullable=False, server_default="shared"),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("color", sa.String(length=30), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("acl_rules", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("is_trashed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("trashed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trashed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["storage_folders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_storage_folders_workspace_id", "storage_folders", ["workspace_id"])
    op.create_index("ix_storage_folders_parent_id", "storage_folders", ["parent_id"])
    op.create_index("ix_storage_folders_scope", "storage_folders", ["scope"])
    op.create_index("ix_storage_folders_owner_user_id", "storage_folders", ["owner_user_id"])
    op.create_index("ix_storage_folders_is_trashed", "storage_folders", ["is_trashed"])

    op.add_column(
        "stored_files",
        sa.Column("folder_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "stored_files",
        sa.Column("scope", sa.String(length=30), nullable=False, server_default="shared"),
    )
    op.add_column(
        "stored_files",
        sa.Column("is_trashed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "stored_files",
        sa.Column("trashed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "stored_files",
        sa.Column("trashed_by_user_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_stored_files_folder_id_storage_folders",
        "stored_files",
        "storage_folders",
        ["folder_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_stored_files_folder_id", "stored_files", ["folder_id"])
    op.create_index("ix_stored_files_scope", "stored_files", ["scope"])
    op.create_index("ix_stored_files_is_trashed", "stored_files", ["is_trashed"])

    op.create_table(
        "storage_share_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("folder_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_downloads", sa.Integer(), nullable=True),
        sa.Column("download_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["file_id"], ["stored_files.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["folder_id"], ["storage_folders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token", name="uq_storage_share_links_token"),
    )
    op.create_index("ix_storage_share_links_workspace_id", "storage_share_links", ["workspace_id"])
    op.create_index("ix_storage_share_links_token", "storage_share_links", ["token"])
    op.create_index("ix_storage_share_links_file_id", "storage_share_links", ["file_id"])
    op.create_index("ix_storage_share_links_folder_id", "storage_share_links", ["folder_id"])


def downgrade() -> None:
    op.drop_table("storage_share_links")
    op.drop_index("ix_stored_files_is_trashed", table_name="stored_files")
    op.drop_index("ix_stored_files_scope", table_name="stored_files")
    op.drop_index("ix_stored_files_folder_id", table_name="stored_files")
    op.drop_constraint("fk_stored_files_folder_id_storage_folders", "stored_files", type_="foreignkey")
    op.drop_column("stored_files", "trashed_by_user_id")
    op.drop_column("stored_files", "trashed_at")
    op.drop_column("stored_files", "is_trashed")
    op.drop_column("stored_files", "scope")
    op.drop_column("stored_files", "folder_id")
    op.drop_table("storage_folders")
