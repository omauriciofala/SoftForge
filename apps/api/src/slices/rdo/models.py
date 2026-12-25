from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


class RdoObra(Base):
    """Cadastro de obras/projetos monitorados pelo módulo RDO."""

    __tablename__ = "rdo_obras"
    __table_args__ = (
        Index("ix_rdo_obras_ws_legacy_id", "workspace_id", "legacy_id"),
        Index("ix_rdo_obras_ws_ativa", "workspace_id", "ativa"),
        Index("uq_rdo_obras_ws_slug", "workspace_id", "slug", unique=True),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str | None] = mapped_column(String(6), nullable=True)
    codigo_projeto: Mapped[str | None] = mapped_column(String(120), nullable=True)
    eps: Mapped[str | None] = mapped_column(String(120), nullable=True)
    codigo_deposito: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ticket_padrao: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    data_inicio: Mapped[str | None] = mapped_column(String(30), nullable=True)
    data_inicio_manual: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    data_termino: Mapped[str | None] = mapped_column(String(30), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoUserProfile(Base):
    """Perfil de operação RDO vinculado a User e opcionalmente a PessoasPerson (Staff e Prestadores)."""

    __tablename__ = "rdo_user_profiles"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_rdo_user_profiles_ws_user"),
        UniqueConstraint("workspace_id", "login_alias", name="uq_rdo_user_profiles_ws_login_alias"),
        Index("ix_rdo_user_profiles_ws_perfil", "workspace_id", "perfil"),
        Index("ix_rdo_user_profiles_ws_legacy_usuario", "workspace_id", "legacy_usuario_id"),
        Index("ix_rdo_user_profiles_ws_legacy_pessoa", "workspace_id", "legacy_pessoa_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_usuario_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)
    legacy_pessoa_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)
    perfil: Mapped[str] = mapped_column(String(30), default="prestador", nullable=False)
    login_alias: Mapped[str | None] = mapped_column(String(160), nullable=True)
    apelido_rdo: Mapped[str | None] = mapped_column(String(180), nullable=True)
    preco_cto: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_sp: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_lr: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_fusao: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_metro_lancamento: Mapped[float | None] = mapped_column(Float, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)


class RdoPessoaObra(Base):
    """Vínculo N:N de prestadores/perfis RDO com obras autorizadas."""

    __tablename__ = "rdo_pessoa_obras"
    __table_args__ = (
        UniqueConstraint("obra_id", "profile_id", name="uq_rdo_pessoa_obras_obra_profile"),
        Index("ix_rdo_pessoa_obras_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_user_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoPessoaObraGrupo(Base):
    """Vínculo de grupos WhatsApp por prestador, obra e seção (fusão/lançamento)."""

    __tablename__ = "rdo_pessoa_obra_grupos"
    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "obra_id",
            "secao",
            "group_jid",
            name="uq_rdo_pessoa_obra_grupos_key",
        ),
        Index("ix_rdo_pessoa_obra_grupos_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_user_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    secao: Mapped[str] = mapped_column(String(30), nullable=False)
    group_jid: Mapped[str] = mapped_column(String(180), nullable=False)
    group_name: Mapped[str] = mapped_column(String(255), nullable=False)
    instance_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoMaterialMestre(Base):
    """Catálogo mestre universal de materiais SAP do RDO com vínculo opcional a Suprimentos."""

    __tablename__ = "rdo_materiais_mestre"
    __table_args__ = (
        UniqueConstraint("workspace_id", "codigo_sap", name="uq_rdo_materiais_mestre_ws_sap"),
        Index("ix_rdo_materiais_mestre_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo_sap: Mapped[str] = mapped_column(String(80), nullable=False)
    descricao: Mapped[str] = mapped_column(String(500), nullable=False)
    unidade: Mapped[str] = mapped_column(String(30), default="UND", nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    suprimentos_material_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suprimentos_materials.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoMaterialGrade(Base):
    """Grade de materiais exibidos na planilha RDO (lançamento e fusão)."""

    __tablename__ = "rdo_materiais_grade"
    __table_args__ = (
        Index("ix_rdo_materiais_grade_ws_tipo_ordem", "workspace_id", "tipo", "ordem"),
        Index("ix_rdo_materiais_grade_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    tipo: Mapped[str] = mapped_column(String(30), nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False)
    excel_row: Mapped[int] = mapped_column(Integer, nullable=False)
    col_qtd: Mapped[str] = mapped_column(String(20), nullable=False)
    codigo_sap: Mapped[str] = mapped_column(String(80), nullable=False)
    descricao: Mapped[str] = mapped_column(String(500), nullable=False)
    unidade: Mapped[str] = mapped_column(String(30), default="UND", nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoServicoMestre(Base):
    """Catálogo mestre universal de serviços LPU do RDO com vínculo opcional a Suprimentos."""

    __tablename__ = "rdo_servicos_mestre"
    __table_args__ = (
        UniqueConstraint("workspace_id", "codigo_lpu", name="uq_rdo_servicos_mestre_ws_lpu"),
        Index("ix_rdo_servicos_mestre_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo_lpu: Mapped[str] = mapped_column(String(80), nullable=False)
    descricao: Mapped[str] = mapped_column(String(500), nullable=False)
    unidade: Mapped[str] = mapped_column(String(30), default="UND", nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    suprimentos_service_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suprimentos_services.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoServicoGrade(Base):
    """Grade de serviços exibidos na planilha RDO (lançamento e fusão)."""

    __tablename__ = "rdo_servicos_grade"
    __table_args__ = (
        Index("ix_rdo_servicos_grade_ws_tipo_ordem", "workspace_id", "tipo", "ordem"),
        Index("ix_rdo_servicos_grade_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    tipo: Mapped[str] = mapped_column(String(30), nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False)
    excel_row: Mapped[int] = mapped_column(Integer, nullable=False)
    col_qtd: Mapped[str] = mapped_column(String(20), nullable=False)
    lpu: Mapped[str | None] = mapped_column(String(80), nullable=True)
    descricao: Mapped[str] = mapped_column(String(500), nullable=False)
    unidade: Mapped[str] = mapped_column(String(30), nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoServicoGradeMaterial(Base):
    """Materiais associados automaticamente a um item de serviço na grade."""

    __tablename__ = "rdo_servicos_grade_materiais"
    __table_args__ = (
        UniqueConstraint("servico_id", "codigo_sap", name="uq_rdo_servicos_grade_mat_key"),
        Index("ix_rdo_servicos_grade_mat_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    servico_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_grade.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo_sap: Mapped[str] = mapped_column(String(80), nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoTipoCabo(Base):
    """Tipos de cabo óptico configurados para lançamento."""

    __tablename__ = "rdo_tipos_cabo"
    __table_args__ = (
        UniqueConstraint("workspace_id", "nome", name="uq_rdo_tipos_cabo_ws_nome"),
        Index("ix_rdo_tipos_cabo_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(180), nullable=False)
    categoria: Mapped[str | None] = mapped_column(String(60), default="cabo", nullable=True)
    servico_lpu: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoTipoCaboMaterial(Base):
    """Vínculo de códigos SAP de materiais para cada tipo de cabo."""

    __tablename__ = "rdo_tipos_cabo_materiais"
    __table_args__ = (
        UniqueConstraint("tipo_cabo_id", "codigo_sap", name="uq_rdo_tipos_cabo_mat_key"),
        Index("ix_rdo_tipos_cabo_mat_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    tipo_cabo_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_tipos_cabo.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo_sap: Mapped[str] = mapped_column(String(80), nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoLoteCabo(Base):
    """Lotes/bobinas de cabos cadastrados."""

    __tablename__ = "rdo_lotes_cabo"
    __table_args__ = (
        UniqueConstraint("workspace_id", "lote", name="uq_rdo_lotes_cabo_ws_lote"),
        Index("ix_rdo_lotes_cabo_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    lote: Mapped[str] = mapped_column(String(120), nullable=False)
    tipo_cabo_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_tipos_cabo.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoKitFusao(Base):
    """Kits padrão de elementos de fusão (CTO, CEO, SP, LR)."""

    __tablename__ = "rdo_kits_fusao"
    __table_args__ = (
        UniqueConstraint("workspace_id", "elemento", name="uq_rdo_kits_fusao_ws_elemento"),
        Index("ix_rdo_kits_fusao_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    elemento: Mapped[str] = mapped_column(String(120), nullable=False)
    categoria: Mapped[str] = mapped_column(String(60), default="CTO", nullable=False)
    servico_lpu: Mapped[str | None] = mapped_column(String(80), nullable=True)
    qtd_servico: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoKitFusaoMaterial(Base):
    """Materiais componentes de um kit de fusão."""

    __tablename__ = "rdo_kits_fusao_materiais"
    __table_args__ = (
        UniqueConstraint("kit_id", "codigo_sap", name="uq_rdo_kits_fusao_mat_key"),
        Index("ix_rdo_kits_fusao_mat_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    kit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_kits_fusao.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo_sap: Mapped[str] = mapped_column(String(80), nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoKitFusaoServico(Base):
    """Serviços componentes de um kit de fusão."""

    __tablename__ = "rdo_kits_fusao_servicos"
    __table_args__ = (
        UniqueConstraint("kit_id", "servico_lpu", name="uq_rdo_kits_fusao_svc_key"),
        Index("ix_rdo_kits_fusao_svc_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    kit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_kits_fusao.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    servico_lpu: Mapped[str] = mapped_column(String(80), nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoKitLancamento(Base):
    """Kits padrão de lançamento de cabos (com parâmetro de vão em metros)."""

    __tablename__ = "rdo_kits_lancamento"
    __table_args__ = (
        UniqueConstraint("workspace_id", "elemento", name="uq_rdo_kits_lancamento_ws_elemento"),
        Index("ix_rdo_kits_lancamento_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    elemento: Mapped[str] = mapped_column(String(120), nullable=False)
    categoria: Mapped[str] = mapped_column(String(60), default="CABO", nullable=False)
    vao_metros: Mapped[float] = mapped_column(Float, default=40.0, nullable=False)
    servico_lpu: Mapped[str | None] = mapped_column(String(80), nullable=True)
    qtd_servico: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoKitLancamentoMaterial(Base):
    """Materiais componentes de um kit de lançamento."""

    __tablename__ = "rdo_kits_lancamento_materiais"
    __table_args__ = (
        UniqueConstraint("kit_id", "codigo_sap", name="uq_rdo_kits_lancamento_mat_key"),
        Index("ix_rdo_kits_lancamento_mat_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    kit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_kits_lancamento.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo_sap: Mapped[str] = mapped_column(String(80), nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    considera_vao: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoKitLancamentoServico(Base):
    """Serviços componentes de um kit de lançamento."""

    __tablename__ = "rdo_kits_lancamento_servicos"
    __table_args__ = (
        UniqueConstraint("kit_id", "servico_lpu", name="uq_rdo_kits_lancamento_svc_key"),
        Index("ix_rdo_kits_lancamento_svc_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    kit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_kits_lancamento.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    servico_lpu: Mapped[str] = mapped_column(String(80), nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    considera_vao: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoProjetoElemento(Base):
    """Elementos de projeto (CTOs, CEOs, SPs, LRs) vinculados a uma obra."""

    __tablename__ = "rdo_projeto_elementos"
    __table_args__ = (
        UniqueConstraint("obra_id", "codigo", name="uq_rdo_projeto_elementos_obra_codigo"),
        Index("ix_rdo_projeto_elementos_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo: Mapped[str] = mapped_column(String(160), nullable=False)
    tipo: Mapped[str] = mapped_column(String(60), default="CTO", nullable=False)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_conferencia: Mapped[str | None] = mapped_column(String(60), nullable=True)
    motivo_reprovacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_atualizado_em: Mapped[str | None] = mapped_column(String(40), nullable=True)
    qtd_fusoes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoProjetoElementoHistorico(Base):
    """Histórico de conferências, aprovações e reprovações de elementos de projeto."""

    __tablename__ = "rdo_projeto_elementos_historico"
    __table_args__ = (
        Index("ix_rdo_proj_elem_hist_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    projeto_elemento_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_projeto_elementos.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    codigo: Mapped[str] = mapped_column(String(160), nullable=False)
    acao: Mapped[str] = mapped_column(String(60), default="reprovado", nullable=False)
    tipo_pendencia: Mapped[str] = mapped_column(String(60), default="RECUSADO", nullable=False)
    motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    dias_afetados_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    foto_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    qtd_fotos_afetadas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    usuario_nome: Mapped[str | None] = mapped_column(String(160), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoMensal(Base):
    """Fechamento mensal (competência ano/mês) de RDO por obra."""

    __tablename__ = "rdo_mensais"
    __table_args__ = (
        UniqueConstraint("obra_id", "ano", "mes", name="uq_rdo_mensais_obra_ano_mes"),
        Index("ix_rdo_mensais_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    ano: Mapped[int] = mapped_column(Integer, nullable=False)
    mes: Mapped[int] = mapped_column(Integer, nullable=False)
    ticket: Mapped[str | None] = mapped_column(String(120), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoDiario(Base):
    """Apontamento diário de produção do RDO."""

    __tablename__ = "rdo_diarios"
    __table_args__ = (
        Index("ix_rdo_diarios_obra_data", "obra_id", "data"),
        Index("ix_rdo_diarios_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rdo_mensal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_mensais.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    data: Mapped[str | None] = mapped_column(String(30), nullable=True)
    dia: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sem_producao: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    motivo_sem_producao: Mapped[str | None] = mapped_column(Text, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    atualizado_por_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoValor(Base):
    """Quantitativos de serviços e materiais lançados em um RDO diário."""

    __tablename__ = "rdo_valores"
    __table_args__ = (
        Index("ix_rdo_valores_diario_secao", "rdo_diario_id", "secao"),
        Index("ix_rdo_valores_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rdo_diario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_diarios.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    secao: Mapped[str] = mapped_column(String(60), nullable=False)
    codigo: Mapped[str | None] = mapped_column(String(80), nullable=True)
    servico_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_servicos_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    descricao: Mapped[str | None] = mapped_column(String(500), nullable=True)
    unidade: Mapped[str | None] = mapped_column(String(30), nullable=True)
    quantidade: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    excel_row: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    col_qtd: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoTrecho(Base):
    """Trechos de lançamento de cabo e elementos de fusão executados em um RDO diário."""

    __tablename__ = "rdo_trechos"
    __table_args__ = (
        Index("ix_rdo_trechos_diario_secao", "rdo_diario_id", "secao"),
        Index("ix_rdo_trechos_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rdo_diario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_diarios.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    secao: Mapped[str] = mapped_column(String(60), nullable=False)
    ordem_item: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prestador_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_user_profiles.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    lote_cabo_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_lotes_cabo.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    projeto_elemento_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_projeto_elementos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    lote: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bobina: Mapped[str | None] = mapped_column(String(120), nullable=True)
    metro_inicio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metro_fim: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cx_de: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cx_de_num: Mapped[str | None] = mapped_column(String(60), nullable=True)
    cx_ate: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cx_ate_num: Mapped[str | None] = mapped_column(String(60), nullable=True)
    quantidade: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    caixa: Mapped[str | None] = mapped_column(String(160), nullable=True)
    excel_row: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    col_lado: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoPainelItem(Base):
    """Itens do Painel de Materiais (orçado, entradas, transferências e devoluções) por obra."""

    __tablename__ = "rdo_painel_itens"
    __table_args__ = (
        Index("ix_rdo_painel_itens_obra_row", "obra_id", "excel_row"),
        Index("ix_rdo_painel_itens_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rdo_mensal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_mensais.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    excel_row: Mapped[int] = mapped_column(Integer, nullable=False)
    codigo_sap: Mapped[str | None] = mapped_column(String(80), nullable=True)
    descricao: Mapped[str | None] = mapped_column(String(500), nullable=True)
    orcado: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    e1: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    e2: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    e3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    e4: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    t_sai1: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    t_sai2: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    t_ent1: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    t_ent2: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    dev: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    material_mestre_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_materiais_mestre.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoDocumentoFiscal(Base):
    """Notas fiscais e guias de remessa vinculadas ao painel de materiais."""

    __tablename__ = "rdo_documentos_fiscais"
    __table_args__ = (
        Index("ix_rdo_documentos_fiscais_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    rdo_mensal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_mensais.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    numero_documento: Mapped[str] = mapped_column(String(160), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), default="E1", nullable=False)
    data_documento: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fornecedor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    stored_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoMovimentacaoMaterial(Base):
    """Movimentações individuais de materiais vinculadas ao Painel e Documentos Fiscais."""

    __tablename__ = "rdo_movimentacoes_materiais"
    __table_args__ = (
        Index("ix_rdo_movimentacoes_mat_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    painel_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_painel_itens.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rdo_mensal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_mensais.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    documento_fiscal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_documentos_fiscais.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    tipo: Mapped[str] = mapped_column(String(30), default="E1", nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    documento: Mapped[str] = mapped_column(String(160), nullable=False)
    data_movimentacao: Mapped[str | None] = mapped_column(String(30), nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoWhatsappImportacao(Base):
    """Lotes de importação de mídias/evidências via WhatsApp/ZIP."""

    __tablename__ = "rdo_whatsapp_importacoes"
    __table_args__ = (
        Index("ix_rdo_whatsapp_importacoes_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    prestador_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_user_profiles.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    arquivo_zip_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    data_importacao: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_inicio_msg: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_fim_msg: Mapped[str | None] = mapped_column(String(40), nullable=True)
    total_fotos_extraidas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_fotos_novas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_fotos_duplicadas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_fotos_lixeira_ignoradas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    origem: Mapped[str | None] = mapped_column(String(40), default="whatsapp", nullable=True)
    group_jid: Mapped[str | None] = mapped_column(String(180), nullable=True)
    secao: Mapped[str | None] = mapped_column(String(30), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoEvidencia(Base):
    """Evidências fotográficas de campo integradas ao Storage central do SoftForge."""

    __tablename__ = "rdo_evidencias"
    __table_args__ = (
        Index("ix_rdo_evidencias_obra_data_excluida", "obra_id", "data_msg", "excluida"),
        Index("ix_rdo_evidencias_ws_legacy_id", "workspace_id", "legacy_id"),
        Index("ix_rdo_evidencias_ws_sha256", "workspace_id", "checksum_sha256"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    obra_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_obras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    rdo_mensal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_mensais.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    rdo_diario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_diarios.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    importacao_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_whatsapp_importacoes.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    stored_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    prestador_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_user_profiles.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    lote_cabo_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_lotes_cabo.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    projeto_elemento_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rdo_projeto_elementos.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    arquivo_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    arquivo_path_legado: Mapped[str] = mapped_column(String(500), nullable=False)
    hash_md5: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    data_hora: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_msg: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    hora_msg: Mapped[str | None] = mapped_column(String(20), nullable=True)
    remetente: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mensagem: Mapped[str | None] = mapped_column(Text, nullable=True)
    tamanho_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    excluida: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", index=True, nullable=False
    )
    excluida_em: Mapped[str | None] = mapped_column(String(40), nullable=True)
    elemento: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lote: Mapped[str | None] = mapped_column(String(120), nullable=True)
    funcao_bobina: Mapped[str | None] = mapped_column(String(60), nullable=True)
    metro: Mapped[float | None] = mapped_column(Float, nullable=True)
    incluir_relatorio: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    data_manual: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    nome_elemento: Mapped[str | None] = mapped_column(String(160), nullable=True)
    secao: Mapped[str | None] = mapped_column(String(30), index=True, nullable=True)
    origem: Mapped[str | None] = mapped_column(String(40), default="whatsapp", nullable=True)
    posicao: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qtd_fusoes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_classificada: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    wa_message_id: Mapped[str | None] = mapped_column(String(180), index=True, nullable=True)
    group_jid: Mapped[str | None] = mapped_column(String(180), nullable=True)
    legenda_manual: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)


class RdoSyncState(Base):
    """Estado de sincronização incremental SQLite legado -> PostgreSQL por workspace."""

    __tablename__ = "rdo_sync_state"
    __table_args__ = (
        UniqueConstraint("workspace_id", name="uq_rdo_sync_state_workspace"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    last_sqlite_seq: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
