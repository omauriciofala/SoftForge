"""Adicionar sender_jid, sender_name e context_ref em whatsapp_messages para unificacao com app.redepronta.com.

Revision ID: 0063_add_whatsapp_message_sender_and_context_ref
Revises: 0062_add_terminal_agent_settings
Create Date: 2026-11-24 20:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0063_add_whatsapp_message_sender_and_context_ref"
down_revision: str | Sequence[str] | None = "0062_add_terminal_agent_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector else set()

    if "whatsapp_messages" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("whatsapp_messages")}
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("whatsapp_messages")}

        if "sender_jid" not in existing_cols:
            op.add_column(
                "whatsapp_messages",
                sa.Column("sender_jid", sa.String(length=120), nullable=True),
            )
        if "sender_name" not in existing_cols:
            op.add_column(
                "whatsapp_messages",
                sa.Column("sender_name", sa.String(length=160), nullable=True),
            )
        if "context_ref" not in existing_cols:
            op.add_column(
                "whatsapp_messages",
                sa.Column("context_ref", sa.String(length=120), nullable=True),
            )

        for idx_name, cols in (
            ("ix_whatsapp_messages_sender_jid", ["sender_jid"]),
            ("ix_whatsapp_messages_context_ref", ["context_ref"]),
        ):
            if idx_name not in existing_indexes:
                op.create_index(op.f(idx_name), "whatsapp_messages", cols, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector else {"whatsapp_messages"}

    if "whatsapp_messages" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("whatsapp_messages")}
            if inspector
            else {"sender_jid", "sender_name", "context_ref"}
        )
        existing_indexes = (
            {idx["name"] for idx in inspector.get_indexes("whatsapp_messages")}
            if inspector
            else {"ix_whatsapp_messages_sender_jid", "ix_whatsapp_messages_context_ref"}
        )

        for idx_name in (
            "ix_whatsapp_messages_context_ref",
            "ix_whatsapp_messages_sender_jid",
        ):
            if idx_name in existing_indexes:
                op.drop_index(op.f(idx_name), table_name="whatsapp_messages")

        for col_name in ("context_ref", "sender_name", "sender_jid"):
            if col_name in existing_cols:
                op.drop_column("whatsapp_messages", col_name)
