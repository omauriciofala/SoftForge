"""Migração Alembic 0083 — Flags de restrição de envio em conversa_whatsapp_groups.

Revision ID: 0083_add_conversa_group_send_restrictions
Revises: 0082_add_oauth_account_provider_email
Create Date: 2026-12-08 12:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0083_add_conversa_group_send_restrictions"
down_revision: str | Sequence[str] | None = "0082_add_oauth_account_provider_email"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_cols = (
        {col["name"] for col in inspector.get_columns("conversa_whatsapp_groups")}
        if inspector is not None
        else set()
    )

    with op.batch_alter_table("conversa_whatsapp_groups", schema=None) as batch_op:
        if "is_announce" not in existing_cols:
            batch_op.add_column(
                sa.Column(
                    "is_announce",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "me_is_admin" not in existing_cols:
            batch_op.add_column(
                sa.Column(
                    "me_is_admin",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "is_participant" not in existing_cols:
            batch_op.add_column(
                sa.Column(
                    "is_participant",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.true(),
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_cols = (
        {col["name"] for col in inspector.get_columns("conversa_whatsapp_groups")}
        if inspector is not None
        else {"is_announce", "me_is_admin", "is_participant"}
    )

    with op.batch_alter_table("conversa_whatsapp_groups", schema=None) as batch_op:
        if "is_participant" in existing_cols:
            batch_op.drop_column("is_participant")
        if "me_is_admin" in existing_cols:
            batch_op.drop_column("me_is_admin")
        if "is_announce" in existing_cols:
            batch_op.drop_column("is_announce")
