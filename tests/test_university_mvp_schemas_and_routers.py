import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from api.routers import university_appointments, university_slots, university_vets
from database import Appointment, Clinic, RebookingToken, User
from schemas import (
    BookingResponse,
    CancelByPatientResponse,
    RebookRequest,
    RebookResponse,
    RebookValidateResponse,
    SlotBulkCreateRequest,
    SlotCreateRequest,
    SlotDeleteResponse,
    SlotListResponse,
    SlotResponse,
    UniversityBookingRequest,
    UniversityCancelByPatientRequest,
    VetCancelRequest,
    VetCancelResponse,
    VetCreateRequest,
    VetDetailResponse,
    VetListResponse,
    VetResponse,
    VetSelfUpdateRequest,
    VetUpdateRequest,
)
from services.token_utils import sign_rebooking_token


async def _create_clinic(db_session, *, business_type: str) -> Clinic:
    clinic = Clinic(
        slug=f"clinic-{uuid4().hex[:8]}",
        name=f"Clinic {uuid4().hex[:8]}",
        google_calendar_id=f"{uuid4().hex[:8]}@group.calendar.google.com",
        phone_number=f"+90555{uuid4().int % 10_000_000:07d}",
        timezone="Europe/Istanbul",
        working_hours_start=datetime.time(9, 0),
        working_hours_end=datetime.time(18, 0),
        appointment_duration_minutes=30,
        is_active=True,
        business_type=business_type,
    )
    db_session.add(clinic)
    await db_session.commit()
    return clinic


def test_vet_list_response_accepts_vet_items():
    vet = VetResponse(
        id=uuid4(),
        full_name="Dr. Test Vet",
        title="Prof. Dr.",
        specialty="Internal Medicine",
        bio=None,
        photo_url=None,
        is_active=True,
    )

    payload = VetListResponse(vets=[vet])

    assert len(payload.vets) == 1
    assert payload.vets[0].full_name == "Dr. Test Vet"


def test_slot_bulk_create_request_allows_up_to_50_items():
    slot = {
        "start_at": "2026-03-01T09:00:00+03:00",
        "end_at": "2026-03-01T09:30:00+03:00",
    }

    payload = SlotBulkCreateRequest(slots=[slot for _ in range(50)])

    assert len(payload.slots) == 50
    assert isinstance(payload.slots[0], SlotCreateRequest)


def test_slot_bulk_create_request_rejects_more_than_50_items():
    slot = {
        "start_at": "2026-03-01T09:00:00+03:00",
        "end_at": "2026-03-01T09:30:00+03:00",
    }

    with pytest.raises(ValidationError):
        SlotBulkCreateRequest(slots=[slot for _ in range(51)])


def test_university_booking_request_validates_required_fields():
    req = UniversityBookingRequest(
        vet_id=uuid4(),
        slot_id=uuid4(),
        owner_name="Owner Name",
        owner_phone="+905551112233",
    )

    assert req.owner_email is None
    assert req.pet_name is None


def test_rebook_request_requires_token_and_ids():
    req = RebookRequest(token="signed-token", vet_id=uuid4(), slot_id=uuid4())
    assert req.token == "signed-token"


def test_slot_response_and_slot_list_response_accept_items():
    slot = SlotResponse(
        id=uuid4(),
        vet_id=uuid4(),
        start_at="2026-03-01T09:00:00+03:00",
        end_at="2026-03-01T09:30:00+03:00",
        status="available",
    )
    payload = SlotListResponse(slots=[slot])

    assert len(payload.slots) == 1
    assert payload.slots[0].status == "available"


def test_vet_cancel_request_defaults_reason_to_none():
    req = VetCancelRequest()
    assert req.reason is None


def test_vet_cancel_response_accepts_fields():
    resp = VetCancelResponse(
        appointment_id=456,
        rebooking_url="https://university.example/rebook?token=signed-token",
        sms_sent=True,
        sms_attempted=True,
        sms_status="queued",
    )
    assert resp.appointment_id == 456
    assert resp.sms_sent is True
    assert resp.sms_status == "queued"


def test_rebook_response_accepts_required_fields():
    resp = RebookResponse(
        new_appointment_id=789,
        vet_name="Dr. Jane",
        start_time="2026-03-02T11:00:00+03:00",
        end_time="2026-03-02T11:30:00+03:00",
    )
    assert resp.new_appointment_id == 789
    assert resp.vet_name == "Dr. Jane"


def test_booking_response_accepts_optional_calendar_link():
    resp = BookingResponse(
        appointment_id=123,
        vet_name="Dr. Jane",
        start_time="2026-03-01T09:00:00+03:00",
        end_time="2026-03-01T09:30:00+03:00",
        status="booked",
        google_calendar_link=None,
    )

    assert resp.google_calendar_link is None
    assert resp.appointment_id == 123


def test_new_university_schema_models_instantiate():
    create_req = VetCreateRequest(full_name="Dr. A")
    update_req = VetUpdateRequest(full_name="Dr. B")
    self_update_req = VetSelfUpdateRequest(photo_path="vets/dr-a.png")
    detail = VetDetailResponse(
        id=uuid4(),
        full_name="Dr. Detail",
        title=None,
        specialty=None,
        bio=None,
        photo_url=None,
        is_active=True,
        phone=None,
        email=None,
    )
    delete_resp = SlotDeleteResponse(deleted=True, slot_id=uuid4())
    cancel_req = UniversityCancelByPatientRequest(reason=None)
    cancel_resp = CancelByPatientResponse(
        appointment_id=1,
        sms_sent=True,
        sms_attempted=True,
        sms_status="queued",
    )
    validate_resp = RebookValidateResponse(
        valid=True,
        clinic_id=1,
        appointment_id=2,
        patient_user_id=uuid4(),
        preferred_vet_id=None,
        preferred_vet_name=None,
        original_start_time=None,
        original_end_time=None,
        original_service_name=None,
    )
    assert create_req.full_name == "Dr. A"
    assert update_req.full_name == "Dr. B"
    assert self_update_req.photo_path == "vets/dr-a.png"
    assert detail.full_name == "Dr. Detail"
    assert delete_resp.deleted is True
    assert cancel_req.reason is None
    assert cancel_resp.sms_sent is True
    assert cancel_resp.sms_status == "queued"
    assert validate_resp.valid is True


def test_university_slots_router_has_expected_endpoints():
    routes = {(route.path, tuple(sorted(route.methods or []))) for route in university_slots.router.routes}
    assert ("/api/v1/{clinic_slug}/university/vets/me/slots", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/me/slots", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/me/slots/bulk", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/me/slots/{slot_id}", ("DELETE",)) in routes


def test_university_appointments_router_has_expected_endpoints():
    routes = {
        (route.path, tuple(sorted(route.methods or [])))
        for route in university_appointments.router.routes
    }
    assert ("/api/v1/{clinic_slug}/university/appointments", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/appointments/{appointment_id}/cancel-by-vet", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/appointments/{appointment_id}/cancel-by-patient", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/appointments/rebook/validate", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/appointments/rebook", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/appointments/vets/me", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/appointments/me", ("GET",)) in routes


def test_university_vets_router_has_expected_endpoints():
    routes = {(route.path, tuple(sorted(route.methods or []))) for route in university_vets.router.routes}
    assert ("/api/v1/{clinic_slug}/university/vets", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/{vet_id}", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/{vet_id}/slots", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/me", ("GET",)) in routes
    assert ("/api/v1/{clinic_slug}/university/vets/me", ("PATCH",)) in routes
    assert ("/api/v1/{clinic_slug}/university/admin/vets", ("POST",)) in routes
    assert ("/api/v1/{clinic_slug}/university/admin/vets/{vet_id}", ("PATCH",)) in routes


@pytest.mark.asyncio
async def test_university_vets_reject_non_university_clinic(db_session):
    clinic = await _create_clinic(db_session, business_type="beauty")

    with pytest.raises(HTTPException) as exc_info:
        await university_vets._resolve_university_clinic(db_session, clinic.slug)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_university_slots_reject_non_university_clinic(db_session):
    clinic = await _create_clinic(db_session, business_type="vet")

    with pytest.raises(HTTPException) as exc_info:
        await university_slots._resolve_university_clinic(db_session, clinic.slug)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_university_appointments_reject_non_university_clinic(db_session):
    clinic = await _create_clinic(db_session, business_type="beauty")

    with pytest.raises(HTTPException) as exc_info:
        await university_appointments._resolve_university_clinic(db_session, clinic.slug)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_validate_rebooking_token_rejects_expired_row_with_409(db_session):
    clinic = await _create_clinic(db_session, business_type="university_vet")
    user = User(
        email=f"user-{uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    start_time = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    appointment = Appointment(
        clinic_id=clinic.id,
        user_id=user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=start_time,
        end_time=start_time + datetime.timedelta(minutes=30),
        status="cancelled_by_vet",
    )
    db_session.add(appointment)
    await db_session.flush()

    token = RebookingToken(
        jti=f"jti-{uuid4().hex}",
        clinic_id=clinic.id,
        appointment_id=appointment.id,
        patient_user_id=user.id,
        preferred_vet_id=None,
        expires_at=datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1),
    )
    db_session.add(token)
    await db_session.commit()

    signed = sign_rebooking_token(
        jti=token.jti,
        patient_user_id=str(user.id),
        clinic_id=clinic.id,
        appointment_id=appointment.id,
        expires_hours=72,
    )

    with pytest.raises(HTTPException) as exc_info:
        await university_appointments.validate_rebooking_token(clinic.slug, signed, db_session)

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "Token expired"


@pytest.mark.asyncio
async def test_validate_rebooking_token_rejects_replayed_row_with_409(db_session):
    clinic = await _create_clinic(db_session, business_type="university_vet")
    user = User(
        email=f"user-{uuid4().hex[:8]}@example.com",
        hashed_password="hashed",
        role="customer",
        clinic_id=clinic.id,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    start_time = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    appointment = Appointment(
        clinic_id=clinic.id,
        user_id=user.id,
        pet_id=None,
        service_name="Muayene",
        start_time=start_time,
        end_time=start_time + datetime.timedelta(minutes=30),
        status="cancelled_by_vet",
    )
    db_session.add(appointment)
    await db_session.flush()

    token = RebookingToken(
        jti=f"jti-{uuid4().hex}",
        clinic_id=clinic.id,
        appointment_id=appointment.id,
        patient_user_id=user.id,
        preferred_vet_id=None,
        expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1),
        used_at=datetime.datetime.now(datetime.timezone.utc),
    )
    db_session.add(token)
    await db_session.commit()

    signed = sign_rebooking_token(
        jti=token.jti,
        patient_user_id=str(user.id),
        clinic_id=clinic.id,
        appointment_id=appointment.id,
        expires_hours=72,
    )

    with pytest.raises(HTTPException) as exc_info:
        await university_appointments.validate_rebooking_token(clinic.slug, signed, db_session)

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "Token already used or replayed"
