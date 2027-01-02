"""Link fixo e listas por data dos eventos recorrentes (8F3-VM7), com os casos vistos em produção."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.legendarios.deps import SAO_PAULO_TZ
from src.slices.legendarios.models import LegendarioEvento, LegendarioPresenca, LegendarioPresencaPessoa
from src.slices.legendarios.tests.test_legendarios_phase2_domain import _seed_ws_with_admin_and_member

API = "/api/v1/legendarios"


async def _seed(db: AsyncSession, *, aberto_agora: bool = True) -> tuple[LegendarioEvento, LegendarioPresenca, dict[str, str], dict[str, str]]:
    ws, base, _, _, admin_token, _, _, member_token = await _seed_ws_with_admin_and_member(db)
    inicio = datetime.now(SAO_PAULO_TZ) + (timedelta(0) if aberto_agora else timedelta(days=2))
    ev = LegendarioEvento(
        workspace_id=ws.id,
        base_id=base.id,
        nome="ORAÇÃO",
        slug="oracao",
        tipo="oracao",
        recorrente=True,
        recorrencia_dia_semana=(inicio.weekday() + 1) % 7,
        recorrencia_hora_inicio=inicio.strftime("%H:%M"),
        recorrencia_duracao_minutos=45,
    )
    db.add(ev)
    await db.flush()
    fixa = LegendarioPresenca(workspace_id=ws.id, base_id=base.id, evento_id=ev.id, recorrente=True, is_open=True)
    db.add(fixa)
    await db.commit()
    return ev, fixa, {"Authorization": f"Bearer {admin_token}"}, {"Authorization": f"Bearer {member_token}"}


def _lista(ev: LegendarioEvento, **extra: Any) -> LegendarioPresenca:
    return LegendarioPresenca(workspace_id=ev.workspace_id, base_id=ev.base_id, evento_id=ev.id, **extra)


@pytest.mark.asyncio
async def test_avulsa_sem_prazo_nao_toma_o_lugar_da_fixa(client: AsyncClient, db_session: AsyncSession) -> None:
    ev, fixa, admin, member = await _seed(db_session)
    avulsa = _lista(ev, is_open=True, data_inicio=datetime.now(UTC) - timedelta(days=30), observacoes="ANTIGA")
    db_session.add(avulsa)
    await db_session.commit()
    avulsa_id, fixa_id = str(avulsa.id), str(fixa.id)

    detalhe = (await client.get(f"{API}/dashboard/eventos/oracao", headers=admin)).json()
    ativa = detalhe["activePresenca"]
    assert ativa["presenca_pai_id"] == fixa_id
    assert detalhe["qrPresenca"]["id"] == fixa_id

    for rota in ("eventos", "presenca/abertas"):
        itens = (await client.get(f"{API}/dashboard/{rota}", headers=member)).json()["eventos"]
        assert [i["active_presenca_id"] for i in itens] == [ativa["id"]]

    ok = await client.post(f"{API}/dashboard/presenca/confirm", headers=member, json={"presenca_id": ativa["id"]})
    assert ok.status_code == 200
    na_avulsa = await db_session.scalar(
        select(func.count()).select_from(LegendarioPresencaPessoa).where(LegendarioPresencaPessoa.presenca_id == avulsa.id)
    )
    assert na_avulsa == 0 and avulsa_id != ativa["id"]


@pytest.mark.asyncio
async def test_fora_do_horario_avulsa_esquecida_nao_recebe_presenca(client: AsyncClient, db_session: AsyncSession) -> None:
    ev, fixa, admin, member = await _seed(db_session, aberto_agora=False)
    db_session.add(_lista(ev, is_open=True, data_inicio=datetime.now(UTC) - timedelta(days=30), observacoes="ANTIGA"))
    await db_session.commit()
    detalhe = (await client.get(f"{API}/dashboard/eventos/oracao", headers=admin)).json()
    assert detalhe["activePresenca"] is None
    assert detalhe["qrPresenca"]["id"] == str(fixa.id)
    abertas = (await client.get(f"{API}/dashboard/presenca/abertas", headers=member)).json()
    assert abertas["eventos"] == []


@pytest.mark.asyncio
async def test_avulsa_aberta_hoje_vale_fora_do_horario_fixo(client: AsyncClient, db_session: AsyncSession) -> None:
    ev, _, admin, _ = await _seed(db_session, aberto_agora=False)
    extra = _lista(ev, is_open=True, data_inicio=datetime.now(UTC), observacoes="EXTRA")
    db_session.add(extra)
    await db_session.commit()
    detalhe = (await client.get(f"{API}/dashboard/eventos/oracao", headers=admin)).json()
    assert detalhe["activePresenca"]["id"] == str(extra.id)


@pytest.mark.asyncio
async def test_dois_links_fixos_abrem_a_mesma_lista(client: AsyncClient, db_session: AsyncSession) -> None:
    ev, fixa, _, member = await _seed(db_session)
    outra = _lista(ev, recorrente=True, is_open=True)
    db_session.add(outra)
    await db_session.commit()
    abertas = [
        (await client.get(f"{API}/presenca/confirmacao/{p}", headers=member)).json()["presenca"]
        for p in (fixa.id, outra.id)
    ]
    assert abertas[0] == abertas[1]


@pytest.mark.asyncio
async def test_nao_cria_segundo_link_fixo_nem_muda_a_duracao(client: AsyncClient, db_session: AsyncSession) -> None:
    ev, _, admin, _ = await _seed(db_session)
    res = await client.post(
        f"{API}/dashboard/presenca/store", headers=admin, json={"evento_id": str(ev.id), "recorrente": True, "expiracao": 120}
    )
    assert res.status_code == 422
    await db_session.refresh(ev)
    assert ev.recorrencia_duracao_minutos == 45


@pytest.mark.asyncio
async def test_data_preparada_antes_abre_no_horario(client: AsyncClient, db_session: AsyncSession) -> None:
    _, fixa, admin, member = await _seed(db_session)
    hoje = datetime.now(SAO_PAULO_TZ).strftime("%d/%m/%Y")
    gerada = await client.post(
        f"{API}/dashboard/presenca/{fixa.id}/gerar-data", headers=admin, json={"data_referencia": hoje, "abrir_agora": False}
    )
    assert gerada.status_code in (200, 201)
    info = (await client.get(f"{API}/presenca/confirmacao/{fixa.id}", headers=member)).json()
    assert info["state"] == "ready"
    assert info["presenca"] == gerada.json()["occurrence_id"]


@pytest.mark.asyncio
async def test_evento_recorrente_tem_um_link_e_um_qr_so(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    ev, fixa, admin, member = await _seed(db_session, aberto_agora=False)
    fixa.created_at = datetime.now(UTC) - timedelta(days=60)
    outra = _lista(ev, recorrente=True, is_open=True)
    db_session.add(outra)
    await db_session.flush()
    agora = datetime.now(UTC)
    encontro = _lista(
        ev,
        presenca_pai_id=outra.id,
        data_referencia=datetime.now(SAO_PAULO_TZ).date(),
        is_open=True,
        data_inicio=agora,
        data_fim=agora + timedelta(hours=1),
    )
    db_session.add(encontro)
    await db_session.commit()
    unico = f"/presenca/confirmacao/{fixa.id}"

    detalhe = (await client.get(f"{API}/dashboard/eventos/oracao", headers=admin)).json()
    assert detalhe["qrPresenca"]["id"] == str(fixa.id)
    assert [p["id"] for p in detalhe["presencas"] if p["recorrente"]] == [str(fixa.id)]

    cartazes: list[str] = []

    def _cartaz(**kwargs: Any) -> bytes:
        cartazes.append(kwargs["confirm_url"])
        return b"%PDF-"

    monkeypatch.setattr("src.slices.legendarios.router.generate_qrcode_poster_pdf", _cartaz)
    for ref in (fixa.id, outra.id, encontro.id):
        qr = (await client.get(f"{API}/presenca/qrcode/{ref}", headers=admin)).json()
        assert qr["confirmUrl"].endswith(unico)
        assert qr["presenca"]["effective_id"] == str(encontro.id)
        assert (await client.get(f"{API}/presenca/qrcode/{ref}/pdf", headers=admin)).status_code == 200
    assert len(cartazes) == 3 and all(u.endswith(unico) for u in cartazes)

    # O link único abre o encontro criado pela duplicata, e o link antigo dela continua valendo.
    for ref in (fixa.id, outra.id):
        info = (await client.get(f"{API}/presenca/confirmacao/{ref}", headers=member)).json()
        assert info["presenca"] == str(encontro.id)


@pytest.mark.asyncio
async def test_pausar_e_ativar_valem_para_o_evento_inteiro(client: AsyncClient, db_session: AsyncSession) -> None:
    ev, fixa, admin, member = await _seed(db_session)
    outra = _lista(ev, recorrente=True, is_open=True)
    db_session.add(outra)
    await db_session.commit()

    async def estados() -> set[str]:
        return {
            (await client.get(f"{API}/presenca/confirmacao/{p}", headers=member)).json()["state"]
            for p in (fixa.id, outra.id)
        }

    agenda = {
        "recorrencia_dia_semana": ev.recorrencia_dia_semana,
        "recorrencia_hora_inicio": ev.recorrencia_hora_inicio,
        "expiracao": 45,
    }
    url = f"{API}/dashboard/presenca/{fixa.id}/recorrencia"
    assert (await client.put(url, headers=admin, json={**agenda, "status": False})).status_code == 200
    assert await estados() == {"expired"}
    assert (await client.put(url, headers=admin, json={**agenda, "status": True})).status_code == 200
    assert await estados() == {"ready"}
