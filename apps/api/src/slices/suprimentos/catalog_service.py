from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.suprimentos.models import (
    SuprimentosDepartment,
    SuprimentosDepot,
    SuprimentosJustificationType,
    SuprimentosMaterial,
    SuprimentosOperationType,
    SuprimentosServiceItem,
    SuprimentosUnit,
)
from src.slices.suprimentos.schemas import (
    SuprimentosDepartmentCreate,
    SuprimentosDepartmentRead,
    SuprimentosDepartmentUpdate,
    SuprimentosDepotCreate,
    SuprimentosDepotRead,
    SuprimentosDepotUpdate,
    SuprimentosMaterialCreate,
    SuprimentosMaterialRead,
    SuprimentosMaterialUpdate,
    SuprimentosOperationTypeCreate,
    SuprimentosOperationTypeRead,
    SuprimentosOperationTypeUpdate,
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


class SuprimentosCatalogMixin:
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
            reference=payload.reference.strip() if payload.reference else None,
            gps_lat=payload.gps_lat.strip() if payload.gps_lat else None,
            gps_lng=payload.gps_lng.strip() if payload.gps_lng else None,
            ibge_code=payload.ibge_code.strip() if payload.ibge_code else None,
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
            if field in ("reference", "gps_lat", "gps_lng", "ibge_code") and isinstance(val, str):
                val = val.strip() or None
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
    # 6. Catálogo de Serviços CRUD (LPU)
    # =====================================================================
    async def _serialize_service(
        self, db: AsyncSession, workspace_id: uuid.UUID, srv: SuprimentosServiceItem
    ) -> SuprimentosServiceRead:
        res = SuprimentosServiceRead.model_validate(srv)
        if srv.unit_id is not None:
            unit_obj = (
                await db.execute(
                    select(SuprimentosUnit).where(
                        SuprimentosUnit.id == srv.unit_id,
                        SuprimentosUnit.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if unit_obj is not None:
                res.unit_symbol = unit_obj.symbol
                res.unit_name = unit_obj.name
        if srv.department_id is not None:
            dept_obj = (
                await db.execute(
                    select(SuprimentosDepartment).where(
                        SuprimentosDepartment.id == srv.department_id,
                        SuprimentosDepartment.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if dept_obj is not None:
                res.department_name = dept_obj.name
        if srv.requester_person_id is not None:
            req_person = (
                await db.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.id == srv.requester_person_id,
                        PessoasPerson.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if req_person is not None:
                res.requester_person_name = (
                    (req_person.profile_name or "").strip() or req_person.name
                )
        return res

    async def create_service(
        self, db: AsyncSession, workspace_id: uuid.UUID, payload: SuprimentosServiceCreate
    ) -> SuprimentosServiceRead:
        if payload.requester_person_id is not None:
            req_person = (
                await db.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.id == payload.requester_person_id,
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if req_person is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Solicitante não encontrado neste workspace.",
                )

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
        worker_price = payload.worker_price
        if worker_price is None and payload.unit_price is not None and payload.target_percent is not None:
            worker_price = round(float(payload.unit_price) * (float(payload.target_percent) / 100.0), 2)

        srv = SuprimentosServiceItem(
            workspace_id=workspace_id,
            code=code,
            name=payload.name.strip(),
            short_name=payload.short_name.strip() if payload.short_name else None,
            detail=payload.detail.strip() if payload.detail else None,
            unit_id=payload.unit_id,
            unit_label=payload.unit_label.strip() if payload.unit_label else None,
            department_id=payload.department_id,
            lpu_type_id=payload.lpu_type_id,
            unit_price=payload.unit_price,
            target_percent=payload.target_percent,
            worker_price=worker_price,
            requester_person_id=payload.requester_person_id,
            tax_code=payload.tax_code.strip() if payload.tax_code else None,
            is_active=payload.is_active,
            notes=payload.notes,
            legacy_id=payload.legacy_id,
            legacy_uuid=payload.legacy_uuid,
        )
        db.add(srv)
        await db.commit()
        await db.refresh(srv)
        return await self._serialize_service(db, workspace_id, srv)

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
        data = payload.model_dump(exclude_unset=True)
        if "requester_person_id" in data and data["requester_person_id"] is not None:
            req_person = (
                await db.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.id == data["requester_person_id"],
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if req_person is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Solicitante não encontrado neste workspace.",
                )

        if "code" in data and data["code"] is not None:
            data["code"] = data["code"].strip().upper()
        if "name" in data and data["name"] is not None:
            data["name"] = data["name"].strip()

        worker_price_explicit = "worker_price" in data and data["worker_price"] is not None
        for field, val in data.items():
            setattr(srv, field, val)

        if not worker_price_explicit and (
            ("unit_price" in data or "target_percent" in data)
            or ("worker_price" in data and data["worker_price"] is None)
        ):
            if srv.unit_price is not None and srv.target_percent is not None:
                srv.worker_price = round(
                    float(srv.unit_price) * (float(srv.target_percent) / 100.0), 2
                )

        srv.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(srv)
        return await self._serialize_service(db, workspace_id, srv)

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
