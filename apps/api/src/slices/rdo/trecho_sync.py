"""Vínculo da foto de Lançamento com a bobina cadastrada e com o trecho do RDO diário.

Entre as fotos ativas do lote no dia, a maior metragem é a inicial e a menor é a final do trecho.
A foto prevalece sobre o trecho; lote repetido no mesmo dia nunca é alterado (devolve aviso).
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.rdo.calc_service import aplicar_kits_e_recalcular_dia, eh_evidencia_fusao
from src.slices.rdo.mesa_service import _get_or_create_diario_para_data, normalizar_data_iso_curta
from src.slices.rdo.models import RdoEvidencia, RdoLoteCabo, RdoObra, RdoTipoCabo, RdoTrecho

LOTE_DESCONHECIDO = "desconhecido"
RESERVA_TECNICA = "Reserva Técnica"
MAX_TRECHOS_LANCAMENTO = 20
_PREFIXOS_CAIXA = ("pop", "ceo", "cto", "dio")
_FIBRAS_RE = re.compile(r"(\d+)\s*fo\b", re.IGNORECASE)

# Campos da foto que podem mudar o trecho do lote no dia.
CAMPOS_TRECHO = frozenset(
    {"metro", "lote", "tipo_cabo_id", "elemento", "secao", "data_msg", "incluir_relatorio", "excluida"}
)
CAMPOS_BOBINA = frozenset({"lote", "tipo_cabo_id", "elemento", "secao"})

ChaveLote = tuple[str, str]


def normalizar_lote(lote: str | None) -> str:
    return (lote or "").strip().lower()


def lote_valido(lote: str | None) -> bool:
    """Exclui vazio, DESCONHECIDO e códigos de caixa (POP, CTO, CEO, DIO)."""
    norm = normalizar_lote(lote)
    return bool(norm) and norm != LOTE_DESCONHECIDO and not norm.startswith(_PREFIXOS_CAIXA)


def eh_foto_lancamento(ev: RdoEvidencia) -> bool:
    secao = (ev.secao or "lancamento").strip().lower()
    return secao == "lancamento" and not eh_evidencia_fusao(ev.secao, ev.elemento)


def elemento_do_tipo_cabo(tipo: RdoTipoCabo) -> str:
    """Nome do elemento gravado na foto (`Bobina 12 FO` ou `Cordoalha`)."""
    nome = tipo.nome.strip()
    if (tipo.categoria or "").strip().lower() == "cordoalha" or nome.lower() == "cordoalha":
        return "Cordoalha"
    return nome if nome.lower().startswith("bobina") else f"Bobina {nome}"


def chave_trecho(ev: RdoEvidencia) -> ChaveLote | None:
    """Dia e lote que a foto alimenta, ou `None` quando ela não pertence a um trecho de cabo."""
    data_iso = normalizar_data_iso_curta(ev.data_msg)
    if not data_iso or not eh_foto_lancamento(ev) or ev.elemento == RESERVA_TECNICA:
        return None
    return (data_iso, normalizar_lote(ev.lote)) if lote_valido(ev.lote) else None


async def _obter_tipo_cabo(
    session: AsyncSession, workspace_id: uuid.UUID, tipo_cabo_id: uuid.UUID
) -> RdoTipoCabo:
    tipo = (
        await session.execute(
            select(RdoTipoCabo).where(
                RdoTipoCabo.id == tipo_cabo_id, RdoTipoCabo.workspace_id == workspace_id
            )
        )
    ).scalar_one_or_none()
    if tipo is None:
        raise NotFoundException(message="Tipo de cabo informado não encontrado.")
    return tipo


async def _inferir_tipo_cabo(
    session: AsyncSession, workspace_id: uuid.UUID, elemento: str | None
) -> RdoTipoCabo | None:
    texto = (elemento or "").strip().lower()
    fibras = _FIBRAS_RE.search(texto)
    if "cordoalha" not in texto and fibras is None:
        return None
    alvo = "cordoalha" if "cordoalha" in texto else f"{fibras.group(1)}fo" if fibras else ""
    tipos = (
        await session.execute(
            select(RdoTipoCabo).where(
                RdoTipoCabo.workspace_id == workspace_id, RdoTipoCabo.ativo.is_(True)
            )
        )
    ).scalars()
    return next((t for t in tipos if t.nome.replace(" ", "").lower() == alvo), None)


async def buscar_lote_cabo(
    session: AsyncSession, workspace_id: uuid.UUID, lote: str | None
) -> RdoLoteCabo | None:
    return (
        await session.execute(
            select(RdoLoteCabo)
            .where(
                RdoLoteCabo.workspace_id == workspace_id,
                func.lower(func.trim(RdoLoteCabo.lote)) == normalizar_lote(lote),
            )
            .order_by(RdoLoteCabo.ativo.desc(), RdoLoteCabo.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def vincular_foto_bobina(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    ev: RdoEvidencia,
    *,
    tipo_cabo_id: uuid.UUID | None = None,
) -> None:
    """Liga a foto à bobina: cadastra lote novo, completa bobina sem tipo e trava tipo já definido."""
    if not eh_foto_lancamento(ev) or ev.elemento == RESERVA_TECNICA:
        ev.lote_cabo_id = None
        return
    informado = (
        await _obter_tipo_cabo(session, workspace_id, tipo_cabo_id) if tipo_cabo_id else None
    )
    if not lote_valido(ev.lote):
        ev.lote_cabo_id = None
        if informado is not None:
            ev.elemento = elemento_do_tipo_cabo(informado)
        return

    bobina = await buscar_lote_cabo(session, workspace_id, ev.lote)
    if bobina is not None and bobina.tipo_cabo_id is not None:
        if informado is not None and informado.id != bobina.tipo_cabo_id:
            raise AppException(
                message=f"O tipo de cabo da bobina '{bobina.lote}' só pode ser alterado em CADASTROS.",
                status_code=409,
                code="RDO_TIPO_CABO_TRAVADO",
            )
        tipo: RdoTipoCabo | None = await _obter_tipo_cabo(session, workspace_id, bobina.tipo_cabo_id)
    else:
        tipo = informado or await _inferir_tipo_cabo(session, workspace_id, ev.elemento)

    if bobina is None:
        bobina = RdoLoteCabo(
            workspace_id=workspace_id,
            lote=(ev.lote or "").strip(),
            tipo_cabo_id=tipo.id if tipo else None,
            ativo=True,
        )
        session.add(bobina)
        await session.flush()
    else:
        bobina.ativo = True
        if bobina.tipo_cabo_id is None and tipo is not None:
            bobina.tipo_cabo_id = tipo.id
            await session.flush()
            await propagar_bobina(session, bobina)

    ev.lote_cabo_id = bobina.id
    ev.lote = bobina.lote
    if tipo is not None:
        ev.elemento = elemento_do_tipo_cabo(tipo)


async def propagar_bobina(
    session: AsyncSession, bobina: RdoLoteCabo, *, lote_antigo: str | None = None
) -> None:
    """Leva código e tipo de cabo da bobina para as fotos e trechos de Lançamento que a usam."""
    nomes = {normalizar_lote(bobina.lote), normalizar_lote(lote_antigo)} - {""}
    tipo = await session.get(RdoTipoCabo, bobina.tipo_cabo_id) if bobina.tipo_cabo_id else None

    foto: dict[str, Any] = {"lote": bobina.lote, "lote_cabo_id": bobina.id}
    trecho: dict[str, Any] = {"lote": bobina.lote, "lote_cabo_id": bobina.id}
    if tipo is not None:
        foto["elemento"] = elemento_do_tipo_cabo(tipo)
        trecho["bobina"] = tipo.nome
    await session.execute(
        update(RdoEvidencia)
        .where(
            RdoEvidencia.workspace_id == bobina.workspace_id,
            func.lower(func.trim(RdoEvidencia.lote)).in_(nomes),
            or_(
                RdoEvidencia.secao == "lancamento",
                and_(
                    RdoEvidencia.secao.is_(None),
                    or_(
                        RdoEvidencia.elemento.is_(None),
                        RdoEvidencia.elemento.like("Bobina%"),
                        RdoEvidencia.elemento.like("Cordoalha%"),
                    ),
                ),
            ),
        )
        .values(**foto)
        .execution_options(synchronize_session="fetch")
    )
    await session.execute(
        update(RdoTrecho)
        .where(
            RdoTrecho.workspace_id == bobina.workspace_id,
            RdoTrecho.secao == "lancamento",
            func.lower(func.trim(RdoTrecho.lote)).in_(nomes),
        )
        .values(**trecho)
        .execution_options(synchronize_session="fetch")
    )


async def calcular_metragens_lotes(
    session: AsyncSession, obra_id: uuid.UUID, chaves: Iterable[ChaveLote]
) -> dict[ChaveLote, dict[str, Any]]:
    """Inicial (maior) e final (menor) de cada lote no dia; final é `None` com uma só metragem."""
    alvo = set(chaves)
    if not alvo:
        return {}
    evs = (
        await session.execute(
            select(RdoEvidencia).where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
                RdoEvidencia.incluir_relatorio.is_(True),
                RdoEvidencia.metro.is_not(None),
                func.substr(RdoEvidencia.data_msg, 1, 10).in_({d for d, _ in alvo}),
                func.lower(func.trim(RdoEvidencia.lote)).in_({lote for _, lote in alvo}),
            )
        )
    ).scalars()
    fotos: dict[ChaveLote, list[RdoEvidencia]] = defaultdict(list)
    for ev in evs:
        chave = chave_trecho(ev)
        if chave in alvo and chave is not None:
            fotos[chave].append(ev)

    resultado: dict[ChaveLote, dict[str, Any]] = {}
    for chave, lista in fotos.items():
        metros = [float(ev.metro or 0.0) for ev in lista]
        maior, menor = max(metros), min(metros)
        resultado[chave] = {
            "inicio": maior,
            "fim": menor if menor != maior else None,
            "prestador_profile_id": next(
                (ev.prestador_profile_id for ev in lista if ev.prestador_profile_id), None
            ),
        }
    return resultado


async def sincronizar_trechos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra: RdoObra,
    chaves: Iterable[ChaveLote | None],
) -> list[str]:
    """Atualiza ou cria o trecho de cada lote no dia e recalcula os dias alterados. Devolve avisos."""
    alvo = {c for c in chaves if c is not None}
    metragens = await calcular_metragens_lotes(session, obra.id, alvo)
    avisos: list[str] = []
    for data_iso in sorted({d for d, _ in metragens}):
        diario = await _get_or_create_diario_para_data(session, workspace_id, obra, data_iso)
        trechos = list(
            (
                await session.execute(
                    select(RdoTrecho)
                    .where(RdoTrecho.rdo_diario_id == diario.id, RdoTrecho.secao == "lancamento")
                    .order_by(RdoTrecho.ordem_item.asc(), RdoTrecho.id.asc())
                )
            ).scalars()
        )
        alterado = False
        for chave in sorted(c for c in metragens if c[0] == data_iso):
            dados = metragens[chave]
            bobina = await buscar_lote_cabo(session, workspace_id, chave[1])
            nome = bobina.lote if bobina else chave[1].upper()
            tipo = (
                await session.get(RdoTipoCabo, bobina.tipo_cabo_id)
                if bobina and bobina.tipo_cabo_id
                else None
            )
            do_lote = [t for t in trechos if normalizar_lote(t.lote) == chave[1]]
            if len(do_lote) > 1:
                avisos.append(
                    f"O lote {nome} está em {len(do_lote)} trechos neste dia. Ajuste a metragem na grade."
                )
                continue
            if do_lote:
                trecho = do_lote[0]
            elif len(trechos) >= MAX_TRECHOS_LANCAMENTO:
                avisos.append(f"A grade do dia já tem {len(trechos)} trechos. O lote {nome} não foi incluído.")
                continue
            else:
                pos = len(trechos)
                trecho = RdoTrecho(
                    workspace_id=workspace_id,
                    rdo_diario_id=diario.id,
                    secao="lancamento",
                    ordem_item=max((int(t.ordem_item or 0) for t in trechos), default=0) + 1,
                    excel_row=21 + pos % 10,
                    col_lado="col1" if pos < 10 else "col2",
                    lote=nome,
                    metro_inicio=0.0,
                    metro_fim=0.0,
                    quantidade=0.0,
                )
                session.add(trecho)
                trechos.append(trecho)

            antes = (trecho.metro_inicio, trecho.metro_fim, trecho.quantidade, trecho.bobina, trecho.lote_cabo_id)
            fim = dados["fim"]
            # Sem segunda metragem, um trecho ainda em zero metro continua em zero metro.
            if fim is None and trecho.metro_inicio == trecho.metro_fim:
                fim = dados["inicio"]
            trecho.metro_inicio = dados["inicio"]
            if fim is not None:
                trecho.metro_fim = fim
            trecho.quantidade = round(abs(trecho.metro_inicio - trecho.metro_fim), 2)
            trecho.prestador_profile_id = trecho.prestador_profile_id or dados["prestador_profile_id"]
            if bobina is not None:
                trecho.lote_cabo_id = bobina.id
            if tipo is not None:
                trecho.bobina = tipo.nome
            depois = (trecho.metro_inicio, trecho.metro_fim, trecho.quantidade, trecho.bobina, trecho.lote_cabo_id)
            alterado = alterado or antes != depois

        if alterado:
            await session.flush()
            await aplicar_kits_e_recalcular_dia(session, obra.id, diario)
    await session.flush()
    return avisos


async def carregar_dados_bobina(
    session: AsyncSession, workspace_id: uuid.UUID, obra_id: uuid.UUID, evs: Iterable[RdoEvidencia]
) -> dict[uuid.UUID, dict[str, Any]]:
    """Tipo de cabo e metragens calculadas do lote para cada foto de Lançamento informada."""
    chaves = {ev.id: chave for ev in evs if (chave := chave_trecho(ev)) is not None}
    if not chaves:
        return {}
    bobinas = {
        normalizar_lote(lote.lote): (lote, nome)
        for lote, nome in (
            await session.execute(
                select(RdoLoteCabo, RdoTipoCabo.nome)
                .outerjoin(RdoTipoCabo, RdoTipoCabo.id == RdoLoteCabo.tipo_cabo_id)
                .where(
                    RdoLoteCabo.workspace_id == workspace_id,
                    func.lower(func.trim(RdoLoteCabo.lote)).in_({lote for _, lote in chaves.values()}),
                )
            )
        ).all()
    }
    metragens = await calcular_metragens_lotes(session, obra_id, chaves.values())
    resultado: dict[uuid.UUID, dict[str, Any]] = {}
    for ev_id, chave in chaves.items():
        bobina, tipo_nome = bobinas.get(chave[1], (None, None))
        dados = metragens.get(chave, {})
        resultado[ev_id] = {
            "lote_cabo_id": bobina.id if bobina else None,
            "tipo_cabo_id": bobina.tipo_cabo_id if bobina else None,
            "tipo_cabo_nome": tipo_nome,
            "lote_metro_inicio": dados.get("inicio"),
            "lote_metro_fim": dados.get("fim"),
        }
    return resultado
