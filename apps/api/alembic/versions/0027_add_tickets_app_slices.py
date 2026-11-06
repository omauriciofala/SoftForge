"""Add Tickets App tables (segments, channels, status_configs, task_templates, items, timeline_events, backoffice_tasks, field_occurs).

Revision ID: 0027_add_tickets_app_slices
Revises: 0026_add_suprimentos_app_slices
Create Date: 2026-11-05 14:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_add_tickets_app_slices"
down_revision: str | None = "0026_add_suprimentos_app_slices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Segmentos & Categorias
    op.create_table(
        "tickets_segments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=40), nullable=False, server_default="SEG-01"),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("category_type", sa.String(length=32), nullable=False, server_default="B2B"),
        sa.Column("sla_hours", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tickets_segments_workspace_id", "tickets_segments", ["workspace_id"])

    # 2. Canais de Atendimento & SLA
    op.create_table(
        "tickets_channels",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=40), nullable=False, server_default="CH-01"),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("default_sla_hours", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tickets_channels_workspace_id", "tickets_channels", ["workspace_id"])

    # 3. Configurações de Status (Chamados, Tarefas & Acionamentos FSM)
    op.create_table(
        "tickets_status_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scope", sa.String(length=24), nullable=False, server_default="TICKET"),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("stage_key", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column("color_tone", sa.String(length=24), nullable=False, server_default="blue"),
        sa.Column("is_final", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_tickets_status_configs_workspace_id", "tickets_status_configs", ["workspace_id"]
    )
    op.create_index(
        "ix_tickets_status_configs_ws_scope",
        "tickets_status_configs",
        ["workspace_id", "scope"],
    )

    # 4. Templates de Tarefas & Prompts Operacionais
    op.create_table(
        "tickets_task_templates",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=40), nullable=False, server_default="TPL-01"),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False, server_default="BACKOFFICE"),
        sa.Column(
            "default_priority", sa.String(length=20), nullable=False, server_default="NORMAL"
        ),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("prompt_instructions", sa.Text(), nullable=True),
        sa.Column("checklist_items", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_tickets_task_templates_workspace_id", "tickets_task_templates", ["workspace_id"]
    )

    # 5. Chamados (Tickets)
    op.create_table(
        "tickets_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="OPEN"),
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="NORMAL"),
        sa.Column(
            "segment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_segments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "channel_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_channels.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "customer_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "requester_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "assigned_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "pop_a_depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "pop_b_depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=10), nullable=True),
        sa.Column("address", sa.String(length=240), nullable=True),
        sa.Column("facility_type", sa.String(length=40), nullable=True),
        sa.Column("equipment_label", sa.String(length=120), nullable=True),
        sa.Column("interface_label", sa.String(length=80), nullable=True),
        sa.Column("external_protocols", sa.JSON(), nullable=False),
        sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_name", sa.String(length=160), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tickets_items_workspace_id", "tickets_items", ["workspace_id"])
    op.create_index("ix_tickets_items_ws_status", "tickets_items", ["workspace_id", "status"])
    op.create_index(
        "ix_tickets_items_ws_protocol", "tickets_items", ["workspace_id", "protocol"]
    )

    # 6. Linha do Tempo de Chamados
    op.create_table(
        "tickets_timeline_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ticket_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=32), nullable=False, server_default="COMMENT"),
        sa.Column("author_name", sa.String(length=160), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_tickets_timeline_events_workspace_id", "tickets_timeline_events", ["workspace_id"]
    )
    op.create_index(
        "ix_tickets_timeline_events_ticket_id", "tickets_timeline_events", ["ticket_id"]
    )

    # 7. Tarefas de BackOffice
    op.create_table(
        "tickets_backoffice_tasks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column(
            "ticket_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_items.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "template_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_task_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("prompt_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="OPEN"),
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="NORMAL"),
        sa.Column(
            "assigned_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "requester_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_tickets_backoffice_tasks_workspace_id",
        "tickets_backoffice_tasks",
        ["workspace_id"],
    )
    op.create_index(
        "ix_tickets_backoffice_tasks_ticket_id", "tickets_backoffice_tasks", ["ticket_id"]
    )

    # 8. Acionamentos de Campo (FSM)
    op.create_table(
        "tickets_field_occurs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column(
            "ticket_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_items.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("stage", sa.String(length=24), nullable=False, server_default="MOBILIZED"),
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="NORMAL"),
        sa.Column(
            "technician_person_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "depot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "segment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tickets_segments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=10), nullable=True),
        sa.Column("address", sa.String(length=240), nullable=True),
        sa.Column(
            "is_fast_dispatch", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("mobilized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("displaced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(length=280), nullable=True),
        sa.Column("applied_materials", sa.JSON(), nullable=False),
        sa.Column("rfo_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_tickets_field_occurs_workspace_id", "tickets_field_occurs", ["workspace_id"]
    )
    op.create_index("ix_tickets_field_occurs_ticket_id", "tickets_field_occurs", ["ticket_id"])
    op.create_index(
        "ix_tickets_field_occurs_ws_stage",
        "tickets_field_occurs",
        ["workspace_id", "stage"],
    )


def downgrade() -> None:
    op.drop_table("tickets_field_occurs")
    op.drop_table("tickets_backoffice_tasks")
    op.drop_table("tickets_timeline_events")
    op.drop_table("tickets_items")
    op.drop_table("tickets_task_templates")
    op.drop_table("tickets_status_configs")
    op.drop_table("tickets_channels")
    op.drop_table("tickets_segments")
