# migrate.py (NİHAİ VE EN SAĞLAM HALİ)

import pandas as pd
import logging
import asyncio
from sqlalchemy import insert, text, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import SessionLocal, Service, User, Pet

logger = logging.getLogger(__name__)


async def set_admin_user(db: AsyncSession, email: str):
    """Belirtilen e-postaya sahip kullanıcının rolünü 'admin' yapar."""
    print(f"\nKullanıcı rolü güncelleniyor: {email}")
    result = await db.execute(select(User).filter(User.email == email))
    user_to_admin = result.unique().scalar_one_or_none()

    if user_to_admin:
        if user_to_admin.role != "admin":
            user_to_admin.role = "admin"
            await db.commit()
            print(f"✅ {email} kullanıcısının rolü 'admin' olarak güncellendi.")
        else:
            print(f"-> {email} kullanıcısı zaten 'admin' rolüne sahip.")
    else:
        print(f"⚠️ {email} e-postasına sahip kullanıcı bulunamadı.")


async def run_migration():
    print("SQLAlchemy asenkron veritabanı kurulumu başlatılıyor...")

    # --- HİZMETLERİ CSV'DEN YÜKLEME ---
    async with SessionLocal() as db:
        try:
            print("\nCSV dosyasından hizmet verileri okunuyor...")
            CSV_PATH = "muayene.csv"
            df = pd.read_csv(CSV_PATH)

            if df.empty:
                print("⚠️ CSV dosyası boş, hizmetler tablosu atlanıyor.")
            else:
                # --- NİHAİ DÜZELTME BAŞLANGICI ---
                # DataFrame'deki mevcut sütun adlarını bir liste olarak al
                cols = df.columns.tolist()
                print(f"--> Orijinal CSV sütunları: {cols}")

                # Önce BÜTÜN sütun adlarını temizleyelim (boşluk, küçük harf vb.)
                df.columns = [c.strip().lower().replace(' ', '_') for c in df.columns]

                # Şimdi temizlenmiş sütun listesini alalım
                cleaned_cols = df.columns.tolist()

                # Temizlenmiş ilk sütunun adını 'service_name' olarak yeniden adlandıralım
                rename_map = {
                    cleaned_cols[0]: 'service_name'
                }
                df.rename(columns=rename_map, inplace=True)

                print(f"--> Veritabanına yazılacak sütunlar: {df.columns.tolist()}")
                # --- NİHAİ DÜZELTME BİTİŞİ ---

                services_to_insert = df.to_dict(orient='records')

                print("--> Mevcut hizmetler tablosu temizleniyor...")
                await db.execute(text("DELETE FROM services"))

                if services_to_insert:
                    # Sadece veritabanı modelinde olan sütunları ekle
                    valid_records = [
                        {k: v for k, v in record.items() if hasattr(Service, k)}
                        for record in services_to_insert
                    ]
                    await db.execute(insert(Service), valid_records)
                    print(f"--> {len(valid_records)} adet hizmet veritabanına eklendi.")

                await db.commit()
                print("✅ Hizmet verileri CSV'den başarıyla aktarıldı.")

        except FileNotFoundError:
            print(f"❌ HATA: 'muayene.csv' dosyası projenizin ana dizininde bulunamadı.")
        except Exception as e:
            print(f"❌ CSV verileri aktarılırken hata oluştu: {e}")
            await db.rollback()

    # --- ADMİN KULLANICISINI AYARLAMA ---
    async with SessionLocal() as db:
        await set_admin_user(db, "ozanozak@hotmail.com")  # Kendi e-postanızı buraya yazın


if __name__ == "__main__":
    asyncio.run(run_migration())
    print("\nKurulum tamamlandı.")