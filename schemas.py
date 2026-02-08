import uuid
import os
from fastapi_users import schemas
from dataclasses import dataclass
from settings import settings
from pydantic import BaseModel
from typing import Optional


# Bir kullanıcı bilgisini okurken hangi alanların gösterileceğini tanımlar
# Örneğin, şifre alanı (hashed_password) burada yoktur, bu da güvenliği sağlar.
class UserRead(schemas.BaseUser[uuid.UUID]):
    # database.py'daki User modelimize eklediğimiz ekstra alanları buraya da ekliyoruz
    email: str
    is_active: bool
    is_superuser: bool
    is_verified: bool
    full_name: str | None = None
    phone_number: str | None = None
    role: str
    clinic_id: int | None = None  # 👈 EKLE!

    class Config:
        orm_mode = True  # SQLAlchemy modelinden otomatik mapping

# Yeni bir kullanıcı oluştururken hangi alanların gerekli olduğunu belirtir
class UserCreate(schemas.BaseUserCreate):
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role: Optional[str] = "personel"
    password: Optional[str] = None

# Bir kullanıcıyı güncellerken hangi alanların değiştirilebileceğini belirtir
class UserUpdate(schemas.BaseUserUpdate):
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role: Optional[str] = None

@dataclass(frozen=True)
class ClinicCtx:
    """
    Servis katmanında klinik bağlamını taşımak için hafif DTO.
    Veritabanı migrasyonundan önce 'default' ile de çalışır.
    """
    id: str
    name: str
    calendar_id: str | None
    timezone: str
    working_hours_start: int
    working_hours_end: int
    appointment_duration_minutes: int
    slug: str = "default"  # URL-friendly klinik tanımlayıcı
    slot_minutes: int = 30
    phone_number: Optional[str] = None
    email: Optional[str] = None  # Klinik e-posta adresi (SendGrid için)
    business_type: str = "vet"

def default_clinic_ctx() -> ClinicCtx:
    """
    DB migrasyonundan önce mevcut settings ile tek klinik modunda çalışmayı sürdürmek için.
    İleride giriş noktaları (voice/web) gerçek klinik kaydından dolduracak.
    """
    tz = getattr(settings, "CALENDAR_TIMEZONE", os.getenv("CALENDAR_TIMEZONE", "Europe/Istanbul"))
    slot_min = int(getattr(settings, "DEFAULT_SLOT_MINUTES", os.getenv("DEFAULT_SLOT_MINUTES", "30")))
    cal_id = getattr(settings, "GOOGLE_CALENDAR_ID", None)
    return ClinicCtx(
        id="default",
        name="Varsayılan Klinik",
        slug="default",
        calendar_id=cal_id,
        timezone=tz,
        working_hours_start=settings.WORKING_HOURS_START,
        working_hours_end=settings.WORKING_HOURS_END,
        slot_minutes=slot_min,
        appointment_duration_minutes=30,
        business_type="vet",
    )
