"""Add profile social fields on users and profile feed tables.

Revision ID: 0060_add_profile_social_and_feed
Revises: 0059_add_dev_task_interview_assistant
Create Date: 2026-11-23 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0060_add_profile_social_and_feed"
down_revision: str | None = "0059_add_dev_task_interview_assistant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))

    existing_tables: set[str] = set()
    user_cols: set[str] = set()
    has_users = True

    if is_online:
        inspector = sa.inspect(bind)
        existing_tables = set(inspector.get_table_names())
        has_users = "users" in existing_tables
        if has_users:
            user_cols = {c["name"] for c in inspector.get_columns("users")}

    if has_users:
        if "bio" not in user_cols:
            op.add_column("users", sa.Column("bio", sa.Text(), nullable=True))
        if "job_title" not in user_cols:
            op.add_column("users", sa.Column("job_title", sa.String(length=120), nullable=True))
        if "department" not in user_cols:
            op.add_column("users", sa.Column("department", sa.String(length=120), nullable=True))

    if "profile_feed_posts" not in existing_tables:
        op.create_table(
            "profile_feed_posts",
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("author_user_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("visibility", sa.String(length=20), server_default="workspace", nullable=False),
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_profile_feed_posts_id"), "profile_feed_posts", ["id"], unique=False)
        op.create_index(op.f("ix_profile_feed_posts_workspace_id"), "profile_feed_posts", ["workspace_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_posts_author_user_id"), "profile_feed_posts", ["author_user_id"], unique=False)
        op.create_index(
            "ix_profile_feed_posts_ws_author_created",
            "profile_feed_posts",
            ["workspace_id", "author_user_id", "created_at"],
            unique=False,
        )

    if "profile_feed_attachments" not in existing_tables:
        op.create_table(
            "profile_feed_attachments",
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("post_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("storage_file_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("file_name", sa.String(length=255), nullable=False),
            sa.Column("mime_type", sa.String(length=150), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("file_url", sa.String(length=500), nullable=False),
            sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["post_id"], ["profile_feed_posts.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["storage_file_id"], ["stored_files.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_profile_feed_attachments_id"), "profile_feed_attachments", ["id"], unique=False)
        op.create_index(op.f("ix_profile_feed_attachments_workspace_id"), "profile_feed_attachments", ["workspace_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_attachments_post_id"), "profile_feed_attachments", ["post_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_attachments_storage_file_id"), "profile_feed_attachments", ["storage_file_id"], unique=False)

    if "profile_feed_likes" not in existing_tables:
        op.create_table(
            "profile_feed_likes",
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("post_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["post_id"], ["profile_feed_posts.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("post_id", "user_id", name="uq_profile_feed_like_post_user"),
        )
        op.create_index(op.f("ix_profile_feed_likes_id"), "profile_feed_likes", ["id"], unique=False)
        op.create_index(op.f("ix_profile_feed_likes_workspace_id"), "profile_feed_likes", ["workspace_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_likes_post_id"), "profile_feed_likes", ["post_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_likes_user_id"), "profile_feed_likes", ["user_id"], unique=False)

    if "profile_feed_comments" not in existing_tables:
        op.create_table(
            "profile_feed_comments",
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("post_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("author_user_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["post_id"], ["profile_feed_posts.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_profile_feed_comments_id"), "profile_feed_comments", ["id"], unique=False)
        op.create_index(op.f("ix_profile_feed_comments_workspace_id"), "profile_feed_comments", ["workspace_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_comments_post_id"), "profile_feed_comments", ["post_id"], unique=False)
        op.create_index(op.f("ix_profile_feed_comments_author_user_id"), "profile_feed_comments", ["author_user_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))

    existing_tables: set[str] = {
        "profile_feed_comments",
        "profile_feed_likes",
        "profile_feed_attachments",
        "profile_feed_posts",
        "users",
    }
    user_cols: set[str] = {"bio", "job_title", "department"}

    if is_online:
        inspector = sa.inspect(bind)
        existing_tables = set(inspector.get_table_names())
        if "users" in existing_tables:
            user_cols = {c["name"] for c in inspector.get_columns("users")}
        else:
            user_cols = set()

    if "profile_feed_comments" in existing_tables:
        op.drop_index(op.f("ix_profile_feed_comments_author_user_id"), table_name="profile_feed_comments")
        op.drop_index(op.f("ix_profile_feed_comments_post_id"), table_name="profile_feed_comments")
        op.drop_index(op.f("ix_profile_feed_comments_workspace_id"), table_name="profile_feed_comments")
        op.drop_index(op.f("ix_profile_feed_comments_id"), table_name="profile_feed_comments")
        op.drop_table("profile_feed_comments")

    if "profile_feed_likes" in existing_tables:
        op.drop_index(op.f("ix_profile_feed_likes_user_id"), table_name="profile_feed_likes")
        op.drop_index(op.f("ix_profile_feed_likes_post_id"), table_name="profile_feed_likes")
        op.drop_index(op.f("ix_profile_feed_likes_workspace_id"), table_name="profile_feed_likes")
        op.drop_index(op.f("ix_profile_feed_likes_id"), table_name="profile_feed_likes")
        op.drop_table("profile_feed_likes")

    if "profile_feed_attachments" in existing_tables:
        op.drop_index(op.f("ix_profile_feed_attachments_storage_file_id"), table_name="profile_feed_attachments")
        op.drop_index(op.f("ix_profile_feed_attachments_post_id"), table_name="profile_feed_attachments")
        op.drop_index(op.f("ix_profile_feed_attachments_workspace_id"), table_name="profile_feed_attachments")
        op.drop_index(op.f("ix_profile_feed_attachments_id"), table_name="profile_feed_attachments")
        op.drop_table("profile_feed_attachments")

    if "profile_feed_posts" in existing_tables:
        op.drop_index("ix_profile_feed_posts_ws_author_created", table_name="profile_feed_posts")
        op.drop_index(op.f("ix_profile_feed_posts_author_user_id"), table_name="profile_feed_posts")
        op.drop_index(op.f("ix_profile_feed_posts_workspace_id"), table_name="profile_feed_posts")
        op.drop_index(op.f("ix_profile_feed_posts_id"), table_name="profile_feed_posts")
        op.drop_table("profile_feed_posts")

    if "users" in existing_tables:
        if "department" in user_cols:
            op.drop_column("users", "department")
        if "job_title" in user_cols:
            op.drop_column("users", "job_title")
        if "bio" in user_cols:
            op.drop_column("users", "bio")
