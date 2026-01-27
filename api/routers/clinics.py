from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_async_session
from services.appointment_service import fetch_available_slots
from api.dependencies import get_clinic_ctx_from_request
from validators import ClinicSlugPath, DateQuery

router = APIRouter(prefix="/api/v1", tags=["Klinik API"])

@router.get("/{clinic_slug}/slots", summary="Belirli bir gün için müsait slotları listeler")
async def list_available_slots(
    request: Request, 
    clinic_slug: ClinicSlugPath,
    day: DateQuery,
    db: AsyncSession = Depends(get_async_session)
):
    """
    List available appointment slots for a specific day.
    
    Parameters:
    - clinic_slug: Clinic identifier (lowercase alphanumeric with hyphens)
    - day: Date in YYYY-MM-DD format
    """
    clinic = await get_clinic_ctx_from_request(request, db=db)
    slots = await fetch_available_slots(clinic, day)
    return {"clinic_id": clinic.id, "day": day, "available_slots": slots}