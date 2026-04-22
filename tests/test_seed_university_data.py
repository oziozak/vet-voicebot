import datetime
import uuid

import pytest
from sqlalchemy import select

import seed_university_data as seed_script
from database import Clinic, User, Vet, VetAvailabilitySlot


@pytest.mark.asyncio
async def test_seed_tops_up_future_slots_for_existing_vet_without_duplication(db_session, monkeypatch):
    clinic_slug = f"test-univ-{uuid.uuid4().hex[:8]}"
    vet_email = f"vet-{uuid.uuid4().hex[:8]}@example.com"
    vet_phone = f"+90555{uuid.uuid4().int % 10_000_000:07d}"
    vet_data = {
        "full_name": "Dr. Existing Vet",
        "title": "Dr.",
        "specialty": "Cerrahi",
        "bio": "Test bio",
        "email": vet_email,
        "phone": vet_phone,
    }

    monkeypatch.setattr(seed_script, "CLINIC_SLUG", clinic_slug)
    monkeypatch.setattr(seed_script, "CLINIC_NAME", "Test University Clinic")
    monkeypatch.setattr(seed_script, "CLINIC_PHONE", "+902121234567")
    monkeypatch.setattr(seed_script, "VETS", [vet_data])

    clinic = Clinic(
        slug=clinic_slug,
        name="Test University Clinic",
        phone_number="+902121234567",
        google_calendar_id=f"{uuid.uuid4().hex[:8]}@group.calendar.google.com",
        business_type="university_vet",
        timezone="Europe/Istanbul",
        working_hours_start=datetime.time(9, 0),
        working_hours_end=datetime.time(17, 0),
        appointment_duration_minutes=30,
        is_active=True,
    )
    db_session.add(clinic)
    await db_session.flush()

    user = User(
        email=vet_email,
        full_name=vet_data["full_name"],
        phone_number=vet_phone,
        role="personel",
        clinic_id=clinic.id,
        is_verified=True,
        hashed_password="hashed",
    )
    db_session.add(user)
    await db_session.flush()

    vet = Vet(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        user_id=user.id,
        full_name=vet_data["full_name"],
        title=vet_data["title"],
        specialty=vet_data["specialty"],
        bio=vet_data["bio"],
        email=vet_email,
        phone=vet_phone,
        is_active=True,
        is_public=True,
    )
    db_session.add(vet)
    await db_session.flush()

    past_start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)
    db_session.add(
        VetAvailabilitySlot(
            id=uuid.uuid4(),
            clinic_id=clinic.id,
            vet_id=vet.id,
            start_at=past_start,
            end_at=past_start + datetime.timedelta(minutes=30),
            status="available",
        )
    )
    await db_session.commit()

    await seed_script.seed(db_session)

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    result = await db_session.execute(
        select(VetAvailabilitySlot).where(
            VetAvailabilitySlot.vet_id == vet.id,
            VetAvailabilitySlot.start_at > now_utc,
        )
    )
    future_slots = result.scalars().all()
    assert future_slots

    first_future_count = len(future_slots)

    await seed_script.seed(db_session)

    result = await db_session.execute(
        select(VetAvailabilitySlot).where(
            VetAvailabilitySlot.vet_id == vet.id,
            VetAvailabilitySlot.start_at > now_utc,
        )
    )
    future_slots_after_rerun = result.scalars().all()
    assert len(future_slots_after_rerun) == first_future_count
