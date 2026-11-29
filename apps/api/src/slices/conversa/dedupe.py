"""Saneamento idempotente de contatos duplicados do Conversa por telefone BR equivalente."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.phone_utils import (
    extract_contact_canonical_phone,
    is_whatsapp_lid,
    phones_are_equivalent,
)
from src.slices.conversa.models import (
    ConversaContact,
    ConversaThread,
)

try:
    from src.slices.pessoas.models import (
        PessoasPerson,
        PessoasRegistrationInvite,
    )
except ModuleNotFoundError:  # Deletion test (ADR-0007)
    PessoasPerson = None  # type: ignore[misc,assignment]
    PessoasRegistrationInvite = None  # type: ignore[misc,assignment]


def _pick_winner(
    group: list[ConversaContact],
    thread_counts: dict[uuid.UUID, int],
) -> ConversaContact:
    """Seleciona o contato vencedor priorizando vínculo 1:1, Org N:1 e mais threads."""
    return sorted(
        group,
        key=lambda c: (
            0 if c.person_id is not None else 1,
            0 if c.organization_person_id is not None else 1,
            -(thread_counts.get(c.id, 0)),
            c.created_at,
            str(c.id),
        ),
    )[0]


async def dedupe_workspace_contacts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    apply: bool = False,
) -> dict[str, Any]:
    """Identifica e (quando `apply=True`) unifica contatos duplicados com telefone equivalente."""
    contacts = list(
        (
            await session.scalars(
                select(ConversaContact)
                .where(ConversaContact.workspace_id == workspace_id)
                .order_by(ConversaContact.created_at.asc())
            )
        ).all()
    )

    threads = list(
        (
            await session.scalars(
                select(ConversaThread).where(ConversaThread.workspace_id == workspace_id)
            )
        ).all()
    )
    thread_counts: dict[uuid.UUID, int] = {}
    for th in threads:
        thread_counts[th.contact_id] = thread_counts.get(th.contact_id, 0) + 1

    clusters: list[list[ConversaContact]] = []
    cluster_phones: list[list[str]] = []

    for contact in contacts:
        c_phone = extract_contact_canonical_phone(
            contact.phone, contact.wa_identity, contact.wa_user_id
        )
        if not c_phone:
            continue

        matched_indices: list[int] = []
        for idx, phones_in_cluster in enumerate(cluster_phones):
            if any(phones_are_equivalent(c_phone, p) for p in phones_in_cluster):
                matched_indices.append(idx)

        if not matched_indices:
            clusters.append([contact])
            cluster_phones.append([c_phone])
        else:
            primary_idx = matched_indices[0]
            clusters[primary_idx].append(contact)
            cluster_phones[primary_idx].append(c_phone)
            for extra_idx in reversed(matched_indices[1:]):
                clusters[primary_idx].extend(clusters.pop(extra_idx))
                cluster_phones[primary_idx].extend(cluster_phones.pop(extra_idx))

    dup_groups = [grp for grp in clusters if len(grp) > 1]
    merges: list[dict[str, Any]] = []
    merged_contacts_count = 0

    for grp in dup_groups:
        winner = _pick_winner(grp, thread_counts)
        losers = [c for c in grp if c.id != winner.id]
        winner_phone = extract_contact_canonical_phone(
            winner.phone, winner.wa_identity, winner.wa_user_id
        )
        merges.append(
            {
                "winner_id": str(winner.id),
                "winner_name": winner.name,
                "canonical_phone": winner_phone,
                "loser_ids": [str(loser.id) for loser in losers],
                "losers_count": len(losers),
            }
        )
        merged_contacts_count += len(losers)

        if not apply:
            continue

        winner.canonical_phone = winner_phone
        if not winner.phone and winner_phone:
            winner.phone = winner_phone

        for loser in losers:
            if winner.person_id is None and loser.person_id is not None:
                winner.person_id = loser.person_id
            if (
                winner.organization_person_id is None
                and loser.organization_person_id is not None
            ):
                winner.organization_person_id = loser.organization_person_id
            if winner.favorite_folder_id is None and loser.favorite_folder_id is not None:
                winner.favorite_folder_id = loser.favorite_folder_id
            if loser.notes:
                winner.notes = (
                    f"{winner.notes}\n{loser.notes}".strip()
                    if winner.notes and loser.notes not in winner.notes
                    else (winner.notes or loser.notes)
                )
            merged_ficha = dict(loser.ficha or {})
            merged_ficha.update(dict(winner.ficha or {}))
            winner.ficha = merged_ficha
            if not winner.wa_user_id and loser.wa_user_id and is_whatsapp_lid(loser.wa_user_id):
                winner.wa_user_id = loser.wa_user_id
            elif not winner.wa_user_id and is_whatsapp_lid(loser.wa_identity):
                winner.wa_user_id = loser.wa_identity

            await session.execute(
                update(ConversaThread)
                .where(
                    ConversaThread.workspace_id == workspace_id,
                    ConversaThread.contact_id == loser.id,
                )
                .values(contact_id=winner.id)
            )
            if PessoasPerson is not None:
                await session.execute(
                    update(PessoasPerson)
                    .where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.whatsapp_contact_id == loser.id,
                    )
                    .values(whatsapp_contact_id=winner.id)
                )
            if PessoasRegistrationInvite is not None:
                await session.execute(
                    update(PessoasRegistrationInvite)
                    .where(
                        PessoasRegistrationInvite.workspace_id == workspace_id,
                        PessoasRegistrationInvite.conversa_contact_id == loser.id,
                    )
                    .values(conversa_contact_id=winner.id)
                )
            await session.delete(loser)

        session.add(winner)

    if apply and dup_groups:
        await session.commit()

    return {
        "workspace_id": str(workspace_id),
        "apply": apply,
        "duplicate_groups": len(dup_groups),
        "merged_contacts": merged_contacts_count,
        "merges": merges,
    }
