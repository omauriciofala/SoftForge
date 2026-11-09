"""Add storage_file_person_links table for N:N file-person associations with role and validity date.

Revision ID: 0032_add_storage_file_person_links
Revises: 0031_add_code_to_stored_files
Create Date: 2026-11-07 18:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_add_storage_file_person_links"
down_revision: str | None = "0031_add_code_to_stored_files"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "storage_file_person_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("role_label", sa.String(length=100), nullable=True),
        sa.Column("expires_at", sa.Date(), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_storage_file_person_links_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["stored_files.id"],
            name=op.f("fk_storage_file_person_links_file_id_stored_files"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["pessoas_persons.id"],
            name=op.f("fk_storage_file_person_links_person_id_pessoas_persons"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_storage_file_person_links_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_storage_file_person_links")),
        sa.UniqueConstraint("workspace_id", "file_id", "person_id", name="uq_storage_file_person_link"),
    )
    op.create_index(
        op.f("ix_storage_file_person_links_id"),
        "storage_file_person_links",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_person_links_workspace_id"),
        "storage_file_person_links",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_person_links_file_id"),
        "storage_file_person_links",
        ["file_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_person_links_person_id"),
        "storage_file_person_links",
        ["person_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_storage_file_person_links_expires_at"),
        "storage_file_person_links",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_storage_file_person_links_expires_at"), table_name="storage_file_person_links")
    op.drop_index(op.f("ix_storage_file_person_links_person_id"), table_name="storage_file_person_links")
    op.drop_index(op.f("ix_storage_file_person_links_file_id"), table_name="storage_file_person_links")
    op.drop_index(op.f("ix_storage_file_person_links_workspace_id"), table_name="storage_file_person_links")
    op.drop_index(op.f("ix_storage_file_person_links_id"), table_name="storage_file_person_links")
    op.drop_table("storage_file_person_links")
