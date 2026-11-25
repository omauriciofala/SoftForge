"""Modelos SQLAlchemy 2.0 da fatia vertical Docs (Estantes, Livros, Capítulos, Páginas e Revisões)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base
from src.slices.auth.models import User  # noqa: F401
from src.slices.storage.models import StoredFile  # noqa: F401
from src.slices.workspaces.models import Workspace  # noqa: F401


class DocsShelf(Base):
    """Estante temática que agrupa Livros em relação N:N ordenada."""

    __tablename__ = "docs_shelves"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_docs_shelves_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cover_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    visibility: Mapped[str] = mapped_column(String(20), default="internal", index=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    book_links: Mapped[list[DocsShelfBook]] = relationship(
        "DocsShelfBook",
        back_populates="shelf",
        cascade="all, delete-orphan",
        order_by="DocsShelfBook.sort_order",
    )


class DocsBook(Base):
    """Livro de documentação contendo Capítulos opcionais e Páginas."""

    __tablename__ = "docs_books"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_docs_books_ws_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cover_file_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    visibility: Mapped[str] = mapped_column(String(20), default="internal", index=True, nullable=False)
    is_developer_manual: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    shelf_links: Mapped[list[DocsShelfBook]] = relationship(
        "DocsShelfBook",
        back_populates="book",
        cascade="all, delete-orphan",
        order_by="DocsShelfBook.sort_order",
    )
    chapters: Mapped[list[DocsChapter]] = relationship(
        "DocsChapter",
        back_populates="book",
        cascade="all, delete-orphan",
        order_by="DocsChapter.sort_order, DocsChapter.name",
    )
    pages: Mapped[list[DocsPage]] = relationship(
        "DocsPage",
        back_populates="book",
        cascade="all, delete-orphan",
        order_by="DocsPage.sort_order, DocsPage.title",
    )


class DocsShelfBook(Base):
    """Vínculo N:N ordenado entre Estante (`DocsShelf`) e Livro (`DocsBook`)."""

    __tablename__ = "docs_shelf_books"
    __table_args__ = (
        UniqueConstraint("shelf_id", "book_id", name="uq_docs_shelf_books_pair"),
    )

    shelf_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("docs_shelves.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("docs_books.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    shelf: Mapped[DocsShelf] = relationship("DocsShelf", back_populates="book_links")
    book: Mapped[DocsBook] = relationship("DocsBook", back_populates="shelf_links")


class DocsChapter(Base):
    """Capítulo opcional dentro de um Livro para agrupar Páginas em seções."""

    __tablename__ = "docs_chapters"
    __table_args__ = (
        UniqueConstraint("book_id", "slug", name="uq_docs_chapters_book_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("docs_books.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    book: Mapped[DocsBook] = relationship("DocsBook", back_populates="chapters")
    pages: Mapped[list[DocsPage]] = relationship(
        "DocsPage",
        back_populates="chapter",
        order_by="DocsPage.sort_order, DocsPage.title",
    )


class DocsPage(Base):
    """Página Markdown pertencente a um Livro (diretamente ou dentro de um Capítulo)."""

    __tablename__ = "docs_pages"
    __table_args__ = (
        UniqueConstraint("book_id", "slug", name="uq_docs_pages_book_slug"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("docs_books.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("docs_chapters.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content_md: Mapped[str] = mapped_column(Text, default="", nullable=False)
    visibility: Mapped[str] = mapped_column(String(20), default="internal", index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="published", index=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    current_revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    book: Mapped[DocsBook] = relationship("DocsBook", back_populates="pages")
    chapter: Mapped[DocsChapter | None] = relationship("DocsChapter", back_populates="pages")
    revisions: Mapped[list[DocsPageRevision]] = relationship(
        "DocsPageRevision",
        back_populates="page",
        cascade="all, delete-orphan",
        order_by="DocsPageRevision.revision_number.desc()",
    )


class DocsPageRevision(Base):
    """Histórico versionado imutável de revisões de uma Página Markdown."""

    __tablename__ = "docs_page_revisions"
    __table_args__ = (
        UniqueConstraint("page_id", "revision_number", name="uq_docs_page_revisions_page_num"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("docs_pages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content_md: Mapped[str] = mapped_column(Text, default="", nullable=False)
    change_note: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)

    page: Mapped[DocsPage] = relationship("DocsPage", back_populates="revisions")
