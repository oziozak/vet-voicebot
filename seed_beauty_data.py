"""
Beauty salon seed data script

This script:
1. Creates a demo beauty salon clinic
2. Creates beauty services
3. Creates flat prices per service
4. Creates an admin user

Usage:
python seed_beauty_data.py
"""

import asyncio
import sys
from datetime import time
from sqlalchemy import select

from database import (
    SessionLocal,
    Clinic,
    User,
    Service,
    ClinicServicePrice,
)


async def seed_data():
    async with SessionLocal() as db:
        print("🚀 Beauty salon seed data is being created...\n")

        # ============================================================================
        # 1. CLINIC
        # ============================================================================
        print("📍 1/4: Creating clinic...")

        result = await db.execute(select(Clinic).where(Clinic.slug == "demo-kuafor"))
        demo_clinic = result.scalars().first()

        if demo_clinic:
            print("   ⚠️ demo-kuafor clinic already exists, skipping...")
        else:
            clinic_data = {
                "slug": "demo-kuafor",
                "name": "Demo Kuafor Salonu",
                "google_calendar_id": "REPLACE_WITH_REAL_CALENDAR",
                "phone_number": "+90XXXXXXXXXX",
                "timezone": "Europe/Istanbul",
                "working_hours_start": time(9, 0),
                "working_hours_end": time(20, 0),
                "appointment_duration_minutes": 30,
                "emergency_phone_number": None,
                "email": "demo@kuafor.com",
                "address": "Istanbul",
                "is_active": True,
                "business_type": "beauty",
            }

            demo_clinic = Clinic(**clinic_data)
            db.add(demo_clinic)
            await db.commit()
            await db.refresh(demo_clinic)
            print("   ✅ Demo Kuafor Salonu created")

        # ============================================================================
        # 2. SERVICES
        # ============================================================================
        print("\n📋 2/4: Creating services...")

        services_data = [
            {"service_name": "Sac Kesimi (Erkek)", "category": "Sac", "description": "Erkek sac kesimi"},
            {"service_name": "Sac Kesimi (Kadin)", "category": "Sac", "description": "Kadin sac kesimi"},
            {"service_name": "Sac Boyama", "category": "Sac", "description": "Sac boyama hizmeti"},
            {"service_name": "Fon", "category": "Sac", "description": "Fon cekim hizmeti"},
            {"service_name": "Manikur", "category": "Tirnak", "description": "El bakimi ve tirnak susleme"},
            {"service_name": "Pedikur", "category": "Tirnak", "description": "Ayak bakimi"},
            {"service_name": "Agda", "category": "Vucut", "description": "Agda hizmeti"},
            {"service_name": "Cilt Bakimi", "category": "Cilt", "description": "Yuz cilt bakimi"},
            {"service_name": "Kas Dizayni", "category": "Yuz", "description": "Kas sekillendirme"},
            {"service_name": "Sakal Tirasi", "category": "Erkek", "description": "Sakal tirasi ve bakimi"},
        ]

        # Create services if they don't exist
        created_services = 0
        for service_data in services_data:
            result = await db.execute(
                select(Service).where(Service.service_name == service_data["service_name"])
            )
            existing_service = result.scalars().first()
            if existing_service:
                continue
            db.add(Service(**service_data))
            created_services += 1

        if created_services:
            await db.commit()
            print(f"   ✅ {created_services} services created")
        else:
            print("   ⚠️ Services already exist, skipping...")

        # Fetch services for pricing
        result = await db.execute(select(Service))
        services = result.scalars().all()
        service_by_name = {s.service_name: s for s in services}

        # ============================================================================
        # 3. PRICES (flat price column)
        # ============================================================================
        print("\n💰 3/4: Creating prices...")

        prices = {
            "Sac Kesimi (Erkek)": "250 TL",
            "Sac Kesimi (Kadin)": "500 TL",
            "Sac Boyama": "800 TL",
            "Fon": "200 TL",
            "Manikur": "300 TL",
            "Pedikur": "350 TL",
            "Agda": "400 TL",
            "Cilt Bakimi": "600 TL",
            "Kas Dizayni": "150 TL",
            "Sakal Tirasi": "200 TL",
        }

        created_prices = 0
        for service_name, price_value in prices.items():
            service = service_by_name.get(service_name)
            if not service:
                continue

            result = await db.execute(
                select(ClinicServicePrice).where(
                    ClinicServicePrice.clinic_id == demo_clinic.id,
                    ClinicServicePrice.service_id == service.id,
                )
            )
            existing_price = result.scalars().first()
            if existing_price:
                continue

            db.add(
                ClinicServicePrice(
                    clinic_id=demo_clinic.id,
                    service_id=service.id,
                    price=price_value,
                )
            )
            created_prices += 1

        if created_prices:
            await db.commit()
            print(f"   ✅ {created_prices} price records created")
        else:
            print("   ⚠️ Prices already exist, skipping...")

        # ============================================================================
        # 4. ADMIN USER
        # ============================================================================
        print("\n👤 4/4: Creating admin user...")

        result = await db.execute(select(User).where(User.email == "admin@demokuafor.com"))
        admin_user = result.scalars().first()

        if admin_user:
            print("   ⚠️ Admin user already exists, skipping...")
        else:
            admin_data = {
                "email": "admin@demokuafor.com",
                "full_name": "Salon Admin",
                "phone_number": "+90XXXXXXXXXX",
                "role": "admin",
                "clinic_id": demo_clinic.id,
                "is_verified": True,
            }

            user = User(
                **admin_data,
                hashed_password="$2b$12$dummy_hashed_password",
            )
            db.add(user)
            await db.commit()
            print("   ✅ Admin user created")

        print("\n" + "=" * 70)
        print("✅ BEAUTY SEED DATA CREATED SUCCESSFULLY!")
        print("=" * 70 + "\n")


if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("BEAUTY SALON SEED DATA")
    print("=" * 70 + "\n")

    try:
        asyncio.run(seed_data())
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
