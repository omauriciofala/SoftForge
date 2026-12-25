"""Motor de Tiering Local <-> Google Drive (60 dias), Re-hidratação e Layout Canônico (ADR-0022).

Regras pétreas:
1. Operações remotas são 100% ADITIVAS: este módulo não possui método de exclusão no Google Drive.
2. Offload local->nuvem só remove o original local após confirmação explícita de presença e tamanho no Drive (`stat`).
3. Miniaturas WebP (`thumbs/...`) permanecem sempre locais para navegação instantânea.
4. Leitura de qualquer arquivo `cloud_only` dispara re-hidratação transparente e reinicia o ciclo de inatividade.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import time
import uuid
from datetime import UTC, timedelta
from typing import Any, Protocol

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.slices.storage.core_io import (
    _resolve_workspace_storage_segment,
    _utcnow,
    build_canonical_storage_path,
    build_canonical_thumbnail_path,
    delete_bytes,
    format_file_code,
    get_local_storage_root,
    get_stored_file,
    is_pdf_file,
    process_file_thumbnail_and_metadata,
    resolve_host_repository_path,
    sanitize_filename,
)
from src.slices.storage.models import StorageCloudPolicy, StoredFile
from src.slices.storage.schemas import (
    StorageCloudActionSummary,
    StorageCloudPolicyResponse,
    StorageCloudPolicyUpdateRequest,
    StorageCloudStatusResponse,
)

_CANONICAL_PATH_RE = re.compile(r"^ws/[a-z0-9_-]+/\d{4}/\d{2}/ARQ-[A-Z0-9]+_")
_ACCESS_TOUCH_THROTTLE = timedelta(hours=6)
# Aviso que tira o arquivo da fila de retirada: imagem/PDF sem miniatura possível fica sempre local
OFFLOAD_THUMBNAIL_ERROR = "Miniatura não pôde ser gerada; original mantido localmente."


class CloudTierDriver(Protocol):
    """Interface plugável de armazenamento em nuvem (somente operações aditivas e leitura)."""

    provider_name: str

    async def healthcheck(self) -> tuple[bool, str]:
        """Verifica conectividade com o provedor/serviço de nuvem."""
        ...

    async def upload_local_file(
        self,
        local_rel_path: str,
        remote_base: str,
        remote_rel_path: str | None = None,
    ) -> dict[str, Any]:
        """Copia aditivamente um arquivo local para o destino remoto e retorna metadados confirmados."""
        ...

    async def stat_remote_file(
        self,
        remote_rel_path: str,
        remote_base: str,
    ) -> dict[str, Any] | None:
        """Consulta existência e tamanho do arquivo no destino remoto (`None` se ausente)."""
        ...

    async def download_to_local(
        self,
        remote_rel_path: str,
        remote_base: str,
        local_rel_path: str | None = None,
    ) -> bool:
        """Baixa um arquivo da nuvem para o caminho local dentro de `STORAGE_LOCAL_DIR`."""
        ...


class RcloneRcDriver:
    """Driver que reutiliza o `rclone` autenticado do host via `rclone rcd` HTTP RPC."""

    provider_name = "rclone_gdrive"

    def __init__(
        self,
        rc_url: str | None = None,
        rc_user: str | None = None,
        rc_pass: str | None = None,
        host_uploads_root: str | None = None,
    ) -> None:
        self.rc_url = (rc_url or settings.STORAGE_CLOUD_RCLONE_RC_URL or "").rstrip("/")
        self.rc_user = rc_user if rc_user is not None else settings.STORAGE_CLOUD_RCLONE_RC_USER
        self.rc_pass = rc_pass if rc_pass is not None else settings.STORAGE_CLOUD_RCLONE_RC_PASS
        self.host_uploads_root = (host_uploads_root or resolve_host_repository_path()).rstrip("/")

    def _auth(self) -> tuple[str, str] | None:
        if self.rc_user or self.rc_pass:
            return (self.rc_user, self.rc_pass)
        return None

    async def _post_rc(self, endpoint: str, payload: dict[str, Any], *, timeout: float = 120.0) -> dict[str, Any]:
        if not self.rc_url:
            raise AppException(
                message="URL do serviço rclone rcd não configurada (STORAGE_CLOUD_RCLONE_RC_URL).",
                status_code=503,
                code="CLOUD_DRIVER_UNCONFIGURED",
            )
        async with httpx.AsyncClient(base_url=self.rc_url, auth=self._auth(), timeout=timeout) as client:
            resp = await client.post(endpoint, json=payload)
            if resp.status_code >= 400:
                detail = resp.text[:300]
                raise AppException(
                    message=f"Falha na comunicação com rclone rcd ({resp.status_code}): {detail}",
                    status_code=502,
                    code="CLOUD_DRIVER_ERROR",
                )
            data = resp.json() if resp.content else {}
            return data if isinstance(data, dict) else {}

    async def healthcheck(self) -> tuple[bool, str]:
        if not self.rc_url:
            return False, "STORAGE_CLOUD_RCLONE_RC_URL não configurado."
        try:
            await self._post_rc("/rc/noop", {}, timeout=5.0)
            return True, f"Conectado ao rclone rcd ({self.rc_url})."
        except Exception as exc:
            return False, str(exc)

    async def stat_remote_file(
        self,
        remote_rel_path: str,
        remote_base: str,
    ) -> dict[str, Any] | None:
        clean_rel = remote_rel_path.strip().lstrip("/")
        clean_base = remote_base.strip().rstrip("/")
        if not clean_rel or not clean_base:
            return None
        try:
            data = await self._post_rc(
                "/operations/stat",
                {"fs": clean_base, "remote": clean_rel},
                timeout=30.0,
            )
        except AppException as exc:
            msg = str(exc.message).lower()
            if "not found" in msg or "object not found" in msg or "404" in msg:
                return None
            raise
        item = data.get("item")
        if not isinstance(item, dict):
            return None
        if item.get("IsDir"):
            return None
        return {
            "exists": True,
            "size": int(item.get("Size") or 0),
            "mod_time": item.get("ModTime"),
            "hashes": item.get("Hashes") or {},
        }

    async def upload_local_file(
        self,
        local_rel_path: str,
        remote_base: str,
        remote_rel_path: str | None = None,
    ) -> dict[str, Any]:
        clean_local = local_rel_path.strip().lstrip("/")
        clean_remote = (remote_rel_path or clean_local).strip().lstrip("/")
        clean_base = remote_base.strip().rstrip("/")
        await self._post_rc(
            "/operations/copyfile",
            {
                "srcFs": self.host_uploads_root,
                "srcRemote": clean_local,
                "dstFs": clean_base,
                "dstRemote": clean_remote,
            },
            timeout=300.0,
        )
        stat_info = await self.stat_remote_file(clean_remote, clean_base)
        if not stat_info or not stat_info.get("exists"):
            raise AppException(
                message=f"Arquivo enviado ao Google Drive, mas não confirmado em stat(): {clean_remote}",
                status_code=502,
                code="CLOUD_STAT_FAILED",
            )
        return stat_info

    async def download_to_local(
        self,
        remote_rel_path: str,
        remote_base: str,
        local_rel_path: str | None = None,
    ) -> bool:
        clean_remote = remote_rel_path.strip().lstrip("/")
        clean_local = (local_rel_path or clean_remote).strip().lstrip("/")
        clean_base = remote_base.strip().rstrip("/")
        root = get_local_storage_root()
        target = (root / clean_local).resolve()
        if not target.is_relative_to(root):
            raise AppException(message="Caminho de hidratação inválido.", status_code=400)
        target.parent.mkdir(parents=True, exist_ok=True)
        await self._post_rc(
            "/operations/copyfile",
            {
                "srcFs": clean_base,
                "srcRemote": clean_remote,
                "dstFs": self.host_uploads_root,
                "dstRemote": clean_local,
            },
            timeout=300.0,
        )
        return target.is_file() and target.stat().st_size > 0


_TEST_CLOUD_DRIVER_OVERRIDE: CloudTierDriver | None = None


def set_cloud_tier_driver_for_tests(driver: CloudTierDriver | None) -> None:
    """Injeta um driver falso/mockado para testes automatizados isolados."""
    global _TEST_CLOUD_DRIVER_OVERRIDE
    _TEST_CLOUD_DRIVER_OVERRIDE = driver


def get_cloud_tier_driver(*, require_enabled: bool = True) -> CloudTierDriver | None:
    """Retorna o driver ativo de armazenamento em nuvem (ou `None` quando desabilitado)."""
    if _TEST_CLOUD_DRIVER_OVERRIDE is not None:
        return _TEST_CLOUD_DRIVER_OVERRIDE
    if require_enabled and not settings.STORAGE_CLOUD_ENABLED:
        return None
    if not settings.STORAGE_CLOUD_RCLONE_RC_URL:
        return None
    return RcloneRcDriver()


def resolve_effective_remote_base(policy: StorageCloudPolicy | None = None) -> str:
    """Resolve o destino remoto efetivo no Google Drive (workspace override ou default do ambiente)."""
    raw = (policy.remote_base if policy and policy.remote_base else "") or settings.STORAGE_CLOUD_REMOTE_BASE
    return raw.strip().rstrip("/")


async def get_or_create_cloud_policy(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> StorageCloudPolicy:
    """Obtém ou cria a política de retenção/nuvem do Workspace."""
    stmt = select(StorageCloudPolicy).where(StorageCloudPolicy.workspace_id == workspace_id).limit(1)
    policy = (await session.execute(stmt)).scalar_one_or_none()
    if policy is None:
        policy = StorageCloudPolicy(
            workspace_id=workspace_id,
            enabled=True,
            provider=settings.STORAGE_CLOUD_PROVIDER or "rclone_gdrive",
            remote_base=None,
            retention_days=max(1, int(settings.STORAGE_CLOUD_RETENTION_DAYS or 60)),
            auto_sync_enabled=True,
            auto_offload_enabled=True,
            last_run_summary_json={},
        )
        session.add(policy)
        await session.commit()
        await session.refresh(policy)
    return policy


def map_cloud_policy_to_response(policy: StorageCloudPolicy) -> StorageCloudPolicyResponse:
    return StorageCloudPolicyResponse(
        workspace_id=policy.workspace_id,
        enabled=bool(policy.enabled),
        provider=policy.provider,
        remote_base=policy.remote_base,
        effective_remote_base=resolve_effective_remote_base(policy),
        retention_days=int(policy.retention_days or 60),
        auto_sync_enabled=bool(policy.auto_sync_enabled),
        auto_offload_enabled=bool(policy.auto_offload_enabled),
        last_sync_run_at=policy.last_sync_run_at,
        last_offload_run_at=policy.last_offload_run_at,
        last_run_summary_json=policy.last_run_summary_json if isinstance(policy.last_run_summary_json, dict) else {},
    )


async def update_cloud_policy(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: StorageCloudPolicyUpdateRequest,
) -> StorageCloudPolicyResponse:
    policy = await get_or_create_cloud_policy(session, workspace_id)
    data = req.model_dump(exclude_unset=True)
    if "enabled" in data and data["enabled"] is not None:
        policy.enabled = bool(data["enabled"])
    if "remote_base" in data:
        clean_rb = (data["remote_base"] or "").strip().rstrip("/")
        policy.remote_base = clean_rb or None
    if "retention_days" in data and data["retention_days"] is not None:
        policy.retention_days = max(1, int(data["retention_days"]))
    if "auto_sync_enabled" in data and data["auto_sync_enabled"] is not None:
        policy.auto_sync_enabled = bool(data["auto_sync_enabled"])
    if "auto_offload_enabled" in data and data["auto_offload_enabled"] is not None:
        policy.auto_offload_enabled = bool(data["auto_offload_enabled"])
    session.add(policy)
    await session.commit()
    await session.refresh(policy)
    return map_cloud_policy_to_response(policy)


async def get_cloud_status(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    driver: CloudTierDriver | None = None,
) -> StorageCloudStatusResponse:
    """Retorna diagnóstico completo de Local vs. Google Drive, elegíveis para offload (>N dias) e caminhos legados."""
    policy = await get_or_create_cloud_policy(session, workspace_id)
    active_driver = driver if driver is not None else get_cloud_tier_driver(require_enabled=False)
    driver_online = False
    driver_message = "Integração Google Drive desabilitada (STORAGE_CLOUD_ENABLED=false)."
    if active_driver is not None:
        if settings.STORAGE_CLOUD_ENABLED or driver is not None or _TEST_CLOUD_DRIVER_OVERRIDE is not None:
            driver_online, driver_message = await active_driver.healthcheck()
        else:
            ok_probe, msg_probe = await active_driver.healthcheck()
            driver_online = ok_probe
            driver_message = f"Modo passivo (STORAGE_CLOUD_ENABLED=false) · {msg_probe}"

    now = _utcnow()
    retention_days = max(1, int(policy.retention_days or settings.STORAGE_CLOUD_RETENTION_DAYS or 60))
    cutoff = now - timedelta(days=retention_days)

    rows = (
        await session.execute(
            select(
                StoredFile.storage_tier,
                StoredFile.file_size_bytes,
                StoredFile.pin_local,
                StoredFile.last_accessed_at,
                StoredFile.created_at,
                StoredFile.storage_path,
            ).where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.is_trashed.is_(False),
            )
        )
    ).all()

    local_cnt = local_bytes = 0
    synced_cnt = synced_bytes = 0
    cloud_cnt = cloud_bytes = 0
    pinned_cnt = 0
    eligible_cnt = eligible_bytes = 0
    legacy_cnt = 0

    for tier, sz, is_pinned, last_acc, cre_at, st_path in rows:
        t = (tier or "local").strip().lower()
        size_val = int(sz or 0)
        if is_pinned:
            pinned_cnt += 1
        if t == "synced":
            synced_cnt += 1
            synced_bytes += size_val
            ref_dt = last_acc or cre_at
            if ref_dt is not None:
                if ref_dt.tzinfo is None:
                    ref_dt = ref_dt.replace(tzinfo=UTC)
                if not is_pinned and ref_dt < cutoff:
                    eligible_cnt += 1
                    eligible_bytes += size_val
        elif t == "cloud_only":
            cloud_cnt += 1
            cloud_bytes += size_val
        else:
            local_cnt += 1
            local_bytes += size_val

        if st_path and t != "cloud_only" and not _CANONICAL_PATH_RE.match(st_path):
            legacy_cnt += 1

    return StorageCloudStatusResponse(
        cloud_enabled=bool((settings.STORAGE_CLOUD_ENABLED or _TEST_CLOUD_DRIVER_OVERRIDE is not None or driver is not None) and policy.enabled),
        driver_online=driver_online,
        driver_message=driver_message,
        policy=map_cloud_policy_to_response(policy),
        local_only_count=local_cnt,
        local_only_bytes=local_bytes,
        synced_count=synced_cnt,
        synced_bytes=synced_bytes,
        cloud_only_count=cloud_cnt,
        cloud_only_bytes=cloud_bytes,
        pinned_count=pinned_cnt,
        saved_local_bytes=cloud_bytes,
        eligible_offload_count=eligible_cnt,
        eligible_offload_bytes=eligible_bytes,
        legacy_layout_count=legacy_cnt,
    )


async def sync_file_to_cloud(
    session: AsyncSession,
    file: StoredFile,
    policy: StorageCloudPolicy,
    driver: CloudTierDriver,
) -> bool:
    """Copia aditivamente um `StoredFile` local para o Google Drive e confirma o tamanho remoto."""
    root = get_local_storage_root()
    local_target = (root / file.storage_path).resolve()
    if not local_target.is_relative_to(root) or not local_target.is_file():
        file.cloud_sync_error = "Arquivo local ausente no disco para envio ao Drive."
        session.add(file)
        return False

    remote_base = resolve_effective_remote_base(policy)
    if not remote_base:
        file.cloud_sync_error = "Destino remoto (remote_base) não configurado."
        session.add(file)
        return False

    try:
        stat_info = await driver.upload_local_file(
            local_rel_path=file.storage_path,
            remote_base=remote_base,
            remote_rel_path=file.storage_path,
        )
        remote_size = int(stat_info.get("size") or 0)
        local_size = local_target.stat().st_size
        if remote_size != local_size and remote_size != int(file.file_size_bytes or 0):
            file.cloud_sync_error = f"Tamanho remoto divergente ({remote_size} != {local_size})."
            session.add(file)
            return False

        now = _utcnow()
        file.storage_tier = "synced"
        file.cloud_provider = driver.provider_name
        file.cloud_remote_path = file.storage_path
        file.cloud_synced_at = now
        file.cloud_verified_size = remote_size
        file.cloud_sync_error = None
        if file.last_accessed_at is None:
            file.last_accessed_at = file.updated_at or file.created_at or now
        session.add(file)
        return True
    except Exception as exc:
        file.cloud_sync_error = str(exc)[:490]
        session.add(file)
        return False


async def sync_pending_workspace_files(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    limit: int = 100,
    driver: CloudTierDriver | None = None,
    time_budget_s: float | None = None,
) -> StorageCloudActionSummary:
    """Envia aditivamente ao Google Drive os arquivos locais ainda não sincronizados.

    Cada arquivo é confirmado no banco assim que enviado, e o lote para ao esgotar `time_budget_s`,
    deixando o restante para o próximo ciclo. Arquivos com erro anterior vão para o fim da fila.
    """
    started = time.monotonic()
    active_driver = driver if driver is not None else get_cloud_tier_driver(require_enabled=driver is None)
    if active_driver is None:
        return StorageCloudActionSummary(
            action="sync",
            message="Integração Google Drive desabilitada ou rclone rcd indisponível.",
        )

    policy = await get_or_create_cloud_policy(session, workspace_id)
    if not policy.enabled:
        return StorageCloudActionSummary(
            action="sync",
            message="Política de nuvem desativada para este workspace.",
        )

    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(False),
            or_(StoredFile.storage_tier == "local", StoredFile.storage_tier.is_(None)),
        )
        .order_by(StoredFile.cloud_sync_error.is_not(None), StoredFile.created_at.asc())
        .limit(max(1, min(limit, 500)))
    )
    candidates = list((await session.execute(stmt)).scalars().all())
    succeeded = failed = processed = 0
    errors: list[str] = []

    for fi in candidates:
        if time_budget_s is not None and time.monotonic() - started >= time_budget_s:
            break
        processed += 1
        ok = await sync_file_to_cloud(session, fi, policy, active_driver)
        await session.commit()
        if ok:
            succeeded += 1
        else:
            failed += 1
            if fi.cloud_sync_error and len(errors) < 10:
                errors.append(f"{format_file_code(fi)}: {fi.cloud_sync_error}")

    now = _utcnow()
    policy.last_sync_run_at = now
    policy.last_run_summary_json = {
        **(policy.last_run_summary_json or {}),
        "last_sync": {
            "at": now.isoformat(),
            "processed": processed,
            "succeeded": succeeded,
            "failed": failed,
        },
    }
    session.add(policy)
    await session.commit()

    return StorageCloudActionSummary(
        action="sync",
        processed=processed,
        succeeded=succeeded,
        failed=failed,
        errors=errors,
        message=f"Sincronização concluída: {succeeded} enviado(s), {failed} falha(s).",
    )


def _is_thumbnailable(fi: StoredFile) -> bool:
    return (fi.content_type or "").lower().startswith("image/") or is_pdf_file(fi.filename, fi.content_type)


def _local_file_exists(rel_path: str | None) -> bool:
    raw = (rel_path or "").strip().lstrip("/")
    if not raw:
        return False
    root = get_local_storage_root()
    target = (root / raw).resolve()
    return target.is_relative_to(root) and target.is_file()


async def ensure_local_thumbnail(session: AsyncSession, fi: StoredFile) -> bool | None:
    """Garante a miniatura local de imagem/PDF a partir do original local (ADR-0022).

    Retorna `None` quando o formato não gera miniatura, `True` quando ela existe no disco
    (já existia ou foi gerada agora) e `False` quando não pôde ser gerada. Nunca baixa do Drive.
    """
    if not _is_thumbnailable(fi):
        return None
    if _local_file_exists(fi.thumbnail_path):
        return True
    if not _local_file_exists(fi.storage_path):
        return False
    root = get_local_storage_root()
    try:
        data = await asyncio.to_thread((root / fi.storage_path.strip().lstrip("/")).read_bytes)
        w, h, thumb_path, extra_meta = await asyncio.to_thread(
            process_file_thumbnail_and_metadata,
            data,
            fi.content_type or "",
            fi.storage_path,
            fi.filename,
            format_file_code(fi),
        )
    except Exception:
        return False
    if not thumb_path or not _local_file_exists(thumb_path):
        return False
    fi.thumbnail_path = thumb_path
    if w and h and not (fi.width and fi.height):
        fi.width, fi.height = w, h
    if extra_meta:
        fi.metadata_json = {**(fi.metadata_json or {}), **extra_meta}
    session.add(fi)
    return True


async def backfill_missing_thumbnails(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID | None = None,
    apply: bool = False,
    limit: int = 0,
    commit_every: int = 50,
) -> dict[str, Any]:
    """Relata (ou gera com `apply`) miniaturas faltantes de imagens/PDFs com original local."""
    conds = [
        StoredFile.is_trashed.is_(False),
        StoredFile.storage_tier.in_(("local", "synced")),
        or_(
            StoredFile.content_type.ilike("image/%"),
            StoredFile.content_type.ilike("%pdf%"),
            StoredFile.filename.ilike("%.pdf"),
        ),
    ]
    if workspace_id is not None:
        conds.append(StoredFile.workspace_id == workspace_id)
    stmt = select(StoredFile).where(*conds).order_by(StoredFile.created_at.asc())
    rows = list((await session.execute(stmt)).scalars().all())
    report: dict[str, Any] = {
        "apply": apply,
        "checked": len(rows),
        "missing": 0,
        "without_original": 0,
        "generated": 0,
        "failed": 0,
        "failed_codes": [],
    }
    pending = 0
    for fi in rows:
        if _local_file_exists(fi.thumbnail_path):
            continue
        report["missing"] += 1
        if not _local_file_exists(fi.storage_path):
            report["without_original"] += 1
            continue
        if not apply:
            continue
        if limit and (report["generated"] + report["failed"]) >= limit:
            break
        ok = await ensure_local_thumbnail(session, fi)
        if ok:
            report["generated"] += 1
            pending += 1
        else:
            report["failed"] += 1
            if len(report["failed_codes"]) < 50:
                report["failed_codes"].append(format_file_code(fi))
        if pending >= commit_every:
            await session.commit()
            pending = 0
    if apply:
        await session.commit()
    return report


async def offload_inactive_workspace_files(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    retention_days: int | None = None,
    dry_run: bool = False,
    limit: int = 100,
    driver: CloudTierDriver | None = None,
) -> StorageCloudActionSummary:
    """Remove cópia local (preservando miniatura WebP) de arquivos inativos > N dias confirmados no Drive."""
    active_driver = driver if driver is not None else get_cloud_tier_driver(require_enabled=driver is None)
    if active_driver is None:
        return StorageCloudActionSummary(
            action="offload",
            dry_run=dry_run,
            message="Integração Google Drive desabilitada ou rclone rcd indisponível.",
        )

    policy = await get_or_create_cloud_policy(session, workspace_id)
    if not policy.enabled:
        return StorageCloudActionSummary(
            action="offload",
            dry_run=dry_run,
            message="Política de nuvem desativada para este workspace.",
        )

    eff_days = max(1, int(retention_days or policy.retention_days or settings.STORAGE_CLOUD_RETENTION_DAYS or 60))
    cutoff = _utcnow() - timedelta(days=eff_days)
    remote_base = resolve_effective_remote_base(policy)

    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(False),
            StoredFile.storage_tier == "synced",
            StoredFile.pin_local.is_(False),
            func.coalesce(StoredFile.last_accessed_at, StoredFile.created_at) < cutoff,
            or_(StoredFile.cloud_sync_error.is_(None), StoredFile.cloud_sync_error != OFFLOAD_THUMBNAIL_ERROR),
        )
        .order_by(func.coalesce(StoredFile.last_accessed_at, StoredFile.created_at).asc())
        .limit(max(1, min(limit, 500)))
    )
    candidates = list((await session.execute(stmt)).scalars().all())
    succeeded = skipped = failed = bytes_freed = 0
    errors: list[str] = []

    for fi in candidates:
        remote_rel = (fi.cloud_remote_path or fi.storage_path or "").strip()
        if not remote_rel:
            skipped += 1
            continue
        try:
            stat_info = await active_driver.stat_remote_file(remote_rel, remote_base)
            expected_size = int(fi.file_size_bytes or 0)
            if not stat_info or not stat_info.get("exists") or int(stat_info.get("size") or 0) != expected_size:
                skipped += 1
                msg = "Cópia no Drive ausente ou tamanho divergente; mantido localmente."
                if not dry_run:
                    fi.cloud_sync_error = msg
                    session.add(fi)
                if len(errors) < 10:
                    errors.append(f"{format_file_code(fi)}: {msg}")
                continue

            if dry_run:
                succeeded += 1
                bytes_freed += expected_size
                continue

            # Miniatura sempre local: gera a que faltar antes de apagar; imagem/PDF sem miniatura fica local
            if await ensure_local_thumbnail(session, fi) is False:
                skipped += 1
                fi.cloud_sync_error = OFFLOAD_THUMBNAIL_ERROR
                session.add(fi)
                if len(errors) < 10:
                    errors.append(f"{format_file_code(fi)}: {OFFLOAD_THUMBNAIL_ERROR}")
                continue

            # Remove APENAS o binário original local; NUNCA toca na miniatura WebP nem no Google Drive
            delete_bytes(fi.storage_path)
            fi.storage_tier = "cloud_only"
            fi.offloaded_at = _utcnow()
            fi.cloud_sync_error = None
            session.add(fi)
            succeeded += 1
            bytes_freed += expected_size
        except Exception as exc:
            failed += 1
            if len(errors) < 10:
                errors.append(f"{format_file_code(fi)}: {str(exc)[:180]}")

    if not dry_run:
        now = _utcnow()
        policy.last_offload_run_at = now
        policy.last_run_summary_json = {
            **(policy.last_run_summary_json or {}),
            "last_offload": {
                "at": now.isoformat(),
                "retention_days": eff_days,
                "processed": len(candidates),
                "succeeded": succeeded,
                "skipped": skipped,
                "failed": failed,
                "bytes_freed": bytes_freed,
            },
        }
        session.add(policy)
        await session.commit()

    prefix = "Simulação de offload" if dry_run else "Offload concluído"
    return StorageCloudActionSummary(
        action="offload",
        dry_run=dry_run,
        processed=len(candidates),
        succeeded=succeeded,
        skipped=skipped,
        failed=failed,
        bytes_freed=bytes_freed,
        errors=errors,
        message=f"{prefix} (> {eff_days} dias): {succeeded} liberado(s), {skipped} ignorado(s), {failed} falha(s).",
    )


async def ensure_file_local_hydrated(
    session: AsyncSession,
    file: StoredFile,
    *,
    touch_access: bool = True,
    driver: CloudTierDriver | None = None,
) -> StoredFile:
    """Garante disponibilidade local do arquivo (re-hidratando do Drive se `cloud_only`) e registra acesso."""
    root = get_local_storage_root()
    target = (root / file.storage_path).resolve()
    exists_local = target.is_relative_to(root) and target.is_file() and target.stat().st_size > 0
    now = _utcnow()

    if not exists_local and (file.storage_tier == "cloud_only" or file.cloud_remote_path):
        active_driver = driver if driver is not None else get_cloud_tier_driver(require_enabled=False)
        if active_driver is None:
            raise NotFoundException(
                message="Arquivo arquivado somente na nuvem e o serviço rclone/Drive não está disponível."
            )
        policy = (
            await get_or_create_cloud_policy(session, file.workspace_id)
            if file.workspace_id is not None
            else None
        )
        remote_base = resolve_effective_remote_base(policy)
        remote_rel = (file.cloud_remote_path or file.storage_path).strip()
        ok = await active_driver.download_to_local(
            remote_rel_path=remote_rel,
            remote_base=remote_base,
            local_rel_path=file.storage_path,
        )
        if not ok or not target.is_file():
            raise AppException(
                message="Falha ao restaurar arquivo da nuvem (Google Drive) para o disco local.",
                status_code=502,
                code="CLOUD_HYDRATION_FAILED",
            )
        file.storage_tier = "synced"
        file.offloaded_at = None
        file.last_accessed_at = now
        file.cloud_sync_error = None
        session.add(file)
        await session.commit()
        return file

    if touch_access:
        last_acc = file.last_accessed_at
        if last_acc is not None and last_acc.tzinfo is None:
            last_acc = last_acc.replace(tzinfo=UTC)
        if last_acc is None or (now - last_acc) > _ACCESS_TOUCH_THROTTLE:
            file.last_accessed_at = now
            session.add(file)
            await session.commit()

    return file


async def set_file_pin_local(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    pin_local: bool,
) -> StoredFile:
    """Fixa ou desfixa um arquivo localmente (impedindo ou liberando offload após 60 dias)."""
    file = await get_stored_file(session, file_id)
    if file.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não encontrado no workspace.")
    file.pin_local = bool(pin_local)
    if pin_local and file.storage_tier == "cloud_only":
        file = await ensure_file_local_hydrated(session, file, touch_access=True)
    else:
        session.add(file)
        await session.commit()
    return await get_stored_file(session, file.id)


async def migrate_workspace_files_to_canonical_layout(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    dry_run: bool = False,
    limit: int = 200,
) -> StorageCloudActionSummary:
    """Migra de forma idempotente arquivos com caminhos antigos para `ws/<slug>/AAAA/MM/<ARQ-XXXX>_<nome>`."""
    ws_segment = await _resolve_workspace_storage_segment(session, workspace_id)
    root = get_local_storage_root()

    stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.is_trashed.is_(False),
        )
        .order_by(StoredFile.created_at.asc())
        .limit(max(1, min(limit * 3, 1500)))
    )
    all_candidates = list((await session.execute(stmt)).scalars().all())

    processed = succeeded = skipped = failed = 0
    errors: list[str] = []

    for fi in all_candidates:
        if processed >= limit:
            break
        old_rel = (fi.storage_path or "").strip()
        old_thumb_rel = (fi.thumbnail_path or "").strip()
        needs_file_move = bool(old_rel and not _CANONICAL_PATH_RE.match(old_rel))
        expected_thumb_prefix = "thumbs/"
        needs_thumb_move = bool(old_thumb_rel and not old_thumb_rel.startswith(expected_thumb_prefix))

        if not needs_file_move and not needs_thumb_move:
            continue

        processed += 1
        if fi.storage_tier == "cloud_only" and needs_file_move:
            skipped += 1
            continue

        file_code = format_file_code(fi)
        if not fi.code:
            fi.code = file_code

        clean_name = sanitize_filename(fi.filename or "arquivo")
        new_rel = (
            build_canonical_storage_path(ws_segment, file_code, clean_name, ref_dt=fi.created_at)
            if needs_file_move
            else old_rel
        )
        new_thumb_rel = (
            build_canonical_thumbnail_path(new_rel, file_code=file_code)
            if old_thumb_rel and (needs_file_move or needs_thumb_move)
            else old_thumb_rel
        )

        if dry_run:
            succeeded += 1
            continue

        try:
            if needs_file_move:
                src = (root / old_rel).resolve()
                dst = (root / new_rel).resolve()
                if not src.is_relative_to(root) or not dst.is_relative_to(root):
                    raise AppException(message="Caminho fora do storage root.", status_code=400)
                if src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        shutil.move(str(src), str(dst))
                    else:
                        src.unlink()
                    fi.storage_path = new_rel
                    # Se já estava sincronizado no caminho antigo, marca local para replicar no caminho novo
                    if fi.storage_tier == "synced" and fi.cloud_remote_path != new_rel:
                        fi.storage_tier = "local"
                else:
                    skipped += 1
                    continue

            if new_thumb_rel and old_thumb_rel and new_thumb_rel != old_thumb_rel:
                src_t = (root / old_thumb_rel).resolve()
                dst_t = (root / new_thumb_rel).resolve()
                if src_t.is_relative_to(root) and dst_t.is_relative_to(root) and src_t.is_file():
                    dst_t.parent.mkdir(parents=True, exist_ok=True)
                    if not dst_t.exists():
                        shutil.move(str(src_t), str(dst_t))
                    else:
                        src_t.unlink()
                    fi.thumbnail_path = new_thumb_rel

            session.add(fi)
            succeeded += 1
        except Exception as exc:
            failed += 1
            if len(errors) < 10:
                errors.append(f"{file_code}: {str(exc)[:180]}")

    if not dry_run:
        await session.commit()

    prefix = "Simulação de migração" if dry_run else "Migração de layout concluída"
    return StorageCloudActionSummary(
        action="migrate_layout",
        dry_run=dry_run,
        processed=processed,
        succeeded=succeeded,
        skipped=skipped,
        failed=failed,
        errors=errors,
        message=f"{prefix}: {succeeded} migrado(s), {skipped} ignorado(s), {failed} erro(s).",
    )
