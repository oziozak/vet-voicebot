import uuid

from fastapi import APIRouter

from schemas import SlotBulkCreateRequest, SlotListResponse


router = APIRouter(prefix="/api/v1/university/slots", tags=["University Slots"])


@router.get("/{vet_id}", summary="List slots for a vet", response_model=SlotListResponse)
async def list_university_slots(vet_id: uuid.UUID) -> SlotListResponse:
    raise NotImplementedError


@router.post("/{vet_id}", summary="Create slots for a vet", response_model=SlotListResponse)
async def create_university_slots(
    vet_id: uuid.UUID,
    payload: SlotBulkCreateRequest,
) -> SlotListResponse:
    raise NotImplementedError
