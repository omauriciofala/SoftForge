from __future__ import annotations

import uuid
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.slices.auth.models import OAuthAccount, User
from src.slices.auth.oauth import GoogleOAuthProvider, OAuthUserInfo
from src.slices.legendarios.models import LegendarioBase, LegendarioProfile
from src.slices.pessoas.models import PessoasPerson
from src.slices.workspaces.models import Workspace, WorkspaceMember


async def _seed_workspace_and_base(
    db_session: AsyncSession,
) -> tuple[Workspace, LegendarioBase]:
    owner = User(
        id=uuid.uuid4(),
        email=f"owner-oauth-{uuid.uuid4().hex[:6]}@redepronta.com",
        full_name="OWNER OAUTH",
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
    return ws, base


@pytest.mark.asyncio
async def test_legendarios_oauth_central_broker_and_one_time_ticket(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws, base = await _seed_workspace_and_base(db_session)
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://dev-sf.redepronta.com")

    auth_resp = await client.get(
        "/api/v1/legendarios/auth/oauth/google/authorize",
        params={
            "return_to": "/dashboard",
            "error_return_to": "/login?error=google_failed",
            "response_mode": "redirect",
        },
        headers={
            "X-Forwarded-Host": "dev2.valedasmesas.com",
            "X-Forwarded-Proto": "https",
        },
    )
    assert auth_resp.status_code == 200
    auth_data = auth_resp.json()
    parsed_auth = urlparse(auth_data["authorization_url"])
    auth_qs = parse_qs(parsed_auth.query)
    assert auth_qs["redirect_uri"] == [
        "https://dev-sf.redepronta.com/api/v1/auth/oauth/google/callback"
    ]
    assert "dev2.valedasmesas.com" not in auth_qs["redirect_uri"][0]

    original_exchange = GoogleOAuthProvider.exchange_code

    async def mock_new_google_user(self: Any, code: str, redirect_uri: str) -> OAuthUserInfo:
        assert redirect_uri == "https://dev-sf.redepronta.com/api/v1/auth/oauth/google/callback"
        return OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_novo_001",
            email="novo.legendario@gmail.com",
            full_name="Novo Legendário",
            avatar_url="https://lh3.googleusercontent.com/novo.png",
        )

    GoogleOAuthProvider.exchange_code = mock_new_google_user  # type: ignore[method-assign]
    try:
        cb_resp = await client.get(
            "/api/v1/auth/oauth/google/callback",
            params={"code": "code-new-1", "state": auth_data["state"]},
            headers={
                "X-Forwarded-Host": "dev-sf.redepronta.com",
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
    finally:
        GoogleOAuthProvider.exchange_code = original_exchange  # type: ignore[method-assign]

    assert cb_resp.status_code == 302
    location = cb_resp.headers["location"]
    parsed_loc = urlparse(location)
    loc_qs = parse_qs(parsed_loc.query)
    assert parsed_loc.scheme == "https"
    assert parsed_loc.netloc == "dev2.valedasmesas.com"
    assert parsed_loc.path == "/auth/callback"
    assert loc_qs["redirect_to"] == ["/dashboard"]
    assert "access_token" not in location
    assert "refresh_token" not in location
    ticket = loc_qs["oauth_ticket"][0]
    assert len(ticket) >= 16

    # Verifica provisionamento de User + PessoasPerson (sem CPF) + LegendarioProfile
    created_user = (
        await db_session.execute(select(User).where(User.email == "novo.legendario@gmail.com"))
    ).scalar_one_or_none()
    assert created_user is not None
    person = (
        await db_session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == ws.id,
                PessoasPerson.user_id == created_user.id,
            )
        )
    ).scalar_one_or_none()
    assert person is not None
    assert person.doc_num is None
    profile = (
        await db_session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == ws.id,
                LegendarioProfile.person_id == person.id,
            )
        )
    ).scalar_one_or_none()
    assert profile is not None
    assert profile.base_id == base.id
    assert profile.papel == "senderista"

    # Host divergente rejeitado (403) — consome ticket ou valida origem antes?
    # Troca válida no host correto
    exchange_ok = await client.post(
        "/api/v1/auth/oauth/exchange",
        json={"ticket": ticket},
        headers={
            "X-Forwarded-Host": "dev2.valedasmesas.com",
            "X-Forwarded-Proto": "https",
        },
    )
    assert exchange_ok.status_code == 200
    ex_data = exchange_ok.json()
    assert ex_data["access_token"]
    assert ex_data["refresh_token"]
    assert ex_data["user"]["email"] == "novo.legendario@gmail.com"
    assert ex_data["is_new_user"] is True
    assert any("access_token=" in c for c in exchange_ok.headers.get_list("set-cookie"))

    # 2ª tentativa com o mesmo ticket deve falhar (uso único)
    exchange_replay = await client.post(
        "/api/v1/auth/oauth/exchange",
        json={"ticket": ticket},
        headers={
            "X-Forwarded-Host": "dev2.valedasmesas.com",
            "X-Forwarded-Proto": "https",
        },
    )
    assert exchange_replay.status_code == 400
    assert exchange_replay.json()["error"] == "OAUTH_TICKET_INVALID"


@pytest.mark.asyncio
async def test_legendarios_oauth_exchange_rejects_mismatched_host(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_workspace_and_base(db_session)
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://dev-sf.redepronta.com")

    auth_resp = await client.get(
        "/api/v1/legendarios/auth/oauth/google/authorize",
        headers={
            "X-Forwarded-Host": "dev2.valedasmesas.com",
            "X-Forwarded-Proto": "https",
        },
    )
    assert auth_resp.status_code == 200
    state = auth_resp.json()["state"]

    original_exchange = GoogleOAuthProvider.exchange_code

    async def mock_user(self: Any, code: str, redirect_uri: str) -> OAuthUserInfo:
        return OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_host_check",
            email="host.check@gmail.com",
            full_name="Host Check",
        )

    GoogleOAuthProvider.exchange_code = mock_user  # type: ignore[method-assign]
    try:
        cb_resp = await client.get(
            "/api/v1/auth/oauth/google/callback",
            params={"code": "code-host-1", "state": state},
            headers={
                "X-Forwarded-Host": "dev-sf.redepronta.com",
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
    finally:
        GoogleOAuthProvider.exchange_code = original_exchange  # type: ignore[method-assign]

    assert cb_resp.status_code == 302
    ticket = parse_qs(urlparse(cb_resp.headers["location"]).query)["oauth_ticket"][0]

    bad_host_resp = await client.post(
        "/api/v1/auth/oauth/exchange",
        json={"ticket": ticket},
        headers={
            "X-Forwarded-Host": "evil.example.com",
            "X-Forwarded-Proto": "https",
        },
    )
    assert bad_host_resp.status_code == 403
    assert bad_host_resp.json()["error"] == "OAUTH_ORIGIN_MISMATCH"


@pytest.mark.asyncio
async def test_legendarios_oauth_resolution_rules_and_conflict(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws, _base = await _seed_workspace_and_base(db_session)
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://dev-sf.redepronta.com")

    # (a) Usuário existente por e-mail sem OAuthAccount -> auto-vincula
    existing_user = User(
        id=uuid.uuid4(),
        email="existente.user@gmail.com",
        full_name="Usuário Existente",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(existing_user)

    # (b) Pessoa existente por ct_main_email sem User
    existing_person = PessoasPerson(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=None,
        code=42,
        name="Pessoa Sem User",
        slug="pessoa-sem-user-42",
        doc_num="12345678909",
        person_type="PF",
        status="active",
        register_date=date.today(),
        ct_main_email="pessoa.legacy@gmail.com",
        is_user=False,
        is_contact=True,
    )
    db_session.add(existing_person)
    await db_session.commit()

    async def _run_oauth_callback(info: OAuthUserInfo) -> tuple[int, str]:
        auth_resp = await client.get(
            "/api/v1/legendarios/auth/oauth/google/authorize",
            params={
                "return_to": "/dashboard",
                "error_return_to": "/login?error=google_failed",
                "response_mode": "redirect",
            },
            headers={
                "X-Forwarded-Host": "dev2.valedasmesas.com",
                "X-Forwarded-Proto": "https",
            },
        )
        assert auth_resp.status_code == 200
        state = auth_resp.json()["state"]

        original_exchange = GoogleOAuthProvider.exchange_code

        async def mock_exchange(self: Any, code: str, redirect_uri: str) -> OAuthUserInfo:
            return info

        GoogleOAuthProvider.exchange_code = mock_exchange  # type: ignore[method-assign]
        try:
            cb = await client.get(
                "/api/v1/auth/oauth/google/callback",
                params={"code": "mock-code", "state": state},
                headers={
                    "X-Forwarded-Host": "dev-sf.redepronta.com",
                    "X-Forwarded-Proto": "https",
                },
                follow_redirects=False,
            )
            return cb.status_code, cb.headers["location"]
        finally:
            GoogleOAuthProvider.exchange_code = original_exchange  # type: ignore[method-assign]

    # (a) Auto-vincula usuário existente
    status_a, loc_a = await _run_oauth_callback(
        OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_existing_1",
            email="Existente.User@gmail.com",
            full_name="Usuário Existente",
        )
    )
    assert status_a == 302
    assert loc_a.startswith("https://dev2.valedasmesas.com/auth/callback?oauth_ticket=")
    linked_a = (
        await db_session.execute(
            select(OAuthAccount).where(
                OAuthAccount.user_id == existing_user.id,
                OAuthAccount.provider == "google",
            )
        )
    ).scalar_one_or_none()
    assert linked_a is not None
    assert linked_a.provider_user_id == "google_sub_existing_1"

    # (a2) Login subsequente pela conta já vinculada
    status_a2, loc_a2 = await _run_oauth_callback(
        OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_existing_1",
            email="existente.user@gmail.com",
            full_name="Usuário Existente",
        )
    )
    assert status_a2 == 302
    assert loc_a2.startswith("https://dev2.valedasmesas.com/auth/callback?oauth_ticket=")

    # (b) Conflito: mesmo e-mail, mas outro google_id -> oauth_error=already_linked
    status_conflict, loc_conflict = await _run_oauth_callback(
        OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_other_999",
            email="existente.user@gmail.com",
            full_name="Outro Google",
        )
    )
    assert status_conflict == 302
    assert (
        loc_conflict
        == "https://dev2.valedasmesas.com/login?error=google_failed&oauth_error=already_linked"
    )

    # (c) Pessoa existente por ct_main_email -> provisiona User e vincula
    status_p, loc_p = await _run_oauth_callback(
        OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_person_42",
            email="pessoa.legacy@gmail.com",
            full_name="Pessoa Sem User",
        )
    )
    assert status_p == 302
    assert loc_p.startswith("https://dev2.valedasmesas.com/auth/callback?oauth_ticket=")
    await db_session.refresh(existing_person)
    assert existing_person.user_id is not None
    linked_p = (
        await db_session.execute(
            select(OAuthAccount).where(
                OAuthAccount.user_id == existing_person.user_id,
                OAuthAccount.provider == "google",
            )
        )
    ).scalar_one_or_none()
    assert linked_p is not None
    assert linked_p.provider_user_id == "google_sub_person_42"
