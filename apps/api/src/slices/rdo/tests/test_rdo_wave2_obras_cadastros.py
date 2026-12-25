from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasGroup, PessoasPerson, PessoasPersonGroupLink
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoMensal,
    RdoObra,
    RdoProjetoElemento,
    RdoUserProfile,
)
from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppInstance
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


async def _login_headers(client: AsyncClient, identifier: str, password: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _seed_wave2_actors(
    db_session: AsyncSession,
) -> tuple[Workspace, User, User, User, User]:
    admin = User(
        id=uuid.uuid4(),
        email="admin-w2@redepronta.com",
        hashed_password=get_password_hash("AdminW2!123"),
        full_name="ADMIN ONDA 2",
        is_active=True,
        is_superuser=False,
    )
    encarregado = User(
        id=uuid.uuid4(),
        email="encarregado-w2@redepronta.com",
        hashed_password=get_password_hash("EncarW2!123"),
        full_name="ENCARREGADO ONDA 2",
        is_active=True,
        is_superuser=False,
    )
    operador = User(
        id=uuid.uuid4(),
        email="operador-w2@redepronta.com",
        hashed_password=get_password_hash("OperW2!123"),
        full_name="OPERADOR ONDA 2",
        is_active=True,
        is_superuser=False,
    )
    prestador = User(
        id=uuid.uuid4(),
        email="prestador-w2@prestador.redepronta.com",
        hashed_password=get_password_hash("PrestW2!123"),
        full_name="PRESTADOR ONDA 2",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([admin, encarregado, operador, prestador])
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta",
        slug="rdp",
        owner_id=admin.id,
    )
    db_session.add(ws)
    await db_session.flush()

    db_session.add_all(
        [
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=admin.id,
                role=WorkspaceRole.OWNER,
                allowed_modules=None,
            ),
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=encarregado.id,
                role=WorkspaceRole.MEMBER,
                allowed_modules=["rdo"],
            ),
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=operador.id,
                role=WorkspaceRole.MEMBER,
                allowed_modules=["rdo"],
            ),
        ]
    )
    db_session.add_all(
        [
            RdoUserProfile(
                workspace_id=ws.id,
                user_id=admin.id,
                perfil="admin",
                login_alias="admin-w2",
                apelido_rdo="ADMIN",
                ativo=True,
            ),
            RdoUserProfile(
                workspace_id=ws.id,
                user_id=encarregado.id,
                perfil="encarregado",
                login_alias="encar-w2",
                apelido_rdo="ENCARREGADO",
                ativo=True,
            ),
            RdoUserProfile(
                workspace_id=ws.id,
                user_id=operador.id,
                perfil="operador",
                login_alias="oper-w2",
                apelido_rdo="OPERADOR",
                ativo=True,
            ),
            RdoUserProfile(
                workspace_id=ws.id,
                user_id=prestador.id,
                perfil="prestador",
                login_alias="prest-w2",
                apelido_rdo="PRESTADOR",
                ativo=True,
            ),
        ]
    )
    await db_session.commit()
    return ws, admin, encarregado, operador, prestador


@pytest.mark.asyncio
async def test_wave2_obras_crud_and_real_counters(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, _admin, _enc, _op, _prest = await _seed_wave2_actors(db_session)
    admin_headers = await _login_headers(client, "admin-w2@redepronta.com", "AdminW2!123")
    op_headers = await _login_headers(client, "operador-w2@redepronta.com", "OperW2!123")

    # 1. Criar obra
    res_create = await client.post(
        "/api/v1/rdo/obras",
        headers=admin_headers,
        json={
            "nome": "(BNDES) Parauapebas - PA",
            "codigo_projeto": "BNDES-PBS-01",
            "eps": "REDE PRONTA",
            "codigo_deposito": "DEP-01",
            "ticket_padrao": "TCK-900",
            "data_inicio": "2026-01-10",
            "data_inicio_manual": True,
        },
    )
    assert res_create.status_code == 201, res_create.text
    obra_data = res_create.json()
    obra_id = uuid.UUID(obra_data["id"])
    assert obra_data["nome"] == "(BNDES) Parauapebas - PA"
    assert obra_data["ativa"] is True
    assert obra_data["total_dias_rdo"] == 0

    # 2. Popular dados reais para conferir contadores e meses_disponiveis ordenados desc
    mensal_jan = RdoMensal(workspace_id=ws.id, obra_id=obra_id, ano=2026, mes=1, ticket="T1")
    mensal_mar = RdoMensal(workspace_id=ws.id, obra_id=obra_id, ano=2026, mes=3, ticket="T3")
    db_session.add_all([mensal_jan, mensal_mar])
    await db_session.flush()

    db_session.add_all(
        [
            RdoDiario(workspace_id=ws.id, obra_id=obra_id, rdo_mensal_id=mensal_jan.id, data="2026-01-12", dia=12),
            RdoDiario(workspace_id=ws.id, obra_id=obra_id, rdo_mensal_id=mensal_mar.id, data="2026-03-05", dia=5),
            RdoDiario(workspace_id=ws.id, obra_id=obra_id, data="2026-02-20", dia=20),
            RdoProjetoElemento(workspace_id=ws.id, obra_id=obra_id, codigo="CTO-01", tipo="CTO", status_conferencia="aprovado"),
            RdoProjetoElemento(workspace_id=ws.id, obra_id=obra_id, codigo="CTO-02", tipo="CTO", status_conferencia="conciliado"),
            RdoProjetoElemento(workspace_id=ws.id, obra_id=obra_id, codigo="CTO-03", tipo="CTO", status_conferencia="reprovado"),
            RdoProjetoElemento(workspace_id=ws.id, obra_id=obra_id, codigo="CTO-04", tipo="CTO", status_conferencia=None),
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra_id,
                arquivo_nome="foto1.jpg",
                arquivo_path_legado="/tmp/foto1.jpg",
                hash_md5="md5_1",
                excluida=False,
            ),
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra_id,
                arquivo_nome="foto2.jpg",
                arquivo_path_legado="/tmp/foto2.jpg",
                hash_md5="md5_2",
                excluida=False,
            ),
            RdoEvidencia(
                workspace_id=ws.id,
                obra_id=obra_id,
                arquivo_nome="foto_del.jpg",
                arquivo_path_legado="/tmp/foto_del.jpg",
                hash_md5="md5_del",
                excluida=True,
            ),
        ]
    )
    await db_session.commit()

    # 3. GET /obras (staff operador pode consultar)
    res_list = await client.get("/api/v1/rdo/obras", headers=op_headers)
    assert res_list.status_code == 200, res_list.text
    obras = res_list.json()
    assert len(obras) == 1
    item = obras[0]
    assert item["total_dias_rdo"] == 3
    assert item["total_elementos"] == 4
    assert item["total_elementos_conciliados"] == 2
    assert item["total_elementos_reprovados"] == 1
    assert item["total_evidencias"] == 2
    assert [(m["ano"], m["mes"]) for m in item["meses_disponiveis"]] == [
        (2026, 3),
        (2026, 2),
        (2026, 1),
    ]
    assert item["meses_disponiveis"][0]["label"] == "Mar/2026"

    # 4. PUT /obras/{id} (admin)
    res_upd = await client.put(
        f"/api/v1/rdo/obras/{obra_id}",
        headers=admin_headers,
        json={"eps": "MR FIBER ATUALIZADA", "ticket_padrao": "TCK-999"},
    )
    assert res_upd.status_code == 200, res_upd.text
    assert res_upd.json()["eps"] == "MR FIBER ATUALIZADA"
    assert res_upd.json()["ticket_padrao"] == "TCK-999"
    assert res_upd.json()["codigo_projeto"] == "BNDES-PBS-01"

    # 5. DELETE /obras/{id} marca ativa=False (soft delete)
    res_del = await client.delete(f"/api/v1/rdo/obras/{obra_id}", headers=admin_headers)
    assert res_del.status_code == 200, res_del.text
    assert res_del.json()["ativa"] is False

    obra_db = (await db_session.execute(select(RdoObra).where(RdoObra.id == obra_id))).scalar_one()
    assert obra_db.ativa is False


@pytest.mark.asyncio
async def test_wave2_obras_slug_unico_e_validado(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _seed_wave2_actors(db_session)
    admin_headers = await _login_headers(client, "admin-w2@redepronta.com", "AdminW2!123")

    res_ok = await client.post(
        "/api/v1/rdo/obras", headers=admin_headers, json={"nome": "Rondon do Pará", "slug": " RNP "}
    )
    assert res_ok.status_code == 201, res_ok.text
    assert res_ok.json()["slug"] == "rnp"

    res_dup = await client.post(
        "/api/v1/rdo/obras", headers=admin_headers, json={"nome": "Outra", "slug": "rnp"}
    )
    assert res_dup.status_code == 409
    assert res_dup.json()["error"] == "RDO_DUPLICATE_OBRA_SLUG"

    res_bad = await client.post(
        "/api/v1/rdo/obras", headers=admin_headers, json={"nome": "Outra", "slug": "a-b"}
    )
    assert res_bad.status_code == 400
    assert res_bad.json()["error"] == "RDO_INVALID_OBRA_SLUG"

    # Atualizar a própria obra mantendo o mesmo slug não conflita consigo mesma.
    obra_id = res_ok.json()["id"]
    res_upd = await client.put(
        f"/api/v1/rdo/obras/{obra_id}", headers=admin_headers, json={"slug": "rnp", "nome": "Rondon"}
    )
    assert res_upd.status_code == 200, res_upd.text


@pytest.mark.asyncio
async def test_wave2_catalogos_grades_cabos_lotes_e_kits(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _seed_wave2_actors(db_session)
    admin_headers = await _login_headers(client, "admin-w2@redepronta.com", "AdminW2!123")
    op_headers = await _login_headers(client, "operador-w2@redepronta.com", "OperW2!123")

    # 1. Materiais Mestre + 409 duplicado
    r_mat1 = await client.post(
        "/api/v1/rdo/cadastros/materiais-mestre",
        headers=admin_headers,
        json={"codigo_sap": "10020030", "descricao": "ALCA PREFORMADA 12F", "unidade": "UND"},
    )
    assert r_mat1.status_code == 201, r_mat1.text
    mat1_id = r_mat1.json()["id"]

    r_mat_dup = await client.post(
        "/api/v1/rdo/cadastros/materiais-mestre",
        headers=admin_headers,
        json={"codigo_sap": "10020030", "descricao": "DUPLICADO", "unidade": "UND"},
    )
    assert r_mat_dup.status_code == 409

    r_mat2 = await client.post(
        "/api/v1/rdo/cadastros/materiais-mestre",
        headers=admin_headers,
        json={"codigo_sap": "10020040", "descricao": "CONJUNTO DE ANCORAGEM", "unidade": "KIT"},
    )
    assert r_mat2.status_code == 201
    mat2_id = r_mat2.json()["id"]

    r_mat_list = await client.get(
        "/api/v1/rdo/cadastros/materiais-mestre?q=ALCA&ativo=true",
        headers=op_headers,
    )
    assert r_mat_list.status_code == 200
    assert len(r_mat_list.json()) == 1

    r_mat_upd = await client.put(
        f"/api/v1/rdo/cadastros/materiais-mestre/{mat1_id}",
        headers=admin_headers,
        json={"descricao": "ALCA PREFORMADA 12F REFORCADA"},
    )
    assert r_mat_upd.status_code == 200
    assert r_mat_upd.json()["descricao"] == "ALCA PREFORMADA 12F REFORCADA"

    # 2. Serviços Mestre LPU + 409 duplicado
    r_svc1 = await client.post(
        "/api/v1/rdo/cadastros/servicos-mestre",
        headers=admin_headers,
        json={"codigo_lpu": "1.2.03", "descricao": "LANCAMENTO DE CABO AS 12F", "unidade": "M"},
    )
    assert r_svc1.status_code == 201, r_svc1.text
    svc1_id = r_svc1.json()["id"]

    r_svc_dup = await client.post(
        "/api/v1/rdo/cadastros/servicos-mestre",
        headers=admin_headers,
        json={"codigo_lpu": "1.2.03", "descricao": "OUTRO", "unidade": "M"},
    )
    assert r_svc_dup.status_code == 409

    r_svc2 = await client.post(
        "/api/v1/rdo/cadastros/servicos-mestre",
        headers=admin_headers,
        json={"codigo_lpu": "2.1.01", "descricao": "FUSAO DE FIBRA OPTICA", "unidade": "UND"},
    )
    assert r_svc2.status_code == 201

    r_svc_list = await client.get("/api/v1/rdo/cadastros/servicos-mestre?q=FUSAO", headers=op_headers)
    assert r_svc_list.status_code == 200
    assert len(r_svc_list.json()) == 1

    # 3. Grade de Materiais
    r_mg = await client.post(
        "/api/v1/rdo/cadastros/materiais-grade",
        headers=admin_headers,
        json={
            "tipo": "lancamento",
            "excel_row": 24,
            "col_qtd": "H",
            "codigo_sap": "10020030",
            "descricao": "ALCA PREFORMADA 12F REFORCADA",
            "unidade": "UND",
        },
    )
    assert r_mg.status_code == 201, r_mg.text
    mg_id = r_mg.json()["id"]
    assert r_mg.json()["material_mestre_id"] == mat1_id

    # 4. Grade de Serviços + reconciliação in-place de materiais vinculados
    r_sg = await client.post(
        "/api/v1/rdo/cadastros/servicos-grade",
        headers=admin_headers,
        json={
            "tipo": "fusao",
            "excel_row": 15,
            "col_qtd": "G",
            "lpu": "2.1.01",
            "descricao": "FUSAO DE FIBRA OPTICA",
            "unidade": "UND",
            "materiais_vinculados": [{"codigo_sap": "10020030", "quantidade": 2.0}],
        },
    )
    assert r_sg.status_code == 201, r_sg.text
    sg_data = r_sg.json()
    sg_id = sg_data["id"]
    assert len(sg_data["materiais_vinculados"]) == 1
    first_link_id = sg_data["materiais_vinculados"][0]["id"]

    # Reconcilia in-place: mantém 10020030 (alterando quantidade -> preserva ID) e adiciona 10020040
    r_sg_mats = await client.put(
        f"/api/v1/rdo/cadastros/servicos-grade/{sg_id}/materiais",
        headers=admin_headers,
        json={
            "materiais": [
                {"codigo_sap": "10020030", "quantidade": 5.0, "ordem": 1},
                {"codigo_sap": "10020040", "quantidade": 1.0, "ordem": 2},
            ]
        },
    )
    assert r_sg_mats.status_code == 200, r_sg_mats.text
    links = r_sg_mats.json()["materiais_vinculados"]
    assert len(links) == 2
    assert links[0]["id"] == first_link_id
    assert links[0]["quantidade"] == 5.0
    assert links[1]["codigo_sap"] == "10020040"
    assert links[1]["material_mestre_id"] == mat2_id

    # 5. Tipos de Cabo e Lotes (Bobinas)
    r_tc = await client.post(
        "/api/v1/rdo/cadastros/tipos-cabo",
        headers=admin_headers,
        json={
            "nome": "CABO AS 12F",
            "categoria": "cabo",
            "servico_lpu": "1.2.03",
            "materiais": [{"codigo_sap": "10020030"}],
        },
    )
    assert r_tc.status_code == 201, r_tc.text
    tc_id = r_tc.json()["id"]
    assert r_tc.json()["servico_mestre_id"] == svc1_id
    assert len(r_tc.json()["materiais"]) == 1

    r_lote = await client.post(
        "/api/v1/rdo/cadastros/lotes-cabo",
        headers=admin_headers,
        json={"lote": "BOB-2026-001", "tipo_cabo_id": tc_id},
    )
    assert r_lote.status_code == 201, r_lote.text
    lote_id = r_lote.json()["id"]
    assert r_lote.json()["tipo_cabo_nome"] == "CABO AS 12F"

    # 6. Kit Fusão
    r_kf = await client.post(
        "/api/v1/rdo/cadastros/kits-fusao",
        headers=admin_headers,
        json={
            "elemento": "CTO 16P",
            "categoria": "CTO",
            "servico_lpu": "2.1.01",
            "qtd_servico": 1.0,
            "materiais": [{"codigo_sap": "10020030", "quantidade": 2.0}],
            "servicos": [{"servico_lpu": "2.1.01", "quantidade": 12.0}],
        },
    )
    assert r_kf.status_code == 201, r_kf.text
    kf_id = r_kf.json()["id"]
    assert len(r_kf.json()["materiais"]) == 1
    assert len(r_kf.json()["servicos"]) == 1

    # 7. Kit Lançamento com vao_metros e considera_vao
    r_kl = await client.post(
        "/api/v1/rdo/cadastros/kits-lancamento",
        headers=admin_headers,
        json={
            "elemento": "LANCAMENTO AS12",
            "categoria": "CABO",
            "vao_metros": 45.0,
            "servico_lpu": "1.2.03",
            "materiais": [
                {"codigo_sap": "10020030", "quantidade": 2.0, "considera_vao": True},
                {"codigo_sap": "10020040", "quantidade": 1.0, "considera_vao": False},
            ],
            "servicos": [
                {"servico_lpu": "1.2.03", "quantidade": 1.0, "considera_vao": True},
            ],
        },
    )
    assert r_kl.status_code == 201, r_kl.text
    kl_data = r_kl.json()
    kl_id = kl_data["id"]
    assert kl_data["vao_metros"] == 45.0
    assert kl_data["materiais"][0]["considera_vao"] is True
    assert kl_data["materiais"][1]["considera_vao"] is False
    assert kl_data["servicos"][0]["considera_vao"] is True

    # Atualiza vao_metros e inverte considera_vao
    r_kl_upd = await client.put(
        f"/api/v1/rdo/cadastros/kits-lancamento/{kl_id}",
        headers=admin_headers,
        json={
            "vao_metros": 50.0,
            "materiais": [{"codigo_sap": "10020030", "quantidade": 3.0, "considera_vao": False}],
        },
    )
    assert r_kl_upd.status_code == 200, r_kl_upd.text
    assert r_kl_upd.json()["vao_metros"] == 50.0
    assert len(r_kl_upd.json()["materiais"]) == 1
    assert r_kl_upd.json()["materiais"][0]["considera_vao"] is False

    # 8. Exclusões limpas
    assert (await client.delete(f"/api/v1/rdo/cadastros/kits-lancamento/{kl_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/kits-fusao/{kf_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/lotes-cabo/{lote_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/tipos-cabo/{tc_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/servicos-grade/{sg_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/materiais-grade/{mg_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/servicos-mestre/{svc1_id}", headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/api/v1/rdo/cadastros/materiais-mestre/{mat1_id}", headers=admin_headers)).status_code == 200


@pytest.mark.asyncio
async def test_wave2_pessoas_zero_member_prices_password_and_whatsapp_grupos(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, _admin, _enc, _op, _prest = await _seed_wave2_actors(db_session)

    # Pré-cadastra uma obra, uma PessoasPerson existente (para testar reconciliação por DDD+8)
    # e uma conversa de grupo @g.us na fatia whatsapp
    obra = RdoObra(workspace_id=ws.id, nome="(BNDES) Marabá", ativa=True)
    existing_person = PessoasPerson(
        workspace_id=ws.id,
        code=10,
        name="JOSE CARLOS DA SILVA",
        slug="jose-carlos-silva",
        ct_whatsapp_phone="(91) 99010-7002",
        is_contact=True,
    )
    wa_inst = WhatsAppInstance(
        workspace_id=ws.id,
        name="rdo-main",
        status="connected",
        webhook_secret="sec123",
    )
    db_session.add_all([obra, existing_person, wa_inst])
    await db_session.flush()

    wa_group_conv = WhatsAppConversation(
        workspace_id=ws.id,
        instance_id=wa_inst.id,
        contact_phone="120363049999@g.us",
        contact_name="EQUIPE FUSAO MARABA",
        code="#G001",
        status="active",
    )
    wa_dm_conv = WhatsAppConversation(
        workspace_id=ws.id,
        instance_id=wa_inst.id,
        contact_phone="5591990107002",
        contact_name="CONTATO PRIVADO",
        code="#D001",
        status="active",
    )
    db_session.add_all([wa_group_conv, wa_dm_conv])
    await db_session.commit()

    admin_headers = await _login_headers(client, "admin-w2@redepronta.com", "AdminW2!123")
    op_headers = await _login_headers(client, "operador-w2@redepronta.com", "OperW2!123")

    # 1. Rejeita preço negativo com HTTP 400 na criação
    r_neg_create = await client.post(
        "/api/v1/rdo/cadastros/pessoas",
        headers=admin_headers,
        json={
            "nome_civil": "JOSE CARLOS DA SILVA",
            "apelido_rdo": "ZE CARLOS",
            "whatsapp": "+55 91 9010-7002",
            "preco_cto": -10.0,
        },
    )
    assert r_neg_create.status_code == 400
    assert r_neg_create.json()["error"] == "RDO_INVALID_PRICE"

    # 2. Cria prestador reconciliando a PessoasPerson existente pelo telefone sem 9º dígito
    r_create = await client.post(
        "/api/v1/rdo/cadastros/pessoas",
        headers=admin_headers,
        json={
            "nome_civil": "JOSE CARLOS DA SILVA",
            "apelido_rdo": "ZE CARLOS",
            "email": "zecarlos@prestador.redepronta.com",
            "login_alias": "zecarlos",
            "whatsapp": "+55 91 9010-7002",
            "senha": "SenhaInicial123!",
            "obra_ids": [str(obra.id)],
            "preco_cto": 90.0,
            "preco_sp": 45.0,
            "preco_lr": 30.0,
            "preco_fusao": 12.5,
            "preco_metro_lancamento": 1.25,
        },
    )
    assert r_create.status_code == 201, r_create.text
    created = r_create.json()
    profile_id = created["id"]
    user_id = uuid.UUID(created["user_id"])
    assert created["person_id"] == str(existing_person.id)
    assert created["preco_cto"] == 90.0
    assert created["preco_fusao"] == 12.5
    assert len(created["obras"]) == 1

    # Confirma Zero-Member: ausência em workspace_members
    wm = (
        await db_session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    assert wm is None

    # Confirma vínculo automático no grupo PRESTADORES RDO
    grp = (
        await db_session.execute(
            select(PessoasGroup).where(
                PessoasGroup.workspace_id == ws.id,
                PessoasGroup.name == "PRESTADORES RDO",
            )
        )
    ).scalar_one_or_none()
    assert grp is not None
    link = (
        await db_session.execute(
            select(PessoasPersonGroupLink).where(
                PessoasPersonGroupLink.workspace_id == ws.id,
                PessoasPersonGroupLink.person_id == existing_person.id,
                PessoasPersonGroupLink.group_id == grp.id,
            )
        )
    ).scalar_one_or_none()
    assert link is not None

    # 3. GET /cadastros/pessoas: admin vê tarifas, operador recebe tarifas None
    r_list_adm = await client.get("/api/v1/rdo/cadastros/pessoas?q=zecarlos", headers=admin_headers)
    assert r_list_adm.status_code == 200
    assert r_list_adm.json()[0]["preco_cto"] == 90.0

    r_list_op = await client.get("/api/v1/rdo/cadastros/pessoas?q=zecarlos", headers=op_headers)
    assert r_list_op.status_code == 200
    assert r_list_op.json()[0]["preco_cto"] is None
    assert r_list_op.json()[0]["preco_fusao"] is None

    # 4. Edição parcial: preserva tarifas omitidas e limpa preco_lr com null
    r_upd = await client.put(
        f"/api/v1/rdo/cadastros/pessoas/{profile_id}",
        headers=admin_headers,
        json={
            "apelido_rdo": "ZE CARLOS FUSAO",
            "preco_lr": None,
            "nova_senha": "NovaSenhaForte999!",
        },
    )
    assert r_upd.status_code == 200, r_upd.text
    upd = r_upd.json()
    assert upd["apelido_rdo"] == "ZE CARLOS FUSAO"
    assert upd["preco_cto"] == 90.0
    assert upd["preco_sp"] == 45.0
    assert upd["preco_lr"] is None
    assert upd["preco_fusao"] == 12.5
    assert upd["preco_metro_lancamento"] == 1.25

    # 5. Rejeita preço negativo com HTTP 400 na edição
    r_neg_upd = await client.put(
        f"/api/v1/rdo/cadastros/pessoas/{profile_id}",
        headers=admin_headers,
        json={"preco_fusao": -0.5},
    )
    assert r_neg_upd.status_code == 400
    assert r_neg_upd.json()["error"] == "RDO_INVALID_PRICE"

    # 6. Troca de senha funciona no /api/v1/rdo/auth/login (e senha antiga falha)
    r_old_login = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "zecarlos", "password": "SenhaInicial123!"},
    )
    assert r_old_login.status_code == 401

    r_new_login = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "zecarlos", "password": "NovaSenhaForte999!"},
    )
    assert r_new_login.status_code == 200, r_new_login.text
    assert r_new_login.json()["rdo_profile"]["perfil"] == "prestador"

    # 7. Consulta somente-leitura de grupos WhatsApp (@g.us) e vínculo/remoção no prestador
    r_wa = await client.get("/api/v1/rdo/cadastros/whatsapp-grupos", headers=op_headers)
    assert r_wa.status_code == 200, r_wa.text
    wa_list = r_wa.json()
    assert len(wa_list) == 1
    assert wa_list[0]["group_jid"] == "120363049999@g.us"
    assert wa_list[0]["group_name"] == "EQUIPE FUSAO MARABA"

    r_add_grp = await client.post(
        f"/api/v1/rdo/cadastros/pessoas/{profile_id}/grupos",
        headers=admin_headers,
        json={
            "obra_id": str(obra.id),
            "secao": "fusao",
            "group_jid": "120363049999@g.us",
            "group_name": "EQUIPE FUSAO MARABA",
            "instance_name": "rdo-main",
        },
    )
    assert r_add_grp.status_code == 201, r_add_grp.text
    grupo_id = r_add_grp.json()["id"]

    r_del_grp = await client.delete(
        f"/api/v1/rdo/cadastros/pessoas/{profile_id}/grupos/{grupo_id}",
        headers=admin_headers,
    )
    assert r_del_grp.status_code == 200


@pytest.mark.asyncio
async def test_wave2_usuarios_equipe_interna_e_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, _admin, _enc, _op, _prest = await _seed_wave2_actors(db_session)
    admin_headers = await _login_headers(client, "admin-w2@redepronta.com", "AdminW2!123")
    enc_headers = await _login_headers(client, "encarregado-w2@redepronta.com", "EncarW2!123")
    op_headers = await _login_headers(client, "operador-w2@redepronta.com", "OperW2!123")
    prest_headers = await _login_headers(client, "prestador-w2@prestador.redepronta.com", "PrestW2!123")

    # 1. Admin cria usuário interno (encarregado) sincronizado com users + workspace_members(allowed_modules=["rdo"])
    r_u = await client.post(
        "/api/v1/rdo/cadastros/usuarios",
        headers=admin_headers,
        json={
            "nome": "CARLOS ENCARREGADO",
            "email": "carlos.encar@redepronta.com",
            "senha": "Carlos123!",
            "perfil": "encarregado",
            "login_alias": "carlos-encar",
            "apelido_rdo": "CARLOS",
        },
    )
    assert r_u.status_code == 201, r_u.text
    u_data = r_u.json()
    u_profile_id = u_data["id"]
    assert u_data["perfil"] == "encarregado"
    assert u_data["allowed_modules"] == ["rdo"]
    assert u_data["workspace_role"] == "member"

    # Atualiza perfil + senha e testa login com nova senha
    r_u_upd = await client.put(
        f"/api/v1/rdo/cadastros/usuarios/{u_profile_id}",
        headers=admin_headers,
        json={"perfil": "operador", "nova_senha": "CarlosNova456!"},
    )
    assert r_u_upd.status_code == 200, r_u_upd.text
    assert r_u_upd.json()["perfil"] == "operador"

    r_u_login = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "carlos-encar", "password": "CarlosNova456!"},
    )
    assert r_u_login.status_code == 200

    # 2. RBAC: operador, encarregado e prestador recebem 403 em mutações de obras e cadastros
    for non_admin_headers in (op_headers, enc_headers, prest_headers):
        assert (
            await client.post(
                "/api/v1/rdo/obras",
                headers=non_admin_headers,
                json={"nome": "OBRA PROIBIDA"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/rdo/cadastros/materiais-mestre",
                headers=non_admin_headers,
                json={"codigo_sap": "999", "descricao": "X"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/rdo/cadastros/servicos-mestre",
                headers=non_admin_headers,
                json={"codigo_lpu": "9.9.99", "descricao": "X"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/rdo/cadastros/pessoas",
                headers=non_admin_headers,
                json={"nome_civil": "BLOQUEADO"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/rdo/cadastros/usuarios",
                headers=non_admin_headers,
                json={
                    "nome": "X",
                    "email": "x@x.com",
                    "senha": "Password1!",
                    "perfil": "operador",
                },
            )
        ).status_code == 403

    # 3. Prestador recebe 403 também nos GETs de obras e cadastros
    for get_path in (
        "/api/v1/rdo/obras",
        "/api/v1/rdo/cadastros/materiais-mestre",
        "/api/v1/rdo/cadastros/servicos-mestre",
        "/api/v1/rdo/cadastros/materiais-grade",
        "/api/v1/rdo/cadastros/servicos-grade",
        "/api/v1/rdo/cadastros/pessoas",
        "/api/v1/rdo/cadastros/whatsapp-grupos",
        "/api/v1/rdo/cadastros/tipos-cabo",
        "/api/v1/rdo/cadastros/lotes-cabo",
        "/api/v1/rdo/cadastros/kits-fusao",
        "/api/v1/rdo/cadastros/kits-lancamento",
        "/api/v1/rdo/cadastros/usuarios",
    ):
        assert (await client.get(get_path, headers=prest_headers)).status_code == 403

    # 4. Encarregado e Operador recebem 200 nos GETs de cadastros
    assert (await client.get("/api/v1/rdo/cadastros/usuarios", headers=enc_headers)).status_code == 200
    assert (await client.get("/api/v1/rdo/cadastros/usuarios", headers=op_headers)).status_code == 200
