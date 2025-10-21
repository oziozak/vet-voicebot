"""
Tüm klinikleri listeler
Kullanım: python -m scripts.clinic_management.list_clinics
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import SessionLocal, Clinic
from sqlalchemy import select


async def list_clinics():
    async with SessionLocal() as db:
        result = await db.execute(select(Clinic))
        clinics = result.scalars().all()

        if not clinics:
            print("❌ Hiç klinik yok!")
            return

        print(f"\n📋 Toplam {len(clinics)} klinik:\n")
        for clinic in clinics:
            print(f"✅ {clinic.name}")
            print(f"   ID: {clinic.id}")
            print(f"   Slug: {clinic.slug}")
            print(f"   Telefon: {clinic.twilio_phone_number}")
            print(f"   URL: /clinic/{clinic.slug}/dashboard")
            print()


if __name__ == "__main__":
    asyncio.run(list_clinics())