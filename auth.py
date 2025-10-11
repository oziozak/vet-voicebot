# auth.py (SON VE UYUMLU HALİ)

import uuid
from typing import Optional, AsyncGenerator

from fastapi import Depends, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin
from fastapi_users.authentication import (
    AuthenticationBackend,
    CookieTransport,
    JWTStrategy,
)
from fastapi_users.db import SQLAlchemyUserDatabase
from httpx_oauth.clients.google import GoogleOAuth2

from database import User, get_user_db
from settings import settings
import logging

logger = logging.getLogger(__name__)
SECRET = settings.SECRET

class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def on_after_register(self, user: User, request: Optional[Request] = None):
        logger.info(f"User {user.id} has registered.")

async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)

cookie_transport = CookieTransport(cookie_name="vetiapp", cookie_max_age=3600)

def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)

# GİRİŞ SONRASI YÖNLENDİRME İÇİN CUSTOM BACKEND'İ GERİ GETİRİYORUZ
class CustomAuthBackend(AuthenticationBackend):
    async def login(self, strategy, user: User) -> Response:
        # Önce standart login işlemini yap
        response = await super().login(strategy, user)
        # Sonra kullanıcıyı dashboard'a yönlendir
        response.status_code = status.HTTP_302_FOUND
        response.headers["Location"] = "/dashboard"
        return response

custom_auth_backend = CustomAuthBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [custom_auth_backend])

google_oauth_client = GoogleOAuth2(
    settings.GOOGLE_CLIENT_ID,
    settings.GOOGLE_CLIENT_SECRET,
)