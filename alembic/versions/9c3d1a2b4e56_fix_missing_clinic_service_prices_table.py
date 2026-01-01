"""Fix missing clinic_service_prices table (safe/conditional)

Revision ID: 9c3d1a2b4e56
Revises: 8b1f7d9e2c34
Create Date: 2026-01-01

Some environments were Alembic-stamped onto the baseline while having a partially
pre-existing schema. If `clinic_service_prices` is missing, parts of the app/seed
that rely on it can fail. This migration creates the table only if it does not
already exist.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9c3d1a2b4e56"
down_revision: Union[str, Sequence[str], None] = "8b1f7d9e2c34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "clinic_service_prices" in tables:
        return

    op.create_table(
        "clinic_service_prices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=False),
        sa.Column("price_for_cats", sa.String(), nullable=True),
        sa.Column("price_for_dogs", sa.String(), nullable=True),
        sa.Column("price_for_birds", sa.String(), nullable=True),
        sa.Column("price_for_reptilians", sa.String(), nullable=True),
        sa.Column("price_for_rodents", sa.String(), nullable=True),
        sa.Column("price_for_exotic_animals", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "service_id", name="unique_clinic_service"),
    )


def downgrade() -> None:
    # No-op: drift-fix migration; do not drop potentially in-use table.
    pass


