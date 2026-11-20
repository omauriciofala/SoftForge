"""Serviço principal da fatia Skills Hub: CRUD, busca híbrida, pacotes .zip e MCPs virtuais."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import mimetypes
import re
import uuid
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.errors import AppException, ForbiddenException, NotFoundException, UnauthorizedException
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.audit.service import log_audit_event
from src.slices.auth.models import User
from src.slices.skills.models import (
    AgentSkill,
    AgentSkillFile,
    SkillArticle,
    SkillCatalog,
    SkillCatalogItem,
)
from src.slices.skills.schemas import (
    AgentSkillCreate,
    AgentSkillDetailResponse,
    AgentSkillSummaryResponse,
    AgentSkillUpdate,
    PublicBlogArticleDetailResponse,
    PublicBlogArticleItem,
    PublicBlogListResponse,
    PublicCatalogItem,
    PublicCatalogListResponse,
    PublicSkillDetailResponse,
    PublicSkillFileContentResponse,
    PublicSkillItem,
    SkillArticleCreate,
    SkillArticleDetailResponse,
    SkillArticleSummaryResponse,
    SkillArticleUpdate,
    SkillCatalogCreate,
    SkillCatalogResponse,
    SkillCatalogSummary,
    SkillCatalogUpdate,
    SkillFileResponse,
    SkillFileUpsertRequest,
    SkillImportResultResponse,
    SkillsBootstrapResponse,
)
from src.slices.skills.search_utils import (
    calculate_cosine_similarity,
    compute_skill_digest,
    ensure_skill_frontmatter,
    generate_skill_embedding,
    normalize_relative_skill_path,
    parse_skill_frontmatter,
    slugify_kebab,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole, WorkspaceSliceConfig

MAX_ZIP_COMPRESSED_BYTES = 5 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_BYTES = 10 * 1024 * 1024
MAX_ZIP_FILES_COUNT = 50

_TEXT_EXTENSIONS = frozenset(
    {
        ".md",
        ".markdown",
        ".txt",
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".sh",
        ".bash",
        ".zsh",
        ".sql",
        ".css",
        ".scss",
        ".html",
        ".xml",
        ".svg",
        ".csv",
        ".env",
        ".ini",
        ".cfg",
    }
)


def _is_text_file(path: str, mime_type: str, raw_bytes: bytes) -> bool:
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if ext in _TEXT_EXTENSIONS or mime_type.startswith("text/") or mime_type in (
        "application/json",
        "application/xml",
        "application/javascript",
        "application/x-sh",
    ):
        try:
            raw_bytes.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    if b"\x00" in raw_bytes:
        return False
    try:
        raw_bytes.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _guess_mime(path: str, explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()[:120]
    if path.lower().endswith(".md"):
        return "text/markdown"
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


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


def _serialize_file(file_obj: AgentSkillFile) -> SkillFileResponse:
    return SkillFileResponse(
        id=file_obj.id,
        skill_id=file_obj.skill_id,
        path=file_obj.path,
        mime_type=file_obj.mime_type,
        size_bytes=file_obj.size_bytes,
        sha256=file_obj.sha256,
        content_text=file_obj.content_text,
        is_binary=file_obj.content_text is None and bool(file_obj.content_b64),
        created_at=file_obj.created_at,
        updated_at=file_obj.updated_at,
    )


def _catalog_summary(cat: SkillCatalog) -> SkillCatalogSummary:
    return SkillCatalogSummary(
        id=cat.id,
        slug=cat.slug,
        name=cat.name,
        is_public=cat.is_public,
        is_default=cat.is_default,
        is_active=cat.is_active,
    )


def _serialize_skill_summary(skill: AgentSkill) -> AgentSkillSummaryResponse:
    catalogs = [
        _catalog_summary(link.catalog)
        for link in (skill.catalog_links or [])
        if link.catalog is not None
    ]
    catalogs.sort(key=lambda c: c.name.lower())
    return AgentSkillSummaryResponse(
        id=skill.id,
        workspace_id=skill.workspace_id,
        slug=skill.slug,
        name=skill.name,
        description=skill.description,
        tags=list(skill.tags or []),
        version=skill.version,
        content_sha256=skill.content_sha256,
        is_public=skill.is_public,
        is_active=skill.is_active,
        view_count=skill.view_count,
        download_count=skill.download_count,
        files_count=len(skill.files or []),
        catalogs=catalogs,
        created_at=skill.created_at,
        updated_at=skill.updated_at,
    )


def _serialize_skill_detail(skill: AgentSkill) -> AgentSkillDetailResponse:
    summary = _serialize_skill_summary(skill)
    files = sorted(skill.files or [], key=lambda f: f.path.lower())
    return AgentSkillDetailResponse(
        **summary.model_dump(),
        skill_md=skill.skill_md,
        files=[_serialize_file(f) for f in files],
    )


def _serialize_catalog(cat: SkillCatalog) -> SkillCatalogResponse:
    s_ids = [item.skill_id for item in (cat.catalog_items or [])]
    return SkillCatalogResponse(
        id=cat.id,
        workspace_id=cat.workspace_id,
        slug=cat.slug,
        name=cat.name,
        description=cat.description,
        instructions=cat.instructions,
        is_public=cat.is_public,
        is_default=cat.is_default,
        is_active=cat.is_active,
        skills_count=len(s_ids),
        skill_ids=s_ids,
        mcp_path=f"/mcp/{cat.slug}",
        created_at=cat.created_at,
        updated_at=cat.updated_at,
    )


def _skill_load_options() -> list[Any]:
    return [
        selectinload(AgentSkill.files),
        selectinload(AgentSkill.catalog_links).selectinload(SkillCatalogItem.catalog),
    ]


async def _recompute_skill_index(session: AsyncSession, skill: AgentSkill) -> None:
    """Recalcula SHA-256 e vetor de embedding com base no conteúdo atual da skill."""
    file_rows = (
        await session.execute(
            select(AgentSkillFile.path, AgentSkillFile.sha256).where(
                AgentSkillFile.skill_id == skill.id
            )
        )
    ).all()
    skill.content_sha256 = compute_skill_digest(
        skill.skill_md,
        [(r[0], r[1]) for r in file_rows],
    )
    tags_text = " ".join(skill.tags or [])
    index_text = f"{skill.slug} {skill.name} {skill.description} {tags_text}\n{skill.skill_md}"
    skill.embedding = generate_skill_embedding(index_text)
    session.add(skill)


# =========================================================================
# CRUD — Catálogos Virtuais (`skill_catalogs`)
# =========================================================================


async def list_catalogs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[SkillCatalog]:
    stmt = (
        select(SkillCatalog)
        .options(selectinload(SkillCatalog.catalog_items))
        .where(SkillCatalog.workspace_id == workspace_id)
        .order_by(SkillCatalog.is_default.desc(), SkillCatalog.name.asc())
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_catalog_by_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    catalog_id: uuid.UUID,
) -> SkillCatalog:
    stmt = (
        select(SkillCatalog)
        .options(selectinload(SkillCatalog.catalog_items))
        .where(SkillCatalog.workspace_id == workspace_id, SkillCatalog.id == catalog_id)
        .execution_options(populate_existing=True)
    )
    cat = (await session.execute(stmt)).scalar_one_or_none()
    if not cat:
        raise NotFoundException(message="Catálogo MCP não encontrado.")
    return cat


async def _sync_catalog_skills(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    catalog_id: uuid.UUID,
    skill_ids: list[uuid.UUID],
) -> None:
    existing_links = (
        await session.execute(
            select(SkillCatalogItem).where(SkillCatalogItem.catalog_id == catalog_id)
        )
    ).scalars().all()
    desired = set(skill_ids)
    if desired:
        valid_ids = set(
            (
                await session.execute(
                    select(AgentSkill.id).where(
                        AgentSkill.workspace_id == workspace_id,
                        AgentSkill.id.in_(desired),
                    )
                )
            )
            .scalars()
            .all()
        )
        desired = valid_ids

    existing_by_sid = {lk.skill_id: lk for lk in existing_links}
    for sid, lk in existing_by_sid.items():
        if sid not in desired:
            await session.delete(lk)
    for sid in desired:
        if sid not in existing_by_sid:
            session.add(
                SkillCatalogItem(
                    catalog_id=catalog_id,
                    skill_id=sid,
                    as_resource=True,
                    as_prompt=True,
                )
            )


async def create_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: SkillCatalogCreate,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> SkillCatalog:
    clean_slug = slugify_kebab(req.slug or req.name, fallback="catalog")
    dup = (
        await session.execute(select(SkillCatalog.id).where(SkillCatalog.slug == clean_slug))
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"O slug de catálogo '{clean_slug}' já está em uso.",
            status_code=400,
            code="CATALOG_SLUG_EXISTS",
        )

    if req.is_default:
        others = (
            await session.execute(
                select(SkillCatalog).where(
                    SkillCatalog.workspace_id == workspace_id,
                    SkillCatalog.is_default.is_(True),
                )
            )
        ).scalars().all()
        for other in others:
            other.is_default = False
            session.add(other)

    cat = SkillCatalog(
        workspace_id=workspace_id,
        slug=clean_slug,
        name=req.name.strip(),
        description=(req.description or "").strip(),
        instructions=(req.instructions or "").strip(),
        is_public=req.is_public,
        is_default=req.is_default,
        is_active=req.is_active,
        created_by_id=user_id,
    )
    session.add(cat)
    await session.flush()

    if req.skill_ids:
        await _sync_catalog_skills(session, workspace_id, cat.id, req.skill_ids)

    await session.commit()
    await log_audit_event(
        action="skills.catalog.created",
        resource_type="skill_catalog",
        resource_id=str(cat.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_catalog_by_id(session, workspace_id, cat.id)


async def update_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    catalog_id: uuid.UUID,
    req: SkillCatalogUpdate,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> SkillCatalog:
    cat = await get_catalog_by_id(session, workspace_id, catalog_id)

    if req.slug is not None:
        clean_slug = slugify_kebab(req.slug, fallback=cat.slug)
        if clean_slug != cat.slug:
            dup = (
                await session.execute(
                    select(SkillCatalog.id).where(
                        SkillCatalog.slug == clean_slug,
                        SkillCatalog.id != cat.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"O slug de catálogo '{clean_slug}' já está em uso.",
                    status_code=400,
                    code="CATALOG_SLUG_EXISTS",
                )
            cat.slug = clean_slug

    if req.name is not None:
        cat.name = req.name.strip()
    if req.description is not None:
        cat.description = req.description.strip()
    if req.instructions is not None:
        cat.instructions = req.instructions.strip()
    if req.is_public is not None:
        cat.is_public = req.is_public
    if req.is_active is not None:
        cat.is_active = req.is_active
    if req.is_default is not None:
        if req.is_default:
            others = (
                await session.execute(
                    select(SkillCatalog).where(
                        SkillCatalog.workspace_id == workspace_id,
                        SkillCatalog.id != cat.id,
                        SkillCatalog.is_default.is_(True),
                    )
                )
            ).scalars().all()
            for other in others:
                other.is_default = False
                session.add(other)
        cat.is_default = req.is_default

    session.add(cat)
    if req.skill_ids is not None:
        await _sync_catalog_skills(session, workspace_id, cat.id, req.skill_ids)

    await session.commit()
    await log_audit_event(
        action="skills.catalog.updated",
        resource_type="skill_catalog",
        resource_id=str(cat.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_catalog_by_id(session, workspace_id, cat.id)


async def delete_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    catalog_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    cat = await get_catalog_by_id(session, workspace_id, catalog_id)
    await session.delete(cat)
    await session.commit()
    await log_audit_event(
        action="skills.catalog.deleted",
        resource_type="skill_catalog",
        resource_id=str(catalog_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


# =========================================================================
# CRUD — Skills & Arquivos Auxiliares (`agent_skills`, `agent_skill_files`)
# =========================================================================


async def list_workspace_skills(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[AgentSkill]:
    stmt = (
        select(AgentSkill)
        .options(*_skill_load_options())
        .where(AgentSkill.workspace_id == workspace_id)
        .order_by(AgentSkill.updated_at.desc(), AgentSkill.name.asc())
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_skill_by_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
) -> AgentSkill:
    stmt = (
        select(AgentSkill)
        .options(*_skill_load_options())
        .where(AgentSkill.workspace_id == workspace_id, AgentSkill.id == skill_id)
        .execution_options(populate_existing=True)
    )
    skill = (await session.execute(stmt)).scalar_one_or_none()
    if not skill:
        raise NotFoundException(message="Skill não encontrada.")
    return skill


async def get_skill_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slug: str,
) -> AgentSkill | None:
    clean = slugify_kebab(slug)
    stmt = (
        select(AgentSkill)
        .options(*_skill_load_options())
        .where(AgentSkill.workspace_id == workspace_id, AgentSkill.slug == clean)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _sync_skill_catalog_links(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    catalog_ids: list[uuid.UUID],
) -> None:
    existing = (
        await session.execute(
            select(SkillCatalogItem).where(SkillCatalogItem.skill_id == skill_id)
        )
    ).scalars().all()
    desired = set(catalog_ids)
    if desired:
        valid_ids = set(
            (
                await session.execute(
                    select(SkillCatalog.id).where(
                        SkillCatalog.workspace_id == workspace_id,
                        SkillCatalog.id.in_(desired),
                    )
                )
            )
            .scalars()
            .all()
        )
        desired = valid_ids

    by_cid = {lk.catalog_id: lk for lk in existing}
    for cid, lk in by_cid.items():
        if cid not in desired:
            await session.delete(lk)
    for cid in desired:
        if cid not in by_cid:
            session.add(
                SkillCatalogItem(
                    catalog_id=cid,
                    skill_id=skill_id,
                    as_resource=True,
                    as_prompt=True,
                )
            )


async def create_skill(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: AgentSkillCreate,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> AgentSkill:
    fm = parse_skill_frontmatter(req.skill_md)
    clean_slug = slugify_kebab(req.slug or str(fm.get("name") or req.name), fallback="skill")
    dup = await get_skill_by_slug(session, workspace_id, clean_slug)
    if dup is not None:
        raise AppException(
            message=f"Já existe uma skill com o slug '{clean_slug}' neste Workspace.",
            status_code=400,
            code="SKILL_SLUG_EXISTS",
        )

    eff_name = req.name.strip() or str(fm.get("name") or clean_slug)
    eff_desc = (req.description or "").strip() or str(fm.get("description") or eff_name)
    eff_tags = _normalize_tags(req.tags or fm.get("tags") or [])
    eff_version = (req.version or str(fm.get("version") or "1.0.0")).strip()[:40]
    normalized_md = ensure_skill_frontmatter(
        slug=clean_slug,
        name=eff_name,
        description=eff_desc,
        skill_md=req.skill_md,
        tags=eff_tags,
        version=eff_version,
    )

    skill = AgentSkill(
        workspace_id=workspace_id,
        slug=clean_slug,
        name=eff_name,
        description=eff_desc,
        skill_md=normalized_md,
        tags=eff_tags,
        version=eff_version,
        content_sha256="pending",
        is_public=req.is_public,
        is_active=req.is_active,
        created_by_id=user_id,
    )
    session.add(skill)
    await session.flush()

    await _recompute_skill_index(session, skill)
    if req.catalog_ids:
        await _sync_skill_catalog_links(session, workspace_id, skill.id, req.catalog_ids)

    await session.commit()
    await log_audit_event(
        action="skills.skill.created",
        resource_type="agent_skill",
        resource_id=str(skill.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_skill_by_id(session, workspace_id, skill.id)


async def update_skill(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    req: AgentSkillUpdate,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> AgentSkill:
    skill = await get_skill_by_id(session, workspace_id, skill_id)

    if req.slug is not None:
        clean_slug = slugify_kebab(req.slug, fallback=skill.slug)
        if clean_slug != skill.slug:
            dup = await get_skill_by_slug(session, workspace_id, clean_slug)
            if dup is not None and dup.id != skill.id:
                raise AppException(
                    message=f"Já existe uma skill com o slug '{clean_slug}'.",
                    status_code=400,
                    code="SKILL_SLUG_EXISTS",
                )
            skill.slug = clean_slug

    if req.name is not None:
        skill.name = req.name.strip()
    if req.description is not None:
        skill.description = req.description.strip()
    if req.tags is not None:
        skill.tags = _normalize_tags(req.tags)
    if req.version is not None:
        skill.version = req.version.strip()[:40] or skill.version
    if req.is_public is not None:
        skill.is_public = req.is_public
    if req.is_active is not None:
        skill.is_active = req.is_active
    if req.skill_md is not None:
        skill.skill_md = ensure_skill_frontmatter(
            slug=skill.slug,
            name=skill.name,
            description=skill.description,
            skill_md=req.skill_md,
            tags=skill.tags,
            version=skill.version,
        )

    await _recompute_skill_index(session, skill)
    if req.catalog_ids is not None:
        await _sync_skill_catalog_links(session, workspace_id, skill.id, req.catalog_ids)

    await session.commit()
    await log_audit_event(
        action="skills.skill.updated",
        resource_type="agent_skill",
        resource_id=str(skill.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_skill_by_id(session, workspace_id, skill.id)


async def upsert_skill_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    slug: str,
    name: str | None = None,
    description: str | None = None,
    skill_md: str,
    tags: list[str] | None = None,
    version: str | None = None,
    is_public: bool | None = None,
    is_active: bool | None = None,
    catalog_ids_to_attach: list[uuid.UUID] | None = None,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> tuple[AgentSkill, str]:
    clean_slug = slugify_kebab(slug)
    fm = parse_skill_frontmatter(skill_md)
    existing = await get_skill_by_slug(session, workspace_id, clean_slug)

    if existing is None:
        eff_name = (name or str(fm.get("name") or clean_slug)).strip()
        eff_desc = (description or str(fm.get("description") or eff_name)).strip()
        eff_tags = _normalize_tags(tags if tags is not None else fm.get("tags") or [])
        eff_ver = (version or str(fm.get("version") or "1.0.0")).strip()[:40]
        created = await create_skill(
            session,
            workspace_id,
            AgentSkillCreate(
                slug=clean_slug,
                name=eff_name,
                description=eff_desc,
                skill_md=skill_md,
                tags=eff_tags,
                version=eff_ver,
                is_public=bool(is_public) if is_public is not None else False,
                is_active=True if is_active is None else is_active,
                catalog_ids=catalog_ids_to_attach or [],
            ),
            user_id=user_id,
            user_email=user_email,
        )
        return created, "created"

    merged_catalog_ids = [lk.catalog_id for lk in (existing.catalog_links or [])]
    if catalog_ids_to_attach:
        for cid in catalog_ids_to_attach:
            if cid not in merged_catalog_ids:
                merged_catalog_ids.append(cid)

    updated = await update_skill(
        session,
        workspace_id,
        existing.id,
        AgentSkillUpdate(
            name=name.strip() if name else None,
            description=description.strip() if description is not None else None,
            skill_md=skill_md,
            tags=_normalize_tags(tags) if tags is not None else None,
            version=version.strip()[:40] if version else None,
            is_public=is_public,
            is_active=is_active,
            catalog_ids=merged_catalog_ids if catalog_ids_to_attach else None,
        ),
        user_id=user_id,
        user_email=user_email,
    )
    return updated, "updated"


async def delete_skill(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    skill = await get_skill_by_id(session, workspace_id, skill_id)
    await session.delete(skill)
    await session.commit()
    await log_audit_event(
        action="skills.skill.deleted",
        resource_type="agent_skill",
        resource_id=str(skill_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


async def upsert_skill_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    req: SkillFileUpsertRequest,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> AgentSkillFile:
    skill = await get_skill_by_id(session, workspace_id, skill_id)
    try:
        rel_path = normalize_relative_skill_path(req.path)
    except ValueError as err:
        raise AppException(message=str(err), status_code=400, code="INVALID_SKILL_FILE_PATH") from err

    if req.content_text is None and req.content_b64 is None:
        raise AppException(
            message="Informe content_text ou content_b64 para o arquivo da skill.",
            status_code=400,
            code="EMPTY_SKILL_FILE",
        )

    if req.content_b64 is not None:
        try:
            raw_bytes = base64.b64decode(req.content_b64.strip(), validate=True)
        except Exception as err:
            raise AppException(
                message="Conteúdo base64 inválido para arquivo da skill.",
                status_code=400,
                code="INVALID_BASE64",
            ) from err
    else:
        raw_bytes = (req.content_text or "").encode("utf-8")

    if len(raw_bytes) > 2 * 1024 * 1024:
        raise AppException(
            message="Arquivo auxiliar excede o limite de 2 MB.",
            status_code=400,
            code="SKILL_FILE_TOO_LARGE",
        )

    mime = _guess_mime(rel_path, req.mime_type)
    is_txt = req.content_text is not None or _is_text_file(rel_path, mime, raw_bytes)
    text_val = raw_bytes.decode("utf-8") if is_txt else None
    b64_val = None if is_txt else base64.b64encode(raw_bytes).decode("ascii")
    sha = hashlib.sha256(raw_bytes).hexdigest()

    existing = (
        await session.execute(
            select(AgentSkillFile).where(
                AgentSkillFile.skill_id == skill.id,
                AgentSkillFile.path == rel_path,
            )
        )
    ).scalar_one_or_none()

    if existing is None:
        file_obj = AgentSkillFile(
            skill_id=skill.id,
            path=rel_path,
            mime_type=mime,
            size_bytes=len(raw_bytes),
            sha256=sha,
            content_text=text_val,
            content_b64=b64_val,
        )
        session.add(file_obj)
    else:
        existing.mime_type = mime
        existing.size_bytes = len(raw_bytes)
        existing.sha256 = sha
        existing.content_text = text_val
        existing.content_b64 = b64_val
        file_obj = existing
        session.add(file_obj)

    await session.flush()
    session.expire(skill, ["files"])
    await _recompute_skill_index(session, skill)
    await session.commit()
    await session.refresh(file_obj)

    await log_audit_event(
        action="skills.file.upserted",
        resource_type="agent_skill_file",
        resource_id=str(file_obj.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return file_obj


async def delete_skill_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    skill_id: uuid.UUID,
    file_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    skill = await get_skill_by_id(session, workspace_id, skill_id)
    file_obj = (
        await session.execute(
            select(AgentSkillFile).where(
                AgentSkillFile.skill_id == skill.id,
                AgentSkillFile.id == file_id,
            )
        )
    ).scalar_one_or_none()
    if not file_obj:
        raise NotFoundException(message="Arquivo da skill não encontrado.")

    await session.delete(file_obj)
    await session.flush()
    session.expire(skill, ["files"])
    await _recompute_skill_index(session, skill)
    await session.commit()
    await log_audit_event(
        action="skills.file.deleted",
        resource_type="agent_skill_file",
        resource_id=str(file_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


def _serialize_article_summary(article: SkillArticle) -> SkillArticleSummaryResponse:
    return SkillArticleSummaryResponse(
        id=article.id,
        workspace_id=article.workspace_id,
        slug=article.slug,
        title=article.title,
        summary=article.summary,
        tags=list(article.tags or []),
        is_published=article.is_published,
        is_featured=article.is_featured,
        view_count=article.view_count,
        published_at=article.published_at,
        created_at=article.created_at,
        updated_at=article.updated_at,
    )


def _serialize_article_detail(article: SkillArticle) -> SkillArticleDetailResponse:
    summary = _serialize_article_summary(article)
    return SkillArticleDetailResponse(
        **summary.model_dump(),
        content_md=article.content_md,
    )


def _serialize_public_article(article: SkillArticle) -> PublicBlogArticleItem:
    return PublicBlogArticleItem(
        id=article.id,
        slug=article.slug,
        title=article.title,
        summary=article.summary,
        tags=list(article.tags or []),
        is_featured=article.is_featured,
        view_count=article.view_count,
        published_at=article.published_at,
        updated_at=article.updated_at,
    )


async def list_workspace_articles(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[SkillArticle]:
    stmt = (
        select(SkillArticle)
        .where(SkillArticle.workspace_id == workspace_id)
        .order_by(
            SkillArticle.is_featured.desc(),
            func.coalesce(SkillArticle.published_at, SkillArticle.updated_at).desc(),
            SkillArticle.title.asc(),
        )
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_article_by_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    article_id: uuid.UUID,
) -> SkillArticle:
    stmt = (
        select(SkillArticle)
        .where(SkillArticle.workspace_id == workspace_id, SkillArticle.id == article_id)
        .execution_options(populate_existing=True)
    )
    article = (await session.execute(stmt)).scalar_one_or_none()
    if not article:
        raise NotFoundException(message="Artigo do blog não encontrado.")
    return article


async def get_article_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slug: str,
) -> SkillArticle | None:
    clean = slugify_kebab(slug, fallback="artigo")
    stmt = (
        select(SkillArticle)
        .where(SkillArticle.workspace_id == workspace_id, SkillArticle.slug == clean)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_article(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: SkillArticleCreate,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> SkillArticle:
    clean_slug = slugify_kebab(req.slug or req.title, fallback="artigo")
    dup = await get_article_by_slug(session, workspace_id, clean_slug)
    if dup is not None:
        raise AppException(
            message=f"Já existe um artigo com o slug '{clean_slug}' neste Workspace.",
            status_code=400,
            code="ARTICLE_SLUG_EXISTS",
        )

    now = datetime.now(UTC)
    article = SkillArticle(
        workspace_id=workspace_id,
        slug=clean_slug,
        title=req.title.strip(),
        summary=(req.summary or "").strip(),
        content_md=req.content_md,
        tags=_normalize_tags(req.tags),
        is_published=req.is_published,
        is_featured=req.is_featured,
        published_at=now if req.is_published else None,
        created_by_id=user_id,
    )
    session.add(article)
    await session.commit()
    await log_audit_event(
        action="skills.article.created",
        resource_type="skill_article",
        resource_id=str(article.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_article_by_id(session, workspace_id, article.id)


async def update_article(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    article_id: uuid.UUID,
    req: SkillArticleUpdate,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> SkillArticle:
    article = await get_article_by_id(session, workspace_id, article_id)

    if req.slug is not None:
        clean_slug = slugify_kebab(req.slug, fallback=article.slug)
        if clean_slug != article.slug:
            dup = await get_article_by_slug(session, workspace_id, clean_slug)
            if dup is not None and dup.id != article.id:
                raise AppException(
                    message=f"Já existe um artigo com o slug '{clean_slug}'.",
                    status_code=400,
                    code="ARTICLE_SLUG_EXISTS",
                )
            article.slug = clean_slug

    if req.title is not None:
        article.title = req.title.strip()
    if req.summary is not None:
        article.summary = req.summary.strip()
    if req.content_md is not None:
        article.content_md = req.content_md
    if req.tags is not None:
        article.tags = _normalize_tags(req.tags)
    if req.is_published is not None:
        article.is_published = req.is_published
        if req.is_published and article.published_at is None:
            article.published_at = datetime.now(UTC)
    if req.is_featured is not None:
        article.is_featured = req.is_featured

    session.add(article)
    await session.commit()
    await log_audit_event(
        action="skills.article.updated",
        resource_type="skill_article",
        resource_id=str(article.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )
    return await get_article_by_id(session, workspace_id, article.id)


async def upsert_article_by_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    slug: str,
    title: str | None = None,
    summary: str | None = None,
    content_md: str,
    tags: list[str] | None = None,
    is_published: bool | None = None,
    is_featured: bool | None = None,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> tuple[SkillArticle, str]:
    clean_slug = slugify_kebab(slug, fallback="artigo")
    existing = await get_article_by_slug(session, workspace_id, clean_slug)
    if existing is None:
        eff_title = (title or clean_slug).strip()
        created = await create_article(
            session,
            workspace_id,
            SkillArticleCreate(
                slug=clean_slug,
                title=eff_title,
                summary=(summary or "").strip(),
                content_md=content_md,
                tags=tags or [],
                is_published=bool(is_published) if is_published is not None else False,
                is_featured=bool(is_featured) if is_featured is not None else False,
            ),
            user_id=user_id,
            user_email=user_email,
        )
        return created, "created"

    updated = await update_article(
        session,
        workspace_id,
        existing.id,
        SkillArticleUpdate(
            title=title.strip() if title else None,
            summary=summary.strip() if summary is not None else None,
            content_md=content_md,
            tags=_normalize_tags(tags) if tags is not None else None,
            is_published=is_published,
            is_featured=is_featured,
        ),
        user_id=user_id,
        user_email=user_email,
    )
    return updated, "updated"


async def delete_article(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    article_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> None:
    article = await get_article_by_id(session, workspace_id, article_id)
    await session.delete(article)
    await session.commit()
    await log_audit_event(
        action="skills.article.deleted",
        resource_type="skill_article",
        resource_id=str(article_id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
    )


async def get_skills_bootstrap(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> SkillsBootstrapResponse:
    skills = await list_workspace_skills(session, workspace_id)
    catalogs = await list_catalogs(session, workspace_id)
    articles = await list_workspace_articles(session, workspace_id)
    public_count = sum(1 for s in skills if s.is_public)
    downloads = sum(s.download_count for s in skills)
    published_articles_count = sum(1 for a in articles if a.is_published)
    return SkillsBootstrapResponse(
        workspace_id=workspace_id,
        total_skills=len(skills),
        public_skills=public_count,
        total_catalogs=len(catalogs),
        total_downloads=downloads,
        total_articles=len(articles),
        published_articles=published_articles_count,
        skills=[_serialize_skill_summary(s) for s in skills],
        catalogs=[_serialize_catalog(c) for c in catalogs],
        articles=[_serialize_article_summary(a) for a in articles],
    )


# =========================================================================
# Empacotamento .ZIP (Exportação & Importação Segura Anti-Zip-Slip)
# =========================================================================


def build_skill_zip_bytes(skill: AgentSkill) -> bytes:
    """Empacota uma skill em arquivo .zip padrão `<slug>/SKILL.md` + arquivos auxiliares."""
    buf = io.BytesIO()
    prefix = slugify_kebab(skill.slug, fallback="skill")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}/SKILL.md", (skill.skill_md or "").encode("utf-8"))
        for f_obj in sorted(skill.files or [], key=lambda f: f.path):
            if f_obj.content_text is not None:
                raw = f_obj.content_text.encode("utf-8")
            elif f_obj.content_b64:
                raw = base64.b64decode(f_obj.content_b64)
            else:
                raw = b""
            zf.writestr(f"{prefix}/{f_obj.path}", raw)
    return buf.getvalue()


async def import_skill_from_zip(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    zip_bytes: bytes,
    *,
    filename_hint: str = "skill.zip",
    catalog_id: uuid.UUID | None = None,
    is_public: bool | None = None,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
) -> SkillImportResultResponse:
    if not zip_bytes:
        raise AppException(message="Arquivo .zip vazio.", status_code=400, code="EMPTY_ZIP")
    if len(zip_bytes) > MAX_ZIP_COMPRESSED_BYTES:
        raise AppException(
            message="Pacote .zip excede o limite máximo de 5 MB.",
            status_code=400,
            code="ZIP_TOO_LARGE",
        )

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as err:
        raise AppException(message="Arquivo enviado não é um .zip válido.", status_code=400, code="BAD_ZIP") from err

    entries: list[tuple[str, bytes]] = []
    total_uncompressed = 0
    with zf:
        infos = [info for info in zf.infolist() if not info.is_dir()]
        if len(infos) > MAX_ZIP_FILES_COUNT:
            raise AppException(
                message=f"Pacote excede o máximo de {MAX_ZIP_FILES_COUNT} arquivos.",
                status_code=400,
                code="TOO_MANY_ZIP_FILES",
            )
        for info in infos:
            raw_name = info.filename.replace("\\", "/")
            while raw_name.startswith("./"):
                raw_name = raw_name[2:]
            if not raw_name or raw_name.startswith("/") or ".." in raw_name.split("/") or ":" in raw_name.split("/", 1)[0]:
                raise AppException(
                    message=f"Caminho inseguro detectado no pacote .zip: '{info.filename}'.",
                    status_code=400,
                    code="UNSAFE_ZIP_PATH",
                )
            if raw_name.startswith("__MACOSX/"):
                continue
            if info.file_size > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise AppException(
                    message="Um arquivo do pacote .zip excede o limite descomprimido de 10 MB.",
                    status_code=400,
                    code="ZIP_BOMB_DETECTED",
                )
            data = zf.read(info.filename)
            total_uncompressed += len(data)
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise AppException(
                    message="Conteúdo total descomprimido excede 10 MB.",
                    status_code=400,
                    code="ZIP_BOMB_DETECTED",
                )
            entries.append((raw_name, data))

    if not entries:
        raise AppException(message="O pacote .zip não contém arquivos.", status_code=400, code="EMPTY_ZIP")

    # Detecta se todos os arquivos residem sob uma única pasta raiz `<slug>/...`
    top_dirs = {path.split("/", 1)[0] for path, _ in entries if "/" in path}
    has_root_file = any("/" not in path for path, _ in entries)
    strip_prefix = ""
    top_folder_hint = ""
    if not has_root_file and len(top_dirs) == 1:
        top_folder_hint = next(iter(top_dirs))
        strip_prefix = f"{top_folder_hint}/"

    rel_entries: list[tuple[str, bytes]] = []
    skill_md_raw: str | None = None
    for path, data in entries:
        rel = path[len(strip_prefix) :] if strip_prefix and path.startswith(strip_prefix) else path
        if rel.lower() == "skill.md":
            if skill_md_raw is not None:
                raise AppException(
                    message="Múltiplos SKILL.md encontrados no mesmo pacote .zip.",
                    status_code=400,
                    code="MULTIPLE_SKILL_MD",
                )
            try:
                skill_md_raw = data.decode("utf-8")
            except UnicodeDecodeError as err:
                raise AppException(
                    message="SKILL.md precisa estar codificado em UTF-8.",
                    status_code=400,
                    code="INVALID_SKILL_MD_ENCODING",
                ) from err
        else:
            try:
                clean_rel = normalize_relative_skill_path(rel)
            except ValueError as err:
                raise AppException(message=str(err), status_code=400, code="INVALID_SKILL_FILE_PATH") from err
            rel_entries.append((clean_rel, data))

    if skill_md_raw is None:
        raise AppException(
            message="Pacote .zip inválido: arquivo SKILL.md obrigatório não encontrado.",
            status_code=400,
            code="MISSING_SKILL_MD",
        )

    fm = parse_skill_frontmatter(skill_md_raw)
    zip_stem = filename_hint.rsplit(".", 1)[0] if "." in filename_hint else filename_hint
    slug_candidate = str(fm.get("name") or top_folder_hint or zip_stem or "skill")
    clean_slug = slugify_kebab(slug_candidate, fallback="skill")
    eff_name = str(fm.get("title") or fm.get("name") or top_folder_hint or clean_slug).strip()
    eff_desc = str(fm.get("description") or eff_name).strip()
    eff_tags = _normalize_tags(fm.get("tags") or [])
    eff_ver = str(fm.get("version") or "1.0.0").strip()[:40]

    attach_cats = [catalog_id] if catalog_id else None
    skill, action = await upsert_skill_by_slug(
        session,
        workspace_id,
        slug=clean_slug,
        name=eff_name,
        description=eff_desc,
        skill_md=skill_md_raw,
        tags=eff_tags,
        version=eff_ver,
        is_public=is_public,
        catalog_ids_to_attach=attach_cats,
        user_id=user_id,
        user_email=user_email,
    )

    # Sincroniza os arquivos auxiliares do pacote (remove os que não vieram no zip atualizado)
    existing_files = (
        await session.execute(select(AgentSkillFile).where(AgentSkillFile.skill_id == skill.id))
    ).scalars().all()
    for ef in existing_files:
        await session.delete(ef)
    await session.flush()

    for rel_path, raw_bytes in rel_entries:
        mime = _guess_mime(rel_path)
        is_txt = _is_text_file(rel_path, mime, raw_bytes)
        session.add(
            AgentSkillFile(
                skill_id=skill.id,
                path=rel_path,
                mime_type=mime,
                size_bytes=len(raw_bytes),
                sha256=hashlib.sha256(raw_bytes).hexdigest(),
                content_text=raw_bytes.decode("utf-8") if is_txt else None,
                content_b64=None if is_txt else base64.b64encode(raw_bytes).decode("ascii"),
            )
        )

    await session.flush()
    session.expire(skill, ["files"])
    await _recompute_skill_index(session, skill)
    await session.commit()
    detail = _serialize_skill_detail(await get_skill_by_id(session, workspace_id, skill.id))
    return SkillImportResultResponse(
        skill=detail,
        imported_files_count=len(rel_entries),
        action=action,
    )


# =========================================================================
# Busca Híbrida (Full-Text + Semântica Vetorial pgvector por RRF)
# =========================================================================


def _parse_search_query(raw_query: str) -> tuple[list[str], list[str], list[str]]:
    """Extrai frases entre aspas, termos excluídos (-termo) e termos livres."""
    phrases = [p.strip().lower() for p in re.findall(r'"([^"]+)"', raw_query) if p.strip()]
    remainder = re.sub(r'"[^"]+"', " ", raw_query)
    excluded: list[str] = []
    positive: list[str] = []
    for tok in remainder.split():
        clean = tok.strip()
        if not clean:
            continue
        if clean.startswith("-") and len(clean) > 1:
            excluded.append(clean[1:].lower())
        else:
            positive.append(clean.lower())
    return phrases, excluded, positive


async def search_skills_hybrid(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID | None = None,
    catalog_id: uuid.UUID | None = None,
    public_only: bool = False,
    active_only: bool = True,
    query: str | None = None,
    tag: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[AgentSkill, float]], int, str]:
    """Busca híbrida combinando texto (tsvector/tokens) + similaridade semântica (pgvector) via RRF."""
    stmt = select(AgentSkill).options(*_skill_load_options())
    if workspace_id is not None:
        stmt = stmt.where(AgentSkill.workspace_id == workspace_id)
    if active_only:
        stmt = stmt.where(AgentSkill.is_active.is_(True))

    if catalog_id is not None:
        cat_skill_ids = select(SkillCatalogItem.skill_id).where(
            SkillCatalogItem.catalog_id == catalog_id
        )
        stmt = stmt.where(AgentSkill.id.in_(cat_skill_ids))

    if public_only:
        pub_cat_skill_ids = (
            select(SkillCatalogItem.skill_id)
            .join(SkillCatalog, SkillCatalogItem.catalog_id == SkillCatalog.id)
            .where(SkillCatalog.is_public.is_(True), SkillCatalog.is_active.is_(True))
        )
        stmt = stmt.where(
            or_(
                AgentSkill.is_public.is_(True),
                AgentSkill.id.in_(pub_cat_skill_ids),
            )
        )

    candidates = list((await session.execute(stmt)).scalars().all())
    if tag and tag.strip():
        clean_tag = tag.strip().lower()
        candidates = [
            s
            for s in candidates
            if any(str(t).lower() == clean_tag for t in (s.tags or []))
        ]

    clean_q = (query or "").strip()
    if not clean_q:
        candidates.sort(
            key=lambda s: (s.view_count + s.download_count, s.updated_at.timestamp() if s.updated_at else 0.0),
            reverse=True,
        )
        total = len(candidates)
        sliced = [(s, float(s.view_count + s.download_count)) for s in candidates[offset : offset + limit]]
        return sliced, total, "catalog"

    phrases, excluded, positive = _parse_search_query(clean_q)
    query_vec = generate_skill_embedding(clean_q)
    bind = session.bind or session.get_bind()
    is_postgres = bool(bind and bind.dialect.name == "postgresql")

    # Calcula rank lexical no PostgreSQL (to_tsvector) ou em Python no SQLite
    pg_lex_scores: dict[uuid.UUID, float] = {}
    pg_vec_scores: dict[uuid.UUID, float] = {}
    if is_postgres and candidates:
        cand_ids = [s.id for s in candidates]
        lex_text_expr = (
            AgentSkill.slug
            + text("' '")
            + AgentSkill.name
            + text("' '")
            + AgentSkill.description
            + text("' '")
            + AgentSkill.skill_md
        )
        try:
            ts_vec = func.to_tsvector("portuguese", lex_text_expr)
            ts_q = func.plainto_tsquery("portuguese", " ".join(positive + phrases) or clean_q)
            lex_rows = (
                await session.execute(
                    select(
                        AgentSkill.id,
                        func.ts_rank_cd(ts_vec, ts_q).label("lex_rank"),
                    ).where(AgentSkill.id.in_(cand_ids))
                )
            ).all()
            pg_lex_scores = {row[0]: float(row[1] or 0.0) for row in lex_rows}
        except Exception:
            pg_lex_scores = {}

        try:
            dist_col = AgentSkill.embedding.cosine_distance(query_vec).label("dist")
            vec_rows = (
                await session.execute(
                    select(AgentSkill.id, dist_col).where(
                        AgentSkill.id.in_(cand_ids),
                        AgentSkill.embedding.is_not(None),
                    )
                )
            ).all()
            for r_id, r_dist in vec_rows:
                dist = float(r_dist) if r_dist is not None else 1.0
                pg_vec_scores[r_id] = max(0.0, 1.0 - (dist / 2.0))
        except Exception:
            pg_vec_scores = {}

    lexical_hits: list[tuple[AgentSkill, float]] = []
    semantic_hits: list[tuple[AgentSkill, float]] = []

    for skill in candidates:
        haystack = " ".join(
            [
                skill.slug,
                skill.name,
                skill.description,
                " ".join(skill.tags or []),
                skill.skill_md,
            ]
        ).lower()

        # Exige presença de frases exatas entre aspas e bloqueia termos com hífen
        if phrases and not all(ph in haystack for ph in phrases):
            continue
        if excluded and any(ex in haystack for ex in excluded):
            continue

        # Pontuação lexical
        lex_score = pg_lex_scores.get(skill.id, 0.0)
        for tok in positive:
            if tok in skill.slug.lower() or tok in skill.name.lower():
                lex_score += 3.0
            elif tok in skill.description.lower() or any(tok in t.lower() for t in (skill.tags or [])):
                lex_score += 2.0
            elif tok in haystack:
                lex_score += 1.0
        for ph in phrases:
            if ph in haystack:
                lex_score += 4.0

        # Pontuação semântica vetorial
        if skill.id in pg_vec_scores:
            sim_score = pg_vec_scores[skill.id]
        elif skill.embedding is not None:
            sim_score = calculate_cosine_similarity(query_vec, list(skill.embedding))
        else:
            sim_score = 0.0

        if lex_score > 0:
            lexical_hits.append((skill, lex_score))
        if sim_score >= 0.54:
            semantic_hits.append((skill, sim_score))

    lexical_hits.sort(key=lambda pair: pair[1], reverse=True)
    semantic_hits.sort(key=lambda pair: pair[1], reverse=True)

    rrf_k = 60.0
    fused: dict[uuid.UUID, tuple[AgentSkill, float]] = {}
    for rank_idx, (skill, _) in enumerate(lexical_hits, start=1):
        prev = fused.get(skill.id)
        score = (prev[1] if prev else 0.0) + (1.0 / (rrf_k + rank_idx))
        fused[skill.id] = (skill, score)
    for rank_idx, (skill, _) in enumerate(semantic_hits, start=1):
        prev = fused.get(skill.id)
        score = (prev[1] if prev else 0.0) + (1.0 / (rrf_k + rank_idx))
        fused[skill.id] = (skill, score)

    ranked = sorted(
        fused.values(),
        key=lambda pair: (pair[1], pair[0].view_count + pair[0].download_count),
        reverse=True,
    )
    total = len(ranked)
    return [(s, round(sc, 6)) for s, sc in ranked[offset : offset + limit]], total, "hybrid"


# =========================================================================
# Vitrine Pública (Sem Autenticação)
# =========================================================================


async def get_public_catalog_listing(
    session: AsyncSession,
    *,
    query: str | None = None,
    catalog_slug: str | None = None,
    tag: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PublicCatalogListResponse:
    pub_cats = list(
        (
            await session.execute(
                select(SkillCatalog)
                .options(selectinload(SkillCatalog.catalog_items))
                .where(SkillCatalog.is_public.is_(True), SkillCatalog.is_active.is_(True))
                .order_by(SkillCatalog.is_default.desc(), SkillCatalog.name.asc())
            )
        )
        .scalars()
        .all()
    )

    selected_catalog_id: uuid.UUID | None = None
    if catalog_slug and catalog_slug.strip():
        clean_cslug = slugify_kebab(catalog_slug)
        matched_cat = next((c for c in pub_cats if c.slug == clean_cslug), None)
        if not matched_cat:
            raise NotFoundException(message=f"Catálogo público '{clean_cslug}' não encontrado.")
        selected_catalog_id = matched_cat.id

    scored_items, total, mode = await search_skills_hybrid(
        session,
        catalog_id=selected_catalog_id,
        public_only=True,
        active_only=True,
        query=query,
        tag=tag,
        limit=limit,
        offset=offset,
    )

    # Coleta tags das skills visíveis na vitrine pública
    all_pub_skills, _, _ = await search_skills_hybrid(
        session,
        public_only=True,
        active_only=True,
        query=None,
        limit=500,
        offset=0,
    )
    tag_set: set[str] = set()
    active_pub_skill_ids = {s.id for s, _ in all_pub_skills}
    for s, _ in all_pub_skills:
        for t in s.tags or []:
            tag_set.add(t)

    catalog_items = [
        PublicCatalogItem(
            id=c.id,
            slug=c.slug,
            name=c.name,
            description=c.description,
            instructions=c.instructions,
            is_default=c.is_default,
            skills_count=sum(1 for it in (c.catalog_items or []) if it.skill_id in active_pub_skill_ids),
            mcp_path=f"/mcp/{c.slug}",
        )
        for c in pub_cats
    ]
    default_cat = next((c.slug for c in pub_cats if c.is_default), pub_cats[0].slug if pub_cats else None)

    public_items: list[PublicSkillItem] = []
    for skill, score in scored_items:
        pub_links = [
            _catalog_summary(lk.catalog)
            for lk in (skill.catalog_links or [])
            if lk.catalog is not None and lk.catalog.is_public and lk.catalog.is_active
        ]
        public_items.append(
            PublicSkillItem(
                id=skill.id,
                slug=skill.slug,
                name=skill.name,
                description=skill.description,
                tags=list(skill.tags or []),
                version=skill.version,
                content_sha256=skill.content_sha256,
                view_count=skill.view_count,
                download_count=skill.download_count,
                files_count=len(skill.files or []),
                catalogs=pub_links,
                updated_at=skill.updated_at,
                score=score,
            )
        )

    featured_resp = await get_public_articles_listing(session, limit=3, offset=0)

    return PublicCatalogListResponse(
        mode=mode,
        total=total,
        limit=limit,
        offset=offset,
        default_catalog_slug=default_cat,
        tags=sorted(tag_set, key=str.lower),
        catalogs=catalog_items,
        items=public_items,
        featured_articles=featured_resp.items,
    )


async def get_public_articles_listing(
    session: AsyncSession,
    *,
    query: str | None = None,
    tag: str | None = None,
    featured_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> PublicBlogListResponse:
    """Lista artigos publicados para a Vitrine Pública e destaque da Home."""
    disabled_ws_ids = select(WorkspaceSliceConfig.workspace_id).where(
        WorkspaceSliceConfig.slice_id == "skills",
        WorkspaceSliceConfig.is_enabled.is_(False),
    )
    stmt = (
        select(SkillArticle)
        .where(
            SkillArticle.is_published.is_(True),
            SkillArticle.workspace_id.not_in(disabled_ws_ids),
        )
        .order_by(
            SkillArticle.is_featured.desc(),
            func.coalesce(SkillArticle.published_at, SkillArticle.updated_at).desc(),
            SkillArticle.title.asc(),
        )
    )
    all_published = list((await session.execute(stmt)).scalars().all())

    tag_set: set[str] = set()
    for art in all_published:
        for t in art.tags or []:
            tag_set.add(t)

    filtered = all_published
    if featured_only:
        filtered = [a for a in filtered if a.is_featured]
    if tag and tag.strip():
        clean_tag = tag.strip().lower()
        filtered = [a for a in filtered if any(str(t).lower() == clean_tag for t in (a.tags or []))]
    clean_q = (query or "").strip().lower()
    if clean_q:
        tokens = [tok for tok in clean_q.split() if tok]
        filtered = [
            a
            for a in filtered
            if all(
                tok in f"{a.slug} {a.title} {a.summary} {' '.join(a.tags or [])} {a.content_md}".lower()
                for tok in tokens
            )
        ]

    total = len(filtered)
    sliced = filtered[offset : offset + limit]
    return PublicBlogListResponse(
        total=total,
        limit=limit,
        offset=offset,
        tags=sorted(tag_set, key=str.lower),
        items=[_serialize_public_article(a) for a in sliced],
    )


async def get_public_article_detail(
    session: AsyncSession,
    slug: str,
    increment_view: bool = True,
) -> PublicBlogArticleDetailResponse:
    """Lê um artigo publicado pelo slug na Vitrine Pública e incrementa leituras."""
    clean_slug = slugify_kebab(slug, fallback="artigo")
    disabled_ws_ids = select(WorkspaceSliceConfig.workspace_id).where(
        WorkspaceSliceConfig.slice_id == "skills",
        WorkspaceSliceConfig.is_enabled.is_(False),
    )
    stmt = (
        select(SkillArticle)
        .where(
            SkillArticle.slug == clean_slug,
            SkillArticle.is_published.is_(True),
            SkillArticle.workspace_id.not_in(disabled_ws_ids),
        )
        .order_by(SkillArticle.updated_at.desc())
        .limit(1)
    )
    article = (await session.execute(stmt)).scalars().first()
    if not article:
        raise NotFoundException(message=f"Artigo '{clean_slug}' não encontrado.")

    if increment_view:
        article.view_count += 1
        session.add(article)
        await session.commit()
        await session.refresh(article)

    pub_item = _serialize_public_article(article)
    return PublicBlogArticleDetailResponse(
        **pub_item.model_dump(),
        content_md=article.content_md,
    )


async def _resolve_public_skill(session: AsyncSession, slug: str) -> AgentSkill:
    clean_slug = slugify_kebab(slug)
    pub_cat_skill_ids = (
        select(SkillCatalogItem.skill_id)
        .join(SkillCatalog, SkillCatalogItem.catalog_id == SkillCatalog.id)
        .where(SkillCatalog.is_public.is_(True), SkillCatalog.is_active.is_(True))
    )
    stmt = (
        select(AgentSkill)
        .options(*_skill_load_options())
        .where(
            AgentSkill.slug == clean_slug,
            AgentSkill.is_active.is_(True),
            or_(AgentSkill.is_public.is_(True), AgentSkill.id.in_(pub_cat_skill_ids)),
        )
        .order_by(AgentSkill.updated_at.desc())
    )
    skill = (await session.execute(stmt)).scalars().first()
    if not skill:
        raise NotFoundException(message=f"Skill pública '{clean_slug}' não encontrada.")
    return skill


async def get_public_skill_detail(
    session: AsyncSession,
    slug: str,
    increment_view: bool = True,
) -> PublicSkillDetailResponse:
    skill = await _resolve_public_skill(session, slug)
    if increment_view:
        skill.view_count += 1
        session.add(skill)
        await session.commit()
        await session.refresh(skill)
    pub_links = [
        _catalog_summary(lk.catalog)
        for lk in (skill.catalog_links or [])
        if lk.catalog is not None and lk.catalog.is_public and lk.catalog.is_active
    ]
    files = sorted(skill.files or [], key=lambda f: f.path.lower())
    return PublicSkillDetailResponse(
        id=skill.id,
        slug=skill.slug,
        name=skill.name,
        description=skill.description,
        tags=list(skill.tags or []),
        version=skill.version,
        content_sha256=skill.content_sha256,
        view_count=skill.view_count,
        download_count=skill.download_count,
        files_count=len(files),
        catalogs=pub_links,
        updated_at=skill.updated_at,
        skill_md=skill.skill_md,
        files=[_serialize_file(f) for f in files],
    )


async def get_public_skill_file(
    session: AsyncSession,
    slug: str,
    raw_path: str,
) -> PublicSkillFileContentResponse:
    skill = await _resolve_public_skill(session, slug)
    try:
        rel_path = normalize_relative_skill_path(raw_path)
    except ValueError as err:
        raise AppException(message=str(err), status_code=400, code="INVALID_SKILL_FILE_PATH") from err

    file_obj = next((f for f in (skill.files or []) if f.path == rel_path), None)
    if not file_obj:
        raise NotFoundException(message=f"Arquivo '{rel_path}' não encontrado na skill '{skill.slug}'.")

    return PublicSkillFileContentResponse(
        skill_slug=skill.slug,
        path=file_obj.path,
        mime_type=file_obj.mime_type,
        size_bytes=file_obj.size_bytes,
        sha256=file_obj.sha256,
        is_binary=file_obj.content_text is None and bool(file_obj.content_b64),
        content_text=file_obj.content_text,
        content_b64=file_obj.content_b64,
    )


async def download_public_skill_zip(session: AsyncSession, slug: str) -> tuple[str, bytes]:
    skill = await _resolve_public_skill(session, slug)
    skill.download_count += 1
    session.add(skill)
    await session.commit()
    return f"{skill.slug}.zip", build_skill_zip_bytes(skill)


# =========================================================================
# Servidor MCP Virtual Streamable HTTP (`/mcp` e `/mcp/{catalog_slug}`)
# =========================================================================


async def _resolve_virtual_catalog_and_permissions(
    session: AsyncSession,
    catalog_slug: str | None,
    user: User | None,
) -> tuple[SkillCatalog | None, bool]:
    """Resolve o catálogo MCP alvo e verifica permissão de leitura e escrita."""
    if catalog_slug:
        clean = slugify_kebab(catalog_slug)
        stmt = (
            select(SkillCatalog)
            .options(selectinload(SkillCatalog.catalog_items))
            .where(SkillCatalog.slug == clean, SkillCatalog.is_active.is_(True))
        )
        catalog = (await session.execute(stmt)).scalar_one_or_none()
        if not catalog:
            raise NotFoundException(message=f"Servidor MCP virtual '{clean}' não encontrado ou inativo.")
    else:
        stmt = (
            select(SkillCatalog)
            .options(selectinload(SkillCatalog.catalog_items))
            .where(SkillCatalog.is_public.is_(True), SkillCatalog.is_active.is_(True))
            .order_by(SkillCatalog.is_default.desc(), SkillCatalog.created_at.asc())
            .limit(1)
        )
        catalog = (await session.execute(stmt)).scalar_one_or_none()
        if not catalog:
            return None, False

    # Verifica se o slice `skills` está ativo no workspace do catálogo
    cfg = (
        await session.execute(
            select(WorkspaceSliceConfig).where(
                WorkspaceSliceConfig.workspace_id == catalog.workspace_id,
                WorkspaceSliceConfig.slice_id == "skills",
            )
        )
    ).scalar_one_or_none()
    if cfg and not cfg.is_enabled:
        raise ForbiddenException(message="O módulo 'skills' está desativado neste Workspace.")

    api_key = get_current_api_key()
    if not catalog.is_public:
        if user is None:
            raise UnauthorizedException(
                message="Autenticação necessária (X-API-Key ou Bearer) para acessar este catálogo MCP privado."
            )
        if api_key and api_key.workspace_id and api_key.workspace_id != catalog.workspace_id:
            raise ForbiddenException(message="Chave de API não autorizada para este catálogo MCP.")

    can_write = False
    if user is not None:
        key_for_this_ws = True
        if api_key and api_key.workspace_id and api_key.workspace_id != catalog.workspace_id:
            key_for_this_ws = False
            if not catalog.is_public:
                raise ForbiddenException(message="Chave de API pertence a outro Workspace.")

        if key_for_this_ws:
            if user.is_superuser:
                is_member = True
                role_allows_write = True
            else:
                member = (
                    await session.execute(
                        select(WorkspaceMember).where(
                            WorkspaceMember.workspace_id == catalog.workspace_id,
                            WorkspaceMember.user_id == user.id,
                        )
                    )
                ).scalar_one_or_none()
                if member is None:
                    if not catalog.is_public:
                        raise ForbiddenException(message="Você não possui acesso a este catálogo MCP.")
                    is_member = False
                    role_allows_write = False
                else:
                    is_member = True
                    role_allows_write = member.role != WorkspaceRole.VIEWER

            if is_member:
                if api_key is not None:
                    scopes = set(api_key.scopes or [])
                    if not catalog.is_public and not scopes.intersection({"read", "write", "admin", "*"}):
                        raise ForbiddenException(message="Chave de API sem escopo de leitura.")
                    can_write = role_allows_write and bool(scopes.intersection({"write", "admin", "*"}))
                else:
                    can_write = role_allows_write

    return catalog, can_write


def _virtual_mcp_tools(can_write: bool) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = [
        {
            "name": "search_skills",
            "title": "Buscar skills",
            "description": "Pesquisa skills deste catálogo por significado e texto (suporta frases entre aspas e exclusão com hífen).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Descrição da tarefa em linguagem natural ou termos de busca."},
                    "tag": {"type": "string", "description": "Filtrar por tag exata."},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                    "offset": {"type": "integer", "minimum": 0, "default": 0},
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "get_skill",
            "title": "Ler skill",
            "description": "Retorna o conteúdo completo do SKILL.md, metadados e a lista de arquivos auxiliares da skill.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "Slug da skill obtido em search_skills."},
                },
                "required": ["slug"],
                "additionalProperties": False,
            },
        },
        {
            "name": "get_skill_file",
            "title": "Ler arquivo auxiliar",
            "description": "Lê o conteúdo de um arquivo auxiliar da skill (ex.: references/guide.md ou scripts/run.sh).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "Slug da skill."},
                    "path": {"type": "string", "description": "Caminho relativo do arquivo dentro da skill."},
                },
                "required": ["slug", "path"],
                "additionalProperties": False,
            },
        },
        {
            "name": "download_skill",
            "title": "Baixar pacote .zip",
            "description": "Retorna o link de download do pacote .zip da skill e seu hash SHA-256.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "Slug da skill."},
                },
                "required": ["slug"],
                "additionalProperties": False,
            },
        },
    ]

    if can_write:
        tools.extend(
            [
                {
                    "name": "upsert_skill",
                    "title": "Criar ou atualizar skill",
                    "description": "Cria ou atualiza uma skill (SKILL.md) e a vincula automaticamente a este catálogo.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string", "description": "Identificador kebab-case único da skill."},
                            "name": {"type": "string", "description": "Nome legível da skill."},
                            "description": {"type": "string", "description": "Descrição clara de quando o agente deve ativá-la."},
                            "skill_md": {"type": "string", "description": "Conteúdo Markdown completo do SKILL.md."},
                            "tags": {"type": "array", "items": {"type": "string"}},
                            "version": {"type": "string", "default": "1.0.0"},
                            "is_public": {"type": "boolean"},
                            "attach_to_catalog": {"type": "boolean", "default": True},
                        },
                        "required": ["slug", "skill_md"],
                        "additionalProperties": False,
                    },
                },
                {
                    "name": "upsert_skill_file",
                    "title": "Criar ou atualizar arquivo da skill",
                    "description": "Adiciona ou atualiza um arquivo auxiliar (references/, scripts/, examples/) em uma skill existente.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string", "description": "Slug da skill."},
                            "path": {"type": "string", "description": "Caminho relativo (ex.: references/api.md)."},
                            "content_text": {"type": "string", "description": "Conteúdo textual UTF-8 do arquivo."},
                            "mime_type": {"type": "string"},
                        },
                        "required": ["slug", "path", "content_text"],
                        "additionalProperties": False,
                    },
                },
                {
                    "name": "delete_skill",
                    "title": "Excluir skill",
                    "description": "Remove permanentemente uma skill deste workspace pelo slug.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string", "description": "Slug da skill a excluir."},
                        },
                        "required": ["slug"],
                        "additionalProperties": False,
                    },
                },
            ]
        )

    return tools


async def _get_catalog_skill_by_slug(
    session: AsyncSession,
    catalog: SkillCatalog | None,
    slug: str,
) -> AgentSkill | None:
    clean = slugify_kebab(slug)
    if catalog is None:
        stmt = (
            select(AgentSkill)
            .options(*_skill_load_options())
            .where(
                AgentSkill.slug == clean,
                AgentSkill.is_public.is_(True),
                AgentSkill.is_active.is_(True),
            )
            .limit(1)
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    stmt = (
        select(AgentSkill)
        .options(*_skill_load_options())
        .join(SkillCatalogItem, SkillCatalogItem.skill_id == AgentSkill.id)
        .where(
            SkillCatalogItem.catalog_id == catalog.id,
            AgentSkill.slug == clean,
            AgentSkill.is_active.is_(True),
        )
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _list_catalog_linked_skills(
    session: AsyncSession,
    catalog: SkillCatalog | None,
) -> list[tuple[AgentSkill, Any]]:
    if catalog is None:
        stmt = (
            select(AgentSkill)
            .options(*_skill_load_options())
            .where(
                AgentSkill.is_public.is_(True),
                AgentSkill.is_active.is_(True),
            )
            .order_by(AgentSkill.name.asc())
        )
        skills = list((await session.execute(stmt)).scalars().all())
        default_link = SimpleNamespace(as_resource=True, as_prompt=True)
        return [(skill, default_link) for skill in skills]

    linked_stmt = (
        select(AgentSkill, SkillCatalogItem)
        .options(*_skill_load_options())
        .join(SkillCatalogItem, SkillCatalogItem.skill_id == AgentSkill.id)
        .where(
            SkillCatalogItem.catalog_id == catalog.id,
            AgentSkill.is_active.is_(True),
        )
        .order_by(AgentSkill.name.asc())
    )
    rows = (await session.execute(linked_stmt)).all()
    return [(row[0], row[1]) for row in rows]


async def _execute_virtual_mcp_tool(
    session: AsyncSession,
    catalog: SkillCatalog | None,
    can_write: bool,
    user: User | None,
    tool_name: str,
    arguments: dict[str, Any],
    base_url: str,
) -> dict[str, Any]:
    cat_slug = catalog.slug if catalog else "public"

    def _ok(payload: Any) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
            "isError": False,
        }

    def _err(msg: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": msg}], "isError": True}

    if tool_name == "search_skills":
        q = str(arguments.get("query") or "").strip() or None
        tag = str(arguments.get("tag") or "").strip() or None
        limit = max(1, min(int(arguments.get("limit") or 10), 50))
        offset = max(0, int(arguments.get("offset") or 0))
        items, total, mode = await search_skills_hybrid(
            session,
            workspace_id=catalog.workspace_id if catalog else None,
            catalog_id=catalog.id if catalog else None,
            public_only=(catalog is None),
            active_only=True,
            query=q,
            tag=tag,
            limit=limit,
            offset=offset,
        )
        return _ok(
            {
                "catalog": cat_slug,
                "mode": mode,
                "total": total,
                "items": [
                    {
                        "slug": s.slug,
                        "name": s.name,
                        "description": s.description,
                        "tags": list(s.tags or []),
                        "version": s.version,
                        "files_count": len(s.files or []),
                        "score": score,
                    }
                    for s, score in items
                ],
            }
        )

    if tool_name == "get_skill":
        slug = str(arguments.get("slug") or "").strip()
        skill = await _get_catalog_skill_by_slug(session, catalog, slug)
        if not skill:
            return _err(f"Skill '{slug}' não encontrada no catálogo '{cat_slug}'.")
        skill.view_count += 1
        session.add(skill)
        await session.commit()
        return _ok(
            {
                "slug": skill.slug,
                "name": skill.name,
                "description": skill.description,
                "version": skill.version,
                "tags": list(skill.tags or []),
                "sha256": skill.content_sha256,
                "files": [
                    {"path": f.path, "mime_type": f.mime_type, "size_bytes": f.size_bytes}
                    for f in sorted(skill.files or [], key=lambda x: x.path)
                ],
                "skill_md": skill.skill_md,
            }
        )

    if tool_name == "get_skill_file":
        slug = str(arguments.get("slug") or "").strip()
        raw_path = str(arguments.get("path") or "").strip()
        skill = await _get_catalog_skill_by_slug(session, catalog, slug)
        if not skill:
            return _err(f"Skill '{slug}' não encontrada no catálogo '{cat_slug}'.")
        try:
            rel_path = normalize_relative_skill_path(raw_path)
        except ValueError as exc:
            return _err(str(exc))
        file_obj = next((f for f in (skill.files or []) if f.path == rel_path), None)
        if not file_obj:
            return _err(f"Arquivo '{rel_path}' não encontrado na skill '{skill.slug}'.")
        return _ok(
            {
                "slug": skill.slug,
                "path": file_obj.path,
                "mime_type": file_obj.mime_type,
                "size_bytes": file_obj.size_bytes,
                "sha256": file_obj.sha256,
                "content_text": file_obj.content_text,
                "content_b64": file_obj.content_b64 if file_obj.content_text is None else None,
            }
        )

    if tool_name == "download_skill":
        slug = str(arguments.get("slug") or "").strip()
        skill = await _get_catalog_skill_by_slug(session, catalog, slug)
        if not skill:
            return _err(f"Skill '{slug}' não encontrada no catálogo '{cat_slug}'.")
        skill.download_count += 1
        session.add(skill)
        await session.commit()
        clean_base = base_url.rstrip("/")
        dl_path = (
            f"/api/v1/skills/public/skills/{skill.slug}/download"
            if (catalog is None or catalog.is_public or skill.is_public)
            else f"/api/v1/workspaces/{catalog.workspace_id}/skills/{skill.id}/download"
        )
        return _ok(
            {
                "slug": skill.slug,
                "version": skill.version,
                "sha256": skill.content_sha256,
                "download_url": f"{clean_base}{dl_path}" if clean_base else dl_path,
            }
        )

    if tool_name in ("upsert_skill", "upsert_skill_file", "delete_skill"):
        if not can_write or catalog is None:
            return _err("Permissão insuficiente: esta operação exige autenticação com escopo 'write', 'admin' ou '*' em um catálogo configurado.")

        uid = getattr(user, "id", None) if user else None
        uemail = getattr(user, "email", None) if user else None

        if tool_name == "upsert_skill":
            attach = bool(arguments.get("attach_to_catalog", True))
            skill, action = await upsert_skill_by_slug(
                session,
                catalog.workspace_id,
                slug=str(arguments["slug"]),
                name=arguments.get("name"),
                description=arguments.get("description"),
                skill_md=str(arguments["skill_md"]),
                tags=arguments.get("tags"),
                version=arguments.get("version"),
                is_public=arguments.get("is_public"),
                catalog_ids_to_attach=[catalog.id] if attach else None,
                user_id=uid,
                user_email=uemail,
            )
            return _ok(
                {
                    "action": action,
                    "id": str(skill.id),
                    "slug": skill.slug,
                    "version": skill.version,
                    "sha256": skill.content_sha256,
                }
            )

        if tool_name == "upsert_skill_file":
            skill = await get_skill_by_slug(session, catalog.workspace_id, str(arguments["slug"]))
            if not skill:
                return _err(f"Skill '{arguments['slug']}' não encontrada neste workspace.")
            file_obj = await upsert_skill_file(
                session,
                catalog.workspace_id,
                skill.id,
                SkillFileUpsertRequest(
                    path=str(arguments["path"]),
                    content_text=str(arguments["content_text"]),
                    mime_type=arguments.get("mime_type"),
                ),
                user_id=uid,
                user_email=uemail,
            )
            return _ok(
                {
                    "skill_slug": skill.slug,
                    "path": file_obj.path,
                    "size_bytes": file_obj.size_bytes,
                    "sha256": file_obj.sha256,
                }
            )

        if tool_name == "delete_skill":
            skill = await get_skill_by_slug(session, catalog.workspace_id, str(arguments["slug"]))
            if not skill:
                return _err(f"Skill '{arguments['slug']}' não encontrada neste workspace.")
            await delete_skill(
                session,
                catalog.workspace_id,
                skill.id,
                user_id=uid,
                user_email=uemail,
            )
            return _ok({"deleted": True, "slug": skill.slug})

    return _err(f"Ferramenta '{tool_name}' não existe neste servidor MCP.")


async def _handle_single_virtual_rpc(
    session: AsyncSession,
    catalog: SkillCatalog | None,
    can_write: bool,
    user: User | None,
    rpc_item: dict[str, Any],
    base_url: str,
) -> dict[str, Any] | None:
    req_id = rpc_item.get("id")
    method = str(rpc_item.get("method") or "").strip()
    params = dict(rpc_item.get("params") or {})

    if method.startswith("notifications/") or req_id is None:
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "initialize":
        req_ver = str(params.get("protocolVersion") or "2025-03-26")
        proto_ver = req_ver if req_ver in ("2025-03-26", "2024-11-05") else "2025-03-26"
        cat_name = catalog.name if catalog else "Skills Hub Público"
        cat_slug = catalog.slug if catalog else "public"
        server_name = f"skills-{catalog.slug}" if catalog else "skills-hub"
        base_instructions = (
            f'Servidor MCP "{cat_name}" ({cat_slug}) — catálogo de Agent Skills.\n\n'
            "Fluxo recomendado:\n"
            '1. search_skills("descrição da tarefa") para descobrir skills relevantes.\n'
            '2. get_skill("<slug>") para ler o SKILL.md completo e listar anexos.\n'
            '3. get_skill_file("<slug>", "<path>") ou resources/read em skill://<slug>/<path>.\n'
        )
        custom_inst = (catalog.instructions or "").strip() if catalog else ""
        full_inst = f"{custom_inst}\n\n{base_instructions}".strip() if custom_inst else base_instructions
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto_ver,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": {
                    "name": server_name,
                    "version": "1.0.0",
                },
                "instructions": full_inst,
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": _virtual_mcp_tools(can_write)},
        }

    if method == "tools/call":
        tool_name = str(params.get("name") or "").strip()
        arguments = dict(params.get("arguments") or {})
        if not tool_name:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Parâmetro 'name' da tool é obrigatório."},
            }
        try:
            call_res = await _execute_virtual_mcp_tool(
                session=session,
                catalog=catalog,
                can_write=can_write,
                user=user,
                tool_name=tool_name,
                arguments=arguments,
                base_url=base_url,
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": call_res}
        except AppException as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": exc.message}], "isError": True},
            }

    if method == "resources/list":
        linked = await _list_catalog_linked_skills(session, catalog)
        resources: list[dict[str, Any]] = []
        for skill, link in linked:
            if not link.as_resource:
                continue
            resources.append(
                {
                    "uri": f"skill://{skill.slug}/SKILL.md",
                    "name": skill.slug,
                    "title": skill.name,
                    "description": skill.description,
                    "mimeType": "text/markdown",
                }
            )
            for f_obj in sorted(skill.files or [], key=lambda x: x.path):
                resources.append(
                    {
                        "uri": f"skill://{skill.slug}/{f_obj.path}",
                        "name": f"{skill.slug}/{f_obj.path}",
                        "title": f"{skill.name} — {f_obj.path}",
                        "description": f"Arquivo auxiliar ({f_obj.mime_type}) da skill {skill.slug}",
                        "mimeType": f_obj.mime_type,
                    }
                )
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": resources}}

    if method == "resources/read":
        uri = str(params.get("uri") or "").strip()
        if not uri.startswith("skill://"):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "URI inválida: esperado esquema skill://<slug>/<caminho>."},
            }
        tail = uri[len("skill://") :]
        parts = tail.split("/", 1)
        s_slug = parts[0].strip()
        rel = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "SKILL.md"
        res_skill = await _get_catalog_skill_by_slug(session, catalog, s_slug)
        if not res_skill:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32002, "message": f"Resource '{uri}' não encontrado."},
            }
        if rel.lower() == "skill.md":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {"uri": uri, "mimeType": "text/markdown", "text": res_skill.skill_md}
                    ]
                },
            }
        try:
            norm_rel = normalize_relative_skill_path(rel)
        except ValueError as err:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(err)}}
        res_file = next((f for f in (res_skill.files or []) if f.path == norm_rel), None)
        if not res_file:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32002, "message": f"Arquivo '{uri}' não encontrado."},
            }
        item_payload: dict[str, Any] = {"uri": uri, "mimeType": res_file.mime_type}
        if res_file.content_text is not None:
            item_payload["text"] = res_file.content_text
        else:
            item_payload["blob"] = res_file.content_b64 or ""
        return {"jsonrpc": "2.0", "id": req_id, "result": {"contents": [item_payload]}}

    if method == "prompts/list":
        linked = await _list_catalog_linked_skills(session, catalog)
        prompts = [
            {
                "name": skill.slug,
                "title": skill.name,
                "description": skill.description,
                "arguments": [
                    {
                        "name": "task",
                        "description": "Contexto ou tarefa opcional para aplicar esta skill.",
                        "required": False,
                    }
                ],
            }
            for skill, link in linked
            if link.as_prompt
        ]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": prompts}}

    if method == "prompts/get":
        p_name = str(params.get("name") or "").strip()
        p_args = dict(params.get("arguments") or {})
        prompt_skill = await _get_catalog_skill_by_slug(session, catalog, p_name)
        if not prompt_skill:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Prompt de skill '{p_name}' não encontrado."},
            }
        task_note = str(p_args.get("task") or "").strip()
        prompt_text = prompt_skill.skill_md
        if task_note:
            prompt_text = f"{prompt_text}\n\n---\nTarefa solicitada: {task_note}"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "description": prompt_skill.description,
                "messages": [
                    {
                        "role": "user",
                        "content": {"type": "text", "text": prompt_text},
                    }
                ],
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Método JSON-RPC não suportado: '{method}'"},
    }


async def handle_virtual_mcp_rpc(
    session: AsyncSession,
    *,
    catalog_slug: str | None,
    user: User | None,
    payload: Any,
    base_url: str = "",
) -> tuple[Any, int]:
    """Processa requisições Streamable HTTP JSON-RPC 2.0 (única ou lote) de um MCP Virtual."""
    catalog, can_write = await _resolve_virtual_catalog_and_permissions(session, catalog_slug, user)

    if isinstance(payload, list):
        batch_responses: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                batch_responses.append(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
                )
                continue
            resp = await _handle_single_virtual_rpc(session, catalog, can_write, user, item, base_url)
            if resp is not None:
                batch_responses.append(resp)
        if not batch_responses:
            return None, 202
        return batch_responses, 200

    if not isinstance(payload, dict):
        return (
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}},
            200,
        )

    single_resp = await _handle_single_virtual_rpc(session, catalog, can_write, user, payload, base_url)
    if single_resp is None:
        return None, 202
    return single_resp, 200
