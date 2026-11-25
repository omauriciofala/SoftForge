"""Adicionar escopos de interação em ai_assistants e vínculo assistant_id em dev_tasks.

Revision ID: 0066_add_assistant_interaction_scopes_and_task_link
Revises: 0065_add_conversa_favorite_folders
Create Date: 2026-11-25 03:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0066_add_assistant_interaction_scopes_and_task_link"
down_revision: str | Sequence[str] | None = "0065_add_conversa_favorite_folders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "postgresql")
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"ai_assistants", "ai_capability_routes", "dev_tasks"}
    )

    if "ai_assistants" in existing_tables:
        asst_cols = (
            {c["name"] for c in inspector.get_columns("ai_assistants")}
            if inspector is not None
            else set()
        )
        if "interaction_scopes" not in asst_cols:
            op.add_column(
                "ai_assistants",
                sa.Column(
                    "interaction_scopes",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'[\"ai_chat\"]'"),
                ),
            )

        if is_online:
            rows = bind.execute(
                sa.text("SELECT id, interaction_scopes FROM ai_assistants")
            ).fetchall()
            asst_table = sa.table(
                "ai_assistants",
                sa.column("id", sa.Uuid()),
                sa.column("interaction_scopes", sa.JSON()),
            )
            for row_id, raw_scopes in rows:
                is_empty = not raw_scopes or (
                    isinstance(raw_scopes, str) and raw_scopes.strip() in ("", "null", "[]")
                )
                if is_empty:
                    bind.execute(
                        asst_table.update()
                        .where(asst_table.c.id == row_id)
                        .values(interaction_scopes=["ai_chat"])
                    )
        else:
            op.execute(
                "UPDATE ai_assistants "
                "SET interaction_scopes = '[\"ai_chat\"]'::json "
                "WHERE interaction_scopes IS NULL OR interaction_scopes::text IN ('', 'null', '[]')"
            )

    if "ai_assistants" in existing_tables and "ai_capability_routes" in existing_tables:
        if is_online:
            route_rows = bind.execute(
                sa.text(
                    "SELECT workspace_id, primary_connection_id, primary_model "
                    "FROM ai_capability_routes "
                    "WHERE capability = 'chat' AND primary_connection_id IS NOT NULL"
                )
            ).fetchall()
            for ws_id, conn_id, model_id in route_rows:
                clean_model = str(model_id).strip() if model_id else None
                if clean_model:
                    bind.execute(
                        sa.text(
                            "UPDATE ai_assistants "
                            "SET provider_connection_id = :conn_id, "
                            "model_override = COALESCE(NULLIF(model_override, ''), :model_id) "
                            "WHERE workspace_id = :ws_id AND provider_connection_id IS NULL"
                        ),
                        {"conn_id": conn_id, "model_id": clean_model, "ws_id": ws_id},
                    )
                else:
                    bind.execute(
                        sa.text(
                            "UPDATE ai_assistants "
                            "SET provider_connection_id = :conn_id "
                            "WHERE workspace_id = :ws_id AND provider_connection_id IS NULL"
                        ),
                        {"conn_id": conn_id, "ws_id": ws_id},
                    )
        elif dialect_name != "sqlite":
            op.execute(
                "UPDATE ai_assistants AS a "
                "SET provider_connection_id = r.primary_connection_id, "
                "model_override = COALESCE(NULLIF(a.model_override, ''), r.primary_model) "
                "FROM ai_capability_routes AS r "
                "WHERE r.workspace_id = a.workspace_id "
                "AND r.capability = 'chat' "
                "AND r.primary_connection_id IS NOT NULL "
                "AND a.provider_connection_id IS NULL"
            )

    if "dev_tasks" in existing_tables:
        dt_cols = (
            {c["name"] for c in inspector.get_columns("dev_tasks")}
            if inspector is not None
            else set()
        )
        dt_indexes = (
            {idx["name"] for idx in inspector.get_indexes("dev_tasks")}
            if inspector is not None
            else set()
        )
        if "assistant_id" not in dt_cols:
            op.add_column(
                "dev_tasks",
                sa.Column("assistant_id", sa.Uuid(), nullable=True),
            )
        if "ix_dev_tasks_assistant_id" not in dt_indexes:
            op.create_index(
                op.f("ix_dev_tasks_assistant_id"),
                "dev_tasks",
                ["assistant_id"],
                unique=False,
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = (
        set(inspector.get_table_names())
        if inspector is not None
        else {"ai_assistants", "dev_tasks"}
    )

    if "dev_tasks" in existing_tables:
        dt_cols = (
            {c["name"] for c in inspector.get_columns("dev_tasks")}
            if inspector is not None
            else {"assistant_id"}
        )
        dt_indexes = (
            {idx["name"] for idx in inspector.get_indexes("dev_tasks")}
            if inspector is not None
            else {"ix_dev_tasks_assistant_id"}
        )
        if "ix_dev_tasks_assistant_id" in dt_indexes:
            op.drop_index(op.f("ix_dev_tasks_assistant_id"), table_name="dev_tasks")
        if "assistant_id" in dt_cols:
            op.drop_column("dev_tasks", "assistant_id")

    if "ai_assistants" in existing_tables:
        asst_cols = (
            {c["name"] for c in inspector.get_columns("ai_assistants")}
            if inspector is not None
            else {"interaction_scopes"}
        )
        if "interaction_scopes" in asst_cols:
            op.drop_column("ai_assistants", "interaction_scopes")
