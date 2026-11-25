"""Schemas Pydantic v2 da fatia Docs (Estantes, Livros, Capítulos, Páginas, Revisões e Portal)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocsVisibility = Literal["public", "internal"]
DocsPageStatus = Literal["draft", "published"]
DocsSearchEntityType = Literal["shelf", "book", "chapter", "page"]


class DocsShelfBookRef(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    description: str = ""
    cover_url: str | None = None
    visibility: DocsVisibility
    is_developer_manual: bool = False
    pages_count: int = 0


class DocsShelfSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    description: str
    cover_file_id: uuid.UUID | None = None
    cover_url: str | None = None
    visibility: DocsVisibility
    sort_order: int
    tags: list[str] = Field(default_factory=list)
    is_active: bool
    books_count: int = 0
    books: list[DocsShelfBookRef] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DocsShelfCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=140)
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    cover_file_id: uuid.UUID | None = None
    visibility: DocsVisibility = "internal"
    sort_order: int = 0
    tags: list[str] = Field(default_factory=list)
    is_active: bool = True
    book_ids: list[uuid.UUID] = Field(default_factory=list)


class DocsShelfUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=1, max_length=140)
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    cover_file_id: uuid.UUID | None = None
    visibility: DocsVisibility | None = None
    sort_order: int | None = None
    tags: list[str] | None = None
    is_active: bool | None = None
    book_ids: list[uuid.UUID] | None = None


class DocsBookSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    description: str
    cover_file_id: uuid.UUID | None = None
    cover_url: str | None = None
    visibility: DocsVisibility
    is_developer_manual: bool
    sort_order: int
    tags: list[str] = Field(default_factory=list)
    is_active: bool
    shelf_ids: list[uuid.UUID] = Field(default_factory=list)
    shelf_slugs: list[str] = Field(default_factory=list)
    chapters_count: int = 0
    pages_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocsShelfDetailResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    description: str
    cover_file_id: uuid.UUID | None = None
    cover_url: str | None = None
    visibility: DocsVisibility
    sort_order: int
    tags: list[str] = Field(default_factory=list)
    is_active: bool
    books_count: int = 0
    books: list[DocsBookSummaryResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DocsBookCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=140)
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    cover_file_id: uuid.UUID | None = None
    visibility: DocsVisibility = "internal"
    is_developer_manual: bool = False
    sort_order: int = 0
    tags: list[str] = Field(default_factory=list)
    is_active: bool = True
    shelf_ids: list[uuid.UUID] = Field(default_factory=list)


class DocsBookUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=1, max_length=140)
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    cover_file_id: uuid.UUID | None = None
    visibility: DocsVisibility | None = None
    is_developer_manual: bool | None = None
    sort_order: int | None = None
    tags: list[str] | None = None
    is_active: bool | None = None
    shelf_ids: list[uuid.UUID] | None = None


class DocsPageSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    book_id: uuid.UUID
    chapter_id: uuid.UUID | None = None
    slug: str
    title: str
    summary: str
    visibility: DocsVisibility
    status: DocsPageStatus
    sort_order: int
    tags: list[str] = Field(default_factory=list)
    current_revision_number: int
    view_count: int
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocsChapterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    book_id: uuid.UUID
    slug: str
    name: str
    description: str
    sort_order: int
    tags: list[str] = Field(default_factory=list)
    pages: list[DocsPageSummaryResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DocsChapterCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=140)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    sort_order: int = 0
    tags: list[str] = Field(default_factory=list)


class DocsChapterUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=1, max_length=140)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    sort_order: int | None = None
    tags: list[str] | None = None


class DocsBookTreeResponse(DocsBookSummaryResponse):
    chapters: list[DocsChapterResponse] = Field(default_factory=list)
    loose_pages: list[DocsPageSummaryResponse] = Field(default_factory=list)


class DocsPageNavRef(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    chapter_name: str | None = None


class DocsPageHeading(BaseModel):
    level: int
    text: str
    anchor: str


class DocsPageDetailResponse(DocsPageSummaryResponse):
    content_md: str
    book_slug: str
    book_name: str
    book_visibility: DocsVisibility
    chapter_slug: str | None = None
    chapter_name: str | None = None
    revisions_count: int = 0
    prev_page: DocsPageNavRef | None = None
    next_page: DocsPageNavRef | None = None
    headings: list[DocsPageHeading] = Field(default_factory=list)


class DocsPageCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=160)
    chapter_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=240)
    summary: str = Field(default="", max_length=2000)
    content_md: str = Field(default="")
    visibility: DocsVisibility = "internal"
    status: DocsPageStatus = "published"
    sort_order: int = 0
    tags: list[str] = Field(default_factory=list)
    change_note: str = Field(default="Versão inicial", max_length=300)


class DocsPageUpdate(BaseModel):
    slug: str | None = Field(default=None, min_length=1, max_length=160)
    chapter_id: uuid.UUID | None = None
    clear_chapter: bool = False
    title: str | None = Field(default=None, min_length=1, max_length=240)
    summary: str | None = Field(default=None, max_length=2000)
    content_md: str | None = None
    visibility: DocsVisibility | None = None
    status: DocsPageStatus | None = None
    sort_order: int | None = None
    tags: list[str] | None = None
    change_note: str = Field(default="", max_length=300)


class DocsPageRevisionSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    page_id: uuid.UUID
    revision_number: int
    title: str
    summary: str
    change_note: str
    created_by_id: uuid.UUID | None = None
    created_by_name: str
    created_at: datetime


class DocsPageRevisionDetailResponse(DocsPageRevisionSummaryResponse):
    content_md: str


class DocsPageRestoreResponse(BaseModel):
    restored_from_revision: int
    page: DocsPageDetailResponse


class DocsStatsSummary(BaseModel):
    total_shelves: int = 0
    total_books: int = 0
    total_chapters: int = 0
    total_pages: int = 0
    public_pages: int = 0
    internal_pages: int = 0
    draft_pages: int = 0


class DocsBootstrapResponse(BaseModel):
    workspace_id: uuid.UUID
    shelves: list[DocsShelfSummaryResponse] = Field(default_factory=list)
    books: list[DocsBookSummaryResponse] = Field(default_factory=list)
    recent_pages: list[DocsPageSummaryResponse] = Field(default_factory=list)
    stats: DocsStatsSummary


class DocsSearchHit(BaseModel):
    entity_type: DocsSearchEntityType
    id: uuid.UUID
    slug: str
    book_slug: str | None = None
    title: str
    snippet: str = ""
    visibility: DocsVisibility
    status: DocsPageStatus | None = None
    tags: list[str] = Field(default_factory=list)
    updated_at: datetime


class DocsSearchResponse(BaseModel):
    query: str
    total: int
    items: list[DocsSearchHit] = Field(default_factory=list)


class PublicDocsBootstrapResponse(BaseModel):
    authenticated: bool
    user_email: str | None = None
    user_name: str | None = None
    can_edit_admin: bool = False
    shelves: list[DocsShelfSummaryResponse] = Field(default_factory=list)
    uncategorized_books: list[DocsBookSummaryResponse] = Field(default_factory=list)
    developer_book: DocsBookSummaryResponse | None = None
    total_shelves: int = 0
    total_books: int = 0
    total_pages: int = 0


class PublicDevelopersPortalResponse(BaseModel):
    authenticated: bool = False
    can_edit_admin: bool = False
    book: DocsBookTreeResponse | None = None
    openapi_json_url: str
    openapi_yaml_url: str
    llms_txt_url: str
    llms_full_txt_url: str
    mcp_endpoint_url: str
