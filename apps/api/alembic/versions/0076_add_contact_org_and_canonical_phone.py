"""Migração Alembic 0076 — Organização N:1 e canonical_phone em conversa_contacts.

Revision ID: 0076_add_contact_org_and_canonical_phone
Revises: 0075_extend_pessoas_registration_invites
Create Date: 2026-11-28 22:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from src.core.phone_utils import extract_contact_canonical_phone

revision: str = "0076_add_contact_org_and_canonical_phone"
down_revision: str | Sequence[str] | None = "0075_extend_pessoas_registration_invites"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("conversa_contacts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("canonical_phone", sa.String(length=32), nullable=True)
        )
        batch_op.add_column(
            sa.Column("organization_person_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.create_index(
            "ix_conversa_contacts_canonical_phone",
            ["canonical_phone"],
            unique=False,
        )
        batch_op.create_index(
            "ix_conversa_contacts_organization_person_id",
            ["organization_person_id"],
            unique=False,
        )

    if not op.get_context().as_sql:
        bind = op.get_bind()
        rows = bind.execute(
            sa.text("SELECT id, phone, wa_identity, wa_user_id FROM conversa_contacts")
        ).fetchall()
        for row_id, phone, wa_identity, wa_user_id in rows:
            canonical = extract_contact_canonical_phone(phone, wa_identity, wa_user_id)
            if canonical:
                bind.execute(
                    sa.text(
                        "UPDATE conversa_contacts SET canonical_phone = :canonical WHERE id = :id"
                    ),
                    {"canonical": canonical, "id": row_id},
                )


def downgrade() -> None:
    with op.batch_alter_table("conversa_contacts", schema=None) as batch_op:
        batch_op.drop_index("ix_conversa_contacts_organization_person_id")
        batch_op.drop_index("ix_conversa_contacts_canonical_phone")
        batch_op.drop_column("organization_person_id")
        batch_op.drop_column("canonical_phone")
