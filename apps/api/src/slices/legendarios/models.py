from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class LegendarioBase(Base):
    """Bases regionais (1:N) do ecossistema Legendários dentro de um workspace."""

    __tablename__ = "legendarios_bases"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_legendarios_bases_ws_slug"),
        Index("ix_legendarios_bases_ws_active", "workspace_id", "ativo"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(180), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    cidade: Mapped[str | None] = mapped_column(String(120), nullable=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    domains: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class LegendarioCidade(Base):
    """Catálogo IBGE de municípios brasileiros para endereço e eventos."""

    __tablename__ = "legendarios_cidades"

    nome: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    uf: Mapped[str] = mapped_column(String(2), index=True, nullable=False)
    codigo_ibge: Mapped[str | None] = mapped_column(String(10), unique=True, nullable=True)


class LegendarioIgreja(Base):
    """Cadastro normalizado de igrejas da comunidade por workspace."""

    __tablename__ = "legendarios_igrejas"
    __table_args__ = (
        UniqueConstraint("workspace_id", "chave_unica", name="uq_legendarios_igrejas_ws_chave"),
        Index("ix_legendarios_igrejas_ws_nome", "workspace_id", "nome"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(180), nullable=False)
    nome_normalizado: Mapped[str] = mapped_column(String(180), nullable=False)
    chave_unica: Mapped[str] = mapped_column(String(220), nullable=False)
    cidade_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_cidades.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class LegendarioEvento(Base):
    """Eventos da comunidade (TOP, Servos, TOP Service, Manada, Oração, Genérico)."""

    __tablename__ = "legendarios_eventos"
    __table_args__ = (
        UniqueConstraint("workspace_id", "base_id", "slug", name="uq_legendarios_eventos_base_slug"),
        Index("ix_legendarios_eventos_base_tipo", "base_id", "tipo"),
        Index("ix_legendarios_eventos_base_num_top", "base_id", "numero_top"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    numero_top: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(180), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), default="generico", nullable=False)
    sem_numero: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorrente: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorrencia_dia_semana: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorrencia_hora_inicio: Mapped[str | None] = mapped_column(String(8), nullable=True)
    recorrencia_duracao_minutos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evento_pai_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_eventos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    data_inicio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_evento: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    capacidade: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cidade_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_cidades.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    imagem_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    patch_servico_imagem_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)

    servicos: Mapped[list[LegendarioEvento]] = relationship(
        "LegendarioEvento",
        remote_side="LegendarioEvento.evento_pai_id",
        viewonly=True,
    )


class LegendarioProfile(Base):
    """Extensão do cadastro de Pessoas com dados do movimento Legendários."""

    __tablename__ = "legendarios_profiles"
    __table_args__ = (
        UniqueConstraint("workspace_id", "person_id", name="uq_legendarios_profiles_ws_person"),
        Index("ix_legendarios_profiles_ws_numero_id", "workspace_id", "numero_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    papel: Mapped[str] = mapped_column(String(40), default="senderista", nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    numero_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    numero_patch_origem: Mapped[str | None] = mapped_column(String(20), nullable=True)
    numero_patch_validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    numero_patch_validado_por_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    evento_top_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_eventos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    top_patch_origem: Mapped[str | None] = mapped_column(String(20), nullable=True)
    top_patch_validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    top_patch_validado_por_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    endereco_residencial: Mapped[str | None] = mapped_column(String(500), nullable=True)
    comercial_mesmo_residencial: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cep_comercial: Mapped[str | None] = mapped_column(String(20), nullable=True)
    logradouro_comercial: Mapped[str | None] = mapped_column(String(255), nullable=True)
    numero_comercial: Mapped[str | None] = mapped_column(String(30), nullable=True)
    complemento_comercial: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bairro_comercial: Mapped[str | None] = mapped_column(String(120), nullable=True)
    municipio_comercial: Mapped[str | None] = mapped_column(String(120), nullable=True)
    uf_comercial: Mapped[str | None] = mapped_column(String(4), nullable=True)
    endereco_comercial: Mapped[str | None] = mapped_column(String(500), nullable=True)
    nome_esposa: Mapped[str | None] = mapped_column(String(180), nullable=True)
    telefone_esposa: Mapped[str | None] = mapped_column(String(30), nullable=True)
    igreja_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_igrejas.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    igreja: Mapped[str | None] = mapped_column(String(180), nullable=True)
    lider_espiritual: Mapped[str | None] = mapped_column(String(180), nullable=True)
    contato_lider: Mapped[str | None] = mapped_column(String(60), nullable=True)
    pastor_cobertura: Mapped[str | None] = mapped_column(String(180), nullable=True)
    contato_pastor: Mapped[str | None] = mapped_column(String(60), nullable=True)
    celula: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ministerios: Mapped[str | None] = mapped_column(Text, nullable=True)
    cpf_revisao_pendente: Mapped[str | None] = mapped_column(String(255), nullable=True)


class LegendarioEventoPessoa(Base):
    """Vínculo de participação de pessoas em eventos."""

    __tablename__ = "legendarios_eventos_pessoas"
    __table_args__ = (
        UniqueConstraint("workspace_id", "evento_id", "person_id", name="uq_legendarios_ev_pessoas"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    evento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_eventos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )


class LegendarioPresenca(Base):
    """Listas de presença e ocorrências recorrentes (preservando legacy_id para QR antigos)."""

    __tablename__ = "legendarios_presencas"
    __table_args__ = (
        Index("ix_legendarios_presencas_ws_legacy", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    evento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_eventos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    presenca_pai_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_presencas.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    data_referencia: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    recorrente: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_inicio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    observacoes: Mapped[str | None] = mapped_column(String(255), nullable=True)


class LegendarioPresencaPessoa(Base):
    """Confirmações individuais de presença em uma lista."""

    __tablename__ = "legendarios_presencas_pessoas"
    __table_args__ = (
        UniqueConstraint("workspace_id", "presenca_id", "person_id", name="uq_legendarios_pres_pessoas"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    presenca_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_presencas.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )


class LegendarioSetor(Base):
    """Setores de serviço em TOPs (Logística, Intercessão, Eventos, Voz, etc.)."""

    __tablename__ = "legendarios_setores"
    __table_args__ = (
        UniqueConstraint("workspace_id", "nome_normalizado", name="uq_legendarios_setores_ws_nome"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    nome_normalizado: Mapped[str] = mapped_column(String(120), nullable=False)
    imagem_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )


class LegendarioServo(Base):
    """Registro de atuação de servos em TOPs por setor e função."""

    __tablename__ = "legendarios_servos"
    __table_args__ = (
        UniqueConstraint("workspace_id", "person_id", "evento_top_id", name="uq_legendarios_servos_ws_person_top"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    evento_top_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_eventos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    setor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_setores.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    funcao: Mapped[str] = mapped_column(String(30), default="servo", nullable=False)
    observacoes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    origem: Mapped[str] = mapped_column(String(20), default="oficial", nullable=False)
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validado_por_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )


class LegendarioPatch(Base):
    """Catálogo de Outros Patches conquistáveis."""

    __tablename__ = "legendarios_patches"
    __table_args__ = (
        UniqueConstraint("workspace_id", "base_id", "nome_normalizado", name="uq_legendarios_patches_base_nome"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(140), nullable=False)
    nome_normalizado: Mapped[str] = mapped_column(String(140), nullable=False)
    categoria: Mapped[str] = mapped_column(String(40), default="especial", nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evento_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_eventos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    imagem_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class LegendarioPatchPessoa(Base):
    """Conquistas de Outros Patches por pessoa."""

    __tablename__ = "legendarios_patches_pessoas"
    __table_args__ = (
        UniqueConstraint("workspace_id", "patch_id", "person_id", name="uq_legendarios_patches_pessoas"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    patch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_patches.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    origem: Mapped[str] = mapped_column(String(20), default="autodeclarado", nullable=False)
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validado_por_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    observacoes: Mapped[str | None] = mapped_column(String(255), nullable=True)


class LegendarioFormulario(Base):
    """Formulários externos temporários e censos públicos."""

    __tablename__ = "legendarios_formularios"
    __table_args__ = (
        UniqueConstraint("workspace_id", "base_id", "slug", name="uq_legendarios_formularios_base_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo: Mapped[str | None] = mapped_column(String(40), nullable=True)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    tipo: Mapped[str] = mapped_column(String(50), default="generico", nullable=False)
    titulo: Mapped[str] = mapped_column(String(180), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_inicio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class LegendarioFormularioResposta(Base):
    """Respostas únicas por pessoa nos formulários."""

    __tablename__ = "legendarios_formularios_respostas"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "formulario_id",
            "person_id",
            name="uq_legendarios_form_resp_ws_form_person",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    formulario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_formularios.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    respostas_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class LegendarioMissao(Base):
    """Histórico de missões preservado na camada de dados/ETL."""

    __tablename__ = "legendarios_missoes"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(180), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_inicio: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_fim: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="PLANEJADA", nullable=False)


class LegendarioMissaoPessoa(Base):
    """Vínculo de pessoas em missões (preservado para ETL)."""

    __tablename__ = "legendarios_missoes_pessoas"
    __table_args__ = (
        UniqueConstraint("workspace_id", "missao_id", "person_id", name="uq_legendarios_missoes_pessoas"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    missao_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_missoes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )


class LegendarioConfiguracao(Base):
    """Configurações chave-valor do módulo Legendários por base."""

    __tablename__ = "legendarios_configuracoes"
    __table_args__ = (
        UniqueConstraint("workspace_id", "base_id", "chave", name="uq_legendarios_config_base_chave"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    base_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legendarios_bases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chave: Mapped[str] = mapped_column(String(120), nullable=False)
    valor_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
