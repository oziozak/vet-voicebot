# api/routers/router_auth.py (NİHAİ VE DOĞRU HALİ)

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from settings import settings
from auth import auth_backend, fastapi_users, google_oauth_client
from database import User
from schemas import UserRead, UserUpdate
from api.dependencies import get_current_personel_user

router = APIRouter()

# Geri dönüş URL'ini TEK bir yerde ve NET bir şekilde tanımlıyoruz.
GOOGLE_REDIRECT_URL = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"


# === GİRİŞ ve ÇIKIŞ ROUTER'LARI ===
# Giriş sonrası /dashboard'a yönlendirme mantığını buraya taşıdık.
@router.post("/auth/jwt/login")
async def login(response: Response,
                user: User = Depends(fastapi_users.authenticator.current_user(active=True, optional=True))):
    if user:
        return RedirectResponse("/dashboard", status_code=status.HTTP_302_FOUND)

    # fastapi-users'ın standart login'ini çağır ve sonra yönlendir.
    # Bu kısım normal form tabanlı giriş için.
    # Not: Gerçek login işlemini fastapi_users'ın kendi router'ı yapacak.
    # Biz sadece yönlendirme için bu endpoint'i ekliyoruz.
    # Gerçek login'i aşağıdaki auth_router yapıyor.

    # Aslında bu endpoint'e gerek yok, yönlendirmeyi callback'te yapacağız.
    # Şimdilik temiz tutalım. Standart router'lar yeterli.


# Standart router'ları dahil ediyoruz.
router.include_router(
    fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"]
)
router.include_router(
    # Kütüphaneye, token isterken de BU URL'i kullanmasını emrediyoruz.
    fastapi_users.get_oauth_router(
        google_oauth_client,
        auth_backend,
        settings.SECRET,
        redirect_url=GOOGLE_REDIRECT_URL,  # <-- EN KRİTİK DÜZELTME
        after_auth=RedirectResponse("/dashboard", status_code=status.HTTP_302_FOUND)
        # Başarılı giriş sonrası yönlendirme
    ),
    prefix="/auth/google",
    tags=["auth"],
)
router.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)


# === GOOGLE GİRİŞİ İÇİN YÖNLENDİRME LİNKİ ===
@router.get("/auth/google/login")
async def google_login_redirect():
    # Kullanıcıyı yönlendirirken de AYNI URL'i kullanıyoruz.
    authorization_url = await google_oauth_client.get_authorization_url(
        redirect_uri=GOOGLE_REDIRECT_URL,
        scope=["email", "profile"],
    )
    return RedirectResponse(authorization_url)


# === KORUMALI SAYFALAR ===
templates = Jinja2Templates(directory="templates")


# Not: Bu sayfalara erişim için artık sizin özel rol kontrolünüzü kullanıyoruz.
@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("dashboard.html", {"request": request, "user": user})


@router.get("/services", response_class=HTMLResponse)
async def get_services_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("services.html", {"request": request, "user": user})


@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})