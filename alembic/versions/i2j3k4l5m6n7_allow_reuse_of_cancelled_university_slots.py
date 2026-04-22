"""allow reusing cancelled university appointment start times

Revision ID: i2j3k4l5m6n7
Revises: h1j2k3l4m5n6
Create Date: 2026-04-22 21:50:00.000000

The original university `(clinic_id, vet_id, start_time)` unique index blocked
new bookings even after an appointment had been cancelled. The booking flow
already frees the slot and excludes cancelled rows from the `slot_id` index, so
the start-time index must also ignore cancelled rows.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op


revision: str = "i2j3k4l5m6n7"
down_revision: Union[str, Sequence[str], None] = "h1j2k3l4m5n6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ACTIVE_UNIVERSITY_START_INDEX_SQL = """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_university_clinic_vet_start
    ON appointments (clinic_id, vet_id, start_time)
    WHERE vet_id IS NOT NULL
      AND COALESCE(status, 'scheduled') NOT IN ('cancelled_by_vet', 'cancelled_by_patient')
"""


LEGACY_UNIVERSITY_START_INDEX_SQL = """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_university_clinic_vet_start
    ON appointments (clinic_id, vet_id, start_time)
    WHERE vet_id IS NOT NULL
"""


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("DROP INDEX IF EXISTS uq_appt_university_clinic_vet_start")
    op.execute(ACTIVE_UNIVERSITY_START_INDEX_SQL)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("DROP INDEX IF EXISTS uq_appt_university_clinic_vet_start")
    op.execute(LEGACY_UNIVERSITY_START_INDEX_SQL)
