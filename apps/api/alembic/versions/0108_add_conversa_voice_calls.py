"""Migração Alembic 0108 — Chamadas de voz WhatsApp 1:1 e ofertas do Agente IA (`conversa_calls`).

Revision ID: 0108_add_conversa_voice_calls
Revises: 0107_add_carroz_external_sync_events
Create Date: 2026-12-20 17:38:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0108_add_conversa_voice_calls"
down_revision: str | Sequence[str] | None = "0107_add_carroz_external_sync_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OFFERS_TABLE = "conversa_call_offers"
_CALLS_TABLE = "conversa_calls"


def _get_inspector() -> tuple[sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return inspector, existing_tables


def _existing_indexes(inspector: sa.Inspector | None, table_name: str) -> set[str]:
    if inspector is None:
        return set()
    return {str(idx.get("name")) for idx in inspector.get_indexes(table_name) if idx.get("name")}


def upgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if _OFFERS_TABLE not in existing_tables:
        op.create_table(
            _OFFERS_TABLE,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("thread_id", sa.Uuid(), nullable=False),
            sa.Column("contact_id", sa.Uuid(), nullable=False),
            sa.Column(
                "status",
                sa.String(length=32),
                server_default="pending_confirmation",
                nullable=False,
            ),
            sa.Column("reason", sa.String(length=500), nullable=False),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("message_to_customer", sa.Text(), nullable=True),
            sa.Column(
                "offered_by",
                sa.String(length=60),
                server_default="ai_agent",
                nullable=False,
            ),
            sa.Column("offered_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("confirmation_evidence", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["thread_id"], ["conversa_threads.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["contact_id"], ["conversa_contacts.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )

    offer_indexes = _existing_indexes(inspector, _OFFERS_TABLE) if _OFFERS_TABLE in existing_tables else set()
    for name, cols in (
        ("ix_conversa_call_offers_id", ["id"]),
        ("ix_conversa_call_offers_workspace_id", ["workspace_id"]),
        ("ix_conversa_call_offers_thread_id", ["thread_id"]),
        ("ix_conversa_call_offers_contact_id", ["contact_id"]),
        ("ix_conversa_call_offers_status", ["status"]),
        ("ix_conversa_call_offers_offered_at", ["offered_at"]),
        ("ix_conversa_call_offers_expires_at", ["expires_at"]),
        ("ix_conversa_call_offers_ws_status", ["workspace_id", "status"]),
    ):
        if name not in offer_indexes:
            op.create_index(name, _OFFERS_TABLE, cols, unique=False)

    if _CALLS_TABLE not in existing_tables:
        op.create_table(
            _CALLS_TABLE,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("instance_id", sa.Uuid(), nullable=True),
            sa.Column("thread_id", sa.Uuid(), nullable=True),
            sa.Column("contact_id", sa.Uuid(), nullable=True),
            sa.Column("operator_user_id", sa.Uuid(), nullable=True),
            sa.Column("ai_offer_id", sa.Uuid(), nullable=True),
            sa.Column("whatsapp_call_id", sa.String(length=140), nullable=True),
            sa.Column("direction", sa.String(length=24), nullable=False),
            sa.Column(
                "status",
                sa.String(length=32),
                server_default="ringing",
                nullable=False,
            ),
            sa.Column("peer_jid", sa.String(length=160), nullable=True),
            sa.Column("peer_phone", sa.String(length=40), nullable=True),
            sa.Column("peer_name", sa.String(length=160), nullable=True),
            sa.Column("ai_reason", sa.String(length=500), nullable=True),
            sa.Column("ai_summary", sa.Text(), nullable=True),
            sa.Column(
                "muted",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            ),
            sa.Column("end_reason", sa.String(length=60), nullable=True),
            sa.Column(
                "duration_seconds",
                sa.Integer(),
                server_default="0",
                nullable=False,
            ),
            sa.Column(
                "telemetry_json",
                sa.JSON(),
                server_default="{}",
                nullable=False,
            ),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("timeline_message_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["thread_id"], ["conversa_threads.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["contact_id"], ["conversa_contacts.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["operator_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["ai_offer_id"], ["conversa_call_offers.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )

    call_indexes = _existing_indexes(inspector, _CALLS_TABLE) if _CALLS_TABLE in existing_tables else set()
    for name, cols in (
        ("ix_conversa_calls_id", ["id"]),
        ("ix_conversa_calls_workspace_id", ["workspace_id"]),
        ("ix_conversa_calls_instance_id", ["instance_id"]),
        ("ix_conversa_calls_thread_id", ["thread_id"]),
        ("ix_conversa_calls_contact_id", ["contact_id"]),
        ("ix_conversa_calls_operator_user_id", ["operator_user_id"]),
        ("ix_conversa_calls_ai_offer_id", ["ai_offer_id"]),
        ("ix_conversa_calls_whatsapp_call_id", ["whatsapp_call_id"]),
        ("ix_conversa_calls_direction", ["direction"]),
        ("ix_conversa_calls_status", ["status"]),
        ("ix_conversa_calls_peer_phone", ["peer_phone"]),
        ("ix_conversa_calls_started_at", ["started_at"]),
        ("ix_conversa_calls_ws_status", ["workspace_id", "status"]),
        ("ix_conversa_calls_ws_wa_call", ["workspace_id", "whatsapp_call_id"]),
    ):
        if name not in call_indexes:
            op.create_index(name, _CALLS_TABLE, cols, unique=False)


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if _CALLS_TABLE in existing_tables or inspector is None:
        call_indexes = _existing_indexes(inspector, _CALLS_TABLE) if inspector is not None else set()
        for name in (
            "ix_conversa_calls_ws_wa_call",
            "ix_conversa_calls_ws_status",
            "ix_conversa_calls_started_at",
            "ix_conversa_calls_peer_phone",
            "ix_conversa_calls_status",
            "ix_conversa_calls_direction",
            "ix_conversa_calls_whatsapp_call_id",
            "ix_conversa_calls_ai_offer_id",
            "ix_conversa_calls_operator_user_id",
            "ix_conversa_calls_contact_id",
            "ix_conversa_calls_thread_id",
            "ix_conversa_calls_instance_id",
            "ix_conversa_calls_workspace_id",
            "ix_conversa_calls_id",
        ):
            if inspector is None or name in call_indexes:
                op.drop_index(name, table_name=_CALLS_TABLE)
        op.drop_table(_CALLS_TABLE)

    if _OFFERS_TABLE in existing_tables or inspector is None:
        offer_indexes = _existing_indexes(inspector, _OFFERS_TABLE) if inspector is not None else set()
        for name in (
            "ix_conversa_call_offers_ws_status",
            "ix_conversa_call_offers_expires_at",
            "ix_conversa_call_offers_offered_at",
            "ix_conversa_call_offers_status",
            "ix_conversa_call_offers_contact_id",
            "ix_conversa_call_offers_thread_id",
            "ix_conversa_call_offers_workspace_id",
            "ix_conversa_call_offers_id",
        ):
            if inspector is None or name in offer_indexes:
                op.drop_index(name, table_name=_OFFERS_TABLE)
        op.drop_table(_OFFERS_TABLE)
