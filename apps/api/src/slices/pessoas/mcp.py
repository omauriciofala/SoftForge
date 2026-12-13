"""Ferramentas MCP (Model Context Protocol) somente leitura da fatia Pessoas."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.pessoas.service import pessoas_service

SLICE_MCP_META = {
    "slice_id": "pessoas",
    "slice_label": "Pessoas (Cadastro Único)",
    "category": "addon",
    "description": (
        "Consulta somente leitura ao Cadastro Único de Pessoas (PF/PJ, clientes, fornecedores, "
        "colaboradores), fichas detalhadas com resumo financeiro opcional e grupos."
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
        "name": "list_pessoas",
        "description": "Lista pessoas (PF/PJ, clientes, fornecedores, colaboradores) do Cadastro Único com filtros e paginação.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Busca por nome, código PES-XXXX, documento, telefone ou e-mail"},
                "person_type": {
                    "type": "string",
                    "enum": ["PF", "PJ"],
                    "description": "Filtrar por Pessoa Física (PF) ou Jurídica (PJ)",
                },
                "role": {
                    "type": "string",
                    "description": "Filtrar por papel (ex: customer, supplier, employee, partner)",
                },
                "group_id": {"type": "string", "description": "UUID do grupo de pessoas"},
                "status": {"type": "string", "description": "Filtrar por status (active, inactive)"},
                "trashed": {"type": "boolean", "default": False, "description": "Listar registros na lixeira"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "get_pessoa",
        "description": "Obtém a ficha completa de uma pessoa pelo UUID ou código (ex: PES-0001), com resumo financeiro opcional.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "person_id": {
                    "type": "string",
                    "description": "UUID ou código curto da pessoa (ex: PES-0001)",
                },
                "include_financial_summary": {
                    "type": "boolean",
                    "default": False,
                    "description": "Se verdadeiro, inclui os KPIs financeiros da pessoa no Finanças",
                },
            },
            "required": ["person_id"],
        },
    },
    {
        "name": "list_pessoas_groups",
        "description": "Lista os grupos de classificação cadastrados na fatia Pessoas.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Filtro textual por nome do grupo"},
                "trashed": {"type": "boolean", "default": False},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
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
    """Executa uma tool MCP somente leitura da fatia pessoas."""
    _ = user

    if tool_name == "list_pessoas":
        persons = await pessoas_service.list_persons(
            session,
            workspace_id,
            q=arguments.get("q"),
            person_type=arguments.get("person_type"),
            role=arguments.get("role"),
            group_id=_parse_uuid(arguments.get("group_id"), "group_id"),
            status_filter=arguments.get("status"),
            trashed=bool(arguments.get("trashed", False)),
        )
        rows = [p.model_dump(mode="json") for p in persons]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size"))
        return _ok({"items": items, "pagination": pagination})

    if tool_name == "get_pessoa":
        person_ref = str(arguments.get("person_id") or "").strip()
        if not person_ref:
            raise AppException(
                message="Parâmetro 'person_id' é obrigatório.",
                status_code=400,
                code="MISSING_PERSON_ID",
            )
        person = await pessoas_service.get_person(session, workspace_id, person_ref)
        payload: dict[str, Any] = person.model_dump(mode="json")
        if bool(arguments.get("include_financial_summary", False)):
            try:
                from src.slices.financas.service import get_person_financial_overview

                overview = await get_person_financial_overview(
                    db=session,
                    workspace_id=workspace_id,
                    person_id=person.id,
                    summary_only=True,
                )
                payload["financial_summary"] = overview.model_dump(mode="json")
            except Exception as exc:
                payload["financial_summary_error"] = str(exc)
        return _ok(payload)

    if tool_name == "list_pessoas_groups":
        groups = await pessoas_service.list_groups(
            session,
            workspace_id,
            q=arguments.get("q"),
            trashed=bool(arguments.get("trashed", False)),
        )
        rows = [g.model_dump(mode="json") for g in groups]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size"))
        return _ok({"items": items, "pagination": pagination})

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
