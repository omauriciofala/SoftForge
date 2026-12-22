"""ETL idempotente MariaDB (vdm_dev_db) -> PostgreSQL 16 (softforge_dev) e Storage."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_VDM_ENV = "/var/www/dev.api.valedasmesas.com/.env"
DEFAULT_SF_ENV = "/var/www/dev-sf.redepronta.com/.env.prod"
DEFAULT_PG_CONTAINER = "softforge-prod-postgres"
DEFAULT_VDM_MEDIA_DIR = "/var/repo/dev.valedasmesas.com"
DEFAULT_SF_UPLOADS_DIR = "/var/repo/dev-sf.redepronta.com/uploads"
DEFAULT_FALLBACK_OWNER_ID = "f0a5322b-b753-5163-a3be-3a33dfe78df5"
DEFAULT_TARGET_WORKSPACE_ID = "2946e1ab-12dd-4d46-9404-42a1b086a28a"
DEFAULT_TARGET_WORKSPACE_SLUG = "rdp"
DEFAULT_BASE_SLUG = "valedasmesas"
DEFAULT_BASE_NAME = "Vale das Mesas"
DEFAULT_BASE_DOMAINS: tuple[str, ...] = (
    "valedasmesas.com",
    "app.valedasmesas.com",
    "dev2.valedasmesas.com",
    "dev2-valedasmesas.agy1.redepronta.com",
)
LEGENDARIOS_GROUP_NAME = "LEGENDÁRIOS"
LEGENDARIOS_ALLOWED_MODULE = "legendarios"


@dataclass(slots=True)
class MysqlConfig:
    host: str
    port: str
    database: str
    username: str
    password: str


@dataclass(slots=True)
class PostgresConfig:
    container: str
    database: str
    username: str


@dataclass(slots=True)
class MediaCopyItem:
    file_id: str
    source_path: Path
    dest_path: Path
    relative_storage_path: str
    file_size_bytes: int
    checksum_sha256: str | None
    exists_on_disk: bool


@dataclass(slots=True)
class EtlReport:
    dry_run: bool
    workspace_id: str
    workspace_slug: str
    base_id: str = ""
    base_slug: str = DEFAULT_BASE_SLUG
    reconciled_users: dict[str, str] = field(default_factory=dict)
    reconciled_persons: dict[str, str] = field(default_factory=dict)
    media_total: int = 0
    media_copied: int = 0
    media_already_synced: int = 0
    media_missing_source: int = 0
    source_counts: dict[str, int] = field(default_factory=dict)
    target_counts: dict[str, int] = field(default_factory=dict)
    mismatches: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "workspace_id": self.workspace_id,
            "workspace_slug": self.workspace_slug,
            "base_id": self.base_id,
            "base_slug": self.base_slug,
            "reconciled_users_count": len(self.reconciled_users),
            "reconciled_users": self.reconciled_users,
            "reconciled_persons_count": len(self.reconciled_persons),
            "reconciled_persons": self.reconciled_persons,
            "media_total": self.media_total,
            "media_copied": self.media_copied,
            "media_already_synced": self.media_already_synced,
            "media_missing_source": self.media_missing_source,
            "source_counts": self.source_counts,
            "target_counts": self.target_counts,
            "mismatches": self.mismatches,
        }


def parse_dotenv_file(path: str | Path) -> dict[str, str]:
    """Lê variáveis KEY=VALUE de um arquivo .env preservando ordem básica."""
    result: dict[str, str] = {}
    file_path = Path(path)
    if not file_path.is_file():
        return result
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def unescape_mysql_tsv_field(raw: str) -> str | None:
    """Decodifica campos escapados pelo modo `--batch` padrão do `mysql`/`mariadb` CLI."""
    if raw in (r"\N", "NULL"):
        return None
    out: list[str] = []
    idx = 0
    length = len(raw)
    escape_map = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "0": "\0",
        "\\": "\\",
    }
    while idx < length:
        ch = raw[idx]
        if ch == "\\" and idx + 1 < length:
            nxt = raw[idx + 1]
            if nxt in escape_map:
                out.append(escape_map[nxt])
                idx += 2
                continue
        out.append(ch)
        idx += 1
    return "".join(out)


def parse_mysql_tsv_output(stdout: str, columns: list[str]) -> list[dict[str, str | None]]:
    """Converte saída TSV sem cabeçalho (`-N --batch`) em lista de dicts."""
    rows: list[dict[str, str | None]] = []
    for raw_line in stdout.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < len(columns):
            parts.extend([r"\N"] * (len(columns) - len(parts)))
        row: dict[str, str | None] = {}
        for col, raw_val in zip(columns, parts, strict=False):
            row[col] = unescape_mysql_tsv_field(raw_val)
        rows.append(row)
    return rows


def sql_str(value: str | None, *, max_len: int | None = None) -> str:
    """Serializa string para literal SQL seguro do PostgreSQL."""
    if value is None:
        return "NULL"
    txt = value if max_len is None else value[:max_len]
    escaped = txt.replace("'", "''")
    return f"'{escaped}'"


def sql_bool(value: str | bool | int | None, *, default: bool = False) -> str:
    """Converte tinyint/str do MariaDB para booleano PostgreSQL."""
    if value is None:
        return "TRUE" if default else "FALSE"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return "TRUE" if value != 0 else "FALSE"
    norm = str(value).strip().lower()
    if norm in {"1", "true", "t", "yes", "sim"}:
        return "TRUE"
    if norm in {"0", "false", "f", "no", "nao", "não", ""}:
        return "FALSE"
    return "TRUE" if default else "FALSE"


def sql_int(value: str | int | None, *, default: int | None = None) -> str:
    """Converte inteiro opcional para SQL PostgreSQL."""
    if value is None or str(value).strip() == "":
        return "NULL" if default is None else str(default)
    return str(int(str(value).strip()))


def sql_ts(value: str | None, *, default_now: bool = False) -> str:
    """Converte timestamp MariaDB para timestamptz seguro (tratando datas zeradas)."""
    if value is None:
        return "NOW()" if default_now else "NULL"
    clean = value.strip()
    if not clean or clean.startswith("0000-00-00"):
        return "NOW()" if default_now else "NULL"
    return sql_str(clean)


def sql_date(value: str | None, *, default_today: bool = False) -> str:
    """Converte data/datetime MariaDB para date seguro."""
    if value is None:
        return "CURRENT_DATE" if default_today else "NULL"
    clean = value.strip()[:10]
    if not clean or clean.startswith("0000-00-00"):
        return "CURRENT_DATE" if default_today else "NULL"
    return sql_str(clean)


def sql_json(value: Any, *, default_obj: Any = None) -> str:
    """Serializa dict/list ou string JSON para literal `'...'::json` no PostgreSQL."""
    fallback = {} if default_obj is None else default_obj
    parsed: Any = fallback
    if isinstance(value, (dict, list)):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            loaded = json.loads(value)
            if isinstance(loaded, (dict, list)):
                parsed = loaded
        except json.JSONDecodeError:
            parsed = fallback
    dumped = json.dumps(parsed, ensure_ascii=False)
    return f"{sql_str(dumped)}::json"


def build_user_id_map(
    vdm_users: list[dict[str, str | None]],
    existing_pg_users: dict[str, tuple[str, bool]],
) -> tuple[dict[str, str], list[dict[str, str | None]]]:
    """Reconcilia usuários da origem com contas pré-existentes no PostgreSQL por e-mail."""
    id_map: dict[str, str] = {}
    users_to_upsert: list[dict[str, str | None]] = []

    for row in vdm_users:
        old_id = str(row.get("id") or "").strip()
        email = str(row.get("email") or "").strip().lower()
        if not old_id or not email:
            continue
        if email in existing_pg_users:
            pg_id, _ = existing_pg_users[email]
            id_map[old_id] = pg_id
            if pg_id == old_id:
                users_to_upsert.append(row)
        else:
            id_map[old_id] = old_id
            users_to_upsert.append(row)
    return id_map, users_to_upsert


def map_user_id(raw_id: str | None, user_id_map: dict[str, str]) -> str | None:
    """Traduz user_id usando mapa de reconciliação quando existir."""
    if not raw_id:
        return None
    clean = raw_id.strip()
    return user_id_map.get(clean, clean)


def rewrite_avatar_url(
    raw_url: str | None,
    avatar_url_map: dict[str, str],
) -> str | None:
    """Reescreve URLs locais de avatar (/storage/avatars/...) para /api/v1/storage/files/<id>/download."""
    if not raw_url:
        return None
    clean = raw_url.strip()
    if not clean:
        return None
    if clean.startswith(("http://", "https://")) and "/storage/avatars/" not in clean:
        return clean
    if clean.startswith("/api/v1/storage/files/"):
        return clean
    basename = clean.rsplit("/", 1)[-1].split("?", 1)[0]
    if basename in avatar_url_map:
        return avatar_url_map[basename]
    return clean


def transform_config_row(row: dict[str, str | None]) -> tuple[str, dict[str, Any]]:
    """Converte chaves e payloads de configuracoes legadas para SoftForge."""
    raw_key = str(row.get("chave") or "").strip()
    chave = "dashboard_modules" if raw_key == "dashboard_modulos" else raw_key
    raw_val = row.get("valor")
    parsed: dict[str, Any] = {}
    if isinstance(raw_val, str) and raw_val.strip():
        try:
            loaded = json.loads(raw_val)
            if isinstance(loaded, dict):
                parsed = loaded
        except json.JSONDecodeError:
            parsed = {}
    if chave == "dashboard_modules":
        parsed.setdefault("patches", True)
        parsed.setdefault("servos", True)
        parsed["configuracoes"] = True
    return chave, parsed


def prepare_media_plan(
    stored_files_rows: list[dict[str, str | None]],
    vdm_media_dir: Path,
    sf_uploads_dir: Path,
    workspace_slug: str,
) -> tuple[list[MediaCopyItem], dict[str, str], dict[str, tuple[int, str | None]]]:
    """Monta plano idempotente de cópia de mídias e mapa de URLs de avatares."""
    items: list[MediaCopyItem] = []
    avatar_url_map: dict[str, str] = {}
    file_meta_map: dict[str, tuple[int, str | None]] = {}

    for row in stored_files_rows:
        fid = str(row.get("id") or "").strip()
        orig_path = str(row.get("storage_path") or "").lstrip("/")
        if not fid or not orig_path:
            continue
        src = vdm_media_dir / orig_path
        rel_dest = f"ws/{workspace_slug}/legacy/{orig_path}"
        dst = sf_uploads_dir / rel_dest
        exists = src.is_file()
        checksum = row.get("checksum_sha256")
        size_bytes = int(row.get("file_size_bytes") or 0)
        if exists:
            size_bytes = src.stat().st_size
            if not checksum:
                checksum = hashlib.sha256(src.read_bytes()).hexdigest()

        items.append(
            MediaCopyItem(
                file_id=fid,
                source_path=src,
                dest_path=dst,
                relative_storage_path=rel_dest,
                file_size_bytes=size_bytes,
                checksum_sha256=checksum,
                exists_on_disk=exists,
            )
        )
        file_meta_map[fid] = (size_bytes, checksum)
        download_url = f"/api/v1/storage/files/{fid}/download" + (f"?v={checksum[:8]}" if checksum else "")
        basename = Path(orig_path).name
        if basename:
            avatar_url_map[basename] = download_url

    return items, avatar_url_map, file_meta_map


def execute_media_copy(items: list[MediaCopyItem], *, dry_run: bool) -> tuple[int, int, int]:
    """Copia mídias físicas de forma idempotente garantindo leitura pelo container (0o644)."""
    copied = 0
    already = 0
    missing = 0
    for item in items:
        if not item.exists_on_disk:
            missing += 1
            continue
        if item.dest_path.is_file() and item.dest_path.stat().st_size == item.file_size_bytes:
            already += 1
            continue
        if not dry_run:
            item.dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item.source_path, item.dest_path)
            os.chmod(item.dest_path, 0o644)
        copied += 1
    return copied, already, missing


def build_person_id_map(
    vdm_persons: list[dict[str, str | None]],
    user_id_map: dict[str, str],
    existing_persons: list[dict[str, str | None]],
) -> tuple[dict[str, str], set[str], int]:
    """Reconcilia pessoas já existentes no workspace destino (user_id, CPF ou e-mail)."""
    by_user_id: dict[str, str] = {}
    by_doc_num: dict[str, str] = {}
    by_email: dict[str, str] = {}
    used_slugs: set[str] = set()
    max_code = 0

    for ep in existing_persons:
        epid = str(ep.get("id") or "").strip()
        if not epid:
            continue
        ep_uid = str(ep.get("user_id") or "").strip()
        ep_doc = "".join(ch for ch in str(ep.get("doc_num") or "") if ch.isdigit())
        ep_email = str(ep.get("ct_main_email") or "").strip().lower()
        ep_slug = str(ep.get("slug") or "").strip()
        if ep_uid:
            by_user_id[ep_uid] = epid
        if ep_doc:
            by_doc_num[ep_doc] = epid
        if ep_email:
            by_email[ep_email] = epid
        if ep_slug:
            used_slugs.add(ep_slug)
        try:
            code_val = int(ep.get("code") or 0)
            if code_val > max_code:
                max_code = code_val
        except ValueError:
            pass

    person_id_map: dict[str, str] = {}
    for row in vdm_persons:
        orig_pid = str(row.get("id") or "").strip()
        if not orig_pid:
            continue
        mapped_uid = map_user_id(row.get("user_id"), user_id_map)
        doc_digits = "".join(ch for ch in str(row.get("doc_num") or "") if ch.isdigit())
        email = str(row.get("ct_main_email") or "").strip().lower()

        target_pid: str | None = None
        if mapped_uid and mapped_uid in by_user_id:
            target_pid = by_user_id[mapped_uid]
        elif doc_digits and doc_digits in by_doc_num:
            target_pid = by_doc_num[doc_digits]
        elif email and email in by_email:
            target_pid = by_email[email]

        final_pid = target_pid or orig_pid
        person_id_map[orig_pid] = final_pid
        if mapped_uid:
            by_user_id.setdefault(mapped_uid, final_pid)
        if doc_digits:
            by_doc_num.setdefault(doc_digits, final_pid)
        if email:
            by_email.setdefault(email, final_pid)

    return person_id_map, used_slugs, max_code


def generate_migration_sql(
    data: dict[str, list[dict[str, str | None]]],
    existing_pg_users: dict[str, tuple[str, bool]],
    avatar_url_map: dict[str, str],
    file_meta_map: dict[str, tuple[int, str | None]],
    *,
    target_workspace_id: str = DEFAULT_TARGET_WORKSPACE_ID,
    target_workspace_slug: str = DEFAULT_TARGET_WORKSPACE_SLUG,
    target_base_id: str | None = None,
    target_group_id: str | None = None,
    existing_persons: list[dict[str, str | None]] | None = None,
    base_domains: list[str] | None = None,
) -> tuple[str, dict[str, str]]:
    """Gera script SQL idempotente em transação única para workspace rdp + Base Vale das Mesas."""
    vdm_users = data["users"]
    user_id_map, users_to_upsert = build_user_id_map(vdm_users, existing_pg_users)
    reconciled_only = {k: v for k, v in user_id_map.items() if k != v}
    fallback_owner_uid = next(
        (uid for _email, (uid, is_sup) in existing_pg_users.items() if is_sup),
        DEFAULT_FALLBACK_OWNER_ID,
    )

    ws_id = target_workspace_id
    ws_slug = target_workspace_slug
    base_id = target_base_id or str(
        uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id}:base:{DEFAULT_BASE_SLUG}")
    )
    group_id = target_group_id or str(
        uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id}:group:{LEGENDARIOS_GROUP_NAME}")
    )
    domains_list = list(base_domains or DEFAULT_BASE_DOMAINS)

    person_id_map, used_slugs, max_code = build_person_id_map(
        data["pessoas_persons"],
        user_id_map,
        existing_persons or [],
    )
    reconciled_person_ids = {
        orig: tgt for orig, tgt in person_id_map.items() if orig != tgt
    }
    existing_person_ids_set = {
        str(ep.get("id")) for ep in (existing_persons or []) if ep.get("id")
    }
    existing_person_user_map: dict[str, str] = {
        str(ep["id"]): str(ep["user_id"])
        for ep in (existing_persons or [])
        if ep.get("id") and ep.get("user_id")
    }

    lines: list[str] = ["BEGIN;"]

    # 1. users (novos ou mesmo UUID já no destino; preservando hashes $2y$ legados)
    for row in users_to_upsert:
        uid = str(row["id"])
        email = str(row.get("email") or "").strip().lower()
        avatar = rewrite_avatar_url(row.get("avatar_url"), avatar_url_map)
        lines.append(
            "INSERT INTO users (id, email, hashed_password, full_name, avatar_url, is_active, is_superuser, "
            "table_columns_config, created_at, updated_at) VALUES ("
            f"{sql_str(uid)}::uuid, {sql_str(email)}, {sql_str(row.get('hashed_password'))}, "
            f"{sql_str(row.get('full_name') or 'LEGENDÁRIO')}, {sql_str(avatar)}, "
            f"{sql_bool(row.get('is_active'), default=True)}, FALSE, '{{}}'::json, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "email = EXCLUDED.email, "
            "hashed_password = COALESCE(users.hashed_password, EXCLUDED.hashed_password), "
            "full_name = EXCLUDED.full_name, "
            "avatar_url = COALESCE(EXCLUDED.avatar_url, users.avatar_url), "
            "is_active = EXCLUDED.is_active, "
            "updated_at = EXCLUDED.updated_at;"
        )

    # 2. oauth_accounts
    for row in data["oauth_accounts"]:
        mapped_uid = map_user_id(row.get("user_id"), user_id_map)
        if not mapped_uid:
            continue
        lines.append(
            "INSERT INTO oauth_accounts (id, user_id, provider, provider_user_id, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(mapped_uid)}::uuid, {sql_str(row.get('provider') or 'google')}, "
            f"{sql_str(row.get('provider_user_id'))}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (provider, provider_user_id) DO UPDATE SET "
            "user_id = EXCLUDED.user_id, updated_at = EXCLUDED.updated_at;"
        )

    # 3. Habilita fatia opt-in legendarios no workspace destino (rdp) — SEM criar workspace nem workspace_members!
    lines.append(
        "INSERT INTO workspace_slice_configs (id, workspace_id, slice_id, is_enabled, audit_mutations, "
        "emit_webhooks, custom_params, created_at, updated_at) VALUES ("
        f"gen_random_uuid(), {sql_str(ws_id)}::uuid, 'legendarios', TRUE, TRUE, TRUE, '{{}}'::json, NOW(), NOW()"
        ") ON CONFLICT (workspace_id, slice_id) DO UPDATE SET is_enabled = TRUE, updated_at = NOW();"
    )

    # 4. Grupo LEGENDÁRIOS em pessoas_groups e Base Vale das Mesas em legendarios_bases
    lines.append(
        "INSERT INTO pessoas_groups (id, workspace_id, name, description, color, status, is_trashed, "
        "created_at, updated_at) VALUES ("
        f"{sql_str(group_id)}::uuid, {sql_str(ws_id)}::uuid, {sql_str(LEGENDARIOS_GROUP_NAME)}, "
        "'Integrantes e senderistas do movimento Legendários', '#ea580c', TRUE, FALSE, NOW(), NOW()"
        ") ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, status = TRUE, is_trashed = FALSE, updated_at = NOW();"
    )
    lines.append(
        "INSERT INTO legendarios_bases (id, workspace_id, nome, slug, cidade, uf, descricao, domains, "
        "ativo, is_default, created_at, updated_at) VALUES ("
        f"{sql_str(base_id)}::uuid, {sql_str(ws_id)}::uuid, {sql_str(DEFAULT_BASE_NAME)}, "
        f"{sql_str(DEFAULT_BASE_SLUG)}, 'Ipatinga', 'MG', 'Base regional Vale das Mesas', "
        f"{sql_json(domains_list)}, TRUE, TRUE, NOW(), NOW()"
        ") ON CONFLICT (workspace_id, slug) DO UPDATE SET "
        "nome = EXCLUDED.nome, domains = EXCLUDED.domains, ativo = TRUE, is_default = TRUE, updated_at = NOW();"
    )

    # 5. legendarios_cidades
    for row in data["cidades"]:
        ibge = row.get("codigo_ibge")
        lines.append(
            "INSERT INTO legendarios_cidades (id, nome, uf, codigo_ibge, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(row.get('nome') or '')}, {sql_str(row.get('uf') or '')}, "
            f"{sql_str(str(ibge)) if ibge else 'NULL'}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "nome = EXCLUDED.nome, uf = EXCLUDED.uf, codigo_ibge = EXCLUDED.codigo_ibge, updated_at = EXCLUDED.updated_at;"
        )

    # 6. stored_files (sempre vinculados ao workspace destino rdp e ws/rdp/legacy/...)
    for row in data["stored_files"]:
        fid = str(row["id"])
        mapped_uid = map_user_id(row.get("uploaded_by_user_id"), user_id_map) or fallback_owner_uid
        orig_path = str(row.get("storage_path") or "").lstrip("/")
        dest_rel = f"ws/{ws_slug}/legacy/{orig_path}"
        entity_id = row.get("entity_id")
        if entity_id and row.get("entity_type") == "person":
            entity_id = person_id_map.get(str(entity_id), str(entity_id))
        size_bytes, checksum = file_meta_map.get(
            fid, (int(row.get("file_size_bytes") or 0), row.get("checksum_sha256"))
        )
        meta_obj: dict[str, Any] = {}
        raw_meta = row.get("metadata_json")
        if raw_meta:
            try:
                loaded_m = json.loads(raw_meta)
                if isinstance(loaded_m, dict):
                    meta_obj = loaded_m
            except json.JSONDecodeError:
                pass
        if row.get("title") and "title" not in meta_obj:
            meta_obj["title"] = row["title"]
        lines.append(
            "INSERT INTO stored_files (id, workspace_id, uploaded_by_user_id, scope, code, filename, content_type, "
            "file_size_bytes, storage_backend, storage_path, is_public, entity_type, entity_id, category, description, "
            "tags, metadata_json, checksum_sha256, width, height, storage_tier, pin_local, is_trashed, created_at, updated_at) VALUES ("
            f"{sql_str(fid)}::uuid, {sql_str(ws_id)}::uuid, {sql_str(mapped_uid)}::uuid, "
            f"{sql_str(row.get('scope') or 'shared')}, {sql_str(row.get('code'))}, "
            f"{sql_str(row.get('filename') or 'arquivo')}, {sql_str(row.get('content_type') or 'application/octet-stream')}, "
            f"{size_bytes}, 'local', {sql_str(dest_rel)}, {sql_bool(row.get('is_public'), default=True)}, "
            f"{sql_str(row.get('entity_type'))}, {sql_str(entity_id)}, {sql_str(row.get('category'))}, "
            f"{sql_str(row.get('description'))}, {sql_json(row.get('tags'), default_obj=[])}, "
            f"{sql_json(meta_obj)}, {sql_str(checksum)}, {sql_int(row.get('width'))}, {sql_int(row.get('height'))}, "
            "'local', TRUE, FALSE, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "workspace_id = EXCLUDED.workspace_id, entity_id = EXCLUDED.entity_id, "
            "storage_path = EXCLUDED.storage_path, file_size_bytes = EXCLUDED.file_size_bytes, "
            "checksum_sha256 = EXCLUDED.checksum_sha256, metadata_json = EXCLUDED.metadata_json, "
            "is_public = EXCLUDED.is_public, updated_at = EXCLUDED.updated_at;"
        )

    # 7. pessoas_persons + vínculo obrigatório em pessoas_person_group_links (LEGENDÁRIOS)
    next_code = max_code + 1
    seen_target_pids: set[str] = set()
    for row in data["pessoas_persons"]:
        orig_pid = str(row["id"])
        target_pid = person_id_map.get(orig_pid, orig_pid)
        if target_pid in seen_target_pids:
            continue
        seen_target_pids.add(target_pid)

        mapped_uid = map_user_id(row.get("user_id"), user_id_map)
        if target_pid in existing_person_ids_set:
            # Preserva cadastro corporativo já existente em rdp (apenas enriquece campos ausentes)
            final_uid = existing_person_user_map.get(target_pid) or mapped_uid
            lines.append(
                "UPDATE pessoas_persons SET "
                f"user_id = COALESCE(user_id, {sql_str(final_uid) + '::uuid' if final_uid else 'NULL'}), "
                f"pf_birth_date = COALESCE(pf_birth_date, {sql_date(row.get('pf_birth_date'))}), "
                f"ct_mobile_phone = COALESCE(ct_mobile_phone, {sql_str(row.get('ct_mobile_phone'), max_len=40)}), "
                f"ct_whatsapp_phone = COALESCE(ct_whatsapp_phone, {sql_str(row.get('ct_whatsapp_phone'), max_len=40)}), "
                f"addr_city = COALESCE(addr_city, {sql_str(row.get('addr_city'), max_len=120)}), "
                f"addr_state = COALESCE(addr_state, {sql_str(row.get('addr_state'), max_len=10)}), "
                "updated_at = NOW() "
                f"WHERE id = {sql_str(target_pid)}::uuid;"
            )
        else:
            raw_slug = (row.get("slug") or f"pessoa-{target_pid[:8]}").strip()[:165]
            slug = raw_slug if raw_slug not in used_slugs else f"{raw_slug[:150]}-{target_pid[:6]}"
            used_slugs.add(slug)
            assigned_code = next_code
            next_code += 1
            lines.append(
                "INSERT INTO pessoas_persons (id, workspace_id, user_id, code, slug, name, profile_name, doc_num, "
                "person_type, status, register_date, pf_rg, pf_birth_date, pf_gender, ct_main_email, "
                "ct_mobile_phone, ct_whatsapp_phone, addr_postcode, addr_street, addr_number, addr_complement, "
                "addr_neighborhood, addr_city, addr_state, addr_ibge_code, is_customer, is_supplier, is_employee, "
                "is_outsourced, is_seller, is_driver, is_carrier, is_requester, is_user, is_contact, notes, "
                "is_trashed, deleted_at, deleted_by_name, created_at, updated_at) VALUES ("
                f"{sql_str(target_pid)}::uuid, {sql_str(ws_id)}::uuid, "
                f"{sql_str(mapped_uid) + '::uuid' if mapped_uid else 'NULL'}, "
                f"{assigned_code}, {sql_str(slug)}, {sql_str(row.get('name') or 'SEM NOME', max_len=255)}, "
                f"{sql_str(row.get('profile_name'), max_len=255)}, {sql_str(row.get('doc_num'), max_len=20)}, "
                f"{sql_str(row.get('person_type') or 'PF', max_len=10)}, {sql_str(row.get('status') or 'active', max_len=20)}, "
                f"{sql_date(row.get('register_date'), default_today=True)}, {sql_str(row.get('pf_rg'), max_len=30)}, "
                f"{sql_date(row.get('pf_birth_date'))}, {sql_str(row.get('pf_gender'), max_len=40)}, "
                f"{sql_str(row.get('ct_main_email'), max_len=255)}, "
                f"{sql_str(row.get('ct_mobile_phone'), max_len=40)}, {sql_str(row.get('ct_whatsapp_phone'), max_len=40)}, "
                f"{sql_str(row.get('addr_postcode'), max_len=20)}, {sql_str(row.get('addr_street'), max_len=255)}, "
                f"{sql_str(row.get('addr_number'), max_len=40)}, {sql_str(row.get('addr_complement'), max_len=255)}, "
                f"{sql_str(row.get('addr_neighborhood'), max_len=120)}, {sql_str(row.get('addr_city'), max_len=120)}, "
                f"{sql_str(row.get('addr_state'), max_len=10)}, {sql_str(row.get('addr_ibge_code'), max_len=20)}, "
                f"{sql_bool(row.get('is_customer'))}, {sql_bool(row.get('is_supplier'))}, {sql_bool(row.get('is_employee'))}, "
                f"{sql_bool(row.get('is_outsourced'))}, {sql_bool(row.get('is_seller'))}, {sql_bool(row.get('is_driver'))}, "
                f"{sql_bool(row.get('is_carrier'))}, {sql_bool(row.get('is_requester'))}, "
                f"{sql_bool(row.get('is_user'))}, {sql_bool(row.get('is_contact'), default=True)}, {sql_str(row.get('notes'))}, "
                f"{sql_bool(row.get('is_trashed'))}, {sql_ts(row.get('deleted_at'))}, {sql_str(row.get('deleted_by_name'), max_len=160)}, "
                f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
                ") ON CONFLICT (id) DO UPDATE SET "
                "user_id = EXCLUDED.user_id, name = EXCLUDED.name, doc_num = EXCLUDED.doc_num, "
                "pf_birth_date = EXCLUDED.pf_birth_date, ct_main_email = EXCLUDED.ct_main_email, "
                "ct_mobile_phone = EXCLUDED.ct_mobile_phone, ct_whatsapp_phone = EXCLUDED.ct_whatsapp_phone, "
                "addr_city = EXCLUDED.addr_city, addr_state = EXCLUDED.addr_state, "
                "is_trashed = EXCLUDED.is_trashed, updated_at = EXCLUDED.updated_at;"
            )

        lines.append(
            "INSERT INTO pessoas_person_group_links (id, workspace_id, person_id, group_id, created_at, updated_at) VALUES ("
            f"gen_random_uuid(), {sql_str(ws_id)}::uuid, {sql_str(target_pid)}::uuid, {sql_str(group_id)}::uuid, NOW(), NOW()"
            ") ON CONFLICT (workspace_id, person_id, group_id) DO NOTHING;"
        )

    # 8. legendarios_igrejas (compartilhadas no workspace rdp)
    for row in data["legendarios_igrejas"]:
        norm = str(row.get("nome_normalizado") or "").strip()
        cid = row.get("cidade_id")
        chave = row.get("chave_unica") or (f"{norm}::{cid}" if cid else f"{norm}::sem-cidade")
        lines.append(
            "INSERT INTO legendarios_igrejas (id, workspace_id, nome, nome_normalizado, chave_unica, cidade_id, ativo, "
            "created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row.get('nome') or '', max_len=180)}, {sql_str(norm, max_len=180)}, "
            f"{sql_str(chave, max_len=220)}, {sql_str(cid) + '::uuid' if cid else 'NULL'}, TRUE, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "nome = EXCLUDED.nome, nome_normalizado = EXCLUDED.nome_normalizado, "
            "chave_unica = EXCLUDED.chave_unica, cidade_id = EXCLUDED.cidade_id, updated_at = EXCLUDED.updated_at;"
        )

    # 9. legendarios_eventos (base-scoped)
    sorted_events = sorted(data["legendarios_eventos"], key=lambda r: 1 if r.get("evento_pai_id") else 0)
    for row in sorted_events:
        eid = str(row["id"])
        slug = (row.get("slug") or f"evento-{eid[:8]}").strip()[:180]
        pai_id = row.get("evento_pai_id")
        cid = row.get("cidade_id")
        img_id = row.get("imagem_id")
        pimg_id = row.get("patch_servico_imagem_id")
        lines.append(
            "INSERT INTO legendarios_eventos (id, workspace_id, base_id, numero_top, nome, slug, tipo, sem_numero, recorrente, "
            "recorrencia_dia_semana, recorrencia_hora_inicio, recorrencia_duracao_minutos, evento_pai_id, "
            "data_inicio, data_fim, data_evento, capacidade, local, cidade_id, imagem_id, patch_servico_imagem_id, "
            "descricao, created_at, updated_at) VALUES ("
            f"{sql_str(eid)}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, {sql_int(row.get('numero_top'))}, "
            f"{sql_str(row.get('nome') or '', max_len=255)}, {sql_str(slug, max_len=180)}, "
            f"{sql_str(row.get('tipo') or 'generico', max_len=30)}, {sql_bool(row.get('sem_numero'))}, "
            f"{sql_bool(row.get('recorrente'))}, {sql_int(row.get('recorrencia_dia_semana'))}, "
            f"{sql_str(row.get('recorrencia_hora_inicio'), max_len=8)}, {sql_int(row.get('recorrencia_duracao_minutos'))}, "
            f"{sql_str(pai_id) + '::uuid' if pai_id else 'NULL'}, "
            f"{sql_ts(row.get('data_inicio'))}, {sql_ts(row.get('data_fim'))}, {sql_ts(row.get('data_evento'))}, "
            f"{sql_int(row.get('capacidade'))}, {sql_str(row.get('local'), max_len=255)}, "
            f"{sql_str(cid) + '::uuid' if cid else 'NULL'}, "
            f"{sql_str(img_id) + '::uuid' if img_id else 'NULL'}, "
            f"{sql_str(pimg_id) + '::uuid' if pimg_id else 'NULL'}, "
            f"{sql_str(row.get('descricao'))}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "base_id = EXCLUDED.base_id, numero_top = EXCLUDED.numero_top, nome = EXCLUDED.nome, slug = EXCLUDED.slug, tipo = EXCLUDED.tipo, "
            "sem_numero = EXCLUDED.sem_numero, recorrente = EXCLUDED.recorrente, "
            "data_inicio = EXCLUDED.data_inicio, data_fim = EXCLUDED.data_fim, data_evento = EXCLUDED.data_evento, "
            "local = EXCLUDED.local, cidade_id = EXCLUDED.cidade_id, updated_at = EXCLUDED.updated_at;"
        )

    # 10. legendarios_profiles (com base_id preenchido)
    for row in data["legendarios_profiles"]:
        avatar = rewrite_avatar_url(row.get("avatar_url"), avatar_url_map)
        n_val_uid = map_user_id(row.get("numero_patch_validado_por_user_id"), user_id_map)
        t_val_uid = map_user_id(row.get("top_patch_validado_por_user_id"), user_id_map)
        ev_top_id = row.get("evento_top_id")
        igr_id = row.get("igreja_id")
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        lines.append(
            "INSERT INTO legendarios_profiles (id, workspace_id, base_id, person_id, papel, avatar_url, numero_id, "
            "numero_patch_origem, numero_patch_validado_em, numero_patch_validado_por_user_id, "
            "evento_top_id, top_patch_origem, top_patch_validado_em, top_patch_validado_por_user_id, "
            "endereco_residencial, comercial_mesmo_residencial, cep_comercial, logradouro_comercial, "
            "numero_comercial, complemento_comercial, bairro_comercial, municipio_comercial, uf_comercial, "
            "endereco_comercial, nome_esposa, telefone_esposa, igreja_id, igreja, lider_espiritual, "
            "contato_lider, pastor_cobertura, contato_pastor, celula, ministerios, cpf_revisao_pendente, "
            "created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, {sql_str(target_pid)}::uuid, "
            f"{sql_str(row.get('papel') or 'senderista', max_len=40)}, {sql_str(avatar, max_len=500)}, "
            f"{sql_str(row.get('numero_id'), max_len=30)}, {sql_str(row.get('numero_patch_origem'), max_len=20)}, "
            f"{sql_ts(row.get('numero_patch_validado_em'))}, {sql_str(n_val_uid) + '::uuid' if n_val_uid else 'NULL'}, "
            f"{sql_str(ev_top_id) + '::uuid' if ev_top_id else 'NULL'}, {sql_str(row.get('top_patch_origem'), max_len=20)}, "
            f"{sql_ts(row.get('top_patch_validado_em'))}, {sql_str(t_val_uid) + '::uuid' if t_val_uid else 'NULL'}, "
            f"{sql_str(row.get('endereco_residencial'), max_len=500)}, {sql_bool(row.get('comercial_mesmo_residencial'))}, "
            f"{sql_str(row.get('cep_comercial'), max_len=20)}, {sql_str(row.get('logradouro_comercial'), max_len=255)}, "
            f"{sql_str(row.get('numero_comercial'), max_len=30)}, {sql_str(row.get('complemento_comercial'), max_len=120)}, "
            f"{sql_str(row.get('bairro_comercial'), max_len=120)}, {sql_str(row.get('municipio_comercial'), max_len=120)}, "
            f"{sql_str(row.get('uf_comercial'), max_len=4)}, {sql_str(row.get('endereco_comercial'), max_len=500)}, "
            f"{sql_str(row.get('nome_esposa'), max_len=180)}, {sql_str(row.get('telefone_esposa'), max_len=30)}, "
            f"{sql_str(igr_id) + '::uuid' if igr_id else 'NULL'}, {sql_str(row.get('igreja'), max_len=180)}, "
            f"{sql_str(row.get('lider_espiritual'), max_len=180)}, {sql_str(row.get('contato_lider'), max_len=60)}, "
            f"{sql_str(row.get('pastor_cobertura'), max_len=180)}, {sql_str(row.get('contato_pastor'), max_len=60)}, "
            f"{sql_str(row.get('celula'), max_len=120)}, {sql_str(row.get('ministerios'))}, "
            f"{sql_str(row.get('cpf_revisao_pendente'), max_len=255)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (workspace_id, person_id) DO UPDATE SET "
            "base_id = EXCLUDED.base_id, papel = EXCLUDED.papel, avatar_url = EXCLUDED.avatar_url, numero_id = EXCLUDED.numero_id, "
            "evento_top_id = EXCLUDED.evento_top_id, igreja_id = EXCLUDED.igreja_id, igreja = EXCLUDED.igreja, "
            "updated_at = EXCLUDED.updated_at;"
        )

    # 11. legendarios_eventos_pessoas
    for row in data["legendarios_eventos_pessoas"]:
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        lines.append(
            "INSERT INTO legendarios_eventos_pessoas (id, workspace_id, evento_id, person_id, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row['evento_id'])}::uuid, {sql_str(target_pid)}::uuid, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (workspace_id, evento_id, person_id) DO NOTHING;"
        )

    # 12. legendarios_presencas (base-scoped, pais antes de filhas)
    sorted_pres = sorted(data["legendarios_presencas"], key=lambda r: 1 if r.get("presenca_pai_id") else 0)
    for row in sorted_pres:
        pai_id = row.get("presenca_pai_id")
        lines.append(
            "INSERT INTO legendarios_presencas (id, workspace_id, base_id, legacy_id, evento_id, presenca_pai_id, "
            "data_referencia, is_open, recorrente, data_inicio, data_fim, observacoes, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, {sql_int(row.get('legacy_id'))}, "
            f"{sql_str(row['evento_id'])}::uuid, {sql_str(pai_id) + '::uuid' if pai_id else 'NULL'}, "
            f"{sql_date(row.get('data_referencia'))}, {sql_bool(row.get('status'), default=True)}, "
            f"{sql_bool(row.get('recorrente'))}, {sql_ts(row.get('created_at'))}, "
            f"{sql_ts(row.get('expiracao_data'))}, {sql_str(row.get('descricao'), max_len=255)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "base_id = EXCLUDED.base_id, legacy_id = EXCLUDED.legacy_id, is_open = EXCLUDED.is_open, "
            "recorrente = EXCLUDED.recorrente, data_fim = EXCLUDED.data_fim, "
            "observacoes = EXCLUDED.observacoes, updated_at = EXCLUDED.updated_at;"
        )

    # 13. legendarios_presencas_pessoas
    for row in data["legendarios_presencas_pessoas"]:
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        lines.append(
            "INSERT INTO legendarios_presencas_pessoas (id, workspace_id, presenca_id, person_id, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row['presenca_id'])}::uuid, {sql_str(target_pid)}::uuid, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (workspace_id, presenca_id, person_id) DO NOTHING;"
        )

    # 14. legendarios_setores (compartilhados no workspace rdp)
    for row in data["legendarios_setores"]:
        img_id = row.get("imagem_id")
        lines.append(
            "INSERT INTO legendarios_setores (id, workspace_id, nome, nome_normalizado, imagem_id, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row.get('nome') or '', max_len=120)}, {sql_str(row.get('nome_normalizado') or '', max_len=120)}, "
            f"{sql_str(img_id) + '::uuid' if img_id else 'NULL'}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "nome = EXCLUDED.nome, nome_normalizado = EXCLUDED.nome_normalizado, "
            "imagem_id = EXCLUDED.imagem_id, updated_at = EXCLUDED.updated_at;"
        )

    # 15. legendarios_servos
    for row in data["legendarios_servos"]:
        setor_id = row.get("setor_id")
        val_uid = map_user_id(row.get("validado_por_user_id"), user_id_map)
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        lines.append(
            "INSERT INTO legendarios_servos (id, workspace_id, person_id, evento_top_id, setor_id, funcao, "
            "observacoes, origem, validado_em, validado_por_user_id, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(target_pid)}::uuid, {sql_str(row['evento_top_id'])}::uuid, "
            f"{sql_str(setor_id) + '::uuid' if setor_id else 'NULL'}, "
            f"{sql_str(row.get('funcao') or 'servo', max_len=30)}, {sql_str(row.get('observacoes'), max_len=255)}, "
            f"{sql_str(row.get('origem') or 'oficial', max_len=20)}, {sql_ts(row.get('validado_em'))}, "
            f"{sql_str(val_uid) + '::uuid' if val_uid else 'NULL'}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "setor_id = EXCLUDED.setor_id, funcao = EXCLUDED.funcao, observacoes = EXCLUDED.observacoes, "
            "origem = EXCLUDED.origem, validado_em = EXCLUDED.validado_em, updated_at = EXCLUDED.updated_at;"
        )

    # 16. legendarios_patches (base-scoped)
    for row in data["legendarios_patches"]:
        ev_id = row.get("evento_id")
        img_id = row.get("imagem_id")
        lines.append(
            "INSERT INTO legendarios_patches (id, workspace_id, base_id, nome, nome_normalizado, categoria, descricao, "
            "evento_id, imagem_id, ativo, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, "
            f"{sql_str(row.get('nome') or '', max_len=140)}, {sql_str(row.get('nome_normalizado') or '', max_len=140)}, "
            f"{sql_str(row.get('categoria') or 'especial', max_len=40)}, {sql_str(row.get('descricao'), max_len=255)}, "
            f"{sql_str(ev_id) + '::uuid' if ev_id else 'NULL'}, {sql_str(img_id) + '::uuid' if img_id else 'NULL'}, "
            f"{sql_bool(row.get('ativo'), default=True)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "base_id = EXCLUDED.base_id, nome = EXCLUDED.nome, categoria = EXCLUDED.categoria, ativo = EXCLUDED.ativo, updated_at = EXCLUDED.updated_at;"
        )

    # 17. legendarios_patches_pessoas
    for row in data["legendarios_patches_pessoas"]:
        val_uid = map_user_id(row.get("validado_por_user_id"), user_id_map)
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        lines.append(
            "INSERT INTO legendarios_patches_pessoas (id, workspace_id, patch_id, person_id, origem, "
            "validado_em, validado_por_user_id, observacoes, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row['patch_id'])}::uuid, {sql_str(target_pid)}::uuid, "
            f"{sql_str(row.get('origem') or 'autodeclarado', max_len=20)}, {sql_ts(row.get('validado_em'))}, "
            f"{sql_str(val_uid) + '::uuid' if val_uid else 'NULL'}, {sql_str(row.get('observacoes'), max_len=255)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "origem = EXCLUDED.origem, validado_em = EXCLUDED.validado_em, updated_at = EXCLUDED.updated_at;"
        )

    # 18. legendarios_formularios (base-scoped)
    for row in data["legendarios_formularios"]:
        exp_val = int(row.get("expiracao") or 0)
        lines.append(
            "INSERT INTO legendarios_formularios (id, workspace_id, base_id, codigo, slug, tipo, titulo, descricao, "
            "is_open, data_inicio, data_fim, config_json, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, "
            f"{sql_str(row.get('codigo'), max_len=40)}, {sql_str(row.get('slug') or 'form', max_len=120)}, "
            f"{sql_str(row.get('tipo') or 'generico', max_len=50)}, {sql_str(row.get('titulo') or '', max_len=180)}, "
            f"{sql_str(row.get('descricao'))}, {sql_bool(row.get('status'), default=True)}, "
            f"{sql_ts(row.get('created_at'))}, {sql_ts(row.get('expiracao_data'))}, "
            f"{sql_json({'expiracao': exp_val})}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "base_id = EXCLUDED.base_id, slug = EXCLUDED.slug, titulo = EXCLUDED.titulo, is_open = EXCLUDED.is_open, "
            "data_fim = EXCLUDED.data_fim, config_json = EXCLUDED.config_json, updated_at = EXCLUDED.updated_at;"
        )

    # 19. legendarios_formularios_respostas
    for row in data["legendarios_formularios_respostas"]:
        if not row.get("person_id"):
            continue
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        resp_payload = {
            "numero_id": row.get("numero_id"),
            "cpf": row.get("cpf"),
            "data_nascimento": row.get("data_nascimento"),
            "numero_id_anterior": row.get("numero_id_anterior"),
            "cpf_anterior": row.get("cpf_anterior"),
            "data_nascimento_anterior": row.get("data_nascimento_anterior"),
            "acao": row.get("acao"),
        }
        lines.append(
            "INSERT INTO legendarios_formularios_respostas (id, workspace_id, formulario_id, person_id, "
            "respostas_json, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row['formulario_id'])}::uuid, {sql_str(target_pid)}::uuid, "
            f"{sql_json(resp_payload)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "respostas_json = EXCLUDED.respostas_json, updated_at = EXCLUDED.updated_at;"
        )

    # 20. legendarios_missoes (base-scoped)
    for row in data["legendarios_missoes"]:
        lines.append(
            "INSERT INTO legendarios_missoes (id, workspace_id, base_id, nome, descricao, data_inicio, data_fim, status, "
            "created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, "
            f"{sql_str(row.get('nome') or '', max_len=180)}, {sql_str(row.get('descricao'))}, "
            f"{sql_date(row.get('data_inicio'))}, {sql_date(row.get('data_fim'))}, "
            f"{sql_str(row.get('status') or 'PLANEJADA', max_len=40)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (id) DO UPDATE SET "
            "base_id = EXCLUDED.base_id, nome = EXCLUDED.nome, status = EXCLUDED.status, updated_at = EXCLUDED.updated_at;"
        )

    # 21. legendarios_missoes_pessoas
    for row in data["legendarios_missoes_pessoas"]:
        target_pid = person_id_map.get(str(row["person_id"]), str(row["person_id"]))
        lines.append(
            "INSERT INTO legendarios_missoes_pessoas (id, workspace_id, missao_id, person_id, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, "
            f"{sql_str(row['missao_id'])}::uuid, {sql_str(target_pid)}::uuid, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (workspace_id, missao_id, person_id) DO NOTHING;"
        )

    # 22. legendarios_configuracoes (base-scoped)
    for row in data["legendarios_configuracoes"]:
        chave, val_json = transform_config_row(row)
        lines.append(
            "INSERT INTO legendarios_configuracoes (id, workspace_id, base_id, chave, valor_json, created_at, updated_at) VALUES ("
            f"{sql_str(row['id'])}::uuid, {sql_str(ws_id)}::uuid, {sql_str(base_id)}::uuid, "
            f"{sql_str(chave, max_len=120)}, {sql_json(val_json)}, "
            f"{sql_ts(row.get('created_at'), default_now=True)}, {sql_ts(row.get('updated_at'), default_now=True)}"
            ") ON CONFLICT (workspace_id, base_id, chave) DO UPDATE SET "
            "valor_json = EXCLUDED.valor_json, updated_at = EXCLUDED.updated_at;"
        )

    lines.append("COMMIT;")
    _ = reconciled_person_ids
    return "\n".join(lines), reconciled_only


def _fetch_mysql_schema(cfg: MysqlConfig) -> dict[str, set[str]]:
    """Consulta tabelas e colunas disponíveis no schema MariaDB de origem."""
    cmd = [
        "mysql",
        f"-h{cfg.host}",
        f"-P{cfg.port}",
        f"-u{cfg.username}",
        f"-p{cfg.password}",
        "--batch",
        "--default-character-set=utf8mb4",
        "-N",
        cfg.database,
        "-e",
        (
            "SELECT TABLE_NAME, COLUMN_NAME "
            "FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() "
            "ORDER BY TABLE_NAME, ORDINAL_POSITION;"
        ),
    ]
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Erro lendo information_schema.COLUMNS: {proc.stderr.strip()}")
    schema: dict[str, set[str]] = {}
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            schema.setdefault(parts[0], set()).add(parts[1])
    return schema


def _fetch_mysql_table(
    cfg: MysqlConfig,
    table: str,
    columns: list[str],
    schema: dict[str, set[str]] | None = None,
) -> list[dict[str, str | None]]:
    resolved_schema = _fetch_mysql_schema(cfg) if schema is None else schema
    if table not in resolved_schema:
        return []
    available = resolved_schema[table]
    col_expr = ", ".join(col if col in available else f"NULL AS {col}" for col in columns)
    cmd = [
        "mysql",
        f"-h{cfg.host}",
        f"-P{cfg.port}",
        f"-u{cfg.username}",
        f"-p{cfg.password}",
        "--batch",
        "--default-character-set=utf8mb4",
        "-N",
        cfg.database,
        "-e",
        f"SELECT {col_expr} FROM {table};",
    ]
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Erro lendo MariaDB tabela {table}: {proc.stderr.strip()}")
    return parse_mysql_tsv_output(proc.stdout, columns)


def _run_psql(pg: PostgresConfig, sql: str) -> str:
    cmd = [
        "docker",
        "exec",
        "-i",
        pg.container,
        "psql",
        "-U",
        pg.username,
        "-d",
        pg.database,
        "-v",
        "ON_ERROR_STOP=1",
        "-t",
        "-A",
    ]
    proc = subprocess.run(cmd, input=sql, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Erro executando SQL no PostgreSQL: {proc.stderr.strip()}")
    return proc.stdout


def _fetch_existing_pg_users(pg: PostgresConfig) -> dict[str, tuple[str, bool]]:
    out = _run_psql(pg, "SELECT id::text, LOWER(email), is_superuser::text FROM users;")
    result: dict[str, tuple[str, bool]] = {}
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) == 3:
            uid, email, is_sup = parts
            result[email] = (uid, is_sup.lower() in {"t", "true", "1"})
    return result


def _fetch_target_workspace_context(
    pg: PostgresConfig,
    workspace_slug: str = DEFAULT_TARGET_WORKSPACE_SLUG,
) -> tuple[str, list[dict[str, str | None]], str | None, str | None]:
    ws_out = _run_psql(
        pg,
        f"SELECT id::text FROM workspaces WHERE slug = {sql_str(workspace_slug)} LIMIT 1;",
    ).strip()
    if not ws_out:
        raise RuntimeError(f"Workspace destino '{workspace_slug}' não encontrado no Postgres.")
    ws_id = ws_out.splitlines()[0].strip()

    persons_out = _run_psql(
        pg,
        f"SELECT id::text, COALESCE(user_id::text, ''), code::text, slug, COALESCE(doc_num, ''), COALESCE(ct_main_email, '') "
        f"FROM pessoas_persons WHERE workspace_id = '{ws_id}'::uuid;",
    )
    existing_persons: list[dict[str, str | None]] = []
    for line in persons_out.splitlines():
        parts = line.split("|")
        if len(parts) == 6:
            existing_persons.append(
                {
                    "id": parts[0].strip(),
                    "user_id": parts[1].strip() or None,
                    "code": parts[2].strip(),
                    "slug": parts[3].strip(),
                    "doc_num": parts[4].strip() or None,
                    "ct_main_email": parts[5].strip() or None,
                }
            )

    group_out = _run_psql(
        pg,
        f"SELECT id::text FROM pessoas_groups WHERE workspace_id = '{ws_id}'::uuid "
        "AND UPPER(name) IN ('LEGENDÁRIOS', 'LEGENDARIOS') ORDER BY created_at ASC LIMIT 1;",
    ).strip()
    group_id = group_out.splitlines()[0].strip() if group_out else None

    base_out = _run_psql(
        pg,
        f"SELECT id::text FROM legendarios_bases WHERE workspace_id = '{ws_id}'::uuid "
        f"AND slug = {sql_str(DEFAULT_BASE_SLUG)} LIMIT 1;",
    ).strip()
    base_id = base_out.splitlines()[0].strip() if base_out else None

    return ws_id, existing_persons, base_id, group_id


def _fetch_target_counts(
    pg: PostgresConfig,
    ws_id: str,
    base_id: str,
    group_id: str,
) -> dict[str, int]:
    sql = f"""
    SELECT 'workspaces', COUNT(*) FROM workspaces WHERE id = '{ws_id}'::uuid;
    SELECT 'cidades', COUNT(*) FROM legendarios_cidades;
    SELECT 'stored_files', COUNT(*) FROM stored_files WHERE workspace_id = '{ws_id}'::uuid AND storage_path LIKE 'ws/{DEFAULT_TARGET_WORKSPACE_SLUG}/legacy/%';
    SELECT 'pessoas_persons', COUNT(*) FROM pessoas_person_group_links WHERE workspace_id = '{ws_id}'::uuid AND group_id = '{group_id}'::uuid;
    SELECT 'legendarios_igrejas', COUNT(*) FROM legendarios_igrejas WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_eventos', COUNT(*) FROM legendarios_eventos WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    SELECT 'legendarios_profiles', COUNT(*) FROM legendarios_profiles WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    SELECT 'legendarios_eventos_pessoas', COUNT(*) FROM legendarios_eventos_pessoas WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_presencas', COUNT(*) FROM legendarios_presencas WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    SELECT 'legendarios_presencas_pessoas', COUNT(*) FROM legendarios_presencas_pessoas WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_setores', COUNT(*) FROM legendarios_setores WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_servos', COUNT(*) FROM legendarios_servos WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_patches', COUNT(*) FROM legendarios_patches WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    SELECT 'legendarios_patches_pessoas', COUNT(*) FROM legendarios_patches_pessoas WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_formularios', COUNT(*) FROM legendarios_formularios WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    SELECT 'legendarios_formularios_respostas', COUNT(*) FROM legendarios_formularios_respostas WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_missoes', COUNT(*) FROM legendarios_missoes WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    SELECT 'legendarios_missoes_pessoas', COUNT(*) FROM legendarios_missoes_pessoas WHERE workspace_id = '{ws_id}'::uuid;
    SELECT 'legendarios_configuracoes', COUNT(*) FROM legendarios_configuracoes WHERE workspace_id = '{ws_id}'::uuid AND base_id = '{base_id}'::uuid;
    """
    out = _run_psql(pg, sql)
    counts: dict[str, int] = {}
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) == 2 and parts[1].isdigit():
            counts[parts[0]] = int(parts[1])
    return counts


SOURCE_TABLE_COLUMNS: dict[str, list[str]] = {
    "users": ["id", "email", "hashed_password", "full_name", "avatar_url", "is_active", "created_at", "updated_at"],
    "oauth_accounts": ["id", "user_id", "provider", "provider_user_id", "created_at", "updated_at"],
    "workspaces": ["id", "name", "slug", "owner_id", "created_at", "updated_at"],
    "workspace_members": ["id", "workspace_id", "user_id", "role", "custom_role_key", "created_at", "updated_at"],
    "cidades": ["id", "nome", "uf", "codigo_ibge", "created_at", "updated_at"],
    "stored_files": [
        "id", "workspace_id", "uploaded_by_user_id", "scope", "code", "title", "filename", "content_type",
        "file_size_bytes", "storage_backend", "storage_path", "is_public", "entity_type", "entity_id",
        "category", "description", "tags", "metadata_json", "checksum_sha256", "width", "height",
        "created_at", "updated_at",
    ],
    "pessoas_persons": [
        "id", "workspace_id", "user_id", "code", "slug", "name", "profile_name", "doc_num",
        "person_type", "status", "register_date", "pf_rg", "pf_birth_date", "pf_gender",
        "ct_main_email", "ct_mobile_phone", "ct_whatsapp_phone",
        "addr_postcode", "addr_street", "addr_number", "addr_complement", "addr_neighborhood",
        "addr_city", "addr_state", "addr_ibge_code", "is_customer", "is_supplier", "is_employee",
        "is_outsourced", "is_seller", "is_driver", "is_carrier", "is_requester", "is_user",
        "is_contact", "notes", "is_trashed", "deleted_at", "deleted_by_name", "created_at", "updated_at",
    ],
    "legendarios_igrejas": ["id", "workspace_id", "nome", "nome_normalizado", "cidade_id", "chave_unica", "created_at", "updated_at"],
    "legendarios_eventos": [
        "id", "workspace_id", "numero_top", "nome", "slug", "tipo", "sem_numero", "recorrente",
        "recorrencia_dia_semana", "recorrencia_hora_inicio", "recorrencia_duracao_minutos", "evento_pai_id",
        "data_inicio", "data_fim", "data_evento", "capacidade", "local", "cidade_id", "imagem_id",
        "patch_servico_imagem_id", "descricao", "created_at", "updated_at",
    ],
    "legendarios_profiles": [
        "id", "workspace_id", "person_id", "papel", "avatar_url", "numero_id",
        "numero_patch_origem", "numero_patch_validado_em", "numero_patch_validado_por_user_id",
        "evento_top_id", "top_patch_origem", "top_patch_validado_em", "top_patch_validado_por_user_id",
        "endereco_residencial", "comercial_mesmo_residencial", "cep_comercial", "logradouro_comercial",
        "numero_comercial", "complemento_comercial", "bairro_comercial", "municipio_comercial",
        "uf_comercial", "endereco_comercial", "nome_esposa", "telefone_esposa", "igreja_id", "igreja",
        "lider_espiritual", "contato_lider", "pastor_cobertura", "contato_pastor", "celula",
        "ministerios", "cpf_revisao_pendente", "created_at", "updated_at",
    ],
    "legendarios_eventos_pessoas": ["id", "workspace_id", "evento_id", "person_id", "created_at", "updated_at"],
    "legendarios_presencas": [
        "id", "workspace_id", "legacy_id", "evento_id", "presenca_pai_id", "data_referencia",
        "expiracao", "expiracao_data", "descricao", "status", "recorrente",
        "recorrencia_dia_semana", "recorrencia_hora_inicio", "created_at", "updated_at",
    ],
    "legendarios_presencas_pessoas": ["id", "workspace_id", "presenca_id", "person_id", "created_at", "updated_at"],
    "legendarios_setores": ["id", "workspace_id", "nome", "nome_normalizado", "imagem_id", "created_at", "updated_at"],
    "legendarios_servos": [
        "id", "workspace_id", "person_id", "evento_top_id", "setor_id", "funcao",
        "observacoes", "origem", "validado_em", "validado_por_user_id", "created_at", "updated_at",
    ],
    "legendarios_patches": [
        "id", "workspace_id", "nome", "nome_normalizado", "categoria", "descricao",
        "evento_id", "imagem_id", "ativo", "created_at", "updated_at",
    ],
    "legendarios_patches_pessoas": [
        "id", "workspace_id", "patch_id", "person_id", "origem", "validado_em",
        "validado_por_user_id", "observacoes", "created_at", "updated_at",
    ],
    "legendarios_formularios": [
        "id", "workspace_id", "codigo", "slug", "titulo", "tipo", "descricao",
        "status", "expiracao", "expiracao_data", "created_at", "updated_at",
    ],
    "legendarios_formularios_respostas": [
        "id", "workspace_id", "formulario_id", "person_id", "numero_id", "cpf",
        "data_nascimento", "numero_id_anterior", "cpf_anterior", "data_nascimento_anterior",
        "acao", "created_at", "updated_at",
    ],
    "legendarios_missoes": ["id", "workspace_id", "nome", "descricao", "data_inicio", "data_fim", "status", "created_at", "updated_at"],
    "legendarios_missoes_pessoas": ["id", "workspace_id", "missao_id", "person_id", "created_at", "updated_at"],
    "legendarios_configuracoes": ["id", "workspace_id", "chave", "valor", "created_at", "updated_at"],
}


def run_etl(
    *,
    vdm_env: str,
    sf_env: str,
    pg_container: str,
    vdm_media_dir: str,
    sf_uploads_dir: str,
    dry_run: bool,
) -> EtlReport:
    """Executa extração, migração de mídias, carga SQL idempotente e conciliação."""
    vdm_vars = parse_dotenv_file(vdm_env)
    sf_vars = parse_dotenv_file(sf_env)

    mysql_cfg = MysqlConfig(
        host=vdm_vars.get("DB_HOST", "127.0.0.1"),
        port=vdm_vars.get("DB_PORT", "3306"),
        database=vdm_vars.get("DB_DATABASE", "vdm_dev_db"),
        username=vdm_vars.get("DB_USERNAME", ""),
        password=vdm_vars.get("DB_PASSWORD", ""),
    )
    pg_cfg = PostgresConfig(
        container=pg_container,
        database=sf_vars.get("POSTGRES_DB", "softforge_dev"),
        username=sf_vars.get("POSTGRES_USER", "softforge_dev"),
    )

    mysql_schema = _fetch_mysql_schema(mysql_cfg)
    data: dict[str, list[dict[str, str | None]]] = {}
    for table, cols in SOURCE_TABLE_COLUMNS.items():
        data[table] = _fetch_mysql_table(mysql_cfg, table, cols, schema=mysql_schema)

    ws_id, existing_persons, existing_base_id, existing_group_id = _fetch_target_workspace_context(
        pg_cfg, DEFAULT_TARGET_WORKSPACE_SLUG
    )
    ws_slug = DEFAULT_TARGET_WORKSPACE_SLUG
    base_id = existing_base_id or str(
        uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id}:base:{DEFAULT_BASE_SLUG}")
    )
    group_id = existing_group_id or str(
        uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id}:group:{LEGENDARIOS_GROUP_NAME}")
    )

    media_items, avatar_url_map, file_meta_map = prepare_media_plan(
        data["stored_files"],
        Path(vdm_media_dir),
        Path(sf_uploads_dir),
        ws_slug,
    )
    copied, already, missing = execute_media_copy(media_items, dry_run=dry_run)

    existing_pg_users = _fetch_existing_pg_users(pg_cfg)
    user_id_map_preview, _ = build_user_id_map(data["users"], existing_pg_users)
    person_id_map_preview, _slugs, _mc = build_person_id_map(
        data["pessoas_persons"],
        user_id_map_preview,
        existing_persons,
    )
    sql_script, reconciled_users = generate_migration_sql(
        data,
        existing_pg_users,
        avatar_url_map,
        file_meta_map,
        target_workspace_id=ws_id,
        target_workspace_slug=ws_slug,
        target_base_id=base_id,
        target_group_id=group_id,
        existing_persons=existing_persons,
    )

    source_counts = {table: len(rows) for table, rows in data.items()}
    report = EtlReport(
        dry_run=dry_run,
        workspace_id=ws_id,
        workspace_slug=ws_slug,
        base_id=base_id,
        base_slug=DEFAULT_BASE_SLUG,
        reconciled_users=reconciled_users,
        reconciled_persons={k: v for k, v in person_id_map_preview.items() if k != v},
        media_total=len(media_items),
        media_copied=copied,
        media_already_synced=already,
        media_missing_source=missing,
        source_counts=source_counts,
    )

    if dry_run:
        return report

    _run_psql(pg_cfg, sql_script)
    target_counts = _fetch_target_counts(pg_cfg, ws_id, base_id, group_id)
    report.target_counts = target_counts

    for table, src_cnt in source_counts.items():
        if table in {"users", "oauth_accounts", "workspace_members", "workspaces"}:
            continue
        tgt_cnt = target_counts.get(table, -1)
        if tgt_cnt != src_cnt:
            report.mismatches.append(f"{table}: origem={src_cnt} != destino={tgt_cnt}")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ETL idempotente MariaDB (VDM) -> PostgreSQL (SoftForge)")
    parser.add_argument("--vdm-env", default=DEFAULT_VDM_ENV)
    parser.add_argument("--sf-env", default=DEFAULT_SF_ENV)
    parser.add_argument("--pg-container", default=DEFAULT_PG_CONTAINER)
    parser.add_argument("--vdm-media-dir", default=DEFAULT_VDM_MEDIA_DIR)
    parser.add_argument("--sf-uploads-dir", default=DEFAULT_SF_UPLOADS_DIR)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report-json", default="")
    args = parser.parse_args(argv)

    report = run_etl(
        vdm_env=args.vdm_env,
        sf_env=args.sf_env,
        pg_container=args.pg_container,
        vdm_media_dir=args.vdm_media_dir,
        sf_uploads_dir=args.sf_uploads_dir,
        dry_run=bool(args.dry_run),
    )

    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        **report.to_dict(),
    }
    output_text = json.dumps(payload, indent=2, ensure_ascii=False)
    print(output_text)
    if args.report_json:
        Path(args.report_json).write_text(output_text + "\n", encoding="utf-8")

    if report.mismatches:
        print("ERRO: Divergência na conciliação:", report.mismatches, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
