"""Ferramentas MCP (Model Context Protocol) somente leitura da fatia Conversa & CRM."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.conversa.schemas import ConversaContactResponse, ConversaThreadMessageResponse
from src.slices.conversa.service import (
    get_conversa_sidebar_summary,
    get_results_summary,
    get_thread_by_ref,
    list_contacts,
    list_leads,
    list_thread_messages,
    list_threads,
)

SLICE_MCP_META = {
    "slice_id": "conversa",
    "slice_label": "Conversa & CRM",
    "category": "addon",
    "description": (
        "Consulta somente leitura de conversas da caixa de entrada 1:1, mensagens por conversa, "
        "contatos do CRM, leads do funil Kanban e resumo consolidado de atendimento/vendas."
    ),
}


def _parse_uuid(raw: Any, field_name: str) -> uuid.UUID | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return uuid.UUID(str(raw).strip())
    except ValueError as err:
        raise AppException(
            message=f"UUID inválido em '{field_name}': {raw}",
            status_code=400,
            code="INVALID_UUID",
        ) from err


def _paginate(items: list[Any], raw_page: Any, raw_page_size: Any) -> tuple[list[Any], dict[str, Any]]:
    page = max(1, int(raw_page or 1))
    page_size = max(1, min(100, int(raw_page_size or 20)))
    total = len(items)
    offset = (page - 1) * page_size
    sliced = items[offset : offset + page_size]
    return sliced, {
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": offset + len(sliced) < total,
    }


def _ok(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
        "structuredContent": payload,
    }


TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_conversa_threads",
        "description": "Lista conversas da caixa de entrada 1:1 do App Conversa com filtros por canal, status, contato e busca.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "description": "Canal (whatsapp, instagram, facebook, email)"},
                "status": {"type": "string", "description": "Status da conversa (open, resolved, closed)"},
                "contact_id": {"type": "string", "description": "UUID do contato no Conversa"},
                "q": {"type": "string", "description": "Busca por código CNV-XXXX, nome ou telefone"},
                "include_tests": {"type": "boolean", "default": False, "description": "Incluir conversas de teste"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "get_conversa_thread_messages",
        "description": "Obtém os dados de uma conversa (por UUID ou código CNV-XXXX) e seu histórico paginado de mensagens.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "thread_ref": {
                    "type": "string",
                    "description": "UUID da conversa ou código curto CNV-XXXX",
                },
                "q": {"type": "string", "description": "Filtro textual nas mensagens"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 30},
            },
            "required": ["thread_ref"],
        },
    },
    {
        "name": "list_conversa_contacts",
        "description": "Lista contatos do CRM no Conversa com filtros por canal, origem, nome, telefone ou documento.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Busca por nome, telefone, cidade ou CPF/CNPJ"},
                "channel": {"type": "string", "description": "Canal de origem (whatsapp, instagram, etc.)"},
                "source": {"type": "string", "description": "Origem do contato"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "list_conversa_leads",
        "description": "Lista leads e oportunidades do Pipeline Kanban do CRM com filtros por estágio e busca textual.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage": {
                    "type": "string",
                    "description": "Estágio do funil (ex: novo, qualificado, agendado, proposta, ganho, perdido)",
                },
                "q": {"type": "string", "description": "Busca por título, nome do contato, telefone ou notas"},
                "include_tests": {"type": "boolean", "default": False},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "get_conversa_summary",
        "description": "Retorna o resumo consolidado do Conversa/CRM: não lidas, pastas, leads por estágio e métricas de conversão.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP somente leitura da fatia conversa."""
    _ = user

    if tool_name == "list_conversa_threads":
        threads = await list_threads(
            session=session,
            workspace_id=workspace_id,
            channel=arguments.get("channel"),
            status_filter=arguments.get("status"),
            include_tests=bool(arguments.get("include_tests", False)),
            contact_id=_parse_uuid(arguments.get("contact_id"), "contact_id"),
            q=arguments.get("q"),
        )
        rows = [t.model_dump(mode="json") for t in threads]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size"))
        return _ok({"items": items, "pagination": pagination})

    if tool_name == "get_conversa_thread_messages":
        thread_ref = str(arguments.get("thread_ref") or "").strip()
        if not thread_ref:
            raise AppException(
                message="Parâmetro 'thread_ref' (UUID ou CNV-XXXX) é obrigatório.",
                status_code=400,
                code="MISSING_THREAD_REF",
            )
        thread = await get_thread_by_ref(session, workspace_id, thread_ref)
        messages = await list_thread_messages(
            session=session,
            workspace_id=workspace_id,
            thread_id=thread.id,
            q=arguments.get("q"),
        )
        msg_rows = [ConversaThreadMessageResponse.model_validate(m).model_dump(mode="json") for m in messages]
        items, pagination = _paginate(msg_rows, arguments.get("page"), arguments.get("page_size") or 30)
        return _ok(
            {
                "thread": thread.model_dump(mode="json"),
                "items": items,
                "pagination": pagination,
            }
        )

    if tool_name == "list_conversa_contacts":
        contacts = await list_contacts(
            session=session,
            workspace_id=workspace_id,
            channel=arguments.get("channel"),
            source=arguments.get("source"),
            q=arguments.get("q"),
        )
        rows = [ConversaContactResponse.model_validate(c).model_dump(mode="json") for c in contacts]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size"))
        return _ok({"items": items, "pagination": pagination})

    if tool_name == "list_conversa_leads":
        leads = await list_leads(
            session=session,
            workspace_id=workspace_id,
            stage=arguments.get("stage"),
            include_tests=bool(arguments.get("include_tests", False)),
        )
        rows = [lead.model_dump(mode="json") for lead in leads]
        q_val = str(arguments.get("q") or "").strip().lower()
        if q_val:
            rows = [
                r
                for r in rows
                if q_val in str(r.get("title") or "").lower()
                or q_val in str(r.get("contact_name") or "").lower()
                or q_val in str(r.get("contact_phone") or "").lower()
                or q_val in str(r.get("notes") or "").lower()
            ]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size"))
        return _ok({"items": items, "pagination": pagination})

    if tool_name == "get_conversa_summary":
        sidebar = await get_conversa_sidebar_summary(session, workspace_id)
        results = await get_results_summary(session, workspace_id)
        leads = await list_leads(session, workspace_id, include_tests=False)
        stage_counts: dict[str, int] = {}
        for lead in leads:
            stage_counts[lead.stage] = stage_counts.get(lead.stage, 0) + 1
        return _ok(
            {
                "sidebar": sidebar.model_dump(mode="json"),
                "results": results.model_dump(mode="json"),
                "leads_by_stage": stage_counts,
                "total_active_leads": len(leads),
            }
        )

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
