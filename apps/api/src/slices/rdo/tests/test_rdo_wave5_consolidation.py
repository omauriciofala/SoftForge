from __future__ import annotations

from urllib.parse import urlparse

import pytest
from httpx import AsyncClient

from src.config import settings


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin",
    [
        "https://dev2-rdo.exemplo.com/",
        "https://rdo.exemplo.com/",
    ],
)
async def test_google_oauth_authorize_accepts_rdo_origins(
    client: AsyncClient,
    origin: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida que o fluxo Google OAuth aceita redirecionamento para os satélites liberados."""
    monkeypatch.setattr(settings, "OAUTH_ALLOWED_RETURN_HOSTS", ".exemplo.com")
    resp = await client.get(
        "/api/v1/auth/oauth/google/authorize",
        params={"return_to": origin, "response_mode": "redirect"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "google"
    assert urlparse(data["authorization_url"]).hostname == "accounts.google.com"
    assert data["state"].startswith("authoauth1.")
