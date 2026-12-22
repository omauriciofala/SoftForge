"""Ferramentas MCP (Model Context Protocol) somente leitura da fatia Legendários (Vale das Mesas)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.phone_utils import digits_only
from src.slices.legendarios.catalog_service import format_event_schedule_label, resolve_next_occurrence_dt
from src.slices.legendarios.deps import (
    FUNCOES_SERVO,
    SAO_PAULO_TZ,
    format_br_phone_display,
    format_top_label,
    parse_uuid_or_none,
)
from src.slices.legendarios.models import (
    LegendarioEvento,
    LegendarioIgreja,
    LegendarioProfile,
    LegendarioServo,
    LegendarioSetor,
)
from src.slices.legendarios.servos_patches_service import build_patches_for_person
from src.slices.pessoas.models import PessoasPerson

SLICE_MCP_META = {
    "slice_id": "legendarios",
    "slice_label": "Legendários (Vale das Mesas)",
    "category": "addon",
    "description": (
        "Consulta somente leitura de membros Legendários, eventos (TOPs, Manadas, Oração), "
        "atuações de Servos por setor e patches conquistados."
    ),
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_legendarios",
        "description": "Busca Legendários cadastrados no workspace por nome, Nº LGND, CPF ou igreja.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Termo de busca (nome, Nº LGND ou cidade)"},
                "igreja_id": {"type": "string", "description": "UUID opcional da igreja"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "list_legendarios_events",
        "description": "Lista eventos da comunidade Legendários (TOP, Servos, Manada, Oração, Genérico).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tipo": {"type": "string", "description": "Filtro opcional por tipo (top, servos, manada, oracao, generico)"},
                "only_upcoming": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 30},
            },
        },
    },
    {
        "name": "list_legendarios_servos",
        "description": "Lista atuações de Servos em TOPs filtradas por evento TOP, setor ou pessoa.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "evento_top_id": {"type": "string", "description": "UUID opcional do evento TOP"},
                "setor_id": {"type": "string", "description": "UUID opcional do setor"},
                "person_id": {"type": "string", "description": "UUID opcional da pessoa"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "get_legendario_patches",
        "description": "Consulta a coleção completa de patches de um Legendário por person_id, numero_id ou cpf.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "person_id": {"type": "string", "description": "UUID da pessoa"},
                "numero_id": {"type": "string", "description": "Número do Legendário"},
                "cpf": {"type": "string", "description": "CPF (11 dígitos)"},
            },
        },
    },
]


def _text(payload: Any) -> dict[str, Any]:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(payload, indent=2, ensure_ascii=False, default=str),
            }
        ]
    }


def _error(message: str) -> dict[str, Any]:
    return {
        "isError": True,
        "content": [{"type": "text", "text": json.dumps({"error": message}, ensure_ascii=False)}],
    }


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    _ = user
    if tool_name == "search_legendarios":
        q = str(arguments.get("q") or "").strip()
        igreja_uid = parse_uuid_or_none(arguments.get("igreja_id"))
        limit = max(1, min(100, int(arguments.get("limit") or 20)))

        stmt = (
            select(PessoasPerson, LegendarioProfile)
            .join(
                LegendarioProfile,
                (LegendarioProfile.person_id == PessoasPerson.id)
                & (LegendarioProfile.workspace_id == workspace_id),
            )
            .where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
            )
            .order_by(PessoasPerson.name.asc())
        )
        if igreja_uid is not None:
            stmt = stmt.where(LegendarioProfile.igreja_id == igreja_uid)
        if q:
            escaped = q.replace("%", r"\%").replace("_", r"\_")
            digits = digits_only(q)
            conds: list[ColumnElement[bool]] = [
                PessoasPerson.name.ilike(f"%{escaped}%"),
                PessoasPerson.addr_city.ilike(f"%{escaped}%"),
                LegendarioProfile.igreja.ilike(f"%{escaped}%"),
            ]
            if digits:
                conds.append(LegendarioProfile.numero_id.ilike(f"%{digits}%"))
                conds.append(PessoasPerson.doc_num == digits)
            stmt = stmt.where(or_(*conds))

        rows = (await session.execute(stmt.limit(limit))).all()
        igrejas_map = {
            i.id: i.nome
            for i in (
                await session.execute(
                    select(LegendarioIgreja).where(LegendarioIgreja.workspace_id == workspace_id)
                )
            )
            .scalars()
            .all()
        }
        return _text(
            {
                "total": len(rows),
                "items": [
                    {
                        "person_id": str(person.id),
                        "name": person.name,
                        "papel": profile.papel if profile else "senderista",
                        "numero_id": profile.numero_id if profile else None,
                        "cidade": f"{person.addr_city}/{person.addr_state}" if person.addr_city else None,
                        "igreja": (
                            igrejas_map.get(profile.igreja_id)
                            if profile and profile.igreja_id
                            else (profile.igreja if profile else None)
                        ),
                        "telefone": format_br_phone_display(person.ct_mobile_phone),
                    }
                    for person, profile in rows
                ],
            }
        )

    if tool_name == "list_legendarios_events":
        tipo = str(arguments.get("tipo") or "").strip().lower()
        only_upcoming = bool(arguments.get("only_upcoming", False))
        limit = max(1, min(100, int(arguments.get("limit") or 30)))

        ev_stmt = select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
        if tipo:
            ev_stmt = ev_stmt.where(LegendarioEvento.tipo == tipo)
        events = (
            await session.execute(ev_stmt.order_by(LegendarioEvento.created_at.desc()).limit(limit))
        ).scalars().all()
        now_sp = datetime.now(SAO_PAULO_TZ)

        result: list[dict[str, Any]] = []
        for ev in events:
            next_dt = resolve_next_occurrence_dt(ev, now_sp)
            if only_upcoming and not ev.recorrente and next_dt is not None and next_dt < now_sp:
                continue
            result.append(
                {
                    "id": str(ev.id),
                    "slug": ev.slug,
                    "nome": ev.nome,
                    "tipo": ev.tipo,
                    "numero_top": ev.numero_top if not ev.sem_numero else None,
                    "sem_numero": bool(ev.sem_numero),
                    "recorrente": bool(ev.recorrente),
                    "recorrencia_label": format_event_schedule_label(ev),
                    "data_inicio": next_dt.isoformat() if next_dt else None,
                    "local": ev.local,
                }
            )
        return _text({"total": len(result), "eventos": result})

    if tool_name == "list_legendarios_servos":
        top_uid = parse_uuid_or_none(arguments.get("evento_top_id"))
        setor_uid = parse_uuid_or_none(arguments.get("setor_id"))
        person_uid = parse_uuid_or_none(arguments.get("person_id"))
        limit = max(1, min(200, int(arguments.get("limit") or 50)))

        sv_stmt = (
            select(LegendarioServo, PessoasPerson, LegendarioEvento, LegendarioSetor)
            .join(PessoasPerson, PessoasPerson.id == LegendarioServo.person_id)
            .join(LegendarioEvento, LegendarioEvento.id == LegendarioServo.evento_top_id)
            .outerjoin(LegendarioSetor, LegendarioSetor.id == LegendarioServo.setor_id)
            .where(
                LegendarioServo.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
        if top_uid is not None:
            sv_stmt = sv_stmt.where(LegendarioServo.evento_top_id == top_uid)
        if setor_uid is not None:
            sv_stmt = sv_stmt.where(LegendarioServo.setor_id == setor_uid)
        if person_uid is not None:
            sv_stmt = sv_stmt.where(LegendarioServo.person_id == person_uid)

        rows_sv = (await session.execute(sv_stmt.order_by(PessoasPerson.name.asc()).limit(limit))).all()
        return _text(
            {
                "total": len(rows_sv),
                "servos": [
                    {
                        "id": str(sv.id),
                        "person_id": str(person.id),
                        "person_name": person.name,
                        "evento_top_id": str(ev.id),
                        "top_label": format_top_label(ev, short=True) or ev.nome,
                        "setor_id": str(setor.id) if setor else None,
                        "setor_nome": setor.nome if setor else None,
                        "funcao": sv.funcao,
                        "funcao_label": FUNCOES_SERVO.get(sv.funcao, sv.funcao),
                        "origem": sv.origem,
                    }
                    for sv, person, ev, setor in rows_sv
                ],
            }
        )

    if tool_name == "get_legendario_patches":
        pid = parse_uuid_or_none(arguments.get("person_id"))
        num_digits = digits_only(arguments.get("numero_id"))
        cpf_digits = digits_only(arguments.get("cpf"))

        person: PessoasPerson | None = None
        if pid is not None:
            person = (
                await session.execute(
                    select(PessoasPerson)
                    .join(LegendarioProfile, LegendarioProfile.person_id == PessoasPerson.id)
                    .where(
                        PessoasPerson.workspace_id == workspace_id,
                        LegendarioProfile.workspace_id == workspace_id,
                        PessoasPerson.id == pid,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
        elif num_digits:
            person = (
                await session.execute(
                    select(PessoasPerson)
                    .join(LegendarioProfile, LegendarioProfile.person_id == PessoasPerson.id)
                    .where(
                        LegendarioProfile.workspace_id == workspace_id,
                        LegendarioProfile.numero_id == num_digits,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
        elif cpf_digits:
            person = (
                await session.execute(
                    select(PessoasPerson)
                    .join(LegendarioProfile, LegendarioProfile.person_id == PessoasPerson.id)
                    .where(
                        PessoasPerson.workspace_id == workspace_id,
                        LegendarioProfile.workspace_id == workspace_id,
                        PessoasPerson.doc_num == cpf_digits,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
        else:
            return _error("Informe person_id, numero_id ou cpf para consultar patches.")

        if person is None:
            return _error("Legendário não encontrado.")

        patches = await build_patches_for_person(session, workspace_id, person)
        return _text(
            {
                "person_id": str(person.id),
                "name": person.name,
                "patches": patches,
            }
        )

    return _error(f"Tool Legendários desconhecida: {tool_name}")
