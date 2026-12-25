"""Migração Alembic 0121 — Solicitações (/ia/solicitacoes) e Via Expressa/Completa em DevTasks (ADR-0025).

Revision ID: 0121_dev_solicitations_and_execution_mode
Revises: 0120_rdo_obras_slug
Create Date: 2026-12-25 18:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0121_dev_solicitations_and_execution_mode"
down_revision: str | Sequence[str] | None = "0120_rdo_obras_slug"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dev_tasks",
        sa.Column(
            "execution_mode",
            sa.String(length=16),
            nullable=False,
            server_default="full",
        ),
    )
    op.create_index("ix_dev_tasks_execution_mode", "dev_tasks", ["execution_mode"])

    op.create_table(
        "dev_solicitations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="aberta"),
        sa.Column("attachments", sa.JSON(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by_name", sa.String(length=120), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "code", name="uq_dev_solicitations_workspace_code"),
    )
    op.create_index("ix_dev_solicitations_workspace_id", "dev_solicitations", ["workspace_id"])
    op.create_index("ix_dev_solicitations_project_id", "dev_solicitations", ["project_id"])
    op.create_index("ix_dev_solicitations_status", "dev_solicitations", ["status"])
    op.create_index("ix_dev_solicitations_code", "dev_solicitations", ["code"])

    op.create_table(
        "dev_solicitation_labels",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("color", sa.String(length=24), nullable=False, server_default="#228be6"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_dev_solicitation_labels_ws_slug"),
    )
    op.create_index("ix_dev_solicitation_labels_workspace_id", "dev_solicitation_labels", ["workspace_id"])

    op.create_table(
        "dev_solicitation_label_links",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "solicitation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("dev_solicitations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "label_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("dev_solicitation_labels.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("solicitation_id", "label_id", name="uq_dev_solicitation_label_link"),
    )
    op.create_index("ix_dev_sol_label_links_solicitation_id", "dev_solicitation_label_links", ["solicitation_id"])
    op.create_index("ix_dev_sol_label_links_label_id", "dev_solicitation_label_links", ["label_id"])

    op.create_table(
        "dev_solicitation_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "solicitation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("dev_solicitations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("author_type", sa.String(length=16), nullable=False, server_default="human"),
        sa.Column("author_name", sa.String(length=120), nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("assistant_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("attachments", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_dev_sol_messages_workspace_id", "dev_solicitation_messages", ["workspace_id"])
    op.create_index("ix_dev_sol_messages_solicitation_id", "dev_solicitation_messages", ["solicitation_id"])

    op.create_table(
        "dev_solicitation_task_links",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "solicitation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("dev_solicitations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dev_task_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("dev_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("solicitation_id", "dev_task_id", name="uq_dev_sol_task_link"),
    )
    op.create_index("ix_dev_sol_task_links_workspace_id", "dev_solicitation_task_links", ["workspace_id"])
    op.create_index("ix_dev_sol_task_links_solicitation_id", "dev_solicitation_task_links", ["solicitation_id"])
    op.create_index("ix_dev_sol_task_links_dev_task_id", "dev_solicitation_task_links", ["dev_task_id"])


def downgrade() -> None:
    op.drop_table("dev_solicitation_task_links")
    op.drop_table("dev_solicitation_messages")
    op.drop_table("dev_solicitation_label_links")
    op.drop_table("dev_solicitation_labels")
    op.drop_table("dev_solicitations")
    op.drop_index("ix_dev_tasks_execution_mode", table_name="dev_tasks")
    op.drop_column("dev_tasks", "execution_mode")
