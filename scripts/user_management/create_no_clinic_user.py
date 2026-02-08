"""
Kliniği olmayan test kullanıcısı oluşturur
Kullanım: python -m scripts.dev_tools.create_no_clinic_user
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import SessionLocal, User
from fastapi_users.password import PasswordHelper
import uuid


async def create_no_clinic_user():
    """Kliniği olmayan test kullanıcısı oluştur"""
    async with SessionLocal() as db:
        email = "ozanozak23@gmail.com"
        password = "test123"

        # Kullanıcı var mı kontrol et
        from sqlalchemy import select
        result = await db.execute(select(User).where(User.email == email))
        existing = result.unique().scalar_one_or_none()

        if existing:
            print(f"✅ Kullanıcı zaten var: {email}")
            print(f"   Clinic ID: {existing.clinic_id}")
            print(f"   Şifre: {password}")
            return

        # Yeni kullanıcı oluştur
        password_helper = PasswordHelper()
        user = User(
            id=uuid.uuid4(),
            email=email,
            hashed_password=password_helper.hash(password),
            full_name="Test Kullanıcı",
            phone_number="+905345629972",
            clinic_id=None,  # 👈 Kliniği yok!
            role="superadmin",
            is_active=True,
            is_verified=True,
            is_superuser=False
        )
        db.add(user)
        await db.commit()

        print(f"✅ Kliniği olmayan kullanıcı oluşturuldu!")
        print(f"   Email: {email}")
        print(f"   Şifre: {password}")
        print(f"   Clinic ID: NULL")
        print(f"\n🧪 Test için:")
        print(f"   1. Login yap: {email} / {password}")
        print(f"   2. Ana sayfaya (/) yönlenmeli")


if __name__ == "__main__":
    asyncio.run(create_no_clinic_user())