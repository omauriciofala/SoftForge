"""Migração Alembic 0109 — Política de chamadas de voz no ConversaAgentConfig.

Revision ID: 0109_add_conversa_agent_voice_call_policy
Revises: 0108_add_conversa_voice_calls
Create Date: 2026-12-20 17:50:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0109_add_conversa_agent_voice_call_policy"
down_revision: str | Sequence[str] | None = "0108_add_conversa_voice_calls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "conversa_agent_configs"
_DEFAULT_PROMPT = (
    "Posso pedir para um especialista da nossa equipe te ligar por voz agora no WhatsApp?"
)


def _existing_columns(table_name: str) -> set[str] | None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    if not is_online:
        return None
    inspector = sa.inspect(bind)
    if table_name not in inspector.get_table_names():
        return set()
    return {str(col.get("name")) for col in inspector.get_columns(table_name) if col.get("name")}


def upgrade() -> None:
    cols = _existing_columns(_TABLE)
    if cols is not None and not cols:
        return

    new_cols: tuple[sa.Column[object], ...] = (
        sa.Column(
            "voice_call_tool_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "voice_call_require_customer_reply",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "voice_call_offer_ttl_minutes",
            sa.Integer(),
            server_default="15",
            nullable=False,
        ),
        sa.Column(
            "voice_call_offer_prompt",
            sa.Text(),
            server_default=_DEFAULT_PROMPT,
            nullable=False,
        ),
        sa.Column(
            "voice_call_trigger_keywords",
            sa.JSON(),
            server_default="[]",
            nullable=False,
        ),
    )

    for col in new_cols:
        if cols is None or col.name not in cols:
            op.add_column(_TABLE, col)


def downgrade() -> None:
    cols = _existing_columns(_TABLE)
    for name in (
        "voice_call_trigger_keywords",
        "voice_call_offer_prompt",
        "voice_call_offer_ttl_minutes",
        "voice_call_require_customer_reply",
        "voice_call_tool_enabled",
    ):
        if cols is None or name in cols:
            op.drop_column(_TABLE, name)
