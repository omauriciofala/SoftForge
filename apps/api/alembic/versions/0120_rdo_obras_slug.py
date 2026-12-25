"""Migração Alembic 0120 — Slug compartilhável da obra RDO (EVP-F76).

Revision ID: 0120_rdo_obras_slug
Revises: 0119_index_created_at_log_tables
Create Date: 2026-12-25 11:50:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0120_rdo_obras_slug"
down_revision: str | Sequence[str] | None = "0119_index_created_at_log_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (padrão de nome ILIKE, slug)
_SEEDS = (
    ("%rondon%", "rnp"),
    ("%dom eliseu%", "deu"),
    ("%tucur%", "tuu"),
    ("%santa luzia%", "slpa"),
)


def upgrade() -> None:
    op.add_column("rdo_obras", sa.Column("slug", sa.String(length=6), nullable=True))
    op.create_index("uq_rdo_obras_ws_slug", "rdo_obras", ["workspace_id", "slug"], unique=True)
    bind = op.get_bind()
    for pattern, slug in _SEEDS:
        # Um único registro por workspace recebe o slug (o mais antigo por id), sem violar a unicidade.
        bind.execute(
            sa.text(
                """
                UPDATE rdo_obras SET slug = :slug
                WHERE id IN (
                    SELECT DISTINCT ON (workspace_id) id FROM rdo_obras
                    WHERE slug IS NULL AND unaccent(lower(nome)) LIKE unaccent(:pattern)
                    ORDER BY workspace_id, created_at
                )
                """
            ),
            {"slug": slug, "pattern": pattern},
        )


def downgrade() -> None:
    op.drop_index("uq_rdo_obras_ws_slug", table_name="rdo_obras")
    op.drop_column("rdo_obras", "slug")
