from __future__ import annotations

import uuid
from datetime import date

import bcrypt
import pytest
from httpx import AsyncClient
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth.models import OAuthAccount, User
from src.slices.legendarios.models import (
    LegendarioBase,
    LegendarioCidade,
    LegendarioEvento,
    LegendarioPresenca,
    LegendarioProfile,
)
from src.slices.pessoas.models import PessoasGroup, PessoasPerson, PessoasPersonGroupLink
from src.slices.workspaces.models import Workspace, WorkspaceMember


async def _seed_valedasmesas_workspace(
    db_session: AsyncSession,
) -> tuple[Workspace, LegendarioBase, User]:
    owner = User(
        id=uuid.uuid4(),
        email=f"owner-vdm-{uuid.uuid4().hex[:6]}@redepronta.com",
        full_name="OWNER REDE PRONTA",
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
            role="owner",
            allowed_modules=None,
        )
    )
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
    await db_session.commit()
    return ws, base, owner


@pytest.mark.asyncio
async def test_legendarios_schema_tables_and_health(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.get("/api/v1/legendarios/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "slice": "legendarios"}

    def _get_tables(sync_conn: object) -> set[str]:
        return set(inspect(sync_conn).get_table_names())

    conn = await db_session.connection()
    tables = await conn.run_sync(_get_tables)
    expected = {
        "legendarios_bases",
        "legendarios_cidades",
        "legendarios_igrejas",
        "legendarios_eventos",
        "legendarios_profiles",
        "legendarios_eventos_pessoas",
        "legendarios_presencas",
        "legendarios_presencas_pessoas",
        "legendarios_setores",
        "legendarios_servos",
        "legendarios_patches",
        "legendarios_patches_pessoas",
        "legendarios_formularios",
        "legendarios_formularios_respostas",
        "legendarios_missoes",
        "legendarios_missoes_pessoas",
        "legendarios_configuracoes",
    }
    assert expected.issubset(tables)

    # Verifica preservação de legacy_id em presenças e cidade IBGE
    ws, base, _ = await _seed_valedasmesas_workspace(db_session)
    cidade = LegendarioCidade(nome="Ipatinga", uf="MG", codigo_ibge="3131307")
    db_session.add(cidade)
    await db_session.flush()

    ev = LegendarioEvento(
        workspace_id=ws.id,
        base_id=base.id,
        numero_top=1286,
        nome="TOP 1286 - VALE DAS MESAS",
        slug="top-1286-vale-das-mesas",
        tipo="top",
        cidade_id=cidade.id,
    )
    db_session.add(ev)
    await db_session.flush()

    pres = LegendarioPresenca(
        workspace_id=ws.id,
        base_id=base.id,
        legacy_id=42,
        evento_id=ev.id,
        is_open=True,
    )
    db_session.add(pres)
    await db_session.commit()
    assert pres.legacy_id == 42


@pytest.mark.asyncio
async def test_legendarios_cpf_auth_legacy_bcrypt_google_link_and_module_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, base, _owner = await _seed_valedasmesas_workspace(db_session)

    # 1. Cadastro rápido por CPF sem e-mail e com número de Legendário (sem WorkspaceMember!)
    cpf_novo = "52998224725"
    check_empty = await client.post("/api/v1/legendarios/auth/cpf/check", json={"cpf": cpf_novo})
    assert check_empty.status_code == 200
    assert check_empty.json()["exists"] is False

    reg = await client.post(
        "/api/v1/legendarios/auth/cpf/register",
        headers={"X-Forwarded-Host": "dev2.valedasmesas.com"},
        json={
            "cpf": "529.982.247-25",
            "name": "João da Silva",
            "birth_date": "1990-05-15",
            "phone": "31999887766",
            "numero_id": "12345",
        },
    )
    assert reg.status_code == 201, reg.text
    reg_data = reg.json()
    assert reg_data["workspace_id"] == str(ws.id)
    assert reg_data["base_id"] == str(base.id)
    assert reg_data["base_slug"] == "valedasmesas"
    assert reg_data["base_name"] == "Vale das Mesas"
    assert reg_data["user"]["role"] == "legendario"
    assert reg_data["user"]["numero_id"] == "12345"
    assert reg_data["user"]["allowed_modules"] is None
    assert reg_data["needs_birthdate_completion"] is False

    # Garante ZERO poluição em workspace_members e vínculo no grupo LEGENDÁRIOS
    reg_user_id = uuid.UUID(reg_data["user"]["id"])
    reg_person_id = uuid.UUID(reg_data["user"]["person_id"])
    wm_row = (
        await db_session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == reg_user_id,
            )
        )
    ).scalar_one_or_none()
    assert wm_row is None

    group_link = (
        await db_session.execute(
            select(PessoasPersonGroupLink, PessoasGroup)
            .join(PessoasGroup, PessoasGroup.id == PessoasPersonGroupLink.group_id)
            .where(
                PessoasPersonGroupLink.workspace_id == ws.id,
                PessoasPersonGroupLink.person_id == reg_person_id,
            )
        )
    ).first()
    assert group_link is not None
    assert group_link[1].name == "LEGENDÁRIOS"

    token = reg_data["access_token"]
    me_res = await client.get(
        "/api/v1/legendarios/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["user"]["cpf"] == cpf_novo
    assert me_res.json()["base_id"] == str(base.id)

    # Isolamento: usuário do portal não é membro do workspace rdp -> 403 nas APIs corporativas
    forbidden_financas = await client.get(
        f"/api/v1/workspaces/{ws.id}/financas/accounts",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert forbidden_financas.status_code == 403

    forbidden_pessoas = await client.get(
        f"/api/v1/workspaces/{ws.id}/pessoas/bootstrap",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert forbidden_pessoas.status_code == 403

    # 2. Pessoa pré-cadastrada sem e-mail (user_id=None) fazendo login via CPF + nascimento
    cpf_sem_user = "11144477735"
    person_sem_user = PessoasPerson(
        workspace_id=ws.id,
        user_id=None,
        code=99,
        name="CARLOS EDUARDO",
        slug="carlos-eduardo",
        doc_num=cpf_sem_user,
        pf_birth_date=date(1988, 10, 20),
        is_user=False,
        is_contact=True,
    )
    db_session.add(person_sem_user)
    await db_session.flush()
    db_session.add(
        LegendarioProfile(
            workspace_id=ws.id,
            base_id=base.id,
            person_id=person_sem_user.id,
            papel="legendario",
            numero_id="7777",
        )
    )
    await db_session.commit()

    check_sem_user = await client.post(
        "/api/v1/legendarios/auth/cpf/check",
        json={"cpf": cpf_sem_user},
    )
    assert check_sem_user.status_code == 200
    assert check_sem_user.json()["exists"] is True
    assert check_sem_user.json()["has_password"] is False
    assert check_sem_user.json()["masked_name"] == "CARLOS E***"

    login_nasc = await client.post(
        "/api/v1/legendarios/auth/cpf/login",
        json={"cpf": cpf_sem_user, "birth_date": "1988-10-20"},
    )
    assert login_nasc.status_code == 200, login_nasc.text
    assert login_nasc.json()["user"]["numero_id"] == "7777"

    # 3. Compatibilidade transparente com hash Bcrypt $2y$ do PHP/Laravel
    cpf_bcrypt = "39053344705"
    raw_b = bcrypt.hashpw(b"SenhaLaravel123!", bcrypt.gensalt(rounds=4)).decode("utf-8")
    laravel_hash = "$2y$" + raw_b[4:]

    user_laravel = User(
        id=uuid.uuid4(),
        email="miguel.laravel@example.com",
        hashed_password=laravel_hash,
        full_name="MIGUEL LARAVEL",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(user_laravel)
    await db_session.flush()
    person_laravel = PessoasPerson(
        workspace_id=ws.id,
        user_id=user_laravel.id,
        code=100,
        name="MIGUEL LARAVEL",
        slug="miguel-laravel",
        doc_num=cpf_bcrypt,
        pf_birth_date=date(1985, 3, 12),
        ct_main_email="miguel.laravel@example.com",
        is_user=True,
        is_contact=True,
    )
    db_session.add(person_laravel)
    await db_session.commit()

    login_bcrypt = await client.post(
        "/api/v1/legendarios/auth/cpf/login",
        json={"cpf": cpf_bcrypt, "password": "SenhaLaravel123!"},
    )
    assert login_bcrypt.status_code == 200, login_bcrypt.text
    assert login_bcrypt.json()["user"]["email"] == "miguel.laravel@example.com"

    # 3b. Usuário que já possui senha NÃO pode fazer bypass enviando apenas data de nascimento
    bypass_birth = await client.post(
        "/api/v1/legendarios/auth/cpf/login",
        json={"cpf": cpf_bcrypt, "birth_date": "1985-03-12"},
    )
    assert bypass_birth.status_code == 401

    # 4. Endpoint legado não autenticado /auth/google/link desativado (410 Gone) sem criar vínculo
    google_res = await client.post(
        "/api/v1/legendarios/auth/google/link",
        json={
            "provider_user_id": "google-sub-999111",
            "email": "miguel.laravel@example.com",
            "full_name": "Atacante",
            "cpf": cpf_sem_user,
        },
    )
    assert google_res.status_code == 410, google_res.text
    assert google_res.json()["error"] == "LEGACY_UNVERIFIED_OAUTH_LINK_DISABLED"

    oauth_count = (
        await db_session.execute(
            select(OAuthAccount).where(OAuthAccount.provider_user_id == "google-sub-999111")
        )
    ).scalars().all()
    assert len(oauth_count) == 0


@pytest.mark.asyncio
async def test_legendarios_base_host_resolution_and_suspended_block(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws, base_vdm, _owner = await _seed_valedasmesas_workspace(db_session)
    base_betim = LegendarioBase(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        nome="Betim Legendários",
        slug="betim",
        cidade="Betim",
        uf="MG",
        domains=["betim.valedasmesas.com"],
        ativo=True,
        is_default=False,
    )
    base_suspensa = LegendarioBase(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        nome="Base Inativa",
        slug="inativa",
        domains=["inativa.valedasmesas.com"],
        ativo=False,
        is_default=False,
    )
    db_session.add_all([base_betim, base_suspensa])
    await db_session.commit()

    # Host matching via X-Forwarded-Host
    res_vdm = await client.get(
        "/api/v1/legendarios/base/atual",
        headers={"X-Forwarded-Host": "dev2.valedasmesas.com:443"},
    )
    assert res_vdm.status_code == 200
    assert res_vdm.json()["id"] == str(base_vdm.id)

    res_betim = await client.get(
        "/api/v1/legendarios/base/atual",
        headers={"X-Forwarded-Host": "betim.valedasmesas.com"},
    )
    assert res_betim.status_code == 200
    assert res_betim.json()["slug"] == "betim"

    # Base inativa bloqueada com 403 BASE_SUSPENDED
    res_susp = await client.get(
        "/api/v1/legendarios/base/atual",
        headers={"X-Forwarded-Host": "inativa.valedasmesas.com"},
    )
    assert res_susp.status_code == 403
    assert res_susp.json()["error"] == "BASE_SUSPENDED"
