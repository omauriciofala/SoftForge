#!/usr/bin/env python3
"""ETL idempotente — Onda 1: RDO (SQLite produção) -> SoftForge (PostgreSQL + Storage).

Executa no host com acesso read-only ao SQLite de produção (`/var/www/rdo.redepronta.com/data/rdo.db`)
e acesso direto aos diretórios de mídia (`/var/repo/rdo.redepronta.com` -> `/var/repo/{dev-sf,sf}.redepronta.com/uploads`)
para criar hardlinks com 0 bytes extras no SSD, enviando a carga transacional em lote para o
PostgreSQL via `asyncpg` (dentro do container `softforge-{env}-api` ou via `--database-url`).

Uso:
  python3 tools/scripts/migrate_rdo_to_softforge.py --env dev --dry-run
  python3 tools/scripts/migrate_rdo_to_softforge.py --env dev --apply
  python3 tools/scripts/migrate_rdo_to_softforge.py --env prod --workspace-slug rdp --apply
  python3 tools/scripts/migrate_rdo_to_softforge.py --env dev --delta-since-seq 178500 --apply
"""

from __future__ import annotations

import argparse
import base64
import errno
import gzip
import hashlib
import hmac
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlsplit

import bcrypt

DEFAULT_SQLITE_PATH = "/var/www/rdo.redepronta.com/data/rdo.db"
DEFAULT_MEDIA_ROOT = "/var/repo/rdo.redepronta.com"
DEFAULT_WORKSPACE_SLUG = "rdp"
DEFAULT_PROD_ENV_FILE = "/var/www/sf.redepronta.com/.env.prod"

CONTAINER_BY_ENV: dict[str, str] = {
    "dev": "softforge-dev-api",
    "prod": "softforge-prod-api",
}

UPLOADS_ROOT_BY_ENV: dict[str, str] = {
    "dev": "/var/repo/dev-sf.redepronta.com/uploads",
    "prod": "/var/repo/sf.redepronta.com/uploads",
}

EXPECTED_RDO_TABLES: tuple[str, ...] = (
    "rdo_user_profiles",
    "rdo_obras",
    "rdo_pessoa_obras",
    "rdo_pessoa_obra_grupos",
    "rdo_materiais_mestre",
    "rdo_materiais_grade",
    "rdo_servicos_mestre",
    "rdo_servicos_grade",
    "rdo_servicos_grade_materiais",
    "rdo_tipos_cabo",
    "rdo_tipos_cabo_materiais",
    "rdo_lotes_cabo",
    "rdo_kits_fusao",
    "rdo_kits_fusao_materiais",
    "rdo_kits_fusao_servicos",
    "rdo_kits_lancamento",
    "rdo_kits_lancamento_materiais",
    "rdo_kits_lancamento_servicos",
    "rdo_projeto_elementos",
    "rdo_projeto_elementos_historico",
    "rdo_mensais",
    "rdo_diarios",
    "rdo_valores",
    "rdo_trechos",
    "rdo_painel_itens",
    "rdo_documentos_fiscais",
    "rdo_movimentacoes_materiais",
    "rdo_whatsapp_importacoes",
    "rdo_evidencias",
    "rdo_sync_state",
)

NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
MULTI_DASH_RE = re.compile(r"-{2,}")
SAFE_FILE_RE = re.compile(r"[^\w.\-]+")


def normalize_br_phone_key(raw: str | None) -> str:
    """Normaliza telefone BR para `DDD (2 dígitos) + últimos 8 dígitos` (10 dígitos canônicos)."""
    digits = re.sub(r"\D+", "", str(raw or ""))
    if digits.startswith("55") and len(digits) >= 12:
        digits = digits[2:]
    if len(digits) < 10:
        return ""
    return f"{digits[:2]}{digits[-8:]}"


def slugify_kebab(value: str | None, *, max_length: int = 120, fallback: str = "item") -> str:
    raw = str(value or "").strip() or fallback
    norm = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii").lower()
    cleaned = NON_ALNUM_RE.sub("-", norm).strip("-")
    cleaned = MULTI_DASH_RE.sub("-", cleaned)
    if max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip("-")
    return cleaned or fallback[:max_length]


def sanitize_filename(filename: str) -> str:
    clean = SAFE_FILE_RE.sub("_", str(filename or "").strip())
    return clean[:140] or "evidencia.bin"


def stable_uuid(existing: str | None, ws_id: str, table: str, legacy_id: Any) -> str:
    if existing:
        try:
            return str(uuid.UUID(str(existing).strip()))
        except ValueError:
            pass
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"rdo:{ws_id}:{table}:{legacy_id}"))


def derive_prestador_bcrypt_hash(ws_id: str, legacy_pessoa_id: int, pessoa_uuid: str) -> str:
    """Deriva hash bcrypt inicial determinístico sem imprimir ou expor senha em logs."""
    seed = f"rdo-prestador-v1:{ws_id}:{legacy_pessoa_id}:{pessoa_uuid}".encode()
    derived_secret = hmac.new(seed, b"softforge-rdo-initial-credential", hashlib.sha256).hexdigest()[:32]
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(derived_secret.encode("utf-8"), salt).decode("utf-8")


def _extract_year_month(row: dict[str, Any]) -> tuple[str, str]:
    for field in ("data_msg", "data_hora", "created_at", "criado_em"):
        raw = str(row.get(field) or "").strip()
        m = re.match(r"^(\d{4})-(\d{2})", raw)
        if m:
            return m.group(1), m.group(2)
    now = datetime.now(UTC)
    return f"{now.year:04d}", f"{now.month:02d}"


def resolve_legacy_media_source(media_root: Path, arquivo_path: str | None) -> Path | None:
    """Localiza o arquivo físico no repositório RDO legado sem escapar de `media_root`."""
    raw = str(arquivo_path or "").strip()
    if not raw:
        return None
    rel = raw.lstrip("/")
    candidates: list[Path] = [media_root / rel]
    if rel.startswith("static/uploads/"):
        candidates.append(media_root / "uploads" / rel[len("static/uploads/") :])
    if not rel.startswith(("uploads/", "whatsapp_hub/")):
        candidates.append(media_root / "uploads" / rel)
        candidates.append(media_root / "whatsapp_hub" / rel)
    root_resolved = media_root.resolve()
    for cand in candidates:
        try:
            resolved = cand.resolve()
            if resolved.is_relative_to(root_resolved) and resolved.is_file():
                return resolved
        except OSError:
            continue
    return None


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# =============================================================================
# 1. Extração estritamente READ-ONLY do SQLite de produção do RDO
# =============================================================================
ALL_SQLITE_DOMAIN_TABLES: tuple[str, ...] = (
    "usuarios",
    "pessoas",
    "obras",
    "pessoa_obras",
    "pessoa_obra_grupos",
    "materiais_catalogo_mestre",
    "materiais_catalogo",
    "servicos_catalogo_mestre",
    "servicos_catalogo",
    "servicos_catalogo_materiais",
    "tipos_cabo",
    "tipos_cabo_materiais",
    "lotes_cabo",
    "kits_elementos_fusao",
    "kits_elementos_fusao_materiais",
    "kits_elementos_fusao_servicos",
    "kits_lancamento",
    "kits_lancamento_materiais",
    "kits_lancamento_servicos",
    "projeto_elementos",
    "projeto_elementos_historico",
    "rdo_mensais",
    "rdo_diarios",
    "rdo_valores",
    "rdo_trechos",
    "painel_itens",
    "documentos_fiscais",
    "movimentacoes_materiais",
    "whatsapp_importacoes",
    "whatsapp_evidencias",
)

DELTA_FILTERABLE_LEAF_TABLES = frozenset({"rdo_valores", "rdo_trechos", "whatsapp_evidencias"})


def extract_rdo_sqlite_readonly(
    sqlite_path: Path,
    *,
    delta_since_seq: int | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]], int]:
    """Lê todas as tabelas de domínio e metadados `sf_stored_files` em modo estritamente read-only."""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"Banco SQLite não encontrado: {sqlite_path}")

    uri = f"file:{sqlite_path}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        existing_tables = {
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        last_sqlite_seq = 0
        delta_ids_by_table: dict[str, set[int]] = {}
        if "sf_sync_journal" in existing_tables:
            row_seq = cur.execute("SELECT COALESCE(MAX(seq), 0) FROM sf_sync_journal").fetchone()
            last_sqlite_seq = int(row_seq[0] or 0)
            if delta_since_seq is not None:
                for jr in cur.execute(
                    "SELECT DISTINCT table_name, record_id FROM sf_sync_journal WHERE seq > ?",
                    (int(delta_since_seq),),
                ).fetchall():
                    if jr[0] and jr[1] is not None:
                        delta_ids_by_table.setdefault(str(jr[0]), set()).add(int(jr[1]))

        data: dict[str, list[dict[str, Any]]] = {}
        for tbl in ALL_SQLITE_DOMAIN_TABLES:
            if tbl not in existing_tables:
                data[tbl] = []
                continue
            if delta_since_seq is not None and tbl in DELTA_FILTERABLE_LEAF_TABLES:
                changed_ids = sorted(delta_ids_by_table.get(tbl, set()))
                if not changed_ids:
                    data[tbl] = []
                    continue
                rows_acc: list[dict[str, Any]] = []
                chunk_size = 500
                for start in range(0, len(changed_ids), chunk_size):
                    chunk = changed_ids[start : start + chunk_size]
                    placeholders = ",".join("?" for _ in chunk)
                    q = f'SELECT * FROM "{tbl}" WHERE id IN ({placeholders}) ORDER BY id ASC'
                    rows_acc.extend(dict(r) for r in cur.execute(q, chunk).fetchall())
                data[tbl] = rows_acc
            else:
                data[tbl] = [
                    dict(r)
                    for r in cur.execute(f'SELECT * FROM "{tbl}" ORDER BY id ASC').fetchall()
                ]

        sf_files_index: dict[str, dict[str, Any]] = {}
        if "sf_stored_files" in existing_tables:
            for r in cur.execute("SELECT * FROM sf_stored_files").fetchall():
                rec = dict(r)
                if rec.get("uuid"):
                    sf_files_index[f"uuid:{rec['uuid']}"] = rec
                if rec.get("storage_path"):
                    sf_files_index[f"path:{rec['storage_path']}"] = rec

        return data, sf_files_index, last_sqlite_seq
    finally:
        con.close()


# =============================================================================
# 2. Comunicação com PostgreSQL (via container softforge-{env}-api ou asyncpg local)
# =============================================================================
def resolve_prod_database_url_from_env_file(
    env_file: Path = Path(DEFAULT_PROD_ENV_FILE),
) -> str:
    """Lê credenciais de `.env.prod` sem logar segredos e monta URL para `softforge-prod-postgres`."""
    if not env_file.is_file():
        raise FileNotFoundError(f"Arquivo de ambiente de produção não encontrado: {env_file}")

    env_vals: dict[str, str] = {}
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        env_vals[key] = val

    explicit_url = env_vals.get("DATABASE_URL", "").strip()
    if explicit_url:
        return explicit_url.replace("@postgres:", "@softforge-prod-postgres:")

    pg_user = env_vals.get("POSTGRES_USER", "").strip() or "softforge"
    pg_pass = env_vals.get("POSTGRES_PASSWORD", "").strip()
    pg_db = env_vals.get("POSTGRES_DB", "").strip() or "softforge_db"
    pg_port = env_vals.get("POSTGRES_PORT", "").strip() or "5432"
    if not pg_pass:
        raise RuntimeError("POSTGRES_PASSWORD ausente no arquivo de ambiente de produção.")
    return (
        f"postgresql+asyncpg://{quote_plus(pg_user)}:{quote_plus(pg_pass)}"
        f"@softforge-prod-postgres:{pg_port}/{quote_plus(pg_db)}"
    )


def _redact_db_secret(text: str, database_url: str | None) -> str:
    if not text or not database_url:
        return text
    cleaned = text.replace(database_url, "<REDACTED_DATABASE_URL>")
    try:
        parsed = urlsplit(database_url)
        if parsed.password:
            cleaned = cleaned.replace(parsed.password, "***")
            cleaned = cleaned.replace(quote_plus(parsed.password), "***")
    except Exception:
        pass
    return cleaned


def _run_remote_async_script(
    *,
    env_name: str,
    database_url: str | None,
    code: str,
    payload_obj: dict[str, Any],
    exec_container: str | None = None,
) -> dict[str, Any]:
    """Executa um script Python/asyncpg no container da API (ou localmente se `--database-url` e asyncpg)."""
    wire_payload = dict(payload_obj)
    if database_url:
        wire_payload["_database_url_override"] = database_url

    raw_bytes = gzip.compress(json.dumps(wire_payload, ensure_ascii=False).encode("utf-8"))
    b64_payload = base64.b64encode(raw_bytes).decode("ascii")

    wrapper = (
        "import asyncio, base64, gzip, json, os, sys\n"
        "PAYLOAD = json.loads(gzip.decompress(base64.b64decode(sys.stdin.read().strip())).decode('utf-8'))\n"
        "_db_override = PAYLOAD.pop('_database_url_override', None)\n"
        "if _db_override:\n"
        "    os.environ['DATABASE_URL'] = _db_override\n"
        + code
        + "\nres = asyncio.run(main_async(PAYLOAD))\n"
        + "print(json.dumps(res, ensure_ascii=False))\n"
    )

    container = exec_container or CONTAINER_BY_ENV[env_name]
    use_local = False
    if database_url and exec_container is None:
        try:
            import asyncpg  # noqa: F401

            use_local = True
        except ImportError:
            use_local = False

    if use_local:
        proc = subprocess.run(
            [sys.executable, "-c", wrapper],
            input=b64_payload,
            capture_output=True,
            text=True,
            check=False,
        )
    else:
        proc = subprocess.run(
            ["docker", "exec", "-i", container, "python3", "-c", wrapper],
            input=b64_payload,
            capture_output=True,
            text=True,
            check=False,
        )

    if proc.returncode != 0:
        err = _redact_db_secret(proc.stderr.strip() or proc.stdout.strip(), database_url)
        raise RuntimeError(f"Falha ao executar operação no PostgreSQL ({env_name}):\n{err}")

    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError("Nenhuma saída JSON recebida do processo PostgreSQL.")
    return json.loads(lines[-1])


PRESCAN_CODE = r'''
import os
import re
import asyncpg

async def main_async(payload):
    db_url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(db_url)
    try:
        tx = conn.transaction(readonly=True)
        await tx.start()
        try:
            ws = await conn.fetchrow(
                "SELECT id, slug, name FROM workspaces WHERE slug = $1",
                payload["workspace_slug"],
            )
            if ws is None:
                raise RuntimeError(f"Workspace '{payload['workspace_slug']}' não encontrado.")
            ws_id = ws["id"]

            expected_rdo_tables = list(payload.get("expected_rdo_tables") or [])
            present_tables_rows = await conn.fetch(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = ANY($1::text[])
                """,
                expected_rdo_tables,
            )
            present_tables = {str(r["table_name"]) for r in present_tables_rows}
            missing_rdo_tables = [t for t in expected_rdo_tables if t not in present_tables]
            schema_0118_applied = len(missing_rdo_tables) == 0 and len(expected_rdo_tables) > 0

            sf_rows = await conn.fetch(
                "SELECT id, checksum_sha256, code FROM stored_files WHERE workspace_id = $1",
                ws_id,
            )
            sha_map = {}
            max_code_num = 0
            for r in sf_rows:
                sha = (r["checksum_sha256"] or "").strip().lower()
                if sha and sha not in sha_map:
                    sha_map[sha] = str(r["id"])
                code = str(r["code"] or "")
                m = re.match(r"^ARQ-(\d+)$", code.strip().upper())
                if m:
                    num = int(m.group(1))
                    if num > max_code_num:
                        max_code_num = num

            return {
                "workspace_id": str(ws_id),
                "workspace_slug": ws["slug"],
                "existing_sha_to_file_id": sha_map,
                "existing_stored_files_count": len(sf_rows),
                "max_arq_code": max_code_num,
                "schema_0118_applied": schema_0118_applied,
                "missing_rdo_tables_count": len(missing_rdo_tables),
            }
        finally:
            await tx.rollback()
    finally:
        await conn.close()
'''


def prepare_media_hardlinks(
    evidencias: list[dict[str, Any]],
    sf_files_index: dict[str, dict[str, Any]],
    existing_sha_to_file_id: dict[str, str],
    max_arq_code: int,
    *,
    workspace_id: str,
    media_root: Path,
    uploads_root: Path,
    apply_mode: bool,
) -> tuple[
    list[dict[str, Any]],
    dict[int, tuple[str | None, str | None]],
    dict[str, int],
]:
    """Resolve mídias de `whatsapp_evidencias`, deduplica por SHA-256 e cria hardlinks no host."""
    sha_to_file_id = dict(existing_sha_to_file_id)
    new_stored_files: list[dict[str, Any]] = []
    evidencia_media_map: dict[int, tuple[str | None, str | None]] = {}
    used_file_ids: set[str] = set(existing_sha_to_file_id.values())

    next_code_num = max_arq_code
    media_reused = 0
    media_hardlinked = 0
    media_copied = 0
    media_missing = 0

    for ev in evidencias:
        ev_id = int(ev["id"])
        raw_path = ev.get("arquivo_path")
        src_path = resolve_legacy_media_source(media_root, raw_path)

        sf_meta = None
        if ev.get("stored_file_uuid"):
            sf_meta = sf_files_index.get(f"uuid:{ev['stored_file_uuid']}")
        if sf_meta is None and raw_path:
            sf_meta = sf_files_index.get(f"path:{raw_path}")

        sha = str((sf_meta or {}).get("checksum_sha256") or "").strip().lower()

        if src_path is None:
            if sha and sha in sha_to_file_id:
                media_reused += 1
                evidencia_media_map[ev_id] = (sha_to_file_id[sha], sha)
            else:
                media_missing += 1
                evidencia_media_map[ev_id] = (None, sha or None)
            continue

        if not sha:
            sha = compute_file_sha256(src_path)

        if sha in sha_to_file_id:
            media_reused += 1
            evidencia_media_map[ev_id] = (sha_to_file_id[sha], sha)
            continue

        # Novo arquivo físico: cria hardlink em uploads_root/ws/<ws_id>/rdo/<yyyy>/<mm>/<sha16>_<safe_name>
        yyyy, mm = _extract_year_month(ev)
        orig_name = str(ev.get("arquivo_nome") or src_path.name or "evidencia.jpg").strip()
        safe_name = sanitize_filename(orig_name)
        rel_storage_path = f"ws/{workspace_id}/rdo/{yyyy}/{mm}/{sha[:16]}_{safe_name}"
        dst_path = uploads_root / rel_storage_path

        if apply_mode:
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            if dst_path.exists():
                media_hardlinked += 1
            else:
                try:
                    os.link(src_path, dst_path)
                    media_hardlinked += 1
                except OSError as exc:
                    if exc.errno == errno.EXDEV:
                        shutil.copy2(src_path, dst_path)
                        media_copied += 1
                    elif exc.errno == errno.EEXIST:
                        media_hardlinked += 1
                    else:
                        raise
            try:
                os.chmod(dst_path, 0o644)
            except PermissionError:
                pass
        else:
            media_hardlinked += 1

        # Gera ID e código ARQ-XXXX único
        candidate_fid = None
        if ev.get("stored_file_uuid"):
            try:
                cand = str(uuid.UUID(str(ev["stored_file_uuid"]).strip()))
                if cand not in used_file_ids:
                    candidate_fid = cand
            except ValueError:
                candidate_fid = None
        file_id = candidate_fid or str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"rdo:{workspace_id}:stored_file:{sha}")
        )
        if file_id in used_file_ids:
            file_id = str(uuid.uuid4())
        used_file_ids.add(file_id)

        next_code_num += 1
        code = f"ARQ-{next_code_num:04d}"

        size_bytes = int(
            (sf_meta or {}).get("file_size_bytes")
            or ev.get("tamanho_bytes")
            or src_path.stat().st_size
        )
        content_type = (
            str((sf_meta or {}).get("content_type") or "").strip()
            or mimetypes.guess_type(orig_name)[0]
            or "application/octet-stream"
        )
        width = (sf_meta or {}).get("width")
        height = (sf_meta or {}).get("height")

        sha_to_file_id[sha] = file_id
        evidencia_media_map[ev_id] = (file_id, sha)
        new_stored_files.append(
            {
                "id": file_id,
                "code": code,
                "filename": orig_name[:255],
                "content_type": content_type[:100],
                "file_size_bytes": size_bytes,
                "storage_path": rel_storage_path[:500],
                "checksum_sha256": sha,
                "width": int(width) if width is not None else None,
                "height": int(height) if height is not None else None,
                "entity_id": stable_uuid(ev.get("uuid"), workspace_id, "whatsapp_evidencias", ev_id),
                "created_at": ev.get("created_at") or ev.get("criado_em"),
                "updated_at": ev.get("updated_at") or ev.get("created_at") or ev.get("criado_em"),
            }
        )

    return (
        new_stored_files,
        evidencia_media_map,
        {
            "media_reused": media_reused,
            "media_hardlinked": media_hardlinked,
            "media_copied": media_copied,
            "media_missing": media_missing,
        },
    )


# =============================================================================
# 3. Loader transacional assíncrono em PostgreSQL (asyncpg)
# =============================================================================
POSTGRES_APPLY_CODE = r'''
import json
import os
import re
import unicodedata
import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import asyncpg

TZ_SP = ZoneInfo("America/Sao_Paulo")
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
MULTI_DASH_RE = re.compile(r"-{2,}")


def norm_phone_key(raw):
    d = re.sub(r"\D+", "", str(raw or ""))
    if d.startswith("55") and len(d) >= 12:
        d = d[2:]
    if len(d) < 10:
        return ""
    return f"{d[:2]}{d[-8:]}"


def norm_upper(val, max_len=255):
    if val is None:
        return None
    s = re.sub(r"\s+", " ", str(val).strip()).upper()
    if not s:
        return None
    return s[:max_len]


def slugify(val, max_len=120, fallback="item"):
    raw = str(val or "").strip() or fallback
    norm = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii").lower()
    cleaned = NON_ALNUM_RE.sub("-", norm).strip("-")
    cleaned = MULTI_DASH_RE.sub("-", cleaned)
    if max_len > 0 and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("-")
    return cleaned or fallback[:max_len]


def parse_dt(val, fallback):
    if not val:
        return fallback
    s = str(val).strip()
    if not s or s.startswith("0000-00-00"):
        return fallback
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ_SP)
        return dt.astimezone(UTC)
    except ValueError:
        return fallback


def stable_uuid(existing, ws_id_str, table, legacy_id):
    if existing:
        try:
            return uuid.UUID(str(existing).strip())
        except ValueError:
            pass
    return uuid.uuid5(uuid.NAMESPACE_URL, f"rdo:{ws_id_str}:{table}:{legacy_id}")


def as_bool(val, default=False):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    return str(val).strip().lower() in {"1", "true", "t", "yes", "sim"}


def as_float(val, default=0.0):
    if val is None or val == "":
        return default
    return float(val)


def as_opt_float(val):
    if val is None or val == "":
        return None
    return float(val)


def as_int(val, default=0):
    if val is None or val == "":
        return default
    return int(val)


def as_opt_int(val):
    if val is None or val == "":
        return None
    return int(val)


def trunc(val, max_len):
    if val is None:
        return None
    s = str(val)
    return s[:max_len]


async def main_async(payload):
    db_url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(db_url)
    now_utc = datetime.now(UTC)
    apply_mode = bool(payload["apply"])
    ws_slug = payload["workspace_slug"]
    data = payload["data"]
    prestador_hashes = payload["prestador_hashes"]
    new_stored_files = payload["new_stored_files"]
    ev_media_map = {int(k): v for k, v in payload["evidencia_media_map"].items()}
    media_stats = payload["media_stats"]
    last_sqlite_seq = int(payload["last_sqlite_seq"])
    delta_since_seq = payload.get("delta_since_seq")

    try:
        ws_row = await conn.fetchrow("SELECT id, slug, owner_id FROM workspaces WHERE slug = $1", ws_slug)
        if ws_row is None:
            raise RuntimeError(f"Workspace '{ws_slug}' não encontrado.")
        ws_id = ws_row["id"]
        ws_id_str = str(ws_id)
        fallback_owner_id = ws_row["owner_id"]

        tx = conn.transaction()
        await tx.start()
        try:
            # 0. Habilitar slice rdo em workspace_slice_configs
            await conn.execute(
                """
                INSERT INTO workspace_slice_configs (id, workspace_id, slice_id, is_enabled, audit_mutations, emit_webhooks, custom_params, created_at, updated_at)
                VALUES ($1, $2, 'rdo', TRUE, TRUE, TRUE, '{}'::json, $3, $3)
                ON CONFLICT (workspace_id, slice_id) DO UPDATE SET is_enabled = TRUE, updated_at = EXCLUDED.updated_at
                """,
                uuid.uuid4(),
                ws_id,
                now_utc,
            )

            # 1. Reconciliação dos 4 usuários Staff (usuarios)
            existing_users_rows = await conn.fetch("SELECT id, email, hashed_password, full_name, is_active, is_superuser FROM users")
            users_by_email = {str(r["email"]).strip().lower(): dict(r) for r in existing_users_rows if r["email"]}
            users_by_id = {r["id"]: dict(r) for r in existing_users_rows}

            existing_members_rows = await conn.fetch(
                "SELECT id, user_id, role, allowed_modules, custom_role_key FROM workspace_members WHERE workspace_id = $1",
                ws_id,
            )
            members_by_uid = {r["user_id"]: dict(r) for r in existing_members_rows}

            existing_profiles_rows = await conn.fetch(
                "SELECT id, user_id, person_id, legacy_usuario_id, legacy_pessoa_id, login_alias FROM rdo_user_profiles WHERE workspace_id = $1",
                ws_id,
            )
            profiles_by_uid = {r["user_id"]: dict(r) for r in existing_profiles_rows}
            used_aliases_lower = {
                str(r["login_alias"]).strip().lower(): r["user_id"]
                for r in existing_profiles_rows
                if r.get("login_alias")
            }

            def allocate_alias(raw_alias, uid):
                base = slugify(raw_alias, max_len=150, fallback="user")
                cand = base
                idx = 2
                while cand in used_aliases_lower and used_aliases_lower[cand] != uid:
                    cand = f"{base[:140]}-{idx}"
                    idx += 1
                used_aliases_lower[cand] = uid
                return cand

            usuario_id_to_user_uuid = {}
            users_reconciled = 0
            users_created = 0

            for u in data["usuarios"]:
                leg_uid = int(u["id"])
                email = str(u.get("email") or "").strip().lower()
                if not email:
                    login_raw = str(u.get("login") or f"usuario-{leg_uid}").strip().lower()
                    email = login_raw if "@" in login_raw else f"{slugify(login_raw)}@rdo.redepronta.com"
                nome = str(u.get("nome") or email.split("@")[0]).strip()
                perfil = str(u.get("perfil") or "operador").strip().lower()
                if perfil not in {"admin", "encarregado", "operador"}:
                    perfil = "operador"
                ativo = as_bool(u.get("ativo"), True)
                created_at = parse_dt(u.get("created_at"), now_utc)
                updated_at = parse_dt(u.get("updated_at"), created_at)
                senha_hash = str(u.get("senha_hash") or "").strip() or None

                existing_u = users_by_email.get(email)
                if existing_u is not None:
                    sf_uid = existing_u["id"]
                    users_reconciled += 1
                    # Preserva usuário existente (ex.: milena@redepronta.com) sem sobrescrever senha já definida
                    if not existing_u.get("hashed_password") and senha_hash:
                        await conn.execute(
                            "UPDATE users SET hashed_password = $1, updated_at = $2 WHERE id = $3",
                            senha_hash,
                            now_utc,
                            sf_uid,
                        )
                else:
                    sf_uid = stable_uuid(u.get("uuid"), ws_id_str, "usuarios", leg_uid)
                    if sf_uid in users_by_id:
                        sf_uid = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO users (id, email, hashed_password, full_name, is_active, is_superuser, table_columns_config, created_at, updated_at)
                        VALUES ($1, $2, $3, $4, $5, FALSE, '{}'::json, $6, $7)
                        ON CONFLICT (email) DO UPDATE SET
                            hashed_password = COALESCE(users.hashed_password, EXCLUDED.hashed_password),
                            updated_at = EXCLUDED.updated_at
                        """,
                        sf_uid,
                        email,
                        senha_hash,
                        nome[:120],
                        ativo,
                        created_at,
                        updated_at,
                    )
                    users_created += 1
                    users_by_email[email] = {"id": sf_uid, "email": email, "hashed_password": senha_hash}
                    users_by_id[sf_uid] = users_by_email[email]

                usuario_id_to_user_uuid[leg_uid] = sf_uid

                # Garante WorkspaceMember em rdp (allowed_modules=["rdo"] para novos não-owners)
                # NOTA: SQLAlchemy Enum(WorkspaceRole) armazena nomes em MAIÚSCULAS (OWNER/ADMIN/MEMBER/VIEWER).
                wm = members_by_uid.get(sf_uid)
                desired_ws_role = "ADMIN" if perfil == "admin" else "MEMBER"
                if wm is None:
                    await conn.execute(
                        """
                        INSERT INTO workspace_members (id, workspace_id, user_id, role, custom_role_key, allowed_modules, open_tabs, created_at, updated_at)
                        VALUES ($1, $2, $3, $4, $5, $6::json, '[]'::json, $7, $8)
                        ON CONFLICT (workspace_id, user_id) DO NOTHING
                        """,
                        uuid.uuid4(),
                        ws_id,
                        sf_uid,
                        desired_ws_role,
                        perfil,
                        json.dumps(["rdo"]),
                        created_at,
                        now_utc,
                    )
                else:
                    cur_role_raw = str(wm["role"] or "")
                    if cur_role_raw != cur_role_raw.upper() and cur_role_raw.upper() in {"OWNER", "ADMIN", "MEMBER", "VIEWER"}:
                        await conn.execute(
                            "UPDATE workspace_members SET role = $1, updated_at = $2 WHERE id = $3",
                            cur_role_raw.upper(),
                            now_utc,
                            wm["id"],
                        )
                    if cur_role_raw.upper() != "OWNER":
                        cur_mods = wm.get("allowed_modules")
                        if isinstance(cur_mods, str):
                            try:
                                cur_mods = json.loads(cur_mods)
                            except Exception:
                                cur_mods = None
                        if isinstance(cur_mods, list) and "rdo" not in [str(m).lower() for m in cur_mods]:
                            next_mods = [*cur_mods, "rdo"]
                            await conn.execute(
                                "UPDATE workspace_members SET allowed_modules = $1::json, updated_at = $2 WHERE id = $3",
                                json.dumps(next_mods),
                                now_utc,
                                wm["id"],
                            )

                # Upsert RdoUserProfile para staff
                raw_alias = str(u.get("login") or "").strip().lower()
                if "@" in raw_alias:
                    raw_alias = raw_alias.split("@", 1)[0]
                login_alias = allocate_alias(raw_alias or nome, sf_uid)
                existing_prof = profiles_by_uid.get(sf_uid)
                prof_id = existing_prof["id"] if existing_prof else stable_uuid(None, ws_id_str, "rdo_profile_usuario", leg_uid)
                await conn.execute(
                    """
                    INSERT INTO rdo_user_profiles (
                        id, workspace_id, user_id, person_id, legacy_usuario_id, legacy_pessoa_id,
                        perfil, login_alias, apelido_rdo, ativo, created_at, updated_at
                    )
                    VALUES ($1, $2, $3, NULL, $4, NULL, $5, $6, $7, $8, $9, $10)
                    ON CONFLICT (workspace_id, user_id) DO UPDATE SET
                        legacy_usuario_id = EXCLUDED.legacy_usuario_id,
                        perfil = EXCLUDED.perfil,
                        login_alias = COALESCE(rdo_user_profiles.login_alias, EXCLUDED.login_alias),
                        apelido_rdo = EXCLUDED.apelido_rdo,
                        ativo = EXCLUDED.ativo,
                        updated_at = EXCLUDED.updated_at
                    """,
                    prof_id,
                    ws_id,
                    sf_uid,
                    leg_uid,
                    perfil,
                    login_alias,
                    trunc(nome, 180),
                    ativo,
                    created_at,
                    updated_at,
                )
                profiles_by_uid[sf_uid] = {"id": prof_id, "user_id": sf_uid, "login_alias": login_alias}

            # 2. Grupo PRESTADORES RDO em pessoas_groups
            grp_row = await conn.fetchrow(
                "SELECT id FROM pessoas_groups WHERE workspace_id = $1 AND UPPER(name) = 'PRESTADORES RDO' AND is_trashed = FALSE LIMIT 1",
                ws_id,
            )
            if grp_row is not None:
                prestadores_group_id = grp_row["id"]
            else:
                prestadores_group_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id_str}:group:PRESTADORES RDO")
                await conn.execute(
                    """
                    INSERT INTO pessoas_groups (id, workspace_id, name, description, color, status, is_trashed, created_at, updated_at)
                    VALUES ($1, $2, 'PRESTADORES RDO', 'PRESTADORES DE CAMPO DO MÓDULO RDO', '#0f766e', TRUE, FALSE, $3, $3)
                    ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, status = TRUE, is_trashed = FALSE, updated_at = EXCLUDED.updated_at
                    """,
                    prestadores_group_id,
                    ws_id,
                    now_utc,
                )

            # 3. Reconciliação dos 14 prestadores (pessoas -> pessoas_persons + users + rdo_user_profiles, ZERO-MEMBER!)
            existing_persons_rows = await conn.fetch(
                """
                SELECT id, user_id, code, slug, name, profile_name, doc_num,
                       ct_main_email, ct_whatsapp_phone, ct_mobile_phone, legacy_uuid, is_trashed
                FROM pessoas_persons
                WHERE workspace_id = $1
                """,
                ws_id,
            )
            existing_persons = [dict(r) for r in existing_persons_rows]
            used_person_slugs = {str(r["slug"]).strip().lower() for r in existing_persons if r.get("slug")}
            max_person_code = max((int(r["code"] or 0) for r in existing_persons), default=0)

            persons_by_id = {r["id"]: r for r in existing_persons}
            persons_by_leg_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_persons
                if r.get("legacy_uuid") and not r.get("is_trashed")
            }
            persons_by_phone = {}
            for r in existing_persons:
                if r.get("is_trashed"):
                    continue
                for ph in (r.get("ct_whatsapp_phone"), r.get("ct_mobile_phone")):
                    k = norm_phone_key(ph)
                    if k:
                        persons_by_phone.setdefault(k, []).append(r)

            def pick_best_person_candidate(cands):
                unique_map = {c["id"]: c for c in cands}
                ranked = sorted(
                    unique_map.values(),
                    key=lambda c: (
                        1 if (c.get("ct_main_email") and "@" in str(c["ct_main_email"])) else 0,
                        1 if c.get("doc_num") else 0,
                        1 if c.get("user_id") else 0,
                        len(str(c.get("name") or "")),
                    ),
                    reverse=True,
                )
                return ranked[0] if ranked else None

            def allocate_person_slug(raw_name):
                base = slugify(raw_name, max_len=165, fallback="prestador")
                cand = base
                idx = 2
                while cand in used_person_slugs:
                    cand = f"{base[:155]}-{idx}"
                    idx += 1
                used_person_slugs.add(cand)
                return cand

            pessoa_id_to_profile_uuid = {}
            prestadores_reconciled = 0
            prestadores_created = 0

            for p in data["pessoas"]:
                leg_pid = int(p["id"])
                apelido_raw = str(p.get("nome") or f"PRESTADOR {leg_pid}").strip()
                apelido_upper = norm_upper(apelido_raw, 255) or f"PRESTADOR {leg_pid}"
                wa_raw = str(p.get("whatsapp_e164") or p.get("whatsapp") or "").strip() or None
                wa_key = norm_phone_key(wa_raw)
                p_uuid_str = str(p.get("uuid") or "").strip().lower()
                ativo = as_bool(p.get("ativo"), True)
                created_at = parse_dt(p.get("created_at") or p.get("criado_em"), now_utc)
                updated_at = parse_dt(p.get("updated_at"), created_at)

                # Busca pessoa existente: 1) uuid/id, 2) legacy_uuid, 3) phone_key (DDD+8)
                matched_person = None
                if p_uuid_str:
                    try:
                        cand_uid = uuid.UUID(p_uuid_str)
                        if cand_uid in persons_by_id and not persons_by_id[cand_uid].get("is_trashed"):
                            matched_person = persons_by_id[cand_uid]
                    except ValueError:
                        pass
                if matched_person is None and p_uuid_str and p_uuid_str in persons_by_leg_uuid:
                    matched_person = persons_by_leg_uuid[p_uuid_str]
                if matched_person is None and wa_key and wa_key in persons_by_phone:
                    matched_person = pick_best_person_candidate(persons_by_phone[wa_key])

                # Também verifica se já existe profile para este legacy_pessoa_id
                existing_prof_by_leg = next(
                    (r for r in existing_profiles_rows if r.get("legacy_pessoa_id") == leg_pid),
                    None,
                )
                if matched_person is None and existing_prof_by_leg and existing_prof_by_leg.get("person_id"):
                    matched_person = persons_by_id.get(existing_prof_by_leg["person_id"])

                slug_base = slugify(apelido_raw, max_len=120, fallback=f"prestador-{leg_pid}")

                if matched_person is not None:
                    person_uuid = matched_person["id"]
                    prestadores_reconciled += 1
                    person_email = str(matched_person.get("ct_main_email") or "").strip().lower() or None
                    person_existing_uid = matched_person.get("user_id")
                    civil_name = str(matched_person.get("name") or apelido_upper)
                else:
                    person_uuid = stable_uuid(p.get("uuid"), ws_id_str, "pessoas", leg_pid)
                    if person_uuid in persons_by_id:
                        person_uuid = uuid.uuid4()
                    prestadores_created += 1
                    max_person_code += 1
                    person_slug = allocate_person_slug(apelido_raw)
                    person_email = None
                    person_existing_uid = None
                    civil_name = apelido_upper
                    wa_digits = re.sub(r"\D+", "", wa_raw or "")[:40] or None
                    await conn.execute(
                        """
                        INSERT INTO pessoas_persons (
                            id, workspace_id, user_id, code, name, slug, profile_name, person_type, status,
                            register_date, ct_whatsapp_phone, ct_mobile_phone,
                            is_customer, is_supplier, is_employee, is_outsourced, is_seller, is_driver,
                            is_carrier, is_requester, is_user, is_contact, is_trashed,
                            legacy_uuid, created_at, updated_at
                        )
                        VALUES (
                            $1, $2, NULL, $3, $4, $5, $6, 'PF', $7,
                            $8, $9, $9,
                            FALSE, FALSE, FALSE, TRUE, FALSE, FALSE,
                            FALSE, FALSE, TRUE, TRUE, FALSE,
                            $10, $11, $12
                        )
                        ON CONFLICT (id) DO NOTHING
                        """,
                        person_uuid,
                        ws_id,
                        max_person_code,
                        apelido_upper,
                        person_slug,
                        apelido_upper,
                        "active" if ativo else "inactive",
                        created_at.date(),
                        wa_digits,
                        p_uuid_str or None,
                        created_at,
                        updated_at,
                    )
                    persons_by_id[person_uuid] = {
                        "id": person_uuid,
                        "name": apelido_upper,
                        "ct_main_email": None,
                        "user_id": None,
                    }

                # Garante grupo PRESTADORES RDO
                await conn.execute(
                    """
                    INSERT INTO pessoas_person_group_links (id, workspace_id, person_id, group_id, created_at, updated_at)
                    VALUES ($1, $2, $3, $4, $5, $5)
                    ON CONFLICT (workspace_id, person_id, group_id) DO NOTHING
                    """,
                    uuid.uuid4(),
                    ws_id,
                    person_uuid,
                    prestadores_group_id,
                    now_utc,
                )

                # Cria ou reaproveita User (SEM inserir em workspace_members -> Zero-Member!)
                user_uuid = None
                if existing_prof_by_leg is not None:
                    user_uuid = existing_prof_by_leg["user_id"]
                elif person_existing_uid is not None and person_existing_uid in users_by_id:
                    user_uuid = person_existing_uid
                elif person_email and person_email in users_by_email:
                    user_uuid = users_by_email[person_email]["id"]

                if user_uuid is None:
                    if person_email and person_email not in users_by_email:
                        final_email = person_email
                    else:
                        cand_email = f"{slug_base}@prestador.redepronta.com"
                        suffix = 2
                        while cand_email in users_by_email:
                            cand_email = f"{slug_base}-{suffix}@prestador.redepronta.com"
                            suffix += 1
                        final_email = cand_email

                    user_uuid = stable_uuid(None, ws_id_str, "prestador_user", leg_pid)
                    if user_uuid in users_by_id:
                        user_uuid = uuid.uuid4()
                    initial_hash = prestador_hashes[str(leg_pid)]
                    await conn.execute(
                        """
                        INSERT INTO users (id, email, hashed_password, full_name, is_active, is_superuser, table_columns_config, created_at, updated_at)
                        VALUES ($1, $2, $3, $4, $5, FALSE, '{}'::json, $6, $7)
                        ON CONFLICT (email) DO UPDATE SET
                            hashed_password = COALESCE(users.hashed_password, EXCLUDED.hashed_password),
                            updated_at = EXCLUDED.updated_at
                        """,
                        user_uuid,
                        final_email,
                        initial_hash,
                        civil_name[:120],
                        ativo,
                        created_at,
                        updated_at,
                    )
                    users_by_email[final_email] = {"id": user_uuid, "email": final_email}
                    users_by_id[user_uuid] = users_by_email[final_email]

                # Atualiza pessoas_persons (preservando name civil, gravando apelido operacional em profile_name e vinculando user_id se livre)
                already_linked_person = await conn.fetchval(
                    "SELECT id FROM pessoas_persons WHERE workspace_id = $1 AND user_id = $2 AND id <> $3 LIMIT 1",
                    ws_id,
                    user_uuid,
                    person_uuid,
                )
                if already_linked_person is None:
                    await conn.execute(
                        """
                        UPDATE pessoas_persons SET
                            profile_name = $1,
                            user_id = COALESCE(user_id, $2),
                            is_outsourced = TRUE,
                            is_user = TRUE,
                            updated_at = $3
                        WHERE id = $4
                        """,
                        apelido_upper,
                        user_uuid,
                        now_utc,
                        person_uuid,
                    )
                else:
                    await conn.execute(
                        """
                        UPDATE pessoas_persons SET
                            profile_name = $1,
                            is_outsourced = TRUE,
                            updated_at = $2
                        WHERE id = $3
                        """,
                        apelido_upper,
                        now_utc,
                        person_uuid,
                    )

                # Upsert RdoUserProfile (perfil='prestador', Zero-Member!)
                existing_prof = profiles_by_uid.get(user_uuid)
                prof_id = existing_prof["id"] if existing_prof else stable_uuid(None, ws_id_str, "rdo_profile_pessoa", leg_pid)
                login_alias = allocate_alias(slug_base, user_uuid)
                await conn.execute(
                    """
                    INSERT INTO rdo_user_profiles (
                        id, workspace_id, user_id, person_id, legacy_usuario_id, legacy_pessoa_id,
                        perfil, login_alias, apelido_rdo,
                        preco_cto, preco_sp, preco_lr, preco_fusao, preco_metro_lancamento,
                        ativo, created_at, updated_at
                    )
                    VALUES ($1, $2, $3, $4, NULL, $5, 'prestador', $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
                    ON CONFLICT (workspace_id, user_id) DO UPDATE SET
                        person_id = COALESCE(EXCLUDED.person_id, rdo_user_profiles.person_id),
                        legacy_pessoa_id = EXCLUDED.legacy_pessoa_id,
                        login_alias = COALESCE(rdo_user_profiles.login_alias, EXCLUDED.login_alias),
                        apelido_rdo = EXCLUDED.apelido_rdo,
                        preco_cto = EXCLUDED.preco_cto,
                        preco_sp = EXCLUDED.preco_sp,
                        preco_lr = EXCLUDED.preco_lr,
                        preco_fusao = EXCLUDED.preco_fusao,
                        preco_metro_lancamento = EXCLUDED.preco_metro_lancamento,
                        ativo = EXCLUDED.ativo,
                        updated_at = EXCLUDED.updated_at
                    """,
                    prof_id,
                    ws_id,
                    user_uuid,
                    person_uuid,
                    leg_pid,
                    login_alias,
                    trunc(apelido_raw, 180),
                    as_opt_float(p.get("preco_cto")),
                    as_opt_float(p.get("preco_sp")),
                    as_opt_float(p.get("preco_lr")),
                    as_opt_float(p.get("preco_fusao")),
                    as_opt_float(p.get("preco_metro_lancamento")),
                    ativo,
                    created_at,
                    updated_at,
                )
                profiles_by_uid[user_uuid] = {"id": prof_id, "user_id": user_uuid, "login_alias": login_alias}
                pessoa_id_to_profile_uuid[leg_pid] = prof_id

            # 4. rdo_obras
            obra_map = {}
            obra_rows = []
            for r in data["obras"]:
                lid = int(r["id"])
                oid = stable_uuid(r.get("uuid"), ws_id_str, "obras", lid)
                obra_map[lid] = oid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                obra_rows.append((
                    oid, ws_id, trunc(r.get("nome") or f"Obra {lid}", 255),
                    trunc(r.get("codigo_projeto"), 120), trunc(r.get("eps"), 120),
                    trunc(r.get("codigo_deposito"), 120), trunc(r.get("ticket_padrao"), 120),
                    as_bool(r.get("ativa"), True), trunc(r.get("data_inicio"), 30),
                    as_bool(r.get("data_inicio_manual"), False), trunc(r.get("data_termino"), 30),
                    lid, c_at, u_at,
                ))
            if obra_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_obras (
                        id, workspace_id, nome, codigo_projeto, eps, codigo_deposito, ticket_padrao,
                        ativa, data_inicio, data_inicio_manual, data_termino, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
                    ON CONFLICT (id) DO UPDATE SET
                        nome = EXCLUDED.nome, codigo_projeto = EXCLUDED.codigo_projeto, eps = EXCLUDED.eps,
                        codigo_deposito = EXCLUDED.codigo_deposito, ticket_padrao = EXCLUDED.ticket_padrao,
                        ativa = EXCLUDED.ativa, data_inicio = EXCLUDED.data_inicio,
                        data_inicio_manual = EXCLUDED.data_inicio_manual, data_termino = EXCLUDED.data_termino,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    obra_rows,
                )

            # 5. rdo_pessoa_obras
            po_rows = []
            for r in data["pessoa_obras"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                pid = pessoa_id_to_profile_uuid.get(as_opt_int(r.get("pessoa_id")))
                if not oid or not pid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "pessoa_obras", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                po_rows.append((uid, ws_id, oid, pid, lid, c_at, u_at))
            if po_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_pessoa_obras (id, workspace_id, obra_id, profile_id, legacy_id, created_at, updated_at)
                    VALUES ($1,$2,$3,$4,$5,$6,$7)
                    ON CONFLICT (obra_id, profile_id) DO UPDATE SET
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    po_rows,
                )

            # 6. rdo_pessoa_obra_grupos
            pog_rows = []
            for r in data["pessoa_obra_grupos"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                pid = pessoa_id_to_profile_uuid.get(as_opt_int(r.get("pessoa_id")))
                if not oid or not pid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "pessoa_obra_grupos", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                pog_rows.append((
                    uid, ws_id, oid, pid, trunc(r.get("secao") or "fusao", 30),
                    trunc(r.get("group_jid") or "", 180), trunc(r.get("group_name") or "", 255),
                    trunc(r.get("instance_name"), 120), True, lid, c_at, u_at,
                ))
            if pog_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_pessoa_obra_grupos (
                        id, workspace_id, obra_id, profile_id, secao, group_jid, group_name,
                        instance_name, ativo, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                    ON CONFLICT (profile_id, obra_id, secao, group_jid) DO UPDATE SET
                        group_name = EXCLUDED.group_name, instance_name = EXCLUDED.instance_name,
                        ativo = EXCLUDED.ativo, legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    pog_rows,
                )

            # Lookup opcional em suprimentos_materials e suprimentos_services para auto-vínculo
            sup_mat_rows = await conn.fetch(
                "SELECT id, code, code_own FROM suprimentos_materials WHERE workspace_id = $1",
                ws_id,
            )
            sup_mat_by_code = {}
            for sm in sup_mat_rows:
                if sm["code"]:
                    sup_mat_by_code[str(sm["code"]).strip().upper()] = sm["id"]
                if sm["code_own"]:
                    sup_mat_by_code.setdefault(str(sm["code_own"]).strip().upper(), sm["id"])

            sup_svc_rows = await conn.fetch(
                "SELECT id, code FROM suprimentos_services WHERE workspace_id = $1",
                ws_id,
            )
            sup_svc_by_code = {str(ss["code"]).strip().upper(): ss["id"] for ss in sup_svc_rows if ss["code"]}

            # 7. rdo_materiais_mestre
            mat_mestre_map = {}
            mm_rows = []
            for r in data["materiais_catalogo_mestre"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "materiais_catalogo_mestre", lid)
                mat_mestre_map[lid] = uid
                sap = trunc(str(r.get("codigo_sap") or "").strip(), 80)
                sup_id = sup_mat_by_code.get(sap.upper()) if sap else None
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                mm_rows.append((
                    uid, ws_id, sap, trunc(r.get("descricao") or "", 500),
                    trunc(r.get("unidade") or "UND", 30), as_bool(r.get("ativo"), True),
                    sup_id, lid, c_at, u_at,
                ))
            if mm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_materiais_mestre (
                        id, workspace_id, codigo_sap, descricao, unidade, ativo,
                        suprimentos_material_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    ON CONFLICT (workspace_id, codigo_sap) DO UPDATE SET
                        descricao = EXCLUDED.descricao, unidade = EXCLUDED.unidade, ativo = EXCLUDED.ativo,
                        suprimentos_material_id = COALESCE(EXCLUDED.suprimentos_material_id, rdo_materiais_mestre.suprimentos_material_id),
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    mm_rows,
                )
            # Recarrega mapa real caso conflito por codigo_sap tenha preservado ID existente
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_materiais_mestre WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                mat_mestre_map[int(r["legacy_id"])] = r["id"]

            # 8. rdo_materiais_grade
            mg_rows = []
            for r in data["materiais_catalogo"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "materiais_catalogo", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                mg_rows.append((
                    uid, ws_id, trunc(r.get("tipo") or "lancamento", 30),
                    as_int(r.get("ordem"), 0), as_int(r.get("excel_row"), 0),
                    trunc(r.get("col_qtd") or "", 20), trunc(r.get("codigo_sap") or "", 80),
                    trunc(r.get("descricao") or "", 500), trunc(r.get("unidade") or "UND", 30),
                    as_bool(r.get("ativo"), True),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if mg_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_materiais_grade (
                        id, workspace_id, tipo, ordem, excel_row, col_qtd, codigo_sap, descricao,
                        unidade, ativo, material_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
                    ON CONFLICT (id) DO UPDATE SET
                        tipo = EXCLUDED.tipo, ordem = EXCLUDED.ordem, excel_row = EXCLUDED.excel_row,
                        col_qtd = EXCLUDED.col_qtd, codigo_sap = EXCLUDED.codigo_sap,
                        descricao = EXCLUDED.descricao, unidade = EXCLUDED.unidade, ativo = EXCLUDED.ativo,
                        material_mestre_id = EXCLUDED.material_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    mg_rows,
                )

            # 9. rdo_servicos_mestre
            svc_mestre_map = {}
            sm_rows = []
            for r in data["servicos_catalogo_mestre"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "servicos_catalogo_mestre", lid)
                svc_mestre_map[lid] = uid
                lpu = trunc(str(r.get("codigo_lpu") or "").strip(), 80)
                sup_id = sup_svc_by_code.get(lpu.upper()) if lpu else None
                c_at = parse_dt(r.get("created_at"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                sm_rows.append((
                    uid, ws_id, lpu, trunc(r.get("descricao") or "", 500),
                    trunc(r.get("unidade") or "UND", 30), as_bool(r.get("ativo"), True),
                    sup_id, lid, c_at, u_at,
                ))
            if sm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_servicos_mestre (
                        id, workspace_id, codigo_lpu, descricao, unidade, ativo,
                        suprimentos_service_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    ON CONFLICT (workspace_id, codigo_lpu) DO UPDATE SET
                        descricao = EXCLUDED.descricao, unidade = EXCLUDED.unidade, ativo = EXCLUDED.ativo,
                        suprimentos_service_id = COALESCE(EXCLUDED.suprimentos_service_id, rdo_servicos_mestre.suprimentos_service_id),
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    sm_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_servicos_mestre WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                svc_mestre_map[int(r["legacy_id"])] = r["id"]

            # 10. rdo_servicos_grade
            svc_grade_map = {}
            sg_rows = []
            for r in data["servicos_catalogo"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "servicos_catalogo", lid)
                svc_grade_map[lid] = uid
                c_at = parse_dt(r.get("created_at"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                sg_rows.append((
                    uid, ws_id, trunc(r.get("tipo") or "lancamento", 30),
                    as_int(r.get("ordem"), 0), as_int(r.get("excel_row"), 0),
                    trunc(r.get("col_qtd") or "", 20), trunc(r.get("lpu"), 80),
                    trunc(r.get("descricao") or "", 500), trunc(r.get("unidade") or "UND", 30),
                    as_bool(r.get("ativo"), True),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if sg_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_servicos_grade (
                        id, workspace_id, tipo, ordem, excel_row, col_qtd, lpu, descricao,
                        unidade, ativo, servico_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
                    ON CONFLICT (id) DO UPDATE SET
                        tipo = EXCLUDED.tipo, ordem = EXCLUDED.ordem, excel_row = EXCLUDED.excel_row,
                        col_qtd = EXCLUDED.col_qtd, lpu = EXCLUDED.lpu, descricao = EXCLUDED.descricao,
                        unidade = EXCLUDED.unidade, ativo = EXCLUDED.ativo,
                        servico_mestre_id = EXCLUDED.servico_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    sg_rows,
                )

            # 11. rdo_servicos_grade_materiais
            sgm_rows = []
            for r in data["servicos_catalogo_materiais"]:
                lid = int(r["id"])
                sid = svc_grade_map.get(as_opt_int(r.get("servico_id")))
                if not sid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "servicos_catalogo_materiais", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                sgm_rows.append((
                    uid, ws_id, sid, trunc(r.get("codigo_sap") or "", 80),
                    as_float(r.get("quantidade"), 1.0), as_int(r.get("ordem"), 1),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if sgm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_servicos_grade_materiais (
                        id, workspace_id, servico_id, codigo_sap, quantidade, ordem,
                        material_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    ON CONFLICT (servico_id, codigo_sap) DO UPDATE SET
                        quantidade = EXCLUDED.quantidade, ordem = EXCLUDED.ordem,
                        material_mestre_id = EXCLUDED.material_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    sgm_rows,
                )

            # 12. rdo_tipos_cabo
            tc_map = {}
            tc_rows = []
            for r in data["tipos_cabo"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "tipos_cabo", lid)
                tc_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                tc_rows.append((
                    uid, ws_id, trunc(r.get("nome") or "", 180), trunc(r.get("categoria") or "cabo", 60),
                    trunc(r.get("servico_lpu"), 80), as_bool(r.get("ativo"), True),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if tc_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_tipos_cabo (
                        id, workspace_id, nome, categoria, servico_lpu, ativo,
                        servico_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    ON CONFLICT (workspace_id, nome) DO UPDATE SET
                        categoria = EXCLUDED.categoria, servico_lpu = EXCLUDED.servico_lpu,
                        ativo = EXCLUDED.ativo, servico_mestre_id = EXCLUDED.servico_mestre_id,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    tc_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_tipos_cabo WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                tc_map[int(r["legacy_id"])] = r["id"]

            # 13. rdo_tipos_cabo_materiais
            tcm_rows = []
            for r in data["tipos_cabo_materiais"]:
                lid = int(r["id"])
                tcid = tc_map.get(as_opt_int(r.get("tipo_cabo_id")))
                if not tcid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "tipos_cabo_materiais", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                tcm_rows.append((
                    uid, ws_id, tcid, trunc(r.get("codigo_sap") or "", 80),
                    as_int(r.get("ordem"), 1),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if tcm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_tipos_cabo_materiais (
                        id, workspace_id, tipo_cabo_id, codigo_sap, ordem,
                        material_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                    ON CONFLICT (tipo_cabo_id, codigo_sap) DO UPDATE SET
                        ordem = EXCLUDED.ordem, material_mestre_id = EXCLUDED.material_mestre_id,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    tcm_rows,
                )

            # 14. rdo_lotes_cabo
            lote_map = {}
            lc_rows = []
            for r in data["lotes_cabo"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "lotes_cabo", lid)
                lote_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                lc_rows.append((
                    uid, ws_id, trunc(r.get("lote") or "", 120),
                    tc_map.get(as_opt_int(r.get("tipo_cabo_id"))),
                    as_bool(r.get("ativo"), True), lid, c_at, u_at,
                ))
            if lc_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_lotes_cabo (
                        id, workspace_id, lote, tipo_cabo_id, ativo, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
                    ON CONFLICT (workspace_id, lote) DO UPDATE SET
                        tipo_cabo_id = EXCLUDED.tipo_cabo_id, ativo = EXCLUDED.ativo,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    lc_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_lotes_cabo WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                lote_map[int(r["legacy_id"])] = r["id"]

            # 15. rdo_kits_fusao + materiais + servicos
            kf_map = {}
            kf_rows = []
            for r in data["kits_elementos_fusao"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "kits_elementos_fusao", lid)
                kf_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                kf_rows.append((
                    uid, ws_id, trunc(r.get("elemento") or "", 120),
                    trunc(r.get("categoria") or "CTO", 60), trunc(r.get("servico_lpu"), 80),
                    as_float(r.get("qtd_servico"), 1.0), as_bool(r.get("ativo"), True),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if kf_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_kits_fusao (
                        id, workspace_id, elemento, categoria, servico_lpu, qtd_servico, ativo,
                        servico_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                    ON CONFLICT (workspace_id, elemento) DO UPDATE SET
                        categoria = EXCLUDED.categoria, servico_lpu = EXCLUDED.servico_lpu,
                        qtd_servico = EXCLUDED.qtd_servico, ativo = EXCLUDED.ativo,
                        servico_mestre_id = EXCLUDED.servico_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    kf_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_kits_fusao WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                kf_map[int(r["legacy_id"])] = r["id"]

            kfm_rows = []
            for r in data["kits_elementos_fusao_materiais"]:
                lid = int(r["id"])
                kid = kf_map.get(as_opt_int(r.get("kit_id")))
                if not kid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "kits_elementos_fusao_materiais", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                kfm_rows.append((
                    uid, ws_id, kid, trunc(r.get("codigo_sap") or "", 80),
                    as_float(r.get("quantidade"), 1.0), as_int(r.get("ordem"), 1),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if kfm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_kits_fusao_materiais (
                        id, workspace_id, kit_id, codigo_sap, quantidade, ordem,
                        material_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    ON CONFLICT (kit_id, codigo_sap) DO UPDATE SET
                        quantidade = EXCLUDED.quantidade, ordem = EXCLUDED.ordem,
                        material_mestre_id = EXCLUDED.material_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    kfm_rows,
                )

            kfs_rows = []
            for r in data["kits_elementos_fusao_servicos"]:
                lid = int(r["id"])
                kid = kf_map.get(as_opt_int(r.get("kit_id")))
                if not kid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "kits_elementos_fusao_servicos", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                kfs_rows.append((
                    uid, ws_id, kid, trunc(r.get("servico_lpu") or "", 80),
                    as_float(r.get("quantidade"), 1.0), as_int(r.get("ordem"), 1),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if kfs_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_kits_fusao_servicos (
                        id, workspace_id, kit_id, servico_lpu, quantidade, ordem,
                        servico_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    ON CONFLICT (kit_id, servico_lpu) DO UPDATE SET
                        quantidade = EXCLUDED.quantidade, ordem = EXCLUDED.ordem,
                        servico_mestre_id = EXCLUDED.servico_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    kfs_rows,
                )

            # 16. rdo_kits_lancamento + materiais + servicos
            kl_map = {}
            kl_rows = []
            for r in data["kits_lancamento"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "kits_lancamento", lid)
                kl_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                kl_rows.append((
                    uid, ws_id, trunc(r.get("elemento") or "", 120),
                    trunc(r.get("categoria") or "CABO", 60), as_float(r.get("vao_metros"), 40.0),
                    trunc(r.get("servico_lpu"), 80), as_float(r.get("qtd_servico"), 1.0),
                    as_bool(r.get("ativo"), True),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if kl_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_kits_lancamento (
                        id, workspace_id, elemento, categoria, vao_metros, servico_lpu, qtd_servico,
                        ativo, servico_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                    ON CONFLICT (workspace_id, elemento) DO UPDATE SET
                        categoria = EXCLUDED.categoria, vao_metros = EXCLUDED.vao_metros,
                        servico_lpu = EXCLUDED.servico_lpu, qtd_servico = EXCLUDED.qtd_servico,
                        ativo = EXCLUDED.ativo, servico_mestre_id = EXCLUDED.servico_mestre_id,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    kl_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_kits_lancamento WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                kl_map[int(r["legacy_id"])] = r["id"]

            klm_rows = []
            for r in data["kits_lancamento_materiais"]:
                lid = int(r["id"])
                kid = kl_map.get(as_opt_int(r.get("kit_id")))
                if not kid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "kits_lancamento_materiais", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                klm_rows.append((
                    uid, ws_id, kid, trunc(r.get("codigo_sap") or "", 80),
                    as_float(r.get("quantidade"), 1.0), as_int(r.get("ordem"), 1),
                    as_bool(r.get("considera_vao"), True),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if klm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_kits_lancamento_materiais (
                        id, workspace_id, kit_id, codigo_sap, quantidade, ordem, considera_vao,
                        material_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                    ON CONFLICT (kit_id, codigo_sap) DO UPDATE SET
                        quantidade = EXCLUDED.quantidade, ordem = EXCLUDED.ordem,
                        considera_vao = EXCLUDED.considera_vao, material_mestre_id = EXCLUDED.material_mestre_id,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    klm_rows,
                )

            kls_rows = []
            for r in data["kits_lancamento_servicos"]:
                lid = int(r["id"])
                kid = kl_map.get(as_opt_int(r.get("kit_id")))
                if not kid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "kits_lancamento_servicos", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                kls_rows.append((
                    uid, ws_id, kid, trunc(r.get("servico_lpu") or "", 80),
                    as_float(r.get("quantidade"), 1.0), as_int(r.get("ordem"), 1),
                    as_bool(r.get("considera_vao"), True),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if kls_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_kits_lancamento_servicos (
                        id, workspace_id, kit_id, servico_lpu, quantidade, ordem, considera_vao,
                        servico_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                    ON CONFLICT (kit_id, servico_lpu) DO UPDATE SET
                        quantidade = EXCLUDED.quantidade, ordem = EXCLUDED.ordem,
                        considera_vao = EXCLUDED.considera_vao, servico_mestre_id = EXCLUDED.servico_mestre_id,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    kls_rows,
                )

            # 17. rdo_projeto_elementos + historico
            pe_map = {}
            pe_rows = []
            for r in data["projeto_elementos"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "projeto_elementos", lid)
                pe_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                pe_rows.append((
                    uid, ws_id, oid, trunc(r.get("codigo") or "", 160),
                    trunc(r.get("tipo") or "CTO", 60), r.get("observacao"),
                    trunc(r.get("status_conferencia"), 60), r.get("motivo_reprovacao"),
                    trunc(r.get("status_atualizado_em"), 40), as_opt_int(r.get("qtd_fusoes")),
                    lid, c_at, u_at,
                ))
            if pe_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_projeto_elementos (
                        id, workspace_id, obra_id, codigo, tipo, observacao, status_conferencia,
                        motivo_reprovacao, status_atualizado_em, qtd_fusoes, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                    ON CONFLICT (obra_id, codigo) DO UPDATE SET
                        tipo = EXCLUDED.tipo, observacao = EXCLUDED.observacao,
                        status_conferencia = EXCLUDED.status_conferencia,
                        motivo_reprovacao = EXCLUDED.motivo_reprovacao,
                        status_atualizado_em = EXCLUDED.status_atualizado_em,
                        qtd_fusoes = EXCLUDED.qtd_fusoes, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    pe_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_projeto_elementos WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                pe_map[int(r["legacy_id"])] = r["id"]

            peh_rows = []
            for r in data["projeto_elementos_historico"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                peid = pe_map.get(as_opt_int(r.get("projeto_elemento_id")))
                if not oid or not peid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "projeto_elementos_historico", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                peh_rows.append((
                    uid, ws_id, oid, peid, trunc(r.get("codigo") or "", 160),
                    trunc(r.get("acao") or "reprovado", 60),
                    trunc(r.get("tipo_pendencia") or "RECUSADO", 60),
                    r.get("motivo"), r.get("dias_afetados_json"), r.get("foto_ids_json"),
                    as_int(r.get("qtd_fotos_afetadas"), 0), trunc(r.get("usuario_nome"), 160),
                    lid, c_at, u_at,
                ))
            if peh_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_projeto_elementos_historico (
                        id, workspace_id, obra_id, projeto_elemento_id, codigo, acao, tipo_pendencia,
                        motivo, dias_afetados_json, foto_ids_json, qtd_fotos_afetadas, usuario_nome,
                        legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                    ON CONFLICT (id) DO UPDATE SET
                        acao = EXCLUDED.acao, tipo_pendencia = EXCLUDED.tipo_pendencia,
                        motivo = EXCLUDED.motivo, dias_afetados_json = EXCLUDED.dias_afetados_json,
                        foto_ids_json = EXCLUDED.foto_ids_json, qtd_fotos_afetadas = EXCLUDED.qtd_fotos_afetadas,
                        usuario_nome = EXCLUDED.usuario_nome, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    peh_rows,
                )

            # 18. rdo_mensais
            mensal_map = {}
            rm_rows = []
            for r in data["rdo_mensais"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "rdo_mensais", lid)
                mensal_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                rm_rows.append((
                    uid, ws_id, oid, as_int(r.get("ano")), as_int(r.get("mes")),
                    trunc(r.get("ticket"), 120), lid, c_at, u_at,
                ))
            if rm_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_mensais (id, workspace_id, obra_id, ano, mes, ticket, legacy_id, created_at, updated_at)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                    ON CONFLICT (obra_id, ano, mes) DO UPDATE SET
                        ticket = EXCLUDED.ticket, legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    rm_rows,
                )
            for r in await conn.fetch(
                "SELECT id, legacy_id FROM rdo_mensais WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            ):
                mensal_map[int(r["legacy_id"])] = r["id"]

            # 19. rdo_diarios
            diario_map = {}
            rd_rows = []
            for r in data["rdo_diarios"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "rdo_diarios", lid)
                diario_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("atualizado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at") or r.get("atualizado_em"), c_at)
                rd_rows.append((
                    uid, ws_id, oid, mensal_map.get(as_opt_int(r.get("rdo_mensal_id"))),
                    trunc(r.get("data"), 30), as_opt_int(r.get("dia")),
                    as_bool(r.get("sem_producao"), False), r.get("motivo_sem_producao"),
                    r.get("observacoes"),
                    usuario_id_to_user_uuid.get(as_opt_int(r.get("atualizado_por_id"))),
                    lid, c_at, u_at,
                ))
            if rd_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_diarios (
                        id, workspace_id, obra_id, rdo_mensal_id, data, dia, sem_producao,
                        motivo_sem_producao, observacoes, atualizado_por_user_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                    ON CONFLICT (id) DO UPDATE SET
                        rdo_mensal_id = EXCLUDED.rdo_mensal_id, data = EXCLUDED.data, dia = EXCLUDED.dia,
                        sem_producao = EXCLUDED.sem_producao, motivo_sem_producao = EXCLUDED.motivo_sem_producao,
                        observacoes = EXCLUDED.observacoes, atualizado_por_user_id = EXCLUDED.atualizado_por_user_id,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    rd_rows,
                )

            # 20. rdo_valores
            rv_rows = []
            for r in data["rdo_valores"]:
                lid = int(r["id"])
                did = diario_map.get(as_opt_int(r.get("rdo_diario_id")))
                if not did:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "rdo_valores", lid)
                c_at = parse_dt(r.get("created_at"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                rv_rows.append((
                    uid, ws_id, did, trunc(r.get("secao") or "", 60),
                    trunc(r.get("codigo"), 80),
                    svc_mestre_map.get(as_opt_int(r.get("servico_mestre_id"))),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    trunc(r.get("descricao"), 500), trunc(r.get("unidade"), 30),
                    as_float(r.get("quantidade"), 0.0), as_int(r.get("excel_row"), 0),
                    trunc(r.get("col_qtd") or "", 20), lid, c_at, u_at,
                ))
            if rv_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_valores (
                        id, workspace_id, rdo_diario_id, secao, codigo, servico_mestre_id,
                        material_mestre_id, descricao, unidade, quantidade, excel_row, col_qtd,
                        legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                    ON CONFLICT (id) DO UPDATE SET
                        secao = EXCLUDED.secao, codigo = EXCLUDED.codigo,
                        servico_mestre_id = EXCLUDED.servico_mestre_id,
                        material_mestre_id = EXCLUDED.material_mestre_id,
                        descricao = EXCLUDED.descricao, unidade = EXCLUDED.unidade,
                        quantidade = EXCLUDED.quantidade, excel_row = EXCLUDED.excel_row,
                        col_qtd = EXCLUDED.col_qtd, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    rv_rows,
                )

            # 21. rdo_trechos
            rt_rows = []
            for r in data["rdo_trechos"]:
                lid = int(r["id"])
                did = diario_map.get(as_opt_int(r.get("rdo_diario_id")))
                if not did:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "rdo_trechos", lid)
                c_at = parse_dt(r.get("created_at"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                rt_rows.append((
                    uid, ws_id, did, trunc(r.get("secao") or "", 60),
                    as_int(r.get("ordem_item"), 0),
                    pessoa_id_to_profile_uuid.get(as_opt_int(r.get("prestador_id"))),
                    lote_map.get(as_opt_int(r.get("lote_cabo_id"))),
                    pe_map.get(as_opt_int(r.get("projeto_elemento_id"))),
                    trunc(r.get("lote"), 120), trunc(r.get("bobina"), 120),
                    as_float(r.get("metro_inicio"), 0.0), as_float(r.get("metro_fim"), 0.0),
                    trunc(r.get("cx_de"), 120), trunc(r.get("cx_de_num"), 60),
                    trunc(r.get("cx_ate"), 120), trunc(r.get("cx_ate_num"), 60),
                    as_float(r.get("quantidade"), 0.0), trunc(r.get("caixa"), 160),
                    as_int(r.get("excel_row"), 0), trunc(r.get("col_lado") or "", 20),
                    lid, c_at, u_at,
                ))
            if rt_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_trechos (
                        id, workspace_id, rdo_diario_id, secao, ordem_item, prestador_profile_id,
                        lote_cabo_id, projeto_elemento_id, lote, bobina, metro_inicio, metro_fim,
                        cx_de, cx_de_num, cx_ate, cx_ate_num, quantidade, caixa, excel_row, col_lado,
                        legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23)
                    ON CONFLICT (id) DO UPDATE SET
                        secao = EXCLUDED.secao, ordem_item = EXCLUDED.ordem_item,
                        prestador_profile_id = EXCLUDED.prestador_profile_id,
                        lote_cabo_id = EXCLUDED.lote_cabo_id,
                        projeto_elemento_id = EXCLUDED.projeto_elemento_id,
                        lote = EXCLUDED.lote, bobina = EXCLUDED.bobina,
                        metro_inicio = EXCLUDED.metro_inicio, metro_fim = EXCLUDED.metro_fim,
                        cx_de = EXCLUDED.cx_de, cx_de_num = EXCLUDED.cx_de_num,
                        cx_ate = EXCLUDED.cx_ate, cx_ate_num = EXCLUDED.cx_ate_num,
                        quantidade = EXCLUDED.quantidade, caixa = EXCLUDED.caixa,
                        excel_row = EXCLUDED.excel_row, col_lado = EXCLUDED.col_lado,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    rt_rows,
                )

            # 22. rdo_painel_itens
            pi_map = {}
            pi_rows = []
            for r in data["painel_itens"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "painel_itens", lid)
                pi_map[lid] = uid
                c_at = parse_dt(r.get("created_at"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                pi_rows.append((
                    uid, ws_id, oid, mensal_map.get(as_opt_int(r.get("rdo_mensal_id"))),
                    as_int(r.get("excel_row"), 0), trunc(r.get("codigo_sap"), 80),
                    trunc(r.get("descricao"), 500),
                    as_float(r.get("orcado"), 0.0), as_float(r.get("e1"), 0.0),
                    as_float(r.get("e2"), 0.0), as_float(r.get("e3"), 0.0), as_float(r.get("e4"), 0.0),
                    as_float(r.get("t_sai1"), 0.0), as_float(r.get("t_sai2"), 0.0),
                    as_float(r.get("t_ent1"), 0.0), as_float(r.get("t_ent2"), 0.0),
                    as_float(r.get("dev"), 0.0), r.get("observacao"),
                    mat_mestre_map.get(as_opt_int(r.get("material_mestre_id"))),
                    lid, c_at, u_at,
                ))
            if pi_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_painel_itens (
                        id, workspace_id, obra_id, rdo_mensal_id, excel_row, codigo_sap, descricao,
                        orcado, e1, e2, e3, e4, t_sai1, t_sai2, t_ent1, t_ent2, dev, observacao,
                        material_mestre_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22)
                    ON CONFLICT (id) DO UPDATE SET
                        rdo_mensal_id = EXCLUDED.rdo_mensal_id, excel_row = EXCLUDED.excel_row,
                        codigo_sap = EXCLUDED.codigo_sap, descricao = EXCLUDED.descricao,
                        orcado = EXCLUDED.orcado, e1 = EXCLUDED.e1, e2 = EXCLUDED.e2, e3 = EXCLUDED.e3, e4 = EXCLUDED.e4,
                        t_sai1 = EXCLUDED.t_sai1, t_sai2 = EXCLUDED.t_sai2, t_ent1 = EXCLUDED.t_ent1, t_ent2 = EXCLUDED.t_ent2,
                        dev = EXCLUDED.dev, observacao = EXCLUDED.observacao,
                        material_mestre_id = EXCLUDED.material_mestre_id, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    pi_rows,
                )

            # 23. rdo_documentos_fiscais
            df_map = {}
            df_rows = []
            for r in data["documentos_fiscais"]:
                lid = int(r["id"])
                uid = stable_uuid(r.get("uuid"), ws_id_str, "documentos_fiscais", lid)
                df_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                df_rows.append((
                    uid, ws_id, obra_map.get(as_opt_int(r.get("obra_id"))),
                    mensal_map.get(as_opt_int(r.get("rdo_mensal_id"))),
                    trunc(r.get("numero_documento") or "", 160), trunc(r.get("tipo") or "E1", 30),
                    trunc(r.get("data_documento"), 30), trunc(r.get("fornecedor"), 255),
                    r.get("observacao"), None, lid, c_at, u_at,
                ))
            if df_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_documentos_fiscais (
                        id, workspace_id, obra_id, rdo_mensal_id, numero_documento, tipo,
                        data_documento, fornecedor, observacao, stored_file_id, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                    ON CONFLICT (id) DO UPDATE SET
                        obra_id = EXCLUDED.obra_id, rdo_mensal_id = EXCLUDED.rdo_mensal_id,
                        numero_documento = EXCLUDED.numero_documento, tipo = EXCLUDED.tipo,
                        data_documento = EXCLUDED.data_documento, fornecedor = EXCLUDED.fornecedor,
                        observacao = EXCLUDED.observacao, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    df_rows,
                )

            # 24. rdo_movimentacoes_materiais
            mmov_rows = []
            for r in data["movimentacoes_materiais"]:
                lid = int(r["id"])
                pi_id = pi_map.get(as_opt_int(r.get("painel_item_id")))
                if not pi_id:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "movimentacoes_materiais", lid)
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                mmov_rows.append((
                    uid, ws_id, obra_map.get(as_opt_int(r.get("obra_id"))),
                    pi_id, mensal_map.get(as_opt_int(r.get("rdo_mensal_id"))),
                    df_map.get(as_opt_int(r.get("documento_fiscal_id"))),
                    trunc(r.get("tipo") or "E1", 30), as_float(r.get("quantidade"), 0.0),
                    trunc(r.get("documento") or "", 160), trunc(r.get("data_movimentacao"), 30),
                    r.get("observacao"), lid, c_at, u_at,
                ))
            if mmov_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_movimentacoes_materiais (
                        id, workspace_id, obra_id, painel_item_id, rdo_mensal_id, documento_fiscal_id,
                        tipo, quantidade, documento, data_movimentacao, observacao, legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
                    ON CONFLICT (id) DO UPDATE SET
                        obra_id = EXCLUDED.obra_id, painel_item_id = EXCLUDED.painel_item_id,
                        rdo_mensal_id = EXCLUDED.rdo_mensal_id, documento_fiscal_id = EXCLUDED.documento_fiscal_id,
                        tipo = EXCLUDED.tipo, quantidade = EXCLUDED.quantidade, documento = EXCLUDED.documento,
                        data_movimentacao = EXCLUDED.data_movimentacao, observacao = EXCLUDED.observacao,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    mmov_rows,
                )

            # 25. rdo_whatsapp_importacoes
            imp_map = {}
            imp_rows = []
            for r in data["whatsapp_importacoes"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "whatsapp_importacoes", lid)
                imp_map[lid] = uid
                c_at = parse_dt(r.get("created_at") or r.get("data_importacao"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)
                imp_rows.append((
                    uid, ws_id, oid, pessoa_id_to_profile_uuid.get(as_opt_int(r.get("prestador_id"))),
                    trunc(r.get("arquivo_zip_nome") or "", 255), trunc(r.get("data_importacao"), 40),
                    trunc(r.get("data_inicio_msg"), 40), trunc(r.get("data_fim_msg"), 40),
                    as_int(r.get("total_fotos_extraidas"), 0), as_int(r.get("total_fotos_novas"), 0),
                    as_int(r.get("total_fotos_duplicadas"), 0), as_int(r.get("total_fotos_lixeira_ignoradas"), 0),
                    trunc(r.get("origem") or "whatsapp", 40), trunc(r.get("group_jid"), 180),
                    trunc(r.get("secao"), 30), lid, c_at, u_at,
                ))
            if imp_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_whatsapp_importacoes (
                        id, workspace_id, obra_id, prestador_profile_id, arquivo_zip_nome, data_importacao,
                        data_inicio_msg, data_fim_msg, total_fotos_extraidas, total_fotos_novas,
                        total_fotos_duplicadas, total_fotos_lixeira_ignoradas, origem, group_jid, secao,
                        legacy_id, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
                    ON CONFLICT (id) DO UPDATE SET
                        prestador_profile_id = EXCLUDED.prestador_profile_id,
                        total_fotos_extraidas = EXCLUDED.total_fotos_extraidas,
                        total_fotos_novas = EXCLUDED.total_fotos_novas,
                        total_fotos_duplicadas = EXCLUDED.total_fotos_duplicadas,
                        total_fotos_lixeira_ignoradas = EXCLUDED.total_fotos_lixeira_ignoradas,
                        legacy_id = EXCLUDED.legacy_id, updated_at = EXCLUDED.updated_at
                    """,
                    imp_rows,
                )

            # 26. stored_files (novas mídias hardlinked) + storage_file_module_links
            if new_stored_files:
                sf_rows = []
                for sf in new_stored_files:
                    c_at = parse_dt(sf.get("created_at"), now_utc)
                    u_at = parse_dt(sf.get("updated_at"), c_at)
                    sf_rows.append((
                        uuid.UUID(sf["id"]), ws_id, fallback_owner_id, "shared",
                        sf["code"], sf["filename"], sf["content_type"], int(sf["file_size_bytes"]),
                        "local", sf["storage_path"], False, "rdo_evidencia", sf["entity_id"],
                        "evidencias", None, "[]", "{}", sf["checksum_sha256"],
                        sf["width"], sf["height"], "local", False, False, c_at, u_at,
                    ))
                await conn.executemany(
                    """
                    INSERT INTO stored_files (
                        id, workspace_id, uploaded_by_user_id, scope, code, filename, content_type,
                        file_size_bytes, storage_backend, storage_path, is_public, entity_type, entity_id,
                        category, description, tags, metadata_json, checksum_sha256, width, height,
                        storage_tier, pin_local, is_trashed, created_at, updated_at
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16::json,$17::json,$18,$19,$20,$21,$22,$23,$24,$25
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        storage_path = EXCLUDED.storage_path,
                        file_size_bytes = EXCLUDED.file_size_bytes,
                        checksum_sha256 = EXCLUDED.checksum_sha256,
                        updated_at = EXCLUDED.updated_at
                    """,
                    sf_rows,
                )

            # 27. rdo_evidencias + storage_file_module_links deduplicados
            existing_links = await conn.fetch(
                """
                SELECT file_id, context_id
                FROM storage_file_module_links
                WHERE workspace_id = $1 AND module_key = 'rdo' AND context_group = 'evidencias'
                """,
                ws_id,
            )
            existing_link_keys = {(r["file_id"], str(r["context_id"] or "")) for r in existing_links}
            obra_name_by_uuid = {
                obra_map[int(o["id"])]: str(o.get("nome") or "")
                for o in data["obras"]
                if int(o["id"]) in obra_map
            }

            ev_rows = []
            link_rows = []
            for r in data["whatsapp_evidencias"]:
                lid = int(r["id"])
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                uid = stable_uuid(r.get("uuid"), ws_id_str, "whatsapp_evidencias", lid)
                sf_id_str, sha256_val = ev_media_map.get(lid, (None, None))
                sf_uuid = uuid.UUID(sf_id_str) if sf_id_str else None
                c_at = parse_dt(r.get("created_at") or r.get("criado_em"), now_utc)
                u_at = parse_dt(r.get("updated_at"), c_at)

                ev_rows.append((
                    uid, ws_id, oid,
                    mensal_map.get(as_opt_int(r.get("rdo_mensal_id"))),
                    diario_map.get(as_opt_int(r.get("rdo_diario_id"))),
                    imp_map.get(as_opt_int(r.get("importacao_id"))),
                    sf_uuid,
                    pessoa_id_to_profile_uuid.get(as_opt_int(r.get("prestador_id"))),
                    lote_map.get(as_opt_int(r.get("lote_cabo_id"))),
                    pe_map.get(as_opt_int(r.get("projeto_elemento_id"))),
                    trunc(r.get("arquivo_nome") or "", 255),
                    trunc(r.get("arquivo_path") or "", 500),
                    trunc(r.get("hash_md5") or "", 64),
                    trunc(sha256_val, 64),
                    trunc(r.get("data_hora"), 40),
                    trunc(r.get("data_msg"), 20),
                    trunc(r.get("hora_msg"), 20),
                    trunc(r.get("remetente"), 255),
                    r.get("mensagem"),
                    as_opt_int(r.get("tamanho_bytes")),
                    as_bool(r.get("excluida"), False),
                    trunc(r.get("excluida_em"), 40),
                    trunc(r.get("elemento"), 120),
                    trunc(r.get("lote"), 120),
                    trunc(r.get("funcao_bobina"), 60),
                    as_opt_float(r.get("metro")),
                    as_bool(r.get("incluir_relatorio"), True),
                    as_bool(r.get("data_manual"), False),
                    trunc(r.get("nome_elemento"), 160),
                    trunc(r.get("secao"), 30),
                    trunc(r.get("origem") or "whatsapp", 40),
                    as_opt_int(r.get("posicao")),
                    as_opt_int(r.get("qtd_fusoes")),
                    as_bool(r.get("auto_classificada"), False),
                    trunc(r.get("wa_message_id"), 180),
                    trunc(r.get("group_jid"), 180),
                    as_bool(r.get("legenda_manual"), False),
                    lid, c_at, u_at,
                ))

                if sf_uuid is not None:
                    ctx_id = str(oid)
                    lk = (sf_uuid, ctx_id)
                    if lk not in existing_link_keys:
                        existing_link_keys.add(lk)
                        link_rows.append((
                            uuid.uuid4(), ws_id, sf_uuid, "rdo", "evidencias",
                            ctx_id, trunc(obra_name_by_uuid.get(oid, ""), 255),
                            f"/rdo/obras/{oid}", trunc(str(uid), 160),
                            trunc(r.get("remetente"), 160), trunc(r.get("mensagem"), 500),
                            c_at, now_utc, now_utc,
                        ))

            if ev_rows:
                await conn.executemany(
                    """
                    INSERT INTO rdo_evidencias (
                        id, workspace_id, obra_id, rdo_mensal_id, rdo_diario_id, importacao_id,
                        stored_file_id, prestador_profile_id, lote_cabo_id, projeto_elemento_id,
                        arquivo_nome, arquivo_path_legado, hash_md5, checksum_sha256,
                        data_hora, data_msg, hora_msg, remetente, mensagem, tamanho_bytes,
                        excluida, excluida_em, elemento, lote, funcao_bobina, metro,
                        incluir_relatorio, data_manual, nome_elemento, secao, origem,
                        posicao, qtd_fusoes, auto_classificada, wa_message_id, group_jid,
                        legenda_manual, legacy_id, created_at, updated_at
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,
                        $21,$22,$23,$24,$25,$26,$27,$28,$29,$30,$31,$32,$33,$34,$35,$36,$37,$38,$39,$40
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        rdo_mensal_id = EXCLUDED.rdo_mensal_id, rdo_diario_id = EXCLUDED.rdo_diario_id,
                        importacao_id = EXCLUDED.importacao_id,
                        stored_file_id = COALESCE(EXCLUDED.stored_file_id, rdo_evidencias.stored_file_id),
                        prestador_profile_id = EXCLUDED.prestador_profile_id,
                        lote_cabo_id = EXCLUDED.lote_cabo_id, projeto_elemento_id = EXCLUDED.projeto_elemento_id,
                        checksum_sha256 = COALESCE(EXCLUDED.checksum_sha256, rdo_evidencias.checksum_sha256),
                        excluida = EXCLUDED.excluida, excluida_em = EXCLUDED.excluida_em,
                        elemento = EXCLUDED.elemento, lote = EXCLUDED.lote,
                        funcao_bobina = EXCLUDED.funcao_bobina, metro = EXCLUDED.metro,
                        incluir_relatorio = EXCLUDED.incluir_relatorio, data_manual = EXCLUDED.data_manual,
                        nome_elemento = EXCLUDED.nome_elemento, secao = EXCLUDED.secao,
                        origem = EXCLUDED.origem, posicao = EXCLUDED.posicao,
                        qtd_fusoes = EXCLUDED.qtd_fusoes, auto_classificada = EXCLUDED.auto_classificada,
                        wa_message_id = EXCLUDED.wa_message_id, group_jid = EXCLUDED.group_jid,
                        legenda_manual = EXCLUDED.legenda_manual, legacy_id = EXCLUDED.legacy_id,
                        updated_at = EXCLUDED.updated_at
                    """,
                    ev_rows,
                )

            if link_rows:
                await conn.executemany(
                    """
                    INSERT INTO storage_file_module_links (
                        id, workspace_id, file_id, module_key, context_group, context_id,
                        context_label, target_route, external_ref, sender_name, caption,
                        occurred_at, created_at, updated_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
                    """,
                    link_rows,
                )

            # 28. Contagens finais e rdo_sync_state
            table_check_pairs = [
                ("obras", "rdo_obras"),
                ("pessoa_obras", "rdo_pessoa_obras"),
                ("pessoa_obra_grupos", "rdo_pessoa_obra_grupos"),
                ("materiais_catalogo_mestre", "rdo_materiais_mestre"),
                ("materiais_catalogo", "rdo_materiais_grade"),
                ("servicos_catalogo_mestre", "rdo_servicos_mestre"),
                ("servicos_catalogo", "rdo_servicos_grade"),
                ("servicos_catalogo_materiais", "rdo_servicos_grade_materiais"),
                ("tipos_cabo", "rdo_tipos_cabo"),
                ("tipos_cabo_materiais", "rdo_tipos_cabo_materiais"),
                ("lotes_cabo", "rdo_lotes_cabo"),
                ("kits_elementos_fusao", "rdo_kits_fusao"),
                ("kits_elementos_fusao_materiais", "rdo_kits_fusao_materiais"),
                ("kits_elementos_fusao_servicos", "rdo_kits_fusao_servicos"),
                ("kits_lancamento", "rdo_kits_lancamento"),
                ("kits_lancamento_materiais", "rdo_kits_lancamento_materiais"),
                ("kits_lancamento_servicos", "rdo_kits_lancamento_servicos"),
                ("projeto_elementos", "rdo_projeto_elementos"),
                ("projeto_elementos_historico", "rdo_projeto_elementos_historico"),
                ("rdo_mensais", "rdo_mensais"),
                ("rdo_diarios", "rdo_diarios"),
                ("rdo_valores", "rdo_valores"),
                ("rdo_trechos", "rdo_trechos"),
                ("painel_itens", "rdo_painel_itens"),
                ("documentos_fiscais", "rdo_documentos_fiscais"),
                ("movimentacoes_materiais", "rdo_movimentacoes_materiais"),
                ("whatsapp_importacoes", "rdo_whatsapp_importacoes"),
                ("whatsapp_evidencias", "rdo_evidencias"),
            ]

            source_counts = {
                "usuarios": len(data["usuarios"]),
                "pessoas": len(data["pessoas"]),
            }
            target_counts = {
                "rdo_user_profiles": int(
                    await conn.fetchval(
                        "SELECT COUNT(*) FROM rdo_user_profiles WHERE workspace_id = $1",
                        ws_id,
                    )
                ),
            }
            mismatches = []

            for src_tbl, tgt_tbl in table_check_pairs:
                src_cnt = len(data[src_tbl])
                tgt_cnt = int(
                    await conn.fetchval(
                        f"SELECT COUNT(*) FROM {tgt_tbl} WHERE workspace_id = $1",
                        ws_id,
                    )
                )
                source_counts[src_tbl] = src_cnt
                target_counts[tgt_tbl] = tgt_cnt
                if delta_since_seq is None and tgt_cnt < src_cnt:
                    mismatches.append(f"{src_tbl}->{tgt_tbl}: source={src_cnt}, target={tgt_cnt}")

            # Garante Zero-Member: nenhum prestador em workspace_members
            prestadores_in_wm = int(
                await conn.fetchval(
                    """
                    SELECT COUNT(*)
                    FROM rdo_user_profiles p
                    JOIN workspace_members m
                      ON m.workspace_id = p.workspace_id AND m.user_id = p.user_id
                    WHERE p.workspace_id = $1 AND p.perfil = 'prestador'
                    """,
                    ws_id,
                )
            )
            if prestadores_in_wm > 0:
                mismatches.append(f"zero_member_violation: {prestadores_in_wm} prestadores em workspace_members")

            summary_payload = {
                "source_counts": source_counts,
                "target_counts": target_counts,
                "users_reconciled": users_reconciled,
                "users_created": users_created,
                "prestadores_reconciled": prestadores_reconciled,
                "prestadores_created": prestadores_created,
                "media_reused": media_stats["media_reused"],
                "media_hardlinked": media_stats["media_hardlinked"],
                "media_copied": media_stats["media_copied"],
                "media_missing": media_stats["media_missing"],
                "module_links_created": len(link_rows),
                "last_sqlite_seq": last_sqlite_seq,
                "delta_since_seq": delta_since_seq,
            }

            await conn.execute(
                """
                INSERT INTO projects (
                    id, workspace_id, slug, name, description, kind, status,
                    domain, dev_path, prod_path, git_repo_url, stack, obsidian_path,
                    is_archived, created_at, updated_at
                )
                VALUES (
                    $1, $2, 'rdo', 'RDO — Gestão de Obras',
                    'Sistema de Gestão e Emissão de RDO (SoftForge 2ª Geração — Satélite SPA + Fatia Headless)',
                    'product', 'active',
                    'rdo.redepronta.com',
                    '/var/www/dev2-rdo.redepronta.com',
                    '/var/www/rdo.redepronta.com',
                    'git@github.com:omauriciofala/rdo.redepronta.com.git',
                    'React 19 + TypeScript + Vite + Tailwind CSS v4 (Design Suíço 0px) + Nginx + SoftForge API Headless',
                    '5. Agêntico/Projetos/rdo.redepronta.com',
                    FALSE, $3, $3
                )
                ON CONFLICT (workspace_id, slug) DO UPDATE SET
                    name = EXCLUDED.name,
                    description = EXCLUDED.description,
                    kind = EXCLUDED.kind,
                    status = EXCLUDED.status,
                    domain = EXCLUDED.domain,
                    dev_path = EXCLUDED.dev_path,
                    prod_path = EXCLUDED.prod_path,
                    git_repo_url = EXCLUDED.git_repo_url,
                    stack = EXCLUDED.stack,
                    obsidian_path = EXCLUDED.obsidian_path,
                    is_archived = FALSE,
                    updated_at = EXCLUDED.updated_at
                """,
                uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id_str}:project:rdo"),
                ws_id,
                now_utc,
            )

            await conn.execute(
                """
                INSERT INTO rdo_sync_state (id, workspace_id, last_sqlite_seq, last_synced_at, summary_json, created_at, updated_at)
                VALUES ($1, $2, $3, $4, $5::json, $4, $4)
                ON CONFLICT (workspace_id) DO UPDATE SET
                    last_sqlite_seq = EXCLUDED.last_sqlite_seq,
                    last_synced_at = EXCLUDED.last_synced_at,
                    summary_json = EXCLUDED.summary_json,
                    updated_at = EXCLUDED.updated_at
                """,
                uuid.uuid5(uuid.NAMESPACE_DNS, f"{ws_id_str}:rdo_sync_state"),
                ws_id,
                last_sqlite_seq,
                now_utc,
                json.dumps(summary_payload, ensure_ascii=False),
            )

            if apply_mode:
                await tx.commit()
            else:
                await tx.rollback()

            return {
                "dry_run": not apply_mode,
                "workspace_id": ws_id_str,
                "workspace_slug": ws_slug,
                "users_reconciled": users_reconciled,
                "users_created": users_created,
                "prestadores_reconciled": prestadores_reconciled,
                "prestadores_created": prestadores_created,
                "prestadores_in_workspace_members": prestadores_in_wm,
                "source_counts": source_counts,
                "target_counts": target_counts,
                "mismatches": mismatches,
                "media_reused": media_stats["media_reused"],
                "media_hardlinked": media_stats["media_hardlinked"],
                "media_copied": media_stats["media_copied"],
                "media_missing": media_stats["media_missing"],
                "module_links_created": len(link_rows),
                "last_sqlite_seq": last_sqlite_seq,
                "delta_since_seq": delta_since_seq,
            }
        except Exception:
            await tx.rollback()
            raise
    finally:
        await conn.close()
'''


POSTGRES_READONLY_DRYRUN_CODE = r'''
import os
import re
import unicodedata
import uuid

import asyncpg

NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
MULTI_DASH_RE = re.compile(r"-{2,}")


def norm_phone_key(raw):
    d = re.sub(r"\D+", "", str(raw or ""))
    if d.startswith("55") and len(d) >= 12:
        d = d[2:]
    if len(d) < 10:
        return ""
    return f"{d[:2]}{d[-8:]}"


def slugify(val, max_len=120, fallback="item"):
    raw = str(val or "").strip() or fallback
    norm = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii").lower()
    cleaned = NON_ALNUM_RE.sub("-", norm).strip("-")
    cleaned = MULTI_DASH_RE.sub("-", cleaned)
    if max_len > 0 and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("-")
    return cleaned or fallback[:max_len]


def stable_uuid(existing, ws_id_str, table, legacy_id):
    if existing:
        try:
            return uuid.UUID(str(existing).strip())
        except ValueError:
            pass
    return uuid.uuid5(uuid.NAMESPACE_URL, f"rdo:{ws_id_str}:{table}:{legacy_id}")


def as_opt_int(val):
    if val is None or val == "":
        return None
    return int(val)


async def main_async(payload):
    db_url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(db_url)
    ws_slug = payload["workspace_slug"]
    data = payload["data"]
    ev_media_map = {int(k): v for k, v in payload["evidencia_media_map"].items()}
    media_stats = payload["media_stats"]
    last_sqlite_seq = int(payload["last_sqlite_seq"])
    delta_since_seq = payload.get("delta_since_seq")
    expected_rdo_tables = list(payload.get("expected_rdo_tables") or [])

    try:
        tx = conn.transaction(readonly=True)
        await tx.start()
        try:
            ws_row = await conn.fetchrow(
                "SELECT id, slug, name, owner_id FROM workspaces WHERE slug = $1",
                ws_slug,
            )
            if ws_row is None:
                raise RuntimeError(f"Workspace '{ws_slug}' não encontrado.")
            ws_id = ws_row["id"]
            ws_id_str = str(ws_id)

            present_tables_rows = await conn.fetch(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = ANY($1::text[])
                """,
                expected_rdo_tables,
            )
            present_tables = {str(r["table_name"]) for r in present_tables_rows}
            missing_rdo_tables = [t for t in expected_rdo_tables if t not in present_tables]
            schema_0118_applied = len(missing_rdo_tables) == 0 and len(expected_rdo_tables) > 0

            # 1. Staff (usuarios -> users + workspace_members + rdo_user_profiles)
            existing_users_rows = await conn.fetch(
                "SELECT id, email, hashed_password, full_name, is_active, is_superuser FROM users"
            )
            users_by_email = {
                str(r["email"]).strip().lower(): dict(r)
                for r in existing_users_rows
                if r["email"]
            }
            users_by_id = {r["id"]: dict(r) for r in existing_users_rows}

            existing_members_rows = await conn.fetch(
                "SELECT id, user_id, role, allowed_modules, custom_role_key FROM workspace_members WHERE workspace_id = $1",
                ws_id,
            )
            members_by_uid = {r["user_id"]: dict(r) for r in existing_members_rows}

            existing_profiles_rows = []
            if "rdo_user_profiles" in present_tables:
                existing_profiles_rows = [
                    dict(r)
                    for r in await conn.fetch(
                        "SELECT id, user_id, person_id, legacy_usuario_id, legacy_pessoa_id, login_alias FROM rdo_user_profiles WHERE workspace_id = $1",
                        ws_id,
                    )
                ]
            profiles_by_uid = {r["user_id"]: r for r in existing_profiles_rows}

            usuario_id_to_user_uuid = {}
            projected_profile_uids = set(profiles_by_uid.keys())
            users_reconciled = 0
            users_created = 0

            for u in data["usuarios"]:
                leg_uid = int(u["id"])
                email = str(u.get("email") or "").strip().lower()
                if not email:
                    login_raw = str(u.get("login") or f"usuario-{leg_uid}").strip().lower()
                    email = login_raw if "@" in login_raw else f"{slugify(login_raw)}@rdo.redepronta.com"

                existing_u = users_by_email.get(email)
                if existing_u is not None:
                    sf_uid = existing_u["id"]
                    users_reconciled += 1
                else:
                    sf_uid = stable_uuid(u.get("uuid"), ws_id_str, "usuarios", leg_uid)
                    if sf_uid in users_by_id:
                        sf_uid = uuid.uuid4()
                    users_created += 1
                    users_by_email[email] = {"id": sf_uid, "email": email}
                    users_by_id[sf_uid] = users_by_email[email]

                usuario_id_to_user_uuid[leg_uid] = sf_uid
                projected_profile_uids.add(sf_uid)

            # 2. Grupo PRESTADORES RDO
            grp_row = await conn.fetchrow(
                "SELECT id FROM pessoas_groups WHERE workspace_id = $1 AND UPPER(name) = 'PRESTADORES RDO' AND is_trashed = FALSE LIMIT 1",
                ws_id,
            )
            prestadores_group_exists = grp_row is not None

            # 3. Prestadores (pessoas -> pessoas_persons + users + rdo_user_profiles, ZERO-MEMBER!)
            existing_persons_rows = await conn.fetch(
                """
                SELECT id, user_id, code, slug, name, profile_name, doc_num,
                       ct_main_email, ct_whatsapp_phone, ct_mobile_phone, legacy_uuid, is_trashed
                FROM pessoas_persons
                WHERE workspace_id = $1
                """,
                ws_id,
            )
            existing_persons = [dict(r) for r in existing_persons_rows]
            persons_by_id = {r["id"]: r for r in existing_persons}
            persons_by_leg_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_persons
                if r.get("legacy_uuid") and not r.get("is_trashed")
            }
            persons_by_email = {}
            persons_by_phone = {}
            for r in existing_persons:
                if r.get("is_trashed"):
                    continue
                em = str(r.get("ct_main_email") or "").strip().lower()
                if em and "@" in em:
                    persons_by_email.setdefault(em, []).append(r)
                for ph in (r.get("ct_whatsapp_phone"), r.get("ct_mobile_phone")):
                    k = norm_phone_key(ph)
                    if k:
                        persons_by_phone.setdefault(k, []).append(r)

            def pick_best_person_candidate(cands):
                unique_map = {c["id"]: c for c in cands}
                ranked = sorted(
                    unique_map.values(),
                    key=lambda c: (
                        1 if (c.get("ct_main_email") and "@" in str(c["ct_main_email"])) else 0,
                        1 if c.get("doc_num") else 0,
                        1 if c.get("user_id") else 0,
                        len(str(c.get("name") or "")),
                    ),
                    reverse=True,
                )
                return ranked[0] if ranked else None

            pessoa_id_to_profile_uuid = {}
            prestador_user_uuids = []
            prestadores_reconciled = 0
            prestadores_created = 0
            prestadores_reconciled_by_phone = 0
            prestadores_reconciled_by_uuid = 0
            prestadores_reconciled_by_email = 0
            prestadores_users_reconciled = 0
            prestadores_users_created = 0

            for p in data["pessoas"]:
                leg_pid = int(p["id"])
                apelido_raw = str(p.get("nome") or f"PRESTADOR {leg_pid}").strip()
                wa_raw = str(p.get("whatsapp_e164") or p.get("whatsapp") or "").strip() or None
                wa_key = norm_phone_key(wa_raw)
                p_email_src = str(p.get("email") or "").strip().lower()
                p_uuid_str = str(p.get("uuid") or "").strip().lower()

                matched_person = None
                match_via = None
                if p_uuid_str:
                    try:
                        cand_uid = uuid.UUID(p_uuid_str)
                        if cand_uid in persons_by_id and not persons_by_id[cand_uid].get("is_trashed"):
                            matched_person = persons_by_id[cand_uid]
                            match_via = "uuid"
                    except ValueError:
                        pass
                if matched_person is None and p_uuid_str and p_uuid_str in persons_by_leg_uuid:
                    matched_person = persons_by_leg_uuid[p_uuid_str]
                    match_via = "uuid"
                if matched_person is None and p_email_src and p_email_src in persons_by_email:
                    matched_person = pick_best_person_candidate(persons_by_email[p_email_src])
                    match_via = "email"
                if matched_person is None and wa_key and wa_key in persons_by_phone:
                    matched_person = pick_best_person_candidate(persons_by_phone[wa_key])
                    match_via = "phone"

                existing_prof_by_leg = next(
                    (r for r in existing_profiles_rows if r.get("legacy_pessoa_id") == leg_pid),
                    None,
                )
                if matched_person is None and existing_prof_by_leg and existing_prof_by_leg.get("person_id"):
                    matched_person = persons_by_id.get(existing_prof_by_leg["person_id"])
                    match_via = "profile"

                slug_base = slugify(apelido_raw, max_len=120, fallback=f"prestador-{leg_pid}")

                if matched_person is not None:
                    person_uuid = matched_person["id"]
                    prestadores_reconciled += 1
                    if match_via == "phone":
                        prestadores_reconciled_by_phone += 1
                    elif match_via == "email":
                        prestadores_reconciled_by_email += 1
                    elif match_via == "uuid":
                        prestadores_reconciled_by_uuid += 1
                    person_email = str(matched_person.get("ct_main_email") or "").strip().lower() or None
                    person_existing_uid = matched_person.get("user_id")
                else:
                    person_uuid = stable_uuid(p.get("uuid"), ws_id_str, "pessoas", leg_pid)
                    if person_uuid in persons_by_id:
                        person_uuid = uuid.uuid4()
                    prestadores_created += 1
                    person_email = p_email_src or None
                    person_existing_uid = None
                    persons_by_id[person_uuid] = {
                        "id": person_uuid,
                        "ct_main_email": person_email,
                        "user_id": None,
                    }

                user_uuid = None
                if existing_prof_by_leg is not None:
                    user_uuid = existing_prof_by_leg["user_id"]
                elif person_existing_uid is not None and person_existing_uid in users_by_id:
                    user_uuid = person_existing_uid
                elif person_email and person_email in users_by_email:
                    user_uuid = users_by_email[person_email]["id"]

                if user_uuid is not None:
                    prestadores_users_reconciled += 1
                else:
                    if person_email and person_email not in users_by_email:
                        final_email = person_email
                    else:
                        cand_email = f"{slug_base}@prestador.redepronta.com"
                        suffix = 2
                        while cand_email in users_by_email:
                            cand_email = f"{slug_base}-{suffix}@prestador.redepronta.com"
                            suffix += 1
                        final_email = cand_email
                    user_uuid = stable_uuid(None, ws_id_str, "prestador_user", leg_pid)
                    if user_uuid in users_by_id:
                        user_uuid = uuid.uuid4()
                    users_by_email[final_email] = {"id": user_uuid, "email": final_email}
                    users_by_id[user_uuid] = users_by_email[final_email]
                    prestadores_users_created += 1

                prestador_user_uuids.append(user_uuid)
                projected_profile_uids.add(user_uuid)
                existing_prof = profiles_by_uid.get(user_uuid)
                prof_id = (
                    existing_prof["id"]
                    if existing_prof
                    else stable_uuid(None, ws_id_str, "rdo_profile_pessoa", leg_pid)
                )
                pessoa_id_to_profile_uuid[leg_pid] = prof_id

            prestadores_in_wm = sum(1 for uid in prestador_user_uuids if uid in members_by_uid)

            # 4. Lookup opcional em suprimentos_materials e suprimentos_services
            sup_mat_rows = await conn.fetch(
                "SELECT id, code, code_own FROM suprimentos_materials WHERE workspace_id = $1",
                ws_id,
            )
            sup_mat_by_code = {}
            for sm in sup_mat_rows:
                if sm["code"]:
                    sup_mat_by_code[str(sm["code"]).strip().upper()] = sm["id"]
                if sm["code_own"]:
                    sup_mat_by_code.setdefault(str(sm["code_own"]).strip().upper(), sm["id"])

            sup_svc_rows = await conn.fetch(
                "SELECT id, code FROM suprimentos_services WHERE workspace_id = $1",
                ws_id,
            )
            sup_svc_by_code = {
                str(ss["code"]).strip().upper(): ss["id"]
                for ss in sup_svc_rows
                if ss["code"]
            }

            # 5. Projeção 1:1 das 28 tabelas de domínio com validação de integridade referencial
            obra_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "obras", int(r["id"]))
                for r in data["obras"]
            }
            po_keys = {
                (obra_map[as_opt_int(r.get("obra_id"))], pessoa_id_to_profile_uuid[as_opt_int(r.get("pessoa_id"))])
                for r in data["pessoa_obras"]
                if as_opt_int(r.get("obra_id")) in obra_map
                and as_opt_int(r.get("pessoa_id")) in pessoa_id_to_profile_uuid
            }
            pog_keys = {
                (
                    pessoa_id_to_profile_uuid[as_opt_int(r.get("pessoa_id"))],
                    obra_map[as_opt_int(r.get("obra_id"))],
                    str(r.get("secao") or "fusao")[:30],
                    str(r.get("group_jid") or "")[:180],
                )
                for r in data["pessoa_obra_grupos"]
                if as_opt_int(r.get("obra_id")) in obra_map
                and as_opt_int(r.get("pessoa_id")) in pessoa_id_to_profile_uuid
            }

            mat_mestre_map = {}
            mat_mestre_saps = set()
            sup_mat_autolinked = 0
            for r in data["materiais_catalogo_mestre"]:
                lid = int(r["id"])
                sap = str(r.get("codigo_sap") or "").strip()[:80]
                mat_mestre_map[lid] = stable_uuid(r.get("uuid"), ws_id_str, "materiais_catalogo_mestre", lid)
                mat_mestre_saps.add(sap)
                if sap and sap.upper() in sup_mat_by_code:
                    sup_mat_autolinked += 1

            svc_mestre_map = {}
            svc_mestre_lpus = set()
            sup_svc_autolinked = 0
            for r in data["servicos_catalogo_mestre"]:
                lid = int(r["id"])
                lpu = str(r.get("codigo_lpu") or "").strip()[:80]
                svc_mestre_map[lid] = stable_uuid(r.get("uuid"), ws_id_str, "servicos_catalogo_mestre", lid)
                svc_mestre_lpus.add(lpu)
                if lpu and lpu.upper() in sup_svc_by_code:
                    sup_svc_autolinked += 1

            svc_grade_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "servicos_catalogo", int(r["id"]))
                for r in data["servicos_catalogo"]
            }
            sgm_keys = {
                (svc_grade_map[as_opt_int(r.get("servico_id"))], str(r.get("codigo_sap") or "")[:80])
                for r in data["servicos_catalogo_materiais"]
                if as_opt_int(r.get("servico_id")) in svc_grade_map
            }
            tc_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "tipos_cabo", int(r["id"]))
                for r in data["tipos_cabo"]
            }
            tcm_keys = {
                (tc_map[as_opt_int(r.get("tipo_cabo_id"))], str(r.get("codigo_sap") or "")[:80])
                for r in data["tipos_cabo_materiais"]
                if as_opt_int(r.get("tipo_cabo_id")) in tc_map
            }
            lote_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "lotes_cabo", int(r["id"]))
                for r in data["lotes_cabo"]
            }
            kf_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "kits_elementos_fusao", int(r["id"]))
                for r in data["kits_elementos_fusao"]
            }
            kfm_keys = {
                (kf_map[as_opt_int(r.get("kit_id"))], str(r.get("codigo_sap") or "")[:80])
                for r in data["kits_elementos_fusao_materiais"]
                if as_opt_int(r.get("kit_id")) in kf_map
            }
            kfs_keys = {
                (kf_map[as_opt_int(r.get("kit_id"))], str(r.get("servico_lpu") or "")[:80])
                for r in data["kits_elementos_fusao_servicos"]
                if as_opt_int(r.get("kit_id")) in kf_map
            }
            kl_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "kits_lancamento", int(r["id"]))
                for r in data["kits_lancamento"]
            }
            klm_keys = {
                (kl_map[as_opt_int(r.get("kit_id"))], str(r.get("codigo_sap") or "")[:80])
                for r in data["kits_lancamento_materiais"]
                if as_opt_int(r.get("kit_id")) in kl_map
            }
            kls_keys = {
                (kl_map[as_opt_int(r.get("kit_id"))], str(r.get("servico_lpu") or "")[:80])
                for r in data["kits_lancamento_servicos"]
                if as_opt_int(r.get("kit_id")) in kl_map
            }
            pe_map = {}
            pe_keys = set()
            for r in data["projeto_elementos"]:
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                lid = int(r["id"])
                pe_map[lid] = stable_uuid(r.get("uuid"), ws_id_str, "projeto_elementos", lid)
                pe_keys.add((oid, str(r.get("codigo") or "")[:160]))
            peh_count = sum(
                1
                for r in data["projeto_elementos_historico"]
                if as_opt_int(r.get("obra_id")) in obra_map
                and as_opt_int(r.get("projeto_elemento_id")) in pe_map
            )
            mensal_map = {}
            mensal_keys = set()
            for r in data["rdo_mensais"]:
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                lid = int(r["id"])
                mensal_map[lid] = stable_uuid(r.get("uuid"), ws_id_str, "rdo_mensais", lid)
                mensal_keys.add((oid, int(r.get("ano") or 0), int(r.get("mes") or 0)))
            diario_map = {}
            for r in data["rdo_diarios"]:
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                lid = int(r["id"])
                diario_map[lid] = stable_uuid(r.get("uuid"), ws_id_str, "rdo_diarios", lid)
            rv_count = sum(1 for r in data["rdo_valores"] if as_opt_int(r.get("rdo_diario_id")) in diario_map)
            rt_count = sum(1 for r in data["rdo_trechos"] if as_opt_int(r.get("rdo_diario_id")) in diario_map)
            pi_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "painel_itens", int(r["id"]))
                for r in data["painel_itens"]
                if as_opt_int(r.get("obra_id")) in obra_map
            }
            df_count = len(data["documentos_fiscais"])
            mmov_count = sum(
                1
                for r in data["movimentacoes_materiais"]
                if as_opt_int(r.get("painel_item_id")) in pi_map
            )
            imp_map = {
                int(r["id"]): stable_uuid(r.get("uuid"), ws_id_str, "whatsapp_importacoes", int(r["id"]))
                for r in data["whatsapp_importacoes"]
                if as_opt_int(r.get("obra_id")) in obra_map
            }

            existing_links = await conn.fetch(
                """
                SELECT file_id, context_id
                FROM storage_file_module_links
                WHERE workspace_id = $1 AND module_key = 'rdo' AND context_group = 'evidencias'
                """,
                ws_id,
            )
            existing_link_keys = {(str(r["file_id"]), str(r["context_id"] or "")) for r in existing_links}
            ev_count = 0
            new_links_count = 0
            for r in data["whatsapp_evidencias"]:
                oid = obra_map.get(as_opt_int(r.get("obra_id")))
                if not oid:
                    continue
                ev_count += 1
                lid = int(r["id"])
                sf_id_str, _ = ev_media_map.get(lid, (None, None))
                if sf_id_str:
                    lk = (sf_id_str, str(oid))
                    if lk not in existing_link_keys:
                        existing_link_keys.add(lk)
                        new_links_count += 1

            projected_target_counts = {
                "rdo_user_profiles": len(projected_profile_uids),
                "rdo_obras": len(obra_map),
                "rdo_pessoa_obras": len(po_keys),
                "rdo_pessoa_obra_grupos": len(pog_keys),
                "rdo_materiais_mestre": len(mat_mestre_saps),
                "rdo_materiais_grade": len(data["materiais_catalogo"]),
                "rdo_servicos_mestre": len(svc_mestre_lpus),
                "rdo_servicos_grade": len(svc_grade_map),
                "rdo_servicos_grade_materiais": len(sgm_keys),
                "rdo_tipos_cabo": len(tc_map),
                "rdo_tipos_cabo_materiais": len(tcm_keys),
                "rdo_lotes_cabo": len(lote_map),
                "rdo_kits_fusao": len(kf_map),
                "rdo_kits_fusao_materiais": len(kfm_keys),
                "rdo_kits_fusao_servicos": len(kfs_keys),
                "rdo_kits_lancamento": len(kl_map),
                "rdo_kits_lancamento_materiais": len(klm_keys),
                "rdo_kits_lancamento_servicos": len(kls_keys),
                "rdo_projeto_elementos": len(pe_keys),
                "rdo_projeto_elementos_historico": peh_count,
                "rdo_mensais": len(mensal_keys),
                "rdo_diarios": len(diario_map),
                "rdo_valores": rv_count,
                "rdo_trechos": rt_count,
                "rdo_painel_itens": len(pi_map),
                "rdo_documentos_fiscais": df_count,
                "rdo_movimentacoes_materiais": mmov_count,
                "rdo_whatsapp_importacoes": len(imp_map),
                "rdo_evidencias": ev_count,
            }

            table_check_pairs = [
                ("obras", "rdo_obras"),
                ("pessoa_obras", "rdo_pessoa_obras"),
                ("pessoa_obra_grupos", "rdo_pessoa_obra_grupos"),
                ("materiais_catalogo_mestre", "rdo_materiais_mestre"),
                ("materiais_catalogo", "rdo_materiais_grade"),
                ("servicos_catalogo_mestre", "rdo_servicos_mestre"),
                ("servicos_catalogo", "rdo_servicos_grade"),
                ("servicos_catalogo_materiais", "rdo_servicos_grade_materiais"),
                ("tipos_cabo", "rdo_tipos_cabo"),
                ("tipos_cabo_materiais", "rdo_tipos_cabo_materiais"),
                ("lotes_cabo", "rdo_lotes_cabo"),
                ("kits_elementos_fusao", "rdo_kits_fusao"),
                ("kits_elementos_fusao_materiais", "rdo_kits_fusao_materiais"),
                ("kits_elementos_fusao_servicos", "rdo_kits_fusao_servicos"),
                ("kits_lancamento", "rdo_kits_lancamento"),
                ("kits_lancamento_materiais", "rdo_kits_lancamento_materiais"),
                ("kits_lancamento_servicos", "rdo_kits_lancamento_servicos"),
                ("projeto_elementos", "rdo_projeto_elementos"),
                ("projeto_elementos_historico", "rdo_projeto_elementos_historico"),
                ("rdo_mensais", "rdo_mensais"),
                ("rdo_diarios", "rdo_diarios"),
                ("rdo_valores", "rdo_valores"),
                ("rdo_trechos", "rdo_trechos"),
                ("painel_itens", "rdo_painel_itens"),
                ("documentos_fiscais", "rdo_documentos_fiscais"),
                ("movimentacoes_materiais", "rdo_movimentacoes_materiais"),
                ("whatsapp_importacoes", "rdo_whatsapp_importacoes"),
                ("whatsapp_evidencias", "rdo_evidencias"),
            ]

            source_counts = {
                "usuarios": len(data["usuarios"]),
                "pessoas": len(data["pessoas"]),
            }
            mismatches = []
            for src_tbl, tgt_tbl in table_check_pairs:
                src_cnt = len(data[src_tbl])
                tgt_cnt = projected_target_counts[tgt_tbl]
                source_counts[src_tbl] = src_cnt
                if delta_since_seq is None and tgt_cnt < src_cnt:
                    mismatches.append(f"{src_tbl}->{tgt_tbl}: source={src_cnt}, projected={tgt_cnt}")

            expected_profiles = len(data["usuarios"]) + len(data["pessoas"])
            if projected_target_counts["rdo_user_profiles"] < expected_profiles:
                mismatches.append(
                    f"usuarios+pessoas->rdo_user_profiles: source={expected_profiles}, projected={projected_target_counts['rdo_user_profiles']}"
                )

            if prestadores_in_wm > 0:
                mismatches.append(
                    f"zero_member_violation: {prestadores_in_wm} prestadores já presentes em workspace_members"
                )

            return {
                "dry_run": True,
                "readonly_transaction": True,
                "schema_0118_applied": schema_0118_applied,
                "missing_rdo_tables_count": len(missing_rdo_tables),
                "workspace_id": ws_id_str,
                "workspace_slug": ws_slug,
                "prestadores_group_exists": prestadores_group_exists,
                "users_reconciled": users_reconciled,
                "users_created": users_created,
                "prestadores_reconciled": prestadores_reconciled,
                "prestadores_created": prestadores_created,
                "prestadores_reconciled_by_uuid": prestadores_reconciled_by_uuid,
                "prestadores_reconciled_by_email": prestadores_reconciled_by_email,
                "prestadores_reconciled_by_phone": prestadores_reconciled_by_phone,
                "prestadores_users_reconciled": prestadores_users_reconciled,
                "prestadores_users_created": prestadores_users_created,
                "prestadores_in_workspace_members": prestadores_in_wm,
                "suprimentos_materials_autolinked": sup_mat_autolinked,
                "suprimentos_services_autolinked": sup_svc_autolinked,
                "source_counts": source_counts,
                "target_counts": projected_target_counts,
                "mismatches": mismatches,
                "media_reused": media_stats["media_reused"],
                "media_hardlinked": media_stats["media_hardlinked"],
                "media_copied": media_stats["media_copied"],
                "media_missing": media_stats["media_missing"],
                "module_links_created": new_links_count,
                "last_sqlite_seq": last_sqlite_seq,
                "delta_since_seq": delta_since_seq,
            }
        finally:
            await tx.rollback()
    finally:
        await conn.close()
'''


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ETL idempotente RDO (SQLite produção) -> SoftForge (PostgreSQL + Storage)."
    )
    parser.add_argument(
        "--env",
        choices=("dev", "prod"),
        default="dev",
        help="Ambiente SoftForge alvo (padrão: dev).",
    )
    parser.add_argument(
        "--workspace-slug",
        default=DEFAULT_WORKSPACE_SLUG,
        help=f"Slug do workspace alvo no PostgreSQL (padrão: {DEFAULT_WORKSPACE_SLUG}).",
    )
    parser.add_argument(
        "--sqlite-path",
        default=DEFAULT_SQLITE_PATH,
        help=f"Caminho para o banco SQLite de origem (padrão: {DEFAULT_SQLITE_PATH}).",
    )
    parser.add_argument(
        "--media-root",
        default=DEFAULT_MEDIA_ROOT,
        help=f"Diretório raiz de mídias do RDO (padrão: {DEFAULT_MEDIA_ROOT}).",
    )
    parser.add_argument(
        "--uploads-root",
        default=None,
        help="Diretório de uploads do SoftForge no host (padrão derivado de --env).",
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Override opcional de DATABASE_URL do PostgreSQL destino.",
    )
    parser.add_argument(
        "--delta-since-seq",
        type=int,
        default=None,
        help="Executa carga incremental para registros alterados em sf_sync_journal com seq > N.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa em transação e faz ROLLBACK ao final sem alterar disco ou banco (padrão).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Aplica hardlinks de mídia e COMMIT transacional no PostgreSQL.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    apply_mode = bool(args.apply)
    sqlite_path = Path(args.sqlite_path)
    media_root = Path(args.media_root)
    uploads_root = Path(args.uploads_root or UPLOADS_ROOT_BY_ENV[args.env])

    # Em `--env prod --dry-run` (pré-cutover), executa estritamente READ ONLY via `softforge-dev-api`
    # apontando para `softforge_db` lido de `/var/www/sf.redepronta.com/.env.prod` (sem logar credenciais).
    effective_database_url = args.database_url
    exec_container: str | None = None
    if args.env == "prod" and not apply_mode:
        if not effective_database_url:
            effective_database_url = resolve_prod_database_url_from_env_file()
        exec_container = CONTAINER_BY_ENV["dev"]

    # 1. Pré-leitura READ ONLY no Postgres destino (workspace_id + checksums em stored_files + schema 0118)
    prescan = _run_remote_async_script(
        env_name=args.env,
        database_url=effective_database_url,
        code=PRESCAN_CODE,
        payload_obj={
            "workspace_slug": args.workspace_slug,
            "expected_rdo_tables": list(EXPECTED_RDO_TABLES),
        },
        exec_container=exec_container,
    )
    workspace_id = prescan["workspace_id"]
    existing_sha_map = prescan["existing_sha_to_file_id"]
    max_arq_code = int(prescan["max_arq_code"])
    schema_0118_applied = bool(prescan.get("schema_0118_applied", True))

    # 2. Extração READ-ONLY do SQLite
    data, sf_files_index, last_sqlite_seq = extract_rdo_sqlite_readonly(
        sqlite_path,
        delta_since_seq=args.delta_since_seq,
    )

    # 3. Deriva hashes bcrypt iniciais determinísticos para prestadores (sem logar segredos)
    prestador_hashes: dict[str, str] = {}
    if apply_mode or (args.env != "prod" and schema_0118_applied):
        for p in data["pessoas"]:
            leg_pid = int(p["id"])
            p_uuid = stable_uuid(p.get("uuid"), workspace_id, "pessoas", leg_pid)
            prestador_hashes[str(leg_pid)] = derive_prestador_bcrypt_hash(workspace_id, leg_pid, p_uuid)

    # 4. Deduplicação SHA-256 + hardlinks no host (0 bytes extras no SSD; no-op em disco se dry-run)
    new_stored_files, ev_media_map, media_stats = prepare_media_hardlinks(
        data["whatsapp_evidencias"],
        sf_files_index,
        existing_sha_map,
        max_arq_code,
        workspace_id=workspace_id,
        media_root=media_root,
        uploads_root=uploads_root,
        apply_mode=apply_mode,
    )

    # 5. Carga transacional ou simulação estritamente READ ONLY no PostgreSQL
    use_readonly_dryrun = (not apply_mode) and (args.env == "prod" or not schema_0118_applied)
    if use_readonly_dryrun:
        report = _run_remote_async_script(
            env_name=args.env,
            database_url=effective_database_url,
            code=POSTGRES_READONLY_DRYRUN_CODE,
            payload_obj={
                "workspace_slug": args.workspace_slug,
                "data": data,
                "evidencia_media_map": {str(k): list(v) for k, v in ev_media_map.items()},
                "media_stats": media_stats,
                "last_sqlite_seq": last_sqlite_seq,
                "delta_since_seq": args.delta_since_seq,
                "expected_rdo_tables": list(EXPECTED_RDO_TABLES),
            },
            exec_container=exec_container,
        )
        report["existing_stored_files_in_workspace"] = int(prescan.get("existing_stored_files_count", 0))
    else:
        if not schema_0118_applied:
            raise RuntimeError(
                "Migração Alembic 0118 (tabelas rdo_*) ainda não foi aplicada no banco destino. "
                "Execute `alembic upgrade heads` antes de rodar `--apply`."
            )
        report = _run_remote_async_script(
            env_name=args.env,
            database_url=effective_database_url,
            code=POSTGRES_APPLY_CODE,
            payload_obj={
                "apply": apply_mode,
                "workspace_slug": args.workspace_slug,
                "data": data,
                "prestador_hashes": prestador_hashes,
                "new_stored_files": new_stored_files,
                "evidencia_media_map": {str(k): list(v) for k, v in ev_media_map.items()},
                "media_stats": media_stats,
                "last_sqlite_seq": last_sqlite_seq,
                "delta_since_seq": args.delta_since_seq,
            },
            exec_container=exec_container,
        )
        report["schema_0118_applied"] = True
        report["readonly_transaction"] = False

    report["env"] = args.env
    report["execution_container"] = exec_container or CONTAINER_BY_ENV[args.env]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not report.get("mismatches") else 1


if __name__ == "__main__":
    raise SystemExit(main())
