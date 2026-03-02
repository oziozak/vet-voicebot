from fastapi import APIRouter

from schemas import VetListResponse


router = APIRouter(prefix="/api/v1/university/vets", tags=["University Vets"])


@router.get("", summary="List university vets", response_model=VetListResponse)
async def list_university_vets() -> VetListResponse:
    raise NotImplementedError
