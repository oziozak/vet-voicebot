from fastapi import APIRouter


router = APIRouter(prefix="/api/v1/university/vets", tags=["University Vets"])


@router.get("", summary="List university vets")
async def list_university_vets():
    raise NotImplementedError
