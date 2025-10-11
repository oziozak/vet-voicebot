# DOSYA: api/routers/router_auth.py (GÜNCELLENMİŞ HALİ)

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from settings import settings
from auth import custom_auth_backend, fastapi_users, google_oauth_client
from database import User
# --- BU SATIRI EKLEYİN ---
from schemas import UserRead, UserUpdate, UserCreate # UserCreate'i import ediyoruz
# --- EKLEME BİTTİ ---
from api.dependencies import get_current_personel_user

router = APIRouter()

GOOGLE_REDIRECT_URL = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"

# --- BU ROUTER'LARI EKLEYİN ---
# Kullanıcıların e-posta/şifre ile YENİ HESAP OLUŞTURMASINI sağlar
router.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/auth",
    tags=["auth"],
)

# Kullanıcıların şifrelerini sıfırlamasını sağlar
router.include_router(
    fastapi_users.get_reset_password_router(),
    prefix="/auth",
    tags=["auth"],
)
# --- EKLEME BİTTİ ---

# Bu router zaten vardı, e-posta/şifre ile GİRİŞ YAPMAYI sağlar
router.include_router(
    fastapi_users.get_auth_router(custom_auth_backend), prefix="/auth/jwt", tags=["auth"]
)

# Google OAuth router'ı şimdilik yerinde kalabilir, bir zararı yok
router.include_router(
    fastapi_users.get_oauth_router(
        google_oauth_client,
        custom_auth_backend,
        settings.SECRET,
        redirect_url=GOOGLE_REDIRECT_URL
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

# --- KULLANICILARI GİRİŞ SAYFASINA YÖNLENDİRELİM ---
# Anasayfaya gelen kullanıcıyı doğrudan login sayfasına yönlendireceğiz
@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def root(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

# Mevcut dashboard ve diğer sayfa endpointleriniz aynı kalacak...
@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})

@router.get("/services", response_class=HTMLResponse)
async def get_services_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("services.html", {"request": request, "user": user})

@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})