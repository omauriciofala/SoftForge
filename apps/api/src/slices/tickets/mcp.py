"""Ferramentas MCP (Model Context Protocol) da fatia Tickets (Chamados / OM / FSM)."""

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.tickets.models import TicketsItem, TicketsTimelineEvent
from src.slices.tickets.schemas import (
    TicketsItemCreate,
    TicketsItemUpdate,
    TicketsTimelineEventCreate,
    TicketsTimelineEventRead,
)
from src.slices.tickets.service import (
    add_ticket_timeline_event,
    create_ticket,
    ensure_tickets_seed,
    update_ticket,
)

SLICE_MCP_META = {
    "slice_id": "tickets",
    "slice_label": "Tickets & Chamados",
    "category": "addon",
    "description": "Gestão de chamados operacionais (OM), protocolos, timeline de atendimento e acionamentos.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_tickets",
        "description": "Lista chamados operacionais (Tickets) do workspace com filtros opcionais de status e prioridade.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["OPEN", "IN_PROGRESS", "WAITING_FIELD", "RESOLVED", "CLOSED", "CANCELLED"],
                    "description": "Filtrar por status do chamado",
                },
                "priority": {
                    "type": "string",
                    "enum": ["LOW", "NORMAL", "HIGH", "CRITICAL"],
                    "description": "Filtrar por prioridade",
                },
                "search": {
                    "type": "string",
                    "description": "Busca textual por protocolo ou título",
                },
                "limit": {
                    "type": "integer",
                    "default": 20,
                    "description": "Limite máximo de chamados",
                },
            },
        },
    },
    {
        "name": "get_ticket",
        "description": "Obtém os detalhes completos e a linha do tempo de eventos de um chamado pelo UUID ou protocolo (ex: CHM-2026-0001).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {
                    "type": "string",
                    "description": "UUID do chamado ou protocolo (ex: 'CHM-2026-0001')",
                },
            },
            "required": ["ticket_id"],
        },
    },
    {
        "name": "create_ticket",
        "description": "Abre um novo chamado operacional no workspace com geração automática de protocolo e SLA.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Título descritivo do chamado"},
                "description": {"type": "string", "description": "Descrição detalhada da ocorrência ou solicitação"},
                "priority": {
                    "type": "string",
                    "enum": ["LOW", "NORMAL", "HIGH", "CRITICAL"],
                    "default": "NORMAL",
                },
                "city": {"type": "string", "description": "Cidade de atendimento (opcional)"},
                "state": {"type": "string", "description": "UF (opcional)"},
                "notes": {"type": "string", "description": "Observações técnicas adicionais"},
                "dispatch_field_occur": {
                    "type": "boolean",
                    "default": False,
                    "description": "Se verdadeiro, despacha acionamento de campo automaticamente",
                },
                "create_backoffice_task": {
                    "type": "boolean",
                    "default": False,
                    "description": "Se verdadeiro, gera tarefa vinculada de BackOffice",
                },
            },
            "required": ["title"],
        },
    },
    {
        "name": "reply_ticket",
        "description": "Adiciona uma anotação, parecer técnico ou resposta na linha do tempo de um chamado.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {
                    "type": "string",
                    "description": "UUID do chamado ou protocolo (ex: 'CHM-2026-0001')",
                },
                "message": {"type": "string", "description": "Mensagem ou parecer técnico a registrar"},
                "event_type": {
                    "type": "string",
                    "default": "NOTE",
                    "description": "Tipo do evento (NOTE, AGENT_ANALYSIS, RESOLUTION)",
                },
            },
            "required": ["ticket_id", "message"],
        },
    },
    {
        "name": "update_ticket_status",
        "description": "Atualiza o status, prioridade ou notas de fechamento de um chamado.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {
                    "type": "string",
                    "description": "UUID do chamado ou protocolo (ex: 'CHM-2026-0001')",
                },
                "status": {
                    "type": "string",
                    "enum": ["OPEN", "IN_PROGRESS", "WAITING_FIELD", "RESOLVED", "CLOSED", "CANCELLED"],
                    "description": "Novo status do chamado",
                },
                "priority": {
                    "type": "string",
                    "enum": ["LOW", "NORMAL", "HIGH", "CRITICAL"],
                    "description": "Nova prioridade (opcional)",
                },
                "notes": {"type": "string", "description": "Notas técnicas atualizadas (opcional)"},
            },
            "required": ["ticket_id", "status"],
        },
    },
]


async def _resolve_ticket(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ref: str,
) -> TicketsItem | None:
    clean = ref.strip()
    try:
        uid = uuid.UUID(clean)
        stmt = select(TicketsItem).where(
            TicketsItem.id == uid,
            TicketsItem.workspace_id == workspace_id,
        )
    except ValueError:
        stmt = select(TicketsItem).where(
            TicketsItem.protocol.ilike(clean),
            TicketsItem.workspace_id == workspace_id,
        )
    res = await session.execute(stmt)
    return res.scalar_one_or_none()


def _serialize_ticket(item: TicketsItem, timeline: list[TicketsTimelineEvent] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(item.id),
        "workspace_id": str(item.workspace_id),
        "protocol": item.protocol,
        "title": item.title,
        "description": item.description,
        "status": item.status,
        "priority": item.priority,
        "city": item.city,
        "state": item.state,
        "notes": item.notes,
        "created_by_name": item.created_by_name,
        "sla_due_at": item.sla_due_at.isoformat() if item.sla_due_at else None,
        "closed_at": item.closed_at.isoformat() if item.closed_at else None,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }
    if timeline is not None:
        out["timeline"] = [
            TicketsTimelineEventRead.model_validate(ev).model_dump(mode="json")
            for ev in timeline
        ]
    return out


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP da fatia tickets."""
    await ensure_tickets_seed(session, workspace_id)
    author_name = (
        getattr(user, "full_name", None)
        or getattr(user, "email", None)
        or "Agente MCP"
    )

    if tool_name == "list_tickets":
        stmt = select(TicketsItem).where(TicketsItem.workspace_id == workspace_id)
        if arguments.get("status"):
            stmt = stmt.where(TicketsItem.status == str(arguments["status"]).upper())
        if arguments.get("priority"):
            stmt = stmt.where(TicketsItem.priority == str(arguments["priority"]).upper())
        if arguments.get("search"):
            q = f"%{str(arguments['search']).strip()}%"
            stmt = stmt.where(
                TicketsItem.title.ilike(q) | TicketsItem.protocol.ilike(q)
            )
        limit = max(1, min(int(arguments.get("limit", 20)), 100))
        stmt = stmt.order_by(TicketsItem.created_at.desc()).limit(limit)
        res = await session.execute(stmt)
        rows = list(res.scalars().all())
        payload = [_serialize_ticket(r) for r in rows]
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"tickets": payload, "total": len(payload)}, indent=2),
                }
            ]
        }

    if tool_name == "get_ticket":
        item = await _resolve_ticket(session, workspace_id, str(arguments["ticket_id"]))
        if not item:
            return {
                "content": [{"type": "text", "text": f"Chamado '{arguments['ticket_id']}' não encontrado."}],
                "isError": True,
            }
        tl_stmt = (
            select(TicketsTimelineEvent)
            .where(
                TicketsTimelineEvent.ticket_id == item.id,
                TicketsTimelineEvent.workspace_id == workspace_id,
            )
            .order_by(TicketsTimelineEvent.created_at.asc())
        )
        tl_res = await session.execute(tl_stmt)
        timeline = list(tl_res.scalars().all())
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(_serialize_ticket(item, timeline), indent=2),
                }
            ]
        }

    if tool_name == "create_ticket":
        req = TicketsItemCreate(
            title=str(arguments["title"]).strip(),
            description=arguments.get("description"),
            priority=str(arguments.get("priority", "NORMAL")).upper(),
            city=arguments.get("city"),
            state=arguments.get("state"),
            notes=arguments.get("notes"),
            dispatch_field_occur=bool(arguments.get("dispatch_field_occur", False)),
            create_backoffice_task=bool(arguments.get("create_backoffice_task", False)),
        )
        item = await create_ticket(session, workspace_id, req, author_name=author_name)
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(_serialize_ticket(item), indent=2),
                }
            ]
        }

    if tool_name == "reply_ticket":
        item = await _resolve_ticket(session, workspace_id, str(arguments["ticket_id"]))
        if not item:
            return {
                "content": [{"type": "text", "text": f"Chamado '{arguments['ticket_id']}' não encontrado."}],
                "isError": True,
            }
        ev_req = TicketsTimelineEventCreate(
            event_type=str(arguments.get("event_type", "NOTE")).upper(),
            author_name=author_name,
            message=str(arguments["message"]).strip(),
        )
        ev = await add_ticket_timeline_event(session, workspace_id, item.id, ev_req, author_name=author_name)
        ev_dict = TicketsTimelineEventRead.model_validate(ev).model_dump(mode="json")
        return {"content": [{"type": "text", "text": json.dumps(ev_dict, indent=2)}]}

    if tool_name == "update_ticket_status":
        item = await _resolve_ticket(session, workspace_id, str(arguments["ticket_id"]))
        if not item:
            return {
                "content": [{"type": "text", "text": f"Chamado '{arguments['ticket_id']}' não encontrado."}],
                "isError": True,
            }
        upd = TicketsItemUpdate(
            status=str(arguments["status"]).upper(),
            priority=str(arguments["priority"]).upper() if arguments.get("priority") else None,
            notes=arguments.get("notes"),
        )
        updated = await update_ticket(session, workspace_id, item.id, upd, author_name=author_name)
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(_serialize_ticket(updated), indent=2),
                }
            ]
        }

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
