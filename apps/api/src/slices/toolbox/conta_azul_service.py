"""Motor de conexão OAuth 2.0 e importação assíncrona Conta Azul (API v2) no App ToolBox."""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
import re
import time
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import Request
from loguru import logger
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.database import AsyncSessionLocal
from src.core.errors import AppException, NotFoundException
from src.core.queue import get_queue
from src.slices.audit.service import log_audit_event
from src.slices.toolbox.connectors.conta_azul_api import (
    ContaAzulClient,
    normalize_conta_azul_date,
    resolve_conta_azul_date_bounds,
    split_conta_azul_date_windows,
)
from src.slices.toolbox.conta_azul_attachments import (
    extract_conta_azul_attachments_from_detail,
    sync_entry_conta_azul_attachments,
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
    ToolboxContaAzulAttachmentsSyncRequest,
    ToolboxContaAzulCapabilities,
    ToolboxContaAzulImportOptions,
    ToolboxContaAzulManualTokenCreate,
    ToolboxContaAzulOAuthAuthorizeRequest,
    ToolboxContaAzulOAuthAuthorizeResponse,
    ToolboxContaAzulOAuthConfigRead,
    ToolboxContaAzulOAuthConfigUpsert,
    ToolboxContaAzulPreviewResponse,
    ToolboxContaAzulRevertResponse,
    ToolboxErpConnectionRead,
    ToolboxErpConnectionTestResponse,
    ToolboxErpImportItemRead,
    ToolboxErpImportJobCreate,
    ToolboxErpImportJobRead,
    ToolboxOAuthSecretRevealResponse,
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


def _format_iso_date_br(iso_str: str) -> str:
    clean = str(iso_str or "").strip()[:10]
    parts = clean.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return clean


def _dedupe_items_by_external_id(
    items: list[dict[str, Any]],
    keys: tuple[str, ...] = ("id", "id_parcela"),
) -> list[dict[str, Any]]:
    """Mantém a primeira ocorrência de cada ID externo na página preservando itens sem ID para erro isolado."""
    deduped: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in items:
        ext_id = ""
        for k in keys:
            val = str(item.get(k) or "").strip()
            if val:
                ext_id = val
                break
        if ext_id:
            if ext_id in seen_ids:
                continue
            seen_ids.add(ext_id)
        deduped.append(item)
    return deduped


def _is_postgres_session(session: AsyncSession) -> bool:
    try:
        bind = session.bind or session.get_bind()
    except Exception:
        return False
    return bool(bind is not None and bind.dialect.name == "postgresql")


def _job_advisory_lock_key(job_id: uuid.UUID) -> int:
    digest = hashlib.blake2b(f"toolbox_ca_job:{job_id}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


async def _try_acquire_job_lock(session: AsyncSession, job_id: uuid.UUID) -> bool:
    if not _is_postgres_session(session):
        return True
    acquired = await session.scalar(
        text("SELECT pg_try_advisory_xact_lock(:key)"),
        {"key": _job_advisory_lock_key(job_id)},
    )
    return bool(acquired)


def _snapshot_job_counters(job: ToolboxErpImportJob) -> dict[str, Any]:
    return {
        "processed_count": int(job.processed_count or 0),
        "created_count": int(job.created_count or 0),
        "updated_count": int(job.updated_count or 0),
        "skipped_count": int(job.skipped_count or 0),
        "failed_count": int(job.failed_count or 0),
        "stats_by_entity_json": copy.deepcopy(job.stats_by_entity_json or {}),
    }


def _restore_job_counters(job: ToolboxErpImportJob, snap: dict[str, Any]) -> None:
    job.processed_count = snap["processed_count"]
    job.created_count = snap["created_count"]
    job.updated_count = snap["updated_count"]
    job.skipped_count = snap["skipped_count"]
    job.failed_count = snap["failed_count"]
    job.stats_by_entity_json = copy.deepcopy(snap["stats_by_entity_json"])


def _serialize_erp_job(
    job: ToolboxErpImportJob,
    connection_name: str | None = None,
) -> ToolboxErpImportJobRead:
    opts_dict = dict(job.options_json or {})
    opts = ToolboxContaAzulImportOptions(**opts_dict)
    total = int(job.total_discovered or 0)
    processed = int(job.processed_count or 0)
    if job.status in ("completed", "completed_with_errors", "reverted"):
        progress = 100.0
    elif total > 0:
        progress = round(min(99.5, (processed / total) * 100.0), 1)
    else:
        progress = 0.0
    resolved_conn_name = connection_name
    if resolved_conn_name is None and "connection" in job.__dict__ and job.__dict__["connection"] is not None:
        resolved_conn_name = job.__dict__["connection"].name

    cursor = dict(job.cursor_json or {})
    current_page = max(1, int(cursor.get("page") or 1))
    current_window_index = max(0, int(cursor.get("window_index") or 0))
    total_windows = 0
    current_window_label: str | None = None
    if job.current_stage in ("payables", "receivables", "transfers"):
        date_from, date_to = resolve_conta_azul_date_bounds(opts_dict)
        windows = split_conta_azul_date_windows(date_from, date_to)
        total_windows = len(windows)
        if 0 <= current_window_index < total_windows:
            w_from, w_to = windows[current_window_index]
            current_window_label = f"{_format_iso_date_br(w_from)} a {_format_iso_date_br(w_to)}"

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
        current_page=current_page,
        current_window_index=current_window_index,
        total_windows=total_windows,
        current_window_label=current_window_label,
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


_CONTA_AZUL_OPERATION_LABELS: dict[str, str] = {
    "allow_import": "Importação de dados",
    "allow_delta_sync": "Sincronização Delta",
    "allow_reconcile_balances": "Reconciliação de saldos",
    "allow_revert": "Reversão de importações",
}

_CONTA_AZUL_MODULE_LABELS: dict[str, str] = {
    "import_pessoas": "Pessoas",
    "import_accounts": "Contas Financeiras",
    "import_categories": "Categorias",
    "import_cost_centers": "Centros de Custo",
    "import_payables": "Contas a Pagar",
    "import_receivables": "Contas a Receber",
    "import_transfers": "Transferências entre Contas",
}


def parse_conta_azul_capabilities(raw: dict[str, Any] | None) -> ToolboxContaAzulCapabilities:
    """Converte o JSON persistido de permissões do Conta Azul garantindo defaults seguros."""
    if not isinstance(raw, dict):
        return ToolboxContaAzulCapabilities()
    return ToolboxContaAzulCapabilities.model_validate(raw)


async def ensure_conta_azul_enabled_and_capabilities(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    required_operations: tuple[str, ...] = (),
    options: dict[str, Any] | None = None,
) -> ToolboxContaAzulCapabilities:
    """Valida se a integração Conta Azul está ativa no workspace e se as permissões solicitadas estão habilitadas."""
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "conta_azul",
            )
        )
    ).first()
    if ws_cfg is None:
        raise AppException(
            message="Configure e ative a integração Conta Azul neste workspace em /tools/conexoes/conta-azul.",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_OAUTH_NOT_CONFIGURED",
        )
    if not ws_cfg.is_enabled:
        raise AppException(
            message="A integração Conta Azul está desativada neste workspace.",
            status_code=403,
            code="TOOLBOX_CONTA_AZUL_DISABLED",
        )
    has_secret = bool((decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip())
    if not ws_cfg.client_id.strip() or not has_secret:
        raise AppException(
            message="Credenciais OAuth Conta Azul incompletas neste workspace.",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_OAUTH_NOT_CONFIGURED",
        )

    caps = parse_conta_azul_capabilities(ws_cfg.capabilities_json)
    for op_key in required_operations:
        if not getattr(caps, op_key, True):
            label = _CONTA_AZUL_OPERATION_LABELS.get(op_key, op_key)
            raise AppException(
                message=f"A operação '{label}' está desabilitada nas configurações do Conta Azul deste workspace.",
                status_code=403,
                code="TOOLBOX_CONTA_AZUL_CAPABILITY_DISABLED",
            )

    if options is not None:
        for mod_key, label in _CONTA_AZUL_MODULE_LABELS.items():
            if bool(options.get(mod_key, False)) and not getattr(caps, mod_key, True):
                raise AppException(
                    message=f"O módulo '{label}' está desabilitado nas configurações do Conta Azul deste workspace.",
                    status_code=403,
                    code="TOOLBOX_CONTA_AZUL_CAPABILITY_DISABLED",
                )

    return caps


async def _count_financas_entries(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    try:
        fin_models = _load_slice_module("src.slices.financas.models", "Finanças")
    except AppException:
        return 0
    FinancasEntry = getattr(fin_models, "FinancasEntry", None)
    if FinancasEntry is None:
        return 0
    count_val = await session.scalar(
        select(func.count(FinancasEntry.id)).where(FinancasEntry.workspace_id == workspace_id)
    )
    return int(count_val or 0)


async def get_conta_azul_oauth_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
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
    has_workspace_secret = bool(
        ws_cfg and (decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip()
    )
    saved_client_id = ws_cfg.client_id.strip() if ws_cfg and ws_cfg.client_id.strip() else None
    ws_configured = bool(ws_cfg and ws_cfg.is_enabled and saved_client_id and has_workspace_secret)
    financas_entries_count = await _count_financas_entries(session, workspace_id)
    return ToolboxContaAzulOAuthConfigRead(
        server_configured=False,
        workspace_override_configured=ws_configured,
        effective_configured=ws_configured,
        client_id=saved_client_id,
        client_id_preview=_preview_client_id(saved_client_id),
        has_workspace_secret=has_workspace_secret,
        is_enabled=ws_cfg.is_enabled if ws_cfg else False,
        redirect_uri=resolve_conta_azul_redirect_uri(request),
        capabilities=parse_conta_azul_capabilities(ws_cfg.capabilities_json if ws_cfg else None),
        financas_entries_count=financas_entries_count,
        financas_is_empty=(financas_entries_count == 0),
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
    existing_secret = (
        (decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip() if ws_cfg else ""
    )
    effective_client_id = clean_client_id or (ws_cfg.client_id.strip() if ws_cfg else "")

    if payload.is_enabled:
        if len(effective_client_id) < 4:
            raise AppException(
                message="Informe o Client ID do Conta Azul (mínimo 4 caracteres) para ativar a integração.",
                status_code=422,
                code="TOOLBOX_OAUTH_CLIENT_ID_REQUIRED",
            )
        if not clean_secret and not existing_secret:
            raise AppException(
                message="Informe o Client Secret do Conta Azul para ativar a integração.",
                status_code=422,
                code="TOOLBOX_OAUTH_SECRET_REQUIRED",
            )

    caps_dict = (
        payload.capabilities.model_dump()
        if payload.capabilities is not None
        else (
            parse_conta_azul_capabilities(ws_cfg.capabilities_json).model_dump()
            if ws_cfg is not None
            else ToolboxContaAzulCapabilities().model_dump()
        )
    )

    if ws_cfg is None:
        ws_cfg = ToolboxWorkspaceOAuthConfig(
            workspace_id=workspace_id,
            provider="conta_azul",
            client_id=effective_client_id,
            client_secret_encrypted=encrypt_secret(clean_secret) if clean_secret else None,
            is_enabled=payload.is_enabled,
            capabilities_json=caps_dict,
            updated_by_id=user_id,
        )
        session.add(ws_cfg)
    else:
        if clean_client_id:
            ws_cfg.client_id = clean_client_id
        if clean_secret:
            ws_cfg.client_secret_encrypted = encrypt_secret(clean_secret)
        ws_cfg.is_enabled = payload.is_enabled
        ws_cfg.capabilities_json = caps_dict
        ws_cfg.updated_by_id = user_id

    await session.commit()
    return await get_conta_azul_oauth_config(session, workspace_id, request)


async def reveal_conta_azul_oauth_secret(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user_email: str | None,
    request: Request | None = None,
) -> ToolboxOAuthSecretRevealResponse:
    """Descriptografa e retorna o Client Secret Conta Azul salvo exclusivamente no workspace."""
    ws_cfg = (
        await session.scalars(
            select(ToolboxWorkspaceOAuthConfig).where(
                ToolboxWorkspaceOAuthConfig.workspace_id == workspace_id,
                ToolboxWorkspaceOAuthConfig.provider == "conta_azul",
            )
        )
    ).first()
    secret = (decrypt_secret(ws_cfg.client_secret_encrypted) or "").strip() if ws_cfg else ""
    if ws_cfg is None or not secret:
        raise AppException(
            message="Nenhum Client Secret salvo para o Conta Azul neste workspace.",
            status_code=404,
            code="TOOLBOX_OAUTH_SECRET_NOT_FOUND",
        )
    await log_audit_event(
        action="toolbox.conta_azul_oauth_secret.revealed",
        resource_type="toolbox_oauth_config",
        resource_id=str(ws_cfg.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        request=request,
    )
    return ToolboxOAuthSecretRevealResponse(client_secret=secret)


async def create_conta_azul_oauth_authorize(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxContaAzulOAuthAuthorizeRequest,
    request: Request | None = None,
) -> ToolboxContaAzulOAuthAuthorizeResponse:
    if payload.reconnect_connection_id is not None:
        await _get_erp_connection_or_404(session, workspace_id, payload.reconnect_connection_id)
    client_id, _, _ = await resolve_effective_conta_azul_oauth_credentials(session, workspace_id)
    redirect_uri = resolve_conta_azul_redirect_uri(request)
    url = build_conta_azul_authorize_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        workspace_id=workspace_id,
        user_id=user_id,
        connection_name=payload.connection_name,
        return_path=payload.return_path,
        reconnect_connection_id=payload.reconnect_connection_id,
    )
    return ToolboxContaAzulOAuthAuthorizeResponse(authorization_url=url, redirect_uri=redirect_uri)


async def _find_existing_conta_azul_connection(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    reconnect_connection_id: uuid.UUID | None,
    external_company_id: str | None,
    company_name: str | None,
    custom_name: str,
) -> ToolboxErpConnection | None:
    if reconnect_connection_id is not None:
        conn = (
            await session.scalars(
                select(ToolboxErpConnection).where(
                    ToolboxErpConnection.id == reconnect_connection_id,
                    ToolboxErpConnection.workspace_id == workspace_id,
                    ToolboxErpConnection.provider == "conta_azul",
                )
            )
        ).first()
        if conn is not None:
            return conn

    existing_rows = list(
        (
            await session.scalars(
                select(ToolboxErpConnection)
                .where(
                    ToolboxErpConnection.workspace_id == workspace_id,
                    ToolboxErpConnection.provider == "conta_azul",
                )
                .order_by(ToolboxErpConnection.created_at.desc())
            )
        ).all()
    )
    clean_ext = (external_company_id or "").strip()
    if clean_ext:
        for row in existing_rows:
            if (row.external_company_id or "").strip() == clean_ext:
                return row

    clean_company = (company_name or "").strip().lower()
    if clean_company:
        for row in existing_rows:
            if (row.company_name or "").strip().lower() == clean_company:
                return row

    clean_custom = custom_name.strip().lower()
    if clean_custom:
        for row in existing_rows:
            if (row.name or "").strip().lower() == clean_custom:
                return row

    return None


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
    return_path = "/tools/conexoes/conta-azul"
    if not state:
        return return_path, None, (error or "Parâmetro state ausente.")[:300]

    try:
        state_data = verify_oauth_state(state)
        workspace_id = uuid.UUID(str(state_data["workspace_id"]))
        user_id = uuid.UUID(str(state_data["user_id"]))
    except AppException as exc:
        return return_path, None, exc.message[:300]
    except Exception:
        return return_path, None, "Estado OAuth inválido ou expirado. Tente autorizar novamente."

    raw_return = str(state_data.get("return_path") or "").strip()
    if raw_return.startswith("/"):
        return_path = raw_return
    custom_name = str(state_data.get("connection_name") or "").strip()
    reconnect_conn_id: uuid.UUID | None = None
    raw_reconnect = str(state_data.get("reconnect_connection_id") or "").strip()
    if raw_reconnect:
        try:
            reconnect_conn_id = uuid.UUID(raw_reconnect)
        except ValueError:
            reconnect_conn_id = None

    if error:
        return return_path, None, f"Autorização recusada pelo Conta Azul ({error})."[:300]
    if not code:
        return return_path, None, "Código OAuth não retornado pelo Conta Azul."

    try:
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
    except AppException as exc:
        return return_path, None, exc.message[:300]
    except Exception as exc:
        return return_path, None, f"Erro ao concluir autenticação OAuth no Conta Azul: {str(exc)}"[:300]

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
    external_company_id: str | None = None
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
        if info.get("company_id"):
            external_company_id = str(info["company_id"])[:120]
    except Exception as exc:
        last_error = str(exc)[:400]

    now = datetime.now(UTC)
    existing = await _find_existing_conta_azul_connection(
        session,
        workspace_id=workspace_id,
        reconnect_connection_id=reconnect_conn_id,
        external_company_id=external_company_id,
        company_name=company_name,
        custom_name=custom_name,
    )
    if existing is not None:
        if custom_name:
            existing.name = custom_name[:160]
        if company_name:
            existing.company_name = company_name[:255]
        if external_company_id:
            existing.external_company_id = external_company_id
        existing.credentials_encrypted = encrypted_creds
        existing.status = "connected"
        existing.last_tested_at = now
        existing.last_error = last_error
        existing.metadata_json = {**(existing.metadata_json or {}), "auth_mode": "oauth"}
        await session.flush()
        await log_audit_event(
            action="toolbox.conta_azul.oauth_reconnected",
            resource_type="toolbox_erp_connection",
            resource_id=str(existing.id),
            workspace_id=workspace_id,
            user_id=user_id,
            request=request,
        )
        await session.commit()
        await session.refresh(existing)
        return return_path, existing.id, None

    display_name = custom_name or company_name or f"Conta Azul ({now.strftime('%d/%m %H:%M')})"
    conn = ToolboxErpConnection(
        workspace_id=workspace_id,
        created_by_id=user_id,
        provider="conta_azul",
        name=display_name[:160],
        external_company_id=external_company_id,
        company_name=company_name[:255] if company_name else None,
        credentials_encrypted=encrypted_creds,
        status="connected",
        last_tested_at=now,
        last_error=last_error,
        metadata_json={"auth_mode": "oauth"},
    )
    session.add(conn)
    await session.flush()
    await log_audit_event(
        action="toolbox.conta_azul.oauth_connected",
        resource_type="toolbox_erp_connection",
        resource_id=str(conn.id),
        workspace_id=workspace_id,
        user_id=user_id,
        request=request,
    )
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


async def _resolve_oauth_credentials_for_token(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    has_refresh_token: bool,
) -> tuple[str, str]:
    await ensure_conta_azul_enabled_and_capabilities(session, workspace_id)
    try:
        client_id, client_secret, _ = await resolve_effective_conta_azul_oauth_credentials(
            session, workspace_id
        )
        return client_id, client_secret
    except AppException as exc:
        if not has_refresh_token and exc.code == "TOOLBOX_CONTA_AZUL_OAUTH_NOT_CONFIGURED":
            return "", ""
        raise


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
            status_code=422,
            code="TOOLBOX_CONTA_AZUL_NO_CREDENTIALS",
        )

    client_id, client_secret = await _resolve_oauth_credentials_for_token(
        session,
        conn.workspace_id,
        has_refresh_token=bool(refresh_token),
    )

    conn_id = conn.id

    async def _persist_refreshed_tokens(new_bundle: dict[str, Any]) -> None:
        creds.update(
            {
                "access_token": new_bundle["access_token"],
                "refresh_token": new_bundle["refresh_token"],
                "expires_at": new_bundle["expires_at"],
                "token_type": new_bundle.get("token_type") or "Bearer",
            }
        )
        encrypted = encrypt_json(creds)
        if _is_postgres_session(session) and transport is None:
            async with AsyncSessionLocal() as token_session:
                db_conn = (
                    await token_session.scalars(
                        select(ToolboxErpConnection).where(ToolboxErpConnection.id == conn_id)
                    )
                ).first()
                if db_conn is not None:
                    db_conn.credentials_encrypted = encrypted
                    db_conn.status = "connected"
                    db_conn.last_error = None
                    await token_session.commit()
            return

        conn.credentials_encrypted = encrypted
        conn.status = "connected"
        conn.last_error = None
        if session.in_nested_transaction():
            await session.flush()
        else:
            await session.commit()

    async def _mark_refresh_failed(reason: str) -> None:
        truncated_reason = reason[:400]
        if _is_postgres_session(session) and transport is None:
            async with AsyncSessionLocal() as token_session:
                db_conn = (
                    await token_session.scalars(
                        select(ToolboxErpConnection).where(ToolboxErpConnection.id == conn_id)
                    )
                ).first()
                if db_conn is not None:
                    db_conn.status = "expired"
                    db_conn.last_error = truncated_reason
                    await token_session.commit()
            return

        conn.status = "expired"
        conn.last_error = truncated_reason
        if session.in_nested_transaction():
            await session.flush()
        else:
            await session.commit()

    return ContaAzulClient(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        client_id=client_id,
        client_secret=client_secret,
        on_tokens_refreshed=_persist_refreshed_tokens,
        on_refresh_failed=_mark_refresh_failed,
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


async def create_conta_azul_manual_token_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxContaAzulManualTokenCreate,
    *,
    user_email: str | None = None,
    request: Request | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ToolboxErpConnectionRead:
    """Valida um Bearer token manual na API v2 do Conta Azul e persiste a conexão criptografada."""
    refresh_token = (payload.refresh_token or "").strip()
    client_id, client_secret = await _resolve_oauth_credentials_for_token(
        session,
        workspace_id,
        has_refresh_token=bool(refresh_token),
    )

    access_token = payload.access_token.strip()
    if access_token.lower().startswith("bearer "):
        access_token = access_token[7:].strip()
    if len(access_token) < 10:
        raise AppException(
            message="Informe um Access Token Conta Azul válido.",
            status_code=422,
            code="TOOLBOX_CONTA_AZUL_INVALID_TOKEN",
        )
    expires_at = int(time.time()) + int(payload.expires_in or 3600)

    client = ContaAzulClient(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        client_id=client_id,
        client_secret=client_secret,
        transport=transport,
        base_backoff=0.01 if transport is not None else 0.5,
    )
    try:
        async with client:
            info = await client.test_connection()
    except Exception as exc:
        detail = getattr(exc, "message", None) or str(exc)
        raise AppException(
            message=f"Token rejeitado pela API v2 do Conta Azul: {detail}",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_INVALID_TOKEN",
        ) from exc

    creds_payload = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "token_type": "Bearer",
        "auth_mode": "manual_token",
    }
    now = datetime.now(UTC)
    conn = ToolboxErpConnection(
        workspace_id=workspace_id,
        created_by_id=user_id,
        provider="conta_azul",
        name=payload.name.strip()[:160],
        company_name=str(info.get("company_name") or "API v2 Conta Azul (Token Manual)")[:255],
        credentials_encrypted=encrypt_json(creds_payload),
        status="connected",
        last_tested_at=now,
        last_error=None,
        metadata_json={
            "auth_mode": "manual_token",
            "accounts_count": int(info.get("accounts_count") or 0),
        },
    )
    session.add(conn)
    await session.flush()
    await log_audit_event(
        action="toolbox.conta_azul.manual_token_connected",
        resource_type="toolbox_erp_connection",
        resource_id=str(conn.id),
        workspace_id=workspace_id,
        user_id=user_id,
        user_email=user_email,
        request=request,
    )
    await session.commit()
    await session.refresh(conn)
    return _serialize_erp_connection(conn)


async def test_conta_azul_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ToolboxErpConnectionTestResponse:
    await ensure_conta_azul_enabled_and_capabilities(session, workspace_id)
    conn = await _get_erp_connection_or_404(session, workspace_id, connection_id)
    now = datetime.now(UTC)
    try:
        client = await _build_conta_azul_client(session, conn, transport=transport)
        async with client:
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
        err_code = getattr(exc, "code", None)
        err_msg = getattr(exc, "message", None) or str(exc)
        conn.status = (
            "expired"
            if err_code in ("TOOLBOX_CONTA_AZUL_REFRESH_FAILED", "TOOLBOX_CONTA_AZUL_REFRESH_MISSING")
            else "error"
        )
        conn.last_tested_at = now
        conn.last_error = err_msg[:500]
        await session.commit()
        return ToolboxErpConnectionTestResponse(
            ok=False,
            message=err_msg,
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


def _is_unilateral_financial_scope(options: dict[str, Any]) -> bool:
    return bool(options.get("import_receivables", True)) != bool(
        options.get("import_payables", True)
    )


async def preview_conta_azul_import(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    options: ToolboxContaAzulImportOptions,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ToolboxContaAzulPreviewResponse:
    opts_dict = options.model_dump()
    caps = await ensure_conta_azul_enabled_and_capabilities(
        session,
        workspace_id,
        required_operations=("allow_import",),
        options=opts_dict,
    )
    conn = await _get_erp_connection_or_404(session, workspace_id, connection_id)
    client = await _build_conta_azul_client(session, conn, transport=transport)
    async with client:
        counts, samples = await client.preview_summary(opts_dict, sample_limit=5)
    date_from, date_to = resolve_conta_azul_date_bounds(opts_dict)
    warnings: list[str] = []
    effective_reconcile = bool(options.reconcile_balances)
    if effective_reconcile and not caps.allow_reconcile_balances:
        effective_reconcile = False
        warnings.append(
            "Reconciliação de saldos desabilitada nas permissões do Conta Azul deste workspace."
        )
    elif effective_reconcile and _is_unilateral_financial_scope(opts_dict):
        effective_reconcile = False
        warnings.append(
            "Conciliação automática de saldo desativada porque apenas um lado financeiro foi selecionado (Contas a Receber ou Contas a Pagar). Importe ambos juntos para conciliar o saldo inicial sem distorção."
        )
    return ToolboxContaAzulPreviewResponse(
        counts=counts,
        total_estimated=sum(counts.values()),
        date_from=date_from,
        date_to=date_to,
        samples=samples,
        warnings=warnings,
        effective_reconcile_balances=effective_reconcile,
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
    if options.get("replace_seed_catalogs", False) and (
        options.get("import_accounts", True)
        or options.get("import_categories", True)
        or options.get("import_cost_centers", True)
    ):
        stages.append("cleanup_seed_catalogs")
    if options.get("import_payables", True):
        stages.append("payables")
    if options.get("import_receivables", True):
        stages.append("receivables")
    if options.get("import_transfers", True):
        stages.append("transfers")
    if (
        options.get("reconcile_balances", True)
        and not _is_unilateral_financial_scope(options)
        and (
            options.get("import_accounts", True)
            or options.get("import_payables", True)
            or options.get("import_receivables", True)
            or options.get("import_transfers", True)
        )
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
    opts = payload.options.model_dump()
    req_ops: tuple[str, ...] = (
        ("allow_import", "allow_reconcile_balances")
        if payload.options.reconcile_balances
        else ("allow_import",)
    )
    await ensure_conta_azul_enabled_and_capabilities(
        session,
        workspace_id,
        required_operations=req_ops,
        options=opts,
    )
    conn = await _get_erp_connection_or_404(session, workspace_id, payload.connection_id)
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
        cursor_json={"stages": stages, "stage_index": 0, "page": 1, "window_index": 0},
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
    await ensure_conta_azul_enabled_and_capabilities(
        session,
        workspace_id,
        required_operations=("allow_import",),
        options=job.options_json or {},
    )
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
    await ensure_conta_azul_enabled_and_capabilities(
        session,
        workspace_id,
        required_operations=("allow_delta_sync",),
        options=job.options_json or {},
    )
    stages = _build_stage_list(job.options_json or {})
    job.status = "running"
    job.finished_at = None
    job.last_error = None
    job.heartbeat_at = datetime.now(UTC)
    job.cursor_json = {"stages": stages, "stage_index": 0, "page": 1, "window_index": 0}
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


def _normalize_name(value: str | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    decomposed = unicodedata.normalize("NFKD", raw)
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", no_accents.lower()).strip()
    return cleaned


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
    for pending in session.new:
        if (
            isinstance(pending, ToolboxErpExternalLink)
            and pending.workspace_id == workspace_id
            and pending.connection_id == connection_id
            and pending.entity_type == entity_type
            and pending.external_id == external_id
        ):
            return pending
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
        link = ToolboxErpExternalLink(
            workspace_id=workspace_id,
            connection_id=connection_id,
            provider="conta_azul",
            entity_type=entity_type,
            external_id=external_id,
            local_id=local_id,
            external_hash=ext_hash,
            last_synced_at=now,
        )
        session.add(link)
        await session.flush()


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


async def _find_existing_person_match(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    external_id: str | None,
    doc_digits: str | None,
    email: str | None,
    raw_name: str | None,
    PessoasPerson: Any,
) -> tuple[Any | None, bool]:
    """Busca PessoasPerson por link externo, CPF/CNPJ, e-mail ou nome normalizado.

    Retorna `(person, matched_by_link)`.
    """
    if external_id:
        link = await _find_external_link(
            session, workspace_id, connection_id, "person", external_id
        )
        if link is not None:
            person = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.id == link.local_id,
                    PessoasPerson.workspace_id == workspace_id,
                )
            )
            if person is not None:
                return person, True

    if doc_digits:
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.doc_num == doc_digits,
            )
        )
        if person is not None:
            return person, False

    if email:
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                func.lower(PessoasPerson.ct_main_email) == email.lower(),
            )
        )
        if person is not None:
            return person, False

    norm_target = _normalize_name(raw_name)
    if norm_target:
        candidates = list(
            (
                await session.scalars(
                    select(PessoasPerson).where(PessoasPerson.workspace_id == workspace_id)
                )
            ).all()
        )
        for cand in candidates:
            if _normalize_name(cand.name) == norm_target or (
                cand.profile_name and _normalize_name(cand.profile_name) == norm_target
            ):
                return cand, False

    return None, False


async def _create_person_from_payload(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    raw_name: str,
    trade_name: str | None = None,
    doc_digits: str | None = None,
    person_type: str = "PF",
    is_customer: bool = True,
    is_supplier: bool = False,
    is_carrier: bool = False,
    email: str | None = None,
    phone: str | None = None,
    landline: str | None = None,
    addr: dict[str, Any] | None = None,
    active: bool = True,
    PessoasPerson: Any,
) -> Any:
    max_code = await session.scalar(
        select(func.coalesce(func.max(PessoasPerson.code), 0)).where(
            PessoasPerson.workspace_id == workspace_id
        )
    )
    next_code = int(max_code or 0) + 1
    slug_base = re.sub(r"[^a-z0-9]+", "-", raw_name.lower()).strip("-")[:140] or "pessoa"
    addr = addr or {}
    person = PessoasPerson(
        workspace_id=workspace_id,
        code=next_code,
        name=raw_name[:255],
        slug=f"{slug_base}-{uuid.uuid4().hex[:6]}",
        profile_name=(trade_name or raw_name).strip()[:255],
        doc_num=doc_digits[:20] if doc_digits else None,
        person_type=person_type,
        status="active" if active else "inactive",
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
    return person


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
    person, matched_by_link = await _find_existing_person_match(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        external_id=ext_id,
        doc_digits=doc_digits,
        email=email,
        raw_name=raw_name,
        PessoasPerson=PessoasPerson,
    )

    if person is not None:
        # Match com Pessoa pré-existente no SoftForge (CPF/CNPJ, e-mail ou nome) nunca sobrescreve dados locais
        if not matched_by_link or conflict_mode == "create_only":
            if is_customer and not person.is_customer:
                person.is_customer = True
            if is_supplier and not person.is_supplier:
                person.is_supplier = True
            if is_carrier and not person.is_carrier:
                person.is_carrier = True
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
                error_message="Registro já existente vinculado." if not matched_by_link else None,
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

    person = await _create_person_from_payload(
        session,
        workspace_id=ws_id,
        raw_name=raw_name,
        trade_name=str(item.get("nome_fantasia") or raw_name),
        doc_digits=doc_digits,
        person_type=person_type,
        is_customer=is_customer,
        is_supplier=is_supplier,
        is_carrier=is_carrier,
        email=email,
        phone=phone,
        landline=landline,
        addr=addr,
        active=bool(item.get("ativo", True)),
        PessoasPerson=PessoasPerson,
    )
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


def _map_conta_azul_account_type(raw_type_value: Any) -> str:
    raw_type = str(raw_type_value or "").upper()
    if "CAIX" in raw_type or "DINHEIR" in raw_type or "ESPEC" in raw_type:
        if "CAIXINHA" in raw_type:
            return "cash"
        return "cash"
    if "CART" in raw_type and "CRED" in raw_type:
        return "credit_card"
    if "CARTAO" in raw_type and "CARTEIRA" not in raw_type:
        return "credit_card"
    if "POUP" in raw_type:
        return "savings"
    if "INVEST" in raw_type or "APLIC" in raw_type:
        return "investment"
    if any(tok in raw_type for tok in ("CARTEIR", "DIGITAL", "PAGAMENT", "COBRANC")):
        return "digital_wallet"
    return "checking"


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

    acc_type = _map_conta_azul_account_type(item.get("tipo") or item.get("tipo_conta"))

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
                external_id=ext_id or "unknown",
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

        snap = _snapshot_job_counters(job)
        try:
            async with session.begin_nested():
                if local_cat is not None:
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
                    await session.flush()
                    ext_to_local[ext_id] = local_cat.id
                else:
                    next_seq = seq
                    candidate_code = raw_code[:30] if raw_code else f"CA-{next_seq}"
                    while candidate_code in used_codes:
                        next_seq += 1
                        candidate_code = f"CA-{next_seq}"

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
                    await session.flush()
                    used_codes.add(candidate_code)
                    seq = next_seq + 1
                    cat_by_id[new_cat.id] = new_cat
                    ext_to_local[ext_id] = new_cat.id
        except Exception as exc:
            _restore_job_counters(job, snap)
            _record_item(
                session,
                job=job,
                entity_type="category",
                external_id=ext_id or "unknown",
                display_label=effective_name,
                local_id=None,
                status="failed",
                error_message=str(exc),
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


async def _resolve_parcela_party(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    party_obj: dict[str, Any],
    entry_type: str,
    pessoas_models: Any,
    fin_models: Any,
) -> tuple[uuid.UUID | None, str | None, str | None]:
    """Resolve ou cria Pessoa + FinancasParty a partir do cliente/fornecedor da parcela sem sobrescrever locais."""
    PessoasPerson = pessoas_models.PessoasPerson
    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None

    if not isinstance(party_obj, dict) or not (party_obj.get("id") or party_obj.get("nome")):
        return None, None, None

    p_ext_id = str(party_obj.get("id") or "").strip() or None
    p_name = str(party_obj.get("nome") or party_obj.get("razao_social") or "").strip()
    p_doc = _digits_only(
        str(
            party_obj.get("cpf_cnpj")
            or party_obj.get("cnpj")
            or party_obj.get("cpf")
            or party_obj.get("documento")
            or ""
        )
    ) or None
    p_email = str(party_obj.get("email") or "").strip().lower() or None

    person, _ = await _find_existing_person_match(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        external_id=p_ext_id,
        doc_digits=p_doc,
        email=p_email,
        raw_name=p_name or None,
        PessoasPerson=PessoasPerson,
    )
    if person is not None:
        if entry_type == "receivable" and not person.is_customer:
            person.is_customer = True
        if entry_type == "payable" and not person.is_supplier:
            person.is_supplier = True
        party = await _ensure_financas_party_for_person(
            session, workspace_id=ws_id, person=person, fin_models=fin_models
        )
        if p_ext_id:
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="person",
                external_id=p_ext_id,
                local_id=person.id,
                ext_hash=_payload_hash(party_obj),
            )
        return party.id, party.trade_name or party.name, party.document

    if not p_name:
        return None, None, None

    person = await _create_person_from_payload(
        session,
        workspace_id=ws_id,
        raw_name=p_name,
        trade_name=p_name,
        doc_digits=p_doc,
        person_type="PJ" if (p_doc and len(p_doc) == 14) else "PF",
        is_customer=entry_type == "receivable",
        is_supplier=entry_type == "payable",
        email=p_email,
        PessoasPerson=PessoasPerson,
    )
    party = await _ensure_financas_party_for_person(
        session, workspace_id=ws_id, person=person, fin_models=fin_models
    )
    if p_ext_id:
        await _upsert_external_link(
            session,
            workspace_id=ws_id,
            connection_id=conn_id,
            entity_type="person",
            external_id=p_ext_id,
            local_id=person.id,
            ext_hash=_payload_hash(party_obj),
        )
    session.add(
        ToolboxErpImportItem(
            workspace_id=ws_id,
            job_id=job.id,
            entity_type="person",
            external_id=(p_ext_id or f"parcela-person:{person.id}")[:160],
            display_label=p_name[:255],
            local_id=person.id,
            status="created",
        )
    )
    return party.id, party.trade_name or party.name, party.document


async def _resolve_category_local_id(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    cat_ext_id: str,
    cat_name: str | None,
    fin_models: Any,
) -> uuid.UUID | None:
    FinancasCategory = fin_models.FinancasCategory
    if cat_ext_id:
        c_lk = await _find_external_link(
            session, workspace_id, connection_id, "category", cat_ext_id
        )
        if c_lk is not None:
            return await _ensure_leaf_category_id(
                session, workspace_id, c_lk.local_id, fin_models
            )
    if cat_name:
        norm = _normalize_name(cat_name)
        if norm:
            cats = list(
                (
                    await session.scalars(
                        select(FinancasCategory).where(FinancasCategory.workspace_id == workspace_id)
                    )
                ).all()
            )
            for c in cats:
                if _normalize_name(c.name) == norm:
                    return await _ensure_leaf_category_id(session, workspace_id, c.id, fin_models)
    return None


async def _resolve_cost_center_local_id(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    cc_ext_id: str,
    cc_name: str | None,
    fin_models: Any,
) -> uuid.UUID | None:
    FinancasCostCenter = fin_models.FinancasCostCenter
    if cc_ext_id:
        cc_lk = await _find_external_link(
            session, workspace_id, connection_id, "cost_center", cc_ext_id
        )
        if cc_lk is not None:
            return uuid.UUID(str(cc_lk.local_id))
    if cc_name:
        norm = _normalize_name(cc_name)
        if norm:
            ccs = list(
                (
                    await session.scalars(
                        select(FinancasCostCenter).where(FinancasCostCenter.workspace_id == workspace_id)
                    )
                ).all()
            )
            for cc in ccs:
                if _normalize_name(cc.name) == norm:
                    return uuid.UUID(str(cc.id))
    return None


def _extract_conta_azul_metadata(
    detail: dict[str, Any],
    evento_obj: dict[str, Any],
    ext_id: str,
    ca_status: str,
) -> dict[str, Any]:
    raw_venda = detail.get("venda")
    venda: dict[str, Any] = raw_venda if isinstance(raw_venda, dict) else {}
    raw_contrato = detail.get("contrato")
    contrato: dict[str, Any] = raw_contrato if isinstance(raw_contrato, dict) else {}
    raw_cobranca = detail.get("cobranca")
    cobranca: dict[str, Any] = raw_cobranca if isinstance(raw_cobranca, dict) else {}
    meta: dict[str, Any] = {
        "conta_azul_parcela_id": ext_id,
    }
    evento_id = str(evento_obj.get("id") or detail.get("id_evento") or "").strip()
    if evento_id:
        meta["conta_azul_evento_id"] = evento_id
    if ca_status:
        meta["conta_azul_status"] = ca_status
    sale_number = (
        detail.get("numero_venda")
        or venda.get("numero")
        or contrato.get("numero")
        or evento_obj.get("numero")
    )
    if sale_number:
        meta["sale_number"] = str(sale_number).strip()[:80]
    our_number = detail.get("nosso_numero") or cobranca.get("nosso_numero")
    if our_number:
        meta["our_number"] = str(our_number).strip()[:80]
    digitable_line = detail.get("linha_digitavel") or cobranca.get("linha_digitavel")
    if digitable_line:
        meta["digitable_line"] = str(digitable_line).strip()[:120]
    boleto_url = (
        detail.get("url_boleto")
        or detail.get("link_boleto")
        or detail.get("link_cobranca")
        or detail.get("url_cobranca")
        or cobranca.get("url")
        or cobranca.get("link")
    )
    if boleto_url:
        meta["boleto_url"] = str(boleto_url).strip()[:500]
    return meta


async def _fetch_parcela_detail_for_item(
    client: ContaAzulClient,
    summary_item: dict[str, Any],
) -> dict[str, Any]:
    """Busca detalhe completo e baixas da parcela antes de abrir SAVEPOINT no banco."""
    ext_id = str(summary_item.get("id") or summary_item.get("id_parcela") or "").strip()
    detail = dict(summary_item)
    if not ext_id:
        return detail

    evento_raw = detail.get("evento")
    has_rateios = "rateios" in detail or (isinstance(evento_raw, dict) and "rateio" in evento_raw)
    if not has_rateios or "baixas" not in detail:
        try:
            fetched_detail = await client.get_parcela_detail(ext_id)
            if fetched_detail:
                detail = {**detail, **fetched_detail}
        except AppException as exc:
            if exc.status_code != 404:
                raise

    ca_status = str(detail.get("status") or summary_item.get("status") or "").strip().upper()
    raw_baixas = detail.get("baixas")
    if (not isinstance(raw_baixas, list) or len(raw_baixas) == 0) and (
        ca_status in ("QUITADO", "PAGO", "RECEBIDO", "RECEBIDO_PARCIAL", "ACQUITTED", "PARTIAL")
        or float(detail.get("valor_pago") or 0.0) > 0.0
    ):
        detail["baixas"] = await client.list_parcela_baixas(ext_id)
    detail["_baixas_prefetched"] = True
    return detail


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
    prefetched_detail: dict[str, Any] | None = None,
) -> None:
    FinancasAccount = fin_models.FinancasAccount
    FinancasEntry = fin_models.FinancasEntry
    FinancasEntryAllocation = fin_models.FinancasEntryAllocation
    FinancasSettlement = fin_models.FinancasSettlement

    ext_id = str(summary_item.get("id") or summary_item.get("id_parcela") or "").strip()
    if not ext_id:
        raise ValueError("Parcela financeira sem ID externo.")

    if prefetched_detail is not None:
        detail = dict(prefetched_detail)
    else:
        detail = await _fetch_parcela_detail_for_item(client, summary_item)

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None
    opts = dict(job.options_json or {})
    import_cancelled = bool(opts.get("import_cancelled", True))
    ext_hash = _payload_hash(detail)
    entity_type = "payable" if entry_type == "payable" else "receivable"
    raw_evento_obj = detail.get("evento")
    evento_obj: dict[str, Any] = raw_evento_obj if isinstance(raw_evento_obj, dict) else {}

    ca_status = str(detail.get("status") or summary_item.get("status") or "").strip().upper()
    is_cancelled_parcela = ca_status in (
        "PERDIDO",
        "CANCELADO",
        "RENEGOCIADO",
        "EXCLUIDO",
        "CANCELLED",
        "LOST",
        "CANCELED",
        "RENEGOTIATED",
    )

    description = str(
        detail.get("descricao")
        or evento_obj.get("descricao")
        or ("Conta a Pagar Conta Azul" if entry_type == "payable" else "Conta a Receber Conta Azul")
    ).strip()[:220]

    if is_cancelled_parcela and not import_cancelled:
        _record_item(
            session,
            job=job,
            entity_type=entity_type,
            external_id=ext_id,
            display_label=description,
            local_id=None,
            status="skipped",
            error_message=f"Título {ca_status.lower()} ignorado conforme configuração.",
        )
        return

    due_date = (
        normalize_conta_azul_date(detail.get("data_vencimento") or summary_item.get("data_vencimento"))
        or datetime.now(UTC).date().isoformat()
    )
    comp_date = (
        normalize_conta_azul_date(
            detail.get("data_competencia") or evento_obj.get("data_competencia")
        )
        or due_date
    )

    raw_total = (
        detail.get("valor_composicao")
        or detail.get("valor")
        or detail.get("total")
        or detail.get("valor_pago")
        or 0.0
    )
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

    # 1. Resolve Favorecido / Cliente (match não-destrutivo em Pessoas + FinancasParty)
    party_obj = detail.get("fornecedor") or detail.get("cliente") or detail.get("pessoa") or {}
    party_id, party_name, party_doc = await _resolve_parcela_party(
        session,
        job=job,
        party_obj=party_obj if isinstance(party_obj, dict) else {},
        entry_type=entry_type,
        pessoas_models=pessoas_models,
        fin_models=fin_models,
    )

    # 2. Conta Financeira prevista e Forma de Pagamento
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

    entry_pm_id = await _resolve_or_create_payment_method(
        session,
        ws_id,
        detail.get("metodo_pagamento") or evento_obj.get("metodo_pagamento"),
        fin_models,
    )

    # 3. Resolve Rateios (schema API v2 `evento.rateio` + `rateio_centro_custo` e fallback `rateios`)
    raw_rateios = (
        evento_obj.get("rateio")
        or evento_obj.get("rateios")
        or detail.get("rateio")
        or detail.get("rateios")
        or detail.get("categorias")
        or []
    )
    allocs_resolved: list[dict[str, Any]] = []
    if isinstance(raw_rateios, list):
        for r_item in raw_rateios:
            if not isinstance(r_item, dict):
                continue
            r_amt = round(float(r_item.get("valor") or r_item.get("amount") or 0.0), 2)
            r_cat_ext = str(
                r_item.get("id_categoria")
                or (r_item.get("categoria") or {}).get("id")
                or ""
            ).strip()
            r_cat_name = str(
                r_item.get("nome_categoria")
                or (r_item.get("categoria") or {}).get("nome")
                or ""
            ).strip() or None
            r_cat_id = await _resolve_category_local_id(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                cat_ext_id=r_cat_ext,
                cat_name=r_cat_name,
                fin_models=fin_models,
            )

            nested_ccs = r_item.get("rateio_centro_custo") or r_item.get("centros_de_custo")
            if isinstance(nested_ccs, list) and nested_ccs:
                for cc_item in nested_ccs:
                    if not isinstance(cc_item, dict):
                        continue
                    cc_amt = round(float(cc_item.get("valor") or 0.0), 2)
                    if cc_amt <= 0 and r_amt > 0:
                        cc_amt = round(r_amt / len(nested_ccs), 2)
                    if cc_amt <= 0:
                        continue
                    cc_ext = str(
                        cc_item.get("id_centro_custo")
                        or (cc_item.get("centro_de_custo") or {}).get("id")
                        or ""
                    ).strip()
                    cc_name = str(
                        cc_item.get("nome_centro_custo")
                        or (cc_item.get("centro_de_custo") or {}).get("nome")
                        or ""
                    ).strip() or None
                    cc_id = await _resolve_cost_center_local_id(
                        session,
                        workspace_id=ws_id,
                        connection_id=conn_id,
                        cc_ext_id=cc_ext,
                        cc_name=cc_name,
                        fin_models=fin_models,
                    )
                    if r_cat_id is None and cc_id is None:
                        continue
                    allocs_resolved.append(
                        {
                            "category_id": r_cat_id,
                            "cost_center_id": cc_id,
                            "amount": cc_amt,
                        }
                    )
                continue

            if r_amt <= 0:
                continue
            r_cc_ext = str(
                r_item.get("id_centro_custo")
                or (r_item.get("centro_de_custo") or {}).get("id")
                or ""
            ).strip()
            r_cc_name = str(
                r_item.get("nome_centro_custo")
                or (r_item.get("centro_de_custo") or {}).get("nome")
                or ""
            ).strip() or None
            r_cc_id = await _resolve_cost_center_local_id(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                cc_ext_id=r_cc_ext,
                cc_name=r_cc_name,
                fin_models=fin_models,
            )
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
            primary_cat_id = await _resolve_category_local_id(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                cat_ext_id=direct_cat_ext,
                cat_name=None,
                fin_models=fin_models,
            )
        direct_cc_ext = str(
            detail.get("id_centro_custo") or (detail.get("centro_de_custo") or {}).get("id") or ""
        ).strip()
        if direct_cc_ext:
            primary_cc_id = await _resolve_cost_center_local_id(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                cc_ext_id=direct_cc_ext,
                cc_name=None,
                fin_models=fin_models,
            )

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
    obs = str(detail.get("observacao") or evento_obj.get("observacao") or "").strip() or None
    installment_num = int(detail.get("indice") or detail.get("numero_parcela") or 1)
    installment_tot = max(installment_num, int(detail.get("total_parcelas") or 1))
    evento_id = str(evento_obj.get("id") or detail.get("id_evento") or "").strip() or None
    rec_group_id = (
        f"ca:{evento_id}"[:50]
        if evento_id and (installment_tot > 1 or evento_obj.get("recorrente"))
        else None
    )
    ext_meta = _extract_conta_azul_metadata(detail, evento_obj, ext_id, ca_status)
    if entry is not None:
        existing_meta = dict(entry.external_metadata_json or {})
        if "conta_azul_attachments" in existing_meta:
            ext_meta["conta_azul_attachments"] = existing_meta["conta_azul_attachments"]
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
            payment_method_id=entry_pm_id,
            competence_date=comp_date,
            due_date=due_date,
            original_amount=original_amount,
            balance_amount=0.0 if is_cancelled_parcela else original_amount,
            status="cancelled" if is_cancelled_parcela else "pending",
            recurrence_type="installment" if installment_tot > 1 else "single",
            recurrence_group_id=rec_group_id,
            installment_number=installment_num,
            installment_total=installment_tot,
            observations=obs,
            external_source="conta_azul",
            external_metadata_json=ext_meta,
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
        entry.payment_method_id = entry_pm_id or entry.payment_method_id
        entry.competence_date = comp_date
        entry.due_date = due_date
        entry.original_amount = original_amount
        entry.recurrence_type = "installment" if installment_tot > 1 else entry.recurrence_type
        entry.recurrence_group_id = rec_group_id or entry.recurrence_group_id
        entry.installment_number = installment_num
        entry.installment_total = installment_tot
        entry.observations = obs or entry.observations
        entry.external_source = "conta_azul"
        entry.external_metadata_json = ext_meta
        if is_cancelled_parcela:
            entry.status = "cancelled"
        elif entry.status == "cancelled":
            entry.status = "pending"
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

    # 5. Baixas (FinancasSettlement) — embutidas ou via endpoint dedicado /parcelas/{id}/baixa
    raw_baixas = detail.get("baixas")
    if (
        not detail.get("_baixas_prefetched")
        and (not isinstance(raw_baixas, list) or len(raw_baixas) == 0)
        and (
            ca_status in ("QUITADO", "PAGO", "RECEBIDO", "RECEBIDO_PARCIAL", "ACQUITTED", "PARTIAL")
            or float(detail.get("valor_pago") or 0.0) > 0.0
        )
    ):
        raw_baixas = await client.list_parcela_baixas(ext_id)
    if not isinstance(raw_baixas, list):
        raw_baixas = []

    for idx, b_item in enumerate(raw_baixas):
        if not isinstance(b_item, dict):
            continue
        b_ext_id = str(b_item.get("id") or f"{ext_id}:b:{idx}").strip()
        b_hash = _payload_hash(b_item)
        b_link = await _find_external_link(session, ws_id, conn_id, "settlement", b_ext_id)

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
        fee = max(
            0.0,
            round(
                float(b_comp.get("taxa") or b_item.get("taxa") or b_item.get("valor_taxa") or 0.0),
                2,
            ),
        )
        raw_net = b_comp.get("valor_liquido") or b_item.get("valor_liquido")
        if raw_net is not None:
            net = round(float(raw_net), 2)
        elif entry_type == "receivable":
            net = round(max(0.0, principal + interest - discount - fee), 2)
        else:
            net = round(max(0.0, principal + interest + fee - discount), 2)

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
        b_date = (
            normalize_conta_azul_date(b_item.get("data_pagamento"))
            or due_date
        )

        if b_link is not None:
            if conflict_mode == "upsert_imported" and b_link.external_hash != b_hash:
                existing_s = await session.scalar(
                    select(FinancasSettlement).where(
                        FinancasSettlement.id == b_link.local_id,
                        FinancasSettlement.workspace_id == ws_id,
                    )
                )
                if existing_s is not None:
                    existing_s.account_id = b_acc_id
                    existing_s.payment_method_id = pm_id
                    existing_s.settlement_date = b_date
                    existing_s.principal_amount = principal
                    existing_s.interest_amount = interest
                    existing_s.discount_amount = discount
                    existing_s.fee_amount = fee
                    existing_s.net_amount = net
                    await _upsert_external_link(
                        session,
                        workspace_id=ws_id,
                        connection_id=conn_id,
                        entity_type="settlement",
                        external_id=b_ext_id,
                        local_id=existing_s.id,
                        ext_hash=b_hash,
                    )
            continue

        settlement = FinancasSettlement(
            workspace_id=ws_id,
            entry_id=entry.id,
            account_id=b_acc_id,
            payment_method_id=pm_id,
            settlement_date=b_date,
            principal_amount=principal,
            interest_amount=interest,
            discount_amount=discount,
            fee_amount=fee,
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
            ext_hash=b_hash,
        )
        session.add(
            ToolboxErpImportItem(
                workspace_id=ws_id,
                job_id=job.id,
                entity_type="settlement",
                external_id=b_ext_id[:160],
                display_label=f"Baixa {description}"[:255],
                local_id=settlement.id,
                status="created",
            )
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
    detail_with_baixas = {**detail, "baixas": raw_baixas}
    if extract_conta_azul_attachments_from_detail(detail_with_baixas, ext_id):
        try:
            async with session.begin_nested():
                await sync_entry_conta_azul_attachments(
                    session,
                    workspace_id=ws_id,
                    connection_id=conn_id,
                    entry=entry,
                    detail=detail_with_baixas,
                    fin_models=fin_models,
                    user_id=job.created_by_id,
                    transport=client.transport,
                )
        except Exception as att_exc:
            logger.warning(
                f"[ToolBox ContaAzul] Falha não-fatal ao catalogar anexos da parcela {ext_id}: {att_exc}"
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


async def _resolve_account_for_transfer(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    ext_id: str,
    name: str,
    fin_models: Any,
) -> Any | None:
    FinancasAccount = fin_models.FinancasAccount
    if ext_id:
        lk = await _find_external_link(session, workspace_id, connection_id, "account", ext_id)
        if lk is not None:
            acc = await session.scalar(
                select(FinancasAccount).where(
                    FinancasAccount.id == lk.local_id,
                    FinancasAccount.workspace_id == workspace_id,
                )
            )
            if acc is not None:
                return acc
    norm_name = _normalize_name(name)
    if not norm_name:
        return None
    candidates = (
        await session.scalars(
            select(FinancasAccount).where(FinancasAccount.workspace_id == workspace_id)
        )
    ).all()
    for acc in candidates:
        if _normalize_name(acc.name) == norm_name:
            return acc
    return None


async def _import_financial_transfer(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    item: dict[str, Any],
    conflict_mode: str,
    fin_models: Any,
) -> None:
    FinancasEntry = fin_models.FinancasEntry
    FinancasSettlement = fin_models.FinancasSettlement

    ext_id = str(item.get("id") or "").strip()
    if not ext_id:
        raise ValueError("Transferência sem ID externo.")

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None
    ext_hash = _payload_hash(item)

    raw_origem = item.get("origem")
    origem: dict[str, Any] = raw_origem if isinstance(raw_origem, dict) else {}
    raw_destino = item.get("destino")
    destino: dict[str, Any] = raw_destino if isinstance(raw_destino, dict) else {}
    raw_orig_acc = origem.get("conta_financeira")
    orig_acc_raw: dict[str, Any] = raw_orig_acc if isinstance(raw_orig_acc, dict) else {}
    raw_dest_acc = destino.get("conta_financeira")
    dest_acc_raw: dict[str, Any] = raw_dest_acc if isinstance(raw_dest_acc, dict) else {}
    orig_acc_ext = str(orig_acc_raw.get("id") or "").strip()
    orig_acc_name = str(orig_acc_raw.get("nome") or "").strip()
    dest_acc_ext = str(dest_acc_raw.get("id") or "").strip()
    dest_acc_name = str(dest_acc_raw.get("nome") or "").strip()

    raw_orig_comp = origem.get("composicao_valor")
    orig_comp: dict[str, Any] = raw_orig_comp if isinstance(raw_orig_comp, dict) else {}
    raw_dest_comp = destino.get("composicao_valor")
    dest_comp: dict[str, Any] = raw_dest_comp if isinstance(raw_dest_comp, dict) else {}
    out_amt = round(
        float(
            orig_comp.get("valor_liquido")
            or orig_comp.get("valor_bruto")
            or item.get("valor")
            or 0.0
        ),
        2,
    )
    in_amt = round(
        float(
            dest_comp.get("valor_liquido")
            or dest_comp.get("valor_bruto")
            or item.get("valor")
            or out_amt
        ),
        2,
    )
    base_desc = str(item.get("descricao") or "Transferência entre contas").strip()
    out_date = (
        normalize_conta_azul_date(origem.get("data") or item.get("data"))
        or datetime.now(UTC).date().isoformat()
    )
    in_date = normalize_conta_azul_date(destino.get("data") or item.get("data")) or out_date

    if out_amt <= 0 or in_amt <= 0:
        _record_item(
            session,
            job=job,
            entity_type="transfer",
            external_id=ext_id,
            display_label=base_desc[:255],
            local_id=None,
            status="skipped",
            error_message="Transferência com valor zerado ignorada.",
        )
        return

    from_acc = await _resolve_account_for_transfer(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        ext_id=orig_acc_ext,
        name=orig_acc_name,
        fin_models=fin_models,
    )
    to_acc = await _resolve_account_for_transfer(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        ext_id=dest_acc_ext,
        name=dest_acc_name,
        fin_models=fin_models,
    )
    if from_acc is None or to_acc is None:
        _record_item(
            session,
            job=job,
            entity_type="transfer",
            external_id=ext_id,
            display_label=base_desc[:255],
            local_id=None,
            status="skipped",
            error_message="Conta de origem ou destino não encontrada no Finanças.",
        )
        return
    if from_acc.id == to_acc.id:
        _record_item(
            session,
            job=job,
            entity_type="transfer",
            external_id=ext_id,
            display_label=base_desc[:255],
            local_id=None,
            status="skipped",
            error_message="Conta de origem e destino idênticas após mapeamento.",
        )
        return

    existing_link = await _find_external_link(session, ws_id, conn_id, "transfer", ext_id)
    if existing_link is not None:
        if conflict_mode == "create_only" or existing_link.external_hash == ext_hash:
            _record_item(
                session,
                job=job,
                entity_type="transfer",
                external_id=ext_id,
                display_label=base_desc[:255],
                local_id=existing_link.local_id,
                status="skipped",
            )
            return

        out_entry = await session.scalar(
            select(FinancasEntry).where(
                FinancasEntry.id == existing_link.local_id,
                FinancasEntry.workspace_id == ws_id,
            )
        )
        in_link = await _find_external_link(session, ws_id, conn_id, "transfer_in", ext_id)
        in_entry = (
            await session.scalar(
                select(FinancasEntry).where(
                    FinancasEntry.id == in_link.local_id,
                    FinancasEntry.workspace_id == ws_id,
                )
            )
            if in_link is not None
            else None
        )
        if out_entry is not None and in_entry is not None:
            desc_out = f"{base_desc} (Para: {to_acc.name})"[:220]
            desc_in = f"{base_desc} (De: {from_acc.name})"[:220]
            out_entry.description = desc_out
            out_entry.party_name = f"Para: {to_acc.name}"[:160]
            out_entry.account_id = from_acc.id
            out_entry.competence_date = out_date
            out_entry.due_date = out_date
            out_entry.original_amount = out_amt
            out_entry.paid_amount = out_amt
            out_entry.balance_amount = 0.0
            out_entry.status = "paid"
            out_entry.last_settlement_date = out_date
            out_entry.external_metadata_json = {
                "conta_azul_transfer_id": ext_id,
                "direction": "out",
                "origem_account_ext_id": orig_acc_ext,
                "destino_account_ext_id": dest_acc_ext,
            }
            in_entry.description = desc_in
            in_entry.party_name = f"De: {from_acc.name}"[:160]
            in_entry.account_id = to_acc.id
            in_entry.competence_date = in_date
            in_entry.due_date = in_date
            in_entry.original_amount = in_amt
            in_entry.paid_amount = in_amt
            in_entry.balance_amount = 0.0
            in_entry.status = "paid"
            in_entry.last_settlement_date = in_date
            in_entry.external_metadata_json = {
                "conta_azul_transfer_id": ext_id,
                "direction": "in",
                "origem_account_ext_id": orig_acc_ext,
                "destino_account_ext_id": dest_acc_ext,
            }

            out_s_link = await _find_external_link(session, ws_id, conn_id, "settlement", f"{ext_id}:out")
            in_s_link = await _find_external_link(session, ws_id, conn_id, "settlement", f"{ext_id}:in")
            if out_s_link is not None:
                out_s = await session.scalar(
                    select(FinancasSettlement).where(
                        FinancasSettlement.id == out_s_link.local_id,
                        FinancasSettlement.workspace_id == ws_id,
                    )
                )
                if out_s is not None:
                    out_s.account_id = from_acc.id
                    out_s.settlement_date = out_date
                    out_s.principal_amount = out_amt
                    out_s.net_amount = out_amt
                    await _upsert_external_link(
                        session,
                        workspace_id=ws_id,
                        connection_id=conn_id,
                        entity_type="settlement",
                        external_id=f"{ext_id}:out",
                        local_id=out_s.id,
                        ext_hash=ext_hash,
                    )
            if in_s_link is not None:
                in_s = await session.scalar(
                    select(FinancasSettlement).where(
                        FinancasSettlement.id == in_s_link.local_id,
                        FinancasSettlement.workspace_id == ws_id,
                    )
                )
                if in_s is not None:
                    in_s.account_id = to_acc.id
                    in_s.settlement_date = in_date
                    in_s.principal_amount = in_amt
                    in_s.net_amount = in_amt
                    await _upsert_external_link(
                        session,
                        workspace_id=ws_id,
                        connection_id=conn_id,
                        entity_type="settlement",
                        external_id=f"{ext_id}:in",
                        local_id=in_s.id,
                        ext_hash=ext_hash,
                    )

            await session.flush()
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="transfer",
                external_id=ext_id,
                local_id=out_entry.id,
                ext_hash=ext_hash,
            )
            await _upsert_external_link(
                session,
                workspace_id=ws_id,
                connection_id=conn_id,
                entity_type="transfer_in",
                external_id=ext_id,
                local_id=in_entry.id,
                ext_hash=ext_hash,
            )
            _record_item(
                session,
                job=job,
                entity_type="transfer",
                external_id=ext_id,
                display_label=base_desc[:255],
                local_id=out_entry.id,
                status="updated",
            )
            return

    group_code = f"CA-TRF-{ext_id.replace('-', '')[:10].upper()}"
    desc_out = f"{base_desc} (Para: {to_acc.name})"[:220]
    desc_in = f"{base_desc} (De: {from_acc.name})"[:220]
    obs_text = f"Transferência importada do Conta Azul (ID {ext_id})."

    out_entry = FinancasEntry(
        workspace_id=ws_id,
        code=f"{group_code}-S",
        entry_type="transfer_out",
        description=desc_out,
        document_number=group_code,
        party_name=f"Para: {to_acc.name}"[:160],
        account_id=from_acc.id,
        competence_date=out_date,
        due_date=out_date,
        original_amount=out_amt,
        paid_amount=out_amt,
        balance_amount=0.0,
        status="paid",
        last_settlement_date=out_date,
        recurrence_type="single",
        recurrence_group_id=group_code,
        external_source="conta_azul",
        external_metadata_json={
            "conta_azul_transfer_id": ext_id,
            "direction": "out",
            "origem_account_ext_id": orig_acc_ext,
            "destino_account_ext_id": dest_acc_ext,
        },
    )
    in_entry = FinancasEntry(
        workspace_id=ws_id,
        code=f"{group_code}-E",
        entry_type="transfer_in",
        description=desc_in,
        document_number=group_code,
        party_name=f"De: {from_acc.name}"[:160],
        account_id=to_acc.id,
        competence_date=in_date,
        due_date=in_date,
        original_amount=in_amt,
        paid_amount=in_amt,
        balance_amount=0.0,
        status="paid",
        last_settlement_date=in_date,
        recurrence_type="single",
        recurrence_group_id=group_code,
        external_source="conta_azul",
        external_metadata_json={
            "conta_azul_transfer_id": ext_id,
            "direction": "in",
            "origem_account_ext_id": orig_acc_ext,
            "destino_account_ext_id": dest_acc_ext,
        },
    )
    session.add_all([out_entry, in_entry])
    await session.flush()

    out_settlement = FinancasSettlement(
        workspace_id=ws_id,
        entry_id=out_entry.id,
        account_id=from_acc.id,
        settlement_date=out_date,
        principal_amount=out_amt,
        net_amount=out_amt,
        document_ref=group_code,
        observations=obs_text,
    )
    in_settlement = FinancasSettlement(
        workspace_id=ws_id,
        entry_id=in_entry.id,
        account_id=to_acc.id,
        settlement_date=in_date,
        principal_amount=in_amt,
        net_amount=in_amt,
        document_ref=group_code,
        observations=obs_text,
    )
    session.add_all([out_settlement, in_settlement])
    await session.flush()

    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="transfer",
        external_id=ext_id,
        local_id=out_entry.id,
        ext_hash=ext_hash,
    )
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="transfer_in",
        external_id=ext_id,
        local_id=in_entry.id,
        ext_hash=ext_hash,
    )
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="settlement",
        external_id=f"{ext_id}:out",
        local_id=out_settlement.id,
        ext_hash=ext_hash,
    )
    await _upsert_external_link(
        session,
        workspace_id=ws_id,
        connection_id=conn_id,
        entity_type="settlement",
        external_id=f"{ext_id}:in",
        local_id=in_settlement.id,
        ext_hash=ext_hash,
    )

    _record_item(
        session,
        job=job,
        entity_type="transfer",
        external_id=ext_id,
        display_label=base_desc[:255],
        local_id=out_entry.id,
        status="created",
    )
    session.add_all(
        [
            ToolboxErpImportItem(
                workspace_id=ws_id,
                job_id=job.id,
                entity_type="transfer_in",
                external_id=ext_id[:160],
                display_label=desc_in[:255],
                local_id=in_entry.id,
                status="created",
            ),
            ToolboxErpImportItem(
                workspace_id=ws_id,
                job_id=job.id,
                entity_type="settlement",
                external_id=f"{ext_id}:out"[:160],
                display_label=f"Saída {base_desc}"[:255],
                local_id=out_settlement.id,
                status="created",
            ),
            ToolboxErpImportItem(
                workspace_id=ws_id,
                job_id=job.id,
                entity_type="settlement",
                external_id=f"{ext_id}:in"[:160],
                display_label=f"Entrada {base_desc}"[:255],
                local_id=in_settlement.id,
                status="created",
            ),
        ]
    )


async def _cleanup_unused_seed_catalogs(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    opts: dict[str, Any],
    fin_models: Any,
) -> None:
    """Remove cadastros padrão (seed) sem lançamentos após importar os reais do Conta Azul."""
    FinancasAccount = fin_models.FinancasAccount
    FinancasCategory = fin_models.FinancasCategory
    FinancasCostCenter = fin_models.FinancasCostCenter
    FinancasEntry = fin_models.FinancasEntry
    FinancasEntryAllocation = fin_models.FinancasEntryAllocation
    FinancasSettlement = fin_models.FinancasSettlement

    ws_id = job.workspace_id
    conn_id = job.connection_id
    assert conn_id is not None

    async def _linked_ids(entity_type: str) -> set[uuid.UUID]:
        rows = (
            await session.scalars(
                select(ToolboxErpExternalLink.local_id).where(
                    ToolboxErpExternalLink.workspace_id == ws_id,
                    ToolboxErpExternalLink.connection_id == conn_id,
                    ToolboxErpExternalLink.entity_type == entity_type,
                )
            )
        ).all()
        return {uuid.UUID(str(rid)) for rid in rows}

    removed_accounts = 0
    if opts.get("import_accounts", True):
        linked_acc = await _linked_ids("account")
        if linked_acc:
            used_acc = {
                *(
                    await session.scalars(
                        select(FinancasEntry.account_id).where(
                            FinancasEntry.workspace_id == ws_id,
                            FinancasEntry.account_id.is_not(None),
                        )
                    )
                ).all(),
                *(
                    await session.scalars(
                        select(FinancasSettlement.account_id).where(
                            FinancasSettlement.workspace_id == ws_id,
                        )
                    )
                ).all(),
            }
            accs = list(
                (
                    await session.scalars(
                        select(FinancasAccount).where(FinancasAccount.workspace_id == ws_id)
                    )
                ).all()
            )
            for acc in accs:
                if acc.id not in linked_acc and acc.id not in used_acc:
                    await session.delete(acc)
                    removed_accounts += 1

    removed_categories = 0
    if opts.get("import_categories", True):
        linked_cats = await _linked_ids("category")
        if linked_cats:
            used_cats = {
                *(
                    await session.scalars(
                        select(FinancasEntry.category_id).where(
                            FinancasEntry.workspace_id == ws_id,
                            FinancasEntry.category_id.is_not(None),
                        )
                    )
                ).all(),
                *(
                    await session.scalars(
                        select(FinancasEntryAllocation.category_id).where(
                            FinancasEntryAllocation.workspace_id == ws_id,
                            FinancasEntryAllocation.category_id.is_not(None),
                        )
                    )
                ).all(),
            }
            for _ in range(5):
                cats = list(
                    (
                        await session.scalars(
                            select(FinancasCategory).where(FinancasCategory.workspace_id == ws_id)
                        )
                    ).all()
                )
                parent_ids = {c.parent_id for c in cats if c.parent_id is not None}
                deleted_in_pass = 0
                for cat in cats:
                    if (
                        cat.id not in linked_cats
                        and cat.id not in used_cats
                        and cat.id not in parent_ids
                    ):
                        await session.delete(cat)
                        removed_categories += 1
                        deleted_in_pass += 1
                await session.flush()
                if deleted_in_pass == 0:
                    break

    removed_ccs = 0
    if opts.get("import_cost_centers", True):
        linked_ccs = await _linked_ids("cost_center")
        if linked_ccs:
            used_ccs = {
                *(
                    await session.scalars(
                        select(FinancasEntry.cost_center_id).where(
                            FinancasEntry.workspace_id == ws_id,
                            FinancasEntry.cost_center_id.is_not(None),
                        )
                    )
                ).all(),
                *(
                    await session.scalars(
                        select(FinancasEntryAllocation.cost_center_id).where(
                            FinancasEntryAllocation.workspace_id == ws_id,
                            FinancasEntryAllocation.cost_center_id.is_not(None),
                        )
                    )
                ).all(),
            }
            ccs = list(
                (
                    await session.scalars(
                        select(FinancasCostCenter).where(FinancasCostCenter.workspace_id == ws_id)
                    )
                ).all()
            )
            for cc in ccs:
                if cc.id not in linked_ccs and cc.id not in used_ccs:
                    await session.delete(cc)
                    removed_ccs += 1

    total_removed = removed_accounts + removed_categories + removed_ccs
    stats = dict(job.stats_by_entity_json or {})
    stats["seed_cleanup"] = {
        "created": 0,
        "updated": total_removed,
        "skipped": 0,
        "failed": 0,
    }
    job.stats_by_entity_json = stats


async def revert_conta_azul_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ToolboxContaAzulRevertResponse:
    """Reverte com segurança apenas registros criados por este job que não sofreram edição manual."""
    await ensure_conta_azul_enabled_and_capabilities(
        session,
        workspace_id,
        required_operations=("allow_revert",),
    )
    job = await _get_erp_job_or_404(session, workspace_id, job_id)
    if job.status in ("pending", "running", "paused"):
        raise AppException(
            message="Cancele ou aguarde o término da importação antes de revertê-la.",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_JOB_ACTIVE",
        )
    if job.status == "reverted":
        raise AppException(
            message="Esta importação já foi revertida anteriormente.",
            status_code=400,
            code="TOOLBOX_CONTA_AZUL_ALREADY_REVERTED",
        )

    pessoas_models = _load_slice_module("src.slices.pessoas.models", "Pessoas")
    fin_models = _load_slice_module("src.slices.financas.models", "Finanças")
    fin_service = _load_slice_module("src.slices.financas.service", "Finanças")
    FinancasAccount = fin_models.FinancasAccount
    FinancasCategory = fin_models.FinancasCategory
    FinancasCostCenter = fin_models.FinancasCostCenter
    FinancasEntry = fin_models.FinancasEntry
    FinancasEntryAllocation = fin_models.FinancasEntryAllocation
    FinancasParty = fin_models.FinancasParty
    FinancasSettlement = fin_models.FinancasSettlement
    PessoasPerson = pessoas_models.PessoasPerson

    created_items = list(
        (
            await session.scalars(
                select(ToolboxErpImportItem).where(
                    ToolboxErpImportItem.workspace_id == workspace_id,
                    ToolboxErpImportItem.job_id == job.id,
                    ToolboxErpImportItem.status == "created",
                    ToolboxErpImportItem.local_id.is_not(None),
                )
            )
        ).all()
    )

    by_type: dict[str, list[ToolboxErpImportItem]] = {}
    for it in created_items:
        by_type.setdefault(it.entity_type, []).append(it)

    created_settlement_ids = {
        uuid.UUID(str(it.local_id)) for it in by_type.get("settlement", []) if it.local_id
    }
    conn_id = job.connection_id
    edit_cutoff = (
        job.finished_at + timedelta(seconds=5) if job.finished_at is not None else None
    )

    reverted_counts: dict[str, int] = {}
    skipped_modified = 0
    warnings: list[str] = []

    async def _delete_ext_link(entity_type: str, local_id: uuid.UUID) -> None:
        if conn_id is None:
            return
        await session.execute(
            delete(ToolboxErpExternalLink).where(
                ToolboxErpExternalLink.workspace_id == workspace_id,
                ToolboxErpExternalLink.connection_id == conn_id,
                ToolboxErpExternalLink.entity_type == entity_type,
                ToolboxErpExternalLink.local_id == local_id,
            )
        )

    # 1. Títulos (payable / receivable / pares transfer_in + transfer) — checando edições/baixas manuais antes de deletar
    reverted_entry_ids: set[uuid.UUID] = set()
    protected_transfer_groups: set[str] = set()
    for e_type in ("receivable", "payable", "transfer_in", "transfer"):
        cnt = 0
        for it in by_type.get(e_type, []):
            assert it.local_id is not None
            eid = uuid.UUID(str(it.local_id))
            entry = await session.scalar(
                select(FinancasEntry).where(
                    FinancasEntry.id == eid,
                    FinancasEntry.workspace_id == workspace_id,
                )
            )
            if entry is None:
                await _delete_ext_link(e_type, eid)
                continue

            if e_type in ("transfer", "transfer_in") and entry.recurrence_group_id:
                if entry.recurrence_group_id in protected_transfer_groups:
                    skipped_modified += 1
                    continue
                peer = await session.scalar(
                    select(FinancasEntry).where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.recurrence_group_id == entry.recurrence_group_id,
                        FinancasEntry.id != entry.id,
                    )
                )
                if peer is not None:
                    peer_settlements = list(
                        (
                            await session.scalars(
                                select(FinancasSettlement).where(
                                    FinancasSettlement.workspace_id == workspace_id,
                                    FinancasSettlement.entry_id == peer.id,
                                )
                            )
                        ).all()
                    )
                    peer_modified = any(
                        s.id not in created_settlement_ids for s in peer_settlements
                    ) or bool(
                        edit_cutoff and peer.updated_at and peer.updated_at > edit_cutoff
                    )
                    if peer_modified:
                        protected_transfer_groups.add(entry.recurrence_group_id)
                        skipped_modified += 1
                        continue

            entry_settlements = list(
                (
                    await session.scalars(
                        select(FinancasSettlement).where(
                            FinancasSettlement.workspace_id == workspace_id,
                            FinancasSettlement.entry_id == eid,
                        )
                    )
                ).all()
            )
            has_manual_settlement = any(
                s.id not in created_settlement_ids for s in entry_settlements
            )
            was_edited_after = bool(
                edit_cutoff and entry.updated_at and entry.updated_at > edit_cutoff
            )
            if has_manual_settlement or was_edited_after:
                if e_type in ("transfer", "transfer_in") and entry.recurrence_group_id:
                    protected_transfer_groups.add(entry.recurrence_group_id)
                skipped_modified += 1
                continue

            for s in entry_settlements:
                await _delete_ext_link("settlement", s.id)
            await session.delete(entry)
            await _delete_ext_link(e_type, eid)
            reverted_entry_ids.add(eid)
            cnt += 1
        if cnt:
            reverted_counts[e_type] = cnt

    await session.flush()

    # 2. Baixas avulsas criadas por este job em títulos pré-existentes (modo upsert_imported)
    s_cnt = 0
    for it in by_type.get("settlement", []):
        assert it.local_id is not None
        sid = uuid.UUID(str(it.local_id))
        sett = await session.scalar(
            select(FinancasSettlement).where(
                FinancasSettlement.id == sid,
                FinancasSettlement.workspace_id == workspace_id,
            )
        )
        if sett is None:
            await _delete_ext_link("settlement", sid)
            continue
        if sett.entry_id in reverted_entry_ids:
            continue
        parent_entry = await session.scalar(
            select(FinancasEntry).where(
                FinancasEntry.id == sett.entry_id,
                FinancasEntry.workspace_id == workspace_id,
            )
        )
        await session.delete(sett)
        await session.flush()
        await _delete_ext_link("settlement", sid)
        if parent_entry is not None:
            await fin_service._recalculate_entry_totals(session, workspace_id, parent_entry)
        s_cnt += 1
    if s_cnt:
        reverted_counts["settlement"] = s_cnt

    # 3. Centros de custo sem uso
    cc_cnt = 0
    for it in by_type.get("cost_center", []):
        assert it.local_id is not None
        cc_id = uuid.UUID(str(it.local_id))
        in_use = await session.scalar(
            select(FinancasEntry.id).where(
                FinancasEntry.workspace_id == workspace_id,
                FinancasEntry.cost_center_id == cc_id,
            )
        ) or await session.scalar(
            select(FinancasEntryAllocation.id).where(
                FinancasEntryAllocation.workspace_id == workspace_id,
                FinancasEntryAllocation.cost_center_id == cc_id,
            )
        )
        if in_use:
            skipped_modified += 1
            continue
        cc = await session.scalar(
            select(FinancasCostCenter).where(
                FinancasCostCenter.id == cc_id,
                FinancasCostCenter.workspace_id == workspace_id,
            )
        )
        if cc is not None:
            await session.delete(cc)
            cc_cnt += 1
        await _delete_ext_link("cost_center", cc_id)
    if cc_cnt:
        reverted_counts["cost_center"] = cc_cnt

    # 4. Categorias (folha -> pai) sem uso
    cat_ids = [uuid.UUID(str(it.local_id)) for it in by_type.get("category", []) if it.local_id]
    cat_cnt = 0
    remaining_cats = set(cat_ids)
    for _ in range(5):
        if not remaining_cats:
            break
        deleted_pass = 0
        for cid in list(remaining_cats):
            has_child = await session.scalar(
                select(FinancasCategory.id).where(
                    FinancasCategory.workspace_id == workspace_id,
                    FinancasCategory.parent_id == cid,
                )
            )
            if has_child:
                continue
            in_use = await session.scalar(
                select(FinancasEntry.id).where(
                    FinancasEntry.workspace_id == workspace_id,
                    FinancasEntry.category_id == cid,
                )
            ) or await session.scalar(
                select(FinancasEntryAllocation.id).where(
                    FinancasEntryAllocation.workspace_id == workspace_id,
                    FinancasEntryAllocation.category_id == cid,
                )
            )
            if in_use:
                remaining_cats.remove(cid)
                skipped_modified += 1
                continue
            cat = await session.scalar(
                select(FinancasCategory).where(
                    FinancasCategory.id == cid,
                    FinancasCategory.workspace_id == workspace_id,
                )
            )
            if cat is not None:
                await session.delete(cat)
                cat_cnt += 1
                deleted_pass += 1
            await _delete_ext_link("category", cid)
            remaining_cats.remove(cid)
        await session.flush()
        if deleted_pass == 0:
            break
    if cat_cnt:
        reverted_counts["category"] = cat_cnt

    # 5. Contas sem uso
    acc_cnt = 0
    for it in by_type.get("account", []):
        assert it.local_id is not None
        aid = uuid.UUID(str(it.local_id))
        in_use = await session.scalar(
            select(FinancasEntry.id).where(
                FinancasEntry.workspace_id == workspace_id,
                FinancasEntry.account_id == aid,
            )
        ) or await session.scalar(
            select(FinancasSettlement.id).where(
                FinancasSettlement.workspace_id == workspace_id,
                FinancasSettlement.account_id == aid,
            )
        )
        if in_use:
            skipped_modified += 1
            continue
        acc = await session.scalar(
            select(FinancasAccount).where(
                FinancasAccount.id == aid,
                FinancasAccount.workspace_id == workspace_id,
            )
        )
        if acc is not None:
            await session.delete(acc)
            acc_cnt += 1
        await _delete_ext_link("account", aid)
    if acc_cnt:
        reverted_counts["account"] = acc_cnt

    # 6. Pessoas + FinancasParty sem uso
    pes_cnt = 0
    for it in by_type.get("person", []):
        assert it.local_id is not None
        pid = uuid.UUID(str(it.local_id))
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == pid,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if person is None:
            await _delete_ext_link("person", pid)
            continue
        party_id = person.financas_party_id
        if party_id:
            in_use = await session.scalar(
                select(FinancasEntry.id).where(
                    FinancasEntry.workspace_id == workspace_id,
                    FinancasEntry.party_id == party_id,
                )
            )
            if in_use:
                skipped_modified += 1
                continue
        await session.delete(person)
        await session.flush()
        if party_id:
            party = await session.scalar(
                select(FinancasParty).where(
                    FinancasParty.id == party_id,
                    FinancasParty.workspace_id == workspace_id,
                )
            )
            if party is not None:
                await session.delete(party)
        await _delete_ext_link("person", pid)
        pes_cnt += 1
    if pes_cnt:
        reverted_counts["person"] = pes_cnt

    if skipped_modified > 0:
        warnings.append(
            f"{skipped_modified} registro(s) foram preservados por possuírem alterações manuais ou vínculos posteriores."
        )

    total_reverted = sum(reverted_counts.values())
    stats = dict(job.stats_by_entity_json or {})
    stats["reverted"] = {
        "created": 0,
        "updated": total_reverted,
        "skipped": skipped_modified,
        "failed": 0,
    }
    job.stats_by_entity_json = stats
    job.status = "reverted"
    job.current_stage = None
    await session.commit()

    return ToolboxContaAzulRevertResponse(
        job_id=job.id,
        status=job.status,
        reverted_counts=reverted_counts,
        total_reverted=total_reverted,
        skipped_modified_count=skipped_modified,
        warnings=warnings,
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
    active_by_ext_id: dict[str, bool] = {}
    try:
        pg = 1
        while True:
            ca_items, ca_total = await client.list_contas_financeiras(page=pg, page_size=100)
            for ca_it in ca_items:
                ca_ext = str(ca_it.get("id") or "").strip()
                if ca_ext and "ativo" in ca_it:
                    active_by_ext_id[ca_ext] = bool(ca_it.get("ativo"))
            if not ca_items or pg * 100 >= ca_total or len(ca_items) < 100:
                break
            pg += 1
    except Exception:
        active_by_ext_id = {}

    links_by_local: dict[uuid.UUID, list[ToolboxErpExternalLink]] = {}
    for lk in links:
        links_by_local.setdefault(lk.local_id, []).append(lk)

    for local_id, group_links in links_by_local.items():
        acc = await session.scalar(
            select(FinancasAccount).where(
                FinancasAccount.id == local_id,
                FinancasAccount.workspace_id == ws_id,
            )
        )
        if acc is None:
            continue

        candidates: list[tuple[ToolboxErpExternalLink, float]] = []
        failed_links: list[tuple[ToolboxErpExternalLink, str]] = []
        for lk in group_links:
            try:
                ca_balance = await client.get_conta_saldo_atual(lk.external_id)
                candidates.append((lk, ca_balance))
            except Exception as exc:
                failed_links.append((lk, str(exc)[:500]))

        if not candidates:
            for lk, err_msg in failed_links:
                _record_item(
                    session,
                    job=job,
                    entity_type="balance_reconciliation",
                    external_id=lk.external_id,
                    display_label=acc.name,
                    local_id=acc.id,
                    status="failed",
                    error_message=err_msg,
                )
            continue

        if len(candidates) == 1:
            winner_lk, winner_balance = candidates[0]
            skipped_links: list[ToolboxErpExternalLink] = []
        else:
            def _candidate_rank(pair: tuple[ToolboxErpExternalLink, float]) -> tuple[int, float]:
                cand_lk, cand_bal = pair
                is_active = 1 if active_by_ext_id.get(cand_lk.external_id) is True else 0
                return (is_active, abs(float(cand_bal or 0.0)))

            ranked = sorted(candidates, key=_candidate_rank, reverse=True)
            winner_lk, winner_balance = ranked[0]
            skipped_links = [pair[0] for pair in ranked[1:]]

        snap = _snapshot_job_counters(job)
        try:
            async with session.begin_nested():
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
                inflows = sum(
                    float(amt or 0.0) for etype, amt in mov_rows if etype in ("receivable", "transfer_in")
                )
                outflows = sum(
                    float(amt or 0.0) for etype, amt in mov_rows if etype in ("payable", "transfer_out")
                )
                acc.initial_balance = round(winner_balance - (inflows - outflows), 2)
                _record_item(
                    session,
                    job=job,
                    entity_type="balance_reconciliation",
                    external_id=winner_lk.external_id,
                    display_label=acc.name,
                    local_id=acc.id,
                    status="updated",
                )
                await session.flush()
        except Exception as exc:
            _restore_job_counters(job, snap)
            _record_item(
                session,
                job=job,
                entity_type="balance_reconciliation",
                external_id=winner_lk.external_id,
                display_label=acc.name,
                local_id=acc.id,
                status="failed",
                error_message=str(exc)[:500],
            )

        for dup_lk in skipped_links:
            _record_item(
                session,
                job=job,
                entity_type="balance_reconciliation",
                external_id=dup_lk.external_id,
                display_label=acc.name,
                local_id=acc.id,
                status="skipped",
                error_message="Conta externa duplicada/inativa ignorada na conciliação.",
            )
        for fail_lk, err_msg in failed_links:
            _record_item(
                session,
                job=job,
                entity_type="balance_reconciliation",
                external_id=fail_lk.external_id,
                display_label=acc.name,
                local_id=acc.id,
                status="skipped" if candidates else "failed",
                error_message=err_msg,
            )


# ----------------------------------------------------------------------
# Execução em Lotes do Motor ARQ
# ----------------------------------------------------------------------


async def _execute_isolated_item(
    session: AsyncSession,
    *,
    job: ToolboxErpImportJob,
    entity_type: str,
    external_id: str,
    display_label: str | None,
    fn: Any,
) -> None:
    snap = _snapshot_job_counters(job)
    try:
        async with session.begin_nested():
            await fn()
            await session.flush()
    except Exception as exc:
        _restore_job_counters(job, snap)
        _record_item(
            session,
            job=job,
            entity_type=entity_type,
            external_id=external_id or "unknown",
            display_label=display_label or None,
            local_id=None,
            status="failed",
            error_message=str(exc),
        )


async def process_conta_azul_import_batch(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Processa 1 lote/etapa de um ToolboxErpImportJob e retorna `{continue, status}`."""
    if not await _try_acquire_job_lock(session, job_id):
        return {"continue": False, "status": "locked"}

    job = (
        await session.scalars(
            select(ToolboxErpImportJob).where(ToolboxErpImportJob.id == job_id)
        )
    ).first()
    if job is None:
        return {"continue": False, "status": "not_found"}
    if job.status in ("paused", "cancelled", "completed", "completed_with_errors", "failed", "reverted"):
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
        await session.rollback()
        failed_job = (
            await session.scalars(
                select(ToolboxErpImportJob).where(ToolboxErpImportJob.id == job_id)
            )
        ).first()
        if failed_job is not None:
            failed_job.status = "failed"
            failed_job.last_error = str(exc)[:500]
            failed_job.finished_at = datetime.now(UTC)
            failed_job.heartbeat_at = datetime.now(UTC)
            await session.commit()
        return {"continue": False, "status": "failed"}

    job.status = "running"
    job.heartbeat_at = datetime.now(UTC)
    opts = dict(job.options_json or {})
    conflict_mode = str(opts.get("conflict_mode") or "create_only")
    cursor = dict(job.cursor_json or {})
    stages: list[str] = list(cursor.get("stages") or _build_stage_list(opts))
    stage_idx = int(cursor.get("stage_index") or 0)
    page = int(cursor.get("page") or 1)
    window_idx = int(cursor.get("window_index") or 0)
    offset = int(cursor.get("offset") or 0)

    if stage_idx >= len(stages):
        await client.aclose()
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
        async with client:
            await client.ensure_fresh_token()

            if stage == "pessoas":
                items, total = await client.list_pessoas(page=page, page_size=page_size)
                raw_count = len(items)
                if page == 1 and total > 0:
                    job.total_discovered = int(job.total_discovered or 0) + total
                for item in _dedupe_items_by_external_id(items, keys=("id",)):
                    await _execute_isolated_item(
                        session,
                        job=job,
                        entity_type="person",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("nome") or ""),
                        fn=lambda it=item: _import_pessoa_item(
                            session,
                            job=job,
                            item=it,
                            conflict_mode=conflict_mode,
                            pessoas_models=pessoas_models,
                            fin_models=fin_models,
                        ),
                    )
                if not items or page * page_size >= total or raw_count < page_size:
                    advance_stage = True
                else:
                    page += 1

            elif stage == "accounts":
                items, total = await client.list_contas_financeiras(page=page, page_size=page_size)
                raw_count = len(items)
                if page == 1 and total > 0:
                    job.total_discovered = int(job.total_discovered or 0) + total
                for item in _dedupe_items_by_external_id(items, keys=("id",)):
                    await _execute_isolated_item(
                        session,
                        job=job,
                        entity_type="account",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("nome") or item.get("descricao") or ""),
                        fn=lambda it=item: _import_account_item(
                            session,
                            job=job,
                            item=it,
                            conflict_mode=conflict_mode,
                            fin_models=fin_models,
                        ),
                    )
                if not items or page * page_size >= total or raw_count < page_size:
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
                raw_count = len(items)
                if page == 1 and total > 0:
                    job.total_discovered = int(job.total_discovered or 0) + total
                for item in _dedupe_items_by_external_id(items, keys=("id",)):
                    await _execute_isolated_item(
                        session,
                        job=job,
                        entity_type="cost_center",
                        external_id=str(item.get("id") or "unknown"),
                        display_label=str(item.get("nome") or item.get("descricao") or ""),
                        fn=lambda it=item: _import_cost_center_item(
                            session,
                            job=job,
                            item=it,
                            conflict_mode=conflict_mode,
                            fin_models=fin_models,
                        ),
                    )
                if not items or page * 100 >= total or raw_count < 100:
                    advance_stage = True
                else:
                    page += 1

            elif stage == "cleanup_seed_catalogs":
                await _cleanup_unused_seed_catalogs(
                    session,
                    job=job,
                    opts=opts,
                    fin_models=fin_models,
                )
                advance_stage = True

            elif stage in ("payables", "receivables"):
                is_pay = stage == "payables"
                parcelas_page_size = 20
                windows = split_conta_azul_date_windows(date_from, date_to)
                items = []
                total = 0
                while window_idx < len(windows):
                    w_from, w_to = windows[window_idx]
                    if is_pay:
                        items, total = await client.list_contas_a_pagar(
                            date_from=w_from,
                            date_to=w_to,
                            status_filter=status_filter,
                            page=page,
                            page_size=parcelas_page_size,
                        )
                    else:
                        items, total = await client.list_contas_a_receber(
                            date_from=w_from,
                            date_to=w_to,
                            status_filter=status_filter,
                            page=page,
                            page_size=parcelas_page_size,
                        )
                    if page == 1 and total > 0:
                        job.total_discovered = int(job.total_discovered or 0) + total
                    if items:
                        break
                    window_idx += 1
                    page = 1

                if window_idx >= len(windows):
                    advance_stage = True
                else:
                    raw_count = len(items)
                    deduped_items = _dedupe_items_by_external_id(items, keys=("id", "id_parcela"))
                    entity_type = "payable" if is_pay else "receivable"
                    existing_links_map: dict[str, uuid.UUID] = {}
                    if conflict_mode == "create_only":
                        page_ext_ids = [
                            str(it.get("id") or it.get("id_parcela") or "").strip()
                            for it in deduped_items
                        ]
                        page_ext_ids = [pid for pid in page_ext_ids if pid]
                        if page_ext_ids:
                            existing_rows = (
                                await session.execute(
                                    select(
                                        ToolboxErpExternalLink.external_id,
                                        ToolboxErpExternalLink.local_id,
                                    ).where(
                                        ToolboxErpExternalLink.workspace_id == job.workspace_id,
                                        ToolboxErpExternalLink.connection_id == conn.id,
                                        ToolboxErpExternalLink.entity_type == entity_type,
                                        ToolboxErpExternalLink.external_id.in_(page_ext_ids),
                                    )
                                )
                            ).all()
                            existing_links_map = {str(r[0]): r[1] for r in existing_rows}

                    for idx, item in enumerate(deduped_items, start=1):
                        ext_id = str(item.get("id") or item.get("id_parcela") or "").strip()
                        if conflict_mode == "create_only" and ext_id and ext_id in existing_links_map:
                            _record_item(
                                session,
                                job=job,
                                entity_type=entity_type,
                                external_id=ext_id,
                                display_label=str(item.get("descricao") or ""),
                                local_id=existing_links_map[ext_id],
                                status="skipped",
                            )
                            if idx % 5 == 0:
                                job.heartbeat_at = datetime.now(UTC)
                            continue

                        prefetched: dict[str, Any] | None = None
                        try:
                            prefetched = await _fetch_parcela_detail_for_item(client, item)
                        except Exception as exc:
                            _record_item(
                                session,
                                job=job,
                                entity_type=entity_type,
                                external_id=ext_id or "unknown",
                                display_label=str(item.get("descricao") or ""),
                                local_id=None,
                                status="failed",
                                error_message=str(exc),
                            )
                            if idx % 5 == 0:
                                job.heartbeat_at = datetime.now(UTC)
                            continue

                        await _execute_isolated_item(
                            session,
                            job=job,
                            entity_type=entity_type,
                            external_id=ext_id or "unknown",
                            display_label=str(item.get("descricao") or ""),
                            fn=lambda it=item, pf=prefetched: _import_financial_parcela(
                                session,
                                job=job,
                                client=client,
                                summary_item=it,
                                entry_type=entity_type,
                                conflict_mode=conflict_mode,
                                pessoas_models=pessoas_models,
                                fin_models=fin_models,
                                fin_service=fin_service,
                                prefetched_detail=pf,
                            ),
                        )
                        if idx % 5 == 0:
                            job.heartbeat_at = datetime.now(UTC)
                    if not items or page * parcelas_page_size >= total or raw_count < parcelas_page_size:
                        if window_idx + 1 < len(windows):
                            window_idx += 1
                            page = 1
                        else:
                            advance_stage = True
                    else:
                        page += 1

            elif stage == "transfers":
                transfers_page_size = 100
                windows = split_conta_azul_date_windows(date_from, date_to)
                items = []
                total = 0
                while window_idx < len(windows):
                    w_from, w_to = windows[window_idx]
                    items, total = await client.list_transferencias(
                        date_from=w_from,
                        date_to=w_to,
                        page=page,
                        page_size=transfers_page_size,
                    )
                    if page == 1 and total > 0:
                        job.total_discovered = int(job.total_discovered or 0) + total
                    if items:
                        break
                    window_idx += 1
                    page = 1

                if window_idx >= len(windows):
                    advance_stage = True
                else:
                    raw_count = len(items)
                    deduped_items = _dedupe_items_by_external_id(items, keys=("id",))
                    existing_transfer_links_map: dict[str, uuid.UUID] = {}
                    if conflict_mode == "create_only":
                        page_ext_ids = [str(it.get("id") or "").strip() for it in deduped_items]
                        page_ext_ids = [tid for tid in page_ext_ids if tid]
                        if page_ext_ids:
                            existing_rows = (
                                await session.execute(
                                    select(
                                        ToolboxErpExternalLink.external_id,
                                        ToolboxErpExternalLink.local_id,
                                    ).where(
                                        ToolboxErpExternalLink.workspace_id == job.workspace_id,
                                        ToolboxErpExternalLink.connection_id == conn.id,
                                        ToolboxErpExternalLink.entity_type == "transfer",
                                        ToolboxErpExternalLink.external_id.in_(page_ext_ids),
                                    )
                                )
                            ).all()
                            existing_transfer_links_map = {str(r[0]): r[1] for r in existing_rows}

                    for idx, item in enumerate(deduped_items, start=1):
                        ext_id = str(item.get("id") or "").strip()
                        if conflict_mode == "create_only" and ext_id and ext_id in existing_transfer_links_map:
                            _record_item(
                                session,
                                job=job,
                                entity_type="transfer",
                                external_id=ext_id,
                                display_label=str(item.get("descricao") or "Transferência entre contas")[:255],
                                local_id=existing_transfer_links_map[ext_id],
                                status="skipped",
                            )
                            if idx % 10 == 0:
                                job.heartbeat_at = datetime.now(UTC)
                            continue

                        await _execute_isolated_item(
                            session,
                            job=job,
                            entity_type="transfer",
                            external_id=ext_id or "unknown",
                            display_label=str(item.get("descricao") or "Transferência entre contas")[:255],
                            fn=lambda it=item: _import_financial_transfer(
                                session,
                                job=job,
                                item=it,
                                conflict_mode=conflict_mode,
                                fin_models=fin_models,
                            ),
                        )
                        if idx % 10 == 0:
                            job.heartbeat_at = datetime.now(UTC)
                    if not items or page * transfers_page_size >= total or raw_count < transfers_page_size:
                        if window_idx + 1 < len(windows):
                            window_idx += 1
                            page = 1
                        else:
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

            elif stage == "sync_attachments":
                FinancasEntry = fin_models.FinancasEntry
                batch_limit = 25
                base_stmt = select(FinancasEntry).where(
                    FinancasEntry.workspace_id == job.workspace_id,
                    FinancasEntry.external_source == "conta_azul",
                )
                opt_from = str(opts.get("date_from") or "").strip()
                opt_to = str(opts.get("date_to") or "").strip()
                if opt_from:
                    base_stmt = base_stmt.where(FinancasEntry.due_date >= opt_from)
                if opt_to:
                    base_stmt = base_stmt.where(FinancasEntry.due_date <= opt_to)

                if offset == 0:
                    total_entries = int(
                        (
                            await session.scalar(
                                select(func.count()).select_from(base_stmt.subquery())
                            )
                        )
                        or 0
                    )
                    job.total_discovered = total_entries

                batch_entries = list(
                    (
                        await session.scalars(
                            base_stmt.order_by(
                                FinancasEntry.due_date.desc(), FinancasEntry.id.asc()
                            )
                            .offset(offset)
                            .limit(batch_limit)
                        )
                    ).all()
                )
                if not batch_entries:
                    advance_stage = True
                else:
                    for idx, entry in enumerate(batch_entries, start=1):
                        ext_meta = dict(entry.external_metadata_json or {})
                        parcela_id = str(ext_meta.get("conta_azul_parcela_id") or "").strip()
                        if not parcela_id:
                            _record_item(
                                session,
                                job=job,
                                entity_type="attachment",
                                external_id=str(entry.id),
                                display_label=entry.description,
                                local_id=entry.id,
                                status="skipped",
                                error_message="Lançamento sem conta_azul_parcela_id.",
                            )
                            continue
                        try:
                            prefetched_detail = await _fetch_parcela_detail_for_item(
                                client,
                                {
                                    "id": parcela_id,
                                    "status": ext_meta.get("conta_azul_status"),
                                },
                            )
                        except AppException as exc:
                            if exc.status_code == 404:
                                _record_item(
                                    session,
                                    job=job,
                                    entity_type="attachment",
                                    external_id=parcela_id,
                                    display_label=entry.description,
                                    local_id=entry.id,
                                    status="skipped",
                                    error_message="Parcela não localizada no Conta Azul (404).",
                                )
                            else:
                                _record_item(
                                    session,
                                    job=job,
                                    entity_type="attachment",
                                    external_id=parcela_id,
                                    display_label=entry.description,
                                    local_id=entry.id,
                                    status="failed",
                                    error_message=exc.message,
                                )
                            continue
                        except Exception as exc:
                            _record_item(
                                session,
                                job=job,
                                entity_type="attachment",
                                external_id=parcela_id,
                                display_label=entry.description,
                                local_id=entry.id,
                                status="failed",
                                error_message=str(exc),
                            )
                            continue

                        async def _sync_one(
                            e_row: Any = entry,
                            p_detail: dict[str, Any] = prefetched_detail,
                            p_id: str = parcela_id,
                        ) -> None:
                            att_stats = await sync_entry_conta_azul_attachments(
                                session,
                                workspace_id=job.workspace_id,
                                connection_id=conn.id,
                                entry=e_row,
                                detail=p_detail,
                                fin_models=fin_models,
                                user_id=job.created_by_id,
                                transport=client.transport,
                            )
                            _record_item(
                                session,
                                job=job,
                                entity_type="attachment",
                                external_id=p_id,
                                display_label=e_row.description,
                                local_id=e_row.id,
                                status="created" if att_stats["discovered"] > 0 else "skipped",
                            )

                        await _execute_isolated_item(
                            session,
                            job=job,
                            entity_type="attachment",
                            external_id=parcela_id,
                            display_label=entry.description,
                            fn=_sync_one,
                        )
                        if idx % 5 == 0:
                            job.heartbeat_at = datetime.now(UTC)

                    offset += len(batch_entries)
                    if (
                        len(batch_entries) < batch_limit
                        or (
                            int(job.total_discovered or 0) > 0
                            and offset >= int(job.total_discovered or 0)
                        )
                    ):
                        advance_stage = True
                    else:
                        page = (offset // batch_limit) + 1

            else:
                advance_stage = True

    except Exception as exc:
        await session.rollback()
        failed_job = (
            await session.scalars(
                select(ToolboxErpImportJob).where(ToolboxErpImportJob.id == job_id)
            )
        ).first()
        if failed_job is not None:
            failed_job.status = "failed"
            failed_job.last_error = str(exc)[:500]
            failed_job.finished_at = datetime.now(UTC)
            failed_job.heartbeat_at = datetime.now(UTC)
            await session.commit()
        return {"continue": False, "status": "failed"}

    if advance_stage:
        stage_idx += 1
        page = 1
        window_idx = 0
        offset = 0

    job.cursor_json = {
        "stages": stages,
        "stage_index": stage_idx,
        "page": page,
        "window_index": window_idx,
        "offset": offset,
    }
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
    """Recupera jobs Conta Azul `running` com heartbeat parado há mais de 5 minutos."""
    cutoff = datetime.now(UTC) - timedelta(minutes=5)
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


async def create_conta_azul_attachments_sync_job(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ToolboxContaAzulAttachmentsSyncRequest,
    *,
    enqueue: bool = True,
) -> ToolboxErpImportJobRead:
    """Cria e enfileira job em lotes para catalogar anexos dos lançamentos já importados."""
    opts: dict[str, Any] = {
        "import_pessoas": False,
        "import_accounts": False,
        "import_categories": False,
        "import_cost_centers": False,
        "import_payables": False,
        "import_receivables": False,
        "import_transfers": False,
        "reconcile_balances": False,
        "period_mode": "custom" if (payload.date_from or payload.date_to) else "all",
        "date_from": payload.date_from,
        "date_to": payload.date_to,
        "sync_mode": "attachments_only",
    }
    await ensure_conta_azul_enabled_and_capabilities(
        session,
        workspace_id,
        required_operations=("allow_import",),
        options=opts,
    )
    conn = await _get_erp_connection_or_404(session, workspace_id, payload.connection_id)
    job = ToolboxErpImportJob(
        workspace_id=workspace_id,
        connection_id=conn.id,
        created_by_id=user_id,
        provider="conta_azul",
        status="pending",
        options_json=opts,
        cursor_json={
            "stages": ["sync_attachments"],
            "stage_index": 0,
            "page": 1,
            "window_index": 0,
            "offset": 0,
        },
        stats_by_entity_json={},
        current_stage="sync_attachments",
        heartbeat_at=datetime.now(UTC),
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    if enqueue:
        await _enqueue_conta_azul_batch(job.id)
    return _serialize_erp_job(job, connection_name=conn.name)
