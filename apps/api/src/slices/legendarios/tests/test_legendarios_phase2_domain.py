from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth.models import OAuthAccount, User
from src.slices.auth.service import create_tokens_for_user
from src.slices.legendarios.base_service import ensure_person_in_legendarios_group
from src.slices.legendarios.mcp import TOOLS_DEFINITIONS, execute_slice_tool
from src.slices.legendarios.models import (
    LegendarioBase,
    LegendarioCidade,
    LegendarioEvento,
    LegendarioEventoPessoa,
    LegendarioFormulario,
    LegendarioPresenca,
    LegendarioProfile,
    LegendarioServo,
    LegendarioSetor,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


async def _seed_ws_with_admin_and_member(
    db_session: AsyncSession,
) -> tuple[Workspace, LegendarioBase, User, PessoasPerson, str, User, PessoasPerson, str]:
    admin_user = User(
        id=uuid.uuid4(),
        email=f"admin-vdm-{uuid.uuid4().hex[:6]}@redepronta.com",
        full_name="ADMIN REDE PRONTA",
        is_active=True,
        is_superuser=False,
    )
    member_user = User(
        id=uuid.uuid4(),
        email=f"membro-vdm-{uuid.uuid4().hex[:6]}@redepronta.com",
        full_name="JOAO LEGENDARIO",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([admin_user, member_user])
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta",
        slug="rdp",
        owner_id=admin_user.id,
    )
    db_session.add(ws)
    await db_session.flush()

    base = LegendarioBase(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        nome="Vale das Mesas",
        slug="valedasmesas",
        cidade="Ipatinga",
        uf="MG",
        domains=["dev2.valedasmesas.com", "valedasmesas.com"],
        ativo=True,
        is_default=True,
    )
    db_session.add(base)
    await db_session.flush()

    # Somente staff corporativo possui WorkspaceMember; member_user NÃO tem WorkspaceMember
    db_session.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=admin_user.id,
            role=WorkspaceRole.OWNER,
            custom_role_key="administrador",
            allowed_modules=None,
        )
    )

    admin_person = PessoasPerson(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=admin_user.id,
        code=1,
        name="ADMIN VALE DAS MESAS",
        slug="admin-vale-das-mesas",
        doc_num="52998224725",
        pf_birth_date=date(1985, 1, 10),
        ct_mobile_phone="31999990001",
        addr_city="Ipatinga",
        addr_state="MG",
        is_user=True,
        is_contact=True,
    )
    member_person = PessoasPerson(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=member_user.id,
        code=2,
        name="JOAO LEGENDARIO",
        slug="joao-legendario",
        doc_num="11144477735",
        pf_birth_date=date(1992, 6, 20),
        ct_mobile_phone="31988887777",
        addr_city="Ipatinga",
        addr_state="MG",
        is_user=True,
        is_contact=True,
    )
    db_session.add_all([admin_person, member_person])
    await db_session.flush()

    db_session.add_all(
        [
            LegendarioProfile(
                workspace_id=ws.id,
                base_id=base.id,
                person_id=admin_person.id,
                papel="administrador",
                numero_id="1001",
                numero_patch_origem="oficial",
            ),
            LegendarioProfile(
                workspace_id=ws.id,
                base_id=base.id,
                person_id=member_person.id,
                papel="legendario",
            ),
        ]
    )
    await ensure_person_in_legendarios_group(db_session, ws.id, admin_person.id)
    await ensure_person_in_legendarios_group(db_session, ws.id, member_person.id)
    await db_session.commit()

    admin_tokens = await create_tokens_for_user(db_session, admin_user)
    member_tokens = await create_tokens_for_user(db_session, member_user)
    await db_session.commit()

    return (
        ws,
        base,
        admin_user,
        admin_person,
        admin_tokens.access_token,
        member_user,
        member_person,
        member_tokens.access_token,
    )


@pytest.mark.asyncio
async def test_phase2_site_cidades_igrejas_setores_merge_and_config(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, base, _au, _ap, admin_tok, _mu, member_person, member_tok = await _seed_ws_with_admin_and_member(db_session)

    cid1 = LegendarioCidade(nome="Ipatinga", uf="MG", codigo_ibge="3131307")
    cid2 = LegendarioCidade(nome="Coronel Fabriciano", uf="MG", codigo_ibge="3119401")
    db_session.add_all([cid1, cid2])

    ev_future = LegendarioEvento(
        workspace_id=ws.id,
        base_id=base.id,
        nome="MANADA VALE DAS MESAS",
        slug="manada-vale-das-mesas",
        tipo="manada",
        recorrente=True,
        recorrencia_dia_semana=6,
        recorrencia_hora_inicio="06:00",
        recorrencia_duracao_minutos=120,
        local="Parque Ipanema",
        cidade_id=cid1.id,
    )
    ev_top = LegendarioEvento(
        workspace_id=ws.id,
        base_id=base.id,
        nome="TOP 1286",
        slug="top-1286",
        tipo="top",
        numero_top=1286,
        data_inicio=datetime.now(UTC) + timedelta(days=5),
        cidade_id=cid1.id,
    )
    db_session.add_all([ev_future, ev_top])
    await db_session.commit()

    # Site Home & Cidades Search
    home = await client.get("/api/v1/legendarios/site/home")
    assert home.status_code == 200
    assert len(home.json()["eventos"]) == 2

    c_search = await client.get("/api/v1/legendarios/cidades/buscar?q=Ipatinga%20-%20MG")
    assert c_search.status_code == 200
    assert len(c_search.json()) == 1
    assert c_search.json()[0]["uf"] == "MG"

    auth_admin = {"Authorization": f"Bearer {admin_tok}"}
    auth_member = {"Authorization": f"Bearer {member_tok}"}

    # Membro comum bloqueado em configurações admin
    forbidden_cfg = await client.get("/api/v1/legendarios/dashboard/configuracoes", headers=auth_member)
    assert forbidden_cfg.status_code == 403

    # Igrejas CRUD + Merge
    i1 = await client.post(
        "/api/v1/legendarios/dashboard/configuracoes/igrejas",
        headers=auth_admin,
        json={"nome": "Igreja Batista Central", "cidade_id": str(cid1.id)},
    )
    i2 = await client.post(
        "/api/v1/legendarios/dashboard/configuracoes/igrejas",
        headers=auth_admin,
        json={"nome": "Batista Central Duplicada", "cidade_id": str(cid1.id)},
    )
    assert i1.status_code == 201 and i2.status_code == 201
    i1_id = i1.json()["igreja"]["id"]
    i2_id = i2.json()["igreja"]["id"]

    # Vincula member_person à i2 e depois mescla i2 -> i1
    att = await client.post(
        f"/api/v1/legendarios/dashboard/igrejas/{i2_id}/legendarios",
        headers=auth_admin,
        json={"users": [str(member_person.id)]},
    )
    assert att.status_code == 200

    merge_igr = await client.post(
        "/api/v1/legendarios/dashboard/configuracoes/igrejas/mesclar",
        headers=auth_admin,
        json={"target_id": i1_id, "source_ids": [i2_id]},
    )
    assert merge_igr.status_code == 200
    assert merge_igr.json()["merged_profiles_count"] >= 1

    prof_after = (
        await db_session.execute(
            select(LegendarioProfile).where(LegendarioProfile.person_id == member_person.id)
        )
    ).scalar_one()
    assert str(prof_after.igreja_id) == i1_id

    # Setores CRUD + Merge
    s1 = await client.post(
        "/api/v1/legendarios/dashboard/configuracoes/setores",
        headers=auth_admin,
        json={"nome": "Logística"},
    )
    s2 = await client.post(
        "/api/v1/legendarios/dashboard/configuracoes/setores",
        headers=auth_admin,
        json={"nome": "Logistica Dup"},
    )
    assert s1.status_code == 201 and s2.status_code == 201
    s1_id = s1.json()["setor"]["id"]
    s2_id = s2.json()["setor"]["id"]

    sv_create = await client.post(
        "/api/v1/legendarios/dashboard/servos",
        headers=auth_admin,
        json={
            "person_id": str(member_person.id),
            "evento_top_id": str(ev_top.id),
            "setor_id": s2_id,
            "funcao": "servo",
        },
    )
    assert sv_create.status_code == 201

    merge_set = await client.post(
        "/api/v1/legendarios/dashboard/configuracoes/setores/mesclar",
        headers=auth_admin,
        json={"target_id": s1_id, "source_ids": [s2_id]},
    )
    assert merge_set.status_code == 200
    assert merge_set.json()["merged_records_count"] == 1

    servo_row = (
        await db_session.execute(
            select(LegendarioServo).where(LegendarioServo.person_id == member_person.id)
        )
    ).scalar_one()
    assert str(servo_row.setor_id) == s1_id

    # Configurações — toggle módulos
    mod_res = await client.put(
        "/api/v1/legendarios/dashboard/configuracoes/modulos",
        headers=auth_admin,
        json={"modules": {"missoes": True, "patches": True}},
    )
    assert mod_res.status_code == 200
    assert mod_res.json()["dashboardModules"]["missoes"] is True


@pytest.mark.asyncio
async def test_phase2_events_presences_legacy_id_servos_patches_and_pdfs(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, _base, _au, admin_person, admin_tok, _mu, member_person, member_tok = await _seed_ws_with_admin_and_member(db_session)
    auth_admin = {"Authorization": f"Bearer {admin_tok}"}
    auth_member = {"Authorization": f"Bearer {member_tok}"}

    # Eventos CRUD (TOP + filho Servos)
    ev_top_res = await client.post(
        "/api/v1/legendarios/dashboard/eventos/store",
        headers=auth_admin,
        json={
            "nome": "TOP 1300 MONTANHA",
            "tipo": "top",
            "numero_top": 1300,
            "local": "Serra dos Cocais",
        },
    )
    assert ev_top_res.status_code == 201
    ev_top_id = ev_top_res.json()["evento"]["id"]

    ev_servos_res = await client.post(
        "/api/v1/legendarios/dashboard/eventos/store",
        headers=auth_admin,
        json={
            "nome": "SERVOS TOP 1300",
            "tipo": "servos",
            "evento_pai_id": ev_top_id,
        },
    )
    assert ev_servos_res.status_code == 201
    ev_servos_id = ev_servos_res.json()["evento"]["id"]

    # Presença com legacy_id para QR Codes impressos antigos
    pres_res = await client.post(
        "/api/v1/legendarios/dashboard/presenca/store",
        headers=auth_admin,
        json={
            "evento_id": ev_top_id,
            "legacy_id": 987,
            "status": True,
            "expiracao": 120,
            "descricao": "Check-in TOP 1300",
        },
    )
    assert pres_res.status_code == 201

    # Lookup público e status por legacy_id inteiro!
    qr_info = await client.get("/api/v1/legendarios/presenca/qrcode/987")
    assert qr_info.status_code == 200
    assert qr_info.json()["presenca"]["legacy_id"] == 987
    assert qr_info.json()["qrDataUri"].startswith("data:image/svg+xml;base64,")

    qr_status = await client.get("/api/v1/legendarios/presenca/qrcode/987/status")
    assert qr_status.status_code == 200
    assert qr_status.json()["active"] is True

    # Confirmação autenticada via legacy_id
    conf_res = await client.post(
        "/api/v1/legendarios/dashboard/presenca/confirm",
        headers=auth_member,
        json={"presenca_id": "987"},
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["hasConfirmed"] is True

    # Presença recorrente + gerar ocorrência por data
    ev_rec = await client.post(
        "/api/v1/legendarios/dashboard/eventos/store",
        headers=auth_admin,
        json={
            "nome": "ORACAO QUARTA",
            "tipo": "oracao",
            "recorrente": True,
            "recorrencia_dia_semana": 3,
            "recorrencia_hora_inicio": "06:00",
            "recorrencia_duracao_minutos": 90,
        },
    )
    assert ev_rec.status_code == 201
    ev_rec_id = ev_rec.json()["evento"]["id"]
    pres_rec = (
        await db_session.execute(
            select(LegendarioPresenca).where(
                LegendarioPresenca.evento_id == uuid.UUID(ev_rec_id),
                LegendarioPresenca.recorrente.is_(True),
            )
        )
    ).scalar_one()

    occ_res = await client.post(
        f"/api/v1/legendarios/dashboard/presenca/{pres_rec.id}/gerar-data",
        headers=auth_admin,
        json={"data_referencia": "25/12/2026", "abrir_agora": True, "expiracao": 60},
    )
    assert occ_res.status_code == 200

    # Patches: Número (com conflito contra 1001), 1º TOP (on-the-fly e bloqueio por presença), Serviço, Outros
    dup_num = await client.post(
        "/api/v1/legendarios/dashboard/patches/numero",
        headers=auth_member,
        json={"numero_id": "1001"},
    )
    assert dup_num.status_code == 422

    ok_num = await client.post(
        "/api/v1/legendarios/dashboard/patches/numero",
        headers=auth_member,
        json={"numero_id": "2040"},
    )
    assert ok_num.status_code == 200
    assert ok_num.json()["meusPatches"]["numero"]["numero_id"] == "2040"

    # Primeiro TOP já tem presença confirmada em ev_top_id -> aciona e deve bloquear remoção!
    claim_top = await client.post(
        "/api/v1/legendarios/dashboard/patches/primeiro-top",
        headers=auth_member,
        json={"evento_top_id": ev_top_id},
    )
    assert claim_top.status_code == 200
    assert claim_top.json()["meusPatches"]["primeiro_top"]["bloqueado_por_presenca"] is True

    rm_top_blocked = await client.delete(
        "/api/v1/legendarios/dashboard/patches/primeiro-top",
        headers=auth_member,
    )
    assert rm_top_blocked.status_code == 422

    # Serviço com criação on-the-fly de Setor + sincronização com evento filho servos
    claim_sv = await client.post(
        "/api/v1/legendarios/dashboard/patches/servicos",
        headers=auth_member,
        json={
            "novo_top": {"numero_top": 1350, "local": "Serra Azul"},
            "novo_setor_nome": "Intercessão",
            "funcao": "servo",
        },
    )
    assert claim_sv.status_code == 201
    sv_id = claim_sv.json()["meusPatches"]["servicos"][0]["id"]

    # Validação pela coordenação bloqueia remoção posterior
    val_res = await client.post(
        "/api/v1/legendarios/dashboard/patches/validar",
        headers=auth_admin,
        json={"tipo": "servico", "target_id": sv_id},
    )
    assert val_res.status_code == 200

    rm_sv_blocked = await client.delete(
        f"/api/v1/legendarios/dashboard/patches/servicos/{sv_id}",
        headers=auth_member,
    )
    assert rm_sv_blocked.status_code == 422

    # Outros Patches Catálogo + Claim + Remove
    cat_res = await client.post(
        "/api/v1/legendarios/dashboard/patches/catalogo",
        headers=auth_admin,
        json={"nome": "Caminhada da Fé", "categoria": "missao"},
    )
    assert cat_res.status_code == 201
    outro_id = cat_res.json()["gerenciamento"]["outrosTodos"][0]["id"]

    claim_outro = await client.post(
        f"/api/v1/legendarios/dashboard/patches/outros/{outro_id}/acionar",
        headers=auth_member,
        json={},
    )
    assert claim_outro.status_code == 200
    assert len(claim_outro.json()["meusPatches"]["outros"]) == 1

    rm_outro = await client.delete(
        f"/api/v1/legendarios/dashboard/patches/outros/{outro_id}/remover",
        headers=auth_member,
    )
    assert rm_outro.status_code == 200
    assert len(rm_outro.json()["meusPatches"]["outros"]) == 0

    # Verifica vínculo automático do evento filho servos quando servir no TOP 1300
    sv_1300 = await client.post(
        "/api/v1/legendarios/dashboard/patches/servicos",
        headers=auth_member,
        json={"evento_top_id": ev_top_id, "novo_setor_nome": "Eventos", "funcao": "coordenador"},
    )
    assert sv_1300.status_code == 201
    ev_servos_link = (
        await db_session.execute(
            select(LegendarioEventoPessoa).where(
                LegendarioEventoPessoa.evento_id == uuid.UUID(ev_servos_id),
                LegendarioEventoPessoa.person_id == member_person.id,
            )
        )
    ).scalar_one_or_none()
    assert ev_servos_link is not None

    # 3 PDFs via ReportLab + Segno
    pdf1 = await client.get("/api/v1/legendarios/presenca/qrcode/987/pdf")
    assert pdf1.status_code == 200
    assert pdf1.headers["content-type"] == "application/pdf"
    assert pdf1.content.startswith(b"%PDF-")

    pdf2 = await client.get(
        "/api/v1/legendarios/dashboard/presenca/987/relatorio-pdf",
        headers=auth_admin,
    )
    assert pdf2.status_code == 200
    assert pdf2.headers["content-type"] == "application/pdf"
    assert pdf2.content.startswith(b"%PDF-")

    pdf3 = await client.get(
        "/api/v1/legendarios/dashboard/relatorios/por-igreja/pdf",
        headers=auth_admin,
    )
    assert pdf3.status_code == 200
    assert pdf3.headers["content-type"] == "application/pdf"
    assert pdf3.content.startswith(b"%PDF-")

    # Perfil Unificado e Relatórios
    prof_res = await client.get(
        "/api/v1/legendarios/dashboard/perfil/joao-legendario",
        headers=auth_member,
    )
    assert prof_res.status_code == 200

    rel_res = await client.get("/api/v1/legendarios/dashboard/relatorios", headers=auth_admin)
    assert rel_res.status_code == 200
    assert rel_res.json()["totalLegendarios"] >= 2

    # MCP Tools read-only
    assert len(TOOLS_DEFINITIONS) == 4
    for tool_name, args in (
        ("search_legendarios", {"q": "JOAO"}),
        ("list_legendarios_events", {"tipo": "top"}),
        ("list_legendarios_servos", {}),
        ("get_legendario_patches", {"numero_id": "2040"}),
    ):
        res_mcp = await execute_slice_tool(tool_name, args, db_session, ws.id)
        assert not res_mcp.get("isError"), f"{tool_name} falhou: {res_mcp}"
        parsed = json.loads(res_mcp["content"][0]["text"])
        assert isinstance(parsed, dict)


@pytest.mark.asyncio
async def test_phase2_formularios_censos_and_legendarios_crud(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, base, _au, _ap, admin_tok, _mu, member_person, member_tok = await _seed_ws_with_admin_and_member(db_session)
    auth_admin = {"Authorization": f"Bearer {admin_tok}"}
    auth_member = {"Authorization": f"Bearer {member_tok}"}

    cid = LegendarioCidade(nome="Timóteo", uf="MG", codigo_ibge="3168705")
    top = LegendarioEvento(
        workspace_id=ws.id,
        base_id=base.id,
        nome="TOP 1100",
        slug="top-1100",
        tipo="top",
        numero_top=1100,
    )
    setor = LegendarioSetor(workspace_id=ws.id, nome="Segurança", nome_normalizado="seguranca")
    form = LegendarioFormulario(
        workspace_id=ws.id,
        base_id=base.id,
        slug="fmn",
        tipo="captura_numeros",
        titulo="Captura de Números FMN",
        is_open=True,
    )
    db_session.add_all([cid, top, setor, form])
    await db_session.commit()

    # Formulário público + resposta única por pessoa
    f_pub = await client.get("/api/v1/legendarios/form/fmn", headers=auth_member)
    assert f_pub.status_code == 200
    assert f_pub.json()["state"] == "ready"

    f_sub = await client.post(
        "/api/v1/legendarios/form/fmn/responder",
        headers=auth_member,
        json={"numero_id": "3344", "cpf": "111.444.777-35", "data_nascimento": "20/06/1992"},
    )
    assert f_sub.status_code == 200
    assert f_sub.json()["justSubmitted"] is True

    f_dup = await client.post(
        "/api/v1/legendarios/form/fmn/responder",
        headers=auth_member,
        json={"numero_id": "3344", "cpf": "111.444.777-35", "data_nascimento": "20/06/1992"},
    )
    assert f_dup.status_code == 422

    # Censo Igreja público
    c_igr_reg = await client.post(
        "/api/v1/legendarios/censo-igreja/registrar",
        json={
            "cpf": "39053344705",
            "nome": "NOVO PARTICIPANTE CENSO",
            "cidade_id": str(cid.id),
            "igreja_nome": "Igreja Nova Aliança",
            "telefone": "31977776666",
        },
    )
    assert c_igr_reg.status_code == 200
    assert c_igr_reg.json()["acao"] == "criado"

    c_igr_id = await client.post(
        "/api/v1/legendarios/censo-igreja/identificar",
        json={"cpf": "39053344705"},
    )
    assert c_igr_id.status_code == 200
    assert c_igr_id.json()["encontrado"] is True

    # Censo Servos público
    c_srv_reg = await client.post(
        "/api/v1/legendarios/censo-servos/registrar",
        json={
            "cpf": "11144477735",
            "atuacoes": [
                {"evento_top_id": str(top.id), "setor_id": str(setor.id), "funcao": "servo"}
            ],
        },
    )
    assert c_srv_reg.status_code == 200
    assert c_srv_reg.json()["total_registradas"] == 1

    # Busca + Desvincular Google
    search_res = await client.get(
        "/api/v1/legendarios/dashboard/legendarios/buscar?q=3344",
        headers=auth_admin,
    )
    assert search_res.status_code == 200
    assert len(search_res.json()["results"]) >= 1

    db_session.add(
        OAuthAccount(
            user_id=member_person.user_id,
            provider="google",
            provider_user_id="google-sub-unlink-test",
            provider_email="joao@gmail.com",
        )
    )
    await db_session.commit()

    unlink = await client.post(
        f"/api/v1/legendarios/dashboard/legendarios/{member_person.id}/desvincular-google",
        headers=auth_admin,
    )
    assert unlink.status_code == 200
    assert unlink.json()["user"]["google_id"] is None


@pytest.mark.asyncio
async def test_phase2_multi_base_and_corporate_rdp_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, base_vdm, _au, _ap, admin_tok, _mu, _mp, member_tok = await _seed_ws_with_admin_and_member(
        db_session
    )
    auth_admin = {"Authorization": f"Bearer {admin_tok}"}
    auth_member = {"Authorization": f"Bearer {member_tok}"}

    # Pessoa corporativa no workspace rdp SEM LegendarioProfile nem grupo LEGENDÁRIOS
    corp_person = PessoasPerson(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        code=999,
        name="FORNECEDOR CORPORATIVO RDP",
        slug="fornecedor-corporativo-rdp",
        doc_num="98765432100",
        pf_birth_date=date(1980, 2, 2),
        is_user=False,
        is_contact=True,
    )
    db_session.add(corp_person)
    await db_session.commit()

    # Portal member (sem WorkspaceMember) recebe 403 em rota corporativa de pessoas
    corp_denied = await client.get(
        f"/api/v1/workspaces/{ws.id}/pessoas/bootstrap", headers=auth_member
    )
    assert corp_denied.status_code == 403

    # Pessoa corporativa nunca vaza em listagem, busca, relatórios nem MCP
    admin_list = await client.get("/api/v1/legendarios/dashboard/legendarios", headers=auth_admin)
    assert admin_list.status_code == 200
    names_list = {item["name"] for item in admin_list.json()["legendarios"]}
    assert "FORNECEDOR CORPORATIVO RDP" not in names_list

    search_corp = await client.get(
        "/api/v1/legendarios/dashboard/legendarios/buscar?q=FORNECEDOR",
        headers=auth_admin,
    )
    assert search_corp.status_code == 200
    assert search_corp.json()["results"] == []

    rel_res = await client.get("/api/v1/legendarios/dashboard/relatorios", headers=auth_admin)
    assert rel_res.status_code == 200
    assert rel_res.json()["totalLegendarios"] == 2
    assert all(a["name"] != "FORNECEDOR CORPORATIVO RDP" for a in rel_res.json()["aniversariantes"])

    mcp_search = await execute_slice_tool("search_legendarios", {"q": "FORNECEDOR"}, db_session, ws.id)
    assert json.loads(mcp_search["content"][0]["text"])["total"] == 0

    # CRUD de Bases e isolamento de eventos por Base
    create_b2 = await client.post(
        "/api/v1/legendarios/bases",
        headers=auth_admin,
        json={
            "nome": "Betim Legendários",
            "slug": "betim",
            "cidade": "Betim",
            "uf": "MG",
            "domains": ["betim.valedasmesas.com"],
            "ativo": True,
        },
    )
    assert create_b2.status_code == 201, create_b2.text
    b2_id = create_b2.json()["base"]["id"]

    upd_b2 = await client.put(
        f"/api/v1/legendarios/bases/{b2_id}",
        headers=auth_admin,
        json={"descricao": "Base Regional Betim"},
    )
    assert upd_b2.status_code == 200
    assert upd_b2.json()["base"]["descricao"] == "Base Regional Betim"

    future_iso = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    ev_vdm = await client.post(
        f"/api/v1/legendarios/dashboard/eventos/store?base_id={base_vdm.id}",
        headers=auth_admin,
        json={"nome": "TOP 901 VDM", "tipo": "top", "numero_top": 901, "data_inicio": future_iso},
    )
    assert ev_vdm.status_code == 201

    ev_betim = await client.post(
        f"/api/v1/legendarios/dashboard/eventos/store?base_id={b2_id}",
        headers=auth_admin,
        json={"nome": "TOP 505 BETIM", "tipo": "top", "numero_top": 505, "data_inicio": future_iso},
    )
    assert ev_betim.status_code == 201

    home_vdm = await client.get(f"/api/v1/legendarios/site/home?base_id={base_vdm.id}")
    home_betim = await client.get(
        "/api/v1/legendarios/site/home",
        headers={"X-Forwarded-Host": "betim.valedasmesas.com"},
    )
    assert [e["nome"] for e in home_vdm.json()["eventos"]] == ["TOP 901 VDM"]
    assert [e["nome"] for e in home_betim.json()["eventos"]] == ["TOP 505 BETIM"]

    bases_list = await client.get("/api/v1/legendarios/bases", headers=auth_admin)
    assert bases_list.status_code == 200
    assert len(bases_list.json()["bases"]) == 2
