"""Migração Alembic 0092 — Integração Conta Azul (API v2) no App ToolBox.

Revision ID: 0092_add_toolbox_conta_azul
Revises: 0091_add_financas_entry_allocations
Create Date: 2026-12-10 14:40:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0092_add_toolbox_conta_azul"
down_revision: str | Sequence[str] | None = "0091_add_financas_entry_allocations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    # 1. Evolui toolbox_oauth_configs para unicidade por (workspace_id, provider)
    if "toolbox_oauth_configs" in existing_tables and inspector is not None:
        oauth_indexes = inspector.get_indexes("toolbox_oauth_configs")
        idx_map = {idx["name"]: idx for idx in oauth_indexes}
        ws_idx = idx_map.get("ix_toolbox_oauth_configs_workspace_id")
        if ws_idx and ws_idx.get("unique"):
            op.drop_index("ix_toolbox_oauth_configs_workspace_id", table_name="toolbox_oauth_configs")
            op.create_index(
                "ix_toolbox_oauth_configs_workspace_id",
                "toolbox_oauth_configs",
                ["workspace_id"],
                unique=False,
            )
        if "uq_toolbox_oauth_configs_ws_provider" not in idx_map:
            op.create_index(
                "uq_toolbox_oauth_configs_ws_provider",
                "toolbox_oauth_configs",
                ["workspace_id", "provider"],
                unique=True,
            )

    # 2. Conexões ERP (Conta Azul OAuth 2.0)
    if "toolbox_erp_connections" not in existing_tables:
        op.create_table(
            "toolbox_erp_connections",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("created_by_id", sa.Uuid(), nullable=True),
            sa.Column("provider", sa.String(length=32), server_default="conta_azul", nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("external_company_id", sa.String(length=120), nullable=True),
            sa.Column("company_name", sa.String(length=255), nullable=True),
            sa.Column("company_document", sa.String(length=32), nullable=True),
            sa.Column("credentials_encrypted", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=24), server_default="connected", nullable=False),
            sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_erp_connections_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["created_by_id"],
                ["users.id"],
                name="fk_toolbox_erp_connections_created_by_id_users",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_erp_connections"),
        )
        for col in ("id", "workspace_id", "created_by_id", "provider", "external_company_id", "status"):
            op.create_index(
                f"ix_toolbox_erp_connections_{col}",
                "toolbox_erp_connections",
                [col],
                unique=False,
            )

    # 3. Jobs de importação ERP
    if "toolbox_erp_import_jobs" not in existing_tables:
        op.create_table(
            "toolbox_erp_import_jobs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("connection_id", sa.Uuid(), nullable=True),
            sa.Column("created_by_id", sa.Uuid(), nullable=True),
            sa.Column("provider", sa.String(length=32), server_default="conta_azul", nullable=False),
            sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
            sa.Column("options_json", sa.JSON(), nullable=False),
            sa.Column("cursor_json", sa.JSON(), nullable=False),
            sa.Column("stats_by_entity_json", sa.JSON(), nullable=False),
            sa.Column("total_discovered", sa.Integer(), server_default="0", nullable=False),
            sa.Column("processed_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("created_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("updated_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("skipped_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("failed_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("current_stage", sa.String(length=64), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("runs_count", sa.Integer(), server_default="1", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_erp_import_jobs_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["connection_id"],
                ["toolbox_erp_connections.id"],
                name="fk_toolbox_erp_import_jobs_connection_id",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["created_by_id"],
                ["users.id"],
                name="fk_toolbox_erp_import_jobs_created_by_id_users",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_erp_import_jobs"),
        )
        for col in ("id", "workspace_id", "connection_id", "created_by_id", "provider", "status"):
            op.create_index(
                f"ix_toolbox_erp_import_jobs_{col}",
                "toolbox_erp_import_jobs",
                [col],
                unique=False,
            )

    # 4. Itens de log da importação ERP
    if "toolbox_erp_import_items" not in existing_tables:
        op.create_table(
            "toolbox_erp_import_items",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("job_id", sa.Uuid(), nullable=False),
            sa.Column("entity_type", sa.String(length=32), nullable=False),
            sa.Column("external_id", sa.String(length=160), nullable=False),
            sa.Column("display_label", sa.String(length=255), nullable=True),
            sa.Column("local_id", sa.Uuid(), nullable=True),
            sa.Column("status", sa.String(length=24), server_default="created", nullable=False),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_erp_import_items_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["job_id"],
                ["toolbox_erp_import_jobs.id"],
                name="fk_toolbox_erp_import_items_job_id_toolbox_erp_import_jobs",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_erp_import_items"),
        )
        for col in ("id", "workspace_id", "job_id", "entity_type", "external_id", "local_id", "status"):
            op.create_index(
                f"ix_toolbox_erp_import_items_{col}",
                "toolbox_erp_import_items",
                [col],
                unique=False,
            )

    # 5. Mapa persistente de idempotência (soft-links sem FK cross-slice)
    if "toolbox_erp_external_links" not in existing_tables:
        op.create_table(
            "toolbox_erp_external_links",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("connection_id", sa.Uuid(), nullable=False),
            sa.Column("provider", sa.String(length=32), server_default="conta_azul", nullable=False),
            sa.Column("entity_type", sa.String(length=32), nullable=False),
            sa.Column("external_id", sa.String(length=160), nullable=False),
            sa.Column("local_id", sa.Uuid(), nullable=False),
            sa.Column("external_hash", sa.String(length=64), nullable=True),
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_erp_external_links_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["connection_id"],
                ["toolbox_erp_connections.id"],
                name="fk_toolbox_erp_external_links_connection_id",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_erp_external_links"),
            sa.UniqueConstraint(
                "workspace_id",
                "connection_id",
                "entity_type",
                "external_id",
                name="uq_toolbox_erp_ext_link",
            ),
        )
        for col in ("id", "workspace_id", "connection_id", "provider", "entity_type", "external_id", "local_id"):
            op.create_index(
                f"ix_toolbox_erp_external_links_{col}",
                "toolbox_erp_external_links",
                [col],
                unique=False,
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
        else {
            "toolbox_erp_external_links",
            "toolbox_erp_import_items",
            "toolbox_erp_import_jobs",
            "toolbox_erp_connections",
        }
    )

    if "toolbox_erp_external_links" in existing_tables:
        for col in ("local_id", "external_id", "entity_type", "provider", "connection_id", "workspace_id", "id"):
            op.drop_index(f"ix_toolbox_erp_external_links_{col}", table_name="toolbox_erp_external_links")
        op.drop_table("toolbox_erp_external_links")

    if "toolbox_erp_import_items" in existing_tables:
        for col in ("status", "local_id", "external_id", "entity_type", "job_id", "workspace_id", "id"):
            op.drop_index(f"ix_toolbox_erp_import_items_{col}", table_name="toolbox_erp_import_items")
        op.drop_table("toolbox_erp_import_items")

    if "toolbox_erp_import_jobs" in existing_tables:
        for col in ("status", "provider", "created_by_id", "connection_id", "workspace_id", "id"):
            op.drop_index(f"ix_toolbox_erp_import_jobs_{col}", table_name="toolbox_erp_import_jobs")
        op.drop_table("toolbox_erp_import_jobs")

    if "toolbox_erp_connections" in existing_tables:
        for col in ("status", "external_company_id", "provider", "created_by_id", "workspace_id", "id"):
            op.drop_index(f"ix_toolbox_erp_connections_{col}", table_name="toolbox_erp_connections")
        op.drop_table("toolbox_erp_connections")

    if "toolbox_oauth_configs" in existing_tables and inspector is not None:
        idx_map = {idx["name"]: idx for idx in inspector.get_indexes("toolbox_oauth_configs")}
        if "uq_toolbox_oauth_configs_ws_provider" in idx_map:
            op.drop_index("uq_toolbox_oauth_configs_ws_provider", table_name="toolbox_oauth_configs")
