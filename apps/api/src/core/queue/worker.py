from typing import Any

from arq.connections import RedisSettings
from arq.cron import cron
from loguru import logger

from src.config import settings
from src.core.database import AsyncSessionLocal
from src.core.queue.tasks import (
    cleanup_revoked_tokens,
    dispatch_dev_task_whatsapp_notification_task,
    dispatch_webhook_task,
    dispatch_whatsapp_instance_webhook_task,
    process_agentic_whatsapp_group_message_task,
    process_subscription_renewal,
    purge_expired_logs_task,
    reconcile_whatsapp_gateway_cache_task,
    record_audit_log_task,
    record_system_incident_task,
    rescue_pending_whatsapp_media_sweep,
    rescue_whatsapp_pending_media_task,
    run_carroz_external_source_sync_task,
    run_toolbox_conta_azul_import_batch_task,
    run_toolbox_email_import_batch_task,
    send_transactional_email,
    sweep_auto_dispatch_and_timeouts_task,
    sweep_carroz_daily_external_syncs_task,
    sweep_inactive_conversa_sessions,
    sweep_stalled_toolbox_imports_task,
    sweep_storage_cloud_offload_task,
    sweep_storage_cloud_sync_task,
    sync_storage_file_to_cloud_task,
)


async def startup(ctx: dict[str, Any]) -> None:
    ctx["session_maker"] = AsyncSessionLocal
    logger.info("[Worker] Arq Background Worker iniciado com sucesso.")


async def shutdown(ctx: dict[str, Any]) -> None:
    logger.info("[Worker] Arq Background Worker finalizado.")


class WorkerSettings:
    """Configurações do processo Worker do Arq (executado via 'arq src.core.queue.worker.WorkerSettings')."""

    functions = [
        send_transactional_email,
        process_subscription_renewal,
        cleanup_revoked_tokens,
        purge_expired_logs_task,
        record_audit_log_task,
        record_system_incident_task,
        dispatch_webhook_task,
        dispatch_whatsapp_instance_webhook_task,
        rescue_whatsapp_pending_media_task,
        rescue_pending_whatsapp_media_sweep,
        sweep_inactive_conversa_sessions,
        run_toolbox_conta_azul_import_batch_task,
        run_toolbox_email_import_batch_task,
        sweep_stalled_toolbox_imports_task,
        sweep_auto_dispatch_and_timeouts_task,
        sweep_carroz_daily_external_syncs_task,
        run_carroz_external_source_sync_task,
        dispatch_dev_task_whatsapp_notification_task,
        process_agentic_whatsapp_group_message_task,
        sync_storage_file_to_cloud_task,
        sweep_storage_cloud_sync_task,
        sweep_storage_cloud_offload_task,
        reconcile_whatsapp_gateway_cache_task,
    ]

    # Tarefa cron diária às 03:00 UTC + sweeps periódicos (mídias, conversas, toolbox, nuvem e DevTasks watchdog)
    cron_jobs = [
        cron(cleanup_revoked_tokens, hour=3, minute=0),
        cron(purge_expired_logs_task, hour=3, minute=30),
        cron(sweep_storage_cloud_offload_task, hour=4, minute=15),
        cron(reconcile_whatsapp_gateway_cache_task, hour=4, minute=45, timeout=1800),
        cron(sweep_carroz_daily_external_syncs_task, hour=6, minute=0),
        cron(rescue_pending_whatsapp_media_sweep, minute={0, 15, 30, 45}),
        cron(sweep_storage_cloud_sync_task, minute={10, 25, 40, 55}),
        cron(sweep_inactive_conversa_sessions, minute={5, 20, 35, 50}),
        cron(sweep_stalled_toolbox_imports_task, minute={2, 7, 12, 17, 22, 27, 32, 37, 42, 47, 52, 57}),
        cron(sweep_auto_dispatch_and_timeouts_task, minute=None),
    ]

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    on_startup = startup
    on_shutdown = shutdown
    burst = settings.WORKER_BURST
    max_jobs = 10
    job_timeout = 300  # 5 minutos por job
