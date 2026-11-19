"""Reconcile group last_message_at and auto-resolve conversations/groups inactive for >72h.

Revision ID: 0049_reconcile_and_auto_resolve_72h_conversations
Revises: 0048_add_conversa_quoted_message_fields
Create Date: 2026-11-19 14:10:00.000000
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0049_reconcile_and_auto_resolve_72h_conversations"
down_revision: str | None = "0048_add_conversa_quoted_message_fields"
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


def upgrade() -> None:
    bind = op.get_bind()
    if getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False):
        inspector = sa.inspect(bind)
        ref_now = datetime.now(UTC)
        cutoff = ref_now - timedelta(hours=72)

        if inspector.has_table("conversa_whatsapp_groups"):
            grp_rows = bind.execute(
                sa.text(
                    "SELECT id, group_jid, workspace_id, is_monitored, last_message_at, last_message_preview "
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
            for grp_id, g_jid, ws_id, is_monitored, last_msg_raw, last_preview in grp_rows:
                real_msg_dt = max_by_grp.get(str(grp_id))
                stored_last_dt = _parse_utc_dt(last_msg_raw)
                effective_grp_dt: datetime | None

                if real_msg_dt is not None:
                    if stored_last_dt != real_msg_dt:
                        bind.execute(
                            sa.text(
                                "UPDATE conversa_whatsapp_groups SET last_message_at = :dt WHERE id = :gid"
                            ),
                            {"dt": real_msg_dt, "gid": grp_id},
                        )
                    effective_grp_dt = real_msg_dt
                elif not last_preview:
                    if stored_last_dt is not None:
                        bind.execute(
                            sa.text(
                                "UPDATE conversa_whatsapp_groups SET last_message_at = NULL WHERE id = :gid"
                            ),
                            {"gid": grp_id},
                        )
                    effective_grp_dt = None
                else:
                    effective_grp_dt = stored_last_dt

                if bool(is_monitored) and (effective_grp_dt is None or effective_grp_dt <= cutoff):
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

        if inspector.has_table("conversa_threads"):
            th_rows = bind.execute(
                sa.text(
                    "SELECT id, last_message_at, started_at, created_at "
                    "FROM conversa_threads "
                    "WHERE status = 'open' AND closed_at IS NULL"
                )
            ).fetchall()
            max_by_th: dict[str, datetime] = {}
            if inspector.has_table("conversa_thread_messages"):
                max_th_rows = bind.execute(
                    sa.text(
                        "SELECT thread_id, MAX(created_at) FROM conversa_thread_messages GROUP BY thread_id"
                    )
                ).fetchall()
                for tid, m_dt in max_th_rows:
                    parsed = _parse_utc_dt(m_dt)
                    if parsed is not None:
                        max_by_th[str(tid)] = parsed

            has_th_msgs = inspector.has_table("conversa_thread_messages")
            for tid, last_msg_raw, started_raw, created_raw in th_rows:
                real_msg_dt = max_by_th.get(str(tid))
                stored_last_dt = _parse_utc_dt(last_msg_raw)
                primary = [d for d in (real_msg_dt, stored_last_dt) if d is not None]
                if primary:
                    effective_th_dt: datetime | None = max(primary)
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
    else:
        op.execute(sa.text("SELECT 1"))


def downgrade() -> None:
    pass
