"""Repair bulk-imported message timestamps and auto-resolve >72h conversations using authoritative last_message_at.

Revision ID: 0050_repair_bulk_message_timestamps_and_resolve_72h
Revises: 0049_reconcile_and_auto_resolve_72h_conversations
Create Date: 2026-11-19 16:08:00.000000
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0050_repair_bulk_message_timestamps_and_resolve_72h"
down_revision: str | None = "0049_reconcile_and_auto_resolve_72h_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _parse_utc_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=UTC) if raw.tzinfo is None else raw.astimezone(UTC)
    if isinstance(raw, str):
        clean = raw.strip()
        if not clean:
            return None
        if clean.endswith("Z"):
            clean = clean[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(clean)
            return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
        except ValueError:
            return None
    return None


def _execute_batched_updates(bind: Any, sql: str, rows: list[dict[str, Any]], chunk_size: int = 500) -> None:
    if not rows:
        return
    stmt = sa.text(sql)
    for start in range(0, len(rows), chunk_size):
        bind.execute(stmt, rows[start : start + chunk_size])


def upgrade() -> None:
    bind = op.get_bind()
    if getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False):
        inspector = sa.inspect(bind)
        ref_now = datetime.now(UTC)
        cutoff = ref_now - timedelta(hours=72)

        # Etapa A: Reparo de created_at divergente (>60s) em cargas em lote a partir de whatsapp_messages
        if inspector.has_table("whatsapp_messages"):
            wm_rows = bind.execute(
                sa.text(
                    "SELECT id, workspace_id, external_id, created_at "
                    "FROM whatsapp_messages WHERE created_at IS NOT NULL"
                )
            ).fetchall()
            wm_by_wamsg: dict[str, datetime] = {}
            wm_by_ws_ext: dict[tuple[str, str], datetime] = {}
            for wm_id, ws_id, wm_ext, wm_created_raw in wm_rows:
                wm_dt = _parse_utc_dt(wm_created_raw)
                if wm_dt is None:
                    continue
                wm_by_wamsg[f"wamsg_{wm_id}"] = wm_dt
                clean_ext = str(wm_ext or "").strip()
                if clean_ext:
                    wm_by_ws_ext[(str(ws_id), clean_ext)] = wm_dt

            if inspector.has_table("conversa_thread_messages"):
                ctm_rows = bind.execute(
                    sa.text(
                        "SELECT id, workspace_id, external_id, created_at "
                        "FROM conversa_thread_messages WHERE external_id IS NOT NULL"
                    )
                ).fetchall()
                ctm_updates: list[dict[str, Any]] = []
                for mid, ws_id, ext_id, cur_created_raw in ctm_rows:
                    clean_ext = str(ext_id or "").strip()
                    if not clean_ext:
                        continue
                    true_dt = wm_by_wamsg.get(clean_ext) or wm_by_ws_ext.get((str(ws_id), clean_ext))
                    if true_dt is None:
                        continue
                    cur_dt = _parse_utc_dt(cur_created_raw)
                    if cur_dt is None or abs((cur_dt - true_dt).total_seconds()) > 60:
                        ctm_updates.append({"dt": true_dt, "mid": mid})
                _execute_batched_updates(
                    bind,
                    "UPDATE conversa_thread_messages SET created_at = :dt, updated_at = :dt WHERE id = :mid",
                    ctm_updates,
                )

            if inspector.has_table("conversa_whatsapp_group_messages"):
                cgm_rows = bind.execute(
                    sa.text(
                        "SELECT id, workspace_id, external_id, created_at "
                        "FROM conversa_whatsapp_group_messages WHERE external_id IS NOT NULL"
                    )
                ).fetchall()
                cgm_updates: list[dict[str, Any]] = []
                for gid_msg, ws_id, ext_id, cur_created_raw in cgm_rows:
                    clean_ext = str(ext_id or "").strip()
                    if not clean_ext:
                        continue
                    true_dt = wm_by_wamsg.get(clean_ext) or wm_by_ws_ext.get((str(ws_id), clean_ext))
                    if true_dt is None:
                        continue
                    cur_dt = _parse_utc_dt(cur_created_raw)
                    if cur_dt is None or abs((cur_dt - true_dt).total_seconds()) > 60:
                        cgm_updates.append({"dt": true_dt, "mid": gid_msg})
                _execute_batched_updates(
                    bind,
                    "UPDATE conversa_whatsapp_group_messages SET created_at = :dt, updated_at = :dt WHERE id = :mid",
                    cgm_updates,
                )

        # Etapa B: Auto-resolução >72h usando last_message_at autoritativo
        if inspector.has_table("conversa_threads"):
            th_rows = bind.execute(
                sa.text(
                    "SELECT id, last_message_at, started_at, created_at "
                    "FROM conversa_threads "
                    "WHERE status = 'open' AND closed_at IS NULL"
                )
            ).fetchall()
            max_by_th: dict[str, datetime] = {}
            has_th_msgs = inspector.has_table("conversa_thread_messages")
            if has_th_msgs:
                max_th_rows = bind.execute(
                    sa.text(
                        "SELECT thread_id, MAX(created_at) FROM conversa_thread_messages GROUP BY thread_id"
                    )
                ).fetchall()
                for tid, m_dt in max_th_rows:
                    parsed = _parse_utc_dt(m_dt)
                    if parsed is not None:
                        max_by_th[str(tid)] = parsed

            for tid, last_msg_raw, started_raw, created_raw in th_rows:
                stored_last_dt = _parse_utc_dt(last_msg_raw)
                max_t_dt = max_by_th.get(str(tid))
                if stored_last_dt is not None:
                    effective_th_dt: datetime | None = stored_last_dt
                elif max_t_dt is not None:
                    bind.execute(
                        sa.text(
                            "UPDATE conversa_threads SET last_message_at = :dt WHERE id = :tid"
                        ),
                        {"dt": max_t_dt, "tid": tid},
                    )
                    effective_th_dt = max_t_dt
                else:
                    fallback = [
                        d
                        for d in (_parse_utc_dt(started_raw), _parse_utc_dt(created_raw))
                        if d is not None
                    ]
                    effective_th_dt = max(fallback) if fallback else None

                if effective_th_dt is not None and effective_th_dt <= cutoff:
                    bind.execute(
                        sa.text(
                            "UPDATE conversa_threads "
                            "SET status = 'resolved', closed_at = :closed_at, unread_count = 0 "
                            "WHERE id = :tid"
                        ),
                        {"closed_at": ref_now, "tid": tid},
                    )
                    if has_th_msgs:
                        bind.execute(
                            sa.text(
                                "UPDATE conversa_thread_messages SET status = 'read' "
                                "WHERE thread_id = :tid AND direction = 'inbound' "
                                "AND status NOT IN ('read', 'failed')"
                            ),
                            {"tid": tid},
                        )

        if inspector.has_table("conversa_whatsapp_groups"):
            grp_rows = bind.execute(
                sa.text(
                    "SELECT id, group_jid, workspace_id, is_monitored, last_message_at "
                    "FROM conversa_whatsapp_groups"
                )
            ).fetchall()
            max_by_grp: dict[str, datetime] = {}
            if inspector.has_table("conversa_whatsapp_group_messages"):
                max_grp_rows = bind.execute(
                    sa.text(
                        "SELECT group_id, MAX(created_at) FROM conversa_whatsapp_group_messages GROUP BY group_id"
                    )
                ).fetchall()
                for gid, m_dt in max_grp_rows:
                    parsed = _parse_utc_dt(m_dt)
                    if parsed is not None:
                        max_by_grp[str(gid)] = parsed

            resolved_groups: list[tuple[Any, str]] = []
            for grp_id, g_jid, ws_id, is_monitored, last_msg_raw in grp_rows:
                if not bool(is_monitored):
                    continue
                stored_last_dt = _parse_utc_dt(last_msg_raw)
                max_g_dt = max_by_grp.get(str(grp_id))
                if stored_last_dt is not None:
                    effective_grp_dt: datetime | None = stored_last_dt
                elif max_g_dt is not None:
                    bind.execute(
                        sa.text(
                            "UPDATE conversa_whatsapp_groups SET last_message_at = :dt WHERE id = :gid"
                        ),
                        {"dt": max_g_dt, "gid": grp_id},
                    )
                    effective_grp_dt = max_g_dt
                else:
                    effective_grp_dt = None

                if effective_grp_dt is None or effective_grp_dt <= cutoff:
                    bind.execute(
                        sa.text(
                            "UPDATE conversa_whatsapp_groups "
                            "SET is_monitored = :monitored, unread_count = 0 "
                            "WHERE id = :gid"
                        ),
                        {"monitored": False, "gid": grp_id},
                    )
                    if g_jid:
                        resolved_groups.append((ws_id, str(g_jid)))

            if resolved_groups and inspector.has_table("whatsapp_messages"):
                for ws_id, g_jid in resolved_groups:
                    bind.execute(
                        sa.text(
                            "UPDATE whatsapp_messages SET status = 'read' "
                            "WHERE workspace_id = :ws_id AND to_phone = :g_jid "
                            "AND direction = 'inbound' "
                            "AND status NOT IN ('read', 'played', 'revoked', 'failed')"
                        ),
                        {"ws_id": ws_id, "g_jid": g_jid},
                    )
    else:
        op.execute(sa.text("SELECT 1"))


def downgrade() -> None:
    pass
