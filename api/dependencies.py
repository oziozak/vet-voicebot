import logging
from typing import Optional
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession
from auth import fastapi_users
from database import find_clinic_by_slug, find_clinic_by_twilio_number, User, get_async_session
from schemas import ClinicCtx, default_clinic_ctx
from fastapi import Depends, HTTPException, status


logger = logging.getLogger(__name__)


async def get_clinic_ctx_from_request(request: Request, db: AsyncSession = Depends(get_async_session)) -> ClinicCtx:
    """
    Çözüm sırası:
      1) URL path param: {clinic_slug}
      2) Query/Header: ?clinic_id= veya X-Clinic-ID
      3) (Twilio) aranan numara (To) -> slug
      4) Fallback: default_clinic_ctx()
    """
    clinic_model: Optional[ClinicCtx] = None
    # 1) path param
    slug = request.path_params.get("clinic_slug")
    if slug:
        clinic_model = await find_clinic_by_slug(db, slug)

    # 2. Adım: Twilio 'To' numarasından bulmayı dene (Sesli aramalar için)
    if not clinic_model:
        try:
            form_data = await request.form()
            to_number = form_data.get("To")
            if to_number:
                clinic_model = await find_clinic_by_twilio_number(db, to_number)
        except Exception:
            pass  # Form verisi yoksa (örn: GET isteği) devam et

    # 3. Adım: Eğer veritabanından bir klinik bulunduysa, onun bilgilerinden Ctx oluştur
    if clinic_model:
        logger.info(f"Klinik bağlamı veritabanından bulundu: {clinic_model.name}")
        return ClinicCtx(
            id=str(clinic_model.id),  # ID'yi string'e çevirmek daha güvenli
            calendar_id=clinic_model.google_calendar_id,
            timezone=clinic_model.timezone,
            working_hours_start=clinic_model.working_hours_start.hour,
            working_hours_end=clinic_model.working_hours_end.hour,
            slot_minutes=clinic_model.appointment_duration_minutes,
        )

    # 4. Adım: Hiçbir şey bulunamazsa, son çare olarak varsayılanı kullan (settings'ten)
    logger.warning("Klinik bağlamı bulunamadı, varsayılan (default) kullanılıyor.")
    return default_clinic_ctx()

# Bu fonksiyon, sadece 'admin' veya 'personel' rolündeki kullanıcıların
# devam etmesine izin veren bir güvenlik katmanı görevi görür.
async def get_current_personel_user(user: User = Depends(fastapi_users.current_user(active=True))):
    allowed_roles = ["admin", "personel"]
    if user.role not in allowed_roles:
        raise HTTPException(
            status_code= status.HTTP_403_FORBIDDEN,
            detail="Bu sayfaya erişim yetkiniz bulunmamaktadır."
        )
    return user