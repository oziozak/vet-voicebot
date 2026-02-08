import datetime

import pytest
from sqlalchemy import select

from database import (
    Appointment,
    Clinic,
    ClinicServicePrice,
    Service,
    User,
    find_clinic_by_phone_number,
    get_service_price_flat,
)
from schemas import default_clinic_ctx


@pytest.mark.asyncio
async def test_find_clinic_by_phone_number_filters_inactive(db_session):
    inactive_phone = "+900000000001"
    active_phone = "+900000000002"
    inactive = Clinic(
        slug="inactive-clinic",
        name="Inactive Clinic",
        google_calendar_id="inactive@example.com",
        phone_number=inactive_phone,
        timezone="UTC",
        is_active=False,
    )
    active = Clinic(
        slug="active-clinic",
        name="Active Clinic",
        google_calendar_id="active@example.com",
        phone_number=active_phone,
        timezone="UTC",
        is_active=True,
    )
    db_session.add_all([inactive, active])
    await db_session.commit()
    await db_session.refresh(active)
    active_id = active.id

    not_found = await find_clinic_by_phone_number(db_session, inactive_phone)
    found = await find_clinic_by_phone_number(db_session, active_phone)

    assert not_found is None
    assert found is not None
    assert found.id == active_id


@pytest.mark.asyncio
async def test_get_service_price_flat_returns_clinic_flat_price(db_session):
    clinic = Clinic(
        slug="beauty-clinic",
        name="Beauty Clinic",
        google_calendar_id="beauty@example.com",
        phone_number="+900000000003",
        timezone="UTC",
    )
    service = Service(service_name="Saç Kesimi")
    db_session.add_all([clinic, service])
    await db_session.commit()
    await db_session.refresh(clinic)
    await db_session.refresh(service)
    clinic_id = clinic.id
    service_id = service.id

    db_session.add(
        ClinicServicePrice(
            clinic_id=clinic_id,
            service_id=service_id,
            price="750 TL",
        )
    )
    await db_session.commit()

    price = await get_service_price_flat(db_session, clinic_id, "Saç Kesimi")

    assert price == "750 TL"


@pytest.mark.asyncio
async def test_appointment_allows_null_pet_id(db_session):
    clinic = Clinic(
        slug="nullable-pet-clinic",
        name="Nullable Pet Clinic",
        google_calendar_id="nullable@example.com",
        phone_number="+900000000004",
        timezone="UTC",
    )
    db_session.add(clinic)
    await db_session.commit()
    await db_session.refresh(clinic)
    clinic_id = clinic.id

    user = User(
        email="appt-owner@example.com",
        clinic_id=clinic_id,
        role="customer",
        is_active=True,
        is_superuser=False,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    user_id = user.id

    start = datetime.datetime(2026, 2, 10, 10, 0, 0)
    appointment = Appointment(
        clinic_id=clinic_id,
        user_id=user_id,
        pet_id=None,
        service_name="Grooming",
        start_time=start,
        end_time=start + datetime.timedelta(minutes=30),
    )
    db_session.add(appointment)
    await db_session.commit()
    await db_session.refresh(appointment)
    appointment_id = appointment.id

    stored = await db_session.scalar(select(Appointment).where(Appointment.id == appointment_id))
    assert stored is not None
    assert stored.pet_id is None


@pytest.mark.asyncio
async def test_business_type_defaults_to_vet_and_can_be_overridden(db_session):
    default_clinic = Clinic(
        slug="default-business-type",
        name="Default Business Type",
        google_calendar_id="default-bt@example.com",
        phone_number="+900000000005",
        timezone="UTC",
    )
    beauty_clinic = Clinic(
        slug="beauty-business-type",
        name="Beauty Business Type",
        google_calendar_id="beauty-bt@example.com",
        phone_number="+900000000006",
        timezone="UTC",
        business_type="beauty",
    )
    db_session.add_all([default_clinic, beauty_clinic])
    await db_session.commit()
    await db_session.refresh(default_clinic)
    await db_session.refresh(beauty_clinic)

    assert default_clinic.business_type == "vet"
    assert beauty_clinic.business_type == "beauty"
    assert default_clinic_ctx().business_type == "vet"
