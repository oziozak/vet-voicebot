"""
Tüm kullanıcıları listeler
Kullanım: python -m scripts.user_management.list_users
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import SessionLocal, User
from sqlalchemy import select


async def list_users(clinic_slug: str = None):
    async with SessionLocal() as db:
        query = select(User)

        if clinic_slug:
            from database import Clinic
            result = await db.execute(select(Clinic).where(Clinic.slug == clinic_slug))
            clinic = result.scalar_one_or_none()
            if not clinic:
                print(f"❌ Klinik bulunamadı: {clinic_slug}")
                return
            query = query.where(User.clinic_id == clinic.id)

        result = await db.execute(query)
        users = result.unique().scalars().all()  # 👈 .unique() eklendi

        if not users:
            print("❌ Hiç kullanıcı yok!")
            return

        print(f"\n📋 Toplam {len(users)} kullanıcı:\n")
        for user in users:
            print(f"✅ {user.email}")
            print(f"   ID: {user.id}")
            print(f"   Rol: {user.role}")
            print(f"   Klinik ID: {user.clinic_id}")
            print(f"   Aktif: {'Evet' if user.is_active else 'Hayır'}")
            print()


if __name__ == "__main__":
    clinic_slug = sys.argv[1] if len(sys.argv) > 1 else None
    asyncio.run(list_users(clinic_slug))