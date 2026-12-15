"""Ferramentas MCP (Model Context Protocol) da fatia Carroz (Revendas de Veículos)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.carroz.schemas import CarrozVehicleCreate
from src.slices.carroz.service import (
    create_vehicle,
    get_vehicle,
    list_leads,
    list_sales,
    list_vehicles,
    map_vehicle_to_response,
)

SLICE_MCP_META = {
    "slice_id": "carroz",
    "slice_label": "Carroz (Revendas de Veículos)",
    "category": "addon",
    "description": (
        "Gestão operacional de revendas de veículos: consulta de estoque, cadastro "
        "de veículos, acompanhamento de leads e histórico de vendas fechadas."
    ),
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_carroz_vehicles",
        "description": "Lista veículos do estoque da revenda filtrados opcionalmente por status ou marca.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Status: preparation, available, reserved ou sold",
                },
                "brand": {"type": "string", "description": "Filtrar por marca"},
                "q": {"type": "string", "description": "Busca por marca, modelo, versão ou placa"},
            },
        },
    },
    {
        "name": "get_carroz_vehicle",
        "description": "Obtém ficha completa, custos e margem estimada de um veículo pelo UUID.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "vehicle_id": {"type": "string", "description": "UUID do veículo"},
            },
            "required": ["vehicle_id"],
        },
    },
    {
        "name": "create_carroz_vehicle",
        "description": "Cadastra um novo veículo no estoque da revenda.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "brand": {"type": "string", "description": "Marca do veículo"},
                "model": {"type": "string", "description": "Modelo do veículo"},
                "manufacture_year": {"type": "integer", "description": "Ano de fabricação"},
                "model_year": {"type": "integer", "description": "Ano do modelo"},
                "asking_price_cents": {"type": "integer", "description": "Preço pedido em centavos"},
                "acquisition_cost_cents": {"type": "integer", "description": "Custo de aquisição em centavos"},
                "status": {"type": "string", "default": "preparation"},
                "version": {"type": "string"},
                "color": {"type": "string"},
                "mileage_km": {"type": "integer", "default": 0},
                "plate": {"type": "string"},
                "fipe_code": {"type": "string"},
                "fipe_price_cents": {"type": "integer"},
            },
            "required": ["brand", "model", "manufacture_year", "model_year"],
        },
    },
    {
        "name": "list_carroz_leads",
        "description": "Lista leads comerciais da revenda.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage": {"type": "string", "description": "Estágio: new, contacted, negotiation, won, lost"},
                "q": {"type": "string", "description": "Busca por nome, telefone ou e-mail"},
            },
        },
    },
    {
        "name": "list_carroz_sales",
        "description": "Lista vendas fechadas da revenda com comissão fixa, custo total e margem líquida.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {},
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
    if tool_name == "list_carroz_vehicles":
        rows = await list_vehicles(
            session,
            workspace_id,
            status_filter=arguments.get("status"),
            q=arguments.get("q"),
            brand=arguments.get("brand"),
        )
        return _text([map_vehicle_to_response(v).model_dump(mode="json") for v in rows])

    if tool_name == "get_carroz_vehicle":
        raw_id = str(arguments.get("vehicle_id") or "").strip()
        try:
            vid = uuid.UUID(raw_id)
        except ValueError:
            return _error("UUID do veículo inválido.")
        veh = await get_vehicle(session, workspace_id, vid)
        return _text(map_vehicle_to_response(veh).model_dump(mode="json"))

    if tool_name == "create_carroz_vehicle":
        payload = CarrozVehicleCreate(
            brand=str(arguments["brand"]).strip(),
            model=str(arguments["model"]).strip(),
            manufacture_year=int(arguments["manufacture_year"]),
            model_year=int(arguments["model_year"]),
            asking_price_cents=int(arguments.get("asking_price_cents") or 0),
            acquisition_cost_cents=int(arguments.get("acquisition_cost_cents") or 0),
            status=arguments.get("status") or "preparation",
            version=arguments.get("version"),
            color=arguments.get("color"),
            mileage_km=int(arguments.get("mileage_km") or 0),
            plate=arguments.get("plate"),
            fipe_code=arguments.get("fipe_code"),
            fipe_price_cents=(
                int(arguments["fipe_price_cents"])
                if arguments.get("fipe_price_cents") is not None
                else None
            ),
        )
        veh = await create_vehicle(session, workspace_id, payload)
        await session.commit()
        return _text(map_vehicle_to_response(veh).model_dump(mode="json"))

    if tool_name == "list_carroz_leads":
        leads = await list_leads(
            session,
            workspace_id,
            stage=arguments.get("stage"),
            q=arguments.get("q"),
        )
        return _text([ld.model_dump(mode="json") for ld in leads])

    if tool_name == "list_carroz_sales":
        sales = await list_sales(session, workspace_id)
        return _text([s.model_dump(mode="json") for s in sales])

    return _error(f"Tool Carroz desconhecida: {tool_name}")
