"""Migração Alembic 0113 — Onda 2: Campos legados em Suprimentos e Follow-ups de RFO.

Revision ID: 0113_add_wave2_suprimentos_legacy_and_rfo_followups
Revises: 0112_add_carroz_vehicle_external_seller_contact
Create Date: 2026-12-22 17:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0113_add_wave2_suprimentos_legacy_and_rfo_followups"
down_revision: str | Sequence[str] | None = "0112_add_carroz_vehicle_external_seller_contact"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _get_inspector() -> tuple[sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return inspector, existing_tables


def _add_columns_and_indexes_idempotent(
    table_name: str,
    inspector: sa.Inspector | None,
    existing_tables: set[str],
    columns: list[tuple[str, sa.Column]],
    indexes: list[tuple[str, list[str]]],
) -> None:
    if inspector is not None and table_name not in existing_tables:
        return
    existing_cols = (
        {c["name"] for c in inspector.get_columns(table_name)}
        if inspector is not None
        else set()
    )
    existing_indexes = (
        {i["name"] for i in inspector.get_indexes(table_name)}
        if inspector is not None
        else set()
    )
    for col_name, col_def in columns:
        if col_name not in existing_cols:
            op.add_column(table_name, col_def)
    for idx_name, cols in indexes:
        if idx_name not in existing_indexes:
            op.create_index(idx_name, table_name, cols)


def _drop_columns_and_indexes_idempotent(
    table_name: str,
    inspector: sa.Inspector | None,
    existing_tables: set[str],
    columns: list[str],
    indexes: list[str],
) -> None:
    if inspector is not None and table_name not in existing_tables:
        return
    existing_cols = (
        {c["name"] for c in inspector.get_columns(table_name)}
        if inspector is not None
        else set(columns)
    )
    existing_indexes = (
        {i["name"] for i in inspector.get_indexes(table_name)}
        if inspector is not None
        else set(indexes)
    )
    for idx_name in indexes:
        if idx_name in existing_indexes or inspector is None:
            op.drop_index(idx_name, table_name=table_name)
    for col_name in columns:
        if col_name in existing_cols or inspector is None:
            op.drop_column(table_name, col_name)


def upgrade() -> None:
    inspector, existing_tables = _get_inspector()

    _add_columns_and_indexes_idempotent(
        "suprimentos_depots",
        inspector,
        existing_tables,
        columns=[
            ("reference", sa.Column("reference", sa.String(length=160), nullable=True)),
            ("gps_lat", sa.Column("gps_lat", sa.String(length=32), nullable=True)),
            ("gps_lng", sa.Column("gps_lng", sa.String(length=32), nullable=True)),
            ("ibge_code", sa.Column("ibge_code", sa.String(length=20), nullable=True)),
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_depots_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    _add_columns_and_indexes_idempotent(
        "suprimentos_materials",
        inspector,
        existing_tables,
        columns=[
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_materials_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    _add_columns_and_indexes_idempotent(
        "suprimentos_operations",
        inspector,
        existing_tables,
        columns=[
            ("nf_number", sa.Column("nf_number", sa.String(length=40), nullable=True)),
            ("nf_date", sa.Column("nf_date", sa.Date(), nullable=True)),
            ("ptr_number", sa.Column("ptr_number", sa.String(length=40), nullable=True)),
            ("int_number", sa.Column("int_number", sa.String(length=50), nullable=True)),
            ("protocol_atrix", sa.Column("protocol_atrix", sa.String(length=40), nullable=True)),
            ("receipt_date", sa.Column("receipt_date", sa.Date(), nullable=True)),
            (
                "driver_person_id",
                sa.Column(
                    "driver_person_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            ),
            (
                "driver_description",
                sa.Column("driver_description", sa.String(length=120), nullable=True),
            ),
            (
                "receiver_person_id",
                sa.Column(
                    "receiver_person_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            ),
            (
                "receiver_description",
                sa.Column("receiver_description", sa.String(length=120), nullable=True),
            ),
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_operations_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    _add_columns_and_indexes_idempotent(
        "suprimentos_operation_items",
        inspector,
        existing_tables,
        columns=[
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_operation_items_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    _add_columns_and_indexes_idempotent(
        "suprimentos_serials",
        inspector,
        existing_tables,
        columns=[
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_serials_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    _add_columns_and_indexes_idempotent(
        "suprimentos_rfo_checks",
        inspector,
        existing_tables,
        columns=[
            ("docnum", sa.Column("docnum", sa.String(length=60), nullable=True)),
            (
                "discharged_at",
                sa.Column("discharged_at", sa.DateTime(timezone=True), nullable=True),
            ),
            ("legacy_ticket_id", sa.Column("legacy_ticket_id", sa.BigInteger(), nullable=True)),
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_rfo_checks_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    if "suprimentos_rfo_check_followups" not in existing_tables:
        op.create_table(
            "suprimentos_rfo_check_followups",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "rfo_check_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("suprimentos_rfo_checks.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("author_name", sa.String(length=120), nullable=True),
            sa.Column("followup_date", sa.DateTime(timezone=True), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_suprimentos_rfo_check_followups_workspace_id",
            "suprimentos_rfo_check_followups",
            ["workspace_id"],
        )
        op.create_index(
            "ix_suprimentos_rfo_check_followups_rfo_check_id",
            "suprimentos_rfo_check_followups",
            ["rfo_check_id"],
        )
        op.create_index(
            "ix_suprimentos_rfo_check_followups_ws_legacy_id",
            "suprimentos_rfo_check_followups",
            ["workspace_id", "legacy_id"],
        )


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if "suprimentos_rfo_check_followups" in existing_tables or inspector is None:
        op.drop_table("suprimentos_rfo_check_followups")

    _drop_columns_and_indexes_idempotent(
        "suprimentos_rfo_checks",
        inspector,
        existing_tables,
        columns=["legacy_id", "legacy_ticket_id", "discharged_at", "docnum"],
        indexes=["ix_suprimentos_rfo_checks_ws_legacy_id"],
    )

    _drop_columns_and_indexes_idempotent(
        "suprimentos_serials",
        inspector,
        existing_tables,
        columns=["legacy_uuid", "legacy_id"],
        indexes=["ix_suprimentos_serials_ws_legacy_id"],
    )

    _drop_columns_and_indexes_idempotent(
        "suprimentos_operation_items",
        inspector,
        existing_tables,
        columns=["legacy_id"],
        indexes=["ix_suprimentos_operation_items_ws_legacy_id"],
    )

    _drop_columns_and_indexes_idempotent(
        "suprimentos_operations",
        inspector,
        existing_tables,
        columns=[
            "legacy_uuid",
            "legacy_id",
            "receiver_description",
            "receiver_person_id",
            "driver_description",
            "driver_person_id",
            "receipt_date",
            "protocol_atrix",
            "int_number",
            "ptr_number",
            "nf_date",
            "nf_number",
        ],
        indexes=["ix_suprimentos_operations_ws_legacy_id"],
    )

    _drop_columns_and_indexes_idempotent(
        "suprimentos_materials",
        inspector,
        existing_tables,
        columns=["legacy_uuid", "legacy_id"],
        indexes=["ix_suprimentos_materials_ws_legacy_id"],
    )

    _drop_columns_and_indexes_idempotent(
        "suprimentos_depots",
        inspector,
        existing_tables,
        columns=["legacy_uuid", "legacy_id", "ibge_code", "gps_lng", "gps_lat", "reference"],
        indexes=["ix_suprimentos_depots_ws_legacy_id"],
    )
