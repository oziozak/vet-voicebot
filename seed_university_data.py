"""
seed_university_data.py — Seed a university_vet clinic with test vets and availability slots.

Usage:
    python seed_university_data.py          # seed
    python seed_university_data.py --revert # remove seeded data
"""

import asyncio
import datetime
import sys
import uuid

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    Clinic,
    SessionLocal,
    User,
    Vet,
    VetAvailabilitySlot,
)

CLINIC_SLUG = "istanbul-universitesi-vet"
CLINIC_NAME = "İstanbul Üniversitesi Veteriner Kliniği"
CLINIC_PHONE = "+902121234567"
CLINIC_CALENDAR = "university_vet_test@group.calendar.google.com"
SEED_USER_PASSWORD_HASH = "$2b$12$dummy_hashed_password"

VETS = [
    {
        "full_name": "Prof. Dr. Ayşe Kaya",
        "title": "Prof. Dr.",
        "specialty": "İç Hastalıklar",
        "bio": "20 yıllık deneyimli iç hastalıklar uzmanı.",
        "email": "ayse.kaya@univ-vet.edu.tr",
        "phone": "+905301111111",
    },
    {
        "full_name": "Doç. Dr. Mehmet Yılmaz",
        "title": "Doç. Dr.",
        "specialty": "Cerrahi",
        "bio": "Küçük hayvan cerrahisi alanında uzman.",
        "email": "mehmet.yilmaz@univ-vet.edu.tr",
        "phone": "+905302222222",
    },
    {
        "full_name": "Dr. Fatma Şahin",
        "title": "Dr.",
        "specialty": "Dermatoloji",
        "bio": "Deri hastalıkları ve alerji konusunda uzman.",
        "email": "fatma.sahin@univ-vet.edu.tr",
        "phone": "+905303333333",
    },
    {
        "full_name": "Dr. Ali Demir",
        "title": "Dr.",
        "specialty": "Kardiyoloji",
        "bio": "Veteriner kardiyoloji alanında çalışmalar yürütmektedir.",
        "email": "ali.demir@univ-vet.edu.tr",
        "phone": "+905304444444",
    },
    {
        "full_name": "Dr. Zeynep Arslan",
        "title": "Dr.",
        "specialty": "Nöroloji",
        "bio": "Nörolojik hastalıklar ve rehabilitasyon uzmanı.",
        "email": "zeynep.arslan@univ-vet.edu.tr",
        "phone": "+905305555555",
    },
]


async def _get_or_create_vet_user(db: AsyncSession, clinic_id: int, vet_data: dict) -> User | None:
    """Create/find a user account for a vet and keep it aligned with clinic + role."""
    result = await db.execute(select(User).where(User.email == vet_data["email"]))
    user = result.unique().scalar_one_or_none()

    if not user:
        user = User(
            email=vet_data["email"],
            full_name=vet_data["full_name"],
            phone_number=vet_data["phone"],
            role="personel",
            clinic_id=clinic_id,
            is_verified=True,
            hashed_password=SEED_USER_PASSWORD_HASH,
        )
        db.add(user)
        await db.flush()
        print(f"  ✅ Vet user oluşturuldu: {user.email}")
        return user

    if user.clinic_id is not None and user.clinic_id != clinic_id:
        print(
            f"  ⚠️ Kullanıcı farklı kliniğe bağlı ({user.email}, clinic_id={user.clinic_id}). "
            "Bu kullanıcıyla vet linki yapılmadı."
        )
        return None

    updated = False
    if user.clinic_id is None:
        user.clinic_id = clinic_id
        updated = True
    if user.role != "personel":
        user.role = "personel"
        updated = True
    if not user.full_name:
        user.full_name = vet_data["full_name"]
        updated = True
    if not user.phone_number and vet_data["phone"]:
        user.phone_number = vet_data["phone"]
        updated = True
    if not user.is_verified:
        user.is_verified = True
        updated = True
    if not user.hashed_password:
        user.hashed_password = SEED_USER_PASSWORD_HASH
        updated = True

    if updated:
        print(f"  🔄 Vet user güncellendi: {user.email}")

    return user


def _generate_slots(
    vet_id: uuid.UUID,
    clinic_id: int,
    days_ahead: int = 14,
    slots_per_day: int = 4,
) -> list[VetAvailabilitySlot]:
    """Generate `slots_per_day` 30-min slots per working day for the next `days_ahead` days."""
    slots = []
    slot_times = [
        datetime.time(9, 0),
        datetime.time(10, 0),
        datetime.time(11, 0),
        datetime.time(14, 0),
    ]
    tz = datetime.timezone.utc

    today = datetime.date.today()
    for day_offset in range(1, days_ahead + 1):
        date = today + datetime.timedelta(days=day_offset)
        if date.weekday() >= 5:  # skip weekends
            continue
        for t in slot_times[:slots_per_day]:
            start_at = datetime.datetime.combine(date, t, tzinfo=tz)
            end_at = start_at + datetime.timedelta(minutes=30)
            slots.append(
                VetAvailabilitySlot(
                    id=uuid.uuid4(),
                    clinic_id=clinic_id,
                    vet_id=vet_id,
                    start_at=start_at,
                    end_at=end_at,
                    status="available",
                )
            )
    return slots


def _normalize_slot_dt(value: datetime.datetime) -> datetime.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)


def _slot_key(start_at: datetime.datetime, end_at: datetime.datetime) -> tuple[str, str]:
    return (_normalize_slot_dt(start_at).isoformat(), _normalize_slot_dt(end_at).isoformat())


async def _top_up_future_slots(
    db: AsyncSession,
    *,
    vet_id: uuid.UUID,
    clinic_id: int,
    days_ahead: int = 14,
    slots_per_day: int = 4,
) -> int:
    """Add missing future slots for a vet without duplicating existing ones."""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    future_window_end = now_utc + datetime.timedelta(days=days_ahead + 1)

    existing_result = await db.execute(
        select(VetAvailabilitySlot).where(
            VetAvailabilitySlot.clinic_id == clinic_id,
            VetAvailabilitySlot.vet_id == vet_id,
            VetAvailabilitySlot.start_at >= now_utc,
            VetAvailabilitySlot.start_at < future_window_end,
        )
    )
    existing_slots = existing_result.scalars().all()
    existing_ranges = {_slot_key(slot.start_at, slot.end_at) for slot in existing_slots}

    created = 0
    for slot in _generate_slots(vet_id, clinic_id, days_ahead=days_ahead, slots_per_day=slots_per_day):
        if _slot_key(slot.start_at, slot.end_at) in existing_ranges:
            continue
        db.add(slot)
        created += 1

    return created


async def seed(db: AsyncSession) -> None:
    # Get or create clinic
    result = await db.execute(select(Clinic).where(Clinic.slug == CLINIC_SLUG))
    clinic = result.unique().scalar_one_or_none()

    if not clinic:
        clinic = Clinic(
            slug=CLINIC_SLUG,
            name=CLINIC_NAME,
            phone_number=CLINIC_PHONE,
            google_calendar_id=CLINIC_CALENDAR,
            business_type="university_vet",
            timezone="Europe/Istanbul",
            working_hours_start=datetime.time(9, 0),
            working_hours_end=datetime.time(17, 0),
            appointment_duration_minutes=30,
            is_active=True,
        )
        db.add(clinic)
        await db.flush()  # get clinic.id
        print(f"✅ Klinik oluşturuldu: {CLINIC_NAME} (id={clinic.id})")
    else:
        print(f"ℹ️  Klinik zaten mevcut: {CLINIC_NAME} (id={clinic.id})")

    # Create vets and slots
    for vet_data in VETS:
        vet_user = await _get_or_create_vet_user(db, clinic.id, vet_data)

        result = await db.execute(
            select(Vet).where(
                Vet.clinic_id == clinic.id,
                Vet.email == vet_data["email"],
            )
        )
        vet = result.unique().scalar_one_or_none()

        if not vet:
            vet = Vet(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                user_id=vet_user.id if vet_user else None,
                full_name=vet_data["full_name"],
                title=vet_data["title"],
                specialty=vet_data["specialty"],
                bio=vet_data["bio"],
                email=vet_data["email"],
                phone=vet_data["phone"],
                is_active=True,
                is_public=True,
            )
            db.add(vet)
            await db.flush()
        else:
            if vet_user:
                if vet.user_id is None:
                    vet.user_id = vet_user.id
                    print(f"  🔗 Veteriner kullanıcıya bağlandı: {vet.full_name} -> {vet_user.email}")
                elif vet.user_id != vet_user.id:
                    print(
                        f"  ⚠️ Veteriner farklı kullanıcıya bağlı ({vet.full_name}, user_id={vet.user_id}). "
                        "Mevcut bağ korunuyor."
                    )

        created_slots = await _top_up_future_slots(db, vet_id=vet.id, clinic_id=clinic.id)
        if created_slots:
            print(f"  ✅ Veteriner: {vet.full_name} — {created_slots} ileri tarihli slot oluşturuldu")
        else:
            print(f"  ℹ️  Veteriner hazir: {vet.full_name} — mevcut ileri tarihli slotlar korundu")

    await db.commit()
    print("\n🎉 Seed tamamlandı.")


async def revert(db: AsyncSession) -> None:
    result = await db.execute(select(Clinic).where(Clinic.slug == CLINIC_SLUG))
    clinic = result.unique().scalar_one_or_none()
    if not clinic:
        print("ℹ️  Klinik bulunamadı — revert gerekli değil.")
        return

    # Delete slots → vets → users -> clinic
    vet_result = await db.execute(select(Vet).where(Vet.clinic_id == clinic.id))
    vets = vet_result.scalars().all()
    for vet in vets:
        await db.execute(delete(VetAvailabilitySlot).where(VetAvailabilitySlot.vet_id == vet.id))
    await db.execute(delete(Vet).where(Vet.clinic_id == clinic.id))

    # Clinic'e bağlı kullanıcılar (vet user hesapları dahil) detached edilmeli,
    # aksi halde clinic silme FK hatasına düşebilir.
    user_result = await db.execute(select(User).where(User.clinic_id == clinic.id))
    clinic_users = user_result.scalars().all()
    for user in clinic_users:
        user.clinic_id = None
    if clinic_users:
        print(f"ℹ️  {len(clinic_users)} kullanıcı klinikten ayrıldı (clinic_id -> NULL).")

    await db.delete(clinic)
    await db.commit()
    print(f"✅ Revert tamamlandı: {CLINIC_NAME} silindi.")


async def main() -> None:
    # Schema should be managed by Alembic, not metadata.create_all().
    async with SessionLocal() as db:
        if "--revert" in sys.argv:
            await revert(db)
        else:
            await seed(db)


if __name__ == "__main__":
    asyncio.run(main())
