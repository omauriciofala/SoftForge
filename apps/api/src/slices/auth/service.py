import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from src.config import settings
from src.core.errors import AppException, UnauthorizedException
from src.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    verify_password,
)
from src.slices.auth.models import OAuthAccount, RefreshToken, User
from src.slices.auth.oauth import OAuthUserInfo
from src.slices.auth.schemas import (
    TokenResponse,
    UserLoginRequest,
    UserPasswordChangeRequest,
    UserProfileUpdateRequest,
    UserRegisterRequest,
    UserSecuritySummaryResponse,
    UserTableColumnSingleUpdateRequest,
)

_REFRESH_ROTATION_GRACE_SECONDS = 30


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == email.lower()))
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def create_user(session: AsyncSession, req: UserRegisterRequest) -> User:
    existing = await get_user_by_email(session, req.email)
    if existing:
        raise AppException(
            message=f"O e-mail '{req.email}' já está registrado na plataforma.",
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
        )

    user = User(
        email=req.email.lower(),
        hashed_password=get_password_hash(req.password),
        full_name=req.full_name,
        is_active=True,
        is_superuser=False,
    )
    session.add(user)
    await session.flush()
    return user


async def authenticate_user(session: AsyncSession, req: UserLoginRequest) -> User:
    user = await get_user_by_email(session, req.email)
    if not user:
        raise UnauthorizedException(message="Credenciais de acesso inválidas")

    if not user.hashed_password or not verify_password(req.password, user.hashed_password):
        raise UnauthorizedException(message="Credenciais de acesso inválidas")

    if not user.is_active:
        raise UnauthorizedException(message="Esta conta de usuário está desativada")

    return user


async def create_tokens_for_user(session: AsyncSession, user: User) -> TokenResponse:
    payload = {"sub": str(user.id), "email": user.email}
    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)

    # Registra o hash do refresh token no banco para permitir revogação
    token_record = RefreshToken(
        user_id=user.id,
        token_hash=_hash_token(refresh_token),
        expires_at=datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        revoked=False,
    )
    session.add(token_record)
    await session.flush()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
    )


async def authenticate_or_link_oauth_user(
    session: AsyncSession,
    oauth_info: OAuthUserInfo,
) -> tuple[User, TokenResponse, bool]:
    """Autentica usuário via OAuth2 com auto-linking por e-mail ou criação de nova conta."""
    # 1. Verifica se já existe vínculo explícito por provider + provider_user_id
    stmt = select(OAuthAccount).where(
        OAuthAccount.provider == oauth_info.provider,
        OAuthAccount.provider_user_id == oauth_info.provider_user_id,
    )
    res = await session.execute(stmt)
    oauth_account = res.scalar_one_or_none()

    is_new_user = False

    if oauth_account:
        user = await get_user_by_id(session, oauth_account.user_id)
        if not user or not user.is_active:
            raise UnauthorizedException(message="Esta conta de usuário está desativada ou inexistente.")
    else:
        # 2. Verifica se já existe usuário com o mesmo e-mail para auto-linking
        user = await get_user_by_email(session, oauth_info.email)

        if user:
            # Vincula a conta social ao usuário existente
            new_oauth = OAuthAccount(
                user_id=user.id,
                provider=oauth_info.provider,
                provider_user_id=oauth_info.provider_user_id,
            )
            session.add(new_oauth)
            if oauth_info.avatar_url and not user.avatar_url:
                user.avatar_url = oauth_info.avatar_url
            await session.flush()
        else:
            # 3. Cria novo usuário social
            is_new_user = True
            user = User(
                email=oauth_info.email.lower(),
                hashed_password=None,
                full_name=oauth_info.full_name,
                avatar_url=oauth_info.avatar_url,
                is_active=True,
                is_superuser=False,
            )
            session.add(user)
            await session.flush()

            new_oauth = OAuthAccount(
                user_id=user.id,
                provider=oauth_info.provider,
                provider_user_id=oauth_info.provider_user_id,
            )
            session.add(new_oauth)
            await session.flush()

    tokens = await create_tokens_for_user(session, user)
    return user, tokens, is_new_user


async def refresh_tokens(session: AsyncSession, refresh_token_str: str) -> TokenResponse:
    try:
        payload = decode_token(refresh_token_str)
        if payload.get("type") != "refresh":
            raise UnauthorizedException(message="Token inválido para renovação de sessão")
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise UnauthorizedException(message="Payload de token inválido")
        user_id = uuid.UUID(user_id_str)
    except Exception as err:
        raise UnauthorizedException(message="Token de refresh expirado ou corrompido") from err

    # Verifica no banco se o token foi revogado (com tolerância curta de 30s para rotação multi-aba)
    token_hash = _hash_token(refresh_token_str)
    result = await session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    token_record = result.scalar_one_or_none()
    if not token_record:
        raise UnauthorizedException(message="Sessão revogada ou inválida")

    now_utc = datetime.now(UTC)
    exp_at = token_record.expires_at
    if exp_at.tzinfo is None:
        exp_at = exp_at.replace(tzinfo=UTC)

    if token_record.revoked:
        if exp_at <= now_utc:
            raise UnauthorizedException(message="Sessão revogada ou inválida")
    else:
        # Marca o token anterior como revogado com janela curta de tolerância contra corrida entre abas
        token_record.revoked = True
        token_record.expires_at = now_utc + timedelta(seconds=_REFRESH_ROTATION_GRACE_SECONDS)

    user = await get_user_by_id(session, user_id)
    if not user or not user.is_active:
        raise UnauthorizedException(message="Usuário inexistente ou inativo")

    return await create_tokens_for_user(session, user)


async def revoke_refresh_token(session: AsyncSession, refresh_token_str: str) -> bool:
    """Invalida explicitamente um refresh token no banco de dados (logout ou encerramento de sessão)."""
    try:
        token_hash = _hash_token(refresh_token_str)
        result = await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        token_record = result.scalar_one_or_none()
        if token_record:
            token_record.revoked = True
            token_record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            await session.commit()
            return True
        return False
    except Exception:
        return False


async def update_user_profile(
    session: AsyncSession,
    user: User,
    req: UserProfileUpdateRequest,
) -> User:
    """Atualiza nome completo, e-mail e avatar do usuário autenticado."""
    if req.email is not None:
        normalized_email = req.email.lower().strip()
        if normalized_email != user.email.lower():
            existing = await get_user_by_email(session, normalized_email)
            if existing and existing.id != user.id:
                raise AppException(
                    message=f"O e-mail '{normalized_email}' já está em uso por outra conta.",
                    status_code=409,
                    code="EMAIL_ALREADY_EXISTS",
                )
            user.email = normalized_email

    if req.full_name is not None:
        cleaned_name = req.full_name.strip()
        if len(cleaned_name) < 2:
            raise AppException(
                message="O nome completo deve ter pelo menos 2 caracteres.",
                status_code=400,
                code="INVALID_FULL_NAME",
            )
        user.full_name = cleaned_name

    if "avatar_url" in req.model_fields_set:
        cleaned_avatar = (req.avatar_url or "").strip()
        user.avatar_url = cleaned_avatar if cleaned_avatar else None

    if "bio" in req.model_fields_set:
        cleaned_bio = (req.bio or "").strip()
        user.bio = cleaned_bio if cleaned_bio else None

    if "job_title" in req.model_fields_set:
        cleaned_job_title = (req.job_title or "").strip()
        user.job_title = cleaned_job_title if cleaned_job_title else None

    if "department" in req.model_fields_set:
        cleaned_department = (req.department or "").strip()
        user.department = cleaned_department if cleaned_department else None

    if "preferred_font_scale" in req.model_fields_set:
        cleaned_scale = (req.preferred_font_scale or "").strip()
        user.preferred_font_scale = cleaned_scale if cleaned_scale else None

    if "table_columns_config" in req.model_fields_set and req.table_columns_config is not None:
        normalized_map: dict[str, dict[str, list[str]]] = {}
        for k, v in req.table_columns_config.items():
            key = str(k).strip()
            if not key or not v:
                continue
            order = [str(item).strip() for item in (v.order or []) if str(item).strip()]
            hidden = [str(item).strip() for item in (v.hidden or []) if str(item).strip()]
            if order or hidden:
                normalized_map[key] = {"order": order, "hidden": hidden}
        user.table_columns_config = normalized_map
        flag_modified(user, "table_columns_config")

    await session.commit()
    await session.refresh(user)
    return user


async def update_user_table_column_config(
    session: AsyncSession,
    user: User,
    req: UserTableColumnSingleUpdateRequest,
) -> dict[str, Any]:
    """Atualiza ou restaura a customização de colunas de uma única grid para o usuário autenticado."""
    table_key = req.table_key.strip()
    raw_current = user.table_columns_config if isinstance(user.table_columns_config, dict) else {}
    next_map: dict[str, Any] = dict(raw_current)

    if req.state is None:
        next_map.pop(table_key, None)
    else:
        order = [str(item).strip() for item in (req.state.order or []) if str(item).strip()]
        hidden = [str(item).strip() for item in (req.state.hidden or []) if str(item).strip()]
        if not order and not hidden:
            next_map.pop(table_key, None)
        else:
            next_map[table_key] = {"order": order, "hidden": hidden}

    user.table_columns_config = next_map
    flag_modified(user, "table_columns_config")
    await session.commit()
    await session.refresh(user)
    return user.table_columns_config or {}


async def change_user_password(
    session: AsyncSession,
    user: User,
    req: UserPasswordChangeRequest,
) -> User:
    """Altera a senha do usuário autenticado mediante confirmação da senha atual."""
    if user.hashed_password:
        if not req.current_password or not verify_password(
            req.current_password, user.hashed_password
        ):
            raise AppException(
                message="A senha atual informada está incorreta.",
                status_code=400,
                code="INVALID_CURRENT_PASSWORD",
            )

    user.hashed_password = get_password_hash(req.new_password)
    await session.commit()
    await session.refresh(user)
    return user


def _is_refresh_token_active(record: RefreshToken, now_utc: datetime) -> bool:
    if record.revoked:
        return False
    exp_at = record.expires_at
    if exp_at.tzinfo is None:
        exp_at = exp_at.replace(tzinfo=UTC)
    return exp_at > now_utc


async def get_user_security_summary(
    session: AsyncSession,
    user: User,
) -> UserSecuritySummaryResponse:
    """Retorna provedores OAuth vinculados, existência de senha local e contagem de sessões ativas."""
    oauth_rows = (
        await session.scalars(
            select(OAuthAccount.provider).where(OAuthAccount.user_id == user.id)
        )
    ).all()
    oauth_providers = sorted({str(p).strip().lower() for p in oauth_rows if p})

    token_rows = (
        await session.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked.is_(False),
            )
        )
    ).all()
    now_utc = datetime.now(UTC)
    active_count = sum(1 for rec in token_rows if _is_refresh_token_active(rec, now_utc))

    return UserSecuritySummaryResponse(
        email=user.email,
        has_password=bool(user.hashed_password),
        oauth_providers=oauth_providers,
        active_sessions_count=active_count,
    )


async def revoke_other_user_sessions(
    session: AsyncSession,
    user: User,
    current_refresh_token: str | None,
) -> tuple[int, int, TokenResponse | None]:
    """Revoga todas as sessões ativas do usuário exceto a sessão atual."""
    token_rows = (
        await session.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked.is_(False),
            )
        )
    ).all()
    now_utc = datetime.now(UTC)
    active_rows = [rec for rec in token_rows if _is_refresh_token_active(rec, now_utc)]

    current_hash = (
        _hash_token(current_refresh_token.strip())
        if current_refresh_token and current_refresh_token.strip()
        else None
    )
    matched_record = (
        next((rec for rec in active_rows if rec.token_hash == current_hash), None)
        if current_hash
        else None
    )

    revoked_count = 0
    revoke_exp = now_utc - timedelta(seconds=1)
    for rec in active_rows:
        if matched_record is not None and rec.id == matched_record.id:
            continue
        rec.revoked = True
        rec.expires_at = revoke_exp
        revoked_count += 1

    new_tokens: TokenResponse | None = None
    if matched_record is None:
        new_tokens = await create_tokens_for_user(session, user)

    await session.commit()
    return revoked_count, 1, new_tokens


