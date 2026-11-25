"""Criar pastas de Favoritos tipadas no App Conversa (conversa_favorite_folders + FKs).

Revision ID: 0065_add_conversa_favorite_folders
Revises: 0064_add_conversa_message_receipts
Create Date: 2026-11-24 22:36:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0065_add_conversa_favorite_folders"
down_revision: str | Sequence[str] | None = "0064_add_conversa_message_receipts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "postgresql")
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"conversa_contacts", "conversa_whatsapp_groups"}
    )

    if "conversa_favorite_folders" not in existing_tables:
        op.create_table(
            "conversa_favorite_folders",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("workspace_id", sa.Uuid(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("target_type", sa.String(length=20), nullable=False),
            sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("workspace_id", "name", name="uq_conversa_fav_folder_ws_name"),
        )
        op.create_index(
            op.f("ix_conversa_favorite_folders_workspace_id"),
            "conversa_favorite_folders",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_conversa_favorite_folders_target_type"),
            "conversa_favorite_folders",
            ["target_type"],
            unique=False,
        )

    for table_name, idx_name, fk_name in (
        (
            "conversa_contacts",
            "ix_conversa_contacts_favorite_folder_id",
            "fk_conversa_contacts_favorite_folder_id",
        ),
        (
            "conversa_whatsapp_groups",
            "ix_conversa_whatsapp_groups_favorite_folder_id",
            "fk_conversa_whatsapp_groups_favorite_folder_id",
        ),
    ):
        if table_name not in existing_tables:
            continue
        existing_cols = (
            {c["name"] for c in inspector.get_columns(table_name)}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {idx["name"] for idx in inspector.get_indexes(table_name)}
            if inspector is not None
            else set()
        )
        if "favorite_folder_id" not in existing_cols:
            op.add_column(
                table_name,
                sa.Column("favorite_folder_id", sa.Uuid(), nullable=True),
            )
        if idx_name not in existing_indexes:
            op.create_index(op.f(idx_name), table_name, ["favorite_folder_id"], unique=False)
        if dialect_name != "sqlite" or not is_online:
            existing_fks = (
                {fk["name"] for fk in inspector.get_foreign_keys(table_name)}
                if inspector is not None
                else set()
            )
            if fk_name not in existing_fks:
                op.create_foreign_key(
                    fk_name,
                    table_name,
                    "conversa_favorite_folders",
                    ["favorite_folder_id"],
                    ["id"],
                    ondelete="SET NULL",
                )


def downgrade() -> None:
    bind = op.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "postgresql")
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {
            "conversa_favorite_folders",
            "conversa_contacts",
            "conversa_whatsapp_groups",
        }
    )

    for table_name, idx_name, fk_name in (
        (
            "conversa_whatsapp_groups",
            "ix_conversa_whatsapp_groups_favorite_folder_id",
            "fk_conversa_whatsapp_groups_favorite_folder_id",
        ),
        (
            "conversa_contacts",
            "ix_conversa_contacts_favorite_folder_id",
            "fk_conversa_contacts_favorite_folder_id",
        ),
    ):
        if table_name not in existing_tables:
            continue
        existing_cols = (
            {c["name"] for c in inspector.get_columns(table_name)}
            if inspector is not None
            else {"favorite_folder_id"}
        )
        existing_indexes = (
            {idx["name"] for idx in inspector.get_indexes(table_name)}
            if inspector is not None
            else {idx_name}
        )
        if dialect_name != "sqlite" or not is_online:
            existing_fks = (
                {fk["name"] for fk in inspector.get_foreign_keys(table_name)}
                if inspector is not None
                else {fk_name}
            )
            if fk_name in existing_fks:
                op.drop_constraint(fk_name, table_name, type_="foreignkey")
        if idx_name in existing_indexes:
            op.drop_index(op.f(idx_name), table_name=table_name)
        if "favorite_folder_id" in existing_cols:
            op.drop_column(table_name, "favorite_folder_id")

    if "conversa_favorite_folders" in existing_tables:
        op.drop_index(
            op.f("ix_conversa_favorite_folders_target_type"),
            table_name="conversa_favorite_folders",
        )
        op.drop_index(
            op.f("ix_conversa_favorite_folders_workspace_id"),
            table_name="conversa_favorite_folders",
        )
        op.drop_table("conversa_favorite_folders")
