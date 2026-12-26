from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.phone_utils import (
    extract_contact_canonical_phone,
    is_whatsapp_lid,
    normalize_br_phone_canonical,
    phones_are_equivalent,
)
from src.core.slugs import generate_unique_slug, make_unique_slug, try_parse_uuid
from src.core.text import matches_search, normalize_search_text
from src.slices.auth.models import User

try:
    from src.slices.conversa.models import ConversaContact
except ModuleNotFoundError:  # pragma: no cover - quando conversa é podada
    ConversaContact = None  # type: ignore[assignment,misc]

try:
    from src.slices.financas.models import FinancasEntry, FinancasParty
except ModuleNotFoundError:  # pragma: no cover - quando financas é podada
    FinancasEntry = None  # type: ignore[assignment,misc]
    FinancasParty = None  # type: ignore[assignment,misc]

from src.slices.pessoas.models import (
    PessoasFinancialAccount,
    PessoasGroup,
    PessoasPerson,
    PessoasPersonGroupLink,
    PessoasRegistrationInvite,
    normalize_person_name_upper,
)
from src.slices.pessoas.schemas import (
    ALLOWED_INVITE_ROLES,
    PessoasBootstrapResponse,
    PessoasDependenciesResponse,
    PessoasDependencyItem,
    PessoasFinancialAccountCreate,
    PessoasFinancialAccountRead,
    PessoasFinancialAccountUpdate,
    PessoasGroupCreate,
    PessoasGroupRead,
    PessoasGroupSummary,
    PessoasGroupUpdate,
    PessoasInviteCreate,
    PessoasInviteRead,
    PessoasMoveRequest,
    PessoasMoveResponse,
    PessoasMyAddressRead,
    PessoasMyAddressUpdate,
    PessoasOrganizationContactRef,
    PessoasOverviewKPIs,
    PessoasPersonCreate,
    PessoasPersonRead,
    PessoasPersonUpdate,
    PessoasPublicInviteInfo,
    PessoasPublicRegistrationPayload,
    PessoasPublicRegistrationResponse,
    is_valid_cpf_cnpj,
)
from src.slices.storage.models import StorageFilePersonLink, StoredFile
from src.slices.workspaces.models import (
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
    WorkspaceRoleDefinition,
)
from src.slices.workspaces.service import (
    get_workspace_slice_settings,
    sync_workspace_members_with_persons,
)

EDUCATION_LEVELS: list[str] = [
    "Ensino Fundamental Incompleto",
    "Ensino Fundamental Completo",
    "Ensino Médio Incompleto",
    "Ensino Médio Completo",
    "Ensino Técnico",
    "Ensino Superior Incompleto",
    "Ensino Superior Completo",
    "Pós-Graduação / MBA",
    "Mestrado / Doutorado",
]

MARITAL_STATUSES: list[str] = [
    "Solteiro(a)",
    "Casado(a)",
    "União Estável",
    "Divorciado(a)",
    "Separado(a)",
    "Viúvo(a)",
]


def _is_basic_valid_email(value: str) -> bool:
    """Valida formato básico de e-mail em tempo linear O(n), sem regex sujeita a ReDoS."""
    if not value or len(value) > 320 or any(ch.isspace() for ch in value):
        return False
    local, sep, domain = value.partition("@")
    if not sep or not local or "@" in domain:
        return False
    dot_idx = domain.rfind(".")
    return 0 < dot_idx < len(domain) - 1


def normalize_digits(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\D+", "", raw)


_SHORT_INVITE_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def infer_person_type(doc_num: str | None, explicit_type: str | None = None) -> str:
    digits = normalize_digits(doc_num)
    if len(digits) == 11:
        return "PF"
    if len(digits) == 14:
        return "PJ"
    if explicit_type in {"PF", "PJ", "ND"}:
        return explicit_type
    return "ND"


class PessoasService:
    """Serviço de domínio do App Pessoas — Cadastro Único PF/PJ e Base Mestra Bidirecional."""

    async def ensure_seed_and_sync(self, db: AsyncSession, workspace_id: uuid.UUID) -> None:
        # 1. Seed default groups if empty
        existing_groups_count = await db.scalar(
            select(func.count(PessoasGroup.id)).where(PessoasGroup.workspace_id == workspace_id)
        )
        if not existing_groups_count:
            default_groups = [
                PessoasGroup(
                    workspace_id=workspace_id,
                    name="Clientes Corporativos (B2B)",
                    description="Empresas e contratos corporativos ativos",
                    color="#206bc4",
                    status=True,
                ),
                PessoasGroup(
                    workspace_id=workspace_id,
                    name="Fornecedores Homologados",
                    description="Parceiros de tecnologia, infraestrutura e insumos",
                    color="#2fb344",
                    status=True,
                ),
                PessoasGroup(
                    workspace_id=workspace_id,
                    name="Equipe Técnica & Operações",
                    description="Colaboradores internos, engenheiros e técnicos de campo",
                    color="#f76707",
                    status=True,
                ),
                PessoasGroup(
                    workspace_id=workspace_id,
                    name="Parceiros & Terceirizados",
                    description="Prestadores de serviço credenciados e representantes",
                    color="#ae3ec9",
                    status=True,
                ),
            ]
            db.add_all(default_groups)
            await db.flush()

        # 2. Import / Sync any existing FinancasParty records not yet in PessoasPerson
        parties = (
            (
                await db.scalars(
                    select(FinancasParty).where(FinancasParty.workspace_id == workspace_id)
                )
            ).all()
            if FinancasParty is not None
            else []
        )
        existing_persons = list(
            (
                await db.scalars(
                    select(PessoasPerson).where(PessoasPerson.workspace_id == workspace_id)
                )
            ).all()
        )

        by_party_id = {p.financas_party_id: p for p in existing_persons if p.financas_party_id}
        by_doc = {normalize_digits(p.doc_num): p for p in existing_persons if normalize_digits(p.doc_num)}
        max_code = max((p.code for p in existing_persons), default=100)
        existing_slugs = {
            p.slug.strip().lower()
            for p in existing_persons
            if getattr(p, "slug", None) and p.slug.strip()
        }

        changed = False
        for party in parties:
            doc_digits = normalize_digits(party.document)
            matched = by_party_id.get(party.id) or (by_doc.get(doc_digits) if doc_digits else None)
            if matched:
                if not matched.financas_party_id:
                    matched.financas_party_id = party.id
                    changed = True
                if party.is_customer and not matched.is_customer:
                    matched.is_customer = True
                    changed = True
                if party.is_supplier and not matched.is_supplier:
                    matched.is_supplier = True
                    changed = True
            else:
                max_code += 1
                party_upper_name = (normalize_person_name_upper(party.name) or "")[:255]
                party_upper_trade = (
                    normalize_person_name_upper(party.trade_name) or party_upper_name
                )[:255]
                new_slug = make_unique_slug(
                    party_upper_name or party.name,
                    existing_slugs,
                    max_length=180,
                    fallback=f"pessoa-{max_code}",
                )
                existing_slugs.add(new_slug.lower())
                new_person = PessoasPerson(
                    workspace_id=workspace_id,
                    code=max_code,
                    name=party_upper_name,
                    slug=new_slug,
                    profile_name=party_upper_trade,
                    doc_num=doc_digits or None,
                    person_type=infer_person_type(doc_digits, party.person_type),
                    status="active" if party.status else "inactive",
                    register_date=date.today(),
                    ct_main_email=party.email,
                    ct_mobile_phone=party.phone,
                    ct_whatsapp_phone=party.phone,
                    addr_city=party.city,
                    addr_state=party.uf,
                    is_customer=bool(party.is_customer),
                    is_supplier=bool(party.is_supplier),
                    financas_party_id=party.id,
                )
                if party.name != new_person.name[:160]:
                    party.name = new_person.name[:160]
                target_trade = (new_person.profile_name or new_person.name)[:160]
                if party.trade_name != target_trade:
                    party.trade_name = target_trade
                db.add(new_person)
                existing_persons.append(new_person)
                by_party_id[party.id] = new_person
                if doc_digits:
                    by_doc[doc_digits] = new_person
                changed = True

        # 3. Sync Workspace Members <-> PessoasPerson (1:1 user_id + is_user)
        synced_members = await sync_workspace_members_with_persons(db, workspace_id)
        if synced_members:
            existing_persons = list(
                (
                    await db.scalars(
                        select(PessoasPerson).where(PessoasPerson.workspace_id == workspace_id)
                    )
                ).all()
            )
            changed = True

        # 4. Reconciliação 1:1 dos vínculos explícitos PessoasPerson <-> ConversaContact
        # (Contatos do Conversa podem existir sem Pessoa vinculada; não faz auto-vínculo silencioso por telefone)
        if ConversaContact is not None:
            contacts = (
                await db.scalars(
                    select(ConversaContact).where(ConversaContact.workspace_id == workspace_id)
                )
            ).all()
            contact_by_id = {c.id: c for c in contacts}
            person_by_id = {p.id: p for p in existing_persons if not p.is_trashed}

            for person in existing_persons:
                if person.whatsapp_contact_id:
                    linked_c = contact_by_id.get(person.whatsapp_contact_id)
                    if linked_c is None:
                        person.whatsapp_contact_id = None
                        if person.is_contact:
                            person.is_contact = False
                        changed = True
                    elif not person.is_trashed:
                        if not person.is_contact:
                            person.is_contact = True
                            changed = True
                        if linked_c.person_id != person.id:
                            linked_c.person_id = person.id
                            changed = True

            for c in contacts:
                if c.person_id:
                    linked_p = person_by_id.get(c.person_id)
                    if linked_p is None:
                        c.person_id = None
                        changed = True
                    elif linked_p.whatsapp_contact_id is None:
                        linked_p.whatsapp_contact_id = c.id
                        linked_p.is_contact = True
                        changed = True

        if changed:
            await db.commit()

    async def _auto_link_free_conversa_contact_for_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person: PessoasPerson,
    ) -> None:
        """Auto-vincula 1:1 um contato livre por equivalência de telefone BR / WhatsApp sem roubar vínculo."""
        if ConversaContact is None or person.is_trashed or person.whatsapp_contact_id is not None:
            return

        candidate_phones = [
            p.strip()
            for p in (person.ct_whatsapp_phone, person.ct_mobile_phone)
            if p and p.strip() and not is_whatsapp_lid(p) and normalize_br_phone_canonical(p)
        ]
        if not candidate_phones:
            return

        free_contacts = list(
            (
                await db.scalars(
                    select(ConversaContact).where(
                        ConversaContact.workspace_id == workspace_id,
                        ConversaContact.person_id.is_(None),
                    )
                )
            ).all()
        )
        if not free_contacts:
            return

        occupied_rows = (
            await db.scalars(
                select(PessoasPerson.whatsapp_contact_id).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                    PessoasPerson.whatsapp_contact_id.is_not(None),
                    PessoasPerson.id != person.id,
                )
            )
        ).all()
        occupied_ids = {cid for cid in occupied_rows if cid is not None}
        free_contacts = [c for c in free_contacts if c.id not in occupied_ids]
        if not free_contacts:
            return

        matched_contacts: list[ConversaContact] = []
        for cand in free_contacts:
            cand_vals = (
                getattr(cand, "canonical_phone", None),
                cand.phone,
                None if is_whatsapp_lid(cand.wa_identity) else cand.wa_identity,
                None if is_whatsapp_lid(cand.wa_user_id) else cand.wa_user_id,
            )
            if any(
                val and phones_are_equivalent(cp, val)
                for cp in candidate_phones
                for val in cand_vals
            ):
                matched_contacts.append(cand)

        if not matched_contacts:
            try:
                from src.slices.conversa.schemas import WhatsAppNumberCheckRequest
                from src.slices.conversa.service import check_whatsapp_numbers

                check_res = await check_whatsapp_numbers(
                    db,
                    workspace_id,
                    WhatsAppNumberCheckRequest(phones=candidate_phones),
                )
                resolved_jids = {
                    (item.jid or "").strip().lower()
                    for item in check_res.results
                    if item.is_registered and item.jid
                }
                if resolved_jids:
                    for cand in free_contacts:
                        c_ident = (cand.wa_identity or "").strip().lower()
                        c_uid = (cand.wa_user_id or "").strip().lower()
                        if (c_ident and c_ident in resolved_jids) or (
                            c_uid and c_uid in resolved_jids
                        ):
                            matched_contacts.append(cand)
            except Exception:
                pass

        if len(matched_contacts) != 1:
            return

        target_contact = matched_contacts[0]
        target_contact.person_id = person.id
        person.whatsapp_contact_id = target_contact.id
        person.is_contact = True
        if self._is_raw_phone_or_placeholder(target_contact.name):
            target_contact.name = (person.profile_name or person.name).strip()[:160]
            target_contact.name_source = "manual"

        if (target_contact.channel or "").strip().lower() in ("whatsapp", "whatsapp_cloud"):
            eff_phone = extract_contact_canonical_phone(
                target_contact.phone, target_contact.wa_identity, target_contact.wa_user_id
            )
            if eff_phone and (
                not person.ct_whatsapp_phone
                or phones_are_equivalent(person.ct_whatsapp_phone, eff_phone)
            ):
                person.ct_whatsapp_phone = eff_phone

        try:
            from src.slices.conversa.service import (
                _sync_city_between_contact_and_person,
            )

            _sync_city_between_contact_and_person(
                target_contact,
                person,
                allow_contact_to_person=True,
                allow_person_to_contact=True,
            )
        except ModuleNotFoundError:  # pragma: no cover
            pass

    async def _sync_person_integrations(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person: PessoasPerson,
        unlink_contact_requested: bool = False,
        auto_link_contact: bool = True,
    ) -> None:
        """Sincroniza bidirecionalmente a Pessoa com `FinancasParty` e `ConversaContact` (1:1 explícito)."""
        # 1. Sync with FinancasParty when customer/supplier or already linked
        if FinancasParty is not None and (
            person.is_customer or person.is_supplier or person.financas_party_id
        ):
            party: FinancasParty | None = None
            if person.financas_party_id:
                party = await db.scalar(
                    select(FinancasParty).where(
                        FinancasParty.id == person.financas_party_id,
                        FinancasParty.workspace_id == workspace_id,
                    )
                )
            if not party and person.doc_num:
                party = await db.scalar(
                    select(FinancasParty).where(
                        FinancasParty.workspace_id == workspace_id,
                        FinancasParty.document == person.doc_num,
                    )
                )
            if not party:
                party = FinancasParty(
                    workspace_id=workspace_id,
                    name=person.name[:160],
                    trade_name=(person.profile_name or person.name)[:160],
                    person_type="PJ" if person.person_type == "PJ" else "PF",
                    document=person.doc_num,
                    is_customer=bool(person.is_customer),
                    is_supplier=bool(person.is_supplier),
                    phone=person.ct_whatsapp_phone or person.ct_mobile_phone or person.ct_landline_phone,
                    email=person.ct_main_email,
                    city=person.addr_city,
                    uf=person.addr_state,
                    status=person.status == "active" and not person.is_trashed,
                )
                db.add(party)
                await db.flush()
                person.financas_party_id = party.id
            else:
                party.name = person.name[:160]
                party.trade_name = (person.profile_name or person.name)[:160]
                party.person_type = "PJ" if person.person_type == "PJ" else "PF"
                party.document = person.doc_num
                party.is_customer = bool(person.is_customer)
                party.is_supplier = bool(person.is_supplier)
                party.phone = person.ct_whatsapp_phone or person.ct_mobile_phone or person.ct_landline_phone
                party.email = person.ct_main_email
                party.city = person.addr_city
                party.uf = person.addr_state
                party.status = person.status == "active" and not person.is_trashed

        # 2. Sincronização 1:1 explícita com ConversaContact (profile_name <-> contact.name)
        if ConversaContact is not None:
            contact_conds = [ConversaContact.person_id == person.id]
            if person.whatsapp_contact_id:
                contact_conds.append(ConversaContact.id == person.whatsapp_contact_id)
            linked_contacts = list(
                (
                    await db.scalars(
                        select(ConversaContact).where(
                            ConversaContact.workspace_id == workspace_id,
                            or_(*contact_conds),
                        )
                    )
                ).all()
            )
            linked_contact = (
                next((c for c in linked_contacts if c.id == person.whatsapp_contact_id), None)
                or (linked_contacts[0] if linked_contacts else None)
            )
            if linked_contact is None:
                if person.whatsapp_contact_id is not None:
                    person.whatsapp_contact_id = None
                    person.is_contact = False
                if auto_link_contact and not unlink_contact_requested and not person.is_trashed:
                    await self._auto_link_free_conversa_contact_for_person(
                        db, workspace_id, person
                    )
            elif unlink_contact_requested:
                for lc in linked_contacts:
                    lc.person_id = None
                person.whatsapp_contact_id = None
                person.is_contact = False
            elif person.is_trashed:
                for lc in linked_contacts:
                    lc.person_id = None
            else:
                person.whatsapp_contact_id = linked_contact.id
                person.is_contact = True
                linked_contact.person_id = person.id
                eff_profile = (person.profile_name or person.name).strip()[:160]
                if eff_profile and linked_contact.name != eff_profile:
                    linked_contact.name = eff_profile
                    linked_contact.name_source = "manual"
                try:
                    from src.slices.conversa.service import (
                        _sync_city_between_contact_and_person,
                    )

                    _sync_city_between_contact_and_person(
                        linked_contact,
                        person,
                        allow_contact_to_person=True,
                        allow_person_to_contact=True,
                    )
                except ModuleNotFoundError:  # pragma: no cover
                    pass

    async def _serialize_persons(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        persons: list[PessoasPerson],
    ) -> list[PessoasPersonRead]:
        if not persons:
            return []

        person_ids = [p.id for p in persons]
        links = (
            await db.scalars(
                select(PessoasPersonGroupLink).where(
                    PessoasPersonGroupLink.workspace_id == workspace_id,
                    PessoasPersonGroupLink.person_id.in_(person_ids),
                )
            )
        ).all()

        groups_rows = (
            await db.scalars(
                select(PessoasGroup).where(
                    PessoasGroup.workspace_id == workspace_id,
                    PessoasGroup.is_trashed.is_(False),
                )
            )
        ).all()
        group_map = {g.id: g for g in groups_rows}

        groups_by_person: dict[uuid.UUID, list[PessoasGroupSummary]] = {}
        for link in links:
            grp = group_map.get(link.group_id)
            if grp:
                groups_by_person.setdefault(link.person_id, []).append(
                    PessoasGroupSummary(id=grp.id, name=grp.name, color=grp.color)
                )

        # WhatsApp contact names (1:1) e contatos vinculados como Organização (N:1)
        wa_ids = [p.whatsapp_contact_id for p in persons if p.whatsapp_contact_id]
        wa_names: dict[uuid.UUID, str] = {}
        org_contacts_map: dict[uuid.UUID, list[PessoasOrganizationContactRef]] = {}
        if ConversaContact is not None:
            if wa_ids:
                wa_rows = (
                    await db.scalars(
                        select(ConversaContact).where(
                            ConversaContact.workspace_id == workspace_id,
                            ConversaContact.id.in_(wa_ids),
                        )
                    )
                ).all()
                wa_names = {c.id: c.name for c in wa_rows}

            org_rows = (
                await db.scalars(
                    select(ConversaContact)
                    .where(
                        ConversaContact.workspace_id == workspace_id,
                        ConversaContact.organization_person_id.in_(person_ids),
                    )
                    .order_by(ConversaContact.name.asc())
                )
            ).all()
            for oc in org_rows:
                if oc.organization_person_id is not None:
                    org_contacts_map.setdefault(oc.organization_person_id, []).append(
                        PessoasOrganizationContactRef(
                            id=oc.id,
                            name=oc.name,
                            phone=oc.phone,
                            channel=oc.channel,
                            wa_identity=oc.wa_identity,
                            person_id=oc.person_id,
                        )
                    )

        # Financial entries counts by financas_party_id
        party_ids = [p.financas_party_id for p in persons if p.financas_party_id]
        fin_counts: dict[uuid.UUID, int] = {}
        if party_ids and FinancasEntry is not None:
            rows_cnt = (
                await db.execute(
                    select(FinancasEntry.party_id, func.count(FinancasEntry.id))
                    .where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.party_id.in_(party_ids),
                    )
                    .group_by(FinancasEntry.party_id)
                )
            ).all()
            for pid, cnt in rows_cnt:
                if pid:
                    fin_counts[pid] = int(cnt)

        # Documentos vinculados por pessoa (StorageFilePersonLink em arquivos ativos)
        doc_counts: dict[uuid.UUID, int] = {}
        if person_ids:
            doc_rows = (
                await db.execute(
                    select(StorageFilePersonLink.person_id, func.count(StorageFilePersonLink.id))
                    .join(StoredFile, StoredFile.id == StorageFilePersonLink.file_id)
                    .where(
                        StorageFilePersonLink.workspace_id == workspace_id,
                        StorageFilePersonLink.person_id.in_(person_ids),
                        StoredFile.is_trashed.is_(False),
                    )
                    .group_by(StorageFilePersonLink.person_id)
                )
            ).all()
            for pid, cnt in doc_rows:
                if pid:
                    doc_counts[pid] = int(cnt)

        # Vínculo de Usuários & RBAC do Workspace (sem N+1)
        ws = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))
        user_ids = [p.user_id for p in persons if p.user_id is not None]
        member_by_user: dict[uuid.UUID, tuple[WorkspaceMember, str]] = {}
        role_label_by_key: dict[str, str] = {
            "owner": "Proprietário (Owner)",
            "admin": "Administrador",
            "member": "Membro",
            "viewer": "Visualizador",
        }
        if user_ids:
            role_defs = (
                await db.scalars(
                    select(WorkspaceRoleDefinition).where(
                        WorkspaceRoleDefinition.workspace_id == workspace_id
                    )
                )
            ).all()
            for rdef in role_defs:
                role_label_by_key[rdef.role_key] = rdef.name

            member_rows = (
                await db.execute(
                    select(WorkspaceMember, User.email)
                    .join(User, WorkspaceMember.user_id == User.id)
                    .where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id.in_(user_ids),
                    )
                )
            ).all()
            for mem, u_email in member_rows:
                member_by_user[mem.user_id] = (mem, u_email)

        result: list[PessoasPersonRead] = []
        for p in persons:
            dto = PessoasPersonRead.model_validate(p)
            p_groups = groups_by_person.get(p.id, [])
            dto.groups = p_groups
            dto.group_ids = [g.id for g in p_groups]
            dto.whatsapp_contact_name = wa_names.get(p.whatsapp_contact_id) if p.whatsapp_contact_id else None
            dto.organization_contacts = org_contacts_map.get(p.id, [])
            dto.financial_entries_count = fin_counts.get(p.financas_party_id, 0) if p.financas_party_id else 0
            dto.documents_count = doc_counts.get(p.id, 0)
            if p.user_id is not None and p.user_id in member_by_user:
                mem, u_email = member_by_user[p.user_id]
                eff_key = mem.custom_role_key or mem.role.value
                is_owner = (ws is not None and ws.owner_id == p.user_id) or mem.role == WorkspaceRole.OWNER
                dto.user_id = p.user_id
                dto.user_email = u_email
                dto.workspace_role = mem.role.value
                dto.custom_role_key = eff_key
                dto.workspace_role_label = role_label_by_key.get(eff_key, mem.role.value.upper())
                dto.access_suspended = (not is_owner) and bool(
                    p.is_trashed or p.status in ("blocked", "inactive")
                )
            else:
                dto.user_id = None
            result.append(dto)
        return result

    async def get_bootstrap(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        trashed: bool = False,
    ) -> PessoasBootstrapResponse:
        await self.ensure_seed_and_sync(db, workspace_id)

        all_persons = (
            await db.scalars(
                select(PessoasPerson)
                .where(PessoasPerson.workspace_id == workspace_id)
                .order_by(PessoasPerson.name.asc())
            )
        ).all()

        active_persons = [p for p in all_persons if not p.is_trashed]
        trashed_persons = [p for p in all_persons if p.is_trashed]

        groups = await self.list_groups(db, workspace_id, trashed=False)

        kpis = PessoasOverviewKPIs(
            total_active=len(active_persons),
            total_trashed=len(trashed_persons),
            pf_count=sum(1 for p in active_persons if p.person_type == "PF"),
            pj_count=sum(1 for p in active_persons if p.person_type == "PJ"),
            nd_count=sum(1 for p in active_persons if p.person_type == "ND"),
            customers_count=sum(1 for p in active_persons if p.is_customer),
            suppliers_count=sum(1 for p in active_persons if p.is_supplier),
            employees_count=sum(1 for p in active_persons if p.is_employee),
            users_count=sum(1 for p in active_persons if p.is_user or p.user_id is not None),
            contacts_count=sum(1 for p in active_persons if p.is_contact),
            groups_count=len(groups),
            whatsapp_linked_count=sum(1 for p in active_persons if p.whatsapp_contact_id is not None),
            financas_linked_count=sum(1 for p in active_persons if p.financas_party_id is not None),
        )

        target_list = trashed_persons if trashed else active_persons
        serialized = await self._serialize_persons(db, workspace_id, target_list)

        return PessoasBootstrapResponse(
            kpis=kpis,
            persons=serialized,
            groups=groups,
            education_levels=EDUCATION_LEVELS,
            marital_statuses=MARITAL_STATUSES,
        )

    async def list_persons(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        q: str | None = None,
        person_type: str | None = None,
        role: str | None = None,
        group_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        trashed: bool = False,
    ) -> list[PessoasPersonRead]:
        await self.ensure_seed_and_sync(db, workspace_id)

        stmt = select(PessoasPerson).where(
            PessoasPerson.workspace_id == workspace_id,
            PessoasPerson.is_trashed.is_(trashed),
        )
        if person_type in {"PF", "PJ", "ND"}:
            stmt = stmt.where(PessoasPerson.person_type == person_type)
        if status_filter in {"active", "inactive", "blocked"}:
            stmt = stmt.where(PessoasPerson.status == status_filter)

        role_map = {
            "customer": PessoasPerson.is_customer,
            "supplier": PessoasPerson.is_supplier,
            "employee": PessoasPerson.is_employee,
            "outsourced": PessoasPerson.is_outsourced,
            "seller": PessoasPerson.is_seller,
            "driver": PessoasPerson.is_driver,
            "carrier": PessoasPerson.is_carrier,
            "requester": PessoasPerson.is_requester,
            "user": PessoasPerson.is_user,
            "contact": PessoasPerson.is_contact,
        }
        if role and role in role_map:
            stmt = stmt.where(role_map[role].is_(True))

        if group_id:
            subq = select(PessoasPersonGroupLink.person_id).where(
                PessoasPersonGroupLink.workspace_id == workspace_id,
                PessoasPersonGroupLink.group_id == group_id,
            )
            stmt = stmt.where(PessoasPerson.id.in_(subq))

        rows: list[PessoasPerson] = list((await db.scalars(stmt.order_by(PessoasPerson.name.asc()))).all())

        if q and q.strip():
            term_norm = normalize_search_text(q)
            digits_term = normalize_digits(q)
            filtered: list[PessoasPerson] = []
            for p in rows:
                haystack = " ".join(
                    filter(
                        None,
                        [
                            p.name,
                            p.profile_name,
                            p.doc_num,
                            p.ct_main_email,
                            p.ct_mobile_phone,
                            p.ct_whatsapp_phone,
                            p.addr_city,
                            str(p.code),
                        ],
                    )
                )
                if (term_norm and term_norm in normalize_search_text(haystack)) or (
                    digits_term and digits_term in normalize_digits(haystack)
                ):
                    filtered.append(p)
            rows = filtered

        return await self._serialize_persons(db, workspace_id, rows)

    async def get_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID | str,
    ) -> PessoasPersonRead:
        parsed_uuid = try_parse_uuid(person_id)
        if parsed_uuid is not None:
            person = await db.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.id == parsed_uuid,
                    PessoasPerson.workspace_id == workspace_id,
                )
            )
        else:
            clean_slug = str(person_id or "").strip().lower()
            person = (
                await db.scalar(
                    select(PessoasPerson).where(
                        func.lower(PessoasPerson.slug) == clean_slug,
                        PessoasPerson.workspace_id == workspace_id,
                    )
                )
                if clean_slug
                else None
            )
        if not person:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pessoa não encontrada.",
            )
        serialized = await self._serialize_persons(db, workspace_id, [person])
        return serialized[0]

    async def create_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        payload: PessoasPersonCreate,
        *,
        auto_link_contact: bool = True,
    ) -> PessoasPersonRead:
        await self.ensure_seed_and_sync(db, workspace_id)

        doc_digits = normalize_digits(payload.doc_num) or None
        if doc_digits:
            dup = await db.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.doc_num == doc_digits,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
            if dup:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Já existe uma pessoa ativa com o CPF/CNPJ informado ({dup.name}).",
                )

        max_code = await db.scalar(
            select(func.max(PessoasPerson.code)).where(PessoasPerson.workspace_id == workspace_id)
        )
        next_code = (max_code or 100) + 1
        clean_name = (normalize_person_name_upper(payload.name) or "")[:255]
        clean_profile_name = (normalize_person_name_upper(payload.profile_name) or clean_name)[:255]
        clean_mother_name = normalize_person_name_upper(payload.mother_name)
        clean_father_name = normalize_person_name_upper(payload.father_name)
        person_slug = await generate_unique_slug(
            db,
            PessoasPerson,
            raw_value=clean_name,
            scope_filters=[PessoasPerson.workspace_id == workspace_id],
            fallback=f"pessoa-{next_code}",
            max_length=180,
        )

        person = PessoasPerson(
            workspace_id=workspace_id,
            code=next_code,
            name=clean_name,
            slug=person_slug,
            profile_name=clean_profile_name,
            doc_num=doc_digits,
            person_type=infer_person_type(doc_digits, payload.person_type),
            status=payload.status or "active",
            register_date=payload.register_date or date.today(),
            pf_rg=payload.pf_rg,
            pf_birth_date=payload.pf_birth_date,
            pf_gender=payload.pf_gender,
            mother_name=clean_mother_name,
            father_name=clean_father_name,
            place_of_birth=payload.place_of_birth,
            education_level=payload.education_level,
            marital_status=payload.marital_status,
            pj_state_number=payload.pj_state_number,
            pj_city_number=payload.pj_city_number,
            pj_foundation_date=payload.pj_foundation_date,
            pj_cnae=payload.pj_cnae,
            ct_main_email=payload.ct_main_email,
            ct_website_url=payload.ct_website_url,
            ct_mobile_phone=payload.ct_mobile_phone,
            ct_whatsapp_phone=payload.ct_whatsapp_phone or payload.ct_mobile_phone,
            ct_landline_phone=payload.ct_landline_phone,
            addr_postcode=payload.addr_postcode,
            addr_street=payload.addr_street,
            addr_number=payload.addr_number,
            addr_complement=payload.addr_complement,
            addr_neighborhood=payload.addr_neighborhood,
            addr_city=payload.addr_city,
            addr_state=payload.addr_state,
            addr_ibge_code=payload.addr_ibge_code,
            is_customer=payload.is_customer,
            is_supplier=payload.is_supplier,
            is_employee=payload.is_employee,
            is_outsourced=payload.is_outsourced,
            is_seller=payload.is_seller,
            is_driver=payload.is_driver,
            is_carrier=payload.is_carrier,
            is_requester=payload.is_requester,
            is_user=payload.is_user,
            is_contact=payload.is_contact,
            notes=payload.notes,
            legacy_id=payload.legacy_id,
            legacy_uuid=payload.legacy_uuid,
        )
        db.add(person)
        await db.flush()

        # Sync groups
        if payload.group_ids:
            for gid in set(payload.group_ids):
                db.add(
                    PessoasPersonGroupLink(
                        workspace_id=workspace_id,
                        person_id=person.id,
                        group_id=gid,
                    )
                )

        await self._sync_person_integrations(
            db,
            workspace_id,
            person,
            auto_link_contact=auto_link_contact,
        )
        await db.commit()
        await db.refresh(person)
        serialized = await self._serialize_persons(db, workspace_id, [person])
        return serialized[0]

    async def update_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
        payload: PessoasPersonUpdate,
    ) -> PessoasPersonRead:
        person = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if not person:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pessoa não encontrada.")

        data = payload.model_dump(exclude_unset=True)
        group_ids = data.pop("group_ids", None)
        old_name = (person.name or "").strip()

        ws = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))
        is_workspace_owner = bool(ws is not None and person.user_id is not None and ws.owner_id == person.user_id)

        if is_workspace_owner:
            if data.get("status") in ("inactive", "blocked"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Não é permitido inativar ou bloquear a Pessoa vinculada ao Proprietário (Owner) do workspace.",
                )
            if data.get("is_user") is False:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Não é permitido remover o papel de Usuário do Proprietário (Owner) do workspace.",
                )
        elif person.user_id is not None and data.get("is_user") is False:
            await db.execute(
                delete(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == person.user_id,
                )
            )
            person.user_id = None

        if "doc_num" in data:
            doc_digits = normalize_digits(data["doc_num"]) or None
            if doc_digits and doc_digits != person.doc_num:
                dup = await db.scalar(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.doc_num == doc_digits,
                        PessoasPerson.id != person.id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
                if dup:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Já existe outra pessoa ativa com o CPF/CNPJ informado ({dup.name}).",
                    )
            data["doc_num"] = doc_digits
            data["person_type"] = infer_person_type(doc_digits, data.get("person_type") or person.person_type)

        has_linked_contact = person.whatsapp_contact_id is not None
        if not has_linked_contact and ConversaContact is not None and data.get("is_contact") is False:
            has_linked_contact = bool(
                await db.scalar(
                    select(ConversaContact.id).where(
                        ConversaContact.workspace_id == workspace_id,
                        ConversaContact.person_id == person.id,
                    )
                )
            )
        unlink_contact_requested = bool(
            has_linked_contact and data.get("is_contact") is False
        )
        for key, value in data.items():
            setattr(person, key, value)

        new_name = (person.name or "").strip()
        if new_name != old_name or not (person.slug or "").strip():
            person.slug = await generate_unique_slug(
                db,
                PessoasPerson,
                raw_value=new_name,
                scope_filters=[PessoasPerson.workspace_id == workspace_id],
                fallback=f"pessoa-{person.code}",
                max_length=180,
                exclude_id=person.id,
            )

        if group_ids is not None:
            existing_links = (
                await db.scalars(
                    select(PessoasPersonGroupLink).where(
                        PessoasPersonGroupLink.workspace_id == workspace_id,
                        PessoasPersonGroupLink.person_id == person.id,
                    )
                )
            ).all()
            for link in existing_links:
                await db.delete(link)
            await db.flush()
            for gid in set(group_ids):
                db.add(
                    PessoasPersonGroupLink(
                        workspace_id=workspace_id,
                        person_id=person.id,
                        group_id=gid,
                    )
                )

        await self._sync_person_integrations(
            db,
            workspace_id,
            person,
            unlink_contact_requested=unlink_contact_requested,
        )
        await db.commit()
        await db.refresh(person)
        serialized = await self._serialize_persons(db, workspace_id, [person])
        return serialized[0]

    async def get_person_dependencies(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
    ) -> PessoasDependenciesResponse:
        person = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if not person:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pessoa não encontrada.")

        fin_count = 0
        if person.financas_party_id and FinancasEntry is not None:
            fin_count = int(
                await db.scalar(
                    select(func.count(FinancasEntry.id)).where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.party_id == person.financas_party_id,
                    )
                )
                or 0
            )

        groups_count = int(
            await db.scalar(
                select(func.count(PessoasPersonGroupLink.id)).where(
                    PessoasPersonGroupLink.workspace_id == workspace_id,
                    PessoasPersonGroupLink.person_id == person.id,
                )
            )
            or 0
        )

        ws = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))
        restrictions: list[str] = []
        movable: list[PessoasDependencyItem] = []

        if ws is not None and person.user_id is not None and ws.owner_id == person.user_id:
            restrictions.append("Esta pessoa está vinculada ao Proprietário (Owner) do workspace.")

        if fin_count > 0:
            restrictions.append(f"Possui {fin_count} lançamento(s) financeiro(s) no App Finanças.")
            movable.append(
                PessoasDependencyItem(
                    key="financas_entries",
                    label=f"Lançamentos Financeiros ({fin_count} título(s) em Contas a Pagar/Receber)",
                    count=fin_count,
                )
            )

        if person.whatsapp_contact_id:
            movable.append(
                PessoasDependencyItem(
                    key="whatsapp_contact",
                    label="Vínculo de Contato Omnichannel (App Conversa / WhatsApp)",
                    count=1,
                )
            )

        if groups_count > 0:
            movable.append(
                PessoasDependencyItem(
                    key="groups",
                    label=f"Grupos de Pessoas vinculados ({groups_count} grupo(s))",
                    count=groups_count,
                )
            )

        docs_count = int(
            await db.scalar(
                select(func.count(StorageFilePersonLink.id)).where(
                    StorageFilePersonLink.workspace_id == workspace_id,
                    StorageFilePersonLink.person_id == person.id,
                )
            )
            or 0
        )
        if docs_count > 0:
            movable.append(
                PessoasDependencyItem(
                    key="storage_files",
                    label=f"Documentos e Arquivos vinculados ({docs_count} arquivo(s) em Arquivos)",
                    count=docs_count,
                )
            )

        movable.append(
            PessoasDependencyItem(
                key="roles",
                label="Unificar Papéis no Sistema (Cliente, Fornecedor, Colaborador, Usuário, etc.)",
                count=1,
            )
        )

        return PessoasDependenciesResponse(
            person_id=person.id,
            person_name=person.name,
            can_hard_delete=len(restrictions) == 0,
            restrictions=restrictions,
            movable_resources=movable,
        )

    async def delete_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
        deleted_by_name: str = "Operador",
        permanent: bool = False,
    ) -> dict[str, str]:
        person = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if not person:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pessoa não encontrada.")

        ws = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))
        if ws is not None and person.user_id is not None and ws.owner_id == person.user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Não é permitido mover para a lixeira ou excluir a Pessoa vinculada ao Proprietário (Owner) do workspace.",
            )

        if permanent or person.is_trashed:
            deps = await self.get_person_dependencies(db, workspace_id, person_id)
            if not deps.can_hard_delete:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Não é possível excluir definitivamente pois existem lançamentos financeiros vinculados. Utilize 'Mover / Unificar' primeiro.",
                )
            if person.user_id is not None:
                await db.execute(
                    delete(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == person.user_id,
                    )
                )
            if person.whatsapp_contact_id and ConversaContact is not None:
                linked_c = await db.scalar(
                    select(ConversaContact).where(
                        ConversaContact.id == person.whatsapp_contact_id,
                        ConversaContact.workspace_id == workspace_id,
                    )
                )
                if linked_c is not None:
                    linked_c.person_id = None
            await db.delete(person)
            await db.commit()
            return {"status": "deleted_permanently"}

        person.is_trashed = True
        person.deleted_at = datetime.now(UTC)
        person.deleted_by_name = deleted_by_name
        await self._sync_person_integrations(
            db,
            workspace_id,
            person,
            auto_link_contact=False,
        )
        await db.commit()
        return {"status": "moved_to_trash"}

    async def restore_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
    ) -> PessoasPersonRead:
        person = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if not person:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pessoa não encontrada.")

        person.is_trashed = False
        person.deleted_at = None
        person.deleted_by_name = None
        await self._sync_person_integrations(
            db,
            workspace_id,
            person,
            auto_link_contact=False,
        )
        await db.commit()
        await db.refresh(person)
        serialized = await self._serialize_persons(db, workspace_id, [person])
        return serialized[0]

    async def move_person_resources(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        source_person_id: uuid.UUID,
        payload: PessoasMoveRequest,
        actor_name: str = "Operador",
    ) -> PessoasMoveResponse:
        if source_person_id == payload.target_person_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A pessoa de destino deve ser diferente da pessoa de origem.",
            )

        source = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == source_person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        target = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == payload.target_person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if not source or not target:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pessoa de origem ou destino não encontrada.")

        ws = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))

        moved_fin = 0
        moved_groups = 0
        moved_wa = False
        merged_roles = False

        # Ensure target has a FinancasParty if we are moving financial entries or roles
        if "roles" in payload.move_keys:
            target.is_customer = target.is_customer or source.is_customer
            target.is_supplier = target.is_supplier or source.is_supplier
            target.is_employee = target.is_employee or source.is_employee
            target.is_outsourced = target.is_outsourced or source.is_outsourced
            target.is_seller = target.is_seller or source.is_seller
            target.is_driver = target.is_driver or source.is_driver
            target.is_carrier = target.is_carrier or source.is_carrier
            target.is_requester = target.is_requester or source.is_requester
            target.is_user = target.is_user or source.is_user
            target.is_contact = target.is_contact or source.is_contact
            if source.user_id is not None and target.user_id is None:
                transferred_uid = source.user_id
                source.user_id = None
                source.is_user = False
                await db.flush()
                target.user_id = transferred_uid
                target.is_user = True
                if not (target.ct_main_email or "").strip() and (source.ct_main_email or "").strip():
                    target.ct_main_email = source.ct_main_email
            merged_roles = True

        if (
            payload.trash_source
            and ws is not None
            and source.user_id is not None
            and ws.owner_id == source.user_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Não é permitido mover para a lixeira a Pessoa vinculada ao Proprietário (Owner) sem transferir antes o papel de Usuário.",
            )

        await self._sync_person_integrations(db, workspace_id, target)

        if "financas_entries" in payload.move_keys and source.financas_party_id and FinancasEntry is not None:
            if not target.financas_party_id:
                target.is_customer = target.is_customer or source.is_customer or True
                await self._sync_person_integrations(db, workspace_id, target)
            if target.financas_party_id:
                entries = (
                    await db.scalars(
                        select(FinancasEntry).where(
                            FinancasEntry.workspace_id == workspace_id,
                            FinancasEntry.party_id == source.financas_party_id,
                        )
                    )
                ).all()
                for entry in entries:
                    entry.party_id = target.financas_party_id
                    entry.party_name = target.name[:160]
                    entry.party_document = target.doc_num
                    moved_fin += 1

        if "whatsapp_contact" in payload.move_keys and source.whatsapp_contact_id:
            source_wa_id = source.whatsapp_contact_id
            if not target.whatsapp_contact_id:
                target.whatsapp_contact_id = source_wa_id
                target.is_contact = True
                if ConversaContact is not None:
                    moved_c = await db.scalar(
                        select(ConversaContact).where(
                            ConversaContact.id == source_wa_id,
                            ConversaContact.workspace_id == workspace_id,
                        )
                    )
                    if moved_c is not None:
                        moved_c.person_id = target.id
            elif ConversaContact is not None:
                orphan_c = await db.scalar(
                    select(ConversaContact).where(
                        ConversaContact.id == source_wa_id,
                        ConversaContact.workspace_id == workspace_id,
                    )
                )
                if orphan_c is not None and orphan_c.person_id == source.id:
                    orphan_c.person_id = None
            if not target.ct_whatsapp_phone and source.ct_whatsapp_phone:
                target.ct_whatsapp_phone = source.ct_whatsapp_phone
            source.whatsapp_contact_id = None
            source.is_contact = False
            moved_wa = True

        if "groups" in payload.move_keys:
            source_links = (
                await db.scalars(
                    select(PessoasPersonGroupLink).where(
                        PessoasPersonGroupLink.workspace_id == workspace_id,
                        PessoasPersonGroupLink.person_id == source.id,
                    )
                )
            ).all()
            target_links = (
                await db.scalars(
                    select(PessoasPersonGroupLink).where(
                        PessoasPersonGroupLink.workspace_id == workspace_id,
                        PessoasPersonGroupLink.person_id == target.id,
                    )
                )
            ).all()
            target_gids = {tl.group_id for tl in target_links}
            for sl in source_links:
                if sl.group_id not in target_gids:
                    db.add(
                        PessoasPersonGroupLink(
                            workspace_id=workspace_id,
                            person_id=target.id,
                            group_id=sl.group_id,
                        )
                    )
                    moved_groups += 1
                await db.delete(sl)

        if "storage_files" in payload.move_keys or "roles" in payload.move_keys:
            source_file_links = (
                await db.scalars(
                    select(StorageFilePersonLink).where(
                        StorageFilePersonLink.workspace_id == workspace_id,
                        StorageFilePersonLink.person_id == source.id,
                    )
                )
            ).all()
            target_file_links = (
                await db.scalars(
                    select(StorageFilePersonLink).where(
                        StorageFilePersonLink.workspace_id == workspace_id,
                        StorageFilePersonLink.person_id == target.id,
                    )
                )
            ).all()
            target_fids = {tl.file_id for tl in target_file_links}
            for sfl in source_file_links:
                if sfl.file_id not in target_fids:
                    db.add(
                        StorageFilePersonLink(
                            workspace_id=workspace_id,
                            file_id=sfl.file_id,
                            person_id=target.id,
                            role_label=sfl.role_label,
                            expires_at=sfl.expires_at,
                            notes=sfl.notes,
                            created_by_user_id=sfl.created_by_user_id,
                        )
                    )
                await db.delete(sfl)

        # Migrar contas bancárias e chaves PIX 1:N preservando unicidade de is_default no destino
        source_fin_accounts = (
            await db.scalars(
                select(PessoasFinancialAccount).where(
                    PessoasFinancialAccount.workspace_id == workspace_id,
                    PessoasFinancialAccount.person_id == source.id,
                )
            )
        ).all()
        if source_fin_accounts:
            target_has_default = bool(
                await db.scalar(
                    select(PessoasFinancialAccount.id).where(
                        PessoasFinancialAccount.workspace_id == workspace_id,
                        PessoasFinancialAccount.person_id == target.id,
                        PessoasFinancialAccount.is_default.is_(True),
                    )
                )
            )
            for acc in source_fin_accounts:
                acc.person_id = target.id
                if target_has_default:
                    acc.is_default = False
                elif acc.is_default:
                    target_has_default = True

        source_trashed = False
        if payload.trash_source and not source.is_trashed:
            source.is_trashed = True
            source.deleted_at = datetime.now(UTC)
            source.deleted_by_name = actor_name
            source_trashed = True

        await db.commit()
        return PessoasMoveResponse(
            source_person_id=source.id,
            target_person_id=target.id,
            moved_financial_entries=moved_fin,
            moved_groups=moved_groups,
            moved_whatsapp_link=moved_wa,
            merged_roles=merged_roles,
            source_trashed=source_trashed,
        )

    # ====== GRUPOS DE PESSOAS (CADASTRO AUXILIAR NO MENU DRAWER) ======

    async def list_groups(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        q: str | None = None,
        trashed: bool = False,
    ) -> list[PessoasGroupRead]:
        stmt = select(PessoasGroup).where(
            PessoasGroup.workspace_id == workspace_id,
            PessoasGroup.is_trashed.is_(trashed),
        )
        rows = (await db.scalars(stmt.order_by(PessoasGroup.name.asc()))).all()
        if q and q.strip():
            rows = [g for g in rows if matches_search(q, g.name, g.description)]

        counts_rows = (
            await db.execute(
                select(PessoasPersonGroupLink.group_id, func.count(PessoasPersonGroupLink.id))
                .where(PessoasPersonGroupLink.workspace_id == workspace_id)
                .group_by(PessoasPersonGroupLink.group_id)
            )
        ).all()
        counts_map = {gid: int(cnt) for gid, cnt in counts_rows}

        result: list[PessoasGroupRead] = []
        for g in rows:
            dto = PessoasGroupRead.model_validate(g)
            dto.members_count = counts_map.get(g.id, 0)
            result.append(dto)
        return result

    async def create_group(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        payload: PessoasGroupCreate,
    ) -> PessoasGroupRead:
        group = PessoasGroup(
            workspace_id=workspace_id,
            name=payload.name.strip(),
            description=payload.description,
            color=payload.color or "#206bc4",
            status=payload.status,
        )
        db.add(group)
        await db.commit()
        await db.refresh(group)
        dto = PessoasGroupRead.model_validate(group)
        dto.members_count = 0
        return dto

    async def update_group(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        group_id: uuid.UUID,
        payload: PessoasGroupUpdate,
    ) -> PessoasGroupRead:
        group = await db.scalar(
            select(PessoasGroup).where(
                PessoasGroup.id == group_id,
                PessoasGroup.workspace_id == workspace_id,
            )
        )
        if not group:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grupo não encontrado.")

        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(group, k, v)
        await db.commit()
        await db.refresh(group)
        cnt = int(
            await db.scalar(
                select(func.count(PessoasPersonGroupLink.id)).where(
                    PessoasPersonGroupLink.workspace_id == workspace_id,
                    PessoasPersonGroupLink.group_id == group.id,
                )
            )
            or 0
        )
        dto = PessoasGroupRead.model_validate(group)
        dto.members_count = cnt
        return dto

    async def delete_group(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        group_id: uuid.UUID,
        deleted_by_name: str = "Operador",
        permanent: bool = False,
    ) -> dict[str, str]:
        group = await db.scalar(
            select(PessoasGroup).where(
                PessoasGroup.id == group_id,
                PessoasGroup.workspace_id == workspace_id,
            )
        )
        if not group:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grupo não encontrado.")

        if permanent or group.is_trashed:
            await db.delete(group)
            await db.commit()
            return {"status": "deleted_permanently"}

        group.is_trashed = True
        group.deleted_at = datetime.now(UTC)
        group.deleted_by_name = deleted_by_name
        await db.commit()
        return {"status": "moved_to_trash"}

    async def restore_group(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        group_id: uuid.UUID,
    ) -> PessoasGroupRead:
        group = await db.scalar(
            select(PessoasGroup).where(
                PessoasGroup.id == group_id,
                PessoasGroup.workspace_id == workspace_id,
            )
        )
        if not group:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grupo não encontrado.")

        group.is_trashed = False
        group.deleted_at = None
        group.deleted_by_name = None
        await db.commit()
        await db.refresh(group)
        dto = PessoasGroupRead.model_validate(group)
        return dto

    @staticmethod
    def _is_raw_phone_or_placeholder(raw: str | None) -> bool:
        clean = (raw or "").strip()
        if not clean or clean in {"~", "-", "Contato"}:
            return True
        stripped = re.sub(r"@(s\.whatsapp\.net|lid|c\.us)$", "", clean, flags=re.IGNORECASE)
        return not bool(re.search(r"[a-zA-ZÀ-ÿ]", stripped))

    @staticmethod
    def _resolve_invite_roles(invite: PessoasRegistrationInvite) -> list[str]:
        if isinstance(invite.roles_json, list):
            cleaned = [
                str(r).strip().lower()
                for r in invite.roles_json
                if str(r).strip().lower() in ALLOWED_INVITE_ROLES
            ]
            if cleaned:
                return list(dict.fromkeys(cleaned))
        fallback = (invite.default_role or "customer").strip().lower()
        return [fallback if fallback in ALLOWED_INVITE_ROLES else "customer"]

    @staticmethod
    def _compute_invite_status(
        invite: PessoasRegistrationInvite,
    ) -> Literal["pending", "used", "expired", "revoked"]:
        if invite.revoked_at is not None:
            return "revoked"
        if invite.used_at is not None:
            return "used"
        exp = invite.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        if exp < datetime.now(UTC):
            return "expired"
        return "pending"

    def _build_invite_read(
        self,
        invite: PessoasRegistrationInvite,
        *,
        conversa_contact_name: str | None = None,
        person_name: str | None = None,
    ) -> PessoasInviteRead:
        resolved_roles = self._resolve_invite_roles(invite)
        return PessoasInviteRead(
            id=invite.id,
            token=invite.token,
            default_role=resolved_roles[0],
            roles=resolved_roles,
            invite_mode=invite.invite_mode or "basic_person",
            status=self._compute_invite_status(invite),
            expires_at=invite.expires_at,
            registration_path=f"/c/{invite.token}",
            conversa_contact_id=invite.conversa_contact_id,
            conversa_contact_name=conversa_contact_name,
            person_id=invite.person_id,
            person_name=person_name,
            note=invite.note,
            created_by_name=invite.created_by_name,
            used_at=invite.used_at,
            revoked_at=invite.revoked_at,
            revoked_by_name=invite.revoked_by_name,
            created_at=invite.created_at,
        )

    async def create_registration_invite(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        payload: PessoasInviteCreate,
        created_by_name: str = "Operador",
    ) -> PessoasInviteRead:
        raw_roles = (
            payload.roles
            if payload.roles is not None and len(payload.roles) > 0
            else [payload.default_role or "customer"]
        )
        resolved_roles: list[str] = []
        for r in raw_roles:
            role_clean = (r or "").strip().lower()
            if role_clean not in ALLOWED_INVITE_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Papel de auto-cadastro inválido: {r}.",
                )
            if role_clean not in resolved_roles:
                resolved_roles.append(role_clean)

        if not resolved_roles:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Selecione pelo menos 1 papel para o link de auto-cadastro.",
            )

        contact_name: str | None = None
        if payload.conversa_contact_id is not None and ConversaContact is not None:
            contact_row = await db.scalar(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == workspace_id,
                    ConversaContact.id == payload.conversa_contact_id,
                )
            )
            if not contact_row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Contato do Conversa informado não foi encontrado.",
                )
            contact_name = contact_row.name

        token = ""
        for _ in range(10):
            candidate = "".join(secrets.choice(_SHORT_INVITE_ALPHABET) for _ in range(10))
            exists_tok = await db.scalar(
                select(PessoasRegistrationInvite.id).where(
                    PessoasRegistrationInvite.token == candidate
                )
            )
            if not exists_tok:
                token = candidate
                break
        if not token:  # pragma: no cover
            token = "".join(secrets.choice(_SHORT_INVITE_ALPHABET) for _ in range(12))
        expires_at = datetime.now(UTC) + timedelta(hours=payload.expires_in_hours)
        clean_note = (payload.note or "").strip()[:255] or None
        invite = PessoasRegistrationInvite(
            workspace_id=workspace_id,
            token=token,
            default_role=resolved_roles[0],
            roles_json=resolved_roles,
            conversa_contact_id=payload.conversa_contact_id,
            invite_mode=payload.invite_mode,
            note=clean_note,
            expires_at=expires_at,
            created_by_name=(created_by_name or "Operador")[:160],
        )
        db.add(invite)
        await db.commit()
        await db.refresh(invite)
        return self._build_invite_read(invite, conversa_contact_name=contact_name)

    async def list_registration_invites(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        limit: int = 50,
    ) -> list[PessoasInviteRead]:
        rows = (
            await db.scalars(
                select(PessoasRegistrationInvite)
                .where(PessoasRegistrationInvite.workspace_id == workspace_id)
                .order_by(PessoasRegistrationInvite.created_at.desc())
                .limit(limit)
            )
        ).all()

        person_ids = {r.person_id for r in rows if r.person_id is not None}
        person_names: dict[uuid.UUID, str] = {}
        if person_ids:
            p_rows = (
                await db.execute(
                    select(PessoasPerson.id, PessoasPerson.name).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.id.in_(person_ids),
                    )
                )
            ).all()
            for pid, pname in p_rows:
                person_names[pid] = pname

        contact_ids = {r.conversa_contact_id for r in rows if r.conversa_contact_id is not None}
        contact_names: dict[uuid.UUID, str] = {}
        if contact_ids and ConversaContact is not None:
            c_rows = (
                await db.execute(
                    select(ConversaContact.id, ConversaContact.name).where(
                        ConversaContact.workspace_id == workspace_id,
                        ConversaContact.id.in_(contact_ids),
                    )
                )
            ).all()
            for cid, cname in c_rows:
                contact_names[cid] = cname

        return [
            self._build_invite_read(
                inv,
                conversa_contact_name=(
                    contact_names.get(inv.conversa_contact_id)
                    if inv.conversa_contact_id
                    else None
                ),
                person_name=person_names.get(inv.person_id) if inv.person_id else None,
            )
            for inv in rows
        ]

    async def revoke_registration_invite(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        invite_id: uuid.UUID,
        revoked_by_name: str = "Operador",
    ) -> PessoasInviteRead:
        invite = await db.scalar(
            select(PessoasRegistrationInvite).where(
                PessoasRegistrationInvite.workspace_id == workspace_id,
                PessoasRegistrationInvite.id == invite_id,
            )
        )
        if not invite:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Convite de auto-cadastro não encontrado.",
            )
        if invite.used_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Este link já foi utilizado e não pode ser revogado.",
            )
        if invite.revoked_at is None:
            invite.revoked_at = datetime.now(UTC)
            invite.revoked_by_name = (revoked_by_name or "Operador")[:160]
            await db.commit()
            await db.refresh(invite)

        contact_name: str | None = None
        if invite.conversa_contact_id is not None and ConversaContact is not None:
            contact_name = await db.scalar(
                select(ConversaContact.name).where(
                    ConversaContact.workspace_id == workspace_id,
                    ConversaContact.id == invite.conversa_contact_id,
                )
            )
        return self._build_invite_read(invite, conversa_contact_name=contact_name)

    async def get_valid_registration_invite(
        self,
        db: AsyncSession,
        token: str,
    ) -> PessoasRegistrationInvite:
        clean_token = (token or "").strip()
        if not clean_token:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Código de acesso inválido.",
            )

        invite = await db.scalar(
            select(PessoasRegistrationInvite).where(
                PessoasRegistrationInvite.token == clean_token
            )
        )
        if not invite:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Código de acesso inválido ou link inexistente.",
            )

        if invite.revoked_at is not None:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Este link de auto-cadastro foi revogado pelo atendente.",
            )

        if invite.used_at is not None:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Este link de auto-cadastro é de uso único e já foi utilizado.",
            )

        now_utc = datetime.now(UTC)
        exp = invite.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        if exp < now_utc:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Este link de auto-cadastro expirou.",
            )

        return invite

    async def get_public_invite_info(
        self,
        db: AsyncSession,
        token: str,
    ) -> PessoasPublicInviteInfo:
        invite = await self.get_valid_registration_invite(db, token)
        ws = await db.scalar(
            select(Workspace).where(Workspace.id == invite.workspace_id)
        )
        ws_name = ws.name if ws else "Workspace"
        resolved_roles = self._resolve_invite_roles(invite)

        prefill_name: str | None = None
        prefill_phone: str | None = None
        if invite.conversa_contact_id is not None and ConversaContact is not None:
            contact_row = await db.scalar(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == invite.workspace_id,
                    ConversaContact.id == invite.conversa_contact_id,
                )
            )
            if contact_row:
                prefill_phone = contact_row.phone or None
                if not prefill_phone and contact_row.wa_identity:
                    wa_head = contact_row.wa_identity.split("@")[0]
                    if wa_head.isdigit():
                        prefill_phone = wa_head
                if not self._is_raw_phone_or_placeholder(contact_row.name):
                    prefill_name = contact_row.name

        return PessoasPublicInviteInfo(
            token=invite.token,
            workspace_name=ws_name,
            default_role=resolved_roles[0],
            roles=resolved_roles,
            invite_mode=invite.invite_mode or "basic_person",
            expires_at=invite.expires_at,
            prefill_name=prefill_name,
            prefill_phone=prefill_phone,
            education_levels=EDUCATION_LEVELS,
            marital_statuses=MARITAL_STATUSES,
        )

    async def submit_public_registration(
        self,
        db: AsyncSession,
        token: str,
        payload: PessoasPublicRegistrationPayload,
    ) -> PessoasPublicRegistrationResponse:
        invite = await self.get_valid_registration_invite(db, token)
        doc_digits = normalize_digits(payload.doc_num)
        if not is_valid_cpf_cnpj(doc_digits):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.",
            )

        clean_email = (payload.ct_main_email or "").strip()
        if not _is_basic_valid_email(clean_email):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Informe um e-mail principal válido.",
            )

        existing = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == invite.workspace_id,
                PessoasPerson.doc_num == doc_digits,
                PessoasPerson.is_trashed.is_(False),
            )
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="CPF/CNPJ já cadastrado. Solicite ao atendente para vincular seu cadastro.",
            )

        roles_set = set(self._resolve_invite_roles(invite))
        create_dto = PessoasPersonCreate(
            name=payload.name.strip(),
            profile_name=payload.profile_name,
            doc_num=doc_digits,
            person_type=infer_person_type(doc_digits, payload.person_type),
            status="active",
            register_date=date.today(),
            pf_rg=payload.pf_rg,
            pf_birth_date=payload.pf_birth_date,
            pf_gender=payload.pf_gender,
            mother_name=payload.mother_name,
            father_name=payload.father_name,
            place_of_birth=payload.place_of_birth,
            education_level=payload.education_level,
            marital_status=payload.marital_status,
            pj_state_number=payload.pj_state_number,
            pj_city_number=payload.pj_city_number,
            pj_foundation_date=payload.pj_foundation_date,
            pj_cnae=payload.pj_cnae,
            ct_main_email=clean_email[:255],
            ct_website_url=payload.ct_website_url,
            ct_mobile_phone=payload.ct_mobile_phone,
            ct_whatsapp_phone=payload.ct_whatsapp_phone or payload.ct_mobile_phone,
            ct_landline_phone=payload.ct_landline_phone,
            addr_postcode=payload.addr_postcode,
            addr_street=payload.addr_street,
            addr_number=payload.addr_number,
            addr_complement=payload.addr_complement,
            addr_neighborhood=payload.addr_neighborhood,
            addr_city=payload.addr_city,
            addr_state=payload.addr_state,
            addr_ibge_code=payload.addr_ibge_code,
            is_customer="customer" in roles_set,
            is_supplier="supplier" in roles_set,
            is_employee="employee" in roles_set,
            is_outsourced="outsourced" in roles_set,
            is_seller="seller" in roles_set,
            is_driver="driver" in roles_set,
            is_carrier="carrier" in roles_set,
            is_requester="requester" in roles_set,
            is_contact=("contact" in roles_set) or (invite.conversa_contact_id is not None),
        )

        created = await self.create_person(
            db,
            invite.workspace_id,
            create_dto,
            auto_link_contact=invite.conversa_contact_id is None,
        )

        # Vínculo automático 1:1 com ConversaContact (Prioridade 1: contato do convite; Prioridade 2: telefone)
        linked_via_invite = False
        if invite.conversa_contact_id is not None and ConversaContact is not None:
            contact_row = await db.scalar(
                select(ConversaContact).where(
                    ConversaContact.workspace_id == invite.workspace_id,
                    ConversaContact.id == invite.conversa_contact_id,
                )
            )
            if contact_row is not None and contact_row.person_id is None:
                contact_row.person_id = created.id
                if self._is_raw_phone_or_placeholder(contact_row.name):
                    contact_row.name = (created.profile_name or created.name)[:160]
                    contact_row.name_source = "manual"
                person_row = await db.scalar(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == invite.workspace_id,
                        PessoasPerson.id == created.id,
                    )
                )
                if person_row is not None:
                    person_row.whatsapp_contact_id = contact_row.id
                    person_row.is_contact = True
                    if (contact_row.channel or "").strip().lower() in (
                        "whatsapp",
                        "whatsapp_cloud",
                    ):
                        eff_phone = extract_contact_canonical_phone(
                            contact_row.phone, contact_row.wa_identity, contact_row.wa_user_id
                        )
                        if eff_phone and (
                            not person_row.ct_whatsapp_phone
                            or phones_are_equivalent(person_row.ct_whatsapp_phone, eff_phone)
                        ):
                            person_row.ct_whatsapp_phone = eff_phone
                linked_via_invite = True

        if invite.conversa_contact_id is not None and not linked_via_invite:
            person_row = await db.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == invite.workspace_id,
                    PessoasPerson.id == created.id,
                )
            )
            if person_row is not None:
                await self._auto_link_free_conversa_contact_for_person(
                    db, invite.workspace_id, person_row
                )

        invite_row = await db.scalar(
            select(PessoasRegistrationInvite).where(
                PessoasRegistrationInvite.id == invite.id
            )
        )
        if invite_row:
            invite_row.used_at = datetime.now(UTC)
            invite_row.person_id = created.id
        await db.commit()

        return PessoasPublicRegistrationResponse(
            status="registered",
            person_id=created.id,
            name=created.name,
            person_type=created.person_type,
            doc_num=created.doc_num or doc_digits,
        )

    async def _can_member_open_pessoas(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        membership: WorkspaceMember,
    ) -> bool:
        slice_settings = await get_workspace_slice_settings(db, workspace_id, "pessoas_todas")
        if not slice_settings.is_enabled:
            return False
        if membership.role == WorkspaceRole.OWNER:
            return True

        target_key = (membership.custom_role_key or membership.role.value).strip().lower()
        entry = next(
            (item for item in slice_settings.role_permissions if item.role_key.lower() == target_key),
            None,
        )
        if entry is None:
            entry = next(
                (
                    item
                    for item in slice_settings.role_permissions
                    if item.role_key.lower() == membership.role.value.lower()
                ),
                None,
            )
        return bool(entry.permissions.view) if entry is not None else False

    async def _ensure_my_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> PessoasPerson:
        changed = await sync_workspace_members_with_persons(db, workspace_id)
        if changed:
            await db.commit()

        person = await db.scalar(
            select(PessoasPerson)
            .where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.user_id == user_id,
            )
            .order_by(PessoasPerson.is_trashed.asc(), PessoasPerson.created_at.asc())
        )
        if not person:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pessoa vinculada ao usuário não encontrada neste workspace.",
            )
        return person

    async def get_my_person_address(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        membership: WorkspaceMember,
    ) -> PessoasMyAddressRead:
        person = await self._ensure_my_person(db, workspace_id, user_id)
        can_open = await self._can_member_open_pessoas(db, workspace_id, membership)
        return PessoasMyAddressRead(
            person_id=person.id,
            person_code=person.code,
            person_name=person.name,
            workspace_id=workspace_id,
            can_open_in_pessoas=can_open,
            addr_postcode=person.addr_postcode,
            addr_street=person.addr_street,
            addr_number=person.addr_number,
            addr_complement=person.addr_complement,
            addr_neighborhood=person.addr_neighborhood,
            addr_city=person.addr_city,
            addr_state=person.addr_state,
            addr_ibge_code=person.addr_ibge_code,
        )

    async def update_my_person_address(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        membership: WorkspaceMember,
        payload: PessoasMyAddressUpdate,
    ) -> PessoasMyAddressRead:
        person = await self._ensure_my_person(db, workspace_id, user_id)
        data = payload.model_dump(exclude_unset=True)
        for field_name, raw_val in data.items():
            if not field_name.startswith("addr_"):
                continue
            cleaned = raw_val.strip() if isinstance(raw_val, str) else raw_val
            if cleaned == "":
                cleaned = None
            elif field_name == "addr_state" and isinstance(cleaned, str):
                cleaned = cleaned.upper()[:2]
            setattr(person, field_name, cleaned)

        await self._sync_person_integrations(
            db,
            workspace_id,
            person,
            auto_link_contact=False,
        )
        await db.commit()
        await db.refresh(person)

        can_open = await self._can_member_open_pessoas(db, workspace_id, membership)
        return PessoasMyAddressRead(
            person_id=person.id,
            person_code=person.code,
            person_name=person.name,
            workspace_id=workspace_id,
            can_open_in_pessoas=can_open,
            addr_postcode=person.addr_postcode,
            addr_street=person.addr_street,
            addr_number=person.addr_number,
            addr_complement=person.addr_complement,
            addr_neighborhood=person.addr_neighborhood,
            addr_city=person.addr_city,
            addr_state=person.addr_state,
            addr_ibge_code=person.addr_ibge_code,
        )

    async def _require_person(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
    ) -> PessoasPerson:
        person = await db.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if not person:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pessoa não encontrada.",
            )
        return person

    async def list_financial_accounts(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
    ) -> list[PessoasFinancialAccountRead]:
        await self._require_person(db, workspace_id, person_id)
        rows = list(
            (
                await db.scalars(
                    select(PessoasFinancialAccount)
                    .where(
                        PessoasFinancialAccount.workspace_id == workspace_id,
                        PessoasFinancialAccount.person_id == person_id,
                    )
                    .order_by(
                        PessoasFinancialAccount.is_default.desc(),
                        PessoasFinancialAccount.created_at.asc(),
                    )
                )
            ).all()
        )
        return [PessoasFinancialAccountRead.model_validate(r) for r in rows]

    async def create_financial_account(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
        payload: PessoasFinancialAccountCreate,
    ) -> PessoasFinancialAccountRead:
        await self._require_person(db, workspace_id, person_id)
        existing = list(
            (
                await db.scalars(
                    select(PessoasFinancialAccount).where(
                        PessoasFinancialAccount.workspace_id == workspace_id,
                        PessoasFinancialAccount.person_id == person_id,
                    )
                )
            ).all()
        )
        make_default = bool(payload.is_default) or len(existing) == 0
        if make_default:
            for item in existing:
                item.is_default = False

        def _clean_opt(val: str | None) -> str | None:
            if isinstance(val, str) and val.strip():
                return val.strip()
            return None

        acc = PessoasFinancialAccount(
            workspace_id=workspace_id,
            person_id=person_id,
            label=_clean_opt(payload.label),
            pix_key_type=payload.pix_key_type,
            pix_key=_clean_opt(payload.pix_key),
            bank_code=_clean_opt(payload.bank_code),
            bank_name=_clean_opt(payload.bank_name),
            agency=_clean_opt(payload.agency),
            account_number=_clean_opt(payload.account_number),
            account_type=payload.account_type,
            holder_name=_clean_opt(payload.holder_name),
            holder_document=_clean_opt(payload.holder_document),
            is_default=make_default,
            notes=_clean_opt(payload.notes),
        )
        db.add(acc)
        await db.commit()
        await db.refresh(acc)
        return PessoasFinancialAccountRead.model_validate(acc)

    async def update_financial_account(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
        account_id: uuid.UUID,
        payload: PessoasFinancialAccountUpdate,
    ) -> PessoasFinancialAccountRead:
        await self._require_person(db, workspace_id, person_id)
        acc = await db.scalar(
            select(PessoasFinancialAccount).where(
                PessoasFinancialAccount.id == account_id,
                PessoasFinancialAccount.person_id == person_id,
                PessoasFinancialAccount.workspace_id == workspace_id,
            )
        )
        if not acc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conta bancária / chave PIX não encontrada.",
            )

        data = payload.model_dump(exclude_unset=True)
        for field_name, raw_val in data.items():
            if field_name == "is_default":
                continue
            cleaned = raw_val.strip() if isinstance(raw_val, str) else raw_val
            if cleaned == "":
                cleaned = None
            setattr(acc, field_name, cleaned)

        has_pix = bool((acc.pix_key or "").strip())
        has_bank = bool((acc.bank_name or "").strip() and (acc.account_number or "").strip())
        if not has_pix and not has_bank:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Informe uma Chave PIX ou Banco e Número da Conta.",
            )

        if data.get("is_default") is True:
            others = list(
                (
                    await db.scalars(
                        select(PessoasFinancialAccount).where(
                            PessoasFinancialAccount.workspace_id == workspace_id,
                            PessoasFinancialAccount.person_id == person_id,
                            PessoasFinancialAccount.id != acc.id,
                        )
                    )
                ).all()
            )
            for other in others:
                other.is_default = False
            acc.is_default = True
        elif data.get("is_default") is False:
            acc.is_default = False

        await db.commit()
        await db.refresh(acc)
        return PessoasFinancialAccountRead.model_validate(acc)

    async def delete_financial_account(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        person_id: uuid.UUID,
        account_id: uuid.UUID,
    ) -> dict[str, str]:
        await self._require_person(db, workspace_id, person_id)
        acc = await db.scalar(
            select(PessoasFinancialAccount).where(
                PessoasFinancialAccount.id == account_id,
                PessoasFinancialAccount.person_id == person_id,
                PessoasFinancialAccount.workspace_id == workspace_id,
            )
        )
        if not acc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conta bancária / chave PIX não encontrada.",
            )

        was_default = bool(acc.is_default)
        await db.delete(acc)
        await db.flush()

        if was_default:
            next_acc = await db.scalar(
                select(PessoasFinancialAccount)
                .where(
                    PessoasFinancialAccount.workspace_id == workspace_id,
                    PessoasFinancialAccount.person_id == person_id,
                )
                .order_by(PessoasFinancialAccount.created_at.asc())
            )
            if next_acc is not None:
                next_acc.is_default = True

        await db.commit()
        return {"status": "deleted"}


pessoas_service = PessoasService()
