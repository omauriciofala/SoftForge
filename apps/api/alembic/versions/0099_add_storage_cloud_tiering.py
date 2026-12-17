"""Migração Alembic 0099 — Tiering Local/Nuvem (Google Drive 60d) em storage (ADR-0022).

Revision ID: 0099_add_storage_cloud_tiering
Revises: 0098_add_dev_task_whatsapp_groups
Create Date: 2026-12-15 14:35:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0099_add_storage_cloud_tiering"
down_revision: str | Sequence[str] | None = "0098_add_dev_task_whatsapp_groups"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "stored_files" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("stored_files")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("stored_files")}
            if inspector is not None
            else set()
        )

        new_columns: list[tuple[str, sa.Column]] = [
            (
                "storage_tier",
                sa.Column("storage_tier", sa.String(length=20), nullable=False, server_default="local"),
            ),
            (
                "cloud_provider",
                sa.Column("cloud_provider", sa.String(length=40), nullable=True),
            ),
            (
                "cloud_remote_path",
                sa.Column("cloud_remote_path", sa.String(length=600), nullable=True),
            ),
            (
                "cloud_synced_at",
                sa.Column("cloud_synced_at", sa.DateTime(timezone=True), nullable=True),
            ),
            (
                "cloud_verified_size",
                sa.Column("cloud_verified_size", sa.Integer(), nullable=True),
            ),
            (
                "offloaded_at",
                sa.Column("offloaded_at", sa.DateTime(timezone=True), nullable=True),
            ),
            (
                "last_accessed_at",
                sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
            ),
            (
                "pin_local",
                sa.Column("pin_local", sa.Boolean(), nullable=False, server_default=sa.false()),
            ),
            (
                "cloud_sync_error",
                sa.Column("cloud_sync_error", sa.String(length=500), nullable=True),
            ),
        ]

        for col_name, col_def in new_columns:
            if col_name not in existing_cols:
                op.add_column("stored_files", col_def)

        new_indexes: list[tuple[str, list[str]]] = [
            ("ix_stored_files_storage_tier", ["storage_tier"]),
            ("ix_stored_files_cloud_synced_at", ["cloud_synced_at"]),
            ("ix_stored_files_offloaded_at", ["offloaded_at"]),
            ("ix_stored_files_last_accessed_at", ["last_accessed_at"]),
            ("ix_stored_files_pin_local", ["pin_local"]),
            (
                "ix_stored_files_ws_tier_accessed",
                ["workspace_id", "storage_tier", "pin_local", "last_accessed_at"],
            ),
        ]
        for idx_name, cols in new_indexes:
            if idx_name not in existing_indexes:
                op.create_index(idx_name, "stored_files", cols)

        if is_online:
            op.execute(
                sa.text(
                    "UPDATE stored_files "
                    "SET last_accessed_at = COALESCE(updated_at, created_at) "
                    "WHERE last_accessed_at IS NULL"
                )
            )

    if "storage_cloud_policies" not in existing_tables:
        op.create_table(
            "storage_cloud_policies",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("provider", sa.String(length=40), nullable=False, server_default="rclone_gdrive"),
            sa.Column("remote_base", sa.String(length=300), nullable=True),
            sa.Column("retention_days", sa.Integer(), nullable=False, server_default="60"),
            sa.Column("auto_sync_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("auto_offload_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("last_sync_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_offload_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_run_summary_json", sa.JSON(), nullable=False),
            sa.UniqueConstraint("workspace_id", name="uq_storage_cloud_policies_workspace_id"),
        )
        op.create_index(
            "ix_storage_cloud_policies_workspace_id",
            "storage_cloud_policies",
            ["workspace_id"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "storage_cloud_policies" in existing_tables or inspector is None:
        op.drop_table("storage_cloud_policies")

    if "stored_files" in existing_tables or inspector is None:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("stored_files")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("stored_files")}
            if inspector is not None
            else set()
        )
        for idx_name in (
            "ix_stored_files_ws_tier_accessed",
            "ix_stored_files_pin_local",
            "ix_stored_files_last_accessed_at",
            "ix_stored_files_offloaded_at",
            "ix_stored_files_cloud_synced_at",
            "ix_stored_files_storage_tier",
        ):
            if idx_name in existing_indexes or inspector is None:
                op.drop_index(idx_name, table_name="stored_files")

        for col_name in (
            "cloud_sync_error",
            "pin_local",
            "last_accessed_at",
            "offloaded_at",
            "cloud_verified_size",
            "cloud_synced_at",
            "cloud_remote_path",
            "cloud_provider",
            "storage_tier",
        ):
            if col_name in existing_cols or inspector is None:
                op.drop_column("stored_files", col_name)
