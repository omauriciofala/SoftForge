"""Add observer_reports table for /auditoria/observador history and unified Prod+Dev probes.

Revision ID: 0033_add_observer_reports
Revises: 0032_add_storage_file_person_links
Create Date: 2026-11-10 14:24:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_add_observer_reports"
down_revision: str | None = "0032_add_storage_file_person_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "observer_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("triggered_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("triggered_by_email", sa.String(length=255), nullable=True),
        sa.Column("trigger_source", sa.String(length=40), nullable=False, server_default="manual_ui"),
        sa.Column("overall_status", sa.String(length=32), nullable=False, server_default="healthy"),
        sa.Column("prod_status", sa.String(length=32), nullable=False, server_default="healthy"),
        sa.Column("prod_containers_healthy", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("prod_containers_total", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("prod_api_errors_24h", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_j_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_j_retried", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_j_complete", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("incidents_total_24h", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("incidents_500_24h", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("incidents_slow_24h", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("guardrails_passed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("guardrails_summary", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("summary_prod", sa.Text(), nullable=False, server_default=""),
        sa.Column("summary_observe", sa.Text(), nullable=False, server_default=""),
        sa.Column("summary_dev", sa.Text(), nullable=False, server_default=""),
        sa.Column("priorities", sa.JSON(), nullable=False),
        sa.Column("snapshot_payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_observer_reports_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["triggered_by_user_id"],
            ["users.id"],
            name=op.f("fk_observer_reports_triggered_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_observer_reports")),
    )
    op.create_index(op.f("ix_observer_reports_id"), "observer_reports", ["id"], unique=False)
    op.create_index(
        op.f("ix_observer_reports_workspace_id"), "observer_reports", ["workspace_id"], unique=False
    )
    op.create_index(
        op.f("ix_observer_reports_triggered_by_user_id"),
        "observer_reports",
        ["triggered_by_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_observer_reports_trigger_source"),
        "observer_reports",
        ["trigger_source"],
        unique=False,
    )
    op.create_index(
        op.f("ix_observer_reports_overall_status"),
        "observer_reports",
        ["overall_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_observer_reports_overall_status"), table_name="observer_reports")
    op.drop_index(op.f("ix_observer_reports_trigger_source"), table_name="observer_reports")
    op.drop_index(op.f("ix_observer_reports_triggered_by_user_id"), table_name="observer_reports")
    op.drop_index(op.f("ix_observer_reports_workspace_id"), table_name="observer_reports")
    op.drop_index(op.f("ix_observer_reports_id"), table_name="observer_reports")
    op.drop_table("observer_reports")
