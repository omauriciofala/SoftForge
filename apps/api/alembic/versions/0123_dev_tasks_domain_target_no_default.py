"""Migração Alembic 0123 — remove o domínio fixo do padrão de dev_tasks.domain_target.

O domínio passa a vir de `FRONTEND_URL` na aplicação. Nenhuma linha existente muda.

Revision ID: 0123_dev_tasks_domain_target_no_default
Revises: 0122_add_design_studio_blueprints_and_blocks
Create Date: 2026-12-27 18:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0123_dev_tasks_domain_target_no_default"
down_revision: str | Sequence[str] | None = "0122_add_design_studio_blueprints_and_blocks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("dev_tasks", "domain_target", existing_type=sa.String(length=120), server_default=None)


def downgrade() -> None:
    op.alter_column(
        "dev_tasks",
        "domain_target",
        existing_type=sa.String(length=120),
        server_default="sf.redepronta.com",
    )
