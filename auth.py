from settings import settings
from dotenv import load_dotenv
import uuid
from typing import Optional, AsyncGenerator, Dict, Any

import logging
import logger_config
load_dotenv()  # 👈 EKSİK OLAN BU SATIR EKLENDİ
from schemas import UserCreate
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

from sqlalchemy import select
from sqlalchemy.orm import selectinload
logger_config.setup_logging()
logger = logging.getLogger(__name__)

# Cookie transport with security settings
# In production, cookies should be secure (HTTPS only) and httponly
cookie_transport = CookieTransport(
    cookie_name="vetiapp",
    cookie_max_age=3600,
    cookie_secure=not settings.DEBUG,  # Secure cookies in production (HTTPS only)
    cookie_httponly=True,              # Prevent JavaScript access
    cookie_samesite="lax",             # CSRF protection
)

def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=settings.SECRET_KEY, lifetime_seconds=3600)


class CustomAuthBackend(AuthenticationBackend):
    async def login(self, strategy, user: User) -> Response:
        # Bu, fastapi-users'ın oturum çerezini oluşturan standart login metodudur.
        # Bize çerezi içeren bir Response nesnesi döndürür.
        response = await super().login(strategy, user)
        
        logger.info(f"🔐 CustomAuthBackend.login called for user: {user.email}, role: {user.role}")
        
        if user.role == "superadmin":
            # EĞER superadmin ise, /superadmin paneline yönlendir
            logger.info(f"🚀 Redirecting superadmin {user.email} to /superadmin")
            response.headers["Location"] = "/superadmin"
        # 🔧 Kullanıcının kliniğine göre yönlendir
        elif user.clinic and user.clinic.slug:
            # Kullanıcının kliniği varsa, o kliniğin dashboard'una yönlendir
            logger.info(f"🏥 Redirecting user {user.email} to clinic dashboard: /clinic/{user.clinic.slug}/dashboard")
            response.headers["Location"] = f"/clinic/{user.clinic.slug}/dashboard"
        else:
            # Kliniği yoksa (superadmin veya yeni kullanıcı), ana sayfaya yönlendir
            logger.info(f"🏠 Redirecting user {user.email} to home page")
            response.headers["Location"] = "/"
        # Varsayılan 204 yerine 302 döndür ki tarayıcı yönlendirebilsin
        response.status_code = status.HTTP_302_FOUND
        logger.info(f"📍 Final redirect location: {response.headers.get('Location')}")
        return response

    async def logout(self, strategy, user: User, request: Request) -> Response:
        await super().logout(strategy, user, request)
        # Çıkış yapıldıktan sonra ana sayfaya yönlendir.
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = settings.SECRET_KEY
    verification_token_secret = settings.SECRET_KEY

    async def on_after_register(self, user: User, request: Optional[Request] = None):
        logger.info(f"User {user.id} has registered.")

    async def on_after_forgot_password(self, user: User, token: str, request: Optional[Request] = None):
        # SECURITY: Never log password reset tokens - they can be used to compromise accounts
        logger.info(f"Password reset requested for user {user.id}")
        # TODO: Send password reset email here using the token
        # Example: await send_password_reset_email(user.email, token)

    async def on_after_request_verify(self, user: User, token: str, request: Optional[Request] = None):
        # SECURITY: Never log verification tokens
        logger.info(f"Email verification requested for user {user.id}")
        # TODO: Send verification email here using the token
        # Example: await send_verification_email(user.email, token)

    async def get_by_email(self, email: str) -> Optional[User]:
        statement = (
            select(self.user_db.user_table)
            .options(
                selectinload(self.user_db.user_table.oauth_accounts),
                selectinload(self.user_db.user_table.clinic)  # 👈 Clinic'i de eager load et
            )
            .where(self.user_db.user_table.email == email.lower())
        )
        results = await self.user_db.session.execute(statement)
        return results.scalar_one_or_none()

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
            associate_by_email: bool = False,
            is_verified_by_default: bool = True,
    ) -> User:
        logger.info(
            f"OAuth callback for email {account_email} from {oauth_name}"
        )

        user = await self.get_by_email(account_email)

        # --- DÜZELTİLMİŞ BÖLÜM ---
        # OAuth hesabı bilgilerini bir sözlük olarak hazırlıyoruz.
        oauth_account_dict: Dict[str, Any] = {
            "oauth_name": oauth_name,
            "access_token": access_token,
            "account_id": account_id,
            "account_email": account_email,  # <-- EKSİK OLAN BU SATIR EKLENDİ
            "expires_at": expires_at,
            "refresh_token": refresh_token,
        }
        # -------------------------

        if user:
            is_oauth_account_linked = any(
                oauth.oauth_name == oauth_name and oauth.account_id == account_id
                for oauth in user.oauth_accounts
            )
            if not is_oauth_account_linked:
                logger.info(f"Linking OAuth account {oauth_name} to user {user.id}")
                await self.user_db.add_oauth_account(user, oauth_account_dict)
        else:
            password = self.password_helper.generate()
            user_create_data = UserCreate(
                email=account_email,
                password=password,
                is_active=True,
                is_verified=True,
            )
            user = await self.create(user_create_data, safe=True, request=request)
            logger.info(f"New user created via OAuth: {user.id}")

            user = await self.get_by_email(account_email)
            if user is None:
                # Bu durumun yaşanmaması gerekir ama bir güvenlik kontrolü.
                raise Exception("Yeni oluşturulan kullanıcı bulunamadı.")

            await self.user_db.add_oauth_account(user, oauth_account_dict)

        final_user = await self.get_by_email(account_email)
        if final_user is None:
            raise Exception("Kullanıcı oturum açma işlemi sırasında bulunamadı.")

        return final_user


async def get_user_manager(user_db: SQLAlchemyUserDatabase[User, uuid.UUID] = Depends(get_user_db)) -> AsyncGenerator[
    UserManager, None]:
    yield UserManager(user_db)

custom_redirect_backend = CustomAuthBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](
    get_user_manager,
    [custom_redirect_backend],
)

google_oauth_client = GoogleOAuth2(settings.GOOGLE_CLIENT_ID,
                                   settings.GOOGLE_CLIENT_SECRET)