import asyncio
import datetime
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload
from sqlalchemy.orm import sessionmaker

from database import Appointment, Clinic, RebookingToken, User, Vet, VetAvailabilitySlot
import services.university_rebooking_service as rebooking_service
from services.storage import get_photo_url
from services.token_utils import InvalidTokenError, verify_rebooking_token
from services.university_booking_service import SlotUnavailableError, book_appointment
from services.university_cancellation_service import (
    AppointmentAlreadyCancelledError,
    cancel_by_patient,
    cancel_by_vet,
)
from services.university_rebooking_service import (
    RebookingTokenExpiredError,
    RebookingTokenUsedError,
    rebook_with_token,
)


async def _seed_university_entities(db_session):
    clinic = Clinic(
        slug=f"univ-{uuid.uuid4().hex[:8]}",
        name=f"University Clinic {uuid.uuid4().hex[:6]}",
        google_calendar_id=f"{uuid.uuid4().hex[:8]}@group.calendar.google.com",
        phone_number=f"+90555{uuid.uuid4().int % 10_000_000:07d}",
        timezone="Europe/Istanbul",
        working_hours_start=datetime.time(9, 0),
        working_hours_end=datetime.time(18, 0),
        appointment_duration_minutes=30,
        is_active=True,
        business_type="university_vet",
    )
    db_session.add(clinic)
    await db_session.flush()

    patient_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
    )
    vet_user = User(
        email=f"vet-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="personel",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add_all([patient_user, vet_user])
    await db_session.flush()

    vet = Vet(
        clinic_id=clinic.id,
        user_id=vet_user.id,
        full_name="Dr. Test Vet",
        email=f"dr-{uuid.uuid4().hex[:8]}@example.com",
        is_active=True,
        is_public=True,
    )
    db_session.add(vet)
    await db_session.flush()

    start_at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)
    end_at = start_at + datetime.timedelta(minutes=30)
    slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=start_at,
        end_at=end_at,
        status="available",
    )
    db_session.add(slot)
    await db_session.flush()

    clinic_id = clinic.id
    patient_user_id = patient_user.id
    vet_user_id = vet_user.id
    vet_id = vet.id
    slot_id = slot.id

    await db_session.commit()
    return clinic_id, patient_user_id, vet_user_id, vet_id, slot_id


def _requires_postgres(db_session) -> None:
    if db_session.bind.dialect.name != "postgresql":
        pytest.skip("requires PostgreSQL locking/constraint semantics")


@pytest.mark.asyncio
async def test_book_appointment_sets_slot_booked_and_creates_appointment(db_session):
    clinic_id, patient_user_id, _vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)

    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )

    assert appt.id is not None

    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    updated_slot = slot_result.scalar_one()
    assert updated_slot.status == "booked"

    appt_result = await db_session.execute(select(Appointment).where(Appointment.id == appt.id))
    saved_appt = appt_result.unique().scalar_one()
    assert saved_appt.status == "scheduled"
    assert saved_appt.vet_id == vet_id
    assert saved_appt.slot_id == slot_id
    assert saved_appt.google_calendar_event_id is None
    assert saved_appt.start_time.tzinfo is None
    assert saved_appt.end_time.tzinfo is None


@pytest.mark.asyncio
async def test_book_appointment_rejects_past_available_slot(db_session):
    clinic_id, patient_user_id, _vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    slot = slot_result.scalar_one()
    past_start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
    slot.start_at = past_start
    slot.end_at = past_start + datetime.timedelta(minutes=30)
    slot.status = "available"
    await db_session.commit()

    with pytest.raises(SlotUnavailableError):
        await book_appointment(
            db=db_session,
            clinic_id=clinic_id,
            vet_id=vet_id,
            slot_id=slot_id,
            user_id=patient_user_id,
            pet_id=None,
            service_name="Muayene",
        )

    refreshed_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    assert refreshed_slot.status == "available"


@pytest.mark.asyncio
async def test_concurrent_booking_same_slot_only_one_succeeds(db_session):
    _requires_postgres(db_session)
    clinic_id, patient_user_id, _vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)

    challenger_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic_id,
        is_verified=True,
    )
    db_session.add(challenger_user)
    await db_session.commit()

    session_factory = sessionmaker(
        bind=db_session.bind,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    start_gate = asyncio.Event()

    async def _attempt_book(user_id: uuid.UUID) -> str:
        async with session_factory() as session:
            await start_gate.wait()
            try:
                await book_appointment(
                    db=session,
                    clinic_id=clinic_id,
                    vet_id=vet_id,
                    slot_id=slot_id,
                    user_id=user_id,
                    pet_id=None,
                    service_name="Muayene",
                )
                return "booked"
            except SlotUnavailableError:
                return "unavailable"

    t1 = asyncio.create_task(_attempt_book(patient_user_id))
    t2 = asyncio.create_task(_attempt_book(challenger_user.id))
    start_gate.set()
    results = await asyncio.gather(t1, t2)

    assert results.count("booked") == 1
    assert results.count("unavailable") == 1

    appt_result = await db_session.execute(
        select(Appointment).where(Appointment.slot_id == slot_id)
    )
    appointments = appt_result.scalars().all()
    assert len(appointments) == 1

    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    slot = slot_result.scalar_one()
    assert slot.status == "booked"


@pytest.mark.asyncio
async def test_overlapping_slot_creation_rejected_by_exclusion_constraint(db_session):
    _requires_postgres(db_session)
    clinic_id, _patient_user_id, _vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)

    base_slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    base_slot = base_slot_result.scalar_one()

    overlapping_slot = VetAvailabilitySlot(
        clinic_id=clinic_id,
        vet_id=vet_id,
        start_at=base_slot.start_at + datetime.timedelta(minutes=15),
        end_at=base_slot.end_at + datetime.timedelta(minutes=15),
        status="available",
    )
    db_session.add(overlapping_slot)

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_cancel_by_vet_releases_slot_and_creates_signed_rebooking_token(db_session):
    clinic_id, patient_user_id, vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )

    token_row, signed_token, rebooking_url = await cancel_by_vet(
        db=db_session,
        appointment_id=appt.id,
        vet_user_id=vet_user_id,
        reason="Doctor unavailable",
    )

    claims = verify_rebooking_token(signed_token)
    assert claims["jti"] == token_row.jti
    assert str(claims["sub"]) == str(patient_user_id)
    assert "token=" in rebooking_url

    appt_result = await db_session.execute(select(Appointment).where(Appointment.id == appt.id))
    cancelled_appt = appt_result.unique().scalar_one()
    assert cancelled_appt.status == "cancelled_by_vet"

    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    freed_slot = slot_result.scalar_one()
    assert freed_slot.status == "available"


@pytest.mark.asyncio
async def test_cancel_by_patient_releases_slot(db_session):
    clinic_id, patient_user_id, _vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )

    await cancel_by_patient(
        db=db_session,
        appointment_id=appt.id,
        patient_user_id=patient_user_id,
    )

    appt_result = await db_session.execute(select(Appointment).where(Appointment.id == appt.id))
    cancelled_appt = appt_result.unique().scalar_one()
    assert cancelled_appt.status == "cancelled_by_patient"

    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot_id)
    )
    freed_slot = slot_result.scalar_one()
    assert freed_slot.status == "available"


def test_lock_appointment_query_avoids_outer_joins_for_for_update():
    stmt = (
        select(Appointment)
        .options(lazyload("*"))
        .where(Appointment.id == 1)
        .with_for_update()
    )
    sql = str(stmt)
    assert "FOR UPDATE" in sql
    assert "JOIN" not in sql


def test_university_start_time_unique_index_ignores_cancelled_appointments():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "alembic/versions/i2j3k4l5m6n7_allow_reuse_of_cancelled_university_slots.py"
    )
    migration_sql = migration_path.read_text(encoding="utf-8")
    assert "uq_appt_university_clinic_vet_start" in migration_sql
    assert (
        "COALESCE(status, 'scheduled') NOT IN ('cancelled_by_vet', 'cancelled_by_patient')"
        in migration_sql
    )


@pytest.mark.asyncio
async def test_rebook_with_token_consumes_token_once(db_session):
    clinic_id, patient_user_id, vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )
    _token_row, signed_token, _url = await cancel_by_vet(
        db=db_session,
        appointment_id=appt.id,
        vet_user_id=vet_user_id,
        reason="Doctor unavailable",
    )

    new_start = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2)
    new_slot = VetAvailabilitySlot(
        clinic_id=clinic_id,
        vet_id=vet_id,
        start_at=new_start,
        end_at=new_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add(new_slot)
    await db_session.commit()

    new_appt = await rebook_with_token(
        db=db_session,
        signed_token=signed_token,
        new_vet_id=vet_id,
        new_slot_id=new_slot.id,
    )

    new_appt_result = await db_session.execute(select(Appointment).where(Appointment.id == new_appt.id))
    saved_new_appt = new_appt_result.unique().scalar_one()
    assert saved_new_appt.status == "scheduled"
    assert saved_new_appt.slot_id == new_slot.id

    token_result = await db_session.execute(
        select(RebookingToken).where(RebookingToken.jti == verify_rebooking_token(signed_token)["jti"])
    )
    used_token = token_result.scalar_one()
    assert used_token.used_at is not None
    await db_session.commit()

    with pytest.raises(RebookingTokenUsedError):
        await rebook_with_token(
            db=db_session,
            signed_token=signed_token,
            new_vet_id=vet_id,
            new_slot_id=new_slot.id,
        )


@pytest.mark.asyncio
async def test_rebook_with_expired_token_returns_expired_error(db_session):
    clinic_id, patient_user_id, vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )
    token_row, signed_token, _url = await cancel_by_vet(
        db=db_session,
        appointment_id=appt.id,
        vet_user_id=vet_user_id,
        reason="Doctor unavailable",
    )
    token_row.expires_at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)
    await db_session.commit()

    new_start = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2)
    new_slot = VetAvailabilitySlot(
        clinic_id=clinic_id,
        vet_id=vet_id,
        start_at=new_start,
        end_at=new_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add(new_slot)
    await db_session.commit()

    with pytest.raises(RebookingTokenExpiredError):
        await rebook_with_token(
            db=db_session,
            signed_token=signed_token,
            new_vet_id=vet_id,
            new_slot_id=new_slot.id,
        )


@pytest.mark.asyncio
async def test_cancel_rejects_non_scheduled_status(db_session):
    clinic_id, patient_user_id, _vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )
    appt.status = "completed"
    await db_session.commit()

    with pytest.raises(AppointmentAlreadyCancelledError):
        await cancel_by_patient(
            db=db_session,
            appointment_id=appt.id,
            patient_user_id=patient_user_id,
        )


@pytest.mark.asyncio
async def test_rebook_maps_integrity_error_to_slot_unavailable(db_session, monkeypatch):
    clinic_id, patient_user_id, vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )
    _token_row, signed_token, _url = await cancel_by_vet(
        db=db_session,
        appointment_id=appt.id,
        vet_user_id=vet_user_id,
        reason="Doctor unavailable",
    )

    new_start = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2)
    new_slot = VetAvailabilitySlot(
        clinic_id=clinic_id,
        vet_id=vet_id,
        start_at=new_start,
        end_at=new_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add(new_slot)
    await db_session.commit()

    async def _raise_integrity_error(**_kwargs):
        raise IntegrityError("insert appointment", {}, Exception("unique violation"))

    monkeypatch.setattr(
        rebooking_service,
        "_book_appointment_in_transaction",
        _raise_integrity_error,
    )

    with pytest.raises(SlotUnavailableError):
        await rebook_with_token(
            db=db_session,
            signed_token=signed_token,
            new_vet_id=vet_id,
            new_slot_id=new_slot.id,
        )

    token_result = await db_session.execute(
        select(RebookingToken).where(RebookingToken.jti == verify_rebooking_token(signed_token)["jti"])
    )
    token_row = token_result.scalar_one()
    assert token_row.used_at is None


@pytest.mark.asyncio
async def test_rebook_keeps_token_unused_when_target_slot_unavailable(db_session):
    clinic_id, patient_user_id, vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )
    token_row, signed_token, _url = await cancel_by_vet(
        db=db_session,
        appointment_id=appt.id,
        vet_user_id=vet_user_id,
        reason="Doctor unavailable",
    )
    token_jti = token_row.jti

    second_patient = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic_id,
        is_verified=True,
    )
    db_session.add(second_patient)
    await db_session.flush()

    conflict_start = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2)
    conflict_slot = VetAvailabilitySlot(
        clinic_id=clinic_id,
        vet_id=vet_id,
        start_at=conflict_start,
        end_at=conflict_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add(conflict_slot)
    await db_session.commit()

    await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=conflict_slot.id,
        user_id=second_patient.id,
        pet_id=None,
        service_name="Muayene",
    )

    with pytest.raises(SlotUnavailableError):
        await rebook_with_token(
            db=db_session,
            signed_token=signed_token,
            new_vet_id=vet_id,
            new_slot_id=conflict_slot.id,
        )

    token_result = await db_session.execute(
        select(RebookingToken).where(RebookingToken.jti == token_jti)
    )
    persisted_token = token_result.scalar_one()
    assert persisted_token.used_at is None


@pytest.mark.asyncio
async def test_rebook_rejects_missing_required_claims(monkeypatch, db_session):
    clinic_id, patient_user_id, vet_user_id, vet_id, slot_id = await _seed_university_entities(db_session)
    appt = await book_appointment(
        db=db_session,
        clinic_id=clinic_id,
        vet_id=vet_id,
        slot_id=slot_id,
        user_id=patient_user_id,
        pet_id=None,
        service_name="Muayene",
    )
    token_row, _signed_token, _url = await cancel_by_vet(
        db=db_session,
        appointment_id=appt.id,
        vet_user_id=vet_user_id,
        reason="Doctor unavailable",
    )

    def _fake_verify(_signed_token: str, **_kwargs):
        return {"jti": token_row.jti, "sub": str(uuid.uuid4())}

    monkeypatch.setattr(rebooking_service, "verify_rebooking_token", _fake_verify)

    with pytest.raises(InvalidTokenError, match="required claims"):
        await rebook_with_token(
            db=db_session,
            signed_token="fake",
            new_vet_id=uuid.uuid4(),
            new_slot_id=uuid.uuid4(),
        )


def test_get_photo_url_builds_public_supabase_url(monkeypatch):
    from settings import settings

    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")

    url = get_photo_url("vets/dr ayse.png")
    assert (
        url
        == "https://example.supabase.co/storage/v1/object/public/vet-photos/vets/dr%20ayse.png"
    )
    assert get_photo_url(None) is None
