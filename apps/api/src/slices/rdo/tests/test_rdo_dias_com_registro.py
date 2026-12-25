from __future__ import annotations

import uuid

from src.slices.rdo.models import RdoDiario, RdoTrecho
from src.slices.rdo.tests.test_rdo_fotos_trecho_lote import Cenario, cen

__all__ = ["cen"]


async def test_dias_com_registro(cen: Cenario) -> None:  # noqa: F811
    async def dias() -> set[str]:
        resp = await cen.client.get(
            f"/api/v1/rdo/obras/{cen.obra.id}/dias-com-registro", headers=cen.headers
        )
        assert resp.status_code == 200, resp.text
        return set(resp.json()["datas"])

    antes = await dias()

    async def diario(data: str, **campos: object) -> RdoDiario:
        item = RdoDiario(
            workspace_id=cen.ws.id, obra_id=cen.obra.id, data=data, dia=int(data[-2:]), **campos
        )
        cen.session.add(item)
        await cen.session.commit()
        return item

    await diario("2027-02-01")  # cadastro vazio
    await diario("2027-02-02", sem_producao=True)
    com_trecho = await diario("2027-02-03")
    cen.session.add(
        RdoTrecho(
            workspace_id=cen.ws.id,
            rdo_diario_id=com_trecho.id,
            secao="lancamento",
            ordem_item=1,
            quantidade=10,
        )
    )
    await cen.foto(data_msg="2027-02-04")  # foto sem RDO salvo
    await cen.foto(data_msg="2027-02-05", excluida=True)

    assert await dias() - antes == {"2027-02-02", "2027-02-03", "2027-02-04"}


async def test_dias_com_registro_obra_inexistente(cen: Cenario) -> None:  # noqa: F811
    resp = await cen.client.get(
        f"/api/v1/rdo/obras/{uuid.uuid4()}/dias-com-registro", headers=cen.headers
    )
    assert resp.status_code == 404
