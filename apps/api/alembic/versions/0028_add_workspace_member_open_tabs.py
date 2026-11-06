"""Add open_tabs JSON column to workspace_members for persistent in-app tabs across browsers.

Revision ID: 0028_add_workspace_member_open_tabs
Revises: 0027_add_tickets_app_slices
Create Date: 2026-11-05 21:09:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_add_workspace_member_open_tabs"
down_revision: str | None = "0027_add_tickets_app_slices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspace_members",
        sa.Column("open_tabs", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("workspace_members", "open_tabs")
