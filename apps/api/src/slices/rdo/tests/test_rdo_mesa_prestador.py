"""Divisão da fusão por prestador na Mesa: só caixa identificada conta."""

from __future__ import annotations

from typing import Any

from src.slices.rdo.mesa_service import (
    calcular_relatorio_financeiro_mesa,
    listar_servicos_executados_mesa,
)
from src.slices.rdo.models import RdoDiario, RdoValor
from src.slices.rdo.tests.test_rdo_fotos_trecho_lote import DIA, Cenario, cen  # noqa: F401

CAIXA = "POP01-FH01-P01-L1.1-R01-C0"


async def _preparar(cen: Cenario, ctos: int, fusoes: int) -> tuple[Any, Any]:  # noqa: F811
    diario = RdoDiario(workspace_id=cen.ws.id, obra_id=cen.obra.id, data=DIA, dia=20)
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


async def _cto(cen: Cenario, prestador: Any, codigo: str | None, fusoes: int) -> None:  # noqa: F811
    await cen.foto(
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
