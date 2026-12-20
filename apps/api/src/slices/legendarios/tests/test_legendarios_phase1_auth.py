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
    LegendarioCidade,
    LegendarioEvento,
    LegendarioPresenca,
    LegendarioProfile,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.workspaces.models import Workspace, WorkspaceMember


async def _seed_valedasmesas_workspace(db_session: AsyncSession) -> tuple[Workspace, User]:
    owner = User(
        id=uuid.uuid4(),
        email=f"owner-vdm-{uuid.uuid4().hex[:6]}@redepronta.com",
        full_name="OWNER VALE DAS MESAS",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(owner)
    await db_session.flush()

    ws = Workspace(
        id=uuid.uuid4(),
        name="Vale das Mesas",
        slug="valedasmesas",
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
    await db_session.commit()
    return ws, owner


@pytest.mark.asyncio
async def test_legendarios_schema_tables_and_health(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    resp = await client.get("/api/v1/legendarios/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "slice": "legendarios"}

    def _get_tables(sync_conn: object) -> set[str]:
        return set(inspect(sync_conn).get_table_names())  # type: ignore[arg-type]

    conn = await db_session.connection()
    tables = await conn.run_sync(_get_tables)
    expected = {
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
    ws, _ = await _seed_valedasmesas_workspace(db_session)
    cidade = LegendarioCidade(nome="Ipatinga", uf="MG", codigo_ibge="3131307")
    db_session.add(cidade)
    await db_session.flush()

    ev = LegendarioEvento(
        workspace_id=ws.id,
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
    ws, _ = await _seed_valedasmesas_workspace(db_session)

    # 1. Cadastro rápido por CPF sem e-mail e com número de Legendário
    cpf_novo = "52998224725"
    check_empty = await client.post("/api/v1/legendarios/auth/cpf/check", json={"cpf": cpf_novo})
    assert check_empty.status_code == 200
    assert check_empty.json()["exists"] is False

    reg = await client.post(
        "/api/v1/legendarios/auth/cpf/register",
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
    assert reg_data["user"]["role"] == "legendario"
    assert reg_data["user"]["numero_id"] == "12345"
    assert reg_data["user"]["allowed_modules"] == ["legendarios"]
    assert reg_data["needs_birthdate_completion"] is False

    token = reg_data["access_token"]
    me_res = await client.get(
        "/api/v1/legendarios/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["user"]["cpf"] == cpf_novo

    # Isolamento: usuário restrito a ['legendarios'] recebe 403 em outros módulos do workspace
    forbidden_financas = await client.get(
        f"/api/v1/workspaces/{ws.id}/financas/accounts",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert forbidden_financas.status_code == 403
    assert forbidden_financas.json()["error"] == "MODULE_ACCESS_RESTRICTED"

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

    # 4. Vínculo Google sem duplicar pessoa existente por CPF
    google_res = await client.post(
        "/api/v1/legendarios/auth/google/link",
        json={
            "provider_user_id": "google-sub-999111",
            "email": "carlos.google@example.com",
            "full_name": "Carlos Eduardo",
            "cpf": cpf_sem_user,
        },
    )
    assert google_res.status_code == 200, google_res.text
    assert google_res.json()["user"]["email"] == "carlos.google@example.com"
    assert google_res.json()["user"]["person_id"] == str(person_sem_user.id)

    oauth_count = (
        await db_session.execute(
            select(OAuthAccount).where(OAuthAccount.provider_user_id == "google-sub-999111")
        )
    ).scalars().all()
    assert len(oauth_count) == 1
