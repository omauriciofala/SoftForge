"""Add started_at and closed_at timestamps to conversa_threads.

Revision ID: 0042_conversa_thread_session_timestamps
Revises: 0041_whatsapp_api_hub_and_webhooks
Create Date: 2026-11-17 10:12:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042_conversa_thread_session_timestamps"
down_revision: str | None = "0041_whatsapp_api_hub_and_webhooks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversa_threads",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "conversa_threads",
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.execute(
        sa.text(
            "UPDATE conversa_threads "
            "SET started_at = COALESCE("
            "    (SELECT MIN(m.created_at) FROM conversa_thread_messages m WHERE m.thread_id = conversa_threads.id),"
            "    created_at"
            ") "
            "WHERE started_at IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE conversa_threads "
            "SET closed_at = updated_at "
            "WHERE status IN ('resolved', 'closed') AND closed_at IS NULL"
        )
    )

    with op.batch_alter_table("conversa_threads") as batch_op:
        batch_op.alter_column(
            "started_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )

    op.create_index(
        "ix_conversa_threads_started_at",
        "conversa_threads",
        ["started_at"],
        unique=False,
    )
    op.create_index(
        "ix_conversa_threads_closed_at",
        "conversa_threads",
        ["closed_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_conversa_threads_closed_at", table_name="conversa_threads")
    op.drop_index("ix_conversa_threads_started_at", table_name="conversa_threads")
    with op.batch_alter_table("conversa_threads") as batch_op:
        batch_op.drop_column("closed_at")
        batch_op.drop_column("started_at")
