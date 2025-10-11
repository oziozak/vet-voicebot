# auth.py (NİHAİ VE DOĞRU HALİ)

import uuid
from typing import Optional, AsyncGenerator

from fastapi import Depends, Request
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

# Standart UserManager'ı kullanıyoruz, karmaşık override'lara gerek yok.
class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def on_after_register(self, user: User, request: Optional[Request] = None):
        logger.info(f"User {user.id} has registered.")

async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)

# Standart Cookie Transport'u tanımlıyoruz.
cookie_transport = CookieTransport(cookie_name="vetiapp", cookie_max_age=3600)

# Standart JWT Stratejisini tanımlıyoruz.
def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)

# Karmaşık CustomBackend yerine, standart AuthenticationBackend'i kullanıyoruz.
# Yönlendirme gibi işlemler artık router_auth.py'de yönetilecek.
auth_backend = AuthenticationBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

# Tüm parçaları birleştiren ana FastAPIUsers nesnesi.
fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])

# Google ile konuşacak olan istemci.
google_oauth_client = GoogleOAuth2(
    settings.GOOGLE_CLIENT_ID,
    settings.GOOGLE_CLIENT_SECRET,
)