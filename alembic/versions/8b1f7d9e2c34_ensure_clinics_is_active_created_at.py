"""Ensure clinics has is_active/created_at columns (schema drift fix)

Revision ID: 8b1f7d9e2c34
Revises: 6a2d1e4c8f10
Create Date: 2026-01-01

Some deployed databases have an existing `clinics` table (created outside our
migration chain) and then get Alembic-stamped to the baseline. In that case,
columns used by our ORM queries (like `is_active`) may be missing and break
tenant resolution.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision: str = "8b1f7d9e2c34"
down_revision: str | None = "6a2d1e4c8f10"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name if bind is not None else ""

    if dialect == "postgresql":
        # Add with safe defaults so existing rows are valid immediately.
        op.execute("ALTER TABLE clinics ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true")
        op.execute("ALTER TABLE clinics ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        return

    # Best-effort for non-Postgres (e.g. local sqlite).
    try:
        op.add_column(
            "clinics",
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
    except Exception:
        pass
    try:
        op.add_column(
            "clinics",
            sa.Column("created_at", sa.DateTime(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
        )
    except Exception:
        pass


def downgrade() -> None:
    # No-op: don't drop drift-fix columns.
    pass


