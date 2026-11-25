"""Ferramentas MCP (Model Context Protocol) da fatia Docs no barramento `/api/v1/mcp`."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth.models import User
from src.slices.docs.schemas import DocsPageStatus, DocsVisibility
from src.slices.docs.service import (
    _serialize_book_tree,
    delete_page,
    get_book_by_slug,
    get_page_detail,
    list_books,
    list_shelves,
    search_workspace_docs,
    slugify_docs,
    upsert_book_by_slug,
    upsert_chapter_by_slug,
    upsert_page_by_slug,
    upsert_shelf_by_slug,
)

SLICE_MCP_META = {
    "slice_id": "docs",
    "slice_label": "Docs & Documentação",
    "category": "addon",
    "description": "Leitura, busca e autoria de estantes, livros, capítulos e páginas no App Docs.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_docs_shelves",
        "description": "Lista todas as estantes de documentação cadastradas no workspace.",
        "required_scope": "read",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_docs_books",
        "description": "Lista os livros de documentação do workspace (opcionalmente filtrados por estante).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "shelf_slug": {"type": "string", "description": "Slug opcional da estante para filtrar"}
            },
        },
    },
    {
        "name": "get_docs_book",
        "description": "Retorna a árvore completa (capítulos e páginas) de um livro pelo slug.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {"book_slug": {"type": "string", "description": "Slug do livro"}},
            "required": ["book_slug"],
        },
    },
    {
        "name": "get_docs_page",
        "description": "Lê o conteúdo Markdown completo e metadados de uma página pelo slug do livro e da página.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_slug": {"type": "string", "description": "Slug do livro"},
                "page_slug": {"type": "string", "description": "Slug da página"},
            },
            "required": ["book_slug", "page_slug"],
        },
    },
    {
        "name": "search_docs",
        "description": "Pesquisa estantes, livros e páginas de documentação no workspace.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Termos de busca"},
                "book_slug": {"type": "string", "description": "Slug opcional do livro"},
                "visibility": {"type": "string", "enum": ["public", "internal"]},
                "limit": {"type": "integer", "default": 20},
            },
            "required": ["query"],
        },
    },
    {
        "name": "upsert_docs_shelf",
        "description": "Cria ou atualiza uma estante de documentação e seus vínculos com livros.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string"},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "visibility": {"type": "string", "enum": ["public", "internal"], "default": "internal"},
                "book_slugs": {"type": "array", "items": {"type": "string"}},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["slug", "name"],
        },
    },
    {
        "name": "upsert_docs_book",
        "description": "Cria ou atualiza um livro de documentação (opcionalmente marcando como Manual do Desenvolvedor).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string"},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "visibility": {"type": "string", "enum": ["public", "internal"], "default": "internal"},
                "is_developer_manual": {"type": "boolean", "default": False},
                "shelf_slugs": {"type": "array", "items": {"type": "string"}},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["slug", "name"],
        },
    },
    {
        "name": "upsert_docs_chapter",
        "description": "Cria ou atualiza um capítulo dentro de um livro existente.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_slug": {"type": "string"},
                "slug": {"type": "string"},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "sort_order": {"type": "integer", "default": 0},
            },
            "required": ["book_slug", "slug", "name"],
        },
    },
    {
        "name": "upsert_docs_page",
        "description": "Cria ou atualiza uma página Markdown em um livro (gerando revisão automática).",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_slug": {"type": "string"},
                "slug": {"type": "string"},
                "title": {"type": "string"},
                "content_md": {"type": "string"},
                "summary": {"type": "string"},
                "chapter_slug": {"type": "string"},
                "visibility": {"type": "string", "enum": ["public", "internal"], "default": "internal"},
                "status": {"type": "string", "enum": ["draft", "published"], "default": "published"},
                "sort_order": {"type": "integer", "default": 0},
                "tags": {"type": "array", "items": {"type": "string"}},
                "change_note": {"type": "string"},
            },
            "required": ["book_slug", "slug", "title", "content_md"],
        },
    },
    {
        "name": "delete_docs_page",
        "description": "Exclui uma página pelo slug do livro e da página.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_slug": {"type": "string"},
                "page_slug": {"type": "string"},
            },
            "required": ["book_slug", "page_slug"],
        },
    },
]


def _json_result(payload: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]}


def _error_result(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User | None = None,
) -> dict[str, Any]:
    """Despacha ferramentas MCP nativas da fatia Docs."""
    uid = user.id if user else None
    uname = user.full_name if user else "Agente MCP"
    uemail = user.email if user else None

    if tool_name == "list_docs_shelves":
        shelves = await list_shelves(session, workspace_id)
        return _json_result([s.model_dump(mode="json") for s in shelves])

    if tool_name == "list_docs_books":
        books = await list_books(session, workspace_id)
        shelf_slug = str(arguments.get("shelf_slug") or "").strip()
        if shelf_slug:
            target_slug = slugify_docs(shelf_slug)
            books = [b for b in books if target_slug in b.shelf_slugs]
        return _json_result([b.model_dump(mode="json") for b in books])

    if tool_name == "get_docs_book":
        b_slug = slugify_docs(str(arguments["book_slug"]))
        book_obj = await get_book_by_slug(session, workspace_id, b_slug)
        if book_obj is None:
            return _error_result(f"Livro '{arguments['book_slug']}' não encontrado.")
        return _json_result(_serialize_book_tree(book_obj).model_dump(mode="json"))

    if tool_name == "get_docs_page":
        b_slug = slugify_docs(str(arguments["book_slug"]))
        p_slug = slugify_docs(str(arguments["page_slug"]))
        book_obj = await get_book_by_slug(session, workspace_id, b_slug)
        if book_obj is None:
            return _error_result(f"Livro '{arguments['book_slug']}' não encontrado.")
        target_page = next((p for p in (book_obj.pages or []) if p.slug == p_slug), None)
        if target_page is None:
            return _error_result(f"Página '{arguments['page_slug']}' não encontrada no livro '{b_slug}'.")
        page_dto = await get_page_detail(session, workspace_id, target_page.id)
        return _json_result(page_dto.model_dump(mode="json"))

    if tool_name == "search_docs":
        vis_raw = arguments.get("visibility")
        vis_arg: Any = vis_raw if vis_raw in ("public", "internal") else None
        search_res = await search_workspace_docs(
            session,
            workspace_id,
            str(arguments.get("query") or ""),
            book_slug=str(arguments["book_slug"]) if arguments.get("book_slug") else None,
            visibility=vis_arg,
            limit=int(arguments.get("limit") or 20),
        )
        return _json_result(search_res.model_dump(mode="json"))

    if tool_name == "upsert_docs_shelf":
        vis_s: DocsVisibility = "public" if arguments.get("visibility") == "public" else "internal"
        shelf_dto, shelf_act = await upsert_shelf_by_slug(
            session,
            workspace_id,
            slug=str(arguments["slug"]),
            name=str(arguments["name"]),
            description=str(arguments.get("description") or ""),
            visibility=vis_s,
            book_slugs=[str(x) for x in arguments["book_slugs"]] if isinstance(arguments.get("book_slugs"), list) else None,
            tags=[str(x) for x in arguments["tags"]] if isinstance(arguments.get("tags"), list) else None,
            user_id=uid,
            user_email=uemail,
        )
        return _json_result({"action": shelf_act, "shelf": shelf_dto.model_dump(mode="json")})

    if tool_name == "upsert_docs_book":
        vis_b: DocsVisibility = "public" if arguments.get("visibility") == "public" else "internal"
        book_dto, book_act = await upsert_book_by_slug(
            session,
            workspace_id,
            slug=str(arguments["slug"]),
            name=str(arguments["name"]),
            description=str(arguments.get("description") or ""),
            visibility=vis_b,
            is_developer_manual=bool(arguments.get("is_developer_manual", False)),
            shelf_slugs=[str(x) for x in arguments["shelf_slugs"]] if isinstance(arguments.get("shelf_slugs"), list) else None,
            tags=[str(x) for x in arguments["tags"]] if isinstance(arguments.get("tags"), list) else None,
            user_id=uid,
            user_email=uemail,
        )
        return _json_result({"action": book_act, "book": book_dto.model_dump(mode="json")})

    if tool_name == "upsert_docs_chapter":
        ch_dto, ch_act = await upsert_chapter_by_slug(
            session,
            workspace_id,
            book_slug=str(arguments["book_slug"]),
            slug=str(arguments["slug"]),
            name=str(arguments["name"]),
            description=str(arguments.get("description") or ""),
            sort_order=int(arguments.get("sort_order") or 0),
            user_id=uid,
            user_email=uemail,
        )
        return _json_result({"action": ch_act, "chapter": ch_dto.model_dump(mode="json")})

    if tool_name == "upsert_docs_page":
        vis_p: DocsVisibility = "public" if arguments.get("visibility") == "public" else "internal"
        st_p: DocsPageStatus = "draft" if arguments.get("status") == "draft" else "published"
        page_dto, page_act = await upsert_page_by_slug(
            session,
            workspace_id,
            book_slug=str(arguments["book_slug"]),
            slug=str(arguments["slug"]),
            title=str(arguments["title"]),
            content_md=str(arguments["content_md"]),
            summary=str(arguments.get("summary") or ""),
            chapter_slug=str(arguments["chapter_slug"]) if arguments.get("chapter_slug") is not None else None,
            visibility=vis_p,
            status=st_p,
            sort_order=int(arguments.get("sort_order") or 0),
            tags=[str(x) for x in arguments["tags"]] if isinstance(arguments.get("tags"), list) else None,
            change_note=str(arguments.get("change_note") or ""),
            user_id=uid,
            user_name=uname,
            user_email=uemail,
        )
        return _json_result({"action": page_act, "page": page_dto.model_dump(mode="json")})

    if tool_name == "delete_docs_page":
        b_slug_del = slugify_docs(str(arguments["book_slug"]))
        p_slug_del = slugify_docs(str(arguments["page_slug"]))
        book_del = await get_book_by_slug(session, workspace_id, b_slug_del)
        if book_del is None:
            return _error_result(f"Livro '{arguments['book_slug']}' não encontrado.")
        page_del = next((p for p in (book_del.pages or []) if p.slug == p_slug_del), None)
        if page_del is None:
            return _error_result(f"Página '{arguments['page_slug']}' não encontrada.")
        await delete_page(session, workspace_id, page_del.id, user_id=uid, user_email=uemail)
        return _json_result({"deleted": True, "book_slug": b_slug_del, "page_slug": p_slug_del})

    return _error_result(f"Ferramenta MCP '{tool_name}' desconhecida na fatia docs.")
