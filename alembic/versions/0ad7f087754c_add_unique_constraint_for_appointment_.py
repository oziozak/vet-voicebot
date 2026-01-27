"""add unique constraint for appointment double booking

Revision ID: 0ad7f087754c
Revises: 4d2c1a7b0f11
Create Date: 2026-01-27 23:10:37.578420

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0ad7f087754c'
down_revision: Union[str, Sequence[str], None] = '4d2c1a7b0f11'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add unique constraint to prevent double-booking appointments."""
    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.create_unique_constraint('unique_clinic_start_time', ['clinic_id', 'start_time'])


def downgrade() -> None:
    """Remove unique constraint."""
    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.drop_constraint('unique_clinic_start_time', type_='unique')
