"""Motor de cálculo, normalização POP, contagem única de fusões e reconciliação in-place do RDO."""

from __future__ import annotations

import datetime
import math
import re
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoKitFusao,
    RdoKitFusaoMaterial,
    RdoKitFusaoServico,
    RdoKitLancamento,
    RdoKitLancamentoMaterial,
    RdoKitLancamentoServico,
    RdoLoteCabo,
    RdoMaterialGrade,
    RdoMaterialMestre,
    RdoProjetoElemento,
    RdoServicoGrade,
    RdoServicoGradeMaterial,
    RdoServicoMestre,
    RdoTipoCabo,
    RdoTipoCaboMaterial,
    RdoTrecho,
    RdoValor,
)

_TRAVESSOES_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]")

ELEMENTOS_FUSAO_PREFIXOS = (
    "Caixa de Emenda",
    "CEO",
    "DIO",
    "CTO",
    "CEOLR",
    "CEOSP",
    "Fus",
)

MAPA_SUBTIPOS_FUSAO_LEGADOS: dict[str, str] = {
    "CTO - Instalação": "CTO - Identificação da Caixa",
    "CTO - Geral": "CTO - Panorâmica / Poste",
    "CEOLR - Instalação": "CEOLR - Identificação da Caixa",
    "CEOLR - Fusão de Fibras": "CEOLR - Bandeja de Fusão / Emenda",
    "CEOLR - Geral": "CEOLR - Panorâmica / Poste",
    "CEOSP - Instalação": "CEOSP - Identificação da Caixa",
    "CEOSP - Fusão de Fibras": "CEOSP - Sangria de Tubo Loose / Splitter",
    "CEOSP - Geral": "CEOSP - Panorâmica / Poste",
    "DIO - Instalação": "DIO - Distribuidor Interno Óptico",
    "DIO - Fusão e Conectorização": "DIO - Bandeja de Fusão",
    "DIO - Geral": "DIO - Bandeja de Fusão",
}

SECOES_VALORES_VALIDAS = frozenset(
    {
        "lancamento_servico",
        "lancamento_material",
        "fusao_servico",
        "fusao_material",
    }
)


def normalizar_data_iso_estrita(
    valor: str | None,
    *,
    campo: str = "data",
    obrigatorio: bool = True,
) -> str | None:
    """Valida e normaliza data estritamente em `YYYY-MM-DD` dentro de `1990..2100`."""
    bruto = str(valor or "").strip()
    if not bruto:
        if obrigatorio:
            raise AppException(
                message=f"Campo '{campo}' é obrigatório no formato YYYY-MM-DD.",
                status_code=400,
                code="INVALID_DATE",
            )
        return None

    iso_cand = bruto[:10]
    if len(iso_cand) != 10 or iso_cand[4] != "-" or iso_cand[7] != "-":
        raise AppException(
            message=f"Campo '{campo}' inválido ('{bruto}'). Use o formato YYYY-MM-DD.",
            status_code=400,
            code="INVALID_DATE",
        )
    try:
        dt = datetime.date.fromisoformat(iso_cand)
    except ValueError as exc:
        raise AppException(
            message=f"Campo '{campo}' contém data inválida ('{bruto}').",
            status_code=400,
            code="INVALID_DATE",
        ) from exc

    if not (1990 <= dt.year <= 2100):
        raise AppException(
            message=f"Campo '{campo}' fora do intervalo permitido (1990..2100): '{bruto}'.",
            status_code=400,
            code="DATE_OUT_OF_RANGE",
        )
    return dt.isoformat()


def normalizar_codigo_elemento_pop(texto: str) -> str:
    """Padroniza códigos de elementos POP (CTO/CEO/DIO) com 100% de paridade ao legado.

    Converte a letra `O` para `0` em sufixos numéricos (ex.: POPO1 -> POP01, SPO2 -> SP02,
    FHO1 -> FH01, RO2 -> R02, CO4 -> C04), preenche zero à esquerda em dígitos únicos
    (C1 -> C01), remove zeros extras (C019 -> C19) e corrige variações de digitação.
    """
    if not texto:
        return texto
    s_base = _TRAVESSOES_RE.sub("-", texto)
    u = s_base.upper()
    if not any(
        k in u
        for k in (
            "POP",
            "P0P",
            "FHO",
            "SPO",
            "CEOSP",
            "CEOLR",
            "RO1",
            "RO2",
            "RO3",
            "RO4",
            "CO1",
            "CO2",
            "CO3",
            "CO4",
            "CO5",
            "CO6",
            "CO7",
            "CO8",
            "CO9",
            "PO0",
            "PO3",
            "PO4",
        )
    ):
        return s_base

    s = s_base
    s = re.sub(r"\bP0P(?=[0-9O])", "POP", s, flags=re.IGNORECASE)
    s = re.sub(r"^\s*<\s*(?=POP)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"(?<=[:\s])<\s*(?=POP)", "", s, flags=re.IGNORECASE)

    s = re.sub(
        r"\bPOP[O0]*[1T]?(?:\s*[-.]\s*|\s+)?(?:FH|EH)(?:[O0H]*([1-9]\d*)|[OH]*(0+))(?=\s*[-.]|\b)",
        lambda m: f"POP01-FH{int(m.group(1) or m.group(2) or '0'):02d}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\bPOP(0*O(?:0*O)*\d+)\b",
        lambda m: f"POP{int(m.group(1).upper().replace('O', '0')):02d}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\bPOP\s+((?:0*O)*\d+)(?=\s*[-.])",
        lambda m: f"POP{int(m.group(1).upper().replace('O', '0')):02d}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"(POP\d+\s*[-.]\s*)FH\s*-\s*([O0]?\d+)", r"\1FH\2", s, flags=re.IGNORECASE)
    s = re.sub(r"-\s*P[O0]\s+(\d+)\s*-", r"-P0\1-", s, flags=re.IGNORECASE)
    s = re.sub(r"-(L\d+(?:\.\d+)?)\s+(P[O0]?\d+)(?=-)", r"-\2-\1", s, flags=re.IGNORECASE)
    s = re.sub(r"-(P[O0]?\d+)(L\d+[./]\d+)(R[O0]?\d+)", r"-\1-\2-\3", s, flags=re.IGNORECASE)
    s = re.sub(r"-(L\d+)/(\d+)(?=-)", r"-\1.\2", s, flags=re.IGNORECASE)
    s = re.sub(r"-(P[O0]?\d+)-1(\d\.\d)-(R[O0]?\d+)", r"-\1-L\2-\3", s, flags=re.IGNORECASE)
    s = re.sub(r"-(R[O0]?\d+)-0(\d{2})\b", r"-\1-C\2", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d+)COTS\b", r"\1CTOS", s, flags=re.IGNORECASE)
    s = re.sub(r"/(?:\s+)(?=LR\d)", "/", s, flags=re.IGNORECASE)

    def _fix_pop_token(match: re.Match[str]) -> str:
        tok = match.group(0).upper()
        tok = re.sub(r"\s*-\s*", "-", tok)
        tok = re.sub(
            r"\.(?=(?:FH|P[O0]?\d|L[O0]?\d|R[O0]?\d|C[O0]?\d|CEO|CTO|DIO|SP[O0]?\d|LR[O0]?\d))",
            "-",
            tok,
        )
        parts = tok.split("-")
        fixed_parts: list[str] = []
        for p in parts:
            subparts = p.split("/")
            fixed_sub: list[str] = []
            for sp in subparts:
                m_seg = re.match(
                    r"^(POP|CEOSP|CEOLR|CEO|CTO|DIO|FH|SP|LR|P|L|R|C|B)([0-9O.]+)$",
                    sp,
                )
                if m_seg:
                    pref, num = m_seg.group(1), m_seg.group(2).replace("O", "0")
                    if re.match(r"^0+\d{2}$", num):
                        num = num[-2:]
                    if pref in ("POP", "FH", "P", "R", "C", "SP") and re.match(r"^\d$", num):
                        num = f"0{num}"
                    if pref == "L":
                        num = re.sub(r"^0+(\d+\.\d+)$", r"\1", num)
                    sp = f"{pref}{num}"
                fixed_sub.append(sp)
            fixed_parts.append("/".join(fixed_sub))
        return "-".join(fixed_parts)

    s = re.sub(
        r"POP[0-9O]+(?:\s*[-.]\s*(?:FH|P|L|R|C|CEO|CTO|DIO|SP|LR|B)[A-Za-z0-9./]*)+",
        _fix_pop_token,
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\b(POP|FH|SP|CEO|CTO|DIO)O+(\d+)\b",
        lambda m: f"{m.group(1).upper()}{int(m.group(2)):02d}",
        s,
        flags=re.IGNORECASE,
    )
    return s


def normalizar_codigo_elemento_mesa_canonico(codigo: str | None) -> str:
    """Normaliza código de elemento para chave única canônica da obra (sem espaços extras/travessões)."""
    if not codigo:
        return ""
    s = _TRAVESSOES_RE.sub("-", str(codigo))
    s = re.sub(r"[\t,;]+", "", s).strip()
    if not s:
        return ""
    s = normalizar_codigo_elemento_pop(s)
    return (s or "").strip().upper()


def eh_evidencia_fusao(secao: str | None, elemento: str | None) -> bool:
    """Identifica se uma evidência pertence à seção de Fusão/Elementos."""
    sec = (secao or "").strip().lower()
    if sec == "lancamento":
        return False
    if sec == "fusao":
        return True
    el = (elemento or "").strip().upper()
    return (
        el.startswith("CTO")
        or el.startswith("CEO")
        or el.startswith("DIO")
        or el.startswith("CAIXA DE EMENDA")
        or el.startswith("FUS")
    )


def normalizar_subtipo_fusao(elem: str | None) -> str:
    """Mapeia subtipos legados de evidências de fusão para o nome canônico de kit."""
    s = str(elem or "").strip()
    return MAPA_SUBTIPOS_FUSAO_LEGADOS.get(s, s)


def chave_ordenacao_elemento_fusao(nome: str) -> tuple[int, list[tuple[int, int | str]]]:
    """Ordena elementos de fusão por hierarquia CEOLR -> CEOSP -> CTO -> Outros com ordem natural."""
    s = str(nome or "").strip().upper()
    if "CEOLR" in s:
        grupo = 0
    elif "CEOSP" in s:
        grupo = 1
    elif "CTO" in s or re.search(r"-C\d+", s):
        grupo = 2
    else:
        grupo = 3

    partes: list[tuple[int, int | str]] = [
        (0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", s)
    ]
    return (grupo, partes)


async def obter_mapa_fusoes_unicas_obra(
    session: AsyncSession,
    obra_id: uuid.UUID,
) -> dict[str, Any]:
    """Retorna contagem única de fusões por elemento na obra (1º dia ativo) e fotos órfãs sem código.

    Regras de negócio:
    - Ignora fotos excluídas (`excluida=True`) e ocultas (`incluir_relatorio=False`).
    - Zera/ignora elementos marcados como `reprovado` na MESA (`status_conferencia == 'reprovado'`).
    - Conta cada elemento 1 única vez na obra, exclusivamente no 1º dia ativo (`primeiro_dia`).
    """
    mesa_qtd: dict[str, int | None] = {}
    reprovados_cods: set[str] = set()

    elem_rows = (
        await session.execute(
            select(
                RdoProjetoElemento.codigo,
                RdoProjetoElemento.qtd_fusoes,
                RdoProjetoElemento.status_conferencia,
            ).where(RdoProjetoElemento.obra_id == obra_id)
        )
    ).all()
    for codigo, qtd_fusoes, status_conf in elem_rows:
        c_key = normalizar_codigo_elemento_mesa_canonico(codigo)
        if c_key:
            mesa_qtd[c_key] = int(qtd_fusoes) if qtd_fusoes is not None else None
            if (status_conf or "").strip().lower() == "reprovado":
                reprovados_cods.add(c_key)

    ev_rows = (
        await session.execute(
            select(
                RdoEvidencia.data_msg,
                RdoEvidencia.secao,
                RdoEvidencia.elemento,
                RdoEvidencia.nome_elemento,
                RdoEvidencia.lote,
                RdoEvidencia.qtd_fusoes,
            ).where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
                RdoEvidencia.incluir_relatorio.is_(True),
            )
        )
    ).all()

    grupos: dict[str, dict[str, Any]] = {}
    orfas_por_dia: dict[str, float] = {}

    for data_msg, secao, elemento, nome_elemento, lote, qtd_fusoes in ev_rows:
        if not eh_evidencia_fusao(secao, elemento):
            continue
        data_iso = str(data_msg or "").strip()[:10]
        raw_cod = (nome_elemento or "").strip() or (lote or "").strip()
        c_key = normalizar_codigo_elemento_mesa_canonico(raw_cod)
        if c_key and c_key in reprovados_cods:
            continue
        q_ev = int(qtd_fusoes or 0)

        if not c_key:
            if data_iso and q_ev > 0:
                orfas_por_dia[data_iso] = orfas_por_dia.get(data_iso, 0.0) + float(q_ev)
            continue

        if c_key not in grupos:
            grupos[c_key] = {
                "primeiro_dia": None,
                "max_foto": 0,
                "fotos_count_por_dia": {},
            }
        grp = grupos[c_key]
        if data_iso:
            if grp["primeiro_dia"] is None or data_iso < grp["primeiro_dia"]:
                grp["primeiro_dia"] = data_iso
            counts: dict[str, int] = grp["fotos_count_por_dia"]
            counts[data_iso] = counts.get(data_iso, 0) + 1
        if q_ev > grp["max_foto"]:
            grp["max_foto"] = q_ev

    por_elemento: dict[str, dict[str, Any]] = {}
    for c_key, grp in grupos.items():
        q_mesa = mesa_qtd.get(c_key) if c_key in mesa_qtd else None
        qtd_unica = int(q_mesa) if q_mesa is not None else int(grp["max_foto"])
        por_elemento[c_key] = {
            "qtd_fusoes": qtd_unica,
            "primeiro_dia": grp["primeiro_dia"],
            "fotos_count_por_dia": grp["fotos_count_por_dia"],
        }

    return {
        "por_elemento": por_elemento,
        "orfas_por_dia": orfas_por_dia,
        "reprovados": reprovados_cods,
    }


def _somar_fusoes_unicas_do_mapa(mapa: dict[str, Any], data_iso: str) -> float:
    dt_alvo = str(data_iso or "").strip()[:10]
    if not dt_alvo:
        return 0.0
    orfas: dict[str, float] = mapa.get("orfas_por_dia", {})
    por_elem: dict[str, dict[str, Any]] = mapa.get("por_elemento", {})
    total = float(orfas.get(dt_alvo, 0.0))
    for info in por_elem.values():
        if info.get("primeiro_dia") == dt_alvo:
            total += float(info.get("qtd_fusoes") or 0)
    return total


async def calcular_fusoes_unicas_dia(
    session: AsyncSession,
    obra_id: uuid.UUID,
    data_iso: str,
) -> float:
    """Calcula total de fusões do dia somando cada elemento 1 única vez na obra (1º dia ativo)."""
    mapa = await obter_mapa_fusoes_unicas_obra(session, obra_id)
    return _somar_fusoes_unicas_do_mapa(mapa, data_iso)


async def calcular_aplicados_painel_obra(
    session: AsyncSession,
    obra_id: uuid.UUID,
) -> dict[str, float]:
    """Soma quantidades de `rdo_valores` (materiais aplicados) por `codigo_sap` em todos os RDOs da obra."""
    cod_norm = func.upper(func.trim(RdoValor.codigo))
    rows = (
        await session.execute(
            select(cod_norm, func.coalesce(func.sum(RdoValor.quantidade), 0.0))
            .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
            .where(
                RdoDiario.obra_id == obra_id,
                RdoValor.secao.in_(("lancamento_material", "fusao_material")),
                RdoValor.codigo.is_not(None),
                func.trim(RdoValor.codigo) != "",
            )
            .group_by(cod_norm)
        )
    ).all()
    return {str(cod): float(total or 0.0) for cod, total in rows if cod}


async def reconciliar_rdo_valores_in_place(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    diario_id: uuid.UUID,
    valores_novos: list[dict[str, Any]],
    *,
    secoes_escopo: set[str] | None = None,
) -> list[RdoValor]:
    """Reconcilia `rdo_valores` in-place preservando UUIDs das linhas mantidas."""
    stmt = (
        select(RdoValor)
        .where(RdoValor.rdo_diario_id == diario_id)
        .order_by(RdoValor.created_at.asc(), RdoValor.id.asc())
    )
    if secoes_escopo is not None:
        stmt = stmt.where(RdoValor.secao.in_(tuple(secoes_escopo)))
    existentes = list((await session.execute(stmt)).scalars().all())

    por_chave: dict[tuple[Any, ...], RdoValor] = {}
    for row in existentes:
        cod = (row.codigo or "").strip()
        chave: tuple[Any, ...] = (
            (row.secao, cod.upper())
            if cod
            else ("__slot__", row.secao, int(row.excel_row or 0), row.col_qtd or "")
        )
        por_chave.setdefault(chave, row)

    matched_ids: set[uuid.UUID] = set()
    resultado: list[RdoValor] = []

    for item in valores_novos:
        secao = str(item["secao"]).strip()
        cod_clean = str(item.get("codigo") or "").strip()
        ex_row = int(item.get("excel_row") or 0)
        col_qtd = str(item.get("col_qtd") or "").strip()
        desc = str(item.get("descricao") or "")
        und = str(item.get("unidade") or "")
        qtd = float(item.get("quantidade") or 0.0)
        if secao in ("lancamento_material", "fusao_material") and qtd > 0:
            qtd = float(math.ceil(qtd))

        chave = (
            (secao, cod_clean.upper())
            if cod_clean
            else ("__slot__", secao, ex_row, col_qtd)
        )
        prev = por_chave.get(chave)
        if prev is not None and prev.id not in matched_ids:
            matched_ids.add(prev.id)
            prev.excel_row = ex_row
            prev.col_qtd = col_qtd
            prev.codigo = cod_clean or None
            prev.descricao = desc
            prev.unidade = und
            prev.quantidade = qtd
            if item.get("servico_mestre_id") is not None:
                prev.servico_mestre_id = item["servico_mestre_id"]
            if item.get("material_mestre_id") is not None:
                prev.material_mestre_id = item["material_mestre_id"]
            resultado.append(prev)
        else:
            novo = RdoValor(
                workspace_id=workspace_id,
                rdo_diario_id=diario_id,
                secao=secao,
                codigo=cod_clean or None,
                servico_mestre_id=item.get("servico_mestre_id"),
                material_mestre_id=item.get("material_mestre_id"),
                descricao=desc,
                unidade=und,
                quantidade=qtd,
                excel_row=ex_row,
                col_qtd=col_qtd,
            )
            session.add(novo)
            resultado.append(novo)

    for row in existentes:
        if row.id not in matched_ids:
            await session.delete(row)

    await session.flush()
    return resultado


async def reconciliar_rdo_trechos_in_place(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    diario_id: uuid.UUID,
    trechos_novos: list[dict[str, Any]],
    *,
    secoes_escopo: set[str] | None = None,
) -> list[RdoTrecho]:
    """Reconcilia `rdo_trechos` in-place preservando UUIDs por `(secao, ordem_item)`."""
    stmt = (
        select(RdoTrecho)
        .where(RdoTrecho.rdo_diario_id == diario_id)
        .order_by(RdoTrecho.ordem_item.asc(), RdoTrecho.id.asc())
    )
    if secoes_escopo is not None:
        stmt = stmt.where(RdoTrecho.secao.in_(tuple(secoes_escopo)))
    existentes = list((await session.execute(stmt)).scalars().all())

    por_chave: dict[tuple[str, int], RdoTrecho] = {
        (row.secao, int(row.ordem_item or 0)): row for row in existentes
    }
    matched_ids: set[uuid.UUID] = set()
    resultado: list[RdoTrecho] = []

    for item in trechos_novos:
        secao = str(item["secao"]).strip()
        ordem_item = int(item["ordem_item"])
        chave = (secao, ordem_item)
        prev = por_chave.get(chave)
        if prev is not None and prev.id not in matched_ids:
            matched_ids.add(prev.id)
            prev.excel_row = int(item.get("excel_row") or 0)
            prev.col_lado = str(item.get("col_lado") or "")
            prev.prestador_profile_id = item.get("prestador_profile_id")
            prev.lote_cabo_id = item.get("lote_cabo_id")
            prev.projeto_elemento_id = item.get("projeto_elemento_id")
            prev.lote = item.get("lote") or ""
            prev.bobina = item.get("bobina") or ""
            prev.metro_inicio = float(item.get("metro_inicio") or 0.0)
            prev.metro_fim = float(item.get("metro_fim") or 0.0)
            prev.cx_de = item.get("cx_de") or ""
            prev.cx_de_num = item.get("cx_de_num") or ""
            prev.cx_ate = item.get("cx_ate") or ""
            prev.cx_ate_num = item.get("cx_ate_num") or ""
            prev.quantidade = float(item.get("quantidade") or 0.0)
            prev.caixa = item.get("caixa") or ""
            resultado.append(prev)
        else:
            novo = RdoTrecho(
                workspace_id=workspace_id,
                rdo_diario_id=diario_id,
                secao=secao,
                ordem_item=ordem_item,
                excel_row=int(item.get("excel_row") or 0),
                col_lado=str(item.get("col_lado") or ""),
                prestador_profile_id=item.get("prestador_profile_id"),
                lote_cabo_id=item.get("lote_cabo_id"),
                projeto_elemento_id=item.get("projeto_elemento_id"),
                lote=item.get("lote") or "",
                bobina=item.get("bobina") or "",
                metro_inicio=float(item.get("metro_inicio") or 0.0),
                metro_fim=float(item.get("metro_fim") or 0.0),
                cx_de=item.get("cx_de") or "",
                cx_de_num=item.get("cx_de_num") or "",
                cx_ate=item.get("cx_ate") or "",
                cx_ate_num=item.get("cx_ate_num") or "",
                quantidade=float(item.get("quantidade") or 0.0),
                caixa=item.get("caixa") or "",
            )
            session.add(novo)
            resultado.append(novo)

    for row in existentes:
        if row.id not in matched_ids:
            await session.delete(row)

    await session.flush()
    return resultado


async def aplicar_kits_e_recalcular_dia(
    session: AsyncSession,
    obra_id: uuid.UUID,
    diario: RdoDiario,
) -> dict[str, Any]:
    """Recalcula serviços e materiais do dia (Lançamento + Kits + Fusão 1.1) reconciliando `rdo_valores` in-place.

    Regras:
    - Lançamento: calcula metragem de cada trecho (`quantidade` se > 0, senão `abs(metro_inicio - metro_fim)`),
      soma todos os cabos lançados no respectivo serviço (padrão `3.1`, cordoalha `3.4`).
    - Aplica `RdoKitLancamento`: `considera_vao=True` usa `math.ceil(metros / vao_metros) * qtd`;
      `considera_vao=False` usa consumo linear `metros * qtd` (respeitando serviços/materiais nativos do cabo).
    - Aplica `RdoKitFusao` com base nos elementos únicos das evidências ativas do dia (ignorando reprovados).
    - Calcula Serviço `1.1` via contagem única por elemento na obra (apenas no 1º dia ativo, zerando reprovados).
    - Aplica materiais vinculados aos serviços (`RdoServicoGradeMaterial`) e arredonda materiais com `math.ceil`.
    - Reconcilia `rdo_valores` in-place sem churn de UUIDs.
    """
    workspace_id = diario.workspace_id
    data_iso = str(diario.data or "").strip()[:10]

    # 1. Carregar trechos do dia
    trechos = list(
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
    trechos_lanc = [t for t in trechos if t.secao == "lancamento"]
    trechos_fus = [t for t in trechos if t.secao == "fusao"]

    # 2. Carregar catálogos e kits do workspace
    tipos_cabo = list(
        (
            await session.execute(
                select(RdoTipoCabo).where(
                    RdoTipoCabo.workspace_id == workspace_id,
                    RdoTipoCabo.ativo.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    tipos_by_id: dict[uuid.UUID, RdoTipoCabo] = {tc.id: tc for tc in tipos_cabo}
    tipos_by_nome: dict[str, RdoTipoCabo] = {
        tc.nome.strip().lower(): tc for tc in tipos_cabo if tc.nome
    }

    tc_mats_rows = list(
        (
            await session.execute(
                select(RdoTipoCaboMaterial)
                .where(RdoTipoCaboMaterial.workspace_id == workspace_id)
                .order_by(RdoTipoCaboMaterial.ordem.asc(), RdoTipoCaboMaterial.id.asc())
            )
        )
        .scalars()
        .all()
    )
    tc_mats_map: dict[uuid.UUID, list[str]] = defaultdict(list)
    for tcm in tc_mats_rows:
        sap = (tcm.codigo_sap or "").strip().upper()
        if sap:
            tc_mats_map[tcm.tipo_cabo_id].append(sap)

    lotes_cabo = list(
        (
            await session.execute(
                select(RdoLoteCabo).where(
                    RdoLoteCabo.workspace_id == workspace_id,
                    RdoLoteCabo.ativo.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    lotes_by_id: dict[uuid.UUID, RdoLoteCabo] = {lc.id: lc for lc in lotes_cabo}
    lotes_by_code: dict[str, RdoLoteCabo] = {
        lc.lote.strip().lower(): lc for lc in lotes_cabo if lc.lote
    }

    # 3. Calcular Lançamento (trechos + tipos de cabo + kits de lançamento)
    lanc_servicos: dict[str, float] = {}
    lanc_materiais: dict[str, float] = {}
    metragens_por_kit: dict[str, float] = {}
    servicos_nativos_por_kit: dict[str, set[str]] = defaultdict(set)
    materiais_nativos_por_kit: dict[str, set[str]] = defaultdict(set)
    total_metros_lanc = 0.0

    for t in trechos_lanc:
        diff = abs(float(t.metro_inicio or 0.0) - float(t.metro_fim or 0.0))
        qtd_inf = float(t.quantidade or 0.0)
        metros = qtd_inf if qtd_inf > 0 else diff
        if metros <= 0:
            continue
        if abs(float(t.quantidade or 0.0) - metros) > 1e-9:
            t.quantidade = metros
        total_metros_lanc += metros

        tipo_enc: RdoTipoCabo | None = None
        bob_norm = (t.bobina or "").strip().lower()
        lote_norm = (t.lote or "").strip().lower()

        if bob_norm and bob_norm in tipos_by_nome:
            tipo_enc = tipos_by_nome[bob_norm]
        elif t.lote_cabo_id and t.lote_cabo_id in lotes_by_id:
            lc = lotes_by_id[t.lote_cabo_id]
            if lc.tipo_cabo_id and lc.tipo_cabo_id in tipos_by_id:
                tipo_enc = tipos_by_id[lc.tipo_cabo_id]
        elif lote_norm and lote_norm in lotes_by_code:
            lc = lotes_by_code[lote_norm]
            if lc.tipo_cabo_id and lc.tipo_cabo_id in tipos_by_id:
                tipo_enc = tipos_by_id[lc.tipo_cabo_id]

        if tipo_enc is None:
            eh_cordoalha = "cordoalha" in bob_norm or "cordoalha" in lote_norm
            if eh_cordoalha:
                tipo_enc = next(
                    (tc for tc in tipos_cabo if (tc.categoria or "").strip().lower() == "cordoalha"),
                    None,
                )
                chave_kit = (tipo_enc.nome if tipo_enc else "Cordoalha").strip().lower()
                serv_lpu = (
                    (tipo_enc.servico_lpu or "").strip() if tipo_enc and tipo_enc.servico_lpu else "3.4"
                )
                mats_cabo = tc_mats_map.get(tipo_enc.id, []) if tipo_enc else []
            else:
                tipo_enc = tipos_by_nome.get("12 fo")
                chave_kit = (tipo_enc.nome if tipo_enc else "12 FO").strip().lower()
                serv_lpu = (
                    (tipo_enc.servico_lpu or "").strip() if tipo_enc and tipo_enc.servico_lpu else "3.1"
                )
                mats_cabo = tc_mats_map.get(tipo_enc.id, []) if tipo_enc else []
        else:
            cat = (tipo_enc.categoria or "cabo").strip().lower()
            chave_kit = tipo_enc.nome.strip().lower()
            serv_lpu = (tipo_enc.servico_lpu or ("3.4" if cat == "cordoalha" else "3.1")).strip()
            mats_cabo = tc_mats_map.get(tipo_enc.id, [])

        metragens_por_kit[chave_kit] = metragens_por_kit.get(chave_kit, 0.0) + metros
        if serv_lpu:
            lanc_servicos[serv_lpu] = lanc_servicos.get(serv_lpu, 0.0) + metros
            servicos_nativos_por_kit[chave_kit].add(serv_lpu)
        for sap in mats_cabo:
            lanc_materiais[sap] = lanc_materiais.get(sap, 0.0) + metros
            materiais_nativos_por_kit[chave_kit].add(sap)

    # Aplicar RdoKitLancamento
    kits_lanc = list(
        (
            await session.execute(
                select(RdoKitLancamento).where(
                    RdoKitLancamento.workspace_id == workspace_id,
                    RdoKitLancamento.ativo.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if kits_lanc and metragens_por_kit:
        kl_ids = [k.id for k in kits_lanc]
        kl_srvs_rows = list(
            (
                await session.execute(
                    select(RdoKitLancamentoServico)
                    .where(RdoKitLancamentoServico.kit_id.in_(kl_ids))
                    .order_by(RdoKitLancamentoServico.ordem.asc(), RdoKitLancamentoServico.id.asc())
                )
            )
            .scalars()
            .all()
        )
        kl_mats_rows = list(
            (
                await session.execute(
                    select(RdoKitLancamentoMaterial)
                    .where(RdoKitLancamentoMaterial.kit_id.in_(kl_ids))
                    .order_by(RdoKitLancamentoMaterial.ordem.asc(), RdoKitLancamentoMaterial.id.asc())
                )
            )
            .scalars()
            .all()
        )
        kl_srvs_map: dict[uuid.UUID, list[RdoKitLancamentoServico]] = defaultdict(list)
        for s in kl_srvs_rows:
            kl_srvs_map[s.kit_id].append(s)
        kl_mats_map: dict[uuid.UUID, list[RdoKitLancamentoMaterial]] = defaultdict(list)
        for m in kl_mats_rows:
            kl_mats_map[m.kit_id].append(m)

        kits_lanc_by_elem = {k.elemento.strip().lower(): k for k in kits_lanc if k.elemento}
        for chave_elem, metros_tipo in metragens_por_kit.items():
            if metros_tipo <= 0:
                continue
            kit_l = kits_lanc_by_elem.get(chave_elem)
            if kit_l is None:
                continue
            vao = float(kit_l.vao_metros) if (kit_l.vao_metros and kit_l.vao_metros > 0) else 40.0
            qtd_vaos = math.ceil(metros_tipo / vao)
            if qtd_vaos <= 0:
                continue

            srvs_nativos = servicos_nativos_por_kit.get(chave_elem, set())
            mats_nativos = materiais_nativos_por_kit.get(chave_elem, set())

            srvs_k: list[tuple[str, float, bool]] = [
                (
                    (s.servico_lpu or "").strip(),
                    float(s.quantidade or 1.0),
                    bool(s.considera_vao),
                )
                for s in kl_srvs_map.get(kit_l.id, [])
            ]
            if not srvs_k and kit_l.servico_lpu:
                srvs_k = [(kit_l.servico_lpu.strip(), float(kit_l.qtd_servico or 1.0), True)]

            for cod_srv, q_s, cons_vao in srvs_k:
                if not cod_srv or q_s <= 0:
                    continue
                if cod_srv in srvs_nativos:
                    if not cons_vao and abs(q_s - 1.0) > 1e-9:
                        lanc_servicos[cod_srv] = lanc_servicos.get(cod_srv, 0.0) + (
                            metros_tipo * (q_s - 1.0)
                        )
                elif cons_vao:
                    lanc_servicos[cod_srv] = lanc_servicos.get(cod_srv, 0.0) + (qtd_vaos * q_s)
                else:
                    lanc_servicos[cod_srv] = lanc_servicos.get(cod_srv, 0.0) + (metros_tipo * q_s)

            for m in kl_mats_map.get(kit_l.id, []):
                cod_sap = (m.codigo_sap or "").strip().upper()
                q_m = float(m.quantidade or 0.0)
                cons_vao = bool(m.considera_vao)
                if not cod_sap or q_m <= 0:
                    continue
                if cons_vao:
                    lanc_materiais[cod_sap] = lanc_materiais.get(cod_sap, 0.0) + (qtd_vaos * q_m)
                elif cod_sap in mats_nativos:
                    if abs(q_m - 1.0) > 1e-9:
                        lanc_materiais[cod_sap] = lanc_materiais.get(cod_sap, 0.0) + (
                            metros_tipo * (q_m - 1.0)
                        )
                else:
                    lanc_materiais[cod_sap] = lanc_materiais.get(cod_sap, 0.0) + (metros_tipo * q_m)

    # 4. Calcular Fusão (evidências ativas + kits de fusão + serviço 1.1 único)
    mapa_fus_obra = await obter_mapa_fusoes_unicas_obra(session, obra_id)
    por_elem_fus: dict[str, dict[str, Any]] = mapa_fus_obra["por_elemento"]
    reprovados_cods: set[str] = mapa_fus_obra["reprovados"]

    ev_dia = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.data_msg == data_iso,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    conjuntos_subtipo: dict[str, set[str]] = defaultdict(set)
    for ev in ev_dia:
        if not eh_evidencia_fusao(ev.secao, ev.elemento):
            continue
        raw_nome = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        chave_canon = normalizar_codigo_elemento_mesa_canonico(raw_nome)
        if chave_canon and chave_canon in reprovados_cods:
            continue
        sub = normalizar_subtipo_fusao(ev.elemento)
        if not sub:
            continue
        chave_u = chave_canon or f"ID_{ev.id}"
        conjuntos_subtipo[sub.lower()].add(chave_u)

    fus_servicos: dict[str, float] = {}
    fus_materiais: dict[str, float] = {}

    kits_fus = list(
        (
            await session.execute(
                select(RdoKitFusao).where(
                    RdoKitFusao.workspace_id == workspace_id,
                    RdoKitFusao.ativo.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if kits_fus and conjuntos_subtipo:
        kf_ids = [k.id for k in kits_fus]
        kf_srvs_rows = list(
            (
                await session.execute(
                    select(RdoKitFusaoServico)
                    .where(RdoKitFusaoServico.kit_id.in_(kf_ids))
                    .order_by(RdoKitFusaoServico.ordem.asc(), RdoKitFusaoServico.id.asc())
                )
            )
            .scalars()
            .all()
        )
        kf_mats_rows = list(
            (
                await session.execute(
                    select(RdoKitFusaoMaterial)
                    .where(RdoKitFusaoMaterial.kit_id.in_(kf_ids))
                    .order_by(RdoKitFusaoMaterial.ordem.asc(), RdoKitFusaoMaterial.id.asc())
                )
            )
            .scalars()
            .all()
        )
        kf_srvs_map: dict[uuid.UUID, list[tuple[str, float]]] = defaultdict(list)
        for rs in kf_srvs_rows:
            kf_srvs_map[rs.kit_id].append(
                ((rs.servico_lpu or "").strip(), float(rs.quantidade or 1.0))
            )
        kf_mats_map: dict[uuid.UUID, list[tuple[str, float]]] = defaultdict(list)
        for rm in kf_mats_rows:
            kf_mats_map[rm.kit_id].append(
                ((rm.codigo_sap or "").strip().upper(), float(rm.quantidade or 0.0))
            )

        for kit_f in kits_fus:
            sub_k = normalizar_subtipo_fusao(kit_f.elemento).lower()
            qtd_un = len(conjuntos_subtipo.get(sub_k, set()))
            if qtd_un <= 0:
                continue
            srvs_fk = kf_srvs_map.get(kit_f.id, [])
            if not srvs_fk and kit_f.servico_lpu:
                srvs_fk = [(kit_f.servico_lpu.strip(), float(kit_f.qtd_servico or 1.0))]
            for lpu_k, q_s in srvs_fk:
                if lpu_k and q_s > 0:
                    fus_servicos[lpu_k] = fus_servicos.get(lpu_k, 0.0) + (qtd_un * q_s)
            for sap_k, q_m in kf_mats_map.get(kit_f.id, []):
                if sap_k and q_m > 0:
                    fus_materiais[sap_k] = fus_materiais.get(sap_k, 0.0) + (qtd_un * q_m)

    # Serviço 1.1: soma única por elemento na obra (apenas 1º dia ativo, sem reprovados)
    soma_fusoes_fotos = _somar_fusoes_unicas_do_mapa(mapa_fus_obra, data_iso)
    soma_fusoes_trechos = 0.0
    for tf in trechos_fus:
        ck_t = normalizar_codigo_elemento_mesa_canonico(tf.caixa)
        if ck_t and ck_t in reprovados_cods:
            continue
        info_cx = por_elem_fus.get(ck_t) if ck_t else None
        if info_cx and info_cx.get("primeiro_dia") and info_cx["primeiro_dia"] != data_iso:
            continue
        soma_fusoes_trechos += float(tf.quantidade or 0.0)

    total_fusoes_1_1 = max(soma_fusoes_fotos, soma_fusoes_trechos)
    if total_fusoes_1_1 > 0:
        fus_servicos["1.1"] = fus_servicos.get("1.1", 0.0) + total_fusoes_1_1

    # 5. Carregar grades de serviços/materiais e vincular materiais de serviços (RdoServicoGradeMaterial)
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
    srv_grade_mats = list(
        (
            await session.execute(
                select(RdoServicoGradeMaterial)
                .where(RdoServicoGradeMaterial.workspace_id == workspace_id)
                .order_by(RdoServicoGradeMaterial.ordem.asc(), RdoServicoGradeMaterial.id.asc())
            )
        )
        .scalars()
        .all()
    )
    srv_grade_mats_by_srv: dict[uuid.UUID, list[RdoServicoGradeMaterial]] = defaultdict(list)
    for sgm in srv_grade_mats:
        srv_grade_mats_by_srv[sgm.servico_id].append(sgm)

    srvs_grade_map: dict[tuple[str, str], RdoServicoGrade] = {}
    for sg in srvs_grade:
        lpu_k = (sg.lpu or "").strip()
        if not lpu_k:
            continue
        tipo_n = (sg.tipo or "").strip().lower()
        srvs_grade_map[(tipo_n, lpu_k.upper())] = sg
        qtd_srv = (
            lanc_servicos.get(lpu_k, 0.0)
            if tipo_n == "lancamento"
            else fus_servicos.get(lpu_k, 0.0)
        )
        if qtd_srv > 0:
            target_mats = lanc_materiais if tipo_n == "lancamento" else fus_materiais
            for sgm in srv_grade_mats_by_srv.get(sg.id, []):
                sap_v = (sgm.codigo_sap or "").strip().upper()
                fator = float(sgm.quantidade or 1.0)
                if sap_v and fator > 0:
                    target_mats[sap_v] = target_mats.get(sap_v, 0.0) + (qtd_srv * fator)

    mats_grade_map: dict[tuple[str, str], RdoMaterialGrade] = {}
    for mg in mats_grade:
        sap_k = (mg.codigo_sap or "").strip().upper()
        if sap_k:
            mats_grade_map[((mg.tipo or "").strip().lower(), sap_k)] = mg

    # Arredondamento math.ceil em todos os materiais
    for sap_k in list(lanc_materiais.keys()):
        if lanc_materiais[sap_k] > 0:
            lanc_materiais[sap_k] = float(math.ceil(lanc_materiais[sap_k]))
    for sap_k in list(fus_materiais.keys()):
        if fus_materiais[sap_k] > 0:
            fus_materiais[sap_k] = float(math.ceil(fus_materiais[sap_k]))

    # Catálogos mestres como fallback de descrição/unidade
    srvs_mestre_map: dict[str, RdoServicoMestre] = {
        sm.codigo_lpu.strip().upper(): sm
        for sm in (
            await session.execute(
                select(RdoServicoMestre).where(RdoServicoMestre.workspace_id == workspace_id)
            )
        )
        .scalars()
        .all()
        if sm.codigo_lpu
    }
    mats_mestre_map: dict[str, RdoMaterialMestre] = {
        mm.codigo_sap.strip().upper(): mm
        for mm in (
            await session.execute(
                select(RdoMaterialMestre).where(RdoMaterialMestre.workspace_id == workspace_id)
            )
        )
        .scalars()
        .all()
        if mm.codigo_sap
    }

    # 6. Montar valores consolidados preservando linhas existentes (atualizadas in-place)
    existentes = list(
        (
            await session.execute(
                select(RdoValor)
                .where(RdoValor.rdo_diario_id == diario.id)
                .order_by(RdoValor.created_at.asc(), RdoValor.id.asc())
            )
        )
        .scalars()
        .all()
    )

    calc_por_secao: dict[str, dict[str, float]] = {
        "lancamento_servico": {k.strip(): float(v) for k, v in lanc_servicos.items()},
        "lancamento_material": {k.strip().upper(): float(v) for k, v in lanc_materiais.items()},
        "fusao_servico": {k.strip(): float(v) for k, v in fus_servicos.items()},
        "fusao_material": {k.strip().upper(): float(v) for k, v in fus_materiais.items()},
    }
    calc_lookup_upper: dict[str, dict[str, tuple[str, float]]] = {
        sec: {cod.upper(): (cod, val) for cod, val in d.items()}
        for sec, d in calc_por_secao.items()
    }

    valores_reconciliar: list[dict[str, Any]] = []
    vistos: set[tuple[str, str]] = set()

    for ex in existentes:
        sec = ex.secao
        cod = (ex.codigo or "").strip()
        cod_up = cod.upper()
        if sec in calc_lookup_upper and cod_up:
            vistos.add((sec, cod_up))
            matched = calc_lookup_upper[sec].get(cod_up)
            nova_qtd = matched[1] if matched is not None else 0.0
            valores_reconciliar.append(
                {
                    "secao": sec,
                    "codigo": cod,
                    "descricao": ex.descricao or "",
                    "unidade": ex.unidade or "",
                    "quantidade": nova_qtd,
                    "excel_row": int(ex.excel_row or 0),
                    "col_qtd": ex.col_qtd or "",
                    "servico_mestre_id": ex.servico_mestre_id,
                    "material_mestre_id": ex.material_mestre_id,
                }
            )
        else:
            valores_reconciliar.append(
                {
                    "secao": sec,
                    "codigo": cod,
                    "descricao": ex.descricao or "",
                    "unidade": ex.unidade or "",
                    "quantidade": float(ex.quantidade or 0.0),
                    "excel_row": int(ex.excel_row or 0),
                    "col_qtd": ex.col_qtd or "",
                    "servico_mestre_id": ex.servico_mestre_id,
                    "material_mestre_id": ex.material_mestre_id,
                }
            )

    def _meta_valor(secao: str, cod: str) -> tuple[int, str, str, str, uuid.UUID | None, uuid.UUID | None]:
        tipo = "lancamento" if secao.startswith("lancamento") else "fusao"
        cod_up = cod.upper()
        if secao.endswith("_servico"):
            sg = srvs_grade_map.get((tipo, cod_up))
            if sg is not None:
                return (
                    int(sg.excel_row or 0),
                    sg.col_qtd or "",
                    sg.descricao or "",
                    sg.unidade or "UND",
                    sg.servico_mestre_id,
                    None,
                )
            sm = srvs_mestre_map.get(cod_up)
            default_row, default_col = (17, "AI") if cod_up == "1.1" else ((11, "K") if cod_up == "3.1" else (0, ""))
            default_und = "M" if cod_up in ("3.1", "3.4") else "UND"
            if sm is not None:
                return (default_row, default_col, sm.descricao, sm.unidade or default_und, sm.id, None)
            return (default_row, default_col, cod, default_und, None, None)

        mg = mats_grade_map.get((tipo, cod_up))
        if mg is not None:
            return (
                int(mg.excel_row or 0),
                mg.col_qtd or "",
                mg.descricao or "",
                mg.unidade or "UND",
                None,
                mg.material_mestre_id,
            )
        mm = mats_mestre_map.get(cod_up)
        if mm is not None:
            return (0, "", mm.descricao, mm.unidade or "UND", None, mm.id)
        return (0, "", cod, "UND", None, None)

    for sec, mapa_sec in calc_por_secao.items():
        for cod, qtd_val in mapa_sec.items():
            if qtd_val <= 0:
                continue
            cod_up = cod.upper()
            if (sec, cod_up) in vistos:
                continue
            vistos.add((sec, cod_up))
            ex_row, col_qtd, desc, und, srv_m_id, mat_m_id = _meta_valor(sec, cod)
            valores_reconciliar.append(
                {
                    "secao": sec,
                    "codigo": cod,
                    "descricao": desc,
                    "unidade": und,
                    "quantidade": qtd_val,
                    "excel_row": ex_row,
                    "col_qtd": col_qtd,
                    "servico_mestre_id": srv_m_id,
                    "material_mestre_id": mat_m_id,
                }
            )

    await reconciliar_rdo_valores_in_place(
        session,
        workspace_id,
        diario.id,
        valores_reconciliar,
    )

    return {
        "diario_id": diario.id,
        "data": data_iso,
        "total_metros_lancamento": total_metros_lanc,
        "total_fusoes_1_1": total_fusoes_1_1,
        "lancamento_servicos": lanc_servicos,
        "lancamento_materiais": lanc_materiais,
        "fusao_servicos": fus_servicos,
        "fusao_materiais": fus_materiais,
    }


def evidencia_media_urls(ev: Any, tier_map: dict[Any, str] | None = None) -> dict[str, Any]:
    """URLs de mídia da evidência; sem arquivo no Hub (`stored_file_id` nulo) elas vêm nulas: "arquivo indisponível".

    `storage_tier` (de `tier_map`) indica se o original está somente no Drive (`cloud_only`, ADR-0022).
    """
    if getattr(ev, "stored_file_id", None) is None:
        return {"stored_file_id": None, "media_url": None, "thumb_url": None, "storage_tier": None}
    return {
        "stored_file_id": ev.stored_file_id,
        "media_url": f"/api/v1/rdo/evidencias/{ev.id}/media",
        "thumb_url": f"/api/v1/rdo/evidencias/{ev.id}/media?thumb=1",
        "storage_tier": (tier_map or {}).get(ev.stored_file_id),
    }
