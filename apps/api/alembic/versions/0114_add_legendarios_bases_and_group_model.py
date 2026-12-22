"""Migração Alembic 0114 — Bases 1:N e vínculo de grupo para Legendários.

Revision ID: 0114_add_legendarios_bases_and_group_model
Revises: 0113_add_wave2_suprimentos_legacy_and_rfo_followups
Create Date: 2026-12-22 17:30:00.000000
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0114_add_legendarios_bases_and_group_model"
down_revision: str | Sequence[str] | None = "0113_add_wave2_suprimentos_legacy_and_rfo_followups"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BASE_TABLE = "legendarios_bases"
_SCOPED_REQUIRED_TABLES = (
    "legendarios_eventos",
    "legendarios_presencas",
    "legendarios_patches",
    "legendarios_formularios",
    "legendarios_missoes",
    "legendarios_configuracoes",
)
_ALL_BASE_COLUMN_TABLES = ("legendarios_profiles", *_SCOPED_REQUIRED_TABLES)


def _get_inspector() -> tuple[sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return inspector, existing_tables


def _table_columns(inspector: sa.Inspector | None, table_name: str) -> set[str]:
    if inspector is None:
        return set()
    return {c["name"] for c in inspector.get_columns(table_name)}


def _unique_names(inspector: sa.Inspector | None, table_name: str) -> set[str]:
    if inspector is None:
        return set()
    return {c["name"] for c in inspector.get_unique_constraints(table_name) if c.get("name")}


def _index_names(inspector: sa.Inspector | None, table_name: str) -> set[str]:
    if inspector is None:
        return set()
    return {i["name"] for i in inspector.get_indexes(table_name) if i.get("name")}


def _ensure_backfill_base_per_workspace() -> None:
    bind = op.get_bind()
    ws_ids: set[uuid.UUID] = set()
    for table_name in _ALL_BASE_COLUMN_TABLES:
        tbl = sa.table(table_name, sa.column("workspace_id", sa.Uuid(as_uuid=True)))
        rows = bind.execute(sa.select(sa.distinct(tbl.c.workspace_id))).fetchall()
        for row in rows:
            if row[0] is not None:
                val = row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0]))
                ws_ids.add(val)

    base_tbl = sa.table(
        _BASE_TABLE,
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("workspace_id", sa.Uuid(as_uuid=True)),
        sa.column("nome", sa.String()),
        sa.column("slug", sa.String()),
        sa.column("domains", sa.JSON()),
        sa.column("ativo", sa.Boolean()),
        sa.column("is_default", sa.Boolean()),
    )

    for ws_id in ws_ids:
        existing_base = bind.execute(
            sa.select(base_tbl.c.id)
            .where(base_tbl.c.workspace_id == sa.bindparam("ws_id", type_=sa.Uuid(as_uuid=True)))
            .order_by(base_tbl.c.is_default.desc())
            .limit(1),
            {"ws_id": ws_id},
        ).scalar()
        if existing_base is None:
            existing_base = uuid.uuid4()
            bind.execute(
                base_tbl.insert(),
                {
                    "id": existing_base,
                    "workspace_id": ws_id,
                    "nome": "Vale das Mesas",
                    "slug": "valedasmesas",
                    "domains": [],
                    "ativo": True,
                    "is_default": True,
                },
            )
        elif not isinstance(existing_base, uuid.UUID):
            existing_base = uuid.UUID(str(existing_base))

        for table_name in _ALL_BASE_COLUMN_TABLES:
            target_tbl = sa.table(
                table_name,
                sa.column("workspace_id", sa.Uuid(as_uuid=True)),
                sa.column("base_id", sa.Uuid(as_uuid=True)),
            )
            bind.execute(
                target_tbl.update()
                .where(
                    target_tbl.c.workspace_id == sa.bindparam("ws_id", type_=sa.Uuid(as_uuid=True)),
                    target_tbl.c.base_id.is_(None),
                )
                .values(base_id=sa.bindparam("base_id", type_=sa.Uuid(as_uuid=True))),
                {"base_id": existing_base, "ws_id": ws_id},
            )


def upgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or _BASE_TABLE not in existing_tables:
        op.create_table(
            _BASE_TABLE,
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("nome", sa.String(length=180), nullable=False),
            sa.Column("slug", sa.String(length=120), nullable=False),
            sa.Column("cidade", sa.String(length=120), nullable=True),
            sa.Column("uf", sa.String(length=2), nullable=True),
            sa.Column("descricao", sa.Text(), nullable=True),
            sa.Column("domains", sa.JSON(), nullable=False),
            sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.UniqueConstraint("workspace_id", "slug", name="uq_legendarios_bases_ws_slug"),
        )
        op.create_index("ix_legendarios_bases_workspace_id", _BASE_TABLE, ["workspace_id"])
        op.create_index("ix_legendarios_bases_ws_active", _BASE_TABLE, ["workspace_id", "ativo"])

    inspector, existing_tables = _get_inspector()

    for table_name in _ALL_BASE_COLUMN_TABLES:
        if inspector is not None and table_name not in existing_tables:
            continue
        cols = _table_columns(inspector, table_name)
        ondelete = "SET NULL" if table_name == "legendarios_profiles" else "CASCADE"
        if "base_id" not in cols:
            with op.batch_alter_table(table_name) as batch_op:
                batch_op.add_column(
                    sa.Column(
                        "base_id",
                        sa.Uuid(as_uuid=True),
                        sa.ForeignKey(f"{_BASE_TABLE}.id", ondelete=ondelete),
                        nullable=True,
                    )
                )
        idx_name = f"ix_{table_name}_base_id"
        if inspector is None or idx_name not in _index_names(inspector, table_name):
            op.create_index(idx_name, table_name, ["base_id"])

    if inspector is not None:
        _ensure_backfill_base_per_workspace()

    inspector, existing_tables = _get_inspector()
    for table_name in _SCOPED_REQUIRED_TABLES:
        if inspector is not None and table_name not in existing_tables:
            continue
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.alter_column("base_id", existing_type=sa.Uuid(as_uuid=True), nullable=False)

    # Atualiza constraints únicas e índices de eventos, patches, formulários e configurações
    if inspector is None or "legendarios_eventos" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_eventos")
        indexes = _index_names(inspector, "legendarios_eventos")
        with op.batch_alter_table("legendarios_eventos") as batch_op:
            if inspector is None or "uq_legendarios_eventos_ws_slug" in uniques:
                batch_op.drop_constraint("uq_legendarios_eventos_ws_slug", type_="unique")
            if inspector is None or "ix_legendarios_eventos_ws_tipo" in indexes:
                batch_op.drop_index("ix_legendarios_eventos_ws_tipo")
            if inspector is None or "ix_legendarios_eventos_ws_num_top" in indexes:
                batch_op.drop_index("ix_legendarios_eventos_ws_num_top")
            if inspector is None or "uq_legendarios_eventos_base_slug" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_eventos_base_slug",
                    ["workspace_id", "base_id", "slug"],
                )
            if inspector is None or "ix_legendarios_eventos_base_tipo" not in indexes:
                batch_op.create_index("ix_legendarios_eventos_base_tipo", ["base_id", "tipo"])
            if inspector is None or "ix_legendarios_eventos_base_num_top" not in indexes:
                batch_op.create_index(
                    "ix_legendarios_eventos_base_num_top", ["base_id", "numero_top"]
                )

    if inspector is None or "legendarios_patches" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_patches")
        with op.batch_alter_table("legendarios_patches") as batch_op:
            if inspector is None or "uq_legendarios_patches_ws_nome" in uniques:
                batch_op.drop_constraint("uq_legendarios_patches_ws_nome", type_="unique")
            if inspector is None or "uq_legendarios_patches_base_nome" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_patches_base_nome",
                    ["workspace_id", "base_id", "nome_normalizado"],
                )

    if inspector is None or "legendarios_formularios" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_formularios")
        with op.batch_alter_table("legendarios_formularios") as batch_op:
            if inspector is None or "uq_legendarios_formularios_ws_slug" in uniques:
                batch_op.drop_constraint("uq_legendarios_formularios_ws_slug", type_="unique")
            if inspector is None or "uq_legendarios_formularios_base_slug" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_formularios_base_slug",
                    ["workspace_id", "base_id", "slug"],
                )

    if inspector is None or "legendarios_configuracoes" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_configuracoes")
        with op.batch_alter_table("legendarios_configuracoes") as batch_op:
            if inspector is None or "uq_legendarios_config_ws_chave" in uniques:
                batch_op.drop_constraint("uq_legendarios_config_ws_chave", type_="unique")
            if inspector is None or "uq_legendarios_config_base_chave" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_config_base_chave",
                    ["workspace_id", "base_id", "chave"],
                )


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or "legendarios_configuracoes" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_configuracoes")
        with op.batch_alter_table("legendarios_configuracoes") as batch_op:
            if inspector is None or "uq_legendarios_config_base_chave" in uniques:
                batch_op.drop_constraint("uq_legendarios_config_base_chave", type_="unique")
            if inspector is None or "uq_legendarios_config_ws_chave" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_config_ws_chave", ["workspace_id", "chave"]
                )

    if inspector is None or "legendarios_formularios" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_formularios")
        with op.batch_alter_table("legendarios_formularios") as batch_op:
            if inspector is None or "uq_legendarios_formularios_base_slug" in uniques:
                batch_op.drop_constraint("uq_legendarios_formularios_base_slug", type_="unique")
            if inspector is None or "uq_legendarios_formularios_ws_slug" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_formularios_ws_slug", ["workspace_id", "slug"]
                )

    if inspector is None or "legendarios_patches" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_patches")
        with op.batch_alter_table("legendarios_patches") as batch_op:
            if inspector is None or "uq_legendarios_patches_base_nome" in uniques:
                batch_op.drop_constraint("uq_legendarios_patches_base_nome", type_="unique")
            if inspector is None or "uq_legendarios_patches_ws_nome" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_patches_ws_nome", ["workspace_id", "nome_normalizado"]
                )

    if inspector is None or "legendarios_eventos" in existing_tables:
        uniques = _unique_names(inspector, "legendarios_eventos")
        indexes = _index_names(inspector, "legendarios_eventos")
        with op.batch_alter_table("legendarios_eventos") as batch_op:
            if inspector is None or "uq_legendarios_eventos_base_slug" in uniques:
                batch_op.drop_constraint("uq_legendarios_eventos_base_slug", type_="unique")
            if inspector is None or "ix_legendarios_eventos_base_tipo" in indexes:
                batch_op.drop_index("ix_legendarios_eventos_base_tipo")
            if inspector is None or "ix_legendarios_eventos_base_num_top" in indexes:
                batch_op.drop_index("ix_legendarios_eventos_base_num_top")
            if inspector is None or "uq_legendarios_eventos_ws_slug" not in uniques:
                batch_op.create_unique_constraint(
                    "uq_legendarios_eventos_ws_slug", ["workspace_id", "slug"]
                )
            if inspector is None or "ix_legendarios_eventos_ws_tipo" not in indexes:
                batch_op.create_index("ix_legendarios_eventos_ws_tipo", ["workspace_id", "tipo"])
            if inspector is None or "ix_legendarios_eventos_ws_num_top" not in indexes:
                batch_op.create_index(
                    "ix_legendarios_eventos_ws_num_top", ["workspace_id", "numero_top"]
                )

    for table_name in reversed(_ALL_BASE_COLUMN_TABLES):
        if inspector is not None and table_name not in existing_tables:
            continue
        cols = _table_columns(inspector, table_name)
        idx_name = f"ix_{table_name}_base_id"
        if inspector is None or idx_name in _index_names(inspector, table_name):
            op.drop_index(idx_name, table_name=table_name)
        if inspector is None or "base_id" in cols:
            with op.batch_alter_table(table_name) as batch_op:
                batch_op.drop_column("base_id")

    if inspector is None or _BASE_TABLE in existing_tables:
        indexes = _index_names(inspector, _BASE_TABLE)
        if inspector is None or "ix_legendarios_bases_ws_active" in indexes:
            op.drop_index("ix_legendarios_bases_ws_active", table_name=_BASE_TABLE)
        if inspector is None or "ix_legendarios_bases_workspace_id" in indexes:
            op.drop_index("ix_legendarios_bases_workspace_id", table_name=_BASE_TABLE)
        op.drop_table(_BASE_TABLE)
