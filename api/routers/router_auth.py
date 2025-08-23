from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
import asyncio
from settings import settings
from auth import auth_backend, fastapi_users, google_oauth_client, custom_auth_backend
from schemas import UserRead, UserUpdate
from database import User, Clinic, get_async_session
from api.dependencies import get_current_personel_user
from services.appointment_service import find_future_events
from schemas import ClinicCtx

router = APIRouter(tags=["Auth & Users"])
templates = Jinja2Templates(directory="templates")

# FastAPI Users'ın hazır router'larını dahil et
router.include_router(
    fastapi_users.get_auth_router(custom_auth_backend), prefix="/auth/jwt", tags=["auth"]
)

router.include_router(
    fastapi_users.get_oauth_router(google_oauth_client, custom_auth_backend, settings.SECRET),
    prefix="/auth/google",
    tags=["auth"],
)

router.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})

@router.get("/api/v1/appointments", response_class=JSONResponse, dependencies=[Depends(get_current_personel_user)])
async def list_all_future_appointments(
    user: User = Depends(get_current_personel_user),
    db: AsyncSession = Depends(get_async_session)
):
    """Yönetim paneli için, sisteme kayıtlı TÜM kliniklerin gelecek randevularını listeler."""

    # 1. Veritabanından tüm klinikleri çek
    result = await db.execute(select(Clinic))
    all_clinics = result.scalars().all()

    all_events = []

    # 2. Her bir klinik için randevuları asenkron olarak çek
    tasks = []
    for clinic_model in all_clinics:
        # Her klinik için bir ClinicCtx objesi oluştur
        clinic_ctx = ClinicCtx(
            id=str(clinic_model.id),
            calendar_id=clinic_model.google_calendar_id,
            timezone=clinic_model.timezone,
            working_hours_start=clinic_model.working_hours_start.hour,
            working_hours_end=clinic_model.working_hours_end.hour,
            slot_minutes=clinic_model.appointment_duration_minutes,
        )
        # Fonksiyonu doğru parametrelerle çağıran bir coroutine oluştur ve listeye ekle
        tasks.append(find_future_events(clinic=clinic_ctx))

    # 3. Tüm görevleri paralel olarak çalıştır ve sonuçları topla
    results_from_all_clinics = await asyncio.gather(*tasks)

    # Gelen listeleri tek bir listeye düzleştir (flatten)
    for event_list in results_from_all_clinics:
        all_events.extend(event_list)

    # Sonuçları başlangıç saatine göre sırala
    all_events.sort(key=lambda x: x.get('start', {}).get('dateTime', ''))

    return {"appointments": all_events}