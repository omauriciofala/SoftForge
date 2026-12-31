"""Migração Alembic 0124 — execução de tarefas em um servidor de execução remoto.

Acrescenta o servidor de execução ao projeto, os dados da fila remota à tarefa e o registro
do último contato de cada executor. Nenhuma linha existente muda.

Revision ID: 0124_remote_task_execution
Revises: 0123_dev_tasks_domain_target_no_default
Create Date: 2026-12-31 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0124_remote_task_execution"
down_revision: str | Sequence[str] | None = "0123_dev_tasks_domain_target_no_default"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("execution_host", sa.String(length=64), nullable=True))

    op.add_column("dev_tasks", sa.Column("execution_host", sa.String(length=64), nullable=True))
    op.add_column("dev_tasks", sa.Column("execution_run_id", sa.Uuid(), nullable=True))
    op.add_column("dev_tasks", sa.Column("execution_prompt_snapshot", sa.Text(), nullable=True))
    op.add_column("dev_tasks", sa.Column("execution_timeout_minutes", sa.Integer(), nullable=True))
    op.add_column("dev_tasks", sa.Column("executor_heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_dev_tasks_execution_run_id", "dev_tasks", ["execution_run_id"], unique=False)

    op.create_table(
        "dev_task_executors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("host", sa.String(length=64), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_dev_task_executors_workspace_id_workspaces",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dev_task_executors"),
        sa.UniqueConstraint("workspace_id", "host", name="uq_dev_task_executors_workspace_host"),
    )
    op.create_index("ix_dev_task_executors_id", "dev_task_executors", ["id"], unique=False)
    op.create_index("ix_dev_task_executors_workspace_id", "dev_task_executors", ["workspace_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_dev_task_executors_workspace_id", table_name="dev_task_executors")
    op.drop_index("ix_dev_task_executors_id", table_name="dev_task_executors")
    op.drop_table("dev_task_executors")
    op.drop_index("ix_dev_tasks_execution_run_id", table_name="dev_tasks")
    for column in (
        "executor_heartbeat_at",
        "execution_timeout_minutes",
        "execution_prompt_snapshot",
        "execution_run_id",
        "execution_host",
    ):
        op.drop_column("dev_tasks", column)
    op.drop_column("projects", "execution_host")
