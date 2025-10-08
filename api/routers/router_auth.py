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

@router.get("/services", response_class=HTMLResponse)
async def get_services_page(request: Request, user: User = Depends(get_current_personel_user)):
    """Hizmetler sayfasını render eder."""
    return templates.TemplateResponse("services.html", {"request": request, "user": user})

@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(get_current_personel_user)):
    """Randevu Ekleme sayfasını render eder."""
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})
