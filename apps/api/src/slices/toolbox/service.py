"""Lógica de negócio e motor de importação assíncrona em lotes da fatia `toolbox`."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.queue import get_queue
from src.slices.audit.service import log_audit_event
from src.slices.toolbox.connectors import FetchedEmail
from src.slices.toolbox.connectors.gmail_api import fetch_gmail_api_batch, list_gmail_labels
from src.slices.toolbox.connectors.imap_connector import (
    fetch_imap_batch,
    normalize_imap_password,
    test_and_list_imap_folders,
)
from src.slices.toolbox.crypto import (
    decrypt_json,
    decrypt_secret,
    encrypt_json,
    encrypt_secret,
    verify_oauth_state,
)
from src.slices.toolbox.models import (
    ToolboxMailConnection,
    ToolboxMailImportItem,
    ToolboxMailImportJob,
    ToolboxWorkspaceOAuthConfig,
)
from src.slices.toolbox.oauth_google import (
    build_google_authorize_url,
    exchange_google_code,
    refresh_google_access_token,
    resolve_effective_google_oauth_credentials,
    resolve_google_redirect_uri,
)
from src.slices.toolbox.schemas import (
    ToolboxConnectionTestResponse,
    ToolboxFolderInfo,
    ToolboxGoogleOAuthAuthorizeRequest,
    ToolboxGoogleOAuthAuthorizeResponse,
    ToolboxGoogleOAuthConfigRead,
    ToolboxGoogleOAuthConfigUpsert,
    ToolboxImapConnectionCreate,
    ToolboxMailConnectionRead,
    ToolboxMailImportItemRead,
    ToolboxMailImportJobCreate,
    ToolboxMailImportJobRead,
    ToolboxMailImportOptions,
    ToolboxOAuthSecretRevealResponse,
    ToolboxTargetAccountItem,
)

BATCH_TASK_NAME = "run_toolbox_email_import_batch_task"


def get_stalwart_client() -> Any:
    """Fábrica lazy do cliente Stalwart (preserva Deletion Test e permite mock em testes)."""
    try:
        from src.slices.webmail.service import get_stalwart_client as _webmail_client
    except ImportError as exc:  # pragma: no cover
        raise AppException(
            message="Fatia de Webmail não está instalada neste ambiente.",
            status_code=503,
            code="WEBMAIL_SLICE_UNAVAILABLE",
        ) from exc
    return _webmail_client()


def _preview_client_id(client_id: str | None) -> str | None:
    clean = (client_id or "").strip()
    if not clean:
        return None
    if len(clean) <= 14:
        return clean[:4] + "…"
    return f"{clean[:10]}…{clean[-8:]}"


def _serialize_connection(conn: ToolboxMailConnection) -> ToolboxMailConnectionRead:
    raw_folders = conn.folders_cache_json or []
    folders = [ToolboxFolderInfo(**item) for item in raw_folders if isinstance(item, dict)]
    return ToolboxMailConnectionRead(
        id=conn.id,
        workspace_id=conn.workspace_id,
        name=conn.name,
        provider=conn.provider,
        source_email=conn.source_email,
        imap_host=conn.imap_host,
        imap_port=conn.imap_port,
        imap_security=conn.imap_security,
        has_credentials=bool(conn.credentials_encrypted),
        status=conn.status,
        last_tested_at=conn.last_tested_at,
        last_error=conn.last_error,
        folders=folders,
        created_at=conn.created_at,
        updated_at=conn.updated_at,
    )


def _serialize_job(job: ToolboxMailImportJob) -> ToolboxMailImportJobRead:
    opts = ToolboxMailImportOptions(**(job.options_json or {}))
    total = int(job.total_discovered or 0)
    processed = int(job.processed_count or 0)
    if job.status in ("completed", "completed_with_errors"):
        progress = 100.0
    elif total > 0:
        progress = round(min(99.5, (processed / total) * 100.0), 1)
    else:
        progress = 0.0
    return ToolboxMailImportJobRead(
        id=job.id,
        workspace_id=job.workspace_id,
        connection_id=job.connection_id,
        target_webmail_account_id=job.target_webmail_account_id,
        target_email=job.target_email,
        source_email=job.source_email,
        provider=job.provider,
        status=job.status,
        options=opts,
        total_discovered=total,
        processed_count=processed,
        imported_count=int(job.imported_count or 0),
        skipped_count=int(job.skipped_count or 0),
        failed_count=int(job.failed_count or 0),
        bytes_imported=int(job.bytes_imported or 0),
        progress_percent=progress,
        current_folder=job.current_folder,
        last_error=job.last_error,
        started_at=job.started_at,
        finished_at=job.finished_at,
        heartbeat_at=job.heartbeat_at,
        runs_count=int(job.runs_count or 1),
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


# ----------------------------------------------------------------------
# Configuração OAuth Google por Workspace
# ----------------------------------------------------------------------


async def get_google_oauth_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    request: Request | None = None,
) -> ToolboxGoogleOAuthConfigRead:
    server_configured = bool(settings.GOOGLE_CLIENT_ID.strip() and settings.GOOGLE_CLIENT_SECRET.strip())
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "google",
            )
        )
    ).first()
    has_workspace_secret = bool(
        ws_cfg and (decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip()
    )
    ws_configured = bool(
        ws_cfg
        and ws_cfg.is_enabled
        and ws_cfg.client_id.strip()
        and has_workspace_secret
    )
    effective_client_id = (
        ws_cfg.client_id if ws_configured and ws_cfg else (settings.GOOGLE_CLIENT_ID or None)
    )
    return ToolboxGoogleOAuthConfigRead(
        server_configured=server_configured,
        workspace_override_configured=ws_configured,
        effective_configured=server_configured or ws_configured,
        client_id_preview=_preview_client_id(effective_client_id),
        has_workspace_secret=has_workspace_secret,
        is_enabled=ws_cfg.is_enabled if ws_cfg else True,
        redirect_uri=resolve_google_redirect_uri(request),
    )


async def reveal_google_oauth_secret(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user_email: str | None,
    request: Request | None = None,
) -> ToolboxOAuthSecretRevealResponse:
    """Descriptografa e retorna o Client Secret Google salvo exclusivamente no workspace."""
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "google",
            )
        )
    ).first()
    secret = (decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip() if ws_cfg else ""
    if ws_cfg is None or not secret:
        raise AppException(
            message="Nenhum Client Secret salvo para o Google OAuth neste workspace.",
            status_code=404,
            code="TOOLBOX_OAUTH_SECRET_NOT_FOUND",
        )
    await log_audit_event(
        action="toolbox.google_oauth_secret.revealed",
        resource_type="toolbox_oauth_config",
        resource_id=str(ws_cfg.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        request=request,
    )
    return ToolboxOAuthSecretRevealResponse(client_secret=secret)


async def upsert_google_oauth_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxGoogleOAuthConfigUpsert,
    request: Request | None = None,
) -> ToolboxGoogleOAuthConfigRead:
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "google",
            )
        )
    ).first()
    clean_client_id = payload.client_id.strip()
    clean_secret = (payload.client_secret or "").strip()

    if ws_cfg is None:
        if not clean_secret:
            raise AppException(
                message="Informe o Client Secret do Google OAuth ao criar a configuração.",
                status_code=422,
                code="TOOLBOX_OAUTH_SECRET_REQUIRED",
            )
        ws_cfg = ToolboxWorkspaceOAuthConfig(
            workspace_id=workspace_id,
            provider="google",
            client_id=clean_client_id,
            client_secret_encrypted=encrypt_secret(clean_secret),
            is_enabled=payload.is_enabled,
            updated_by_id=user_id,
        )
        session.add(ws_cfg)
    else:
        ws_cfg.client_id = clean_client_id
        if clean_secret:
            ws_cfg.client_secret_encrypted = encrypt_secret(clean_secret)
        ws_cfg.is_enabled = payload.is_enabled
        ws_cfg.updated_by_id = user_id

    await session.commit()
    return await get_google_oauth_config(session, workspace_id, request)


async def create_google_oauth_authorize(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxGoogleOAuthAuthorizeRequest,
    request: Request | None = None,
) -> ToolboxGoogleOAuthAuthorizeResponse:
    client_id, _, _ = await resolve_effective_google_oauth_credentials(session, workspace_id)
    redirect_uri = resolve_google_redirect_uri(request)
    url = build_google_authorize_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        workspace_id=workspace_id,
        user_id=user_id,
        connection_name=payload.connection_name,
        return_path=payload.return_path,
    )
    return ToolboxGoogleOAuthAuthorizeResponse(authorization_url=url, redirect_uri=redirect_uri)


async def complete_google_oauth_callback(
    session: AsyncSession,
    *,
    code: str | None,
    state: str | None,
    error: str | None,
    request: Request | None = None,
) -> tuple[str, uuid.UUID | None, str | None]:
    """Processa retorno OAuth do Google e retorna `(return_path, connection_id, error_reason)`."""
    if not state:
        return "/tools/importar-emails", None, (error or "Parametro state ausente.")

    state_data = verify_oauth_state(state)
    workspace_id = uuid.UUID(str(state_data["workspace_id"]))
    user_id = uuid.UUID(str(state_data["user_id"]))
    return_path = str(state_data.get("return_path") or "/tools/importar-emails")
    custom_name = str(state_data.get("connection_name") or "").strip()

    if error:
        return return_path, None, f"Autorização recusada pelo Google ({error})."
    if not code:
        return return_path, None, "Código OAuth não retornado pelo Google."

    client_id, client_secret, _ = await resolve_effective_google_oauth_credentials(session, workspace_id)
    redirect_uri = resolve_google_redirect_uri(request)
    token_bundle = await exchange_google_code(
        code=code,
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
    )
    source_email = token_bundle["email"]
    expires_at = int(time.time()) + int(token_bundle.get("expires_in") or 3600)

    # Atualiza conexão OAuth existente para o mesmo e-mail no workspace ou cria nova
    existing = (
        await session.scalars(
            select(ToolboxMailConnection).where(
                ToolboxMailConnection.workspace_id == workspace_id,
                ToolboxMailConnection.provider == "gmail_oauth",
                ToolboxMailConnection.source_email == source_email,
            )
        )
    ).first()

    prev_creds = decrypt_json(existing.credentials_encrypted) if existing and existing.credentials_encrypted else {}
    refresh_token = token_bundle.get("refresh_token") or str(prev_creds.get("refresh_token") or "")
    creds_payload = {
        "access_token": token_bundle["access_token"],
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "scope": token_bundle.get("scope") or "",
    }
    encrypted_creds = encrypt_json(creds_payload)

    folders_data: list[dict[str, Any]] = []
    last_error: str | None = None
    status = "connected"
    try:
        folders, _, _ = await list_gmail_labels(token_bundle["access_token"])
        folders_data = [f.model_dump() for f in folders]
    except Exception as exc:
        last_error = str(exc)[:400]

    now = datetime.now(UTC)
    if existing is None:
        conn = ToolboxMailConnection(
            workspace_id=workspace_id,
            created_by_id=user_id,
            name=custom_name or f"Google ({source_email})",
            provider="gmail_oauth",
            source_email=source_email,
            imap_host=None,
            imap_port=993,
            imap_security="ssl",
            credentials_encrypted=encrypted_creds,
            status=status,
            last_tested_at=now,
            last_error=last_error,
            folders_cache_json=folders_data,
        )
        session.add(conn)
        await session.flush()
        conn_id = conn.id
    else:
        if custom_name:
            existing.name = custom_name
        existing.credentials_encrypted = encrypted_creds
        existing.status = status
        existing.last_tested_at = now
        existing.last_error = last_error
        if folders_data:
            existing.folders_cache_json = folders_data
        conn_id = existing.id

    await session.commit()
    return return_path, conn_id, None


# ----------------------------------------------------------------------
# Conexões de Origem
# ----------------------------------------------------------------------


async def list_connections(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ToolboxMailConnectionRead]:
    rows = (
        await session.scalars(
            select(ToolboxMailConnection)
            .where(ToolboxMailConnection.workspace_id == workspace_id)
            .order_by(ToolboxMailConnection.created_at.desc())
        )
    ).all()
    return [_serialize_connection(row) for row in rows]


async def create_imap_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxImapConnectionCreate,
) -> ToolboxMailConnectionRead:
    clean_email = str(payload.source_email).strip().lower()
    clean_host = payload.imap_host.strip()
    clean_password = normalize_imap_password(clean_host, payload.password)
    folders_data: list[dict[str, Any]] = []
    tested_at: datetime | None = None

    if payload.test_on_create:
        folders, _, _ = await test_and_list_imap_folders(
            host=clean_host,
            port=payload.imap_port,
            security=payload.imap_security,
            email_addr=clean_email,
            password=clean_password,
        )
        folders_data = [f.model_dump() for f in folders]
        tested_at = datetime.now(UTC)

    conn = ToolboxMailConnection(
        workspace_id=workspace_id,
        created_by_id=user_id,
        name=payload.name.strip(),
        provider=payload.provider,
        source_email=clean_email,
        imap_host=clean_host,
        imap_port=payload.imap_port,
        imap_security=payload.imap_security,
        credentials_encrypted=encrypt_json({"password": clean_password}),
        status="connected",
        last_tested_at=tested_at,
        last_error=None,
        folders_cache_json=folders_data,
    )
    session.add(conn)
    await session.commit()
    await session.refresh(conn)
    return _serialize_connection(conn)


async def delete_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> None:
    conn = (
        await session.scalars(
            select(ToolboxMailConnection).where(
                ToolboxMailConnection.id == connection_id,
                ToolboxMailConnection.workspace_id == workspace_id,
            )
        )
    ).first()
    if conn is None:
        raise NotFoundException(message="Conexão de e-mail não encontrada.")
    await session.delete(conn)
    await session.commit()


async def _ensure_valid_google_access_token(
    session: AsyncSession,
    conn: ToolboxMailConnection,
) -> tuple[str, dict[str, Any]]:
    creds = decrypt_json(conn.credentials_encrypted)
    access_token = str(creds.get("access_token") or "")
    refresh_token = str(creds.get("refresh_token") or "")
    expires_at = int(creds.get("expires_at") or 0)

    if access_token and expires_at > int(time.time()) + 120:
        return access_token, creds

    client_id, client_secret, _ = await resolve_effective_google_oauth_credentials(
        session, conn.workspace_id
    )
    refreshed = await refresh_google_access_token(
        refresh_token=refresh_token,
        client_id=client_id,
        client_secret=client_secret,
    )
    creds["access_token"] = refreshed["access_token"]
    creds["expires_at"] = int(time.time()) + int(refreshed.get("expires_in") or 3600)
    conn.credentials_encrypted = encrypt_json(creds)
    await session.flush()
    return str(creds["access_token"]), creds


async def test_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> ToolboxConnectionTestResponse:
    conn = (
        await session.scalars(
            select(ToolboxMailConnection).where(
                ToolboxMailConnection.id == connection_id,
                ToolboxMailConnection.workspace_id == workspace_id,
            )
        )
    ).first()
    if conn is None:
        raise NotFoundException(message="Conexão de e-mail não encontrada.")

    now = datetime.now(UTC)
    try:
        if conn.provider == "gmail_oauth":
            access_token, _ = await _ensure_valid_google_access_token(session, conn)
            folders, _, estimated = await list_gmail_labels(access_token)
            msg = f"Conectado ao Gmail API ({conn.source_email}). {len(folders)} marcadores encontrados."
        else:
            creds = decrypt_json(conn.credentials_encrypted)
            password = str(creds.get("password") or "")
            if not password:
                raise AppException(
                    message="Senha IMAP não encontrada na conexão.",
                    status_code=400,
                    code="TOOLBOX_IMAP_CREDENTIALS_MISSING",
                )
            effective_host = conn.imap_host or "imap.gmail.com"
            effective_password = normalize_imap_password(effective_host, password)
            folders, estimated, supports_gm = await test_and_list_imap_folders(
                host=effective_host,
                port=conn.imap_port,
                security=conn.imap_security,
                email_addr=conn.source_email,
                password=effective_password,
            )
            mode_label = "Gmail X-GM-EXT-1" if supports_gm else "IMAP padrão"
            msg = f"Conexão {mode_label} validada ({len(folders)} pastas encontradas)."

        conn.status = "connected"
        conn.last_tested_at = now
        conn.last_error = None
        conn.folders_cache_json = [f.model_dump() for f in folders]
        await session.commit()
        return ToolboxConnectionTestResponse(
            ok=True,
            message=msg,
            folders=folders,
            estimated_messages=estimated,
        )
    except Exception as exc:
        conn.status = "error"
        conn.last_tested_at = now
        conn.last_error = str(exc)[:500]
        await session.commit()
        if isinstance(exc, AppException):
            raise
        raise AppException(message=f"Falha ao testar conexão: {exc}", status_code=502) from exc


# ----------------------------------------------------------------------
# Contas de destino no Webmail (lazy import para preservar Deletion Test)
# ----------------------------------------------------------------------


async def list_target_webmail_accounts(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ToolboxTargetAccountItem]:
    try:
        from src.slices.webmail.models import WebmailAccount
    except ImportError:  # pragma: no cover
        return []

    rows = (
        await session.scalars(
            select(WebmailAccount)
            .where(
                WebmailAccount.workspace_id == workspace_id,
                WebmailAccount.is_active.is_(True),
            )
            .order_by(WebmailAccount.email_address.asc())
        )
    ).all()
    return [
        ToolboxTargetAccountItem(
            id=str(acc.id),
            email_address=acc.email_address,
            display_name=acc.display_name,
            account_type=acc.account_type,
            stalwart_account_id=acc.stalwart_account_id,
            is_active=acc.is_active,
        )
        for acc in rows
    ]


async def _get_target_webmail_account(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
) -> ToolboxTargetAccountItem:
    accounts = await list_target_webmail_accounts(session, workspace_id)
    for acc in accounts:
        if acc.id == str(account_id):
            return acc
    raise NotFoundException(
        message="Caixa de destino no Webmail não encontrada ou inativa neste workspace."
    )


# ----------------------------------------------------------------------
# Jobs de Importação & Worker em Lotes
# ----------------------------------------------------------------------


async def list_jobs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ToolboxMailImportJobRead]:
    rows = (
        await session.scalars(
            select(ToolboxMailImportJob)
            .where(ToolboxMailImportJob.workspace_id == workspace_id)
            .order_by(ToolboxMailImportJob.created_at.desc())
        )
    ).all()
    return [_serialize_job(row) for row in rows]


async def get_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxMailImportJobRead:
    job = (
        await session.scalars(
            select(ToolboxMailImportJob).where(
                ToolboxMailImportJob.id == job_id,
                ToolboxMailImportJob.workspace_id == workspace_id,
            )
        )
    ).first()
    if job is None:
        raise NotFoundException(message="Job de importação não encontrado.")
    return _serialize_job(job)


async def list_job_errors(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    limit: int = 100,
) -> list[ToolboxMailImportItemRead]:
    job = await _load_job_for_action(session, workspace_id, job_id)
    rows = (
        await session.scalars(
            select(ToolboxMailImportItem)
            .where(
                ToolboxMailImportItem.workspace_id == workspace_id,
                ToolboxMailImportItem.source_email == job.source_email,
                ToolboxMailImportItem.target_email == job.target_email,
                ToolboxMailImportItem.status.in_(("failed", "skipped_too_large")),
            )
            .order_by(
                ToolboxMailImportItem.updated_at.desc(),
                ToolboxMailImportItem.created_at.desc(),
            )
            .limit(max(1, min(limit, 500)))
        )
    ).all()
    return [ToolboxMailImportItemRead.model_validate(row) for row in rows]


async def _enqueue_import_batch(job_id: uuid.UUID) -> None:
    queue = await get_queue()
    await queue.enqueue(BATCH_TASK_NAME, str(job_id))


async def create_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxMailImportJobCreate,
) -> ToolboxMailImportJobRead:
    conn = (
        await session.scalars(
            select(ToolboxMailConnection).where(
                ToolboxMailConnection.id == payload.connection_id,
                ToolboxMailConnection.workspace_id == workspace_id,
            )
        )
    ).first()
    if conn is None:
        raise NotFoundException(message="Conexão de origem não encontrada.")
    if not conn.credentials_encrypted:
        raise AppException(
            message="Esta conexão não possui credenciais salvas. Reconecte antes de iniciar.",
            status_code=400,
        )

    target_acc = await _get_target_webmail_account(
        session, workspace_id, payload.target_webmail_account_id
    )

    job = ToolboxMailImportJob(
        workspace_id=workspace_id,
        connection_id=conn.id,
        created_by_id=user_id,
        target_webmail_account_id=payload.target_webmail_account_id,
        target_email=target_acc.email_address,
        source_email=conn.source_email,
        provider=conn.provider,
        status="pending",
        options_json=payload.options.model_dump(),
        cursor_json={},
        runs_count=1,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    await _enqueue_import_batch(job.id)
    return _serialize_job(job)


async def _load_job_for_action(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxMailImportJob:
    job = (
        await session.scalars(
            select(ToolboxMailImportJob).where(
                ToolboxMailImportJob.id == job_id,
                ToolboxMailImportJob.workspace_id == workspace_id,
            )
        )
    ).first()
    if job is None:
        raise NotFoundException(message="Job de importação não encontrado.")
    return job


async def pause_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxMailImportJobRead:
    job = await _load_job_for_action(session, workspace_id, job_id)
    if job.status not in ("pending", "running"):
        raise AppException(
            message="Somente importações pendentes ou em execução podem ser pausadas.",
            status_code=400,
        )
    job.status = "paused"
    job.heartbeat_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(job)
    return _serialize_job(job)


async def resume_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxMailImportJobRead:
    job = await _load_job_for_action(session, workspace_id, job_id)
    if job.status not in ("paused", "failed"):
        raise AppException(
            message="Somente importações pausadas ou com falha podem ser retomadas.",
            status_code=400,
        )
    if not job.connection_id:
        raise AppException(
            message="A conexão original deste job foi removida. Crie uma nova importação.",
            status_code=400,
        )
    job.status = "pending"
    job.last_error = None
    job.finished_at = None
    job.heartbeat_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(job)
    await _enqueue_import_batch(job.id)
    return _serialize_job(job)


async def cancel_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxMailImportJobRead:
    job = await _load_job_for_action(session, workspace_id, job_id)
    if job.status in ("completed", "completed_with_errors", "cancelled"):
        return _serialize_job(job)
    job.status = "cancelled"
    job.finished_at = datetime.now(UTC)
    job.heartbeat_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(job)
    return _serialize_job(job)


async def trigger_delta_sync(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxMailImportJobRead:
    job = await _load_job_for_action(session, workspace_id, job_id)
    if job.status in ("pending", "running"):
        raise AppException(
            message="Esta importação já está em andamento.",
            status_code=400,
        )
    if not job.connection_id:
        raise AppException(
            message="A conexão original foi removida; conecte a conta novamente para rodar o Delta.",
            status_code=400,
        )
    job.cursor_json = {}
    job.status = "pending"
    job.last_error = None
    job.finished_at = None
    job.runs_count = int(job.runs_count or 1) + 1
    job.heartbeat_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(job)
    await _enqueue_import_batch(job.id)
    return _serialize_job(job)


# ----------------------------------------------------------------------
# Resolução de pastas Stalwart e processamento de lote
# ----------------------------------------------------------------------


class _StalwartMailboxResolver:
    """Resolve e cria sob demanda pastas de sistema e marcadores hierárquicos no Stalwart."""

    def __init__(
        self,
        client: Any,
        target_email: str,
        stalwart_account_id: str,
        raw_mailboxes: list[dict[str, Any]],
        *,
        create_missing_folders: bool,
    ) -> None:
        self.client = client
        self.target_email = target_email
        self.stalwart_account_id = stalwart_account_id
        self.create_missing_folders = create_missing_folders
        self.by_role: dict[str, str] = {}
        self.by_path: dict[tuple[str | None, str], str] = {}
        self._index_mailboxes(raw_mailboxes)

    def _index_mailboxes(self, raw_mailboxes: list[dict[str, Any]]) -> None:
        for mb in raw_mailboxes:
            mb_id = str(mb.get("id") or "").strip()
            if not mb_id:
                continue
            role = str(mb.get("role") or "").strip().lower()
            name = str(mb.get("name") or "").strip()
            parent_id = str(mb.get("parentId")).strip() if mb.get("parentId") else None
            if role:
                self.by_role[role] = mb_id
            if name:
                self.by_path[(parent_id, name.lower())] = mb_id

    async def _ensure_role(self, role: str, default_name: str) -> str | None:
        if role in self.by_role:
            return self.by_role[role]
        if not self.create_missing_folders:
            return self.by_role.get("inbox")
        created = await self.client.create_mailbox(
            mailbox_email=self.target_email,
            stalwart_account_id=self.stalwart_account_id,
            name=default_name,
            parent_id=None,
            role=role,
        )
        mb_id = str(created.get("id") or "").strip()
        if mb_id:
            self.by_role[role] = mb_id
            self.by_path[(None, default_name.lower())] = mb_id
            return mb_id
        return self.by_role.get("inbox")

    async def _ensure_custom_path(self, label_path: str) -> str | None:
        segments = [seg.strip() for seg in label_path.split("/") if seg.strip()]
        if not segments:
            return None
        parent_id: str | None = None
        for seg in segments:
            key = (parent_id, seg.lower())
            existing_id = self.by_path.get(key)
            if existing_id:
                parent_id = existing_id
                continue
            if not self.create_missing_folders:
                return None
            created = await self.client.create_mailbox(
                mailbox_email=self.target_email,
                stalwart_account_id=self.stalwart_account_id,
                name=seg,
                parent_id=parent_id,
                role=None,
            )
            new_id = str(created.get("id") or "").strip()
            if not new_id:
                return None
            self.by_path[key] = new_id
            parent_id = new_id
        return parent_id

    async def resolve_mailbox_ids(self, item: FetchedEmail) -> list[str]:
        role_defaults = {
            "inbox": "Inbox",
            "sent": "Sent",
            "drafts": "Drafts",
            "archive": "Arquivo",
            "trash": "Trash",
            "junk": "Junk",
        }
        resolved: list[str] = []
        for role in item.system_roles:
            mb_id = await self._ensure_role(role, role_defaults.get(role, role.capitalize()))
            if mb_id and mb_id not in resolved:
                resolved.append(mb_id)

        for label in item.custom_labels:
            mb_id = await self._ensure_custom_path(label)
            if mb_id and mb_id not in resolved:
                resolved.append(mb_id)

        if not resolved:
            fallback_id = await self._ensure_role("archive", "Arquivo")
            if fallback_id:
                resolved.append(fallback_id)
        return resolved


async def _record_import_item(
    session: AsyncSession,
    *,
    job: ToolboxMailImportJob,
    item: FetchedEmail,
    status: str,
    stalwart_email_id: str | None = None,
    error_message: str | None = None,
) -> str:
    """Grava ou atualiza item deduplicado (Upsert idempotente: failed -> imported)."""
    clean_error = error_message[:1000] if error_message else None
    existing = (
        await session.scalars(
            select(ToolboxMailImportItem).where(
                ToolboxMailImportItem.workspace_id == job.workspace_id,
                ToolboxMailImportItem.source_email == job.source_email,
                ToolboxMailImportItem.target_email == job.target_email,
                ToolboxMailImportItem.external_key == item.external_key,
            )
        )
    ).first()
    if existing is not None:
        if existing.status == "imported":
            if stalwart_email_id and not existing.stalwart_email_id:
                existing.stalwart_email_id = stalwart_email_id
            if item.message_id_header and not existing.message_id_header:
                existing.message_id_header = item.message_id_header
            if item.subject and not existing.subject:
                existing.subject = item.subject
            await session.flush()
            return "already_imported"
        existing.job_id = job.id
        existing.status = status
        existing.stalwart_email_id = stalwart_email_id
        existing.error_message = clean_error
        if item.size_bytes:
            existing.size_bytes = item.size_bytes
        if item.subject:
            existing.subject = item.subject
        if item.message_id_header:
            existing.message_id_header = item.message_id_header
        await session.flush()
        return "updated"

    try:
        async with session.begin_nested():
            row = ToolboxMailImportItem(
                workspace_id=job.workspace_id,
                job_id=job.id,
                source_email=job.source_email,
                target_email=job.target_email,
                external_key=item.external_key,
                message_id_header=item.message_id_header,
                subject=item.subject,
                stalwart_email_id=stalwart_email_id,
                status=status,
                size_bytes=item.size_bytes,
                error_message=clean_error,
            )
            session.add(row)
            await session.flush()
        return "inserted"
    except IntegrityError:
        raced = (
            await session.scalars(
                select(ToolboxMailImportItem).where(
                    ToolboxMailImportItem.workspace_id == job.workspace_id,
                    ToolboxMailImportItem.source_email == job.source_email,
                    ToolboxMailImportItem.target_email == job.target_email,
                    ToolboxMailImportItem.external_key == item.external_key,
                )
            )
        ).first()
        if raced is not None and raced.status != "imported":
            raced.job_id = job.id
            raced.status = status
            raced.stalwart_email_id = stalwart_email_id
            raced.error_message = clean_error
            if item.size_bytes:
                raced.size_bytes = item.size_bytes
            if item.subject:
                raced.subject = item.subject
            if item.message_id_header:
                raced.message_id_header = item.message_id_header
            await session.flush()
            return "updated"
        return "already_imported"


async def _reconcile_job_counters(
    session: AsyncSession,
    job: ToolboxMailImportJob,
) -> None:
    """Recalcula contadores reais do job a partir do estado persistido em toolbox_mail_import_items."""
    rows = (
        await session.execute(
            select(
                ToolboxMailImportItem.status,
                func.count(ToolboxMailImportItem.id),
                func.coalesce(func.sum(ToolboxMailImportItem.size_bytes), 0),
            )
            .where(
                ToolboxMailImportItem.workspace_id == job.workspace_id,
                ToolboxMailImportItem.source_email == job.source_email,
                ToolboxMailImportItem.target_email == job.target_email,
            )
            .group_by(ToolboxMailImportItem.status)
        )
    ).all()

    imported_count = 0
    bytes_imported = 0
    failed_count = 0
    skipped_count = 0
    for st, cnt, total_sz in rows:
        cnt_int = int(cnt or 0)
        sz_int = int(total_sz or 0)
        if st == "imported":
            imported_count += cnt_int
            bytes_imported += sz_int
        elif st == "failed":
            failed_count += cnt_int
        elif st in ("skipped_too_large", "skipped_duplicate"):
            skipped_count += cnt_int

    processed_count = imported_count + failed_count + skipped_count
    job.imported_count = imported_count
    job.bytes_imported = bytes_imported
    job.failed_count = failed_count
    job.skipped_count = skipped_count
    job.processed_count = processed_count
    if int(job.total_discovered or 0) < processed_count:
        job.total_discovered = processed_count


async def process_import_batch(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    batch_limit: int = 40,
    time_budget_seconds: float = 90.0,
) -> dict[str, Any]:
    """Processa um lote seguro de importação e indica se deve continuar no próximo job Arq."""
    job = (
        await session.scalars(
            select(ToolboxMailImportJob)
            .where(ToolboxMailImportJob.id == job_id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
    ).first()
    if job is None:
        exists_id = await session.scalar(
            select(ToolboxMailImportJob.id).where(ToolboxMailImportJob.id == job_id)
        )
        if exists_id is not None:
            return {"status": "locked", "continue": False}
        return {"status": "not_found", "continue": False}
    if job.status not in ("pending", "running"):
        return {"status": job.status, "continue": False}

    conn = (
        await session.scalars(
            select(ToolboxMailConnection).where(ToolboxMailConnection.id == job.connection_id)
        )
    ).first()
    if conn is None or not conn.credentials_encrypted:
        job.status = "failed"
        job.last_error = "Conexão de origem removida ou sem credenciais."
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"status": "failed", "continue": False}

    now = datetime.now(UTC)
    if job.started_at is None:
        job.started_at = now
    job.status = "running"
    job.heartbeat_at = now
    await session.flush()

    options = ToolboxMailImportOptions(**(job.options_json or {}))
    prev_cursor = dict(job.cursor_json or {})
    started_monotonic = time.monotonic()

    try:
        existing_item_rows = (
            await session.execute(
                select(
                    ToolboxMailImportItem.external_key,
                    ToolboxMailImportItem.status,
                ).where(
                    ToolboxMailImportItem.workspace_id == job.workspace_id,
                    ToolboxMailImportItem.source_email == job.source_email,
                    ToolboxMailImportItem.target_email == job.target_email,
                )
            )
        ).all()
        already_imported_keys = {
            str(ext_key) for ext_key, st in existing_item_rows if st == "imported"
        }
        previously_failed_keys = {
            str(ext_key) for ext_key, st in existing_item_rows if st != "imported"
        }

        stalwart = get_stalwart_client()
        sess_info = await stalwart.get_session(job.target_email)
        stalwart_account_id = str(sess_info["account_id"])
        raw_mailboxes = await stalwart.list_mailboxes(job.target_email, stalwart_account_id)
        resolver = _StalwartMailboxResolver(
            stalwart,
            job.target_email,
            stalwart_account_id,
            raw_mailboxes,
            create_missing_folders=options.create_missing_folders,
        )

        if conn.provider == "gmail_oauth":
            access_token, _ = await _ensure_valid_google_access_token(session, conn)
            label_name_map = {
                str(f["id"]): str(f["name"])
                for f in (conn.folders_cache_json or [])
                if isinstance(f, dict) and f.get("id")
            }
            if not label_name_map:
                folders, label_name_map, _ = await list_gmail_labels(access_token)
                conn.folders_cache_json = [f.model_dump() for f in folders]
                await session.flush()

            batch_res = await fetch_gmail_api_batch(
                access_token=access_token,
                label_name_map=label_name_map,
                options=options,
                cursor=dict(prev_cursor),
                already_imported_keys=already_imported_keys,
                batch_limit=batch_limit,
            )
        else:
            creds = decrypt_json(conn.credentials_encrypted)
            password = str(creds.get("password") or "")
            batch_res = await fetch_imap_batch(
                host=conn.imap_host or "imap.gmail.com",
                port=conn.imap_port,
                security=conn.imap_security,
                email_addr=conn.source_email,
                password=password,
                options=options,
                cursor=dict(prev_cursor),
                already_imported_keys=already_imported_keys,
                batch_limit=batch_limit,
            )

        items: list[FetchedEmail] = list(batch_res.get("items") or [])
        if int(batch_res.get("total_discovered") or 0) > int(job.total_discovered or 0):
            job.total_discovered = int(batch_res["total_discovered"])
        if batch_res.get("current_folder"):
            job.current_folder = str(batch_res["current_folder"])[:255]

        max_bytes = options.max_message_mb * 1024 * 1024
        early_exit = False
        throttled_defer_seconds: int | None = None

        for idx, item in enumerate(items):
            if idx > 0 and idx % 5 == 0:
                await session.refresh(job, attribute_names=["status"])
                if job.status in ("paused", "cancelled"):
                    await _reconcile_job_counters(session, job)
                    await session.commit()
                    return {"status": job.status, "continue": False}

            if time.monotonic() - started_monotonic > time_budget_seconds and idx > 0:
                # Preserva o cursor anterior para não pular os itens restantes deste lote
                early_exit = True
                break

            if item.external_key in already_imported_keys:
                continue

            if item.size_bytes > max_bytes or not item.raw_rfc822:
                await _record_import_item(
                    session,
                    job=job,
                    item=item,
                    status="skipped_too_large",
                    error_message=f"Mensagem ({item.size_bytes} bytes) excede limite de {options.max_message_mb} MB.",
                )
                continue

            try:
                mailbox_ids = await resolver.resolve_mailbox_ids(item)
                stalwart_id = ""

                # Em retentativas/Delta sobre itens antes com falha, verifica se o Message-ID já existe no Stalwart
                if (
                    item.external_key in previously_failed_keys
                    and item.message_id_header
                    and hasattr(stalwart, "find_email_by_message_id")
                ):
                    existing_remote = await stalwart.find_email_by_message_id(
                        job.target_email,
                        stalwart_account_id,
                        item.message_id_header,
                        received_at=item.received_at,
                        subject=item.subject,
                    )
                    if existing_remote and existing_remote.get("id"):
                        stalwart_id = str(existing_remote["id"])
                        remote_mbs = dict(existing_remote.get("mailboxIds") or {})
                        missing_mbs = [mid for mid in mailbox_ids if mid not in remote_mbs]
                        if missing_mbs and hasattr(stalwart, "update_emails"):
                            patch = {f"mailboxIds/{mid}": True for mid in missing_mbs}
                            await stalwart.update_emails(
                                job.target_email,
                                stalwart_account_id,
                                updates={stalwart_id: patch},
                            )

                if not stalwart_id:
                    imported = await stalwart.import_email(
                        mailbox_email=job.target_email,
                        stalwart_account_id=stalwart_account_id,
                        raw_rfc822=item.raw_rfc822,
                        mailbox_ids=mailbox_ids,
                        keywords=item.keywords,
                        received_at=item.received_at,
                    )
                    stalwart_id = str(imported.get("id") or "")

                await _record_import_item(
                    session,
                    job=job,
                    item=item,
                    status="imported",
                    stalwart_email_id=stalwart_id,
                )
                already_imported_keys.add(item.external_key)
                previously_failed_keys.discard(item.external_key)
            except AppException as app_exc:
                if app_exc.status_code == 429 or app_exc.code == "STALWART_RATE_LIMITED":
                    retry_hint = None
                    if isinstance(app_exc.details, dict):
                        retry_hint = app_exc.details.get("retry_after")
                    throttled_defer_seconds = max(15, min(300, int(retry_hint or 60)))
                    early_exit = True
                    job.last_error = (
                        "Aguardando liberação de cota temporária do Stalwart "
                        f"(retomada automática em {throttled_defer_seconds}s)."
                    )
                    logger.warning(
                        f"[ToolBox] Rate limit Stalwart (HTTP 429) no job {job.id} no item "
                        f"'{item.external_key}'; reagendando lote em {throttled_defer_seconds}s "
                        "sem marcar item como falha."
                    )
                    break
                logger.warning(
                    f"[ToolBox] Falha ao importar item '{item.external_key}' do job {job.id}: {app_exc}"
                )
                await _record_import_item(
                    session,
                    job=job,
                    item=item,
                    status="failed",
                    error_message=str(app_exc),
                )
                previously_failed_keys.add(item.external_key)
            except Exception as msg_exc:
                logger.warning(
                    f"[ToolBox] Falha ao importar item '{item.external_key}' do job {job.id}: {msg_exc}"
                )
                await _record_import_item(
                    session,
                    job=job,
                    item=item,
                    status="failed",
                    error_message=str(msg_exc),
                )
                previously_failed_keys.add(item.external_key)

            job.current_folder = item.folder_label[:255] if item.folder_label else job.current_folder

        await _reconcile_job_counters(session, job)
        await session.refresh(job, attribute_names=["status"])
        if job.status in ("paused", "cancelled"):
            job.heartbeat_at = datetime.now(UTC)
            await session.commit()
            return {"status": job.status, "continue": False}

        if throttled_defer_seconds is not None:
            job.cursor_json = prev_cursor
            job.heartbeat_at = datetime.now(UTC) + timedelta(seconds=throttled_defer_seconds)
            await session.commit()
            return {
                "status": "running",
                "continue": True,
                "defer_seconds": throttled_defer_seconds,
            }

        if early_exit:
            job.cursor_json = prev_cursor
            job.heartbeat_at = datetime.now(UTC)
            await session.commit()
            return {"status": "running", "continue": True}

        job.last_error = None
        job.cursor_json = dict(batch_res.get("cursor") or {})
        job.heartbeat_at = datetime.now(UTC)
        done = bool(batch_res.get("done", False))
        if done:
            job.status = "completed_with_errors" if int(job.failed_count or 0) > 0 else "completed"
            job.finished_at = datetime.now(UTC)
            if int(job.total_discovered or 0) < int(job.processed_count or 0):
                job.total_discovered = int(job.processed_count or 0)
            await session.commit()
            return {"status": job.status, "continue": False}

        await session.commit()
        return {"status": "running", "continue": True}

    except Exception as exc:
        logger.error(f"[ToolBox] Erro fatal no lote do job {job.id}: {exc}")
        job.status = "failed"
        job.last_error = str(exc)[:1000]
        job.finished_at = datetime.now(UTC)
        job.heartbeat_at = datetime.now(UTC)
        await session.commit()
        return {"status": "failed", "continue": False, "error": str(exc)}


async def sweep_stalled_import_jobs(session: AsyncSession) -> dict[str, int]:
    """Recupera jobs `running` com heartbeat parado há mais de 3 minutos após reinícios do worker."""
    cutoff = datetime.now(UTC) - timedelta(minutes=3)
    rows = (
        await session.scalars(
            select(ToolboxMailImportJob).where(
                ToolboxMailImportJob.status == "running",
                ToolboxMailImportJob.heartbeat_at < cutoff,
            )
        )
    ).all()
    rescued = 0
    for job in rows:
        job.heartbeat_at = datetime.now(UTC)
        await _enqueue_import_batch(job.id)
        rescued += 1
    if rescued:
        await session.commit()
    return {"rescued": rescued}
