"""Migração Alembic 0072 — Chaves PIX e Contas Bancárias 1:N em Pessoas.

Revision ID: 0072_add_pessoas_financial_accounts
Revises: 0071_add_dev_task_agent_conversation
Create Date: 2026-11-26 23:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0072_add_pessoas_financial_accounts"
down_revision: str | Sequence[str] | None = "0071_add_dev_task_agent_conversation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pessoas_financial_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("pix_key_type", sa.String(length=20), nullable=True),
        sa.Column("pix_key", sa.String(length=180), nullable=True),
        sa.Column("bank_code", sa.String(length=20), nullable=True),
        sa.Column("bank_name", sa.String(length=120), nullable=True),
        sa.Column("agency", sa.String(length=30), nullable=True),
        sa.Column("account_number", sa.String(length=40), nullable=True),
        sa.Column("account_type", sa.String(length=20), nullable=True),
        sa.Column("holder_name", sa.String(length=160), nullable=True),
        sa.Column("holder_document", sa.String(length=30), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_pessoas_financial_accounts_id",
        "pessoas_financial_accounts",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_pessoas_financial_accounts_workspace_id",
        "pessoas_financial_accounts",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_pessoas_financial_accounts_person_id",
        "pessoas_financial_accounts",
        ["person_id"],
        unique=False,
    )
    op.create_index(
        "ix_pessoas_financial_accounts_is_default",
        "pessoas_financial_accounts",
        ["is_default"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_pessoas_financial_accounts_is_default", table_name="pessoas_financial_accounts")
    op.drop_index("ix_pessoas_financial_accounts_person_id", table_name="pessoas_financial_accounts")
    op.drop_index("ix_pessoas_financial_accounts_workspace_id", table_name="pessoas_financial_accounts")
    op.drop_index("ix_pessoas_financial_accounts_id", table_name="pessoas_financial_accounts")
    op.drop_table("pessoas_financial_accounts")
