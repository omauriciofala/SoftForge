"""Add Suprimentos App tables (units, departments, operation_types, depots, materials, services, balances, operations, operation_items, serials, inventories, rfo_checks).

Revision ID: 0026_add_suprimentos_app_slices
Revises: 0025_add_pessoas_app_slices
Create Date: 2026-11-05 13:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_add_suprimentos_app_slices"
down_revision: str | None = "0025_add_pessoas_app_slices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Unidades de Medida
    op.create_table(
        "suprimentos_units",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("allows_fraction", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_suprimentos_units_workspace_id", "suprimentos_units", ["workspace_id"])
    op.create_index(
        "ix_suprimentos_units_ws_symbol", "suprimentos_units", ["workspace_id", "symbol"]
    )

    # 2. Departamentos / Setores
    op.create_table(
        "suprimentos_departments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("description", sa.String(length=280), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_departments_workspace_id", "suprimentos_departments", ["workspace_id"]
    )

    # 3. Tipos de Movimentação
    op.create_table(
        "suprimentos_operation_types",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("nature", sa.String(length=24), nullable=False, server_default="ENTRY"),
        sa.Column(
            "requires_serial_validation",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "requires_document", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_operation_types_workspace_id",
        "suprimentos_operation_types",
        ["workspace_id"],
    )
    op.create_index(
        "ix_suprimentos_operation_types_ws_nature",
        "suprimentos_operation_types",
        ["workspace_id", "nature"],
    )

    # 4. Depósitos Físicos (P1 -> P2 -> P3)
    op.create_table(
        "suprimentos_depots",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=40), nullable=False, server_default="DEP-01"),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("position_level", sa.Integer(), nullable=False, server_default="3"),
        sa.Column(
            "parent_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "department_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "responsible_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "requester_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("owner_type", sa.String(length=24), nullable=False, server_default="warehouse"),
        sa.Column("zip_code", sa.String(length=20), nullable=True),
        sa.Column("street", sa.String(length=200), nullable=True),
        sa.Column("number", sa.String(length=40), nullable=True),
        sa.Column("complement", sa.String(length=120), nullable=True),
        sa.Column("neighborhood", sa.String(length=120), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=10), nullable=True),
        sa.Column("segments", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_suprimentos_depots_workspace_id", "suprimentos_depots", ["workspace_id"])
    op.create_index(
        "ix_suprimentos_depots_ws_position",
        "suprimentos_depots",
        ["workspace_id", "position_level"],
    )
    op.create_index("ix_suprimentos_depots_parent_id", "suprimentos_depots", ["parent_id"])

    # 5. Catálogo de Materiais
    op.create_table(
        "suprimentos_materials",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("code_own", sa.String(length=60), nullable=True),
        sa.Column("name", sa.String(length=220), nullable=False),
        sa.Column("short_name", sa.String(length=120), nullable=True),
        sa.Column("legacy_name", sa.String(length=220), nullable=True),
        sa.Column(
            "unit_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_units.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "department_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "has_serial_number", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "has_batch_number", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "app_control_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("min_stock", sa.Float(), nullable=False, server_default="0"),
        sa.Column("unit_cost", sa.Float(), nullable=False, server_default="0"),
        sa.Column("requester_codes", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_materials_workspace_id", "suprimentos_materials", ["workspace_id"]
    )
    op.create_index(
        "ix_suprimentos_materials_ws_code", "suprimentos_materials", ["workspace_id", "code"]
    )

    # 6. Catálogo de Serviços
    op.create_table(
        "suprimentos_services",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=220), nullable=False),
        sa.Column("short_name", sa.String(length=120), nullable=True),
        sa.Column(
            "unit_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_units.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "department_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("unit_price", sa.Float(), nullable=False, server_default="0"),
        sa.Column("tax_code", sa.String(length=40), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_services_workspace_id", "suprimentos_services", ["workspace_id"]
    )
    op.create_index(
        "ix_suprimentos_services_ws_code", "suprimentos_services", ["workspace_id", "code"]
    )

    # 7. Saldos de Estoque por Depósito
    op.create_table(
        "suprimentos_balances",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "material_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entries_qty", sa.Float(), nullable=False, server_default="0"),
        sa.Column("exits_qty", sa.Float(), nullable=False, server_default="0"),
        sa.Column("balance_qty", sa.Float(), nullable=False, server_default="0"),
        sa.Column("applied_ram_qty", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_balances_workspace_id", "suprimentos_balances", ["workspace_id"]
    )
    op.create_index(
        "ix_suprimentos_balances_ws_mat_dep",
        "suprimentos_balances",
        ["workspace_id", "material_id", "depot_id"],
        unique=True,
    )

    # 8. Movimentações de Estoque
    op.create_table(
        "suprimentos_operations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column("nature", sa.String(length=24), nullable=False, server_default="ENTRY"),
        sa.Column(
            "operation_type_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_operation_types.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "department_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("document_number", sa.String(length=80), nullable=True),
        sa.Column("operation_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="COMPLETED"),
        sa.Column("total_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_cost", sa.Float(), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_name", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_operations_workspace_id", "suprimentos_operations", ["workspace_id"]
    )
    op.create_index(
        "ix_suprimentos_operations_ws_nature", "suprimentos_operations", ["workspace_id", "nature"]
    )

    # 9. Itens da Movimentação
    op.create_table(
        "suprimentos_operation_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "operation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_operations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "material_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Float(), nullable=False, server_default="1"),
        sa.Column("unit_cost", sa.Float(), nullable=False, server_default="0"),
        sa.Column("batch_number", sa.String(length=80), nullable=True),
        sa.Column("serial_numbers", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("notes", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_operation_items_workspace_id",
        "suprimentos_operation_items",
        ["workspace_id"],
    )
    op.create_index(
        "ix_suprimentos_operation_items_operation_id",
        "suprimentos_operation_items",
        ["operation_id"],
    )
    op.create_index(
        "ix_suprimentos_operation_items_material_id",
        "suprimentos_operation_items",
        ["material_id"],
    )

    # 10. Estoque Serializado
    op.create_table(
        "suprimentos_serials",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "material_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("serial_number", sa.String(length=120), nullable=False),
        sa.Column("mac_address", sa.String(length=60), nullable=True),
        sa.Column("batch_number", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="AVAILABLE"),
        sa.Column(
            "last_operation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_operations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "holder_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("work_order_ref", sa.String(length=80), nullable=True),
        sa.Column("notes", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_suprimentos_serials_workspace_id", "suprimentos_serials", ["workspace_id"])
    op.create_index(
        "ix_suprimentos_serials_ws_serial",
        "suprimentos_serials",
        ["workspace_id", "serial_number"],
    )

    # 11. Inventários de Depósitos
    op.create_table(
        "suprimentos_inventories",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column(
            "depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "responsible_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("inventory_date", sa.Date(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="IN_PROGRESS"),
        sa.Column("is_unified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("material_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("material_counted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("divergent_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("serial_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("serial_counted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("divergent_serials", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items_snapshot", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_inventories_workspace_id", "suprimentos_inventories", ["workspace_id"]
    )

    # 12. Auditoria de Baixas RFO & Aplicações no App
    op.create_table(
        "suprimentos_rfo_checks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column("work_order_ref", sa.String(length=80), nullable=False),
        sa.Column(
            "material_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "technician_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "department_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("serial_number", sa.String(length=120), nullable=True),
        sa.Column("quantity_received", sa.Float(), nullable=False, server_default="0"),
        sa.Column("quantity_applied", sa.Float(), nullable=False, server_default="1"),
        sa.Column("quantity_reconciled", sa.Float(), nullable=False, server_default="0"),
        sa.Column("situation", sa.String(length=24), nullable=False, server_default="APPLIED"),
        sa.Column("source_type", sa.String(length=24), nullable=False, server_default="MANUAL"),
        sa.Column("check_date", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_suprimentos_rfo_checks_workspace_id", "suprimentos_rfo_checks", ["workspace_id"]
    )


def downgrade() -> None:
    op.drop_table("suprimentos_rfo_checks")
    op.drop_table("suprimentos_inventories")
    op.drop_table("suprimentos_serials")
    op.drop_table("suprimentos_operation_items")
    op.drop_table("suprimentos_operations")
    op.drop_table("suprimentos_balances")
    op.drop_table("suprimentos_services")
    op.drop_table("suprimentos_materials")
    op.drop_table("suprimentos_depots")
    op.drop_table("suprimentos_operation_types")
    op.drop_table("suprimentos_departments")
    op.drop_table("suprimentos_units")
