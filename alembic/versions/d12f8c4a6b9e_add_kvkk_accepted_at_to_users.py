"""Add kvkk_accepted_at to users

Revision ID: d12f8c4a6b9e
Revises: c4f8a21d9e77
Create Date: 2026-03-12 10:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision: str = "d12f8c4a6b9e"
down_revision: str | None = "c4f8a21d9e77"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name if bind is not None else ""

    if dialect == "postgresql":
        op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS kvkk_accepted_at TIMESTAMP WITH TIME ZONE")
        return

    inspector = sa.inspect(bind)
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "kvkk_accepted_at" not in user_columns:
        op.add_column("users", sa.Column("kvkk_accepted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name if bind is not None else ""

    if dialect == "postgresql":
        op.execute("ALTER TABLE users DROP COLUMN IF EXISTS kvkk_accepted_at")
        return

    inspector = sa.inspect(bind)
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "kvkk_accepted_at" in user_columns:
        op.drop_column("users", "kvkk_accepted_at")
