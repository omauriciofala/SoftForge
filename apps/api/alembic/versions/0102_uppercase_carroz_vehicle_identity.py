"""Migração Alembic 0102 — Padronizar brand, model e version em MAIÚSCULAS em carroz_vehicles.

Revision ID: 0102_uppercase_carroz_vehicle_identity
Revises: 0101_add_workspace_member_allowed_modules
Create Date: 2026-12-17 19:10:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0102_uppercase_carroz_vehicle_identity"
down_revision: str | Sequence[str] | None = "0101_add_workspace_member_allowed_modules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _get_inspector() -> tuple[sa.engine.Connection, sa.Inspector | None, set[str]]:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )
    inspector = sa.inspect(bind) if is_online else None
    existing_tables = set(inspector.get_table_names()) if inspector is not None else set()
    return bind, inspector, existing_tables


def upgrade() -> None:
    bind, inspector, existing_tables = _get_inspector()
    if inspector is not None and "carroz_vehicles" not in existing_tables:
        return

    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                CREATE OR REPLACE FUNCTION carroz_normalize_vehicle_identity_fn()
                RETURNS trigger
                LANGUAGE plpgsql
                AS $$
                DECLARE
                    v_brand text;
                BEGIN
                    v_brand := UPPER(BTRIM(REGEXP_REPLACE(COALESCE(NEW.brand, ''), '\\s+', ' ', 'g')));
                    IF v_brand = 'CITROEN' THEN
                        v_brand := 'CITROËN';
                    ELSIF v_brand = 'MERCEDES' THEN
                        v_brand := 'MERCEDES-BENZ';
                    END IF;
                    NEW.brand := LEFT(v_brand, 80);
                    NEW.model := LEFT(UPPER(BTRIM(REGEXP_REPLACE(COALESCE(NEW.model, ''), '\\s+', ' ', 'g'))), 120);
                    IF NEW.version IS NOT NULL THEN
                        NEW.version := NULLIF(
                            LEFT(UPPER(BTRIM(REGEXP_REPLACE(NEW.version, '\\s+', ' ', 'g'))), 160),
                            ''
                        );
                    END IF;
                    RETURN NEW;
                END;
                $$;
                """
            )
        )
        op.execute(
            sa.text(
                "DROP TRIGGER IF EXISTS trg_carroz_vehicles_normalize_identity ON carroz_vehicles;"
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TRIGGER trg_carroz_vehicles_normalize_identity
                BEFORE INSERT OR UPDATE ON carroz_vehicles
                FOR EACH ROW
                EXECUTE FUNCTION carroz_normalize_vehicle_identity_fn();
                """
            )
        )
        op.execute(
            sa.text(
                """
                UPDATE carroz_vehicles
                SET
                    brand = CASE
                        WHEN UPPER(BTRIM(REGEXP_REPLACE(COALESCE(brand, ''), '\\s+', ' ', 'g'))) = 'CITROEN' THEN 'CITROËN'
                        WHEN UPPER(BTRIM(REGEXP_REPLACE(COALESCE(brand, ''), '\\s+', ' ', 'g'))) = 'MERCEDES' THEN 'MERCEDES-BENZ'
                        ELSE LEFT(UPPER(BTRIM(REGEXP_REPLACE(COALESCE(brand, ''), '\\s+', ' ', 'g'))), 80)
                    END,
                    model = LEFT(UPPER(BTRIM(REGEXP_REPLACE(COALESCE(model, ''), '\\s+', ' ', 'g'))), 120),
                    version = CASE
                        WHEN version IS NULL THEN NULL
                        ELSE NULLIF(LEFT(UPPER(BTRIM(REGEXP_REPLACE(version, '\\s+', ' ', 'g'))), 160), '')
                    END;
                """
            )
        )


def downgrade() -> None:
    bind, _inspector, _existing_tables = _get_inspector()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                "DROP TRIGGER IF EXISTS trg_carroz_vehicles_normalize_identity ON carroz_vehicles;"
            )
        )
        op.execute(
            sa.text("DROP FUNCTION IF EXISTS carroz_normalize_vehicle_identity_fn();")
        )
