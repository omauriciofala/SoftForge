from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.suprimentos.catalog_service import (
    DEFAULT_DEPARTMENTS,
    DEFAULT_JUSTIFICATION_TYPES,
    DEFAULT_OPERATION_TYPES,
    DEFAULT_UNITS,
    SuprimentosCatalogMixin,
)
from src.slices.suprimentos.inventory_service import SuprimentosInventoryMixin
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
    SuprimentosRfoCheckFollowup,
    SuprimentosSerial,
    SuprimentosServiceItem,
    SuprimentosUnit,
)
from src.slices.suprimentos.operations_service import SuprimentosOperationsMixin
from src.slices.suprimentos.schemas import (
    SuprimentosBalanceRowRead,
    SuprimentosBootstrapResponse,
    SuprimentosDepartmentRead,
    SuprimentosDepotBalanceItem,
    SuprimentosDepotRead,
    SuprimentosInventoryRead,
    SuprimentosJustificationTypeRead,
    SuprimentosMaterialRead,
    SuprimentosOperationItemRead,
    SuprimentosOperationRead,
    SuprimentosOperationTypeRead,
    SuprimentosOverviewKPIs,
    SuprimentosPersonOption,
    SuprimentosRefOption,
    SuprimentosRfoCheckFollowupRead,
    SuprimentosRfoCheckRead,
    SuprimentosSerialRead,
    SuprimentosServiceRead,
    SuprimentosUnitRead,
)

__all__ = [
    "DEFAULT_DEPARTMENTS",
    "DEFAULT_JUSTIFICATION_TYPES",
    "DEFAULT_OPERATION_TYPES",
    "DEFAULT_UNITS",
    "SuprimentosService",
    "suprimentos_service",
]


class SuprimentosService(
    SuprimentosCatalogMixin,
    SuprimentosOperationsMixin,
    SuprimentosInventoryMixin,
):
    @staticmethod
    def _person_display_name(person: PessoasPerson | None) -> str | None:
        if person is None:
            return None
        return (person.profile_name or "").strip() or person.name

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
        rfo_followups = list(
            (
                await db.execute(
                    select(SuprimentosRfoCheckFollowup)
                    .where(SuprimentosRfoCheckFollowup.workspace_id == workspace_id)
                    .order_by(
                        SuprimentosRfoCheckFollowup.followup_date.asc(),
                        SuprimentosRfoCheckFollowup.created_at.asc(),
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
                reference=d.reference,
                gps_lat=d.gps_lat,
                gps_lng=d.gps_lng,
                ibge_code=d.ibge_code,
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
                detail=s.detail,
                unit_id=s.unit_id,
                unit_label=s.unit_label,
                unit_symbol=unit_map[s.unit_id].symbol if s.unit_id in unit_map else "SV",
                unit_name=unit_map[s.unit_id].name if s.unit_id in unit_map else "Serviço",
                department_id=s.department_id,
                department_name=dept_map[s.department_id].name
                if s.department_id in dept_map
                else None,
                lpu_type_id=s.lpu_type_id,
                unit_price=s.unit_price,
                target_percent=s.target_percent,
                worker_price=s.worker_price,
                requester_person_id=s.requester_person_id,
                requester_person_name=(
                    (person_map[s.requester_person_id].profile_name or "").strip()
                    or person_map[s.requester_person_id].name
                )
                if s.requester_person_id in person_map
                else None,
                tax_code=s.tax_code,
                is_active=s.is_active,
                notes=s.notes,
                legacy_id=s.legacy_id,
                legacy_uuid=s.legacy_uuid,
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
                nf_number=op.nf_number,
                nf_date=op.nf_date,
                ptr_number=op.ptr_number,
                int_number=op.int_number,
                protocol_atrix=op.protocol_atrix,
                receipt_date=op.receipt_date,
                driver_person_id=op.driver_person_id,
                driver_person_name=self._person_display_name(
                    person_map.get(op.driver_person_id) if op.driver_person_id else None
                ),
                driver_description=op.driver_description,
                receiver_person_id=op.receiver_person_id,
                receiver_person_name=self._person_display_name(
                    person_map.get(op.receiver_person_id) if op.receiver_person_id else None
                ),
                receiver_description=op.receiver_description,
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

        def _rfo_unit_symbol(material_id: uuid.UUID) -> str:
            mat_item = mat_map.get(material_id)
            if mat_item is not None and mat_item.unit_id is not None and mat_item.unit_id in unit_map:
                return unit_map[mat_item.unit_id].symbol
            return "UN"

        followups_by_rfo: dict[uuid.UUID, list[SuprimentosRfoCheckFollowupRead]] = {}
        for fu in rfo_followups:
            followups_by_rfo.setdefault(fu.rfo_check_id, []).append(
                SuprimentosRfoCheckFollowupRead.model_validate(fu)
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
                unit_symbol=_rfo_unit_symbol(r.material_id),
                depot_id=r.depot_id,
                depot_name=depot_map[r.depot_id].name if r.depot_id in depot_map else None,
                technician_person_id=r.technician_person_id,
                technician_person_name=self._person_display_name(
                    person_map.get(r.technician_person_id) if r.technician_person_id else None
                ),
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
                docnum=r.docnum,
                discharged_at=r.discharged_at,
                notes=r.notes,
                followups_count=len(followups_by_rfo.get(r.id, [])),
                followups=followups_by_rfo.get(r.id, []),
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rfo_checks
        ]

        persons_options = [
            SuprimentosPersonOption(
                id=p.id,
                code=p.code,
                name=(p.profile_name or "").strip() or p.name,
                person_type=p.person_type,
                is_supplier=p.is_supplier,
                is_employee=p.is_employee or p.is_outsourced or p.is_driver,
                is_requester=p.is_requester or p.is_customer,
            )
            for p in persons
        ]
        requesters_options = [
            SuprimentosRefOption(
                id=p.id,
                name=(p.profile_name or "").strip() or p.name,
                subtitle=(
                    p.name
                    if ((p.profile_name or "").strip() and (p.profile_name or "").strip() != p.name)
                    else p.doc_num
                ),
                is_customer=bool(p.is_customer),
                is_requester=bool(p.is_requester),
            )
            for p in persons
            if p.is_requester or p.is_customer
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
            requesters=requesters_options,
        )


suprimentos_service = SuprimentosService()
