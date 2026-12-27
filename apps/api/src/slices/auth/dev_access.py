"""Entrada sem senha por papel, exclusiva da stack de desenvolvimento.

Só responde quando `SOFTFORGE_STACK=development`, valor fixado em `docker/compose.dev.yml`.
Nas demais instalações, as rotas devolvem 404. Entra somente nos usuários fictícios abaixo,
que são criados por `tools/scripts/seed_sandbox.py` e não existem em produção.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.core.errors import NotFoundException
from src.core.ratelimit import check_rate_limit
from src.slices.audit.service import log_audit_event
from src.slices.auth.cookies import set_auth_cookies
from src.slices.auth.schemas import TokenResponse
from src.slices.auth.service import create_tokens_for_user, get_user_by_email
from src.slices.workspaces.models import WorkspaceRole


@dataclass(frozen=True)
class DevUser:
    role: WorkspaceRole
    email: str
    name: str
    description: str


DEV_USERS: tuple[DevUser, ...] = (
    DevUser(WorkspaceRole.OWNER, "dono@example.com", "Dono", "Controle total da área"),
    DevUser(WorkspaceRole.ADMIN, "administrador@example.com", "Administrador", "Pessoas e configurações"),
    DevUser(WorkspaceRole.MEMBER, "membro@example.com", "Membro", "Trabalho do dia a dia"),
    DevUser(WorkspaceRole.VIEWER, "leitor@example.com", "Leitor", "Só consulta"),
)


class DevUserResponse(BaseModel):
    role: WorkspaceRole
    name: str
    description: str


class DevLoginRequest(BaseModel):
    role: WorkspaceRole


def require_dev_stack() -> None:
    if not settings.is_dev_stack:
        raise NotFoundException()


router = APIRouter(
    prefix="/dev",
    dependencies=[Depends(require_dev_stack)],
    include_in_schema=False,
)


@router.get("/users", response_model=list[DevUserResponse])
async def list_dev_users() -> list[DevUserResponse]:
    return [
        DevUserResponse(role=user.role, name=user.name, description=user.description)
        for user in DEV_USERS
    ]


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="auth_login"))],
)
async def dev_login(
    req: DevLoginRequest,
    response: Response,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    dev_user = next(item for item in DEV_USERS if item.role == req.role)
    user = await get_user_by_email(session, dev_user.email)
    if user is None or not user.is_active:
        raise NotFoundException(
            message="Usuário de teste não encontrado. Rode 'bash docker/dev.sh seed'."
        )
    tokens = await create_tokens_for_user(session, user)
    set_auth_cookies(response, request, tokens)
    await log_audit_event(
        action="auth.dev_login",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        user_email=user.email,
        request=request,
    )
    return tokens
