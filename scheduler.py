import asyncio
import logging
import re
import inspect
from datetime import datetime, timedelta

import pytz

from typing import Iterable, Dict, Any
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.future import select
from settings import settings
from database import User, Clinic, SessionLocal
from services.appointment_service import fetch_available_slots, find_future_events
from services.notification_worker import process_pending_sms_notifications
from notifications import send_sms
from email_utils import send_appointment_email
from utils import format_datetime_for_speech
from schemas import ClinicCtx

logger = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None

async def check_and_send_reminders():
    """
    Yaklaşan randevuları kontrol eder ve sahiplerine hatırlatma SMS'i ve email gönderir.
    Multi-tenant: Her klinik için ayrı ayrı çalışır.
    Bu fonksiyon, zamanlayıcı tarafından periyodik olarak (örn: günde bir) çalıştırılır.
    """

    logger.info("⏰ Hatırlatma görevi çalıştırılıyor...")
    try:
        if not settings.SEND_TRANSACTIONAL_SMS:
            logger.warning("⚠️ SEND_TRANSACTIONAL_SMS=False; SMS hatırlatıcıları gönderilmeyecek.")
        # Tüm aktif klinikleri al
        clinics = await _get_all_clinic_ctxs()
        
        for clinic in clinics:
            logger.info(f"🔍 Hatırlatmalar kontrol ediliyor: clinic='{clinic.name}' (ID: {clinic.id})")
            
            # 1. Zaman aralığını belirle: "şimdiden önümüzdeki 24 saate kadar"
            tz = pytz.timezone(clinic.timezone)
            today = datetime.now(tz).date()
            tomorrow = today + timedelta(days=1)

            # 2. Google Calendar'dan TÜM gelecek randevuları al
            all_events = await find_future_events(clinic=clinic)

            # 3. Sadece yarın (tomorrow) için olanları filtrele
            upcoming_events = []
            for event in all_events:
                event_start_str = event['start'].get('dateTime')
                if not event_start_str:
                    continue
                
                # Timezone bilgisi ile parse et
                event_dt = datetime.fromisoformat(event_start_str)
                # Kliniğin timezone'una dönüştür
                if event_dt.tzinfo is None:
                    event_dt = tz.localize(event_dt)
                else:
                    event_dt = event_dt.astimezone(tz)
                
                event_date = event_dt.date()
                
                # Debug log
                logger.info(f"  📅 Randevu kontrol: {event.get('summary')} - Tarih: {event_date} (Bugün: {today}, Yarın: {tomorrow})")
                
                if event_date == tomorrow:
                    upcoming_events.append(event)

            if not upcoming_events:
                logger.info(f"✅ {clinic.name} için önümüzdeki 24 saat içinde yaklaşan randevu bulunamadı.")
                continue  # Bir sonraki kliniğe geç

            logger.info(f"ℹ️ {clinic.name}: {len(upcoming_events)} adet yaklaşan randevu bulundu. Bildirimler gönderiliyor...")

            # 4. Veritabanı oturumu aç ve randevuları döngüye al
            async with SessionLocal() as db:
                for event in upcoming_events:
                    description = event.get('description', '')
                    # 5. Randevu açıklamasından sahibinin e-postasını ayıkla
                    email_match = re.search(r'([\w\.-]+@[\w\.-]+)', description)
                    owner_email = email_match.group(1) if email_match else None

                    if not owner_email:
                        logger.warning(f"⚠️ Event ID {event.get('id')} için email bulunamadı, atlanıyor.")
                        continue

                    # 6. E-posta ile veritabanından kullanıcıyı bul (MULTI-TENANT: clinic_id filtresi eklendi)
                    result = await db.execute(
                        select(User).filter(
                            User.email == owner_email,
                            User.clinic_id == int(clinic.id)
                        )
                    )
                    user = result.scalar_one_or_none()
                    if inspect.isawaitable(user):
                        user = await user

                    if not user:
                        logger.warning(f"⚠️ Kullanıcı {owner_email} (clinic_id={clinic.id}) bulunamadı, atlanıyor.")
                        continue

                    # 7. Randevu detaylarını hazırla
                    event_summary = event.get('summary', 'Randevunuz')
                    human_time = format_datetime_for_speech(event['start'].get('dateTime'))
                    event_link = event.get('htmlLink', '')

                    # 8. SMS gönder (eğer telefon numarası varsa)
                    if user.phone_number:
                        try:
                            sms_body = (
                                f"Hatırlatma: Merhaba {user.full_name}, "
                                f"{clinic.name}'deki '{event_summary}' randevunuz yarın, {human_time}. "
                                f"İyi günler dileriz!"
                            )
                            await send_sms(to_number=user.phone_number, body=sms_body, fire_and_forget=True)
                            logger.info(f"📱 SMS hatırlatıcısı gönderildi: {user.phone_number}")
                        except Exception as sms_error:
                            logger.error(f"❌ SMS hatırlatıcısı gönderilemedi ({user.phone_number}): {sms_error}")
                    else:
                        logger.warning("⚠️ Kullanıcının phone_number alanı boş; SMS gönderilemedi (email=%s clinic_id=%s)", owner_email, clinic.id)

                    # 9. Email gönder
                    if user.email:
                        try:
                            await send_appointment_email(
                                clinic=clinic,
                                recipient_email=user.email,
                                summary=f"Hatırlatma: {event_summary}",
                                start_time_str=human_time,
                                event_link=event_link
                            )
                            logger.info(f"📧 Email hatırlatıcısı gönderildi: {user.email}")
                        except Exception as email_error:
                            logger.error(f"❌ Email hatırlatıcısı gönderilemedi ({user.email}): {email_error}")

            logger.info(f"✅ {clinic.name} için hatırlatma işlemi tamamlandı.")

    except Exception as e:
        logger.error(f"❌ Hatırlatma gönderimi sırasında kritik bir hata oluştu: {e}", exc_info=True)


def _iter_next_days(n: int, tz_name: str) -> Iterable[str]:
    # Bu yardımcı fonksiyon, belirtilen gün sayısı kadar tarih üretir
    # Not: pytz burada gereksiz, datetime'ın kendi timezone özellikleri yeterli olabilir
    tz = pytz.timezone(tz_name)
    today = datetime.now(tz).date()
    for i in range(n):
        yield (today + timedelta(days=i)).strftime("%Y-%m-%d")

async def _get_all_clinic_ctxs() -> list[ClinicCtx]:
    """Veritabanındaki tüm aktif klinikleri ClinicCtx listesi olarak döndürür"""
    async with SessionLocal() as db:
        stmt = select(Clinic).where(Clinic.is_active == True)
        result = await db.execute(stmt)
        scalars_result = result.scalars()
        if inspect.isawaitable(scalars_result):
            scalars_result = await scalars_result
        clinic_models = scalars_result.all()
        if inspect.isawaitable(clinic_models):
            clinic_models = await clinic_models
        
        if not clinic_models:
            logger.warning("⚠️ Veritabanında aktif klinik bulunamadı!")
            return []
        
        clinic_ctxs = [
            ClinicCtx(
                id=str(clinic_model.id),
                name=clinic_model.name,
                slug=clinic_model.slug,
                calendar_id=clinic_model.google_calendar_id,
                timezone=clinic_model.timezone,
                working_hours_start=clinic_model.working_hours_start.hour,
                working_hours_end=clinic_model.working_hours_end.hour,
                appointment_duration_minutes=clinic_model.appointment_duration_minutes,
                phone_number=clinic_model.phone_number,
                email=clinic_model.email,
                business_type=clinic_model.business_type,
            )
            for clinic_model in clinic_models
        ]
        
        return clinic_ctxs



async def warm_cache_for_horizon(horizon_days: int):
    """
    Gelecek N gün için tüm aktif klinikler adına müsait slotları hesaplayıp önbelleği doldurur.
    Multi-tenant: Her klinik için ayrı ayrı çalışır.
    """
    logger.info("⏰ Önbellek ısıtma (warming) görevi çalıştırılıyor...")

    clinics = await _get_all_clinic_ctxs()
    for clinic in clinics:
        logger.info(f"📦 Cache ısıtılıyor: {clinic.name} için {horizon_days} gün")
        for day_iso in _iter_next_days(horizon_days, tz_name=clinic.timezone):
            try:
                # Merkezi fonksiyonu çağırarak o güne ait slotları hesapla ve cache'e yaz
                await fetch_available_slots(clinic, day_iso)
                await asyncio.sleep(0)  # Diğer görevlere zaman tanı
            except Exception as e:
                logger.error(f"❌ Önbellek ısıtma hatası: clinic={clinic.name} (ID: {clinic.id}), day={day_iso}, err={e}", exc_info=True)
        logger.info(f"✅ {clinic.name} için cache ısıtma tamamlandı.")

def initialize_scheduler():
    """
    Zamanlayıcıyı (Scheduler) başlatır ve periyodik görevi ayarlar.
    """
    global _scheduler
    if _scheduler and _scheduler.running:
        return


    _scheduler = AsyncIOScheduler(timezone=settings.CALENDAR_TIMEZONE)

    if settings.SLOT_CACHE_ENABLED:
        _scheduler.add_job(
            warm_cache_for_horizon,  # GÜNCELLENDİ
            "interval",
            hours=1,
            args=[settings.SLOT_CACHE_HORIZON_DAYS],
            id="slot_cache_refresh_hourly",
            replace_existing=True,
        )
        logger.info("Slot cache job scheduled (hourly).")

    _scheduler.add_job(
        check_and_send_reminders,
        'cron',
        hour=7,
        minute=0,
        id="reminder_job",
        replace_existing=True
    )
    _scheduler.add_job(
        process_pending_sms_notifications,
        "interval",
        seconds=60,
        id="notification_retry_job",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info("✅ Zamanlayıcı (Scheduler) başarıyla başlatıldı.")
