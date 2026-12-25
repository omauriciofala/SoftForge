"""Serviço do Portal do Prestador (Zero-Member): consulta, edição e upload estritamente owner-only
sem exposição de tarifas `preco_*` e com aplicação da regra de data de corte v1.0.59."""

from __future__ import annotations

import unicodedata
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.rdo.calc_service import (
    eh_evidencia_fusao,
    evidencia_media_urls,
    normalizar_codigo_elemento_mesa_canonico,
    normalizar_codigo_elemento_pop,
    normalizar_data_iso_estrita,
)
from src.slices.rdo.deps import RdoActorContext
from src.slices.rdo.fotos_service import (
    normalizar_potencia_dbm,
    upload_foto_obra,
)
from src.slices.rdo.mesa_service import (
    classificar_area_evidencia,
    formatar_data_iso_para_br,
    formatar_mensagem_bloqueio_reprovacao,
    garantir_elemento_mesa_e_fusoes,
    normalizar_data_iso_curta,
    obter_data_corte_reprovacao_elemento,
    recalcular_fusoes_dias_do_elemento,
    verificar_foto_bloqueada_por_reprovacao,
)
from src.slices.rdo.midia_nuvem import carregar_tiers_evidencias
from src.slices.rdo.models import (
    RdoEvidencia,
    RdoObra,
    RdoPessoaObra,
    RdoProjetoElemento,
)


def _normalizar_area_filtro(area: str | None) -> str | None:
    if not area or not area.strip():
        return None
    norm = (
        unicodedata.normalize("NFKD", area.strip())
        .encode("ASCII", "ignore")
        .decode("ASCII")
        .upper()
    )
    if norm in ("TODOS", "TODAS", ""):
        return None
    if norm in ("CTO", "CEO", "RESERVA"):
        return norm
    if norm in ("LANCAMENTO",):
        return "LANÇAMENTO"
    if norm in ("PENDENCIA", "PENDENCIAS"):
        return "PENDÊNCIAS"
    return norm


def _area_label_prestador(raw_area: str) -> str:
    if raw_area == "LANCAMENTO":
        return "LANÇAMENTO"
    if raw_area in ("CTO", "CEO", "RESERVA"):
        return raw_area
    return "PENDÊNCIAS"


def _require_prestador_profile(ctx: RdoActorContext) -> uuid.UUID:
    if ctx.profile is None:
        raise ForbiddenException(
            message="Perfil de prestador RDO não encontrado para este usuário."
        )
    return ctx.profile.id


def _prestador_nome_seguro(ctx: RdoActorContext) -> str:
    if ctx.profile is not None and ctx.profile.apelido_rdo and ctx.profile.apelido_rdo.strip():
        return ctx.profile.apelido_rdo.strip()
    if ctx.person is not None and ctx.person.name and ctx.person.name.strip():
        return ctx.person.name.strip()
    return (ctx.user.full_name or ctx.user.email).strip()


async def listar_evidencias_prestador(
    session: AsyncSession,
    ctx: RdoActorContext,
    *,
    obra_id: uuid.UUID | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    area: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    """Lista evidências do próprio prestador agrupadas em `CTO|CEO|RESERVA|LANÇAMENTO|PENDÊNCIAS` sem vazar tarifas."""
    profile_id = _require_prestador_profile(ctx)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)
    if d_ini and d_fim and d_ini > d_fim:
        raise AppException(
            message="Data inicial não pode ser maior que a data final.",
            status_code=400,
        )

    area_flt = _normalizar_area_filtro(area)
    busca_low = (q or "").strip().lower()

    evs_rows = (
        await session.execute(
            select(RdoEvidencia, RdoObra)
            .join(RdoObra, RdoObra.id == RdoEvidencia.obra_id)
            .where(
                RdoEvidencia.workspace_id == ctx.workspace.id,
                RdoEvidencia.prestador_profile_id == profile_id,
                RdoEvidencia.excluida.is_(False),
            )
            .order_by(
                RdoEvidencia.data_msg.desc(),
                RdoEvidencia.hora_msg.desc(),
                RdoEvidencia.created_at.desc(),
            )
        )
    ).all()
    tier_map = await carregar_tiers_evidencias(session, (ev for ev, _ in evs_rows))

    vinculadas_ids = set(
        (
            await session.execute(
                select(RdoPessoaObra.obra_id).where(
                    RdoPessoaObra.workspace_id == ctx.workspace.id,
                    RdoPessoaObra.profile_id == profile_id,
                )
            )
        )
        .scalars()
        .all()
    )
    obra_ids_relevantes = vinculadas_ids | {ev.obra_id for ev, _ in evs_rows}

    obras_map: dict[uuid.UUID, RdoObra] = {}
    mesa_set_por_obra: dict[uuid.UUID, set[str]] = {}
    mesa_fusoes_por_obra: dict[uuid.UUID, dict[str, int]] = {}
    reprovados_por_obra: dict[uuid.UUID, dict[str, dict[str, Any]]] = {}

    if obra_ids_relevantes:
        obras_objs = list(
            (
                await session.execute(
                    select(RdoObra)
                    .where(
                        RdoObra.workspace_id == ctx.workspace.id,
                        RdoObra.id.in_(obra_ids_relevantes),
                    )
                    .order_by(RdoObra.nome.asc())
                )
            )
            .scalars()
            .all()
        )
        obras_map = {ob.id: ob for ob in obras_objs}

        elems = list(
            (
                await session.execute(
                    select(RdoProjetoElemento)
                    .where(
                        RdoProjetoElemento.workspace_id == ctx.workspace.id,
                        RdoProjetoElemento.obra_id.in_(obra_ids_relevantes),
                    )
                    .order_by(RdoProjetoElemento.codigo.asc())
                )
            )
            .scalars()
            .all()
        )
        for el in elems:
            cod_canon = normalizar_codigo_elemento_mesa_canonico(el.codigo)
            if not cod_canon:
                continue
            mesa_set_por_obra.setdefault(el.obra_id, set()).add(cod_canon)
            if el.qtd_fusoes is not None:
                mesa_fusoes_por_obra.setdefault(el.obra_id, {})[cod_canon] = int(el.qtd_fusoes)
            if (el.status_conferencia or "").strip().lower() == "reprovado":
                dc = await obter_data_corte_reprovacao_elemento(session, el)
                ob_nm = obras_map[el.obra_id].nome if el.obra_id in obras_map else ""
                reprovados_por_obra.setdefault(el.obra_id, {})[cod_canon] = {
                    "elemento_id": el.id,
                    "obra_id": el.obra_id,
                    "obra_nome": ob_nm,
                    "codigo": el.codigo,
                    "tipo": el.tipo,
                    "motivo_reprovacao": (el.motivo_reprovacao or "").strip()
                    or "Sem motivo informado",
                    "data_corte": dc,
                    "data_corte_br": formatar_data_iso_para_br(dc) if dc else None,
                    "recusado_em": formatar_data_iso_para_br(el.status_atualizado_em) or "-",
                    "fotos": [],
                }

    evidencias_out: list[dict[str, Any]] = []
    ocultadas_out: list[dict[str, Any]] = []
    por_area: dict[str, int] = {
        "CTO": 0,
        "CEO": 0,
        "RESERVA": 0,
        "LANÇAMENTO": 0,
        "PENDÊNCIAS": 0,
    }
    fusoes_por_elem: dict[tuple[uuid.UUID, str], int] = {}

    for ev, ob in evs_rows:
        if obra_id is not None and ev.obra_id != obra_id:
            continue
        dt_iso = normalizar_data_iso_curta(ev.data_msg)
        if d_ini and (not dt_iso or dt_iso < d_ini):
            continue
        if d_fim and (not dt_iso or dt_iso > d_fim):
            continue

        raw_area = classificar_area_evidencia(
            ev.secao, ev.elemento, ev.nome_elemento or ev.lote
        )
        area_lbl = _area_label_prestador(raw_area)
        nome_elem = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        cod_canon = normalizar_codigo_elemento_mesa_canonico(nome_elem)
        eh_reprovado = bool(
            cod_canon and cod_canon in reprovados_por_obra.get(ev.obra_id, {})
        )

        # Elemento reprovado ou sem identificação em fusão entra em PENDÊNCIAS
        area_efetiva = (
            "PENDÊNCIAS"
            if (eh_reprovado or (area_lbl in ("CTO", "CEO") and not nome_elem))
            else area_lbl
        )

        q_fus = ev.qtd_fusoes
        if raw_area in ("CTO", "CEO") and cod_canon:
            q_mesa = mesa_fusoes_por_obra.get(ev.obra_id, {}).get(cod_canon)
            if q_mesa is not None:
                q_fus = q_mesa

        item = {
            "id": ev.id,
            "legacy_id": ev.legacy_id,
            "obra_id": ev.obra_id,
            "obra_nome": ob.nome,
            "arquivo_nome": ev.arquivo_nome,
            **evidencia_media_urls(ev, tier_map),
            "data_msg": dt_iso or ev.data_msg,
            "data_br": formatar_data_iso_para_br(dt_iso),
            "hora_msg": ev.hora_msg or "",
            "area": area_efetiva,
            "secao": ev.secao or ("lancamento" if raw_area in ("LANCAMENTO", "RESERVA") else "fusao"),
            "elemento": ev.elemento or "",
            "nome_elemento": ev.nome_elemento or "",
            "lote": ev.lote or "",
            "funcao_bobina": ev.funcao_bobina or "",
            "metro": ev.metro,
            "qtd_fusoes": q_fus,
            "mensagem": ev.mensagem or "",
            "incluir_relatorio": bool(ev.incluir_relatorio),
            "conciliado_mesa": bool(
                cod_canon and cod_canon in mesa_set_por_obra.get(ev.obra_id, set())
            ),
            "reprovado": eh_reprovado,
        }

        if eh_reprovado and cod_canon:
            reprovados_por_obra[ev.obra_id][cod_canon]["fotos"].append(item)

        if busca_low:
            haystack = " ".join(
                [
                    str(item["nome_elemento"]),
                    str(item["lote"]),
                    str(item["elemento"]),
                    str(item["mensagem"]),
                    str(item["obra_nome"]),
                    str(item["arquivo_nome"]),
                ]
            ).lower()
            if busca_low not in haystack:
                continue

        if area_flt and area_efetiva != area_flt:
            continue

        if not ev.incluir_relatorio:
            ocultadas_out.append(item)
            if eh_reprovado:
                por_area["PENDÊNCIAS"] += 1
            continue

        evidencias_out.append(item)
        por_area[area_efetiva] = por_area.get(area_efetiva, 0) + 1
        if q_fus and q_fus > 0 and not eh_reprovado and cod_canon:
            k_f = (ev.obra_id, cod_canon)
            if q_fus > fusoes_por_elem.get(k_f, 0):
                fusoes_por_elem[k_f] = q_fus

    recusados_out: list[dict[str, Any]] = []
    for ob_id_r, rep_map in reprovados_por_obra.items():
        if obra_id is not None and ob_id_r != obra_id:
            continue
        for rep_it in rep_map.values():
            if rep_it["fotos"]:
                recusados_out.append(rep_it)

    obras_out = [
        {
            "id": ob.id,
            "nome": ob.nome,
            "codigo_projeto": ob.codigo_projeto,
            "ativa": ob.ativa,
            "data_inicio": ob.data_inicio,
            "data_termino": ob.data_termino,
        }
        for ob in obras_map.values()
    ]

    return {
        "prestador": {
            "profile_id": profile_id,
            "nome": _prestador_nome_seguro(ctx),
            "login_alias": ctx.profile.login_alias if ctx.profile else None,
            "perfil": ctx.perfil,
        },
        "resumo": {
            "total_evidencias": len(evidencias_out),
            "total_ocultadas": len(ocultadas_out),
            "total_recusados": len(recusados_out),
            "total_fusoes": sum(fusoes_por_elem.values()),
            "por_area": por_area,
        },
        "obras": obras_out,
        "evidencias": evidencias_out,
        "ocultadas": ocultadas_out,
        "recusados": recusados_out,
    }


async def atualizar_evidencia_prestador(
    session: AsyncSession,
    ctx: RdoActorContext,
    evidencia_id: uuid.UUID,
    *,
    payload: dict[str, Any],
    fields_set: set[str],
) -> dict[str, Any]:
    """Permite ao prestador editar apenas sua própria evidência, aplicando regra `data_msg > data_corte`."""
    profile_id = _require_prestador_profile(ctx)
    ev = (
        await session.execute(
            select(RdoEvidencia).where(
                RdoEvidencia.id == evidencia_id,
                RdoEvidencia.workspace_id == ctx.workspace.id,
                RdoEvidencia.excluida.is_(False),
            )
        )
    ).scalar_one_or_none()
    if ev is None:
        raise NotFoundException(message="Evidência não encontrada.")
    if ev.prestador_profile_id != profile_id:
        raise ForbiddenException(message="Esta evidência pertence a outro prestador.")

    elem_val = ev.elemento
    if "elemento" in fields_set and payload.get("elemento") is not None:
        elem_val = str(payload["elemento"]).strip() or elem_val

    cand_nome = (
        str(payload.get("nome_elemento") or "").strip()
        if "nome_elemento" in fields_set
        else (ev.nome_elemento or "")
    )
    cand_lote = (
        str(payload.get("lote") or "").strip()
        if "lote" in fields_set
        else (ev.lote or "")
    )
    area_atual = classificar_area_evidencia(ev.secao, elem_val, cand_nome or cand_lote)
    secao_val = "lancamento" if area_atual in ("LANCAMENTO", "RESERVA") else "fusao"

    nome_elem = ev.nome_elemento
    lote_val = ev.lote
    if "nome_elemento" in fields_set:
        if area_atual in ("CTO", "CEO"):
            nome_elem = normalizar_codigo_elemento_pop(cand_nome) if cand_nome else None
            lote_val = nome_elem
        else:
            nome_elem = cand_nome or None
            if area_atual == "RESERVA":
                lote_val = nome_elem
    if "lote" in fields_set:
        lote_val = cand_lote or None

    cod_alvo = (nome_elem or "").strip() or (lote_val or "").strip()
    if ev.incluir_relatorio and eh_evidencia_fusao(secao_val, elem_val) and cod_alvo:
        bloqueada, data_corte, elem_rep = await verificar_foto_bloqueada_por_reprovacao(
            session, ev.obra_id, cod_alvo, ev.data_msg
        )
        if bloqueada:
            cod_lbl = elem_rep.codigo if elem_rep is not None else cod_alvo
            raise AppException(
                message=formatar_mensagem_bloqueio_reprovacao(cod_lbl, data_corte),
                status_code=400,
                code="FOTO_BLOQUEADA_REPROVACAO",
            )

    cod_antigo = normalizar_codigo_elemento_mesa_canonico(
        (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
    )
    qtd_antiga = ev.qtd_fusoes

    ev.elemento = elem_val
    ev.secao = secao_val
    ev.nome_elemento = nome_elem
    ev.lote = lote_val
    ev.auto_classificada = False

    if "funcao_bobina" in fields_set:
        ev.funcao_bobina = str(payload.get("funcao_bobina") or "").strip() or None
    if "metro" in fields_set:
        m_raw = payload.get("metro")
        if m_raw is None:
            ev.metro = None
        elif area_atual in ("LANCAMENTO", "RESERVA", "OUTROS"):
            ev.metro = round(abs(float(m_raw)), 2)
        else:
            ev.metro = normalizar_potencia_dbm(float(m_raw))
    if "qtd_fusoes" in fields_set:
        qf_raw = payload.get("qtd_fusoes")
        ev.qtd_fusoes = int(qf_raw) if (qf_raw is not None and int(qf_raw) >= 0) else None
    elif secao_val == "lancamento":
        ev.qtd_fusoes = None
    if "mensagem" in fields_set and payload.get("mensagem") is not None:
        ev.mensagem = normalizar_codigo_elemento_pop(str(payload["mensagem"]).strip())
        ev.legenda_manual = True

    await session.flush()

    cod_novo = normalizar_codigo_elemento_mesa_canonico(cod_alvo)
    liberou = False
    if secao_val == "fusao" and cod_novo:
        atualizar_qtd = (
            cod_novo == cod_antigo
            and "qtd_fusoes" in fields_set
            and ev.qtd_fusoes != qtd_antiga
        )
        res_sync = await garantir_elemento_mesa_e_fusoes(
            session,
            ctx.workspace.id,
            ev.obra_id,
            cod_novo,
            elemento_ev=ev.elemento or "",
            secao=secao_val,
            qtd_fusoes=ev.qtd_fusoes,
            atualizar_qtd_fusoes=atualizar_qtd,
            foto_ativa=bool(ev.incluir_relatorio),
            data_foto=ev.data_msg,
            foto_obj=ev,
        )
        liberou = bool(res_sync.get("liberado_de_reprovado"))
        if res_sync.get("qtd_fusoes") != ev.qtd_fusoes:
            ev.qtd_fusoes = res_sync["qtd_fusoes"]

    await session.flush()

    if secao_val == "fusao" or liberou:
        await recalcular_fusoes_dias_do_elemento(
            session,
            ctx.workspace.id,
            ev.obra_id,
            cod_novo or cod_antigo,
            datas_extras=[ev.data_msg],
            restaurar_no_rdo=liberou,
        )
        if cod_antigo and cod_antigo != cod_novo:
            await recalcular_fusoes_dias_do_elemento(
                session,
                ctx.workspace.id,
                ev.obra_id,
                cod_antigo,
                datas_extras=[ev.data_msg],
            )

    return {
        "sucesso": True,
        "id": ev.id,
        "obra_id": ev.obra_id,
        "area": _area_label_prestador(area_atual),
        "secao": ev.secao,
        "elemento": ev.elemento or "",
        "nome_elemento": ev.nome_elemento or "",
        "lote": ev.lote or "",
        "funcao_bobina": ev.funcao_bobina or "",
        "metro": ev.metro,
        "qtd_fusoes": ev.qtd_fusoes,
        "mensagem": ev.mensagem or "",
        "incluir_relatorio": bool(ev.incluir_relatorio),
        "liberado_de_reprovado": liberou,
    }


async def upload_evidencia_prestador(
    session: AsyncSession,
    ctx: RdoActorContext,
    *,
    obra_id: uuid.UUID,
    filename: str,
    raw_bytes: bytes,
    secao: str = "fusao",
    data_msg: str | None = None,
    hora_msg: str | None = None,
    legenda: str = "",
    elemento: str | None = None,
    nome_elemento: str | None = None,
    lote: str | None = None,
    funcao_bobina: str | None = None,
    metro: float | None = None,
    qtd_fusoes: int | None = None,
) -> dict[str, Any]:
    """Upload corretivo/operacional de evidência pelo próprio prestador (owner-only + regra data de corte)."""
    profile_id = _require_prestador_profile(ctx)

    # Verificar se o prestador tem vínculo com a obra (Staff sempre permitido)
    if not ctx.is_staff:
        vinculo = (
            await session.execute(
                select(RdoPessoaObra.id).where(
                    RdoPessoaObra.workspace_id == ctx.workspace.id,
                    RdoPessoaObra.obra_id == obra_id,
                    RdoPessoaObra.profile_id == profile_id,
                )
            )
        ).scalar_one_or_none()
        if vinculo is None:
            tem_ev = (
                await session.execute(
                    select(RdoEvidencia.id)
                    .where(
                        RdoEvidencia.workspace_id == ctx.workspace.id,
                        RdoEvidencia.obra_id == obra_id,
                        RdoEvidencia.prestador_profile_id == profile_id,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if tem_ev is None:
                raise ForbiddenException(
                    message="Você não está vinculado a esta obra para enviar evidências."
                )

    return await upload_foto_obra(
        session=session,
        workspace_id=ctx.workspace.id,
        obra_id=obra_id,
        filename=filename,
        raw_bytes=raw_bytes,
        uploader_user_id=ctx.user.id,
        secao=secao,
        data_msg=data_msg,
        hora_msg=hora_msg,
        legenda=legenda,
        elemento=elemento,
        nome_elemento=nome_elemento,
        lote=lote,
        funcao_bobina=funcao_bobina,
        metro=metro,
        qtd_fusoes=qtd_fusoes,
        prestador_profile_id=profile_id,
        incluir_relatorio=True,
        origem="upload",
        atualizar_trecho=False,
    )
