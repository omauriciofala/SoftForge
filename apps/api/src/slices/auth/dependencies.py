import uuid
from typing import Annotated

from fastapi import Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import ForbiddenException, UnauthorizedException
from src.core.security import decode_token
from src.slices.apikeys.dependencies import current_api_key_context
from src.slices.apikeys.security import is_request_allowed_by_scopes
from src.slices.apikeys.service import authenticate_api_key
from src.slices.auth.cookies import read_access_cookie
from src.slices.auth.models import User
from src.slices.auth.service import get_user_by_id


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> User:
    """
    Extrai e valida as credenciais do usuário.
    Suporta:
    1. Chaves de API / PATs via header X-API-Key ou Bearer sf_live_... / sf_test_...
    2. JWT via header Authorization: Bearer <jwt>
    3. JWT via cookie HttpOnly 'access_token'
    """
    # 1. Checagem de Chaves de API (M2M / Agentes Externos)
    raw_api_key: str | None = None
    if x_api_key:
        raw_api_key = x_api_key.strip()
    elif authorization and authorization.lower().startswith("bearer sf_"):
        raw_api_key = authorization[7:].strip()

    if raw_api_key:
        api_key = await authenticate_api_key(session, raw_api_key)
        if not api_key:
            raise UnauthorizedException(message="Chave de API inválida, revogada ou expirada")
        if not is_request_allowed_by_scopes(api_key.scopes, request.method, request.url.path):
            raise ForbiddenException(message="Esta chave de API não possui escopo para esta operação.")
        current_api_key_context.set(api_key)
        return api_key.user

    current_api_key_context.set(None)

    # 2. Checagem de JWT (Sessão Web Interativa)
    access_token_cookie = read_access_cookie(request)
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif access_token_cookie:
        token = access_token_cookie

    if not token:
        raise UnauthorizedException(message="Autenticação necessária para acessar este recurso")

    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise UnauthorizedException(message="Tipo de token inválido")
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise UnauthorizedException(message="Token inválido")
        user_id = uuid.UUID(user_id_str)
    except Exception as err:
        raise UnauthorizedException(message="Token expirado ou inválido") from err

    user = await get_user_by_id(session, user_id)
    if not user:
        raise UnauthorizedException(message="Usuário não encontrado")
    if not user.is_active:
        raise UnauthorizedException(message="Usuário inativo")

    return user



async def get_optional_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    query_token: Annotated[str | None, Query(alias="token")] = None,
) -> User | None:
    """
    Retorna o usuário autenticado se credenciais válidas forem fornecidas
    (Header Authorization, Cookie HttpOnly, X-API-Key ou query ?token=),
    ou None para requisições anônimas (ex: download de arquivos públicos).
    """
    access_token_cookie = read_access_cookie(request)
    effective_auth = authorization
    if not effective_auth and not access_token_cookie and not x_api_key and query_token:
        effective_auth = f"Bearer {query_token}"

    if not effective_auth and not access_token_cookie and not x_api_key:
        return None

    try:
        return await get_current_user(
            request=request,
            session=session,
            authorization=effective_auth,
            x_api_key=x_api_key,
        )
    except (UnauthorizedException, ForbiddenException):
        return None


async def get_current_active_superuser(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Garante que o usuário autenticado possui privilégios de superadministrador."""
    if not current_user.is_superuser:
        raise ForbiddenException(message="Requer privilégios de administrador")
    return current_user
