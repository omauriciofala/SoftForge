"""Serviço da fatia Docs: CRUD Admin, Revisões, Busca, Portal Híbrido e /llms.txt."""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.errors import AppException, NotFoundException
from src.slices.audit.service import log_audit_event
from src.slices.auth.models import User
from src.slices.docs.models import (
    DocsBook,
    DocsChapter,
    DocsPage,
    DocsPageRevision,
    DocsShelf,
    DocsShelfBook,
)
from src.slices.docs.schemas import (
    DocsBookCreate,
    DocsBookSummaryResponse,
    DocsBookTreeResponse,
    DocsBookUpdate,
    DocsBootstrapResponse,
    DocsChapterCreate,
    DocsChapterResponse,
    DocsChapterUpdate,
    DocsPageCreate,
    DocsPageDetailResponse,
    DocsPageHeading,
    DocsPageNavRef,
    DocsPageRestoreResponse,
    DocsPageRevisionDetailResponse,
    DocsPageRevisionSummaryResponse,
    DocsPageStatus,
    DocsPageSummaryResponse,
    DocsPageUpdate,
    DocsSearchHit,
    DocsSearchResponse,
    DocsShelfBookRef,
    DocsShelfCreate,
    DocsShelfDetailResponse,
    DocsShelfSummaryResponse,
    DocsShelfUpdate,
    DocsStatsSummary,
    DocsVisibility,
    PublicDevelopersPortalResponse,
    PublicDocsBootstrapResponse,
)
from src.slices.workspaces.models import WorkspaceMember


def _shelf_load_options() -> tuple[Any, ...]:
    return (
        selectinload(DocsShelf.book_links)
        .selectinload(DocsShelfBook.book)
        .selectinload(DocsBook.pages),
        selectinload(DocsShelf.book_links)
        .selectinload(DocsShelfBook.book)
        .selectinload(DocsBook.chapters),
        selectinload(DocsShelf.book_links)
        .selectinload(DocsShelfBook.book)
        .selectinload(DocsBook.shelf_links)
        .selectinload(DocsShelfBook.shelf),
    )


def _book_load_options() -> tuple[Any, ...]:
    return (
        selectinload(DocsBook.shelf_links).selectinload(DocsShelfBook.shelf),
        selectinload(DocsBook.chapters).selectinload(DocsChapter.pages),
        selectinload(DocsBook.pages).selectinload(DocsPage.chapter),
        selectinload(DocsBook.pages).selectinload(DocsPage.revisions),
    )


def _page_load_options() -> tuple[Any, ...]:
    return (
        selectinload(DocsPage.chapter),
        selectinload(DocsPage.revisions),
    )

_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*#*$")


def slugify_docs(raw: str, fallback: str = "item") -> str:
    """Converte títulos ou nomes arbitrários para slug kebab-case ASCII seguro para URLs."""
    text = unicodedata.normalize("NFKD", (raw or "").strip())
    ascii_text = text.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:130].strip("-") or fallback


def _normalize_tags(raw_tags: list[str] | None) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for t in raw_tags or []:
        val = str(t or "").strip()[:50]
        low = val.lower()
        if val and low not in seen:
            seen.add(low)
            cleaned.append(val)
    return cleaned[:20]


def _normalize_visibility(value: str | None, default: DocsVisibility = "internal") -> DocsVisibility:
    return "public" if str(value or "").strip().lower() == "public" else ("internal" if value else default)


def _normalize_status(value: str | None, default: DocsPageStatus = "published") -> DocsPageStatus:
    return "draft" if str(value or "").strip().lower() == "draft" else ("published" if value else default)


def build_cover_url(cover_file_id: uuid.UUID | None) -> str | None:
    if not cover_file_id:
        return None
    return f"/api/v1/storage/files/{cover_file_id}/download"


def extract_markdown_headings(content_md: str) -> list[DocsPageHeading]:
    """Extrai headings H2/H3 do Markdown fora de blocos de código para gerar TOC lateral."""
    headings: list[DocsPageHeading] = []
    seen_anchors: dict[str, int] = {}
    in_fence = False
    for raw_line in (content_md or "").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = _HEADING_RE.match(stripped)
        if not match:
            continue
        level = len(match.group(1))
        text = re.sub(r"`([^`]+)`", r"\1", match.group(2)).strip()
        base_anchor = slugify_docs(text, fallback="secao")
        count = seen_anchors.get(base_anchor, 0)
        seen_anchors[base_anchor] = count + 1
        anchor = base_anchor if count == 0 else f"{base_anchor}-{count}"
        headings.append(DocsPageHeading(level=level, text=text, anchor=anchor))
    return headings


def serialize_openapi_yaml(schema: dict[str, Any]) -> str:
    """Serializa o schema OpenAPI 3.1 para YAML legível (com fallback seguro se PyYAML faltar)."""
    try:
        import yaml

        return str(yaml.safe_dump(schema, sort_keys=False, allow_unicode=True, width=120))
    except ImportError:
        return json.dumps(schema, ensure_ascii=False, indent=2)


def _strip_markdown_for_snippet(content_md: str, query: str = "", max_len: int = 180) -> str:
    plain = re.sub(r"```[\s\S]*?```", " ", content_md or "")
    plain = re.sub(r"[#>*_`\[\]()!-]", " ", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    if not plain:
        return ""
    if query:
        idx = plain.lower().find(query.lower())
        if idx >= 0:
            start = max(0, idx - 50)
            end = min(len(plain), start + max_len)
            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(plain) else ""
            return f"{prefix}{plain[start:end].strip()}{suffix}"
    if len(plain) <= max_len:
        return plain
    return f"{plain[: max_len - 3].rstrip()}..."


# =========================================================================
# Helpers de Visibilidade & Autorização Híbrida (Defesa em Profundidade)
# =========================================================================


async def _get_allowed_workspace_ids(
    session: AsyncSession,
    user: User | None,
) -> set[uuid.UUID] | None:
    """Retorna None para superuser, set vazio para anônimo, ou UUIDs dos workspaces do usuário."""
    if user is None:
        return set()
    if user.is_superuser:
        return None
    stmt = select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == user.id)
    res = await session.execute(stmt)
    return set(res.scalars().all())


def _is_ws_allowed(workspace_id: uuid.UUID, allowed_ws_ids: set[uuid.UUID] | None) -> bool:
    return allowed_ws_ids is None or workspace_id in allowed_ws_ids


def _can_view_container(
    workspace_id: uuid.UUID,
    visibility: str,
    is_active: bool,
    allowed_ws_ids: set[uuid.UUID] | None,
) -> bool:
    if not is_active:
        return False
    if visibility == "public":
        return True
    return _is_ws_allowed(workspace_id, allowed_ws_ids)


def _can_view_page(
    book: DocsBook,
    page: DocsPage,
    allowed_ws_ids: set[uuid.UUID] | None,
) -> bool:
    if not _can_view_container(book.workspace_id, book.visibility, book.is_active, allowed_ws_ids):
        return False
    if page.status != "published":
        return False
    if page.visibility == "public":
        # Mesmo se a página estiver marcada como public, livro internal exige vínculo autenticado
        return True
    return _is_ws_allowed(page.workspace_id, allowed_ws_ids)


# =========================================================================
# Serializadores DTO <-> ORM
# =========================================================================


def _serialize_page_summary(page: DocsPage) -> DocsPageSummaryResponse:
    return DocsPageSummaryResponse(
        id=page.id,
        workspace_id=page.workspace_id,
        book_id=page.book_id,
        chapter_id=page.chapter_id,
        slug=page.slug,
        title=page.title,
        summary=page.summary,
        visibility=_normalize_visibility(page.visibility),
        status=_normalize_status(page.status),
        sort_order=page.sort_order,
        tags=list(page.tags or []),
        current_revision_number=page.current_revision_number,
        view_count=page.view_count,
        published_at=page.published_at,
        created_at=page.created_at,
        updated_at=page.updated_at,
    )


def _serialize_book_summary(
    book: DocsBook,
    *,
    allowed_ws_ids: set[uuid.UUID] | None = None,
    public_filter: bool = False,
) -> DocsBookSummaryResponse:
    links = list(book.shelf_links or [])
    if public_filter:
        visible_links = [
            lk
            for lk in links
            if lk.shelf is not None
            and _can_view_container(lk.shelf.workspace_id, lk.shelf.visibility, lk.shelf.is_active, allowed_ws_ids)
        ]
        pages_count = sum(1 for p in (book.pages or []) if _can_view_page(book, p, allowed_ws_ids))
    else:
        visible_links = [lk for lk in links if lk.shelf is not None]
        pages_count = len(book.pages or [])

    shelf_ids = [lk.shelf_id for lk in visible_links]
    shelf_slugs = [lk.shelf.slug for lk in visible_links if lk.shelf is not None]
    return DocsBookSummaryResponse(
        id=book.id,
        workspace_id=book.workspace_id,
        slug=book.slug,
        name=book.name,
        description=book.description,
        cover_file_id=book.cover_file_id,
        cover_url=build_cover_url(book.cover_file_id),
        visibility=_normalize_visibility(book.visibility),
        is_developer_manual=bool(book.is_developer_manual),
        sort_order=book.sort_order,
        tags=list(book.tags or []),
        is_active=bool(book.is_active),
        shelf_ids=shelf_ids,
        shelf_slugs=shelf_slugs,
        chapters_count=len(book.chapters or []),
        pages_count=pages_count,
        created_at=book.created_at,
        updated_at=book.updated_at,
    )


def _serialize_book_tree(
    book: DocsBook,
    *,
    allowed_ws_ids: set[uuid.UUID] | None = None,
    public_filter: bool = False,
) -> DocsBookTreeResponse:
    base = _serialize_book_summary(book, allowed_ws_ids=allowed_ws_ids, public_filter=public_filter)

    def _is_page_included(p: DocsPage) -> bool:
        return _can_view_page(book, p, allowed_ws_ids) if public_filter else True

    all_pages = sorted(
        [p for p in (book.pages or []) if _is_page_included(p)],
        key=lambda p: (p.sort_order, p.title.lower(), p.created_at),
    )
    pages_by_chapter: dict[uuid.UUID, list[DocsPageSummaryResponse]] = {}
    loose_pages: list[DocsPageSummaryResponse] = []
    for page in all_pages:
        dto = _serialize_page_summary(page)
        if page.chapter_id is not None:
            pages_by_chapter.setdefault(page.chapter_id, []).append(dto)
        else:
            loose_pages.append(dto)

    chapters_sorted = sorted(
        book.chapters or [],
        key=lambda c: (c.sort_order, c.name.lower(), c.created_at),
    )
    chapter_dtos = [
        DocsChapterResponse(
            id=ch.id,
            workspace_id=ch.workspace_id,
            book_id=ch.book_id,
            slug=ch.slug,
            name=ch.name,
            description=ch.description,
            sort_order=ch.sort_order,
            tags=list(ch.tags or []),
            pages=pages_by_chapter.get(ch.id, []),
            created_at=ch.created_at,
            updated_at=ch.updated_at,
        )
        for ch in chapters_sorted
    ]

    return DocsBookTreeResponse(
        **base.model_dump(),
        chapters=chapter_dtos,
        loose_pages=loose_pages,
    )


def _linear_book_pages(
    book: DocsBook,
    *,
    allowed_ws_ids: set[uuid.UUID] | None = None,
    public_filter: bool = False,
) -> list[tuple[DocsPage, str | None]]:
    def _ok(p: DocsPage) -> bool:
        return _can_view_page(book, p, allowed_ws_ids) if public_filter else True

    chapters_sorted = sorted(
        book.chapters or [],
        key=lambda c: (c.sort_order, c.name.lower(), c.created_at),
    )
    chapter_map = {c.id: c.name for c in chapters_sorted}
    all_pages = [p for p in (book.pages or []) if _ok(p)]

    ordered: list[tuple[DocsPage, str | None]] = []
    loose = sorted(
        [p for p in all_pages if p.chapter_id is None or p.chapter_id not in chapter_map],
        key=lambda p: (p.sort_order, p.title.lower(), p.created_at),
    )
    for p in loose:
        ordered.append((p, None))

    for ch in chapters_sorted:
        ch_pages = sorted(
            [p for p in all_pages if p.chapter_id == ch.id],
            key=lambda p: (p.sort_order, p.title.lower(), p.created_at),
        )
        for p in ch_pages:
            ordered.append((p, ch.name))
    return ordered


def _serialize_page_detail(
    page: DocsPage,
    *,
    book: DocsBook | None = None,
    allowed_ws_ids: set[uuid.UUID] | None = None,
    public_filter: bool = False,
) -> DocsPageDetailResponse:
    summary = _serialize_page_summary(page)
    eff_book = book or (page.book if "book" in page.__dict__ else None)
    chapter = page.chapter if "chapter" in page.__dict__ else None

    prev_ref: DocsPageNavRef | None = None
    next_ref: DocsPageNavRef | None = None
    if eff_book is not None:
        ordered = _linear_book_pages(eff_book, allowed_ws_ids=allowed_ws_ids, public_filter=public_filter)
        for idx, (cand, _) in enumerate(ordered):
            if cand.id == page.id:
                if idx > 0:
                    prev_p, prev_ch = ordered[idx - 1]
                    prev_ref = DocsPageNavRef(
                        id=prev_p.id,
                        slug=prev_p.slug,
                        title=prev_p.title,
                        chapter_name=prev_ch,
                    )
                if idx + 1 < len(ordered):
                    next_p, next_ch = ordered[idx + 1]
                    next_ref = DocsPageNavRef(
                        id=next_p.id,
                        slug=next_p.slug,
                        title=next_p.title,
                        chapter_name=next_ch,
                    )
                break

    return DocsPageDetailResponse(
        **summary.model_dump(),
        content_md=page.content_md,
        book_slug=eff_book.slug if eff_book else "",
        book_name=eff_book.name if eff_book else "",
        book_visibility=_normalize_visibility(eff_book.visibility) if eff_book else "internal",
        chapter_slug=chapter.slug if chapter else None,
        chapter_name=chapter.name if chapter else None,
        revisions_count=len(page.revisions or []) if "revisions" in page.__dict__ else page.current_revision_number,
        prev_page=prev_ref,
        next_page=next_ref,
        headings=extract_markdown_headings(page.content_md),
    )


def _serialize_shelf_summary(
    shelf: DocsShelf,
    *,
    allowed_ws_ids: set[uuid.UUID] | None = None,
    public_filter: bool = False,
) -> DocsShelfSummaryResponse:
    sorted_links = sorted(shelf.book_links or [], key=lambda lk: lk.sort_order)
    book_refs: list[DocsShelfBookRef] = []
    for link in sorted_links:
        book = link.book
        if book is None:
            continue
        if public_filter and not _can_view_container(
            book.workspace_id, book.visibility, book.is_active, allowed_ws_ids
        ):
            continue
        if public_filter:
            p_count = sum(1 for p in (book.pages or []) if _can_view_page(book, p, allowed_ws_ids))
        else:
            p_count = len(book.pages or [])
        book_refs.append(
            DocsShelfBookRef(
                id=book.id,
                slug=book.slug,
                name=book.name,
                description=book.description,
                cover_url=build_cover_url(book.cover_file_id),
                visibility=_normalize_visibility(book.visibility),
                is_developer_manual=bool(book.is_developer_manual),
                pages_count=p_count,
            )
        )
    return DocsShelfSummaryResponse(
        id=shelf.id,
        workspace_id=shelf.workspace_id,
        slug=shelf.slug,
        name=shelf.name,
        description=shelf.description,
        cover_file_id=shelf.cover_file_id,
        cover_url=build_cover_url(shelf.cover_file_id),
        visibility=_normalize_visibility(shelf.visibility),
        sort_order=shelf.sort_order,
        tags=list(shelf.tags or []),
        is_active=bool(shelf.is_active),
        books_count=len(book_refs),
        books=book_refs,
        created_at=shelf.created_at,
        updated_at=shelf.updated_at,
    )


def _serialize_shelf_detail(
    shelf: DocsShelf,
    *,
    allowed_ws_ids: set[uuid.UUID] | None = None,
    public_filter: bool = False,
) -> DocsShelfDetailResponse:
    sorted_links = sorted(shelf.book_links or [], key=lambda lk: lk.sort_order)
    books: list[DocsBookSummaryResponse] = []
    for link in sorted_links:
        book = link.book
        if book is None:
            continue
        if public_filter and not _can_view_container(
            book.workspace_id, book.visibility, book.is_active, allowed_ws_ids
        ):
            continue
        books.append(
            _serialize_book_summary(
                book,
                allowed_ws_ids=allowed_ws_ids,
                public_filter=public_filter,
            )
        )
    return DocsShelfDetailResponse(
        id=shelf.id,
        workspace_id=shelf.workspace_id,
        slug=shelf.slug,
        name=shelf.name,
        description=shelf.description,
        cover_file_id=shelf.cover_file_id,
        cover_url=build_cover_url(shelf.cover_file_id),
        visibility=_normalize_visibility(shelf.visibility),
        sort_order=shelf.sort_order,
        tags=list(shelf.tags or []),
        is_active=bool(shelf.is_active),
        books_count=len(books),
        books=books,
        created_at=shelf.created_at,
        updated_at=shelf.updated_at,
    )


# =========================================================================
# Helpers de Slugs Únicos e Lookup Interno
# =========================================================================


async def _ensure_unique_workspace_slug(
    session: AsyncSession,
    model_cls: type[DocsShelf] | type[DocsBook],
    workspace_id: uuid.UUID,
    raw_slug: str,
    exclude_id: uuid.UUID | None = None,
) -> str:
    base = slugify_docs(raw_slug, fallback="doc")
    candidate = base
    suffix = 2
    while True:
        stmt = select(model_cls.id).where(
            model_cls.workspace_id == workspace_id,
            model_cls.slug == candidate,
        )
        if exclude_id is not None:
            stmt = stmt.where(model_cls.id != exclude_id)
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is None:
            return candidate
        candidate = f"{base[:120]}-{suffix}"
        suffix += 1


async def _ensure_unique_book_child_slug(
    session: AsyncSession,
    model_cls: type[DocsChapter] | type[DocsPage],
    book_id: uuid.UUID,
    raw_slug: str,
    exclude_id: uuid.UUID | None = None,
) -> str:
    base = slugify_docs(raw_slug, fallback="pagina")
    candidate = base
    suffix = 2
    while True:
        stmt = select(model_cls.id).where(
            model_cls.book_id == book_id,
            model_cls.slug == candidate,
        )
        if exclude_id is not None:
            stmt = stmt.where(model_cls.id != exclude_id)
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is None:
            return candidate
        candidate = f"{base[:120]}-{suffix}"
        suffix += 1


async def _get_shelf_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
) -> DocsShelf:
    stmt = (
        select(DocsShelf)
        .options(*_shelf_load_options())
        .execution_options(populate_existing=True)
        .where(DocsShelf.workspace_id == workspace_id, DocsShelf.id == shelf_id)
    )
    shelf = (await session.execute(stmt)).scalar_one_or_none()
    if shelf is None:
        raise NotFoundException(message="Estante de documentação não encontrada.")
    return shelf


async def _get_book_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
) -> DocsBook:
    stmt = (
        select(DocsBook)
        .options(*_book_load_options())
        .execution_options(populate_existing=True)
        .where(DocsBook.workspace_id == workspace_id, DocsBook.id == book_id)
    )
    book = (await session.execute(stmt)).scalar_one_or_none()
    if book is None:
        raise NotFoundException(message="Livro de documentação não encontrado.")
    return book


async def _get_chapter_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    chapter_id: uuid.UUID,
) -> DocsChapter:
    stmt = (
        select(DocsChapter)
        .options(selectinload(DocsChapter.pages))
        .execution_options(populate_existing=True)
        .where(DocsChapter.workspace_id == workspace_id, DocsChapter.id == chapter_id)
    )
    chapter = (await session.execute(stmt)).scalar_one_or_none()
    if chapter is None:
        raise NotFoundException(message="Capítulo de documentação não encontrado.")
    return chapter


async def _get_page_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
) -> DocsPage:
    stmt = (
        select(DocsPage)
        .options(*_page_load_options())
        .execution_options(populate_existing=True)
        .where(DocsPage.workspace_id == workspace_id, DocsPage.id == page_id)
    )
    page = (await session.execute(stmt)).scalar_one_or_none()
    if page is None:
        raise NotFoundException(message="Página de documentação não encontrada.")
    return page


async def _sync_shelf_books(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
    book_ids: list[uuid.UUID],
) -> None:
    existing_links = (
        await session.execute(select(DocsShelfBook).where(DocsShelfBook.shelf_id == shelf_id))
    ).scalars().all()
    for link in existing_links:
        await session.delete(link)
    await session.flush()

    if not book_ids:
        return

    valid_books = set(
        (
            await session.execute(
                select(DocsBook.id).where(DocsBook.workspace_id == workspace_id, DocsBook.id.in_(book_ids))
            )
        ).scalars().all()
    )
    seen: set[uuid.UUID] = set()
    order_idx = 0
    for bid in book_ids:
        if bid in seen or bid not in valid_books:
            continue
        seen.add(bid)
        session.add(DocsShelfBook(shelf_id=shelf_id, book_id=bid, sort_order=order_idx))
        order_idx += 1
    await session.flush()


async def _sync_book_shelves(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    shelf_ids: list[uuid.UUID],
) -> None:
    existing_links = (
        await session.execute(select(DocsShelfBook).where(DocsShelfBook.book_id == book_id))
    ).scalars().all()
    for link in existing_links:
        await session.delete(link)
    await session.flush()

    if not shelf_ids:
        return

    valid_shelves = set(
        (
            await session.execute(
                select(DocsShelf.id).where(DocsShelf.workspace_id == workspace_id, DocsShelf.id.in_(shelf_ids))
            )
        ).scalars().all()
    )
    seen: set[uuid.UUID] = set()
    for sid in shelf_ids:
        if sid in seen or sid not in valid_shelves:
            continue
        seen.add(sid)
        session.add(DocsShelfBook(shelf_id=sid, book_id=book_id, sort_order=0))
    await session.flush()


async def _clear_other_developer_manuals(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    keep_book_id: uuid.UUID,
) -> None:
    await session.execute(
        update(DocsBook)
        .where(
            DocsBook.workspace_id == workspace_id,
            DocsBook.id != keep_book_id,
            DocsBook.is_developer_manual.is_(True),
        )
        .values(is_developer_manual=False)
    )


# =========================================================================
# CRUD Workspace Admin
# =========================================================================


async def get_docs_bootstrap(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> DocsBootstrapResponse:
    shelves_res = await session.execute(
        select(DocsShelf)
        .options(*_shelf_load_options())
        .where(DocsShelf.workspace_id == workspace_id)
        .order_by(DocsShelf.sort_order.asc(), DocsShelf.name.asc())
    )
    shelves = list(shelves_res.scalars().all())

    books_res = await session.execute(
        select(DocsBook)
        .options(*_book_load_options())
        .where(DocsBook.workspace_id == workspace_id)
        .order_by(DocsBook.sort_order.asc(), DocsBook.name.asc())
    )
    books = list(books_res.scalars().all())

    recent_res = await session.execute(
        select(DocsPage)
        .where(DocsPage.workspace_id == workspace_id)
        .order_by(DocsPage.updated_at.desc())
        .limit(12)
    )
    recent_pages = list(recent_res.scalars().all())

    total_chapters = sum(len(b.chapters or []) for b in books)
    all_pages_count = (
        await session.execute(select(func.count(DocsPage.id)).where(DocsPage.workspace_id == workspace_id))
    ).scalar_one()
    public_pages_count = (
        await session.execute(
            select(func.count(DocsPage.id)).where(
                DocsPage.workspace_id == workspace_id,
                DocsPage.visibility == "public",
                DocsPage.status == "published",
            )
        )
    ).scalar_one()
    internal_pages_count = (
        await session.execute(
            select(func.count(DocsPage.id)).where(
                DocsPage.workspace_id == workspace_id,
                DocsPage.visibility == "internal",
            )
        )
    ).scalar_one()
    draft_pages_count = (
        await session.execute(
            select(func.count(DocsPage.id)).where(
                DocsPage.workspace_id == workspace_id,
                DocsPage.status == "draft",
            )
        )
    ).scalar_one()

    return DocsBootstrapResponse(
        workspace_id=workspace_id,
        shelves=[_serialize_shelf_summary(s) for s in shelves],
        books=[_serialize_book_summary(b) for b in books],
        recent_pages=[_serialize_page_summary(p) for p in recent_pages],
        stats=DocsStatsSummary(
            total_shelves=len(shelves),
            total_books=len(books),
            total_chapters=total_chapters,
            total_pages=all_pages_count,
            public_pages=public_pages_count,
            internal_pages=internal_pages_count,
            draft_pages=draft_pages_count,
        ),
    )


async def list_shelves(session: AsyncSession, workspace_id: uuid.UUID) -> list[DocsShelfSummaryResponse]:
    res = await session.execute(
        select(DocsShelf)
        .options(*_shelf_load_options())
        .where(DocsShelf.workspace_id == workspace_id)
        .order_by(DocsShelf.sort_order.asc(), DocsShelf.name.asc())
    )
    return [_serialize_shelf_summary(s) for s in res.scalars().all()]


async def get_shelf_detail(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
) -> DocsShelfDetailResponse:
    shelf = await _get_shelf_or_404(session, workspace_id, shelf_id)
    return _serialize_shelf_detail(shelf)


async def create_shelf(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DocsShelfCreate,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> DocsShelfDetailResponse:
    slug = await _ensure_unique_workspace_slug(session, DocsShelf, workspace_id, req.slug or req.name)
    shelf = DocsShelf(
        workspace_id=workspace_id,
        slug=slug,
        name=req.name.strip(),
        description=(req.description or "").strip(),
        cover_file_id=req.cover_file_id,
        visibility=req.visibility,
        sort_order=req.sort_order,
        tags=_normalize_tags(req.tags),
        is_active=req.is_active,
        created_by_id=user_id,
    )
    session.add(shelf)
    await session.flush()
    if req.book_ids:
        await _sync_shelf_books(session, workspace_id, shelf.id, req.book_ids)
    shelf_id = shelf.id
    await session.commit()
    session.expire(shelf, ["book_links"])
    await log_audit_event(
        action="docs.shelf.created",
        resource_type="docs_shelf",
        resource_id=str(shelf_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_shelf_detail(session, workspace_id, shelf_id)


async def update_shelf(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
    req: DocsShelfUpdate,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> DocsShelfDetailResponse:
    shelf = await _get_shelf_or_404(session, workspace_id, shelf_id)
    if req.slug is not None:
        shelf.slug = await _ensure_unique_workspace_slug(
            session, DocsShelf, workspace_id, req.slug, exclude_id=shelf.id
        )
    if req.name is not None:
        shelf.name = req.name.strip()
    if req.description is not None:
        shelf.description = req.description.strip()
    if "cover_file_id" in req.model_fields_set:
        shelf.cover_file_id = req.cover_file_id
    if req.visibility is not None:
        shelf.visibility = req.visibility
    if req.sort_order is not None:
        shelf.sort_order = req.sort_order
    if req.tags is not None:
        shelf.tags = _normalize_tags(req.tags)
    if req.is_active is not None:
        shelf.is_active = req.is_active
    if req.book_ids is not None:
        await _sync_shelf_books(session, workspace_id, shelf.id, req.book_ids)

    await session.commit()
    session.expire(shelf, ["book_links"])
    await log_audit_event(
        action="docs.shelf.updated",
        resource_type="docs_shelf",
        resource_id=str(shelf_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_shelf_detail(session, workspace_id, shelf_id)


async def delete_shelf(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    shelf = await _get_shelf_or_404(session, workspace_id, shelf_id)
    await session.delete(shelf)
    await session.commit()
    await log_audit_event(
        action="docs.shelf.deleted",
        resource_type="docs_shelf",
        resource_id=str(shelf_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


async def list_books(session: AsyncSession, workspace_id: uuid.UUID) -> list[DocsBookSummaryResponse]:
    res = await session.execute(
        select(DocsBook)
        .options(*_book_load_options())
        .where(DocsBook.workspace_id == workspace_id)
        .order_by(DocsBook.sort_order.asc(), DocsBook.name.asc())
    )
    return [_serialize_book_summary(b) for b in res.scalars().all()]


async def get_book_tree(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
) -> DocsBookTreeResponse:
    book = await _get_book_or_404(session, workspace_id, book_id)
    return _serialize_book_tree(book)


async def create_book(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DocsBookCreate,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> DocsBookTreeResponse:
    slug = await _ensure_unique_workspace_slug(session, DocsBook, workspace_id, req.slug or req.name)
    book = DocsBook(
        workspace_id=workspace_id,
        slug=slug,
        name=req.name.strip(),
        description=(req.description or "").strip(),
        cover_file_id=req.cover_file_id,
        visibility=req.visibility,
        is_developer_manual=bool(req.is_developer_manual),
        sort_order=req.sort_order,
        tags=_normalize_tags(req.tags),
        is_active=req.is_active,
        created_by_id=user_id,
    )
    session.add(book)
    await session.flush()
    if book.is_developer_manual:
        await _clear_other_developer_manuals(session, workspace_id, book.id)
    if req.shelf_ids:
        await _sync_book_shelves(session, workspace_id, book.id, req.shelf_ids)
    book_id = book.id
    await session.commit()
    session.expire(book, ["shelf_links", "chapters", "pages"])
    await log_audit_event(
        action="docs.book.created",
        resource_type="docs_book",
        resource_id=str(book_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_book_tree(session, workspace_id, book_id)


async def update_book(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    req: DocsBookUpdate,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> DocsBookTreeResponse:
    book = await _get_book_or_404(session, workspace_id, book_id)
    if req.slug is not None:
        book.slug = await _ensure_unique_workspace_slug(
            session, DocsBook, workspace_id, req.slug, exclude_id=book.id
        )
    if req.name is not None:
        book.name = req.name.strip()
    if req.description is not None:
        book.description = req.description.strip()
    if "cover_file_id" in req.model_fields_set:
        book.cover_file_id = req.cover_file_id
    if req.visibility is not None:
        book.visibility = req.visibility
    if req.is_developer_manual is not None:
        book.is_developer_manual = bool(req.is_developer_manual)
        if book.is_developer_manual:
            await _clear_other_developer_manuals(session, workspace_id, book.id)
    if req.sort_order is not None:
        book.sort_order = req.sort_order
    if req.tags is not None:
        book.tags = _normalize_tags(req.tags)
    if req.is_active is not None:
        book.is_active = req.is_active
    if req.shelf_ids is not None:
        await _sync_book_shelves(session, workspace_id, book.id, req.shelf_ids)

    await session.commit()
    session.expire(book, ["shelf_links", "chapters", "pages"])
    await log_audit_event(
        action="docs.book.updated",
        resource_type="docs_book",
        resource_id=str(book_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_book_tree(session, workspace_id, book_id)


async def delete_book(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    book = await _get_book_or_404(session, workspace_id, book_id)
    await session.delete(book)
    await session.commit()
    await log_audit_event(
        action="docs.book.deleted",
        resource_type="docs_book",
        resource_id=str(book_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


async def create_chapter(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    req: DocsChapterCreate,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> DocsChapterResponse:
    await _get_book_or_404(session, workspace_id, book_id)
    slug = await _ensure_unique_book_child_slug(session, DocsChapter, book_id, req.slug or req.name)
    chapter = DocsChapter(
        workspace_id=workspace_id,
        book_id=book_id,
        slug=slug,
        name=req.name.strip(),
        description=(req.description or "").strip(),
        sort_order=req.sort_order,
        tags=_normalize_tags(req.tags),
        created_by_id=user_id,
    )
    session.add(chapter)
    await session.flush()
    chapter_id = chapter.id
    await session.commit()
    session.expire(chapter, ["pages"])
    loaded = await _get_chapter_or_404(session, workspace_id, chapter_id)
    await log_audit_event(
        action="docs.chapter.created",
        resource_type="docs_chapter",
        resource_id=str(chapter_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return DocsChapterResponse(
        id=loaded.id,
        workspace_id=loaded.workspace_id,
        book_id=loaded.book_id,
        slug=loaded.slug,
        name=loaded.name,
        description=loaded.description,
        sort_order=loaded.sort_order,
        tags=list(loaded.tags or []),
        pages=[_serialize_page_summary(p) for p in loaded.pages],
        created_at=loaded.created_at,
        updated_at=loaded.updated_at,
    )


async def update_chapter(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    chapter_id: uuid.UUID,
    req: DocsChapterUpdate,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> DocsChapterResponse:
    chapter = await _get_chapter_or_404(session, workspace_id, chapter_id)
    if req.slug is not None:
        chapter.slug = await _ensure_unique_book_child_slug(
            session, DocsChapter, chapter.book_id, req.slug, exclude_id=chapter.id
        )
    if req.name is not None:
        chapter.name = req.name.strip()
    if req.description is not None:
        chapter.description = req.description.strip()
    if req.sort_order is not None:
        chapter.sort_order = req.sort_order
    if req.tags is not None:
        chapter.tags = _normalize_tags(req.tags)
    await session.commit()
    session.expire(chapter, ["pages"])
    loaded = await _get_chapter_or_404(session, workspace_id, chapter_id)
    await log_audit_event(
        action="docs.chapter.updated",
        resource_type="docs_chapter",
        resource_id=str(chapter_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return DocsChapterResponse(
        id=loaded.id,
        workspace_id=loaded.workspace_id,
        book_id=loaded.book_id,
        slug=loaded.slug,
        name=loaded.name,
        description=loaded.description,
        sort_order=loaded.sort_order,
        tags=list(loaded.tags or []),
        pages=[_serialize_page_summary(p) for p in loaded.pages],
        created_at=loaded.created_at,
        updated_at=loaded.updated_at,
    )


async def delete_chapter(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    chapter_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    chapter = await _get_chapter_or_404(session, workspace_id, chapter_id)
    await session.execute(
        update(DocsPage)
        .where(DocsPage.chapter_id == chapter.id)
        .values(chapter_id=None)
    )
    await session.delete(chapter)
    await session.commit()
    await log_audit_event(
        action="docs.chapter.deleted",
        resource_type="docs_chapter",
        resource_id=str(chapter_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


async def _validate_chapter_belongs_to_book(
    session: AsyncSession,
    book_id: uuid.UUID,
    chapter_id: uuid.UUID | None,
) -> None:
    if chapter_id is None:
        return
    ch_id = (
        await session.execute(
            select(DocsChapter.id).where(DocsChapter.id == chapter_id, DocsChapter.book_id == book_id)
        )
    ).scalar_one_or_none()
    if ch_id is None:
        raise AppException(
            message="O capítulo informado não pertence a este livro.",
            status_code=400,
            code="DOCS_CHAPTER_BOOK_MISMATCH",
        )


async def get_page_detail(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
) -> DocsPageDetailResponse:
    page = await _get_page_or_404(session, workspace_id, page_id)
    book = await _get_book_or_404(session, workspace_id, page.book_id)
    return _serialize_page_detail(page, book=book)


async def create_page(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    req: DocsPageCreate,
    *,
    user_id: uuid.UUID | None = None,
    user_name: str = "",
    user_email: str | None = None,
) -> DocsPageDetailResponse:
    await _get_book_or_404(session, workspace_id, book_id)
    await _validate_chapter_belongs_to_book(session, book_id, req.chapter_id)
    slug = await _ensure_unique_book_child_slug(session, DocsPage, book_id, req.slug or req.title)
    now = datetime.now(UTC)
    page = DocsPage(
        workspace_id=workspace_id,
        book_id=book_id,
        chapter_id=req.chapter_id,
        slug=slug,
        title=req.title.strip(),
        summary=(req.summary or "").strip(),
        content_md=req.content_md or "",
        visibility=req.visibility,
        status=req.status,
        sort_order=req.sort_order,
        tags=_normalize_tags(req.tags),
        current_revision_number=1,
        published_at=now if req.status == "published" else None,
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    session.add(page)
    await session.flush()

    rev = DocsPageRevision(
        workspace_id=workspace_id,
        page_id=page.id,
        revision_number=1,
        title=page.title,
        summary=page.summary,
        content_md=page.content_md,
        change_note=(req.change_note or "Versão inicial").strip()[:300],
        created_by_id=user_id,
        created_by_name=(user_name or user_email or "Sistema")[:160],
    )
    session.add(rev)
    page_id = page.id
    await session.commit()
    session.expire(page, ["chapter", "revisions"])
    await log_audit_event(
        action="docs.page.created",
        resource_type="docs_page",
        resource_id=str(page_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_page_detail(session, workspace_id, page_id)


async def update_page(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    req: DocsPageUpdate,
    *,
    user_id: uuid.UUID | None = None,
    user_name: str = "",
    user_email: str | None = None,
) -> DocsPageDetailResponse:
    page = await _get_page_or_404(session, workspace_id, page_id)
    content_changed = False

    if req.slug is not None:
        page.slug = await _ensure_unique_book_child_slug(
            session, DocsPage, page.book_id, req.slug, exclude_id=page.id
        )
    if req.clear_chapter:
        page.chapter_id = None
    elif "chapter_id" in req.model_fields_set:
        await _validate_chapter_belongs_to_book(session, page.book_id, req.chapter_id)
        page.chapter_id = req.chapter_id

    if req.title is not None and req.title.strip() != page.title:
        page.title = req.title.strip()
        content_changed = True
    if req.summary is not None and req.summary.strip() != page.summary:
        page.summary = req.summary.strip()
        content_changed = True
    if req.content_md is not None and req.content_md != page.content_md:
        page.content_md = req.content_md
        content_changed = True
    if req.visibility is not None:
        page.visibility = req.visibility
    if req.status is not None:
        page.status = req.status
        if req.status == "published" and page.published_at is None:
            page.published_at = datetime.now(UTC)
    if req.sort_order is not None:
        page.sort_order = req.sort_order
    if req.tags is not None:
        page.tags = _normalize_tags(req.tags)

    page.updated_by_id = user_id

    if content_changed:
        next_rev = page.current_revision_number + 1
        page.current_revision_number = next_rev
        session.add(
            DocsPageRevision(
                workspace_id=workspace_id,
                page_id=page.id,
                revision_number=next_rev,
                title=page.title,
                summary=page.summary,
                content_md=page.content_md,
                change_note=(req.change_note or f"Atualização v{next_rev}").strip()[:300],
                created_by_id=user_id,
                created_by_name=(user_name or user_email or "Sistema")[:160],
            )
        )

    await session.commit()
    session.expire(page, ["chapter", "revisions"])
    await log_audit_event(
        action="docs.page.updated",
        resource_type="docs_page",
        resource_id=str(page_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_page_detail(session, workspace_id, page_id)


async def delete_page(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    page = await _get_page_or_404(session, workspace_id, page_id)
    await session.delete(page)
    await session.commit()
    await log_audit_event(
        action="docs.page.deleted",
        resource_type="docs_page",
        resource_id=str(page_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


async def list_page_revisions(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
) -> list[DocsPageRevisionSummaryResponse]:
    await _get_page_or_404(session, workspace_id, page_id)
    res = await session.execute(
        select(DocsPageRevision)
        .where(DocsPageRevision.workspace_id == workspace_id, DocsPageRevision.page_id == page_id)
        .order_by(DocsPageRevision.revision_number.desc())
    )
    return [DocsPageRevisionSummaryResponse.model_validate(r) for r in res.scalars().all()]


async def get_page_revision(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    revision_id: uuid.UUID,
) -> DocsPageRevisionDetailResponse:
    rev = (
        await session.execute(
            select(DocsPageRevision).where(
                DocsPageRevision.workspace_id == workspace_id,
                DocsPageRevision.page_id == page_id,
                DocsPageRevision.id == revision_id,
            )
        )
    ).scalar_one_or_none()
    if rev is None:
        raise NotFoundException(message="Revisão de página não encontrada.")
    return DocsPageRevisionDetailResponse.model_validate(rev)


async def restore_page_revision(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    revision_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    user_name: str = "",
    user_email: str | None = None,
) -> DocsPageRestoreResponse:
    page = await _get_page_or_404(session, workspace_id, page_id)
    rev = await get_page_revision(session, workspace_id, page_id, revision_id)

    next_rev = page.current_revision_number + 1
    page.title = rev.title
    page.summary = rev.summary
    page.content_md = rev.content_md
    page.current_revision_number = next_rev
    page.updated_by_id = user_id

    session.add(
        DocsPageRevision(
            workspace_id=workspace_id,
            page_id=page.id,
            revision_number=next_rev,
            title=page.title,
            summary=page.summary,
            content_md=page.content_md,
            change_note=f"Restaurado da revisão v{rev.revision_number}",
            created_by_id=user_id,
            created_by_name=(user_name or user_email or "Sistema")[:160],
        )
    )
    rev_num = rev.revision_number
    await session.commit()
    session.expire(page, ["chapter", "revisions"])
    await log_audit_event(
        action="docs.page.restored",
        resource_type="docs_page",
        resource_id=str(page_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    detail = await get_page_detail(session, workspace_id, page_id)
    return DocsPageRestoreResponse(restored_from_revision=rev_num, page=detail)


# =========================================================================
# Busca Admin & Helpers Upsert por Slug (MCP e ETL)
# =========================================================================


async def search_workspace_docs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    query: str,
    *,
    book_slug: str | None = None,
    visibility: DocsVisibility | None = None,
    limit: int = 30,
) -> DocsSearchResponse:
    q = (query or "").strip()
    hits: list[DocsSearchHit] = []
    like_pat = f"%{q}%"

    if not book_slug:
        shelves_stmt = select(DocsShelf).where(DocsShelf.workspace_id == workspace_id)
        if visibility:
            shelves_stmt = shelves_stmt.where(DocsShelf.visibility == visibility)
        if q:
            shelves_stmt = shelves_stmt.where(
                or_(
                    DocsShelf.name.ilike(like_pat),
                    DocsShelf.slug.ilike(like_pat),
                    DocsShelf.description.ilike(like_pat),
                )
            )
        for sh in (await session.execute(shelves_stmt.limit(limit))).scalars().all():
            hits.append(
                DocsSearchHit(
                    entity_type="shelf",
                    id=sh.id,
                    slug=sh.slug,
                    title=sh.name,
                    snippet=_strip_markdown_for_snippet(sh.description, q),
                    visibility=_normalize_visibility(sh.visibility),
                    tags=list(sh.tags or []),
                    updated_at=sh.updated_at,
                )
            )

    books_stmt = select(DocsBook).where(DocsBook.workspace_id == workspace_id)
    if book_slug:
        books_stmt = books_stmt.where(DocsBook.slug == book_slug)
    if visibility:
        books_stmt = books_stmt.where(DocsBook.visibility == visibility)
    if q:
        books_stmt = books_stmt.where(
            or_(
                DocsBook.name.ilike(like_pat),
                DocsBook.slug.ilike(like_pat),
                DocsBook.description.ilike(like_pat),
            )
        )
    for bk in (await session.execute(books_stmt.limit(limit))).scalars().all():
        hits.append(
            DocsSearchHit(
                entity_type="book",
                id=bk.id,
                slug=bk.slug,
                book_slug=bk.slug,
                title=bk.name,
                snippet=_strip_markdown_for_snippet(bk.description, q),
                visibility=_normalize_visibility(bk.visibility),
                tags=list(bk.tags or []),
                updated_at=bk.updated_at,
            )
        )

    pages_stmt = (
        select(DocsPage)
        .join(DocsBook, DocsPage.book_id == DocsBook.id)
        .options(selectinload(DocsPage.book))
        .where(DocsPage.workspace_id == workspace_id)
    )
    if book_slug:
        pages_stmt = pages_stmt.where(DocsBook.slug == book_slug)
    if visibility:
        pages_stmt = pages_stmt.where(DocsPage.visibility == visibility)
    if q:
        pages_stmt = pages_stmt.where(
            or_(
                DocsPage.title.ilike(like_pat),
                DocsPage.slug.ilike(like_pat),
                DocsPage.summary.ilike(like_pat),
                DocsPage.content_md.ilike(like_pat),
            )
        )
    for pg in (await session.execute(pages_stmt.order_by(DocsPage.updated_at.desc()).limit(limit))).scalars().all():
        hits.append(
            DocsSearchHit(
                entity_type="page",
                id=pg.id,
                slug=pg.slug,
                book_slug=pg.book.slug if pg.book else None,
                title=pg.title,
                snippet=_strip_markdown_for_snippet(pg.summary or pg.content_md, q),
                visibility=_normalize_visibility(pg.visibility),
                status=_normalize_status(pg.status),
                tags=list(pg.tags or []),
                updated_at=pg.updated_at,
            )
        )

    return DocsSearchResponse(query=q, total=len(hits[:limit]), items=hits[:limit])


async def get_book_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    book_slug: str,
) -> DocsBook | None:
    stmt = (
        select(DocsBook)
        .options(*_book_load_options())
        .execution_options(populate_existing=True)
        .where(DocsBook.workspace_id == workspace_id, DocsBook.slug == book_slug)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_shelf_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    shelf_slug: str,
) -> DocsShelf | None:
    stmt = (
        select(DocsShelf)
        .options(*_shelf_load_options())
        .execution_options(populate_existing=True)
        .where(DocsShelf.workspace_id == workspace_id, DocsShelf.slug == shelf_slug)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def upsert_shelf_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    slug: str,
    name: str,
    description: str = "",
    visibility: DocsVisibility = "internal",
    book_slugs: list[str] | None = None,
    tags: list[str] | None = None,
    sort_order: int = 0,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> tuple[DocsShelfDetailResponse, str]:
    clean_slug = slugify_docs(slug, fallback="estante")
    existing = await get_shelf_by_slug(session, workspace_id, clean_slug)
    book_ids: list[uuid.UUID] | None = None
    if book_slugs is not None:
        book_ids = []
        for bs in book_slugs:
            bk = await get_book_by_slug(session, workspace_id, slugify_docs(bs))
            if bk is not None:
                book_ids.append(bk.id)

    if existing is None:
        created = await create_shelf(
            session,
            workspace_id,
            DocsShelfCreate(
                slug=clean_slug,
                name=name,
                description=description,
                visibility=visibility,
                sort_order=sort_order,
                tags=tags or [],
                book_ids=book_ids or [],
            ),
            user_id=user_id,
            user_email=user_email,
        )
        return created, "created"

    updated = await update_shelf(
        session,
        workspace_id,
        existing.id,
        DocsShelfUpdate(
            name=name,
            description=description,
            visibility=visibility,
            sort_order=sort_order,
            tags=tags if tags is not None else None,
            book_ids=book_ids if book_slugs is not None else None,
        ),
        user_id=user_id,
        user_email=user_email,
    )
    return updated, "updated"


async def upsert_book_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    slug: str,
    name: str,
    description: str = "",
    visibility: DocsVisibility = "internal",
    is_developer_manual: bool = False,
    shelf_slugs: list[str] | None = None,
    tags: list[str] | None = None,
    sort_order: int = 0,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> tuple[DocsBookTreeResponse, str]:
    clean_slug = slugify_docs(slug, fallback="livro")
    existing = await get_book_by_slug(session, workspace_id, clean_slug)
    shelf_ids: list[uuid.UUID] | None = None
    if shelf_slugs is not None:
        shelf_ids = []
        for ss in shelf_slugs:
            sh = await get_shelf_by_slug(session, workspace_id, slugify_docs(ss))
            if sh is not None:
                shelf_ids.append(sh.id)

    if existing is None:
        created = await create_book(
            session,
            workspace_id,
            DocsBookCreate(
                slug=clean_slug,
                name=name,
                description=description,
                visibility=visibility,
                is_developer_manual=is_developer_manual,
                sort_order=sort_order,
                tags=tags or [],
                shelf_ids=shelf_ids or [],
            ),
            user_id=user_id,
            user_email=user_email,
        )
        return created, "created"

    updated = await update_book(
        session,
        workspace_id,
        existing.id,
        DocsBookUpdate(
            name=name,
            description=description,
            visibility=visibility,
            is_developer_manual=is_developer_manual,
            sort_order=sort_order,
            tags=tags if tags is not None else None,
            shelf_ids=shelf_ids if shelf_slugs is not None else None,
        ),
        user_id=user_id,
        user_email=user_email,
    )
    return updated, "updated"


async def upsert_chapter_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    book_slug: str,
    slug: str,
    name: str,
    description: str = "",
    sort_order: int = 0,
    tags: list[str] | None = None,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> tuple[DocsChapterResponse, str]:
    book = await get_book_by_slug(session, workspace_id, slugify_docs(book_slug))
    if book is None:
        raise NotFoundException(message=f"Livro '{book_slug}' não encontrado neste workspace.")
    clean_slug = slugify_docs(slug, fallback="capitulo")
    existing = (
        await session.execute(
            select(DocsChapter).where(DocsChapter.book_id == book.id, DocsChapter.slug == clean_slug)
        )
    ).scalar_one_or_none()
    if existing is None:
        created = await create_chapter(
            session,
            workspace_id,
            book.id,
            DocsChapterCreate(
                slug=clean_slug,
                name=name,
                description=description,
                sort_order=sort_order,
                tags=tags or [],
            ),
            user_id=user_id,
            user_email=user_email,
        )
        return created, "created"
    updated = await update_chapter(
        session,
        workspace_id,
        existing.id,
        DocsChapterUpdate(
            name=name,
            description=description,
            sort_order=sort_order,
            tags=tags if tags is not None else None,
        ),
        user_id=user_id,
        user_email=user_email,
    )
    return updated, "updated"


async def upsert_page_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    book_slug: str,
    slug: str,
    title: str,
    content_md: str,
    summary: str = "",
    chapter_slug: str | None = None,
    visibility: DocsVisibility = "internal",
    status: DocsPageStatus = "published",
    sort_order: int = 0,
    tags: list[str] | None = None,
    change_note: str = "",
    user_id: uuid.UUID | None = None,
    user_name: str = "",
    user_email: str | None = None,
) -> tuple[DocsPageDetailResponse, str]:
    book = await get_book_by_slug(session, workspace_id, slugify_docs(book_slug))
    if book is None:
        raise NotFoundException(message=f"Livro '{book_slug}' não encontrado neste workspace.")

    chapter_id: uuid.UUID | None = None
    clear_chapter = False
    if chapter_slug is not None:
        if chapter_slug.strip() == "":
            clear_chapter = True
        else:
            ch = (
                await session.execute(
                    select(DocsChapter).where(
                        DocsChapter.book_id == book.id,
                        DocsChapter.slug == slugify_docs(chapter_slug),
                    )
                )
            ).scalar_one_or_none()
            if ch is None:
                raise NotFoundException(
                    message=f"Capítulo '{chapter_slug}' não encontrado no livro '{book.slug}'."
                )
            chapter_id = ch.id

    clean_slug = slugify_docs(slug, fallback="pagina")
    existing = (
        await session.execute(
            select(DocsPage).where(DocsPage.book_id == book.id, DocsPage.slug == clean_slug)
        )
    ).scalar_one_or_none()
    if existing is None:
        created = await create_page(
            session,
            workspace_id,
            book.id,
            DocsPageCreate(
                slug=clean_slug,
                chapter_id=chapter_id,
                title=title,
                summary=summary,
                content_md=content_md,
                visibility=visibility,
                status=status,
                sort_order=sort_order,
                tags=tags or [],
                change_note=change_note or "Criação via MCP/API",
            ),
            user_id=user_id,
            user_name=user_name,
            user_email=user_email,
        )
        return created, "created"

    upd_kwargs: dict[str, Any] = {
        "title": title,
        "summary": summary,
        "content_md": content_md,
        "visibility": visibility,
        "status": status,
        "sort_order": sort_order,
        "change_note": change_note or "Atualização via MCP/API",
    }
    if tags is not None:
        upd_kwargs["tags"] = tags
    if clear_chapter:
        upd_kwargs["clear_chapter"] = True
    elif chapter_slug is not None:
        upd_kwargs["chapter_id"] = chapter_id

    updated = await update_page(
        session,
        workspace_id,
        existing.id,
        DocsPageUpdate(**upd_kwargs),
        user_id=user_id,
        user_name=user_name,
        user_email=user_email,
    )
    return updated, "updated"


# =========================================================================
# Portal Público Híbrido (docs.redepronta.com + /developers)
# =========================================================================


async def get_public_docs_bootstrap(
    session: AsyncSession,
    user: User | None,
) -> PublicDocsBootstrapResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)

    shelves_all = (
        await session.execute(
            select(DocsShelf)
            .options(*_shelf_load_options())
            .where(DocsShelf.is_active.is_(True))
            .order_by(DocsShelf.sort_order.asc(), DocsShelf.name.asc())
        )
    ).scalars().all()
    visible_shelves = [
        sh
        for sh in shelves_all
        if _can_view_container(sh.workspace_id, sh.visibility, sh.is_active, allowed_ws_ids)
    ]

    books_all = (
        await session.execute(
            select(DocsBook)
            .options(*_book_load_options())
            .where(DocsBook.is_active.is_(True))
            .order_by(DocsBook.sort_order.asc(), DocsBook.name.asc())
        )
    ).scalars().all()
    visible_books = [
        bk
        for bk in books_all
        if _can_view_container(bk.workspace_id, bk.visibility, bk.is_active, allowed_ws_ids)
    ]

    uncategorized: list[DocsBookSummaryResponse] = []
    dev_book_dto: DocsBookSummaryResponse | None = None
    total_pages = 0
    for bk in visible_books:
        dto = _serialize_book_summary(bk, allowed_ws_ids=allowed_ws_ids, public_filter=True)
        total_pages += dto.pages_count
        if (bk.is_developer_manual or bk.slug == "manual-do-desenvolvedor") and dev_book_dto is None:
            dev_book_dto = dto
        has_visible_shelf = any(
            lk.shelf is not None
            and _can_view_container(lk.shelf.workspace_id, lk.shelf.visibility, lk.shelf.is_active, allowed_ws_ids)
            for lk in (bk.shelf_links or [])
        )
        if not has_visible_shelf:
            uncategorized.append(dto)

    can_edit_admin = user is not None and (user.is_superuser or bool(allowed_ws_ids))
    return PublicDocsBootstrapResponse(
        authenticated=user is not None,
        user_email=user.email if user else None,
        user_name=user.full_name if user else None,
        can_edit_admin=can_edit_admin,
        shelves=[
            _serialize_shelf_summary(s, allowed_ws_ids=allowed_ws_ids, public_filter=True)
            for s in visible_shelves
        ],
        uncategorized_books=uncategorized,
        developer_book=dev_book_dto,
        total_shelves=len(visible_shelves),
        total_books=len(visible_books),
        total_pages=total_pages,
    )


async def get_public_shelf_by_slug(
    session: AsyncSession,
    slug: str,
    user: User | None,
) -> DocsShelfDetailResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)
    shelves = (
        await session.execute(
            select(DocsShelf)
            .options(*_shelf_load_options())
            .where(DocsShelf.slug == slug, DocsShelf.is_active.is_(True))
        )
    ).scalars().all()
    for sh in shelves:
        if _can_view_container(sh.workspace_id, sh.visibility, sh.is_active, allowed_ws_ids):
            return _serialize_shelf_detail(sh, allowed_ws_ids=allowed_ws_ids, public_filter=True)
    raise NotFoundException(message="Estante não encontrada ou restrita a usuários autenticados.")


async def _find_visible_book_by_slug(
    session: AsyncSession,
    slug: str,
    allowed_ws_ids: set[uuid.UUID] | None,
) -> DocsBook:
    books = (
        await session.execute(
            select(DocsBook)
            .options(*_book_load_options())
            .where(DocsBook.slug == slug, DocsBook.is_active.is_(True))
        )
    ).scalars().all()
    for bk in books:
        if _can_view_container(bk.workspace_id, bk.visibility, bk.is_active, allowed_ws_ids):
            return bk
    raise NotFoundException(message="Livro não encontrado ou restrito a usuários autenticados.")


async def get_public_book_tree_by_slug(
    session: AsyncSession,
    slug: str,
    user: User | None,
) -> DocsBookTreeResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)
    book = await _find_visible_book_by_slug(session, slug, allowed_ws_ids)
    return _serialize_book_tree(book, allowed_ws_ids=allowed_ws_ids, public_filter=True)


async def get_public_page_by_slugs(
    session: AsyncSession,
    book_slug: str,
    page_slug: str,
    user: User | None,
    *,
    increment_view: bool = True,
) -> DocsPageDetailResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)
    book = await _find_visible_book_by_slug(session, book_slug, allowed_ws_ids)

    target: DocsPage | None = None
    for cand in book.pages or []:
        if cand.slug == page_slug and _can_view_page(book, cand, allowed_ws_ids):
            target = cand
            break

    if target is None:
        raise NotFoundException(message="Página não encontrada ou indisponível para o seu nível de acesso.")

    if increment_view:
        target_id = target.id
        book_ws_id = book.workspace_id
        book_id = book.id
        target.view_count = int(target.view_count or 0) + 1
        await session.commit()
        session.expire(target, ["chapter", "revisions"])
        session.expire(book, ["shelf_links", "chapters", "pages"])
        loaded = await _get_page_or_404(session, book_ws_id, target_id)
        loaded_book = await _get_book_or_404(session, book_ws_id, book_id)
        return _serialize_page_detail(
            loaded,
            book=loaded_book,
            allowed_ws_ids=allowed_ws_ids,
            public_filter=True,
        )

    loaded = await _get_page_or_404(session, book.workspace_id, target.id)
    return _serialize_page_detail(
        loaded,
        book=book,
        allowed_ws_ids=allowed_ws_ids,
        public_filter=True,
    )


async def _find_visible_developer_book(
    session: AsyncSession,
    allowed_ws_ids: set[uuid.UUID] | None,
) -> DocsBook | None:
    stmt = (
        select(DocsBook)
        .options(*_book_load_options())
        .where(
            DocsBook.is_active.is_(True),
            or_(DocsBook.is_developer_manual.is_(True), DocsBook.slug == "manual-do-desenvolvedor"),
        )
        .order_by(DocsBook.is_developer_manual.desc(), DocsBook.created_at.asc())
    )
    for bk in (await session.execute(stmt)).scalars().all():
        if _can_view_container(bk.workspace_id, bk.visibility, bk.is_active, allowed_ws_ids):
            return bk
    return None


async def get_public_developers_portal(
    session: AsyncSession,
    user: User | None,
) -> PublicDevelopersPortalResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)
    dev_book = await _find_visible_developer_book(session, allowed_ws_ids)
    tree = (
        _serialize_book_tree(dev_book, allowed_ws_ids=allowed_ws_ids, public_filter=True)
        if dev_book is not None
        else None
    )
    can_edit_admin = user is not None and (user.is_superuser or bool(allowed_ws_ids))
    return PublicDevelopersPortalResponse(
        authenticated=user is not None,
        can_edit_admin=can_edit_admin,
        book=tree,
        openapi_json_url="/developers/openapi.json",
        openapi_yaml_url="/developers/openapi.yaml",
        llms_txt_url="/llms.txt",
        llms_full_txt_url="/llms-full.txt",
        mcp_endpoint_url="/api/v1/mcp",
    )


async def get_public_developer_page(
    session: AsyncSession,
    page_slug: str,
    user: User | None,
) -> DocsPageDetailResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)
    dev_book = await _find_visible_developer_book(session, allowed_ws_ids)
    if dev_book is None:
        raise NotFoundException(message="Manual do Desenvolvedor ainda não publicado.")
    return await get_public_page_by_slugs(
        session,
        dev_book.slug,
        page_slug,
        user,
        increment_view=True,
    )


async def search_public_docs(
    session: AsyncSession,
    query: str,
    user: User | None,
    *,
    book_slug: str | None = None,
    limit: int = 30,
) -> DocsSearchResponse:
    allowed_ws_ids = await _get_allowed_workspace_ids(session, user)
    q = (query or "").strip()
    like_pat = f"%{q}%"
    hits: list[DocsSearchHit] = []

    if not book_slug:
        shelves_stmt = select(DocsShelf).where(DocsShelf.is_active.is_(True))
        if q:
            shelves_stmt = shelves_stmt.where(
                or_(
                    DocsShelf.name.ilike(like_pat),
                    DocsShelf.slug.ilike(like_pat),
                    DocsShelf.description.ilike(like_pat),
                )
            )
        for sh in (await session.execute(shelves_stmt)).scalars().all():
            if _can_view_container(sh.workspace_id, sh.visibility, sh.is_active, allowed_ws_ids):
                hits.append(
                    DocsSearchHit(
                        entity_type="shelf",
                        id=sh.id,
                        slug=sh.slug,
                        title=sh.name,
                        snippet=_strip_markdown_for_snippet(sh.description, q),
                        visibility=_normalize_visibility(sh.visibility),
                        tags=list(sh.tags or []),
                        updated_at=sh.updated_at,
                    )
                )

    books_stmt = select(DocsBook).where(DocsBook.is_active.is_(True))
    if book_slug:
        books_stmt = books_stmt.where(DocsBook.slug == book_slug)
    if q:
        books_stmt = books_stmt.where(
            or_(
                DocsBook.name.ilike(like_pat),
                DocsBook.slug.ilike(like_pat),
                DocsBook.description.ilike(like_pat),
            )
        )
    for bk in (await session.execute(books_stmt)).scalars().all():
        if _can_view_container(bk.workspace_id, bk.visibility, bk.is_active, allowed_ws_ids):
            hits.append(
                DocsSearchHit(
                    entity_type="book",
                    id=bk.id,
                    slug=bk.slug,
                    book_slug=bk.slug,
                    title=bk.name,
                    snippet=_strip_markdown_for_snippet(bk.description, q),
                    visibility=_normalize_visibility(bk.visibility),
                    tags=list(bk.tags or []),
                    updated_at=bk.updated_at,
                )
            )

    pages_stmt = (
        select(DocsPage)
        .join(DocsBook, DocsPage.book_id == DocsBook.id)
        .options(selectinload(DocsPage.book))
        .where(DocsPage.status == "published", DocsBook.is_active.is_(True))
    )
    if book_slug:
        pages_stmt = pages_stmt.where(DocsBook.slug == book_slug)
    if q:
        pages_stmt = pages_stmt.where(
            or_(
                DocsPage.title.ilike(like_pat),
                DocsPage.slug.ilike(like_pat),
                DocsPage.summary.ilike(like_pat),
                DocsPage.content_md.ilike(like_pat),
            )
        )
    for pg in (await session.execute(pages_stmt.order_by(DocsPage.updated_at.desc()))).scalars().all():
        if pg.book is not None and _can_view_page(pg.book, pg, allowed_ws_ids):
            hits.append(
                DocsSearchHit(
                    entity_type="page",
                    id=pg.id,
                    slug=pg.slug,
                    book_slug=pg.book.slug,
                    title=pg.title,
                    snippet=_strip_markdown_for_snippet(pg.summary or pg.content_md, q),
                    visibility=_normalize_visibility(pg.visibility),
                    status="published",
                    tags=list(pg.tags or []),
                    updated_at=pg.updated_at,
                )
            )

    return DocsSearchResponse(query=q, total=len(hits[:limit]), items=hits[:limit])


# =========================================================================
# Geradores /llms.txt e /llms-full.txt (ESTRITAMENTE PÚBLICOS)
# =========================================================================


async def _load_strictly_public_books(session: AsyncSession) -> list[DocsBook]:
    stmt = (
        select(DocsBook)
        .options(*_book_load_options())
        .where(DocsBook.is_active.is_(True), DocsBook.visibility == "public")
        .order_by(DocsBook.is_developer_manual.desc(), DocsBook.sort_order.asc(), DocsBook.name.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def build_llms_txt(session: AsyncSession, base_url: str) -> str:
    clean_base = base_url.rstrip("/")
    books = await _load_strictly_public_books(session)
    lines: list[str] = [
        "# SoftForge — Central de Documentação e Desenvolvedores",
        "",
        "> Documentação oficial de produto, arquitetura, API REST (OpenAPI 3.1) e integração MCP para agentes autônomos.",
        "",
        "## Recursos para Desenvolvedores & Agentes",
        f"- [Portal de Desenvolvedores]({clean_base}/developers): Visão geral, guias rápidos e integrações",
        f"- [Referência Interativa da API (Scalar)]({clean_base}/developers/referencia): Documentação explorável dos endpoints",
        f"- [Especificação OpenAPI (JSON)]({clean_base}/developers/openapi.json): Contrato OpenAPI 3.1 ao vivo",
        f"- [Especificação OpenAPI (YAML)]({clean_base}/developers/openapi.yaml): Contrato OpenAPI 3.1 em YAML",
        f"- [Guia de Integração para Agentes]({clean_base}/developers/agentes): Snippets MCP para Antigravity, Claude, Codex e Hermes",
        f"- [Corpus Completo (/llms-full.txt)]({clean_base}/llms-full.txt): Todas as páginas públicas consolidadas",
        "",
    ]

    for bk in books:
        ordered = [
            (p, ch)
            for p, ch in _linear_book_pages(bk, allowed_ws_ids=set(), public_filter=True)
            if p.visibility == "public" and p.status == "published"
        ]
        if not ordered and not bk.description:
            continue
        lines.append(f"## {bk.name}")
        if bk.description:
            lines.append(f"> {bk.description}")
        is_dev = bk.is_developer_manual or bk.slug == "manual-do-desenvolvedor"
        for page, ch_name in ordered:
            url = (
                f"{clean_base}/developers/{page.slug}"
                if is_dev
                else f"{clean_base}/livros/{bk.slug}/{page.slug}"
            )
            prefix = f"{ch_name} — " if ch_name else ""
            summary_tail = f": {page.summary}" if page.summary else ""
            lines.append(f"- [{prefix}{page.title}]({url}){summary_tail}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


async def build_llms_full_txt(session: AsyncSession, base_url: str) -> str:
    clean_base = base_url.rstrip("/")
    books = await _load_strictly_public_books(session)
    sections: list[str] = [
        "# SoftForge — Corpus Completo de Documentação Pública",
        "",
        f"Fonte: {clean_base}/llms.txt",
        f"OpenAPI JSON: {clean_base}/developers/openapi.json",
        f"OpenAPI YAML: {clean_base}/developers/openapi.yaml",
        "",
        "---",
        "",
    ]

    for bk in books:
        ordered = [
            (p, ch)
            for p, ch in _linear_book_pages(bk, allowed_ws_ids=set(), public_filter=True)
            if p.visibility == "public" and p.status == "published"
        ]
        if not ordered:
            continue
        is_dev = bk.is_developer_manual or bk.slug == "manual-do-desenvolvedor"
        sections.append(f"# Livro: {bk.name}")
        if bk.description:
            sections.append(f"\n{bk.description}\n")
        for page, ch_name in ordered:
            url = (
                f"{clean_base}/developers/{page.slug}"
                if is_dev
                else f"{clean_base}/livros/{bk.slug}/{page.slug}"
            )
            ch_info = f" ({ch_name})" if ch_name else ""
            sections.append(f"## {page.title}{ch_info}")
            sections.append(f"URL: {url}")
            if page.summary:
                sections.append(f"Resumo: {page.summary}")
            sections.append("")
            sections.append((page.content_md or "").strip())
            sections.append("\n---\n")

    return "\n".join(sections).rstrip() + "\n"
