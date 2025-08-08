# settings.py

from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Dict, List, Optional


class Settings(BaseSettings):
    # .env dosyasından okunacak ayarlar
    DATABASE_URL: str
    SECRET: str
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    OPENAI_API_KEY: str
    GOOGLE_APPLICATION_CREDENTIALS: str
    GOOGLE_CALENDAR_ID: str

    TWILIO_ACCOUNT_SID: Optional[str] | None = None
    TWILIO_AUTH_TOKEN: Optional[str] | None = None
    TWILIO_PHONE_NUMBER: Optional[str] | None = None

    # Sabit, değişmeyen ayarlar
    CALENDAR_TIMEZONE: str = "Europe/Istanbul"
    DEFAULT_APPOINTMENT_DURATION_MINUTES: int = 30
    APPOINTMENT_SEARCH_HOURS_AHEAD: int = 48

    OPENAI_MODEL: str = "gpt-4-turbo"
    OPENAI_TEMPERATURE: float = 0.0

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra='ignore'
    )

    DATABASE_URL: str = "sqlite+aiosqlite:///./vet_clinic.db"


settings = Settings()