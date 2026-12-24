from __future__ import annotations

import hashlib
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.rdo.deps import normalize_br_phone_key
from src.slices.rdo.models import RdoObra, RdoPessoaObra, RdoUserProfile
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole

EXPECTED_RDO_TABLES = {
    "rdo_obras",
    "rdo_user_profiles",
    "rdo_pessoa_obras",
    "rdo_pessoa_obra_grupos",
    "rdo_materiais_mestre",
    "rdo_materiais_grade",
    "rdo_servicos_mestre",
    "rdo_servicos_grade",
    "rdo_servicos_grade_materiais",
    "rdo_tipos_cabo",
    "rdo_tipos_cabo_materiais",
    "rdo_lotes_cabo",
    "rdo_kits_fusao",
    "rdo_kits_fusao_materiais",
    "rdo_kits_fusao_servicos",
    "rdo_kits_lancamento",
    "rdo_kits_lancamento_materiais",
    "rdo_kits_lancamento_servicos",
    "rdo_projeto_elementos",
    "rdo_projeto_elementos_historico",
    "rdo_mensais",
    "rdo_diarios",
    "rdo_valores",
    "rdo_trechos",
    "rdo_painel_itens",
    "rdo_documentos_fiscais",
    "rdo_movimentacoes_materiais",
    "rdo_whatsapp_importacoes",
    "rdo_evidencias",
    "rdo_sync_state",
}


async def _seed_rdo_workspace(db_session: AsyncSession) -> tuple[Workspace, User, RdoObra, RdoObra]:
    owner = User(
        id=uuid.uuid4(),
        email="admin-rdo@redepronta.com",
        hashed_password=get_password_hash("AdminSenha123!"),
        full_name="ADMINISTRADOR RDO",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(owner)
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta",
        slug="rdp",
        owner_id=owner.id,
    )
    db_session.add(ws)
    await db_session.flush()

    db_session.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=owner.id,
            role=WorkspaceRole.OWNER,
            allowed_modules=None,
        )
    )
    db_session.add(
        RdoUserProfile(
            workspace_id=ws.id,
            user_id=owner.id,
            perfil="admin",
            login_alias="admin-rdo",
            apelido_rdo="ADMIN",
            ativo=True,
        )
    )

    obra1 = RdoObra(
        workspace_id=ws.id,
        nome="(BNDES) Tucuruí - PA",
        codigo_projeto="BNDES-TUU-01",
        eps="MR. FIBER",
        ativa=True,
        legacy_id=2,
    )
    obra2 = RdoObra(
        workspace_id=ws.id,
        nome="(BNDES) Dom Eliseu",
        codigo_projeto="BNDES-DE",
        eps="MR FIBER",
        ativa=True,
        legacy_id=4,
    )
    db_session.add_all([obra1, obra2])
    await db_session.commit()
    return ws, owner, obra1, obra2


def test_normalize_br_phone_key_variants() -> None:
    assert normalize_br_phone_key("+55 (91) 99010-7002") == "9190107002"
    assert normalize_br_phone_key("9190107002") == "9190107002"
    assert normalize_br_phone_key("559190107002") == "9190107002"
    assert normalize_br_phone_key("(98) 98571-1703") == "9885711703"
    assert normalize_br_phone_key("(98) 8571-1703") == "9885711703"
    assert normalize_br_phone_key("12345") == ""
    assert normalize_br_phone_key(None) == ""


@pytest.mark.asyncio
async def test_rdo_schema_tables_and_health(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.get("/api/v1/rdo/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "slice": "rdo"}

    def _get_tables(sync_conn: object) -> set[str]:
        return set(inspect(sync_conn).get_table_names())

    conn = await db_session.connection()
    tables = await conn.run_sync(_get_tables)
    missing = EXPECTED_RDO_TABLES - tables
    assert not missing, f"Tabelas RDO ausentes no Base.metadata: {sorted(missing)}"


@pytest.mark.asyncio
async def test_rdo_auth_login_email_phone_alias_and_zero_member_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, _owner, obra1, _obra2 = await _seed_rdo_workspace(db_session)

    # Cria um prestador Zero-Member (SEM WorkspaceMember!) com telefone com 9º dígito
    prestador_user = User(
        id=uuid.uuid4(),
        email="baiano@prestador.redepronta.com",
        hashed_password=get_password_hash("Prestador123!"),
        full_name="FRANCISCO DE ASSIS BATISTA DOS SANTOS",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(prestador_user)
    await db_session.flush()

    prestador_person = PessoasPerson(
        workspace_id=ws.id,
        user_id=prestador_user.id,
        code=460,
        name="FRANCISCO DE ASSIS BATISTA DOS SANTOS",
        profile_name="BAIANO",
        slug="baiano-prestador",
        ct_whatsapp_phone="(98) 98571-1703",
        is_outsourced=True,
        is_user=True,
        is_contact=True,
    )
    db_session.add(prestador_person)
    await db_session.flush()

    prestador_profile = RdoUserProfile(
        workspace_id=ws.id,
        user_id=prestador_user.id,
        person_id=prestador_person.id,
        legacy_pessoa_id=7,
        perfil="prestador",
        login_alias="baiano",
        apelido_rdo="BAIANO",
        preco_cto=85.0,
        preco_fusao=11.5,
        preco_metro_lancamento=1.0,
        ativo=True,
    )
    db_session.add(prestador_profile)
    await db_session.flush()

    db_session.add(
        RdoPessoaObra(
            workspace_id=ws.id,
            obra_id=obra1.id,
            profile_id=prestador_profile.id,
            legacy_id=101,
        )
    )

    # Cria também um staff operador com hash SHA-256 legado para testar rehash transparente
    legacy_sha256 = hashlib.sha256(b"OperadorLegado123!").hexdigest()
    operador_user = User(
        id=uuid.uuid4(),
        email="lucas@redepronta.com",
        hashed_password=legacy_sha256,
        full_name="LUCAS",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(operador_user)
    await db_session.flush()
    db_session.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=operador_user.id,
            role=WorkspaceRole.MEMBER,
            allowed_modules=["rdo"],
        )
    )
    db_session.add(
        RdoUserProfile(
            workspace_id=ws.id,
            user_id=operador_user.id,
            legacy_usuario_id=4,
            perfil="operador",
            login_alias="lucas",
            apelido_rdo="LUCAS",
            ativo=True,
        )
    )
    op_user_id = operador_user.id
    await db_session.commit()

    # Garante que o prestador NÃO possui WorkspaceMember
    wm_prestador = (
        await db_session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == prestador_user.id,
            )
        )
    ).scalar_one_or_none()
    assert wm_prestador is None

    # 1. Login por e-mail (admin)
    res_email = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "ADMIN-RDO@redepronta.com", "password": "AdminSenha123!"},
    )
    assert res_email.status_code == 200, res_email.text
    admin_data = res_email.json()
    assert admin_data["workspace_id"] == str(ws.id)
    assert admin_data["rdo_profile"]["perfil"] == "admin"
    assert admin_data["rdo_profile"]["is_admin"] is True
    assert "access_token" in res_email.cookies

    # 2. Login do prestador por telefone SEM 9º dígito (cadastro tem 9º dígito!)
    res_phone = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "+55 98 8571-1703", "password": "Prestador123!"},
    )
    assert res_phone.status_code == 200, res_phone.text
    phone_data = res_phone.json()
    assert phone_data["user"]["email"] == "baiano@prestador.redepronta.com"
    assert phone_data["rdo_profile"]["perfil"] == "prestador"
    assert phone_data["rdo_profile"]["is_staff"] is False
    assert "preco_cto" not in phone_data["rdo_profile"]

    # 3. Login do prestador por login_alias
    res_alias = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "BAIANO", "password": "Prestador123!"},
    )
    assert res_alias.status_code == 200, res_alias.text
    prestador_token = res_alias.json()["access_token"]
    prestador_headers = {"Authorization": f"Bearer {prestador_token}"}

    # 4. GET /api/v1/rdo/auth/me funciona para prestador Zero-Member
    res_me = await client.get("/api/v1/rdo/auth/me", headers=prestador_headers)
    assert res_me.status_code == 200, res_me.text
    me_payload = res_me.json()
    assert me_payload["workspace_slug"] == "rdp"
    assert me_payload["rdo_profile"]["apelido_rdo"] == "BAIANO"

    # 5. GET /api/v1/rdo/prestador/me retorna 200 + apenas a obra vinculada ao prestador
    res_prest_me = await client.get("/api/v1/rdo/prestador/me", headers=prestador_headers)
    assert res_prest_me.status_code == 200, res_prest_me.text
    prest_payload = res_prest_me.json()
    assert prest_payload["apelido_rdo"] == "BAIANO"
    assert len(prest_payload["obras"]) == 1
    assert prest_payload["obras"][0]["id"] == str(obra1.id)
    assert "preco_cto" not in prest_payload

    # 6. Isolamento Zero-Member: prestador recebe 403 em /api/v1/workspaces/{ws}/members e rotas staff/admin RDO
    res_ws_members = await client.get(
        f"/api/v1/workspaces/{ws.id}/members",
        headers=prestador_headers,
    )
    assert res_ws_members.status_code == 403

    res_staff_obras = await client.get("/api/v1/rdo/obras", headers=prestador_headers)
    assert res_staff_obras.status_code == 403
    assert res_staff_obras.json()["error"] == "RDO_STAFF_REQUIRED"

    res_admin_status = await client.get("/api/v1/rdo/admin/status", headers=prestador_headers)
    assert res_admin_status.status_code == 403
    assert res_admin_status.json()["error"] == "RDO_ADMIN_REQUIRED"

    # 7. Staff operador autentica via SHA-256 legado (auto-upgrade bcrypt), acessa rota staff (200) e toma 403 na rota admin
    res_op = await client.post(
        "/api/v1/rdo/auth/login",
        json={"identifier": "lucas", "password": "OperadorLegado123!"},
    )
    assert res_op.status_code == 200, res_op.text
    op_headers = {"Authorization": f"Bearer {res_op.json()['access_token']}"}

    refreshed_hash = (
        await db_session.execute(
            select(User.hashed_password).where(User.id == op_user_id)
        )
    ).scalar_one()
    assert refreshed_hash is not None
    assert refreshed_hash.startswith("$2b$")

    res_op_obras = await client.get("/api/v1/rdo/obras", headers=op_headers)
    assert res_op_obras.status_code == 200
    assert len(res_op_obras.json()) == 2

    res_op_admin = await client.get("/api/v1/rdo/admin/status", headers=op_headers)
    assert res_op_admin.status_code == 403
    assert res_op_admin.json()["error"] == "RDO_ADMIN_REQUIRED"

    # 8. Admin acessa rota admin (200) e logout limpa cookies
    admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}
    res_adm_ok = await client.get("/api/v1/rdo/admin/status", headers=admin_headers)
    assert res_adm_ok.status_code == 200
    assert res_adm_ok.json()["perfil"] == "admin"

    res_logout = await client.post("/api/v1/rdo/auth/logout")
    assert res_logout.status_code == 200


@pytest.mark.asyncio
async def test_rdo_hierarchical_allowed_modules_tickets_vs_rdo_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Hierarquia de allowed_modules: 'tickets' inclui API RDO; 'rdo' isolado permanece restrito ao Satélite RDO."""
    from src.core.security import create_access_token

    owner = User(
        id=uuid.uuid4(),
        email="owner-hier@redepronta.com",
        hashed_password=get_password_hash("Owner123!"),
        full_name="OWNER",
        is_active=True,
    )
    tickets_user = User(
        id=uuid.uuid4(),
        email="tickets-member@redepronta.com",
        hashed_password=get_password_hash("Tickets123!"),
        full_name="TICKETS MEMBER",
        is_active=True,
    )
    rdo_only_user = User(
        id=uuid.uuid4(),
        email="rdo-only@redepronta.com",
        hashed_password=get_password_hash("RdoOnly123!"),
        full_name="RDO ONLY",
        is_active=True,
    )
    carroz_only_user = User(
        id=uuid.uuid4(),
        email="carroz-only@redepronta.com",
        hashed_password=get_password_hash("Carroz123!"),
        full_name="CARROZ ONLY",
        is_active=True,
    )
    db_session.add_all([owner, tickets_user, rdo_only_user, carroz_only_user])
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Rede Pronta Hier",
        slug="rdp-hier",
        owner_id=owner.id,
    )
    db_session.add(ws)
    await db_session.flush()

    db_session.add_all(
        [
            WorkspaceMember(workspace_id=ws.id, user_id=owner.id, role=WorkspaceRole.OWNER),
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=tickets_user.id,
                role=WorkspaceRole.MEMBER,
                allowed_modules=["tickets"],
            ),
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=rdo_only_user.id,
                role=WorkspaceRole.MEMBER,
                allowed_modules=["rdo"],
            ),
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=carroz_only_user.id,
                role=WorkspaceRole.MEMBER,
                allowed_modules=["carroz"],
            ),
            RdoObra(
                workspace_id=ws.id,
                legacy_id=501,
                nome="OBRA HIERARQUIA",
                ativa=True,
            ),
        ]
    )
    await db_session.commit()

    tickets_headers = {"Authorization": f"Bearer {create_access_token({'sub': str(tickets_user.id)})}"}
    rdo_only_headers = {"Authorization": f"Bearer {create_access_token({'sub': str(rdo_only_user.id)})}"}
    carroz_headers = {"Authorization": f"Bearer {create_access_token({'sub': str(carroz_only_user.id)})}"}

    # 1. Membro com allowed_modules=["tickets"] acessa API RDO e API Tickets
    res_tkt_rdo = await client.get("/api/v1/rdo/obras?workspace_slug=rdp-hier", headers=tickets_headers)
    assert res_tkt_rdo.status_code == 200, res_tkt_rdo.text
    assert len(res_tkt_rdo.json()) == 1

    res_tkt_own = await client.get(f"/api/v1/workspaces/{ws.id}/tickets/bootstrap", headers=tickets_headers)
    assert res_tkt_own.status_code == 200, res_tkt_own.text

    # 2. Membro com allowed_modules=["rdo"] acessa API RDO, mas é bloqueado em /workspaces/{ws}/tickets/*
    res_rdo_ok = await client.get("/api/v1/rdo/obras?workspace_slug=rdp-hier", headers=rdo_only_headers)
    assert res_rdo_ok.status_code == 200, res_rdo_ok.text

    res_rdo_tkt_blocked = await client.get(
        f"/api/v1/workspaces/{ws.id}/tickets/bootstrap",
        headers=rdo_only_headers,
    )
    assert res_rdo_tkt_blocked.status_code == 403
    assert res_rdo_tkt_blocked.json()["error"] == "MODULE_ACCESS_RESTRICTED"

    # 3. Membro com allowed_modules=["carroz"] é bloqueado na API RDO
    res_carroz_blocked = await client.get("/api/v1/rdo/obras?workspace_slug=rdp-hier", headers=carroz_headers)
    assert res_carroz_blocked.status_code == 403
    assert res_carroz_blocked.json()["error"] == "MODULE_ACCESS_RESTRICTED"
