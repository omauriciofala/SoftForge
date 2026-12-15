"""Migração Alembic 0094 — Fatia vertical Carroz (SaaS multi-tenant para revendas de veículos).

Revision ID: 0094_add_carroz_slice
Revises: 0093_add_dev_tasks_auto_execute
Create Date: 2026-12-14 19:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0094_add_carroz_slice"
down_revision: str | Sequence[str] | None = "0093_add_dev_tasks_auto_execute"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "carroz_stores" not in existing_tables:
        op.create_table(
            "carroz_stores",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=140), nullable=False),
            sa.Column("slug", sa.String(length=120), nullable=False),
            sa.Column("cnpj", sa.String(length=20), nullable=True),
            sa.Column("whatsapp", sa.String(length=30), nullable=True),
            sa.Column("phone", sa.String(length=30), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("city", sa.String(length=120), nullable=True),
            sa.Column("state", sa.String(length=10), nullable=True),
            sa.Column("address", sa.String(length=255), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column(
                "logo_file_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("stored_files.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
            sa.Column("suspended_reason", sa.String(length=500), nullable=True),
            sa.Column(
                "is_marketplace_visible",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            sa.UniqueConstraint("workspace_id", name="uq_carroz_stores_workspace_id"),
            sa.UniqueConstraint("slug", name="uq_carroz_stores_slug"),
        )
        op.create_index("ix_carroz_stores_workspace_id", "carroz_stores", ["workspace_id"])
        op.create_index("ix_carroz_stores_slug", "carroz_stores", ["slug"])
        op.create_index("ix_carroz_stores_city", "carroz_stores", ["city"])
        op.create_index("ix_carroz_stores_state", "carroz_stores", ["state"])
        op.create_index("ix_carroz_stores_status", "carroz_stores", ["status"])
        op.create_index(
            "ix_carroz_stores_is_marketplace_visible",
            "carroz_stores",
            ["is_marketplace_visible"],
        )

    if "carroz_vehicles" not in existing_tables:
        op.create_table(
            "carroz_vehicles",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "store_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_stores.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("slug", sa.String(length=180), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="preparation"),
            sa.Column("vehicle_type", sa.String(length=20), nullable=False, server_default="carros"),
            sa.Column("brand", sa.String(length=80), nullable=False),
            sa.Column("model", sa.String(length=120), nullable=False),
            sa.Column("version", sa.String(length=160), nullable=True),
            sa.Column("manufacture_year", sa.Integer(), nullable=False),
            sa.Column("model_year", sa.Integer(), nullable=False),
            sa.Column("color", sa.String(length=60), nullable=True),
            sa.Column("fuel", sa.String(length=60), nullable=True),
            sa.Column("transmission", sa.String(length=60), nullable=True),
            sa.Column("mileage_km", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("plate", sa.String(length=16), nullable=True),
            sa.Column("renavam", sa.String(length=30), nullable=True),
            sa.Column("chassis", sa.String(length=40), nullable=True),
            sa.Column("fipe_code", sa.String(length=30), nullable=True),
            sa.Column("fipe_price_cents", sa.BigInteger(), nullable=True),
            sa.Column("fipe_reference_month", sa.String(length=60), nullable=True),
            sa.Column("asking_price_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("acquisition_cost_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("origin_sale_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("store_id", "slug", name="uq_carroz_vehicles_store_slug"),
        )
        op.create_index("ix_carroz_vehicles_workspace_id", "carroz_vehicles", ["workspace_id"])
        op.create_index("ix_carroz_vehicles_store_id", "carroz_vehicles", ["store_id"])
        op.create_index("ix_carroz_vehicles_slug", "carroz_vehicles", ["slug"])
        op.create_index("ix_carroz_vehicles_status", "carroz_vehicles", ["status"])
        op.create_index("ix_carroz_vehicles_brand", "carroz_vehicles", ["brand"])
        op.create_index("ix_carroz_vehicles_model", "carroz_vehicles", ["model"])
        op.create_index("ix_carroz_vehicles_model_year", "carroz_vehicles", ["model_year"])
        op.create_index("ix_carroz_vehicles_plate", "carroz_vehicles", ["plate"])
        op.create_index("ix_carroz_vehicles_origin_sale_id", "carroz_vehicles", ["origin_sale_id"])

    if "carroz_vehicle_photos" not in existing_tables:
        op.create_table(
            "carroz_vehicle_photos",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "vehicle_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "stored_file_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("stored_files.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_cover", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index(
            "ix_carroz_vehicle_photos_workspace_id", "carroz_vehicle_photos", ["workspace_id"]
        )
        op.create_index(
            "ix_carroz_vehicle_photos_vehicle_id", "carroz_vehicle_photos", ["vehicle_id"]
        )
        op.create_index(
            "ix_carroz_vehicle_photos_stored_file_id",
            "carroz_vehicle_photos",
            ["stored_file_id"],
        )

    if "carroz_vehicle_costs" not in existing_tables:
        op.create_table(
            "carroz_vehicle_costs",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "vehicle_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("category", sa.String(length=30), nullable=False, server_default="preparation"),
            sa.Column("description", sa.String(length=200), nullable=False),
            sa.Column("amount_cents", sa.BigInteger(), nullable=False),
            sa.Column("incurred_at", sa.Date(), nullable=False),
            sa.Column(
                "supplier_pessoa_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
        op.create_index(
            "ix_carroz_vehicle_costs_workspace_id", "carroz_vehicle_costs", ["workspace_id"]
        )
        op.create_index(
            "ix_carroz_vehicle_costs_vehicle_id", "carroz_vehicle_costs", ["vehicle_id"]
        )
        op.create_index(
            "ix_carroz_vehicle_costs_category", "carroz_vehicle_costs", ["category"]
        )

    if "carroz_leads" not in existing_tables:
        op.create_table(
            "carroz_leads",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "store_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_stores.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "vehicle_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_vehicles.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "pessoa_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("phone", sa.String(length=40), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("source", sa.String(length=20), nullable=False, server_default="manual"),
            sa.Column("stage", sa.String(length=20), nullable=False, server_default="new"),
        )
        op.create_index("ix_carroz_leads_workspace_id", "carroz_leads", ["workspace_id"])
        op.create_index("ix_carroz_leads_store_id", "carroz_leads", ["store_id"])
        op.create_index("ix_carroz_leads_vehicle_id", "carroz_leads", ["vehicle_id"])
        op.create_index("ix_carroz_leads_pessoa_id", "carroz_leads", ["pessoa_id"])
        op.create_index("ix_carroz_leads_source", "carroz_leads", ["source"])
        op.create_index("ix_carroz_leads_stage", "carroz_leads", ["stage"])

    if "carroz_proposals" not in existing_tables:
        op.create_table(
            "carroz_proposals",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "store_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_stores.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "vehicle_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_vehicles.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "lead_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_leads.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("offered_price_cents", sa.BigInteger(), nullable=False),
            sa.Column(
                "financing_requested",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("has_trade_in", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("trade_in_description", sa.String(length=255), nullable=True),
            sa.Column("trade_in_year", sa.Integer(), nullable=True),
            sa.Column("trade_in_mileage_km", sa.Integer(), nullable=True),
            sa.Column("trade_in_estimated_cents", sa.BigInteger(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("notes", sa.Text(), nullable=True),
        )
        op.create_index("ix_carroz_proposals_workspace_id", "carroz_proposals", ["workspace_id"])
        op.create_index("ix_carroz_proposals_store_id", "carroz_proposals", ["store_id"])
        op.create_index("ix_carroz_proposals_vehicle_id", "carroz_proposals", ["vehicle_id"])
        op.create_index("ix_carroz_proposals_lead_id", "carroz_proposals", ["lead_id"])
        op.create_index("ix_carroz_proposals_status", "carroz_proposals", ["status"])

    if "carroz_sales" not in existing_tables:
        op.create_table(
            "carroz_sales",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "store_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_stores.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "vehicle_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_vehicles.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "buyer_pessoa_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "seller_pessoa_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "proposal_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_proposals.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("sale_price_cents", sa.BigInteger(), nullable=False),
            sa.Column("commission_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("payment_method", sa.String(length=60), nullable=False, server_default="pix"),
            sa.Column("has_trade_in", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("trade_in_value_cents", sa.BigInteger(), nullable=True),
            sa.Column(
                "trade_in_vehicle_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("carroz_vehicles.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("sold_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.UniqueConstraint("vehicle_id", name="uq_carroz_sales_vehicle_id"),
        )
        op.create_index("ix_carroz_sales_workspace_id", "carroz_sales", ["workspace_id"])
        op.create_index("ix_carroz_sales_store_id", "carroz_sales", ["store_id"])
        op.create_index("ix_carroz_sales_vehicle_id", "carroz_sales", ["vehicle_id"])
        op.create_index("ix_carroz_sales_buyer_pessoa_id", "carroz_sales", ["buyer_pessoa_id"])
        op.create_index("ix_carroz_sales_seller_pessoa_id", "carroz_sales", ["seller_pessoa_id"])


def downgrade() -> None:
    op.drop_table("carroz_sales")
    op.drop_table("carroz_proposals")
    op.drop_table("carroz_leads")
    op.drop_table("carroz_vehicle_costs")
    op.drop_table("carroz_vehicle_photos")
    op.drop_table("carroz_vehicles")
    op.drop_table("carroz_stores")
