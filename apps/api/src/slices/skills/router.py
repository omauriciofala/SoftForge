"""Rotas HTTP da fatia Skills Hub: Painel Workspace, Vitrine Pública e MCPs Virtuais Streamable HTTP."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user, get_optional_current_user
from src.slices.auth.models import User
from src.slices.skills.schemas import (
    AgentSkillCreate,
    AgentSkillDetailResponse,
    AgentSkillUpdate,
    PublicBlogArticleDetailResponse,
    PublicBlogListResponse,
    PublicCatalogListResponse,
    PublicSkillDetailResponse,
    PublicSkillFileContentResponse,
    SkillArticleCreate,
    SkillArticleDetailResponse,
    SkillArticleSummaryResponse,
    SkillArticleUpdate,
    SkillCatalogCreate,
    SkillCatalogResponse,
    SkillCatalogUpdate,
    SkillFileResponse,
    SkillFileUpsertRequest,
    SkillImportResultResponse,
    SkillsBootstrapResponse,
)
from src.slices.skills.service import (
    _serialize_article_detail,
    _serialize_article_summary,
    _serialize_catalog,
    _serialize_file,
    _serialize_skill_detail,
    build_skill_zip_bytes,
    create_article,
    create_catalog,
    create_skill,
    delete_article,
    delete_catalog,
    delete_skill,
    delete_skill_file,
    download_public_skill_zip,
    get_article_by_id,
    get_public_article_detail,
    get_public_articles_listing,
    get_public_catalog_listing,
    get_public_skill_detail,
    get_public_skill_file,
    get_skill_by_id,
    get_skills_bootstrap,
    handle_virtual_mcp_rpc,
    import_skill_from_zip,
    list_workspace_articles,
    update_article,
    update_catalog,
    update_skill,
    upsert_skill_file,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Skills Hub"])
public_mcp_router = APIRouter(tags=["Skills Virtual MCP"])
extra_routers = [("", public_mcp_router)]


# =========================================================================
# 1. Gestão do Workspace (`/api/v1/workspaces/{workspace_id}/skills/...`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/skills/bootstrap",
    response_model=SkillsBootstrapResponse,
    summary="Carrega skills, catálogos virtuais e métricas do workspace",
)
async def get_skills_bootstrap_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillsBootstrapResponse:
    _ = membership
    return await get_skills_bootstrap(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/skills",
    response_model=AgentSkillDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar nova skill (SKILL.md) no workspace",
)
async def create_skill_endpoint(
    workspace_id: uuid.UUID,
    req: AgentSkillCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AgentSkillDetailResponse:
    _ = membership
    skill = await create_skill(
        session,
        workspace_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_skill_detail(skill)


@router.post(
    "/workspaces/{workspace_id}/skills/import-zip",
    response_model=SkillImportResultResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Importar skill e arquivos auxiliares a partir de pacote .zip",
)
async def import_skill_zip_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
    catalog_id: uuid.UUID | None = Form(default=None),
    is_public: bool | None = Form(default=None),
) -> SkillImportResultResponse:
    _ = membership
    raw = await file.read()
    return await import_skill_from_zip(
        session,
        workspace_id,
        raw,
        filename_hint=file.filename or "skill.zip",
        catalog_id=catalog_id,
        is_public=is_public,
        user_id=current_user.id,
        user_email=current_user.email,
    )


@router.post(
    "/workspaces/{workspace_id}/skills/catalogs",
    response_model=SkillCatalogResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar catálogo MCP Virtual (público ou privado)",
)
async def create_catalog_endpoint(
    workspace_id: uuid.UUID,
    req: SkillCatalogCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillCatalogResponse:
    _ = membership
    cat = await create_catalog(
        session,
        workspace_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_catalog(cat)


@router.put(
    "/workspaces/{workspace_id}/skills/catalogs/{catalog_id}",
    response_model=SkillCatalogResponse,
    summary="Atualizar catálogo MCP Virtual e suas skills vinculadas",
)
async def update_catalog_endpoint(
    workspace_id: uuid.UUID,
    catalog_id: uuid.UUID,
    req: SkillCatalogUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillCatalogResponse:
    _ = membership
    cat = await update_catalog(
        session,
        workspace_id,
        catalog_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_catalog(cat)


@router.delete(
    "/workspaces/{workspace_id}/skills/catalogs/{catalog_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir catálogo MCP Virtual",
)
async def delete_catalog_endpoint(
    workspace_id: uuid.UUID,
    catalog_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_catalog(
        session,
        workspace_id,
        catalog_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/workspaces/{workspace_id}/skills/articles",
    response_model=list[SkillArticleSummaryResponse],
    summary="Listar artigos e guias do blog de skills do workspace",
)
async def list_skill_articles_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[SkillArticleSummaryResponse]:
    _ = membership
    articles = await list_workspace_articles(session, workspace_id)
    return [_serialize_article_summary(a) for a in articles]


@router.post(
    "/workspaces/{workspace_id}/skills/articles",
    response_model=SkillArticleDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo artigo no blog da vitrine de skills",
)
async def create_skill_article_endpoint(
    workspace_id: uuid.UUID,
    req: SkillArticleCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillArticleDetailResponse:
    _ = membership
    article = await create_article(
        session,
        workspace_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_article_detail(article)


@router.get(
    "/workspaces/{workspace_id}/skills/articles/{article_id}",
    response_model=SkillArticleDetailResponse,
    summary="Obter detalhes completos de um artigo do blog",
)
async def get_skill_article_detail_endpoint(
    workspace_id: uuid.UUID,
    article_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillArticleDetailResponse:
    _ = membership
    article = await get_article_by_id(session, workspace_id, article_id)
    return _serialize_article_detail(article)


@router.put(
    "/workspaces/{workspace_id}/skills/articles/{article_id}",
    response_model=SkillArticleDetailResponse,
    summary="Atualizar artigo do blog da vitrine",
)
async def update_skill_article_endpoint(
    workspace_id: uuid.UUID,
    article_id: uuid.UUID,
    req: SkillArticleUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillArticleDetailResponse:
    _ = membership
    article = await update_article(
        session,
        workspace_id,
        article_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_article_detail(article)


@router.delete(
    "/workspaces/{workspace_id}/skills/articles/{article_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir artigo do blog da vitrine",
)
async def delete_skill_article_endpoint(
    workspace_id: uuid.UUID,
    article_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_article(
        session,
        workspace_id,
        article_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/workspaces/{workspace_id}/skills/{skill_id}",
    response_model=AgentSkillDetailResponse,
    summary="Obter detalhes completos e arquivos auxiliares de uma skill",
)
async def get_skill_detail_endpoint(
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AgentSkillDetailResponse:
    _ = membership
    skill = await get_skill_by_id(session, workspace_id, skill_id)
    return _serialize_skill_detail(skill)


@router.put(
    "/workspaces/{workspace_id}/skills/{skill_id}",
    response_model=AgentSkillDetailResponse,
    summary="Atualizar skill existente",
)
async def update_skill_endpoint(
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    req: AgentSkillUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AgentSkillDetailResponse:
    _ = membership
    skill = await update_skill(
        session,
        workspace_id,
        skill_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_skill_detail(skill)


@router.delete(
    "/workspaces/{workspace_id}/skills/{skill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir skill do workspace",
)
async def delete_skill_endpoint(
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_skill(
        session,
        workspace_id,
        skill_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/workspaces/{workspace_id}/skills/{skill_id}/files",
    response_model=SkillFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Adicionar ou atualizar arquivo auxiliar da skill",
)
async def upsert_skill_file_endpoint(
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    req: SkillFileUpsertRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> SkillFileResponse:
    _ = membership
    file_obj = await upsert_skill_file(
        session,
        workspace_id,
        skill_id,
        req,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return _serialize_file(file_obj)


@router.delete(
    "/workspaces/{workspace_id}/skills/{skill_id}/files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir arquivo auxiliar da skill",
)
async def delete_skill_file_endpoint(
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    file_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    await delete_skill_file(
        session,
        workspace_id,
        skill_id,
        file_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/workspaces/{workspace_id}/skills/{skill_id}/download",
    summary="Baixar pacote .zip completo da skill (SKILL.md + arquivos auxiliares)",
)
async def download_workspace_skill_zip_endpoint(
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    _ = membership
    skill = await get_skill_by_id(session, workspace_id, skill_id)
    skill.download_count += 1
    session.add(skill)
    await session.commit()
    zip_bytes = build_skill_zip_bytes(skill)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{skill.slug}.zip"'},
    )


# =========================================================================
# 2. Vitrine Pública (`/api/v1/skills/public/...` — Sem Autenticação)
# =========================================================================


@router.get(
    "/skills/public/catalog",
    response_model=PublicCatalogListResponse,
    summary="Vitrine pública de skills e catálogos abertos",
)
async def get_public_catalog_endpoint(
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    catalog: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PublicCatalogListResponse:
    return await get_public_catalog_listing(
        session,
        query=q,
        catalog_slug=catalog,
        tag=tag,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/skills/public/skills/{slug}",
    response_model=PublicSkillDetailResponse,
    summary="Leitura pública do SKILL.md e lista de anexos",
)
async def get_public_skill_detail_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> PublicSkillDetailResponse:
    return await get_public_skill_detail(session, slug, increment_view=True)


@router.get(
    "/skills/public/skills/{slug}/file",
    response_model=PublicSkillFileContentResponse,
    summary="Leitura pública de arquivo auxiliar de uma skill pública",
)
async def get_public_skill_file_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    path: str = Query(..., min_length=1),
) -> PublicSkillFileContentResponse:
    return await get_public_skill_file(session, slug, path)


@router.get(
    "/skills/public/skills/{slug}/download",
    summary="Download público do pacote .zip da skill",
)
async def download_public_skill_zip_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    fname, zip_bytes = await download_public_skill_zip(session, slug)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get(
    "/skills/public/articles",
    response_model=PublicBlogListResponse,
    summary="Vitrine pública: listar artigos e documentação publicados no blog de skills",
)
async def get_public_articles_endpoint(
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    featured: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PublicBlogListResponse:
    return await get_public_articles_listing(
        session,
        query=q,
        tag=tag,
        featured_only=featured,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/skills/public/articles/{slug}",
    response_model=PublicBlogArticleDetailResponse,
    summary="Vitrine pública: leitura completa de um artigo publicado no blog",
)
async def get_public_article_detail_endpoint(
    slug: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> PublicBlogArticleDetailResponse:
    return await get_public_article_detail(session, slug, increment_view=True)


# =========================================================================
# 3. MCPs Virtuais Streamable HTTP (`/mcp`, `/mcp/{slug}`, `/api/v1/mcp/skills/...`)
# =========================================================================


async def _dispatch_virtual_mcp_post(
    request: Request,
    payload: Any,
    session: AsyncSession,
    user: User | None,
    catalog_slug: str | None,
) -> Response:
    base_url = str(request.base_url).rstrip("/")
    body, code = await handle_virtual_mcp_rpc(
        session,
        catalog_slug=catalog_slug,
        user=user,
        payload=payload,
        base_url=base_url,
    )
    if code == 202:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    import json

    return Response(
        content=json.dumps(body, ensure_ascii=False),
        status_code=status.HTTP_200_OK,
        media_type="application/json",
    )


@router.post("/mcp/skills", summary="Endpoint MCP Virtual padrão sob /api/v1")
async def v1_virtual_mcp_default_post(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User | None, Depends(get_optional_current_user)],
    payload: Any = Body(...),
) -> Response:
    return await _dispatch_virtual_mcp_post(request, payload, session, user, None)


@router.post("/mcp/skills/{catalog_slug}", summary="Endpoint MCP Virtual por catálogo sob /api/v1")
async def v1_virtual_mcp_slug_post(
    catalog_slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User | None, Depends(get_optional_current_user)],
    payload: Any = Body(...),
) -> Response:
    return await _dispatch_virtual_mcp_post(request, payload, session, user, catalog_slug)


@router.get("/mcp/skills", include_in_schema=False)
@router.get("/mcp/skills/{catalog_slug}", include_in_schema=False)
async def v1_virtual_mcp_get_not_allowed() -> Response:
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED)


@router.delete("/mcp/skills", include_in_schema=False)
@router.delete("/mcp/skills/{catalog_slug}", include_in_schema=False)
async def v1_virtual_mcp_delete() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@public_mcp_router.post("/mcp", summary="Endpoint Streamable HTTP do catálogo MCP Virtual padrão")
async def root_virtual_mcp_default_post(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User | None, Depends(get_optional_current_user)],
    payload: Any = Body(...),
) -> Response:
    return await _dispatch_virtual_mcp_post(request, payload, session, user, None)


@public_mcp_router.post("/mcp/{catalog_slug}", summary="Endpoint Streamable HTTP de um catálogo MCP Virtual")
async def root_virtual_mcp_slug_post(
    catalog_slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User | None, Depends(get_optional_current_user)],
    payload: Any = Body(...),
) -> Response:
    return await _dispatch_virtual_mcp_post(request, payload, session, user, catalog_slug)


@public_mcp_router.get("/mcp", include_in_schema=False)
@public_mcp_router.get("/mcp/{catalog_slug}", include_in_schema=False)
async def root_virtual_mcp_get_not_allowed() -> Response:
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED)


@public_mcp_router.delete("/mcp", include_in_schema=False)
@public_mcp_router.delete("/mcp/{catalog_slug}", include_in_schema=False)
async def root_virtual_mcp_delete() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)
