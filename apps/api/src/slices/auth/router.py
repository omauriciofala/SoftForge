import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.core.queue import get_queue
from src.core.ratelimit import check_rate_limit
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.auth.oauth import get_oauth_provider
from src.slices.auth.schemas import (
    OAuthAuthorizeResponse,
    OAuthCallbackResponse,
    RefreshTokenRequest,
    RevokeOtherSessionsResponse,
    TableColumnSavedState,
    TokenResponse,
    UserLoginRequest,
    UserPasswordChangeRequest,
    UserProfileUpdateRequest,
    UserRegisterRequest,
    UserResponse,
    UserSecuritySummaryResponse,
    UserTableColumnSingleUpdateRequest,
)
from src.slices.auth.service import (
    authenticate_or_link_oauth_user,
    authenticate_user,
    change_user_password,
    create_tokens_for_user,
    create_user,
    get_user_security_summary,
    refresh_tokens,
    revoke_other_user_sessions,
    revoke_refresh_token,
    update_user_profile,
    update_user_table_column_config,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])


def _set_auth_cookies(response: Response, tokens: TokenResponse) -> None:
    is_secure = settings.is_production
    response.set_cookie(
        key="access_token",
        value=tokens.access_token,
        httponly=True,
        secure=is_secure,
        samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    response.set_cookie(
        key="refresh_token",
        value=tokens.refresh_token,
        httponly=True,
        secure=is_secure,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
    )



@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar novo usuário",
    description="Cria uma nova conta de usuário no sistema e enfileira e-mail de boas-vindas assíncrono.",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="auth_register"))],
)
async def register(
    req: UserRegisterRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    user = await create_user(session, req)
    queue = await get_queue()
    await queue.enqueue(
        "send_transactional_email",
        to_email=user.email,
        subject="Bem-vindo ao SoftForge!",
        body_html=f"<p>Olá {user.full_name or 'Desenvolvedor'}, sua conta no SoftForge foi criada com sucesso!</p>",
    )
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Autenticar usuário",
    description="Valida e-mail e senha, retornando tokens JWT e gravando cookies HttpOnly.",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="auth_login"))],
)
async def login(
    req: UserLoginRequest,
    response: Response,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    user = await authenticate_user(session, req)
    tokens = await create_tokens_for_user(session, user)
    _set_auth_cookies(response, tokens)
    await log_audit_event(
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        user_email=user.email,
        request=request,
    )
    return tokens


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Renovar token de acesso",
    description="Emite um novo par de tokens a partir de um refresh token válido (body ou cookie HttpOnly) ou keep-alive de sessão ativa.",
)
async def refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
    req: RefreshTokenRequest | None = None,
) -> TokenResponse:
    body_refresh = req.refresh_token.strip() if req and req.refresh_token else None
    cookie_refresh = request.cookies.get("refresh_token")
    candidates = list(dict.fromkeys([t for t in (body_refresh, cookie_refresh) if t]))

    for candidate in candidates:
        try:
            tokens = await refresh_tokens(session, candidate)
            _set_auth_cookies(response, tokens)
            return tokens
        except Exception:
            # Se o candidato falhar (ex.: body defasado em outra aba), tenta o próximo candidato ou keep-alive
            pass

    auth_header = request.headers.get("Authorization", "")
    access_candidate = (
        auth_header.removeprefix("Bearer ").strip()
        if auth_header.startswith("Bearer ")
        else request.cookies.get("access_token")
    )
    if access_candidate:
        import uuid as _uuid

        from src.core.security import decode_token
        from src.slices.auth.service import get_user_by_id

        try:
            payload = decode_token(access_candidate)
            if payload.get("type") == "access" and payload.get("sub"):
                user = await get_user_by_id(session, _uuid.UUID(str(payload["sub"])))
                if user and user.is_active:
                    tokens = await create_tokens_for_user(session, user)
                    _set_auth_cookies(response, tokens)
                    return tokens
        except Exception:
            pass

    tokens = await refresh_tokens(session, candidates[0] if candidates else "")
    _set_auth_cookies(response, tokens)
    return tokens


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Encerrar sessão",
    description="Invalida o refresh token no banco de dados e limpa os cookies de autenticação do navegador.",
)
async def logout(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
    body: RefreshTokenRequest | None = None,
) -> dict[str, str]:
    refresh_token = (
        (body.refresh_token if body else None)
        or request.cookies.get("refresh_token")
    )
    if refresh_token:
        await revoke_refresh_token(session, refresh_token)

    response.delete_cookie(key="access_token")
    response.delete_cookie(key="refresh_token")
    return {"message": "Sessão encerrada com sucesso"}


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Obter dados do usuário autenticado",
    description="Retorna os detalhes do usuário logado atualmente.",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Atualizar perfil do usuário autenticado",
    description="Atualiza nome completo, endereço de e-mail e URL de foto/avatar do usuário logado.",
)
async def update_me(
    req: UserProfileUpdateRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    updated_user = await update_user_profile(session, current_user, req)
    await log_audit_event(
        action="auth.profile_update",
        resource_type="user",
        resource_id=str(updated_user.id),
        user_id=updated_user.id,
        user_email=updated_user.email,
        request=request,
    )
    return UserResponse.model_validate(updated_user)


@router.put(
    "/me/table-columns",
    response_model=dict[str, TableColumnSavedState],
    summary="Salvar ou restaurar colunas customizadas de uma grid por usuário",
    description="Persiste no banco de dados (users.table_columns_config) a seleção e ordenação de colunas de uma grid canônica para o usuário autenticado.",
)
async def update_my_table_columns(
    req: UserTableColumnSingleUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, TableColumnSavedState]:
    updated_map = await update_user_table_column_config(session, current_user, req)
    return {
        k: TableColumnSavedState(
            order=v.get("order", []) if isinstance(v, dict) else [],
            hidden=v.get("hidden", []) if isinstance(v, dict) else [],
        )
        for k, v in updated_map.items()
        if isinstance(v, dict)
    }


@router.post(
    "/me/password",
    status_code=status.HTTP_200_OK,
    summary="Alterar senha do usuário autenticado",
    description="Valida a senha atual e define uma nova senha de acesso para o usuário logado.",
)
async def update_my_password(
    req: UserPasswordChangeRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    await change_user_password(session, current_user, req)
    await log_audit_event(
        action="auth.password_change",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return {"message": "Senha de acesso atualizada com sucesso."}


@router.get(
    "/me/security",
    response_model=UserSecuritySummaryResponse,
    summary="Resumo de segurança e sessões do usuário autenticado",
    description="Retorna e-mail, existência de senha local, provedores OAuth vinculados e contagem de sessões ativas.",
)
async def get_my_security(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserSecuritySummaryResponse:
    return await get_user_security_summary(session, current_user)


@router.post(
    "/me/sessions/revoke-others",
    response_model=RevokeOtherSessionsResponse,
    summary="Encerrar outras sessões ativas do usuário",
    description="Revoga todos os refresh tokens ativos do usuário autenticado preservando apenas a sessão atual.",
)
async def revoke_my_other_sessions(
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    body: RefreshTokenRequest | None = None,
) -> RevokeOtherSessionsResponse:
    current_refresh = (
        (body.refresh_token.strip() if body and body.refresh_token else None)
        or request.cookies.get("refresh_token")
    )
    revoked_count, active_count, new_tokens = await revoke_other_user_sessions(
        session=session,
        user=current_user,
        current_refresh_token=current_refresh,
    )
    if new_tokens is not None:
        _set_auth_cookies(response, new_tokens)

    await log_audit_event(
        action="auth.sessions_revoke_others",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    message = (
        f"{revoked_count} outra(s) sessão(ões) encerrada(s) com sucesso."
        if revoked_count > 0
        else "Nenhuma outra sessão ativa para encerrar."
    )
    return RevokeOtherSessionsResponse(
        revoked_count=revoked_count,
        active_sessions_count=active_count,
        message=message,
    )


# ==========================================
# Endpoints de Autenticação Social (OAuth2)
# ==========================================


@router.get(
    "/oauth/{provider}/authorize",
    response_model=OAuthAuthorizeResponse,
    summary="Obter URL de Autorização OAuth2",
    description="Gera a URL de redirecionamento para login via Google ou GitHub com proteção CSRF.",
)
async def oauth_authorize(
    provider: str,
    request: Request,
    redirect_uri: str | None = Query(None, description="URL de retorno personalizada"),
) -> OAuthAuthorizeResponse:
    oauth_provider = get_oauth_provider(provider)
    state = secrets.token_urlsafe(32)

    default_redirect = f"{request.base_url}api/v1/auth/oauth/{provider.lower()}/callback"
    auth_url = oauth_provider.get_authorization_url(
        state=state,
        redirect_uri=redirect_uri or default_redirect,
    )

    return OAuthAuthorizeResponse(
        authorization_url=auth_url,
        state=state,
        provider=provider.lower(),
    )


@router.get(
    "/oauth/{provider}/callback",
    response_model=OAuthCallbackResponse,
    summary="Callback de Autorização OAuth2",
    description="Processa o código retornado pelo Google/GitHub, autentica ou cria o usuário e define cookies HttpOnly.",
)
async def oauth_callback(
    provider: str,
    request: Request,
    response: Response,
    code: str = Query(..., description="Código de autorização retornado pelo provedor"),
    state: str = Query(..., description="Token de validação CSRF"),
    session: AsyncSession = Depends(get_db),
) -> OAuthCallbackResponse:
    _ = state
    oauth_provider = get_oauth_provider(provider)
    callback_redirect = f"{request.base_url}api/v1/auth/oauth/{provider.lower()}/callback"

    user_info = await oauth_provider.exchange_code(code=code, redirect_uri=callback_redirect)
    user, tokens, is_new_user = await authenticate_or_link_oauth_user(session, user_info)

    if response:
        _set_auth_cookies(response, tokens)

    await log_audit_event(
        action="auth.oauth_login",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        user_email=user.email,
        request=request,
    )

    return OAuthCallbackResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        user=UserResponse.model_validate(user),
        is_new_user=is_new_user,
    )
