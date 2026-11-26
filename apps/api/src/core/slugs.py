"""Utilitários compartilhados do Core para geração e resolução de slugs amigáveis."""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")


def _clean_slug_fragment(value: str | None, *, max_length: int) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    normalized = unicodedata.normalize("NFKD", raw)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = _NON_ALNUM_RE.sub("-", ascii_text).strip("-")
    cleaned = _MULTI_DASH_RE.sub("-", cleaned)
    if max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip("-")
    return cleaned


def slugify_kebab(
    value: str | None,
    *,
    max_length: int = 160,
    fallback: str = "item",
) -> str:
    """Converte texto arbitrário em slug kebab-case ASCII seguro para URLs."""
    effective_max = max(1, int(max_length))
    cleaned = _clean_slug_fragment(value, max_length=effective_max)
    if cleaned:
        return cleaned
    cleaned_fallback = _clean_slug_fragment(fallback, max_length=effective_max)
    return cleaned_fallback or "item"[:effective_max]


def make_unique_slug(
    base_slug: str | None,
    existing_slugs: Iterable[str],
    *,
    max_length: int = 160,
    fallback: str = "item",
) -> str:
    """Garante unicidade case-insensitive adicionando sufixos numéricos (`-2`, `-3`, ...)."""
    effective_max = max(1, int(max_length))
    base = slugify_kebab(base_slug, max_length=effective_max, fallback=fallback)
    existing = {
        str(item).strip().lower()
        for item in existing_slugs
        if item is not None and str(item).strip()
    }
    if base.lower() not in existing:
        return base

    suffix = 2
    while True:
        tag = f"-{suffix}"
        if effective_max <= len(tag):
            candidate = f"{suffix}"[:effective_max]
        else:
            prefix = base[: effective_max - len(tag)].rstrip("-")
            if not prefix:
                prefix = slugify_kebab(fallback, max_length=effective_max - len(tag), fallback="i")
                prefix = prefix[: effective_max - len(tag)].rstrip("-") or "i"
            candidate = f"{prefix}{tag}"
        if candidate.lower() not in existing:
            return candidate
        suffix += 1


def try_parse_uuid(value: str | uuid.UUID | None) -> uuid.UUID | None:
    """Tenta converter string ou UUID em `uuid.UUID`; retorna `None` caso inválido."""
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    cleaned = str(value).strip()
    if not cleaned:
        return None
    try:
        return uuid.UUID(cleaned)
    except (ValueError, TypeError, AttributeError):
        return None


def is_uuid_like(value: str | uuid.UUID | None) -> bool:
    """Indica se o valor recebido representa um UUID válido."""
    return try_parse_uuid(value) is not None


def generate_fallback_slug(prefix: str = "item", *, max_length: int = 160) -> str:
    """Gera slug sintético único com prefixo kebab-case e entropia hexadecimal curta."""
    effective_max = max(8, int(max_length))
    token = uuid.uuid4().hex[:8]
    tag = f"-{token}"
    clean_prefix = slugify_kebab(prefix, max_length=max(1, effective_max - len(tag)), fallback="item")
    prefix_trimmed = clean_prefix[: max(1, effective_max - len(tag))].rstrip("-") or "item"[: max(1, effective_max - len(tag))]
    return f"{prefix_trimmed}{tag}"


async def generate_unique_slug(
    db: AsyncSession,
    model: type[Any],
    *,
    raw_value: str | None,
    scope_filters: Sequence[Any] = (),
    fallback: str = "item",
    max_length: int = 160,
    exclude_id: uuid.UUID | None = None,
    slug_column_name: str = "slug",
) -> str:
    """Consulta slugs existentes no escopo e gera um slug único para o registro ORM."""
    slug_col = getattr(model, slug_column_name)
    stmt = select(slug_col).where(*scope_filters)
    if exclude_id is not None and hasattr(model, "id"):
        stmt = stmt.where(model.id != exclude_id)
    rows = (await db.execute(stmt)).all()
    existing = [str(row[0]) for row in rows if row and row[0]]
    return make_unique_slug(
        raw_value,
        existing,
        max_length=max_length,
        fallback=fallback,
    )
