"""Migração Alembic 0100 — Onda 1: POPs (Tickets), LPU (Suprimentos) e Equipes/Técnicos/Ponto/Faturas (Pessoas).

Revision ID: 0100_add_wave1_pops_lpu_workers
Revises: 0099_add_storage_cloud_tiering
Create Date: 2026-12-16 13:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0100_add_wave1_pops_lpu_workers"
down_revision: str | Sequence[str] | None = "0099_add_storage_cloud_tiering"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _get_inspector() -> tuple[bool, sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return is_online, inspector, existing_tables


def _add_columns_and_indexes_idempotent(
    table_name: str,
    inspector: sa.Inspector | None,
    existing_tables: set[str],
    columns: list[tuple[str, sa.Column]],
    indexes: list[tuple[str, list[str]]],
) -> None:
    if table_name not in existing_tables and inspector is not None:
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


def upgrade() -> None:
    _is_online, inspector, existing_tables = _get_inspector()

    # =========================================================================
    # 1. Tickets / POPs
    # =========================================================================
    if "tickets_pops" not in existing_tables:
        op.create_table(
            "tickets_pops",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "depot_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("city", sa.String(length=120), nullable=True),
            sa.Column("state", sa.String(length=10), nullable=True),
            sa.Column("region_id", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_tickets_pops_workspace_id", "tickets_pops", ["workspace_id"])
        op.create_index(
            "ix_tickets_pops_ws_legacy_id",
            "tickets_pops",
            ["workspace_id", "legacy_id"],
        )

    if "tickets_pop_equipment_types" not in existing_tables:
        op.create_table(
            "tickets_pop_equipment_types",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_tickets_pop_equipment_types_workspace_id",
            "tickets_pop_equipment_types",
            ["workspace_id"],
        )
        op.create_index(
            "ix_tickets_pop_equipment_types_ws_legacy_id",
            "tickets_pop_equipment_types",
            ["workspace_id", "legacy_id"],
        )

    if "tickets_pop_points" not in existing_tables:
        op.create_table(
            "tickets_pop_points",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "pop_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("tickets_pops.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "requester_person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "owner_person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "contact_person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("code", sa.Integer(), nullable=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("description", sa.String(length=250), nullable=True),
            sa.Column("gps_lat", sa.String(length=32), nullable=True),
            sa.Column("gps_lng", sa.String(length=32), nullable=True),
            sa.Column("room", sa.String(length=40), nullable=True),
            sa.Column("floor", sa.String(length=80), nullable=True),
            sa.Column("address_number", sa.String(length=20), nullable=True),
            sa.Column("address_street", sa.String(length=150), nullable=True),
            sa.Column("district", sa.String(length=100), nullable=True),
            sa.Column("zip_code", sa.String(length=16), nullable=True),
            sa.Column("city", sa.String(length=80), nullable=True),
            sa.Column("state", sa.String(length=10), nullable=True),
            sa.Column("ibge_code", sa.String(length=20), nullable=True),
            sa.Column("owner_name", sa.String(length=100), nullable=True),
            sa.Column("backbone", sa.String(length=60), nullable=True),
            sa.Column("local_type", sa.String(length=60), nullable=True),
            sa.Column("rack_responsible", sa.String(length=60), nullable=True),
            sa.Column("keys_info", sa.String(length=60), nullable=True),
            sa.Column("has_dwdm", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("dwdm_tech", sa.String(length=60), nullable=True),
            sa.Column("is_monitored", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("rectifier_brand", sa.String(length=60), nullable=True),
            sa.Column("rectifier_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("rectifier_capacity", sa.String(length=32), nullable=True),
            sa.Column("battery_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("battery_capacity", sa.String(length=32), nullable=True),
            sa.Column("air_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("air_btus", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("contact_name", sa.String(length=80), nullable=True),
            sa.Column("contact_phone", sa.String(length=32), nullable=True),
            sa.Column("has_raman", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_combined", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_tickets_pop_points_workspace_id", "tickets_pop_points", ["workspace_id"])
        op.create_index("ix_tickets_pop_points_pop_id", "tickets_pop_points", ["pop_id"])
        op.create_index(
            "ix_tickets_pop_points_ws_legacy_id",
            "tickets_pop_points",
            ["workspace_id", "legacy_id"],
        )

    if "tickets_pop_equipments" not in existing_tables:
        op.create_table(
            "tickets_pop_equipments",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "pop_point_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("tickets_pop_points.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "equipment_type_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("tickets_pop_equipment_types.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("host_name", sa.String(length=255), nullable=False),
            sa.Column("tech_id", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_tickets_pop_equipments_workspace_id",
            "tickets_pop_equipments",
            ["workspace_id"],
        )
        op.create_index(
            "ix_tickets_pop_equipments_pop_point_id",
            "tickets_pop_equipments",
            ["pop_point_id"],
        )
        op.create_index(
            "ix_tickets_pop_equipments_ws_legacy_id",
            "tickets_pop_equipments",
            ["workspace_id", "legacy_id"],
        )

    # =========================================================================
    # 2. Suprimentos / LPU (suprimentos_services)
    # =========================================================================
    _add_columns_and_indexes_idempotent(
        "suprimentos_services",
        inspector,
        existing_tables,
        columns=[
            ("detail", sa.Column("detail", sa.Text(), nullable=True)),
            ("unit_label", sa.Column("unit_label", sa.String(length=20), nullable=True)),
            ("lpu_type_id", sa.Column("lpu_type_id", sa.Integer(), nullable=False, server_default="1")),
            (
                "target_percent",
                sa.Column("target_percent", sa.Float(), nullable=False, server_default="50.0"),
            ),
            ("worker_price", sa.Column("worker_price", sa.Float(), nullable=True)),
            (
                "requester_person_id",
                sa.Column(
                    "requester_person_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            ),
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_suprimentos_services_requester_person_id", ["requester_person_id"]),
            ("ix_suprimentos_services_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    # =========================================================================
    # 3. Pessoas / Legacy IDs, Equipes, Técnicos, Ponto e Faturas
    # =========================================================================
    _add_columns_and_indexes_idempotent(
        "pessoas_persons",
        inspector,
        existing_tables,
        columns=[
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_pessoas_persons_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    _add_columns_and_indexes_idempotent(
        "pessoas_groups",
        inspector,
        existing_tables,
        columns=[
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_pessoas_groups_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    if "pessoas_teams" not in existing_tables:
        op.create_table(
            "pessoas_teams",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("code", sa.Integer(), nullable=True),
            sa.Column("name", sa.String(length=140), nullable=False),
            sa.Column("phone_whatsapp", sa.String(length=40), nullable=True),
            sa.Column("phone_telegram", sa.String(length=40), nullable=True),
            sa.Column("cnl", sa.String(length=10), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_pessoas_teams_workspace_id", "pessoas_teams", ["workspace_id"])
        op.create_index(
            "ix_pessoas_teams_ws_legacy_id",
            "pessoas_teams",
            ["workspace_id", "legacy_id"],
        )

    if "pessoas_workers" not in existing_tables:
        op.create_table(
            "pessoas_workers",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "team_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_teams.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "requester_exclusive_person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("code", sa.Integer(), nullable=True),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("cpf", sa.String(length=20), nullable=True),
            sa.Column("rg", sa.String(length=50), nullable=True),
            sa.Column("mother_name", sa.String(length=100), nullable=True),
            sa.Column("cnpj", sa.String(length=24), nullable=True),
            sa.Column("company_name", sa.String(length=120), nullable=True),
            sa.Column("phone", sa.String(length=30), nullable=True),
            sa.Column("phone_group", sa.String(length=40), nullable=True),
            sa.Column("email", sa.String(length=120), nullable=True),
            sa.Column("pix", sa.String(length=120), nullable=True),
            sa.Column("city", sa.String(length=80), nullable=True),
            sa.Column("contract_type", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("has_ot", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("odometer_start", sa.Integer(), nullable=True),
            sa.Column(
                "balance_start_amount",
                sa.Float(),
                nullable=False,
                server_default="0.0",
            ),
            sa.Column("balance_km_start_amount", sa.Float(), nullable=True),
            sa.Column("attendance_status", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("attendance_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("day_off_status", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("day_off_return_date", sa.Date(), nullable=True),
            sa.Column(
                "inter_journey_status",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_pessoas_workers_workspace_id", "pessoas_workers", ["workspace_id"])
        op.create_index("ix_pessoas_workers_person_id", "pessoas_workers", ["person_id"])
        op.create_index("ix_pessoas_workers_team_id", "pessoas_workers", ["team_id"])
        op.create_index(
            "ix_pessoas_workers_ws_legacy_id",
            "pessoas_workers",
            ["workspace_id", "legacy_id"],
        )

    if "pessoas_worker_attendances" not in existing_tables:
        op.create_table(
            "pessoas_worker_attendances",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "worker_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_workers.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("external_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_pessoas_worker_attendances_workspace_id",
            "pessoas_worker_attendances",
            ["workspace_id"],
        )
        op.create_index(
            "ix_pessoas_worker_attendances_worker_id",
            "pessoas_worker_attendances",
            ["worker_id"],
        )
        op.create_index(
            "ix_pessoas_worker_attendances_ws_checked_at",
            "pessoas_worker_attendances",
            ["workspace_id", "checked_at"],
        )

    if "pessoas_worker_invoice_types" not in existing_tables:
        op.create_table(
            "pessoas_worker_invoice_types",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("operation_type", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_pessoas_worker_invoice_types_workspace_id",
            "pessoas_worker_invoice_types",
            ["workspace_id"],
        )
        op.create_index(
            "ix_pessoas_worker_invoice_types_ws_legacy_id",
            "pessoas_worker_invoice_types",
            ["workspace_id", "legacy_id"],
        )

    if "pessoas_worker_invoices" not in existing_tables:
        op.create_table(
            "pessoas_worker_invoices",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "worker_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_workers.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "invoice_type_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_worker_invoice_types.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("operation_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("description", sa.String(length=300), nullable=True),
            sa.Column("amount", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("amount_km", sa.Float(), nullable=True),
            sa.Column("transaction_date", sa.Date(), nullable=False),
            sa.Column("reference_code", sa.String(length=80), nullable=True),
            sa.Column("paid_status", sa.Integer(), nullable=False, server_default="-1"),
            sa.Column("approval_status", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("approval_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("approval_note", sa.String(length=300), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_pessoas_worker_invoices_workspace_id",
            "pessoas_worker_invoices",
            ["workspace_id"],
        )
        op.create_index(
            "ix_pessoas_worker_invoices_worker_id",
            "pessoas_worker_invoices",
            ["worker_id"],
        )
        op.create_index(
            "ix_pessoas_worker_invoices_ws_status",
            "pessoas_worker_invoices",
            ["workspace_id", "approval_status", "paid_status"],
        )
        op.create_index(
            "ix_pessoas_worker_invoices_ws_legacy_id",
            "pessoas_worker_invoices",
            ["workspace_id", "legacy_id"],
        )


def downgrade() -> None:
    _is_online, inspector, existing_tables = _get_inspector()

    for table_name in (
        "pessoas_worker_invoices",
        "pessoas_worker_invoice_types",
        "pessoas_worker_attendances",
        "pessoas_workers",
        "pessoas_teams",
        "tickets_pop_equipments",
        "tickets_pop_points",
        "tickets_pop_equipment_types",
        "tickets_pops",
    ):
        if table_name in existing_tables or inspector is None:
            op.drop_table(table_name)

    if "pessoas_groups" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("pessoas_groups")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("pessoas_groups")}
            if inspector is not None
            else set()
        )
        if "ix_pessoas_groups_ws_legacy_id" in existing_indexes or inspector is None:
            op.drop_index("ix_pessoas_groups_ws_legacy_id", table_name="pessoas_groups")
        for col_name in ("legacy_uuid", "legacy_id"):
            if col_name in existing_cols or inspector is None:
                op.drop_column("pessoas_groups", col_name)

    if "pessoas_persons" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("pessoas_persons")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("pessoas_persons")}
            if inspector is not None
            else set()
        )
        if "ix_pessoas_persons_ws_legacy_id" in existing_indexes or inspector is None:
            op.drop_index("ix_pessoas_persons_ws_legacy_id", table_name="pessoas_persons")
        for col_name in ("legacy_uuid", "legacy_id"):
            if col_name in existing_cols or inspector is None:
                op.drop_column("pessoas_persons", col_name)

    if "suprimentos_services" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("suprimentos_services")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("suprimentos_services")}
            if inspector is not None
            else set()
        )
        for idx_name in (
            "ix_suprimentos_services_ws_legacy_id",
            "ix_suprimentos_services_requester_person_id",
        ):
            if idx_name in existing_indexes or inspector is None:
                op.drop_index(idx_name, table_name="suprimentos_services")
        for col_name in (
            "legacy_uuid",
            "legacy_id",
            "requester_person_id",
            "worker_price",
            "target_percent",
            "lpu_type_id",
            "unit_label",
            "detail",
        ):
            if col_name in existing_cols or inspector is None:
                op.drop_column("suprimentos_services", col_name)
