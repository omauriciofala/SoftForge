"""Migração Alembic 0119 — Índices de created_at nas tabelas de log técnico (retenção ZQW-9ZT).

Revision ID: 0119_index_created_at_log_tables
Revises: 0118_create_rdo_slice_tables
Create Date: 2026-12-24 17:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0119_index_created_at_log_tables"
down_revision: str | Sequence[str] | None = "0118_create_rdo_slice_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = (
    ("ix_system_incidents_created_at", "system_incidents"),
    ("ix_whatsapp_webhook_deliveries_created_at", "whatsapp_webhook_deliveries"),
)


def upgrade() -> None:
    for name, table in _INDEXES:
        op.create_index(name, table, ["created_at"], unique=False, if_not_exists=True)


def downgrade() -> None:
    for name, table in _INDEXES:
        op.drop_index(name, table_name=table, if_exists=True)
