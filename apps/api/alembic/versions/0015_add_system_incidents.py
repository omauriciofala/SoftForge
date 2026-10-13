"""Add system_incidents table for Flight Recorder.

Revision ID: 0015_add_system_incidents
Revises: 0014_add_whatsapp_media_and_conversations
Create Date: 2026-10-13 17:30:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0015_add_system_incidents"
down_revision: str | None = "0014_add_whatsapp_media_and_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "system_incidents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("incident_id", sa.String(length=32), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("incident_type", sa.String(length=50), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("error_type", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("traceback", sa.Text(), nullable=True),
        sa.Column("flight_logs", sa.JSON(), nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("user_email", sa.String(length=255), nullable=True),
        sa.Column("ip_address", sa.String(length=50), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_system_incidents_id", "system_incidents", ["id"])
    op.create_index("ix_system_incidents_incident_id", "system_incidents", ["incident_id"], unique=True)
    op.create_index("ix_system_incidents_request_id", "system_incidents", ["request_id"])
    op.create_index("ix_system_incidents_incident_type", "system_incidents", ["incident_type"])
    op.create_index("ix_system_incidents_status_code", "system_incidents", ["status_code"])
    op.create_index("ix_system_incidents_path", "system_incidents", ["path"])
    op.create_index("ix_system_incidents_workspace_id", "system_incidents", ["workspace_id"])
    op.create_index("ix_system_incidents_user_id", "system_incidents", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_system_incidents_user_id", table_name="system_incidents")
    op.drop_index("ix_system_incidents_workspace_id", table_name="system_incidents")
    op.drop_index("ix_system_incidents_path", table_name="system_incidents")
    op.drop_index("ix_system_incidents_status_code", table_name="system_incidents")
    op.drop_index("ix_system_incidents_incident_type", table_name="system_incidents")
    op.drop_index("ix_system_incidents_request_id", table_name="system_incidents")
    op.drop_index("ix_system_incidents_incident_id", table_name="system_incidents")
    op.drop_index("ix_system_incidents_id", table_name="system_incidents")
    op.drop_table("system_incidents")
