"""Migração Alembic 0074 — Flag group_sender_stamp_enabled em conversa_agent_configs.

Revision ID: 0074_add_conversa_group_sender_stamp
Revises: 0073_add_webmail_smtp_from_email
Create Date: 2026-11-27 23:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0074_add_conversa_group_sender_stamp"
down_revision: str | Sequence[str] | None = "0073_add_webmail_smtp_from_email"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("conversa_agent_configs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "group_sender_stamp_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("conversa_agent_configs", schema=None) as batch_op:
        batch_op.drop_column("group_sender_stamp_enabled")
