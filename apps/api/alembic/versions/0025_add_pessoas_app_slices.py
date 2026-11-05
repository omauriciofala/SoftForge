"""Add Pessoas App tables (persons, groups, person_group_links, registration_invites).

Revision ID: 0025_add_pessoas_app_slices
Revises: 0024_add_financas_app_slices
Create Date: 2026-11-05 12:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_add_pessoas_app_slices"
down_revision: str | None = "0024_add_financas_app_slices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pessoas_persons",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("profile_name", sa.String(length=255), nullable=True),
        sa.Column("doc_num", sa.String(length=20), nullable=True),
        sa.Column("person_type", sa.String(length=10), nullable=False, server_default="PF"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("register_date", sa.Date(), nullable=False, server_default=sa.func.current_date()),
        # PF
        sa.Column("pf_rg", sa.String(length=30), nullable=True),
        sa.Column("pf_birth_date", sa.Date(), nullable=True),
        sa.Column("pf_gender", sa.String(length=40), nullable=True),
        sa.Column("mother_name", sa.String(length=255), nullable=True),
        sa.Column("father_name", sa.String(length=255), nullable=True),
        sa.Column("place_of_birth", sa.String(length=120), nullable=True),
        sa.Column("education_level", sa.String(length=80), nullable=True),
        sa.Column("marital_status", sa.String(length=60), nullable=True),
        # PJ
        sa.Column("pj_state_number", sa.String(length=40), nullable=True),
        sa.Column("pj_city_number", sa.String(length=40), nullable=True),
        sa.Column("pj_foundation_date", sa.Date(), nullable=True),
        sa.Column("pj_cnae", sa.String(length=160), nullable=True),
        # Contatos
        sa.Column("ct_main_email", sa.String(length=255), nullable=True),
        sa.Column("ct_website_url", sa.String(length=255), nullable=True),
        sa.Column("ct_mobile_phone", sa.String(length=40), nullable=True),
        sa.Column("ct_whatsapp_phone", sa.String(length=40), nullable=True),
        sa.Column("ct_landline_phone", sa.String(length=40), nullable=True),
        # Endereço
        sa.Column("addr_postcode", sa.String(length=20), nullable=True),
        sa.Column("addr_street", sa.String(length=255), nullable=True),
        sa.Column("addr_number", sa.String(length=40), nullable=True),
        sa.Column("addr_complement", sa.String(length=255), nullable=True),
        sa.Column("addr_neighborhood", sa.String(length=120), nullable=True),
        sa.Column("addr_city", sa.String(length=120), nullable=True),
        sa.Column("addr_state", sa.String(length=10), nullable=True),
        sa.Column("addr_ibge_code", sa.String(length=20), nullable=True),
        # 9 Papéis
        sa.Column("is_customer", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_supplier", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_employee", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_outsourced", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_seller", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_driver", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_carrier", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_requester", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_user", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("notes", sa.Text(), nullable=True),
        # Vínculos
        sa.Column(
            "financas_party_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_parties.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "whatsapp_contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversa_contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # Lixeira
        sa.Column("is_trashed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by_name", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_pessoas_persons_workspace_id", "pessoas_persons", ["workspace_id"])
    op.create_index("ix_pessoas_persons_doc_num", "pessoas_persons", ["doc_num"])
    op.create_index("ix_pessoas_persons_person_type", "pessoas_persons", ["person_type"])
    op.create_index("ix_pessoas_persons_is_trashed", "pessoas_persons", ["is_trashed"])

    op.create_table(
        "pessoas_groups",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("color", sa.String(length=24), nullable=False, server_default="#206bc4"),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_trashed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by_name", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_pessoas_groups_workspace_id", "pessoas_groups", ["workspace_id"])
    op.create_index("ix_pessoas_groups_is_trashed", "pessoas_groups", ["is_trashed"])

    op.create_table(
        "pessoas_person_group_links",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "group_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "person_id", "group_id", name="uq_pessoas_person_group_link"),
    )
    op.create_index("ix_pessoas_person_group_links_workspace_id", "pessoas_person_group_links", ["workspace_id"])
    op.create_index("ix_pessoas_person_group_links_person_id", "pessoas_person_group_links", ["person_id"])
    op.create_index("ix_pessoas_person_group_links_group_id", "pessoas_person_group_links", ["group_id"])

    op.create_table(
        "pessoas_registration_invites",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token", sa.String(length=64), unique=True, nullable=False),
        sa.Column("default_role", sa.String(length=40), nullable=False, server_default="customer"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_by_name", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_pessoas_registration_invites_workspace_id", "pessoas_registration_invites", ["workspace_id"])
    op.create_index("ix_pessoas_registration_invites_token", "pessoas_registration_invites", ["token"])


def downgrade() -> None:
    op.drop_table("pessoas_registration_invites")
    op.drop_table("pessoas_person_group_links")
    op.drop_table("pessoas_groups")
    op.drop_table("pessoas_persons")
