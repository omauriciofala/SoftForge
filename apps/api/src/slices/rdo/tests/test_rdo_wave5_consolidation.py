from __future__ import annotations

from urllib.parse import urlparse

import pytest
from httpx import AsyncClient

from src.slices.terminal.service import DEFAULT_HOST_CWDS


def test_terminal_default_host_cwds_points_to_dev2_rdo() -> None:
    """Garante que o Terminal SoftForge aponta para /var/www/dev2-rdo.redepronta.com."""
    paths = [path for path, _label in DEFAULT_HOST_CWDS]
    assert "/var/www/dev2-rdo.redepronta.com" in paths
    assert "/var/www/dev-rdo.redepronta.com" not in paths


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin",
    [
        "https://dev2-rdo.redepronta.com/",
        "https://rdo.redepronta.com/",
    ],
)
async def test_google_oauth_authorize_accepts_rdo_origins(
    client: AsyncClient,
    origin: str,
) -> None:
    """Valida que o fluxo Google OAuth aceita redirecionamento para dev2-rdo e rdo."""
    resp = await client.get(
        "/api/v1/auth/oauth/google/authorize",
        params={"return_to": origin, "response_mode": "redirect"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "google"
    assert urlparse(data["authorization_url"]).hostname == "accounts.google.com"
    assert data["state"].startswith("authoauth1.")
