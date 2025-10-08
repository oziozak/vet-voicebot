# settings.py
import redis
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import Dict, List, Optional
import os


class Settings(BaseSettings):
    # .env dosyasından okunacak ayarlar
    DATABASE_URL: str = Field("sqlite+aiosqlite:///./vet_clinic.db", description="SQLAlchemy async URL")
    SECRET: str
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    OPENAI_API_KEY: str
    GOOGLE_APPLICATION_CREDENTIALS: str
    GOOGLE_CALENDAR_ID: str

    TWILIO_ACCOUNT_SID: Optional[str] = None
    TWILIO_AUTH_TOKEN: Optional[str] = None
    TWILIO_PHONE_NUMBER: Optional[str] = None
    TWILIO_VERIFY_SIGNATURE: bool = False  # prod: 1
    PUBLIC_BASE_URL: str = "http://localhost:8000"  # örn https://voice.example.com

    # Kod içinde varsayılan değeri olan veya .env'den okunabilecek ayarlar

    TWILIO_VERIFY_SIGNATURE: bool = False  # prod: 1
    PUBLIC_BASE_URL: str = "http://localhost:8000"  # örn https://voice.example.com
    # Sabit, değişmeyen ayarlar
    OPENAI_MODEL: str = "gpt-4-turbo"
    OPENAI_TEMPERATURE: float = 0.
    OPENAI_TIMEOUT: float = 12.0
    OPENAI_MAX_RETRIES: int = 2

    CALENDAR_TIMEZONE: str = "Europe/Istanbul"
    GOOGLE_TIMEOUT: float = 10.0

    RETRY_MAX_ATTEMPTS: int = 3
    RETRY_MIN: float = 0.5
    RETRY_MAX: float = 2.0

    IDEMPOTENCY_ENABLED: bool = True  # aynı randevunun iki kez yazılmaması için
    SEND_TRANSACTIONAL_SMS: bool = True  # anlık onay/iptal/güncelleme SMS’leri
    SLOT_CACHE_ENABLED: bool = True
    SLOT_CACHE_HORIZON_DAYS: int = 7  # kaç günü önceden hazırla

    WORKING_HOURS_START: int = 9
    WORKING_HOURS_END: int = 18
    DEFAULT_APPOINTMENT_DURATION_MINUTES: int = 30
    APPOINTMENT_SEARCH_HOURS_AHEAD: int = 48

    # --- Kod İçinde Sabit Kalan, Değişmeyen Ayarlar ---

    # Google API için gerekli izin kapsamları
    SCOPES: List[str] = ["https://www.googleapis.com/auth/calendar"]

    # Hayvan türü ve veritabanı sütun eşleşmesi
    ANIMAL_COLUMN_MAP: Dict[str, str] = {
        "kedi": "price_for_cats",
        "köpek": "price_for_dogs",
        "kuş": "price_for_birds",
        "sürüngen": "price_for_reptilians",
        "kemirgen": "price_for_rodents",
        "egzotik": "price_for_exotic_animals"
    }

    redis_client: ClassVar[redis.Redis] = redis.Redis(
        host='localhost',
        port=6379,  # Port numarasını düzelttiğinizden emin olun!
        db=0,
        decode_responses=True
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra='ignore'
    )

    CLINIC_CONFIGS: Dict[str, Any] = {}
    CLINIC_PHONE_MAP: Dict[str, Optional[str]] = {}

settings = Settings()

redis_client = redis.Redis(host='localhost', port=6739, db=0, decode_responses=True)
    IDEMPOTENCY_ENABLED: bool = True # aynı randevunun iki kez yazılmaması için

    RETRY_MAX_ATTEMPTS: int = 3
    RETRY_MIN: float = 0.5
    RETRY_MAX: float = 2.0
    GOOGLE_TIMEOUT: float = 10
    OPENAI_TIMEOUT: float = 12
    OPENAI_MAX_RETRIES: int = 2

settings.CLINIC_CONFIGS = {
    "default": {
        "calendar_id": settings.GOOGLE_CALENDAR_ID,
        "timezone": settings.CALENDAR_TIMEZONE,
        "working_hours_start": settings.WORKING_HOURS_START,
        "working_hours_end": settings.WORKING_HOURS_END,
        "slot_minutes": settings.DEFAULT_APPOINTMENT_DURATION_MINUTES,
    },
    # "ankara-klinik": { ... }
}

settings.CLINIC_PHONE_MAP = {
    settings.TWILIO_PHONE_NUMBER: "default",
    # "+905551112233": "ankara-klinik",
}

