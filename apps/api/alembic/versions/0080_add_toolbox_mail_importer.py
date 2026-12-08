"""Migração Alembic 0080 — Tabelas da fatia `toolbox` (Importador Web de E-mails).

Revision ID: 0080_add_toolbox_mail_importer
Revises: 0079_add_conversa_message_templates
Create Date: 2026-12-08 10:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0080_add_toolbox_mail_importer"
down_revision: str | Sequence[str] | None = "0079_add_conversa_message_templates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()

    if "toolbox_oauth_configs" not in existing_tables:
        op.create_table(
            "toolbox_oauth_configs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("provider", sa.String(length=32), server_default="google", nullable=False),
            sa.Column("client_id", sa.String(length=255), nullable=False),
            sa.Column("client_secret_encrypted", sa.Text(), nullable=True),
            sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("updated_by_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["updated_by_id"],
                ["users.id"],
                name="fk_toolbox_oauth_configs_updated_by_id_users",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_oauth_configs_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_oauth_configs"),
        )
        op.create_index("ix_toolbox_oauth_configs_id", "toolbox_oauth_configs", ["id"], unique=False)
        op.create_index(
            "ix_toolbox_oauth_configs_workspace_id",
            "toolbox_oauth_configs",
            ["workspace_id"],
            unique=True,
        )
        op.create_index(
            "ix_toolbox_oauth_configs_updated_by_id",
            "toolbox_oauth_configs",
            ["updated_by_id"],
            unique=False,
        )

    if "toolbox_mail_connections" not in existing_tables:
        op.create_table(
            "toolbox_mail_connections",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("created_by_id", sa.Uuid(), nullable=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("source_email", sa.String(length=255), nullable=False),
            sa.Column("imap_host", sa.String(length=255), nullable=True),
            sa.Column("imap_port", sa.Integer(), server_default=sa.text("993"), nullable=False),
            sa.Column("imap_security", sa.String(length=16), server_default="ssl", nullable=False),
            sa.Column("credentials_encrypted", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=24), server_default="connected", nullable=False),
            sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("folders_cache_json", sa.JSON(), server_default="[]", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["created_by_id"],
                ["users.id"],
                name="fk_toolbox_mail_connections_created_by_id_users",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_mail_connections_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_mail_connections"),
        )
        op.create_index(
            "ix_toolbox_mail_connections_id", "toolbox_mail_connections", ["id"], unique=False
        )
        op.create_index(
            "ix_toolbox_mail_connections_workspace_id",
            "toolbox_mail_connections",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_toolbox_mail_connections_created_by_id",
            "toolbox_mail_connections",
            ["created_by_id"],
            unique=False,
        )
        op.create_index(
            "ix_toolbox_mail_connections_provider",
            "toolbox_mail_connections",
            ["provider"],
            unique=False,
        )
        op.create_index(
            "ix_toolbox_mail_connections_source_email",
            "toolbox_mail_connections",
            ["source_email"],
            unique=False,
        )
        op.create_index(
            "ix_toolbox_mail_connections_status",
            "toolbox_mail_connections",
            ["status"],
            unique=False,
        )

    if "toolbox_mail_import_jobs" not in existing_tables:
        op.create_table(
            "toolbox_mail_import_jobs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("connection_id", sa.Uuid(), nullable=True),
            sa.Column("created_by_id", sa.Uuid(), nullable=True),
            sa.Column("target_webmail_account_id", sa.Uuid(), nullable=True),
            sa.Column("target_email", sa.String(length=255), nullable=False),
            sa.Column("source_email", sa.String(length=255), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
            sa.Column("options_json", sa.JSON(), server_default="{}", nullable=False),
            sa.Column("cursor_json", sa.JSON(), server_default="{}", nullable=False),
            sa.Column("total_discovered", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("processed_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("imported_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("skipped_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("failed_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("bytes_imported", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
            sa.Column("current_folder", sa.String(length=255), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("runs_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["connection_id"],
                ["toolbox_mail_connections.id"],
                name="fk_toolbox_import_jobs_connection_id",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["created_by_id"],
                ["users.id"],
                name="fk_toolbox_mail_import_jobs_created_by_id_users",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_mail_import_jobs_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_mail_import_jobs"),
        )
        for col in (
            "id",
            "workspace_id",
            "connection_id",
            "created_by_id",
            "target_webmail_account_id",
            "target_email",
            "source_email",
            "status",
        ):
            op.create_index(
                f"ix_toolbox_mail_import_jobs_{col}",
                "toolbox_mail_import_jobs",
                [col],
                unique=False,
            )

    if "toolbox_mail_import_items" not in existing_tables:
        op.create_table(
            "toolbox_mail_import_items",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("job_id", sa.Uuid(), nullable=False),
            sa.Column("source_email", sa.String(length=255), nullable=False),
            sa.Column("target_email", sa.String(length=255), nullable=False),
            sa.Column("external_key", sa.String(length=255), nullable=False),
            sa.Column("message_id_header", sa.String(length=512), nullable=True),
            sa.Column("subject", sa.String(length=500), nullable=True),
            sa.Column("stalwart_email_id", sa.String(length=128), nullable=True),
            sa.Column("status", sa.String(length=24), server_default="imported", nullable=False),
            sa.Column("size_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["job_id"],
                ["toolbox_mail_import_jobs.id"],
                name="fk_toolbox_mail_import_items_job_id_toolbox_mail_import_jobs",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_mail_import_items_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_mail_import_items"),
            sa.UniqueConstraint(
                "workspace_id",
                "source_email",
                "target_email",
                "external_key",
                name="uq_toolbox_import_item_dedup",
            ),
        )
        for col in (
            "id",
            "workspace_id",
            "job_id",
            "source_email",
            "target_email",
            "external_key",
            "status",
        ):
            op.create_index(
                f"ix_toolbox_mail_import_items_{col}",
                "toolbox_mail_import_items",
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
            "toolbox_mail_import_items",
            "toolbox_mail_import_jobs",
            "toolbox_mail_connections",
            "toolbox_oauth_configs",
        }
    )

    if "toolbox_mail_import_items" in existing_tables:
        for col in (
            "status",
            "external_key",
            "target_email",
            "source_email",
            "job_id",
            "workspace_id",
            "id",
        ):
            op.drop_index(f"ix_toolbox_mail_import_items_{col}", table_name="toolbox_mail_import_items")
        op.drop_table("toolbox_mail_import_items")

    if "toolbox_mail_import_jobs" in existing_tables:
        for col in (
            "status",
            "source_email",
            "target_email",
            "target_webmail_account_id",
            "created_by_id",
            "connection_id",
            "workspace_id",
            "id",
        ):
            op.drop_index(f"ix_toolbox_mail_import_jobs_{col}", table_name="toolbox_mail_import_jobs")
        op.drop_table("toolbox_mail_import_jobs")

    if "toolbox_mail_connections" in existing_tables:
        for col in ("status", "source_email", "provider", "created_by_id", "workspace_id", "id"):
            op.drop_index(f"ix_toolbox_mail_connections_{col}", table_name="toolbox_mail_connections")
        op.drop_table("toolbox_mail_connections")

    if "toolbox_oauth_configs" in existing_tables:
        for col in ("updated_by_id", "workspace_id", "id"):
            op.drop_index(f"ix_toolbox_oauth_configs_{col}", table_name="toolbox_oauth_configs")
        op.drop_table("toolbox_oauth_configs")
