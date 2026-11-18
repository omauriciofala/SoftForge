"""Add is_contact role flag to pessoas_persons.

Revision ID: 0044_add_pessoas_contact_role
Revises: 0043_whatsapp_engine_objectives_and_pending_media
Create Date: 2026-11-18 09:28:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044_add_pessoas_contact_role"
down_revision: str | None = "0043_whatsapp_engine_objectives_and_pending_media"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pessoas_persons",
        sa.Column(
            "is_contact",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.create_index(
        "ix_pessoas_persons_is_contact",
        "pessoas_persons",
        ["is_contact"],
        unique=False,
    )
    op.execute(
        sa.text(
            "UPDATE pessoas_persons SET is_contact = TRUE WHERE whatsapp_contact_id IS NOT NULL"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("pessoas_persons") as batch_op:
        batch_op.drop_index("ix_pessoas_persons_is_contact")
        batch_op.drop_column("is_contact")
