"""Serviço de domínio da fatia `webmail` (App E-mail — Stalwart JMAP + Admin + Pessoas + Arquivos)."""

from __future__ import annotations

import asyncio
import base64
import html
import re
import secrets
import string
import unicodedata
import urllib.parse
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from loguru import logger
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import make_unique_slug, slugify_kebab, try_parse_uuid
from src.slices.audit.service import log_audit_event
from src.slices.auth.models import User
from src.slices.storage.core_io import get_stored_file, map_file_to_response, read_bytes
from src.slices.storage.module_hub import ingest_or_link_module_file
from src.slices.webmail.models import (
    WebmailAccount,
    WebmailAccountMember,
    WebmailDomain,
    WebmailSignature,
    WebmailSpamAllowlist,
    WebmailUserSmtpConfig,
)
from src.slices.webmail.schemas import (
    EmailAddressEntry,
    WebmailAccountMemberInfo,
    WebmailAccountMembersUpdate,
    WebmailAccountSummary,
    WebmailActionType,
    WebmailAdminAccountCreate,
    WebmailAdminAccountUpdate,
    WebmailAttachmentItem,
    WebmailContactDirection,
    WebmailContactItem,
    WebmailContactListResponse,
    WebmailDnsRecordItem,
    WebmailDomainCreate,
    WebmailDomainRead,
    WebmailDraftRequest,
    WebmailDraftResponse,
    WebmailForwardingRuleRead,
    WebmailForwardingRuleUpdate,
    WebmailLocalSmtpPreset,
    WebmailMailboxCreate,
    WebmailMailboxItem,
    WebmailMessageActionRequest,
    WebmailMessageActionResponse,
    WebmailMessageDetail,
    WebmailPersonalSmtpSummary,
    WebmailRecipientSuggestion,
    WebmailSaveAttachmentResult,
    WebmailSendRequest,
    WebmailSendResponse,
    WebmailSignatureRead,
    WebmailSignatureUpsert,
    WebmailStateResponse,
    WebmailSyncResponse,
    WebmailThreadDetailResponse,
    WebmailThreadListResponse,
    WebmailThreadScope,
    WebmailThreadSummary,
    WebmailUploadedBlob,
    WebmailUserSmtpConfigRead,
    WebmailUserSmtpConfigUpsert,
    WebmailUserSmtpTestRequest,
    WebmailUserSmtpTestResponse,
    WebmailVacationResponse,
    WebmailVacationUpdate,
)
from src.slices.webmail.smtp_client import (
    decrypt_smtp_password,
    encrypt_smtp_password,
    send_via_smtp,
    test_smtp_connection,
)
from src.slices.webmail.stalwart_client import (
    StalwartClient,
    html_to_plain_text,
    parse_dns_zone_records,
    sanitize_email_html,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

try:
    from src.slices.pessoas.models import PessoasPerson
except ModuleNotFoundError:  # pragma: no cover
    PessoasPerson = None  # type: ignore[assignment,misc]


def get_stalwart_client() -> StalwartClient:
    """Fábrica injetável do cliente Stalwart (permite mock determinístico em testes)."""
    return StalwartClient()


def _generate_strong_password(length: int = 24) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#%^&*-_+="
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        cleaned = raw.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return None


def _to_rfc3339_vacation_date(raw: str | None, end_of_day: bool = False) -> str | None:
    if not raw or not raw.strip():
        return None
    s = raw.strip()
    m_br = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m_br:
        dd, mm, yyyy = m_br.groups()
        s = f"{yyyy}-{mm}-{dd}"
    m_iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        return f"{s}T{'23:59:59' if end_of_day else '00:00:00'}Z"
    return s


def _from_rfc3339_to_iso_date(raw: str | None) -> str | None:
    if not raw:
        return None
    return raw.strip()[:10] if len(raw.strip()) >= 10 else raw.strip()


def _parse_addresses(raw_list: Any) -> list[EmailAddressEntry]:
    if not isinstance(raw_list, list):
        return []
    out: list[EmailAddressEntry] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        em = str(item.get("email") or "").strip()
        if not em:
            continue
        name = str(item.get("name") or "").strip() or None
        out.append(EmailAddressEntry(name=name, email=em))
    return out


def _has_ascii_alnum(raw: str | None) -> bool:
    text = str(raw or "").strip()
    if not text:
        return False
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return any(ch.isalnum() for ch in ascii_text)


async def _generate_account_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    email_address: str,
    display_name: str | None = None,
    exclude_id: uuid.UUID | None = None,
) -> str:
    stmt = select(WebmailAccount.slug).where(WebmailAccount.workspace_id == workspace_id)
    if exclude_id is not None:
        stmt = stmt.where(WebmailAccount.id != exclude_id)
    rows = (await session.execute(stmt)).all()
    existing = [str(row[0]) for row in rows if row and row[0]]
    existing_lower = {s.strip().lower() for s in existing if s.strip()}

    local_raw, _, domain_raw = (email_address or "").strip().lower().partition("@")
    local_slug = (
        slugify_kebab(local_raw, max_length=140, fallback="conta")
        if _has_ascii_alnum(local_raw)
        else ""
    )
    if local_slug and local_slug.lower() not in existing_lower:
        return local_slug
    if local_slug and _has_ascii_alnum(domain_raw):
        return make_unique_slug(
            f"{local_raw}-{domain_raw}",
            existing,
            max_length=140,
            fallback="conta",
        )
    return make_unique_slug(
        local_raw or display_name or "conta",
        existing,
        max_length=140,
        fallback="conta",
    )


def _build_mailbox_slug_map(raw_mboxes: list[dict[str, Any]]) -> dict[str, str]:
    """Gera mapa determinístico `{mailbox_id: slug}` único por conta (pastas customizadas têm prioridade)."""
    ordered = sorted(raw_mboxes, key=lambda m: str(m.get("id") or ""))
    custom_mboxes: list[dict[str, Any]] = []
    system_mboxes: list[dict[str, Any]] = []
    for mb in ordered:
        role = str(mb.get("role") or "").strip().lower()
        if not role or role not in _SYSTEM_MAILBOX_ROLES:
            custom_mboxes.append(mb)
        else:
            system_mboxes.append(mb)

    slug_map: dict[str, str] = {}
    used_slugs: set[str] = set()

    for mb in custom_mboxes:
        mb_id = str(mb.get("id") or "").strip()
        if not mb_id:
            continue
        fallback = f"pasta-{mb_id[:8]}" if mb_id else "pasta"
        mb_slug = make_unique_slug(
            str(mb.get("name") or ""),
            used_slugs,
            max_length=120,
            fallback=fallback,
        )
        used_slugs.add(mb_slug.lower())
        slug_map[mb_id] = mb_slug

    for mb in system_mboxes:
        mb_id = str(mb.get("id") or "").strip()
        if not mb_id:
            continue
        role = str(mb.get("role") or "").strip().lower()
        fallback = f"pasta-{mb_id[:8]}" if mb_id else "pasta"
        mb_slug = make_unique_slug(
            role or str(mb.get("name") or ""),
            used_slugs,
            max_length=120,
            fallback=fallback,
        )
        used_slugs.add(mb_slug.lower())
        slug_map[mb_id] = mb_slug

    return slug_map


def _match_accessible_account(
    accessible: list[tuple[WebmailAccount, bool, bool]],
    account_ref: str,
) -> list[tuple[WebmailAccount, bool, bool]]:
    parsed_uuid = try_parse_uuid(account_ref)
    if parsed_uuid is not None:
        return [pair for pair in accessible if pair[0].id == parsed_uuid]
    clean_slug = account_ref.strip().lower()
    if not clean_slug:
        return []
    return [pair for pair in accessible if (pair[0].slug or "").strip().lower() == clean_slug]


async def _resolve_account_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_ref: uuid.UUID | str,
    *,
    with_members: bool = False,
) -> WebmailAccount | None:
    parsed_uuid = try_parse_uuid(account_ref)
    stmt = select(WebmailAccount).where(WebmailAccount.workspace_id == workspace_id)
    if parsed_uuid is not None:
        stmt = stmt.where(WebmailAccount.id == parsed_uuid)
    else:
        clean_slug = str(account_ref or "").strip().lower()
        if not clean_slug:
            return None
        stmt = stmt.where(func.lower(WebmailAccount.slug) == clean_slug)
    if with_members:
        stmt = stmt.options(selectinload(WebmailAccount.members))
    return (await session.execute(stmt)).scalar_one_or_none()


async def _resolve_mailbox_id_by_ref(
    client: StalwartClient,
    acc: WebmailAccount,
    mailbox_ref: str,
) -> str:
    clean_ref = str(mailbox_ref or "").strip()
    if not clean_ref:
        return clean_ref
    mboxes = await client.list_mailboxes(acc.email_address, acc.stalwart_account_id)
    for mb in mboxes:
        if str(mb.get("id") or "") == clean_ref:
            return clean_ref
    slug_map = _build_mailbox_slug_map(mboxes)
    low_ref = clean_ref.lower()
    for mb_id, mb_slug in slug_map.items():
        if mb_slug.lower() == low_ref:
            return mb_id
    return clean_ref


def _serialize_signature(sig: WebmailSignature) -> WebmailSignatureRead:
    return WebmailSignatureRead(
        id=sig.id,
        workspace_id=sig.workspace_id,
        account_id=sig.account_id,
        user_id=sig.user_id,
        name=sig.name,
        sender_label=sig.sender_label,
        html_body=sig.html_body,
        text_body=sig.text_body,
        is_default=sig.is_default,
        created_at=sig.created_at,
        updated_at=sig.updated_at,
    )


def _serialize_domain(
    dom: WebmailDomain,
    catch_all_address: str | None = None,
) -> WebmailDomainRead:
    raw_records = parse_dns_zone_records(dom.domain_name, dom.dns_zone_cache)
    return WebmailDomainRead(
        id=dom.id,
        workspace_id=dom.workspace_id,
        domain_name=dom.domain_name,
        stalwart_domain_id=dom.stalwart_domain_id,
        description=dom.description,
        catch_all_address=catch_all_address,
        dns_zone_cache=dom.dns_zone_cache,
        dns_records=[WebmailDnsRecordItem(**r) for r in raw_records],
        is_active=dom.is_active,
        created_at=dom.created_at,
    )


def _resolve_effective_signature(
    signatures: list[WebmailSignature],
    account_id: uuid.UUID | None,
    user_id: uuid.UUID,
) -> WebmailSignatureRead | None:
    # Precedência: 1) assinatura do membro na conta, 2) assinatura padrão da conta, 3) assinatura pessoal global do usuário
    candidates: list[Callable[[WebmailSignature], bool]] = []
    if account_id is not None:
        candidates.extend(
            [
                lambda s: s.account_id == account_id and s.user_id == user_id and s.is_default,
                lambda s: s.account_id == account_id and s.user_id == user_id,
                lambda s: s.account_id == account_id and s.user_id is None and s.is_default,
                lambda s: s.account_id == account_id and s.user_id is None,
            ]
        )
    candidates.extend(
        [
            lambda s: s.account_id is None and s.user_id == user_id and s.is_default,
            lambda s: s.account_id is None and s.user_id == user_id,
        ]
    )
    for pred in candidates:
        found = next((s for s in signatures if pred(s)), None)
        if found:
            return _serialize_signature(found)
    return None


async def _load_workspace_users_map(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> dict[uuid.UUID, tuple[User, WorkspaceMember]]:
    stmt = (
        select(User, WorkspaceMember)
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id)
    )
    rows = (await session.execute(stmt)).all()
    return {u.id: (u, wm) for u, wm in rows}


def _is_personal_account_owned_by_user(acc: WebmailAccount, user: User) -> bool:
    if acc.account_type != "personal":
        return False
    if acc.owner_user_id is not None:
        return acc.owner_user_id == user.id
    return acc.email_address.strip().lower() == user.email.strip().lower()


async def _load_accessible_accounts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    include_inactive: bool = False,
) -> list[tuple[WebmailAccount, bool, bool]]:
    stmt = (
        select(WebmailAccount)
        .where(WebmailAccount.workspace_id == workspace_id)
        .options(selectinload(WebmailAccount.members))
        .order_by(WebmailAccount.account_type.asc(), WebmailAccount.email_address.asc())
    )
    if not include_inactive:
        stmt = stmt.where(WebmailAccount.is_active.is_(True))
    accounts = list((await session.scalars(stmt)).all())

    is_admin = membership.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)
    can_write_role = membership.role != WorkspaceRole.VIEWER

    accessible: list[tuple[WebmailAccount, bool, bool]] = []
    for acc in accounts:
        if acc.account_type == "personal":
            if _is_personal_account_owned_by_user(acc, user):
                accessible.append((acc, can_write_role, True))
            continue

        member_entry = next((m for m in acc.members if m.user_id == user.id), None)
        if member_entry is not None:
            can_send = can_write_role and bool(member_entry.can_send)
            can_manage = is_admin or bool(member_entry.can_manage)
            accessible.append((acc, can_send, can_manage))
    return accessible


async def _assert_account_access(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    user: User,
    membership: WorkspaceMember,
    require_send: bool = False,
    require_manage: bool = False,
) -> WebmailAccount:
    account = await _resolve_account_by_ref(
        session,
        workspace_id,
        account_id,
        with_members=True,
    )
    if not account:
        raise NotFoundException(message="Caixa de e-mail não encontrada neste Workspace.")
    if not account.is_active and membership.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN):
        raise ForbiddenException(message="Esta caixa de e-mail está desativada.")

    is_admin = membership.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)
    can_write_role = membership.role != WorkspaceRole.VIEWER
    member_entry = next((m for m in account.members if m.user_id == user.id), None)

    if account.account_type == "personal":
        is_owner_personal = _is_personal_account_owned_by_user(account, user)
        has_read = is_owner_personal
        can_send = is_owner_personal and can_write_role
        can_manage = is_owner_personal
    else:
        has_read = member_entry is not None
        can_send = member_entry is not None and can_write_role and bool(member_entry.can_send)
        can_manage = member_entry is not None and (is_admin or bool(member_entry.can_manage))

    if not has_read:
        raise ForbiddenException(message="Você não possui acesso a esta caixa de e-mail.")

    if require_send and not can_send:
        raise ForbiddenException(message="Você possui permissão apenas de leitura nesta caixa de e-mail.")
    if require_manage and not can_manage:
        raise ForbiddenException(message="Permissão de gerenciamento exigida para esta operação.")
    return account


async def _resolve_pessoas_by_emails(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    emails: set[str],
) -> dict[str, tuple[uuid.UUID, str, str]]:
    if not emails or PessoasPerson is None:
        return {}
    lowered = [e.strip().lower() for e in emails if e.strip()]
    if not lowered:
        return {}
    stmt = select(
        PessoasPerson.id,
        PessoasPerson.name,
        PessoasPerson.slug,
        PessoasPerson.ct_main_email,
    ).where(
        PessoasPerson.workspace_id == workspace_id,
        PessoasPerson.is_trashed.is_(False),
        func.lower(PessoasPerson.ct_main_email).in_(lowered),
    )
    rows = (await session.execute(stmt)).all()
    return {
        str(email_val).strip().lower(): (pid, str(pname), str(pslug or ""))
        for pid, pname, pslug, email_val in rows
        if email_val
    }


def _build_account_summary(
    acc: WebmailAccount,
    can_send: bool,
    can_manage: bool,
    signatures: list[WebmailSignature],
    user_id: uuid.UUID,
    users_map: dict[uuid.UUID, tuple[User, WorkspaceMember]],
    unread_count: int = 0,
    session_state: str | None = None,
) -> WebmailAccountSummary:
    member_infos: list[WebmailAccountMemberInfo] = []
    for m in acc.members:
        u_pair = users_map.get(m.user_id)
        if not u_pair:
            continue
        u_obj, _ = u_pair
        member_infos.append(
            WebmailAccountMemberInfo(
                user_id=m.user_id,
                full_name=u_obj.full_name or u_obj.email,
                email=u_obj.email,
                can_send=m.can_send,
                can_manage=m.can_manage,
            )
        )
    return WebmailAccountSummary(
        id=acc.id,
        workspace_id=acc.workspace_id,
        domain_id=acc.domain_id,
        email_address=acc.email_address,
        slug=acc.slug,
        display_name=acc.display_name,
        stalwart_account_id=acc.stalwart_account_id,
        account_type="personal" if acc.account_type == "personal" else "shared",
        owner_user_id=acc.owner_user_id,
        person_id=acc.person_id,
        aliases=list(acc.aliases_json or []),
        quota_bytes=int(acc.quota_bytes or 0),
        used_quota_bytes=int(acc.used_quota_bytes or 0),
        is_active=acc.is_active,
        can_send=can_send,
        can_manage=can_manage,
        unread_count=unread_count,
        session_state=session_state,
        effective_signature=_resolve_effective_signature(signatures, acc.id, user_id),
        members=member_infos,
    )


async def list_accessible_accounts_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    with_live_unread: bool = False,
) -> list[WebmailAccountSummary]:
    accessible = await _load_accessible_accounts(session, workspace_id, user, membership)
    if not accessible:
        return []
    sigs = list(
        (
            await session.scalars(
                select(WebmailSignature).where(WebmailSignature.workspace_id == workspace_id)
            )
        ).all()
    )
    users_map = await _load_workspace_users_map(session, workspace_id)

    unread_by_acc: dict[uuid.UUID, int] = {}
    state_by_acc: dict[uuid.UUID, str] = {}
    if with_live_unread:
        client = get_stalwart_client()

        async def _probe(acc: WebmailAccount) -> tuple[uuid.UUID, int, str]:
            try:
                sess = await client.get_session(acc.email_address)
                mboxes = await client.list_mailboxes(acc.email_address, acc.stalwart_account_id)
                inbox = next((m for m in mboxes if m.get("role") == "inbox"), None)
                unread = int((inbox or {}).get("unreadEmails") or 0)
                return acc.id, unread, sess.get("state") or ""
            except Exception as exc:
                logger.warning(f"[Webmail] Falha ao consultar estado da caixa {acc.email_address}: {exc}")
                return acc.id, 0, ""

        results = await asyncio.gather(*(_probe(acc) for acc, _, _ in accessible))
        for aid, unread, st in results:
            unread_by_acc[aid] = unread
            state_by_acc[aid] = st

    return [
        _build_account_summary(
            acc=acc,
            can_send=can_send,
            can_manage=can_manage,
            signatures=sigs,
            user_id=user.id,
            users_map=users_map,
            unread_count=unread_by_acc.get(acc.id, 0),
            session_state=state_by_acc.get(acc.id),
        )
        for acc, can_send, can_manage in accessible
    ]


_SYSTEM_MAILBOX_ROLES = frozenset(
    {"inbox", "sent", "drafts", "trash", "junk", "archive", "all", "important"}
)


def _normalize_smtp_security(val: str | None) -> Any:
    clean = (val or "starttls").strip().lower()
    if clean in ("starttls", "ssl", "none"):
        return clean
    return "starttls"


async def _load_user_allowed_from_emails_and_preset(
    session: AsyncSession,
    user: User,
) -> tuple[list[str], WebmailLocalSmtpPreset | None]:
    user_email = user.email.strip().lower()
    allowed: list[str] = [user_email]
    seen = {user_email}

    personal_accounts = (
        await session.scalars(
            select(WebmailAccount)
            .where(
                WebmailAccount.is_active == True,  # noqa: E712
                WebmailAccount.account_type == "personal",
                or_(
                    WebmailAccount.owner_user_id == user.id,
                    func.lower(WebmailAccount.email_address) == user_email,
                ),
            )
            .order_by(WebmailAccount.created_at.asc())
        )
    ).all()

    for acc in personal_accounts:
        addr = acc.email_address.strip().lower()
        if addr and addr not in seen:
            allowed.append(addr)
            seen.add(addr)
        for alias in acc.aliases_json or []:
            clean_alias = str(alias or "").strip().lower()
            if clean_alias and "@" in clean_alias and clean_alias not in seen:
                allowed.append(clean_alias)
                seen.add(clean_alias)

    preset: WebmailLocalSmtpPreset | None = None
    if personal_accounts:
        primary = personal_accounts[0]
        primary_email = primary.email_address.strip().lower()
        domain = primary_email.split("@", 1)[1] if "@" in primary_email else ""
        host = settings.STALWART_SMTP_HOST.strip() or (f"mail.{domain}" if domain else "")
        if host and primary_email:
            preset = WebmailLocalSmtpPreset(
                from_email=primary_email,
                smtp_host=host,
                smtp_port=int(settings.STALWART_SMTP_PORT or 465),
                security=_normalize_smtp_security(settings.STALWART_SMTP_SECURITY or "ssl"),
                smtp_username=primary_email,
            )
    return allowed, preset


def _resolve_effective_from_email(
    requested_from: str | None,
    cfg: WebmailUserSmtpConfig | None,
    user: User,
    allowed_from_emails: list[str],
) -> str:
    allowed_set = {item.strip().lower() for item in allowed_from_emails if item.strip()}
    user_email = user.email.strip().lower()
    allowed_set.add(user_email)

    if requested_from is not None and requested_from.strip():
        candidate = requested_from.strip().lower()
        if candidate not in allowed_set:
            raise ForbiddenException(
                message="Endereço remetente não autorizado. Utilize seu e-mail de usuário ou uma conta pessoal vinculada."
            )
        return candidate

    saved_from = (cfg.from_email or "").strip().lower() if cfg and cfg.from_email else ""
    if saved_from and saved_from in allowed_set:
        return saved_from
    return user_email


def _build_personal_smtp_summary(
    cfg: WebmailUserSmtpConfig | None,
    user: User,
    allowed_from_emails: list[str] | None = None,
) -> WebmailPersonalSmtpSummary:
    allowed = allowed_from_emails or [user.email.strip().lower()]
    from_email = _resolve_effective_from_email(None, cfg, user, allowed)
    if not cfg:
        return WebmailPersonalSmtpSummary(
            is_configured=False,
            is_enabled=False,
            from_email=from_email,
            allowed_from_emails=allowed,
            from_name=user.full_name,
        )
    has_pw = bool(cfg.smtp_password_encrypted and cfg.smtp_password_encrypted.strip())
    return WebmailPersonalSmtpSummary(
        is_configured=bool(cfg.smtp_host.strip() and cfg.smtp_username.strip() and has_pw),
        is_enabled=bool(cfg.is_enabled),
        from_email=from_email,
        allowed_from_emails=allowed,
        from_name=cfg.from_name,
        smtp_host=cfg.smtp_host,
        smtp_port=int(cfg.smtp_port or 587),
        security=_normalize_smtp_security(cfg.security),
        smtp_username=cfg.smtp_username,
        last_tested_at=cfg.last_tested_at,
        last_test_status=cfg.last_test_status,
        last_test_error=cfg.last_test_error,
    )


def _serialize_smtp_read(
    cfg: WebmailUserSmtpConfig | None,
    user: User,
    allowed_from_emails: list[str] | None = None,
    local_smtp_preset: WebmailLocalSmtpPreset | None = None,
) -> WebmailUserSmtpConfigRead:
    allowed = allowed_from_emails or [user.email.strip().lower()]
    from_email = _resolve_effective_from_email(None, cfg, user, allowed)
    if not cfg:
        return WebmailUserSmtpConfigRead(
            is_configured=False,
            is_enabled=True,
            from_email=from_email,
            allowed_from_emails=allowed,
            local_smtp_preset=local_smtp_preset,
            from_name=user.full_name,
            smtp_host="",
            smtp_port=587,
            security="starttls",
            smtp_username="",
            has_password=False,
        )
    has_pw = bool(cfg.smtp_password_encrypted and cfg.smtp_password_encrypted.strip())
    return WebmailUserSmtpConfigRead(
        is_configured=bool(cfg.smtp_host.strip() and cfg.smtp_username.strip() and has_pw),
        is_enabled=bool(cfg.is_enabled),
        from_email=from_email,
        allowed_from_emails=allowed,
        local_smtp_preset=local_smtp_preset,
        from_name=cfg.from_name,
        smtp_host=cfg.smtp_host,
        smtp_port=int(cfg.smtp_port or 587),
        security=_normalize_smtp_security(cfg.security),
        smtp_username=cfg.smtp_username,
        has_password=has_pw,
        last_tested_at=cfg.last_tested_at,
        last_test_status=cfg.last_test_status,
        last_test_error=cfg.last_test_error,
    )


async def get_webmail_state(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
) -> WebmailStateResponse:
    stalwart_ready = bool(settings.STALWART_ADMIN_USER and settings.STALWART_ADMIN_PASSWORD)
    accounts = await list_accessible_accounts_summary(
        session, workspace_id, user, membership, with_live_unread=stalwart_ready
    )
    personal_accounts = [a for a in accounts if a.account_type == "personal"]
    shared_accounts = [a for a in accounts if a.account_type == "shared"]

    cfg = (
        await session.scalars(
            select(WebmailUserSmtpConfig).where(WebmailUserSmtpConfig.user_id == user.id)
        )
    ).first()
    allowed_from_emails, _ = await _load_user_allowed_from_emails_and_preset(session, user)
    personal_smtp = _build_personal_smtp_summary(cfg, user, allowed_from_emails)

    personal_unread = sum(a.unread_count for a in personal_accounts)
    shared_unread = sum(a.unread_count for a in shared_accounts)
    total_unread = personal_unread + shared_unread
    folder_unreads: dict[str, int] = {"inbox": personal_unread, "drafts": 0, "spam": 0}
    custom_mailboxes: list[WebmailMailboxItem] = []

    if stalwart_ready and personal_accounts:
        client = get_stalwart_client()

        async def _load_personal_mboxes(
            acc_sum: WebmailAccountSummary,
        ) -> tuple[WebmailAccountSummary, list[dict[str, Any]]]:
            try:
                mboxes = await client.list_mailboxes(
                    acc_sum.email_address, acc_sum.stalwart_account_id
                )
                return acc_sum, mboxes
            except Exception as exc:
                logger.warning(f"[Webmail] Falha ao ler pastas pessoais {acc_sum.email_address}: {exc}")
                return acc_sum, []

        results = await asyncio.gather(*(_load_personal_mboxes(a) for a in personal_accounts))
        for acc_sum, raw_mboxes in results:
            slug_map = _build_mailbox_slug_map(raw_mboxes)
            for mb in raw_mboxes:
                role = str(mb.get("role") or "").lower() or None
                if role == "drafts":
                    folder_unreads["drafts"] += int(
                        mb.get("totalEmails") or mb.get("unreadEmails") or 0
                    )
                elif role == "junk":
                    folder_unreads["spam"] += int(mb.get("unreadEmails") or 0)
                if not role or role not in _SYSTEM_MAILBOX_ROLES:
                    mb_id = str(mb.get("id") or "")
                    mb_name = str(mb.get("name") or "")
                    mb_slug = slug_map.get(mb_id) or slugify_kebab(
                        mb_name, max_length=120, fallback="pasta"
                    )
                    custom_mailboxes.append(
                        WebmailMailboxItem(
                            id=mb_id,
                            slug=mb_slug,
                            account_id=acc_sum.id,
                            account_slug=acc_sum.slug,
                            account_email=acc_sum.email_address,
                            name=mb_name,
                            role=role,
                            parent_id=str(mb["parentId"]) if mb.get("parentId") else None,
                            total_emails=int(mb.get("totalEmails") or 0),
                            unread_emails=int(mb.get("unreadEmails") or 0),
                            total_threads=int(mb.get("totalThreads") or 0),
                            unread_threads=int(mb.get("unreadThreads") or 0),
                            is_system=False,
                        )
                    )

    return WebmailStateResponse(
        configured=bool(
            (stalwart_ready and len(accounts) > 0)
            or (personal_smtp.is_configured and personal_smtp.is_enabled)
        ),
        total_unread=total_unread,
        personal_unread=personal_unread,
        shared_unread=shared_unread,
        folder_unreads=folder_unreads,
        personal_accounts=personal_accounts,
        shared_accounts=shared_accounts,
        accounts=accounts,
        custom_mailboxes=custom_mailboxes,
        personal_smtp=personal_smtp,
    )


async def get_user_smtp_config(session: AsyncSession, user: User) -> WebmailUserSmtpConfigRead:
    cfg = (
        await session.scalars(
            select(WebmailUserSmtpConfig).where(WebmailUserSmtpConfig.user_id == user.id)
        )
    ).first()
    allowed_from_emails, local_preset = await _load_user_allowed_from_emails_and_preset(session, user)
    return _serialize_smtp_read(cfg, user, allowed_from_emails, local_preset)


async def upsert_user_smtp_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    payload: WebmailUserSmtpConfigUpsert,
) -> WebmailUserSmtpConfigRead:
    cfg = (
        await session.scalars(
            select(WebmailUserSmtpConfig).where(WebmailUserSmtpConfig.user_id == user.id)
        )
    ).first()
    allowed_from_emails, local_preset = await _load_user_allowed_from_emails_and_preset(session, user)
    resolved_from = _resolve_effective_from_email(
        payload.from_email,
        cfg,
        user,
        allowed_from_emails,
    )

    plain_pw = (payload.smtp_password or "").strip()
    encrypted_pw = cfg.smtp_password_encrypted if cfg else None
    if plain_pw:
        encrypted_pw = encrypt_smtp_password(plain_pw)
    elif not encrypted_pw:
        raise AppException(
            message="Informe a senha SMTP ao configurar o envio pessoal pela primeira vez.",
            status_code=400,
        )

    if cfg is None:
        cfg = WebmailUserSmtpConfig(
            user_id=user.id,
            from_email=resolved_from,
            from_name=(payload.from_name or "").strip() or None,
            smtp_host=payload.smtp_host.strip(),
            smtp_port=int(payload.smtp_port),
            security=_normalize_smtp_security(payload.security),
            smtp_username=payload.smtp_username.strip(),
            smtp_password_encrypted=encrypted_pw,
            is_enabled=bool(payload.is_enabled),
        )
        session.add(cfg)
    else:
        cfg.from_email = resolved_from
        cfg.from_name = (payload.from_name or "").strip() or None
        cfg.smtp_host = payload.smtp_host.strip()
        cfg.smtp_port = int(payload.smtp_port)
        cfg.security = _normalize_smtp_security(payload.security)
        cfg.smtp_username = payload.smtp_username.strip()
        cfg.smtp_password_encrypted = encrypted_pw
        cfg.is_enabled = bool(payload.is_enabled)

    await session.commit()
    await session.refresh(cfg)
    await log_audit_event(
        action="webmail.smtp_config.updated",
        resource_type="webmail_smtp",
        resource_id=str(cfg.id),
        workspace_id=workspace_id,
        user_id=user.id,
        user_email=user.email,
    )
    return _serialize_smtp_read(cfg, user, allowed_from_emails, local_preset)


async def delete_user_smtp_config(session: AsyncSession, user: User) -> None:
    cfg = (
        await session.scalars(
            select(WebmailUserSmtpConfig).where(WebmailUserSmtpConfig.user_id == user.id)
        )
    ).first()
    if cfg:
        await session.delete(cfg)
        await session.commit()


async def test_user_smtp_config(
    session: AsyncSession,
    user: User,
    payload: WebmailUserSmtpTestRequest,
) -> WebmailUserSmtpTestResponse:
    cfg = (
        await session.scalars(
            select(WebmailUserSmtpConfig).where(WebmailUserSmtpConfig.user_id == user.id)
        )
    ).first()
    host = (payload.smtp_host or (cfg.smtp_host if cfg else "") or "").strip()
    port = int(payload.smtp_port or (cfg.smtp_port if cfg else 587) or 587)
    sec = _normalize_smtp_security(payload.security or (cfg.security if cfg else "starttls"))
    username = (payload.smtp_username or (cfg.smtp_username if cfg else "") or "").strip()
    password = (payload.smtp_password or "").strip()
    if not password and cfg and cfg.smtp_password_encrypted:
        password = decrypt_smtp_password(cfg.smtp_password_encrypted) or ""

    if not host or not username or not password:
        raise AppException(
            message="Informe host, usuário e senha SMTP antes de testar a conexão.",
            status_code=400,
        )

    allowed_from_emails, _ = await _load_user_allowed_from_emails_and_preset(session, user)
    from_email = _resolve_effective_from_email(
        payload.from_email,
        cfg,
        user,
        allowed_from_emails,
    )
    from_name = (payload.from_name or (cfg.from_name if cfg else None) or user.full_name or from_email).strip()
    tested_at = datetime.now(UTC)

    try:
        res = await test_smtp_connection(
            host=host,
            port=port,
            security=sec,
            username=username,
            password=password,
            from_email=from_email,
            from_name=from_name,
            send_test_email=bool(payload.send_test_email),
        )
    except AppException as exc:
        if cfg:
            cfg.last_tested_at = tested_at
            cfg.last_test_status = "error"
            cfg.last_test_error = exc.message
            await session.commit()
        raise

    if cfg:
        cfg.last_tested_at = tested_at
        cfg.last_test_status = "success"
        cfg.last_test_error = None
        await session.commit()

    return WebmailUserSmtpTestResponse(
        ok=True,
        status="success",
        message=res["message"],
        tested_at=tested_at,
    )


async def list_mailboxes_for_view(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    account_id: str | None = None,
) -> list[WebmailMailboxItem]:
    accessible = await _load_accessible_accounts(session, workspace_id, user, membership)
    if account_id and account_id != "all":
        accessible = _match_accessible_account(accessible, account_id)
        if not accessible:
            raise ForbiddenException(message="Caixa de e-mail não acessível.")
    if not accessible:
        return []

    client = get_stalwart_client()

    async def _fetch(acc: WebmailAccount) -> tuple[WebmailAccount, list[dict[str, Any]]]:
        mboxes = await client.list_mailboxes(acc.email_address, acc.stalwart_account_id)
        return acc, mboxes

    fetched = await asyncio.gather(*(_fetch(acc) for acc, _, _ in accessible), return_exceptions=True)

    system_roles = {"inbox", "sent", "drafts", "archive", "junk", "trash"}
    items: list[WebmailMailboxItem] = []
    for entry in fetched:
        if isinstance(entry, BaseException):
            logger.warning(f"[Webmail] Falha ao listar pastas: {entry}")
            continue
        acc, mboxes = entry
        slug_map = _build_mailbox_slug_map(mboxes)
        for mb in mboxes:
            role = mb.get("role")
            mb_id = str(mb.get("id") or "")
            mb_name = str(mb.get("name") or "")
            mb_slug = slug_map.get(mb_id) or slugify_kebab(
                str(role or mb_name), max_length=120, fallback="pasta"
            )
            items.append(
                WebmailMailboxItem(
                    id=mb_id,
                    slug=mb_slug,
                    account_id=acc.id,
                    account_slug=acc.slug,
                    account_email=acc.email_address,
                    name=mb_name,
                    role=str(role) if role else None,
                    parent_id=str(mb["parentId"]) if mb.get("parentId") else None,
                    total_emails=int(mb.get("totalEmails") or 0),
                    unread_emails=int(mb.get("unreadEmails") or 0),
                    total_threads=int(mb.get("totalThreads") or 0),
                    unread_threads=int(mb.get("unreadThreads") or 0),
                    is_system=bool(role and str(role).lower() in system_roles),
                )
            )
    return items


async def create_custom_mailbox(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailMailboxCreate,
) -> WebmailMailboxItem:
    acc = await _assert_account_access(
        session, workspace_id, payload.account_id, user, membership, require_send=True
    )
    client = get_stalwart_client()
    created = await client.create_mailbox(
        acc.email_address, acc.stalwart_account_id, payload.name, payload.parent_id
    )
    created_id = str(created.get("id") or "")
    raw_mboxes = await client.list_mailboxes(acc.email_address, acc.stalwart_account_id)
    if created_id and not any(str(m.get("id") or "") == created_id for m in raw_mboxes):
        raw_mboxes = [*raw_mboxes, created]
    slug_map = _build_mailbox_slug_map(raw_mboxes)
    mb_name = str(created.get("name") or payload.name)
    mb_slug = slug_map.get(created_id) or slugify_kebab(mb_name, max_length=120, fallback="pasta")
    return WebmailMailboxItem(
        id=created_id,
        slug=mb_slug,
        account_id=acc.id,
        account_slug=acc.slug,
        account_email=acc.email_address,
        name=mb_name,
        role=None,
        parent_id=payload.parent_id,
        is_system=False,
    )


async def rename_custom_mailbox(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    mailbox_id: str,
    name: str,
    user: User,
    membership: WorkspaceMember,
) -> None:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_send=True
    )
    client = get_stalwart_client()
    resolved_mailbox_id = await _resolve_mailbox_id_by_ref(client, acc, mailbox_id)
    await client.rename_mailbox(acc.email_address, acc.stalwart_account_id, resolved_mailbox_id, name)


async def delete_custom_mailbox(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    mailbox_id: str,
    user: User,
    membership: WorkspaceMember,
) -> None:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_send=True
    )
    client = get_stalwart_client()
    resolved_mailbox_id = await _resolve_mailbox_id_by_ref(client, acc, mailbox_id)
    await client.delete_mailbox(acc.email_address, acc.stalwart_account_id, resolved_mailbox_id)


def _build_jmap_filter_for_folder(
    mailboxes: list[dict[str, Any]],
    folder: str,
    q: str | None,
    unread_only: bool,
    has_attachment: bool,
) -> dict[str, Any] | None:
    role_map = {str(mb.get("role")).lower(): str(mb.get("id")) for mb in mailboxes if mb.get("role")}
    conditions: list[dict[str, Any]] = []

    clean_folder = (folder or "inbox").strip()
    low_folder = clean_folder.lower()
    if low_folder == "starred":
        conditions.append({"hasKeyword": "$flagged"})
        for excl_role in ("trash", "junk"):
            if excl_role in role_map:
                conditions.append({"notInMailbox": role_map[excl_role]})
    elif low_folder.startswith("custom:"):
        target_ref = clean_folder.split(":", 1)[1].strip()
        if not target_ref:
            return None
        resolved_id = next(
            (str(mb.get("id")) for mb in mailboxes if str(mb.get("id") or "") == target_ref),
            None,
        )
        if resolved_id is None:
            slug_map = _build_mailbox_slug_map(mailboxes)
            low_ref = target_ref.lower()
            resolved_id = next(
                (mb_id for mb_id, mb_slug in slug_map.items() if mb_slug.lower() == low_ref),
                None,
            )
        conditions.append({"inMailbox": resolved_id or target_ref})
    elif low_folder in ("inbox", "sent", "drafts", "archive", "spam", "junk", "trash"):
        mapped_role = "junk" if low_folder == "spam" else low_folder
        role_target_id = role_map.get(mapped_role)
        if not role_target_id:
            return None
        conditions.append({"inMailbox": role_target_id})
    else:
        conditions.append({"inMailbox": clean_folder})

    if unread_only:
        conditions.append({"notKeyword": "$seen"})
    if has_attachment:
        conditions.append({"hasAttachment": True})
    if q and q.strip():
        conditions.append({"text": q.strip()})

    if not conditions:
        return {}
    if len(conditions) == 1:
        return conditions[0]
    return {"operator": "AND", "conditions": conditions}


async def _collect_and_build_thread_list(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    accessible: list[tuple[WebmailAccount, bool, bool]],
    query_fn: Callable[[WebmailAccount, list[dict[str, Any]]], dict[str, Any] | None],
    *,
    limit: int,
    offset: int,
) -> WebmailThreadListResponse:
    if not accessible:
        return WebmailThreadListResponse(items=[], total=0, has_more=False)

    client = get_stalwart_client()
    per_account_limit = min(limit + offset, 150) if len(accessible) > 1 else limit
    per_account_pos = 0 if len(accessible) > 1 else offset

    async def _query_one(
        acc: WebmailAccount,
    ) -> tuple[WebmailAccount, int, list[dict[str, Any]], dict[str, int], dict[str, str]]:
        mboxes = await client.list_mailboxes(acc.email_address, acc.stalwart_account_id)
        role_by_id = {
            str(mb.get("id") or ""): str(mb.get("role") or "").lower()
            for mb in mboxes
            if mb.get("id") and mb.get("role")
        }
        flt = query_fn(acc, mboxes)
        if flt is None:
            return acc, 0, [], {}, role_by_id
        res = await client.query_threads(
            acc.email_address,
            acc.stalwart_account_id,
            flt,
            limit=per_account_limit,
            position=per_account_pos,
        )
        return acc, int(res["total"]), list(res["emails"]), dict(res["thread_counts"]), role_by_id

    results = await asyncio.gather(*(_query_one(acc) for acc, _, _ in accessible), return_exceptions=True)

    total_all = 0
    raw_summaries: list[tuple[WebmailAccount, dict[str, Any], int, dict[str, str]]] = []
    first_app_err: AppException | None = None
    success_count = 0

    for item in results:
        if isinstance(item, BaseException):
            if isinstance(item, AppException) and first_app_err is None:
                first_app_err = item
            logger.warning(f"[Webmail] Falha ao consultar threads: {item}")
            continue
        success_count += 1
        acc, acc_total, emails, thread_counts, role_by_id = item
        total_all += acc_total
        for em in emails:
            tid = str(em.get("threadId") or em.get("id") or "")
            raw_summaries.append((acc, em, thread_counts.get(tid, 1), role_by_id))

    if success_count == 0 and first_app_err is not None:
        raise first_app_err

    raw_summaries.sort(
        key=lambda row: _parse_iso_dt(row[1].get("receivedAt") or row[1].get("sentAt"))
        or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    sliced = raw_summaries[offset : offset + limit] if len(accessible) > 1 else raw_summaries

    sender_emails: set[str] = set()
    for _, em, _, _ in sliced:
        for addr in _parse_addresses(em.get("from")):
            sender_emails.add(addr.email.lower())
    pessoas_map = await _resolve_pessoas_by_emails(session, workspace_id, sender_emails)

    summaries: list[WebmailThreadSummary] = []
    for acc, em, msg_count, role_by_id in sliced:
        from_list = _parse_addresses(em.get("from"))
        to_list = _parse_addresses(em.get("to"))
        keywords = em.get("keywords") or {}
        primary_sender = from_list[0].email.lower() if from_list else ""
        person_match = pessoas_map.get(primary_sender)
        mb_ids = list((em.get("mailboxIds") or {}).keys())
        folder_roles = list(dict.fromkeys(role_by_id[mid] for mid in mb_ids if role_by_id.get(mid)))
        summaries.append(
            WebmailThreadSummary(
                thread_id=str(em.get("threadId") or em.get("id") or ""),
                latest_email_id=str(em.get("id") or ""),
                account_id=acc.id,
                account_email=acc.email_address,
                account_display_name=acc.display_name,
                subject=str(em.get("subject") or "(Sem assunto)"),
                preview=str(em.get("preview") or ""),
                from_addresses=from_list,
                to_addresses=to_list,
                received_at=_parse_iso_dt(em.get("receivedAt")),
                sent_at=_parse_iso_dt(em.get("sentAt")),
                is_unread=not bool(keywords.get("$seen")),
                is_starred=bool(keywords.get("$flagged")),
                has_attachment=bool(em.get("hasAttachment")),
                message_count=msg_count,
                mailbox_ids=mb_ids,
                folder_roles=folder_roles,
                sender_person_id=person_match[0] if person_match else None,
                sender_person_name=person_match[1] if person_match else None,
                sender_person_slug=(person_match[2] or None) if person_match else None,
            )
        )

    return WebmailThreadListResponse(
        items=summaries,
        total=total_all,
        has_more=(offset + len(summaries)) < total_all,
    )


async def list_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    account_id: str = "all",
    scope: WebmailThreadScope = "personal",
    folder: str = "inbox",
    q: str | None = None,
    unread_only: bool = False,
    has_attachment: bool = False,
    limit: int = 35,
    offset: int = 0,
) -> WebmailThreadListResponse:
    accessible = await _load_accessible_accounts(session, workspace_id, user, membership)
    if account_id and account_id != "all":
        accessible = _match_accessible_account(accessible, account_id)
        if not accessible:
            raise ForbiddenException(message="Você não possui acesso à caixa de e-mail informada.")
    else:
        if scope == "personal":
            accessible = [pair for pair in accessible if pair[0].account_type == "personal"]
        elif scope == "shared":
            accessible = [pair for pair in accessible if pair[0].account_type == "shared"]

    return await _collect_and_build_thread_list(
        session,
        workspace_id,
        accessible,
        lambda _acc, mboxes: _build_jmap_filter_for_folder(mboxes, folder, q, unread_only, has_attachment),
        limit=limit,
        offset=offset,
    )


_SAFE_INLINE_IMAGE_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/gif",
        "image/webp",
        "image/bmp",
        "image/x-icon",
        "image/vnd.microsoft.icon",
        "image/avif",
    }
)
_MAX_INLINE_IMAGE_BYTES = 2 * 1024 * 1024
_MAX_INLINE_TOTAL_BYTES = 8 * 1024 * 1024
_CID_ATTR_RE = re.compile(r"""(\bsrc\s*=\s*)(["'])cid:([^"']+)\2""", re.IGNORECASE)
_CID_CSS_URL_RE = re.compile(r"""url\(\s*(["']?)cid:([^"')]+)\1\s*\)""", re.IGNORECASE)


def _normalize_mime_type(raw: str | None) -> str:
    return (raw or "").split(";", 1)[0].strip().lower()


def _normalize_cid(raw: str | None) -> str:
    if not raw:
        return ""
    unquoted = urllib.parse.unquote(html.unescape(raw))
    return unquoted.strip().lstrip("<").rstrip(">").strip().lower()


def _extract_referenced_cids(safe_html: str) -> set[str]:
    if not safe_html:
        return set()
    refs: set[str] = set()
    for match in _CID_ATTR_RE.finditer(safe_html):
        cid = _normalize_cid(match.group(3))
        if cid:
            refs.add(cid)
    for match in _CID_CSS_URL_RE.finditer(safe_html):
        cid = _normalize_cid(match.group(2))
        if cid:
            refs.add(cid)
    return refs


def _collect_inline_body_structure_parts(
    em: dict[str, Any],
    known_blob_ids: set[str],
) -> list[dict[str, Any]]:
    body_part_ids = {
        str(part.get("partId"))
        for key in ("htmlBody", "textBody")
        for part in (em.get(key) or [])
        if isinstance(part, dict) and part.get("partId")
    }
    found: list[dict[str, Any]] = []
    seen_blobs = set(known_blob_ids)

    def _walk(node: Any) -> None:
        if not isinstance(node, dict):
            return
        blob_id = str(node.get("blobId") or "")
        part_id = str(node.get("partId") or "")
        if blob_id and blob_id not in seen_blobs and (not part_id or part_id not in body_part_ids):
            has_cid = bool(_normalize_cid(str(node.get("cid") or "")))
            disp = str(node.get("disposition") or "").strip().lower()
            mime = _normalize_mime_type(str(node.get("type") or ""))
            if has_cid or (disp == "inline" and mime.startswith("image/")):
                seen_blobs.add(blob_id)
                found.append(node)
        for child in node.get("subParts") or []:
            _walk(child)

    _walk(em.get("bodyStructure"))
    return found


def _rewrite_html_cids(safe_html: str, cid_to_data_uri: dict[str, str]) -> str:
    if not safe_html or not cid_to_data_uri:
        return safe_html

    def _replace_attr(match: re.Match[str]) -> str:
        norm = _normalize_cid(match.group(3))
        uri = cid_to_data_uri.get(norm)
        if not uri:
            return match.group(0)
        return f'{match.group(1)}"{uri}"'

    def _replace_css(match: re.Match[str]) -> str:
        norm = _normalize_cid(match.group(2))
        uri = cid_to_data_uri.get(norm)
        if not uri:
            return match.group(0)
        return f'url("{uri}")'

    rewritten = _CID_ATTR_RE.sub(_replace_attr, safe_html)
    return _CID_CSS_URL_RE.sub(_replace_css, rewritten)


def _append_inline_images_html(
    safe_html: str,
    plain_text: str,
    images: list[tuple[str, str]],
) -> str:
    base_html = safe_html
    if not base_html.strip() and plain_text.strip():
        escaped_text = html.escape(plain_text)
        base_html = (
            f'<pre style="white-space:pre-wrap;font-family:inherit;margin:0">{escaped_text}</pre>'
        )
    img_tags = "".join(
        f'<img src="{data_uri}" alt="{html.escape(name or "imagem", quote=True)}" '
        'style="display:block;max-width:100%;height:auto;margin-top:8px" />'
        for data_uri, name in images
    )
    return f'{base_html}<div class="sf-inline-images" style="margin-top:12px">{img_tags}</div>'


def _extract_body_and_attachments(
    em: dict[str, Any],
) -> tuple[str, str, list[WebmailAttachmentItem], list[str]]:
    body_values = em.get("bodyValues") or {}
    html_parts: list[str] = []
    text_parts: list[str] = []

    for part in em.get("htmlBody") or []:
        if not isinstance(part, dict):
            continue
        pid = str(part.get("partId") or "")
        val = (body_values.get(pid) or {}).get("value")
        if isinstance(val, str) and val:
            html_parts.append(val)

    for part in em.get("textBody") or []:
        if not isinstance(part, dict):
            continue
        pid = str(part.get("partId") or "")
        val = (body_values.get(pid) or {}).get("value")
        if isinstance(val, str) and val:
            text_parts.append(val)

    raw_html = "\n".join(html_parts)
    safe_html = sanitize_email_html(raw_html) if raw_html else ""
    plain_text = "\n".join(text_parts).strip() or html_to_plain_text(safe_html)

    attachments: list[WebmailAttachmentItem] = []
    dispositions: list[str] = []
    for att in em.get("attachments") or []:
        if not isinstance(att, dict):
            continue
        blob_id = str(att.get("blobId") or "")
        if not blob_id:
            continue
        disp = str(att.get("disposition") or "attachment").strip().lower()
        cid = str(att.get("cid")) if att.get("cid") else None
        attachments.append(
            WebmailAttachmentItem(
                blob_id=blob_id,
                part_id=str(att.get("partId")) if att.get("partId") else None,
                name=str(att.get("name") or "anexo"),
                content_type=str(att.get("type") or "application/octet-stream"),
                size=int(att.get("size") or 0),
                cid=cid,
                is_inline=False,
            )
        )
        dispositions.append(disp)
    return safe_html, plain_text, attachments, dispositions


async def _resolve_inline_images_for_message(
    client: StalwartClient,
    acc: WebmailAccount,
    em: dict[str, Any],
    safe_html: str,
    plain_text: str,
    attachments: list[WebmailAttachmentItem],
    dispositions: list[str],
) -> tuple[str, list[WebmailAttachmentItem]]:
    referenced_cids = _extract_referenced_cids(safe_html)
    known_blob_ids = {att.blob_id for att in attachments if att.blob_id}
    extra_parts = _collect_inline_body_structure_parts(em, known_blob_ids)

    candidates: list[tuple[int | None, str, str, str, int, str, str]] = []
    planned_total = 0

    for idx, att in enumerate(attachments):
        disp = dispositions[idx] if idx < len(dispositions) else "attachment"
        norm_cid = _normalize_cid(att.cid)
        mime = _normalize_mime_type(att.content_type)
        is_cid_match = bool(norm_cid and norm_cid in referenced_cids)
        is_unlinked_inline = disp == "inline" and not is_cid_match and mime in _SAFE_INLINE_IMAGE_TYPES
        if not (is_cid_match or is_unlinked_inline):
            continue
        if mime not in _SAFE_INLINE_IMAGE_TYPES:
            continue
        if att.size > _MAX_INLINE_IMAGE_BYTES or planned_total + max(att.size, 0) > _MAX_INLINE_TOTAL_BYTES:
            continue
        planned_total += max(att.size, 0)
        candidates.append((idx, att.blob_id, att.name, mime, att.size, norm_cid, "cid" if is_cid_match else "append"))

    for part in extra_parts:
        blob_id = str(part.get("blobId") or "")
        mime = _normalize_mime_type(str(part.get("type") or ""))
        size = int(part.get("size") or 0)
        name = str(part.get("name") or "imagem")
        norm_cid = _normalize_cid(str(part.get("cid") or ""))
        disp = str(part.get("disposition") or "attachment").strip().lower()
        is_cid_match = bool(norm_cid and norm_cid in referenced_cids)
        is_unlinked_inline = disp == "inline" and not is_cid_match and mime in _SAFE_INLINE_IMAGE_TYPES
        if not (is_cid_match or is_unlinked_inline) or mime not in _SAFE_INLINE_IMAGE_TYPES:
            continue
        if size > _MAX_INLINE_IMAGE_BYTES or planned_total + max(size, 0) > _MAX_INLINE_TOTAL_BYTES:
            continue
        planned_total += max(size, 0)
        candidates.append((None, blob_id, name, mime, size, norm_cid, "cid" if is_cid_match else "append"))

    if not candidates:
        return safe_html, attachments

    async def _download_one(
        cand: tuple[int | None, str, str, str, int, str, str],
    ) -> tuple[bytes, str]:
        _, blob_id, name, mime, _, _, _ = cand
        return await client.download_blob(acc.email_address, acc.stalwart_account_id, blob_id, name, mime)

    results = await asyncio.gather(*(_download_one(c) for c in candidates), return_exceptions=True)

    cid_to_data_uri: dict[str, str] = {}
    appended_inline_images: list[tuple[str, str]] = []
    embedded_att_indices: set[int] = set()
    used_bytes = 0

    for cand, res in zip(candidates, results, strict=True):
        if isinstance(res, BaseException):
            logger.warning(f"[Webmail] Falha ao baixar imagem inline blob={cand[1]}: {res}")
            continue
        raw_bytes, resolved_ct = res
        if not isinstance(raw_bytes, bytes) or not raw_bytes:
            continue
        if len(raw_bytes) > _MAX_INLINE_IMAGE_BYTES or used_bytes + len(raw_bytes) > _MAX_INLINE_TOTAL_BYTES:
            continue

        resolved_mime = _normalize_mime_type(resolved_ct)
        if resolved_mime == "image/svg+xml":
            continue
        final_mime = resolved_mime if resolved_mime in _SAFE_INLINE_IMAGE_TYPES else cand[3]
        if final_mime not in _SAFE_INLINE_IMAGE_TYPES:
            continue

        used_bytes += len(raw_bytes)
        data_uri = f"data:{final_mime};base64,{base64.b64encode(raw_bytes).decode('ascii')}"
        att_idx, _, name, _, _, norm_cid, mode = cand
        if mode == "cid" and norm_cid:
            cid_to_data_uri[norm_cid] = data_uri
        else:
            appended_inline_images.append((data_uri, name))
        if att_idx is not None:
            embedded_att_indices.add(att_idx)

    updated_html = _rewrite_html_cids(safe_html, cid_to_data_uri)
    if appended_inline_images:
        updated_html = _append_inline_images_html(updated_html, plain_text, appended_inline_images)

    if not embedded_att_indices:
        return updated_html, attachments

    updated_attachments = [
        att.model_copy(update={"is_inline": True}) if idx in embedded_att_indices else att
        for idx, att in enumerate(attachments)
    ]
    return updated_html, updated_attachments


async def get_thread_detail(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    thread_id: str,
    user: User,
    membership: WorkspaceMember,
) -> WebmailThreadDetailResponse:
    acc = await _assert_account_access(session, workspace_id, account_id, user, membership)
    client = get_stalwart_client()
    raw_messages = await client.get_thread_detail(acc.email_address, acc.stalwart_account_id, thread_id)
    raw_messages.sort(
        key=lambda m: _parse_iso_dt(m.get("receivedAt") or m.get("sentAt"))
        or datetime.min.replace(tzinfo=UTC)
    )

    sender_emails: set[str] = set()
    for em in raw_messages:
        for addr in _parse_addresses(em.get("from")):
            sender_emails.add(addr.email.lower())
    pessoas_map = await _resolve_pessoas_by_emails(session, workspace_id, sender_emails)

    messages: list[WebmailMessageDetail] = []
    for em in raw_messages:
        from_list = _parse_addresses(em.get("from"))
        keywords = em.get("keywords") or {}
        safe_html, plain_text, atts, dispositions = _extract_body_and_attachments(em)
        safe_html, atts = await _resolve_inline_images_for_message(
            client, acc, em, safe_html, plain_text, atts, dispositions
        )
        primary_sender = from_list[0].email.lower() if from_list else ""
        person_match = pessoas_map.get(primary_sender)
        messages.append(
            WebmailMessageDetail(
                id=str(em.get("id") or ""),
                thread_id=str(em.get("threadId") or thread_id),
                account_id=acc.id,
                account_email=acc.email_address,
                subject=str(em.get("subject") or "(Sem assunto)"),
                from_addresses=from_list,
                to_addresses=_parse_addresses(em.get("to")),
                cc_addresses=_parse_addresses(em.get("cc")),
                bcc_addresses=_parse_addresses(em.get("bcc")),
                reply_to_addresses=_parse_addresses(em.get("replyTo")),
                received_at=_parse_iso_dt(em.get("receivedAt")),
                sent_at=_parse_iso_dt(em.get("sentAt")),
                is_unread=not bool(keywords.get("$seen")),
                is_starred=bool(keywords.get("$flagged")),
                is_draft=bool(keywords.get("$draft")),
                mailbox_ids=list((em.get("mailboxIds") or {}).keys()),
                html_body=safe_html,
                text_body=plain_text,
                attachments=atts,
                message_id_header=list(em.get("messageId") or []),
                references=list(em.get("references") or []),
                sender_person_id=person_match[0] if person_match else None,
                sender_person_name=person_match[1] if person_match else None,
                sender_person_slug=(person_match[2] or None) if person_match else None,
            )
        )

    thread_subject = messages[-1].subject if messages else "(Sem assunto)"
    return WebmailThreadDetailResponse(
        thread_id=thread_id,
        account_id=acc.id,
        account_email=acc.email_address,
        subject=thread_subject,
        messages=messages,
    )


async def _resolve_or_create_role_mailbox(
    client: StalwartClient,
    acc: WebmailAccount,
    role: str,
) -> str:
    mboxes = await client.list_mailboxes(acc.email_address, acc.stalwart_account_id)
    found = next((m for m in mboxes if str(m.get("role") or "").lower() == role), None)
    if found:
        return str(found["id"])
    role_defaults = {
        "archive": "Archive",
        "inbox": "INBOX",
        "junk": "Junk Mail",
        "trash": "Deleted Items",
        "drafts": "Drafts",
        "sent": "Sent Items",
    }
    created = await client.create_mailbox(
        acc.email_address,
        acc.stalwart_account_id,
        role_defaults.get(role, role.title()),
        role=role,
    )
    return str(created["id"])


_SPAM_SENDER_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


def _normalize_spam_senders(senders: list[str]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for raw in senders:
        addr = str(raw or "").strip().lower()
        if addr.startswith("<") and addr.endswith(">"):
            addr = addr[1:-1].strip()
        if not addr or not _SPAM_SENDER_RE.match(addr):
            continue
        if addr not in seen:
            seen.add(addr)
            clean.append(addr)
    return clean


async def _list_spam_allowlist(session: AsyncSession, account_id: uuid.UUID) -> list[str]:
    rows = await session.scalars(
        select(WebmailSpamAllowlist.sender_email)
        .where(WebmailSpamAllowlist.account_id == account_id)
        .order_by(WebmailSpamAllowlist.sender_email.asc())
    )
    return list(rows.all())


async def _upsert_spam_allowlist(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    senders: list[str],
    user_id: uuid.UUID | None,
) -> list[str]:
    """Persiste remetentes na allowlist de spam da conta e devolve a lista completa."""
    clean = _normalize_spam_senders(senders)
    if clean:
        existing = set(
            (
                await session.scalars(
                    select(WebmailSpamAllowlist.sender_email).where(
                        WebmailSpamAllowlist.workspace_id == workspace_id,
                        WebmailSpamAllowlist.account_id == account_id,
                        WebmailSpamAllowlist.sender_email.in_(clean),
                    )
                )
            ).all()
        )
        for sender in clean:
            if sender in existing:
                continue
            session.add(
                WebmailSpamAllowlist(
                    workspace_id=workspace_id,
                    account_id=account_id,
                    sender_email=sender,
                    created_by_id=user_id,
                )
            )
            existing.add(sender)
        await session.commit()
    return await _list_spam_allowlist(session, account_id)


async def apply_message_actions(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailMessageActionRequest,
) -> WebmailMessageActionResponse:
    client = get_stalwart_client()
    total_updated = 0
    action: WebmailActionType = payload.action
    allowlisted_senders: list[str] = []

    for target in payload.targets:
        acc = await _assert_account_access(
            session, workspace_id, target.account_id, user, membership, require_send=True
        )
        if action == "delete_permanent":
            total_updated += await client.update_emails(
                acc.email_address,
                acc.stalwart_account_id,
                destroy=target.email_ids,
            )
            continue

        patch: dict[str, Any] = {}
        if action == "mark_read":
            patch = {"keywords/$seen": True}
        elif action == "mark_unread":
            patch = {"keywords/$seen": None}
        elif action == "star":
            patch = {"keywords/$flagged": True}
        elif action == "unstar":
            patch = {"keywords/$flagged": None}
        elif action == "archive":
            mb_id = await _resolve_or_create_role_mailbox(client, acc, "archive")
            patch = {"mailboxIds": {mb_id: True}}
        elif action == "spam":
            mb_id = await _resolve_or_create_role_mailbox(client, acc, "junk")
            patch = {"mailboxIds": {mb_id: True}}
        elif action == "not_spam":
            mb_id = await _resolve_or_create_role_mailbox(client, acc, "inbox")
            patch = {"mailboxIds": {mb_id: True}}
        elif action == "trash":
            mb_id = await _resolve_or_create_role_mailbox(client, acc, "trash")
            patch = {"mailboxIds": {mb_id: True}}
        elif action == "move":
            if not payload.target_mailbox_id:
                raise AppException(message="Informe 'target_mailbox_id' para mover e-mails.", status_code=400)
            patch = {"mailboxIds": {payload.target_mailbox_id: True}}

        updates = dict.fromkeys(target.email_ids, patch)
        total_updated += await client.update_emails(
            acc.email_address,
            acc.stalwart_account_id,
            updates=updates,
        )

        if action == "not_spam" and target.sender_emails:
            full_allowlist = await _upsert_spam_allowlist(
                session,
                workspace_id,
                acc.id,
                target.sender_emails,
                user.id,
            )
            for sender in _normalize_spam_senders(target.sender_emails):
                if sender not in allowlisted_senders:
                    allowlisted_senders.append(sender)
            try:
                await client.set_spam_allowlist(
                    acc.email_address,
                    acc.stalwart_account_id,
                    full_allowlist,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    f"[Webmail] Falha ao sincronizar allowlist de spam de {acc.email_address}: {exc}"
                )

    return WebmailMessageActionResponse(
        updated_count=total_updated,
        action=action,
        allowlisted_senders=allowlisted_senders,
    )


async def upload_attachment_blob(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    filename: str,
    content_type: str,
    data: bytes,
    user: User,
    membership: WorkspaceMember,
) -> WebmailUploadedBlob:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_send=True
    )
    if not data:
        raise AppException(message="O arquivo anexo está vazio.", status_code=400)
    client = get_stalwart_client()
    res = await client.upload_blob(acc.email_address, acc.stalwart_account_id, data, content_type)
    return WebmailUploadedBlob(
        blob_id=str(res.get("blobId") or ""),
        name=filename or "anexo",
        content_type=str(res.get("type") or content_type or "application/octet-stream"),
        size=int(res.get("size") or len(data)),
    )


async def attach_from_storage(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    file_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
) -> WebmailUploadedBlob:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_send=True
    )
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != workspace_id or stored.is_trashed:
        raise NotFoundException(message="Arquivo não encontrado no Hub Arquivos deste Workspace.")
    if stored.scope == "personal" and stored.uploaded_by_user_id != user.id:
        raise ForbiddenException(message="Você não tem acesso a este arquivo pessoal.")

    data = read_bytes(stored.storage_path)
    client = get_stalwart_client()
    res = await client.upload_blob(acc.email_address, acc.stalwart_account_id, data, stored.content_type)
    return WebmailUploadedBlob(
        blob_id=str(res.get("blobId") or ""),
        name=stored.filename,
        content_type=stored.content_type,
        size=int(res.get("size") or len(data)),
    )


async def download_attachment_bytes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    email_id: str,
    blob_id: str,
    filename: str,
    content_type: str,
    user: User,
    membership: WorkspaceMember,
) -> tuple[bytes, str]:
    acc = await _assert_account_access(session, workspace_id, account_id, user, membership)
    client = get_stalwart_client()
    return await client.download_blob(
        acc.email_address, acc.stalwart_account_id, blob_id, filename, content_type
    )


async def save_attachment_to_storage(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    email_id: str,
    blob_id: str,
    filename: str,
    content_type: str,
    user: User,
    membership: WorkspaceMember,
    sender_email: str | None = None,
    subject: str | None = None,
) -> WebmailSaveAttachmentResult:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_send=True
    )
    client = get_stalwart_client()
    data, resolved_ct = await client.download_blob(
        acc.email_address, acc.stalwart_account_id, blob_id, filename, content_type
    )
    extra_pids: list[uuid.UUID] = []
    if sender_email:
        matched = await _resolve_pessoas_by_emails(session, workspace_id, {sender_email.lower()})
        if sender_email.lower() in matched:
            extra_pids.append(matched[sender_email.lower()][0])

    stored = await ingest_or_link_module_file(
        session=session,
        workspace_id=workspace_id,
        filename=filename or "anexo_email",
        content_type=resolved_ct,
        data=data,
        module_key="email",
        context_group="email_threads",
        context_id=f"{account_id}:{email_id}",
        context_label=(subject or acc.email_address)[:200],
        target_route="/mail/inbox",
        external_ref=f"{email_id}:{blob_id}",
        sender_name=sender_email,
        user_id=user.id,
        extra_person_ids=extra_pids or None,
        commit=True,
    )
    mapped = map_file_to_response(stored)
    return WebmailSaveAttachmentResult(
        file_id=stored.id,
        code=mapped.code,
        filename=stored.filename,
        content_type=stored.content_type,
        file_size_bytes=stored.file_size_bytes,
    )


def _build_jmap_email_payload(
    from_email: str,
    from_name: str,
    to: list[EmailAddressEntry],
    cc: list[EmailAddressEntry],
    bcc: list[EmailAddressEntry],
    subject: str,
    html_body: str,
    text_body: str,
    in_reply_to: list[str],
    references: list[str],
    attachments: list[WebmailUploadedBlob],
) -> dict[str, Any]:
    def _addr_list(items: list[EmailAddressEntry]) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        for a in items:
            entry: dict[str, str] = {"email": a.email.strip()}
            if a.name and a.name.strip():
                entry["name"] = a.name.strip()
            out.append(entry)
        return out

    clean_html = sanitize_email_html(html_body) if html_body.strip() else ""
    clean_text = text_body.strip() or html_to_plain_text(clean_html) or ""

    body_values: dict[str, dict[str, str]] = {
        "text": {"value": clean_text or " ", "charset": "utf-8"},
    }
    payload: dict[str, Any] = {
        "from": [{"name": from_name, "email": from_email}],
        "to": _addr_list(to),
        "subject": subject or "(Sem assunto)",
        "textBody": [{"partId": "text", "type": "text/plain"}],
        "bodyValues": body_values,
    }
    if cc:
        payload["cc"] = _addr_list(cc)
    if bcc:
        payload["bcc"] = _addr_list(bcc)
    if in_reply_to:
        payload["inReplyTo"] = in_reply_to
    if references:
        payload["references"] = references
    if clean_html:
        body_values["html"] = {"value": clean_html, "charset": "utf-8"}
        payload["htmlBody"] = [{"partId": "html", "type": "text/html"}]
    if attachments:
        payload["attachments"] = [
            {
                "blobId": a.blob_id,
                "type": a.content_type or "application/octet-stream",
                "name": a.name,
                "disposition": "attachment",
            }
            for a in attachments
        ]
    return payload


async def save_draft_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailDraftRequest,
) -> WebmailDraftResponse:
    acc = await _assert_account_access(
        session, workspace_id, payload.account_id, user, membership, require_send=True
    )
    client = get_stalwart_client()
    drafts_id = await _resolve_or_create_role_mailbox(client, acc, "drafts")
    email_payload = _build_jmap_email_payload(
        from_email=acc.email_address,
        from_name=acc.display_name,
        to=payload.to,
        cc=payload.cc,
        bcc=payload.bcc,
        subject=payload.subject,
        html_body=payload.html_body,
        text_body=payload.text_body,
        in_reply_to=payload.in_reply_to,
        references=payload.references,
        attachments=payload.attachments,
    )
    created = await client.save_draft(
        acc.email_address,
        acc.stalwart_account_id,
        drafts_id,
        email_payload,
        previous_draft_id=payload.draft_email_id,
    )
    return WebmailDraftResponse(
        email_id=str(created.get("id") or ""),
        thread_id=str(created["threadId"]) if created.get("threadId") else None,
    )


async def send_email_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailSendRequest,
) -> WebmailSendResponse:
    if membership.role == WorkspaceRole.VIEWER:
        raise ForbiddenException(message="Visualizadores não têm permissão para enviar e-mails.")

    sigs = list(
        (
            await session.scalars(
                select(WebmailSignature).where(WebmailSignature.workspace_id == workspace_id)
            )
        ).all()
    )

    if payload.send_mode == "personal_smtp":
        cfg = (
            await session.scalars(
                select(WebmailUserSmtpConfig).where(WebmailUserSmtpConfig.user_id == user.id)
            )
        ).first()
        smtp_password = (
            decrypt_smtp_password(cfg.smtp_password_encrypted)
            if (cfg and cfg.smtp_password_encrypted)
            else None
        )
        if (
            not cfg
            or not cfg.is_enabled
            or not cfg.smtp_host.strip()
            or not cfg.smtp_username.strip()
            or not smtp_password
        ):
            raise AppException(
                message="Configure e ative seu SMTP Pessoal em /mail/config/smtp antes de enviar e-mails.",
                status_code=400,
                code="WEBMAIL_PERSONAL_SMTP_REQUIRED",
            )

        allowed_from_emails, _ = await _load_user_allowed_from_emails_and_preset(session, user)
        chosen_from = _resolve_effective_from_email(
            payload.from_email,
            cfg,
            user,
            allowed_from_emails,
        )

        ctx_acc: WebmailAccount | None = None
        if payload.account_id is not None:
            ctx_acc = await _assert_account_access(
                session, workspace_id, payload.account_id, user, membership
            )

        # Resolve conta Stalwart pessoal do próprio usuário para guardar cópia em Enviados
        all_accessible = await _load_accessible_accounts(session, workspace_id, user, membership)
        owned_personal = [
            acc for acc, _, _ in all_accessible if _is_personal_account_owned_by_user(acc, user)
        ]
        personal_acc = next(
            (
                acc
                for acc in owned_personal
                if acc.email_address.strip().lower() == chosen_from
                or chosen_from in {str(a or "").strip().lower() for a in (acc.aliases_json or [])}
            ),
            owned_personal[0] if owned_personal else None,
        )

        eff_sig = _resolve_effective_signature(
            sigs,
            ctx_acc.id if ctx_acc else (personal_acc.id if personal_acc else None),
            user.id,
        )
        sender_display = (
            (eff_sig.sender_label.strip() if eff_sig and eff_sig.sender_label else None)
            or (cfg.from_name or "").strip()
            or user.full_name
            or chosen_from
        )

        html_body = payload.html_body
        text_body = payload.text_body
        if eff_sig and payload.append_signature and (eff_sig.html_body.strip() or eff_sig.text_body.strip()):
            if "data-sf-signature" not in html_body:
                sig_html = eff_sig.html_body.strip() or f"<p>{eff_sig.text_body.strip()}</p>"
                html_body = f'{html_body}<br/><div data-sf-signature="true">{sig_html}</div>'
            sig_txt = eff_sig.text_body.strip() or html_to_plain_text(eff_sig.html_body)
            if sig_txt and sig_txt not in text_body:
                text_body = f"{text_body}\n\n--\n{sig_txt}".strip()

        clean_html = sanitize_email_html(html_body) if html_body.strip() else ""
        clean_text = text_body.strip() or html_to_plain_text(clean_html) or " "

        client = get_stalwart_client()
        smtp_attachments: list[tuple[str, str, bytes]] = []
        jmap_copy_blobs = list(payload.attachments)

        for fid in payload.storage_file_ids:
            stored = await get_stored_file(session, fid)
            if stored.workspace_id != workspace_id or stored.is_trashed:
                raise NotFoundException(
                    message="Arquivo não encontrado no Hub Arquivos deste Workspace."
                )
            if stored.scope == "personal" and stored.uploaded_by_user_id != user.id:
                raise ForbiddenException(message="Você não tem acesso a este arquivo pessoal.")
            raw = read_bytes(stored.storage_path)
            ct = stored.content_type or "application/octet-stream"
            smtp_attachments.append((stored.filename, ct, raw))
            if personal_acc and settings.STALWART_ADMIN_USER and settings.STALWART_ADMIN_PASSWORD:
                try:
                    up = await client.upload_blob(
                        personal_acc.email_address,
                        personal_acc.stalwart_account_id,
                        raw,
                        ct,
                    )
                    jmap_copy_blobs.append(
                        WebmailUploadedBlob(
                            blob_id=str(up.get("blobId") or ""),
                            name=stored.filename,
                            content_type=ct,
                            size=int(up.get("size") or len(raw)),
                        )
                    )
                except Exception:
                    pass

        for att in payload.attachments:
            source_acc = ctx_acc or personal_acc
            if not source_acc:
                continue
            try:
                blob_bytes, resolved_ct = await client.download_blob(
                    source_acc.email_address,
                    source_acc.stalwart_account_id,
                    att.blob_id,
                    att.name,
                    att.content_type,
                )
                smtp_attachments.append((att.name, resolved_ct, blob_bytes))
            except Exception as exc:
                logger.warning(f"[Webmail] Falha ao baixar blob {att.blob_id} para envio SMTP: {exc}")

        sent_res = await send_via_smtp(
            host=cfg.smtp_host.strip(),
            port=int(cfg.smtp_port or 587),
            security=_normalize_smtp_security(cfg.security),
            username=cfg.smtp_username.strip(),
            password=smtp_password,
            from_email=chosen_from,
            from_name=sender_display,
            to_addrs=[(a.name, a.email.strip()) for a in payload.to],
            cc_addrs=[(a.name, a.email.strip()) for a in payload.cc],
            bcc_addrs=[(a.name, a.email.strip()) for a in payload.bcc],
            subject=payload.subject,
            text_body=clean_text,
            html_body=clean_html,
            in_reply_to=payload.in_reply_to,
            references=payload.references,
            attachments=smtp_attachments,
        )

        stored_email_id = sent_res["email_id"]
        if personal_acc and personal_acc.stalwart_account_id:
            try:
                sent_id = await _resolve_or_create_role_mailbox(client, personal_acc, "sent")
                jmap_payload = _build_jmap_email_payload(
                    from_email=chosen_from,
                    from_name=sender_display,
                    to=payload.to,
                    cc=payload.cc,
                    bcc=payload.bcc,
                    subject=payload.subject,
                    html_body=html_body,
                    text_body=text_body,
                    in_reply_to=payload.in_reply_to,
                    references=payload.references,
                    attachments=[b for b in jmap_copy_blobs if b.blob_id],
                )
                copy_res = await client.store_sent_copy(
                    personal_acc.email_address,
                    personal_acc.stalwart_account_id,
                    sent_id,
                    jmap_payload,
                    previous_draft_id=payload.draft_email_id,
                )
                if copy_res.get("email_id"):
                    stored_email_id = copy_res["email_id"]
            except Exception as exc:
                logger.warning(f"[Webmail] E-mail enviado via SMTP, mas falha ao copiar para Sent no Stalwart: {exc}")

        await log_audit_event(
            action="webmail.message.sent",
            resource_type="webmail_smtp",
            resource_id=str(cfg.id),
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
        )
        return WebmailSendResponse(
            email_id=stored_email_id,
            submission_id=sent_res["submission_id"],
            from_email=chosen_from,
        )

    # Modo Caixa Compartilhada (Stalwart JMAP)
    if payload.account_id is None:
        raise AppException(
            message="Selecione a caixa compartilhada remetente antes de enviar.",
            status_code=400,
        )
    acc = await _assert_account_access(
        session, workspace_id, payload.account_id, user, membership, require_send=True
    )
    if acc.account_type != "shared":
        raise AppException(
            message="O modo 'shared_account' exige uma caixa compartilhada. Para envio pessoal use seu SMTP Pessoal.",
            status_code=400,
        )

    allowed_from = {acc.email_address.lower(), *(a.lower() for a in (acc.aliases_json or []))}
    chosen_from = (payload.from_email or acc.email_address).strip().lower()
    if chosen_from not in allowed_from:
        raise ForbiddenException(message=f"Endereço remetente '{chosen_from}' não pertence a esta caixa.")

    html_body = payload.html_body
    text_body = payload.text_body
    sender_display = acc.display_name

    eff_sig = _resolve_effective_signature(sigs, acc.id, user.id)
    if eff_sig:
        if eff_sig.sender_label and eff_sig.sender_label.strip():
            sender_display = eff_sig.sender_label.strip()
        if payload.append_signature and (eff_sig.html_body.strip() or eff_sig.text_body.strip()):
            if "data-sf-signature" not in html_body:
                sig_html = eff_sig.html_body.strip() or f"<p>{eff_sig.text_body.strip()}</p>"
                html_body = f'{html_body}<br/><div data-sf-signature="true">{sig_html}</div>'
            sig_txt = eff_sig.text_body.strip() or html_to_plain_text(eff_sig.html_body)
            if sig_txt and sig_txt not in text_body:
                text_body = f"{text_body}\n\n--\n{sig_txt}".strip()

    client = get_stalwart_client()
    all_attachments = list(payload.attachments)
    for fid in payload.storage_file_ids:
        stored = await get_stored_file(session, fid)
        if stored.workspace_id != workspace_id or stored.is_trashed:
            raise NotFoundException(
                message="Arquivo não encontrado no Hub Arquivos deste Workspace."
            )
        if stored.scope == "personal" and stored.uploaded_by_user_id != user.id:
            raise ForbiddenException(message="Você não tem acesso a este arquivo pessoal.")
        raw = read_bytes(stored.storage_path)
        ct = stored.content_type or "application/octet-stream"
        up = await client.upload_blob(acc.email_address, acc.stalwart_account_id, raw, ct)
        all_attachments.append(
            WebmailUploadedBlob(
                blob_id=str(up.get("blobId") or ""),
                name=stored.filename,
                content_type=ct,
                size=int(up.get("size") or len(raw)),
            )
        )

    drafts_id = await _resolve_or_create_role_mailbox(client, acc, "drafts")
    sent_id = await _resolve_or_create_role_mailbox(client, acc, "sent")
    identity_id = await client.ensure_identity(
        acc.email_address, acc.stalwart_account_id, chosen_from, sender_display
    )
    email_payload = _build_jmap_email_payload(
        from_email=chosen_from,
        from_name=sender_display,
        to=payload.to,
        cc=payload.cc,
        bcc=payload.bcc,
        subject=payload.subject,
        html_body=html_body,
        text_body=text_body,
        in_reply_to=payload.in_reply_to,
        references=payload.references,
        attachments=all_attachments,
    )
    sent_res = await client.send_email(
        acc.email_address,
        acc.stalwart_account_id,
        drafts_id,
        sent_id,
        identity_id,
        email_payload,
        previous_draft_id=payload.draft_email_id,
    )
    await log_audit_event(
        action="webmail.message.sent",
        resource_type="webmail_account",
        resource_id=str(acc.id),
        workspace_id=workspace_id,
        user_id=user.id,
        user_email=user.email,
    )
    return WebmailSendResponse(
        email_id=sent_res["email_id"],
        submission_id=sent_res["submission_id"],
        from_email=chosen_from,
    )


async def autocomplete_recipients(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    q: str,
    limit: int = 12,
) -> list[WebmailRecipientSuggestion]:
    term = (q or "").strip().lower()
    suggestions: list[WebmailRecipientSuggestion] = []
    seen: set[str] = set()

    if PessoasPerson is not None:
        stmt = (
            select(PessoasPerson)
            .where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                PessoasPerson.ct_main_email.is_not(None),
                PessoasPerson.ct_main_email != "",
            )
            .order_by(PessoasPerson.name.asc())
            .limit(40)
        )
        for p in (await session.scalars(stmt)).all():
            em = (p.ct_main_email or "").strip().lower()
            if not em:
                continue
            if term and term not in em and term not in p.name.lower():
                continue
            if em not in seen:
                seen.add(em)
                suggestions.append(
                    WebmailRecipientSuggestion(
                        email=em,
                        name=p.name,
                        source="pessoas",
                        person_id=p.id,
                    )
                )

    acc_stmt = select(WebmailAccount).where(
        WebmailAccount.workspace_id == workspace_id,
        WebmailAccount.is_active.is_(True),
    )
    for acc in (await session.scalars(acc_stmt)).all():
        em = acc.email_address.strip().lower()
        if term and term not in em and term not in acc.display_name.lower():
            continue
        if em not in seen:
            seen.add(em)
            suggestions.append(
                WebmailRecipientSuggestion(
                    email=em,
                    name=acc.display_name,
                    source="workspace_account",
                    person_id=acc.person_id,
                )
            )
    return suggestions[:limit]


def _person_to_webmail_contact(person: Any) -> WebmailContactItem:
    return WebmailContactItem(
        id=person.id,
        slug=person.slug,
        name=person.name,
        profile_name=person.profile_name,
        person_type=person.person_type,
        email=(person.ct_main_email or "").strip(),
        mobile_phone=person.ct_mobile_phone,
        whatsapp_phone=person.ct_whatsapp_phone,
        city=person.addr_city,
        state=person.addr_state,
        status=person.status,
    )


async def _resolve_webmail_contact_person(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_ref: str,
) -> Any:
    if PessoasPerson is None:
        raise NotFoundException(message="Módulo Pessoas não disponível.")
    clean_ref = (contact_ref or "").strip()
    if not clean_ref:
        raise NotFoundException(message="Contato de e-mail não encontrado.")
    parsed_id = try_parse_uuid(clean_ref)
    if parsed_id is not None:
        match_expr = or_(PessoasPerson.id == parsed_id, PessoasPerson.slug == clean_ref)
    else:
        match_expr = PessoasPerson.slug == clean_ref
    person = (
        await session.scalars(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                match_expr,
            )
        )
    ).first()
    if person is None or not (person.ct_main_email or "").strip():
        raise NotFoundException(message="Contato de e-mail não encontrado.")
    return person


def _build_contact_jmap_filter(
    contact_email: str,
    direction: WebmailContactDirection,
    q: str | None,
    has_attachment: bool,
) -> dict[str, Any]:
    if direction == "received":
        dir_filter: dict[str, Any] = {"from": contact_email}
    elif direction == "sent":
        dir_filter = {
            "operator": "OR",
            "conditions": [{"to": contact_email}, {"cc": contact_email}, {"bcc": contact_email}],
        }
    else:
        dir_filter = {
            "operator": "OR",
            "conditions": [
                {"from": contact_email},
                {"to": contact_email},
                {"cc": contact_email},
                {"bcc": contact_email},
            ],
        }

    conditions: list[dict[str, Any]] = [dir_filter]
    if has_attachment:
        conditions.append({"hasAttachment": True})
    if q and q.strip():
        conditions.append({"text": q.strip()})

    if len(conditions) == 1:
        return conditions[0]
    return {"operator": "AND", "conditions": conditions}


async def list_webmail_contacts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    q: str | None = None,
    person_type: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> WebmailContactListResponse:
    if PessoasPerson is None:
        return WebmailContactListResponse(items=[], total=0, limit=limit, offset=offset)

    filters: list[Any] = [
        PessoasPerson.workspace_id == workspace_id,
        PessoasPerson.is_trashed.is_(False),
        PessoasPerson.ct_main_email.is_not(None),
        func.trim(PessoasPerson.ct_main_email) != "",
    ]
    clean_type = (person_type or "").strip().upper()
    if clean_type in ("PF", "PJ", "ND"):
        filters.append(PessoasPerson.person_type == clean_type)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                PessoasPerson.name.ilike(pattern),
                PessoasPerson.profile_name.ilike(pattern),
                PessoasPerson.ct_main_email.ilike(pattern),
                PessoasPerson.ct_mobile_phone.ilike(pattern),
                PessoasPerson.ct_whatsapp_phone.ilike(pattern),
            )
        )

    total = int(
        (await session.scalar(select(func.count(PessoasPerson.id)).where(*filters))) or 0
    )
    rows = (
        await session.scalars(
            select(PessoasPerson)
            .where(*filters)
            .order_by(PessoasPerson.name.asc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return WebmailContactListResponse(
        items=[_person_to_webmail_contact(person) for person in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_webmail_contact(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_ref: str,
) -> WebmailContactItem:
    person = await _resolve_webmail_contact_person(session, workspace_id, contact_ref)
    return _person_to_webmail_contact(person)


async def list_contact_threads(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_ref: str,
    user: User,
    membership: WorkspaceMember,
    direction: WebmailContactDirection = "all",
    account_id: str = "all",
    q: str | None = None,
    has_attachment: bool = False,
    limit: int = 35,
    offset: int = 0,
) -> WebmailThreadListResponse:
    person = await _resolve_webmail_contact_person(session, workspace_id, contact_ref)
    contact_email = (person.ct_main_email or "").strip().lower()

    accessible = await _load_accessible_accounts(session, workspace_id, user, membership)
    if account_id and account_id != "all":
        accessible = _match_accessible_account(accessible, account_id)
        if not accessible:
            raise ForbiddenException(message="Você não possui acesso à caixa de e-mail informada.")

    jmap_filter = _build_contact_jmap_filter(contact_email, direction, q, has_attachment)
    return await _collect_and_build_thread_list(
        session,
        workspace_id,
        accessible,
        lambda _acc, _mboxes: jmap_filter,
        limit=limit,
        offset=offset,
    )


# ----------------------------------------------------------------------
# Assinaturas & Férias
# ----------------------------------------------------------------------


async def list_signatures(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
) -> list[WebmailSignatureRead]:
    stmt = (
        select(WebmailSignature)
        .where(WebmailSignature.workspace_id == workspace_id)
        .order_by(WebmailSignature.created_at.desc())
    )
    rows = list((await session.scalars(stmt)).all())
    if membership.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN):
        return [_serialize_signature(r) for r in rows]
    accessible = await _load_accessible_accounts(session, workspace_id, user, membership)
    acc_ids = {a.id for a, _, _ in accessible}
    filtered = [
        r
        for r in rows
        if r.user_id == user.id or (r.account_id in acc_ids and r.user_id is None)
    ]
    return [_serialize_signature(r) for r in filtered]


async def create_signature(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailSignatureUpsert,
) -> WebmailSignatureRead:
    if payload.account_id:
        await _assert_account_access(
            session, workspace_id, payload.account_id, user, membership, require_send=True
        )
    target_user_id = payload.user_id
    if membership.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN) and target_user_id is None:
        target_user_id = user.id

    sig = WebmailSignature(
        workspace_id=workspace_id,
        account_id=payload.account_id,
        user_id=target_user_id,
        name=payload.name.strip(),
        sender_label=payload.sender_label.strip() if payload.sender_label else None,
        html_body=sanitize_email_html(payload.html_body),
        text_body=payload.text_body.strip() or html_to_plain_text(payload.html_body),
        is_default=payload.is_default,
    )
    session.add(sig)
    await session.commit()
    await session.refresh(sig)
    return _serialize_signature(sig)


async def update_signature(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sig_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailSignatureUpsert,
) -> WebmailSignatureRead:
    sig = (
        await session.execute(
            select(WebmailSignature).where(
                WebmailSignature.id == sig_id,
                WebmailSignature.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if not sig:
        raise NotFoundException(message="Assinatura não encontrada.")
    if membership.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN) and sig.user_id != user.id:
        raise ForbiddenException(message="Você só pode editar suas próprias assinaturas.")
    sig.account_id = payload.account_id
    if membership.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN):
        sig.user_id = payload.user_id
    sig.name = payload.name.strip()
    sig.sender_label = payload.sender_label.strip() if payload.sender_label else None
    sig.html_body = sanitize_email_html(payload.html_body)
    sig.text_body = payload.text_body.strip() or html_to_plain_text(payload.html_body)
    sig.is_default = payload.is_default
    await session.commit()
    await session.refresh(sig)
    return _serialize_signature(sig)


async def delete_signature(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    sig_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
) -> None:
    sig = (
        await session.execute(
            select(WebmailSignature).where(
                WebmailSignature.id == sig_id,
                WebmailSignature.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if not sig:
        raise NotFoundException(message="Assinatura não encontrada.")
    if membership.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN) and sig.user_id != user.id:
        raise ForbiddenException(message="Você só pode remover suas próprias assinaturas.")
    await session.delete(sig)
    await session.commit()


async def get_account_vacation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    user: User,
    membership: WorkspaceMember,
) -> WebmailVacationResponse:
    acc = await _assert_account_access(session, workspace_id, account_id, user, membership)
    client = get_stalwart_client()
    raw = await client.get_vacation_response(acc.email_address, acc.stalwart_account_id)
    return WebmailVacationResponse(
        account_id=acc.id,
        is_enabled=bool(raw.get("isEnabled")),
        from_date=_from_rfc3339_to_iso_date(raw.get("fromDate")),
        to_date=_from_rfc3339_to_iso_date(raw.get("toDate")),
        subject=raw.get("subject"),
        text_body=raw.get("textBody"),
        html_body=raw.get("htmlBody"),
    )


async def update_account_vacation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailVacationUpdate,
) -> WebmailVacationResponse:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_manage=True
    )
    from_rfc = _to_rfc3339_vacation_date(payload.from_date, end_of_day=False)
    to_rfc = _to_rfc3339_vacation_date(payload.to_date, end_of_day=True)
    clean_html = sanitize_email_html(payload.html_body) if payload.html_body else None
    clean_text = (payload.text_body or "").strip() or (html_to_plain_text(clean_html) if clean_html else None)
    patch: dict[str, Any] = {
        "isEnabled": payload.is_enabled,
        "fromDate": from_rfc,
        "toDate": to_rfc,
        "subject": payload.subject.strip() if payload.subject else None,
        "textBody": clean_text,
        "htmlBody": clean_html,
    }
    client = get_stalwart_client()
    await client.set_vacation_response(acc.email_address, acc.stalwart_account_id, patch)
    return WebmailVacationResponse(
        account_id=acc.id,
        is_enabled=payload.is_enabled,
        from_date=_from_rfc3339_to_iso_date(from_rfc),
        to_date=_from_rfc3339_to_iso_date(to_rfc),
        subject=patch["subject"],
        text_body=clean_text,
        html_body=clean_html,
    )


async def get_account_forwarding(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    user: User,
    membership: WorkspaceMember,
) -> WebmailForwardingRuleRead:
    acc = await _assert_account_access(session, workspace_id, account_id, user, membership)
    client = get_stalwart_client()
    rule = await client.get_forwarding_rule(acc.email_address, acc.stalwart_account_id)
    return WebmailForwardingRuleRead(account_id=acc.id, **rule)


async def update_account_forwarding(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    user: User,
    membership: WorkspaceMember,
    payload: WebmailForwardingRuleUpdate,
) -> WebmailForwardingRuleRead:
    acc = await _assert_account_access(
        session, workspace_id, account_id, user, membership, require_manage=True
    )
    normalized_targets = [t.strip().lower() for t in payload.forward_to if t.strip()]
    if acc.email_address.strip().lower() in normalized_targets:
        raise AppException(
            message="Não é possível configurar encaminhamento da caixa para o próprio endereço.",
            status_code=400,
            code="WEBMAIL_FORWARD_SELF_LOOP",
        )
    client = get_stalwart_client()
    saved = await client.set_forwarding_rule(
        acc.email_address,
        acc.stalwart_account_id,
        is_enabled=payload.is_enabled,
        forward_to=normalized_targets,
        keep_copy=payload.keep_copy,
        skip_spam=payload.skip_spam,
    )
    await log_audit_event(
        action="webmail.account.forwarding_updated",
        resource_type="webmail_account",
        resource_id=str(acc.id),
        workspace_id=workspace_id,
        user_id=user.id,
        user_email=user.email,
    )
    return WebmailForwardingRuleRead(account_id=acc.id, **saved)


# ----------------------------------------------------------------------
# Admin (Domínios, Contas, Cotas, Permissões & Sync Stalwart)
# ----------------------------------------------------------------------


async def list_admin_domains(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WebmailDomainRead]:
    rows = list(
        (
            await session.scalars(
                select(WebmailDomain)
                .where(WebmailDomain.workspace_id == workspace_id)
                .order_by(WebmailDomain.domain_name.asc())
            )
        ).all()
    )
    catch_all_by_id: dict[str, str | None] = {}
    catch_all_by_name: dict[str, str | None] = {}
    if rows:
        try:
            client = get_stalwart_client()
            remote_domains = await client.admin_list_domains()
            for rd in remote_domains:
                ca_raw = rd.get("catchAllAddress")
                ca_val = str(ca_raw).strip().lower() if ca_raw else None
                if rd.get("id"):
                    catch_all_by_id[str(rd["id"])] = ca_val
                if rd.get("name"):
                    catch_all_by_name[str(rd["name"]).strip().lower()] = ca_val
        except Exception as exc:
            logger.warning(f"[Webmail] Falha ao enriquecer catchAllAddress dos domínios: {exc}")

    return [
        _serialize_domain(
            d,
            catch_all_address=(
                catch_all_by_id.get(d.stalwart_domain_id or "")
                if (d.stalwart_domain_id or "") in catch_all_by_id
                else catch_all_by_name.get(d.domain_name.lower())
            ),
        )
        for d in rows
    ]


async def create_admin_domain(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    payload: WebmailDomainCreate,
    actor: User,
) -> WebmailDomainRead:
    domain_name = payload.domain_name.strip().lower()
    existing = (
        await session.execute(
            select(WebmailDomain).where(
                WebmailDomain.workspace_id == workspace_id,
                WebmailDomain.domain_name == domain_name,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise AppException(message=f"Domínio '{domain_name}' já está vinculado a este Workspace.", status_code=409)

    client = get_stalwart_client()
    remote_domains = await client.admin_list_domains()
    matched_remote = next(
        (d for d in remote_domains if str(d.get("name") or "").strip().lower() == domain_name),
        None,
    )
    if matched_remote is None:
        matched_remote = await client.admin_create_domain(domain_name, payload.description)

    dom = WebmailDomain(
        workspace_id=workspace_id,
        domain_name=domain_name,
        stalwart_domain_id=str(matched_remote.get("id") or ""),
        description=payload.description or matched_remote.get("description"),
        dns_zone_cache=matched_remote.get("dnsZoneFile"),
        is_active=True,
    )
    session.add(dom)
    await session.commit()
    await session.refresh(dom)
    await log_audit_event(
        action="webmail.domain.created",
        resource_type="webmail_domain",
        resource_id=str(dom.id),
        workspace_id=workspace_id,
        user_id=actor.id,
        user_email=actor.email,
    )
    ca_raw = matched_remote.get("catchAllAddress")
    return _serialize_domain(dom, catch_all_address=str(ca_raw).strip().lower() if ca_raw else None)


async def update_domain_catch_all(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    domain_id: uuid.UUID,
    catch_all_address: str | None,
    actor: User,
) -> WebmailDomainRead:
    dom = (
        await session.execute(
            select(WebmailDomain).where(
                WebmailDomain.id == domain_id,
                WebmailDomain.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if not dom:
        raise NotFoundException(message="Domínio não encontrado.")
    if not dom.stalwart_domain_id:
        raise AppException(
            message="Domínio ainda não sincronizado com o Stalwart.",
            status_code=400,
        )

    normalized_addr: str | None = None
    if catch_all_address and catch_all_address.strip():
        normalized_addr = catch_all_address.strip().lower()
        target_acc = (
            await session.execute(
                select(WebmailAccount).where(
                    WebmailAccount.workspace_id == workspace_id,
                    WebmailAccount.email_address == normalized_addr,
                    WebmailAccount.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if not target_acc or not (
            target_acc.domain_id == dom.id
            or target_acc.email_address.endswith(f"@{dom.domain_name.lower()}")
        ):
            raise AppException(
                message=(
                    f"A conta de destino '{normalized_addr}' deve estar ativa neste Workspace e pertencer ao domínio '{dom.domain_name}'."
                ),
                status_code=400,
                code="WEBMAIL_CATCHALL_INVALID_ACCOUNT",
            )

    client = get_stalwart_client()
    updated_remote = await client.admin_update_domain_catch_all(
        dom.stalwart_domain_id, normalized_addr
    )
    await log_audit_event(
        action="webmail.domain.catch_all_updated",
        resource_type="webmail_domain",
        resource_id=str(dom.id),
        workspace_id=workspace_id,
        user_id=actor.id,
        user_email=actor.email,
    )
    ca_raw = updated_remote.get("catchAllAddress")
    resolved = str(ca_raw).strip().lower() if ca_raw else normalized_addr
    return _serialize_domain(dom, catch_all_address=resolved)


async def refresh_domain_dns(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    domain_id: uuid.UUID,
) -> WebmailDomainRead:
    dom = (
        await session.execute(
            select(WebmailDomain).where(
                WebmailDomain.id == domain_id,
                WebmailDomain.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if not dom:
        raise NotFoundException(message="Domínio não encontrado.")
    client = get_stalwart_client()
    remote_domains = await client.admin_list_domains()
    matched = next(
        (
            d
            for d in remote_domains
            if str(d.get("name") or "").strip().lower() == dom.domain_name.lower()
            or (dom.stalwart_domain_id and str(d.get("id") or "") == dom.stalwart_domain_id)
        ),
        None,
    )
    if matched:
        dom.stalwart_domain_id = str(matched.get("id") or dom.stalwart_domain_id or "")
        dom.dns_zone_cache = matched.get("dnsZoneFile") or dom.dns_zone_cache
        await session.commit()
        await session.refresh(dom)
    ca_raw = matched.get("catchAllAddress") if matched else None
    return _serialize_domain(dom, catch_all_address=str(ca_raw).strip().lower() if ca_raw else None)


async def list_admin_accounts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
) -> list[WebmailAccountSummary]:
    accounts = list(
        (
            await session.scalars(
                select(WebmailAccount)
                .where(WebmailAccount.workspace_id == workspace_id)
                .options(selectinload(WebmailAccount.members))
                .order_by(WebmailAccount.email_address.asc())
            )
        ).all()
    )
    sigs = list(
        (
            await session.scalars(
                select(WebmailSignature).where(WebmailSignature.workspace_id == workspace_id)
            )
        ).all()
    )
    users_map = await _load_workspace_users_map(session, workspace_id)
    return [
        _build_account_summary(
            acc=acc,
            can_send=True,
            can_manage=True,
            signatures=sigs,
            user_id=user.id,
            users_map=users_map,
        )
        for acc in accounts
    ]


async def create_admin_account(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    payload: WebmailAdminAccountCreate,
    actor: User,
) -> WebmailAccountSummary:
    domain: WebmailDomain | None = None
    if payload.domain_id:
        domain = (
            await session.execute(
                select(WebmailDomain).where(
                    WebmailDomain.id == payload.domain_id,
                    WebmailDomain.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if not domain:
            raise NotFoundException(message="Domínio informado não encontrado.")

    if payload.email_address and "@" in payload.email_address:
        full_email = payload.email_address.strip().lower()
        local_part, dom_name = full_email.split("@", 1)
        if domain is None:
            domain = (
                await session.execute(
                    select(WebmailDomain).where(
                        WebmailDomain.workspace_id == workspace_id,
                        WebmailDomain.domain_name == dom_name,
                    )
                )
            ).scalar_one_or_none()
    elif domain and payload.local_part:
        local_part = payload.local_part.strip().lower()
        full_email = f"{local_part}@{domain.domain_name}"
    else:
        raise AppException(message="Informe 'email_address' ou 'domain_id' + 'local_part'.", status_code=400)

    if not domain or not domain.stalwart_domain_id:
        raise AppException(
            message=f"Cadastre ou sincronize o domínio '{full_email.split('@')[1]}' antes de criar a conta.",
            status_code=400,
        )

    dup = (
        await session.execute(
            select(WebmailAccount).where(
                WebmailAccount.workspace_id == workspace_id,
                WebmailAccount.email_address == full_email,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(message=f"A caixa '{full_email}' já existe neste Workspace.", status_code=409)

    quota_bytes = int(payload.quota_mb) * 1024 * 1024 if payload.quota_mb > 0 else 0
    client = get_stalwart_client()
    remote_accounts = await client.admin_list_accounts()
    matched_remote = next(
        (
            a
            for a in remote_accounts
            if str(a.get("emailAddress") or "").strip().lower() == full_email
        ),
        None,
    )
    if matched_remote is None:
        matched_remote = await client.admin_create_account(
            local_part=local_part,
            stalwart_domain_id=domain.stalwart_domain_id,
            display_name=payload.display_name,
            password=payload.password or _generate_strong_password(),
            aliases=payload.aliases,
            quota_bytes=quota_bytes,
        )

    account_slug = await _generate_account_slug(
        session,
        workspace_id,
        email_address=full_email,
        display_name=payload.display_name,
    )
    acc = WebmailAccount(
        workspace_id=workspace_id,
        domain_id=domain.id,
        email_address=full_email,
        slug=account_slug,
        display_name=payload.display_name.strip(),
        stalwart_account_id=str(matched_remote.get("id") or ""),
        account_type=payload.account_type,
        owner_user_id=payload.owner_user_id or (actor.id if payload.account_type == "personal" else None),
        person_id=payload.person_id,
        aliases_json=[a.strip().lower() for a in payload.aliases if a.strip()],
        quota_bytes=quota_bytes,
        used_quota_bytes=int(matched_remote.get("usedDiskQuota") or 0),
        is_active=True,
    )
    session.add(acc)
    await session.flush()

    member_ids = set(payload.member_user_ids)
    if payload.account_type == "shared" and not member_ids:
        users_map = await _load_workspace_users_map(session, workspace_id)
        member_ids = {
            uid for uid, (_, wm) in users_map.items() if wm.role != WorkspaceRole.VIEWER
        }
    for uid in member_ids:
        session.add(
            WebmailAccountMember(
                workspace_id=workspace_id,
                account_id=acc.id,
                user_id=uid,
                can_send=True,
                can_manage=False,
            )
        )

    await session.commit()
    await log_audit_event(
        action="webmail.account.created",
        resource_type="webmail_account",
        resource_id=str(acc.id),
        workspace_id=workspace_id,
        user_id=actor.id,
        user_email=actor.email,
    )
    all_accs = await list_admin_accounts(session, workspace_id, actor)
    return next(a for a in all_accs if a.id == acc.id)


async def update_admin_account(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    payload: WebmailAdminAccountUpdate,
    actor: User,
) -> WebmailAccountSummary:
    acc = await _resolve_account_by_ref(session, workspace_id, account_id)
    if not acc:
        raise NotFoundException(message="Caixa postal não encontrada.")
    if not (acc.slug or "").strip():
        acc.slug = await _generate_account_slug(
            session,
            workspace_id,
            email_address=acc.email_address,
            display_name=acc.display_name,
            exclude_id=acc.id,
        )

    quota_bytes = (
        int(payload.quota_mb) * 1024 * 1024
        if payload.quota_mb is not None and payload.quota_mb > 0
        else (0 if payload.quota_mb == 0 else None)
    )
    if acc.stalwart_account_id and (
        payload.display_name is not None
        or payload.password
        or payload.aliases is not None
        or quota_bytes is not None
    ):
        client = get_stalwart_client()
        await client.admin_update_account(
            stalwart_account_id=acc.stalwart_account_id,
            display_name=payload.display_name,
            password=payload.password,
            aliases=payload.aliases,
            quota_bytes=quota_bytes,
        )

    if payload.display_name is not None:
        acc.display_name = payload.display_name.strip()
    if payload.account_type is not None:
        acc.account_type = payload.account_type
    if "owner_user_id" in payload.model_fields_set:
        acc.owner_user_id = payload.owner_user_id
    if "person_id" in payload.model_fields_set:
        acc.person_id = payload.person_id
    if payload.aliases is not None:
        acc.aliases_json = [a.strip().lower() for a in payload.aliases if a.strip()]
    if quota_bytes is not None:
        acc.quota_bytes = quota_bytes
    if payload.is_active is not None:
        acc.is_active = payload.is_active

    await session.commit()
    all_accs = await list_admin_accounts(session, workspace_id, actor)
    return next(a for a in all_accs if a.id == acc.id)


async def replace_account_members(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | str,
    payload: WebmailAccountMembersUpdate,
    actor: User,
) -> WebmailAccountSummary:
    acc = await _resolve_account_by_ref(session, workspace_id, account_id)
    if not acc:
        raise NotFoundException(message="Caixa postal não encontrada.")

    users_map = await _load_workspace_users_map(session, workspace_id)
    await session.execute(
        delete(WebmailAccountMember).where(
            WebmailAccountMember.account_id == acc.id,
            WebmailAccountMember.workspace_id == workspace_id,
        )
    )
    for item in payload.members:
        if item.user_id not in users_map:
            continue
        session.add(
            WebmailAccountMember(
                workspace_id=workspace_id,
                account_id=acc.id,
                user_id=item.user_id,
                can_send=item.can_send,
                can_manage=item.can_manage,
            )
        )
    await session.commit()
    all_accs = await list_admin_accounts(session, workspace_id, actor)
    return next(a for a in all_accs if a.id == acc.id)


async def sync_workspace_with_stalwart(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    actor: User,
) -> WebmailSyncResponse:
    client = get_stalwart_client()
    remote_domains = await client.admin_list_domains()
    remote_accounts = await client.admin_list_accounts()

    users_map = await _load_workspace_users_map(session, workspace_id)
    owner_uid = next(
        (uid for uid, (_, wm) in users_map.items() if wm.role == WorkspaceRole.OWNER),
        actor.id,
    )
    user_by_email = {u.email.strip().lower(): uid for uid, (u, _) in users_map.items()}

    domain_by_stalwart_id: dict[str, WebmailDomain] = {}
    domain_by_name: dict[str, WebmailDomain] = {}
    domains_synced = 0

    for rd in remote_domains:
        d_name = str(rd.get("name") or "").strip().lower()
        if not d_name:
            continue
        dom = (
            await session.execute(
                select(WebmailDomain).where(
                    WebmailDomain.workspace_id == workspace_id,
                    WebmailDomain.domain_name == d_name,
                )
            )
        ).scalar_one_or_none()
        if dom is None:
            dom = WebmailDomain(
                workspace_id=workspace_id,
                domain_name=d_name,
                stalwart_domain_id=str(rd.get("id") or ""),
                description=rd.get("description"),
                dns_zone_cache=rd.get("dnsZoneFile"),
                is_active=bool(rd.get("enable", True)),
            )
            session.add(dom)
            await session.flush()
        else:
            dom.stalwart_domain_id = str(rd.get("id") or dom.stalwart_domain_id or "")
            dom.dns_zone_cache = rd.get("dnsZoneFile") or dom.dns_zone_cache
            dom.description = rd.get("description") or dom.description
        if dom.stalwart_domain_id:
            domain_by_stalwart_id[dom.stalwart_domain_id] = dom
        domain_by_name[d_name] = dom
        domains_synced += 1

    accounts_synced = 0
    for ra in remote_accounts:
        if ra.get("@type") != "User":
            continue
        em = str(ra.get("emailAddress") or "").strip().lower()
        if not em or "@" not in em:
            continue
        local_part, dom_part = em.split("@", 1)
        dom_obj = domain_by_stalwart_id.get(str(ra.get("domainId") or "")) or domain_by_name.get(dom_part)
        aliases_dict = ra.get("aliases") or {}
        aliases = sorted([k for k, v in aliases_dict.items() if v]) if isinstance(aliases_dict, dict) else []
        quotas = ra.get("quotas") or {}
        quota_disk = (
            int(quotas.get("maxDiskQuota") or quotas.get("disk") or 0)
            if isinstance(quotas, dict)
            else 0
        )
        used_disk = int(ra.get("usedDiskQuota") or 0)

        acc = (
            await session.execute(
                select(WebmailAccount)
                .where(
                    WebmailAccount.workspace_id == workspace_id,
                    WebmailAccount.email_address == em,
                )
                .options(selectinload(WebmailAccount.members))
            )
        ).scalar_one_or_none()

        is_admin_role = isinstance(ra.get("roles"), dict) and ra["roles"].get("@type") == "Admin"
        matched_user_id = user_by_email.get(em)

        if acc is None:
            acc_type = "personal" if (matched_user_id or is_admin_role or local_part == "admin") else "shared"
            acc_display_name = str(ra.get("description") or local_part.title())
            account_slug = await _generate_account_slug(
                session,
                workspace_id,
                email_address=em,
                display_name=acc_display_name,
            )
            acc = WebmailAccount(
                workspace_id=workspace_id,
                domain_id=dom_obj.id if dom_obj else None,
                email_address=em,
                slug=account_slug,
                display_name=acc_display_name,
                stalwart_account_id=str(ra.get("id") or ""),
                account_type=acc_type,
                owner_user_id=matched_user_id or (owner_uid if acc_type == "personal" else None),
                aliases_json=aliases,
                quota_bytes=quota_disk,
                used_quota_bytes=used_disk,
                is_active=True,
            )
            session.add(acc)
            await session.flush()

            if acc_type == "shared":
                for uid, (_, wm) in users_map.items():
                    if wm.role == WorkspaceRole.VIEWER:
                        continue
                    session.add(
                        WebmailAccountMember(
                            workspace_id=workspace_id,
                            account_id=acc.id,
                            user_id=uid,
                            can_send=True,
                            can_manage=wm.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN),
                        )
                    )
        else:
            acc.domain_id = dom_obj.id if dom_obj else acc.domain_id
            acc.stalwart_account_id = str(ra.get("id") or acc.stalwart_account_id)
            acc.aliases_json = aliases
            acc.quota_bytes = quota_disk
            acc.used_quota_bytes = used_disk
            if not (acc.slug or "").strip():
                acc.slug = await _generate_account_slug(
                    session,
                    workspace_id,
                    email_address=acc.email_address,
                    display_name=acc.display_name,
                    exclude_id=acc.id,
                )
        accounts_synced += 1

    await session.commit()
    domains = await list_admin_domains(session, workspace_id)
    accounts = await list_admin_accounts(session, workspace_id, actor)
    return WebmailSyncResponse(
        domains_synced=domains_synced,
        accounts_synced=accounts_synced,
        domains=domains,
        accounts=accounts,
    )
