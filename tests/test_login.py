# test_login.py
import asyncio
from database import SessionLocal, Clinic, User
from sqlalchemy import select
from fastapi_users.password import PasswordHelper


async def setup_test_data():
    """Test için klinik ve kullanıcı oluştur"""
    async with SessionLocal() as db:
        # 1. Klinik kontrol et
        result = await db.execute(select(Clinic))
        clinic = result.scalar_one_or_none()

        if not clinic:
            print("❌ Klinik yok! Önce klinik oluştur.")
            return False

        print(f"✅ Klinik bulundu: {clinic.slug}")

        # 2. Test kullanıcısı kontrol et
        result = await db.execute(
            select(User).where(User.email == "test@example.com")
        )
        user = result.scalar_one_or_none()

        if user:
            print(f"✅ Kullanıcı zaten var: {user.email}")
            print(f"   Klinik ID: {user.clinic_id}, Slug: {clinic.slug}")
            print(f"   Şifre: test123")
        else:
            # Kullanıcı oluştur
            password_helper = PasswordHelper()
            user = User(
                email="test@example.com",
                hashed_password=password_helper.hash("test123"),
                full_name="Test Kullanıcı",
                clinic_id=clinic.id,
                role="personel",
                is_active=True,
                is_verified=True
            )
            db.add(user)
            await db.commit()
            print(f"✅ Kullanıcı oluşturuldu: {user.email}")
            print(f"   Klinik: {clinic.slug}")
            print(f"   Şifre: test123")

        print("\n🎯 Test için:")
        print(f"   URL: http://localhost:8000/")
        print(f"   Email: test@example.com")
        print(f"   Şifre: test123")
        print(f"   Beklenen URL: /clinic/{clinic.slug}/dashboard")

        return True


if __name__ == "__main__":
    asyncio.run(setup_test_data())