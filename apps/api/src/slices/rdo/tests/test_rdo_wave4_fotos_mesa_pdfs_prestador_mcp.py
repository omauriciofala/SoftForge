from __future__ import annotations

import json
import uuid
from io import BytesIO
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.rdo.mcp import SLICE_MCP_META, TOOLS_DEFINITIONS, execute_slice_tool
from src.slices.rdo.mesa_service import calcular_relatorio_financeiro_mesa
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoObra,
    RdoPessoaObra,
    RdoPessoaObraGrupo,
    RdoProjetoElemento,
    RdoServicoGrade,
    RdoTrecho,
    RdoUserProfile,
    RdoValor,
)
from src.slices.storage.models import StorageFileModuleLink
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppInstance, WhatsAppMessage
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


def _make_jpeg_bytes(color: tuple[int, int, int] = (40, 120, 210), size: tuple[int, int] = (640, 480)) -> bytes:
    img = PILImage.new("RGB", size, color=color)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


async def _login_headers(client: AsyncClient, identifier: str, password: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _seed_wave4_env(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, object]:
    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "uploads"))

    admin_user = User(
        id=uuid.uuid4(),
        email="admin-w4@redepronta.com",
        hashed_password=get_password_hash("AdminW4!123"),
        full_name="ADMIN ONDA 4",
        is_active=True,
        is_superuser=False,
    )
    oper_user = User(
        id=uuid.uuid4(),
        email="oper-w4@redepronta.com",
        hashed_password=get_password_hash("OperW4!123"),
        full_name="OPERADOR ONDA 4",
        is_active=True,
        is_superuser=False,
    )
    prest_a_user = User(
        id=uuid.uuid4(),
        email="presta-w4@prestador.redepronta.com",
        hashed_password=get_password_hash("PrestA!123"),
        full_name="PRESTADOR ALFA",
        is_active=True,
        is_superuser=False,
    )
    prest_b_user = User(
        id=uuid.uuid4(),
        email="prestb-w4@prestador.redepronta.com",
        hashed_password=get_password_hash("PrestB!123"),
        full_name="PRESTADOR BETA",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([admin_user, oper_user, prest_a_user, prest_b_user])
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta",
        slug="rdp",
        owner_id=admin_user.id,
    )
    db_session.add(ws)
    await db_session.flush()

    # Admin e Operador são membros do workspace; Prestadores A e B são estritamente Zero-Member
    db_session.add_all(
        [
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=admin_user.id,
                role=WorkspaceRole.OWNER,
                allowed_modules=["rdo"],
            ),
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=oper_user.id,
                role=WorkspaceRole.MEMBER,
                allowed_modules=["rdo"],
            ),
        ]
    )

    prof_admin = RdoUserProfile(
        workspace_id=ws.id,
        user_id=admin_user.id,
        perfil="admin",
        login_alias="admin-w4",
        apelido_rdo="ADMIN W4",
        ativo=True,
    )
    prof_oper = RdoUserProfile(
        workspace_id=ws.id,
        user_id=oper_user.id,
        perfil="operador",
        login_alias="oper-w4",
        apelido_rdo="OPERADOR W4",
        ativo=True,
    )
    prof_a = RdoUserProfile(
        workspace_id=ws.id,
        user_id=prest_a_user.id,
        perfil="prestador",
        login_alias="presta-w4",
        apelido_rdo="EQUIPE ALFA",
        preco_cto=150.0,
        preco_sp=220.0,
        preco_lr=280.0,
        preco_fusao=15.0,
        preco_metro_lancamento=2.5,
        ativo=True,
    )
    prof_b = RdoUserProfile(
        workspace_id=ws.id,
        user_id=prest_b_user.id,
        perfil="prestador",
        login_alias="prestb-w4",
        apelido_rdo="EQUIPE BETA",
        preco_cto=140.0,
        preco_sp=None,  # Sem preço para testar aviso
        preco_lr=260.0,
        preco_fusao=12.0,
        preco_metro_lancamento=2.0,
        ativo=True,
    )
    db_session.add_all([prof_admin, prof_oper, prof_a, prof_b])
    await db_session.flush()

    obra = RdoObra(
        workspace_id=ws.id,
        nome="(BNDES) Parauapebas - PA",
        codigo_projeto="BNDES-PBB-04",
        eps="REDE PRONTA",
        codigo_deposito="DEP-PBB",
        ticket_padrao="TCK-400",
        ativa=True,
    )
    db_session.add(obra)
    await db_session.flush()

    db_session.add_all(
        [
            RdoPessoaObra(workspace_id=ws.id, obra_id=obra.id, profile_id=prof_a.id),
            RdoPessoaObra(workspace_id=ws.id, obra_id=obra.id, profile_id=prof_b.id),
            RdoServicoGrade(
                workspace_id=ws.id,
                tipo="lancamento",
                ordem=1,
                excel_row=11,
                col_qtd="K",
                lpu="3.1",
                descricao="LANÇAMENTO CABO ÓPTICO SM AÉREO",
                unidade="M",
            ),
            RdoServicoGrade(
                workspace_id=ws.id,
                tipo="fusao",
                ordem=1,
                excel_row=17,
                col_qtd="AI",
                lpu="1.1",
                descricao="EMENDA DE FIBRA ÓPTICA POR FUSÃO",
                unidade="UND",
            ),
            RdoServicoGrade(
                workspace_id=ws.id,
                tipo="fusao",
                ordem=2,
                excel_row=12,
                col_qtd="AI",
                lpu="1.2",
                descricao="INSTALAÇÃO DE CAIXA DE EMENDA ÓPTICA (CEO)",
                unidade="UND",
            ),
            RdoServicoGrade(
                workspace_id=ws.id,
                tipo="fusao",
                ordem=3,
                excel_row=13,
                col_qtd="AI",
                lpu="1.4",
                descricao="INSTALAÇÃO DE CAIXA CTO",
                unidade="UND",
            ),
            RdoServicoGrade(
                workspace_id=ws.id,
                tipo="fusao",
                ordem=4,
                excel_row=14,
                col_qtd="AI",
                lpu="9.9",
                descricao="SERVIÇO SEM TARIFA CADASTRADA",
                unidade="UND",
            ),
        ]
    )
    await db_session.commit()

    return {
        "ws": ws,
        "obra": obra,
        "admin": admin_user,
        "oper": oper_user,
        "prest_a": prest_a_user,
        "prest_b": prest_b_user,
        "prof_a": prof_a,
        "prof_b": prof_b,
    }


@pytest.mark.asyncio
async def test_wave4_mesa_data_corte_reprovacao_v1_0_59_e_lote(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida integralmente a regra v1.0.59: reprovar -> sai do KPI/RDO -> bloquear <= data_corte (400 individual/lote) -> foto > data_corte libera mantendo antiga oculta."""
    env = await _seed_wave4_env(db_session, tmp_path, monkeypatch)
    obra: RdoObra = env["obra"]  # type: ignore[assignment]
    prof_a: RdoUserProfile = env["prof_a"]  # type: ignore[assignment]
    headers_oper = await _login_headers(client, "oper-w4", "OperW4!123")

    # 1. Importar em lote (CODIGO;FUSOES e TAB) + validar agrupador CEO
    resp_lote = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/lote",
        headers=headers_oper,
        json={
            "texto": "POP01-FH01-P01-L1.1-R01-C01;12\nPOP01-FH01-SP01/LR01\t24",
            "tipo": "CTO",
            "ignorar_duplicados": True,
        },
    )
    assert resp_lote.status_code == 201, resp_lote.text
    assert resp_lote.json()["total_inseridos"] == 2

    # Atualizar o segundo para CEOSP para testar filtro CEO agrupador
    lista_ini = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos",
        headers=headers_oper,
    )
    assert lista_ini.status_code == 200
    itens_ini = {it["codigo"]: it for it in lista_ini.json()["itens"]}
    cto_id = itens_ini["POP01-FH01-P01-L1.1-R01-C01"]["id"]
    sp_id = itens_ini["POP01-FH01-SP01/LR01"]["id"]

    resp_upd_sp = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{sp_id}",
        headers=headers_oper,
        json={"tipo": "CEOSP"},
    )
    assert resp_upd_sp.status_code == 200
    assert resp_upd_sp.json()["tipo"] == "CEOSP"

    # Filtro tipo=CEO deve incluir CEOSP
    resp_ceo_flt = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos?tipo=CEO",
        headers=headers_oper,
    )
    assert resp_ceo_flt.status_code == 200
    assert [it["codigo"] for it in resp_ceo_flt.json()["itens"]] == ["POP01-FH01-SP01/LR01"]

    # 2. Upload de foto em 2026-04-10 para a CTO (deduplicação SHA-256 + link rdo/evidencias)
    img_bytes_1 = _make_jpeg_bytes((10, 90, 180))
    resp_up1 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers_oper,
        files={"file": ("cto01_dia10.jpg", img_bytes_1, "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-04-10",
            "elemento": "CTO - Identificação da Caixa",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C01",
            "prestador_profile_id": str(prof_a.id),
            "legenda": "CTO instalada",
        },
    )
    assert resp_up1.status_code == 201, resp_up1.text
    foto1_data = resp_up1.json()
    foto1_id = foto1_data["id"]
    assert foto1_data["stored_file_code"] is not None
    assert foto1_data["stored_file_code"].startswith("ARQ-")
    assert foto1_data["qtd_fusoes"] == 12

    # Conferir StorageFileModuleLink unificado em Tickets > Obras & RDO (/tkt/obras)
    links = (
        await db_session.execute(
            select(StorageFileModuleLink).where(
                StorageFileModuleLink.module_key == "tickets",
                StorageFileModuleLink.context_group == "obras",
            )
        )
    ).scalars().all()
    assert len(links) >= 1
    assert any(lk.target_route == "/tkt/obras" for lk in links)

    # Verificar que a CTO entrou no KPI total_fusoes == 12 e no RDO 2026-04-10 (serviço 1.1 == 12)
    mesa_antes = (
        await client.get(f"/api/v1/rdo/obras/{obra.id}/mesa/elementos", headers=headers_oper)
    ).json()
    assert mesa_antes["resumo"]["total_fusoes"] == 12
    cto_antes = next(it for it in mesa_antes["itens"] if it["id"] == cto_id)
    assert cto_antes["status"] == "conciliado"
    assert cto_antes["qtd_fusoes"] == 12
    assert cto_antes["qtd_fusoes_executadas"] == 12

    diario_10 = (
        await client.get(f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10", headers=headers_oper)
    ).json()
    assert diario_10["resumo"]["total_fusoes"] == 12.0

    # 3. Reprovar elemento na MESA
    resp_rep = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{cto_id}/reprovar",
        headers=headers_oper,
        json={"motivo": "Foto tremida e sem identificação visível", "tipo_pendencia": "RECUSADO"},
    )
    assert resp_rep.status_code == 200, resp_rep.text
    rep_body = resp_rep.json()
    assert rep_body["status"] == "reprovado"
    assert rep_body["data_corte_reprovacao"] == "2026-04-10"
    assert rep_body["qtd_fusoes"] == 12  # preservado!
    assert rep_body["fotos_ocultadas"] == 1

    # Verificar que saiu do KPI total_fusoes (0), preservou qtd_fusoes (12), saiu do RDO e aparece em pendências ABERTAS
    mesa_rep = (
        await client.get(f"/api/v1/rdo/obras/{obra.id}/mesa/elementos", headers=headers_oper)
    ).json()
    assert mesa_rep["resumo"]["total_fusoes"] == 0
    cto_rep = next(it for it in mesa_rep["itens"] if it["id"] == cto_id)
    assert cto_rep["status"] == "reprovado"
    assert cto_rep["qtd_fusoes"] == 12
    assert cto_rep["qtd_fusoes_executadas"] == 0
    assert cto_rep["total_fotos_ativas"] == 0

    diario_10_pos = (
        await client.get(f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10", headers=headers_oper)
    ).json()
    assert diario_10_pos["resumo"]["total_fusoes"] == 0.0

    pend_abertas = (
        await client.get(
            f"/api/v1/rdo/obras/{obra.id}/mesa/pendencias?status=ABERTAS",
            headers=headers_oper,
        )
    ).json()
    assert pend_abertas["resumo"]["total_abertas"] == 1
    assert pend_abertas["itens"][0]["codigo"] == "POP01-FH01-P01-L1.1-R01-C01"

    # Exportar pendentes .txt inclui elemento reprovado
    resp_txt = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/exportar-pendentes",
        headers=headers_oper,
    )
    assert resp_txt.status_code == 200
    assert "POP01-FH01-P01-L1.1-R01-C01" in resp_txt.text
    assert "Foto tremida" in resp_txt.text

    # 4. Tentar re-incluir foto antiga (<= data_corte) individual -> HTTP 400
    resp_inc_ind = await client.put(
        f"/api/v1/rdo/evidencias/{foto1_id}",
        headers=headers_oper,
        json={"incluir_relatorio": True},
    )
    assert resp_inc_ind.status_code == 400, resp_inc_ind.text

    # 5. Tentar re-incluir foto antiga (<= data_corte) em lote -> HTTP 400
    resp_inc_lote = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/lote",
        headers=headers_oper,
        json={"ids": [foto1_id], "incluir_relatorio": True},
    )
    assert resp_inc_lote.status_code == 400, resp_inc_lote.text

    # 6. Tentar subir nova foto com data <= data_corte (2026-04-10) -> HTTP 400
    resp_up_bloq = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers_oper,
        files={"file": ("cto01_mesmodia.jpg", _make_jpeg_bytes((20, 20, 20)), "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-04-10",
            "elemento": "CTO - Identificação da Caixa",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C01",
            "prestador_profile_id": str(prof_a.id),
        },
    )
    assert resp_up_bloq.status_code == 400, resp_up_bloq.text

    # 7. Subir nova foto ativa com data > data_corte (2026-04-11) -> libera para conciliado mantendo foto antiga oculta!
    resp_up2 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers_oper,
        files={"file": ("cto01_corrigida_dia11.jpg", _make_jpeg_bytes((30, 180, 90)), "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-04-11",
            "elemento": "CTO - Identificação da Caixa",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C01",
            "prestador_profile_id": str(prof_a.id),
            "legenda": "CTO refeita e nítida",
        },
    )
    assert resp_up2.status_code == 201, resp_up2.text
    assert resp_up2.json()["liberado_de_reprovado"] is True

    # Verificar que elemento voltou a conciliado, KPI == 12, foto antiga continua oculta e pendência foi resolvida
    mesa_lib = (
        await client.get(f"/api/v1/rdo/obras/{obra.id}/mesa/elementos", headers=headers_oper)
    ).json()
    assert mesa_lib["resumo"]["total_fusoes"] == 12
    cto_lib = next(it for it in mesa_lib["itens"] if it["id"] == cto_id)
    assert cto_lib["status"] == "conciliado"
    assert cto_lib["total_fotos_ativas"] == 1
    assert cto_lib["total_fotos_ocultas"] == 1
    assert cto_lib["aplicado_rdo"] is True
    assert "2026-04-11" in cto_lib["datas_rdo_iso"]

    ev1_db = (
        await db_session.execute(select(RdoEvidencia).where(RdoEvidencia.id == uuid.UUID(foto1_id)))
    ).scalar_one()
    assert ev1_db.incluir_relatorio is False

    pend_res = (
        await client.get(
            f"/api/v1/rdo/obras/{obra.id}/mesa/pendencias?status=RESOLVIDAS",
            headers=headers_oper,
        )
    ).json()
    assert pend_res["resumo"]["total_resolvidas"] == 1

    # 8. Auto-organizar preservando nome com barra `/`
    resp_up_sp = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers_oper,
        files={"file": ("sp_lr.jpg", _make_jpeg_bytes((200, 120, 40)), "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-04-11",
            "elemento": "CEOSP - Identificação da Caixa",
            "nome_elemento": "POP01-FH01-SP01/LR01",
            "prestador_profile_id": str(prof_a.id),
        },
    )
    assert resp_up_sp.status_code == 201
    resp_org = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/auto-organizar",
        headers=headers_oper,
        json={"data": "2026-04-11", "secao": "fusao"},
    )
    assert resp_org.status_code == 200
    ordem = resp_org.json()["ordem"]
    # CEOSP vem antes de CTO e preserva `/` intacto!
    assert ordem[0]["nome_elemento"] == "POP01-FH01-SP01/LR01"
    assert ordem[1]["nome_elemento"] == "POP01-FH01-P01-L1.1-R01-C01"

    # Aprovar elemento
    resp_aprov = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{cto_id}/aprovar",
        headers=headers_oper,
        json={"status": "aprovado"},
    )
    assert resp_aprov.status_code == 200
    assert resp_aprov.json()["status"] == "aprovado"


@pytest.mark.asyncio
async def test_wave4_quatro_pdfs_reportlab_e_financeiro_admin_rbac_ceo_split(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida os 4 PDFs ReportLab (%PDF-), RBAC 403/200 no Financeiro e desdobramento 1.2 CEOSP/CEOLR."""
    env = await _seed_wave4_env(db_session, tmp_path, monkeypatch)
    ws: Workspace = env["ws"]  # type: ignore[assignment]
    obra: RdoObra = env["obra"]  # type: ignore[assignment]
    prof_a: RdoUserProfile = env["prof_a"]  # type: ignore[assignment]

    headers_admin = await _login_headers(client, "admin-w4", "AdminW4!123")
    headers_oper = await _login_headers(client, "oper-w4", "OperW4!123")
    headers_prest = await _login_headers(client, "presta-w4", "PrestA!123")

    # Popular evidências (CTO, CEOSP, CEOLR) + um elemento reprovado para o PDF de recusados
    for fname, elem, cod, dt in (
        ("cto1.jpg", "CTO - Identificação da Caixa", "POP01-FH01-P01-L1.1-R01-C02", "2026-04-15"),
        ("sp1.jpg", "CEOSP - Identificação da Caixa", "POP01-FH01-SP01", "2026-04-15"),
        ("lr1.jpg", "CEOLR - Identificação da Caixa", "POP01-FH01-LR01", "2026-04-15"),
        ("rec1.jpg", "CTO - Identificação da Caixa", "POP01-FH01-P01-L1.1-R01-C99", "2026-04-15"),
    ):
        up = await client.post(
            f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
            headers=headers_admin,
            files={"file": (fname, _make_jpeg_bytes((90, 140, 200)), "image/jpeg")},
            data={
                "secao": "fusao",
                "data_msg": dt,
                "elemento": elem,
                "nome_elemento": cod,
                "prestador_profile_id": str(prof_a.id),
                "qtd_fusoes": "10",
            },
        )
        assert up.status_code == 201, up.text

    # Reprovar C99 para popular o PDF de recusados
    el_c99 = (
        await db_session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.obra_id == obra.id,
                RdoProjetoElemento.codigo == "POP01-FH01-P01-L1.1-R01-C99",
            )
        )
    ).scalar_one()
    rep = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{el_c99.id}/reprovar",
        headers=headers_admin,
        json={"motivo": "Etiqueta ilegível", "tipo_pendencia": "RECUSADO"},
    )
    assert rep.status_code == 200

    # Popular RDO diário com 3.1 (100m), 1.4 (1 CTO), 1.1 (30 fusões), 1.2 (3 CEOs -> 1 SP + 1 LR + 1 s/ classif.) e 9.9 (sem tarifa)
    diario = (
        await db_session.execute(
            select(RdoDiario).where(RdoDiario.obra_id == obra.id, RdoDiario.data == "2026-04-15")
        )
    ).scalar_one()
    db_session.add(
        RdoTrecho(
            workspace_id=ws.id,
            rdo_diario_id=diario.id,
            secao="lancamento",
            ordem_item=1,
            prestador_profile_id=prof_a.id,
            lote="BOB-01",
            bobina="12 FO",
            quantidade=100.0,
        )
    )
    # Limpar valores anteriores desse dia para garantir valores exatos no teste financeiro
    old_vals = (
        await db_session.execute(select(RdoValor).where(RdoValor.rdo_diario_id == diario.id))
    ).scalars().all()
    for ov in old_vals:
        await db_session.delete(ov)
    db_session.add_all(
        [
            RdoValor(
                workspace_id=ws.id,
                rdo_diario_id=diario.id,
                secao="lancamento_servico",
                codigo="3.1",
                descricao="LANÇAMENTO CABO",
                unidade="M",
                quantidade=100.0,
            ),
            RdoValor(
                workspace_id=ws.id,
                rdo_diario_id=diario.id,
                secao="fusao_servico",
                codigo="1.4",
                descricao="CTO",
                unidade="UND",
                quantidade=1.0,
            ),
            RdoValor(
                workspace_id=ws.id,
                rdo_diario_id=diario.id,
                secao="fusao_servico",
                codigo="1.1",
                descricao="FUSÃO",
                unidade="UND",
                quantidade=30.0,
            ),
            RdoValor(
                workspace_id=ws.id,
                rdo_diario_id=diario.id,
                secao="fusao_servico",
                codigo="1.2",
                descricao="CAIXA DE EMENDA CEO",
                unidade="UND",
                quantidade=3.0,
            ),
            RdoValor(
                workspace_id=ws.id,
                rdo_diario_id=diario.id,
                secao="fusao_servico",
                codigo="9.9",
                descricao="SERVIÇO SEM TARIFA",
                unidade="UND",
                quantidade=2.0,
            ),
        ]
    )
    await db_session.commit()

    # Validar cálculo financeiro + desdobramento 1.2 (1 CEOSP*220 + 1 CEOLR*280 + 1 s/ classif*0)
    # + 3.1 (100*2.5 = 250) + 1.4 (1*150 = 150) + 1.1 (30*15 = 450) + 9.9 (0) = 1350.00
    fin_calc = await calcular_relatorio_financeiro_mesa(
        db_session,
        obra.id,
        workspace_id=ws.id,
    )
    assert fin_calc["resumo"]["total_geral_valor"] == 1350.0
    srv_1_2 = next(s for s in fin_calc["servicos"] if s["lpu"] == "1.2")
    labels_1_2 = {ap["item_label"]: (ap["quantidade"], ap["valor_total"]) for ap in srv_1_2["apontamentos"]}
    assert labels_1_2["CEOSP"] == (1.0, 220.0)
    assert labels_1_2["CEOLR"] == (1.0, 280.0)
    assert labels_1_2["CEO (s/ classificação)"] == (1.0, 0.0)
    assert any("Sem tarifa" in av for av in fin_calc["avisos"])
    assert any("s/ classificação" in av for av in fin_calc["avisos"])

    # PDF 1: Relatório Fotográfico
    r_pdf_foto = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/relatorio-fotografico/pdf",
        headers=headers_oper,
    )
    assert r_pdf_foto.status_code == 200, r_pdf_foto.text
    assert r_pdf_foto.headers["content-type"].startswith("application/pdf")
    assert r_pdf_foto.content.startswith(b"%PDF-")

    # PDF 2: MESA Serviços
    r_pdf_srv = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/servicos/pdf",
        headers=headers_oper,
    )
    assert r_pdf_srv.status_code == 200, r_pdf_srv.text
    assert r_pdf_srv.content.startswith(b"%PDF-")

    # PDF 3: MESA Recusados
    r_pdf_rec = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/recusados/pdf",
        headers=headers_oper,
    )
    assert r_pdf_rec.status_code == 200, r_pdf_rec.text
    assert r_pdf_rec.content.startswith(b"%PDF-")

    # PDF 4: Relatório Financeiro — ESTRITAMENTE ADMIN (403 operador, 403 prestador, 200 admin)
    r_fin_oper = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/relatorio-financeiro/pdf",
        headers=headers_oper,
    )
    assert r_fin_oper.status_code == 403

    r_fin_prest = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/relatorio-financeiro/pdf",
        headers=headers_prest,
    )
    assert r_fin_prest.status_code == 403

    r_fin_admin = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/mesa/relatorio-financeiro/pdf",
        headers=headers_admin,
    )
    assert r_fin_admin.status_code == 200, r_fin_admin.text
    assert r_fin_admin.headers["content-type"].startswith("application/pdf")
    assert r_fin_admin.content.startswith(b"%PDF-")


@pytest.mark.asyncio
async def test_wave4_prestador_owner_only_media_streaming_whatsapp_sync_e_mcp(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida portal /prestador/* owner-only sem tarifas, streaming /media?thumb=1 (403 outro prestador),
    sincronização WhatsApp local, /erp/overview e as 4 MCP tools."""
    env = await _seed_wave4_env(db_session, tmp_path, monkeypatch)
    ws: Workspace = env["ws"]  # type: ignore[assignment]
    obra: RdoObra = env["obra"]  # type: ignore[assignment]
    prof_a: RdoUserProfile = env["prof_a"]  # type: ignore[assignment]
    prof_b: RdoUserProfile = env["prof_b"]  # type: ignore[assignment]
    admin_user: User = env["admin"]  # type: ignore[assignment]

    headers_oper = await _login_headers(client, "oper-w4", "OperW4!123")
    headers_a = await _login_headers(client, "presta-w4", "PrestA!123")
    headers_b = await _login_headers(client, "prestb-w4", "PrestB!123")

    # Upload foto do Prestador A e foto do Prestador B
    up_a = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers_oper,
        files={"file": ("foto_a.jpg", _make_jpeg_bytes((50, 100, 150)), "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-04-20",
            "elemento": "CTO - Identificação da Caixa",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C10",
            "prestador_profile_id": str(prof_a.id),
            "qtd_fusoes": "8",
        },
    )
    assert up_a.status_code == 201
    ev_a_id = up_a.json()["id"]

    up_b = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/upload",
        headers=headers_oper,
        files={"file": ("foto_b.jpg", _make_jpeg_bytes((150, 50, 100)), "image/jpeg")},
        data={
            "secao": "fusao",
            "data_msg": "2026-04-20",
            "elemento": "CTO - Identificação da Caixa",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C11",
            "prestador_profile_id": str(prof_b.id),
            "qtd_fusoes": "6",
        },
    )
    assert up_b.status_code == 201
    ev_b_id = up_b.json()["id"]

    # 1. Portal Prestador A vê apenas sua foto e ZERO tarifas `preco_*`
    resp_list_a = await client.get("/api/v1/rdo/prestador/evidencias", headers=headers_a)
    assert resp_list_a.status_code == 200, resp_list_a.text
    raw_txt_a = resp_list_a.text
    assert "preco_cto" not in raw_txt_a
    assert "preco_fusao" not in raw_txt_a
    assert "preco_metro_lancamento" not in raw_txt_a
    body_a = resp_list_a.json()
    assert len(body_a["evidencias"]) == 1
    assert body_a["evidencias"][0]["id"] == ev_a_id

    # Prestador A NÃO pode editar foto do Prestador B -> 403
    resp_forb_edit = await client.put(
        f"/api/v1/rdo/prestador/evidencias/{ev_b_id}",
        headers=headers_a,
        json={"mensagem": "Tentativa indevida"},
    )
    assert resp_forb_edit.status_code == 403

    # Prestador A edita própria foto -> 200
    resp_ok_edit = await client.put(
        f"/api/v1/rdo/prestador/evidencias/{ev_a_id}",
        headers=headers_a,
        json={"mensagem": "CTO C10 revisada"},
    )
    assert resp_ok_edit.status_code == 200
    assert resp_ok_edit.json()["mensagem"] == "CTO C10 revisada"

    # 2. Streaming /evidencias/{id}/media?thumb=1 (Staff=200, Dono=200, Outro Prestador=403)
    m_staff = await client.get(f"/api/v1/rdo/evidencias/{ev_a_id}/media?thumb=1", headers=headers_oper)
    assert m_staff.status_code == 200
    assert m_staff.headers["content-type"] in ("image/webp", "image/jpeg")
    assert "etag" in m_staff.headers
    assert "cache-control" in m_staff.headers

    # 304 Not Modified com If-None-Match
    m_304 = await client.get(
        f"/api/v1/rdo/evidencias/{ev_a_id}/media?thumb=1",
        headers={**headers_a, "If-None-Match": m_staff.headers["etag"]},
    )
    assert m_304.status_code == 304

    # Prestador A acessa sua própria foto (original) -> 200
    m_owner = await client.get(f"/api/v1/rdo/evidencias/{ev_a_id}/media?thumb=0", headers=headers_a)
    assert m_owner.status_code == 200

    # Prestador B tenta acessar foto de Prestador A -> 403!
    m_other = await client.get(f"/api/v1/rdo/evidencias/{ev_a_id}/media?thumb=1", headers=headers_b)
    assert m_other.status_code == 403

    # 3. Prestador A sobe foto corretiva > data_corte liberando elemento reprovado
    el_c10 = (
        await db_session.execute(
            select(RdoProjetoElemento).where(
                RdoProjetoElemento.obra_id == obra.id,
                RdoProjetoElemento.codigo == "POP01-FH01-P01-L1.1-R01-C10",
            )
        )
    ).scalar_one()
    rep_c10 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mesa/elementos/{el_c10.id}/reprovar",
        headers=headers_oper,
        json={"motivo": "Faltou panorâmica do poste", "tipo_pendencia": "SEM_EVIDENCIA"},
    )
    assert rep_c10.status_code == 200

    # Tentativa do prestador na data reprovada -> 400
    up_p_bloq = await client.post(
        "/api/v1/rdo/prestador/evidencias/upload",
        headers=headers_a,
        files={"file": ("c10_antiga.jpg", _make_jpeg_bytes((10, 10, 10)), "image/jpeg")},
        data={
            "obra_id": str(obra.id),
            "secao": "fusao",
            "data_msg": "2026-04-20",
            "elemento": "CTO - Panorâmica / Poste",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C10",
        },
    )
    assert up_p_bloq.status_code == 400

    # Foto corretiva em data posterior -> 201 e libera reprovado -> conciliado!
    up_p_ok = await client.post(
        "/api/v1/rdo/prestador/evidencias/upload",
        headers=headers_a,
        files={"file": ("c10_corrigida.jpg", _make_jpeg_bytes((40, 200, 80)), "image/jpeg")},
        data={
            "obra_id": str(obra.id),
            "secao": "fusao",
            "data_msg": "2026-04-21",
            "elemento": "CTO - Panorâmica / Poste",
            "nome_elemento": "POP01-FH01-P01-L1.1-R01-C10",
        },
    )
    assert up_p_ok.status_code == 201, up_p_ok.text
    assert up_p_ok.json()["liberado_de_reprovado"] is True

    # 4. Sincronização WhatsApp somente-leitura (banco local) + busca #legacy_id + sandbox flag
    group_jid = "120363999000111@g.us"
    db_session.add(
        RdoPessoaObraGrupo(
            workspace_id=ws.id,
            obra_id=obra.id,
            profile_id=prof_a.id,
            secao="fusao",
            group_jid=group_jid,
            group_name="Obra Parauapebas Fusão",
            ativo=True,
        )
    )
    wa_inst = WhatsAppInstance(
        workspace_id=ws.id,
        name="Instancia RDO",
        status="connected",
        webhook_secret="secret-w4-test",
    )
    db_session.add(wa_inst)
    await db_session.flush()
    wa_conv = WhatsAppConversation(
        workspace_id=ws.id,
        instance_id=wa_inst.id,
        contact_phone=group_jid,
        contact_name="Obra Parauapebas Fusão",
        code="#W401",
    )
    db_session.add(wa_conv)
    await db_session.flush()

    sf_wa = await ingest_or_link_module_file(
        session=db_session,
        workspace_id=ws.id,
        filename="wa_cto12.jpg",
        content_type="image/jpeg",
        data=_make_jpeg_bytes((120, 80, 200)),
        module_key="conversa",
        context_group="groups",
        context_id=group_jid,
        user_id=admin_user.id,
        commit=False,
    )
    db_session.add(
        WhatsAppMessage(
            workspace_id=ws.id,
            instance_id=wa_inst.id,
            conversation_id=wa_conv.id,
            external_id="WA-MSG-9001",
            direction="inbound",
            to_phone=group_jid,
            from_phone="5594999990000",
            sender_name="Técnico Campo",
            content="POP01-FH01-P01-L1.1-R01-C12",
            caption="POP01-FH01-P01-L1.1-R01-C12",
            media_type="image",
            media_url=f"/api/v1/storage/files/{sf_wa.id}/download",
            media_filename="wa_cto12.jpg",
            media_mimetype="image/jpeg",
        )
    )
    await db_session.commit()

    sync_1 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/sincronizar-whatsapp",
        headers=headers_oper,
        json={},
    )
    assert sync_1.status_code == 200, sync_1.text
    assert sync_1.json()["novas_evidencias"] == 1
    assert sync_1.json()["sandbox_whatsapp_readonly"] is True

    # 2ª sincronização é idempotente (deduplicada)
    sync_2 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/fotos/sincronizar-whatsapp",
        headers=headers_oper,
        json={},
    )
    assert sync_2.status_code == 200
    assert sync_2.json()["novas_evidencias"] == 0
    assert sync_2.json()["duplicadas"] == 1

    # Flag sandbox_whatsapp_readonly e busca em GET /fotos
    fotos_list = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/fotos?busca=C12",
        headers=headers_oper,
    )
    assert fotos_list.status_code == 200
    assert fotos_list.json()["sandbox_whatsapp_readonly"] is True
    assert fotos_list.json()["total_filtrado"] == 1

    # 5. Overview executivo ERP
    erp_resp = await client.get("/api/v1/rdo/erp/overview", headers=headers_oper)
    assert erp_resp.status_code == 200, erp_resp.text
    erp_data = erp_resp.json()
    assert erp_data["total_obras"] == 1
    assert erp_data["obras_ativas"] == 1
    assert erp_data["total_evidencias_ativas"] >= 3

    # 6. 4 MCP Tools da fatia RDO
    assert SLICE_MCP_META["slice_id"] == "rdo"
    tool_names = {t["name"] for t in TOOLS_DEFINITIONS}
    assert tool_names == {
        "list_rdo_obras",
        "get_rdo_obra_summary",
        "list_rdo_mesa_pendencias",
        "get_rdo_diario_summary",
    }

    t1 = await execute_slice_tool("list_rdo_obras", {"ativa": True}, db_session, ws.id)
    assert not t1.get("isError")
    t1_payload = json.loads(t1["content"][0]["text"])
    assert t1_payload["total"] == 1

    t2 = await execute_slice_tool(
        "get_rdo_obra_summary", {"obra_id": str(obra.id)}, db_session, ws.id
    )
    assert not t2.get("isError")
    t2_payload = json.loads(t2["content"][0]["text"])
    assert t2_payload["obra"]["nome"] == "(BNDES) Parauapebas - PA"

    t3 = await execute_slice_tool(
        "list_rdo_mesa_pendencias",
        {"obra_id": str(obra.id), "status": "TODAS"},
        db_session,
        ws.id,
    )
    assert not t3.get("isError")
    t3_payload = json.loads(t3["content"][0]["text"])
    assert t3_payload["resumo"]["total"] >= 1

    t4 = await execute_slice_tool(
        "get_rdo_diario_summary",
        {"obra_id": str(obra.id), "data_iso": "2026-04-21"},
        db_session,
        ws.id,
    )
    assert not t4.get("isError")
    t4_payload = json.loads(t4["content"][0]["text"])
    assert t4_payload["data"] == "2026-04-21"
