"""Add person_id soft-link to conversa_contacts and backfill existing 1:1 links.

Revision ID: 0045_add_conversa_contact_person_link
Revises: 0044_add_pessoas_contact_role
Create Date: 2026-11-18 09:29:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045_add_conversa_contact_person_link"
down_revision: str | None = "0044_add_pessoas_contact_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversa_contacts",
        sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index(
        "ix_conversa_contacts_person_id",
        "conversa_contacts",
        ["person_id"],
        unique=False,
    )
    op.execute(
        sa.text(
            """
            UPDATE conversa_contacts
            SET person_id = (
                SELECT p.id
                FROM pessoas_persons p
                WHERE p.whatsapp_contact_id = conversa_contacts.id
                  AND p.workspace_id = conversa_contacts.workspace_id
                  AND p.is_trashed = FALSE
                LIMIT 1
            )
            WHERE EXISTS (
                SELECT 1
                FROM pessoas_persons p
                WHERE p.whatsapp_contact_id = conversa_contacts.id
                  AND p.workspace_id = conversa_contacts.workspace_id
                  AND p.is_trashed = FALSE
            )
            """
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("conversa_contacts") as batch_op:
        batch_op.drop_index("ix_conversa_contacts_person_id")
        batch_op.drop_column("person_id")
