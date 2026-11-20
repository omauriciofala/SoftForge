"""Add skills hub tables (skill_catalogs, agent_skills, agent_skill_files, skill_catalog_items) with pgvector support.

Revision ID: 0051_add_skills_hub_slice
Revises: 0050_repair_bulk_message_timestamps_and_resolve_72h
Create Date: 2026-11-19 23:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0051_add_skills_hub_slice"
down_revision: str | None = "0050_repair_bulk_message_timestamps_and_resolve_72h"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind is not None and bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "skill_catalogs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("instructions", sa.Text(), server_default="", nullable=False),
        sa.Column("is_public", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_skill_catalogs_id", "skill_catalogs", ["id"])
    op.create_index("ix_skill_catalogs_workspace_id", "skill_catalogs", ["workspace_id"])
    op.create_index("ix_skill_catalogs_slug", "skill_catalogs", ["slug"], unique=True)
    op.create_index("ix_skill_catalogs_is_public", "skill_catalogs", ["is_public"])

    op.create_table(
        "agent_skills",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("skill_md", sa.Text(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("version", sa.String(length=40), server_default="1.0.0", nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("is_public", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("view_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("download_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("embedding", Vector(1536), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_agent_skills_ws_slug"),
    )
    op.create_index("ix_agent_skills_id", "agent_skills", ["id"])
    op.create_index("ix_agent_skills_workspace_id", "agent_skills", ["workspace_id"])
    op.create_index("ix_agent_skills_slug", "agent_skills", ["slug"])
    op.create_index("ix_agent_skills_is_public", "agent_skills", ["is_public"])

    if is_pg:
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_agent_skills_embedding_hnsw "
            "ON agent_skills USING hnsw (embedding vector_cosine_ops);"
        )

    op.create_table(
        "agent_skill_files",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "skill_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("agent_skills.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), server_default="text/markdown", nullable=False),
        sa.Column("size_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=True),
        sa.Column("content_b64", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("skill_id", "path", name="uq_agent_skill_files_skill_path"),
    )
    op.create_index("ix_agent_skill_files_id", "agent_skill_files", ["id"])
    op.create_index("ix_agent_skill_files_skill_id", "agent_skill_files", ["skill_id"])

    op.create_table(
        "skill_catalog_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "catalog_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("skill_catalogs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "skill_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("agent_skills.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("as_resource", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("as_prompt", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("catalog_id", "skill_id", name="uq_skill_catalog_items_pair"),
    )
    op.create_index("ix_skill_catalog_items_id", "skill_catalog_items", ["id"])
    op.create_index("ix_skill_catalog_items_catalog_id", "skill_catalog_items", ["catalog_id"])
    op.create_index("ix_skill_catalog_items_skill_id", "skill_catalog_items", ["skill_id"])


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind is not None and bind.dialect.name == "postgresql"

    op.drop_index("ix_skill_catalog_items_skill_id", table_name="skill_catalog_items")
    op.drop_index("ix_skill_catalog_items_catalog_id", table_name="skill_catalog_items")
    op.drop_index("ix_skill_catalog_items_id", table_name="skill_catalog_items")
    op.drop_table("skill_catalog_items")

    op.drop_index("ix_agent_skill_files_skill_id", table_name="agent_skill_files")
    op.drop_index("ix_agent_skill_files_id", table_name="agent_skill_files")
    op.drop_table("agent_skill_files")

    if is_pg:
        op.execute("DROP INDEX IF EXISTS ix_agent_skills_embedding_hnsw;")
    op.drop_index("ix_agent_skills_is_public", table_name="agent_skills")
    op.drop_index("ix_agent_skills_slug", table_name="agent_skills")
    op.drop_index("ix_agent_skills_workspace_id", table_name="agent_skills")
    op.drop_index("ix_agent_skills_id", table_name="agent_skills")
    op.drop_table("agent_skills")

    op.drop_index("ix_skill_catalogs_is_public", table_name="skill_catalogs")
    op.drop_index("ix_skill_catalogs_slug", table_name="skill_catalogs")
    op.drop_index("ix_skill_catalogs_workspace_id", table_name="skill_catalogs")
    op.drop_index("ix_skill_catalogs_id", table_name="skill_catalogs")
    op.drop_table("skill_catalogs")
