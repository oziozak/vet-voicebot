from contextvars import ContextVar
from typing import Optional
from schemas import ClinicCtx

# Bu satır, her bir asenkron görev (örneğin her telefon araması) için
# o anki kliniğin bilgilerini güvenli bir şekilde tutacak olan
# sihirli "bağlam değişkenini" oluşturur.
clinic_context: ContextVar[Optional[ClinicCtx]] = ContextVar("clinic_context", default=None)
