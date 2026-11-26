"""Migração Alembic 0070 — Slugs amigáveis curtos para contas Webmail.

Revision ID: 0070_add_webmail_slugs
Revises: 0069_add_conversa_slugs
Create Date: 2026-11-26 00:25:00.000000
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "0070_add_webmail_slugs"
down_revision: str | Sequence[str] | None = "0069_add_conversa_slugs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")


def _clean_kebab(raw: str | None, *, max_length: int) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = _MULTI_DASH_RE.sub("-", _NON_ALNUM_RE.sub("-", ascii_text).strip("-"))
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip("-")
    return cleaned


def _make_unique_backfill(
    raw_primary: str | None,
    used: set[str],
    *,
    max_length: int,
    fallback: str,
) -> str:
    base = _clean_kebab(raw_primary, max_length=max_length)
    if not base:
        base = _clean_kebab(fallback, max_length=max_length) or "conta"[:max_length]
    candidate = base
    suffix = 2
    while candidate.lower() in used:
        tag = f"-{suffix}"
        fb_prefix = _clean_kebab(fallback, max_length=max(1, max_length - len(tag))) or "c"
        prefix = base[: max(1, max_length - len(tag))].rstrip("-") or fb_prefix
        candidate = f"{prefix}{tag}"
        suffix += 1
    used.add(candidate.lower())
    return candidate


def upgrade() -> None:
    op.add_column("webmail_accounts", sa.Column("slug", sa.String(length=140), nullable=True))
    op.create_index("ix_webmail_accounts_slug", "webmail_accounts", ["slug"], unique=False)

    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))
    if is_online:
        account_rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, email_address, display_name, slug "
                "FROM webmail_accounts "
                "ORDER BY created_at ASC, id ASC"
            )
        ).fetchall()
        used_accounts: dict[str, set[str]] = {}
        for row in account_rows:
            existing = str(row[4] or "").strip().lower()
            if existing:
                used_accounts.setdefault(str(row[1]), set()).add(existing)

        updates: list[dict[str, Any]] = []
        for row in account_rows:
            if str(row[4] or "").strip():
                continue
            ws_used = used_accounts.setdefault(str(row[1]), set())
            email_val = str(row[2] or "").strip().lower()
            local_raw, _, domain_raw = email_val.partition("@")
            local_slug = _clean_kebab(local_raw, max_length=140)
            domain_slug = _clean_kebab(domain_raw, max_length=140)

            if local_slug and local_slug.lower() not in ws_used:
                ws_used.add(local_slug.lower())
                new_slug = local_slug
            elif local_slug and domain_slug:
                new_slug = _make_unique_backfill(
                    f"{local_slug}-{domain_slug}",
                    ws_used,
                    max_length=140,
                    fallback="conta",
                )
            else:
                new_slug = _make_unique_backfill(
                    local_slug or str(row[3] or ""),
                    ws_used,
                    max_length=140,
                    fallback="conta",
                )
            updates.append({"slug": new_slug, "aid": row[0]})

        if updates:
            bind.execute(
                sa.text("UPDATE webmail_accounts SET slug = :slug WHERE id = :aid"),
                updates,
            )
    else:
        op.execute(
            sa.text(
                "UPDATE webmail_accounts "
                "SET slug = LOWER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')) "
                "WHERE slug IS NULL"
            )
        )

    with op.batch_alter_table("webmail_accounts") as batch_op:
        batch_op.alter_column("slug", existing_type=sa.String(length=140), nullable=False)
        batch_op.create_unique_constraint(
            "uq_webmail_account_ws_slug",
            ["workspace_id", "slug"],
        )


def downgrade() -> None:
    with op.batch_alter_table("webmail_accounts") as batch_op:
        batch_op.drop_constraint("uq_webmail_account_ws_slug", type_="unique")
    op.drop_index("ix_webmail_accounts_slug", table_name="webmail_accounts")
    with op.batch_alter_table("webmail_accounts") as batch_op:
        batch_op.drop_column("slug")
