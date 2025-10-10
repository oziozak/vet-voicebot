# auth.py
import uuid
from typing import Optional, AsyncGenerator, Dict, Any
import logging
from fastapi.responses import Response, RedirectResponse
from fastapi import Depends, Request, status
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin
from fastapi_users.authentication import (
    AuthenticationBackend,
    CookieTransport,
    JWTStrategy,
)
from fastapi_users.db import SQLAlchemyUserDatabase
from httpx_oauth.clients.google import GoogleOAuth2

from database import User, get_user_db
from schemas import UserCreate
from settings import settings

logger = logging.getLogger(__name__)

# --- 1. Parolalar ve Token'lar için Gizli Anahtarlar ---
SECRET = settings.SECRET

# --- 2. Kullanıcıları Yönetmek için UserManager Class'ı ---
class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def on_after_register(self, user: User, request: Optional[Request] = None):
        logger.info(f"User {user.id} has registered.")

    async def oauth_callback(
        self,
        oauth_name: str,
        access_token: str,
        account_id: str,
        account_email: str,
        expires_at: Optional[int] = None,
        refresh_token: Optional[str] = None,
        request: Optional[Request] = None,
        *,
        associate_by_email: bool = True, # E-posta ile eşleştirmeyi aktif et
        is_verified_by_default: bool = True,
    ) -> User:
        user = await self.user_db.get_by_oauth_account(oauth_name, account_id)
        if user is not None:
            return user  # Kullanıcı zaten bu OAuth hesabıyla ilişkili

        if associate_by_email:
            user = await self.user_db.get_by_email(account_email)
            if user is not None:
                # E-posta ile kullanıcı bulundu, OAuth hesabını ona bağla
                return await self.user_db.add_oauth_account(user, {
                    "oauth_name": oauth_name, "access_token": access_token,
                    "account_id": account_id, "account_email": account_email,
                    "expires_at": expires_at, "refresh_token": refresh_token,
                })

        # Yeni kullanıcı oluştur
        password = self.password_helper.generate()
        user_dict = {"email": account_email, "password": password, "is_verified": is_verified_by_default}
        created_user = await self.create(UserCreate(**user_dict), safe=True)

        return await self.user_db.add_oauth_account(created_user, {
            "oauth_name": oauth_name, "access_token": access_token,
            "account_id": account_id, "account_email": account_email,
            "expires_at": expires_at, "refresh_token": refresh_token,
        })

async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)

# --- 3. Kimlik Doğrulama Backend'i ---
cookie_transport = CookieTransport(cookie_name="vetiapp", cookie_max_age=3600)

def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)

auth_backend = AuthenticationBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

# --- 4. FastAPIUsers Nesnesi ---
# Bu nesne, tüm kimlik doğrulama mantığını bir araya getirir.
fastapi_users = FastAPIUsers[User, uuid.UUID](
    get_user_manager,
    [auth_backend],
)

# --- 5. Google OAuth İstemcisi ---
google_oauth_client = GoogleOAuth2(
    settings.GOOGLE_CLIENT_ID,
    settings.GOOGLE_CLIENT_SECRET
)