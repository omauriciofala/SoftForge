"""Evolve stored_files table with polymorphic attachment links and image processing metadata.

Revision ID: 0017_evolve_storage_polymorphic_and_media
Revises: 0016_add_knowledge_slice_and_pgvector
Create Date: 2026-10-23 16:45:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0017_evolve_storage_polymorphic_and_media"
down_revision: str | None = "0016_add_knowledge_slice_and_pgvector"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("stored_files", sa.Column("entity_type", sa.String(length=100), nullable=True))
    op.add_column("stored_files", sa.Column("entity_id", sa.String(length=100), nullable=True))
    op.add_column("stored_files", sa.Column("category", sa.String(length=100), nullable=True))
    op.add_column("stored_files", sa.Column("description", sa.String(length=500), nullable=True))
    op.add_column(
        "stored_files",
        sa.Column("tags", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
    )
    op.add_column(
        "stored_files",
        sa.Column("metadata_json", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.add_column("stored_files", sa.Column("checksum_sha256", sa.String(length=64), nullable=True))
    op.add_column("stored_files", sa.Column("thumbnail_path", sa.String(length=500), nullable=True))
    op.add_column("stored_files", sa.Column("width", sa.Integer(), nullable=True))
    op.add_column("stored_files", sa.Column("height", sa.Integer(), nullable=True))

    op.create_index("ix_stored_files_entity_type", "stored_files", ["entity_type"])
    op.create_index("ix_stored_files_entity_id", "stored_files", ["entity_id"])
    op.create_index("ix_stored_files_category", "stored_files", ["category"])
    op.create_index("ix_stored_files_checksum_sha256", "stored_files", ["checksum_sha256"])


def downgrade() -> None:
    op.drop_index("ix_stored_files_checksum_sha256", table_name="stored_files")
    op.drop_index("ix_stored_files_category", table_name="stored_files")
    op.drop_index("ix_stored_files_entity_id", table_name="stored_files")
    op.drop_index("ix_stored_files_entity_type", table_name="stored_files")

    op.drop_column("stored_files", "height")
    op.drop_column("stored_files", "width")
    op.drop_column("stored_files", "thumbnail_path")
    op.drop_column("stored_files", "checksum_sha256")
    op.drop_column("stored_files", "metadata_json")
    op.drop_column("stored_files", "tags")
    op.drop_column("stored_files", "description")
    op.drop_column("stored_files", "category")
    op.drop_column("stored_files", "entity_id")
    op.drop_column("stored_files", "entity_type")
