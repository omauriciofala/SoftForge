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
from src.slices.auth.oauth import (
    GoogleOAuthProvider,
    OAuthUserInfo,
    create_oauth_transfer_request,
    read_oauth_transfer_request,
)
from src.slices.auth.schemas import (
    OAuthLinkedAccountResponse,
    OAuthTransferPreviewResponse,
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


async def authenticate_linked_oauth_user(
    session: AsyncSession,
    oauth_info: OAuthUserInfo,
) -> tuple[User, TokenResponse]:
    """Autentica exclusivamente uma conta OAuth já vinculada a um usuário SoftForge."""
    stmt = select(OAuthAccount).where(
        OAuthAccount.provider == oauth_info.provider.lower(),
        OAuthAccount.provider_user_id == oauth_info.provider_user_id,
    )
    res = await session.execute(stmt)
    oauth_account = res.scalar_one_or_none()

    if not oauth_account:
        raise AppException(
            message=(
                "Esta conta Google não está vinculada a nenhum usuário do SoftForge. "
                "Faça login com e-mail e senha e vincule sua conta Google em Minha Conta → Segurança."
            ),
            status_code=401,
            code="OAUTH_ACCOUNT_NOT_LINKED",
        )

    user = await get_user_by_id(session, oauth_account.user_id)
    if not user or not user.is_active:
        raise UnauthorizedException(
            message="Esta conta de usuário está desativada ou inexistente."
        )

    normalized_email = oauth_info.email.strip().lower()
    if normalized_email and oauth_account.provider_email != normalized_email:
        oauth_account.provider_email = normalized_email
    if oauth_info.avatar_url and not user.avatar_url:
        user.avatar_url = oauth_info.avatar_url

    tokens = await create_tokens_for_user(session, user)
    await session.commit()
    return user, tokens


async def link_oauth_account_to_user(
    session: AsyncSession,
    user: User,
    oauth_info: OAuthUserInfo,
) -> OAuthAccount:
    """Vincula explicitamente uma conta OAuth a um usuário autenticado no SoftForge."""
    provider = oauth_info.provider.strip().lower()
    normalized_email = oauth_info.email.strip().lower()

    existing_provider_stmt = select(OAuthAccount).where(
        OAuthAccount.provider == provider,
        OAuthAccount.provider_user_id == oauth_info.provider_user_id,
    )
    existing_provider = (await session.execute(existing_provider_stmt)).scalar_one_or_none()

    if existing_provider:
        if existing_provider.user_id != user.id:
            raise AppException(
                message="Esta conta Google já está vinculada a outro usuário.",
                status_code=409,
                code="OAUTH_ALREADY_LINKED_OTHER_USER",
            )
        existing_provider.provider_email = normalized_email
        if oauth_info.avatar_url and not user.avatar_url:
            user.avatar_url = oauth_info.avatar_url
        await session.commit()
        await session.refresh(existing_provider)
        return existing_provider

    user_provider_stmt = select(OAuthAccount).where(
        OAuthAccount.user_id == user.id,
        OAuthAccount.provider == provider,
    )
    user_existing = (await session.execute(user_provider_stmt)).scalar_one_or_none()

    if user_existing:
        user_existing.provider_user_id = oauth_info.provider_user_id
        user_existing.provider_email = normalized_email
        account = user_existing
    else:
        account = OAuthAccount(
            user_id=user.id,
            provider=provider,
            provider_user_id=oauth_info.provider_user_id,
            provider_email=normalized_email,
        )
        session.add(account)

    if oauth_info.avatar_url and not user.avatar_url:
        user.avatar_url = oauth_info.avatar_url

    await session.commit()
    await session.refresh(account)
    return account


async def request_oauth_transfer(
    session: AsyncSession,
    user: User,
    oauth_info: OAuthUserInfo,
) -> str:
    """Registra o pedido para trazer a este usuário uma conta OAuth que está em outro cadastro."""
    provider = oauth_info.provider.strip().lower()
    source_user_id = await session.scalar(
        select(OAuthAccount.user_id).where(
            OAuthAccount.provider == provider,
            OAuthAccount.provider_user_id == oauth_info.provider_user_id,
        )
    )
    return await create_oauth_transfer_request(
        {
            "user_id": str(user.id),
            "source_user_id": str(source_user_id),
            "provider": provider,
            "provider_user_id": oauth_info.provider_user_id,
            "email": oauth_info.email.strip().lower(),
            "full_name": oauth_info.full_name,
            "avatar_url": oauth_info.avatar_url,
        }
    )


async def _load_oauth_transfer(
    session: AsyncSession,
    user: User,
    ticket: str,
    *,
    consume: bool,
) -> tuple[OAuthUserInfo, OAuthAccount, User, bool]:
    """Valida o pedido contra o usuário logado e a situação atual do vínculo."""
    expired = AppException(
        message="Este pedido expirou ou já foi usado. Vincule a conta Google de novo.",
        status_code=400,
        code="OAUTH_TRANSFER_INVALID",
    )
    data = await read_oauth_transfer_request(ticket, consume=consume)
    if not data or data.get("user_id") != str(user.id):
        raise expired

    account = await session.scalar(
        select(OAuthAccount)
        .where(
            OAuthAccount.provider == data["provider"],
            OAuthAccount.provider_user_id == data["provider_user_id"],
        )
        .with_for_update()
    )
    if not account or str(account.user_id) != data["source_user_id"]:
        raise expired
    source = await get_user_by_id(session, account.user_id)
    if not source:
        raise expired

    other_account = await session.scalar(
        select(OAuthAccount.id)
        .where(OAuthAccount.user_id == source.id, OAuthAccount.id != account.id)
        .limit(1)
    )
    can_transfer = bool(source.hashed_password or other_account)
    info = OAuthUserInfo(
        provider=data["provider"],
        provider_user_id=data["provider_user_id"],
        email=data["email"],
        full_name=data["full_name"],
        avatar_url=data["avatar_url"],
    )
    return info, account, source, can_transfer


async def preview_oauth_transfer(
    session: AsyncSession,
    user: User,
    ticket: str,
) -> OAuthTransferPreviewResponse:
    """Mostra de onde a conta OAuth sai e para onde vai, sem alterar nada."""
    info, _, source, can_transfer = await _load_oauth_transfer(
        session, user, ticket, consume=False
    )
    return OAuthTransferPreviewResponse(
        provider=info.provider,
        provider_email=info.email,
        from_email=source.email,
        to_email=user.email,
        can_transfer=can_transfer,
    )


async def confirm_oauth_transfer(
    session: AsyncSession,
    user: User,
    ticket: str,
) -> User:
    """Tira a conta OAuth do outro cadastro e a vincula a este; devolve o cadastro de origem."""
    info, account, source, can_transfer = await _load_oauth_transfer(
        session, user, ticket, consume=True
    )
    if not can_transfer:
        raise AppException(
            message="O outro cadastro ficaria sem acesso. Crie uma senha nele antes de trocar.",
            status_code=409,
            code="OAUTH_TRANSFER_LAST_AUTH_METHOD",
        )
    await session.delete(account)
    await session.flush()
    await link_oauth_account_to_user(session, user, info)
    return source


async def unlink_oauth_account_from_user(
    session: AsyncSession,
    user: User,
    provider: str,
) -> UserSecuritySummaryResponse:
    """Desvincula um provedor OAuth do usuário, protegendo contra perda do último método de acesso."""
    clean_provider = provider.strip().lower()
    all_accounts = (
        await session.scalars(select(OAuthAccount).where(OAuthAccount.user_id == user.id))
    ).all()
    matching = [acc for acc in all_accounts if acc.provider.lower() == clean_provider]

    if not matching:
        return await get_user_security_summary(session, user)

    remaining = [acc for acc in all_accounts if acc.provider.lower() != clean_provider]
    if not user.hashed_password and not remaining:
        raise AppException(
            message="Defina uma senha local antes de desvincular sua única conta conectada.",
            status_code=400,
            code="CANNOT_UNLINK_LAST_AUTH_METHOD",
        )

    for acc in matching:
        await session.delete(acc)

    await session.commit()
    return await get_user_security_summary(session, user)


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
            select(OAuthAccount)
            .where(OAuthAccount.user_id == user.id)
            .order_by(OAuthAccount.created_at.asc())
        )
    ).all()
    oauth_providers = sorted(
        {str(row.provider).strip().lower() for row in oauth_rows if row.provider}
    )
    oauth_accounts = [
        OAuthLinkedAccountResponse(
            provider=str(row.provider).strip().lower(),
            provider_email=row.provider_email,
            linked_at=row.created_at,
        )
        for row in oauth_rows
        if row.provider
    ]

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
        oauth_accounts=oauth_accounts,
        google_oauth_configured=GoogleOAuthProvider().is_configured,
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


