"""Add unique short reference code (MSG-XXXXXX) to conversa_thread_messages and conversa_whatsapp_group_messages.

Revision ID: 0090_add_conversa_message_code
Revises: 0087_upgrade_financas_categories_tree
Create Date: 2026-12-10 15:00:00.000000
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0090_add_conversa_message_code"
down_revision: str | Sequence[str] | None = "0087_upgrade_financas_categories_tree"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES: tuple[tuple[str, str, str], ...] = (
    (
        "conversa_thread_messages",
        "ix_conversa_thread_messages_code",
        "uq_conversa_thread_messages_ws_code",
    ),
    (
        "conversa_whatsapp_group_messages",
        "ix_conversa_whatsapp_group_messages_code",
        "uq_conversa_group_messages_ws_code",
    ),
)


def _pick_unique_message_code(msg_id_raw: str, used_codes: set[str]) -> str:
    clean = msg_id_raw.replace("-", "").upper()
    for offset in (0, 6, 12, 18, 24, 2, 8, 14):
        chunk = clean[offset : offset + 6]
        if len(chunk) == 6:
            cand = f"MSG-{chunk}"
            if cand not in used_codes:
                return cand
    for _ in range(32):
        cand = f"MSG-{secrets.token_hex(3).upper()}"
        if cand not in used_codes:
            return cand
    return f"MSG-{secrets.token_hex(4).upper()}"


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None

    for table_name, ix_name, _uq_name in _TABLES:
        existing_cols = (
            {c["name"] for c in inspector.get_columns(table_name)}
            if inspector is not None and inspector.has_table(table_name)
            else set()
        )
        existing_indexes = (
            {idx["name"] for idx in inspector.get_indexes(table_name)}
            if inspector is not None and inspector.has_table(table_name)
            else set()
        )

        if not is_online or "code" not in existing_cols:
            op.add_column(
                table_name,
                sa.Column("code", sa.String(length=24), nullable=True),
            )
        if not is_online or ix_name not in existing_indexes:
            op.create_index(
                ix_name,
                table_name,
                ["code"],
                unique=False,
            )

        op.execute(
            sa.text(
                f"UPDATE {table_name} "
                "SET code = 'MSG-' || UPPER(SUBSTRING(REPLACE(CAST(id AS VARCHAR(64)), '-', ''), 1, 6)) "
                "WHERE code IS NULL OR TRIM(code) = ''"
            )
        )

    if is_online:
        # Resolve eventuais colisões raras de 6 hex no mesmo workspace entre ambas as tabelas
        dup_rows = bind.execute(
            sa.text(
                "SELECT workspace_id, code FROM ("
                "  SELECT workspace_id, code FROM conversa_thread_messages WHERE code IS NOT NULL "
                "  UNION ALL "
                "  SELECT workspace_id, code FROM conversa_whatsapp_group_messages WHERE code IS NOT NULL"
                ") AS combined "
                "GROUP BY workspace_id, code "
                "HAVING COUNT(*) > 1"
            )
        ).fetchall()

        if dup_rows:
            dup_ws_ids = {str(r[0]) for r in dup_rows}
            for ws_str in dup_ws_ids:
                used_codes: set[str] = set()
                for table_name, _ix_name, _uq_name in _TABLES:
                    rows = bind.execute(
                        sa.text(
                            f"SELECT id, code FROM {table_name} "
                            "WHERE CAST(workspace_id AS VARCHAR(64)) = :ws "
                            "ORDER BY created_at ASC, id ASC"
                        ),
                        {"ws": ws_str},
                    ).fetchall()
                    for row in rows:
                        msg_id = row[0]
                        cur_code = str(row[1] or "").strip().upper()
                        if cur_code and cur_code not in used_codes:
                            used_codes.add(cur_code)
                            continue
                        new_code = _pick_unique_message_code(str(msg_id), used_codes)
                        used_codes.add(new_code)
                        bind.execute(
                            sa.text(f"UPDATE {table_name} SET code = :code WHERE id = :mid"),
                            {"code": new_code, "mid": msg_id},
                        )

    for table_name, _ix_name, uq_name in _TABLES:
        existing_uqs = (
            {uq["name"] for uq in inspector.get_unique_constraints(table_name)}
            if inspector is not None and inspector.has_table(table_name)
            else set()
        )
        if not is_online or uq_name not in existing_uqs:
            with op.batch_alter_table(table_name) as batch_op:
                batch_op.create_unique_constraint(
                    uq_name,
                    ["workspace_id", "code"],
                )


def downgrade() -> None:
    for table_name, ix_name, uq_name in reversed(_TABLES):
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.drop_constraint(uq_name, type_="unique")
            batch_op.drop_index(ix_name)
            batch_op.drop_column("code")
