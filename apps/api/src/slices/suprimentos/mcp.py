"""Ferramentas MCP (Model Context Protocol) da fatia Suprimentos (WMS & Inventário).

Expõe ferramentas de inventário (abertura, contagem e fechamento), catálogo de
materiais, saldos consolidados por depósito e árvore de depósitos físicos (P1/P2/P3).
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.suprimentos.schemas import (
    SuprimentosBootstrapResponse,
    SuprimentosDepotCreate,
    SuprimentosInventoryCreate,
    SuprimentosInventoryItemInput,
    SuprimentosInventoryUpdateCount,
    SuprimentosMaterialCreate,
    SuprimentosRequesterCodeItem,
)
from src.slices.suprimentos.service import suprimentos_service

SLICE_MCP_META = {
    "slice_id": "suprimentos",
    "slice_label": "Suprimentos (Estoque, Inventário & WMS)",
    "category": "addon",
    "description": (
        "Gestão de estoque e WMS: inventários de depósito (abertura, contagem e "
        "fechamento com ajuste), catálogo de materiais, saldos consolidados por "
        "depósito físico e árvore de depósitos P1/P2/P3."
    ),
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    # ------------------------------------------------------------------ Inventário
    {
        "name": "list_suprimentos_inventories",
        "description": (
            "Lista os inventários do workspace (protocolo INV-XXXX, depósito, data, "
            "status IN_PROGRESS/CLOSED, totais de materiais e divergências)."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Filtrar por status: IN_PROGRESS ou CLOSED",
                },
                "limit": {"type": "integer", "default": 50, "description": "Limite de registros"},
            },
        },
    },
    {
        "name": "get_suprimentos_inventory",
        "description": (
            "Obtém um inventário completo pelo protocolo (ex: INV-0001) ou UUID, "
            "incluindo o snapshot de itens com contagem, diferença e divergências."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "inventory_ref": {
                    "type": "string",
                    "description": "Protocolo (INV-0001) ou UUID do inventário",
                },
            },
            "required": ["inventory_ref"],
        },
    },
    {
        "name": "create_suprimentos_inventory",
        "description": (
            "Abre um novo inventário (contagem) para um Depósito Físico (P3). "
            "O depósito pode ser informado pelo código (ex: TEC32-P00306) ou UUID. "
            "O snapshot inicial é gerado com os saldos atuais do depósito."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "depot_code": {
                    "type": "string",
                    "description": "Código do depósito P3 (ex: TEC32-P00306)",
                },
                "depot_id": {"type": "string", "description": "UUID do depósito (alternativo ao código)"},
                "inventory_date": {
                    "type": "string",
                    "description": "Data do inventário (YYYY-MM-DD); padrão: hoje",
                },
                "responsible_person_id": {
                    "type": "string",
                    "description": "UUID da pessoa responsável pelo inventário",
                },
                "notes": {"type": "string", "description": "Observações do inventário"},
            },
        },
    },
    {
        "name": "update_suprimentos_inventory_count",
        "description": (
            "Registra a contagem física de um inventário aberto. Cada item informa o "
            "material (por UUID ou código SAP via requester_codes) e a quantidade contada. "
            "Se close_and_adjust=true, fecha o inventário e ajusta os saldos do depósito "
            "com as diferenças encontradas."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "inventory_ref": {
                    "type": "string",
                    "description": "Protocolo (INV-0001) ou UUID do inventário",
                },
                "items": {
                    "type": "array",
                    "description": "Lista de itens contados",
                    "items": {
                        "type": "object",
                        "properties": {
                            "material_id": {"type": "string", "description": "UUID do material"},
                            "material_code": {
                                "type": "string",
                                "description": "Código do material (próprio ou SAP via requester_codes)",
                            },
                            "counted_qty": {"type": "number", "description": "Quantidade contada"},
                            "notes": {"type": "string", "description": "Observação do item"},
                        },
                    },
                },
                "close_and_adjust": {
                    "type": "boolean",
                    "default": False,
                    "description": "Fechar o inventário e ajustar saldos com as diferenças",
                },
                "notes": {"type": "string", "description": "Observações da contagem"},
            },
            "required": ["inventory_ref", "items"],
        },
    },
    # ------------------------------------------------------------------ Materiais
    {
        "name": "list_suprimentos_materials",
        "description": (
            "Lista o catálogo de materiais (SKUs) do workspace com código próprio, "
            "códigos SAP do solicitante (requester_codes), unidade, saldo total e "
            "controle de serial."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Filtro por código ou nome"},
                "limit": {"type": "integer", "default": 100, "description": "Limite de registros"},
            },
        },
    },
    {
        "name": "get_suprimentos_material",
        "description": (
            "Obtém um material do catálogo pelo código próprio, código SAP "
            "(requester_codes, ex: ATFX201391) ou UUID, com saldos e seriais."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "material_ref": {
                    "type": "string",
                    "description": "Código próprio, código SAP (ATFX...) ou UUID do material",
                },
            },
            "required": ["material_ref"],
        },
    },
    {
        "name": "create_suprimentos_material",
        "description": (
            "Cadastra um novo material no catálogo com unidade, controle de serial e "
            "códigos do solicitante (ex: ALLOHA FIBRA / código SAP ATFX...)."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nome do material"},
                "code": {"type": "string", "description": "Código próprio opcional (gerado se ausente)"},
                "code_own": {"type": "string", "description": "Código interno do solicitante"},
                "unit_symbol": {
                    "type": "string",
                    "default": "UN",
                    "description": "Símbolo da unidade de medida (UN, M, CX, KG, KIT, RL, PCT, SV)",
                },
                "has_serial_number": {
                    "type": "boolean",
                    "default": False,
                    "description": "Material com controle de número de série",
                },
                "has_batch_number": {
                    "type": "boolean",
                    "default": False,
                    "description": "Material com controle de lote",
                },
                "unit_cost": {"type": "number", "default": 0, "description": "Custo unitário"},
                "min_stock": {"type": "number", "default": 0, "description": "Estoque mínimo"},
                "requester_codes": {
                    "type": "array",
                    "description": "Códigos do solicitante (ex: [{code: ATFX201391, requester_name: ALLOHA FIBRA}])",
                    "items": {
                        "type": "object",
                        "properties": {
                            "code": {"type": "string", "description": "Código SAP/externo"},
                            "requester_name": {"type": "string", "description": "Nome do solicitante"},
                            "requester_person_id": {"type": "string", "description": "UUID da pessoa solicitante"},
                        },
                    },
                },
                "notes": {"type": "string", "description": "Observações"},
            },
            "required": ["name"],
        },
    },
    # ------------------------------------------------------------------ Saldos
    {
        "name": "list_suprimentos_balances",
        "description": (
            "Lista os saldos consolidados de estoque por material e depósito físico, "
            "com entradas, saídas, saldo atual e quantidade aplicada em RAM."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "depot_code": {
                    "type": "string",
                    "description": "Filtrar por código do depósito (ex: TEC32-P00306)",
                },
                "search": {"type": "string", "description": "Filtro por código/nome do material"},
                "limit": {"type": "integer", "default": 100, "description": "Limite de registros"},
            },
        },
    },
    {
        "name": "get_suprimentos_depot_balance",
        "description": (
            "Obtém o saldo detalhado de um depósito físico pelo código (ex: TEC32-P00306) "
            "ou UUID, com a lista de materiais e quantidades em estoque."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "depot_code": {"type": "string", "description": "Código do depósito (ex: TEC32-P00306)"},
                "depot_id": {"type": "string", "description": "UUID do depósito (alternativo ao código)"},
            },
        },
    },
    # ------------------------------------------------------------------ Depósitos
    {
        "name": "list_suprimentos_depots",
        "description": (
            "Lista a árvore de depósitos (P1 Central, P2 Regional, P3 Físico) com código, "
            "nome, posição, depósito pai e saldo total."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Filtro por código ou nome"},
                "limit": {"type": "integer", "default": 100, "description": "Limite de registros"},
            },
        },
    },
    {
        "name": "get_suprimentos_depot",
        "description": (
            "Obtém um depósito pelo código (ex: TEC32-P00306) ou UUID, com endereço, "
            "responsável, depósito pai e saldo consolidado."
        ),
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "depot_code": {"type": "string", "description": "Código do depósito (ex: TEC32-P00306)"},
                "depot_id": {"type": "string", "description": "UUID do depósito (alternativo ao código)"},
            },
        },
    },
    {
        "name": "create_suprimentos_depot",
        "description": (
            "Cria um depósito na árvore (P1 Central, P2 Regional ou P3 Físico), com "
            "código, nome, posição, depósito pai e endereço opcional."
        ),
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Código do depósito (ex: TEC32-P00306)"},
                "name": {"type": "string", "description": "Nome do depósito"},
                "position_level": {
                    "type": "integer",
                    "default": 3,
                    "description": "1 Central | 2 Regional | 3 Físico",
                },
                "parent_id": {"type": "string", "description": "UUID do depósito pai"},
                "department_id": {"type": "string", "description": "UUID do departamento"},
                "responsible_person_id": {"type": "string", "description": "UUID do responsável"},
                "zip_code": {"type": "string", "description": "CEP"},
                "street": {"type": "string", "description": "Logradouro"},
                "number": {"type": "string", "description": "Número"},
                "complement": {"type": "string", "description": "Complemento"},
                "neighborhood": {"type": "string", "description": "Bairro"},
                "city": {"type": "string", "description": "Cidade"},
                "state": {"type": "string", "description": "UF"},
                "notes": {"type": "string", "description": "Observações"},
            },
            "required": ["name"],
        },
    },
]


# --------------------------------------------------------------------------- helpers
def _text(payload: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]}


def _error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _find_depot(boot: Any, depot_code: str | None, depot_id: str | None) -> Any | None:
    if depot_id:
        target = uuid.UUID(str(depot_id).strip())
        for d in boot.depots:
            if d.id == target:
                return d
    if depot_code:
        code = str(depot_code).strip().upper()
        for d in boot.depots:
            if d.code.upper() == code:
                return d
    return None


def _find_material(boot: Any, ref: str) -> Any | None:
    ref = str(ref).strip()
    if not ref:
        return None
    try:
        target = uuid.UUID(ref)
    except ValueError:
        target = None
    for m in boot.materials:
        if target and m.id == target:
            return m
        if m.code.upper() == ref.upper():
            return m
        for rc in m.requester_codes or []:
            if str(rc.get("code", "")).strip().upper() == ref.upper():
                return m
    return None


def _find_inventory(boot: Any, ref: str) -> Any | None:
    ref = str(ref).strip()
    if not ref:
        return None
    try:
        target = uuid.UUID(ref)
    except ValueError:
        target = None
    for inv in boot.inventories:
        if target and inv.id == target:
            return inv
        if inv.protocol.upper() == ref.upper():
            return inv
    return None


def _resolve_unit_id(boot: SuprimentosBootstrapResponse, unit_symbol: str | None) -> uuid.UUID | None:
    symbol = str(unit_symbol or "UN").strip().upper()
    for u in boot.units:
        if u.symbol.upper() == symbol:
            return u.id
    return None


# --------------------------------------------------------------------------- executor
async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP da fatia suprimentos."""
    boot = await suprimentos_service.get_bootstrap(session, workspace_id)

    # ------------------------------------------------------------- Inventário
    if tool_name == "list_suprimentos_inventories":
        status = str(arguments.get("status") or "").strip().upper()
        limit = int(arguments.get("limit") or 50)
        rows = [i.model_dump(mode="json") for i in boot.inventories]
        if status:
            rows = [r for r in rows if r.get("status", "").upper() == status]
        return _text(rows[:limit])

    if tool_name == "get_suprimentos_inventory":
        inv = _find_inventory(boot, str(arguments.get("inventory_ref") or ""))
        if not inv:
            return _error("Inventário não encontrado pelo protocolo/UUID informado.")
        return _text(inv.model_dump(mode="json"))

    if tool_name == "create_suprimentos_inventory":
        depot = _find_depot(boot, arguments.get("depot_code"), arguments.get("depot_id"))
        if not depot:
            return _error("Depósito não encontrado. Informe depot_code (ex: TEC32-P00306) ou depot_id.")
        inv_date = arguments.get("inventory_date")
        parsed_date = date.fromisoformat(str(inv_date)) if inv_date else None
        payload = SuprimentosInventoryCreate(
            depot_id=depot.id,
            responsible_person_id=(
                uuid.UUID(str(arguments["responsible_person_id"]))
                if arguments.get("responsible_person_id")
                else None
            ),
            inventory_date=parsed_date,
            is_unified=False,
            notes=arguments.get("notes"),
        )
        created = await suprimentos_service.create_inventory(session, workspace_id, payload)
        await session.commit()
        return _text(created.model_dump(mode="json"))

    if tool_name == "update_suprimentos_inventory_count":
        inv = _find_inventory(boot, str(arguments.get("inventory_ref") or ""))
        if not inv:
            return _error("Inventário não encontrado pelo protocolo/UUID informado.")
        raw_items = arguments.get("items") or []
        items: list[SuprimentosInventoryItemInput] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            mat = _find_material(boot, str(item.get("material_id") or item.get("material_code") or ""))
            if not mat:
                return _error(
                    f"Material não encontrado para item: {item.get('material_id') or item.get('material_code')}"
                )
            items.append(
                SuprimentosInventoryItemInput(
                    material_id=mat.id,
                    counted_qty=float(item.get("counted_qty") or 0.0),
                    notes=item.get("notes"),
                )
            )
        if not items:
            return _error("Nenhum item válido informado para a contagem.")
        count_payload = SuprimentosInventoryUpdateCount(
            items=items,
            close_and_adjust=bool(arguments.get("close_and_adjust", False)),
            notes=arguments.get("notes"),
        )
        updated = await suprimentos_service.update_inventory_count(
            session, workspace_id, inv.id, count_payload
        )
        await session.commit()
        return _text(updated.model_dump(mode="json"))

    # ------------------------------------------------------------- Materiais
    if tool_name == "list_suprimentos_materials":
        search = str(arguments.get("search") or "").strip().lower()
        limit = int(arguments.get("limit") or 100)
        rows = []
        for m in boot.materials:
            dto = m.model_dump(mode="json")
            if search and search not in dto.get("code", "").lower() and search not in dto.get("name", "").lower():
                continue
            rows.append(dto)
        return _text(rows[:limit])

    if tool_name == "get_suprimentos_material":
        mat = _find_material(boot, str(arguments.get("material_ref") or ""))
        if not mat:
            return _error("Material não encontrado pelo código próprio, código SAP ou UUID.")
        return _text(mat.model_dump(mode="json"))

    if tool_name == "create_suprimentos_material":
        unit_id = _resolve_unit_id(boot, arguments.get("unit_symbol"))
        if not unit_id:
            return _error(
                "Unidade de medida não encontrada. Use um símbolo válido: UN, M, CX, KG, KIT, RL, PCT, SV."
            )
        raw_rc = arguments.get("requester_codes") or []
        requester_codes: list[SuprimentosRequesterCodeItem] = []
        for rc in raw_rc:
            if isinstance(rc, dict) and rc.get("code"):
                requester_codes.append(
                    SuprimentosRequesterCodeItem(
                        requester_person_id=(
                            uuid.UUID(str(rc["requester_person_id"]))
                            if rc.get("requester_person_id")
                            else None
                        ),
                        requester_name=str(rc.get("requester_name") or ""),
                        code=str(rc["code"]),
                    )
                )
        mat_payload = SuprimentosMaterialCreate(
            code=arguments.get("code"),
            code_own=arguments.get("code_own"),
            name=str(arguments["name"]).strip(),
            unit_id=unit_id,
            has_serial_number=bool(arguments.get("has_serial_number", False)),
            has_batch_number=bool(arguments.get("has_batch_number", False)),
            app_control_enabled=True,
            is_blocked=False,
            min_stock=float(arguments.get("min_stock") or 0.0),
            unit_cost=float(arguments.get("unit_cost") or 0.0),
            requester_codes=requester_codes,
            notes=arguments.get("notes"),
        )
        created_mat = await suprimentos_service.create_material(session, workspace_id, mat_payload)
        await session.commit()
        return _text(created_mat.model_dump(mode="json"))

    # ------------------------------------------------------------- Saldos
    if tool_name == "list_suprimentos_balances":
        depot_code = str(arguments.get("depot_code") or "").strip().upper()
        search = str(arguments.get("search") or "").strip().lower()
        limit = int(arguments.get("limit") or 100)
        rows = []
        for b in boot.balances:
            dto = b.model_dump(mode="json")
            if depot_code:
                breakdown = dto.get("depot_breakdown") or []
                if not any(str(x.get("depot_code", "")).upper() == depot_code for x in breakdown):
                    continue
            if search and search not in dto.get("code", "").lower() and search not in dto.get("name", "").lower():
                continue
            rows.append(dto)
        return _text(rows[:limit])

    if tool_name == "get_suprimentos_depot_balance":
        depot = _find_depot(boot, arguments.get("depot_code"), arguments.get("depot_id"))
        if not depot:
            return _error("Depósito não encontrado. Informe depot_code (ex: TEC32-P00306) ou depot_id.")
        rows = []
        for b in boot.balances:
            dto = b.model_dump(mode="json")
            matched = [
                x
                for x in (dto.get("depot_breakdown") or [])
                if x.get("depot_id") == str(depot.id)
            ]
            if matched:
                dto["depot_breakdown"] = matched
                rows.append(dto)
        return _text({"depot": depot.model_dump(mode="json"), "items": rows})

    # ------------------------------------------------------------- Depósitos
    if tool_name == "list_suprimentos_depots":
        search = str(arguments.get("search") or "").strip().lower()
        limit = int(arguments.get("limit") or 100)
        rows = []
        for d in boot.depots:
            dto = d.model_dump(mode="json")
            if search and search not in dto.get("code", "").lower() and search not in dto.get("name", "").lower():
                continue
            rows.append(dto)
        return _text(rows[:limit])

    if tool_name == "get_suprimentos_depot":
        depot = _find_depot(boot, arguments.get("depot_code"), arguments.get("depot_id"))
        if not depot:
            return _error("Depósito não encontrado. Informe depot_code (ex: TEC32-P00306) ou depot_id.")
        return _text(depot.model_dump(mode="json"))

    if tool_name == "create_suprimentos_depot":
        depot_payload = SuprimentosDepotCreate(
            code=arguments.get("code"),
            name=str(arguments["name"]).strip(),
            position_level=int(arguments.get("position_level") or 3),
            parent_id=uuid.UUID(str(arguments["parent_id"])) if arguments.get("parent_id") else None,
            department_id=(
                uuid.UUID(str(arguments["department_id"])) if arguments.get("department_id") else None
            ),
            responsible_person_id=(
                uuid.UUID(str(arguments["responsible_person_id"]))
                if arguments.get("responsible_person_id")
                else None
            ),
            zip_code=arguments.get("zip_code"),
            street=arguments.get("street"),
            number=arguments.get("number"),
            complement=arguments.get("complement"),
            neighborhood=arguments.get("neighborhood"),
            city=arguments.get("city"),
            state=arguments.get("state"),
            notes=arguments.get("notes"),
        )
        created_depot = await suprimentos_service.create_depot(
            session, workspace_id, depot_payload
        )
        await session.commit()
        return _text(created_depot.model_dump(mode="json"))

    return _error(f"Tool desconhecida: {tool_name}")
