from __future__ import annotations

import uuid
from datetime import date

import bcrypt
from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, UnauthorizedException
from src.core.phone_utils import digits_only, normalize_br_phone_canonical
from src.core.security import get_password_hash
from src.slices.auth.models import OAuthAccount, User
from src.slices.auth.oauth import OAuthUserInfo
from src.slices.auth.schemas import TokenResponse
from src.slices.auth.service import create_tokens_for_user
from src.slices.legendarios.auth_schemas import (
    CpfCheckResponse,
    CpfLoginRequest,
    CpfRegisterRequest,
    LegendarioAuthResponse,
    LegendarioGoogleLinkRequest,
    LegendarioMeResponse,
    LegendarioUserSummary,
)
from src.slices.legendarios.base_service import (
    ensure_person_in_legendarios_group,
    resolve_legendario_base,
)
from src.slices.legendarios.models import LegendarioBase, LegendarioProfile
from src.slices.pessoas.models import PessoasPerson
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

LEGENDARIOS_ALLOWED_MODULE = "legendarios"


def normalize_cpf(raw: str | None) -> str:
    """Extrai os 11 dígitos do CPF e valida os dígitos verificadores."""
    digits = digits_only(raw)
    if len(digits) != 11 or digits == digits[0] * 11:
        raise AppException(
            message="Informe um CPF válido com 11 dígitos.",
            status_code=422,
            code="INVALID_CPF",
        )

    for target in (9, 10):
        total = sum(int(digits[i]) * ((target + 1) - i) for i in range(target))
        check = ((10 * total) % 11) % 10
        if int(digits[target]) != check:
            raise AppException(
                message="CPF inválido. Confira os dígitos informados.",
                status_code=422,
                code="INVALID_CPF",
            )
    return digits


def format_numero_legendario(raw: str | None) -> str | None:
    """Normaliza o número do Legendário mantendo apenas dígitos."""
    if raw is None:
        return None
    digits = digits_only(raw)
    return digits or None


def is_placeholder_email(email: str | None) -> bool:
    """Indica se o e-mail é um placeholder técnico para cadastros sem e-mail."""
    return bool(email and email.strip().lower().endswith("@sem-email.local"))


def placeholder_email_for_uuid(uid: uuid.UUID) -> str:
    """Gera e-mail determinístico compatível com users.email NOT NULL UNIQUE."""
    return f"u-{uid}@sem-email.local"


def mask_person_name(full_name: str | None) -> str | None:
    """Mascara parcialmente o sobrenome para exibição segura na checagem por CPF."""
    clean = " ".join(str(full_name or "").strip().split())
    if not clean:
        return None
    parts = clean.split(" ")
    if len(parts) == 1:
        return parts[0]
    masked_tail = [f"{p[0]}***" for p in parts[1:] if p]
    return " ".join([parts[0], *masked_tail])


def verify_legacy_bcrypt_password(plain_password: str, hashed_password: str) -> bool:
    """Valida hashes bcrypt nativos ($2b$) e legados do PHP/Laravel ($2y$, $2a$)."""
    raw_hash = str(hashed_password or "").strip()
    if not raw_hash:
        return False
    if raw_hash.startswith("$2y$") or raw_hash.startswith("$2a$"):
        raw_hash = "$2b$" + raw_hash[4:]
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            raw_hash.encode("utf-8"),
        )
    except Exception:
        return False


def map_papel_to_workspace_role(papel: str | None) -> WorkspaceRole:
    """Mapeia papéis de domínio Legendários para WorkspaceRole do SoftForge."""
    clean = (papel or "").strip().lower()
    if clean == "administrador":
        return WorkspaceRole.ADMIN
    if clean in {"coordenadorgeral", "coordenador", "subcoordenador", "legendario"}:
        return WorkspaceRole.MEMBER
    return WorkspaceRole.VIEWER


async def ensure_legendario_membership(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    papel: str = "senderista",
) -> WorkspaceMember:
    """Mantido apenas para compatibilidade interna de staff já vinculado."""
    stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == user.id,
    )
    member = (await session.execute(stmt)).scalar_one_or_none()
    mapped_role = map_papel_to_workspace_role(papel)

    if member:
        if member.role != WorkspaceRole.OWNER:
            changed = False
            if member.allowed_modules is None:
                member.allowed_modules = [LEGENDARIOS_ALLOWED_MODULE]
                changed = True
            elif LEGENDARIOS_ALLOWED_MODULE not in member.allowed_modules:
                member.allowed_modules = [*member.allowed_modules, LEGENDARIOS_ALLOWED_MODULE]
                changed = True
            if not member.custom_role_key and papel:
                member.custom_role_key = papel
                changed = True
            if changed:
                await session.flush()
        return member

    member = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user.id,
        role=mapped_role,
        custom_role_key=papel or "senderista",
        allowed_modules=[LEGENDARIOS_ALLOWED_MODULE],
    )
    session.add(member)
    await session.flush()
    return member


async def _find_person_by_cpf(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    cpf: str,
) -> PessoasPerson | None:
    stmt = (
        select(PessoasPerson)
        .where(
            PessoasPerson.workspace_id == workspace_id,
            PessoasPerson.doc_num == cpf,
            PessoasPerson.is_trashed.is_(False),
        )
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _get_or_create_profile(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    default_papel: str = "senderista",
    base_id: uuid.UUID | None = None,
) -> LegendarioProfile:
    stmt = select(LegendarioProfile).where(
        LegendarioProfile.workspace_id == workspace_id,
        LegendarioProfile.person_id == person_id,
    )
    profile = (await session.execute(stmt)).scalar_one_or_none()
    if profile:
        if profile.base_id is None and base_id is not None:
            profile.base_id = base_id
            await session.flush()
        return profile
    profile = LegendarioProfile(
        workspace_id=workspace_id,
        base_id=base_id,
        person_id=person_id,
        papel=default_papel,
    )
    session.add(profile)
    await session.flush()
    return profile


async def _next_person_code(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    max_code = (
        await session.execute(
            select(func.max(PessoasPerson.code)).where(PessoasPerson.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    return int(max_code or 0) + 1


async def _provision_user_for_person(
    session: AsyncSession,
    person: PessoasPerson,
    password: str | None = None,
) -> User:
    """Provisiona usuário SoftForge sob demanda quando person.user_id ainda for None."""
    if person.user_id is not None:
        existing_user = (
            await session.execute(select(User).where(User.id == person.user_id))
        ).scalar_one_or_none()
        if existing_user:
            return existing_user

    candidate_email = (person.ct_main_email or "").strip().lower()
    if candidate_email and not is_placeholder_email(candidate_email):
        email_owner = (
            await session.execute(select(User).where(User.email == candidate_email))
        ).scalar_one_or_none()
        if email_owner:
            person.user_id = email_owner.id
            person.is_user = True
            await session.flush()
            return email_owner

    new_user_id = uuid.uuid4()
    final_email = (
        candidate_email
        if candidate_email and not is_placeholder_email(candidate_email)
        else placeholder_email_for_uuid(new_user_id)
    )
    user = User(
        id=new_user_id,
        email=final_email,
        hashed_password=get_password_hash(password) if password else None,
        full_name=person.name or "LEGENDÁRIO",
        is_active=True,
        is_superuser=False,
    )
    session.add(user)
    await session.flush()

    person.user_id = user.id
    person.is_user = True
    await session.flush()
    return user


async def _build_user_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    person: PessoasPerson | None = None,
    profile: LegendarioProfile | None = None,
    member: WorkspaceMember | None = None,
) -> tuple[LegendarioUserSummary, bool]:
    if person is None:
        person = (
            await session.execute(
                select(PessoasPerson)
                .where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.user_id == user.id,
                    PessoasPerson.is_trashed.is_(False),
                )
                .limit(1)
            )
        ).scalar_one_or_none()

    if profile is None and person is not None:
        profile = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == workspace_id,
                    LegendarioProfile.person_id == person.id,
                )
            )
        ).scalar_one_or_none()

    if member is None:
        member = (
            await session.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == user.id,
                )
            )
        ).scalar_one_or_none()

    papel = (
        (profile.papel if profile else None)
        or (member.custom_role_key if member else None)
        or (
            "administrador"
            if user.is_superuser
            or (member is not None and member.role in {WorkspaceRole.OWNER, WorkspaceRole.ADMIN})
            else "senderista"
        )
    )
    needs_birth = bool(person is None or person.pf_birth_date is None)

    summary = LegendarioUserSummary(
        id=user.id,
        person_id=person.id if person else None,
        email=user.email,
        full_name=person.name if person and person.name else user.full_name,
        avatar_url=(profile.avatar_url if profile and profile.avatar_url else user.avatar_url),
        role=papel,
        workspace_role=member.role.value if member else WorkspaceRole.VIEWER.value,
        allowed_modules=member.allowed_modules if member else None,
        numero_id=profile.numero_id if profile else None,
        cpf=person.doc_num if person else None,
        birth_date=person.pf_birth_date if person else None,
    )
    return summary, needs_birth


async def check_cpf(
    session: AsyncSession,
    cpf_raw: str,
    workspace_slug: str | None = None,
    *,
    request: Request | None = None,
    base_id: uuid.UUID | None = None,
    base_slug: str | None = None,
) -> CpfCheckResponse:
    """Consulta existência de cadastro pelo CPF sem vazar dados sensíveis."""
    cpf = normalize_cpf(cpf_raw)
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    person = await _find_person_by_cpf(session, ws.id, cpf)
    if not person:
        return CpfCheckResponse(exists=False, has_password=False, needs_birthdate=True)

    user: User | None = None
    if person.user_id is not None:
        user = (
            await session.execute(select(User).where(User.id == person.user_id))
        ).scalar_one_or_none()

    return CpfCheckResponse(
        exists=True,
        has_password=bool(user and user.hashed_password),
        needs_birthdate=person.pf_birth_date is None,
        masked_name=mask_person_name(person.name),
        person_id=person.id,
    )


async def login_with_cpf(
    session: AsyncSession,
    req: CpfLoginRequest,
    *,
    request: Request | None = None,
) -> LegendarioAuthResponse:
    """Autentica via CPF + senha (compatível Bcrypt legado) ou data de nascimento."""
    cpf = normalize_cpf(req.cpf)
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=req.base_id,
        base_slug=req.base_slug,
        workspace_slug=req.workspace_slug,
    )
    person = await _find_person_by_cpf(session, ws.id, cpf)
    if not person:
        raise UnauthorizedException(message="CPF não encontrado no cadastro.")

    user = await _provision_user_for_person(session, person)
    if not user.is_active:
        raise UnauthorizedException(message="Esta conta de usuário está desativada.")

    authenticated = False
    if req.password:
        if user.hashed_password and verify_legacy_bcrypt_password(req.password, user.hashed_password):
            authenticated = True
        elif not user.hashed_password and req.birth_date and person.pf_birth_date == req.birth_date:
            authenticated = True
    elif req.birth_date:
        if person.pf_birth_date is not None and person.pf_birth_date == req.birth_date:
            authenticated = True

    if not authenticated:
        raise UnauthorizedException(message="Credenciais inválidas para o CPF informado.")

    profile = await _get_or_create_profile(session, ws.id, person.id, base_id=base.id)
    await ensure_person_in_legendarios_group(session, ws.id, person.id)
    tokens: TokenResponse = await create_tokens_for_user(session, user)
    summary, needs_birth = await _build_user_summary(session, ws.id, user, person, profile)

    return LegendarioAuthResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        workspace_id=ws.id,
        base_id=base.id,
        base_slug=base.slug,
        base_name=base.nome,
        user=summary,
        needs_birthdate_completion=needs_birth,
    )


async def register_with_cpf(
    session: AsyncSession,
    req: CpfRegisterRequest,
    *,
    request: Request | None = None,
) -> LegendarioAuthResponse:
    """Cadastra ou completa pessoa por CPF, vincula ao grupo LEGENDÁRIOS e emite sessão."""
    cpf = normalize_cpf(req.cpf)
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=req.base_id,
        base_slug=req.base_slug,
        workspace_slug=req.workspace_slug,
    )
    existing = await _find_person_by_cpf(session, ws.id, cpf)
    if existing:
        raise AppException(
            message="Este CPF já possui cadastro. Faça login para continuar.",
            status_code=409,
            code="CPF_ALREADY_REGISTERED",
        )

    numero_id = format_numero_legendario(req.numero_id)
    if numero_id:
        dup_num = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == ws.id,
                    LegendarioProfile.numero_id == numero_id,
                )
            )
        ).scalar_one_or_none()
        if dup_num:
            raise AppException(
                message=f"O Número de Legendário #{numero_id} já está vinculado a outro cadastro.",
                status_code=422,
                code="DUPLICATE_NUMERO_ID",
            )

    clean_email = str(req.email).strip().lower() if req.email else None
    whatsapp = normalize_br_phone_canonical(req.phone)
    phone_digits = digits_only(req.phone) or None
    person_id = uuid.uuid4()
    code = await _next_person_code(session, ws.id)

    person = PessoasPerson(
        id=person_id,
        workspace_id=ws.id,
        code=code,
        name=req.name.strip(),
        slug=f"legendario-{person_id.hex[:8]}",
        doc_num=cpf,
        person_type="PF",
        status="active",
        register_date=date.today(),
        pf_birth_date=req.birth_date,
        ct_main_email=clean_email,
        ct_mobile_phone=phone_digits,
        ct_whatsapp_phone=whatsapp,
        is_user=True,
        is_contact=True,
    )
    session.add(person)
    await session.flush()

    user = await _provision_user_for_person(session, person, password=req.password)
    papel = "legendario" if numero_id else "senderista"
    profile = await _get_or_create_profile(
        session, ws.id, person.id, default_papel=papel, base_id=base.id
    )
    if numero_id:
        profile.numero_id = numero_id
        profile.numero_patch_origem = "autodeclarado"
        profile.papel = "legendario"
        await session.flush()

    await ensure_person_in_legendarios_group(session, ws.id, person.id)
    tokens = await create_tokens_for_user(session, user)
    summary, needs_birth = await _build_user_summary(session, ws.id, user, person, profile)

    return LegendarioAuthResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        workspace_id=ws.id,
        base_id=base.id,
        base_slug=base.slug,
        base_name=base.nome,
        user=summary,
        needs_birthdate_completion=needs_birth,
    )


async def link_or_login_google_by_cpf(
    session: AsyncSession,
    req: LegendarioGoogleLinkRequest,
    *,
    request: Request | None = None,
) -> LegendarioAuthResponse:
    """Autentica ou vincula conta Google a uma pessoa/usuário evitando duplicidade por CPF."""
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=req.base_id,
        base_slug=req.base_slug,
        workspace_slug=req.workspace_slug,
    )
    email = str(req.email).strip().lower()

    oauth_acc = (
        await session.execute(
            select(OAuthAccount).where(
                OAuthAccount.provider == "google",
                OAuthAccount.provider_user_id == req.provider_user_id,
            )
        )
    ).scalar_one_or_none()

    user: User | None = None
    person: PessoasPerson | None = None

    if oauth_acc:
        user = (await session.execute(select(User).where(User.id == oauth_acc.user_id))).scalar_one_or_none()

    if user is None and req.cpf:
        cpf = normalize_cpf(req.cpf)
        person = await _find_person_by_cpf(session, ws.id, cpf)
        if person:
            user = await _provision_user_for_person(session, person)

    if user is None:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()

    if user is None:
        new_user_id = uuid.uuid4()
        user = User(
            id=new_user_id,
            email=email,
            full_name=req.full_name.strip(),
            avatar_url=req.avatar_url,
            is_active=True,
            is_superuser=False,
        )
        session.add(user)
        await session.flush()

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

    if person is None:
        code = await _next_person_code(session, ws.id)
        person = PessoasPerson(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            user_id=user.id,
            code=code,
            name=req.full_name.strip(),
            slug=f"legendario-{uuid.uuid4().hex[:8]}",
            doc_num=normalize_cpf(req.cpf) if req.cpf else None,
            person_type="PF",
            status="active",
            register_date=date.today(),
            ct_main_email=email,
            is_user=True,
            is_contact=True,
        )
        session.add(person)
        await session.flush()

    if not oauth_acc:
        session.add(
            OAuthAccount(
                user_id=user.id,
                provider="google",
                provider_user_id=req.provider_user_id,
                provider_email=email,
            )
        )
        await session.flush()

    if is_placeholder_email(user.email):
        conflict_email = (
            await session.execute(select(User).where(User.email == email, User.id != user.id))
        ).scalar_one_or_none()
        if not conflict_email:
            user.email = email
            if not person.ct_main_email:
                person.ct_main_email = email
            await session.flush()

    profile = await _get_or_create_profile(session, ws.id, person.id, base_id=base.id)
    await ensure_person_in_legendarios_group(session, ws.id, person.id)
    tokens = await create_tokens_for_user(session, user)
    summary, needs_birth = await _build_user_summary(session, ws.id, user, person, profile)

    return LegendarioAuthResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        workspace_id=ws.id,
        base_id=base.id,
        base_slug=base.slug,
        base_name=base.nome,
        user=summary,
        needs_birthdate_completion=needs_birth,
    )


async def authenticate_or_provision_legendario_oauth(
    session: AsyncSession,
    oauth_info: OAuthUserInfo,
    *,
    base_id: uuid.UUID | None = None,
    request: Request | None = None,
) -> tuple[User, TokenResponse, LegendarioBase, bool]:
    """Autentica, auto-vincula por e-mail verificado ou provisiona Legendário via OAuth."""
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
    )
    provider = oauth_info.provider.strip().lower()
    email = oauth_info.email.strip().lower()
    display_name = (oauth_info.full_name or "").strip() or email.split("@", 1)[0]

    oauth_acc = (
        await session.execute(
            select(OAuthAccount).where(
                OAuthAccount.provider == provider,
                OAuthAccount.provider_user_id == oauth_info.provider_user_id,
            )
        )
    ).scalar_one_or_none()

    user: User | None = None
    person: PessoasPerson | None = None
    is_new_user = False

    if oauth_acc is not None:
        user = (
            await session.execute(select(User).where(User.id == oauth_acc.user_id))
        ).scalar_one_or_none()
        if not user or not user.is_active:
            raise UnauthorizedException(
                message="Esta conta de usuário está desativada ou inexistente."
            )
        if email and oauth_acc.provider_email != email:
            oauth_acc.provider_email = email
        if oauth_info.avatar_url and not user.avatar_url:
            user.avatar_url = oauth_info.avatar_url
    else:
        if email:
            user = (
                await session.execute(
                    select(User).where(func.lower(User.email) == email).limit(1)
                )
            ).scalar_one_or_none()

        if user is None and email:
            person = (
                await session.execute(
                    select(PessoasPerson)
                    .where(
                        PessoasPerson.workspace_id == ws.id,
                        PessoasPerson.is_trashed.is_(False),
                        func.lower(PessoasPerson.ct_main_email) == email,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if person is not None:
                user = await _provision_user_for_person(session, person)

        if user is not None:
            if not user.is_active:
                raise UnauthorizedException(
                    message="Esta conta de usuário está desativada ou inexistente."
                )
            existing_provider = (
                await session.execute(
                    select(OAuthAccount).where(
                        OAuthAccount.user_id == user.id,
                        OAuthAccount.provider == provider,
                    )
                )
            ).scalar_one_or_none()
            if (
                existing_provider is not None
                and existing_provider.provider_user_id != oauth_info.provider_user_id
            ):
                raise AppException(
                    message="Esta conta já está vinculada a outra conta Google.",
                    status_code=409,
                    code="OAUTH_ALREADY_LINKED_OTHER_USER",
                )
            if oauth_info.avatar_url and not user.avatar_url:
                user.avatar_url = oauth_info.avatar_url
        else:
            user = User(
                id=uuid.uuid4(),
                email=email,
                full_name=display_name,
                avatar_url=oauth_info.avatar_url,
                is_active=True,
                is_superuser=False,
            )
            session.add(user)
            await session.flush()
            is_new_user = True

        session.add(
            OAuthAccount(
                user_id=user.id,
                provider=provider,
                provider_user_id=oauth_info.provider_user_id,
                provider_email=email,
            )
        )
        await session.flush()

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

    if person is None:
        code = await _next_person_code(session, ws.id)
        person = PessoasPerson(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            user_id=user.id,
            code=code,
            name=user.full_name or display_name,
            slug=f"legendario-{uuid.uuid4().hex[:8]}",
            doc_num=None,
            person_type="PF",
            status="active",
            register_date=date.today(),
            ct_main_email=email,
            is_user=True,
            is_contact=True,
        )
        session.add(person)
        await session.flush()

    if email and is_placeholder_email(user.email):
        conflict_email = (
            await session.execute(
                select(User).where(func.lower(User.email) == email, User.id != user.id)
            )
        ).scalar_one_or_none()
        if not conflict_email:
            user.email = email
            if not person.ct_main_email:
                person.ct_main_email = email
            await session.flush()

    await _get_or_create_profile(
        session,
        ws.id,
        person.id,
        default_papel="senderista",
        base_id=base.id,
    )
    await ensure_person_in_legendarios_group(session, ws.id, person.id)
    tokens = await create_tokens_for_user(session, user)
    await session.commit()
    return user, tokens, base, is_new_user


async def get_authenticated_legendario_me(
    session: AsyncSession,
    user: User,
    workspace_slug: str | None = None,
    *,
    request: Request | None = None,
    base_id: uuid.UUID | None = None,
    base_slug: str | None = None,
) -> LegendarioMeResponse:
    """Retorna snapshot completo do legendário autenticado."""
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    summary, needs_birth = await _build_user_summary(session, ws.id, user)
    return LegendarioMeResponse(
        workspace_id=ws.id,
        base_id=base.id,
        base_slug=base.slug,
        base_name=base.nome,
        user=summary,
        needs_birthdate_completion=needs_birth,
    )
