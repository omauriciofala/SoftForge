"""Schemas Pydantic v2 da fatia Skills Hub e MCPs Virtuais."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SkillCatalogSummary(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    is_public: bool
    is_default: bool
    is_active: bool


class SkillCatalogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    description: str
    instructions: str
    is_public: bool
    is_default: bool
    is_active: bool
    skills_count: int = 0
    skill_ids: list[uuid.UUID] = Field(default_factory=list)
    mcp_path: str = ""
    created_at: datetime
    updated_at: datetime


class SkillCatalogCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=100)
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    instructions: str = Field(default="", max_length=8000)
    is_public: bool = False
    is_default: bool = False
    is_active: bool = True
    skill_ids: list[uuid.UUID] = Field(default_factory=list)


class SkillCatalogUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=2, max_length=100)
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    instructions: str | None = Field(default=None, max_length=8000)
    is_public: bool | None = None
    is_default: bool | None = None
    is_active: bool | None = None
    skill_ids: list[uuid.UUID] | None = None


class SkillFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    skill_id: uuid.UUID
    path: str
    mime_type: str
    size_bytes: int
    sha256: str
    content_text: str | None = None
    is_binary: bool = False
    created_at: datetime
    updated_at: datetime


class SkillFileUpsertRequest(BaseModel):
    path: str = Field(min_length=1, max_length=255)
    mime_type: str | None = Field(default=None, max_length=120)
    content_text: str | None = None
    content_b64: str | None = None


class AgentSkillSummaryResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    version: str
    content_sha256: str
    is_public: bool
    is_active: bool
    view_count: int
    download_count: int
    files_count: int = 0
    catalogs: list[SkillCatalogSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AgentSkillDetailResponse(AgentSkillSummaryResponse):
    skill_md: str
    files: list[SkillFileResponse] = Field(default_factory=list)


class AgentSkillCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=2000)
    skill_md: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    version: str = Field(default="1.0.0", max_length=40)
    is_public: bool = False
    is_active: bool = True
    catalog_ids: list[uuid.UUID] = Field(default_factory=list)


class AgentSkillUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    name: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=2000)
    skill_md: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None
    version: str | None = Field(default=None, max_length=40)
    is_public: bool | None = None
    is_active: bool | None = None
    catalog_ids: list[uuid.UUID] | None = None


class SkillArticleSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    title: str
    summary: str
    tags: list[str] = Field(default_factory=list)
    is_published: bool
    is_featured: bool
    view_count: int
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class SkillArticleDetailResponse(SkillArticleSummaryResponse):
    content_md: str


class SkillArticleCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=140)
    title: str = Field(min_length=2, max_length=200)
    summary: str = Field(default="", max_length=2000)
    content_md: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    is_published: bool = False
    is_featured: bool = False


class SkillArticleUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=2, max_length=140)
    title: str | None = Field(default=None, min_length=2, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    content_md: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None
    is_published: bool | None = None
    is_featured: bool | None = None


class SkillsBootstrapResponse(BaseModel):
    workspace_id: uuid.UUID
    total_skills: int
    public_skills: int
    total_catalogs: int
    total_downloads: int
    total_articles: int = 0
    published_articles: int = 0
    skills: list[AgentSkillSummaryResponse]
    catalogs: list[SkillCatalogResponse]
    articles: list[SkillArticleSummaryResponse] = Field(default_factory=list)


class PublicCatalogItem(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    description: str
    instructions: str
    is_default: bool
    skills_count: int
    mcp_path: str


class PublicSkillItem(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    version: str
    content_sha256: str
    view_count: int
    download_count: int
    files_count: int
    catalogs: list[SkillCatalogSummary] = Field(default_factory=list)
    updated_at: datetime
    score: float | None = None


class PublicSkillDetailResponse(PublicSkillItem):
    skill_md: str
    files: list[SkillFileResponse] = Field(default_factory=list)


class PublicBlogArticleItem(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    summary: str
    tags: list[str] = Field(default_factory=list)
    is_featured: bool = False
    view_count: int = 0
    published_at: datetime | None = None
    updated_at: datetime


class PublicBlogArticleDetailResponse(PublicBlogArticleItem):
    content_md: str


class PublicBlogListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    tags: list[str] = Field(default_factory=list)
    items: list[PublicBlogArticleItem] = Field(default_factory=list)


class PublicCatalogListResponse(BaseModel):
    title: str = "Skills Hub"
    mode: str = "catalog"
    total: int
    limit: int
    offset: int
    default_catalog_slug: str | None = None
    tags: list[str] = Field(default_factory=list)
    catalogs: list[PublicCatalogItem] = Field(default_factory=list)
    items: list[PublicSkillItem] = Field(default_factory=list)
    featured_articles: list[PublicBlogArticleItem] = Field(default_factory=list)


class PublicSkillFileContentResponse(BaseModel):
    skill_slug: str
    path: str
    mime_type: str
    size_bytes: int
    sha256: str
    is_binary: bool
    content_text: str | None = None
    content_b64: str | None = None


class SkillImportResultResponse(BaseModel):
    skill: AgentSkillDetailResponse
    imported_files_count: int
    action: str
    extra: dict[str, Any] = Field(default_factory=dict)
