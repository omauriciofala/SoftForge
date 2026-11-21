"""Add AI architecture tables: ai_providers, ai_assistants, ai_prompts, ai_chat links, and conversa transcription.

Revision ID: 0057_add_ai_architecture_catalog_assistants_transcription
Revises: 0056_add_webmail_user_smtp_config
Create Date: 2026-11-21 16:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057_add_ai_architecture_catalog_assistants_transcription"
down_revision: str | None = "0056_add_webmail_user_smtp_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Catálogo de Provedores de IA (`ai_provider_connections`, `ai_provider_models`, `ai_capability_routes`, `ai_usage_logs`)
    op.create_table(
        "ai_provider_connections",
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("provider_slug", sa.String(length=40), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False),
        sa.Column("api_key_last4", sa.String(length=12), nullable=True),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column("extra_headers_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_status", sa.String(length=20), nullable=True),
        sa.Column("last_test_error", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ai_provider_connections_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_provider_connections")),
    )
    op.create_index(op.f("ix_ai_provider_connections_id"), "ai_provider_connections", ["id"])
    op.create_index(
        op.f("ix_ai_provider_connections_workspace_id"),
        "ai_provider_connections",
        ["workspace_id"],
    )
    op.create_index(
        op.f("ix_ai_provider_connections_provider_slug"),
        "ai_provider_connections",
        ["provider_slug"],
    )
    op.create_index(
        op.f("ix_ai_provider_connections_is_active"),
        "ai_provider_connections",
        ["is_active"],
    )

    op.create_table(
        "ai_provider_models",
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("connection_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("capabilities_json", sa.JSON(), nullable=False),
        sa.Column("context_window", sa.Integer(), nullable=True),
        sa.Column("pricing_json", sa.JSON(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_synced", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ai_provider_models_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["ai_provider_connections.id"],
            name=op.f("fk_ai_provider_models_connection_id_ai_provider_connections"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_provider_models")),
        sa.UniqueConstraint("connection_id", "model_id", name="uq_ai_provider_models_conn_model"),
    )
    op.create_index(op.f("ix_ai_provider_models_id"), "ai_provider_models", ["id"])
    op.create_index(
        op.f("ix_ai_provider_models_workspace_id"),
        "ai_provider_models",
        ["workspace_id"],
    )
    op.create_index(
        op.f("ix_ai_provider_models_connection_id"),
        "ai_provider_models",
        ["connection_id"],
    )
    op.create_index(
        op.f("ix_ai_provider_models_is_enabled"),
        "ai_provider_models",
        ["is_enabled"],
    )

    op.create_table(
        "ai_capability_routes",
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("capability", sa.String(length=40), nullable=False),
        sa.Column("primary_connection_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("primary_model", sa.String(length=160), nullable=True),
        sa.Column("fallback_connection_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("fallback_model", sa.String(length=160), nullable=True),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ai_capability_routes_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["primary_connection_id"],
            ["ai_provider_connections.id"],
            name=op.f("fk_ai_cap_routes_primary_conn_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["fallback_connection_id"],
            ["ai_provider_connections.id"],
            name=op.f("fk_ai_cap_routes_fallback_conn_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_capability_routes")),
        sa.UniqueConstraint("workspace_id", "capability", name="uq_ai_capability_routes_ws_cap"),
    )
    op.create_index(op.f("ix_ai_capability_routes_id"), "ai_capability_routes", ["id"])
    op.create_index(
        op.f("ix_ai_capability_routes_workspace_id"),
        "ai_capability_routes",
        ["workspace_id"],
    )
    op.create_index(
        op.f("ix_ai_capability_routes_capability"),
        "ai_capability_routes",
        ["capability"],
    )
    op.create_index(
        op.f("ix_ai_capability_routes_primary_connection_id"),
        "ai_capability_routes",
        ["primary_connection_id"],
    )
    op.create_index(
        op.f("ix_ai_capability_routes_fallback_connection_id"),
        "ai_capability_routes",
        ["fallback_connection_id"],
    )

    op.create_table(
        "ai_usage_logs",
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("connection_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("provider_slug", sa.String(length=40), nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=False),
        sa.Column("capability", sa.String(length=40), nullable=False),
        sa.Column("source_module", sa.String(length=60), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("audio_seconds", sa.Float(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="success", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ai_usage_logs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ai_usage_logs_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["ai_provider_connections.id"],
            name=op.f("fk_ai_usage_logs_connection_id_ai_provider_connections"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_usage_logs")),
    )
    op.create_index(op.f("ix_ai_usage_logs_id"), "ai_usage_logs", ["id"])
    op.create_index(op.f("ix_ai_usage_logs_workspace_id"), "ai_usage_logs", ["workspace_id"])
    op.create_index(op.f("ix_ai_usage_logs_user_id"), "ai_usage_logs", ["user_id"])
    op.create_index(op.f("ix_ai_usage_logs_connection_id"), "ai_usage_logs", ["connection_id"])
    op.create_index(op.f("ix_ai_usage_logs_provider_slug"), "ai_usage_logs", ["provider_slug"])
    op.create_index(op.f("ix_ai_usage_logs_capability"), "ai_usage_logs", ["capability"])
    op.create_index(op.f("ix_ai_usage_logs_source_module"), "ai_usage_logs", ["source_module"])
    op.create_index(op.f("ix_ai_usage_logs_status"), "ai_usage_logs", ["status"])
    op.create_index("ix_ai_usage_logs_ws_created", "ai_usage_logs", ["workspace_id", "created_at"])

    # 2. Biblioteca de Prompts e Assistentes (`ai_prompt_templates`, `ai_assistants`)
    op.create_table(
        "ai_prompt_templates",
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=60), server_default="geral", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("variables_json", sa.JSON(), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ai_prompt_templates_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_ai_prompt_templates_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_prompt_templates")),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_ai_prompt_templates_ws_slug"),
    )
    op.create_index(op.f("ix_ai_prompt_templates_id"), "ai_prompt_templates", ["id"])
    op.create_index(
        op.f("ix_ai_prompt_templates_workspace_id"),
        "ai_prompt_templates",
        ["workspace_id"],
    )
    op.create_index(
        op.f("ix_ai_prompt_templates_category"),
        "ai_prompt_templates",
        ["category"],
    )
    op.create_index(
        op.f("ix_ai_prompt_templates_is_active"),
        "ai_prompt_templates",
        ["is_active"],
    )
    op.create_index(
        op.f("ix_ai_prompt_templates_created_by_user_id"),
        "ai_prompt_templates",
        ["created_by_user_id"],
    )

    op.create_table(
        "ai_assistants",
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon", sa.String(length=60), server_default="robot", nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("prompt_template_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("provider_connection_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("model_override", sa.String(length=160), nullable=True),
        sa.Column("temperature", sa.Float(), server_default="0.7", nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column("rag_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ai_assistants_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["prompt_template_id"],
            ["ai_prompt_templates.id"],
            name=op.f("fk_ai_assistants_prompt_template_id_ai_prompt_templates"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["provider_connection_id"],
            ["ai_provider_connections.id"],
            name=op.f("fk_ai_assistants_provider_conn_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_ai_assistants_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_assistants")),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_ai_assistants_ws_slug"),
    )
    op.create_index(op.f("ix_ai_assistants_id"), "ai_assistants", ["id"])
    op.create_index(op.f("ix_ai_assistants_workspace_id"), "ai_assistants", ["workspace_id"])
    op.create_index(
        op.f("ix_ai_assistants_prompt_template_id"),
        "ai_assistants",
        ["prompt_template_id"],
    )
    op.create_index(
        op.f("ix_ai_assistants_provider_connection_id"),
        "ai_assistants",
        ["provider_connection_id"],
    )
    op.create_index(op.f("ix_ai_assistants_is_default"), "ai_assistants", ["is_default"])
    op.create_index(op.f("ix_ai_assistants_is_active"), "ai_assistants", ["is_active"])
    op.create_index(
        op.f("ix_ai_assistants_created_by_user_id"),
        "ai_assistants",
        ["created_by_user_id"],
    )

    # 3. Evolução de `ai_conversations` e `ai_messages`
    op.add_column(
        "ai_conversations",
        sa.Column("assistant_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "ai_conversations",
        sa.Column("provider_connection_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index(op.f("ix_ai_conversations_assistant_id"), "ai_conversations", ["assistant_id"])
    op.create_index(
        op.f("ix_ai_conversations_provider_connection_id"),
        "ai_conversations",
        ["provider_connection_id"],
    )
    with op.batch_alter_table("ai_conversations") as batch_op:
        batch_op.create_foreign_key(
            "fk_ai_conversations_assistant_id_ai_assistants",
            "ai_assistants",
            ["assistant_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_ai_conversations_provider_conn_id",
            "ai_provider_connections",
            ["provider_connection_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.add_column("ai_messages", sa.Column("prompt_tokens", sa.Integer(), nullable=True))
    op.add_column("ai_messages", sa.Column("completion_tokens", sa.Integer(), nullable=True))
    op.add_column("ai_messages", sa.Column("latency_ms", sa.Integer(), nullable=True))

    # 4. Transcrição sob demanda em `conversa_thread_messages` e `conversa_whatsapp_group_messages`
    for tbl in ("conversa_thread_messages", "conversa_whatsapp_group_messages"):
        op.add_column(tbl, sa.Column("transcription_text", sa.Text(), nullable=True))
        op.add_column(
            tbl,
            sa.Column(
                "transcription_status",
                sa.String(length=20),
                server_default="none",
                nullable=False,
            ),
        )
        op.add_column(tbl, sa.Column("transcription_provider", sa.String(length=40), nullable=True))
        op.add_column(tbl, sa.Column("transcription_model", sa.String(length=160), nullable=True))
        op.add_column(tbl, sa.Column("transcription_error", sa.Text(), nullable=True))
        op.add_column(tbl, sa.Column("transcribed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for tbl in ("conversa_whatsapp_group_messages", "conversa_thread_messages"):
        with op.batch_alter_table(tbl) as batch_op:
            batch_op.drop_column("transcribed_at")
            batch_op.drop_column("transcription_error")
            batch_op.drop_column("transcription_model")
            batch_op.drop_column("transcription_provider")
            batch_op.drop_column("transcription_status")
            batch_op.drop_column("transcription_text")

    with op.batch_alter_table("ai_messages") as batch_op:
        batch_op.drop_column("latency_ms")
        batch_op.drop_column("completion_tokens")
        batch_op.drop_column("prompt_tokens")

    with op.batch_alter_table("ai_conversations") as batch_op:
        batch_op.drop_constraint(
            "fk_ai_conversations_provider_conn_id",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "fk_ai_conversations_assistant_id_ai_assistants",
            type_="foreignkey",
        )
    op.drop_index(op.f("ix_ai_conversations_provider_connection_id"), table_name="ai_conversations")
    op.drop_index(op.f("ix_ai_conversations_assistant_id"), table_name="ai_conversations")
    with op.batch_alter_table("ai_conversations") as batch_op:
        batch_op.drop_column("provider_connection_id")
        batch_op.drop_column("assistant_id")

    op.drop_index(op.f("ix_ai_assistants_created_by_user_id"), table_name="ai_assistants")
    op.drop_index(op.f("ix_ai_assistants_is_active"), table_name="ai_assistants")
    op.drop_index(op.f("ix_ai_assistants_is_default"), table_name="ai_assistants")
    op.drop_index(op.f("ix_ai_assistants_provider_connection_id"), table_name="ai_assistants")
    op.drop_index(op.f("ix_ai_assistants_prompt_template_id"), table_name="ai_assistants")
    op.drop_index(op.f("ix_ai_assistants_workspace_id"), table_name="ai_assistants")
    op.drop_index(op.f("ix_ai_assistants_id"), table_name="ai_assistants")
    op.drop_table("ai_assistants")

    op.drop_index(op.f("ix_ai_prompt_templates_created_by_user_id"), table_name="ai_prompt_templates")
    op.drop_index(op.f("ix_ai_prompt_templates_is_active"), table_name="ai_prompt_templates")
    op.drop_index(op.f("ix_ai_prompt_templates_category"), table_name="ai_prompt_templates")
    op.drop_index(op.f("ix_ai_prompt_templates_workspace_id"), table_name="ai_prompt_templates")
    op.drop_index(op.f("ix_ai_prompt_templates_id"), table_name="ai_prompt_templates")
    op.drop_table("ai_prompt_templates")

    op.drop_index("ix_ai_usage_logs_ws_created", table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_status"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_source_module"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_capability"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_provider_slug"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_connection_id"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_user_id"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_workspace_id"), table_name="ai_usage_logs")
    op.drop_index(op.f("ix_ai_usage_logs_id"), table_name="ai_usage_logs")
    op.drop_table("ai_usage_logs")

    op.drop_index(
        op.f("ix_ai_capability_routes_fallback_connection_id"),
        table_name="ai_capability_routes",
    )
    op.drop_index(
        op.f("ix_ai_capability_routes_primary_connection_id"),
        table_name="ai_capability_routes",
    )
    op.drop_index(op.f("ix_ai_capability_routes_capability"), table_name="ai_capability_routes")
    op.drop_index(op.f("ix_ai_capability_routes_workspace_id"), table_name="ai_capability_routes")
    op.drop_index(op.f("ix_ai_capability_routes_id"), table_name="ai_capability_routes")
    op.drop_table("ai_capability_routes")

    op.drop_index(op.f("ix_ai_provider_models_is_enabled"), table_name="ai_provider_models")
    op.drop_index(op.f("ix_ai_provider_models_connection_id"), table_name="ai_provider_models")
    op.drop_index(op.f("ix_ai_provider_models_workspace_id"), table_name="ai_provider_models")
    op.drop_index(op.f("ix_ai_provider_models_id"), table_name="ai_provider_models")
    op.drop_table("ai_provider_models")

    op.drop_index(op.f("ix_ai_provider_connections_is_active"), table_name="ai_provider_connections")
    op.drop_index(
        op.f("ix_ai_provider_connections_provider_slug"),
        table_name="ai_provider_connections",
    )
    op.drop_index(
        op.f("ix_ai_provider_connections_workspace_id"),
        table_name="ai_provider_connections",
    )
    op.drop_index(op.f("ix_ai_provider_connections_id"), table_name="ai_provider_connections")
    op.drop_table("ai_provider_connections")
