from contextvars import ContextVar
from typing import Optional, Dict, Any
from schemas import ClinicCtx

# Bu satır, her bir asenkron görev (örneğin her telefon araması) için
# o anki kliniğin bilgilerini güvenli bir şekilde tutacak olan
# sihirli "bağlam değişkenini" oluşturur.
clinic_context: ContextVar[Optional[ClinicCtx]] = ContextVar("clinic_context", default=None)

# --- YENİ EKLENECEK SATIRLAR ---
# Bu, arama boyunca arayanın telefon numarası gibi bilgileri güvenle taşır.
user_call_context: ContextVar[Optional[Dict[str, Any]]] = ContextVar("user_call_context", default=None)
# test
