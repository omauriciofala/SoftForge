"""Serviço de RDO Mensal e Diário (listagem, detalhe com saldo CGM, upsert in-place e recálculo)."""

from __future__ import annotations

import datetime
import math
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.rdo.calc_service import (
    SECOES_VALORES_VALIDAS,
    aplicar_kits_e_recalcular_dia,
    calcular_aplicados_painel_obra,
    eh_evidencia_fusao,
    evidencia_media_urls,
    normalizar_codigo_elemento_pop,
    normalizar_data_iso_estrita,
    reconciliar_rdo_trechos_in_place,
    reconciliar_rdo_valores_in_place,
)
from src.slices.rdo.midia_nuvem import carregar_tiers_evidencias
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoMaterialGrade,
    RdoMensal,
    RdoObra,
    RdoPainelItem,
    RdoServicoGrade,
    RdoTrecho,
    RdoValor,
)
from src.slices.rdo.schemas import (
    RdoDiarioDetailRead,
    RdoDiarioListItem,
    RdoDiarioResumo,
    RdoDiarioUpsertRequest,
    RdoEvidenciaResumoRead,
    RdoMaterialValorItemRead,
    RdoMensalCreate,
    RdoMensalRead,
    RdoTrechoItemRead,
    RdoValorItemRead,
)
from src.slices.rdo.trecho_sync import carregar_dados_bobina


async def _ensure_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> RdoObra:
    obra = (
        await session.execute(
            select(RdoObra).where(
                RdoObra.id == obra_id,
                RdoObra.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if obra is None:
        raise NotFoundException(message="Obra RDO não encontrada.")
    return obra


async def _get_or_create_mensal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra: RdoObra,
    ano: int,
    mes: int,
    ticket: str | None = None,
) -> RdoMensal:
    mensal = (
        await session.execute(
            select(RdoMensal).where(
                RdoMensal.obra_id == obra.id,
                RdoMensal.ano == ano,
                RdoMensal.mes == mes,
            )
        )
    ).scalar_one_or_none()
    if mensal is not None:
        return mensal
    mensal = RdoMensal(
        workspace_id=workspace_id,
        obra_id=obra.id,
        ano=ano,
        mes=mes,
        ticket=(ticket or obra.ticket_padrao or "").strip() or None,
    )
    session.add(mensal)
    await session.flush()
    return mensal


async def list_mensais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> list[RdoMensalRead]:
    """Lista competências mensais de RDO da obra ordenadas da mais recente para a mais antiga."""
    await _ensure_obra(session, workspace_id, obra_id)
    mensais = list(
        (
            await session.execute(
                select(RdoMensal)
                .where(
                    RdoMensal.workspace_id == workspace_id,
                    RdoMensal.obra_id == obra_id,
                )
                .order_by(RdoMensal.ano.desc(), RdoMensal.mes.desc())
            )
        )
        .scalars()
        .all()
    )
    if not mensais:
        return []

    counts_rows = (
        await session.execute(
            select(RdoDiario.rdo_mensal_id, func.count(RdoDiario.id))
            .where(RdoDiario.obra_id == obra_id, RdoDiario.rdo_mensal_id.is_not(None))
            .group_by(RdoDiario.rdo_mensal_id)
        )
    ).all()
    counts_map = {rm_id: int(cnt) for rm_id, cnt in counts_rows if rm_id is not None}

    return [
        RdoMensalRead(
            id=m.id,
            obra_id=m.obra_id,
            ano=m.ano,
            mes=m.mes,
            ticket=m.ticket,
            total_diarios=counts_map.get(m.id, 0),
        )
        for m in mensais
    ]


async def create_mensal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    body: RdoMensalCreate,
) -> RdoMensalRead:
    """Cria uma competência mensal (ano/mês) para a obra."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    existente = (
        await session.execute(
            select(RdoMensal).where(
                RdoMensal.obra_id == obra_id,
                RdoMensal.ano == body.ano,
                RdoMensal.mes == body.mes,
            )
        )
    ).scalar_one_or_none()
    if existente is not None:
        raise AppException(
            message=f"RDO mensal {body.mes:02d}/{body.ano} já existe para esta obra.",
            status_code=409,
            code="RDO_MENSAL_DUPLICATE",
        )

    mensal = RdoMensal(
        workspace_id=workspace_id,
        obra_id=obra_id,
        ano=body.ano,
        mes=body.mes,
        ticket=(body.ticket if body.ticket is not None else obra.ticket_padrao),
    )
    session.add(mensal)
    await session.flush()
    return RdoMensalRead(
        id=mensal.id,
        obra_id=mensal.obra_id,
        ano=mensal.ano,
        mes=mensal.mes,
        ticket=mensal.ticket,
        total_diarios=0,
    )


async def list_dias_com_registro(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> list[str]:
    """Dias com produção, evidência ativa ou sem produção; cadastro vazio não conta.

    A evidência vale mesmo sem RDO salvo no dia, caso das fotos recebidas pelo WhatsApp.
    """
    await _ensure_obra(session, workspace_id, obra_id)
    diarios = select(RdoDiario.data).where(
        RdoDiario.workspace_id == workspace_id,
        RdoDiario.obra_id == obra_id,
        or_(
            RdoDiario.sem_producao.is_(True),
            select(RdoTrecho.id).where(RdoTrecho.rdo_diario_id == RdoDiario.id).exists(),
            select(RdoValor.id)
            .where(RdoValor.rdo_diario_id == RdoDiario.id, RdoValor.quantidade != 0)
            .exists(),
        ),
    )
    evidencias = select(RdoEvidencia.data_msg).where(
        RdoEvidencia.workspace_id == workspace_id,
        RdoEvidencia.obra_id == obra_id,
        RdoEvidencia.excluida.is_(False),
        RdoEvidencia.data_msg.is_not(None),
    )
    linhas = (await session.execute(diarios.union(evidencias))).scalars().all()
    return sorted({str(d).strip()[:10] for d in linhas if d and str(d).strip()})


async def list_diarios(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    ano: int | None = None,
    mes: int | None = None,
) -> list[RdoDiarioListItem]:
    """Lista RDOs diários da obra com resumos operacionais (filtráveis por ano e mês)."""
    await _ensure_obra(session, workspace_id, obra_id)

    stmt = (
        select(RdoDiario)
        .where(
            RdoDiario.workspace_id == workspace_id,
            RdoDiario.obra_id == obra_id,
        )
        .order_by(RdoDiario.data.desc(), RdoDiario.created_at.desc())
    )
    if ano is not None and mes is not None:
        prefix = f"{ano:04d}-{mes:02d}-"
        stmt = stmt.where(RdoDiario.data.like(f"{prefix}%"))
    elif ano is not None:
        stmt = stmt.where(RdoDiario.data.like(f"{ano:04d}-%"))

    diarios = list((await session.execute(stmt)).scalars().all())
    if mes is not None and ano is None:
        mes_seg = f"-{mes:02d}-"
        diarios = [d for d in diarios if d.data and mes_seg in d.data]

    if not diarios:
        return []

    diario_ids = [d.id for d in diarios]
    datas_list = [str(d.data).strip()[:10] for d in diarios if d.data]

    trechos_rows = list(
        (
            await session.execute(
                select(RdoTrecho).where(RdoTrecho.rdo_diario_id.in_(diario_ids))
            )
        )
        .scalars()
        .all()
    )
    trechos_by_diario: dict[uuid.UUID, list[RdoTrecho]] = defaultdict(list)
    for t in trechos_rows:
        trechos_by_diario[t.rdo_diario_id].append(t)

    val_1_1_rows = (
        await session.execute(
            select(RdoValor.rdo_diario_id, RdoValor.quantidade).where(
                RdoValor.rdo_diario_id.in_(diario_ids),
                RdoValor.secao == "fusao_servico",
                func.trim(RdoValor.codigo) == "1.1",
            )
        )
    ).all()
    fusoes_1_1_by_diario: dict[uuid.UUID, float] = {
        did: float(qtd or 0.0) for did, qtd in val_1_1_rows
    }

    ev_counts_by_data: dict[str, int] = {}
    if datas_list:
        ev_rows = (
            await session.execute(
                select(RdoEvidencia.data_msg, func.count(RdoEvidencia.id))
                .where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.data_msg.in_(datas_list),
                )
                .group_by(RdoEvidencia.data_msg)
            )
        ).all()
        ev_counts_by_data = {str(dt): int(cnt) for dt, cnt in ev_rows if dt}

    resultado: list[RdoDiarioListItem] = []
    for d in diarios:
        trs = trechos_by_diario.get(d.id, [])
        tr_lanc = [t for t in trs if t.secao == "lancamento"]
        tr_fus = [t for t in trs if t.secao == "fusao"]
        metros_lanc = sum(
            float(t.quantidade)
            if float(t.quantidade or 0.0) > 0
            else abs(float(t.metro_inicio or 0.0) - float(t.metro_fim or 0.0))
            for t in tr_lanc
        )
        fusoes_tr = sum(float(t.quantidade or 0.0) for t in tr_fus)
        total_fusoes = fusoes_1_1_by_diario.get(d.id, fusoes_tr)
        dt_str = str(d.data or "").strip()[:10]
        resultado.append(
            RdoDiarioListItem(
                id=d.id,
                obra_id=d.obra_id,
                rdo_mensal_id=d.rdo_mensal_id,
                data=dt_str,
                dia=d.dia,
                sem_producao=bool(d.sem_producao),
                motivo_sem_producao=d.motivo_sem_producao,
                observacoes=d.observacoes,
                total_trechos_lancamento=len(tr_lanc),
                total_trechos_fusao=len(tr_fus),
                total_fusoes=float(total_fusoes),
                total_metros_lancamento=float(metros_lanc),
                total_evidencias=ev_counts_by_data.get(dt_str, 0),
            )
        )
    return resultado


async def _calcular_saldos_cgm_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> dict[str, float]:
    aplicados_map = await calcular_aplicados_painel_obra(session, obra_id)
    painel_rows = list(
        (
            await session.execute(
                select(RdoPainelItem).where(
                    RdoPainelItem.workspace_id == workspace_id,
                    RdoPainelItem.obra_id == obra_id,
                )
            )
        )
        .scalars()
        .all()
    )
    saldos: dict[str, float] = {}
    for p in painel_rows:
        sap = (p.codigo_sap or "").strip().upper()
        if not sap:
            continue
        entradas_liq = (
            float(p.e1 or 0.0)
            + float(p.e2 or 0.0)
            + float(p.e3 or 0.0)
            + float(p.e4 or 0.0)
            + float(p.t_ent1 or 0.0)
            + float(p.t_ent2 or 0.0)
        ) - (float(p.t_sai1 or 0.0) + float(p.t_sai2 or 0.0) + float(p.dev or 0.0))
        saldos[sap] = entradas_liq - float(aplicados_map.get(sap, 0.0))
    return saldos


async def get_diario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    data_iso: str,
) -> RdoDiarioDetailRead:
    """Retorna payload completo do RDO diário (cabeçalho, valores, materiais com saldo CGM, trechos, evidências e resumo)."""
    data_norm = normalizar_data_iso_estrita(data_iso, campo="data_iso", obrigatorio=True)
    assert data_norm is not None
    dt = datetime.date.fromisoformat(data_norm)
    await _ensure_obra(session, workspace_id, obra_id)

    diario = (
        await session.execute(
            select(RdoDiario).where(
                RdoDiario.workspace_id == workspace_id,
                RdoDiario.obra_id == obra_id,
                RdoDiario.data == data_norm,
            )
        )
    ).scalar_one_or_none()

    valores_db: list[RdoValor] = []
    trechos_db: list[RdoTrecho] = []
    if diario is not None:
        valores_db = list(
            (
                await session.execute(
                    select(RdoValor)
                    .where(RdoValor.rdo_diario_id == diario.id)
                    .order_by(RdoValor.excel_row.asc(), RdoValor.created_at.asc(), RdoValor.id.asc())
                )
            )
            .scalars()
            .all()
        )
        trechos_db = list(
            (
                await session.execute(
                    select(RdoTrecho)
                    .where(RdoTrecho.rdo_diario_id == diario.id)
                    .order_by(RdoTrecho.ordem_item.asc(), RdoTrecho.id.asc())
                )
            )
            .scalars()
            .all()
        )

    # Indexar valores salvos por (secao, codigo_upper)
    salvos_por_chave: dict[tuple[str, str], RdoValor] = {}
    for v in valores_db:
        cod = (v.codigo or "").strip().upper()
        if cod:
            prev = salvos_por_chave.get((v.secao, cod))
            if prev is None or float(v.quantidade or 0.0) > 0:
                salvos_por_chave[(v.secao, cod)] = v

    saldos_cgm = await _calcular_saldos_cgm_obra(session, workspace_id, obra_id)

    srvs_grade = list(
        (
            await session.execute(
                select(RdoServicoGrade)
                .where(
                    RdoServicoGrade.workspace_id == workspace_id,
                    RdoServicoGrade.ativo.is_(True),
                )
                .order_by(RdoServicoGrade.ordem.asc(), RdoServicoGrade.id.asc())
            )
        )
        .scalars()
        .all()
    )
    mats_grade = list(
        (
            await session.execute(
                select(RdoMaterialGrade)
                .where(
                    RdoMaterialGrade.workspace_id == workspace_id,
                    RdoMaterialGrade.ativo.is_(True),
                )
                .order_by(RdoMaterialGrade.ordem.asc(), RdoMaterialGrade.id.asc())
            )
        )
        .scalars()
        .all()
    )

    valores_lancamento: list[RdoValorItemRead] = []
    valores_fusao: list[RdoValorItemRead] = []
    materiais_lancamento: list[RdoMaterialValorItemRead] = []
    materiais_fusao: list[RdoMaterialValorItemRead] = []
    incluidos: set[tuple[str, str]] = set()

    for sg in srvs_grade:
        sec = "lancamento_servico" if sg.tipo == "lancamento" else "fusao_servico"
        cod = (sg.lpu or "").strip()
        cod_up = cod.upper()
        salvo = salvos_por_chave.get((sec, cod_up)) if cod_up else None
        if cod_up:
            incluidos.add((sec, cod_up))
        item_srv = RdoValorItemRead(
            id=salvo.id if salvo is not None else None,
            secao=sec,
            codigo=cod,
            descricao=sg.descricao,
            unidade=sg.unidade,
            quantidade=float(salvo.quantidade or 0.0) if salvo is not None else 0.0,
            excel_row=int(sg.excel_row or 0),
            col_qtd=sg.col_qtd or "",
            servico_mestre_id=sg.servico_mestre_id,
        )
        if sec == "lancamento_servico":
            valores_lancamento.append(item_srv)
        else:
            valores_fusao.append(item_srv)

    for mg in mats_grade:
        sec = "lancamento_material" if mg.tipo == "lancamento" else "fusao_material"
        cod = (mg.codigo_sap or "").strip().upper()
        salvo = salvos_por_chave.get((sec, cod)) if cod else None
        if cod:
            incluidos.add((sec, cod))
        saldo_val = float(saldos_cgm.get(cod, 0.0))
        item_mat = RdoMaterialValorItemRead(
            id=salvo.id if salvo is not None else None,
            secao=sec,
            codigo=cod,
            descricao=mg.descricao,
            unidade=mg.unidade,
            quantidade=float(salvo.quantidade or 0.0) if salvo is not None else 0.0,
            excel_row=int(mg.excel_row or 0),
            col_qtd=mg.col_qtd or "",
            material_mestre_id=mg.material_mestre_id,
            saldo_cgm=saldo_val,
            deficitario=saldo_val < 0.0,
        )
        if sec == "lancamento_material":
            materiais_lancamento.append(item_mat)
        else:
            materiais_fusao.append(item_mat)

    # Incluir valores salvos no dia cujo código ainda não estava na grade (evita perda silenciosa)
    for v in valores_db:
        cod = (v.codigo or "").strip()
        cod_up = cod.upper()
        if cod_up and (v.secao, cod_up) in incluidos:
            continue
        if cod_up:
            incluidos.add((v.secao, cod_up))
        if v.secao == "lancamento_servico":
            valores_lancamento.append(
                RdoValorItemRead(
                    id=v.id,
                    secao=v.secao,
                    codigo=cod,
                    descricao=v.descricao or "",
                    unidade=v.unidade or "",
                    quantidade=float(v.quantidade or 0.0),
                    excel_row=int(v.excel_row or 0),
                    col_qtd=v.col_qtd or "",
                    servico_mestre_id=v.servico_mestre_id,
                )
            )
        elif v.secao == "fusao_servico":
            valores_fusao.append(
                RdoValorItemRead(
                    id=v.id,
                    secao=v.secao,
                    codigo=cod,
                    descricao=v.descricao or "",
                    unidade=v.unidade or "",
                    quantidade=float(v.quantidade or 0.0),
                    excel_row=int(v.excel_row or 0),
                    col_qtd=v.col_qtd or "",
                    servico_mestre_id=v.servico_mestre_id,
                )
            )
        elif v.secao in ("lancamento_material", "fusao_material"):
            saldo_val = float(saldos_cgm.get(cod_up, 0.0))
            item_extra = RdoMaterialValorItemRead(
                id=v.id,
                secao=v.secao,
                codigo=cod_up or cod,
                descricao=v.descricao or "",
                unidade=v.unidade or "UND",
                quantidade=float(v.quantidade or 0.0),
                excel_row=int(v.excel_row or 0),
                col_qtd=v.col_qtd or "",
                material_mestre_id=v.material_mestre_id,
                saldo_cgm=saldo_val,
                deficitario=saldo_val < 0.0,
            )
            if v.secao == "lancamento_material":
                materiais_lancamento.append(item_extra)
            else:
                materiais_fusao.append(item_extra)

    # Trechos
    trechos_lancamento: list[RdoTrechoItemRead] = []
    trechos_fusao: list[RdoTrechoItemRead] = []
    for t in trechos_db:
        tr_read = RdoTrechoItemRead(
            id=t.id,
            secao=t.secao,
            ordem_item=int(t.ordem_item or 0),
            excel_row=int(t.excel_row or 0),
            col_lado=t.col_lado or "",
            prestador_profile_id=t.prestador_profile_id,
            lote_cabo_id=t.lote_cabo_id,
            projeto_elemento_id=t.projeto_elemento_id,
            lote=t.lote,
            bobina=t.bobina,
            metro_inicio=float(t.metro_inicio or 0.0),
            metro_fim=float(t.metro_fim or 0.0),
            cx_de=t.cx_de,
            cx_de_num=t.cx_de_num,
            cx_ate=t.cx_ate,
            cx_ate_num=t.cx_ate_num,
            quantidade=float(t.quantidade or 0.0),
            caixa=t.caixa,
        )
        if t.secao == "fusao":
            trechos_fusao.append(tr_read)
        else:
            trechos_lancamento.append(tr_read)

    # Evidências do dia
    ev_stmt = select(RdoEvidencia).where(
        RdoEvidencia.obra_id == obra_id,
        RdoEvidencia.excluida.is_(False),
        RdoEvidencia.data_msg == data_norm,
    )
    evs_db = list(
        (await session.execute(ev_stmt.order_by(RdoEvidencia.hora_msg.asc(), RdoEvidencia.id.asc())))
        .scalars()
        .all()
    )
    evs_db.sort(
        key=lambda e: (
            e.posicao if (e.posicao is not None and e.posicao > 0) else 999999,
            str(e.hora_msg or ""),
            str(e.id),
        )
    )
    evidencias_lancamento: list[RdoEvidenciaResumoRead] = []
    evidencias_fusao: list[RdoEvidenciaResumoRead] = []
    tier_map = await carregar_tiers_evidencias(session, evs_db)
    bobinas = await carregar_dados_bobina(session, workspace_id, obra_id, evs_db)
    for ev in evs_db:
        sec_ev = "fusao" if eh_evidencia_fusao(ev.secao, ev.elemento) else "lancamento"
        nome_elem = (ev.nome_elemento or "").strip()
        if not nome_elem and sec_ev == "fusao" and ev.lote:
            nome_elem = ev.lote.strip()
        legenda = nome_elem or (ev.mensagem or "").strip() or ev.arquivo_nome
        ev_read = RdoEvidenciaResumoRead(
            id=ev.id,
            secao=sec_ev,
            arquivo_nome=ev.arquivo_nome,
            **evidencia_media_urls(ev, tier_map),
            elemento=ev.elemento,
            nome_elemento=nome_elem or None,
            lote=ev.lote,
            funcao_bobina=ev.funcao_bobina,
            metro=ev.metro,
            qtd_fusoes=ev.qtd_fusoes,
            mensagem=ev.mensagem,
            legenda=legenda,
            data_msg=ev.data_msg,
            hora_msg=ev.hora_msg,
            remetente=ev.remetente,
            incluir_relatorio=bool(ev.incluir_relatorio),
            posicao=ev.posicao,
            origem=ev.origem,
            prestador_profile_id=ev.prestador_profile_id,
            **bobinas.get(ev.id, {}),
        )
        if sec_ev == "fusao":
            evidencias_fusao.append(ev_read)
        else:
            evidencias_lancamento.append(ev_read)

    # Resumo
    total_metros_lanc = sum(
        t.quantidade if t.quantidade > 0 else abs(t.metro_inicio - t.metro_fim)
        for t in trechos_lancamento
    )
    srv_1_1 = next((v.quantidade for v in valores_fusao if v.codigo.strip() == "1.1"), None)
    total_fusoes = (
        float(srv_1_1)
        if srv_1_1 is not None
        else sum(float(t.quantidade or 0.0) for t in trechos_fusao)
    )
    deficitarios_count = sum(
        1 for m in (materiais_lancamento + materiais_fusao) if m.deficitario
    )
    resumo = RdoDiarioResumo(
        total_trechos_lancamento=len(trechos_lancamento),
        total_trechos_fusao=len(trechos_fusao),
        total_metros_lancamento=float(total_metros_lanc),
        total_fusoes=float(total_fusoes),
        total_evidencias_lancamento=len(evidencias_lancamento),
        total_evidencias_fusao=len(evidencias_fusao),
        total_evidencias=len(evidencias_lancamento) + len(evidencias_fusao),
        materiais_deficitarios=deficitarios_count,
    )

    return RdoDiarioDetailRead(
        id=diario.id if diario is not None else None,
        obra_id=obra_id,
        rdo_mensal_id=diario.rdo_mensal_id if diario is not None else None,
        data=data_norm,
        dia=dt.day,
        sem_producao=bool(diario.sem_producao) if diario is not None else False,
        motivo_sem_producao=diario.motivo_sem_producao if diario is not None else None,
        observacoes=diario.observacoes if diario is not None else None,
        valores_lancamento=valores_lancamento,
        valores_fusao=valores_fusao,
        materiais_lancamento=materiais_lancamento,
        materiais_fusao=materiais_fusao,
        trechos_lancamento=trechos_lancamento,
        trechos_fusao=trechos_fusao,
        evidencias_lancamento=evidencias_lancamento,
        evidencias_fusao=evidencias_fusao,
        resumo=resumo,
    )


async def _get_or_create_diario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra: RdoObra,
    data_norm: str,
    *,
    user_id: uuid.UUID | None = None,
) -> RdoDiario:
    dt = datetime.date.fromisoformat(data_norm)
    mensal = await _get_or_create_mensal(session, workspace_id, obra, dt.year, dt.month)
    diario = (
        await session.execute(
            select(RdoDiario).where(
                RdoDiario.workspace_id == workspace_id,
                RdoDiario.obra_id == obra.id,
                RdoDiario.data == data_norm,
            )
        )
    ).scalar_one_or_none()
    if diario is None:
        diario = RdoDiario(
            workspace_id=workspace_id,
            obra_id=obra.id,
            rdo_mensal_id=mensal.id,
            data=data_norm,
            dia=dt.day,
            atualizado_por_user_id=user_id,
        )
        session.add(diario)
        await session.flush()
    else:
        diario.rdo_mensal_id = mensal.id
        diario.dia = dt.day
        if user_id is not None:
            diario.atualizado_por_user_id = user_id
    return diario


async def upsert_diario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    data_iso: str,
    body: RdoDiarioUpsertRequest,
    *,
    user_id: uuid.UUID | None = None,
) -> RdoDiarioDetailRead:
    """Salva cabeçalho do RDO diário, reconcilia trechos e valores in-place e opcionalmente recalcula kits."""
    data_norm = normalizar_data_iso_estrita(data_iso, campo="data_iso", obrigatorio=True)
    assert data_norm is not None
    obra = await _ensure_obra(session, workspace_id, obra_id)
    diario = await _get_or_create_diario(
        session, workspace_id, obra, data_norm, user_id=user_id
    )

    diario.sem_producao = bool(body.sem_producao)
    diario.motivo_sem_producao = body.motivo_sem_producao
    diario.observacoes = body.observacoes

    if body.trechos is not None:
        trechos_norm: list[dict[str, Any]] = []
        lanc_validos = [
            t
            for t in body.trechos
            if t.secao == "lancamento"
            and (
                t.prestador_profile_id
                or (t.lote and t.lote.strip())
                or (t.bobina and t.bobina.strip())
                or float(t.metro_inicio or 0.0) != 0.0
                or float(t.metro_fim or 0.0) != 0.0
                or (t.cx_de and t.cx_de.strip())
                or (t.cx_ate and t.cx_ate.strip())
                or float(t.quantidade or 0.0) != 0.0
            )
        ]
        for idx, t in enumerate(lanc_validos[:20]):
            lado = "col1" if idx < 10 else "col2"
            row_idx = (21 + idx) if idx < 10 else (21 + (idx - 10))
            m_ini = float(t.metro_inicio or 0.0)
            m_fim = float(t.metro_fim or 0.0)
            qtd = (
                float(t.quantidade)
                if (t.quantidade is not None and float(t.quantidade) > 0)
                else abs(m_ini - m_fim)
            )
            trechos_norm.append(
                {
                    "secao": "lancamento",
                    "ordem_item": idx + 1,
                    "excel_row": row_idx,
                    "col_lado": lado,
                    "prestador_profile_id": t.prestador_profile_id,
                    "lote_cabo_id": t.lote_cabo_id,
                    "projeto_elemento_id": t.projeto_elemento_id,
                    "lote": (t.lote or "").strip(),
                    "bobina": (t.bobina or "").strip(),
                    "metro_inicio": m_ini,
                    "metro_fim": m_fim,
                    "cx_de": (t.cx_de or "").strip(),
                    "cx_de_num": (t.cx_de_num or "").strip(),
                    "cx_ate": (t.cx_ate or "").strip(),
                    "cx_ate_num": (t.cx_ate_num or "").strip(),
                    "quantidade": qtd,
                    "caixa": (t.caixa or "").strip(),
                }
            )

        fus_planilha: list[dict[str, Any]] = []
        fus_excedentes: list[dict[str, Any]] = []
        for t in body.trechos:
            if t.secao != "fusao":
                continue
            cx = normalizar_codigo_elemento_pop((t.caixa or "").strip())
            qtd_f = float(t.quantidade or 0.0)
            if not cx and qtd_f <= 0:
                continue
            entry = {
                "caixa": cx,
                "quantidade": qtd_f,
                "prestador_profile_id": t.prestador_profile_id,
                "projeto_elemento_id": t.projeto_elemento_id,
            }
            if (t.col_lado or "").strip().lower() == "excedente" or len(fus_planilha) >= 40:
                fus_excedentes.append(entry)
            else:
                fus_planilha.append(entry)

        ordem_fus = 0
        for idx, f in enumerate(fus_planilha[:40]):
            ordem_fus += 1
            if idx < 10:
                lado, row_idx = "col1", 21 + idx
            elif idx < 20:
                lado, row_idx = "col2", 21 + (idx - 10)
            elif idx < 30:
                lado, row_idx = "col3", 21 + (idx - 20)
            else:
                lado, row_idx = "col4", 21 + (idx - 30)
            trechos_norm.append(
                {
                    "secao": "fusao",
                    "ordem_item": ordem_fus,
                    "excel_row": row_idx,
                    "col_lado": lado,
                    "prestador_profile_id": f["prestador_profile_id"],
                    "projeto_elemento_id": f["projeto_elemento_id"],
                    "quantidade": f["quantidade"],
                    "caixa": f["caixa"],
                }
            )

        for idx_exc, f_exc in enumerate(fus_excedentes):
            ordem_fus += 1
            trechos_norm.append(
                {
                    "secao": "fusao",
                    "ordem_item": ordem_fus,
                    "excel_row": 41 + idx_exc,
                    "col_lado": "excedente",
                    "prestador_profile_id": f_exc["prestador_profile_id"],
                    "projeto_elemento_id": f_exc["projeto_elemento_id"],
                    "quantidade": f_exc["quantidade"],
                    "caixa": f_exc["caixa"],
                }
            )

        await reconciliar_rdo_trechos_in_place(session, workspace_id, diario.id, trechos_norm)

    if body.valores is not None:
        valores_dedup: list[dict[str, Any]] = []
        chaves_vistas: dict[tuple[str, str], int] = {}
        for v in body.valores:
            sec = v.secao.strip()
            if sec not in SECOES_VALORES_VALIDAS:
                raise AppException(
                    message=f"Seção de valor inválida: '{sec}'.",
                    status_code=400,
                    code="INVALID_VALOR_SECAO",
                )
            qtd_v = float(v.quantidade)
            if sec in ("lancamento_material", "fusao_material") and qtd_v > 0:
                qtd_v = float(math.ceil(qtd_v))
            cod_clean = (v.codigo or "").strip()
            item_dict: dict[str, Any] = {
                "secao": sec,
                "codigo": cod_clean,
                "descricao": (v.descricao or "").strip(),
                "unidade": (v.unidade or "").strip(),
                "quantidade": qtd_v,
                "excel_row": int(v.excel_row or 0),
                "col_qtd": (v.col_qtd or "").strip(),
                "servico_mestre_id": v.servico_mestre_id,
                "material_mestre_id": v.material_mestre_id,
            }
            if cod_clean:
                chave_d = (sec, cod_clean.upper())
                if chave_d in chaves_vistas:
                    idx_prev = chaves_vistas[chave_d]
                    if qtd_v > 0 or valores_dedup[idx_prev]["quantidade"] == 0:
                        valores_dedup[idx_prev] = item_dict
                    continue
                chaves_vistas[chave_d] = len(valores_dedup)
            valores_dedup.append(item_dict)

        await reconciliar_rdo_valores_in_place(session, workspace_id, diario.id, valores_dedup)

    if body.recalcular_kits:
        await aplicar_kits_e_recalcular_dia(session, obra_id, diario)

    await session.flush()
    return await get_diario(session, workspace_id, obra_id, data_norm)


async def recalcular_diario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    data_iso: str,
    *,
    user_id: uuid.UUID | None = None,
) -> RdoDiarioDetailRead:
    """Força recálculo completo de kits, serviços (3.1, 1.1) e materiais do dia."""
    data_norm = normalizar_data_iso_estrita(data_iso, campo="data_iso", obrigatorio=True)
    assert data_norm is not None
    obra = await _ensure_obra(session, workspace_id, obra_id)
    diario = await _get_or_create_diario(
        session, workspace_id, obra, data_norm, user_id=user_id
    )
    await aplicar_kits_e_recalcular_dia(session, obra_id, diario)
    await session.flush()
    return await get_diario(session, workspace_id, obra_id, data_norm)
