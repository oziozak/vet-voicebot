"""
Multi-tenant test verisi oluşturma scripti

Bu script:
1. İki örnek klinik oluşturur (İstanbul ve Ankara)
2. Her klinik için admin kullanıcıları oluşturur
3. Hizmet kataloğunu oluşturur
4. Her klinik için farklı fiyatlar atar
5. Örnek müşteri ve hayvan verileri ekler

Kullanım:
python seed_multitenant_data.py
"""

import asyncio
import sys
from datetime import time
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

# Projen dosyalarını import et
from database import (
    SessionLocal,
    Clinic,
    User,
    Pet,
    Service,
    ClinicServicePrice
)


async def seed_data():
    """Test verilerini oluştur"""

    async with SessionLocal() as db:
        print("🚀 Multi-tenant test verisi oluşturuluyor...\n")

        # ============================================================================
        # 1. KLİNİKLER OLUŞTUR
        # ============================================================================
        print("📍 1/5: Klinikler oluşturuluyor...")

        # Mevcut klinikleri kontrol et
        result = await db.execute(select(Clinic))
        existing_clinics = result.unique().scalars().all()

        if existing_clinics:
            print(f"   ⚠️ Zaten {len(existing_clinics)} klinik mevcut, atlanıyor...")
        else:
            clinics_data = [
                {
                    "slug": "istanbul-vet",
                    "name": "İstanbul Veteriner Kliniği",
                    "google_calendar_id": "istanbul.vet@gmail.com",
                    "twilio_phone_number": "+905551234567",
                    "timezone": "Europe/Istanbul",
                    "working_hours_start": time(9, 0),
                    "working_hours_end": time(19, 0),
                    "appointment_duration_minutes": 30,
                    "emergency_phone_number": "+905551234568",
                    "email": "info@istanbulvet.com",
                    "address": "Kadıköy, İstanbul",
                    "is_active": True
                },
                {
                    "slug": "ankara-petclinic",
                    "name": "Ankara Pet Clinic",
                    "google_calendar_id": "ankara.pet@gmail.com",
                    "twilio_phone_number": "+905559876543",
                    "timezone": "Europe/Istanbul",
                    "working_hours_start": time(8, 0),
                    "working_hours_end": time(18, 0),
                    "appointment_duration_minutes": 45,
                    "emergency_phone_number": "+905559876544",
                    "email": "iletisim@ankarapet.com",
                    "address": "Çankaya, Ankara",
                    "is_active": True
                }
            ]

            for clinic_data in clinics_data:
                clinic = Clinic(**clinic_data)
                db.add(clinic)
                print(f"   ✅ {clinic_data['name']} oluşturuldu")

            await db.commit()

        # Klinikleri yeniden çek
        result = await db.execute(select(Clinic))
        clinics = result.unique().scalars().all()
        clinic_dict = {c.slug: c for c in clinics}

        print(f"   📊 Toplam {len(clinics)} klinik sistemde\n")

        # ============================================================================
        # 2. HİZMET KATALOĞU OLUŞTUR
        # ============================================================================
        print("📋 2/5: Hizmet kataloğu oluşturuluyor...")

        result = await db.execute(select(Service))
        existing_services = result.unique().scalars().all()

        if existing_services:
            print(f"   ⚠️ Zaten {len(existing_services)} hizmet mevcut, atlanıyor...")
        else:
            services_data = [
                {"service_name": "Genel Muayene", "category": "Muayene", "description": "Rutin sağlık kontrolü"},
                {"service_name": "Kuduz Aşısı", "category": "Aşı", "description": "Yıllık kuduz aşısı"},
                {"service_name": "Karma Aşı", "category": "Aşı", "description": "5'li veya 7'li karma aşı"},
                {"service_name": "Röntgen", "category": "Görüntüleme", "description": "X-ray çekimi"},
                {"service_name": "Ultrason", "category": "Görüntüleme", "description": "USG görüntüleme"},
                {"service_name": "Kan Tahlili", "category": "Laboratuvar", "description": "Tam kan sayımı"},
                {"service_name": "Kısırlaştırma (Dişi)", "category": "Cerrahi", "description": "Ovariohisterektomi"},
                {"service_name": "Kısırlaştırma (Erkek)", "category": "Cerrahi", "description": "Kastrasyon"},
                {"service_name": "Diş Temizliği", "category": "Diş Bakımı", "description": "Ultrasonik diş temizliği"},
                {"service_name": "Pansuman", "category": "Tedavi", "description": "Yara bakımı"},
            ]

            for service_data in services_data:
                service = Service(**service_data)
                db.add(service)
                print(f"   ✅ {service_data['service_name']} eklendi")

            await db.commit()

        # Servisleri yeniden çek
        result = await db.execute(select(Service))
        services = result.unique().scalars().all()
        print(f"   📊 Toplam {len(services)} hizmet kataloğa eklendi\n")

        # ============================================================================
        # 3. HER KLİNİK İÇİN FİYATLAR OLUŞTUR
        # ============================================================================
        print("💰 3/5: Klinik bazlı fiyatlar oluşturuluyor...")

        result = await db.execute(select(ClinicServicePrice))
        existing_prices = result.unique().scalars().all()

        if existing_prices:
            print(f"   ⚠️ Zaten {len(existing_prices)} fiyat kaydı mevcut, atlanıyor...")
        else:
            # İstanbul Kliniği fiyatları (daha yüksek)
            istanbul_prices = {
                "Genel Muayene": ("250 TL", "300 TL", "200 TL", "250 TL", "200 TL", "350 TL"),
                "Kuduz Aşısı": ("150 TL", "150 TL", "150 TL", "150 TL", "150 TL", "200 TL"),
                "Karma Aşı": ("200 TL", "200 TL", "180 TL", "180 TL", "180 TL", "220 TL"),
                "Röntgen": ("400 TL", "500 TL", "350 TL", "400 TL", "350 TL", "600 TL"),
                "Ultrason": ("500 TL", "600 TL", "450 TL", "500 TL", "450 TL", "700 TL"),
                "Kan Tahlili": ("300 TL", "350 TL", "250 TL", "300 TL", "250 TL", "400 TL"),
                "Kısırlaştırma (Dişi)": ("1500 TL", "1800 TL", "1200 TL", "1400 TL", "1200 TL", "2000 TL"),
                "Kısırlaştırma (Erkek)": ("1000 TL", "1200 TL", "800 TL", "900 TL", "800 TL", "1300 TL"),
                "Diş Temizliği": ("600 TL", "700 TL", "500 TL", "600 TL", "500 TL", "800 TL"),
                "Pansuman": ("100 TL", "150 TL", "80 TL", "100 TL", "80 TL", "120 TL"),
            }

            # Ankara Kliniği fiyatları (daha düşük)
            ankara_prices = {
                "Genel Muayene": ("200 TL", "250 TL", "150 TL", "200 TL", "150 TL", "280 TL"),
                "Kuduz Aşısı": ("120 TL", "120 TL", "120 TL", "120 TL", "120 TL", "150 TL"),
                "Karma Aşı": ("180 TL", "180 TL", "160 TL", "160 TL", "160 TL", "200 TL"),
                "Röntgen": ("350 TL", "400 TL", "300 TL", "350 TL", "300 TL", "500 TL"),
                "Ultrason": ("400 TL", "500 TL", "350 TL", "400 TL", "350 TL", "600 TL"),
                "Kan Tahlili": ("250 TL", "300 TL", "200 TL", "250 TL", "200 TL", "350 TL"),
                "Kısırlaştırma (Dişi)": ("1200 TL", "1500 TL", "1000 TL", "1200 TL", "1000 TL", "1700 TL"),
                "Kısırlaştırma (Erkek)": ("800 TL", "1000 TL", "700 TL", "800 TL", "700 TL", "1100 TL"),
                "Diş Temizliği": ("500 TL", "600 TL", "400 TL", "500 TL", "400 TL", "700 TL"),
                "Pansuman": ("80 TL", "120 TL", "60 TL", "80 TL", "60 TL", "100 TL"),
            }

            clinic_prices_map = {
                "istanbul-vet": istanbul_prices,
                "ankara-petclinic": ankara_prices
            }

            for clinic in clinics:
                prices = clinic_prices_map.get(clinic.slug, {})
                for service in services:
                    if service.service_name in prices:
                        price_tuple = prices[service.service_name]
                        price_record = ClinicServicePrice(
                            clinic_id=clinic.id,
                            service_id=service.id,
                            price_for_cats=price_tuple[0],
                            price_for_dogs=price_tuple[1],
                            price_for_birds=price_tuple[2],
                            price_for_reptilians=price_tuple[3],
                            price_for_rodents=price_tuple[4],
                            price_for_exotic_animals=price_tuple[5]
                        )
                        db.add(price_record)

                print(f"   ✅ {clinic.name} için fiyatlar eklendi")

            await db.commit()
            print(f"   📊 Toplam {len(clinics) * len(services)} fiyat kaydı oluşturuldu\n")

        # ============================================================================
        # 4. KULLANICILAR OLUŞTUR
        # ============================================================================
        print("👥 4/5: Kullanıcılar oluşturuluyor...")

        result = await db.execute(select(User))
        existing_users = result.unique().scalars().all()

        if existing_users:
            print(f"   ⚠️ Zaten {len(existing_users)} kullanıcı mevcut, atlanıyor...")
        else:
            users_data = [
                # İstanbul kliniği kullanıcıları
                {
                    "email": "admin@istanbulvet.com",
                    "full_name": "Ahmet Yılmaz",
                    "phone_number": "+905551111111",
                    "role": "admin",
                    "clinic_id": clinic_dict["istanbul-vet"].id,
                    "is_verified": True
                },
                {
                    "email": "personel@istanbulvet.com",
                    "full_name": "Zeynep Kaya",
                    "phone_number": "+905551111112",
                    "role": "personel",
                    "clinic_id": clinic_dict["istanbul-vet"].id,
                    "is_verified": True
                },
                {
                    "email": "musteri1@example.com",
                    "full_name": "Mehmet Demir",
                    "phone_number": "+905551111113",
                    "role": "customer",
                    "clinic_id": clinic_dict["istanbul-vet"].id,
                    "is_verified": True
                },
                {
                    "email": "musteri2@example.com",
                    "full_name": "Ayşe Öztürk",
                    "phone_number": "+905551111114",
                    "role": "customer",
                    "clinic_id": clinic_dict["istanbul-vet"].id,
                    "is_verified": True
                },

                # Ankara kliniği kullanıcıları
                {
                    "email": "admin@ankarapet.com",
                    "full_name": "Can Arslan",
                    "phone_number": "+905552222221",
                    "role": "admin",
                    "clinic_id": clinic_dict["ankara-petclinic"].id,
                    "is_verified": True
                },
                {
                    "email": "personel@ankarapet.com",
                    "full_name": "Elif Şahin",
                    "phone_number": "+905552222222",
                    "role": "personel",
                    "clinic_id": clinic_dict["ankara-petclinic"].id,
                    "is_verified": True
                },
                {
                    "email": "musteri3@example.com",
                    "full_name": "Ali Yıldız",
                    "phone_number": "+905552222223",
                    "role": "customer",
                    "clinic_id": clinic_dict["ankara-petclinic"].id,
                    "is_verified": True
                },
            ]

            for user_data in users_data:
                # Not: Gerçek bir sistemde şifreleri hash'lemeniz gerekir
                user = User(
                    **user_data,
                    hashed_password="$2b$12$dummy_hashed_password"  # Placeholder
                )
                db.add(user)
                print(f"   ✅ {user_data['full_name']} ({user_data['role']}) - {user_data['email']}")

            await db.commit()
            print(f"   📊 Toplam {len(users_data)} kullanıcı oluşturuldu\n")

        # ============================================================================
        # 5. ÖRNEK HAYVANLAR OLUŞTUR
        # ============================================================================
        print("🐾 5/5: Örnek hayvanlar oluşturuluyor...")

        result = await db.execute(select(Pet))
        existing_pets = result.unique().scalars().all()

        if existing_pets:
            print(f"   ⚠️ Zaten {len(existing_pets)} hayvan kaydı mevcut, atlanıyor...")
        else:
            # Kullanıcıları yeniden çek
            result = await db.execute(select(User).filter(User.role == "customer"))
            customers = result.unique().scalars().all()

            if customers:
                pets_data = [
                    # İstanbul kliniği hayvanları
                    {"pet_name": "Minnoş", "species": "kedi", "breed": "Tekir", "age": 3},
                    {"pet_name": "Karabaş", "species": "köpek", "breed": "Golden Retriever", "age": 5},
                    {"pet_name": "Cıvıl", "species": "kuş", "breed": "Muhabbet Kuşu", "age": 2},
                    {"pet_name": "Pamuk", "species": "kedi", "breed": "Van Kedisi", "age": 1},

                    # Ankara kliniği hayvanları
                    {"pet_name": "Rocky", "species": "köpek", "breed": "Alman Çoban Köpeği", "age": 4},
                    {"pet_name": "Sarı", "species": "kedi", "breed": "Ankara Kedisi", "age": 2},
                    {"pet_name": "Tweety", "species": "kuş", "breed": "Kanarya", "age": 1},
                ]

                # Her müşteriye rastgele hayvanlar ata
                for idx, customer in enumerate(customers):
                    if idx < len(pets_data):
                        pet_data = pets_data[idx]
                        pet = Pet(
                            **pet_data,
                            user_id=customer.id,
                            clinic_id=customer.clinic_id
                        )
                        db.add(pet)
                        clinic_name = next(c.name for c in clinics if c.id == customer.clinic_id)
                        print(
                            f"   ✅ {pet_data['pet_name']} ({pet_data['species']}) - {customer.full_name} ({clinic_name})")

                await db.commit()
                print(f"   📊 Toplam {min(len(customers), len(pets_data))} hayvan kaydı oluşturuldu\n")
            else:
                print("   ⚠️ Müşteri bulunamadı, hayvan ekleme atlandı\n")

        # ============================================================================
        # ÖZET
        # ============================================================================
        print("=" * 70)
        print("✅ TEST VERİSİ BAŞARIYLA OLUŞTURULDU!")
        print("=" * 70)

        # Son istatistikler
        result = await db.execute(select(Clinic))
        total_clinics = len(result.scalars().all())

        result = await db.execute(select(Service))
        total_services = len(result.scalars().all())

        result = await db.execute(select(ClinicServicePrice))
        total_prices = len(result.scalars().all())

        result = await db.execute(select(User))
        total_users = len(result.unique().scalars().all())

        result = await db.execute(select(Pet))
        total_pets = len(result.scalars().all())

        print(f"\n📊 SİSTEM İSTATİSTİKLERİ:")
        print(f"   🏥 Klinikler: {total_clinics}")
        print(f"   📋 Hizmetler: {total_services}")
        print(f"   💰 Fiyat Kayıtları: {total_prices}")
        print(f"   👥 Kullanıcılar: {total_users}")
        print(f"   🐾 Hayvanlar: {total_pets}")

        print(f"\n🔐 GİRİŞ BİLGİLERİ:")
        print(f"\n   İstanbul Veteriner Kliniği:")
        print(f"   • Admin: admin@istanbulvet.com")
        print(f"   • Personel: personel@istanbulvet.com")
        print(f"   • URL: http://localhost:8000/clinic/istanbul-vet/dashboard")

        print(f"\n   Ankara Pet Clinic:")
        print(f"   • Admin: admin@ankarapet.com")
        print(f"   • Personel: personel@ankarapet.com")
        print(f"   • URL: http://localhost:8000/clinic/ankara-petclinic/dashboard")

        print(f"\n⚠️  NOT: Tüm kullanıcıların şifreleri henüz ayarlanmadı.")
        print(f"    Google OAuth ile giriş yapabilir veya şifre sıfırlama kullanabilirsiniz.")
        print("=" * 70 + "\n")


if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("MULTI-TENANT TEST VERİSİ OLUŞTURMA")
    print("=" * 70 + "\n")

    try:
        asyncio.run(seed_data())
    except Exception as e:
        print(f"\n❌ HATA: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)