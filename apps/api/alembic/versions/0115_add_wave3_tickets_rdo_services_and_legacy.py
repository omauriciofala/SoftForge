"""Migração Alembic 0115 — Onda 3: RDO completo, Serviços Aplicados, Classificação de Evidências, Timeline multi-entidade e Legado em Tickets.

Revision ID: 0115_add_wave3_tickets_rdo_services_and_legacy
Revises: 0114_add_legendarios_bases_and_group_model
Create Date: 2026-12-22 22:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0115_add_wave3_tickets_rdo_services_and_legacy"
down_revision: str | Sequence[str] | None = "0114_add_legendarios_bases_and_group_model"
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

    # 1. Campos de RDO / POP Points / GPS / Access Code / Legado em tickets_items
    _add_columns_and_indexes_idempotent(
        "tickets_items",
        inspector,
        existing_tables,
        columns=[
            ("access_code", sa.Column("access_code", sa.String(length=32), nullable=True)),
            (
                "pop_a_point_id",
                sa.Column(
                    "pop_a_point_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("tickets_pop_points.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            ),
            (
                "pop_b_point_id",
                sa.Column(
                    "pop_b_point_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("tickets_pop_points.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            ),
            ("gps_lat", sa.Column("gps_lat", sa.String(length=35), nullable=True)),
            ("gps_lng", sa.Column("gps_lng", sa.String(length=35), nullable=True)),
            ("rfo_reason", sa.Column("rfo_reason", sa.Text(), nullable=True)),
            ("rfo_cause", sa.Column("rfo_cause", sa.Text(), nullable=True)),
            ("rfo_tasks", sa.Column("rfo_tasks", sa.Text(), nullable=True)),
            ("rfo_date_start", sa.Column("rfo_date_start", sa.DateTime(timezone=True), nullable=True)),
            ("rfo_date_end", sa.Column("rfo_date_end", sa.DateTime(timezone=True), nullable=True)),
            (
                "rfo_date_validated",
                sa.Column("rfo_date_validated", sa.DateTime(timezone=True), nullable=True),
            ),
            ("closing_description", sa.Column("closing_description", sa.Text(), nullable=True)),
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_tickets_items_ws_access_code", ["workspace_id", "access_code"]),
            ("ix_tickets_items_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    # 2. Tabela tickets_evidence_classifications (criada antes da FK em tickets_timeline_events)
    if inspector is None or "tickets_evidence_classifications" not in existing_tables:
        op.create_table(
            "tickets_evidence_classifications",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=100), nullable=False),
            sa.Column("color", sa.String(length=24), nullable=False, server_default="#06064D"),
            sa.Column("icon", sa.String(length=50), nullable=True),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_tickets_evidence_classifications_workspace_id",
            "tickets_evidence_classifications",
            ["workspace_id"],
        )
        op.create_index(
            "ix_tickets_evidence_classifications_ws_legacy_id",
            "tickets_evidence_classifications",
            ["workspace_id", "legacy_id"],
        )

    # 3. Evolução multi-entidade e visibilidade interna em tickets_timeline_events
    if inspector is None or "tickets_timeline_events" in existing_tables:
        should_alter_ticket_id = inspector is None
        if inspector is not None:
            for col in inspector.get_columns("tickets_timeline_events"):
                if col["name"] == "ticket_id" and not col.get("nullable", True):
                    should_alter_ticket_id = True
                    break
        if should_alter_ticket_id:
            op.alter_column(
                "tickets_timeline_events",
                "ticket_id",
                existing_type=sa.Uuid(),
                nullable=True,
            )

        _add_columns_and_indexes_idempotent(
            "tickets_timeline_events",
            inspector,
            existing_tables,
            columns=[
                (
                    "field_occur_id",
                    sa.Column(
                        "field_occur_id",
                        sa.Uuid(as_uuid=True),
                        sa.ForeignKey("tickets_field_occurs.id", ondelete="CASCADE"),
                        nullable=True,
                    ),
                ),
                (
                    "task_id",
                    sa.Column(
                        "task_id",
                        sa.Uuid(as_uuid=True),
                        sa.ForeignKey("tickets_backoffice_tasks.id", ondelete="CASCADE"),
                        nullable=True,
                    ),
                ),
                (
                    "is_internal",
                    sa.Column("is_internal", sa.Boolean(), nullable=False, server_default=sa.false()),
                ),
                (
                    "evidence_classification_id",
                    sa.Column(
                        "evidence_classification_id",
                        sa.Uuid(as_uuid=True),
                        sa.ForeignKey("tickets_evidence_classifications.id", ondelete="SET NULL"),
                        nullable=True,
                    ),
                ),
                ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
                ("legacy_source", sa.Column("legacy_source", sa.String(length=24), nullable=True)),
            ],
            indexes=[
                ("ix_tickets_timeline_events_field_occur_id", ["field_occur_id"]),
                ("ix_tickets_timeline_events_task_id", ["task_id"]),
                (
                    "ix_tickets_timeline_events_ws_legacy",
                    ["workspace_id", "legacy_source", "legacy_id"],
                ),
            ],
        )

    # 4. Campos em tickets_field_occurs
    _add_columns_and_indexes_idempotent(
        "tickets_field_occurs",
        inspector,
        existing_tables,
        columns=[
            ("access_code", sa.Column("access_code", sa.String(length=32), nullable=True)),
            (
                "worker_allocations",
                sa.Column("worker_allocations", sa.JSON(), nullable=False, server_default="[]"),
            ),
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_tickets_field_occurs_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    # 5. Campos legados em tickets_backoffice_tasks
    _add_columns_and_indexes_idempotent(
        "tickets_backoffice_tasks",
        inspector,
        existing_tables,
        columns=[
            ("legacy_id", sa.Column("legacy_id", sa.BigInteger(), nullable=True)),
            ("legacy_uuid", sa.Column("legacy_uuid", sa.String(length=36), nullable=True)),
        ],
        indexes=[
            ("ix_tickets_backoffice_tasks_ws_legacy_id", ["workspace_id", "legacy_id"]),
        ],
    )

    # 6. Tabela tickets_applied_services
    if inspector is None or "tickets_applied_services" not in existing_tables:
        op.create_table(
            "tickets_applied_services",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "ticket_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("tickets_items.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "service_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("suprimentos_services.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "worker_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_workers.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("service_code", sa.String(length=60), nullable=True),
            sa.Column("service_description", sa.String(length=300), nullable=False),
            sa.Column("quantity", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("company_price", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("worker_price", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("is_cable_launch", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("add_worker", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_tickets_applied_services_workspace_id",
            "tickets_applied_services",
            ["workspace_id"],
        )
        op.create_index(
            "ix_tickets_applied_services_ticket_id",
            "tickets_applied_services",
            ["ticket_id"],
        )
        op.create_index(
            "ix_tickets_applied_services_ws_legacy_id",
            "tickets_applied_services",
            ["workspace_id", "legacy_id"],
        )


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or "tickets_applied_services" in existing_tables:
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("tickets_applied_services")}
            if inspector is not None
            else {
                "ix_tickets_applied_services_ws_legacy_id",
                "ix_tickets_applied_services_ticket_id",
                "ix_tickets_applied_services_workspace_id",
            }
        )
        for idx_name in (
            "ix_tickets_applied_services_ws_legacy_id",
            "ix_tickets_applied_services_ticket_id",
            "ix_tickets_applied_services_workspace_id",
        ):
            if idx_name in existing_indexes or inspector is None:
                op.drop_index(idx_name, table_name="tickets_applied_services")
        op.drop_table("tickets_applied_services")

    _drop_columns_and_indexes_idempotent(
        "tickets_backoffice_tasks",
        inspector,
        existing_tables,
        columns=["legacy_uuid", "legacy_id"],
        indexes=["ix_tickets_backoffice_tasks_ws_legacy_id"],
    )

    _drop_columns_and_indexes_idempotent(
        "tickets_field_occurs",
        inspector,
        existing_tables,
        columns=["legacy_uuid", "legacy_id", "worker_allocations", "access_code"],
        indexes=["ix_tickets_field_occurs_ws_legacy_id"],
    )

    if inspector is None or "tickets_timeline_events" in existing_tables:
        _drop_columns_and_indexes_idempotent(
            "tickets_timeline_events",
            inspector,
            existing_tables,
            columns=[
                "legacy_source",
                "legacy_id",
                "evidence_classification_id",
                "is_internal",
                "task_id",
                "field_occur_id",
            ],
            indexes=[
                "ix_tickets_timeline_events_ws_legacy",
                "ix_tickets_timeline_events_task_id",
                "ix_tickets_timeline_events_field_occur_id",
            ],
        )
        if inspector is not None:
            op.execute("DELETE FROM tickets_timeline_events WHERE ticket_id IS NULL")
        op.alter_column(
            "tickets_timeline_events",
            "ticket_id",
            existing_type=sa.Uuid(),
            nullable=False,
        )

    if inspector is None or "tickets_evidence_classifications" in existing_tables:
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("tickets_evidence_classifications")}
            if inspector is not None
            else {
                "ix_tickets_evidence_classifications_ws_legacy_id",
                "ix_tickets_evidence_classifications_workspace_id",
            }
        )
        for idx_name in (
            "ix_tickets_evidence_classifications_ws_legacy_id",
            "ix_tickets_evidence_classifications_workspace_id",
        ):
            if idx_name in existing_indexes or inspector is None:
                op.drop_index(idx_name, table_name="tickets_evidence_classifications")
        op.drop_table("tickets_evidence_classifications")

    _drop_columns_and_indexes_idempotent(
        "tickets_items",
        inspector,
        existing_tables,
        columns=[
            "legacy_uuid",
            "legacy_id",
            "closing_description",
            "rfo_date_validated",
            "rfo_date_end",
            "rfo_date_start",
            "rfo_tasks",
            "rfo_cause",
            "rfo_reason",
            "gps_lng",
            "gps_lat",
            "pop_b_point_id",
            "pop_a_point_id",
            "access_code",
        ],
        indexes=[
            "ix_tickets_items_ws_legacy_id",
            "ix_tickets_items_ws_access_code",
        ],
    )
