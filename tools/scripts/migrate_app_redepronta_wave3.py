#!/usr/bin/env python3
"""ETL idempotente — Onda 3: app.redepronta.com (rp_pro_db, provider_id=2) -> SoftForge.

Migra (sempre preservando registros existentes no SoftForge e garantindo 0 duplicatas):
  1. ticket_evidence_classifications     -> tickets_evidence_classifications
  2. occur_segments / occur_channels     -> tickets_segments / tickets_channels (match/enriquecimento)
  3. tickets + occur_add_protocols       -> tickets_items (RDO completo, POPs, external_protocols)
  4. field_services + occur_workers      -> tickets_field_occurs (alocação de técnicos)
  5. tasks                               -> tickets_backoffice_tasks
  6. occur_ticket_res_services           -> tickets_applied_services
  7. ticket_timeline / field_service_timeline / task_timeline -> tickets_timeline_events
  8. attachments + arquivos físicos       -> stored_files (ARQ-XXXX, SHA-256 zero-cópia)
                                            + storage_file_module_links
                                            + tickets_timeline_events.metadata_json["attachments"]

Uso:
  python3 tools/scripts/migrate_app_redepronta_wave3.py --env dev --dry-run
  python3 tools/scripts/migrate_app_redepronta_wave3.py --env dev --apply
  python3 tools/scripts/migrate_app_redepronta_wave3.py --env prod --workspace-slug rdp --dry-run
  python3 tools/scripts/migrate_app_redepronta_wave3.py --extract-only
  python3 tools/scripts/migrate_app_redepronta_wave3.py --env dev --dry-run --skip-files
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_MYSQL_ENV = "/var/www/app.redepronta.com/.env"
MYSQL_BIN = "/usr/bin/mysql"
SOURCE_REPO_DIR = "/var/repo/app.redepronta.com"

CONTAINER_BY_ENV: dict[str, str] = {
    "dev": "softforge-dev-api",
    "prod": "softforge-prod-api",
}

TARGET_UPLOADS_DIR_BY_ENV: dict[str, str] = {
    "dev": "/var/repo/dev-sf.redepronta.com/uploads",
    "prod": "/var/repo/sf.redepronta.com/uploads",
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
    forbidden = (
        "INSERT ",
        "UPDATE ",
        "DELETE ",
        "DROP ",
        "ALTER ",
        "TRUNCATE ",
        "REPLACE ",
        "CREATE ",
    )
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


def extract_wave3_from_mysql(env_path: Path, provider_id: int) -> dict[str, list[dict[str, Any]]]:
    """Extrai todas as entidades da Onda 3 do rp_pro_db (somente leitura, provider_id=2)."""
    cfg = load_dotenv_file(env_path)
    pid = int(provider_id)

    queries: dict[str, str] = {
        "occur_main_status": """
            SELECT JSON_OBJECT(
                'id', id,
                'name', name,
                'module_type', module_type,
                'status', status,
                'color', color,
                'description', description,
                'sort_order', sort_order
            )
            FROM occur_main_status
            ORDER BY id ASC
        """,
        "occur_segments": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'name', name,
                'status', status
            )
            FROM occur_segments
            WHERE provider_id = {pid} OR provider_id IS NULL
            ORDER BY id ASC
        """,
        "occur_channels": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'name', name,
                'status', status
            )
            FROM occur_channels
            WHERE provider_id = {pid} OR provider_id IS NULL
            ORDER BY id ASC
        """,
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
        "ticket_evidence_classifications": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'name', name,
                'color', color,
                'icon', icon,
                'sort_order', sort_order,
                'is_active', is_active,
                'created_at', DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at), '%Y-%m-%d %H:%i:%s')
            )
            FROM ticket_evidence_classifications
            WHERE provider_id = {pid}
            ORDER BY sort_order ASC, id ASC
        """,
        "tickets": f"""
            SELECT JSON_OBJECT(
                'id', t.id,
                'provider_id', t.provider_id,
                'protocol', t.protocol,
                'access_code', t.access_code,
                'main_status', t.main_status,
                'status', t.status,
                'stage_key', t.stage_key,
                'priority_key', t.priority_key,
                'priority_id', t.priority_id,
                'segment_id', t.segment_id,
                'channel_id', t.channel_id,
                'customer_id', t.customer_id,
                'customer_person_id', t.customer_person_id,
                'requester_id', t.requester_id,
                'requester_person_id', t.requester_person_id,
                'requester_name', t.requester_name,
                'analyst_name', t.analyst_name,
                'tech_id', t.tech_id,
                'pop_contract_id', t.pop_contract_id,
                'pop_local_id', t.pop_local_id,
                'pop_local2_id', t.pop_local2_id,
                'facility_type_id', t.facility_type_id,
                'equipment_id', t.equipment_id,
                'equipment_host_name', eq.host_name,
                'interface_label', t.interface_label,
                'local_address', t.local_address,
                'local_city_id', t.local_city_id,
                'local_city', COALESCE(NULLIF(TRIM(t.local_city), ''), NULLIF(TRIM(c.city), '')),
                'local_uf', COALESCE(NULLIF(TRIM(t.local_uf), ''), NULLIF(TRIM(c.state), '')),
                'local_gps', t.local_gps,
                'local_gps_latitude', t.local_gps_latitude,
                'local_gps_longitude', t.local_gps_longitude,
                'contact_reason', t.contact_reason,
                'operator_description', t.operator_description,
                'operator_description_raw', t.operator_description_raw,
                'operator_description_imported', t.operator_description_imported,
                'note', t.note,
                'note_imported', t.note_imported,
                'operator_protocol', t.operator_protocol,
                'operator_protocol_atrix', t.operator_protocol_atrix,
                'operator_protocol_bdesk', t.operator_protocol_bdesk,
                'operator_protocol_ta', t.operator_protocol_ta,
                'operator_protocol_eve', t.operator_protocol_eve,
                'operator_protocol_arco', t.operator_protocol_arco,
                'operator_protocol_tks', t.operator_protocol_tks,
                'operator_protocol_ot', t.operator_protocol_ot,
                'operator_protocol_ofs', t.operator_protocol_ofs,
                'sgp_protocol', t.sgp_protocol,
                'rfo_reason', t.rfo_reason,
                'rfo_cause', t.rfo_cause,
                'rfo_tasks', t.rfo_tasks,
                'rfo_date_start', DATE_FORMAT(t.rfo_date_start, '%Y-%m-%d %H:%i:%s'),
                'rfo_date_end', DATE_FORMAT(t.rfo_date_end, '%Y-%m-%d %H:%i:%s'),
                'rfo_date_validated', DATE_FORMAT(t.rfo_date_validated, '%Y-%m-%d %H:%i:%s'),
                'closing_description', t.closing_description,
                'closing_date', DATE_FORMAT(t.closing_date, '%Y-%m-%d %H:%i:%s'),
                'solved_date', DATE_FORMAT(t.solved_date, '%Y-%m-%d %H:%i:%s'),
                'main_closing_date', DATE_FORMAT(t.main_closing_date, '%Y-%m-%d %H:%i:%s'),
                'agenda_date', DATE_FORMAT(t.agenda_date, '%Y-%m-%d %H:%i:%s'),
                'created_user', t.created_user,
                'created_by_name', COALESCE(
                    NULLIF(TRIM(p.profile_name), ''),
                    NULLIF(TRIM(p.name), ''),
                    NULLIF(TRIM(u.name), ''),
                    NULLIF(TRIM(t.analyst_name), '')
                ),
                'uuid', t.uuid,
                'created_at', DATE_FORMAT(COALESCE(t.created_date, t.created_at), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(t.updated_at, t.modified_date, t.created_date, t.created_at), '%Y-%m-%d %H:%i:%s')
            )
            FROM tickets t
            LEFT JOIN occur_cities c ON c.id = t.local_city_id
            LEFT JOIN occur_pop_points_equipments eq ON eq.id = t.equipment_id
            LEFT JOIN users u ON u.id = t.created_user
            LEFT JOIN persons p ON p.id = u.person_id
            WHERE t.provider_id = {pid}
            ORDER BY t.id ASC
        """,
        "occur_add_protocols": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'occur_id', occur_id,
                'protocol_type', protocol_type,
                'protocol_number', protocol_number,
                'created_at', DATE_FORMAT(COALESCE(created_at, created_date), '%Y-%m-%d %H:%i:%s')
            )
            FROM occur_add_protocols
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "field_services": f"""
            SELECT JSON_OBJECT(
                'id', fs.id,
                'provider_id', fs.provider_id,
                'ticket_id', fs.ticket_id,
                'protocol', fs.protocol,
                'access_code', fs.access_code,
                'title', fs.title,
                'description', fs.description,
                'operator_description', fs.operator_description,
                'contact_reason', fs.contact_reason,
                'main_status', fs.main_status,
                'status', fs.status,
                'stage_key', fs.stage_key,
                'priority_key', fs.priority_key,
                'priority_id', fs.priority_id,
                'segment_id', fs.segment_id,
                'tech_id', fs.tech_id,
                'stock_department_id', fs.stock_department_id,
                'local_address', fs.local_address,
                'local_city_id', fs.local_city_id,
                'local_city', COALESCE(NULLIF(TRIM(fs.local_city), ''), NULLIF(TRIM(c.city), '')),
                'local_uf', COALESCE(NULLIF(TRIM(fs.local_uf), ''), NULLIF(TRIM(c.state), '')),
                'is_bulk', fs.is_bulk,
                'tech_mobilize_date', DATE_FORMAT(COALESCE(fs.tech_mobilize_date, fs.mobilize_worker_date, fs.created_date, fs.created_at), '%Y-%m-%d %H:%i:%s'),
                'tech_move_date', DATE_FORMAT(fs.tech_move_date, '%Y-%m-%d %H:%i:%s'),
                'tech_work_date', DATE_FORMAT(fs.tech_work_date, '%Y-%m-%d %H:%i:%s'),
                'closing_date', DATE_FORMAT(COALESCE(fs.closing_date, fs.solved_date, fs.main_closing_date), '%Y-%m-%d %H:%i:%s'),
                'cancel_date', DATE_FORMAT(fs.cancel_date, '%Y-%m-%d %H:%i:%s'),
                'cancel_reason', fs.cancel_reason,
                'rfo_reason', fs.rfo_reason,
                'closing_description', fs.closing_description,
                'note', fs.note,
                'uuid', fs.uuid,
                'created_at', DATE_FORMAT(COALESCE(fs.created_date, fs.created_at), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(fs.updated_at, fs.modified_date, fs.created_date, fs.created_at), '%Y-%m-%d %H:%i:%s')
            )
            FROM field_services fs
            LEFT JOIN occur_cities c ON c.id = fs.local_city_id
            WHERE fs.provider_id = {pid}
            ORDER BY fs.id ASC
        """,
        "occur_workers": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'occur_id', occur_id,
                'worker_id', worker_id,
                'worker_main', worker_main,
                'route_start', route_start,
                'route_end', route_end,
                'route_final', route_final,
                'route_amount', route_amount,
                'whatsapp_send_date', DATE_FORMAT(whatsapp_send_date, '%Y-%m-%d %H:%i:%s'),
                'worker_account_reg_id', worker_account_reg_id,
                'worker_account_note', worker_account_note,
                'provider_id', provider_id
            )
            FROM occur_workers
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "tasks": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'protocol', protocol,
                'access_code', access_code,
                'title', title,
                'description', description,
                'note', note,
                'main_status', main_status,
                'status', status,
                'stage_key', stage_key,
                'priority_key', priority_key,
                'priority_id', priority_id,
                'owner_id', owner_id,
                'responsible_id', responsible_id,
                'requester_id', requester_id,
                'created_user', created_user,
                'from_type', from_type,
                'from_id', from_id,
                'from_protocol', from_protocol,
                'agenda_date', DATE_FORMAT(agenda_date, '%Y-%m-%d %H:%i:%s'),
                'sla', DATE_FORMAT(sla, '%Y-%m-%d %H:%i:%s'),
                'closing_date', DATE_FORMAT(COALESCE(closing_date, main_closing_date), '%Y-%m-%d %H:%i:%s'),
                'uuid', uuid,
                'created_at', DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at), '%Y-%m-%d %H:%i:%s')
            )
            FROM tasks
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "occur_ticket_res_services": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'ticket_id', ticket_id,
                'provider_id', provider_id,
                'service_id', service_id,
                'worker_id', worker_id,
                'service_code', service_code,
                'service_description', service_description,
                'service_quantity', service_quantity,
                'is_cable_launch', is_cable_launch,
                'service_company_price', service_company_price,
                'service_worker_price', service_worker_price,
                'add_worker', add_worker,
                'created_at', DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at), '%Y-%m-%d %H:%i:%s')
            )
            FROM occur_ticket_res_services
            WHERE provider_id = {pid}
            ORDER BY id ASC
        """,
        "ticket_timeline": f"""
            SELECT JSON_OBJECT(
                'id', tt.id,
                'occur_id', tt.occur_id,
                'description', tt.description,
                'changes_payload', tt.changes_payload,
                'created_date', DATE_FORMAT(tt.created_date, '%Y-%m-%d %H:%i:%s'),
                'who_name', tt.who_name,
                'who_type', tt.who_type,
                'from_type', tt.from_type,
                'files', tt.files,
                'tags', tt.tags,
                'provider_id', tt.provider_id,
                'uuid', tt.uuid
            )
            FROM ticket_timeline tt
            INNER JOIN tickets t ON t.id = tt.occur_id
            WHERE t.provider_id = {pid}
            ORDER BY tt.id ASC
        """,
        "field_service_timeline": f"""
            SELECT JSON_OBJECT(
                'id', fst.id,
                'field_service_id', fst.field_service_id,
                'provider_id', fst.provider_id,
                'created_user', fst.created_user,
                'worker_id', fst.worker_id,
                'who_name', COALESCE(
                    NULLIF(TRIM(fst.who_name), ''),
                    NULLIF(TRIM(p.profile_name), ''),
                    NULLIF(TRIM(p.name), ''),
                    NULLIF(TRIM(u.name), '')
                ),
                'who_type', fst.who_type,
                'from_type', fst.from_type,
                'message_type', fst.message_type,
                'description', fst.description,
                'files', fst.files,
                'is_internal', fst.is_internal,
                'tags', fst.tags,
                'created_at', DATE_FORMAT(fst.created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(fst.updated_at, fst.created_at), '%Y-%m-%d %H:%i:%s'),
                'uuid', fst.uuid
            )
            FROM field_service_timeline fst
            LEFT JOIN users u ON u.id = fst.created_user
            LEFT JOIN persons p ON p.id = u.person_id
            WHERE fst.provider_id = {pid}
            ORDER BY fst.id ASC
        """,
        "task_timeline": f"""
            SELECT JSON_OBJECT(
                'id', tt.id,
                'task_id', tt.task_id,
                'provider_id', tt.provider_id,
                'created_user', tt.created_user,
                'user_id', tt.user_id,
                'worker_id', tt.worker_id,
                'who_name', COALESCE(
                    NULLIF(TRIM(tt.who_name), ''),
                    NULLIF(TRIM(p.profile_name), ''),
                    NULLIF(TRIM(p.name), ''),
                    NULLIF(TRIM(u.name), '')
                ),
                'who_type', tt.who_type,
                'from_type', tt.from_type,
                'message_type', tt.message_type,
                'description', tt.description,
                'files', tt.files,
                'is_internal', tt.is_internal,
                'created_at', DATE_FORMAT(tt.created_at, '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(tt.updated_at, tt.created_at), '%Y-%m-%d %H:%i:%s'),
                'uuid', tt.uuid
            )
            FROM task_timeline tt
            LEFT JOIN users u ON u.id = COALESCE(tt.created_user, tt.user_id)
            LEFT JOIN persons p ON p.id = u.person_id
            WHERE tt.provider_id = {pid}
            ORDER BY tt.id ASC
        """,
        "attachments": f"""
            SELECT JSON_OBJECT(
                'id', id,
                'provider_id', provider_id,
                'from_name', from_name,
                'from_id', from_id,
                'file_name', file_name,
                'file_url', file_url,
                'thumb_url', thumb_url,
                'file_mime', file_mime,
                'file_size', file_size,
                'created_date', DATE_FORMAT(COALESCE(created_date, created_at), '%Y-%m-%d %H:%i:%s'),
                'created_at', DATE_FORMAT(COALESCE(created_at, created_date), '%Y-%m-%d %H:%i:%s'),
                'updated_at', DATE_FORMAT(COALESCE(updated_at, created_at, created_date), '%Y-%m-%d %H:%i:%s'),
                'uuid', uuid,
                'entity_type', entity_type,
                'entity_uuid', entity_uuid,
                'module_key', module_key,
                'context_id', context_id,
                'checksum_sha256', checksum_sha256,
                'storage_backend', storage_backend
            )
            FROM attachments
            WHERE provider_id = {pid}
              AND from_name IN ('tickets', 'ticket-message')
            ORDER BY id ASC
        """,
    }

    extracted: dict[str, list[dict[str, Any]]] = {}
    for key, sql in queries.items():
        extracted[key] = mysql_query_json_rows(cfg, sql)
    return extracted


def filter_ticket_linked_attachments(extracted: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Mantém apenas anexos vinculados a Chamados reais (tickets / ticket-message), excluindo órfãos e whatsapp."""
    ticket_ids = {int(t["id"]) for t in extracted.get("tickets", []) if t.get("id") is not None}
    ticket_protos = {
        str(t["protocol"]).strip().upper()
        for t in extracted.get("tickets", [])
        if t.get("protocol")
    }
    tt_ticket_ids = {
        int(tt["id"])
        for tt in extracted.get("ticket_timeline", [])
        if tt.get("id") is not None
        and tt.get("occur_id") is not None
        and int(tt["occur_id"]) in ticket_ids
    }
    fs_ticket_map = {
        int(fs["id"]): int(fs["ticket_id"])
        for fs in extracted.get("field_services", [])
        if fs.get("id") is not None
        and fs.get("ticket_id") is not None
        and int(fs["ticket_id"]) in ticket_ids
    }
    fs_protos = {
        str(fs["protocol"]).strip().upper()
        for fs in extracted.get("field_services", [])
        if fs.get("protocol")
        and fs.get("ticket_id") is not None
        and int(fs["ticket_id"]) in ticket_ids
    }
    fst_ticket_ids = {
        int(fst["id"])
        for fst in extracted.get("field_service_timeline", [])
        if fst.get("id") is not None
        and fst.get("field_service_id") is not None
        and int(fst["field_service_id"]) in fs_ticket_map
    }
    proto_re = re.compile(r"/((?:CH|AC)\d{10,14})/", re.IGNORECASE)
    valid_protos = ticket_protos | fs_protos

    filtered: list[dict[str, Any]] = []
    for att in extracted.get("attachments", []):
        fn = str(att.get("from_name") or "").strip()
        if fn not in ("tickets", "ticket-message"):
            continue
        fid = int(att["from_id"]) if att.get("from_id") is not None else -1
        ctx_raw = str(att.get("context_id") or "").strip().upper()
        matched = False
        if fn == "tickets":
            matched = (bool(ctx_raw) and ctx_raw in ticket_protos) or (fid in ticket_ids)
        elif fn == "ticket-message":
            if fid in tt_ticket_ids or fid in fst_ticket_ids:
                matched = True
            else:
                m = proto_re.search(str(att.get("file_url") or ""))
                if m and m.group(1).upper() in valid_protos:
                    matched = True
        if matched:
            filtered.append(att)
    return filtered


# =============================================================================
# 2. Resolução e Cópia Física de Anexos no Host (para o Cofre ARQ-XXXX)
# =============================================================================
def resolve_source_file_path(repo_dir: str, file_url: str | None) -> str | None:
    """Resolve caminho físico de anexo legado tentando os 4 caminhos em ordem."""
    if not file_url:
        return None
    rel = str(file_url).strip().lstrip("/")
    if not rel:
        return None
    candidates = [
        os.path.join(repo_dir, rel),
        os.path.join(repo_dir, "attachments", rel),
        os.path.join(repo_dir, rel.removeprefix("storage/")),
        os.path.join(repo_dir, rel.removeprefix("storage/attachments/")),
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return None


def compute_sha256_and_size(file_path: str) -> tuple[str, int]:
    """Calcula SHA-256 e tamanho real em bytes de um arquivo físico."""
    hasher = hashlib.sha256()
    total_size = 0
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
            total_size += len(chunk)
    return hasher.hexdigest(), total_size


def _safe_ext(file_name: str | None, src_path: str) -> str:
    raw = Path(file_name or "").suffix.lower() or Path(src_path).suffix.lower()
    if not raw:
        return ""
    cleaned = re.sub(r"[^a-z0-9.]", "", raw)
    if not cleaned.startswith("."):
        return ""
    return cleaned[:16]


def _ensure_dir_with_perms(dir_path: Path, root_stop: Path) -> None:
    """Cria diretórios pai garantindo permissão 0755 para leitura pelo usuário 10001."""
    to_chmod: list[Path] = []
    cur = dir_path
    while cur != root_stop and cur != cur.parent:
        if not cur.exists():
            to_chmod.append(cur)
        cur = cur.parent
    dir_path.mkdir(parents=True, exist_ok=True)
    for d in reversed(to_chmod):
        os.chmod(d, 0o755)
    os.chmod(dir_path, 0o755)


def prepare_and_copy_attachments(
    attachments: list[dict[str, Any]],
    *,
    source_repo_dir: str,
    uploads_dir: str | None,
    workspace_id_or_slug: str,
    apply_copy: bool,
) -> dict[str, Any]:
    """Resolve anexos no disco, calcula SHA-256 real e copia em --apply se ausente no destino."""
    resolved_rows: list[dict[str, Any]] = []
    host_warnings: list[str] = []

    by_source_stats: dict[str, dict[str, int]] = {}
    total_found = 0
    total_missing = 0
    copied = 0
    already_present = 0
    unique_sha256: set[str] = set()

    uploads_root = Path(uploads_dir) if uploads_dir else None

    for att in attachments:
        att_id = int(att["id"])
        from_name = str(att.get("from_name") or "").strip()
        from_stats = by_source_stats.setdefault(
            from_name, {"total": 0, "found": 0, "missing": 0}
        )
        from_stats["total"] += 1

        src_path = resolve_source_file_path(source_repo_dir, att.get("file_url"))
        if not src_path:
            total_missing += 1
            from_stats["missing"] += 1
            host_warnings.append(
                f"Arquivo ausente no disco (attachment id={att_id}, from_name={from_name}, "
                f"from_id={att.get('from_id')}, file_url={att.get('file_url')})."
            )
            continue

        sha256_hex, real_size = compute_sha256_and_size(src_path)
        ext = _safe_ext(att.get("file_name"), src_path)
        storage_path = f"legacy-wave3/{workspace_id_or_slug}/{sha256_hex[:2]}/{sha256_hex}{ext}"

        total_found += 1
        from_stats["found"] += 1
        unique_sha256.add(sha256_hex)

        if apply_copy and uploads_root is not None:
            dest_path = uploads_root / storage_path
            if dest_path.is_file():
                already_present += 1
            else:
                _ensure_dir_with_perms(dest_path.parent, uploads_root)
                shutil.copy2(src_path, dest_path)
                os.chmod(dest_path, 0o644)
                copied += 1

        enriched = dict(att)
        enriched["resolved_sha256"] = sha256_hex
        enriched["resolved_size"] = real_size
        enriched["resolved_storage_path"] = storage_path
        resolved_rows.append(enriched)

    return {
        "resolved": resolved_rows,
        "warnings": host_warnings,
        "summary": {
            "total": len(attachments),
            "found": total_found,
            "missing": total_missing,
            "unique_sha256": len(unique_sha256),
            "copied": copied,
            "already_present": already_present,
            "by_from_name": by_source_stats,
        },
    }


def resolve_workspace_id_from_postgres(env_name: str, workspace_slug: str) -> str:
    """Consulta apenas o UUID do workspace no PostgreSQL alvo (read-only)."""
    container = CONTAINER_BY_ENV[env_name]
    probe_code = (
        "import asyncio, json, os, sys, asyncpg\n"
        "async def main():\n"
        "    url = os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://')\n"
        "    conn = await asyncpg.connect(url)\n"
        "    try:\n"
        "        row = await conn.fetchrow('SELECT id FROM workspaces WHERE slug = $1', sys.argv[1])\n"
        "        if row is None:\n"
        "            print(json.dumps({'ok': False, 'error': f\"Workspace '{sys.argv[1]}' não encontrado.\"}))\n"
        "            raise SystemExit(2)\n"
        "        print(json.dumps({'ok': True, 'workspace_id': str(row['id'])}))\n"
        "    finally:\n"
        "        await conn.close()\n"
        "asyncio.run(main())\n"
    )
    res = subprocess.run(
        ["docker", "exec", "-i", container, "python3", "-c", probe_code, workspace_slug],
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    if res.returncode != 0:
        if lines:
            try:
                payload = json.loads(lines[-1])
                if isinstance(payload, dict) and payload.get("error"):
                    raise RuntimeError(payload["error"])
            except json.JSONDecodeError:
                pass
        raise RuntimeError(
            f"Erro ao resolver workspace_id em '{container}': {res.stderr.strip() or res.stdout.strip()}"
        )
    return json.loads(lines[-1])["workspace_id"]


# =============================================================================
# 3. Loader assíncrono executado dentro do container API (asyncpg nativo)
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


def parse_json_obj(val):
    if val is None:
        return {}
    if isinstance(val, dict):
        return dict(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return {}
        try:
            parsed = json.loads(s)
            return dict(parsed) if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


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
        "workspace_members",
        "users",
        "pessoas_persons",
        "suprimentos_depots",
        "suprimentos_services",
        "tickets_segments",
        "tickets_channels",
        "tickets_pop_points",
        "tickets_items",
        "tickets_field_occurs",
        "tickets_backoffice_tasks",
        "tickets_timeline_events",
        "tickets_evidence_classifications",
        "tickets_applied_services",
        "stored_files",
        "storage_file_module_links",
    }
    rows = await conn.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    )
    existing_tables = {r["table_name"] for r in rows}
    missing_tables = sorted(required_tables - existing_tables)
    if missing_tables:
        raise RuntimeError(
            f"Migration 0116_consolidate_wave1_wave3_remove_redundancies não aplicada no ambiente '{env_name}'. "
            f"Tabelas ausentes: {', '.join(missing_tables)}"
        )

    required_cols_by_table = {
        "tickets_items": (
            "legacy_id",
            "legacy_uuid",
            "access_code",
            "pop_a_point_id",
            "pop_b_point_id",
            "gps_lat",
            "gps_lng",
            "rfo_reason",
            "rfo_cause",
            "rfo_tasks",
            "rfo_date_start",
            "rfo_date_end",
            "rfo_date_validated",
            "closing_description",
        ),
        "tickets_evidence_classifications": (
            "legacy_id",
            "name",
            "color",
            "icon",
            "sort_order",
            "is_active",
        ),
        "tickets_field_occurs": (
            "legacy_id",
            "legacy_uuid",
            "access_code",
            "worker_allocations",
        ),
        "tickets_backoffice_tasks": (
            "legacy_id",
            "legacy_uuid",
        ),
        "tickets_timeline_events": (
            "legacy_id",
            "legacy_source",
            "field_occur_id",
            "task_id",
            "is_internal",
            "evidence_classification_id",
        ),
        "tickets_applied_services": (
            "legacy_id",
            "ticket_id",
            "service_id",
            "technician_person_id",
            "service_code",
            "service_description",
            "quantity",
            "company_price",
            "worker_price",
            "is_cable_launch",
            "add_worker",
        ),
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
                f"Migration 0115_add_wave3_tickets_rdo_services_and_legacy incompleta em '{env_name}': "
                f"colunas ausentes em {tbl}: {', '.join(missing_cols)}"
            )


async def run_load():
    database_url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(database_url)
    warnings = list(ARGS.get("host_warnings") or [])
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
            # Mapas auxiliares globais
            # -----------------------------------------------------------------
            owner_row = await conn.fetchrow(
                """
                SELECT wm.user_id, wm.role
                FROM workspace_members wm
                INNER JOIN users u ON u.id = wm.user_id
                WHERE wm.workspace_id = $1 AND u.is_active = TRUE
                ORDER BY CASE UPPER(wm.role) WHEN 'OWNER' THEN 0 WHEN 'ADMIN' THEN 1 ELSE 2 END,
                         wm.created_at ASC
                LIMIT 1
                """,
                ws_id,
            )
            if owner_row is None:
                owner_row = await conn.fetchrow(
                    """
                    SELECT wm.user_id, wm.role
                    FROM workspace_members wm
                    WHERE wm.workspace_id = $1
                    ORDER BY CASE UPPER(wm.role) WHEN 'OWNER' THEN 0 WHEN 'ADMIN' THEN 1 ELSE 2 END,
                             wm.created_at ASC
                    LIMIT 1
                    """,
                    ws_id,
                )
            if owner_row is None:
                raise RuntimeError(
                    f"Nenhum membro encontrado em workspace_members para workspace '{ARGS['workspace_slug']}'."
                )
            uploaded_by_user_id = owner_row["user_id"]

            person_rows = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT id, legacy_id, name, profile_name FROM pessoas_persons WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            person_by_id = {r["id"]: r for r in person_rows}
            person_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in person_rows
                if r.get("legacy_id") is not None
            }
            person_db3 = None
            for pr in person_rows:
                nm = norm_upper(pr.get("name")) or ""
                pnm = norm_upper(pr.get("profile_name")) or ""
                if "DB3" in nm or "DB3" in pnm:
                    person_db3 = pr
                    break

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
                if req_int in person_by_legacy_id:
                    return person_by_legacy_id[req_int]
                return None

            src_worker_by_id = {int(w["id"]): w for w in PAYLOAD["workers"]}

            def resolve_worker_person_id(legacy_worker_id):
                if legacy_worker_id is None:
                    return None
                wid = int(legacy_worker_id)
                src_w = src_worker_by_id.get(wid)
                if src_w and src_w.get("person_id") is not None:
                    p_pg = person_by_legacy_id.get(int(src_w["person_id"]))
                    if p_pg:
                        return p_pg["id"]
                return None

            pop_point_rows = await conn.fetch(
                "SELECT id, legacy_id FROM tickets_pop_points WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            )
            pop_point_by_legacy_id = {int(r["legacy_id"]): r["id"] for r in pop_point_rows}

            depot_rows = await conn.fetch(
                "SELECT id, legacy_id FROM suprimentos_depots WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            )
            depot_by_legacy_id = {int(r["legacy_id"]): r["id"] for r in depot_rows}

            service_rows = await conn.fetch(
                "SELECT id, legacy_id FROM suprimentos_services WHERE workspace_id = $1 AND legacy_id IS NOT NULL",
                ws_id,
            )
            service_by_legacy_id = {int(r["legacy_id"]): r["id"] for r in service_rows}

            # -----------------------------------------------------------------
            # 0. Sync/Match de Segmentos e Canais (tickets_segments / tickets_channels)
            # -----------------------------------------------------------------
            existing_segments = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_segments WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            seg_by_name = {norm_upper(r["name"]): r for r in existing_segments if norm_upper(r.get("name"))}
            seg_by_code = {norm_upper(r["code"]): r for r in existing_segments if norm_upper(r.get("code"))}
            segment_map = {}  # legacy segment_id -> pg uuid

            used_segment_ids = {
                int(t["segment_id"]) for t in PAYLOAD["tickets"] if t.get("segment_id") is not None
            } | {
                int(fs["segment_id"]) for fs in PAYLOAD["field_services"] if fs.get("segment_id") is not None
            }
            for src in PAYLOAD["occur_segments"]:
                src_id = int(src["id"])
                name_val = norm_str(src.get("name"), 140)
                name_u = norm_upper(name_val)
                code_leg = f"SEG-LEG-{src_id}"
                match = seg_by_name.get(name_u) or seg_by_code.get(code_leg)
                if match is not None:
                    segment_map[src_id] = match["id"]
                elif src_id in used_segment_ids and name_val:
                    cat_type = "B2B"
                    if "FTTH" in (name_u or "") or "GPON" in (name_u or ""):
                        cat_type = "FTTH"
                    elif "LD" in (name_u or "") or "METRO" in (name_u or ""):
                        cat_type = "BACKBONE"
                    new_seg_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO tickets_segments (
                            id, workspace_id, code, name, category_type,
                            sla_hours, is_active, description, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                        """,
                        new_seg_id,
                        ws_id,
                        code_leg,
                        name_val,
                        cat_type,
                        8,
                        bool(src.get("status") if src.get("status") is not None else 1),
                        None,
                        now_utc,
                        now_utc,
                    )
                    seg_row = {"id": new_seg_id, "code": code_leg, "name": name_val}
                    seg_by_name[name_u] = seg_row
                    seg_by_code[code_leg] = seg_row
                    segment_map[src_id] = new_seg_id

            existing_channels = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_channels WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            ch_by_name = {norm_upper(r["name"]): r for r in existing_channels if norm_upper(r.get("name"))}
            ch_by_code = {norm_upper(r["code"]): r for r in existing_channels if norm_upper(r.get("code"))}
            channel_map = {}  # legacy channel_id -> pg uuid

            used_channel_ids = {
                int(t["channel_id"]) for t in PAYLOAD["tickets"] if t.get("channel_id") is not None
            }
            CHANNEL_ALIASES = {
                "WHATSAPP": "CH-WHATSAPP",
                "TELEFONE": "CH-0800",
            }
            for src in PAYLOAD["occur_channels"]:
                src_id = int(src["id"])
                name_val = norm_str(src.get("name"), 120)
                name_u = norm_upper(name_val)
                code_leg = f"CH-LEG-{src_id}"
                alias_code = CHANNEL_ALIASES.get(name_u or "")
                match = (
                    ch_by_name.get(name_u)
                    or ch_by_code.get(code_leg)
                    or (ch_by_code.get(alias_code) if alias_code else None)
                )
                if match is not None:
                    channel_map[src_id] = match["id"]
                elif src_id in used_channel_ids and name_val:
                    new_ch_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO tickets_channels (
                            id, workspace_id, code, name, default_sla_hours,
                            is_active, description, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                        """,
                        new_ch_id,
                        ws_id,
                        code_leg,
                        name_val,
                        8,
                        bool(src.get("status") if src.get("status") is not None else 1),
                        None,
                        now_utc,
                        now_utc,
                    )
                    ch_row = {"id": new_ch_id, "code": code_leg, "name": name_val}
                    ch_by_name[name_u] = ch_row
                    ch_by_code[code_leg] = ch_row
                    channel_map[src_id] = new_ch_id

            # -----------------------------------------------------------------
            # 1. ticket_evidence_classifications -> tickets_evidence_classifications
            # -----------------------------------------------------------------
            st_ec = StatCounter(
                "tickets_evidence_classifications",
                len(PAYLOAD["ticket_evidence_classifications"]),
            )
            existing_ecs = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_evidence_classifications WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            ec_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_ecs
                if r.get("legacy_id") is not None
            }
            ec_by_name = {
                norm_upper(r["name"]): r
                for r in existing_ecs
                if norm_upper(r.get("name"))
            }

            for src in PAYLOAD["ticket_evidence_classifications"]:
                src_id = int(src["id"])
                name_val = norm_str(src.get("name"), 100) or f"Classificação {src_id}"
                name_u = norm_upper(name_val, 100)
                color_val = norm_str(src.get("color"), 24) or "#06064D"
                icon_val = norm_str(src.get("icon"), 50)
                sort_val = int(src.get("sort_order") or 0)
                active_val = bool(src.get("is_active") if src.get("is_active") is not None else 1)

                match = ec_by_legacy_id.get(src_id)
                if match is None and name_u:
                    cand = ec_by_name.get(name_u)
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("icon")) and icon_val:
                        updates["icon"] = icon_val
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_evidence_classifications SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_ec.updated += 1
                    else:
                        st_ec.preserved += 1
                else:
                    new_id = uuid.uuid4()
                    created_dt = parse_dt(src.get("created_at")) or now_utc
                    updated_dt = parse_dt(src.get("updated_at")) or created_dt
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "name": name_val,
                        "color": color_val,
                        "icon": icon_val,
                        "sort_order": sort_val,
                        "is_active": active_val,
                        "legacy_id": src_id,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO tickets_evidence_classifications ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    ec_by_legacy_id[src_id] = new_row
                    if name_u:
                        ec_by_name[name_u] = new_row
                    st_ec.inserted += 1

            stats.append(st_ec.as_dict())

            # -----------------------------------------------------------------
            # 2. tickets + occur_add_protocols -> tickets_items
            # -----------------------------------------------------------------
            ticket_ids_set = {int(t["id"]) for t in PAYLOAD["tickets"]}
            fs_ticket_by_fs_id = {
                int(fs["id"]): int(fs["ticket_id"])
                for fs in PAYLOAD["field_services"]
                if fs.get("ticket_id") is not None and int(fs["ticket_id"]) in ticket_ids_set
            }
            add_protocols_by_ticket_id = {}
            for ap in PAYLOAD["occur_add_protocols"]:
                occ_id = int(ap["occur_id"])
                target_tid = occ_id if occ_id in ticket_ids_set else fs_ticket_by_fs_id.get(occ_id)
                if target_tid is None:
                    continue
                p_type = norm_str(ap.get("protocol_type"), 50)
                p_num = norm_str(ap.get("protocol_number"), 100)
                if not p_num:
                    continue
                add_protocols_by_ticket_id.setdefault(target_tid, []).append(
                    {
                        "id": int(ap["id"]),
                        "type": p_type or "OUTRO",
                        "number": p_num,
                    }
                )

            st_tickets = StatCounter("tickets_items", len(PAYLOAD["tickets"]))
            existing_tickets = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_items WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            tkt_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_tickets
                if r.get("legacy_id") is not None
            }
            tkt_by_protocol = {
                norm_upper(r["protocol"]): r
                for r in existing_tickets
                if norm_upper(r.get("protocol"))
            }

            ticket_map = {}  # legacy ticket id -> pg uuid
            ticket_proto_map = {}  # legacy ticket id -> protocol str
            ticket_uuid_by_proto = {
                norm_upper(r["protocol"]): (r["id"], r["protocol"])
                for r in existing_tickets
                if norm_upper(r.get("protocol"))
            }

            FACILITY_TYPE_MAP = {
                1: "BACKBONE",
                2: "B2B",
                3: "POP",
                4: "FTTH",
            }
            PRIORITY_ID_MAP = {1: "LOW", 2: "NORMAL", 3: "HIGH", 4: "CRITICAL"}

            for src in PAYLOAD["tickets"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                protocol = norm_str(src.get("protocol"), 40) or f"CH-LEG-{src_id}"
                access_code = norm_str(src.get("access_code"), 32)

                title = (
                    norm_str(src.get("contact_reason"), 220)
                    or norm_str(src.get("operator_description"), 220)
                    or f"Chamado {protocol}"
                )
                description = (
                    norm_str(src.get("operator_description"))
                    or norm_str(src.get("operator_description_raw"))
                    or norm_str(src.get("operator_description_imported"))
                )

                main_status = int(src["main_status"]) if src.get("main_status") is not None else 1
                if main_status == 2:
                    tkt_status = "CLOSED"
                elif main_status == 5:
                    tkt_status = "IN_PROGRESS"
                else:
                    tkt_status = "OPEN"

                prio_raw = norm_upper(src.get("priority_key"), 20)
                if prio_raw in ("LOW", "NORMAL", "HIGH", "CRITICAL"):
                    priority = prio_raw
                else:
                    priority = PRIORITY_ID_MAP.get(int(src.get("priority_id") or 2), "NORMAL")

                segment_id = (
                    segment_map.get(int(src["segment_id"]))
                    if src.get("segment_id") is not None
                    else None
                )
                channel_id = (
                    channel_map.get(int(src["channel_id"]))
                    if src.get("channel_id") is not None
                    else None
                )

                cust_src_id = None
                if src.get("customer_person_id") is not None and int(src["customer_person_id"]) > 0:
                    cust_src_id = int(src["customer_person_id"])
                elif src.get("customer_id") is not None and int(src["customer_id"]) > 0:
                    cust_src_id = int(src["customer_id"])
                customer_person_id = (
                    person_by_legacy_id[cust_src_id]["id"]
                    if cust_src_id is not None and cust_src_id in person_by_legacy_id
                    else None
                )

                requester_person_id = None
                if src.get("requester_person_id") is not None and int(src["requester_person_id"]) > 0:
                    rpid = int(src["requester_person_id"])
                    if rpid in person_by_legacy_id:
                        requester_person_id = person_by_legacy_id[rpid]["id"]
                if requester_person_id is None and src.get("requester_id") is not None:
                    req_p = resolve_requester_person(src.get("requester_id"))
                    if req_p is not None:
                        requester_person_id = req_p["id"]
                if requester_person_id is None:
                    if person_db3 is not None and src.get("requester_id") is not None:
                        requester_person_id = person_db3["id"]
                    else:
                        requester_person_id = customer_person_id

                assigned_person_id = resolve_worker_person_id(src.get("tech_id"))

                pop_a_point_id = (
                    pop_point_by_legacy_id.get(int(src["pop_local_id"]))
                    if src.get("pop_local_id") is not None and int(src["pop_local_id"]) > 0
                    else None
                )
                pop_b_point_id = (
                    pop_point_by_legacy_id.get(int(src["pop_local2_id"]))
                    if src.get("pop_local2_id") is not None and int(src["pop_local2_id"]) > 0
                    else None
                )

                gps_lat = norm_str(src.get("local_gps_latitude"), 35)
                gps_lng = norm_str(src.get("local_gps_longitude"), 35)
                if (not gps_lat or not gps_lng) and norm_str(src.get("local_gps")):
                    parts = [p.strip() for p in str(src["local_gps"]).split(",")]
                    if len(parts) == 2 and parts[0] and parts[1]:
                        gps_lat = gps_lat or parts[0][:35]
                        gps_lng = gps_lng or parts[1][:35]

                fac_id = src.get("facility_type_id")
                facility_type = (
                    FACILITY_TYPE_MAP.get(int(fac_id), str(int(fac_id)))
                    if fac_id is not None and int(fac_id) > 0
                    else None
                )
                equipment_label = norm_str(src.get("equipment_host_name"), 120)
                interface_label = norm_str(src.get("interface_label"), 80)

                city = norm_str(src.get("local_city"), 120)
                state = norm_upper(src.get("local_uf"), 10)
                address = norm_str(src.get("local_address"), 240)

                rfo_reason = norm_str(src.get("rfo_reason"))
                rfo_cause = norm_str(src.get("rfo_cause"))
                rfo_tasks = norm_str(src.get("rfo_tasks"))
                rfo_date_start = parse_dt(src.get("rfo_date_start"))
                rfo_date_end = parse_dt(src.get("rfo_date_end"))
                rfo_date_validated = parse_dt(src.get("rfo_date_validated"))
                closing_description = norm_str(src.get("closing_description"))
                closed_at = parse_dt(
                    src.get("closing_date") or src.get("solved_date") or src.get("main_closing_date")
                )
                created_by_name = norm_str(src.get("created_by_name"), 160)
                notes = norm_str(src.get("note")) or norm_str(src.get("note_imported"))

                ext_proto = {}
                for k in (
                    "operator_protocol",
                    "operator_protocol_atrix",
                    "operator_protocol_bdesk",
                    "operator_protocol_ta",
                    "operator_protocol_eve",
                    "operator_protocol_arco",
                    "operator_protocol_tks",
                    "operator_protocol_ot",
                    "operator_protocol_ofs",
                    "sgp_protocol",
                ):
                    v = norm_str(src.get(k), 120)
                    if v:
                        ext_proto[k] = v

                raw_add = add_protocols_by_ticket_id.get(src_id, [])
                if raw_add:
                    dedup_add = []
                    seen_add = set()
                    for item in raw_add:
                        key_pair = (item["type"].upper(), item["number"])
                        if key_pair not in seen_add:
                            seen_add.add(key_pair)
                            dedup_add.append(item)
                    ext_proto["additional_protocols"] = dedup_add

                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt

                match = tkt_by_legacy_id.get(src_id)
                if match is None:
                    cand = tkt_by_protocol.get(norm_upper(protocol))
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid

                    enrich_fields = {
                        "access_code": access_code,
                        "description": description,
                        "segment_id": segment_id,
                        "channel_id": channel_id,
                        "customer_person_id": customer_person_id,
                        "requester_person_id": requester_person_id,
                        "assigned_person_id": assigned_person_id,
                        "pop_a_point_id": pop_a_point_id,
                        "pop_b_point_id": pop_b_point_id,
                        "city": city,
                        "state": state,
                        "address": address,
                        "gps_lat": gps_lat,
                        "gps_lng": gps_lng,
                        "facility_type": facility_type,
                        "equipment_label": equipment_label,
                        "interface_label": interface_label,
                        "rfo_reason": rfo_reason,
                        "rfo_cause": rfo_cause,
                        "rfo_tasks": rfo_tasks,
                        "rfo_date_start": rfo_date_start,
                        "rfo_date_end": rfo_date_end,
                        "rfo_date_validated": rfo_date_validated,
                        "closing_description": closing_description,
                        "closed_at": closed_at,
                        "created_by_name": created_by_name,
                        "notes": notes,
                    }
                    for col, val in enrich_fields.items():
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    cur_ext = parse_json_obj(match.get("external_protocols"))
                    merged_ext = dict(cur_ext)
                    ext_changed = False
                    for ek, ev in ext_proto.items():
                        if ek == "additional_protocols":
                            cur_add = list(merged_ext.get("additional_protocols") or [])
                            seen_cur = {
                                (str(x.get("type") or "").upper(), str(x.get("number") or ""))
                                for x in cur_add
                                if isinstance(x, dict)
                            }
                            for item in ev:
                                kp = (item["type"].upper(), item["number"])
                                if kp not in seen_cur:
                                    seen_cur.add(kp)
                                    cur_add.append(item)
                                    ext_changed = True
                            if ext_changed:
                                merged_ext["additional_protocols"] = cur_add
                        elif is_empty_val(merged_ext.get(ek)) and not is_empty_val(ev):
                            merged_ext[ek] = ev
                            ext_changed = True

                    if ext_changed:
                        updates["external_protocols"] = json.dumps(merged_ext, ensure_ascii=False)

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_items SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_tickets.updated += 1
                    else:
                        st_tickets.preserved += 1

                    ticket_map[src_id] = match["id"]
                    ticket_proto_map[src_id] = match["protocol"]
                    ticket_uuid_by_proto[norm_upper(match["protocol"])] = (match["id"], match["protocol"])
                else:
                    new_id = uuid.uuid4()
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "protocol": protocol,
                        "access_code": access_code,
                        "title": title,
                        "description": description,
                        "status": tkt_status,
                        "priority": priority,
                        "segment_id": segment_id,
                        "channel_id": channel_id,
                        "customer_person_id": customer_person_id,
                        "requester_person_id": requester_person_id,
                        "assigned_person_id": assigned_person_id,
                        "pop_a_point_id": pop_a_point_id,
                        "pop_b_point_id": pop_b_point_id,
                        "city": city,
                        "state": state,
                        "address": address,
                        "gps_lat": gps_lat,
                        "gps_lng": gps_lng,
                        "facility_type": facility_type,
                        "equipment_label": equipment_label,
                        "interface_label": interface_label,
                        "rfo_reason": rfo_reason,
                        "rfo_cause": rfo_cause,
                        "rfo_tasks": rfo_tasks,
                        "rfo_date_start": rfo_date_start,
                        "rfo_date_end": rfo_date_end,
                        "rfo_date_validated": rfo_date_validated,
                        "closing_description": closing_description,
                        "external_protocols": json.dumps(ext_proto, ensure_ascii=False),
                        "sla_due_at": None,
                        "closed_at": closed_at,
                        "created_by_name": created_by_name,
                        "notes": notes,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO tickets_items ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    tkt_by_legacy_id[src_id] = new_row
                    tkt_by_protocol[norm_upper(protocol)] = new_row
                    ticket_map[src_id] = new_id
                    ticket_proto_map[src_id] = protocol
                    ticket_uuid_by_proto[norm_upper(protocol)] = (new_id, protocol)
                    st_tickets.inserted += 1

            stats.append(st_tickets.as_dict())

            # -----------------------------------------------------------------
            # 3. field_services + occur_workers -> tickets_field_occurs
            # -----------------------------------------------------------------
            ow_by_occur_id = {}
            for ow in PAYLOAD["occur_workers"]:
                ow_by_occur_id.setdefault(int(ow["occur_id"]), []).append(ow)

            st_occurs = StatCounter("tickets_field_occurs", len(PAYLOAD["field_services"]))
            existing_occurs = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_field_occurs WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            occ_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_occurs
                if r.get("legacy_id") is not None
            }
            occ_by_protocol = {
                norm_upper(r["protocol"]): r
                for r in existing_occurs
                if norm_upper(r.get("protocol"))
            }

            field_occur_map = {}  # legacy field_service id -> pg uuid
            field_occur_ticket_map = {}  # legacy field_service id -> (ticket_uuid, ticket_proto)

            for src in PAYLOAD["field_services"]:
                src_id = int(src["id"])
                src_uuid = norm_str(src.get("uuid"), 36)
                protocol = norm_str(src.get("protocol"), 40) or f"AC-LEG-{src_id}"
                access_code = norm_str(src.get("access_code"), 32)

                ticket_uuid = (
                    ticket_map.get(int(src["ticket_id"]))
                    if src.get("ticket_id") is not None
                    else None
                )
                ticket_proto = (
                    ticket_proto_map.get(int(src["ticket_id"]))
                    if src.get("ticket_id") is not None
                    else None
                )
                depot_id = (
                    depot_by_legacy_id.get(int(src["stock_department_id"]))
                    if src.get("stock_department_id") is not None and int(src["stock_department_id"]) > 0
                    else None
                )
                segment_id = (
                    segment_map.get(int(src["segment_id"]))
                    if src.get("segment_id") is not None
                    else None
                )

                raw_ows = sorted(
                    ow_by_occur_id.get(src_id, []),
                    key=lambda x: (-int(x.get("worker_main") or 0), int(x["id"])),
                )
                allocations = []
                tech_person_id = None
                for ow in raw_ows:
                    wid = int(ow["worker_id"])
                    src_w = src_worker_by_id.get(wid)
                    p_uuid = resolve_worker_person_id(wid)
                    if tech_person_id is None and p_uuid is not None:
                        tech_person_id = p_uuid
                    p_pg = person_by_id.get(p_uuid) if p_uuid else None
                    w_name = (
                        person_display_name(p_pg)
                        if p_pg
                        else (norm_str(src_w.get("name")) if src_w else None)
                    )
                    allocations.append(
                        {
                            "legacy_id": int(ow["id"]),
                            "person_id": str(p_uuid) if p_uuid else None,
                            "worker_name": w_name,
                            "is_main": bool(ow.get("worker_main")),
                            "route_start": ow.get("route_start"),
                            "route_end": ow.get("route_end"),
                            "route_final": ow.get("route_final"),
                            "route_amount": float(ow.get("route_amount") or 0.0),
                            "worker_account_note": norm_str(ow.get("worker_account_note")),
                        }
                    )
                if tech_person_id is None and src.get("tech_id") is not None:
                    tech_person_id = resolve_worker_person_id(src.get("tech_id"))

                title = (
                    norm_str(src.get("title"), 220)
                    or norm_str(src.get("contact_reason"), 220)
                    or norm_str(src.get("operator_description"), 220)
                    or f"Acionamento {protocol}"
                )
                description = (
                    norm_str(src.get("description"))
                    or norm_str(src.get("operator_description"))
                    or norm_str(src.get("note"))
                )

                fs_status = int(src["status"]) if src.get("status") is not None else 1
                fs_main = int(src["main_status"]) if src.get("main_status") is not None else 0
                closed_dt = parse_dt(src.get("closing_date"))
                cancel_dt = parse_dt(src.get("cancel_date"))
                if closed_dt is not None or fs_status == 4 or fs_main == 2:
                    stage = "CLOSED"
                elif cancel_dt is not None or fs_status == 5 or fs_main == 3:
                    stage = "CANCELLED"
                elif fs_status == 3:
                    stage = "RESOLVING"
                elif fs_status == 2:
                    stage = "DISPLACED"
                else:
                    stage = "MOBILIZED"

                prio_raw = norm_upper(src.get("priority_key"), 20)
                priority = (
                    prio_raw
                    if prio_raw in ("LOW", "NORMAL", "HIGH", "CRITICAL")
                    else PRIORITY_ID_MAP.get(int(src.get("priority_id") or 2), "NORMAL")
                )

                city = norm_str(src.get("local_city"), 120)
                state = norm_upper(src.get("local_uf"), 10)
                address = norm_str(src.get("local_address"), 240)
                mobilized_dt = parse_dt(src.get("tech_mobilize_date")) or parse_dt(src.get("created_at"))
                displaced_dt = parse_dt(src.get("tech_move_date"))
                arrived_dt = parse_dt(src.get("tech_work_date"))
                cancel_reason = norm_str(src.get("cancel_reason"), 280)
                rfo_summary = norm_str(src.get("closing_description")) or norm_str(src.get("rfo_reason"))
                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt

                match = occ_by_legacy_id.get(src_id)
                if match is None:
                    cand = occ_by_protocol.get(norm_upper(protocol))
                    if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                        match = cand

                if match is not None:
                    updates = {}
                    if match.get("legacy_id") is None:
                        updates["legacy_id"] = src_id
                    if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                        updates["legacy_uuid"] = src_uuid

                    enrich_fields = {
                        "access_code": access_code,
                        "ticket_id": ticket_uuid,
                        "description": description,
                        "technician_person_id": tech_person_id,
                        "depot_id": depot_id,
                        "segment_id": segment_id,
                        "city": city,
                        "state": state,
                        "address": address,
                        "mobilized_at": mobilized_dt,
                        "displaced_at": displaced_dt,
                        "arrived_at": arrived_dt,
                        "closed_at": closed_dt,
                        "cancel_reason": cancel_reason,
                        "rfo_summary": rfo_summary,
                    }
                    for col, val in enrich_fields.items():
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    cur_allocs = parse_json_list(match.get("worker_allocations"))
                    if allocations and not cur_allocs:
                        updates["worker_allocations"] = json.dumps(allocations, ensure_ascii=False)

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_field_occurs SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_occurs.updated += 1
                    else:
                        st_occurs.preserved += 1

                    field_occur_map[src_id] = match["id"]
                    if ticket_uuid is not None:
                        field_occur_ticket_map[src_id] = (ticket_uuid, ticket_proto)
                else:
                    new_id = uuid.uuid4()
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "protocol": protocol,
                        "access_code": access_code,
                        "ticket_id": ticket_uuid,
                        "title": title,
                        "description": description,
                        "stage": stage,
                        "priority": priority,
                        "technician_person_id": tech_person_id,
                        "depot_id": depot_id,
                        "segment_id": segment_id,
                        "city": city,
                        "state": state,
                        "address": address,
                        "is_fast_dispatch": False,
                        "mobilized_at": mobilized_dt,
                        "displaced_at": displaced_dt,
                        "arrived_at": arrived_dt,
                        "closed_at": closed_dt,
                        "cancel_reason": cancel_reason,
                        "applied_materials": json.dumps([], ensure_ascii=False),
                        "worker_allocations": json.dumps(allocations, ensure_ascii=False),
                        "rfo_summary": rfo_summary,
                        "legacy_id": src_id,
                        "legacy_uuid": src_uuid,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO tickets_field_occurs ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    occ_by_legacy_id[src_id] = new_row
                    occ_by_protocol[norm_upper(protocol)] = new_row
                    field_occur_map[src_id] = new_id
                    if ticket_uuid is not None:
                        field_occur_ticket_map[src_id] = (ticket_uuid, ticket_proto)
                    st_occurs.inserted += 1

            stats.append(st_occurs.as_dict())

            # -----------------------------------------------------------------
            # 4. tasks -> tickets_backoffice_tasks (opcional; padrão: ignorar tarefas dev/teste do legado)
            # -----------------------------------------------------------------
            task_map = {}  # legacy task id -> pg uuid
            tasks_to_import = PAYLOAD["tasks"] if ARGS.get("include_legacy_tasks") else []
            st_tasks = StatCounter("tickets_backoffice_tasks", len(tasks_to_import))
            if tasks_to_import:
                existing_tasks = [
                    dict(r)
                    for r in await conn.fetch(
                        "SELECT * FROM tickets_backoffice_tasks WHERE workspace_id = $1",
                        ws_id,
                    )
                ]
                tsk_by_legacy_id = {
                    int(r["legacy_id"]): r
                    for r in existing_tasks
                    if r.get("legacy_id") is not None
                }
                tsk_by_protocol = {
                    norm_upper(r["protocol"]): r
                    for r in existing_tasks
                    if norm_upper(r.get("protocol"))
                }

                for src in tasks_to_import:
                    src_id = int(src["id"])
                    src_uuid = norm_str(src.get("uuid"), 36)
                    protocol = norm_str(src.get("protocol"), 40) or f"TK-LEG-{src_id}"
                    title = norm_str(src.get("title"), 220) or f"Tarefa {protocol}"
                    description = norm_str(src.get("description"))

                    ticket_uuid = None
                    if src.get("from_id") is not None and (norm_upper(src.get("from_type")) in (None, "TICKET", "TICKETS", "OCCUR")):
                        ticket_uuid = ticket_map.get(int(src["from_id"]))

                    tsk_main = int(src["main_status"]) if src.get("main_status") is not None else 1
                    stage_u = norm_upper(src.get("stage_key"), 32)
                    completed_dt = parse_dt(src.get("closing_date"))
                    if completed_dt is not None or stage_u == "COMPLETED" or tsk_main in (4, 5, 7):
                        tsk_status = "COMPLETED"
                    elif stage_u == "CANCELLED" or tsk_main in (3, 8):
                        tsk_status = "CANCELLED"
                    elif stage_u == "IN_PROGRESS" or tsk_main == 2:
                        tsk_status = "IN_PROGRESS"
                    else:
                        tsk_status = "OPEN"

                    prio_raw = norm_upper(src.get("priority_key"), 20)
                    priority = (
                        prio_raw
                        if prio_raw in ("LOW", "NORMAL", "HIGH", "CRITICAL")
                        else PRIORITY_ID_MAP.get(int(src.get("priority_id") or 2), "NORMAL")
                    )

                    assigned_person_id = None
                    for fld in ("responsible_id", "owner_id"):
                        if src.get(fld) is not None and int(src[fld]) in person_by_legacy_id:
                            assigned_person_id = person_by_legacy_id[int(src[fld])]["id"]
                            break

                    requester_person_id = None
                    for fld in ("requester_id", "owner_id"):
                        if src.get(fld) is not None and int(src[fld]) in person_by_legacy_id:
                            requester_person_id = person_by_legacy_id[int(src[fld])]["id"]
                            break

                    due_date = parse_date(src.get("sla") or src.get("agenda_date"))
                    notes = norm_str(src.get("note"))
                    created_dt = parse_dt(src.get("created_at")) or now_utc
                    updated_dt = parse_dt(src.get("updated_at")) or created_dt

                    match = tsk_by_legacy_id.get(src_id)
                    if match is None:
                        cand = tsk_by_protocol.get(norm_upper(protocol))
                        if cand is not None and (cand.get("legacy_id") is None or int(cand["legacy_id"]) == src_id):
                            match = cand

                    if match is not None:
                        updates = {}
                        if match.get("legacy_id") is None:
                            updates["legacy_id"] = src_id
                        if is_empty_val(match.get("legacy_uuid")) and src_uuid:
                            updates["legacy_uuid"] = src_uuid
                        for col, val in (
                            ("ticket_id", ticket_uuid),
                            ("description", description),
                            ("assigned_person_id", assigned_person_id),
                            ("requester_person_id", requester_person_id),
                            ("due_date", due_date),
                            ("completed_at", completed_dt),
                            ("notes", notes),
                        ):
                            if is_empty_val(match.get(col)) and not is_empty_val(val):
                                updates[col] = val

                        if updates:
                            updates["updated_at"] = now_utc
                            set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                            params = list(updates.values()) + [match["id"]]
                            await conn.execute(
                                f"UPDATE tickets_backoffice_tasks SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                                *params,
                            )
                            match.update(updates)
                            st_tasks.updated += 1
                        else:
                            st_tasks.preserved += 1

                        task_map[src_id] = match["id"]
                    else:
                        new_id = uuid.uuid4()
                        new_row = {
                            "id": new_id,
                            "workspace_id": ws_id,
                            "protocol": protocol,
                            "ticket_id": ticket_uuid,
                            "template_id": None,
                            "title": title,
                            "description": description,
                            "prompt_text": None,
                            "status": tsk_status,
                            "priority": priority,
                            "assigned_person_id": assigned_person_id,
                            "requester_person_id": requester_person_id,
                            "due_date": due_date,
                            "completed_at": completed_dt,
                            "notes": notes,
                            "legacy_id": src_id,
                            "legacy_uuid": src_uuid,
                            "created_at": created_dt,
                            "updated_at": updated_dt,
                        }
                        cols = list(new_row.keys())
                        placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                        await conn.execute(
                            f"INSERT INTO tickets_backoffice_tasks ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                            *[new_row[c] for c in cols],
                        )
                        tsk_by_legacy_id[src_id] = new_row
                        tsk_by_protocol[norm_upper(protocol)] = new_row
                        task_map[src_id] = new_id
                        st_tasks.inserted += 1

            stats.append(st_tasks.as_dict())

            # -----------------------------------------------------------------
            # 5. occur_ticket_res_services -> tickets_applied_services
            # -----------------------------------------------------------------
            st_svcs = StatCounter(
                "tickets_applied_services", len(PAYLOAD["occur_ticket_res_services"])
            )
            existing_applied = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_applied_services WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            applied_by_legacy_id = {
                int(r["legacy_id"]): r
                for r in existing_applied
                if r.get("legacy_id") is not None
            }

            for src in PAYLOAD["occur_ticket_res_services"]:
                src_id = int(src["id"])
                ticket_uuid = ticket_map.get(int(src["ticket_id"]))
                if ticket_uuid is None:
                    warnings.append(
                        f"tickets_applied_services: skip legacy_id={src_id} "
                        f"(ticket_id={src.get('ticket_id')} não mapeado)."
                    )
                    st_svcs.preserved += 1
                    continue

                service_uuid = (
                    service_by_legacy_id.get(int(src["service_id"]))
                    if src.get("service_id") is not None
                    else None
                )
                technician_person_uuid = resolve_worker_person_id(src.get("worker_id"))
                svc_code = norm_str(src.get("service_code"), 60)
                svc_desc = norm_str(src.get("service_description"), 300) or "Serviço LPU"
                qty = float(src.get("service_quantity") or 1.0)
                comp_price = float(src.get("service_company_price") or 0.0)
                wrk_price = float(src.get("service_worker_price") or 0.0)
                is_cable = bool(src.get("is_cable_launch") or 0)
                add_wrk = bool(src.get("add_worker") if src.get("add_worker") is not None else 1)
                created_dt = parse_dt(src.get("created_at")) or now_utc
                updated_dt = parse_dt(src.get("updated_at")) or created_dt

                match = applied_by_legacy_id.get(src_id)
                if match is not None:
                    updates = {}
                    for col, val in (
                        ("service_id", service_uuid),
                        ("technician_person_id", technician_person_uuid),
                        ("service_code", svc_code),
                    ):
                        if is_empty_val(match.get(col)) and not is_empty_val(val):
                            updates[col] = val

                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_applied_services SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        st_svcs.updated += 1
                    else:
                        st_svcs.preserved += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO tickets_applied_services (
                            id, workspace_id, ticket_id, service_id, technician_person_id,
                            service_code, service_description, quantity,
                            company_price, worker_price, is_cable_launch, add_worker,
                            legacy_id, created_at, updated_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                        """,
                        uuid.uuid4(),
                        ws_id,
                        ticket_uuid,
                        service_uuid,
                        technician_person_uuid,
                        svc_code,
                        svc_desc,
                        qty,
                        comp_price,
                        wrk_price,
                        is_cable,
                        add_wrk,
                        src_id,
                        created_dt,
                        updated_dt,
                    )
                    st_svcs.inserted += 1

            stats.append(st_svcs.as_dict())

            # -----------------------------------------------------------------
            # 6. ticket_timeline + field_service_timeline + task_timeline -> tickets_timeline_events
            # -----------------------------------------------------------------
            task_tl_rows = PAYLOAD["task_timeline"] if ARGS.get("include_legacy_tasks") else []
            total_tl_src = (
                len(PAYLOAD["ticket_timeline"])
                + len(PAYLOAD["field_service_timeline"])
                + len(task_tl_rows)
            )
            st_tl = StatCounter("tickets_timeline_events", total_tl_src)
            existing_tl = [
                dict(r)
                for r in await conn.fetch(
                    "SELECT * FROM tickets_timeline_events WHERE workspace_id = $1",
                    ws_id,
                )
            ]
            tl_by_key = {
                (r["legacy_source"], int(r["legacy_id"])): r
                for r in existing_tl
                if r.get("legacy_source") and r.get("legacy_id") is not None
            }
            tl_row_by_source_id = {
                ("ticket", int(k[1])): v
                for k, v in tl_by_key.items()
                if k[0] == "ticket"
            }
            tl_fs_row_by_source_id = {
                ("field_service", int(k[1])): v
                for k, v in tl_by_key.items()
                if k[0] == "field_service"
            }
            tl_inserted_ids = set()
            tl_updated_ids = set()
            tl_preserved_ids = set()

            async def upsert_timeline_event(
                *,
                legacy_source,
                legacy_id,
                ticket_id,
                field_occur_id,
                task_id,
                event_type,
                author_name,
                message,
                is_internal,
                metadata_dict,
                created_dt,
                updated_dt,
            ):
                key = (legacy_source, legacy_id)
                match = tl_by_key.get(key)
                if match is not None:
                    updates = {}
                    if is_empty_val(match.get("author_name")) and author_name:
                        updates["author_name"] = author_name
                    if updates:
                        updates["updated_at"] = now_utc
                        set_clauses = [f"{k} = ${i}" for i, k in enumerate(updates.keys(), 1)]
                        params = list(updates.values()) + [match["id"]]
                        await conn.execute(
                            f"UPDATE tickets_timeline_events SET {', '.join(set_clauses)} WHERE id = ${len(params)}",
                            *params,
                        )
                        match.update(updates)
                        st_tl.updated += 1
                        tl_updated_ids.add(match["id"])
                    else:
                        st_tl.preserved += 1
                        tl_preserved_ids.add(match["id"])
                    ev_row = match
                else:
                    new_id = uuid.uuid4()
                    new_row = {
                        "id": new_id,
                        "workspace_id": ws_id,
                        "ticket_id": ticket_id,
                        "field_occur_id": field_occur_id,
                        "task_id": task_id,
                        "event_type": event_type,
                        "author_name": author_name,
                        "message": message,
                        "is_internal": is_internal,
                        "evidence_classification_id": None,
                        "metadata_json": json.dumps(metadata_dict, ensure_ascii=False),
                        "legacy_id": legacy_id,
                        "legacy_source": legacy_source,
                        "created_at": created_dt,
                        "updated_at": updated_dt,
                    }
                    cols = list(new_row.keys())
                    placeholders = [f"${i}" for i in range(1, len(cols) + 1)]
                    await conn.execute(
                        f"INSERT INTO tickets_timeline_events ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                        *[new_row[c] for c in cols],
                    )
                    tl_by_key[key] = new_row
                    st_tl.inserted += 1
                    tl_inserted_ids.add(new_id)
                    ev_row = new_row

                if legacy_source == "ticket":
                    tl_row_by_source_id[("ticket", legacy_id)] = ev_row
                elif legacy_source == "field_service":
                    tl_fs_row_by_source_id[("field_service", legacy_id)] = ev_row

            for src in PAYLOAD["ticket_timeline"]:
                src_id = int(src["id"])
                t_uuid = ticket_map.get(int(src["occur_id"]))
                if t_uuid is None:
                    warnings.append(
                        f"tickets_timeline_events(ticket): skip legacy_id={src_id} "
                        f"(occur_id={src.get('occur_id')} não mapeado)."
                    )
                    st_tl.preserved += 1
                    continue
                msg = norm_str(src.get("description")) or "(sem mensagem)"
                ev_type = "CREATED" if "abertura do chamado" in msg.lower() else "COMMENT"
                meta = {}
                if norm_str(src.get("tags")):
                    meta["legacy_tags"] = norm_str(src.get("tags"))
                c_dt = parse_dt(src.get("created_date")) or now_utc
                await upsert_timeline_event(
                    legacy_source="ticket",
                    legacy_id=src_id,
                    ticket_id=t_uuid,
                    field_occur_id=None,
                    task_id=None,
                    event_type=ev_type,
                    author_name=norm_str(src.get("who_name"), 160),
                    message=msg,
                    is_internal=False,
                    metadata_dict=meta,
                    created_dt=c_dt,
                    updated_dt=c_dt,
                )

            for src in PAYLOAD["field_service_timeline"]:
                src_id = int(src["id"])
                fo_uuid = field_occur_map.get(int(src["field_service_id"]))
                if fo_uuid is None:
                    warnings.append(
                        f"tickets_timeline_events(field_service): skip legacy_id={src_id} "
                        f"(field_service_id={src.get('field_service_id')} não mapeado)."
                    )
                    st_tl.preserved += 1
                    continue
                msg = norm_str(src.get("description")) or "(sem mensagem)"
                ev_type = "DISPATCH_OCCUR" if "mobilizou" in msg.lower() else "COMMENT"
                meta = {}
                if norm_str(src.get("tags")):
                    meta["legacy_tags"] = norm_str(src.get("tags"))
                c_dt = parse_dt(src.get("created_at")) or now_utc
                u_dt = parse_dt(src.get("updated_at")) or c_dt
                await upsert_timeline_event(
                    legacy_source="field_service",
                    legacy_id=src_id,
                    ticket_id=None,
                    field_occur_id=fo_uuid,
                    task_id=None,
                    event_type=ev_type,
                    author_name=norm_str(src.get("who_name"), 160),
                    message=msg,
                    is_internal=bool(src.get("is_internal") if src.get("is_internal") is not None else 1),
                    metadata_dict=meta,
                    created_dt=c_dt,
                    updated_dt=u_dt,
                )

            for src in task_tl_rows:
                src_id = int(src["id"])
                tk_uuid = task_map.get(int(src["task_id"]))
                if tk_uuid is None:
                    warnings.append(
                        f"tickets_timeline_events(task): skip legacy_id={src_id} "
                        f"(task_id={src.get('task_id')} não mapeado)."
                    )
                    st_tl.preserved += 1
                    continue
                msg = norm_str(src.get("description")) or "(sem mensagem)"
                ev_type = (
                    "CREATE_TASK"
                    if ("criou a tarefa" in msg.lower() or "abertura" in msg.lower())
                    else "COMMENT"
                )
                c_dt = parse_dt(src.get("created_at")) or now_utc
                u_dt = parse_dt(src.get("updated_at")) or c_dt
                await upsert_timeline_event(
                    legacy_source="task",
                    legacy_id=src_id,
                    ticket_id=None,
                    field_occur_id=None,
                    task_id=tk_uuid,
                    event_type=ev_type,
                    author_name=norm_str(src.get("who_name"), 160),
                    message=msg,
                    is_internal=bool(src.get("is_internal") if src.get("is_internal") is not None else 1),
                    metadata_dict={},
                    created_dt=c_dt,
                    updated_dt=u_dt,
                )

            # -----------------------------------------------------------------
            # 7. stored_files + storage_file_module_links + timeline attachments
            # -----------------------------------------------------------------
            if not ARGS.get("skip_files"):
                att_rows = PAYLOAD["attachments"]
                st_sf = StatCounter("stored_files", len(att_rows))
                st_links = StatCounter("storage_file_module_links", len(att_rows))

                existing_sfs = [
                    dict(r)
                    for r in await conn.fetch(
                        """
                        SELECT id, code, filename, content_type, file_size_bytes, checksum_sha256, is_trashed
                        FROM stored_files
                        WHERE workspace_id = $1 AND is_trashed = FALSE
                        """,
                        ws_id,
                    )
                ]
                sf_by_sha = {
                    str(r["checksum_sha256"]).lower(): r
                    for r in existing_sfs
                    if r.get("checksum_sha256")
                }

                # Coletar todos códigos ARQ-* existentes no workspace (e globalmente para nunca colidir)
                all_code_rows = await conn.fetch(
                    "SELECT code FROM stored_files WHERE code LIKE 'ARQ-%'"
                )
                existing_arq_codes = {
                    str(r["code"]).strip().upper()
                    for r in all_code_rows
                    if r.get("code")
                }
                max_arq_num = 0
                for c in existing_arq_codes:
                    m = re.match(r"^ARQ-(\d+)$", c)
                    if m:
                        val = int(m.group(1))
                        if val > max_arq_num:
                            max_arq_num = val
                next_arq_seq = max_arq_num + 1

                def next_arq_code():
                    nonlocal next_arq_seq
                    while True:
                        cand = f"ARQ-{next_arq_seq:04d}"
                        next_arq_seq += 1
                        if cand not in existing_arq_codes:
                            existing_arq_codes.add(cand)
                            return cand

                existing_links = [
                    dict(r)
                    for r in await conn.fetch(
                        """
                        SELECT id, file_id, module_key, context_group, context_id, external_ref
                        FROM storage_file_module_links
                        WHERE workspace_id = $1
                        """,
                        ws_id,
                    )
                ]
                link_by_tuple = {
                    (r["module_key"], r["context_group"], r["context_id"], r["file_id"]): r
                    for r in existing_links
                }
                link_by_ext_ref = {
                    r["external_ref"]: r
                    for r in existing_links
                    if r.get("external_ref")
                }

                # Mapas rápidos para resolver chamado de anexos ticket-message / tickets
                tl_ticket_by_tt_id = {}
                for tt in PAYLOAD["ticket_timeline"]:
                    tid = int(tt["occur_id"])
                    if tid in ticket_map:
                        tl_ticket_by_tt_id[int(tt["id"])] = (ticket_map[tid], ticket_proto_map[tid])

                tl_ticket_by_fst_id = {}
                for fst in PAYLOAD["field_service_timeline"]:
                    fsid = int(fst["field_service_id"])
                    if fsid in field_occur_ticket_map:
                        tl_ticket_by_fst_id[int(fst["id"])] = field_occur_ticket_map[fsid]

                proto_extract_re = re.compile(r"/((?:CH|AC)\d{10,14})/", re.IGNORECASE)
                fs_proto_to_ticket = {}
                for fs in PAYLOAD["field_services"]:
                    fs_p = norm_upper(fs.get("protocol"))
                    if fs_p and fs.get("ticket_id") is not None and int(fs["ticket_id"]) in ticket_map:
                        fs_proto_to_ticket[fs_p] = (
                            ticket_map[int(fs["ticket_id"])],
                            ticket_proto_map[int(fs["ticket_id"])],
                        )

                def resolve_ticket_for_attachment(att):
                    fn = str(att.get("from_name") or "").strip()
                    fid = int(att["from_id"])
                    ctx_raw = norm_str(att.get("context_id"))
                    if fn == "tickets":
                        if ctx_raw and norm_upper(ctx_raw) in ticket_uuid_by_proto:
                            return ticket_uuid_by_proto[norm_upper(ctx_raw)]
                        if fid in ticket_map:
                            return (ticket_map[fid], ticket_proto_map[fid])
                        return None
                    if fn == "ticket-message":
                        if fid in tl_ticket_by_tt_id:
                            return tl_ticket_by_tt_id[fid]
                        if fid in tl_ticket_by_fst_id:
                            return tl_ticket_by_fst_id[fid]
                        furl = str(att.get("file_url") or "")
                        m = proto_extract_re.search(furl)
                        if m:
                            proto_u = m.group(1).upper()
                            if proto_u in ticket_uuid_by_proto:
                                return ticket_uuid_by_proto[proto_u]
                            if proto_u in fs_proto_to_ticket:
                                return fs_proto_to_ticket[proto_u]
                        return None
                    return None

                tl_meta_pending_updates = {}  # ev_uuid -> (ev_row, updated_meta_dict)

                for att in att_rows:
                    att_id = int(att["id"])
                    from_name = str(att.get("from_name") or "").strip()
                    from_id = int(att["from_id"])
                    sha256 = str(att["resolved_sha256"]).lower()
                    file_size = int(att["resolved_size"])
                    storage_path = att["resolved_storage_path"]
                    file_name = norm_str(att.get("file_name"), 255) or f"arquivo-{att_id}"
                    file_mime = norm_str(att.get("file_mime"), 100) or "application/octet-stream"
                    created_dt = parse_dt(att.get("created_at") or att.get("created_date")) or now_utc
                    updated_dt = parse_dt(att.get("updated_at")) or created_dt

                    ticket_hit = resolve_ticket_for_attachment(att)
                    if from_name not in ("tickets", "ticket-message") or ticket_hit is None:
                        st_sf.preserved += 1
                        st_links.preserved += 1
                        continue
                    ent_type = "ticket"
                    ent_id = str(ticket_hit[0])

                    sf_existing = sf_by_sha.get(sha256)
                    if sf_existing is not None:
                        sf_id = sf_existing["id"]
                        sf_code = sf_existing.get("code")
                        if is_empty_val(sf_code):
                            sf_code = next_arq_code()
                            await conn.execute(
                                "UPDATE stored_files SET code = $1, updated_at = $2 WHERE id = $3",
                                sf_code,
                                now_utc,
                                sf_id,
                            )
                            sf_existing["code"] = sf_code
                            st_sf.updated += 1
                        else:
                            st_sf.preserved += 1
                    else:
                        sf_id = uuid.uuid4()
                        sf_code = next_arq_code()
                        meta_sf = {
                            "legacy_attachment_id": att_id,
                            "legacy_from_name": from_name,
                            "legacy_from_id": from_id,
                        }
                        await conn.execute(
                            """
                            INSERT INTO stored_files (
                                id, workspace_id, uploaded_by_user_id, folder_id, scope, code,
                                filename, content_type, file_size_bytes, storage_backend, storage_path,
                                is_public, entity_type, entity_id, category, description,
                                tags, metadata_json, checksum_sha256, storage_tier, pin_local,
                                is_trashed, created_at, updated_at
                            ) VALUES (
                                $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,
                                $12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24
                            )
                            """,
                            sf_id,
                            ws_id,
                            uploaded_by_user_id,
                            None,
                            "shared",
                            sf_code,
                            file_name,
                            file_mime,
                            file_size,
                            "local",
                            storage_path,
                            False,
                            ent_type,
                            ent_id,
                            from_name,
                            None,
                            json.dumps(["legacy-wave3", from_name], ensure_ascii=False),
                            json.dumps(meta_sf, ensure_ascii=False),
                            sha256,
                            "local",
                            False,
                            False,
                            created_dt,
                            updated_dt,
                        )
                        sf_row = {
                            "id": sf_id,
                            "code": sf_code,
                            "filename": file_name,
                            "content_type": file_mime,
                            "file_size_bytes": file_size,
                            "checksum_sha256": sha256,
                        }
                        sf_by_sha[sha256] = sf_row
                        st_sf.inserted += 1

                    # StorageFileModuleLink (exclusivamente anexos reais vinculados a chamados)
                    ext_ref = f"legacy_att:{att_id}"
                    module_key = "tickets"
                    context_group = "ticket"
                    context_id = str(ticket_hit[0])
                    context_label = ticket_hit[1]
                    target_route = "/tkt/chamados"

                    tuple_key = (module_key, context_group, context_id, sf_id)
                    if tuple_key in link_by_tuple or ext_ref in link_by_ext_ref:
                        st_links.preserved += 1
                    else:
                        lnk_id = uuid.uuid4()
                        await conn.execute(
                            """
                            INSERT INTO storage_file_module_links (
                                id, workspace_id, file_id, module_key, context_group,
                                context_id, context_label, target_route, external_ref,
                                sender_name, caption, occurred_at, created_at, updated_at
                            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
                            """,
                            lnk_id,
                            ws_id,
                            sf_id,
                            module_key,
                            context_group,
                            context_id,
                            context_label,
                            target_route,
                            ext_ref,
                            None,
                            file_name[:500] if file_name else None,
                            created_dt,
                            created_dt,
                            updated_dt,
                        )
                        lnk_rec = {
                            "id": lnk_id,
                            "file_id": sf_id,
                            "module_key": module_key,
                            "context_group": context_group,
                            "context_id": context_id,
                            "external_ref": ext_ref,
                        }
                        link_by_tuple[tuple_key] = lnk_rec
                        link_by_ext_ref[ext_ref] = lnk_rec
                        st_links.inserted += 1

                    # Se from_name == 'ticket-message', anexar no metadata_json["attachments"] da timeline
                    if from_name == "ticket-message":
                        furl_u = str(att.get("file_url") or "").upper()
                        if "/AC" in furl_u:
                            ev_row = (
                                tl_fs_row_by_source_id.get(("field_service", from_id))
                                or tl_row_by_source_id.get(("ticket", from_id))
                            )
                        else:
                            ev_row = (
                                tl_row_by_source_id.get(("ticket", from_id))
                                or tl_fs_row_by_source_id.get(("field_service", from_id))
                            )
                        if ev_row is not None:
                            ev_uuid = ev_row["id"]
                            if ev_uuid in tl_meta_pending_updates:
                                meta_obj = tl_meta_pending_updates[ev_uuid][1]
                            else:
                                meta_obj = parse_json_obj(ev_row.get("metadata_json"))
                            cur_atts = list(meta_obj.get("attachments") or [])
                            existing_sf_ids = {
                                str(item.get("stored_file_id") or "")
                                for item in cur_atts
                                if isinstance(item, dict)
                            }
                            if str(sf_id) not in existing_sf_ids:
                                cur_atts.append(
                                    {
                                        "id": str(sf_id),
                                        "stored_file_id": str(sf_id),
                                        "code": sf_code,
                                        "filename": file_name,
                                        "content_type": file_mime,
                                        "file_size_bytes": file_size,
                                        "url": f"/api/v1/storage/files/{sf_id}/download",
                                    }
                                )
                                meta_obj["attachments"] = cur_atts
                                tl_meta_pending_updates[ev_uuid] = (ev_row, meta_obj)

                for ev_uuid, (ev_row, meta_obj) in tl_meta_pending_updates.items():
                    meta_json_str = json.dumps(meta_obj, ensure_ascii=False)
                    if ev_uuid in tl_inserted_ids:
                        await conn.execute(
                            "UPDATE tickets_timeline_events SET metadata_json = $1 WHERE id = $2",
                            meta_json_str,
                            ev_uuid,
                        )
                    else:
                        await conn.execute(
                            "UPDATE tickets_timeline_events SET metadata_json = $1, updated_at = $2 WHERE id = $3",
                            meta_json_str,
                            now_utc,
                            ev_uuid,
                        )
                        if ev_uuid in tl_preserved_ids:
                            tl_preserved_ids.remove(ev_uuid)
                            tl_updated_ids.add(ev_uuid)
                            st_tl.preserved -= 1
                            st_tl.updated += 1
                    ev_row["metadata_json"] = meta_json_str

                stats.append(st_tl.as_dict())
                stats.append(st_sf.as_dict())
                stats.append(st_links.as_dict())
            else:
                stats.append(st_tl.as_dict())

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
    skip_files: bool,
    include_legacy_tasks: bool,
    extracted: dict[str, list[dict[str, Any]]],
    host_warnings: list[str],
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
            "skip_files": bool(skip_files),
            "include_legacy_tasks": bool(include_legacy_tasks),
            "host_warnings": host_warnings,
        },
    }
    bootstrap = (
        "import json, sys; "
        "p = json.load(sys.stdin); "
        "exec(compile(p['code'], 'wave3_loader', 'exec'), "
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
# 4. Relatórios CLI
# =============================================================================
def print_extraction_report(
    extracted: dict[str, list[dict[str, Any]]],
    provider_id: int,
    file_summary: dict[str, Any] | None = None,
) -> None:
    """Exibe resumo da extração read-only do rp_pro_db e resolução física de anexos."""
    print(f"\n=== Extração READ-ONLY rp_pro_db (provider_id={provider_id}) ===")
    print(f"{'Tabela Origem':<38} | {'Registros':>10}")
    print("-" * 53)
    for table_name, rows in extracted.items():
        print(f"{table_name:<38} | {len(rows):>10}")
    print("-" * 53)

    if file_summary is not None:
        print(
            f"\n=== Resolução de Anexos Físicos ({SOURCE_REPO_DIR}) ==="
        )
        print(
            f"Total: {file_summary['total']} | Encontrados: {file_summary['found']} | "
            f"Ausentes: {file_summary['missing']} | SHA-256 únicos: {file_summary['unique_sha256']} | "
            f"Copiados: {file_summary['copied']} | Já no destino: {file_summary['already_present']}"
        )
        for fn, st in sorted(file_summary["by_from_name"].items()):
            print(
                f"  - {fn:<22}: total={st['total']:>4} | encontrados={st['found']:>4} | ausentes={st['missing']:>2}"
            )


def print_migration_report(result: dict[str, Any]) -> None:
    """Imprime relatório tabular consolidado da carga no SoftForge."""
    mode_label = "APPLY (COMMIT)" if result["mode"] == "apply" else "DRY-RUN (ROLLBACK)"
    print(
        f"\n=== Relatório ETL Wave 3 — SoftForge [{result['env'].upper()}] | "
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

    if result.get("warnings"):
        print(f"\nAvisos ({len(result['warnings'])}):")
        for w in result["warnings"]:
            print(f"  - {w}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ETL idempotente Onda 3: app.redepronta.com (rp_pro_db) -> SoftForge."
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
        help="Executa e faz COMMIT idempotente no PostgreSQL alvo (e copia arquivos físicos).",
    )
    parser.add_argument(
        "--extract-only",
        action="store_true",
        help="Apenas extrai do rp_pro_db (read-only) e resolve arquivos físicos no disco, sem conectar ao PostgreSQL.",
    )
    parser.add_argument(
        "--skip-files",
        action="store_true",
        help="Pula resolução/cópia física de arquivos e carga em stored_files/storage_file_module_links.",
    )
    parser.add_argument(
        "--include-legacy-tasks",
        action="store_true",
        help="Importa tarefas backoffice/dev do legado (desabilitado por padrão para evitar duplicar Agêntico/testes).",
    )
    parser.add_argument(
        "--env-file",
        default=DEFAULT_MYSQL_ENV,
        help=f"Caminho para o .env de leitura do MySQL (padrão: {DEFAULT_MYSQL_ENV}).",
    )
    parser.add_argument(
        "--source-repo",
        default=SOURCE_REPO_DIR,
        help=f"Diretório origem dos anexos legados (padrão: {SOURCE_REPO_DIR}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    apply_mode = bool(args.apply)
    skip_files = bool(args.skip_files)
    include_legacy_tasks = bool(args.include_legacy_tasks)

    extracted = extract_wave3_from_mysql(Path(args.env_file), args.provider_id)
    extracted["attachments"] = filter_ticket_linked_attachments(extracted)
    if not include_legacy_tasks:
        extracted["tasks"] = []
        extracted["task_timeline"] = []

    file_summary: dict[str, Any] | None = None
    host_warnings: list[str] = []

    if args.extract_only:
        if not skip_files:
            prep = prepare_and_copy_attachments(
                extracted["attachments"],
                source_repo_dir=args.source_repo,
                uploads_dir=None,
                workspace_id_or_slug=args.workspace_slug,
                apply_copy=False,
            )
            file_summary = prep["summary"]
            host_warnings = prep["warnings"]
        print_extraction_report(extracted, args.provider_id, file_summary=file_summary)
        if host_warnings:
            print(f"\nAvisos de arquivos ({len(host_warnings)}):")
            for w in host_warnings:
                print(f"  - {w}")
        print("\nModo --extract-only concluído com sucesso (nenhuma escrita realizada).")
        return 0

    try:
        if not skip_files:
            workspace_id = resolve_workspace_id_from_postgres(args.env, args.workspace_slug)
            prep = prepare_and_copy_attachments(
                extracted["attachments"],
                source_repo_dir=args.source_repo,
                uploads_dir=TARGET_UPLOADS_DIR_BY_ENV[args.env],
                workspace_id_or_slug=workspace_id,
                apply_copy=apply_mode,
            )
            file_summary = prep["summary"]
            host_warnings = prep["warnings"]
            print_extraction_report(extracted, args.provider_id, file_summary=file_summary)
            extracted["attachments"] = prep["resolved"]
        else:
            print_extraction_report(extracted, args.provider_id, file_summary=None)

        result = run_postgres_loader(
            env_name=args.env,
            workspace_slug=args.workspace_slug,
            apply=apply_mode,
            skip_files=skip_files,
            include_legacy_tasks=include_legacy_tasks,
            extracted=extracted,
            host_warnings=host_warnings,
        )
    except RuntimeError as exc:
        print(f"\n[ERRO] {exc}", file=sys.stderr)
        return 2

    print_migration_report(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
