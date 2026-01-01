# settings.py (BASIT HAL - HARDCODED DEĞERLER)
import redis
import os
from typing import Dict, List, ClassVar, Optional
from dotenv import load_dotenv

# Environment variables'ları yükle
load_dotenv()


class Settings:
    """
    🔧 BASIT AYARLAR - HARDCODED DEĞERLER
    """

    # ============================================================================
    # VERİTABANI AYARLARI
    # ============================================================================
    def _normalize_database_url(self, raw: str) -> str:
        """
        Render usually provides a sync URL like:
          postgres://user:pass@host:5432/db?sslmode=require
        but SQLAlchemy async needs:
          postgresql+asyncpg://...
        """
        raw = (raw or "").strip()
        if not raw:
            return "sqlite+aiosqlite:///./vet_clinic.db"

        # Render / Heroku style
        if raw.startswith("postgres://"):
            raw = "postgresql://" + raw[len("postgres://"):]

        # Ensure async driver for postgres
        if raw.startswith("postgresql://") and "+asyncpg" not in raw:
            raw = raw.replace("postgresql://", "postgresql+asyncpg://", 1)

        return raw

    DATABASE_URL: str = _normalize_database_url(  # type: ignore[misc]
        None,
        os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./vet_clinic.db"),
    )

    # ============================================================================
    # GÜVENLİK AYARLARI
    # ============================================================================
    SECRET_KEY: str = "your-secret-key-here"
    DEBUG: bool = True
    ALLOWED_HOSTS: List[str] = ["localhost", "127.0.0.1"]
    ALLOWED_ORIGINS: List[str] = ["http://localhost:8000", "http://127.0.0.1:8000"]

    # ============================================================================
    # GOOGLE OAuth AYARLARI
    # ============================================================================
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "your-google-client-id")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "your-google-client-secret")

    # ============================================================================
    # GOOGLE CALENDAR API AYARLARI
    # ============================================================================
    GOOGLE_APPLICATION_CREDENTIALS: str = "gcloud-credentials.json"
    SCOPES: List[str] = ["https://www.googleapis.com/auth/calendar"]
    GOOGLE_TIMEOUT: float = 10.0
    GOOGLE_CALENDAR_ID: str = "primary"

    # ============================================================================
    # TWILIO AYARLARI
    # ============================================================================
    TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "AC1234567890abcdef1234567890abcdef")
    TWILIO_AUTH_TOKEN: str = os.getenv("TWILIO_AUTH_TOKEN", "32316e99641f54bf4c49306e86d0675c")
    TWILIO_VERIFY_SIGNATURE: bool = False
    TWILIO_PHONE_NUMBER: str = os.getenv("TWILIO_PHONE_NUMBER", "+905559876543")

    # ============================================================================
    # SENDGRID AYARLARI
    # ============================================================================
    SENDGRID_API_KEY: str = os.getenv("SENDGRID_API_KEY", "")
    SENDGRID_FROM_EMAIL: str = os.getenv("SENDGRID_FROM_EMAIL", "noreply@example.com")
    SENDGRID_FROM_NAME: str = os.getenv("SENDGRID_FROM_NAME", "VetiAsistan")

    # ============================================================================
    # OPENAI API AYARLARI
    # ============================================================================
    OPENAI_API_KEY: str = "your-openai-api-key"
    OPENAI_MODEL: str = "gpt-4o"
    OPENAI_TEMPERATURE: float = 0.0
    OPENAI_TIMEOUT: float = 10.0
    OPENAI_MAX_RETRIES: int = 2

    # ============================================================================
    # UYGULAMA AYARLARI
    # ============================================================================
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    WORKING_HOURS_START: int = 9
    WORKING_HOURS_END: int = 18
    DEFAULT_APPOINTMENT_DURATION_MINUTES: int = 30
    CALENDAR_TIMEZONE: str = "Europe/Istanbul"

    # ============================================================================
    # ÖZELLİK AYARLARI
    # ============================================================================
    APPOINTMENT_SEARCH_HOURS_AHEAD: int = 48
    IDEMPOTENCY_ENABLED: bool = True
    SEND_TRANSACTIONAL_SMS: bool = True
    SLOT_CACHE_ENABLED: bool = True
    SLOT_CACHE_HORIZON_DAYS: int = 7

    # ============================================================================
    # RETRY AYARLARI
    # ============================================================================
    RETRY_MAX_ATTEMPTS: int = 3
    RETRY_MIN: float = 0.5
    RETRY_MAX: float = 2.0

    # ============================================================================
    # HAYVAN TÜRLERİ EŞLEŞMESİ
    # ============================================================================
    ANIMAL_COLUMN_MAP: Dict[str, str] = {
        "kedi": "price_for_cats",
        "köpek": "price_for_dogs",
        "kuş": "price_for_birds",
        "sürüngen": "price_for_reptilians",
        "kemirgen": "price_for_rodents",
        "egzotik": "price_for_exotic_animals"
    }

    # ============================================================================
    # REDIS AYARLARI
    # ============================================================================
    REDIS_URL: str | None = os.getenv("REDIS_URL")
    REDIS_ENABLED: bool = True

    # Render'da REDIS_URL set değilse localhost'a bağlanmaya çalışma (ConnectionRefused olur)
    _running_on_render: bool = bool(os.getenv("RENDER") or os.getenv("RENDER_SERVICE_ID"))

    redis_client: ClassVar[Optional[redis.Redis]] = None
    if REDIS_URL:
        redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    else:
        if _running_on_render:
            REDIS_ENABLED = False
            redis_client = None
        else:
            # Local dev default
            redis_client = redis.Redis.from_url("redis://localhost:6379/0", decode_responses=True)


# Ayarları başlat
settings = Settings()