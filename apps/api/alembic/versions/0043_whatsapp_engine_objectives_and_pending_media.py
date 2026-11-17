"""Add OmniChannel 3-objective flags to whatsapp_instances and raw_media_info to whatsapp_messages (ADR-0010).

Revision ID: 0043_whatsapp_engine_objectives_and_pending_media
Revises: 0042_conversa_thread_session_timestamps
Create Date: 2026-11-17 16:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043_whatsapp_engine_objectives_and_pending_media"
down_revision: str | None = "0042_conversa_thread_session_timestamps"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "whatsapp_instances",
        sa.Column(
            "enable_conversa",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "whatsapp_instances",
        sa.Column(
            "enable_external_api",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "whatsapp_instances",
        sa.Column(
            "enable_agentic",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "whatsapp_messages",
        sa.Column("raw_media_info", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    with op.batch_alter_table("whatsapp_messages") as batch_op:
        batch_op.drop_column("raw_media_info")

    with op.batch_alter_table("whatsapp_instances") as batch_op:
        batch_op.drop_column("enable_agentic")
        batch_op.drop_column("enable_external_api")
        batch_op.drop_column("enable_conversa")
