# api/routers/router_auth.py (TEMİZLENMİŞ VE DOĞRU VERSİYON)
import jwt
from datetime import datetime, timedelta
from fastapi_users.router.oauth import STATE_TOKEN_AUDIENCE
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from settings import settings
# Doğru backend'leri ve şemaları import ediyoruz
from auth import bearer_auth_backend, custom_redirect_backend, fastapi_users, get_user_manager, google_oauth_client
from fastapi_users import exceptions as fastapi_users_exceptions
from database import User, get_async_session
from schemas import ClinicCtx, RegisterUserCreate, UserRead, UserUpdate
from api.dependencies import get_current_personel_user, get_clinic_ctx_from_request, verify_clinic_access, get_current_superadmin_user
from validators import ClinicSlugPath

router = APIRouter()

# --- STANDART ROUTER'LAR ---
# Bu kısım doğru, değişiklik yok.
router.include_router(
    fastapi_users.get_auth_router(fastapi_users.authenticator.backends[0]), prefix="/auth/jwt", tags=["auth"]
)
router.include_router(
    fastapi_users.get_auth_router(bearer_auth_backend), prefix="/auth/bearer", tags=["auth"]
)
router.include_router(
    fastapi_users.get_reset_password_router(), prefix="/auth", tags=["auth"]
)
router.include_router(
    fastapi_users.get_verify_router(UserRead), prefix="/auth", tags=["auth"]
)
router.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/users", tags=["users"]
)


@router.post("/auth/register", response_model=UserRead, status_code=status.HTTP_201_CREATED, tags=["auth"])
async def register_user(
    request: Request,
    user_create: RegisterUserCreate,
    user_manager=Depends(get_user_manager),
):
    try:
        return await user_manager.create(user_create.to_user_create(), safe=True, request=request)
    except fastapi_users_exceptions.UserAlreadyExists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="REGISTER_USER_ALREADY_EXISTS",
        ) from None
    except fastapi_users_exceptions.InvalidPasswordException as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "REGISTER_INVALID_PASSWORD",
                "reason": exc.reason,
            },
        ) from exc

# --- GOOGLE GİRİŞ YÖNLENDİRME ENDPOINT'İ (TEK VE DOĞRU FONKSİYON) ---
# Diğer fonksiyonu sildik ve sadece bu kaldı.
@router.get("/auth/google/login", name="auth:google.login")
async def google_login():
    """
    Kullanıcıyı, 'state' güvenlik token'ını manuel ve doğru bir şekilde oluşturarak
    Google'ın yetkilendirme sayfasına yönlendirir.
    """
    backend = fastapi_users.authenticator.backends[0]

    # 1. 'State' token'ının içeriğini (payload) hazırlıyoruz.
    #    Bu token'ın bir kullanıcı ID'si içermediğine dikkat edin.
    payload = {
        "aud": STATE_TOKEN_AUDIENCE,
        "exp": datetime.utcnow() + timedelta(minutes=5)  # Token 5 dakika geçerli olsun
    }

    # 2. Standart JWT kütüphanesini kullanarak token'ı imzalıyoruz.
    state_token = jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm="HS256"
    )

    # 3. Google'a yönlendireceğimiz URL'yi oluşturuyoruz.
    authorization_url = await google_oauth_client.get_authorization_url(
        redirect_uri=f"{settings.PUBLIC_BASE_URL}/auth/google/callback",
        state=state_token,
        scope=["email", "profile"],
    )

    # 4. Yanıtı hazırlayıp 'state' token'ını çerez olarak ekliyoruz.
    response = RedirectResponse(authorization_url)
    cookie_name = f"fastapi-users-oauth-jwt"
    response.set_cookie(
        cookie_name,
        state_token,
        max_age=300,  # 5 dakika
        httponly=True,
        samesite="lax",
    )
    return response

# --- GOOGLE OAUTH CALLBACK ROUTER'I ---
# Custom backend kullanarak OAuth callback'i override ediyoruz
router.include_router(
    fastapi_users.get_oauth_router(
        google_oauth_client,
        custom_redirect_backend,  # 👈 Custom backend'i kullan
        settings.SECRET_KEY,
    ),
    prefix="/auth/google",
    tags=["auth"],
)

# --- SAYFA ENDPOINT'LERİ ---
# Bu kısım da doğru, değişiklik yok.
templates = Jinja2Templates(directory="templates")

@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def root(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@router.get("/clinic/{clinic_slug}/dashboard", response_class=HTMLResponse)
async def get_dashboard(
        clinic_slug: ClinicSlugPath,
        request: Request,
        user: User = Depends(get_current_personel_user),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request),
        db: AsyncSession = Depends(get_async_session)
):
    # Erişim kontrolü
    verify_clinic_access(user, int(clinic.id))

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "user": user,
        "clinic_slug": clinic_slug
    })


@router.get("/superadmin", response_class=HTMLResponse, tags=["Pages"])  # Protected page
async def superadmin_page(request: Request, user: User = Depends(get_current_superadmin_user)):
    return templates.TemplateResponse("superadmin.html", {"request": request, "user": user})


@router.get("/clinic/{clinic_slug}/services", response_class=HTMLResponse)
async def get_services_page(
        clinic_slug: ClinicSlugPath,
        request: Request,
        user: User = Depends(get_current_personel_user),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request),
        db: AsyncSession = Depends(get_async_session)
):
    # Erişim kontrolü
    verify_clinic_access(user, int(clinic.id))

    return templates.TemplateResponse("services.html", {
        "request": request,
        "user": user,
        "clinic_slug": clinic_slug
    })


@router.get("/clinic/{clinic_slug}/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(
        clinic_slug: ClinicSlugPath,
        request: Request,
        user: User = Depends(get_current_personel_user),
        clinic: ClinicCtx = Depends(get_clinic_ctx_from_request),
        db: AsyncSession = Depends(get_async_session)
):
    # Erişim kontrolü
    verify_clinic_access(user, int(clinic.id))

    return templates.TemplateResponse("appointment.html", {
        "request": request,
        "user": user,
        "clinic_slug": clinic_slug
    })
