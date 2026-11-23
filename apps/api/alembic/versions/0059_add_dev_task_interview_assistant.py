"""Add dev_task interview assistant fields and ai_conversations dev_task_id link.

Revision ID: 0059_add_dev_task_interview_assistant
Revises: 0058_evolve_projects_agentic_hub_drop_legacy_tasks
Create Date: 2026-11-23 17:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0059_add_dev_task_interview_assistant"
down_revision: str | None = "0058_evolve_projects_agentic_hub_drop_legacy_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))

    has_dev_tasks = True
    has_ai_conversations = True
    dev_task_cols: set[str] = set()
    ai_conv_cols: set[str] = set()

    if is_online:
        inspector = sa.inspect(bind)
        has_dev_tasks = inspector.has_table("dev_tasks")
        has_ai_conversations = inspector.has_table("ai_conversations")
        if has_dev_tasks:
            dev_task_cols = {c["name"] for c in inspector.get_columns("dev_tasks")}
        if has_ai_conversations:
            ai_conv_cols = {c["name"] for c in inspector.get_columns("ai_conversations")}

    if has_dev_tasks:
        if "execution_prompt" not in dev_task_cols:
            op.add_column("dev_tasks", sa.Column("execution_prompt", sa.Text(), nullable=True))
        if "self_evaluation" not in dev_task_cols:
            op.add_column("dev_tasks", sa.Column("self_evaluation", sa.JSON(), nullable=True))

    if has_ai_conversations and "dev_task_id" not in ai_conv_cols:
        op.add_column("ai_conversations", sa.Column("dev_task_id", sa.Uuid(as_uuid=True), nullable=True))
        op.create_index(
            op.f("ix_ai_conversations_dev_task_id"),
            "ai_conversations",
            ["dev_task_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))

    has_dev_tasks = True
    has_ai_conversations = True
    if is_online:
        inspector = sa.inspect(bind)
        has_dev_tasks = inspector.has_table("dev_tasks")
        has_ai_conversations = inspector.has_table("ai_conversations")

    if has_ai_conversations:
        op.drop_index(op.f("ix_ai_conversations_dev_task_id"), table_name="ai_conversations")
        with op.batch_alter_table("ai_conversations") as batch_op:
            batch_op.drop_column("dev_task_id")

    if has_dev_tasks:
        with op.batch_alter_table("dev_tasks") as batch_op:
            batch_op.drop_column("self_evaluation")
            batch_op.drop_column("execution_prompt")
