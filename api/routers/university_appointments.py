from fastapi import APIRouter

from schemas import (
    BookingResponse,
    RebookRequest,
    RebookResponse,
    UniversityBookingRequest,
    VetCancelRequest,
    VetCancelResponse,
)


router = APIRouter(
    prefix="/api/v1/university/appointments",
    tags=["University Appointments"],
)


@router.post("", summary="Create university booking", response_model=BookingResponse)
async def create_university_booking(
    payload: UniversityBookingRequest,
) -> BookingResponse:
    raise NotImplementedError


@router.post(
    "/cancel/{appointment_id}",
    summary="Vet cancels appointment",
    response_model=VetCancelResponse,
)
async def cancel_university_appointment(
    appointment_id: int,
    payload: VetCancelRequest,
) -> VetCancelResponse:
    raise NotImplementedError


@router.post("/rebook", summary="Rebook from SMS token", response_model=RebookResponse)
async def rebook_university_appointment(
    payload: RebookRequest,
) -> RebookResponse:
    raise NotImplementedError
