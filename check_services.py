# check_services.py
import asyncio
from sqlalchemy.future import select
from database import SessionLocal, Service

async def main():
    print("Veritabanındaki hizmetler kontrol ediliyor...")
    async with SessionLocal() as db:
        result = await db.execute(select(Service.service_name))
        all_services = result.scalars().all()

        if not all_services:
            print("Veritabanında hiç hizmet bulunamadı!")
        else:
            print("--- Kayıtlı Hizmetler ---")
            for i, service_name in enumerate(all_services):
                print(f"{i+1}. {service_name}")
            print("-------------------------")

if __name__ == "__main__":
    asyncio.run(main())