"""Cliente OAuth 2.0 do Conta Azul (API v2) específico do App ToolBox."""

from __future__ import annotations

import base64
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


def resolve_conta_azul_redirect_uri(request: Request | None = None) -> str:
    """Resolve a URI de callback pública do Conta Azul respeitando proxies reversos."""
    callback_path = f"{settings.API_V1_STR}/toolbox/oauth/conta-azul/callback"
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


async def resolve_effective_conta_azul_oauth_credentials(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> tuple[str, str, str]:
    """Retorna `(client_id, client_secret, source)` exclusivamente da configuração ativa do workspace."""
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "conta_azul",
            )
        )
    ).first()
    if ws_cfg is not None and not ws_cfg.is_enabled:
        raise AppException(
            message=(
                "A integração Conta Azul está desativada neste workspace. "
                "Ative-a em /tools/conexoes/conta-azul."
            ),
            status_code=403,
            code="TOOLBOX_CONTA_AZUL_DISABLED",
        )
    if ws_cfg is not None and ws_cfg.client_id.strip():
        secret = decrypt_secret(ws_cfg.client_secret_encrypted) or ""
        if secret.strip():
            return ws_cfg.client_id.strip(), secret.strip(), "workspace"

    raise AppException(
        message=(
            "Conta Azul OAuth 2.0 não configurado neste workspace. "
            "Configure Client ID e Client Secret em /tools/conexoes/conta-azul."
        ),
        status_code=400,
        code="TOOLBOX_CONTA_AZUL_OAUTH_NOT_CONFIGURED",
    )


def _basic_auth_header(client_id: str, client_secret: str) -> str:
    raw = f"{client_id}:{client_secret}".encode()
    return f"Basic {base64.b64encode(raw).decode('ascii')}"


def _extract_oauth_error_detail(resp: httpx.Response) -> str:
    """Extrai mensagem amigável de erro OAuth retornada pela API do Conta Azul."""
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            desc = str(payload.get("error_description") or "").strip()
            err = str(payload.get("error") or "").strip()
            if desc and err:
                return f"{err}: {desc}"
            if desc or err:
                return desc or err
    except Exception:
        pass
    return resp.text[:300].strip() or f"HTTP {resp.status_code}"


def build_conta_azul_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    connection_name: str | None = None,
    return_path: str = "/tools/conexoes/conta-azul",
    reconnect_connection_id: uuid.UUID | None = None,
) -> str:
    """Constrói a URL de autorização OAuth 2.0 do Conta Azul com state HMAC assinado."""
    safe_return = (
        return_path.strip()
        if return_path and return_path.strip().startswith("/")
        else "/tools/conexoes/conta-azul"
    )
    state_payload: dict[str, Any] = {
        "provider": "conta_azul",
        "workspace_id": str(workspace_id),
        "user_id": str(user_id),
        "connection_name": (connection_name or "").strip()[:160],
        "return_path": safe_return[:255],
    }
    if reconnect_connection_id is not None:
        state_payload["reconnect_connection_id"] = str(reconnect_connection_id)
    state = sign_oauth_state(state_payload)
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": settings.CONTA_AZUL_OAUTH_SCOPES,
    }
    sep = "&" if "?" in settings.CONTA_AZUL_AUTH_URL else "?"
    return f"{settings.CONTA_AZUL_AUTH_URL}{sep}{urlencode(params)}"


async def exchange_conta_azul_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Troca o authorization code por access_token e refresh_token no Conta Azul."""
    headers = {
        "Authorization": _basic_auth_header(client_id, client_secret),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
    }
    async with httpx.AsyncClient(timeout=20.0, transport=transport) as client:
        resp = await client.post(settings.CONTA_AZUL_TOKEN_URL, headers=headers, data=data)

    if resp.status_code != 200:
        detail = _extract_oauth_error_detail(resp)
        raise AppException(
            message=f"Falha ao trocar código OAuth com o Conta Azul: {detail}",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_OAUTH_EXCHANGE_FAILED",
        )

    token_data = resp.json()
    access_token = str(token_data.get("access_token") or "")
    if not access_token:
        raise AppException(
            message="Conta Azul não retornou access_token válido.",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_OAUTH_EXCHANGE_FAILED",
        )

    return {
        "access_token": access_token,
        "refresh_token": str(token_data.get("refresh_token") or ""),
        "expires_in": int(token_data.get("expires_in") or 3600),
        "token_type": str(token_data.get("token_type") or "Bearer"),
        "scope": str(token_data.get("scope") or settings.CONTA_AZUL_OAUTH_SCOPES),
    }


async def refresh_conta_azul_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Renova o access_token do Conta Azul usando o refresh_token armazenado."""
    clean_refresh = refresh_token.strip()
    if not clean_refresh:
        raise AppException(
            message="Refresh token do Conta Azul ausente. Reconecte a empresa no ToolBox.",
            status_code=422,
            code="TOOLBOX_CONTA_AZUL_REFRESH_MISSING",
        )

    headers = {
        "Authorization": _basic_auth_header(client_id, client_secret),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "grant_type": "refresh_token",
        "refresh_token": clean_refresh,
    }
    async with httpx.AsyncClient(timeout=20.0, transport=transport) as client:
        resp = await client.post(settings.CONTA_AZUL_TOKEN_URL, headers=headers, data=data)

    if resp.status_code != 200:
        detail = _extract_oauth_error_detail(resp)
        raise AppException(
            message=(
                f"Sessão do Conta Azul expirada ou revogada ({detail}). "
                "Clique em Reautorizar OAuth no ToolBox."
            ),
            status_code=422,
            code="TOOLBOX_CONTA_AZUL_REFRESH_FAILED",
        )

    payload = resp.json()
    access_token = str(payload.get("access_token") or "")
    if not access_token:
        raise AppException(
            message="Resposta inválida ao renovar token do Conta Azul.",
            status_code=502,
            code="TOOLBOX_CONTA_AZUL_REFRESH_FAILED",
        )

    return {
        "access_token": access_token,
        "refresh_token": str(payload.get("refresh_token") or clean_refresh),
        "expires_in": int(payload.get("expires_in") or 3600),
        "token_type": str(payload.get("token_type") or "Bearer"),
    }
