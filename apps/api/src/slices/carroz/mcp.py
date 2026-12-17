"""Ferramentas MCP (Model Context Protocol) da fatia Carroz (Revendas de Veículos)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.carroz.schemas import CarrozVehicleCreate
from src.slices.carroz.service import (
    backfill_external_source_photos,
    create_vehicle,
    get_vehicle,
    list_external_sources,
    list_leads,
    list_sales,
    list_vehicles,
    map_vehicle_to_response,
    reconcile_external_source,
    upsert_external_source_metadata,
    upsert_external_vehicle,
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
    {
        "name": "list_carroz_external_sources",
        "description": "Lista vitrines externas cadastradas na revenda com status de sincronização e tarefa no Agêntico.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "upsert_carroz_external_source",
        "description": "Atualiza os dados privados captados da garagem de origem de uma vitrine externa.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_id": {"type": "string", "description": "UUID da vitrine externa"},
                "name": {"type": "string", "description": "Nome da garagem parceira"},
                "whatsapp": {"type": "string"},
                "phone": {"type": "string"},
                "email": {"type": "string"},
                "city": {"type": "string"},
                "state": {"type": "string"},
                "address": {"type": "string"},
                "instagram_url": {"type": "string"},
                "platform_hint": {
                    "type": "string",
                    "description": "autoconf, autocerto, multipla ou generic",
                },
                "notes": {"type": "string"},
                "sync_status": {
                    "type": "string",
                    "description": "running, synced, blocked_waf ou error",
                },
                "sync_error": {"type": "string"},
            },
            "required": ["source_id"],
        },
    },
    {
        "name": "upsert_carroz_external_vehicle",
        "description": (
            "Cadastra ou atualiza um veículo captado de vitrine externa, baixando até 12 fotos "
            "para o Storage local com deduplicação por source_url e proteção SSRF."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_id": {"type": "string", "description": "UUID da vitrine externa"},
                "external_id": {"type": "string", "description": "Identificador estável do anúncio"},
                "brand": {"type": "string"},
                "model": {"type": "string"},
                "manufacture_year": {"type": "integer"},
                "model_year": {"type": "integer"},
                "asking_price_cents": {"type": "integer"},
                "vehicle_type": {"type": "string", "default": "carros"},
                "version": {"type": "string"},
                "color": {"type": "string"},
                "fuel": {"type": "string"},
                "transmission": {"type": "string"},
                "mileage_km": {"type": "integer", "default": 0},
                "plate": {"type": "string"},
                "description": {"type": "string"},
                "external_url": {"type": "string"},
                "photo_urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Lista de até 12 URLs diretas das fotos em alta resolução",
                },
            },
            "required": ["source_id", "external_id", "brand", "model"],
        },
    },
    {
        "name": "reconcile_carroz_external_source",
        "description": (
            "Concilia uma vitrine externa após a varredura: marca veículos ausentes como sold "
            "(quando complete_scan=True e sync_status='synced'), recalcula contagem e conclui a tarefa."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_id": {"type": "string", "description": "UUID da vitrine externa"},
                "seen_external_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "IDs externos encontrados nesta varredura",
                },
                "complete_scan": {"type": "boolean", "default": True},
                "sync_status": {
                    "type": "string",
                    "default": "synced",
                    "description": "synced, blocked_waf ou error",
                },
                "sync_error": {"type": "string"},
            },
            "required": ["source_id"],
        },
    },
    {
        "name": "backfill_carroz_external_photos",
        "description": (
            "Reimporta fotos faltantes dos veículos ativos de uma vitrine externa "
            "consultando sua external_url em paralelo."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_id": {"type": "string", "description": "UUID da vitrine externa"},
                "limit": {
                    "type": "integer",
                    "default": 100,
                    "description": "Máximo de veículos sem foto a processar (1 a 500)",
                },
            },
            "required": ["source_id"],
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
    actor_user_id: uuid.UUID | None = getattr(user, "id", None) if user is not None else None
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

    if tool_name == "list_carroz_external_sources":
        sources = await list_external_sources(session, workspace_id)
        return _text([s.model_dump(mode="json") for s in sources])

    if tool_name == "upsert_carroz_external_source":
        raw_sid = str(arguments.get("source_id") or "").strip()
        try:
            sid = uuid.UUID(raw_sid)
        except ValueError:
            return _error("UUID da vitrine externa inválido.")
        updated = await upsert_external_source_metadata(
            session,
            workspace_id,
            sid,
            name=arguments.get("name"),
            whatsapp=arguments.get("whatsapp"),
            phone=arguments.get("phone"),
            email=arguments.get("email"),
            city=arguments.get("city"),
            state=arguments.get("state"),
            address=arguments.get("address"),
            instagram_url=arguments.get("instagram_url"),
            platform_hint=arguments.get("platform_hint"),
            notes=arguments.get("notes"),
            sync_status=arguments.get("sync_status"),
            sync_error=arguments.get("sync_error"),
        )
        await session.commit()
        return _text(updated.model_dump(mode="json"))

    if tool_name == "upsert_carroz_external_vehicle":
        raw_sid = str(arguments.get("source_id") or "").strip()
        try:
            sid = uuid.UUID(raw_sid)
        except ValueError:
            return _error("UUID da vitrine externa inválido.")
        vehicle, created, photos_added, photos_failed, photo_errors = await upsert_external_vehicle(
            session,
            workspace_id,
            sid,
            arguments,
            actor_user_id=actor_user_id,
        )
        await session.commit()
        return _text(
            {
                "created": created,
                "photos_added": photos_added,
                "photos_failed": photos_failed,
                "photo_errors": photo_errors,
                "vehicle": map_vehicle_to_response(vehicle).model_dump(mode="json"),
            }
        )

    if tool_name == "reconcile_carroz_external_source":
        raw_sid = str(arguments.get("source_id") or "").strip()
        try:
            sid = uuid.UUID(raw_sid)
        except ValueError:
            return _error("UUID da vitrine externa inválido.")
        seen_ids_raw = arguments.get("seen_external_ids")
        seen_ids = (
            [str(item) for item in seen_ids_raw] if isinstance(seen_ids_raw, list) else []
        )
        result = await reconcile_external_source(
            session,
            workspace_id,
            sid,
            seen_external_ids=seen_ids,
            complete_scan=bool(arguments.get("complete_scan", True)),
            sync_status=str(arguments.get("sync_status") or "synced"),
            sync_error=arguments.get("sync_error"),
        )
        await session.commit()
        return _text(result)

    if tool_name == "backfill_carroz_external_photos":
        raw_sid = str(arguments.get("source_id") or "").strip()
        try:
            sid = uuid.UUID(raw_sid)
        except ValueError:
            return _error("UUID da vitrine externa inválido.")
        limit_val = int(arguments.get("limit") or 100)
        res = await backfill_external_source_photos(
            session,
            workspace_id,
            sid,
            actor_user_id=actor_user_id,
            limit=limit_val,
        )
        await session.commit()
        return _text(res.model_dump(mode="json"))

    return _error(f"Tool Carroz desconhecida: {tool_name}")
