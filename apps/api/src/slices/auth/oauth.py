import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
from fastapi import Request

from src.config import settings
from src.core.errors import AppException

_AUTH_STATE_PREFIX = "authoauth1."
_INTERNAL_OAUTH_HOSTS = {
    "localhost",
    "127.0.0.1",
    "softforge-dev-api",
    "softforge-prod-api",
    "api",
    "test",
    "testserver",
}


def _derive_auth_oauth_state_key() -> bytes:
    secret = settings.SECRET_KEY.encode("utf-8")
    return hashlib.sha256(b"sf-auth-oauth-state-v1:" + secret).digest()


def _is_test_environment() -> bool:
    return (
        os.environ.get("TESTING") == "1"
        or "PYTEST_CURRENT_TEST" in os.environ
        or settings.ENVIRONMENT.strip().lower() in {"test", "testing"}
    )


def sign_auth_oauth_state(payload: dict[str, Any], ttl_seconds: int = 600) -> str:
    """Assina state OAuth com HMAC-SHA256 e expiração (TTL padrão 10 min)."""
    now = int(time.time())
    body = {
        **payload,
        "iat": now,
        "exp": now + max(60, int(ttl_seconds)),
        "nonce": secrets.token_urlsafe(12),
    }
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(
        _derive_auth_oauth_state_key(),
        b64_body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{_AUTH_STATE_PREFIX}{b64_body}.{b64_sig}"


def verify_auth_oauth_state(state: str | None) -> dict[str, Any]:
    """Valida assinatura HMAC-SHA256 e expiração do state OAuth."""
    if not state or not state.startswith(_AUTH_STATE_PREFIX):
        raise AppException(
            message="Parâmetro state OAuth ausente ou inválido.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        )
    rest = state[len(_AUTH_STATE_PREFIX) :]
    if "." not in rest:
        raise AppException(
            message="Parâmetro state OAuth malformado.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        )
    b64_body, b64_sig = rest.split(".", 1)
    expected_sig = hmac.new(
        _derive_auth_oauth_state_key(),
        b64_body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    if not hmac.compare_digest(b64_sig, expected_b64):
        raise AppException(
            message="Assinatura do state OAuth inválida ou adulterada.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        )

    padded = b64_body + "=" * (-len(b64_body) % 4)
    try:
        decoded = json.loads(
            base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        )
    except Exception as exc:
        raise AppException(
            message="Conteúdo do state OAuth inválido.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        ) from exc
    if not isinstance(decoded, dict):
        raise AppException(
            message="Payload do state OAuth inválido.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        )
    exp = int(decoded.get("exp") or 0)
    if exp < int(time.time()):
        raise AppException(
            message="Sessão de autenticação Google expirada. Tente novamente.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        )
    return decoded


def sanitize_oauth_return_url(raw_url: str | None, fallback: str = "/") -> str:
    """Restringe URLs de retorno a paths relativos seguros ou domínios redepronta.com/localhost."""
    if not raw_url:
        return fallback
    cleaned = raw_url.strip()
    if not cleaned:
        return fallback
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned
    try:
        parsed = urlparse(cleaned)
    except Exception:
        return fallback
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and (
        host == "redepronta.com" or host.endswith(".redepronta.com")
    ):
        return cleaned
    if parsed.scheme in {"http", "https"} and host in {"localhost", "127.0.0.1"}:
        return cleaned
    return fallback


def _extract_public_host(raw_host: str | None) -> str:
    if not raw_host:
        return ""
    candidate = raw_host.split(",")[0].strip()
    hostname = candidate.split(":")[0].strip().lower()
    if not hostname or hostname in _INTERNAL_OAUTH_HOSTS:
        return ""
    return candidate


def resolve_auth_oauth_redirect_uri(request: Request, provider: str) -> str:
    """Resolve a URI pública de callback respeitando proxies reversos e FRONTEND_URL."""
    callback_path = f"{settings.API_V1_STR}/auth/oauth/{provider.lower()}/callback"
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    forwarded_host = _extract_public_host(request.headers.get("x-forwarded-host"))
    if forwarded_host:
        proto = forwarded_proto or request.url.scheme or "https"
        return f"{proto}://{forwarded_host}{callback_path}"

    direct_host = _extract_public_host(request.headers.get("host") or request.url.netloc)
    if direct_host:
        proto = forwarded_proto or request.url.scheme or "https"
        return f"{proto}://{direct_host}{callback_path}"

    frontend = (settings.FRONTEND_URL or "").strip().rstrip("/")
    if frontend:
        frontend_host = (urlparse(frontend).hostname or "").lower()
        if frontend_host and frontend_host not in _INTERNAL_OAUTH_HOSTS:
            return f"{frontend}{callback_path}"

    return f"{str(request.base_url).rstrip('/')}{callback_path}"


@dataclass
class OAuthUserInfo:
    provider: str
    provider_user_id: str
    email: str
    full_name: str
    avatar_url: str | None = None


class BaseOAuthProvider:
    provider_name: str = ""

    def get_authorization_url(self, state: str, redirect_uri: str) -> str:
        raise NotImplementedError

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthUserInfo:
        raise NotImplementedError


class GoogleOAuthProvider(BaseOAuthProvider):
    provider_name = "google"

    def __init__(self) -> None:
        self.client_id = settings.GOOGLE_CLIENT_ID.strip()
        self.client_secret = settings.GOOGLE_CLIENT_SECRET.strip()
        self.is_configured = bool(self.client_id and self.client_secret)

    def get_authorization_url(self, state: str, redirect_uri: str) -> str:
        if not self.is_configured and not _is_test_environment():
            raise AppException(
                message="Login com Google não está configurado neste servidor.",
                status_code=503,
                code="GOOGLE_OAUTH_NOT_CONFIGURED",
            )
        params = {
            "client_id": self.client_id or "mock-google-client-id",
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "state": state,
            "prompt": "select_account",
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthUserInfo:
        if _is_test_environment() and (code.startswith("mock-") or not self.is_configured):
            clean_id = code.replace("mock-", "") or "user_123"
            return OAuthUserInfo(
                provider="google",
                provider_user_id=f"google_{clean_id}",
                email=f"user.{clean_id}@gmail.com",
                full_name=f"Google User {clean_id}",
                avatar_url=f"https://lh3.googleusercontent.com/a/{clean_id}",
            )

        if not self.is_configured:
            raise AppException(
                message="Login com Google não está configurado neste servidor.",
                status_code=503,
                code="GOOGLE_OAUTH_NOT_CONFIGURED",
            )

        async with httpx.AsyncClient(timeout=20.0) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if token_resp.status_code != 200:
                raise AppException(
                    "Falha ao trocar código de autorização com o Google.",
                    status_code=400,
                    code="OAUTH_TOKEN_EXCHANGE_FAILED",
                )

            token_data = token_resp.json()
            access_token = token_data.get("access_token")
            if not access_token:
                raise AppException(
                    "Google não retornou token de acesso válido.",
                    status_code=400,
                    code="OAUTH_TOKEN_EXCHANGE_FAILED",
                )

            user_resp = await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if user_resp.status_code != 200:
                raise AppException(
                    "Falha ao obter perfil do usuário no Google.",
                    status_code=400,
                    code="OAUTH_USERINFO_FAILED",
                )

            info: dict[str, Any] = user_resp.json()
            if info.get("verified_email") is False:
                raise AppException(
                    "O e-mail da conta Google não está verificado.",
                    status_code=400,
                    code="OAUTH_EMAIL_NOT_VERIFIED",
                )
            google_id = str(info.get("id") or "").strip()
            email = str(info.get("email") or "").strip().lower()
            if not google_id or not email:
                raise AppException(
                    "Perfil Google não retornou identificador ou e-mail válido.",
                    status_code=400,
                    code="OAUTH_USERINFO_FAILED",
                )

            return OAuthUserInfo(
                provider="google",
                provider_user_id=google_id,
                email=email,
                full_name=str(info.get("name") or email.split("@")[0]),
                avatar_url=info.get("picture"),
            )


class GitHubOAuthProvider(BaseOAuthProvider):
    provider_name = "github"

    def __init__(self) -> None:
        self.client_id = settings.GITHUB_CLIENT_ID.strip()
        self.client_secret = settings.GITHUB_CLIENT_SECRET.strip()
        self.is_configured = bool(self.client_id and self.client_secret)

    def get_authorization_url(self, state: str, redirect_uri: str) -> str:
        params = {
            "client_id": self.client_id or "mock-github-client-id",
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
        }
        return f"https://github.com/login/oauth/authorize?{urlencode(params)}"

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthUserInfo:
        # Mock offline para dev e testes locais
        if _is_test_environment() and (code.startswith("mock-") or not self.is_configured):
            clean_id = code.replace("mock-", "") or "user_123"
            return OAuthUserInfo(
                provider="github",
                provider_user_id=f"github_{clean_id}",
                email=f"user.{clean_id}@users.noreply.github.com",
                full_name=f"GitHub User {clean_id}",
                avatar_url=f"https://avatars.githubusercontent.com/u/{clean_id}",
            )

        if not self.is_configured:
            raise AppException(
                message="Login com GitHub não está configurado neste servidor.",
                status_code=503,
                code="GITHUB_OAUTH_NOT_CONFIGURED",
            )

        async with httpx.AsyncClient(timeout=20.0) as client:
            token_resp = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "code": code,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": redirect_uri,
                },
            )
            if token_resp.status_code != 200:
                raise AppException("Falha ao trocar código de autorização com o GitHub.", status_code=400)

            token_data = token_resp.json()
            access_token = token_data.get("access_token")

            user_resp = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
            )
            if user_resp.status_code != 200:
                raise AppException("Falha ao obter perfil do usuário no GitHub.", status_code=400)

            info: dict[str, Any] = user_resp.json()

            # Busca e-mail principal caso o perfil seja privado
            email = info.get("email")
            if not email:
                emails_resp = await client.get(
                    "https://api.github.com/user/emails",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if emails_resp.status_code == 200:
                    emails = emails_resp.json()
                    primary = next((e for e in emails if e.get("primary")), None)
                    email = primary["email"] if primary else emails[0]["email"]

            return OAuthUserInfo(
                provider="github",
                provider_user_id=str(info["id"]),
                email=email or f"{info['login']}@users.noreply.github.com",
                full_name=info.get("name") or info["login"],
                avatar_url=info.get("avatar_url"),
            )


def get_oauth_provider(provider: str) -> BaseOAuthProvider:
    providers: dict[str, type[BaseOAuthProvider]] = {
        "google": GoogleOAuthProvider,
        "github": GitHubOAuthProvider,
    }
    provider_cls = providers.get(provider.lower())
    if not provider_cls:
        raise AppException(
            f"Provedor OAuth '{provider}' não suportado. Use 'google' ou 'github'.",
            status_code=400,
        )
    return provider_cls()
