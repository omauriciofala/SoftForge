"""Migração Alembic 0071 — Persistência de agent_conversation_id e agent_profile na DevTask.

Revision ID: 0071_add_dev_task_agent_conversation
Revises: 0070_add_webmail_slugs
Create Date: 2026-11-26 06:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0071_add_dev_task_agent_conversation"
down_revision: str | Sequence[str] | None = "0070_add_webmail_slugs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("dev_tasks", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("agent_conversation_id", sa.String(length=128), nullable=True)
        )
        batch_op.add_column(
            sa.Column("agent_profile", sa.String(length=32), nullable=True)
        )
        batch_op.create_index(
            "ix_dev_tasks_agent_conversation_id",
            ["agent_conversation_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("dev_tasks", schema=None) as batch_op:
        batch_op.drop_index("ix_dev_tasks_agent_conversation_id")
        batch_op.drop_column("agent_profile")
        batch_op.drop_column("agent_conversation_id")
