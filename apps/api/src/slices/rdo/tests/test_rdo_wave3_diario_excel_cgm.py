from __future__ import annotations

import uuid
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
from httpx import AsyncClient
from PIL import Image as PILImage
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.rdo.calc_service import (
    normalizar_codigo_elemento_mesa_canonico,
    normalizar_codigo_elemento_pop,
)
from src.slices.rdo.models import (
    RdoEvidencia,
    RdoKitFusao,
    RdoKitFusaoMaterial,
    RdoKitFusaoServico,
    RdoKitLancamento,
    RdoKitLancamentoMaterial,
    RdoKitLancamentoServico,
    RdoMaterialGrade,
    RdoMaterialMestre,
    RdoObra,
    RdoProjetoElemento,
    RdoServicoGrade,
    RdoServicoGradeMaterial,
    RdoServicoMestre,
    RdoTipoCabo,
    RdoTipoCaboMaterial,
    RdoUserProfile,
    RdoValor,
)
from src.slices.storage.models import StoredFile
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


async def _login_headers(client: AsyncClient, identifier: str, password: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _seed_wave3_env(
    db_session: AsyncSession,
) -> tuple[Workspace, User, User, RdoObra]:
    staff = User(
        id=uuid.uuid4(),
        email="operador-w3@redepronta.com",
        hashed_password=get_password_hash("OperW3!123"),
        full_name="OPERADOR ONDA 3",
        is_active=True,
        is_superuser=False,
    )
    prestador = User(
        id=uuid.uuid4(),
        email="prestador-w3@prestador.redepronta.com",
        hashed_password=get_password_hash("PrestW3!123"),
        full_name="PRESTADOR ONDA 3",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([staff, prestador])
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta",
        slug="rdp",
        owner_id=staff.id,
    )
    db_session.add(ws)
    await db_session.flush()

    # Staff é membro do workspace; Prestador é estritamente Zero-Member
    db_session.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=staff.id,
            role=WorkspaceRole.MEMBER,
            allowed_modules=["rdo"],
        )
    )
    db_session.add_all(
        [
            RdoUserProfile(
                workspace_id=ws.id,
                user_id=staff.id,
                perfil="operador",
                login_alias="oper-w3",
                apelido_rdo="OPERADOR W3",
                ativo=True,
            ),
            RdoUserProfile(
                workspace_id=ws.id,
                user_id=prestador.id,
                perfil="prestador",
                login_alias="prest-w3",
                apelido_rdo="PRESTADOR W3",
                ativo=True,
            ),
        ]
    )

    obra = RdoObra(
        workspace_id=ws.id,
        nome="(BNDES) Tucuruí - PA",
        codigo_projeto="BNDES-TUU-03",
        eps="REDE PRONTA",
        codigo_deposito="DEP-TUU",
        ticket_padrao="TCK-300",
        ativa=True,
    )
    db_session.add(obra)
    await db_session.flush()

    # Catálogo de serviços e materiais na grade
    srv_3_1 = RdoServicoMestre(
        workspace_id=ws.id,
        codigo_lpu="3.1",
        descricao="LANÇAMENTO CABO ÓPTICO SM AÉREO",
        unidade="M",
    )
    srv_3_2 = RdoServicoMestre(
        workspace_id=ws.id,
        codigo_lpu="3.2",
        descricao="ANCORAGEM / SUSPENSÃO EM POSTE",
        unidade="UND",
    )
    srv_1_1 = RdoServicoMestre(
        workspace_id=ws.id,
        codigo_lpu="1.1",
        descricao="EMENDA DE FIBRA ÓPTICA POR FUSÃO",
        unidade="UND",
    )
    srv_1_2 = RdoServicoMestre(
        workspace_id=ws.id,
        codigo_lpu="1.2",
        descricao="INSTALAÇÃO DE CAIXA CTO",
        unidade="UND",
    )
    db_session.add_all([srv_3_1, srv_3_2, srv_1_1, srv_1_2])

    mat_cabo12 = RdoMaterialMestre(
        workspace_id=ws.id, codigo_sap="SAP-CABO12", descricao="CABO ÓPTICO 12 FO", unidade="M"
    )
    mat_cabo24 = RdoMaterialMestre(
        workspace_id=ws.id, codigo_sap="SAP-CABO24", descricao="CABO ÓPTICO 24 FO", unidade="M"
    )
    mat_alca = RdoMaterialMestre(
        workspace_id=ws.id, codigo_sap="SAP-ALCA", descricao="ALÇA PREFORMADA", unidade="UND"
    )
    mat_fita = RdoMaterialMestre(
        workspace_id=ws.id, codigo_sap="SAP-FITA", descricao="FITA DE IDENTIFICAÇÃO", unidade="M"
    )
    mat_tubete = RdoMaterialMestre(
        workspace_id=ws.id, codigo_sap="SAP-TUBETE", descricao="PROTETOR DE EMENDA TUBETE", unidade="UND"
    )
    mat_cto = RdoMaterialMestre(
        workspace_id=ws.id, codigo_sap="SAP-CTO16", descricao="CAIXA CTO 16 PORTAS", unidade="UND"
    )
    db_session.add_all([mat_cabo12, mat_cabo24, mat_alca, mat_fita, mat_tubete, mat_cto])
    await db_session.flush()

    sg_3_1 = RdoServicoGrade(
        workspace_id=ws.id,
        tipo="lancamento",
        ordem=1,
        excel_row=11,
        col_qtd="K",
        lpu="3.1",
        descricao=srv_3_1.descricao,
        unidade="M",
        servico_mestre_id=srv_3_1.id,
    )
    sg_3_2 = RdoServicoGrade(
        workspace_id=ws.id,
        tipo="lancamento",
        ordem=2,
        excel_row=12,
        col_qtd="K",
        lpu="3.2",
        descricao=srv_3_2.descricao,
        unidade="UND",
        servico_mestre_id=srv_3_2.id,
    )
    sg_1_1 = RdoServicoGrade(
        workspace_id=ws.id,
        tipo="fusao",
        ordem=1,
        excel_row=17,
        col_qtd="AI",
        lpu="1.1",
        descricao=srv_1_1.descricao,
        unidade="UND",
        servico_mestre_id=srv_1_1.id,
    )
    sg_1_2 = RdoServicoGrade(
        workspace_id=ws.id,
        tipo="fusao",
        ordem=2,
        excel_row=11,
        col_qtd="AI",
        lpu="1.2",
        descricao=srv_1_2.descricao,
        unidade="UND",
        servico_mestre_id=srv_1_2.id,
    )
    db_session.add_all([sg_3_1, sg_3_2, sg_1_1, sg_1_2])
    await db_session.flush()

    # Vincular 1.1 -> SAP-TUBETE (fator 1.0 por fusão)
    db_session.add(
        RdoServicoGradeMaterial(
            workspace_id=ws.id,
            servico_id=sg_1_1.id,
            codigo_sap="SAP-TUBETE",
            quantidade=1.0,
            ordem=1,
            material_mestre_id=mat_tubete.id,
        )
    )

    db_session.add_all(
        [
            RdoMaterialGrade(
                workspace_id=ws.id,
                tipo="lancamento",
                ordem=1,
                excel_row=34,
                col_qtd="K",
                codigo_sap="SAP-CABO12",
                descricao=mat_cabo12.descricao,
                unidade="M",
                material_mestre_id=mat_cabo12.id,
            ),
            RdoMaterialGrade(
                workspace_id=ws.id,
                tipo="lancamento",
                ordem=2,
                excel_row=35,
                col_qtd="K",
                codigo_sap="SAP-CABO24",
                descricao=mat_cabo24.descricao,
                unidade="M",
                material_mestre_id=mat_cabo24.id,
            ),
            RdoMaterialGrade(
                workspace_id=ws.id,
                tipo="lancamento",
                ordem=3,
                excel_row=36,
                col_qtd="K",
                codigo_sap="SAP-ALCA",
                descricao=mat_alca.descricao,
                unidade="UND",
                material_mestre_id=mat_alca.id,
            ),
            RdoMaterialGrade(
                workspace_id=ws.id,
                tipo="lancamento",
                ordem=4,
                excel_row=37,
                col_qtd="K",
                codigo_sap="SAP-FITA",
                descricao=mat_fita.descricao,
                unidade="M",
                material_mestre_id=mat_fita.id,
            ),
            RdoMaterialGrade(
                workspace_id=ws.id,
                tipo="fusao",
                ordem=1,
                excel_row=34,
                col_qtd="AI",
                codigo_sap="SAP-TUBETE",
                descricao=mat_tubete.descricao,
                unidade="UND",
                material_mestre_id=mat_tubete.id,
            ),
            RdoMaterialGrade(
                workspace_id=ws.id,
                tipo="fusao",
                ordem=2,
                excel_row=35,
                col_qtd="AI",
                codigo_sap="SAP-CTO16",
                descricao=mat_cto.descricao,
                unidade="UND",
                material_mestre_id=mat_cto.id,
            ),
        ]
    )

    # Tipos de cabo (12 FO e 24 FO ambos apontam para serviço 3.1)
    tc12 = RdoTipoCabo(
        workspace_id=ws.id, nome="12 FO", categoria="cabo", servico_lpu="3.1", ativo=True
    )
    tc24 = RdoTipoCabo(
        workspace_id=ws.id, nome="24 FO", categoria="cabo", servico_lpu="3.1", ativo=True
    )
    db_session.add_all([tc12, tc24])
    await db_session.flush()

    db_session.add_all(
        [
            RdoTipoCaboMaterial(
                workspace_id=ws.id, tipo_cabo_id=tc12.id, codigo_sap="SAP-CABO12", ordem=1
            ),
            RdoTipoCaboMaterial(
                workspace_id=ws.id, tipo_cabo_id=tc24.id, codigo_sap="SAP-CABO24", ordem=1
            ),
        ]
    )

    # Kit de lançamento para 12 FO: vao_metros=40
    # - serviço 3.2 (considera_vao=True, qtd=1)
    # - material SAP-ALCA (considera_vao=True, qtd=2 -> ceil(100/40)*2 = 3*2 = 6)
    # - material SAP-FITA (considera_vao=False, qtd=0.05 -> linear 100*0.05 = 5, com 105m -> ceil(5.25)=6)
    kit_l = RdoKitLancamento(
        workspace_id=ws.id,
        elemento="12 FO",
        categoria="CABO",
        vao_metros=40.0,
        ativo=True,
    )
    db_session.add(kit_l)
    await db_session.flush()
    db_session.add(
        RdoKitLancamentoServico(
            workspace_id=ws.id,
            kit_id=kit_l.id,
            servico_lpu="3.2",
            quantidade=1.0,
            ordem=1,
            considera_vao=True,
        )
    )
    db_session.add_all(
        [
            RdoKitLancamentoMaterial(
                workspace_id=ws.id,
                kit_id=kit_l.id,
                codigo_sap="SAP-ALCA",
                quantidade=2.0,
                ordem=1,
                considera_vao=True,
            ),
            RdoKitLancamentoMaterial(
                workspace_id=ws.id,
                kit_id=kit_l.id,
                codigo_sap="SAP-FITA",
                quantidade=0.05,
                ordem=2,
                considera_vao=False,
            ),
        ]
    )

    # Kit de fusão para CTO - Identificação da Caixa
    kit_f = RdoKitFusao(
        workspace_id=ws.id,
        elemento="CTO - Identificação da Caixa",
        categoria="CTO",
        ativo=True,
    )
    db_session.add(kit_f)
    await db_session.flush()
    db_session.add(
        RdoKitFusaoServico(
            workspace_id=ws.id, kit_id=kit_f.id, servico_lpu="1.2", quantidade=1.0, ordem=1
        )
    )
    db_session.add(
        RdoKitFusaoMaterial(
            workspace_id=ws.id, kit_id=kit_f.id, codigo_sap="SAP-CTO16", quantidade=1.0, ordem=1
        )
    )

    await db_session.commit()
    return ws, staff, prestador, obra


def _gerar_pdf_danfe_reportlab() -> bytes:
    """Gera um PDF DANFE sintético em memória usando ReportLab para validar parsing com pypdfium2."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, 800, "DANFE - DOCUMENTO AUXILIAR DA NOTA FISCAL ELETRONICA")
    c.setFont("Helvetica", 10)
    c.drawString(40, 780, "EMITENTE: FURUKAWA DISTRIBUIDORA OPTICA LTDA")
    c.drawString(40, 764, "NF-e Nº 000.045.678  SERIE 1")
    c.drawString(40, 748, "DATA DE EMISSAO: 15/04/2026")
    c.drawString(40, 720, "DADOS DO PRODUTO / SERVICO")
    c.drawString(40, 702, "SAP-CABO12 CABO OPTICO 12 FO ASU80 8544.70.10 000 5102 M 500,00 2,50 1250,00")
    c.drawString(40, 686, "SAP-NOVO-PDF CONECTOR RAPIDO SC APC 8536.70.00 000 5102 UND 25,00 4,00 100,00")
    c.drawString(40, 650, "DADOS ADICIONAIS")
    c.drawString(40, 634, "INFORMACOES COMPLEMENTARES: ENTREGA OBRA TUCURUI")
    c.save()
    return buf.getvalue()


def test_normalizacao_codigo_pop_legado() -> None:
    assert normalizar_codigo_elemento_pop("POPO1-FHO2-P1-L1/2-RO1-C1") == "POP01-FH02-P01-L1.2-R01-C01"
    assert normalizar_codigo_elemento_mesa_canonico("  POPO1–FHO2–R01–C019 ") == "POP01-FH02-R01-C19"


@pytest.mark.asyncio
async def test_wave3_calc_kits_fusoes_unicas_e_in_place_uuids(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, _staff, _prest, obra = await _seed_wave3_env(db_session)
    headers = await _login_headers(client, "operador-w3@redepronta.com", "OperW3!123")

    # 1. Criar RDO Mensal 04/2026
    res_m = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/mensais",
        headers=headers,
        json={"ano": 2026, "mes": 4, "ticket": "TCK-ABR-2026"},
    )
    assert res_m.status_code == 201, res_m.text
    assert res_m.json()["ticket"] == "TCK-ABR-2026"

    # 2. Seed de elementos na MESA + evidências de fusão em 2 dias (Dia 1 e Dia 2)
    # - POP01-FH01-R01-C01: aprovado, 12 fusões, fotos no dia 10 e repetida no dia 11 -> conta APENAS no dia 10!
    # - POP01-FH01-R01-C02: reprovado, 8 fusões, foto no dia 10 -> ZERADO!
    # - POP01-FH01-R01-C03: conciliado, 6 fusões, foto oculta (incluir_relatorio=False) no dia 10 -> IGNORADO!
    db_session.add_all(
        [
            RdoProjetoElemento(
                workspace_id=ws.id,
                obra_id=obra.id,
                codigo="POP01-FH01-R01-C01",
                tipo="CTO",
                qtd_fusoes=12,
                status_conferencia="aprovado",
            ),
            RdoProjetoElemento(
                workspace_id=ws.id,
                obra_id=obra.id,
                codigo="POP01-FH01-R01-C02",
                tipo="CTO",
                qtd_fusoes=8,
                status_conferencia="reprovado",
            ),
            RdoProjetoElemento(
                workspace_id=ws.id,
                obra_id=obra.id,
                codigo="POP01-FH01-R01-C03",
                tipo="CTO",
                qtd_fusoes=6,
                status_conferencia="conciliado",
            ),
            # Dia 10: 2 fotos do mesmo C01 (deve contar 1 única vez = 12) + 1 reprovado C02 + 1 oculta C03
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra.id,
                arquivo_nome="cto1_a.jpg",
                arquivo_path_legado="/tmp/cto1_a.jpg",
                hash_md5="h1",
                data_msg="2026-04-10",
                secao="fusao",
                elemento="CTO - Identificação da Caixa",
                nome_elemento="POPO1-FHO1-RO1-C1",
                qtd_fusoes=12,
                incluir_relatorio=True,
                excluida=False,
            ),
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra.id,
                arquivo_nome="cto1_b.jpg",
                arquivo_path_legado="/tmp/cto1_b.jpg",
                hash_md5="h2",
                data_msg="2026-04-10",
                secao="fusao",
                elemento="CTO - Identificação da Caixa",
                nome_elemento="POP01-FH01-R01-C01",
                qtd_fusoes=12,
                incluir_relatorio=True,
                excluida=False,
            ),
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra.id,
                arquivo_nome="cto2_reprov.jpg",
                arquivo_path_legado="/tmp/cto2_reprov.jpg",
                hash_md5="h3",
                data_msg="2026-04-10",
                secao="fusao",
                elemento="CTO - Identificação da Caixa",
                nome_elemento="POP01-FH01-R01-C02",
                qtd_fusoes=8,
                incluir_relatorio=True,
                excluida=False,
            ),
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra.id,
                arquivo_nome="cto3_oculta.jpg",
                arquivo_path_legado="/tmp/cto3_oculta.jpg",
                hash_md5="h4",
                data_msg="2026-04-10",
                secao="fusao",
                elemento="CTO - Identificação da Caixa",
                nome_elemento="POP01-FH01-R01-C03",
                qtd_fusoes=6,
                incluir_relatorio=False,
                excluida=False,
            ),
            # Dia 11: foto repetida de C01 -> 1.1 no dia 11 DEVE ser 0!
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra.id,
                arquivo_nome="cto1_dia11.jpg",
                arquivo_path_legado="/tmp/cto1_dia11.jpg",
                hash_md5="h5",
                data_msg="2026-04-11",
                secao="fusao",
                elemento="CTO - Identificação da Caixa",
                nome_elemento="POP01-FH01-R01-C01",
                qtd_fusoes=12,
                incluir_relatorio=True,
                excluida=False,
            ),
        ]
    )
    await db_session.commit()

    # 3. PUT dia 2026-04-10 com 2 cabos lançados:
    # - 12 FO: metro_inicio=505, metro_fim=400 -> abs = 105m -> vãos = ceil(105/40)=3 -> 3.2=3, SAP-ALCA=3*2=6, SAP-FITA=ceil(105*0.05)=ceil(5.25)=6
    # - 24 FO: quantidade=50m -> soma em 3.1: 105 + 50 = 155m; SAP-CABO12=105, SAP-CABO24=50
    res_put = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10",
        headers=headers,
        json={
            "observacoes": "Lançamento duplo + CTO 01",
            "trechos": [
                {
                    "secao": "lancamento",
                    "lote": "BOB-100",
                    "bobina": "12 FO",
                    "metro_inicio": 505.0,
                    "metro_fim": 400.0,
                },
                {
                    "secao": "lancamento",
                    "lote": "BOB-200",
                    "bobina": "24 FO",
                    "metro_inicio": 0.0,
                    "metro_fim": 0.0,
                    "quantidade": 50.0,
                },
                {
                    "secao": "fusao",
                    "caixa": "POPO1-FHO1-RO1-C1",
                    "quantidade": 12.0,
                },
                {
                    "secao": "fusao",
                    "caixa": "POP01-FH01-R01-C02",
                    "quantidade": 8.0,
                },
            ],
            "recalcular_kits": True,
        },
    )
    assert res_put.status_code == 200, res_put.text
    dia10 = res_put.json()

    srv_lanc = {v["codigo"]: v["quantidade"] for v in dia10["valores_lancamento"]}
    mat_lanc = {v["codigo"]: v["quantidade"] for v in dia10["materiais_lancamento"]}
    srv_fus = {v["codigo"]: v["quantidade"] for v in dia10["valores_fusao"]}
    mat_fus = {v["codigo"]: v["quantidade"] for v in dia10["materiais_fusao"]}

    assert srv_lanc["3.1"] == 155.0
    assert srv_lanc["3.2"] == 3.0
    assert mat_lanc["SAP-CABO12"] == 105.0
    assert mat_lanc["SAP-CABO24"] == 50.0
    assert mat_lanc["SAP-ALCA"] == 6.0
    assert mat_lanc["SAP-FITA"] == 6.0  # ceil(105 * 0.05) = ceil(5.25) = 6

    # Serviço 1.1: apenas C01 (12); C02 reprovado = 0, C03 oculta = 0
    assert srv_fus["1.1"] == 12.0
    assert srv_fus["1.2"] == 1.0  # Kit de fusão contou 1 elemento único C01
    assert mat_fus["SAP-TUBETE"] == 12.0
    assert mat_fus["SAP-CTO16"] == 1.0

    # Verificar que a reconciliação in-place preserva os UUIDs ao recalcular novamente
    diario_id = uuid.UUID(dia10["id"])
    uuids_antes = {
        (v.secao, v.codigo): v.id
        for v in (
            await db_session.execute(select(RdoValor).where(RdoValor.rdo_diario_id == diario_id))
        )
        .scalars()
        .all()
    }
    res_recalc = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10/recalcular",
        headers=headers,
    )
    assert res_recalc.status_code == 200, res_recalc.text
    uuids_depois = {
        (v.secao, v.codigo): v.id
        for v in (
            await db_session.execute(select(RdoValor).where(RdoValor.rdo_diario_id == diario_id))
        )
        .scalars()
        .all()
    }
    assert uuids_antes == uuids_depois

    # 4. Dia 11 (mesmo elemento C01 repetido): 1.1 deve ser 0!
    res_d11 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-11/recalcular",
        headers=headers,
    )
    assert res_d11.status_code == 200, res_d11.text
    srv_fus_d11 = {v["codigo"]: v["quantidade"] for v in res_d11.json()["valores_fusao"]}
    assert srv_fus_d11["1.1"] == 0.0

    # 5. Listagem de diários com filtro ano/mes
    res_list = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/diarios?ano=2026&mes=4",
        headers=headers,
    )
    assert res_list.status_code == 200, res_list.text
    diarios_list = res_list.json()
    assert len(diarios_list) == 2
    d10_summary = next(d for d in diarios_list if d["data"] == "2026-04-10")
    assert d10_summary["total_trechos_lancamento"] == 2
    assert d10_summary["total_trechos_fusao"] == 2
    assert d10_summary["total_metros_lancamento"] == 155.0
    assert d10_summary["total_fusoes"] == 12.0
    assert d10_summary["total_evidencias"] == 4


@pytest.mark.asyncio
async def test_wave3_exportar_excel_real_sem_value_errors(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    ws, staff, _prest, obra = await _seed_wave3_env(db_session)
    headers = await _login_headers(client, "operador-w3@redepronta.com", "OperW3!123")

    # Criar imagem PNG real em disco e vincular via StoredFile
    img_file = tmp_path / "evidencia_cabo.png"
    PILImage.new("RGB", (600, 400), color=(30, 120, 200)).save(img_file, format="PNG")
    sf = StoredFile(
        workspace_id=ws.id,
        uploaded_by_user_id=staff.id,
        filename="evidencia_cabo.png",
        content_type="image/png",
        file_size_bytes=img_file.stat().st_size,
        storage_backend="local",
        storage_path=str(img_file),
    )
    db_session.add(sf)
    await db_session.flush()

    db_session.add(
        RdoEvidencia(
            workspace_id=ws.id,
            obra_id=obra.id,
            stored_file_id=sf.id,
            arquivo_nome="evidencia_cabo.png",
            arquivo_path_legado=str(img_file),
            hash_md5="md5_excel_img",
            data_msg="2026-04-12",
            secao="lancamento",
            elemento="Bobina 12 FO",
            nome_elemento="BOB-EXCEL-01",
            incluir_relatorio=True,
            excluida=False,
        )
    )
    await db_session.commit()

    res_put = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-12",
        headers=headers,
        json={
            "trechos": [
                {
                    "secao": "lancamento",
                    "lote": "BOB-EXCEL-01",
                    "bobina": "12 FO",
                    "metro_inicio": 320.0,
                    "metro_fim": 200.0,
                }
            ],
            "recalcular_kits": True,
        },
    )
    assert res_put.status_code == 200, res_put.text

    res_xlsx = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-12/exportar-excel",
        headers=headers,
    )
    assert res_xlsx.status_code == 200, res_xlsx.text
    assert (
        res_xlsx.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert 'attachment; filename="RDO_' in res_xlsx.headers["content-disposition"]
    assert "2026-04-12.xlsx" in res_xlsx.headers["content-disposition"]

    wb = openpyxl.load_workbook(BytesIO(res_xlsx.content), data_only=False)
    assert wb.sheetnames == ["12-04-2026"]
    ws_dia = wb["12-04-2026"]

    # Cabeçalho e data
    assert ws_dia["E4"].value == "(BNDES) Tucuruí - PA"
    assert ws_dia["N4"].value == "BNDES-TUU-03"
    assert ws_dia["U4"].value == 12.0
    assert ws_dia["V4"].value == "ABR"
    assert ws_dia["W4"].value == 2026.0

    # Valores operacionais preenchidos
    assert ws_dia["C11"].value == "3.1"
    assert ws_dia["K11"].value == 120.0
    assert ws_dia["C21"].value == "BOB-EXCEL-01"
    assert ws_dia["K21"].value == 120.0
    assert ws_dia["C34"].value == "SAP-CABO12"
    assert ws_dia["K34"].value == 120

    # Foto inserida e trim_photo_rows aplicado (1 par de foto -> legenda linha 56, sem 115 linhas vazias)
    assert ws_dia["C56"].value == "BOB-EXCEL-01"
    assert len(ws_dia._images) >= 1  # noqa: SLF001
    assert ws_dia.max_row < 70

    # Garantir ausência absoluta de #VALUE! ou fórmulas residuais
    for row in ws_dia.iter_rows(values_only=True):
        for val in row:
            if isinstance(val, str):
                assert val != "#VALUE!", f"Encontrado #VALUE! na planilha: {row}"
                assert not val.startswith("="), f"Fórmula residual encontrada: {val}"


@pytest.mark.asyncio
async def test_wave3_cgm_parse_xml_pdf_documentos_saldo_e_deficit(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _ws, _staff, _prest, obra = await _seed_wave3_env(db_session)
    headers = await _login_headers(client, "operador-w3@redepronta.com", "OperW3!123")

    # 1. Criar item no painel CGM (SAP-CABO12)
    res_p = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/painel",
        headers=headers,
        json={
            "codigo_sap": "SAP-CABO12",
            "descricao": "CABO ÓPTICO 12 FO",
            "unidade": "M",
            "orcado": 1000.0,
        },
    )
    assert res_p.status_code == 201, res_p.text
    painel_cabo = res_p.json()
    painel_cabo_id = painel_cabo["id"]

    # 2. Parse NF-e XML com namespace oficial
    nfe_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
      <NFe>
        <infNFe Id="NFe1234">
          <ide>
            <nNF>00012345</nNF>
            <dhEmi>2026-04-14T10:30:00-03:00</dhEmi>
          </ide>
          <emit>
            <xNome>PRYSMIAN TELECOM LTDA</xNome>
          </emit>
          <det nItem="1">
            <prod>
              <cProd>SAP-CABO12</cProd>
              <xProd>CABO OPTICO 12 FO</xProd>
              <uCom>M</uCom>
              <qCom>300.0000</qCom>
            </prod>
          </det>
          <det nItem="2">
            <prod>
              <cProd>SAP-ALCA</cProd>
              <xProd>ALCA PREFORMADA</xProd>
              <uCom>UND</uCom>
              <qCom>50</qCom>
            </prod>
          </det>
        </infNFe>
      </NFe>
    </nfeProc>"""

    res_xml = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/parse-documento",
        headers=headers,
        files={"file": ("nfe_12345.xml", nfe_xml, "application/xml")},
    )
    assert res_xml.status_code == 200, res_xml.text
    xml_data = res_xml.json()
    assert xml_data["formato"] == "xml"
    assert xml_data["numero_documento"] == "12345"
    assert xml_data["data_documento"] == "2026-04-14"
    assert xml_data["emitente"] == "PRYSMIAN TELECOM LTDA"
    assert xml_data["total_itens"] == 2
    assert xml_data["itens"][0]["painel_item_id"] == painel_cabo_id
    assert xml_data["itens"][0]["match_source"] == "painel_codigo"
    assert xml_data["itens"][0]["cadastrar_novo"] is False
    # SAP-ALCA existe no rdo_materiais_mestre mas ainda não no painel
    assert xml_data["itens"][1]["painel_item_id"] is None
    assert xml_data["itens"][1]["material_mestre_id"] is not None
    assert xml_data["itens"][1]["match_source"] == "mestre_codigo"

    # 3. Parse DANFE PDF real gerado via ReportLab (extraído via pypdfium2)
    pdf_bytes = _gerar_pdf_danfe_reportlab()
    res_pdf = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/parse-documento",
        headers=headers,
        files={"file": ("danfe_45678.pdf", pdf_bytes, "application/pdf")},
    )
    assert res_pdf.status_code == 200, res_pdf.text
    pdf_data = res_pdf.json()
    assert pdf_data["formato"] == "pdf"
    assert pdf_data["numero_documento"] == "45678"
    assert pdf_data["data_documento"] == "2026-04-15"
    assert "FURUKAWA" in pdf_data["emitente"].upper()
    assert pdf_data["total_itens"] == 2
    assert pdf_data["itens"][0]["painel_item_id"] == painel_cabo_id
    assert pdf_data["itens"][0]["item_nf_quantidade"] == 500.0
    assert pdf_data["itens"][1]["item_nf_codigo"] == "SAP-NOVO-PDF"
    assert pdf_data["itens"][1]["cadastrar_novo"] is True

    # 4. Validação de data_documento fora de 1990..2100 -> 400
    res_bad_date = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/documentos",
        headers=headers,
        json={
            "numero_documento": "NF-ERR",
            "tipo": "E1",
            "data_documento": "1985-01-01",
            "itens": [{"painel_item_id": painel_cabo_id, "quantidade": 100.0}],
        },
    )
    assert res_bad_date.status_code == 400, res_bad_date.text

    # 5. Registrar documento E1 (+300m) e documento DEV (-50m)
    res_doc_e1 = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/documentos",
        headers=headers,
        json={
            "numero_documento": "NF-12345",
            "tipo": "E1",
            "data_documento": "2026-04-14",
            "fornecedor": "PRYSMIAN",
            "itens": [{"painel_item_id": painel_cabo_id, "quantidade": 300.0}],
        },
    )
    assert res_doc_e1.status_code == 201, res_doc_e1.text
    doc_e1_id = res_doc_e1.json()["id"]

    res_doc_dev = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/documentos",
        headers=headers,
        json={
            "numero_documento": "DEV-001",
            "tipo": "DEV",
            "data_documento": "2026-04-15",
            "itens": [{"painel_item_id": painel_cabo_id, "quantidade": 50.0}],
        },
    )
    assert res_doc_dev.status_code == 201, res_doc_dev.text
    doc_dev_id = res_doc_dev.json()["id"]

    # 6. Aplicar 400m no RDO diário -> saldo = 300 - (50 + 400) = -150 -> deficitario = True!
    res_rdo = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-16",
        headers=headers,
        json={
            "trechos": [
                {
                    "secao": "lancamento",
                    "lote": "BOB-900",
                    "bobina": "12 FO",
                    "metro_inicio": 400.0,
                    "metro_fim": 0.0,
                }
            ],
            "recalcular_kits": True,
        },
    )
    assert res_rdo.status_code == 200, res_rdo.text
    mat_cabo_dia = next(
        m for m in res_rdo.json()["materiais_lancamento"] if m["codigo"] == "SAP-CABO12"
    )
    assert mat_cabo_dia["saldo_cgm"] == -150.0
    assert mat_cabo_dia["deficitario"] is True

    # Consultar painel CGM com filtro somente_deficitarios=true
    res_painel_def = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/cgm/painel?somente_deficitarios=true",
        headers=headers,
    )
    assert res_painel_def.status_code == 200, res_painel_def.text
    def_items = res_painel_def.json()
    assert len(def_items) == 1
    assert def_items[0]["e1"] == 300.0
    assert def_items[0]["dev"] == 50.0
    assert def_items[0]["aplicado"] == 400.0
    assert def_items[0]["saldo_atual"] == -150.0
    assert def_items[0]["deficitario"] is True

    # Listar movimentações filtrando por documento
    res_movs = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/cgm/movimentacoes?documento_fiscal_id={doc_e1_id}",
        headers=headers,
    )
    assert res_movs.status_code == 200, res_movs.text
    assert len(res_movs.json()) == 1
    assert res_movs.json()[0]["quantidade"] == 300.0

    # 7. Excluir documento DEV e conferir recálculo automático de dev=0 e saldo=-100
    res_del_dev = await client.delete(
        f"/api/v1/rdo/obras/{obra.id}/cgm/documentos/{doc_dev_id}",
        headers=headers,
    )
    assert res_del_dev.status_code == 200, res_del_dev.text

    res_painel_after = await client.get(
        f"/api/v1/rdo/obras/{obra.id}/cgm/painel?q=CABO12",
        headers=headers,
    )
    assert res_painel_after.status_code == 200
    item_after = res_painel_after.json()[0]
    assert item_after["dev"] == 0.0
    assert item_after["e1"] == 300.0
    assert item_after["saldo_atual"] == -100.0

    # PUT painel item para ajustar orcado
    res_upd_p = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/cgm/painel/{painel_cabo_id}",
        headers=headers,
        json={"orcado": 1500.0, "e2": 200.0},
    )
    assert res_upd_p.status_code == 200, res_upd_p.text
    assert res_upd_p.json()["orcado"] == 1500.0
    assert res_upd_p.json()["e_total"] == 500.0
    assert res_upd_p.json()["saldo_atual"] == 100.0
    assert res_upd_p.json()["deficitario"] is False


@pytest.mark.asyncio
async def test_wave3_prestador_zero_member_bloqueado_403(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _ws, _staff, _prest, obra = await _seed_wave3_env(db_session)
    prest_headers = await _login_headers(
        client, "prestador-w3@prestador.redepronta.com", "PrestW3!123"
    )

    rotas_bloqueadas = [
        ("GET", f"/api/v1/rdo/obras/{obra.id}/mensais"),
        ("GET", f"/api/v1/rdo/obras/{obra.id}/diarios"),
        ("GET", f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10"),
        ("GET", f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10/exportar-excel"),
        ("GET", f"/api/v1/rdo/obras/{obra.id}/cgm/painel"),
        ("GET", f"/api/v1/rdo/obras/{obra.id}/cgm/documentos"),
        ("GET", f"/api/v1/rdo/obras/{obra.id}/cgm/movimentacoes"),
    ]
    for method, url in rotas_bloqueadas:
        resp = await client.request(method, url, headers=prest_headers)
        assert resp.status_code == 403, f"Esperado 403 em {method} {url}, veio {resp.status_code}"
        assert resp.json()["error"] == "RDO_STAFF_REQUIRED"

    resp_put = await client.put(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10",
        headers=prest_headers,
        json={"observacoes": "tentativa prestador"},
    )
    assert resp_put.status_code == 403

    resp_recalc = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/diarios/2026-04-10/recalcular",
        headers=prest_headers,
    )
    assert resp_recalc.status_code == 403

    resp_doc = await client.post(
        f"/api/v1/rdo/obras/{obra.id}/cgm/documentos",
        headers=prest_headers,
        json={
            "numero_documento": "NF-999",
            "tipo": "E1",
            "data_documento": "2026-04-10",
            "itens": [{"codigo_sap": "SAP-X", "quantidade": 1.0}],
        },
    )
    assert resp_doc.status_code == 403
