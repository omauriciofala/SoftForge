import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FolderEffectivePermissions(BaseModel):
    can_view: bool = True
    can_upload: bool = True
    can_edit: bool = True
    can_delete: bool = True
    can_share: bool = True
    can_manage_acl: bool = False


class StorageFilePersonLinkInput(BaseModel):
    """Entrada para vincular uma Pessoa a um Documento/Arquivo com papel e validade opcionais."""

    person_id: uuid.UUID
    role_label: str | None = Field(
        default=None,
        max_length=100,
        description="Papel da pessoa no documento (ex: Titular, Contratante, Contratada, Sócio, Testemunha)",
    )
    expires_at: date | None = Field(
        default=None,
        description="Data opcional de validade/vencimento do documento (YYYY-MM-DD)",
    )
    notes: str | None = Field(
        default=None,
        max_length=500,
        description="Observação curta sobre o vínculo",
    )


class StorageFilePersonLinkResponse(BaseModel):
    """Representação de uma Pessoa vinculada a um Documento/Arquivo."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    file_id: uuid.UUID
    person_id: uuid.UUID
    person_code: int | None = None
    person_name: str
    person_profile_name: str | None = None
    person_type: str = "PF"
    person_doc_num: str | None = None
    role_label: str | None = None
    expires_at: date | None = None
    notes: str | None = None
    created_at: datetime | None = None


class StorageFilePersonsReplaceRequest(BaseModel):
    """Substitui a lista completa de Pessoas vinculadas a um arquivo (N:N)."""

    links: list[StorageFilePersonLinkInput] = Field(default_factory=list)


class StorageFileModuleLinkCreateRequest(BaseModel):
    """Cria ou atualiza um vínculo OmniChannel Zero-Cópia de um arquivo existente com um módulo/entidade (ADR-0010)."""

    module_key: str = Field(
        min_length=2,
        max_length=60,
        description="Módulo de destino (ex: conversa, whatsapp, tickets, suprimentos, financas, projects, pessoas)",
    )
    context_group: str = Field(
        default="entity",
        max_length=60,
        description="Subpasta lógica no módulo (ex: deals, bookings, chamados, tarefas, acionamentos, direct, groups)",
    )
    context_id: str = Field(
        min_length=1,
        max_length=140,
        description="ID ou código da entidade vinculada (ex: ID do negócio, chamado, agendamento ou obra)",
    )
    context_label: str | None = Field(
        default=None,
        max_length=255,
        description="Título legível da entidade vinculada",
    )
    target_route: str | None = Field(
        default=None,
        max_length=500,
        description="Rota interna opcional de navegação (ex: /crm/negocios, /tkt/chamados)",
    )
    external_ref: str | None = Field(default=None, max_length=160)
    caption: str | None = Field(default=None, max_length=500)


class StorageFileModuleLinkResponse(BaseModel):
    """Representação de uma origem/ocorrência de módulo vinculada a um arquivo (ADR-0008)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    file_id: uuid.UUID
    module_key: str
    module_label: str = ""
    context_group: str = "entity"
    context_group_label: str = ""
    context_id: str = ""
    context_label: str | None = None
    target_route: str | None = None
    external_ref: str | None = None
    sender_name: str | None = None
    caption: str | None = None
    occurred_at: datetime | None = None
    created_at: datetime | None = None


class StoredFileResponse(BaseModel):
    """Schema de metadados, vínculo polimórfico e URLs de um arquivo ou mídia armazenado."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str = Field(default="", description="Código curto alfanumérico do arquivo para uso por agentes (ex: ARQ-7F3A)")
    workspace_id: uuid.UUID | None = None
    uploaded_by_user_id: uuid.UUID
    uploaded_by_name: str | None = None
    folder_id: uuid.UUID | None = None
    scope: str = "shared"
    filename: str
    content_type: str
    file_size_bytes: int
    storage_backend: str
    is_public: bool

    entity_type: str | None = Field(default=None, description="Módulo ou tipo da entidade vinculada")
    entity_id: str | None = Field(default=None, description="ID da entidade vinculada no módulo")
    category: str | None = Field(default=None, description="Categoria ou pasta lógica do anexo")
    description: str | None = Field(default=None, description="Descrição ou legenda técnica")
    tags: list[str] = Field(default_factory=list, description="Lista de tags do anexo")
    metadata_json: dict[str, Any] = Field(default_factory=dict, description="Metadados extras do módulo")

    checksum_sha256: str | None = Field(default=None, description="Hash SHA-256 do arquivo")
    width: int | None = Field(default=None, description="Largura da imagem em pixels")
    height: int | None = Field(default=None, description="Altura da imagem em pixels")

    is_trashed: bool = False
    trashed_at: datetime | None = None
    is_protected_vault: bool = Field(
        default=False,
        description="Indica se o arquivo pertence ao Acervo Protegido OmniChannel/WhatsApp ou possui vínculos ativos",
    )
    storage_tier: str = Field(
        default="local",
        description="Ciclo de armazenamento: 'local' | 'synced' | 'cloud_only'",
    )
    cloud_provider: str | None = None
    cloud_remote_path: str | None = None
    cloud_synced_at: datetime | None = None
    offloaded_at: datetime | None = None
    last_accessed_at: datetime | None = None
    pin_local: bool = False
    cloud_sync_error: str | None = None
    active_links_count: int = 0
    is_text_editable: bool = False
    is_spreadsheet_previewable: bool = False
    host_file_path: str | None = Field(default=None, description="Caminho físico absoluto do arquivo no servidor (/var/repo/...)")
    linked_persons: list[StorageFilePersonLinkResponse] = Field(
        default_factory=list,
        description="Lista de Pessoas vinculadas a este documento (N:N enriquecido)",
    )
    module_links: list[StorageFileModuleLinkResponse] = Field(
        default_factory=list,
        description="Lista de origens/ocorrências nos módulos de negócio (Conversa 1:1, Grupos, Tickets, Suprimentos, etc.)",
    )

    download_url: str = Field(description="URL para download ou streaming do arquivo")
    thumbnail_url: str | None = Field(default=None, description="URL da miniatura WebP quando imagem")
    created_at: datetime
    updated_at: datetime | None = None


class StoredFileUpdateRequest(BaseModel):
    """Schema para atualização de metadados, pasta, classificação e vínculo de um arquivo."""

    code: str | None = Field(default=None, max_length=32)
    filename: str | None = Field(default=None, max_length=255)
    folder_id: uuid.UUID | None = None
    scope: str | None = Field(default=None, max_length=30)
    is_public: bool | None = None
    entity_type: str | None = Field(default=None, max_length=100)
    entity_id: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = None
    metadata_json: dict[str, Any] | None = None
    is_trashed: bool | None = None
    person_links: list[StorageFilePersonLinkInput] | None = None


class StoredFileListResponse(BaseModel):
    """Schema de listagem de arquivos armazenados com estatísticas agregadas."""

    items: list[StoredFileResponse]
    total: int
    total_bytes: int = Field(default=0, description="Soma do tamanho em bytes dos arquivos listados")


class AvatarUploadResponse(BaseModel):
    """Schema de resposta após upload de foto de perfil / avatar."""

    avatar_url: str = Field(description="URL pública do avatar atualizado")
    file_id: uuid.UUID = Field(description="ID do registro em stored_files")


class StorageFolderCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    parent_id: uuid.UUID | None = None
    scope: str = Field(default="shared", description="'personal' ou 'shared'")
    color: str | None = Field(default="sky", max_length=30)
    description: str | None = Field(default=None, max_length=500)
    acl_rules: dict[str, Any] = Field(default_factory=dict)


class StorageFolderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    parent_id: uuid.UUID | None = None
    move_to_root: bool = False
    color: str | None = Field(default=None, max_length=30)
    description: str | None = Field(default=None, max_length=500)
    acl_rules: dict[str, Any] | None = None
    is_trashed: bool | None = None


class StorageFolderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    parent_id: uuid.UUID | None = None
    scope: str
    owner_user_id: uuid.UUID
    owner_name: str | None = None
    name: str
    slug: str = ""
    color: str | None = None
    description: str | None = None
    acl_rules: dict[str, Any] = Field(default_factory=dict)
    is_trashed: bool = False
    trashed_at: datetime | None = None
    subfolders_count: int = 0
    files_count: int = 0
    total_bytes: int = 0
    effective_permissions: FolderEffectivePermissions = Field(default_factory=FolderEffectivePermissions)
    created_at: datetime
    updated_at: datetime | None = None


class StorageFolderTreeNode(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None = None
    scope: str
    name: str
    slug: str = ""
    color: str | None = None
    description: str | None = None
    acl_rules: dict[str, Any] = Field(default_factory=dict)
    effective_permissions: FolderEffectivePermissions = Field(default_factory=FolderEffectivePermissions)
    files_count: int = 0
    subfolders_count: int = 0


class StorageBreadcrumbItem(BaseModel):
    id: uuid.UUID | None = None
    name: str
    slug: str = ""
    scope: str


class StorageModuleContextItem(BaseModel):
    context_group: str
    context_group_label: str
    context_id: str
    context_label: str
    target_route: str | None = None
    files_count: int = 0
    total_bytes: int = 0
    last_activity_at: datetime | None = None


class StorageModuleGroupSummary(BaseModel):
    context_group: str
    context_group_label: str
    files_count: int = 0
    total_bytes: int = 0
    items: list[StorageModuleContextItem] = Field(default_factory=list)


class StorageModuleBucketSummary(BaseModel):
    module_key: str
    module_slug: str = ""
    module_label: str
    files_count: int
    total_bytes: int
    groups: list[StorageModuleGroupSummary] = Field(default_factory=list)


class StorageExplorerStats(BaseModel):
    personal_bytes: int = 0
    shared_bytes: int = 0
    module_bytes: int = 0
    trash_bytes: int = 0
    personal_files_count: int = 0
    shared_files_count: int = 0
    module_files_count: int = 0
    trash_files_count: int = 0
    personal_folders_count: int = 0
    shared_folders_count: int = 0
    total_files: int = 0
    total_folders: int = 0
    active_shares: int = 0
    host_repository_path: str = "/var/repo/sf.redepronta.com/uploads"
    workspace_repository_path: str = ""
    local_only_count: int = 0
    local_only_bytes: int = 0
    synced_count: int = 0
    synced_bytes: int = 0
    cloud_only_count: int = 0
    cloud_only_bytes: int = 0
    pinned_count: int = 0
    saved_local_bytes: int = 0
    retention_days: int = 60
    cloud_enabled: bool = False
    last_sync_run_at: datetime | None = None
    last_offload_run_at: datetime | None = None


class StorageExplorerResponse(BaseModel):
    scope: str
    current_folder: StorageFolderResponse | None = None
    breadcrumbs: list[StorageBreadcrumbItem] = Field(default_factory=list)
    effective_permissions: FolderEffectivePermissions = Field(default_factory=FolderEffectivePermissions)
    folder_tree: list[StorageFolderTreeNode] = Field(default_factory=list)
    folders: list[StorageFolderResponse] = Field(default_factory=list)
    files: list[StoredFileResponse] = Field(default_factory=list)
    module_buckets: list[StorageModuleBucketSummary] = Field(default_factory=list)
    stats: StorageExplorerStats = Field(default_factory=StorageExplorerStats)


class StorageTextFileCreateRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content: str = Field(default="")
    folder_id: uuid.UUID | None = None
    scope: str = Field(default="shared")
    content_type: str | None = Field(default=None)
    description: str | None = Field(default=None, max_length=500)
    person_links: list[StorageFilePersonLinkInput] | None = None


class StorageTextFileUpdateRequest(BaseModel):
    content: str
    filename: str | None = Field(default=None, max_length=255)


class StorageTextFileContentResponse(BaseModel):
    file_id: uuid.UUID
    code: str = Field(default="", description="Código curto do arquivo (ex: ARQ-7F3A)")
    filename: str
    content_type: str
    file_size_bytes: int
    content: str
    host_file_path: str | None = Field(default=None, description="Caminho físico absoluto do arquivo no servidor (/var/repo/...)")
    updated_at: datetime | None = None


class StorageSpreadsheetSheetPreview(BaseModel):
    """Aba (Sheet) de uma planilha com linhas e células extraídas para preview tabular."""

    name: str
    total_rows: int = 0
    total_cols: int = 0
    truncated: bool = False
    rows: list[list[str]] = Field(default_factory=list)


class StorageSpreadsheetPreviewResponse(BaseModel):
    """Resposta do preview estruturado de arquivos de planilha (.xlsx, .xlsm, .ods, .xls)."""

    file_id: uuid.UUID
    code: str = Field(default="", description="Código curto do arquivo (ex: ARQ-7F3A)")
    filename: str
    content_type: str
    file_size_bytes: int
    max_rows_per_sheet: int = 500
    sheets: list[StorageSpreadsheetSheetPreview] = Field(default_factory=list)
    host_file_path: str | None = Field(default=None, description="Caminho físico absoluto do arquivo no servidor (/var/repo/...)")
    updated_at: datetime | None = None


class StorageBatchActionRequest(BaseModel):
    action: str = Field(..., description="'trash' | 'restore' | 'delete_permanent' | 'move'")
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    folder_ids: list[uuid.UUID] = Field(default_factory=list)
    target_folder_id: uuid.UUID | None = None
    target_scope: str | None = None
    force_purge: bool = False


class StorageBatchActionResponse(BaseModel):
    action: str
    affected_files: int
    affected_folders: int


class StorageZipDownloadRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    folder_ids: list[uuid.UUID] = Field(default_factory=list)
    archive_name: str | None = Field(default=None)


class StorageShareLinkCreateRequest(BaseModel):
    file_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=128)
    expires_in_hours: int | None = Field(default=None, ge=1, le=8760)
    max_downloads: int | None = Field(default=None, ge=1, le=100000)


class StorageShareLinkUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    expires_in_hours: int | None = Field(default=None, ge=1, le=8760)
    clear_expiration: bool = Field(default=False)
    password: str | None = Field(default=None, max_length=128)
    clear_password: bool = Field(default=False)


class StorageShareLinkResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    token: str
    share_url: str
    file_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    target_name: str
    target_type: str
    title: str | None = None
    has_password: bool = False
    expires_at: datetime | None = None
    max_downloads: int | None = None
    download_count: int = 0
    is_active: bool = True
    is_expired: bool = False
    created_by_name: str | None = None
    created_at: datetime


class StoragePublicShareInfoResponse(BaseModel):
    token: str
    title: str | None = None
    target_name: str
    target_type: str
    content_type: str | None = None
    file_size_bytes: int | None = None
    has_password: bool = False
    expires_at: datetime | None = None
    max_downloads: int | None = None
    download_count: int = 0
    is_expired: bool = False


class StorageShareAccessRequest(BaseModel):
    password: str | None = None


# =============================================================================
# SERVIDOR (REPO) — NAVEGADOR E GESTÃO DIRETA DE /var/repo/
# =============================================================================


class StorageRepoBreadcrumbItem(BaseModel):
    name: str
    path: str


class StorageRepoTreeNode(BaseModel):
    name: str
    path: str
    parent_path: str | None = None
    subfolders_count: int = 0
    files_count: int = 0
    is_symlink: bool = False


class StorageRepoFolderItem(BaseModel):
    name: str
    path: str
    parent_path: str | None = None
    host_path: str
    subfolders_count: int = 0
    files_count: int = 0
    total_bytes: int = 0
    is_symlink: bool = False
    updated_at: datetime | None = None


class StorageRepoFileItem(BaseModel):
    code: str = Field(default="", description="Código curto determinístico do arquivo em /var/repo/ (ex: REPO-4A8F)")
    name: str
    path: str
    parent_path: str = ""
    host_path: str
    content_type: str
    file_size_bytes: int
    is_text_editable: bool = False
    is_spreadsheet_previewable: bool = False
    download_url: str
    updated_at: datetime | None = None


class StorageRepoStats(BaseModel):
    root_path: str = "/var/repo"
    top_folders_count: int = 0
    current_folders_count: int = 0
    current_files_count: int = 0
    current_total_bytes: int = 0


class StorageRepoExplorerResponse(BaseModel):
    root_path: str = "/var/repo"
    current_path: str = ""
    current_name: str = "Servidor (/var/repo)"
    breadcrumbs: list[StorageRepoBreadcrumbItem] = Field(default_factory=list)
    effective_permissions: FolderEffectivePermissions = Field(default_factory=FolderEffectivePermissions)
    folder_tree: list[StorageRepoTreeNode] = Field(default_factory=list)
    folders: list[StorageRepoFolderItem] = Field(default_factory=list)
    files: list[StorageRepoFileItem] = Field(default_factory=list)
    stats: StorageRepoStats = Field(default_factory=StorageRepoStats)


class StorageRepoCreateFolderRequest(BaseModel):
    parent_path: str = Field(default="", max_length=1000)
    name: str = Field(..., min_length=1, max_length=255)


class StorageRepoRenameItemRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)
    new_name: str = Field(..., min_length=1, max_length=255)


class StorageRepoTextSaveRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000, description="Caminho relativo em /var/repo/ (ou diretório + filename ao criar)")
    content: str = Field(default="")
    new_name: str | None = Field(default=None, max_length=255)


class StorageRepoTextResponse(BaseModel):
    code: str
    name: str
    path: str
    host_path: str
    content_type: str
    file_size_bytes: int
    content: str
    updated_at: datetime | None = None


class StorageRepoZipRequest(BaseModel):
    paths: list[str] = Field(default_factory=list)
    archive_name: str | None = Field(default="servidor-repo.zip")


class StorageQuickShareTextRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=500_000)
    format: str = Field(default="md", description="'md' ou 'txt'")
    filename: str | None = Field(default=None, max_length=255)
    title: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=128)
    expires_in_hours: int | None = Field(default=None, ge=1, le=8760)
    max_downloads: int | None = Field(default=None, ge=1, le=100000)


class StorageQuickShareResponse(BaseModel):
    file: StoredFileResponse
    share: StorageShareLinkResponse
    folder_id: uuid.UUID
    folder_name: str


class StorageFilePinRequest(BaseModel):
    pin_local: bool


class StorageCloudPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    workspace_id: uuid.UUID
    enabled: bool = True
    provider: str = "rclone_gdrive"
    remote_base: str | None = None
    effective_remote_base: str = ""
    retention_days: int = 60
    auto_sync_enabled: bool = True
    auto_offload_enabled: bool = True
    last_sync_run_at: datetime | None = None
    last_offload_run_at: datetime | None = None
    last_run_summary_json: dict[str, Any] = Field(default_factory=dict)


class StorageCloudPolicyUpdateRequest(BaseModel):
    enabled: bool | None = None
    remote_base: str | None = Field(default=None, max_length=300)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    auto_sync_enabled: bool | None = None
    auto_offload_enabled: bool | None = None


class StorageCloudStatusResponse(BaseModel):
    cloud_enabled: bool = False
    driver_online: bool = False
    driver_message: str = ""
    policy: StorageCloudPolicyResponse
    local_only_count: int = 0
    local_only_bytes: int = 0
    synced_count: int = 0
    synced_bytes: int = 0
    cloud_only_count: int = 0
    cloud_only_bytes: int = 0
    pinned_count: int = 0
    saved_local_bytes: int = 0
    eligible_offload_count: int = 0
    eligible_offload_bytes: int = 0
    legacy_layout_count: int = 0


class StorageCloudActionSummary(BaseModel):
    action: str
    dry_run: bool = False
    processed: int = 0
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0
    bytes_freed: int = 0
    errors: list[str] = Field(default_factory=list)
    message: str = ""



