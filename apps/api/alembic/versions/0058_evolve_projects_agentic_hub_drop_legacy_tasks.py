"""Evolve projects into Agentic Context Hub and drop legacy tasks table.

Revision ID: 0058_evolve_projects_agentic_hub_drop_legacy_tasks
Revises: 0057_add_ai_architecture_catalog_assistants_transcription
Create Date: 2026-11-22 20:35:00.000000
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0058_evolve_projects_agentic_hub_drop_legacy_tasks"
down_revision: str | None = "0057_add_ai_architecture_catalog_assistants_transcription"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _slugify_project(raw: str | None) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "projeto")[:90]


def upgrade() -> None:
    op.add_column("projects", sa.Column("slug", sa.String(length=100), nullable=True))
    op.add_column(
        "projects",
        sa.Column("kind", sa.String(length=32), server_default="project", nullable=False),
    )
    op.add_column(
        "projects",
        sa.Column("status", sa.String(length=32), server_default="active", nullable=False),
    )
    op.add_column("projects", sa.Column("domain", sa.String(length=160), nullable=True))
    op.add_column("projects", sa.Column("dev_path", sa.String(length=255), nullable=True))
    op.add_column("projects", sa.Column("prod_path", sa.String(length=255), nullable=True))
    op.add_column("projects", sa.Column("git_repo_url", sa.String(length=255), nullable=True))
    op.add_column("projects", sa.Column("stack", sa.String(length=160), nullable=True))
    op.add_column("projects", sa.Column("obsidian_path", sa.String(length=255), nullable=True))

    op.create_index("ix_projects_slug", "projects", ["slug"], unique=False)
    op.create_index("ix_projects_domain", "projects", ["domain"], unique=False)

    op.execute(sa.text("UPDATE projects SET status = 'archived' WHERE is_archived = true"))

    bind = op.get_bind()
    is_online = bool(getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False))
    if is_online:
        rows = bind.execute(
            sa.text("SELECT id, workspace_id, name, slug FROM projects ORDER BY created_at ASC, id ASC")
        ).fetchall()
        used_by_ws: dict[str, set[str]] = {}
        for row in rows:
            ws_key = str(row[1])
            existing = str(row[3] or "").strip().lower()
            if existing:
                used_by_ws.setdefault(ws_key, set()).add(existing)

        for row in rows:
            proj_id = row[0]
            ws_key = str(row[1])
            proj_name = row[2]
            existing = str(row[3] or "").strip().lower()
            if existing:
                continue
            ws_used = used_by_ws.setdefault(ws_key, set())
            base = _slugify_project(str(proj_name or ""))
            candidate = base
            suffix = 2
            while candidate in ws_used:
                tag = f"-{suffix}"
                candidate = f"{base[: 100 - len(tag)]}{tag}"
                suffix += 1
            ws_used.add(candidate)
            bind.execute(
                sa.text("UPDATE projects SET slug = :slug WHERE id = :pid"),
                {"slug": candidate, "pid": proj_id},
            )
    else:
        op.execute(
            sa.text(
                "UPDATE projects "
                "SET slug = LOWER(REPLACE(CAST(id AS VARCHAR(64)), '-', '')) "
                "WHERE slug IS NULL"
            )
        )

    with op.batch_alter_table("projects") as batch_op:
        batch_op.alter_column(
            "slug",
            existing_type=sa.String(length=100),
            nullable=False,
        )
        batch_op.create_unique_constraint(
            "uq_projects_workspace_slug",
            ["workspace_id", "slug"],
        )

    has_dev_tasks = True
    has_legacy_tasks = True
    if is_online:
        inspector = sa.inspect(bind)
        has_dev_tasks = inspector.has_table("dev_tasks")
        has_legacy_tasks = inspector.has_table("tasks")

    if has_dev_tasks:
        op.execute(
            sa.text(
                "UPDATE dev_tasks "
                "SET project_id = ("
                "  SELECT p.id "
                "  FROM projects p "
                "  WHERE p.workspace_id = dev_tasks.workspace_id "
                "    AND p.domain IS NOT NULL "
                "    AND LOWER(p.domain) = LOWER(dev_tasks.domain_target) "
                "  ORDER BY p.created_at ASC "
                "  LIMIT 1"
                ") "
                "WHERE project_id IS NULL "
                "  AND domain_target IS NOT NULL"
            )
        )

    if has_legacy_tasks:
        op.drop_table("tasks")


def downgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=50), server_default="todo", nullable=False),
        sa.Column("priority", sa.String(length=50), server_default="medium", nullable=False),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "assigned_to_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tasks_id", "tasks", ["id"], unique=False)
    op.create_index("ix_tasks_project_id", "tasks", ["project_id"], unique=False)

    op.drop_index("ix_projects_domain", table_name="projects")
    op.drop_index("ix_projects_slug", table_name="projects")
    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_constraint("uq_projects_workspace_slug", type_="unique")
        batch_op.drop_column("obsidian_path")
        batch_op.drop_column("stack")
        batch_op.drop_column("git_repo_url")
        batch_op.drop_column("prod_path")
        batch_op.drop_column("dev_path")
        batch_op.drop_column("domain")
        batch_op.drop_column("status")
        batch_op.drop_column("kind")
        batch_op.drop_column("slug")
