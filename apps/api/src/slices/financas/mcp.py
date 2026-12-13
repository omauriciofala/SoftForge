"""Ferramentas MCP (Model Context Protocol) somente leitura da fatia Finanças."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.financas.service import (
    get_cash_flow,
    get_dre_summary,
    list_accounts_overview,
    list_categories,
    list_cost_centers,
    list_entries,
    list_upcoming_due_entries,
)

SLICE_MCP_META = {
    "slice_id": "financas",
    "slice_label": "Finanças (Contas, Caixa & DRE)",
    "category": "addon",
    "description": (
        "Consulta somente leitura de contas a pagar/receber, próximos vencimentos, "
        "saldos de caixa/bancos, fluxo de caixa e DRE resumida."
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
        "name": "list_financas_entries",
        "description": (
            "Lista contas a pagar, contas a receber ou ambos, com filtros por período/datas, "
            "situação (aberto, vencido, vence hoje, parcial, pago), conta, categoria, centro de custo, "
            "favorecido e busca textual, além de métricas consolidadas e paginação."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entry_type": {
                    "type": "string",
                    "enum": ["payable", "receivable", "all"],
                    "default": "payable",
                    "description": "Tipo de título: payable (a pagar), receivable (a receber) ou all (ambos)",
                },
                "period": {
                    "type": "string",
                    "description": "Período (YYYY-MM, YYYY, all, this_month, last_month, next_month, this_year, last_year)",
                },
                "date_from": {"type": "string", "description": "Data inicial de vencimento (YYYY-MM-DD)"},
                "date_to": {"type": "string", "description": "Data final de vencimento (YYYY-MM-DD)"},
                "status": {
                    "type": "string",
                    "enum": ["all", "open", "overdue", "due_today", "partial", "paid"],
                    "default": "all",
                    "description": "Filtro por situação do título",
                },
                "account_id": {"type": "string", "description": "UUID da conta financeira"},
                "category_id": {"type": "string", "description": "UUID da categoria (expande subcategorias)"},
                "cost_center_id": {"type": "string", "description": "UUID do centro de custo"},
                "party_id": {"type": "string", "description": "UUID do cliente/fornecedor/favorecido"},
                "q": {"type": "string", "description": "Busca por descrição, código, documento ou favorecido"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "list_financas_upcoming_due",
        "description": (
            "Lista próximos vencimentos (contas a pagar e/ou receber em aberto) nos próximos N dias, "
            "com opção de incluir atrasados, dias até o vencimento e resumo financeiro."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days_ahead": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 365,
                    "default": 7,
                    "description": "Horizonte futuro em dias (1 a 365; padrão 7)",
                },
                "include_overdue": {
                    "type": "boolean",
                    "default": True,
                    "description": "Incluir títulos já vencidos e ainda em aberto",
                },
                "entry_type": {
                    "type": "string",
                    "enum": ["all", "payable", "receivable"],
                    "default": "all",
                    "description": "Filtrar por a pagar, a receber ou ambos",
                },
                "account_id": {"type": "string", "description": "UUID da conta financeira"},
                "category_id": {"type": "string", "description": "UUID da categoria"},
                "cost_center_id": {"type": "string", "description": "UUID do centro de custo"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "get_financas_cash_flow",
        "description": (
            "Retorna saldos atuais/projetados das contas e o fluxo de caixa (realizado e previsto) "
            "com métricas, resumo diário e movimentações paginadas."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "description": "Período (YYYY-MM, YYYY, all, this_month, last_month, next_month, this_year)",
                },
                "regime": {
                    "type": "string",
                    "enum": ["all", "realized", "projected"],
                    "default": "all",
                },
                "situation": {
                    "type": "string",
                    "enum": ["all", "realized", "open"],
                    "default": "all",
                },
                "direction": {
                    "type": "string",
                    "enum": ["all", "in", "out"],
                    "default": "all",
                },
                "account_id": {"type": "string", "description": "UUID da conta financeira"},
                "category_id": {"type": "string", "description": "UUID da categoria"},
                "cost_center_id": {"type": "string", "description": "UUID do centro de custo"},
                "q": {"type": "string", "description": "Busca textual nas movimentações"},
                "include_movements": {
                    "type": "boolean",
                    "default": True,
                    "description": "Se falso, retorna apenas saldos, métricas e resumo diário sem linhas",
                },
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "get_financas_dre_summary",
        "description": (
            "Calcula a DRE Gerencial resumida do workspace (receitas, despesas por grupo/categoria, "
            "resultado líquido e margem %) por regime de competência ou caixa, considerando rateios."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "description": "Período (YYYY-MM, YYYY, all, this_month, last_month, this_year, last_year)",
                },
                "date_from": {"type": "string", "description": "Data inicial (YYYY-MM-DD)"},
                "date_to": {"type": "string", "description": "Data final (YYYY-MM-DD)"},
                "regime": {
                    "type": "string",
                    "enum": ["competence", "cash"],
                    "default": "competence",
                    "description": "Regime: competence (competência) ou cash (caixa/liquidação)",
                },
                "cost_center_id": {"type": "string", "description": "UUID opcional do centro de custo"},
                "include_subcategories": {
                    "type": "boolean",
                    "default": True,
                    "description": "Detalhar subcategorias dentro dos grupos de receita/despesa",
                },
            },
        },
    },
    {
        "name": "list_financas_accounts",
        "description": "Lista contas bancárias, caixa físico e cartões de crédito com saldos atuais e projetados.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_type": {
                    "type": "string",
                    "enum": ["cash", "checking", "credit_card"],
                    "description": "Filtrar por tipo de conta",
                },
                "q": {"type": "string", "description": "Busca por nome da conta ou banco"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "list_financas_categories",
        "description": "Lista o Plano de Contas hierárquico (receitas e despesas) com caminhos e totais.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category_type": {
                    "type": "string",
                    "enum": ["income", "expense"],
                    "description": "Filtrar por tipo: income (receitas) ou expense (despesas)",
                },
                "q": {"type": "string", "description": "Busca por código ou nome da categoria"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
            },
        },
    },
    {
        "name": "list_financas_cost_centers",
        "description": "Lista os centros de custo do workspace com totais de receitas e despesas vinculadas.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Busca por código ou nome do centro de custo"},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
            },
        },
    },
]


def _filter_rows_by_date_range(
    rows: list[dict[str, Any]],
    date_from: str | None,
    date_to: str | None,
) -> list[dict[str, Any]]:
    df = (date_from or "").strip()[:10]
    dt = (date_to or "").strip()[:10]
    if not df and not dt:
        return rows
    filtered: list[dict[str, Any]] = []
    for r in rows:
        d = str(r.get("due_date") or "")[:10]
        if df and d < df:
            continue
        if dt and d > dt:
            continue
        filtered.append(r)
    return filtered


def _recompute_entry_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total_amount = round(
        sum(
            float(r.get("original_amount") or 0.0)
            + float(r.get("interest_amount") or 0.0)
            - float(r.get("discount_amount") or 0.0)
            for r in rows
        ),
        2,
    )
    paid_amount = round(sum(float(r.get("paid_amount") or 0.0) for r in rows), 2)
    open_amount = round(sum(float(r.get("balance_amount") or 0.0) for r in rows), 2)
    overdue_rows = [r for r in rows if r.get("is_overdue")]
    due_today_rows = [r for r in rows if r.get("is_due_today")]
    pending_count = sum(1 for r in rows if r.get("status") == "pending")
    partial_count = sum(1 for r in rows if r.get("status") == "partial")
    paid_count = sum(1 for r in rows if r.get("status") == "paid")
    return {
        "total_count": len(rows),
        "total_amount": total_amount,
        "paid_amount": paid_amount,
        "open_amount": open_amount,
        "overdue_amount": round(sum(float(r.get("balance_amount") or 0.0) for r in overdue_rows), 2),
        "overdue_count": len(overdue_rows),
        "due_today_amount": round(sum(float(r.get("balance_amount") or 0.0) for r in due_today_rows), 2),
        "due_today_count": len(due_today_rows),
        "pending_count": pending_count,
        "partial_count": partial_count,
        "paid_count": paid_count,
        "open_count": pending_count + partial_count,
    }


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP somente leitura da fatia financas."""
    _ = user

    if tool_name == "list_financas_entries":
        entry_type = str(arguments.get("entry_type") or "payable").strip().lower()
        if entry_type not in ("payable", "receivable", "all"):
            raise AppException(
                message="Parâmetro 'entry_type' inválido (use payable, receivable ou all).",
                status_code=400,
                code="INVALID_ENTRY_TYPE",
            )
        status_tab = str(arguments.get("status") or "all").strip().lower()
        date_from = arguments.get("date_from")
        date_to = arguments.get("date_to")
        effective_period = "all" if (date_from or date_to) and not arguments.get("period") else arguments.get("period")

        account_id = _parse_uuid(arguments.get("account_id"), "account_id")
        category_id = _parse_uuid(arguments.get("category_id"), "category_id")
        cost_center_id = _parse_uuid(arguments.get("cost_center_id"), "cost_center_id")
        party_id = _parse_uuid(arguments.get("party_id"), "party_id")
        q = arguments.get("q")

        types_to_fetch = ("payable", "receivable") if entry_type == "all" else (entry_type,)
        combined_rows: list[dict[str, Any]] = []
        last_filters: dict[str, Any] = {}
        single_metrics: dict[str, Any] | None = None

        for etype in types_to_fetch:
            res = await list_entries(
                db=session,
                workspace_id=workspace_id,
                entry_type=etype,
                period=effective_period,
                status_tab=status_tab,
                account_id=account_id,
                category_id=category_id,
                cost_center_id=cost_center_id,
                party_id=party_id,
                q=q,
            )
            combined_rows.extend(res.rows)
            last_filters = dict(res.filters)
            if len(types_to_fetch) == 1:
                single_metrics = dict(res.metrics)

        if date_from or date_to:
            combined_rows = _filter_rows_by_date_range(combined_rows, date_from, date_to)
            last_filters["date_from"] = (date_from or "")[:10] or last_filters.get("date_from")
            last_filters["date_to"] = (date_to or "")[:10] or last_filters.get("date_to")
            metrics = _recompute_entry_metrics(combined_rows)
        elif len(types_to_fetch) == 1 and single_metrics is not None:
            metrics = single_metrics
        else:
            combined_rows.sort(key=lambda r: (str(r.get("due_date") or ""), str(r.get("code") or "")))
            metrics = _recompute_entry_metrics(combined_rows)
            metrics["payable_open_amount"] = round(
                sum(float(r.get("balance_amount") or 0.0) for r in combined_rows if r.get("entry_type") == "payable"),
                2,
            )
            metrics["receivable_open_amount"] = round(
                sum(float(r.get("balance_amount") or 0.0) for r in combined_rows if r.get("entry_type") == "receivable"),
                2,
            )

        last_filters["entry_type"] = entry_type
        items, pagination = _paginate(combined_rows, arguments.get("page"), arguments.get("page_size"))
        return _ok(
            {
                "items": items,
                "metrics": metrics,
                "filters": last_filters,
                "pagination": pagination,
            }
        )

    if tool_name == "list_financas_upcoming_due":
        data = await list_upcoming_due_entries(
            db=session,
            workspace_id=workspace_id,
            days_ahead=int(arguments.get("days_ahead") or 7),
            include_overdue=bool(arguments.get("include_overdue", True)),
            entry_type=str(arguments.get("entry_type") or "all").strip().lower(),
            account_id=_parse_uuid(arguments.get("account_id"), "account_id"),
            category_id=_parse_uuid(arguments.get("category_id"), "category_id"),
            cost_center_id=_parse_uuid(arguments.get("cost_center_id"), "cost_center_id"),
        )
        items, pagination = _paginate(data["rows"], arguments.get("page"), arguments.get("page_size"))
        return _ok(
            {
                "items": items,
                "summary": data["summary"],
                "filters": data["filters"],
                "pagination": pagination,
            }
        )

    if tool_name == "get_financas_cash_flow":
        account_id = _parse_uuid(arguments.get("account_id"), "account_id")
        category_id = _parse_uuid(arguments.get("category_id"), "category_id")
        cost_center_id = _parse_uuid(arguments.get("cost_center_id"), "cost_center_id")
        cf = await get_cash_flow(
            db=session,
            workspace_id=workspace_id,
            period=arguments.get("period"),
            regime=str(arguments.get("regime") or "all").strip().lower(),
            situation=str(arguments.get("situation") or "all").strip().lower(),
            direction=str(arguments.get("direction") or "all").strip().lower(),
            account_id=account_id,
            category_id=category_id,
            cost_center_id=cost_center_id,
            q=arguments.get("q"),
        )
        accounts_ov = await list_accounts_overview(db=session, workspace_id=workspace_id)
        include_movements = bool(arguments.get("include_movements", True))
        if include_movements:
            movements, pagination = _paginate(cf.rows, arguments.get("page"), arguments.get("page_size"))
        else:
            movements, pagination = [], {
                "page": 1,
                "page_size": 0,
                "total": len(cf.rows),
                "has_more": False,
            }

        return _ok(
            {
                "accounts_summary": {
                    "metrics": accounts_ov.metrics,
                    "accounts": [
                        {
                            "id": str(a.id),
                            "name": a.name,
                            "account_type": a.account_type,
                            "account_type_label": a.account_type_label,
                            "current_balance": a.current_balance,
                            "projected_balance": a.projected_balance,
                            "available_limit": a.available_limit,
                            "is_default": a.is_default,
                        }
                        for a in accounts_ov.rows
                    ],
                },
                "metrics": cf.metrics,
                "daily_summary": cf.daily_summary,
                "movements": movements,
                "filters": cf.filters,
                "pagination": pagination,
            }
        )

    if tool_name == "get_financas_dre_summary":
        dre = await get_dre_summary(
            db=session,
            workspace_id=workspace_id,
            period=arguments.get("period"),
            date_from=arguments.get("date_from"),
            date_to=arguments.get("date_to"),
            regime=str(arguments.get("regime") or "competence").strip().lower(),
            cost_center_id=_parse_uuid(arguments.get("cost_center_id"), "cost_center_id"),
            include_subcategories=bool(arguments.get("include_subcategories", True)),
        )
        return _ok(dre)

    if tool_name == "list_financas_accounts":
        ov = await list_accounts_overview(
            db=session,
            workspace_id=workspace_id,
            account_type=arguments.get("account_type"),
            q=arguments.get("q"),
        )
        rows = [a.model_dump(mode="json") for a in ov.rows]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size"))
        return _ok({"items": items, "metrics": ov.metrics, "pagination": pagination})

    if tool_name == "list_financas_categories":
        cats = await list_categories(
            db=session,
            workspace_id=workspace_id,
            category_type=arguments.get("category_type"),
            q=arguments.get("q"),
        )
        rows = [c.model_dump(mode="json") for c in cats]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size") or 50)
        return _ok({"items": items, "pagination": pagination})

    if tool_name == "list_financas_cost_centers":
        ccs = await list_cost_centers(
            db=session,
            workspace_id=workspace_id,
            q=arguments.get("q"),
        )
        rows = [cc.model_dump(mode="json") for cc in ccs]
        items, pagination = _paginate(rows, arguments.get("page"), arguments.get("page_size") or 50)
        return _ok({"items": items, "pagination": pagination})

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
