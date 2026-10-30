"""Add Conversa CRM Phase 3 tables (pipeline leads, stage events, bookings, agent configs, lab runs, capi events).

Revision ID: 0023_add_conversa_phase3_slices
Revises: 0022_add_conversa_phase2_slices
Create Date: 2026-10-30 11:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_add_conversa_phase3_slices"
down_revision: str | None = "0022_add_conversa_phase2_slices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. conversa_leads
    op.create_table(
        "conversa_leads",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversa_contacts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("stage", sa.String(length=40), nullable=False, server_default="novo"),
        sa.Column("estimated_value_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source", sa.String(length=40), nullable=False, server_default="organico"),
        sa.Column("ctwa_clid", sa.String(length=160), nullable=True),
        sa.Column("campaign_name", sa.String(length=160), nullable=True),
        sa.Column("assigned_to_name", sa.String(length=140), nullable=True),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_conversa_leads_workspace_id", "conversa_leads", ["workspace_id"])
    op.create_index("ix_conversa_leads_contact_id", "conversa_leads", ["contact_id"])
    op.create_index("ix_conversa_leads_stage", "conversa_leads", ["stage"])
    op.create_index("ix_conversa_leads_source", "conversa_leads", ["source"])
    op.create_index("ix_conversa_leads_is_test", "conversa_leads", ["is_test"])

    # 2. conversa_lead_stage_events
    op.create_table(
        "conversa_lead_stage_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversa_leads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_stage", sa.String(length=40), nullable=True),
        sa.Column("to_stage", sa.String(length=40), nullable=False),
        sa.Column("actor_type", sa.String(length=30), nullable=False, server_default="operator"),
        sa.Column("actor_name", sa.String(length=140), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_conversa_lead_stage_events_workspace_id",
        "conversa_lead_stage_events",
        ["workspace_id"],
    )
    op.create_index(
        "ix_conversa_lead_stage_events_lead_id",
        "conversa_lead_stage_events",
        ["lead_id"],
    )

    # 3. conversa_bookings
    op.create_table(
        "conversa_bookings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversa_contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversa_leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column(
            "specialist_name",
            sa.String(length=140),
            nullable=False,
            server_default="Especialista Principal",
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="scheduled"),
        sa.Column(
            "meeting_provider",
            sa.String(length=40),
            nullable=False,
            server_default="google_meet",
        ),
        sa.Column("meeting_url", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_conversa_bookings_workspace_id", "conversa_bookings", ["workspace_id"])
    op.create_index("ix_conversa_bookings_contact_id", "conversa_bookings", ["contact_id"])
    op.create_index("ix_conversa_bookings_lead_id", "conversa_bookings", ["lead_id"])
    op.create_index(
        "ix_conversa_bookings_specialist_name", "conversa_bookings", ["specialist_name"]
    )
    op.create_index("ix_conversa_bookings_starts_at", "conversa_bookings", ["starts_at"])
    op.create_index("ix_conversa_bookings_ends_at", "conversa_bookings", ["ends_at"])
    op.create_index("ix_conversa_bookings_status", "conversa_bookings", ["status"])

    # 4. conversa_agent_configs
    op.create_table(
        "conversa_agent_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column(
            "agent_name",
            sa.String(length=120),
            nullable=False,
            server_default="Assistente Conversa IA",
        ),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("model_provider", sa.String(length=40), nullable=False, server_default="openai"),
        sa.Column(
            "model_name", sa.String(length=80), nullable=False, server_default="gpt-4o-mini"
        ),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("qualification_fields", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("handoff_keywords", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column(
            "coalesce_window_ms", sa.Integer(), nullable=False, server_default="2500"
        ),
        sa.Column(
            "external_bot_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("external_bot_url", sa.String(length=500), nullable=True),
        sa.Column("external_bot_token_last4", sa.String(length=20), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_conversa_agent_configs_workspace_id",
        "conversa_agent_configs",
        ["workspace_id"],
        unique=True,
    )

    # 5. conversa_lab_runs
    op.create_table(
        "conversa_lab_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("persona_name", sa.String(length=120), nullable=False),
        sa.Column("scenario_prompt", sa.Text(), nullable=False),
        sa.Column("customer_message", sa.Text(), nullable=False),
        sa.Column("agent_reply", sa.Text(), nullable=False),
        sa.Column("extracted_ficha", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("judge_score", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("judge_verdict", sa.String(length=30), nullable=False, server_default="approved"),
        sa.Column("judge_feedback", sa.Text(), nullable=False),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_conversa_lab_runs_workspace_id", "conversa_lab_runs", ["workspace_id"]
    )

    # 6. conversa_capi_events
    op.create_table(
        "conversa_capi_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversa_leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_name", sa.String(length=60), nullable=False),
        sa.Column("ctwa_clid", sa.String(length=160), nullable=True),
        sa.Column("value_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="BRL"),
        sa.Column("pixel_id", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="sent"),
        sa.Column("payload_summary", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_conversa_capi_events_workspace_id", "conversa_capi_events", ["workspace_id"]
    )
    op.create_index(
        "ix_conversa_capi_events_lead_id", "conversa_capi_events", ["lead_id"]
    )
    op.create_index(
        "ix_conversa_capi_events_event_name", "conversa_capi_events", ["event_name"]
    )


def downgrade() -> None:
    op.drop_table("conversa_capi_events")
    op.drop_table("conversa_lab_runs")
    op.drop_table("conversa_agent_configs")
    op.drop_table("conversa_bookings")
    op.drop_table("conversa_lead_stage_events")
    op.drop_table("conversa_leads")
