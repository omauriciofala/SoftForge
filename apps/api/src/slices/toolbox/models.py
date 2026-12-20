"""Modelos SQLAlchemy 2.0 da fatia `toolbox` (Importador de E-mails)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base


class ToolboxWorkspaceOAuthConfig(Base):
    """Configuração OAuth opcional por Workspace e Provedor (override sobre variáveis globais)."""

    __tablename__ = "toolbox_oauth_configs"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "provider",
            name="uq_toolbox_oauth_configs_ws_provider",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), default="google", nullable=False)
    client_id: Mapped[str] = mapped_column(String(255), nullable=False)
    client_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    capabilities_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )


class ToolboxMailConnection(Base):
    """Conexão autenticada de origem (Google OAuth 2.0 ou IMAP) com credencial cifrada."""

    __tablename__ = "toolbox_mail_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(
        String(32),
        index=True,
        nullable=False,
    )  # gmail_oauth | gmail_imap | imap
    source_email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    imap_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    imap_port: Mapped[int] = mapped_column(Integer, default=993, nullable=False)
    imap_security: Mapped[str] = mapped_column(String(16), default="ssl", nullable=False)
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        default="connected",
        index=True,
        nullable=False,
    )  # connected | error
    last_tested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    folders_cache_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )

    jobs: Mapped[list[ToolboxMailImportJob]] = relationship(
        "ToolboxMailImportJob",
        back_populates="connection",
        lazy="selectin",
    )


class ToolboxMailImportJob(Base):
    """Execução assíncrona de importação de caixa postal externa para o Stalwart."""

    __tablename__ = "toolbox_mail_import_jobs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "toolbox_mail_connections.id",
            name="fk_toolbox_import_jobs_connection_id",
            ondelete="SET NULL",
        ),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    # Soft-link sem FK dura para webmail_accounts.id (preserva Deletion Test — ADR-0007)
    target_webmail_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    target_email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    source_email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | running | paused | completed | completed_with_errors | failed | cancelled
    options_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    cursor_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    total_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bytes_imported: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    current_folder: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    runs_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    connection: Mapped[ToolboxMailConnection | None] = relationship(
        "ToolboxMailConnection",
        back_populates="jobs",
    )
    items: Mapped[list[ToolboxMailImportItem]] = relationship(
        "ToolboxMailImportItem",
        back_populates="job",
        cascade="all, delete-orphan",
        lazy="noload",
    )


class ToolboxMailImportItem(Base):
    """Registro idempotente por mensagem importada/falhada (evita duplicatas em retomada e delta)."""

    __tablename__ = "toolbox_mail_import_items"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "source_email",
            "target_email",
            "external_key",
            name="uq_toolbox_import_item_dedup",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("toolbox_mail_import_jobs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    target_email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    external_key: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    message_id_header: Mapped[str | None] = mapped_column(String(512), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    stalwart_email_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        default="imported",
        index=True,
        nullable=False,
    )  # imported | skipped_duplicate | skipped_too_large | failed
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    job: Mapped[ToolboxMailImportJob] = relationship("ToolboxMailImportJob", back_populates="items")


class ToolboxErpConnection(Base):
    """Conexão OAuth 2.0 autenticada com ERP externo (Conta Azul API v2) com tokens cifrados."""

    __tablename__ = "toolbox_erp_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(
        String(32),
        default="conta_azul",
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    external_company_id: Mapped[str | None] = mapped_column(
        String(120),
        index=True,
        nullable=True,
    )
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    company_document: Mapped[str | None] = mapped_column(String(32), nullable=True)
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        default="connected",
        index=True,
        nullable=False,
    )  # connected | expired | error
    last_tested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )

    jobs: Mapped[list[ToolboxErpImportJob]] = relationship(
        "ToolboxErpImportJob",
        back_populates="connection",
        lazy="selectin",
    )


class ToolboxErpImportJob(Base):
    """Execução assíncrona em lotes de importação do Conta Azul para Pessoas e Finanças."""

    __tablename__ = "toolbox_erp_import_jobs"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "toolbox_erp_connections.id",
            name="fk_toolbox_erp_import_jobs_connection_id",
            ondelete="SET NULL",
        ),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(
        String(32),
        default="conta_azul",
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | running | paused | completed | completed_with_errors | failed | cancelled
    options_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    cursor_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    stats_by_entity_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    total_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_stage: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    runs_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    connection: Mapped[ToolboxErpConnection | None] = relationship(
        "ToolboxErpConnection",
        back_populates="jobs",
    )
    items: Mapped[list[ToolboxErpImportItem]] = relationship(
        "ToolboxErpImportItem",
        back_populates="job",
        cascade="all, delete-orphan",
        lazy="noload",
    )


class ToolboxErpImportItem(Base):
    """Log detalhado por registro processado ou falhado em uma importação ERP."""

    __tablename__ = "toolbox_erp_import_items"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("toolbox_erp_import_jobs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    display_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Soft-link Uuid sem FK cross-slice para preservar Deletion Test (ADR-0007)
    local_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        default="created",
        index=True,
        nullable=False,
    )  # created | updated | skipped | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    job: Mapped[ToolboxErpImportJob] = relationship("ToolboxErpImportJob", back_populates="items")


class ToolboxErpExternalLink(Base):
    """Mapa persistente de idempotência ligando ID externo do ERP ao UUID local no SoftForge."""

    __tablename__ = "toolbox_erp_external_links"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "connection_id",
            "entity_type",
            "external_id",
            name="uq_toolbox_erp_ext_link",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("toolbox_erp_connections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(
        String(32),
        default="conta_azul",
        index=True,
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    # Soft-link Uuid sem FK cross-slice para preservar Deletion Test (ADR-0007)
    local_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    external_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class ToolboxErpAttachment(Base):
    """Catálogo persistente de anexos de parcelas/baixas do ERP e vínculo com Storage Hub."""

    __tablename__ = "toolbox_erp_attachments"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "provider",
            "external_parcela_id",
            "external_attachment_id",
            name="uq_toolbox_erp_attachment",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "toolbox_erp_connections.id",
            name="fk_toolbox_erp_attachments_connection_id",
            ondelete="SET NULL",
        ),
        index=True,
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(
        String(32),
        default="conta_azul",
        index=True,
        nullable=False,
    )
    external_attachment_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(160), index=True, nullable=True)
    external_parcela_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    external_baixa_id: Mapped[str | None] = mapped_column(String(160), index=True, nullable=True)
    source_scope: Mapped[str] = mapped_column(
        String(24),
        default="parcela",
        nullable=False,
    )  # parcela | baixa
    # Soft-links Uuid sem FK cross-slice para preservar Deletion Test (ADR-0007)
    entry_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True, nullable=False)
    entry_type: Mapped[str] = mapped_column(
        String(24),
        default="payable",
        nullable=False,
    )  # payable | receivable
    entry_description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entry_due_date: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    person_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_filename: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    attachment_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content_kind: Mapped[str] = mapped_column(
        String(24),
        default="FILE",
        nullable=False,
    )  # FILE | LINK
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        default="pending_file",
        index=True,
        nullable=False,
    )  # pending_file | linked | external_link | download_failed
    stored_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
