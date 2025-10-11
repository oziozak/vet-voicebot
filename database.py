# DOSYA: database.py (TÜM DÜZELTMELER YAPILMIŞ SON HALİ)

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
engine = create_async_engine(settings.DATABASE_URL)  # Veritabanı motorunu oluştur
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=AsyncSession, expire_on_commit=False)  # Veritabanı oturumlarını yönetmek için bir SessionLocal sınıfı oluştur
Base = declarative_base()  # Modellerimizin miras alacağı temel sınıf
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
    __tablename__ = "users"  # Bu satırı ekledim, sizde olmasa da standarttır.

    email: Mapped[str] = mapped_column(
        sa.String(length=320), unique=True, index=True, nullable=False
    )
    hashed_password: Mapped[str] = mapped_column(
        sa.String(length=1024), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(sa.Boolean, default=True, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(
        sa.Boolean, default=False, nullable=False
    )
    is_verified: Mapped[bool] = mapped_column(
        sa.Boolean, default=False, nullable=False
    )

    full_name = Column(String, nullable=True)
    phone_number = Column(String, nullable=True, unique=True, index=True)
    role = Column(String, nullable=False, default="personel")
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True)
    clinic = relationship("Clinic", back_populates="users")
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
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))  # Tablo adını 'user' yerine 'users' olarak düzelttim.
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


async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_async_session() -> AsyncSession:
    async with SessionLocal() as session:
        yield session


# --- ANA DEĞİŞİKLİK BURADA ---
async def get_user_db(session: AsyncSession = Depends(get_async_session)):
    # Hatalı olan SQLAlchemyUserDatabase yerine kendi Custom sınıfımızı kullanıyoruz.
    yield CustomSQLAlchemyUserDatabase(session, User, OAuthAccount)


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