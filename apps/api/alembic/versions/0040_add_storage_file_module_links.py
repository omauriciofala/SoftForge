"""Add storage_file_module_links table for multi-origin module attachments and SHA-256 deduplication index (ADR-0008).

Revision ID: 0040_add_storage_file_module_links
Revises: 0039_decouple_pessoas_optional_slice_fks
Create Date: 2026-11-16 17:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040_add_storage_file_module_links"
down_revision: str | None = "0039_decouple_pessoas_optional_slice_fks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_stored_files_ws_checksum",
        "stored_files",
        ["workspace_id", "checksum_sha256"],
        unique=False,
    )

    op.create_table(
        "storage_file_module_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("module_key", sa.String(length=60), nullable=False),
        sa.Column("context_group", sa.String(length=60), server_default="entity", nullable=False),
        sa.Column("context_id", sa.String(length=140), server_default="", nullable=False),
        sa.Column("context_label", sa.String(length=255), nullable=True),
        sa.Column("target_route", sa.String(length=500), nullable=True),
        sa.Column("external_ref", sa.String(length=160), nullable=True),
        sa.Column("sender_name", sa.String(length=160), nullable=True),
        sa.Column("caption", sa.String(length=500), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_storage_file_module_links_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["stored_files.id"],
            name=op.f("fk_storage_file_module_links_file_id_stored_files"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_file_module_links")),
    )
    op.create_index(
        op.f("ix_storage_file_module_links_id"),
        "storage_file_module_links",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_workspace_id"),
        "storage_file_module_links",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_file_id"),
        "storage_file_module_links",
        ["file_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_module_key"),
        "storage_file_module_links",
        ["module_key"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_context_group"),
        "storage_file_module_links",
        ["context_group"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_context_id"),
        "storage_file_module_links",
        ["context_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_external_ref"),
        "storage_file_module_links",
        ["external_ref"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_module_links_occurred_at"),
        "storage_file_module_links",
        ["occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_storage_file_module_links_ws_mod_ctx",
        "storage_file_module_links",
        ["workspace_id", "module_key", "context_group", "context_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_storage_file_module_links_ws_mod_ctx", table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_occurred_at"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_external_ref"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_context_id"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_context_group"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_module_key"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_file_id"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_workspace_id"), table_name="storage_file_module_links")
    op.drop_index(op.f("ix_storage_file_module_links_id"), table_name="storage_file_module_links")
    op.drop_table("storage_file_module_links")
    op.drop_index("ix_stored_files_ws_checksum", table_name="stored_files")
