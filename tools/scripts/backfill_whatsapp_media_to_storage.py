#!/usr/bin/env python3
"""Backfill idempotente de mídias históricas do WhatsApp (`whatsapp-media/`) para o Hub Único `stored_files` (ADR-0008).

Execução recomendada dentro do container da API:
  docker exec -i softforge-prod-api python - --dry-run < tools/scripts/backfill_whatsapp_media_to_storage.py
  docker exec -i softforge-prod-api python - --cleanup-gateway-files < tools/scripts/backfill_whatsapp_media_to_storage.py
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import logging
import sys
import uuid
from pathlib import Path
from typing import Any

# Garante que `src.*` seja importável tanto dentro do container (/app) quanto no host (apps/api)
for cand in (Path("/app"), Path(__file__).resolve().parent.parent.parent / "apps" / "api"):
    if (cand / "src").is_dir() and str(cand) not in sys.path:
        sys.path.insert(0, str(cand))

logger = logging.getLogger(__name__)


def _resolve_disk_file(
    media_roots: list[Path],
    instance_id: uuid.UUID | None,
    gw_fname: str | None,
) -> Path | None:
    if not instance_id or not gw_fname:
        return None
    for root in media_roots:
        try:
            resolved_root = root.resolve()
            cand = (resolved_root / str(instance_id) / gw_fname).resolve()
            if cand.is_relative_to(resolved_root) and cand.is_file():
                return cand
        except Exception:
            continue
    return None


async def run_backfill(
    dry_run: bool = False,
    cleanup_gateway_files: bool = False,
    session_factory: Any = None,
) -> dict[str, int]:
    from sqlalchemy import select

    from src.core.database import AsyncSessionLocal
    from src.core.discovery import iter_slice_modules

    list(iter_slice_modules("models"))
    from src.slices.conversa.models import (
        ConversaContact,
        ConversaThread,
        ConversaThreadMessage,
        ConversaWhatsAppGroup,
        ConversaWhatsAppGroupMessage,
    )
    from src.slices.storage.models import StoredFile
    from src.slices.storage.service import build_download_url, ingest_or_link_module_file
    from src.slices.whatsapp.media_storage_bridge import (
        bridge_whatsapp_media_to_storage,
        get_candidate_whatsapp_media_roots,
        guess_media_mime,
        parse_gateway_media_locator,
    )
    from src.slices.whatsapp.models import (
        WhatsAppConversation,
        WhatsAppInstance,
        WhatsAppMessage,
    )
    from src.slices.workspaces.models import Workspace

    stats = {
        "thread_messages_migrated": 0,
        "group_messages_migrated": 0,
        "whatsapp_messages_migrated": 0,
        "disk_orphans_ingested": 0,
        "gateway_files_cleaned": 0,
        "errors_skipped": 0,
    }
    media_roots = get_candidate_whatsapp_media_roots()
    referenced_disk_files: set[Path] = set()
    cleanable_disk_files: set[Path] = set()
    migrated_gw_urls_by_ws: dict[uuid.UUID, dict[str, str]] = {}

    factory = session_factory or AsyncSessionLocal
    async with factory() as session:
        # 0. Carrega mídias já ingeridas anteriormente em `stored_files` para idempotência total
        existing_sf_rows = (
            await session.execute(
                select(
                    StoredFile.id,
                    StoredFile.workspace_id,
                    StoredFile.checksum_sha256,
                    StoredFile.metadata_json,
                ).where(
                    StoredFile.workspace_id.is_not(None),
                    StoredFile.is_trashed.is_(False),
                )
            )
        ).all()
        for sf_id, sf_ws, sf_hash, sf_meta in existing_sf_rows:
            if not sf_ws or not isinstance(sf_meta, dict):
                continue
            dl = build_download_url(sf_id, sf_hash)
            ws_map = migrated_gw_urls_by_ws.setdefault(sf_ws, {})
            single_gw = str(sf_meta.get("gateway_filename") or "").strip()
            if single_gw:
                ws_map[single_gw] = dl
            for gname in sf_meta.get("gateway_filenames") or []:
                if gname:
                    ws_map[str(gname).strip()] = dl

        # 1. Mensagens 1:1 no App Conversa
        tm_rows = (
            await session.execute(
                select(ConversaThreadMessage, ConversaThread, ConversaContact)
                .join(ConversaThread, ConversaThread.id == ConversaThreadMessage.thread_id)
                .join(ConversaContact, ConversaContact.id == ConversaThread.contact_id)
                .where(
                    ConversaThreadMessage.media_url.is_not(None),
                    ~ConversaThreadMessage.media_url.like("/api/v1/storage/files/%"),
                )
            )
        ).all()

        for msg, thread, contact in tm_rows:
            eff_inst, gw_fname = parse_gateway_media_locator(None, msg.media_url)
            disk_fp = _resolve_disk_file(media_roots, eff_inst, gw_fname)
            if disk_fp:
                referenced_disk_files.add(disk_fp)
            if dry_run:
                if disk_fp or (gw_fname and gw_fname in migrated_gw_urls_by_ws.get(msg.workspace_id, {})):
                    stats["thread_messages_migrated"] += 1
                continue
            try:
                async with session.begin_nested():
                    _, dl_url, _ = await bridge_whatsapp_media_to_storage(
                        session=session,
                        workspace_id=msg.workspace_id,
                        instance_id=eff_inst,
                        media_type=msg.message_type,
                        raw_media_url=msg.media_url,
                        media_mimetype=msg.media_mime_type,
                        context_group="direct",
                        context_id=str(thread.id),
                        context_label=contact.name,
                        target_route=f"/crm/inbox?thread={thread.id}",
                        external_ref=msg.external_id or f"tm_{msg.id}",
                        sender_name=msg.sender_name or contact.name,
                        caption=msg.body if msg.message_type != "text" else None,
                        occurred_at=msg.created_at,
                        whatsapp_contact_id=contact.id,
                        contact_phone=contact.phone or contact.wa_identity,
                        cleanup_gateway_disk_copy=False,
                    )
                    if dl_url:
                        msg.media_url = dl_url
                        session.add(msg)
                        stats["thread_messages_migrated"] += 1
                        if gw_fname:
                            migrated_gw_urls_by_ws.setdefault(msg.workspace_id, {})[gw_fname] = dl_url
                        if disk_fp:
                            cleanable_disk_files.add(disk_fp)
            except Exception as exc:
                logger.warning(f"[Backfill] Falha ao migrar ConversaThreadMessage {msg.id}: {exc}")
                stats["errors_skipped"] += 1

        # 2. Mensagens de Grupos no App Conversa
        gm_rows = (
            await session.execute(
                select(ConversaWhatsAppGroupMessage, ConversaWhatsAppGroup)
                .join(
                    ConversaWhatsAppGroup,
                    ConversaWhatsAppGroup.id == ConversaWhatsAppGroupMessage.group_id,
                )
                .where(
                    ConversaWhatsAppGroupMessage.media_url.is_not(None),
                    ~ConversaWhatsAppGroupMessage.media_url.like("/api/v1/storage/files/%"),
                )
            )
        ).all()

        for gmsg, grp in gm_rows:
            eff_inst, gw_fname = parse_gateway_media_locator(None, gmsg.media_url)
            disk_fp = _resolve_disk_file(media_roots, eff_inst, gw_fname)
            if disk_fp:
                referenced_disk_files.add(disk_fp)
            if dry_run:
                if disk_fp or (gw_fname and gw_fname in migrated_gw_urls_by_ws.get(gmsg.workspace_id, {})):
                    stats["group_messages_migrated"] += 1
                continue
            try:
                async with session.begin_nested():
                    _, dl_url, _ = await bridge_whatsapp_media_to_storage(
                        session=session,
                        workspace_id=gmsg.workspace_id,
                        instance_id=eff_inst,
                        media_type=gmsg.message_type,
                        raw_media_url=gmsg.media_url,
                        context_group="groups",
                        context_id=grp.group_jid,
                        context_label=grp.subject,
                        target_route=f"/crm/grupos?group={grp.id}",
                        external_ref=gmsg.external_id or f"gm_{gmsg.id}",
                        sender_name=gmsg.sender_name,
                        caption=gmsg.body if gmsg.message_type != "text" else None,
                        occurred_at=gmsg.created_at,
                        contact_phone=gmsg.sender_phone,
                        cleanup_gateway_disk_copy=False,
                    )
                    if dl_url:
                        gmsg.media_url = dl_url
                        session.add(gmsg)
                        stats["group_messages_migrated"] += 1
                        if gw_fname:
                            migrated_gw_urls_by_ws.setdefault(gmsg.workspace_id, {})[gw_fname] = dl_url
                        if disk_fp:
                            cleanable_disk_files.add(disk_fp)
            except Exception as exc:
                logger.warning(f"[Backfill] Falha ao migrar ConversaWhatsAppGroupMessage {gmsg.id}: {exc}")
                stats["errors_skipped"] += 1

        # 3. Mensagens da fatia base WhatsApp (reaproveitando URL já migrada nas etapas 1/2 sem duplicar subpastas)
        wm_rows = (
            await session.execute(
                select(WhatsAppMessage, WhatsAppConversation)
                .outerjoin(
                    WhatsAppConversation,
                    WhatsAppConversation.id == WhatsAppMessage.conversation_id,
                )
                .where(
                    WhatsAppMessage.media_url.is_not(None),
                    ~WhatsAppMessage.media_url.like("/api/v1/storage/files/%"),
                )
            )
        ).all()

        for wmsg, wconv in wm_rows:
            eff_inst, gw_fname = parse_gateway_media_locator(wmsg.instance_id, wmsg.media_url)
            disk_fp = _resolve_disk_file(media_roots, eff_inst, gw_fname)
            if disk_fp:
                referenced_disk_files.add(disk_fp)

            existing_ws_url = (
                migrated_gw_urls_by_ws.get(wmsg.workspace_id, {}).get(gw_fname)
                if gw_fname
                else None
            )
            if dry_run:
                if existing_ws_url or disk_fp:
                    stats["whatsapp_messages_migrated"] += 1
                continue

            if existing_ws_url:
                wmsg.media_url = existing_ws_url
                session.add(wmsg)
                stats["whatsapp_messages_migrated"] += 1
                continue

            phone_val = wconv.contact_phone if wconv else (wmsg.from_phone if wmsg.direction == "inbound" else wmsg.to_phone)
            label_val = (wconv.contact_name if wconv else None) or phone_val or "WhatsApp"
            try:
                async with session.begin_nested():
                    _, dl_url, _ = await bridge_whatsapp_media_to_storage(
                        session=session,
                        workspace_id=wmsg.workspace_id,
                        instance_id=wmsg.instance_id,
                        media_type=wmsg.media_type or "document",
                        raw_media_url=wmsg.media_url,
                        media_filename=wmsg.media_filename,
                        media_mimetype=wmsg.media_mimetype,
                        context_group="direct",
                        context_id=str(wconv.id) if wconv else str(wmsg.instance_id),
                        context_label=label_val,
                        target_route="/crm/inbox",
                        external_ref=f"wamsg_{wmsg.id}",
                        sender_name=label_val,
                        caption=wmsg.caption or wmsg.content,
                        occurred_at=wmsg.created_at,
                        contact_phone=phone_val,
                        cleanup_gateway_disk_copy=False,
                    )
                    if dl_url:
                        wmsg.media_url = dl_url
                        session.add(wmsg)
                        stats["whatsapp_messages_migrated"] += 1
                        if gw_fname:
                            migrated_gw_urls_by_ws.setdefault(wmsg.workspace_id, {})[gw_fname] = dl_url
                        if disk_fp:
                            cleanable_disk_files.add(disk_fp)
            except Exception as exc:
                logger.warning(f"[Backfill] Falha ao migrar WhatsAppMessage {wmsg.id}: {exc}")
                stats["errors_skipped"] += 1

        # 4. Varredura física estrita de órfãos reais em `/var/repo/<dominio>/whatsapp-media/`
        inst_rows = (
            await session.execute(
                select(WhatsAppInstance.id, WhatsAppInstance.workspace_id, WhatsAppInstance.name)
            )
        ).all()
        inst_map = {str(iid): (ws_id, iname) for iid, ws_id, iname in inst_rows}

        default_ws_id = (
            await session.execute(select(Workspace.id).order_by(Workspace.created_at.asc()).limit(1))
        ).scalar_one_or_none()

        for media_root in media_roots:
            if not media_root.is_dir():
                continue
            resolved_root = media_root.resolve()
            for inst_dir in sorted(media_root.iterdir()):
                if not inst_dir.is_dir() or inst_dir.name.startswith("."):
                    continue
                ws_id, inst_name = inst_map.get(inst_dir.name, (default_ws_id, "WhatsApp"))
                if ws_id is None:
                    continue
                ws_known_gw = migrated_gw_urls_by_ws.get(ws_id, {})
                for fpath in sorted(inst_dir.iterdir()):
                    try:
                        resolved_fp = fpath.resolve()
                    except Exception:
                        continue
                    if (
                        not resolved_fp.is_relative_to(resolved_root)
                        or not resolved_fp.is_file()
                        or resolved_fp.name.startswith(".")
                        or resolved_fp.stat().st_size == 0
                    ):
                        continue
                    # Pula arquivos já referenciados por qualquer mensagem ou já ingeridos em `stored_files`
                    if resolved_fp in referenced_disk_files or resolved_fp.name in ws_known_gw:
                        if resolved_fp.name in ws_known_gw:
                            cleanable_disk_files.add(resolved_fp)
                        continue

                    if dry_run:
                        stats["disk_orphans_ingested"] += 1
                        continue

                    try:
                        async with session.begin_nested():
                            raw_bytes = resolved_fp.read_bytes()
                            low_ext = resolved_fp.suffix.lower()
                            mtype = (
                                "sticker"
                                if low_ext == ".webp"
                                else "image"
                                if low_ext in (".jpg", ".jpeg", ".png", ".gif")
                                else "audio"
                                if low_ext in (".ogg", ".opus", ".mp3", ".m4a", ".wav")
                                else "video"
                                if low_ext in (".mp4", ".mov", ".webm")
                                else "document"
                            )
                            mime = guess_media_mime(resolved_fp.name, None, mtype)
                            mtime_dt = dt.datetime.fromtimestamp(resolved_fp.stat().st_mtime, tz=dt.UTC)
                            stored_orphan = await ingest_or_link_module_file(
                                session=session,
                                workspace_id=ws_id,
                                filename=resolved_fp.name,
                                content_type=mime,
                                data=raw_bytes,
                                module_key="conversa",
                                context_group="direct",
                                context_id=f"inst_{inst_dir.name[:8]}",
                                context_label=f"Histórico {inst_name}",
                                target_route="/crm/inbox",
                                external_ref=f"disk_{inst_dir.name[:8]}_{resolved_fp.name}",
                                occurred_at=mtime_dt,
                                tags=["whatsapp", "conversa", "historico"]
                                + (["sticker"] if mtype == "sticker" else []),
                                metadata_json={
                                    "gateway_filename": resolved_fp.name,
                                    "gateway_filenames": [resolved_fp.name],
                                    "whatsapp_instance_id": inst_dir.name,
                                    "media_type": mtype,
                                },
                                commit=False,
                            )
                            ws_known_gw[resolved_fp.name] = build_download_url(
                                stored_orphan.id, stored_orphan.checksum_sha256
                            )
                            cleanable_disk_files.add(resolved_fp)
                            stats["disk_orphans_ingested"] += 1
                    except Exception as exc:
                        logger.warning(f"[Backfill] Falha ao ingerir órfão de disco {resolved_fp.name}: {exc}")
                        stats["errors_skipped"] += 1

        if not dry_run:
            await session.commit()
            if cleanup_gateway_files:
                for fp in cleanable_disk_files:
                    try:
                        if fp.is_file():
                            fp.unlink()
                            stats["gateway_files_cleaned"] += 1
                    except Exception:
                        pass

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill de mídias do WhatsApp para stored_files (ADR-0008).")
    parser.add_argument("--dry-run", action="store_true", help="Simula a migração sem gravar no banco/disco.")
    parser.add_argument(
        "--cleanup-gateway-files",
        action="store_true",
        help="Remove os arquivos de whatsapp-media/ após confirmar a cópia em stored_files.",
    )
    args = parser.parse_args()
    result = asyncio.run(run_backfill(dry_run=args.dry_run, cleanup_gateway_files=args.cleanup_gateway_files))
    print(f"[OK] Backfill concluído (dry_run={args.dry_run}): {result}")


if __name__ == "__main__":
    main()
