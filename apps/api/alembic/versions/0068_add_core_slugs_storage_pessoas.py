"""Migração Alembic 0068 — Slugs amigáveis do Core em storage_folders e pessoas_persons.

Revision ID: 0068_add_core_slugs_storage_pessoas
Revises: 0067_add_docs_app_slice
Create Date: 2026-11-25 22:55:00.000000
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0068_add_core_slugs_storage_pessoas"
down_revision: str | Sequence[str] | None = "0067_add_docs_app_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")


def _slugify_backfill(raw: str | None, *, max_length: int, fallback: str) -> str:
    text = str(raw or "").strip()
    if text:
        normalized = unicodedata.normalize("NFKD", text)
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
        cleaned = _MULTI_DASH_RE.sub("-", _NON_ALNUM_RE.sub("-", ascii_text).strip("-"))
        if len(cleaned) > max_length:
            cleaned = cleaned[:max_length].rstrip("-")
        if cleaned:
            return cleaned
    fb_norm = unicodedata.normalize("NFKD", fallback).encode("ascii", "ignore").decode("ascii").lower()
    fb_clean = _MULTI_DASH_RE.sub("-", _NON_ALNUM_RE.sub("-", fb_norm).strip("-"))
    return fb_clean[:max_length].rstrip("-") or "item"[:max_length]


def _make_unique_backfill(
    raw: str | None,
    used: set[str],
    *,
    max_length: int,
    fallback: str,
) -> str:
    base = _slugify_backfill(raw, max_length=max_length, fallback=fallback)
    candidate = base
    suffix = 2
    while candidate.lower() in used:
        tag = f"-{suffix}"
        prefix = base[: max(1, max_length - len(tag))].rstrip("-") or fallback[: max(1, max_length - len(tag))]
        candidate = f"{prefix}{tag}"
        suffix += 1
    used.add(candidate.lower())
    return candidate


def upgrade() -> None:
    op.add_column("storage_folders", sa.Column("slug", sa.String(length=160), nullable=True))
    op.create_index("ix_storage_folders_slug", "storage_folders", ["slug"], unique=False)

    op.add_column("pessoas_persons", sa.Column("slug", sa.String(length=180), nullable=True))
    op.create_index("ix_pessoas_persons_slug", "pessoas_persons", ["slug"], unique=False)

    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))
    if is_online:
        folder_rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, scope, name, slug "
                "FROM storage_folders "
                "ORDER BY created_at ASC, id ASC"
            )
        ).fetchall()
        used_folders: dict[tuple[str, str], set[str]] = {}
        for row in folder_rows:
            scope_key = (str(row[1]), str(row[2] or "shared"))
            existing_slug = str(row[4] or "").strip().lower()
            if existing_slug:
                used_folders.setdefault(scope_key, set()).add(existing_slug)
        for row in folder_rows:
            if str(row[4] or "").strip():
                continue
            scope_key = (str(row[1]), str(row[2] or "shared"))
            ws_used = used_folders.setdefault(scope_key, set())
            new_slug = _make_unique_backfill(
                str(row[3] or ""),
                ws_used,
                max_length=160,
                fallback="pasta",
            )
            bind.execute(
                sa.text("UPDATE storage_folders SET slug = :slug WHERE id = :fid"),
                {"slug": new_slug, "fid": row[0]},
            )

        person_rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, code, name, slug "
                "FROM pessoas_persons "
                "ORDER BY created_at ASC, id ASC"
            )
        ).fetchall()
        used_persons: dict[str, set[str]] = {}
        for row in person_rows:
            ws_key = str(row[1])
            existing_slug = str(row[4] or "").strip().lower()
            if existing_slug:
                used_persons.setdefault(ws_key, set()).add(existing_slug)
        for row in person_rows:
            if str(row[4] or "").strip():
                continue
            ws_key = str(row[1])
            ws_used = used_persons.setdefault(ws_key, set())
            code_num = row[2] or 1
            new_slug = _make_unique_backfill(
                str(row[3] or ""),
                ws_used,
                max_length=180,
                fallback=f"pessoa-{code_num}",
            )
            bind.execute(
                sa.text("UPDATE pessoas_persons SET slug = :slug WHERE id = :pid"),
                {"slug": new_slug, "pid": row[0]},
            )
    else:
        op.execute(
            sa.text(
                "UPDATE storage_folders "
                "SET slug = LOWER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')) "
                "WHERE slug IS NULL"
            )
        )
        op.execute(
            sa.text(
                "UPDATE pessoas_persons "
                "SET slug = LOWER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')) "
                "WHERE slug IS NULL"
            )
        )

    with op.batch_alter_table("storage_folders") as batch_op:
        batch_op.alter_column(
            "slug",
            existing_type=sa.String(length=160),
            nullable=False,
        )
        batch_op.create_unique_constraint(
            "uq_storage_folders_ws_scope_slug",
            ["workspace_id", "scope", "slug"],
        )

    with op.batch_alter_table("pessoas_persons") as batch_op:
        batch_op.alter_column(
            "slug",
            existing_type=sa.String(length=180),
            nullable=False,
        )
        batch_op.create_unique_constraint(
            "uq_pessoas_persons_ws_slug",
            ["workspace_id", "slug"],
        )


def downgrade() -> None:
    with op.batch_alter_table("pessoas_persons") as batch_op:
        batch_op.drop_constraint("uq_pessoas_persons_ws_slug", type_="unique")
    op.drop_index("ix_pessoas_persons_slug", table_name="pessoas_persons")
    with op.batch_alter_table("pessoas_persons") as batch_op:
        batch_op.drop_column("slug")

    with op.batch_alter_table("storage_folders") as batch_op:
        batch_op.drop_constraint("uq_storage_folders_ws_scope_slug", type_="unique")
    op.drop_index("ix_storage_folders_slug", table_name="storage_folders")
    with op.batch_alter_table("storage_folders") as batch_op:
        batch_op.drop_column("slug")
