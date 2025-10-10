from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from settings import settings
from auth import fastapi_users, google_oauth_client, custom_auth_backend
from schemas import UserRead, UserUpdate
from database import User
from api.dependencies import get_current_personel_user
import os

router = APIRouter(tags=["Auth & Users"])
EXTERNAL_URL = os.getenv("EXTERNAL_URL", "http://127.0.0.1:8000")
templates = Jinja2Templates(directory="templates")

# FastAPI Users'ın hazır router'larını dahil et
router.include_router(
    fastapi_users.get_auth_router(custom_auth_backend), prefix="/auth/jwt", tags=["auth"]
)

router.include_router(
    fastapi_users.get_oauth_router(
        google_oauth_client,
        custom_auth_backend,      # kendi backend’in
        settings.SECRET,
        redirect_url=f"{settings.EXTERNAL_URL}/auth/google/callback",  # SABİTLE
    ),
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


@router.get("/auth/google/login", name="auth:google.login")
async def google_login_redirect():
    """
    Kullanıcıyı doğrudan Google'ın yetkilendirme sayfasına yönlendirir.
    """
    # Bu URL, Google Cloud Console'a girdiğimiz callback URL ile aynı olmalı
    redirect_uri = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"

    # httpx-oauth kütüphanesini kullanarak Google'ın yetkilendirme linkini oluştur
    authorization_url = await google_oauth_client.get_authorization_url(
        redirect_uri=redirect_uri,
        scope=["email", "profile"],  # Kullanıcıdan hangi bilgileri istediğimiz
    )

    # Kullanıcının tarayıcısını bu linke yönlendir
    return RedirectResponse(authorization_url)
