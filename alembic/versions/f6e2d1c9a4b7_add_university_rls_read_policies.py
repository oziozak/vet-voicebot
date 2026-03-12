"""add university RLS read-only policies for Supabase defense-in-depth

Revision ID: f6e2d1c9a4b7
Revises: a1b2c3d4e5f6
Create Date: 2026-03-05 14:40:00.000000

Notes:
- Applies only on PostgreSQL (Supabase). SQLite/local test DB is a no-op.
- Policies are read-only and intended for anon/authenticated frontend reads.
- Backend writes should continue via service role / table owner connection.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f6e2d1c9a4b7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(inspector: sa.Inspector, table_name: str) -> bool:
    return table_name in set(inspector.get_table_names())


def _create_policy(
    *,
    table_name: str,  # SAFETY: only called with hardcoded literals in this file.
    policy_name: str,  # SAFETY: only called with hardcoded literals in this file.
    using_sql: str,
) -> None:
    op.execute(
        f"""
        CREATE POLICY "{policy_name}"
        ON {table_name}
        FOR SELECT
        USING ({using_sql})
        """
    )


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    inspector = sa.inspect(bind)

    # ------------------------------------------------------------------
    # vets: public read for active/public vets in active university clinics
    # ------------------------------------------------------------------
    if _table_exists(inspector, "vets"):
        op.execute("ALTER TABLE vets ENABLE ROW LEVEL SECURITY")
        op.execute('DROP POLICY IF EXISTS "rls_vets_public_read" ON vets')
        _create_policy(
            table_name="vets",
            policy_name="rls_vets_public_read",
            using_sql="""
                is_active = TRUE
                AND is_public = TRUE
                AND EXISTS (
                    SELECT 1
                    FROM clinics c
                    WHERE c.id = vets.clinic_id
                      AND c.business_type = 'university_vet'
                      AND COALESCE(c.is_active, TRUE) = TRUE
                )
            """,
        )

    # ------------------------------------------------------------------
    # vet_availability_slots: read only available near-term slots linked
    # to active/public vets in active university clinics
    # ------------------------------------------------------------------
    if _table_exists(inspector, "vet_availability_slots"):
        op.execute("ALTER TABLE vet_availability_slots ENABLE ROW LEVEL SECURITY")
        op.execute('DROP POLICY IF EXISTS "rls_slots_public_read" ON vet_availability_slots')
        _create_policy(
            table_name="vet_availability_slots",
            policy_name="rls_slots_public_read",
            using_sql="""
                status = 'available'
                AND start_at >= NOW() - INTERVAL '1 hour'
                AND start_at < NOW() + INTERVAL '30 days'
                AND EXISTS (
                    SELECT 1
                    FROM vets v
                    JOIN clinics c ON c.id = v.clinic_id
                    WHERE v.id = vet_availability_slots.vet_id
                      AND v.is_active = TRUE
                      AND v.is_public = TRUE
                      AND c.business_type = 'university_vet'
                      AND COALESCE(c.is_active, TRUE) = TRUE
                )
            """,
        )

    # ------------------------------------------------------------------
    # appointments: authenticated patient and vet self-read policies
    # ------------------------------------------------------------------
    if _table_exists(inspector, "appointments"):
        op.execute("ALTER TABLE appointments ENABLE ROW LEVEL SECURITY")
        op.execute('DROP POLICY IF EXISTS "rls_appointments_patient_self_read" ON appointments')
        op.execute('DROP POLICY IF EXISTS "rls_appointments_vet_self_read" ON appointments')
        op.execute('DROP POLICY IF EXISTS "rls_appointments_admin_clinic_read" ON appointments')

        _create_policy(
            table_name="appointments",
            policy_name="rls_appointments_patient_self_read",
            using_sql="""
                user_id::text = current_setting('request.jwt.claim.sub', TRUE)
                AND EXISTS (
                    SELECT 1
                    FROM clinics c
                    WHERE c.id = appointments.clinic_id
                      AND c.business_type = 'university_vet'
                )
            """,
        )
        _create_policy(
            table_name="appointments",
            policy_name="rls_appointments_vet_self_read",
            using_sql="""
                EXISTS (
                    SELECT 1
                    FROM vets v
                    WHERE v.id = appointments.vet_id
                      AND v.user_id::text = current_setting('request.jwt.claim.sub', TRUE)
                      AND v.clinic_id = appointments.clinic_id
                )
            """,
        )
        # Optional admin-style clinic-scoped read if upstream JWT includes
        # role=admin and clinic_id claim.
        _create_policy(
            table_name="appointments",
            policy_name="rls_appointments_admin_clinic_read",
            using_sql="""
                COALESCE(current_setting('request.jwt.claim.role', TRUE), '') = 'admin'
                AND appointments.clinic_id::text = current_setting('request.jwt.claim.clinic_id', TRUE)
            """,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    inspector = sa.inspect(bind)

    if _table_exists(inspector, "appointments"):
        op.execute('DROP POLICY IF EXISTS "rls_appointments_admin_clinic_read" ON appointments')
        op.execute('DROP POLICY IF EXISTS "rls_appointments_vet_self_read" ON appointments')
        op.execute('DROP POLICY IF EXISTS "rls_appointments_patient_self_read" ON appointments')
        op.execute("ALTER TABLE appointments DISABLE ROW LEVEL SECURITY")

    if _table_exists(inspector, "vet_availability_slots"):
        op.execute('DROP POLICY IF EXISTS "rls_slots_public_read" ON vet_availability_slots')
        op.execute("ALTER TABLE vet_availability_slots DISABLE ROW LEVEL SECURITY")

    if _table_exists(inspector, "vets"):
        op.execute('DROP POLICY IF EXISTS "rls_vets_public_read" ON vets')
        op.execute("ALTER TABLE vets DISABLE ROW LEVEL SECURITY")
