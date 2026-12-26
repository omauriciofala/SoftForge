import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger
from sqlalchemy import delete, select

from src.core.database import AsyncSessionLocal
from src.slices.auth.models import RefreshToken


async def send_transactional_email(
    ctx: dict[str, Any],
    to_email: str,
    subject: str,
    body_html: str,
) -> dict[str, Any]:
    """Tarefa em segundo plano para envio de e-mails transacionais."""
    logger.info(f"[Task:send_transactional_email] Enviando e-mail para '{to_email}' com assunto '{subject}'")

    # Em ambiente de dev/mock, registramos o envio
    # Em produção, aqui integraria com Amazon SES, Resend, Sendgrid ou SMTP
    dispatched_at = datetime.now(UTC).isoformat()
    return {
        "status": "sent",
        "to_email": to_email,
        "subject": subject,
        "dispatched_at": dispatched_at,
    }


async def process_subscription_renewal(
    ctx: dict[str, Any],
    subscription_id: str,
) -> dict[str, Any]:
    """Tarefa em segundo plano para reconciliação e renovação de assinaturas."""
    logger.info(f"[Task:process_subscription_renewal] Verificando assinatura {subscription_id}")
    processed_at = datetime.now(UTC).isoformat()
    return {
        "status": "processed",
        "subscription_id": subscription_id,
        "processed_at": processed_at,
    }


async def cleanup_revoked_tokens(ctx: dict[str, Any]) -> dict[str, Any]:
    """Tarefa periódica/cron para limpeza de refresh tokens revogados ou expirados."""
    logger.info("[Task:cleanup_revoked_tokens] Iniciando expurgo de tokens inválidos...")
    now = datetime.now(UTC)

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        statement = delete(RefreshToken).where(
            (RefreshToken.revoked == True) | (RefreshToken.expires_at < now)  # noqa: E712
        )
        result = await session.execute(statement)
        await session.commit()
        deleted_count = result.rowcount or 0

    logger.info(f"[Task:cleanup_revoked_tokens] Removidos {deleted_count} tokens expirados/revogados.")
    return {"deleted_count": deleted_count, "executed_at": now.isoformat()}


# Retenção dos logs técnicos (decisão ZQW-9ZT): incidentes e entregas de webhook por 14 dias,
# entregas com falha por 30 dias. Exclusão em lotes para não segurar locks longos em produção.
LOG_RETENTION_DAYS = 14
FAILED_WEBHOOK_RETENTION_DAYS = 30
PURGE_BATCH_SIZE = 5000
# Envio à nuvem: lote máximo por workspace e orçamento de tempo abaixo do job_timeout (300 s) do worker
CLOUD_SYNC_BATCH_LIMIT = 300
CLOUD_SYNC_TIME_BUDGET_S = 240.0
# Cache do gateway WhatsApp: só mídias mais antigas que N dias são conciliadas e limpas pelo cron diário
GATEWAY_CACHE_MIN_AGE_DAYS = 7


async def _purge_in_batches(session_maker: Any, model: Any, *conditions: Any) -> int:
    total = 0
    while True:
        async with session_maker() as session:
            ids = (await session.execute(select(model.id).where(*conditions).limit(PURGE_BATCH_SIZE))).scalars().all()
            if not ids:
                return total
            await session.execute(delete(model).where(model.id.in_(ids)))
            await session.commit()
        total += len(ids)
        if len(ids) < PURGE_BATCH_SIZE:
            return total


async def purge_expired_logs_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Cron diário: expurga incidentes do Flight Recorder e entregas de webhook WhatsApp vencidos."""
    from src.slices.audit.models import SystemIncident
    from src.slices.whatsapp.models import WhatsAppWebhookDelivery

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    now = datetime.now(UTC)
    log_cutoff = now - timedelta(days=LOG_RETENTION_DAYS)
    failed_cutoff = now - timedelta(days=FAILED_WEBHOOK_RETENTION_DAYS)

    incidents = await _purge_in_batches(session_maker, SystemIncident, SystemIncident.created_at < log_cutoff)
    deliveries = await _purge_in_batches(
        session_maker,
        WhatsAppWebhookDelivery,
        WhatsAppWebhookDelivery.created_at < log_cutoff,
        WhatsAppWebhookDelivery.status != "failed",
    )
    failed = await _purge_in_batches(
        session_maker,
        WhatsAppWebhookDelivery,
        WhatsAppWebhookDelivery.created_at < failed_cutoff,
        WhatsAppWebhookDelivery.status == "failed",
    )
    logger.info(
        f"[Task:purge_expired_logs] Removidos {incidents} incidentes, {deliveries} entregas e {failed} falhas de webhook."
    )
    return {
        "incidents_deleted": incidents,
        "deliveries_deleted": deliveries,
        "failed_deliveries_deleted": failed,
        "executed_at": now.isoformat(),
    }


async def record_audit_log_task(
    ctx: dict[str, Any],
    workspace_id: str | None = None,
    user_id: str | None = None,
    user_email: str | None = None,
    action: str = "",
    resource_type: str = "",
    resource_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Tarefa em segundo plano para persistência desacoplada de logs de auditoria."""
    import uuid

    from src.slices.audit.models import AuditLog

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        log_entry = AuditLog(
            workspace_id=uuid.UUID(workspace_id) if workspace_id else None,
            user_id=uuid.UUID(user_id) if user_id else None,
            user_email=user_email,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id else None,
            ip_address=ip_address,
            user_agent=user_agent[:255] if user_agent else None,
        )
        session.add(log_entry)
        await session.commit()
        await session.refresh(log_entry)
        logger.info(f"[Task:record_audit_log_task] Log registrado [id={log_entry.id}, action={action}]")
        return {"status": "recorded", "id": str(log_entry.id), "action": action}


async def dispatch_webhook_task(
    ctx: dict[str, Any],
    delivery_id: str,
    attempt: int = 1,
) -> dict[str, Any]:
    """Despacha uma tentativa de entrega HTTP de webhook com assinatura HMAC-SHA256."""
    import uuid

    import httpx
    from sqlalchemy import select

    from src.slices.webhooks.models import WebhookDelivery, WebhookEndpoint
    from src.slices.webhooks.security import generate_webhook_signature, validate_webhook_url

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        stmt = (
            select(WebhookDelivery, WebhookEndpoint)
            .join(WebhookEndpoint, WebhookDelivery.endpoint_id == WebhookEndpoint.id)
            .where(WebhookDelivery.id == uuid.UUID(delivery_id))
        )
        res = await session.execute(stmt)
        row = res.first()
        if not row:
            logger.warning(f"[Task:dispatch_webhook_task] Delivery {delivery_id} não encontrada.")
            return {"status": "not_found", "delivery_id": delivery_id}

        delivery, endpoint = row

        if not endpoint.is_active:
            delivery.status = "failed"
            delivery.error_message = "Webhook endpoint desativado."
            await session.commit()
            return {"status": "canceled", "delivery_id": delivery_id}

        sig_header = generate_webhook_signature(endpoint.secret, delivery.payload)
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "SoftForge-Webhooks/1.0",
            "X-SoftForge-Signature": sig_header,
            "X-SoftForge-Event": delivery.event_type,
            "X-SoftForge-Delivery": str(delivery.id),
        }

        # Offline / Mock transport fallback para testes determinísticos
        if (
            endpoint.url.startswith("mock://")
            or endpoint.url.startswith("https://mock.")
            or endpoint.url.startswith("http://mock.")
        ):
            delivery.status = "success"
            delivery.response_status_code = 200
            delivery.response_body = '{"received": true, "mock": true}'
            delivery.delivered_at = datetime.now(UTC)
            delivery.attempt = attempt
            await session.commit()
            logger.info(f"[Task:dispatch_webhook_task] Mock delivery {delivery_id} entregue com sucesso.")
            return {"status": "success", "delivery_id": delivery_id}

        try:
            validate_webhook_url(endpoint.url)
            async with httpx.AsyncClient(timeout=10.0) as http_client:
                response = await http_client.post(endpoint.url, json=delivery.payload, headers=headers)
                delivery.response_status_code = response.status_code
                delivery.response_body = response.text[:1000]
                delivery.attempt = attempt

                if 200 <= response.status_code < 300:
                    delivery.status = "success"
                    delivery.delivered_at = datetime.now(UTC)
                    await session.commit()
                    logger.info(
                        f"[Task:dispatch_webhook_task] Delivery {delivery_id} enviada com sucesso HTTP {response.status_code}."
                    )
                    return {"status": "success", "delivery_id": delivery_id}
                else:
                    delivery.status = "failed"
                    delivery.error_message = f"HTTP {response.status_code}: {response.text[:200]}"
                    await session.commit()
        except Exception as exc:
            delivery.status = "failed"
            delivery.error_message = str(exc)[:500]
            delivery.attempt = attempt
            await session.commit()

        return {"status": "failed", "delivery_id": delivery_id, "attempt": attempt}


async def record_system_incident_task(
    ctx: dict[str, Any],
    incident_data: dict[str, Any],
) -> dict[str, Any]:
    """Tarefa assíncrona para persistir incidente técnico e despejo de logs do Flight Recorder."""
    from src.slices.audit.service import create_system_incident

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        ws_id = incident_data.get("workspace_id")
        u_id = incident_data.get("user_id")
        incident = await create_system_incident(
            session=session,
            incident_id=incident_data["incident_id"],
            incident_type=incident_data["incident_type"],
            status_code=incident_data["status_code"],
            duration_ms=incident_data["duration_ms"],
            method=incident_data["method"],
            path=incident_data["path"],
            flight_logs=incident_data.get("flight_logs", []),
            request_id=incident_data.get("request_id"),
            error_type=incident_data.get("error_type"),
            error_message=incident_data.get("error_message"),
            traceback=incident_data.get("traceback"),
            workspace_id=uuid.UUID(str(ws_id)) if ws_id else None,
            user_id=uuid.UUID(str(u_id)) if u_id else None,
            user_email=incident_data.get("user_email"),
            ip_address=incident_data.get("ip_address"),
            user_agent=incident_data.get("user_agent"),
        )
        logger.info(
            f"[Task:record_system_incident_task] Incidente {incident.incident_id} ({incident.incident_type}) "
            f"persistido com sucesso [request_id={incident.request_id}]"
        )
        return {"status": "persisted", "incident_id": incident.incident_id}


async def dispatch_whatsapp_instance_webhook_task(
    ctx: dict[str, Any],
    delivery_id: str,
    attempt: int = 1,
) -> dict[str, Any]:
    """Despacha tentativa de entrega fan-out de webhook de instância WhatsApp (soft-import compatível com prune_slices)."""
    try:
        from src.slices.whatsapp.webhook_fanout import process_queued_whatsapp_webhook_delivery
    except ImportError:
        return {"status": "slice_unavailable", "delivery_id": delivery_id}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        return await process_queued_whatsapp_webhook_delivery(
            session=session,
            delivery_id=uuid.UUID(delivery_id),
            attempt=attempt,
        )


async def rescue_whatsapp_pending_media_task(
    ctx: dict[str, Any],
    message_id: str,
) -> dict[str, Any]:
    """Resgata em segundo plano mídias/vídeos grandes (> 15 MB) do WhatsApp antes que o link da Meta expire (ADR-0010)."""
    try:
        from src.slices.whatsapp.service import rescue_pending_whatsapp_media_by_id
    except ImportError:
        return {"status": "slice_unavailable", "message_id": message_id}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        return await rescue_pending_whatsapp_media_by_id(
            session=session,
            message_id=uuid.UUID(message_id),
        )


async def rescue_pending_whatsapp_media_sweep(ctx: dict[str, Any]) -> dict[str, Any]:
    """Cron periódico de segurança para reprocessar mídias pendentes do WhatsApp (ADR-0010)."""
    try:
        from src.slices.whatsapp.service import sweep_pending_whatsapp_media
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        return await sweep_pending_whatsapp_media(session=session)


async def sweep_inactive_conversa_sessions(ctx: dict[str, Any]) -> dict[str, Any]:
    """Cron periódico para resolver sessões 1:1 e grupos do Conversa com >72h sem interações."""
    try:
        from src.slices.conversa.service import auto_resolve_inactive_conversations
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await auto_resolve_inactive_conversations(
            session=session,
            workspace_id=None,
            commit=True,
        )
        logger.info(
            "[Task:sweep_inactive_conversa_sessions] Auto-resolução >72h concluída "
            f"[threads={result['resolved_threads']}, groups={result['resolved_groups']}]"
        )
        return result


async def run_toolbox_email_import_batch_task(ctx: dict[str, Any], job_id: str) -> dict[str, Any]:
    """Processa um lote da importação de e-mails do ToolBox e re-enfileira o próximo se necessário."""
    try:
        from src.slices.toolbox.service import process_import_batch
    except ImportError:
        return {"status": "slice_unavailable", "job_id": job_id}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await process_import_batch(session=session, job_id=uuid.UUID(job_id))

    if result.get("status") == "locked":
        logger.info(
            f"[ToolBox] Lote de e-mail {job_id} ignorado neste worker porque já existe execução ativa."
        )
        return result

    if result.get("continue"):
        from src.core.queue import get_queue

        queue = await get_queue()
        defer_s = int(result.get("defer_seconds") or 0)
        if defer_s > 0:
            await queue.enqueue(
                "run_toolbox_email_import_batch_task",
                job_id,
                _defer_by=timedelta(seconds=defer_s),
            )
        else:
            await queue.enqueue("run_toolbox_email_import_batch_task", job_id)
    return result


async def run_toolbox_conta_azul_import_batch_task(
    ctx: dict[str, Any], job_id: str
) -> dict[str, Any]:
    """Processa um lote da importação Conta Azul do ToolBox e re-enfileira o próximo se necessário."""
    try:
        from src.slices.toolbox.conta_azul_service import process_conta_azul_import_batch
    except ImportError:
        return {"status": "slice_unavailable", "job_id": job_id}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await process_conta_azul_import_batch(session=session, job_id=uuid.UUID(job_id))

    if result.get("status") == "locked":
        logger.info(
            f"[ToolBox ContaAzul] Lote {job_id} ignorado neste worker porque já existe execução ativa."
        )
        return result

    if result.get("continue"):
        from src.core.queue import get_queue

        queue = await get_queue()
        await queue.enqueue("run_toolbox_conta_azul_import_batch_task", job_id)
    return result


async def sweep_stalled_toolbox_imports_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Cron de segurança que recupera jobs do ToolBox parados por reinício do worker."""
    try:
        from src.slices.toolbox.conta_azul_service import sweep_stalled_conta_azul_jobs
        from src.slices.toolbox.service import sweep_stalled_import_jobs
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        mail_res = await sweep_stalled_import_jobs(session=session)
        erp_res = await sweep_stalled_conta_azul_jobs(session=session)
        return {
            "mail_rescued": mail_res.get("rescued", 0),
            "conta_azul_rescued": erp_res.get("rescued", 0),
        }


async def sweep_auto_dispatch_and_timeouts_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Watchdog cron de DevTasks + Worker Carroz: detecta timeouts e drena fila."""
    try:
        from src.slices.dev_tasks.service import sweep_auto_dispatch_and_timeouts
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await sweep_auto_dispatch_and_timeouts(session=session)
        carroz_timed_out = 0
        try:
            from src.slices.carroz.service import sweep_stalled_worker_external_syncs

            carroz_timed_out = await sweep_stalled_worker_external_syncs(session=session)
        except ImportError:
            pass
        await session.commit()
        return {**result, "carroz_worker_timed_out": carroz_timed_out}


async def run_carroz_external_source_sync_task(
    ctx: dict[str, Any],
    workspace_id: str,
    source_id: str,
) -> dict[str, Any]:
    """Executa captação HTTP determinística de Vitrine Externa Carroz no Worker Arq."""
    try:
        from src.slices.carroz.service import run_external_source_worker_sync
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        return await run_external_source_worker_sync(
            session=session,
            workspace_id=uuid.UUID(workspace_id),
            source_id=uuid.UUID(source_id),
        )


async def sweep_carroz_daily_external_syncs_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Cron diário que enfileira Vitrines Externas do Carroz marcadas com auto_sync_daily."""
    try:
        from src.slices.carroz.service import sweep_daily_external_syncs
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await sweep_daily_external_syncs(session=session)
        await session.commit()
        return result


async def dispatch_dev_task_whatsapp_notification_task(
    ctx: dict[str, Any],
    workspace_id: str,
    event_type: str,
    task_id: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Despacha notificação proativa de Tarefas de IA para grupos WhatsApp configurados."""
    try:
        from src.slices.dev_tasks.whatsapp_channel import dispatch_dev_task_whatsapp_notification
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await dispatch_dev_task_whatsapp_notification(
            session=session,
            workspace_id=uuid.UUID(workspace_id),
            event_type=event_type,
            task_id=uuid.UUID(task_id),
            extra=extra,
        )
        await session.commit()
        return result


async def process_agentic_whatsapp_group_message_task(
    ctx: dict[str, Any],
    workspace_id: str,
    instance_id: str,
    group_jid: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Processa mensagem recebida em grupo WhatsApp do Agêntico via Assistente com tool-calling."""
    try:
        from src.slices.dev_tasks.whatsapp_channel import process_agentic_whatsapp_group_message
    except ImportError:
        return {"status": "slice_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        result = await process_agentic_whatsapp_group_message(
            session=session,
            workspace_id=uuid.UUID(workspace_id),
            instance_id=uuid.UUID(instance_id),
            group_jid=group_jid,
            payload=payload,
        )
        await session.commit()
        return result


async def sync_storage_file_to_cloud_task(
    ctx: dict[str, Any],
    file_id: str,
) -> dict[str, Any]:
    """Sincroniza aditivamente um único arquivo local do Cofre /arq para o Google Drive."""
    from src.config import settings

    if not settings.STORAGE_CLOUD_ENABLED:
        return {"status": "disabled"}

    try:
        from src.slices.storage.cloud_tier import (
            get_cloud_tier_driver,
            get_or_create_cloud_policy,
            sync_file_to_cloud,
        )
        from src.slices.storage.models import StoredFile
    except ImportError:
        return {"status": "slice_unavailable"}

    driver = get_cloud_tier_driver(require_enabled=True)
    if driver is None:
        return {"status": "driver_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        stored = await session.get(StoredFile, uuid.UUID(file_id))
        if stored is None or stored.is_trashed or stored.workspace_id is None:
            return {"status": "skipped"}
        policy = await get_or_create_cloud_policy(session, stored.workspace_id)
        if not policy.enabled:
            return {"status": "policy_disabled"}
        ok = await sync_file_to_cloud(session, stored, policy, driver)
        await session.commit()
        return {"status": "synced" if ok else "failed", "file_id": file_id}


async def sweep_storage_cloud_sync_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Varredura periódica: envia aditivamente arquivos locais pendentes para o Google Drive."""
    from sqlalchemy import select

    from src.config import settings

    if not settings.STORAGE_CLOUD_ENABLED:
        return {"status": "disabled"}

    try:
        from src.slices.storage.cloud_tier import (
            get_cloud_tier_driver,
            get_or_create_cloud_policy,
            sync_pending_workspace_files,
        )
        from src.slices.workspaces.models import Workspace
    except ImportError:
        return {"status": "slice_unavailable"}

    driver = get_cloud_tier_driver(require_enabled=True)
    if driver is None:
        return {"status": "driver_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    started = time.monotonic()
    total_synced = 0
    total_failed = 0
    async with session_maker() as session:
        ws_ids = list((await session.execute(select(Workspace.id))).scalars().all())
        for ws_id in ws_ids:
            remaining = CLOUD_SYNC_TIME_BUDGET_S - (time.monotonic() - started)
            if remaining <= 0:
                break
            policy = await get_or_create_cloud_policy(session, ws_id)
            if not policy.enabled or not policy.auto_sync_enabled:
                continue
            res = await sync_pending_workspace_files(
                session, ws_id, limit=CLOUD_SYNC_BATCH_LIMIT, driver=driver, time_budget_s=remaining
            )
            total_synced += res.succeeded
            total_failed += res.failed
    return {"status": "ok", "synced": total_synced, "failed": total_failed}


async def sweep_storage_cloud_offload_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Varredura diária: libera cópia local (mantendo miniaturas) de arquivos inativos > N dias confirmados no Drive."""
    from sqlalchemy import select

    from src.config import settings

    if not settings.STORAGE_CLOUD_ENABLED:
        return {"status": "disabled"}

    try:
        from src.slices.storage.cloud_tier import (
            get_cloud_tier_driver,
            get_or_create_cloud_policy,
            offload_inactive_workspace_files,
        )
        from src.slices.workspaces.models import Workspace
    except ImportError:
        return {"status": "slice_unavailable"}

    driver = get_cloud_tier_driver(require_enabled=True)
    if driver is None:
        return {"status": "driver_unavailable"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    total_offloaded = 0
    total_bytes_freed = 0
    async with session_maker() as session:
        ws_ids = list((await session.execute(select(Workspace.id))).scalars().all())
        for ws_id in ws_ids:
            policy = await get_or_create_cloud_policy(session, ws_id)
            if not policy.enabled or not policy.auto_offload_enabled:
                continue
            res = await offload_inactive_workspace_files(session, ws_id, limit=200, driver=driver)
            total_offloaded += res.succeeded
            total_bytes_freed += res.bytes_freed
    return {"status": "ok", "offloaded": total_offloaded, "bytes_freed": total_bytes_freed}


async def reconcile_whatsapp_gateway_cache_task(ctx: dict[str, Any]) -> dict[str, Any]:
    """Cron diário: ingere no acervo e remove do cache do gateway só as mídias com cópia confirmada (> 7 dias)."""
    try:
        from src.slices.whatsapp.gateway_cache_reconcile import (
            get_candidate_gateway_cache_roots,
            reconcile_gateway_cache,
        )
    except ImportError:
        return {"status": "slice_unavailable"}

    roots = [root for root in get_candidate_gateway_cache_roots() if root.is_dir()]
    if not roots:
        return {"status": "no_cache_root"}

    session_maker = ctx.get("session_maker", AsyncSessionLocal)
    async with session_maker() as session:
        report = await reconcile_gateway_cache(
            session, roots, ingest=True, cleanup=True, min_age_days=GATEWAY_CACHE_MIN_AGE_DAYS
        )
    summary = report.as_dict()
    if report.delete_failed or report.ingest_failed:
        logger.warning(f"[GatewayCache] Conciliação com falhas: {summary}")
    else:
        logger.info(f"[GatewayCache] Conciliação concluída: {summary}")
    return {"status": "ok", **summary}
