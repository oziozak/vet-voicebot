# api/routers/router_auth.py

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from settings import settings
# DİKKAT: 'custom_auth_backend' yerine 'auth_backend' import ediyoruz
from auth import fastapi_users, google_oauth_client, auth_backend
from schemas import UserRead, UserUpdate
from database import User
from api.dependencies import get_current_personel_user

router = APIRouter(tags=["Auth & Users"])
templates = Jinja2Templates(directory="templates")

# FastAPI Users'ın hazır router'larını dahil et
router.include_router(
    # 'custom_auth_backend' yerine 'auth_backend' kullanıyoruz
    fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"]
)

router.include_router(
    # 'custom_auth_backend' yerine 'auth_backend' kullanıyoruz
    fastapi_users.get_oauth_router(google_oauth_client, auth_backend, settings.SECRET),
    prefix="/auth/google",
    tags=["auth"],
)

router.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

# === YÖNLENDİRME İÇİN GİRİŞ SAYFASI ===
@router.get("/login", response_class=HTMLResponse, name="auth:login")
async def login(request: Request):
    """Kullanıcıya giriş seçeneklerini sunan basit HTML sayfası."""
    return templates.TemplateResponse("login.html", {"request": request})

# === BAŞARILI GİRİŞ SONRASI YÖNLENDİRME ===
@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(fastapi_users.current_user(active=True))):
    """
    Kullanıcı giriş yaptıktan sonra bu sayfaya yönlendirilir.
    current_user dependency'si sayesinde bu sayfa korunur.
    """
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})


# === GOOGLE GİRİŞİ İÇİN YÖNLENDİRME LİNKİ ===
@router.get("/auth/google/login", name="auth:google.login")
async def google_login_redirect():
    """
    Kullanıcıyı doğrudan Google'ın yetkilendirme sayfasına yönlendirir.
    """
    redirect_uri = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"
    authorization_url = await google_oauth_client.get_authorization_url(
        redirect_uri=redirect_uri,
        scope=["email", "profile"],
    )
    return RedirectResponse(authorization_url)

# --- Korunmuş Diğer Sayfalar ---
@router.get("/services", response_class=HTMLResponse)
async def get_services_page(request: Request, user: User = Depends(fastapi_users.current_user(active=True))):
    return templates.TemplateResponse("services.html", {"request": request, "user": user})

@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(fastapi_users.current_user(active=True))):
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})