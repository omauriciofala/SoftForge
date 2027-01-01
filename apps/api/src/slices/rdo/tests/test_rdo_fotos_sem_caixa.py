"""Galeria de fotos: filtro Sem caixa, período, lixeira e paginação."""

from __future__ import annotations

from typing import Any

from src.slices.rdo.tests.test_rdo_fotos_trecho_lote import Cenario, cen  # noqa: F401

CTO = {"secao": "fusao", "elemento": "CTO - Panorâmica / Poste"}


async def _listar(cen: Cenario, **params: Any) -> dict[str, Any]:  # noqa: F811
    resp = await cen.client.get(
        f"/api/v1/rdo/obras/{cen.obra.id}/fotos", params=params, headers=cen.headers
    )
    assert resp.status_code == 200, resp.text
    data: dict[str, Any] = resp.json()
    return data


async def test_sem_caixa_lista_e_conta_por_prestador(cen: Cenario) -> None:  # noqa: F811
    a, b = str(cen.env["prof_a"].id), str(cen.env["prof_b"].id)
    falta_a = await cen.foto(**CTO)
    falta_b = await cen.foto(secao="fusao", elemento=None, prestador_profile_id=cen.env["prof_b"].id)
    await cen.foto(**CTO, nome_elemento="POP01-FH01-P01-L1.1-R01-C01")
    await cen.foto(**CTO, incluir_relatorio=False)
    await cen.foto(**CTO, excluida=True)
    await cen.foto(secao="fusao", elemento="DIO - Distribuidor Interno Óptico")
    await cen.foto(secao="lancamento", elemento="Bobina 12 FO")

    lista = await _listar(cen, sem_caixa=True)
    assert {i["id"] for i in lista["itens"]} == {str(falta_a.id), str(falta_b.id)}
    assert lista["total_filtrado"] == lista["total_sem_caixa"] == 2
    assert lista["sem_caixa_por_prestador"] == {a: 1, b: 1}

    so_b = await _listar(cen, sem_caixa=True, prestador_id=b)
    assert [i["id"] for i in so_b["itens"]] == [str(falta_b.id)]
    # A contagem é da obra toda, para o botão não mudar com o filtro.
    assert so_b["total_sem_caixa"] == 2

    await cen.salvar(falta_a, nome_elemento="POP01-FH01-P01-L1.1-R01-C02")
    assert (await _listar(cen))["sem_caixa_por_prestador"] == {b: 1}


async def test_periodo_lixeira_e_paginacao(cen: Cenario) -> None:  # noqa: F811
    dias = ["2026-12-01", "2026-12-02", "2026-12-03"]
    fotos = [await cen.foto(data_msg=dia) for dia in dias]
    apagada = await cen.foto(data_msg=dias[1], excluida=True)

    meio = await _listar(cen, data_inicio=dias[1], data_fim=dias[1])
    assert [i["id"] for i in meio["itens"]] == [str(fotos[1].id)]
    lixeira = await _listar(cen, lixeira=True)
    assert [i["id"] for i in lixeira["itens"]] == [str(apagada.id)]
    pagina_2 = await _listar(cen, limit=2, offset=2)
    assert (pagina_2["total_filtrado"], [i["id"] for i in pagina_2["itens"]]) == (3, [str(fotos[0].id)])
