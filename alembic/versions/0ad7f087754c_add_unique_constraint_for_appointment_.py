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
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # Check if appointments table exists
    if 'appointments' not in inspector.get_table_names():
        print("INFO: appointments table does not exist, skipping constraint creation")
        return

    # Check if constraint already exists
    existing_constraints = [c['name'] for c in inspector.get_unique_constraints('appointments')]
    if 'unique_clinic_start_time' in existing_constraints:
        print("INFO: unique_clinic_start_time constraint already exists, skipping")
        return

    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.create_unique_constraint('unique_clinic_start_time', ['clinic_id', 'start_time'])


def downgrade() -> None:
    """Remove unique constraint."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # Check if appointments table exists
    if 'appointments' not in inspector.get_table_names():
        print("INFO: appointments table does not exist, skipping constraint removal")
        return

    # Check if constraint exists before trying to drop
    existing_constraints = [c['name'] for c in inspector.get_unique_constraints('appointments')]
    if 'unique_clinic_start_time' not in existing_constraints:
        print("INFO: unique_clinic_start_time constraint does not exist, skipping")
        return

    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.drop_constraint('unique_clinic_start_time', type_='unique')
