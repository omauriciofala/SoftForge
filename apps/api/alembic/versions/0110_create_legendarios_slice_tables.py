"""Migração Alembic 0110 — Tabelas da fatia vertical Legendários (Vale das Mesas).

Revision ID: 0110_create_legendarios_slice_tables
Revises: 0109_add_conversa_agent_voice_call_policy
Create Date: 2026-12-20 19:20:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0110_create_legendarios_slice_tables"
down_revision: str | Sequence[str] | None = "0109_add_conversa_agent_voice_call_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _existing_tables() -> set[str] | None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    if not is_online:
        return None
    return set(sa.inspect(bind).get_table_names())


def _base_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    existing = _existing_tables()

    if existing is None or "legendarios_cidades" not in existing:
        op.create_table(
            "legendarios_cidades",
            *_base_columns(),
            sa.Column("nome", sa.String(length=120), nullable=False),
            sa.Column("uf", sa.String(length=2), nullable=False),
            sa.Column("codigo_ibge", sa.String(length=10), nullable=True),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_cidades"),
            sa.UniqueConstraint("codigo_ibge", name="uq_legendarios_cidades_codigo_ibge"),
        )
        op.create_index("ix_legendarios_cidades_id", "legendarios_cidades", ["id"])
        op.create_index("ix_legendarios_cidades_nome", "legendarios_cidades", ["nome"])
        op.create_index("ix_legendarios_cidades_uf", "legendarios_cidades", ["uf"])

    if existing is None or "legendarios_igrejas" not in existing:
        op.create_table(
            "legendarios_igrejas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("nome", sa.String(length=180), nullable=False),
            sa.Column("nome_normalizado", sa.String(length=180), nullable=False),
            sa.Column("chave_unica", sa.String(length=220), nullable=False),
            sa.Column("cidade_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["cidade_id"], ["legendarios_cidades.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_igrejas"),
            sa.UniqueConstraint("workspace_id", "chave_unica", name="uq_legendarios_igrejas_ws_chave"),
        )
        op.create_index("ix_legendarios_igrejas_id", "legendarios_igrejas", ["id"])
        op.create_index("ix_legendarios_igrejas_workspace_id", "legendarios_igrejas", ["workspace_id"])
        op.create_index("ix_legendarios_igrejas_cidade_id", "legendarios_igrejas", ["cidade_id"])
        op.create_index("ix_legendarios_igrejas_ws_nome", "legendarios_igrejas", ["workspace_id", "nome"])

    if existing is None or "legendarios_eventos" not in existing:
        op.create_table(
            "legendarios_eventos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("numero_top", sa.Integer(), nullable=True),
            sa.Column("nome", sa.String(length=255), nullable=False),
            sa.Column("slug", sa.String(length=180), nullable=False),
            sa.Column("tipo", sa.String(length=30), server_default=sa.text("'generico'"), nullable=False),
            sa.Column("sem_numero", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("recorrente", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("recorrencia_dia_semana", sa.Integer(), nullable=True),
            sa.Column("recorrencia_hora_inicio", sa.String(length=8), nullable=True),
            sa.Column("recorrencia_duracao_minutos", sa.Integer(), nullable=True),
            sa.Column("evento_pai_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("data_inicio", sa.DateTime(timezone=True), nullable=True),
            sa.Column("data_fim", sa.DateTime(timezone=True), nullable=True),
            sa.Column("data_evento", sa.DateTime(timezone=True), nullable=True),
            sa.Column("capacidade", sa.Integer(), nullable=True),
            sa.Column("local", sa.String(length=255), nullable=True),
            sa.Column("cidade_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("imagem_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("patch_servico_imagem_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("descricao", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["evento_pai_id"], ["legendarios_eventos.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["cidade_id"], ["legendarios_cidades.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["imagem_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["patch_servico_imagem_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_eventos"),
            sa.UniqueConstraint("workspace_id", "slug", name="uq_legendarios_eventos_ws_slug"),
        )
        op.create_index("ix_legendarios_eventos_id", "legendarios_eventos", ["id"])
        op.create_index("ix_legendarios_eventos_workspace_id", "legendarios_eventos", ["workspace_id"])
        op.create_index("ix_legendarios_eventos_evento_pai_id", "legendarios_eventos", ["evento_pai_id"])
        op.create_index("ix_legendarios_eventos_cidade_id", "legendarios_eventos", ["cidade_id"])
        op.create_index("ix_legendarios_eventos_imagem_id", "legendarios_eventos", ["imagem_id"])
        op.create_index("ix_legendarios_eventos_patch_servico_imagem_id", "legendarios_eventos", ["patch_servico_imagem_id"])
        op.create_index("ix_legendarios_eventos_ws_tipo", "legendarios_eventos", ["workspace_id", "tipo"])
        op.create_index("ix_legendarios_eventos_ws_num_top", "legendarios_eventos", ["workspace_id", "numero_top"])

    if existing is None or "legendarios_profiles" not in existing:
        op.create_table(
            "legendarios_profiles",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("papel", sa.String(length=40), server_default=sa.text("'senderista'"), nullable=False),
            sa.Column("avatar_url", sa.String(length=500), nullable=True),
            sa.Column("numero_id", sa.String(length=30), nullable=True),
            sa.Column("numero_patch_origem", sa.String(length=20), nullable=True),
            sa.Column("numero_patch_validado_em", sa.DateTime(timezone=True), nullable=True),
            sa.Column("numero_patch_validado_por_user_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("evento_top_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("top_patch_origem", sa.String(length=20), nullable=True),
            sa.Column("top_patch_validado_em", sa.DateTime(timezone=True), nullable=True),
            sa.Column("top_patch_validado_por_user_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("endereco_residencial", sa.String(length=500), nullable=True),
            sa.Column("comercial_mesmo_residencial", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("cep_comercial", sa.String(length=20), nullable=True),
            sa.Column("logradouro_comercial", sa.String(length=255), nullable=True),
            sa.Column("numero_comercial", sa.String(length=30), nullable=True),
            sa.Column("complemento_comercial", sa.String(length=120), nullable=True),
            sa.Column("bairro_comercial", sa.String(length=120), nullable=True),
            sa.Column("municipio_comercial", sa.String(length=120), nullable=True),
            sa.Column("uf_comercial", sa.String(length=4), nullable=True),
            sa.Column("endereco_comercial", sa.String(length=500), nullable=True),
            sa.Column("nome_esposa", sa.String(length=180), nullable=True),
            sa.Column("telefone_esposa", sa.String(length=30), nullable=True),
            sa.Column("igreja_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("igreja", sa.String(length=180), nullable=True),
            sa.Column("lider_espiritual", sa.String(length=180), nullable=True),
            sa.Column("contato_lider", sa.String(length=60), nullable=True),
            sa.Column("pastor_cobertura", sa.String(length=180), nullable=True),
            sa.Column("contato_pastor", sa.String(length=60), nullable=True),
            sa.Column("celula", sa.String(length=120), nullable=True),
            sa.Column("ministerios", sa.Text(), nullable=True),
            sa.Column("cpf_revisao_pendente", sa.String(length=255), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["numero_patch_validado_por_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["evento_top_id"], ["legendarios_eventos.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["top_patch_validado_por_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["igreja_id"], ["legendarios_igrejas.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_profiles"),
            sa.UniqueConstraint("workspace_id", "person_id", name="uq_legendarios_profiles_ws_person"),
        )
        op.create_index("ix_legendarios_profiles_id", "legendarios_profiles", ["id"])
        op.create_index("ix_legendarios_profiles_workspace_id", "legendarios_profiles", ["workspace_id"])
        op.create_index("ix_legendarios_profiles_person_id", "legendarios_profiles", ["person_id"])
        op.create_index("ix_legendarios_profiles_evento_top_id", "legendarios_profiles", ["evento_top_id"])
        op.create_index("ix_legendarios_profiles_igreja_id", "legendarios_profiles", ["igreja_id"])
        op.create_index("ix_legendarios_profiles_ws_numero_id", "legendarios_profiles", ["workspace_id", "numero_id"])

    if existing is None or "legendarios_eventos_pessoas" not in existing:
        op.create_table(
            "legendarios_eventos_pessoas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("evento_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["evento_id"], ["legendarios_eventos.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_eventos_pessoas"),
            sa.UniqueConstraint("workspace_id", "evento_id", "person_id", name="uq_legendarios_ev_pessoas"),
        )
        op.create_index("ix_legendarios_eventos_pessoas_id", "legendarios_eventos_pessoas", ["id"])
        op.create_index("ix_legendarios_eventos_pessoas_workspace_id", "legendarios_eventos_pessoas", ["workspace_id"])
        op.create_index("ix_legendarios_eventos_pessoas_evento_id", "legendarios_eventos_pessoas", ["evento_id"])
        op.create_index("ix_legendarios_eventos_pessoas_person_id", "legendarios_eventos_pessoas", ["person_id"])

    if existing is None or "legendarios_presencas" not in existing:
        op.create_table(
            "legendarios_presencas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("evento_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("presenca_pai_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("data_referencia", sa.Date(), nullable=True),
            sa.Column("is_open", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("recorrente", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("data_inicio", sa.DateTime(timezone=True), nullable=True),
            sa.Column("data_fim", sa.DateTime(timezone=True), nullable=True),
            sa.Column("observacoes", sa.String(length=255), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["evento_id"], ["legendarios_eventos.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["presenca_pai_id"], ["legendarios_presencas.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_presencas"),
        )
        op.create_index("ix_legendarios_presencas_id", "legendarios_presencas", ["id"])
        op.create_index("ix_legendarios_presencas_workspace_id", "legendarios_presencas", ["workspace_id"])
        op.create_index("ix_legendarios_presencas_evento_id", "legendarios_presencas", ["evento_id"])
        op.create_index("ix_legendarios_presencas_presenca_pai_id", "legendarios_presencas", ["presenca_pai_id"])
        op.create_index("ix_legendarios_presencas_ws_legacy", "legendarios_presencas", ["workspace_id", "legacy_id"])

    if existing is None or "legendarios_presencas_pessoas" not in existing:
        op.create_table(
            "legendarios_presencas_pessoas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("presenca_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["presenca_id"], ["legendarios_presencas.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_presencas_pessoas"),
            sa.UniqueConstraint("workspace_id", "presenca_id", "person_id", name="uq_legendarios_pres_pessoas"),
        )
        op.create_index("ix_legendarios_presencas_pessoas_id", "legendarios_presencas_pessoas", ["id"])
        op.create_index("ix_legendarios_presencas_pessoas_workspace_id", "legendarios_presencas_pessoas", ["workspace_id"])
        op.create_index("ix_legendarios_presencas_pessoas_presenca_id", "legendarios_presencas_pessoas", ["presenca_id"])
        op.create_index("ix_legendarios_presencas_pessoas_person_id", "legendarios_presencas_pessoas", ["person_id"])

    if existing is None or "legendarios_setores" not in existing:
        op.create_table(
            "legendarios_setores",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("nome", sa.String(length=120), nullable=False),
            sa.Column("nome_normalizado", sa.String(length=120), nullable=False),
            sa.Column("imagem_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["imagem_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_setores"),
            sa.UniqueConstraint("workspace_id", "nome_normalizado", name="uq_legendarios_setores_ws_nome"),
        )
        op.create_index("ix_legendarios_setores_id", "legendarios_setores", ["id"])
        op.create_index("ix_legendarios_setores_workspace_id", "legendarios_setores", ["workspace_id"])
        op.create_index("ix_legendarios_setores_imagem_id", "legendarios_setores", ["imagem_id"])

    if existing is None or "legendarios_servos" not in existing:
        op.create_table(
            "legendarios_servos",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("evento_top_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("setor_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("funcao", sa.String(length=30), server_default=sa.text("'servo'"), nullable=False),
            sa.Column("observacoes", sa.String(length=255), nullable=True),
            sa.Column("origem", sa.String(length=20), server_default=sa.text("'oficial'"), nullable=False),
            sa.Column("validado_em", sa.DateTime(timezone=True), nullable=True),
            sa.Column("validado_por_user_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["evento_top_id"], ["legendarios_eventos.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["setor_id"], ["legendarios_setores.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["validado_por_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_servos"),
            sa.UniqueConstraint("workspace_id", "person_id", "evento_top_id", name="uq_legendarios_servos_ws_person_top"),
        )
        op.create_index("ix_legendarios_servos_id", "legendarios_servos", ["id"])
        op.create_index("ix_legendarios_servos_workspace_id", "legendarios_servos", ["workspace_id"])
        op.create_index("ix_legendarios_servos_person_id", "legendarios_servos", ["person_id"])
        op.create_index("ix_legendarios_servos_evento_top_id", "legendarios_servos", ["evento_top_id"])
        op.create_index("ix_legendarios_servos_setor_id", "legendarios_servos", ["setor_id"])
        op.create_index("ix_legendarios_servos_validado_por_user_id", "legendarios_servos", ["validado_por_user_id"])

    if existing is None or "legendarios_patches" not in existing:
        op.create_table(
            "legendarios_patches",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("nome", sa.String(length=140), nullable=False),
            sa.Column("nome_normalizado", sa.String(length=140), nullable=False),
            sa.Column("categoria", sa.String(length=40), server_default=sa.text("'especial'"), nullable=False),
            sa.Column("descricao", sa.String(length=255), nullable=True),
            sa.Column("evento_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("imagem_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("ativo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["evento_id"], ["legendarios_eventos.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["imagem_id"], ["stored_files.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_patches"),
            sa.UniqueConstraint("workspace_id", "nome_normalizado", name="uq_legendarios_patches_ws_nome"),
        )
        op.create_index("ix_legendarios_patches_id", "legendarios_patches", ["id"])
        op.create_index("ix_legendarios_patches_workspace_id", "legendarios_patches", ["workspace_id"])
        op.create_index("ix_legendarios_patches_evento_id", "legendarios_patches", ["evento_id"])
        op.create_index("ix_legendarios_patches_imagem_id", "legendarios_patches", ["imagem_id"])

    if existing is None or "legendarios_patches_pessoas" not in existing:
        op.create_table(
            "legendarios_patches_pessoas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("patch_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("origem", sa.String(length=20), server_default=sa.text("'autodeclarado'"), nullable=False),
            sa.Column("validado_em", sa.DateTime(timezone=True), nullable=True),
            sa.Column("validado_por_user_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("observacoes", sa.String(length=255), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["patch_id"], ["legendarios_patches.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["validado_por_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_patches_pessoas"),
            sa.UniqueConstraint("workspace_id", "patch_id", "person_id", name="uq_legendarios_patches_pessoas"),
        )
        op.create_index("ix_legendarios_patches_pessoas_id", "legendarios_patches_pessoas", ["id"])
        op.create_index("ix_legendarios_patches_pessoas_workspace_id", "legendarios_patches_pessoas", ["workspace_id"])
        op.create_index("ix_legendarios_patches_pessoas_patch_id", "legendarios_patches_pessoas", ["patch_id"])
        op.create_index("ix_legendarios_patches_pessoas_person_id", "legendarios_patches_pessoas", ["person_id"])
        op.create_index("ix_legendarios_patches_pessoas_validado_por_user_id", "legendarios_patches_pessoas", ["validado_por_user_id"])

    if existing is None or "legendarios_formularios" not in existing:
        op.create_table(
            "legendarios_formularios",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("codigo", sa.String(length=40), nullable=True),
            sa.Column("slug", sa.String(length=120), nullable=False),
            sa.Column("tipo", sa.String(length=50), server_default=sa.text("'generico'"), nullable=False),
            sa.Column("titulo", sa.String(length=180), nullable=False),
            sa.Column("descricao", sa.Text(), nullable=True),
            sa.Column("is_open", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("data_inicio", sa.DateTime(timezone=True), nullable=True),
            sa.Column("data_fim", sa.DateTime(timezone=True), nullable=True),
            sa.Column("config_json", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_formularios"),
            sa.UniqueConstraint("workspace_id", "slug", name="uq_legendarios_formularios_ws_slug"),
        )
        op.create_index("ix_legendarios_formularios_id", "legendarios_formularios", ["id"])
        op.create_index("ix_legendarios_formularios_workspace_id", "legendarios_formularios", ["workspace_id"])

    if existing is None or "legendarios_formularios_respostas" not in existing:
        op.create_table(
            "legendarios_formularios_respostas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("formulario_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("respostas_json", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["formulario_id"], ["legendarios_formularios.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_formularios_respostas"),
            sa.UniqueConstraint(
                "workspace_id",
                "formulario_id",
                "person_id",
                name="uq_legendarios_form_resp_ws_form_person",
            ),
        )
        op.create_index("ix_legendarios_formularios_respostas_id", "legendarios_formularios_respostas", ["id"])
        op.create_index("ix_legendarios_formularios_respostas_workspace_id", "legendarios_formularios_respostas", ["workspace_id"])
        op.create_index("ix_legendarios_formularios_respostas_formulario_id", "legendarios_formularios_respostas", ["formulario_id"])
        op.create_index("ix_legendarios_formularios_respostas_person_id", "legendarios_formularios_respostas", ["person_id"])

    if existing is None or "legendarios_missoes" not in existing:
        op.create_table(
            "legendarios_missoes",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("nome", sa.String(length=180), nullable=False),
            sa.Column("descricao", sa.Text(), nullable=True),
            sa.Column("data_inicio", sa.Date(), nullable=True),
            sa.Column("data_fim", sa.Date(), nullable=True),
            sa.Column("status", sa.String(length=40), server_default=sa.text("'PLANEJADA'"), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_missoes"),
        )
        op.create_index("ix_legendarios_missoes_id", "legendarios_missoes", ["id"])
        op.create_index("ix_legendarios_missoes_workspace_id", "legendarios_missoes", ["workspace_id"])

    if existing is None or "legendarios_missoes_pessoas" not in existing:
        op.create_table(
            "legendarios_missoes_pessoas",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("missao_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["missao_id"], ["legendarios_missoes.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["person_id"], ["pessoas_persons.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_missoes_pessoas"),
            sa.UniqueConstraint("workspace_id", "missao_id", "person_id", name="uq_legendarios_missoes_pessoas"),
        )
        op.create_index("ix_legendarios_missoes_pessoas_id", "legendarios_missoes_pessoas", ["id"])
        op.create_index("ix_legendarios_missoes_pessoas_workspace_id", "legendarios_missoes_pessoas", ["workspace_id"])
        op.create_index("ix_legendarios_missoes_pessoas_missao_id", "legendarios_missoes_pessoas", ["missao_id"])
        op.create_index("ix_legendarios_missoes_pessoas_person_id", "legendarios_missoes_pessoas", ["person_id"])

    if existing is None or "legendarios_configuracoes" not in existing:
        op.create_table(
            "legendarios_configuracoes",
            *_base_columns(),
            sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("chave", sa.String(length=120), nullable=False),
            sa.Column("valor_json", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name="pk_legendarios_configuracoes"),
            sa.UniqueConstraint("workspace_id", "chave", name="uq_legendarios_config_ws_chave"),
        )
        op.create_index("ix_legendarios_configuracoes_id", "legendarios_configuracoes", ["id"])
        op.create_index("ix_legendarios_configuracoes_workspace_id", "legendarios_configuracoes", ["workspace_id"])


def downgrade() -> None:
    for table_name in (
        "legendarios_configuracoes",
        "legendarios_missoes_pessoas",
        "legendarios_missoes",
        "legendarios_formularios_respostas",
        "legendarios_formularios",
        "legendarios_patches_pessoas",
        "legendarios_patches",
        "legendarios_servos",
        "legendarios_setores",
        "legendarios_presencas_pessoas",
        "legendarios_presencas",
        "legendarios_eventos_pessoas",
        "legendarios_profiles",
        "legendarios_eventos",
        "legendarios_igrejas",
        "legendarios_cidades",
    ):
        op.drop_table(table_name)
