from __future__ import annotations

import uuid

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class WebmailDomain(Base):
    """Domínio de e-mail gerenciado no Stalwart e vinculado a um Workspace."""

    __tablename__ = "webmail_domains"
    __table_args__ = (
        UniqueConstraint("workspace_id", "domain_name", name="uq_webmail_domain_ws_name"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    domain_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    stalwart_domain_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dns_zone_cache: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    accounts: Mapped[list[WebmailAccount]] = relationship(
        "WebmailAccount",
        back_populates="domain",
        lazy="selectin",
    )


class WebmailAccount(Base):
    """Caixa postal Stalwart (individual 1:1 ou compartilhada de equipe) vinculada ao Workspace."""

    __tablename__ = "webmail_accounts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "email_address", name="uq_webmail_account_ws_email"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    domain_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("webmail_domains.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    email_address: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    stalwart_account_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    account_type: Mapped[str] = mapped_column(
        String(20),
        default="shared",
        index=True,
        nullable=False,
    )  # personal | shared
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    # Soft-link opcional para pessoas_persons.id sem FK dura (preserva Deletion Test — ADR-0007)
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    aliases_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    quota_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    used_quota_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    domain: Mapped[WebmailDomain | None] = relationship("WebmailDomain", back_populates="accounts")
    members: Mapped[list[WebmailAccountMember]] = relationship(
        "WebmailAccountMember",
        back_populates="account",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class WebmailAccountMember(Base):
    """Permissão granular de acesso de um membro do Workspace a uma caixa postal."""

    __tablename__ = "webmail_account_members"
    __table_args__ = (
        UniqueConstraint("account_id", "user_id", name="uq_webmail_account_member"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("webmail_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    can_send: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    can_manage: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    account: Mapped[WebmailAccount] = relationship("WebmailAccount", back_populates="members")


class WebmailSignature(Base):
    """Assinatura HTML/Texto por conta de e-mail e/ou por membro em caixas compartilhadas."""

    __tablename__ = "webmail_signatures"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("webmail_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sender_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    html_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    text_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
