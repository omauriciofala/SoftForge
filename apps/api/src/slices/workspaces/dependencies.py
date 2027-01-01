import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Path, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException, ForbiddenException
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.workspaces.models import (
    ROLE_HIERARCHY,
    WorkspaceMember,
    WorkspaceRole,
)


def normalize_allowed_modules(modules: list[str] | None) -> list[str] | None:
    """Normaliza lista de módulos permitidos em lowercase único; vazio/None significa acesso completo."""
    if not modules:
        return None
    cleaned: list[str] = []
    for item in modules:
        token = str(item or "").strip().lower()
        if token and token not in cleaned:
            cleaned.append(token)
    return cleaned or None


def member_can_use_module(member: WorkspaceMember, module: str) -> bool:
    """Proprietário e lista vazia/nula têm acesso completo; os demais, só aos módulos da lista."""
    allowed = normalize_allowed_modules(member.allowed_modules)
    return member.role == WorkspaceRole.OWNER or allowed is None or module in allowed


def module_access_restricted() -> AppException:
    return AppException(
        message="Acesso restrito aos módulos autorizados neste workspace.",
        status_code=status.HTTP_403_FORBIDDEN,
        code="MODULE_ACCESS_RESTRICTED",
    )


def require_workspace_role(
    min_role: WorkspaceRole = WorkspaceRole.VIEWER,
) -> Callable[..., object]:
    """
    Fábrica de dependências que valida se o usuário autenticado é membro do workspace
    e possui permissão igual ou superior ao papel exigido (RBAC).
    Caso a requisição utilize uma Chave de API (M2M), valida também o isolamento do tenant.
    """

    async def _checker(
        request: Request,
        workspace_id: Annotated[uuid.UUID, Path(description="ID do Workspace")],
        current_user: Annotated[User, Depends(get_current_user)],
        session: Annotated[AsyncSession, Depends(get_db)],
    ) -> WorkspaceMember:
        api_key = get_current_api_key()
        if api_key and api_key.workspace_id != workspace_id:
            raise ForbiddenException(
                message="Esta chave de API não possui autorização para operar neste workspace."
            )

        stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == current_user.id,
        )
        result = await session.execute(stmt)
        member = result.scalar_one_or_none()

        if not member:
            raise ForbiddenException(message="Você não é membro deste workspace")

        user_level = ROLE_HIERARCHY.get(member.role, 0)
        required_level = ROLE_HIERARCHY.get(min_role, 0)

        if user_level < required_level:
            raise ForbiddenException(
                message=f"Esta ação requer papel mínimo '{min_role.value}'. Seu papel atual é '{member.role.value}'."
            )

        allowed_modules = normalize_allowed_modules(member.allowed_modules)
        if member.role != WorkspaceRole.OWNER and allowed_modules is not None:
            marker = f"/workspaces/{workspace_id}"
            idx = request.url.path.find(marker)
            suffix = request.url.path[idx + len(marker) :] if idx != -1 else ""
            clean_suffix = suffix.strip("/")
            is_workspace_root_read = not clean_suffix and request.method.upper() == "GET"
            if not is_workspace_root_read:
                module_segment = clean_suffix.split("/", 1)[0].lower() if clean_suffix else ""
                if module_segment not in allowed_modules:
                    raise module_access_restricted()

        if member.role != WorkspaceRole.OWNER:
            try:
                from src.slices.pessoas.models import PessoasPerson
            except ImportError:
                PessoasPerson = None  # type: ignore[assignment,misc]

            if PessoasPerson is not None:
                person_row = (
                    await session.execute(
                        select(PessoasPerson.status, PessoasPerson.is_trashed).where(
                            PessoasPerson.workspace_id == workspace_id,
                            PessoasPerson.user_id == current_user.id,
                        )
                    )
                ).first()
                if person_row is not None:
                    p_status, p_trashed = person_row
                    if p_trashed or p_status in ("blocked", "inactive"):
                        raise ForbiddenException(
                            message="Seu acesso a este workspace está suspenso pois o cadastro em Pessoas encontra-se inativo ou bloqueado."
                        )

        return member

    return _checker
