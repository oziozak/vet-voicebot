from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_async_session
from services.appointment_service import fetch_available_slots
from api.dependencies import get_clinic_ctx_from_request

router = APIRouter(prefix="/api/v1", tags=["Klinik API"])

@router.get("/{clinic_slug}/slots", summary="Belirli bir gün için müsait slotları listeler")
async def list_available_slots(request: Request, day: str, db: AsyncSession = Depends(get_async_session)):
    clinic = await get_clinic_ctx_from_request(request, db=db)
    slots = await fetch_available_slots(clinic, day)
    return {"clinic_id": clinic.id, "day": day, "available_slots": slots}