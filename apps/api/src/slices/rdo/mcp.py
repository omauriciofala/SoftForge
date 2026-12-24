"""Ferramentas MCP (Model Context Protocol) somente-leitura da fatia RDO (Gestão de Obras)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.rdo.diario_service import get_diario
from src.slices.rdo.mesa_service import listar_elementos_mesa, listar_pendencias_mesa
from src.slices.rdo.models import RdoDiario, RdoEvidencia, RdoObra, RdoProjetoElemento

SLICE_MCP_META = {
    "slice_id": "rdo",
    "slice_label": "RDO (Gestão de Obras)",
    "category": "addon",
    "description": (
        "Consulta somente leitura de obras RDO, resumo operacional/MESA, pendências de elementos "
        "reprovados e apontamentos diários de lançamento e fusão."
    ),
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_rdo_obras",
        "description": "Lista obras cadastradas no módulo RDO do workspace com filtros opcionais.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ativa": {"type": "boolean", "description": "Filtrar obras ativas (true) ou inativas (false)"},
                "q": {"type": "string", "description": "Termo de busca pelo nome ou código do projeto"},
                "limit": {"type": "integer", "default": 30},
            },
        },
    },
    {
        "name": "get_rdo_obra_summary",
        "description": "Retorna resumo consolidado de uma obra RDO (diários, evidências, elementos MESA, fusões e pendências).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "obra_id": {"type": "string", "description": "UUID da obra RDO"},
                "obra_nome": {"type": "string", "description": "Busca alternativa por nome parcial da obra"},
            },
        },
    },
    {
        "name": "list_rdo_mesa_pendencias",
        "description": "Lista pendências e histórico de reprovações de elementos na MESA de uma obra RDO.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "obra_id": {"type": "string", "description": "UUID da obra RDO"},
                "status": {
                    "type": "string",
                    "description": "Filtro de status: ABERTAS, RESOLVIDAS ou TODAS",
                    "default": "ABERTAS",
                },
                "tipo_pendencia": {
                    "type": "string",
                    "description": "Filtro opcional: RECUSADO, CLIENTE, FINANCEIRO, MATERIAL, SEM_EVIDENCIA",
                },
                "limit": {"type": "integer", "default": 50},
            },
            "required": ["obra_id"],
        },
    },
    {
        "name": "get_rdo_diario_summary",
        "description": "Retorna resumo completo do apontamento diário de RDO (lançamento, fusão, evidências e saldo CGM) para uma data YYYY-MM-DD.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "obra_id": {"type": "string", "description": "UUID da obra RDO"},
                "data_iso": {"type": "string", "description": "Data do RDO no formato YYYY-MM-DD"},
            },
            "required": ["obra_id", "data_iso"],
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


def _parse_uuid(raw: Any) -> uuid.UUID | None:
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw).strip())
    except ValueError:
        return None


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    _ = user

    if tool_name == "list_rdo_obras":
        q = str(arguments.get("q") or "").strip()
        ativa_arg = arguments.get("ativa")
        limit = max(1, min(100, int(arguments.get("limit") or 30)))

        stmt = select(RdoObra).where(RdoObra.workspace_id == workspace_id)
        if ativa_arg is not None:
            stmt = stmt.where(RdoObra.ativa.is_(bool(ativa_arg)))
        if q:
            like_q = f"%{q}%"
            stmt = stmt.where(
                RdoObra.nome.ilike(like_q) | RdoObra.codigo_projeto.ilike(like_q)
            )
        obras = list(
            (await session.execute(stmt.order_by(RdoObra.ativa.desc(), RdoObra.nome.asc()).limit(limit)))
            .scalars()
            .all()
        )
        return _text(
            {
                "total": len(obras),
                "obras": [
                    {
                        "id": str(o.id),
                        "nome": o.nome,
                        "codigo_projeto": o.codigo_projeto,
                        "eps": o.eps,
                        "ativa": o.ativa,
                        "data_inicio": o.data_inicio,
                        "data_termino": o.data_termino,
                    }
                    for o in obras
                ],
            }
        )

    if tool_name == "get_rdo_obra_summary":
        obra_uid = _parse_uuid(arguments.get("obra_id"))
        obra_nome = str(arguments.get("obra_nome") or "").strip()

        obra: RdoObra | None = None
        if obra_uid is not None:
            obra = (
                await session.execute(
                    select(RdoObra).where(
                        RdoObra.workspace_id == workspace_id,
                        RdoObra.id == obra_uid,
                    )
                )
            ).scalar_one_or_none()
        elif obra_nome:
            obra = (
                await session.execute(
                    select(RdoObra)
                    .where(
                        RdoObra.workspace_id == workspace_id,
                        RdoObra.nome.ilike(f"%{obra_nome}%"),
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
        else:
            return _error("Informe obra_id ou obra_nome para consultar o resumo da obra.")

        if obra is None:
            return _error("Obra RDO não encontrada.")

        mesa = await listar_elementos_mesa(session, workspace_id, obra.id)
        total_diarios = int(
            (
                await session.execute(
                    select(func.count(RdoDiario.id)).where(RdoDiario.obra_id == obra.id)
                )
            ).scalar_one()
            or 0
        )
        total_evidencias = int(
            (
                await session.execute(
                    select(func.count(RdoEvidencia.id)).where(
                        RdoEvidencia.obra_id == obra.id,
                        RdoEvidencia.excluida.is_(False),
                        RdoEvidencia.incluir_relatorio.is_(True),
                    )
                )
            ).scalar_one()
            or 0
        )
        total_elementos = int(
            (
                await session.execute(
                    select(func.count(RdoProjetoElemento.id)).where(
                        RdoProjetoElemento.obra_id == obra.id
                    )
                )
            ).scalar_one()
            or 0
        )
        return _text(
            {
                "obra": {
                    "id": str(obra.id),
                    "nome": obra.nome,
                    "codigo_projeto": obra.codigo_projeto,
                    "eps": obra.eps,
                    "ativa": obra.ativa,
                },
                "total_diarios": total_diarios,
                "total_evidencias_ativas": total_evidencias,
                "total_elementos": total_elementos,
                "mesa_resumo": mesa["resumo"],
            }
        )

    if tool_name == "list_rdo_mesa_pendencias":
        obra_uid = _parse_uuid(arguments.get("obra_id"))
        if obra_uid is None:
            return _error("Parâmetro obra_id (UUID) é obrigatório.")
        status_flt = str(arguments.get("status") or "ABERTAS").strip()
        tipo_flt = arguments.get("tipo_pendencia")
        limit = max(1, min(200, int(arguments.get("limit") or 50)))

        try:
            dados = await listar_pendencias_mesa(
                session,
                workspace_id,
                obra_uid,
                status=status_flt,
                tipo_pendencia=str(tipo_flt) if tipo_flt else None,
            )
        except Exception as exc:
            return _error(str(exc))

        return _text(
            {
                "resumo": dados["resumo"],
                "itens": dados["itens"][:limit],
            }
        )

    if tool_name == "get_rdo_diario_summary":
        obra_uid = _parse_uuid(arguments.get("obra_id"))
        data_iso = str(arguments.get("data_iso") or "").strip()
        if obra_uid is None or not data_iso:
            return _error("Parâmetros obra_id e data_iso (YYYY-MM-DD) são obrigatórios.")
        try:
            detail = await get_diario(session, workspace_id, obra_uid, data_iso)
        except Exception as exc:
            return _error(str(exc))
        return _text(detail.model_dump(mode="json"))

    return _error(f"Tool RDO desconhecida: {tool_name}")
