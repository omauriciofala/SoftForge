"""Migração Alembic 0107 — Eventos de diff de sincronização e histórico em Vitrines Externas do Carroz.

Revision ID: 0107_add_carroz_external_sync_events
Revises: 0106_add_carroz_external_source_feed_url
Create Date: 2026-12-20 17:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0107_add_carroz_external_sync_events"
down_revision: str | Sequence[str] | None = "0106_add_carroz_external_source_feed_url"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS_TABLE = "carroz_external_sync_events"
_SOURCES_TABLE = "carroz_external_sources"

_EVENT_INDEXES: tuple[tuple[str, list[str]], ...] = (
    ("ix_carroz_external_sync_events_id", ["id"]),
    ("ix_carroz_external_sync_events_workspace_id", ["workspace_id"]),
    ("ix_carroz_external_sync_events_store_id", ["store_id"]),
    ("ix_carroz_external_sync_events_external_source_id", ["external_source_id"]),
    ("ix_carroz_external_sync_events_vehicle_id", ["vehicle_id"]),
    ("ix_carroz_external_sync_events_sync_run_id", ["sync_run_id"]),
    ("ix_carroz_external_sync_events_event_type", ["event_type"]),
    ("ix_carroz_external_sync_events_detected_at", ["detected_at"]),
)


def _get_inspector() -> tuple[sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return inspector, existing_tables


def upgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or _SOURCES_TABLE in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns(_SOURCES_TABLE)}
            if inspector is not None
            else set()
        )
        if "previous_synced_at" not in existing_cols:
            op.add_column(
                _SOURCES_TABLE,
                sa.Column("previous_synced_at", sa.DateTime(timezone=True), nullable=True),
            )
        if "last_sync_run_id" not in existing_cols:
            op.add_column(
                _SOURCES_TABLE,
                sa.Column("last_sync_run_id", sa.Uuid(as_uuid=True), nullable=True),
            )

    if inspector is None or _EVENTS_TABLE not in existing_tables:
        op.create_table(
            _EVENTS_TABLE,
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("external_source_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("vehicle_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("sync_run_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("event_type", sa.String(length=24), nullable=False),
            sa.Column("previous_price_cents", sa.Integer(), nullable=True),
            sa.Column("new_price_cents", sa.Integer(), nullable=True),
            sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["store_id"], ["carroz_stores.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(
                ["external_source_id"],
                ["carroz_external_sources.id"],
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(["vehicle_id"], ["carroz_vehicles.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )

    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes(_EVENTS_TABLE)}
        if inspector is not None and _EVENTS_TABLE in set(inspector.get_table_names())
        else set()
    )
    for idx_name, cols in _EVENT_INDEXES:
        if idx_name not in existing_indexes:
            op.create_index(idx_name, _EVENTS_TABLE, cols, unique=False)


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if inspector is None or _EVENTS_TABLE in existing_tables:
        existing_indexes = (
            {idx["name"] for idx in inspector.get_indexes(_EVENTS_TABLE)}
            if inspector is not None
            else {name for name, _ in _EVENT_INDEXES}
        )
        for idx_name, _ in _EVENT_INDEXES:
            if idx_name in existing_indexes:
                op.drop_index(idx_name, table_name=_EVENTS_TABLE)
        op.drop_table(_EVENTS_TABLE)

    if inspector is None or _SOURCES_TABLE in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns(_SOURCES_TABLE)}
            if inspector is not None
            else {"previous_synced_at", "last_sync_run_id"}
        )
        if "last_sync_run_id" in existing_cols:
            op.drop_column(_SOURCES_TABLE, "last_sync_run_id")
        if "previous_synced_at" in existing_cols:
            op.drop_column(_SOURCES_TABLE, "previous_synced_at")
