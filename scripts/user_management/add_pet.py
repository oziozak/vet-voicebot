import asyncio
import sys
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
# database.py'dan gerekli fonksiyonları alıyoruz
from database import get_async_session, find_or_create_pet, User, Pet


async def main(user_email: str, clinic_id: int, pet_name: str, species: str):
    print(f"Adding pet '{pet_name}' ({species}) for user '{user_email}' in clinic {clinic_id}...")

    # Veritabanı bağlantısı al
    db: AsyncSession = await anext(get_async_session())

    try:
        # 1. Kullanıcıyı email ve klinik ID'sine göre bul
        stmt = select(User).where(User.email == user_email, User.clinic_id == clinic_id)
        result = await db.execute(stmt)
        user = result.unique().scalar_one_or_none()

        if not user:
            print(f"HATA: Kullanıcı '{user_email}' (Clinic ID: {clinic_id}) bulunamadı.")
            print("Lütfen önce 'create_user.py' scripti ile kullanıcıyı oluşturun.")
            return

        print(f"Kullanıcı bulundu: {user.full_name} (ID: {user.id})")

        # 2. database.py'daki find_or_create_pet fonksiyonunu kullanarak hayvanı oluştur
        pet = await find_or_create_pet(
            db=db,
            user_id=user.id,
            clinic_id=clinic_id,
            pet_name=pet_name,
            species=species
        )

        print(f"✅ Başarılı! Hayvan '{pet.pet_name}' (ID: {pet.id}) eklendi.")

    except Exception as e:
        print(f"HATA: {e}")
        await db.rollback()
    finally:
        await db.close()


if __name__ == "__main__":
    # --- BİLGİLERİNİZİ BURAYA GİRİN ---
    USER_EMAIL = "ozanozak@hotmail.com"
    CLINIC_ID = 1  # İstanbul Kliniği
    PET_NAME = "Pamuk"
    SPECIES = "kedi"

    asyncio.run(main(USER_EMAIL, CLINIC_ID, PET_NAME, SPECIES))