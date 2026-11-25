from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.ai_providers.crypto import (
    decrypt_api_key,
    encrypt_api_key,
    extract_last4,
    mask_api_key,
)
from src.slices.ai_providers.drivers import DriverContext, get_driver
from src.slices.ai_providers.gateway import ensure_legacy_workspace_config_migrated
from src.slices.ai_providers.models import (
    AiCapabilityRoute,
    AiProviderConnection,
    AiProviderModel,
    AiUsageLog,
)
from src.slices.ai_providers.schemas import (
    ALL_AI_CAPABILITIES,
    ROUTABLE_AI_CAPABILITIES,
    AiCapabilityLiteral,
    AiCapabilityRouteResponse,
    AiCapabilityRouteUpsert,
    AiCapabilityStatusItem,
    AiCatalogConnectionItem,
    AiCatalogModelItem,
    AiCatalogResponse,
    AiConnectionTestResponse,
    AiProviderConnectionCreate,
    AiProviderConnectionResponse,
    AiProviderConnectionUpdate,
    AiProviderModelCreate,
    AiProviderModelResponse,
    AiProviderModelUpdate,
    AiSyncModelsResponse,
    AiUsageLogResponse,
    AiUsageSummaryResponse,
)
from src.slices.audit.service import log_audit_event


def _serialize_connection(
    conn: AiProviderConnection,
    *,
    models_count: int = 0,
) -> AiProviderConnectionResponse:
    return AiProviderConnectionResponse(
        id=conn.id,
        workspace_id=conn.workspace_id,
        name=conn.name,
        provider_slug=conn.provider_slug,
        api_key_masked=mask_api_key(last4=conn.api_key_last4),
        api_key_last4=conn.api_key_last4,
        has_api_key=bool(conn.api_key_encrypted),
        base_url=conn.base_url,
        extra_headers_json=conn.extra_headers_json if isinstance(conn.extra_headers_json, dict) else {},
        is_active=conn.is_active,
        last_tested_at=conn.last_tested_at,
        last_test_status=conn.last_test_status,
        last_test_error=conn.last_test_error,
        models_count=models_count,
        created_at=conn.created_at,
        updated_at=conn.updated_at,
    )


def _serialize_model(
    model: AiProviderModel,
    conn: AiProviderConnection | None = None,
) -> AiProviderModelResponse:
    return AiProviderModelResponse(
        id=model.id,
        workspace_id=model.workspace_id,
        connection_id=model.connection_id,
        connection_name=conn.name if conn else None,
        provider_slug=conn.provider_slug if conn else None,
        model_id=model.model_id,
        display_name=model.display_name,
        capabilities_json=list(model.capabilities_json or []),
        context_window=model.context_window,
        pricing_json=dict(model.pricing_json or {}),
        is_enabled=model.is_enabled,
        is_synced=model.is_synced,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


async def list_connections(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[AiProviderConnectionResponse]:
    await ensure_legacy_workspace_config_migrated(session, workspace_id)
    conns = list(
        (
            await session.scalars(
                select(AiProviderConnection)
                .where(AiProviderConnection.workspace_id == workspace_id)
                .order_by(AiProviderConnection.created_at.asc())
            )
        ).all()
    )
    if not conns:
        return []

    counts_rows = (
        await session.execute(
            select(AiProviderModel.connection_id, func.count(AiProviderModel.id))
            .where(AiProviderModel.workspace_id == workspace_id)
            .group_by(AiProviderModel.connection_id)
        )
    ).all()
    counts_map = {row[0]: int(row[1]) for row in counts_rows}
    return [_serialize_connection(c, models_count=counts_map.get(c.id, 0)) for c in conns]


async def get_connection_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> AiProviderConnection:
    conn = (
        await session.execute(
            select(AiProviderConnection).where(
                AiProviderConnection.id == connection_id,
                AiProviderConnection.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if conn is None:
        raise NotFoundException(message="Conexão de provedor de IA não encontrada.")
    return conn


async def create_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: AiProviderConnectionCreate,
    *,
    actor_user_id: uuid.UUID,
    actor_email: str,
) -> AiProviderConnectionResponse:
    driver = get_driver(req.provider_slug)
    clean_base_url = (req.base_url or "").strip() or driver.default_base_url
    if driver.requires_base_url and not clean_base_url:
        raise AppException(
            message=f"Informe a URL Base para o provedor '{driver.label}'.",
            status_code=400,
        )

    raw_key = req.api_key.strip()
    conn = AiProviderConnection(
        workspace_id=workspace_id,
        name=req.name.strip(),
        provider_slug=req.provider_slug,
        api_key_encrypted=encrypt_api_key(raw_key),
        api_key_last4=extract_last4(raw_key),
        base_url=clean_base_url,
        extra_headers_json=dict(req.extra_headers_json or {}),
        is_active=req.is_active,
    )
    session.add(conn)
    await session.commit()
    await session.refresh(conn)

    await log_audit_event(
        action="ai_providers.connection.created",
        resource_type="ai_provider_connection",
        resource_id=str(conn.id),
        workspace_id=workspace_id,
        user_id=actor_user_id,
        user_email=actor_email,
    )
    return _serialize_connection(conn, models_count=0)


async def update_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    req: AiProviderConnectionUpdate,
    *,
    actor_user_id: uuid.UUID,
    actor_email: str,
) -> AiProviderConnectionResponse:
    conn = await get_connection_or_404(session, workspace_id, connection_id)

    if req.name is not None:
        conn.name = req.name.strip()
    if req.provider_slug is not None:
        get_driver(req.provider_slug)
        conn.provider_slug = req.provider_slug
    if req.api_key is not None and req.api_key.strip():
        raw_key = req.api_key.strip()
        conn.api_key_encrypted = encrypt_api_key(raw_key)
        conn.api_key_last4 = extract_last4(raw_key)
    if req.base_url is not None:
        conn.base_url = req.base_url.strip() or None
    if req.extra_headers_json is not None:
        conn.extra_headers_json = dict(req.extra_headers_json)
    if req.is_active is not None:
        conn.is_active = req.is_active

    conn.updated_at = datetime.now(UTC)
    session.add(conn)
    await session.commit()
    await session.refresh(conn)

    m_count = (
        await session.scalar(
            select(func.count()).select_from(AiProviderModel).where(
                AiProviderModel.connection_id == conn.id
            )
        )
        or 0
    )
    await log_audit_event(
        action="ai_providers.connection.updated",
        resource_type="ai_provider_connection",
        resource_id=str(conn.id),
        workspace_id=workspace_id,
        user_id=actor_user_id,
        user_email=actor_email,
    )
    return _serialize_connection(conn, models_count=int(m_count))


async def delete_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    *,
    actor_user_id: uuid.UUID,
    actor_email: str,
) -> None:
    conn = await get_connection_or_404(session, workspace_id, connection_id)
    await session.delete(conn)
    await session.commit()
    await log_audit_event(
        action="ai_providers.connection.deleted",
        resource_type="ai_provider_connection",
        resource_id=str(connection_id),
        workspace_id=workspace_id,
        user_id=actor_user_id,
        user_email=actor_email,
    )


async def test_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> AiConnectionTestResponse:
    conn = await get_connection_or_404(session, workspace_id, connection_id)
    driver = get_driver(conn.provider_slug)
    plain_key = decrypt_api_key(conn.api_key_encrypted)
    if not plain_key:
        raise AppException(message="Conexão sem chave de API.", status_code=400)

    ctx = DriverContext(
        api_key=plain_key,
        base_url=conn.base_url,
        extra_headers={str(k): str(v) for k, v in (conn.extra_headers_json or {}).items()},
    )
    t0 = time.perf_counter()
    try:
        discovered = await driver.list_models(ctx)
        tested_model: str | None = None
        if not driver.supports_model_discovery or not discovered:
            fallback_model = (
                discovered[0].model_id if discovered else "claude-3-5-haiku-latest"
            )
            await driver.chat_complete(
                ctx,
                fallback_model,
                [{"role": "user", "content": "Responda apenas: OK"}],
                temperature=0.0,
                max_tokens=16,
            )
            tested_model = fallback_model
        else:
            tested_model = discovered[0].model_id

        elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
        conn.last_tested_at = datetime.now(UTC)
        conn.last_test_status = "ok"
        conn.last_test_error = None
        session.add(conn)
        await session.commit()

        return AiConnectionTestResponse(
            ok=True,
            connection_id=conn.id,
            provider_slug=conn.provider_slug,
            tested_model=tested_model,
            discovered_models_count=len(discovered),
            latency_ms=elapsed_ms,
            message=f"Conexão validada com sucesso em {elapsed_ms}ms ({len(discovered)} modelos disponíveis).",
        )
    except Exception as exc:
        elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
        err_msg = getattr(exc, "message", None) or str(exc)
        conn.last_tested_at = datetime.now(UTC)
        conn.last_test_status = "error"
        conn.last_test_error = err_msg[:1000]
        session.add(conn)
        await session.commit()
        return AiConnectionTestResponse(
            ok=False,
            connection_id=conn.id,
            provider_slug=conn.provider_slug,
            tested_model=None,
            discovered_models_count=0,
            latency_ms=elapsed_ms,
            message=err_msg,
        )


async def sync_connection_models(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
) -> AiSyncModelsResponse:
    conn = await get_connection_or_404(session, workspace_id, connection_id)
    driver = get_driver(conn.provider_slug)
    plain_key = decrypt_api_key(conn.api_key_encrypted)
    if not plain_key:
        raise AppException(message="Conexão sem chave de API.", status_code=400)

    ctx = DriverContext(
        api_key=plain_key,
        base_url=conn.base_url,
        extra_headers={str(k): str(v) for k, v in (conn.extra_headers_json or {}).items()},
    )
    discovered = await driver.list_models(ctx)
    existing_rows = list(
        (
            await session.scalars(
                select(AiProviderModel).where(
                    AiProviderModel.workspace_id == workspace_id,
                    AiProviderModel.connection_id == conn.id,
                )
            )
        ).all()
    )
    by_model_id = {m.model_id: m for m in existing_rows}

    created_count = 0
    updated_count = 0
    for item in discovered:
        existing = by_model_id.get(item.model_id)
        if existing is None:
            rec = AiProviderModel(
                workspace_id=workspace_id,
                connection_id=conn.id,
                model_id=item.model_id,
                display_name=item.display_name,
                capabilities_json=list(item.capabilities),
                context_window=item.context_window,
                pricing_json=dict(item.pricing),
                is_enabled=True,
                is_synced=True,
            )
            session.add(rec)
            by_model_id[item.model_id] = rec
            created_count += 1
        else:
            existing.display_name = item.display_name
            existing.capabilities_json = list(item.capabilities)
            existing.context_window = item.context_window
            existing.pricing_json = dict(item.pricing)
            existing.is_synced = True
            existing.updated_at = datetime.now(UTC)
            session.add(existing)
            updated_count += 1

    conn.last_tested_at = datetime.now(UTC)
    conn.last_test_status = "ok"
    conn.last_test_error = None
    session.add(conn)

    await session.commit()

    refreshed = list(
        (
            await session.scalars(
                select(AiProviderModel)
                .where(
                    AiProviderModel.workspace_id == workspace_id,
                    AiProviderModel.connection_id == conn.id,
                )
                .order_by(AiProviderModel.display_name.asc())
            )
        ).all()
    )
    return AiSyncModelsResponse(
        connection_id=conn.id,
        provider_slug=conn.provider_slug,
        total_discovered=len(discovered),
        created_count=created_count,
        updated_count=updated_count,
        models=[_serialize_model(m, conn) for m in refreshed],
    )


async def list_models(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    connection_id: uuid.UUID | None = None,
    capability: str | None = None,
    enabled_only: bool = False,
) -> list[AiProviderModelResponse]:
    await ensure_legacy_workspace_config_migrated(session, workspace_id)
    stmt = (
        select(AiProviderModel, AiProviderConnection)
        .join(
            AiProviderConnection,
            AiProviderModel.connection_id == AiProviderConnection.id,
        )
        .where(AiProviderModel.workspace_id == workspace_id)
    )
    if connection_id is not None:
        stmt = stmt.where(AiProviderModel.connection_id == connection_id)
    if enabled_only:
        stmt = stmt.where(
            AiProviderModel.is_enabled.is_(True),
            AiProviderConnection.is_active.is_(True),
        )
    stmt = stmt.order_by(AiProviderConnection.name.asc(), AiProviderModel.display_name.asc())
    rows = (await session.execute(stmt)).all()
    out: list[AiProviderModelResponse] = []
    for model, conn in rows:
        if capability:
            caps = model.capabilities_json if isinstance(model.capabilities_json, list) else []
            if capability not in caps:
                continue
        out.append(_serialize_model(model, conn))
    return out


async def create_manual_model(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: AiProviderModelCreate,
) -> AiProviderModelResponse:
    conn = await get_connection_or_404(session, workspace_id, req.connection_id)
    clean_model_id = req.model_id.strip()
    dup = (
        await session.execute(
            select(AiProviderModel).where(
                AiProviderModel.connection_id == conn.id,
                AiProviderModel.model_id == clean_model_id,
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"O modelo '{clean_model_id}' já está cadastrado nesta conexão.",
            status_code=409,
        )

    rec = AiProviderModel(
        workspace_id=workspace_id,
        connection_id=conn.id,
        model_id=clean_model_id,
        display_name=(req.display_name or clean_model_id).strip(),
        capabilities_json=list(req.capabilities_json),
        context_window=req.context_window,
        pricing_json=dict(req.pricing_json or {}),
        is_enabled=req.is_enabled,
        is_synced=False,
    )
    session.add(rec)
    await session.commit()
    await session.refresh(rec)
    return _serialize_model(rec, conn)


async def update_model(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    model_record_id: uuid.UUID,
    req: AiProviderModelUpdate,
) -> AiProviderModelResponse:
    rec = (
        await session.execute(
            select(AiProviderModel).where(
                AiProviderModel.id == model_record_id,
                AiProviderModel.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if rec is None:
        raise NotFoundException(message="Modelo de IA não encontrado.")

    if req.display_name is not None:
        rec.display_name = req.display_name.strip()
    if req.capabilities_json is not None:
        rec.capabilities_json = list(req.capabilities_json)
    if req.context_window is not None:
        rec.context_window = req.context_window
    if req.is_enabled is not None:
        rec.is_enabled = req.is_enabled

    rec.updated_at = datetime.now(UTC)
    session.add(rec)
    await session.commit()
    await session.refresh(rec)

    conn = await get_connection_or_404(session, workspace_id, rec.connection_id)
    return _serialize_model(rec, conn)


async def delete_model(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    model_record_id: uuid.UUID,
) -> None:
    rec = (
        await session.execute(
            select(AiProviderModel).where(
                AiProviderModel.id == model_record_id,
                AiProviderModel.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if rec is None:
        raise NotFoundException(message="Modelo de IA não encontrado.")
    await session.delete(rec)
    await session.commit()


async def list_capability_routes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    include_chat: bool = False,
) -> list[AiCapabilityRouteResponse]:
    await ensure_legacy_workspace_config_migrated(session, workspace_id)
    conns = {
        c.id: c
        for c in (
            await session.scalars(
                select(AiProviderConnection).where(AiProviderConnection.workspace_id == workspace_id)
            )
        ).all()
    }
    routes = {
        r.capability: r
        for r in (
            await session.scalars(
                select(AiCapabilityRoute).where(AiCapabilityRoute.workspace_id == workspace_id)
            )
        ).all()
    }

    target_capabilities = ALL_AI_CAPABILITIES if include_chat else ROUTABLE_AI_CAPABILITIES
    items: list[AiCapabilityRouteResponse] = []
    for cap in target_capabilities:
        r = routes.get(cap)
        p_conn = conns.get(r.primary_connection_id) if r and r.primary_connection_id else None
        fb_conn = conns.get(r.fallback_connection_id) if r and r.fallback_connection_id else None
        items.append(
            AiCapabilityRouteResponse(
                id=r.id if r else None,
                workspace_id=workspace_id,
                capability=cap,
                primary_connection_id=r.primary_connection_id if r else None,
                primary_connection_name=p_conn.name if p_conn else None,
                primary_provider_slug=p_conn.provider_slug if p_conn else None,
                primary_model=r.primary_model if r else None,
                fallback_connection_id=r.fallback_connection_id if r else None,
                fallback_connection_name=fb_conn.name if fb_conn else None,
                fallback_provider_slug=fb_conn.provider_slug if fb_conn else None,
                fallback_model=r.fallback_model if r else None,
                config_json=dict(r.config_json or {}) if r else {},
                is_configured=bool(p_conn and p_conn.is_active and r and r.primary_model),
                updated_at=r.updated_at if r else None,
            )
        )
    return items


async def upsert_capability_route(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    capability: AiCapabilityLiteral,
    req: AiCapabilityRouteUpsert,
    *,
    actor_user_id: uuid.UUID,
    actor_email: str,
) -> AiCapabilityRouteResponse:
    if req.primary_connection_id is not None:
        await get_connection_or_404(session, workspace_id, req.primary_connection_id)
    if req.fallback_connection_id is not None:
        await get_connection_or_404(session, workspace_id, req.fallback_connection_id)

    route = (
        await session.execute(
            select(AiCapabilityRoute).where(
                AiCapabilityRoute.workspace_id == workspace_id,
                AiCapabilityRoute.capability == capability,
            )
        )
    ).scalar_one_or_none()

    if route is None:
        route = AiCapabilityRoute(
            workspace_id=workspace_id,
            capability=capability,
            primary_connection_id=req.primary_connection_id,
            primary_model=req.primary_model.strip() if req.primary_model else None,
            fallback_connection_id=req.fallback_connection_id,
            fallback_model=req.fallback_model.strip() if req.fallback_model else None,
            config_json=dict(req.config_json or {}),
        )
        session.add(route)
    else:
        route.primary_connection_id = req.primary_connection_id
        route.primary_model = req.primary_model.strip() if req.primary_model else None
        route.fallback_connection_id = req.fallback_connection_id
        route.fallback_model = req.fallback_model.strip() if req.fallback_model else None
        route.config_json = dict(req.config_json or {})
        route.updated_at = datetime.now(UTC)
        session.add(route)

    await session.commit()

    await log_audit_event(
        action=f"ai_providers.route.{capability}.updated",
        resource_type="ai_capability_route",
        resource_id=str(route.id),
        workspace_id=workspace_id,
        user_id=actor_user_id,
        user_email=actor_email,
    )
    all_routes = await list_capability_routes(
        session,
        workspace_id,
        include_chat=(capability == "chat"),
    )
    return next(item for item in all_routes if item.capability == capability)


async def get_usage_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    limit: int = 50,
    capability: str | None = None,
    source_module: str | None = None,
) -> AiUsageSummaryResponse:
    base_filters = [AiUsageLog.workspace_id == workspace_id]
    if capability:
        base_filters.append(AiUsageLog.capability == capability)
    if source_module:
        base_filters.append(AiUsageLog.source_module == source_module)

    logs = list(
        (
            await session.scalars(
                select(AiUsageLog)
                .where(*base_filters)
                .order_by(AiUsageLog.created_at.desc())
                .limit(min(200, max(1, limit)))
            )
        ).all()
    )

    agg_row = (
        await session.execute(
            select(
                func.count(AiUsageLog.id),
                func.coalesce(func.sum(AiUsageLog.total_tokens), 0),
                func.coalesce(func.sum(AiUsageLog.audio_seconds), 0.0),
                func.coalesce(func.sum(AiUsageLog.estimated_cost_usd), 0.0),
                func.coalesce(func.avg(AiUsageLog.latency_ms), 0.0),
            ).where(*base_filters)
        )
    ).one()

    error_count = (
        await session.scalar(
            select(func.count(AiUsageLog.id)).where(
                *base_filters,
                AiUsageLog.status == "error",
            )
        )
        or 0
    )

    total_calls = int(agg_row[0] or 0)
    err_calls = int(error_count)
    return AiUsageSummaryResponse(
        total_calls=total_calls,
        success_calls=max(0, total_calls - err_calls),
        error_calls=err_calls,
        total_tokens=int(agg_row[1] or 0),
        total_audio_seconds=round(float(agg_row[2] or 0.0), 2),
        total_estimated_cost_usd=round(float(agg_row[3] or 0.0), 6),
        avg_latency_ms=int(round(float(agg_row[4] or 0.0))),
        recent_logs=[AiUsageLogResponse.model_validate(item) for item in logs],
    )


async def get_public_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    capability: AiCapabilityLiteral | None = None,
) -> AiCatalogResponse:
    """Retorna o catálogo ativo (modelos habilitados + status das capacidades) sem expor credenciais."""
    routes = await list_capability_routes(session, workspace_id)
    primary_map: dict[tuple[uuid.UUID, str], list[str]] = {}
    cap_statuses: list[AiCapabilityStatusItem] = []

    for r in routes:
        if r.is_configured and r.primary_connection_id and r.primary_model:
            key = (r.primary_connection_id, r.primary_model)
            primary_map.setdefault(key, []).append(r.capability)
        cap_statuses.append(
            AiCapabilityStatusItem(
                capability=r.capability,
                is_configured=r.is_configured,
                primary_connection_id=r.primary_connection_id,
                primary_connection_name=r.primary_connection_name,
                primary_provider_slug=r.primary_provider_slug,
                primary_model=r.primary_model,
                has_fallback=bool(r.fallback_connection_id and r.fallback_model),
            )
        )

    models = await list_models(
        session,
        workspace_id,
        enabled_only=True,
        capability=capability,
    )
    active_conns = list(
        (
            await session.scalars(
                select(AiProviderConnection)
                .where(
                    AiProviderConnection.workspace_id == workspace_id,
                    AiProviderConnection.is_active.is_(True),
                )
                .order_by(AiProviderConnection.name.asc())
            )
        ).all()
    )
    catalog_connections = [
        AiCatalogConnectionItem(
            id=conn.id,
            name=conn.name,
            provider_slug=conn.provider_slug,
            is_active=bool(conn.is_active),
        )
        for conn in active_conns
    ]
    catalog_models = [
        AiCatalogModelItem(
            connection_id=m.connection_id,
            connection_name=m.connection_name or "",
            provider_slug=m.provider_slug or "",
            model_id=m.model_id,
            display_name=m.display_name,
            capabilities=list(m.capabilities_json),
            context_window=m.context_window,
            is_primary_for=primary_map.get((m.connection_id, m.model_id), []),
        )
        for m in models
    ]

    return AiCatalogResponse(
        workspace_id=workspace_id,
        capabilities=cap_statuses,
        connections=catalog_connections,
        models=catalog_models,
    )
