"""Migração Alembic 0118 — Tabelas da fatia vertical RDO (Gestão de Obras e Relatório Diário de Obra).

Revision ID: 0118_create_rdo_slice_tables
Revises: 0117_unaccent_and_uppercase_pessoas
Create Date: 2026-12-24 05:45:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0118_create_rdo_slice_tables"
down_revision: str | Sequence[str] | None = "0117_unaccent_and_uppercase_pessoas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _get_inspector() -> sa.Inspector | None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    if not is_online:
        return None
    return sa.inspect(bind)


def _existing_tables(inspector: sa.Inspector | None) -> set[str] | None:
    if inspector is None:
        return None
    return set(inspector.get_table_names())


def _create_index_if_missing(
    inspector: sa.Inspector | None,
    name: str,
    table_name: str,
    columns: list[str],
    *,
    unique: bool = False,
) -> None:
    if inspector is not None:
        existing_idx = {idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")}
        if name in existing_idx:
            return
    op.create_index(name, table_name, columns, unique=unique)


def _base_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    inspector = _get_inspector()
    existing = _existing_tables(inspector)

    # 1. rdo_obras
    if existing is None or "rdo_obras" not in existing:
        op.create_table(
            "rdo_obras",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("nome", sa.String(length=255), nullable=False),
            sa.Column("codigo_projeto", sa.String(length=120), nullable=True),
            sa.Column("eps", sa.String(length=120), nullable=True),
            sa.Column("codigo_deposito", sa.String(length=120), nullable=True),
            sa.Column("ticket_padrao", sa.String(length=120), nullable=True),
            sa.Column("ativa", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("data_inicio", sa.String(length=30), nullable=True),
            sa.Column("data_inicio_manual", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("data_termino", sa.String(length=30), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_obras"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_obras_id", "rdo_obras", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_obras_workspace_id", "rdo_obras", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_obras_legacy_id", "rdo_obras", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_obras_ws_legacy_id", "rdo_obras", ["workspace_id", "legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_obras_ws_ativa", "rdo_obras", ["workspace_id", "ativa"])

    # 2. rdo_user_profiles
    if existing is None or "rdo_user_profiles" not in existing:
        op.create_table(
            "rdo_user_profiles",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_usuario_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_pessoa_id", sa.BigInteger(), nullable=True),
            sa.Column("perfil", sa.String(length=30), server_default=sa.text("'prestador'"), nullable=False),
            sa.Column("login_alias", sa.String(length=160), nullable=True),
            sa.Column("apelido_rdo", sa.String(length=180), nullable=True),
            sa.Column("preco_cto", sa.Float(), nullable=True),
            sa.Column("preco_sp", sa.Float(), nullable=True),
            sa.Column("preco_lr", sa.Float(), nullable=True),
            sa.Column("preco_fusao", sa.Float(), nullable=True),
            sa.Column("preco_metro_lancamento", sa.Float(), nullable=True),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_user_profiles"),
            sa.UniqueConstraint("workspace_id", "user_id", name="uq_rdo_user_profiles_ws_user"),
            sa.UniqueConstraint("workspace_id", "login_alias", name="uq_rdo_user_profiles_ws_login_alias"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_id", "rdo_user_profiles", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_workspace_id", "rdo_user_profiles", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_user_id", "rdo_user_profiles", ["user_id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_person_id", "rdo_user_profiles", ["person_id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_legacy_usuario_id", "rdo_user_profiles", ["legacy_usuario_id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_legacy_pessoa_id", "rdo_user_profiles", ["legacy_pessoa_id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_ws_perfil", "rdo_user_profiles", ["workspace_id", "perfil"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_ws_legacy_usuario", "rdo_user_profiles", ["workspace_id", "legacy_usuario_id"])
    _create_index_if_missing(inspector, "ix_rdo_user_profiles_ws_legacy_pessoa", "rdo_user_profiles", ["workspace_id", "legacy_pessoa_id"])

    # 3. rdo_pessoa_obras
    if existing is None or "rdo_pessoa_obras" not in existing:
        op.create_table(
            "rdo_pessoa_obras",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("profile_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["profile_id"], ["rdo_user_profiles.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_pessoa_obras"),
            sa.UniqueConstraint("obra_id", "profile_id", name="uq_rdo_pessoa_obras_obra_profile"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obras_id", "rdo_pessoa_obras", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obras_workspace_id", "rdo_pessoa_obras", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obras_obra_id", "rdo_pessoa_obras", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obras_profile_id", "rdo_pessoa_obras", ["profile_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obras_legacy_id", "rdo_pessoa_obras", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obras_ws_legacy_id", "rdo_pessoa_obras", ["workspace_id", "legacy_id"])

    # 4. rdo_pessoa_obra_grupos
    if existing is None or "rdo_pessoa_obra_grupos" not in existing:
        op.create_table(
            "rdo_pessoa_obra_grupos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("profile_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("secao", sa.String(length=30), nullable=False),
            sa.Column("group_jid", sa.String(length=180), nullable=False),
            sa.Column("group_name", sa.String(length=255), nullable=False),
            sa.Column("instance_name", sa.String(length=120), nullable=True),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["profile_id"], ["rdo_user_profiles.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_pessoa_obra_grupos"),
            sa.UniqueConstraint("profile_id", "obra_id", "secao", "group_jid", name="uq_rdo_pessoa_obra_grupos_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obra_grupos_id", "rdo_pessoa_obra_grupos", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obra_grupos_workspace_id", "rdo_pessoa_obra_grupos", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obra_grupos_obra_id", "rdo_pessoa_obra_grupos", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obra_grupos_profile_id", "rdo_pessoa_obra_grupos", ["profile_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obra_grupos_legacy_id", "rdo_pessoa_obra_grupos", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_pessoa_obra_grupos_ws_legacy_id", "rdo_pessoa_obra_grupos", ["workspace_id", "legacy_id"])

    # 5. rdo_materiais_mestre
    if existing is None or "rdo_materiais_mestre" not in existing:
        op.create_table(
            "rdo_materiais_mestre",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=False),
            sa.Column("descricao", sa.String(length=500), nullable=False),
            sa.Column("unidade", sa.String(length=30), server_default=sa.text("'UND'"), nullable=False),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("suprimentos_material_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["suprimentos_material_id"], ["suprimentos_materials.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_materiais_mestre"),
            sa.UniqueConstraint("workspace_id", "codigo_sap", name="uq_rdo_materiais_mestre_ws_sap"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_materiais_mestre_id", "rdo_materiais_mestre", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_mestre_workspace_id", "rdo_materiais_mestre", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_mestre_suprimentos_material_id", "rdo_materiais_mestre", ["suprimentos_material_id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_mestre_legacy_id", "rdo_materiais_mestre", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_mestre_ws_legacy_id", "rdo_materiais_mestre", ["workspace_id", "legacy_id"])

    # 6. rdo_materiais_grade
    if existing is None or "rdo_materiais_grade" not in existing:
        op.create_table(
            "rdo_materiais_grade",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("tipo", sa.String(length=30), nullable=False),
            sa.Column("ordem", sa.Integer(), nullable=False),
            sa.Column("excel_row", sa.Integer(), nullable=False),
            sa.Column("col_qtd", sa.String(length=20), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=False),
            sa.Column("descricao", sa.String(length=500), nullable=False),
            sa.Column("unidade", sa.String(length=30), server_default=sa.text("'UND'"), nullable=False),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_materiais_grade"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_materiais_grade_id", "rdo_materiais_grade", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_grade_workspace_id", "rdo_materiais_grade", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_grade_material_mestre_id", "rdo_materiais_grade", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_grade_legacy_id", "rdo_materiais_grade", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_grade_ws_tipo_ordem", "rdo_materiais_grade", ["workspace_id", "tipo", "ordem"])
    _create_index_if_missing(inspector, "ix_rdo_materiais_grade_ws_legacy_id", "rdo_materiais_grade", ["workspace_id", "legacy_id"])

    # 7. rdo_servicos_mestre
    if existing is None or "rdo_servicos_mestre" not in existing:
        op.create_table(
            "rdo_servicos_mestre",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo_lpu", sa.String(length=80), nullable=False),
            sa.Column("descricao", sa.String(length=500), nullable=False),
            sa.Column("unidade", sa.String(length=30), server_default=sa.text("'UND'"), nullable=False),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("suprimentos_service_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["suprimentos_service_id"], ["suprimentos_services.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_servicos_mestre"),
            sa.UniqueConstraint("workspace_id", "codigo_lpu", name="uq_rdo_servicos_mestre_ws_lpu"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_servicos_mestre_id", "rdo_servicos_mestre", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_mestre_workspace_id", "rdo_servicos_mestre", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_mestre_suprimentos_service_id", "rdo_servicos_mestre", ["suprimentos_service_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_mestre_legacy_id", "rdo_servicos_mestre", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_mestre_ws_legacy_id", "rdo_servicos_mestre", ["workspace_id", "legacy_id"])

    # 8. rdo_servicos_grade
    if existing is None or "rdo_servicos_grade" not in existing:
        op.create_table(
            "rdo_servicos_grade",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("tipo", sa.String(length=30), nullable=False),
            sa.Column("ordem", sa.Integer(), nullable=False),
            sa.Column("excel_row", sa.Integer(), nullable=False),
            sa.Column("col_qtd", sa.String(length=20), nullable=False),
            sa.Column("lpu", sa.String(length=80), nullable=True),
            sa.Column("descricao", sa.String(length=500), nullable=False),
            sa.Column("unidade", sa.String(length=30), nullable=False),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_servicos_grade"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_id", "rdo_servicos_grade", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_workspace_id", "rdo_servicos_grade", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_servico_mestre_id", "rdo_servicos_grade", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_legacy_id", "rdo_servicos_grade", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_ws_tipo_ordem", "rdo_servicos_grade", ["workspace_id", "tipo", "ordem"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_ws_legacy_id", "rdo_servicos_grade", ["workspace_id", "legacy_id"])

    # 9. rdo_servicos_grade_materiais
    if existing is None or "rdo_servicos_grade_materiais" not in existing:
        op.create_table(
            "rdo_servicos_grade_materiais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("servico_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=False),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ordem", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_id"], ["rdo_servicos_grade.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_servicos_grade_materiais"),
            sa.UniqueConstraint("servico_id", "codigo_sap", name="uq_rdo_servicos_grade_mat_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_materiais_id", "rdo_servicos_grade_materiais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_materiais_workspace_id", "rdo_servicos_grade_materiais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_materiais_servico_id", "rdo_servicos_grade_materiais", ["servico_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_materiais_material_mestre_id", "rdo_servicos_grade_materiais", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_materiais_legacy_id", "rdo_servicos_grade_materiais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_servicos_grade_mat_ws_legacy_id", "rdo_servicos_grade_materiais", ["workspace_id", "legacy_id"])

    # 10. rdo_tipos_cabo
    if existing is None or "rdo_tipos_cabo" not in existing:
        op.create_table(
            "rdo_tipos_cabo",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("nome", sa.String(length=180), nullable=False),
            sa.Column("categoria", sa.String(length=60), nullable=True),
            sa.Column("servico_lpu", sa.String(length=80), nullable=True),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_tipos_cabo"),
            sa.UniqueConstraint("workspace_id", "nome", name="uq_rdo_tipos_cabo_ws_nome"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_id", "rdo_tipos_cabo", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_workspace_id", "rdo_tipos_cabo", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_servico_mestre_id", "rdo_tipos_cabo", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_legacy_id", "rdo_tipos_cabo", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_ws_legacy_id", "rdo_tipos_cabo", ["workspace_id", "legacy_id"])

    # 11. rdo_tipos_cabo_materiais
    if existing is None or "rdo_tipos_cabo_materiais" not in existing:
        op.create_table(
            "rdo_tipos_cabo_materiais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("tipo_cabo_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=False),
            sa.Column("ordem", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["tipo_cabo_id"], ["rdo_tipos_cabo.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_tipos_cabo_materiais"),
            sa.UniqueConstraint("tipo_cabo_id", "codigo_sap", name="uq_rdo_tipos_cabo_mat_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_materiais_id", "rdo_tipos_cabo_materiais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_materiais_workspace_id", "rdo_tipos_cabo_materiais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_materiais_tipo_cabo_id", "rdo_tipos_cabo_materiais", ["tipo_cabo_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_materiais_material_mestre_id", "rdo_tipos_cabo_materiais", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_materiais_legacy_id", "rdo_tipos_cabo_materiais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_tipos_cabo_mat_ws_legacy_id", "rdo_tipos_cabo_materiais", ["workspace_id", "legacy_id"])

    # 12. rdo_lotes_cabo
    if existing is None or "rdo_lotes_cabo" not in existing:
        op.create_table(
            "rdo_lotes_cabo",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("lote", sa.String(length=120), nullable=False),
            sa.Column("tipo_cabo_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["tipo_cabo_id"], ["rdo_tipos_cabo.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_lotes_cabo"),
            sa.UniqueConstraint("workspace_id", "lote", name="uq_rdo_lotes_cabo_ws_lote"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_lotes_cabo_id", "rdo_lotes_cabo", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_lotes_cabo_workspace_id", "rdo_lotes_cabo", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_lotes_cabo_tipo_cabo_id", "rdo_lotes_cabo", ["tipo_cabo_id"])
    _create_index_if_missing(inspector, "ix_rdo_lotes_cabo_legacy_id", "rdo_lotes_cabo", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_lotes_cabo_ws_legacy_id", "rdo_lotes_cabo", ["workspace_id", "legacy_id"])

    # 13. rdo_kits_fusao
    if existing is None or "rdo_kits_fusao" not in existing:
        op.create_table(
            "rdo_kits_fusao",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("elemento", sa.String(length=120), nullable=False),
            sa.Column("categoria", sa.String(length=60), server_default=sa.text("'CTO'"), nullable=False),
            sa.Column("servico_lpu", sa.String(length=80), nullable=True),
            sa.Column("qtd_servico", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_kits_fusao"),
            sa.UniqueConstraint("workspace_id", "elemento", name="uq_rdo_kits_fusao_ws_elemento"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_id", "rdo_kits_fusao", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_workspace_id", "rdo_kits_fusao", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_servico_mestre_id", "rdo_kits_fusao", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_legacy_id", "rdo_kits_fusao", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_ws_legacy_id", "rdo_kits_fusao", ["workspace_id", "legacy_id"])

    # 14. rdo_kits_fusao_materiais
    if existing is None or "rdo_kits_fusao_materiais" not in existing:
        op.create_table(
            "rdo_kits_fusao_materiais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("kit_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=False),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ordem", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["kit_id"], ["rdo_kits_fusao.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_kits_fusao_materiais"),
            sa.UniqueConstraint("kit_id", "codigo_sap", name="uq_rdo_kits_fusao_mat_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_materiais_id", "rdo_kits_fusao_materiais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_materiais_workspace_id", "rdo_kits_fusao_materiais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_materiais_kit_id", "rdo_kits_fusao_materiais", ["kit_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_materiais_material_mestre_id", "rdo_kits_fusao_materiais", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_materiais_legacy_id", "rdo_kits_fusao_materiais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_mat_ws_legacy_id", "rdo_kits_fusao_materiais", ["workspace_id", "legacy_id"])

    # 15. rdo_kits_fusao_servicos
    if existing is None or "rdo_kits_fusao_servicos" not in existing:
        op.create_table(
            "rdo_kits_fusao_servicos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("kit_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("servico_lpu", sa.String(length=80), nullable=False),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ordem", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["kit_id"], ["rdo_kits_fusao.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_kits_fusao_servicos"),
            sa.UniqueConstraint("kit_id", "servico_lpu", name="uq_rdo_kits_fusao_svc_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_servicos_id", "rdo_kits_fusao_servicos", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_servicos_workspace_id", "rdo_kits_fusao_servicos", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_servicos_kit_id", "rdo_kits_fusao_servicos", ["kit_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_servicos_servico_mestre_id", "rdo_kits_fusao_servicos", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_servicos_legacy_id", "rdo_kits_fusao_servicos", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_fusao_svc_ws_legacy_id", "rdo_kits_fusao_servicos", ["workspace_id", "legacy_id"])

    # 16. rdo_kits_lancamento
    if existing is None or "rdo_kits_lancamento" not in existing:
        op.create_table(
            "rdo_kits_lancamento",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("elemento", sa.String(length=120), nullable=False),
            sa.Column("categoria", sa.String(length=60), server_default=sa.text("'CABO'"), nullable=False),
            sa.Column("vao_metros", sa.Float(), server_default=sa.text("40.0"), nullable=False),
            sa.Column("servico_lpu", sa.String(length=80), nullable=True),
            sa.Column("qtd_servico", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_kits_lancamento"),
            sa.UniqueConstraint("workspace_id", "elemento", name="uq_rdo_kits_lancamento_ws_elemento"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_id", "rdo_kits_lancamento", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_workspace_id", "rdo_kits_lancamento", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_servico_mestre_id", "rdo_kits_lancamento", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_legacy_id", "rdo_kits_lancamento", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_ws_legacy_id", "rdo_kits_lancamento", ["workspace_id", "legacy_id"])

    # 17. rdo_kits_lancamento_materiais
    if existing is None or "rdo_kits_lancamento_materiais" not in existing:
        op.create_table(
            "rdo_kits_lancamento_materiais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("kit_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=False),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ordem", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("considera_vao", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["kit_id"], ["rdo_kits_lancamento.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_kits_lancamento_materiais"),
            sa.UniqueConstraint("kit_id", "codigo_sap", name="uq_rdo_kits_lancamento_mat_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_materiais_id", "rdo_kits_lancamento_materiais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_materiais_workspace_id", "rdo_kits_lancamento_materiais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_materiais_kit_id", "rdo_kits_lancamento_materiais", ["kit_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_materiais_material_mestre_id", "rdo_kits_lancamento_materiais", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_materiais_legacy_id", "rdo_kits_lancamento_materiais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_mat_ws_legacy_id", "rdo_kits_lancamento_materiais", ["workspace_id", "legacy_id"])

    # 18. rdo_kits_lancamento_servicos
    if existing is None or "rdo_kits_lancamento_servicos" not in existing:
        op.create_table(
            "rdo_kits_lancamento_servicos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("kit_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("servico_lpu", sa.String(length=80), nullable=False),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("ordem", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("considera_vao", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["kit_id"], ["rdo_kits_lancamento.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_kits_lancamento_servicos"),
            sa.UniqueConstraint("kit_id", "servico_lpu", name="uq_rdo_kits_lancamento_svc_key"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_servicos_id", "rdo_kits_lancamento_servicos", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_servicos_workspace_id", "rdo_kits_lancamento_servicos", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_servicos_kit_id", "rdo_kits_lancamento_servicos", ["kit_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_servicos_servico_mestre_id", "rdo_kits_lancamento_servicos", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_servicos_legacy_id", "rdo_kits_lancamento_servicos", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_kits_lancamento_svc_ws_legacy_id", "rdo_kits_lancamento_servicos", ["workspace_id", "legacy_id"])

    # 19. rdo_projeto_elementos
    if existing is None or "rdo_projeto_elementos" not in existing:
        op.create_table(
            "rdo_projeto_elementos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo", sa.String(length=160), nullable=False),
            sa.Column("tipo", sa.String(length=60), server_default=sa.text("'CTO'"), nullable=False),
            sa.Column("observacao", sa.Text(), nullable=True),
            sa.Column("status_conferencia", sa.String(length=60), nullable=True),
            sa.Column("motivo_reprovacao", sa.Text(), nullable=True),
            sa.Column("status_atualizado_em", sa.String(length=40), nullable=True),
            sa.Column("qtd_fusoes", sa.Integer(), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_projeto_elementos"),
            sa.UniqueConstraint("obra_id", "codigo", name="uq_rdo_projeto_elementos_obra_codigo"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_id", "rdo_projeto_elementos", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_workspace_id", "rdo_projeto_elementos", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_obra_id", "rdo_projeto_elementos", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_legacy_id", "rdo_projeto_elementos", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_ws_legacy_id", "rdo_projeto_elementos", ["workspace_id", "legacy_id"])

    # 20. rdo_projeto_elementos_historico
    if existing is None or "rdo_projeto_elementos_historico" not in existing:
        op.create_table(
            "rdo_projeto_elementos_historico",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("projeto_elemento_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo", sa.String(length=160), nullable=False),
            sa.Column("acao", sa.String(length=60), server_default=sa.text("'reprovado'"), nullable=False),
            sa.Column("tipo_pendencia", sa.String(length=60), server_default=sa.text("'RECUSADO'"), nullable=False),
            sa.Column("motivo", sa.Text(), nullable=True),
            sa.Column("dias_afetados_json", sa.Text(), nullable=True),
            sa.Column("foto_ids_json", sa.Text(), nullable=True),
            sa.Column("qtd_fotos_afetadas", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("usuario_nome", sa.String(length=160), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["projeto_elemento_id"], ["rdo_projeto_elementos.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_projeto_elementos_historico"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_historico_id", "rdo_projeto_elementos_historico", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_historico_workspace_id", "rdo_projeto_elementos_historico", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_historico_obra_id", "rdo_projeto_elementos_historico", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_historico_projeto_elemento_id", "rdo_projeto_elementos_historico", ["projeto_elemento_id"])
    _create_index_if_missing(inspector, "ix_rdo_projeto_elementos_historico_legacy_id", "rdo_projeto_elementos_historico", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_proj_elem_hist_ws_legacy_id", "rdo_projeto_elementos_historico", ["workspace_id", "legacy_id"])

    # 21. rdo_mensais
    if existing is None or "rdo_mensais" not in existing:
        op.create_table(
            "rdo_mensais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("ano", sa.Integer(), nullable=False),
            sa.Column("mes", sa.Integer(), nullable=False),
            sa.Column("ticket", sa.String(length=120), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_mensais"),
            sa.UniqueConstraint("obra_id", "ano", "mes", name="uq_rdo_mensais_obra_ano_mes"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_mensais_id", "rdo_mensais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_mensais_workspace_id", "rdo_mensais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_mensais_obra_id", "rdo_mensais", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_mensais_legacy_id", "rdo_mensais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_mensais_ws_legacy_id", "rdo_mensais", ["workspace_id", "legacy_id"])

    # 22. rdo_diarios
    if existing is None or "rdo_diarios" not in existing:
        op.create_table(
            "rdo_diarios",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("rdo_mensal_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("data", sa.String(length=30), nullable=True),
            sa.Column("dia", sa.Integer(), nullable=True),
            sa.Column("sem_producao", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("motivo_sem_producao", sa.Text(), nullable=True),
            sa.Column("observacoes", sa.Text(), nullable=True),
            sa.Column("atualizado_por_user_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_mensal_id"], ["rdo_mensais.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["atualizado_por_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_diarios"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_diarios_id", "rdo_diarios", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_workspace_id", "rdo_diarios", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_obra_id", "rdo_diarios", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_rdo_mensal_id", "rdo_diarios", ["rdo_mensal_id"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_atualizado_por_user_id", "rdo_diarios", ["atualizado_por_user_id"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_legacy_id", "rdo_diarios", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_obra_data", "rdo_diarios", ["obra_id", "data"])
    _create_index_if_missing(inspector, "ix_rdo_diarios_ws_legacy_id", "rdo_diarios", ["workspace_id", "legacy_id"])

    # 23. rdo_valores
    if existing is None or "rdo_valores" not in existing:
        op.create_table(
            "rdo_valores",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("rdo_diario_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("secao", sa.String(length=60), nullable=False),
            sa.Column("codigo", sa.String(length=80), nullable=True),
            sa.Column("servico_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("descricao", sa.String(length=500), nullable=True),
            sa.Column("unidade", sa.String(length=30), nullable=True),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("excel_row", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("col_qtd", sa.String(length=20), server_default=sa.text("''"), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_diario_id"], ["rdo_diarios.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["servico_mestre_id"], ["rdo_servicos_mestre.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_valores"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_valores_id", "rdo_valores", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_valores_workspace_id", "rdo_valores", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_valores_rdo_diario_id", "rdo_valores", ["rdo_diario_id"])
    _create_index_if_missing(inspector, "ix_rdo_valores_servico_mestre_id", "rdo_valores", ["servico_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_valores_material_mestre_id", "rdo_valores", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_valores_legacy_id", "rdo_valores", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_valores_diario_secao", "rdo_valores", ["rdo_diario_id", "secao"])
    _create_index_if_missing(inspector, "ix_rdo_valores_ws_legacy_id", "rdo_valores", ["workspace_id", "legacy_id"])

    # 24. rdo_trechos
    if existing is None or "rdo_trechos" not in existing:
        op.create_table(
            "rdo_trechos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("rdo_diario_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("secao", sa.String(length=60), nullable=False),
            sa.Column("ordem_item", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("prestador_profile_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("lote_cabo_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("projeto_elemento_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("lote", sa.String(length=120), nullable=True),
            sa.Column("bobina", sa.String(length=120), nullable=True),
            sa.Column("metro_inicio", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("metro_fim", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("cx_de", sa.String(length=120), nullable=True),
            sa.Column("cx_de_num", sa.String(length=60), nullable=True),
            sa.Column("cx_ate", sa.String(length=120), nullable=True),
            sa.Column("cx_ate_num", sa.String(length=60), nullable=True),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("caixa", sa.String(length=160), nullable=True),
            sa.Column("excel_row", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("col_lado", sa.String(length=20), server_default=sa.text("''"), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_diario_id"], ["rdo_diarios.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["prestador_profile_id"], ["rdo_user_profiles.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["lote_cabo_id"], ["rdo_lotes_cabo.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["projeto_elemento_id"], ["rdo_projeto_elementos.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_trechos"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_trechos_id", "rdo_trechos", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_workspace_id", "rdo_trechos", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_rdo_diario_id", "rdo_trechos", ["rdo_diario_id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_prestador_profile_id", "rdo_trechos", ["prestador_profile_id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_lote_cabo_id", "rdo_trechos", ["lote_cabo_id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_projeto_elemento_id", "rdo_trechos", ["projeto_elemento_id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_legacy_id", "rdo_trechos", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_diario_secao", "rdo_trechos", ["rdo_diario_id", "secao"])
    _create_index_if_missing(inspector, "ix_rdo_trechos_ws_legacy_id", "rdo_trechos", ["workspace_id", "legacy_id"])

    # 25. rdo_painel_itens
    if existing is None or "rdo_painel_itens" not in existing:
        op.create_table(
            "rdo_painel_itens",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("rdo_mensal_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("excel_row", sa.Integer(), nullable=False),
            sa.Column("codigo_sap", sa.String(length=80), nullable=True),
            sa.Column("descricao", sa.String(length=500), nullable=True),
            sa.Column("orcado", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("e1", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("e2", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("e3", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("e4", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("t_sai1", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("t_sai2", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("t_ent1", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("t_ent2", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("dev", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("observacao", sa.Text(), nullable=True),
            sa.Column("material_mestre_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_mensal_id"], ["rdo_mensais.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["material_mestre_id"], ["rdo_materiais_mestre.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_painel_itens"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_id", "rdo_painel_itens", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_workspace_id", "rdo_painel_itens", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_obra_id", "rdo_painel_itens", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_rdo_mensal_id", "rdo_painel_itens", ["rdo_mensal_id"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_material_mestre_id", "rdo_painel_itens", ["material_mestre_id"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_legacy_id", "rdo_painel_itens", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_obra_row", "rdo_painel_itens", ["obra_id", "excel_row"])
    _create_index_if_missing(inspector, "ix_rdo_painel_itens_ws_legacy_id", "rdo_painel_itens", ["workspace_id", "legacy_id"])

    # 26. rdo_documentos_fiscais
    if existing is None or "rdo_documentos_fiscais" not in existing:
        op.create_table(
            "rdo_documentos_fiscais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("rdo_mensal_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("numero_documento", sa.String(length=160), nullable=False),
            sa.Column("tipo", sa.String(length=30), server_default=sa.text("'E1'"), nullable=False),
            sa.Column("data_documento", sa.String(length=30), nullable=True),
            sa.Column("fornecedor", sa.String(length=255), nullable=True),
            sa.Column("observacao", sa.Text(), nullable=True),
            sa.Column("stored_file_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_mensal_id"], ["rdo_mensais.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["stored_file_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_documentos_fiscais"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_id", "rdo_documentos_fiscais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_workspace_id", "rdo_documentos_fiscais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_obra_id", "rdo_documentos_fiscais", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_rdo_mensal_id", "rdo_documentos_fiscais", ["rdo_mensal_id"])
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_stored_file_id", "rdo_documentos_fiscais", ["stored_file_id"])
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_legacy_id", "rdo_documentos_fiscais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_documentos_fiscais_ws_legacy_id", "rdo_documentos_fiscais", ["workspace_id", "legacy_id"])

    # 27. rdo_movimentacoes_materiais
    if existing is None or "rdo_movimentacoes_materiais" not in existing:
        op.create_table(
            "rdo_movimentacoes_materiais",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("painel_item_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("rdo_mensal_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("documento_fiscal_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("tipo", sa.String(length=30), server_default=sa.text("'E1'"), nullable=False),
            sa.Column("quantidade", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("documento", sa.String(length=160), nullable=False),
            sa.Column("data_movimentacao", sa.String(length=30), nullable=True),
            sa.Column("observacao", sa.Text(), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["painel_item_id"], ["rdo_painel_itens.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_mensal_id"], ["rdo_mensais.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["documento_fiscal_id"], ["rdo_documentos_fiscais.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_movimentacoes_materiais"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_id", "rdo_movimentacoes_materiais", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_workspace_id", "rdo_movimentacoes_materiais", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_obra_id", "rdo_movimentacoes_materiais", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_painel_item_id", "rdo_movimentacoes_materiais", ["painel_item_id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_rdo_mensal_id", "rdo_movimentacoes_materiais", ["rdo_mensal_id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_documento_fiscal_id", "rdo_movimentacoes_materiais", ["documento_fiscal_id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_materiais_legacy_id", "rdo_movimentacoes_materiais", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_movimentacoes_mat_ws_legacy_id", "rdo_movimentacoes_materiais", ["workspace_id", "legacy_id"])

    # 28. rdo_whatsapp_importacoes
    if existing is None or "rdo_whatsapp_importacoes" not in existing:
        op.create_table(
            "rdo_whatsapp_importacoes",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("prestador_profile_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("arquivo_zip_nome", sa.String(length=255), nullable=False),
            sa.Column("data_importacao", sa.String(length=40), nullable=True),
            sa.Column("data_inicio_msg", sa.String(length=40), nullable=True),
            sa.Column("data_fim_msg", sa.String(length=40), nullable=True),
            sa.Column("total_fotos_extraidas", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("total_fotos_novas", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("total_fotos_duplicadas", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("total_fotos_lixeira_ignoradas", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("origem", sa.String(length=40), nullable=True),
            sa.Column("group_jid", sa.String(length=180), nullable=True),
            sa.Column("secao", sa.String(length=30), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["prestador_profile_id"], ["rdo_user_profiles.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_whatsapp_importacoes"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_whatsapp_importacoes_id", "rdo_whatsapp_importacoes", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_whatsapp_importacoes_workspace_id", "rdo_whatsapp_importacoes", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_whatsapp_importacoes_obra_id", "rdo_whatsapp_importacoes", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_whatsapp_importacoes_prestador_profile_id", "rdo_whatsapp_importacoes", ["prestador_profile_id"])
    _create_index_if_missing(inspector, "ix_rdo_whatsapp_importacoes_legacy_id", "rdo_whatsapp_importacoes", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_whatsapp_importacoes_ws_legacy_id", "rdo_whatsapp_importacoes", ["workspace_id", "legacy_id"])

    # 29. rdo_evidencias
    if existing is None or "rdo_evidencias" not in existing:
        op.create_table(
            "rdo_evidencias",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("obra_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("rdo_mensal_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("rdo_diario_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("importacao_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("stored_file_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("prestador_profile_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("lote_cabo_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("projeto_elemento_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("arquivo_nome", sa.String(length=255), nullable=False),
            sa.Column("arquivo_path_legado", sa.String(length=500), nullable=False),
            sa.Column("hash_md5", sa.String(length=64), nullable=False),
            sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
            sa.Column("data_hora", sa.String(length=40), nullable=True),
            sa.Column("data_msg", sa.String(length=20), nullable=True),
            sa.Column("hora_msg", sa.String(length=20), nullable=True),
            sa.Column("remetente", sa.String(length=255), nullable=True),
            sa.Column("mensagem", sa.Text(), nullable=True),
            sa.Column("tamanho_bytes", sa.BigInteger(), nullable=True),
            sa.Column("excluida", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("excluida_em", sa.String(length=40), nullable=True),
            sa.Column("elemento", sa.String(length=120), nullable=True),
            sa.Column("lote", sa.String(length=120), nullable=True),
            sa.Column("funcao_bobina", sa.String(length=60), nullable=True),
            sa.Column("metro", sa.Float(), nullable=True),
            sa.Column("incluir_relatorio", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("data_manual", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("nome_elemento", sa.String(length=160), nullable=True),
            sa.Column("secao", sa.String(length=30), nullable=True),
            sa.Column("origem", sa.String(length=40), nullable=True),
            sa.Column("posicao", sa.Integer(), nullable=True),
            sa.Column("qtd_fusoes", sa.Integer(), nullable=True),
            sa.Column("auto_classificada", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("wa_message_id", sa.String(length=180), nullable=True),
            sa.Column("group_jid", sa.String(length=180), nullable=True),
            sa.Column("legenda_manual", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["obra_id"], ["rdo_obras.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rdo_mensal_id"], ["rdo_mensais.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["rdo_diario_id"], ["rdo_diarios.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["importacao_id"], ["rdo_whatsapp_importacoes.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["stored_file_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["prestador_profile_id"], ["rdo_user_profiles.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["lote_cabo_id"], ["rdo_lotes_cabo.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["projeto_elemento_id"], ["rdo_projeto_elementos.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_evidencias"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_evidencias_id", "rdo_evidencias", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_workspace_id", "rdo_evidencias", ["workspace_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_obra_id", "rdo_evidencias", ["obra_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_rdo_mensal_id", "rdo_evidencias", ["rdo_mensal_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_rdo_diario_id", "rdo_evidencias", ["rdo_diario_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_importacao_id", "rdo_evidencias", ["importacao_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_stored_file_id", "rdo_evidencias", ["stored_file_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_prestador_profile_id", "rdo_evidencias", ["prestador_profile_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_lote_cabo_id", "rdo_evidencias", ["lote_cabo_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_projeto_elemento_id", "rdo_evidencias", ["projeto_elemento_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_hash_md5", "rdo_evidencias", ["hash_md5"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_checksum_sha256", "rdo_evidencias", ["checksum_sha256"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_data_msg", "rdo_evidencias", ["data_msg"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_excluida", "rdo_evidencias", ["excluida"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_secao", "rdo_evidencias", ["secao"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_wa_message_id", "rdo_evidencias", ["wa_message_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_legacy_id", "rdo_evidencias", ["legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_obra_data_excluida", "rdo_evidencias", ["obra_id", "data_msg", "excluida"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_ws_legacy_id", "rdo_evidencias", ["workspace_id", "legacy_id"])
    _create_index_if_missing(inspector, "ix_rdo_evidencias_ws_sha256", "rdo_evidencias", ["workspace_id", "checksum_sha256"])

    # 30. rdo_sync_state
    if existing is None or "rdo_sync_state" not in existing:
        op.create_table(
            "rdo_sync_state",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("last_sqlite_seq", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("summary_json", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_rdo_sync_state"),
            sa.UniqueConstraint("workspace_id", name="uq_rdo_sync_state_workspace"),
        )
    inspector = _get_inspector()
    _create_index_if_missing(inspector, "ix_rdo_sync_state_id", "rdo_sync_state", ["id"])
    _create_index_if_missing(inspector, "ix_rdo_sync_state_workspace_id", "rdo_sync_state", ["workspace_id"])


def downgrade() -> None:
    inspector = _get_inspector()
    existing = _existing_tables(inspector)
    for table_name in (
        "rdo_sync_state",
        "rdo_evidencias",
        "rdo_whatsapp_importacoes",
        "rdo_movimentacoes_materiais",
        "rdo_documentos_fiscais",
        "rdo_painel_itens",
        "rdo_trechos",
        "rdo_valores",
        "rdo_diarios",
        "rdo_mensais",
        "rdo_projeto_elementos_historico",
        "rdo_projeto_elementos",
        "rdo_kits_lancamento_servicos",
        "rdo_kits_lancamento_materiais",
        "rdo_kits_lancamento",
        "rdo_kits_fusao_servicos",
        "rdo_kits_fusao_materiais",
        "rdo_kits_fusao",
        "rdo_lotes_cabo",
        "rdo_tipos_cabo_materiais",
        "rdo_tipos_cabo",
        "rdo_servicos_grade_materiais",
        "rdo_servicos_grade",
        "rdo_servicos_mestre",
        "rdo_materiais_grade",
        "rdo_materiais_mestre",
        "rdo_pessoa_obra_grupos",
        "rdo_pessoa_obras",
        "rdo_user_profiles",
        "rdo_obras",
    ):
        if existing is None or table_name in existing:
            op.drop_table(table_name)
