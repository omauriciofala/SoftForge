from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import ColumnElement, func


def normalize_uppercase_text(
    value: str | None,
    *,
    max_len: int | None = None,
) -> str | None:
    """Normaliza texto para escrita de imprensa (CAIXA ALTA preservando acentos PT-BR)."""
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value).strip()).upper()
    if not cleaned:
        return None
    if max_len is not None:
        return cleaned[:max_len]
    return cleaned


def strip_accents(value: str | None) -> str:
    """Remove marcas diacríticas (acentos e cedilha -> letra base) preservando o restante."""
    if value is None:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(value))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_search_text(value: str | None) -> str:
    """Normaliza termo ou conteúdo para busca insensível a acentos, cedilha (ç=c) e caixa."""
    if not value:
        return ""
    collapsed = re.sub(r"\s+", " ", str(value).strip())
    return strip_accents(collapsed).lower()


def _escape_like_literal(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


def unaccent_ilike(column: Any, term: str) -> ColumnElement[bool]:
    """Expressão SQLAlchemy LIKE insensível a acentos, cedilha e caixa (PostgreSQL unaccent + SQLite UDF)."""
    needle = _escape_like_literal(normalize_search_text(term))
    return func.lower(func.unaccent(func.coalesce(column, ""))).like(
        f"%{needle}%",
        escape="\\",
    )


def matches_search(term: str | None, *values: str | None) -> bool:
    """Filtro em memória insensível a acentos, cedilha (ç=c) e caixa."""
    needle = normalize_search_text(term)
    if not needle:
        return True
    return any(needle in normalize_search_text(v) for v in values if v)
