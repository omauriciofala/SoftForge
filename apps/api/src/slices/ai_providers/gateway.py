"""Gateway unificado de IA (Deep Module): resolução de rotas por capacidade, fallback automático e telemetria."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException
from src.core.logging import logger
from src.slices.ai_providers.crypto import decrypt_api_key, encrypt_api_key, extract_last4
from src.slices.ai_providers.drivers import (
    DriverContext,
    get_driver,
)
from src.slices.ai_providers.models import (
    AiCapabilityRoute,
    AiProviderConnection,
    AiProviderModel,
    AiUsageLog,
)
from src.slices.ai_providers.schemas import AiCapabilityLiteral


@dataclass(slots=True)
class ResolvedTarget:
    connection: AiProviderConnection
    model_id: str


@dataclass(slots=True)
class ResolvedRoute:
    capability: AiCapabilityLiteral
    primary: ResolvedTarget
    fallback: ResolvedTarget | None = None
    config_json: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GatewayChatResult:
    content: str
    connection_id: uuid.UUID
    provider_slug: str
    model_id: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float | None
    latency_ms: int
    used_fallback: bool = False


@dataclass(slots=True)
class GatewayStreamEvent:
    kind: str  # "meta" | "delta" | "final"
    delta: str = ""
    connection_id: uuid.UUID | None = None
    provider_slug: str | None = None
    model_id: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None
    latency_ms: int = 0
    used_fallback: bool = False


@dataclass(slots=True)
class GatewayTranscriptionResult:
    text: str
    connection_id: uuid.UUID
    provider_slug: str
    model_id: str
    audio_seconds: float | None
    language: str | None
    estimated_cost_usd: float | None
    latency_ms: int
    used_fallback: bool = False


def _map_legacy_provider_slug(raw_provider: str, base_url: str | None) -> str:
    clean_url = (base_url or "").strip()
    host = (urlparse(clean_url).hostname or "").lower().rstrip(".")
    if host == "openrouter.ai" or host.endswith(".openrouter.ai"):
        return "openrouter"
    if host == "groq.com" or host.endswith(".groq.com"):
        return "groq"
    clean_prov = (raw_provider or "").strip().lower()
    if clean_prov in ("openrouter", "groq", "openai_compatible", "openai", "gemini", "anthropic"):
        return clean_prov
    return "openai_compatible"


async def ensure_legacy_workspace_config_migrated(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> bool:
    """Migra de forma idempotente config global legada de `ai_provider_configs` para o Catálogo `encv1:`."""
    existing_count = (
        await session.scalar(
            select(func.count()).select_from(AiProviderConnection).where(
                AiProviderConnection.workspace_id == workspace_id
            )
        )
        or 0
    )
    if existing_count > 0:
        return False

    try:
        from src.slices.ai_chat.models import AiProviderConfig
    except ImportError:
        return False

    legacy = (
        await session.execute(
            select(AiProviderConfig).where(
                AiProviderConfig.workspace_id == workspace_id,
                AiProviderConfig.user_id.is_(None),
                AiProviderConfig.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if legacy is None or not (legacy.api_key or "").strip():
        return False

    raw_key = legacy.api_key.strip()
    if raw_key.startswith("encv1:"):
        encrypted = raw_key
        plain_for_last4 = decrypt_api_key(raw_key) or ""
        last4 = extract_last4(plain_for_last4)
    else:
        encrypted = encrypt_api_key(raw_key)
        last4 = extract_last4(raw_key)

    slug = _map_legacy_provider_slug(legacy.provider, legacy.base_url)
    conn = AiProviderConnection(
        workspace_id=workspace_id,
        name=f"Conexão Migrada ({slug.upper()})",
        provider_slug=slug,
        api_key_encrypted=encrypted,
        api_key_last4=last4,
        base_url=legacy.base_url,
        extra_headers_json={},
        is_active=True,
    )
    session.add(conn)
    await session.flush()

    model_id = (legacy.model or "gpt-4o-mini").strip()
    model_rec = AiProviderModel(
        workspace_id=workspace_id,
        connection_id=conn.id,
        model_id=model_id,
        display_name=model_id,
        capabilities_json=["chat", "fast_task"],
        pricing_json={},
        is_enabled=True,
        is_synced=False,
    )
    session.add(model_rec)

    existing_route = (
        await session.execute(
            select(AiCapabilityRoute).where(
                AiCapabilityRoute.workspace_id == workspace_id,
                AiCapabilityRoute.capability == "chat",
            )
        )
    ).scalar_one_or_none()
    if existing_route is None:
        route = AiCapabilityRoute(
            workspace_id=workspace_id,
            capability="chat",
            primary_connection_id=conn.id,
            primary_model=model_id,
            config_json={},
        )
        session.add(route)
    await session.flush()
    return True


async def _pick_default_model_for_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    capability: AiCapabilityLiteral,
) -> str | None:
    models = list(
        (
            await session.scalars(
                select(AiProviderModel)
                .where(
                    AiProviderModel.workspace_id == workspace_id,
                    AiProviderModel.connection_id == connection_id,
                    AiProviderModel.is_enabled.is_(True),
                )
                .order_by(AiProviderModel.created_at.asc())
            )
        ).all()
    )
    for m in models:
        caps = m.capabilities_json if isinstance(m.capabilities_json, list) else []
        if capability in caps:
            return m.model_id
    return models[0].model_id if models else None


async def resolve_route(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    capability: AiCapabilityLiteral,
    *,
    connection_id_override: uuid.UUID | None = None,
    model_override: str | None = None,
) -> ResolvedRoute:
    await ensure_legacy_workspace_config_migrated(session, workspace_id)

    route = (
        await session.execute(
            select(AiCapabilityRoute).where(
                AiCapabilityRoute.workspace_id == workspace_id,
                AiCapabilityRoute.capability == capability,
            )
        )
    ).scalar_one_or_none()

    route_cfg = dict(route.config_json) if route and isinstance(route.config_json, dict) else {}
    clean_model_override = (model_override or "").strip() or None

    primary_target: ResolvedTarget | None = None
    if connection_id_override is not None:
        conn = (
            await session.execute(
                select(AiProviderConnection).where(
                    AiProviderConnection.id == connection_id_override,
                    AiProviderConnection.workspace_id == workspace_id,
                    AiProviderConnection.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if conn is None:
            raise AppException(
                message="Conexão de provedor selecionada não está ativa neste Workspace.",
                status_code=400,
                code="AI_CONNECTION_UNAVAILABLE",
            )
        chosen_model = clean_model_override or await _pick_default_model_for_connection(
            session, workspace_id, conn.id, capability
        )
        if not chosen_model:
            raise AppException(
                message=f"Nenhum modelo habilitado encontrado para a conexão '{conn.name}'.",
                status_code=400,
                code="AI_MODEL_NOT_CONFIGURED",
            )
        primary_target = ResolvedTarget(connection=conn, model_id=chosen_model)

    elif clean_model_override:
        matched_row = (
            await session.execute(
                select(AiProviderModel, AiProviderConnection)
                .join(
                    AiProviderConnection,
                    AiProviderModel.connection_id == AiProviderConnection.id,
                )
                .where(
                    AiProviderModel.workspace_id == workspace_id,
                    AiProviderModel.model_id == clean_model_override,
                    AiProviderModel.is_enabled.is_(True),
                    AiProviderConnection.is_active.is_(True),
                )
            )
        ).first()
        if matched_row is not None:
            _, conn = matched_row
            primary_target = ResolvedTarget(connection=conn, model_id=clean_model_override)

    if primary_target is None and route and route.primary_connection_id and route.primary_model:
        conn = (
            await session.execute(
                select(AiProviderConnection).where(
                    AiProviderConnection.id == route.primary_connection_id,
                    AiProviderConnection.workspace_id == workspace_id,
                    AiProviderConnection.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if conn is not None:
            primary_target = ResolvedTarget(
                connection=conn,
                model_id=clean_model_override or route.primary_model,
            )

    if primary_target is None:
        if capability == "chat":
            raise AppException(
                message=(
                    "Nenhum provedor/modelo configurado para Chat. "
                    "Configure Provedor e Modelo no Assistente em Agêntico > Assistentes (/ia/assistentes)."
                ),
                status_code=400,
                code="AI_CAPABILITY_NOT_CONFIGURED",
            )
        raise AppException(
            message=(
                f"Capacidade '{capability}' sem provedor configurado. "
                "Configure em Agêntico > Provedores (/ia/provedores)."
            ),
            status_code=400,
            code="AI_CAPABILITY_NOT_CONFIGURED",
        )

    fallback_target: ResolvedTarget | None = None
    if (
        connection_id_override is None
        and route
        and route.fallback_connection_id
        and route.fallback_model
    ):
        fb_conn = (
            await session.execute(
                select(AiProviderConnection).where(
                    AiProviderConnection.id == route.fallback_connection_id,
                    AiProviderConnection.workspace_id == workspace_id,
                    AiProviderConnection.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if fb_conn is not None and (
            fb_conn.id != primary_target.connection.id
            or route.fallback_model != primary_target.model_id
        ):
            fallback_target = ResolvedTarget(connection=fb_conn, model_id=route.fallback_model)

    return ResolvedRoute(
        capability=capability,
        primary=primary_target,
        fallback=fallback_target,
        config_json=route_cfg,
    )


def _driver_ctx_for_connection(conn: AiProviderConnection) -> DriverContext:
    plain_key = decrypt_api_key(conn.api_key_encrypted)
    if not plain_key:
        raise AppException(
            message=f"Conexão '{conn.name}' sem Chave de API válida.",
            status_code=400,
            code="AI_PROVIDER_KEY_MISSING",
        )
    raw_headers = conn.extra_headers_json if isinstance(conn.extra_headers_json, dict) else {}
    headers = {str(k): str(v) for k, v in raw_headers.items() if k and v is not None}
    return DriverContext(
        api_key=plain_key,
        base_url=conn.base_url,
        extra_headers=headers,
    )


def _record_usage_log(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    target: ResolvedTarget,
    capability: AiCapabilityLiteral,
    source_module: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    audio_seconds: float | None = None,
    estimated_cost_usd: float | None = None,
    latency_ms: int = 0,
    status_val: str = "success",
    error_message: str | None = None,
) -> AiUsageLog:
    log_entry = AiUsageLog(
        workspace_id=workspace_id,
        user_id=user_id,
        connection_id=target.connection.id,
        provider_slug=target.connection.provider_slug,
        model_id=target.model_id,
        capability=capability,
        source_module=source_module,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        audio_seconds=audio_seconds,
        estimated_cost_usd=estimated_cost_usd,
        latency_ms=max(0, latency_ms),
        status=status_val,
        error_message=error_message[:1500] if error_message else None,
    )
    session.add(log_entry)
    return log_entry


async def chat_complete(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    source_module: str,
    messages: list[dict[str, str]],
    capability: AiCapabilityLiteral = "chat",
    system_prompt: str | None = None,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    connection_id_override: uuid.UUID | None = None,
    model_override: str | None = None,
) -> GatewayChatResult:
    resolved = await resolve_route(
        session,
        workspace_id,
        capability,
        connection_id_override=connection_id_override,
        model_override=model_override,
    )
    attempts: list[tuple[ResolvedTarget, bool]] = [(resolved.primary, False)]
    if resolved.fallback is not None:
        attempts.append((resolved.fallback, True))

    last_exc: Exception | None = None
    for target, is_fb in attempts:
        t0 = time.perf_counter()
        try:
            driver = get_driver(target.connection.provider_slug)
            ctx = _driver_ctx_for_connection(target.connection)
            res = await driver.chat_complete(
                ctx,
                target.model_id,
                messages,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
            _record_usage_log(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                target=target,
                capability=capability,
                source_module=source_module,
                prompt_tokens=res.prompt_tokens,
                completion_tokens=res.completion_tokens,
                total_tokens=res.total_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=elapsed_ms,
                status_val="success",
            )
            await session.flush()
            return GatewayChatResult(
                content=res.content,
                connection_id=target.connection.id,
                provider_slug=target.connection.provider_slug,
                model_id=target.model_id,
                prompt_tokens=res.prompt_tokens,
                completion_tokens=res.completion_tokens,
                total_tokens=res.total_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=elapsed_ms,
                used_fallback=is_fb,
            )
        except Exception as exc:
            elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
            err_msg = getattr(exc, "message", None) or str(exc)
            _record_usage_log(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                target=target,
                capability=capability,
                source_module=source_module,
                latency_ms=elapsed_ms,
                status_val="error",
                error_message=err_msg,
            )
            await session.flush()
            last_exc = exc
            logger.warning(
                f"[AI Gateway] Falha em {target.connection.provider_slug}/{target.model_id} (fallback={is_fb}): {err_msg}"
            )

    if isinstance(last_exc, AppException):
        raise last_exc
    raise AppException(
        message=f"Falha ao executar chamada de IA: {last_exc}",
        status_code=502,
        code="AI_PROVIDER_ERROR",
    )


async def chat_stream(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    source_module: str,
    messages: list[dict[str, str]],
    capability: AiCapabilityLiteral = "chat",
    system_prompt: str | None = None,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    connection_id_override: uuid.UUID | None = None,
    model_override: str | None = None,
) -> AsyncIterator[GatewayStreamEvent]:
    resolved = await resolve_route(
        session,
        workspace_id,
        capability,
        connection_id_override=connection_id_override,
        model_override=model_override,
    )
    attempts: list[tuple[ResolvedTarget, bool]] = [(resolved.primary, False)]
    if resolved.fallback is not None:
        attempts.append((resolved.fallback, True))

    last_exc: Exception | None = None
    for target, is_fb in attempts:
        t0 = time.perf_counter()
        emitted_meta = False
        emitted_delta = False
        final_p = 0
        final_c = 0
        final_t = 0
        final_cost: float | None = None
        try:
            driver = get_driver(target.connection.provider_slug)
            ctx = _driver_ctx_for_connection(target.connection)
            async for chunk in driver.chat_stream(
                ctx,
                target.model_id,
                messages,
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                if not emitted_meta:
                    emitted_meta = True
                    yield GatewayStreamEvent(
                        kind="meta",
                        connection_id=target.connection.id,
                        provider_slug=target.connection.provider_slug,
                        model_id=target.model_id,
                        used_fallback=is_fb,
                    )
                if chunk.delta:
                    emitted_delta = True
                    yield GatewayStreamEvent(
                        kind="delta",
                        delta=chunk.delta,
                        connection_id=target.connection.id,
                        provider_slug=target.connection.provider_slug,
                        model_id=target.model_id,
                        used_fallback=is_fb,
                    )
                if chunk.is_final:
                    final_p = chunk.prompt_tokens
                    final_c = chunk.completion_tokens
                    final_t = chunk.total_tokens
                    final_cost = chunk.estimated_cost_usd

            elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
            _record_usage_log(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                target=target,
                capability=capability,
                source_module=source_module,
                prompt_tokens=final_p,
                completion_tokens=final_c,
                total_tokens=final_t,
                estimated_cost_usd=final_cost,
                latency_ms=elapsed_ms,
                status_val="success",
            )
            await session.flush()
            yield GatewayStreamEvent(
                kind="final",
                connection_id=target.connection.id,
                provider_slug=target.connection.provider_slug,
                model_id=target.model_id,
                prompt_tokens=final_p,
                completion_tokens=final_c,
                total_tokens=final_t,
                estimated_cost_usd=final_cost,
                latency_ms=elapsed_ms,
                used_fallback=is_fb,
            )
            return
        except Exception as exc:
            elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
            err_msg = getattr(exc, "message", None) or str(exc)
            _record_usage_log(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                target=target,
                capability=capability,
                source_module=source_module,
                latency_ms=elapsed_ms,
                status_val="error",
                error_message=err_msg,
            )
            await session.flush()
            last_exc = exc
            if emitted_delta:
                break

    if isinstance(last_exc, AppException):
        raise last_exc
    raise AppException(
        message=f"Falha no streaming de IA: {last_exc}",
        status_code=502,
        code="AI_PROVIDER_ERROR",
    )


async def transcribe_audio(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    source_module: str,
    audio_bytes: bytes,
    filename: str = "audio.ogg",
    mime_type: str = "audio/ogg",
    language: str | None = None,
    prompt: str | None = None,
    connection_id_override: uuid.UUID | None = None,
    model_override: str | None = None,
) -> GatewayTranscriptionResult:
    resolved = await resolve_route(
        session,
        workspace_id,
        "audio_transcription",
        connection_id_override=connection_id_override,
        model_override=model_override,
    )
    effective_lang = (language or str(resolved.config_json.get("language") or "")).strip() or None
    attempts: list[tuple[ResolvedTarget, bool]] = [(resolved.primary, False)]
    if resolved.fallback is not None:
        attempts.append((resolved.fallback, True))

    last_exc: Exception | None = None
    for target, is_fb in attempts:
        t0 = time.perf_counter()
        try:
            driver = get_driver(target.connection.provider_slug)
            ctx = _driver_ctx_for_connection(target.connection)
            res = await driver.transcribe_audio(
                ctx,
                target.model_id,
                audio_bytes,
                filename=filename,
                mime_type=mime_type,
                language=effective_lang,
                prompt=prompt,
            )
            elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
            _record_usage_log(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                target=target,
                capability="audio_transcription",
                source_module=source_module,
                audio_seconds=res.audio_seconds,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=elapsed_ms,
                status_val="success",
            )
            await session.flush()
            return GatewayTranscriptionResult(
                text=res.text,
                connection_id=target.connection.id,
                provider_slug=target.connection.provider_slug,
                model_id=target.model_id,
                audio_seconds=res.audio_seconds,
                language=res.language,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=elapsed_ms,
                used_fallback=is_fb,
            )
        except Exception as exc:
            elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
            err_msg = getattr(exc, "message", None) or str(exc)
            _record_usage_log(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                target=target,
                capability="audio_transcription",
                source_module=source_module,
                latency_ms=elapsed_ms,
                status_val="error",
                error_message=err_msg,
            )
            await session.flush()
            last_exc = exc
            logger.warning(
                f"[AI Gateway] Falha transcrição {target.connection.provider_slug}/{target.model_id} (fallback={is_fb}): {err_msg}"
            )

    if isinstance(last_exc, AppException):
        raise last_exc
    raise AppException(
        message=f"Falha ao transcrever áudio: {last_exc}",
        status_code=502,
        code="AI_TRANSCRIPTION_FAILED",
    )
