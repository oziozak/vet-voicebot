try:
    from .natural_datetime import coerce_date_tr, coerce_time_tr  # package içi
except Exception:  # script modunda
    from natural_datetime import coerce_date_tr, coerce_time_tr

import datetime as dt
import re

try:
    # Pydantic v2
    from pydantic import BaseModel, Field, ValidationError, field_validator
    def fv(*fields, mode: str = "before"):
        def _wrap(fn):
            # v2'de @classmethod + field_validator
            return field_validator(*fields, mode=mode)(classmethod(fn))
        return _wrap
except ImportError:
    # Pydantic v1 fallback
    from pydantic.v1 import BaseModel, Field, ValidationError, validator as _v1_validator
    def fv(*fields, mode: str = "before"):
        pre = (mode == "before")
        def _wrap(fn):
            # v1'de normal validator (classmethod gerekmiyor)
            return _v1_validator(*fields, pre=pre)(fn)
        return _wrap

__all__ = [
    "AppointmentCreateInput",
    "ModifyAppointmentInput",
    "CancellationInput",
    "ListAppointmentsInput",
    "PricingQueryInput",
]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

class AppointmentCreateInput(BaseModel):
    appointment_date: str = Field(..., description="YYYY-MM-DD")
    appointment_time: str = Field(..., description="HH:MM")
    pet_name: str
    service: str
    owner_name: str | None = None
    owner_email: str | None = None
    owner_phone: str | None = None

    @fv("appointment_date", mode="before")
    def _date_iso(cls, v: str) -> str:
        v = (v or "").strip()
        # doğal dil → ISO
        coerced = coerce_date_tr(v)
        if coerced:
            return coerced
        # ISO değilse yine de son çare mevcut kontrol
        dt.date.fromisoformat(v)
        return v

    @fv("appointment_time", mode="before")
    def _time_iso(cls, v: str) -> str:
        v = (v or "").strip()
        coerced = coerce_time_tr(v)
        if coerced:
            return coerced
        dt.time.fromisoformat(v)
        return v

    @fv("owner_email", mode="before")
    def _email_ok(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("geçersiz e-posta")
        return v

    @fv("pet_name", "service", "owner_name", mode="before")
    def _strip(cls, v):
        return None if v is None else str(v).strip()

class ModifyAppointmentInput(BaseModel):
    owner_email: str | None = None
    current_date: str | None = None
    current_time: str | None = None
    new_date: str | None = None
    new_time: str | None = None
    specific_event_id: str | None = None

    @fv("owner_email", mode="before")
    def _email_ok(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("geçersiz e-posta")
        return v

    @fv("current_date", "new_date", mode="before")
    def _date_iso(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip()
        # doğal dil → ISO
        coerced = coerce_date_tr(v)
        if coerced:
            return coerced
        # ISO değilse yine de son çare mevcut kontrol
        dt.date.fromisoformat(v)
        return v

    @fv("current_time", "new_time", mode="before")
    def _time_iso(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip()
        coerced = coerce_time_tr(v)
        if coerced:
            return coerced
        dt.time.fromisoformat(v)
        return v
    
    @fv("specific_event_id", mode="before")
    def _strip_event_id(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        return str(v).strip()

class FindCancellationInput(BaseModel):
    owner_email: str
    appointment_date: str | None = None  # YYYY-MM-DD (opsiyonel)
    appointment_time: str | None = None  # HH:MM (opsiyonel)

    @fv("owner_email", mode="before")
    def _email_ok(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("geçersiz e-posta")
        return v

    @fv("appointment_date", mode="before")
    def _date_ok(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip()
        coerced = coerce_date_tr(v)
        if coerced:
            return coerced
        dt.date.fromisoformat(v)
        return v

    @fv("appointment_time", mode="before")
    def _time_ok(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip()
        coerced = coerce_time_tr(v)
        if coerced:
            return coerced
        dt.time.fromisoformat(v)
        return v

class CancellationInput(BaseModel):
    owner_email: str
    reason: str
    appointment_date: str | None = None
    appointment_time: str | None = None
    event_id: str | None = None

    @fv("owner_email", mode="before")
    def _email_ok(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("geçersiz e-posta")
        return v

    @fv("appointment_date", mode="before")
    def _date_ok(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip()
        coerced = coerce_date_tr(v)
        if coerced:
            return coerced
        dt.date.fromisoformat(v)
        return v

    @fv("appointment_time", mode="before")
    def _time_ok(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        v = str(v).strip()
        coerced = coerce_time_tr(v)
        if coerced:
            return coerced
        dt.time.fromisoformat(v)
        return v

    @fv("event_id", "reason", mode="before")
    def _strip_nonblank(cls, v):
        if v is None:
            return None
        v = str(v).strip()
        if not v:
            raise ValueError("boş olamaz")
        return v

class ListAppointmentsInput(BaseModel):
    owner_email: str

    @fv("owner_email", mode="before")
    def _email_ok(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("geçersiz e-posta")
        return v

class PricingQueryInput(BaseModel):
    user_query: str

    @fv("user_query", mode="before")
    def _not_blank(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("boş olamaz")
        return v

