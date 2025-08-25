from contextvars import ContextVar
from schemas import ClinicCtx

# Bu satır, her bir asenkron görev (örneğin her telefon araması) için
# o anki kliniğin bilgilerini güvenli bir şekilde tutacak olan
# sihirli "bağlam değişkenini" oluşturur.
clinic_context = ContextVar[ClinicCtx]("clinic_context")