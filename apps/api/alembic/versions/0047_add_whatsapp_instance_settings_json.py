"""Add settings_json behavior preferences column to whatsapp_instances.

Revision ID: 0047_add_whatsapp_instance_settings_json
Revises: 0046_add_conversa_thread_code
Create Date: 2026-11-18 13:50:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047_add_whatsapp_instance_settings_json"
down_revision: str | None = "0046_add_conversa_thread_code"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "whatsapp_instances",
        sa.Column(
            "settings_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )


def downgrade() -> None:
    with op.batch_alter_table("whatsapp_instances") as batch_op:
        batch_op.drop_column("settings_json")
