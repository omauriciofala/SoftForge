"""Decouple hard SQL ForeignKeys from Core table pessoas_persons to optional slices (ADR-0007).

Revision ID: 0039_decouple_pessoas_optional_slice_fks
Revises: 0038_add_suprimentos_justification_types
Create Date: 2026-11-13 13:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0039_decouple_pessoas_optional_slice_fks"
down_revision: str | None = "0038_add_suprimentos_justification_types"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    # Em modo offline (--sql), emite DROP CONSTRAINT IF EXISTS padrão PostgreSQL
    if context.is_offline_mode():
        op.execute(
            "ALTER TABLE pessoas_persons "
            "DROP CONSTRAINT IF EXISTS fk_pessoas_persons_financas_party_id_financas_parties, "
            "DROP CONSTRAINT IF EXISTS pessoas_persons_financas_party_id_fkey, "
            "DROP CONSTRAINT IF EXISTS fk_pessoas_persons_whatsapp_contact_id_conversa_contacts, "
            "DROP CONSTRAINT IF EXISTS pessoas_persons_whatsapp_contact_id_fkey"
        )
        return

    inspector = sa.inspect(bind)
    if "pessoas_persons" not in inspector.get_table_names():
        return

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("pessoas_persons")}
    fks_to_drop = [
        fk["name"]
        for fk in inspector.get_foreign_keys("pessoas_persons")
        if fk.get("name")
        and fk.get("referred_table") in {"financas_parties", "conversa_contacts"}
    ]

    if fks_to_drop:
        with op.batch_alter_table("pessoas_persons") as batch_op:
            for fk_name in fks_to_drop:
                batch_op.drop_constraint(fk_name, type_="foreignkey")

    if "ix_pessoas_persons_financas_party_id" not in existing_indexes:
        op.create_index(
            "ix_pessoas_persons_financas_party_id",
            "pessoas_persons",
            ["financas_party_id"],
        )
    if "ix_pessoas_persons_whatsapp_contact_id" not in existing_indexes:
        op.create_index(
            "ix_pessoas_persons_whatsapp_contact_id",
            "pessoas_persons",
            ["whatsapp_contact_id"],
        )


def downgrade() -> None:
    if context.is_offline_mode():
        return
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "pessoas_persons" not in tables:
        return

    with op.batch_alter_table("pessoas_persons") as batch_op:
        if "financas_parties" in tables:
            batch_op.create_foreign_key(
                "fk_pessoas_persons_financas_party_id_financas_parties",
                "financas_parties",
                ["financas_party_id"],
                ["id"],
                ondelete="SET NULL",
            )
        if "conversa_contacts" in tables:
            batch_op.create_foreign_key(
                "fk_pessoas_persons_whatsapp_contact_id_conversa_contacts",
                "conversa_contacts",
                ["whatsapp_contact_id"],
                ["id"],
                ondelete="SET NULL",
            )
