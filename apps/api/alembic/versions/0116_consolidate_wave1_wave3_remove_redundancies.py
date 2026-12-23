"""Migração Alembic 0116 — Consolidação arquitetural Ondas 1–3: remove redundâncias em Pessoas/Tickets e unifica técnico/PIX.

Revision ID: 0116_consolidate_wave1_wave3_remove_redundancies
Revises: 0115_add_wave3_tickets_rdo_services_and_legacy
Create Date: 2026-12-22 23:40:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0116_consolidate_wave1_wave3_remove_redundancies"
down_revision: str | Sequence[str] | None = "0115_add_wave3_tickets_rdo_services_and_legacy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _get_inspector() -> tuple[sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return inspector, existing_tables


def upgrade() -> None:
    inspector, existing_tables = _get_inspector()

    # 1. Data migration idempotente: preserva chaves PIX de pessoas_workers em pessoas_financial_accounts
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('public.pessoas_workers') IS NOT NULL
               AND to_regclass('public.pessoas_financial_accounts') IS NOT NULL THEN
                INSERT INTO pessoas_financial_accounts (
                    id,
                    workspace_id,
                    person_id,
                    label,
                    pix_key_type,
                    pix_key,
                    is_default,
                    notes,
                    created_at,
                    updated_at
                )
                SELECT
                    gen_random_uuid(),
                    sub.workspace_id,
                    sub.person_id,
                    'PIX Principal (Migrado)',
                    sub.pix_key_type,
                    sub.pix_clean,
                    CASE
                        WHEN EXISTS (
                            SELECT 1
                            FROM pessoas_financial_accounts pfa_def
                            WHERE pfa_def.workspace_id = sub.workspace_id
                              AND pfa_def.person_id = sub.person_id
                              AND pfa_def.is_default = TRUE
                        ) THEN FALSE
                        ELSE sub.rn = 1
                    END,
                    'Migrado automaticamente da consolidação Onda 1->Pessoas Financial Accounts',
                    NOW(),
                    NOW()
                FROM (
                    SELECT DISTINCT ON (w.workspace_id, w.person_id, LOWER(TRIM(w.pix)))
                        w.workspace_id,
                        w.person_id,
                        TRIM(w.pix) AS pix_clean,
                        CASE
                            WHEN POSITION('@' IN TRIM(w.pix)) > 0 THEN 'email'
                            WHEN REGEXP_REPLACE(TRIM(w.pix), '[^0-9]', '', 'g') ~ '^[0-9]{11}$'
                                 AND TRIM(w.pix) ~ '[.\\-]' THEN 'cpf'
                            WHEN REGEXP_REPLACE(TRIM(w.pix), '[^0-9]', '', 'g') ~ '^[0-9]{14}$' THEN 'cnpj'
                            WHEN REGEXP_REPLACE(TRIM(w.pix), '[^0-9]', '', 'g') ~ '^[0-9]{10,13}$' THEN 'phone'
                            ELSE 'random'
                        END AS pix_key_type,
                        ROW_NUMBER() OVER (
                            PARTITION BY w.workspace_id, w.person_id
                            ORDER BY w.updated_at DESC NULLS LAST, w.created_at DESC NULLS LAST, w.id
                        ) AS rn
                    FROM pessoas_workers w
                    WHERE w.person_id IS NOT NULL
                      AND TRIM(COALESCE(w.pix, '')) <> ''
                      AND NOT EXISTS (
                          SELECT 1
                          FROM pessoas_financial_accounts pfa
                          WHERE pfa.workspace_id = w.workspace_id
                            AND pfa.person_id = w.person_id
                            AND LOWER(TRIM(COALESCE(pfa.pix_key, ''))) = LOWER(TRIM(w.pix))
                      )
                    ORDER BY w.workspace_id, w.person_id, LOWER(TRIM(w.pix)), w.updated_at DESC NULLS LAST
                ) AS sub;
            END IF;
        END $$;
        """
    )

    # 2. Unifica tickets_applied_services.worker_id -> technician_person_id (pessoas_persons.id)
    if inspector is None or "tickets_applied_services" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("tickets_applied_services")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("tickets_applied_services")}
            if inspector is not None
            else set()
        )
        if "technician_person_id" not in existing_cols:
            op.add_column(
                "tickets_applied_services",
                sa.Column(
                    "technician_person_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )
        if "ix_tickets_applied_services_technician_person_id" not in existing_indexes:
            op.create_index(
                "ix_tickets_applied_services_technician_person_id",
                "tickets_applied_services",
                ["technician_person_id"],
            )

        op.execute(
            """
            DO $$
            BEGIN
                IF to_regclass('public.tickets_applied_services') IS NOT NULL
                   AND to_regclass('public.pessoas_workers') IS NOT NULL
                   AND EXISTS (
                       SELECT 1 FROM information_schema.columns
                       WHERE table_schema = 'public'
                         AND table_name = 'tickets_applied_services'
                         AND column_name = 'worker_id'
                   ) THEN
                    UPDATE tickets_applied_services s
                    SET technician_person_id = w.person_id
                    FROM pessoas_workers w
                    WHERE s.worker_id = w.id
                      AND w.person_id IS NOT NULL
                      AND s.technician_person_id IS NULL;
                END IF;
            END $$;
            """
        )
        op.execute("ALTER TABLE tickets_applied_services DROP COLUMN IF EXISTS worker_id CASCADE")

    # 3. Remove colunas duplicadas de depósito como POP em tickets_items (mantendo pop_a_point_id/pop_b_point_id)
    if inspector is None or "tickets_items" in existing_tables:
        op.execute("ALTER TABLE tickets_items DROP COLUMN IF EXISTS pop_a_depot_id CASCADE")
        op.execute("ALTER TABLE tickets_items DROP COLUMN IF EXISTS pop_b_depot_id CASCADE")

    # 4. Remove as 5 tabelas redundantes de Pessoas (Onda 1)
    for table_name in (
        "pessoas_worker_invoices",
        "pessoas_worker_invoice_types",
        "pessoas_worker_attendances",
        "pessoas_workers",
        "pessoas_teams",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE")


def downgrade() -> None:
    inspector, existing_tables = _get_inspector()

    if inspector is None or "pessoas_teams" not in existing_tables:
        op.create_table(
            "pessoas_teams",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("code", sa.Integer(), nullable=True),
            sa.Column("name", sa.String(length=140), nullable=False),
            sa.Column("phone_whatsapp", sa.String(length=40), nullable=True),
            sa.Column("phone_telegram", sa.String(length=40), nullable=True),
            sa.Column("cnl", sa.String(length=10), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_pessoas_teams_workspace_id", "pessoas_teams", ["workspace_id"])
        op.create_index(
            "ix_pessoas_teams_ws_legacy_id",
            "pessoas_teams",
            ["workspace_id", "legacy_id"],
        )

    if inspector is None or "pessoas_workers" not in existing_tables:
        op.create_table(
            "pessoas_workers",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "team_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_teams.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "requester_exclusive_person_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_persons.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("code", sa.Integer(), nullable=True),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("cpf", sa.String(length=20), nullable=True),
            sa.Column("rg", sa.String(length=50), nullable=True),
            sa.Column("mother_name", sa.String(length=100), nullable=True),
            sa.Column("cnpj", sa.String(length=24), nullable=True),
            sa.Column("company_name", sa.String(length=120), nullable=True),
            sa.Column("phone", sa.String(length=30), nullable=True),
            sa.Column("phone_group", sa.String(length=40), nullable=True),
            sa.Column("email", sa.String(length=120), nullable=True),
            sa.Column("pix", sa.String(length=120), nullable=True),
            sa.Column("city", sa.String(length=80), nullable=True),
            sa.Column("contract_type", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("has_ot", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("odometer_start", sa.Integer(), nullable=True),
            sa.Column("balance_start_amount", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("balance_km_start_amount", sa.Float(), nullable=True),
            sa.Column("attendance_status", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("attendance_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("day_off_status", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("day_off_return_date", sa.Date(), nullable=True),
            sa.Column(
                "inter_journey_status",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("legacy_uuid", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_pessoas_workers_workspace_id", "pessoas_workers", ["workspace_id"])
        op.create_index("ix_pessoas_workers_person_id", "pessoas_workers", ["person_id"])
        op.create_index("ix_pessoas_workers_team_id", "pessoas_workers", ["team_id"])
        op.create_index(
            "ix_pessoas_workers_ws_legacy_id",
            "pessoas_workers",
            ["workspace_id", "legacy_id"],
        )

    if inspector is None or "pessoas_worker_attendances" not in existing_tables:
        op.create_table(
            "pessoas_worker_attendances",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "worker_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_workers.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("external_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_pessoas_worker_attendances_workspace_id",
            "pessoas_worker_attendances",
            ["workspace_id"],
        )
        op.create_index(
            "ix_pessoas_worker_attendances_worker_id",
            "pessoas_worker_attendances",
            ["worker_id"],
        )
        op.create_index(
            "ix_pessoas_worker_attendances_ws_checked_at",
            "pessoas_worker_attendances",
            ["workspace_id", "checked_at"],
        )

    if inspector is None or "pessoas_worker_invoice_types" not in existing_tables:
        op.create_table(
            "pessoas_worker_invoice_types",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("operation_type", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_pessoas_worker_invoice_types_workspace_id",
            "pessoas_worker_invoice_types",
            ["workspace_id"],
        )
        op.create_index(
            "ix_pessoas_worker_invoice_types_ws_legacy_id",
            "pessoas_worker_invoice_types",
            ["workspace_id", "legacy_id"],
        )

    if inspector is None or "pessoas_worker_invoices" not in existing_tables:
        op.create_table(
            "pessoas_worker_invoices",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "workspace_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "worker_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_workers.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "invoice_type_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("pessoas_worker_invoice_types.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("operation_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("description", sa.String(length=300), nullable=True),
            sa.Column("amount", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("amount_km", sa.Float(), nullable=True),
            sa.Column("transaction_date", sa.Date(), nullable=False),
            sa.Column("reference_code", sa.String(length=80), nullable=True),
            sa.Column("paid_status", sa.Integer(), nullable=False, server_default="-1"),
            sa.Column("approval_status", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("approval_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("approval_note", sa.String(length=300), nullable=True),
            sa.Column("legacy_id", sa.BigInteger(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_pessoas_worker_invoices_workspace_id",
            "pessoas_worker_invoices",
            ["workspace_id"],
        )
        op.create_index(
            "ix_pessoas_worker_invoices_worker_id",
            "pessoas_worker_invoices",
            ["worker_id"],
        )
        op.create_index(
            "ix_pessoas_worker_invoices_ws_status",
            "pessoas_worker_invoices",
            ["workspace_id", "approval_status", "paid_status"],
        )
        op.create_index(
            "ix_pessoas_worker_invoices_ws_legacy_id",
            "pessoas_worker_invoices",
            ["workspace_id", "legacy_id"],
        )

    if inspector is None or "tickets_items" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("tickets_items")}
            if inspector is not None
            else set()
        )
        if "pop_a_depot_id" not in existing_cols:
            op.add_column(
                "tickets_items",
                sa.Column(
                    "pop_a_depot_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )
        if "pop_b_depot_id" not in existing_cols:
            op.add_column(
                "tickets_items",
                sa.Column(
                    "pop_b_depot_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("suprimentos_depots.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )

    if inspector is None or "tickets_applied_services" in existing_tables:
        existing_cols = (
            {c["name"] for c in inspector.get_columns("tickets_applied_services")}
            if inspector is not None
            else set()
        )
        existing_indexes = (
            {i["name"] for i in inspector.get_indexes("tickets_applied_services")}
            if inspector is not None
            else set()
        )
        if "worker_id" not in existing_cols:
            op.add_column(
                "tickets_applied_services",
                sa.Column(
                    "worker_id",
                    sa.Uuid(as_uuid=True),
                    sa.ForeignKey("pessoas_workers.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )
        if "ix_tickets_applied_services_technician_person_id" in existing_indexes or inspector is None:
            op.drop_index(
                "ix_tickets_applied_services_technician_person_id",
                table_name="tickets_applied_services",
            )
        if "technician_person_id" in existing_cols or inspector is None:
            op.execute(
                "ALTER TABLE tickets_applied_services DROP COLUMN IF EXISTS technician_person_id CASCADE"
            )
