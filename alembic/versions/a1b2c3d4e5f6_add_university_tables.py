"""add university vet tables and appointment columns

Revision ID: a1b2c3d4e5f6
Revises: c4f8a21d9e77
Create Date: 2026-02-24 00:00:00.000000

Adds:
  - vets
  - vet_availability_slots  (+ exclusion constraint on PG)
  - rebooking_tokens
  - pending_notifications
  - nullable columns on appointments: vet_id, slot_id, status, cancelled_at,
    cancelled_by, cancellation_reason
  - Replaces legacy (clinic_id, start_time) unique constraint with partial indexes
    that allow multiple vets at the same time slot (PG only).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "c4f8a21d9e77"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    is_pg = bind.dialect.name == "postgresql"

    existing_tables = inspector.get_table_names()

    # ------------------------------------------------------------------
    # vets
    # ------------------------------------------------------------------
    if "vets" not in existing_tables:
        op.create_table(
            "vets",
            sa.Column(
                "id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                primary_key=True,
            ),
            sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
            sa.Column(
                "user_id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                unique=True,
                nullable=True,
            ),
            sa.Column("full_name", sa.String(), nullable=False),
            sa.Column("title", sa.String(), nullable=True),
            sa.Column("specialty", sa.String(), nullable=True),
            sa.Column("bio", sa.String(), nullable=True),
            sa.Column("photo_path", sa.String(), nullable=True),
            sa.Column("phone", sa.String(), nullable=True),
            sa.Column("email", sa.String(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    # ------------------------------------------------------------------
    # vet_availability_slots
    # ------------------------------------------------------------------
    if "vet_availability_slots" not in existing_tables:
        op.create_table(
            "vet_availability_slots",
            sa.Column(
                "id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                primary_key=True,
            ),
            sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
            sa.Column(
                "vet_id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                sa.ForeignKey("vets.id"),
                nullable=False,
            ),
            sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(), nullable=False, server_default="available"),
            sa.Column(
                "created_by",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.CheckConstraint("end_at > start_at", name="ck_slot_end_after_start"),
        )

        # PostgreSQL only: exclusion constraint to prevent overlapping slots for same vet
        if is_pg:
            op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
            op.execute("""
                ALTER TABLE vet_availability_slots
                ADD CONSTRAINT ex_slots_no_overlap
                EXCLUDE USING gist (
                    vet_id WITH =,
                    tstzrange(start_at, end_at, '[)') WITH &&
                )
                WHERE (status IN ('available', 'booked', 'blocked'))
            """)

    # ------------------------------------------------------------------
    # rebooking_tokens
    # ------------------------------------------------------------------
    if "rebooking_tokens" not in existing_tables:
        op.create_table(
            "rebooking_tokens",
            sa.Column(
                "id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                primary_key=True,
            ),
            sa.Column("jti", sa.String(), unique=True, nullable=False, index=True),
            sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
            sa.Column("appointment_id", sa.Integer(), sa.ForeignKey("appointments.id"), nullable=False),
            # No FK to users.id intentionally — tokens survive user deletion
            sa.Column(
                "patient_user_id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                nullable=False,
            ),
            sa.Column(
                "preferred_vet_id",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                sa.ForeignKey("vets.id"),
                nullable=True,
            ),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    # ------------------------------------------------------------------
    # pending_notifications
    # ------------------------------------------------------------------
    if "pending_notifications" not in existing_tables:
        op.create_table(
            "pending_notifications",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("channel", sa.String(), nullable=False),        # sms|email
            sa.Column("event_type", sa.String(), nullable=False),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(), nullable=False, server_default="pending"),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()" if is_pg else "CURRENT_TIMESTAMP"),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()" if is_pg else "CURRENT_TIMESTAMP"),
            ),
        )

    # ------------------------------------------------------------------
    # appointments — add nullable university columns
    # ------------------------------------------------------------------
    existing_appt_cols = {c["name"] for c in inspector.get_columns("appointments")}

    if "vet_id" not in existing_appt_cols:
        if is_pg:
            op.add_column(
                "appointments",
                sa.Column(
                    "vet_id",
                    postgresql.UUID(as_uuid=True),
                    sa.ForeignKey("vets.id"),
                    nullable=True,
                ),
            )
        else:
            # SQLite cannot ALTER TABLE to add FK constraints.
            op.add_column(
                "appointments",
                sa.Column("vet_id", sa.String(36), nullable=True),
            )
    if "slot_id" not in existing_appt_cols:
        if is_pg:
            op.add_column(
                "appointments",
                sa.Column(
                    "slot_id",
                    postgresql.UUID(as_uuid=True),
                    sa.ForeignKey("vet_availability_slots.id"),
                    nullable=True,
                ),
            )
        else:
            # SQLite cannot ALTER TABLE to add FK constraints.
            op.add_column(
                "appointments",
                sa.Column("slot_id", sa.String(36), nullable=True),
            )
    if "status" not in existing_appt_cols:
        op.add_column(
            "appointments",
            sa.Column("status", sa.String(), nullable=True),
        )
    if "cancelled_at" not in existing_appt_cols:
        op.add_column(
            "appointments",
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "cancelled_by" not in existing_appt_cols:
        op.add_column(
            "appointments",
            sa.Column(
                "cancelled_by",
                postgresql.UUID(as_uuid=True) if is_pg else sa.String(36),
                nullable=True,
            ),
        )
    if "cancellation_reason" not in existing_appt_cols:
        op.add_column(
            "appointments",
            sa.Column("cancellation_reason", sa.String(), nullable=True),
        )

    # ------------------------------------------------------------------
    # Appointment uniqueness — replace legacy constraint with partial indexes
    # PG only; SQLite keeps whatever it has (tests still work with legacy index).
    # ------------------------------------------------------------------
    if is_pg:
        existing_uc = {c["name"] for c in inspector.get_unique_constraints("appointments")}
        if "unique_clinic_start_time" in existing_uc:
            with op.batch_alter_table("appointments", schema=None) as batch_op:
                batch_op.drop_constraint("unique_clinic_start_time", type_="unique")

        op.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_legacy_clinic_start
            ON appointments (clinic_id, start_time)
            WHERE vet_id IS NULL
        """)
        op.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_university_clinic_vet_start
            ON appointments (clinic_id, vet_id, start_time)
            WHERE vet_id IS NOT NULL
        """)
        op.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_active_slot
            ON appointments (slot_id)
            WHERE slot_id IS NOT NULL
              AND COALESCE(status, 'scheduled') NOT IN ('cancelled_by_vet', 'cancelled_by_patient')
        """)
    else:
        # SQLite fallback: ensure basic anti-double-booking index exists
        existing_uc = {c["name"] for c in inspector.get_unique_constraints("appointments")}
        existing_ix = {ix["name"] for ix in inspector.get_indexes("appointments")}
        if (
            "unique_clinic_start_time" not in existing_uc
            and "uq_appt_sqlite_clinic_start" not in existing_ix
        ):
            op.create_index(
                "uq_appt_sqlite_clinic_start",
                "appointments",
                ["clinic_id", "start_time"],
                unique=True,
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    # Remove appointment columns
    for col in ("cancellation_reason", "cancelled_by", "cancelled_at", "status", "slot_id", "vet_id"):
        try:
            op.drop_column("appointments", col)
        except Exception:
            pass

    # Restore legacy unique constraint (best-effort)
    if is_pg:
        op.execute("DROP INDEX IF EXISTS uq_appt_active_slot")
        op.execute("DROP INDEX IF EXISTS uq_appt_university_clinic_vet_start")
        op.execute("DROP INDEX IF EXISTS uq_appt_legacy_clinic_start")
        try:
            with op.batch_alter_table("appointments") as batch_op:
                batch_op.create_unique_constraint(
                    "unique_clinic_start_time", ["clinic_id", "start_time"]
                )
        except Exception:
            pass

    for table in ("rebooking_tokens", "pending_notifications", "vet_availability_slots", "vets"):
        try:
            op.drop_table(table)
        except Exception:
            pass
