#!/usr/bin/env python3
"""ETL idempotente — Onda 2: app.redepronta.com (rp_pro_db, provider_id=2) -> SoftForge.

Migra (sempre preservando registros existentes no SoftForge e garantindo 0 duplicatas):
  1. stock_depots                      -> suprimentos_depots (2 passadas: criação/enriquecimento + over_id->parent_id)
  2. materials + materials_codes       -> suprimentos_materials (merge idempotente de requester_codes)
  3. stock_operations + stock          -> suprimentos_operations + suprimentos_operation_items
  4. recálculo determinístico          -> suprimentos_balances
  5. stock_serial                      -> suprimentos_serials
  6. occur_ticket_rfo_materials        -> suprimentos_rfo_checks
  7. stock_check_rfo_data_followup     -> suprimentos_rfo_check_followups

Uso:
  python3 tools/scripts/migrate_app_redepronta_wave2.py --env dev --dry-run
  python3 tools/scripts/migrate_app_redepronta_wave2.py --env dev --apply
  python3 tools/scripts/migrate_app_redepronta_wave2.py --env prod --workspace-slug rdp --dry-run
  python3 tools/scripts/migrate_app_redepronta_wave2.py --extract-only
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_MYSQL_ENV = "/var/www/app.redepronta.com/.env"
MYSQL_BIN = "/usr/bin/mysql"

CONTAINER_BY_ENV: dict[str, str] = {
    "dev": "softforge-dev-api",
    "prod": "softforge-prod-api",
}


# =============================================================================
# 1. Leitura de credenciais e extração READ-ONLY do MySQL/MariaDB
# =============================================================================
def load_dotenv_file(env_path: Path) -> dict[str, str]:
    """Lê variáveis simples KEY=VALUE de um arquivo .env sem executá-lo."""
    if not env_path.is_file():
        raise FileNotFoundError(f"Arquivo .env não encontrado: {env_path}")
    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if (val.startswith('"') and val.endswith('"')) or (
            val.startswith("'") and val.endswith("'")
        ):
            val = val[1:-1]
        values[key] = val
    return values


def _assert_readonly_sql(sql: str) -> None:
    """Garante defensivamente que apenas SELECT será enviado ao rp_pro_db."""
    cleaned = re.sub(r"\s+", " ", sql).strip().upper()
    if not cleaned.startswith("SELECT "):
        raise ValueError(f"Query não permitida em rp_pro_db (somente SELECT): {cleaned[:80]}")
    forbidden = ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE ", "REPLACE ", "CREATE ")
    for kw in forbidden:
        if re.search(rf"\b{kw.strip()}\b", cleaned):
            raise ValueError(f"Palavra-chave proibida em consulta read-only ({kw.strip()}).")


def mysql_query_json_rows(mysql_cfg: dict[str, str], sql: str) -> list[dict[str, Any]]:
    """Executa uma consulta SELECT JSON_OBJECT(...) read-only via /usr/bin/mysql."""
    _assert_readonly_sql(sql)

    host = mysql_cfg.get("DB_HOST", "127.0.0.1")
    port = mysql_cfg.get("DB_PORT", "3306")
    user = mysql_cfg["DB_USERNAME"]
    password = mysql_cfg["DB_PASSWORD"]
    database = mysql_cfg["DB_DATABASE"]

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".cnf", encoding="utf-8", delete=True
    ) as cnf_file:
        os.chmod(cnf_file.name, 0o600)
        cnf_file.write(
            "[client]\n"
            f"host={host}\n"
            f"port={port}\n"
            f"user={user}\n"
            f"password={password}\n"
        )
        cnf_file.flush()

        cmd = [
            MYSQL_BIN,
            f"--defaults-extra-file={cnf_file.name}",
            "--default-character-set=utf8mb4",
            "--batch",
            "--raw",
            "--skip-column-names",
            database,
            "-e",
            sql,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)

    if res.returncode != 0:
        raise RuntimeError(f"Falha ao consultar MySQL ({database}): {res.stderr.strip()}")

    rows: list[dict[str, Any]] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def extract_wave2_from_mysql(env_path: Path, provider_id: int) -> dict[str, list[dict[str, Any]]]:
    """Extrai todas as entidades da Onda 2 do rp_pro_db (somente leitura, estritamente provider_id=2)."""
    cfg = load_dotenv_file(env_path)
    pid = int(provider_id)

    queries: dict[str, str] = {
        "occur_requesters": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'person_id', person_id,
                'provider_id', provider_id,
                'name', name,
                'status', status
            )
            FROM occur_requesters
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "workers": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'person_id', person_id,
                'provider_id', provider_id,
                'code', code,
                'name', name,
                'status', status
            )
            FROM workers
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "tickets": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'protocol', protocol
            )
            FROM tickets
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "units": """
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'name', name,
                'code', code,
                'uuid', uuid
            )
            FROM units
            ORDER BY id ASC
        """,
        "stock_depots": f"""
            SELECT JSON_OBJECT(
                'id', d.id,
                'provider_id', d.provider_id,
                'requester_id', d.requester_id,
                'position_id', d.position_id,
                'over_id', d.over_id,
                'code', d.code,
                'name', d.name,
                'owner_type', d.owner_type,
                'zip_code', d.zip_code,
                'street', d.street,
                'number', d.number,
                'complement', d.complement,
                'district', d.district,
                'city_id', d.city_id,
                'city', COALESCE(NULLIF(TRIM(d.city), ''), NULLIF(TRIM(c.city), '')),
                'state', COALESCE(NULLIF(TRIM(d.state), ''), NULLIF(TRIM(c.state), '')),
                'reference', d.reference,
                'gps_lat', d.gps_lat,
                'gps_lng', d.gps_lng,
                'ibge_code', COALESCE(NULLIF(TRIM(d.ibge_code), ''), NULLIF(CAST(c.ibge_number AS CHAR), '')),
                'status', d.status,
                'uuid', d.uuid,
                'created_at', DATE_FORMAT(COALESCE(d.created_at, d.created_date), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(d.updated_at, d.modified_date, d.created_at, d.created_date), '%Y-%m-%d %H:%i:%s')
            )
            FROM stock_depots d
            LEFT JOIN occur_cities c ON c.id = d.city_id
            WHERE d.provider_id = {pid}
            ORDER BY d.id ASC
        """,
        "materials": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'name', name,
                'short_name', short_name,
                'legacy_name', legacy_name,
                'code', code,
                'code_own', code_own,
                'unit_id', unit_id,
                'has_serial_number', has_serial_number,
                'has_batch_number', has_batch_number,
                'is_blocked', is_blocked,
                'alloha_stock', alloha_stock,
                'uuid', uuid,
                'created_at', DATE_FORMAT(COALESCE(created_at, created), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at, created), '%Y-%m-%d %H:%i:%s')
            )
            FROM materials
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "materials_codes": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'material_id', material_id,
                'requester_id', requester_id,
                'code', code,
                'is_favorite', is_favorite,
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM materials_codes
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "stock_operations_types": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'code', code,
                'name', name,
                'nature', nature,
                'nature_key', nature_key,
                'requires_serial_validation', requires_serial_validation,
                'requires_document', requires_document,
                'is_system', is_system,
                'is_active', is_active,
                'description', description
            )
            FROM stock_operations_types
            WHERE provider_id = {pid} OR provider_id IS NULL
            ORDER BY id ASC
        """,
        "stock_operations": f"""
            SELECT JSON_OBJECT(
                'id', so.id,
                'protocol', so.protocol,
                'provider_id', so.provider_id,
                'type_id', so.type_id,
                'nature_key', so.nature_key,
                'status_key', so.status_key,
                'source_depot_id', so.source_depot_id,
                'target_depot_id', so.target_depot_id,
                'requester_id', so.requester_id,
                'items_quantity', so.items_quantity,
                'doc_type', so.doc_type,
                'nf_number', so.nf_number,
                'nf_date', DATE_FORMAT(so.nf_date, '%Y-%m-%d'),
                'ptr_number', so.ptr_number,
                'int_number', so.int_number,
                'protocol_atrix', so.protocol_atrix,
                'receipt_date', DATE_FORMAT(so.receipt_date, '%Y-%m-%d'),
                'driver_id', so.driver_id,
                'driver_description', so.driver_description,
                'receiver_id', so.receiver_id,
                'receiver_description', so.receiver_description,
                'note', so.note,
                'created_user', so.created_user,
                'created_by_name', COALESCE(
                    NULLIF(TRIM(p.profile_name), ''),
                    NULLIF(TRIM(p.name), ''),
                    NULLIF(TRIM(u.name), '')
                ),
                'uuid', so.uuid,
                'created_at', DATE_FORMAT(COALESCE(so.created_at, so.created_date), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(so.updated_at, so.modified_date, so.created_at, so.created_date), '%Y-%m-%d %H:%i:%s')
            )
            FROM stock_operations so
            LEFT JOIN users u ON u.id = so.created_user
            LEFT JOIN persons p ON p.id = u.person_id
            WHERE so.provider_id = {pid}
            ORDER BY so.id ASC
        """,
        "stock": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'stock_operation_id', stock_operation_id,
                'provider_id', provider_id,
                'material_id', material_id,
                'operation_id', operation_id,
                'owner_id', owner_id,
                'department_id', department_id,
                'depot_id', depot_id,
                'base_id', base_id,
                'worker_id', worker_id,
                'region_id', region_id,
                'quantity', quantity,
                'quantity_serial', quantity_serial,
                'serial_number', serial_number,
                'transaction_date', DATE_FORMAT(transaction_date, '%Y-%m-%d'),
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'uuid', uuid
            )
            FROM stock
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "stock_serial": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'stock_operation_id', stock_operation_id,
                'stock_id', stock_id,
                'depot_id', depot_id,
                'material_id', material_id,
                'status', status,
                'status_key', status_key,
                'serial_number', serial_number,
                'out_occur_id', out_occur_id,
                'out_rfo_id', out_rfo_id,
                'out_ticket_id', out_ticket_id,
                'out_created_date', DATE_FORMAT(out_created_date, '%Y-%m-%d %H:%i:%s'),
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'uuid', uuid
            )
            FROM stock_serial
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "occur_ticket_rfo_materials": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'ticket_id', ticket_id,
                'provider_id', provider_id,
                'material_id', material_id,
                'depot_id', depot_id,
                'worker_id', worker_id,
                'quantity', quantity,
                'serial_number', serial_number,
                'stock_item_status', stock_item_status,
                'stock_operation_id', stock_operation_id,
                'stock_id', stock_id,
                'docnum', docnum,
                'discharged_at', DATE_FORMAT(discharged_at, '%Y-%m-%d %H:%i:%s'),
                'created_at', DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at), '%Y-%m-%d %H:%i:%s')
            )
            FROM occur_ticket_rfo_materials
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "stock_check_rfo_data_followup": f"""
            SELECT JSON_OBJECT(
                'id', f.id,
                'rfo_data_id', f.rfo_data_id,
                'followup_description', f.followup_description,
                'followup_user', f.followup_user,
                'author_name', COALESCE(
                    NULLIF(TRIM(p.profile_name), ''),
                    NULLIF(TRIM(p.name), ''),
                    NULLIF(TRIM(u.name), '')
                ),
                'followup_date', DATE_FORMAT(f.followup_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM stock_check_rfo_data_followup f
            INNER JOIN occur_ticket_rfo_materials r
                ON r.id = f.rfo_data_id AND r.provider_id = {pid}
            LEFT JOIN users u ON u.id = f.followup_user
            LEFT JOIN persons p ON p.id = u.person_id
            ORDER BY f.id ASC
        """,
    }

    extracted: dict[str, list[dict[str, Any]]] = {}
    for key, sql in queries.items():
        extracted[key] = mysql_query_json_rows(cfg, sql)
    return extracted


# =============================================================================
# 2. Loader assíncrono executado dentro do container API (asyncpg nativo)
# =============================================================================
POSTGRES_LOADER_CODE = r'''
import asyncio
import json
import os
import re
import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import asyncpg

TZ_SP = ZoneInfo("America/Sao_Paulo")


def norm_str(val, max_len=None):
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    if max_len is not None and len(s) > max_len:
        s = s[:max_len].strip()
    return s or None


def norm_upper(val, max_len=None):
    if val is None:
        return None
    s = re.sub(r"\s+", " ", str(val).strip()).upper()
    if not s:
        return None
    if max_len is not None and len(s) > max_len:
        s = s[:max_len].strip()
    return s or None


def parse_date(val):
    if not val:
        return None
    s = str(val).strip()
    if not s or s.startswith("0000-00-00"):
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def parse_dt(val):
    if not val:
        return None
    s = str(val).strip()
    if not s or s.startswith("0000-00-00"):
        return None
    try:
        dt = datetime.fromisoformat(s.replace(" ", "T"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_SP)
    return dt.astimezone(UTC)


def is_empty_val(val):
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip() == ""
    return False


def parse_json_list(val):
    if val is None:
        return []
    if isinstance(val, list):
        return list(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        try:
            parsed = json.loads(s)
            return list(parsed) if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


class StatCounter:
    def __init__(self, label, source_count):
        self.label = label
        self.source = source_count
        self.inserted = 0
        self.updated = 0
        self.preserved = 0

    def as_dict(self):
        return {
            "entity": self.label,
            "source": self.source,
            "inserted": self.inserted,
            "updated": self.updated,
            "preserved": self.preserved,
        }


async def verify_schema(conn, env_name):
    required_tables = {
        "workspaces",
        "pessoas_persons",
        "suprimentos_units",
        "suprimentos_operation_types",
        "suprimentos_depots",
        "suprimentos_materials",
        "suprimentos_balances",
        "suprimentos_operations",
        "suprimentos_operation_items",
        "suprimentos_serials",
        "suprimentos_rfo_checks",
        "suprimentos_rfo_check_followups",
    }
    rows = await conn.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    )
    existing_tables = {r["table_name"] for r in rows}
    missing_tables = sorted(required_tables - existing_tables)
    if missing_tables:
        raise RuntimeError(
            f"Migration 0113_add_wave2_suprimentos_legacy_and_rfo_followups não aplicada no ambiente '{env_name}'. "
            f"Tabelas ausentes: {', '.join(missing_tables)}"
        )

    required_cols_by_table = {
        "suprimentos_depots": ("legacy_id", "legacy_uuid", "reference", "gps_lat", "gps_lng", "ibge_code"),
        "suprimentos_materials": ("legacy_id", "legacy_uuid"),
        "suprimentos_operations": (
            "legacy_id",
            "legacy_uuid",
            "nf_number",
            "nf_date",
            "ptr_number",
            "int_number",
            "protocol_atrix",
            "receipt_date",
            "driver_person_id",
            "driver_description",
            "receiver_person_id",
            "receiver_description",
        ),
        "suprimentos_operation_items": ("legacy_id",),
        "suprimentos_serials": ("legacy_id", "legacy_uuid"),
        "suprimentos_rfo_checks": ("legacy_id", "docnum", "discharged_at", "legacy_ticket_id"),
        "suprimentos_rfo_check_followups": ("legacy_id", "rfo_check_id", "description", "author_name", "followup_date"),
    }
    for tbl, req_cols in required_cols_by_table.items():
        cols = await conn.fetch(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = $1",
            tbl,
        )
        col_set = {c["column_name"] for c in cols}
        missing_cols = [c for c in req_cols if c not in col_set]
        if missing_cols:
            raise RuntimeError(
                f"Migration 0113_add_wave2_suprimentos_legacy_and_rfo_followups incompleta em '{env_name}': "
                f"colunas ausentes em {tbl}: {', '.join(missing_cols)}"
            )


async def run_load():
    database_url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(database_url)
    warnings = []
    stats = []
    now_utc = datetime.now(UTC)

    try:
        await verify_schema(conn, ARGS["env"])

        ws_row = await conn.fetchrow(
            "SELECT id, slug, name FROM workspaces WHERE slug = $1",
            ARGS["workspace_slug"],
        )
        if ws_row is None:
            raise RuntimeError(
                f"Workspace com slug '{ARGS['workspace_slug']}' não encontrado no ambiente '{ARGS['env']}'."
            )
        ws_id = ws_row["id"]

        tx = conn.transaction()
        await tx.start()
        try:
            # -----------------------------------------------------------------
            # Mapas auxiliares globais (pessoas, solicitantes, técnicos, tickets, unidades)
            # -----------------------------------------------------------------
            person_rows = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT id, legacy_id, name, profile_name FROM pessoas_persons WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            person_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in person_rows
                if r.get("legacy_id") is not None
            }

            def person_display_name(p_row):
                if not p_row:
                    return None
                return norm_str(p_row.get("profile_name")) or norm_str(p_row.get("name"))

            requester_to_src_person = {}
            for r in PAYLOAD["occur_requesters"]:
                if r.get("person_id") is not None:
                    requester_to_src_person[int(r["id"])] = int(r["person_id"])

            def resolve_requester_person(req_id):
                if req_id is None:
                    return None
                req_int = int(req_id)
                src_pid = requester_to_src_person.get(req_int)
                if src_pid is not None and src_pid in person_by_legacy_id:
                    return person_by_legacy_id[src_pid]
                # Fallback: no legado alguns registros gravaram persons.id diretamente em requester_id (ex.: id=7)
                if req_int in person_by_legacy_id:
                    return person_by_legacy_id[req_int]
                return None

            worker_to_src_person = {}
            for w in PAYLOAD["workers"]:
                if w.get("person_id") is not None:
                    worker_to_src_person[int(w["id"])] = int(w["person_id"])

            ticket_protocol_by_id = {
                int(t["id"]): norm_str(t.get("protocol"), 40)
                for t in PAYLOAD["tickets"]
                if norm_str(t.get("protocol"))
            }

            unit_name_by_legacy_id = {
                int(u["id"]): norm_upper(u.get("name"), 20)
                for u in PAYLOAD["units"]
                if norm_upper(u.get("name"))
            }

            existing_units = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT id, symbol, name FROM suprimentos_units WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            unit_by_symbol = {
                norm_upper(u["symbol"]): u["id"]
                for u in existing_units
                if norm_upper(u.get("symbol"))
            }
            UNIT_ALIASES = {
                "UND": ["UN", "UND"],
                "UN": ["UN", "UND"],
                "M": ["M"],
                "KM": ["KM"],
                "LT": ["LT", "L"],
                "L": ["L", "LT"],
                "CX": ["CX"],
                "RL": ["RL"],
                "KG": ["KG"],
                "KIT": ["KIT"],
                "PCT": ["PCT"],
                "SV": ["SV"],
            }

            def resolve_unit_id(label):
                lbl = norm_upper(label)
                if not lbl:
                    return None
                for sym in UNIT_ALIASES.get(lbl, [lbl]):
                    if sym in unit_by_symbol:
                        return unit_by_symbol[sym]
                return None

            # -----------------------------------------------------------------
            # 1. stock_depots -> suprimentos_depots (2 passadas)
            # -----------------------------------------------------------------
            st_depots = StatCounter("suprimentos_depots", len(PAYLOAD["stock_depots"]))
            existing_depots = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_depots WHERE workspace_id = $1 ORDER BY created_at ASC, id ASC",
                    ws_id,
                )
            ]
            dep_by_legacy_id = {}
            dep_by_code = {}
            dep_by_name = {}

            def index_depot(rec):
                if rec.get("legacy_id") is not None:
                    dep_by_legacy_id[int(rec["legacy_id"])] = rec
                c = norm_upper(rec.get("code"))
                if c:
                    dep_by_code.setdefault(c, rec)
                n = norm_upper(rec.get("name"))
                if n:
                    dep_by_name.setdefault(n, rec)

            for r in existing_depots:
                index_depot(r)

            depot_map = {}  # legacy depot id -> pg uuid
            depot_row_by_legacy_id = {}
            depot_pass1_state = {}  # legacy id -> 'inserted' | 'updated' | 'preserved'

            for src in PAYLOAD["stock_depots"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                src_code_raw = norm_upper(src.get("code"), 40)
                src_name_raw = norm_upper(src.get("name"), 160)
                code_val = norm_str(src.get("code"), 40) or f"DEP-LEG-{src_id}"
                name_val = norm_str(src.get("name"), 160) or f"DEPOSITO-{src_id}"
                pos_level = int(src["position_id"]) if src.get("position_id") in (1, 2, 3) else 3
                owner_type = norm_str(src.get("owner_type"), 24)
                if owner_type not in ("warehouse", "worker", "pop"):
                    owner_type = "warehouse"

                req_person = resolve_requester_person(src.get("requester_id"))
                req_person_id = req_person["id"] if req_person else None

                cand_vals = {
                    "requester_person_id": req_person_id,
                    "reference": norm_str(src.get("reference"), 160),
                    "gps_lat": norm_str(src.get("gps_lat"), 32),
                    "gps_lng": norm_str(src.get("gps_lng"), 32),
                    "ibge_code": norm_str(src.get("ibge_code"), 20),
                    "zip_code": norm_str(src.get("zip_code"), 20),
                    "street": norm_str(src.get("street"), 200),
                    "number": norm_str(src.get("number"), 40),
                    "complement": norm_str(src.get("complement"), 120),
                    "neighborhood": norm_str(src.get("district"), 120),
                    "city": norm_str(src.get("city"), 120),
                    "state": norm_upper(src.get("state"), 10),
                }

                match = dep_by_legacy_id.get(src_id)
                if match is None and src_code_raw:
                    cand = dep_by_code.get(src_code_raw)
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand
                if match is None and src_name_raw:
                    cand = dep_by_name.get(src_name_raw)
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    for col, val in cand_vals.items():
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_depots SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        index_depot(match)
                        st_depots.updated += 1
                        depot_pass1_state[src_id] = "updated"
                    else:
                        st_depots.preserved += 1
                        depot_pass1_state[src_id] = "preserved"

                    depot_map[src_id] = match["id"]
                    depot_row_by_legacy_id[src_id] = match
                else:
                    new_id = uuid.uuid4()
                    created_dt = parse_dt(src.get("created_at")) or now_utc
                    updated_dt = parse_dt(src.get("updated_at")) or created_dt
                    is_active = bool(src.get("status") if src.get("status") is not None else 1)
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "code": code_val,
                        "name": name_val,
                        "position_level": pos_level,
                        "parent_id": None,
                        "department_id": None,
                        "responsible_person_id": None,
                        "owner_type": owner_type,
                        "segments": json.dumps([]),
                        "is_active": is_active,
                        "notes": None,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                        **cand_vals,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO suprimentos_depots ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    index_depot(new_row)
                    depot_map[src_id] = new_id
                    depot_row_by_legacy_id[src_id] = new_row
                    st_depots.inserted += 1
                    depot_pass1_state[src_id] = "inserted"

            # 2ª passada de depósitos: resolver over_id -> parent_id
            for src in PAYLOAD["stock_depots"]:
                src_id = int(src["id"])
                over_id = src.get("over_id")
                if over_id is None or int(over_id) <= 0:
                    continue
                parent_uuid = depot_map.get(int(over_id))
                if parent_uuid is None:
                    warnings.append(
                        f"suprimentos_depots: over_id={over_id} de legacy_id={src_id} não mapeado."
                    )
                    continue
                dep_row = depot_row_by_legacy_id[src_id]
                if dep_row.get("parent_id") is None and parent_uuid != dep_row["id"]:
                    await conn.execute(
                        "UPDATE suprimentos_depots SET parent_id = $1, updated_at = $2 WHERE id = $3",
                        parent_uuid,
                        now_utc,
                        dep_row["id"],
                    )
                    dep_row["parent_id"] = parent_uuid
                    if depot_pass1_state[src_id] == "preserved":
                        st_depots.preserved -= 1
                        st_depots.updated += 1
                        depot_pass1_state[src_id] = "updated"

            stats.append(st_depots.as_dict())

            # -----------------------------------------------------------------
            # 2. materials + materials_codes -> suprimentos_materials
            # -----------------------------------------------------------------
            mc_by_material_id = {}
            for mc in PAYLOAD["materials_codes"]:
                mc_by_material_id.setdefault(int(mc["material_id"]), []).append(mc)

            st_mats = StatCounter("suprimentos_materials", len(PAYLOAD["materials"]))
            st_mc = StatCounter("materials_codes (merge)", len(PAYLOAD["materials_codes"]))

            existing_mats = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_materials WHERE workspace_id = $1 ORDER BY created_at ASC, id ASC",
                    ws_id,
                )
            ]
            mat_by_legacy_id = {}
            mat_by_code_own = {}
            mat_by_code = {}
            mat_by_name = {}

            def index_material(rec):
                if rec.get("legacy_id") is not None:
                    mat_by_legacy_id[int(rec["legacy_id"])] = rec
                co = norm_upper(rec.get("code_own"))
                if co:
                    mat_by_code_own.setdefault(co, rec)
                c = norm_upper(rec.get("code"))
                if c:
                    mat_by_code.setdefault(c, rec)
                n = norm_upper(rec.get("name"))
                if n:
                    mat_by_name.setdefault(n, rec)

            for r in existing_mats:
                index_material(r)

            material_map = {}  # legacy material id -> pg uuid

            for src in PAYLOAD["materials"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                src_code_own = norm_upper(src.get("code_own"), 60)
                src_code = norm_upper(src.get("code"), 60)
                src_name_upper = norm_upper(src.get("name"), 220)

                code_val = norm_str(src.get("code"), 60) or norm_str(src.get("code_own"), 60) or f"MAT-LEG-{src_id}"
                code_own_val = norm_str(src.get("code_own"), 60)
                name_val = norm_str(src.get("name"), 220) or f"MATERIAL-{src_id}"
                short_name_val = norm_str(src.get("short_name"), 120)
                legacy_name_val = norm_str(src.get("legacy_name"), 220)
                unit_label = (
                    unit_name_by_legacy_id.get(int(src["unit_id"]))
                    if src.get("unit_id") is not None
                    else None
                )
                unit_id = resolve_unit_id(unit_label)

                match = mat_by_legacy_id.get(src_id)
                if match is None and src_code_own:
                    cand = mat_by_code_own.get(src_code_own)
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand
                if match is None and src_code:
                    cand = mat_by_code.get(src_code)
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand
                if match is None and src_name_upper:
                    cand = mat_by_name.get(src_name_upper)
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                # Preparar códigos de solicitantes para merge idempotente
                incoming_codes = mc_by_material_id.get(src_id, [])

                if match is not None:
                    existing_rc = parse_json_list(match.get("requester_codes"))
                    rc_keys = {
                        (
                            str(item.get("requester_person_id") or "").strip(),
                            norm_upper(item.get("code")) or "",
                        )
                        for item in existing_rc
                        if isinstance(item, dict)
                    }
                    merged_rc = list(existing_rc)
                    rc_changed = False

                    for mc in incoming_codes:
                        mc_code = norm_str(mc.get("code"), 80)
                        if not mc_code:
                            st_mc.preserved += 1
                            continue
                        req_person = resolve_requester_person(mc.get("requester_id"))
                        req_pid_str = str(req_person["id"]) if req_person else None
                        req_name = (
                            person_display_name(req_person)
                            if req_person
                            else f"SOLICITANTE-{mc.get('requester_id')}"
                        )
                        key = (str(req_pid_str or "").strip(), norm_upper(mc_code) or "")
                        if key in rc_keys:
                            st_mc.preserved += 1
                        else:
                            rc_keys.add(key)
                            merged_rc.append(
                                {
                                    "requester_person_id": req_pid_str,
                                    "requester_name": req_name,
                                    "code": mc_code,
                                }
                            )
                            rc_changed = True
                            st_mc.inserted += 1

                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    if is_empty_val(match.get("legacy_name")) and legacy_name_val:
                        updates["legacy_name"] = legacy_name_val
                    if rc_changed:
                        updates["requester_codes"] = json.dumps(merged_rc, ensure_ascii=False)

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_materials SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        index_material(match)
                        st_mats.updated += 1
                    else:
                        st_mats.preserved += 1

                    material_map[src_id] = match["id"]
                else:
                    rc_keys = set()
                    new_rc = []
                    for mc in incoming_codes:
                        mc_code = norm_str(mc.get("code"), 80)
                        if not mc_code:
                            st_mc.preserved += 1
                            continue
                        req_person = resolve_requester_person(mc.get("requester_id"))
                        req_pid_str = str(req_person["id"]) if req_person else None
                        req_name = (
                            person_display_name(req_person)
                            if req_person
                            else f"SOLICITANTE-{mc.get('requester_id')}"
                        )
                        key = (str(req_pid_str or "").strip(), norm_upper(mc_code) or "")
                        if key in rc_keys:
                            st_mc.preserved += 1
                        else:
                            rc_keys.add(key)
                            new_rc.append(
                                {
                                    "requester_person_id": req_pid_str,
                                    "requester_name": req_name,
                                    "code": mc_code,
                                }
                            )
                            st_mc.inserted += 1

                    new_id = uuid.uuid4()
                    created_dt = parse_dt(src.get("created_at")) or now_utc
                    updated_dt = parse_dt(src.get("updated_at")) or created_dt
                    rc_json = json.dumps(new_rc, ensure_ascii=False)
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "code": code_val,
                        "code_own": code_own_val,
                        "name": name_val,
                        "short_name": short_name_val,
                        "legacy_name": legacy_name_val,
                        "unit_id": unit_id,
                        "department_id": None,
                        "has_serial_number": bool(src.get("has_serial_number") or 0),
                        "has_batch_number": bool(src.get("has_batch_number") or 0),
                        "app_control_enabled": True,
                        "is_blocked": bool(src.get("is_blocked") or 0),
                        "min_stock": 0.0,
                        "unit_cost": 0.0,
                        "requester_codes": rc_json,
                        "notes": None,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO suprimentos_materials ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    index_material(new_row)
                    material_map[src_id] = new_id
                    st_mats.inserted += 1

            # Registrar eventual materials_codes órfãos (material_id não presente em materials p2)
            for mc_mat_id, mc_list in mc_by_material_id.items():
                if mc_mat_id not in material_map:
                    for mc in mc_list:
                        warnings.append(
                            f"materials_codes: skip id={mc.get('id')} (material_id={mc_mat_id} não existe em materials p2)."
                        )
                        st_mc.preserved += 1

            stats.append(st_mats.as_dict())
            stats.append(st_mc.as_dict())

            # -----------------------------------------------------------------
            # 3. stock_operations + stock -> suprimentos_operations + suprimentos_operation_items
            # -----------------------------------------------------------------
            existing_op_types = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT id, code, name, nature FROM suprimentos_operation_types WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            op_type_by_code = {int(r["code"]): r for r in existing_op_types}

            LEGACY_TYPE_TO_SF = {
                1: (1, "ENTRY"),       # Entrada por Reposição
                5: (2, "ENTRY"),       # Entrada Reversa
                2: (3, "EXIT"),        # Saída Operacional
                82: (4, "EXIT"),       # Aplicado em Chamado
                3: (5, "TRANSFER"),    # Transferência entre Depósitos
                4: (6, "ADJUSTMENT"),  # Entrada por Inventário
            }

            stock_by_op_id = {}
            for s in PAYLOAD["stock"]:
                stock_by_op_id.setdefault(int(s["stock_operation_id"]), []).append(s)

            st_ops = StatCounter("suprimentos_operations", len(PAYLOAD["stock_operations"]))
            existing_ops = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_operations WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            op_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_ops
                if r.get("legacy_id") is not None
            }
            op_by_protocol = {
                norm_upper(r["protocol"]): r
                for r in existing_ops
                if norm_upper(r.get("protocol"))
            }
            op_map = {}  # legacy stock_operation_id -> pg uuid
            op_row_by_uuid = {r["id"]: r for r in existing_ops}
            op_inserted_uuids = set()
            op_updated_uuids = set()
            op_preserved_uuids = set()

            for src in PAYLOAD["stock_operations"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                legacy_type_id = int(src["type_id"]) if src.get("type_id") is not None else 1
                sf_code, mapped_nature = LEGACY_TYPE_TO_SF.get(legacy_type_id, (1, "ENTRY"))
                sf_op_type = op_type_by_code.get(sf_code)
                op_type_id = sf_op_type["id"] if sf_op_type else None

                nature_raw = norm_upper(src.get("nature_key"), 24)
                nature = (
                    nature_raw
                    if nature_raw in ("ENTRY", "EXIT", "TRANSFER", "ADJUSTMENT")
                    else mapped_nature
                )

                op_items_src = stock_by_op_id.get(src_id, [])
                inferred_depot_id = None
                for item in op_items_src:
                    if item.get("depot_id") is not None:
                        cand_dep = depot_map.get(int(item["depot_id"]))
                        if cand_dep is not None:
                            inferred_depot_id = cand_dep
                            break

                source_depot_id = (
                    depot_map.get(int(src["source_depot_id"]))
                    if src.get("source_depot_id") is not None
                    else None
                )
                target_depot_id = (
                    depot_map.get(int(src["target_depot_id"]))
                    if src.get("target_depot_id") is not None
                    else None
                )
                if nature == "ENTRY" and target_depot_id is None:
                    target_depot_id = inferred_depot_id
                if nature == "EXIT" and source_depot_id is None:
                    source_depot_id = inferred_depot_id

                req_person = resolve_requester_person(src.get("requester_id"))
                person_id = req_person["id"] if req_person else None

                driver_person_id = (
                    person_by_legacy_id[int(src["driver_id"])]["id"]
                    if src.get("driver_id") is not None and int(src["driver_id"]) in person_by_legacy_id
                    else None
                )
                receiver_person_id = (
                    person_by_legacy_id[int(src["receiver_id"])]["id"]
                    if src.get("receiver_id") is not None and int(src["receiver_id"]) in person_by_legacy_id
                    else None
                )

                nf_number = norm_str(src.get("nf_number"), 40)
                nf_date = parse_date(src.get("nf_date"))
                ptr_number = norm_str(src.get("ptr_number"), 40)
                int_number = norm_str(src.get("int_number"), 50)
                protocol_atrix = norm_str(src.get("protocol_atrix"), 40)
                receipt_date = parse_date(src.get("receipt_date"))
                driver_description = norm_str(src.get("driver_description"), 120)
                receiver_description = norm_str(src.get("receiver_description"), 120)
                document_number = norm_str(
                    nf_number or ptr_number or int_number or protocol_atrix, 80
                )

                protocol = norm_str(src.get("protocol"), 40) or f"OP-LEG-{src_id}"
                status_raw = norm_upper(src.get("status_key"), 24)
                status = (
                    status_raw
                    if status_raw in ("COMPLETED", "PENDING_SERIALS", "CANCELLED")
                    else "COMPLETED"
                )
                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt

                op_date = None
                for item in op_items_src:
                    op_date = parse_date(item.get("transaction_date"))
                    if op_date is not None:
                        break
                if op_date is None:
                    op_date = receipt_date or created_dt.date()

                notes_val = norm_str(src.get("note"))
                created_by_name = norm_str(src.get("created_by_name"), 160)

                match = op_by_legacy_id.get(src_id)
                if match is None:
                    cand = op_by_protocol.get(norm_upper(protocol))
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid

                    enrich_fields = {
                        "operation_type_id": op_type_id,
                        "source_depot_id": source_depot_id,
                        "target_depot_id": target_depot_id,
                        "person_id": person_id,
                        "document_number": document_number,
                        "nf_number": nf_number,
                        "nf_date": nf_date,
                        "ptr_number": ptr_number,
                        "int_number": int_number,
                        "protocol_atrix": protocol_atrix,
                        "receipt_date": receipt_date,
                        "driver_person_id": driver_person_id,
                        "driver_description": driver_description,
                        "receiver_person_id": receiver_person_id,
                        "receiver_description": receiver_description,
                        "created_by_name": created_by_name,
                        "notes": notes_val,
                    }
                    for col, val in enrich_fields.items():
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_operations SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_ops.updated += 1
                        op_updated_uuids.add(match["id"])
                    else:
                        st_ops.preserved += 1
                        op_preserved_uuids.add(match["id"])

                    op_map[src_id] = match["id"]
                    op_row_by_uuid[match["id"]] = match
                else:
                    new_id = uuid.uuid4()
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "protocol": protocol,
                        "nature": nature,
                        "operation_type_id": op_type_id,
                        "source_depot_id": source_depot_id,
                        "target_depot_id": target_depot_id,
                        "person_id": person_id,
                        "department_id": None,
                        "document_number": document_number,
                        "nf_number": nf_number,
                        "nf_date": nf_date,
                        "ptr_number": ptr_number,
                        "int_number": int_number,
                        "protocol_atrix": protocol_atrix,
                        "receipt_date": receipt_date,
                        "driver_person_id": driver_person_id,
                        "driver_description": driver_description,
                        "receiver_person_id": receiver_person_id,
                        "receiver_description": receiver_description,
                        "operation_date": op_date,
                        "status": status,
                        "total_items": 0,
                        "total_quantity": 0.0,
                        "total_cost": 0.0,
                        "notes": notes_val,
                        "created_by_name": created_by_name,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO suprimentos_operations ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    op_map[src_id] = new_id
                    op_row_by_uuid[new_id] = new_row
                    op_inserted_uuids.add(new_id)
                    st_ops.inserted += 1

            # 3b. stock -> suprimentos_operation_items
            st_items = StatCounter("suprimentos_operation_items", len(PAYLOAD["stock"]))
            existing_items = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_operation_items WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            item_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_items
                if r.get("legacy_id") is not None
            }

            for src in PAYLOAD["stock"]:
                src_id = int(src["id"])
                op_uuid = op_map.get(int(src["stock_operation_id"]))
                mat_uuid = material_map.get(int(src["material_id"]))
                if op_uuid is None or mat_uuid is None:
                    warnings.append(
                        f"suprimentos_operation_items: skip legacy_id={src_id} "
                        f"(op={src.get('stock_operation_id')}->{op_uuid}, mat={src.get('material_id')}->{mat_uuid})."
                    )
                    st_items.preserved += 1
                    continue

                qty_val = float(src.get("quantity") or 0.0)
                serial_num = norm_str(src.get("serial_number"), 120)
                serial_list = [serial_num] if serial_num else []
                created_dt = parse_dt(src.get("created_date")) or now_utc

                match = item_by_legacy_id.get(src_id)
                if match is not None:
                    existing_serials = parse_json_list(match.get("serial_numbers"))
                    updates = {}
                    if serial_list and not existing_serials:
                        updates["serial_numbers"] = json.dumps(serial_list, ensure_ascii=False)
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_operation_items SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_items.updated += 1
                    else:
                        st_items.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO suprimentos_operation_items (
                            id, workspace_id, operation_id, material_id,
                            quantity, unit_cost, batch_number, serial_numbers,
                            notes, legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        op_uuid,
                        mat_uuid,
                        qty_val,
                        0.0,
                        None,
                        json.dumps(serial_list, ensure_ascii=False),
                        None,
                        src_id,
                        created_dt,
                        created_dt,
                    )
                    st_items.inserted += 1

            # Sincronizar total_items e total_quantity nas operações somente quando divergir
            op_totals_rows = await conn.fetch(
                """
                SELECT operation_id,
                       COUNT(*)::int AS cnt,
                       COALESCE(SUM(quantity), 0.0)::float AS qty
                FROM suprimentos_operation_items
                WHERE workspace_id = $1
                GROUP BY operation_id
                """,
                ws_id,
            )
            op_totals = {r["operation_id"]: (int(r["cnt"]), float(r["qty"])) for r in op_totals_rows}

            for op_uuid, op_row in op_row_by_uuid.items():
                calc_cnt, calc_qty = op_totals.get(op_uuid, (0, 0.0))
                calc_qty_round = round(calc_qty, 4)
                cur_cnt = int(op_row.get("total_items") or 0)
                cur_qty = float(op_row.get("total_quantity") or 0.0)
                if cur_cnt != calc_cnt or abs(cur_qty - calc_qty_round) > 1e-6:
                    if op_uuid in op_inserted_uuids:
                        await conn.execute(
                            "UPDATE suprimentos_operations SET total_items = $1, total_quantity = $2 WHERE id = $3",
                            calc_cnt,
                            calc_qty_round,
                            op_uuid,
                        )
                    else:
                        await conn.execute(
                            "UPDATE suprimentos_operations SET total_items = $1, total_quantity = $2, updated_at = $3 WHERE id = $4",
                            calc_cnt,
                            calc_qty_round,
                            now_utc,
                            op_uuid,
                        )
                        if op_uuid in op_preserved_uuids:
                            op_preserved_uuids.remove(op_uuid)
                            op_updated_uuids.add(op_uuid)
                            st_ops.preserved -= 1
                            st_ops.updated += 1
                    op_row["total_items"] = calc_cnt
                    op_row["total_quantity"] = calc_qty_round

            stats.append(st_ops.as_dict())
            stats.append(st_items.as_dict())

            # -----------------------------------------------------------------
            # 4. suprimentos_balances (Recálculo determinístico e idempotente)
            # -----------------------------------------------------------------
            agg_rows = await conn.fetch(
                """
                SELECT
                    i.material_id,
                    i.quantity::float AS quantity,
                    op.nature,
                    op.source_depot_id,
                    op.target_depot_id,
                    ot.code AS op_type_code
                FROM suprimentos_operation_items i
                INNER JOIN suprimentos_operations op ON op.id = i.operation_id
                LEFT JOIN suprimentos_operation_types ot ON ot.id = op.operation_type_id
                WHERE i.workspace_id = $1
                  AND op.workspace_id = $1
                  AND op.status != 'CANCELLED'
                """,
                ws_id,
            )

            expected_balances = {}  # (material_id, depot_id) -> [entries, exits, applied_ram]

            def add_bal(mat_id, dep_id, entries=0.0, exits=0.0, applied_ram=0.0):
                if mat_id is None or dep_id is None:
                    return
                key = (mat_id, dep_id)
                acc = expected_balances.setdefault(key, [0.0, 0.0, 0.0])
                acc[0] += entries
                acc[1] += exits
                acc[2] += applied_ram

            for r in agg_rows:
                mat_id = r["material_id"]
                qty = float(r["quantity"] or 0.0)
                nature = (r["nature"] or "").upper()
                src_dep = r["source_depot_id"]
                tgt_dep = r["target_depot_id"]
                op_code = int(r["op_type_code"]) if r["op_type_code"] is not None else None

                if nature == "ENTRY":
                    add_bal(mat_id, tgt_dep, entries=qty)
                elif nature == "EXIT":
                    ram_add = qty if op_code == 4 else 0.0
                    add_bal(mat_id, src_dep, exits=qty, applied_ram=ram_add)
                elif nature == "TRANSFER":
                    add_bal(mat_id, src_dep, exits=qty)
                    add_bal(mat_id, tgt_dep, entries=qty)
                elif nature == "ADJUSTMENT":
                    if tgt_dep is not None:
                        add_bal(mat_id, tgt_dep, entries=qty)
                    elif src_dep is not None:
                        add_bal(mat_id, src_dep, exits=qty)

            existing_balances = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_balances WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            bal_by_key = {
                (r["material_id"], r["depot_id"]): r
                for r in existing_balances
            }

            all_balance_keys = set(expected_balances.keys()) | set(bal_by_key.keys())
            st_bal = StatCounter("suprimentos_balances", len(expected_balances))

            total_entries = 0.0
            total_exits = 0.0
            total_balance = 0.0
            total_applied_ram = 0.0

            for key in sorted(all_balance_keys, key=lambda k: (str(k[0]), str(k[1]))):
                mat_id, dep_id = key
                raw_ent, raw_exit, raw_ram = expected_balances.get(key, (0.0, 0.0, 0.0))
                ent_q = round(raw_ent, 4)
                exit_q = round(raw_exit, 4)
                bal_q = round(ent_q - exit_q, 4)
                ram_q = round(raw_ram, 4)

                total_entries += ent_q
                total_exits += exit_q
                total_balance += bal_q
                total_applied_ram += ram_q

                existing = bal_by_key.get(key)
                if existing is not None:
                    diff = (
                        abs(float(existing["entries_qty"] or 0.0) - ent_q) > 1e-6
                        or abs(float(existing["exits_qty"] or 0.0) - exit_q) > 1e-6
                        or abs(float(existing["balance_qty"] or 0.0) - bal_q) > 1e-6
                        or abs(float(existing["applied_ram_qty"] or 0.0) - ram_q) > 1e-6
                    )
                    if diff:
                        await conn.execute(
                            """
                            UPDATE suprimentos_balances
                            SET entries_qty = $1,
                                exits_qty = $2,
                                balance_qty = $3,
                                applied_ram_qty = $4,
                                updated_at = $5
                            WHERE id = $6
                            """,
                            ent_q,
                            exit_q,
                            bal_q,
                            ram_q,
                            now_utc,
                            existing["id"],
                        )
                        st_bal.updated += 1
                    else:
                        st_bal.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO suprimentos_balances (
                            id, workspace_id, material_id, depot_id,
                            entries_qty, exits_qty, balance_qty, applied_ram_qty,
                            created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        mat_id,
                        dep_id,
                        ent_q,
                        exit_q,
                        bal_q,
                        ram_q,
                        now_utc,
                        now_utc,
                    )
                    st_bal.inserted += 1

            stats.append(st_bal.as_dict())

            # -----------------------------------------------------------------
            # 5. stock_serial -> suprimentos_serials
            # -----------------------------------------------------------------
            st_serials = StatCounter("suprimentos_serials", len(PAYLOAD["stock_serial"]))
            existing_serials = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_serials WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            ser_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_serials
                if r.get("legacy_id") is not None
            }
            ser_by_number = {
                norm_upper(r["serial_number"]): r
                for r in existing_serials
                if norm_upper(r.get("serial_number"))
            }

            SERIAL_STATUS_MAP = {
                1: "AVAILABLE",
                2: "IN_TRANSIT",
                3: "APPLIED_FIELD",
                4: "APPLIED_RAM",
                5: "DEFECTIVE",
                6: "DISCARDED",
            }
            VALID_SERIAL_STATUSES = set(SERIAL_STATUS_MAP.values())

            for src in PAYLOAD["stock_serial"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                serial_num = norm_str(src.get("serial_number"), 120) or f"SER-LEG-{src_id}"
                mat_uuid = (
                    material_map.get(int(src["material_id"]))
                    if src.get("material_id") is not None
                    else None
                )
                if mat_uuid is None:
                    warnings.append(
                        f"suprimentos_serials: skip legacy_id={src_id} (material_id={src.get('material_id')} não mapeado)."
                    )
                    st_serials.preserved += 1
                    continue

                dep_uuid = (
                    depot_map.get(int(src["depot_id"]))
                    if src.get("depot_id") is not None
                    else None
                )
                op_uuid = (
                    op_map.get(int(src["stock_operation_id"]))
                    if src.get("stock_operation_id") is not None
                    else None
                )
                status_key = norm_upper(src.get("status_key"), 32)
                if status_key in VALID_SERIAL_STATUSES:
                    ser_status = status_key
                else:
                    ser_status = SERIAL_STATUS_MAP.get(int(src.get("status") or 1), "AVAILABLE")

                work_order_ref = None
                if src.get("out_ticket_id") is not None:
                    tid = int(src["out_ticket_id"])
                    work_order_ref = ticket_protocol_by_id.get(tid) or f"CH-LEG-{tid}"

                created_dt = parse_dt(src.get("created_date")) or now_utc

                match = ser_by_legacy_id.get(src_id)
                if match is None:
                    cand = ser_by_number.get(norm_upper(serial_num))
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    for col, val in (
                        ("depot_id", dep_uuid),
                        ("last_operation_id", op_uuid),
                        ("work_order_ref", work_order_ref),
                    ):
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_serials SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_serials.updated += 1
                    else:
                        st_serials.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO suprimentos_serials (
                            id, workspace_id, material_id, depot_id,
                            serial_number, mac_address, batch_number, status,
                            last_operation_id, holder_person_id, work_order_ref, notes,
                            legacy_id, legacy_uuid, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        mat_uuid,
                        dep_uuid,
                        serial_num,
                        None,
                        None,
                        ser_status,
                        op_uuid,
                        None,
                        work_order_ref,
                        None,
                        src_id,
                        src_uuid,
                        created_dt,
                        created_dt,
                    )
                    st_serials.inserted += 1

            stats.append(st_serials.as_dict())

            # -----------------------------------------------------------------
            # 6. occur_ticket_rfo_materials -> suprimentos_rfo_checks
            # -----------------------------------------------------------------
            st_rfo = StatCounter(
                "suprimentos_rfo_checks", len(PAYLOAD["occur_ticket_rfo_materials"])
            )
            existing_rfos = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_rfo_checks WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            rfo_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_rfos
                if r.get("legacy_id") is not None
            }
            rfo_map = {}  # legacy rfo id -> pg uuid

            for src in PAYLOAD["occur_ticket_rfo_materials"]:
                src_id = int(src["id"])
                mat_uuid = (
                    material_map.get(int(src["material_id"]))
                    if src.get("material_id") is not None
                    else None
                )
                if mat_uuid is None:
                    warnings.append(
                        f"suprimentos_rfo_checks: skip legacy_id={src_id} (material_id={src.get('material_id')} não mapeado)."
                    )
                    st_rfo.preserved += 1
                    continue

                dep_uuid = (
                    depot_map.get(int(src["depot_id"]))
                    if src.get("depot_id") is not None
                    else None
                )
                tech_person_id = None
                if src.get("worker_id") is not None and int(src["worker_id"]) > 0:
                    src_pid = worker_to_src_person.get(int(src["worker_id"]))
                    if src_pid is not None and src_pid in person_by_legacy_id:
                        tech_person_id = person_by_legacy_id[src_pid]["id"]

                ticket_id_int = int(src["ticket_id"])
                work_order_ref = (
                    ticket_protocol_by_id.get(ticket_id_int) or f"CH-LEG-{ticket_id_int}"
                )
                protocol = f"RFO-LEG-{src_id:05d}"
                serial_num = norm_str(src.get("serial_number"), 120)
                qty_applied = float(src.get("quantity") or 1.0)
                stock_item_status = (
                    int(src["stock_item_status"])
                    if src.get("stock_item_status") is not None
                    else 1
                )
                discharged_dt = parse_dt(src.get("discharged_at"))
                if stock_item_status == 2 and discharged_dt is not None:
                    situation = "VERIFIED"
                elif stock_item_status == 2:
                    situation = "APPLIED"
                else:
                    situation = "PENDING"

                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt
                check_date = (
                    parse_date(src.get("discharged_at") or src.get("created_at"))
                    or created_dt.date()
                )
                docnum = norm_str(src.get("docnum"), 60)

                match = rfo_by_legacy_id.get(src_id)
                if match is not None:
                    updates = {}
                    for col, val in (
                        ("depot_id", dep_uuid),
                        ("technician_person_id", tech_person_id),
                        ("serial_number", serial_num),
                        ("docnum", docnum),
                        ("discharged_at", discharged_dt),
                        ("legacy_ticket_id", ticket_id_int),
                    ):
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_rfo_checks SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_rfo.updated += 1
                    else:
                        st_rfo.preserved += 1
                    rfo_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO suprimentos_rfo_checks (
                            id, workspace_id, protocol, work_order_ref,
                            material_id, depot_id, technician_person_id, department_id,
                            serial_number, quantity_received, quantity_applied, quantity_reconciled,
                            situation, source_type, check_date, docnum, discharged_at,
                            notes, legacy_ticket_id, legacy_id, created_at, updated_at
                        ) VALUES (
                            $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22
                        )
                        """,
                        new_id,
                        ws_id,
                        protocol,
                        work_order_ref,
                        mat_uuid,
                        dep_uuid,
                        tech_person_id,
                        None,
                        serial_num,
                        0.0,
                        qty_applied,
                        0.0,
                        situation,
                        "APP",
                        check_date,
                        docnum,
                        discharged_dt,
                        None,
                        ticket_id_int,
                        src_id,
                        created_dt,
                        updated_dt,
                    )
                    rfo_map[src_id] = new_id
                    st_rfo.inserted += 1

            stats.append(st_rfo.as_dict())

            # -----------------------------------------------------------------
            # 7. stock_check_rfo_data_followup -> suprimentos_rfo_check_followups
            # -----------------------------------------------------------------
            st_fup = StatCounter(
                "suprimentos_rfo_check_followups",
                len(PAYLOAD["stock_check_rfo_data_followup"]),
            )
            existing_fups = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_rfo_check_followups WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            fup_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_fups
                if r.get("legacy_id") is not None
            }

            for src in PAYLOAD["stock_check_rfo_data_followup"]:
                src_id = int(src["id"])
                rfo_uuid = rfo_map.get(int(src["rfo_data_id"]))
                if rfo_uuid is None:
                    warnings.append(
                        f"suprimentos_rfo_check_followups: skip legacy_id={src_id} "
                        f"(rfo_data_id={src.get('rfo_data_id')} não mapeado)."
                    )
                    st_fup.preserved += 1
                    continue

                descr = norm_str(src.get("followup_description")) or "(sem descrição)"
                author_name = norm_str(src.get("author_name"), 120)
                fup_date = parse_dt(src.get("followup_date")) or now_utc

                match = fup_by_legacy_id.get(src_id)
                if match is not None:
                    updates = {}
                    if is_empty_val(match.get("author_name")) and author_name:
                        updates["author_name"] = author_name
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_rfo_check_followups SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_fup.updated += 1
                    else:
                        st_fup.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO suprimentos_rfo_check_followups (
                            id, workspace_id, rfo_check_id, description,
                            author_name, followup_date, legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        rfo_uuid,
                        descr,
                        author_name,
                        fup_date,
                        src_id,
                        fup_date,
                        fup_date,
                    )
                    st_fup.inserted += 1

            stats.append(st_fup.as_dict())

            if ARGS["apply"]:
                await tx.commit()
            else:
                await tx.rollback()
        except Exception:
            await tx.rollback()
            raise

        result = {
            "ok": True,
            "mode": "apply" if ARGS["apply"] else "dry-run",
            "env": ARGS["env"],
            "workspace_slug": ws_row["slug"],
            "workspace_id": str(ws_id),
            "stats": stats,
            "balances_summary": {
                "entries": round(total_entries, 4),
                "exits": round(total_exits, 4),
                "balance": round(total_balance, 4),
                "applied_ram": round(total_applied_ram, 4),
            },
            "warnings": warnings,
        }
        print(json.dumps(result, ensure_ascii=False))
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(2)
    finally:
        await conn.close()


asyncio.run(run_load())
'''


def run_postgres_loader(
    env_name: str,
    workspace_slug: str,
    apply: bool,
    extracted: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Executa o loader Python dentro do container API alvo via docker exec."""
    container = CONTAINER_BY_ENV[env_name]
    envelope = {
        "code": POSTGRES_LOADER_CODE,
        "data": extracted,
        "args": {
            "env": env_name,
            "workspace_slug": workspace_slug,
            "apply": bool(apply),
        },
    }
    bootstrap = (
        "import json, sys; "
        "p = json.load(sys.stdin); "
        "exec(compile(p['code'], 'wave2_loader', 'exec'), "
        "{'PAYLOAD': p['data'], 'ARGS': p['args']})"
    )
    res = subprocess.run(
        ["docker", "exec", "-i", container, "python3", "-c", bootstrap],
        input=json.dumps(envelope, ensure_ascii=False),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
        if lines:
            try:
                payload = json.loads(lines[-1])
                if isinstance(payload, dict) and payload.get("error"):
                    raise RuntimeError(payload["error"])
            except json.JSONDecodeError:
                pass
        err = res.stderr.strip() or res.stdout.strip()
        raise RuntimeError(f"Erro no loader Postgres ({container}):\n{err}")

    last_line = [ln for ln in res.stdout.splitlines() if ln.strip()][-1]
    return json.loads(last_line)


# =============================================================================
# 3. Relatório CLI
# =============================================================================
def print_extraction_report(extracted: dict[str, list[dict[str, Any]]], provider_id: int) -> None:
    """Exibe resumo da extração read-only do rp_pro_db."""
    print(f"\n=== Extração READ-ONLY rp_pro_db (provider_id={provider_id}) ===")
    print(f"{'Tabela Origem':<38} | {'Registros':>10}")
    print("-" * 53)
    for table_name, rows in extracted.items():
        print(f"{table_name:<38} | {len(rows):>10}")
    print("-" * 53)


def print_migration_report(result: dict[str, Any]) -> None:
    """Imprime relatório tabular consolidado da carga no SoftForge."""
    mode_label = "APPLY (COMMIT)" if result["mode"] == "apply" else "DRY-RUN (ROLLBACK)"
    print(
        f"\n=== Relatório ETL Wave 2 — SoftForge [{result['env'].upper()}] | "
        f"Workspace: {result['workspace_slug']} ({result['workspace_id']}) | Modo: {mode_label} ==="
    )
    header = (
        f"{'Entidade':<34} | {'Origem':>8} | {'Inseridos':>9} | "
        f"{'Atualizados':>11} | {'Preservados/Ignorados':>21}"
    )
    print(header)
    print("-" * len(header))
    for row in result["stats"]:
        print(
            f"{row['entity']:<34} | {row['source']:>8} | {row['inserted']:>9} | "
            f"{row['updated']:>11} | {row['preserved']:>21}"
        )
    print("-" * len(header))

    bs = result.get("balances_summary")
    if bs:
        print(
            f"\nResumo Saldos (suprimentos_balances): "
            f"entries={bs['entries']} | exits={bs['exits']} | "
            f"balance={bs['balance']} | applied_ram={bs['applied_ram']}"
        )

    if result.get("warnings"):
        print("\nAvisos:")
        for w in result["warnings"]:
            print(f"  - {w}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ETL idempotente Onda 2: app.redepronta.com (rp_pro_db) -> SoftForge."
    )
    parser.add_argument(
        "--env",
        choices=("dev", "prod"),
        default="dev",
        help="Ambiente SoftForge de destino (padrão: dev).",
    )
    parser.add_argument(
        "--workspace-slug",
        default="rdp",
        help="Slug do workspace alvo no PostgreSQL (padrão: rdp).",
    )
    parser.add_argument(
        "--provider-id",
        type=int,
        default=2,
        help="ID do provider no rp_pro_db a ser migrado (padrão: 2).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa dentro de transação e faz ROLLBACK ao final (padrão se --apply não for passado).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Executa e faz COMMIT idempotente no PostgreSQL alvo.",
    )
    parser.add_argument(
        "--extract-only",
        action="store_true",
        help="Apenas extrai e valida o JSON do rp_pro_db (read-only), sem conectar ao PostgreSQL.",
    )
    parser.add_argument(
        "--env-file",
        default=DEFAULT_MYSQL_ENV,
        help=f"Caminho para o .env de leitura do MySQL (padrão: {DEFAULT_MYSQL_ENV}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    apply_mode = bool(args.apply)

    extracted = extract_wave2_from_mysql(Path(args.env_file), args.provider_id)
    print_extraction_report(extracted, args.provider_id)

    if args.extract_only:
        print("\nModo --extract-only concluído com sucesso (nenhuma escrita realizada).")
        return 0

    try:
        result = run_postgres_loader(
            env_name=args.env,
            workspace_slug=args.workspace_slug,
            apply=apply_mode,
            extracted=extracted,
        )
    except RuntimeError as exc:
        print(f"\n[ERRO] {exc}", file=sys.stderr)
        return 2

    print_migration_report(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
