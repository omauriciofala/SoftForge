"""Migração Alembic 0117 — Habilita extensão PostgreSQL unaccent e normaliza cadastros de Pessoas em escrita de imprensa (CAIXA ALTA preservando acentos PT-BR).

Revision ID: 0117_unaccent_and_uppercase_pessoas
Revises: 0116_consolidate_wave1_wave3_remove_redundancies
Create Date: 2026-12-24 01:45:00.000000
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0117_unaccent_and_uppercase_pessoas"
down_revision: str | Sequence[str] | None = "0116_consolidate_wave1_wave3_remove_redundancies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_PERSON_UPPER_LIMITS: dict[str, int] = {
    "name": 255,
    "profile_name": 255,
    "mother_name": 255,
    "father_name": 255,
    "place_of_birth": 120,
    "pj_cnae": 160,
    "pf_rg": 30,
    "pj_state_number": 40,
    "pj_city_number": 40,
    "addr_street": 255,
    "addr_number": 40,
    "addr_complement": 255,
    "addr_neighborhood": 120,
    "addr_city": 120,
    "addr_state": 10,
}

_GROUP_UPPER_LIMITS: dict[str, int] = {
    "name": 160,
    "description": 255,
}

_FIN_ACCOUNT_UPPER_LIMITS: dict[str, int] = {
    "label": 120,
    "bank_name": 120,
    "holder_name": 160,
}


def _norm_upper(value: str | None, max_len: int) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value).strip()).upper()
    if not cleaned:
        return None
    return cleaned[:max_len]


def _norm_email(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    return cleaned[:255] if cleaned else None


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "postgresql")
    if dialect_name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS unaccent;")

    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    if not is_online:
        return

    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    person_mirrors: dict[object, tuple[str, str, str | None, str | None]] = {}
    party_mirrors: dict[object, tuple[str, str, str | None, str | None]] = {}
    contact_id_mirrors: dict[object, str] = {}

    # 1. Normalização retroativa de pessoas_persons (preservando ct_website_url, notes, slug)
    if "pessoas_persons" in tables:
        p_cols = {c["name"] for c in inspector.get_columns("pessoas_persons")}
        target_upper_cols = [c for c in _PERSON_UPPER_LIMITS if c in p_cols]
        has_email = "ct_main_email" in p_cols
        has_party_id = "financas_party_id" in p_cols
        has_wa_id = "whatsapp_contact_id" in p_cols
        has_is_trashed = "is_trashed" in p_cols

        select_col_names = ["id", *target_upper_cols]
        if has_email:
            select_col_names.append("ct_main_email")
        if has_party_id:
            select_col_names.append("financas_party_id")
        if has_wa_id:
            select_col_names.append("whatsapp_contact_id")
        if has_is_trashed:
            select_col_names.append("is_trashed")

        pessoas_tbl = sa.table("pessoas_persons", *(sa.column(c) for c in select_col_names))
        rows = bind.execute(sa.select(*(pessoas_tbl.c[c] for c in select_col_names))).fetchall()

        for row in rows:
            row_map = dict(zip(select_col_names, row, strict=True))
            pid = row_map["id"]
            updates: dict[str, object] = {}

            for col_name in target_upper_cols:
                cur_val = row_map[col_name]
                norm_val = _norm_upper(cur_val, _PERSON_UPPER_LIMITS[col_name])
                if col_name == "name":
                    new_val: str | None = norm_val or ""
                else:
                    new_val = norm_val
                if new_val != cur_val:
                    updates[col_name] = new_val
                    row_map[col_name] = new_val

            if has_email:
                cur_email = row_map["ct_main_email"]
                new_email = _norm_email(cur_email)
                if new_email != cur_email:
                    updates["ct_main_email"] = new_email

            if updates:
                bind.execute(
                    sa.update(pessoas_tbl).where(pessoas_tbl.c.id == pid).values(**updates)
                )

            is_trashed = bool(row_map.get("is_trashed")) if has_is_trashed else False
            if not is_trashed:
                norm_name = str(row_map.get("name") or "")
                norm_profile = row_map.get("profile_name")
                eff_profile = str(norm_profile or norm_name).strip()
                norm_city = row_map.get("addr_city")
                norm_state = row_map.get("addr_state")
                person_mirrors[pid] = (
                    norm_name,
                    eff_profile,
                    str(norm_city) if norm_city else None,
                    str(norm_state) if norm_state else None,
                )
                party_id = row_map.get("financas_party_id") if has_party_id else None
                if party_id is not None:
                    party_mirrors[party_id] = (
                        norm_name[:160],
                        eff_profile[:160],
                        str(norm_city)[:100] if norm_city else None,
                        str(norm_state)[:10] if norm_state else None,
                    )
                wa_id = row_map.get("whatsapp_contact_id") if has_wa_id else None
                if wa_id is not None and eff_profile:
                    contact_id_mirrors[wa_id] = eff_profile[:160]

    # 2. Normalização retroativa de pessoas_groups (name, description)
    if "pessoas_groups" in tables:
        g_cols = {c["name"] for c in inspector.get_columns("pessoas_groups")}
        target_g_cols = [c for c in _GROUP_UPPER_LIMITS if c in g_cols]
        if target_g_cols:
            select_cols = ["id", *target_g_cols]
            groups_tbl = sa.table("pessoas_groups", *(sa.column(c) for c in select_cols))
            g_rows = bind.execute(sa.select(*(groups_tbl.c[c] for c in select_cols))).fetchall()
            for row in g_rows:
                row_map = dict(zip(select_cols, row, strict=True))
                gid = row_map["id"]
                updates = {}
                for col_name in target_g_cols:
                    cur_val = row_map[col_name]
                    norm_val = _norm_upper(cur_val, _GROUP_UPPER_LIMITS[col_name])
                    new_val = (norm_val or "") if col_name == "name" else norm_val
                    if new_val != cur_val:
                        updates[col_name] = new_val
                if updates:
                    bind.execute(
                        sa.update(groups_tbl).where(groups_tbl.c.id == gid).values(**updates)
                    )

    # 3. Normalização retroativa de pessoas_financial_accounts (label, bank_name, holder_name; mantém pix_key e notes)
    if "pessoas_financial_accounts" in tables:
        fa_cols = {c["name"] for c in inspector.get_columns("pessoas_financial_accounts")}
        target_fa_cols = [c for c in _FIN_ACCOUNT_UPPER_LIMITS if c in fa_cols]
        if target_fa_cols:
            select_cols = ["id", *target_fa_cols]
            fa_tbl = sa.table(
                "pessoas_financial_accounts",
                *(sa.column(c) for c in select_cols),
            )
            fa_rows = bind.execute(sa.select(*(fa_tbl.c[c] for c in select_cols))).fetchall()
            for row in fa_rows:
                row_map = dict(zip(select_cols, row, strict=True))
                fa_id = row_map["id"]
                updates = {}
                for col_name in target_fa_cols:
                    cur_val = row_map[col_name]
                    new_val = _norm_upper(cur_val, _FIN_ACCOUNT_UPPER_LIMITS[col_name])
                    if new_val != cur_val:
                        updates[col_name] = new_val
                if updates:
                    bind.execute(
                        sa.update(fa_tbl).where(fa_tbl.c.id == fa_id).values(**updates)
                    )

    # 4. Espelhos vinculados diretamente em financas_parties (name, trade_name, city, uf)
    if "financas_parties" in tables and party_mirrors:
        fp_cols = {c["name"] for c in inspector.get_columns("financas_parties")}
        fp_select = ["id", "name", "trade_name"]
        has_fp_city = "city" in fp_cols
        has_fp_uf = "uf" in fp_cols
        if has_fp_city:
            fp_select.append("city")
        if has_fp_uf:
            fp_select.append("uf")
        parties_tbl = sa.table("financas_parties", *(sa.column(c) for c in fp_select))
        party_rows = bind.execute(
            sa.select(*(parties_tbl.c[c] for c in fp_select)).where(
                parties_tbl.c.id.in_(list(party_mirrors.keys()))
            )
        ).fetchall()
        for row in party_rows:
            row_map = dict(zip(fp_select, row, strict=True))
            party_id = row_map["id"]
            target_name, target_trade, target_city, target_uf = party_mirrors[party_id]
            updates = {}
            if row_map["name"] != target_name:
                updates["name"] = target_name
            if row_map["trade_name"] != target_trade:
                updates["trade_name"] = target_trade
            if has_fp_city and target_city is not None and row_map["city"] != target_city:
                updates["city"] = target_city
            if has_fp_uf and target_uf is not None and row_map["uf"] != target_uf:
                updates["uf"] = target_uf
            if updates:
                bind.execute(
                    sa.update(parties_tbl).where(parties_tbl.c.id == party_id).values(**updates)
                )

    # 5. Espelhos vinculados diretamente em conversa_contacts (name onde person_id vinculado)
    if "conversa_contacts" in tables and (person_mirrors or contact_id_mirrors):
        contacts_tbl = sa.table(
            "conversa_contacts",
            sa.column("id"),
            sa.column("person_id"),
            sa.column("name", sa.String(160)),
        )
        conds = []
        if person_mirrors:
            conds.append(contacts_tbl.c.person_id.in_(list(person_mirrors.keys())))
        if contact_id_mirrors:
            conds.append(contacts_tbl.c.id.in_(list(contact_id_mirrors.keys())))
        if conds:
            contact_rows = bind.execute(
                sa.select(contacts_tbl.c.id, contacts_tbl.c.person_id, contacts_tbl.c.name).where(
                    sa.or_(*conds)
                )
            ).fetchall()
            for cid, c_person_id, cur_cname in contact_rows:
                target_cname: str | None = None
                if c_person_id is not None and c_person_id in person_mirrors:
                    target_cname = person_mirrors[c_person_id][1][:160]
                elif cid in contact_id_mirrors:
                    target_cname = contact_id_mirrors[cid]
                if target_cname and cur_cname != target_cname:
                    bind.execute(
                        sa.update(contacts_tbl)
                        .where(contacts_tbl.c.id == cid)
                        .values(name=target_cname)
                    )


def downgrade() -> None:
    # Normalização de caixa é irreversível sem perda da capitalização original;
    # a extensão unaccent permanece disponível no banco.
    pass
