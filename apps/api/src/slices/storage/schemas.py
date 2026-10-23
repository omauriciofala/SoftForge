import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StoredFileResponse(BaseModel):
    """Schema de metadados, vínculo polimórfico e URLs de um arquivo ou mídia armazenado."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    uploaded_by_user_id: uuid.UUID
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

    download_url: str = Field(description="URL para download ou streaming do arquivo")
    thumbnail_url: str | None = Field(default=None, description="URL da miniatura WebP quando imagem")
    created_at: datetime
    updated_at: datetime | None = None


class StoredFileUpdateRequest(BaseModel):
    """Schema para atualização de metadados, classificação e vínculo de um arquivo."""

    filename: str | None = Field(default=None, max_length=255)
    is_public: bool | None = None
    entity_type: str | None = Field(default=None, max_length=100)
    entity_id: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = None
    metadata_json: dict[str, Any] | None = None


class StoredFileListResponse(BaseModel):
    """Schema de listagem de arquivos armazenados com estatísticas agregadas."""

    items: list[StoredFileResponse]
    total: int
    total_bytes: int = Field(default=0, description="Soma do tamanho em bytes dos arquivos listados")


class AvatarUploadResponse(BaseModel):
    """Schema de resposta após upload de foto de perfil / avatar."""

    avatar_url: str = Field(description="URL pública do avatar atualizado")
    file_id: uuid.UUID = Field(description="ID do registro em stored_files")
