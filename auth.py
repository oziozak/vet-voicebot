import os
from dotenv import load_dotenv
import uuid
from typing import Optional

from fastapi import Depends, Request
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin
from fastapi_users.authentication import (
    AuthenticationBackend,
    CookieTransport,
    JWTStrategy,
)

from fastapi_users.authentication.oauth import BaseOAuth2
from httpx_oauth.clients.google import GoogleOAuth2
from database import User, get_user_db, OAuthAccount

# .env dosyasından gizli anahtarları al
SECRET = os.getenv("SECRET")
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

# Kullanıcı yöneticisi sınıfı
class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def on_after_register(self, user: User, request: Optional[Request] = None):
        print(f"User {user.id} has registered.")

    async def on_after_forgot_password(self, user: User, token: str, request: Optional[Request] = None):
        print(f"User {user.id} has forgot their password. Reset token: {token}")

    async def on_after_request_verify(self, user: User, token: str, request: Optional[Request] = None):
        print(f"Verification requested for user {user.id}. Verification token: {token}")

    # Google OAuth ile gelen kullanıcı bilgilerini veritabanına kaydetmek için
    async def oauth_callback(self, oauth_client: GoogleOAuth2, acces_token: str, account_details: dict, request: Optional[Request] = None):
        # account_details içinde Google'dan gelen 'email', 'given_name', 'family_name' vb. olur
        email = account_details.get("email")
        if not email:
            raise Exception("Email not provided by OAuth provider.")

        user = await self.user_db.get_by_email(email)
        if not user:
            # Henüz böyle bir kullanıcı yoksa, oluştur
            user = await self.user_db.create(
                {"email": email, "oauth_accounts": [account_details], "full_name": account_details.get("name")}
            )
        else:
            # Kullanıcı varsa, OAuth hesabını ona bağla (eğer zaten bağlı değilse)
            # Bu kısım daha detaylı işlenebilir ama başlangıç için bu yeterli
            pass
        return user

async def get_user_manager(user_db = Depends(get_user_db)):
    yield UserManager(user_db)


# Oturum yönetimi için Cookie (çerez) kullanacağımızı belirtiyoruz
cookie_transport = CookieTransport(cookie_name="vetiapp", cookie_max_age=3600) # 1 saat

# Token'ların nasıl oluşturulacağını ve doğrulanacağını belirten strateji
def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)

# Ana doğrulama mekanizması
auth_backend = AuthenticationBackend(
    name="jwt",
    transport=cookie_transport,
    get_strategy=get_jwt_strategy,
)

# FastAPIUsers ana nesnesi
fastapi_users = FastAPIUsers[User, uuid.UUID](
    get_user_manager,
    [auth_backend],
)

# Google OAuth istemcisi
google_oauth_client = GoogleOAuth2(GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET)


