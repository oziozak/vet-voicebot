import asyncio
import logging
import re
from datetime import datetime, timedelta

import pytz

from typing import Iterable, Dict, Any
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.future import select
from settings import settings
from database import get_async_session, User
from services.appointment_service import fetch_available_slots, find_future_events
from notifications import send_sms
from utils import format_datetime_for_speech
from schemas import ClinicCtx, default_clinic_ctx # ClinicCtx ve default_clinic_ctx artık schemas'ta

logger = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None

async def check_and_send_reminders():
    """
    Yaklaşan randevuları kontrol eder ve sahiplerine hatırlatma SMS'i gönderir.
    Bu fonksiyon, zamanlayıcı tarafından periyodik olarak (örn: saatte bir) çalıştırılır.
    """

    logger.info("⏰ Hatırlatma görevi çalıştırılıyor...")
    try:
        for clinic in _iter_all_clinic_ctxs():
            logger.info(f"Kontrol ediliyor: clinic_id='{clinic.id}'")
            # 1. Zaman aralığını belirle: "şimdiden önümüzdeki 24 saate kadar"
            tz = pytz.timezone(clinic.timezone)
            today = datetime.now(tz).date()
            tomorrow = today + timedelta(days=1)

            # 2. Google Calendar'dan TÜM gelecek randevuları al
            all_events = await find_future_events(clinic=clinic)

            # 3. Sadece önümüzdeki 24 saat içinde olanları filtrele
            upcoming_events =[
                event for event in all_events if (
                    datetime.fromisoformat(event['start']['dateTime']).date() == tomorrow
                )
            ]

            if not upcoming_events:
                logger.info("✅ Önümüzdeki 24 saat içinde yaklaşan randevu bulunamadı.")
                return

            logger.info(f"ℹ️ {len(upcoming_events)} adet yaklaşan randevu bulundu. SMS gönderimi başlıyor...")

            # 4. Veritabanı oturumu aç ve randevuları döngüye al
            async with get_async_session() as db:
                for event in upcoming_events:
                    logger.info(f"İŞLENEN AÇIKLAMA: >>>{event.get('description', '')}<<<")
                    description = event.get('description', '')
                    # 5. Randevu açıklamasından sahibinin e-postasını ayıkla
                    email_match = re.search(r'([\w\.-]+@[\w\.-]+)', description)
                    owner_email = email_match.group(1) if email_match else None

                    if owner_email:
                        # 6. E-posta ile veritabanından kullanıcıyı ve telefon numarasını bul
                        result = await db.execute(select(User).filter(User.email == owner_email))
                        user = result.scalar_one_or_none()

                        if user and user.phone_number:
                            # 7. SMS metnini oluştur ve gönder
                            event_summary = event.get('summary', 'Randevunuz')
                            human_time = format_datetime_for_speech(event['start'].get('dateTime'))
                            sms_body = f"Hatırlatma: Merhaba {user.full_name}, Veti Kliniği'ndeki '{event_summary}' başlıklı randevunuz yarın, {human_time}."
                            await send_sms(to_number=user.phone_number, body=sms_body)
                        else:
                            logger.warning(f"Kullanıcı {owner_email} için telefon numarası bulunamadı, SMS gönderilemedi.")

    except Exception as e:
        logger.error(f"❌ Hatırlatma gönderimi sırasında kritik bir hata oluştu: {e}", exc_info=True)


def _iter_next_days(n: int, tz_name: str) -> Iterable[str]:
    # Bu yardımcı fonksiyon, belirtilen gün sayısı kadar tarih üretir
    # Not: pytz burada gereksiz, datetime'ın kendi timezone özellikleri yeterli olabilir
    tz = pytz.timezone(tz_name)
    today = datetime.now(tz).date()
    for i in range(n):
        yield (today + timedelta(days=i)).strftime("%Y-%m-%d")

def _iter_all_clinic_ctxs() -> Iterable[ClinicCtx]:
    cfgs: Dict[str, Dict[str, Any]] = getattr(settings, "CLINIC_CONFIGS", {}) or {}
    if not cfgs:
        # Fallback: tek klinik
        yield default_clinic_ctx()
        return
    for slug, cfg in cfgs.items():
        yield ClinicCtx(
            id=slug,
            name=cfg.get("name", slug),
            calendar_id=cfg.get("calendar_id"),
            timezone=cfg.get("timezone", getattr(settings, "CALENDAR_TIMEZONE", "Europe/Istanbul")),
            working_hours_start=int(cfg.get("working_hours_start", settings.WORKING_HOURS_START)),
            working_hours_end=int(cfg.get("working_hours_end", settings.WORKING_HOURS_END)),
            appointment_duration_minutes=int(cfg.get("appointment_duration_minutes", settings.DEFAULT_APPOINTMENT_DURATION_MINUTES)),
            slot_minutes=int(cfg.get("slot_minutes", getattr(settings, "DEFAULT_SLOT_MINUTES", 30))),
            phone_number=cfg.get("phone_number"),
            email=cfg.get("email"),
        )



async def warm_cache_for_horizon(horizon_days: int):
    """
    Gelecek N gün için tüm aktif klinikler adına müsait slotları hesaplayıp önbelleği doldurur.
    """
    logger.info("⏰ Önbellek ısıtma (warming) görevi çalıştırılıyor...")
    # TODO: Bu kısım, veritabanından tüm aktif klinikleri çeken bir fonksiyonla değiştirilecek.
    # Şimdilik, sadece default kliniği kullanıyoruz.

    #horizon = int(getattr(settings, "SLOT_CACHE_HORIZON_DAYS", 7))

    for clinic in _iter_all_clinic_ctxs():
        for day_iso in _iter_next_days(horizon_days, tz_name=clinic.timezone):
            try:
                # Merkezi fonksiyonu çağırarak o güne ait slotları hesapla ve cache'e yaz
                await fetch_available_slots(clinic, day_iso)
                await asyncio.sleep(0)  # Diğer görevlere zaman tanı
            except Exception as e:
                logger.error(f"❌ Önbellek ısıtma hatası: clinic={clinic.id}, day={day_iso}, err={e}", exc_info=True)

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
    _scheduler.start()
    logger.info("✅ Zamanlayıcı (Scheduler) başarıyla başlatıldı.")