"""Ensure clinics has email/address columns (schema drift fix)

Revision ID: 6a2d1e4c8f10
Revises: 3f4c2a9d7b1e
Create Date: 2026-01-01

This migration is intentionally defensive: some environments already had a
pre-existing `clinics` table created outside Alembic (or from an older schema)
and later got stamped to our baseline. In those cases, ORM queries (and seed)
can fail if newer columns like `email`/`address` are missing.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision: str = "6a2d1e4c8f10"
down_revision: str | None = "3f4c2a9d7b1e"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name if bind is not None else ""

    if dialect == "postgresql":
        op.execute("ALTER TABLE clinics ADD COLUMN IF NOT EXISTS email VARCHAR")
        op.execute("ALTER TABLE clinics ADD COLUMN IF NOT EXISTS address VARCHAR")
        return

    # Fallback for non-Postgres (e.g. local sqlite). Best-effort: attempt to add,
    # ignore if it already exists.
    try:
        op.add_column("clinics", sa.Column("email", sa.String(), nullable=True))
    except Exception:
        pass
    try:
        op.add_column("clinics", sa.Column("address", sa.String(), nullable=True))
    except Exception:
        pass


def downgrade() -> None:
    # No-op: we don't want to drop columns in a drift-fix migration.
    pass


