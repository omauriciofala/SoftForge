#!/usr/bin/env python3
"""ETL idempotente para importação de Pessoas e Grupos de app.redepronta.com (rp_pro_db).

Lê um arquivo JSON exportado de `rp_pro_db` (`provider_id = 2` — REDE PRONTA, registros ativos),
mescla *in-place* com cadastros já existentes no Workspace alvo (por UUID determinístico,
CPF/CNPJ, e-mail de pessoa/usuário ou nome completo normalizado), preserva tipos (`PF`, `PJ`,
`ND`) e os 9 papéis exatamente fiéis ao legado, importa `persons_groups` / `persons_groups_rel`,
mapeia cidades/IBGE (`occur_cities`) e sincroniza vínculos nativos com `Conversa` e `Finanças`.

Exemplo de execução dentro do container da API:
  docker cp tools/scripts/import_redepronta_persons.py softforge-dev-api:/tmp/import_redepronta_persons.py
  docker cp /tmp/rp_pro_persons_export.json softforge-dev-api:/tmp/rp_pro_persons_export.json
  docker exec -w /app softforge-dev-api python /tmp/import_redepronta_persons.py \\
    --json-path /tmp/rp_pro_persons_export.json --workspace-slug rdp --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import re
import sys
import unicodedata
import uuid
from pathlib import Path
from typing import Any

for cand in (Path("/app"), Path(__file__).resolve().parent.parent.parent / "apps" / "api"):
    if (cand / "src").is_dir() and str(cand) not in sys.path:
        sys.path.insert(0, str(cand))


def normalize_digits(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\D+", "", str(raw))


def normalize_text_key(raw: str | None) -> str:
    if not raw:
        return ""
    ascii_str = (
        unicodedata.normalize("NFKD", str(raw))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"\s+", " ", ascii_str.strip().upper())


def clean_str(val: Any, max_len: int | None = None) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    return s[:max_len] if max_len is not None else s


def parse_date_safe(val: Any, fallback: dt.date | None = None) -> dt.date | None:
    if isinstance(val, dt.datetime):
        return val.date()
    if isinstance(val, dt.date):
        return val
    s = clean_str(val)
    if not s or s.startswith("0000-00-00"):
        return fallback
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        return fallback


def map_legacy_status(raw_status: Any) -> str:
    norm = (clean_str(raw_status) or "Ativo").lower()
    if norm == "inativo":
        return "inactive"
    if norm in {"suspenso", "bloqueado"}:
        return "blocked"
    return "active"


def legacy_person_uuid(workspace_id: uuid.UUID, legacy_id: int) -> uuid.UUID:
    return uuid.uuid5(workspace_id, f"redepronta:person:{legacy_id}")


def legacy_group_uuid(workspace_id: uuid.UUID, legacy_id: int) -> uuid.UUID:
    return uuid.uuid5(workspace_id, f"redepronta:person_group:{legacy_id}")


async def run_import(
    json_path: Path,
    workspace_slug: str,
    workspace_id_override: str | None,
    dry_run: bool,
) -> dict[str, Any]:
    from sqlalchemy import select

    from src.core.database import AsyncSessionLocal, discover_and_import_models
    from src.slices.auth.models import User
    from src.slices.conversa.models import ConversaContact
    from src.slices.financas.models import FinancasParty
    from src.slices.pessoas.models import (
        PessoasGroup,
        PessoasPerson,
        PessoasPersonGroupLink,
    )
    from src.slices.pessoas.service import PessoasService
    from src.slices.workspaces.models import Workspace

    discover_and_import_models()

    raw_payload = json.loads(json_path.read_text(encoding="utf-8"))
    legacy_persons: list[dict[str, Any]] = list(raw_payload.get("persons") or [])
    legacy_groups: list[dict[str, Any]] = list(raw_payload.get("groups") or [])
    legacy_group_links: list[dict[str, Any]] = list(raw_payload.get("group_links") or [])

    pessoas_service = PessoasService()

    async with AsyncSessionLocal() as db:
        if workspace_id_override:
            ws_uuid = uuid.UUID(workspace_id_override)
            ws = await db.scalar(select(Workspace).where(Workspace.id == ws_uuid))
        else:
            ws = await db.scalar(
                select(Workspace).where(Workspace.slug == workspace_slug)
            )
        if ws is None:
            raise RuntimeError(
                f"Workspace não encontrado (slug={workspace_slug!r}, id={workspace_id_override!r})."
            )

        workspace_id = ws.id

        if not dry_run:
            await pessoas_service.ensure_seed_and_sync(db, workspace_id)

        # 1. Grupos de Pessoas (persons_groups)
        existing_groups = list(
            (
                await db.scalars(
                    select(PessoasGroup).where(
                        PessoasGroup.workspace_id == workspace_id,
                        PessoasGroup.is_trashed.is_(False),
                    )
                )
            ).all()
        )
        group_by_id: dict[uuid.UUID, PessoasGroup] = {g.id: g for g in existing_groups}
        group_by_name: dict[str, PessoasGroup] = {
            normalize_text_key(g.name): g for g in existing_groups
        }
        legacy_group_map: dict[int, uuid.UUID] = {}
        groups_created = 0
        groups_matched = 0

        for lg in legacy_groups:
            lg_id = int(lg["id"])
            lg_name = clean_str(lg.get("name"), 160)
            if not lg_name:
                continue
            det_gid = legacy_group_uuid(workspace_id, lg_id)
            norm_gname = normalize_text_key(lg_name)
            matched_grp = group_by_id.get(det_gid) or group_by_name.get(norm_gname)
            if matched_grp is not None:
                legacy_group_map[lg_id] = matched_grp.id
                groups_matched += 1
            else:
                new_grp = PessoasGroup(
                    id=det_gid,
                    workspace_id=workspace_id,
                    name=lg_name,
                    description="Grupo importado de app.redepronta.com",
                    color="#206bc4",
                    status=bool(lg.get("status", 1)),
                )
                db.add(new_grp)
                group_by_id[new_grp.id] = new_grp
                group_by_name[norm_gname] = new_grp
                legacy_group_map[lg_id] = new_grp.id
                groups_created += 1

        await db.flush()

        # 2. Carrega estado atual de Pessoas, Users, ConversaContact e FinancasParty no Workspace
        all_persons = list(
            (
                await db.scalars(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id
                    )
                )
            ).all()
        )
        active_persons = [p for p in all_persons if not p.is_trashed]
        max_code = max((p.code for p in all_persons), default=0)

        user_ids = [p.user_id for p in active_persons if p.user_id is not None]
        user_email_by_id: dict[uuid.UUID, str] = {}
        if user_ids:
            u_rows = (
                await db.scalars(select(User).where(User.id.in_(user_ids)))
            ).all()
            user_email_by_id = {
                u.id: (u.email or "").strip().lower() for u in u_rows if u.email
            }

        # Índices para pareamento determinístico in-place
        person_by_id: dict[uuid.UUID, PessoasPerson] = {p.id: p for p in active_persons}
        person_by_doc: dict[str, PessoasPerson] = {}
        person_by_email: dict[str, list[PessoasPerson]] = {}
        person_by_name: dict[str, list[PessoasPerson]] = {}

        for p in active_persons:
            p_doc = normalize_digits(p.doc_num)
            if len(p_doc) >= 11 and p_doc not in person_by_doc:
                person_by_doc[p_doc] = p

            emails_for_p = set()
            if p.ct_main_email and p.ct_main_email.strip():
                emails_for_p.add(p.ct_main_email.strip().lower())
            if p.user_id and p.user_id in user_email_by_id:
                emails_for_p.add(user_email_by_id[p.user_id])
            for em in emails_for_p:
                person_by_email.setdefault(em, []).append(p)

            nkey = normalize_text_key(p.name)
            if nkey:
                person_by_name.setdefault(nkey, []).append(p)

        # Índice O(1) de ConversaContact por dígitos de telefone
        contacts = list(
            (
                await db.scalars(
                    select(ConversaContact).where(
                        ConversaContact.workspace_id == workspace_id
                    )
                )
            ).all()
        )
        contact_by_digits: dict[str, ConversaContact] = {}
        for c in contacts:
            for raw_ph in (c.phone, c.wa_identity):
                d = normalize_digits(raw_ph)
                if len(d) >= 10:
                    contact_by_digits.setdefault(d, c)
                    contact_by_digits.setdefault(d[-10:], c)

        # Índice de FinancasParty existente
        parties = list(
            (
                await db.scalars(
                    select(FinancasParty).where(
                        FinancasParty.workspace_id == workspace_id
                    )
                )
            ).all()
        )
        party_by_id: dict[uuid.UUID, FinancasParty] = {pt.id: pt for pt in parties}
        party_by_doc: dict[str, FinancasParty] = {
            normalize_digits(pt.document): pt
            for pt in parties
            if normalize_digits(pt.document)
        }

        claimed_person_ids: set[uuid.UUID] = set()
        legacy_person_map: dict[int, uuid.UUID] = {}

        created_count = 0
        merged_count = 0
        merged_details: list[dict[str, Any]] = []
        whatsapp_linked_now = 0
        financas_synced_now = 0

        for row in legacy_persons:
            leg_id = int(row["id"])
            det_pid = legacy_person_uuid(workspace_id, leg_id)

            eff_name = (
                clean_str(row.get("name"), 255)
                or clean_str(row.get("pf_name"), 255)
                or clean_str(row.get("pj_company_name"), 255)
                or clean_str(row.get("profile_name"), 255)
                or f"Pessoa #{leg_id}"
            )
            eff_profile = (
                clean_str(row.get("profile_name"), 255)
                or clean_str(row.get("pj_trading_name"), 255)
                or eff_name
            )
            doc_digits = normalize_digits(
                row.get("doc_num") or row.get("pf_cpf") or row.get("pj_cnpj")
            )
            eff_doc = doc_digits if doc_digits else None

            raw_type = clean_str(row.get("person_type"), 10) or "ND"
            eff_type = raw_type if raw_type in {"PF", "PJ", "ND"} else "ND"
            eff_status = map_legacy_status(row.get("status"))
            eff_reg_date = (
                parse_date_safe(row.get("register_date"))
                or parse_date_safe(row.get("created_at"))
                or dt.date.today()
            )

            eff_email = clean_str(row.get("ct_main_email"), 255)
            eff_email_lower = eff_email.lower() if eff_email else None
            eff_website = clean_str(row.get("ct_website_url"), 255)
            eff_mobile = clean_str(row.get("ct_mobile_phone"), 40)
            eff_wa = clean_str(row.get("ct_whatsapp_phone"), 40) or eff_mobile
            eff_landline = clean_str(row.get("ct_landline_phone"), 40)

            eff_pf_rg = clean_str(row.get("pf_rg"), 30)
            eff_pf_birth = parse_date_safe(row.get("pf_birth_date"))
            eff_pf_gender = clean_str(row.get("pf_gender"), 40)
            eff_mother = clean_str(row.get("mother_name"), 255)
            eff_father = clean_str(row.get("father_name"), 255)
            eff_birth_place = clean_str(row.get("place_of_birth"), 120)
            eff_edu = clean_str(row.get("education_level_desc"), 80)
            eff_marital = clean_str(row.get("marital_status_desc"), 60)

            eff_pj_ie = clean_str(row.get("pj_state_number"), 40)
            eff_pj_im = clean_str(row.get("pj_city_number"), 40)
            eff_pj_found = parse_date_safe(row.get("pj_foundation_date"))

            eff_postcode = clean_str(row.get("addr_postcode"), 20)
            eff_street = clean_str(row.get("addr_street"), 255)
            eff_number = clean_str(row.get("addr_number"), 40)
            eff_complement = clean_str(row.get("addr_complement"), 255)
            eff_neigh = clean_str(row.get("addr_neighborhood"), 120)
            eff_city = clean_str(row.get("occur_city_name"), 120)
            eff_state = clean_str(row.get("occur_state_code"), 10)
            eff_ibge = clean_str(row.get("occur_ibge_code"), 20)

            r_customer = bool(row.get("is_customer"))
            r_supplier = bool(row.get("is_supplier"))
            r_employee = bool(row.get("is_employee"))
            r_outsourced = bool(row.get("is_outsourced"))
            r_seller = bool(row.get("is_seller"))
            r_driver = bool(row.get("is_driver"))
            r_carrier = bool(row.get("is_carrier"))
            r_requester = bool(row.get("is_requester"))
            r_user = bool(row.get("is_user"))

            # Pareamento determinístico: 0) UUID determinístico, 1) CPF/CNPJ, 2) E-mail, 3) Nome exato
            matched: PessoasPerson | None = None
            match_reason = ""

            cand_id = person_by_id.get(det_pid)
            if cand_id is not None and cand_id.id not in claimed_person_ids:
                matched = cand_id
                match_reason = "deterministic_uuid"

            if matched is None and eff_doc and len(eff_doc) >= 11:
                cand_doc = person_by_doc.get(eff_doc)
                if cand_doc is not None and cand_doc.id not in claimed_person_ids:
                    matched = cand_doc
                    match_reason = f"doc_num:{eff_doc}"

            if matched is None and eff_email_lower:
                for cand_em in person_by_email.get(eff_email_lower, []):
                    if cand_em.id in claimed_person_ids:
                        continue
                    existing_doc = normalize_digits(cand_em.doc_num)
                    if existing_doc and eff_doc and existing_doc != eff_doc:
                        continue
                    matched = cand_em
                    match_reason = f"email:{eff_email_lower}"
                    break

            if matched is None:
                norm_n = normalize_text_key(eff_name)
                for cand_nm in person_by_name.get(norm_n, []):
                    if cand_nm.id in claimed_person_ids:
                        continue
                    existing_doc = normalize_digits(cand_nm.doc_num)
                    if existing_doc and eff_doc and existing_doc != eff_doc:
                        continue
                    matched = cand_nm
                    match_reason = f"name:{norm_n}"
                    break

            if matched is not None:
                claimed_person_ids.add(matched.id)
                legacy_person_map[leg_id] = matched.id
                prev_name = matched.name

                matched.name = eff_name
                matched.profile_name = eff_profile
                if eff_doc and not normalize_digits(matched.doc_num):
                    matched.doc_num = eff_doc
                    person_by_doc[eff_doc] = matched
                matched.person_type = eff_type

                # Preserva campos já preenchidos no destino quando o legado vier nulo
                if eff_pf_rg:
                    matched.pf_rg = eff_pf_rg
                if eff_pf_birth:
                    matched.pf_birth_date = eff_pf_birth
                if eff_pf_gender:
                    matched.pf_gender = eff_pf_gender
                if eff_mother:
                    matched.mother_name = eff_mother
                if eff_father:
                    matched.father_name = eff_father
                if eff_birth_place:
                    matched.place_of_birth = eff_birth_place
                if eff_edu:
                    matched.education_level = eff_edu
                if eff_marital:
                    matched.marital_status = eff_marital

                if eff_pj_ie:
                    matched.pj_state_number = eff_pj_ie
                if eff_pj_im:
                    matched.pj_city_number = eff_pj_im
                if eff_pj_found:
                    matched.pj_foundation_date = eff_pj_found

                if eff_email and not clean_str(matched.ct_main_email):
                    matched.ct_main_email = eff_email
                if eff_website:
                    matched.ct_website_url = eff_website
                if eff_mobile and not clean_str(matched.ct_mobile_phone):
                    matched.ct_mobile_phone = eff_mobile
                if eff_wa and not clean_str(matched.ct_whatsapp_phone):
                    matched.ct_whatsapp_phone = eff_wa
                if eff_landline and not clean_str(matched.ct_landline_phone):
                    matched.ct_landline_phone = eff_landline

                if eff_postcode:
                    matched.addr_postcode = eff_postcode
                if eff_street:
                    matched.addr_street = eff_street
                if eff_number:
                    matched.addr_number = eff_number
                if eff_complement:
                    matched.addr_complement = eff_complement
                if eff_neigh:
                    matched.addr_neighborhood = eff_neigh
                if eff_city:
                    matched.addr_city = eff_city
                if eff_state:
                    matched.addr_state = eff_state
                if eff_ibge:
                    matched.addr_ibge_code = eff_ibge

                # Papéis: preserva True já existentes (ex.: Owner/Suprimentos) + soma papéis do legado
                matched.is_customer = bool(matched.is_customer or r_customer)
                matched.is_supplier = bool(matched.is_supplier or r_supplier)
                matched.is_employee = bool(matched.is_employee or r_employee)
                matched.is_outsourced = bool(matched.is_outsourced or r_outsourced)
                matched.is_seller = bool(matched.is_seller or r_seller)
                matched.is_driver = bool(matched.is_driver or r_driver)
                matched.is_carrier = bool(matched.is_carrier or r_carrier)
                matched.is_requester = bool(matched.is_requester or r_requester)
                matched.is_user = bool(
                    matched.is_user or matched.user_id is not None or r_user
                )

                target_person = matched
                merged_count += 1
                merged_details.append(
                    {
                        "legacy_id": leg_id,
                        "person_id": str(matched.id),
                        "code": matched.code,
                        "previous_name": prev_name,
                        "merged_name": matched.name,
                        "match_reason": match_reason,
                    }
                )
            else:
                max_code += 1
                new_person = PessoasPerson(
                    id=det_pid,
                    workspace_id=workspace_id,
                    code=max_code,
                    name=eff_name,
                    profile_name=eff_profile,
                    doc_num=eff_doc,
                    person_type=eff_type,
                    status=eff_status,
                    register_date=eff_reg_date,
                    pf_rg=eff_pf_rg,
                    pf_birth_date=eff_pf_birth,
                    pf_gender=eff_pf_gender,
                    mother_name=eff_mother,
                    father_name=eff_father,
                    place_of_birth=eff_birth_place,
                    education_level=eff_edu,
                    marital_status=eff_marital,
                    pj_state_number=eff_pj_ie,
                    pj_city_number=eff_pj_im,
                    pj_foundation_date=eff_pj_found,
                    ct_main_email=eff_email,
                    ct_website_url=eff_website,
                    ct_mobile_phone=eff_mobile,
                    ct_whatsapp_phone=eff_wa,
                    ct_landline_phone=eff_landline,
                    addr_postcode=eff_postcode,
                    addr_street=eff_street,
                    addr_number=eff_number,
                    addr_complement=eff_complement,
                    addr_neighborhood=eff_neigh,
                    addr_city=eff_city,
                    addr_state=eff_state,
                    addr_ibge_code=eff_ibge,
                    is_customer=r_customer,
                    is_supplier=r_supplier,
                    is_employee=r_employee,
                    is_outsourced=r_outsourced,
                    is_seller=r_seller,
                    is_driver=r_driver,
                    is_carrier=r_carrier,
                    is_requester=r_requester,
                    is_user=r_user,
                )
                db.add(new_person)
                claimed_person_ids.add(new_person.id)
                legacy_person_map[leg_id] = new_person.id
                person_by_id[new_person.id] = new_person
                if eff_doc and len(eff_doc) >= 11:
                    person_by_doc[eff_doc] = new_person
                target_person = new_person
                created_count += 1

            # Sincroniza ConversaContact (O(1))
            if not target_person.whatsapp_contact_id:
                for ph in (target_person.ct_whatsapp_phone, target_person.ct_mobile_phone):
                    d = normalize_digits(ph)
                    if len(d) >= 10:
                        matched_c = contact_by_digits.get(d) or contact_by_digits.get(d[-10:])
                        if matched_c is not None:
                            target_person.whatsapp_contact_id = matched_c.id
                            whatsapp_linked_now += 1
                            break

            # Sincroniza FinancasParty (Clientes / Fornecedores / já vinculados)
            if (
                target_person.is_customer
                or target_person.is_supplier
                or target_person.financas_party_id
            ):
                party: FinancasParty | None = None
                if target_person.financas_party_id:
                    party = party_by_id.get(target_person.financas_party_id)
                t_doc = normalize_digits(target_person.doc_num)
                if party is None and t_doc:
                    party = party_by_doc.get(t_doc)
                if party is None:
                    party = FinancasParty(
                        workspace_id=workspace_id,
                        name=target_person.name[:160],
                        trade_name=(target_person.profile_name or target_person.name)[:160],
                        person_type="PJ" if target_person.person_type == "PJ" else "PF",
                        document=target_person.doc_num,
                        is_customer=bool(target_person.is_customer),
                        is_supplier=bool(target_person.is_supplier),
                        phone=(
                            target_person.ct_whatsapp_phone
                            or target_person.ct_mobile_phone
                            or target_person.ct_landline_phone
                        ),
                        email=target_person.ct_main_email,
                        city=target_person.addr_city,
                        uf=target_person.addr_state,
                        status=target_person.status == "active" and not target_person.is_trashed,
                    )
                    db.add(party)
                    await db.flush()
                    party_by_id[party.id] = party
                    if t_doc:
                        party_by_doc[t_doc] = party
                    target_person.financas_party_id = party.id
                    financas_synced_now += 1
                else:
                    party.name = target_person.name[:160]
                    party.trade_name = (target_person.profile_name or target_person.name)[:160]
                    party.person_type = "PJ" if target_person.person_type == "PJ" else "PF"
                    party.document = target_person.doc_num
                    party.is_customer = bool(target_person.is_customer)
                    party.is_supplier = bool(target_person.is_supplier)
                    party.phone = (
                        target_person.ct_whatsapp_phone
                        or target_person.ct_mobile_phone
                        or target_person.ct_landline_phone
                    )
                    party.email = target_person.ct_main_email
                    party.city = target_person.addr_city
                    party.uf = target_person.addr_state
                    party.status = target_person.status == "active" and not target_person.is_trashed
                    target_person.financas_party_id = party.id
                    financas_synced_now += 1

        await db.flush()

        # 3. Vínculos N:N Pessoa <-> Grupo (persons_groups_rel)
        link_rows = (
            await db.execute(
                select(
                    PessoasPersonGroupLink.person_id,
                    PessoasPersonGroupLink.group_id,
                ).where(PessoasPersonGroupLink.workspace_id == workspace_id)
            )
        ).all()
        existing_links: set[tuple[uuid.UUID, uuid.UUID]] = {
            (r[0], r[1]) for r in link_rows
        }
        links_created = 0
        for rel in legacy_group_links:
            pid = legacy_person_map.get(int(rel["person_id"]))
            gid = legacy_group_map.get(int(rel["group_id"]))
            if pid and gid and (pid, gid) not in existing_links:
                db.add(
                    PessoasPersonGroupLink(
                        workspace_id=workspace_id,
                        person_id=pid,
                        group_id=gid,
                    )
                )
                existing_links.add((pid, gid))
                links_created += 1

        await db.flush()

        summary: dict[str, Any] = {
            "mode": "DRY-RUN" if dry_run else "COMMITTED",
            "workspace_id": str(workspace_id),
            "workspace_name": ws.name,
            "workspace_slug": ws.slug,
            "legacy_persons_input": len(legacy_persons),
            "persons_created": created_count,
            "persons_merged_in_place": merged_count,
            "groups_created": groups_created,
            "groups_matched": groups_matched,
            "group_links_created": links_created,
            "whatsapp_contacts_linked": whatsapp_linked_now,
            "financas_parties_synced": financas_synced_now,
            "merged_details": merged_details,
        }

        if dry_run:
            await db.rollback()
        else:
            await db.commit()
            boot = await pessoas_service.get_bootstrap(db, workspace_id)
            summary["post_commit_kpis"] = boot.kpis.model_dump()

        return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Importa Pessoas e Grupos de app.redepronta.com para o SoftForge."
    )
    parser.add_argument(
        "--json-path",
        required=True,
        help="Caminho do arquivo JSON exportado de rp_pro_db.",
    )
    parser.add_argument(
        "--workspace-slug",
        default="rdp",
        help="Slug do Workspace destino (padrão: rdp).",
    )
    parser.add_argument(
        "--workspace-id",
        default=None,
        help="UUID explícito do Workspace destino (opcional).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula toda a reconciliação e faz rollback sem gravar nada no banco.",
    )
    args = parser.parse_args()

    result = asyncio.run(
        run_import(
            json_path=Path(args.json_path),
            workspace_slug=args.workspace_slug,
            workspace_id_override=args.workspace_id,
            dry_run=bool(args.dry_run),
        )
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
