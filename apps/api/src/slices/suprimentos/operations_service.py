from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.suprimentos.models import (
    SuprimentosBalance,
    SuprimentosDepot,
    SuprimentosOperation,
    SuprimentosOperationItem,
    SuprimentosRfoCheck,
    SuprimentosSerial,
)
from src.slices.suprimentos.schemas import (
    SuprimentosOperationCreate,
    SuprimentosOperationRead,
    SuprimentosRfoCheckCreate,
    SuprimentosRfoCheckRead,
    SuprimentosRfoCheckUpdate,
    SuprimentosSerialCreate,
    SuprimentosSerialRead,
    SuprimentosSerialUpdate,
)

if TYPE_CHECKING:
    from src.slices.suprimentos.schemas import SuprimentosBootstrapResponse


class SuprimentosOperationsMixin:
    if TYPE_CHECKING:

        async def get_bootstrap(
            self, db: AsyncSession, workspace_id: uuid.UUID
        ) -> SuprimentosBootstrapResponse: ...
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
