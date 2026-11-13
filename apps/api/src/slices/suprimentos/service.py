from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, date, datetime
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.suprimentos.models import (
    SuprimentosBalance,
    SuprimentosDepartment,
    SuprimentosDepot,
    SuprimentosInventory,
    SuprimentosJustificationType,
    SuprimentosMaterial,
    SuprimentosOperation,
    SuprimentosOperationItem,
    SuprimentosOperationType,
    SuprimentosRfoCheck,
    SuprimentosSerial,
    SuprimentosServiceItem,
    SuprimentosUnit,
)
from src.slices.suprimentos.schemas import (
    SuprimentosBalanceRowRead,
    SuprimentosBootstrapResponse,
    SuprimentosDepartmentCreate,
    SuprimentosDepartmentRead,
    SuprimentosDepartmentUpdate,
    SuprimentosDepotBalanceItem,
    SuprimentosDepotCreate,
    SuprimentosDepotRead,
    SuprimentosDepotUpdate,
    SuprimentosInventoryCreate,
    SuprimentosInventoryRead,
    SuprimentosInventoryUpdateCount,
    SuprimentosInventoryUpdateJustifications,
    SuprimentosInventoryUpdateRequesterBalance,
    SuprimentosJustificationTypeCreate,
    SuprimentosJustificationTypeRead,
    SuprimentosJustificationTypeUpdate,
    SuprimentosMaterialCreate,
    SuprimentosMaterialRead,
    SuprimentosMaterialUpdate,
    SuprimentosOperationCreate,
    SuprimentosOperationItemRead,
    SuprimentosOperationRead,
    SuprimentosOperationTypeCreate,
    SuprimentosOperationTypeRead,
    SuprimentosOperationTypeUpdate,
    SuprimentosOverviewKPIs,
    SuprimentosPersonOption,
    SuprimentosRfoCheckCreate,
    SuprimentosRfoCheckRead,
    SuprimentosRfoCheckUpdate,
    SuprimentosSerialCreate,
    SuprimentosSerialRead,
    SuprimentosSerialUpdate,
    SuprimentosServiceCreate,
    SuprimentosServiceRead,
    SuprimentosServiceUpdate,
    SuprimentosUnitCreate,
    SuprimentosUnitRead,
    SuprimentosUnitUpdate,
)

DEFAULT_JUSTIFICATION_TYPES: list[tuple[int, str, str, bool]] = [
    (
        1,
        "APLICADO EM CAMPO",
        "Material instalado ou consumido em atendimento de campo",
        True,
    ),
    (
        2,
        "MATERIAL EM CARGA",
        "Material em posse/carga operacional de técnico ou equipe",
        False,
    ),
    (
        3,
        "TRANSFERÊNCIA ENTRE DEPÓSITOS (TF)",
        "Material movimentado por transferência entre depósitos",
        False,
    ),
    (
        4,
        "DEVOLUÇÃO / REVERSA",
        "Material devolvido ou em fluxo de logística reversa",
        False,
    ),
    (
        5,
        "FURTO / ROUBO / EXTRAVIO (B.O.)",
        "Sinistro ou extravio documentado com Boletim de Ocorrência",
        False,
    ),
    (
        6,
        "MATERIAL COM DEFEITO / RMA",
        "Material avariado ou encaminhado para garantia/RMA",
        False,
    ),
    (
        7,
        "ERRO DE LANÇAMENTO / SISTEMA",
        "Divergência decorrente de apontamento sistêmico ou lançamento",
        False,
    ),
]

DEFAULT_UNITS: list[tuple[int, str, str, bool]] = [
    (1, "UN", "Unidade", False),
    (2, "M", "Metro", True),
    (3, "CX", "Caixa", False),
    (4, "RL", "Rolo / Bobina", True),
    (5, "KG", "Quilograma", True),
    (6, "KIT", "Kit / Conjunto", False),
    (7, "PCT", "Pacote", False),
    (8, "SV", "Serviço", True),
]

DEFAULT_DEPARTMENTS: list[tuple[int, str, str]] = [
    (1, "Almoxarifado & Logística", "Recebimento, armazenagem central e expedição de materiais"),
    (2, "Rede Externa & Fibra (FTTH)", "Cabos ópticos, CTOs, CEOs, drop, conectores e ONU/ONT"),
    (3, "Infraestrutura & POP", "Racks, switches, OLTs, retificadoras, baterias e climatização"),
    (4, "Frota & Ferramental", "EPIs, escadas, máquinas de fusão, OTDR e ferramentas de campo"),
    (5, "Manutenção & RMA", "Equipamentos em triagem, conserto, garantia e descarte"),
]

DEFAULT_OPERATION_TYPES: list[tuple[int, str, str, bool, bool, str]] = [
    (
        1,
        "Entrada por Nota Fiscal (Compra)",
        "ENTRY",
        True,
        True,
        "Recebimento físico de fornecedor mediante NF-e ou romaneio",
    ),
    (
        2,
        "Entrada por Devolução de Campo",
        "ENTRY",
        True,
        False,
        "Retorno de materiais não aplicados ou recolhidos pela equipe técnica",
    ),
    (
        3,
        "Saída para Equipe / Técnico",
        "EXIT",
        True,
        False,
        "Requisição e carga de materiais para viatura ou técnico de campo",
    ),
    (
        4,
        "Saída para Aplicação em Obra / OS",
        "EXIT",
        True,
        False,
        "Baixa definitiva de insumos consumidos em Ordem de Serviço ou projeto",
    ),
    (
        5,
        "Transferência entre Depósitos",
        "TRANSFER",
        True,
        False,
        "Movimentação interna entre depósito de origem e depósito de destino",
    ),
    (
        6,
        "Ajuste de Balanço / Inventário",
        "ADJUSTMENT",
        False,
        False,
        "Acerto de saldo físico decorrente de conferência ou fechamento de inventário",
    ),
]


class SuprimentosService:
    async def ensure_seed(self, db: AsyncSession, workspace_id: uuid.UUID) -> None:
        """Popula de forma idempotente apenas os Cadastros Auxiliares básicos (Unidades, Departamentos e Tipos de Movimentação)."""
        changed = False

        unit_count = (
            await db.execute(
                select(func.count(SuprimentosUnit.id)).where(
                    SuprimentosUnit.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        if unit_count == 0:
            for code, symbol, name, allows_fraction in DEFAULT_UNITS:
                db.add(
                    SuprimentosUnit(
                        workspace_id=workspace_id,
                        code=code,
                        symbol=symbol,
                        name=name,
                        allows_fraction=allows_fraction,
                        is_active=True,
                    )
                )
            changed = True

        dept_count = (
            await db.execute(
                select(func.count(SuprimentosDepartment.id)).where(
                    SuprimentosDepartment.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        if dept_count == 0:
            for code, name, desc in DEFAULT_DEPARTMENTS:
                db.add(
                    SuprimentosDepartment(
                        workspace_id=workspace_id,
                        code=code,
                        name=name,
                        description=desc,
                        is_active=True,
                    )
                )
            changed = True

        op_type_count = (
            await db.execute(
                select(func.count(SuprimentosOperationType.id)).where(
                    SuprimentosOperationType.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        if op_type_count == 0:
            for code, name, nature, req_serial, req_doc, desc in DEFAULT_OPERATION_TYPES:
                db.add(
                    SuprimentosOperationType(
                        workspace_id=workspace_id,
                        code=code,
                        name=name,
                        nature=nature,
                        requires_serial_validation=req_serial,
                        requires_document=req_doc,
                        is_system=True,
                        is_active=True,
                        description=desc,
                    )
                )
            changed = True

        just_type_count = (
            await db.execute(
                select(func.count(SuprimentosJustificationType.id)).where(
                    SuprimentosJustificationType.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        if just_type_count == 0:
            for code, name, desc, is_default in DEFAULT_JUSTIFICATION_TYPES:
                db.add(
                    SuprimentosJustificationType(
                        workspace_id=workspace_id,
                        code=code,
                        name=name,
                        description=desc,
                        is_default=is_default,
                        is_active=True,
                    )
                )
            changed = True

        if changed:
            await db.commit()

        # Garante que P1 (Solicitante) e P2 (Regional) nunca tenham código (apenas nome)
        non_physical_with_code = list(
            (
                await db.execute(
                    select(SuprimentosDepot).where(
                        SuprimentosDepot.workspace_id == workspace_id,
                        SuprimentosDepot.position_level.in_([1, 2]),
                        SuprimentosDepot.code != "",
                    )
                )
            ).scalars()
        )
        if non_physical_with_code:
            for d_item in non_physical_with_code:
                d_item.code = ""
            await db.commit()

        # Propaga automaticamente requester_person_id na árvore P1 -> P2 -> P3 quando ausente nos filhos
        all_ws_depots = list(
            (
                await db.execute(
                    select(SuprimentosDepot).where(
                        SuprimentosDepot.workspace_id == workspace_id
                    )
                )
            ).scalars()
        )
        if all_ws_depots:
            ws_depot_map = {d.id: d for d in all_ws_depots}
            inherited_changed = False
            for d_item in all_ws_depots:
                if d_item.requester_person_id is None and d_item.parent_id:
                    curr = ws_depot_map.get(d_item.parent_id)
                    visited: set[uuid.UUID] = {d_item.id}
                    while curr is not None and curr.id not in visited:
                        visited.add(curr.id)
                        if curr.requester_person_id is not None:
                            d_item.requester_person_id = curr.requester_person_id
                            inherited_changed = True
                            break
                        curr = ws_depot_map.get(curr.parent_id) if curr.parent_id else None
            if inherited_changed:
                await db.commit()

    # =====================================================================
    # Helpers internos de saldo por depósito
    # =====================================================================
    async def _adjust_depot_balance(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        material_id: uuid.UUID,
        depot_id: uuid.UUID,
        entries_delta: float = 0.0,
        exits_delta: float = 0.0,
        applied_ram_delta: float = 0.0,
    ) -> SuprimentosBalance:
        stmt = select(SuprimentosBalance).where(
            SuprimentosBalance.workspace_id == workspace_id,
            SuprimentosBalance.material_id == material_id,
            SuprimentosBalance.depot_id == depot_id,
        )
        bal = (await db.execute(stmt)).scalar_one_or_none()
        if bal is None:
            bal = SuprimentosBalance(
                workspace_id=workspace_id,
                material_id=material_id,
                depot_id=depot_id,
                entries_qty=0.0,
                exits_qty=0.0,
                balance_qty=0.0,
                applied_ram_qty=0.0,
            )
            db.add(bal)
            await db.flush()

        bal.entries_qty = round(float(bal.entries_qty or 0.0) + entries_delta, 4)
        bal.exits_qty = round(float(bal.exits_qty or 0.0) + exits_delta, 4)
        bal.balance_qty = round(bal.entries_qty - bal.exits_qty, 4)
        bal.applied_ram_qty = max(0.0, round(float(bal.applied_ram_qty or 0.0) + applied_ram_delta, 4))
        bal.updated_at = datetime.now(UTC)
        return bal

    def _resolve_depot_requester_info(
        self,
        depot_id: uuid.UUID,
        depot_map: dict[uuid.UUID, SuprimentosDepot],
        person_map: dict[uuid.UUID, PessoasPerson],
    ) -> tuple[uuid.UUID | None, str | None]:
        visited: set[uuid.UUID] = set()
        curr = depot_map.get(depot_id)
        p1_fallback_name: str | None = None
        while curr is not None and curr.id not in visited:
            visited.add(curr.id)
            if curr.position_level == 1 and curr.name:
                p1_fallback_name = curr.name
            if curr.requester_person_id and curr.requester_person_id in person_map:
                p_obj = person_map[curr.requester_person_id]
                return curr.requester_person_id, (p_obj.profile_name or p_obj.name)
            curr = depot_map.get(curr.parent_id) if curr.parent_id else None
        return None, p1_fallback_name

    def _resolve_material_requester_code(
        self,
        material: SuprimentosMaterial | None,
        depot_id: uuid.UUID,
        depot_map: dict[uuid.UUID, SuprimentosDepot],
        person_map: dict[uuid.UUID, PessoasPerson],
        strict_for_depot_requester: bool = False,
    ) -> str:
        if material is None or not material.requester_codes:
            return ""
        req_person_ids: set[str] = set()
        req_names: set[str] = set()
        visited: set[uuid.UUID] = set()
        curr = depot_map.get(depot_id)
        while curr is not None and curr.id not in visited:
            visited.add(curr.id)
            if curr.requester_person_id:
                req_person_ids.add(str(curr.requester_person_id))
                p_obj = person_map.get(curr.requester_person_id)
                if p_obj:
                    if p_obj.name:
                        req_names.add(p_obj.name.strip().lower())
                    if p_obj.profile_name:
                        req_names.add(p_obj.profile_name.strip().lower())
            if curr.position_level == 1 and curr.name:
                req_names.add(curr.name.strip().lower())
            curr = depot_map.get(curr.parent_id) if curr.parent_id else None

        first_non_empty = ""
        for rc in list(material.requester_codes or []):
            if not isinstance(rc, dict):
                continue
            c_val = str(rc.get("code") or "").strip()
            if not c_val:
                continue
            if not first_non_empty:
                first_non_empty = c_val
            rc_pid = str(rc.get("requester_person_id") or "").strip()
            rc_name = str(rc.get("requester_name") or "").strip().lower()
            if (rc_pid and rc_pid in req_person_ids) or (rc_name and rc_name in req_names):
                return c_val
        if strict_for_depot_requester and (req_person_ids or req_names):
            return ""
        return first_non_empty

    @staticmethod
    def _compute_shortage_initial_qty(requester_qty: float, counted: float) -> float:
        """Retorna a quantidade negativa inicial a justificar (ex.: -2) ou 0.0 quando não há falta."""
        if requester_qty < -1e-6:
            return round(requester_qty, 4)
        if requester_qty > 1e-6 and (counted - requester_qty) < -1e-6:
            return round(counted - requester_qty, 4)
        return 0.0

    @staticmethod
    def _normalize_justifications(
        raw_list: Any, *, has_serial_number: bool = False
    ) -> list[dict[str, Any]]:
        if not isinstance(raw_list, list):
            return []
        normalized: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_list):
            if not isinstance(item, dict):
                continue
            j_id = str(item.get("id") or f"just-{idx + 1}").strip()
            serial_val = str(item.get("serial_number") or "").strip()
            if has_serial_number:
                if not serial_val:
                    continue
                qty = 1.0
            else:
                qty = round(max(0.0, float(item.get("quantity", 1.0) or 0.0)), 4)
            normalized.append(
                {
                    "id": j_id,
                    "serial_number": serial_val,
                    "quantity": qty,
                    "protocol": str(item.get("protocol") or "").strip(),
                    "work_order_ref": str(item.get("work_order_ref") or "").strip(),
                    "occurrence_type": str(item.get("occurrence_type") or "").strip(),
                    "notes": str(item.get("notes") or "").strip(),
                }
            )
        return normalized

    def _enrich_inventory_snapshot(
        self,
        inv: SuprimentosInventory,
        mat_map: dict[uuid.UUID, SuprimentosMaterial],
        depot_map: dict[uuid.UUID, SuprimentosDepot],
        person_map: dict[uuid.UUID, PessoasPerson],
    ) -> list[dict[str, Any]]:
        req_id, _ = self._resolve_depot_requester_info(inv.depot_id, depot_map, person_map)
        has_requester_bound_materials = False
        if req_id is not None:
            for m_item in mat_map.values():
                if self._resolve_material_requester_code(
                    m_item,
                    inv.depot_id,
                    depot_map,
                    person_map,
                    strict_for_depot_requester=True,
                ):
                    has_requester_bound_materials = True
                    break

        enriched: list[dict[str, Any]] = []
        for row in list(inv.items_snapshot or []):
            mat_id_str = str(row.get("material_id", ""))
            mat_obj: SuprimentosMaterial | None = None
            try:
                mat_obj = mat_map.get(uuid.UUID(mat_id_str))
            except ValueError:
                mat_obj = None
            live_req_code = ""
            if mat_obj is not None:
                live_req_code = self._resolve_material_requester_code(
                    mat_obj,
                    inv.depot_id,
                    depot_map,
                    person_map,
                    strict_for_depot_requester=has_requester_bound_materials,
                )
            req_code = live_req_code or str(row.get("requester_code") or "").strip()
            if has_requester_bound_materials and not req_code:
                continue
            has_serial = (
                bool(mat_obj.has_serial_number)
                if mat_obj is not None
                else bool(row.get("has_serial_number", False))
            )
            expected = float(row.get("expected_qty", 0.0))
            requester_qty = float(row.get("requester_qty", 0.0))
            counted = float(row.get("counted_qty", 0.0))
            diff_sys = round(counted - expected, 4)
            diff_req = round(counted - requester_qty, 4)
            justifications = self._normalize_justifications(
                row.get("justifications"), has_serial_number=has_serial
            )
            shortage_qty = self._compute_shortage_initial_qty(requester_qty, counted)
            justified_qty = round(sum(float(j["quantity"]) for j in justifications), 4)
            remaining_to_justify_qty = (
                round(shortage_qty + justified_qty, 4) if shortage_qty < -1e-6 else 0.0
            )
            enriched.append(
                {
                    **row,
                    "requester_code": req_code,
                    "has_serial_number": has_serial,
                    "expected_qty": expected,
                    "requester_qty": requester_qty,
                    "counted_qty": counted,
                    "difference_qty": diff_sys,
                    "requester_difference_qty": diff_req,
                    "justifications": justifications,
                    "justified_qty": justified_qty,
                    "remaining_to_justify_qty": remaining_to_justify_qty,
                }
            )
        enriched.sort(
            key=lambda item: (
                0 if str(item.get("requester_code") or "").strip() else 1,
                str(item.get("requester_code") or "").strip().upper(),
                str(item.get("code") or "").strip().upper(),
            )
        )
        return enriched

    # =====================================================================
    # Bootstrap Consolidado
    # =====================================================================
    async def get_bootstrap(
        self, db: AsyncSession, workspace_id: uuid.UUID
    ) -> SuprimentosBootstrapResponse:
        await self.ensure_seed(db, workspace_id)

        units = list(
            (
                await db.execute(
                    select(SuprimentosUnit)
                    .where(SuprimentosUnit.workspace_id == workspace_id)
                    .order_by(SuprimentosUnit.code.asc(), SuprimentosUnit.symbol.asc())
                )
            ).scalars()
        )
        departments = list(
            (
                await db.execute(
                    select(SuprimentosDepartment)
                    .where(SuprimentosDepartment.workspace_id == workspace_id)
                    .order_by(SuprimentosDepartment.code.asc(), SuprimentosDepartment.name.asc())
                )
            ).scalars()
        )
        op_types = list(
            (
                await db.execute(
                    select(SuprimentosOperationType)
                    .where(SuprimentosOperationType.workspace_id == workspace_id)
                    .order_by(SuprimentosOperationType.code.asc(), SuprimentosOperationType.name.asc())
                )
            ).scalars()
        )
        just_types = list(
            (
                await db.execute(
                    select(SuprimentosJustificationType)
                    .where(SuprimentosJustificationType.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosJustificationType.code.asc(),
                        SuprimentosJustificationType.name.asc(),
                    )
                )
            ).scalars()
        )
        depots = list(
            (
                await db.execute(
                    select(SuprimentosDepot)
                    .where(SuprimentosDepot.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosDepot.position_level.asc(),
                        SuprimentosDepot.code.asc(),
                        SuprimentosDepot.name.asc(),
                    )
                )
            ).scalars()
        )
        materials = list(
            (
                await db.execute(
                    select(SuprimentosMaterial)
                    .where(SuprimentosMaterial.workspace_id == workspace_id)
                    .order_by(SuprimentosMaterial.code.asc(), SuprimentosMaterial.name.asc())
                )
            ).scalars()
        )
        services = list(
            (
                await db.execute(
                    select(SuprimentosServiceItem)
                    .where(SuprimentosServiceItem.workspace_id == workspace_id)
                    .order_by(SuprimentosServiceItem.code.asc(), SuprimentosServiceItem.name.asc())
                )
            ).scalars()
        )
        balances = list(
            (
                await db.execute(
                    select(SuprimentosBalance).where(
                        SuprimentosBalance.workspace_id == workspace_id
                    )
                )
            ).scalars()
        )
        operations = list(
            (
                await db.execute(
                    select(SuprimentosOperation)
                    .where(SuprimentosOperation.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosOperation.operation_date.desc(),
                        SuprimentosOperation.created_at.desc(),
                    )
                )
            ).scalars()
        )
        op_items = list(
            (
                await db.execute(
                    select(SuprimentosOperationItem).where(
                        SuprimentosOperationItem.workspace_id == workspace_id
                    )
                )
            ).scalars()
        )
        serials = list(
            (
                await db.execute(
                    select(SuprimentosSerial)
                    .where(SuprimentosSerial.workspace_id == workspace_id)
                    .order_by(SuprimentosSerial.updated_at.desc())
                )
            ).scalars()
        )
        inventories = list(
            (
                await db.execute(
                    select(SuprimentosInventory)
                    .where(SuprimentosInventory.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosInventory.inventory_date.desc(),
                        SuprimentosInventory.created_at.desc(),
                    )
                )
            ).scalars()
        )
        rfo_checks = list(
            (
                await db.execute(
                    select(SuprimentosRfoCheck)
                    .where(SuprimentosRfoCheck.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosRfoCheck.check_date.desc(),
                        SuprimentosRfoCheck.created_at.desc(),
                    )
                )
            ).scalars()
        )
        persons = list(
            (
                await db.execute(
                    select(PessoasPerson)
                    .where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                    .order_by(PessoasPerson.name.asc())
                )
            ).scalars()
        )

        # Mapas de lookup rápido
        unit_map = {u.id: u for u in units}
        dept_map = {d.id: d for d in departments}
        depot_map = {d.id: d for d in depots}
        person_map = {p.id: p for p in persons}
        mat_map = {m.id: m for m in materials}
        op_type_map = {ot.id: ot for ot in op_types}
        op_map = {op.id: op for op in operations}

        # Contadores
        mat_by_unit: dict[uuid.UUID, int] = {}
        srv_by_unit: dict[uuid.UUID, int] = {}
        mat_by_dept: dict[uuid.UUID, int] = {}
        depot_by_dept: dict[uuid.UUID, int] = {}
        op_by_type: dict[uuid.UUID, int] = {}
        depot_children_count: dict[uuid.UUID, int] = {}
        depot_balance_sum: dict[uuid.UUID, float] = {}
        serials_by_depot: dict[uuid.UUID, int] = {}
        serials_by_mat: dict[uuid.UUID, int] = {}

        for m in materials:
            if m.unit_id:
                mat_by_unit[m.unit_id] = mat_by_unit.get(m.unit_id, 0) + 1
            if m.department_id:
                mat_by_dept[m.department_id] = mat_by_dept.get(m.department_id, 0) + 1

        for s in services:
            if s.unit_id:
                srv_by_unit[s.unit_id] = srv_by_unit.get(s.unit_id, 0) + 1

        for d in depots:
            if d.department_id:
                depot_by_dept[d.department_id] = depot_by_dept.get(d.department_id, 0) + 1
            if d.parent_id:
                depot_children_count[d.parent_id] = depot_children_count.get(d.parent_id, 0) + 1

        for op in operations:
            if op.operation_type_id:
                op_by_type[op.operation_type_id] = op_by_type.get(op.operation_type_id, 0) + 1

        for sr in serials:
            if sr.depot_id:
                serials_by_depot[sr.depot_id] = serials_by_depot.get(sr.depot_id, 0) + 1
            serials_by_mat[sr.material_id] = serials_by_mat.get(sr.material_id, 0) + 1

        balances_by_mat: dict[uuid.UUID, list[SuprimentosBalance]] = {}
        for b in balances:
            balances_by_mat.setdefault(b.material_id, []).append(b)
            depot_balance_sum[b.depot_id] = round(
                depot_balance_sum.get(b.depot_id, 0.0) + float(b.balance_qty or 0.0), 4
            )

        # Serialização de Unidades, Departamentos, OperationTypes e Depósitos
        units_read = [
            SuprimentosUnitRead(
                id=u.id,
                workspace_id=u.workspace_id,
                code=u.code,
                symbol=u.symbol,
                name=u.name,
                allows_fraction=u.allows_fraction,
                is_active=u.is_active,
                materials_count=mat_by_unit.get(u.id, 0),
                services_count=srv_by_unit.get(u.id, 0),
                created_at=u.created_at,
                updated_at=u.updated_at,
            )
            for u in units
        ]

        depts_read = [
            SuprimentosDepartmentRead(
                id=d.id,
                workspace_id=d.workspace_id,
                code=d.code,
                name=d.name,
                description=d.description,
                is_active=d.is_active,
                materials_count=mat_by_dept.get(d.id, 0),
                depots_count=depot_by_dept.get(d.id, 0),
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in departments
        ]

        just_usages_by_name: dict[str, int] = {}
        for inv_obj in inventories:
            for snap_row in list(inv_obj.items_snapshot or []):
                if not isinstance(snap_row, dict):
                    continue
                for j_line in list(snap_row.get("justifications") or []):
                    if not isinstance(j_line, dict):
                        continue
                    occ_key = str(j_line.get("occurrence_type") or "").strip().upper()
                    if occ_key:
                        just_usages_by_name[occ_key] = just_usages_by_name.get(occ_key, 0) + 1

        just_types_read = [
            SuprimentosJustificationTypeRead(
                id=jt.id,
                workspace_id=jt.workspace_id,
                code=jt.code,
                name=jt.name,
                description=jt.description,
                is_default=jt.is_default,
                is_active=jt.is_active,
                usages_count=just_usages_by_name.get(jt.name.strip().upper(), 0),
                created_at=jt.created_at,
                updated_at=jt.updated_at,
            )
            for jt in just_types
        ]

        op_types_read = [
            SuprimentosOperationTypeRead(
                id=ot.id,
                workspace_id=ot.workspace_id,
                code=ot.code,
                name=ot.name,
                nature=ot.nature,
                requires_serial_validation=ot.requires_serial_validation,
                requires_document=ot.requires_document,
                is_system=ot.is_system,
                is_active=ot.is_active,
                description=ot.description,
                operations_count=op_by_type.get(ot.id, 0),
                created_at=ot.created_at,
                updated_at=ot.updated_at,
            )
            for ot in op_types
        ]

        depots_read = [
            SuprimentosDepotRead(
                id=d.id,
                workspace_id=d.workspace_id,
                code=d.code,
                name=d.name,
                position_level=d.position_level,
                parent_id=d.parent_id,
                parent_name=depot_map[d.parent_id].name if d.parent_id in depot_map else None,
                department_id=d.department_id,
                department_name=dept_map[d.department_id].name
                if d.department_id in dept_map
                else None,
                responsible_person_id=d.responsible_person_id,
                responsible_person_name=person_map[d.responsible_person_id].name
                if d.responsible_person_id in person_map
                else None,
                requester_person_id=self._resolve_depot_requester_info(
                    d.id, depot_map, person_map
                )[0],
                requester_person_name=self._resolve_depot_requester_info(
                    d.id, depot_map, person_map
                )[1],
                owner_type=d.owner_type,
                zip_code=d.zip_code,
                street=d.street,
                number=d.number,
                complement=d.complement,
                neighborhood=d.neighborhood,
                city=d.city,
                state=d.state,
                segments=list(d.segments or []),
                is_active=d.is_active,
                notes=d.notes,
                children_count=depot_children_count.get(d.id, 0),
                total_balance_qty=depot_balance_sum.get(d.id, 0.0),
                serials_count=serials_by_depot.get(d.id, 0),
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in depots
        ]

        # Materiais + Linhas de Saldos
        materials_read: list[SuprimentosMaterialRead] = []
        balances_rows: list[SuprimentosBalanceRowRead] = []
        total_entries_all = 0.0
        total_exits_all = 0.0
        total_balance_all = 0.0
        negative_balance_count = 0

        for m in materials:
            unit_obj = unit_map.get(m.unit_id) if m.unit_id else None
            dept_obj = dept_map.get(m.department_id) if m.department_id else None
            mat_bals = balances_by_mat.get(m.id, [])
            m_entries = round(sum(float(b.entries_qty or 0.0) for b in mat_bals), 4)
            m_exits = round(sum(float(b.exits_qty or 0.0) for b in mat_bals), 4)
            m_bal = round(sum(float(b.balance_qty or 0.0) for b in mat_bals), 4)
            m_ram = round(sum(float(b.applied_ram_qty or 0.0) for b in mat_bals), 4)

            total_entries_all = round(total_entries_all + m_entries, 4)
            total_exits_all = round(total_exits_all + m_exits, 4)
            total_balance_all = round(total_balance_all + m_bal, 4)
            if m_bal < 0:
                negative_balance_count += 1

            u_sym = unit_obj.symbol if unit_obj else "UN"
            u_name = unit_obj.name if unit_obj else "Unidade"
            d_name = dept_obj.name if dept_obj else None

            materials_read.append(
                SuprimentosMaterialRead(
                    id=m.id,
                    workspace_id=m.workspace_id,
                    code=m.code,
                    code_own=m.code_own,
                    name=m.name,
                    short_name=m.short_name,
                    legacy_name=m.legacy_name,
                    unit_id=m.unit_id,
                    unit_symbol=u_sym,
                    unit_name=u_name,
                    department_id=m.department_id,
                    department_name=d_name,
                    has_serial_number=m.has_serial_number,
                    has_batch_number=m.has_batch_number,
                    app_control_enabled=m.app_control_enabled,
                    is_blocked=m.is_blocked,
                    min_stock=m.min_stock,
                    unit_cost=m.unit_cost,
                    requester_codes=list(m.requester_codes or []),
                    notes=m.notes,
                    total_entries=m_entries,
                    total_exits=m_exits,
                    total_balance=m_bal,
                    applied_ram_qty=m_ram,
                    serials_count=serials_by_mat.get(m.id, 0),
                    created_at=m.created_at,
                    updated_at=m.updated_at,
                )
            )

            breakdown = [
                SuprimentosDepotBalanceItem(
                    depot_id=b.depot_id,
                    depot_code=depot_map[b.depot_id].code if b.depot_id in depot_map else "DEP",
                    depot_name=depot_map[b.depot_id].name
                    if b.depot_id in depot_map
                    else "Depósito",
                    entries_qty=b.entries_qty,
                    exits_qty=b.exits_qty,
                    balance_qty=b.balance_qty,
                    applied_ram_qty=b.applied_ram_qty,
                )
                for b in mat_bals
            ]

            balances_rows.append(
                SuprimentosBalanceRowRead(
                    material_id=m.id,
                    code=m.code,
                    code_own=m.code_own,
                    name=m.name,
                    short_name=m.short_name,
                    unit_symbol=u_sym,
                    department_id=m.department_id,
                    department_name=d_name,
                    has_serial_number=m.has_serial_number,
                    is_blocked=m.is_blocked,
                    min_stock=m.min_stock,
                    unit_cost=m.unit_cost,
                    total_entries=m_entries,
                    total_exits=m_exits,
                    total_balance=m_bal,
                    applied_ram_qty=m_ram,
                    depot_breakdown=breakdown,
                )
            )

        services_read = [
            SuprimentosServiceRead(
                id=s.id,
                workspace_id=s.workspace_id,
                code=s.code,
                name=s.name,
                short_name=s.short_name,
                unit_id=s.unit_id,
                unit_symbol=unit_map[s.unit_id].symbol if s.unit_id in unit_map else "SV",
                unit_name=unit_map[s.unit_id].name if s.unit_id in unit_map else "Serviço",
                department_id=s.department_id,
                department_name=dept_map[s.department_id].name
                if s.department_id in dept_map
                else None,
                unit_price=s.unit_price,
                tax_code=s.tax_code,
                is_active=s.is_active,
                notes=s.notes,
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
            for s in services
        ]

        # Itens por operação
        items_by_op: dict[uuid.UUID, list[SuprimentosOperationItemRead]] = {}
        for item in op_items:
            m_obj = mat_map.get(item.material_id)
            u_obj = unit_map.get(m_obj.unit_id) if (m_obj and m_obj.unit_id) else None
            items_by_op.setdefault(item.operation_id, []).append(
                SuprimentosOperationItemRead(
                    id=item.id,
                    material_id=item.material_id,
                    material_code=m_obj.code if m_obj else "MAT",
                    material_name=m_obj.name if m_obj else "Material",
                    unit_symbol=u_obj.symbol if u_obj else "UN",
                    has_serial_number=bool(m_obj.has_serial_number) if m_obj else False,
                    quantity=item.quantity,
                    unit_cost=item.unit_cost,
                    batch_number=item.batch_number,
                    serial_numbers=list(item.serial_numbers or []),
                    notes=item.notes,
                )
            )

        operations_read = [
            SuprimentosOperationRead(
                id=op.id,
                workspace_id=op.workspace_id,
                protocol=op.protocol,
                nature=op.nature,
                operation_type_id=op.operation_type_id,
                operation_type_name=op_type_map[op.operation_type_id].name
                if op.operation_type_id in op_type_map
                else None,
                source_depot_id=op.source_depot_id,
                source_depot_name=depot_map[op.source_depot_id].name
                if op.source_depot_id in depot_map
                else None,
                target_depot_id=op.target_depot_id,
                target_depot_name=depot_map[op.target_depot_id].name
                if op.target_depot_id in depot_map
                else None,
                person_id=op.person_id,
                person_name=person_map[op.person_id].name if op.person_id in person_map else None,
                department_id=op.department_id,
                department_name=dept_map[op.department_id].name
                if op.department_id in dept_map
                else None,
                document_number=op.document_number,
                operation_date=op.operation_date,
                status=op.status,
                total_items=op.total_items,
                total_quantity=op.total_quantity,
                total_cost=op.total_cost,
                notes=op.notes,
                created_by_name=op.created_by_name,
                items=items_by_op.get(op.id, []),
                created_at=op.created_at,
                updated_at=op.updated_at,
            )
            for op in operations
        ]

        serials_read = [
            SuprimentosSerialRead(
                id=sr.id,
                workspace_id=sr.workspace_id,
                material_id=sr.material_id,
                material_code=mat_map[sr.material_id].code
                if sr.material_id in mat_map
                else "MAT",
                material_name=mat_map[sr.material_id].name
                if sr.material_id in mat_map
                else "Material",
                depot_id=sr.depot_id,
                depot_name=depot_map[sr.depot_id].name if sr.depot_id in depot_map else None,
                serial_number=sr.serial_number,
                mac_address=sr.mac_address,
                batch_number=sr.batch_number,
                status=sr.status,
                last_operation_id=sr.last_operation_id,
                last_operation_protocol=op_map[sr.last_operation_id].protocol
                if sr.last_operation_id in op_map
                else None,
                holder_person_id=sr.holder_person_id,
                holder_person_name=person_map[sr.holder_person_id].name
                if sr.holder_person_id in person_map
                else None,
                work_order_ref=sr.work_order_ref,
                notes=sr.notes,
                created_at=sr.created_at,
                updated_at=sr.updated_at,
            )
            for sr in serials
        ]

        inventories_read: list[SuprimentosInventoryRead] = []
        for inv in inventories:
            inv_req_id, inv_req_name = self._resolve_depot_requester_info(
                inv.depot_id, depot_map, person_map
            )
            enriched_snap = self._enrich_inventory_snapshot(
                inv, mat_map, depot_map, person_map
            )
            inventories_read.append(
                SuprimentosInventoryRead(
                    id=inv.id,
                    workspace_id=inv.workspace_id,
                    protocol=inv.protocol,
                    depot_id=inv.depot_id,
                    depot_code=depot_map[inv.depot_id].code if inv.depot_id in depot_map else "DEP",
                    depot_name=depot_map[inv.depot_id].name
                    if inv.depot_id in depot_map
                    else "Depósito",
                    requester_person_id=inv_req_id,
                    requester_person_name=inv_req_name,
                    responsible_person_id=inv.responsible_person_id,
                    responsible_person_name=person_map[inv.responsible_person_id].name
                    if inv.responsible_person_id in person_map
                    else None,
                    inventory_date=inv.inventory_date,
                    closed_at=inv.closed_at,
                    status=inv.status,
                    is_unified=inv.is_unified,
                    material_total=len(enriched_snap),
                    material_counted=min(inv.material_counted, len(enriched_snap)),
                    divergent_items=inv.divergent_items,
                    serial_total=inv.serial_total,
                    serial_counted=inv.serial_counted,
                    divergent_serials=inv.divergent_serials,
                    items_snapshot=enriched_snap,
                    notes=inv.notes,
                    created_at=inv.created_at,
                    updated_at=inv.updated_at,
                )
            )

        rfo_read = [
            SuprimentosRfoCheckRead(
                id=r.id,
                workspace_id=r.workspace_id,
                protocol=r.protocol,
                work_order_ref=r.work_order_ref,
                material_id=r.material_id,
                material_code=mat_map[r.material_id].code if r.material_id in mat_map else "MAT",
                material_name=mat_map[r.material_id].name
                if r.material_id in mat_map
                else "Material",
                unit_symbol=unit_map[mat_map[r.material_id].unit_id].symbol
                if (r.material_id in mat_map and mat_map[r.material_id].unit_id in unit_map)
                else "UN",
                depot_id=r.depot_id,
                depot_name=depot_map[r.depot_id].name if r.depot_id in depot_map else None,
                technician_person_id=r.technician_person_id,
                technician_person_name=person_map[r.technician_person_id].name
                if r.technician_person_id in person_map
                else None,
                department_id=r.department_id,
                department_name=dept_map[r.department_id].name
                if r.department_id in dept_map
                else None,
                serial_number=r.serial_number,
                quantity_received=r.quantity_received,
                quantity_applied=r.quantity_applied,
                quantity_reconciled=r.quantity_reconciled,
                situation=r.situation,
                source_type=r.source_type,
                check_date=r.check_date,
                notes=r.notes,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rfo_checks
        ]

        persons_options = [
            SuprimentosPersonOption(
                id=p.id,
                code=p.code,
                name=p.profile_name or p.name,
                person_type=p.person_type,
                is_supplier=p.is_supplier,
                is_employee=p.is_employee or p.is_outsourced or p.is_driver,
                is_requester=p.is_requester or p.is_customer,
            )
            for p in persons
        ]

        kpis = SuprimentosOverviewKPIs(
            total_materials=len(materials),
            total_services=len(services),
            total_entries=total_entries_all,
            total_exits=total_exits_all,
            total_balance=total_balance_all,
            negative_balance_count=negative_balance_count,
            depots_p1_count=sum(1 for d in depots if d.position_level == 1),
            depots_p2_count=sum(1 for d in depots if d.position_level == 2),
            depots_p3_count=sum(1 for d in depots if d.position_level == 3),
            operations_count=len(operations),
            serials_available_count=sum(1 for s in serials if s.status == "AVAILABLE"),
            serials_applied_count=sum(
                1 for s in serials if s.status in ("APPLIED_FIELD", "APPLIED_RAM")
            ),
            serials_defective_count=sum(
                1 for s in serials if s.status in ("DEFECTIVE", "DISCARDED")
            ),
            inventories_open_count=sum(1 for inv in inventories if inv.status == "IN_PROGRESS"),
            inventories_divergent_count=sum(
                1
                for inv in inventories
                if (inv.divergent_items > 0 or inv.divergent_serials > 0)
            ),
            rfo_total_received=round(sum(r.quantity_received for r in rfo_checks), 4),
            rfo_total_applied=round(sum(r.quantity_applied for r in rfo_checks), 4),
            rfo_total_reconciled=round(sum(r.quantity_reconciled for r in rfo_checks), 4),
            rfo_pending_count=sum(1 for r in rfo_checks if r.situation == "PENDING"),
        )

        return SuprimentosBootstrapResponse(
            kpis=kpis,
            units=units_read,
            departments=depts_read,
            operation_types=op_types_read,
            justification_types=just_types_read,
            depots=depots_read,
            materials=materials_read,
            services=services_read,
            balances=balances_rows,
            operations=operations_read,
            serials=serials_read,
            inventories=inventories_read,
            rfo_checks=rfo_read,
            persons=persons_options,
        )

    # =====================================================================
    # 1. Unidades de Medida CRUD
    # =====================================================================
    async def create_unit(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosUnitCreate
    ) -> SuprimentosUnitRead:
        max_code = (
            await db.execute(
                select(func.coalesce(func.max(SuprimentosUnit.code), 0)).where(
                    SuprimentosUnit.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        unit = SuprimentosUnit(
            workspace_id=workspace_id,
            code=int(max_code) + 1,
            symbol=payload.symbol.strip().upper(),
            name=payload.name.strip(),
            allows_fraction=payload.allows_fraction,
            is_active=payload.is_active,
        )
        db.add(unit)
        await db.commit()
        await db.refresh(unit)
        return SuprimentosUnitRead.model_validate(unit)

    async def update_unit(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        unit_id: uuid.UUID,
        payload: SuprimentosUnitUpdate,
    ) -> SuprimentosUnitRead:
        unit = (
            await db.execute(
                select(SuprimentosUnit).where(
                    SuprimentosUnit.id == unit_id,
                    SuprimentosUnit.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not unit:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Unidade de medida não encontrada."
            )
        if payload.symbol is not None:
            unit.symbol = payload.symbol.strip().upper()
        if payload.name is not None:
            unit.name = payload.name.strip()
        if payload.allows_fraction is not None:
            unit.allows_fraction = payload.allows_fraction
        if payload.is_active is not None:
            unit.is_active = payload.is_active
        unit.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(unit)
        return SuprimentosUnitRead.model_validate(unit)

    async def delete_unit(
        self, db: AsyncSession, workspace_id: uuid.UUID, unit_id: uuid.UUID
    ) -> dict[str, str]:
        unit = (
            await db.execute(
                select(SuprimentosUnit).where(
                    SuprimentosUnit.id == unit_id,
                    SuprimentosUnit.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not unit:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Unidade de medida não encontrada."
            )
        await db.delete(unit)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 2. Departamentos CRUD
    # =====================================================================
    async def create_department(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosDepartmentCreate
    ) -> SuprimentosDepartmentRead:
        max_code = (
            await db.execute(
                select(func.coalesce(func.max(SuprimentosDepartment.code), 0)).where(
                    SuprimentosDepartment.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        dept = SuprimentosDepartment(
            workspace_id=workspace_id,
            code=int(max_code) + 1,
            name=payload.name.strip(),
            description=payload.description.strip() if payload.description else None,
            is_active=payload.is_active,
        )
        db.add(dept)
        await db.commit()
        await db.refresh(dept)
        return SuprimentosDepartmentRead.model_validate(dept)

    async def update_department(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        department_id: uuid.UUID,
        payload: SuprimentosDepartmentUpdate,
    ) -> SuprimentosDepartmentRead:
        dept = (
            await db.execute(
                select(SuprimentosDepartment).where(
                    SuprimentosDepartment.id == department_id,
                    SuprimentosDepartment.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not dept:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Departamento não encontrado."
            )
        if payload.name is not None:
            dept.name = payload.name.strip()
        if payload.description is not None:
            dept.description = payload.description.strip() or None
        if payload.is_active is not None:
            dept.is_active = payload.is_active
        dept.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(dept)
        return SuprimentosDepartmentRead.model_validate(dept)

    async def delete_department(
        self, db: AsyncSession, workspace_id: uuid.UUID, department_id: uuid.UUID
    ) -> dict[str, str]:
        dept = (
            await db.execute(
                select(SuprimentosDepartment).where(
                    SuprimentosDepartment.id == department_id,
                    SuprimentosDepartment.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not dept:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Departamento não encontrado."
            )
        await db.delete(dept)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 3. Tipos de Movimentação CRUD
    # =====================================================================
    async def create_operation_type(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosOperationTypeCreate
    ) -> SuprimentosOperationTypeRead:
        max_code = (
            await db.execute(
                select(func.coalesce(func.max(SuprimentosOperationType.code), 0)).where(
                    SuprimentosOperationType.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        ot = SuprimentosOperationType(
            workspace_id=workspace_id,
            code=int(max_code) + 1,
            name=payload.name.strip(),
            nature=payload.nature.strip().upper(),
            requires_serial_validation=payload.requires_serial_validation,
            requires_document=payload.requires_document,
            is_system=False,
            is_active=payload.is_active,
            description=payload.description.strip() if payload.description else None,
        )
        db.add(ot)
        await db.commit()
        await db.refresh(ot)
        return SuprimentosOperationTypeRead.model_validate(ot)

    async def update_operation_type(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        op_type_id: uuid.UUID,
        payload: SuprimentosOperationTypeUpdate,
    ) -> SuprimentosOperationTypeRead:
        ot = (
            await db.execute(
                select(SuprimentosOperationType).where(
                    SuprimentosOperationType.id == op_type_id,
                    SuprimentosOperationType.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not ot:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tipo de movimentação não encontrado.",
            )
        if payload.name is not None:
            ot.name = payload.name.strip()
        if payload.nature is not None:
            ot.nature = payload.nature.strip().upper()
        if payload.requires_serial_validation is not None:
            ot.requires_serial_validation = payload.requires_serial_validation
        if payload.requires_document is not None:
            ot.requires_document = payload.requires_document
        if payload.is_active is not None:
            ot.is_active = payload.is_active
        if payload.description is not None:
            ot.description = payload.description.strip() or None
        ot.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(ot)
        return SuprimentosOperationTypeRead.model_validate(ot)

    async def delete_operation_type(
        self, db: AsyncSession, workspace_id: uuid.UUID, op_type_id: uuid.UUID
    ) -> dict[str, str]:
        ot = (
            await db.execute(
                select(SuprimentosOperationType).where(
                    SuprimentosOperationType.id == op_type_id,
                    SuprimentosOperationType.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not ot:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tipo de movimentação não encontrado.",
            )
        await db.delete(ot)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 3b. Tipos de Justificativa de Inventário CRUD (/sup/justificativas)
    # =====================================================================
    async def _reconcile_default_justification_type(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        preferred_id: uuid.UUID | None = None,
    ) -> None:
        all_rows = list(
            (
                await db.execute(
                    select(SuprimentosJustificationType)
                    .where(SuprimentosJustificationType.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosJustificationType.code.asc(),
                        SuprimentosJustificationType.name.asc(),
                    )
                )
            ).scalars()
        )
        if not all_rows:
            return
        active_rows = [r for r in all_rows if r.is_active]
        for r in all_rows:
            if not r.is_active and r.is_default:
                r.is_default = False
        if not active_rows:
            return

        chosen_id: uuid.UUID | None = None
        if preferred_id is not None and any(r.id == preferred_id for r in active_rows):
            chosen_id = preferred_id
        else:
            existing_defaults = [r for r in active_rows if r.is_default]
            chosen_id = existing_defaults[0].id if existing_defaults else active_rows[0].id

        for r in active_rows:
            r.is_default = r.id == chosen_id

    async def list_justification_types(
        self, db: AsyncSession, workspace_id: uuid.UUID
    ) -> list[SuprimentosJustificationTypeRead]:
        await self.ensure_seed(db, workspace_id)
        rows = list(
            (
                await db.execute(
                    select(SuprimentosJustificationType)
                    .where(SuprimentosJustificationType.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosJustificationType.code.asc(),
                        SuprimentosJustificationType.name.asc(),
                    )
                )
            ).scalars()
        )
        return [SuprimentosJustificationTypeRead.model_validate(r) for r in rows]

    async def create_justification_type(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        payload: SuprimentosJustificationTypeCreate,
    ) -> SuprimentosJustificationTypeRead:
        await self.ensure_seed(db, workspace_id)
        clean_name = payload.name.strip()
        dup = (
            await db.execute(
                select(SuprimentosJustificationType).where(
                    SuprimentosJustificationType.workspace_id == workspace_id,
                    func.lower(SuprimentosJustificationType.name) == clean_name.lower(),
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Já existe um tipo de justificativa com este nome.",
            )

        max_code = (
            await db.execute(
                select(func.coalesce(func.max(SuprimentosJustificationType.code), 0)).where(
                    SuprimentosJustificationType.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        effective_active = True if payload.is_default else payload.is_active
        jt = SuprimentosJustificationType(
            workspace_id=workspace_id,
            code=int(max_code) + 1,
            name=clean_name,
            description=payload.description.strip() if payload.description else None,
            is_default=payload.is_default,
            is_active=effective_active,
        )
        db.add(jt)
        await db.flush()
        await self._reconcile_default_justification_type(
            db,
            workspace_id,
            preferred_id=jt.id if payload.is_default else None,
        )
        await db.commit()
        await db.refresh(jt)
        return SuprimentosJustificationTypeRead.model_validate(jt)

    async def update_justification_type(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        just_type_id: uuid.UUID,
        payload: SuprimentosJustificationTypeUpdate,
    ) -> SuprimentosJustificationTypeRead:
        await self.ensure_seed(db, workspace_id)
        jt = (
            await db.execute(
                select(SuprimentosJustificationType).where(
                    SuprimentosJustificationType.id == just_type_id,
                    SuprimentosJustificationType.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not jt:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tipo de justificativa não encontrado.",
            )

        if payload.name is not None:
            clean_name = payload.name.strip()
            dup = (
                await db.execute(
                    select(SuprimentosJustificationType).where(
                        SuprimentosJustificationType.workspace_id == workspace_id,
                        SuprimentosJustificationType.id != just_type_id,
                        func.lower(SuprimentosJustificationType.name) == clean_name.lower(),
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Já existe um tipo de justificativa com este nome.",
                )
            jt.name = clean_name
        if payload.description is not None:
            jt.description = payload.description.strip() or None
        if payload.is_active is not None:
            jt.is_active = payload.is_active
        if payload.is_default is not None:
            jt.is_default = payload.is_default
            if payload.is_default:
                jt.is_active = True
        if not jt.is_active:
            jt.is_default = False

        jt.updated_at = datetime.now(UTC)
        await db.flush()
        await self._reconcile_default_justification_type(
            db,
            workspace_id,
            preferred_id=jt.id if payload.is_default else None,
        )
        await db.commit()
        await db.refresh(jt)
        return SuprimentosJustificationTypeRead.model_validate(jt)

    async def delete_justification_type(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        just_type_id: uuid.UUID,
    ) -> dict[str, str]:
        jt = (
            await db.execute(
                select(SuprimentosJustificationType).where(
                    SuprimentosJustificationType.id == just_type_id,
                    SuprimentosJustificationType.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not jt:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tipo de justificativa não encontrado.",
            )
        await db.delete(jt)
        await db.flush()
        await self._reconcile_default_justification_type(db, workspace_id)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 4. Depósitos Físicos (P1 -> P2 -> P3) CRUD
    # =====================================================================
    async def create_depot(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosDepotCreate
    ) -> SuprimentosDepotRead:
        if payload.position_level in (1, 2):
            code = ""
        else:
            count_p3 = (
                await db.execute(
                    select(func.count(SuprimentosDepot.id)).where(
                        SuprimentosDepot.workspace_id == workspace_id,
                        SuprimentosDepot.position_level == 3,
                    )
                )
            ).scalar_one()
            code = (
                payload.code.strip().upper()
                if payload.code and payload.code.strip()
                else f"DEP-{int(count_p3) + 1:02d}"
            )
        resolved_req_id = payload.requester_person_id
        if resolved_req_id is None and payload.parent_id is not None:
            all_ws_depots = list(
                (
                    await db.execute(
                        select(SuprimentosDepot).where(
                            SuprimentosDepot.workspace_id == workspace_id
                        )
                    )
                ).scalars()
            )
            ws_depot_map = {d.id: d for d in all_ws_depots}
            curr = ws_depot_map.get(payload.parent_id)
            visited: set[uuid.UUID] = set()
            while curr is not None and curr.id not in visited:
                visited.add(curr.id)
                if curr.requester_person_id is not None:
                    resolved_req_id = curr.requester_person_id
                    break
                curr = ws_depot_map.get(curr.parent_id) if curr.parent_id else None

        depot = SuprimentosDepot(
            workspace_id=workspace_id,
            code=code,
            name=payload.name.strip(),
            position_level=payload.position_level,
            parent_id=payload.parent_id,
            department_id=payload.department_id,
            responsible_person_id=payload.responsible_person_id,
            requester_person_id=resolved_req_id,
            owner_type=payload.owner_type,
            zip_code=payload.zip_code,
            street=payload.street,
            number=payload.number,
            complement=payload.complement,
            neighborhood=payload.neighborhood,
            city=payload.city,
            state=payload.state,
            segments=list(payload.segments or []),
            is_active=payload.is_active,
            notes=payload.notes,
        )
        db.add(depot)
        await db.commit()
        await db.refresh(depot)
        res = SuprimentosDepotRead.model_validate(depot)
        if depot.requester_person_id is not None:
            req_person = (
                await db.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.id == depot.requester_person_id,
                        PessoasPerson.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if req_person is not None:
                res.requester_person_name = (
                    (req_person.profile_name or "").strip() or req_person.name
                )
        return res

    async def update_depot(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        depot_id: uuid.UUID,
        payload: SuprimentosDepotUpdate,
    ) -> SuprimentosDepotRead:
        depot = (
            await db.execute(
                select(SuprimentosDepot).where(
                    SuprimentosDepot.id == depot_id,
                    SuprimentosDepot.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not depot:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Depósito não encontrado."
            )
        for field, val in payload.model_dump(exclude_unset=True).items():
            setattr(depot, field, val)
        if depot.position_level in (1, 2):
            depot.code = ""
        elif depot.code is None:
            depot.code = ""
        if depot.requester_person_id is None and depot.parent_id is not None:
            all_ws_depots = list(
                (
                    await db.execute(
                        select(SuprimentosDepot).where(
                            SuprimentosDepot.workspace_id == workspace_id
                        )
                    )
                ).scalars()
            )
            ws_depot_map = {d.id: d for d in all_ws_depots}
            curr = ws_depot_map.get(depot.parent_id)
            visited: set[uuid.UUID] = {depot.id}
            while curr is not None and curr.id not in visited:
                visited.add(curr.id)
                if curr.requester_person_id is not None:
                    depot.requester_person_id = curr.requester_person_id
                    break
                curr = ws_depot_map.get(curr.parent_id) if curr.parent_id else None
        depot.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(depot)
        res = SuprimentosDepotRead.model_validate(depot)
        if depot.requester_person_id is not None:
            req_person = (
                await db.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.id == depot.requester_person_id,
                        PessoasPerson.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if req_person is not None:
                res.requester_person_name = (
                    (req_person.profile_name or "").strip() or req_person.name
                )
        return res

    async def delete_depot(
        self, db: AsyncSession, workspace_id: uuid.UUID, depot_id: uuid.UUID
    ) -> dict[str, str]:
        depot = (
            await db.execute(
                select(SuprimentosDepot).where(
                    SuprimentosDepot.id == depot_id,
                    SuprimentosDepot.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not depot:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Depósito não encontrado."
            )
        await db.delete(depot)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 5. Catálogo de Materiais CRUD
    # =====================================================================
    async def create_material(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosMaterialCreate
    ) -> SuprimentosMaterialRead:
        count = (
            await db.execute(
                select(func.count(SuprimentosMaterial.id)).where(
                    SuprimentosMaterial.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        code = (
            payload.code.strip().upper()
            if payload.code and payload.code.strip()
            else f"MAT-{int(count) + 1:04d}"
        )
        mat = SuprimentosMaterial(
            workspace_id=workspace_id,
            code=code,
            code_own=payload.code_own.strip() if payload.code_own else None,
            name=payload.name.strip(),
            short_name=payload.short_name.strip() if payload.short_name else None,
            legacy_name=payload.legacy_name.strip() if payload.legacy_name else None,
            unit_id=payload.unit_id,
            department_id=payload.department_id,
            has_serial_number=payload.has_serial_number,
            has_batch_number=payload.has_batch_number,
            app_control_enabled=payload.app_control_enabled,
            is_blocked=payload.is_blocked,
            min_stock=payload.min_stock,
            unit_cost=payload.unit_cost,
            requester_codes=[rc.model_dump(mode="json") for rc in payload.requester_codes],
            notes=payload.notes,
        )
        db.add(mat)
        await db.commit()
        await db.refresh(mat)
        return SuprimentosMaterialRead.model_validate(mat)

    async def update_material(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        material_id: uuid.UUID,
        payload: SuprimentosMaterialUpdate,
    ) -> SuprimentosMaterialRead:
        mat = (
            await db.execute(
                select(SuprimentosMaterial).where(
                    SuprimentosMaterial.id == material_id,
                    SuprimentosMaterial.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not mat:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Material não encontrado."
            )
        data = payload.model_dump(exclude_unset=True)
        if "requester_codes" in data and payload.requester_codes is not None:
            data["requester_codes"] = [
                rc.model_dump(mode="json") for rc in payload.requester_codes
            ]
        for field, val in data.items():
            setattr(mat, field, val)
        mat.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(mat)
        return SuprimentosMaterialRead.model_validate(mat)

    async def delete_material(
        self, db: AsyncSession, workspace_id: uuid.UUID, material_id: uuid.UUID
    ) -> dict[str, str]:
        mat = (
            await db.execute(
                select(SuprimentosMaterial).where(
                    SuprimentosMaterial.id == material_id,
                    SuprimentosMaterial.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not mat:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Material não encontrado."
            )
        await db.delete(mat)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 6. Catálogo de Serviços CRUD
    # =====================================================================
    async def create_service(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosServiceCreate
    ) -> SuprimentosServiceRead:
        count = (
            await db.execute(
                select(func.count(SuprimentosServiceItem.id)).where(
                    SuprimentosServiceItem.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        code = (
            payload.code.strip().upper()
            if payload.code and payload.code.strip()
            else f"SRV-{int(count) + 1:04d}"
        )
        srv = SuprimentosServiceItem(
            workspace_id=workspace_id,
            code=code,
            name=payload.name.strip(),
            short_name=payload.short_name.strip() if payload.short_name else None,
            unit_id=payload.unit_id,
            department_id=payload.department_id,
            unit_price=payload.unit_price,
            tax_code=payload.tax_code.strip() if payload.tax_code else None,
            is_active=payload.is_active,
            notes=payload.notes,
        )
        db.add(srv)
        await db.commit()
        await db.refresh(srv)
        return SuprimentosServiceRead.model_validate(srv)

    async def update_service(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        service_id: uuid.UUID,
        payload: SuprimentosServiceUpdate,
    ) -> SuprimentosServiceRead:
        srv = (
            await db.execute(
                select(SuprimentosServiceItem).where(
                    SuprimentosServiceItem.id == service_id,
                    SuprimentosServiceItem.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not srv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Serviço não encontrado."
            )
        for field, val in payload.model_dump(exclude_unset=True).items():
            setattr(srv, field, val)
        srv.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(srv)
        return SuprimentosServiceRead.model_validate(srv)

    async def delete_service(
        self, db: AsyncSession, workspace_id: uuid.UUID, service_id: uuid.UUID
    ) -> dict[str, str]:
        srv = (
            await db.execute(
                select(SuprimentosServiceItem).where(
                    SuprimentosServiceItem.id == service_id,
                    SuprimentosServiceItem.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not srv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Serviço não encontrado."
            )
        await db.delete(srv)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 7. Movimentações de Estoque (Recálculo Atômico de Saldos + Seriais)
    # =====================================================================
    async def create_operation(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        payload: SuprimentosOperationCreate,
        created_by_name: str | None = None,
    ) -> SuprimentosOperationRead:
        if not payload.items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Informe ao menos 1 material na movimentação.",
            )

        nature = payload.nature.strip().upper()
        if nature not in ("ENTRY", "EXIT", "TRANSFER", "ADJUSTMENT"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Natureza inválida. Use ENTRY, EXIT, TRANSFER ou ADJUSTMENT.",
            )

        if nature == "ENTRY" and not payload.target_depot_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selecione o depósito de destino da entrada.",
            )
        if nature == "EXIT" and not payload.source_depot_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selecione o depósito de origem da saída.",
            )
        if nature == "TRANSFER" and (
            not payload.source_depot_id
            or not payload.target_depot_id
            or payload.source_depot_id == payload.target_depot_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Transferência exige depósitos de origem e destino distintos.",
            )
        if nature == "ADJUSTMENT" and not (payload.target_depot_id or payload.source_depot_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Informe o depósito do ajuste.",
            )

        for dep_id_check in (payload.source_depot_id, payload.target_depot_id):
            if dep_id_check:
                dep_obj = (
                    await db.execute(
                        select(SuprimentosDepot).where(
                            SuprimentosDepot.id == dep_id_check,
                            SuprimentosDepot.workspace_id == workspace_id,
                        )
                    )
                ).scalar_one_or_none()
                if not dep_obj or dep_obj.position_level != 3:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Movimentações de estoque só podem ocorrer em Depósitos Físicos (P3).",
                    )

        count = (
            await db.execute(
                select(func.count(SuprimentosOperation.id)).where(
                    SuprimentosOperation.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        protocol = f"OP-{int(count) + 1:05d}"

        total_qty = round(sum(float(i.quantity) for i in payload.items), 4)
        total_cost = round(sum(float(i.quantity) * float(i.unit_cost) for i in payload.items), 2)

        op = SuprimentosOperation(
            workspace_id=workspace_id,
            protocol=protocol,
            nature=nature,
            operation_type_id=payload.operation_type_id,
            source_depot_id=payload.source_depot_id,
            target_depot_id=payload.target_depot_id,
            person_id=payload.person_id,
            department_id=payload.department_id,
            document_number=payload.document_number.strip() if payload.document_number else None,
            operation_date=payload.operation_date or date.today(),
            status="COMPLETED",
            total_items=len(payload.items),
            total_quantity=total_qty,
            total_cost=total_cost,
            notes=payload.notes,
            created_by_name=created_by_name,
        )
        db.add(op)
        await db.flush()

        for item_in in payload.items:
            serials_clean = [s.strip().upper() for s in item_in.serial_numbers if s.strip()]
            op_item = SuprimentosOperationItem(
                workspace_id=workspace_id,
                operation_id=op.id,
                material_id=item_in.material_id,
                quantity=item_in.quantity,
                unit_cost=item_in.unit_cost,
                batch_number=item_in.batch_number.strip() if item_in.batch_number else None,
                serial_numbers=serials_clean,
                notes=item_in.notes,
            )
            db.add(op_item)

            # Atualiza saldos por depósito atomicamente
            if nature == "ENTRY" and payload.target_depot_id:
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item_in.material_id,
                    payload.target_depot_id,
                    entries_delta=item_in.quantity,
                )
            elif nature == "EXIT" and payload.source_depot_id:
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item_in.material_id,
                    payload.source_depot_id,
                    exits_delta=item_in.quantity,
                )
            elif (
                nature == "TRANSFER"
                and payload.source_depot_id
                and payload.target_depot_id
            ):
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item_in.material_id,
                    payload.source_depot_id,
                    exits_delta=item_in.quantity,
                )
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item_in.material_id,
                    payload.target_depot_id,
                    entries_delta=item_in.quantity,
                )
            elif nature == "ADJUSTMENT":
                adj_depot = payload.target_depot_id or payload.source_depot_id
                if adj_depot:
                    await self._adjust_depot_balance(
                        db,
                        workspace_id,
                        item_in.material_id,
                        adj_depot,
                        entries_delta=item_in.quantity,
                    )

            # Atualiza ou registra números de série (Estoque Serializado)
            for sn in serials_clean:
                existing_sr = (
                    await db.execute(
                        select(SuprimentosSerial).where(
                            SuprimentosSerial.workspace_id == workspace_id,
                            SuprimentosSerial.serial_number == sn,
                        )
                    )
                ).scalar_one_or_none()
                target_status = "AVAILABLE"
                target_depot = payload.target_depot_id or payload.source_depot_id
                if nature == "EXIT":
                    target_status = "APPLIED_FIELD"
                    target_depot = payload.source_depot_id
                elif nature == "TRANSFER":
                    target_status = "AVAILABLE"
                    target_depot = payload.target_depot_id

                if existing_sr:
                    existing_sr.depot_id = target_depot
                    existing_sr.status = target_status
                    existing_sr.last_operation_id = op.id
                    existing_sr.holder_person_id = payload.person_id
                    if item_in.batch_number:
                        existing_sr.batch_number = item_in.batch_number
                    existing_sr.updated_at = datetime.now(UTC)
                else:
                    db.add(
                        SuprimentosSerial(
                            workspace_id=workspace_id,
                            material_id=item_in.material_id,
                            depot_id=target_depot,
                            serial_number=sn,
                            batch_number=item_in.batch_number,
                            status=target_status,
                            last_operation_id=op.id,
                            holder_person_id=payload.person_id,
                        )
                    )

        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for op_read in boot.operations:
            if op_read.id == op.id:
                return op_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Falha ao recuperar movimentação recém-criada.",
        )

    async def delete_operation(
        self, db: AsyncSession, workspace_id: uuid.UUID, operation_id: uuid.UUID
    ) -> dict[str, str]:
        op = (
            await db.execute(
                select(SuprimentosOperation).where(
                    SuprimentosOperation.id == operation_id,
                    SuprimentosOperation.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not op:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Movimentação não encontrada."
            )

        items = list(
            (
                await db.execute(
                    select(SuprimentosOperationItem).where(
                        SuprimentosOperationItem.operation_id == op.id
                    )
                )
            ).scalars()
        )
        # Estorna os efeitos de saldo
        for item in items:
            if op.nature == "ENTRY" and op.target_depot_id:
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item.material_id,
                    op.target_depot_id,
                    entries_delta=-item.quantity,
                )
            elif op.nature == "EXIT" and op.source_depot_id:
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item.material_id,
                    op.source_depot_id,
                    exits_delta=-item.quantity,
                )
            elif op.nature == "TRANSFER" and op.source_depot_id and op.target_depot_id:
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item.material_id,
                    op.source_depot_id,
                    exits_delta=-item.quantity,
                )
                await self._adjust_depot_balance(
                    db,
                    workspace_id,
                    item.material_id,
                    op.target_depot_id,
                    entries_delta=-item.quantity,
                )
            elif op.nature == "ADJUSTMENT":
                adj_depot = op.target_depot_id or op.source_depot_id
                if adj_depot:
                    await self._adjust_depot_balance(
                        db,
                        workspace_id,
                        item.material_id,
                        adj_depot,
                        entries_delta=-item.quantity,
                    )

        await db.delete(op)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 8. Estoque Serializado CRUD
    # =====================================================================
    async def create_serial(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosSerialCreate
    ) -> SuprimentosSerialRead:
        sr = SuprimentosSerial(
            workspace_id=workspace_id,
            material_id=payload.material_id,
            depot_id=payload.depot_id,
            serial_number=payload.serial_number.strip().upper(),
            mac_address=payload.mac_address.strip().upper() if payload.mac_address else None,
            batch_number=payload.batch_number.strip() if payload.batch_number else None,
            status=payload.status,
            holder_person_id=payload.holder_person_id,
            work_order_ref=payload.work_order_ref.strip() if payload.work_order_ref else None,
            notes=payload.notes,
        )
        db.add(sr)
        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for s_read in boot.serials:
            if s_read.id == sr.id:
                return s_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Erro ao ler serial criado."
        )

    async def update_serial(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        serial_id: uuid.UUID,
        payload: SuprimentosSerialUpdate,
    ) -> SuprimentosSerialRead:
        sr = (
            await db.execute(
                select(SuprimentosSerial).where(
                    SuprimentosSerial.id == serial_id,
                    SuprimentosSerial.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not sr:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Serial não encontrado."
            )
        for field, val in payload.model_dump(exclude_unset=True).items():
            setattr(sr, field, val)
        sr.updated_at = datetime.now(UTC)
        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for s_read in boot.serials:
            if s_read.id == sr.id:
                return s_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao ler serial atualizado.",
        )

    async def delete_serial(
        self, db: AsyncSession, workspace_id: uuid.UUID, serial_id: uuid.UUID
    ) -> dict[str, str]:
        sr = (
            await db.execute(
                select(SuprimentosSerial).where(
                    SuprimentosSerial.id == serial_id,
                    SuprimentosSerial.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not sr:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Serial não encontrado."
            )
        await db.delete(sr)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 9. Inventário de Depósitos (Abertura, Contagem e Fechamento com Ajuste)
    # =====================================================================
    async def create_inventory(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosInventoryCreate
    ) -> SuprimentosInventoryRead:
        target_depot = (
            await db.execute(
                select(SuprimentosDepot).where(
                    SuprimentosDepot.id == payload.depot_id,
                    SuprimentosDepot.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not target_depot or target_depot.position_level != 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Inventários (Contagem) só podem ser abertos para Depósitos Físicos (P3).",
            )

        count = (
            await db.execute(
                select(func.count(SuprimentosInventory.id)).where(
                    SuprimentosInventory.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        protocol = f"INV-{int(count) + 1:04d}"

        # Captura depósitos e pessoas do workspace para resolver o Solicitante do depósito
        all_depots = list(
            (
                await db.execute(
                    select(SuprimentosDepot).where(
                        SuprimentosDepot.workspace_id == workspace_id
                    )
                )
            ).scalars()
        )
        all_persons = list(
            (
                await db.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id
                    )
                )
            ).scalars()
        )
        depot_map = {d.id: d for d in all_depots}
        person_map = {p.id: p for p in all_persons}

        # Captura o snapshot atual de materiais e saldos do depósito
        materials = list(
            (
                await db.execute(
                    select(SuprimentosMaterial)
                    .where(
                        SuprimentosMaterial.workspace_id == workspace_id,
                        SuprimentosMaterial.is_blocked.is_(False),
                    )
                    .order_by(SuprimentosMaterial.code.asc())
                )
            ).scalars()
        )
        req_id, _ = self._resolve_depot_requester_info(
            payload.depot_id, depot_map, person_map
        )
        has_requester_bound_materials = False
        if req_id is not None:
            for m_item in materials:
                if self._resolve_material_requester_code(
                    m_item,
                    payload.depot_id,
                    depot_map,
                    person_map,
                    strict_for_depot_requester=True,
                ):
                    has_requester_bound_materials = True
                    break

        depot_bals = {
            b.material_id: b
            for b in (
                await db.execute(
                    select(SuprimentosBalance).where(
                        SuprimentosBalance.workspace_id == workspace_id,
                        SuprimentosBalance.depot_id == payload.depot_id,
                    )
                )
            ).scalars()
        }
        depot_serials = list(
            (
                await db.execute(
                    select(SuprimentosSerial).where(
                        SuprimentosSerial.workspace_id == workspace_id,
                        SuprimentosSerial.depot_id == payload.depot_id,
                        SuprimentosSerial.status == "AVAILABLE",
                    )
                )
            ).scalars()
        )

        snapshot: list[dict[str, Any]] = []
        initial_divergent = 0
        for m in materials:
            req_code = self._resolve_material_requester_code(
                m,
                payload.depot_id,
                depot_map,
                person_map,
                strict_for_depot_requester=has_requester_bound_materials,
            )
            if has_requester_bound_materials and not req_code:
                continue
            expected_qty = (
                float(depot_bals[m.id].balance_qty) if m.id in depot_bals else 0.0
            )
            diff_qty = round(0.0 - expected_qty, 4)
            if abs(diff_qty) > 1e-6:
                initial_divergent += 1
            snapshot.append(
                {
                    "material_id": str(m.id),
                    "code": m.code,
                    "requester_code": req_code,
                    "name": m.name,
                    "has_serial_number": m.has_serial_number,
                    "expected_qty": expected_qty,
                    "requester_qty": 0.0,
                    "counted_qty": 0.0,
                    "difference_qty": diff_qty,
                    "requester_difference_qty": 0.0,
                }
            )
        snapshot.sort(
            key=lambda item: (
                0 if str(item.get("requester_code") or "").strip() else 1,
                str(item.get("requester_code") or "").strip().upper(),
                str(item.get("code") or "").strip().upper(),
            )
        )

        inv = SuprimentosInventory(
            workspace_id=workspace_id,
            protocol=protocol,
            depot_id=payload.depot_id,
            responsible_person_id=payload.responsible_person_id,
            inventory_date=payload.inventory_date or date.today(),
            status="IN_PROGRESS",
            is_unified=False,
            material_total=len(snapshot),
            material_counted=0,
            divergent_items=initial_divergent,
            serial_total=len(depot_serials),
            serial_counted=0,
            divergent_serials=0,
            items_snapshot=snapshot,
            notes=payload.notes,
        )
        db.add(inv)
        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for inv_read in boot.inventories:
            if inv_read.id == inv.id:
                return inv_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao ler inventário criado.",
        )

    async def update_inventory_count(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        inventory_id: uuid.UUID,
        payload: SuprimentosInventoryUpdateCount,
    ) -> SuprimentosInventoryRead:
        inv = (
            await db.execute(
                select(SuprimentosInventory).where(
                    SuprimentosInventory.id == inventory_id,
                    SuprimentosInventory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not inv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Inventário não encontrado."
            )

        counted_map = {str(i.material_id): float(i.counted_qty) for i in payload.items}
        updated_snapshot: list[dict[str, Any]] = []
        divergent_count = 0

        for row in list(inv.items_snapshot or []):
            mat_id_str = str(row.get("material_id", ""))
            expected = float(row.get("expected_qty", 0.0))
            requester_qty = float(row.get("requester_qty", 0.0))
            counted = counted_map.get(mat_id_str, float(row.get("counted_qty", 0.0)))
            diff = round(counted - expected, 4)
            req_diff = round(counted - requester_qty, 4)
            if abs(diff) > 1e-6 or abs(req_diff) > 1e-6:
                divergent_count += 1
            updated_snapshot.append(
                {
                    **row,
                    "requester_qty": requester_qty,
                    "counted_qty": counted,
                    "difference_qty": diff,
                    "requester_difference_qty": req_diff,
                }
            )
            # Regra de Domínio: Inventário é exclusivamente uma contagem física.
            # NUNCA altera o saldo do depósito (SuprimentosBalance); qualquer
            # procedimento a partir da contagem ocorre em rotina separada.

        inv.items_snapshot = updated_snapshot
        inv.material_counted = len(updated_snapshot)
        inv.divergent_items = divergent_count
        if payload.notes is not None:
            inv.notes = payload.notes
        if payload.close_and_adjust:
            inv.status = "CLOSED"
            inv.closed_at = datetime.now(UTC)
        inv.updated_at = datetime.now(UTC)

        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for inv_read in boot.inventories:
            if inv_read.id == inv.id:
                return inv_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao atualizar inventário.",
        )

    async def update_inventory_requester_balance(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        inventory_id: uuid.UUID,
        payload: SuprimentosInventoryUpdateRequesterBalance,
    ) -> SuprimentosInventoryRead:
        inv = (
            await db.execute(
                select(SuprimentosInventory).where(
                    SuprimentosInventory.id == inventory_id,
                    SuprimentosInventory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not inv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Inventário não encontrado."
            )

        req_map = {str(i.material_id): float(i.requester_qty) for i in payload.items}
        updated_snapshot: list[dict[str, Any]] = []
        divergent_count = 0

        for row in list(inv.items_snapshot or []):
            mat_id_str = str(row.get("material_id", ""))
            expected = float(row.get("expected_qty", 0.0))
            counted = float(row.get("counted_qty", 0.0))
            requester_qty = req_map.get(mat_id_str, float(row.get("requester_qty", 0.0)))
            diff = round(counted - expected, 4)
            req_diff = round(counted - requester_qty, 4)
            if abs(diff) > 1e-6 or abs(req_diff) > 1e-6:
                divergent_count += 1
            updated_snapshot.append(
                {
                    **row,
                    "requester_qty": requester_qty,
                    "counted_qty": counted,
                    "difference_qty": diff,
                    "requester_difference_qty": req_diff,
                }
            )
            # Regra de Domínio: Saldo do Inventário (Solicitante) é 100% isolado
            # no inventário e NUNCA altera o saldo dos Depósitos do Sistema.

        inv.items_snapshot = updated_snapshot
        inv.divergent_items = divergent_count
        if payload.notes is not None:
            inv.notes = payload.notes
        inv.updated_at = datetime.now(UTC)

        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for inv_read in boot.inventories:
            if inv_read.id == inv.id:
                return inv_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao atualizar saldo do solicitante no inventário.",
        )

    async def update_inventory_justifications(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        inventory_id: uuid.UUID,
        payload: SuprimentosInventoryUpdateJustifications,
    ) -> SuprimentosInventoryRead:
        inv = (
            await db.execute(
                select(SuprimentosInventory).where(
                    SuprimentosInventory.id == inventory_id,
                    SuprimentosInventory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not inv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Inventário não encontrado."
            )

        await self.ensure_seed(db, workspace_id)

        active_just_names = {
            str(n).strip()
            for n in (
                await db.execute(
                    select(SuprimentosJustificationType.name).where(
                        SuprimentosJustificationType.workspace_id == workspace_id,
                        SuprimentosJustificationType.is_active.is_(True),
                    )
                )
            ).scalars()
            if n and str(n).strip()
        }

        mat_rows = list(
            (
                await db.execute(
                    select(SuprimentosMaterial).where(
                        SuprimentosMaterial.workspace_id == workspace_id
                    )
                )
            ).scalars()
        )
        mat_by_str: dict[str, SuprimentosMaterial] = {str(m.id): m for m in mat_rows}
        snap_by_str: dict[str, dict[str, Any]] = {
            str(r.get("material_id", "")): r for r in list(inv.items_snapshot or [])
        }

        historical_just_names: set[str] = set()
        for snap_existing_row in list(inv.items_snapshot or []):
            if not isinstance(snap_existing_row, dict):
                continue
            for existing_line in list(snap_existing_row.get("justifications") or []):
                if isinstance(existing_line, dict):
                    hist_occ = str(existing_line.get("occurrence_type") or "").strip()
                    if hist_occ:
                        historical_just_names.add(hist_occ)

        allowed_justification_types = active_just_names | historical_just_names

        just_map: dict[str, list[dict[str, Any]]] = {}
        for item_in in payload.items:
            mat_key = str(item_in.material_id)
            mat_obj = mat_by_str.get(mat_key)
            snap_row = snap_by_str.get(mat_key, {})
            is_serialized = (
                bool(mat_obj.has_serial_number)
                if mat_obj is not None
                else bool(snap_row.get("has_serial_number", False))
            )
            mat_label = str(
                snap_row.get("requester_code")
                or snap_row.get("code")
                or (mat_obj.code if mat_obj else "")
                or snap_row.get("name")
                or (mat_obj.name if mat_obj else "")
                or mat_key
            )
            lines_clean: list[dict[str, Any]] = []
            for idx, line in enumerate(item_in.justifications):
                occ = line.occurrence_type.strip()
                if occ and occ not in allowed_justification_types:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Tipo de justificativa inválido: '{occ}'.",
                    )
                serial_clean = line.serial_number.strip()
                proto_clean = line.protocol.strip()
                wo_clean = line.work_order_ref.strip()
                notes_clean = line.notes.strip()
                raw_qty = float(line.quantity if line.quantity is not None else 0.0)
                if is_serialized:
                    if (
                        not serial_clean
                        and not proto_clean
                        and not wo_clean
                        and not notes_clean
                        and raw_qty <= 0.0
                    ):
                        continue
                    if not serial_clean:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"O campo 'Serial' é obrigatório para justificar o "
                                f"material serializado '{mat_label}'."
                            ),
                        )
                    if abs(raw_qty - 1.0) > 1e-6:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"Para o material serializado '{mat_label}', a quantidade "
                                f"(QTD) é imutável em 1."
                            ),
                        )
                    qty_clean = 1.0
                else:
                    qty_clean = round(max(0.0, raw_qty), 4)
                lines_clean.append(
                    {
                        "id": (line.id or f"just-{idx + 1}").strip(),
                        "serial_number": serial_clean,
                        "quantity": qty_clean,
                        "protocol": proto_clean,
                        "work_order_ref": wo_clean,
                        "occurrence_type": occ,
                        "notes": notes_clean,
                    }
                )
            just_map[mat_key] = lines_clean

        seen_serials: set[str] = set()
        updated_snapshot: list[dict[str, Any]] = []
        for row in list(inv.items_snapshot or []):
            mat_id_str = str(row.get("material_id", ""))
            mat_obj = mat_by_str.get(mat_id_str)
            is_serialized = (
                bool(mat_obj.has_serial_number)
                if mat_obj is not None
                else bool(row.get("has_serial_number", False))
            )
            justifications = (
                just_map[mat_id_str]
                if mat_id_str in just_map
                else self._normalize_justifications(
                    row.get("justifications"), has_serial_number=is_serialized
                )
            )
            if is_serialized:
                for j_item in justifications:
                    s_val = str(j_item.get("serial_number") or "").strip()
                    if not s_val:
                        continue
                    s_upper = s_val.upper()
                    if s_upper in seen_serials:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"O serial '{s_val}' está duplicado nas justificativas "
                                f"deste inventário."
                            ),
                        )
                    seen_serials.add(s_upper)
            requester_qty = float(row.get("requester_qty", 0.0))
            counted = float(row.get("counted_qty", 0.0))
            shortage_qty = self._compute_shortage_initial_qty(requester_qty, counted)
            justified_qty = round(sum(float(j["quantity"]) for j in justifications), 4)
            if (
                mat_id_str in just_map
                and shortage_qty < -1e-6
                and justified_qty - abs(shortage_qty) > 1e-6
            ):
                mat_label = str(
                    row.get("requester_code")
                    or row.get("code")
                    or row.get("name")
                    or mat_id_str
                )
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"A soma das justificativas (+{justified_qty:g}) do material "
                        f"'{mat_label}' não pode ultrapassar a falta inicial ({shortage_qty:g}) "
                        f"nem passar de 0."
                    ),
                )
            remaining_to_justify_qty = (
                round(shortage_qty + justified_qty, 4) if shortage_qty < -1e-6 else 0.0
            )
            updated_snapshot.append(
                {
                    **row,
                    "has_serial_number": is_serialized,
                    "justifications": justifications,
                    "justified_qty": justified_qty,
                    "remaining_to_justify_qty": remaining_to_justify_qty,
                }
            )

        inv.items_snapshot = updated_snapshot
        if payload.notes is not None:
            inv.notes = payload.notes
        inv.updated_at = datetime.now(UTC)

        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for inv_read in boot.inventories:
            if inv_read.id == inv.id:
                return inv_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao atualizar justificativas do inventário.",
        )

    async def export_inventory_justifications_xlsx(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        inventory_id: uuid.UUID,
    ) -> tuple[bytes, str]:
        boot = await self.get_bootstrap(db, workspace_id)
        inv_read = next((i for i in boot.inventories if i.id == inventory_id), None)
        if inv_read is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Inventário não encontrado."
            )

        exportable_materials: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        for row in inv_read.items_snapshot:
            normalized_lines = self._normalize_justifications(
                row.get("justifications"),
                has_serial_number=bool(row.get("has_serial_number", False)),
            )
            valid_lines = [
                j_line
                for j_line in normalized_lines
                if float(j_line.get("quantity", 0.0)) > 1e-6
                or bool(str(j_line.get("serial_number") or "").strip())
                or bool(str(j_line.get("protocol") or "").strip())
                or bool(str(j_line.get("work_order_ref") or "").strip())
                or bool(str(j_line.get("notes") or "").strip())
            ]
            if valid_lines:
                exportable_materials.append((row, valid_lines))

        headers = [
            "DESCRIÇÃO DE MATERIAL",
            "CÓDIGO",
            "SERIAL",
            "QTD",
            "PROTOCOLO",
            "OS",
            "TIPO DE JUSTIFICATIVA",
            "OBSERVAÇÃO",
        ]
        col_letters = ["A", "B", "C", "D", "E", "F", "G", "H"]

        def _cell_inline_str(col_let: str, r_idx: int, val: str, style_idx: int) -> str:
            escaped = xml_escape(val or "")
            return (
                f'<c r="{col_let}{r_idx}" s="{style_idx}" t="inlineStr">'
                f"<is><t>{escaped}</t></is></c>"
            )

        def _cell_num(col_let: str, r_idx: int, val: float, style_idx: int) -> str:
            val_fmt = int(val) if float(val).is_integer() else round(float(val), 4)
            return f'<c r="{col_let}{r_idx}" s="{style_idx}"><v>{val_fmt}</v></c>'

        xml_rows: list[str] = []
        row_num = 1
        header_cells = "".join(
            _cell_inline_str(col_letters[c_i], row_num, h_text, 1)
            for c_i, h_text in enumerate(headers)
        )
        xml_rows.append(f'<row r="{row_num}" ht="22" customHeight="1">{header_cells}</row>')

        for mat_row, valid_lines in exportable_materials:
            row_num += 1
            mat_code = str(mat_row.get("requester_code") or mat_row.get("code") or "").strip()
            mat_name = str(mat_row.get("name") or "").strip()
            parent_cells = "".join(
                [
                    _cell_inline_str("A", row_num, mat_name, 2),
                    _cell_inline_str("B", row_num, mat_code, 3),
                    _cell_inline_str("C", row_num, "", 3),
                    _cell_inline_str("D", row_num, "", 3),
                    _cell_inline_str("E", row_num, "", 3),
                    _cell_inline_str("F", row_num, "", 3),
                    _cell_inline_str("G", row_num, "", 3),
                    _cell_inline_str("H", row_num, "", 3),
                ]
            )
            xml_rows.append(f'<row r="{row_num}" ht="20" customHeight="1">{parent_cells}</row>')

            for j_line in valid_lines:
                row_num += 1
                j_qty = float(j_line.get("quantity", 0.0))
                child_cells = "".join(
                    [
                        _cell_inline_str("A", row_num, "", 4),
                        _cell_inline_str("B", row_num, "", 5),
                        _cell_inline_str("C", row_num, str(j_line.get("serial_number") or ""), 5),
                        _cell_num("D", row_num, j_qty, 5)
                        if j_qty > 0
                        else _cell_inline_str("D", row_num, "", 5),
                        _cell_inline_str("E", row_num, str(j_line.get("protocol") or ""), 5),
                        _cell_inline_str("F", row_num, str(j_line.get("work_order_ref") or ""), 5),
                        _cell_inline_str("G", row_num, str(j_line.get("occurrence_type") or ""), 5),
                        _cell_inline_str("H", row_num, str(j_line.get("notes") or ""), 4),
                    ]
                )
                xml_rows.append(f'<row r="{row_num}" ht="19" customHeight="1">{child_cells}</row>')

            # Linha em branco separadora entre blocos de materiais (padrão OkSy)
            row_num += 1
            blank_cells = "".join(
                _cell_inline_str(c_let, row_num, "", 6 if c_let == "A" else 0)
                for c_let in col_letters
            )
            xml_rows.append(f'<row r="{row_num}">{blank_cells}</row>')

        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<cols>"
            '<col min="1" max="1" width="46" customWidth="1" style="6"/>'
            '<col min="2" max="2" width="18" customWidth="1"/>'
            '<col min="3" max="3" width="22" customWidth="1"/>'
            '<col min="4" max="4" width="12" customWidth="1"/>'
            '<col min="5" max="5" width="22" customWidth="1"/>'
            '<col min="6" max="6" width="20" customWidth="1"/>'
            '<col min="7" max="7" width="32" customWidth="1"/>'
            '<col min="8" max="8" width="52" customWidth="1"/>'
            "</cols>"
            f"<sheetData>{''.join(xml_rows)}</sheetData>"
            "</worksheet>"
        )

        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="3">'
            '<font><sz val="10"/><name val="Calibri"/></font>'
            '<font><b/><sz val="10"/><name val="Calibri"/></font>'
            '<font><b/><sz val="10"/><name val="Calibri"/></font>'
            "</fonts>"
            '<fills count="4">'
            '<fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF8CC63F"/><bgColor indexed="64"/></patternFill></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/><bgColor indexed="64"/></patternFill></fill>'
            "</fills>"
            '<borders count="2">'
            "<border><left/><right/><top/><bottom/><diagonal/></border>"
            '<border>'
            '<left style="thin"><color rgb="FFD9D9D9"/></left>'
            '<right style="thin"><color rgb="FFD9D9D9"/></right>'
            '<top style="thin"><color rgb="FFD9D9D9"/></top>'
            '<bottom style="thin"><color rgb="FFD9D9D9"/></bottom>'
            "<diagonal/>"
            "</border>"
            "</borders>"
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="7">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
            '<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
            '<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
            "</cellXfs>"
            "</styleSheet>"
        )

        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="JUSTIFICATIVAS" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>"
        )

        wb_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"
        )

        root_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        )

        content_types_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        )

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types_xml)
            zf.writestr("_rels/.rels", root_rels_xml)
            zf.writestr("xl/workbook.xml", workbook_xml)
            zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
            zf.writestr("xl/styles.xml", styles_xml)
            zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)

        filename = f"JUSTIFICATIVA_FALTAS_{inv_read.protocol}_{inv_read.depot_code or 'DEP'}.xlsx"
        return buf.getvalue(), filename

    async def delete_inventory(
        self, db: AsyncSession, workspace_id: uuid.UUID, inventory_id: uuid.UUID
    ) -> dict[str, str]:
        inv = (
            await db.execute(
                select(SuprimentosInventory).where(
                    SuprimentosInventory.id == inventory_id,
                    SuprimentosInventory.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not inv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Inventário não encontrado."
            )
        await db.delete(inv)
        await db.commit()
        return {"status": "deleted"}

    # =====================================================================
    # 10. Auditoria de Baixas RFO & Aplicações no App CRUD
    # =====================================================================
    async def create_rfo_check(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosRfoCheckCreate
    ) -> SuprimentosRfoCheckRead:
        count = (
            await db.execute(
                select(func.count(SuprimentosRfoCheck.id)).where(
                    SuprimentosRfoCheck.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        protocol = f"RFO-{int(count) + 1:05d}"

        rfo = SuprimentosRfoCheck(
            workspace_id=workspace_id,
            protocol=protocol,
            work_order_ref=payload.work_order_ref.strip().upper(),
            material_id=payload.material_id,
            depot_id=payload.depot_id,
            technician_person_id=payload.technician_person_id,
            department_id=payload.department_id,
            serial_number=payload.serial_number.strip().upper()
            if payload.serial_number
            else None,
            quantity_received=payload.quantity_received,
            quantity_applied=payload.quantity_applied,
            quantity_reconciled=payload.quantity_reconciled,
            situation=payload.situation,
            source_type=payload.source_type,
            check_date=payload.check_date or date.today(),
            notes=payload.notes,
        )
        db.add(rfo)
        if payload.depot_id and payload.quantity_applied > 0:
            await self._adjust_depot_balance(
                db,
                workspace_id,
                payload.material_id,
                payload.depot_id,
                applied_ram_delta=payload.quantity_applied,
            )
        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for r_read in boot.rfo_checks:
            if r_read.id == rfo.id:
                return r_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao ler registro RFO criado.",
        )

    async def update_rfo_check(
        self,
        db: AsyncSession,
        workspace_id: uuid.UUID,
        rfo_id: uuid.UUID,
        payload: SuprimentosRfoCheckUpdate,
    ) -> SuprimentosRfoCheckRead:
        rfo = (
            await db.execute(
                select(SuprimentosRfoCheck).where(
                    SuprimentosRfoCheck.id == rfo_id,
                    SuprimentosRfoCheck.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not rfo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Registro RFO não encontrado."
            )
        for field, val in payload.model_dump(exclude_unset=True).items():
            setattr(rfo, field, val)
        rfo.updated_at = datetime.now(UTC)
        await db.commit()
        boot = await self.get_bootstrap(db, workspace_id)
        for r_read in boot.rfo_checks:
            if r_read.id == rfo.id:
                return r_read
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao atualizar registro RFO.",
        )

    async def delete_rfo_check(
        self, db: AsyncSession, workspace_id: uuid.UUID, rfo_id: uuid.UUID
    ) -> dict[str, str]:
        rfo = (
            await db.execute(
                select(SuprimentosRfoCheck).where(
                    SuprimentosRfoCheck.id == rfo_id,
                    SuprimentosRfoCheck.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not rfo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Registro RFO não encontrado."
            )
        await db.delete(rfo)
        await db.commit()
        return {"status": "deleted"}


suprimentos_service = SuprimentosService()
