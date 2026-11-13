"""Add suprimentos_justification_types table and seed default types per workspace.

Revision ID: 0038_add_suprimentos_justification_types
Revises: 0037_link_pessoas_persons_to_users
Create Date: 2026-11-13 11:40:00.000000
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import context, op

revision: str = "0038_add_suprimentos_justification_types"
down_revision: str | None = "0037_link_pessoas_persons_to_users"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_SEED_TYPES: list[tuple[int, str, str, bool]] = [
    (
        1,
        "APLICADO EM CAMPO",
        "Material instalado ou consumido em atendimento de campo",
        True,
    ),
    (
        2,
        "MATERIAL EM CARGA",
        "Material em posse/carga operacional de técnico ou equipe",
        False,
    ),
    (
        3,
        "TRANSFERÊNCIA ENTRE DEPÓSITOS (TF)",
        "Material movimentado por transferência entre depósitos",
        False,
    ),
    (
        4,
        "DEVOLUÇÃO / REVERSA",
        "Material devolvido ou em fluxo de logística reversa",
        False,
    ),
    (
        5,
        "FURTO / ROUBO / EXTRAVIO (B.O.)",
        "Sinistro ou extravio documentado com Boletim de Ocorrência",
        False,
    ),
    (
        6,
        "MATERIAL COM DEFEITO / RMA",
        "Material avariado ou encaminhado para garantia/RMA",
        False,
    ),
    (
        7,
        "ERRO DE LANÇAMENTO / SISTEMA",
        "Divergência decorrente de apontamento sistêmico ou lançamento",
        False,
    ),
]


def upgrade() -> None:
    op.create_table(
        "suprimentos_justification_types",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=280), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_suprimentos_justification_types_workspace_id",
        "suprimentos_justification_types",
        ["workspace_id"],
        unique=False,
    )

    if context.is_offline_mode():
        return

    bind = op.get_bind()
    ws_rows = bind.execute(sa.text("SELECT id FROM workspaces")).fetchall()
    if ws_rows:
        just_table = sa.table(
            "suprimentos_justification_types",
            sa.column("id", sa.Uuid()),
            sa.column("workspace_id", sa.Uuid()),
            sa.column("code", sa.Integer()),
            sa.column("name", sa.String()),
            sa.column("description", sa.String()),
            sa.column("is_default", sa.Boolean()),
            sa.column("is_active", sa.Boolean()),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
        )
        now = datetime.now(UTC)
        seed_rows = []
        for (raw_ws_id,) in ws_rows:
            ws_uuid = (
                raw_ws_id
                if isinstance(raw_ws_id, uuid.UUID)
                else uuid.UUID(str(raw_ws_id))
            )
            for code, name, desc, is_default in DEFAULT_SEED_TYPES:
                seed_rows.append(
                    {
                        "id": uuid.uuid4(),
                        "workspace_id": ws_uuid,
                        "code": code,
                        "name": name,
                        "description": desc,
                        "is_default": is_default,
                        "is_active": True,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
        op.bulk_insert(just_table, seed_rows)


def downgrade() -> None:
    op.drop_index(
        "ix_suprimentos_justification_types_workspace_id",
        table_name="suprimentos_justification_types",
    )
    op.drop_table("suprimentos_justification_types")
