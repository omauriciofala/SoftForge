from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException
from src.core.phone_utils import digits_only
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasPerson
from src.slices.rdo.models import RdoUserProfile
from src.slices.workspaces.dependencies import normalize_allowed_modules
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole

RDO_ALLOWED_MODULE = "rdo"
RDO_ACCEPTED_ALLOWED_MODULES = frozenset({RDO_ALLOWED_MODULE, "tickets"})
DEFAULT_RDO_WORKSPACE_SLUG = "rdp"

STAFF_PERFIS = frozenset({"admin", "encarregado", "operador"})
ADMIN_PERFIS = frozenset({"admin"})
ALL_VALID_PERFIS = frozenset({"admin", "encarregado", "operador", "prestador"})


def normalize_br_phone_key(raw: str | None) -> str:
    """Extrai chave canônica BR de 10 dígitos (`DDD + últimos 8 dígitos`), ignorando DDI 55 e 9º dígito."""
    digits = digits_only(raw)
    if digits.startswith("55") and len(digits) >= 12:
        digits = digits[2:]
    if len(digits) < 10:
        return ""
    ddd = digits[:2]
    last8 = digits[-8:]
    return f"{ddd}{last8}"


@dataclass(slots=True)
class RdoActorContext:
    """Contexto resolvido do usuário autenticado no módulo RDO (Staff ou Prestador Zero-Member)."""

    workspace: Workspace
    user: User
    member: WorkspaceMember | None
    person: PessoasPerson | None
    profile: RdoUserProfile | None
    perfil: str

    @property
    def is_admin(self) -> bool:
        if self.user.is_superuser:
            return True
        if self.member is not None and self.member.role in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN}:
            return True
        return self.perfil in ADMIN_PERFIS

    @property
    def is_staff(self) -> bool:
        if self.is_admin:
            return True
        return self.perfil in STAFF_PERFIS

    @property
    def is_prestador(self) -> bool:
        return self.perfil == "prestador" and not self.is_staff


async def resolve_rdo_workspace(
    session: AsyncSession,
    *,
    workspace_slug: str | None = None,
    user: User | None = None,
) -> Workspace:
    """Resolve o workspace alvo do módulo RDO (priorizando slug explícito, perfil do usuário ou `rdp`)."""
    clean_slug = (workspace_slug or "").strip().lower()
    if clean_slug:
        ws = (
            await session.execute(select(Workspace).where(Workspace.slug == clean_slug))
        ).scalar_one_or_none()
        if ws is None:
            raise AppException(
                message=f"Workspace '{clean_slug}' não encontrado.",
                status_code=404,
                code="WORKSPACE_NOT_FOUND",
            )
        return ws

    if user is not None:
        profile_ws_id = (
            await session.execute(
                select(RdoUserProfile.workspace_id)
                .where(
                    RdoUserProfile.user_id == user.id,
                    RdoUserProfile.ativo.is_(True),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if profile_ws_id is not None:
            ws = (
                await session.execute(select(Workspace).where(Workspace.id == profile_ws_id))
            ).scalar_one_or_none()
            if ws is not None:
                return ws

    default_ws = (
        await session.execute(
            select(Workspace).where(Workspace.slug == DEFAULT_RDO_WORKSPACE_SLUG)
        )
    ).scalar_one_or_none()
    if default_ws is not None:
        return default_ws

    if user is not None:
        member_ws_id = (
            await session.execute(
                select(WorkspaceMember.workspace_id)
                .where(WorkspaceMember.user_id == user.id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if member_ws_id is not None:
            ws = (
                await session.execute(select(Workspace).where(Workspace.id == member_ws_id))
            ).scalar_one_or_none()
            if ws is not None:
                return ws

    raise AppException(
        message="Workspace RDO padrão não encontrado.",
        status_code=404,
        code="WORKSPACE_NOT_FOUND",
    )


async def resolve_rdo_actor_context(
    session: AsyncSession,
    user: User,
    workspace_slug: str | None = None,
) -> RdoActorContext:
    """Constrói e valida o contexto de autorização do usuário no módulo RDO."""
    ws = await resolve_rdo_workspace(session, workspace_slug=workspace_slug, user=user)

    member = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    if member is not None and member.role != WorkspaceRole.OWNER:
        allowed = normalize_allowed_modules(member.allowed_modules)
        if allowed is not None and not (RDO_ACCEPTED_ALLOWED_MODULES & set(allowed)):
            raise AppException(
                message="Acesso restrito ao módulo RDO neste workspace.",
                status_code=403,
                code="MODULE_ACCESS_RESTRICTED",
            )

    profile = (
        await session.execute(
            select(RdoUserProfile).where(
                RdoUserProfile.workspace_id == ws.id,
                RdoUserProfile.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    if profile is not None and not profile.ativo:
        raise AppException(
            message="Seu perfil RDO está desativado.",
            status_code=403,
            code="RDO_PROFILE_INACTIVE",
        )

    is_ws_admin = user.is_superuser or (
        member is not None and member.role in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN}
    )

    if profile is None and not is_ws_admin and member is None:
        raise AppException(
            message="Você não possui acesso ao módulo RDO.",
            status_code=403,
            code="RDO_ACCESS_DENIED",
        )

    person: PessoasPerson | None = None
    if profile is not None and profile.person_id is not None:
        person = (
            await session.execute(
                select(PessoasPerson).where(
                    PessoasPerson.id == profile.person_id,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
        ).scalar_one_or_none()

    if person is None:
        person = (
            await session.execute(
                select(PessoasPerson)
                .where(
                    PessoasPerson.workspace_id == ws.id,
                    PessoasPerson.user_id == user.id,
                    PessoasPerson.is_trashed.is_(False),
                )
                .limit(1)
            )
        ).scalar_one_or_none()

    if profile is not None:
        perfil = (profile.perfil or "prestador").strip().lower()
    elif is_ws_admin:
        perfil = "admin"
    elif member is not None:
        perfil = "operador"
    else:
        perfil = "prestador"

    if is_ws_admin and perfil not in ADMIN_PERFIS:
        perfil = "admin"

    return RdoActorContext(
        workspace=ws,
        user=user,
        member=member,
        person=person,
        profile=profile,
        perfil=perfil,
    )


async def require_rdo_authenticated(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    workspace_slug: str | None = Query(default=None),
) -> RdoActorContext:
    """Exige usuário autenticado autorizado no módulo RDO (Staff ou Prestador Zero-Member)."""
    return await resolve_rdo_actor_context(session, current_user, workspace_slug=workspace_slug)


async def require_rdo_prestador_or_staff(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_authenticated)],
) -> RdoActorContext:
    """Exige prestador com RdoUserProfile ativo ou membro Staff/Admin do RDO."""
    if ctx.profile is None and not ctx.is_staff:
        raise AppException(
            message="Perfil RDO não encontrado para este usuário.",
            status_code=403,
            code="RDO_PROFILE_REQUIRED",
        )
    return ctx


async def require_rdo_staff(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_authenticated)],
) -> RdoActorContext:
    """Exige papel de equipe interna RDO (admin, encarregado ou operador). Bloqueia prestadores com 403."""
    if not ctx.is_staff:
        raise AppException(
            message="Acesso restrito à equipe interna do RDO.",
            status_code=403,
            code="RDO_STAFF_REQUIRED",
        )
    return ctx


async def require_rdo_admin(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_authenticated)],
) -> RdoActorContext:
    """Exige papel de administrador do RDO. Bloqueia não-admins com 403."""
    if not ctx.is_admin:
        raise AppException(
            message="Acesso exclusivo para administradores do RDO.",
            status_code=403,
            code="RDO_ADMIN_REQUIRED",
        )
    return ctx
