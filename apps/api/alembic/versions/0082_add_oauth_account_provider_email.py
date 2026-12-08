"""Migração Alembic 0082 — Coluna provider_email em oauth_accounts.

Revision ID: 0082_add_oauth_account_provider_email
Revises: 0081_add_conversa_group_send_restrictions
Create Date: 2026-12-08 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0082_add_oauth_account_provider_email"
down_revision: str | Sequence[str] | None = "0080_add_toolbox_mail_importer"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_cols = (
        {col["name"] for col in inspector.get_columns("oauth_accounts")}
        if inspector is not None
        else set()
    )

    with op.batch_alter_table("oauth_accounts", schema=None) as batch_op:
        if "provider_email" not in existing_cols:
            batch_op.add_column(
                sa.Column("provider_email", sa.String(length=255), nullable=True)
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_cols = (
        {col["name"] for col in inspector.get_columns("oauth_accounts")}
        if inspector is not None
        else {"provider_email"}
    )

    with op.batch_alter_table("oauth_accounts", schema=None) as batch_op:
        if "provider_email" in existing_cols:
            batch_op.drop_column("provider_email")
