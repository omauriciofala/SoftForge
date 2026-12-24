from __future__ import annotations

import hashlib
import hmac
import re

import bcrypt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, UnauthorizedException
from src.core.security import get_password_hash, verify_password
from src.slices.auth.models import User
from src.slices.auth.service import create_tokens_for_user
from src.slices.pessoas.models import PessoasPerson
from src.slices.rdo.deps import (
    RdoActorContext,
    normalize_br_phone_key,
    resolve_rdo_actor_context,
    resolve_rdo_workspace,
)
from src.slices.rdo.models import RdoObra, RdoPessoaObra, RdoUserProfile
from src.slices.rdo.schemas import (
    RdoAuthResponse,
    RdoLoginRequest,
    RdoMeResponse,
    RdoPrestadorMeResponse,
    RdoPrestadorObraSummary,
    RdoProfileSummary,
    RdoUserSummary,
)
from src.slices.workspaces.models import Workspace

_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)


def verify_rdo_password(plain_password: str, hashed_password: str | None) -> tuple[bool, bool]:
    """Valida senha bcrypt ($2b$/$2y$/$2a$) ou SHA-256 legado RDO.

    Retorna `(is_valid, needs_rehash)`.
    """
    raw_hash = str(hashed_password or "").strip()
    if not raw_hash:
        return False, False

    if raw_hash.startswith("$2b$"):
        return verify_password(plain_password, raw_hash), False

    if raw_hash.startswith(("$2y$", "$2a$")):
        normalized = "$2b$" + raw_hash[4:]
        try:
            ok = bcrypt.checkpw(plain_password.encode("utf-8"), normalized.encode("utf-8"))
        except Exception:
            ok = False
        return ok, False

    if _HEX_SHA256_RE.match(raw_hash):
        digest = hashlib.sha256(plain_password.encode("utf-8")).hexdigest()
        ok = hmac.compare_digest(digest, raw_hash.lower())
        return ok, ok

    return False, False


def build_user_summary(user: User) -> RdoUserSummary:
    return RdoUserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
    )


def build_profile_summary(ctx: RdoActorContext) -> RdoProfileSummary:
    return RdoProfileSummary(
        id=ctx.profile.id if ctx.profile is not None else None,
        user_id=ctx.user.id,
        person_id=ctx.profile.person_id if ctx.profile is not None else (ctx.person.id if ctx.person else None),
        perfil=ctx.perfil,
        login_alias=ctx.profile.login_alias if ctx.profile is not None else None,
        apelido_rdo=ctx.profile.apelido_rdo if ctx.profile is not None else None,
        ativo=ctx.profile.ativo if ctx.profile is not None else True,
        is_staff=ctx.is_staff,
        is_admin=ctx.is_admin,
    )


async def _find_user_by_identifier(
    session: AsyncSession,
    identifier: str,
    ws: Workspace | None,
) -> tuple[User | None, RdoUserProfile | None]:
    """Localiza usuário RDO por e-mail, login_alias ou telefone BR normalizado (DDD + 8 dígitos)."""
    clean = identifier.strip()
    lower = clean.lower()

    # 1. Busca direta por e-mail
    user = (
        await session.execute(select(User).where(func.lower(User.email) == lower).limit(1))
    ).scalar_one_or_none()
    if user is not None:
        prof_stmt = select(RdoUserProfile).where(RdoUserProfile.user_id == user.id)
        if ws is not None:
            prof_stmt = prof_stmt.where(RdoUserProfile.workspace_id == ws.id)
        profile = (await session.execute(prof_stmt.limit(1))).scalar_one_or_none()
        return user, profile

    # 2. Busca por login_alias em RdoUserProfile
    alias_stmt = select(RdoUserProfile).where(func.lower(RdoUserProfile.login_alias) == lower)
    if ws is not None:
        alias_stmt = alias_stmt.where(RdoUserProfile.workspace_id == ws.id)
    profile = (await session.execute(alias_stmt.limit(1))).scalar_one_or_none()
    if profile is not None:
        user = (
            await session.execute(select(User).where(User.id == profile.user_id))
        ).scalar_one_or_none()
        return user, profile

    # 3. Busca por telefone normalizado (DDD + 8 últimos dígitos) via PessoasPerson vinculada a RdoUserProfile
    phone_key = normalize_br_phone_key(clean)
    if phone_key:
        join_stmt = (
            select(RdoUserProfile, PessoasPerson)
            .join(PessoasPerson, PessoasPerson.id == RdoUserProfile.person_id)
            .where(PessoasPerson.is_trashed.is_(False))
        )
        if ws is not None:
            join_stmt = join_stmt.where(RdoUserProfile.workspace_id == ws.id)
        rows = (await session.execute(join_stmt)).all()
        for prof, person in rows:
            wa_key = normalize_br_phone_key(person.ct_whatsapp_phone)
            mob_key = normalize_br_phone_key(person.ct_mobile_phone)
            if phone_key in {wa_key, mob_key}:
                matched_user = (
                    await session.execute(select(User).where(User.id == prof.user_id))
                ).scalar_one_or_none()
                return matched_user, prof

    return None, None


async def login_rdo(
    session: AsyncSession,
    req: RdoLoginRequest,
) -> RdoAuthResponse:
    """Autentica usuário Staff ou Prestador (Zero-Member) por e-mail, alias ou telefone."""
    ws: Workspace | None = None
    if req.workspace_slug:
        ws = await resolve_rdo_workspace(session, workspace_slug=req.workspace_slug)
    else:
        try:
            ws = await resolve_rdo_workspace(session)
        except AppException:
            ws = None

    user, matched_profile = await _find_user_by_identifier(session, req.identifier, ws)
    if user is None:
        raise UnauthorizedException(message="Credenciais de acesso inválidas.")

    if not user.is_active:
        raise UnauthorizedException(message="Esta conta de usuário está desativada.")

    if matched_profile is not None and not matched_profile.ativo:
        raise UnauthorizedException(message="Este perfil RDO está desativado.")

    is_valid, needs_rehash = verify_rdo_password(req.password, user.hashed_password)
    if not is_valid:
        raise UnauthorizedException(message="Credenciais de acesso inválidas.")

    if needs_rehash:
        user.hashed_password = get_password_hash(req.password)
        await session.flush()

    effective_slug = ws.slug if ws is not None else req.workspace_slug
    ctx = await resolve_rdo_actor_context(session, user, workspace_slug=effective_slug)

    tokens = await create_tokens_for_user(session, user)
    return RdoAuthResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        user=build_user_summary(user),
        workspace_id=ctx.workspace.id,
        workspace_slug=ctx.workspace.slug,
        rdo_profile=build_profile_summary(ctx),
    )


async def get_rdo_me(
    session: AsyncSession,
    user: User,
    workspace_slug: str | None = None,
) -> RdoMeResponse:
    """Retorna snapshot do usuário autenticado (Staff ou Prestador Zero-Member)."""
    ctx = await resolve_rdo_actor_context(session, user, workspace_slug=workspace_slug)
    return RdoMeResponse(
        user=build_user_summary(ctx.user),
        workspace_id=ctx.workspace.id,
        workspace_slug=ctx.workspace.slug,
        rdo_profile=build_profile_summary(ctx),
    )


async def get_rdo_prestador_me(
    session: AsyncSession,
    ctx: RdoActorContext,
) -> RdoPrestadorMeResponse:
    """Retorna dados do próprio prestador/perfil RDO e suas obras vinculadas (sem expor tarifas de terceiros)."""
    if ctx.profile is None:
        raise AppException(
            message="Perfil RDO não encontrado para este usuário.",
            status_code=404,
            code="RDO_PROFILE_NOT_FOUND",
        )

    if ctx.is_admin and ctx.perfil == "admin":
        obras_rows = (
            await session.execute(
                select(RdoObra)
                .where(
                    RdoObra.workspace_id == ctx.workspace.id,
                    RdoObra.ativa.is_(True),
                )
                .order_by(RdoObra.nome.asc())
            )
        ).scalars().all()
    else:
        obras_rows = (
            await session.execute(
                select(RdoObra)
                .join(RdoPessoaObra, RdoPessoaObra.obra_id == RdoObra.id)
                .where(
                    RdoPessoaObra.workspace_id == ctx.workspace.id,
                    RdoPessoaObra.profile_id == ctx.profile.id,
                    RdoObra.ativa.is_(True),
                )
                .order_by(RdoObra.nome.asc())
            )
        ).scalars().all()

    obras = [
        RdoPrestadorObraSummary(
            id=obra.id,
            nome=obra.nome,
            codigo_projeto=obra.codigo_projeto,
            eps=obra.eps,
            ativa=obra.ativa,
            data_inicio=obra.data_inicio,
            data_termino=obra.data_termino,
        )
        for obra in obras_rows
    ]

    nome = (
        (ctx.person.name if ctx.person is not None and ctx.person.name else None)
        or ctx.user.full_name
        or ctx.profile.apelido_rdo
        or ""
    )
    whatsapp = (
        (ctx.person.ct_whatsapp_phone or ctx.person.ct_mobile_phone)
        if ctx.person is not None
        else None
    )

    return RdoPrestadorMeResponse(
        profile_id=ctx.profile.id,
        user_id=ctx.user.id,
        person_id=ctx.profile.person_id,
        nome=nome,
        apelido_rdo=ctx.profile.apelido_rdo,
        login_alias=ctx.profile.login_alias,
        perfil=ctx.perfil,
        email=ctx.user.email,
        whatsapp=whatsapp,
        ativo=ctx.profile.ativo,
        workspace_id=ctx.workspace.id,
        workspace_slug=ctx.workspace.slug,
        obras=obras,
    )
