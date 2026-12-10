"""Cliente Google OAuth 2.0 específico do ToolBox (escopo gmail.readonly)."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException
from src.slices.toolbox.crypto import decrypt_secret, sign_oauth_state
from src.slices.toolbox.models import ToolboxWorkspaceOAuthConfig

GMAIL_OAUTH_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly "
    "https://www.googleapis.com/auth/userinfo.email"
)
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"


def resolve_google_redirect_uri(request: Request | None = None) -> str:
    """Resolve a URI de callback pública respeitando proxies reversos e FRONTEND_URL."""
    callback_path = f"{settings.API_V1_STR}/toolbox/oauth/google/callback"
    if request is not None:
        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
        forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
        if forwarded_host:
            proto = forwarded_proto or request.url.scheme or "https"
            return f"{proto}://{forwarded_host}{callback_path}"
        host = request.headers.get("host") or request.url.netloc
        if host and "localhost" not in host and "127.0.0.1" not in host:
            proto = forwarded_proto or request.url.scheme or "https"
            return f"{proto}://{host}{callback_path}"
        if settings.FRONTEND_URL and "localhost" not in settings.FRONTEND_URL:
            return f"{settings.FRONTEND_URL.rstrip('/')}{callback_path}"
        base = str(request.base_url).rstrip("/")
        return f"{base}{callback_path}"
    return f"{settings.FRONTEND_URL.rstrip('/')}{callback_path}"


async def resolve_effective_google_oauth_credentials(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> tuple[str, str, str]:
    """Retorna `(client_id, client_secret, source)` priorizando override ativo do workspace."""
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "google",
            )
        )
    ).first()
    if ws_cfg and ws_cfg.is_enabled and ws_cfg.client_id.strip():
        secret = decrypt_secret(ws_cfg.client_secret_encrypted) or ""
        if secret.strip():
            return ws_cfg.client_id.strip(), secret.strip(), "workspace"

    if settings.GOOGLE_CLIENT_ID.strip() and settings.GOOGLE_CLIENT_SECRET.strip():
        return settings.GOOGLE_CLIENT_ID.strip(), settings.GOOGLE_CLIENT_SECRET.strip(), "server"

    raise AppException(
        message=(
            "Google OAuth 2.0 não configurado. Configure Client ID e Client Secret do Google "
            "na aba Conexões do ToolBox ou use IMAP + Senha de App."
        ),
        status_code=400,
        code="TOOLBOX_GOOGLE_OAUTH_NOT_CONFIGURED",
    )


def build_google_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    connection_name: str | None = None,
    return_path: str = "/tools/importar-emails",
) -> str:
    """Constrói a URL de autorização OAuth 2.0 do Google com state HMAC assinado."""
    safe_return = return_path.strip() if return_path and return_path.strip().startswith("/") else "/tools/importar-emails"
    state = sign_oauth_state(
        {
            "workspace_id": str(workspace_id),
            "user_id": str(user_id),
            "connection_name": (connection_name or "").strip()[:160],
            "return_path": safe_return[:255],
        }
    )
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": GMAIL_OAUTH_SCOPES,
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent select_account",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


async def exchange_google_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> dict[str, Any]:
    """Troca o authorization code por tokens e consulta o e-mail da conta Google."""
    async with httpx.AsyncClient(timeout=20.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            detail = token_resp.text[:300]
            raise AppException(
                message=f"Falha ao trocar código OAuth com o Google: {detail}",
                status_code=400,
                code="TOOLBOX_GOOGLE_OAUTH_EXCHANGE_FAILED",
            )
        token_data = token_resp.json()
        access_token = str(token_data.get("access_token") or "")
        if not access_token:
            raise AppException(
                message="Google não retornou access_token válido.",
                status_code=400,
                code="TOOLBOX_GOOGLE_OAUTH_EXCHANGE_FAILED",
            )

        user_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if user_resp.status_code != 200:
            raise AppException(
                message="Falha ao obter o e-mail do perfil Google autorizado.",
                status_code=400,
                code="TOOLBOX_GOOGLE_USERINFO_FAILED",
            )
        user_info = user_resp.json()
        email = str(user_info.get("email") or "").strip().lower()
        if not email:
            raise AppException(
                message="Perfil Google não retornou endereço de e-mail.",
                status_code=400,
                code="TOOLBOX_GOOGLE_USERINFO_FAILED",
            )

    return {
        "email": email,
        "access_token": access_token,
        "refresh_token": str(token_data.get("refresh_token") or ""),
        "expires_in": int(token_data.get("expires_in") or 3600),
        "scope": str(token_data.get("scope") or GMAIL_OAUTH_SCOPES),
    }


async def refresh_google_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str,
) -> dict[str, Any]:
    """Renova o access_token usando o refresh_token armazenado."""
    if not refresh_token.strip():
        raise AppException(
            message="Refresh token Google ausente. Reconecte a conta Google no ToolBox.",
            status_code=401,
            code="TOOLBOX_GOOGLE_REFRESH_MISSING",
        )
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "refresh_token": refresh_token.strip(),
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
            },
        )
    if resp.status_code != 200:
        raise AppException(
            message="Sessão Google expirada ou revogada. Reconecte a conta no ToolBox.",
            status_code=401,
            code="TOOLBOX_GOOGLE_REFRESH_FAILED",
        )
    data = resp.json()
    access_token = str(data.get("access_token") or "")
    if not access_token:
        raise AppException(
            message="Resposta inválida ao renovar token do Google.",
            status_code=401,
            code="TOOLBOX_GOOGLE_REFRESH_FAILED",
        )
    return {
        "access_token": access_token,
        "expires_in": int(data.get("expires_in") or 3600),
    }
