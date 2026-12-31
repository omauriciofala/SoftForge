"""Troca de uma conta Google entre dois cadastros, sempre com confirmação."""

from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.auth import router as auth_router
from src.slices.auth.models import User

URL = "/api/v1/auth/me/oauth"
CODE = "mock-troca"
GOOGLE_EMAIL = "user.troca@gmail.com"


async def _user(client: AsyncClient, email: str) -> dict[str, str]:
    credentials = {"email": email, "password": "Password123!"}
    await client.post("/api/v1/auth/register", json={**credentials, "full_name": "Pessoa Teste"})
    login = await client.post("/api/v1/auth/login", json=credentials)
    client.cookies.clear()
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _link(client: AsyncClient, headers: dict[str, str], code: str = CODE) -> dict[str, str]:
    """Passa pelo retorno do Google e devolve os parâmetros que chegam à tela."""
    auth = await client.get(f"{URL}/google/authorize", headers=headers)
    callback = await client.get(
        "/api/v1/auth/oauth/google/callback",
        params={"code": code, "state": auth.json()["state"]},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    query = parse_qs(urlparse(callback.headers["location"]).query)
    return {key: values[0] for key, values in query.items()}


async def _google(client: AsyncClient, headers: dict[str, str]) -> list[str]:
    data = (await client.get("/api/v1/auth/me/security", headers=headers)).json()
    return [account["provider_email"] for account in data["oauth_accounts"]]


async def _conflict(client: AsyncClient) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    old = await _user(client, "antigo@example.com")
    new = await _user(client, "novo@example.com")
    assert await _link(client, old) == {"oauth_linked": "google"}
    params = await _link(client, new)
    assert list(params) == ["oauth_transfer"]
    return old, new, {"ticket": params["oauth_transfer"]}


@pytest.mark.asyncio
async def test_transfer_only_happens_after_confirmation(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[tuple[str, str]] = []

    async def record(**kwargs: Any) -> None:
        events.append((kwargs["action"], kwargs["user_email"]))

    old, new, body = await _conflict(client)
    monkeypatch.setattr(auth_router, "log_audit_event", record)

    preview = await client.post(f"{URL}/transfer/preview", headers=new, json=body)
    assert preview.json() == {
        "provider": "google",
        "provider_email": GOOGLE_EMAIL,
        "from_email": "antigo@example.com",
        "to_email": "novo@example.com",
        "can_transfer": True,
    }
    assert await _google(client, old) == [GOOGLE_EMAIL]
    assert await _google(client, new) == []

    done = await client.post(f"{URL}/transfer", headers=new, json=body)
    assert done.status_code == 200
    assert done.json()["oauth_providers"] == ["google"]
    assert await _google(client, old) == []
    assert await _google(client, new) == [GOOGLE_EMAIL]
    assert events == [
        ("auth.oauth_transfer_out", "novo@example.com"),
        ("auth.oauth_transfer_in", "novo@example.com"),
    ]

    again = await client.post(f"{URL}/transfer", headers=new, json=body)
    assert again.status_code == 400
    assert again.json()["error"] == "OAUTH_TRANSFER_INVALID"


@pytest.mark.asyncio
async def test_transfer_replaces_google_already_linked_here(client: AsyncClient) -> None:
    old, new, _ = await _conflict(client)
    assert await _link(client, new, "mock-outra") == {"oauth_linked": "google"}
    params = await _link(client, new)
    done = await client.post(
        f"{URL}/transfer", headers=new, json={"ticket": params["oauth_transfer"]}
    )
    assert done.status_code == 200
    assert await _google(client, new) == [GOOGLE_EMAIL]
    assert await _google(client, old) == []


@pytest.mark.asyncio
async def test_transfer_refused_when_other_account_would_lose_access(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    old, new, body = await _conflict(client)
    await db_session.execute(
        update(User).where(User.email == "antigo@example.com").values(hashed_password=None)
    )
    await db_session.commit()

    preview = await client.post(f"{URL}/transfer/preview", headers=new, json=body)
    assert preview.json()["can_transfer"] is False
    refused = await client.post(f"{URL}/transfer", headers=new, json=body)
    assert refused.status_code == 409
    assert refused.json()["error"] == "OAUTH_TRANSFER_LAST_AUTH_METHOD"
    assert await _google(client, old) == [GOOGLE_EMAIL]


@pytest.mark.asyncio
async def test_transfer_request_belongs_to_who_started_and_is_not_a_login(
    client: AsyncClient,
) -> None:
    old, _, body = await _conflict(client)
    for path in ("transfer/preview", "transfer"):
        assert (await client.post(f"{URL}/{path}", json=body)).status_code == 401
    stolen = await client.post(f"{URL}/transfer/preview", headers=old, json=body)
    assert stolen.json()["error"] == "OAUTH_TRANSFER_INVALID"
    login = await client.post("/api/v1/auth/oauth/exchange", json=body)
    assert login.status_code == 400
    assert login.json()["error"] == "OAUTH_TICKET_INVALID"


@pytest.mark.asyncio
async def test_transfer_refused_when_link_changed_meanwhile(client: AsyncClient) -> None:
    old, new, body = await _conflict(client)
    await client.delete(f"{URL}/google", headers=old)
    response = await client.post(f"{URL}/transfer", headers=new, json=body)
    assert response.status_code == 400
    assert await _google(client, new) == []
