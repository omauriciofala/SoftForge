"""Add unique alphanumeric code (XXX-XXX) and terminal_session_id link to dev_tasks.

Revision ID: 0053_add_dev_task_code_and_session_link
Revises: 0052_add_skill_articles_blog
Create Date: 2026-11-20 20:15:00.000000
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053_add_dev_task_code_and_session_link"
down_revision: str | None = "0052_add_skill_articles_blog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TASK_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _encode_30bit_task_code(val: int) -> str:
    chars: list[str] = []
    cur = val & ((1 << 30) - 1)
    for _ in range(6):
        chars.append(TASK_CODE_ALPHABET[cur & 31])
        cur >>= 5
    return f"{''.join(chars[:3])}-{''.join(chars[3:])}"


def _pick_deterministic_task_code(
    task_id: object, task_number: int, used_codes: set[str]
) -> str:
    try:
        seed_int = uuid.UUID(str(task_id)).int
    except Exception:
        seed_int = (int(task_number) + 1) * 0x9E3779B97F4A7C15
    for shift in range(0, 100, 5):
        cand = _encode_30bit_task_code((seed_int >> shift) ^ (int(task_number) * 2654435761))
        if cand not in used_codes:
            return cand
    salt = int(task_number) + 1
    while True:
        salt = (salt * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
        cand = _encode_30bit_task_code(salt >> 34)
        if cand not in used_codes:
            return cand


def upgrade() -> None:
    op.add_column(
        "dev_tasks",
        sa.Column("code", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "dev_tasks",
        sa.Column("terminal_session_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_dev_tasks_code", "dev_tasks", ["code"], unique=False)
    op.create_index(
        "ix_dev_tasks_terminal_session_id",
        "dev_tasks",
        ["terminal_session_id"],
        unique=False,
    )

    bind = op.get_bind()
    if getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False):
        rows = bind.execute(
            sa.text(
                "SELECT id, workspace_id, task_number, code "
                "FROM dev_tasks ORDER BY task_number ASC, created_at ASC, id ASC"
            )
        ).fetchall()
        used_by_ws: dict[str, set[str]] = {}
        for row in rows:
            ws_key = str(row[1])
            existing = str(row[3]).strip().upper() if row[3] else ""
            if existing:
                used_by_ws.setdefault(ws_key, set()).add(existing)

        for row in rows:
            tid = row[0]
            ws_key = str(row[1])
            task_num = int(row[2] or 1)
            existing = str(row[3]).strip().upper() if row[3] else ""
            if existing:
                continue
            ws_used = used_by_ws.setdefault(ws_key, set())
            chosen = _pick_deterministic_task_code(tid, task_num, ws_used)
            ws_used.add(chosen)
            bind.execute(
                sa.text("UPDATE dev_tasks SET code = :code WHERE id = :tid"),
                {"code": chosen, "tid": tid},
            )
    else:
        op.execute(
            sa.text(
                "UPDATE dev_tasks "
                "SET code = SUBSTRING(UPPER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')), 1, 3) "
                "|| '-' || SUBSTRING(UPPER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')), 4, 3) "
                "WHERE code IS NULL"
            )
        )

    with op.batch_alter_table("dev_tasks") as batch_op:
        batch_op.alter_column(
            "code",
            existing_type=sa.String(length=16),
            nullable=False,
        )
        batch_op.create_unique_constraint(
            "uq_dev_tasks_workspace_code",
            ["workspace_id", "code"],
        )


def downgrade() -> None:
    with op.batch_alter_table("dev_tasks") as batch_op:
        batch_op.drop_constraint("uq_dev_tasks_workspace_code", type_="unique")
    op.drop_index("ix_dev_tasks_terminal_session_id", table_name="dev_tasks")
    op.drop_index("ix_dev_tasks_code", table_name="dev_tasks")
    with op.batch_alter_table("dev_tasks") as batch_op:
        batch_op.drop_column("terminal_session_id")
        batch_op.drop_column("code")
