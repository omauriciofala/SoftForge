"""Add is_resolved, resolved_at, and resolved_by_email to observer_reports.

Revision ID: 0034_add_resolved_to_observer_reports
Revises: 0033_add_observer_reports
Create Date: 2026-11-11 08:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034_add_resolved_to_observer_reports"
down_revision: str | None = "0033_add_observer_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "observer_reports",
        sa.Column(
            "is_resolved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "observer_reports",
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "observer_reports",
        sa.Column("resolved_by_email", sa.String(length=255), nullable=True),
    )
    op.create_index(
        op.f("ix_observer_reports_is_resolved"),
        "observer_reports",
        ["is_resolved"],
        unique=False,
    )

    # Backfill: marca todas as execuções anteriores à mais recente de cada workspace como resolvidas
    op.execute(
        sa.text(
            """
            UPDATE observer_reports
            SET is_resolved = TRUE,
                resolved_at = updated_at,
                resolved_by_email = COALESCE(triggered_by_email, 'system@softforge.redepronta.com')
            WHERE id NOT IN (
                SELECT r1.id
                FROM observer_reports r1
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM observer_reports r2
                    WHERE (r2.workspace_id = r1.workspace_id OR (r2.workspace_id IS NULL AND r1.workspace_id IS NULL))
                      AND r2.created_at > r1.created_at
                )
            );
            """
        )
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_observer_reports_is_resolved"), table_name="observer_reports")
    op.drop_column("observer_reports", "resolved_by_email")
    op.drop_column("observer_reports", "resolved_at")
    op.drop_column("observer_reports", "is_resolved")
