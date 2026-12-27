#!/usr/bin/env python3
"""Importador/Mesclador idempotente de histórico externo de mensagens e mídias do WhatsApp.

Lê registros históricos de um banco PostgreSQL/SQLite externo (tabela parametrizável via CLI),
deduplica estritamente por `message_id` (`external_id`), ingere os arquivos locais de mídia
no Hub Único `stored_files` (`ARQ-XXXX` / ADR-0008) e sincroniza tanto em `whatsapp_messages`
quanto em `conversa_*` preservando os carimbos originais (`message_timestamp`).

Exemplo de uso dentro do container da API:
  docker exec -i softforge-prod-api python - \\
    --source-dsn "postgresql+asyncpg://user:pass@host:5432/dbname" \\
    --source-instance "instancia_origem" \\
    --workspace-id "<uuid>" \\
    --target-instance-id "<uuid>" \\
    --dry-run < tools/scripts/import_whatsapp_archive_history.py
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import logging
import mimetypes
import sys
import uuid
from pathlib import Path
from typing import Any

for cand in (Path("/app"), Path(__file__).resolve().parent.parent.parent / "apps" / "api"):
    if (cand / "src").is_dir() and str(cand) not in sys.path:
        sys.path.insert(0, str(cand))

logger = logging.getLogger(__name__)

_TEXT_LIKE_TYPES = frozenset({"text", "extended_text", "contact", "poll", "location"})
_SKIP_TYPES = frozenset({"reaction", "revoked", "protocol"})
_DEFAULT_ALLOWED_MEDIA_ROOTS = (Path("/var/repo"), Path("/app/data"))


def _normalize_archive_media_type(raw_type: str | None, has_media_file: bool) -> str | None:
    clean = (raw_type or "text").strip().lower()
    if clean in _SKIP_TYPES:
        return None
    if clean in ("image", "video", "audio", "document", "sticker"):
        return clean
    if clean in _TEXT_LIKE_TYPES:
        return "text"
    if has_media_file:
        return "document"
    return "text"


def _resolve_local_media_path(raw_os_path: str | None, media_root: Path | None) -> Path | None:
    cleaned = (raw_os_path or "").strip()
    if not cleaned:
        return None
    raw_parts = Path(cleaned).parts
    if ".." in raw_parts:
        return None

    allowed_roots: list[Path] = []
    if media_root is not None:
        allowed_roots.append(media_root.resolve())
    else:
        for default_root in _DEFAULT_ALLOWED_MEDIA_ROOTS:
            if default_root.exists():
                allowed_roots.append(default_root.resolve())

    if not allowed_roots:
        return None

    candidates: list[Path] = []
    if media_root is not None:
        candidates.append(media_root / cleaned.lstrip("/"))
    candidates.append(Path(cleaned))

    for cand in candidates:
        try:
            resolved = cand.resolve()
            if any(resolved.is_relative_to(r) for r in allowed_roots) and resolved.is_file():
                return resolved
        except Exception:
            continue
    return None


def _ensure_utc_dt(val: Any) -> dt.datetime:
    if isinstance(val, dt.datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=dt.UTC)
        return val.astimezone(dt.UTC)
    if isinstance(val, str) and val.strip():
        try:
            parsed = dt.datetime.fromisoformat(val.strip().replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)
        except ValueError:
            pass
    return dt.datetime.now(dt.UTC)


async def run_archive_import(
    source_dsn: str,
    source_instance: str,
    workspace_id: uuid.UUID,
    target_instance_id: uuid.UUID,
    source_table: str = "whatsapp_messages_archive",
    media_root: Path | None = None,
    batch_size: int = 250,
    dry_run: bool = False,
    target_session_factory: Any = None,
) -> dict[str, int]:
    if not source_table.replace("_", "").isalnum():
        raise ValueError(f"Nome de tabela inválido: {source_table}")

    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import create_async_engine

    from src.core.database import AsyncSessionLocal
    from src.core.discovery import iter_slice_modules

    list(iter_slice_modules("models"))

    from src.slices.storage.service import build_download_url, ingest_or_link_module_file
    from src.slices.whatsapp.models import WhatsAppInstance, WhatsAppMessage
    from src.slices.whatsapp.service import (
        _bridge_contact_to_conversa,
        _bridge_direct_message_to_conversa,
        _bridge_group_to_conversa,
        get_or_create_conversation,
        normalize_whatsapp_target,
    )

    stats = {
        "rows_scanned": 0,
        "messages_imported": 0,
        "duplicates_skipped": 0,
        "media_files_ingested": 0,
        "skipped_non_chat": 0,
        "errors": 0,
    }

    factory = target_session_factory or AsyncSessionLocal
    async with factory() as session:
        inst = (
            await session.execute(
                select(WhatsAppInstance).where(
                    WhatsAppInstance.id == target_instance_id,
                    WhatsAppInstance.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if inst is None:
            raise RuntimeError(
                f"Instância de destino {target_instance_id} não encontrada no workspace {workspace_id}."
            )

        inst_id = inst.id
        inst_name = str(inst.name)
        inst_phone = str(inst.phone_number or "system")[:80]

        existing_wa_ids = set(
            (
                await session.execute(
                    select(WhatsAppMessage.external_id).where(
                        WhatsAppMessage.workspace_id == workspace_id,
                        WhatsAppMessage.instance_id == inst_id,
                        WhatsAppMessage.external_id.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )

        src_engine = create_async_engine(source_dsn, future=True)
        try:
            async with src_engine.connect() as src_conn:
                query = text(
                    f"SELECT message_id, chat_jid, sender_jid, push_name, from_me, is_group, "
                    f"message_type, text_content, media_mime_type, media_os_path, message_timestamp "
                    f"FROM {source_table} "
                    f"WHERE instance_name = :inst_name "
                    f"ORDER BY message_timestamp ASC, id ASC"
                )
                src_result = await src_conn.execute(query, {"inst_name": source_instance})
                archive_rows = src_result.mappings().all()
        finally:
            await src_engine.dispose()

        pending_in_batch = 0
        for row in archive_rows:
            stats["rows_scanned"] += 1
            msg_id = str(row.get("message_id") or "").strip()
            chat_jid = str(row.get("chat_jid") or "").strip()
            if (
                not msg_id
                or not chat_jid
                or "status@broadcast" in chat_jid
                or "@newsletter" in chat_jid
                or chat_jid.endswith("@broadcast")
            ):
                stats["skipped_non_chat"] += 1
                continue

            local_file = _resolve_local_media_path(row.get("media_os_path"), media_root)
            m_type = _normalize_archive_media_type(
                row.get("message_type"), has_media_file=local_file is not None
            )
            if m_type is None:
                stats["skipped_non_chat"] += 1
                continue

            txt_content = str(row.get("text_content") or "").strip()
            if m_type == "text" and not txt_content and local_file is None:
                stats["skipped_non_chat"] += 1
                continue

            if msg_id in existing_wa_ids:
                stats["duplicates_skipped"] += 1
                continue

            is_group = bool(row.get("is_group")) or chat_jid.lower().endswith("@g.us")
            is_from_me = bool(row.get("from_me"))
            push_name = str(row.get("push_name") or "").strip() or None
            sender_jid = str(row.get("sender_jid") or "").strip()
            msg_ts = _ensure_utc_dt(row.get("message_timestamp"))
            mime_val = str(row.get("media_mime_type") or "").strip() or None

            if dry_run:
                existing_wa_ids.add(msg_id)
                stats["messages_imported"] += 1
                if local_file is not None:
                    stats["media_files_ingested"] += 1
                continue

            try:
                media_ingested_here = False
                async with session.begin_nested():
                    storage_url: str | None = None
                    file_name: str | None = local_file.name if local_file is not None else None
                    file_size: int | None = None

                    if local_file is not None:
                        raw_bytes = local_file.read_bytes()
                        file_size = len(raw_bytes)
                        guessed_mime = (
                            mime_val
                            or mimetypes.guess_type(local_file.name)[0]
                            or "application/octet-stream"
                        )
                        mime_val = guessed_mime
                        _, clean_peer, _ = normalize_whatsapp_target(chat_jid)
                        stored_obj = await ingest_or_link_module_file(
                            session=session,
                            workspace_id=workspace_id,
                            filename=local_file.name,
                            content_type=guessed_mime,
                            data=raw_bytes,
                            module_key="whatsapp",
                            context_group="groups" if is_group else "direct",
                            context_id=chat_jid if is_group else clean_peer,
                            context_label=push_name or clean_peer,
                            target_route="/crm/grupos" if is_group else "/crm/inbox",
                            external_ref=msg_id,
                            sender_name="WhatsApp" if is_from_me else (push_name or clean_peer),
                            caption=txt_content or None,
                            occurred_at=msg_ts,
                            contact_phone=(
                                None
                                if is_group or clean_peer.lower().endswith("@lid")
                                else clean_peer
                            ),
                        )
                        storage_url = build_download_url(stored_obj.id)
                        media_ingested_here = True

                    if is_group:
                        g_subject = chat_jid
                        await _bridge_group_to_conversa(
                            session=session,
                            workspace_id=workspace_id,
                            instance_name=inst_name,
                            group_jid=chat_jid,
                            subject=g_subject,
                            messages=[
                                {
                                    "message_id": msg_id,
                                    "content": txt_content,
                                    "media_type": m_type,
                                    "media_url": storage_url,
                                    "media_filename": file_name,
                                    "media_mimetype": mime_val,
                                    "is_from_me": is_from_me,
                                    "sender_jid": sender_jid or chat_jid,
                                    "sender_phone": (
                                        normalize_whatsapp_target(sender_jid)[1]
                                        if sender_jid
                                        else None
                                    ),
                                    "sender_name": "Você" if is_from_me else (push_name or "Participante"),
                                    "timestamp": msg_ts.isoformat(),
                                }
                            ],
                            increment_unread=False,
                            instance_id=inst_id,
                        )
                        g_conv = await get_or_create_conversation(
                            session, workspace_id, inst_id, chat_jid, g_subject
                        )
                        wa_msg = WhatsAppMessage(
                            workspace_id=workspace_id,
                            instance_id=inst_id,
                            conversation_id=g_conv.id,
                            external_id=msg_id,
                            direction="outbound" if is_from_me else "inbound",
                            to_phone=chat_jid[:80],
                            from_phone=(sender_jid or "group")[:80],
                            content=txt_content or (file_name or f"[{m_type}]"),
                            media_type=m_type,
                            media_url=storage_url,
                            media_filename=file_name,
                            media_mimetype=mime_val,
                            media_size_bytes=file_size,
                            status="delivered",
                            created_at=msg_ts,
                            updated_at=msg_ts,
                        )
                        session.add(wa_msg)
                    else:
                        _, clean_phone, _ = normalize_whatsapp_target(chat_jid)
                        contact_label = None if is_from_me else push_name
                        await _bridge_contact_to_conversa(
                            session, workspace_id, clean_phone, contact_label
                        )
                        await _bridge_direct_message_to_conversa(
                            session=session,
                            workspace_id=workspace_id,
                            phone=clean_phone,
                            contact_name=contact_label,
                            content=txt_content,
                            media_type=m_type,
                            media_url=storage_url,
                            media_mimetype=mime_val,
                            media_filename=file_name,
                            is_from_me=is_from_me,
                            external_id=msg_id,
                            msg_time=msg_ts,
                            increment_unread=False,
                            instance_id=inst_id,
                            is_historical=True,
                        )
                        wa_conv = await get_or_create_conversation(
                            session, workspace_id, inst_id, clean_phone, contact_label
                        )
                        wa_msg = WhatsAppMessage(
                            workspace_id=workspace_id,
                            instance_id=inst_id,
                            conversation_id=wa_conv.id,
                            external_id=msg_id,
                            direction="outbound" if is_from_me else "inbound",
                            to_phone=clean_phone if is_from_me else inst_phone,
                            from_phone=inst_phone if is_from_me else clean_phone,
                            content=txt_content or (file_name or f"[{m_type}]"),
                            media_type=m_type,
                            media_url=storage_url,
                            media_filename=file_name,
                            media_mimetype=mime_val,
                            media_size_bytes=file_size,
                            caption=txt_content if m_type != "text" and txt_content else None,
                            status="delivered",
                            created_at=msg_ts,
                            updated_at=msg_ts,
                        )
                        session.add(wa_msg)

                existing_wa_ids.add(msg_id)
                stats["messages_imported"] += 1
                if media_ingested_here:
                    stats["media_files_ingested"] += 1
                pending_in_batch += 1

                if pending_in_batch >= batch_size:
                    await session.commit()
                    pending_in_batch = 0
            except Exception as exc:
                logger.warning("Erro ao importar mensagem %s: %s", msg_id, exc)
                stats["errors"] += 1

        if not dry_run and pending_in_batch > 0:
            await session.commit()

    return stats


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(
        description="Mescla histórico externo de mensagens/mídias do WhatsApp sem duplicatas."
    )
    parser.add_argument("--source-dsn", required=True, help="DSN SQLAlchemy async do banco de origem")
    parser.add_argument("--source-instance", required=True, help="Identificador da instância na origem")
    parser.add_argument("--source-table", default="whatsapp_messages_archive", help="Tabela de origem")
    parser.add_argument("--workspace-id", required=True, type=uuid.UUID, help="UUID do workspace destino")
    parser.add_argument("--target-instance-id", required=True, type=uuid.UUID, help="UUID da instância destino")
    parser.add_argument("--media-root", type=Path, default=None, help="Diretório raiz alternativo de mídias")
    parser.add_argument("--batch-size", type=int, default=250, help="Tamanho do lote por commit")
    parser.add_argument("--dry-run", action="store_true", help="Simula a mesclagem sem gravar no destino")
    args = parser.parse_args()

    summary = asyncio.run(
        run_archive_import(
            source_dsn=args.source_dsn,
            source_instance=args.source_instance,
            workspace_id=args.workspace_id,
            target_instance_id=args.target_instance_id,
            source_table=args.source_table,
            media_root=args.media_root,
            batch_size=args.batch_size,
            dry_run=args.dry_run,
        )
    )
    print(f"Resumo da importação histórica (dry_run={args.dry_run}): {summary}")


if __name__ == "__main__":
    main()
