"""fix google_calendar_event_id nullable for university booking flow

Revision ID: g7h8i9j0k1l2
Revises: f6e2d1c9a4b7
Create Date: 2026-03-06 12:00:00.000000

The university booking flow inserts appointments with google_calendar_event_id=NULL
(calendar event is created asynchronously after the DB transaction commits).
The staging Supabase DB has this column as NOT NULL, causing all bookings to fail.
This migration aligns the DB with the SQLAlchemy model (nullable=True).
"""

from alembic import op
import sqlalchemy as sa

revision = "g7h8i9j0k1l2"
down_revision = "f6e2d1c9a4b7"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute(
            "ALTER TABLE appointments "
            "ALTER COLUMN google_calendar_event_id DROP NOT NULL"
        )
    else:
        # SQLite: column is already nullable via the ORM model definition.
        # batch_alter_table is needed for SQLite schema changes.
        with op.batch_alter_table("appointments") as batch_op:
            batch_op.alter_column(
                "google_calendar_event_id",
                existing_type=sa.String(),
                nullable=True,
            )


def downgrade():
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        # Fill NULLs before adding NOT NULL back
        op.execute(
            "UPDATE appointments SET google_calendar_event_id = 'legacy-' || id "
            "WHERE google_calendar_event_id IS NULL"
        )
        op.execute(
            "ALTER TABLE appointments "
            "ALTER COLUMN google_calendar_event_id SET NOT NULL"
        )
    else:
        with op.batch_alter_table("appointments") as batch_op:
            batch_op.alter_column(
                "google_calendar_event_id",
                existing_type=sa.String(),
                nullable=False,
            )
