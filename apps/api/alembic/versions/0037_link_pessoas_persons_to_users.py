"""Link pessoas_persons to users via user_id and workspace_invites via person_id.

Revision ID: 0037_link_pessoas_persons_to_users
Revises: 0036_ws_rdp_and_short_folder_slugs
Create Date: 2026-11-11 11:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037_link_pessoas_persons_to_users"
down_revision: str | None = "0036_ws_rdp_and_short_folder_slugs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pessoas_persons",
        sa.Column("user_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        op.f("ix_pessoas_persons_user_id"),
        "pessoas_persons",
        ["user_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_pessoas_persons_user_id_users"),
        "pessoas_persons",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_pessoas_person_workspace_user",
        "pessoas_persons",
        ["workspace_id", "user_id"],
    )

    op.add_column(
        "workspace_invites",
        sa.Column("person_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        op.f("ix_workspace_invites_person_id"),
        "workspace_invites",
        ["person_id"],
        unique=False,
    )

    # 1. Backfill por e-mail idêntico dentro do mesmo workspace
    op.execute(
        sa.text(
            """
            UPDATE pessoas_persons AS pp
            SET user_id = sub.user_id,
                is_user = TRUE
            FROM (
                SELECT DISTINCT ON (wm.workspace_id, wm.user_id)
                    p2.id AS person_id,
                    wm.user_id AS user_id
                FROM workspace_members wm
                JOIN users u ON u.id = wm.user_id
                JOIN pessoas_persons p2
                  ON p2.workspace_id = wm.workspace_id
                 AND p2.is_trashed = FALSE
                 AND p2.user_id IS NULL
                 AND LOWER(TRIM(COALESCE(p2.ct_main_email, ''))) = LOWER(TRIM(u.email))
                ORDER BY wm.workspace_id, wm.user_id, p2.code ASC
            ) AS sub
            WHERE pp.id = sub.person_id;
            """
        )
    )

    # 2. Backfill por nome único PF sem e-mail preenchido (ex.: #261 Maurício -> Maurício de Lima)
    op.execute(
        sa.text(
            """
            UPDATE pessoas_persons AS pp
            SET user_id = sub.user_id,
                is_user = TRUE,
                ct_main_email = sub.email
            FROM (
                SELECT
                    (ARRAY_AGG(p2.id ORDER BY p2.code ASC))[1] AS person_id,
                    wm.user_id AS user_id,
                    u.email AS email
                FROM workspace_members wm
                JOIN users u ON u.id = wm.user_id
                JOIN pessoas_persons p2
                  ON p2.workspace_id = wm.workspace_id
                 AND p2.is_trashed = FALSE
                 AND p2.user_id IS NULL
                 AND p2.person_type <> 'PJ'
                 AND TRIM(COALESCE(p2.ct_main_email, '')) = ''
                 AND (
                    LOWER(TRIM(p2.name)) = LOWER(TRIM(u.full_name))
                    OR LOWER(TRIM(p2.name)) = LOWER(SPLIT_PART(TRIM(u.full_name), ' ', 1))
                 )
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM pessoas_persons already_linked
                    WHERE already_linked.workspace_id = wm.workspace_id
                      AND already_linked.user_id = wm.user_id
                )
                GROUP BY wm.workspace_id, wm.user_id, u.email
                HAVING COUNT(p2.id) = 1
            ) AS sub
            WHERE pp.id = sub.person_id;
            """
        )
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_workspace_invites_person_id"), table_name="workspace_invites")
    op.drop_column("workspace_invites", "person_id")
    op.drop_constraint("uq_pessoas_person_workspace_user", "pessoas_persons", type_="unique")
    op.drop_constraint(
        op.f("fk_pessoas_persons_user_id_users"),
        "pessoas_persons",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_pessoas_persons_user_id"), table_name="pessoas_persons")
    op.drop_column("pessoas_persons", "user_id")
