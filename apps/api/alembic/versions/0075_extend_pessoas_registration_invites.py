"""Migração Alembic 0075 — Evolução de pessoas_registration_invites (papéis, vínculo Conversa e revogação).

Revision ID: 0075_extend_pessoas_registration_invites
Revises: 0074_add_conversa_group_sender_stamp
Create Date: 2026-11-28 01:55:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0075_extend_pessoas_registration_invites"
down_revision: str | Sequence[str] | None = "0074_add_conversa_group_sender_stamp"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("pessoas_registration_invites", schema=None) as batch_op:
        batch_op.add_column(sa.Column("roles_json", sa.JSON(), nullable=True))
        batch_op.add_column(
            sa.Column("conversa_contact_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "invite_mode",
                sa.String(length=32),
                nullable=False,
                server_default="basic_person",
            )
        )
        batch_op.add_column(
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("revoked_by_name", sa.String(length=160), nullable=True)
        )
        batch_op.add_column(sa.Column("note", sa.String(length=255), nullable=True))
        batch_op.create_index(
            "ix_pessoas_registration_invites_conversa_contact_id",
            ["conversa_contact_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("pessoas_registration_invites", schema=None) as batch_op:
        batch_op.drop_index("ix_pessoas_registration_invites_conversa_contact_id")
        batch_op.drop_column("note")
        batch_op.drop_column("revoked_by_name")
        batch_op.drop_column("revoked_at")
        batch_op.drop_column("invite_mode")
        batch_op.drop_column("conversa_contact_id")
        batch_op.drop_column("roles_json")
