"""
Test verileri oluşturur (klinikler + kullanıcılar)
Kullanım: python -m scripts.setup.create_test_data
"""
import asyncio
import sys
from pathlib import Path

# Projenin root dizinini Python path'e ekle
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import SessionLocal, Clinic, User
from fastapi_users.password import PasswordHelper
import datetime


async def create_test_data():
    async with SessionLocal() as db:
        # Klinik oluştur
        clinic = Clinic(
            slug="test-clinic",
            name="Test Kliniği",
            google_calendar_id="test@calendar.com",
            twilio_phone_number="+905551234567",
            timezone="Europe/Istanbul",
            working_hours_start=datetime.time(9, 0),
            working_hours_end=datetime.time(18, 0),
            appointment_duration_minutes=30
        )
        db.add(clinic)
        await db.commit()
        await db.refresh(clinic)

        # Test kullanıcısı oluştur
        password_helper = PasswordHelper()
        user = User(
            email="test@example.com",
            hashed_password=password_helper.hash("test123"),
            full_name="Test Kullanıcı",
            clinic_id=clinic.id,
            role="admin",
            is_active=True,
            is_verified=True
        )
        db.add(user)
        await db.commit()

        print("✅ Test verileri oluşturuldu!")
        print(f"   Klinik: {clinic.slug}")
        print(f"   Email: test@example.com")
        print(f"   Şifre: test123")


if __name__ == "__main__":
    asyncio.run(create_test_data())