import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base
from src.core.slugs import generate_fallback_slug

if TYPE_CHECKING:
    from src.slices.auth.models import User
    from src.slices.pessoas.models import PessoasPerson
    from src.slices.workspaces.models import Workspace


class StorageFolder(Base):
    """Pasta hierárquica no Gerenciador de Arquivos (escopos 'personal' e 'shared' com ACL)."""

    __tablename__ = "storage_folders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "scope", "slug", name="uq_storage_folders_ws_scope_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("storage_folders.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    scope: Mapped[str] = mapped_column(
        String(30),
        default="shared",
        nullable=False,
        index=True,
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(160),
        nullable=False,
        index=True,
        default=lambda: generate_fallback_slug("pasta", max_length=160),
    )
    color: Mapped[str | None] = mapped_column(String(30), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    acl_rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    is_trashed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    trashed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trashed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    owner: Mapped["User"] = relationship("User", lazy="joined")


class StoredFile(Base):
    """Metadados de arquivo, anexo ou mídia persistido no hub central de Storage (Local / S3 / MinIO)."""

    __tablename__ = "stored_files"
    __table_args__ = (
        Index("ix_stored_files_ws_checksum", "workspace_id", "checksum_sha256"),
        Index(
            "ix_stored_files_ws_trashed_scope_folder",
            "workspace_id",
            "is_trashed",
            "scope",
            "folder_id",
        ),
        Index(
            "ix_stored_files_ws_trashed_updated",
            "workspace_id",
            "is_trashed",
            "updated_at",
            "created_at",
        ),
        Index(
            "ix_stored_files_ws_tier_accessed",
            "workspace_id",
            "storage_tier",
            "pin_local",
            "last_accessed_at",
        ),
    )

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("storage_folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    scope: Mapped[str] = mapped_column(
        String(30),
        default="shared",
        nullable=False,
        index=True,
    )
    code: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        index=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream", nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(50), default="local", nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    # Vínculo polimórfico para consumo por módulos (ex: project, dev_task, whatsapp, knowledge)
    entity_type: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    # Pipeline de processamento de imagens e integridade binária
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Ciclo de vida Local <-> Google Drive (Tiering > 60 dias, ADR-0022)
    storage_tier: Mapped[str] = mapped_column(
        String(20),
        default="local",
        server_default="local",
        nullable=False,
        index=True,
    )
    cloud_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cloud_remote_path: Mapped[str | None] = mapped_column(String(600), nullable=True)
    cloud_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    cloud_verified_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    offloaded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    pin_local: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
        index=True,
    )
    cloud_sync_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Lixeira com restauração
    is_trashed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    trashed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trashed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    user: Mapped["User"] = relationship("User", lazy="joined")
    workspace: Mapped["Workspace | None"] = relationship("Workspace", lazy="selectin")
    person_links: Mapped[list["StorageFilePersonLink"]] = relationship(
        "StorageFilePersonLink",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    module_links: Mapped[list["StorageFileModuleLink"]] = relationship(
        "StorageFileModuleLink",
        lazy="selectin",
        cascade="all, delete-orphan",
    )


class StorageFileModuleLink(Base):
    """Vínculo multi-origem de um Arquivo (StoredFile) com conversas, grupos ou entidades de módulos (ADR-0008)."""

    __tablename__ = "storage_file_module_links"
    __table_args__ = (
        Index(
            "ix_storage_file_module_links_ws_mod_ctx",
            "workspace_id",
            "module_key",
            "context_group",
            "context_id",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    module_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    context_group: Mapped[str] = mapped_column(
        String(60),
        default="entity",
        server_default="entity",
        nullable=False,
        index=True,
    )
    context_id: Mapped[str] = mapped_column(
        String(140),
        default="",
        server_default="",
        nullable=False,
        index=True,
    )
    context_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    target_route: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_ref: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    sender_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    caption: Mapped[str | None] = mapped_column(String(500), nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )


class StorageFilePersonLink(Base):
    """Vínculo N:N enriquecido entre um Documento/Arquivo (StoredFile) e uma Pessoa (PessoasPerson)."""

    __tablename__ = "storage_file_person_links"
    __table_args__ = (
        UniqueConstraint("workspace_id", "file_id", "person_id", name="uq_storage_file_person_link"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("pessoas_persons.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role_label: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    expires_at: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    person: Mapped["PessoasPerson"] = relationship("PessoasPerson", lazy="joined")


class StorageShareLink(Base):
    """Link público temporário de compartilhamento de arquivo ou pasta (estilo FileBrowser Quantum)."""

    __tablename__ = "storage_share_links"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("storage_folders.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    max_downloads: Mapped[int | None] = mapped_column(Integer, nullable=True)
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    creator: Mapped["User"] = relationship("User", lazy="joined")
    file: Mapped["StoredFile | None"] = relationship("StoredFile", lazy="joined")
    folder: Mapped["StorageFolder | None"] = relationship("StorageFolder", lazy="joined")


class StorageCloudPolicy(Base):
    """Política de sincronização aditiva e retenção local->nuvem por Workspace (ADR-0022)."""

    __tablename__ = "storage_cloud_policies"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(
        String(40),
        default="rclone_gdrive",
        server_default="rclone_gdrive",
        nullable=False,
    )
    remote_base: Mapped[str | None] = mapped_column(String(300), nullable=True)
    retention_days: Mapped[int] = mapped_column(
        Integer,
        default=60,
        server_default="60",
        nullable=False,
    )
    auto_sync_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    auto_offload_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    last_sync_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_offload_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_run_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
