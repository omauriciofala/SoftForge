"""Migração Alembic 0111 — Campos OLX regional e metadados de anunciante no Carroz.

Revision ID: 0111_add_carroz_olx_source_and_seller_fields
Revises: 0110_create_legendarios_slice_tables
Create Date: 2026-12-20 20:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0111_add_carroz_olx_source_and_seller_fields"
down_revision: str | Sequence[str] | None = "0110_create_legendarios_slice_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SOURCE_TABLE = "carroz_external_sources"
_VEHICLE_TABLE = "carroz_vehicles"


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

    if inspector is None or _SOURCE_TABLE in existing_tables:
        src_cols = (
            {c["name"] for c in inspector.get_columns(_SOURCE_TABLE)}
            if inspector is not None
            else set()
        )
        if "olx_seller_filter" not in src_cols:
            op.add_column(
                _SOURCE_TABLE,
                sa.Column("olx_seller_filter", sa.String(length=20), nullable=True),
            )

    if inspector is None or _VEHICLE_TABLE in existing_tables:
        veh_cols = (
            {c["name"] for c in inspector.get_columns(_VEHICLE_TABLE)}
            if inspector is not None
            else set()
        )
        if "external_seller_name" not in veh_cols:
            op.add_column(
                _VEHICLE_TABLE,
                sa.Column("external_seller_name", sa.String(length=160), nullable=True),
            )
        if "external_seller_type" not in veh_cols:
            op.add_column(
                _VEHICLE_TABLE,
                sa.Column("external_seller_type", sa.String(length=20), nullable=True),
            )
        if "external_location" not in veh_cols:
            op.add_column(
                _VEHICLE_TABLE,
                sa.Column("external_location", sa.String(length=160), nullable=True),
            )


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or _VEHICLE_TABLE in existing_tables:
        veh_cols = (
            {c["name"] for c in inspector.get_columns(_VEHICLE_TABLE)}
            if inspector is not None
            else {"external_location", "external_seller_type", "external_seller_name"}
        )
        for col in ("external_location", "external_seller_type", "external_seller_name"):
            if col in veh_cols:
                op.drop_column(_VEHICLE_TABLE, col)

    if inspector is None or _SOURCE_TABLE in existing_tables:
        src_cols = (
            {c["name"] for c in inspector.get_columns(_SOURCE_TABLE)}
            if inspector is not None
            else {"olx_seller_filter"}
        )
        if "olx_seller_filter" in src_cols:
            op.drop_column(_SOURCE_TABLE, "olx_seller_filter")
