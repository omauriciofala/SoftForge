"""Migração Alembic 0067 — Criação das tabelas da fatia modular Docs.

Revision ID: 0067_add_docs_app_slice
Revises: 0066_add_assistant_interaction_scopes_and_task_link
Create Date: 2026-11-25 13:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0067_add_docs_app_slice"
down_revision: str | Sequence[str] | None = "0066_add_assistant_interaction_scopes_and_task_link"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "docs_shelves",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "cover_file_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stored_files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("visibility", sa.String(length=20), server_default="internal", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_docs_shelves_ws_slug"),
    )
    op.create_index("ix_docs_shelves_id", "docs_shelves", ["id"])
    op.create_index("ix_docs_shelves_workspace_id", "docs_shelves", ["workspace_id"])
    op.create_index("ix_docs_shelves_slug", "docs_shelves", ["slug"])
    op.create_index("ix_docs_shelves_cover_file_id", "docs_shelves", ["cover_file_id"])
    op.create_index("ix_docs_shelves_visibility", "docs_shelves", ["visibility"])

    op.create_table(
        "docs_books",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "cover_file_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stored_files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("visibility", sa.String(length=20), server_default="internal", nullable=False),
        sa.Column("is_developer_manual", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_docs_books_ws_slug"),
    )
    op.create_index("ix_docs_books_id", "docs_books", ["id"])
    op.create_index("ix_docs_books_workspace_id", "docs_books", ["workspace_id"])
    op.create_index("ix_docs_books_slug", "docs_books", ["slug"])
    op.create_index("ix_docs_books_cover_file_id", "docs_books", ["cover_file_id"])
    op.create_index("ix_docs_books_visibility", "docs_books", ["visibility"])
    op.create_index("ix_docs_books_is_developer_manual", "docs_books", ["is_developer_manual"])

    op.create_table(
        "docs_shelf_books",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "shelf_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("docs_shelves.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "book_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("docs_books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("shelf_id", "book_id", name="uq_docs_shelf_books_pair"),
    )
    op.create_index("ix_docs_shelf_books_id", "docs_shelf_books", ["id"])
    op.create_index("ix_docs_shelf_books_shelf_id", "docs_shelf_books", ["shelf_id"])
    op.create_index("ix_docs_shelf_books_book_id", "docs_shelf_books", ["book_id"])

    op.create_table(
        "docs_chapters",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "book_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("docs_books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("book_id", "slug", name="uq_docs_chapters_book_slug"),
    )
    op.create_index("ix_docs_chapters_id", "docs_chapters", ["id"])
    op.create_index("ix_docs_chapters_workspace_id", "docs_chapters", ["workspace_id"])
    op.create_index("ix_docs_chapters_book_id", "docs_chapters", ["book_id"])
    op.create_index("ix_docs_chapters_slug", "docs_chapters", ["slug"])

    op.create_table(
        "docs_pages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "book_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("docs_books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "chapter_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("docs_chapters.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("content_md", sa.Text(), server_default="", nullable=False),
        sa.Column("visibility", sa.String(length=20), server_default="internal", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="published", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("current_revision_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("view_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("book_id", "slug", name="uq_docs_pages_book_slug"),
    )
    op.create_index("ix_docs_pages_id", "docs_pages", ["id"])
    op.create_index("ix_docs_pages_workspace_id", "docs_pages", ["workspace_id"])
    op.create_index("ix_docs_pages_book_id", "docs_pages", ["book_id"])
    op.create_index("ix_docs_pages_chapter_id", "docs_pages", ["chapter_id"])
    op.create_index("ix_docs_pages_slug", "docs_pages", ["slug"])
    op.create_index("ix_docs_pages_visibility", "docs_pages", ["visibility"])
    op.create_index("ix_docs_pages_status", "docs_pages", ["status"])

    op.create_table(
        "docs_page_revisions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "page_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("docs_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("content_md", sa.Text(), server_default="", nullable=False),
        sa.Column("change_note", sa.String(length=300), server_default="", nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by_name", sa.String(length=160), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("page_id", "revision_number", name="uq_docs_page_revisions_page_num"),
    )
    op.create_index("ix_docs_page_revisions_id", "docs_page_revisions", ["id"])
    op.create_index("ix_docs_page_revisions_workspace_id", "docs_page_revisions", ["workspace_id"])
    op.create_index("ix_docs_page_revisions_page_id", "docs_page_revisions", ["page_id"])


def downgrade() -> None:
    op.drop_index("ix_docs_page_revisions_page_id", table_name="docs_page_revisions")
    op.drop_index("ix_docs_page_revisions_workspace_id", table_name="docs_page_revisions")
    op.drop_index("ix_docs_page_revisions_id", table_name="docs_page_revisions")
    op.drop_table("docs_page_revisions")

    op.drop_index("ix_docs_pages_status", table_name="docs_pages")
    op.drop_index("ix_docs_pages_visibility", table_name="docs_pages")
    op.drop_index("ix_docs_pages_slug", table_name="docs_pages")
    op.drop_index("ix_docs_pages_chapter_id", table_name="docs_pages")
    op.drop_index("ix_docs_pages_book_id", table_name="docs_pages")
    op.drop_index("ix_docs_pages_workspace_id", table_name="docs_pages")
    op.drop_index("ix_docs_pages_id", table_name="docs_pages")
    op.drop_table("docs_pages")

    op.drop_index("ix_docs_chapters_slug", table_name="docs_chapters")
    op.drop_index("ix_docs_chapters_book_id", table_name="docs_chapters")
    op.drop_index("ix_docs_chapters_workspace_id", table_name="docs_chapters")
    op.drop_index("ix_docs_chapters_id", table_name="docs_chapters")
    op.drop_table("docs_chapters")

    op.drop_index("ix_docs_shelf_books_book_id", table_name="docs_shelf_books")
    op.drop_index("ix_docs_shelf_books_shelf_id", table_name="docs_shelf_books")
    op.drop_index("ix_docs_shelf_books_id", table_name="docs_shelf_books")
    op.drop_table("docs_shelf_books")

    op.drop_index("ix_docs_books_is_developer_manual", table_name="docs_books")
    op.drop_index("ix_docs_books_visibility", table_name="docs_books")
    op.drop_index("ix_docs_books_cover_file_id", table_name="docs_books")
    op.drop_index("ix_docs_books_slug", table_name="docs_books")
    op.drop_index("ix_docs_books_workspace_id", table_name="docs_books")
    op.drop_index("ix_docs_books_id", table_name="docs_books")
    op.drop_table("docs_books")

    op.drop_index("ix_docs_shelves_visibility", table_name="docs_shelves")
    op.drop_index("ix_docs_shelves_cover_file_id", table_name="docs_shelves")
    op.drop_index("ix_docs_shelves_slug", table_name="docs_shelves")
    op.drop_index("ix_docs_shelves_workspace_id", table_name="docs_shelves")
    op.drop_index("ix_docs_shelves_id", table_name="docs_shelves")
    op.drop_table("docs_shelves")
