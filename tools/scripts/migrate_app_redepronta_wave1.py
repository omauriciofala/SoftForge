#!/usr/bin/env python3
"""ETL idempotente — Onda 1: app.redepronta.com (rp_pro_db, provider_id=2) -> SoftForge.

Migra (sempre preservando registros existentes no SoftForge e garantindo 0 duplicatas):
  1. persons                            -> pessoas_persons
  2. occur_pop                          -> tickets_pops
  3. occur_pop_points_equipments_types  -> tickets_pop_equipment_types
  4. occur_pop_points                   -> tickets_pop_points
  5. occur_pop_points_equipments        -> tickets_pop_equipments
  6. lpu (+ units)                      -> suprimentos_services
  7. teams                              -> pessoas_teams
  8. workers (+ teams_workers)          -> pessoas_workers
  9. workers_attendance_check           -> pessoas_worker_attendances
 10. workers_invoice_types              -> pessoas_worker_invoice_types
 11. workers_invoice                    -> pessoas_worker_invoices

Uso:
  python3 tools/scripts/migrate_app_redepronta_wave1.py --env dev --dry-run
  python3 tools/scripts/migrate_app_redepronta_wave1.py --env dev --apply
  python3 tools/scripts/migrate_app_redepronta_wave1.py --env prod --workspace-slug rdp --dry-run
  python3 tools/scripts/migrate_app_redepronta_wave1.py --extract-only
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


def extract_wave1_from_mysql(env_path: Path, provider_id: int) -> dict[str, list[dict[str, Any]]]:
    """Extrai todas as entidades da Onda 1 do rp_pro_db (somente leitura)."""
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
               OR id IN (
                   SELECT DISTINCT requester_id
                   FROM occur_pop_points
                   WHERE provider_id = {pid} AND requester_id IS NOT NULL
               )
               OR id IN (
                   SELECT DISTINCT requester_exclusive_id
                   FROM workers
                   WHERE provider_id = {pid} AND requester_exclusive_id IS NOT NULL
               )
            ORDER BY id ASC
        """,
        "persons": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'uuid', uuid,
                'code', code,
                'person_type', person_type,
                'name', name,
                'profile_name', profile_name,
                'pf_name', pf_name,
                'pj_company_name', pj_company_name,
                'doc_num', doc_num,
                'pf_cpf', pf_cpf,
                'pj_cnpj', pj_cnpj,
                'status', status,
                'register_date', DATE_FORMAT(register_date, '%Y-%m-%d'),
                'pf_rg', pf_rg,
                'pf_birth_date', DATE_FORMAT(pf_birth_date, '%Y-%m-%d'),
                'pf_gender', pf_gender,
                'mother_name', mother_name,
                'father_name', father_name,
                'place_of_birth', place_of_birth,
                'pj_state_number', pj_state_number,
                'pj_city_number', pj_city_number,
                'pj_foundation_date', DATE_FORMAT(pj_foundation_date, '%Y-%m-%d'),
                'ct_main_email', ct_main_email,
                'ct_website_url', ct_website_url,
                'ct_mobile_phone', ct_mobile_phone,
                'ct_whatsapp_phone', ct_whatsapp_phone,
                'ct_landline_phone', ct_landline_phone,
                'addr_postcode', addr_postcode,
                'addr_street', addr_street,
                'addr_number', addr_number,
                'addr_complement', addr_complement,
                'addr_neighborhood', addr_neighborhood,
                'addr_city', addr_city,
                'addr_state', addr_state,
                'addr_ibge_code', addr_ibge_code,
                'is_customer', is_customer,
                'is_supplier', is_supplier,
                'is_employee', is_employee,
                'is_user', is_user,
                'is_outsourced', is_outsourced,
                'is_seller', is_seller,
                'is_driver', is_driver,
                'is_carrier', is_carrier,
                'is_requester', is_requester,
                'created_at', DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(updated_at, '%Y-%m-%d %H:%i:%s'),
                'deleted_at', DATE_FORMAT(deleted_at, '%Y-%m-%d %H:%i:%s')
            )
            FROM persons
            WHERE provider_id = {pid}
               OR id IN (
                   SELECT person_id FROM workers
                   WHERE provider_id = {pid} AND person_id IS NOT NULL
               )
               OR id IN (
                   SELECT owner_id FROM occur_pop_points
                   WHERE provider_id = {pid} AND owner_id IS NOT NULL
               )
               OR id IN (
                   SELECT contact_id FROM occur_pop_points
                   WHERE provider_id = {pid} AND contact_id IS NOT NULL
               )
               OR id IN (
                   SELECT r.person_id
                   FROM occur_requesters r
                   WHERE r.person_id IS NOT NULL
                     AND (
                         r.provider_id = {pid}
                         OR r.id IN (
                             SELECT requester_id FROM occur_pop_points
                             WHERE provider_id = {pid} AND requester_id IS NOT NULL
                         )
                         OR r.id IN (
                             SELECT requester_exclusive_id FROM workers
                             WHERE provider_id = {pid} AND requester_exclusive_id IS NOT NULL
                         )
                     )
               )
            ORDER BY (deleted_at IS NOT NULL) ASC, id ASC
        """,
        "occur_pop": f"""
            SELECT JSON_OBJECT(
                'id', p.id,
                'provider_id', p.provider_id,
                'depot_id', p.depot_id,
                'depot_code', d.code,
                'depot_name', d.name,
                'city', p.city,
                'state', p.state,
                'status', p.status,
                'region_id', p.region_id,
                'uuid', p.uuid
            )
            FROM occur_pop p
            LEFT JOIN stock_depots d ON d.id = p.depot_id
            WHERE p.provider_id = {pid}
            ORDER BY p.id ASC
        """,
        "occur_pop_points_equipments_types": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'name', name,
                'status', status,
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'modified_date', DATE_FORMAT(modified_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM occur_pop_points_equipments_types
            WHERE provider_id = {pid} OR provider_id IS NULL
            ORDER BY id ASC
        """,
        "occur_pop_points": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'requester_id', requester_id,
                'owner_id', owner_id,
                'contact_id', contact_id,
                'code', code,
                'name', name,
                'description', description,
                'gps_ltd', gps_ltd,
                'gps_lng', gps_lng,
                'room', room,
                'floor', floor,
                'num', num,
                'local', local,
                'district', district,
                'zip_code', zip_code,
                'city', city,
                'state', state,
                'state_code', state_code,
                'ibge_code', ibge_code,
                'owner', owner,
                'backbone', backbone,
                'local_type', local_type,
                'rack_responsible', rack_responsible,
                'keys', `keys`,
                'dwdm', dwdm,
                'dwdm_tech', dwdm_tech,
                'monitored', monitored,
                'rectifier_mark', rectifier_mark,
                'rectifier_quantity', rectifier_quantity,
                'rectifier_capacity', rectifier_capacity,
                'battery_quantity', battery_quantity,
                'capacity', capacity,
                'air_quantity', air_quantity,
                'air_btus', air_btus,
                'contact_name', contact_name,
                'contact_phone', contact_phone,
                'has_raman', has_raman,
                'is_combined', is_combined,
                'uuid', uuid,
                'created_at', DATE_FORMAT(COALESCE(created_at, created), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at, created), '%Y-%m-%d %H:%i:%s')
            )
            FROM occur_pop_points
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "occur_pop_points_equipments": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'pop_id', pop_id,
                'host_name', host_name,
                'type_id', type_id,
                'tech_id', tech_id,
                'uuid', uuid,
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'modified_date', DATE_FORMAT(modified_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM occur_pop_points_equipments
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
        "lpu": f"""
            SELECT JSON_OBJECT(
                'id', l.id,
                'provider_id', l.provider_id,
                'code', l.code,
                'description', l.description,
                'detail', l.detail,
                'unit', l.unit,
                'unit_id', l.unit_id,
                'unit_name', u.name,
                'price', l.price,
                'type_id', l.type_id,
                'target_percent', l.target_percent,
                'uuid', l.uuid,
                'created_date', DATE_FORMAT(l.created_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM lpu l
            LEFT JOIN units u ON u.id = l.unit_id
            WHERE l.provider_id = {pid}
            ORDER BY l.id ASC
        """,
        "teams": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'code', code,
                'description', description,
                'status', status,
                'phone_whatsapp', phone_whatsapp,
                'phone_telegram', phone_telegram,
                'cnl', cnl,
                'uuid', uuid,
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'modified_date', DATE_FORMAT(modified_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM teams
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "teams_workers": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'team_id', team_id,
                'worker_id', worker_id,
                'is_leader', is_leader
            )
            FROM teams_workers
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "workers": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'person_id', person_id,
                'requester_exclusive_id', requester_exclusive_id,
                'code', code,
                'name', name,
                'cpf', cpf,
                'rg', rg,
                'mother_name', mother_name,
                'cnpj', cnpj,
                'company_name', company_name,
                'phone', phone,
                'phone_group', phone_group,
                'email', email,
                'pix', pix,
                'city', city,
                'contract_type', contract_type,
                'has_ot', has_ot,
                'odometer_start', odometer_start,
                'balance_start_amount', balance_start_amount,
                'balance_km_start_amount', balance_km_start_amount,
                'attendance_status', attendance_status,
                'attendance_date', DATE_FORMAT(attendance_date, '%Y-%m-%d %H:%i:%s'),
                'day_off_status', day_off_status,
                'day_off_return_date', DATE_FORMAT(day_off_return_date, '%Y-%m-%d'),
                'inter_journey_status', inter_journey_status,
                'status', status,
                'uuid', uuid,
                'created_at', DATE_FORMAT(COALESCE(created_at, created), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, modified_date, created_at, created), '%Y-%m-%d %H:%i:%s')
            )
            FROM workers
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "workers_attendance_check": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'worker_id', worker_id,
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'pontomais_date', DATE_FORMAT(pontomais_date, '%Y-%m-%d %H:%i:%s')
            )
            FROM workers_attendance_check
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "workers_invoice_types": """
            SELECT JSON_OBJECT(
                'id', id,
                'name', name,
                'status', status,
                'operation_type', operation_type
            )
            FROM workers_invoice_types
            ORDER BY id ASC
        """,
        "workers_invoice": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'worker_id', worker_id,
                'type_id', type_id,
                'operation_id', operation_id,
                'description', description,
                'amount', amount,
                'amount_km', amount_km,
                'transaction_date', DATE_FORMAT(transaction_date, '%Y-%m-%d'),
                'free_id', free_id,
                'paid_status', paid_status,
                'approval_status', approval_status,
                'approval_date', DATE_FORMAT(approval_date, '%Y-%m-%d %H:%i:%s'),
                'approval_note', approval_note,
                'created_date', DATE_FORMAT(created_date, '%Y-%m-%d %H:%i:%s'),
                'edited_date', DATE_FORMAT(COALESCE(edited_date, created_date), '%Y-%m-%d %H:%i:%s')
            )
            FROM workers_invoice
            WHERE provider_id = {pid}
            ORDER BY id ASC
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
import unicodedata
import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import asyncpg

TZ_SP = ZoneInfo("America/Sao_Paulo")
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
MULTI_DASH_RE = re.compile(r"-{2,}")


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


def norm_digits(val, max_len=20):
    if val is None:
        return None
    d = re.sub(r"\D", "", str(val))
    if not d:
        return None
    return d[:max_len]


def norm_ascii_upper(val):
    if val is None:
        return ""
    s = unicodedata.normalize("NFKD", str(val).strip())
    return s.encode("ascii", "ignore").decode("ascii").upper().strip()


def slugify_kebab(value, max_length=180, fallback="pessoa"):
    raw = str(value or "").strip()
    if not raw:
        raw = fallback
    normalized = unicodedata.normalize("NFKD", raw)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = NON_ALNUM_RE.sub("-", ascii_text).strip("-")
    cleaned = MULTI_DASH_RE.sub("-", cleaned)
    if max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip("-")
    if cleaned:
        return cleaned
    return fallback[:max_length]


def make_unique_slug(raw_value, existing_slugs_lower, max_length=180, fallback="pessoa"):
    base = slugify_kebab(raw_value, max_length=max_length, fallback=fallback)
    if base.lower() not in existing_slugs_lower:
        existing_slugs_lower.add(base.lower())
        return base
    suffix = 2
    while True:
        tag = f"-{suffix}"
        prefix = base[: max(1, max_length - len(tag))].rstrip("-") or "p"
        candidate = f"{prefix}{tag}"
        if candidate.lower() not in existing_slugs_lower:
            existing_slugs_lower.add(candidate.lower())
            return candidate
        suffix += 1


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


def map_person_status(raw):
    val = (raw or "").strip().lower()
    if val == "ativo":
        return "active"
    if val in ("inativo", "suspenso"):
        return "inactive"
    if val == "bloqueado":
        return "blocked"
    return "active"


def is_empty_val(val):
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip() == ""
    return False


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
        "pessoas_teams",
        "pessoas_workers",
        "pessoas_worker_attendances",
        "pessoas_worker_invoice_types",
        "pessoas_worker_invoices",
        "tickets_pops",
        "tickets_pop_equipment_types",
        "tickets_pop_points",
        "tickets_pop_equipments",
        "suprimentos_services",
        "suprimentos_units",
        "suprimentos_depots",
    }
    rows = await conn.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    )
    existing_tables = {r["table_name"] for r in rows}
    missing_tables = sorted(required_tables - existing_tables)
    if missing_tables:
        raise RuntimeError(
            f"Migration 0100_add_wave1_pops_lpu_workers não aplicada no ambiente '{env_name}'. "
            f"Tabelas ausentes: {', '.join(missing_tables)}"
        )

    for tbl in ("pessoas_persons", "suprimentos_services"):
        cols = await conn.fetch(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = $1",
            tbl,
        )
        col_set = {c["column_name"] for c in cols}
        for req_col in ("legacy_id", "legacy_uuid"):
            if req_col not in col_set:
                raise RuntimeError(
                    f"Migration 0100_add_wave1_pops_lpu_workers incompleta em '{env_name}': "
                    f"coluna {tbl}.{req_col} ausente."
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
            # Mapa auxiliar: occur_requesters (rp_pro_db) -> person_id
            # -----------------------------------------------------------------
            requester_to_src_person = {}
            requester_person_ids = set()
            for r in PAYLOAD["occur_requesters"]:
                if r.get("person_id") is not None:
                    pid_int = int(r["person_id"])
                    requester_to_src_person[int(r["id"])] = pid_int
                    requester_person_ids.add(pid_int)

            # -----------------------------------------------------------------
            # 1. persons -> pessoas_persons
            # -----------------------------------------------------------------
            st_persons = StatCounter("pessoas_persons", len(PAYLOAD["persons"]))
            existing_persons = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM pessoas_persons WHERE workspace_id = $1", ws_id
                )
            ]
            existing_slugs_lower = {
                str(r["slug"]).strip().lower() for r in existing_persons if r.get("slug")
            }
            max_code = max((int(r["code"] or 0) for r in existing_persons), default=0)

            p_by_legacy_id = {}
            p_by_legacy_uuid = {}
            p_by_doc = {}
            p_by_name = {}

            def index_person(rec):
                if rec.get("legacy_id") is not None:
                    p_by_legacy_id[int(rec["legacy_id"])] = rec
                if rec.get("legacy_uuid"):
                    p_by_legacy_uuid[str(rec["legacy_uuid"]).strip().lower()] = rec
                d = norm_digits(rec.get("doc_num"))
                if d:
                    p_by_doc.setdefault(d, []).append(rec)
                n = norm_upper(rec.get("name"))
                if n:
                    p_by_name.setdefault(n, []).append(rec)

            for r in existing_persons:
                index_person(r)

            person_map = {}  # legacy person id -> sf uuid

            def find_person_match(src_id, src_uuid, src_doc, src_name, src_trashed):
                if src_id in p_by_legacy_id:
                    return p_by_legacy_id[src_id]
                if src_uuid and src_uuid.lower() in p_by_legacy_uuid:
                    cand = p_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        return cand
                if src_doc and src_doc in p_by_doc:
                    cands = [
                        c
                        for c in p_by_doc[src_doc]
                        if (c.get("legacy_id") is None or int(c["legacy_id"]) == src_id)
                    ]
                    if cands:
                        non_trashed = [c for c in cands if not c.get("is_trashed")]
                        return non_trashed[0] if (not src_trashed and non_trashed) else cands[0]
                if src_name and src_name in p_by_name:
                    cands = [
                        c
                        for c in p_by_name[src_name]
                        if (c.get("legacy_id") is None or int(c["legacy_id"]) == src_id)
                    ]
                    if not src_trashed:
                        non_trashed = [c for c in cands if not c.get("is_trashed")]
                        if non_trashed:
                            return non_trashed[0]
                    else:
                        trashed = [c for c in cands if c.get("is_trashed")]
                        if trashed:
                            return trashed[0]
                return None

            flag_cols = (
                "is_customer",
                "is_supplier",
                "is_employee",
                "is_outsourced",
                "is_seller",
                "is_driver",
                "is_carrier",
                "is_requester",
                "is_user",
            )
            fill_if_empty_cols = (
                "profile_name",
                "doc_num",
                "pf_rg",
                "pf_birth_date",
                "pf_gender",
                "mother_name",
                "father_name",
                "place_of_birth",
                "pj_state_number",
                "pj_city_number",
                "pj_foundation_date",
                "ct_main_email",
                "ct_website_url",
                "ct_mobile_phone",
                "ct_whatsapp_phone",
                "ct_landline_phone",
                "addr_postcode",
                "addr_street",
                "addr_number",
                "addr_complement",
                "addr_neighborhood",
                "addr_city",
                "addr_state",
                "addr_ibge_code",
            )

            for src in PAYLOAD["persons"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                src_trashed = src.get("deleted_at") is not None
                raw_name = (
                    src.get("name")
                    or src.get("profile_name")
                    or src.get("pf_name")
                    or src.get("pj_company_name")
                    or f"PESSOA LEGADO {src_id}"
                )
                src_name = norm_upper(raw_name, 255) or f"PESSOA LEGADO {src_id}"
                src_profile = norm_upper(src.get("profile_name"), 255)
                src_doc = (
                    norm_digits(src.get("doc_num"), 20)
                    or norm_digits(src.get("pf_cpf"), 20)
                    or norm_digits(src.get("pj_cnpj"), 20)
                )
                ptype = (src.get("person_type") or "PF").strip().upper()
                if ptype not in ("PF", "PJ", "ND"):
                    ptype = "PF"
                status_val = map_person_status(src.get("status"))
                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt
                reg_date = parse_date(src.get("register_date")) or created_dt.date()
                del_dt = parse_dt(src.get("deleted_at"))

                cand_vals = {
                    "profile_name": src_profile,
                    "doc_num": src_doc,
                    "pf_rg": norm_str(src.get("pf_rg"), 30),
                    "pf_birth_date": parse_date(src.get("pf_birth_date")),
                    "pf_gender": norm_str(src.get("pf_gender"), 40),
                    "mother_name": norm_upper(src.get("mother_name"), 255),
                    "father_name": norm_upper(src.get("father_name"), 255),
                    "place_of_birth": norm_str(src.get("place_of_birth"), 120),
                    "pj_state_number": norm_str(src.get("pj_state_number"), 40),
                    "pj_city_number": norm_str(src.get("pj_city_number"), 40),
                    "pj_foundation_date": parse_date(src.get("pj_foundation_date")),
                    "ct_main_email": norm_str(src.get("ct_main_email"), 255),
                    "ct_website_url": norm_str(src.get("ct_website_url"), 255),
                    "ct_mobile_phone": norm_str(src.get("ct_mobile_phone"), 40),
                    "ct_whatsapp_phone": norm_str(src.get("ct_whatsapp_phone"), 40),
                    "ct_landline_phone": norm_str(src.get("ct_landline_phone"), 40),
                    "addr_postcode": norm_str(src.get("addr_postcode"), 20),
                    "addr_street": norm_str(src.get("addr_street"), 255),
                    "addr_number": norm_str(src.get("addr_number"), 40),
                    "addr_complement": norm_str(src.get("addr_complement"), 255),
                    "addr_neighborhood": norm_str(src.get("addr_neighborhood"), 120),
                    "addr_city": norm_str(src.get("addr_city"), 120),
                    "addr_state": norm_upper(src.get("addr_state"), 10),
                    "addr_ibge_code": norm_str(src.get("addr_ibge_code"), 20),
                }
                src_flags = {fc: bool(src.get(fc)) for fc in flag_cols}
                if src_id in requester_person_ids:
                    src_flags["is_requester"] = True

                match = find_person_match(src_id, src_uuid, src_doc, src_name, src_trashed)
                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    for col in fill_if_empty_cols:
                        if is_empty_val(match.get(col)) and not is_empty_val(cand_vals[col]):
                            updates[col] = cand_vals[col]
                    for fc in flag_cols:
                        if src_flags[fc] and not bool(match.get(fc)):
                            updates[fc] = True

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = []
                        params = []
                        idx = 1
                        for k, v in updates.items():
                            set_clauses.append(f"{k} = ${idx}")
                            params.append(v)
                            idx += 1
                        params.append(match["id"])
                        await conn.execute(
                            f"UPDATE pessoas_persons SET {', '.join(set_clauses)} WHERE id = ${idx}",
                            *params,
                        )
                        match.update(updates)
                        index_person(match)
                        st_persons.updated += 1
                    else:
                        st_persons.preserved += 1
                    person_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    max_code += 1
                    slug_val = make_unique_slug(
                        src_profile or src_name,
                        existing_slugs_lower,
                        max_length=180,
                        fallback=f"pessoa-{src_id}",
                    )
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "user_id": None,
                        "code": max_code,
                        "name": src_name,
                        "slug": slug_val,
                        "person_type": ptype,
                        "status": status_val,
                        "register_date": reg_date,
                        "pj_cnae": None,
                        "is_contact": False,
                        "notes": None,
                        "financas_party_id": None,
                        "whatsapp_contact_id": None,
                        "is_trashed": src_trashed,
                        "deleted_at": del_dt,
                        "deleted_by_name": None,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                        **cand_vals,
                        **src_flags,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO pessoas_persons ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    index_person(new_row)
                    person_map[src_id] = new_id
                    st_persons.inserted += 1

            stats.append(st_persons.as_dict())

            # -----------------------------------------------------------------
            # 2. occur_pop -> tickets_pops
            # -----------------------------------------------------------------
            st_pops = StatCounter("tickets_pops", len(PAYLOAD["occur_pop"]))
            existing_depots = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT id, code, name FROM suprimentos_depots WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            depot_by_code = {
                norm_upper(d["code"]): d["id"] for d in existing_depots if norm_upper(d.get("code"))
            }
            depot_by_name = {
                norm_upper(d["name"]): d["id"] for d in existing_depots if norm_upper(d.get("name"))
            }

            existing_pops = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_pops WHERE workspace_id = $1", ws_id
                )
            ]
            pop_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_pops if r.get("legacy_id") is not None
            }
            pop_by_legacy_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_pops
                if r.get("legacy_uuid")
            }
            pop_by_loc = {}
            for r in existing_pops:
                c_key = norm_upper(r.get("city"))
                s_key = norm_upper(r.get("state"))
                if c_key:
                    pop_by_loc[(c_key, s_key or "")] = r

            pop_city_state_uuid = {}  # (upper_city, upper_state) -> uuid
            pop_ascii_state_uuid = {}  # (ascii_city, upper_state) -> uuid

            def register_pop_geo(city_val, state_val, pop_uuid):
                cu = norm_upper(city_val)
                su = norm_upper(state_val) or ""
                if cu:
                    pop_city_state_uuid[(cu, su)] = pop_uuid
                    pop_ascii_state_uuid[(norm_ascii_upper(city_val), su)] = pop_uuid

            for r in existing_pops:
                register_pop_geo(r.get("city"), r.get("state"), r["id"])

            for src in PAYLOAD["occur_pop"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                src_city = norm_str(src.get("city"), 120)
                src_state = norm_upper(src.get("state"), 10)
                src_region = int(src.get("region_id") or 0)
                src_active = bool(src.get("status") if src.get("status") is not None else 1)

                resolved_depot_id = None
                if src.get("depot_code"):
                    resolved_depot_id = depot_by_code.get(norm_upper(src.get("depot_code")))
                if resolved_depot_id is None and src.get("depot_name"):
                    resolved_depot_id = depot_by_name.get(norm_upper(src.get("depot_name")))

                match = pop_by_legacy_id.get(src_id)
                if match is None and src_uuid and src_uuid.lower() in pop_by_legacy_uuid:
                    cand = pop_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        match = cand
                if match is None and src_city:
                    cand = pop_by_loc.get((norm_upper(src_city), src_state or ""))
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    if match.get("depot_id") is None and resolved_depot_id is not None:
                        updates["depot_id"] = resolved_depot_id
                    if is_empty_val(match.get("city")) and src_city:
                        updates["city"] = src_city
                    if is_empty_val(match.get("state")) and src_state:
                        updates["state"] = src_state

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_pops SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_pops.updated += 1
                    else:
                        st_pops.preserved += 1
                    register_pop_geo(match.get("city") or src_city, match.get("state") or src_state, match["id"])
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO tickets_pops (
                            id, workspace_id, depot_id, city, state, region_id,
                            is_active, legacy_id, legacy_uuid, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                        """,
                        new_id,
                        ws_id,
                        resolved_depot_id,
                        src_city,
                        src_state,
                        src_region,
                        src_active,
                        src_id,
                        src_uuid,
                        now_utc,
                        now_utc,
                    )
                    register_pop_geo(src_city, src_state, new_id)
                    st_pops.inserted += 1

            stats.append(st_pops.as_dict())

            # -----------------------------------------------------------------
            # 3. occur_pop_points_equipments_types -> tickets_pop_equipment_types
            # -----------------------------------------------------------------
            st_eq_types = StatCounter(
                "tickets_pop_equipment_types",
                len(PAYLOAD["occur_pop_points_equipments_types"]),
            )
            existing_eq_types = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_pop_equipment_types WHERE workspace_id = $1", ws_id
                )
            ]
            eqt_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_eq_types if r.get("legacy_id") is not None
            }
            eqt_by_name = {
                norm_upper(r["name"]): r for r in existing_eq_types if norm_upper(r.get("name"))
            }
            equip_type_map = {}  # legacy type id -> sf uuid

            for src in PAYLOAD["occur_pop_points_equipments_types"]:
                src_id = int(src["id"])
                src_name = norm_str(src.get("name"), 120) or f"TIPO-{src_id}"
                src_active = bool(src.get("status") if src.get("status") is not None else 1)
                created_dt = parse_dt(src.get("created_date")) or now_utc
                updated_dt = parse_dt(src.get("modified_date")) or created_dt

                match = eqt_by_legacy_id.get(src_id)
                if match is None:
                    cand = eqt_by_name.get(norm_upper(src_name))
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_pop_equipment_types SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_eq_types.updated += 1
                    else:
                        st_eq_types.preserved += 1
                    equip_type_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO tickets_pop_equipment_types (
                            id, workspace_id, name, is_active, legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                        """,
                        new_id,
                        ws_id,
                        src_name,
                        src_active,
                        src_id,
                        created_dt,
                        updated_dt,
                    )
                    equip_type_map[src_id] = new_id
                    eqt_by_legacy_id[src_id] = {"id": new_id, "legacy_id": src_id, "name": src_name}
                    st_eq_types.inserted += 1

            stats.append(st_eq_types.as_dict())

            # -----------------------------------------------------------------
            # 4. occur_pop_points -> tickets_pop_points
            # -----------------------------------------------------------------
            st_pop_points = StatCounter("tickets_pop_points", len(PAYLOAD["occur_pop_points"]))
            existing_pop_points = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_pop_points WHERE workspace_id = $1", ws_id
                )
            ]
            pp_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_pop_points if r.get("legacy_id") is not None
            }
            pp_by_legacy_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_pop_points
                if r.get("legacy_uuid")
            }
            pop_point_map = {}

            for src in PAYLOAD["occur_pop_points"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                src_city = norm_str(src.get("city"), 80)
                src_state = norm_upper(src.get("state") or src.get("state_code"), 10)

                resolved_pop_id = None
                if src_city:
                    resolved_pop_id = pop_city_state_uuid.get(
                        (norm_upper(src_city), src_state or "")
                    ) or pop_ascii_state_uuid.get((norm_ascii_upper(src_city), src_state or ""))

                req_person_id = None
                if src.get("requester_id") is not None:
                    src_req_person_id = requester_to_src_person.get(int(src["requester_id"]))
                    if src_req_person_id is not None:
                        req_person_id = person_map.get(src_req_person_id)

                owner_person_id = (
                    person_map.get(int(src["owner_id"]))
                    if src.get("owner_id") is not None
                    else None
                )
                contact_person_id = (
                    person_map.get(int(src["contact_id"]))
                    if src.get("contact_id") is not None
                    else None
                )

                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt

                pp_fields = {
                    "pop_id": resolved_pop_id,
                    "requester_person_id": req_person_id,
                    "owner_person_id": owner_person_id,
                    "contact_person_id": contact_person_id,
                    "code": int(src["code"]) if src.get("code") is not None else None,
                    "name": norm_str(src.get("name"), 160) or f"ESTACAO-{src_id}",
                    "description": norm_str(src.get("description"), 250),
                    "gps_lat": norm_str(src.get("gps_ltd"), 32),
                    "gps_lng": norm_str(src.get("gps_lng"), 32),
                    "room": norm_str(src.get("room"), 40),
                    "floor": norm_str(src.get("floor"), 80),
                    "address_number": norm_str(src.get("num"), 20),
                    "address_street": norm_str(src.get("local"), 150),
                    "district": norm_str(src.get("district"), 100),
                    "zip_code": norm_str(src.get("zip_code"), 16),
                    "city": src_city,
                    "state": src_state,
                    "ibge_code": norm_str(src.get("ibge_code"), 20),
                    "owner_name": norm_str(src.get("owner"), 100),
                    "backbone": norm_str(src.get("backbone"), 60),
                    "local_type": norm_str(src.get("local_type"), 60),
                    "rack_responsible": norm_str(src.get("rack_responsible"), 60),
                    "keys_info": norm_str(src.get("keys"), 60),
                    "has_dwdm": bool(src.get("dwdm") or 0),
                    "dwdm_tech": norm_str(src.get("dwdm_tech"), 60),
                    "is_monitored": bool(src.get("monitored") or 0),
                    "rectifier_brand": norm_str(src.get("rectifier_mark"), 60),
                    "rectifier_quantity": int(src.get("rectifier_quantity") or 0),
                    "rectifier_capacity": norm_str(src.get("rectifier_capacity"), 32),
                    "battery_quantity": int(src.get("battery_quantity") or 0),
                    "battery_capacity": norm_str(src.get("capacity"), 32),
                    "air_quantity": int(src.get("air_quantity") or 0),
                    "air_btus": int(src.get("air_btus") or 0),
                    "contact_name": norm_str(src.get("contact_name"), 80),
                    "contact_phone": norm_str(src.get("contact_phone"), 32),
                    "has_raman": bool(src.get("has_raman") or 0),
                    "is_combined": bool(src.get("is_combined") or 0),
                }

                match = pp_by_legacy_id.get(src_id)
                if match is None and src_uuid and src_uuid.lower() in pp_by_legacy_uuid:
                    cand = pp_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    for col in (
                        "pop_id",
                        "requester_person_id",
                        "owner_person_id",
                        "contact_person_id",
                        "description",
                        "gps_lat",
                        "gps_lng",
                        "room",
                        "floor",
                        "address_number",
                        "address_street",
                        "district",
                        "zip_code",
                        "city",
                        "state",
                        "ibge_code",
                        "owner_name",
                        "backbone",
                        "local_type",
                        "rack_responsible",
                        "keys_info",
                        "dwdm_tech",
                        "rectifier_brand",
                        "rectifier_capacity",
                        "battery_capacity",
                        "contact_name",
                        "contact_phone",
                    ):
                        if is_empty_val(match.get(col)) and not is_empty_val(pp_fields[col]):
                            updates[col] = pp_fields[col]

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_pop_points SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_pop_points.updated += 1
                    else:
                        st_pop_points.preserved += 1
                    pop_point_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    row_data = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "is_active": True,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                        **pp_fields,
                    }
                    cols = list(row_data.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO tickets_pop_points ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[row_data[c] for c in cols],
                    )
                    pop_point_map[src_id] = new_id
                    st_pop_points.inserted += 1

            stats.append(st_pop_points.as_dict())

            # -----------------------------------------------------------------
            # 5. occur_pop_points_equipments -> tickets_pop_equipments
            # -----------------------------------------------------------------
            st_equips = StatCounter(
                "tickets_pop_equipments", len(PAYLOAD["occur_pop_points_equipments"])
            )
            existing_equips = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_pop_equipments WHERE workspace_id = $1", ws_id
                )
            ]
            eq_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_equips if r.get("legacy_id") is not None
            }
            eq_by_legacy_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_equips
                if r.get("legacy_uuid")
            }
            eq_by_host = {
                norm_upper(r["host_name"]): r
                for r in existing_equips
                if norm_upper(r.get("host_name"))
            }

            for src in PAYLOAD["occur_pop_points_equipments"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                host_name = norm_str(src.get("host_name"), 255) or f"HOST-{src_id}"
                pop_point_id = (
                    pop_point_map.get(int(src["pop_id"]))
                    if src.get("pop_id") is not None
                    else None
                )
                eq_type_id = (
                    equip_type_map.get(int(src["type_id"]))
                    if src.get("type_id") is not None
                    else None
                )
                tech_id = int(src.get("tech_id") or 0)
                created_dt = parse_dt(src.get("created_date")) or now_utc
                updated_dt = parse_dt(src.get("modified_date")) or created_dt

                if pop_point_id is None:
                    warnings.append(
                        f"tickets_pop_equipments: skip legacy_id={src_id} (pop_id={src.get('pop_id')} sem pop_point_id)."
                    )
                    st_equips.preserved += 1
                    continue

                match = eq_by_legacy_id.get(src_id)
                if match is None and src_uuid and src_uuid.lower() in eq_by_legacy_uuid:
                    cand = eq_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        match = cand
                if match is None:
                    cand = eq_by_host.get(norm_upper(host_name))
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    if match.get("equipment_type_id") is None and eq_type_id is not None:
                        updates["equipment_type_id"] = eq_type_id

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_pop_equipments SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_equips.updated += 1
                    else:
                        st_equips.preserved += 1
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO tickets_pop_equipments (
                            id, workspace_id, pop_point_id, equipment_type_id,
                            host_name, tech_id, is_active, legacy_id, legacy_uuid,
                            created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                        """,
                        new_id,
                        ws_id,
                        pop_point_id,
                        eq_type_id,
                        host_name,
                        tech_id,
                        True,
                        src_id,
                        src_uuid,
                        created_dt,
                        updated_dt,
                    )
                    st_equips.inserted += 1

            stats.append(st_equips.as_dict())

            # -----------------------------------------------------------------
            # 6. lpu -> suprimentos_services
            # -----------------------------------------------------------------
            st_lpu = StatCounter("suprimentos_services", len(PAYLOAD["lpu"]))
            existing_units = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT id, symbol, name FROM suprimentos_units WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            unit_by_symbol = {
                norm_upper(u["symbol"]): u["id"] for u in existing_units if norm_upper(u.get("symbol"))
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

            existing_services = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM suprimentos_services WHERE workspace_id = $1", ws_id
                )
            ]
            srv_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_services if r.get("legacy_id") is not None
            }
            srv_by_legacy_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_services
                if r.get("legacy_uuid")
            }
            srv_by_code = {
                norm_upper(r["code"]): r for r in existing_services if norm_upper(r.get("code"))
            }

            for src in PAYLOAD["lpu"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                code = norm_upper(src.get("code"), 60) or f"LPU-{src_id}"
                full_desc = norm_str(src.get("description")) or f"SERVICO LPU {code}"
                name = full_desc[:220].strip()
                notes_val = full_desc if len(full_desc) > 220 else None
                detail_val = norm_str(src.get("detail"))
                unit_label = norm_upper(src.get("unit") or src.get("unit_name"), 20)
                unit_id = resolve_unit_id(unit_label)
                unit_price = float(src.get("price") or 0.0)
                target_pct = (
                    float(src["target_percent"])
                    if src.get("target_percent") is not None
                    else 50.0
                )
                worker_price = round(unit_price * target_pct / 100.0, 2)
                lpu_type_id = int(src.get("type_id") if src.get("type_id") is not None else 1)
                created_dt = parse_dt(src.get("created_date")) or now_utc

                match = srv_by_legacy_id.get(src_id)
                if match is None and src_uuid and src_uuid.lower() in srv_by_legacy_uuid:
                    cand = srv_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        match = cand
                if match is None:
                    cand = srv_by_code.get(code)
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    if is_empty_val(match.get("detail")) and detail_val:
                        updates["detail"] = detail_val
                    if match.get("unit_id") is None and unit_id is not None:
                        updates["unit_id"] = unit_id
                    if is_empty_val(match.get("unit_label")) and unit_label:
                        updates["unit_label"] = unit_label
                    if match.get("worker_price") is None:
                        updates["worker_price"] = worker_price
                    if is_empty_val(match.get("notes")) and notes_val:
                        updates["notes"] = notes_val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE suprimentos_services SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_lpu.updated += 1
                    else:
                        st_lpu.preserved += 1
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO suprimentos_services (
                            id, workspace_id, code, name, short_name, detail,
                            unit_id, unit_label, department_id, lpu_type_id,
                            unit_price, target_percent, worker_price,
                            requester_person_id, tax_code, is_active, notes,
                            legacy_id, legacy_uuid, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21)
                        """,
                        new_id,
                        ws_id,
                        code,
                        name,
                        None,
                        detail_val,
                        unit_id,
                        unit_label,
                        None,
                        lpu_type_id,
                        unit_price,
                        target_pct,
                        worker_price,
                        None,
                        None,
                        True,
                        notes_val,
                        src_id,
                        src_uuid,
                        created_dt,
                        created_dt,
                    )
                    st_lpu.inserted += 1

            stats.append(st_lpu.as_dict())

            # -----------------------------------------------------------------
            # 7. teams -> pessoas_teams
            # -----------------------------------------------------------------
            st_teams = StatCounter("pessoas_teams", len(PAYLOAD["teams"]))
            existing_teams = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM pessoas_teams WHERE workspace_id = $1", ws_id
                )
            ]
            team_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_teams if r.get("legacy_id") is not None
            }
            team_by_legacy_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_teams
                if r.get("legacy_uuid")
            }
            team_by_name = {
                norm_upper(r["name"]): r for r in existing_teams if norm_upper(r.get("name"))
            }
            team_map = {}

            for src in PAYLOAD["teams"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                src_name = norm_str(src.get("description"), 140) or f"EQUIPE-{src_id}"
                src_code = int(src["code"]) if src.get("code") is not None else None
                src_wa = norm_str(src.get("phone_whatsapp"), 40)
                src_tg = norm_str(src.get("phone_telegram"), 40)
                src_cnl = norm_str(src.get("cnl"), 10)
                src_active = bool(src.get("status") if src.get("status") is not None else 1)
                created_dt = parse_dt(src.get("created_date")) or now_utc
                updated_dt = parse_dt(src.get("modified_date")) or created_dt

                match = team_by_legacy_id.get(src_id)
                if match is None and src_uuid and src_uuid.lower() in team_by_legacy_uuid:
                    cand = team_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        match = cand
                if match is None:
                    cand = team_by_name.get(norm_upper(src_name))
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    for col, val in (
                        ("phone_whatsapp", src_wa),
                        ("phone_telegram", src_tg),
                        ("cnl", src_cnl),
                    ):
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE pessoas_teams SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_teams.updated += 1
                    else:
                        st_teams.preserved += 1
                    team_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO pessoas_teams (
                            id, workspace_id, code, name, phone_whatsapp, phone_telegram,
                            cnl, is_active, legacy_id, legacy_uuid, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                        """,
                        new_id,
                        ws_id,
                        src_code,
                        src_name,
                        src_wa,
                        src_tg,
                        src_cnl,
                        src_active,
                        src_id,
                        src_uuid,
                        created_dt,
                        updated_dt,
                    )
                    team_map[src_id] = new_id
                    st_teams.inserted += 1

            stats.append(st_teams.as_dict())

            # -----------------------------------------------------------------
            # 8. workers -> pessoas_workers
            # -----------------------------------------------------------------
            tw_worker_to_team = {}
            for tw in PAYLOAD["teams_workers"]:
                wid_int = int(tw["worker_id"])
                if wid_int not in tw_worker_to_team:
                    tw_worker_to_team[wid_int] = int(tw["team_id"])

            st_workers = StatCounter("pessoas_workers", len(PAYLOAD["workers"]))
            existing_workers = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM pessoas_workers WHERE workspace_id = $1", ws_id
                )
            ]
            w_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_workers if r.get("legacy_id") is not None
            }
            w_by_legacy_uuid = {
                str(r["legacy_uuid"]).strip().lower(): r
                for r in existing_workers
                if r.get("legacy_uuid")
            }
            w_by_person_id = {
                r["person_id"]: r for r in existing_workers if r.get("person_id") is not None
            }
            worker_map = {}

            for src in PAYLOAD["workers"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                resolved_person_id = (
                    person_map.get(int(src["person_id"]))
                    if src.get("person_id") is not None
                    else None
                )
                resolved_team_id = (
                    team_map.get(tw_worker_to_team[src_id])
                    if src_id in tw_worker_to_team
                    else None
                )
                req_excl_person_id = None
                if src.get("requester_exclusive_id") is not None:
                    src_req_pid = requester_to_src_person.get(int(src["requester_exclusive_id"]))
                    if src_req_pid is not None:
                        req_excl_person_id = person_map.get(src_req_pid)

                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt

                w_fields = {
                    "person_id": resolved_person_id,
                    "team_id": resolved_team_id,
                    "requester_exclusive_person_id": req_excl_person_id,
                    "code": int(src["code"]) if src.get("code") is not None else None,
                    "name": norm_str(src.get("name"), 120) or f"TECNICO-{src_id}",
                    "cpf": norm_digits(src.get("cpf"), 20) or norm_str(src.get("cpf"), 20),
                    "rg": norm_str(src.get("rg"), 50),
                    "mother_name": norm_str(src.get("mother_name"), 100),
                    "cnpj": norm_digits(src.get("cnpj"), 24) or norm_str(src.get("cnpj"), 24),
                    "company_name": norm_str(src.get("company_name"), 120),
                    "phone": norm_str(src.get("phone"), 30),
                    "phone_group": norm_str(src.get("phone_group"), 40),
                    "email": norm_str(src.get("email"), 120),
                    "pix": norm_str(src.get("pix"), 120),
                    "city": norm_str(src.get("city"), 80),
                    "contract_type": int(src.get("contract_type") or 0),
                    "has_ot": bool(src.get("has_ot") or 0),
                    "odometer_start": (
                        int(src["odometer_start"])
                        if src.get("odometer_start") is not None
                        else None
                    ),
                    "balance_start_amount": float(src.get("balance_start_amount") or 0.0),
                    "balance_km_start_amount": (
                        float(src["balance_km_start_amount"])
                        if src.get("balance_km_start_amount") is not None
                        else None
                    ),
                    "attendance_status": bool(src.get("attendance_status") or 0),
                    "attendance_date": parse_dt(src.get("attendance_date")),
                    "day_off_status": bool(src.get("day_off_status") or 0),
                    "day_off_return_date": parse_date(src.get("day_off_return_date")),
                    "inter_journey_status": bool(src.get("inter_journey_status") or 0),
                    "is_active": bool(src.get("status") if src.get("status") is not None else 1),
                }

                match = w_by_legacy_id.get(src_id)
                if match is None and src_uuid and src_uuid.lower() in w_by_legacy_uuid:
                    cand = w_by_legacy_uuid[src_uuid.lower()]
                    if cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id:
                        match = cand
                if match is None and resolved_person_id is not None:
                    cand = w_by_person_id.get(resolved_person_id)
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid
                    for col in (
                        "person_id",
                        "team_id",
                        "requester_exclusive_person_id",
                        "cpf",
                        "rg",
                        "mother_name",
                        "cnpj",
                        "company_name",
                        "phone",
                        "phone_group",
                        "email",
                        "pix",
                        "city",
                    ):
                        if is_empty_val(match.get(col)) and not is_empty_val(w_fields[col]):
                            updates[col] = w_fields[col]

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE pessoas_workers SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_workers.updated += 1
                    else:
                        st_workers.preserved += 1
                    worker_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    row_data = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                        **w_fields,
                    }
                    cols = list(row_data.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO pessoas_workers ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[row_data[c] for c in cols],
                    )
                    worker_map[src_id] = new_id
                    st_workers.inserted += 1

            stats.append(st_workers.as_dict())

            # -----------------------------------------------------------------
            # 9. workers_attendance_check -> pessoas_worker_attendances
            # -----------------------------------------------------------------
            st_att = StatCounter(
                "pessoas_worker_attendances", len(PAYLOAD["workers_attendance_check"])
            )
            existing_att = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM pessoas_worker_attendances WHERE workspace_id = $1", ws_id
                )
            ]
            att_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_att if r.get("legacy_id") is not None
            }
            att_by_worker_dt = {
                (r["worker_id"], r["checked_at"]): r
                for r in existing_att
                if r.get("worker_id") is not None and r.get("checked_at") is not None
            }

            for src in PAYLOAD["workers_attendance_check"]:
                src_id = int(src["id"])
                worker_uuid = worker_map.get(int(src["worker_id"]))
                if worker_uuid is None:
                    warnings.append(
                        f"pessoas_worker_attendances: skip legacy_id={src_id} (worker_id={src.get('worker_id')} não mapeado)."
                    )
                    st_att.preserved += 1
                    continue
                checked_at = (
                    parse_dt(src.get("created_date"))
                    or parse_dt(src.get("pontomais_date"))
                    or now_utc
                )
                external_date = parse_dt(src.get("pontomais_date"))

                match = att_by_legacy_id.get(src_id)
                if match is None:
                    cand = att_by_worker_dt.get((worker_uuid, checked_at))
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if match.get("external_date") is None and external_date is not None:
                        updates["external_date"] = external_date
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE pessoas_worker_attendances SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_att.updated += 1
                    else:
                        st_att.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO pessoas_worker_attendances (
                            id, workspace_id, worker_id, checked_at, external_date,
                            notes, legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        worker_uuid,
                        checked_at,
                        external_date,
                        None,
                        src_id,
                        checked_at,
                        checked_at,
                    )
                    st_att.inserted += 1

            stats.append(st_att.as_dict())

            # -----------------------------------------------------------------
            # 10. workers_invoice_types -> pessoas_worker_invoice_types
            # -----------------------------------------------------------------
            st_inv_types = StatCounter(
                "pessoas_worker_invoice_types", len(PAYLOAD["workers_invoice_types"])
            )
            existing_inv_types = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM pessoas_worker_invoice_types WHERE workspace_id = $1", ws_id
                )
            ]
            it_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_inv_types if r.get("legacy_id") is not None
            }
            it_by_name = {
                norm_upper(r["name"]): r for r in existing_inv_types if norm_upper(r.get("name"))
            }
            invoice_type_map = {}

            for src in PAYLOAD["workers_invoice_types"]:
                src_id = int(src["id"])
                src_name = norm_str(src.get("name"), 80) or f"TIPO-{src_id}"
                op_type = int(src["operation_type"]) if src.get("operation_type") is not None else 1
                is_active = bool(src.get("status") if src.get("status") is not None else 1)

                match = it_by_legacy_id.get(src_id)
                if match is None:
                    cand = it_by_name.get(norm_upper(src_name))
                    if cand is not None and (
                        cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id
                    ):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE pessoas_worker_invoice_types SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_inv_types.updated += 1
                    else:
                        st_inv_types.preserved += 1
                    invoice_type_map[src_id] = match["id"]
                else:
                    new_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO pessoas_worker_invoice_types (
                            id, workspace_id, name, operation_type, is_active,
                            legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
                        """,
                        new_id,
                        ws_id,
                        src_name,
                        op_type,
                        is_active,
                        src_id,
                        now_utc,
                        now_utc,
                    )
                    invoice_type_map[src_id] = new_id
                    st_inv_types.inserted += 1

            stats.append(st_inv_types.as_dict())

            # -----------------------------------------------------------------
            # 11. workers_invoice -> pessoas_worker_invoices
            # -----------------------------------------------------------------
            st_inv = StatCounter("pessoas_worker_invoices", len(PAYLOAD["workers_invoice"]))
            existing_invoices = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM pessoas_worker_invoices WHERE workspace_id = $1", ws_id
                )
            ]
            inv_by_legacy_id = {
                int(r["legacy_id"]): r for r in existing_invoices if r.get("legacy_id") is not None
            }

            for src in PAYLOAD["workers_invoice"]:
                src_id = int(src["id"])
                worker_uuid = worker_map.get(int(src["worker_id"]))
                if worker_uuid is None:
                    warnings.append(
                        f"pessoas_worker_invoices: skip legacy_id={src_id} (worker_id={src.get('worker_id')} não mapeado)."
                    )
                    st_inv.preserved += 1
                    continue

                inv_type_uuid = (
                    invoice_type_map.get(int(src["type_id"]))
                    if src.get("type_id") is not None
                    else None
                )
                operation_id = int(src["operation_id"]) if src.get("operation_id") is not None else 1
                description = norm_str(src.get("description"), 300)
                amount = float(src.get("amount") or 0.0)
                amount_km = float(src["amount_km"]) if src.get("amount_km") is not None else None
                tx_date = parse_date(src.get("transaction_date")) or now_utc.date()
                ref_code = norm_str(src.get("free_id"), 80)
                paid_status = int(src["paid_status"]) if src.get("paid_status") is not None else -1
                approval_status = (
                    int(src["approval_status"]) if src.get("approval_status") is not None else 1
                )
                approval_date = parse_dt(src.get("approval_date"))
                approval_note = norm_str(src.get("approval_note"), 300)
                created_dt = parse_dt(src.get("created_date")) or now_utc
                updated_dt = parse_dt(src.get("edited_date")) or created_dt

                match = inv_by_legacy_id.get(src_id)
                if match is not None:
                    updates = {}
                    if match.get("invoice_type_id") is None and inv_type_uuid is not None:
                        updates["invoice_type_id"] = inv_type_uuid
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE pessoas_worker_invoices SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_inv.updated += 1
                    else:
                        st_inv.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO pessoas_worker_invoices (
                            id, workspace_id, worker_id, invoice_type_id, operation_id,
                            description, amount, amount_km, transaction_date, reference_code,
                            paid_status, approval_status, approval_date, approval_note,
                            legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        worker_uuid,
                        inv_type_uuid,
                        operation_id,
                        description,
                        amount,
                        amount_km,
                        tx_date,
                        ref_code,
                        paid_status,
                        approval_status,
                        approval_date,
                        approval_note,
                        src_id,
                        created_dt,
                        updated_dt,
                    )
                    st_inv.inserted += 1

            stats.append(st_inv.as_dict())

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
        "exec(compile(p['code'], 'wave1_loader', 'exec'), "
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
        f"\n=== Relatório ETL Wave 1 — SoftForge [{result['env'].upper()}] | "
        f"Workspace: {result['workspace_slug']} ({result['workspace_id']}) | Modo: {mode_label} ==="
    )
    header = (
        f"{'Entidade':<30} | {'Origem (p2)':>11} | {'Inseridos':>9} | "
        f"{'Atualizados':>11} | {'Preservados/Ignorados':>21}"
    )
    print(header)
    print("-" * len(header))
    for row in result["stats"]:
        print(
            f"{row['entity']:<30} | {row['source']:>11} | {row['inserted']:>9} | "
            f"{row['updated']:>11} | {row['preserved']:>21}"
        )
    print("-" * len(header))

    if result.get("warnings"):
        print("\nAvisos:")
        for w in result["warnings"]:
            print(f"  - {w}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ETL idempotente Onda 1: app.redepronta.com (rp_pro_db) -> SoftForge."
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

    extracted = extract_wave1_from_mysql(Path(args.env_file), args.provider_id)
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
