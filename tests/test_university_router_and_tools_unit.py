import datetime
import uuid
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from api.routers import university_appointments, university_slots
from context import clinic_context, user_call_context
from database import Appointment, Clinic, User, Vet, VetAvailabilitySlot
from schemas import ClinicCtx, UniversityBookingRequest, VetCancelRequest
from services.university_rate_limit import (
    _reset_university_rate_limiter_for_tests,
    enforce_university_rate_limit,
)
from services.university_sms_templates import (
    booking_confirmation_sms,
    patient_cancellation_to_vet_sms,
    rebooking_confirmation_sms,
    vet_cancellation_with_rebooking_sms,
)
from tools import university_appointments as university_appointment_tools
from tools import university_vets as university_vet_tools


class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


def test_main_includes_university_slots_before_university_vets_router():
    main_source = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
    slots_include = "app.include_router(university_slots.router)"
    vets_include = "app.include_router(university_vets.router)"

    assert slots_include in main_source
    assert vets_include in main_source
    assert main_source.index(slots_include) < main_source.index(vets_include)


def test_university_vet_name_match_rejects_different_first_name_same_surname():
    vets = [
        SimpleNamespace(full_name="Doç. Dr. Mehmet Yılmaz"),
        SimpleNamespace(full_name="Dr. Fatma Şahin"),
    ]

    assert university_vet_tools._select_vet_by_name(vets, "Ayşe Yılmaz") is None
    assert university_vet_tools._select_vet_by_name(vets, "Fatma Hoca").full_name == "Dr. Fatma Şahin"
    assert university_vet_tools._select_vet_by_name(vets, "Mehmet Yılmz").full_name == "Doç. Dr. Mehmet Yılmaz"


async def _seed_public_university_vet(db_session):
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

    vet_user = User(
        email=f"vet-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="vet",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add(vet_user)
    await db_session.flush()

    vet = Vet(
        clinic_id=clinic.id,
        user_id=vet_user.id,
        full_name="Dr. Unit Test",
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
        status="available",
    )
    db_session.add(slot)
    await db_session.commit()

    return clinic, vet, slot


@pytest.mark.asyncio
async def test_booking_rate_limit_allows_first_five_then_blocks():
    _reset_university_rate_limiter_for_tests()

    for _ in range(5):
        enforce_university_rate_limit(action="booking", user_key="+905551112233", limit=5)

    with pytest.raises(HTTPException) as exc_info:
        enforce_university_rate_limit(action="booking", user_key="+905551112233", limit=5)

    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_cancel_rate_limit_allows_first_three_then_blocks():
    _reset_university_rate_limiter_for_tests()

    for _ in range(3):
        enforce_university_rate_limit(action="cancel", user_key="user-1", limit=3)

    with pytest.raises(HTTPException) as exc_info:
        enforce_university_rate_limit(action="cancel", user_key="user-1", limit=3)

    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_booking_router_returns_429_when_rate_limited(monkeypatch):
    def _raise_limit(**_kwargs):
        raise HTTPException(status_code=429, detail="Too many booking requests")

    monkeypatch.setattr(university_appointments, "enforce_university_rate_limit", _raise_limit)

    with pytest.raises(HTTPException) as exc_info:
        await university_appointments.create_university_booking(
            clinic_slug="clinic-slug",
            payload=UniversityBookingRequest(
                vet_id=uuid.uuid4(),
                slot_id=uuid.uuid4(),
                owner_name="Test Owner",
                owner_phone="+905551112233",
            ),
            current_user=None,
            db=None,  # limiter runs before DB calls
        )

    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_cancel_router_returns_429_when_rate_limited(monkeypatch):
    def _raise_limit(**_kwargs):
        raise HTTPException(status_code=429, detail="Too many cancel requests")

    monkeypatch.setattr(university_appointments, "enforce_university_rate_limit", _raise_limit)

    with pytest.raises(HTTPException) as exc_info:
        await university_appointments.cancel_university_appointment_by_vet(
            clinic_slug="clinic-slug",
            appointment_id=1,
            payload=VetCancelRequest(reason="test"),
            current_user=SimpleNamespace(id=uuid.uuid4()),
            db=None,  # limiter runs before DB calls
        )

    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_create_university_booking_succeeds_after_guest_lookup_leaves_transaction_open(db_session, monkeypatch):
    _reset_university_rate_limiter_for_tests()
    clinic, vet, slot = await _seed_public_university_vet(db_session)

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointments, "_safe_task", _discard_task)

    response = await university_appointments.create_university_booking(
        clinic_slug=clinic.slug,
        payload=UniversityBookingRequest(
            vet_id=vet.id,
            slot_id=slot.id,
            owner_name="Test Owner",
            owner_phone="05345629972",
            owner_email="test@example.com",
            pet_name="Boncuk",
            pet_species="Kedi",
            service_name="Genel muayene",
        ),
        current_user=None,
        db=db_session,
    )

    assert response.appointment_id is not None
    assert response.vet_name == vet.full_name
    assert response.status == "scheduled"

    appointment_result = await db_session.execute(
        select(Appointment).where(Appointment.id == response.appointment_id)
    )
    appointment = appointment_result.unique().scalar_one()
    assert appointment.slot_id == slot.id
    assert appointment.status == "scheduled"

    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot.id)
    )
    updated_slot = slot_result.scalar_one()
    assert updated_slot.status == "booked"


@pytest.mark.asyncio
async def test_create_university_booking_uses_authenticated_user_for_patient_bookings(db_session, monkeypatch):
    _reset_university_rate_limiter_for_tests()
    clinic, vet, slot = await _seed_public_university_vet(db_session)

    current_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=None,
        is_verified=True,
    )
    db_session.add(current_user)
    await db_session.commit()
    await db_session.refresh(current_user)

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointments, "_safe_task", _discard_task)

    response = await university_appointments.create_university_booking(
        clinic_slug=clinic.slug,
        payload=UniversityBookingRequest(
            vet_id=vet.id,
            slot_id=slot.id,
            owner_name="Logged In Patient",
            owner_phone="05345629972",
            owner_email=current_user.email,
            pet_name="Boncuk",
            pet_species="Kedi",
            service_name="Genel muayene",
        ),
        current_user=current_user,
        db=db_session,
    )

    appointment_result = await db_session.execute(
        select(Appointment).where(Appointment.id == response.appointment_id)
    )
    appointment = appointment_result.unique().scalar_one()
    assert appointment.user_id == current_user.id

    user_result = await db_session.execute(select(User).where(User.id == current_user.id))
    refreshed_user = user_result.unique().scalar_one()
    assert refreshed_user.full_name == "Logged In Patient"
    assert refreshed_user.phone_number == "05345629972"


@pytest.mark.asyncio
async def test_list_my_university_appointments_returns_authenticated_user_bookings(db_session, monkeypatch):
    _reset_university_rate_limiter_for_tests()
    clinic, vet, slot = await _seed_public_university_vet(db_session)

    current_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=None,
        is_verified=True,
    )
    db_session.add(current_user)
    await db_session.commit()
    await db_session.refresh(current_user)

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointments, "_safe_task", _discard_task)

    booking_response = await university_appointments.create_university_booking(
        clinic_slug=clinic.slug,
        payload=UniversityBookingRequest(
            vet_id=vet.id,
            slot_id=slot.id,
            owner_name="Logged In Patient",
            owner_phone="05345629972",
            owner_email=current_user.email,
            pet_name="Boncuk",
            pet_species="Kedi",
            service_name="Genel muayene",
        ),
        current_user=current_user,
        db=db_session,
    )

    response = await university_appointments.list_my_university_appointments(
        clinic_slug=clinic.slug,
        current_user=current_user,
        db=db_session,
    )

    assert len(response.appointments) == 1
    assert response.appointments[0].appointment_id == booking_response.appointment_id
    assert response.appointments[0].vet_name == vet.full_name


@pytest.mark.asyncio
async def test_cancel_by_patient_route_succeeds_after_route_reads_open_transaction(db_session, monkeypatch):
    _reset_university_rate_limiter_for_tests()
    clinic, vet, slot = await _seed_public_university_vet(db_session)

    current_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=None,
        is_verified=True,
        phone_number="05345629972",
        full_name="Logged In Patient",
    )
    db_session.add(current_user)
    await db_session.commit()
    await db_session.refresh(current_user)

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointments, "_safe_task", _discard_task)

    booking_response = await university_appointments.create_university_booking(
        clinic_slug=clinic.slug,
        payload=UniversityBookingRequest(
            vet_id=vet.id,
            slot_id=slot.id,
            owner_name="Logged In Patient",
            owner_phone="05345629972",
            owner_email=current_user.email,
            pet_name="Boncuk",
            pet_species="Kedi",
            service_name="Genel muayene",
        ),
        current_user=current_user,
        db=db_session,
    )

    response = await university_appointments.cancel_university_appointment_by_patient(
        clinic_slug=clinic.slug,
        appointment_id=booking_response.appointment_id,
        payload=SimpleNamespace(reason="test"),
        current_user=current_user,
        db=db_session,
    )

    assert response.appointment_id == booking_response.appointment_id

    appointment_result = await db_session.execute(
        select(Appointment).where(Appointment.id == booking_response.appointment_id)
    )
    appointment = appointment_result.unique().scalar_one()
    assert appointment.status == "cancelled_by_patient"

    slot_result = await db_session.execute(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot.id)
    )
    updated_slot = slot_result.scalar_one()
    assert updated_slot.status == "available"


@pytest.mark.asyncio
async def test_vet_cannot_delete_booked_slot(db_session):
    clinic = Clinic(
        slug=f"univ-{uuid.uuid4().hex[:8]}",
        name="Univ",
        google_calendar_id=f"{uuid.uuid4().hex[:8]}@group.calendar.google.com",
        phone_number="+905551111111",
        timezone="Europe/Istanbul",
        working_hours_start=datetime.time(9, 0),
        working_hours_end=datetime.time(18, 0),
        appointment_duration_minutes=30,
        is_active=True,
        business_type="university_vet",
    )
    db_session.add(clinic)
    await db_session.flush()

    vet_user = User(
        email=f"vet-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="vet",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add(vet_user)
    await db_session.flush()

    vet = Vet(
        clinic_id=clinic.id,
        user_id=vet_user.id,
        full_name="Dr. Unit Test",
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
    await db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        await university_slots.delete_university_my_slot(
            clinic_slug=clinic.slug,
            slot_id=slot.id,
            current_user=vet_user,
            db=db_session,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "Booked or blocked slots cannot be deleted"


@pytest.mark.asyncio
async def test_vet_cannot_delete_slot_linked_to_appointment_history(db_session):
    clinic = Clinic(
        slug=f"univ-{uuid.uuid4().hex[:8]}",
        name="Univ",
        google_calendar_id=f"{uuid.uuid4().hex[:8]}@group.calendar.google.com",
        phone_number="+905551111111",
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
        role="vet",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add_all([patient_user, vet_user])
    await db_session.flush()

    vet = Vet(
        clinic_id=clinic.id,
        user_id=vet_user.id,
        full_name="Dr. Unit Test",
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
        status="available",
    )
    db_session.add(slot)
    await db_session.flush()

    appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=start_at.replace(tzinfo=None),
        end_time=(start_at + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=slot.id,
        status="cancelled_by_patient",
    )
    db_session.add(appointment)
    await db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        await university_slots.delete_university_my_slot(
            clinic_slug=clinic.slug,
            slot_id=slot.id,
            current_user=vet_user,
            db=db_session,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "Slots linked to appointment history cannot be deleted"


@pytest.mark.asyncio
async def test_university_list_vet_slots_suggests_retry_when_no_match(db_session, monkeypatch):
    clinic = ClinicCtx(
        id="1",
        name="Univ",
        slug="univ",
        calendar_id=None,
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(university_vet_tools.database, "SessionLocal", lambda: _SessionCtx(db_session))
    token = clinic_context.set(clinic)
    try:
        result = await university_vet_tools.list_vet_slots.ainvoke({"vet_name": "Bilinmeyen Vet"})
    finally:
        clinic_context.reset(token)

    assert result
    assert "farkli bir isim veya uzmanlik" in result[0]["message"]


@pytest.mark.asyncio
async def test_university_list_vet_slots_returns_resolved_vet_name_for_noisy_match(db_session, monkeypatch):
    clinic, vet, slot = await _seed_public_university_vet(db_session)
    vet.full_name = "Dr. Fatma Şahin"
    vet.title = "Dr."
    vet.specialty = "Dahiliye"
    await db_session.commit()

    clinic_ctx = ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(university_vet_tools.database, "SessionLocal", lambda: _SessionCtx(db_session))
    token = clinic_context.set(clinic_ctx)
    try:
        result = await university_vet_tools.list_vet_slots.ainvoke({"vet_name": "Fatma Hoca"})
    finally:
        clinic_context.reset(token)

    assert result
    assert result[0]["vet_name"] == "Dr. Fatma Şahin"
    assert result[0]["vet_title"] == "Dr."
    assert result[0]["vet_specialty"] == "Dahiliye"
    assert result[0]["slot_id"] == str(slot.id)
    assert " ile " in result[0]["time_range"]
    assert "spoken_summary" in result[0]
    assert "-" not in result[0]["spoken_time_range"]


@pytest.mark.asyncio
async def test_university_list_vet_slots_filters_past_available_slots(db_session, monkeypatch):
    clinic, vet, future_slot = await _seed_public_university_vet(db_session)
    past_start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=7)
    past_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=past_start,
        end_at=past_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add(past_slot)
    await db_session.commit()

    clinic_ctx = ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(university_vet_tools.database, "SessionLocal", lambda: _SessionCtx(db_session))
    token = clinic_context.set(clinic_ctx)
    try:
        result = await university_vet_tools.list_vet_slots.ainvoke({"vet_name": "Unit Test"})
    finally:
        clinic_context.reset(token)

    slot_ids = {item["slot_id"] for item in result}
    assert str(future_slot.id) in slot_ids
    assert str(past_slot.id) not in slot_ids


@pytest.mark.asyncio
async def test_university_create_appointment_suggests_retry_when_no_match(db_session, monkeypatch):
    clinic = ClinicCtx(
        id="1",
        name="Univ",
        slug="univ",
        calendar_id=None,
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )
    token = clinic_context.set(clinic)
    try:
        result = await university_appointment_tools.create_university_appointment.ainvoke(
            {
                "vet_name": "Bilinmeyen Vet",
                "slot_id": str(uuid.uuid4()),
                "owner_name": "Hasta",
                "owner_phone": "+905551112233",
                "service_name": "Muayene",
            }
        )
    finally:
        clinic_context.reset(token)

    assert result["status"] == "error"
    assert "farkli bir isim veya uzmanlik" in result["message"]


@pytest.mark.asyncio
async def test_university_create_appointment_resolves_slot_from_date_time_and_call_phone(db_session, monkeypatch):
    clinic, vet, slot = await _seed_public_university_vet(db_session)
    clinic_ctx = ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    slot_start = slot.start_at
    if slot_start.tzinfo is None:
        slot_start = slot_start.replace(tzinfo=datetime.timezone.utc)
    local_start = slot_start.astimezone(ZoneInfo(clinic.timezone))

    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointment_tools, "_safe_task", _discard_task)
    clinic_token = clinic_context.set(clinic_ctx)
    call_token = user_call_context.set({"caller_phone": "+905551112233", "call_sid": "call-test"})
    try:
        result = await university_appointment_tools.create_university_appointment.ainvoke(
            {
                "vet_name": "Unit Test",
                "owner_name": "Ozan Test",
                "appointment_date": local_start.date().isoformat(),
                "appointment_time": local_start.strftime("%H:%M"),
            }
        )
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert result["status"] == "success"
    assert result["vet_name"] == vet.full_name
    assert result["slot_id"] == str(slot.id)

    refreshed_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == slot.id)
    )
    assert refreshed_slot.status == "booked"

    appointment = await db_session.scalar(
        select(Appointment).where(Appointment.slot_id == slot.id)
    )
    assert appointment.service_name == "Muayene"


@pytest.mark.asyncio
async def test_university_voice_list_appointments_returns_callers_active_future_bookings(db_session, monkeypatch):
    clinic, vet, _slot = await _seed_public_university_vet(db_session)
    patient_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
        full_name="Ozan Özak",
        phone_number="+905551112233",
    )
    db_session.add(patient_user)
    await db_session.flush()

    clinic_tz = ZoneInfo(clinic.timezone)
    active_local = datetime.datetime.combine(
        datetime.datetime.now(clinic_tz).date() + datetime.timedelta(days=2),
        datetime.time(14, 0),
        tzinfo=clinic_tz,
    )
    cancelled_local = active_local + datetime.timedelta(hours=1)
    active_start = active_local.astimezone(datetime.timezone.utc)
    cancelled_start = cancelled_local.astimezone(datetime.timezone.utc)

    active_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=active_start,
        end_at=active_start + datetime.timedelta(minutes=30),
        status="booked",
    )
    cancelled_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=cancelled_start,
        end_at=cancelled_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add_all([active_slot, cancelled_slot])
    await db_session.flush()

    active_appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=active_start.replace(tzinfo=None),
        end_time=(active_start + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=active_slot.id,
        status="scheduled",
    )
    cancelled_appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Kontrol",
        start_time=cancelled_start.replace(tzinfo=None),
        end_time=(cancelled_start + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=cancelled_slot.id,
        status="cancelled_by_patient",
    )
    db_session.add_all([active_appointment, cancelled_appointment])
    await db_session.commit()

    clinic_ctx = ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )
    clinic_token = clinic_context.set(clinic_ctx)
    call_token = user_call_context.set({"caller_phone": "+905551112233", "call_sid": "call-test"})
    try:
        result = await university_appointment_tools.list_university_appointments.ainvoke({})
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert result["status"] == "success"
    assert [item["appointment_id"] for item in result["appointments"]] == [active_appointment.id]
    assert result["appointments"][0]["vet_name"] == vet.full_name
    assert result["appointments"][0]["time_range"] == "14:00 ile 14:30 arası"
    assert result["appointments"][0]["spoken_time_range"] == "14:00 ile 14:30 arası"
    assert "spoken_summary" in result["appointments"][0]


@pytest.mark.asyncio
async def test_university_voice_cancel_appointment_releases_requested_booking(db_session, monkeypatch):
    clinic, vet, _slot = await _seed_public_university_vet(db_session)
    patient_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
        full_name="Ozan Özak",
        phone_number="+905551112233",
    )
    db_session.add(patient_user)
    await db_session.flush()

    clinic_tz = ZoneInfo(clinic.timezone)
    local_day = datetime.datetime.now(clinic_tz).date() + datetime.timedelta(days=2)
    keep_local = datetime.datetime.combine(local_day, datetime.time(12, 0), tzinfo=clinic_tz)
    cancel_local = datetime.datetime.combine(local_day, datetime.time(14, 0), tzinfo=clinic_tz)
    keep_start = keep_local.astimezone(datetime.timezone.utc)
    cancel_start = cancel_local.astimezone(datetime.timezone.utc)

    keep_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=keep_start,
        end_at=keep_start + datetime.timedelta(minutes=30),
        status="booked",
    )
    cancel_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=cancel_start,
        end_at=cancel_start + datetime.timedelta(minutes=30),
        status="booked",
    )
    db_session.add_all([keep_slot, cancel_slot])
    await db_session.flush()

    keep_appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=keep_start.replace(tzinfo=None),
        end_time=(keep_start + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=keep_slot.id,
        status="scheduled",
    )
    cancel_appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=cancel_start.replace(tzinfo=None),
        end_time=(cancel_start + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=cancel_slot.id,
        status="scheduled",
        google_calendar_event_id="cancel-event-id",
    )
    db_session.add_all([keep_appointment, cancel_appointment])
    await db_session.commit()

    clinic_ctx = ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointment_tools, "_safe_task", _discard_task)
    clinic_token = clinic_context.set(clinic_ctx)
    call_token = user_call_context.set({"caller_phone": "+905551112233", "call_sid": "call-test"})
    try:
        result = await university_appointment_tools.cancel_university_appointment.ainvoke(
            {
                "vet_name": vet.full_name,
                "original_appointment_date": cancel_local.date().isoformat(),
                "original_appointment_time": cancel_local.strftime("%H:%M"),
            }
        )
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert result["status"] == "success"
    assert result["appointment_id"] == cancel_appointment.id
    assert result["spoken_time_range"] == "14:00 ile 14:30 arası"

    refreshed_cancel = await db_session.scalar(
        select(Appointment).where(Appointment.id == cancel_appointment.id)
    )
    refreshed_keep = await db_session.scalar(
        select(Appointment).where(Appointment.id == keep_appointment.id)
    )
    refreshed_cancel_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == cancel_slot.id)
    )
    refreshed_keep_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == keep_slot.id)
    )

    assert refreshed_cancel.status == "cancelled_by_patient"
    assert refreshed_cancel.cancelled_by == patient_user.id
    assert refreshed_keep.status == "scheduled"
    assert refreshed_cancel_slot.status == "available"
    assert refreshed_keep_slot.status == "booked"


@pytest.mark.asyncio
async def test_university_change_appointment_moves_existing_booking_without_duplicate_active(db_session, monkeypatch):
    clinic, vet, _slot = await _seed_public_university_vet(db_session)
    target_vet_user = User(
        email=f"target-vet-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="vet",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add(target_vet_user)
    await db_session.flush()

    target_vet = Vet(
        clinic_id=clinic.id,
        user_id=target_vet_user.id,
        full_name="Dr. Target Vet",
        is_active=True,
        is_public=True,
    )
    db_session.add(target_vet)
    await db_session.flush()

    patient_user = User(
        email=f"patient-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
        full_name="Ozan Özak",
        phone_number="+905551112233",
    )
    db_session.add(patient_user)
    await db_session.flush()

    clinic_tz = ZoneInfo(clinic.timezone)
    local_day = datetime.datetime.now(clinic_tz).date() + datetime.timedelta(days=2)
    other_local = datetime.datetime.combine(local_day, datetime.time(12, 0), tzinfo=clinic_tz)
    old_local = datetime.datetime.combine(local_day, datetime.time(14, 0), tzinfo=clinic_tz)
    new_local = datetime.datetime.combine(local_day, datetime.time(17, 0), tzinfo=clinic_tz)
    other_start = other_local.astimezone(datetime.timezone.utc)
    old_start = old_local.astimezone(datetime.timezone.utc)
    new_start = new_local.astimezone(datetime.timezone.utc)

    other_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=other_start,
        end_at=other_start + datetime.timedelta(minutes=30),
        status="booked",
    )
    old_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=vet.id,
        start_at=old_start,
        end_at=old_start + datetime.timedelta(minutes=30),
        status="booked",
    )
    new_slot = VetAvailabilitySlot(
        clinic_id=clinic.id,
        vet_id=target_vet.id,
        start_at=new_start,
        end_at=new_start + datetime.timedelta(minutes=30),
        status="available",
    )
    db_session.add_all([other_slot, old_slot, new_slot])
    await db_session.flush()

    other_appointment = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=other_start.replace(tzinfo=None),
        end_time=(other_start + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=other_slot.id,
        status="scheduled",
    )
    original = Appointment(
        clinic_id=clinic.id,
        user_id=patient_user.id,
        pet_id=None,
        service_name="Kontrol",
        start_time=old_start.replace(tzinfo=None),
        end_time=(old_start + datetime.timedelta(minutes=30)).replace(tzinfo=None),
        created_by_user_id=patient_user.id,
        vet_id=vet.id,
        slot_id=old_slot.id,
        status="scheduled",
        google_calendar_event_id="old-event-id",
    )
    db_session.add_all([other_appointment, original])
    await db_session.commit()

    clinic_ctx = ClinicCtx(
        id=str(clinic.id),
        name=clinic.name,
        slug=clinic.slug,
        calendar_id=clinic.google_calendar_id,
        timezone=clinic.timezone,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="university_vet",
    )
    monkeypatch.setattr(
        university_appointment_tools.database,
        "SessionLocal",
        lambda: _SessionCtx(db_session),
    )

    def _discard_task(coro, task_name: str) -> None:
        coro.close()

    monkeypatch.setattr(university_appointment_tools, "_safe_task", _discard_task)
    clinic_token = clinic_context.set(clinic_ctx)
    call_token = user_call_context.set({"caller_phone": "+905551112233", "call_sid": "call-test"})
    try:
        result = await university_appointment_tools.change_university_appointment.ainvoke(
            {
                "vet_name": "Target Vet",
                "appointment_date": new_local.date().isoformat(),
                "appointment_time": new_local.strftime("%H:%M"),
                "original_appointment_id": original.id,
                "original_appointment_date": old_local.date().isoformat(),
                "original_appointment_time": old_local.strftime("%H:%M"),
            }
        )
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert result["status"] == "success"
    assert result["old_appointment_id"] == original.id
    assert result["new_appointment_id"] != original.id

    old_appt = await db_session.scalar(select(Appointment).where(Appointment.id == original.id))
    other_appt = await db_session.scalar(
        select(Appointment).where(Appointment.id == other_appointment.id)
    )
    new_appt = await db_session.scalar(
        select(Appointment).where(Appointment.id == result["new_appointment_id"])
    )
    refreshed_other_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == other_slot.id)
    )
    refreshed_old_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == old_slot.id)
    )
    refreshed_new_slot = await db_session.scalar(
        select(VetAvailabilitySlot).where(VetAvailabilitySlot.id == new_slot.id)
    )

    assert old_appt.status == "cancelled_by_patient"
    assert old_appt.cancelled_by == patient_user.id
    assert other_appt.status == "scheduled"
    assert refreshed_other_slot.status == "booked"
    assert refreshed_old_slot.status == "available"
    assert refreshed_new_slot.status == "booked"
    assert new_appt.status == "scheduled"
    assert new_appt.service_name == "Kontrol"
    assert new_appt.vet_id == target_vet.id
    assert new_appt.slot_id == new_slot.id


def test_university_sms_templates_use_turkish_diacritics():
    assert "onaylandı" in booking_confirmation_sms(vet_name="Dr. Test")
    assert "tarafından" in vet_cancellation_with_rebooking_sms(rebooking_url="https://example.com")
    assert "için" in vet_cancellation_with_rebooking_sms(rebooking_url="https://example.com")
    assert "planlandı" in rebooking_confirmation_sms()
    assert "iptal etti" in patient_cancellation_to_vet_sms()
