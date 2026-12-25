from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.rdo.models import RdoDiario, RdoEvidencia, RdoLoteCabo, RdoTipoCabo, RdoTrecho, RdoValor
from src.slices.rdo.tests.test_rdo_wave4_fotos_mesa_pdfs_prestador_mcp import (
    _login_headers,
    _make_jpeg_bytes,
    _seed_wave4_env,
)
from src.slices.workspaces.models import Workspace

DIA = "2026-12-20"


class Cenario:
    def __init__(self, client: AsyncClient, session: AsyncSession, env: dict[str, Any], headers: dict[str, str]):
        self.client, self.session, self.env, self.headers = client, session, env, headers
        self.ws, self.obra = env["ws"], env["obra"]

    async def tipo(self, nome: str, categoria: str = "cabo") -> RdoTipoCabo:
        item = RdoTipoCabo(workspace_id=self.ws.id, nome=nome, categoria=categoria, ativo=True)
        self.session.add(item)
        await self.session.commit()
        return item

    async def bobina(self, lote: str, tipo: RdoTipoCabo | None) -> RdoLoteCabo:
        item = RdoLoteCabo(
            workspace_id=self.ws.id, lote=lote, tipo_cabo_id=tipo.id if tipo else None, ativo=True
        )
        self.session.add(item)
        await self.session.commit()
        return item

    async def foto(self, **campos: Any) -> RdoEvidencia:
        base: dict[str, Any] = {
            "workspace_id": self.ws.id,
            "obra_id": self.obra.id,
            "arquivo_nome": "f.jpg",
            "arquivo_path_legado": "f.jpg",
            "hash_md5": uuid.uuid4().hex,
            "data_msg": DIA,
            "secao": "lancamento",
            "prestador_profile_id": self.env["prof_a"].id,
        }
        ev = RdoEvidencia(**{**base, **campos})
        self.session.add(ev)
        await self.session.commit()
        return ev

    async def salvar(self, ev: RdoEvidencia, status: int = 200, **payload: Any) -> dict[str, Any]:
        resp = await self.client.put(
            f"/api/v1/rdo/evidencias/{ev.id}", json=payload, headers=self.headers
        )
        assert resp.status_code == status, resp.text
        data: dict[str, Any] = resp.json()
        return data

    async def trechos(self, data: str = DIA) -> list[RdoTrecho]:
        return list(
            (
                await self.session.execute(
                    select(RdoTrecho)
                    .join(RdoDiario, RdoDiario.id == RdoTrecho.rdo_diario_id)
                    .where(RdoDiario.obra_id == self.obra.id, RdoDiario.data == data)
                    .order_by(RdoTrecho.ordem_item)
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        )

    async def criar_trechos(self, *linhas: dict[str, Any]) -> None:
        resp = await self.client.put(
            f"/api/v1/rdo/obras/{self.obra.id}/diarios/{DIA}",
            json={
                "trechos": [
                    {"secao": "lancamento", "ordem_item": i + 1, **linha} for i, linha in enumerate(linhas)
                ]
            },
            headers=self.headers,
        )
        assert resp.status_code == 200, resp.text


@pytest.fixture
async def cen(
    client: AsyncClient, db_session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Cenario:
    env = await _seed_wave4_env(db_session, tmp_path, monkeypatch)
    return Cenario(client, db_session, env, await _login_headers(client, "oper-w4", "OperW4!123"))


async def test_maior_vira_inicial_menor_final_e_recalcula_o_dia(cen: Cenario) -> None:
    fo12 = await cen.tipo("12 FO")
    bobina = await cen.bobina("L-100", fo12)
    a, b, c = [await cen.foto() for _ in range(3)]

    item = await cen.salvar(a, lote="l-100", metro=3500)
    assert (item["lote"], item["elemento"], item["tipo_cabo_nome"]) == ("L-100", "Bobina 12 FO", "12 FO")
    assert item["lote_cabo_id"] == str(bobina.id)
    [trecho] = await cen.trechos()
    # Uma só metragem não pode medir cabo lançado.
    assert (trecho.metro_inicio, trecho.quantidade, trecho.bobina) == (3500, 0, "12 FO")
    assert trecho.prestador_profile_id == cen.env["prof_a"].id

    # Corrigir a única metragem também não gera cabo.
    await cen.salvar(a, metro=3600)
    assert (await cen.trechos())[0].quantidade == 0

    await cen.salvar(b, lote="L-100", metro=3000)
    item = await cen.salvar(c, lote="L-100", metro=3200)
    [trecho] = await cen.trechos()
    assert (trecho.metro_inicio, trecho.metro_fim, trecho.quantidade) == (3600, 3000, 600)
    assert (item["lote_metro_inicio"], item["lote_metro_fim"], item["avisos"]) == (3600, 3000, [])
    servico = await cen.session.scalar(select(RdoValor.quantidade).where(RdoValor.codigo == "3.1"))
    assert servico == 600


async def test_foto_sobrescreve_valor_digitado_e_preserva_o_resto(cen: Cenario) -> None:
    await cen.bobina("L-1", await cen.tipo("12 FO"))
    await cen.criar_trechos(
        {"lote": "L-1", "metro_inicio": 900, "metro_fim": 100, "cx_de": "CTO-1", "quantidade": 800},
        {"lote": "OUTRO", "metro_inicio": 50, "metro_fim": 10, "quantidade": 40},
    )
    await cen.foto(lote="L-1", metro=200)
    await cen.salvar(await cen.foto(), lote="L-1", metro=1000)
    alvo, outro = await cen.trechos()
    assert (alvo.metro_inicio, alvo.metro_fim, alvo.quantidade, alvo.cx_de) == (1000, 200, 800, "CTO-1")
    assert (outro.metro_inicio, outro.metro_fim, outro.quantidade) == (50, 10, 40)


async def test_uma_metragem_atualiza_so_a_inicial_de_trecho_existente(cen: Cenario) -> None:
    await cen.criar_trechos({"lote": "L-1", "metro_inicio": 900, "metro_fim": 100, "quantidade": 800})
    await cen.salvar(await cen.foto(), lote="L-1", metro=1000)
    [t] = await cen.trechos()
    assert (t.metro_inicio, t.metro_fim, t.quantidade) == (1000, 100, 900)


async def test_oculta_e_excluida_saem_da_conta_e_trecho_sem_fotos_permanece(cen: Cenario) -> None:
    evs = [await cen.foto(lote="L-1", metro=m) for m in (1000, 800, 500)]
    await cen.salvar(evs[0], incluir_relatorio=True)
    assert (await cen.trechos())[0].quantidade == 500
    await cen.salvar(evs[0], incluir_relatorio=False)
    [t] = await cen.trechos()
    assert (t.metro_inicio, t.metro_fim) == (800, 500)

    resp = await cen.client.post(
        f"/api/v1/rdo/obras/{cen.obra.id}/fotos/lote",
        json={"ids": [str(evs[1].id), str(evs[2].id)], "excluida": True},
        headers=cen.headers,
    )
    assert resp.status_code == 200, resp.text
    [t] = await cen.trechos()
    assert (t.metro_inicio, t.metro_fim) == (800, 500)


async def test_lote_repetido_no_dia_avisa_e_nao_altera(cen: Cenario) -> None:
    await cen.criar_trechos(
        {"lote": "L-1", "metro_inicio": 900, "metro_fim": 700, "quantidade": 200},
        {"lote": "L-1", "metro_inicio": 700, "metro_fim": 600, "quantidade": 100},
    )
    item = await cen.salvar(await cen.foto(), lote="L-1", metro=5000)
    assert len(item["avisos"]) == 1 and "L-1" in item["avisos"][0]
    assert [t.metro_inicio for t in await cen.trechos()] == [900, 700]


async def test_trocar_lote_e_data_recalcula_origem_e_destino(cen: Cenario) -> None:
    for m in (1000, 800):
        await cen.foto(lote="A", metro=m)
    movel = await cen.foto(lote="A", metro=500)
    await cen.salvar(movel, metro=500)
    await cen.salvar(movel, lote="B")
    por_lote = {t.lote: t for t in await cen.trechos()}
    assert (por_lote["A"].metro_fim, por_lote["B"].metro_inicio) == (800, 500)

    await cen.salvar(movel, lote="A")
    assert {t.lote: t.metro_fim for t in await cen.trechos()}["A"] == 500
    await cen.salvar(movel, data_msg="2026-12-21")
    assert {t.lote: t.metro_fim for t in await cen.trechos()}["A"] == 800
    [destino] = await cen.trechos("2026-12-21")
    assert (destino.lote, destino.metro_inicio) == ("A", 500)


async def test_tipo_de_cabo_travado_e_bobina_sem_tipo_completada(cen: Cenario) -> None:
    fo12, fo36 = await cen.tipo("12 FO"), await cen.tipo("36 FO")
    await cen.bobina("COM", fo12)
    sem = await cen.bobina("SEM", None)
    outra = await cen.foto(lote="SEM")
    ev = await cen.foto()
    erro = await cen.salvar(ev, status=409, lote="COM", tipo_cabo_id=str(fo36.id))
    assert "CADASTROS" in str(erro)

    item = await cen.salvar(ev, lote="SEM", tipo_cabo_id=str(fo36.id))
    assert item["elemento"] == "Bobina 36 FO"
    await cen.session.refresh(sem)
    await cen.session.refresh(outra)
    assert sem.tipo_cabo_id == fo36.id
    assert (outra.elemento, outra.lote_cabo_id) == ("Bobina 36 FO", sem.id)


async def test_lote_novo_e_cadastrado_mas_desconhecido_e_reserva_nao(cen: Cenario) -> None:
    cord = await cen.tipo("Cordoalha", "cordoalha")
    item = await cen.salvar(await cen.foto(), lote="NOVO", tipo_cabo_id=str(cord.id), metro=10)
    assert item["elemento"] == "Cordoalha"
    await cen.salvar(await cen.foto(), lote="DESCONHECIDO", metro=20)
    await cen.salvar(await cen.foto(), lote=None, elemento="Reserva Técnica", metro=30)
    lotes = (await cen.session.execute(select(RdoLoteCabo.lote))).scalars().all()
    assert lotes == ["NOVO"]
    assert [t.lote for t in await cen.trechos()] == ["NOVO"]


async def test_corrigir_bobina_no_cadastro_atualiza_fotos_e_trechos(cen: Cenario) -> None:
    fo12, fo36 = await cen.tipo("12 FO"), await cen.tipo("36 FO")
    bobina = await cen.bobina("ERRADO", fo12)
    ev = await cen.foto()
    await cen.salvar(ev, lote="ERRADO", metro=100)
    fusao = await cen.foto(secao="fusao", elemento="CTO - Panorâmica / Poste", lote="ERRADO")
    resp = await cen.client.put(
        f"/api/v1/rdo/cadastros/lotes-cabo/{bobina.id}",
        json={"lote": "CERTO", "tipo_cabo_id": str(fo36.id)},
        headers=await _login_headers(cen.client, "admin-w4", "AdminW4!123"),
    )
    assert resp.status_code == 200, resp.text
    [t] = await cen.trechos()
    await cen.session.refresh(ev)
    await cen.session.refresh(fusao)
    assert (ev.lote, ev.elemento) == ("CERTO", "Bobina 36 FO")
    assert (t.lote, t.bobina) == ("CERTO", "36 FO")
    assert fusao.lote == "ERRADO"


async def test_fusao_nao_gera_trecho_de_cabo_e_grava_dbm(cen: Cenario) -> None:
    item = await cen.salvar(
        await cen.foto(), secao="fusao", elemento="CTO - Medição (Power Meter)", nome_elemento="CTO-01", metro=18.5
    )
    assert (item["metro"], item["lote_cabo_id"]) == (-18.5, None)
    assert [t for t in await cen.trechos() if t.secao == "lancamento"] == []


async def test_prestador_nao_altera_trecho_e_bobina_e_isolada_por_workspace(cen: Cenario) -> None:
    outro = Workspace(id=uuid.uuid4(), name="Outro", slug="outro", owner_id=cen.env["admin"].id)
    cen.session.add(outro)
    await cen.session.flush()
    alheio = RdoTipoCabo(workspace_id=outro.id, nome="72 FO", categoria="cabo", ativo=True)
    cen.session.add(alheio)
    await cen.session.commit()
    await cen.salvar(await cen.foto(), status=404, lote="X", tipo_cabo_id=str(alheio.id))

    prest = await _login_headers(cen.client, "presta-w4", "PrestA!123")
    resp = await cen.client.post(
        "/api/v1/rdo/prestador/evidencias/upload",
        files={"file": ("a.jpg", _make_jpeg_bytes(), "image/jpeg")},
        data={"obra_id": str(cen.obra.id), "secao": "lancamento", "lote": "L-9", "metro": "700", "data_msg": DIA},
        headers=prest,
    )
    assert resp.status_code == 201, resp.text
    assert await cen.trechos() == []


async def test_diario_entrega_tipo_de_cabo_e_metragens_do_lote(cen: Cenario) -> None:
    await cen.bobina("L-1", await cen.tipo("12 FO"))
    for m in (300, 100):
        await cen.foto(lote="L-1", metro=m)
    resp = await cen.client.get(f"/api/v1/rdo/obras/{cen.obra.id}/diarios/{DIA}", headers=cen.headers)
    assert resp.status_code == 200, resp.text
    ev = resp.json()["evidencias_lancamento"][0]
    assert (ev["tipo_cabo_nome"], ev["lote_metro_inicio"], ev["lote_metro_fim"]) == ("12 FO", 300, 100)
    lista = await cen.client.get(f"/api/v1/rdo/obras/{cen.obra.id}/fotos", headers=cen.headers)
    assert lista.json()["itens"][0]["lote_metro_inicio"] == 300
