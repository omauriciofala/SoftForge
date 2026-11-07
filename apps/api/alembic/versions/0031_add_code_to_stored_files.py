"""Add code column to stored_files for agent reference (ARQ-XXXX).

Revision ID: 0031_add_code_to_stored_files
Revises: 0030_add_filebrowser_folders_shares_and_acls
Create Date: 2026-11-07 16:28:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_add_code_to_stored_files"
down_revision: str | None = "0030_add_filebrowser_folders_shares_and_acls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "stored_files",
        sa.Column("code", sa.String(length=32), nullable=True),
    )
    op.create_index("ix_stored_files_code", "stored_files", ["code"])
    op.execute(
        sa.text(
            "UPDATE stored_files SET code = 'ARQ-' || UPPER(SUBSTR(REPLACE(CAST(id AS TEXT), '-', ''), 1, 4)) "
            "WHERE code IS NULL OR code = ''"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_stored_files_code", table_name="stored_files")
    op.drop_column("stored_files", "code")
