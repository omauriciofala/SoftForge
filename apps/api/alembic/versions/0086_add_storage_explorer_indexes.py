"""Migração Alembic 0086 — Índices compostos para otimizar GET /storage/explorer.

Revision ID: 0086_add_storage_explorer_indexes
Revises: 0085_rename_domain_to_sf_redepronta
Create Date: 2026-12-10 10:20:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0086_add_storage_explorer_indexes"
down_revision: str | Sequence[str] | None = "0085_rename_domain_to_sf_redepronta"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _index_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    if table_name not in inspector.get_table_names():
        return set()
    return {
        str(idx["name"])
        for idx in inspector.get_indexes(table_name)
        if idx.get("name")
    }


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )

    if not is_online:
        op.create_index(
            "ix_stored_files_ws_trashed_scope_folder",
            "stored_files",
            ["workspace_id", "is_trashed", "scope", "folder_id"],
            unique=False,
        )
        op.create_index(
            "ix_stored_files_ws_trashed_updated",
            "stored_files",
            ["workspace_id", "is_trashed", "updated_at", "created_at"],
            unique=False,
        )
        return

    inspector = sa.inspect(bind)
    stored_indexes = _index_names(inspector, "stored_files")
    if "ix_stored_files_ws_trashed_scope_folder" not in stored_indexes:
        op.create_index(
            "ix_stored_files_ws_trashed_scope_folder",
            "stored_files",
            ["workspace_id", "is_trashed", "scope", "folder_id"],
            unique=False,
        )
    if "ix_stored_files_ws_trashed_updated" not in stored_indexes:
        op.create_index(
            "ix_stored_files_ws_trashed_updated",
            "stored_files",
            ["workspace_id", "is_trashed", "updated_at", "created_at"],
            unique=False,
        )

    module_link_indexes = _index_names(inspector, "storage_file_module_links")
    if "ix_storage_file_module_links_ws_mod_ctx" not in module_link_indexes:
        op.create_index(
            "ix_storage_file_module_links_ws_mod_ctx",
            "storage_file_module_links",
            ["workspace_id", "module_key", "context_group", "context_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )

    if not is_online:
        op.drop_index("ix_stored_files_ws_trashed_updated", table_name="stored_files")
        op.drop_index("ix_stored_files_ws_trashed_scope_folder", table_name="stored_files")
        return

    inspector = sa.inspect(bind)
    stored_indexes = _index_names(inspector, "stored_files")
    if "ix_stored_files_ws_trashed_updated" in stored_indexes:
        op.drop_index("ix_stored_files_ws_trashed_updated", table_name="stored_files")
    if "ix_stored_files_ws_trashed_scope_folder" in stored_indexes:
        op.drop_index("ix_stored_files_ws_trashed_scope_folder", table_name="stored_files")
