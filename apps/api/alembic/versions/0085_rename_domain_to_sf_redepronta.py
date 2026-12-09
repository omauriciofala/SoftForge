"""Migração Alembic 0085 — Renomeia referências de domínio para sf.redepronta.com.

Revision ID: 0085_rename_domain_to_sf_redepronta
Revises: 0084_uppercase_pessoas_names
Create Date: 2026-12-08 17:05:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0085_rename_domain_to_sf_redepronta"
down_revision: str | Sequence[str] | None = "0084_uppercase_pessoas_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )

    with op.batch_alter_table("dev_tasks", schema=None) as batch_op:
        batch_op.alter_column(
            "domain_target",
            existing_type=sa.String(length=120),
            existing_nullable=False,
            existing_server_default=sa.text("'softforge.redepronta.com'"),
            server_default=sa.text("'sf.redepronta.com'"),
        )

    if not is_online:
        return

    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "dev_tasks" in tables:
        dev_tasks_tbl = sa.table("dev_tasks", sa.column("domain_target", sa.String(120)))
        bind.execute(
            sa.update(dev_tasks_tbl)
            .where(dev_tasks_tbl.c.domain_target == "softforge.redepronta.com")
            .values(domain_target="sf.redepronta.com")
        )

    if "projects" in tables:
        projects_tbl = sa.table(
            "projects",
            sa.column("slug", sa.String(80)),
            sa.column("domain", sa.String(160)),
            sa.column("dev_path", sa.String(255)),
            sa.column("prod_path", sa.String(255)),
            sa.column("obsidian_path", sa.String(255)),
        )
        bind.execute(
            sa.update(projects_tbl)
            .where(
                sa.or_(
                    projects_tbl.c.domain == "softforge.redepronta.com",
                    projects_tbl.c.slug == "softforge",
                )
            )
            .values(
                domain="sf.redepronta.com",
                dev_path="/var/www/dev-sf.redepronta.com",
                prod_path="/var/www/sf.redepronta.com",
                obsidian_path="5. Agêntico/Projetos/sf.redepronta.com",
            )
        )

    if "observer_reports" in tables:
        cols = {c["name"] for c in inspector.get_columns("observer_reports")}
        if "domain_target" in cols:
            obs_tbl = sa.table("observer_reports", sa.column("domain_target", sa.String(120)))
            bind.execute(
                sa.update(obs_tbl)
                .where(obs_tbl.c.domain_target == "softforge.redepronta.com")
                .values(domain_target="sf.redepronta.com")
            )


def downgrade() -> None:
    with op.batch_alter_table("dev_tasks", schema=None) as batch_op:
        batch_op.alter_column(
            "domain_target",
            existing_type=sa.String(length=120),
            existing_nullable=False,
            existing_server_default=sa.text("'sf.redepronta.com'"),
            server_default=sa.text("'softforge.redepronta.com'"),
        )
