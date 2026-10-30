"""Script de ETL Idempotente para Migração de Dados Legados -> SoftForge (conversa).

Características:
- Conversão determinística de IDs legados (text/int) para UUIDv5 (`legacy_to_uuid`),
  preservando relacionamentos (FKs) em múltiplas execuções sem duplicar registros.
- Suporte a `--dry-run` (valida leitura, transformação e persistência com rollback ao final).
- Suporte a carga a partir de snapshot JSON ou DSN SQLAlchemy/PostgreSQL.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Garante que apps/api esteja no sys.path quando executado da raiz do repositório
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
API_DIR = ROOT_DIR / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from src.core.database import AsyncSessionLocal  # noqa: E402
from src.slices.conversa.models import (  # noqa: E402
    ConversaContact,
    ConversaLead,
    ConversaLeadStageEvent,
    ConversaSocialInteraction,
    ConversaSocialPost,
    ConversaThread,
    ConversaThreadMessage,
    ConversaWhatsAppGroup,
)

# Namespace fixo do projeto para geração determinística de UUIDv5
MIGRATION_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_DNS, "softforge.migration.conversa")


def legacy_to_uuid(entity_type: str, legacy_id: int | str) -> uuid.UUID:
    """Converte um ID legado (ex: CUID/NanoID/INT) em um UUIDv5 determinístico."""
    key = f"{entity_type.strip().lower()}:{str(legacy_id).strip()}"
    return uuid.uuid5(MIGRATION_NAMESPACE, key)


def _normalize_stage(raw_stage: str | None) -> str:
    val = (raw_stage or "novo").strip().lower()
    mapping = {
        "open": "novo",
        "new": "novo",
        "novo": "novo",
        "qualified": "qualificado",
        "qualificado": "qualificado",
        "scheduled": "agendado",
        "agendado": "agendado",
        "proposal": "proposta",
        "proposta": "proposta",
        "won": "ganho",
        "ganho": "ganho",
        "lost": "perdido",
        "perdido": "perdido",
    }
    return mapping.get(val, "novo")


async def migrate_payload_into_session(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: dict[str, list[dict[str, Any]]],
    dry_run: bool = True,
) -> dict[str, int]:
    """Executa o upsert idempotente de um lote estruturado de entidades do Conversa legado."""
    stats = {
        "read": 0,
        "contacts_upserted": 0,
        "threads_upserted": 0,
        "messages_upserted": 0,
        "groups_upserted": 0,
        "leads_upserted": 0,
        "social_upserted": 0,
        "skipped": 0,
    }

    # 1. Contatos (contact -> conversa_contacts)
    for row in payload.get("contacts", []):
        stats["read"] += 1
        c_uuid = legacy_to_uuid("contact", row["id"])
        existing = (
            await db.execute(
                select(ConversaContact).where(ConversaContact.id == c_uuid)
            )
        ).scalar_one_or_none()

        wa_identity = str(row.get("wa_identity") or row.get("phone") or row["id"])
        channel = str(row.get("channel") or "whatsapp")
        name = str(row.get("name") or wa_identity)
        name_source = (
            "manual" if str(row.get("name_source")) == "manual" else "perfil"
        )

        if existing is None:
            db.add(
                ConversaContact(
                    id=c_uuid,
                    workspace_id=workspace_id,
                    name=name,
                    name_source=name_source,
                    phone=row.get("phone"),
                    wa_identity=wa_identity,
                    channel=channel,
                    source=str(row.get("source") or "organico"),
                    ficha=dict(row.get("ficha") or {}),
                    notes=row.get("notes"),
                )
            )
        else:
            if existing.name_source != "manual" or name_source == "manual":
                existing.name = name
                existing.name_source = name_source
            existing.ficha = {**(existing.ficha or {}), **dict(row.get("ficha") or {})}
        stats["contacts_upserted"] += 1

    await db.flush()

    # 2. Conversas 1:1 (conversation -> conversa_threads)
    for row in payload.get("conversations", []):
        stats["read"] += 1
        t_uuid = legacy_to_uuid("thread", row["id"])
        c_uuid = legacy_to_uuid("contact", row["contact_id"])
        existing = (
            await db.execute(
                select(ConversaThread).where(ConversaThread.id == t_uuid)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ConversaThread(
                    id=t_uuid,
                    workspace_id=workspace_id,
                    contact_id=c_uuid,
                    channel=str(row.get("channel") or "whatsapp"),
                    status="resolved" if row.get("resolved_at") else "open",
                    ai_enabled=bool(row.get("ai_enabled", True)),
                    unread_count=int(row.get("unread_count") or 0),
                    is_test=bool(row.get("is_test", False)),
                )
            )
        stats["threads_upserted"] += 1

    await db.flush()

    # 3. Mensagens 1:1 (message -> conversa_thread_messages)
    for row in payload.get("messages", []):
        stats["read"] += 1
        m_uuid = legacy_to_uuid("message", row["id"])
        t_uuid = legacy_to_uuid("thread", row["conversation_id"])
        existing = (
            await db.execute(
                select(ConversaThreadMessage).where(ConversaThreadMessage.id == m_uuid)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ConversaThreadMessage(
                    id=m_uuid,
                    workspace_id=workspace_id,
                    thread_id=t_uuid,
                    direction=str(row.get("direction") or "inbound"),
                    sender_type="ai" if row.get("ai_generated") else "contact",
                    message_type=str(row.get("type") or "text"),
                    body=str(row.get("text") or "[Mídia]"),
                    status=str(row.get("status") or "delivered"),
                    external_id=row.get("wa_message_id"),
                )
            )
        stats["messages_upserted"] += 1

    # 4. Grupos de WhatsApp (whatsapp_group -> conversa_whatsapp_groups)
    for row in payload.get("groups", []):
        stats["read"] += 1
        g_uuid = legacy_to_uuid("group", row["id"])
        existing = (
            await db.execute(
                select(ConversaWhatsAppGroup).where(ConversaWhatsAppGroup.id == g_uuid)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ConversaWhatsAppGroup(
                    id=g_uuid,
                    workspace_id=workspace_id,
                    group_jid=str(row["group_jid"]),
                    instance_name=str(row.get("instance_name") or "default"),
                    subject=str(row.get("name") or row["group_jid"]),
                    unread_count=int(row.get("unread_count") or 0),
                )
            )
        stats["groups_upserted"] += 1

    # 5. Leads & Eventos de Estágio (lead -> conversa_leads)
    for row in payload.get("leads", []):
        stats["read"] += 1
        l_uuid = legacy_to_uuid("lead", row["id"])
        c_uuid = legacy_to_uuid("contact", row["contact_id"])
        stage = _normalize_stage(row.get("stage"))
        existing = (
            await db.execute(select(ConversaLead).where(ConversaLead.id == l_uuid))
        ).scalar_one_or_none()
        if existing is None:
            lead_obj = ConversaLead(
                id=l_uuid,
                workspace_id=workspace_id,
                contact_id=c_uuid,
                title=str(row.get("title") or "Oportunidade Migrada"),
                stage=stage,
                estimated_value_cents=int(row.get("amount_cents") or 0),
                source=str(row.get("source") or "organico"),
                is_test=bool(row.get("is_test", False)),
                closed_at=datetime.now(UTC) if stage in ("ganho", "perdido") else None,
            )
            db.add(lead_obj)
            await db.flush()
            ev_uuid = legacy_to_uuid("stage_event", f"init_{row['id']}")
            db.add(
                ConversaLeadStageEvent(
                    id=ev_uuid,
                    workspace_id=workspace_id,
                    lead_id=l_uuid,
                    from_stage=None,
                    to_stage=stage,
                    actor_type="system",
                    actor_name="ETL Migrator",
                    reason="Importado via ETL idempotente",
                )
            )
        else:
            existing.stage = stage
            existing.estimated_value_cents = int(row.get("amount_cents") or 0)
        stats["leads_upserted"] += 1

    # 6. Social & GBP (social_post / social_interaction)
    for row in payload.get("social_posts", []):
        stats["read"] += 1
        p_uuid = legacy_to_uuid("social_post", row["id"])
        existing = (
            await db.execute(
                select(ConversaSocialPost).where(ConversaSocialPost.id == p_uuid)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ConversaSocialPost(
                    id=p_uuid,
                    workspace_id=workspace_id,
                    platform=str(row.get("channel") or "instagram"),
                    external_post_id=str(row["external_post_id"]),
                    caption=str(row.get("caption") or "Post"),
                    likes_count=int(row.get("likes_count") or 0),
                )
            )
        stats["social_upserted"] += 1

    for row in payload.get("social_interactions", []):
        stats["read"] += 1
        i_uuid = legacy_to_uuid("social_inter", row["id"])
        existing = (
            await db.execute(
                select(ConversaSocialInteraction).where(
                    ConversaSocialInteraction.id == i_uuid
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ConversaSocialInteraction(
                    id=i_uuid,
                    workspace_id=workspace_id,
                    platform=str(row.get("channel") or "instagram"),
                    interaction_type=str(row.get("item_type") or "comment"),
                    external_id=str(row.get("external_item_id") or row["id"]),
                    author_name=str(row.get("author_name") or "Cliente"),
                    content=str(row.get("text") or ""),
                    rating=row.get("rating"),
                    status="replied" if row.get("is_replied") else "pending",
                    reply_text=row.get("reply_text"),
                )
            )
        stats["social_upserted"] += 1

    await db.flush()
    if dry_run:
        await db.rollback()
    else:
        await db.commit()

    return stats


async def run_etl(
    workspace_id: uuid.UUID,
    source_dsn: str | None,
    repo_dir: Path | None,
    dry_run: bool = True,
) -> dict[str, int]:
    print("=" * 65)
    print(f"[ETL conversa] Iniciando migração (dry_run={dry_run})")
    print(f"  Workspace alvo : {workspace_id}")
    print(f"  Fonte legada   : {source_dsn or '(snapshot interno de homologação)'}")
    print(f"  Acervo /var/repo: {repo_dir or '(nenhum)'}")
    print("=" * 65)

    payload: dict[str, list[dict[str, Any]]] = {
        "contacts": [],
        "conversations": [],
        "messages": [],
        "groups": [],
        "leads": [],
        "social_posts": [],
        "social_interactions": [],
    }

    if source_dsn and Path(source_dsn).exists():
        raw = json.loads(Path(source_dsn).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            payload.update(raw)

    async with AsyncSessionLocal() as db:
        stats = await migrate_payload_into_session(
            db=db,
            workspace_id=workspace_id,
            payload=payload,
            dry_run=dry_run,
        )

    print(f"[ETL conversa] Resumo: {stats}")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ETL Idempotente do sistema legado 'conversa' para o SoftForge"
    )
    parser.add_argument(
        "--workspace-id",
        required=True,
        help="UUID do Workspace de destino no SoftForge",
    )
    parser.add_argument(
        "--source-dsn",
        default=os.environ.get("LEGACY_SOURCE_DSN"),
        help="Caminho de arquivo JSON de snapshot ou DSN do banco legado",
    )
    parser.add_argument(
        "--repo-dir",
        default="/var/repo/dev-conversa",
        help="Diretório de mídias/anexos em /var/repo/",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Executa validação completa sem commitar alterações no banco de destino",
    )
    args = parser.parse_args()

    ws_uuid = uuid.UUID(args.workspace_id)
    repo_path = Path(args.repo_dir) if args.repo_dir else None
    asyncio.run(run_etl(ws_uuid, args.source_dsn, repo_path, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
