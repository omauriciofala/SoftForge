#!/usr/bin/env python3
"""
migrate_docs_etl.py
Migração ETL idempotente para o App Docs do SoftForge Framework:
  1. Lê estantes, livros (incluindo vínculos M:N), capítulos, páginas, tags e
     imagens do BookStack v26 ativo em Docker Swarm (`bookstack_app.*` +
     `bookstack-mariadb_db.*`) sem alterar ou interromper o BookStack.
  2. Força `visibility="internal"` e `is_public=False` em 100% do acervo BookStack.
  3. Popula a estante pública `SoftForge` -> livro `Manual do Desenvolvedor`
     (`visibility="public"`, `is_developer_manual=True`) a partir do snapshot
     versionado `tools/scripts/seed_data/developer_manual_pt_br.json` (33 páginas).

Uso:
  python3 tools/scripts/migrate_docs_etl.py --env dev --dry-run
  python3 tools/scripts/migrate_docs_etl.py --env dev
  python3 tools/scripts/migrate_docs_etl.py --env prod [--images-dir /caminho/uploads]
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import posixpath
import re
import subprocess
import sys
import tempfile
import unicodedata
import uuid
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SEED_DEV_MANUAL_PATH = ROOT_DIR / "tools" / "scripts" / "seed_data" / "developer_manual_pt_br.json"

RESERVED_DEV_MANUAL_SHELF_SLUG = "softforge"
RESERVED_DEV_MANUAL_BOOK_SLUG = "manual-do-desenvolvedor"

UPLOADS_PATH_RE = re.compile(r"(?:https?://[^/\s\"')]+)?(/uploads/images/[^\s\"')?#]+)", re.IGNORECASE)


def slugify_docs(raw: str, fallback: str = "item", max_len: int = 130) -> str:
    text = unicodedata.normalize("NFKD", (raw or "").strip())
    ascii_text = text.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:max_len].strip("-") or fallback


def allocate_unique_slug(
    desired: str,
    used: set[str],
    legacy_id: int | str,
    max_len: int = 130,
    fallback: str = "item",
) -> str:
    base = slugify_docs(desired, fallback=fallback, max_len=max_len)
    if base not in used:
        used.add(base)
        return base
    suffix = f"-{legacy_id}"
    trimmed = base[: max(8, max_len - len(suffix))].strip("-")
    candidate = f"{trimmed}{suffix}"
    n = 2
    while candidate in used:
        extra = f"-{legacy_id}-{n}"
        trimmed = base[: max(8, max_len - len(extra))].strip("-")
        candidate = f"{trimmed}{extra}"
        n += 1
    used.add(candidate)
    return candidate


class _BookStackHtmlToMarkdown(HTMLParser):
    """Converte HTML TinyMCE/WYSIWYG do BookStack para Markdown limpo (CommonMark + GFM + Callouts)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.list_stack: list[tuple[str, int]] = []
        self.in_pre = False
        self.pre_lang = ""
        self.pre_buf: list[str] = []
        self.in_code = False
        self.code_buf: list[str] = []
        self.link_stack: list[tuple[str, list[str]]] = []
        self.blockquote_depth = 0
        self.callout_kind: str | None = None
        self.callout_buf: list[str] = []
        self.heading_level: int | None = None
        self.heading_buf: list[str] = []
        self.in_table = False
        self.table_rows: list[tuple[bool, list[str]]] = []
        self.current_row: list[str] | None = None
        self.current_row_is_header = False
        self.in_cell = False
        self.cell_buf: list[str] = []
        self.image_srcs: list[tuple[str, str]] = []
        self.ignore_depth = 0
        self.li_depth = 0

    def _emit(self, text: str) -> None:
        if self.ignore_depth > 0:
            return
        if self.in_pre:
            self.pre_buf.append(text)
        elif self.in_code:
            self.code_buf.append(text)
        elif self.heading_level is not None:
            self.heading_buf.append(text)
        elif self.callout_kind is not None:
            self.callout_buf.append(text)
        elif self.in_cell:
            self.cell_buf.append(text)
        elif self.link_stack:
            self.link_stack[-1][1].append(text)
        else:
            self.out.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in ("script", "style", "svg"):
            self.ignore_depth += 1
            return
        if self.ignore_depth > 0:
            return

        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading_level = int(t[1])
            self.heading_buf = []
            return

        if t == "p":
            cls = attr_map.get("class", "").lower()
            if "callout" in cls:
                kind = "NOTE"
                if "danger" in cls or "error" in cls:
                    kind = "CAUTION"
                elif "warning" in cls:
                    kind = "WARNING"
                elif "success" in cls or "tip" in cls:
                    kind = "TIP"
                self.callout_kind = kind
                self.callout_buf = []
                return
            if self.li_depth == 0 and not self.in_cell and self.callout_kind is None:
                self._emit("\n\n")
            return

        if t == "br":
            if self.in_cell:
                self._emit(" ")
            elif self.callout_kind is not None:
                self._emit("\n")
            else:
                self._emit("  \n")
            return

        if t == "hr":
            self._emit("\n\n---\n\n")
            return

        if t == "pre":
            cls = attr_map.get("class", "")
            m = re.search(r"language-([a-z0-9_+-]+)", cls, re.IGNORECASE)
            self.in_pre = True
            self.pre_lang = m.group(1).lower() if m else ""
            self.pre_buf = []
            return

        if t == "code":
            if self.in_pre:
                cls = attr_map.get("class", "")
                m = re.search(r"language-([a-z0-9_+-]+)", cls, re.IGNORECASE)
                if m and not self.pre_lang:
                    self.pre_lang = m.group(1).lower()
            else:
                self.in_code = True
                self.code_buf = []
            return

        if t in ("strong", "b"):
            self._emit("**")
            return
        if t in ("em", "i"):
            self._emit("*")
            return
        if t in ("s", "del", "strike"):
            self._emit("~~")
            return

        if t == "a":
            href = attr_map.get("href", "").strip()
            self.link_stack.append((href, []))
            return

        if t == "img":
            src = attr_map.get("src", "").strip()
            alt = (attr_map.get("alt", "") or "imagem").strip()
            if src:
                self.image_srcs.append((src, alt))
                self._emit(f"![{alt}]({src})")
            return

        if t == "blockquote":
            self.blockquote_depth += 1
            self._emit("\n\n> ")
            return

        if t == "ul":
            self.list_stack.append(("ul", 0))
            if len(self.list_stack) == 1:
                self._emit("\n")
            return

        if t == "ol":
            self.list_stack.append(("ol", 0))
            if len(self.list_stack) == 1:
                self._emit("\n")
            return

        if t == "li":
            self.li_depth += 1
            indent = "  " * max(0, len(self.list_stack) - 1)
            if self.list_stack:
                kind, count = self.list_stack[-1]
                count += 1
                self.list_stack[-1] = (kind, count)
                marker = f"{count}. " if kind == "ol" else "- "
            else:
                marker = "- "
            self._emit(f"\n{indent}{marker}")
            return

        if t == "input" and attr_map.get("type", "").lower() == "checkbox":
            checked = "checked" in attr_map
            self._emit("[x] " if checked else "[ ] ")
            return

        if t == "table":
            self.in_table = True
            self.table_rows = []
            return
        if t == "tr" and self.in_table:
            self.current_row = []
            self.current_row_is_header = False
            return
        if t in ("th", "td") and self.in_table:
            if t == "th":
                self.current_row_is_header = True
            self.in_cell = True
            self.cell_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "svg"):
            if self.ignore_depth > 0:
                self.ignore_depth -= 1
            return
        if self.ignore_depth > 0:
            return

        if t in ("h1", "h2", "h3", "h4", "h5", "h6") and self.heading_level is not None:
            level = self.heading_level
            text = re.sub(r"\s+", " ", "".join(self.heading_buf)).strip()
            self.heading_level = None
            self.heading_buf = []
            if text:
                self._emit(f"\n\n{'#' * level} {text}\n\n")
            return

        if t == "p":
            if self.callout_kind is not None:
                kind = self.callout_kind
                raw_txt = "".join(self.callout_buf).replace("\xa0", " ").strip()
                self.callout_kind = None
                self.callout_buf = []
                if raw_txt:
                    lines = [ln.strip() for ln in raw_txt.splitlines() if ln.strip()]
                    quoted = "\n".join(f"> {ln}" for ln in lines)
                    self._emit(f"\n\n> [!{kind}]\n{quoted}\n\n")
                return
            if self.li_depth == 0 and not self.in_cell:
                self._emit("\n\n")
            else:
                self._emit(" ")
            return

        if t == "pre":
            code_txt = "".join(self.pre_buf).replace("\xa0", " ").strip("\n")
            lang = self.pre_lang
            self.in_pre = False
            self.pre_lang = ""
            self.pre_buf = []
            self._emit(f"\n\n```{lang}\n{code_txt}\n```\n\n")
            return

        if t == "code":
            if not self.in_pre and self.in_code:
                code_txt = "".join(self.code_buf).replace("\xa0", " ")
                self.in_code = False
                self.code_buf = []
                self._emit(f"`{code_txt}`")
            return

        if t in ("strong", "b"):
            self._emit("**")
            return
        if t in ("em", "i"):
            self._emit("*")
            return
        if t in ("s", "del", "strike"):
            self._emit("~~")
            return

        if t == "a" and self.link_stack:
            href, label_parts = self.link_stack.pop()
            label = re.sub(r"\s+", " ", "".join(label_parts)).strip() or href
            self._emit(f"[{label}]({href})" if href else label)
            return

        if t == "blockquote":
            if self.blockquote_depth > 0:
                self.blockquote_depth -= 1
            self._emit("\n\n")
            return

        if t in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            if not self.list_stack:
                self._emit("\n\n")
            return

        if t == "li":
            if self.li_depth > 0:
                self.li_depth -= 1
            return

        if t in ("th", "td") and self.in_table and self.in_cell:
            cell_txt = re.sub(r"\s+", " ", "".join(self.cell_buf).replace("\xa0", " ")).strip()
            cell_txt = cell_txt.replace("|", "\\|")
            self.in_cell = False
            self.cell_buf = []
            if self.current_row is not None:
                self.current_row.append(cell_txt)
            return

        if t == "tr" and self.in_table and self.current_row is not None:
            if any(c for c in self.current_row):
                self.table_rows.append((self.current_row_is_header, self.current_row))
            self.current_row = None
            return

        if t == "table" and self.in_table:
            rows = self.table_rows
            self.in_table = False
            self.table_rows = []
            if rows:
                col_count = max(len(r[1]) for r in rows)
                md_lines: list[str] = []
                for idx, (_is_hdr, cells) in enumerate(rows):
                    padded = cells + [""] * (col_count - len(cells))
                    md_lines.append("| " + " | ".join(padded) + " |")
                    if idx == 0:
                        md_lines.append("| " + " | ".join(["---"] * col_count) + " |")
                self._emit("\n\n" + "\n".join(md_lines) + "\n\n")
            return

    def handle_data(self, data: str) -> None:
        if self.ignore_depth > 0:
            return
        if self.in_pre:
            self._emit(data)
        else:
            clean = data.replace("\xa0", " ")
            if not self.in_code:
                clean = re.sub(r"[ \t\r\n]+", " ", clean)
            self._emit(clean)

    def to_markdown(self) -> str:
        raw = "".join(self.out)
        lines = [ln.rstrip() for ln in raw.splitlines()]
        joined = "\n".join(lines)
        joined = re.sub(r"\n{3,}", "\n\n", joined).strip()
        return html.unescape(joined)


def convert_html_to_markdown(raw_html: str) -> str:
    if not (raw_html or "").strip():
        return ""
    parser = _BookStackHtmlToMarkdown()
    parser.feed(raw_html)
    parser.close()
    return parser.to_markdown()


def extract_plain_summary(content_md: str, fallback: str = "") -> str:
    for line in (content_md or "").splitlines():
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("```") or st.startswith("---"):
            continue
        if st.startswith("> [!"):
            continue
        clean = st.lstrip(">").strip()
        clean = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", clean)
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean)
        clean = re.sub(r"[`*_~]+", "", clean).strip()
        if clean:
            return clean[:220]
    return (fallback or "")[:220]


def _find_container_by_prefix(prefix: str) -> str:
    out = subprocess.check_output(
        ["docker", "ps", "--filter", f"name={prefix}", "--format", "{{.Names}}"],
        text=True,
    )
    names = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not names:
        raise RuntimeError(f"Container ativo não encontrado para prefixo '{prefix}'.")
    return names[0]


def _mariadb_query_json_rows(
    db_container: str,
    db_user: str,
    db_pass: str,
    db_name: str,
    sql: str,
) -> list[dict[str, Any]]:
    out = subprocess.check_output(
        [
            "docker",
            "exec",
            "-e",
            f"MYSQL_PWD={db_pass}",
            "-i",
            db_container,
            "mariadb",
            "--batch",
            "--raw",
            "--skip-column-names",
            "--default-character-set=utf8mb4",
            f"-u{db_user}",
            db_name,
            "-e",
            sql,
        ],
        text=True,
    )
    rows: list[dict[str, Any]] = []
    for line in out.splitlines():
        st = line.strip()
        if st:
            rows.append(json.loads(st))
    return rows


def _index_local_images_dir(images_dir: Path | None) -> dict[str, Path]:
    index: dict[str, Path] = {}
    if not images_dir or not images_dir.is_dir():
        return index
    for p in images_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(images_dir).as_posix()
        index[rel] = p
        index[p.name] = p
    return index


def _list_bookstack_container_files(app_container: str) -> dict[str, str]:
    out = subprocess.check_output(
        [
            "docker",
            "exec",
            app_container,
            "sh",
            "-c",
            "find /config/www/images /config/www/uploads -type f 2>/dev/null || true",
        ],
        text=True,
    )
    mapping: dict[str, str] = {}
    for line in out.splitlines():
        fp = line.strip()
        if not fp:
            continue
        for marker in ("/config/www/images/", "/config/www/uploads/images/", "/config/www/uploads/"):
            if fp.startswith(marker):
                sub = fp[len(marker) :]
                mapping[sub] = fp
                break
        mapping[posixpath.basename(fp)] = fp
    return mapping


def _resolve_image_bytes(
    img_path: str,
    app_container: str,
    container_files: dict[str, str],
    local_index: dict[str, Path],
) -> bytes | None:
    clean = (img_path or "").strip()
    sub_rel = clean
    if "/uploads/images/" in clean:
        sub_rel = clean.split("/uploads/images/", 1)[1]
    sub_rel = sub_rel.lstrip("/")
    bname = posixpath.basename(sub_rel)

    # 1. Diretório local explícito (--images-dir)
    for key in (sub_rel, f"images/{sub_rel}", f"uploads/images/{sub_rel}", bname):
        if key in local_index:
            return local_index[key].read_bytes()

    # 2. Container bookstack_app
    for key in (sub_rel, f"images/{sub_rel}", bname):
        if key in container_files:
            cpath = container_files[key]
            return subprocess.check_output(["docker", "exec", app_container, "cat", cpath])

    return None


def extract_bookstack_bundle(images_dir: Path | None = None) -> dict[str, Any]:
    app_container = _find_container_by_prefix("bookstack_app")
    db_container = _find_container_by_prefix("bookstack-mariadb")

    env_lines = subprocess.check_output(
        ["docker", "inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", app_container],
        text=True,
    ).splitlines()
    env = dict(line.split("=", 1) for line in env_lines if "=" in line)
    db_name = env["DB_DATABASE"]
    db_user = env["DB_USERNAME"]
    db_pass = env["DB_PASSWORD"]

    shelves_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'id', e.id,
          'name', e.name,
          'slug', e.slug,
          'priority', COALESCE(e.priority, 0),
          'description', COALESCE(ec.description, ''),
          'image_id', ec.image_id
        )
        FROM entities e
        LEFT JOIN entity_container_data ec ON ec.entity_id = e.id AND ec.entity_type = 'bookshelf'
        WHERE e.type = 'bookshelf' AND e.deleted_at IS NULL
        ORDER BY COALESCE(e.priority, 999999), e.id
        """,
    )

    books_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'id', e.id,
          'name', e.name,
          'slug', e.slug,
          'priority', COALESCE(e.priority, 0),
          'description', COALESCE(ec.description, ''),
          'image_id', ec.image_id
        )
        FROM entities e
        LEFT JOIN entity_container_data ec ON ec.entity_id = e.id AND ec.entity_type = 'book'
        WHERE e.type = 'book' AND e.deleted_at IS NULL
        ORDER BY COALESCE(e.priority, 999999), e.id
        """,
    )

    shelf_book_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'bookshelf_id', bb.bookshelf_id,
          'book_id', bb.book_id,
          'order', bb.`order`
        )
        FROM bookshelves_books bb
        JOIN entities s ON s.id = bb.bookshelf_id AND s.type = 'bookshelf' AND s.deleted_at IS NULL
        JOIN entities b ON b.id = bb.book_id AND b.type = 'book' AND b.deleted_at IS NULL
        ORDER BY bb.bookshelf_id, bb.`order`, bb.book_id
        """,
    )

    chapters_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'id', e.id,
          'book_id', e.book_id,
          'name', e.name,
          'slug', e.slug,
          'priority', COALESCE(e.priority, 0),
          'description', COALESCE(ec.description, '')
        )
        FROM entities e
        LEFT JOIN entity_container_data ec ON ec.entity_id = e.id AND ec.entity_type = 'chapter'
        WHERE e.type = 'chapter' AND e.deleted_at IS NULL
        ORDER BY e.book_id, COALESCE(e.priority, 999999), e.id
        """,
    )

    pages_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'id', e.id,
          'book_id', e.book_id,
          'chapter_id', e.chapter_id,
          'name', e.name,
          'slug', e.slug,
          'priority', COALESCE(e.priority, 0),
          'draft', ep.draft,
          'editor', COALESCE(ep.editor, ''),
          'html', COALESCE(ep.html, ''),
          'markdown', COALESCE(ep.markdown, '')
        )
        FROM entities e
        JOIN entity_page_data ep ON ep.page_id = e.id
        WHERE e.type = 'page' AND e.deleted_at IS NULL
        ORDER BY e.book_id, COALESCE(e.chapter_id, 0), COALESCE(e.priority, 999999), e.id
        """,
    )

    images_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'id', id,
          'name', name,
          'url', url,
          'path', path,
          'type', type,
          'uploaded_to', uploaded_to
        )
        FROM images
        WHERE type IN ('cover_book', 'cover_bookshelf', 'gallery', 'drawio')
        ORDER BY id
        """,
    )

    tags_rows = _mariadb_query_json_rows(
        db_container,
        db_user,
        db_pass,
        db_name,
        """
        SELECT JSON_OBJECT(
          'entity_id', entity_id,
          'entity_type', entity_type,
          'name', name,
          'value', COALESCE(value, '')
        )
        FROM tags
        ORDER BY `order`, id
        """,
    )

    # Indexar tags por (entity_type, entity_id)
    tags_map: dict[tuple[str, int], list[str]] = {}
    for tg in tags_rows:
        et = str(tg.get("entity_type") or "").lower()
        eid = int(tg["entity_id"])
        name = str(tg.get("name") or "").strip()
        val = str(tg.get("value") or "").strip()
        label = f"{name}:{val}" if (name and val) else name
        if label:
            tags_map.setdefault((et, eid), []).append(label[:50])

    # Resolver imagens físicas
    local_index = _index_local_images_dir(images_dir)
    container_files = _list_bookstack_container_files(app_container)

    images_payload: list[dict[str, Any]] = []
    img_by_subpath: dict[str, dict[str, Any]] = {}
    img_by_id: dict[int, dict[str, Any]] = {}
    images_found = 0
    images_missing: list[dict[str, Any]] = []

    for img in images_rows:
        img_id = int(img["id"])
        img_path = str(img.get("path") or "")
        sub_rel = img_path.split("/uploads/images/", 1)[1].lstrip("/") if "/uploads/images/" in img_path else img_path.lstrip("/")
        bname = posixpath.basename(sub_rel) or f"bookstack-{img_id}.png"
        raw_bytes = _resolve_image_bytes(img_path, app_container, container_files, local_index)
        mime, _ = mimetypes.guess_type(bname)
        entry: dict[str, Any] = {
            "id": img_id,
            "name": str(img.get("name") or bname),
            "path": img_path,
            "sub_rel": sub_rel,
            "filename": bname,
            "content_type": mime or "application/octet-stream",
            "type": str(img.get("type") or "gallery"),
            "available": raw_bytes is not None,
            "data_b64": base64.b64encode(raw_bytes).decode("ascii") if raw_bytes is not None else None,
        }
        images_payload.append(entry)
        img_by_id[img_id] = entry
        if sub_rel:
            img_by_subpath[sub_rel] = entry
        if bname:
            img_by_subpath[bname] = entry
        if raw_bytes is not None:
            images_found += 1
        else:
            images_missing.append({"id": img_id, "name": entry["name"], "path": img_path, "type": entry["type"]})

    # Alocar slugs determinísticos sem colisões (preservando 'softforge' e 'manual-do-desenvolvedor')
    used_shelf_slugs: set[str] = {RESERVED_DEV_MANUAL_SHELF_SLUG}
    used_book_slugs: set[str] = {RESERVED_DEV_MANUAL_BOOK_SLUG}
    used_chapter_slugs: dict[int, set[str]] = {}
    used_page_slugs: dict[int, set[str]] = {}

    shelves_out: list[dict[str, Any]] = []
    for idx, sh in enumerate(shelves_rows, start=1):
        sid = int(sh["id"])
        slug = allocate_unique_slug(sh.get("slug") or sh["name"], used_shelf_slugs, sid, max_len=130)
        shelves_out.append({
            "legacy_id": sid,
            "slug": slug,
            "name": str(sh["name"])[:200],
            "description": str(sh.get("description") or "").strip(),
            "image_id": int(sh["image_id"]) if sh.get("image_id") else None,
            "sort_order": int(sh.get("priority") or idx),
            "tags": tags_map.get(("bookshelf", sid), []),
        })

    books_out: list[dict[str, Any]] = []
    for idx, bk in enumerate(books_rows, start=1):
        bid = int(bk["id"])
        slug = allocate_unique_slug(bk.get("slug") or bk["name"], used_book_slugs, bid, max_len=130)
        books_out.append({
            "legacy_id": bid,
            "slug": slug,
            "name": str(bk["name"])[:200],
            "description": str(bk.get("description") or "").strip(),
            "image_id": int(bk["image_id"]) if bk.get("image_id") else None,
            "sort_order": int(bk.get("priority") or idx),
            "tags": tags_map.get(("book", bid), []),
        })

    chapters_out: list[dict[str, Any]] = []
    for idx, ch in enumerate(chapters_rows, start=1):
        cid = int(ch["id"])
        bid = int(ch["book_id"])
        used_ch = used_chapter_slugs.setdefault(bid, set())
        slug = allocate_unique_slug(ch.get("slug") or ch["name"], used_ch, cid, max_len=130)
        chapters_out.append({
            "legacy_id": cid,
            "book_legacy_id": bid,
            "slug": slug,
            "name": str(ch["name"])[:200],
            "description": str(ch.get("description") or "").strip(),
            "sort_order": int(ch.get("priority") or idx),
            "tags": tags_map.get(("chapter", cid), []),
        })

    pages_out: list[dict[str, Any]] = []
    pages_with_missing_media = 0
    for idx, pg in enumerate(pages_rows, start=1):
        pid = int(pg["id"])
        bid = int(pg["book_id"])
        cid = int(pg["chapter_id"]) if pg.get("chapter_id") else None
        used_pg = used_page_slugs.setdefault(bid, set())
        slug = allocate_unique_slug(pg.get("slug") or pg["name"], used_pg, pid, max_len=150)

        raw_md = str(pg.get("markdown") or "").strip()
        raw_html = str(pg.get("html") or "").strip()
        md = raw_md if raw_md else convert_html_to_markdown(raw_html)
        if not md:
            md = f"# {pg['name']}\n\n*(Página sem conteúdo textual no BookStack de origem.)*"

        # Identificar imagens referenciadas nessa página que não existem fisicamente em disco
        missing_refs_here: list[str] = []
        for m in UPLOADS_PATH_RE.finditer(md):
            rel_url = m.group(1)
            sub = rel_url.split("/uploads/images/", 1)[-1].lstrip("/")
            base_no_scaled = re.sub(r"^(?:scaled-\d+-|thumbs-)", "", posixpath.basename(sub))
            img_rec = img_by_subpath.get(sub) or img_by_subpath.get(posixpath.basename(sub)) or img_by_subpath.get(base_no_scaled)
            if img_rec is None or not img_rec.get("available"):
                if rel_url not in missing_refs_here:
                    missing_refs_here.append(rel_url)

        if missing_refs_here:
            pages_with_missing_media += 1
            refs_fmt = ", ".join(f"`{r}`" for r in missing_refs_here)
            note = (
                "\n\n> [!NOTE]\n"
                f"> Mídia legada do BookStack indisponível no volume local desde a restauração de 2026-11-21 ({refs_fmt}). "
                "Reenvie pelo Hub **Arquivos** ou reexecute `migrate_docs_etl.py --images-dir <pasta>` quando disponível."
            )
            if "Mídia legada do BookStack indisponível no volume local" not in md:
                md = md.rstrip() + note

        pages_out.append({
            "legacy_id": pid,
            "book_legacy_id": bid,
            "chapter_legacy_id": cid,
            "slug": slug,
            "title": str(pg["name"])[:240],
            "summary": extract_plain_summary(md, fallback=str(pg["name"])),
            "content_md": md,
            "status": "draft" if int(pg.get("draft") or 0) == 1 else "published",
            "sort_order": int(pg.get("priority") or idx),
            "tags": tags_map.get(("page", pid), []),
        })

    return {
        "shelves": shelves_out,
        "books": books_out,
        "shelf_books": [
            {
                "bookshelf_id": int(lk["bookshelf_id"]),
                "book_id": int(lk["book_id"]),
                "sort_order": int(lk.get("order") or 0),
            }
            for lk in shelf_book_rows
        ],
        "chapters": chapters_out,
        "pages": pages_out,
        "images": images_payload,
        "stats": {
            "shelves": len(shelves_out),
            "books": len(books_out),
            "shelf_books": len(shelf_book_rows),
            "chapters": len(chapters_out),
            "pages": len(pages_out),
            "draft_pages": sum(1 for p in pages_out if p["status"] == "draft"),
            "images_total": len(images_payload),
            "images_found_on_disk": images_found,
            "images_missing_on_disk": len(images_missing),
            "pages_with_missing_media_note": pages_with_missing_media,
        },
    }


LOADER_SCRIPT = r'''
import asyncio
import base64
import json
import re
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from src.core.database import AsyncSessionLocal, discover_and_import_models
from src.slices.docs.models import (
    DocsBook,
    DocsChapter,
    DocsPage,
    DocsPageRevision,
    DocsShelf,
    DocsShelfBook,
)
from src.slices.docs.service import extract_markdown_headings
from src.slices.storage.service import upload_workspace_file
from src.slices.workspaces.models import Workspace


def det_uuid(namespace_key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, namespace_key)


async def run_load(bundle_path: str, source: str, dry_run: bool) -> None:
    payload = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
    discover_and_import_models()

    async with AsyncSessionLocal() as session:
        ws = (await session.execute(select(Workspace).order_by(Workspace.created_at.asc()).limit(1))).scalar_one_or_none()
        if not ws:
            raise RuntimeError("Nenhum workspace encontrado no banco SoftForge.")
        ws_id = ws.id
        owner_id = ws.owner_id
        now = datetime.now(UTC)

        summary = {
            "workspace_id": str(ws_id),
            "workspace_slug": ws.slug,
            "dry_run": dry_run,
            "bookstack": {
                "shelves_upserted": 0,
                "books_upserted": 0,
                "shelf_books_upserted": 0,
                "chapters_upserted": 0,
                "pages_upserted": 0,
                "images_uploaded": 0,
                "images_missing_on_disk": 0,
            },
            "dev_manual": {
                "shelves_upserted": 0,
                "books_upserted": 0,
                "chapters_upserted": 0,
                "pages_upserted": 0,
            },
        }

        if dry_run:
            bs = payload.get("bookstack") or {}
            dm = payload.get("dev_manual") or {}
            if bs:
                summary["bookstack"].update({
                    "shelves_upserted": len(bs.get("shelves", [])),
                    "books_upserted": len(bs.get("books", [])),
                    "shelf_books_upserted": len(bs.get("shelf_books", [])),
                    "chapters_upserted": len(bs.get("chapters", [])),
                    "pages_upserted": len(bs.get("pages", [])),
                    "images_uploaded": bs.get("stats", {}).get("images_found_on_disk", 0),
                    "images_missing_on_disk": bs.get("stats", {}).get("images_missing_on_disk", 0),
                })
            if dm:
                summary["dev_manual"].update({
                    "shelves_upserted": 1,
                    "books_upserted": 1,
                    "chapters_upserted": len(dm.get("chapters", [])),
                    "pages_upserted": len(dm.get("pages", [])),
                })
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return

        # =====================================================================
        # 1. BookStack (100% visibility="internal", StoredFile is_public=False)
        # =====================================================================
        bs = payload.get("bookstack")
        if source in ("all", "bookstack") and bs:
            uploaded_by_img_id: dict[int, uuid.UUID] = {}
            url_rewrites: dict[str, str] = {}

            for img in bs.get("images", []):
                if not img.get("available") or not img.get("data_b64"):
                    summary["bookstack"]["images_missing_on_disk"] += 1
                    continue
                raw_bytes = base64.b64decode(img["data_b64"])
                sf = await upload_workspace_file(
                    session=session,
                    workspace_id=ws_id,
                    user_id=owner_id,
                    filename=img["filename"],
                    content_type=img["content_type"],
                    data=raw_bytes,
                    is_public=False,
                    entity_type="docs",
                    entity_id=f"bookstack:{img['id']}",
                    category="bookstack_migration",
                    description=f"BookStack imagem #{img['id']} ({img['name']})",
                    deduplicate_module_checksum=True,
                )
                uploaded_by_img_id[int(img["id"])] = sf.id
                dl_url = f"/api/v1/storage/files/{sf.id}/download"
                if img.get("sub_rel"):
                    url_rewrites[img["sub_rel"]] = dl_url
                if img.get("filename"):
                    url_rewrites[img["filename"]] = dl_url
                summary["bookstack"]["images_uploaded"] += 1

            shelf_uuid_by_legacy: dict[int, uuid.UUID] = {}
            for sh in bs.get("shelves", []):
                lid = int(sh["legacy_id"])
                sid = det_uuid(f"softforge:bookstack:shelf:{lid}")
                existing = (await session.execute(
                    select(DocsShelf).where(
                        (DocsShelf.id == sid) | ((DocsShelf.workspace_id == ws_id) & (DocsShelf.slug == sh["slug"]))
                    ).limit(1)
                )).scalar_one_or_none()
                cover_id = uploaded_by_img_id.get(sh["image_id"]) if sh.get("image_id") else None
                if existing is None:
                    existing = DocsShelf(
                        id=sid,
                        workspace_id=ws_id,
                        slug=sh["slug"],
                        name=sh["name"],
                        description=sh["description"],
                        cover_file_id=cover_id,
                        visibility="internal",
                        sort_order=sh["sort_order"],
                        tags=sh["tags"],
                        is_active=True,
                        created_by_id=owner_id,
                    )
                    session.add(existing)
                else:
                    existing.name = sh["name"]
                    existing.description = sh["description"]
                    if cover_id is not None:
                        existing.cover_file_id = cover_id
                    existing.visibility = "internal"
                    existing.sort_order = sh["sort_order"]
                    existing.tags = sh["tags"]
                    existing.is_active = True
                await session.flush()
                shelf_uuid_by_legacy[lid] = existing.id
                summary["bookstack"]["shelves_upserted"] += 1

            book_uuid_by_legacy: dict[int, uuid.UUID] = {}
            for bk in bs.get("books", []):
                lid = int(bk["legacy_id"])
                bid = det_uuid(f"softforge:bookstack:book:{lid}")
                existing = (await session.execute(
                    select(DocsBook).where(
                        (DocsBook.id == bid) | ((DocsBook.workspace_id == ws_id) & (DocsBook.slug == bk["slug"]))
                    ).limit(1)
                )).scalar_one_or_none()
                cover_id = uploaded_by_img_id.get(bk["image_id"]) if bk.get("image_id") else None
                if existing is None:
                    existing = DocsBook(
                        id=bid,
                        workspace_id=ws_id,
                        slug=bk["slug"],
                        name=bk["name"],
                        description=bk["description"],
                        cover_file_id=cover_id,
                        visibility="internal",
                        is_developer_manual=False,
                        sort_order=bk["sort_order"],
                        tags=bk["tags"],
                        is_active=True,
                        created_by_id=owner_id,
                    )
                    session.add(existing)
                else:
                    existing.name = bk["name"]
                    existing.description = bk["description"]
                    if cover_id is not None:
                        existing.cover_file_id = cover_id
                    existing.visibility = "internal"
                    existing.is_developer_manual = False
                    existing.sort_order = bk["sort_order"]
                    existing.tags = bk["tags"]
                    existing.is_active = True
                await session.flush()
                book_uuid_by_legacy[lid] = existing.id
                summary["bookstack"]["books_upserted"] += 1

            for lk in bs.get("shelf_books", []):
                s_uuid = shelf_uuid_by_legacy.get(int(lk["bookshelf_id"]))
                b_uuid = book_uuid_by_legacy.get(int(lk["book_id"]))
                if not s_uuid or not b_uuid:
                    continue
                pair = (await session.execute(
                    select(DocsShelfBook).where(DocsShelfBook.shelf_id == s_uuid, DocsShelfBook.book_id == b_uuid).limit(1)
                )).scalar_one_or_none()
                if pair is None:
                    session.add(DocsShelfBook(
                        id=det_uuid(f"softforge:bookstack:shelf_book:{lk['bookshelf_id']}:{lk['book_id']}"),
                        shelf_id=s_uuid,
                        book_id=b_uuid,
                        sort_order=lk["sort_order"],
                    ))
                else:
                    pair.sort_order = lk["sort_order"]
                summary["bookstack"]["shelf_books_upserted"] += 1
            await session.flush()

            chapter_uuid_by_legacy: dict[int, uuid.UUID] = {}
            for ch in bs.get("chapters", []):
                lid = int(ch["legacy_id"])
                b_uuid = book_uuid_by_legacy.get(int(ch["book_legacy_id"]))
                if not b_uuid:
                    continue
                cid = det_uuid(f"softforge:bookstack:chapter:{lid}")
                existing = (await session.execute(
                    select(DocsChapter).where(
                        (DocsChapter.id == cid) | ((DocsChapter.book_id == b_uuid) & (DocsChapter.slug == ch["slug"]))
                    ).limit(1)
                )).scalar_one_or_none()
                if existing is None:
                    existing = DocsChapter(
                        id=cid,
                        workspace_id=ws_id,
                        book_id=b_uuid,
                        slug=ch["slug"],
                        name=ch["name"],
                        description=ch["description"],
                        sort_order=ch["sort_order"],
                        tags=ch["tags"],
                        created_by_id=owner_id,
                    )
                    session.add(existing)
                else:
                    existing.name = ch["name"]
                    existing.description = ch["description"]
                    existing.sort_order = ch["sort_order"]
                    existing.tags = ch["tags"]
                await session.flush()
                chapter_uuid_by_legacy[lid] = existing.id
                summary["bookstack"]["chapters_upserted"] += 1

            uploads_re = re.compile(r"(?:https?://[^/\s\"')]+)?(/uploads/images/[^\s\"')?#]+)", re.IGNORECASE)
            for pg in bs.get("pages", []):
                lid = int(pg["legacy_id"])
                b_uuid = book_uuid_by_legacy.get(int(pg["book_legacy_id"]))
                if not b_uuid:
                    continue
                c_uuid = chapter_uuid_by_legacy.get(int(pg["chapter_legacy_id"])) if pg.get("chapter_legacy_id") else None
                content_md = pg["content_md"]
                if url_rewrites:
                    def _repl(match: re.Match[str]) -> str:
                        full_path = match.group(1)
                        sub = full_path.split("/uploads/images/", 1)[-1].lstrip("/")
                        bname = sub.rsplit("/", 1)[-1]
                        no_scaled = re.sub(r"^(?:scaled-\d+-|thumbs-)", "", bname)
                        return url_rewrites.get(sub) or url_rewrites.get(bname) or url_rewrites.get(no_scaled) or match.group(0)
                    content_md = uploads_re.sub(_repl, content_md)

                pid = det_uuid(f"softforge:bookstack:page:{lid}")
                existing = (await session.execute(
                    select(DocsPage).where(
                        (DocsPage.id == pid) | ((DocsPage.book_id == b_uuid) & (DocsPage.slug == pg["slug"]))
                    ).limit(1)
                )).scalar_one_or_none()
                if existing is None:
                    existing = DocsPage(
                        id=pid,
                        workspace_id=ws_id,
                        book_id=b_uuid,
                        chapter_id=c_uuid,
                        slug=pg["slug"],
                        title=pg["title"],
                        summary=pg["summary"],
                        content_md=content_md,
                        visibility="internal",
                        status=pg["status"],
                        sort_order=pg["sort_order"],
                        tags=pg["tags"],
                        current_revision_number=1,
                        published_at=now if pg["status"] == "published" else None,
                        created_by_id=owner_id,
                        updated_by_id=owner_id,
                    )
                    session.add(existing)
                else:
                    existing.chapter_id = c_uuid
                    existing.title = pg["title"]
                    existing.summary = pg["summary"]
                    existing.content_md = content_md
                    existing.visibility = "internal"
                    existing.status = pg["status"]
                    existing.sort_order = pg["sort_order"]
                    existing.tags = pg["tags"]
                    if pg["status"] == "published" and existing.published_at is None:
                        existing.published_at = now
                await session.flush()

                rev1 = (await session.execute(
                    select(DocsPageRevision).where(
                        DocsPageRevision.page_id == existing.id,
                        DocsPageRevision.revision_number == 1,
                    ).limit(1)
                )).scalar_one_or_none()
                if rev1 is None:
                    session.add(DocsPageRevision(
                        id=det_uuid(f"softforge:bookstack:rev:{lid}:1"),
                        workspace_id=ws_id,
                        page_id=existing.id,
                        revision_number=1,
                        title=pg["title"],
                        summary=pg["summary"],
                        content_md=content_md,
                        change_note="Migração inicial do BookStack",
                        created_by_id=owner_id,
                    ))
                else:
                    rev1.title = pg["title"]
                    rev1.summary = pg["summary"]
                    rev1.content_md = content_md
                summary["bookstack"]["pages_upserted"] += 1

        # =====================================================================
        # 2. Manual do Desenvolvedor (Estante SoftForge, visibility="public")
        # =====================================================================
        dm = payload.get("dev_manual")
        if source in ("all", "dev-manual") and dm:
            sh_meta = dm["shelf"]
            bk_meta = dm["book"]

            sh_id = det_uuid("softforge:dev-manual:shelf:softforge")
            shelf = (await session.execute(
                select(DocsShelf).where(
                    (DocsShelf.id == sh_id) | ((DocsShelf.workspace_id == ws_id) & (DocsShelf.slug == sh_meta["slug"]))
                ).limit(1)
            )).scalar_one_or_none()
            if shelf is None:
                shelf = DocsShelf(
                    id=sh_id,
                    workspace_id=ws_id,
                    slug=sh_meta["slug"],
                    name=sh_meta["name"],
                    description=sh_meta["description"],
                    visibility="public",
                    sort_order=0,
                    tags=sh_meta.get("tags", []),
                    is_active=True,
                    created_by_id=owner_id,
                )
                session.add(shelf)
            else:
                shelf.name = sh_meta["name"]
                shelf.description = sh_meta["description"]
                shelf.visibility = "public"
                shelf.is_active = True
                shelf.tags = sh_meta.get("tags", [])
            await session.flush()
            summary["dev_manual"]["shelves_upserted"] += 1

            bk_id = det_uuid("softforge:dev-manual:book:manual-do-desenvolvedor")
            book = (await session.execute(
                select(DocsBook).where(
                    (DocsBook.id == bk_id) | ((DocsBook.workspace_id == ws_id) & (DocsBook.slug == bk_meta["slug"]))
                ).limit(1)
            )).scalar_one_or_none()
            if book is None:
                book = DocsBook(
                    id=bk_id,
                    workspace_id=ws_id,
                    slug=bk_meta["slug"],
                    name=bk_meta["name"],
                    description=bk_meta["description"],
                    visibility="public",
                    is_developer_manual=True,
                    sort_order=0,
                    tags=bk_meta.get("tags", []),
                    is_active=True,
                    created_by_id=owner_id,
                )
                session.add(book)
            else:
                book.name = bk_meta["name"]
                book.description = bk_meta["description"]
                book.visibility = "public"
                book.is_developer_manual = True
                book.is_active = True
                book.tags = bk_meta.get("tags", [])
            await session.flush()
            summary["dev_manual"]["books_upserted"] += 1

            link = (await session.execute(
                select(DocsShelfBook).where(DocsShelfBook.shelf_id == shelf.id, DocsShelfBook.book_id == book.id).limit(1)
            )).scalar_one_or_none()
            if link is None:
                session.add(DocsShelfBook(
                    id=det_uuid("softforge:dev-manual:shelf_book:softforge:manual-do-desenvolvedor"),
                    shelf_id=shelf.id,
                    book_id=book.id,
                    sort_order=0,
                ))

            ch_by_slug: dict[str, uuid.UUID] = {}
            for ch in dm.get("chapters", []):
                cid = det_uuid(f"softforge:dev-manual:chapter:{ch['slug']}")
                existing_ch = (await session.execute(
                    select(DocsChapter).where(
                        (DocsChapter.id == cid) | ((DocsChapter.book_id == book.id) & (DocsChapter.slug == ch["slug"]))
                    ).limit(1)
                )).scalar_one_or_none()
                if existing_ch is None:
                    existing_ch = DocsChapter(
                        id=cid,
                        workspace_id=ws_id,
                        book_id=book.id,
                        slug=ch["slug"],
                        name=ch["name"],
                        description=ch.get("description", ""),
                        sort_order=ch["sort_order"],
                        tags=["manual-dev"],
                        created_by_id=owner_id,
                    )
                    session.add(existing_ch)
                else:
                    existing_ch.name = ch["name"]
                    existing_ch.description = ch.get("description", "")
                    existing_ch.sort_order = ch["sort_order"]
                await session.flush()
                ch_by_slug[ch["slug"]] = existing_ch.id
                summary["dev_manual"]["chapters_upserted"] += 1

            for pg in dm.get("pages", []):
                pid = det_uuid(f"softforge:dev-manual:page:{pg['slug']}")
                c_uuid = ch_by_slug.get(pg["chapter_slug"])
                content_md = pg["content_md"]
                _ = extract_markdown_headings(content_md)
                existing_pg = (await session.execute(
                    select(DocsPage).where(
                        (DocsPage.id == pid) | ((DocsPage.book_id == book.id) & (DocsPage.slug == pg["slug"]))
                    ).limit(1)
                )).scalar_one_or_none()
                if existing_pg is None:
                    existing_pg = DocsPage(
                        id=pid,
                        workspace_id=ws_id,
                        book_id=book.id,
                        chapter_id=c_uuid,
                        slug=pg["slug"],
                        title=pg["title"],
                        summary=pg["summary"],
                        content_md=content_md,
                        visibility="public",
                        status="published",
                        sort_order=pg["sort_order"],
                        tags=["manual-dev"],
                        current_revision_number=1,
                        published_at=now,
                        created_by_id=owner_id,
                        updated_by_id=owner_id,
                    )
                    session.add(existing_pg)
                else:
                    existing_pg.chapter_id = c_uuid
                    existing_pg.title = pg["title"]
                    existing_pg.summary = pg["summary"]
                    existing_pg.content_md = content_md
                    existing_pg.visibility = "public"
                    existing_pg.status = "published"
                    existing_pg.sort_order = pg["sort_order"]
                    if existing_pg.published_at is None:
                        existing_pg.published_at = now
                await session.flush()

                rev1 = (await session.execute(
                    select(DocsPageRevision).where(
                        DocsPageRevision.page_id == existing_pg.id,
                        DocsPageRevision.revision_number == 1,
                    ).limit(1)
                )).scalar_one_or_none()
                if rev1 is None:
                    session.add(DocsPageRevision(
                        id=det_uuid(f"softforge:dev-manual:rev:{pg['slug']}:1"),
                        workspace_id=ws_id,
                        page_id=existing_pg.id,
                        revision_number=1,
                        title=pg["title"],
                        summary=pg["summary"],
                        content_md=content_md,
                        change_note="Migração inicial do VitePress (Manual do Desenvolvedor PT-BR)",
                        created_by_id=owner_id,
                    ))
                else:
                    rev1.title = pg["title"]
                    rev1.summary = pg["summary"]
                    rev1.content_md = content_md
                summary["dev_manual"]["pages_upserted"] += 1

        await session.commit()
        print(json.dumps(summary, ensure_ascii=False, indent=2))


asyncio.run(run_load(sys.argv[1], sys.argv[2], sys.argv[3] == "1"))
'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ETL idempotente BookStack + Manual do Desenvolvedor para o App Docs.")
    parser.add_argument("--env", choices=["dev", "prod"], default="dev", help="Alvo: dev (sandbox) ou prod")
    parser.add_argument("--container", default="", help="Sobrescrever nome do container da API alvo")
    parser.add_argument("--source", choices=["all", "bookstack", "dev-manual"], default="all")
    parser.add_argument("--images-dir", default="", help="Diretório opcional local com uploads/images antigos do BookStack")
    parser.add_argument("--dry-run", action="store_true", help="Simula a extração e exibe contagens sem alterar o banco")
    args = parser.parse_args(argv)

    target_container = args.container.strip() or (
        "softforge-sandbox-api" if args.env == "dev" else "softforge-prod-api"
    )
    images_dir = Path(args.images_dir).expanduser() if args.images_dir.strip() else None

    bundle: dict[str, Any] = {}
    if args.source in ("all", "bookstack"):
        print("[1/3] Extraindo acervo BookStack em modo somente leitura...", file=sys.stderr)
        bundle["bookstack"] = extract_bookstack_bundle(images_dir=images_dir)
        bs_stats = bundle["bookstack"]["stats"]
        print(
            f"[OK] BookStack extraído: {bs_stats['shelves']} estantes, {bs_stats['books']} livros, "
            f"{bs_stats['shelf_books']} vínculos M:N, {bs_stats['chapters']} capítulos, "
            f"{bs_stats['pages']} páginas ({bs_stats['draft_pages']} rascunho), "
            f"{bs_stats['images_found_on_disk']}/{bs_stats['images_total']} imagens em disco "
            f"({bs_stats['images_missing_on_disk']} ausentes desde 2026-11-21).",
            file=sys.stderr,
        )

    if args.source in ("all", "dev-manual"):
        if not SEED_DEV_MANUAL_PATH.exists():
            print(f"[ERRO] Snapshot não encontrado: {SEED_DEV_MANUAL_PATH}", file=sys.stderr)
            return 1
        print("[2/3] Carregando snapshot do Manual do Desenvolvedor (33 páginas PT-BR)...", file=sys.stderr)
        bundle["dev_manual"] = json.loads(SEED_DEV_MANUAL_PATH.read_text(encoding="utf-8"))

    print(f"[3/3] Executando carga idempotente em '{target_container}' (dry_run={args.dry_run})...", file=sys.stderr)
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(bundle, tf, ensure_ascii=False)
        host_bundle_path = Path(tf.name)

    container_bundle_path = f"/tmp/sf_docs_etl_{uuid.uuid4().hex[:8]}.json"
    try:
        subprocess.run(
            ["docker", "cp", str(host_bundle_path), f"{target_container}:{container_bundle_path}"],
            check=True,
        )
        subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                "-w",
                "/app",
                target_container,
                "python",
                "-",
                container_bundle_path,
                args.source,
                "1" if args.dry_run else "0",
            ],
            input=LOADER_SCRIPT,
            text=True,
            check=True,
        )
    finally:
        host_bundle_path.unlink(missing_ok=True)
        subprocess.run(
            ["docker", "exec", target_container, "rm", "-f", container_bundle_path],
            check=False,
            capture_output=True,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
