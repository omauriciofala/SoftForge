"""Serviço de resolução de Base Legendários (1:N) e gestão do grupo LEGENDÁRIOS."""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.core.slugs import slugify_kebab
from src.slices.legendarios.models import (
    LegendarioBase,
    LegendarioEvento,
    LegendarioPatchPessoa,
    LegendarioProfile,
)
from src.slices.pessoas.models import PessoasGroup, PessoasPerson, PessoasPersonGroupLink
from src.slices.workspaces.models import Workspace

DEFAULT_WORKSPACE_SLUG = "rdp"
DEFAULT_BASE_SLUG = "valedasmesas"
LEGENDARIOS_GROUP_NAME = "LEGENDÁRIOS"
_GROUP_MATCH_NAMES = ("LEGENDÁRIOS", "LEGENDARIOS")


def _clean_hostname(raw: str | None) -> str | None:
    text = str(raw or "").strip().lower()
    if not text:
        return None
    if "," in text:
        text = text.split(",", 1)[0].strip()
    text = re.sub(r"^https?://", "", text)
    text = text.split("/", 1)[0].strip()
    if ":" in text and not text.startswith("["):
        text = text.split(":", 1)[0].strip()
    text = text.rstrip(".")
    return text or None


def normalize_domain_list(raw: list[str] | str | None) -> list[str]:
    """Normaliza uma lista ou texto separado por vírgula/linha de domínios."""
    items: list[str] = []
    if isinstance(raw, str):
        items = re.split(r"[\s,;]+", raw)
    elif isinstance(raw, list):
        items = [str(item) for item in raw]

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        host = _clean_hostname(item)
        if host and host not in seen:
            seen.add(host)
            cleaned.append(host)
    return cleaned


def extract_request_hostname(request: Request | None) -> str | None:
    """Extrai o hostname efetivo de X-Forwarded-Host ou Host da requisição."""
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-host")
    host = forwarded or request.headers.get("host")
    return _clean_hostname(host)


async def resolve_workspace_by_slug(
    session: AsyncSession,
    slug: str | None = None,
) -> Workspace:
    """Resolve o workspace corporativo alvo (padrão 'rdp'; fallback legado 'valedasmesas' -> 'rdp')."""
    raw = (slug or DEFAULT_WORKSPACE_SLUG).strip().lower()
    ws = (await session.execute(select(Workspace).where(Workspace.slug == raw))).scalar_one_or_none()
    if ws is None and raw == "valedasmesas":
        ws = (
            await session.execute(
                select(Workspace).where(Workspace.slug == DEFAULT_WORKSPACE_SLUG)
            )
        ).scalar_one_or_none()
    if ws is None:
        raise AppException(
            message=f"Workspace '{raw}' não encontrado.",
            status_code=404,
            code="WORKSPACE_NOT_FOUND",
        )
    return ws


async def resolve_legendario_base(
    session: AsyncSession,
    *,
    request: Request | None = None,
    base_id: uuid.UUID | str | None = None,
    base_slug: str | None = None,
    workspace_slug: str | None = None,
    allow_inactive: bool = False,
) -> tuple[LegendarioBase, Workspace]:
    """Resolve a Base Legendários ativa por ID, slug, hostname ou base padrão do workspace."""
    base: LegendarioBase | None = None
    ws: Workspace | None = None

    if base_id is not None and str(base_id).strip():
        try:
            uid = base_id if isinstance(base_id, uuid.UUID) else uuid.UUID(str(base_id).strip())
        except ValueError as exc:
            raise AppException(
                message="Identificador de Base inválido.",
                status_code=422,
                code="INVALID_BASE_ID",
            ) from exc
        base = (
            await session.execute(select(LegendarioBase).where(LegendarioBase.id == uid))
        ).scalar_one_or_none()
        if base is None:
            raise AppException(
                message="Base Legendários não encontrada.",
                status_code=404,
                code="BASE_NOT_FOUND",
            )
        ws = (
            await session.execute(select(Workspace).where(Workspace.id == base.workspace_id))
        ).scalar_one_or_none()
        if ws is None:
            raise AppException(
                message="Workspace da Base não encontrado.",
                status_code=404,
                code="WORKSPACE_NOT_FOUND",
            )
        if not allow_inactive and not base.ativo:
            raise AppException(
                message="Esta Base Legendários está suspensa ou inativa.",
                status_code=403,
                code="BASE_SUSPENDED",
            )
        return base, ws

    ws = await resolve_workspace_by_slug(session, workspace_slug)
    candidates = (
        (
            await session.execute(
                select(LegendarioBase)
                .where(LegendarioBase.workspace_id == ws.id)
                .order_by(LegendarioBase.is_default.desc(), LegendarioBase.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    clean_slug = (base_slug or "").strip().lower()
    if clean_slug:
        base = next((item for item in candidates if item.slug == clean_slug), None)
        if base is None:
            raise AppException(
                message=f"Base Legendários '{clean_slug}' não encontrada.",
                status_code=404,
                code="BASE_NOT_FOUND",
            )

    if base is None:
        hostname = extract_request_hostname(request)
        if hostname:
            for item in candidates:
                if hostname in normalize_domain_list(item.domains):
                    base = item
                    break

    if base is None:
        base = next((item for item in candidates if item.is_default and item.ativo), None)
    if base is None:
        base = next((item for item in candidates if item.ativo), None)
    if base is None and allow_inactive and candidates:
        base = candidates[0]

    if base is None:
        raise AppException(
            message="Nenhuma Base Legendários configurada neste workspace.",
            status_code=404,
            code="BASE_NOT_FOUND",
        )
    if not allow_inactive and not base.ativo:
        raise AppException(
            message="Esta Base Legendários está suspensa ou inativa.",
            status_code=403,
            code="BASE_SUSPENDED",
        )
    return base, ws


async def ensure_legendarios_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> PessoasGroup:
    """Garante a existência do grupo LEGENDÁRIOS em pessoas_groups no workspace."""
    group = (
        await session.execute(
            select(PessoasGroup)
            .where(
                PessoasGroup.workspace_id == workspace_id,
                func.upper(PessoasGroup.name).in_(_GROUP_MATCH_NAMES),
            )
            .order_by(PessoasGroup.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if group is not None:
        return group

    group = PessoasGroup(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        name=LEGENDARIOS_GROUP_NAME,
        description="Integrantes e senderistas do movimento Legendários",
    )
    session.add(group)
    await session.flush()
    return group


async def ensure_person_in_legendarios_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
) -> PessoasPersonGroupLink:
    """Garante vínculo de uma pessoa ao grupo LEGENDÁRIOS no workspace."""
    group = await ensure_legendarios_group(session, workspace_id)
    link = (
        await session.execute(
            select(PessoasPersonGroupLink).where(
                PessoasPersonGroupLink.workspace_id == workspace_id,
                PessoasPersonGroupLink.person_id == person_id,
                PessoasPersonGroupLink.group_id == group.id,
            )
        )
    ).scalar_one_or_none()
    if link is not None:
        return link

    link = PessoasPersonGroupLink(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        person_id=person_id,
        group_id=group.id,
    )
    session.add(link)
    await session.flush()
    return link


async def is_person_in_legendarios_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
) -> bool:
    """Verifica se a pessoa pertence ao grupo LEGENDÁRIOS no workspace."""
    row = (
        await session.execute(
            select(PessoasPersonGroupLink.id)
            .join(PessoasGroup, PessoasGroup.id == PessoasPersonGroupLink.group_id)
            .where(
                PessoasPersonGroupLink.workspace_id == workspace_id,
                PessoasPersonGroupLink.person_id == person_id,
                func.upper(PessoasGroup.name).in_(_GROUP_MATCH_NAMES),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return row is not None


def serialize_base(
    base: LegendarioBase,
    stats: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Serializa uma Base Legendários com métricas opcionais."""
    metrics = stats or {}
    return {
        "id": str(base.id),
        "workspace_id": str(base.workspace_id),
        "nome": base.nome,
        "slug": base.slug,
        "cidade": base.cidade,
        "uf": base.uf,
        "descricao": base.descricao,
        "domains": normalize_domain_list(base.domains),
        "ativo": bool(base.ativo),
        "is_default": bool(base.is_default),
        "pessoas_count": metrics.get("pessoas_count", 0),
        "eventos_count": metrics.get("eventos_count", 0),
        "patches_pendentes_count": metrics.get("patches_pendentes_count", 0),
        "created_at": base.created_at,
        "updated_at": base.updated_at,
    }


async def list_workspace_bases(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    active_only: bool = False,
) -> list[dict[str, Any]]:
    """Lista todas as Bases Legendários configuradas no workspace com KPIs por Base."""
    stmt = select(LegendarioBase).where(LegendarioBase.workspace_id == workspace_id)
    if active_only:
        stmt = stmt.where(LegendarioBase.ativo.is_(True))
    bases = (
        await session.execute(
            stmt.order_by(LegendarioBase.is_default.desc(), LegendarioBase.nome.asc())
        )
    ).scalars().all()
    if not bases:
        return []

    base_ids = [b.id for b in bases]
    pessoas_rows = (
        await session.execute(
            select(LegendarioProfile.base_id, func.count(LegendarioProfile.id))
            .join(PessoasPerson, PessoasPerson.id == LegendarioProfile.person_id)
            .where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.base_id.in_(base_ids),
                PessoasPerson.is_trashed.is_(False),
            )
            .group_by(LegendarioProfile.base_id)
        )
    ).all()
    eventos_rows = (
        await session.execute(
            select(LegendarioEvento.base_id, func.count(LegendarioEvento.id))
            .where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.base_id.in_(base_ids),
            )
            .group_by(LegendarioEvento.base_id)
        )
    ).all()
    patches_rows = (
        await session.execute(
            select(LegendarioProfile.base_id, func.count(LegendarioPatchPessoa.id))
            .join(
                LegendarioProfile,
                (LegendarioProfile.person_id == LegendarioPatchPessoa.person_id)
                & (LegendarioProfile.workspace_id == LegendarioPatchPessoa.workspace_id),
            )
            .where(
                LegendarioPatchPessoa.workspace_id == workspace_id,
                LegendarioPatchPessoa.origem == "autodeclarado",
                LegendarioPatchPessoa.validado_em.is_(None),
                LegendarioProfile.base_id.in_(base_ids),
            )
            .group_by(LegendarioProfile.base_id)
        )
    ).all()

    pessoas_map = {bid: int(cnt) for bid, cnt in pessoas_rows if bid is not None}
    eventos_map = {bid: int(cnt) for bid, cnt in eventos_rows if bid is not None}
    patches_map = {bid: int(cnt) for bid, cnt in patches_rows if bid is not None}

    return [
        serialize_base(
            base,
            {
                "pessoas_count": pessoas_map.get(base.id, 0),
                "eventos_count": eventos_map.get(base.id, 0),
                "patches_pendentes_count": patches_map.get(base.id, 0),
            },
        )
        for base in bases
    ]


async def create_workspace_base(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    nome: str,
    slug: str | None = None,
    cidade: str | None = None,
    uf: str | None = None,
    descricao: str | None = None,
    domains: list[str] | str | None = None,
    ativo: bool = True,
    is_default: bool = False,
) -> dict[str, Any]:
    """Cria uma nova Base Legendários dentro do workspace."""
    clean_name = nome.strip()
    if len(clean_name) < 2:
        raise AppException("Informe o nome da Base.", status_code=422, code="VALIDATION_ERROR")

    clean_slug = slugify_kebab(slug or clean_name, max_length=110, fallback="base")
    existing = (
        await session.execute(
            select(LegendarioBase).where(
                LegendarioBase.workspace_id == workspace_id,
                LegendarioBase.slug == clean_slug,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppException(
            message=f"Já existe uma Base com slug '{clean_slug}'.",
            status_code=409,
            code="BASE_SLUG_CONFLICT",
        )

    existing_count = (
        await session.execute(
            select(func.count(LegendarioBase.id)).where(
                LegendarioBase.workspace_id == workspace_id
            )
        )
    ).scalar_one()
    effective_default = bool(is_default or int(existing_count or 0) == 0)
    if effective_default:
        await session.execute(
            update(LegendarioBase)
            .where(LegendarioBase.workspace_id == workspace_id)
            .values(is_default=False)
        )

    base = LegendarioBase(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        nome=clean_name,
        slug=clean_slug,
        cidade=(cidade or "").strip() or None,
        uf=(uf or "").strip().upper()[:2] or None,
        descricao=(descricao or "").strip() or None,
        domains=normalize_domain_list(domains),
        ativo=bool(ativo),
        is_default=effective_default,
    )
    session.add(base)
    await session.flush()
    return serialize_base(base)


async def update_workspace_base(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    base_id: uuid.UUID,
    *,
    nome: str | None = None,
    slug: str | None = None,
    cidade: str | None = None,
    uf: str | None = None,
    descricao: str | None = None,
    domains: list[str] | str | None = None,
    ativo: bool | None = None,
    is_default: bool | None = None,
) -> dict[str, Any]:
    """Atualiza metadados, domínios ou status de uma Base Legendários."""
    base = (
        await session.execute(
            select(LegendarioBase).where(
                LegendarioBase.id == base_id,
                LegendarioBase.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if base is None:
        raise AppException("Base Legendários não encontrada.", status_code=404, code="BASE_NOT_FOUND")

    if nome is not None and nome.strip():
        base.nome = nome.strip()
    if slug is not None and slug.strip():
        new_slug = slugify_kebab(slug, max_length=110, fallback=base.slug)
        conflict = (
            await session.execute(
                select(LegendarioBase).where(
                    LegendarioBase.workspace_id == workspace_id,
                    LegendarioBase.slug == new_slug,
                    LegendarioBase.id != base.id,
                )
            )
        ).scalar_one_or_none()
        if conflict is not None:
            raise AppException(
                message=f"Já existe uma Base com slug '{new_slug}'.",
                status_code=409,
                code="BASE_SLUG_CONFLICT",
            )
        base.slug = new_slug
    if cidade is not None:
        base.cidade = cidade.strip() or None
    if uf is not None:
        base.uf = uf.strip().upper()[:2] or None
    if descricao is not None:
        base.descricao = descricao.strip() or None
    if domains is not None:
        base.domains = normalize_domain_list(domains)
    if ativo is not None:
        base.ativo = bool(ativo)
    if is_default is not None and is_default:
        await session.execute(
            update(LegendarioBase)
            .where(LegendarioBase.workspace_id == workspace_id, LegendarioBase.id != base.id)
            .values(is_default=False)
        )
        base.is_default = True

    await session.flush()
    return serialize_base(base)


async def list_active_base_domains(session: AsyncSession) -> set[str]:
    """Lista todos os hostnames configurados em bases Legendários ativas."""
    rows = (
        await session.execute(
            select(LegendarioBase.domains).where(LegendarioBase.ativo.is_(True))
        )
    ).scalars().all()
    domains: set[str] = set()
    for raw_list in rows:
        if isinstance(raw_list, list):
            for item in raw_list:
                cleaned = _clean_hostname(str(item))
                if cleaned:
                    domains.add(cleaned)
    return domains
