from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.ratelimit import check_rate_limit
from src.slices.auth.cookies import clear_auth_cookies, set_auth_cookies
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.auth.schemas import TokenResponse
from src.slices.rdo.auth_service import get_rdo_me, get_rdo_prestador_me, login_rdo
from src.slices.rdo.deps import (
    RdoActorContext,
    require_rdo_admin,
    require_rdo_prestador_or_staff,
    require_rdo_staff,
)
from src.slices.rdo.models import RdoObra
from src.slices.rdo.schemas import (
    RdoAuthResponse,
    RdoLoginRequest,
    RdoMeResponse,
    RdoPrestadorMeResponse,
    RdoPrestadorObraSummary,
)

router = APIRouter(prefix="/rdo", tags=["RDO"])


@router.get("/health", summary="Healthcheck da fatia RDO")
async def rdo_health() -> dict[str, str]:
    """Verifica se a fatia vertical RDO está montada e operacional."""
    return {"status": "ok", "slice": "rdo"}


@router.post(
    "/auth/login",
    response_model=RdoAuthResponse,
    summary="Login unificado RDO (e-mail, login_alias ou telefone BR)",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="rdo_login"))
    ],
)
async def rdo_auth_login(
    body: RdoLoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoAuthResponse:
    result = await login_rdo(session, body)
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
    response_model=RdoMeResponse,
    summary="Dados do usuário autenticado no módulo RDO (Staff ou Prestador Zero-Member)",
)
async def rdo_auth_me(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    workspace_slug: str | None = Query(default=None),
) -> RdoMeResponse:
    return await get_rdo_me(session, current_user, workspace_slug=workspace_slug)


@router.post("/auth/logout", summary="Encerra sessão limpando cookies HttpOnly")
async def rdo_auth_logout(request: Request, response: Response) -> dict[str, str]:
    clear_auth_cookies(response, request)
    return {"message": "Sessão encerrada com sucesso."}


@router.get(
    "/prestador/me",
    response_model=RdoPrestadorMeResponse,
    summary="Dados do prestador autenticado e suas obras vinculadas",
)
async def rdo_prestador_me(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_prestador_or_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPrestadorMeResponse:
    return await get_rdo_prestador_me(session, ctx)


@router.get(
    "/obras",
    response_model=list[RdoPrestadorObraSummary],
    summary="Lista obras do workspace (acesso restrito à equipe Staff RDO)",
)
async def rdo_list_obras_staff(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[RdoPrestadorObraSummary]:
    obras = (
        await session.execute(
            select(RdoObra)
            .where(RdoObra.workspace_id == ctx.workspace.id)
            .order_by(RdoObra.nome.asc())
        )
    ).scalars().all()
    return [
        RdoPrestadorObraSummary(
            id=o.id,
            nome=o.nome,
            codigo_projeto=o.codigo_projeto,
            eps=o.eps,
            ativa=o.ativa,
            data_inicio=o.data_inicio,
            data_termino=o.data_termino,
        )
        for o in obras
    ]


@router.get(
    "/admin/status",
    summary="Status administrativo da fatia RDO (exclusivo admin)",
)
async def rdo_admin_status(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
) -> dict[str, Any]:
    return {
        "status": "ok",
        "workspace_id": str(ctx.workspace.id),
        "workspace_slug": ctx.workspace.slug,
        "perfil": ctx.perfil,
    }
