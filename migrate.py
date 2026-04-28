# migrate.py (Fiyat ekleme özelliği eklendi)

import pandas as pd
import logging
import asyncio
from sqlalchemy import insert, text, select, delete # delete eklendi
from sqlalchemy.ext.asyncio import AsyncSession
import re # Eklendi
import os

from database import SessionLocal, Service, User, Pet, ClinicServicePrice, Clinic # ClinicServicePrice ve Clinic eklendi

logger = logging.getLogger(__name__)

# --- Fiyatları temizlemek için yardımcı fonksiyon ---
def clean_price(price_str):
    if pd.isna(price_str) or not isinstance(price_str, str) or 'no such service' in price_str.lower():
        return None
    # "1.200TL" -> "1200"
    cleaned = re.sub(r'[^\d]', '', price_str)
    return cleaned if cleaned else None

async def set_admin_user(db: AsyncSession, email: str):
    # ... (Bu fonksiyon aynı kalıyor) ...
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

    # --- HİZMETLERİ VE FİYATLARI CSV'DEN YÜKLEME ---
    async with SessionLocal() as db:
        try:
            # --- 0. Adım: Klinik kayıtlarını garanti et (Render/Postgres fresh DB için) ---
            # NOTE: Slug'lar projedeki gerçek clinic kayıtlarıyla uyumlu olmalı.
            # google_calendar_id kolonu UNIQUE olduğu için her klinik için farklı olmalı.
            # IMPORTANT:
            # - If env vars are NOT set, do NOT overwrite existing DB values (you may have set them manually).
            # - For brand-new DBs, we still need a non-null calendar id for inserts, so we fall back to defaults.
            istanbul_calendar_id_env = os.getenv("ISTANBUL_GOOGLE_CALENDAR_ID")
            ankara_calendar_id_env = os.getenv("ANKARA_GOOGLE_CALENDAR_ID")
            istanbul_phone_env = os.getenv("ISTANBUL_CLINIC_PHONE_NUMBER")
            ankara_phone_env = os.getenv("ANKARA_CLINIC_PHONE_NUMBER")
            istanbul_calendar_id_for_insert = istanbul_calendar_id_env or "primary"
            ankara_calendar_id_for_insert = ankara_calendar_id_env or "ankara-primary"
            istanbul_phone_for_insert = istanbul_phone_env or "+908502425452"
            ankara_phone_for_insert = ankara_phone_env or "+905559876543"

            desired_clinics = [
                {
                    "slug": "istanbul-vet",
                    "name": "İstanbul Veteriner Kliniği",
                    "google_calendar_id": istanbul_calendar_id_for_insert,
                    "phone_number": istanbul_phone_for_insert,
                    "timezone": "Europe/Istanbul",
                    "phone_env_set": bool(istanbul_phone_env),
                    "calendar_env_set": bool(istanbul_calendar_id_env),
                },
                {
                    "slug": "ankara-petclinic",
                    "name": "Ankara Pet Clinic",
                    "google_calendar_id": ankara_calendar_id_for_insert,
                    "phone_number": ankara_phone_for_insert,
                    "timezone": "Europe/Istanbul",
                    "phone_env_set": bool(ankara_phone_env),
                    "calendar_env_set": bool(ankara_calendar_id_env),
                },
            ]

            for c in desired_clinics:
                res = await db.execute(select(Clinic).where(Clinic.slug == c["slug"]))
                existing = res.scalar_one_or_none()
                if existing:
                    # Preserve production routing values by default. Only sync phone/calendar
                    # when a dedicated env var is explicitly provided.
                    changed = False
                    keys_to_sync = ["name", "timezone"]
                    if c["phone_env_set"]:
                        keys_to_sync.append("phone_number")
                    if c["calendar_env_set"]:
                        keys_to_sync.append("google_calendar_id")

                    for k in keys_to_sync:
                        v = c.get(k)
                        if v is None or getattr(existing, k) == v:
                            continue

                        if k in {"phone_number", "google_calendar_id"}:
                            conflict = await db.execute(
                                select(Clinic).where(
                                    getattr(Clinic, k) == v,
                                    Clinic.id != existing.id,
                                )
                            )
                            conflict_clinic = conflict.scalar_one_or_none()
                            if conflict_clinic:
                                logger.warning(
                                    "⚠️ %s=%s değeri %s kliniğinde zaten var; %s için güncelleme atlandı.",
                                    k,
                                    v,
                                    conflict_clinic.slug,
                                    existing.slug,
                                )
                                continue

                            setattr(existing, k, v)
                            changed = True
                    if changed:
                        logger.info(f"✅ Klinik güncellendi: {existing.slug}")
                else:
                    insert_payload = {
                        key: value
                        for key, value in c.items()
                        if key not in {"phone_env_set", "calendar_env_set"}
                    }
                    db.add(Clinic(**insert_payload))
                    logger.info(f"✅ Klinik eklendi: {c['slug']}")
            await db.commit()

            print("\nCSV dosyasından hizmet ve fiyat verileri okunuyor...")
            CSV_PATH = "muayene.csv" # Dosya adının bu olduğundan emin ol
            df = pd.read_csv(CSV_PATH)
            print(f"-> {len(df)} satır CSV'den okundu.")
            print(f"-> CSV Sütunları: {df.columns.tolist()}")

            # Sütun isimlerini veritabanı modeline uygun hale getir
            rename_map = {
                'Service': 'service_name',
                'Price For Cats': 'price_for_cats',
                'Price for dogs': 'price_for_dogs', # 'd' küçük olabilir CSV'de
                'Price for Birds': 'price_for_birds',
                'Price for Reptilians': 'price_for_reptilians',
                'Price for Rodents': 'price_for_rodents',
                'Price for Exotic Animals': 'price_for_exotic_animals',
                # Diğer sütunları da buraya ekleyebilirsin
            }
            # CSV'deki gerçek sütun adlarıyla eşleşenleri al
            actual_rename_map = {k: v for k, v in rename_map.items() if k in df.columns}
            df.rename(columns=actual_rename_map, inplace=True)
            print(f"--> Sütunlar yeniden adlandırıldı: {df.columns.tolist()}")

            # --- 1. Adım: Temel Hizmetleri Ekle ---
            services_to_insert = df[['service_name']].drop_duplicates().to_dict(orient='records')

            print("--> Mevcut hizmetler tablosu temizleniyor...")
            # IMPORTANT (Postgres): clinic_service_prices -> services FK var.
            # Önce dependent tabloyu temizlemezsek DELETE FROM services FK violation verir.
            await db.execute(delete(ClinicServicePrice))
            await db.execute(delete(Service)) # Önce temizle

            if services_to_insert:
                await db.execute(insert(Service), services_to_insert)
                print(f"--> {len(services_to_insert)} adet hizmet 'services' tablosuna eklendi.")

            await db.commit()
            print("✅ Temel hizmet verileri başarıyla aktarıldı.")

            # --- 2. Adım: Klinik Bazlı Fiyatları Ekle ---
            print("\nKlinik bazlı fiyatlar ekleniyor...")

            # Eklenen hizmetlerin ID'lerini al
            services_result = await db.execute(select(Service.id, Service.service_name))
            service_map = {name: id for id, name in services_result.fetchall()}

            # İstanbul ve Ankara kliniklerinin ID'lerini al (Varsayılan olarak ID 1 ve 2 olduğunu varsayıyoruz)
            # Daha sağlam: clinic tablosundan slug ile çekmek
            clinics_result = await db.execute(
                select(Clinic.id, Clinic.slug).where(Clinic.slug.in_(['istanbul-vet', 'ankara-petclinic', 'ankara-vet']))
            )
            clinic_map = {slug: id for id, slug in clinics_result.fetchall()}
            istanbul_id = clinic_map.get('istanbul-vet')
            ankara_id = clinic_map.get('ankara-petclinic') or clinic_map.get('ankara-vet')

            if not istanbul_id or not ankara_id:
                print("⚠️ HATA: Klinik kayıtları bulunamadı (istanbul-vet / ankara-petclinic). Fiyatlar eklenemiyor.")
                return # Veya hata fırlat

            # Mevcut fiyatları temizle
            print("--> Mevcut klinik fiyatları temizleniyor...")
            await db.execute(delete(ClinicServicePrice).where(ClinicServicePrice.clinic_id.in_([istanbul_id, ankara_id])))

            prices_to_add = []
            print("--> CSV'deki fiyatlar işleniyor...")
            for index, row in df.iterrows():
                service_name = row.get('service_name')
                service_id = service_map.get(service_name)

                if not service_id:
                    # print(f"   -> Uyarı: '{service_name}' hizmeti bulunamadı, fiyat eklenemiyor.")
                    continue

                # İstanbul fiyatları
                price_cat_ist = clean_price(row.get('price_for_cats'))
                price_dog_ist = clean_price(row.get('price_for_dogs'))
                if price_cat_ist or price_dog_ist: # En az bir fiyat varsa ekle
                     prices_to_add.append({
                         "clinic_id": istanbul_id,
                         "service_id": service_id,
                         "price_for_cats": price_cat_ist,
                         "price_for_dogs": price_dog_ist,
                         # Diğer hayvan türlerini de ekleyebilirsin
                     })

                # Ankara fiyatları (CSV'de Ankara için ayrı sütun yoksa İstanbul ile aynı alıyoruz)
                # Eğer CSV'de Ankara için ayrı sütunlar varsa, onları buraya ekle
                price_cat_ank = clean_price(row.get('price_for_cats')) # Varsayım: Ankara fiyatları aynı
                price_dog_ank = clean_price(row.get('price_for_dogs')) # Varsayım: Ankara fiyatları aynı
                if price_cat_ank or price_dog_ank:
                    prices_to_add.append({
                        "clinic_id": ankara_id,
                        "service_id": service_id,
                        "price_for_cats": price_cat_ank,
                        "price_for_dogs": price_dog_ank,
                         # Diğer hayvan türlerini de ekleyebilirsin
                    })

            if prices_to_add:
                await db.execute(insert(ClinicServicePrice), prices_to_add)
                await db.commit()
                print(f"✅ {len(prices_to_add)} adet klinik fiyatı 'clinic_service_prices' tablosuna eklendi.")
            else:
                print("⚠️ Eklenecek fiyat bulunamadı.")

        except FileNotFoundError:
            print(f"❌ HATA: '{CSV_PATH}' dosyası projenizin ana dizininde bulunamadı.")
        except Exception as e:
            print(f"❌ Veriler aktarılırken hata oluştu: {e}")
            await db.rollback()
            raise

    # --- ADMİN KULLANICISINI AYARLAMA ---
    async with SessionLocal() as db:
        await set_admin_user(db, "ozanozak23@gmail.com") # Superadmin için e-postanı buraya yaz
        await set_admin_user(db, "admin@istanbulvet.com") # Varsa test admin e-postası
        await set_admin_user(db, "admin@ankaravet.com")   # Varsa test admin e-postası


async def main():
    await run_migration()

if __name__ == "__main__":
    print("Veritabanı seeding script'i başlatılıyor...")
    asyncio.run(main())
    print("\nScript tamamlandı.")
