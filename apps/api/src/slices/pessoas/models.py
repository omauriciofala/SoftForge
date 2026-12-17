from __future__ import annotations

import re
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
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
from sqlalchemy.orm import Mapped, mapped_column, validates

from src.core.database import Base
from src.core.slugs import generate_fallback_slug


def normalize_person_name_upper(value: str | None) -> str | None:
    """Normaliza nomes e filiação para CAIXA ALTA preservando acentos PT-BR."""
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value).strip()).upper()
    return cleaned or None


class PessoasPerson(Base):
    """Cadastro Único Mestre de Pessoas Físicas (PF) e Jurídicas (PJ) do Ecossistema SoftForge."""

    __tablename__ = "pessoas_persons"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_pessoas_person_workspace_user"),
        UniqueConstraint("workspace_id", "slug", name="uq_pessoas_persons_ws_slug"),
        Index("ix_pessoas_persons_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    code: Mapped[int] = mapped_column(Integer, default=1, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    slug: Mapped[str] = mapped_column(
        String(180),
        nullable=False,
        index=True,
        default=lambda: generate_fallback_slug("pessoa", max_length=180),
    )
    profile_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    doc_num: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    person_type: Mapped[str] = mapped_column(
        String(10),
        default="PF",
        index=True,
        nullable=False,
    )  # PF | PJ | ND
    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        index=True,
        nullable=False,
    )  # active | inactive | blocked
    register_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)

    # Documentos e Informações PF
    pf_rg: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pf_birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    pf_gender: Mapped[str | None] = mapped_column(String(40), nullable=True)
    mother_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    father_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    place_of_birth: Mapped[str | None] = mapped_column(String(120), nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(80), nullable=True)
    marital_status: Mapped[str | None] = mapped_column(String(60), nullable=True)

    # Documentos e Informações PJ
    pj_state_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pj_city_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pj_foundation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    pj_cnae: Mapped[str | None] = mapped_column(String(160), nullable=True)

    # Canais de Comunicação / Contatos
    ct_main_email: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    ct_website_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ct_mobile_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ct_whatsapp_phone: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    ct_landline_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)

    # Endereço e Localização
    addr_postcode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    addr_street: Mapped[str | None] = mapped_column(String(255), nullable=True)
    addr_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    addr_complement: Mapped[str | None] = mapped_column(String(255), nullable=True)
    addr_neighborhood: Mapped[str | None] = mapped_column(String(120), nullable=True)
    addr_city: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    addr_state: Mapped[str | None] = mapped_column(String(10), index=True, nullable=True)
    addr_ibge_code: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # 10 Papéis Transversais no Sistema
    is_customer: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_supplier: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_employee: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_outsourced: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_seller: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_driver: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_carrier: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_requester: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_user: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_contact: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Vínculos Opcionais com Finanças e Conversa (soft-link Uuid sem FK dura para preservar Deletion Test — ADR-0007)
    financas_party_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    whatsapp_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )

    # Lixeira (Soft Delete com Restauração)
    is_trashed: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)

    # Identificadores de Migração Legada
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)

    @validates("name", "profile_name", "mother_name", "father_name")
    def _normalize_upper_fields(self, key: str, value: str | None) -> str | None:
        normalized = normalize_person_name_upper(value)
        if key == "name":
            return (normalized or "")[:255]
        return normalized[:255] if normalized else None


class PessoasGroup(Base):
    """Grupos de Segmentação de Pessoas (Cadastro Auxiliar no Menu Drawer)."""

    __tablename__ = "pessoas_groups"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    color: Mapped[str] = mapped_column(String(24), default="#206bc4", nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    # Lixeira (Soft Delete com Restauração)
    is_trashed: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)

    # Identificadores de Migração Legada
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)

    @validates("name", "profile_name", "mother_name", "father_name")
    def _normalize_upper_fields(self, key: str, value: str | None) -> str | None:
        normalized = normalize_person_name_upper(value)
        if key == "name":
            return (normalized or "")[:255]
        return normalized[:255] if normalized else None


class PessoasPersonGroupLink(Base):
    """Relacionamento N:N entre Pessoas e Grupos de Pessoas."""

    __tablename__ = "pessoas_person_group_links"
    __table_args__ = (
        UniqueConstraint("workspace_id", "person_id", "group_id", name="uq_pessoas_person_group_link"),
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
    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_groups.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )


class PessoasRegistrationInvite(Base):
    """Links temporários configuráveis de uso único para Auto-Cadastro Externo de Pessoas."""

    __tablename__ = "pessoas_registration_invites"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    default_role: Mapped[str] = mapped_column(String(40), default="customer", nullable=False)
    roles_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    # Referência solta (sem FK cross-slice) para preservar o Deletion Test entre pessoas e conversa
    conversa_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    invite_mode: Mapped[str] = mapped_column(
        String(32),
        default="basic_person",
        server_default="basic_person",
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    person_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_name: Mapped[str | None] = mapped_column(String(160), nullable=True)


class PessoasFinancialAccount(Base):
    """Chaves PIX e Contas Bancárias vinculadas a uma Pessoa (1:N)."""

    __tablename__ = "pessoas_financial_accounts"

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
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pix_key_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pix_key: Mapped[str | None] = mapped_column(String(180), nullable=True)
    bank_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    agency: Mapped[str | None] = mapped_column(String(30), nullable=True)
    account_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    account_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    holder_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    holder_document: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PessoasTeam(Base):
    """Equipe Operacional de Campo (Comunicação WhatsApp/Telegram e CNL)."""

    __tablename__ = "pessoas_teams"
    __table_args__ = (
        Index("ix_pessoas_teams_workspace_id", "workspace_id"),
        Index("ix_pessoas_teams_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    phone_whatsapp: Mapped[str | None] = mapped_column(String(40), nullable=True)
    phone_telegram: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cnl: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)


class PessoasWorker(Base):
    """Técnico / Colaborador de Campo vinculado a Pessoa, Equipe e Escala/Ponto."""

    __tablename__ = "pessoas_workers"
    __table_args__ = (
        Index("ix_pessoas_workers_workspace_id", "workspace_id"),
        Index("ix_pessoas_workers_person_id", "person_id"),
        Index("ix_pessoas_workers_team_id", "team_id"),
        Index("ix_pessoas_workers_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
        nullable=True,
    )
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_teams.id", ondelete="SET NULL"),
        nullable=True,
    )
    requester_exclusive_person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
        nullable=True,
    )
    code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    cpf: Mapped[str | None] = mapped_column(String(20), nullable=True)
    rg: Mapped[str | None] = mapped_column(String(50), nullable=True)
    mother_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cnpj: Mapped[str | None] = mapped_column(String(24), nullable=True)
    company_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phone_group: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pix: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    contract_type: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_ot: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    odometer_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    balance_start_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    balance_km_start_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    attendance_status: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attendance_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    day_off_status: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    day_off_return_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    inter_journey_status: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    legacy_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)


class PessoasWorkerAttendance(Base):
    """Registro de Ponto / Presença de Técnico de Campo."""

    __tablename__ = "pessoas_worker_attendances"
    __table_args__ = (
        Index("ix_pessoas_worker_attendances_workspace_id", "workspace_id"),
        Index("ix_pessoas_worker_attendances_worker_id", "worker_id"),
        Index("ix_pessoas_worker_attendances_ws_checked_at", "workspace_id", "checked_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    worker_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_workers.id", ondelete="CASCADE"),
        nullable=False,
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    external_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class PessoasWorkerInvoiceType(Base):
    """Tipo de Lançamento / Fatura de Técnico (Crédito ou Débito)."""

    __tablename__ = "pessoas_worker_invoice_types"
    __table_args__ = (
        Index("ix_pessoas_worker_invoice_types_workspace_id", "workspace_id"),
        Index("ix_pessoas_worker_invoice_types_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    operation_type: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )  # 1=crédito, 0 ou -1=débito
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class PessoasWorkerInvoice(Base):
    """Lançamento Financeiro / Fatura de Técnico (Produção, Adiantamento, Reembolso, Desconto)."""

    __tablename__ = "pessoas_worker_invoices"
    __table_args__ = (
        Index("ix_pessoas_worker_invoices_workspace_id", "workspace_id"),
        Index("ix_pessoas_worker_invoices_worker_id", "worker_id"),
        Index("ix_pessoas_worker_invoices_ws_status", "workspace_id", "approval_status", "paid_status"),
        Index("ix_pessoas_worker_invoices_ws_legacy_id", "workspace_id", "legacy_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    worker_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_workers.id", ondelete="CASCADE"),
        nullable=False,
    )
    invoice_type_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_worker_invoice_types.id", ondelete="SET NULL"),
        nullable=True,
    )
    operation_id: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )  # 1=crédito, 0=débito
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    amount_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    reference_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    paid_status: Mapped[int] = mapped_column(
        Integer, default=-1, nullable=False
    )  # -1=Em aberto, 1=Pago
    approval_status: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )  # 1=Pendente, 2=Aprovado, 3=Reprovado, 4=Excluído
    approval_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    legacy_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
