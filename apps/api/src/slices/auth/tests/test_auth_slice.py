from typing import Any
from urllib.parse import urlparse

import pytest
from httpx import AsyncClient

from src import main as main_module
from src.config import settings


@pytest.mark.asyncio
async def test_healthcheck(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == settings.PROJECT_NAME
    assert data["version"] == settings.VERSION
    assert data["environment"] == settings.ENVIRONMENT
    assert isinstance(data["timestamp"], str) and data["timestamp"]
    # Valida injeção defensiva dos cabeçalhos de segurança (OWASP API8)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == "geolocation=(), camera=(), microphone=(self)"


@pytest.mark.asyncio
async def test_healthcheck_reflects_resolved_version(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_module.settings, "VERSION", "1.9.4")
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["version"] == "1.9.4"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_register_and_login_flow(client: AsyncClient) -> None:
    # 1. Registro
    reg_payload = {
        "email": "developer@softforge.com",
        "password": "SuperSecretPassword123!",
        "full_name": "Agente AI Developer",
    }
    reg_res = await client.post("/api/v1/auth/register", json=reg_payload)
    assert reg_res.status_code == 201, reg_res.text
    user_data = reg_res.json()
    assert user_data["email"] == "developer@softforge.com"
    assert user_data["full_name"] == "Agente AI Developer"
    assert "id" in user_data

    # 2. Login com sucesso
    login_payload = {
        "email": "developer@softforge.com",
        "password": "SuperSecretPassword123!",
    }
    login_res = await client.post("/api/v1/auth/login", json=login_payload)
    assert login_res.status_code == 200, login_res.text
    token_data = login_res.json()
    assert "access_token" in token_data
    assert "refresh_token" in token_data
    assert token_data["token_type"] == "bearer"

    token = token_data["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Consulta ao /me com o Bearer token
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["id"] == user_data["id"]
    assert me_data["email"] == "developer@softforge.com"

    # 4. Login com senha errada
    bad_login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "developer@softforge.com", "password": "WrongPassword!"},
    )
    assert bad_login_res.status_code == 401


@pytest.mark.asyncio
async def test_oauth_providers_and_authorize_urls(client: AsyncClient) -> None:
    """Verifica status de provedores e URLs de autorização com state HMAC para Google e GitHub."""
    providers_resp = await client.get("/api/v1/auth/oauth/providers")
    assert providers_resp.status_code == 200
    providers_data = providers_resp.json()
    assert "google" in providers_data
    assert "configured" in providers_data["google"]

    # Google
    google_resp = await client.get(
        "/api/v1/auth/oauth/google/authorize",
        params={"return_to": "https://dev2-conversa.exemplo.com/", "response_mode": "redirect"},
    )
    assert google_resp.status_code == 200
    google_data = google_resp.json()
    assert urlparse(google_data["authorization_url"]).hostname == "accounts.google.com"
    assert google_data["provider"] == "google"
    assert google_data["state"].startswith("authoauth1.")

    # GitHub
    github_resp = await client.get("/api/v1/auth/oauth/github/authorize")
    assert github_resp.status_code == 200
    github_data = github_resp.json()
    parsed_github = urlparse(github_data["authorization_url"])
    assert parsed_github.hostname == "github.com"
    assert parsed_github.path == "/login/oauth/authorize"
    assert github_data["provider"] == "github"
    assert github_data["state"].startswith("authoauth1.")


@pytest.mark.asyncio
async def test_oauth_callback_explicit_linking_login_conflict_and_unlink(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica recusa sem vínculo, vínculo explícito no perfil, conflito 409, login 302 e desvinculação."""
    from src.slices.auth.oauth import GoogleOAuthProvider, OAuthUserInfo

    monkeypatch.setattr(settings, "OAUTH_ALLOWED_RETURN_HOSTS", ".exemplo.com")

    # 1. Tentativa de login com Google sem vínculo prévio (modo JSON -> 401 e redirect -> 302)
    auth_json_resp = await client.get(
        "/api/v1/auth/oauth/google/authorize",
        params={"response_mode": "json"},
    )
    assert auth_json_resp.status_code == 200
    login_state_json = auth_json_resp.json()["state"]

    unlinked_resp = await client.get(
        "/api/v1/auth/oauth/google/callback",
        params={"code": "mock-unlinked-99", "state": login_state_json},
    )
    assert unlinked_resp.status_code == 401
    assert unlinked_resp.json()["error"] == "OAUTH_ACCOUNT_NOT_LINKED"

    auth_redir_resp = await client.get(
        "/api/v1/auth/oauth/google/authorize",
        params={
            "return_to": "https://dev2-conversa.exemplo.com/",
            "error_return_to": "https://dev2-conversa.exemplo.com/login",
            "response_mode": "redirect",
        },
    )
    assert auth_redir_resp.status_code == 200
    login_state_redir = auth_redir_resp.json()["state"]

    unlinked_redir = await client.get(
        "/api/v1/auth/oauth/google/callback",
        params={"code": "mock-unlinked-99", "state": login_state_redir},
        follow_redirects=False,
    )
    assert unlinked_redir.status_code == 302
    assert (
        unlinked_redir.headers["location"]
        == "https://dev2-conversa.exemplo.com/login?oauth_error=not_linked"
    )

    # 2. Cria usuário principal (e-mail corporativo diferente do Gmail que será vinculado)
    user_email = "usuario@example.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": user_email, "password": "Password123!", "full_name": "Ana SoftForge"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": user_email, "password": "Password123!"},
    )
    user_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # 3. Inicia fluxo de vínculo autenticado em /me/oauth/google/authorize
    link_auth = await client.get(
        "/api/v1/auth/me/oauth/google/authorize",
        headers=user_headers,
        params={"return_to": "/conta/seguranca", "response_mode": "redirect"},
    )
    assert link_auth.status_code == 200
    link_state = link_auth.json()["state"]

    async def mock_google_ana(self: Any, code: str, redirect_uri: str) -> OAuthUserInfo:
        return OAuthUserInfo(
            provider="google",
            provider_user_id="google_sub_ana_777",
            email="ana.pessoal@example.com",
            full_name="Ana Google",
            avatar_url="https://lh3.googleusercontent.com/avatar.png",
        )

    original_exchange = GoogleOAuthProvider.exchange_code
    GoogleOAuthProvider.exchange_code = mock_google_ana  # type: ignore

    try:
        link_cb = await client.get(
            "/api/v1/auth/oauth/google/callback",
            params={"code": "code-link-1", "state": link_state},
            follow_redirects=False,
        )
        assert link_cb.status_code == 302
        assert link_cb.headers["location"] == "/conta/seguranca?oauth_linked=google"

        # Verifica resumo em /me/security exibindo Google e o e-mail Google vinculado
        sec_res = await client.get("/api/v1/auth/me/security", headers=user_headers)
        assert sec_res.status_code == 200
        sec_data = sec_res.json()
        assert "google" in sec_data["oauth_providers"]
        assert len(sec_data["oauth_accounts"]) == 1
        assert sec_data["oauth_accounts"][0]["provider"] == "google"
        assert sec_data["oauth_accounts"][0]["provider_email"] == "ana.pessoal@example.com"

        # 4. Agora o login via Google autentica o usuário usuario@example.com com redirect 302 + cookies
        login_google_resp = await client.get(
            "/api/v1/auth/oauth/google/callback",
            params={"code": "code-login-1", "state": login_state_redir},
            headers={"X-Forwarded-Host": "dev-sf.exemplo.com", "X-Forwarded-Proto": "https"},
            follow_redirects=False,
        )
        assert login_google_resp.status_code == 302
        assert login_google_resp.headers["location"] == "https://dev2-conversa.exemplo.com/"
        set_cookies = login_google_resp.headers.get_list("set-cookie")
        assert any("sf_dev_access_token=" in c for c in set_cookies)

        # 5. Outro usuário não pode vincular a mesma conta Google (conflito 409)
        other_email = "outro@exemplo.com"
        await client.post(
            "/api/v1/auth/register",
            json={"email": other_email, "password": "Password123!", "full_name": "Outro Usuario"},
        )
        other_login = await client.post(
            "/api/v1/auth/login",
            json={"email": other_email, "password": "Password123!"},
        )
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}
        other_link_auth = await client.get(
            "/api/v1/auth/me/oauth/google/authorize",
            headers=other_headers,
            params={"response_mode": "json"},
        )
        assert other_link_auth.status_code == 200
        conflict_cb = await client.get(
            "/api/v1/auth/oauth/google/callback",
            params={"code": "code-conflict", "state": other_link_auth.json()["state"]},
        )
        assert conflict_cb.status_code == 409
        assert conflict_cb.json()["error"] == "OAUTH_ALREADY_LINKED_OTHER_USER"

        # 6. Desvincular Google e confirmar que login Google volta a ser recusado
        unlink_res = await client.delete("/api/v1/auth/me/oauth/google", headers=user_headers)
        assert unlink_res.status_code == 200
        assert unlink_res.json()["oauth_providers"] == []
        assert unlink_res.json()["oauth_accounts"] == []

        after_unlink = await client.get(
            "/api/v1/auth/oauth/google/callback",
            params={"code": "code-after-unlink", "state": login_state_json},
        )
        assert after_unlink.status_code == 401
        assert after_unlink.json()["error"] == "OAUTH_ACCOUNT_NOT_LINKED"
    finally:
        GoogleOAuthProvider.exchange_code = original_exchange  # type: ignore


@pytest.mark.asyncio
async def test_logout_revokes_refresh_token(client: AsyncClient) -> None:
    """Valida revogação real no servidor do refresh token ao realizar logout (OWASP API2)."""
    email = "revoketest@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Revoke Tester"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    tokens = login_resp.json()
    refresh_token = tokens["refresh_token"]

    # 1. Renovação funciona normalmente antes do logout
    ref_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert ref_resp.status_code == 200
    new_tokens = ref_resp.json()
    new_refresh_token = new_tokens["refresh_token"]

    # 2. Executa logout passando o refresh token
    logout_resp = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_refresh_token},
    )
    assert logout_resp.status_code == 200

    # 3. Tentativa de reutilizar o refresh token após logout DEVE retornar 401
    invalid_ref_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_refresh_token},
    )
    assert invalid_ref_resp.status_code == 401
    assert "revogada" in invalid_ref_resp.json()["message"].lower()


def test_settings_reconciles_database_url_with_postgres_password() -> None:
    """Garante que DATABASE_URL com fallback softforge_secret seja reconciliado com POSTGRES_PASSWORD de env_file."""
    from src.config import Settings

    cfg = Settings(
        ENVIRONMENT="staging",
        POSTGRES_PASSWORD="real_secret_password_from_env_prod_48_chars",
        DATABASE_URL="postgresql+asyncpg://softforge:softforge_secret@postgres:5432/softforge_db",
    )
    assert (
        cfg.DATABASE_URL
        == "postgresql+asyncpg://softforge:real_secret_password_from_env_prod_48_chars@postgres:5432/softforge_db"
    )


@pytest.mark.asyncio
async def test_update_profile_and_change_password(client: AsyncClient) -> None:
    """Valida edição de perfil (nome, e-mail, avatar_url) e alteração de senha autenticada."""
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "profile_user@softforge.com",
            "password": "OldPassword123!",
            "full_name": "Nome Inicial",
        },
    )
    assert reg_res.status_code == 201

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "profile_user@softforge.com", "password": "OldPassword123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # 1. Atualizar nome, e-mail, avatar_url, campos sociais (bio/cargo/departamento) e preferred_font_scale
    patch_res = await client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={
            "full_name": "Ana Souza",
            "email": "profile_updated@softforge.com",
            "avatar_url": "https://cdn.softforge.com/avatars/u1.webp",
            "bio": "Líder técnico de plataforma",
            "job_title": "Head de Engenharia",
            "department": "Produto & IA",
            "preferred_font_scale": "115%",
        },
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["full_name"] == "Ana Souza"
    assert patched["email"] == "profile_updated@softforge.com"
    assert patched["avatar_url"] == "https://cdn.softforge.com/avatars/u1.webp"
    assert patched["bio"] == "Líder técnico de plataforma"
    assert patched["job_title"] == "Head de Engenharia"
    assert patched["department"] == "Produto & IA"
    assert patched["preferred_font_scale"] == "115%"

    # 1.1 Resetar preferred_font_scale e limpar campo social opcional
    reset_scale_res = await client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"preferred_font_scale": "", "bio": ""},
    )
    assert reset_scale_res.status_code == 200
    assert reset_scale_res.json()["preferred_font_scale"] is None
    assert reset_scale_res.json()["bio"] is None

    # 2. Tentar trocar senha com senha atual errada -> HTTP 400
    bad_pw_res = await client.post(
        "/api/v1/auth/me/password",
        headers=headers,
        json={"current_password": "WrongOldPassword!", "new_password": "NewPassword456!"},
    )
    assert bad_pw_res.status_code == 400
    assert bad_pw_res.json()["error"] == "INVALID_CURRENT_PASSWORD"

    # 3. Trocar senha com senha atual correta -> HTTP 200
    ok_pw_res = await client.post(
        "/api/v1/auth/me/password",
        headers=headers,
        json={"current_password": "OldPassword123!", "new_password": "NewPassword456!"},
    )
    assert ok_pw_res.status_code == 200

    # 4. Login com a nova senha funciona
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "profile_updated@softforge.com", "password": "NewPassword456!"},
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_refresh_keep_alive_without_body_token(client: AsyncClient) -> None:
    """Valida que POST /api/v1/auth/refresh aceita renovação keep-alive sem refresh_token no JSON body."""
    email = "keepalive@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Keep Alive User"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    access_token = login_resp.json()["access_token"]

    # Renovação enviando body vazio {} e Bearer access_token (keep-alive de abas ocupadas no terminal)
    client.cookies.clear()
    keep_alive_resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Authorization": f"Bearer {access_token}"},
        json={},
    )
    assert keep_alive_resp.status_code == 200
    refreshed = keep_alive_resp.json()
    assert "access_token" in refreshed
    assert "refresh_token" in refreshed


@pytest.mark.asyncio
async def test_refresh_rotation_grace_window_and_cookie_fallback(client: AsyncClient) -> None:
    """Garante tolerância multi-aba na rotação de refresh_token (30s) e bloqueio imediato após logout."""
    email = "multitab_refresh@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Multi Tab Operator"},
    )
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    rt_1 = login_resp.json()["refresh_token"]

    # Aba 1 rotaciona rt_1 -> emite rt_2
    client.cookies.clear()
    tab1_resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_1})
    assert tab1_resp.status_code == 200
    rt_2 = tab1_resp.json()["refresh_token"]
    assert rt_2 != rt_1

    # Aba 2 dispara logo em seguida ainda com rt_1 (dentro da janela de tolerância de 30s, sem access_token válido)
    client.cookies.clear()
    tab2_resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_1})
    assert tab2_resp.status_code == 200
    rt_3 = tab2_resp.json()["refresh_token"]

    # Fallback para cookie HttpOnly válido quando o refresh_token do body é inválido/antigo
    client.cookies.set("refresh_token", rt_3)
    cookie_fallback_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": "invalid-or-very-old-body-token"},
    )
    assert cookie_fallback_resp.status_code == 200
    rt_4 = cookie_fallback_resp.json()["refresh_token"]

    # Após logout explícito, não há janela de tolerância: revogação é imediata
    client.cookies.clear()
    logout_resp = await client.post("/api/v1/auth/logout", json={"refresh_token": rt_4})
    assert logout_resp.status_code == 200
    after_logout_resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_4})
    assert after_logout_resp.status_code == 401


@pytest.mark.asyncio
async def test_security_summary_and_revoke_other_sessions_preserves_password_flow(
    client: AsyncClient,
) -> None:
    email = "security_sessions@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Security User"},
    )

    login1 = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login1.status_code == 200
    rt_1 = login1.json()["refresh_token"]

    login2 = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login2.status_code == 200
    access_2 = login2.json()["access_token"]
    rt_2 = login2.json()["refresh_token"]
    headers_2 = {"Authorization": f"Bearer {access_2}"}

    # 1. Resumo de segurança mostra has_password=True e pelo menos 2 sessões ativas
    sec_res = await client.get("/api/v1/auth/me/security", headers=headers_2)
    assert sec_res.status_code == 200, sec_res.text
    sec_data = sec_res.json()
    assert sec_data["email"] == email
    assert sec_data["has_password"] is True
    assert sec_data["oauth_providers"] == []
    assert sec_data["active_sessions_count"] >= 2

    # 2. Troca de senha NÃO revoga a sessão 1 nem a sessão 2
    pw_res = await client.post(
        "/api/v1/auth/me/password",
        headers=headers_2,
        json={"current_password": "Password123!", "new_password": "NewPassword123!"},
    )
    assert pw_res.status_code == 200

    # 3. Encerrar outras sessões mantendo apenas rt_2
    client.cookies.clear()
    revoke_res = await client.post(
        "/api/v1/auth/me/sessions/revoke-others",
        headers=headers_2,
        json={"refresh_token": rt_2},
    )
    assert revoke_res.status_code == 200, revoke_res.text
    rev_data = revoke_res.json()
    assert rev_data["revoked_count"] >= 1
    assert rev_data["active_sessions_count"] == 1

    # rt_1 foi revogado (401), mas rt_2 continua válido (200)
    client.cookies.clear()
    ref1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_1})
    assert ref1.status_code == 401

    client.cookies.clear()
    ref2 = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_2})
    assert ref2.status_code == 200

    sec_after = await client.get("/api/v1/auth/me/security", headers=headers_2)
    assert sec_after.status_code == 200
    assert sec_after.json()["active_sessions_count"] == 1


@pytest.mark.asyncio
async def test_cookie_domain_resolution_and_prod_dev_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from starlette.requests import Request

    from src.slices.auth.cookies import (
        get_access_cookie_name,
        get_refresh_cookie_name,
        read_access_cookie,
        resolve_auth_cookie_domain,
    )

    def make_req(headers: dict[str, str], cookies: str | None = None) -> Request:
        raw_headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        if cookies:
            raw_headers.append((b"cookie", cookies.encode()))
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/auth/me",
            "headers": raw_headers,
            "scheme": "http",
            "server": ("localhost", 8000),
        }
        return Request(scope)

    monkeypatch.setattr(settings, "AUTH_COOKIE_DOMAIN", None)
    monkeypatch.setattr(
        settings, "OAUTH_ALLOWED_RETURN_HOSTS", ".exemplo.com,.interno.exemplo.com"
    )
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")

    assert resolve_auth_cookie_domain(make_req({"host": "localhost:5173"})) is None
    assert resolve_auth_cookie_domain(make_req({"host": "127.0.0.1:8000"})) is None
    assert (
        resolve_auth_cookie_domain(make_req({"host": "sf.exemplo.com"}))
        == ".exemplo.com"
    )
    assert (
        resolve_auth_cookie_domain(make_req({"host": "dev-sf.exemplo.com"}))
        == ".exemplo.com"
    )
    assert (
        resolve_auth_cookie_domain(make_req({"host": "dev2-sf.exemplo.com"}))
        == ".exemplo.com"
    )
    assert (
        resolve_auth_cookie_domain(make_req({"host": "sf.interno.exemplo.com"}))
        == ".interno.exemplo.com"
    )
    assert (
        resolve_auth_cookie_domain(make_req({"host": "app.cliente.com.br"}))
        == ".cliente.com.br"
    )

    # Em desenvolvimento no domínio compartilhado usa nomes isolados sf_dev_* sem ler access_token de prod
    dev_req = make_req(
        {"host": "dev2-docs.exemplo.com"},
        cookies="access_token=prod-jwt; sf_dev_access_token=dev-jwt",
    )
    assert get_access_cookie_name(dev_req) == "sf_dev_access_token"
    assert get_refresh_cookie_name(dev_req) == "sf_dev_refresh_token"
    assert read_access_cookie(dev_req) == "dev-jwt"

    dev_only_prod_cookie_req = make_req(
        {"host": "dev2-docs.exemplo.com"},
        cookies="access_token=prod-jwt",
    )
    assert read_access_cookie(dev_only_prod_cookie_req) is None

    # Em produção usa os nomes canônicos access_token / refresh_token e respeita override
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    prod_req = make_req(
        {"host": "docs.exemplo.com"},
        cookies="access_token=prod-jwt; sf_dev_access_token=dev-jwt",
    )
    assert get_access_cookie_name(prod_req) == "access_token"
    assert get_refresh_cookie_name(prod_req) == "refresh_token"
    assert read_access_cookie(prod_req) == "prod-jwt"

    monkeypatch.setattr(settings, "AUTH_COOKIE_DOMAIN", "custom.exemplo.com")
    assert resolve_auth_cookie_domain(prod_req) == ".custom.exemplo.com"


@pytest.mark.asyncio
async def test_sso_cross_subdomain_cookies_prod_and_dev_flows(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = "sso_docs@exemplo.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SsoPassword123!", "full_name": "SSO Operator"},
    )

    # 1. Produção: login em sf.exemplo.com emite cookies no domínio pai .exemplo.com
    monkeypatch.setattr(settings, "AUTH_COOKIE_DOMAIN", None)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    client.cookies.clear()
    prod_login = await client.post(
        "/api/v1/auth/login",
        headers={"host": "sf.exemplo.com", "x-forwarded-proto": "https"},
        json={"email": email, "password": "SsoPassword123!"},
    )
    assert prod_login.status_code == 200
    prod_set_cookies = prod_login.headers.get_list("set-cookie")
    assert any(
        "access_token=" in h and "Domain=.exemplo.com" in h and "HttpOnly" in h and "Secure" in h
        for h in prod_set_cookies
    )
    assert any(
        "refresh_token=" in h and "Domain=.exemplo.com" in h and "HttpOnly" in h
        for h in prod_set_cookies
    )

    prod_access = prod_login.json()["access_token"]
    prod_refresh = prod_login.json()["refresh_token"]

    # Requisições subsequentes em docs.exemplo.com autenticam via cookie compartilhado
    client.cookies.clear()
    me_docs = await client.get(
        "/api/v1/auth/me",
        headers={
            "host": "docs.exemplo.com",
            "x-forwarded-proto": "https",
            "cookie": f"access_token={prod_access}",
        },
    )
    assert me_docs.status_code == 200
    assert me_docs.json()["email"] == email

    docs_boot = await client.get(
        "/api/v1/docs/public/bootstrap",
        headers={
            "host": "docs.exemplo.com",
            "x-forwarded-proto": "https",
            "cookie": f"access_token={prod_access}",
        },
    )
    assert docs_boot.status_code == 200
    assert docs_boot.json()["authenticated"] is True
    assert docs_boot.json()["user_email"] == email

    # Logout limpa tanto host-only quanto Domain=.exemplo.com
    prod_logout = await client.post(
        "/api/v1/auth/logout",
        headers={
            "host": "docs.exemplo.com",
            "x-forwarded-proto": "https",
            "cookie": f"access_token={prod_access}; refresh_token={prod_refresh}",
        },
    )
    assert prod_logout.status_code == 200
    logout_cookies = prod_logout.headers.get_list("set-cookie")
    assert any("access_token=" in h and "Max-Age=0" in h and "Domain=.exemplo.com" not in h for h in logout_cookies)
    assert any("access_token=" in h and "Max-Age=0" in h and "Domain=.exemplo.com" in h for h in logout_cookies)

    # 2. Desenvolvimento: emite sf_dev_* em .exemplo.com e ignora access_token de produção
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    client.cookies.clear()
    dev_login = await client.post(
        "/api/v1/auth/login",
        headers={"host": "dev-sf.exemplo.com", "x-forwarded-proto": "https"},
        json={"email": email, "password": "SsoPassword123!"},
    )
    assert dev_login.status_code == 200
    dev_set_cookies = dev_login.headers.get_list("set-cookie")
    assert any(
        "sf_dev_access_token=" in h and "Domain=.exemplo.com" in h and "Secure" in h
        for h in dev_set_cookies
    )
    dev_access = dev_login.json()["access_token"]

    # Cookie de prod não autentica dev-docs, enquanto sf_dev_access_token autentica normalmente
    dev_docs_with_prod_cookie = await client.get(
        "/api/v1/docs/public/bootstrap",
        headers={
            "host": "dev-docs.exemplo.com",
            "cookie": f"access_token={prod_access}",
        },
    )
    assert dev_docs_with_prod_cookie.status_code == 200
    assert dev_docs_with_prod_cookie.json()["authenticated"] is False

    dev_docs_with_dev_cookie = await client.get(
        "/api/v1/docs/public/bootstrap",
        headers={
            "host": "dev-docs.exemplo.com",
            "cookie": f"sf_dev_access_token={dev_access}",
        },
    )
    assert dev_docs_with_dev_cookie.status_code == 200
    assert dev_docs_with_dev_cookie.json()["authenticated"] is True






