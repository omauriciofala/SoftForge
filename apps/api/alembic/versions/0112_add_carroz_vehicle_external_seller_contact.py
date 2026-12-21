"""Migração Alembic 0112 — Contato capturado do anunciante externo no Carroz.

Revision ID: 0112_add_carroz_vehicle_external_seller_contact
Revises: 0111_add_carroz_olx_source_and_seller_fields
Create Date: 2026-12-21 15:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0112_add_carroz_vehicle_external_seller_contact"
down_revision: str | Sequence[str] | None = "0111_add_carroz_olx_source_and_seller_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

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

    if inspector is None or _VEHICLE_TABLE in existing_tables:
        veh_cols = (
            {c["name"] for c in inspector.get_columns(_VEHICLE_TABLE)}
            if inspector is not None
            else set()
        )
        if "external_seller_contact" not in veh_cols:
            op.add_column(
                _VEHICLE_TABLE,
                sa.Column("external_seller_contact", sa.String(length=80), nullable=True),
            )


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or _VEHICLE_TABLE in existing_tables:
        veh_cols = (
            {c["name"] for c in inspector.get_columns(_VEHICLE_TABLE)}
            if inspector is not None
            else {"external_seller_contact"}
        )
        if "external_seller_contact" in veh_cols:
            op.drop_column(_VEHICLE_TABLE, "external_seller_contact")
