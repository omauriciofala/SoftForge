from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.pessoas.models import PessoasPerson
from src.slices.suprimentos.models import (
    SuprimentosDepot,
    SuprimentosMaterial,
    SuprimentosRfoCheck,
)
from src.slices.tickets.models import (
    TicketsBackofficeTask,
    TicketsChannel,
    TicketsFieldOccur,
    TicketsItem,
    TicketsSegment,
    TicketsStatusConfig,
    TicketsTaskTemplate,
    TicketsTimelineEvent,
)
from src.slices.tickets.schemas import (
    TicketsBackofficeTaskCreate,
    TicketsBackofficeTaskRead,
    TicketsBackofficeTaskUpdate,
    TicketsBootstrapResponse,
    TicketsChannelCreate,
    TicketsChannelRead,
    TicketsChannelUpdate,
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


def _utcnow() -> datetime:
    return datetime.now(UTC)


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
    """Garante cadastros auxiliares e dados fictícios de demonstração para o Workspace."""
    seg_existing = (
        await db.execute(
            select(TicketsSegment).where(TicketsSegment.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    seg_map: dict[str, TicketsSegment] = {}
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
            seg_map[code] = s
        await db.flush()
    else:
        rows = (
            await db.execute(select(TicketsSegment).where(TicketsSegment.workspace_id == workspace_id))
        ).scalars().all()
        for r in rows:
            seg_map[r.code] = r

    ch_existing = (
        await db.execute(
            select(TicketsChannel).where(TicketsChannel.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    ch_map: dict[str, TicketsChannel] = {}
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
            ch_map[code] = c
        await db.flush()
    else:
        rows = (
            await db.execute(select(TicketsChannel).where(TicketsChannel.workspace_id == workspace_id))
        ).scalars().all()
        for r in rows:
            ch_map[r.code] = r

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
        await db.flush()

    tpl_existing = (
        await db.execute(
            select(TicketsTaskTemplate).where(TicketsTaskTemplate.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    tpl_map: dict[str, TicketsTaskTemplate] = {}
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
            tpl_map[code] = t
        await db.flush()
    else:
        rows = (
            await db.execute(select(TicketsTaskTemplate).where(TicketsTaskTemplate.workspace_id == workspace_id))
        ).scalars().all()
        for r in rows:
            tpl_map[r.code] = r

    # Seed de Demonstração (Chamados, Tarefas e Acionamentos fictícios) caso o workspace ainda não possua chamados
    ticket_existing = (
        await db.execute(
            select(TicketsItem).where(TicketsItem.workspace_id == workspace_id).limit(1)
        )
    ).scalar_one_or_none()

    if not ticket_existing:
        persons = (
            await db.execute(
                select(PessoasPerson)
                .where(PessoasPerson.workspace_id == workspace_id, PessoasPerson.is_trashed == False)  # noqa: E712
                .limit(5)
            )
        ).scalars().all()
        p_customer = persons[0].id if len(persons) > 0 else None
        p_tech = persons[1].id if len(persons) > 1 else p_customer
        p_analyst = persons[2].id if len(persons) > 2 else p_customer

        now = _utcnow()
        seg_backbone = seg_map.get("SEG-BACKBONE")
        seg_ftth = seg_map.get("SEG-FTTH")
        seg_b2b = seg_map.get("SEG-B2B")
        seg_pop = seg_map.get("SEG-POP")

        ch_noc = ch_map.get("CH-NOC")
        ch_wa = ch_map.get("CH-WHATSAPP")
        ch_portal = ch_map.get("CH-PORTAL")

        t1 = TicketsItem(
            workspace_id=workspace_id,
            protocol="CHM-2026-0001",
            title="Rompimento de Fibra Óptica 72FO — Enlace Backbone BR-040 (KM 512)",
            description="Queda total de sinal óptico (LOS) detectada entre POP Belo Horizonte e POP Contagem. Medição OTDR preliminar aponta corte a 8,4 km do POP A.",
            status="WAITING_FIELD",
            priority="CRITICAL",
            segment_id=seg_backbone.id if seg_backbone else None,
            channel_id=ch_noc.id if ch_noc else None,
            customer_person_id=p_customer,
            requester_person_id=p_analyst,
            assigned_person_id=p_tech,
            city="Contagem",
            state="MG",
            address="Rodovia BR-040, KM 512 — Sentido Sete Lagoas",
            facility_type="DWDM",
            equipment_label="Huawei OSN-1800V",
            interface_label="GE-1/0/4",
            external_protocols={"atrix": "ATX-998120", "ta": "TA-440192", "bdesk": "BD-7712"},
            sla_due_at=now + timedelta(hours=4),
            created_by_name="NOC Central",
        )
        t2 = TicketsItem(
            workspace_id=workspace_id,
            protocol="CHM-2026-0002",
            title="Atenuação Elevada em Caixa CTO-14 — OLT Savassi PON 0/2/7",
            description="12 assinantes na mesma caixa CTO apresentando sinal óptico médio de -29.4 dBm. Necessária inspeção de splitter 1:16 e conectorização.",
            status="IN_PROGRESS",
            priority="HIGH",
            segment_id=seg_ftth.id if seg_ftth else None,
            channel_id=ch_wa.id if ch_wa else None,
            customer_person_id=p_customer,
            requester_person_id=p_customer,
            assigned_person_id=p_tech,
            city="Belo Horizonte",
            state="MG",
            address="Av. do Contorno, 6200 — Savassi",
            facility_type="GPON",
            equipment_label="Nokia ISAM FX-8",
            interface_label="PON-1/1/2/7",
            external_protocols={"atrix": "ATX-998145", "eve": "EVE-3019"},
            sla_due_at=now + timedelta(hours=8),
            created_by_name="Atendimento N2",
        )
        t3 = TicketsItem(
            workspace_id=workspace_id,
            protocol="CHM-2026-0003",
            title="Ativação de Circuito Dedicado B2B 1Gbps — Matriz Industrial",
            description="Viabilidade física concluída. Pendente lançamento de drop óptico interno, fusão no DIO do cliente e certificação RFC2544 com gerência.",
            status="OPEN",
            priority="NORMAL",
            segment_id=seg_b2b.id if seg_b2b else None,
            channel_id=ch_portal.id if ch_portal else None,
            customer_person_id=p_customer,
            requester_person_id=p_customer,
            assigned_person_id=p_analyst,
            city="Betim",
            state="MG",
            address="Distrito Industrial Paulo Camilo, Rua 4, Nº 850",
            facility_type="FIBRA_OPTICA",
            equipment_label="Switch Datacom DM4170",
            interface_label="TenGigE-0/0/1",
            external_protocols={"arco": "ARC-55012", "tks": "TKS-8810"},
            sla_due_at=now + timedelta(hours=24),
            created_by_name="Engenharia B2B",
        )
        t4 = TicketsItem(
            workspace_id=workspace_id,
            protocol="CHM-2026-0004",
            title="Substituição de Módulo Retificador -48V no POP Regional Sul",
            description="Alarme de falha na unidade retificadora UR-02 sanado com substituição em campo e aferição de carga das baterias.",
            status="CLOSED",
            priority="HIGH",
            segment_id=seg_pop.id if seg_pop else None,
            channel_id=ch_noc.id if ch_noc else None,
            customer_person_id=p_customer,
            requester_person_id=p_analyst,
            assigned_person_id=p_tech,
            city="Nova Lima",
            state="MG",
            address="Alameda Oscar Niemeyer, 1100 — Vila da Serra",
            facility_type="ENERGIA",
            equipment_label="Fonte Eltek Flatpack2 48V",
            interface_label="UR-SLOT-02",
            external_protocols={"ta": "TA-439800"},
            sla_due_at=now - timedelta(hours=2),
            closed_at=now - timedelta(hours=3),
            created_by_name="NOC Central",
        )
        db.add_all([t1, t2, t3, t4])
        await db.flush()

        # Eventos de Timeline para os chamados
        db.add_all(
            [
                TicketsTimelineEvent(
                    workspace_id=workspace_id,
                    ticket_id=t1.id,
                    event_type="CREATED",
                    author_name="NOC Central",
                    message="Chamado aberto via alarme de queda LOS na porta GE-1/0/4. Medição OTDR anexada (distância 8.420m).",
                ),
                TicketsTimelineEvent(
                    workspace_id=workspace_id,
                    ticket_id=t1.id,
                    event_type="DISPATCH_OCCUR",
                    author_name="NOC Central",
                    message="Acionamento de campo ACI-2026-0001 despachado para equipe de fusão óptica.",
                ),
                TicketsTimelineEvent(
                    workspace_id=workspace_id,
                    ticket_id=t2.id,
                    event_type="CREATED",
                    author_name="Atendimento N2",
                    message="Chamado aberto após identificação de degradação óptica coletiva na PON-1/1/2/7.",
                ),
                TicketsTimelineEvent(
                    workspace_id=workspace_id,
                    ticket_id=t4.id,
                    event_type="STATUS_CHANGE",
                    author_name="Equipe Infra",
                    message="Módulo retificador substituído e testado em carga. Chamado encerrado com RFO aprovado.",
                ),
            ]
        )

        # Tarefas de BackOffice (vinculadas e avulsas)
        tpl_otdr = tpl_map.get("TPL-OTDR")
        tpl_cgr = tpl_map.get("TPL-CGR")
        tpl_ativ = tpl_map.get("TPL-ATIV")
        tpl_energia = tpl_map.get("TPL-ENERGIA")

        db.add_all(
            [
                TicketsBackofficeTask(
                    workspace_id=workspace_id,
                    protocol="TRF-2026-0001",
                    ticket_id=t1.id,
                    template_id=tpl_otdr.id if tpl_otdr else None,
                    title="Validar Curva OTDR Pós-Fusão — Trecho BR-040 KM 512",
                    description="Aferir atenuação bidirecional em 1310nm/1550nm após conclusão da caixa de emenda CEO-48.",
                    prompt_text=tpl_otdr.prompt_instructions if tpl_otdr else None,
                    status="IN_PROGRESS",
                    priority="CRITICAL",
                    assigned_person_id=p_analyst,
                    requester_person_id=p_tech,
                    due_date=date.today(),
                ),
                TicketsBackofficeTask(
                    workspace_id=workspace_id,
                    protocol="TRF-2026-0002",
                    ticket_id=t2.id,
                    template_id=tpl_cgr.id if tpl_cgr else None,
                    title="Auditar Fotos da CTO-14 e Atualizar Mapa de Portas GPON",
                    description="Conferir portas livres na CTO-14 após limpeza e troca de splitter 1:16.",
                    prompt_text=tpl_cgr.prompt_instructions if tpl_cgr else None,
                    status="OPEN",
                    priority="HIGH",
                    assigned_person_id=p_analyst,
                    requester_person_id=p_customer,
                    due_date=date.today(),
                ),
                TicketsBackofficeTask(
                    workspace_id=workspace_id,
                    protocol="TRF-2026-0003",
                    ticket_id=t3.id,
                    template_id=tpl_ativ.id if tpl_ativ else None,
                    title="Provisionar VLAN 2410 e Script BGP para Cliente Matriz Industrial",
                    description="Configurar sessão eBGP /30 e política de QoS 1Gbps simétrico no roteador de borda.",
                    prompt_text=tpl_ativ.prompt_instructions if tpl_ativ else None,
                    status="OPEN",
                    priority="NORMAL",
                    assigned_person_id=p_analyst,
                    requester_person_id=p_customer,
                    due_date=date.today() + timedelta(days=1),
                ),
                TicketsBackofficeTask(
                    workspace_id=workspace_id,
                    protocol="TRF-2026-0004",
                    ticket_id=t4.id,
                    template_id=tpl_energia.id if tpl_energia else None,
                    title="Consolidar Relatório Preventivo de Energia do POP Regional Sul",
                    description="Laudo de autonomia e aferição dos módulos retificadoras concluído.",
                    prompt_text=tpl_energia.prompt_instructions if tpl_energia else None,
                    status="COMPLETED",
                    priority="NORMAL",
                    assigned_person_id=p_tech,
                    requester_person_id=p_analyst,
                    due_date=date.today() - timedelta(days=1),
                    completed_at=now - timedelta(hours=3),
                ),
            ]
        )

        # Acionamentos de Campo FSM
        db.add_all(
            [
                TicketsFieldOccur(
                    workspace_id=workspace_id,
                    protocol="ACI-2026-0001",
                    ticket_id=t1.id,
                    title="Reparo Emergencial de Cabo 72FO — BR-040 KM 512",
                    description="Equipe em local executando preparação de pontas e fusão de 36 fibras na caixa CEO.",
                    stage="RESOLVING",
                    priority="CRITICAL",
                    technician_person_id=p_tech,
                    segment_id=seg_backbone.id if seg_backbone else None,
                    city="Contagem",
                    state="MG",
                    address="Rodovia BR-040, KM 512",
                    is_fast_dispatch=True,
                    mobilized_at=now - timedelta(hours=2),
                    displaced_at=now - timedelta(hours=1, minutes=40),
                    arrived_at=now - timedelta(hours=1),
                    applied_materials=[
                        {"name": "Caixa de Emenda Óptica CEO 72FO", "quantity": 1, "unit": "UN"},
                        {"name": "Cabo Óptico AS80 72FO", "quantity": 180, "unit": "M"},
                    ],
                    rfo_summary="Rompimento causado por poda de árvore sobre travessia aérea. Lançada reserva técnica de 180m.",
                ),
                TicketsFieldOccur(
                    workspace_id=workspace_id,
                    protocol="ACI-2026-0002",
                    ticket_id=t2.id,
                    title="Manutenção Preventiva e Troca de Splitter na CTO-14 Savassi",
                    description="Técnico em deslocamento para aferição de potência na caixa de atendimento.",
                    stage="DISPLACED",
                    priority="HIGH",
                    technician_person_id=p_tech,
                    segment_id=seg_ftth.id if seg_ftth else None,
                    city="Belo Horizonte",
                    state="MG",
                    address="Av. do Contorno, 6200 — Savassi",
                    is_fast_dispatch=False,
                    mobilized_at=now - timedelta(minutes=45),
                    displaced_at=now - timedelta(minutes=20),
                ),
                TicketsFieldOccur(
                    workspace_id=workspace_id,
                    protocol="ACI-2026-0003",
                    ticket_id=t3.id,
                    title="Instalação Física e Fusão DIO — Cliente Matriz Industrial",
                    description="Acionamento mobilizado aguardando janela de acesso na portaria da planta industrial.",
                    stage="MOBILIZED",
                    priority="NORMAL",
                    technician_person_id=p_tech,
                    segment_id=seg_b2b.id if seg_b2b else None,
                    city="Betim",
                    state="MG",
                    address="Distrito Industrial Paulo Camilo, Rua 4, Nº 850",
                    is_fast_dispatch=False,
                    mobilized_at=now - timedelta(minutes=30),
                ),
                TicketsFieldOccur(
                    workspace_id=workspace_id,
                    protocol="ACI-2026-0004",
                    ticket_id=t4.id,
                    title="Substituição de Retificadora UR-02 — POP Regional Sul",
                    description="Atuação concluída em campo com substituição de módulo 48V/2000W.",
                    stage="CLOSED",
                    priority="HIGH",
                    technician_person_id=p_tech,
                    segment_id=seg_pop.id if seg_pop else None,
                    city="Nova Lima",
                    state="MG",
                    address="Alameda Oscar Niemeyer, 1100",
                    is_fast_dispatch=True,
                    mobilized_at=now - timedelta(hours=5),
                    displaced_at=now - timedelta(hours=4, minutes=30),
                    arrived_at=now - timedelta(hours=4),
                    closed_at=now - timedelta(hours=3),
                    applied_materials=[
                        {"name": "Módulo Retificador 48V 2000W", "quantity": 1, "unit": "UN"}
                    ],
                    rfo_summary="Substituído módulo em falha por sobressalente homologado. Tensão estabilizada em -53.6V.",
                ),
            ]
        )
        await db.commit()


async def get_tickets_bootstrap(
    db: AsyncSession, workspace_id: uuid.UUID
) -> TicketsBootstrapResponse:
    await ensure_tickets_seed(db, workspace_id)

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
    person_map = {p.id: p.name for p in persons}

    depots = (
        await db.execute(
            select(SuprimentosDepot)
            .where(SuprimentosDepot.workspace_id == workspace_id)
            .order_by(SuprimentosDepot.code)
        )
    ).scalars().all()
    depot_map = {d.id: f"{d.code} — {d.name}" for d in depots}

    materials = (
        await db.execute(
            select(SuprimentosMaterial)
            .where(SuprimentosMaterial.workspace_id == workspace_id)
            .order_by(SuprimentosMaterial.name)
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
    for ev in timeline_rows:
        timeline_by_ticket.setdefault(ev.ticket_id, []).append(
            TicketsTimelineEventRead.model_validate(ev)
        )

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
                pop_a_depot_id=t.pop_a_depot_id,
                pop_a_name=depot_map.get(t.pop_a_depot_id) if t.pop_a_depot_id else None,
                pop_b_depot_id=t.pop_b_depot_id,
                pop_b_name=depot_map.get(t.pop_b_depot_id) if t.pop_b_depot_id else None,
                city=t.city,
                state=t.state,
                address=t.address,
                facility_type=t.facility_type,
                equipment_label=t.equipment_label,
                interface_label=t.interface_label,
                external_protocols=t.external_protocols or {},
                sla_due_at=t.sla_due_at,
                closed_at=t.closed_at,
                created_by_name=t.created_by_name,
                notes=t.notes,
                occurs_count=occurs_count_by_ticket.get(t.id, 0),
                tasks_count=tasks_count_by_ticket.get(t.id, 0),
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
                rfo_summary=oc.rfo_summary,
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

    return TicketsBootstrapResponse(
        kpis=kpis,
        segments=[TicketsSegmentRead.model_validate(s) for s in segments],
        channels=[TicketsChannelRead.model_validate(c) for c in channels],
        status_configs=[TicketsStatusConfigRead.model_validate(st) for st in status_configs],
        task_templates=[TicketsTaskTemplateRead.model_validate(tp) for tp in task_templates],
        tickets=tickets_out,
        tasks=tasks_out,
        field_occurs=occurs_out,
        persons=[TicketsRefOption(id=p.id, name=p.name, subtitle=p.document) for p in persons],
        depots=[
            TicketsRefOption(id=d.id, name=f"{d.code} — {d.name}", subtitle=d.city) for d in depots
        ],
        materials=[
            TicketsRefOption(id=m.id, name=f"{m.code} — {m.name}", subtitle=m.short_name)
            for m in materials
        ],
    )


async def _next_protocol(db: AsyncSession, model: Any, workspace_id: uuid.UUID, prefix: str) -> str:
    rows = (
        await db.execute(select(model.id).where(model.workspace_id == workspace_id))
    ).scalars().all()
    seq = len(rows) + 1
    return f"{prefix}-2026-{seq:04d}"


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

    sla_hours = 8
    if payload.segment_id:
        seg = await db.get(TicketsSegment, payload.segment_id)
        if seg and seg.workspace_id == workspace_id:
            sla_hours = seg.sla_hours

    item = TicketsItem(
        workspace_id=workspace_id,
        protocol=protocol,
        title=payload.title,
        description=payload.description,
        status=status,
        priority=payload.priority,
        segment_id=payload.segment_id,
        channel_id=payload.channel_id,
        customer_person_id=payload.customer_person_id,
        requester_person_id=payload.requester_person_id,
        assigned_person_id=payload.assigned_person_id,
        pop_a_depot_id=payload.pop_a_depot_id,
        pop_b_depot_id=payload.pop_b_depot_id,
        city=payload.city,
        state=payload.state,
        address=payload.address,
        facility_type=payload.facility_type,
        equipment_label=payload.equipment_label,
        interface_label=payload.interface_label,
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
        occur = TicketsFieldOccur(
            workspace_id=workspace_id,
            protocol=occur_proto,
            ticket_id=item.id,
            title=f"[Campo] {payload.title}",
            description=payload.description,
            stage="MOBILIZED",
            priority=payload.priority,
            technician_person_id=payload.technician_person_id or payload.assigned_person_id,
            depot_id=payload.pop_a_depot_id,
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

    ev = TicketsTimelineEvent(
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        event_type=payload.event_type,
        author_name=payload.author_name or author_name,
        message=payload.message,
        metadata_json=payload.metadata_json or {},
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
    now = _utcnow()
    occur = TicketsFieldOccur(
        workspace_id=workspace_id,
        protocol=protocol,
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
# CADASTROS AUXILIARES (SEGMENTOS, CANAIS, STATUS, TEMPLATES E IMPORTAÇÃO OFS)
# =============================================================================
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
