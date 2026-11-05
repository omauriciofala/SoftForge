"""Add Financas App tables (accounts, categories, cost_centers, parties, payment_methods, tags, entries, settlements).

Revision ID: 0024_add_financas_app_slices
Revises: 0023_add_conversa_phase3_slices
Create Date: 2026-11-05 10:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_add_financas_app_slices"
down_revision: str | None = "0023_add_conversa_phase3_slices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "financas_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("account_type", sa.String(length=30), nullable=False, server_default="checking"),
        sa.Column("bank_code", sa.String(length=20), nullable=True),
        sa.Column("bank_name", sa.String(length=120), nullable=True),
        sa.Column("agency", sa.String(length=30), nullable=True),
        sa.Column("account_number", sa.String(length=40), nullable=True),
        sa.Column("pix_key", sa.String(length=140), nullable=True),
        sa.Column("credit_limit", sa.Float(), nullable=False, server_default="0"),
        sa.Column("closing_day", sa.Integer(), nullable=True),
        sa.Column("due_day", sa.Integer(), nullable=True),
        sa.Column("initial_balance", sa.Float(), nullable=False, server_default="0"),
        sa.Column("initial_balance_date", sa.String(length=20), nullable=True),
        sa.Column("color", sa.String(length=20), nullable=False, server_default="#06064D"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("observations", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_accounts_workspace_id", "financas_accounts", ["workspace_id"])
    op.create_index("ix_financas_accounts_account_type", "financas_accounts", ["account_type"])

    op.create_table(
        "financas_categories",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("category_type", sa.String(length=20), nullable=False, server_default="expense"),
        sa.Column(
            "parent_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_categories_workspace_id", "financas_categories", ["workspace_id"])
    op.create_index("ix_financas_categories_code", "financas_categories", ["code"])

    op.create_table(
        "financas_cost_centers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_cost_centers_workspace_id", "financas_cost_centers", ["workspace_id"])

    op.create_table(
        "financas_parties",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("trade_name", sa.String(length=160), nullable=True),
        sa.Column("person_type", sa.String(length=10), nullable=False, server_default="PJ"),
        sa.Column("document", sa.String(length=30), nullable=True),
        sa.Column("is_supplier", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_customer", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("email", sa.String(length=140), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("uf", sa.String(length=10), nullable=True),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_parties_workspace_id", "financas_parties", ["workspace_id"])

    op.create_table(
        "financas_payment_methods",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_payment_methods_workspace_id", "financas_payment_methods", ["workspace_id"])

    op.create_table(
        "financas_tags",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("color", sa.String(length=20), nullable=False, server_default="#FC6714"),
        sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_tags_workspace_id", "financas_tags", ["workspace_id"])

    op.create_table(
        "financas_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("entry_type", sa.String(length=25), nullable=False, server_default="payable"),
        sa.Column("description", sa.String(length=220), nullable=False),
        sa.Column("document_number", sa.String(length=80), nullable=True),
        sa.Column(
            "party_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_parties.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("party_name", sa.String(length=160), nullable=True),
        sa.Column("party_document", sa.String(length=30), nullable=True),
        sa.Column(
            "category_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "cost_center_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_cost_centers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "account_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "payment_method_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_payment_methods.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("competence_date", sa.String(length=15), nullable=False),
        sa.Column("due_date", sa.String(length=15), nullable=False),
        sa.Column("original_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("discount_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("interest_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("paid_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("balance_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("last_settlement_date", sa.String(length=15), nullable=True),
        sa.Column("recurrence_type", sa.String(length=20), nullable=False, server_default="single"),
        sa.Column("recurrence_frequency", sa.String(length=20), nullable=True),
        sa.Column("recurrence_group_id", sa.String(length=50), nullable=True),
        sa.Column("installment_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("installment_total", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("tags_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("observations", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_entries_workspace_id", "financas_entries", ["workspace_id"])
    op.create_index("ix_financas_entries_entry_type", "financas_entries", ["entry_type"])
    op.create_index("ix_financas_entries_due_date", "financas_entries", ["due_date"])
    op.create_index("ix_financas_entries_status", "financas_entries", ["status"])

    op.create_table(
        "financas_settlements",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "entry_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "payment_method_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financas_payment_methods.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("settlement_date", sa.String(length=15), nullable=False),
        sa.Column("principal_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("interest_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("discount_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("net_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("document_ref", sa.String(length=80), nullable=True),
        sa.Column("observations", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financas_settlements_workspace_id", "financas_settlements", ["workspace_id"])
    op.create_index("ix_financas_settlements_entry_id", "financas_settlements", ["entry_id"])
    op.create_index("ix_financas_settlements_account_id", "financas_settlements", ["account_id"])
    op.create_index("ix_financas_settlements_settlement_date", "financas_settlements", ["settlement_date"])


def downgrade() -> None:
    op.drop_table("financas_settlements")
    op.drop_table("financas_entries")
    op.drop_table("financas_tags")
    op.drop_table("financas_payment_methods")
    op.drop_table("financas_parties")
    op.drop_table("financas_cost_centers")
    op.drop_table("financas_categories")
    op.drop_table("financas_accounts")
