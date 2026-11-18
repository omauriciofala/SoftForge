"""Add unique short reference code (CNV-XXXX) to conversa_threads with collision-free backfill.

Revision ID: 0046_add_conversa_thread_code
Revises: 0045_add_conversa_contact_person_link
Create Date: 2026-11-18 11:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046_add_conversa_thread_code"
down_revision: str | None = "0045_add_conversa_contact_person_link"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pick_deterministic_thread_code(thread_id_hex: str, used_codes: set[str]) -> str:
    clean = thread_id_hex.replace("-", "").upper()
    for offset in range(0, max(len(clean) - 3, 1), 2):
        chunk = clean[offset : offset + 4]
        if len(chunk) == 4:
            cand = f"CNV-{chunk}"
            if cand not in used_codes:
                return cand
    for idx in range(0x10000):
        cand = f"CNV-{idx:04X}"
        if cand not in used_codes:
            return cand
    return f"CNV-{clean[:6]}"


def upgrade() -> None:
    op.add_column(
        "conversa_threads",
        sa.Column("code", sa.String(length=24), nullable=True),
    )
    op.create_index(
        "ix_conversa_threads_code",
        "conversa_threads",
        ["code"],
        unique=False,
    )

    bind = op.get_bind()
    # Em modo --sql offline (verify.py), evita SELECT interativo e usa expressão determinística
    if getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False):
        rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, code FROM conversa_threads ORDER BY started_at ASC, id ASC"
            )
        ).fetchall()
        used_by_ws: dict[str, set[str]] = {}
        for row in rows:
            ws_key = str(row[1])
            existing = str(row[2]).strip().upper() if row[2] else ""
            if existing:
                used_by_ws.setdefault(ws_key, set()).add(existing)

        for row in rows:
            tid = row[0]
            ws_key = str(row[1])
            existing = str(row[2]).strip().upper() if row[2] else ""
            if existing:
                continue
            ws_used = used_by_ws.setdefault(ws_key, set())
            chosen = _pick_deterministic_thread_code(str(tid), ws_used)
            ws_used.add(chosen)
            bind.execute(
                sa.text("UPDATE conversa_threads SET code = :code WHERE id = :tid"),
                {"code": chosen, "tid": tid},
            )
    else:
        op.execute(
            sa.text(
                "UPDATE conversa_threads SET code = 'CNV-' || UPPER(SUBSTRING(REPLACE(CAST(id AS VARCHAR(64)), '-', ''), 1, 4)) WHERE code IS NULL"
            )
        )

    with op.batch_alter_table("conversa_threads") as batch_op:
        batch_op.create_unique_constraint(
            "uq_conversa_threads_ws_code",
            ["workspace_id", "code"],
        )


def downgrade() -> None:
    with op.batch_alter_table("conversa_threads") as batch_op:
        batch_op.drop_constraint("uq_conversa_threads_ws_code", type_="unique")
        batch_op.drop_index("ix_conversa_threads_code")
        batch_op.drop_column("code")
