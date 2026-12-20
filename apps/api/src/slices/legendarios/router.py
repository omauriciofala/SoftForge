from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.cookies import clear_auth_cookies, set_auth_cookies
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.auth.schemas import TokenResponse
from src.slices.legendarios.auth_schemas import (
    CpfCheckRequest,
    CpfCheckResponse,
    CpfLoginRequest,
    CpfRegisterRequest,
    LegendarioAuthResponse,
    LegendarioGoogleLinkRequest,
    LegendarioMeResponse,
)
from src.slices.legendarios.auth_service import (
    DEFAULT_WORKSPACE_SLUG,
    check_cpf,
    get_authenticated_legendario_me,
    link_or_login_google_by_cpf,
    login_with_cpf,
    register_with_cpf,
)

router = APIRouter(prefix="/legendarios", tags=["Legendários"])


@router.get("/health", summary="Healthcheck da fatia Legendários")
async def legendarios_health() -> dict[str, str]:
    """Verifica se a fatia vertical Legendários está montada e operacional."""
    return {"status": "ok", "slice": "legendarios"}


@router.post(
    "/auth/cpf/check",
    response_model=CpfCheckResponse,
    summary="Verifica existência e requisitos de acesso por CPF",
)
async def auth_cpf_check(
    body: CpfCheckRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CpfCheckResponse:
    return await check_cpf(session, body.cpf, body.workspace_slug)


@router.post(
    "/auth/cpf/login",
    response_model=LegendarioAuthResponse,
    summary="Autentica Legendário por CPF + senha (Bcrypt legado) ou data de nascimento",
)
async def auth_cpf_login(
    body: CpfLoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> LegendarioAuthResponse:
    result = await login_with_cpf(session, body)
    await session.commit()
    set_auth_cookies(
        response,
        request,
        TokenResponse(
            access_token=result.access_token,
            refresh_token=result.refresh_token,
            token_type=result.token_type,
        ),
    )
    return result


@router.post(
    "/auth/cpf/register",
    response_model=LegendarioAuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registra novo Legendário/Senderista por CPF e emite sessão SoftForge",
)
async def auth_cpf_register(
    body: CpfRegisterRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> LegendarioAuthResponse:
    result = await register_with_cpf(session, body)
    await session.commit()
    set_auth_cookies(
        response,
        request,
        TokenResponse(
            access_token=result.access_token,
            refresh_token=result.refresh_token,
            token_type=result.token_type,
        ),
    )
    return result


@router.post(
    "/auth/google/link",
    response_model=LegendarioAuthResponse,
    summary="Vincula/autentica conta Google associada ao CPF sem duplicar pessoa",
)
async def auth_google_link(
    body: LegendarioGoogleLinkRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> LegendarioAuthResponse:
    result = await link_or_login_google_by_cpf(session, body)
    await session.commit()
    set_auth_cookies(
        response,
        request,
        TokenResponse(
            access_token=result.access_token,
            refresh_token=result.refresh_token,
            token_type=result.token_type,
        ),
    )
    return result


@router.get(
    "/auth/me",
    response_model=LegendarioMeResponse,
    summary="Retorna dados e isolamento do Legendário autenticado",
)
async def auth_me(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    workspace_slug: str = Query(default=DEFAULT_WORKSPACE_SLUG),
) -> LegendarioMeResponse:
    return await get_authenticated_legendario_me(session, current_user, workspace_slug)


@router.post("/auth/logout", summary="Encerra sessão limpando cookies HttpOnly")
async def auth_logout(request: Request, response: Response) -> dict[str, str]:
    clear_auth_cookies(response, request)
    return {"message": "Sessão encerrada com sucesso."}
