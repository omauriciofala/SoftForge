"""Migração Alembic 0122 — Tabelas design_blueprints (BP-XXXX) e design_blocks (ADR-0024 Fase 3).

Revision ID: 0122_add_design_studio_blueprints_and_blocks
Revises: 0121_dev_solicitations_and_execution_mode
Create Date: 2026-12-25 20:35:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0122_add_design_studio_blueprints_and_blocks"
down_revision: str | Sequence[str] | None = "0121_dev_solicitations_and_execution_mode"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "design_blueprints",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("design_system", sa.String(length=40), nullable=False, server_default="sf-design"),
        sa.Column("target_feature", sa.String(length=80), nullable=True),
        sa.Column("layout_json", sa.JSON(), nullable=False),
        sa.Column("generated_tsx", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "code", name="uq_design_blueprints_workspace_code"),
    )
    op.create_index("ix_design_blueprints_workspace_id", "design_blueprints", ["workspace_id"])
    op.create_index("ix_design_blueprints_code", "design_blueprints", ["code"])

    op.create_table(
        "design_blocks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False, server_default="composicao"),
        sa.Column("design_system", sa.String(length=40), nullable=False, server_default="sf-design"),
        sa.Column("description", sa.String(length=240), nullable=True),
        sa.Column("nodes_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_design_blocks_workspace_slug"),
    )
    op.create_index("ix_design_blocks_workspace_id", "design_blocks", ["workspace_id"])
    op.create_index("ix_design_blocks_slug", "design_blocks", ["slug"])


def downgrade() -> None:
    op.drop_index("ix_design_blocks_slug", table_name="design_blocks")
    op.drop_index("ix_design_blocks_workspace_id", table_name="design_blocks")
    op.drop_table("design_blocks")

    op.drop_index("ix_design_blueprints_code", table_name="design_blueprints")
    op.drop_index("ix_design_blueprints_workspace_id", table_name="design_blueprints")
    op.drop_table("design_blueprints")
