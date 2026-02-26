from fastapi import APIRouter


router = APIRouter(prefix="/api/v1/university/slots", tags=["University Slots"])


@router.get("/{vet_id}", summary="List slots for a vet")
async def list_university_slots(vet_id: str):
    raise NotImplementedError


@router.post("/{vet_id}", summary="Create slots for a vet")
async def create_university_slots(vet_id: str):
    raise NotImplementedError
