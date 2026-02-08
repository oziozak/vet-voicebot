# DOSYA: database.py (MULTI-TENANT - TAM DÜZELTİLMİŞ HAL)

from dotenv import load_dotenv
from fastapi import Depends
import re
import sqlalchemy as sa
from pydantic import EmailStr
from sqlalchemy import (
    create_engine, Column, Integer, String, ForeignKey, Boolean,
    func, select, MetaData, text, insert, Table, DateTime, Time
)
from sqlalchemy.orm import sessionmaker, relationship, declarative_base, Mapped, mapped_column, selectinload
from typing import List, Optional, Dict, Any
from settings import settings
import logging
import asyncio
import datetime
from schemas import ClinicCtx
from fastapi_users.db import SQLAlchemyBaseUserTableUUID, SQLAlchemyBaseOAuthAccountTableUUID
from fastapi_users.db import SQLAlchemyUserDatabase
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.types import UUID
from utils import _normalize_e164
import uuid

logger = logging.getLogger(__name__)
load_dotenv()


def _create_engine():
    """
    Create the async database engine with proper connection pooling.
    
    Pool settings (configurable via environment variables):
    - DB_POOL_SIZE: Number of connections to keep open (default 20)
    - DB_MAX_OVERFLOW: Extra connections allowed during traffic spikes (default 10)
    - DB_POOL_RECYCLE: Refresh connections after N seconds (default 1800 = 30 min)
    - DB_POOL_TIMEOUT: Wait time for available connection (default 30 sec)
    """
    database_url = settings.DATABASE_URL
    
    # SQLite doesn't support connection pooling the same way
    if "sqlite" in database_url:
        logger.info("Using SQLite database (limited pooling)")
        return create_async_engine(
            database_url,
            echo=settings.DEBUG,  # Log SQL queries in debug mode
            pool_pre_ping=True,
        )
    
    # PostgreSQL and other databases: full connection pooling
    logger.info(
        f"Creating database engine with connection pooling: "
        f"pool_size={settings.DB_POOL_SIZE}, max_overflow={settings.DB_MAX_OVERFLOW}, "
        f"pool_recycle={settings.DB_POOL_RECYCLE}s"
    )
    return create_async_engine(
        database_url,
        echo=settings.DEBUG,  # Log SQL queries in debug mode
        # Connection pool settings (from environment)
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,    # Check if connection is alive before using
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        # Connection health settings for PostgreSQL
        connect_args={
            "command_timeout": 60,     # Query timeout in seconds
            "server_settings": {
                "statement_timeout": "60000",  # 60 second statement timeout (milliseconds)
            }
        } if "postgresql" in database_url else {},
    )


engine = _create_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()
metadata = MetaData()

idempotency = Table(
    "idempotency_keys", Base.metadata,
    Column("key", String, primary_key=True),
    Column("created_at", DateTime, server_default=text("CURRENT_TIMESTAMP"))
)


class OAuthAccount(SQLAlchemyBaseOAuthAccountTableUUID, Base):
    __tablename__ = "oauth_accounts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="cascade"),
        nullable=False
    )
    user: Mapped["User"] = relationship("User", back_populates="oauth_accounts")


class Clinic(Base):
    """🏥 Her klinik kendi ayarlarını tutuyor"""
    __tablename__ = "clinics"

    id = Column(Integer, primary_key=True)
    slug = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False, unique=True)

    # Google Calendar ayarları
    google_calendar_id = Column(String, nullable=False, unique=True)

    # Telefon ayarları (tenant çözümleme için)
    phone_number = Column(String, nullable=False, unique=True)

    # Çalışma saatleri
    timezone = Column(String, nullable=False, default="Europe/Istanbul")
    working_hours_start = Column(Time, nullable=False, default=datetime.time(9, 0))
    working_hours_end = Column(Time, nullable=False, default=datetime.time(18, 0))
    appointment_duration_minutes = Column(Integer, nullable=False, default=30)

    # İletişim bilgileri
    emergency_phone_number = Column(String, nullable=True)
<<<<<<< HEAD
    owner_phone = Column(String, nullable=True)  # Callback notification target for beauty salons
=======
    owner_phone = Column(String, nullable=True)
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
    email = Column(String, nullable=True)
    address = Column(String, nullable=True)

    # Durum
    is_active = Column(Boolean, nullable=False, default=True)
    business_type = Column(String, nullable=False, default="vet", server_default="vet")

    # Zaman damgası
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))

    # İlişkiler
    users = relationship("User", back_populates="clinic")
    service_prices = relationship("ClinicServicePrice", back_populates="clinic", cascade="all, delete-orphan")


class User(SQLAlchemyBaseUserTableUUID, Base):
    """👤 Kullanıcılar (personel + müşteriler)"""
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(sa.String(length=320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(sa.String(length=1024), nullable=True)
    is_active: Mapped[bool] = mapped_column(sa.Boolean, default=True, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(sa.Boolean, default=False, nullable=False)
    is_verified: Mapped[bool] = mapped_column(sa.Boolean, default=False, nullable=False)

    full_name = Column(String, nullable=True)
    phone_number = Column(String, nullable=True, index=True)  # ✅ unique kaldırıldı

    # 🔑 Roller:
    # "superadmin" - Tüm klinikleri yönetebilir
    # "admin" - Kendi kliniğini yönetebilir
    # "personel" - Randevu vs görebilir
    # "customer" - Sadece kendi verilerini görebilir
    role = Column(String, nullable=False, default="customer")

    # 🔑 Her kullanıcı bir kliniğe bağlı (superadmin hariç)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True)

    # İlişkiler
    clinic = relationship("Clinic", back_populates="users")
    pets = relationship("Pet", back_populates="owner", cascade="all, delete-orphan")
    oauth_accounts: Mapped[List["OAuthAccount"]] = relationship(
        "OAuthAccount",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="joined"
    )

    # Long-term conversation summaries
    conversation_logs: Mapped[List["ConversationLog"]] = relationship(
        "ConversationLog",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Pet(Base):
    """🐾 Hayvanlar - Kliniğe bağlı"""
    __tablename__ = "pets"

    id = Column(Integer, primary_key=True, index=True)
    pet_name = Column(String, nullable=False)
    species = Column(String)
    breed = Column(String, nullable=True)
    age = Column(Integer, nullable=True)

    # İlişkiler
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    owner = relationship("User", back_populates="pets")

    # 🔑 Hangi klinikte kayıtlı
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)

    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))


class Service(Base):
    """📋 Hizmet Kataloğu (sadece isimler - FİYAT YOK!)"""
    __tablename__ = "services"

    id = Column(Integer, primary_key=True, index=True)
    service_name = Column(String, unique=True, index=True, nullable=False)
    category = Column(String, nullable=True)  # Muayene, Aşı, Ameliyat vs.
    description = Column(String, nullable=True)

    # İlişkiler
    clinic_prices = relationship("ClinicServicePrice", back_populates="service")


class ClinicServicePrice(Base):
    """💰 Her Kliniğin Her Hizmet için Özel Fiyatları"""
    __tablename__ = "clinic_service_prices"

    id = Column(Integer, primary_key=True)

    # Hangi klinik, hangi hizmet
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=False)

    # Hayvan türüne göre fiyatlar
    price_for_cats = Column(String, nullable=True)
    price_for_dogs = Column(String, nullable=True)
    price_for_birds = Column(String, nullable=True)
    price_for_reptilians = Column(String, nullable=True)
    price_for_rodents = Column(String, nullable=True)
    price_for_exotic_animals = Column(String, nullable=True)
    price = Column(String, nullable=True)  # Flat price for non-vet businesses (beauty salons etc.)

    # Her klinik+hizmet kombinasyonu benzersiz olmalı
    __table_args__ = (
        sa.UniqueConstraint('clinic_id', 'service_id', name='unique_clinic_service'),
    )

    # İlişkiler
    clinic = relationship("Clinic", back_populates="service_prices")
    service = relationship("Service", back_populates="clinic_prices")


class Vet(Base):
    """🩺 Veteriner hekimler — university_vet klinikleri için"""
    __tablename__ = "vets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), unique=True, nullable=True)  # linked FastAPI-Users account
    full_name = Column(String, nullable=False)
    title = Column(String, nullable=True)       # e.g. "Dr.", "Prof. Dr."
    specialty = Column(String, nullable=True)
    bio = Column(String, nullable=True)
    photo_path = Column(String, nullable=True)  # Supabase Storage path
    phone = Column(String, nullable=True)
    email = Column(String, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    is_public = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"), onupdate=datetime.datetime.utcnow)

    clinic = relationship("Clinic")
    slots = relationship("VetAvailabilitySlot", back_populates="vet")


class VetAvailabilitySlot(Base):
    """🗓️ Veteriner müsaitlik slotları"""
    __tablename__ = "vet_availability_slots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
    vet_id = Column(UUID(as_uuid=True), ForeignKey("vets.id"), nullable=False)
    start_at = Column(DateTime(timezone=True), nullable=False)
    end_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, default="available")  # available|booked|blocked|cancelled
    created_by = Column(UUID(as_uuid=True), nullable=True)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"), onupdate=datetime.datetime.utcnow)

    vet = relationship("Vet", back_populates="slots")
    clinic = relationship("Clinic")

    __table_args__ = (
        sa.CheckConstraint("end_at > start_at", name="ck_slot_end_after_start"),
        # Overlap protection via exclusion constraint is added by Alembic migration (PG only).
    )


class RebookingToken(Base):
    """🔗 Tek kullanımlık randevu yenileme token'ları"""
    __tablename__ = "rebooking_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    jti = Column(String, unique=True, nullable=False, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=False)
    # No FK to users.id intentionally — tokens must survive user deletion
    patient_user_id = Column(UUID(as_uuid=True), nullable=False)
    preferred_vet_id = Column(UUID(as_uuid=True), ForeignKey("vets.id"), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))


class PendingNotification(Base):
    """📨 SMS/email retry kuyruğu"""
    __tablename__ = "pending_notifications"

    id = Column(Integer, primary_key=True)
    channel = Column(String, nullable=False)           # "sms" | "email"
    event_type = Column(String, nullable=False)         # e.g. "booking_confirmation"
    payload_json = Column(String, nullable=False)       # JSON string
    attempts = Column(Integer, nullable=False, server_default="0")
    next_retry_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, server_default="pending")  # pending|sent|failed
    created_at = Column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"))


class Appointment(Base):
    """📅 Randevular - Google Calendar ile senkronize"""
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)

    # Google Calendar ile senkronizasyon
    # Nullable because transaction-safe flow inserts with None first, then updates after Calendar event creation
    google_calendar_event_id = Column(String, nullable=True, unique=True, index=True)

    # Randevu detayları
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    pet_id = Column(Integer, ForeignKey("pets.id"), nullable=True)

    # Randevu bilgileri
    service_name = Column(String, nullable=True)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)

    # Kim oluşturdu
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    # Zaman damgası
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))

    # University vet flow — all nullable for backward compatibility
    vet_id = Column(UUID(as_uuid=True), ForeignKey("vets.id"), nullable=True)
    slot_id = Column(UUID(as_uuid=True), ForeignKey("vet_availability_slots.id"), nullable=True)
    # Uniqueness NOT enforced at ORM level — handled by partial indexes in migration
    status = Column(String, nullable=True, default=None)  # only university appointments use this
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by = Column(UUID(as_uuid=True), nullable=True)
    cancellation_reason = Column(String, nullable=True)

    # __table_args__: legacy (clinic_id, start_time) unique constraint removed.
    # Uniqueness is now enforced via partial indexes created by Alembic migration:
    #   uq_appt_legacy_clinic_start  — WHERE vet_id IS NULL
    #   uq_appt_university_clinic_vet_start — WHERE vet_id IS NOT NULL
    #   uq_appt_active_slot          — WHERE slot_id IS NOT NULL AND status NOT IN (...)

    # İlişkiler
    clinic = relationship("Clinic")
    user = relationship("User", foreign_keys=[user_id], lazy="joined")
    pet = relationship("Pet", lazy="joined")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    vet = relationship("Vet", foreign_keys=[vet_id])


class ConversationLog(Base):
    """🧠 Long-term memory summaries per user/call."""
    __tablename__ = "conversation_logs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    call_sid = Column(String, nullable=True, index=True)
    summary = Column(String, nullable=False)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))

    user: Mapped["User"] = relationship("User", back_populates="conversation_logs", lazy="joined")
    clinic: Mapped["Clinic"] = relationship("Clinic", lazy="joined")


class CallbackRequest(Base):
<<<<<<< HEAD
    """☎️ Callback requests when caller asks to speak with a human."""
=======
    """📞 Human handoff callback requests."""
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
    __tablename__ = "callback_requests"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    caller_phone = Column(String, nullable=True)
    caller_name = Column(String, nullable=True)
    reason = Column(String, nullable=True)
<<<<<<< HEAD
    status = Column(String, nullable=False, default="pending", server_default="pending")
=======
    status = Column(String, nullable=False, default="pending")
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))

    clinic = relationship("Clinic")


class CustomSQLAlchemyUserDatabase(SQLAlchemyUserDatabase[User, uuid.UUID]):
    async def add_oauth_account(self, user: User, create_dict: Dict[str, Any]):
        oauth_account = self.oauth_account_table(**create_dict)
        user.oauth_accounts.append(oauth_account)
        self.session.add(user)
        await self.session.commit()
        await self.session.refresh(user)


async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_async_session() -> AsyncSession:
    async with SessionLocal() as session:
        yield session


async def get_user_db(session: AsyncSession = Depends(get_async_session)):
    yield CustomSQLAlchemyUserDatabase(session, User, OAuthAccount)


# ============================================================================
# 🔧 MULTI-TENANT FONKSİYONLAR
# ============================================================================

async def get_service_price_for_clinic(
        db: AsyncSession,
        clinic_id: Optional[int],
        service_name: str,
        animal_column: str
) -> Optional[str]:
    """
    Belirli bir klinik için belirli bir hizmetin fiyatını döndürür
    clinic_id None ise default clinic için fiyat döndürür

    Örnek:
    price = await get_service_price_for_clinic(db, 1, "Genel Muayene", "price_for_cats")
    # -> "200 TL" (İstanbul kliniği için)
    """
    # Default clinic için clinic_id=1 kullan
    actual_clinic_id = clinic_id if clinic_id is not None else 1
    
    result = await db.execute(
        select(ClinicServicePrice)
        .join(Service)
        .filter(
            Service.service_name == service_name,
            ClinicServicePrice.clinic_id == actual_clinic_id
        )
    )
    price_record = result.scalar_one_or_none()

    if price_record:
        return getattr(price_record, animal_column, None)
    return None


async def get_all_service_names(db: AsyncSession) -> List[str]:
    """Tüm hizmet isimlerini döndürür (katalog)"""
    result = await db.execute(select(Service.service_name))
    return result.scalars().all()


async def get_service_price_flat(db: AsyncSession, clinic_id: Optional[int], service_name: str) -> Optional[str]:
    """Get flat price for a service (used by beauty salons — no animal type needed)."""
    actual_clinic_id = clinic_id if clinic_id is not None else 1

    result = await db.execute(
        select(ClinicServicePrice.price)
        .join(Service)
        .filter(
            Service.service_name == service_name,
            ClinicServicePrice.clinic_id == actual_clinic_id
        )
    )
    return result.scalar_one_or_none()


async def get_service_names_for_clinic(db: AsyncSession, clinic_id: int) -> List[str]:
    """Return distinct service names priced for a specific clinic."""
    result = await db.execute(
        select(Service.service_name)
        .join(ClinicServicePrice, Service.id == ClinicServicePrice.service_id)
        .where(ClinicServicePrice.clinic_id == clinic_id)
        .distinct()
        .order_by(Service.service_name)
    )
    return result.scalars().all()


async def create_callback_request(
        db: AsyncSession,
        clinic_id: int,
        caller_phone: str | None,
        caller_name: str | None,
        reason: str | None,
) -> CallbackRequest:
    """Persist a callback request for beauty handoff flow."""
    callback = CallbackRequest(
        clinic_id=clinic_id,
        caller_phone=caller_phone,
        caller_name=caller_name,
        reason=reason,
    )
    db.add(callback)
    await db.commit()
    await db.refresh(callback)
    return callback


async def find_or_create_user(
        db: AsyncSession,
        email: EmailStr | str,
        clinic_id: Optional[int] = None,
        name: str | None = None,
        phone: str | None = None,
        role: str = "customer"
) -> User:
    """
    🔑 Kullanıcı artık kliniğe bağlı
    Aynı email farklı kliniklerde kullanılabilir
    clinic_id None ise default clinic (ID=1) için oluştur
    """
    if not email:
        raise ValueError("email required to create user")

    email = email.lower()
    
    # Default clinic için clinic_id=1 kullan
    actual_clinic_id = clinic_id if clinic_id is not None else 1

    # Aynı email ve aynı klinik kombinasyonunu ara
    result = await db.execute(
        select(User)
        .options(selectinload(User.oauth_accounts))
        .filter(User.email == email, User.clinic_id == actual_clinic_id)
    )
    user = result.unique().scalar_one_or_none()

    if user:
        # Mevcut kullanıcı varsa güncelle
        updated = False
        if name and user.full_name != name:
            user.full_name = name
            updated = True
        if phone:
            phone_norm = normalize_phone(phone)
            if phone_norm and user.phone_number != phone_norm:
                user.phone_number = phone_norm
                updated = True
        if updated:
            logger.info(f"Kullanıcı bilgileri güncelleniyor: ID {user.id}, Clinic {actual_clinic_id}")
            await db.commit()
            await db.refresh(user)
        return user

    # Yeni kullanıcı oluştur
    logger.info(f"Yeni kullanıcı oluşturuluyor: {email}, Clinic: {actual_clinic_id}")
    new_user = User(
        email=email,
        full_name=name,
        clinic_id=actual_clinic_id,
        role=role
    )
    if phone:
        phone_norm = normalize_phone(phone)
        if phone_norm:
            new_user.phone_number = phone_norm

    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user


async def find_or_create_guest_user_by_phone(
        db: AsyncSession,
        phone: str,
        clinic_id: Optional[int],
        name: str | None = None,
) -> User:
    """
    Create/find a user using phone only (email is synthetic).
    This enables SMS-only flows where capturing a real email is unreliable in voice.
    """
    phone_norm = normalize_phone(phone)
    if not phone_norm:
        raise ValueError("phone required to create guest user")

    actual_clinic_id = clinic_id if clinic_id is not None else 1
    # Deterministic synthetic email; globally unique enough and machine-recognizable.
    synthetic_email = f"guest_{actual_clinic_id}_{phone_norm.lstrip('+')}@noemail.local"

    # If already exists, update name/phone and return
    result = await db.execute(
        select(User)
        .options(selectinload(User.oauth_accounts))
        .filter(User.email == synthetic_email, User.clinic_id == actual_clinic_id)
    )
    user = result.unique().scalar_one_or_none()
    if user:
        updated = False
        if name and user.full_name != name:
            user.full_name = name
            updated = True
        if user.phone_number != phone_norm:
            user.phone_number = phone_norm
            updated = True
        if updated:
            await db.commit()
            await db.refresh(user)
        return user

    logger.info(f"Yeni guest kullanıcı oluşturuluyor (SMS-only): {synthetic_email}, Clinic: {actual_clinic_id}")
    new_user = User(
        email=synthetic_email,
        full_name=name,
        clinic_id=actual_clinic_id,
        role="customer",
        phone_number=phone_norm,
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user


async def find_or_create_pet(
        db: AsyncSession,
        user_id: uuid.UUID,
        clinic_id: Optional[int],
        pet_name: str,
        species: str
) -> Pet:
    """🔑 Hayvan artık kliniğe bağlı
    clinic_id None ise default clinic (ID=1) için oluştur"""
    # Default clinic için clinic_id=1 kullan
    actual_clinic_id = clinic_id if clinic_id is not None else 1
    
    result = await db.execute(
        select(Pet).filter_by(
            user_id=user_id,
            pet_name=pet_name,
            clinic_id=actual_clinic_id
        )
    )
    pet = result.unique().scalar_one_or_none()

    if pet:
        logger.info(f"ℹ️ Mevcut hayvan bulundu: ID {pet.id} ({pet_name})")
        return pet
    else:
        logger.info(f"ℹ️ Yeni hayvan kaydediliyor: {pet_name} ({species}) - Clinic: {actual_clinic_id}")
        new_pet = Pet(
            user_id=user_id,
            pet_name=pet_name,
            species=species,
            clinic_id=actual_clinic_id
        )
        db.add(new_pet)
        await db.commit()
        await db.refresh(new_pet)
        logger.info(f"✅ Yeni hayvan kaydedildi: ID {new_pet.id}")
        return new_pet


async def get_user_pets(db: AsyncSession, user_id: uuid.UUID, clinic_id: Optional[int]) -> List[Pet]:
    """🔑 Sadece belirli kliniğe ait hayvanları getir
    clinic_id None ise default clinic (ID=1) için ara"""
    # Default clinic için clinic_id=1 kullan
    actual_clinic_id = clinic_id if clinic_id is not None else 1
    
    result = await db.execute(
        select(Pet).filter(
            Pet.user_id == user_id,
            Pet.clinic_id == actual_clinic_id
        )
    )
    return result.scalars().all()


async def find_user_by_name(db: AsyncSession, full_name: str, clinic_id: Optional[int]) -> List[User]:
    """Belirli bir klinikteki kullanıcıları ada göre ara
    clinic_id None ise default clinic (ID=1) için ara"""
    # Default clinic için clinic_id=1 kullan
    actual_clinic_id = clinic_id if clinic_id is not None else 1
    
    result = await db.execute(
        select(User).filter(
            User.full_name.ilike(f'%{full_name}%'),
            User.clinic_id == actual_clinic_id
        )
    )
    return result.unique().scalars().all()


async def find_users_by_pet_name(db: AsyncSession, pet_name: str, clinic_id: int) -> List[User]:
    """Belirli bir klinikteki hayvan sahiplerini hayvan adına göre ara"""
    result = await db.execute(
        select(User)
        .join(Pet)
        .filter(
            Pet.pet_name.ilike(f'%{pet_name}%'),
            Pet.clinic_id == clinic_id
        )
    )
    return result.unique().scalars().all()


async def find_user_by_email_for_sms(db: AsyncSession, email: str, clinic_id: int) -> Optional[User]:
    """Belirli bir klinikteki kullanıcıyı email ile bul"""
    result = await db.execute(
        select(User).filter(
            User.email == email,
            User.clinic_id == clinic_id
        )
    )
    return result.unique().scalar_one_or_none()


async def create_callback_request(
    db: AsyncSession,
    clinic_id: int,
    caller_phone: str | None,
    caller_name: str | None,
    reason: str | None,
) -> CallbackRequest:
    """Create and persist a callback request."""
    cb = CallbackRequest(
        clinic_id=clinic_id,
        caller_phone=caller_phone,
        caller_name=caller_name,
        reason=reason,
    )
    db.add(cb)
    await db.commit()
    await db.refresh(cb)
    return cb


def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    s = re.sub(r"[^\d+]", "", raw.strip())
    if s.startswith("00"):
        s = "+" + s[2:]
    if not s.startswith("+") and s.startswith("0"):
        pass
    return s


async def find_user_by_phone(db: AsyncSession, phone_number: str, clinic_id: Optional[int]) -> Optional[User]:
    """🔑 Telefon numarası + klinik ile kullanıcı ara
    clinic_id None ise default clinic (ID=1) için ara"""
    try:
        phone_norm = normalize_phone(phone_number)
        if not phone_norm:
            return None
        
        # Default clinic için clinic_id=1 kullan
        actual_clinic_id = clinic_id if clinic_id is not None else 1
        
        res = await db.execute(
            select(User).where(
                User.phone_number == phone_norm,
                User.clinic_id == actual_clinic_id
            )
        )
        return res.unique().scalar_one_or_none()
    except Exception as e:
        logger.error(f"❌ DB error at find_user_by_phone({phone_number}): {e}", exc_info=True)
        return None


async def ensure_idempotent(db: AsyncSession, key: str) -> bool:
    try:
        await db.execute(insert(idempotency).values(key=key))
        await db.commit()
        return True
    except Exception:
        await db.rollback()
        return False


async def remove_idempotent_key(db: AsyncSession, key: str) -> bool:
    """İdempotency key'ini siler"""
    try:
        from sqlalchemy import delete
        await db.execute(delete(idempotency).where(idempotency.c.key == key))
        await db.commit()
        return True
    except Exception as e:
        logger.error(f"İdempotency key silinirken hata: {e}")
        await db.rollback()
        return False


async def find_clinic_by_phone_number(db: AsyncSession, phone_number: str) -> Optional[Clinic]:
    """Telefon numarasına göre kliniği bul"""
    if not phone_number:
        return None
    
    logger.info(f"🔍 Telefon numarası ile klinik aranıyor: {phone_number}")
    
    result = await db.execute(
        select(Clinic).filter(
            Clinic.phone_number == phone_number,
            Clinic.is_active == True
        )
    )
    clinic = result.unique().scalar_one_or_none()
    
    if clinic:
        logger.info(f"✅ Klinik bulundu: {clinic.name} (ID: {clinic.id})")
    else:
        logger.warning(f"❌ Telefon numarası için klinik bulunamadı: {phone_number}")
    
    return clinic


async def find_clinic_by_slug(db: AsyncSession, slug: str) -> Optional[Clinic]:
    """URL slug'ına göre kliniği bul"""
    if not slug:
        return None
    result = await db.execute(
        select(Clinic).filter(
            Clinic.slug == slug,
            Clinic.is_active == True
        )
    )
    return result.scalar_one_or_none()


async def load_emergency_target(db: AsyncSession, clinic: 'ClinicCtx'):
    """Kliniğin acil durum numarasını yükle"""
    record = None
    if clinic.id.isdigit():
        stmt = select(Clinic).where(Clinic.id == int(clinic.id))
    else:
        stmt = select(Clinic).where(Clinic.slug == clinic.id)
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()

    phone = None
    sip = None
    if record:
        phone = getattr(record, "emergency_phone_number", None)
        sip = getattr(record, "sip_uri", None)

    phone = _normalize_e164(phone) if phone else None
    return phone, sip


if __name__ == "__main__":
    asyncio.run(create_tables())
    print("Veritabanı tabloları başarıyla oluşturuldu veya zaten mevcut.")
