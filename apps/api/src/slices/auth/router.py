import uuid as _uuid
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException
from src.core.queue import get_queue
from src.core.ratelimit import check_rate_limit
from src.core.security import decode_token
from src.slices.audit.service import log_audit_event
from src.slices.auth.cookies import (
    clear_auth_cookies,
    extract_request_host,
    read_access_cookie,
    read_refresh_cookie,
    set_auth_cookies,
)
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.dev_access import router as dev_access_router
from src.slices.auth.models import User
from src.slices.auth.oauth import (
    GoogleOAuthProvider,
    _is_test_environment,
    consume_oauth_handoff_ticket,
    create_oauth_handoff_ticket,
    get_oauth_provider,
    is_allowed_oauth_return_origin,
    normalize_oauth_origin,
    resolve_auth_oauth_redirect_uri,
    resolve_central_oauth_redirect_uri,
    sanitize_oauth_return_url,
    sign_auth_oauth_state,
    verify_auth_oauth_state,
)
from src.slices.auth.schemas import (
    OAuthAuthorizeResponse,
    OAuthCallbackResponse,
    OAuthExchangeRequest,
    OAuthLinkResultResponse,
    OAuthProvidersListResponse,
    OAuthProviderStatusResponse,
    OAuthTransferPreviewResponse,
    OAuthTransferRequest,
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
    authenticate_linked_oauth_user,
    authenticate_user,
    change_user_password,
    confirm_oauth_transfer,
    create_tokens_for_user,
    create_user,
    get_user_by_id,
    get_user_security_summary,
    link_oauth_account_to_user,
    preview_oauth_transfer,
    refresh_tokens,
    request_oauth_transfer,
    revoke_other_user_sessions,
    revoke_refresh_token,
    unlink_oauth_account_from_user,
    update_user_profile,
    update_user_table_column_config,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])
router.include_router(dev_access_router)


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
    set_auth_cookies(response, request, tokens)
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
    dependencies=[
        Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="auth_refresh"))
    ],
)
async def refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
    req: RefreshTokenRequest | None = None,
) -> TokenResponse:
    body_refresh = req.refresh_token.strip() if req and req.refresh_token else None
    cookie_refresh = read_refresh_cookie(request)
    candidates = list(dict.fromkeys([t for t in (body_refresh, cookie_refresh) if t]))

    for candidate in candidates:
        try:
            tokens = await refresh_tokens(session, candidate)
            set_auth_cookies(response, request, tokens)
            return tokens
        except Exception:
            # Se o candidato falhar (ex.: body defasado em outra aba), tenta o próximo candidato ou keep-alive
            pass

    auth_header = request.headers.get("Authorization", "")
    access_candidate = (
        auth_header.removeprefix("Bearer ").strip()
        if auth_header.startswith("Bearer ")
        else read_access_cookie(request)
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
                    set_auth_cookies(response, request, tokens)
                    return tokens
        except Exception:
            pass

    tokens = await refresh_tokens(session, candidates[0] if candidates else "")
    set_auth_cookies(response, request, tokens)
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
        or read_refresh_cookie(request)
    )
    if refresh_token:
        await revoke_refresh_token(session, refresh_token)

    clear_auth_cookies(response, request)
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
        or read_refresh_cookie(request)
    )
    revoked_count, active_count, new_tokens = await revoke_other_user_sessions(
        session=session,
        user=current_user,
        current_refresh_token=current_refresh,
    )
    if new_tokens is not None:
        set_auth_cookies(response, request, new_tokens)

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


def _append_query_params(url: str, extra_params: dict[str, str]) -> str:
    parsed = urlparse(url)
    query_items = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query_items.update(extra_params)
    new_query = urlencode(query_items)
    return urlunparse(parsed._replace(query=new_query))


@router.get(
    "/oauth/providers",
    response_model=OAuthProvidersListResponse,
    summary="Listar provedores OAuth configurados",
    description="Indica se o login social (ex.: Google) está configurado e habilitado neste servidor.",
)
async def list_oauth_providers() -> OAuthProvidersListResponse:
    google = GoogleOAuthProvider()
    return OAuthProvidersListResponse(
        google=OAuthProviderStatusResponse(
            enabled=google.is_configured,
            configured=google.is_configured,
        )
    )


@router.get(
    "/oauth/{provider}/authorize",
    response_model=OAuthAuthorizeResponse,
    summary="Obter URL de Autorização OAuth2",
    description="Gera a URL de redirecionamento para login via conta OAuth previamente vinculada.",
)
async def oauth_authorize(
    provider: str,
    request: Request,
    redirect_uri: str | None = Query(None, description="URL de retorno personalizada"),
    return_to: str | None = Query(None, description="Destino após login bem-sucedido"),
    error_return_to: str | None = Query(None, description="Destino em caso de erro no login"),
    response_mode: Literal["redirect", "json"] = Query(
        "redirect",
        description="Modo de resposta no callback (redirect ou json)",
    ),
) -> OAuthAuthorizeResponse:
    clean_provider = provider.strip().lower()
    oauth_provider = get_oauth_provider(clean_provider)
    safe_return = sanitize_oauth_return_url(return_to, "/")
    safe_error_return = sanitize_oauth_return_url(error_return_to, "/login")
    state = sign_auth_oauth_state(
        {
            "mode": "login",
            "provider": clean_provider,
            "return_to": safe_return,
            "error_return_to": safe_error_return,
            "response_mode": response_mode,
        }
    )

    callback_redirect = redirect_uri or resolve_auth_oauth_redirect_uri(request, clean_provider)
    auth_url = oauth_provider.get_authorization_url(
        state=state,
        redirect_uri=callback_redirect,
    )

    return OAuthAuthorizeResponse(
        authorization_url=auth_url,
        state=state,
        provider=clean_provider,
    )


@router.get(
    "/me/oauth/{provider}/authorize",
    response_model=OAuthAuthorizeResponse,
    summary="Gerar URL para vincular conta OAuth ao usuário autenticado",
    description="Inicia fluxo OAuth2 em modo link para associar a conta Google ao usuário autenticado.",
)
async def authorize_link_my_oauth(
    provider: str,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    return_to: str | None = Query(None, description="Destino após vínculo"),
    response_mode: Literal["redirect", "json"] = Query(
        "redirect",
        description="Modo de resposta no callback (redirect ou json)",
    ),
) -> OAuthAuthorizeResponse:
    clean_provider = provider.strip().lower()
    oauth_provider = get_oauth_provider(clean_provider)
    safe_return = sanitize_oauth_return_url(return_to, "/conta/seguranca")
    state = sign_auth_oauth_state(
        {
            "mode": "link",
            "provider": clean_provider,
            "user_id": str(current_user.id),
            "return_to": safe_return,
            "error_return_to": safe_return,
            "response_mode": response_mode,
        }
    )
    callback_redirect = resolve_auth_oauth_redirect_uri(request, clean_provider)
    auth_url = oauth_provider.get_authorization_url(
        state=state,
        redirect_uri=callback_redirect,
    )
    return OAuthAuthorizeResponse(
        authorization_url=auth_url,
        state=state,
        provider=clean_provider,
    )


@router.delete(
    "/me/oauth/{provider}",
    response_model=UserSecuritySummaryResponse,
    summary="Desvincular conta OAuth do usuário autenticado",
    description="Remove o vínculo de provedor social do usuário autenticado (desde que reste outro método de login).",
)
async def unlink_my_oauth(
    provider: str,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserSecuritySummaryResponse:
    clean_provider = provider.strip().lower()
    summary = await unlink_oauth_account_from_user(session, current_user, clean_provider)
    await log_audit_event(
        action="auth.oauth_unlink",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return summary


@router.post(
    "/me/oauth/transfer/preview",
    response_model=OAuthTransferPreviewResponse,
    summary="Consultar a troca de cadastro de uma conta OAuth",
    description="Mostra de qual cadastro a conta OAuth sai e para qual vai, sem alterar nada.",
)
async def preview_my_oauth_transfer(
    body: OAuthTransferRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> OAuthTransferPreviewResponse:
    return await preview_oauth_transfer(session, current_user, body.ticket)


@router.post(
    "/me/oauth/transfer",
    response_model=UserSecuritySummaryResponse,
    summary="Confirmar a troca de cadastro de uma conta OAuth",
    description=(
        "Desvincula a conta OAuth do outro cadastro e a vincula ao usuário autenticado. "
        "Recusa se o outro cadastro ficar sem nenhuma forma de entrar."
    ),
)
async def confirm_my_oauth_transfer(
    body: OAuthTransferRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserSecuritySummaryResponse:
    source = await confirm_oauth_transfer(session, current_user, body.ticket)
    for action, affected in (
        ("auth.oauth_transfer_out", source),
        ("auth.oauth_transfer_in", current_user),
    ):
        await log_audit_event(
            action=action,
            resource_type="user",
            resource_id=str(affected.id),
            user_id=current_user.id,
            user_email=current_user.email,
            request=request,
        )
    return await get_user_security_summary(session, current_user)


@router.get(
    "/oauth/{provider}/callback",
    response_model=None,
    summary="Callback de Autorização OAuth2",
    description="Processa o retorno OAuth para vincular conta ao usuário ou autenticar uma conta vinculada.",
)
async def oauth_callback(
    provider: str,
    request: Request,
    response: Response,
    state: str = Query(..., description="Token HMAC de validação CSRF e contexto"),
    code: str | None = Query(None, description="Código de autorização retornado pelo provedor"),
    error: str | None = Query(None, description="Erro retornado pelo provedor OAuth"),
    session: AsyncSession = Depends(get_db),
) -> RedirectResponse | OAuthCallbackResponse | OAuthLinkResultResponse:
    clean_provider = provider.strip().lower()
    state_data = verify_auth_oauth_state(state)
    if str(state_data.get("provider") or "").lower() != clean_provider:
        raise AppException(
            message="Provedor OAuth divergente do state assinado.",
            status_code=400,
            code="OAUTH_INVALID_STATE",
        )

    mode = str(state_data.get("mode") or "login")
    response_mode = str(state_data.get("response_mode") or "redirect")
    default_return = "/conta/seguranca" if mode == "link" else ("/dashboard" if mode == "legendarios_login" else "/")
    default_err = "/conta/seguranca" if mode == "link" else "/login"
    return_to = sanitize_oauth_return_url(state_data.get("return_to"), default_return)
    error_return_to = sanitize_oauth_return_url(state_data.get("error_return_to"), default_err)

    validated_origin: str | None = None
    if mode == "legendarios_login":
        raw_origin = state_data.get("return_origin")
        if raw_origin:
            from src.slices.legendarios.base_service import list_active_base_domains

            allowed_domains = await list_active_base_domains(session)
            if is_allowed_oauth_return_origin(str(raw_origin), extra_hosts=allowed_domains):
                validated_origin = normalize_oauth_origin(str(raw_origin))

    def _resolve_error_redirect_url(err_code: str) -> str:
        target = error_return_to
        if (
            mode == "legendarios_login"
            and validated_origin
            and target.startswith("/")
            and not target.startswith("//")
        ):
            target = f"{validated_origin}{target}"
        return _append_query_params(target, {"oauth_error": err_code})

    if error or not code:
        err_code = "cancelled" if error == "access_denied" else "oauth_failed"
        if response_mode == "redirect":
            return RedirectResponse(
                url=_resolve_error_redirect_url(err_code),
                status_code=302,
            )
        raise AppException(
            message="Autorização OAuth cancelada ou código ausente.",
            status_code=400,
            code="OAUTH_AUTHORIZATION_FAILED",
        )

    oauth_provider = get_oauth_provider(clean_provider)
    callback_redirect = (
        resolve_central_oauth_redirect_uri(request, clean_provider)
        if mode == "legendarios_login"
        else resolve_auth_oauth_redirect_uri(request, clean_provider)
    )

    try:
        user_info = await oauth_provider.exchange_code(code=code, redirect_uri=callback_redirect)

        if mode == "legendarios_login":
            from src.slices.legendarios.auth_service import (
                authenticate_or_provision_legendario_oauth,
            )

            raw_base_id = str(state_data.get("base_id") or "").strip()
            parsed_base_id: _uuid.UUID | None = None
            if raw_base_id:
                try:
                    parsed_base_id = _uuid.UUID(raw_base_id)
                except ValueError as exc:
                    raise AppException(
                        message="Identificador de base inválido no state OAuth.",
                        status_code=400,
                        code="OAUTH_INVALID_STATE",
                    ) from exc

            user, tokens, base, is_new_user = await authenticate_or_provision_legendario_oauth(
                session,
                user_info,
                base_id=parsed_base_id,
                request=request,
            )
            await log_audit_event(
                action="auth.oauth_login",
                resource_type="user",
                resource_id=str(user.id),
                user_id=user.id,
                user_email=user.email,
                request=request,
            )

            if response_mode == "redirect":
                target_host = (
                    (urlparse(validated_origin).hostname or "").lower().rstrip(".")
                    if validated_origin
                    else ""
                )
                callback_host = extract_request_host(request)
                if validated_origin and target_host and target_host != callback_host:
                    ticket = await create_oauth_handoff_ticket(
                        {
                            "user_id": str(user.id),
                            "origin": validated_origin,
                            "provider": clean_provider,
                            "base_id": str(base.id),
                            "is_new_user": is_new_user,
                        },
                        ttl_seconds=60,
                    )
                    return RedirectResponse(
                        url=_append_query_params(
                            f"{validated_origin}/auth/callback",
                            {"oauth_ticket": ticket, "redirect_to": return_to},
                        ),
                        status_code=302,
                    )
                redirect_resp = RedirectResponse(url=return_to, status_code=302)
                set_auth_cookies(redirect_resp, request, tokens)
                return redirect_resp

            set_auth_cookies(response, request, tokens)
            return OAuthCallbackResponse(
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                token_type=tokens.token_type,
                user=UserResponse.model_validate(user),
                is_new_user=is_new_user,
            )

        if mode == "link":
            raw_user_id = str(state_data.get("user_id") or "").strip()
            try:
                target_user_id = _uuid.UUID(raw_user_id)
            except Exception as exc:
                raise AppException(
                    message="Identificador de usuário inválido no state OAuth.",
                    status_code=400,
                    code="OAUTH_INVALID_STATE",
                ) from exc

            access_cookie = read_access_cookie(request)
            if access_cookie:
                try:
                    token_payload = decode_token(access_cookie)
                    if str(token_payload.get("sub") or "") != str(target_user_id):
                        raise AppException(
                            message="Sessão ativa não corresponde ao usuário que iniciou o vínculo.",
                            status_code=403,
                            code="OAUTH_SESSION_MISMATCH",
                        )
                except AppException:
                    raise
                except Exception:
                    pass

            target_user = await get_user_by_id(session, target_user_id)
            if not target_user or not target_user.is_active:
                raise AppException(
                    message="Usuário alvo inexistente ou inativo.",
                    status_code=401,
                    code="OAUTH_USER_INACTIVE",
                )

            try:
                account = await link_oauth_account_to_user(session, target_user, user_info)
            except AppException as exc:
                if response_mode != "redirect" or exc.code != "OAUTH_ALREADY_LINKED_OTHER_USER":
                    raise
                # Quem voltou do Google provou que a conta é sua: a tela pergunta se quer trocar.
                transfer_ticket = await request_oauth_transfer(session, target_user, user_info)
                return RedirectResponse(
                    url=_append_query_params(return_to, {"oauth_transfer": transfer_ticket}),
                    status_code=302,
                )
            await log_audit_event(
                action="auth.oauth_link",
                resource_type="user",
                resource_id=str(target_user.id),
                user_id=target_user.id,
                user_email=target_user.email,
                request=request,
            )

            if response_mode == "redirect":
                return RedirectResponse(
                    url=_append_query_params(return_to, {"oauth_linked": clean_provider}),
                    status_code=302,
                )
            return OAuthLinkResultResponse(
                linked=True,
                provider=clean_provider,
                provider_email=account.provider_email,
            )

        user, tokens = await authenticate_linked_oauth_user(session, user_info)
        await log_audit_event(
            action="auth.oauth_login",
            resource_type="user",
            resource_id=str(user.id),
            user_id=user.id,
            user_email=user.email,
            request=request,
        )

        if response_mode == "redirect":
            redirect_resp = RedirectResponse(url=return_to, status_code=302)
            set_auth_cookies(redirect_resp, request, tokens)
            return redirect_resp

        set_auth_cookies(response, request, tokens)
        return OAuthCallbackResponse(
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            token_type=tokens.token_type,
            user=UserResponse.model_validate(user),
            is_new_user=False,
        )
    except AppException as exc:
        if response_mode != "redirect":
            raise
        err_map = {
            "OAUTH_ACCOUNT_NOT_LINKED": "not_linked",
            "OAUTH_ALREADY_LINKED_OTHER_USER": "already_linked",
            "GOOGLE_OAUTH_NOT_CONFIGURED": "not_configured",
            "OAUTH_EMAIL_NOT_VERIFIED": "unverified_email",
            "OAUTH_SESSION_MISMATCH": "session_mismatch",
        }
        mapped = err_map.get(exc.code, "oauth_failed")
        return RedirectResponse(
            url=_resolve_error_redirect_url(mapped),
            status_code=302,
        )


@router.post(
    "/oauth/exchange",
    response_model=OAuthCallbackResponse,
    summary="Trocar ticket OAuth one-time por tokens e cookies first-party",
    description="Consome um ticket de uso único emitido pelo callback central OAuth e grava cookies no domínio chamador.",
    dependencies=[
        Depends(check_rate_limit(requests=30, window_seconds=60, by="ip", action="auth_oauth_exchange"))
    ],
)
async def oauth_exchange_ticket(
    body: OAuthExchangeRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> OAuthCallbackResponse:
    ticket_data = await consume_oauth_handoff_ticket(body.ticket)
    if not ticket_data:
        raise AppException(
            message="Sessão de login expirada ou já utilizada. Tente novamente.",
            status_code=400,
            code="OAUTH_TICKET_INVALID",
        )

    ticket_origin = str(ticket_data.get("origin") or "").strip()
    if ticket_origin:
        expected_host = (urlparse(ticket_origin).hostname or "").lower().rstrip(".")
        request_host = extract_request_host(request)
        if expected_host and request_host != expected_host:
            if not (_is_test_environment() and request_host in {"testserver", "test"}):
                raise AppException(
                    message="Origem da requisição não corresponde ao ticket OAuth.",
                    status_code=403,
                    code="OAUTH_ORIGIN_MISMATCH",
                )

    raw_user_id = str(ticket_data.get("user_id") or "").strip()
    try:
        target_user_id = _uuid.UUID(raw_user_id)
    except ValueError as exc:
        raise AppException(
            message="Ticket OAuth inválido.",
            status_code=400,
            code="OAUTH_TICKET_INVALID",
        ) from exc

    target_user = await get_user_by_id(session, target_user_id)
    if not target_user or not target_user.is_active:
        raise AppException(
            message="Conta de usuário inexistente ou desativada.",
            status_code=401,
            code="OAUTH_USER_INACTIVE",
        )

    tokens = await create_tokens_for_user(session, target_user)
    await session.commit()
    set_auth_cookies(response, request, tokens)
    return OAuthCallbackResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        user=UserResponse.model_validate(target_user),
        is_new_user=bool(ticket_data.get("is_new_user")),
    )
