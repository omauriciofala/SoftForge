"""Add preferred_font_scale to users table for individual session/account font scaling.

Revision ID: 0019_add_user_preferred_font_scale
Revises: 0018_add_dev_task_number_and_slice
Create Date: 2026-10-28 13:05:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0019_add_user_preferred_font_scale"
down_revision: str | None = "0018_add_dev_task_number_and_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("preferred_font_scale", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "preferred_font_scale")
