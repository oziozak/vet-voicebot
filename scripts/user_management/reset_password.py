"""
Kullanıcı şifresini sıfırlar
Kullanım: python -m scripts.user_management.reset_password EMAIL SIFRE
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import SessionLocal, User
from sqlalchemy import select
from fastapi_users.password import PasswordHelper

async def reset_password(email: str, new_password: str):
    async with SessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.unique().scalar_one_or_none()  # 👈 .unique() eklendi

        if not user:
            print(f"❌ Kullanıcı bulunamadı: {email}")
            return

        password_helper = PasswordHelper()
        user.hashed_password = password_helper.hash(new_password)

        await db.commit()
        print(f"✅ Şifre değiştirildi!")
        print(f"   Email: {email}")
        print(f"   Yeni Şifre: {new_password}")
        print(f"   Klinik ID: {user.clinic_id}")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Kullanım: python -m scripts.user_management.reset_password EMAIL SIFRE")
        print("Örnek: python -m scripts.user_management.reset_password admin@test.com yeni123")
        sys.exit(1)

    email = sys.argv[1]
    password = sys.argv[2]
    asyncio.run(reset_password(email, password))