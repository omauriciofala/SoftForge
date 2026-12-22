from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException
from src.core.phone_utils import digits_only, normalize_br_phone_canonical
from src.core.slugs import slugify_kebab, try_parse_uuid
from src.slices.auth.dependencies import get_current_user, get_optional_current_user
from src.slices.auth.models import User
from src.slices.legendarios.auth_service import LEGENDARIOS_ALLOWED_MODULE
from src.slices.legendarios.base_service import (
    ensure_person_in_legendarios_group,
    is_person_in_legendarios_group,
    resolve_legendario_base,
)
from src.slices.legendarios.models import LegendarioBase, LegendarioEvento, LegendarioProfile
from src.slices.pessoas.models import PessoasPerson
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole

SAO_PAULO_TZ = ZoneInfo("America/Sao_Paulo")

VALID_PAPEL_MEMBER = {
    "legendario",
    "subcoordenador",
    "coordenador",
    "coordenadorgeral",
    "administrador",
}
VALID_PAPEL_MANAGER = {"coordenador", "coordenadorgeral", "administrador"}
VALID_PAPEL_ADMIN = {"administrador"}

FUNCOES_SERVO: dict[str, str] = {
    "servo": "Servo",
    "coordenador": "Coordenador de Setor",
    "subcoordenador": "Subcoordenador",
    "diretor": "Diretor / Coord. Geral",
}

CATEGORIAS_PATCH: dict[str, str] = {
    "especial": "Especial",
    "missao": "Missão",
    "evento": "Evento",
    "lideranca": "Liderança",
    "homenagem": "Homenagem",
}


@dataclass(slots=True)
class LegendarioActorContext:
    """Contexto resolvido do usuário autenticado dentro do módulo Legendários."""

    workspace: Workspace
    base: LegendarioBase
    user: User
    member: WorkspaceMember | None
    person: PessoasPerson
    profile: LegendarioProfile
    papel: str

    @property
    def is_manager(self) -> bool:
        return (
            self.user.is_superuser
            or (
                self.member is not None
                and self.member.role in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN}
            )
            or self.papel in VALID_PAPEL_MANAGER
        )

    @property
    def is_admin(self) -> bool:
        return (
            self.user.is_superuser
            or (
                self.member is not None
                and self.member.role in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN}
            )
            or self.papel in VALID_PAPEL_ADMIN
        )


def strip_accents_lower(value: str | None) -> str:
    """Normaliza string para busca/chave sem acentos e em minúsculas."""
    clean = re.sub(r"\s+", " ", str(value or "").strip())
    if not clean:
        return ""
    decomposed = unicodedata.normalize("NFKD", clean)
    ascii_txt = decomposed.encode("ascii", "ignore").decode("ascii")
    return ascii_txt.lower().strip()


def clean_display_name(value: str | None) -> str:
    """Remove espaços extras preservando acentuação para exibição."""
    return re.sub(r"\s+", " ", str(value or "").strip())


def format_cep(value: str | None) -> str | None:
    """Formata CEP brasileiro no padrão 00000-000."""
    digits = digits_only(value)
    if len(digits) != 8:
        return None
    return f"{digits[:5]}-{digits[5:]}"


def format_br_phone_display(raw: str | None) -> str | None:
    """Formata telefone brasileiro para exibição amigável."""
    digits = digits_only(raw)
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    return digits or None


def format_whatsapp_url(raw: str | None) -> str | None:
    """Gera URL wa.me/55... quando o telefone é válido."""
    canonical = normalize_br_phone_canonical(raw)
    if not canonical:
        return None
    return f"https://wa.me/{canonical}"


def format_top_label(evento: LegendarioEvento | None, short: bool = True) -> str | None:
    """Formata o rótulo amigável de um evento TOP."""
    if evento is None:
        return None
    if not evento.sem_numero and evento.numero_top is not None:
        return f"TOP #{evento.numero_top}" if short else f"TOP #{evento.numero_top} — {evento.nome}"
    return evento.nome


def parse_date_flexible(raw: str | date | datetime | None) -> date | None:
    """Aceita YYYY-MM-DD, DD/MM/AAAA ou objeto date/datetime."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    txt = str(raw).strip()
    if not txt:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(txt[:10], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(txt.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def parse_datetime_flexible(raw: str | datetime | date | None) -> datetime | None:
    """Aceita ISO-8601, YYYY-MM-DD HH:MM:SS ou DD/MM/AAAA HH:MM."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=SAO_PAULO_TZ)
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=SAO_PAULO_TZ)
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=SAO_PAULO_TZ)
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(txt, fmt)
            return parsed.replace(tzinfo=SAO_PAULO_TZ)
        except ValueError:
            continue
    return None


def parse_uuid_or_none(value: str | uuid.UUID | None) -> uuid.UUID | None:
    """Wrapper tipado para conversão segura de UUID."""
    return try_parse_uuid(value)


def normalize_slug(value: str | None, fallback: str = "item") -> str:
    """Normaliza string para slug kebab-case seguro."""
    return slugify_kebab(value, max_length=160, fallback=fallback)


async def _ensure_actor_context(
    session: AsyncSession,
    user: User,
    workspace_slug: str | None = None,
    *,
    request: Request | None = None,
    base_id: uuid.UUID | None = None,
    base_slug: str | None = None,
) -> LegendarioActorContext:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )

    member = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    if member and member.role != WorkspaceRole.OWNER and member.allowed_modules is not None:
        if LEGENDARIOS_ALLOWED_MODULE not in member.allowed_modules:
            raise AppException(
                message="Acesso restrito ao módulo Legendários.",
                status_code=403,
                code="MODULE_ACCESS_RESTRICTED",
            )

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

    profile: LegendarioProfile | None = None
    in_group = False
    if person is not None:
        profile = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == ws.id,
                    LegendarioProfile.person_id == person.id,
                )
            )
        ).scalar_one_or_none()
        if profile is None:
            in_group = await is_person_in_legendarios_group(session, ws.id, person.id)

    has_portal_access = person is not None and (profile is not None or in_group)
    if not user.is_superuser and member is None and not has_portal_access:
        raise AppException(
            message="Você não possui acesso ao portal Legendários.",
            status_code=403,
            code="WORKSPACE_ACCESS_DENIED",
        )

    if person is None:
        max_code = (
            await session.execute(
                select(func.max(PessoasPerson.code)).where(PessoasPerson.workspace_id == ws.id)
            )
        ).scalar_one_or_none()
        person = PessoasPerson(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            user_id=user.id,
            code=int(max_code or 0) + 1,
            name=user.full_name or "LEGENDÁRIO",
            slug=f"legendario-{uuid.uuid4().hex[:8]}",
            person_type="PF",
            status="active",
            register_date=date.today(),
            ct_main_email=user.email,
            is_user=True,
            is_contact=True,
        )
        session.add(person)
        await session.flush()
        await ensure_person_in_legendarios_group(session, ws.id, person.id)

    is_ws_admin = user.is_superuser or (
        member is not None and member.role in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN}
    )

    if profile is None:
        default_papel = "administrador" if is_ws_admin else "senderista"
        profile = LegendarioProfile(
            workspace_id=ws.id,
            base_id=base.id,
            person_id=person.id,
            papel=(member.custom_role_key if member else None) or default_papel,
        )
        session.add(profile)
        await session.flush()
        await ensure_person_in_legendarios_group(session, ws.id, person.id)

    papel = (
        profile.papel
        or (member.custom_role_key if member else None)
        or "senderista"
    ).strip().lower()
    if is_ws_admin and papel not in VALID_PAPEL_ADMIN:
        papel = "administrador"

    return LegendarioActorContext(
        workspace=ws,
        base=base,
        user=user,
        member=member,
        person=person,
        profile=profile,
        papel=papel,
    )


async def require_legendario_authenticated(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> LegendarioActorContext:
    """Exige usuário autenticado pertencente ao módulo Legendários."""
    return await _ensure_actor_context(
        session,
        current_user,
        workspace_slug,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
    )


async def get_optional_legendario_actor(
    request: Request,
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> LegendarioActorContext | None:
    """Resolve contexto autenticado quando presente em endpoints híbridos públicos."""
    if current_user is None:
        return None
    try:
        return await _ensure_actor_context(
            session,
            current_user,
            workspace_slug,
            request=request,
            base_id=base_id,
            base_slug=base_slug,
        )
    except AppException:
        return None


async def require_legendario_member(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
) -> LegendarioActorContext:
    """Exige papel de Legendário, Coordenação ou Administração."""
    if (
        ctx.papel not in VALID_PAPEL_MEMBER
        and not ctx.user.is_superuser
        and (ctx.member is None or ctx.member.role not in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN})
    ):
        raise AppException(
            message="Recurso exclusivo para Legendários cadastrados.",
            status_code=403,
            code="LEGENDARIO_ROLE_REQUIRED",
        )
    return ctx


async def require_legendario_manager(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
) -> LegendarioActorContext:
    """Exige papel de Coordenação ou Administração."""
    if not ctx.is_manager:
        raise AppException(
            message="Acesso permitido apenas para Coordenadores ou Administradores.",
            status_code=403,
            code="LEGENDARIO_MANAGER_REQUIRED",
        )
    return ctx


async def require_legendario_admin(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
) -> LegendarioActorContext:
    """Exige papel de Administrador."""
    if not ctx.is_admin:
        raise AppException(
            message="Acesso exclusivo para Administradores.",
            status_code=403,
            code="LEGENDARIO_ADMIN_REQUIRED",
        )
    return ctx
