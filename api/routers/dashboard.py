# api/routers/dashboard.py (TAM VE DOĞRU HALİ)

import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
from pydantic import BaseModel, EmailStr
import re

from database import get_async_session, find_or_create_user, find_or_create_pet
from api.dependencies import get_current_personel_user, get_clinic_ctx_from_request  # Güncellendi
from services import appointment_service as svc
from services import google_calendar_client as calendar_client
from context import clinic_context
from schemas import ClinicCtx  # Eklendi
from utils import format_datetime_for_speech


class DashboardAppointment(BaseModel):
    id: str
    date: str
    time: str
    pet_name: str
    owner_name: str
    service: str
    vet: str = "Atanmadı"
    status: str = "Yaklaşan"


class AppointmentCreateRequest(BaseModel):
    date: str
    time: str
    pet_name: str
    owner_name: str
    owner_email: EmailStr
    service: str


logger = logging.getLogger(__name__)
router = APIRouter(
    #prefix="/api/v1",
    tags=["Dashboard"],
    dependencies=[Depends(get_current_personel_user)]
)


@router.get("/appointments", response_model=List[DashboardAppointment])
async def get_all_appointments_for_dashboard(
        db: AsyncSession = Depends(get_async_session),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request)  # <-- DEĞİŞİKLİK 1
):
    """
    Yönetim paneli için kliniğe ait gelecekteki tüm randevuları listeler.
    """
    # clinic = clinic_context.get() # <-- BU SATIRI SİLİN
    logger.info(f"Dashboard için '{clinic.id}' kliniğinin randevuları listeleniyor.")

    google_events = await svc.find_future_events(clinic=clinic)  # Fonksiyona 'clinic' objesini doğrudan veriyoruz
    formatted_appointments: List[DashboardAppointment] = []
    for event in google_events:
        summary = event.get('summary', 'İsimsiz Randevu')
        description = event.get('description', '')
        start_datetime_str = event.get('start', {}).get('dateTime')

        parts = summary.split(' - ')
        pet_name = parts[0] if len(parts) > 0 else "Bilinmiyor"
        service = parts[1] if len(parts) > 1 else "Genel"

        owner_name_match = re.search(r"Sahip: (.*?)(?:\s\(|$)", description)
        owner_name = owner_name_match.group(1) if owner_name_match else "Belirtilmemiş"

        if start_datetime_str:
            date_part, time_part = start_datetime_str.split('T')
            time_part = time_part[:5]

            appointment = DashboardAppointment(
                id=event.get('id'),
                date=date_part,
                time=time_part,
                pet_name=pet_name,
                owner_name=owner_name,
                service=service,
            )
            formatted_appointments.append(appointment)

    return formatted_appointments


@router.post("/appointments", response_model=DashboardAppointment, status_code=status.HTTP_201_CREATED)
async def create_manual_appointment(
        request_data: AppointmentCreateRequest,
        db: AsyncSession = Depends(get_async_session),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request)  # <-- DEĞİŞİKLİK 2
):
    """Dashboard'dan gelen form verisiyle manuel olarak yeni bir randevu oluşturur."""
    # clinic = clinic_context.get() # <-- BU SATIRI SİLİN
    logger.info(f"Dashboard üzerinden manuel randevu ekleniyor: {request_data.owner_name} - {request_data.pet_name}")

    try:
        user = await find_or_create_user(db, email=request_data.owner_email, name=request_data.owner_name)
        pet = await find_or_create_pet(db, user_id=user.id, pet_name=request_data.pet_name, species="")

        details = {
            "appointment_date": request_data.date,
            "appointment_time": request_data.time,
            "pet_name": request_data.pet_name,
            "service": request_data.service,
            "full_name": user.full_name,
            "owner_email": user.email
        }

        # clinic_context'i manuel olarak ayarlıyoruz çünkü arkaplan servisleri ona güveniyor olabilir.
        token = clinic_context.set(clinic)
        try:
            result = await svc.schedule_event(clinic=clinic, user_id=user.id, pet_id=pet.id, details=details)
        finally:
            clinic_context.reset(token)

        if result.get("status") == "success":
            new_event_info = result.get("details", {})
            return DashboardAppointment(
                id=result.get("event_id", "unknown"),
                date=new_event_info.get("appointment_date"),
                time=new_event_info.get("appointment_time"),
                pet_name=new_event_info.get("pet_name"),
                owner_name=new_event_info.get("full_name"),
                service=new_event_info.get("service")
            )
        elif result.get("status") == "unavailable" or result.get("status") == "suggestion":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Belirtilen saat dolu.")
        else:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                detail="Randevu oluşturulurken bir sunucu hatası oluştu.")

    except Exception as e:
        logger.error(f"Manuel randevu oluşturma hatası: {e}", exc_info=True)
        # Eğer hata HTTPException ise, onu tekrar fırlat. Değilse, genel bir 500 hatası ver.
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.delete("/appointments/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_appointment_from_dashboard(
        event_id: str,
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request)  # <-- DEĞİŞİKLİK 3
):
    """Verilen event_id'ye göre randevuyu takvimden siler."""
    # clinic = clinic_context.get() # <-- BU SATIRI SİLİN
    logger.info(f"Dashboard üzerinden '{event_id}' ID'li randevu siliniyor.")

    success = await calendar_client.delete_calendar_event(clinic=clinic, event_id=event_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{event_id} ID'li randevu bulunamadı veya silinirken bir hata oluştu."
        )
    return None