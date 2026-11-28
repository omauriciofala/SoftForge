"""Migração Alembic 0073 — Coluna from_email no SMTP pessoal do Webmail.

Revision ID: 0073_add_webmail_smtp_from_email
Revises: 0072_add_pessoas_financial_accounts
Create Date: 2026-11-27 23:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0073_add_webmail_smtp_from_email"
down_revision: str | Sequence[str] | None = "0072_add_pessoas_financial_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("webmail_user_smtp_configs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("from_email", sa.String(length=255), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("webmail_user_smtp_configs", schema=None) as batch_op:
        batch_op.drop_column("from_email")
