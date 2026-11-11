"""Shorten Rede Pronta workspace slug to rdp and storage subfolders to meus/rede/short-mod.

Revision ID: 0036_ws_rdp_and_short_folder_slugs
Revises: 0035_shorten_ws_storage_paths
Create Date: 2026-11-11 09:36:00.000000
"""

from collections.abc import Sequence
import os
from pathlib import Path
import re
import shutil

import sqlalchemy as sa
from alembic import context, op

revision: str = "0036_ws_rdp_and_short_folder_slugs"
down_revision: str | None = "0035_shorten_ws_storage_paths"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PREFIX_RE = re.compile(
    r"^(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{8})_"
)

_SEG_MAP: dict[str, str] = {
    "personal": "meus",
    "meus": "meus",
    "shared": "rede",
    "rede": "rede",
    "module": "mod",
    "mod": "mod",
    "projects": "proj",
    "project": "proj",
    "proj": "proj",
    "dev_tasks": "ia",
    "dev_task": "ia",
    "ia": "ia",
    "knowledge": "rag",
    "knowledge_document": "rag",
    "rag": "rag",
    "tickets": "tkt",
    "ticket": "tkt",
    "tkt": "tkt",
    "suprimentos": "sup",
    "sup": "sup",
    "financas": "fin",
    "fin": "fin",
    "pessoas": "pes",
    "person": "pes",
    "pes": "pes",
    "whatsapp": "crm",
    "conversa": "crm",
    "crm": "crm",
    "tenant_branding": "empresa",
    "empresa": "empresa",
    "general": "geral",
    "geral": "geral",
}


def _shorten_seg(scope: str | None, entity_type: str | None, raw_seg: str) -> str:
    candidates = [
        (entity_type or "").strip().lower(),
        raw_seg.strip().lower(),
        (scope or "").strip().lower(),
    ]
    for cand in candidates:
        if not cand or cand == ".":
            continue
        if cand in _SEG_MAP:
            return _SEG_MAP[cand]
        if cand.startswith("tickets"):
            return "tkt"
        if cand.startswith("suprimentos"):
            return "sup"
        if cand.startswith("financas"):
            return "fin"
        if cand.startswith("conversa"):
            return "crm"
    cleaned = re.sub(r"[^a-z0-9_-]", "", (raw_seg or scope or "rede").strip().lower())[:12]
    return cleaned or "rede"


def _move_if_exists(root: Path, old_rel: str, new_rel: str) -> None:
    if not old_rel or not new_rel or old_rel == new_rel or not root.is_dir():
        return
    try:
        src = (root / old_rel).resolve()
        dst = (root / new_rel).resolve()
        if not src.is_relative_to(root) or not dst.is_relative_to(root):
            return
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                shutil.move(str(src), str(dst))
            else:
                src.unlink()
    except Exception:
        pass


def _prune_empty_dirs(target_dir: Path) -> None:
    if not target_dir.is_dir():
        return
    for dirpath, _dirnames, _filenames in os.walk(str(target_dir), topdown=False):
        p = Path(dirpath)
        if p == target_dir:
            continue
        try:
            if not any(p.iterdir()):
                p.rmdir()
        except Exception:
            pass


def upgrade() -> None:
    if context.is_offline_mode():
        op.execute(
            sa.text(
                "UPDATE workspaces SET slug = 'rdp' WHERE slug = 'rede-pronta' "
                "AND NOT EXISTS (SELECT 1 FROM workspaces WHERE slug = 'rdp')"
            )
        )
        return
    conn = op.get_bind()
    storage_root = Path(os.environ.get("STORAGE_LOCAL_DIR", "uploads")).resolve()

    rdp_exists = conn.execute(
        sa.text("SELECT 1 FROM workspaces WHERE slug = 'rdp' LIMIT 1")
    ).scalar()
    if not rdp_exists:
        conn.execute(
            sa.text("UPDATE workspaces SET slug = 'rdp' WHERE slug = 'rede-pronta'")
        )

    rows = conn.execute(
        sa.text(
            """
            SELECT sf.id, sf.workspace_id, sf.scope, sf.entity_type, sf.storage_path, sf.thumbnail_path, w.slug
            FROM stored_files sf
            LEFT JOIN workspaces w ON w.id = sf.workspace_id
            """
        )
    ).fetchall()

    for row in rows:
        file_id = row[0]
        workspace_id = row[1]
        scope = row[2]
        entity_type = row[3]
        old_path = (row[4] or "").strip().lstrip("/")
        old_thumb = (row[5] or "").strip().lstrip("/") if row[5] else None
        raw_slug = row[6]

        if not old_path:
            continue

        if not (old_path.startswith("ws/") or old_path.startswith("workspaces/")):
            continue

        parts = old_path.split("/", 2)
        if len(parts) < 3:
            continue

        safe_slug = (
            re.sub(r"[^a-zA-Z0-9_-]", "-", str(raw_slug).strip().lower()).strip("-")
            if raw_slug
            else ""
        )
        if not safe_slug:
            safe_slug = str(workspace_id or parts[1]).replace("-", "")[:8].lower()

        raw_parent = str(Path(parts[2]).parent)
        first_seg = raw_parent.split("/", 1)[0] if raw_parent and raw_parent != "." else ""
        short_seg = _shorten_seg(scope, entity_type, first_seg)

        short_file_id = str(file_id).replace("-", "")[:8].lower()
        old_name = Path(parts[2]).name
        clean_name = _PREFIX_RE.sub("", old_name) or old_name
        new_path = f"ws/{safe_slug}/{short_seg}/{short_file_id}_{clean_name}"

        if new_path != old_path:
            _move_if_exists(storage_root, old_path, new_path)
            new_thumb = f"{new_path}_thumb.webp" if old_thumb else None
            if old_thumb and new_thumb:
                _move_if_exists(storage_root, old_thumb, new_thumb)
            conn.execute(
                sa.text(
                    """
                    UPDATE stored_files
                    SET storage_path = :new_path,
                        thumbnail_path = :new_thumb
                    WHERE id = :file_id
                    """
                ),
                {
                    "new_path": new_path,
                    "new_thumb": new_thumb,
                    "file_id": file_id,
                },
            )

    _prune_empty_dirs(storage_root / "ws")
    _prune_empty_dirs(storage_root / "workspaces")


def downgrade() -> None:
    pass
