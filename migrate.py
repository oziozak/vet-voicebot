# migrate.py (TAMAMEN ASENKRON HALİ)
import pathlib
import pandas as pd
import logging
import asyncio
from sqlalchemy import insert
from sqlalchemy.future import select

# database.py'dan ASENKRON bileşenleri import ediyoruz
from database import SessionLocal, engine, Base, User, Pet, Service, create_tables

logger = logging.getLogger(__name__)


async def run_migration():
    """
    Veritabanını SQLAlchemy kullanarak tam olarak kurar (ASENKRON):
    1. Tüm tabloların şemasını oluşturur.
    2. CSV'den hizmet ve fiyat bilgilerini 'services' tablosuna aktarır.
    3. Testler için örnek kullanıcı ve hayvan verisi ekler.
    """
    print("SQLAlchemy asenkron veritabanı kurulumu başlatılıyor...")

    # Adım 1: Tablo şemasını oluştur.
    print("Tablo şeması kontrol ediliyor ve oluşturuluyor...")
    await create_tables()
    print("✅ Tablo şeması hazır.")

    # Adım 2: CSV'den 'services' tablosunu doldur.
    # Pandas to_sql asenkron çalışmadığı için, veriyi manuel olarak ekleyeceğiz.
    async with SessionLocal() as db:
        try:
            print("\nCSV dosyasından hizmet verileri okunuyor...")

            CSV_PATH = "/Users/ozanozak/Downloads/muayene.csv"  # Bu yolun doğru olduğundan emin olun
            df = pd.read_csv(CSV_PATH)
            df.columns = [c.strip().lower().replace(' ', '_') for c in df.columns]

            df.rename(columns={
                'service': 'service_name',
                'price_for_cat': 'price_for_cats',
                'price_for_dog': 'price_for_dogs',
                'price_for_bird': 'price_for_birds',
                'price_for_rep': 'price_for_reptilians',
                'price_for_rod': 'price_for_rodents',
                'price_for_exotic_animals': 'price_for_exotic_animals'
            }, inplace=True)
            # DataFrame'i veritabanına eklenecek bir formata çevir
            services_to_insert = df.to_dict(orient='records')

            # Önce mevcut hizmetleri temizle (isteğe bağlı, temiz bir başlangıç için)
            await db.execute(Service.__table__.delete())

            # Toplu ekleme işlemi
            if services_to_insert:
                await db.execute(insert(Service), services_to_insert)

            await db.commit()
            print("✅ Hizmet verileri CSV'den veritabanına başarıyla aktarıldı.")

        except FileNotFoundError:
            print(f"❌ HATA: Belirtilen CSV dosyası bulunamadı: {CSV_PATH}")
        except Exception as e:
            print(f"❌ CSV verileri aktarılırken hata oluştu: {e}")
            await db.rollback()

    # Adım 3: Testler için örnek kullanıcı ve hayvan verisi ekle.
    async with SessionLocal() as db:
        try:
            print("\nTest için örnek kullanıcı ve hayvan verisi ekleniyor...")

            # Önce Ozan Özak kullanıcısı var mı diye kontrol et (yeni sorgu stili)
            result = await db.execute(select(User).filter(User.email == 'ozanozak@hotmail.com'))
            test_user = result.scalar_one_or_none()

            if not test_user:
                # Eğer kullanıcı yoksa, oluştur.
                test_user = User(full_name='Ozan Özak', email='ozanozak@hotmail.com',
                                 hashed_password="")  # Şifre alanı zorunlu olabilir
                db.add(test_user)
                await db.commit()
                await db.refresh(test_user)
                print("-> Örnek kullanıcı 'Ozan Özak' eklendi.")
            else:
                print("-> Örnek kullanıcı 'Ozan Özak' zaten mevcut.")

            # Bu kullanıcıya ait Pamuk adında bir hayvan var mı diye kontrol et
            result = await db.execute(select(Pet).filter(Pet.user_id == test_user.id, Pet.pet_name == 'Pamuk'))
            test_pet = result.scalar_one_or_none()

            if not test_pet:
                # Eğer hayvan yoksa, oluştur.
                new_pet = Pet(user_id=test_user.id, pet_name='Pamuk', species='kedi')
                db.add(new_pet)
                await db.commit()
                print("-> Örnek hayvan 'Pamuk' eklendi.")
            else:
                print("-> Örnek hayvan 'Pamuk' zaten mevcut.")

            print("✅ Örnek veriler başarıyla eklendi veya zaten mevcuttu.")

        except Exception as e:
            print(f"❌ Örnek veriler eklenirken hata oluştu: {e}")
            await db.rollback()


if __name__ == "__main__":
    asyncio.run(run_migration())
    print("\nKurulum tamamlandı.")