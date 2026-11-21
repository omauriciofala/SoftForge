"""Add webmail tables for App E-mail (Stalwart JMAP integration).

Revision ID: 0054_add_webmail_stalwart_slice
Revises: 0053_add_dev_task_code_and_session_link
Create Date: 2026-11-20 23:44:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054_add_webmail_stalwart_slice"
down_revision: str | None = "0053_add_dev_task_code_and_session_link"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webmail_domains",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("domain_name", sa.String(length=255), nullable=False),
        sa.Column("stalwart_domain_id", sa.String(length=64), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("dns_zone_cache", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "domain_name", name="uq_webmail_domain_ws_name"),
    )
    op.create_index("ix_webmail_domains_id", "webmail_domains", ["id"])
    op.create_index("ix_webmail_domains_workspace_id", "webmail_domains", ["workspace_id"])
    op.create_index("ix_webmail_domains_domain_name", "webmail_domains", ["domain_name"])
    op.create_index("ix_webmail_domains_is_active", "webmail_domains", ["is_active"])

    op.create_table(
        "webmail_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "domain_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("webmail_domains.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("email_address", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("stalwart_account_id", sa.String(length=64), nullable=False),
        sa.Column("account_type", sa.String(length=20), server_default="shared", nullable=False),
        sa.Column(
            "owner_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("person_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("aliases_json", sa.JSON(), nullable=False),
        sa.Column("quota_bytes", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("used_quota_bytes", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "email_address", name="uq_webmail_account_ws_email"),
    )
    op.create_index("ix_webmail_accounts_id", "webmail_accounts", ["id"])
    op.create_index("ix_webmail_accounts_workspace_id", "webmail_accounts", ["workspace_id"])
    op.create_index("ix_webmail_accounts_domain_id", "webmail_accounts", ["domain_id"])
    op.create_index("ix_webmail_accounts_email_address", "webmail_accounts", ["email_address"])
    op.create_index("ix_webmail_accounts_stalwart_account_id", "webmail_accounts", ["stalwart_account_id"])
    op.create_index("ix_webmail_accounts_account_type", "webmail_accounts", ["account_type"])
    op.create_index("ix_webmail_accounts_owner_user_id", "webmail_accounts", ["owner_user_id"])
    op.create_index("ix_webmail_accounts_person_id", "webmail_accounts", ["person_id"])
    op.create_index("ix_webmail_accounts_is_active", "webmail_accounts", ["is_active"])

    op.create_table(
        "webmail_account_members",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("webmail_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("can_send", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("can_manage", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "user_id", name="uq_webmail_account_member"),
    )
    op.create_index("ix_webmail_account_members_id", "webmail_account_members", ["id"])
    op.create_index("ix_webmail_account_members_workspace_id", "webmail_account_members", ["workspace_id"])
    op.create_index("ix_webmail_account_members_account_id", "webmail_account_members", ["account_id"])
    op.create_index("ix_webmail_account_members_user_id", "webmail_account_members", ["user_id"])

    op.create_table(
        "webmail_signatures",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("webmail_accounts.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("sender_label", sa.String(length=160), nullable=True),
        sa.Column("html_body", sa.Text(), server_default="", nullable=False),
        sa.Column("text_body", sa.Text(), server_default="", nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_webmail_signatures_id", "webmail_signatures", ["id"])
    op.create_index("ix_webmail_signatures_workspace_id", "webmail_signatures", ["workspace_id"])
    op.create_index("ix_webmail_signatures_account_id", "webmail_signatures", ["account_id"])
    op.create_index("ix_webmail_signatures_user_id", "webmail_signatures", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_webmail_signatures_user_id", table_name="webmail_signatures")
    op.drop_index("ix_webmail_signatures_account_id", table_name="webmail_signatures")
    op.drop_index("ix_webmail_signatures_workspace_id", table_name="webmail_signatures")
    op.drop_index("ix_webmail_signatures_id", table_name="webmail_signatures")
    op.drop_table("webmail_signatures")

    op.drop_index("ix_webmail_account_members_user_id", table_name="webmail_account_members")
    op.drop_index("ix_webmail_account_members_account_id", table_name="webmail_account_members")
    op.drop_index("ix_webmail_account_members_workspace_id", table_name="webmail_account_members")
    op.drop_index("ix_webmail_account_members_id", table_name="webmail_account_members")
    op.drop_table("webmail_account_members")

    op.drop_index("ix_webmail_accounts_is_active", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_person_id", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_owner_user_id", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_account_type", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_stalwart_account_id", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_email_address", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_domain_id", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_workspace_id", table_name="webmail_accounts")
    op.drop_index("ix_webmail_accounts_id", table_name="webmail_accounts")
    op.drop_table("webmail_accounts")

    op.drop_index("ix_webmail_domains_is_active", table_name="webmail_domains")
    op.drop_index("ix_webmail_domains_domain_name", table_name="webmail_domains")
    op.drop_index("ix_webmail_domains_workspace_id", table_name="webmail_domains")
    op.drop_index("ix_webmail_domains_id", table_name="webmail_domains")
    op.drop_table("webmail_domains")
