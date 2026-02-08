# DOSYA: dependencies.py (MULTI-TENANT - TAM GÜNCELLENMİŞ)

import logging
from typing import Optional
from fastapi import Request, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from auth import fastapi_users
from database import (
    find_clinic_by_slug,
    find_clinic_by_phone_number,
    User,
    get_async_session,
    Clinic
)
from schemas import ClinicCtx, default_clinic_ctx

logger = logging.getLogger(__name__)


async def get_clinic_ctx_from_request(
        request: Request,
        db: AsyncSession = Depends(get_async_session)
) -> ClinicCtx:
    """
    🔑 KRİTİK: İsteğe göre doğru kliniği dinamik olarak yükler

    Çözüm sırası:
    1) URL path param: /clinic/{clinic_slug}/...
    2) Twilio 'To' numarası (sesli aramalar için)
    3) Query param: ?clinic_slug=istanbul-vet
    4) Header: X-Clinic-Slug
    5) Fallback: default_clinic_ctx()
    """
    logger.info(f"🔍 get_clinic_ctx_from_request başladı - Method: {request.method}, Path: {request.url.path}")
    clinic_model: Optional[Clinic] = None

    # 1. Yöntem: URL path parametresinden klinik slug'ı al
    slug = request.path_params.get("clinic_slug")
    if slug:
        clinic_model = await find_clinic_by_slug(db, slug)
        if clinic_model:
            logger.info(f"✅ Klinik path param'dan bulundu: {clinic_model.name} ({slug})")

    # 2. Yöntem: Twilio 'To' numarasından kliniği bul (sesli aramalar)
    if not clinic_model:
        try:
            # Sadece POST isteklerinde form verilerini oku
            if request.method == "POST":
                form_data = await request.form()
                to_number = form_data.get("To")
                logger.info(f"🔍 Twilio 'To' numarası aranıyor: {to_number}")
                if to_number:
                    clinic_model = await find_clinic_by_phone_number(db, to_number)
                    if clinic_model:
                        logger.info(f"✅ Klinik Twilio numarasından bulundu: {clinic_model.name} ({to_number})")
                    else:
                        logger.warning(f"❌ Twilio numarası için klinik bulunamadı: {to_number}")
        except Exception as e:
            logger.error(f"❌ Twilio numarası kontrolünde hata: {e}")
            pass  # Form verisi yoksa (GET isteği) devam et

    # 3. Yöntem: Query parametresinden al
    if not clinic_model:
        slug = request.query_params.get("clinic_slug")
        if slug:
            clinic_model = await find_clinic_by_slug(db, slug)
            if clinic_model:
                logger.info(f"✅ Klinik query param'dan bulundu: {clinic_model.name} ({slug})")

    # 4. Yöntem: HTTP Header'dan al
    if not clinic_model:
        slug = request.headers.get("X-Clinic-Slug")
        if slug:
            clinic_model = await find_clinic_by_slug(db, slug)
            if clinic_model:
                logger.info(f"✅ Klinik header'dan bulundu: {clinic_model.name} ({slug})")

    # 5. Veritabanından klinik bulunduysa, ClinicCtx oluştur
    if clinic_model:
        return ClinicCtx(
            id=str(clinic_model.id),
            name=clinic_model.name,
            slug=clinic_model.slug,
            calendar_id=clinic_model.google_calendar_id,
            timezone=clinic_model.timezone,
            working_hours_start=clinic_model.working_hours_start.hour,
            working_hours_end=clinic_model.working_hours_end.hour,
            appointment_duration_minutes=clinic_model.appointment_duration_minutes,
            slot_minutes=clinic_model.appointment_duration_minutes,
            phone_number=clinic_model.phone_number,
            email=clinic_model.email,
            business_type=clinic_model.business_type,
        )

    # 6. Son çare: Varsayılan klinik (geliştirme ortamı için)
    logger.warning("⚠️ Klinik bulunamadı, varsayılan (default) kullanılıyor.")
    return default_clinic_ctx()


async def get_current_personel_user(
        user: User = Depends(fastapi_users.current_user(active=True))
) -> User:
    """
    🔒 Sadece 'admin' veya 'personel' rolündeki kullanıcıların
    erişmesine izin veren güvenlik katmanı
    """
    allowed_roles = ["admin", "personel", "superadmin"]
    if user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu sayfaya erişim yetkiniz bulunmamaktadır."
        )
    return user


async def get_current_admin_user(
        user: User = Depends(fastapi_users.current_user(active=True))
) -> User:
    """
    🔒 Sadece 'admin' ve 'superadmin' rolündeki kullanıcıların
    erişmesine izin verir (klinik ayarları için)
    """
    allowed_roles = ["admin", "superadmin"]
    if user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu işlem için yönetici yetkisi gerekiyor."
        )
    return user


async def get_current_superadmin_user(
        user: User = Depends(fastapi_users.current_user(active=True))
) -> User:
    """
    🔒 Sadece 'superadmin' rolündeki kullanıcıların erişmesine izin verir
    (tüm klinikleri yönetmek için)
    """
    if user.role != "superadmin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu işlem için süper admin yetkisi gerekiyor."
        )
    return user


def verify_clinic_access(user: User, clinic_id: int) -> None:
    """
    🔑 KRİTİK: Kullanıcının belirli bir kliniğe erişim yetkisi olup olmadığını kontrol eder

    - superadmin: Tüm kliniklere erişebilir
    - admin/personel/customer: Sadece kendi kliniğine erişebilir

    Kullanım:
    verify_clinic_access(current_user, clinic_ctx.id)
    """
    if user.role == "superadmin":
        return  # Superadmin her kliniğe erişebilir

    if user.clinic_id != clinic_id:
        logger.warning(
            f"⚠️ Yetkisiz erişim denemesi: User {user.id} (clinic {user.clinic_id}) "
            f"-> Clinic {clinic_id}"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu kliniğin verilerine erişim yetkiniz yok."
        )


async def get_clinic_aware_user(
        user: User = Depends(fastapi_users.current_user(active=True)),
        clinic_ctx: ClinicCtx = Depends(get_clinic_ctx_from_request)
) -> tuple[User, ClinicCtx]:
    """
    🔑 KRİTİK: Hem kullanıcıyı hem de kliniği alır VE erişim kontrolü yapar

    Kullanım örneği:
    @router.get("/appointments")
    async def get_appointments(
        user_clinic: tuple[User, ClinicCtx] = Depends(get_clinic_aware_user)
    ):
        user, clinic = user_clinic
        # Artık kullanıcı sadece kendi kliniğinin randevularını görebilir
    """
    # Erişim kontrolü
    if user.role != "superadmin":
        if user.clinic_id != int(clinic_ctx.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bu kliniğin verilerine erişim yetkiniz yok."
            )

    return user, clinic_ctx
