"""Add webmail_spam_allowlist table for "não é spam" sender allowlist.

Revision ID: 0061_add_webmail_spam_allowlist
Revises: 0060_add_profile_social_and_feed
Create Date: 2026-11-24 00:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0061_add_webmail_spam_allowlist"
down_revision: str | None = "0060_add_profile_social_and_feed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webmail_spam_allowlist",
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
        sa.Column("sender_email", sa.String(length=255), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "account_id",
            "sender_email",
            name="uq_webmail_spam_allowlist_account_sender",
        ),
    )
    op.create_index("ix_webmail_spam_allowlist_id", "webmail_spam_allowlist", ["id"])
    op.create_index(
        "ix_webmail_spam_allowlist_workspace_id",
        "webmail_spam_allowlist",
        ["workspace_id"],
    )
    op.create_index(
        "ix_webmail_spam_allowlist_account_id",
        "webmail_spam_allowlist",
        ["account_id"],
    )
    op.create_index(
        "ix_webmail_spam_allowlist_sender_email",
        "webmail_spam_allowlist",
        ["sender_email"],
    )
    op.create_index(
        "ix_webmail_spam_allowlist_created_by_id",
        "webmail_spam_allowlist",
        ["created_by_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_webmail_spam_allowlist_created_by_id", table_name="webmail_spam_allowlist")
    op.drop_index("ix_webmail_spam_allowlist_sender_email", table_name="webmail_spam_allowlist")
    op.drop_index("ix_webmail_spam_allowlist_account_id", table_name="webmail_spam_allowlist")
    op.drop_index("ix_webmail_spam_allowlist_workspace_id", table_name="webmail_spam_allowlist")
    op.drop_index("ix_webmail_spam_allowlist_id", table_name="webmail_spam_allowlist")
    op.drop_table("webmail_spam_allowlist")
