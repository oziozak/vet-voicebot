from dotenv import load_dotenv
from fastapi import Depends
import re
import sqlalchemy as sa
from sqlalchemy import (
    create_engine, Column, Integer, String, ForeignKey,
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

# --- 1. SQLAlchemy Kurulumu ---
engine = create_async_engine(settings.DATABASE_URL) # Veritabanı motorunu oluştur
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=AsyncSession, expire_on_commit=False) # Veritabanı oturumlarını yönetmek için bir SessionLocal sınıfı oluştur
Base = declarative_base() # Modellerimizin miras alacağı temel sınıf
metadata = MetaData()

idempotency = Table(
    "idempotency_keys", Base.metadata,
    Column("key", String, primary_key=True),
    Column("created_at", DateTime, server_default=text("CURRENT_TIMESTAMP"))
)

class OAuthAccount(SQLAlchemyBaseOAuthAccountTableUUID, Base):
    __tablename__ = "oauth_account"
    user: Mapped["User"] = relationship(
        "User",
        back_populates="oauth_accounts",
        lazy="joined",  # veya lazy="selectin"
    )

class Clinic(Base):
    __tablename__ = "clinics"
    id = Column(Integer, primary_key=True)
    slug = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False, unique=True)
    google_calendar_id = Column(String, nullable=False, unique=True)
    twilio_phone_number = Column(String, nullable=False, unique=True)
    timezone = Column(String, nullable=False, default="Europe/Istanbul")
    working_hours_start = Column(Time, nullable=False, default=datetime.time(9, 0))
    working_hours_end = Column(Time, nullable=False, default=datetime.time(18, 0))
    appointment_duration_minutes = Column(Integer, nullable=False, default=30)
    emergency_phone_number = Column(String, nullable=True)  # Acil durumlar için
    # İlişki: Bu kliniğe bağlı kullanıcılar (personel)
    users = relationship("User", back_populates="clinic")


class User(SQLAlchemyBaseUserTableUUID, Base):
    email: Mapped[str] = mapped_column(
        sa.String(length=320), unique=True, index=True, nullable=False
    )
    hashed_password: Mapped[str] = mapped_column(
        sa.String(length=1024), nullable=True  # <-- DEĞİŞİKLİK BURADA: nullable=True yaptık
    )
    is_active: Mapped[bool] = mapped_column(sa.Boolean, default=True, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(
        sa.Boolean, default=False, nullable=False
    )
    is_verified: Mapped[bool] = mapped_column(
        sa.Boolean, default=False, nullable=False
    )

    # fastapi-users'ın getirdiği standart alanlar:
    # id, email, hashed_password, is_active, is_superuser, is_verified
    # Bizim eklemek istediğimiz ek alanlar
    full_name = Column(String, nullable=True)
    phone_number = Column(String, nullable=True, unique=True, index=True)
    role = Column(String, nullable=False, default="personel")
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True)
    clinic = relationship("Clinic", back_populates="users")
    # İlişkiler
    pets = relationship("Pet", back_populates="owner", cascade="all, delete-orphan")
    oauth_accounts: Mapped[List["OAuthAccount"]] = relationship("OAuthAccount",
                                                                back_populates="user",
                                                                cascade="all, delete-orphan",
                                                                lazy="joined")

class Pet(Base):
    __tablename__ = "pets"
    id = Column(Integer, primary_key=True, index=True)
    pet_name = Column(String, nullable=False)
    species = Column(String)
    user_id = Column(UUID(as_uuid=True), ForeignKey("user.id"))
    owner = relationship("User", back_populates="pets")

class Service(Base):
    __tablename__ = "services"
    id = Column(Integer, primary_key=True, index=True)
    service_name = Column(String, unique=True, index=True, nullable=False)
    price_for_cats = Column(String)
    price_for_dogs = Column(String)
    price_for_birds = Column(String)
    price_for_reptilians = Column(String)
    price_for_rodents = Column(String)
    price_for_exotic_animals = Column(String)

class CustomSQLAlchemyUserDatabase(SQLAlchemyUserDatabase[User, uuid.UUID]):
    """
    fastapi-users'ın temel veritabanı sınıfını miras alır ve eksik olan
    add_oauth_account metodunu bizim için uygular.
    """
    async def add_oauth_account(self, user: User, create_dict: Dict[str, Any]):
        oauth_account = self.oauth_account_table(**create_dict)
        user.oauth_accounts.append(oauth_account)
        self.session.add(user)
        await self.session.commit()
        await self.session.refresh(user)
        # Not: fastapi-users v12+ `add_oauth_account`'ın user döndürmesini beklemiyor.
        # Bu yüzden return ifadesini kaldırıyoruz.


async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

async def get_async_session() -> AsyncSession:
    async with SessionLocal() as session:
        yield session

async def get_user_db(session: AsyncSession = Depends(get_async_session)):
    yield SQLAlchemyUserDatabase(session, User, OAuthAccount)


async def get_service_price(db: AsyncSession, service_name: str, animal_column: str) -> Optional[str]:
    """
    Verilen hizmet adı ve hayvan türü sütunu için veritabanından fiyatı sorgular.
    """
    result = await db.execute(select(Service).filter(Service.service_name == service_name))
    service = result.scalar_one_or_none()
    if service:
        return getattr(service, animal_column, None)
    return None


async def get_all_service_names(db: AsyncSession) -> List[str]:
    """Veritabanındaki tüm hizmet adlarını bir liste olarak döndürür."""
    result = await db.execute(select(Service.service_name))
    return result.scalars().all()


async def find_or_create_user(
    db: AsyncSession,
    email: str | None,
    name: str | None = None,
    phone: str | None = None) -> User:
    """Verilen e-postaya sahip bir kullanıcı arar, bulamazsa yenisini oluşturur."""
    if not email:
        raise ValueError("email required to create user")

    email = email.lower()
    result = await db.execute(select(User).filter(User.email == email))
    user = result.unique().scalar_one_or_none()
    if user:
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
            logger.info(f"Kullanıcı bilgileri güncelleniyor: ID {user.id}")
            await db.commit()
            await db.refresh(user)  # Güncellenmiş veriyi session'a yeniden yükle
        return user

    # Kullanıcı bulunamadıysa, yenisini oluştur
    logger.info(f"Yeni kullanıcı oluşturuluyor: {email}, {name}")
    new_user = User(email=email, full_name=name)
    if phone:
        phone_norm = normalize_phone(phone)
        if phone_norm:
            new_user.phone_number = phone_norm
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user


async def find_or_create_pet(db: AsyncSession, user_id: uuid.UUID, pet_name: str, species: str) -> Pet:
    """
    Belirli bir kullanıcı için verilen isimde bir hayvan arar.
    Bulamazsa, yeni bir hayvan oluşturur. Her durumda hayvanın ID'sini döndürür.
    """
    result = await db.execute(
        select(Pet).filter_by(user_id=user_id, pet_name=pet_name)
    )

    pet = result.unique().scalar_one_or_none()

    if pet:
        logger.info(f"ℹ️ Mevcut hayvan bulundu: ID {pet.id} ({pet_name})")
        return pet

    else:
        logger.info(f"ℹ️ Yeni hayvan kaydediliyor: {pet_name} ({species})")
        new_pet = Pet(user_id=user_id, pet_name=pet_name, species=species)
        db.add(new_pet)
        await db.commit()
        await db.refresh(new_pet)
        logger.info(f"✅ Yeni hayvan kaydedildi: ID {new_pet.id}")
        return new_pet

async def get_user_pets(db: AsyncSession, user_id: uuid.UUID) -> List[Pet]:
    """Verilen kullanıcı ID'sine ait tüm hayvanları listeler."""
    result = await db.execute(select(Pet).filter(Pet.user_id == user_id))
    return result.scalars().all()

async def find_user_by_name(db: AsyncSession, full_name: str) -> List[User]:
    """
    Verilen isme sahip bir kullanıcıyı arar (büyük/küçük harf duyarsız).
    """
    result = await db.execute(select(User).filter(User.full_name.ilike(f'%{full_name}%')))
    return result.unique().scalars().all()


async def find_users_by_pet_name(db: AsyncSession, pet_name: str) -> List[User]:
    """
    Verilen hayvan adına sahip olan tüm kullanıcıları (sahipleri) bulur.
    """
    result = await db.execute(
        select(User)
        .join(Pet)
        .filter(Pet.pet_name.ilike(f'%{pet_name}%'))
    )
    return result.unique().scalars().all()

async def find_user_by_email_for_sms(db: AsyncSession, email: str) -> Optional[User]:
    """Verilen e-postaya sahip bir kullanıcıyı SMS göndermek için arar."""
    result = await db.execute(select(User).filter(User.email == email))
    return result.unique().scalar_one_or_none()

def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    s = re.sub(r"[^\d+]", "", raw.strip())
    if s.startswith("00"):
        s = "+" + s[2:]
    if not s.startswith("+") and s.startswith("0"):
        # TR varsayımı (isteğe bağlı): 0xxxxxxxxxx -> +90xxxxxxxxxx
        # Klinikler TR ise aç:
        # s = "+90" + s.lstrip("0")
        pass
    return s

async def find_user_by_phone(db: AsyncSession, phone_number: str) -> Optional[User]:
    """
    Verilen telefon numarasına sahip bir kullanıcıyı veritabanında arar.
    Not: Telefon numaraları uluslararası formatta (+90532...) saklanmalıdır.
    """
    try:
        phone_norm = normalize_phone(phone_number)
        if not phone_norm:
            return None
        res = await db.execute(select(User).where(User.phone_number == phone_norm))
        return res.unique().scalar_one_or_none()  # .unique() EKLENDİ
    except Exception as e:
        logger.error(f"❌ DB error at find_user_by_phone({phone_number}): {e}", exc_info=True)
        return None

async def ensure_idempotent(db: AsyncSession, key: str) -> bool:
    """True => yeni kayıt; False => daha önce işlenmiş."""
    try:
        await db.execute(insert(idempotency).values(key=key))
        await db.commit()
        return True
    except Exception:
        await db.rollback()
        return False

async def find_clinic_by_twilio_number(db: AsyncSession, phone_number: str) -> Optional[Clinic]:
    if not phone_number: return None
    result = await db.execute(select(Clinic).filter(Clinic.twilio_phone_number == phone_number))
    return result.scalar_one_or_none()


async def find_clinic_by_slug(db: AsyncSession, slug: str) -> Optional[Clinic]:
    """
    Verilen 'slug' (URL uyumlu kimlik) ile bir kliniği veritabanında arar.
    """
    if not slug:
        return None

    # 'clinics' tablosunda 'slug' sütununa göre sorgu yap
    result = await db.execute(
        select(Clinic).filter(Clinic.slug == slug)
    )

    # Tek bir sonuç döndür veya hiç sonuç yoksa None döndür
    return result.scalar_one_or_none()

async def load_emergency_target(db: AsyncSession, clinic: 'ClinicCtx'):
    """
    Verilen ClinicCtx'e göre veritabanından bir kliniğin acil durum
    iletişim bilgilerini (telefon veya SIP) yükler.
    ID'nin sayısal veya metin (slug) olmasına göre akıllı sorgu yapar.
    """
    record = None

    # 1. Gelen clinic.id'nin sayısal olup olmadığını kontrol et
    if clinic.id.isdigit():
        # Eğer sayısal ise, primary key olan 'id' sütununda ara
        stmt = select(Clinic).where(Clinic.id == int(clinic.id))
    else:
        # Değilse (örn: "default"), 'slug' sütununda ara
        stmt = select(Clinic).where(Clinic.slug == clinic.id)

    result = await db.execute(stmt)
    record = result.scalar_one_or_none()

    phone = None
    sip = None
    if record:
        phone = getattr(record, "emergency_phone_number", None)
        sip   = getattr(record, "sip_uri", None) # Gelecekteki sip desteği için

    # settings fallback
    # Not: Bu fallback mekanizmasını da istersen kaldırabilirsin
    conf = getattr(settings, "CLINIC_CONFIGS", {}).get(clinic.id, {})
    phone = phone or conf.get("emergency_phone")
    sip = sip or conf.get("sip_uri")

    phone = _normalize_e164(phone) if phone else None
    return phone, sip

# Bu dosya doğrudan çalıştırıldığında (python database.py),
# create_tables fonksiyonunu çağırarak veritabanını ve tabloları hazırlar.
if __name__ == "__main__":
    asyncio.run(create_tables())
    print("Veritabanı tabloları başarıyla oluşturuldu veya zaten mevcut.")
