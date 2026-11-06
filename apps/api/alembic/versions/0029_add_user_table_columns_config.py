"""Add table_columns_config JSON column to users for per-user canonical grid column customization.

Revision ID: 0029_add_user_table_columns_config
Revises: 0028_add_workspace_member_open_tabs
Create Date: 2026-11-06 09:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029_add_user_table_columns_config"
down_revision: str | None = "0028_add_workspace_member_open_tabs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("table_columns_config", sa.JSON(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("users", "table_columns_config")
