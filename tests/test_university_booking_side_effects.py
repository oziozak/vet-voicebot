import datetime
import uuid

import pytest
from sqlalchemy import select

from api.routers import university_appointments
from tools import university_appointments as university_appointment_tools
from database import Appointment, Clinic, User, Vet, VetAvailabilitySlot


class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_send_booking_side_effects_updates_calendar_event_id_with_joined_eager_loads(
    db_session, monkeypatch
):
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
        full_name="Patient User",
        phone_number="05345629972",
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
    slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=start_at,
        end_at=start_at + datetime.timedelta(minutes=30),
        status="booked",
    )
    db_session.add(slot)
    await db_session.flush()

    appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=slot.start_at.replace(tzinfo=None),
        end_time=slot.end_at.replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=slot.id,
        status="scheduled",
    )
    db_session.add(appointment)
    await db_session.commit()

    monkeypatch.setattr(university_appointments, "SessionLocal", lambda: _SessionCtx(db_session))

    async def _fake_send_sms(*_args, **_kwargs):
        return True

    async def _fake_create_calendar_event(**_kwargs):
        return {"id": "event-123"}

    monkeypatch.setattr(university_appointments, "send_sms", _fake_send_sms)
    monkeypatch.setattr(
        university_appointments.google_calendar_client,
        "create_calendar_event",
        _fake_create_calendar_event,
    )

    await university_appointments._send_booking_side_effects(
        clinic=clinic,
        appointment_id=appointment.id,
        slot_id=slot.id,
        owner_name="Patient User",
        owner_phone="05345629972",
        vet_name=vet.full_name,
    )

    appt_result = await db_session.execute(
        select(Appointment).where(Appointment.id == appointment.id)
    )
    refreshed = appt_result.unique().scalar_one()
    assert refreshed.google_calendar_event_id == "event-123"


@pytest.mark.asyncio
async def test_voice_booking_side_effects_updates_calendar_event_id_without_sms_blocking(
    db_session, monkeypatch
):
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
        full_name="Patient User",
        phone_number="05345629972",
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
        full_name="Dr. Voice Vet",
        email=f"dr-{uuid.uuid4().hex[:8]}@example.com",
        is_active=True,
        is_public=True,
    )
    db_session.add(vet)
    await db_session.flush()

    start_at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)
    slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=start_at,
        end_at=start_at + datetime.timedelta(minutes=30),
        status="booked",
    )
    db_session.add(slot)
    await db_session.flush()

    appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=slot.start_at.replace(tzinfo=None),
        end_time=slot.end_at.replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=slot.id,
        status="scheduled",
    )
    db_session.add(appointment)
    await db_session.commit()

    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )

    async def _fake_send_sms(*_args, **_kwargs):
        return True

    async def _fake_create_calendar_event(**_kwargs):
        return {"id": "voice-event-123"}

    monkeypatch.setattr(university_appointment_tools, "send_sms", _fake_send_sms)
    monkeypatch.setattr(
        university_appointment_tools.google_calendar_client,
        "create_calendar_event",
        _fake_create_calendar_event,
    )

    await university_appointment_tools._send_voice_booking_side_effects(
        clinic_id=clinic.id,
        appointment_id=appointment.id,
        slot_id=slot.id,
        owner_name="Patient User",
        owner_phone="05345629972",
        vet_name=vet.full_name,
    )

    appt_result = await db_session.execute(
        select(Appointment).where(Appointment.id == appointment.id)
    )
    refreshed = appt_result.unique().scalar_one()
    assert refreshed.google_calendar_event_id == "voice-event-123"


@pytest.mark.asyncio
async def test_voice_cancellation_side_effects_deletes_calendar_event_and_notifies_vet(
    db_session, monkeypatch
):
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
    await db_session.commit()

    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )

    deleted_events = []
    sent_sms = []

    async def _fake_cancel_calendar_event_only(clinic_ctx, event_id):
        deleted_events.append((clinic_ctx.id, event_id))
        return True

    async def _fake_send_sms(to_number, body, **kwargs):
        sent_sms.append({"to_number": to_number, "body": body, **kwargs})
        return {"success": True}

    monkeypatch.setattr(
        university_appointment_tools.google_calendar_client,
        "cancel_calendar_event_only",
        _fake_cancel_calendar_event_only,
    )
    monkeypatch.setattr(university_appointment_tools, "send_sms", _fake_send_sms)

    await university_appointment_tools._send_voice_cancellation_side_effects(
        clinic_id=clinic.id,
        appointment_id=123,
        old_calendar_event_id="voice-cancel-event",
        vet_phone="+905551110000",
    )

    assert deleted_events == [(str(clinic.id), "voice-cancel-event")]
    assert sent_sms[0]["to_number"] == "+905551110000"
    assert sent_sms[0]["event_type"] == "university_voice_patient_cancellation_to_vet"
    assert "iptal etti" in sent_sms[0]["body"]
