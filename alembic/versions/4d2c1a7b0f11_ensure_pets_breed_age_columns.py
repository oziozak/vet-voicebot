"""Ensure pets.breed and pets.age columns exist (drift-fix)

Revision ID: 4d2c1a7b0f11
Revises: 9c3d1a2b4e56
Create Date: 2026-01-05

Some environments can end up with a partially-existing schema (e.g. stamped
baseline) where the `pets` table exists but some columns are missing. The app
expects `breed` and `age` fields on `pets`, so missing columns can break
appointment creation flows.

This migration is SAFE/CONDITIONAL: it only adds missing columns and never drops
anything on downgrade.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4d2c1a7b0f11"
down_revision: Union[str, Sequence[str], None] = "9c3d1a2b4e56"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "pets" not in tables:
        return

    existing_cols = {c["name"] for c in inspector.get_columns("pets")}

    # Use batch_alter_table for SQLite compatibility (env.py uses render_as_batch=True).
    with op.batch_alter_table("pets", schema=None) as batch_op:
        if "breed" not in existing_cols:
            batch_op.add_column(sa.Column("breed", sa.String(), nullable=True))
        if "age" not in existing_cols:
            batch_op.add_column(sa.Column("age", sa.Integer(), nullable=True))


def downgrade() -> None:
    # No-op: drift-fix migration; do not drop potentially in-use columns.
    pass


