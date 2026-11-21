"""Add global webmail_user_smtp_configs table for personal SMTP per user.

Revision ID: 0056_add_webmail_user_smtp_config
Revises: 0055_mature_dev_tasks_5stage_pipeline_and_subtasks
Create Date: 2026-11-21 14:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056_add_webmail_user_smtp_config"
down_revision: str | None = "0055_mature_dev_tasks_5stage_pipeline_and_subtasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webmail_user_smtp_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_name", sa.String(length=160), nullable=True),
        sa.Column("smtp_host", sa.String(length=255), nullable=False),
        sa.Column("smtp_port", sa.Integer(), server_default="587", nullable=False),
        sa.Column("security", sa.String(length=16), server_default="starttls", nullable=False),
        sa.Column("smtp_username", sa.String(length=255), nullable=False),
        sa.Column("smtp_password_encrypted", sa.Text(), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_status", sa.String(length=20), nullable=True),
        sa.Column("last_test_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_webmail_user_smtp_configs_user_id"),
    )
    op.create_index("ix_webmail_user_smtp_configs_id", "webmail_user_smtp_configs", ["id"])
    op.create_index(
        "ix_webmail_user_smtp_configs_user_id",
        "webmail_user_smtp_configs",
        ["user_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_webmail_user_smtp_configs_user_id", table_name="webmail_user_smtp_configs")
    op.drop_index("ix_webmail_user_smtp_configs_id", table_name="webmail_user_smtp_configs")
    op.drop_table("webmail_user_smtp_configs")
