"""Migração Alembic 0069 — Slugs amigáveis no App Conversa (Favoritos, Contatos e Grupos).

Revision ID: 0069_add_conversa_slugs
Revises: 0068_add_core_slugs_storage_pessoas
Create Date: 2026-11-25 23:35:00.000000
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "0069_add_conversa_slugs"
down_revision: str | Sequence[str] | None = "0068_add_core_slugs_storage_pessoas"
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
        base = _clean_kebab(fallback, max_length=max_length) or "item"[:max_length]
    candidate = base
    suffix = 2
    while candidate.lower() in used:
        tag = f"-{suffix}"
        fb_prefix = _clean_kebab(fallback, max_length=max(1, max_length - len(tag))) or "i"
        prefix = base[: max(1, max_length - len(tag))].rstrip("-") or fb_prefix
        candidate = f"{prefix}{tag}"
        suffix += 1
    used.add(candidate.lower())
    return candidate


def upgrade() -> None:
    op.add_column("conversa_favorite_folders", sa.Column("slug", sa.String(length=140), nullable=True))
    op.create_index("ix_conversa_favorite_folders_slug", "conversa_favorite_folders", ["slug"], unique=False)

    op.add_column("conversa_contacts", sa.Column("slug", sa.String(length=180), nullable=True))
    op.create_index("ix_conversa_contacts_slug", "conversa_contacts", ["slug"], unique=False)

    op.add_column("conversa_whatsapp_groups", sa.Column("slug", sa.String(length=180), nullable=True))
    op.create_index("ix_conversa_whatsapp_groups_slug", "conversa_whatsapp_groups", ["slug"], unique=False)

    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))
    if is_online:
        # 1. conversa_favorite_folders
        folder_rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, name, slug "
                "FROM conversa_favorite_folders "
                "ORDER BY created_at ASC, id ASC"
            )
        ).fetchall()
        used_folders: dict[str, set[str]] = {}
        for row in folder_rows:
            existing = str(row[3] or "").strip().lower()
            if existing:
                used_folders.setdefault(str(row[1]), set()).add(existing)
        folder_updates: list[dict[str, Any]] = []
        for row in folder_rows:
            if str(row[3] or "").strip():
                continue
            ws_used = used_folders.setdefault(str(row[1]), set())
            new_slug = _make_unique_backfill(
                str(row[2] or ""),
                ws_used,
                max_length=140,
                fallback="pasta",
            )
            folder_updates.append({"slug": new_slug, "fid": row[0]})
        if folder_updates:
            bind.execute(
                sa.text("UPDATE conversa_favorite_folders SET slug = :slug WHERE id = :fid"),
                folder_updates,
            )

        # 2. conversa_contacts
        contact_rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, name, phone, wa_identity, slug "
                "FROM conversa_contacts "
                "ORDER BY created_at ASC, id ASC"
            )
        ).fetchall()
        used_contacts: dict[str, set[str]] = {}
        for row in contact_rows:
            existing = str(row[5] or "").strip().lower()
            if existing:
                used_contacts.setdefault(str(row[1]), set()).add(existing)
        contact_updates: list[dict[str, Any]] = []
        for row in contact_rows:
            if str(row[5] or "").strip():
                continue
            ws_used = used_contacts.setdefault(str(row[1]), set())
            raw_phone = str(row[3] or "").strip()
            raw_identity = str(row[4] or "").split("@", 1)[0].split(":", 1)[0].strip()
            fb = _clean_kebab(raw_phone, max_length=180) or _clean_kebab(raw_identity, max_length=180) or "contato"
            new_slug = _make_unique_backfill(
                str(row[2] or ""),
                ws_used,
                max_length=180,
                fallback=fb,
            )
            contact_updates.append({"slug": new_slug, "cid": row[0]})
        if contact_updates:
            bind.execute(
                sa.text("UPDATE conversa_contacts SET slug = :slug WHERE id = :cid"),
                contact_updates,
            )

        # 3. conversa_whatsapp_groups
        group_rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, subject, group_jid, slug "
                "FROM conversa_whatsapp_groups "
                "ORDER BY created_at ASC, id ASC"
            )
        ).fetchall()
        used_groups: dict[str, set[str]] = {}
        for row in group_rows:
            existing = str(row[4] or "").strip().lower()
            if existing:
                used_groups.setdefault(str(row[1]), set()).add(existing)
        group_updates: list[dict[str, Any]] = []
        for row in group_rows:
            if str(row[4] or "").strip():
                continue
            ws_used = used_groups.setdefault(str(row[1]), set())
            raw_subject = str(row[2] or "").strip()
            raw_jid = str(row[3] or "").strip()
            jid_prefix = raw_jid.split("@", 1)[0].strip()
            primary = raw_subject if raw_subject and raw_subject != raw_jid else ""
            fb = _clean_kebab(jid_prefix, max_length=180) or "grupo"
            new_slug = _make_unique_backfill(
                primary,
                ws_used,
                max_length=180,
                fallback=fb,
            )
            group_updates.append({"slug": new_slug, "gid": row[0]})
        if group_updates:
            bind.execute(
                sa.text("UPDATE conversa_whatsapp_groups SET slug = :slug WHERE id = :gid"),
                group_updates,
            )
    else:
        for table_name in (
            "conversa_favorite_folders",
            "conversa_contacts",
            "conversa_whatsapp_groups",
        ):
            op.execute(
                sa.text(
                    f"UPDATE {table_name} "
                    "SET slug = LOWER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')) "
                    "WHERE slug IS NULL"
                )
            )

    with op.batch_alter_table("conversa_favorite_folders") as batch_op:
        batch_op.alter_column("slug", existing_type=sa.String(length=140), nullable=False)
        batch_op.create_unique_constraint(
            "uq_conversa_fav_folders_ws_slug",
            ["workspace_id", "slug"],
        )

    with op.batch_alter_table("conversa_contacts") as batch_op:
        batch_op.alter_column("slug", existing_type=sa.String(length=180), nullable=False)
        batch_op.create_unique_constraint(
            "uq_conversa_contacts_ws_slug",
            ["workspace_id", "slug"],
        )

    with op.batch_alter_table("conversa_whatsapp_groups") as batch_op:
        batch_op.alter_column("slug", existing_type=sa.String(length=180), nullable=False)
        batch_op.create_unique_constraint(
            "uq_conversa_wa_groups_ws_slug",
            ["workspace_id", "slug"],
        )


def downgrade() -> None:
    with op.batch_alter_table("conversa_whatsapp_groups") as batch_op:
        batch_op.drop_constraint("uq_conversa_wa_groups_ws_slug", type_="unique")
    op.drop_index("ix_conversa_whatsapp_groups_slug", table_name="conversa_whatsapp_groups")
    with op.batch_alter_table("conversa_whatsapp_groups") as batch_op:
        batch_op.drop_column("slug")

    with op.batch_alter_table("conversa_contacts") as batch_op:
        batch_op.drop_constraint("uq_conversa_contacts_ws_slug", type_="unique")
    op.drop_index("ix_conversa_contacts_slug", table_name="conversa_contacts")
    with op.batch_alter_table("conversa_contacts") as batch_op:
        batch_op.drop_column("slug")

    with op.batch_alter_table("conversa_favorite_folders") as batch_op:
        batch_op.drop_constraint("uq_conversa_fav_folders_ws_slug", type_="unique")
    op.drop_index("ix_conversa_favorite_folders_slug", table_name="conversa_favorite_folders")
    with op.batch_alter_table("conversa_favorite_folders") as batch_op:
        batch_op.drop_column("slug")
