"""Rotas HTTP da fatia Docs: Painel Workspace (`/doc`), Portal Público e Desenvolvedores."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user, get_optional_current_user
from src.slices.auth.models import User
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
    DocsPageRestoreResponse,
    DocsPageRevisionDetailResponse,
    DocsPageRevisionSummaryResponse,
    DocsPageUpdate,
    DocsSearchResponse,
    DocsShelfCreate,
    DocsShelfDetailResponse,
    DocsShelfSummaryResponse,
    DocsShelfUpdate,
    DocsVisibility,
    PublicDevelopersPortalResponse,
    PublicDocsBootstrapResponse,
)
from src.slices.docs.service import (
    build_llms_full_txt,
    build_llms_txt,
    create_book,
    create_chapter,
    create_page,
    create_shelf,
    delete_book,
    delete_chapter,
    delete_page,
    delete_shelf,
    get_book_tree,
    get_docs_bootstrap,
    get_page_detail,
    get_page_revision,
    get_public_book_tree_by_slug,
    get_public_developer_page,
    get_public_developers_portal,
    get_public_docs_bootstrap,
    get_public_page_by_slugs,
    get_public_shelf_by_slug,
    get_shelf_detail,
    list_books,
    list_page_revisions,
    list_shelves,
    restore_page_revision,
    search_public_docs,
    search_workspace_docs,
    serialize_openapi_yaml,
    update_book,
    update_chapter,
    update_page,
    update_shelf,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Docs"])
public_docs_root_router = APIRouter(tags=["Docs Público & Desenvolvedores"])
extra_routers = [("", public_docs_root_router)]


# =========================================================================
# 1. Gestão do Workspace (`/api/v1/workspaces/{workspace_id}/docs/...`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/docs/bootstrap",
    response_model=DocsBootstrapResponse,
    summary="Carrega estantes, livros, páginas recentes e métricas do App Docs",
)
async def get_docs_bootstrap_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsBootstrapResponse:
    _ = membership
    return await get_docs_bootstrap(session, workspace_id)


@router.get(
    "/workspaces/{workspace_id}/docs/shelves",
    response_model=list[DocsShelfSummaryResponse],
    summary="Listar estantes de documentação do workspace",
)
async def list_shelves_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[DocsShelfSummaryResponse]:
    _ = membership
    return await list_shelves(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/docs/shelves",
    response_model=DocsShelfDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar estante de documentação",
)
async def create_shelf_endpoint(
    workspace_id: uuid.UUID,
    req: DocsShelfCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsShelfDetailResponse:
    _ = membership
    return await create_shelf(
        session,
        workspace_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.get(
    "/workspaces/{workspace_id}/docs/shelves/{shelf_id}",
    response_model=DocsShelfDetailResponse,
    summary="Obter detalhes de uma estante e seus livros",
)
async def get_shelf_endpoint(
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsShelfDetailResponse:
    _ = membership
    return await get_shelf_detail(session, workspace_id, shelf_id)


@router.put(
    "/workspaces/{workspace_id}/docs/shelves/{shelf_id}",
    response_model=DocsShelfDetailResponse,
    summary="Atualizar estante de documentação",
)
async def update_shelf_endpoint(
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
    req: DocsShelfUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsShelfDetailResponse:
    _ = membership
    return await update_shelf(
        session,
        workspace_id,
        shelf_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.delete(
    "/workspaces/{workspace_id}/docs/shelves/{shelf_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir estante de documentação",
)
async def delete_shelf_endpoint(
    workspace_id: uuid.UUID,
    shelf_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_shelf(
        session,
        workspace_id,
        shelf_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/workspaces/{workspace_id}/docs/books",
    response_model=list[DocsBookSummaryResponse],
    summary="Listar livros de documentação do workspace",
)
async def list_books_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[DocsBookSummaryResponse]:
    _ = membership
    return await list_books(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/docs/books",
    response_model=DocsBookTreeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar livro de documentação",
)
async def create_book_endpoint(
    workspace_id: uuid.UUID,
    req: DocsBookCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsBookTreeResponse:
    _ = membership
    return await create_book(
        session,
        workspace_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.get(
    "/workspaces/{workspace_id}/docs/books/{book_id}",
    response_model=DocsBookTreeResponse,
    summary="Obter árvore completa (capítulos e páginas) de um livro",
)
async def get_book_tree_endpoint(
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsBookTreeResponse:
    _ = membership
    return await get_book_tree(session, workspace_id, book_id)


@router.put(
    "/workspaces/{workspace_id}/docs/books/{book_id}",
    response_model=DocsBookTreeResponse,
    summary="Atualizar livro de documentação",
)
async def update_book_endpoint(
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    req: DocsBookUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsBookTreeResponse:
    _ = membership
    return await update_book(
        session,
        workspace_id,
        book_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.delete(
    "/workspaces/{workspace_id}/docs/books/{book_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir livro e seus capítulos/páginas",
)
async def delete_book_endpoint(
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_book(
        session,
        workspace_id,
        book_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/workspaces/{workspace_id}/docs/books/{book_id}/chapters",
    response_model=DocsChapterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar capítulo dentro de um livro",
)
async def create_chapter_endpoint(
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    req: DocsChapterCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsChapterResponse:
    _ = membership
    return await create_chapter(
        session,
        workspace_id,
        book_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.put(
    "/workspaces/{workspace_id}/docs/chapters/{chapter_id}",
    response_model=DocsChapterResponse,
    summary="Atualizar capítulo",
)
async def update_chapter_endpoint(
    workspace_id: uuid.UUID,
    chapter_id: uuid.UUID,
    req: DocsChapterUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsChapterResponse:
    _ = membership
    return await update_chapter(
        session,
        workspace_id,
        chapter_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.delete(
    "/workspaces/{workspace_id}/docs/chapters/{chapter_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir capítulo preservando páginas soltas no livro",
)
async def delete_chapter_endpoint(
    workspace_id: uuid.UUID,
    chapter_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_chapter(
        session,
        workspace_id,
        chapter_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/workspaces/{workspace_id}/docs/books/{book_id}/pages",
    response_model=DocsPageDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar página Markdown em um livro",
)
async def create_page_endpoint(
    workspace_id: uuid.UUID,
    book_id: uuid.UUID,
    req: DocsPageCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsPageDetailResponse:
    _ = membership
    return await create_page(
        session,
        workspace_id,
        book_id,
        req,
        user_id=current_user.id,
        user_name=current_user.full_name,
        user_email=current_user.email,
    )


@router.get(
    "/workspaces/{workspace_id}/docs/pages/{page_id}",
    response_model=DocsPageDetailResponse,
    summary="Obter conteúdo completo e metadados de uma página",
)
async def get_page_endpoint(
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsPageDetailResponse:
    _ = membership
    return await get_page_detail(session, workspace_id, page_id)


@router.put(
    "/workspaces/{workspace_id}/docs/pages/{page_id}",
    response_model=DocsPageDetailResponse,
    summary="Atualizar página Markdown gerando nova revisão automática",
)
async def update_page_endpoint(
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    req: DocsPageUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsPageDetailResponse:
    _ = membership
    return await update_page(
        session,
        workspace_id,
        page_id,
        req,
        user_id=current_user.id,
        user_name=current_user.full_name,
        user_email=current_user.email,
    )


@router.delete(
    "/workspaces/{workspace_id}/docs/pages/{page_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir página e suas revisões",
)
async def delete_page_endpoint(
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_page(
        session,
        workspace_id,
        page_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/workspaces/{workspace_id}/docs/pages/{page_id}/revisions",
    response_model=list[DocsPageRevisionSummaryResponse],
    summary="Listar histórico de revisões de uma página",
)
async def list_page_revisions_endpoint(
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[DocsPageRevisionSummaryResponse]:
    _ = membership
    return await list_page_revisions(session, workspace_id, page_id)


@router.get(
    "/workspaces/{workspace_id}/docs/pages/{page_id}/revisions/{revision_id}",
    response_model=DocsPageRevisionDetailResponse,
    summary="Consultar snapshot completo de uma revisão específica",
)
async def get_page_revision_endpoint(
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    revision_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsPageRevisionDetailResponse:
    _ = membership
    return await get_page_revision(session, workspace_id, page_id, revision_id)


@router.post(
    "/workspaces/{workspace_id}/docs/pages/{page_id}/revisions/{revision_id}/restore",
    response_model=DocsPageRestoreResponse,
    summary="Restaurar página para uma revisão anterior",
)
async def restore_page_revision_endpoint(
    workspace_id: uuid.UUID,
    page_id: uuid.UUID,
    revision_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> DocsPageRestoreResponse:
    _ = membership
    return await restore_page_revision(
        session,
        workspace_id,
        page_id,
        revision_id,
        user_id=current_user.id,
        user_name=current_user.full_name,
        user_email=current_user.email,
    )


@router.get(
    "/workspaces/{workspace_id}/docs/search",
    response_model=DocsSearchResponse,
    summary="Pesquisar estantes, livros e páginas no workspace",
)
async def search_workspace_docs_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str = Query(default=""),
    book_slug: str | None = Query(default=None),
    visibility: DocsVisibility | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
) -> DocsSearchResponse:
    _ = membership
    return await search_workspace_docs(
        session,
        workspace_id,
        q,
        book_slug=book_slug,
        visibility=visibility,
        limit=limit,
    )


# =========================================================================
# 2. Portal Público Híbrido (`/api/v1/docs/public/...`)
# =========================================================================


@router.get(
    "/docs/public/bootstrap",
    response_model=PublicDocsBootstrapResponse,
    summary="Portal público: lista estantes, livros soltos e manual do desenvolvedor",
)
async def get_public_docs_bootstrap_endpoint(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> PublicDocsBootstrapResponse:
    return await get_public_docs_bootstrap(session, current_user)


@router.get(
    "/docs/public/shelves/{slug}",
    response_model=DocsShelfDetailResponse,
    summary="Portal público: detalhes de uma estante por slug",
)
async def get_public_shelf_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> DocsShelfDetailResponse:
    return await get_public_shelf_by_slug(session, slug, current_user)


@router.get(
    "/docs/public/books/{slug}",
    response_model=DocsBookTreeResponse,
    summary="Portal público: árvore de capítulos e páginas de um livro",
)
async def get_public_book_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> DocsBookTreeResponse:
    return await get_public_book_tree_by_slug(session, slug, current_user)


@router.get(
    "/docs/public/books/{book_slug}/pages/{page_slug}",
    response_model=DocsPageDetailResponse,
    summary="Portal público: leitura completa de uma página",
)
async def get_public_page_endpoint(
    book_slug: str,
    page_slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> DocsPageDetailResponse:
    return await get_public_page_by_slugs(
        session,
        book_slug,
        page_slug,
        current_user,
        increment_view=True,
    )


@router.get(
    "/docs/public/developers",
    response_model=PublicDevelopersPortalResponse,
    summary="Portal público: dados estruturados para /developers (Manual do Desenvolvedor)",
)
async def get_public_developers_portal_endpoint(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> PublicDevelopersPortalResponse:
    return await get_public_developers_portal(session, current_user)


@router.get(
    "/docs/public/developers/{page_slug}",
    response_model=DocsPageDetailResponse,
    summary="Portal público: leitura de guia no Manual do Desenvolvedor (/developers)",
)
async def get_public_developer_page_endpoint(
    page_slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> DocsPageDetailResponse:
    return await get_public_developer_page(session, page_slug, current_user)


@router.get(
    "/docs/public/search",
    response_model=DocsSearchResponse,
    summary="Portal público: busca global respeitando visibilidade do visitante/usuário",
)
async def search_public_docs_endpoint(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
    q: str = Query(default=""),
    book_slug: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
) -> DocsSearchResponse:
    return await search_public_docs(
        session,
        q,
        current_user,
        book_slug=book_slug,
        limit=limit,
    )


# =========================================================================
# 3. Rotas Raiz Públicas (/llms.txt, /llms-full.txt, /developers/openapi.*)
# =========================================================================


@public_docs_root_router.get(
    "/llms.txt",
    response_class=PlainTextResponse,
    summary="Índice público de documentação otimizado para LLMs (llms.txt)",
)
async def get_llms_txt_endpoint(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> PlainTextResponse:
    base_url = str(request.base_url).rstrip("/")
    text = await build_llms_txt(session, base_url)
    return PlainTextResponse(content=text, media_type="text/plain; charset=utf-8")


@public_docs_root_router.get(
    "/llms-full.txt",
    response_class=PlainTextResponse,
    summary="Corpus Markdown completo das documentações públicas para LLMs",
)
async def get_llms_full_txt_endpoint(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> PlainTextResponse:
    base_url = str(request.base_url).rstrip("/")
    text = await build_llms_full_txt(session, base_url)
    return PlainTextResponse(content=text, media_type="text/plain; charset=utf-8")


@public_docs_root_router.get(
    "/developers/openapi.json",
    summary="Especificação OpenAPI 3.1 viva em JSON",
)
async def get_developers_openapi_json_endpoint(request: Request) -> JSONResponse:
    return JSONResponse(content=request.app.openapi())


@public_docs_root_router.get(
    "/developers/openapi.yaml",
    summary="Especificação OpenAPI 3.1 viva em YAML",
)
async def get_developers_openapi_yaml_endpoint(request: Request) -> Response:
    yaml_text = serialize_openapi_yaml(request.app.openapi())
    return Response(content=yaml_text, media_type="application/yaml; charset=utf-8")
