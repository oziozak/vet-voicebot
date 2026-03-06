# settings.py - Production-ready configuration
import os
from typing import Dict, List, Optional
from dotenv import load_dotenv

# Environment variables'ları yükle
load_dotenv()


def _get_required_env(key: str, allow_empty_in_dev: bool = False) -> str:
    """
    Get a required environment variable.
    Raises ValueError if not set (unless in development mode and allow_empty_in_dev is True).
    """
    value = os.getenv(key)
    if value is None or value.strip() == "":
        # Check if we're in development mode
        app_env = os.getenv("APP_ENV", "development").lower()
        if app_env == "development" and allow_empty_in_dev:
            return ""
        raise ValueError(
            f"Required environment variable '{key}' is not set. "
            f"Please set it in your .env file or environment."
        )
    return value.strip()


def _get_env_bool(key: str, default: bool = False) -> bool:
    """Get a boolean environment variable."""
    value = os.getenv(key, str(default)).lower()
    return value in ("true", "1", "yes", "on")


def _get_env_list(key: str, default: List[str] = None) -> List[str]:
    """Get a list from comma-separated environment variable."""
    if default is None:
        default = []
    value = os.getenv(key)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _normalize_database_url(raw: str) -> str:
    """
    Normalize database URL for async SQLAlchemy.
    Render/Heroku provides postgres:// but we need postgresql+asyncpg://
    """
    raw = (raw or "").strip()
    if not raw:
        return "sqlite+aiosqlite:///./vet_clinic.db"

    # Render / Heroku style: postgres:// -> postgresql://
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://"):]

    # Ensure async driver for postgres
    if raw.startswith("postgresql://") and "+asyncpg" not in raw:
        raw = raw.replace("postgresql://", "postgresql+asyncpg://", 1)

    return raw


class Settings:
    """
    Production-ready settings with environment variable support.
    
    Required variables (must be set in production):
    - SECRET_KEY: JWT signing key (min 32 characters)
    - OPENAI_API_KEY: OpenAI API key for AI features
    
    Conditionally required (if feature is used):
    - TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN: For voice/SMS
    - GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET: For Google OAuth
    - SENDGRID_API_KEY: For email notifications
    """

    # ============================================================================
    # ENVIRONMENT
    # ============================================================================
    APP_ENV: str = os.getenv("APP_ENV", "development").lower()
    
    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"
    
    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    # ============================================================================
    # DATABASE
    # ============================================================================
    DATABASE_URL: str = _normalize_database_url(
        os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./vet_clinic.db")
    )
    
    # Connection pool settings (for PostgreSQL)
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "20"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    DB_POOL_RECYCLE: int = int(os.getenv("DB_POOL_RECYCLE", "1800"))  # 30 minutes
    DB_POOL_TIMEOUT: int = int(os.getenv("DB_POOL_TIMEOUT", "30"))

    # ============================================================================
    # SECURITY (Critical - must be set properly in production)
    # ============================================================================
    # SECRET_KEY is required - no default in production
    # Accepts both SECRET_KEY and SECRET for backward compatibility
    @property
    def SECRET_KEY(self) -> str:
        # Check both SECRET_KEY and SECRET (fallback for backward compatibility)
        key = os.getenv("SECRET_KEY") or os.getenv("SECRET")
        if not key or key.strip() == "":
            if self.is_production:
                raise ValueError(
                    "SECRET_KEY environment variable is required in production. "
                    "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
                )
            # Development fallback (will show warning)
            import warnings
            warnings.warn(
                "Using insecure default SECRET_KEY. Set SECRET_KEY environment variable for production.",
                UserWarning
            )
            return "dev-only-insecure-key-do-not-use-in-production"
        if len(key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        return key

    # DEBUG defaults to False for safety
    DEBUG: bool = _get_env_bool("DEBUG", default=False)
    
    # Hosts and origins from environment
    ALLOWED_HOSTS: List[str] = _get_env_list(
        "ALLOWED_HOSTS", 
        default=["localhost", "127.0.0.1"]
    )
    ALLOWED_ORIGINS: List[str] = _get_env_list(
        "ALLOWED_ORIGINS",
        default=["http://localhost:8000", "http://127.0.0.1:8000"]
    )

    # ============================================================================
    # GOOGLE OAuth
    # ============================================================================
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")

    # ============================================================================
    # GOOGLE CALENDAR API
    # ============================================================================
    GOOGLE_APPLICATION_CREDENTIALS: str = os.getenv(
        "GOOGLE_APPLICATION_CREDENTIALS", 
        "gcloud-credentials.json"
    )
    SCOPES: List[str] = ["https://www.googleapis.com/auth/calendar"]
    GOOGLE_TIMEOUT: float = float(os.getenv("GOOGLE_TIMEOUT", "10.0"))
    GOOGLE_CALENDAR_ID: str = os.getenv("GOOGLE_CALENDAR_ID", "primary")

    # ============================================================================
    # TWILIO (Voice/SMS)
    # ============================================================================
    TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_VERIFY_SIGNATURE: bool = _get_env_bool("TWILIO_VERIFY_SIGNATURE", default=False)
    TWILIO_PHONE_NUMBER: str = os.getenv("TWILIO_PHONE_NUMBER", "")
    
    @property
    def twilio_configured(self) -> bool:
        """Check if Twilio credentials are configured."""
        return bool(self.TWILIO_ACCOUNT_SID and self.TWILIO_AUTH_TOKEN)

    # ============================================================================
    # SENDGRID (Email)
    # ============================================================================
    SENDGRID_API_KEY: str = os.getenv("SENDGRID_API_KEY", "")
    SENDGRID_FROM_EMAIL: str = os.getenv("SENDGRID_FROM_EMAIL", "noreply@example.com")
    SENDGRID_FROM_NAME: str = os.getenv("SENDGRID_FROM_NAME", "VetiAsistan")
    
    @property
    def sendgrid_configured(self) -> bool:
        """Check if SendGrid is configured."""
        return bool(self.SENDGRID_API_KEY)

    # ============================================================================
    # OPENAI API (Required for AI features)
    # ============================================================================
    @property
    def OPENAI_API_KEY(self) -> str:
        key = os.getenv("OPENAI_API_KEY")
        if not key or key.strip() == "":
            if self.is_production:
                raise ValueError(
                    "OPENAI_API_KEY environment variable is required in production."
                )
            # Development: return empty string (features will be disabled)
            import warnings
            warnings.warn(
                "OPENAI_API_KEY not set. AI features will not work.",
                UserWarning
            )
            return ""
        return key.strip()

    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o")
    OPENAI_TEMPERATURE: float = float(os.getenv("OPENAI_TEMPERATURE", "0.0"))
    OPENAI_TIMEOUT: float = float(os.getenv("OPENAI_TIMEOUT", "10.0"))
    OPENAI_MAX_RETRIES: int = int(os.getenv("OPENAI_MAX_RETRIES", "2"))

    # ============================================================================
    # APPLICATION
    # ============================================================================
    PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")
    WORKING_HOURS_START: int = int(os.getenv("WORKING_HOURS_START", "9"))
    WORKING_HOURS_END: int = int(os.getenv("WORKING_HOURS_END", "18"))
    DEFAULT_APPOINTMENT_DURATION_MINUTES: int = int(
        os.getenv("DEFAULT_APPOINTMENT_DURATION_MINUTES", "30")
    )
    CALENDAR_TIMEZONE: str = os.getenv("CALENDAR_TIMEZONE", "Europe/Istanbul")

    # ============================================================================
    # FEATURE FLAGS
    # ============================================================================
    APPOINTMENT_SEARCH_HOURS_AHEAD: int = int(
        os.getenv("APPOINTMENT_SEARCH_HOURS_AHEAD", "48")
    )
    IDEMPOTENCY_ENABLED: bool = _get_env_bool("IDEMPOTENCY_ENABLED", default=True)
    SEND_TRANSACTIONAL_SMS: bool = _get_env_bool("SEND_TRANSACTIONAL_SMS", default=True)
    SLOT_CACHE_ENABLED: bool = _get_env_bool("SLOT_CACHE_ENABLED", default=True)
    SLOT_CACHE_HORIZON_DAYS: int = int(os.getenv("SLOT_CACHE_HORIZON_DAYS", "7"))
    STRICT_TENANT_RESOLUTION: bool = _get_env_bool("STRICT_TENANT_RESOLUTION", default=False)
    INTERNAL_METRICS_TOKEN: str = os.getenv("INTERNAL_METRICS_TOKEN", "").strip()

    # University flow feature flag
    UNIVERSITY_FLOW_ENABLED: bool = _get_env_bool("UNIVERSITY_FLOW_ENABLED", default=False)

    # ============================================================================
    # UNIVERSITY VET SYSTEM
    # ============================================================================
    REBOOKING_SECRET: str = os.getenv("REBOOKING_SECRET", "").strip()
    UNIVERSITY_WEB_URL: str = os.getenv("UNIVERSITY_WEB_URL", "http://localhost:3000")

    # Supabase (used for Storage uploads — vet photos)
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "").strip()
    SUPABASE_SERVICE_KEY: str = os.getenv("SUPABASE_SERVICE_KEY", "").strip()

    # ============================================================================
    # RETRY SETTINGS
    # ============================================================================
    RETRY_MAX_ATTEMPTS: int = int(os.getenv("RETRY_MAX_ATTEMPTS", "3"))
    RETRY_MIN: float = float(os.getenv("RETRY_MIN", "0.5"))
    RETRY_MAX: float = float(os.getenv("RETRY_MAX", "2.0"))

    # ============================================================================
    # ANIMAL TYPE MAPPING (Static configuration)
    # ============================================================================
    ANIMAL_COLUMN_MAP: Dict[str, str] = {
        "kedi": "price_for_cats",
        "köpek": "price_for_dogs",
        "kuş": "price_for_birds",
        "sürüngen": "price_for_reptilians",
        "kemirgen": "price_for_rodents",
        "egzotik": "price_for_exotic_animals"
    }

    def validate_production_config(self) -> List[str]:
        """
        Validate that all required configuration is present for production.
        Returns a list of error messages (empty if valid).
        """
        errors = []
        
        # Check SECRET_KEY
        try:
            _ = self.SECRET_KEY
        except ValueError as e:
            errors.append(str(e))
        
        # Check OPENAI_API_KEY
        try:
            if not self.OPENAI_API_KEY:
                errors.append("OPENAI_API_KEY is required for AI features")
        except ValueError as e:
            errors.append(str(e))
        
        # Signed rebooking links rely on this secret in production.
        if not self.REBOOKING_SECRET:
            errors.append("REBOOKING_SECRET is required in production for signed rebooking links")

        if self.UNIVERSITY_FLOW_ENABLED:
            if not self.SUPABASE_URL:
                errors.append(
                    "SUPABASE_URL is required in production when UNIVERSITY_FLOW_ENABLED=true"
                )
            if not self.SUPABASE_SERVICE_KEY:
                errors.append(
                    "SUPABASE_SERVICE_KEY is required in production when UNIVERSITY_FLOW_ENABLED=true"
                )

        # Warn about optional but recommended settings
        if not self.twilio_configured:
            errors.append("WARNING: Twilio not configured - voice/SMS features will not work")
        
        if not self.sendgrid_configured:
            errors.append("WARNING: SendGrid not configured - email features will not work")
        
        if not self.GOOGLE_CLIENT_ID or not self.GOOGLE_CLIENT_SECRET:
            errors.append("WARNING: Google OAuth not configured - Google login will not work")
        
        return errors


# Initialize settings
settings = Settings()

# Validate in production
if settings.is_production:
    validation_errors = settings.validate_production_config()
    critical_errors = [e for e in validation_errors if not e.startswith("WARNING:")]
    if critical_errors:
        raise RuntimeError(
            "Production configuration validation failed:\n" + 
            "\n".join(f"  - {e}" for e in critical_errors)
        )
