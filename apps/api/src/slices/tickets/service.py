from __future__ import annotations

import secrets
import string
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StorageFileModuleLink, StoredFile
from src.slices.suprimentos.models import (
    SuprimentosDepot,
    SuprimentosMaterial,
    SuprimentosRfoCheck,
    SuprimentosServiceItem,
)
from src.slices.tickets.models import (
    TicketsAppliedService,
    TicketsBackofficeTask,
    TicketsCategory,
    TicketsChannel,
    TicketsEvidenceClassification,
    TicketsFieldOccur,
    TicketsItem,
    TicketsPopPoint,
    TicketsSegment,
    TicketsStatusConfig,
    TicketsTaskTemplate,
    TicketsTimelineEvent,
)
from src.slices.tickets.rdo_service import load_timeline_attachment_tiers, serialize_timeline_event
from src.slices.tickets.schemas import (
    TicketsBackofficeTaskCreate,
    TicketsBackofficeTaskRead,
    TicketsBackofficeTaskUpdate,
    TicketsBootstrapResponse,
    TicketsCategoryCreate,
    TicketsCategoryRead,
    TicketsCategoryUpdate,
    TicketsChannelCreate,
    TicketsChannelRead,
    TicketsChannelUpdate,
    TicketsEvidenceClassificationRead,
    TicketsFieldOccurApplyMaterial,
    TicketsFieldOccurCreate,
    TicketsFieldOccurRead,
    TicketsFieldOccurUpdate,
    TicketsItemCreate,
    TicketsItemRead,
    TicketsItemUpdate,
    TicketsKpisSummary,
    TicketsOfsImportPayload,
    TicketsRefOption,
    TicketsSegmentCreate,
    TicketsSegmentRead,
    TicketsSegmentUpdate,
    TicketsStatusConfigCreate,
    TicketsStatusConfigRead,
    TicketsStatusConfigUpdate,
    TicketsTaskTemplateCreate,
    TicketsTaskTemplateRead,
    TicketsTaskTemplateUpdate,
    TicketsTimelineEventCreate,
    TicketsTimelineEventRead,
)

_ACCESS_CODE_ALPHABET = string.ascii_uppercase + string.digits


# O ano do protocolo vira à meia-noite do Brasil, não à do UTC (21h de 31/12).
_PROTOCOL_TZ = ZoneInfo("America/Sao_Paulo")


def _utcnow() -> datetime:
    return datetime.now(UTC)


DEFAULT_CATEGORIES = [
    ("BACKBONE", "Backbone / Transporte DWDM", "Enlaces troncais ópticos entre POPs e rotas intermunicipais"),
    ("B2B", "B2B Corporativo / Dedicado", "Clientes corporativos com SLA prioritário"),
    ("B2C", "Residencial / PME B2C", "Atendimento de assinantes banda larga e voz"),
    ("FTTH", "FTTH / GPON / CTO", "Rede óptica de acesso, caixas CTO/CDO e splitters"),
    ("POP", "Infraestrutura de POP & Energia", "Retificadoras, bancos de baterias, climatização e geradores"),
    ("P2P", "Enlace Ponto-a-Ponto / Rádio", "Enlaces dedicados L2 e rádios digitais licenciados"),
]

DEFAULT_SEGMENTS = [
    ("SEG-B2B", "Corporativo B2B / Link Dedicado", "B2B", 4, "Clientes corporativos com SLA prioritário de 4h"),
    ("SEG-BACKBONE", "Backbone Óptico / DWDM", "BACKBONE", 4, "Enlaces troncais entre POPs e rotas intermunicipais"),
    ("SEG-FTTH", "Acesso FTTH / GPON", "FTTH", 12, "Rede óptica de acesso e caixas CTO/ CDO"),
    ("SEG-POP", "Infraestrutura POP & Energia", "POP", 6, "Retificadoras, bancos de baterias, climatização e geradores"),
    ("SEG-B2C", "Residencial / PME B2C", "B2C", 24, "Atendimento de assinantes banda larga e voz"),
    ("SEG-P2P", "Enlace Ponto-a-Ponto / Rádio", "P2P", 8, "Enlaces dedicados L2 e rádios digitais licenciados"),
]

DEFAULT_CHANNELS = [
    ("CH-NOC", "Monitoramento NOC / Zabbix", 4, "Abertura proativa por alarme de gerência de rede"),
    ("CH-WHATSAPP", "WhatsApp / Omnichannel", 8, "Solicitação recebida via central Conversa"),
    ("CH-PORTAL", "Portal do Cliente / Web", 12, "Abertura direta pelo painel do assinante/parceiro"),
    ("CH-0800", "Central Telefônica / 0800", 8, "Atendimento receptivo de suporte técnico"),
    ("CH-OFS", "Importação em Lote OFS", 8, "Carga automatizada de ordens da operadora"),
]

DEFAULT_STATUS_CONFIGS = [
    # Chamados (TICKET)
    ("TICKET", "TCK-OPEN", "Aberto", "OPEN", "blue", False, 1),
    ("TICKET", "TCK-PROG", "Em Atendimento", "IN_PROGRESS", "amber", False, 2),
    ("TICKET", "TCK-FIELD", "Em Campo (Acionado)", "WAITING_FIELD", "purple", False, 3),
    ("TICKET", "TCK-RES", "Resolvido", "RESOLVED", "emerald", False, 4),
    ("TICKET", "TCK-CLOSED", "Encerrado", "CLOSED", "slate", True, 5),
    ("TICKET", "TCK-CANC", "Cancelado", "CANCELLED", "rose", True, 6),
    # Acionamentos de Campo (FIELD_OCCUR)
    ("FIELD_OCCUR", "FSM-MOB", "Mobilizado", "MOBILIZED", "blue", False, 1),
    ("FIELD_OCCUR", "FSM-DISP", "Em Deslocamento", "DISPLACED", "amber", False, 2),
    ("FIELD_OCCUR", "FSM-RES", "Em Resolução no Local", "RESOLVING", "purple", False, 3),
    ("FIELD_OCCUR", "FSM-DONE", "Concluído em Campo", "CLOSED", "emerald", True, 4),
    ("FIELD_OCCUR", "FSM-CANC", "Cancelado", "CANCELLED", "rose", True, 5),
    # Tarefas de BackOffice (TASK)
    ("TASK", "TSK-OPEN", "Aberta", "OPEN", "blue", False, 1),
    ("TASK", "TSK-PROG", "Em Andamento", "IN_PROGRESS", "amber", False, 2),
    ("TASK", "TSK-DONE", "Concluída", "COMPLETED", "emerald", True, 3),
]

DEFAULT_TASK_TEMPLATES = [
    (
        "TPL-OTDR",
        "Validação de Curva OTDR e Certificação de Enlace",
        "ENGENHARIA",
        "HIGH",
        45,
        "Analisar os trechos de atenuação no refletômetro óptico, validar fusões abaixo de 0.15dB e anexar laudo RFO no chamado.",
        ["Conferir distância total do enlace (km)", "Validar perda por emenda (< 0.15 dB)", "Anexar arquivo .SOR / PDF no chamado"],
    ),
    (
        "TPL-CGR",
        "Auditoria de Fechamento RFO e Consumo de Materiais",
        "BACKOFFICE",
        "NORMAL",
        30,
        "Conferir fotos antes/depois enviadas pelo técnico de campo, validar metragem de cabo/CEO utilizada e liberar encerramento junto à operadora.",
        ["Verificar coordenadas GPS nas fotos", "Conferir baixa de materiais no Suprimentos", "Registrar protocolo de encerramento"],
    ),
    (
        "TPL-ATIV",
        "Configuração Lógica L2/L3 e Teste RFC2544",
        "NOC",
        "HIGH",
        60,
        "Provisionar VLAN de serviço no switch/OLT do POP A/B, validar níveis de potência RX/TX e executar bateria de testes de throughput.",
        ["Provisionar VLAN e QoS", "Aferir nível óptico RX (-18 a -24 dBm)", "Coletar evidência de ping e throughput"],
    ),
    (
        "TPL-ENERGIA",
        "Vistoria Preventiva de Quadro AC/DC e Banco de Baterias",
        "INFRA",
        "NORMAL",
        90,
        "Inspecionar tensão de flutuação das retificadoras, autonomia estimada do banco estacionário e teste de transferência do GMG.",
        ["Medir tensão individual dos monoblocos", "Testar disjuntores e DPS", "Limpar filtros de ar-condicionado do POP"],
    ),
]


async def ensure_tickets_seed(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Garante apenas os cadastros auxiliares básicos (Categorias, Segmentos, Canais, Status e Templates) para o Workspace."""
    changed = False

    cat_existing = (
        await db.execute(
            select(TicketsCategory).where(TicketsCategory.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    if not cat_existing:
        seeded_codes: set[str] = set()
        for code, name, desc in DEFAULT_CATEGORIES:
            norm = code.strip().upper()
            db.add(
                TicketsCategory(
                    workspace_id=workspace_id,
                    code=norm,
                    name=name,
                    description=desc,
                    is_active=True,
                )
            )
            seeded_codes.add(norm)

        existing_seg_cats = (
            await db.execute(
                select(TicketsSegment.category_type).where(TicketsSegment.workspace_id == workspace_id)
            )
        ).scalars().all()
        for raw_cat in existing_seg_cats:
            norm = (raw_cat or "").strip().upper()
            if norm and norm not in seeded_codes:
                db.add(
                    TicketsCategory(
                        workspace_id=workspace_id,
                        code=norm,
                        name=norm,
                        description="Categoria migrada de segmento existente",
                        is_active=True,
                    )
                )
                seeded_codes.add(norm)
        changed = True

    seg_existing = (
        await db.execute(
            select(TicketsSegment).where(TicketsSegment.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    if not seg_existing:
        for code, name, cat, sla, desc in DEFAULT_SEGMENTS:
            s = TicketsSegment(
                workspace_id=workspace_id,
                code=code,
                name=name,
                category_type=cat,
                sla_hours=sla,
                is_active=True,
                description=desc,
            )
            db.add(s)
        changed = True

    ch_existing = (
        await db.execute(
            select(TicketsChannel).where(TicketsChannel.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    if not ch_existing:
        for code, name, sla, desc in DEFAULT_CHANNELS:
            c = TicketsChannel(
                workspace_id=workspace_id,
                code=code,
                name=name,
                default_sla_hours=sla,
                is_active=True,
                description=desc,
            )
            db.add(c)
        changed = True

    st_existing = (
        await db.execute(
            select(TicketsStatusConfig).where(TicketsStatusConfig.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()
    if not st_existing:
        for scope, code, name, stage_key, color, is_final, order in DEFAULT_STATUS_CONFIGS:
            db.add(
                TicketsStatusConfig(
                    workspace_id=workspace_id,
                    scope=scope,
                    code=code,
                    name=name,
                    stage_key=stage_key,
                    color_tone=color,
                    is_final=is_final,
                    is_active=True,
                    sort_order=order,
                )
            )
        changed = True

    tpl_existing = (
        await db.execute(
            select(TicketsTaskTemplate).where(TicketsTaskTemplate.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    if not tpl_existing:
        for code, title, cat, prio, mins, prompt, checklist in DEFAULT_TASK_TEMPLATES:
            t = TicketsTaskTemplate(
                workspace_id=workspace_id,
                code=code,
                title=title,
                category=cat,
                default_priority=prio,
                estimated_minutes=mins,
                prompt_instructions=prompt,
                checklist_items=checklist,
                is_active=True,
            )
            db.add(t)
        changed = True

    if changed:
        await db.commit()


async def get_tickets_bootstrap(
    db: AsyncSession, workspace_id: uuid.UUID
) -> TicketsBootstrapResponse:
    await ensure_tickets_seed(db, workspace_id)

    categories = (
        await db.execute(
            select(TicketsCategory)
            .where(TicketsCategory.workspace_id == workspace_id)
            .order_by(TicketsCategory.code)
        )
    ).scalars().all()

    segments = (
        await db.execute(
            select(TicketsSegment)
            .where(TicketsSegment.workspace_id == workspace_id)
            .order_by(TicketsSegment.code)
        )
    ).scalars().all()
    seg_map = {s.id: s.name for s in segments}

    channels = (
        await db.execute(
            select(TicketsChannel)
            .where(TicketsChannel.workspace_id == workspace_id)
            .order_by(TicketsChannel.code)
        )
    ).scalars().all()
    ch_map = {c.id: c.name for c in channels}

    status_configs = (
        await db.execute(
            select(TicketsStatusConfig)
            .where(TicketsStatusConfig.workspace_id == workspace_id)
            .order_by(TicketsStatusConfig.scope, TicketsStatusConfig.sort_order)
        )
    ).scalars().all()

    task_templates = (
        await db.execute(
            select(TicketsTaskTemplate)
            .where(TicketsTaskTemplate.workspace_id == workspace_id)
            .order_by(TicketsTaskTemplate.code)
        )
    ).scalars().all()
    tpl_map = {t.id: t.title for t in task_templates}

    persons = (
        await db.execute(
            select(PessoasPerson)
            .where(PessoasPerson.workspace_id == workspace_id, PessoasPerson.is_trashed == False)  # noqa: E712
            .order_by(PessoasPerson.name)
        )
    ).scalars().all()
    person_map = {p.id: ((p.profile_name or "").strip() or p.name) for p in persons}

    depots = (
        await db.execute(
            select(SuprimentosDepot)
            .where(SuprimentosDepot.workspace_id == workspace_id)
            .order_by(SuprimentosDepot.code)
        )
    ).scalars().all()
    depot_map = {d.id: f"{d.code} — {d.name}" for d in depots}
    depot_by_id = {d.id: d for d in depots}

    def _resolve_depot_requester_id(depot: SuprimentosDepot) -> uuid.UUID | None:
        visited: set[uuid.UUID] = set()
        curr: SuprimentosDepot | None = depot
        while curr is not None and curr.id not in visited:
            visited.add(curr.id)
            if curr.requester_person_id is not None:
                return curr.requester_person_id
            curr = depot_by_id.get(curr.parent_id) if curr.parent_id else None
        return None

    materials = (
        await db.execute(
            select(SuprimentosMaterial)
            .where(SuprimentosMaterial.workspace_id == workspace_id)
            .order_by(SuprimentosMaterial.name)
        )
    ).scalars().all()

    evidence_classifications = (
        await db.execute(
            select(TicketsEvidenceClassification)
            .where(TicketsEvidenceClassification.workspace_id == workspace_id)
            .order_by(
                TicketsEvidenceClassification.sort_order.asc(),
                TicketsEvidenceClassification.name.asc(),
            )
        )
    ).scalars().all()
    ec_map = {ec.id: ec for ec in evidence_classifications}

    pop_points = (
        await db.execute(
            select(TicketsPopPoint)
            .where(TicketsPopPoint.workspace_id == workspace_id)
            .order_by(TicketsPopPoint.name.asc())
        )
    ).scalars().all()
    point_map = {pt.id: pt.name for pt in pop_points}

    lpu_services = (
        await db.execute(
            select(SuprimentosServiceItem)
            .where(SuprimentosServiceItem.workspace_id == workspace_id)
            .order_by(SuprimentosServiceItem.code.asc(), SuprimentosServiceItem.name.asc())
        )
    ).scalars().all()

    tickets_rows = (
        await db.execute(
            select(TicketsItem)
            .where(TicketsItem.workspace_id == workspace_id)
            .order_by(TicketsItem.created_at.desc())
        )
    ).scalars().all()
    ticket_proto_map = {t.id: t.protocol for t in tickets_rows}

    timeline_rows = (
        await db.execute(
            select(TicketsTimelineEvent)
            .where(TicketsTimelineEvent.workspace_id == workspace_id)
            .order_by(TicketsTimelineEvent.created_at.desc())
        )
    ).scalars().all()
    timeline_by_ticket: dict[uuid.UUID, list[TicketsTimelineEventRead]] = {}
    timeline_by_occur: dict[uuid.UUID, list[TicketsTimelineEventRead]] = {}
    timeline_by_task: dict[uuid.UUID, list[TicketsTimelineEventRead]] = {}
    tier_map = await load_timeline_attachment_tiers(db, workspace_id, timeline_rows)
    for ev in timeline_rows:
        ev_read = serialize_timeline_event(ev, ec_map, tier_map=tier_map)
        if ev.ticket_id is not None:
            timeline_by_ticket.setdefault(ev.ticket_id, []).append(ev_read)
        if ev.field_occur_id is not None:
            timeline_by_occur.setdefault(ev.field_occur_id, []).append(ev_read)
        if ev.task_id is not None:
            timeline_by_task.setdefault(ev.task_id, []).append(ev_read)

    applied_services_rows = (
        await db.execute(
            select(TicketsAppliedService).where(
                TicketsAppliedService.workspace_id == workspace_id
            )
        )
    ).scalars().all()
    svc_count_by_ticket: dict[uuid.UUID, int] = {}
    svc_company_by_ticket: dict[uuid.UUID, float] = {}
    svc_worker_by_ticket: dict[uuid.UUID, float] = {}
    for svc in applied_services_rows:
        svc_count_by_ticket[svc.ticket_id] = svc_count_by_ticket.get(svc.ticket_id, 0) + 1
        svc_company_by_ticket[svc.ticket_id] = round(
            svc_company_by_ticket.get(svc.ticket_id, 0.0)
            + float(svc.quantity) * float(svc.company_price),
            2,
        )
        if svc.add_worker:
            svc_worker_by_ticket[svc.ticket_id] = round(
                svc_worker_by_ticket.get(svc.ticket_id, 0.0)
                + float(svc.quantity) * float(svc.worker_price),
                2,
            )

    attachments_rows = (
        await db.execute(
            select(StorageFileModuleLink.context_id, func.count(StorageFileModuleLink.id))
            .join(StoredFile, StoredFile.id == StorageFileModuleLink.file_id)
            .where(
                StorageFileModuleLink.workspace_id == workspace_id,
                StorageFileModuleLink.module_key == "tickets",
                StoredFile.is_trashed.is_(False),
            )
            .group_by(StorageFileModuleLink.context_id)
        )
    ).all()
    attachments_count_by_ctx: dict[str, int] = {
        str(ctx_id): int(cnt) for ctx_id, cnt in attachments_rows if ctx_id
    }

    tasks_rows = (
        await db.execute(
            select(TicketsBackofficeTask)
            .where(TicketsBackofficeTask.workspace_id == workspace_id)
            .order_by(TicketsBackofficeTask.created_at.desc())
        )
    ).scalars().all()

    occurs_rows = (
        await db.execute(
            select(TicketsFieldOccur)
            .where(TicketsFieldOccur.workspace_id == workspace_id)
            .order_by(TicketsFieldOccur.created_at.desc())
        )
    ).scalars().all()

    occurs_count_by_ticket: dict[uuid.UUID, int] = {}
    for oc in occurs_rows:
        if oc.ticket_id:
            occurs_count_by_ticket[oc.ticket_id] = occurs_count_by_ticket.get(oc.ticket_id, 0) + 1

    tasks_count_by_ticket: dict[uuid.UUID, int] = {}
    for tk in tasks_rows:
        if tk.ticket_id:
            tasks_count_by_ticket[tk.ticket_id] = tasks_count_by_ticket.get(tk.ticket_id, 0) + 1

    tickets_out: list[TicketsItemRead] = []
    for t in tickets_rows:
        tickets_out.append(
            TicketsItemRead(
                id=t.id,
                workspace_id=t.workspace_id,
                protocol=t.protocol,
                access_code=t.access_code,
                title=t.title,
                description=t.description,
                status=t.status,
                priority=t.priority,
                segment_id=t.segment_id,
                segment_name=seg_map.get(t.segment_id) if t.segment_id else None,
                channel_id=t.channel_id,
                channel_name=ch_map.get(t.channel_id) if t.channel_id else None,
                customer_person_id=t.customer_person_id,
                customer_name=person_map.get(t.customer_person_id) if t.customer_person_id else None,
                requester_person_id=t.requester_person_id,
                requester_name=person_map.get(t.requester_person_id) if t.requester_person_id else None,
                assigned_person_id=t.assigned_person_id,
                assigned_name=person_map.get(t.assigned_person_id) if t.assigned_person_id else None,
                pop_a_point_id=t.pop_a_point_id,
                pop_a_point_name=point_map.get(t.pop_a_point_id) if t.pop_a_point_id else None,
                pop_b_point_id=t.pop_b_point_id,
                pop_b_point_name=point_map.get(t.pop_b_point_id) if t.pop_b_point_id else None,
                city=t.city,
                state=t.state,
                address=t.address,
                gps_lat=t.gps_lat,
                gps_lng=t.gps_lng,
                facility_type=t.facility_type,
                equipment_label=t.equipment_label,
                interface_label=t.interface_label,
                rfo_reason=t.rfo_reason,
                rfo_cause=t.rfo_cause,
                rfo_tasks=t.rfo_tasks,
                rfo_date_start=t.rfo_date_start,
                rfo_date_end=t.rfo_date_end,
                rfo_date_validated=t.rfo_date_validated,
                closing_description=t.closing_description,
                external_protocols=t.external_protocols or {},
                sla_due_at=t.sla_due_at,
                closed_at=t.closed_at,
                created_by_name=t.created_by_name,
                notes=t.notes,
                legacy_id=t.legacy_id,
                legacy_uuid=t.legacy_uuid,
                occurs_count=occurs_count_by_ticket.get(t.id, 0),
                tasks_count=tasks_count_by_ticket.get(t.id, 0),
                applied_services_count=svc_count_by_ticket.get(t.id, 0),
                applied_services_total_company=svc_company_by_ticket.get(t.id, 0.0),
                applied_services_total_worker=svc_worker_by_ticket.get(t.id, 0.0),
                attachments_count=attachments_count_by_ctx.get(str(t.id), 0),
                timeline=timeline_by_ticket.get(t.id, []),
                created_at=t.created_at,
                updated_at=t.updated_at,
            )
        )

    tasks_out: list[TicketsBackofficeTaskRead] = []
    for tk in tasks_rows:
        tasks_out.append(
            TicketsBackofficeTaskRead(
                id=tk.id,
                workspace_id=tk.workspace_id,
                protocol=tk.protocol,
                ticket_id=tk.ticket_id,
                ticket_protocol=ticket_proto_map.get(tk.ticket_id) if tk.ticket_id else None,
                template_id=tk.template_id,
                template_title=tpl_map.get(tk.template_id) if tk.template_id else None,
                title=tk.title,
                description=tk.description,
                prompt_text=tk.prompt_text,
                status=tk.status,
                priority=tk.priority,
                assigned_person_id=tk.assigned_person_id,
                assigned_name=person_map.get(tk.assigned_person_id) if tk.assigned_person_id else None,
                requester_person_id=tk.requester_person_id,
                requester_name=person_map.get(tk.requester_person_id) if tk.requester_person_id else None,
                due_date=tk.due_date,
                completed_at=tk.completed_at,
                notes=tk.notes,
                legacy_id=tk.legacy_id,
                legacy_uuid=tk.legacy_uuid,
                timeline=timeline_by_task.get(tk.id, []),
                created_at=tk.created_at,
                updated_at=tk.updated_at,
            )
        )

    occurs_out: list[TicketsFieldOccurRead] = []
    for oc in occurs_rows:
        occurs_out.append(
            TicketsFieldOccurRead(
                id=oc.id,
                workspace_id=oc.workspace_id,
                protocol=oc.protocol,
                access_code=oc.access_code,
                ticket_id=oc.ticket_id,
                ticket_protocol=ticket_proto_map.get(oc.ticket_id) if oc.ticket_id else None,
                title=oc.title,
                description=oc.description,
                stage=oc.stage,
                priority=oc.priority,
                technician_person_id=oc.technician_person_id,
                technician_name=person_map.get(oc.technician_person_id) if oc.technician_person_id else None,
                depot_id=oc.depot_id,
                depot_name=depot_map.get(oc.depot_id) if oc.depot_id else None,
                segment_id=oc.segment_id,
                segment_name=seg_map.get(oc.segment_id) if oc.segment_id else None,
                city=oc.city,
                state=oc.state,
                address=oc.address,
                is_fast_dispatch=oc.is_fast_dispatch,
                mobilized_at=oc.mobilized_at,
                displaced_at=oc.displaced_at,
                arrived_at=oc.arrived_at,
                closed_at=oc.closed_at,
                cancel_reason=oc.cancel_reason,
                applied_materials=oc.applied_materials or [],
                worker_allocations=oc.worker_allocations or [],
                rfo_summary=oc.rfo_summary,
                legacy_id=oc.legacy_id,
                legacy_uuid=oc.legacy_uuid,
                timeline=timeline_by_occur.get(oc.id, []),
                created_at=oc.created_at,
                updated_at=oc.updated_at,
            )
        )

    kpis = TicketsKpisSummary(
        tickets_total=len(tickets_rows),
        tickets_open=sum(1 for t in tickets_rows if t.status == "OPEN"),
        tickets_in_progress=sum(
            1 for t in tickets_rows if t.status in ("IN_PROGRESS", "WAITING_FIELD")
        ),
        tickets_closed=sum(
            1 for t in tickets_rows if t.status in ("RESOLVED", "CLOSED", "CANCELLED")
        ),
        tickets_critical=sum(
            1
            for t in tickets_rows
            if t.priority == "CRITICAL" and t.status not in ("RESOLVED", "CLOSED", "CANCELLED")
        ),
        tasks_total=len(tasks_rows),
        tasks_open=sum(1 for tk in tasks_rows if tk.status == "OPEN"),
        tasks_in_progress=sum(1 for tk in tasks_rows if tk.status == "IN_PROGRESS"),
        tasks_completed=sum(1 for tk in tasks_rows if tk.status == "COMPLETED"),
        occurs_total=len(occurs_rows),
        occurs_mobilized=sum(1 for oc in occurs_rows if oc.stage == "MOBILIZED"),
        occurs_displaced=sum(1 for oc in occurs_rows if oc.stage == "DISPLACED"),
        occurs_resolving=sum(1 for oc in occurs_rows if oc.stage == "RESOLVING"),
        occurs_closed=sum(1 for oc in occurs_rows if oc.stage == "CLOSED"),
    )

    lpu_options: list[TicketsRefOption] = []
    for srv in lpu_services:
        comp_price = float(srv.unit_price or 0.0)
        wrk_price = (
            float(srv.worker_price)
            if srv.worker_price is not None
            else round(comp_price * (float(srv.target_percent or 0.0) / 100.0), 2)
        )
        lpu_options.append(
            TicketsRefOption(
                id=srv.id,
                name=f"{srv.code} — {srv.name}" if srv.code else srv.name,
                subtitle=f"Empresa: R$ {comp_price:.2f} | Técnico: R$ {wrk_price:.2f}",
                requester_person_id=srv.requester_person_id,
                extra={
                    "code": srv.code,
                    "unit_price": comp_price,
                    "worker_price": wrk_price,
                },
            )
        )

    return TicketsBootstrapResponse(
        kpis=kpis,
        categories=[TicketsCategoryRead.model_validate(cat) for cat in categories],
        segments=[TicketsSegmentRead.model_validate(s) for s in segments],
        channels=[TicketsChannelRead.model_validate(c) for c in channels],
        status_configs=[TicketsStatusConfigRead.model_validate(st) for st in status_configs],
        task_templates=[TicketsTaskTemplateRead.model_validate(tp) for tp in task_templates],
        evidence_classifications=[
            TicketsEvidenceClassificationRead.model_validate(ec) for ec in evidence_classifications
        ],
        tickets=tickets_out,
        tasks=tasks_out,
        field_occurs=occurs_out,
        persons=[
            TicketsRefOption(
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
        ],
        depots=[
            TicketsRefOption(
                id=d.id,
                name=f"{d.code} — {d.name}" if d.code else d.name,
                subtitle=d.city,
                requester_person_id=_resolve_depot_requester_id(d),
            )
            for d in depots
        ],
        materials=[
            TicketsRefOption(id=m.id, name=f"{m.code} — {m.name}", subtitle=m.short_name)
            for m in materials
        ],
        pop_points=[
            TicketsRefOption(
                id=pt.id,
                name=pt.name,
                subtitle=(
                    f"{pt.city}/{pt.state}" if pt.city and pt.state else (pt.city or pt.description)
                ),
                requester_person_id=pt.requester_person_id,
            )
            for pt in pop_points
        ],
        lpu_services=lpu_options,
    )


async def _next_protocol(db: AsyncSession, model: Any, workspace_id: uuid.UUID, prefix: str) -> str:
    """Gera `PREFIXO-ANO-NNNN` com o ano corrente no Brasil e a sequência reiniciada a cada ano."""
    year_prefix = f"{prefix}-{_utcnow().astimezone(_PROTOCOL_TZ).year}-"
    protocols = (
        await db.execute(
            select(model.protocol).where(
                model.workspace_id == workspace_id,
                model.protocol.startswith(year_prefix, autoescape=True),
            )
        )
    ).scalars().all()
    # Usa o maior número já emitido, e não a quantidade: excluir um registro não repete número.
    suffixes = (protocol.removeprefix(year_prefix) for protocol in protocols)
    seq = max((int(s) for s in suffixes if s.isascii() and s.isdigit()), default=0) + 1
    return f"{year_prefix}{seq:04d}"


async def _generate_access_code(db: AsyncSession, model: Any) -> str:
    for _ in range(10):
        candidate = "".join(secrets.choice(_ACCESS_CODE_ALPHABET) for _ in range(8))
        exists = (
            await db.execute(select(model.id).where(model.access_code == candidate).limit(1))
        ).scalar_one_or_none()
        if exists is None:
            return candidate
    return secrets.token_hex(4).upper()


async def _validate_pop_point_in_workspace(
    db: AsyncSession, workspace_id: uuid.UUID, point_id: uuid.UUID | None, label: str
) -> None:
    if point_id is None:
        return
    pt = await db.get(TicketsPopPoint, point_id)
    if not pt or pt.workspace_id != workspace_id:
        raise HTTPException(
            status_code=404, detail=f"{label} não encontrado neste workspace."
        )


# =============================================================================
# CHAMADOS (TICKETS)
# =============================================================================
async def create_ticket(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: TicketsItemCreate,
    author_name: str = "Operador",
) -> TicketsItem:
    protocol = payload.protocol or await _next_protocol(db, TicketsItem, workspace_id, "CHM")
    status = "WAITING_FIELD" if payload.dispatch_field_occur else payload.status

    await _validate_pop_point_in_workspace(db, workspace_id, payload.pop_a_point_id, "Ponto POP A")
    await _validate_pop_point_in_workspace(db, workspace_id, payload.pop_b_point_id, "Ponto POP B")

    access_code = (payload.access_code or "").strip() or await _generate_access_code(db, TicketsItem)

    sla_hours = 8
    if payload.segment_id:
        seg = await db.get(TicketsSegment, payload.segment_id)
        if seg and seg.workspace_id == workspace_id:
            sla_hours = seg.sla_hours

    item = TicketsItem(
        workspace_id=workspace_id,
        protocol=protocol,
        access_code=access_code,
        title=payload.title,
        description=payload.description,
        status=status,
        priority=payload.priority,
        segment_id=payload.segment_id,
        channel_id=payload.channel_id,
        customer_person_id=payload.customer_person_id,
        requester_person_id=payload.requester_person_id,
        assigned_person_id=payload.assigned_person_id,
        pop_a_point_id=payload.pop_a_point_id,
        pop_b_point_id=payload.pop_b_point_id,
        city=payload.city,
        state=payload.state,
        address=payload.address,
        gps_lat=payload.gps_lat,
        gps_lng=payload.gps_lng,
        facility_type=payload.facility_type,
        equipment_label=payload.equipment_label,
        interface_label=payload.interface_label,
        rfo_reason=payload.rfo_reason,
        rfo_cause=payload.rfo_cause,
        rfo_tasks=payload.rfo_tasks,
        rfo_date_start=payload.rfo_date_start,
        rfo_date_end=payload.rfo_date_end,
        rfo_date_validated=payload.rfo_date_validated,
        closing_description=payload.closing_description,
        external_protocols=payload.external_protocols or {},
        sla_due_at=payload.sla_due_at or (_utcnow() + timedelta(hours=sla_hours)),
        created_by_name=author_name,
        notes=payload.notes,
    )
    db.add(item)
    await db.flush()

    db.add(
        TicketsTimelineEvent(
            workspace_id=workspace_id,
            ticket_id=item.id,
            event_type="CREATED",
            author_name=author_name,
            message=f"Chamado {protocol} registrado ({payload.title}).",
        )
    )

    if payload.dispatch_field_occur:
        occur_proto = await _next_protocol(db, TicketsFieldOccur, workspace_id, "ACI")
        occur_access = await _generate_access_code(db, TicketsFieldOccur)
        occur = TicketsFieldOccur(
            workspace_id=workspace_id,
            protocol=occur_proto,
            access_code=occur_access,
            ticket_id=item.id,
            title=f"[Campo] {payload.title}",
            description=payload.description,
            stage="MOBILIZED",
            priority=payload.priority,
            technician_person_id=payload.technician_person_id or payload.assigned_person_id,
            depot_id=None,
            segment_id=payload.segment_id,
            city=payload.city,
            state=payload.state,
            address=payload.address,
            is_fast_dispatch=payload.priority == "CRITICAL",
            mobilized_at=_utcnow(),
        )
        db.add(occur)
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=item.id,
                event_type="DISPATCH_OCCUR",
                author_name=author_name,
                message=f"Acionamento de campo {occur_proto} despachado automaticamente na abertura.",
            )
        )

    if payload.create_backoffice_task:
        task_proto = await _next_protocol(db, TicketsBackofficeTask, workspace_id, "TRF")
        task = TicketsBackofficeTask(
            workspace_id=workspace_id,
            protocol=task_proto,
            ticket_id=item.id,
            title=f"[BackOffice] {payload.title}",
            description=payload.description,
            status="OPEN",
            priority=payload.priority,
            assigned_person_id=payload.assigned_person_id,
            requester_person_id=payload.requester_person_id,
            due_date=date.today(),
        )
        db.add(task)
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=item.id,
                event_type="CREATE_TASK",
                author_name=author_name,
                message=f"Tarefa de BackOffice {task_proto} criada automaticamente na abertura.",
            )
        )

    await db.commit()
    await db.refresh(item)
    return item


async def update_ticket(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketsItemUpdate,
    author_name: str = "Operador",
) -> TicketsItem:
    item = await db.get(TicketsItem, ticket_id)
    if not item or item.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Chamado não encontrado.")

    old_status = item.status
    data = payload.model_dump(exclude_unset=True)
    if "pop_a_point_id" in data:
        await _validate_pop_point_in_workspace(db, workspace_id, data["pop_a_point_id"], "Ponto POP A")
    if "pop_b_point_id" in data:
        await _validate_pop_point_in_workspace(db, workspace_id, data["pop_b_point_id"], "Ponto POP B")

    for k, v in data.items():
        setattr(item, k, v)

    if item.status in ("RESOLVED", "CLOSED") and not item.closed_at:
        item.closed_at = _utcnow()

    if "status" in data and data["status"] != old_status:
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=item.id,
                event_type="STATUS_CHANGE",
                author_name=author_name,
                message=f"Status do chamado alterado de {old_status} para {item.status}.",
            )
        )

    await db.commit()
    await db.refresh(item)
    return item


async def delete_ticket(
    db: AsyncSession, workspace_id: uuid.UUID, ticket_id: uuid.UUID
) -> None:
    item = await db.get(TicketsItem, ticket_id)
    if not item or item.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Chamado não encontrado.")
    await db.delete(item)
    await db.commit()


async def add_ticket_timeline_event(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketsTimelineEventCreate,
    author_name: str = "Operador",
) -> TicketsTimelineEvent:
    item = await db.get(TicketsItem, ticket_id)
    if not item or item.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Chamado não encontrado.")

    if payload.evidence_classification_id is not None:
        ec = await db.get(TicketsEvidenceClassification, payload.evidence_classification_id)
        if not ec or ec.workspace_id != workspace_id:
            raise HTTPException(
                status_code=404, detail="Classificação de evidência não encontrada neste workspace."
            )

    meta = dict(payload.metadata_json or {})
    if payload.attachments:
        meta["attachments"] = payload.attachments

    ev = TicketsTimelineEvent(
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        event_type=payload.event_type,
        author_name=payload.author_name or author_name,
        message=payload.message,
        is_internal=payload.is_internal,
        evidence_classification_id=payload.evidence_classification_id,
        metadata_json=meta,
    )
    db.add(ev)
    await db.commit()
    await db.refresh(ev)
    return ev


# =============================================================================
# TAREFAS DE BACKOFFICE (TASKS)
# =============================================================================
async def create_backoffice_task(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: TicketsBackofficeTaskCreate,
    author_name: str = "Operador",
) -> TicketsBackofficeTask:
    protocol = payload.protocol or await _next_protocol(
        db, TicketsBackofficeTask, workspace_id, "TRF"
    )
    prompt_text = payload.prompt_text
    if payload.template_id and not prompt_text:
        tpl = await db.get(TicketsTaskTemplate, payload.template_id)
        if tpl and tpl.workspace_id == workspace_id:
            prompt_text = tpl.prompt_instructions

    task = TicketsBackofficeTask(
        workspace_id=workspace_id,
        protocol=protocol,
        ticket_id=payload.ticket_id,
        template_id=payload.template_id,
        title=payload.title,
        description=payload.description,
        prompt_text=prompt_text,
        status=payload.status,
        priority=payload.priority,
        assigned_person_id=payload.assigned_person_id,
        requester_person_id=payload.requester_person_id,
        due_date=payload.due_date or date.today(),
        notes=payload.notes,
        completed_at=_utcnow() if payload.status == "COMPLETED" else None,
    )
    db.add(task)
    if payload.ticket_id:
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=payload.ticket_id,
                event_type="CREATE_TASK",
                author_name=author_name,
                message=f"Tarefa de BackOffice {protocol} vinculada: {payload.title}.",
            )
        )
    await db.commit()
    await db.refresh(task)
    return task


async def update_backoffice_task(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TicketsBackofficeTaskUpdate,
) -> TicketsBackofficeTask:
    task = await db.get(TicketsBackofficeTask, task_id)
    if not task or task.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(task, k, v)
    if task.status == "COMPLETED" and not task.completed_at:
        task.completed_at = _utcnow()
    await db.commit()
    await db.refresh(task)
    return task


async def delete_backoffice_task(
    db: AsyncSession, workspace_id: uuid.UUID, task_id: uuid.UUID
) -> None:
    task = await db.get(TicketsBackofficeTask, task_id)
    if not task or task.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
    await db.delete(task)
    await db.commit()


# =============================================================================
# ACIONAMENTOS DE CAMPO (FIELD OCCURS / FSM)
# =============================================================================
async def create_field_occur(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: TicketsFieldOccurCreate,
    author_name: str = "Operador",
) -> TicketsFieldOccur:
    protocol = payload.protocol or await _next_protocol(
        db, TicketsFieldOccur, workspace_id, "ACI"
    )
    access_code = (payload.access_code or "").strip() or await _generate_access_code(
        db, TicketsFieldOccur
    )
    now = _utcnow()
    occur = TicketsFieldOccur(
        workspace_id=workspace_id,
        protocol=protocol,
        access_code=access_code,
        ticket_id=payload.ticket_id,
        title=payload.title,
        description=payload.description,
        stage=payload.stage,
        priority=payload.priority,
        technician_person_id=payload.technician_person_id,
        depot_id=payload.depot_id,
        segment_id=payload.segment_id,
        city=payload.city,
        state=payload.state,
        address=payload.address,
        is_fast_dispatch=payload.is_fast_dispatch,
        worker_allocations=payload.worker_allocations or [],
        mobilized_at=now,
        displaced_at=now if payload.stage in ("DISPLACED", "RESOLVING", "CLOSED") else None,
        arrived_at=now if payload.stage in ("RESOLVING", "CLOSED") else None,
        closed_at=now if payload.stage == "CLOSED" else None,
        rfo_summary=payload.rfo_summary,
    )
    db.add(occur)

    if payload.ticket_id:
        tck = await db.get(TicketsItem, payload.ticket_id)
        if tck and tck.workspace_id == workspace_id and tck.status == "OPEN":
            tck.status = "WAITING_FIELD"
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=payload.ticket_id,
                event_type="DISPATCH_OCCUR",
                author_name=author_name,
                message=f"Acionamento de campo {protocol} mobilizado ({payload.title}).",
            )
        )

    await db.commit()
    await db.refresh(occur)
    return occur


async def update_field_occur(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    payload: TicketsFieldOccurUpdate,
    author_name: str = "Operador",
) -> TicketsFieldOccur:
    occur = await db.get(TicketsFieldOccur, occur_id)
    if not occur or occur.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Acionamento não encontrado.")

    old_stage = occur.stage
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(occur, k, v)

    now = _utcnow()
    if occur.stage == "DISPLACED" and not occur.displaced_at:
        occur.displaced_at = now
    elif occur.stage == "RESOLVING" and not occur.arrived_at:
        occur.arrived_at = now
    elif occur.stage == "CLOSED" and not occur.closed_at:
        occur.closed_at = now

    if occur.ticket_id and "stage" in data and data["stage"] != old_stage:
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=occur.ticket_id,
                event_type="STATUS_CHANGE",
                author_name=author_name,
                message=f"Acionamento {occur.protocol} avançou de {old_stage} para {occur.stage}."
                + (f" RFO: {occur.rfo_summary}" if occur.rfo_summary else ""),
            )
        )
        if occur.stage == "CLOSED":
            parent_tck = await db.get(TicketsItem, occur.ticket_id)
            if parent_tck and parent_tck.workspace_id == workspace_id:
                parent_tck.status = "RESOLVED"

    await db.commit()
    await db.refresh(occur)
    return occur


async def apply_material_to_field_occur(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    occur_id: uuid.UUID,
    payload: TicketsFieldOccurApplyMaterial,
    author_name: str = "Técnico de Campo",
) -> TicketsFieldOccur:
    """Registra aplicação de material em um Acionamento e gera automaticamente Auditoria RFO no Suprimentos."""
    occur = await db.get(TicketsFieldOccur, occur_id)
    if not occur or occur.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Acionamento não encontrado.")

    mat = await db.get(SuprimentosMaterial, payload.material_id)
    if not mat or mat.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Material não encontrado no catálogo de Suprimentos.")

    applied_list = list(occur.applied_materials or [])
    applied_list.append(
        {
            "material_id": str(mat.id),
            "code": mat.code,
            "name": mat.name,
            "quantity": payload.quantity,
            "serial_number": payload.serial_number,
            "notes": payload.notes,
            "applied_at": _utcnow().isoformat(),
        }
    )
    occur.applied_materials = applied_list

    # Cria registro sincronizado de Auditoria RFO no App Suprimentos
    rfo_proto = f"RFO-{occur.protocol}-{len(applied_list):02d}"
    rfo_check = SuprimentosRfoCheck(
        workspace_id=workspace_id,
        protocol=rfo_proto,
        work_order_ref=occur.protocol,
        material_id=mat.id,
        depot_id=payload.depot_id or occur.depot_id,
        technician_person_id=occur.technician_person_id,
        serial_number=payload.serial_number,
        quantity_received=payload.quantity,
        quantity_applied=payload.quantity,
        quantity_reconciled=payload.quantity,
        situation="APPLIED",
        source_type="APP",
        check_date=date.today(),
        notes=payload.notes or f"Aplicado no acionamento {occur.protocol}",
    )
    db.add(rfo_check)

    if occur.ticket_id:
        db.add(
            TicketsTimelineEvent(
                workspace_id=workspace_id,
                ticket_id=occur.ticket_id,
                event_type="MATERIAL_APPLIED",
                author_name=author_name,
                message=f"Material aplicado no acionamento {occur.protocol}: {payload.quantity}x {mat.code} — {mat.name}"
                + (f" (SN: {payload.serial_number})" if payload.serial_number else ""),
            )
        )

    await db.commit()
    await db.refresh(occur)
    return occur


async def delete_field_occur(
    db: AsyncSession, workspace_id: uuid.UUID, occur_id: uuid.UUID
) -> None:
    occur = await db.get(TicketsFieldOccur, occur_id)
    if not occur or occur.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Acionamento não encontrado.")
    await db.delete(occur)
    await db.commit()


# =============================================================================
# CADASTROS AUXILIARES (CATEGORIAS, SEGMENTOS, CANAIS, STATUS, TEMPLATES E IMPORTAÇÃO OFS)
# =============================================================================
async def create_category(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsCategoryCreate
) -> TicketsCategory:
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if not code or not name:
        raise HTTPException(
            status_code=422, detail="Código e nome da categoria são obrigatórios."
        )

    existing = (
        await db.execute(
            select(TicketsCategory).where(
                TicketsCategory.workspace_id == workspace_id,
                func.upper(TicketsCategory.code) == code,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Já existe uma categoria cadastrada com o código '{code}'.",
        )

    cat = TicketsCategory(
        workspace_id=workspace_id,
        code=code,
        name=name,
        description=payload.description.strip() if payload.description else None,
        is_active=payload.is_active,
    )
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return cat


async def update_category(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: TicketsCategoryUpdate,
) -> TicketsCategory:
    cat = await db.get(TicketsCategory, category_id)
    if not cat or cat.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Categoria não encontrada.")

    old_code = cat.code
    data = payload.model_dump(exclude_unset=True)

    if "code" in data and data["code"] is not None:
        new_code = data["code"].strip().upper()
        if not new_code:
            raise HTTPException(
                status_code=422, detail="O código da categoria não pode ser vazio."
            )
        if new_code != old_code.upper():
            duplicate = (
                await db.execute(
                    select(TicketsCategory).where(
                        TicketsCategory.workspace_id == workspace_id,
                        func.upper(TicketsCategory.code) == new_code,
                        TicketsCategory.id != cat.id,
                    )
                )
            ).scalar_one_or_none()
            if duplicate:
                raise HTTPException(
                    status_code=409,
                    detail=f"Já existe outra categoria cadastrada com o código '{new_code}'.",
                )
        data["code"] = new_code

    if "name" in data and data["name"] is not None:
        clean_name = data["name"].strip()
        if not clean_name:
            raise HTTPException(
                status_code=422, detail="O nome da categoria não pode ser vazio."
            )
        data["name"] = clean_name

    if "description" in data and data["description"] is not None:
        data["description"] = data["description"].strip() or None

    for k, v in data.items():
        setattr(cat, k, v)

    if cat.code != old_code:
        await db.execute(
            update(TicketsSegment)
            .where(
                TicketsSegment.workspace_id == workspace_id,
                func.upper(TicketsSegment.category_type) == old_code.upper(),
            )
            .values(category_type=cat.code)
        )

    await db.commit()
    await db.refresh(cat)
    return cat


async def delete_category(
    db: AsyncSession, workspace_id: uuid.UUID, category_id: uuid.UUID
) -> None:
    cat = await db.get(TicketsCategory, category_id)
    if not cat or cat.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Categoria não encontrada.")

    linked_count = (
        await db.execute(
            select(func.count(TicketsSegment.id)).where(
                TicketsSegment.workspace_id == workspace_id,
                func.upper(TicketsSegment.category_type) == cat.code.upper(),
            )
        )
    ).scalar_one()

    if linked_count > 0:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Não é possível excluir a categoria '{cat.code}' porque {linked_count} "
                "segmento(s) ainda estão vinculados a ela. Inative a categoria ou reatribua os segmentos antes de excluir."
            ),
        )

    await db.delete(cat)
    await db.commit()


async def create_segment(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsSegmentCreate
) -> TicketsSegment:
    s = TicketsSegment(workspace_id=workspace_id, **payload.model_dump())
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return s


async def update_segment(
    db: AsyncSession, workspace_id: uuid.UUID, segment_id: uuid.UUID, payload: TicketsSegmentUpdate
) -> TicketsSegment:
    s = await db.get(TicketsSegment, segment_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Segmento não encontrado.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    await db.commit()
    await db.refresh(s)
    return s


async def delete_segment(
    db: AsyncSession, workspace_id: uuid.UUID, segment_id: uuid.UUID
) -> None:
    s = await db.get(TicketsSegment, segment_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Segmento não encontrado.")
    await db.delete(s)
    await db.commit()


async def create_channel(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsChannelCreate
) -> TicketsChannel:
    c = TicketsChannel(workspace_id=workspace_id, **payload.model_dump())
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return c


async def update_channel(
    db: AsyncSession, workspace_id: uuid.UUID, channel_id: uuid.UUID, payload: TicketsChannelUpdate
) -> TicketsChannel:
    c = await db.get(TicketsChannel, channel_id)
    if not c or c.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Canal não encontrado.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    await db.commit()
    await db.refresh(c)
    return c


async def delete_channel(
    db: AsyncSession, workspace_id: uuid.UUID, channel_id: uuid.UUID
) -> None:
    c = await db.get(TicketsChannel, channel_id)
    if not c or c.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Canal não encontrado.")
    await db.delete(c)
    await db.commit()


async def create_status_config(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsStatusConfigCreate
) -> TicketsStatusConfig:
    st = TicketsStatusConfig(workspace_id=workspace_id, **payload.model_dump())
    db.add(st)
    await db.commit()
    await db.refresh(st)
    return st


async def update_status_config(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    status_id: uuid.UUID,
    payload: TicketsStatusConfigUpdate,
) -> TicketsStatusConfig:
    st = await db.get(TicketsStatusConfig, status_id)
    if not st or st.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Configuração de status não encontrada.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(st, k, v)
    await db.commit()
    await db.refresh(st)
    return st


async def delete_status_config(
    db: AsyncSession, workspace_id: uuid.UUID, status_id: uuid.UUID
) -> None:
    st = await db.get(TicketsStatusConfig, status_id)
    if not st or st.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Configuração de status não encontrada.")
    await db.delete(st)
    await db.commit()


async def create_task_template(
    db: AsyncSession, workspace_id: uuid.UUID, payload: TicketsTaskTemplateCreate
) -> TicketsTaskTemplate:
    tp = TicketsTaskTemplate(workspace_id=workspace_id, **payload.model_dump())
    db.add(tp)
    await db.commit()
    await db.refresh(tp)
    return tp


async def update_task_template(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    payload: TicketsTaskTemplateUpdate,
) -> TicketsTaskTemplate:
    tp = await db.get(TicketsTaskTemplate, template_id)
    if not tp or tp.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(tp, k, v)
    await db.commit()
    await db.refresh(tp)
    return tp


async def delete_task_template(
    db: AsyncSession, workspace_id: uuid.UUID, template_id: uuid.UUID
) -> None:
    tp = await db.get(TicketsTaskTemplate, template_id)
    if not tp or tp.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    await db.delete(tp)
    await db.commit()


async def import_ofs_batch(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: TicketsOfsImportPayload,
    author_name: str = "Importador OFS",
) -> dict[str, int]:
    await ensure_tickets_seed(db, workspace_id)
    segs = (
        await db.execute(select(TicketsSegment).where(TicketsSegment.workspace_id == workspace_id))
    ).scalars().all()
    seg_by_code = {s.code.upper(): s.id for s in segs}

    channels = (
        await db.execute(select(TicketsChannel).where(TicketsChannel.workspace_id == workspace_id))
    ).scalars().all()
    ofs_channel = next((c for c in channels if "OFS" in c.code.upper()), None)

    created_tickets = 0
    created_occurs = 0
    for row in payload.items:
        seg_id = seg_by_code.get((row.segment_code or "").upper())
        await create_ticket(
            db,
            workspace_id,
            TicketsItemCreate(
                protocol=row.protocol,
                title=row.title,
                city=row.city,
                state=row.state,
                priority=row.priority,
                segment_id=seg_id,
                channel_id=ofs_channel.id if ofs_channel else None,
                dispatch_field_occur=row.dispatch_field_occur,
            ),
            author_name=author_name,
        )
        created_tickets += 1
        if row.dispatch_field_occur:
            created_occurs += 1

    return {"created_tickets": created_tickets, "created_occurs": created_occurs}
