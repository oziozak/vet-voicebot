# api/routers/router_auth.py (SON VE UYUMLU HALİ)

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from settings import settings
# Doğru backend'i import ediyoruz
from auth import custom_auth_backend, fastapi_users, google_oauth_client
from database import User
from schemas import UserRead, UserUpdate
from api.dependencies import get_current_personel_user

router = APIRouter()

GOOGLE_REDIRECT_URL = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"

router.include_router(
    fastapi_users.get_auth_router(custom_auth_backend), prefix="/auth/jwt", tags=["auth"]
)
router.include_router(
    fastapi_users.get_oauth_router(
        google_oauth_client,
        custom_auth_backend, # Doğru backend'i kullanıyoruz
        settings.SECRET,
        redirect_url=GOOGLE_REDIRECT_URL # Bu kritik düzeltme kalıyor
        # after_auth parametresini buradan kaldırdık
    ),
    prefix="/auth/google",
    tags=["auth"],
)
router.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

@router.get("/auth/google/login")
async def google_login_redirect():
    authorization_url = await google_oauth_client.get_authorization_url(
        redirect_uri=GOOGLE_REDIRECT_URL,
        scope=["email", "profile"],
    )
    return RedirectResponse(authorization_url)

templates = Jinja2Templates(directory="templates")

@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})

@router.get("/services", response_class=HTMLResponse)
async def get_services_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("services.html", {"request": request, "user": user})

@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})