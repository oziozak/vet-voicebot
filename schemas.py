import uuid
import os
from datetime import datetime, timezone
from fastapi_users import schemas
from dataclasses import dataclass
from settings import settings
from pydantic import BaseModel, Field, field_validator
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
    kvkk_accepted_at: datetime | None = None
    clinic_id: int | None = None  # 👈 EKLE!

    class Config:
        orm_mode = True  # SQLAlchemy modelinden otomatik mapping

# Yeni bir kullanıcı oluştururken hangi alanların gerekli olduğunu belirtir
class UserCreate(schemas.BaseUserCreate):
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role: Optional[str] = "personel"
    password: Optional[str] = None
    kvkk_accepted_at: Optional[datetime] = None


class RegisterUserCreate(schemas.BaseUserCreate):
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    kvkk_accepted: bool

    @field_validator("kvkk_accepted")
    @classmethod
    def validate_kvkk_accepted(cls, value: bool) -> bool:
        if not value:
            raise ValueError("KVKK aydınlatma metnini onaylamadan kayıt oluşturulamaz.")
        return value

    def to_user_create(self) -> UserCreate:
        return UserCreate(
            email=self.email,
            password=self.password,
            full_name=self.full_name,
            phone_number=self.phone_number,
            role="customer",
            kvkk_accepted_at=datetime.now(timezone.utc),
        )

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


# --- University MVP: Vets ---
class VetResponse(BaseModel):
    id: uuid.UUID
    full_name: str
    title: str | None
    specialty: str | None
    bio: str | None
    photo_url: str | None  # resolved from photo_path at response time
    is_active: bool


class VetListResponse(BaseModel):
    vets: list[VetResponse]


# --- University MVP: Slots ---
class SlotCreateRequest(BaseModel):
    start_at: datetime  # ISO 8601 with timezone
    end_at: datetime


class SlotBulkCreateRequest(BaseModel):
    slots: list[SlotCreateRequest] = Field(..., max_items=50)


class SlotResponse(BaseModel):
    id: uuid.UUID
    vet_id: uuid.UUID
    start_at: datetime
    end_at: datetime
    status: str


class SlotListResponse(BaseModel):
    slots: list[SlotResponse]


# --- University MVP: Booking ---
class UniversityBookingRequest(BaseModel):
    vet_id: uuid.UUID
    slot_id: uuid.UUID
    pet_name: str | None = None
    pet_species: str | None = None
    service_name: str | None = None
    owner_name: str
    owner_phone: str
    owner_email: str | None = None


class BookingResponse(BaseModel):
    appointment_id: int
    vet_name: str
    start_time: datetime
    end_time: datetime
    status: str
    google_calendar_link: str | None = None


# --- University MVP: Cancellation ---
class VetCancelRequest(BaseModel):
    reason: str | None = None


class VetCancelResponse(BaseModel):
    appointment_id: int
    rebooking_url: str
    sms_sent: bool
    sms_attempted: bool = False
    sms_status: str | None = None


# --- University MVP: Rebooking ---
class RebookRequest(BaseModel):
    token: str  # signed rebooking token from SMS URL
    vet_id: uuid.UUID
    slot_id: uuid.UUID
    # patient info not needed — pulled from original appointment via token


class RebookResponse(BaseModel):
    new_appointment_id: int
    vet_name: str
    start_time: datetime
    end_time: datetime


class VetDetailResponse(VetResponse):
    phone: str | None = None
    email: str | None = None


class VetCreateRequest(BaseModel):
    full_name: str
    title: str | None = None
    specialty: str | None = None
    bio: str | None = None
    phone: str | None = None
    email: str | None = None
    user_id: uuid.UUID | None = None
    photo_path: str | None = None
    is_public: bool = True
    is_active: bool = True


class VetUpdateRequest(BaseModel):
    full_name: str | None = None
    title: str | None = None
    specialty: str | None = None
    bio: str | None = None
    phone: str | None = None
    email: str | None = None
    user_id: uuid.UUID | None = None
    photo_path: str | None = None
    is_public: bool | None = None
    is_active: bool | None = None


class VetSelfUpdateRequest(BaseModel):
    full_name: str | None = None
    title: str | None = None
    specialty: str | None = None
    bio: str | None = None
    phone: str | None = None
    email: str | None = None
    photo_path: str | None = None


class SlotDeleteResponse(BaseModel):
    deleted: bool
    slot_id: uuid.UUID


class UniversityCancelByPatientRequest(BaseModel):
    reason: str | None = None


class CancelByPatientResponse(BaseModel):
    appointment_id: int
    sms_sent: bool
    sms_attempted: bool = False
    sms_status: str | None = None


class RebookValidateResponse(BaseModel):
    valid: bool
    clinic_id: int
    appointment_id: int
    patient_user_id: uuid.UUID
    preferred_vet_id: uuid.UUID | None = None
    preferred_vet_name: str | None = None
    original_start_time: datetime | None = None
    original_end_time: datetime | None = None
    original_service_name: str | None = None


class AppointmentMeItem(BaseModel):
    appointment_id: int
    vet_id: uuid.UUID | None = None
    vet_name: str | None = None
    start_time: datetime
    end_time: datetime
    status: str | None = None
    service_name: str | None = None


class AppointmentMeListResponse(BaseModel):
    appointments: list[AppointmentMeItem]
