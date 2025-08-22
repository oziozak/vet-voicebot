import asyncio
from sqlalchemy.future import select
import sys
import os

# Projenin ana dizinini Python path'ine ekle
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_async_session, Clinic, User
from settings import settings


async def seed_first_clinic():
    async for db in get_async_session():
        print("İlk klinik ve kullanıcı verileri kontrol ediliyor...")

        # 1. Default klinik var mı diye kontrol et
        result = await db.execute(select(Clinic).filter(Clinic.name == "Default Clinic"))
        default_clinic = result.scalar_one_or_none()

        if not default_clinic:
            print("-> 'Default Clinic' oluşturuluyor...")
            default_clinic = Clinic(
                name="Default Clinic",
                google_calendar_id=settings.GOOGLE_CALENDAR_ID,
                twilio_phone_number=settings.TWILIO_PHONE_NUMBER,
                timezone=settings.CALENDAR_TIMEZONE,
                working_hours_start=settings.WORKING_HOURS_START,
                working_hours_end=settings.WORKING_HOURS_END,
                appointment_duration_minutes=settings.DEFAULT_APPOINTMENT_DURATION_MINUTES,
            )
            db.add(default_clinic)
            await db.commit()
            await db.refresh(default_clinic)
            print(f"✅ 'Default Clinic' ID {default_clinic.id} ile oluşturuldu.")
        else:
            print("✅ 'Default Clinic' zaten mevcut.")

        # 2. (Opsiyonel) Bir admin/test kullanıcısını bu kliniğe bağla
        # Kendi test kullanıcınızın e-postasını buraya yazın
        admin_email = "ozanozak@hotmail.com"
        result = await db.execute(select(User).filter(User.email == admin_email))
        admin_user = result.scalar_one_or_none()

        if admin_user and not admin_user.clinic_id:
            admin_user.clinic_id = default_clinic.id
            await db.commit()
            print(f"✅ '{admin_email}' kullanıcısı 'Default Clinic'e bağlandı.")


if __name__ == "__main__":
    asyncio.run(seed_first_clinic())