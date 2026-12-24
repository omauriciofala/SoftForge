from __future__ import annotations

import uuid
from datetime import date, datetime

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
from sqlalchemy.orm import Mapped, mapped_column, validates

from src.core.database import Base
from src.core.slugs import generate_fallback_slug
from src.core.text import normalize_uppercase_text


def normalize_person_name_upper(value: str | None) -> str | None:
    """Normaliza nomes e campos de cadastro para CAIXA ALTA preservando acentos PT-BR."""
    return normalize_uppercase_text(value)


_PERSON_UPPER_FIELD_MAX_LEN: dict[str, int] = {
    "name": 255,
    "profile_name": 255,
    "mother_name": 255,
    "father_name": 255,
    "place_of_birth": 120,
    "pj_cnae": 160,
    "pf_rg": 30,
    "pj_state_number": 40,
    "pj_city_number": 40,
    "addr_street": 255,
    "addr_number": 40,
    "addr_complement": 255,
    "addr_neighborhood": 120,
    "addr_city": 120,
    "addr_state": 10,
}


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

    @validates(*_PERSON_UPPER_FIELD_MAX_LEN.keys())
    def _normalize_upper_fields(self, key: str, value: str | None) -> str | None:
        max_len = _PERSON_UPPER_FIELD_MAX_LEN[key]
        normalized = normalize_uppercase_text(value, max_len=max_len)
        if key == "name":
            return normalized or ""
        return normalized

    @validates("ct_main_email")
    def _normalize_email_field(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip().lower()[:255]
        return cleaned or None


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

    @validates("name", "description")
    def _normalize_upper_fields(self, key: str, value: str | None) -> str | None:
        max_len = 160 if key == "name" else 255
        normalized = normalize_uppercase_text(value, max_len=max_len)
        if key == "name":
            return normalized or ""
        return normalized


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

    @validates("label", "bank_name", "holder_name")
    def _normalize_upper_fields(self, key: str, value: str | None) -> str | None:
        max_len = 160 if key == "holder_name" else 120
        return normalize_uppercase_text(value, max_len=max_len)
