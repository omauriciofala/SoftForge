"""Motor de conexão OAuth 2.0 e importação assíncrona Conta Azul (API v2) no App ToolBox."""

from __future__ import annotations

import hashlib
import importlib
import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import Request
from loguru import logger
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.queue import get_queue
from src.slices.toolbox.connectors.conta_azul_api import (
    ContaAzulClient,
    resolve_conta_azul_date_bounds,
)
from src.slices.toolbox.crypto import (
    decrypt_json,
    decrypt_secret,
    encrypt_json,
    encrypt_secret,
    verify_oauth_state,
)
from src.slices.toolbox.models import (
    ToolboxErpConnection,
    ToolboxErpExternalLink,
    ToolboxErpImportItem,
    ToolboxErpImportJob,
    ToolboxWorkspaceOAuthConfig,
)
from src.slices.toolbox.oauth_conta_azul import (
    build_conta_azul_authorize_url,
    exchange_conta_azul_code,
    resolve_conta_azul_redirect_uri,
    resolve_effective_conta_azul_oauth_credentials,
)
from src.slices.toolbox.schemas import (
    ToolboxContaAzulImportOptions,
    ToolboxContaAzulOAuthAuthorizeRequest,
    ToolboxContaAzulOAuthAuthorizeResponse,
    ToolboxContaAzulOAuthConfigRead,
    ToolboxContaAzulOAuthConfigUpsert,
    ToolboxContaAzulPreviewResponse,
    ToolboxErpConnectionRead,
    ToolboxErpConnectionTestResponse,
    ToolboxErpImportItemRead,
    ToolboxErpImportJobCreate,
    ToolboxErpImportJobRead,
)

CONTA_AZUL_BATCH_TASK_NAME = "run_toolbox_conta_azul_import_batch_task"


def _load_slice_module(module_path: str, label: str) -> Any:
    try:
        return importlib.import_module(module_path)
    except ModuleNotFoundError as exc:
        raise AppException(
            message=f"O módulo {label} não está disponível neste projeto.",
            status_code=400,
            code="TOOLBOX_TARGET_SLICE_UNAVAILABLE",
        ) from exc


def _preview_client_id(client_id: str | None) -> str | None:
    clean = (client_id or "").strip()
    if not clean:
        return None
    if len(clean) <= 14:
        return clean[:4] + "…"
    return f"{clean[:10]}…{clean[-8:]}"


def _serialize_erp_connection(conn: ToolboxErpConnection) -> ToolboxErpConnectionRead:
    return ToolboxErpConnectionRead(
        id=conn.id,
        workspace_id=conn.workspace_id,
        provider=conn.provider,
        name=conn.name,
        external_company_id=conn.external_company_id,
        company_name=conn.company_name,
        company_document=conn.company_document,
        has_credentials=bool(conn.credentials_encrypted),
        status=conn.status,
        last_tested_at=conn.last_tested_at,
        last_error=conn.last_error,
        created_at=conn.created_at,
        updated_at=conn.updated_at,
    )


def _serialize_erp_job(
    job: ToolboxErpImportJob,
    connection_name: str | None = None,
) -> ToolboxErpImportJobRead:
    opts = ToolboxContaAzulImportOptions(**(job.options_json or {}))
    total = int(job.total_discovered or 0)
    processed = int(job.processed_count or 0)
    if job.status in ("completed", "completed_with_errors"):
        progress = 100.0
    elif total > 0:
        progress = round(min(99.5, (processed / total) * 100.0), 1)
    else:
        progress = 0.0
    resolved_conn_name = connection_name
    if resolved_conn_name is None and "connection" in job.__dict__ and job.__dict__["connection"] is not None:
        resolved_conn_name = job.__dict__["connection"].name
    return ToolboxErpImportJobRead(
        id=job.id,
        workspace_id=job.workspace_id,
        connection_id=job.connection_id,
        connection_name=resolved_conn_name,
        provider=job.provider,
        status=job.status,
        options=opts,
        stats_by_entity=job.stats_by_entity_json or {},
        total_discovered=total,
        processed_count=processed,
        created_count=int(job.created_count or 0),
        updated_count=int(job.updated_count or 0),
        skipped_count=int(job.skipped_count or 0),
        failed_count=int(job.failed_count or 0),
        progress_percent=progress,
        current_stage=job.current_stage,
        last_error=job.last_error,
        started_at=job.started_at,
        finished_at=job.finished_at,
        heartbeat_at=job.heartbeat_at,
        runs_count=int(job.runs_count or 1),
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


async def _enqueue_conta_azul_batch(job_id: uuid.UUID) -> None:
    try:
        queue = await get_queue()
        await queue.enqueue(CONTA_AZUL_BATCH_TASK_NAME, str(job_id))
    except Exception as exc:  # pragma: no cover
        logger.warning(f"[ToolBox ContaAzul] Falha ao enfileirar job {job_id}: {exc}")


# ----------------------------------------------------------------------
# Configuração OAuth Conta Azul por Workspace
# ----------------------------------------------------------------------


async def get_conta_azul_oauth_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    request: Request | None = None,
) -> ToolboxContaAzulOAuthConfigRead:
    server_configured = bool(
        settings.CONTA_AZUL_CLIENT_ID.strip() and settings.CONTA_AZUL_CLIENT_SECRET.strip()
    )
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "conta_azul",
            )
        )
    ).first()
    ws_configured = bool(
        ws_cfg
        and ws_cfg.is_enabled
        and ws_cfg.client_id.strip()
        and (decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip()
    )
    effective_client_id = (
        ws_cfg.client_id if ws_configured and ws_cfg else (settings.CONTA_AZUL_CLIENT_ID or None)
    )
    return ToolboxContaAzulOAuthConfigRead(
        server_configured=server_configured,
        workspace_override_configured=ws_configured,
        effective_configured=server_configured or ws_configured,
        client_id_preview=_preview_client_id(effective_client_id),
        is_enabled=ws_cfg.is_enabled if ws_cfg else True,
        redirect_uri=resolve_conta_azul_redirect_uri(request),
    )


async def upsert_conta_azul_oauth_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxContaAzulOAuthConfigUpsert,
    request: Request | None = None,
) -> ToolboxContaAzulOAuthConfigRead:
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "conta_azul",
            )
        )
    ).first()
    clean_client_id = payload.client_id.strip()
    clean_secret = (payload.client_secret or "").strip()

    if ws_cfg is None:
        if not clean_secret:
            raise AppException(
                message="Informe o Client Secret do Conta Azul ao criar a configuração.",
                status_code=422,
                code="TOOLBOX_OAUTH_SECRET_REQUIRED",
            )
        ws_cfg = ToolboxWorkspaceOAuthConfig(
            workspace_id=workspace_id,
            provider="conta_azul",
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
    return await get_conta_azul_oauth_config(session, workspace_id, request)


async def create_conta_azul_oauth_authorize(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxContaAzulOAuthAuthorizeRequest,
    request: Request | None = None,
) -> ToolboxContaAzulOAuthAuthorizeResponse:
    client_id, _, _ = await resolve_effective_conta_azul_oauth_credentials(session, workspace_id)
    redirect_uri = resolve_conta_azul_redirect_uri(request)
    url = build_conta_azul_authorize_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        workspace_id=workspace_id,
        user_id=user_id,
        connection_name=payload.connection_name,
        return_path=payload.return_path,
    )
    return ToolboxContaAzulOAuthAuthorizeResponse(authorization_url=url, redirect_uri=redirect_uri)


async def complete_conta_azul_oauth_callback(
    session: AsyncSession,
    *,
    code: str | None,
    state: str | None,
    error: str | None,
    request: Request | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, uuid.UUID | None, str | None]:
    """Processa retorno OAuth do Conta Azul e retorna `(return_path, connection_id, error_reason)`."""
    if not state:
        return "/tools/conta-azul", None, (error or "Parâmetro state ausente.")

    state_data = verify_oauth_state(state)
    workspace_id = uuid.UUID(str(state_data["workspace_id"]))
    user_id = uuid.UUID(str(state_data["user_id"]))
    return_path = str(state_data.get("return_path") or "/tools/conta-azul")
    custom_name = str(state_data.get("connection_name") or "").strip()

    if error:
        return return_path, None, f"Autorização recusada pelo Conta Azul ({error})."
    if not code:
        return return_path, None, "Código OAuth não retornado pelo Conta Azul."

    client_id, client_secret, _ = await resolve_effective_conta_azul_oauth_credentials(
        session, workspace_id
    )
    redirect_uri = resolve_conta_azul_redirect_uri(request)
    token_bundle = await exchange_conta_azul_code(
        code=code,
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        transport=transport,
    )
    expires_at = int(time.time()) + int(token_bundle.get("expires_in") or 3600)
    creds_payload = {
        "access_token": token_bundle["access_token"],
        "refresh_token": token_bundle.get("refresh_token") or "",
        "expires_at": expires_at,
        "token_type": token_bundle.get("token_type") or "Bearer",
        "scope": token_bundle.get("scope") or "",
    }
    encrypted_creds = encrypt_json(creds_payload)

    company_name: str | None = None
    conn_status = "connected"
    last_error: str | None = None
    try:
        probe = ContaAzulClient(
            access_token=creds_payload["access_token"],
            refresh_token=creds_payload["refresh_token"],
            expires_at=expires_at,
            client_id=client_id,
            client_secret=client_secret,
            transport=transport,
        )
        info = await probe.test_connection()
        company_name = info.get("company_name")
    except Exception as exc:
        last_error = str(exc)[:400]

    now = datetime.now(UTC)
    display_name = custom_name or company_name or f"Conta Azul ({now.strftime('%d/%m %H:%M')})"
    conn = ToolboxErpConnection(
        workspace_id=workspace_id,
        created_by_id=user_id,
        provider="conta_azul",
        name=display_name[:160],
        company_name=company_name[:255] if company_name else None,
        credentials_encrypted=encrypted_creds,
        status=conn_status,
        last_tested_at=now,
        last_error=last_error,
        metadata_json={},
    )
    session.add(conn)
    await session.commit()
    await session.refresh(conn)
    return return_path, conn.id, None


# ----------------------------------------------------------------------
# Conexões ERP Conta Azul
# ----------------------------------------------------------------------


async def _get_erp_connection_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> ToolboxErpConnection:
    conn = (
        await session.scalars(
            select(ToolboxErpConnection).where(
                ToolboxErpConnection.id == connection_id,
                ToolboxErpConnection.workspace_id == workspace_id,
            )
        )
    ).first()
    if conn is None:
        raise NotFoundException(message="Conexão Conta Azul não encontrada.")
    return conn


async def _build_conta_azul_client(
    session: AsyncSession,
    conn: ToolboxErpConnection,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ContaAzulClient:
    creds = decrypt_json(conn.credentials_encrypted) if conn.credentials_encrypted else {}
    access_token = str(creds.get("access_token") or "")
    refresh_token = str(creds.get("refresh_token") or "")
    expires_at = int(creds.get("expires_at") or 0)
    if not access_token and not refresh_token:
        raise AppException(
            message="Credenciais OAuth da conexão Conta Azul estão vazias. Reconecte a empresa.",
            status_code=401,
            code="TOOLBOX_CONTA_AZUL_NO_CREDENTIALS",
        )

    client_id, client_secret, _ = await resolve_effective_conta_azul_oauth_credentials(
        session, conn.workspace_id
    )

    async def _persist_refreshed_tokens(new_bundle: dict[str, Any]) -> None:
        merged = {
            **creds,
            "access_token": new_bundle["access_token"],
            "refresh_token": new_bundle["refresh_token"],
            "expires_at": new_bundle["expires_at"],
            "token_type": new_bundle.get("token_type") or "Bearer",
        }
        conn.credentials_encrypted = encrypt_json(merged)
        conn.status = "connected"
        conn.last_error = None
        await session.commit()

    return ContaAzulClient(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        client_id=client_id,
        client_secret=client_secret,
        on_tokens_refreshed=_persist_refreshed_tokens,
        transport=transport,
        base_backoff=0.01 if transport is not None else 0.5,
    )


async def list_conta_azul_connections(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ToolboxErpConnectionRead]:
    rows = (
        await session.scalars(
            select(ToolboxErpConnection)
            .where(
                ToolboxErpConnection.workspace_id == workspace_id,
                ToolboxErpConnection.provider == "conta_azul",
            )
            .order_by(ToolboxErpConnection.created_at.desc())
        )
    ).all()
    return [_serialize_erp_connection(row) for row in rows]


async def test_conta_azul_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ToolboxErpConnectionTestResponse:
    conn = await _get_erp_connection_or_404(session, workspace_id, connection_id)
    now = datetime.now(UTC)
    try:
        client = await _build_conta_azul_client(session, conn, transport=transport)
        info = await client.test_connection()
        conn.status = "connected"
        conn.last_tested_at = now
        conn.last_error = None
        if info.get("company_name") and not conn.company_name:
            conn.company_name = str(info["company_name"])[:255]
        await session.commit()
        return ToolboxErpConnectionTestResponse(
            ok=True,
            message=f"Conexão Conta Azul ativa ({info['accounts_count']} conta(s) financeira(s) localizada(s)).",
            accounts_count=int(info["accounts_count"] or 0),
        )
    except Exception as exc:
        conn.status = "error"
        conn.last_tested_at = now
        conn.last_error = str(exc)[:500]
        await session.commit()
        return ToolboxErpConnectionTestResponse(
            ok=False,
            message=str(exc),
            accounts_count=0,
        )


async def delete_conta_azul_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> None:
    conn = await _get_erp_connection_or_404(session, workspace_id, connection_id)
    await session.delete(conn)
    await session.commit()


async def preview_conta_azul_import(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    options: ToolboxContaAzulImportOptions,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ToolboxContaAzulPreviewResponse:
    conn = await _get_erp_connection_or_404(session, workspace_id, connection_id)
    client = await _build_conta_azul_client(session, conn, transport=transport)
    opts_dict = options.model_dump()
    counts = await client.preview_counts(opts_dict)
    date_from, date_to = resolve_conta_azul_date_bounds(opts_dict)
    return ToolboxContaAzulPreviewResponse(
        counts=counts,
        total_estimated=sum(counts.values()),
        date_from=date_from,
        date_to=date_to,
    )


# ----------------------------------------------------------------------
# Jobs Assíncronos Conta Azul
# ----------------------------------------------------------------------


def _build_stage_list(options: dict[str, Any]) -> list[str]:
    stages: list[str] = []
    if options.get("import_pessoas", True):
        stages.append("pessoas")
    if options.get("import_accounts", True):
        stages.append("accounts")
    if options.get("import_categories", True):
        stages.append("categories")
    if options.get("import_cost_centers", True):
        stages.append("cost_centers")
    if options.get("import_payables", True):
        stages.append("payables")
    if options.get("import_receivables", True):
        stages.append("receivables")
    if options.get("reconcile_balances", True) and (
        options.get("import_accounts", True)
        or options.get("import_payables", True)
        or options.get("import_receivables", True)
    ):
        stages.append("reconcile_balances")
    return stages


async def list_conta_azul_jobs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[ToolboxErpImportJobRead]:
    rows = (
        await session.scalars(
            select(ToolboxErpImportJob)
            .options(selectinload(ToolboxErpImportJob.connection))
            .where(
                ToolboxErpImportJob.workspace_id == workspace_id,
                ToolboxErpImportJob.provider == "conta_azul",
            )
            .order_by(ToolboxErpImportJob.created_at.desc())
        )
    ).all()
    return [_serialize_erp_job(job) for job in rows]


async def _get_erp_job_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxErpImportJob:
    job = (
        await session.scalars(
            select(ToolboxErpImportJob)
            .options(selectinload(ToolboxErpImportJob.connection))
            .where(
                ToolboxErpImportJob.id == job_id,
                ToolboxErpImportJob.workspace_id == workspace_id,
            )
        )
    ).first()
    if job is None:
        raise NotFoundException(message="Job de importação Conta Azul não encontrado.")
    return job


async def get_conta_azul_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxErpImportJobRead:
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    return _serialize_erp_job(job)


async def list_conta_azul_job_errors(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    limit: int = 100,
) -> list[ToolboxErpImportItemRead]:
    await get_conta_azul_job(session, workspace_id, job_id)
    items = (
        await session.scalars(
            select(ToolboxErpImportItem)
            .where(
                ToolboxErpImportItem.job_id == job_id,
                ToolboxErpImportItem.workspace_id == workspace_id,
                ToolboxErpImportItem.status.in_(["failed", "skipped"]),
            )
            .order_by(ToolboxErpImportItem.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [ToolboxErpImportItemRead.model_validate(item) for item in items]


async def create_conta_azul_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxErpImportJobCreate,
    *,
    enqueue: bool = True,
) -> ToolboxErpImportJobRead:
    conn = await _get_erp_connection_or_404(session, workspace_id, payload.connection_id)
    opts = payload.options.model_dump()
    stages = _build_stage_list(opts)
    if not stages:
        raise AppException(
            message="Selecione ao menos um módulo para importar do Conta Azul.",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_EMPTY_SCOPE",
        )

    now = datetime.now(UTC)
    job = ToolboxErpImportJob(
        workspace_id=workspace_id,
        connection_id=conn.id,
        created_by_id=user_id,
        provider="conta_azul",
        status="pending",
        options_json=opts,
        cursor_json={"stages": stages, "stage_index": 0, "page": 1},
        stats_by_entity_json={},
        current_stage=stages[0],
        started_at=now,
        heartbeat_at=now,
        runs_count=1,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)

    if enqueue:
        await _enqueue_conta_azul_batch(job.id)
    return _serialize_erp_job(job, connection_name=conn.name)


async def pause_conta_azul_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxErpImportJobRead:
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    if job.status in ("pending", "running"):
        job.status = "paused"
        await session.commit()
        job = await _get_erp_job_or_404(session, workspace_id, job_id)
    return _serialize_erp_job(job)


async def resume_conta_azul_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    enqueue: bool = True,
) -> ToolboxErpImportJobRead:
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    if job.status in ("paused", "failed"):
        job.status = "running"
        job.last_error = None
        job.heartbeat_at = datetime.now(UTC)
        job.runs_count = int(job.runs_count or 1) + 1
        await session.commit()
        job = await _get_erp_job_or_404(session, workspace_id, job_id)
        if enqueue:
            await _enqueue_conta_azul_batch(job.id)
    return _serialize_erp_job(job)


async def cancel_conta_azul_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxErpImportJobRead:
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    if job.status in ("pending", "running", "paused"):
        job.status = "cancelled"
        job.finished_at = datetime.now(UTC)
        await session.commit()
        job = await _get_erp_job_or_404(session, workspace_id, job_id)
    return _serialize_erp_job(job)


async def trigger_conta_azul_delta_sync(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    enqueue: bool = True,
) -> ToolboxErpImportJobRead:
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    stages = _build_stage_list(job.options_json or {})
    job.status = "running"
    job.finished_at = None
    job.last_error = None
    job.heartbeat_at = datetime.now(UTC)
    job.cursor_json = {"stages": stages, "stage_index": 0, "page": 1}
    job.current_stage = stages[0] if stages else None
    job.runs_count = int(job.runs_count or 1) + 1
    await session.commit()
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    if enqueue:
        await _enqueue_conta_azul_batch(job.id)
    return _serialize_erp_job(job)


# ----------------------------------------------------------------------
# Helpers de Normalização, Deduplicação e Importação por Entidade
# ----------------------------------------------------------------------


def _digits_only(value: str | None) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _payload_hash(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:32]


def _bump_stat(job: ToolboxErpImportJob, entity_type: str, outcome: str) -> None:
    stats = dict(job.stats_by_entity_json or {})
    bucket = dict(stats.get(entity_type) or {"created": 0, "updated": 0, "skipped": 0, "failed": 0})
    bucket[outcome] = int(bucket.get(outcome) or 0) + 1
    stats[entity_type] = bucket
    job.stats_by_entity_json = stats

    job.processed_count = int(job.processed_count or 0) + 1
    if outcome == "created":
        job.created_count = int(job.created_count or 0) + 1
    elif outcome == "updated":
        job.updated_count = int(job.updated_count or 0) + 1
    elif outcome == "skipped":
        job.skipped_count = int(job.skipped_count or 0) + 1
    elif outcome == "failed":
        job.failed_count = int(job.failed_count or 0) + 1


async def _find_external_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    entity_type: str,
    external_id: str,
) -> ToolboxErpExternalLink | None:
    return (
        await session.scalars(
            select(ToolboxErpExternalLink).where(
                ToolboxErpExternalLink.workspace_id == workspace_id,
                ToolboxErpExternalLink.connection_id == connection_id,
                ToolboxErpExternalLink.entity_type == entity_type,
                ToolboxErpExternalLink.external_id == external_id,
            )
        )
    ).first()


async def _upsert_external_link(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    entity_type: str,
    external_id: str,
    local_id: uuid.UUID,
    ext_hash: str,
) -> None:
    existing = await _find_external_link(session, workspace_id, connection_id, entity_type, external_id)
    now = datetime.now(UTC)
    if existing is not None:
        existing.local_id = local_id
        existing.external_hash = ext_hash
        existing.last_synced_at = now
    else:
        session.add(
            ToolboxErpExternalLink(
                workspace_id=workspace_id,
                connection_id=connection_id,
                provider="conta_azul",
                entity_type=entity_type,
                external_id=external_id,
                local_id=local_id,
                external_hash=ext_hash,
                last_synced_at=now,
            )
        )


def _record_item(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    entity_type: str,
    external_id: str,
    display_label: str | None,
    local_id: uuid.UUID | None,
    status: str,
    error_message: str | None = None,
) -> None:
    session.add(
        ToolboxErpImportItem(
            workspace_id=job.workspace_id,
            job_id=job.id,
            entity_type=entity_type,
            external_id=external_id[:160],
            display_label=display_label[:255] if display_label else None,
            local_id=local_id,
            status=status,
            error_message=error_message[:1000] if error_message else None,
        )
    )
    _bump_stat(job, entity_type, status)


async def _ensure_financas_party_for_person(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    person: Any,
    fin_models: Any,
) -> Any:
    FinancasParty = fin_models.FinancasParty
    party = None
    if person.financas_party_id:
        party = await session.scalar(
            select(FinancasParty).where(
                FinancasParty.id == person.financas_party_id,
                FinancasParty.workspace_id == workspace_id,
            )
        )
    if party is None and person.doc_num:
        party = await session.scalar(
            select(FinancasParty).where(
                FinancasParty.workspace_id == workspace_id,
                FinancasParty.document == person.doc_num,
            )
        )
    if party is None:
        party = FinancasParty(
            workspace_id=workspace_id,
            name=(person.name or "Sem Nome")[:160],
            trade_name=(person.profile_name or person.name or "Sem Nome")[:160],
            person_type="PJ" if person.person_type == "PJ" else "PF",
            document=person.doc_num,
            is_supplier=bool(person.is_supplier),
            is_customer=bool(person.is_customer),
            phone=person.ct_mobile_phone or person.ct_landline_phone,
            email=person.ct_main_email[:140] if person.ct_main_email else None,
            city=person.addr_city[:100] if person.addr_city else None,
            uf=person.addr_state[:10] if person.addr_state else None,
            status=person.status == "active",
        )
        session.add(party)
        await session.flush()
    else:
        if person.is_supplier and not party.is_supplier:
            party.is_supplier = True
        if person.is_customer and not party.is_customer:
            party.is_customer = True
    person.financas_party_id = party.id
    return party


async def _import_pessoa_item(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    item: dict[str, Any],
    conflict_mode: str,
    pessoas_models: Any,
    fin_models: Any,
) -> None:
    PessoasPerson = pessoas_models.PessoasPerson
    ext_id = str(item.get("id") or "").strip()
    if not ext_id:
        raise ValueError("Pessoa retornada sem ID externo.")

    raw_name = str(item.get("nome") or item.get("razao_social") or item.get("nome_fantasia") or "").strip()
    if not raw_name:
        raise ValueError("Pessoa sem nome cadastrado no Conta Azul.")

    raw_doc = (
        item.get("cpf")
        or item.get("cnpj")
        or item.get("documento")
        or item.get("numero_documento")
        or ""
    )
    doc_digits = _digits_only(str(raw_doc)) or None
    raw_type = str(item.get("tipo_pessoa") or item.get("tipo") or "").upper()
    if "JUR" in raw_type or raw_type == "PJ" or (doc_digits and len(doc_digits) == 14):
        person_type = "PJ"
    else:
        person_type = "PF"

    profiles = [str(p).upper() for p in (item.get("perfis") or item.get("perfil") or [])]
    if isinstance(item.get("perfis"), str):
        profiles = [item["perfis"].upper()]
    is_customer = any("CLIENT" in p for p in profiles) or bool(item.get("cliente"))
    is_supplier = any("FORNEC" in p for p in profiles) or bool(item.get("fornecedor"))
    is_carrier = any("TRANSP" in p for p in profiles) or bool(item.get("transportador"))
    if not (is_customer or is_supplier or is_carrier):
        is_customer = True

    email = str(item.get("email") or item.get("email_principal") or "").strip().lower() or None
    phone = str(item.get("telefone_celular") or item.get("celular") or item.get("telefone") or "").strip() or None
    landline = str(item.get("telefone_comercial") or item.get("telefone_fixo") or "").strip() or None
    raw_addr = item.get("endereco")
    addr: dict[str, Any] = raw_addr if isinstance(raw_addr, dict) else {}
    if not addr and isinstance(item.get("enderecos"), list) and item["enderecos"]:
        first_addr = item["enderecos"][0]
        addr = first_addr if isinstance(first_addr, dict) else {}

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None

    ext_hash = _payload_hash(item)
    link = await _find_external_link(session, ws_id, conn_id, "person", ext_id)
    person = None
    if link is not None:
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == link.local_id,
                PessoasPerson.workspace_id == ws_id,
            )
        )

    matched_existing = False
    if person is None and doc_digits:
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == ws_id,
                PessoasPerson.doc_num == doc_digits,
            )
        )
        matched_existing = person is not None
    if person is None and email:
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == ws_id,
                func.lower(PessoasPerson.ct_main_email) == email,
            )
        )
        matched_existing = person is not None

    if person is not None:
        if conflict_mode == "create_only":
            await _ensure_financas_party_for_person(
                session, workspace_id=ws_id, person=person, fin_models=fin_models
            )
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="person",
                external_id=ext_id,
                local_id=person.id,
                ext_hash=ext_hash,
            )
            _record_item(
                session,
                job=job,
                entity_type="person",
                external_id=ext_id,
                display_label=raw_name,
                local_id=person.id,
                status="skipped",
                error_message="Registro já existente vinculado." if matched_existing else None,
            )
            return

        person.name = raw_name[:255]
        person.profile_name = (str(item.get("nome_fantasia") or raw_name).strip())[:255]
        person.person_type = person_type
        if doc_digits:
            person.doc_num = doc_digits[:20]
        person.is_customer = person.is_customer or is_customer
        person.is_supplier = person.is_supplier or is_supplier
        person.is_carrier = person.is_carrier or is_carrier
        if email:
            person.ct_main_email = email[:255]
        if phone:
            person.ct_mobile_phone = phone[:40]
        if landline:
            person.ct_landline_phone = landline[:40]
        if addr:
            person.addr_postcode = str(addr.get("cep") or "")[:20] or person.addr_postcode
            person.addr_street = str(addr.get("logradouro") or addr.get("rua") or "")[:255] or person.addr_street
            person.addr_number = str(addr.get("numero") or "")[:40] or person.addr_number
            person.addr_complement = str(addr.get("complemento") or "")[:255] or person.addr_complement
            person.addr_neighborhood = str(addr.get("bairro") or "")[:120] or person.addr_neighborhood
            person.addr_city = str(addr.get("cidade") or "")[:120] or person.addr_city
            person.addr_state = str(addr.get("estado") or addr.get("uf") or "")[:10] or person.addr_state
        await session.flush()
        await _ensure_financas_party_for_person(
            session, workspace_id=ws_id, person=person, fin_models=fin_models
        )
        await _upsert_external_link(
            session,
            workspace_id=ws_id,
            connection_id=conn_id,
            entity_type="person",
            external_id=ext_id,
            local_id=person.id,
            ext_hash=ext_hash,
        )
        _record_item(
            session,
            job=job,
            entity_type="person",
            external_id=ext_id,
            display_label=raw_name,
            local_id=person.id,
            status="updated",
        )
        return

    max_code = await session.scalar(
        select(func.coalesce(func.max(PessoasPerson.code), 0)).where(
            PessoasPerson.workspace_id == ws_id
        )
    )
    next_code = int(max_code or 0) + 1
    slug_base = re.sub(r"[^a-z0-9]+", "-", raw_name.lower()).strip("-")[:140] or "pessoa"
    person = PessoasPerson(
        workspace_id=ws_id,
        code=next_code,
        name=raw_name[:255],
        slug=f"{slug_base}-{uuid.uuid4().hex[:6]}",
        profile_name=(str(item.get("nome_fantasia") or raw_name).strip())[:255],
        doc_num=doc_digits[:20] if doc_digits else None,
        person_type=person_type,
        status="active" if item.get("ativo", True) else "inactive",
        is_customer=is_customer,
        is_supplier=is_supplier,
        is_carrier=is_carrier,
        ct_main_email=email[:255] if email else None,
        ct_mobile_phone=phone[:40] if phone else None,
        ct_landline_phone=landline[:40] if landline else None,
        addr_postcode=str(addr.get("cep") or "")[:20] or None,
        addr_street=str(addr.get("logradouro") or addr.get("rua") or "")[:255] or None,
        addr_number=str(addr.get("numero") or "")[:40] or None,
        addr_complement=str(addr.get("complemento") or "")[:255] or None,
        addr_neighborhood=str(addr.get("bairro") or "")[:120] or None,
        addr_city=str(addr.get("cidade") or "")[:120] or None,
        addr_state=str(addr.get("estado") or addr.get("uf") or "")[:10] or None,
    )
    session.add(person)
    await session.flush()
    await _ensure_financas_party_for_person(
        session, workspace_id=ws_id, person=person, fin_models=fin_models
    )
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="person",
        external_id=ext_id,
        local_id=person.id,
        ext_hash=ext_hash,
    )
    _record_item(
        session,
        job=job,
        entity_type="person",
        external_id=ext_id,
        display_label=raw_name,
        local_id=person.id,
        status="created",
    )


async def _import_account_item(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    item: dict[str, Any],
    conflict_mode: str,
    fin_models: Any,
) -> None:
    FinancasAccount = fin_models.FinancasAccount
    ext_id = str(item.get("id") or "").strip()
    name = str(item.get("nome") or item.get("descricao") or "").strip()
    if not ext_id or not name:
        raise ValueError("Conta financeira sem ID ou nome.")

    raw_type = str(item.get("tipo") or item.get("tipo_conta") or "").upper()
    if "CAIX" in raw_type or "DINHEIR" in raw_type or "ESPEC" in raw_type:
        acc_type = "cash"
    elif "CART" in raw_type:
        acc_type = "credit_card"
    else:
        acc_type = "checking"

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None
    ext_hash = _payload_hash(item)

    link = await _find_external_link(session, ws_id, conn_id, "account", ext_id)
    acc = None
    if link is not None:
        acc = await session.scalar(
            select(FinancasAccount).where(
                FinancasAccount.id == link.local_id,
                FinancasAccount.workspace_id == ws_id,
            )
        )
    if acc is None:
        acc = await session.scalar(
            select(FinancasAccount).where(
                FinancasAccount.workspace_id == ws_id,
                func.lower(FinancasAccount.name) == name.lower(),
            )
        )

    bank_name = str(item.get("banco") or item.get("nome_banco") or "").strip() or None
    bank_code = str(item.get("codigo_banco") or "").strip() or None
    agency = str(item.get("agencia") or "").strip() or None
    account_number = str(item.get("numero_conta") or item.get("conta") or "").strip() or None
    is_active = bool(item.get("ativo", True))

    if acc is not None:
        if conflict_mode == "create_only":
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="account",
                external_id=ext_id,
                local_id=acc.id,
                ext_hash=ext_hash,
            )
            _record_item(
                session,
                job=job,
                entity_type="account",
                external_id=ext_id,
                display_label=name,
                local_id=acc.id,
                status="skipped",
            )
            return
        acc.name = name[:120]
        acc.account_type = acc_type
        acc.bank_name = bank_name[:120] if bank_name else acc.bank_name
        acc.bank_code = bank_code[:20] if bank_code else acc.bank_code
        acc.agency = agency[:30] if agency else acc.agency
        acc.account_number = account_number[:40] if account_number else acc.account_number
        acc.status = is_active
        await _upsert_external_link(
            session,
            workspace_id=ws_id,
            connection_id=conn_id,
            entity_type="account",
            external_id=ext_id,
            local_id=acc.id,
            ext_hash=ext_hash,
        )
        _record_item(
            session,
            job=job,
            entity_type="account",
            external_id=ext_id,
            display_label=name,
            local_id=acc.id,
            status="updated",
        )
        return

    acc = FinancasAccount(
        workspace_id=ws_id,
        name=name[:120],
        account_type=acc_type,
        bank_code=bank_code[:20] if bank_code else None,
        bank_name=bank_name[:120] if bank_name else None,
        agency=agency[:30] if agency else None,
        account_number=account_number[:40] if account_number else None,
        initial_balance=0.0,
        status=is_active,
        observations=f"Importado do Conta Azul (ID {ext_id}).",
    )
    session.add(acc)
    await session.flush()
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="account",
        external_id=ext_id,
        local_id=acc.id,
        ext_hash=ext_hash,
    )
    _record_item(
        session,
        job=job,
        entity_type="account",
        external_id=ext_id,
        display_label=name,
        local_id=acc.id,
        status="created",
    )


async def _import_categories_catalog(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    raw_items: list[dict[str, Any]],
    conflict_mode: str,
    fin_models: Any,
) -> None:
    """Importa categorias em ordem topológica pai->filho respeitando teto de 3 níveis."""
    FinancasCategory = fin_models.FinancasCategory
    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None

    by_ext: dict[str, dict[str, Any]] = {}
    for raw in raw_items:
        eid = str(raw.get("id") or "").strip()
        if eid:
            by_ext[eid] = raw

    def _parent_ext_id(raw: dict[str, Any]) -> str | None:
        pid = raw.get("categoria_pai") or raw.get("id_pai") or raw.get("parent_id")
        if isinstance(pid, dict):
            pid = pid.get("id")
        clean = str(pid or "").strip()
        return clean if clean and clean in by_ext and clean != str(raw.get("id")) else None

    def _depth(eid: str, seen: set[str] | None = None) -> int:
        seen = seen or set()
        if eid in seen or eid not in by_ext:
            return 1
        seen.add(eid)
        pid = _parent_ext_id(by_ext[eid])
        return 1 + _depth(pid, seen) if pid else 1

    ordered = sorted(by_ext.values(), key=lambda r: _depth(str(r.get("id"))))
    existing_cats = list(
        (
            await session.scalars(
                select(FinancasCategory).where(FinancasCategory.workspace_id == ws_id)
            )
        ).all()
    )
    used_codes = {c.code for c in existing_cats}
    cat_by_id = {c.id: c for c in existing_cats}
    ext_to_local: dict[str, uuid.UUID] = {}
    existing_links = list(
        (
            await session.scalars(
                select(ToolboxErpExternalLink).where(
                    ToolboxErpExternalLink.workspace_id == ws_id,
                    ToolboxErpExternalLink.connection_id == conn_id,
                    ToolboxErpExternalLink.entity_type == "category",
                )
            )
        ).all()
    )
    for lk in existing_links:
        if lk.local_id in cat_by_id:
            ext_to_local[lk.external_id] = lk.local_id

    def _level_of_local(local_id: uuid.UUID | None) -> int:
        lvl = 0
        curr = local_id
        guard = 0
        while curr and curr in cat_by_id and guard < 10:
            lvl += 1
            curr = cat_by_id[curr].parent_id
            guard += 1
        return lvl

    seq = len(existing_cats) + 1
    for item in ordered:
        ext_id = str(item.get("id") or "").strip()
        name = str(item.get("nome") or item.get("descricao") or "").strip()
        if not name:
            _record_item(
                session,
                job=job,
                entity_type="category",
                external_id=ext_id,
                display_label=None,
                local_id=None,
                status="failed",
                error_message="Categoria sem nome.",
            )
            continue

        raw_type = str(item.get("tipo") or "").upper()
        cat_type = "income" if ("REC" in raw_type or raw_type == "INCOME") else "expense"

        pid_ext = _parent_ext_id(item)
        parent_local_id = ext_to_local.get(pid_ext) if pid_ext else None
        # Garante teto de 3 níveis (pai no máximo nível 2)
        effective_name = name
        while parent_local_id and _level_of_local(parent_local_id) >= 3:
            parent_obj = cat_by_id[parent_local_id]
            effective_name = f"{parent_obj.name} › {effective_name}"[:140]
            parent_local_id = parent_obj.parent_id

        if parent_local_id and cat_by_id[parent_local_id].category_type != cat_type:
            cat_type = cat_by_id[parent_local_id].category_type

        raw_code = str(item.get("codigo") or "").strip()
        ext_hash = _payload_hash(item)

        local_cat = cat_by_id.get(ext_to_local[ext_id]) if ext_id in ext_to_local else None
        if local_cat is None and raw_code:
            local_cat = next(
                (c for c in cat_by_id.values() if c.code == raw_code and c.category_type == cat_type),
                None,
            )
        if local_cat is None:
            local_cat = next(
                (
                    c
                    for c in cat_by_id.values()
                    if c.name.lower() == effective_name.lower()
                    and c.category_type == cat_type
                    and c.parent_id == parent_local_id
                ),
                None,
            )

        if local_cat is not None:
            ext_to_local[ext_id] = local_cat.id
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="category",
                external_id=ext_id,
                local_id=local_cat.id,
                ext_hash=ext_hash,
            )
            if conflict_mode == "upsert_imported":
                local_cat.name = effective_name[:140]
                local_cat.status = bool(item.get("ativo", True))
                _record_item(
                    session,
                    job=job,
                    entity_type="category",
                    external_id=ext_id,
                    display_label=effective_name,
                    local_id=local_cat.id,
                    status="updated",
                )
            else:
                _record_item(
                    session,
                    job=job,
                    entity_type="category",
                    external_id=ext_id,
                    display_label=effective_name,
                    local_id=local_cat.id,
                    status="skipped",
                )
            continue

        candidate_code = raw_code[:30] if raw_code else f"CA-{seq}"
        while candidate_code in used_codes:
            seq += 1
            candidate_code = f"CA-{seq}"
        used_codes.add(candidate_code)
        seq += 1

        new_cat = FinancasCategory(
            workspace_id=ws_id,
            code=candidate_code,
            name=effective_name[:140],
            category_type=cat_type,
            parent_id=parent_local_id,
            status=bool(item.get("ativo", True)),
            description=f"Importado do Conta Azul (ID {ext_id}).",
        )
        session.add(new_cat)
        await session.flush()
        cat_by_id[new_cat.id] = new_cat
        ext_to_local[ext_id] = new_cat.id
        await _upsert_external_link(
            session,
            workspace_id=ws_id,
            connection_id=conn_id,
            entity_type="category",
            external_id=ext_id,
            local_id=new_cat.id,
            ext_hash=ext_hash,
        )
        _record_item(
            session,
            job=job,
            entity_type="category",
            external_id=ext_id,
            display_label=effective_name,
            local_id=new_cat.id,
            status="created",
        )


async def _import_cost_center_item(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    item: dict[str, Any],
    conflict_mode: str,
    fin_models: Any,
) -> None:
    FinancasCostCenter = fin_models.FinancasCostCenter
    ext_id = str(item.get("id") or "").strip()
    name = str(item.get("nome") or item.get("descricao") or "").strip()
    if not ext_id or not name:
        raise ValueError("Centro de custo sem ID ou nome.")

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None
    ext_hash = _payload_hash(item)
    raw_code = str(item.get("codigo") or "").strip()

    link = await _find_external_link(session, ws_id, conn_id, "cost_center", ext_id)
    cc = None
    if link is not None:
        cc = await session.scalar(
            select(FinancasCostCenter).where(
                FinancasCostCenter.id == link.local_id,
                FinancasCostCenter.workspace_id == ws_id,
            )
        )
    if cc is None and raw_code:
        cc = await session.scalar(
            select(FinancasCostCenter).where(
                FinancasCostCenter.workspace_id == ws_id,
                FinancasCostCenter.code == raw_code[:30],
            )
        )
    if cc is None:
        cc = await session.scalar(
            select(FinancasCostCenter).where(
                FinancasCostCenter.workspace_id == ws_id,
                func.lower(FinancasCostCenter.name) == name.lower(),
            )
        )

    if cc is not None:
        await _upsert_external_link(
            session,
            workspace_id=ws_id,
            connection_id=conn_id,
            entity_type="cost_center",
            external_id=ext_id,
            local_id=cc.id,
            ext_hash=ext_hash,
        )
        if conflict_mode == "upsert_imported":
            cc.name = name[:140]
            cc.status = bool(item.get("ativo", True))
            _record_item(
                session,
                job=job,
                entity_type="cost_center",
                external_id=ext_id,
                display_label=name,
                local_id=cc.id,
                status="updated",
            )
        else:
            _record_item(
                session,
                job=job,
                entity_type="cost_center",
                external_id=ext_id,
                display_label=name,
                local_id=cc.id,
                status="skipped",
            )
        return

    code = raw_code[:30] if raw_code else f"CA-CC-{ext_id[:12]}"
    cc = FinancasCostCenter(
        workspace_id=ws_id,
        code=code,
        name=name[:140],
        status=bool(item.get("ativo", True)),
        description=f"Importado do Conta Azul (ID {ext_id}).",
    )
    session.add(cc)
    await session.flush()
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="cost_center",
        external_id=ext_id,
        local_id=cc.id,
        ext_hash=ext_hash,
    )
    _record_item(
        session,
        job=job,
        entity_type="cost_center",
        external_id=ext_id,
        display_label=name,
        local_id=cc.id,
        status="created",
    )


async def _ensure_leaf_category_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    category_id: uuid.UUID | None,
    fin_models: Any,
) -> uuid.UUID | None:
    """Se a categoria vinculada tiver subcategorias, cria/reutiliza subcategoria folha 'Geral'."""
    if category_id is None:
        return None
    FinancasCategory = fin_models.FinancasCategory
    child = await session.scalar(
        select(FinancasCategory).where(
            FinancasCategory.workspace_id == workspace_id,
            FinancasCategory.parent_id == category_id,
        )
    )
    if child is None:
        return category_id
    parent = await session.scalar(
        select(FinancasCategory).where(
            FinancasCategory.id == category_id,
            FinancasCategory.workspace_id == workspace_id,
        )
    )
    if parent is None:
        return None
    geral = await session.scalar(
        select(FinancasCategory).where(
            FinancasCategory.workspace_id == workspace_id,
            FinancasCategory.parent_id == category_id,
            FinancasCategory.name == "Geral",
        )
    )
    if geral is not None:
        return uuid.UUID(str(geral.id))
    geral = FinancasCategory(
        workspace_id=workspace_id,
        code=f"{parent.code}.00"[:30],
        name="Geral",
        category_type=parent.category_type,
        parent_id=parent.id,
        status=True,
        description="Subcategoria folha automática para lançamentos.",
    )
    session.add(geral)
    await session.flush()
    return uuid.UUID(str(geral.id))


async def _resolve_or_create_payment_method(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    method_name: str | None,
    fin_models: Any,
) -> uuid.UUID | None:
    clean = str(method_name or "").strip()
    if not clean:
        return None
    FinancasPaymentMethod = fin_models.FinancasPaymentMethod
    existing = await session.scalar(
        select(FinancasPaymentMethod).where(
            FinancasPaymentMethod.workspace_id == workspace_id,
            func.lower(FinancasPaymentMethod.name) == clean.lower(),
        )
    )
    if existing is not None:
        return uuid.UUID(str(existing.id))
    pm = FinancasPaymentMethod(workspace_id=workspace_id, name=clean[:80], status=True)
    session.add(pm)
    await session.flush()
    return uuid.UUID(str(pm.id))


async def _import_financial_parcela(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    client: ContaAzulClient,
    summary_item: dict[str, Any],
    entry_type: str,
    conflict_mode: str,
    pessoas_models: Any,
    fin_models: Any,
    fin_service: Any,
) -> None:
    FinancasAccount = fin_models.FinancasAccount
    FinancasEntry = fin_models.FinancasEntry
    FinancasEntryAllocation = fin_models.FinancasEntryAllocation
    FinancasParty = fin_models.FinancasParty
    FinancasSettlement = fin_models.FinancasSettlement
    PessoasPerson = pessoas_models.PessoasPerson

    ext_id = str(summary_item.get("id") or summary_item.get("id_parcela") or "").strip()
    if not ext_id:
        raise ValueError("Parcela financeira sem ID externo.")

    detail = dict(summary_item)
    if "rateios" not in detail or "baixas" not in detail:
        try:
            fetched_detail = await client.get_parcela_detail(ext_id)
            if fetched_detail:
                detail = {**detail, **fetched_detail}
        except AppException as exc:
            if exc.status_code != 404:
                raise

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None
    ext_hash = _payload_hash(detail)
    entity_type = "payable" if entry_type == "payable" else "receivable"

    description = str(
        detail.get("descricao")
        or detail.get("evento", {}).get("descricao")
        or ("Conta a Pagar Conta Azul" if entry_type == "payable" else "Conta a Receber Conta Azul")
    ).strip()[:220]
    due_date = str(detail.get("data_vencimento") or summary_item.get("data_vencimento") or "")[:10]
    if not due_date:
        due_date = datetime.now(UTC).date().isoformat()
    comp_date = str(
        detail.get("data_competencia") or detail.get("evento", {}).get("data_competencia") or due_date
    )[:10]

    raw_total = detail.get("valor_composicao") or detail.get("valor") or detail.get("total") or 0.0
    if isinstance(raw_total, dict):
        raw_total = raw_total.get("valor_bruto") or raw_total.get("valor_liquido") or 0.0
    original_amount = round(float(raw_total or 0.0), 2)
    if original_amount <= 0:
        _record_item(
            session,
            job=job,
            entity_type=entity_type,
            external_id=ext_id,
            display_label=description,
            local_id=None,
            status="skipped",
            error_message="Parcela com valor zerado ignorada.",
        )
        return

    # 1. Resolve Favorecido / Cliente
    party_id: uuid.UUID | None = None
    party_name: str | None = None
    party_doc: str | None = None
    party_obj = detail.get("fornecedor") or detail.get("cliente") or detail.get("pessoa") or {}
    if isinstance(party_obj, dict) and party_obj.get("id"):
        p_ext_id = str(party_obj["id"]).strip()
        p_link = await _find_external_link(session, ws_id, conn_id, "person", p_ext_id)
        if p_link is not None:
            person = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.id == p_link.local_id,
                    PessoasPerson.workspace_id == ws_id,
                )
            )
            if person is not None:
                party = await _ensure_financas_party_for_person(
                    session, workspace_id=ws_id, person=person, fin_models=fin_models
                )
                party_id = party.id
                party_name = party.trade_name or party.name
                party_doc = party.document
        if party_id is None and party_obj.get("nome"):
            p_name = str(party_obj["nome"]).strip()[:160]
            p_doc = _digits_only(str(party_obj.get("cpf_cnpj") or party_obj.get("documento") or "")) or None
            party = await session.scalar(
                select(FinancasParty).where(
                    FinancasParty.workspace_id == ws_id,
                    func.lower(FinancasParty.name) == p_name.lower(),
                )
            )
            if party is None:
                party = FinancasParty(
                    workspace_id=ws_id,
                    name=p_name,
                    trade_name=p_name,
                    person_type="PJ" if (p_doc and len(p_doc) == 14) else "PF",
                    document=p_doc,
                    is_supplier=entry_type == "payable",
                    is_customer=entry_type == "receivable",
                    status=True,
                )
                session.add(party)
                await session.flush()
            party_id = party.id
            party_name = party.trade_name or party.name
            party_doc = party.document

    # 2. Conta Financeira prevista
    default_acc = await session.scalar(
        select(FinancasAccount)
        .where(FinancasAccount.workspace_id == ws_id, FinancasAccount.status.is_(True))
        .order_by(FinancasAccount.is_default.desc())
    )
    entry_account_id: uuid.UUID | None = default_acc.id if default_acc else None
    raw_acc = detail.get("conta_financeira") or detail.get("id_conta_financeira")
    acc_ext_id = str(raw_acc.get("id") if isinstance(raw_acc, dict) else raw_acc or "").strip()
    if acc_ext_id:
        acc_link = await _find_external_link(session, ws_id, conn_id, "account", acc_ext_id)
        if acc_link is not None:
            entry_account_id = acc_link.local_id

    # 3. Resolve Rateios (FinancasEntryAllocation)
    raw_rateios = detail.get("rateios") or detail.get("categorias") or []
    allocs_resolved: list[dict[str, Any]] = []
    if isinstance(raw_rateios, list):
        for r_item in raw_rateios:
            if not isinstance(r_item, dict):
                continue
            r_amt = round(float(r_item.get("valor") or r_item.get("amount") or 0.0), 2)
            if r_amt <= 0:
                continue
            r_cat_ext = str(
                r_item.get("id_categoria")
                or (r_item.get("categoria") or {}).get("id")
                or ""
            ).strip()
            r_cc_ext = str(
                r_item.get("id_centro_custo")
                or (r_item.get("centro_de_custo") or {}).get("id")
                or ""
            ).strip()
            r_cat_id: uuid.UUID | None = None
            r_cc_id: uuid.UUID | None = None
            if r_cat_ext:
                c_lk = await _find_external_link(session, ws_id, conn_id, "category", r_cat_ext)
                if c_lk is not None:
                    r_cat_id = await _ensure_leaf_category_id(
                        session, ws_id, c_lk.local_id, fin_models
                    )
            if r_cc_ext:
                cc_lk = await _find_external_link(session, ws_id, conn_id, "cost_center", r_cc_ext)
                if cc_lk is not None:
                    r_cc_id = cc_lk.local_id
            if r_cat_id is None and r_cc_id is None:
                continue
            allocs_resolved.append(
                {
                    "category_id": r_cat_id,
                    "cost_center_id": r_cc_id,
                    "amount": r_amt,
                }
            )

    if allocs_resolved:
        # Ajusta última linha para soma bater exata com original_amount
        sum_allocs = round(sum(a["amount"] for a in allocs_resolved), 2)
        diff = round(original_amount - sum_allocs, 2)
        if abs(diff) > 0.0:
            allocs_resolved[-1]["amount"] = max(0.01, round(allocs_resolved[-1]["amount"] + diff, 2))
        for a in allocs_resolved:
            a["percentage"] = round((a["amount"] / original_amount) * 100.0, 4)
        primary = max(allocs_resolved, key=lambda x: x["amount"])
        primary_cat_id = primary["category_id"]
        primary_cc_id = primary["cost_center_id"]
    else:
        primary_cat_id = None
        primary_cc_id = None
        direct_cat_ext = str(
            detail.get("id_categoria") or (detail.get("categoria") or {}).get("id") or ""
        ).strip()
        if direct_cat_ext:
            c_lk = await _find_external_link(session, ws_id, conn_id, "category", direct_cat_ext)
            if c_lk is not None:
                primary_cat_id = await _ensure_leaf_category_id(
                    session, ws_id, c_lk.local_id, fin_models
                )
        direct_cc_ext = str(
            detail.get("id_centro_custo") or (detail.get("centro_de_custo") or {}).get("id") or ""
        ).strip()
        if direct_cc_ext:
            cc_lk = await _find_external_link(session, ws_id, conn_id, "cost_center", direct_cc_ext)
            if cc_lk is not None:
                primary_cc_id = cc_lk.local_id

    # 4. Cria ou Atualiza FinancasEntry
    link = await _find_external_link(session, ws_id, conn_id, entity_type, ext_id)
    entry = None
    if link is not None:
        entry = await session.scalar(
            select(FinancasEntry).where(
                FinancasEntry.id == link.local_id,
                FinancasEntry.workspace_id == ws_id,
            )
        )

    if entry is not None and conflict_mode == "create_only":
        _record_item(
            session,
            job=job,
            entity_type=entity_type,
            external_id=ext_id,
            display_label=description,
            local_id=entry.id,
            status="skipped",
        )
        return

    doc_number = str(detail.get("numero_documento") or detail.get("nota_fiscal") or "").strip() or None
    obs = str(detail.get("observacao") or "").strip() or None
    installment_num = int(detail.get("indice") or detail.get("numero_parcela") or 1)
    installment_tot = max(installment_num, int(detail.get("total_parcelas") or 1))
    prefix = "CP" if entry_type == "payable" else "CR"

    outcome = "created"
    if entry is None:
        ym = due_date[:7].replace("-", "")
        entry = FinancasEntry(
            workspace_id=ws_id,
            code=f"{prefix}-{ym}-{ext_id[:6].upper()}",
            entry_type=entry_type,
            description=description,
            document_number=doc_number[:80] if doc_number else None,
            party_id=party_id,
            party_name=party_name,
            party_document=party_doc,
            category_id=primary_cat_id,
            cost_center_id=primary_cc_id,
            account_id=entry_account_id,
            competence_date=comp_date,
            due_date=due_date,
            original_amount=original_amount,
            balance_amount=original_amount,
            status="pending",
            recurrence_type="installment" if installment_tot > 1 else "single",
            installment_number=installment_num,
            installment_total=installment_tot,
            observations=obs,
        )
        session.add(entry)
        await session.flush()
    else:
        outcome = "updated"
        entry.description = description
        entry.document_number = doc_number[:80] if doc_number else entry.document_number
        entry.party_id = party_id or entry.party_id
        entry.party_name = party_name or entry.party_name
        entry.party_document = party_doc or entry.party_document
        entry.category_id = primary_cat_id
        entry.cost_center_id = primary_cc_id
        entry.account_id = entry_account_id or entry.account_id
        entry.competence_date = comp_date
        entry.due_date = due_date
        entry.original_amount = original_amount
        entry.observations = obs or entry.observations
        await session.execute(
            delete(FinancasEntryAllocation).where(
                FinancasEntryAllocation.workspace_id == ws_id,
                FinancasEntryAllocation.entry_id == entry.id,
            )
        )

    for alloc in allocs_resolved:
        session.add(
            FinancasEntryAllocation(
                workspace_id=ws_id,
                entry_id=entry.id,
                category_id=alloc["category_id"],
                cost_center_id=alloc["cost_center_id"],
                amount=alloc["amount"],
                percentage=alloc["percentage"],
            )
        )

    # 5. Baixas (FinancasSettlement)
    raw_baixas = detail.get("baixas") or []
    if isinstance(raw_baixas, list):
        for idx, b_item in enumerate(raw_baixas):
            if not isinstance(b_item, dict):
                continue
            b_ext_id = str(b_item.get("id") or f"{ext_id}:b:{idx}").strip()
            b_link = await _find_external_link(session, ws_id, conn_id, "settlement", b_ext_id)
            if b_link is not None:
                continue

            raw_b_comp = b_item.get("valor_composicao")
            b_comp: dict[str, Any] = raw_b_comp if isinstance(raw_b_comp, dict) else {}
            principal = round(
                float(
                    b_comp.get("valor_bruto")
                    or b_item.get("valor_pago")
                    or b_item.get("valor")
                    or 0.0
                ),
                2,
            )
            interest = round(
                float(b_comp.get("juros") or 0.0) + float(b_comp.get("multa") or 0.0),
                2,
            )
            discount = round(float(b_comp.get("desconto") or 0.0), 2)
            net = round(
                float(b_comp.get("valor_liquido") or max(0.0, principal + interest - discount)),
                2,
            )
            if principal <= 0 and net <= 0:
                continue
            if principal <= 0:
                principal = net

            b_acc_id = entry_account_id
            b_acc_raw = b_item.get("conta_financeira") or b_item.get("id_conta_financeira")
            b_acc_ext = str(b_acc_raw.get("id") if isinstance(b_acc_raw, dict) else b_acc_raw or "").strip()
            if b_acc_ext:
                b_acc_lk = await _find_external_link(session, ws_id, conn_id, "account", b_acc_ext)
                if b_acc_lk is not None:
                    b_acc_id = b_acc_lk.local_id
            if b_acc_id is None:
                continue

            pm_id = await _resolve_or_create_payment_method(
                session, ws_id, b_item.get("metodo_pagamento"), fin_models
            )
            b_date = str(b_item.get("data_pagamento") or due_date)[:10]
            settlement = FinancasSettlement(
                workspace_id=ws_id,
                entry_id=entry.id,
                account_id=b_acc_id,
                payment_method_id=pm_id,
                settlement_date=b_date,
                principal_amount=principal,
                interest_amount=interest,
                discount_amount=discount,
                net_amount=net,
                document_ref=doc_number[:80] if doc_number else None,
                observations=f"Baixa importada do Conta Azul (ID {b_ext_id}).",
            )
            session.add(settlement)
            await session.flush()
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="settlement",
                external_id=b_ext_id,
                local_id=settlement.id,
                ext_hash=_payload_hash(b_item),
            )

    await session.flush()
    await fin_service._recalculate_entry_totals(session, ws_id, entry)
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type=entity_type,
        external_id=ext_id,
        local_id=entry.id,
        ext_hash=ext_hash,
    )
    _record_item(
        session,
        job=job,
        entity_type=entity_type,
        external_id=ext_id,
        display_label=description,
        local_id=entry.id,
        status=outcome,
    )


async def _reconcile_account_balances(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    client: ContaAzulClient,
    fin_models: Any,
) -> None:
    """Ajusta initial_balance das contas importadas para bater exato com o saldo atual no Conta Azul."""
    FinancasAccount = fin_models.FinancasAccount
    FinancasEntry = fin_models.FinancasEntry
    FinancasSettlement = fin_models.FinancasSettlement
    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None

    links = list(
        (
            await session.scalars(
                select(ToolboxErpExternalLink).where(
                    ToolboxErpExternalLink.workspace_id == ws_id,
                    ToolboxErpExternalLink.connection_id == conn_id,
                    ToolboxErpExternalLink.entity_type == "account",
                )
            )
        ).all()
    )
    for lk in links:
        acc = await session.scalar(
            select(FinancasAccount).where(
                FinancasAccount.id == lk.local_id,
                FinancasAccount.workspace_id == ws_id,
            )
        )
        if acc is None:
            continue
        try:
            ca_balance = await client.get_conta_saldo_atual(lk.external_id)
            mov_rows = (
                await session.execute(
                    select(
                        FinancasEntry.entry_type,
                        func.coalesce(func.sum(FinancasSettlement.net_amount), 0.0),
                    )
                    .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
                    .where(
                        FinancasSettlement.workspace_id == ws_id,
                        FinancasSettlement.account_id == acc.id,
                        FinancasEntry.status != "cancelled",
                    )
                    .group_by(FinancasEntry.entry_type)
                )
            ).all()
            inflows = sum(float(amt or 0.0) for etype, amt in mov_rows if etype in ("receivable", "transfer_in"))
            outflows = sum(float(amt or 0.0) for etype, amt in mov_rows if etype in ("payable", "transfer_out"))
            acc.initial_balance = round(ca_balance - (inflows - outflows), 2)
            _record_item(
                session,
                job=job,
                entity_type="balance_reconciliation",
                external_id=lk.external_id,
                display_label=acc.name,
                local_id=acc.id,
                status="updated",
            )
        except Exception as exc:
            _record_item(
                session,
                job=job,
                entity_type="balance_reconciliation",
                external_id=lk.external_id,
                display_label=acc.name,
                local_id=acc.id,
                status="failed",
                error_message=str(exc)[:500],
            )


# ----------------------------------------------------------------------
# Execução em Lotes do Motor ARQ
# ----------------------------------------------------------------------


async def process_conta_azul_import_batch(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Processa 1 lote/etapa de um ToolboxErpImportJob e retorna `{continue, status}`."""
    job = (
        await session.scalars(
            select(ToolboxErpImportJob).where(ToolboxErpImportJob.id == job_id)
        )
    ).first()
    if job is None:
        return {"continue": False, "status": "not_found"}
    if job.status in ("paused", "cancelled", "completed", "completed_with_errors", "failed"):
        return {"continue": False, "status": job.status}

    conn = (
        await session.scalars(
            select(ToolboxErpConnection).where(ToolboxErpConnection.id == job.connection_id)
        )
    ).first()
    if conn is None:
        job.status = "failed"
        job.last_error = "Conexão Conta Azul vinculada foi removida."
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"continue": False, "status": job.status}

    try:
        pessoas_models = _load_slice_module("src.slices.pessoas.models", "Pessoas")
        fin_models = _load_slice_module("src.slices.financas.models", "Finanças")
        fin_service = _load_slice_module("src.slices.financas.service", "Finanças")
        client = await _build_conta_azul_client(session, conn, transport=transport)
    except Exception as exc:
        job.status = "failed"
        job.last_error = str(exc)[:500]
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"continue": False, "status": job.status}

    job.status = "running"
    job.heartbeat_at = datetime.now(UTC)
    opts = dict(job.options_json or {})
    conflict_mode = str(opts.get("conflict_mode") or "create_only")
    cursor = dict(job.cursor_json or {})
    stages: list[str] = list(cursor.get("stages") or _build_stage_list(opts))
    stage_idx = int(cursor.get("stage_index") or 0)
    page = int(cursor.get("page") or 1)

    if stage_idx >= len(stages):
        job.status = "completed_with_errors" if int(job.failed_count or 0) > 0 else "completed"
        job.current_stage = None
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"continue": False, "status": job.status}

    stage = stages[stage_idx]
    job.current_stage = stage
    date_from, date_to = resolve_conta_azul_date_bounds(opts)
    status_filter = str(opts.get("status_filter") or "all")
    page_size = 50
    advance_stage = False

    try:
        if stage == "pessoas":
            items, total = await client.list_pessoas(page=page, page_size=page_size)
            if page == 1 and total > 0:
                job.total_discovered = int(job.total_discovered or 0) + total
            for item in items:
                try:
                    await _import_pessoa_item(
                        session,
                        job=job,
                        item=item,
                        conflict_mode=conflict_mode,
                        pessoas_models=pessoas_models,
                        fin_models=fin_models,
                    )
                except Exception as exc:
                    _record_item(
                        session,
                        job=job,
                        entity_type="person",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("nome") or ""),
                        local_id=None,
                        status="failed",
                        error_message=str(exc),
                    )
            if not items or page * page_size >= total or len(items) < page_size:
                advance_stage = True
            else:
                page += 1

        elif stage == "accounts":
            items, total = await client.list_contas_financeiras(page=page, page_size=page_size)
            if page == 1 and total > 0:
                job.total_discovered = int(job.total_discovered or 0) + total
            for item in items:
                try:
                    await _import_account_item(
                        session,
                        job=job,
                        item=item,
                        conflict_mode=conflict_mode,
                        fin_models=fin_models,
                    )
                except Exception as exc:
                    _record_item(
                        session,
                        job=job,
                        entity_type="account",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("nome") or ""),
                        local_id=None,
                        status="failed",
                        error_message=str(exc),
                    )
            if not items or page * page_size >= total or len(items) < page_size:
                advance_stage = True
            else:
                page += 1

        elif stage == "categories":
            all_cats: list[dict[str, Any]] = []
            c_page = 1
            while True:
                c_items, c_total = await client.list_categorias(page=c_page, page_size=100)
                all_cats.extend(c_items)
                if not c_items or c_page * 100 >= c_total or len(c_items) < 100:
                    break
                c_page += 1
            job.total_discovered = int(job.total_discovered or 0) + len(all_cats)
            await _import_categories_catalog(
                session,
                job=job,
                raw_items=all_cats,
                conflict_mode=conflict_mode,
                fin_models=fin_models,
            )
            advance_stage = True

        elif stage == "cost_centers":
            items, total = await client.list_centros_de_custo(page=page, page_size=100)
            if page == 1 and total > 0:
                job.total_discovered = int(job.total_discovered or 0) + total
            for item in items:
                try:
                    await _import_cost_center_item(
                        session,
                        job=job,
                        item=item,
                        conflict_mode=conflict_mode,
                        fin_models=fin_models,
                    )
                except Exception as exc:
                    _record_item(
                        session,
                        job=job,
                        entity_type="cost_center",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("nome") or ""),
                        local_id=None,
                        status="failed",
                        error_message=str(exc),
                    )
            if not items or page * 100 >= total or len(items) < 100:
                advance_stage = True
            else:
                page += 1

        elif stage in ("payables", "receivables"):
            is_pay = stage == "payables"
            if is_pay:
                items, total = await client.list_contas_a_pagar(
                    date_from=date_from,
                    date_to=date_to,
                    status_filter=status_filter,
                    page=page,
                    page_size=page_size,
                )
            else:
                items, total = await client.list_contas_a_receber(
                    date_from=date_from,
                    date_to=date_to,
                    status_filter=status_filter,
                    page=page,
                    page_size=page_size,
                )
            if page == 1 and total > 0:
                job.total_discovered = int(job.total_discovered or 0) + total
            for item in items:
                try:
                    await _import_financial_parcela(
                        session,
                        job=job,
                        client=client,
                        summary_item=item,
                        entry_type="payable" if is_pay else "receivable",
                        conflict_mode=conflict_mode,
                        pessoas_models=pessoas_models,
                        fin_models=fin_models,
                        fin_service=fin_service,
                    )
                except Exception as exc:
                    _record_item(
                        session,
                        job=job,
                        entity_type="payable" if is_pay else "receivable",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("descricao") or ""),
                        local_id=None,
                        status="failed",
                        error_message=str(exc),
                    )
            if not items or page * page_size >= total or len(items) < page_size:
                advance_stage = True
            else:
                page += 1

        elif stage == "reconcile_balances":
            await _reconcile_account_balances(
                session,
                job=job,
                client=client,
                fin_models=fin_models,
            )
            advance_stage = True

        else:
            advance_stage = True

    except Exception as exc:
        job.status = "failed"
        job.last_error = str(exc)[:500]
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"continue": False, "status": job.status}

    if advance_stage:
        stage_idx += 1
        page = 1

    job.cursor_json = {"stages": stages, "stage_index": stage_idx, "page": page}
    if stage_idx >= len(stages):
        job.status = "completed_with_errors" if int(job.failed_count or 0) > 0 else "completed"
        job.current_stage = None
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"continue": False, "status": job.status}

    job.current_stage = stages[stage_idx]
    job.heartbeat_at = datetime.now(UTC)
    await session.commit()
    return {"continue": True, "status": job.status}


async def sweep_stalled_conta_azul_jobs(session: AsyncSession) -> dict[str, int]:
    """Recupera jobs Conta Azul `running` com heartbeat parado há mais de 3 minutos."""
    cutoff = datetime.now(UTC) - timedelta(minutes=3)
    rows = (
        await session.scalars(
            select(ToolboxErpImportJob).where(
                ToolboxErpImportJob.status == "running",
                ToolboxErpImportJob.heartbeat_at < cutoff,
            )
        )
    ).all()
    rescued = 0
    for job in rows:
        job.heartbeat_at = datetime.now(UTC)
        await _enqueue_conta_azul_batch(job.id)
        rescued += 1
    if rescued:
        await session.commit()
    return {"rescued": rescued}
