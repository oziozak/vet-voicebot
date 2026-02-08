"""
Yeni kullanıcı oluşturur
Kullanım: python -m scripts.user_management.create_user EMAIL SIFRE CLINIC_SLUG ROLE
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import SessionLocal, User, Clinic
from sqlalchemy import select
from fastapi_users.password import PasswordHelper

async def create_user(email: str, password: str, clinic_slug: str, role: str = "personel"):
    async with SessionLocal() as db:
        # Kliniği bul
        result = await db.execute(select(Clinic).where(Clinic.slug == clinic_slug))
        clinic = result.scalar_one_or_none()  # Clinic'te eager loading yok, sorun yok

        if not clinic:
            print(f"❌ Klinik bulunamadı: {clinic_slug}")
            return

        # Kullanıcı var mı kontrol et
        result = await db.execute(select(User).where(User.email == email))
        existing = result.unique().scalar_one_or_none()  # 👈 .unique() eklendi

        if existing:
            print(f"❌ Bu email zaten kayıtlı: {email}")
            return

        # Yeni kullanıcı oluştur
        password_helper = PasswordHelper()
        user = User(
            email=email,
            hashed_password=password_helper.hash(password),
            clinic_id=clinic.id,
            role=role,
            is_active=True,
            is_verified=True
        )
        db.add(user)
        await db.commit()

        print(f"✅ Kullanıcı oluşturuldu!")
        print(f"   Email: {email}")
        print(f"   Şifre: {password}")
        print(f"   Klinik: {clinic.name} ({clinic_slug})")
        print(f"   Rol: {role}")

if __name__ == "__main__":
    if len(sys.argv) != 5:
        print("Kullanım: python -m scripts.user_management.create_user EMAIL SIFRE CLINIC_SLUG ROLE")
        print("Örnek: python -m scripts.user_management.create_user ahmet@test.com sifre123 istanbul-vet personel")
        print("Roller: admin, personel, customer")
        sys.exit(1)

    asyncio.run(create_user(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]))