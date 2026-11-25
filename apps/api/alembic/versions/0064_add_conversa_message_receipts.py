"""Adicionar timestamps de entrega/leitura/reproducao (1:1) e status/receipts_json (grupos) no App Conversa.

Revision ID: 0064_add_conversa_message_receipts
Revises: 0063_add_whatsapp_message_sender_and_context_ref
Create Date: 2026-11-24 22:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0064_add_conversa_message_receipts"
down_revision: str | Sequence[str] | None = "0063_add_whatsapp_message_sender_and_context_ref"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"conversa_thread_messages", "conversa_whatsapp_group_messages"}
    )

    if "conversa_thread_messages" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("conversa_thread_messages")}
            if inspector is not None
            else set()
        )
        for col_name in ("delivered_at", "read_at", "played_at"):
            if col_name not in existing_cols:
                op.add_column(
                    "conversa_thread_messages",
                    sa.Column(col_name, sa.DateTime(timezone=True), nullable=True),
                )

    if "conversa_whatsapp_group_messages" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("conversa_whatsapp_group_messages")}
            if inspector is not None
            else set()
        )
        if "status" not in existing_cols:
            op.add_column(
                "conversa_whatsapp_group_messages",
                sa.Column(
                    "status",
                    sa.String(length=30),
                    nullable=False,
                    server_default="sent",
                ),
            )
        for col_name in ("delivered_at", "read_at", "played_at"):
            if col_name not in existing_cols:
                op.add_column(
                    "conversa_whatsapp_group_messages",
                    sa.Column(col_name, sa.DateTime(timezone=True), nullable=True),
                )
        if "receipts_json" not in existing_cols:
            op.add_column(
                "conversa_whatsapp_group_messages",
                sa.Column(
                    "receipts_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'{}'"),
                ),
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"conversa_thread_messages", "conversa_whatsapp_group_messages"}
    )

    if "conversa_whatsapp_group_messages" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("conversa_whatsapp_group_messages")}
            if inspector is not None
            else {"receipts_json", "played_at", "read_at", "delivered_at", "status"}
        )
        for col_name in ("receipts_json", "played_at", "read_at", "delivered_at", "status"):
            if col_name in existing_cols:
                op.drop_column("conversa_whatsapp_group_messages", col_name)

    if "conversa_thread_messages" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("conversa_thread_messages")}
            if inspector is not None
            else {"played_at", "read_at", "delivered_at"}
        )
        for col_name in ("played_at", "read_at", "delivered_at"):
            if col_name in existing_cols:
                op.drop_column("conversa_thread_messages", col_name)
