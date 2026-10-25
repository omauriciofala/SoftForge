"""Add sequential task_number and slice_name to dev_tasks table.

Revision ID: 0018_add_dev_task_number_and_slice
Revises: 0017_evolve_storage_polymorphic_and_media
Create Date: 2026-10-25 11:28:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0018_add_dev_task_number_and_slice"
down_revision: str | None = "0017_evolve_storage_polymorphic_and_media"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dev_tasks",
        sa.Column("task_number", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("slice_name", sa.String(length=100), server_default="core", nullable=False),
    )
    op.create_index("ix_dev_tasks_task_number", "dev_tasks", ["task_number"])
    op.create_index("ix_dev_tasks_slice_name", "dev_tasks", ["slice_name"])


def downgrade() -> None:
    op.drop_index("ix_dev_tasks_slice_name", table_name="dev_tasks")
    op.drop_index("ix_dev_tasks_task_number", table_name="dev_tasks")
    op.drop_column("dev_tasks", "slice_name")
    op.drop_column("dev_tasks", "task_number")
