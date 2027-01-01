"""Divisão da fusão por prestador na Mesa: só caixa identificada conta, e uma vez só."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from src.slices.rdo.mesa_service import (
    calcular_relatorio_financeiro_mesa,
    garantir_elemento_mesa_e_fusoes,
    listar_pendencias_mesa,
    listar_servicos_executados_mesa,
    reprovar_elemento_mesa,
)
from src.slices.rdo.models import RdoDiario, RdoProjetoElemento, RdoTrecho, RdoValor
from src.slices.rdo.tests.test_rdo_fotos_trecho_lote import DIA, Cenario, cen  # noqa: F401

DIA_2 = "2026-12-21"
CAIXA = "POP01-FH01-P01-L1.1-R01-C0"


async def _preparar(
    cen: Cenario,  # noqa: F811
    ctos: int,
    fusoes: int,
    data: str = DIA,
) -> tuple[Any, Any]:
    diario = RdoDiario(workspace_id=cen.ws.id, obra_id=cen.obra.id, data=data, dia=int(data[-2:]))
    cen.session.add(diario)
    await cen.session.flush()
    for codigo, qtd in (("1.4", ctos), ("1.1", fusoes)):
        cen.session.add(
            RdoValor(
                workspace_id=cen.ws.id,
                rdo_diario_id=diario.id,
                secao="fusao_servico",
                codigo=codigo,
                descricao=codigo,
                unidade="UND",
                quantidade=qtd,
            )
        )
    await cen.session.commit()
    return cen.env["prof_a"].id, cen.env["prof_b"].id


async def _cto(
    cen: Cenario,  # noqa: F811
    prestador: Any,
    codigo: str | None,
    fusoes: int,
    data: str = DIA,
) -> Any:
    return await cen.foto(
        data_msg=data,
        secao="fusao",
        elemento="CTO - Identificação da Caixa",
        nome_elemento=codigo,
        prestador_profile_id=prestador,
        qtd_fusoes=fusoes,
    )


async def _totais(cen: Cenario, prestador: Any) -> dict[str, float]:  # noqa: F811
    r = await listar_servicos_executados_mesa(
        cen.session, cen.ws.id, cen.obra.id, prestador_id=str(prestador) if prestador else None
    )
    return {s["lpu"]: s["total_executado"] for s in r["fusao"] if s["total_executado"]}


async def test_foto_sem_codigo_nao_soma_caixa_nem_fusoes(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=3, fusoes=12)
    await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, a, f"{CAIXA}1", 4)  # outra foto da mesma caixa
    await _cto(cen, a, f"{CAIXA}2", 4)
    await _cto(cen, b, f"{CAIXA}3", 4)
    await _cto(cen, b, None, 4)
    await _cto(cen, b, None, 4)

    assert await _totais(cen, a) == {"1.4": 2, "1.1": 8}
    assert await _totais(cen, b) == {"1.4": 1, "1.1": 4}
    assert await _totais(cen, "__sem_prestador__") == {}
    assert await _totais(cen, None) == {"1.4": 3, "1.1": 12}


async def test_producao_a_identificar_fica_sem_prestador(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=3, fusoes=12)
    await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, b, None, 8)

    assert await _totais(cen, a) == {"1.4": 1, "1.1": 4}
    assert await _totais(cen, b) == {}
    assert await _totais(cen, "__sem_prestador__") == {"1.4": 2, "1.1": 8}

    fin = await calcular_relatorio_financeiro_mesa(
        cen.session, cen.obra.id, workspace_id=cen.ws.id, prestador_id=str(a)
    )
    assert {s["lpu"]: s["total_executado"] for s in fin["servicos"] if s["total_executado"]} == {
        "1.4": 1,
        "1.1": 4,
    }


async def test_caixa_repetida_em_outro_dia_conta_fusoes_uma_vez(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=2, fusoes=8)
    await _preparar(cen, ctos=2, fusoes=4, data=DIA_2)
    await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, b, f"{CAIXA}2", 4)
    await _cto(cen, a, f"{CAIXA}1", 4, DIA_2)
    await _cto(cen, b, f"{CAIXA}3", 4, DIA_2)

    assert (await _totais(cen, a))["1.1"] == 4
    assert (await _totais(cen, b))["1.1"] == 8
    assert "1.1" not in await _totais(cen, "__sem_prestador__")
    assert (await _totais(cen, None))["1.1"] == 12


async def test_trecho_repetido_em_outro_dia_conta_fusoes_uma_vez(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=2, fusoes=8)
    await _preparar(cen, ctos=2, fusoes=4, data=DIA_2)
    dias = {
        d.data: d.id
        for d in (await cen.session.execute(select(RdoDiario).where(RdoDiario.obra_id == cen.obra.id))).scalars()
    }
    for data, prestador, n in ((DIA, a, 1), (DIA, b, 2), (DIA_2, a, 1), (DIA_2, b, 3)):
        await _cto(cen, prestador, f"{CAIXA}{n}", 4, data)
        cen.session.add(
            RdoTrecho(
                workspace_id=cen.ws.id,
                rdo_diario_id=dias[data],
                secao="fusao",
                caixa=f"{CAIXA}{n}",
                quantidade=4,
                prestador_profile_id=prestador,
            )
        )
    await cen.session.commit()

    assert (await _totais(cen, a))["1.1"] == 4
    assert (await _totais(cen, b))["1.1"] == 8


async def test_recusado_sai_e_volta_no_dia_das_fotos_novas(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=2, fusoes=8)
    await _preparar(cen, ctos=2, fusoes=8, data=DIA_2)
    antiga = await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, b, f"{CAIXA}2", 4)
    await _cto(cen, b, f"{CAIXA}3", 4, DIA_2)

    async def entrar(foto: Any, fusoes: int | None) -> dict[str, Any]:
        return await garantir_elemento_mesa_e_fusoes(
            cen.session,
            cen.ws.id,
            cen.obra.id,
            f"{CAIXA}1",
            qtd_fusoes=fusoes,
            data_foto=foto.data_msg,
            foto_obj=foto,
        )

    async def fusoes_de(prestador: Any, data: str) -> float:
        r = await listar_servicos_executados_mesa(
            cen.session,
            cen.ws.id,
            cen.obra.id,
            prestador_id=str(prestador),
            data_inicio=data,
            data_fim=data,
        )
        return sum(s["total_executado"] for s in r["fusao"] if s["lpu"] == "1.1")

    async def total_do_dia(data: str, fusoes: int) -> None:
        valor = (
            await cen.session.execute(
                select(RdoValor)
                .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
                .where(
                    RdoDiario.obra_id == cen.obra.id,
                    RdoDiario.data == data,
                    RdoValor.codigo == "1.1",
                )
            )
        ).scalar_one()
        valor.quantidade = fusoes
        await cen.session.commit()

    await entrar(antiga, 4)
    assert await fusoes_de(a, DIA) == 4

    elemento = (
        await cen.session.execute(select(RdoProjetoElemento).where(RdoProjetoElemento.obra_id == cen.obra.id))
    ).scalar_one()
    await reprovar_elemento_mesa(cen.session, cen.ws.id, cen.obra.id, elemento.id, motivo="Foto ruim")
    await total_do_dia(DIA, 4)
    assert await fusoes_de(a, DIA) == 0
    assert elemento.qtd_fusoes == 4

    nova = await _cto(cen, a, f"{CAIXA}1", 0, DIA_2)
    assert (await entrar(nova, None))["liberado_de_reprovado"] is True
    await total_do_dia(DIA_2, 8)
    assert await fusoes_de(a, DIA) == 0
    assert await fusoes_de(a, DIA_2) == 4
    assert await fusoes_de(b, DIA_2) == 4


async def _dois_prestadores(cen: Cenario, **filtros: Any) -> list[dict[str, Any]]:  # noqa: F811
    r = await listar_pendencias_mesa(
        cen.session, cen.ws.id, cen.obra.id, tipo_pendencia="DOIS_PRESTADORES", **filtros
    )
    itens: list[dict[str, Any]] = r["itens"]
    return itens


async def test_dois_prestadores_no_mesmo_dia_vira_pendencia_ate_corrigir(
    cen: Cenario,  # noqa: F811
) -> None:
    a, b = await _preparar(cen, ctos=3, fusoes=12)
    await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, b, f"{CAIXA}2", 4)
    await _cto(cen, a, f"{CAIXA}3", 4)
    errada = await _cto(cen, b, f"{CAIXA}3", 4)

    assert await _totais(cen, a) == {"1.4": 1, "1.1": 4}
    assert await _totais(cen, b) == {"1.4": 1, "1.1": 4}
    assert await _totais(cen, "__sem_prestador__") == {"1.4": 1, "1.1": 4}
    assert await _totais(cen, None) == {"1.4": 3, "1.1": 12}

    (pendencia,) = await _dois_prestadores(cen)
    assert pendencia["codigo"] == f"{CAIXA}3"
    assert pendencia["status_pendencia"] == "aberta"
    assert pendencia["dias_afetados"] == [DIA]
    assert set(pendencia["prestador_ids"]) == {a, b}
    assert len(await _dois_prestadores(cen, prestador_id=str(a))) == 1
    assert await _dois_prestadores(cen, prestador_id="__sem_prestador__") == []
    assert await _dois_prestadores(cen, status="RESOLVIDAS") == []

    errada.prestador_profile_id = a
    await cen.session.commit()
    assert await _dois_prestadores(cen) == []
    assert await _totais(cen, a) == {"1.4": 2, "1.1": 8}
    assert await _totais(cen, "__sem_prestador__") == {}


async def test_dois_prestadores_com_trechos_nao_passa_producao_a_outro(
    cen: Cenario,  # noqa: F811
) -> None:
    a, b = await _preparar(cen, ctos=2, fusoes=8)
    diario = (
        await cen.session.execute(select(RdoDiario).where(RdoDiario.obra_id == cen.obra.id))
    ).scalar_one()
    await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, a, f"{CAIXA}2", 4)
    await _cto(cen, b, f"{CAIXA}2", 4)
    for n in (1, 2):
        cen.session.add(
            RdoTrecho(
                workspace_id=cen.ws.id,
                rdo_diario_id=diario.id,
                secao="fusao",
                caixa=f"{CAIXA}{n}",
                quantidade=4,
                prestador_profile_id=a,
            )
        )
    await cen.session.commit()

    assert await _totais(cen, a) == {"1.4": 1, "1.1": 4}
    assert await _totais(cen, b) == {}
    assert await _totais(cen, "__sem_prestador__") == {"1.4": 1, "1.1": 4}


async def test_prestadores_em_dias_diferentes_so_avisa(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=1, fusoes=4)
    await _cto(cen, a, f"{CAIXA}1", 4)
    await _cto(cen, b, f"{CAIXA}1", 4, DIA_2)

    (pendencia,) = await _dois_prestadores(cen)
    assert pendencia["dias_afetados"] == [DIA, DIA_2]
    assert await _totais(cen, a) == {"1.4": 1, "1.1": 4}


async def test_caixa_recusada_sai_de_dois_prestadores(cen: Cenario) -> None:  # noqa: F811
    a, b = await _preparar(cen, ctos=1, fusoes=4)
    await _cto(cen, a, f"{CAIXA}1", 4)
    foto = await _cto(cen, b, f"{CAIXA}1", 4)
    await garantir_elemento_mesa_e_fusoes(
        cen.session,
        cen.ws.id,
        cen.obra.id,
        f"{CAIXA}1",
        qtd_fusoes=4,
        data_foto=foto.data_msg,
        foto_obj=foto,
    )
    assert len(await _dois_prestadores(cen)) == 1
    elemento = (
        await cen.session.execute(
            select(RdoProjetoElemento).where(RdoProjetoElemento.obra_id == cen.obra.id)
        )
    ).scalar_one()
    await reprovar_elemento_mesa(
        cen.session, cen.ws.id, cen.obra.id, elemento.id, motivo="Foto ruim"
    )
    assert await _dois_prestadores(cen) == []
