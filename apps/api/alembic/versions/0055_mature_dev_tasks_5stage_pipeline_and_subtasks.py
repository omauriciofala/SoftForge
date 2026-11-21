"""Mature dev_tasks 5-stage pipeline, subtasks (parent_task_id), and release tracking.

Revision ID: 0055_mature_dev_tasks_5stage_pipeline_and_subtasks
Revises: 0054_add_webmail_stalwart_slice
Create Date: 2026-11-21 00:18:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055_mature_dev_tasks_5stage_pipeline_and_subtasks"
down_revision: str | None = "0054_add_webmail_stalwart_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dev_tasks",
        sa.Column("parent_task_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("interview_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("plan_markdown", sa.Text(), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("delivery_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("dev_commit_sha", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("prod_version", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column(
            "domain_target",
            sa.String(length=120),
            server_default="softforge.redepronta.com",
            nullable=False,
        ),
    )

    op.create_index(
        "ix_dev_tasks_parent_task_id",
        "dev_tasks",
        ["parent_task_id"],
        unique=False,
    )
    with op.batch_alter_table("dev_tasks") as batch_op:
        batch_op.create_foreign_key(
            "fk_dev_tasks_parent_task_id_dev_tasks",
            "dev_tasks",
            ["parent_task_id"],
            ["id"],
            ondelete="CASCADE",
        )

    op.execute(sa.text("UPDATE dev_tasks SET status = 'planned' WHERE status = 'todo'"))


def downgrade() -> None:
    op.execute(sa.text("UPDATE dev_tasks SET status = 'todo' WHERE status = 'planned'"))
    with op.batch_alter_table("dev_tasks") as batch_op:
        batch_op.drop_constraint("fk_dev_tasks_parent_task_id_dev_tasks", type_="foreignkey")
    op.drop_index("ix_dev_tasks_parent_task_id", table_name="dev_tasks")
    with op.batch_alter_table("dev_tasks") as batch_op:
        batch_op.drop_column("domain_target")
        batch_op.drop_column("prod_version")
        batch_op.drop_column("dev_commit_sha")
        batch_op.drop_column("delivery_summary")
        batch_op.drop_column("plan_markdown")
        batch_op.drop_column("interview_summary")
        batch_op.drop_column("parent_task_id")
