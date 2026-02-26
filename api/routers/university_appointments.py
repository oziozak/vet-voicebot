from fastapi import APIRouter


router = APIRouter(
    prefix="/api/v1/university/appointments",
    tags=["University Appointments"],
)


@router.post("", summary="Create university booking")
async def create_university_booking():
    raise NotImplementedError


@router.post("/cancel/{appointment_id}", summary="Vet cancels appointment")
async def cancel_university_appointment(appointment_id: int):
    raise NotImplementedError


@router.post("/rebook", summary="Rebook from SMS token")
async def rebook_university_appointment():
    raise NotImplementedError
