# auth.py (DETAYLI LOGLAMA EKLENMİŞ VERSİYON)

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

from database import User, get_user_db, OAuthAccount
from schemas import UserCreate
from settings import settings

logger = logging.getLogger(__name__)
SECRET = settings.SECRET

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
        associate_by_email: bool = True,
        is_verified_by_default: bool = True,
    ) -> User:
        # --- DETAYLI LOGLAMA BAŞLANGICI ---
        logger.warning("--- OAUTH CALLBACK BAŞLADI ---")
        logger.info(f"Received from Google -> oauth_name: {oauth_name}")
        logger.info(f"Received from Google -> account_id: {account_id}")
        logger.info(f"Received from Google -> account_email: {account_email}")
        logger.info(f"Received from Google -> access_token (ilk 10 karakter): {access_token[:10] if access_token else 'YOK'}")
        if request:
            logger.info(f"Request URL: {request.url}")
            logger.info(f"Request Headers: {request.headers}")
        # --- DETAYLI LOGLAMA BİTİŞİ ---

        user = await self.user_db.get_by_oauth_account(oauth_name, account_id)
        if user is not None:
            logger.warning(f"Kullanıcı mevcut OAuth hesabıyla bulundu: {user.email}")
            return user

        if associate_by_email:
            user = await self.user_db.get_by_email(account_email)
            if user is not None:
                logger.warning(f"Kullanıcı e-posta ile bulundu ({user.email}), OAuth hesabı şimdi ona bağlanacak.")
                oauth_account_data = {
                    "oauth_name": oauth_name, "access_token": access_token,
                    "account_id": account_id, "account_email": account_email,
                    "expires_at": expires_at, "refresh_token": refresh_token,
                }
                # Hata burada olabilir, bu yüzden bu adımı da loglayalım
                try:
                    added_user = await self.user_db.add_oauth_account(user, oauth_account_data)
                    logger.warning("Mevcut kullanıcıya OAuth hesabı başarıyla bağlandı.")
                    return added_user
                except Exception as e:
                    logger.error(f"FATAL: Mevcut kullanıcıya OAuth hesabı eklenirken HATA oluştu: {e}", exc_info=True)
                    raise

        logger.warning(f"Kullanıcı bulunamadı, {account_email} için yeni bir kullanıcı oluşturulacak.")
        password = self.password_helper.generate()
        user_dict = {"email": account_email, "password": password, "is_verified": is_verified_by_default}
        created_user = await self.create(UserCreate(**user_dict), safe=True)
        logger.warning(f"Yeni kullanıcı başarıyla oluşturuldu: {created_user.email}")

        oauth_account_data_new = {
            "oauth_name": oauth_name, "access_token": access_token,
            "account_id": account_id, "account_email": account_email,
            "expires_at": expires_at, "refresh_token": refresh_token,
        }
        try:
            final_user = await self.user_db.add_oauth_account(created_user, oauth_account_data_new)
            logger.warning("Yeni kullanıcıya OAuth hesabı başarıyla eklendi.")
            return final_user
        except Exception as e:
            logger.error(f"FATAL: Yeni kullanıcıya OAuth hesabı eklenirken HATA oluştu: {e}", exc_info=True)
            raise

async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)

cookie_transport = CookieTransport(cookie_name="vetiapp", cookie_max_age=3600)

def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)

auth_backend = AuthenticationBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])

google_oauth_client = GoogleOAuth2(
    settings.GOOGLE_CLIENT_ID,
    settings.GOOGLE_CLIENT_SECRET,
)