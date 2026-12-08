"""Migração Alembic 0084 — Normaliza nomes e filiação de todas as Pessoas em CAIXA ALTA.

Revision ID: 0084_uppercase_pessoas_names
Revises: 0083_add_conversa_group_send_restrictions
Create Date: 2026-12-08 15:35:00.000000
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0084_uppercase_pessoas_names"
down_revision: str | Sequence[str] | None = "0083_add_conversa_group_send_restrictions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _norm_upper(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value).strip()).upper()
    return cleaned or None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    if not is_online:
        return

    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "pessoas_persons" not in tables:
        return

    pessoas_tbl = sa.table(
        "pessoas_persons",
        sa.column("id"),
        sa.column("name", sa.String(255)),
        sa.column("profile_name", sa.String(255)),
        sa.column("mother_name", sa.String(255)),
        sa.column("father_name", sa.String(255)),
        sa.column("financas_party_id"),
        sa.column("whatsapp_contact_id"),
    )

    rows = bind.execute(
        sa.select(
            pessoas_tbl.c.id,
            pessoas_tbl.c.name,
            pessoas_tbl.c.profile_name,
            pessoas_tbl.c.mother_name,
            pessoas_tbl.c.father_name,
            pessoas_tbl.c.financas_party_id,
            pessoas_tbl.c.whatsapp_contact_id,
        )
    ).fetchall()

    # Espelhos vinculados: person_id -> (name, effective_profile_name)
    person_mirrors: dict[object, tuple[str, str]] = {}
    party_mirrors: dict[object, tuple[str, str]] = {}
    contact_id_mirrors: dict[object, str] = {}

    for row in rows:
        pid, cur_name, cur_profile, cur_mother, cur_father, party_id, wa_contact_id = row
        norm_name = (_norm_upper(cur_name) or "")[:255]
        norm_profile = _norm_upper(cur_profile)
        new_profile = norm_profile[:255] if norm_profile else None
        norm_mother = _norm_upper(cur_mother)
        new_mother = norm_mother[:255] if norm_mother else None
        norm_father = _norm_upper(cur_father)
        new_father = norm_father[:255] if norm_father else None

        if (
            norm_name != cur_name
            or new_profile != cur_profile
            or new_mother != cur_mother
            or new_father != cur_father
        ):
            bind.execute(
                sa.update(pessoas_tbl)
                .where(pessoas_tbl.c.id == pid)
                .values(
                    name=norm_name,
                    profile_name=new_profile,
                    mother_name=new_mother,
                    father_name=new_father,
                )
            )

        eff_profile = (new_profile or norm_name).strip()
        person_mirrors[pid] = (norm_name, eff_profile)
        if party_id is not None:
            party_mirrors[party_id] = (norm_name[:160], eff_profile[:160])
        if wa_contact_id is not None and eff_profile:
            contact_id_mirrors[wa_contact_id] = eff_profile[:160]

    if "financas_parties" in tables and party_mirrors:
        parties_tbl = sa.table(
            "financas_parties",
            sa.column("id"),
            sa.column("name", sa.String(160)),
            sa.column("trade_name", sa.String(160)),
        )
        party_rows = bind.execute(
            sa.select(parties_tbl.c.id, parties_tbl.c.name, parties_tbl.c.trade_name).where(
                parties_tbl.c.id.in_(list(party_mirrors.keys()))
            )
        ).fetchall()
        for party_id, cur_p_name, cur_trade in party_rows:
            target_name, target_trade = party_mirrors[party_id]
            if cur_p_name != target_name or cur_trade != target_trade:
                bind.execute(
                    sa.update(parties_tbl)
                    .where(parties_tbl.c.id == party_id)
                    .values(name=target_name, trade_name=target_trade)
                )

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
    # Normalização de caixa é irreversível sem perda da capitalização original.
    pass
