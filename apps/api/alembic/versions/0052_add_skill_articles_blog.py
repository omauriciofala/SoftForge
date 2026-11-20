"""Add skill_articles table for the Skills Hub blog and Antigravity CLI documentation.

Revision ID: 0052_add_skill_articles_blog
Revises: 0051_add_skills_hub_slice
Create Date: 2026-11-20 15:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052_add_skill_articles_blog"
down_revision: str | None = "0051_add_skills_hub_slice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "skill_articles",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("content_md", sa.Text(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_featured", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("view_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_skill_articles_ws_slug"),
    )
    op.create_index("ix_skill_articles_id", "skill_articles", ["id"])
    op.create_index("ix_skill_articles_workspace_id", "skill_articles", ["workspace_id"])
    op.create_index("ix_skill_articles_slug", "skill_articles", ["slug"])
    op.create_index("ix_skill_articles_is_published", "skill_articles", ["is_published"])
    op.create_index("ix_skill_articles_is_featured", "skill_articles", ["is_featured"])


def downgrade() -> None:
    op.drop_index("ix_skill_articles_is_featured", table_name="skill_articles")
    op.drop_index("ix_skill_articles_is_published", table_name="skill_articles")
    op.drop_index("ix_skill_articles_slug", table_name="skill_articles")
    op.drop_index("ix_skill_articles_workspace_id", table_name="skill_articles")
    op.drop_index("ix_skill_articles_id", table_name="skill_articles")
    op.drop_table("skill_articles")
