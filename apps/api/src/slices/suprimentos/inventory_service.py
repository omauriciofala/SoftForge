from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.suprimentos.models import (
    SuprimentosBalance,
    SuprimentosDepot,
    SuprimentosInventory,
    SuprimentosJustificationType,
    SuprimentosMaterial,
    SuprimentosSerial,
)
from src.slices.suprimentos.schemas import (
    SuprimentosInventoryCreate,
    SuprimentosInventoryRead,
    SuprimentosInventoryUpdateCount,
    SuprimentosInventoryUpdateJustifications,
    SuprimentosInventoryUpdateRequesterBalance,
    SuprimentosJustificationTypeCreate,
    SuprimentosJustificationTypeRead,
    SuprimentosJustificationTypeUpdate,
)
from src.slices.suprimentos.xlsx_exporter import build_inventory_justifications_xlsx

if TYPE_CHECKING:
    from src.slices.suprimentos.schemas import SuprimentosBootstrapResponse


class SuprimentosInventoryMixin:
    if TYPE_CHECKING:

        async def ensure_seed(self, db: AsyncSession, workspace_id: uuid.UUID) -> None: ...

        async def get_bootstrap(
            self, db: AsyncSession, workspace_id: uuid.UUID
        ) -> SuprimentosBootstrapResponse: ...

        def _resolve_depot_requester_info(
            self,
            depot_id: uuid.UUID,
            depot_map: dict[uuid.UUID, SuprimentosDepot],
            person_map: dict[uuid.UUID, PessoasPerson],
        ) -> tuple[uuid.UUID | None, str | None]: ...

        def _resolve_material_requester_code(
            self,
            material: SuprimentosMaterial | None,
            depot_id: uuid.UUID,
            depot_map: dict[uuid.UUID, SuprimentosDepot],
            person_map: dict[uuid.UUID, PessoasPerson],
            strict_for_depot_requester: bool = False,
        ) -> str: ...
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

        return build_inventory_justifications_xlsx(inv_read, exportable_materials)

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
