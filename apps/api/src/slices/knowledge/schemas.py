import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeDocumentCreate(BaseModel):
    """Payload para ingestão de documento ou texto na base de conhecimento."""

    title: str = Field(..., min_length=1, max_length=255, description="Título ou identificador do documento")
    content: str = Field(..., min_length=1, description="Texto completo a ser fatiado (chunking) e vetorizado")
    source_type: str = Field(default="raw_text", max_length=50, description="Tipo de origem: raw_text, faq, file, etc.")
    file_id: uuid.UUID | None = Field(None, description="ID do arquivo original no Storage, se aplicável")


class KnowledgeChunkResponse(BaseModel):
    """Representação de um chunk de texto indexado."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int
    content: str
    token_count: int
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class KnowledgeDocumentResponse(BaseModel):
    """Representação de um documento com métricas de indexação."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    source_type: str
    file_id: uuid.UUID | None = None
    status: str
    chunks_count: int
    char_count: int
    error_message: str | None = None
    created_by_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentListResponse(BaseModel):
    """Lista paginada de documentos da base de conhecimento."""

    items: list[KnowledgeDocumentResponse]
    total: int
    page: int
    page_size: int


class SemanticSearchRequest(BaseModel):
    """Parâmetros para consulta semântica por similaridade de embeddings."""

    query: str = Field(..., min_length=1, max_length=2000, description="Pergunta ou termo em linguagem natural")
    top_k: int = Field(default=5, ge=1, le=50, description="Quantidade de chunks mais relevantes a retornar")
    threshold: float | None = Field(default=None, ge=0.0, le=1.0, description="Score mínimo de similaridade exigido (0.0 a 1.0)")


class SemanticSearchResultItem(BaseModel):
    """Item de resultado de busca semântica com score de relevância."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    content: str
    chunk_index: int
    similarity: float = Field(..., description="Similaridade calculada por distância de cosseno (1.0 = idêntico)")


class SemanticSearchResponse(BaseModel):
    """Resposta com os trechos mais relevantes encontrados."""

    query: str
    results: list[SemanticSearchResultItem]
    total_found: int
