"""Migração Alembic 0096 — Vitrines Externas no Carroz com captação via Agêntico.

Revision ID: 0096_add_carroz_external_sources
Revises: 0095_enhance_financas_conta_azul_receivables
Create Date: 2026-12-15 11:50:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0096_add_carroz_external_sources"
down_revision: str | Sequence[str] | None = "0095_enhance_financas_conta_azul_receivables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "carroz_external_sources" not in existing_tables:
        op.create_table(
            "carroz_external_sources",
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
            sa.Column("source_url", sa.String(length=500), nullable=False),
            sa.Column("platform_hint", sa.String(length=40), nullable=False, server_default="unknown"),
            sa.Column("name", sa.String(length=160), nullable=True),
            sa.Column("whatsapp", sa.String(length=40), nullable=True),
            sa.Column("phone", sa.String(length=40), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("city", sa.String(length=120), nullable=True),
            sa.Column("state", sa.String(length=10), nullable=True),
            sa.Column("address", sa.String(length=255), nullable=True),
            sa.Column("instagram_url", sa.String(length=255), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("sync_status", sa.String(length=30), nullable=False, server_default="pending"),
            sa.Column("sync_error", sa.Text(), nullable=True),
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("vehicles_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("auto_sync_daily", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("agent_profile", sa.String(length=30), nullable=False, server_default="agy"),
            sa.Column("last_dev_task_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.UniqueConstraint("store_id", "source_url", name="uq_carroz_external_sources_store_url"),
        )
        op.create_index(
            "ix_carroz_external_sources_workspace_id",
            "carroz_external_sources",
            ["workspace_id"],
        )
        op.create_index(
            "ix_carroz_external_sources_store_id",
            "carroz_external_sources",
            ["store_id"],
        )
        op.create_index(
            "ix_carroz_external_sources_sync_status",
            "carroz_external_sources",
            ["sync_status"],
        )
        op.create_index(
            "ix_carroz_external_sources_auto_sync_daily",
            "carroz_external_sources",
            ["auto_sync_daily"],
        )
        op.create_index(
            "ix_carroz_external_sources_last_dev_task_id",
            "carroz_external_sources",
            ["last_dev_task_id"],
        )

    if not is_online or "carroz_vehicles" in existing_tables:
        veh_cols = (
            {c["name"] for c in inspector.get_columns("carroz_vehicles")}
            if inspector is not None
            else set()
        )
        veh_indexes = (
            {idx["name"] for idx in inspector.get_indexes("carroz_vehicles")}
            if inspector is not None
            else set()
        )
        with op.batch_alter_table("carroz_vehicles") as batch_op:
            if "external_source_id" not in veh_cols:
                batch_op.add_column(
                    sa.Column("external_source_id", sa.Uuid(as_uuid=True), nullable=True)
                )
                batch_op.create_foreign_key(
                    "fk_carroz_vehicles_external_source_id",
                    "carroz_external_sources",
                    ["external_source_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if "external_id" not in veh_cols:
                batch_op.add_column(sa.Column("external_id", sa.String(length=160), nullable=True))
            if "external_url" not in veh_cols:
                batch_op.add_column(sa.Column("external_url", sa.String(length=500), nullable=True))
            if "last_seen_at" not in veh_cols:
                batch_op.add_column(
                    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True)
                )

        if "ix_carroz_vehicles_external_source_id" not in veh_indexes:
            op.create_index(
                "ix_carroz_vehicles_external_source_id",
                "carroz_vehicles",
                ["external_source_id"],
            )
        if "ix_carroz_vehicles_external_id" not in veh_indexes:
            op.create_index(
                "ix_carroz_vehicles_external_id",
                "carroz_vehicles",
                ["external_id"],
            )
        if "ix_carroz_vehicles_ext_source_ext_id" not in veh_indexes:
            op.create_index(
                "ix_carroz_vehicles_ext_source_ext_id",
                "carroz_vehicles",
                ["external_source_id", "external_id"],
            )

    if not is_online or "carroz_vehicle_photos" in existing_tables:
        photo_cols = (
            {c["name"] for c in inspector.get_columns("carroz_vehicle_photos")}
            if inspector is not None
            else set()
        )
        photo_indexes = (
            {idx["name"] for idx in inspector.get_indexes("carroz_vehicle_photos")}
            if inspector is not None
            else set()
        )
        if "source_url" not in photo_cols:
            op.add_column(
                "carroz_vehicle_photos",
                sa.Column("source_url", sa.String(length=500), nullable=True),
            )
        if "ix_carroz_vehicle_photos_source_url" not in photo_indexes:
            op.create_index(
                "ix_carroz_vehicle_photos_source_url",
                "carroz_vehicle_photos",
                ["source_url"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"carroz_external_sources", "carroz_vehicles", "carroz_vehicle_photos"}
    )

    if "carroz_vehicle_photos" in existing_tables:
        photo_cols = (
            {c["name"] for c in inspector.get_columns("carroz_vehicle_photos")}
            if inspector is not None
            else {"source_url"}
        )
        photo_indexes = (
            {idx["name"] for idx in inspector.get_indexes("carroz_vehicle_photos")}
            if inspector is not None
            else {"ix_carroz_vehicle_photos_source_url"}
        )
        if "ix_carroz_vehicle_photos_source_url" in photo_indexes:
            op.drop_index(
                "ix_carroz_vehicle_photos_source_url",
                table_name="carroz_vehicle_photos",
            )
        if "source_url" in photo_cols:
            with op.batch_alter_table("carroz_vehicle_photos") as batch_op:
                batch_op.drop_column("source_url")

    if "carroz_vehicles" in existing_tables:
        veh_cols = (
            {c["name"] for c in inspector.get_columns("carroz_vehicles")}
            if inspector is not None
            else {"external_source_id", "external_id", "external_url", "last_seen_at"}
        )
        veh_indexes = (
            {idx["name"] for idx in inspector.get_indexes("carroz_vehicles")}
            if inspector is not None
            else {
                "ix_carroz_vehicles_ext_source_ext_id",
                "ix_carroz_vehicles_external_id",
                "ix_carroz_vehicles_external_source_id",
            }
        )
        for idx_name in (
            "ix_carroz_vehicles_ext_source_ext_id",
            "ix_carroz_vehicles_external_id",
            "ix_carroz_vehicles_external_source_id",
        ):
            if idx_name in veh_indexes:
                op.drop_index(idx_name, table_name="carroz_vehicles")

        with op.batch_alter_table("carroz_vehicles") as batch_op:
            if "last_seen_at" in veh_cols:
                batch_op.drop_column("last_seen_at")
            if "external_url" in veh_cols:
                batch_op.drop_column("external_url")
            if "external_id" in veh_cols:
                batch_op.drop_column("external_id")
            if "external_source_id" in veh_cols:
                batch_op.drop_column("external_source_id")

    if "carroz_external_sources" in existing_tables:
        op.drop_table("carroz_external_sources")
