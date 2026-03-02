from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from api.routers import university_appointments, university_slots, university_vets
from schemas import (
    BookingResponse,
    RebookRequest,
    RebookResponse,
    SlotBulkCreateRequest,
    SlotCreateRequest,
    SlotListResponse,
    SlotResponse,
    UniversityBookingRequest,
    VetCancelRequest,
    VetCancelResponse,
    VetListResponse,
    VetResponse,
)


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
    )
    assert resp.appointment_id == 456
    assert resp.sms_sent is True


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


def test_university_vets_router_has_list_endpoint():
    routes = {(route.path, tuple(route.methods or [])) for route in university_vets.router.routes}
    assert ("/api/v1/university/vets", ("GET",)) in routes


def test_university_slots_router_has_expected_endpoints():
    routes = {(route.path, tuple(sorted(route.methods or []))) for route in university_slots.router.routes}
    assert ("/api/v1/university/slots/{vet_id}", ("GET",)) in routes
    assert ("/api/v1/university/slots/{vet_id}", ("POST",)) in routes


def test_university_appointments_router_has_expected_endpoints():
    routes = {
        (route.path, tuple(sorted(route.methods or [])))
        for route in university_appointments.router.routes
    }
    assert ("/api/v1/university/appointments", ("POST",)) in routes
    assert ("/api/v1/university/appointments/cancel/{appointment_id}", ("POST",)) in routes
    assert ("/api/v1/university/appointments/rebook", ("POST",)) in routes


def test_university_router_stub_type_annotations_are_present():
    # Vets router
    assert university_vets.list_university_vets.__annotations__["return"] is VetListResponse

    # Slots router
    assert university_slots.list_university_slots.__annotations__["vet_id"] is UUID
    assert university_slots.list_university_slots.__annotations__["return"] is SlotListResponse
    assert university_slots.create_university_slots.__annotations__["vet_id"] is UUID
    assert university_slots.create_university_slots.__annotations__["payload"] is SlotBulkCreateRequest
    assert university_slots.create_university_slots.__annotations__["return"] is SlotListResponse

    # Appointments router
    assert (
        university_appointments.create_university_booking.__annotations__["payload"]
        is UniversityBookingRequest
    )
    assert university_appointments.create_university_booking.__annotations__["return"] is BookingResponse
    assert university_appointments.cancel_university_appointment.__annotations__["appointment_id"] is int
    assert university_appointments.cancel_university_appointment.__annotations__["payload"] is VetCancelRequest
    assert university_appointments.cancel_university_appointment.__annotations__["return"] is VetCancelResponse
    assert university_appointments.rebook_university_appointment.__annotations__["payload"] is RebookRequest
    assert university_appointments.rebook_university_appointment.__annotations__["return"] is RebookResponse
