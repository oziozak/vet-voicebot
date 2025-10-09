# settings.py
import redis
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Dict, List, Optional, Any, ClassVar
import os


class Settings(BaseSettings):
    # .env dosyasından okunacak ayarlar
    DATABASE_URL: str = "sqlite+aiosqlite:///./vet_clinic.db"
    SECRET: str
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    OPENAI_API_KEY: str
    GOOGLE_APPLICATION_CREDENTIALS: str
    GOOGLE_CALENDAR_ID: str

    TWILIO_ACCOUNT_SID: Optional[str] = None
    TWILIO_AUTH_TOKEN: Optional[str] = None
    TWILIO_PHONE_NUMBER: Optional[str] = None

    # Kod içinde varsayılan değeri olan veya .env'den okunabilecek ayarlar
    TWILIO_VERIFY_SIGNATURE: bool = False
    PUBLIC_BASE_URL: str = "http://localhost:8000"

    # Sabit, değişmeyen ayarlar
    OPENAI_MODEL: str = "gpt-4-turbo"
    OPENAI_TEMPERATURE: float = 0.0
    OPENAI_TIMEOUT: float = 12.0
    OPENAI_MAX_RETRIES: int = 2

    CALENDAR_TIMEZONE: str = "Europe/Istanbul"
    GOOGLE_TIMEOUT: float = 10.0

    RETRY_MAX_ATTEMPTS: int = 3
    RETRY_MIN: float = 0.5
    RETRY_MAX: float = 2.0

    IDEMPOTENCY_ENABLED: bool = True
    SEND_TRANSACTIONAL_SMS: bool = True
    SLOT_CACHE_ENABLED: bool = True
    SLOT_CACHE_HORIZON_DAYS: int = 7

    WORKING_HOURS_START: int = 9
    WORKING_HOURS_END: int = 18
    DEFAULT_APPOINTMENT_DURATION_MINUTES: int = 30
    APPOINTMENT_SEARCH_HOURS_AHEAD: int = 48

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

    # Redis istemcisi, ClassVar olarak tanımlanır ve sadece BİR KEZ burada oluşturulur.
    redis_client: ClassVar[redis.Redis] = redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        db=0,
        decode_responses=True
    )

    # Bu ayarlar doğrudan class içinde tanımlanmalı
    CLINIC_CONFIGS: Dict[str, Any] = {}
    CLINIC_PHONE_MAP: Dict[str, Optional[str]] = {}

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra='ignore'
    )


# Ayarları tek bir obje olarak başlat
settings = Settings()

# Başlatıldıktan sonra dinamik olarak doldurulması gereken ayarlar
settings.CLINIC_CONFIGS = {
    "default": {
        "calendar_id": settings.GOOGLE_CALENDAR_ID,
        "timezone": settings.CALENDAR_TIMEZONE,
        "working_hours_start": settings.WORKING_HOURS_START,
        "working_hours_end": settings.WORKING_HOURS_END,
        "slot_minutes": settings.DEFAULT_APPOINTMENT_DURATION_MINUTES,
    },
}

settings.CLINIC_PHONE_MAP = {
    settings.TWILIO_PHONE_NUMBER: "default",
}