"""Serviço da MESA de Conferência (elementos, aprovação/reprovação com data de corte v1.0.59,
serviços executados, pendências, cálculo financeiro e visão executiva ERP)."""

from __future__ import annotations

import datetime
import json
import re
import unicodedata
import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.rdo.calc_service import (
    aplicar_kits_e_recalcular_dia,
    eh_evidencia_fusao,
    evidencia_media_urls,
    normalizar_codigo_elemento_mesa_canonico,
    normalizar_data_iso_estrita,
    obter_mapa_fusoes_unicas_obra,
)
from src.slices.rdo.midia_nuvem import carregar_tiers_evidencias
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoMensal,
    RdoObra,
    RdoProjetoElemento,
    RdoProjetoElementoHistorico,
    RdoServicoGrade,
    RdoTrecho,
    RdoUserProfile,
    RdoValor,
)

MESES_ABREV: dict[int, str] = {
    1: "JAN",
    2: "FEV",
    3: "MAR",
    4: "ABR",
    5: "MAI",
    6: "JUN",
    7: "JUL",
    8: "AGO",
    9: "SET",
    10: "OUT",
    11: "NOV",
    12: "DEZ",
}

TIPOS_ELEMENTO_MESA_VALIDOS: tuple[str, ...] = (
    "CTO",
    "CEO",
    "CEOSP",
    "CEOLR",
    "RESERVA",
    "DIO",
)
TIPOS_GRUPO_CEO_MESA: tuple[str, ...] = ("CEO", "CEOSP", "CEOLR")

STATUS_CONFERENCIA_MESA_VALIDOS: frozenset[str] = frozenset(
    {"conciliado", "aprovado", "reprovado", "faturado"}
)

TIPOS_PENDENCIA_MESA_VALIDOS: tuple[str, ...] = (
    "RECUSADO",
    "CLIENTE",
    "FINANCEIRO",
    "MATERIAL",
    "SEM_EVIDENCIA",
)

LABELS_TIPO_PENDENCIA_MESA: dict[str, str] = {
    "RECUSADO": "Recusado em Conferência",
    "CLIENTE": "Pendência do Cliente",
    "FINANCEIRO": "Pendência Financeira",
    "MATERIAL": "Falta de Material",
    "SEM_EVIDENCIA": "Sem Evidência Fotográfica",
    "DOIS_PRESTADORES": "Dois Prestadores",
}

# Pendência calculada pelas fotos: aparece e some sozinha, sem recusar o elemento.
PENDENCIA_DOIS_PRESTADORES = "DOIS_PRESTADORES"

_HORA_MSG_RE = re.compile(r"\(\d{1,2}:\d{2}\)")
_EXTENSAO_ARQ_RE = re.compile(r"\.(JPG|JPEG|PNG|WEBP|GIF|PDF)$", re.IGNORECASE)
_DATA_ISO_CURTA_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_TOKEN_ELEM_VALIDO_RE = re.compile(r"^[A-Z0-9][A-Z0-9._/\-]{2,63}$")
_MARCADOR_REDE_RE = re.compile(
    r"(?:POP\d|CTO|CEO|DIO|CEOSP|CEOLR|-FH\d|-P\d|-SP\d|-LR\d|-C\d)",
    re.IGNORECASE,
)
_BLOCKLIST_ELEMENTOS: frozenset[str] = frozenset(
    {
        "DESCONHECIDO",
        "RECUSADA",
        "WHATSAPP",
        "SEM LOTE",
        "LOTE",
        "OUTROS",
        "RESERVA",
    }
)

_MAPA_PRECOS_LPU: dict[tuple[str, str], tuple[str, str]] = {
    ("fusao", "1.4"): ("preco_cto", "CTO"),
    ("fusao", "1.1"): ("preco_fusao", "Fusão"),
    ("lancamento", "3.1"): ("preco_metro_lancamento", "Lançamento"),
}


def _now_utc_iso() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M:%S")


def normalizar_data_iso_curta(valor: Any) -> str:
    """Extrai YYYY-MM-DD de strings ISO ou objetos date/datetime; retorna '' se inválido."""
    if isinstance(valor, datetime.datetime):
        return valor.date().isoformat()
    if isinstance(valor, datetime.date):
        return valor.isoformat()
    txt = str(valor or "").strip()
    m = _DATA_ISO_CURTA_RE.match(txt)
    return m.group(1) if m else ""


def formatar_data_iso_para_br(data_iso: str | None) -> str:
    """Converte YYYY-MM-DD para DD/MM/AAAA."""
    dt = normalizar_data_iso_curta(data_iso)
    if not dt:
        return ""
    ano, mes, dia = dt.split("-")
    return f"{dia}/{mes}/{ano}"


def formatar_data_hora_br(ts_raw: Any) -> tuple[str, str]:
    """Formata timestamp/datetime para (DD/MM/AAAA HH:MM, YYYY-MM-DD)."""
    if isinstance(ts_raw, datetime.datetime):
        return (ts_raw.strftime("%d/%m/%Y %H:%M"), ts_raw.strftime("%Y-%m-%d"))
    txt = str(ts_raw or "").strip()
    s_clean = txt.replace("T", " ").replace("Z", "")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{2}:\d{2}))?", s_clean)
    if m:
        dt_fmt = f"{m.group(3)}/{m.group(2)}/{m.group(1)}" + (
            f" {m.group(4)}" if m.group(4) else ""
        )
        return (dt_fmt, f"{m.group(1)}-{m.group(2)}-{m.group(3)}")
    return (txt[:16] or "-", "")


def montar_periodo_label(
    data_inicio: str | None,
    data_fim: str | None,
    mes_label: str | None = None,
) -> str:
    if data_inicio and data_fim:
        return f"{formatar_data_iso_para_br(data_inicio)} até {formatar_data_iso_para_br(data_fim)}"
    if data_inicio:
        return f"A partir de {formatar_data_iso_para_br(data_inicio)}"
    if data_fim:
        return f"Até {formatar_data_iso_para_br(data_fim)}"
    if mes_label:
        return mes_label
    return "Toda a Obra"


def normalizar_tipo_elemento_mesa(tipo: str | None) -> str:
    t_norm = (tipo or "CTO").strip().upper()
    if t_norm not in TIPOS_ELEMENTO_MESA_VALIDOS:
        permitidos = ", ".join(TIPOS_ELEMENTO_MESA_VALIDOS)
        raise AppException(
            message=f"Tipo de elemento inválido '{t_norm}'. Valores permitidos: {permitidos}.",
            status_code=400,
            code="INVALID_ELEMENTO_TIPO",
        )
    return t_norm


def normalizar_tipo_pendencia_mesa(tipo: str | None) -> str:
    t_norm = (tipo or "RECUSADO").strip().upper()
    if t_norm not in TIPOS_PENDENCIA_MESA_VALIDOS:
        permitidos = ", ".join(TIPOS_PENDENCIA_MESA_VALIDOS)
        raise AppException(
            message=f"Tipo de pendência inválido '{t_norm}'. Valores permitidos: {permitidos}.",
            status_code=400,
            code="INVALID_PENDENCIA_TIPO",
        )
    return t_norm


def inferir_tipo_elemento_mesa(codigo: str, elemento_ev: str = "") -> str:
    """Infere o tipo (DIO/CEOSP/CEOLR/CEO/CTO) priorizando categoria da evidência e padrão do código."""
    c = (codigo or "").strip().upper()
    e = (elemento_ev or "").strip().upper()
    if "DIO" in e or re.search(r"(?:^|[-/])DIO", c):
        return "DIO"
    if "CEOLR" in e:
        return "CEOLR"
    if "CEOSP" in e:
        return "CEOSP"
    if "CEOLR" in c or re.search(r"(?:^|[-/])LR\d", c):
        return "CEOLR"
    if "CEOSP" in c or re.search(r"(?:^|[-/])SP\d", c):
        return "CEOSP"
    if "CEO" in e or "EMENDA" in e or re.search(r"(?:^|[-/])CEO", c):
        return "CEO"
    return "CTO"


def classificar_subtipo_ceo(codigo: str, elemento: str = "") -> str | None:
    """Classifica caixa de emenda do LPU 1.2 em CEOLR, CEOSP ou None."""
    cod_up = (codigo or "").strip().upper()
    el_up = (elemento or "").strip().upper()
    if "CEOLR" in el_up or "CEOLR" in cod_up or re.search(r"(?:^|[-/])LR\d?", cod_up):
        return "CEOLR"
    if "CEOSP" in el_up or "CEOSP" in cod_up or re.search(r"(?:^|[-/])SP\d?", cod_up):
        return "CEOSP"
    return None


def classificar_area_evidencia(
    secao: str | None,
    elemento: str | None,
    nome_elemento: str | None = "",
) -> str:
    """Classifica evidência em CTO, CEO, RESERVA, LANCAMENTO ou OUTROS."""
    sec = (secao or "").strip().lower()
    el_up = (elemento or "").strip().upper()
    ne_up = (nome_elemento or "").strip().upper()
    if "RESERVA" in el_up:
        return "RESERVA"
    if (
        el_up.startswith("CEO")
        or "EMENDA" in el_up
        or el_up.startswith("DIO")
        or (sec == "fusao" and ("CEO" in ne_up or "-SP" in ne_up or "-LR" in ne_up))
    ):
        return "CEO"
    if el_up.startswith("CTO"):
        return "CTO"
    if (
        sec == "lancamento"
        or el_up.startswith("BOBINA")
        or el_up.startswith("CORDOALHA")
        or el_up in ("LANÇAMENTO", "LANCAMENTO")
    ):
        return "LANCAMENTO"
    if sec == "fusao":
        return "CTO"
    return "OUTROS"


def codigo_elemento_mesa_eh_valido(
    codigo: str | None,
    elemento_ev: str = "",
    secao: str = "",
) -> bool:
    """Valida se o texto representa um elemento real de MESA (evita telefones, bobinas e ruído)."""
    sec = (secao or "").strip().lower()
    if sec == "lancamento":
        return False
    el_up = (elemento_ev or "").strip().upper()
    if any(
        k in el_up
        for k in (
            "BOBINA",
            "CORDOALHA",
            "LANÇAMENTO",
            "LANCAMENTO",
            "RESERVA TÉCNICA",
            "RESERVA TECNICA",
        )
    ):
        return False

    c = normalizar_codigo_elemento_mesa_canonico(codigo)
    if not c or len(c) < 3 or len(c) > 64:
        return False
    if " " in c or "@" in c or c.startswith("+"):
        return False
    if _HORA_MSG_RE.search(c) or _EXTENSAO_ARQ_RE.search(c):
        return False
    if c in _BLOCKLIST_ELEMENTOS:
        return False
    if not _TOKEN_ELEM_VALIDO_RE.match(c):
        return False
    return bool(_MARCADOR_REDE_RE.search(c))


def _tipo_corresponde_filtro_mesa(tipo_item: str | None, tipo_filtro: str | None) -> bool:
    if not tipo_filtro or tipo_filtro.strip().lower() == "todos":
        return True
    tf = tipo_filtro.strip().upper()
    ti = (tipo_item or "").strip().upper()
    if tf == "CEO":
        return ti in TIPOS_GRUPO_CEO_MESA
    return ti == tf


def _calcular_status_efetivo_elemento(conciliado: bool, status_conferencia: str | None) -> str:
    st = (status_conferencia or "").strip().lower()
    if st == "reprovado":
        return "reprovado"
    if not conciliado:
        return "pendente"
    return st if st in STATUS_CONFERENCIA_MESA_VALIDOS else "conciliado"


def _extrair_segmentos_codigo(codigo: str) -> dict[str, str | None]:
    cod = (codigo or "").strip().upper()
    m_pop = re.search(r"(POP\d+)", cod, re.I)
    m_area = re.search(r"\b(FH\d+)\b", cod, re.I)
    m_porta = re.search(r"-(P\d+)\b", cod, re.I)
    return {
        "pop": m_pop.group(1).upper() if m_pop else None,
        "area": m_area.group(1).upper() if m_area else None,
        "porta": m_porta.group(1).upper() if m_porta else None,
    }


def _chave_ordem_segmento(valor: str) -> tuple[int, str]:
    nums = re.findall(r"\d+", valor or "")
    return (int(nums[0]) if nums else 999999, valor or "")


def _corresponde_segmento(
    segs: dict[str, str | None],
    pop: str | None,
    area: str | None,
    porta: str | None,
) -> bool:
    if pop and pop.strip().lower() != "todos":
        if (segs.get("pop") or "") != pop.strip().upper():
            return False
    if area and area.strip().lower() not in ("todos", "todas"):
        a_alvo = area.strip().upper()
        if a_alvo.isdigit():
            a_alvo = f"FH{int(a_alvo):02d}"
        if (segs.get("area") or "") != a_alvo:
            return False
    if porta and porta.strip().lower() not in ("todos", "todas"):
        pt_alvo = porta.strip().upper()
        if pt_alvo.isdigit():
            pt_alvo = f"P{int(pt_alvo):02d}"
        elif pt_alvo.startswith("P") and pt_alvo[1:].isdigit():
            pt_alvo = f"P{int(pt_alvo[1:]):02d}"
        item_pt = segs.get("porta") or ""
        if item_pt.startswith("P") and item_pt[1:].isdigit():
            item_pt = f"P{int(item_pt[1:]):02d}"
        if item_pt != pt_alvo:
            return False
    return True


def interpretar_filtro_prestador(
    prestador_id: str | uuid.UUID | None,
) -> tuple[str, uuid.UUID | None]:
    """Interpreta filtro `prestador_id`: ('todos' | 'sem_prestador' | 'id', UUID | None)."""
    if prestador_id is None:
        return ("todos", None)
    if isinstance(prestador_id, uuid.UUID):
        return ("id", prestador_id)
    txt = str(prestador_id).strip()
    if not txt or txt.lower() == "todos":
        return ("todos", None)
    if txt.lower() == "__sem_prestador__":
        return ("sem_prestador", None)
    try:
        return ("id", uuid.UUID(txt))
    except ValueError as exc:
        raise AppException(
            message=f"Parâmetro prestador_id inválido: '{txt}'.",
            status_code=422,
            code="INVALID_PRESTADOR_ID",
        ) from exc


def _carregar_lista_json_segura(bruto: str | None) -> list[Any]:
    try:
        dados = json.loads(bruto or "[]")
        return dados if isinstance(dados, list) else []
    except (ValueError, TypeError):
        return []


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


async def _carregar_mapa_prestadores_workspace(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> dict[uuid.UUID, dict[str, Any]]:
    """Carrega mapa de `RdoUserProfile` -> nome e tarifas no workspace."""
    rows = (
        await session.execute(
            select(RdoUserProfile, PessoasPerson.name, User.full_name)
            .outerjoin(PessoasPerson, PessoasPerson.id == RdoUserProfile.person_id)
            .outerjoin(User, User.id == RdoUserProfile.user_id)
            .where(RdoUserProfile.workspace_id == workspace_id)
        )
    ).all()
    resultado: dict[uuid.UUID, dict[str, Any]] = {}
    for prof, person_name, user_name in rows:
        nome = (
            (prof.apelido_rdo or "").strip()
            or (person_name or "").strip()
            or (user_name or "").strip()
            or (prof.login_alias or "").strip()
            or f"Prestador {str(prof.id)[:8]}"
        )
        resultado[prof.id] = {
            "id": prof.id,
            "nome": nome,
            "preco_cto": prof.preco_cto,
            "preco_sp": prof.preco_sp,
            "preco_lr": prof.preco_lr,
            "preco_fusao": prof.preco_fusao,
            "preco_metro_lancamento": prof.preco_metro_lancamento,
        }
    return resultado


async def buscar_elemento_mesa_por_codigo(
    session: AsyncSession,
    obra_id: uuid.UUID,
    codigo_raw: str | None,
) -> RdoProjetoElemento | None:
    """Localiza elemento único na MESA da obra comparando chave canônica normalizada."""
    cod_norm = normalizar_codigo_elemento_mesa_canonico(codigo_raw)
    if not cod_norm:
        return None

    direto = (
        await session.execute(
            select(RdoProjetoElemento)
            .where(
                RdoProjetoElemento.obra_id == obra_id,
                func.upper(func.trim(RdoProjetoElemento.codigo)) == cod_norm,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if direto is not None:
        return direto

    todos = list(
        (
            await session.execute(
                select(RdoProjetoElemento)
                .where(RdoProjetoElemento.obra_id == obra_id)
                .order_by(RdoProjetoElemento.created_at.asc(), RdoProjetoElemento.id.asc())
            )
        )
        .scalars()
        .all()
    )
    for cand in todos:
        if normalizar_codigo_elemento_mesa_canonico(cand.codigo) == cod_norm:
            return cand
    return None


# =============================================================================
# REGRAS CENTRAIS v1.0.53 – v1.0.59 (DATA DE CORTE DE REPROVAÇÃO)
# =============================================================================


async def obter_data_corte_reprovacao_elemento(
    session: AsyncSession,
    elemento: RdoProjetoElemento,
) -> str | None:
    """Retorna a maior data YYYY-MM-DD entre fotos reprovadas / dias afetados no histórico (ou data da recusa)."""
    hist = (
        await session.execute(
            select(RdoProjetoElementoHistorico)
            .where(
                RdoProjetoElementoHistorico.projeto_elemento_id == elemento.id,
                RdoProjetoElementoHistorico.obra_id == elemento.obra_id,
                RdoProjetoElementoHistorico.acao == "reprovado",
            )
            .order_by(
                RdoProjetoElementoHistorico.created_at.desc(),
                RdoProjetoElementoHistorico.id.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    datas_reprovadas: set[str] = set()

    if hist is not None:
        for d_raw in _carregar_lista_json_segura(hist.dias_afetados_json):
            dt_iso = normalizar_data_iso_curta(d_raw)
            if dt_iso:
                datas_reprovadas.add(dt_iso)

        uuid_ids: list[uuid.UUID] = []
        legacy_ids: list[int] = []
        for raw_fid in _carregar_lista_json_segura(hist.foto_ids_json):
            s_fid = str(raw_fid).strip()
            if not s_fid:
                continue
            try:
                uuid_ids.append(uuid.UUID(s_fid))
            except ValueError:
                if s_fid.isdigit():
                    legacy_ids.append(int(s_fid))

        if uuid_ids:
            rows_dt = (
                await session.execute(
                    select(RdoEvidencia.data_msg).where(RdoEvidencia.id.in_(uuid_ids))
                )
            ).all()
            for (dt_raw,) in rows_dt:
                dt_iso = normalizar_data_iso_curta(dt_raw)
                if dt_iso:
                    datas_reprovadas.add(dt_iso)

        if legacy_ids:
            rows_leg = (
                await session.execute(
                    select(RdoEvidencia.data_msg).where(
                        RdoEvidencia.obra_id == elemento.obra_id,
                        RdoEvidencia.legacy_id.in_(legacy_ids),
                    )
                )
            ).all()
            for (dt_raw,) in rows_leg:
                dt_iso = normalizar_data_iso_curta(dt_raw)
                if dt_iso:
                    datas_reprovadas.add(dt_iso)

    cod_alvo = normalizar_codigo_elemento_mesa_canonico(elemento.codigo)
    if cod_alvo:
        ocultas = (
            await session.execute(
                select(
                    RdoEvidencia.data_msg,
                    RdoEvidencia.nome_elemento,
                    RdoEvidencia.lote,
                ).where(
                    RdoEvidencia.obra_id == elemento.obra_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(False),
                )
            )
        ).all()
        for dt_msg, nome_el, lote_el in ocultas:
            bruto = (nome_el or "").strip() or (lote_el or "").strip()
            if bruto and normalizar_codigo_elemento_mesa_canonico(bruto) == cod_alvo:
                dt_iso = normalizar_data_iso_curta(dt_msg)
                if dt_iso:
                    datas_reprovadas.add(dt_iso)

    if datas_reprovadas:
        return max(datas_reprovadas)

    if hist is not None:
        dt_fb = normalizar_data_iso_curta(hist.created_at)
        if dt_fb:
            return dt_fb

    dt_status = normalizar_data_iso_curta(elemento.status_atualizado_em)
    return dt_status or None


async def verificar_foto_bloqueada_por_reprovacao(
    session: AsyncSession,
    obra_id: uuid.UUID,
    codigo_elemento: str | None,
    data_msg: str | None,
) -> tuple[bool, str | None, RdoProjetoElemento | None]:
    """Verifica se uma foto não pode entrar no relatório por pertencer à data reprovada ou anterior.

    Retorna `(bloqueada, data_corte, elemento)`.
    """
    cod_norm = normalizar_codigo_elemento_mesa_canonico(codigo_elemento)
    if not cod_norm:
        return (False, None, None)

    elemento = await buscar_elemento_mesa_por_codigo(session, obra_id, cod_norm)
    if elemento is None:
        return (False, None, None)

    if (elemento.status_conferencia or "").strip().lower() != "reprovado":
        return (False, None, elemento)

    data_corte = await obter_data_corte_reprovacao_elemento(session, elemento)
    dt_foto = normalizar_data_iso_curta(data_msg)
    bloqueada = (not dt_foto) or (data_corte is not None and dt_foto <= data_corte)
    return (bloqueada, data_corte, elemento)


def formatar_mensagem_bloqueio_reprovacao(
    codigo: str,
    data_corte: str | None,
) -> str:
    data_corte_br = formatar_data_iso_para_br(data_corte) if data_corte else ""
    if data_corte_br:
        return (
            f"Elemento {codigo} está reprovado (data de corte {data_corte_br}): "
            "nenhuma foto dessa data ou anterior é aceita no relatório. "
            "Envie novas fotos em outro dia posterior para resolver a pendência."
        )
    return (
        f"Elemento {codigo} está reprovado: "
        "envie novas fotos com data válida em outro dia posterior para resolver a pendência."
    )


async def _ocultar_fotos_ate_data_corte(
    session: AsyncSession,
    obra_id: uuid.UUID,
    codigo_norm: str,
    data_corte: str | None,
) -> None:
    """Garante que todas as fotos do elemento com data_msg <= data_corte permaneçam ocultas."""
    cod_alvo = normalizar_codigo_elemento_mesa_canonico(codigo_norm)
    if not cod_alvo or not data_corte:
        return

    ativas = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    for ev in ativas:
        bruto = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        if not bruto or normalizar_codigo_elemento_mesa_canonico(bruto) != cod_alvo:
            continue
        dt_iso = normalizar_data_iso_curta(ev.data_msg)
        if not dt_iso or dt_iso <= data_corte:
            ev.incluir_relatorio = False


async def sincronizar_qtd_fusoes_elemento_para_fotos(
    session: AsyncSession,
    obra_id: uuid.UUID,
    codigo_norm: str,
    qtd_fusoes: int | None,
) -> list[str]:
    """Propaga `qtd_fusoes` do elemento para evidências de fusão vinculadas e retorna datas afetadas."""
    cod_alvo = normalizar_codigo_elemento_mesa_canonico(codigo_norm)
    if not cod_alvo:
        return []

    evs = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    datas_afetadas: set[str] = set()
    q_alvo = int(qtd_fusoes) if (qtd_fusoes is not None and int(qtd_fusoes) >= 0) else None

    for ev in evs:
        if not eh_evidencia_fusao(ev.secao, ev.elemento):
            continue
        bruto = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        if not bruto or normalizar_codigo_elemento_mesa_canonico(bruto) != cod_alvo:
            continue
        dt_iso = normalizar_data_iso_curta(ev.data_msg)
        if dt_iso:
            datas_afetadas.add(dt_iso)
        if ev.qtd_fusoes != q_alvo:
            ev.qtd_fusoes = q_alvo

    await session.flush()
    return sorted(datas_afetadas)


async def garantir_elemento_mesa_e_fusoes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    codigo_raw: str | None,
    *,
    elemento_ev: str = "",
    secao: str = "fusao",
    qtd_fusoes: int | None = None,
    atualizar_qtd_fusoes: bool = False,
    foto_ativa: bool = True,
    data_foto: str | None = None,
    foto_obj: RdoEvidencia | None = None,
    observacao_auto: str = "Cadastrado automaticamente via evidência de campo",
) -> dict[str, Any]:
    """Garante cadastro único do elemento na MESA, aplica regra de liberação da reprovação e sincroniza fusões."""
    cod_norm = normalizar_codigo_elemento_mesa_canonico(codigo_raw)
    q_in = int(qtd_fusoes) if (qtd_fusoes is not None and int(qtd_fusoes) >= 0) else None
    if not cod_norm:
        return {
            "criado": False,
            "liberado_de_reprovado": False,
            "bloqueada_por_reprovacao": False,
            "data_corte_reprovacao": None,
            "elemento_id": None,
            "codigo": None,
            "qtd_fusoes": q_in,
            "dias_afetados": [],
        }

    existente = await buscar_elemento_mesa_por_codigo(session, obra_id, cod_norm)
    if existente is None:
        if not codigo_elemento_mesa_eh_valido(cod_norm, elemento_ev=elemento_ev, secao=secao):
            return {
                "criado": False,
                "liberado_de_reprovado": False,
                "bloqueada_por_reprovacao": False,
                "data_corte_reprovacao": None,
                "elemento_id": None,
                "codigo": None,
                "qtd_fusoes": q_in,
                "dias_afetados": [],
            }
        tipo_final = inferir_tipo_elemento_mesa(cod_norm, elemento_ev)
        novo = RdoProjetoElemento(
            workspace_id=workspace_id,
            obra_id=obra_id,
            codigo=cod_norm,
            tipo=tipo_final,
            observacao=observacao_auto or None,
            qtd_fusoes=q_in,
        )
        session.add(novo)
        await session.flush()
        if foto_obj is not None:
            foto_obj.projeto_elemento_id = novo.id
        dias_afetados = await sincronizar_qtd_fusoes_elemento_para_fotos(
            session, obra_id, cod_norm, q_in
        )
        return {
            "criado": True,
            "liberado_de_reprovado": False,
            "bloqueada_por_reprovacao": False,
            "data_corte_reprovacao": None,
            "elemento_id": novo.id,
            "codigo": novo.codigo,
            "qtd_fusoes": q_in,
            "dias_afetados": dias_afetados,
        }

    if foto_obj is not None:
        foto_obj.projeto_elemento_id = existente.id

    cod_existente = (
        normalizar_codigo_elemento_mesa_canonico(existente.codigo) or existente.codigo
    )
    q_atual = int(existente.qtd_fusoes) if existente.qtd_fusoes is not None else None
    status_conf = (existente.status_conferencia or "").strip().lower()
    liberado_de_reprovado = False
    bloqueada_por_reprovacao = False
    data_corte_reprovacao: str | None = None

    if status_conf == "reprovado":
        data_corte = await obter_data_corte_reprovacao_elemento(session, existente)
        data_corte_reprovacao = data_corte
        dt_foto = normalizar_data_iso_curta(
            data_foto or (foto_obj.data_msg if foto_obj is not None else None)
        )
        pode_liberar = (
            bool(foto_ativa)
            and bool(dt_foto)
            and (data_corte is None or dt_foto > data_corte)
        )
        if pode_liberar:
            existente.status_conferencia = "conciliado"
            existente.motivo_reprovacao = None
            existente.status_atualizado_em = _now_utc_iso()
            await _ocultar_fotos_ate_data_corte(session, obra_id, cod_existente, data_corte)
            liberado_de_reprovado = True
        else:
            if foto_ativa:
                bloqueada_por_reprovacao = True
                if foto_obj is not None:
                    foto_obj.incluir_relatorio = False
            await _ocultar_fotos_ate_data_corte(session, obra_id, cod_existente, data_corte)

    if atualizar_qtd_fusoes:
        q_final = q_in
        if q_final != q_atual:
            existente.qtd_fusoes = q_final
    else:
        if q_atual is not None and q_atual > 0:
            q_final = q_atual
        elif q_atual is None and q_in is not None and q_in > 0:
            q_final = q_in
            existente.qtd_fusoes = q_final
        else:
            q_final = q_atual

    await session.flush()
    dias_afetados = await sincronizar_qtd_fusoes_elemento_para_fotos(
        session, obra_id, cod_existente, q_final
    )
    return {
        "criado": False,
        "liberado_de_reprovado": liberado_de_reprovado,
        "bloqueada_por_reprovacao": bloqueada_por_reprovacao,
        "data_corte_reprovacao": data_corte_reprovacao,
        "elemento_id": existente.id,
        "codigo": existente.codigo,
        "qtd_fusoes": q_final,
        "dias_afetados": dias_afetados,
    }


async def _get_or_create_diario_para_data(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra: RdoObra,
    data_iso: str,
) -> RdoDiario:
    diario = (
        await session.execute(
            select(RdoDiario).where(
                RdoDiario.obra_id == obra.id,
                RdoDiario.data == data_iso,
            )
        )
    ).scalar_one_or_none()
    if diario is not None:
        return diario

    dt = datetime.date.fromisoformat(data_iso)
    mensal = (
        await session.execute(
            select(RdoMensal).where(
                RdoMensal.obra_id == obra.id,
                RdoMensal.ano == dt.year,
                RdoMensal.mes == dt.month,
            )
        )
    ).scalar_one_or_none()
    if mensal is None:
        mensal = RdoMensal(
            workspace_id=workspace_id,
            obra_id=obra.id,
            ano=dt.year,
            mes=dt.month,
            ticket=(obra.ticket_padrao or "").strip() or None,
        )
        session.add(mensal)
        await session.flush()

    diario = RdoDiario(
        workspace_id=workspace_id,
        obra_id=obra.id,
        rdo_mensal_id=mensal.id,
        data=data_iso,
        dia=dt.day,
    )
    session.add(diario)
    await session.flush()
    return diario


async def recalcular_fusoes_dias_do_elemento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    codigo_raw: str | None = None,
    *,
    datas_extras: Iterable[str | None] | None = None,
    remover_do_rdo: bool = False,
    restaurar_no_rdo: bool = False,
) -> list[str]:
    """Recalcula RDOs diários afetados por um elemento, removendo ou restaurando trechos de fusão."""
    datas: set[str] = set()
    datas_ativas_elem: set[str] = set()
    for d in datas_extras or ():
        dt_iso = normalizar_data_iso_curta(d)
        if dt_iso:
            datas.add(dt_iso)

    cod_alvo = normalizar_codigo_elemento_mesa_canonico(codigo_raw)
    elem_obj = (
        await buscar_elemento_mesa_por_codigo(session, obra_id, cod_alvo)
        if cod_alvo
        else None
    )

    if cod_alvo:
        ev_rows = (
            await session.execute(
                select(
                    RdoEvidencia.data_msg,
                    RdoEvidencia.secao,
                    RdoEvidencia.elemento,
                    RdoEvidencia.nome_elemento,
                    RdoEvidencia.lote,
                    RdoEvidencia.excluida,
                    RdoEvidencia.incluir_relatorio,
                ).where(RdoEvidencia.obra_id == obra_id)
            )
        ).all()
        for dt_msg, sec, el_ev, nome_el, lote_el, excl, inc_rel in ev_rows:
            if not eh_evidencia_fusao(sec, el_ev):
                continue
            bruto = (nome_el or "").strip() or (lote_el or "").strip()
            if not bruto or normalizar_codigo_elemento_mesa_canonico(bruto) != cod_alvo:
                continue
            dt_s = normalizar_data_iso_curta(dt_msg)
            if dt_s:
                datas.add(dt_s)
                if not excl and inc_rel:
                    datas_ativas_elem.add(dt_s)

        tr_rows = (
            await session.execute(
                select(RdoTrecho, RdoDiario.data)
                .join(RdoDiario, RdoDiario.id == RdoTrecho.rdo_diario_id)
                .where(
                    RdoDiario.obra_id == obra_id,
                    RdoTrecho.secao == "fusao",
                )
            )
        ).all()
        for tr, dt_d in tr_rows:
            if tr.caixa and normalizar_codigo_elemento_mesa_canonico(tr.caixa) == cod_alvo:
                dt_s = normalizar_data_iso_curta(dt_d)
                if dt_s:
                    datas.add(dt_s)
                if remover_do_rdo:
                    await session.delete(tr)

    await session.flush()

    obra = await _ensure_obra(session, workspace_id, obra_id)
    dias_recalculados: list[str] = []

    for dt_iso in sorted(datas):
        diario = (
            await session.execute(
                select(RdoDiario).where(
                    RdoDiario.obra_id == obra_id,
                    RdoDiario.data == dt_iso,
                )
            )
        ).scalar_one_or_none()

        if diario is None:
            if restaurar_no_rdo and cod_alvo and dt_iso in datas_ativas_elem:
                diario = await _get_or_create_diario_para_data(
                    session, workspace_id, obra, dt_iso
                )
            else:
                continue

        if restaurar_no_rdo and cod_alvo and dt_iso in datas_ativas_elem:
            existentes_fus = list(
                (
                    await session.execute(
                        select(RdoTrecho).where(
                            RdoTrecho.rdo_diario_id == diario.id,
                            RdoTrecho.secao == "fusao",
                        )
                    )
                )
                .scalars()
                .all()
            )
            ja_tem = any(
                normalizar_codigo_elemento_mesa_canonico(t.caixa) == cod_alvo
                for t in existentes_fus
            )
            if not ja_tem:
                ordem_next = max((int(t.ordem_item or 0) for t in existentes_fus), default=0) + 1
                idx0 = ordem_next - 1
                if idx0 < 10:
                    lado, ex_row = "col1", 21 + idx0
                elif idx0 < 20:
                    lado, ex_row = "col2", 21 + (idx0 - 10)
                elif idx0 < 30:
                    lado, ex_row = "col3", 21 + (idx0 - 20)
                elif idx0 < 40:
                    lado, ex_row = "col4", 21 + (idx0 - 30)
                else:
                    lado, ex_row = "excedente", 41 + (idx0 - 40)
                session.add(
                    RdoTrecho(
                        workspace_id=workspace_id,
                        rdo_diario_id=diario.id,
                        secao="fusao",
                        ordem_item=ordem_next,
                        excel_row=ex_row,
                        col_lado=lado,
                        projeto_elemento_id=elem_obj.id if elem_obj else None,
                        caixa=elem_obj.codigo if elem_obj else cod_alvo,
                        quantidade=float(elem_obj.qtd_fusoes or 0) if elem_obj else 0.0,
                    )
                )
                await session.flush()

        await aplicar_kits_e_recalcular_dia(session, obra_id, diario)
        dias_recalculados.append(dt_iso)

    await session.flush()
    return dias_recalculados


# =============================================================================
# CRUD MESA DE ELEMENTOS
# =============================================================================


async def listar_elementos_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    tipo: str | None = None,
    status: str | None = None,
    rdo_status: str | None = None,
    pop: str | None = None,
    area: str | None = None,
    porta: str | None = None,
    prestador_id: str | None = None,
    busca: str | None = None,
) -> dict[str, Any]:
    """Lista elementos da MESA com conciliação, datas de RDO/evidência, prestadores e KPIs."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)

    elementos = list(
        (
            await session.execute(
                select(RdoProjetoElemento)
                .where(
                    RdoProjetoElemento.workspace_id == workspace_id,
                    RdoProjetoElemento.obra_id == obra_id,
                )
                .order_by(RdoProjetoElemento.tipo.asc(), RdoProjetoElemento.codigo.asc())
            )
        )
        .scalars()
        .all()
    )

    evidencias = list(
        (
            await session.execute(
                select(RdoEvidencia)
                .where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                )
                .order_by(
                    RdoEvidencia.data_msg.desc(),
                    RdoEvidencia.hora_msg.desc(),
                    RdoEvidencia.created_at.desc(),
                )
            )
        )
        .scalars()
        .all()
    )

    tier_map = await carregar_tiers_evidencias(session, evidencias)
    evidencias_ativas_map: dict[str, list[RdoEvidencia]] = defaultdict(list)
    evidencias_ocultas_map: dict[str, list[RdoEvidencia]] = defaultdict(list)
    for ev in evidencias:
        raw_code = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        code_k = normalizar_codigo_elemento_mesa_canonico(raw_code)
        if not code_k:
            continue
        if ev.incluir_relatorio:
            evidencias_ativas_map[code_k].append(ev)
        else:
            evidencias_ocultas_map[code_k].append(ev)

    recusas_rows = (
        await session.execute(
            select(
                RdoProjetoElementoHistorico.projeto_elemento_id,
                func.count(RdoProjetoElementoHistorico.id),
            )
            .where(
                RdoProjetoElementoHistorico.obra_id == obra_id,
                RdoProjetoElementoHistorico.acao == "reprovado",
            )
            .group_by(RdoProjetoElementoHistorico.projeto_elemento_id)
        )
    ).all()
    recusas_count_map = {el_id: int(cnt or 0) for el_id, cnt in recusas_rows}

    trechos_fus = (
        await session.execute(
            select(
                RdoTrecho.caixa,
                RdoTrecho.quantidade,
                RdoDiario.data,
                RdoDiario.dia,
                RdoMensal.ano,
                RdoMensal.mes,
            )
            .join(RdoDiario, RdoDiario.id == RdoTrecho.rdo_diario_id)
            .outerjoin(RdoMensal, RdoMensal.id == RdoDiario.rdo_mensal_id)
            .where(
                RdoDiario.obra_id == obra_id,
                func.lower(func.trim(RdoTrecho.secao)) == "fusao",
                RdoTrecho.caixa.is_not(None),
            )
        )
    ).all()
    fusoes_trecho_map: dict[str, int] = defaultdict(int)
    rdo_datas_map: dict[str, set[str]] = defaultdict(set)
    for caixa, qtd_tr, dt_d, dia_d, ano_m, mes_m in trechos_fus:
        cx_k = normalizar_codigo_elemento_mesa_canonico(caixa)
        if not cx_k:
            continue
        if float(qtd_tr or 0) > 0:
            fusoes_trecho_map[cx_k] += int(round(float(qtd_tr)))
        dt_iso = normalizar_data_iso_curta(dt_d)
        if not dt_iso and ano_m and mes_m and dia_d:
            dt_iso = f"{int(ano_m):04d}-{int(mes_m):02d}-{int(dia_d):02d}"
        if dt_iso:
            rdo_datas_map[cx_k].add(dt_iso)

    itens_conciliados: list[dict[str, Any]] = []
    pops_set: set[str] = set()
    areas_set: set[str] = set()
    portas_set: set[str] = set()

    for el in elementos:
        c_key = normalizar_codigo_elemento_mesa_canonico(el.codigo)
        segs = _extrair_segmentos_codigo(c_key)
        if segs["pop"]:
            pops_set.add(segs["pop"])
        if segs["area"]:
            areas_set.add(segs["area"])
        if segs["porta"]:
            portas_set.add(segs["porta"])

        evs_ativas = evidencias_ativas_map.get(c_key, [])
        evs_ocultas = evidencias_ocultas_map.get(c_key, [])
        conciliado = len(evs_ativas) > 0
        status_efetivo = _calcular_status_efetivo_elemento(conciliado, el.status_conferencia)

        evs = evs_ativas if evs_ativas else (evs_ocultas if status_efetivo == "reprovado" else [])
        total_fotos = len(evs)
        tem_nova_evidencia = status_efetivo == "reprovado" and len(evs_ativas) > 0
        pode_alterar_status = conciliado or (status_efetivo == "reprovado")
        qtd_recusas = recusas_count_map.get(el.id, 0)

        data_corte_rep: str | None = None
        if status_efetivo == "reprovado":
            data_corte_rep = await obter_data_corte_reprovacao_elemento(session, el)

        tem_medicao = any(
            "medição" in (f.elemento or "").lower()
            or "medicao" in (f.elemento or "").lower()
            or "power" in (f.elemento or "").lower()
            for f in evs
        )
        potencia_medida: float | None = None
        for f in evs:
            if f.metro is not None:
                potencia_medida = float(f.metro)
                break

        data_evidencia: str | None = None
        for f in evs:
            d_iso_f = normalizar_data_iso_curta(f.data_msg)
            if d_iso_f:
                data_evidencia = formatar_data_iso_para_br(d_iso_f)
                break

        datas_rdo_iso = sorted(rdo_datas_map.get(c_key, set()), reverse=True)
        datas_rdo = [formatar_data_iso_para_br(d) for d in datas_rdo_iso]
        data_rdo_iso = datas_rdo_iso[0] if datas_rdo_iso else None
        data_rdo = datas_rdo[0] if datas_rdo else None
        aplicado_rdo = len(datas_rdo_iso) > 0

        datas_ev_iso_set = {
            dt_f for f in evs_ativas if (dt_f := normalizar_data_iso_curta(f.data_msg))
        }
        datas_evidencia_iso = sorted(datas_ev_iso_set, reverse=True)
        datas_evidencia = [formatar_data_iso_para_br(d) for d in datas_evidencia_iso]

        datas_rdo_set = set(datas_rdo_iso)
        data_divergente = bool(
            aplicado_rdo
            and datas_evidencia_iso
            and any(d not in datas_rdo_set for d in datas_evidencia_iso)
        )

        prestadores_unicos: list[str] = []
        prestador_ids_unicos: list[uuid.UUID] = []
        prestadores_item: list[dict[str, Any]] = []
        vistos_pids: set[uuid.UUID] = set()
        for f in evs:
            pid = f.prestador_profile_id
            if pid is None:
                continue
            p_nome = (pessoas_map.get(pid, {}).get("nome") or f"Prestador {str(pid)[:8]}").strip()
            if p_nome and p_nome not in prestadores_unicos:
                prestadores_unicos.append(p_nome)
            if pid not in vistos_pids:
                vistos_pids.add(pid)
                prestador_ids_unicos.append(pid)
                prestadores_item.append({"id": pid, "nome": p_nome})
        prestador_evidencia = ", ".join(prestadores_unicos) if prestadores_unicos else None

        tem_instalacao = any(
            "instalação" in (f.elemento or "").lower()
            or "identificação" in (f.elemento or "").lower()
            or "identificacao" in (f.elemento or "").lower()
            for f in evs
        )

        motivo_reprov = (
            (el.motivo_reprovacao or "").strip() or None
            if status_efetivo == "reprovado"
            else None
        )
        if el.qtd_fusoes is not None:
            qtd_fusoes_elem = int(el.qtd_fusoes)
        else:
            max_ev_fus = max((int(f.qtd_fusoes or 0) for f in evs_ativas), default=0)
            qtd_fusoes_elem = max_ev_fus if max_ev_fus > 0 else int(fusoes_trecho_map.get(c_key, 0))

        fusao_executada_flag = (len(evs_ativas) > 0) or aplicado_rdo
        qtd_fusoes_executadas = (
            qtd_fusoes_elem
            if (status_efetivo != "reprovado" and fusao_executada_flag)
            else 0
        )

        fotos_resumo: list[dict[str, Any]] = []
        for f in evs[:15]:
            p_nome_f = (
                pessoas_map.get(f.prestador_profile_id, {}).get("nome")
                if f.prestador_profile_id
                else None
            )
            fotos_resumo.append(
                {
                    "id": f.id,
                    "legacy_id": f.legacy_id,
                    "origem": f.origem or "whatsapp",
                    "arquivo_nome": f.arquivo_nome,
                    **evidencia_media_urls(f, tier_map),
                    "secao": f.secao or "fusao",
                    "elemento": f.elemento or "Evidência",
                    "nome_elemento": f.nome_elemento or f.lote or el.codigo,
                    "lote": f.lote or f.nome_elemento or el.codigo,
                    "funcao_bobina": f.funcao_bobina or "identificacao",
                    "incluir_relatorio": bool(f.incluir_relatorio),
                    "qtd_fusoes": qtd_fusoes_elem if qtd_fusoes_elem > 0 else f.qtd_fusoes,
                    "data_msg": f.data_msg,
                    "hora_msg": f.hora_msg,
                    "remetente": f.remetente,
                    "prestador_profile_id": f.prestador_profile_id,
                    "prestador_nome": p_nome_f,
                    "metro": f.metro,
                    "mensagem": f.mensagem,
                }
            )

        itens_conciliados.append(
            {
                "id": el.id,
                "obra_id": el.obra_id,
                "codigo": el.codigo,
                "tipo": el.tipo,
                "pop": segs["pop"],
                "area": segs["area"],
                "porta": segs["porta"],
                "observacao": el.observacao,
                "conciliado": conciliado,
                "status": status_efetivo,
                "motivo_reprovacao": motivo_reprov,
                "status_atualizado_em": el.status_atualizado_em,
                "data_corte_reprovacao": data_corte_rep,
                "total_fotos": total_fotos,
                "total_fotos_ativas": len(evs_ativas),
                "total_fotos_ocultas": len(evs_ocultas),
                "qtd_recusas": qtd_recusas,
                "qtd_fusoes": qtd_fusoes_elem,
                "qtd_fusoes_executadas": qtd_fusoes_executadas,
                "tem_nova_evidencia": tem_nova_evidencia,
                "pode_alterar_status": pode_alterar_status,
                "tem_medicao": tem_medicao,
                "potencia_medida": potencia_medida,
                "data_evidencia": data_evidencia,
                "datas_evidencia": datas_evidencia,
                "datas_evidencia_iso": datas_evidencia_iso,
                "data_rdo": data_rdo,
                "data_rdo_iso": data_rdo_iso,
                "datas_rdo": datas_rdo,
                "datas_rdo_iso": datas_rdo_iso,
                "aplicado_rdo": aplicado_rdo,
                "data_divergente": data_divergente,
                "prestador_nome": prestador_evidencia,
                "prestador_ids": prestador_ids_unicos,
                "prestadores": prestadores_item,
                "tem_instalacao": tem_instalacao,
                "fotos": fotos_resumo,
            }
        )

    itens_filtrados = [
        it
        for it in itens_conciliados
        if _corresponde_segmento(
            {"pop": it["pop"], "area": it["area"], "porta": it["porta"]},
            pop,
            area,
            porta,
        )
    ]

    if busca and busca.strip():
        b_low = busca.strip().lower()
        itens_filtrados = [
            it
            for it in itens_filtrados
            if b_low in str(it["codigo"]).lower()
            or (it.get("observacao") and b_low in str(it["observacao"]).lower())
            or (it.get("prestador_nome") and b_low in str(it["prestador_nome"]).lower())
            or (it.get("motivo_reprovacao") and b_low in str(it["motivo_reprovacao"]).lower())
            or (it.get("data_rdo") and b_low in str(it["data_rdo"]).lower())
            or any(b_low in d.lower() for d in (it.get("datas_rdo") or []))
        ]

    prestadores_disp_map: dict[uuid.UUID, dict[str, Any]] = {}
    total_sem_prestador = 0
    for it in itens_filtrados:
        p_list = it.get("prestadores") or []
        if not p_list:
            total_sem_prestador += 1
            continue
        for p_obj in p_list:
            pid_k: uuid.UUID = p_obj["id"]
            if pid_k not in prestadores_disp_map:
                prestadores_disp_map[pid_k] = {
                    "id": pid_k,
                    "nome": p_obj["nome"],
                    "total": 0,
                }
            prestadores_disp_map[pid_k]["total"] += 1
    prestadores_lista = sorted(
        prestadores_disp_map.values(),
        key=lambda x: str(x["nome"]).upper(),
    )

    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    if modo_prest == "sem_prestador":
        itens_filtrados = [it for it in itens_filtrados if not (it.get("prestador_ids") or [])]
    elif modo_prest == "id" and pid_sel is not None:
        itens_filtrados = [
            it for it in itens_filtrados if pid_sel in (it.get("prestador_ids") or [])
        ]

    por_tipo: dict[str, int] = defaultdict(int)
    for it in itens_filtrados:
        t_up = str(it["tipo"] or "OUTRO").strip().upper()
        por_tipo[t_up] += 1
    por_tipo["CEO_TOTAL"] = (
        por_tipo.get("CEO", 0) + por_tipo.get("CEOSP", 0) + por_tipo.get("CEOLR", 0)
    )

    if tipo and tipo.strip().lower() != "todos":
        itens_filtrados = [
            it for it in itens_filtrados if _tipo_corresponde_filtro_mesa(it["tipo"], tipo)
        ]

    itens_kpi = list(itens_filtrados)
    total_projeto = len(itens_kpi)
    total_pendentes = sum(1 for it in itens_kpi if it["status"] == "pendente")
    total_conciliados = sum(1 for it in itens_kpi if it["status"] == "conciliado")
    total_aprovados = sum(1 for it in itens_kpi if it["status"] == "aprovado")
    total_reprovados = sum(1 for it in itens_kpi if it["status"] == "reprovado")
    total_faturados = sum(1 for it in itens_kpi if it["status"] == "faturado")
    total_com_foto = sum(1 for it in itens_kpi if it["conciliado"])
    total_com_medicao = sum(1 for it in itens_kpi if it["tem_medicao"])
    total_fusoes = sum(int(it.get("qtd_fusoes_executadas") or 0) for it in itens_kpi)
    total_com_rdo = sum(1 for it in itens_kpi if it["aplicado_rdo"])
    total_sem_rdo = sum(1 for it in itens_kpi if not it["aplicado_rdo"])
    total_data_divergente = sum(1 for it in itens_kpi if it["data_divergente"])
    pct_conciliado = round((total_conciliados / total_projeto * 100), 1) if total_projeto else 0.0
    pct_aprovado = round((total_aprovados / total_projeto * 100), 1) if total_projeto else 0.0
    pct_faturado = round((total_faturados / total_projeto * 100), 1) if total_projeto else 0.0

    if status:
        st_low = status.strip().lower()
        if st_low in ("pendente", "conciliado", "aprovado", "reprovado", "faturado"):
            itens_filtrados = [it for it in itens_filtrados if it["status"] == st_low]

    if rdo_status:
        rs_low = rdo_status.strip().lower()
        if rs_low == "com_rdo":
            itens_filtrados = [it for it in itens_filtrados if it["aplicado_rdo"]]
        elif rs_low == "sem_rdo":
            itens_filtrados = [it for it in itens_filtrados if not it["aplicado_rdo"]]
        elif rs_low == "divergente":
            itens_filtrados = [it for it in itens_filtrados if it["data_divergente"]]

    segmentos = {
        "pops": sorted(pops_set, key=_chave_ordem_segmento),
        "areas": sorted(areas_set, key=_chave_ordem_segmento),
        "portas": sorted(portas_set, key=_chave_ordem_segmento),
    }

    return {
        "resumo": {
            "obra_id": obra.id,
            "obra_nome": obra.nome,
            "total_projeto": total_projeto,
            "total_pendentes": total_pendentes,
            "total_conciliados": total_conciliados,
            "total_aprovados": total_aprovados,
            "total_reprovados": total_reprovados,
            "total_faturados": total_faturados,
            "total_com_foto": total_com_foto,
            "total_com_medicao": total_com_medicao,
            "total_fusoes": total_fusoes,
            "total_com_rdo": total_com_rdo,
            "total_sem_rdo": total_sem_rdo,
            "total_data_divergente": total_data_divergente,
            "total_sem_prestador": total_sem_prestador,
            "pct_conciliado": pct_conciliado,
            "pct_aprovado": pct_aprovado,
            "pct_faturado": pct_faturado,
            "por_tipo": dict(por_tipo),
            "segmentos": segmentos,
        },
        "segmentos": segmentos,
        "segmentos_disponiveis": segmentos,
        "prestadores": prestadores_lista,
        "itens": itens_filtrados,
    }


async def obter_detalhes_elemento_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
) -> dict[str, Any]:
    """Retorna detalhes completos de um elemento da MESA: metadados, data de corte, evidências e histórico."""
    await _ensure_obra(session, workspace_id, obra_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)

    el = (
        await session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.id == elemento_id,
                RdoProjetoElemento.obra_id == obra_id,
                RdoProjetoElemento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if el is None:
        raise NotFoundException(message="Elemento não encontrado na MESA desta obra.")

    c_key = normalizar_codigo_elemento_mesa_canonico(el.codigo)
    segs = _extrair_segmentos_codigo(c_key)

    ev_rows = (
        await session.execute(
            select(RdoEvidencia)
            .where(
                RdoEvidencia.workspace_id == workspace_id,
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
            )
            .order_by(
                RdoEvidencia.data_msg.desc(),
                RdoEvidencia.hora_msg.desc(),
                RdoEvidencia.created_at.desc(),
            )
        )
    ).scalars().all()

    matched_evs: list[RdoEvidencia] = []
    for ev in ev_rows:
        if ev.projeto_elemento_id == el.id:
            matched_evs.append(ev)
            continue
        raw_c = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        if normalizar_codigo_elemento_mesa_canonico(raw_c) == c_key:
            matched_evs.append(ev)

    tier_map = await carregar_tiers_evidencias(session, matched_evs)
    has_ativa = any(bool(ev.incluir_relatorio) for ev in matched_evs)
    status_efetivo = _calcular_status_efetivo_elemento(has_ativa, el.status_conferencia)
    data_corte_rep: str | None = None
    if status_efetivo == "reprovado":
        data_corte_rep = await obter_data_corte_reprovacao_elemento(session, el)

    evidencias_payload: list[dict[str, Any]] = []
    for ev in matched_evs:
        dt_iso = normalizar_data_iso_curta(ev.data_msg)
        apos_corte = bool(data_corte_rep and dt_iso and dt_iso > data_corte_rep)
        bloqueada = bool(
            status_efetivo == "reprovado"
            and data_corte_rep
            and (not dt_iso or dt_iso <= data_corte_rep)
        )
        p_nome = (
            pessoas_map.get(ev.prestador_profile_id, {}).get("nome")
            if ev.prestador_profile_id
            else None
        )
        evidencias_payload.append(
            {
                "id": ev.id,
                "legacy_id": ev.legacy_id,
                "obra_id": ev.obra_id,
                "arquivo_nome": ev.arquivo_nome,
                **evidencia_media_urls(ev, tier_map),
                "data_msg": dt_iso or ev.data_msg,
                "data_formatada": formatar_data_iso_para_br(dt_iso),
                "hora_msg": ev.hora_msg,
                "remetente": ev.remetente,
                "mensagem": ev.mensagem,
                "secao": ev.secao or "fusao",
                "elemento": ev.elemento,
                "nome_elemento": ev.nome_elemento or el.codigo,
                "lote": ev.lote,
                "funcao_bobina": ev.funcao_bobina,
                "metro": ev.metro,
                "qtd_fusoes": ev.qtd_fusoes,
                "incluir_relatorio": bool(ev.incluir_relatorio),
                "excluida": bool(ev.excluida),
                "prestador_profile_id": ev.prestador_profile_id,
                "prestador_nome": p_nome,
                "origem": ev.origem or "whatsapp",
                "apos_data_corte": apos_corte,
                "bloqueada_por_reprovacao": bloqueada,
                "data_corte": data_corte_rep,
            }
        )

    hist_rows = (
        await session.execute(
            select(RdoProjetoElementoHistorico)
            .where(
                RdoProjetoElementoHistorico.workspace_id == workspace_id,
                RdoProjetoElementoHistorico.obra_id == obra_id,
                RdoProjetoElementoHistorico.projeto_elemento_id == el.id,
            )
            .order_by(RdoProjetoElementoHistorico.created_at.desc())
        )
    ).scalars().all()

    historico_payload: list[dict[str, Any]] = []
    for h in hist_rows:
        dt_fmt, _ = formatar_data_hora_br(h.created_at)
        historico_payload.append(
            {
                "id": h.id,
                "acao": h.acao,
                "tipo_pendencia": h.tipo_pendencia,
                "motivo": h.motivo,
                "usuario_nome": h.usuario_nome or "Sistema",
                "qtd_fotos_afetadas": int(h.qtd_fotos_afetadas or 0),
                "created_at": h.created_at.isoformat() if h.created_at else None,
                "data_formatada": dt_fmt,
            }
        )

    return {
        "elemento": {
            "id": el.id,
            "obra_id": el.obra_id,
            "codigo": el.codigo,
            "tipo": el.tipo,
            "pop": segs["pop"],
            "area": segs["area"],
            "porta": segs["porta"],
            "observacao": el.observacao,
            "qtd_fusoes": el.qtd_fusoes,
            "status": status_efetivo,
            "status_conferencia": status_efetivo,
            "motivo_reprovacao": el.motivo_reprovacao if status_efetivo == "reprovado" else None,
            "status_atualizado_em": el.status_atualizado_em,
            "data_corte_reprovacao": data_corte_rep,
        },
        "data_corte_reprovacao": data_corte_rep,
        "evidencias": evidencias_payload,
        "historico": historico_payload,
    }


async def criar_elemento_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    codigo: str,
    tipo: str = "CTO",
    observacao: str | None = None,
    qtd_fusoes: int | None = None,
) -> dict[str, Any]:
    await _ensure_obra(session, workspace_id, obra_id)
    cod = normalizar_codigo_elemento_mesa_canonico(codigo)
    if not cod:
        raise AppException(message="Código do elemento é obrigatório.", status_code=400)
    tipo_final = normalizar_tipo_elemento_mesa(tipo)
    q_fus = int(qtd_fusoes) if (qtd_fusoes is not None and int(qtd_fusoes) >= 0) else None

    existente = await buscar_elemento_mesa_por_codigo(session, obra_id, cod)
    if existente is not None:
        return {
            "sucesso": True,
            "id": existente.id,
            "obra_id": obra_id,
            "codigo": existente.codigo,
            "tipo": existente.tipo,
            "observacao": existente.observacao,
            "qtd_fusoes": existente.qtd_fusoes,
            "ja_existia": True,
            "message": f"Elemento '{existente.codigo}' já está cadastrado na MESA.",
        }

    novo = RdoProjetoElemento(
        workspace_id=workspace_id,
        obra_id=obra_id,
        codigo=cod,
        tipo=tipo_final,
        observacao=(observacao or "").strip() or None,
        qtd_fusoes=q_fus,
    )
    session.add(novo)
    await session.flush()

    if q_fus is not None:
        dias_sync = await sincronizar_qtd_fusoes_elemento_para_fotos(
            session, obra_id, cod, q_fus
        )
        if dias_sync:
            await recalcular_fusoes_dias_do_elemento(
                session, workspace_id, obra_id, cod, datas_extras=dias_sync
            )

    return {
        "sucesso": True,
        "id": novo.id,
        "obra_id": obra_id,
        "codigo": novo.codigo,
        "tipo": novo.tipo,
        "observacao": novo.observacao,
        "qtd_fusoes": novo.qtd_fusoes,
        "ja_existia": False,
        "message": f"Elemento '{novo.codigo}' adicionado à MESA com sucesso!",
    }


async def atualizar_elemento_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    *,
    codigo: str | None = None,
    tipo: str | None = None,
    observacao: str | None = None,
    qtd_fusoes: int | None = None,
    fields_set: set[str] | None = None,
) -> dict[str, Any]:
    await _ensure_obra(session, workspace_id, obra_id)
    atual = (
        await session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.id == elemento_id,
                RdoProjetoElemento.obra_id == obra_id,
                RdoProjetoElemento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if atual is None:
        raise NotFoundException(message="Elemento não encontrado nesta obra.")

    fset = fields_set if fields_set is not None else {"codigo", "tipo", "observacao", "qtd_fusoes"}
    cod_antigo_norm = normalizar_codigo_elemento_mesa_canonico(atual.codigo)

    if "codigo" in fset and codigo is not None:
        cod_novo = normalizar_codigo_elemento_mesa_canonico(codigo)
        if not cod_novo:
            raise AppException(message="Código do elemento é obrigatório.", status_code=400)
        dup = await buscar_elemento_mesa_por_codigo(session, obra_id, cod_novo)
        if dup is not None and dup.id != atual.id:
            raise AppException(
                message=f"Já existe outro elemento cadastrado nesta obra com o código '{dup.codigo}'.",
                status_code=400,
            )
        atual.codigo = cod_novo

    if "tipo" in fset and tipo is not None:
        atual.tipo = normalizar_tipo_elemento_mesa(tipo)

    if "observacao" in fset:
        atual.observacao = (observacao or "").strip() or None

    if "qtd_fusoes" in fset:
        atual.qtd_fusoes = (
            int(qtd_fusoes) if (qtd_fusoes is not None and int(qtd_fusoes) >= 0) else None
        )

    await session.flush()

    cod_final = normalizar_codigo_elemento_mesa_canonico(atual.codigo)
    if "qtd_fusoes" in fset or cod_final != cod_antigo_norm:
        dias_sync = await sincronizar_qtd_fusoes_elemento_para_fotos(
            session, obra_id, cod_final, atual.qtd_fusoes
        )
        if dias_sync:
            await recalcular_fusoes_dias_do_elemento(
                session, workspace_id, obra_id, cod_final, datas_extras=dias_sync
            )
        if cod_antigo_norm and cod_antigo_norm != cod_final:
            await recalcular_fusoes_dias_do_elemento(
                session, workspace_id, obra_id, cod_antigo_norm
            )

    return {
        "sucesso": True,
        "id": atual.id,
        "obra_id": obra_id,
        "codigo": atual.codigo,
        "tipo": atual.tipo,
        "observacao": atual.observacao,
        "qtd_fusoes": atual.qtd_fusoes,
        "message": f"Elemento '{atual.codigo}' ({atual.tipo}) atualizado com sucesso!",
    }


async def deletar_elemento_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
) -> dict[str, Any]:
    await _ensure_obra(session, workspace_id, obra_id)
    atual = (
        await session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.id == elemento_id,
                RdoProjetoElemento.obra_id == obra_id,
                RdoProjetoElemento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if atual is None:
        raise NotFoundException(message="Elemento não encontrado nesta obra.")
    await session.delete(atual)
    await session.flush()
    return {"ok": True, "id": elemento_id}


async def importar_elementos_lote(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    texto: str,
    tipo: str = "CTO",
    observacao: str | None = None,
    ignorar_duplicados: bool = True,
) -> dict[str, Any]:
    """Importa elementos em lote (`CODIGO;FUSOES` ou `CODIGO\\tFUSOES` ou `CODIGO`)."""
    await _ensure_obra(session, workspace_id, obra_id)
    linhas = [ln.strip() for ln in (texto or "").splitlines() if ln.strip()]
    if not linhas:
        raise AppException(message="Nenhum código de elemento informado.", status_code=400)

    tipo_base = normalizar_tipo_elemento_mesa(tipo)
    existentes_rows = (
        await session.execute(
            select(RdoProjetoElemento.codigo).where(RdoProjetoElemento.obra_id == obra_id)
        )
    ).all()
    existentes: set[str] = {
        normalizar_codigo_elemento_mesa_canonico(c) for (c,) in existentes_rows if c
    }

    count_inseridos = 0
    count_duplicados = 0
    codigos_sync_fusoes: list[str] = []

    for raw_line in linhas:
        partes_l = re.split(r"[\t;]+", raw_line.strip())
        cod_bruto = partes_l[0].strip() if partes_l else ""
        qtd_fus_linha: int | None = None
        if len(partes_l) >= 2:
            tok_q = partes_l[1].strip()
            if tok_q.isdigit():
                qtd_fus_linha = int(tok_q)
        codigo = normalizar_codigo_elemento_mesa_canonico(cod_bruto)
        if not codigo:
            continue

        if codigo in existentes:
            if not ignorar_duplicados:
                raise AppException(
                    message=f"Elemento duplicado na obra: {codigo}",
                    status_code=400,
                )
            count_duplicados += 1
            continue

        if tipo_base == "CEO":
            inf = inferir_tipo_elemento_mesa(codigo)
            tipo_final = inf if inf in ("CEOSP", "CEOLR") else "CEO"
        else:
            tipo_final = tipo_base

        session.add(
            RdoProjetoElemento(
                workspace_id=workspace_id,
                obra_id=obra_id,
                codigo=codigo,
                tipo=tipo_final,
                observacao=(observacao or "").strip() or None,
                qtd_fusoes=qtd_fus_linha,
            )
        )
        existentes.add(codigo)
        count_inseridos += 1
        if qtd_fus_linha is not None:
            codigos_sync_fusoes.append(codigo)

    await session.flush()

    for cod_s in codigos_sync_fusoes:
        elem_s = await buscar_elemento_mesa_por_codigo(session, obra_id, cod_s)
        if elem_s is not None:
            dias_sync = await sincronizar_qtd_fusoes_elemento_para_fotos(
                session, obra_id, cod_s, elem_s.qtd_fusoes
            )
            if dias_sync:
                await recalcular_fusoes_dias_do_elemento(
                    session, workspace_id, obra_id, cod_s, datas_extras=dias_sync
                )

    return {
        "sucesso": True,
        "total_processados": len(linhas),
        "total_inseridos": count_inseridos,
        "total_duplicados": count_duplicados,
        "message": (
            f"{count_inseridos} elementos importados com sucesso! "
            f"({count_duplicados} já existentes ignorados)."
        ),
    }


async def aprovar_elemento_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    *,
    status_destino: str = "aprovado",
) -> dict[str, Any]:
    """Aprova (ou move para faturado/conciliado) um elemento da MESA."""
    await _ensure_obra(session, workspace_id, obra_id)
    el = (
        await session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.id == elemento_id,
                RdoProjetoElemento.obra_id == obra_id,
                RdoProjetoElemento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if el is None:
        raise NotFoundException(message="Elemento não encontrado nesta obra.")

    novo_status = (status_destino or "aprovado").strip().lower()
    if novo_status not in ("conciliado", "aprovado", "faturado"):
        raise AppException(
            message="Status inválido para aprovação. Use: conciliado, aprovado ou faturado.",
            status_code=400,
        )

    cod_key = normalizar_codigo_elemento_mesa_canonico(el.codigo)
    evs_ativas = [
        ev
        for ev in (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
            )
        )
        .scalars()
        .all()
        if normalizar_codigo_elemento_mesa_canonico(
            (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        )
        == cod_key
    ]
    status_atual_banco = (el.status_conferencia or "").strip().lower()

    if not evs_ativas and status_atual_banco != "reprovado":
        raise AppException(
            message="Não é possível aprovar: o elemento está Pendente (sem evidência fotográfica ativa).",
            status_code=400,
        )

    fotos_reativadas = 0
    dias_recalculados: list[str] = []

    if status_atual_banco == "reprovado" and not evs_ativas:
        hist = (
            await session.execute(
                select(RdoProjetoElementoHistorico)
                .where(
                    RdoProjetoElementoHistorico.projeto_elemento_id == el.id,
                    RdoProjetoElementoHistorico.acao == "reprovado",
                )
                .order_by(
                    RdoProjetoElementoHistorico.created_at.desc(),
                    RdoProjetoElementoHistorico.id.desc(),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if hist is not None:
            uuid_ids: list[uuid.UUID] = []
            for raw_fid in _carregar_lista_json_segura(hist.foto_ids_json):
                try:
                    uuid_ids.append(uuid.UUID(str(raw_fid)))
                except ValueError:
                    continue
            if uuid_ids:
                fotos_ant = list(
                    (
                        await session.execute(
                            select(RdoEvidencia).where(
                                RdoEvidencia.id.in_(uuid_ids),
                                RdoEvidencia.obra_id == obra_id,
                                RdoEvidencia.excluida.is_(False),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                datas_r: set[str] = set()
                for f_a in fotos_ant:
                    f_a.incluir_relatorio = True
                    fotos_reativadas += 1
                    dt_s = normalizar_data_iso_curta(f_a.data_msg)
                    if dt_s:
                        datas_r.add(dt_s)
                el.status_conferencia = novo_status
                el.motivo_reprovacao = None
                el.status_atualizado_em = _now_utc_iso()
                await session.flush()
                if datas_r:
                    dias_recalculados = await recalcular_fusoes_dias_do_elemento(
                        session,
                        workspace_id,
                        obra_id,
                        cod_key,
                        datas_extras=datas_r,
                        restaurar_no_rdo=True,
                    )

    el.status_conferencia = novo_status
    el.motivo_reprovacao = None
    el.status_atualizado_em = _now_utc_iso()
    await session.flush()

    return {
        "sucesso": True,
        "id": el.id,
        "obra_id": obra_id,
        "codigo": el.codigo,
        "status": novo_status,
        "motivo_reprovacao": None,
        "status_atualizado_em": el.status_atualizado_em,
        "fotos_reativadas": fotos_reativadas,
        "dias_recalculados": dias_recalculados,
    }


async def reprovar_elemento_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    *,
    motivo: str,
    tipo_pendencia: str = "RECUSADO",
    usuario_nome: str | None = None,
) -> dict[str, Any]:
    """Reprova elemento na MESA (v1.0.59): oculta fotos ativas, remove do RDO/KPI preservando qtd_fusoes e grava histórico."""
    await _ensure_obra(session, workspace_id, obra_id)
    el = (
        await session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.id == elemento_id,
                RdoProjetoElemento.obra_id == obra_id,
                RdoProjetoElemento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if el is None:
        raise NotFoundException(message="Elemento não encontrado nesta obra.")

    motivo_limpo = (motivo or "").strip()
    if not motivo_limpo:
        raise AppException(
            message="Informe obrigatoriamente o motivo da reprovação.",
            status_code=400,
        )

    tipo_pend_norm = normalizar_tipo_pendencia_mesa(tipo_pendencia)
    cod_key = normalizar_codigo_elemento_mesa_canonico(el.codigo)

    evs_ativas = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    foto_ids: list[str] = []
    dias_afetados: set[str] = set()
    for ev in evs_ativas:
        raw_c = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        if raw_c and normalizar_codigo_elemento_mesa_canonico(raw_c) == cod_key:
            ev.incluir_relatorio = False
            foto_ids.append(str(ev.id))
            dt_s = normalizar_data_iso_curta(ev.data_msg)
            if dt_s:
                dias_afetados.add(dt_s)

    tr_rows = (
        await session.execute(
            select(RdoTrecho, RdoDiario.data)
            .join(RdoDiario, RdoDiario.id == RdoTrecho.rdo_diario_id)
            .where(
                RdoDiario.obra_id == obra_id,
                RdoTrecho.secao == "fusao",
            )
        )
    ).all()
    for tr, dt_d in tr_rows:
        if tr.caixa and normalizar_codigo_elemento_mesa_canonico(tr.caixa) == cod_key:
            dt_s = normalizar_data_iso_curta(dt_d)
            if dt_s:
                dias_afetados.add(dt_s)
            await session.delete(tr)

    agora_sql = _now_utc_iso()
    # Preserva el.qtd_fusoes original!
    el.status_conferencia = "reprovado"
    el.motivo_reprovacao = motivo_limpo
    el.status_atualizado_em = agora_sql

    dias_ordenados = sorted(dias_afetados)
    hist = RdoProjetoElementoHistorico(
        workspace_id=workspace_id,
        obra_id=obra_id,
        projeto_elemento_id=el.id,
        codigo=el.codigo,
        acao="reprovado",
        tipo_pendencia=tipo_pend_norm,
        motivo=motivo_limpo,
        dias_afetados_json=json.dumps(dias_ordenados, ensure_ascii=False),
        foto_ids_json=json.dumps(foto_ids),
        qtd_fotos_afetadas=len(foto_ids),
        usuario_nome=usuario_nome,
    )
    session.add(hist)
    await session.flush()

    dias_recalculados = await recalcular_fusoes_dias_do_elemento(
        session,
        workspace_id,
        obra_id,
        cod_key,
        datas_extras=dias_ordenados,
        remover_do_rdo=True,
    )

    qtd_recusas = int(
        (
            await session.execute(
                select(func.count(RdoProjetoElementoHistorico.id)).where(
                    RdoProjetoElementoHistorico.projeto_elemento_id == el.id,
                    RdoProjetoElementoHistorico.acao == "reprovado",
                )
            )
        ).scalar_one()
        or 0
    )
    data_corte = await obter_data_corte_reprovacao_elemento(session, el)

    return {
        "sucesso": True,
        "id": el.id,
        "obra_id": obra_id,
        "codigo": el.codigo,
        "status": "reprovado",
        "motivo_reprovacao": motivo_limpo,
        "tipo_pendencia": tipo_pend_norm,
        "tipo_pendencia_label": LABELS_TIPO_PENDENCIA_MESA.get(tipo_pend_norm, tipo_pend_norm),
        "status_atualizado_em": agora_sql,
        "data_corte_reprovacao": data_corte,
        "qtd_fusoes": el.qtd_fusoes,
        "fotos_ocultadas": len(foto_ids),
        "dias_recalculados": dias_recalculados,
        "qtd_recusas": qtd_recusas,
    }


async def exportar_elementos_pendentes_txt(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    tipo: str | None = None,
    pop: str | None = None,
    area: str | None = None,
    porta: str | None = None,
    prestador_id: str | None = None,
) -> tuple[bytes, str]:
    """Gera relatório TXT de elementos pendentes (sem foto) e reprovados na conferência."""
    dados = await listar_elementos_mesa(
        session,
        workspace_id,
        obra_id,
        tipo=tipo,
        pop=pop,
        area=area,
        porta=porta,
        prestador_id=prestador_id,
    )
    obra_nome = str(dados["resumo"]["obra_nome"])
    itens = dados["itens"]

    pendentes_por_tipo: dict[str, list[str]] = defaultdict(list)
    reprovados_por_tipo: dict[str, list[tuple[str, str]]] = defaultdict(list)
    total_pendentes = 0
    total_reprovados = 0

    for it in itens:
        st = it["status"]
        if st == "reprovado":
            motivo_txt = (it.get("motivo_reprovacao") or "").strip() or "Sem motivo informado"
            reprovados_por_tipo[str(it["tipo"])].append((str(it["codigo"]), motivo_txt))
            total_reprovados += 1
        elif st == "pendente":
            pendentes_por_tipo[str(it["tipo"])].append(str(it["codigo"]))
            total_pendentes += 1

    linhas = [
        "=" * 65,
        "  RELATÓRIO DE COBRANÇA EM CAMPO — ELEMENTOS PENDENTES / REPROVADOS",
        "=" * 65,
        f"Obra:             {obra_nome}",
        f"Data de Geração:  {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        f"Total Pendentes:  {total_pendentes} elemento(s) sem foto",
        f"Total Reprovados: {total_reprovados} elemento(s) reprovado(s)",
        "-" * 65,
        "",
    ]

    if total_pendentes == 0 and total_reprovados == 0:
        linhas.append("PARABÉNS! Não há nenhum elemento pendente ou reprovado em campo.")
    else:
        if total_pendentes > 0:
            linhas.append("=== ELEMENTOS PENDENTES DE EVIDÊNCIA (SEM FOTO) ===")
            for t_nome, codigos in sorted(pendentes_por_tipo.items()):
                linhas.append(f"[{t_nome}] - {len(codigos)} pendente(s):")
                for c in codigos:
                    linhas.append(f"  • {c}")
                linhas.append("")

        if total_reprovados > 0:
            linhas.append("=== ELEMENTOS REPROVADOS NA CONFERÊNCIA (CORRIGIR EM CAMPO) ===")
            for t_nome, itens_rep in sorted(reprovados_por_tipo.items()):
                linhas.append(f"[{t_nome}] - {len(itens_rep)} reprovado(s):")
                for c, motivo_c in itens_rep:
                    linhas.append(f"  • {c} — Motivo: {motivo_c}")
                linhas.append("")

    norm_nome = unicodedata.normalize("NFKD", obra_nome).encode("ASCII", "ignore").decode("ASCII")
    slug_obra = re.sub(r"[^a-zA-Z0-9_\-]", "_", norm_nome).strip("_").lower() or "obra"
    filename = f"pendencias_{slug_obra}_{datetime.datetime.now().strftime('%Y%m%d')}.txt"
    return ("\n".join(linhas).encode("utf-8"), filename)


# =============================================================================
# MESA PENDÊNCIAS
# =============================================================================


def mapear_caixas_com_dois_prestadores(
    evidencias: Iterable[Any],
    reprovados_cods: set[str],
) -> dict[str, dict[str, dict[uuid.UUID, int]]]:
    """Caixas com fotos ativas de mais de um prestador: `{codigo: {dia: {prestador: fotos}}}`."""
    caixas: dict[str, dict[str, dict[uuid.UUID, int]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(int))
    )
    for ev in evidencias:
        dia = normalizar_data_iso_curta(ev.data_msg)
        if ev.prestador_profile_id is None or not dia:
            continue
        if classificar_area_evidencia(ev.secao, ev.elemento, ev.nome_elemento) not in (
            "CTO",
            "CEO",
        ):
            continue
        bruto = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        cod = normalizar_codigo_elemento_mesa_canonico(bruto) if bruto else ""
        if cod and cod not in reprovados_cods:
            caixas[cod][dia][ev.prestador_profile_id] += 1
    return {
        cod: {dia: dict(fotos) for dia, fotos in dias.items()}
        for cod, dias in caixas.items()
        if len({pid for fotos in dias.values() for pid in fotos}) > 1
    }


async def _pendencias_dois_prestadores(
    session: AsyncSession,
    obra_id: uuid.UUID,
    pessoas_map: dict[uuid.UUID, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Monta as pendências abertas das caixas com mais de um prestador."""
    elementos: dict[str, tuple[uuid.UUID, str, str, str]] = {}
    for el_id, codigo, tipo, status in (
        await session.execute(
            select(
                RdoProjetoElemento.id,
                RdoProjetoElemento.codigo,
                RdoProjetoElemento.tipo,
                RdoProjetoElemento.status_conferencia,
            ).where(RdoProjetoElemento.obra_id == obra_id)
        )
    ).all():
        cod = normalizar_codigo_elemento_mesa_canonico(codigo)
        if cod:
            elementos[cod] = (el_id, codigo, tipo, (status or "").strip().lower())

    evidencias = (
        await session.execute(
            select(
                RdoEvidencia.data_msg,
                RdoEvidencia.secao,
                RdoEvidencia.elemento,
                RdoEvidencia.nome_elemento,
                RdoEvidencia.lote,
                RdoEvidencia.prestador_profile_id,
            ).where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
                RdoEvidencia.incluir_relatorio.is_(True),
            )
        )
    ).all()
    caixas = mapear_caixas_com_dois_prestadores(
        evidencias, {cod for cod, el in elementos.items() if el[3] == "reprovado"}
    )

    def nome(pid: uuid.UUID) -> str:
        return str(pessoas_map.get(pid, {}).get("nome", f"Prestador {str(pid)[:8]}"))

    itens: list[dict[str, Any]] = []
    for cod, dias in caixas.items():
        cadastro = elementos.get(cod)
        detalhe = "; ".join(
            f"{formatar_data_iso_para_br(dia)}: "
            + ", ".join(
                f"{nome(pid)} ({qtd} {'foto' if qtd == 1 else 'fotos'})"
                for pid, qtd in sorted(fotos.items(), key=lambda x: nome(x[0]))
            )
            for dia, fotos in sorted(dias.items())
        )
        mesmo_dia = any(len(fotos) > 1 for fotos in dias.values())
        motivo = (
            "Dois prestadores no mesmo dia. A produção fica em Sem Prestador até corrigir as fotos."
            if mesmo_dia
            else "Prestadores diferentes em dias diferentes. Confira de quem é a caixa."
        )
        pids = {pid for fotos in dias.values() for pid in fotos}
        ultimo_dia = max(dias)
        itens.append(
            {
                "id": uuid.uuid5(obra_id, f"{PENDENCIA_DOIS_PRESTADORES}:{cod}"),
                "obra_id": obra_id,
                "projeto_elemento_id": cadastro[0] if cadastro else None,
                "codigo": cadastro[1] if cadastro else cod,
                "elemento_tipo": cadastro[2] if cadastro else inferir_tipo_elemento_mesa(cod),
                "status_atual_elemento": (cadastro[3] if cadastro else "") or "pendente",
                "status_pendencia": "aberta",
                "tipo_pendencia": PENDENCIA_DOIS_PRESTADORES,
                "tipo_pendencia_label": LABELS_TIPO_PENDENCIA_MESA[PENDENCIA_DOIS_PRESTADORES],
                "motivo": f"{motivo} {detalhe}",
                "dias_afetados": sorted(dias),
                "qtd_fotos_afetadas": sum(q for fotos in dias.values() for q in fotos.values()),
                "usuario_nome": None,
                "data_hora": formatar_data_iso_para_br(ultimo_dia),
                "data_iso": ultimo_dia,
                "prestador_ids": sorted(pids, key=str),
                "prestador_nome": ", ".join(sorted(nome(pid) for pid in pids)),
                "_mesmo_dia": mesmo_dia,
            }
        )
    # Primeiro as que tiram produção do prestador; depois, as mais recentes.
    itens.sort(key=lambda it: str(it["codigo"]))
    itens.sort(key=lambda it: (it["_mesmo_dia"], it["data_iso"]), reverse=True)
    for it in itens:
        del it["_mesmo_dia"]
    return itens


async def listar_pendencias_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    prestador_id: str | None = None,
    tipo_pendencia: str | None = None,
    status: str | None = "TODAS",
    busca: str | None = None,
) -> dict[str, Any]:
    """Lista histórico de pendências da MESA (`TODAS` | `ABERTAS` | `RESOLVIDAS`)."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)

    st_raw = (status or "TODAS").strip().upper()
    if st_raw in ("ABERTA", "ABERTAS"):
        st_norm = "ABERTAS"
    elif st_raw in ("RESOLVIDA", "RESOLVIDAS"):
        st_norm = "RESOLVIDAS"
    else:
        st_norm = "TODAS"

    tipo_filtro: str | None = None
    if tipo_pendencia and tipo_pendencia.strip().lower() not in ("todos", "todas"):
        tipo_filtro = (
            PENDENCIA_DOIS_PRESTADORES
            if tipo_pendencia.strip().upper() == PENDENCIA_DOIS_PRESTADORES
            else normalizar_tipo_pendencia_mesa(tipo_pendencia)
        )

    busca_low = (busca or "").strip().lower()

    ev_prest_por_foto_id: dict[str, uuid.UUID] = {}
    ev_prest_por_cod: dict[str, set[uuid.UUID]] = defaultdict(set)
    ev_rows = (
        await session.execute(
            select(
                RdoEvidencia.id,
                RdoEvidencia.prestador_profile_id,
                RdoEvidencia.nome_elemento,
                RdoEvidencia.lote,
            ).where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
                RdoEvidencia.prestador_profile_id.is_not(None),
            )
        )
    ).all()
    for ev_id, pid, nome_el, lote_el in ev_rows:
        if pid is None:
            continue
        ev_prest_por_foto_id[str(ev_id)] = pid
        raw_c = (nome_el or "").strip() or (lote_el or "").strip()
        ck = normalizar_codigo_elemento_mesa_canonico(raw_c)
        if ck:
            ev_prest_por_cod[ck].add(pid)

    hist_rows = (
        await session.execute(
            select(RdoProjetoElementoHistorico, RdoProjetoElemento)
            .outerjoin(
                RdoProjetoElemento,
                RdoProjetoElemento.id == RdoProjetoElementoHistorico.projeto_elemento_id,
            )
            .where(
                RdoProjetoElementoHistorico.obra_id == obra_id,
                RdoProjetoElementoHistorico.acao == "reprovado",
            )
            .order_by(
                RdoProjetoElementoHistorico.created_at.desc(),
                RdoProjetoElementoHistorico.id.desc(),
            )
        )
    ).all()

    ultimo_hist_por_elem: dict[uuid.UUID, uuid.UUID] = {}
    for h, _ in hist_rows:
        if h.projeto_elemento_id not in ultimo_hist_por_elem:
            ultimo_hist_por_elem[h.projeto_elemento_id] = h.id

    itens_base: list[dict[str, Any]] = [
        it
        for it in await _pendencias_dois_prestadores(session, obra_id, pessoas_map)
        if modo_prest != "sem_prestador"
        and (modo_prest != "id" or pid_sel is None or pid_sel in it["prestador_ids"])
    ]
    for h, pe in hist_rows:
        cod_exibido = ((pe.codigo if pe else None) or h.codigo or "").strip()
        cod_canon = normalizar_codigo_elemento_mesa_canonico(cod_exibido)
        st_el = ((pe.status_conferencia if pe else None) or "").strip().lower()
        eh_aberta = (
            h.id == ultimo_hist_por_elem.get(h.projeto_elemento_id) and st_el == "reprovado"
        )
        status_pend = "aberta" if eh_aberta else "resolvida"

        pids_item: set[uuid.UUID] = set()
        for fid in _carregar_lista_json_segura(h.foto_ids_json):
            pid_f = ev_prest_por_foto_id.get(str(fid))
            if pid_f is not None:
                pids_item.add(pid_f)
        if not pids_item and cod_canon:
            pids_item.update(ev_prest_por_cod.get(cod_canon, set()))

        if modo_prest == "sem_prestador" and pids_item:
            continue
        if modo_prest == "id" and pid_sel is not None and pid_sel not in pids_item:
            continue

        tp_cod = (
            h.tipo_pendencia
            if h.tipo_pendencia in TIPOS_PENDENCIA_MESA_VALIDOS
            else "RECUSADO"
        )
        dt_fmt, dt_iso = formatar_data_hora_br(h.created_at)
        prest_nomes = sorted(
            pessoas_map.get(p, {}).get("nome", f"Prestador {str(p)[:8]}") for p in pids_item
        )

        itens_base.append(
            {
                "id": h.id,
                "obra_id": obra_id,
                "projeto_elemento_id": h.projeto_elemento_id,
                "codigo": cod_exibido,
                "elemento_tipo": pe.tipo if pe else "CTO",
                "status_atual_elemento": st_el or "pendente",
                "status_pendencia": status_pend,
                "tipo_pendencia": tp_cod,
                "tipo_pendencia_label": LABELS_TIPO_PENDENCIA_MESA.get(tp_cod, tp_cod),
                "motivo": (h.motivo or "").strip(),
                "dias_afetados": _carregar_lista_json_segura(h.dias_afetados_json),
                "qtd_fotos_afetadas": int(h.qtd_fotos_afetadas or 0),
                "usuario_nome": h.usuario_nome,
                "data_hora": dt_fmt,
                "data_iso": dt_iso,
                "prestador_ids": sorted(pids_item, key=str),
                "prestador_nome": ", ".join(prest_nomes) if prest_nomes else "Sem Prestador",
            }
        )

    total_abertas = sum(1 for it in itens_base if it["status_pendencia"] == "aberta")
    total_resolvidas = sum(1 for it in itens_base if it["status_pendencia"] == "resolvida")
    por_tipo: dict[str, int] = dict.fromkeys(
        (*TIPOS_PENDENCIA_MESA_VALIDOS, PENDENCIA_DOIS_PRESTADORES), 0
    )
    for it in itens_base:
        por_tipo[it["tipo_pendencia"]] = por_tipo.get(it["tipo_pendencia"], 0) + 1

    itens_filtrados = list(itens_base)
    if st_norm == "ABERTAS":
        itens_filtrados = [it for it in itens_filtrados if it["status_pendencia"] == "aberta"]
    elif st_norm == "RESOLVIDAS":
        itens_filtrados = [it for it in itens_filtrados if it["status_pendencia"] == "resolvida"]
    if tipo_filtro:
        itens_filtrados = [it for it in itens_filtrados if it["tipo_pendencia"] == tipo_filtro]
    if busca_low:
        itens_filtrados = [
            it
            for it in itens_filtrados
            if busca_low in str(it["codigo"]).lower()
            or busca_low in str(it["motivo"]).lower()
            or busca_low in str(it["prestador_nome"]).lower()
        ]

    return {
        "resumo": {
            "obra_id": obra.id,
            "obra_nome": obra.nome,
            "total": len(itens_base),
            "total_abertas": total_abertas,
            "total_resolvidas": total_resolvidas,
            "total_filtrado": len(itens_filtrados),
            "por_tipo": por_tipo,
        },
        "itens": itens_filtrados,
    }


# =============================================================================
# MESA SERVIÇOS EXECUTADOS & RELATÓRIO FINANCEIRO (LPU 1.1, 1.2 SP/LR, 1.4, 3.1)
# =============================================================================


def _desdobrar_ceo_1_2(
    qtd_fatia: float,
    ev_sp: float,
    ev_lr: float,
) -> list[tuple[str, str | None, float, str]]:
    """Desdobra quantidade de LPU 1.2 entre CEOSP, CEOLR e residual sem classificação."""
    ev_tot = float(ev_sp) + float(ev_lr)
    if ev_tot <= 0:
        return [("CEO (s/ classificação)", None, round(qtd_fatia, 2), "sem_classificacao")]

    if ev_tot <= qtd_fatia + 0.001:
        sub_itens: list[tuple[str, str | None, float, str]] = []
        if ev_sp > 0:
            sub_itens.append(("CEOSP", "preco_sp", round(ev_sp, 2), "ok"))
        if ev_lr > 0:
            sub_itens.append(("CEOLR", "preco_lr", round(ev_lr, 2), "ok"))
        restante = round(qtd_fatia - ev_tot, 2)
        if restante > 0.01:
            sub_itens.append(("CEO (s/ classificação)", None, restante, "sem_classificacao"))
        return sub_itens

    if ev_lr <= 0:
        return [("CEOSP", "preco_sp", round(qtd_fatia, 2), "ok")]
    if ev_sp <= 0:
        return [("CEOLR", "preco_lr", round(qtd_fatia, 2), "ok")]

    sp_aloc = round(qtd_fatia * ev_sp / ev_tot, 2)
    lr_aloc = round(qtd_fatia - sp_aloc, 2)
    sub_itens = []
    if sp_aloc > 0:
        sub_itens.append(("CEOSP", "preco_sp", sp_aloc, "ok"))
    if lr_aloc > 0:
        sub_itens.append(("CEOLR", "preco_lr", lr_aloc, "ok"))
    return sub_itens or [("CEO (s/ classificação)", None, round(qtd_fatia, 2), "sem_classificacao")]


async def _coletar_contexto_distribuicao_servicos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra: RdoObra,
    *,
    prefixo_mes: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> dict[str, Any]:
    """Coleta trechos, evidências não-reprovadas e mapeamento de prestadores por dia/serviço."""
    reprovados_rows = (
        await session.execute(
            select(RdoProjetoElemento.codigo).where(
                RdoProjetoElemento.obra_id == obra.id,
                func.lower(func.trim(RdoProjetoElemento.status_conferencia)) == "reprovado",
            )
        )
    ).all()
    reprovados_cods: set[str] = {
        normalizar_codigo_elemento_mesa_canonico(c) for (c,) in reprovados_rows if c
    }

    # Mesma contagem do total do dia: as fusões pertencem ao elemento e valem uma única vez,
    # no primeiro dia com foto aceita (elemento recusado que volta conta no dia das fotos novas).
    fusoes_por_elemento: dict[str, dict[str, Any]] = (
        await obter_mapa_fusoes_unicas_obra(session, obra.id)
    )["por_elemento"]

    # Evidências ativas (ignorando reprovados)
    evs = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.obra_id == obra.id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )

    # Caixa com dois prestadores no mesmo dia fica sem dono até alguém corrigir as fotos.
    indefinidas_por_dia: dict[str, dict[str, set[uuid.UUID]]] = defaultdict(dict)
    for cod_i, dias_i in mapear_caixas_com_dois_prestadores(evs, reprovados_cods).items():
        for dia_i, fotos_i in dias_i.items():
            if len(fotos_i) > 1:
                indefinidas_por_dia[dia_i][cod_i] = set(fotos_i)
    elementos_indefinidos: dict[tuple[str, str], set[str]] = defaultdict(set)

    trechos_rows = (
        await session.execute(
            select(
                RdoTrecho.rdo_diario_id,
                RdoDiario.data,
                RdoTrecho.secao,
                RdoTrecho.lote,
                RdoTrecho.bobina,
                RdoTrecho.caixa,
                RdoTrecho.quantidade,
                RdoTrecho.prestador_profile_id,
            )
            .join(RdoDiario, RdoDiario.id == RdoTrecho.rdo_diario_id)
            .where(RdoDiario.obra_id == obra.id)
        )
    ).all()

    lote_p_sets: dict[str, set[uuid.UUID]] = defaultdict(set)
    for _, _, sec, lote, _, _, qtd, pid in trechos_rows:
        if (sec or "").strip().lower() == "lancamento" and float(qtd or 0) > 0 and lote and pid:
            lote_p_sets[lote.strip().upper()].add(pid)
    lote_prest_unico = {k: next(iter(v)) for k, v in lote_p_sets.items() if len(v) == 1}

    trechos_lanc_por_dia_lpu_prest: dict[tuple[uuid.UUID, str], dict[uuid.UUID, float]] = (
        defaultdict(lambda: defaultdict(float))
    )
    prestadores_lanc_por_dia: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    prestadores_fusao_por_dia: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    trechos_fusao_qtd_por_dia_prest: dict[tuple[uuid.UUID, str], dict[uuid.UUID, float]] = (
        defaultdict(lambda: defaultdict(float))
    )
    trechos_ceo_keys_por_dia_prest: dict[tuple[uuid.UUID, uuid.UUID | None], dict[str, set[str]]] = (
        defaultdict(lambda: {"CEOSP": set(), "CEOLR": set()})
    )
    trechos_ceo_keys_por_dia: dict[uuid.UUID, dict[str, set[str]]] = defaultdict(
        lambda: {"CEOSP": set(), "CEOLR": set()}
    )
    prestadores_obra_ids: set[uuid.UUID] = set()

    for rd_id, dt_rd, sec_raw, lote_raw, bob_raw, caixa_raw, qtd_raw, pid in trechos_rows:
        sec = (sec_raw or "lancamento").strip().lower()
        if sec == "lancamento":
            qtd_f = float(qtd_raw or 0.0)
            if qtd_f <= 0:
                continue
            pid_eff = pid
            if pid_eff is None and lote_raw and lote_raw.strip().upper() in lote_prest_unico:
                pid_eff = lote_prest_unico[lote_raw.strip().upper()]
            if pid_eff is not None:
                lpu_t = "3.4" if "cordoalha" in (bob_raw or "").lower() else "3.1"
                trechos_lanc_por_dia_lpu_prest[(rd_id, lpu_t)][pid_eff] += qtd_f
                prestadores_lanc_por_dia[rd_id].add(pid_eff)
                prestadores_obra_ids.add(pid_eff)
        elif sec == "fusao" and caixa_raw:
            cx_norm = normalizar_codigo_elemento_mesa_canonico(caixa_raw)
            if not cx_norm or cx_norm in reprovados_cods:
                continue
            if cx_norm in indefinidas_por_dia.get(normalizar_data_iso_curta(dt_rd), {}):
                continue
            if pid is not None:
                prestadores_fusao_por_dia[rd_id].add(pid)
                prestadores_obra_ids.add(pid)
                if float(qtd_raw or 0.0) > 0:
                    dia_cx = (fusoes_por_elemento.get(cx_norm) or {}).get("primeiro_dia")
                    conta = not dia_cx or dia_cx == normalizar_data_iso_curta(dt_rd)
                    trechos_fusao_qtd_por_dia_prest[(rd_id, "1.1")][pid] += (
                        float(qtd_raw or 0.0) if conta else 0.0
                    )
            sub_t = classificar_subtipo_ceo(cx_norm)
            if sub_t in ("CEOSP", "CEOLR"):
                trechos_ceo_keys_por_dia[rd_id][sub_t].add(cx_norm)
                if pid is not None:
                    trechos_ceo_keys_por_dia_prest[(rd_id, pid)][sub_t].add(cx_norm)
                    trechos_fusao_qtd_por_dia_prest[(rd_id, "1.2")][pid] += 1.0
            elif "CTO" in cx_norm or re.search(r"-C\d+", cx_norm):
                if pid is not None:
                    trechos_fusao_qtd_por_dia_prest[(rd_id, "1.4")][pid] += 1.0

    prestadores_ev_lanc_por_data: dict[str, set[uuid.UUID]] = defaultdict(set)
    prestadores_ev_fusao_por_data: dict[str, set[uuid.UUID]] = defaultdict(set)
    ceo_split_ev_por_data_prest: dict[tuple[str, uuid.UUID], dict[str, set[str]]] = defaultdict(
        lambda: {"CEOSP": set(), "CEOLR": set()}
    )
    ceo_split_ev_por_data: dict[str, dict[str, set[str]]] = defaultdict(
        lambda: {"CEOSP": set(), "CEOLR": set()}
    )
    ev_servicos_por_data_prest: dict[tuple[str, uuid.UUID], dict[tuple[str, str], float]] = (
        defaultdict(lambda: defaultdict(float))
    )
    ev_elementos_por_data_prest: dict[tuple[str, uuid.UUID], dict[tuple[str, str], set[str]]] = (
        defaultdict(lambda: defaultdict(set))
    )

    for ev in evs:
        dt_m = normalizar_data_iso_curta(ev.data_msg)
        if prefixo_mes and dt_m and not dt_m.startswith(prefixo_mes):
            continue
        if (data_inicio or data_fim) and not dt_m:
            continue
        if data_inicio and dt_m < data_inicio:
            continue
        if data_fim and dt_m > data_fim:
            continue

        area = classificar_area_evidencia(ev.secao, ev.elemento, ev.nome_elemento)
        if area == "OUTROS":
            continue

        bruto_c = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        cod_c = normalizar_codigo_elemento_mesa_canonico(bruto_c) if bruto_c else ""
        if area in ("CTO", "CEO") and cod_c and cod_c in reprovados_cods:
            continue

        pid = ev.prestador_profile_id
        indefinida = area in ("CTO", "CEO") and cod_c in indefinidas_por_dia.get(dt_m, {})
        if area == "CEO":
            sub_c = classificar_subtipo_ceo(cod_c, ev.elemento or "")
            if sub_c in ("CEOSP", "CEOLR"):
                chave_un = cod_c or f"ID_{ev.id}"
                ceo_split_ev_por_data[dt_m][sub_c].add(
                    f"{pid}::{chave_un}" if pid else chave_un
                )
                if pid is not None and not indefinida:
                    ceo_split_ev_por_data_prest[(dt_m, pid)][sub_c].add(chave_un)

        if pid is None:
            continue

        prestadores_obra_ids.add(pid)
        if area == "LANCAMENTO":
            prestadores_ev_lanc_por_data[dt_m].add(pid)
            if ev.metro is not None and float(ev.metro) > 0:
                lpu_l = "3.4" if "cordoalha" in (ev.elemento or "").lower() else "3.1"
                ev_servicos_por_data_prest[(dt_m, pid)][("lancamento", lpu_l)] += abs(
                    float(ev.metro)
                )
        else:
            prestadores_ev_fusao_por_data[dt_m].add(pid)
            # Só caixa identificada conta como produção. Foto sem código entra com zero:
            # não soma caixa nem fusões, mas avisa que há produção a identificar no dia.
            produzido = []
            if area in ("CTO", "CEO"):
                produzido.append(("1.4" if area == "CTO" else "1.2", 1.0))
            fusoes = float(ev.qtd_fusoes or 0)
            info_el = fusoes_por_elemento.get(cod_c) if cod_c else None
            if info_el:
                fusoes = float(info_el["qtd_fusoes"] or 0)
            if fusoes > 0:
                if info_el and info_el["primeiro_dia"] != dt_m:
                    fusoes = 0.0  # já contada no dia em que a caixa entrou
                produzido.append(("1.1", fusoes))
            for lpu_f, qtd_f in produzido:
                if indefinida:
                    elementos_indefinidos[(dt_m, lpu_f)].add(cod_c)
                    ev_servicos_por_data_prest[(dt_m, pid)][("fusao", lpu_f)] += 0.0
                    continue
                elementos = ev_elementos_por_data_prest[(dt_m, pid)][("fusao", lpu_f)]
                novo = bool(cod_c) and cod_c not in elementos
                if novo:
                    elementos.add(cod_c)
                ev_servicos_por_data_prest[(dt_m, pid)][("fusao", lpu_f)] += qtd_f if novo else 0.0

    return {
        "reprovados_cods": reprovados_cods,
        "trechos_lanc_por_dia_lpu_prest": trechos_lanc_por_dia_lpu_prest,
        "prestadores_lanc_por_dia": prestadores_lanc_por_dia,
        "prestadores_fusao_por_dia": prestadores_fusao_por_dia,
        "trechos_fusao_qtd_por_dia_prest": trechos_fusao_qtd_por_dia_prest,
        "trechos_ceo_keys_por_dia_prest": trechos_ceo_keys_por_dia_prest,
        "trechos_ceo_keys_por_dia": trechos_ceo_keys_por_dia,
        "prestadores_ev_lanc_por_data": prestadores_ev_lanc_por_data,
        "prestadores_ev_fusao_por_data": prestadores_ev_fusao_por_data,
        "ceo_split_ev_por_data_prest": {
            k: {"CEOSP": float(len(v["CEOSP"])), "CEOLR": float(len(v["CEOLR"]))}
            for k, v in ceo_split_ev_por_data_prest.items()
        },
        "ceo_split_ev_por_data": ceo_split_ev_por_data,
        "ev_servicos_por_data_prest": ev_servicos_por_data_prest,
        "ev_elementos_por_data_prest": ev_elementos_por_data_prest,
        "prestadores_obra_ids": prestadores_obra_ids,
        "dias_com_indefinidas": {dia for dia, cods in indefinidas_por_dia.items() if cods},
        "elementos_indefinidos": elementos_indefinidos,
    }


def _resolver_distribuicao_prestadores_dia(
    ctx_dist: dict[str, Any],
    tipo: str,
    lpu_k: str,
    rd_id: uuid.UUID,
    data_iso: str,
    qtd_rdo: float,
) -> dict[uuid.UUID, float]:
    dist: dict[uuid.UUID, float] = {}
    if tipo == "lancamento":
        mapa_tr = ctx_dist["trechos_lanc_por_dia_lpu_prest"].get((rd_id, lpu_k), {})
        if mapa_tr:
            if len(mapa_tr) == 1:
                unico_pid = next(iter(mapa_tr.keys()))
                return {unico_pid: qtd_rdo}
            return dict(mapa_tr)
        p_set = ctx_dist["prestadores_lanc_por_dia"].get(rd_id) or ctx_dist[
            "prestadores_ev_lanc_por_data"
        ].get(data_iso, set())
        if len(p_set) == 1:
            return {next(iter(p_set)): qtd_rdo}
        if len(p_set) > 1:
            for pid_c in p_set:
                q_c = float(
                    ctx_dist["ev_servicos_por_data_prest"]
                    .get((data_iso, pid_c), {})
                    .get(("lancamento", lpu_k), 0.0)
                )
                if q_c > 0:
                    dist[pid_c] = q_c
            if len(dist) == 1:
                return {next(iter(dist.keys())): qtd_rdo}
        return dist

    # Fusão
    mapa_tr_f = ctx_dist["trechos_fusao_qtd_por_dia_prest"].get((rd_id, lpu_k), {})
    p_set_f = (
        ctx_dist["prestadores_ev_fusao_por_data"].get(data_iso, set())
        | ctx_dist["prestadores_fusao_por_dia"].get(rd_id, set())
    )
    if len(p_set_f) == 1:
        return {next(iter(p_set_f)): qtd_rdo}
    if mapa_tr_f:
        if data_iso in ctx_dist["dias_com_indefinidas"]:
            # A parte sem dono não pode ir para quem sobrou: zero avisa que falta alguém.
            return {**dict.fromkeys(p_set_f, 0.0), **mapa_tr_f}
        if len(mapa_tr_f) == 1:
            return {next(iter(mapa_tr_f.keys())): qtd_rdo}
        return dict(mapa_tr_f)
    if len(p_set_f) > 1:
        for pid_c in p_set_f:
            q_f = (
                ctx_dist["ev_servicos_por_data_prest"]
                .get((data_iso, pid_c), {})
                .get(("fusao", lpu_k))
            )
            if q_f is not None:
                dist[pid_c] = float(q_f)
        if len(dist) == 1:
            return {next(iter(dist.keys())): qtd_rdo}
    return dist


async def listar_servicos_executados_mesa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    rdo_mensal_id: uuid.UUID | None = None,
    prestador_id: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> dict[str, Any]:
    """Consolida serviços executados nos RDOs da obra (Lançamento e Fusão) com filtros."""
    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)
    if d_ini and d_fim and d_ini > d_fim:
        raise AppException(
            message="A data final não pode ser anterior à data inicial.",
            status_code=400,
        )

    obra = await _ensure_obra(session, workspace_id, obra_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)

    mes_label_flt: str | None = None
    prefixo_mes: str | None = None
    if rdo_mensal_id is not None:
        rm_flt = (
            await session.execute(
                select(RdoMensal).where(
                    RdoMensal.id == rdo_mensal_id,
                    RdoMensal.obra_id == obra_id,
                )
            )
        ).scalar_one_or_none()
        if rm_flt is not None:
            m_nome = MESES_ABREV.get(int(rm_flt.mes), str(rm_flt.mes))
            mes_label_flt = f"{m_nome}/{int(rm_flt.ano)}"
            prefixo_mes = f"{int(rm_flt.ano):04d}-{int(rm_flt.mes):02d}-"
    periodo_label = montar_periodo_label(d_ini, d_fim, mes_label_flt)

    ctx_dist = await _coletar_contexto_distribuicao_servicos(
        session,
        workspace_id,
        obra,
        prefixo_mes=prefixo_mes,
        data_inicio=d_ini,
        data_fim=d_fim,
    )

    prestadores_obra = sorted(
        [
            {"id": pid, "nome": pessoas_map[pid]["nome"]}
            for pid in ctx_dist["prestadores_obra_ids"]
            if pid in pessoas_map
        ],
        key=lambda x: str(x["nome"]).upper(),
    )
    prestador_selecionado: dict[str, Any] | None = None
    if modo_prest == "id" and pid_sel is not None:
        prestador_selecionado = {
            "id": str(pid_sel),
            "nome": pessoas_map.get(pid_sel, {}).get("nome", f"Prestador {str(pid_sel)[:8]}"),
        }
    elif modo_prest == "sem_prestador":
        prestador_selecionado = {"id": "__sem_prestador__", "nome": "Sem Prestador"}

    catalogo_rows = list(
        (
            await session.execute(
                select(RdoServicoGrade)
                .where(
                    RdoServicoGrade.workspace_id == workspace_id,
                    RdoServicoGrade.ativo.is_(True),
                )
                .order_by(
                    RdoServicoGrade.tipo.asc(),
                    RdoServicoGrade.ordem.asc(),
                    RdoServicoGrade.id.asc(),
                )
            )
        )
        .scalars()
        .all()
    )

    servicos_map: dict[str, dict[str, dict[str, Any]]] = {"lancamento": {}, "fusao": {}}
    ordem_keys: dict[str, list[str]] = {"lancamento": [], "fusao": []}
    for sc in catalogo_rows:
        t = sc.tipo if sc.tipo in ("lancamento", "fusao") else "lancamento"
        lpu_k = (sc.lpu or "").strip()
        if not lpu_k or lpu_k in servicos_map[t]:
            continue
        servicos_map[t][lpu_k] = {
            "id": str(sc.id),
            "tipo": t,
            "secao": "lancamento_servico" if t == "lancamento" else "fusao_servico",
            "secao_nome": "Lançamento" if t == "lancamento" else "Fusão",
            "ordem": sc.ordem or 999,
            "lpu": lpu_k,
            "descricao": sc.descricao or "",
            "unidade": sc.unidade or "UND",
            "dias_executados": 0,
            "total_executado": 0.0,
            "apontamentos": [],
            "_dias_set": set(),
        }
        ordem_keys[t].append(lpu_k)

    ap_rows = (
        await session.execute(
            select(RdoValor, RdoDiario, RdoMensal)
            .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
            .outerjoin(RdoMensal, RdoMensal.id == RdoDiario.rdo_mensal_id)
            .where(
                RdoDiario.obra_id == obra_id,
                RdoValor.secao.in_(("lancamento_servico", "fusao_servico")),
                RdoValor.quantidade > 0,
            )
            .order_by(RdoDiario.data.asc(), RdoDiario.dia.asc(), RdoValor.id.asc())
        )
    ).all()

    dias_gerais_set: set[str] = set()
    total_apontamentos = 0

    for rv, rd, rm in ap_rows:
        qtd_rdo = float(rv.quantidade or 0.0)
        if qtd_rdo <= 0:
            continue
        t = "lancamento" if rv.secao == "lancamento_servico" else "fusao"
        lpu_k = (rv.codigo or "").strip()
        if not lpu_k:
            continue

        data_iso = normalizar_data_iso_curta(rd.data)
        ano_val = rm.ano if rm else (int(data_iso[:4]) if len(data_iso) >= 10 else None)
        mes_val = rm.mes if rm else (int(data_iso[5:7]) if len(data_iso) >= 10 else None)
        dia_val = rd.dia if rd.dia else (int(data_iso[8:10]) if len(data_iso) >= 10 else 1)
        if not data_iso and ano_val and mes_val and dia_val:
            data_iso = f"{ano_val:04d}-{mes_val:02d}-{dia_val:02d}"

        if rdo_mensal_id is not None:
            if rd.rdo_mensal_id != rdo_mensal_id and (
                not prefixo_mes or not data_iso.startswith(prefixo_mes)
            ):
                continue
        if d_ini and (not data_iso or data_iso < d_ini):
            continue
        if d_fim and (not data_iso or data_iso > d_fim):
            continue

        dist = _resolver_distribuicao_prestadores_dia(
            ctx_dist, t, lpu_k, rd.id, data_iso, qtd_rdo
        )

        if modo_prest == "id" and pid_sel is not None:
            qtd = float(dist.get(pid_sel, 0.0))
            if qtd <= 0:
                continue
            prestador_nome_dia = pessoas_map.get(pid_sel, {}).get("nome", f"Prestador {str(pid_sel)[:8]}")
            elementos_dia = sorted(
                ctx_dist["ev_elementos_por_data_prest"]
                .get((data_iso, pid_sel), {})
                .get((t, lpu_k), set())
            )
        elif modo_prest == "sem_prestador":
            if not dist:
                qtd = qtd_rdo
            elif len(dist) > 1:
                soma_dist = sum(float(q) for q in dist.values() if float(q) > 0)
                qtd_sem = round(qtd_rdo - soma_dist, 2)
                if qtd_sem <= 0.01:
                    continue
                qtd = qtd_sem
            else:
                continue
            prestador_nome_dia = "Sem Prestador"
            elementos_dia = (
                sorted(ctx_dist["elementos_indefinidos"].get((data_iso, lpu_k), set()))
                if t == "fusao"
                else []
            )
        else:
            qtd = qtd_rdo
            nomes_dia = sorted(
                pessoas_map[p]["nome"] for p, q in dist.items() if q > 0 and p in pessoas_map
            )
            prestador_nome_dia = ", ".join(nomes_dia) if nomes_dia else "-"
            elems_set: set[str] = (
                set(ctx_dist["elementos_indefinidos"].get((data_iso, lpu_k), set()))
                if t == "fusao"
                else set()
            )
            for pid_e in dist:
                elems_set.update(
                    ctx_dist["ev_elementos_por_data_prest"]
                    .get((data_iso, pid_e), {})
                    .get((t, lpu_k), set())
                )
            elementos_dia = sorted(elems_set)

        if lpu_k not in servicos_map[t]:
            servicos_map[t][lpu_k] = {
                "id": str(rv.id),
                "tipo": t,
                "secao": rv.secao,
                "secao_nome": "Lançamento" if t == "lancamento" else "Fusão",
                "ordem": 999,
                "lpu": lpu_k,
                "descricao": rv.descricao or lpu_k,
                "unidade": rv.unidade or "UND",
                "dias_executados": 0,
                "total_executado": 0.0,
                "apontamentos": [],
                "_dias_set": set(),
            }
            ordem_keys[t].append(lpu_k)

        item_srv = servicos_map[t][lpu_k]
        data_fmt = formatar_data_iso_para_br(data_iso) or f"Dia {dia_val:02d}"
        mes_abrev = MESES_ABREV.get(mes_val, str(mes_val)) if mes_val else ""
        mes_ano = f"{mes_abrev}/{ano_val}" if (mes_abrev and ano_val) else ""
        chave_dia = data_iso or f"{rd.rdo_mensal_id}_{dia_val}"

        item_srv["_dias_set"].add(chave_dia)
        dias_gerais_set.add(chave_dia)
        item_srv["total_executado"] = round(float(item_srv["total_executado"]) + qtd, 2)
        total_apontamentos += 1

        item_srv["apontamentos"].append(
            {
                "id": str(rv.id),
                "rdo_diario_id": str(rd.id),
                "rdo_mensal_id": str(rd.rdo_mensal_id) if rd.rdo_mensal_id else None,
                "dia": dia_val,
                "data_iso": data_iso,
                "data_formatada": data_fmt,
                "dia_display": f"{data_fmt} (Dia {dia_val:02d})",
                "mes_abrev": mes_ano,
                "secao": rv.secao,
                "secao_nome": item_srv["secao_nome"],
                "prestador_nome": prestador_nome_dia,
                "quantidade": round(qtd, 2),
                "saldo_cumulativo": item_srv["total_executado"],
                "unidade": rv.unidade or item_srv["unidade"],
                "observacoes": rd.observacoes or "",
                "elementos": elementos_dia,
                "qtd_elementos": len(elementos_dia),
            }
        )

    lista_lancamento: list[dict[str, Any]] = []
    for k in ordem_keys["lancamento"]:
        it = servicos_map["lancamento"][k]
        it["dias_executados"] = len(it.pop("_dias_set", set()))
        lista_lancamento.append(it)

    lista_fusao: list[dict[str, Any]] = []
    for k in ordem_keys["fusao"]:
        it = servicos_map["fusao"][k]
        it["dias_executados"] = len(it.pop("_dias_set", set()))
        lista_fusao.append(it)

    lanc_exec = sum(1 for it in lista_lancamento if it["total_executado"] > 0)
    fus_exec = sum(1 for it in lista_fusao if it["total_executado"] > 0)
    total_cat = len(lista_lancamento) + len(lista_fusao)
    total_exec = lanc_exec + fus_exec

    return {
        "resumo": {
            "obra_id": obra.id,
            "obra_nome": obra.nome,
            "prestador_id": (
                "__sem_prestador__"
                if modo_prest == "sem_prestador"
                else (str(pid_sel) if modo_prest == "id" and pid_sel else None)
            ),
            "prestador_nome": prestador_selecionado["nome"] if prestador_selecionado else "Todos",
            "data_inicio": d_ini,
            "data_fim": d_fim,
            "periodo_label": periodo_label,
            "total_servicos_catalogo": total_cat,
            "total_servicos_executados": total_exec,
            "total_servicos_zerados": total_cat - total_exec,
            "lancamento_total_catalogo": len(lista_lancamento),
            "lancamento_executados": lanc_exec,
            "lancamento_zerados": len(lista_lancamento) - lanc_exec,
            "fusao_total_catalogo": len(lista_fusao),
            "fusao_executados": fus_exec,
            "fusao_zerados": len(lista_fusao) - fus_exec,
            "dias_com_producao": len(dias_gerais_set),
            "total_apontamentos": total_apontamentos,
        },
        "prestadores_obra": prestadores_obra,
        "prestador_selecionado": prestador_selecionado,
        "lancamento": lista_lancamento,
        "fusao": lista_fusao,
    }


async def calcular_relatorio_financeiro_mesa(
    session: AsyncSession,
    obra_id: uuid.UUID,
    prestador_id: str | uuid.UUID | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    codigo_lpu: str | None = None,
    *,
    workspace_id: uuid.UUID | None = None,
    rdo_mensal_id: uuid.UUID | None = None,
    tipo: str | None = None,
) -> dict[str, Any]:
    """Calcula fechamento financeiro da MESA cruzando 1.4/1.1/3.1 e desdobrando 1.2 (CEOSP/CEOLR/CEO s/ classif.)."""
    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)
    if d_ini and d_fim and d_ini > d_fim:
        raise AppException(
            message="A data final não pode ser anterior à data inicial.",
            status_code=400,
        )

    obra_stmt = select(RdoObra).where(RdoObra.id == obra_id)
    if workspace_id is not None:
        obra_stmt = obra_stmt.where(RdoObra.workspace_id == workspace_id)
    obra = (await session.execute(obra_stmt)).scalar_one_or_none()
    if obra is None:
        raise NotFoundException(message="Obra RDO não encontrada.")
    ws_id = obra.workspace_id

    mes_label_flt: str | None = None
    prefixo_mes: str | None = None
    if rdo_mensal_id is not None:
        rm_flt = (
            await session.execute(
                select(RdoMensal).where(
                    RdoMensal.id == rdo_mensal_id,
                    RdoMensal.obra_id == obra_id,
                )
            )
        ).scalar_one_or_none()
        if rm_flt is not None:
            m_nome = MESES_ABREV.get(int(rm_flt.mes), str(rm_flt.mes))
            mes_label_flt = f"{m_nome}/{int(rm_flt.ano)}"
            prefixo_mes = f"{int(rm_flt.ano):04d}-{int(rm_flt.mes):02d}-"
    periodo_label = montar_periodo_label(d_ini, d_fim, mes_label_flt)

    pessoas_map = await _carregar_mapa_prestadores_workspace(session, ws_id)
    ctx_dist = await _coletar_contexto_distribuicao_servicos(
        session,
        ws_id,
        obra,
        prefixo_mes=prefixo_mes,
        data_inicio=d_ini,
        data_fim=d_fim,
    )

    prestador_selecionado: dict[str, Any] | None = None
    if modo_prest == "id" and pid_sel is not None:
        prestador_selecionado = {
            "id": str(pid_sel),
            "nome": pessoas_map.get(pid_sel, {}).get("nome", f"Prestador {str(pid_sel)[:8]}"),
        }
    elif modo_prest == "sem_prestador":
        prestador_selecionado = {"id": "__sem_prestador__", "nome": "Sem Prestador"}

    catalogo_rows = list(
        (
            await session.execute(
                select(RdoServicoGrade)
                .where(
                    RdoServicoGrade.workspace_id == ws_id,
                    RdoServicoGrade.ativo.is_(True),
                )
                .order_by(
                    RdoServicoGrade.tipo.asc(),
                    RdoServicoGrade.ordem.asc(),
                    RdoServicoGrade.id.asc(),
                )
            )
        )
        .scalars()
        .all()
    )

    servicos_map: dict[str, dict[str, dict[str, Any]]] = {"lancamento": {}, "fusao": {}}
    ordem_keys: dict[str, list[str]] = {"lancamento": [], "fusao": []}
    for sc in catalogo_rows:
        t = sc.tipo if sc.tipo in ("lancamento", "fusao") else "lancamento"
        lpu_k = (sc.lpu or "").strip()
        if not lpu_k or lpu_k in servicos_map[t]:
            continue
        servicos_map[t][lpu_k] = {
            "id": str(sc.id),
            "tipo": t,
            "secao": "lancamento_servico" if t == "lancamento" else "fusao_servico",
            "secao_nome": "Lançamento" if t == "lancamento" else "Fusão",
            "ordem": sc.ordem or 999,
            "lpu": lpu_k,
            "descricao": sc.descricao or "",
            "unidade": sc.unidade or "UND",
            "dias_executados": 0,
            "total_executado": 0.0,
            "valor_total": 0.0,
            "apontamentos": [],
            "_dias_set": set(),
        }
        ordem_keys[t].append(lpu_k)

    ap_rows = (
        await session.execute(
            select(RdoValor, RdoDiario, RdoMensal)
            .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
            .outerjoin(RdoMensal, RdoMensal.id == RdoDiario.rdo_mensal_id)
            .where(
                RdoDiario.obra_id == obra_id,
                RdoValor.secao.in_(("lancamento_servico", "fusao_servico")),
                RdoValor.quantidade > 0,
            )
            .order_by(RdoDiario.data.asc(), RdoDiario.dia.asc(), RdoValor.id.asc())
        )
    ).all()

    for rv, rd, rm in ap_rows:
        qtd_rdo = float(rv.quantidade or 0.0)
        if qtd_rdo <= 0:
            continue
        t = "lancamento" if rv.secao == "lancamento_servico" else "fusao"
        lpu_k = (rv.codigo or "").strip()
        if not lpu_k:
            continue

        data_iso = normalizar_data_iso_curta(rd.data)
        ano_val = rm.ano if rm else (int(data_iso[:4]) if len(data_iso) >= 10 else None)
        mes_val = rm.mes if rm else (int(data_iso[5:7]) if len(data_iso) >= 10 else None)
        dia_val = rd.dia if rd.dia else (int(data_iso[8:10]) if len(data_iso) >= 10 else 1)
        if not data_iso and ano_val and mes_val and dia_val:
            data_iso = f"{ano_val:04d}-{mes_val:02d}-{dia_val:02d}"

        if rdo_mensal_id is not None:
            if rd.rdo_mensal_id != rdo_mensal_id and (
                not prefixo_mes or not data_iso.startswith(prefixo_mes)
            ):
                continue
        if d_ini and (not data_iso or data_iso < d_ini):
            continue
        if d_fim and (not data_iso or data_iso > d_fim):
            continue

        dist = _resolver_distribuicao_prestadores_dia(
            ctx_dist, t, lpu_k, rd.id, data_iso, qtd_rdo
        )

        fatias_prest: list[tuple[uuid.UUID | None, float]] = []
        if modo_prest == "id" and pid_sel is not None:
            qtd_p = float(dist.get(pid_sel, 0.0))
            if qtd_p <= 0:
                continue
            fatias_prest = [(pid_sel, round(qtd_p, 2))]
        elif modo_prest == "sem_prestador":
            if not dist:
                fatias_prest = [(None, round(qtd_rdo, 2))]
            elif len(dist) > 1:
                soma_dist = sum(round(float(q), 2) for q in dist.values() if float(q) > 0)
                residual = round(qtd_rdo - soma_dist, 2)
                if residual > 0.01:
                    fatias_prest = [(None, residual)]
        else:
            if len(dist) == 1:
                unico_pid = next(iter(dist.keys()))
                fatias_prest = [(unico_pid, round(qtd_rdo, 2))]
            elif len(dist) > 1:
                soma_dist = 0.0
                for pid_k, q_p in sorted(
                    dist.items(),
                    key=lambda kv: str(pessoas_map.get(kv[0], {}).get("nome", "")).upper(),
                ):
                    q_val = round(float(q_p or 0.0), 2)
                    if q_val > 0:
                        fatias_prest.append((pid_k, q_val))
                        soma_dist += q_val
                residual = round(qtd_rdo - soma_dist, 2)
                if residual > 0.01:
                    fatias_prest.append((None, residual))
            else:
                fatias_prest = [(None, round(qtd_rdo, 2))]

        if not fatias_prest:
            continue

        if lpu_k not in servicos_map[t]:
            servicos_map[t][lpu_k] = {
                "id": str(rv.id),
                "tipo": t,
                "secao": rv.secao,
                "secao_nome": "Lançamento" if t == "lancamento" else "Fusão",
                "ordem": 999,
                "lpu": lpu_k,
                "descricao": rv.descricao or lpu_k,
                "unidade": rv.unidade or "UND",
                "dias_executados": 0,
                "total_executado": 0.0,
                "valor_total": 0.0,
                "apontamentos": [],
                "_dias_set": set(),
            }
            ordem_keys[t].append(lpu_k)

        item_srv = servicos_map[t][lpu_k]
        data_fmt = formatar_data_iso_para_br(data_iso) or f"Dia {dia_val:02d}"
        mes_abrev = MESES_ABREV.get(mes_val, str(mes_val)) if mes_val else ""
        mes_ano = f"{mes_abrev}/{ano_val}" if (mes_abrev and ano_val) else ""
        chave_dia = data_iso or f"{rd.rdo_mensal_id}_{dia_val}"
        item_srv["_dias_set"].add(chave_dia)

        for pid_fatia, qtd_fatia in fatias_prest:
            if qtd_fatia <= 0:
                continue

            if (t, lpu_k) == ("fusao", "1.2"):
                ev_sp = 0.0
                ev_lr = 0.0
                if pid_fatia is not None and (data_iso, pid_fatia) in ctx_dist[
                    "ceo_split_ev_por_data_prest"
                ]:
                    split_map = ctx_dist["ceo_split_ev_por_data_prest"][(data_iso, pid_fatia)]
                    ev_sp = float(split_map.get("CEOSP", 0.0))
                    ev_lr = float(split_map.get("CEOLR", 0.0))
                elif pid_fatia is not None and (rd.id, pid_fatia) in ctx_dist[
                    "trechos_ceo_keys_por_dia_prest"
                ]:
                    tr_map = ctx_dist["trechos_ceo_keys_por_dia_prest"][(rd.id, pid_fatia)]
                    ev_sp = float(len(tr_map.get("CEOSP", set())))
                    ev_lr = float(len(tr_map.get("CEOLR", set())))
                elif pid_fatia is None and data_iso in ctx_dist["ceo_split_ev_por_data"]:
                    ev_d_map = ctx_dist["ceo_split_ev_por_data"][data_iso]
                    ev_sp = float(len(ev_d_map.get("CEOSP", set())))
                    ev_lr = float(len(ev_d_map.get("CEOLR", set())))
                elif rd.id in ctx_dist["trechos_ceo_keys_por_dia"]:
                    tr_d_map = ctx_dist["trechos_ceo_keys_por_dia"][rd.id]
                    ev_sp = float(len(tr_d_map.get("CEOSP", set())))
                    ev_lr = float(len(tr_d_map.get("CEOLR", set())))

                sub_linhas = _desdobrar_ceo_1_2(qtd_fatia, ev_sp, ev_lr)
            elif (t, lpu_k) in _MAPA_PRECOS_LPU:
                preco_campo_map, item_lbl_map = _MAPA_PRECOS_LPU[(t, lpu_k)]
                sub_linhas = [(item_lbl_map, preco_campo_map, round(qtd_fatia, 2), "ok")]
            else:
                sub_linhas = [("Sem tarifa", None, round(qtd_fatia, 2), "sem_tarifa")]

            for item_lbl, preco_campo, qtd_sub, status_inicial in sub_linhas:
                if qtd_sub <= 0:
                    continue

                if pid_fatia is None:
                    prest_nome = "Não identificado"
                    preco_unit: float | None = None
                    val_tot = 0.0
                    status_preco = "sem_prestador" if status_inicial == "ok" else status_inicial
                else:
                    p_obj = pessoas_map.get(pid_fatia)
                    prest_nome = (
                        p_obj["nome"] if p_obj else f"Prestador {str(pid_fatia)[:8]}"
                    )
                    if preco_campo is None:
                        preco_unit = None
                        val_tot = 0.0
                        status_preco = status_inicial
                    else:
                        raw_p = p_obj.get(preco_campo) if p_obj else None
                        if raw_p is None:
                            preco_unit = None
                            val_tot = 0.0
                            status_preco = "sem_preco"
                        else:
                            preco_unit = round(float(raw_p), 2)
                            val_tot = round(float(qtd_sub) * preco_unit, 2)
                            status_preco = "ok"

                item_srv["total_executado"] = round(
                    float(item_srv["total_executado"]) + qtd_sub, 2
                )
                item_srv["valor_total"] = round(float(item_srv["valor_total"]) + val_tot, 2)

                item_srv["apontamentos"].append(
                    {
                        "id": str(rv.id),
                        "rdo_diario_id": str(rd.id),
                        "rdo_mensal_id": str(rd.rdo_mensal_id) if rd.rdo_mensal_id else None,
                        "dia": dia_val,
                        "data_iso": data_iso,
                        "data_formatada": data_fmt,
                        "mes_abrev": mes_ano,
                        "prestador_id": str(pid_fatia) if pid_fatia else None,
                        "prestador_nome": prest_nome,
                        "item_label": item_lbl,
                        "preco_campo": preco_campo,
                        "quantidade": round(qtd_sub, 2),
                        "unidade": rv.unidade or item_srv["unidade"],
                        "preco_unitario": preco_unit,
                        "valor_total": val_tot,
                        "status_preco": status_preco,
                    }
                )

    lista_lancamento: list[dict[str, Any]] = []
    for k in ordem_keys["lancamento"]:
        it = servicos_map["lancamento"][k]
        it["dias_executados"] = len(it.pop("_dias_set", set()))
        lista_lancamento.append(it)

    lista_fusao: list[dict[str, Any]] = []
    for k in ordem_keys["fusao"]:
        it = servicos_map["fusao"][k]
        it["dias_executados"] = len(it.pop("_dias_set", set()))
        lista_fusao.append(it)

    lpu_filtro = (codigo_lpu or "").strip()
    tipo_filtro = (tipo or "").strip().lower()

    if lpu_filtro:
        if tipo_filtro == "lancamento":
            fontes = lista_lancamento
        elif tipo_filtro == "fusao":
            fontes = lista_fusao
        else:
            fontes = lista_lancamento + lista_fusao
        servicos_alvo = [
            s for s in fontes if str(s["lpu"]).strip().upper() == lpu_filtro.upper()
        ]
        if not servicos_alvo:
            raise NotFoundException(message=f"Serviço LPU {lpu_filtro} não encontrado.")
    else:
        servicos_alvo = [
            s
            for s in (lista_lancamento + lista_fusao)
            if float(s.get("total_executado") or 0) > 0
        ]
        if not servicos_alvo:
            servicos_alvo = lista_lancamento + lista_fusao

    dias_alvo_set: set[str] = set()
    resumo_prest_map: dict[tuple[str | None, str], dict[str, Any]] = {}
    resumo_por_servico: list[dict[str, Any]] = []
    total_lancamentos = 0

    prestadores_sem_preco: set[str] = set()
    lpus_sem_tarifa: set[str] = set()
    tem_sem_classificacao = False
    tem_sem_prestador = False

    for srv in servicos_alvo:
        aps = srv.get("apontamentos") or []
        tem_tarifa_srv = (srv["tipo"], srv["lpu"]) in _MAPA_PRECOS_LPU or (
            srv["tipo"],
            srv["lpu"],
        ) == ("fusao", "1.2")
        resumo_por_servico.append(
            {
                "secao_nome": srv["secao_nome"],
                "tipo": srv["tipo"],
                "lpu": srv["lpu"],
                "descricao": srv["descricao"],
                "unidade": srv["unidade"],
                "total_executado": round(float(srv.get("total_executado") or 0.0), 2),
                "valor_total": round(float(srv.get("valor_total") or 0.0), 2),
                "tem_tarifa": tem_tarifa_srv,
            }
        )
        for ap in aps:
            total_lancamentos += 1
            ch_d = ap.get("data_iso") or f"{ap.get('rdo_mensal_id')}_{ap.get('dia')}"
            dias_alvo_set.add(ch_d)

            p_id_ap = ap.get("prestador_id")
            p_nome_ap = ap.get("prestador_nome") or "Não identificado"
            chave_p = (p_id_ap, p_nome_ap)
            if chave_p not in resumo_prest_map:
                resumo_prest_map[chave_p] = {
                    "prestador_id": p_id_ap,
                    "prestador_nome": p_nome_ap,
                    "qtd_lancamentos": 0,
                    "valor_total": 0.0,
                    "tem_pendencia_preco": False,
                }
            rp = resumo_prest_map[chave_p]
            rp["qtd_lancamentos"] += 1
            rp["valor_total"] = round(rp["valor_total"] + float(ap.get("valor_total") or 0.0), 2)

            st_p = ap.get("status_preco")
            if st_p != "ok":
                rp["tem_pendencia_preco"] = True
            if st_p == "sem_preco":
                prestadores_sem_preco.add(p_nome_ap)
            elif st_p == "sem_tarifa":
                lpus_sem_tarifa.add(f"LPU {srv['lpu']}")
            elif st_p == "sem_classificacao":
                tem_sem_classificacao = True
            elif st_p == "sem_prestador":
                tem_sem_prestador = True

    resumo_por_prestador = sorted(
        resumo_prest_map.values(),
        key=lambda x: (1 if x["prestador_id"] is None else 0, str(x["prestador_nome"]).upper()),
    )

    avisos: list[str] = []
    if prestadores_sem_preco:
        nomes_str = ", ".join(sorted(prestadores_sem_preco))
        avisos.append(
            f"Sem preço cadastrado: {nomes_str} possui(em) serviço(s) mapeado(s) sem tarifa "
            "preenchida no Cadastro de Pessoas (contabilizado como R$ 0,00)."
        )
    if lpus_sem_tarifa:
        lpus_str = ", ".join(sorted(lpus_sem_tarifa))
        avisos.append(
            f"Serviços sem tarifa no Cadastro de Pessoas ({lpus_str}): "
            "contabilizados como R$ 0,00 (Sem tarifa)."
        )
    if tem_sem_classificacao:
        avisos.append(
            "LPU 1.2 com quantidade sem classificação CEOSP/CEOLR nas evidências ou trechos "
            "do dia: exibido como 'CEO (s/ classificação)' a R$ 0,00."
        )
    if tem_sem_prestador:
        avisos.append(
            "Apontamentos sem prestador identificado no dia/trecho: exibidos como "
            "'Não identificado' a R$ 0,00."
        )

    total_geral_valor = round(sum(float(s.get("valor_total") or 0.0) for s in servicos_alvo), 2)

    return {
        "resumo": {
            "obra_id": obra.id,
            "obra_nome": obra.nome,
            "prestador_id": (
                "__sem_prestador__"
                if modo_prest == "sem_prestador"
                else (str(pid_sel) if modo_prest == "id" and pid_sel else None)
            ),
            "prestador_nome": prestador_selecionado["nome"] if prestador_selecionado else "Todos",
            "data_inicio": d_ini,
            "data_fim": d_fim,
            "periodo_label": periodo_label,
            "lpu_filtro": lpu_filtro or None,
            "total_servicos": len(servicos_alvo),
            "dias_com_producao": len(dias_alvo_set),
            "total_lancamentos": total_lancamentos,
            "total_geral_valor": total_geral_valor,
        },
        "servicos": servicos_alvo,
        "resumo_por_prestador": resumo_por_prestador,
        "resumo_por_servico": resumo_por_servico,
        "avisos": avisos,
    }


# =============================================================================
# OVERVIEW EXECUTIVO ERP (/obras)
# =============================================================================


async def obter_erp_overview(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    workspace_slug: str,
) -> dict[str, Any]:
    """Retorna visão executiva consolidada das obras RDO para o App Interno ERP."""
    obras = list(
        (
            await session.execute(
                select(RdoObra)
                .where(RdoObra.workspace_id == workspace_id)
                .order_by(RdoObra.ativa.desc(), RdoObra.nome.asc())
            )
        )
        .scalars()
        .all()
    )

    diarios_counts = dict(
        (
            await session.execute(
                select(RdoDiario.obra_id, func.count(RdoDiario.id))
                .where(RdoDiario.workspace_id == workspace_id)
                .group_by(RdoDiario.obra_id)
            )
        ).all()
    )
    ultimos_diarios = dict(
        (
            await session.execute(
                select(RdoDiario.obra_id, func.max(RdoDiario.data))
                .where(RdoDiario.workspace_id == workspace_id)
                .group_by(RdoDiario.obra_id)
            )
        ).all()
    )
    evidencias_counts = dict(
        (
            await session.execute(
                select(RdoEvidencia.obra_id, func.count(RdoEvidencia.id))
                .where(
                    RdoEvidencia.workspace_id == workspace_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
                .group_by(RdoEvidencia.obra_id)
            )
        ).all()
    )

    elem_rows = (
        await session.execute(
            select(
                RdoProjetoElemento.obra_id,
                RdoProjetoElemento.status_conferencia,
                RdoProjetoElemento.qtd_fusoes,
            ).where(RdoProjetoElemento.workspace_id == workspace_id)
        )
    ).all()

    elem_stats: dict[uuid.UUID, dict[str, int]] = defaultdict(
        lambda: {
            "total": 0,
            "conciliados": 0,
            "aprovados": 0,
            "reprovados": 0,
            "faturados": 0,
            "pendentes": 0,
            "fusoes": 0,
        }
    )
    for ob_id, st_raw, qtd_f in elem_rows:
        st = (st_raw or "").strip().lower()
        bucket = elem_stats[ob_id]
        bucket["total"] += 1
        if st == "reprovado":
            bucket["reprovados"] += 1
        elif st == "aprovado":
            bucket["aprovados"] += 1
            bucket["fusoes"] += int(qtd_f or 0)
        elif st == "faturado":
            bucket["faturados"] += 1
            bucket["fusoes"] += int(qtd_f or 0)
        elif st == "conciliado":
            bucket["conciliados"] += 1
            bucket["fusoes"] += int(qtd_f or 0)
        else:
            bucket["pendentes"] += 1

    metros_rows = (
        await session.execute(
            select(RdoDiario.obra_id, func.coalesce(func.sum(RdoValor.quantidade), 0.0))
            .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
            .where(
                RdoValor.workspace_id == workspace_id,
                RdoValor.secao == "lancamento_servico",
                RdoValor.codigo.in_(("3.1", "3.4")),
            )
            .group_by(RdoDiario.obra_id)
        )
    ).all()
    metros_map = {ob_id: round(float(total or 0.0), 2) for ob_id, total in metros_rows}

    obras_resumo: list[dict[str, Any]] = []
    tot_diarios = 0
    tot_evidencias = 0
    tot_elementos = 0
    tot_conc = 0
    tot_aprov = 0
    tot_reprov = 0
    tot_fat = 0
    tot_pend = 0
    tot_fusoes = 0
    tot_metros = 0.0

    for ob in obras:
        st_b = elem_stats[ob.id]
        d_cnt = int(diarios_counts.get(ob.id, 0) or 0)
        e_cnt = int(evidencias_counts.get(ob.id, 0) or 0)
        m_cnt = float(metros_map.get(ob.id, 0.0))
        concluidos = st_b["conciliados"] + st_b["aprovados"] + st_b["faturados"]
        pct_avanco = round((concluidos / st_b["total"]) * 100, 1) if st_b["total"] > 0 else 0.0

        tot_diarios += d_cnt
        tot_evidencias += e_cnt
        tot_elementos += st_b["total"]
        tot_conc += st_b["conciliados"]
        tot_aprov += st_b["aprovados"]
        tot_reprov += st_b["reprovados"]
        tot_fat += st_b["faturados"]
        tot_pend += st_b["pendentes"]
        tot_fusoes += st_b["fusoes"]
        tot_metros = round(tot_metros + m_cnt, 2)

        obras_resumo.append(
            {
                "id": ob.id,
                "nome": ob.nome,
                "codigo_projeto": ob.codigo_projeto,
                "eps": ob.eps,
                "ativa": ob.ativa,
                "total_diarios": d_cnt,
                "ultimo_rdo_data": ultimos_diarios.get(ob.id),
                "total_evidencias_ativas": e_cnt,
                "total_elementos": st_b["total"],
                "elementos_aprovados": st_b["aprovados"],
                "elementos_reprovados": st_b["reprovados"],
                "elementos_pendentes": st_b["pendentes"],
                "total_fusoes_executadas": st_b["fusoes"],
                "total_metros_lancamento": m_cnt,
                "pct_avanco": pct_avanco,
            }
        )

    return {
        "workspace_id": workspace_id,
        "workspace_slug": workspace_slug,
        "sandbox_whatsapp_readonly": not settings.is_production,
        "total_obras": len(obras),
        "obras_ativas": sum(1 for o in obras if o.ativa),
        "obras_inativas": sum(1 for o in obras if not o.ativa),
        "total_diarios": tot_diarios,
        "total_evidencias_ativas": tot_evidencias,
        "total_elementos": tot_elementos,
        "total_elementos_conciliados": tot_conc,
        "total_elementos_aprovados": tot_aprov,
        "total_elementos_reprovados": tot_reprov,
        "total_elementos_faturados": tot_fat,
        "total_elementos_pendentes": tot_pend,
        "pendencias_abertas": tot_reprov,
        "total_fusoes_executadas": tot_fusoes,
        "total_metros_lancamento": tot_metros,
        "obras": obras_resumo,
    }
