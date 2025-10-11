# api/routers/router_auth.py (ORİJİNAL HALİ)

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from settings import settings
from auth import fastapi_users, google_oauth_client, custom_auth_backend
from schemas import UserRead, UserUpdate
from database import User
from api.dependencies import get_current_personel_user

router = APIRouter(tags=["Auth & Users"])
templates = Jinja2Templates(directory="templates")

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
    return templates.TemplateResponse("services.html", {"request": request, "user": user})

@router.get("/add-appointment", response_class=HTMLResponse)
async def get_add_appointment_page(request: Request, user: User = Depends(get_current_personel_user)):
    return templates.TemplateResponse("appointment.html", {"request": request, "user": user})

@router.get("/auth/google/login",response_class=HTMLResponse, name="auth:google.login")
async def google_login_redirect():
    #redirect_uri = f"{settings.PUBLIC_BASE_URL}/auth/google/callback"
    #authorization_url = await google_oauth_client.get_authorization_url(
        #redirect_uri=redirect_uri,
        #scope=["email", "profile"],
    #)
    #return RedirectResponse(authorization_url)

    html = """
        <!doctype html>
        <html><head><meta charset="utf-8"><title>Google ile giriş</title></head>
        <body>
          <p>Google'a yönlendiriliyor…</p>
          <script>
            fetch('/auth/google/authorize', { credentials: 'include' })
              .then(r => r.json())
              .then(d => { window.location.href = d.authorization_url; })
              .catch(e => { console.error(e); window.location.href = '/login?error=oauth'; });
          </script>
        </body></html>
        """
    return HTMLResponse(html)
