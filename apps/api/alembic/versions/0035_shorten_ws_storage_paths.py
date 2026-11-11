"""Shorten workspace storage paths to ws/<slug>/<segment>/<8chars>_<filename>.

Revision ID: 0035_shorten_ws_storage_paths
Revises: 0034_add_resolved_to_observer_reports
Create Date: 2026-11-11 09:15:00.000000
"""

from collections.abc import Sequence
import os
from pathlib import Path
import re
import shutil

import sqlalchemy as sa
from alembic import context, op

revision: str = "0035_shorten_ws_storage_paths"
down_revision: str | None = "0034_add_resolved_to_observer_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PREFIX_RE = re.compile(
    r"^(?:[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{8})_"
)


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
        try:
            if not any(p.iterdir()):
                p.rmdir()
        except Exception:
            pass


def upgrade() -> None:
    if context.is_offline_mode():
        return
    conn = op.get_bind()
    storage_root = Path(os.environ.get("STORAGE_LOCAL_DIR", "uploads")).resolve()

    rows = conn.execute(
        sa.text(
            """
            SELECT sf.id, sf.workspace_id, sf.uploaded_by_user_id, sf.storage_path, sf.thumbnail_path, w.slug
            FROM stored_files sf
            LEFT JOIN workspaces w ON w.id = sf.workspace_id
            """
        )
    ).fetchall()

    for row in rows:
        file_id = row[0]
        workspace_id = row[1]
        uploaded_by_user_id = row[2]
        old_path = (row[3] or "").strip().lstrip("/")
        old_thumb = (row[4] or "").strip().lstrip("/") if row[4] else None
        raw_slug = row[5]

        if not old_path:
            continue

        short_file_id = str(file_id).replace("-", "")[:8].lower()
        new_path = old_path

        if old_path.startswith("workspaces/"):
            parts = old_path.split("/", 2)
            if len(parts) == 3:
                safe_slug = (
                    re.sub(r"[^a-zA-Z0-9_-]", "-", str(raw_slug).strip().lower()).strip("-")
                    if raw_slug
                    else ""
                )
                if not safe_slug:
                    safe_slug = str(workspace_id or parts[1]).replace("-", "")[:8].lower()
                rest_parent = str(Path(parts[2]).parent)
                old_name = Path(parts[2]).name
                clean_name = _PREFIX_RE.sub("", old_name) or old_name
                new_name = f"{short_file_id}_{clean_name}"
                if rest_parent and rest_parent != ".":
                    new_path = f"ws/{safe_slug}/{rest_parent}/{new_name}"
                else:
                    new_path = f"ws/{safe_slug}/{new_name}"
        elif old_path.startswith("avatars/"):
            parts = old_path.split("/", 2)
            if len(parts) == 3:
                short_user = str(uploaded_by_user_id or parts[1]).replace("-", "")[:8].lower()
                old_name = Path(parts[2]).name
                clean_name = _PREFIX_RE.sub("", old_name) or old_name
                new_path = f"avatars/{short_user}/{short_file_id}_{clean_name}"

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

    _prune_empty_dirs(storage_root / "workspaces")


def downgrade() -> None:
    pass
