"""Migração Alembic 0105 — Tabela toolbox_erp_attachments para catálogo e vínculo de anexos Conta Azul.

Revision ID: 0105_add_toolbox_erp_attachments
Revises: 0104_add_carroz_external_source_is_own_stock
Create Date: 2026-12-20 10:50:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0105_add_toolbox_erp_attachments"
down_revision: str | Sequence[str] | None = "0104_add_carroz_external_source_is_own_stock"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_NAME = "toolbox_erp_attachments"

_INDEXES: tuple[tuple[str, list[str]], ...] = (
    ("ix_toolbox_erp_attachments_id", ["id"]),
    ("ix_toolbox_erp_attachments_workspace_id", ["workspace_id"]),
    ("ix_toolbox_erp_attachments_connection_id", ["connection_id"]),
    ("ix_toolbox_erp_attachments_provider", ["provider"]),
    ("ix_toolbox_erp_attachments_external_attachment_id", ["external_attachment_id"]),
    ("ix_toolbox_erp_attachments_external_reference", ["external_reference"]),
    ("ix_toolbox_erp_attachments_external_parcela_id", ["external_parcela_id"]),
    ("ix_toolbox_erp_attachments_external_baixa_id", ["external_baixa_id"]),
    ("ix_toolbox_erp_attachments_entry_id", ["entry_id"]),
    ("ix_toolbox_erp_attachments_entry_due_date", ["entry_due_date"]),
    ("ix_toolbox_erp_attachments_person_id", ["person_id"]),
    ("ix_toolbox_erp_attachments_normalized_filename", ["normalized_filename"]),
    ("ix_toolbox_erp_attachments_status", ["status"]),
    ("ix_toolbox_erp_attachments_stored_file_id", ["stored_file_id"]),
)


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
    if inspector is None or _TABLE_NAME not in existing_tables:
        op.create_table(
            _TABLE_NAME,
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("connection_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("external_attachment_id", sa.String(length=160), nullable=False),
            sa.Column("external_reference", sa.String(length=160), nullable=True),
            sa.Column("external_parcela_id", sa.String(length=160), nullable=False),
            sa.Column("external_baixa_id", sa.String(length=160), nullable=True),
            sa.Column("source_scope", sa.String(length=24), nullable=False),
            sa.Column("entry_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("entry_type", sa.String(length=24), nullable=False),
            sa.Column("entry_description", sa.String(length=255), nullable=True),
            sa.Column("entry_due_date", sa.String(length=16), nullable=True),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("filename", sa.String(length=255), nullable=False),
            sa.Column("normalized_filename", sa.String(length=255), nullable=False),
            sa.Column("attachment_type", sa.String(length=64), nullable=True),
            sa.Column("content_kind", sa.String(length=24), nullable=False),
            sa.Column("description", sa.String(length=500), nullable=True),
            sa.Column("external_url", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("stored_file_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("linked_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_toolbox_erp_attachments_workspace_id",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["connection_id"],
                ["toolbox_erp_connections.id"],
                name="fk_toolbox_erp_attachments_connection_id",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_toolbox_erp_attachments"),
            sa.UniqueConstraint(
                "workspace_id",
                "provider",
                "external_parcela_id",
                "external_attachment_id",
                name="uq_toolbox_erp_attachment",
            ),
        )

    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes(_TABLE_NAME)}
        if inspector is not None
        else set()
    )
    for idx_name, cols in _INDEXES:
        if idx_name not in existing_indexes:
            op.create_index(idx_name, _TABLE_NAME, cols, unique=False)


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()
    if inspector is not None and _TABLE_NAME not in existing_tables:
        return

    existing_indexes = (
        {idx["name"] for idx in inspector.get_indexes(_TABLE_NAME)}
        if inspector is not None
        else {name for name, _ in _INDEXES}
    )
    for idx_name, _ in reversed(_INDEXES):
        if idx_name in existing_indexes:
            op.drop_index(idx_name, table_name=_TABLE_NAME)

    op.drop_table(_TABLE_NAME)
