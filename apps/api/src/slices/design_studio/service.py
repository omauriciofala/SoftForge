"""Serviços multi-tenant de Blueprints (`BP-XXXX`) e Blocos Compostos (`design_studio`)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import NotFoundException
from src.slices.design_studio.models import DesignBlock, DesignBlueprint
from src.slices.design_studio.schemas import (
    DesignBlockCreate,
    DesignBlueprintCreate,
    DesignBlueprintUpdate,
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _normalize_slug(raw: str) -> str:
    slug = _SLUG_RE.sub("-", raw.strip().lower()).strip("-")
    return slug[:80] or f"bloco-{uuid.uuid4().hex[:6]}"


async def _next_blueprint_sequence(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    stmt = select(func.coalesce(func.max(DesignBlueprint.sequence_number), 0)).where(
        DesignBlueprint.workspace_id == workspace_id
    )
    res = await session.execute(stmt)
    return int(res.scalar_one() or 0) + 1


async def list_blueprints(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    design_system: str | None = None,
) -> list[DesignBlueprint]:
    stmt = (
        select(DesignBlueprint)
        .where(DesignBlueprint.workspace_id == workspace_id)
        .order_by(DesignBlueprint.updated_at.desc(), DesignBlueprint.sequence_number.desc())
    )
    if design_system:
        stmt = stmt.where(DesignBlueprint.design_system == design_system.strip())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def resolve_blueprint(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    blueprint_ref: str,
) -> DesignBlueprint:
    clean_ref = blueprint_ref.strip()
    bp: DesignBlueprint | None = None
    try:
        uid = uuid.UUID(clean_ref)
        stmt = select(DesignBlueprint).where(
            DesignBlueprint.workspace_id == workspace_id,
            DesignBlueprint.id == uid,
        )
        bp = (await session.execute(stmt)).scalar_one_or_none()
    except ValueError:
        code_upper = clean_ref.upper()
        stmt = select(DesignBlueprint).where(
            DesignBlueprint.workspace_id == workspace_id,
            DesignBlueprint.code == code_upper,
        )
        bp = (await session.execute(stmt)).scalar_one_or_none()

    if bp is None:
        raise NotFoundException(message=f"Blueprint '{blueprint_ref}' não encontrado neste workspace.")
    return bp


async def create_blueprint(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    payload: DesignBlueprintCreate,
    created_by_id: uuid.UUID | None = None,
) -> DesignBlueprint:
    seq = await _next_blueprint_sequence(session, workspace_id)
    code = f"BP-{seq:04d}"
    bp = DesignBlueprint(
        workspace_id=workspace_id,
        sequence_number=seq,
        code=code,
        name=payload.name.strip(),
        design_system=payload.design_system.strip() or "sf-design",
        target_feature=(payload.target_feature or "").strip() or None,
        layout_json=list(payload.layout_json),
        generated_tsx=payload.generated_tsx,
        created_by_id=created_by_id,
    )
    session.add(bp)
    await session.commit()
    await session.refresh(bp)
    return bp


async def update_blueprint(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    blueprint_ref: str,
    payload: DesignBlueprintUpdate,
) -> DesignBlueprint:
    bp = await resolve_blueprint(session, workspace_id, blueprint_ref)
    if payload.name is not None:
        bp.name = payload.name.strip()
    if payload.design_system is not None:
        bp.design_system = payload.design_system.strip() or bp.design_system
    if payload.target_feature is not None:
        bp.target_feature = payload.target_feature.strip() or None
    if payload.layout_json is not None:
        bp.layout_json = list(payload.layout_json)
    if payload.generated_tsx is not None:
        bp.generated_tsx = payload.generated_tsx
    await session.commit()
    await session.refresh(bp)
    return bp


async def delete_blueprint(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    blueprint_ref: str,
) -> None:
    bp = await resolve_blueprint(session, workspace_id, blueprint_ref)
    await session.delete(bp)
    await session.commit()


async def list_blocks(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    category: str | None = None,
) -> list[DesignBlock]:
    stmt = (
        select(DesignBlock)
        .where(DesignBlock.workspace_id == workspace_id)
        .order_by(DesignBlock.name.asc())
    )
    if category:
        stmt = stmt.where(DesignBlock.category == category.strip())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def upsert_block(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    payload: DesignBlockCreate,
) -> DesignBlock:
    slug = _normalize_slug(payload.slug or payload.name)
    stmt = select(DesignBlock).where(
        DesignBlock.workspace_id == workspace_id,
        DesignBlock.slug == slug,
    )
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        existing.name = payload.name.strip()
        existing.category = payload.category.strip() or "composicao"
        existing.design_system = payload.design_system.strip() or "sf-design"
        existing.description = (payload.description or "").strip() or None
        existing.nodes_json = list(payload.nodes_json)
        await session.commit()
        await session.refresh(existing)
        return existing

    block = DesignBlock(
        workspace_id=workspace_id,
        slug=slug,
        name=payload.name.strip(),
        category=payload.category.strip() or "composicao",
        design_system=payload.design_system.strip() or "sf-design",
        description=(payload.description or "").strip() or None,
        nodes_json=list(payload.nodes_json),
    )
    session.add(block)
    await session.commit()
    await session.refresh(block)
    return block


async def delete_block(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    block_id: uuid.UUID,
) -> None:
    stmt = select(DesignBlock).where(
        DesignBlock.workspace_id == workspace_id,
        DesignBlock.id == block_id,
    )
    block = (await session.execute(stmt)).scalar_one_or_none()
    if block is None:
        raise NotFoundException(message="Bloco composto não encontrado neste workspace.")
    await session.delete(block)
    await session.commit()


def serialize_blueprint_dict(bp: DesignBlueprint, *, include_tsx: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(bp.id),
        "workspace_id": str(bp.workspace_id),
        "code": bp.code,
        "sequence_number": bp.sequence_number,
        "name": bp.name,
        "design_system": bp.design_system,
        "target_feature": bp.target_feature,
        "nodes_count": len(bp.layout_json or []),
        "created_at": bp.created_at.isoformat() if bp.created_at else None,
        "updated_at": bp.updated_at.isoformat() if bp.updated_at else None,
    }
    if include_tsx:
        data["layout_json"] = bp.layout_json or []
        data["generated_tsx"] = bp.generated_tsx or ""
    return data


def serialize_block_dict(block: DesignBlock) -> dict[str, Any]:
    return {
        "id": str(block.id),
        "workspace_id": str(block.workspace_id),
        "slug": block.slug,
        "name": block.name,
        "category": block.category,
        "design_system": block.design_system,
        "description": block.description,
        "nodes_json": block.nodes_json or [],
        "created_at": block.created_at.isoformat() if block.created_at else None,
        "updated_at": block.updated_at.isoformat() if block.updated_at else None,
    }
