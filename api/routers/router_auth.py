# api/routers/router_auth.py (SON VE DOĞRU HALİ)

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from settings import settings
from auth import auth_backend, fastapi_users, google_oauth_client
from database import User
# DİKKAT: UserRead ve UserUpdate şemalarını tekrar import ediyoruz
from schemas import UserRead, UserUpdate

router = APIRouter()

# FastAPI Users'ın hazır router'larını dahil et
router.include_router(
    fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"]
)
router.include_router(
    fastapi_users.get_oauth_router(google_oauth_client, auth_backend, settings.SECRET),
    prefix="/auth/google",
    tags=["auth"],
)
router.include_router(
    # DİKKAT: Burada artık schemas.py'dan import ettiğimiz UserRead ve UserUpdate'i kullanıyoruz
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

# === GOOGLE GİRİŞİ İÇİN YÖNLENDİRME LİNKİ ===
@router.get("/auth/google/login")
async def google_login_redirect():
    redirect_uri = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"
    authorization_url = await google_oauth_client.get_authorization_url(
        redirect_uri=redirect_uri,
        scope=["email", "profile"],
    )
    return RedirectResponse(authorization_url)

# === KORUMALI SAYFALAR ===
templates = Jinja2Templates(directory="templates")

@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(fastapi_users.current_user(active=True))):
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})

@router.get("/services", response_class=HTMLResponse)
async def get_services_page(request: Request, user: User = Depends(fastapi_users.current_user(active=True))):
    return templates.TemplateResponse("services.html", {"request": request, "user": user})

@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(fastapi_users.current_user(active=True))):
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})

# Not: Önceki versiyondaki /login endpoint'i ana sayfada olduğu için kaldırıldı.
# Ana sayfa linki main.py'de tanımlı.