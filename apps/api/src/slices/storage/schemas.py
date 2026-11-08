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
    is_text_editable: bool = False
    is_spreadsheet_previewable: bool = False
    host_file_path: str | None = Field(default=None, description="Caminho físico absoluto do arquivo no servidor (/var/repo/...)")
    linked_persons: list[StorageFilePersonLinkResponse] = Field(
        default_factory=list,
        description="Lista de Pessoas vinculadas a este documento (N:N enriquecido)",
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
    color: str | None = None
    description: str | None = None
    acl_rules: dict[str, Any] = Field(default_factory=dict)
    effective_permissions: FolderEffectivePermissions = Field(default_factory=FolderEffectivePermissions)
    files_count: int = 0
    subfolders_count: int = 0


class StorageBreadcrumbItem(BaseModel):
    id: uuid.UUID | None = None
    name: str
    scope: str


class StorageModuleBucketSummary(BaseModel):
    module_key: str
    module_label: str
    files_count: int
    total_bytes: int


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
    host_repository_path: str = "/var/repo/softforge.redepronta.com/uploads"
    workspace_repository_path: str = ""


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

